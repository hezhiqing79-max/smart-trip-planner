"""Adapter Service: weather forecasts from Open-Meteo (https://open-meteo.com).

Hides the provider's array-oriented response format behind a simple,
application-level contract: one object per day. Swapping provider only
requires changing this service.
"""
import hashlib
import os
import time
from datetime import date, timedelta

import httpx
from fastapi import FastAPI, HTTPException, Query, status
from pydantic import BaseModel

OPEN_METEO_URL = os.getenv("OPEN_METEO_URL", "https://api.open-meteo.com/v1/forecast")
OFFLINE = os.getenv("WEATHER_OFFLINE", "0") == "1"
CACHE_TTL_S = int(os.getenv("CACHE_TTL_S", "900"))
MAX_HORIZON_DAYS = 15

WMO = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "depositing rime fog",
    51: "light drizzle", 53: "drizzle", 55: "dense drizzle",
    56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "rain showers", 81: "rain showers", 82: "violent rain showers",
    85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with heavy hail",
}

app = FastAPI(
    title="adapter-weather",
    version="1.0.0",
    description="Adapter layer. Normalised daily forecasts backed by the Open-Meteo API.",
)

_cache: dict[tuple, tuple[float, "ForecastOut"]] = {}


class DailyForecast(BaseModel):
    date: date
    weather_code: int
    summary: str
    tmax: float
    tmin: float
    precip_prob: int | None
    precip_mm: float
    wind_kmh: float


class ForecastOut(BaseModel):
    lat: float
    lon: float
    timezone: str
    source: str
    days: list[DailyForecast]


def _offline_forecast(lat: float, lon: float, start: date, days: int) -> ForecastOut:
    """Deterministic synthetic forecast for demos without Internet access."""
    codes = [0, 2, 63, 1, 95, 3, 61]
    out = []
    for i in range(days):
        d = start + timedelta(days=i)
        h = int(hashlib.md5(f"{lat:.2f}{lon:.2f}{d}".encode()).hexdigest(), 16)
        code = codes[h % len(codes)]
        wet = code >= 51
        out.append(DailyForecast(date=d, weather_code=code, summary=WMO[code],
                                 tmax=8 + h % 18, tmin=2 + h % 8,
                                 precip_prob=70 + h % 30 if wet else h % 20,
                                 precip_mm=float(3 + h % 10) if wet else 0.0,
                                 wind_kmh=float(5 + h % 30)))
    return ForecastOut(lat=lat, lon=lon, timezone="UTC", source="offline-synthetic", days=out)


@app.get("/health", tags=["ops"])
def health():
    return {"status": "ok", "service": "adapter-weather", "offline": OFFLINE}


@app.get("/forecast", response_model=ForecastOut, tags=["weather"],
         summary="Daily forecast for a location and date range (max 16 days ahead)")
def forecast(lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180),
             start_date: date | None = Query(None, description="Defaults to today"),
             days: int = Query(3, ge=1, le=7)):
    today = date.today()
    start = start_date or today
    end = start + timedelta(days=days - 1)
    if start < today or end > today + timedelta(days=MAX_HORIZON_DAYS):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Dates must lie between {today} and {today + timedelta(days=MAX_HORIZON_DAYS)}")
    if OFFLINE:
        return _offline_forecast(lat, lon, start, days)

    key = (round(lat, 3), round(lon, 3), start, days)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_TTL_S:
        return hit[1]

    params = {
        "latitude": lat, "longitude": lon, "timezone": "auto",
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,"
                 "precipitation_probability_max,wind_speed_10m_max",
    }
    try:
        r = httpx.get(OPEN_METEO_URL, params=params, timeout=10.0)
        r.raise_for_status()
        raw = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Open-Meteo unavailable: {e.__class__.__name__}")

    d = raw["daily"]
    out = ForecastOut(
        lat=raw["latitude"], lon=raw["longitude"], timezone=raw.get("timezone", "UTC"), source="open-meteo",
        days=[DailyForecast(
            date=d["time"][i],
            weather_code=d["weather_code"][i] or 0,
            summary=WMO.get(d["weather_code"][i] or 0, "unknown"),
            tmax=d["temperature_2m_max"][i] or 0.0,
            tmin=d["temperature_2m_min"][i] or 0.0,
            precip_prob=d["precipitation_probability_max"][i],
            precip_mm=d["precipitation_sum"][i] or 0.0,
            wind_kmh=d["wind_speed_10m_max"][i] or 0.0,
        ) for i in range(len(d["time"]))],
    )
    _cache[key] = (time.time(), out)
    return out
