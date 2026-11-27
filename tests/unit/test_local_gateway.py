import json

import httpx
import pytest

from litgleaner.infra.local_gateway import DEFAULT_PORT, detect_local_gateway


@pytest.mark.parametrize("port", [None, 48761])
def test_gateway_uses_only_loopback_port_and_ignores_other_fields(tmp_path, monkeypatch, port):
    settings = tmp_path / "magpie-settings"
    monkeypatch.setenv("LITGLEANER_MAGPIE_SETTINGS", str(settings))
    if port is not None:
        settings.write_text(json.dumps({"port": port, "host": "example.test", "key": "private"}))
    original = settings.read_bytes() if settings.exists() else None
    expected_port = port or DEFAULT_PORT

    def handle(request):
        assert request.method == "GET"
        assert request.url == f"http://127.0.0.1:{expected_port}/api/hello"
        assert "Authorization" not in request.headers
        assert request.extensions["timeout"]["read"] <= 1
        return httpx.Response(200, json={"name": "magpie", "key": "unrelated"})

    view = detect_local_gateway(transport=httpx.MockTransport(handle))
    assert view is not None
    assert (view.name, view.port) == ("Magpie", expected_port)
    assert view.base_url == f"http://127.0.0.1:{expected_port}/v1"
    assert view.suggested_api_key == "magpie-litgleaner"
    assert (settings.read_bytes() if settings.exists() else None) == original


@pytest.mark.parametrize("raw", ["{", "[]", '{"port":true}', '{"port":65536}', '{"port":"3425"}'])
def test_invalid_settings_do_not_trigger_a_probe(tmp_path, monkeypatch, raw):
    settings = tmp_path / "settings.json"
    settings.write_text(raw)
    monkeypatch.setenv("LITGLEANER_MAGPIE_SETTINGS", str(settings))
    transport = httpx.MockTransport(lambda _: pytest.fail("invalid settings triggered a probe"))
    assert detect_local_gateway(transport=transport) is None


@pytest.mark.parametrize("failure", ["timeout", "wrong-app", "redirect", "invalid-json"])
def test_unavailable_gateway_is_quiet(tmp_path, monkeypatch, failure):
    monkeypatch.setenv("LITGLEANER_MAGPIE_SETTINGS", str(tmp_path / "missing"))

    def handle(request):
        if failure == "timeout":
            raise httpx.ConnectTimeout("offline", request=request)
        assert request.url.path == "/api/hello"
        if failure == "redirect":
            return httpx.Response(302, headers={"Location": "http://example.test/api/hello"})
        if failure == "invalid-json":
            return httpx.Response(200, text="<!doctype html>")
        return httpx.Response(200, json={"name": "different"})

    assert detect_local_gateway(transport=httpx.MockTransport(handle)) is None
