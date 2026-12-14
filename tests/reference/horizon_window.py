"""An analytical reference for the observation window (F9, 0.5.4) - a test scenario, not shipped.

Subjects arrive at given minutes. Each is checked every EVERY minutes from its arrival while present,
is asked once, ASK_AFTER minutes after arriving, how much longer to stay (a decision), and leaves STAY
minutes after arriving plus that extension. Horizon H.

Its outcomes have closed forms under the horizon contract (observation window [0, H], decision window
[0, H)) - docs/validation/0.5.4-remediation/horizon-oracle.md derives them; tests/test_horizon_reference.py
compares. Equal-time order by priority: arrive 0, leave 1, ask 3, check 5 (a check at the minute of
leaving comes after the leaving: not counted)."""
import sys

from planspiel import core

H = 600
EVERY, STAY, ASK_AFTER = 60, 240, 30
PRIORITY = {"arrive": 0, "leave": 1, "ask": 3, "check": 5}


def initial_state(seed: int, arrivals):
    s = core.new_state(seed, {"version": 1, "name": "horizon_window"}, H)
    for i, at in enumerate(arrivals):
        pid = f"s{i + 1}"
        s["patients"][pid] = {"arrived": None, "left": None, "checks": [], "asked": False, "leave_at": None}
        core.schedule(s, at, "arrive", PRIORITY["arrive"], subject=pid)
    return core.first_moment(s, sys.modules[__name__])


def handle(s, ev):
    p, now = s["patients"][ev["subject"]], s["clock"]
    s.setdefault("trace", []).append((now, ev["kind"], ev["subject"]))
    if ev["kind"] == "arrive":
        p["arrived"] = now
        p["leave_at"] = now + STAY
        core.schedule(s, now, "check", PRIORITY["check"], subject=ev["subject"])
        core.schedule(s, now + ASK_AFTER, "ask", PRIORITY["ask"], subject=ev["subject"])
        core.schedule(s, now + STAY, "leave", PRIORITY["leave"], subject=ev["subject"], at_=now + STAY)
    elif ev["kind"] == "check":
        if p["left"] is None:
            p["checks"].append(now)
            core.schedule(s, now + EVERY, "check", PRIORITY["check"], subject=ev["subject"])
    elif ev["kind"] == "ask":
        return ev["subject"]
    elif ev["kind"] == "leave":
        if ev["at_"] == p["leave_at"] and p["left"] is None:      # a later extension moved it
            p["left"] = now
    return None


def validate(s, pid, action):
    extend = (action or {}).get("extend", 0)
    if not isinstance(extend, int) or extend < 0:
        return {"extend": 0}, "extend: a whole number of minutes, at least 0"
    return {"extend": extend}, None


def apply(s, applied):
    for pid, a in sorted(applied.items()):
        p = s["patients"][pid]
        p["asked"] = True
        if a["extend"]:
            p["leave_at"] += a["extend"]
            core.schedule(s, p["leave_at"], "leave", PRIORITY["leave"], subject=pid, at_=p["leave_at"])


def finished(s):
    ps = s["patients"].values()
    return "all left" if all(p["left"] is not None for p in ps) else False


def observe(s, pid):
    return {"minute": s["clock"], "subject": pid}


def observations(s):
    return {pid: observe(s, pid) for pid in s["pending"]}


def outcome(s, pid):
    p = s["patients"][pid]
    if p["arrived"] is None:
        return {"arrived": False, "checks": None, "time_in_system": None, "asked": False, "left": False}
    end = p["left"] if p["left"] is not None else s["clock"]           # censored at the end of observation
    return {"arrived": True, "checks": len(p["checks"]), "time_in_system": end - p["arrived"],
            "asked": p["asked"], "left": p["left"] is not None}
