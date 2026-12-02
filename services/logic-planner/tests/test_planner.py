from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

SUNNY = {"date": "2026-12-10", "weather_code": 0, "tmax": 22, "tmin": 12,
         "precip_prob": 0, "precip_mm": 0, "wind_kmh": 8}
RAINY = {"date": "2026-12-11", "weather_code": 63, "tmax": 11, "tmin": 6,
         "precip_prob": 90, "precip_mm": 12, "wind_kmh": 20}
STORM = {"date": "2026-12-12", "weather_code": 95, "tmax": 25, "tmin": 18,
         "precip_prob": 80, "precip_mm": 5, "wind_kmh": 45}

ORIGIN = {"lat": 46.07, "lon": 11.12}
POIS = [
    {"id": "n1", "name": "City Museum", "category": "museum", "lat": 46.071, "lon": 11.121, "notable": True},
    {"id": "n2", "name": "Hill Viewpoint", "category": "viewpoint", "lat": 46.075, "lon": 11.13, "notable": True},
    {"id": "n3", "name": "Town Park", "category": "park", "lat": 46.068, "lon": 11.118},
    {"id": "n4", "name": "Art Gallery", "category": "gallery", "lat": 46.072, "lon": 11.119},
    {"id": "n5", "name": "Old Castle", "category": "castle", "lat": 46.073, "lon": 11.125, "notable": True},
    {"id": "n6", "name": "Town Park", "category": "park", "lat": 46.0681, "lon": 11.1181},  # duplicate
]


def test_scores_rank_sunny_above_rainy_and_storm():
    r = client.post("/scores", json={"days": [SUNNY, RAINY, STORM]})
    assert r.status_code == 200
    s = {d["date"]: d for d in r.json()["days"]}
    assert s["2026-12-10"]["label"] == "great"
    assert s["2026-12-10"]["outdoor_score"] == 100
    assert s["2026-12-11"]["label"] == "poor"
    assert any("thunderstorms" in x for x in s["2026-12-12"]["reasons"])
    assert s["2026-12-12"]["outdoor_score"] < s["2026-12-10"]["outdoor_score"]


def test_scores_validation_error():
    r = client.post("/scores", json={"days": []})
    assert r.status_code == 422


def _itinerary(interests=None, cap=3):
    days = client.post("/scores", json={"days": [SUNNY, RAINY]}).json()["days"]
    body = {"origin": ORIGIN, "days": days, "pois": POIS,
            "interests": interests or [], "max_stops_per_day": cap}
    r = client.post("/itineraries", json=body)
    assert r.status_code == 200
    return r.json()


def test_outdoor_on_sunny_day_indoor_on_rainy_day():
    plan = _itinerary()
    sunny, rainy = plan["days"]
    sunny_settings = {s["setting"] for s in sunny["stops"]}
    rainy_settings = {s["setting"] for s in rainy["stops"]}
    assert "indoor" not in sunny_settings
    assert "outdoor" not in rainy_settings
    assert {s["poi"]["name"] for s in rainy["stops"]} >= {"City Museum", "Art Gallery"}


def test_duplicates_removed_and_orders_sequential():
    plan = _itinerary(cap=5)
    names = [s["poi"]["name"] for d in plan["days"] for s in d["stops"]]
    assert names.count("Town Park") == 1
    for d in plan["days"]:
        assert [s["order"] for s in d["stops"]] == list(range(1, len(d["stops"]) + 1))


def test_interest_filter():
    plan = _itinerary(interests=["nature"])
    cats = {s["poi"]["category"] for d in plan["days"] for s in d["stops"]}
    assert cats <= {"park", "garden", "viewpoint"}


def test_categories_endpoint():
    r = client.get("/categories")
    assert r.status_code == 200
    assert r.json()["categories"]["museum"]["setting"] == "indoor"


def test_indoor_places_are_spread_when_all_days_are_great():
    sunny2 = dict(SUNNY, date="2026-12-11")
    days = client.post("/scores", json={"days": [SUNNY, sunny2]}).json()["days"]
    museums = [{"id": f"m{i}", "name": f"Museum {i}", "category": "museum",
                "lat": 46.07 + i / 1000, "lon": 11.12} for i in range(4)]
    r = client.post("/itineraries", json={"origin": ORIGIN, "days": days, "pois": museums,
                                          "max_stops_per_day": 4}).json()
    assert [len(d["stops"]) for d in r["days"]] == [2, 2]
