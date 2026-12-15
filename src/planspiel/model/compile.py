"""
The compiler: a Model -> the scenario contract (scenarios/__init__.py).

Everything a compiled scenario does is an event in the kernel's queue,
`{"kind": "op", "op": ..., "subject": ..., "node": ...}`, with the
priorities of PRIORITIES (lower first among the events of one minute):

    start     the subject arrives: baselines drawn, states initialised, the
              trigger "start" fires, drawn and scheduled events queued,
              periodic schedules begun
    update    a state node takes its `update` value (periodic: and the next is queued)
    set       an action's effect on a state node
    occur     an event happens: its time recorded, its trigger fires
    collect   a measure is collected - its value frozen now - and its release queued
    release   the value becomes visible; "released:<measure>" fires
    condition an event's `when` re-evaluated after one of its inputs changed (rising edge)
    hook      procedural code (fn(state, subject))
    decide    the decision of a role about the subject is due - handle() returns its key

Randomness: every draw is core.keyed(state, "model:<mechanism>",
[subject, mechanism, opportunity, slot], at=<the minute it takes effect>) -
no counters, so an opportunity that exists under two policies gets the same
disturbance. Opportunities: "baseline", "init", the schedule index g of a
periodic update, [minute, n] for one triggered at a minute (n: its index
among this mechanism's opportunities of the subject in that minute), a
measure's declared `opportunity`, "do" for an intervention, "after" for a
drawn event time (an initial condition: drawn at the start, at = start).

Subject state (state["patients"][id]): `hidden` (states, unobserved baselines,
hidden event times), `seen` (observed baselines and events), `released`
(measures: value, collected, released), `actions` (each action's last
fields), `pending` (specimens), `prev`/`updated` (previous(), elapsed()),
`cond` (each condition's last value and firing), `due` (decisions due per
role), `terminal`, `n` (this minute's opportunity counts - bounded).
"""
import copy
import itertools
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

from .. import core, geo, resources
from . import declared_resources as declared
from . import (COMPILER_VERSION, POLICY_NAMES, PRIORITIES, Model, ModelError, fields_of, in_declared_order,
               policy_inputs, visible_names)
from .expr import ExprError, parse

MAX_OPS_PER_MINUTE = 1000


def _pid(i: int) -> str:
    return f"p{i:02d}"


def parameter_problem(declared: Dict, given: Dict) -> Optional[str]:
    """Why parameter values cannot be set for a world: an undeclared name, or a value whose type is
    not the declared value's (an int is accepted for a float)."""
    for k, v in given.items():
        if k not in declared:
            return f"parameter {k!r}: the model declares {sorted(declared)}"
        d = declared[k]
        same = (type(v) is type(d)) or (isinstance(d, float) and isinstance(v, int) and not isinstance(v, bool))
        if not same:
            return f"parameter {k}: {v!r} is not a {type(d).__name__} like its declared value {d!r}"
        problem = number_problem(v)
        if problem:
            return f"parameter {k}: {problem}"
    return None


def number_problem(v) -> Optional[str]:
    """A parameter value an expression may read: a number must be finite and within the expressions'
    bound (F8, 0.5.4) - inf, nan or 1e20 would reach comparisons unchecked."""
    import math
    from .expr import MAX_VALUE
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if isinstance(v, float) and not math.isfinite(v):
        return f"{v!r} is not a finite number"
    if abs(v) > MAX_VALUE:
        return f"|{v!r}| exceeds the bound {MAX_VALUE:g}"
    return None


