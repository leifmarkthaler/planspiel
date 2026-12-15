"""
Declarative resources, capabilities, joint requirements and regions (0.5.5) - the spec parts and their static
checks. The parts compile onto planspiel.resources and planspiel.geo (model/compile.py); this module only
normalises what a Model declares and finds what is wrong with it.

    region         a region file by name and digest, or inline; clock0, night_ok
    weather        the weather of each slot of `every` minutes, from expressions (drawn per world)
    facilities     {name: {"place", "capabilities"}}            what a facility can do (structural)
    pools          {name: {"units", "attrs", "at", "provides", "occupied_until", "blocks"}}
                   capacity, unit attributes, and per-world availability (drawn per world and unit)
    requirements   {name: {"alternatives": [[need, ...], ...], "latest", "on", "when"}}
                   a need: {"pool" | "capability" + "at", "minutes", "where"} - all needs of one combination
                   start together (planspiel.resources.allocate_joint(..., together=True))
    pathways       {name: {"origin", "legs": [leg, ...], "on", "when"}}
                   a leg: {"to", "mode" | "minutes", "vehicle", "stop", "requirement"}

A model that uses none of them has exactly its 0.5.4 spec and digest: the parts enter the spec only when used,
with "resources_schema".
"""
import copy
from typing import Dict, List, Optional

from .. import core, geo
from .expr import parse

RESOURCES_SCHEMA = 1
PARTS = ("region", "weather", "facilities", "pools", "requirements", "pathways")
PATHWAY_WHATS = ("departure", "ready", "failed", "aborted", "facility", "diversions")
PATHWAY_PER_LEG = ("arrival", "access", "combination", "facility")
REQUIREMENT_WHATS = ("access", "combination", "failed", "attempts")
CONSEQUENCES = ("continue", "wait", "abort")    # D26
UNIT_NAMES = {"unit"}                                    # the unit's index, readable in a pool's draws and a `where`


class DeclarationError(ValueError):
    pass


def _text(x) -> Optional[str]:
    return parse(x).text if x is not None else None


def _name(kind: str, name: str, taken: set) -> None:
    if not isinstance(name, str) or not name.isidentifier():
        raise DeclarationError(f"{kind} {name!r}: an identifier")
    if name in taken:
        raise DeclarationError(f"{kind} {name!r}: the name is taken (facilities, pools, requirements and pathways "
                               "share one namespace)")


def region_part(name=None, digest=None, inline=None, clock0: int = 0, night_ok: bool = False) -> Dict:
    """A region by name and digest (the file's geo.region_ref digest must be the one given), or inline."""
    if (name is None) == (inline is None):
        raise DeclarationError("region: a name (with its digest) or an inline region")
    if name is not None:
        if not digest:
            raise DeclarationError(f"region {name}: by name only with its digest")
        found = geo.region_ref(geo.load_region(name))["digest"]
        if found != digest:
            raise DeclarationError(f"region {name}: its digest is {found}, the model names {digest}")
        part = {"name": name, "digest": digest}
    else:
        problems = geo.validate(inline)
        if problems:
            raise DeclarationError("inline region: " + "; ".join(problems))
        part = {"inline": copy.deepcopy(inline), "digest": core.digest(inline)}
    if not isinstance(clock0, int) or not 0 <= clock0 < geo.DAY:
        raise DeclarationError("region: clock0 is the minute of the day at world minute 0 (0-1439)")
    part.update(clock0=clock0, night_ok=bool(night_ok))
    return part


def load(region: Optional[Dict]) -> Optional[Dict]:
    """The region a spec part names (checked again against its digest)."""
    if region is None:
        return None
    if "inline" in region:
        if core.digest(region["inline"]) != region["digest"]:
            raise DeclarationError("inline region: its digest does not match")
        return region["inline"]
    loaded = geo.load_region(region["name"])
    if geo.region_ref(loaded)["digest"] != region["digest"]:
        raise DeclarationError(f"region {region['name']}: the file's digest is not the model's")
    return loaded


