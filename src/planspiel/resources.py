"""
Shared resources - a kernel part every scenario can use: scanners, ambulances,
helicopters, beds. A pool is plain JSON in the state:

    state["resources"][name] = {"next_free": [minute per unit], "bookings": [...], "next_id": n,
                                ("blocks": [...], "units": [attributes per unit],
                                 "free_from": minute, "durations": "variable")}

    pool(units, free_from=0, attrs=None, variable=False) -> a new pool
    allocate(state, name, ranked, rule, duration, choose="earliest_available") -> [allocation]
    allocate_joint(state, requests, rule, together=False) -> ([allocation], reason or None)
    release(state, name, booking, at=None, reason="") -> op     an active booking ends early
    cancel(state, name, booking, reason="") -> op               a booking that has not started
    block(state, name, unit, start, until, reason="") -> op     breakdown, maintenance, shift end
    move(state, name, unit, location, reason="") -> op          the unit's location, from now
    available(state, name, at) -> [unit]                        read-only
    problems(pool) -> [problem]                                 runtime invariants (the state)
    history_problems(start, records) -> [problem]               historical invariants (the records)

The scenario decides the ORDER of the requests (its rule, on observable
information - `rule` says it in words, it goes into the record); the pool
decides the UNIT, by a stated choice:

    "earliest_available"   the unit free soonest from now; ties: the lowest number
    "longest_idle"         the unit free for the longest time; ties: the lowest number
    a function (unit, next_free, now, attrs) -> sort key   e.g. the nearest ambulance

`duration`: minutes per booking - a number (a slot), or a function
(patient, unit, start) -> minutes (a mission whose length depends on the unit,
e.g. its travel time).

Lifecycle (0.3.0). Every booking has a stable id "<pool>:<n>"; operations name
the booking, never just the unit - a stale event ("ambulance 3 back") cannot end
the unit's next mission. Nothing is rescheduled implicitly: an early release
never pulls later bookings forward, a block over bookings leaves them and
returns them as conflicts for the scenario to resolve (release or cancel) in the
same step - an unresolved one fails the runtime invariant. `allocate` never books
into a block. A joint allocation books in every pool or in none.

Bounded state. After every step the kernel prunes each pool (`prune`): bookings
and blocks that have ended leave the state. They are in the records: every
allocation of a step (`allocations`) and every other operation (`resource_ops`:
op, resource, booking, unit, at, before, after, reason, result) goes into that
step's record, taken from the pool before the state is hashed.
`history_problems` rebuilds each pool's timeline from the records of a whole
world - every continuation run, a branch's inherited prefix included - and finds
double bookings that the pruned state no longer shows.
"""
import copy
from typing import Callable, Dict, List, Optional, Tuple, Union

Duration = Union[int, float, Callable[[str, int, int], Union[int, float]]]
CHOICES = ("earliest_available", "longest_idle")


def pool(units: int, free_from: int = 0, attrs: Optional[List[Dict]] = None, variable: bool = False) -> Dict:
    if units < 1:
        raise ValueError("a pool has at least one unit")
    if attrs is not None and len(attrs) != units:
        raise ValueError(f"{len(attrs)} unit attributes for {units} units")
    p = {"next_free": [free_from] * units, "bookings": [], "next_id": 1}
    if free_from:
        p["free_from"] = free_from
    if attrs is not None:
        p["units"] = attrs
    if variable:
        p["durations"] = "variable"
    return p


def _chooser(choose, now: int, attrs):
    if choose == "earliest_available":
        return lambda u, nf: (max(now, nf[u]), u)
    if choose == "longest_idle":
        return lambda u, nf: (nf[u], u)
    if callable(choose):
        return lambda u, nf: choose(u, nf, now, attrs)
    raise ValueError(f"choose: one of {CHOICES} or a function")


def _new_id(p: Dict, name: str) -> str:
    n = p.get("next_id", 1)
    p["next_id"] = n + 1
    return f"{name}:{n}"


