import pytest
from fastapi import FastAPI, HTTPException, Response
from fastapi.testclient import TestClient

from litgleaner.infra import cjk_fonts
from litgleaner.server import fonts
from litgleaner.server.fonts import install_font_routes
from litgleaner.server.security import SESSION_COOKIE, LocalSecurity, install_guard

FONT_PATH = "/api/fonts/cjk-fallback"
CACHE = "private, max-age=86400"


@pytest.fixture
def font_api(tmp_path, monkeypatch):
    font = tmp_path / "font.ttf"
    font.write_bytes(b"temporary font")
    monkeypatch.setenv("LITGLEANER_CJK_FONT", str(font))
    monkeypatch.setattr(cjk_fonts, "system_font_paths", lambda: ())
    app = FastAPI()
    security = LocalSecurity(8765)
    install_font_routes(app)

    @app.api_route("/api/font-test-other", methods=["GET", "POST"])
    def other():
        return Response(headers={"Cache-Control": CACHE})

    install_guard(app, security)
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        yield client, security, font


def authenticate(client, security):
    session = security.new_session()
    client.cookies.set(SESSION_COOKIE, session)
    return {"X-CSRF-Token": security.csrf_token(session)}


def test_authenticated_font_uses_private_cache_and_security_headers(font_api):
    client, security, _ = font_api
    authenticate(client, security)
    response = client.get(FONT_PATH)
    assert response.status_code == 200
    assert response.content == b"temporary font"
    assert response.headers["content-type"] == "font/ttf"
    assert response.headers["cache-control"] == CACHE
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "font-src 'self'" in response.headers["content-security-policy"]


@pytest.mark.parametrize("origin", ["http://127.0.0.1:8765", "http://localhost:8765"])
def test_same_origin_font_get_does_not_require_csrf(font_api, origin):
    client, security, _ = font_api
    authenticate(client, security)
    response = client.get(FONT_PATH, headers={"Origin": origin})
    assert response.status_code == 200
    assert response.headers["cache-control"] == CACHE


def test_font_failure_cannot_opt_into_cache(font_api, monkeypatch):
    client, security, _ = font_api
    authenticate(client, security)

    def fail():
        raise HTTPException(503, "unavailable", headers={"Cache-Control": CACHE})

    monkeypatch.setattr(fonts, "load_cjk_font", fail)
    response = client.get(FONT_PATH)
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("suffix,media", [(".otf", "font/otf"), (".ttc", "font/collection")])
def test_font_media_types(font_api, monkeypatch, suffix, media):
    client, security, font = font_api
    replacement = font.with_suffix(suffix)
    font.rename(replacement)
    monkeypatch.setenv("LITGLEANER_CJK_FONT", str(replacement))
    authenticate(client, security)
    response = client.get(FONT_PATH)
    assert response.status_code == 200
    assert response.headers["content-type"] == media


@pytest.mark.parametrize("symlink", [False, True])
def test_unavailable_font_returns_empty_uncached_204(font_api, symlink):
    client, security, font = font_api
    font.unlink()
    if symlink:
        target = font.with_name("target.ttf")
        target.write_bytes(b"must not serve")
        font.symlink_to(target)
    authenticate(client, security)
    response = client.get(FONT_PATH)
    assert response.status_code == 204
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("session", [None, "invalid"])
def test_font_requires_valid_session(font_api, session):
    client, _, _ = font_api
    if session:
        client.cookies.set(SESSION_COOKIE, session)
    response = client.get(FONT_PATH)
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"


def test_unauthenticated_request_does_not_probe_fonts(font_api, monkeypatch):
    client, _, _ = font_api

    def forbidden_probe():
        pytest.fail("Font files must not be probed before session authentication")

    monkeypatch.setattr(fonts, "load_cjk_font", forbidden_probe)
    assert client.get(FONT_PATH).status_code == 401


def test_unreadable_font_returns_204(font_api, monkeypatch):
    client, security, _ = font_api
    authenticate(client, security)

    def denied_open(path, flags):
        raise PermissionError("font is not readable")

    monkeypatch.setattr(cjk_fonts.os, "open", denied_open)
    response = client.get(FONT_PATH)
    assert response.status_code == 204
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "headers,status",
    [({"Origin": "https://evil.invalid"}, 403), ({"Host": "evil.invalid"}, 400)],
)
def test_font_rejects_foreign_origin_and_host_without_caching(font_api, headers, status):
    client, security, _ = font_api
    authenticate(client, security)
    response = client.get(FONT_PATH, headers=headers)
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"


def test_expired_session_cannot_fetch_font(font_api):
    client, security, _ = font_api
    authenticate(client, security)
    security._now = lambda: float("inf")
    response = client.get(FONT_PATH)
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"


def test_font_exception_does_not_weaken_csrf_or_other_api_cache(font_api):
    client, security, _ = font_api
    csrf = authenticate(client, security)
    for headers, status in [({}, 403), ({"X-CSRF-Token": "wrong"}, 403), (csrf, 200)]:
        response = client.post("/api/font-test-other", headers=headers)
        assert response.status_code == status
        assert response.headers["cache-control"] == "no-store"
    response = client.get("/api/font-test-other")
    assert response.headers["cache-control"] == "no-store"
    response = client.post(FONT_PATH, headers=csrf)
    assert response.status_code == 405
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "path",
    ["/api/fonts/cjk", "/api/fonts/cjk-fallback/", "/api/fonts/cjk-fallback-missing"],
)
def test_font_cache_exception_requires_exact_path(font_api, path):
    client, security, _ = font_api
    authenticate(client, security)
    response = client.get(path, follow_redirects=False)
    assert response.status_code in {307, 404}
    assert response.headers["cache-control"] == "no-store"


def test_old_font_path_is_not_registered(font_api):
    client, security, _ = font_api
    authenticate(client, security)
    response = client.get("/api/fonts/cjk", follow_redirects=False)
    assert response.status_code == 404
    assert response.headers["cache-control"] == "no-store"


def test_font_head_probes_availability_without_body(font_api):
    client, security, font = font_api
    authenticate(client, security)
    ok = client.head(FONT_PATH)
    assert ok.status_code == 200
    assert ok.content == b""
    assert ok.headers["content-type"] == "font/ttf"

    font.unlink()
    missing = client.head(FONT_PATH)
    assert missing.status_code == 204
    assert missing.content == b""
    assert missing.headers["cache-control"] == "no-store"