def weather_part(every: int, wind_ms, visibility_km) -> Dict:
    if not isinstance(every, int) or every <= 0:
        raise DeclarationError("weather: every - a positive whole number of minutes")
    return {"every": every, "wind_ms": _text(wind_ms), "visibility_km": _text(visibility_km)}


def facility_part(place: str, capabilities, calendar=None) -> Dict:
    caps = list(capabilities or [])
    if len(set(caps)) != len(caps) or not all(isinstance(c, str) and c for c in caps):
        raise DeclarationError("facility: capabilities - distinct names")
    out = {"place": place, "capabilities": caps}
    if calendar is not None:                   # D27: the facility's opening times (only when used - D21)
        out["calendar"] = calendar
    return out


def calendar_part(open_windows, clock0=None, weekday0=0) -> Dict:
    """D27: recurring opening windows - {days (weekdays a window starts on, 0 = Monday; none: every day), from,
    until (minutes of the day; until not after from: across midnight)}; clock0: the minute of the day at world minute
    0 (none: the region's, else 0); weekday0: the weekday of world day 0."""
    windows = []
    for w in open_windows or []:
        if set(w) - {"days", "from", "until"} or w.get("from") is None or w.get("until") is None:
            raise DeclarationError("calendar: a window is {days, from, until}")
        days = w.get("days")
        if days is not None and (not days or not all(isinstance(d, int) and 0 <= d <= 6 for d in days)):
            raise DeclarationError("calendar: days - weekdays 0 (Monday) to 6 (Sunday)")
        for k in ("from", "until"):
            if not isinstance(w[k], int) or not 0 <= w[k] <= 1440:
                raise DeclarationError(f"calendar: {k} - a minute of the day (0-1440)")
        windows.append({"days": sorted(days) if days is not None else None, "from": w["from"], "until": w["until"]})
    if not windows:
        raise DeclarationError("calendar: at least one open window")
    if clock0 is not None and (not isinstance(clock0, int) or not 0 <= clock0 < 1440):
        raise DeclarationError("calendar: clock0 - the minute of the day at world minute 0")
    if not isinstance(weekday0, int) or not 0 <= weekday0 <= 6:
        raise DeclarationError("calendar: weekday0 - 0 (Monday) to 6")
    return {"open": windows, "clock0": clock0, "weekday0": weekday0}


OBSERVABLE = ("status", "release")              # D28


def pool_part(units, at, provides, occupied_until, blocks, base=None, returns=None, calendar=None,
              observable=None) -> Dict:
    if isinstance(units, int) and not isinstance(units, bool):
        n, attrs = units, None
    elif isinstance(units, list) and all(isinstance(u, dict) for u in units):
        n, attrs = len(units), copy.deepcopy(units)
        for u in attrs:
            for k, v in u.items():
                if not (isinstance(k, str) and k.isidentifier()) or not isinstance(v, (bool, int, float, str)):
                    raise DeclarationError(f"unit attribute {k!r}: an identifier with a number, flag or text")
    else:
        raise DeclarationError("pool: units - a count, or a list of attribute dicts (one per unit)")
    if n < 1:
        raise DeclarationError("pool: at least one unit")
    out_blocks = []
    for b in blocks or []:
        if set(b) - {"start", "until", "when", "announced", "interrupts"} or b.get("start") is None or \
                b.get("until") is None:
            raise DeclarationError("pool: a block is {start, until, when, announced, interrupts}")
        blk = {"start": _text(b["start"]), "until": _text(b["until"]), "when": _text(b.get("when"))}
        announced, interrupts = b.get("announced", True), b.get("interrupts", False)
        if not isinstance(announced, bool) or not isinstance(interrupts, bool):
            raise DeclarationError("pool: a block's announced and interrupts are true or false")
        if interrupts and announced:
            raise DeclarationError("pool: interrupts only for an unannounced block (announced=False)")
        if not announced:                      # no lookahead (0414dae): known only from its start; defaults not written
            blk["announced"] = False
        if interrupts:
            blk["interrupts"] = True
        out_blocks.append(blk)
    out = {"units": n, "attrs": attrs, "at": at, "provides": list(provides or []),
           "occupied_until": _text(occupied_until), "blocks": out_blocks}
    if returns is not None and returns != "base":
        raise DeclarationError(f"pool: returns - 'base' or nothing, got {returns!r}")
    if returns is not None and base is None:
        raise DeclarationError("pool: returns='base' needs a base")
    if base is not None:                       # D17: vehicles with a location (only in the spec when used - D21)
        out["base"] = base
    if returns is not None:
        out["returns"] = returns
    if calendar is not None:                   # D27 (only when used - D21)
        out["calendar"] = calendar
    if observable is not None:                 # D28: what a decider sees of it now
        if observable not in OBSERVABLE:
            raise DeclarationError(f"pool: observable - one of {OBSERVABLE}, got {observable!r}")
        out["observable"] = observable
    return out


