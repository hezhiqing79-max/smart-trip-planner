"""Process-Centric Service: trip planning orchestration (public entry point).

Scenario 1 - POST /plans  ("plan my trip")
    0. logic-auth      POST /introspect       validate bearer token
    1. adapter-geo     GET  /geocode          city -> coordinates          (sequential)
    2. adapter-weather GET  /forecast    \
       adapter-geo     GET  /pois        /    run in PARALLEL
    3. logic-planner   POST /scores           weather -> outdoor score/day
    4. logic-planner   POST /itineraries      POIs x scores -> day plans
    5. data-store      POST /trips            persist the integrated plan

Scenario 2 - POST /plans/{id}/refresh  ("the forecast changed, re-plan")
    0. logic-auth /introspect -> 1. data-store GET /trips/{id} (ownership)
    -> 2. adapter-weather /forecast -> 3. logic-planner /scores
    -> 4. logic-planner /itineraries -> 5. data-store PUT /trips/{id} (If-Match)

The scenario responses (POST /plans, POST /plans/{id}/refresh) carry an `orchestration` trace (service, call, status, ms)
so the composition is visible during the demo.
"""
import asyncio
import os
import time
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Any, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

AUTH_URL = os.getenv("AUTH_URL", "http://logic-auth:8000")
DATA_URL = os.getenv("DATA_URL", "http://data-store:8000")
PLANNER_URL = os.getenv("PLANNER_URL", "http://logic-planner:8000")
GEO_URL = os.getenv("GEO_URL", "http://adapter-geo:8000")
WEATHER_URL = os.getenv("WEATHER_URL", "http://adapter-weather:8000")

Interest = Literal["culture", "history", "nature", "family", "sightseeing"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    # `app.state.transport` lets tests plug in an httpx.MockTransport.
    app.state.http = httpx.AsyncClient(timeout=httpx.Timeout(10.0),
                                       transport=getattr(app.state, "transport", None))
    yield
    await app.state.http.aclose()


app = FastAPI(
    title="process-trip",
    version="1.0.0",
    description="Process-Centric layer and public API of the Smart Trip Planner. Composes the "
                "adapter, business-logic and data services into complete user goals.",
    lifespan=lifespan,
)
bearer = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------- tracing / downstream calls
class DownstreamUnavailable(Exception):
    def __init__(self, service: str):
        self.service = service


@app.exception_handler(DownstreamUnavailable)
async def _unavailable(_: Request, exc: DownstreamUnavailable):
    return JSONResponse(status_code=503, content={"detail": f"Service '{exc.service}' is unavailable"})


class TraceStep(BaseModel):
    step: str
    service: str
    call: str
    status: int | None
    ms: int


class Orchestration(BaseModel):
    total_ms: int
    steps: list[TraceStep]


class Trace:
    def __init__(self, http: httpx.AsyncClient):
        self.http = http
        self.t0 = time.perf_counter()
        self.steps: list[TraceStep] = []

    async def call(self, step: str, service: str, method: str, url: str, **kw) -> httpx.Response:
        t = time.perf_counter()
        path = httpx.URL(url).path
        try:
            r = await self.http.request(method, url, **kw)
        except httpx.HTTPError:
            self.steps.append(TraceStep(step=step, service=service, call=f"{method} {path}",
                                        status=None, ms=int((time.perf_counter() - t) * 1000)))
            raise DownstreamUnavailable(service)
        self.steps.append(TraceStep(step=step, service=service, call=f"{method} {path}",
                                    status=r.status_code, ms=int((time.perf_counter() - t) * 1000)))
        return r

    def report(self) -> Orchestration:
        return Orchestration(total_ms=int((time.perf_counter() - self.t0) * 1000), steps=self.steps)


def _detail(r: httpx.Response) -> str:
    try:
        d = r.json().get("detail")
        return d if isinstance(d, str) else str(d)
    except ValueError:
        return r.text[:200]


async def authenticate(trace: Trace, cred: HTTPAuthorizationCredentials | None) -> str:
    if cred is None or cred.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token",
                            headers={"WWW-Authenticate": "Bearer"})
    r = await trace.call("0 authenticate", "logic-auth", "POST", f"{AUTH_URL}/introspect",
                         json={"token": cred.credentials})
    body = r.json() if r.status_code == 200 else {}
    if not body.get("active"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token",
                            headers={"WWW-Authenticate": "Bearer"})
    return body["sub"]


