import pytest
from fastapi.testclient import TestClient

from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity

BASE = "/api/preferences"


@pytest.fixture
def client(harness):
    security = LocalSecurity(48123, launch_token="preferences-test")
    with TestClient(
        create_app(harness.ctx, security, None), base_url="http://127.0.0.1:48123"
    ) as result:
        yield result


def login(client):
    assert (
        client.get(
            "/launch", params={"token": "preferences-test"}, follow_redirects=False
        ).status_code
        == 303
    )
    return {"X-CSRF-Token": client.get("/api/session").json()["csrf_token"]}


def test_api_round_trip(client):
    headers = login(client)
    assert client.get(BASE).json() == {}
    for value in ({"items": [1, True, None, "中文"]}, None, False, 1.5, "dark"):
        response = client.put(f"{BASE}/ui:theme", json={"value": value}, headers=headers)
        assert response.status_code == 204, response.text
        assert response.content == b""
        assert client.get(BASE).json() == {"ui:theme": value}
    for _ in range(2):
        response = client.delete(f"{BASE}/ui:theme", headers=headers)
        assert response.status_code == 204
        assert response.content == b""
    assert client.get(BASE).json() == {}


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_writes_require_session_and_csrf(client, method):
    path = f"{BASE}/theme"
    kwargs = {"json": {"value": "dark"}} if method == "PUT" else {}
    assert client.request(method, path, **kwargs).status_code == 401
    login(client)
    assert client.request(method, path, **kwargs).status_code == 403
    assert (
        client.request(method, path, headers={"X-CSRF-Token": "wrong"}, **kwargs).status_code == 403
    )
    assert client.get(BASE).json() == {}


@pytest.mark.parametrize(
    "key,body",
    [
        ("Bad", {"value": True}),
        ("_key", {"value": None}),
        ("a" * 121, {"value": None}),
        ("theme", {}),
        ("theme", {"value": "中" * 5461}),
        ("theme", {"value": True, "extra": True}),
    ],
)
def test_api_validation(client, key, body):
    response = client.put(f"{BASE}/{key}", json=body, headers=login(client))
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "invalid_request"
    assert client.get(BASE).json() == {}


def test_api_capacity_and_invalid_delete(client, harness):
    headers = login(client)
    with harness.ctx.store.atomic():
        for index in range(500):
            harness.ctx.store.preferences.put(f"key{index}", None, "now")
    assert client.put(f"{BASE}/new", json={"value": 0}, headers=headers).status_code == 422
    assert client.put(f"{BASE}/key0", json={"value": 0}, headers=headers).status_code == 204
    assert client.delete(f"{BASE}/Bad", headers=headers).status_code == 422
    assert client.delete(f"{BASE}/key1", headers=headers).status_code == 204
    assert client.put(f"{BASE}/new", json={"value": 0}, headers=headers).status_code == 204
