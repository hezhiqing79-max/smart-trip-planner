import pytest
from fastapi.testclient import TestClient

import app.main as m

client = TestClient(m.app)

ELEMENTS = [
    {"type": "node", "id": 1, "lat": 46.07, "lon": 11.12,
     "tags": {"name": "Museo", "tourism": "museum", "wikidata": "Q1"}},
    {"type": "way", "id": 2, "center": {"lat": 46.071, "lon": 11.121},
     "tags": {"name": "Parco", "leisure": "park"}},
    {"type": "node", "id": 3, "lat": 46.07, "lon": 11.12, "tags": {"tourism": "museum"}},  # no name
    {"type": "node", "id": 4, "lat": 46.07, "lon": 11.12, "tags": {"name": "Shop", "shop": "bakery"}},
]


@pytest.fixture(autouse=True)
def tmp_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(m, "OFFLINE", False)


def test_normalise_filters_and_maps_categories():
    pois = m.normalise(ELEMENTS, 46.07, 11.12)
    assert [(p.id, p.category, p.notable) for p in pois] == [("node/1", "museum", True), ("way/2", "park", False)]


def test_pois_uses_first_successful_mirror_and_caches(monkeypatch):
    calls = []

    async def fake_race(query, key):
        calls.append(query)
        return ELEMENTS, "https://mirror.example/api"

    monkeypatch.setattr(m, "_race_overpass", fake_race)
    r = client.get("/pois", params={"lat": 46.07, "lon": 11.12})
    assert r.status_code == 200 and r.json()["source"] == "overpass (mirror.example)"
    assert r.json()["pois"][0]["name"] == "Museo"  # notable first
    r2 = client.get("/pois", params={"lat": 46.07, "lon": 11.12})
    assert r2.json()["source"] == "cache" and len(calls) == 1


def test_pois_falls_back_to_fixture(monkeypatch):
    async def failing(query, key):
        raise RuntimeError("down")

    monkeypatch.setattr(m, "_race_overpass", failing)
    r = client.get("/pois", params={"lat": 46.0664, "lon": 11.1257})  # Trento
    assert r.status_code == 200 and r.json()["source"] == "fixture" and r.json()["count"] > 10
    far = client.get("/pois", params={"lat": 0.0, "lon": 0.0})
    assert far.status_code == 502


def test_geocode_offline_fixture(monkeypatch):
    monkeypatch.setattr(m, "OFFLINE", True)
    r = client.get("/geocode", params={"q": "Trento"})
    assert r.status_code == 200 and r.json()["source"] == "fixture"
    assert client.get("/geocode", params={"q": "Atlantis"}).status_code == 404


def test_slow_provider_serves_fixture_then_warms_cache(monkeypatch):
    """Wait budget expires -> fixture now; the background fetch fills the cache for next time."""
    import asyncio

    async def slow(query, key):
        await asyncio.sleep(0.3)
        m._cache_put(key, ELEMENTS)
        return ELEMENTS, "https://slow.example/api"

    monkeypatch.setattr(m, "_race_overpass", slow)
    monkeypatch.setattr(m, "OVERPASS_WAIT_S", 0.05)
    with TestClient(m.app) as c:  # one event loop for both requests
        first = c.get("/pois", params={"lat": 46.0664, "lon": 11.1257})
        assert first.json()["source"] == "fixture"
        c.portal.call(asyncio.sleep, 0.5)  # let the background fetch finish
        second = c.get("/pois", params={"lat": 46.0664, "lon": 11.1257})
        assert second.json()["source"] == "cache"


def test_overpass_error_with_http_200_is_rejected():
    """Overpass signals server-side timeouts as 200 + empty elements + remark."""
    timed_out = {"elements": [], "remark": 'runtime error: Query timed out in "query" at line 1 after 28 seconds.'}
    with pytest.raises(ValueError):
        m._elements(timed_out)
    assert m._elements({"elements": ELEMENTS}) == ELEMENTS


def test_race_skips_failed_mirror_answer(monkeypatch):
    """A mirror answering fast with a timeout remark must not win over a slower good one."""
    import asyncio
    import httpx

    def handler(request: httpx.Request):
        if request.url.host == "bad.example":
            return httpx.Response(200, json={"elements": [], "remark": "runtime error: Query timed out"})
        return httpx.Response(200, json={"elements": ELEMENTS})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(m.httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(m, "OVERPASS_URLS", ["https://bad.example/api", "https://good.example/api"])
    elements, url = asyncio.run(m._race_overpass("q", "k"))
    assert url == "https://good.example/api" and elements == ELEMENTS
