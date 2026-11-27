"""LitGleaner's own loopback OAuth session (ADR 0031)."""

import base64
import hashlib
import hmac
import json
import math
import re
import secrets
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import UUID

import httpx

from litgleaner.domain.errors import AuthFailed, ConfigError, InvalidRequest, TransientError
from litgleaner.infra.chatgpt_identity import revoke_refresh_token, verify_identity
from litgleaner.infra.config import CHATGPT_PLAN_PROTOCOL
from litgleaner.infra.instance_identity import load_instance_id
from litgleaner.infra.oauth_loopback import OAuthLoopback
from litgleaner.infra.run_lock import try_subscription_lock
from litgleaner.ports.model_settings import (
    USER_INITIATED_TASKS,
    SubscriptionAuthView,
    SubscriptionLoginView,
)
from litgleaner.ports.secrets import SecretStore

OPENAI_CHATGPT_PLAN_SECRET = "LITGLEANER_OPENAI_CHATGPT_PLAN"
_REGISTRATION = "LITGLEANER_OPENAI_CHATGPT_PLAN_REGISTRATION"
DYNAMIC_CLIENT_ID = "dynamic_agent_client"
AUTH_URL = "https://auth.openai.com/api/accounts/authorize"
TOKEN_URL = "https://auth.openai.com/api/accounts/oauth/token"
_RESOURCE = "https://api.openai.com/v1"
_DIRECT_SCOPE = "chatgpt.tokens.use.direct"
_SCOPE = f"openid profile email offline_access resource.invoke {_DIRECT_SCOPE}"
_CALLBACK = "/oauth/callback"
_LOGIN_TIMEOUT = 300
_TOKEN_LOCK = threading.RLock()


@dataclass(frozen=True, repr=False)
class _Tokens:
    access_token: str
    refresh_token: str
    expires_at: float
    client_id: str
    token_url: str

    def __post_init__(self) -> None:
        if (
            not _nonempty(self.access_token)
            or not _nonempty(self.refresh_token)
            or not _issued_client(self.client_id)
            or not _nonempty(self.token_url)
            or type(self.expires_at) not in (float, int)
            or not math.isfinite(self.expires_at)
        ):
            raise ValueError("subscription_token_invalid")


def _nonempty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _issued_client(value: object) -> bool:
    return (
        isinstance(value, str) and re.fullmatch(r"oaiapp_[A-Za-z0-9_-]{1,249}", value) is not None
    )


def _endpoint(value: object) -> str:
    try:
        url = httpx.URL(value) if isinstance(value, str) else httpx.URL("")
        if (
            (url.scheme == "https" or (url.scheme == "http" and url.host == "127.0.0.1"))
            and url.host
            and not (url.userinfo or url.query or url.fragment)
        ):
            return str(url)
    except httpx.InvalidURL:
        pass
    raise ConfigError("subscription_endpoint_invalid")


