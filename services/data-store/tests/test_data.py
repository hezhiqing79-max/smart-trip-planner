import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    import app.main as m
    importlib.reload(m)
    with TestClient(m.app) as c:
        yield c


TRIP = {"owner": "alice", "city": "Trento", "start_date": "2026-12-10", "days": 2,
        "document": {"itinerary": {"days": []}}}


def test_user_lifecycle(client):
    r = client.post("/users", json={"username": "alice", "password_hash": "pbkdf2$xxxxxxxx"})
    assert r.status_code == 201
    assert r.headers["Location"] == "/users/alice"
    assert client.post("/users", json={"username": "alice", "password_hash": "pbkdf2$xxxxxxxx"}).status_code == 409
    assert client.get("/users/alice").json()["password_hash"] == "pbkdf2$xxxxxxxx"
    assert client.get("/users/bob").status_code == 404


def test_trip_crud_and_etag(client):
    client.post("/users", json={"username": "alice", "password_hash": "pbkdf2$xxxxxxxx"})
    r = client.post("/trips", json=TRIP)
    assert r.status_code == 201
    tid = r.json()["id"]
    assert r.headers["Location"] == f"/trips/{tid}"

    g = client.get(f"/trips/{tid}")
    etag = g.headers["ETag"]
    assert client.get(f"/trips/{tid}", headers={"If-None-Match": etag}).status_code == 304

    updated = dict(TRIP, document={"itinerary": {"days": [1]}})
    assert client.put(f"/trips/{tid}", json=updated, headers={"If-Match": '"stale"'}).status_code == 412
    p = client.put(f"/trips/{tid}", json=updated, headers={"If-Match": etag})
    assert p.status_code == 200 and p.json()["document"]["itinerary"]["days"] == [1]

    assert [t["id"] for t in client.get("/trips", params={"owner": "alice"}).json()] == [tid]
    assert client.get("/trips", params={"owner": "bob"}).json() == []
    assert client.delete(f"/trips/{tid}").status_code == 204
    assert client.get(f"/trips/{tid}").status_code == 404


def test_trip_unknown_owner(client):
    assert client.post("/trips", json=dict(TRIP, owner="ghost")).status_code == 422


def test_head_returns_metadata_only(client):
    client.post("/users", json={"username": "alice", "password_hash": "pbkdf2$xxxxxxxx"})
    tid = client.post("/trips", json=TRIP).json()["id"]
    h = client.head(f"/trips/{tid}")
    assert h.status_code == 200 and h.headers["ETag"] and h.content == b""
    assert client.head("/trips/999").status_code == 404