def need_part(need: Dict) -> Dict:
    extra = set(need) - {"pool", "capability", "at", "minutes", "where", "hold", "offset"}
    if extra:
        raise DeclarationError(f"a need: unknown keys {sorted(extra)}")
    if (need.get("pool") is None) == (need.get("capability") is None):
        raise DeclarationError("a need names a pool, or a capability at a facility")
    if need.get("capability") is not None and need.get("at") is None:
        raise DeclarationError(f"the need for {need['capability']}: at which facility (at=)")
    if need.get("minutes") is None and need.get("hold") is None:
        raise DeclarationError("a need: how many minutes the unit is held (minutes=), or until which event (hold=)")
    if need.get("minutes") is not None and need.get("hold") is not None:
        raise DeclarationError("a need: minutes or hold, not both")
    out = {"pool": need.get("pool"), "capability": need.get("capability"), "at": need.get("at"),
           "minutes": _text(need.get("minutes")), "where": _text(need.get("where"))}
    if need.get("hold") is not None:           # D24: held until the subject's event (only when used - D21)
        out["hold"] = need["hold"]
    if need.get("offset") is not None:         # D31: start relative to the combination's reference start
        out["offset"] = _text(need["offset"])
    return out


CHOICES = ("first", "earliest")                # D18: how a requirement chooses among its alternatives


def requirement_part(alternatives, latest, on, when, choose=None, unavailable=None, retry_every=None,
                     retries=None, priority=None) -> Dict:
    if not alternatives or not all(isinstance(a, list) and a for a in alternatives):
        raise DeclarationError("requirement: alternatives - a list of combinations, each a list of needs")
    out = {"alternatives": [[need_part(n) for n in alt] for alt in alternatives], "latest": _text(latest),
           "on": list(on or []), "when": _text(when)}
    if choose is not None and choose not in CHOICES:
        raise DeclarationError(f"requirement: choose - one of {CHOICES}, got {choose!r}")
    if choose not in (None, "first"):          # the default is not written into the spec (D21)
        out["choose"] = choose
    if unavailable is not None and unavailable not in CONSEQUENCES:
        raise DeclarationError(f"requirement: unavailable - one of {CONSEQUENCES}, got {unavailable!r}")
    if unavailable == "wait":                  # D26: retry every N minutes, until the deadline or `retries`
        if retry_every is None:
            raise DeclarationError("requirement: unavailable='wait' needs retry_every (minutes between attempts)")
        if retries is not None and (not isinstance(retries, int) or isinstance(retries, bool) or retries < 0):
            raise DeclarationError("requirement: retries - a whole number >= 0")
        out.update(unavailable="wait", retry_every=_text(retry_every))
        if retries is not None:
            out["retries"] = retries
    elif retry_every is not None or retries is not None:
        raise DeclarationError("requirement: retry_every and retries only with unavailable='wait'")
    elif unavailable == "abort":
        out["unavailable"] = "abort"
    if priority is not None:                   # D23: competing requests of a minute served by it (higher first)
        out["priority"] = _text(priority)
    return out


