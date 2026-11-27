"""Deterministic mock OAuth and Responses server with an isolated signing key."""

import base64
import hashlib
import json
from threading import Event
from urllib.parse import parse_qs, urlsplit

import httpx

CLIENT = "oaiapp_contract_client"
ISSUER = "https://auth.example.test"
AUTH_OPTIONS = {"auth_url": f"{ISSUER}/authorize", "token_url": f"{ISSUER}/token"}
API_URL = "https://inference.example.test/v1"
ACCESS = "test-access-fixture"
REFRESH = "test-refresh-fixture"
_MODULUS = (
    "0kLCDQgQL3XZTm-cqH-COXboE6-K2pqw50NMUGalZumQcxPXq8"
    "Lp99_hULRthILwM8h3npl2Se187qEwXH2IRRt7CZQZJTFEr43l"
    "nho5Wksmi5jbEuSCp2Yx1VcQ9f72J5bGK1lQbVOg3Cv6x63N"
    "mlCQ2ooeOMbii5D4IUIo3-iJ75vv3q2MFZeravf3_tsZj_t1n"
    "FbFfAgZBsHuQpvd3xwmrzIz_IHjWuEm6JD6Sse87ij_-wZgs"
    "DQ4uvbBVPW3IPRy0lfylFo1AqGwKpdGNmBfiSTy3SJXd7QVp"
    "5CtKiBem4o_WCZJ6494gz7uz-tC_mPZiSNahAJU2OwgdZepMw"
)
_EXPONENT = (
    "CKsz8PGaKTrEoNU9Mj0_kzrxyo38PZMPJBnENbRlsV6D1BrHU"
    "4-PseaLFZa6xTHY0Wm8dM-C7v1Zn0UKB2YtjhvZ8MUoXD4x"
    "xMMm6mPOZYifqDW_IoJFWL1_5HnYeyvt3if7N6JRDJDcGve"
    "9OSpTRb94mWoEYPbiNDrf4A8oPEL49LmL9GHD04sUHkBIFX"
    "AZT4OamXcukiJBQE548DMsvS4c63QBfYhd-_uvH6Bkldtrsw"
    "WZAin6qZypxZDSvack3tGkKa4tLdjT2uW4SvVs0F0-Y0fAk"
    "D43mzyNphMdIboRZqq8YJlKVh-LDTxDlAGTLChVR3pSInql"
    "WM1wxFsw0Q"
)


def b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def params(url: str) -> dict[str, str]:
    return {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}


def _identity(nonce: str, expires: float) -> str:
    header = b64(json.dumps({"alg": "RS256", "kid": "test-signature"}).encode())
    claims = b64(
        json.dumps(
            {"iss": ISSUER, "aud": CLIENT, "nonce": nonce, "sub": "test-reader", "exp": expires}
        ).encode()
    )
    unsigned = f"{header}.{claims}"
    digest = bytes.fromhex("3031300d060960864801650304020105000420")
    digest += hashlib.sha256(unsigned.encode()).digest()
    padded = b"\x00\x01" + b"\xff" * (253 - len(digest)) + b"\x00" + digest
    number = int.from_bytes(base64.urlsafe_b64decode(_MODULUS + "=="))
    exponent = int.from_bytes(base64.urlsafe_b64decode(_EXPONENT + "=="))
    signature = pow(int.from_bytes(padded), exponent, number).to_bytes(256)
    return f"{unsigned}.{b64(signature)}"


class OAuthPeer:
    def __init__(self):
        self.auth = {}
        self.forms = []
        self.revoked = False
        self.revocations = []
        self.revocation_status = 200
        self.wrong_nonce = False
        self.now = 1000.0
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request):
        if request.url.path == "/.well-known/openid-configuration":
            return httpx.Response(200, json={"revocation_endpoint": f"{ISSUER}/revoke"})
        if request.url.path == "/revoke":
            values = parse_qs(request.content.decode())
            assert values["token_type_hint"] == ["refresh_token"]
            assert values["client_id"] == [CLIENT]
            self.revocations.extend(values["token"])
            return httpx.Response(self.revocation_status)
        if request.url.path == "/.well-known/jwks.json":
            return httpx.Response(
                200,
                json={
                    "keys": [{"kty": "RSA", "kid": "test-signature", "n": _MODULUS, "e": "AQAB"}]
                },
            )
        assert request.method == "POST" and str(request.url) == AUTH_OPTIONS["token_url"]
        form = {key: values[0] for key, values in parse_qs(request.content.decode()).items()}
        self.forms.append(form)
        assert form["client_id"] == CLIENT
        assert form["resource"] == "https://api.openai.com/v1"
        if form["grant_type"] == "refresh_token":
            assert form["refresh_token"].startswith(REFRESH)
            if self.revoked:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(
                200,
                json={
                    "access_token": f"{ACCESS}-refreshed",
                    "refresh_token": f"{REFRESH}-rotated",
                    "expires_in": 3600,
                },
            )
        assert form["grant_type"] == "authorization_code"
        assert form["code"] == "fixture-code"
        assert form["redirect_uri"] == self.auth["redirect_uri"]
        assert (
            b64(hashlib.sha256(form["code_verifier"].encode()).digest())
            == self.auth["code_challenge"]
        )
        return httpx.Response(
            200,
            json={
                "access_token": ACCESS,
                "refresh_token": REFRESH,
                "expires_in": 10,
                "scope": self.auth["scope"],
                "id_token": _identity(
                    "invalid" if self.wrong_nonce else self.auth["nonce"], self.now + 180
                ),
            },
        )


class ResponsesPeer:
    def __init__(self):
        self.bodies = []
        self.headers = []
        self.status = 200
        self.stream_error = None
        self.truncated = False
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request):
        self.headers.append(request.headers["Authorization"])
        if request.method == "GET":
            assert str(request.url) == f"{API_URL}/models"
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "visible", "visibility": "list"},
                        {"id": "hidden", "visibility": "none"},
                    ]
                },
            )
        assert request.method == "POST" and str(request.url) == f"{API_URL}/responses"
        body = json.loads(request.content)
        self.bodies.append(body)
        assert body["stream"] is True and body["store"] is False
        assert "instructions" in body
        assert body["input"][0]["role"] == "user" and len(body["input"]) == 1
        assert not {"messages", "max_output_tokens", "temperature", "tools"} & body.keys()
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": f"{ACCESS} {REFRESH}"}})
        packets = [{"type": "response.output_text.delta", "delta": '{"ok":true}'}]
        reply = {"model": "test-model", "usage": {"input_tokens": 12, "output_tokens": 3}}
        if self.stream_error:
            reply["error"] = {"code": self.stream_error, "message": f"{ACCESS} {REFRESH}"}
            packets.append({"type": "response.failed", "response": reply})
        elif not self.truncated:
            packets.append({"type": "response.completed", "response": reply})
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            text="".join(f"data: {json.dumps(packet)}\n\n" for packet in packets),
        )


class MemoryLoopback:
    def __init__(self, callback):
        self.callback = callback
        self.server_port = 49021
        self.closed = Event()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.closed.set()

    def handle_request(self):
        self.closed.wait(0.01)
