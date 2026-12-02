"""Orchestration tests: every downstream service is faked with httpx.MockTransport."""
import json
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

import app.main as m

TODAY = date.today()


class FakeServices:
    def __init__(self):
        self.trips: dict[int, dict] = {}
        self.weather_up = True
        self.rain_day1 = False
        self.calls: list[str] = []

    def day(self, i, rainy):
        return {"date": (TODAY + timedelta(days=i)).isoformat(), "weather_code": 63 if rainy else 0,
                "summary": "rain" if rainy else "clear sky", "tmax": 20, "tmin": 10,
                "precip_prob": 90 if rainy else 0, "precip_mm": 10 if rainy else 0, "wind_kmh": 5}

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, path, meth = req.url.host, req.url.path, req.method
        self.calls.append(f"{host} {meth} {path}")
        body = json.loads(req.content) if req.content else None
        if host == "logic-auth" and path == "/introspect":
            ok = body["token"] in ("tok-alice", "tok-bob")
            return httpx.Response(200, json={"active": ok, "sub": body["token"][4:] if ok else None})
        if host == "adapter-geo" and path == "/geocode":
            if req.url.params["q"] == "Atlantis":
                return httpx.Response(404, json={"detail": "not found"})
            return httpx.Response(200, json={"name": "Trento", "display_name": "Trento, Italia",
                                             "lat": 46.07, "lon": 11.12, "source": "nominatim"})
        if host == "adapter-geo" and path == "/pois":
            return httpx.Response(200, json={"source": "overpass (x)", "pois": [
                {"id": "n1", "name": "Museo", "category": "museum", "lat": 46.071, "lon": 11.121, "notable": True},
                {"id": "n2", "name": "Parco", "category": "park", "lat": 46.072, "lon": 11.122, "notable": False},
            ]})
        if host == "adapter-weather":
            if not self.weather_up:
                return httpx.Response(502, json={"detail": "down"})
            n = int(req.url.params["days"])
            return httpx.Response(200, json={"source": "open-meteo",
                                             "days": [self.day(i, i == 1 and self.rain_day1) for i in range(n)]})
        if host == "logic-planner":  # simplified stand-in (real rules are tested in logic-planner)
            if path == "/scores":
                return httpx.Response(200, json={"days": [
                    {"date": d["date"], "outdoor_score": 20 if d["weather_code"] == 63 else 95,
                     "label": "poor" if d["weather_code"] == 63 else "great", "reasons": [], "summary": d["summary"]}
                    for d in body["days"]]})
            if path == "/itineraries":
                days = [{"date": d["date"], "outdoor_score": d["outdoor_score"], "label": d["label"],
                         "stops": [{"order": 1, "poi": body["pois"][0 if d["label"] == "poor" else 1],
                                    "setting": "x", "visit_minutes": 30, "leg_km": 0.1}],
                         "walking_km": 0.1, "total_minutes": 30, "notes": []} for d in body["days"]]
                return httpx.Response(200, json={"days": days, "candidates_considered": 2,
                                                 "unassigned": 0, "strategy": "test"})
        if host == "data-store":
            if path == "/trips" and meth == "POST":
                tid = len(self.trips) + 1
                self.trips[tid] = {**body, "id": tid, "href": f"/trips/{tid}",
                                   "created_at": "t0", "updated_at": "t0"}
                return httpx.Response(201, json=self.trips[tid])
            if path == "/trips" and meth == "GET":
                return httpx.Response(200, json=[t for t in self.trips.values()
                                                 if t["owner"] == req.url.params["owner"]])
            tid = int(path.split("/")[-1])
            if tid not in self.trips:
                return httpx.Response(404, json={"detail": "nf"})
            if meth == "GET":
                return httpx.Response(200, json=self.trips[tid], headers={"ETag": '"v1"'})
            if meth == "PUT":
                self.trips[tid] = {**self.trips[tid], **body, "updated_at": "t1"}
                return httpx.Response(200, json=self.trips[tid])
            if meth == "DELETE":
                del self.trips[tid]
                return httpx.Response(204)
        return httpx.Response(500, json={"detail": f"unexpected {meth} {host}{path}"})


