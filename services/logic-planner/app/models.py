"""Request/response contracts of the planner business-logic service."""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class DailyForecast(BaseModel):
    date: date
    weather_code: int = Field(..., description="WMO weather interpretation code")
    summary: str | None = None
    tmax: float = Field(..., description="Max temperature, °C")
    tmin: float = Field(..., description="Min temperature, °C")
    precip_prob: int | None = Field(None, ge=0, le=100, description="Max precipitation probability, %")
    precip_mm: float = Field(0.0, ge=0)
    wind_kmh: float = Field(0.0, ge=0)


class ScoreRequest(BaseModel):
    days: list[DailyForecast] = Field(..., min_length=1, max_length=16)


class DayScore(BaseModel):
    date: date
    outdoor_score: int = Field(..., ge=0, le=100)
    label: Literal["great", "fair", "poor", "unknown"]
    reasons: list[str] = []
    summary: str | None = None


class ScoreResponse(BaseModel):
    days: list[DayScore]


class Location(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)


class POI(BaseModel):
    id: str
    name: str
    category: str
    lat: float
    lon: float
    notable: bool = False


class ItineraryRequest(BaseModel):
    origin: Location
    days: list[DayScore] = Field(..., min_length=1, max_length=16)
    pois: list[POI]
    interests: list[str] = []
    max_stops_per_day: int = Field(4, ge=1, le=8)


class Stop(BaseModel):
    order: int
    poi: POI
    setting: Literal["indoor", "outdoor", "mixed"]
    visit_minutes: int
    leg_km: float


class DayPlan(BaseModel):
    date: date
    outdoor_score: int
    label: str
    summary: str | None = None
    stops: list[Stop]
    walking_km: float
    total_minutes: int
    notes: list[str] = []


class ItineraryResponse(BaseModel):
    days: list[DayPlan]
    candidates_considered: int
    unassigned: int
    strategy: str