def _blocks(p: Dict, unit: int) -> List[Dict]:
    return sorted((b for b in p.get("blocks", []) if b["unit"] == unit), key=lambda b: b["start"])


def _after_blocks(p: Dict, unit: int, t: float) -> float:
    """The first minute >= t that lies in no block of the unit."""
    moved = True
    while moved:
        moved = False
        for b in _blocks(p, unit):
            if b["start"] <= t < b["until"]:
                t, moved = b["until"], True
    return t


def _fit(p: Dict, unit: int, start: float, length_of: Callable[[float], float]) -> Tuple[float, float]:
    """The earliest start >= `start` whose booking [start, start + length) meets no block."""
    for _ in range(1000):
        start = _after_blocks(p, unit, start)
        length = length_of(start)
        if length < 0:
            raise ValueError(f"a booking cannot last {length} minutes")
        clash = [b for b in _blocks(p, unit) if b["start"] < start + length and start < b["until"]]
        if not clash:
            return start, length
        start = min(b["until"] for b in clash)
    raise ValueError(f"no room for a booking of unit {unit} between its blocks")


def _effective(p: Dict) -> List[float]:
    """Per unit: next_free, moved past a block it falls into (the choice sees the
    raw times - "longest_idle" compares them, "earliest_available" takes now into account)."""
    return [_after_blocks(p, u, nf) for u, nf in enumerate(p["next_free"])]


def _recompute(p: Dict, unit: int) -> None:
    """next_free of a unit from what is left: the end of its last booking."""
    ends = [b["until"] for b in p["bookings"] if b["unit"] == unit]
    p["next_free"][unit] = max(ends + [p.get("free_from", 0)])


def _op(p: Dict, entry: Dict) -> Dict:
    p.setdefault("last_ops", []).append(entry)
    return entry


def _find(p: Dict, booking: str) -> Optional[Dict]:
    return next((b for b in p["bookings"] if b["id"] == booking), None)


def _book(state: Dict, name: str, pid: str, rank: int, competing: int, rule: str, duration: Duration,
          choose, not_before: Optional[float] = None, joint: Optional[str] = None,
          unit: Optional[int] = None) -> Dict:
    p, now = state["resources"][name], state["clock"]
    eff = _effective(p)
    if unit is None:
        key = _chooser(choose, now, p.get("units"))
        unit = min(range(len(eff)), key=lambda u: key(u, eff))
    earliest = max(now, eff[unit], not_before if not_before is not None else now)
    start, length = _fit(p, unit, earliest,
                         (lambda st: duration(pid, unit, st)) if callable(duration) else (lambda st: duration))
    if length < 0:
        raise ValueError(f"a booking of {name} cannot last {length} minutes")
    bid = _new_id(p, name)
    p["bookings"].append({"id": bid, "patient": pid, "start": start, "until": start + length, "unit": unit})
    p["next_free"][unit] = max(p["next_free"][unit], start + length)
    out = {"resource": name, "booking": bid, "patient": pid, "unit": unit, "requested_at": now, "start": start,
           "until": start + length, "rank": rank, "competing": competing, "units": len(p["next_free"]),
           "rule": rule}
    if joint:
        out["joint"] = joint
    return out


def allocate(state: Dict, name: str, ranked: List[str], rule: str, duration: Duration,
             choose: Union[str, Callable] = "earliest_available") -> List[Dict]:
    """Book a unit of pool `name` for each patient in `ranked`, in that order.
    Returns the allocations (also queued for the step's record)."""
    if not callable(duration) and duration < 0:
        raise ValueError(f"a booking of {name} cannot last {duration} minutes")
    _chooser(choose, state["clock"], None)                     # an unknown choice fails before booking
    out = [_book(state, name, pid, rank, len(ranked), rule, duration, choose)
           for rank, pid in enumerate(ranked, 1)]
    if out:
        state["resources"][name].setdefault("last_allocations", []).extend(out)
    return out


