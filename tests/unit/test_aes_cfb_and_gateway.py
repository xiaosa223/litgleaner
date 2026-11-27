import socket

import pytest

from litgleaner.infra.aes_cfb import encrypt_aes_128_cfb
from litgleaner.infra.campus_gateway import (
    convert_webvpn_url,
    get_school,
    rewrite_campus_url,
    search_schools,
    validate_gateway,
)

KEY = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
IV = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
PLAIN = bytes.fromhex("6bc1bee22e409f96e93d7e117393172aae2d8a571e03ac9c9eb76fac45af8e51")
CIPHER = bytes.fromhex("3b3fd92eb72dad20333449f8e83cfb4ac8a64537a0b3a93fcde3cdad9f1ce58b")


@pytest.mark.parametrize("length", [0, 1, 16, 21, 32])
def test_nist_cfb128_reference_vector_and_partial_block(length):
    assert encrypt_aes_128_cfb(PLAIN[:length], KEY, IV) == CIPHER[:length]


def test_rejects_invalid_key_or_iv():
    with pytest.raises(ValueError, match="16-byte"):
        encrypt_aes_128_cfb(b"x", KEY, b"")


def test_webvpn_preserves_scheme_port_path_query_and_fragment():
    url = "https://journals.example.org:8443/a%2Fb?x=1#figure"
    result = convert_webvpn_url(url, "vpn.example.edu.cn", KEY, IV)
    encrypted = encrypt_aes_128_cfb(b"journals.example.org", KEY, IV)
    assert (
        result == f"https://vpn.example.edu.cn/https-8443/{(IV + encrypted).hex()}/a%2Fb?x=1#figure"
    )
    assert convert_webvpn_url(result, "vpn.example.edu.cn", KEY, IV) == result


def test_school_resource_and_ezproxy_rewrite():
    school = get_school("中国科学技术大学")
    assert school is not None and school.host == "wvpn.ustc.edu.cn"
    assert search_schools("安徽", limit=2)[0] == school
    assert (
        rewrite_campus_url(
            "https://example.org/a?b=2", ezproxy_prefix="https://proxy.example.edu/login?url="
        )
        == "https://proxy.example.edu/login?url=https%3A%2F%2Fexample.org%2Fa%3Fb%3D2"
    )


@pytest.mark.parametrize(
    "value",
    [
        "https://localhost",
        "https://127.0.0.1",
        "https://[::1]",
        "https://2130706433",
        "https://proxy.internal",
        "http://proxy.example.org",
        "https://user@proxy.example.org",
    ],
)
def test_gateway_rejects_unsafe_hosts(value):
    with pytest.raises(ValueError):
        validate_gateway(value, webvpn=False)


def test_gateway_rejects_any_nonpublic_dns_answer(monkeypatch):
    answers = ["93.184.216.34", "192.168.1.2"]
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", (address, 443)) for address in answers
        ],
    )
    with pytest.raises(ValueError, match="public addresses"):
        validate_gateway("proxy.example.edu", webvpn=True, resolve=True)
