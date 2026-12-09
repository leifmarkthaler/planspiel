"""
Geography and travel - the simplified model of a region (no routing service).

A region is a data file (regions/<name>.json), not code: places with
coordinates, the land each lies on (the mainland or an island), hospitals and
their capabilities, ambulance stations, helicopter bases, the links between
lands (ferries, a car train) with their timetables, the transport modes and
the weather limits. The state of a world carries the region's name and hash
(region_ref); the engine loads the file and checks the hash - a changed file
is a different region.

    load_region("toy") -> region
    validate(region) -> [problem]
    route(region, mode, origin, destination, depart, clock0, weather) -> Route

Travel times:

  road (parents, ambulance)  start time + great-circle distance x detour
                             factor / speed; between lands only over a link
                             that carries the mode, waiting for its next
                             departure (a timetable in minutes of the day),
                             not when the weather stops it
  air (helicopter)           start time + straight line / speed; only in
                             flyable weather (wind, visibility) and - unless
                             night flying is allowed - in daylight

route() is pure: the same arguments give the same route. Times are world
minutes; clock0 is the minute of the day at world minute 0 (a shift that
starts at 07:00 has clock0 = 420). `weather(minute) -> {"wind_ms",
"visibility_km"}` is passed in (weather.py), so routes in branches that see
the same weather are the same.

The earliest arrival over links is a time-dependent shortest path (waiting
allowed): arriving later at a port never gets one across earlier.
"""
import heapq
import json
import math
import os
from typing import Callable, Dict, List, Optional

from . import core

REGIONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "regions")
ROAD_MODES = ("parents", "ambulance")
MODES = ROAD_MODES + ("air",)
DAY = 24 * 60
LOOKAHEAD_DAYS = 3                  # a link departure further away than this: no route

Weather = Callable[[int], Dict]


def calm(_minute: int) -> Dict:
    """Weather that stops nothing - for tests and the region check."""
    return {"wind_ms": 3.0, "visibility_km": 30.0}


# ---------------------------------------------------------------- the region

def load_region(name: str) -> Dict:
    path = name if name.endswith(".json") else os.path.join(REGIONS, f"{name}.json")
    with open(path) as f:
        region = json.load(f)
    problems = validate(region)
    if problems:
        raise ValueError(f"region {name}: " + "; ".join(problems))
    return region


def region_ref(region: Dict) -> Dict:
    """What a world's state records of its region."""
    return {"name": region["name"], "version": region["version"], "digest": core.digest(region)}


def validate(region: Dict) -> List[str]:
    out = []
    for key in ("name", "version", "modes", "places", "hospitals", "links", "daylight"):
        if key not in region:
            out.append(f"no {key}")
    if out:
        return out
    places = region["places"]
    for m in MODES:
        spec = region["modes"].get(m)
        if not spec:
            out.append(f"mode {m} missing")
        elif not (spec.get("kmh", 0) > 0 and spec.get("detour", 0) >= 1 and spec.get("start_min", -1) >= 0):
            out.append(f"mode {m}: kmh > 0, detour >= 1, start_min >= 0")
    for pid, p in places.items():
        if not (-90 <= p.get("lat", 999) <= 90 and -180 <= p.get("lon", 999) <= 180) or not p.get("land"):
            out.append(f"place {pid}: lat, lon and land")
    for group in ("hospitals", "ambulance_stations", "helicopter_bases"):
        for gid, g in region.get(group, {}).items():
            if g.get("place") not in places:
                out.append(f"{group} {gid}: unknown place {g.get('place')!r}")
    for link in region["links"]:
        a, b = link.get("from"), link.get("to")
        if a not in places or b not in places:
            out.append(f"link {link.get('id')}: unknown port")
        elif places[a]["land"] == places[b]["land"]:
            out.append(f"link {link.get('id')}: both ends on {places[a]['land']}")
        if not link.get("departures") or not all(0 <= d < DAY for d in link["departures"]):
            out.append(f"link {link.get('id')}: departures in minutes of the day (0-1439)")
        if [m for m in link.get("carries", []) if m not in ROAD_MODES]:
            out.append(f"link {link.get('id')}: carries only {ROAD_MODES}")
    lo, hi = region["daylight"]
    if not 0 <= lo < hi <= DAY:
        out.append("daylight: [first, last) minute of the day")
    return out


# ---------------------------------------------------------------- distances and times

