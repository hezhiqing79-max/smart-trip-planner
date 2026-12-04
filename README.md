# Smart Trip Planner

A service-oriented application that plans a **weather-aware, multi-day city trip**.
Given a city, a start date, a number of days and the traveller's interests, it combines a
live weather forecast with OpenStreetMap points of interest and builds a day-by-day itinerary:
outdoor sights go on the sunniest days, museums and galleries on the rainy ones, and each day
is ordered as a short walking route. A saved plan can be **refreshed** later when the forecast changes.


## Architecture

Six REST services in four layers, each in its own container. Services talk to each other only
through their documented HTTP/JSON APIs. Two clients use the public API: a command-line client and a
web UI ([`frontend/`](frontend/README.md), React, served by nginx on port 8080).

| Layer | Service | Port | Responsibility |
|---|---|---|---|
| Process-centric | `process-trip` | 8000 | Public API. Orchestrates the scenarios below, enforces authentication and plan ownership |
| Business logic | `logic-planner` | 8003 | Scores forecast days for outdoor activity (0–100) and builds itineraries (pure functions) |
| Business logic | `logic-auth` | 8001 | Registration, password hashing (PBKDF2), JWT issuing, token introspection |
| Data | `data-store` | 8002 | Users and trips in SQLite; ETags, conditional GET, optimistic locking with `If-Match` (412 on conflict) |
| Adapter | `adapter-weather` | 8005 | Daily forecasts from **Open-Meteo**, normalised to an internal contract |
| Adapter | `adapter-geo` | 8004 | City geocoding (**Nominatim**, fallback Open-Meteo geocoding) and POIs (**Overpass / OpenStreetMap**) |

```
     CLI (cli/tripcli.py)    Web UI (frontend/, :8080, nginx /api proxy)
                    | HTTP/JSON + Bearer JWT
             +--------------+
             | process-trip |                          process-centric
             +--------------+
      /         |          |          \
 logic-auth  logic-planner  data-store  adapter-geo  adapter-weather
     |                         ^             |              |
     +----- data-store --------+       OSM Nominatim     Open-Meteo
                                        + Overpass
```

### Scenario 1: plan a trip (`POST /plans`)

| Step | Service | Call | Mode |
|---|---|---|---|
| 0 | logic-auth | `POST /introspect` | validate the bearer token |
| 1 | adapter-geo | `GET /geocode` | sequential |
| 2a | adapter-weather | `GET /forecast` | **parallel** with 2b |
| 2b | adapter-geo | `GET /pois` | **parallel** with 2a |
| 3 | logic-planner | `POST /scores` | sequential |
| 4 | logic-planner | `POST /itineraries` | sequential |
| 5 | data-store | `POST /trips` | sequential |

### Scenario 2: refresh a plan (`POST /plans/{id}/refresh`)

introspect → `data-store GET /trips/{id}` (ownership check, ETag) → `adapter-weather GET /forecast`
→ `logic-planner POST /scores` → `POST /itineraries` → `data-store PUT /trips/{id}` with
`If-Match`. The response lists the days whose weather label or stops changed.

The responses of both scenarios include an `orchestration` trace (step, service, call, status,
milliseconds), so the composition can be seen during the demo: the CLI prints it and the web UI shows it
under *Inspect*. `GET /plans/{id}` returns the stored plan without a trace.

**Fault tolerance.** If the forecast is unavailable, the trip is still planned with neutral
scores and a warning. If Overpass is slow (public mirrors often take 30–60 s), `adapter-geo` waits
20 s, then answers from a bundled OpenStreetMap snapshot (`source: fixture`). The live fetch keeps
running in the background and fills a 7-day disk cache for the next request.

## Run it

```bash
git clone https://github.com/hezhiqing79-max/smart-trip-planner
cd smart-trip-planner
```

Requirements: Docker with Compose v2. Optional: Python 3.10+ for the CLI (standard library only), and
Node.js 20+ only for frontend development.

```bash
docker compose up --build -d --wait      # builds and starts the 6 services + the web UI
python cli/tripcli.py health
```

