"""School directory and documented campus proxy URL formats."""

import ipaddress
import json
import re
import socket
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from urllib.parse import SplitResult, quote, urlsplit

from litgleaner.infra.aes_cfb import encrypt_aes_128_cfb

DEFAULT_KEY = bytes.fromhex("77726476706e69737468656265737421")
DEFAULT_IV = DEFAULT_KEY
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}")
_PRIVATE_SUFFIXES = (".local", ".localhost", ".lan", ".internal", ".home", ".test", ".onion")


@dataclass(frozen=True)
class SchoolEntry:
    name: str
    province: str
    host: str
    school_type: str = "webvpn"
    key: bytes = DEFAULT_KEY
    iv: bytes = DEFAULT_IV


@cache
def _schools() -> tuple[SchoolEntry, ...]:
    resource = files("litgleaner.infra").joinpath("data/webvpn_schools.json")
    data = json.loads(resource.read_text(encoding="utf-8"))
    entries = []
    for province, schools in data.items():
        for name, info in schools.items():
            if host := info.get("host"):
                key = info.get("crypto_key", "").encode() or DEFAULT_KEY
                entries.append(
                    SchoolEntry(
                        name,
                        province,
                        host,
                        info.get("type", "webvpn"),
                        key,
                        info.get("crypto_iv", "").encode() or key,
                    )
                )
    return tuple(entries)


def search_schools(query: str, limit: int = 20) -> tuple[SchoolEntry, ...]:
    query = query.strip().casefold()
    matches = [
        entry
        for entry in _schools()
        if any(query in value.casefold() for value in (entry.name, entry.province, entry.host))
    ]
    matches.sort(key=lambda entry: entry.name.casefold() != query)
    return tuple(matches[: max(0, limit)])


def get_school(name: str) -> SchoolEntry | None:
    return next(
        (entry for entry in _schools() if entry.name.casefold() == name.strip().casefold()), None
    )


def public_url(url: str, *, https_only: bool = True) -> SplitResult:
    if any(char.isspace() or char == "\\" or ord(char) < 32 for char in url):
        raise ValueError("Invalid campus or article URL")
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    schemes = ("https",) if https_only else ("https", "http")
    if (
        parsed.scheme not in schemes
        or parsed.username is not None
        or not _HOST.fullmatch(host)
        or host.endswith(_PRIVATE_SUFFIXES)
        or parsed.port == 0
    ):
        raise ValueError("Expected a public URL without credentials")
    return parsed


def validate_gateway(value: str, *, webvpn: bool, resolve: bool = False) -> str:
    if webvpn and "://" not in value:
        value = f"https://{value}"
    parsed = public_url(value)
    if parsed.fragment or (webvpn and (parsed.query or parsed.path not in ("", "/"))):
        raise ValueError("Invalid campus gateway URL")
    if resolve:
        host = parsed.hostname or ""
        addresses = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
        if not addresses or any(
            not ipaddress.ip_address(str(record[4][0])).is_global for record in addresses
        ):
            raise ValueError("Campus gateway must resolve to public addresses")
    return value.rstrip("/") if webvpn else value


def convert_webvpn_url(
    url: str, base_host: str, key: bytes = DEFAULT_KEY, iv: bytes = DEFAULT_IV
) -> str:
    target = public_url(url, https_only=False)
    base = validate_gateway(base_host, webvpn=True)
    if target.netloc == urlsplit(base).netloc:
        return url
    host = (target.hostname or "").encode()
    encrypted = (iv + encrypt_aes_128_cfb(host, key, iv)).hex()
    scheme = f"{target.scheme}-{target.port}" if target.port else target.scheme
    suffix = target.path or "/"
    if target.query:
        suffix += f"?{target.query}"
    if target.fragment:
        suffix += f"#{target.fragment}"
    return f"{base}/{scheme}/{encrypted}{suffix}"


def rewrite_campus_url(
    url: str,
    *,
    webvpn_host: str | None = None,
    key: bytes = DEFAULT_KEY,
    iv: bytes = DEFAULT_IV,
    ezproxy_prefix: str | None = None,
) -> str:
    target = public_url(url, https_only=False)
    if webvpn_host:
        return convert_webvpn_url(url, webvpn_host, key, iv)
    if ezproxy_prefix:
        prefix = validate_gateway(ezproxy_prefix, webvpn=False)
        if target.netloc != urlsplit(prefix).netloc:
            return prefix + quote(url, safe="")
    return url