# ---------------------------------------------------------------- contracts
class Credentials(BaseModel):
    username: str = Field(..., examples=["alice"])
    password: str = Field(..., examples=["s3cret-pass"])


class PlanRequest(BaseModel):
    city: str = Field(..., min_length=2, max_length=100, examples=["Trento"])
    start_date: date | None = Field(None, description="Defaults to today; at most 15 days ahead")
    days: int = Field(3, ge=1, le=7)
    interests: list[Interest] = Field(default_factory=list, examples=[["culture", "nature"]])
    max_stops_per_day: int = Field(4, ge=1, le=8)
    radius_m: int = Field(2500, ge=500, le=10000)


class PlanOut(BaseModel):
    id: int
    href: str
    owner: str
    city: dict[str, Any]
    start_date: date
    days: list[dict[str, Any]] = Field(..., description="One DayPlan per day (see logic-planner)")
    warnings: list[str]
    sources: dict[str, str]
    created_at: str
    updated_at: str
    links: dict[str, str]
    orchestration: Orchestration | None = None


class DayChange(BaseModel):
    date: date
    old_score: int
    new_score: int
    old_label: str
    new_label: str
    added: list[str]
    removed: list[str]


class RefreshOut(BaseModel):
    changed: bool
    changes: list[DayChange]
    plan: PlanOut


class PlanSummary(BaseModel):
    id: int
    href: str
    city: str
    start_date: date
    days: int
    updated_at: str


def present(trip: dict, trace: Trace | None = None) -> PlanOut:
    doc = trip["document"]
    pid = trip["id"]
    return PlanOut(
        id=pid, href=f"/plans/{pid}", owner=trip["owner"], city=doc["place"],
        start_date=trip["start_date"], days=doc["itinerary"]["days"],
        warnings=doc.get("warnings", []), sources=doc.get("sources", {}),
        created_at=trip["created_at"], updated_at=trip["updated_at"],
        links={"self": f"/plans/{pid}", "refresh": f"/plans/{pid}/refresh", "collection": "/plans"},
        orchestration=trace.report() if trace else None,
    )


def neutral_scores(start: date, n: int) -> list[dict]:
    return [{"date": (start + timedelta(days=i)).isoformat(), "outdoor_score": 50, "label": "unknown",
             "reasons": ["forecast unavailable"], "summary": None} for i in range(n)]


async def load_owned_trip(trace: Trace, plan_id: int, user: str) -> httpx.Response:
    r = await trace.call("1 load plan", "data-store", "GET", f"{DATA_URL}/trips/{plan_id}")
    if r.status_code == 404:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plan not found")
    if r.status_code != 200:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "data-store error")
    if r.json()["owner"] != user:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This plan belongs to another user")
    return r


# ---------------------------------------------------------------- endpoints
@app.get("/", tags=["discovery"], summary="API entry point with links to resources")
def index():
    return {"service": "Smart Trip Planner", "links": {
        "register": "/auth/register", "login": "/auth/login", "plans": "/plans", "docs": "/docs"}}


@app.get("/health", tags=["ops"])
async def health():
    services = {"logic-auth": AUTH_URL, "data-store": DATA_URL, "logic-planner": PLANNER_URL,
                "adapter-geo": GEO_URL, "adapter-weather": WEATHER_URL}

    async def ping(url):
        try:
            return (await app.state.http.get(f"{url}/health", timeout=3.0)).status_code == 200
        except httpx.HTTPError:
            return False

    results = await asyncio.gather(*(ping(u) for u in services.values()))
    deps = dict(zip(services, ["up" if ok else "down" for ok in results]))
    return {"status": "ok" if all(results) else "degraded", "service": "process-trip", "dependencies": deps}


@app.post("/auth/register", status_code=201, tags=["auth"], summary="Create an account")
async def register(cred: Credentials):
    try:
        r = await app.state.http.post(f"{AUTH_URL}/users", json=cred.model_dump())
    except httpx.HTTPError:
        raise DownstreamUnavailable("logic-auth")
    if r.status_code != 201:
        raise HTTPException(r.status_code, _detail(r))
    return r.json()


