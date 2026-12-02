"""Adapter Service: geocoding and points of interest from OpenStreetMap.

* Geocoding: Nominatim (fallback: Open-Meteo geocoding API).
* POIs: Overpass API. Public Overpass mirrors are frequently slow or
  overloaded, so the adapter queries all configured mirrors in parallel and
  keeps the first valid answer, caches results on disk, and if the answer
  does not arrive within OVERPASS_WAIT_S serves a bundled fixture (flagged by
  `source: "fixture"`) while the fetch continues in background to warm the cache.

Consumers only see a normalised contract ({id, name, category, lat, lon,
notable}); OSM tagging details never leave this service.
"""
import asyncio
import hashlib
import json
import math
import os
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query, status
from pydantic import BaseModel

USER_AGENT = os.getenv("USER_AGENT", "SDE-SmartTripPlanner/1.0 (university course project)")
NOMINATIM_URL = os.getenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")
OM_GEOCODE_URL = os.getenv("OM_GEOCODE_URL", "https://geocoding-api.open-meteo.com/v1/search")
OVERPASS_URLS = [u.strip() for u in os.getenv(
    "OVERPASS_URLS",
    "https://overpass-api.de/api/interpreter,"
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter,"
    "https://overpass.kumi.systems/api/interpreter").split(",") if u.strip()]
OVERPASS_WAIT_S = float(os.getenv("OVERPASS_WAIT_S", "20"))   # how long a request waits
OVERPASS_MAX_S = float(os.getenv("OVERPASS_MAX_S", "120"))    # how long a background fetch may run
CACHE_DIR = Path(os.getenv("CACHE_DIR", ".cache"))
CACHE_TTL_S = int(os.getenv("CACHE_TTL_S", str(7 * 24 * 3600)))
OFFLINE = os.getenv("GEO_OFFLINE", "0") == "1"
FIXTURE_DIR = Path(__file__).parent / "fixtures"

app = FastAPI(
    title="adapter-geo",
    version="1.0.0",
    description="Adapter layer. City geocoding and tourist POIs backed by OpenStreetMap "
                "(Nominatim + Overpass).",
)


class Place(BaseModel):
    name: str
    display_name: str
    country: str | None = None
    lat: float
    lon: float
    source: str


class POI(BaseModel):
    id: str
    name: str
    category: str
    lat: float
    lon: float
    notable: bool = False
    distance_km: float


class POIList(BaseModel):
    center: dict
    radius_m: int
    source: str
    count: int
    pois: list[POI]


# ---------------------------------------------------------------- disk cache
def _cache_get(key: str):
    f = CACHE_DIR / f"{hashlib.sha1(key.encode()).hexdigest()}.json"
    if f.exists() and time.time() - f.stat().st_mtime < CACHE_TTL_S:
        return json.loads(f.read_text(encoding="utf-8"))
    return None


def _cache_put(key: str, value) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    f = CACHE_DIR / f"{hashlib.sha1(key.encode()).hexdigest()}.json"
    f.write_text(json.dumps(value), encoding="utf-8")


def _load_fixtures() -> dict:
    out = {}
    for f in FIXTURE_DIR.glob("*.json"):
        out[f.stem] = json.loads(f.read_text(encoding="utf-8"))
    return out


FIXTURES = _load_fixtures()


def _haversine_km(a_lat, a_lon, b_lat, b_lon) -> float:
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


# ---------------------------------------------------------------- geocoding
async def _nominatim(client: httpx.AsyncClient, q: str) -> Place | None:
    r = await client.get(NOMINATIM_URL, params={"q": q, "format": "jsonv2", "limit": 5,
                                                 "featureType": "city", "addressdetails": 1})
    r.raise_for_status()
    hits = r.json()
    if not hits:
        return None
    h = hits[0]
    return Place(name=h.get("name") or q, display_name=h["display_name"],
                 country=(h.get("address") or {}).get("country"),
                 lat=float(h["lat"]), lon=float(h["lon"]), source="nominatim")


async def _open_meteo_geocode(client: httpx.AsyncClient, q: str) -> Place | None:
    r = await client.get(OM_GEOCODE_URL, params={"name": q, "count": 1, "format": "json"})
    r.raise_for_status()
    hits = r.json().get("results") or []
    if not hits:
        return None
    h = hits[0]
    return Place(name=h["name"], display_name=", ".join(x for x in [h["name"], h.get("admin1"), h.get("country")] if x),
                 country=h.get("country"), lat=h["latitude"], lon=h["longitude"], source="open-meteo-geocoding")


@app.get("/health", tags=["ops"])
def health():
    return {"status": "ok", "service": "adapter-geo", "offline": OFFLINE,
            "overpass_mirrors": len(OVERPASS_URLS), "fixtures": sorted(FIXTURES)}


@app.get("/geocode", response_model=Place, tags=["geo"], summary="Resolve a city name to coordinates")
async def geocode(q: str = Query(..., min_length=2, max_length=100, examples=["Trento"])):
    key = q.strip().lower()
    if OFFLINE:
        fx = FIXTURES.get(key)
        if not fx:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Offline mode: no fixture for '{q}'")
        return Place(**fx["place"], source="fixture")

    cached = _cache_get(f"geocode:{key}")
    if cached:
        return Place(**cached)
    async with httpx.AsyncClient(timeout=8.0, headers={"User-Agent": USER_AGENT}) as client:
        place = None
        for provider in (_nominatim, _open_meteo_geocode):
            try:
                place = await provider(client, q)
                break
            except (httpx.HTTPError, ValueError, KeyError):
                continue  # try the next provider
        else:
            fx = FIXTURES.get(key)
            if fx:
                return Place(**fx["place"], source="fixture")
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Geocoding providers unavailable")
    if place is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No city found for '{q}'")
    _cache_put(f"geocode:{key}", place.model_dump())
    return place


