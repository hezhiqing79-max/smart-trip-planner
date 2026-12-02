"""Business Logic Service: weather scoring and itinerary construction.

Stateless and I/O-free: every decision is computed from the request payload,
so the service is reusable by any client (process service, CLI, tests).
"""
from fastapi import FastAPI

from .itinerary import CATEGORIES, INTERESTS, build_itinerary
from .models import ItineraryRequest, ItineraryResponse, ScoreRequest, ScoreResponse
from .scoring import score_day

app = FastAPI(
    title="logic-planner",
    version="1.0.0",
    description="Business Logic layer. Scores forecast days for outdoor activities and "
                "builds weather-aware multi-day itineraries.",
)


@app.get("/health", tags=["ops"])
def health():
    return {"status": "ok", "service": "logic-planner"}


@app.get("/categories", tags=["reference"], summary="Known POI categories and interest groups")
def categories():
    return {
        "categories": {k: {"setting": s, "visit_minutes": m} for k, (s, m) in CATEGORIES.items()},
        "interests": {k: sorted(v) for k, v in INTERESTS.items()},
    }


@app.post("/scores", response_model=ScoreResponse, tags=["planning"],
          summary="Score each forecast day for outdoor sightseeing (0-100)")
def scores(req: ScoreRequest) -> ScoreResponse:
    return ScoreResponse(days=[score_day(d) for d in req.days])


@app.post("/itineraries", response_model=ItineraryResponse, tags=["planning"],
          summary="Allocate POIs to days according to weather scores and interests")
def itineraries(req: ItineraryRequest) -> ItineraryResponse:
    return build_itinerary(req)