**Web UI: http://localhost:8080.** Register, plan a trip (try Trento), open it, refresh it, and expand
*Inspect* to see the service calls. For UI development with hot reload, see [`frontend/README.md`](frontend/README.md)
(`cd frontend && npm install && npm run dev`, http://localhost:5173).
Public API: http://localhost:8000 (Swagger UI at `/docs`). Each internal service's Swagger UI is
also published on localhost ports 8001–8005 for inspection.

Offline mode, with no external APIs (deterministic, used in CI): `OFFLINE=1 docker compose up --build -d --wait`.
In offline mode only cities with a bundled snapshot can be planned (see `services/adapter-geo/app/fixtures/`).

Stop: `docker compose down` (add `-v` to also delete the database and cache volumes).

### Demo with the CLI (alternative to the web UI)

```bash
python cli/tripcli.py register alice            # asks for a password
python cli/tripcli.py login alice               # stores the JWT in ~/.tripcli_token
python cli/tripcli.py plan Trento --days 3 --interests culture nature
python cli/tripcli.py list
python cli/tripcli.py show 1
python cli/tripcli.py refresh 1                 # scenario 2
python cli/tripcli.py delete 1
```

Set `TRIP_API` to target another host. The Swagger UI at http://localhost:8000/docs shows the raw JSON.

### End-to-end smoke test

```bash
bash scripts/smoke_test.sh                      # needs the stack running
PYTHON=.venv/Scripts/python bash scripts/smoke_test.sh   # Windows with a venv
```

### Without Docker

```bash
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r services/process-trip/requirements.txt   # repeat per service, or:
for s in services/*/; do pip install -r $s/requirements.txt -r $s/requirements-dev.txt; done
bash scripts/run_local.sh                         # starts all services on ports 8000-8005
```

## API documentation

Public API (`process-trip`, port 8000; the web UI reaches it as `/api/...`):

| Method and path | Auth | Purpose |
|---|---|---|
| `GET /` | none | Entry point with links to resources |
| `GET /health` | none | Health of the public API and every downstream service |
| `POST /auth/register` | none | Create an account (`{"username", "password"}`) |
| `POST /auth/login` | none | Get a bearer JWT (valid 60 minutes) |
| `POST /plans` | Bearer | Plan a trip (scenario 1), 201 |
| `GET /plans` | Bearer | List my plans |
| `GET /plans/{id}` | Bearer | Get one of my plans (403 if it belongs to another user) |
| `POST /plans/{id}/refresh` | Bearer | Re-plan with the latest forecast (scenario 2) |
| `DELETE /plans/{id}` | Bearer | Delete one of my plans, 204 |

- Live Swagger UI: `http://localhost:<port>/docs` for each service.
- Exported OpenAPI 3 documents: [`docs/api/`](docs/api/). Regenerate with `python scripts/export_openapi.py`.

Example request:

```http
POST /plans
Authorization: Bearer <jwt>
Content-Type: application/json

{"city": "Trento", "start_date": "2026-12-03", "days": 3, "interests": ["culture", "nature"]}
```

Response (shortened):

```json
{
  "id": 2, "href": "/plans/2", "owner": "alice", "start_date": "2026-12-03",
  "city": {"name": "Trento", "country": "Italia", "lat": 46.066, "lon": 11.126, "source": "nominatim"},
  "days": [{
    "date": "2026-12-03", "outdoor_score": 89, "label": "great", "summary": "clear sky",
    "stops": [{"order": 1, "setting": "outdoor", "visit_minutes": 20, "leg_km": 0.22,
               "poi": {"id": "way/1481099465", "name": "Monumento ad Alcide Degasperi",
                       "category": "monument", "lat": 46.068, "lon": 11.128, "notable": true}}],
    "walking_km": 0.71, "total_minutes": 205,
    "notes": ["Great weather: outdoor highlights scheduled today"]}],
  "warnings": [],
  "sources": {"geocoding": "nominatim", "pois": "overpass (maps.mail.ru)", "weather": "open-meteo"},
  "links": {"self": "/plans/2", "refresh": "/plans/2/refresh", "collection": "/plans"},
  "orchestration": {"total_ms": 1450, "steps": [
    {"step": "0 authenticate", "service": "logic-auth", "call": "POST /introspect", "status": 200, "ms": 3}]}
}
```

Error responses use `{"detail": "..."}` with standard status codes: 401 (missing or invalid token),
403 (another user's plan), 404, 409 (username taken, or the plan changed during a refresh), 422 (validation),
502/503 (a downstream service failed).

## Tests and CI

```bash
cd services/<service> && pytest -q
```

There are 31 tests: unit tests per service, plus orchestration tests for `process-trip` that mock
every downstream service with `httpx.MockTransport`. GitHub Actions
([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs each service's tests, then builds
the stack in offline mode and runs the smoke test. A separate job type-checks and builds the frontend.

## Repository layout

```
services/<name>/app        service code (FastAPI)
services/<name>/tests      pytest suite
services/<name>/Dockerfile container image
cli/tripcli.py             command-line client
frontend/                  web UI (Vite + React + TypeScript; nginx image)
docs/api/                  OpenAPI documents
docs/report/               technical report (PDF + HTML source)
scripts/                   local runner, smoke test, OpenAPI export
docker-compose.yml         one-command deployment
```
