"""
Shared resources - a kernel part every scenario can use: scanners, ambulances,
helicopters, beds. A pool is plain JSON in the state:

    state["resources"][name] = {"next_free": [minute per unit], "bookings": [...],
                                ("units": [attributes per unit], "durations": "variable")}

    pool(units, free_from=0, attrs=None, variable=False) -> a new pool
    allocate(state, name, ranked, rule, duration, choose="earliest_available") -> [allocation]
    problems(pool, slot=None) -> [problem]            the pool's invariants

The scenario decides the ORDER of the requests (its rule, on observable
information - `rule` says it in words, it goes into the record); the pool
decides the UNIT, by a stated choice:

    "earliest_available"   the unit free soonest from now; ties: the lowest number
    "longest_idle"         the unit free for the longest time; ties: the lowest number
    a function (unit, next_free, now, attrs) -> sort key   e.g. the nearest ambulance

`duration`: minutes per booking - a number (a slot), or a function
(patient, unit, start) -> minutes (a mission whose length depends on the unit,
e.g. its travel time). A pool of fixed slots books {patient, start, unit}; a
pool made with variable=True also records `until`, so its invariants can be
checked without knowing the durations.

Every allocation of a step goes into that step's record (the kernel takes
them from `last_allocations` before the state is hashed): resource, patient,
unit, requested_at, start, until, rank, competing, units, rule.
"""
from typing import Callable, Dict, List, Optional, Union

Duration = Union[int, float, Callable[[str, int, int], Union[int, float]]]
CHOICES = ("earliest_available", "longest_idle")


def pool(units: int, free_from: int = 0, attrs: Optional[List[Dict]] = None, variable: bool = False) -> Dict:
    if units < 1:
        raise ValueError("a pool has at least one unit")
    if attrs is not None and len(attrs) != units:
        raise ValueError(f"{len(attrs)} unit attributes for {units} units")
    p = {"next_free": [free_from] * units, "bookings": []}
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


def allocate(state: Dict, name: str, ranked: List[str], rule: str, duration: Duration,
             choose: Union[str, Callable] = "earliest_available") -> List[Dict]:
    """Book a unit of pool `name` for each patient in `ranked`, in that order.
    Returns the allocations (also queued for the step's record)."""
    p, now = state["resources"][name], state["clock"]
    nf = p["next_free"]
    key = _chooser(choose, now, p.get("units"))
    variable = p.get("durations") == "variable"
    out = []
    for rank, pid in enumerate(ranked, 1):
        unit = min(range(len(nf)), key=lambda u: key(u, nf))
        start = max(now, nf[unit])
        length = duration(pid, unit, start) if callable(duration) else duration
        if length < 0:
            raise ValueError(f"a booking of {name} cannot last {length} minutes")
        nf[unit] = start + length
        booking = {"patient": pid, "start": start, "unit": unit}
        if variable:
            booking["until"] = start + length
        p["bookings"].append(booking)
        out.append({"resource": name, "patient": pid, "unit": unit, "requested_at": now, "start": start,
                    "until": start + length, "rank": rank, "competing": len(ranked), "units": len(nf),
                    "rule": rule})
    if out:
        p.setdefault("last_allocations", []).extend(out)
    return out


def problems(p: Dict, slot: Optional[Union[int, float]] = None, what: str = "unit") -> List[str]:
    """A unit never booked twice at once; never more bookings at one moment
    than units. Fixed slots: give `slot`; a variable pool uses its `until`s."""
    variable = p.get("durations") == "variable"
    if not variable and slot is None:
        raise ValueError("a pool of fixed slots needs its slot length to be checked")
    out = []
    units = len(p["next_free"])
    if [b for b in p["bookings"] if not 0 <= b["unit"] < units]:
        out.append(f"a booking of a {what} that does not exist")
    for unit in range(units):
        mine = sorted((b["start"], b["until"] if variable else b["start"] + slot)
                      for b in p["bookings"] if b["unit"] == unit)
        if any(nxt[0] < prev[1] for prev, nxt in zip(mine, mine[1:])):
            out.append(f"{what} {unit} booked twice at once")
    moments = sorted({b["start"] for b in p["bookings"]})
    for t in moments:
        busy = sum(1 for b in p["bookings"]
                   if b["start"] <= t < (b["until"] if variable else b["start"] + slot))
        if busy > units:
            out.append(f"more {what}s busy at one time than there are")
            break
    return out