@pytest.fixture()
def env():
    fake = FakeServices()
    m.AUTH_URL, m.DATA_URL, m.PLANNER_URL = "http://logic-auth", "http://data-store", "http://logic-planner"
    m.GEO_URL, m.WEATHER_URL = "http://adapter-geo", "http://adapter-weather"
    m.app.state.transport = httpx.MockTransport(fake)
    with TestClient(m.app) as c:
        yield c, fake


ALICE = {"Authorization": "Bearer tok-alice"}
BOB = {"Authorization": "Bearer tok-bob"}


def test_requires_authentication(env):
    c, _ = env
    assert c.post("/plans", json={"city": "Trento"}).status_code == 401
    assert c.post("/plans", json={"city": "Trento"}, headers={"Authorization": "Bearer nope"}).status_code == 401


def test_plan_scenario_composes_all_layers(env):
    c, fake = env
    r = c.post("/plans", json={"city": "Trento", "days": 2, "interests": ["culture"]}, headers=ALICE)
    assert r.status_code == 201, r.text
    plan = r.json()
    assert r.headers["Location"] == f"/plans/{plan['id']}"
    services = [s["service"] for s in plan["orchestration"]["steps"]]
    assert services[0] == "logic-auth" and services[1] == "adapter-geo"
    assert set(services[2:4]) == {"adapter-weather", "adapter-geo"}  # parallel pair
    assert services[4:] == ["logic-planner", "logic-planner", "data-store"]
    assert len(plan["days"]) == 2 and plan["warnings"] == []
    assert plan["sources"]["weather"] == "open-meteo"


def test_unknown_city_is_404(env):
    c, _ = env
    assert c.post("/plans", json={"city": "Atlantis"}, headers=ALICE).status_code == 404


def test_weather_outage_degrades_gracefully(env):
    c, fake = env
    fake.weather_up = False
    r = c.post("/plans", json={"city": "Trento", "days": 2}, headers=ALICE)
    assert r.status_code == 201
    assert r.json()["days"][0]["label"] == "unknown"
    assert "Weather forecast unavailable" in r.json()["warnings"][0]
    assert "logic-planner POST /scores" not in " ".join(fake.calls)


def test_ownership_and_listing(env):
    c, _ = env
    pid = c.post("/plans", json={"city": "Trento", "days": 1}, headers=ALICE).json()["id"]
    assert [p["id"] for p in c.get("/plans", headers=ALICE).json()] == [pid]
    assert c.get("/plans", headers=BOB).json() == []
    assert c.get(f"/plans/{pid}", headers=BOB).status_code == 403
    assert c.delete(f"/plans/{pid}", headers=BOB).status_code == 403
    assert c.get(f"/plans/{pid}", headers=ALICE).status_code == 200
    assert c.delete(f"/plans/{pid}", headers=ALICE).status_code == 204
    assert c.get(f"/plans/{pid}", headers=ALICE).status_code == 404


def test_refresh_scenario_reports_changes(env):
    c, fake = env
    pid = c.post("/plans", json={"city": "Trento", "days": 2}, headers=ALICE).json()["id"]
    same = c.post(f"/plans/{pid}/refresh", headers=ALICE).json()
    assert same["changed"] is False
    fake.rain_day1 = True  # forecast changes: day 2 turns rainy
    r = c.post(f"/plans/{pid}/refresh", headers=ALICE)
    assert r.status_code == 200
    out = r.json()
    assert out["changed"] is True and len(out["changes"]) == 1
    ch = out["changes"][0]
    assert ch["new_label"] == "poor" and ch["added"] == ["Museo"] and ch["removed"] == ["Parco"]
    steps = [s["step"] for s in out["plan"]["orchestration"]["steps"]]
    assert steps == ["0 authenticate", "1 load plan", "2 fresh forecast", "3 score days",
                     "4 rebuild itinerary", "5 update plan"]


def test_downstream_unreachable_is_503(env):
    c, _ = env

    def broken(req):
        raise httpx.ConnectError("refused")

    m.app.state.http._transport = httpx.MockTransport(broken)
    r = c.post("/plans", json={"city": "Trento"}, headers=ALICE)
    assert r.status_code == 503 and "logic-auth" in r.json()["detail"]