@app.post("/auth/login", tags=["auth"], summary="Obtain a bearer token (JWT)")
async def login(cred: Credentials):
    try:
        r = await app.state.http.post(f"{AUTH_URL}/tokens", json=cred.model_dump())
    except httpx.HTTPError:
        raise DownstreamUnavailable("logic-auth")
    if r.status_code != 200:
        raise HTTPException(r.status_code, _detail(r))
    return r.json()


@app.post("/plans", status_code=201, response_model=PlanOut, tags=["plans"],
          summary="Scenario 1: plan a weather-aware multi-day trip")
async def create_plan(body: PlanRequest, response: Response,
                      cred: HTTPAuthorizationCredentials | None = Depends(bearer)):
    trace = Trace(app.state.http)
    user = await authenticate(trace, cred)
    start = body.start_date or date.today()
    warnings: list[str] = []

    # 1. geocode (sequential: everything else depends on coordinates)
    r = await trace.call("1 geocode city", "adapter-geo", "GET", f"{GEO_URL}/geocode", params={"q": body.city})
    if r.status_code == 404:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"City '{body.city}' not found")
    if r.status_code != 200:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Geocoding failed: {_detail(r)}")
    place = r.json()

    # 2. forecast and POIs are independent -> parallel
    forecast_r, pois_r = await asyncio.gather(
        trace.call("2a forecast (parallel)", "adapter-weather", "GET", f"{WEATHER_URL}/forecast",
                   params={"lat": place["lat"], "lon": place["lon"],
                           "start_date": start.isoformat(), "days": body.days}),
        trace.call("2b points of interest (parallel)", "adapter-geo", "GET", f"{GEO_URL}/pois",
                   params={"lat": place["lat"], "lon": place["lon"], "radius": body.radius_m, "limit": 80},
                   timeout=45.0),
        return_exceptions=True,
    )
    if isinstance(pois_r, Exception) or pois_r.status_code != 200:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Points of interest are unavailable")
    pois = pois_r.json()

    forecast = None
    if isinstance(forecast_r, httpx.Response) and forecast_r.status_code == 422:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, _detail(forecast_r))
    if isinstance(forecast_r, httpx.Response) and forecast_r.status_code == 200:
        forecast = forecast_r.json()
    else:  # graceful degradation: plan without weather
        warnings.append("Weather forecast unavailable: days were planned without weather information")

    # 3. weather -> outdoor scores
    if forecast:
        r = await trace.call("3 score days", "logic-planner", "POST", f"{PLANNER_URL}/scores",
                             json={"days": forecast["days"]})
        if r.status_code != 200:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Scoring failed")
        scores = r.json()["days"]
    else:
        scores = neutral_scores(start, body.days)

    # 4. itinerary
    poi_list = [{k: p[k] for k in ("id", "name", "category", "lat", "lon", "notable")} for p in pois["pois"]]
    r = await trace.call("4 build itinerary", "logic-planner", "POST", f"{PLANNER_URL}/itineraries",
                         json={"origin": {"lat": place["lat"], "lon": place["lon"]}, "days": scores,
                               "pois": poi_list, "interests": body.interests,
                               "max_stops_per_day": body.max_stops_per_day})
    if r.status_code != 200:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Itinerary construction failed")
    itinerary = r.json()
    if pois["source"] == "fixture":
        warnings.append("Live POI provider unavailable: bundled OpenStreetMap snapshot used")

    # 5. persist
    document = {
        "request": body.model_dump(mode="json"), "place": place, "pois": poi_list,
        "itinerary": itinerary, "warnings": warnings,
        "sources": {"geocoding": place.get("source", "?"), "pois": pois["source"],
                    "weather": forecast["source"] if forecast else "none"},
    }
    r = await trace.call("5 save plan", "data-store", "POST", f"{DATA_URL}/trips",
                         json={"owner": user, "city": place["name"], "start_date": start.isoformat(),
                               "days": body.days, "document": document})
    if r.status_code != 201:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Saving failed: {_detail(r)}")
    trip = r.json()
    response.headers["Location"] = f"/plans/{trip['id']}"
    return present(trip, trace)