def demand_part(needs, interarrival, start, until, latest) -> Dict:
    """D22: background demand - arrivals from `start`, each after a drawn `interarrival` (per world, keyed), until
    `until`; each books its needs together like a subject's request (lost if not within `latest`)."""
    if interarrival is None:
        raise DeclarationError("demand: interarrival - the minutes between arrivals (an expression; a rate r: "
                               "exponential(1 / r))")
    if not needs:
        raise DeclarationError("demand: at least one need")
    return {"needs": [need_part(n) for n in needs], "interarrival": _text(interarrival), "start": _text(start),
            "until": _text(until), "latest": _text(latest)}


def leg_part(leg: Dict) -> Dict:
    extra = set(leg) - {"to", "mode", "minutes", "vehicle", "stop", "requirement", "return", "sequence", "divert"}
    if extra:
        raise DeclarationError(f"a leg: unknown keys {sorted(extra)}")
    if not leg.get("to"):
        raise DeclarationError("a leg goes to a facility (to=)")
    if (leg.get("mode") is None) == (leg.get("minutes") is None):
        raise DeclarationError(f"the leg to {leg['to']}: a mode (routed in the region) or its minutes")
    out = {"to": leg["to"], "mode": leg.get("mode"), "minutes": _text(leg.get("minutes")),
           "vehicle": leg.get("vehicle"), "stop": _text(leg.get("stop")), "requirement": leg.get("requirement")}
    if leg.get("return") is not None:          # D17: this leg's vehicle returns to its base (only when given - D21)
        if leg["return"] != "base":
            raise DeclarationError(f"the leg to {leg['to']}: return - 'base', got {leg['return']!r}")
        out["return"] = "base"
    if leg.get("sequence") is not None:        # D25: an ordered sequence of requirements (only when used - D21)
        if leg.get("requirement") is not None:
            raise DeclarationError(f"the leg to {leg['to']}: a requirement or a sequence, not both")
        steps = []
        for s in leg["sequence"]:
            if set(s) - {"requirement", "after", "minutes"} or not s.get("requirement"):
                raise DeclarationError(f"the leg to {leg['to']}: a sequence step is {{requirement, after, minutes}}")
            if s.get("after", "end") not in ("start", "end"):
                raise DeclarationError(f"the leg to {leg['to']}: a sequence step comes after the previous step's "
                                       "'start' or 'end'")
            steps.append({"requirement": s["requirement"], "after": s.get("after", "end"),
                          "minutes": _text(s.get("minutes"))})
        if not steps:
            raise DeclarationError(f"the leg to {leg['to']}: an empty sequence")
        out["sequence"] = steps
    if leg.get("divert") is not None:          # D20: candidate destinations, tried in order (only when used - D21)
        if leg.get("requirement") is None:
            raise DeclarationError(f"the leg to {leg['to']}: divert needs the leg's own requirement")
        cands = []
        for c in leg["divert"]:
            if set(c) - {"to", "requirement", "minutes", "mode"} or not c.get("to") or not c.get("requirement"):
                raise DeclarationError(f"the leg to {leg['to']}: a divert candidate is {{to, requirement, minutes "
                                       "| mode}}")
            if c.get("minutes") is not None and c.get("mode") is not None:
                raise DeclarationError(f"the leg to {leg['to']}: divert to {c['to']} - minutes or mode, not both")
            if c.get("minutes") is None and c.get("mode") is None and leg.get("mode") is None:
                raise DeclarationError(f"the leg to {leg['to']}: divert to {c['to']} needs its minutes (or a mode)")
            cands.append({"to": c["to"], "requirement": c["requirement"], "minutes": _text(c.get("minutes")),
                          "mode": c.get("mode")})
        if not cands:
            raise DeclarationError(f"the leg to {leg['to']}: an empty divert list")
        out["divert"] = cands
    return out


def pathway_part(origin: str, legs, on, when) -> Dict:
    if not legs:
        raise DeclarationError("pathway: at least one leg")
    return {"origin": origin, "legs": [leg_part(l) for l in legs], "on": list(on or []), "when": _text(when)}