def allocate_joint(state: Dict, requests: List[Dict], rule: str,
                   together: bool = False) -> Tuple[List[Dict], Optional[str]]:
    """Several pools at once - an ambulance and an emergency doctor: every request
    booked, or none. A request: {"pool", "patient", "duration", "choose"
    (optional), "latest" (optional: the latest acceptable start)}. `together`:
    all start at the same minute (the latest of their earliest starts, moved on
    past blocks). Returns (allocations, None), or ([], reason) with nothing
    booked in any pool."""
    if not requests:
        return [], "no requests"
    names = [r["pool"] for r in requests]
    saved = {n: copy.deepcopy(state["resources"][n]) for n in set(names)}
    pending = {n: list(state["resources"][n].get("last_allocations", [])) for n in set(names)}
    joint = f"joint:{state['clock']}:" + "+".join(f"{n}:{saved[n].get('next_id', 1)}" for n in names)
    not_before = max(_probe(state, r) for r in requests) if together else None
    try:
        for _ in range(100):
            _undo(state, saved, pending)
            out, moved = [], None
            for i, r in enumerate(requests):
                a = _book(state, r["pool"], r["patient"], i + 1, len(requests), rule, r["duration"],
                          r.get("choose", "earliest_available"), not_before, joint)
                if r.get("latest") is not None and a["start"] > r["latest"]:
                    _undo(state, saved, pending)
                    return [], (f"{r['pool']} for {r['patient']}: earliest start {a['start']} after the latest "
                                f"acceptable {r['latest']}")
                if together and a["start"] != not_before:      # a block in the way: all start later
                    moved = a["start"]
                    break
                out.append(a)
            if moved is None:
                for a in out:
                    state["resources"][a["resource"]].setdefault("last_allocations", []).append(a)
                return out, None
            not_before = moved
    except Exception:
        _undo(state, saved, pending)
        raise
    _undo(state, saved, pending)
    return [], "no common start found"


def _probe(state: Dict, r: Dict) -> float:
    """The earliest start a request would get, booking nothing."""
    trial = {"resources": {r["pool"]: copy.deepcopy(state["resources"][r["pool"]])}, "clock": state["clock"]}
    return _book(trial, r["pool"], r["patient"], 1, 1, "", r["duration"],
                 r.get("choose", "earliest_available"))["start"]


def _undo(state: Dict, saved: Dict, pending: Dict) -> None:
    for n, p in saved.items():
        state["resources"][n] = copy.deepcopy(p)
        if pending[n]:
            state["resources"][n]["last_allocations"] = list(pending[n])
        else:
            state["resources"][n].pop("last_allocations", None)


def release(state: Dict, name: str, booking: str, at: Optional[float] = None, reason: str = "") -> Dict:
    """An active booking ends at `at` (default: now). A booking that has already
    ended or is unknown: nothing changes, recorded as `stale`. One that has not
    started: refused (cancel it). Later bookings of the unit keep their start."""
    p, now = state["resources"][name], state["clock"]
    at = now if at is None else at
    b = _find(p, booking)
    entry = {"op": "release", "resource": name, "booking": booking, "at": at, "reason": reason}
    if b is None or b["until"] <= at:
        return _op(p, {**entry, "unit": b["unit"] if b else None, "result": "stale"})
    if b["start"] > at:
        return _op(p, {**entry, "unit": b["unit"], "result": "refused: not started - cancel it"})
    before = dict(b)
    b["until"] = at
    _recompute(p, b["unit"])
    return _op(p, {**entry, "unit": b["unit"], "before": before, "after": dict(b), "result": "done"})


