import json

import httpx
import pytest
from fastapi.testclient import TestClient

import app.main as m


@pytest.fixture()
def client(monkeypatch):
    """Replace the data-store with an in-memory fake via httpx.MockTransport."""
    users: dict[str, dict] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/users":
            u = json.loads(request.content)
            if u["username"] in users:
                return httpx.Response(409)
            users[u["username"]] = u
            return httpx.Response(201, json={"username": u["username"], "created_at": "now"})
        if request.method == "GET" and request.url.path.startswith("/users/"):
            name = request.url.path.split("/")[-1]
            if name not in users:
                return httpx.Response(404)
            return httpx.Response(200, json={**users[name], "created_at": "now"})
        return httpx.Response(500)

    monkeypatch.setattr(m, "data_client",
                        lambda: httpx.Client(base_url="http://fake", transport=httpx.MockTransport(handler)))
    return TestClient(m.app)


def test_hashing_roundtrip():
    h = m.hash_password("secret123")
    assert h.startswith("pbkdf2_sha256$")
    assert m.verify_password("secret123", h)
    assert not m.verify_password("wrong", h)
    assert not m.verify_password("x", "garbage")


def test_register_login_introspect(client):
    cred = {"username": "alice", "password": "secret123"}
    assert client.post("/users", json=cred).status_code == 201
    assert client.post("/users", json=cred).status_code == 409

    assert client.post("/tokens", json={**cred, "password": "wrongpw"}).status_code == 401
    tok = client.post("/tokens", json=cred).json()["access_token"]

    ok = client.post("/introspect", json={"token": tok}).json()
    assert ok["active"] is True and ok["sub"] == "alice"
    assert client.post("/introspect", json={"token": tok + "x"}).json() == {"active": False, "sub": None, "exp": None}