@app.get("/plans", response_model=list[PlanSummary], tags=["plans"], summary="List my plans")
async def list_plans(cred: HTTPAuthorizationCredentials | None = Depends(bearer)):
    trace = Trace(app.state.http)
    user = await authenticate(trace, cred)
    r = await trace.call("1 list", "data-store", "GET", f"{DATA_URL}/trips", params={"owner": user})
    return [PlanSummary(id=t["id"], href=f"/plans/{t['id']}", city=t["city"], start_date=t["start_date"],
                        days=t["days"], updated_at=t["updated_at"]) for t in r.json()]


@app.get("/plans/{plan_id}", response_model=PlanOut, tags=["plans"], summary="Get one of my plans")
async def get_plan(plan_id: int, cred: HTTPAuthorizationCredentials | None = Depends(bearer)):
    trace = Trace(app.state.http)
    user = await authenticate(trace, cred)
    r = await load_owned_trip(trace, plan_id, user)
    return present(r.json())


@app.delete("/plans/{plan_id}", status_code=204, tags=["plans"], summary="Delete one of my plans")
async def delete_plan(plan_id: int, cred: HTTPAuthorizationCredentials | None = Depends(bearer)):
    trace = Trace(app.state.http)
    user = await authenticate(trace, cred)
    await load_owned_trip(trace, plan_id, user)
    await trace.call("2 delete", "data-store", "DELETE", f"{DATA_URL}/trips/{plan_id}")
    return Response(status_code=204)


def diff_days(old: list[dict], new: list[dict]) -> list[DayChange]:
    changes = []
    for o, n in zip(old, new):
        o_names = {s["poi"]["name"] for s in o["stops"]}
        n_names = {s["poi"]["name"] for s in n["stops"]}
        if o["outdoor_score"] != n["outdoor_score"] or o_names != n_names:
            changes.append(DayChange(date=n["date"], old_score=o["outdoor_score"], new_score=n["outdoor_score"],
                                     old_label=o["label"], new_label=n["label"],
                                     added=sorted(n_names - o_names), removed=sorted(o_names - n_names)))
    return changes


@app.post("/plans/{plan_id}/refresh", response_model=RefreshOut, tags=["plans"],
          summary="Scenario 2: re-plan a saved trip with the latest forecast")
async def refresh_plan(plan_id: int, cred: HTTPAuthorizationCredentials | None = Depends(bearer)):
    trace = Trace(app.state.http)
    user = await authenticate(trace, cred)
    r = await load_owned_trip(trace, plan_id, user)
    etag = r.headers.get("ETag")
    trip = r.json()
    doc = trip["document"]
    req, place = doc["request"], doc["place"]

    r = await trace.call("2 fresh forecast", "adapter-weather", "GET", f"{WEATHER_URL}/forecast",
                         params={"lat": place["lat"], "lon": place["lon"],
                                 "start_date": trip["start_date"], "days": trip["days"]})
    if r.status_code == 422:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Plan can no longer be refreshed: {_detail(r)}")
    if r.status_code != 200:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Weather forecast unavailable")
    forecast = r.json()

    r = await trace.call("3 score days", "logic-planner", "POST", f"{PLANNER_URL}/scores",
                         json={"days": forecast["days"]})
    scores = r.json()["days"]
    r = await trace.call("4 rebuild itinerary", "logic-planner", "POST", f"{PLANNER_URL}/itineraries",
                         json={"origin": {"lat": place["lat"], "lon": place["lon"]}, "days": scores,
                               "pois": doc["pois"], "interests": req["interests"],
                               "max_stops_per_day": req["max_stops_per_day"]})
    if r.status_code != 200:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Itinerary construction failed")
    itinerary = r.json()
    changes = diff_days(doc["itinerary"]["days"], itinerary["days"])

    doc = {**doc, "itinerary": itinerary,
           "warnings": [w for w in doc.get("warnings", []) if not w.startswith("Weather forecast unavailable")],
           "sources": {**doc.get("sources", {}), "weather": forecast["source"]}}
    r = await trace.call("5 update plan", "data-store", "PUT", f"{DATA_URL}/trips/{plan_id}",
                         json={"owner": trip["owner"], "city": trip["city"], "start_date": trip["start_date"],
                               "days": trip["days"], "document": doc},
                         headers={"If-Match": etag} if etag else {})
    if r.status_code == 412:
        raise HTTPException(status.HTTP_409_CONFLICT, "Plan was modified concurrently, retry")
    if r.status_code != 200:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Saving failed")
    return RefreshOut(changed=bool(changes), changes=changes, plan=present(r.json(), trace))
