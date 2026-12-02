"""Weather -> outdoor-suitability scoring rules (pure functions, no I/O)."""
from .models import DailyForecast, DayScore

THUNDER_CODES = {95, 96, 99}
SNOW_CODES = {71, 73, 75, 77, 85, 86}

GREAT_THRESHOLD = 70
FAIR_THRESHOLD = 45


def label_for(score: int) -> str:
    if score >= GREAT_THRESHOLD:
        return "great"
    if score >= FAIR_THRESHOLD:
        return "fair"
    return "poor"


def score_day(d: DailyForecast) -> DayScore:
    """Return a 0-100 score of how pleasant the day is for outdoor sightseeing."""
    score = 100.0
    reasons: list[str] = []

    if d.precip_prob is not None and d.precip_prob > 20:
        score -= (d.precip_prob - 20) * 0.6
        reasons.append(f"{d.precip_prob}% chance of precipitation")
    if d.precip_mm > 1:
        score -= min(30.0, d.precip_mm * 4)
        reasons.append(f"{d.precip_mm:.1f} mm expected")
    if d.tmax < 15:
        score -= (15 - d.tmax) * 2.5
        reasons.append(f"cold (max {d.tmax:.0f}°C)")
    elif d.tmax > 29:
        score -= (d.tmax - 29) * 3
        reasons.append(f"hot (max {d.tmax:.0f}°C)")
    if d.wind_kmh > 30:
        score -= d.wind_kmh - 30
        reasons.append(f"windy ({d.wind_kmh:.0f} km/h)")
    if d.weather_code in THUNDER_CODES:
        score -= 30
        reasons.append("thunderstorms")
    elif d.weather_code in SNOW_CODES:
        score -= 15
        reasons.append("snow")

    final = int(round(max(0.0, min(100.0, score))))
    if not reasons:
        reasons.append("pleasant conditions")
    return DayScore(date=d.date, outdoor_score=final, label=label_for(final),
                    reasons=reasons, summary=d.summary)