# ---------------------------------------------------------------- POIs
def _overpass_query(lat: float, lon: float, radius: int) -> str:
    a = f"(around:{radius},{lat},{lon})"
    return (
        "[out:json][timeout:25];("
        f'nwr["tourism"~"^(museum|gallery|attraction|viewpoint|zoo|aquarium)$"]["name"]{a};'
        f'nwr["historic"~"^(castle|monument|ruins)$"]["name"]{a};'
        f'nwr["historic"="memorial"]["name"]["wikidata"]{a};'
        f'nwr["leisure"~"^(park|garden)$"]["name"]{a};'
        ");out center tags 300;"
    )


def _category(tags: dict) -> str | None:
    for k in ("tourism", "historic", "leisure"):
        v = tags.get(k)
        if v in {"museum", "gallery", "attraction", "viewpoint", "zoo", "aquarium",
                 "castle", "monument", "memorial", "ruins", "park", "garden"}:
            return v
    return None


def normalise(elements: list[dict], lat: float, lon: float) -> list[POI]:
    pois = []
    for e in elements:
        tags = e.get("tags", {})
        cat = _category(tags)
        p_lat = e.get("lat") or (e.get("center") or {}).get("lat")
        p_lon = e.get("lon") or (e.get("center") or {}).get("lon")
        if not (cat and tags.get("name") and p_lat and p_lon):
            continue
        pois.append(POI(id=f"{e['type']}/{e['id']}", name=tags["name"], category=cat,
                        lat=p_lat, lon=p_lon, notable=bool(tags.get("wikidata") or tags.get("wikipedia")),
                        distance_km=round(_haversine_km(lat, lon, p_lat, p_lon), 2)))
    return pois


def _elements(body: dict) -> list[dict]:
    """Extract elements from an Overpass answer, rejecting failed queries.

    Overpass reports server-side timeouts and errors with HTTP 200, an empty
    element list and a `remark`; such answers must not win the race or be cached.
    """
    remark = body.get("remark") or ""
    if "error" in remark.lower() or "timed out" in remark.lower():
        raise ValueError(f"Overpass query failed: {remark}")
    return body["elements"]


async def _race_overpass(query: str, cache_key: str) -> tuple[list[dict], str]:
    """Send the query to every mirror concurrently; return (and cache) the first good answer."""
    async with httpx.AsyncClient(timeout=OVERPASS_MAX_S, headers={"User-Agent": USER_AGENT}) as client:
        async def one(url: str):
            r = await client.post(url, data={"data": query})
            r.raise_for_status()
            return _elements(r.json()), url

        tasks = [asyncio.create_task(one(u)) for u in OVERPASS_URLS]
        try:
            for fut in asyncio.as_completed(tasks):
                try:
                    elements, url = await fut
                except (httpx.HTTPError, ValueError, KeyError):
                    continue
                _cache_put(cache_key, elements)
                return elements, url
        finally:
            for t in tasks:
                t.cancel()
    raise RuntimeError("all Overpass mirrors failed")


# One in-flight Overpass fetch per area, shared by concurrent requests. If the
# caller's wait budget expires the fetch keeps running and warms the cache.
_inflight: dict[str, asyncio.Task] = {}


def _forget(key: str, task: asyncio.Task) -> None:
    _inflight.pop(key, None)
    if not task.cancelled():
        task.exception()  # mark as retrieved


async def _fetch_pois(query: str, key: str) -> tuple[list[dict], str]:
    task = _inflight.get(key)
    if task is None:
        task = asyncio.create_task(_race_overpass(query, key))
        _inflight[key] = task
        task.add_done_callback(lambda t: _forget(key, t))
    return await asyncio.wait_for(asyncio.shield(task), OVERPASS_WAIT_S)


def _nearest_fixture(lat: float, lon: float, max_km: float = 15) -> dict | None:
    for fx in FIXTURES.values():
        if _haversine_km(lat, lon, fx["place"]["lat"], fx["place"]["lon"]) <= max_km:
            return fx
    return None


@app.get("/pois", response_model=POIList, tags=["geo"],
         summary="Named tourist POIs around a point, most notable and closest first")
async def pois(lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180),
               radius: int = Query(2500, ge=200, le=10000, description="metres"),
               limit: int = Query(60, ge=1, le=200)):
    key = f"pois:{lat:.3f}:{lon:.3f}:{radius}"
    elements, source = None, None
    if not OFFLINE:
        cached = _cache_get(key)
        if cached:
            elements, source = cached, "cache"
        else:
            try:
                elements, mirror = await _fetch_pois(_overpass_query(lat, lon, radius), key)
                source = f"overpass ({httpx.URL(mirror).host})"
                _cache_put(key, elements)
            except (RuntimeError, asyncio.TimeoutError):
                pass  # fall back below; a slow fetch may still complete and warm the cache
    if elements is None:
        fx = _nearest_fixture(lat, lon)
        if not fx:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY,
                                "POI provider unavailable and no offline fixture for this area")
        elements, source = fx["elements"], "fixture"

    items = normalise(elements, lat, lon)
    items = [p for p in items if p.distance_km * 1000 <= radius * 1.2]
    items.sort(key=lambda p: (not p.notable, p.distance_km))
    items = items[:limit]
    return POIList(center={"lat": lat, "lon": lon}, radius_m=radius, source=source,
                   count=len(items), pois=items)