def km(region: Dict, a: str, b: str) -> float:
    """Great-circle distance between two places."""
    p, q = region["places"][a], region["places"][b]
    la1, lo1, la2, lo2 = map(math.radians, (p["lat"], p["lon"], q["lat"], q["lon"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def _drive(region: Dict, mode: str, a: str, b: str) -> int:
    """Minutes on the road (without the start time), rounded up."""
    spec = region["modes"][mode]
    return math.ceil(km(region, a, b) * spec["detour"] / spec["kmh"] * 60)


def daylight(region: Dict, minute: int, clock0: int) -> bool:
    lo, hi = region["daylight"]
    return lo <= (clock0 + minute) % DAY < hi


def flyable(region: Dict, w: Dict) -> bool:
    lim = region["modes"]["air"]
    return w["wind_ms"] <= lim.get("max_wind_ms", math.inf) and w["visibility_km"] >= lim.get("min_visibility_km", 0)


def _sails(link: Dict, w: Dict) -> bool:
    return w["wind_ms"] <= link.get("max_wind_ms", math.inf)


def _next_departure(link: Dict, t: int, clock0: int, weather: Weather) -> Optional[int]:
    """The first departure at or after world minute t that the weather lets go."""
    day0 = (clock0 + t) // DAY
    for day in range(day0, day0 + LOOKAHEAD_DAYS + 1):
        for d in sorted(link["departures"]):
            at = day * DAY + d - clock0
            if at >= t and _sails(link, weather(at)):
                return at
    return None


# ---------------------------------------------------------------- routes

def route(region: Dict, mode: str, origin: str, destination: str, depart: int, clock0: int = 0,
          weather: Weather = calm, night_ok: bool = False) -> Dict:
    """The earliest arrival from origin to destination leaving at world minute
    `depart`: {"ok", "arrive", "minutes", "legs", "reason"}."""
    if mode not in MODES:
        raise ValueError(f"mode {mode!r} - one of {MODES}")
    places = region["places"]
    if origin not in places or destination not in places:
        raise ValueError(f"unknown place {origin if origin not in places else destination!r}")
    start = region["modes"][mode]["start_min"]
    if mode == "air":
        if not flyable(region, weather(depart)):
            return {"ok": False, "reason": "not flyable", "legs": []}
        if not night_ok and not daylight(region, depart, clock0):
            return {"ok": False, "reason": "dark - no night flying", "legs": []}
        flight = math.ceil(km(region, origin, destination) / region["modes"]["air"]["kmh"] * 60)
        arrive = depart + start + flight
        return _done(depart, [{"kind": "air", "from": origin, "to": destination, "depart": depart + start,
                               "arrive": arrive}])

    # road, across lands by links: earliest arrival, waiting allowed
    links = [lk for lk in region["links"] if mode in lk.get("carries", [])]
    t0 = depart + start
    if places[origin]["land"] == places[destination]["land"]:
        return _done(depart, [_road(region, mode, origin, destination, t0)])
    best = {origin: t0}
    came: Dict[str, Dict] = {}
    queue = [(t0, origin)]
    while queue:
        t, here = heapq.heappop(queue)
        if t > best.get(here, math.inf):
            continue
        if places[here]["land"] == places[destination]["land"]:
            arrive = t + _drive(region, mode, here, destination)
            if arrive < best.get(destination, math.inf):
                best[destination] = arrive
                came[destination] = {"kind": "road", "from": here, "to": destination, "depart": t, "arrive": arrive}
            continue
        for lk in links:
            port = lk["from"]
            if places[port]["land"] != places[here]["land"]:
                continue
            at_port = t + _drive(region, mode, here, port)
            leave = _next_departure(lk, at_port, clock0, weather)
            if leave is None:
                continue
            across = leave + lk["minutes"]
            if across < best.get(lk["to"], math.inf):
                best[lk["to"]] = across
                came[lk["to"]] = {"kind": "link", "link": lk["id"], "from": here, "port": port, "to": lk["to"],
                                  "depart": t, "at_port": at_port, "sails": leave, "arrive": across}
                heapq.heappush(queue, (across, lk["to"]))
    if destination not in came:
        return {"ok": False, "reason": f"no crossing within {LOOKAHEAD_DAYS} days (timetable or weather)",
                "legs": []}
    groups, node = [], destination              # from the destination back, one group per step
    while node != origin:
        step = came[node]
        if step["kind"] == "link":
            group = []
            if step["from"] != step["port"]:
                group.append({"kind": "road", "from": step["from"], "to": step["port"], "depart": step["depart"],
                              "arrive": step["at_port"]})
            if step["sails"] > step["at_port"]:
                group.append({"kind": "wait", "at": step["port"], "depart": step["at_port"],
                              "arrive": step["sails"]})
            group.append({"kind": "link", "link": step["link"], "from": step["port"], "to": step["to"],
                          "depart": step["sails"], "arrive": step["arrive"]})
            groups.append(group)
        else:
            groups.append([step])
        node = step["from"]
    return _done(depart, [leg for group in reversed(groups) for leg in group])


def _road(region, mode, a, b, t):
    return {"kind": "road", "from": a, "to": b, "depart": t, "arrive": t + _drive(region, mode, a, b)}


def _done(depart: int, legs: List[Dict]) -> Dict:
    arrive = legs[-1]["arrive"]
    return {"ok": True, "arrive": arrive, "minutes": arrive - depart, "legs": legs, "reason": None}
