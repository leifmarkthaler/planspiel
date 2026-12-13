"""A world's timeline - geometry only, from its verified records.

Every mark is a recorded thing: a decision (a step record at its clock), an event
the kernel processed in that step (at its recorded time), a resource transition
(the step's recorded allocations and resource operations). Nothing is simulated
or inferred here; the inspector shows each step's record as it is."""
from typing import Dict, List, Optional

WIDTH, LEFT, RIGHT, LANE_H, TOP = 960, 110, 20, 34, 18
LANES = ("decisions", "events", "resources")


def _at(value) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def build(records: List[Dict]) -> Optional[Dict]:
    """{"width", "height", "lanes", "marks", "ticks"} - None for a world without steps."""
    if not records:
        return None
    times = [_at(r.get("clock")) for r in records]
    for r in records:
        times += [_at(e.get("at")) for e in r.get("processed_events") or [] if isinstance(e, dict)]
    times = [t for t in times if t is not None]
    lo, hi = (min(times), max(times)) if times else (0.0, float(len(records)))
    if lo == hi:
        hi = lo + 1
    span = hi - lo
    x = lambda t: LEFT + (t - lo) / span * (WIDTH - LEFT - RIGHT)      # noqa: E731
    lane_y = {name: TOP + LANE_H * i + LANE_H / 2 for i, name in enumerate(LANES)}
    marks = []
    for i, r in enumerate(records):
        n = r.get("decision", i + 1)
        t = _at(r.get("clock"))
        cx = x(t) if t is not None else LEFT + i / max(len(records) - 1, 1) * (WIDTH - LEFT - RIGHT)
        marks.append({"lane": "decisions", "step": n, "x": cx, "y": lane_y["decisions"],
                      "invalid": bool(r.get("invalid_actions") or r.get("invalid_inputs")),
                      "title": f"decision {n} at {r.get('clock')}: {', '.join(map(str, r.get('decided') or []))}"})
        for e in r.get("processed_events") or []:
            e = e if isinstance(e, dict) else {"kind": str(e)}
            at = _at(e.get("at"))
            who = str(e.get("patient") or e.get("subject") or "")
            marks.append({"lane": "events", "step": n, "x": x(at) if at is not None else cx, "y": lane_y["events"],
                          "title": f"{e.get('kind', 'event')}{' ' + who if who else ''} at {e.get('at', '?')} "
                                   f"(processed in step {n})"})
        if r.get("allocations") or r.get("resource_ops"):
            k = len(r.get("allocations") or []) + len(r.get("resource_ops") or [])
            marks.append({"lane": "resources", "step": n, "x": cx, "y": lane_y["resources"],
                          "title": f"{k} resource transition{'s' if k != 1 else ''} in step {n}"})
    ticks = []
    import math
    step = 10 ** math.floor(math.log10(span / 6)) if span > 0 else 1
    for m in (1, 2, 5, 10):
        if span / (step * m) <= 8:
            step *= m
            break
    t = math.ceil(lo / step) * step
    while t <= hi + 1e-9:
        ticks.append({"x": x(t), "label": f"{t:g}"})
        t += step
    height = TOP + LANE_H * len(LANES) + 24
    return {"width": WIDTH, "height": height, "left": LEFT, "right": WIDTH - RIGHT, "marks": marks, "ticks": ticks,
            "lanes": [{"name": name, "y": lane_y[name]} for name in LANES], "axis_y": TOP + LANE_H * len(LANES)}


FAMILY_W, FAMILY_LEFT, FAMILY_ROW = 960, 250, 30


def family_layout(fam: Dict) -> Dict:
    """An original and its derived worlds on one decision axis: the original from 0 to its last
    decision; a branch or intervention leaves it after its branch point k (replayed history shared
    up to k); a full rerun runs from 0 again (nothing reused, the switch at k)."""
    rows = [fam["original"]] + fam["members"]
    last = max([r.get("moments") or 0 for r in rows] + [1])
    x = lambda n: FAMILY_LEFT + n / last * (FAMILY_W - FAMILY_LEFT - 20)      # noqa: E731
    out = []
    for i, r in enumerate(rows):
        y = 20 + FAMILY_ROW * i
        k = r.get("k")
        start = 0 if r["kind"] in ("original", "full rerun") or k is None else k
        out.append({**r, "y": y, "x0": x(start), "x1": x(r.get("moments") or 0), "xk": x(k) if k is not None else None,
                    "shared": r["kind"] in ("branch", "intervention") and k is not None})
    ticks = [{"x": x(n), "label": str(n)} for n in range(0, last + 1, max(1, last // 10))]
    return {"width": FAMILY_W, "height": 20 + FAMILY_ROW * len(rows) + 22, "rows": out, "ticks": ticks,
            "left": FAMILY_LEFT, "axis_y": 20 + FAMILY_ROW * len(rows), "x0": x(0)}


def align(a: List[Dict], b: List[Dict]) -> List[Dict]:
    """Two worlds' records side by side by decision number - what each recorded, and whether the
    recorded actions and resulting states are the same (by their recorded hashes)."""
    by_a = {r.get("decision"): r for r in a}
    by_b = {r.get("decision"): r for r in b}
    out = []
    for n in sorted(set(by_a) | set(by_b), key=lambda v: (v is None, v)):
        ra, rb = by_a.get(n), by_b.get(n)
        out.append({"decision": n, "a": ra, "b": rb,
                    "same_action": bool(ra and rb and ra.get("action_hash") == rb.get("action_hash")),
                    "same_state": bool(ra and rb and ra.get("resulting_state_hash") == rb.get("resulting_state_hash"))})
    return out
