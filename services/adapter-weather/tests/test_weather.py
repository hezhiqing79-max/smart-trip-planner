from datetime import date, timedelta

import httpx
from fastapi.testclient import TestClient

import app.main as m

client = TestClient(m.app)


def test_normalises_open_meteo(monkeypatch):
    start = date.today() + timedelta(days=1)
    payload = {
        "latitude": 46.07, "longitude": 11.12, "timezone": "Europe/Rome",
        "daily": {
            "time": [start.isoformat(), (start + timedelta(days=1)).isoformat()],
            "weather_code": [0, 63],
            "temperature_2m_max": [21.0, 12.5],
            "temperature_2m_min": [10.0, 7.0],
            "precipitation_sum": [0.0, 8.2],
            "precipitation_probability_max": [5, 90],
            "wind_speed_10m_max": [7.0, 18.0],
        },
    }
    monkeypatch.setattr(m.httpx, "get", lambda *a, **k: httpx.Response(
        200, json=payload, request=httpx.Request("GET", "http://x")))
    m._cache.clear()
    r = client.get("/forecast", params={"lat": 46.07, "lon": 11.12, "start_date": start.isoformat(), "days": 2})
    assert r.status_code == 200
    days = r.json()["days"]
    assert days[0]["summary"] == "clear sky"
    assert days[1]["precip_mm"] == 8.2 and days[1]["summary"] == "rain"


def test_upstream_failure_is_502(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(m.httpx, "get", boom)
    m._cache.clear()
    r = client.get("/forecast", params={"lat": 1, "lon": 2, "days": 1})
    assert r.status_code == 502


def test_rejects_past_dates():
    r = client.get("/forecast", params={"lat": 1, "lon": 2, "start_date": "2000-01-01"})
    assert r.status_code == 422


def test_offline_mode_is_deterministic(monkeypatch):
    monkeypatch.setattr(m, "OFFLINE", True)
    p = {"lat": 46.07, "lon": 11.12, "days": 3}
    a, b = client.get("/forecast", params=p).json(), client.get("/forecast", params=p).json()
    assert a == b and len(a["days"]) == 3 and a["source"] == "offline-synthetic"