# ---------------------------------------------------------------- the spec

def in_spec(model) -> Dict:
    """The parts a model uses - nothing (an empty dict) for a model without them (D10)."""
    used = model.region_spec is not None or model.weather_spec is not None or any(
        (model.facilities, model.pools, model.requirements, model.pathways, model.demand_spec))
    if not used:
        return {}
    out = {"region": model.region_spec, "weather": model.weather_spec, "facilities": model.facilities,
           "pools": model.pools, "requirements": model.requirements, "pathways": model.pathways,
           "resources_schema": RESOURCES_SCHEMA}
    if model.demand_spec:                      # D22 - only when used (D21)
        out["demand"] = model.demand_spec
    if model.calendars:                        # D27
        out["calendars"] = model.calendars
    if model.local_weather:                    # D29
        out["local_weather"] = model.local_weather
    return out


def expressions(spec: Dict):
    """(where, text, extra names it may read) of every expression in the parts."""
    w = spec.get("weather")
    if w:
        for k in ("wind_ms", "visibility_km"):
            yield f"weather.{k}", w[k], set()
    for area, lw in (spec.get("local_weather") or {}).items():
        for k in ("wind_ms", "visibility_km"):
            yield f"weather {area}.{k}", lw[k], set()
    for name, p in (spec.get("pools") or {}).items():
        attrs = set().union(*[set(u) for u in p["attrs"]]) if p["attrs"] else set()
        if p["occupied_until"]:
            yield f"pool {name}.occupied_until", p["occupied_until"], UNIT_NAMES | attrs
        for i, b in enumerate(p["blocks"]):
            for k in ("start", "until", "when"):
                if b[k]:
                    yield f"pool {name}.blocks[{i}].{k}", b[k], UNIT_NAMES | attrs
    for name, r in (spec.get("requirements") or {}).items():
        for k in ("latest", "when", "retry_every", "priority"):
            if r.get(k):
                yield f"requirement {name}.{k}", r[k], set()
        for a, alt in enumerate(r["alternatives"], 1):
            for n in alt:
                if n["minutes"] is not None:
                    yield f"requirement {name}[{a}].minutes", n["minutes"], set()
                if n.get("offset") is not None:
                    yield f"requirement {name}[{a}].offset", n["offset"], set()
    for name, d in (spec.get("demand") or {}).items():
        for k in ("interarrival", "start", "until", "latest"):
            if d[k]:
                yield f"demand {name}.{k}", d[k], set()
        for j, n in enumerate(d["needs"], 1):
            if n["minutes"] is not None:
                yield f"demand {name}.needs[{j}].minutes", n["minutes"], set()
    for name, pw in (spec.get("pathways") or {}).items():
        if pw["when"]:
            yield f"pathway {name}.when", pw["when"], set()
        for i, leg in enumerate(pw["legs"], 1):
            for k in ("minutes", "stop"):
                if leg[k]:
                    yield f"pathway {name}.legs[{i}].{k}", leg[k], set()
            for s, step in enumerate(leg.get("sequence") or [], 1):
                if step["minutes"]:
                    yield f"pathway {name}.legs[{i}].sequence[{s}].minutes", step["minutes"], set()
            for c, cand in enumerate(leg.get("divert") or [], 1):
                if cand["minutes"]:
                    yield f"pathway {name}.legs[{i}].divert[{c}].minutes", cand["minutes"], set()


def pools_for(spec: Dict, need: Dict) -> List[str]:
    """The pools a need can use: its pool, or the pools at the facility that provide the capability (by name)."""
    if need["pool"] is not None:
        return [need["pool"]]
    return sorted(k for k, p in (spec.get("pools") or {}).items()
                  if p["at"] == need["at"] and need["capability"] in p["provides"])


