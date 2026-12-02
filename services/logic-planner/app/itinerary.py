"""Weather-aware itinerary construction (pure functions, no I/O).

Strategy:
1. Keep only POIs matching the user's interests and rank them by relevance
   (interest matches, notability, distance from the city centre).
2. Allocate greedily: outdoor places go to the sunniest days, indoor places to
   the rainiest ones, weather-independent ("mixed") places to the emptiest day.
3. Order each day's stops by nearest-neighbour walking from the centre and drop
   stops that exceed the daily time budget.
"""
import math

from .models import POI, DayPlan, DayScore, ItineraryRequest, ItineraryResponse, Location, Stop
from .scoring import FAIR_THRESHOLD, GREAT_THRESHOLD

# category -> (setting, typical visit minutes)
CATEGORIES: dict[str, tuple[str, int]] = {
    "museum": ("indoor", 90),
    "gallery": ("indoor", 60),
    "aquarium": ("indoor", 90),
    "castle": ("mixed", 75),
    "attraction": ("mixed", 45),
    "monument": ("outdoor", 20),
    "memorial": ("outdoor", 15),
    "ruins": ("outdoor", 40),
    "viewpoint": ("outdoor", 30),
    "park": ("outdoor", 45),
    "garden": ("outdoor", 40),
    "zoo": ("outdoor", 120),
}

INTERESTS: dict[str, set[str]] = {
    "culture": {"museum", "gallery", "castle", "monument"},
    "history": {"castle", "monument", "memorial", "ruins", "museum"},
    "nature": {"park", "garden", "viewpoint"},
    "family": {"zoo", "aquarium", "park", "attraction"},
    "sightseeing": {"attraction", "viewpoint", "monument", "castle"},
}

WALK_KMH = 4.5
DAY_BUDGET_MIN = 8 * 60


def haversine_km(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def setting_of(category: str) -> str:
    return CATEGORIES.get(category, ("mixed", 45))[0]


def visit_minutes(category: str) -> int:
    return CATEGORIES.get(category, ("mixed", 45))[1]


def relevance(poi: POI, interests: list[str], origin: Location) -> float:
    matches = sum(1 for i in interests if poi.category in INTERESTS.get(i, set()))
    dist = haversine_km(origin.lat, origin.lon, poi.lat, poi.lon)
    return 1 + matches + (2 if poi.notable else 0) - 0.3 * dist


def select_candidates(req: ItineraryRequest) -> list[POI]:
    wanted: set[str] | None = None
    known = [i for i in req.interests if i in INTERESTS]
    if known:
        wanted = set().union(*(INTERESTS[i] for i in known))
    pool = [p for p in req.pois if wanted is None or p.category in wanted]
    # de-duplicate by name (OSM may map a place as node + way)
    seen: set[str] = set()
    unique = []
    for p in pool:
        key = p.name.strip().lower()
        if key not in seen:
            seen.add(key)
            unique.append(p)
    unique.sort(key=lambda p: relevance(p, req.interests, req.origin), reverse=True)
    return unique


def _pick_day(setting: str, days: list[DayScore], load: list[int], cap: int) -> int | None:
    free = [i for i in range(len(days)) if load[i] < cap]
    if not free:
        return None
    if setting == "outdoor":
        good = [i for i in free if days[i].outdoor_score >= FAIR_THRESHOLD]
        pool = good or free
        return max(pool, key=lambda i: (days[i].outdoor_score, -load[i]))
    if setting == "indoor":
        # rainy days first; if every free day is great, just balance the load
        worse = [i for i in free if days[i].outdoor_score < GREAT_THRESHOLD]
        if worse:
            return min(worse, key=lambda i: (days[i].outdoor_score, load[i]))
        return min(free, key=lambda i: (load[i], days[i].outdoor_score))
    return min(free, key=lambda i: (load[i], -days[i].outdoor_score))


def _order_route(origin: Location, pois: list[POI]) -> list[tuple[POI, float]]:
    remaining = list(pois)
    cur_lat, cur_lon = origin.lat, origin.lon
    route = []
    while remaining:
        nxt = min(remaining, key=lambda p: haversine_km(cur_lat, cur_lon, p.lat, p.lon))
        leg = haversine_km(cur_lat, cur_lon, nxt.lat, nxt.lon)
        route.append((nxt, leg))
        remaining.remove(nxt)
        cur_lat, cur_lon = nxt.lat, nxt.lon
    return route


def build_itinerary(req: ItineraryRequest) -> ItineraryResponse:
    days = sorted(req.days, key=lambda d: d.date)
    cap = req.max_stops_per_day
    candidates = select_candidates(req)[: cap * len(days)]

    buckets: list[list[POI]] = [[] for _ in days]
    load = [0] * len(days)
    unassigned = 0
    for poi in candidates:
        idx = _pick_day(setting_of(poi.category), days, load, cap)
        if idx is None:
            unassigned += 1
            continue
        buckets[idx].append(poi)
        load[idx] += 1

    plans: list[DayPlan] = []
    for day, bucket in zip(days, buckets):
        stops: list[Stop] = []
        notes: list[str] = []
        walked = 0.0
        minutes = 0
        for poi, leg in _order_route(req.origin, bucket):
            cost = visit_minutes(poi.category) + int(round(leg / WALK_KMH * 60))
            if minutes + cost > DAY_BUDGET_MIN:
                unassigned += 1
                notes.append(f"'{poi.name}' dropped: exceeds the daily time budget")
                continue
            minutes += cost
            walked += leg
            setting = setting_of(poi.category)
            if setting == "outdoor" and day.outdoor_score < FAIR_THRESHOLD:
                notes.append(f"'{poi.name}' is outdoors on a {day.label}-weather day: bring a jacket")
            stops.append(Stop(order=len(stops) + 1, poi=poi, setting=setting,
                              visit_minutes=visit_minutes(poi.category), leg_km=round(leg, 2)))
        if day.label == "poor":
            notes.append("Poor weather expected: indoor places were prioritised")
        elif day.label == "great" and any(s.setting == "outdoor" for s in stops):
            notes.append("Great weather: outdoor highlights scheduled today")
        if not stops:
            notes.append("Free day: no matching places left")
        plans.append(DayPlan(date=day.date, outdoor_score=day.outdoor_score, label=day.label,
                             summary=day.summary, stops=stops, walking_km=round(walked, 2),
                             total_minutes=minutes, notes=notes))

    return ItineraryResponse(
        days=plans,
        candidates_considered=len(candidates),
        unassigned=unassigned,
        strategy="outdoor->best-weather days, indoor->worst-weather days, nearest-neighbour routing",
    )