def build(model: Model, module_name: str) -> Dict[str, Any]:
    spec = model.spec()
    model_digest = core.digest(spec)
    spec = in_declared_order(spec)              # evaluation follows the recorded declaration order
    nodes = spec["nodes"]
    E = {}                                                   # parsed expressions, by text
    for t in [spec["arrival"]] + [v for n in nodes.values() for k, v in n.items()
                                   if k in ("expr", "init", "update", "of", "at", "after", "when", "available",
                                            "opportunity") and v is not None] + \
            [e["to"] for n in nodes.values() for e in n.get("effects", []) if "set" in e] + \
            [e["when"] for n in nodes.values() for e in n.get("effects", []) if e.get("when")] + \
            [iv["value"] for iv in spec["interventions"].values()] + [o["expr"] for o in spec["outcomes"].values()] + \
            [e["when"] for n in nodes.values() for e in n.get("effects", []) if e.get("when")] + \
            [text for _, text, _ in declared.expressions(spec)] + \
            [n["where"] for r in (spec.get("requirements") or {}).values() for alt in r["alternatives"] for n in alt
             if n["where"]]:
        E[t] = parse(t)
    USES_RESOURCES = "resources_schema" in spec                 # 0.5.5 - nothing below runs for a model without
    FACILITIES, POOLS = spec.get("facilities") or {}, spec.get("pools") or {}
    REQUIREMENTS, PATHWAYS = spec.get("requirements") or {}, spec.get("pathways") or {}
    DEMAND = spec.get("demand") or {}
    CALENDARS = spec.get("calendars") or {}
    OBSERVABLE = sorted(k for k, pl in POOLS.items() if pl.get("observable"))
    REGION = declared.load(spec.get("region")) if USES_RESOURCES else None
    REGION_SPEC = spec.get("region") or {}
    HELD = spec["horizon_min"] + 1_000_000          # D24: a held booking lasts until here unless its event releases it
    WEATHER = spec.get("weather")
    AREA_OF = {pl: area for area, lw in (spec.get("local_weather") or {}).items() for pl in lw["places"]}
    fields = fields_of(spec)
    roles = sorted({n["role"] for n in nodes.values() if n["kind"] == "action"})
    by_trigger: Dict[str, List[str]] = {}
    periodic: Dict[str, Dict] = {}
    for k, n in nodes.items():
        for t in n.get("on", []):
            if isinstance(t, dict):
                periodic[k] = t
            else:
                by_trigger.setdefault(t, []).append(k)
    hooks_by_trigger: Dict[str, List[str]] = {}
    for h, spec_h in spec["hooks"].items():
        for t in spec_h["on"]:
            hooks_by_trigger.setdefault(t, []).append(h)
    hook_fns = dict(model._hook_fns)
    conditions = {k: E[n["when"]] for k, n in nodes.items() if n["kind"] == "event" and n.get("when")}
    readers: Dict[str, List[str]] = {}                       # node -> the conditions that read it
    for c, e in conditions.items():
        for name in e.names | e.refs:
            readers.setdefault(name, []).append(c)
    hidden_keys = sorted(k for k, n in nodes.items()
                         if n["kind"] == "state" or (n["kind"] in ("baseline", "event") and not n.get("observed")))
    SCENARIO = {"name": spec["name"], "version": spec["version"], "model": spec["name"], "model_digest": model_digest,
                "compiler": COMPILER_VERSION, "params": copy.deepcopy(spec["params"]),
                "horizon_min": spec["horizon_min"]}

    def module():
        return sys.modules[module_name]

    # ------------------------------------------------------------ values and draws

    def env(state: Dict, p: Dict, extra: Optional[Dict] = None) -> Dict:
        e = dict(state["scenario"]["params"])
        e.update(index=p["index"], start=p["start"], now=state["clock"], t=state["clock"] - p["start"], via=None)
        for k, n in nodes.items():
            if n["kind"] in ("state", "baseline"):
                e[k] = p["hidden"].get(k, p["seen"].get(k))
            elif n["kind"] == "measure":
                r = p["released"].get(k)
                e[k] = r["value"] if r else None
            elif n["kind"] == "event":
                e[k] = p["hidden"].get(k, p["seen"].get(k)) is not None
            elif n["kind"] == "action":
                e[k] = p["actions"].get(k) is not None
        for f, a in fields.items():
            e[f] = (p["actions"].get(a) or {}).get(f)
        e.update(extra or {})
        return e

    def node_fn(state: Dict, p: Dict) -> Callable[..., Any]:
        def f(fn: str, name: str, what: Optional[str] = None):
            if fn == "realized":
                return realized(p, name, what)
            if fn == "free":
                return current(state, name)["free"]
            n = nodes[name]
            if fn in ("occurred", "when"):
                if n["kind"] == "event":
                    at = p["hidden"].get(name, p["seen"].get(name))
                elif n["kind"] == "action":
                    at = p["decided"].get(name)
                elif n["kind"] == "measure":
                    at = (p["released"].get(name) or {}).get("released")
                else:
                    at = p["updated"].get(name)
                return (at is not None) if fn == "occurred" else at
            if fn == "previous":
                return p["prev"].get(name)
            at = p["updated"].get(name)
            return None if at is None else state["clock"] - at
        return f

    def this_minute(p: Dict, now: int) -> None:
        if p["n"].get("minute") != now:
            p["n"] = {"minute": now, "counts": {}}

    def opportunity(state: Dict, p: Dict, mechanism: str) -> List:
        """[minute, n]: this mechanism's n-th opportunity of the subject in this minute."""
        now = state["clock"]
        this_minute(p, now)
        n = p["n"]["counts"].get(mechanism, 0)
        p["n"]["counts"][mechanism] = n + 1
        return [now, n]

    def evaluate(state: Dict, p: Dict, text: str, mechanism: str, opp, at: int, extra=None) -> Any:
        e = E[text]
        draw = (lambda i: core.keyed(state, f"model:{mechanism}", [p["id"], mechanism, opp, i], at=at)) \
            if e.draws else None
        return e.evaluate(env(state, p, extra), draw, node_fn(state, p))

    def intervened(state: Dict, node: str) -> Optional[Dict]:
        name = state.get("intervention", "none")
        iv = spec["interventions"].get(name)
        if not iv or iv["node"] != node:
            return None
        if state["clock"] < iv["from"] or (iv["until"] is not None and state["clock"] >= iv["until"]):
            return None
        return iv

    def assign(state: Dict, p: Dict, node: str, text: str, opp, at: int, extra=None) -> None:
        """A state or baseline node takes a value - its equation's, or an intervention's."""
        iv = intervened(state, node)
        if iv is not None:
            value = evaluate(state, p, iv["value"], node, ["do", opp], at, extra)
        else:
            value = evaluate(state, p, text, node, opp, at, extra)
        where = "seen" if nodes[node].get("observed") else "hidden"
        old = p[where].get(node)
        if node in p["updated"]:
            p["prev"][node] = old
        p[where][node] = value
        p["updated"][node] = state["clock"]
        changed(state, p, node)

    def changed(state: Dict, p: Dict, node: str) -> None:
        for c in readers.get(node, []):
            if p["cond"].get(c, {}).get("queued") != state["clock"]:
                p["cond"].setdefault(c, {})["queued"] = state["clock"]
                core.schedule(state, state["clock"], "op", PRIORITIES["condition"], op="condition",
                              subject=p["id"], node=c)

    # ------------------------------------------------------------ resources, requirements, pathways (0.5.5)

    def world_value(state: Dict, text: str, stream: str, key: List, at: int, extra: Optional[Dict] = None) -> Any:
        """An expression of the world (no subject): the parameters and `extra`; draws keyed by `key`."""
        e = dict(state["scenario"]["params"])
        e.update(extra or {})
        return E[text].evaluate(e, lambda i: core.keyed(state, stream, key + [i], at=at))

    def set_up_pools(state: Dict) -> None:
        """Every pool as a planspiel.resources pool; its drawn availability as blocks - per world and unit, before
        any subject, so every subject and pathway of the world meets the same draws (D6). An unannounced block
        (no lookahead, 0414dae) is drawn now but enters the pool only at its start: a reveal event, first at its
        minute (priority of a start, scheduled before every subject); the blocks of one minute together."""
        reveals: Dict[int, List[Dict]] = {}
        for name in sorted(POOLS):
            pl = POOLS[name]
            attrs = copy.deepcopy(pl["attrs"])
            if pl.get("base") is not None:                      # D17: every unit starts at its base
                attrs = [dict(a, location=pl["base"]) for a in (attrs or [{}] * pl["units"])]
            state["resources"][name] = resources.pool(pl["units"], attrs=attrs)
            for u in range(pl["units"]):
                extra = dict((pl["attrs"] or [{}] * pl["units"])[u], unit=u)
                if pl["occupied_until"]:
                    until = int(round(world_value(state, pl["occupied_until"], "model:pool",
                                                  [name, u, "occupied_until"], 0, extra)))
                    if until > 0:
                        resources.block(state, name, u, 0, until, "occupied")
                for b, blk in enumerate(pl["blocks"]):
                    if blk["when"] and not world_value(state, blk["when"], "model:pool", [name, u, "block", b, "when"],
                                                       0, extra):
                        continue
                    lo = int(round(world_value(state, blk["start"], "model:pool", [name, u, "block", b, "start"], 0,
                                               extra)))
                    hi = int(round(world_value(state, blk["until"], "model:pool", [name, u, "block", b, "until"], 0,
                                               extra)))
                    if hi > lo and blk.get("announced", True):
                        resources.block(state, name, u, lo, hi, "block")
                    elif hi > lo and lo <= spec["horizon_min"]:
                        reveals.setdefault(lo, []).append({"pool": name, "unit": u, "until": hi,
                                                           "interrupts": blk.get("interrupts", False)})
        for name in sorted(POOLS):                            # D27: closed outside the calendars' windows
            pl = POOLS[name]
            cals = [c for c in (pl.get("calendar"), (FACILITIES.get(pl["at"]) or {}).get("calendar")) if c]
            for c in cals:
                for lo, hi in closed(CALENDARS[c]):
                    for u in range(pl["units"]):
                        resources.block(state, name, u, lo, hi, f"calendar {c}")
        for minute in sorted(reveals):
            core.schedule(state, minute, "op", PRIORITIES["start"], op="reveal", blocks=reveals[minute])

    def closed(cal: Dict) -> List[Tuple[int, int]]:
        """D27: the closed intervals of a calendar from world minute 0 to two days past the horizon (so that a
        booking running past the horizon meets its closing)."""
        clock0 = cal["clock0"] if cal["clock0"] is not None else REGION_SPEC.get("clock0", 0)
        end = spec["horizon_min"] + 2 * 1440
        opened = []
        for d in range(-1, (end + clock0) // 1440 + 2):
            day0 = d * 1440 - clock0                          # world minute of that day's 00:00
            for w in cal["open"]:
                if w["days"] is None or (cal["weekday0"] + d) % 7 in w["days"]:
                    lo = day0 + w["from"]
                    hi = day0 + w["until"] + (1440 if w["until"] <= w["from"] else 0)
                    opened.append((max(0, lo), min(end, hi)))
        out, t = [], 0
        for lo, hi in sorted(x for x in opened if x[1] > x[0]):
            if lo > t:
                out.append((t, lo))
            t = max(t, hi)
        if t < end:
            out.append((t, end))
        return out

    def weather_at(state: Dict, minute: int, place: Optional[str] = None) -> Dict:
        """The weather at a world minute (and place): its slot's drawn values (keyed per world and slot - per area for
        a place in a local weather area, D29); calm without one."""
        area = AREA_OF.get(place)
        if area is not None:
            lw = spec["local_weather"][area]
            slot = int(minute) // lw["every"]
            return {f: float(world_value(state, lw[f], "model:weather", ["weather", area, slot, f], slot * lw["every"]))
                    for f in ("wind_ms", "visibility_km")}
        if not WEATHER:
            return geo.calm(minute)
        slot = int(minute) // WEATHER["every"]
        return {f: float(world_value(state, WEATHER[f], "model:weather", ["weather", slot, f],
                                     slot * WEATHER["every"]))
                for f in ("wind_ms", "visibility_km")}

    def need_pools(need: Dict) -> List[str]:
        return declared.pools_for(spec, need)

    def request_now(state: Dict, p: Dict, rname: str, key: List, path_name: Optional[str] = None,
                    deadline: Optional[int] = None, first: bool = True, rule: Optional[str] = None) -> Dict:
        """The requirement, now: its combinations in order, each all-or-none with a common start
        (resources.allocate_joint(..., together=True)) no later than `latest`; the first that succeeds is booked."""
        r, now = REQUIREMENTS[rname], state["clock"]
        latest = deadline if not first else None if r["latest"] is None else \
            now + int(round(evaluate(state, p, r["latest"], f"req:{rname}", key + ["latest"], now)))
        reasons, candidates = [], []
        for a, alt in enumerate(r["alternatives"], 1):
            # D19: a need by capability may use any pool at the facility that provides it - every assignment of
            # pools to the needs is a variant; the combination is its variant with the earliest common start
            # (ties: the pools in name order); a named pool is the only one.
            per_need, minutes, offsets = [], [], []
            for j, need in enumerate(alt):
                options = []
                for pname in need_pools(need):
                    attrs = state["resources"][pname].get("units") or \
                        [{}] * len(state["resources"][pname]["next_free"])
                    eligible = {u for u in range(len(attrs)) if not need["where"] or E[need["where"]].evaluate(
                        env(state, p, dict(attrs[u], unit=u)), None, node_fn(state, p))}
                    # D17/D19 correction (0414dae): the unit itself is part of the variant, so that a unit is chosen
                    # by the start its whole booking gets (the kernel's choice looks only at when a unit is next
                    # free, before fitting the booking around that unit's blocks)
                    options += [(pname, u) for u in sorted(eligible)]
                if not options:
                    reasons.append(f"combination {a}: no unit of {', '.join(need_pools(need))} meets "
                                   f"{need['where']}")
                    break
                per_need.append(options)
                minutes.append(HELD - now if need.get("hold") is not None else
                               int(round(evaluate(state, p, need["minutes"], f"req:{rname}", key + [a, j], now))))
                offsets.append(int(round(evaluate(state, p, need["offset"], f"req:{rname}", key + [a, j, "offset"],
                                                  now))) if need.get("offset") is not None else 0)
            if len(per_need) < len(alt):
                continue
            best, last_why = None, None
            solo: Dict = {}                       # each (pool, unit)'s own earliest whole-booking start
            for variant in itertools.product(*per_need):
                requests = [{"pool": pname, "patient": p["id"], "duration": minutes[j], "latest": latest,
                             "choose": only(unit)} for j, (pname, unit) in enumerate(variant)]
                if any(offsets):                    # D31: staggered starts around a reference start
                    requests = {"staggered": list(variant), "minutes": list(minutes), "offsets": list(offsets),
                                "latest": latest}
                    start, why = stagger(state, requests, p["id"], rname, book=False)
                else:
                    start, why = probe(state, requests, rname)
                if why is not None:
                    last_why = why
                    continue
                # ties at the same common start: the kernel's own rule (earliest_available) - the units free
                # soonest, then pool names and the lowest numbers
                for j, (pname, unit) in enumerate(variant):
                    if (pname, unit, minutes[j]) not in solo:
                        solo[(pname, unit, minutes[j])] = probe(state, [{"pool": pname, "patient": p["id"],
                                                                         "duration": minutes[j],
                                                                         "choose": only(unit)}], rname)[0]
                rank = (start, [solo[(pn, u, minutes[j])] for j, (pn, u) in enumerate(variant)], list(variant))
                if best is None or rank < best[0]:
                    best = (rank, requests)
            if best is None:
                reasons.append(f"combination {a}: {last_why}")
                continue
            candidates.append((best[0][0], a, best[1]))
            if r.get("choose", "first") == "first":
                break                                       # the first combination that can be booked
        if candidates:
            _, a, requests = min(candidates, key=lambda c: (c[0], c[1]))     # earliest; ties: declared order
            if isinstance(requests, dict):
                start, booked = stagger(state, requests, p["id"], rname, book=True)
                why = None if booked else "the staggered combination no longer fits"
            else:
                booked, why = resources.allocate_joint(state, requests, rule or f"requirement {rname}", together=True)
            if why is None:
                access = start if isinstance(requests, dict) else booked[0]["start"]
                holds = [n.get("hold") for n in r["alternatives"][a - 1]]
                for b, event in zip(booked, holds):
                    if event is not None:                   # D24: released when the subject's event occurs
                        p.setdefault("holds", {}).setdefault(event, []).append(
                            {"pool": b["resource"], "booking": b["booking"], "path": path_name})
                return {"requested": now, "access": access, "combination": a, "failed": False,
                        "bookings": [dict(x) for x in booked], "deadline": latest}
            reasons.append(f"combination {a}: {why} (after its probe succeeded - not expected)")
        return {"requested": now, "access": None, "combination": None, "failed": True, "bookings": [],
                "reasons": reasons, "deadline": latest}

    def redo(state: Dict, p: Dict, k: str, ctx: Dict) -> None:
        """A request asked again (D26 retry) or served in its turn (D23) - where it came from."""
        if ctx["kind"] == "request":
            r, _ = attempt(state, p, k, ctx["key"], k, ctx)
            if r is not None:
                p["paths"][k] = r
                own(r["bookings"], {"kind": "request", "name": k})
        elif ctx["kind"] == "leg":
            leg_requirement(state, p, k, ctx["n"], ctx)
        else:
            step(state, p, k, ctx["n"], ctx["i"], ctx)

    def attempt(state: Dict, p: Dict, rname: str, key: List, path_name: str, ctx: Dict):
        """A request of the requirement and its declared consequence (D26): (result, "done" | "abort" | "pending").
        "pending": a retry is scheduled (op retry, with ctx) - the caller resumes when it resolves."""
        now = state["clock"]
        req = REQUIREMENTS[rname]
        if req.get("priority") and ctx.get("served") is None:        # D23: wait for this minute's turn
            batch = state.setdefault("serve_batch", [])
            if not batch:
                core.schedule(state, now, "op", PRIORITIES["decide"], op="serve")
            batch.append({"subject": p["id"], "path": path_name, "ctx": {**ctx, "key": key},
                          "priority": evaluate(state, p, req["priority"], f"req:{rname}", key + ["priority"], now),
                          "order": len(batch)})
            return None, "pending"
        rule = None if ctx.get("served") is None else \
            f"requirement {rname}: priority {req['priority']} (higher first; ties by request)"
        r = request_now(state, p, rname, ctx.get("key", key), path_name, deadline=ctx.get("deadline"),
                        first=ctx["attempt"] == 1, rule=rule)
        if rule:
            for b in r["bookings"]:
                b["priority"] = ctx["served"]
        r["attempts"], r["key"] = ctx["attempt"], key
        if ctx["attempt"] > 1:
            r["requested"] = ctx["first"]
        mode = "continue" if ctx.get("divertible") else req.get("unavailable", "continue")    # D20 before D26
        if not r["failed"] or mode == "continue":
            return r, "done"
        if mode == "abort":
            return r, "abort"
        if retry_later(state, p, rname, key, path_name, {**ctx, "attempt": ctx["attempt"] + 1,
                                                        "first": ctx.get("first", now)}, r["deadline"]):
            return r, "pending"
        return r, "done"

    def only(unit: int):
        """A choice (resources' `choose`) that takes exactly this unit."""
        return lambda u, nf, now, attrs, want=unit: (u != want, u)

    def best_unit(state: Dict, pname: str, pid: str, rule: str, length, measure=lambda a: a["start"]) -> int:
        """The unit whose WHOLE booking (length(pid, unit, start)) can start first - each unit tried with
        resources.allocate on a copy of the pools; ties: the lowest number (D17/D19 correction, 0414dae)."""
        best = None
        for u in range(len(state["resources"][pname]["next_free"])):
            trial = {"clock": state["clock"], "resources": copy.deepcopy(state["resources"])}
            a = resources.allocate(trial, pname, [pid], rule + " (probe)", length, choose=only(u))[0]
            if best is None or measure(a) < best[0]:
                best = (measure(a), u)
        return best[1]

    def stagger(state: Dict, plan: Dict, pid: str, rname: str, book: bool):
        """D31: the earliest reference start R (no earlier than now - every offset) at which every need of the
        combination fits on its unit at exactly R + its offset - each fitted with resources.allocate on a view of the
        pools whose clock is R + offset (the kernel's joint allocation knows only a common start). Found on a copy;
        `book`: then booked the same way in the world (all or none), with requested_at = now. Returns (R, None) /
        (R, allocations), or (None, reason)."""
        now = state["clock"]
        R = max(now - off for off in plan["offsets"])
        for _ in range(1000):
            trial, moved = copy.deepcopy(state["resources"]), None
            for (pname, unit), length, off in zip(plan["staggered"], plan["minutes"], plan["offsets"]):
                a = resources.allocate({"clock": R + off, "resources": trial}, pname, [pid], f"requirement {rname}",
                                       length, choose=only(unit))[0]
                if a["start"] != R + off:
                    moved = max(moved or R, a["start"] - off)
            if moved is None:
                break
            R = moved
        else:
            return (None, "no common reference start found") if not book else (None, [])
        if R >= HELD:
            return (None, "a unit is held until an event (its release is not known)") if not book else (None, [])
        if plan["latest"] is not None and R > plan["latest"]:
            return (None, f"reference start {R} after the latest acceptable {plan['latest']}") if not book \
                else (None, [])
        if not book:
            return R, None
        out = []
        for (pname, unit), length, off in zip(plan["staggered"], plan["minutes"], plan["offsets"]):
            a = resources.allocate({"clock": R + off, "resources": state["resources"]}, pname, [pid],
                                   f"requirement {rname}", length, choose=only(unit))[0]
            a["requested_at"] = now                 # the request was made now (the view's clock was R + offset)
            out.append(a)
        return R, out

    def probe(state: Dict, requests: List[Dict], rname: str):
        """(the common start, None) a combination would get now, or (None, reason) - on a copy of the pools,
        nothing booked in the world (resources.allocate_joint on a trial state)."""
        trial = {"clock": state["clock"], "resources": copy.deepcopy(state["resources"])}
        booked, why = resources.allocate_joint(trial, requests, f"requirement {rname} (probe)", together=True)
        if why is None and booked[0]["start"] >= HELD:
            return None, "a unit is held until an event (its release is not known)"
        return (booked[0]["start"], None) if why is None else (None, why)

    def place_of(where: str) -> str:
        return FACILITIES[where]["place"] if where in FACILITIES else where

    def start_pathway(state: Dict, p: Dict, k: str) -> None:
        p["paths"][k] = {"started": state["clock"], "departure": None, "ready": None, "failed": False,
                         "aborted": False, "legs": [], "bookings": []}
        leg(state, p, k, 0)

    def leg(state: Dict, p: Dict, k: str, n: int) -> None:
        """Leg n sets out now: its vehicle booked (if any) for the travel time, which is the leg's minutes or
        geo.route in the region from the booking's start; the arrival is an event."""
        pw, rec = PATHWAYS[k], p["paths"][k]
        if rec.get("aborted"):
            return
        L = pw["legs"][n]
        frm = place_of(pw["origin"]) if n == 0 else \
            place_of(rec["legs"][n - 1].get("facility") or pw["legs"][n - 1]["to"])
        depart, arrive_at, extra, reason = trip(state, p, k, n, frm, L["to"], L["minutes"], L["mode"], [n, "minutes"])
        if n == 0:
            rec["departure"] = depart
        if reason:
            rec["failed"] = True
            rec["legs"].append({"depart": depart, "arrive": None, "access": None, "combination": None,
                                "leaves": None, "reason": reason})
            return
        rec["legs"].append({"depart": depart, "arrive": arrive_at, "access": None, "combination": None,
                            "leaves": None, "provides": [], **extra})
        core.schedule(state, arrive_at, "op", PRIORITIES["hook"], op="arrive", subject=p["id"], node=k, n=n)

    def trip(state: Dict, p: Dict, k: str, n: int, frm: str, to_facility: str, minutes: Optional[str],
             mode: Optional[str], draw: List):
        """A trip of leg n from place `frm` to a facility, now: its minutes, or routed by `mode`; with the leg's
        vehicle booked for it (a located one: approach, trip, return). (depart, arrive, extra, reason or None)."""
        L, rec, now = PATHWAYS[k]["legs"][n], p["paths"][k], state["clock"]
        to = place_of(to_facility)
        fixed = None if minutes is None else int(round(evaluate(state, p, minutes, f"path:{k}", draw, now)))
        why: Dict = {}

        def travel(start) -> int:
            if fixed is not None:
                return fixed
            r = geo.route(REGION, mode, frm, to, int(start), REGION_SPEC.get("clock0", 0),
                          lambda minute: weather_at(state, minute, frm), REGION_SPEC.get("night_ok", False))
            if not r["ok"]:
                why["reason"] = r["reason"]
            return r["minutes"] if r["ok"] else 0
        located = L["vehicle"] is not None and POOLS[L["vehicle"]].get("base") is not None
        extra: Dict = {}
        if located:
            depart, arrive_at, extra = located_trip(state, p, k, n, {**L, "mode": mode}, frm, to, travel, why)
        elif L["vehicle"] is not None:
            length = lambda pid, unit, start: travel(start)
            unit = best_unit(state, L["vehicle"], p["id"], f"pathway {k} leg {n + 1}", length)
            a = resources.allocate(state, L["vehicle"], [p["id"]], f"pathway {k} leg {n + 1}", length,
                                   choose=only(unit))[0]
            rec["bookings"].append({**a, "owner": {"kind": "vehicle", "path": k, "n": n}})
            depart, arrive_at = a["start"], a["until"]
        else:
            depart = now
            arrive_at = now + travel(now)
        return depart, arrive_at, extra, why.get("reason")

    def route_minutes(state: Dict, mode: str, a: str, b: str, at: int, why: Dict) -> int:
        """Minutes from place a to b leaving at `at` (0 if they are the same place); a failure is noted in `why`."""
        if a == b:
            return 0
        r = geo.route(REGION, mode, a, b, int(at), REGION_SPEC.get("clock0", 0),
                      lambda minute: weather_at(state, minute, a), REGION_SPEC.get("night_ok", False))
        if not r["ok"]:
            why["reason"] = r["reason"]
            return 0
        return r["minutes"]

    def located_trip(state: Dict, p: Dict, k: str, n: int, L: Dict, frm: str, to: str, travel, why: Dict):
        """D17: a vehicle with a location. The unit that can be at the pick-up first (free from, plus its approach
        from its current location; ties: the lowest number) is booked for approach + trip (+ the return to its base,
        when the pool or the leg says so) in one booking; afterwards it is where the trip ended (resources.move) or
        back at its base."""
        pname, rec = L["vehicle"], p["paths"][k]
        pool = state["resources"][pname]
        returns = L.get("return") == "base" or POOLS[pname].get("returns") == "base"
        base = POOLS[pname]["base"]

        def approach(u: int, t: float) -> int:
            return route_minutes(state, L["mode"], pool["units"][u]["location"], frm, t, why)
        parts: Dict[str, int] = {}

        def length(pid, unit, start) -> int:
            why.pop("reason", None)                  # only the accepted start's route counts (the last call)
            a = approach(unit, start)
            trip = travel(start + a)
            back = route_minutes(state, L["mode"], to, base, start + a + trip, why) if returns else 0
            parts.update(approach=a, trip=trip, back=back)
            return a + trip + back
        # the unit at the pick-up first, its whole booking (approach, trip, return) fitted around its blocks
        unit = best_unit(state, pname, p["id"], f"pathway {k} leg {n + 1}", length,
                         measure=lambda a: a["start"] + parts["approach"])
        a = resources.allocate(state, pname, [p["id"]], f"pathway {k} leg {n + 1}", length, choose=only(unit))[0]
        unit, before = a["unit"], pool["units"][a["unit"]]["location"]
        if why.get("reason"):                    # no route: the unit is not held and does not move
            if a["start"] > state["clock"]:
                resources.cancel(state, pname, a["booking"], f"pathway {k} leg {n + 1}: {why['reason']}")
            else:
                resources.release(state, pname, a["booking"], reason=f"pathway {k} leg {n + 1}: {why['reason']}")
            return a["start"], None, {"approach": None, "vehicle_unit": unit, "return_minutes": None,
                                      "vehicle_moves": []}
        rec["bookings"].append({**a, "owner": {"kind": "vehicle", "path": k, "n": n}})
        pick_up = a["start"] + parts["approach"]
        after = base if returns else to
        if after != before:
            resources.move(state, pname, unit, after, f"pathway {k} leg {n + 1}")
        extra = {"approach": parts["approach"], "vehicle_unit": unit, "return_minutes": parts["back"] if returns
                 else None, "vehicle_moves": [{"unit": unit, "from": before, "to": after}] if after != before else []}
        return pick_up, pick_up + parts["trip"], extra

    def arrive(state: Dict, p: Dict, k: str, n: int, c: int = 0) -> None:
        """At the facility (candidate c of the leg: 0 its own `to`, then its `divert` list): the leg's requirement
        there (or the first step of its sequence) requested now; after the stop, the next leg."""
        L, mine = PATHWAYS[k]["legs"][n], p["paths"][k]["legs"][n]
        if p["paths"][k].get("aborted") or mine.get("cut_at") is not None:
            return                                        # a stale arrival: its trip was cut (no lookahead)
        if L.get("divert"):
            mine["facility"] = L["to"] if c == 0 else L["divert"][c - 1]["to"]
            mine["arrive"] = state["clock"]
            mine.setdefault("tried", [])
            mine.setdefault("diversions", 0)
        if L.get("sequence"):
            mine["steps"] = []
            step(state, p, k, n, 0)
            return
        if L["requirement"] is None:
            finish_leg(state, p, k, n, mine["arrive"], state["clock"])
            return
        leg_requirement(state, p, k, n, {"kind": "leg", "n": n, "c": c, "attempt": 1, "first": state["clock"]})

    def leg_requirement(state: Dict, p: Dict, k: str, n: int, ctx: Dict) -> None:
        """The leg's requirement, asked now (again, when waiting - D26); not available and a candidate left (D20):
        divert there; resolved: the next leg, or the abort."""
        L, rec, mine = PATHWAYS[k]["legs"][n], p["paths"][k], p["paths"][k]["legs"][n]
        if rec.get("aborted"):
            return
        c = ctx.get("c", 0)
        divert = L.get("divert") or []
        rname = L["requirement"] if c == 0 else divert[c - 1]["requirement"]
        r, how = attempt(state, p, rname, ["path", k, n] if c == 0 else ["path", k, n, "divert", c], k,
                         {**ctx, "divertible": c < len(divert)})
        if how == "pending":
            return
        own(r["bookings"], {"kind": "leg", "path": k, "n": n})
        if divert:
            mine["tried"].append({"to": mine["facility"], "arrive": mine["arrive"], "access": r["access"],
                                  "failed": r["failed"]})
        if r["failed"] and c < len(divert):                 # D20: on to the next candidate, from here
            nxt = divert[c]
            depart, arrive_at, extra, reason = trip(state, p, k, n, place_of(mine["facility"]), nxt["to"],
                                                    nxt["minutes"], nxt["mode"] or L["mode"], [n, "divert", c + 1])
            mine["diversions"] += 1
            if reason:
                rec["failed"] = True
                mine.update(reason=reason, access=None)
                return
            mine.update(**extra)
            core.schedule(state, arrive_at, "op", PRIORITIES["hook"], op="arrive", subject=p["id"], node=k, n=n,
                          c=c + 1)
            return
        mine.update(access=r["access"], combination=r["combination"], attempts=r["attempts"], deadline=r["deadline"],
                    requested=r["requested"],
                    provides=sorted({c_ for b in r["bookings"] for c_ in POOLS[b["resource"]]["provides"]}))
        rec["bookings"] += r["bookings"]
        if r["failed"]:
            rec["failed"] = True
            mine["reasons"] = r["reasons"]
        if how == "abort":
            rec["aborted"] = True
            return
        if ctx.get("after_cut"):                             # asked again after a cut: the leg went on already
            if not r["failed"] and n + 1 == len(PATHWAYS[k]["legs"]):
                rec["ready"] = r["access"]
            rec["failed"] = path_failed(k, rec)
            return
        finish_leg(state, p, k, n, mine["arrive"], state["clock"])

    def step(state: Dict, p: Dict, k: str, n: int, i: int, ctx: Optional[Dict] = None) -> None:
        """D25: step i of leg n's sequence requested now; the next one `minutes` after this one's start or end
        (after a step that was not available: after its request); the leg finishes with its last step."""
        L, rec, now = PATHWAYS[k]["legs"][n], p["paths"][k], state["clock"]
        mine, s = rec["legs"][n], PATHWAYS[k]["legs"][n]["sequence"][i]
        if rec.get("aborted"):
            return
        ctx = ctx or {"kind": "step", "n": n, "i": i, "attempt": 1, "first": now}
        r, how = attempt(state, p, s["requirement"], ["path", k, n, "step", i], k, ctx)
        if how == "pending":
            return
        own(r["bookings"], {"kind": "step", "path": k, "n": n, "i": i})
        rec["bookings"] += r["bookings"]
        mine["steps"].append({"requirement": s["requirement"], "requested": r["requested"], "access": r["access"],
                              "combination": r["combination"], "failed": r["failed"], "attempts": r["attempts"],
                              "provides": sorted({c for b in r["bookings"] for c in POOLS[b["resource"]]["provides"]})})
        if r["failed"]:
            rec["failed"] = True
        if how == "abort":
            rec["aborted"] = True
            return
        if i + 1 == len(L["sequence"]):
            last = mine["steps"][-1]
            mine.update(access=last["access"], combination=last["combination"],
                        provides=sorted({c for st in mine["steps"] for c in st["provides"]}))
            finish_leg(state, p, k, n, mine["arrive"], requested_last=now)
            return
        nxt = L["sequence"][i + 1]
        if r["failed"]:
            base = now
        elif nxt["after"] == "start":
            base = r["access"]
        else:
            base = max(b["until"] for b in r["bookings"])
        gap = 0 if nxt["minutes"] is None else \
            int(round(evaluate(state, p, nxt["minutes"], f"path:{k}", [n, "step", i + 1], now)))
        core.schedule(state, max(now, base + gap), "op", PRIORITIES["hook"], op="step", subject=p["id"], node=k,
                      n=n, i=i + 1)

    def finish_leg(state: Dict, p: Dict, k: str, n: int, arrived: int, requested_last: Optional[int] = None) -> None:
        """After the stop (from the arrival; with a sequence, not before its last step was requested), the next leg;
        the last leg: ready."""
        pw, rec, now = PATHWAYS[k], p["paths"][k], state["clock"]
        L, mine = pw["legs"][n], rec["legs"][n]
        if n + 1 < len(pw["legs"]):
            stop = 0 if L["stop"] is None else int(round(evaluate(state, p, L["stop"], f"path:{k}", [n, "stop"],
                                                                  now)))
            mine["leaves"] = max(arrived + max(0, stop), requested_last if requested_last is not None else arrived)
            core.schedule(state, max(now, mine["leaves"]), "op", PRIORITIES["hook"], op="leg", subject=p["id"],
                          node=k, n=n + 1)
        else:
            rec["ready"] = mine["access"] if (L["requirement"] is not None or L.get("sequence")) else arrived

    def path_failed(k: str, rec: Dict) -> bool:
        """A pathway failed when a leg could not be travelled (or its trip was cut), or a requirement or sequence
        step of a reached leg has no access."""
        for j, l in enumerate(rec["legs"]):
            L = PATHWAYS[k]["legs"][j]
            if l.get("reason") or (l.get("cut_at") is not None and l.get("arrive") is None):
                return True
            if L["requirement"] is not None and l.get("access") is None and "requested" in l:
                return True
            if any(s.get("access") is None for s in l.get("steps") or []):
                return True
        return False

    def own(bookings: List[Dict], owner: Dict) -> None:
        for b in bookings:
            b["owner"] = owner

    def reveal(state: Dict, blocks: List[Dict]) -> None:
        """No lookahead (0414dae): unannounced blocks enter their pools now, all of this minute together. On a unit, a
        running booking finishes (the block applies from its end to the block's original end; a D24 hold: from its
        actual release) or, with `interrupts`, is released now; the block's conflicts - a booking starting now, later
        ones - are released or cancelled. Then each affected requirement once: its companions cut too, its D26
        consequence with its original deadline; a cut trip fails its leg (its arrival void, the vehicle back where
        it was)."""
        now, affected = state["clock"], []
        for blk in blocks:
            pname, u, until = blk["pool"], blk["unit"], blk["until"]
            pool = state["resources"][pname]
            start, defer = now, False
            for b in [b for b in pool["bookings"] if b["unit"] == u and b["start"] < now < b["until"]]:
                if blk["interrupts"]:
                    affected.append(cut(state, pname, b["id"]))
                elif b["until"] >= HELD:                    # a hold: the block starts at its actual release
                    defer = True
                    for q in state["patients"].values():
                        for hs in (q.get("holds") or {}).values():
                            for h in hs:
                                if h["booking"] == b["id"]:
                                    h["residual"] = {"unit": u, "until": until}
                else:
                    start = max(start, b["until"])
            if not defer and start < until:
                op = resources.block(state, pname, u, start, until, "unannounced (revealed at its start)")
                for c in op["conflicts"]:
                    affected.append(cut(state, pname, c["booking"]))
        done = set()
        for owner in affected:
            if owner is None or owner[0] in done:
                continue
            done.add(owner[0])
            sid, who = owner[1], owner[2]
            for b in [b for rec in state["patients"][sid]["paths"].values() for b in rec.get("bookings", [])
                      if b.get("owner") == who]:
                cut(state, b["resource"], b["booking"])     # the companions of the same requirement or trip
            consequence(state, state["patients"][sid], who)

    def cut(state: Dict, pname: str, booking: str):
        """A booking ends now (released if it has started - one starting now loses with no service - or cancelled);
        its subject's record follows. Returns (owner key, subject, owner) or None."""
        now, pool = state["clock"], state["resources"][pname]
        b = next((x for x in pool["bookings"] if x["id"] == booking), None)
        if b is None or b["until"] <= now and b["start"] < now:
            return None
        if b["start"] > now:
            resources.cancel(state, pname, booking, "an unannounced block")
        else:
            resources.release(state, pname, booking, reason="an unannounced block")
        for sid in sorted(state["patients"]):
            for rec in (state["patients"][sid].get("paths") or {}).values():
                for c in rec.get("bookings", []):
                    if c.get("booking") == booking and c.get("resource") == pname and c.get("cut_at") is None:
                        c.update(cut_at=now, until=max(c["start"], min(c["until"], now)),
                                 cancelled=c["start"] > now)
                        who = c.get("owner")
                        if who:
                            return (sid, *[str(who.get(x)) for x in ("kind", "name", "path", "n", "i")]), sid, who
        return None

    def consequence(state: Dict, p: Dict, who: Dict) -> None:
        """The cut requirement's D26 consequence, once, with its original deadline; a cut trip fails its leg."""
        now = state["clock"]
        if who["kind"] == "request":
            rec, rname = p["paths"][who["name"]], who["name"]
            rec.update(access=None, combination=None, failed=True, cut_at=now)
            if REQUIREMENTS[rname].get("unavailable") == "wait":
                retry_later(state, p, rname, rec["key"], rname, {"kind": "request", "key": rec["key"],
                            "attempt": rec["attempts"] + 1, "first": rec["requested"]}, rec["deadline"])
            return
        rec = p["paths"][who["path"]]
        n, L = who["n"], PATHWAYS[who["path"]]["legs"][who["n"]]
        mine = rec["legs"][n]
        rec["failed"] = True
        if who["kind"] == "vehicle":
            for mv in mine.get("vehicle_moves") or []:
                resources.move(state, L["vehicle"], mv["unit"], mv["from"], "trip cut by an unannounced block")
            mine.update(arrive=None, cut_at=now, reason="the trip was cut by an unannounced block")
            if n + 1 == len(PATHWAYS[who["path"]]["legs"]):
                rec["ready"] = None
            return
        if who["kind"] == "step":
            mine["steps"][who["i"]].update(access=None, combination=None, failed=True, cut_at=now)
            rname = L["sequence"][who["i"]]["requirement"]
        else:
            mine.update(access=None, combination=None, cut_at=now)
            rname = L["requirement"]
            if n + 1 == len(PATHWAYS[who["path"]]["legs"]):
                rec["ready"] = None
        mode = REQUIREMENTS[rname].get("unavailable", "continue")
        if mode == "abort":
            rec["aborted"] = True
        elif mode == "wait" and who["kind"] == "leg" and (mine.get("leaves") is None or mine["leaves"] > now):
            retry_later(state, p, rname, ["path", who["path"], n], who["path"],
                        {"kind": "leg", "n": n, "attempt": mine.get("attempts", 1) + 1, "first": mine["requested"],
                         "after_cut": True}, mine.get("deadline"))

    def retry_later(state: Dict, p: Dict, rname: str, key: List, path_name: str, ctx: Dict,
                    deadline: Optional[int]) -> bool:
        """D26 wait: the next attempt in retry_every minutes - unless the limit, the deadline or the horizon says no."""
        req, now = REQUIREMENTS[rname], state["clock"]
        every = int(round(evaluate(state, p, req["retry_every"], f"req:{rname}", key + ["retry", ctx["attempt"] - 1],
                                   now)))
        nxt = now + max(1, every)
        if (req.get("retries") is not None and ctx["attempt"] > req["retries"] + 1) or \
                (deadline is not None and nxt > deadline) or nxt > spec["horizon_min"]:
            return False
        again = {x: v for x, v in ctx.items() if x != "served"}      # a retry competes again in its minute (D23)
        core.schedule(state, nxt, "op", PRIORITIES["hook"], op="retry", subject=p["id"], node=path_name,
                      ctx={**again, "deadline": deadline})
        return True

    def schedule_arrival(state: Dict, name: str, i: int, at: int) -> None:
        d = DEMAND[name]
        until = spec["horizon_min"] if d["until"] is None else \
            int(round(world_value(state, d["until"], "model:demand", [name, "until"], 0)))
        if at < until and at <= spec["horizon_min"]:
            core.schedule(state, max(at, state["clock"]), "op", PRIORITIES["hook"], op="arrival", demand=name, i=i)

    def demand_arrival(state: Dict, name: str, i: int) -> None:
        """D22: arrival i of a background demand books its needs together now - the unit of each by the start its
        whole booking gets, across every pool that provides it (as a requirement's combination) - or is lost when it
        cannot start within `latest`; the next arrival follows after a drawn interarrival (at least one minute)."""
        d, now = DEMAND[name], state["clock"]
        who = f"{name}#{i}"
        minutes = [int(round(world_value(state, n["minutes"], "model:demand", [name, i, "minutes", j], now)))
                   for j, n in enumerate(d["needs"])]
        latest = None if d["latest"] is None else \
            now + int(round(world_value(state, d["latest"], "model:demand", [name, i, "latest"], now)))
        per_need = []
        for n in d["needs"]:
            options = []
            for pname in need_pools(n):
                attrs = state["resources"][pname].get("units") or [{}] * len(state["resources"][pname]["next_free"])
                options += [(pname, u) for u in range(len(attrs)) if not n["where"] or
                            world_value(state, n["where"], "model:demand", [name, i, "where"], now,
                                        dict(attrs[u], unit=u))]
            per_need.append(options)
        best = None
        for variant in itertools.product(*per_need):
            requests = [{"pool": pname, "patient": who, "duration": minutes[j], "latest": latest, "choose": only(u)}
                        for j, (pname, u) in enumerate(variant)]
            start, why = probe(state, requests, f"demand {name}")
            if why is None and (best is None or (start, list(variant)) < best[0]):
                best = ((start, list(variant)), requests)
        rec = {"at": now, "access": None, "lost": True, "bookings": []}
        if best is not None:
            booked, why = resources.allocate_joint(state, best[1], f"demand {name}", together=True)
            if why is None:
                rec.update(access=booked[0]["start"], lost=False, bookings=[dict(b) for b in booked])
        state["demand"][name].append(rec)
        gap = world_value(state, d["interarrival"], "model:demand", [name, i + 1, "interarrival"], now)
        schedule_arrival(state, name, i + 1, now + max(1, int(round(gap))))

    def current(state: Dict, pname: str) -> Dict:
        """D28: an observable pool now - each unit free or not at this minute (a booking or block covering it), and
        with 'release' the end of what covers it now (unknown for a hold); never a later booking or block."""
        now, pool = state["clock"], state["resources"][pname]
        units = []
        for u in range(len(pool["next_free"])):
            covering = [x for x in pool["bookings"] + pool.get("blocks", [])
                        if x["unit"] == u and x["start"] <= now < x["until"]]
            until = None
            if covering and POOLS[pname]["observable"] == "release" and all(x["until"] < HELD for x in covering):
                until = max(x["until"] for x in covering)
            units.append({"free": not covering and now >= pool.get("free_from", 0), "until": until})
        return {"free": sum(u["free"] for u in units), "units": units}

    def realized(p: Dict, name: str, what: str) -> Any:
        """A requirement's or pathway's realized value - None until it happened (or when it never did)."""
        rec = (p.get("paths") or {}).get(name)
        if rec is None:
            return None
        if name in REQUIREMENTS or what in ("departure", "ready", "failed", "aborted"):
            return rec.get(what)
        if what == "facility":                              # D20: where the last leg ended up
            return (rec["legs"][-1].get("facility") or PATHWAYS[name]["legs"][len(rec["legs"]) - 1]["to"]) \
                if rec["legs"] else None
        if what == "diversions":
            return sum(l.get("diversions", 0) for l in rec["legs"])
        if what.startswith("access@"):
            cap = what[7:]
            times = []
            for l in rec["legs"]:                           # a sequence's steps each, a plain leg as a whole
                for x in (l.get("steps") or [l]):
                    if x.get("access") is not None and cap in x.get("provides", []) and \
                            (l["leaves"] is None or x["access"] <= l["leaves"]):
                        times.append(x["access"])
            return min(times) if times else None
        head, _, n = what.partition(":")
        legs = rec["legs"]
        if head == "step":                                  # D25: "step:<leg>:<i>" - that step's access
            leg_n, _, i = n.partition(":")
            steps = legs[int(leg_n) - 1].get("steps") if leg_n.isdigit() and int(leg_n) <= len(legs) else None
            return steps[int(i) - 1]["access"] if steps and i.isdigit() and int(i) <= len(steps) else None
        if not n.isdigit() or not 1 <= int(n) <= len(legs):
            return None
        if head == "facility":
            return legs[int(n) - 1].get("facility") or PATHWAYS[name]["legs"][int(n) - 1]["to"]
        return legs[int(n) - 1].get({"arrival": "arrive"}.get(head, head))

    # ------------------------------------------------------------ triggers

    def trigger(state: Dict, p: Dict, name: str) -> None:
        """Everything that `name` triggers, queued at this minute by its priority."""
        now = state["clock"]
        for k in by_trigger.get(name, []):
            kind = nodes[k]["kind"]
            op = {"state": "update", "measure": "collect", "event": "occur", "action": "decide"}[kind]
            core.schedule(state, now, "op", PRIORITIES[op], op=op, subject=p["id"], node=k, via=name)
        for h in hooks_by_trigger.get(name, []):
            core.schedule(state, now, "op", PRIORITIES["hook"], op="hook", subject=p["id"], node=h)
        for op, part in (("request", REQUIREMENTS), ("follow", PATHWAYS)):     # by name - deterministic
            for k in sorted(part):
                if name in part[k]["on"]:
                    core.schedule(state, now, "op", PRIORITIES["hook"], op=op, subject=p["id"], node=k,
                                  triggered=True)

    def periodic_next(state: Dict, p: Dict, k: str, g: int) -> None:
        t = periodic[k]
        at = p["start"] + t["origin"] + g * t["every"]
        if t["until"] is not None and at >= p["start"] + t["until"]:
            return
        if at <= state["scenario"]["horizon_min"]:     # the observation window is [0, H] (horizon contract 2)
            core.schedule(state, at, "op", PRIORITIES["update"] if nodes[k]["kind"] == "state" else
                          PRIORITIES[{"measure": "collect", "event": "occur", "action": "decide"}[nodes[k]["kind"]]],
                          op="periodic", subject=p["id"], node=k, g=g)

    # ------------------------------------------------------------ the contract

    def initial_state(seed: int, patients: int = spec["subjects"], intervention: str = "none",
                      scenario: Optional[Dict] = None, **params) -> Dict:
        """`params`: model parameters set for this world (an experiment's `parameters:` axes) - in the
        world's scenario (state["scenario"]["params"]), so in every transition record's scenario_hash.
        A name the model does not declare, or a value of another type, is refused."""
        if intervention != "none" and intervention not in spec["interventions"]:
            raise ValueError(f"intervention {intervention!r}: none or one of {sorted(spec['interventions'])}")
        if not isinstance(patients, int) or not 1 <= patients <= 999:
            raise ValueError(f"patients: 1..999, got {patients!r}")
        problem = parameter_problem(spec["params"], params)
        if problem:
            raise ValueError(problem)
        sc = copy.deepcopy(scenario or SCENARIO)
        sc["params"].update(params)
        state = core.new_state(seed, sc, spec["horizon_min"], intervention=intervention)
        if USES_RESOURCES:
            set_up_pools(state)
        if DEMAND:                                            # D22: the first arrival of each background demand
            state["demand"] = {name: [] for name in sorted(DEMAND)}
            for name in sorted(DEMAND):
                first = int(round(world_value(state, DEMAND[name]["start"], "model:demand", [name, 0, "start"], 0)))
                schedule_arrival(state, name, 0, first)
        for i in range(1, patients + 1):
            pid = _pid(i)
            p = {"id": pid, "index": i, "start": 0, "hidden": {}, "seen": {}, "released": {}, "actions": {},
                 "decided": {}, "pending": [], "prev": {}, "updated": {}, "cond": {}, "due": {}, "terminal": False,
                 "n": {}, "ops": {}}
            if USES_RESOURCES:
                p["paths"] = {}
            arrival = E[spec["arrival"]].evaluate(env(state, p), None, None)
            p["start"] = int(arrival)
            state["patients"][pid] = p
            core.schedule(state, p["start"], "op", PRIORITIES["start"], op="start", subject=pid)
        return core.first_moment(state, module())

    def start(state: Dict, p: Dict) -> None:
        now = state["clock"]
        for k, n in nodes.items():
            if n["kind"] == "baseline":
                assign(state, p, k, n["expr"], "baseline", now)
        for k, n in nodes.items():
            if n["kind"] == "state":
                assign(state, p, k, n["init"], "init", now)
        for k, n in nodes.items():
            if n["kind"] == "event" and n.get("at") is not None:
                at = p["start"] + int(evaluate(state, p, n["at"], k, "at", now))
                core.schedule(state, max(at, now), "op", PRIORITIES["occur"], op="occur", subject=p["id"], node=k)
            if n["kind"] == "event" and n.get("after") is not None:
                delay = evaluate(state, p, n["after"], k, "after", now)      # an initial condition (at = start)
                core.schedule(state, now + max(0, int(round(delay))), "op", PRIORITIES["occur"], op="occur",
                              subject=p["id"], node=k)
        for k in periodic:
            periodic_next(state, p, k, 0)
        trigger(state, p, "start")

    def handle(state: Dict, event: Dict) -> Optional[str]:
        if event.get("op") == "reveal":                       # a world event - no subject
            reveal(state, event["blocks"])
            return None
        if event.get("op") == "arrival":                      # D22: background demand
            demand_arrival(state, event["demand"], event["i"])
            return None
        if event.get("op") == "serve":                        # D23: this minute's competing requests, by priority
            batch = sorted(state.pop("serve_batch", []), key=lambda e: (-e["priority"], e["order"]))
            for e in batch:
                redo(state, state["patients"][e["subject"]], e["path"], {**e["ctx"], "served": e["priority"]})
            return None
        p = state["patients"][event["subject"]]
        op, k, now = event["op"], event.get("node"), state["clock"]
        count = p["ops"].get(str(now), 0) + 1
        p["ops"] = {str(now): count}                                  # this minute only - bounded
        if count > MAX_OPS_PER_MINUTE:
            raise ModelError(f"{p['id']}: more than {MAX_OPS_PER_MINUTE} operations at minute {now} "
                             "(a same-minute cascade - declare a delay)")
        if op == "start":
            start(state, p)
            return None
        if p["terminal"] is not False and (now > p["terminal"] or op == "decide"):
            return None                       # a terminal subject: its minute's cascade ends, nothing later
        if op == "update":
            assign(state, p, k, nodes[k]["update"], opportunity(state, p, k), now, {"via": event.get("via")})
        elif op == "periodic":
            kind = nodes[k]["kind"]
            if kind == "state":
                assign(state, p, k, nodes[k]["update"], event["g"], now)
            elif kind == "measure":
                collect(state, p, k, ["g", event["g"]], "every")
            elif kind == "event":
                occur(state, p, k)
            elif kind == "action":
                periodic_next(state, p, k, event["g"] + 1)
                return decide(state, p, k)
            periodic_next(state, p, k, event["g"] + 1)
        elif op == "set":
            iv = intervened(state, k)
            if k in p["updated"]:
                p["prev"][k] = p["hidden"].get(k)
            p["hidden"][k] = event["value"] if iv is None else evaluate(state, p, iv["value"], k, ["do", now], now)
            p["updated"][k] = now
            changed(state, p, k)
        elif op == "occur":
            occur(state, p, k)
        elif op == "collect":
            collect(state, p, k, None, event.get("via"))
        elif op == "release":
            spec_k = event["specimen"]
            p["pending"] = [s for s in p["pending"] if s != spec_k]
            p["released"][k] = {"value": spec_k["value"], "collected": spec_k["collected"], "released": now}
            p["updated"][k] = now
            changed(state, p, k)
            trigger(state, p, f"released:{k}")
        elif op == "condition":
            n, c = nodes[k], p["cond"].setdefault(k, {})
            value = bool(evaluate(state, p, n["when"], k, opportunity(state, p, k), now))
            was, c["last"] = c.get("last", False), value
            if value and not was:
                fired = c.get("fired")
                if n["mode"] == "once" and fired is not None:
                    return None
                if n.get("refractory") is not None and fired is not None and now - fired < n["refractory"]:
                    return None
                c["fired"] = now
                core.schedule(state, now, "op", PRIORITIES["occur"], op="occur", subject=p["id"], node=k)
        elif op == "hook":
            hook_fns[k](state, p["id"])
        elif op in ("request", "follow"):
            part = (REQUIREMENTS if op == "request" else PATHWAYS)[k]
            if event.get("triggered") and part["when"] and not evaluate(state, p, part["when"], f"{op}:{k}",
                                                                       "when", now):
                return None
            if op == "request":
                r, how = attempt(state, p, k, ["request", now], k, {"kind": "request", "attempt": 1,
                                                                    "key": ["request", now], "first": now})
                if r is not None:
                    p["paths"][k] = r
                    own(r["bookings"], {"kind": "request", "name": k})
            else:
                start_pathway(state, p, k)
        elif op == "leg":
            leg(state, p, k, event["n"])
        elif op == "arrive":
            arrive(state, p, k, event["n"], event.get("c", 0))
        elif op == "step":
            step(state, p, k, event["n"], event["i"])
        elif op == "retry":                                        # D26: the requirement asked again
            redo(state, p, k, event["ctx"])
        elif op == "decide":
            return decide(state, p, k)
        return None

    def occur(state: Dict, p: Dict, k: str) -> None:
        n = nodes[k]
        where = "seen" if n.get("observed") else "hidden"
        if n["mode"] == "once" and p[where].get(k) is not None and not n.get("when"):
            return
        p[where][k] = state["clock"]
        p["updated"][k] = state["clock"]
        changed(state, p, k)
        for h in (p.get("holds") or {}).pop(k, []):          # D24: bookings held until this event end now
            resources.release(state, h["pool"], h["booking"], reason=f"held until {k}")
            res = h.get("residual")                          # an unannounced block revealed during the hold
            if res and state["clock"] < res["until"]:
                resources.block(state, h["pool"], res["unit"], state["clock"], res["until"],
                                "unannounced (revealed during a hold; from its release)")
            for b in p["paths"][h["path"]]["bookings"]:
                if b["booking"] == h["booking"]:
                    b["until"] = state["clock"]
        if n.get("terminal"):
            p["terminal"] = state["clock"]    # the minute it became terminal
            p["due"] = {}
        trigger(state, p, k)

    def collect(state: Dict, p: Dict, k: str, opp, via: Optional[str]) -> None:
        n, now = nodes[k], state["clock"]
        if opp is None:
            opp = evaluate(state, p, n["opportunity"], k, "opportunity", now, {"via": via}) \
                if n.get("opportunity") else opportunity(state, p, k)
            if n.get("opportunity"):
                this_minute(p, now)
                used = p["n"].setdefault("explicit", {}).setdefault(k, [])
                if opp in used:
                    raise ModelError(f"{p['id']}: two collections of {k} with the opportunity {opp} at minute {now}")
                used.append(opp)
        value = evaluate(state, p, n["of"], k, opp, now, {"via": via})
        specimen = {"value": value, "collected": now, "release": now + n["delay"]}
        p["pending"].append(specimen)
        core.schedule(state, now + n["delay"], "op", PRIORITIES["release"], op="release", subject=p["id"], node=k,
                      specimen=specimen)

    def decide(state: Dict, p: Dict, k: str) -> Optional[str]:
        """Due - unless `available=` says the action cannot be taken now: an agent is asked
        only while its choice can change something."""
        n = nodes[k]
        role = n["role"]
        if n.get("available") and not E[n["available"]].evaluate(env(state, p), None, node_fn(state, p)):
            return None
        due = p["due"].setdefault(role, [])
        if k not in due:
            due.append(k)
        return f"{role}:{role}/{p['id']}"

    def _key(key: str) -> Tuple[str, Dict]:
        w = core.who(key)
        return w["role"], w["subject"]

    def available(state: Dict, key: str) -> Dict[str, bool]:
        """Per action node of the key's role: due now and available (its `available=`)."""
        role, sid = _key(key)
        p = state["patients"][sid]
        out = {}
        for k, n in nodes.items():
            if n["kind"] != "action" or n["role"] != role:
                continue
            ok = k in p["due"].get(role, [])
            if ok and n.get("available"):
                ok = bool(E[n["available"]].evaluate(env(state, p), None, node_fn(state, p)))
            out[k] = ok
        return out

    def validate(state: Dict, key: str, action: Optional[Dict]) -> Tuple[Optional[Dict], Optional[str]]:
        if action is None:
            return action, None
        avail = available(state, key)
        role, _ = _key(key)
        for f, v in action.items():
            node = fields.get(f)
            if node is None or nodes[node]["role"] != role:
                return action, f"unknown field {f}"
            if v is not None and not avail.get(node):
                return action, f"{f}: the action {node} is not available now"
        return action, None

    def apply(state: Dict, actions: Dict[str, Optional[Dict]]) -> None:
        now = state["clock"]
        for key in sorted(actions):
            role, sid = _key(key)
            p = state["patients"][sid]
            a = actions[key] or {}
            due = list(p["due"].get(role, []))
            p["due"][role] = []
            for k in due:
                n = nodes[k]
                values = {f: a.get(f) for f in n["fields"]}
                if all(v is None for v in values.values()):
                    continue                                     # not taken (optional) or invalid
                p["actions"][k] = values
                p["decided"][k] = now
                for eff in n["effects"]:
                    if eff.get("when") and not E[eff["when"]].evaluate(env(state, p, values), None,
                                                                       node_fn(state, p)):
                        continue
                    if "set" in eff:
                        value = E[eff["to"]].evaluate(env(state, p, values), None, node_fn(state, p))
                        core.schedule(state, now + eff["delay"], "op", PRIORITIES["set"], op="set", subject=sid,
                                      node=eff["set"], value=value)
                    elif "follow" in eff or "request" in eff:
                        op = "follow" if "follow" in eff else "request"
                        core.schedule(state, now + eff["delay"], "op", PRIORITIES["hook"], op=op, subject=sid,
                                      node=eff[op])
                    else:
                        core.schedule(state, now + eff["delay"], "op", PRIORITIES["occur"], op="occur",
                                      subject=sid, node=eff["fire"])
                trigger(state, p, f"decided:{k}")

    def observe(state: Dict, key: str) -> Dict:
        role, sid = _key(key)
        p = state["patients"][sid]
        seen = visible_names(spec, role)
        avail = available(state, key)
        obs = {"subject": sid, "minute": state["clock"], "since_start": state["clock"] - p["start"],
               "measurements": {k: dict(v) for k, v in sorted(p["released"].items()) if k in seen},
               "known": {k: v for k, v in sorted(p["seen"].items()) if k in seen},
               "own_actions": {k: dict(v) for k, v in sorted(p["actions"].items()) if nodes[k]["role"] == role},
               "decide": sorted(k for k, ok in avail.items() if ok)}
        if OBSERVABLE:                                        # D28: the current state of the observable pools
            obs["resources"] = {k: current(state, k) for k in OBSERVABLE}
        return obs

    def observations(state: Dict) -> Dict[str, Dict]:
        return {k: observe(state, k) for k in state["pending"]}

    def finished(state: Dict) -> bool:
        return all(p["terminal"] is not False for p in state["patients"].values())

    def outcome(state: Dict, sid: str) -> Dict:
        p = state["patients"][sid]
        return {k: E[o_["expr"]].evaluate(env(state, p), None, node_fn(state, p))
                for k, o_ in spec["outcomes"].items()}

    def truth(state: Dict) -> Dict[str, Dict]:
        return {sid: dict(p["hidden"]) for sid, p in sorted(state["patients"].items())}

    ACTIONS = {}
    for role in roles:
        mine = {k: n for k, n in nodes.items() if n["kind"] == "action" and n["role"] == role}
        form = {}
        for k, n in mine.items():
            for f, fs in n["fields"].items():
                fs = dict(fs)
                fs.setdefault("doc", n.get("doc") or k)
                fs["optional"] = True                        # a node not due has no value
                form[f] = fs
        ACTIONS[role] = form
    WORLD = {"patients": {"type": "int", "default": spec["subjects"], "min": 1, "max": 999, "short": "p",
                          "doc": "subjects per world"}}
    if spec["interventions"]:
        WORLD["intervention"] = {"type": "str", "default": "none", "short": "do",
                                 "doc": "none or one of " + ", ".join(sorted(spec["interventions"]))}
    METRICS = {k: {kk: vv for kk, vv in o_["metric"].items() if vv is not None or kk == "better"}
               for k, o_ in spec["outcomes"].items()}

    CAST = {"bool": bool, "int": int, "float": float, "str": str}

    def declared_policy(pname: str):
        """A policy of the model (Model.policy): its fields from the role's observation only."""
        pol = spec["policies"][pname]
        role = pol["role"]
        exprs = {f: parse(t) for f, t in pol["fields"].items()}
        inputs = sorted(policy_inputs(spec, role) - POLICY_NAMES - set(spec["params"]))

        def observed(fn: str, name: str, *_):
            if fn == "free":                              # D28: from the observation, never from the state
                return obs_now["obs"]["resources"][name]["free"]
            raise ExprError(f"{fn}() in a declared policy")
        obs_now: Dict = {}

        def act(obs: Dict) -> Dict:
            obs_now["obs"] = obs
            env = dict(spec["params"])
            env.update({n: None for n in inputs})                           # not seen yet: None
            env.update(now=obs["minute"], since_start=obs["since_start"])
            env.update({k: v["value"] for k, v in obs["measurements"].items()})
            env.update(obs["known"])
            for k, values in obs["own_actions"].items():
                env[k] = True
                env.update(values)
            out = {}
            for k in obs["decide"]:                                          # the actions available now
                for f, fs in nodes[k]["fields"].items():
                    if f in exprs:
                        v = exprs[f].evaluate(env, None, observed)
                        if v is not None:
                            out[f] = CAST.get(fs.get("type"), lambda x: x)(v)
            return out
        act.__qualname__ = act.__name__ = f"declared_policy_{pname}"
        return act

    DECLARED_POLICIES: Dict[str, Dict] = {}
    for pname, pol in spec["policies"].items():
        DECLARED_POLICIES.setdefault(pol["role"], {})[pname] = declared_policy(pname)
    return {
        "SCENARIO": SCENARIO, "MODEL": spec, "MODEL_DIGEST": model_digest, "ACTIONS": ACTIONS,
        "ROLES": {r: {"doc": f"the {r}"} for r in roles}, "DECIDES": bool(roles), "WORLD": WORLD, "METRICS": METRICS,
        "HIDDEN_KEYS": tuple(hidden_keys), "DECLARED_POLICIES": DECLARED_POLICIES,
        "REVEALING": {r: copy.deepcopy(spec.get("revealing", {})) for r in roles},
        "initial_state": initial_state, "handle": handle, "validate": validate, "apply": apply,
        "observe": observe, "observations": observations, "finished": finished, "outcome": outcome,
        "truth": truth, "available": available, "weather_at": weather_at,
    }