def realized_problems(spec: Dict, where: str, e) -> List[str]:
    out = []
    reqs, paths = spec.get("requirements") or {}, spec.get("pathways") or {}
    for name, what in sorted(e.realized):
        if name in reqs:
            ok = what in REQUIREMENT_WHATS
        elif name in paths:
            n = len(paths[name]["legs"])
            head, _, tail = what.partition(":")
            caps = {c for f in (spec.get("facilities") or {}).values() for c in f["capabilities"]} | \
                {c for p in (spec.get("pools") or {}).values() for c in p["provides"]}
            leg_n, _, step_i = tail.partition(":")
            ok = what in PATHWAY_WHATS or (head in PATHWAY_PER_LEG and tail.isdigit() and 1 <= int(tail) <= n) or \
                (what.startswith("access@") and what[7:] in caps) or \
                (head == "step" and leg_n.isdigit() and 1 <= int(leg_n) <= n and step_i.isdigit() and
                 1 <= int(step_i) <= len(paths[name]["legs"][int(leg_n) - 1].get("sequence") or []))
        else:
            out.append(f"{where}: realized() of {name!r}, which is no requirement or pathway")
            continue
        if not ok:
            out.append(f"{where}: realized({name!r}, {what!r}) - not something {name} realizes")
    return out