def cancel(state: Dict, name: str, booking: str, reason: str = "") -> Dict:
    """A booking that has not started leaves the pool. Started: refused (release it)."""
    p, now = state["resources"][name], state["clock"]
    b = _find(p, booking)
    entry = {"op": "cancel", "resource": name, "booking": booking, "at": now, "reason": reason}
    if b is None:
        return _op(p, {**entry, "unit": None, "result": "stale"})
    if b["start"] <= now:
        return _op(p, {**entry, "unit": b["unit"], "result": "refused: started - release it"})
    p["bookings"].remove(b)
    _recompute(p, b["unit"])
    return _op(p, {**entry, "unit": b["unit"], "before": b, "after": None, "result": "done"})


def block(state: Dict, name: str, unit: int, start: float, until: float, reason: str = "") -> Dict:
    """The unit is unavailable in [start, until). Bookings it overlaps stay and are
    returned as `conflicts` (kind `active` or `future`) - the scenario releases or
    cancels them in this step; left as they are, the runtime invariant fails."""
    p, now = state["resources"][name], state["clock"]
    if not 0 <= unit < len(p["next_free"]):
        raise ValueError(f"{name} has no unit {unit}")
    if until <= start:
        raise ValueError(f"a block of {name} must end after it starts ({start} - {until})")
    bid = _new_id(p, name)
    blk = {"id": bid, "unit": unit, "start": start, "until": until}
    p.setdefault("blocks", []).append(blk)
    conflicts = [{"booking": b["id"], "kind": "active" if b["start"] <= now else "future"}
                 for b in p["bookings"] if b["unit"] == unit and b["start"] < until and start < b["until"]]
    return _op(p, {"op": "block", "resource": name, "booking": bid, "unit": unit, "at": now, "before": None,
                   "after": blk, "reason": reason, "result": "done", "conflicts": conflicts})


def move(state: Dict, name: str, unit: int, location, reason: str = "") -> Dict:
    """The unit's location attribute changes now (allowed during a booking - moving
    is what a mission is). Later allocations by a location-aware choice see it."""
    p, now = state["resources"][name], state["clock"]
    if "units" not in p or not 0 <= unit < len(p["units"]):
        raise ValueError(f"{name} has no unit attributes for unit {unit}")
    before = p["units"][unit].get("location")
    p["units"][unit]["location"] = location
    return _op(p, {"op": "move", "resource": name, "booking": None, "unit": unit, "at": now, "before": before,
                   "after": location, "reason": reason, "result": "done"})


def available(state: Dict, name: str, at: float) -> List[int]:
    """The units neither booked nor blocked at minute `at` (read-only)."""
    p = state["resources"][name]
    busy = {b["unit"] for b in p["bookings"] + p.get("blocks", []) if b["start"] <= at < b["until"]}
    return [u for u in range(len(p["next_free"])) if u not in busy and at >= p.get("free_from", 0)]


def prune(state: Dict) -> None:
    """Bookings and blocks that have ended leave the state (the records keep them)."""
    now = state["clock"]
    for p in state.get("resources", {}).values():
        p["bookings"] = [b for b in p["bookings"] if b["until"] > now]
        if "blocks" in p:
            p["blocks"] = [b for b in p["blocks"] if b["until"] > now]
            if not p["blocks"]:
                del p["blocks"]


def take_records(state: Dict) -> Tuple[List[Dict], List[Dict]]:
    """This step's allocations and other operations, removed from the pools (the
    kernel puts them into the step's record before the state is hashed)."""
    pools = state.get("resources", {})
    allocations = [a for n in sorted(pools) for a in pools[n].pop("last_allocations", [])]
    ops = [o for n in sorted(pools) for o in pools[n].pop("last_ops", [])]
    return allocations, ops


def _until(b: Dict, slot: Optional[Union[int, float]]) -> float:
    if "until" in b:
        return b["until"]
    if slot is None:
        raise ValueError("a pool of fixed slots needs its slot length to be checked")
    return b["start"] + slot


