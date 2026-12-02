# Smart Trip Planner – Web UI

A single-page web client for the `process-trip` API. It covers registration and login, planning a trip,
the list of saved trips, and a day-by-day trip view with refresh, delete and an inspection panel for the
orchestration trace.

**Stack:** Vite 5, React 18, TypeScript and React Router, with plain CSS (light and dark themes, responsive
from 360 px up). There is no UI framework.

## How it reaches the API (no CORS needed)

The browser only calls `/api/...` on its own origin, and the server in front of the app forwards those calls:

| Mode | Served by | `/api/*` forwarded to |
|---|---|---|
| Development | Vite dev server, http://localhost:5173 | `http://127.0.0.1:8000` (override with `API_TARGET`) |
| Docker | nginx, http://localhost:8080 | `http://process-trip:8000` on the compose network |

The `/api` prefix is stripped, so `/api/plans` → `GET /plans`. The backend services and their ports
(8000–8005) are unchanged.

## Run

**With Docker (whole system):** from the repository root, run `docker compose up --build -d --wait`, then open http://localhost:8080.

**Development (hot reload)**, with the backend already running on port 8000 (by Docker or `scripts/run_local.sh`):

```bash
cd frontend
npm install
npm run dev            # http://localhost:5173
```

Other scripts: `npm run build` (type check and production bundle in `dist/`), `npm run preview` (serves
`dist/` with the same proxy), `npm run typecheck`.

## Structure

```
src/
  main.tsx, App.tsx      router, header (API health indicator, user, logout), protected routes
  api.ts                 fetch wrapper: Bearer header, FastAPI error formatting, network errors
  auth.tsx               session in localStorage {token, username, expiresAt}; any 401 logs out
  traces.ts              last orchestration trace per plan (sessionStorage)
  types.ts               TypeScript mirror of the process-trip JSON contracts
  format.ts              date and duration formatting, weather labels
  pages/                 LoginPage, PlansPage (form + list), PlanDetailPage
  components/            PlanForm, DayCard, InspectPanel
```

## Notes

- **Routes:** `/login`, `/` (plan form and trip list) and `/plans/:id` (trip detail). Deep links work in Docker
  because nginx falls back to `index.html`.
- **Session:** the JWT lasts 60 minutes. Its expiry is stored with it, and an expired or rejected token sends the
  user back to the login page with a message.
- **Orchestration trace:** `GET /plans/{id}` does not return the trace; only `POST /plans` and `POST /plans/{id}/refresh`
  do. The inspection panel therefore shows the most recent create or refresh trace from this browser tab. The
  data sources (geocoding, POIs, weather) always come from the plan itself.
- **Refresh highlighting:** days listed in `changes` are outlined, with the score and label difference, struck-through
  removed stops and a "new" badge on added stops.
- **Slow planning:** creating a plan can take about 20 s when the OpenStreetMap servers are slow. The button shows
  elapsed seconds, and nginx allows 90 s.