def problems(spec: Dict, subject_names: set, triggers_ok) -> List[str]:
    """What is wrong with the parts: unknown places, facilities, pools, capabilities, requirements, attributes."""
    if "resources_schema" not in spec:
        return []
    out: List[str] = []
    if spec["resources_schema"] != RESOURCES_SCHEMA:
        return [f"resources_schema {spec['resources_schema']} - this Planspiel reads {RESOURCES_SCHEMA}"]
    try:
        region = load(spec.get("region"))
    except (DeclarationError, ValueError, OSError) as e:
        return [str(e)]
    places = set(region["places"]) if region else None
    facilities, pools = spec["facilities"], spec["pools"]
    events = {k for k, n in spec["nodes"].items() if n["kind"] == "event"}
    requirements, pathways = spec["requirements"], spec["pathways"]
    known = subject_names | set(spec["params"])
    for where, text, extra in expressions(spec):
        unknown = sorted(parse(text).names - known - extra)
        if unknown:
            out.append(f"{where}: unknown names {unknown}")
    calendars = spec.get("calendars") or {}
    seen_places: Dict[str, str] = {}
    for area, lw in (spec.get("local_weather") or {}).items():
        for pl in lw["places"]:
            if places is None or pl not in places:
                out.append(f"weather {area}: place {pl!r} is no place of the region" if places is not None else
                           f"weather {area}: local weather needs a region")
            elif pl in seen_places:
                out.append(f"weather {area}: place {pl} is already in area {seen_places[pl]}")
            seen_places[pl] = area
    for kind, items in (("facility", facilities), ("pool", pools)):
        for name, x in items.items():
            if x.get("calendar") is not None and x["calendar"] not in calendars:
                out.append(f"{kind} {name}: calendar {x['calendar']!r} is not declared")
    for name, f in facilities.items():
        if places is not None and f["place"] not in places:
            out.append(f"facility {name}: unknown place {f['place']!r} (not in region {region['name']})")
    for name, p in pools.items():
        if p.get("base") is not None and (places is None or p["base"] not in places):
            out.append(f"pool {name}: base {p['base']!r} is no place of the region" if places is not None else
                       f"pool {name}: a base needs a region (vehicles are routed from their location)")
        if p["at"] is not None and p["at"] not in facilities:
            out.append(f"pool {name}: at {p['at']!r}, which is no facility")
        elif p["at"] is not None:
            missing = sorted(set(p["provides"]) - set(facilities[p["at"]]["capabilities"]))
            if missing:
                out.append(f"pool {name} provides {missing}, which facility {p['at']} does not declare")
    needs = [(f"requirement {name}[{a}]", need) for name, r in requirements.items()
             for a, alt in enumerate(r["alternatives"], 1) for need in alt] + \
        [(f"demand {name}", need) for name, d in (spec.get("demand") or {}).items() for need in d["needs"]]
    for name, r in requirements.items():
        for t in r["on"]:
            if not triggers_ok(t):
                out.append(f"requirement {name}: trigger {t!r} names no start, event, released:<measure> or "
                           "decided:<action>")
    for label, need in needs:
        if need.get("hold") is not None and need["hold"] not in events:
            out.append(f"{label}: hold until {need['hold']!r}, which is no event of the model")
        if need["pool"] is not None and need["pool"] not in pools:
            out.append(f"{label}: unknown pool {need['pool']!r}")
            continue
        if need["capability"] is not None:
            if need["at"] not in facilities:
                out.append(f"{label}: unknown facility {need['at']!r}")
                continue
            if need["capability"] not in facilities[need["at"]]["capabilities"]:
                out.append(f"{label}: unknown capability {need['capability']!r} at {need['at']}")
                continue
            if not pools_for(spec, need):
                out.append(f"{label}: {need['capability']} at {need['at']} - no pool there provides it")
                continue
        if need["where"]:
            attrs = set()
            for pn in pools_for(spec, need):
                attrs |= set().union(*[set(u) for u in pools[pn]["attrs"]]) if pools[pn]["attrs"] else set()
            unknown = sorted(parse(need["where"]).names - known - attrs - UNIT_NAMES)
            if unknown:
                out.append(f"{label}.where reads {unknown} - an attribute no unit of "
                           f"{', '.join(pools_for(spec, need))} has, and no name of the subject")
    for name, pw in pathways.items():
        if places is not None and pw["origin"] not in places and pw["origin"] not in facilities:
            out.append(f"pathway {name}: unknown origin {pw['origin']!r}")
        for i, leg in enumerate(pw["legs"], 1):
            label = f"pathway {name}.legs[{i}]"
            if leg["to"] not in facilities:
                out.append(f"{label}: unknown facility {leg['to']!r}")
            if leg["mode"] is not None:
                if region is None:
                    out.append(f"{label}: mode {leg['mode']!r} needs a region (or give the leg's minutes)")
                elif leg["mode"] not in region["modes"]:
                    out.append(f"{label}: the region has no mode {leg['mode']!r}")
                elif leg["to"] in facilities and places is not None and facilities[leg["to"]]["place"] not in places:
                    pass                                          # reported with the facility
            if leg["vehicle"] is not None and leg["vehicle"] not in pools:
                out.append(f"{label}: unknown vehicle pool {leg['vehicle']!r}")
            elif leg["vehicle"] is not None and pools[leg["vehicle"]].get("base") is not None and leg["mode"] is None:
                out.append(f"{label}: vehicle {leg['vehicle']} has a location - its legs must be routed (a mode), "
                           "so that its approach can be")
            if leg.get("return") == "base" and (leg["vehicle"] is None or leg["vehicle"] not in pools or
                                                pools[leg["vehicle"]].get("base") is None):
                out.append(f"{label}: return to base needs a vehicle with a base")
            if leg["requirement"] is not None and leg["requirement"] not in requirements:
                out.append(f"{label}: unknown requirement {leg['requirement']!r}")
            for s, step in enumerate(leg.get("sequence") or [], 1):
                if step["requirement"] not in requirements:
                    out.append(f"{label}.sequence[{s}]: unknown requirement {step['requirement']!r}")
            for c, cand in enumerate(leg.get("divert") or [], 1):
                if cand["to"] not in facilities:
                    out.append(f"{label}.divert[{c}]: unknown facility {cand['to']!r}")
                if cand["requirement"] not in requirements:
                    out.append(f"{label}.divert[{c}]: unknown requirement {cand['requirement']!r}")
                if cand["mode"] is not None and (region is None or cand["mode"] not in region["modes"]):
                    out.append(f"{label}.divert[{c}]: mode {cand['mode']!r} - not a mode of the region")
        for t in pw["on"]:
            if not triggers_ok(t):
                out.append(f"pathway {name}: trigger {t!r} names no start, event, released:<measure> or "
                           "decided:<action>")
    for where, text, _ in expressions(spec):
        out += realized_problems(spec, where, parse(text))
    return out