def problems(p: Dict, slot: Optional[Union[int, float]] = None, what: str = "unit") -> List[str]:
    """Runtime invariants of the state: a unit never booked twice at once, never
    booked during a block, never more bookings at one moment than units. Bookings
    carry `until` (from 0.3.0); `slot` only for bookings recorded without it."""
    out = []
    units = len(p["next_free"])
    if [b for b in p["bookings"] + p.get("blocks", []) if not 0 <= b["unit"] < units]:
        out.append(f"a booking of a {what} that does not exist")
    spans = [(b["start"], _until(b, slot), b["unit"]) for b in p["bookings"]]
    for unit in range(units):
        mine = sorted((s, u) for s, u, n in spans if n == unit)
        if any(nxt[0] < prev[1] for prev, nxt in zip(mine, mine[1:])):
            out.append(f"{what} {unit} booked twice at once")
        for blk in p.get("blocks", []):
            if blk["unit"] == unit and any(s < blk["until"] and blk["start"] < u for s, u in mine):
                out.append(f"{what} {unit} booked during a block ({blk['id']})")
    for t in sorted({s for s, _, _ in spans}):
        if sum(1 for s, u, _ in spans if s <= t < u) > units:
            out.append(f"more {what}s busy at one time than there are")
            break
    return out


def history(start: Dict, records: List[Dict]) -> Dict[str, Dict]:
    """Each pool's whole timeline rebuilt from the records of a world (all its
    continuation runs in order; a branch: its inherited prefix and its own steps):
    {pool: {"units": n, "bookings": {id: booking}, "blocks": {id: block}, "problems": [...]}}."""
    out: Dict[str, Dict] = {}
    for name, p in (start or {}).get("resources", {}).items():
        out[name] = {"units": len(p["next_free"]), "bookings": {}, "blocks": {}, "problems": []}
        for b in p.get("bookings", []):
            if "id" in b:
                out[name]["bookings"][b["id"]] = dict(b)
        for b in p.get("blocks", []):
            out[name]["blocks"][b["id"]] = dict(b)
    for rec in records:
        for a in rec.get("allocations", []):
            h = out.setdefault(a["resource"], {"units": a["units"], "bookings": {}, "blocks": {}, "problems": []})
            if "booking" not in a:
                continue                                   # recorded before 0.3.0: no lifecycle
            if a["booking"] in h["bookings"]:
                h["problems"].append(f"booking {a['booking']} allocated twice")
            h["bookings"][a["booking"]] = {"id": a["booking"], "patient": a["patient"], "unit": a["unit"],
                                           "start": a["start"], "until": a["until"]}
        for o in rec.get("resource_ops", []):
            h = out.setdefault(o["resource"], {"units": None, "bookings": {}, "blocks": {}, "problems": []})
            if o.get("result") != "done":
                continue
            if o["op"] == "block":
                h["blocks"][o["booking"]] = dict(o["after"])
            elif o["op"] in ("release", "cancel"):
                if o["booking"] not in h["bookings"]:
                    h["problems"].append(f"{o['op']} of {o['booking']}, which was never allocated")
                elif o["op"] == "release":
                    h["bookings"][o["booking"]]["until"] = o["after"]["until"]
                else:
                    del h["bookings"][o["booking"]]
    return out


def history_problems(start: Dict, records: List[Dict], what: str = "unit") -> List[str]:
    """Historical invariants: over the whole recorded timeline no unit was ever
    booked twice at once or during a block, and every release or cancel named a
    booking that existed."""
    found = []
    for name, h in sorted(history(start, records).items()):
        found += [f"{name}: {x}" for x in h["problems"]]
        n = h["units"] or 1 + max([b["unit"] for b in h["bookings"].values()], default=0)
        pseudo = {"next_free": [0] * n,
                  "bookings": list(h["bookings"].values()), "blocks": list(h["blocks"].values())}
        found += [f"{name}: {x} (history)" for x in problems(pseudo, what=what)]
    return found