class ChatGPTTokens:
    def __init__(
        self,
        store: SecretStore,
        options: Mapping[str, object],
        *,
        directory: Path | None = None,
        clock: Callable[[], float] = time.time,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.store = store
        self.auth_url = _endpoint(options.get("auth_url", AUTH_URL))
        self.token_url = _endpoint(options.get("token_url", TOKEN_URL))
        issuer = urlsplit(self.auth_url)
        self.issuer = f"{issuer.scheme}://{issuer.netloc}"
        self.clock, self.transport = clock, transport
        self._directory = directory

    @contextmanager
    def _session(self) -> Iterator[None]:
        with _TOKEN_LOCK:
            if self._directory is None:
                yield
                return
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                try:
                    with try_subscription_lock(self._directory) as acquired:
                        if acquired:
                            yield
                            return
                except OSError:
                    raise ConfigError("subscription_session_unavailable") from None
                time.sleep(0.05)
            raise TransientError("subscription_session_busy")

    def _load(self) -> _Tokens | None:
        raw = self.store.get(OPENAI_CHATGPT_PLAN_SECRET)
        if raw is None:
            return None
        try:
            tokens = _Tokens(**json.loads(raw))
            if tokens.token_url != self.token_url:
                raise ValueError("subscription_token_invalid")
            return tokens
        except (ValueError, TypeError):
            raise AuthFailed("subscription_token_invalid") from None

    def _write(self, tokens: _Tokens) -> None:
        self.store.set(OPENAI_CHATGPT_PLAN_SECRET, json.dumps(asdict(tokens)))

    def _exchange(
        self,
        fields: dict[str, str],
        *,
        nonce: str | None = None,
        previous: _Tokens | None = None,
    ) -> _Tokens:
        try:
            with httpx.Client(timeout=10, trust_env=False, transport=self.transport) as client:
                response = client.post(self.token_url, data={**fields, "resource": _RESOURCE})
                if response.status_code in (400, 401, 403):
                    raise AuthFailed("subscription_token_invalid")
                response.raise_for_status()
                payload = response.json()
                expires = payload["expires_in"]
                if type(expires) not in (int, float) or not 0 < expires < float("inf"):
                    raise ValueError("subscription_token_invalid")
                client_id = fields["client_id"]
                scopes = payload.get("scope")
                if (nonce is not None or scopes is not None) and (
                    not isinstance(scopes, str) or _DIRECT_SCOPE not in scopes.split()
                ):
                    raise ValueError("subscription_token_invalid")
                tokens = _Tokens(
                    payload["access_token"],
                    payload.get("refresh_token", previous.refresh_token if previous else None),
                    self.clock() + expires,
                    client_id,
                    self.token_url,
                )
                if nonce is not None:
                    subject = verify_identity(
                        payload["id_token"],
                        client,
                        issuer=self.issuer,
                        audience=client_id,
                        nonce=nonce,
                        now=self.clock(),
                    )
                    self._save_registration(client_id, subject)
                return tokens
        except httpx.HTTPError:
            raise TransientError("subscription_token_unavailable") from None
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
            raise AuthFailed("subscription_token_invalid") from None

    def access_token(self) -> str:
        with _TOKEN_LOCK:
            tokens = self._load()
            if tokens is None:
                raise AuthFailed("subscription_login_required")
            if tokens.expires_at > self.clock():
                return tokens.access_token
        return self._refresh()

    def _refresh(self) -> str:
        with self._session():
            tokens = self._load()
            if tokens is None:
                raise AuthFailed("subscription_login_required")
            if tokens.expires_at <= self.clock():
                fields = {
                    "grant_type": "refresh_token",
                    "refresh_token": tokens.refresh_token,
                    "client_id": tokens.client_id,
                }
                try:
                    tokens = self._exchange(fields, previous=tokens)
                except AuthFailed:
                    self.store.delete(OPENAI_CHATGPT_PLAN_SECRET)
                    raise
                self._write(tokens)
            return tokens.access_token

    def _save_registration(self, client_id: str, subject: str) -> None:
        identity = hashlib.sha256(f"{self.issuer}:{subject}".encode()).hexdigest()
        record = f"{client_id}:{identity}"
        old = self.store.get(_REGISTRATION)
        if old and old.partition(":")[0] == client_id and old != record:
            raise AuthFailed("subscription_identity_invalid")
        if old != record:
            self.store.set(_REGISTRATION, record)

    def registration(self) -> str:
        with _TOKEN_LOCK:
            stored = self.store.get(_REGISTRATION)
        client_id = stored.partition(":")[0] if stored else ""
        return client_id if _issued_client(client_id) else DYNAMIC_CLIENT_ID

    def finish_login(self, fields: dict[str, str], nonce: str) -> None:
        with self._session():
            self._write(self._exchange(fields, nonce=nonce))

    def logged_in(self) -> bool:
        with _TOKEN_LOCK:
            return self._load() is not None

    def logout(self) -> bool:
        with self._session():
            try:
                tokens = self._load()
            except AuthFailed:
                self.store.delete(OPENAI_CHATGPT_PLAN_SECRET)
                return False
            if tokens is None:
                return True
            try:
                with httpx.Client(timeout=2, trust_env=False, transport=self.transport) as client:
                    return revoke_refresh_token(
                        client, self.issuer, tokens.client_id, tokens.refresh_token
                    )
            finally:
                self.store.delete(OPENAI_CHATGPT_PLAN_SECRET)


@dataclass(frozen=True, repr=False)
class _Login:
    state: str
    verifier: str
    nonce: str
    client_id: str
    redirect: str
    deadline: float

    def fields(self, code: str, client_id: str) -> dict[str, str]:
        return {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": self.verifier,
            "redirect_uri": self.redirect,
            "client_id": client_id,
        }

    def issued_id(self, callback_ids: list[str]) -> str | None:
        if self.client_id == DYNAMIC_CLIENT_ID:
            return (
                callback_ids[0]
                if len(callback_ids) == 1 and _issued_client(callback_ids[0])
                else None
            )
        return self.client_id if callback_ids in ([], [self.client_id]) else None


class ChatGPTLogin:
    def __init__(self, tokens: ChatGPTTokens, data_dir: Path) -> None:
        self._tokens, self._data_dir = tokens, data_dir
        self._lock = threading.RLock()
        self._pending: _Login | None = None
        self._error: str | None = None

    def start(self) -> SubscriptionLoginView:
        with self._lock:
            if self._pending is not None:
                raise InvalidRequest("subscription_login_in_progress")
            client_id = self._tokens.registration()
            identity = load_instance_id(self._data_dir)
            host_id = UUID(bytes=hashlib.sha256(identity.encode()).digest()[:16], version=4)
            try:
                server = OAuthLoopback(self._callback)
            except OSError:
                raise InvalidRequest("subscription_callback_unavailable") from None
            pending = _Login(
                secrets.token_urlsafe(32),
                secrets.token_urlsafe(64),
                secrets.token_urlsafe(32),
                client_id,
                f"http://127.0.0.1:{server.server_port}{_CALLBACK}",
                time.monotonic() + _LOGIN_TIMEOUT,
            )
            challenge = base64.urlsafe_b64encode(hashlib.sha256(pending.verifier.encode()).digest())
            params = {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": pending.redirect,
                "scope": _SCOPE,
                "resource": _RESOURCE,
                "state": pending.state,
                "nonce": pending.nonce,
                "code_challenge": challenge.decode().rstrip("="),
                "code_challenge_method": "S256",
                "ext_agent_host_id": host_id.urn,
            }
            if client_id == DYNAMIC_CLIENT_ID:
                params["agent_name_hint"] = "LitGleaner"
            self._pending, self._error = pending, None
            threading.Thread(target=self._listen, args=(server, pending), daemon=True).start()
            return SubscriptionLoginView(
                f"{self._tokens.auth_url}?{urlencode(params)}", pending.state
            )

    def _listen(self, server: OAuthLoopback, pending: _Login) -> None:
        with server:
            while self._pending is pending and time.monotonic() < pending.deadline:
                server.handle_request()
        with self._lock:
            if self._pending is pending:
                self._pending, self._error = None, "subscription_login_expired"

    def _callback(self, path: str) -> bool:
        url = urlsplit(path)
        if url.path != _CALLBACK:
            return False
        fields = parse_qs(url.query)
        state = fields.get("state", [])
        with self._lock:
            pending = self._pending
            if (
                pending is None
                or time.monotonic() >= pending.deadline
                or len(state) != 1
                or not state[0].isascii()
                or not hmac.compare_digest(state[0], pending.state)
            ):
                return False
            self._pending = None
            codes = fields.get("code", [])
            client_id = pending.issued_id(fields.get("client_id", []))
            if "error" in fields or len(codes) != 1:
                self._error = "subscription_login_denied"
            elif client_id is None:
                self._error = "subscription_registration_invalid"
            else:
                try:
                    self._tokens.finish_login(pending.fields(codes[0], client_id), pending.nonce)
                except (AuthFailed, ConfigError, TransientError):
                    self._error = "subscription_login_failed"
            return True

    def status(self) -> SubscriptionAuthView:
        with self._lock:
            error = self._error
            try:
                logged_in = self._tokens.logged_in()
            except (AuthFailed, ConfigError):
                logged_in, error = False, "subscription_token_unavailable"
            return SubscriptionAuthView(
                CHATGPT_PLAN_PROTOCOL,
                logged_in,
                self._pending is not None,
                error,
                USER_INITIATED_TASKS,
            )

    def cancel(self) -> None:
        with self._lock:
            self._pending, self._error = None, None

    def logout(self) -> SubscriptionAuthView:
        with self._lock:
            self.cancel()
            if not self._tokens.logout():
                self._error = "subscription_revocation_unconfirmed"
            return self.status()
