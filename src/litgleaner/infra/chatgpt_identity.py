"""Verify the signed identity bound to an authorization-code exchange."""

import base64
import hashlib
import hmac
import json
import time
from typing import Any

import httpx

_SHA256_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


def decode_segment(segment: str) -> bytes:
    return base64.b64decode(segment + "=" * (-len(segment) % 4), altchars=b"-_", validate=True)


def _valid_signature(message: bytes, signature: bytes, key: dict[str, Any]) -> bool:
    modulus = int.from_bytes(decode_segment(key["n"]))
    exponent = int.from_bytes(decode_segment(key["e"]))
    size = (modulus.bit_length() + 7) // 8
    value = int.from_bytes(signature)
    if size < 256 or len(signature) != size or value >= modulus or exponent < 3:
        return False
    digest = _SHA256_DIGEST_INFO + hashlib.sha256(message).digest()
    expected = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    return hmac.compare_digest(pow(value, exponent, modulus).to_bytes(size), expected)


def verify_identity(
    token: str, client: httpx.Client, *, issuer: str, audience: str, nonce: str, now: float
) -> str:
    header, payload, signature = token.split(".")
    metadata = json.loads(decode_segment(header))
    claims = json.loads(decode_segment(payload))
    if not isinstance(metadata, dict) or metadata.get("alg") != "RS256" or not metadata.get("kid"):
        raise ValueError("subscription_identity_invalid")
    response = client.get(f"{issuer}/.well-known/jwks.json")
    response.raise_for_status()
    keys = response.json()["keys"]
    matching = [
        key for key in keys if key.get("kid") == metadata["kid"] and key.get("kty") == "RSA"
    ]
    if len(matching) != 1 or not _valid_signature(
        f"{header}.{payload}".encode("ascii"), decode_segment(signature), matching[0]
    ):
        raise ValueError("subscription_identity_invalid")
    if not isinstance(claims, dict):
        raise ValueError("subscription_identity_invalid")
    audiences = claims.get("aud")
    valid_audience = audiences == audience or (
        isinstance(audiences, list)
        and (audiences == [audience] or (audience in audiences and claims.get("azp") == audience))
    )
    expires = claims.get("exp")
    subject = claims.get("sub")
    if (
        claims.get("iss") != issuer
        or not valid_audience
        or claims.get("nonce") != nonce
        or not isinstance(subject, str)
        or not subject
        or not isinstance(expires, int | float)
        or isinstance(expires, bool)
        or not now < expires < float("inf")
    ):
        raise ValueError("subscription_identity_invalid")
    return subject


def revoke_refresh_token(
    client: httpx.Client, issuer: str, client_id: str, refresh_token: str
) -> bool:
    fields = {"token": refresh_token, "token_type_hint": "refresh_token", "client_id": client_id}
    try:
        metadata = client.get(f"{issuer}/.well-known/openid-configuration")
        metadata.raise_for_status()
        endpoint = httpx.URL(metadata.json()["revocation_endpoint"])
        origin = httpx.URL(issuer)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, KeyError):
        return False
    if (endpoint.scheme, endpoint.netloc) != (origin.scheme, origin.netloc) or endpoint.userinfo:
        return False
    for attempt in range(2):
        try:
            response = client.post(endpoint, data=fields)
            if response.status_code < 500:
                return response.status_code == 200
        except httpx.HTTPError:
            pass
        if not attempt:
            time.sleep(0.15)
    return False
