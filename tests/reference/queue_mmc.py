"""
An analytical queueing reference - a MATHEMATICAL TEST SCENARIO, not a clinical
model (docs/validation/queueing-reference-spec.md): an M/M/c queue on the
kernel's event queue and the resource pool, against Erlang-C.

The clock counts SECONDS here (the kernel's integer clock, read as seconds);
rates are per minute and converted once. Customer n: an exponential gap and an
exponential service time, keyed by n - the same under every policy. Arrival
times are the continuous cumulative times rounded half up to the second
(gaps are not rounded, so rounding does not accumulate); service durations are
rounded the same way, 0 allowed. FCFS: each customer is booked at its arrival on
the free server with the lowest number (resources.allocate), start =
max(arrival, earliest free); customers of one second in the order of n.

One decision at second 0: the staffing level (servers 1..3). Optional
non-interventional checkpoints (world axis checkpoint_every_s) confirm it, so a
world can cross Gleitzeit's run limit; they change nothing.

    mmc(lam, mu, c) -> the analytical targets (continuous time)
    customer_draws(seed, n, lam_per_s, mu_per_s) -> (arrival times, service times), continuous
"""
import copy
import math
import sys
from typing import Dict, List, Optional, Tuple

from planspiel import core, resources

SCENARIO = {
    "name": "analytical queueing reference M/M/c (MATHEMATICAL TEST - artificial parameters)",
    "version": "0.1.0-reference",
    "engine_test": True,
    "clock_unit": "s",
}
RULE = "first come first served: the free server with the lowest number, at arrival; ties by customer number"
ROLES = {"manager": {"doc": "sets the staffing level"}}
ACTIONS = {"manager": {"servers": {"type": "int", "min": 1, "max": 3, "doc": "servers on duty"}}}
HIDDEN_KEYS: Tuple = ()
REVEALING: Dict = {}

WORLD = {
    "lambda_per_min": {"type": "float", "default": 0.4, "min": 0.001, "max": 10.0, "short": "l",
                       "doc": "arrival rate per minute"},
    "mu_per_min": {"type": "float", "default": 0.5, "min": 0.001, "max": 10.0, "short": "m",
                   "doc": "service rate per server per minute"},
    "warmup_s": {"type": "int", "default": 1800, "min": 0, "max": 10 ** 8, "short": "w", "doc": "warm-up, seconds"},
    "window_s": {"type": "int", "default": 7200, "min": 1, "max": 10 ** 8, "short": "t",
                 "doc": "observation window, seconds"},
    "checkpoint_every_s": {"type": "int", "default": 0, "min": 0, "max": 10 ** 8, "short": "cp",
                           "doc": "non-interventional staffing checkpoints every so many seconds (0: none)"},
}
METRICS = {
    "servers": {"kind": "count", "doc": "servers on duty"},
    "stable": {"kind": "flag", "doc": "rho < 1"},
    "cohort": {"kind": "count", "doc": "customers arriving in the observation window"},
    "share_waited": {"kind": "grade", "unit": "share", "doc": "P(wait > 0) in the cohort"},
    "mean_wait_s": {"kind": "grade", "unit": "s", "better": "lower", "doc": "mean wait in queue, cohort"},
    "mean_system_s": {"kind": "grade", "unit": "s", "better": "lower", "doc": "mean time in system, cohort"},
    "p_wait_gt_t1": {"kind": "grade", "unit": "share", "doc": "P(wait > 1/mu), cohort"},
    "p_wait_gt_t3": {"kind": "grade", "unit": "share", "doc": "P(wait > 3/mu), cohort"},
    "lq_time_avg": {"kind": "grade", "unit": "customers", "doc": "time-weighted queue length in the window"},
    "utilization": {"kind": "grade", "unit": "share", "doc": "busy share of the servers in the window"},
    "peak_outstanding": {"kind": "count", "doc": "most bookings outstanding at once (queue + in service)"},
}


def redundant(world: Dict) -> bool:
    return False


# ---------------------------------------------------------------- the analytical targets

def mmc(lam: float, mu: float, c: int) -> Dict[str, float]:
    """Steady-state M/M/c (Erlang C), any time unit; lam, mu in the same unit."""
    a, rho = lam / mu, lam / (c * mu)
    if rho >= 1:
        raise ValueError(f"unstable: rho = {rho:.3f} >= 1")
    tail = a ** c / (math.factorial(c) * (1 - rho))
    p0 = 1 / (sum(a ** n / math.factorial(n) for n in range(c)) + tail)
    C = tail * p0
    wq = C / (c * mu - lam)
    return {"rho": rho, "offered": a, "p0": p0, "p_wait": C, "wq": wq, "w": wq + 1 / mu, "lq": lam * wq,
            "l": lam * wq + a, "decay": c * mu - lam}


def p_wait_gt(lam: float, mu: float, c: int, t: float) -> float:
    m = mmc(lam, mu, c)
    return m["p_wait"] * math.exp(-m["decay"] * t)


# ---------------------------------------------------------------- draws

def _gap(state: Dict, n: int, lam_s: float, at: float) -> float:
    return -math.log(1.0 - core.keyed(state, "gap", n, at=at)) / lam_s


def _service(state: Dict, n: int, mu_s: float, at: float) -> float:
    return -math.log(1.0 - core.keyed(state, "service", n, at=at)) / mu_s


def _round(x: float) -> int:
    return int(math.floor(x + 0.5))


def customer_draws(seed: int, n: int, lam_per_s: float, mu_per_s: float) -> Tuple[List[float], List[float]]:
    """The first n customers' continuous arrival and service times (seconds) - the
    scenario's own keyed values, for comparisons that take them as plain lists."""
    ref, arrivals, services, t = {"seed": seed}, [], [], 0.0
    for i in range(1, n + 1):
        prev = _round(t)
        t += _gap(ref, i, lam_per_s, prev)
        arrivals.append(t)
        services.append(_service(ref, i, mu_per_s, _round(t)))
    return arrivals, services


# ---------------------------------------------------------------- the world

def initial_state(seed: int, lambda_per_min: float = 0.4, mu_per_min: float = 0.5, warmup_s: int = 1800,
                  window_s: int = 7200, checkpoint_every_s: int = 0, trace: Optional[Dict] = None,
                  scenario: Optional[Dict] = None) -> Dict:
    """`trace` (tests only): {"arrivals": [second, ...], "services": [seconds, ...]} instead of the draws."""
    sc = copy.deepcopy(scenario or SCENARIO)
    end = warmup_s + window_s
    state = core.new_state(seed, sc, end + 1, lam_s=lambda_per_min / 60.0, mu_s=mu_per_min / 60.0,
                           warmup_s=warmup_s, window_s=window_s, checkpoint_every_s=checkpoint_every_s,
                           trace=trace, servers=None, A=0.0, next_n=1,
                           m={"cohort": 0, "sum_wait": 0, "n_waited": 0, "sum_system": 0, "gt1": 0, "gt3": 0,
                              "area_q": 0, "busy": 0, "peak_outstanding": 0})
    core.schedule(state, 0, "open", priority=0)
    return core.first_moment(state, sys.modules[__name__])


def _next_arrival(state: Dict) -> None:
    """Schedule customer next_n - its rounded arrival time - unless it falls after the window."""
    n, end = state["next_n"], state["warmup_s"] + state["window_s"]
    tr = state.get("trace")
    if tr is not None:
        if n > len(tr["arrivals"]) or tr["arrivals"][n - 1] >= end:
            return
        at = tr["arrivals"][n - 1]
    else:
        state["A"] += _gap(state, n, state["lam_s"], _round(state["A"]))
        at = _round(state["A"])
        if at >= end:
            return
    core.schedule(state, max(at, state["clock"]), "arrival", priority=1, n=n)


def _clip(a: float, b: float, lo: float, hi: float) -> float:
    return max(0.0, min(b, hi) - max(a, lo))


def handle(state: Dict, event: Dict) -> Optional[str]:
    kind, now = event["kind"], state["clock"]
    if kind in ("open", "checkpoint"):
        return "manager"
    if kind != "arrival":
        raise ValueError(f"unknown event {kind}")
    n, tr = event["n"], state.get("trace")
    s = tr["services"][n - 1] if tr is not None else _round(_service(state, n, state["mu_s"], now))
    (a,) = resources.allocate(state, "servers", [f"c{n}"], RULE, s)
    start, end, m = a["start"], a["until"], state["m"]
    lo, hi = state["warmup_s"], state["warmup_s"] + state["window_s"]
    # outstanding: booked and not yet finished (pruning happens between steps, the queue runs within one)
    outstanding = sum(1 for b in state["resources"]["servers"]["bookings"] if b["until"] > now)
    m["peak_outstanding"] = max(m["peak_outstanding"], outstanding)
    m["area_q"] += _clip(now, start, lo, hi)
    m["busy"] += _clip(start, end, lo, hi)
    if lo <= now < hi:
        wait = start - now
        mu_s = state["mu_s"]
        m["cohort"] += 1
        m["sum_wait"] += wait
        m["n_waited"] += wait > 0
        m["sum_system"] += end - now
        m["gt1"] += wait > 1 / mu_s
        m["gt3"] += wait > 3 / mu_s
    state["next_n"] = n + 1
    _next_arrival(state)
    return None


def validate(state: Dict, key: str, action: Optional[Dict]) -> Tuple[Optional[Dict], Optional[str]]:
    if action is None:
        return action, None
    if state["servers"] is not None and action.get("servers") != state["servers"]:
        return action, f"a checkpoint confirms the staffing ({state['servers']}) - a change is not supported"
    return action, None


def apply(state: Dict, actions: Dict[str, Optional[Dict]]) -> None:
    now = state["clock"]
    for key in sorted(actions):
        a = actions[key] or {}
        if state["servers"] is None:                         # the opening decision
            c = int(a.get("servers") or 1)
            state["servers"] = c
            state["resources"]["servers"] = resources.pool(c, variable=True)
            _next_arrival(state)
        every = state["checkpoint_every_s"]
        if every and now + every < state["warmup_s"] + state["window_s"]:
            core.schedule(state, now + every, "checkpoint", priority=5)


def observe(state: Dict, key: str) -> Dict:
    pool = state["resources"].get("servers")
    waiting = sum(1 for b in pool["bookings"] if b["start"] > state["clock"]) if pool else 0
    return {"second": state["clock"], "servers": state["servers"], "waiting": waiting}


def observations(state: Dict) -> Dict[str, Dict]:
    return {k: observe(state, k) for k in state["pending"]}


def finished(state: Dict) -> bool:
    return False                                             # it ends when no event is left


def subjects(state: Dict) -> List[str]:
    return ["system"]


def outcome(state: Dict, sid: str) -> Dict:
    m, c, T = state["m"], state["servers"] or 1, state["window_s"]
    n = m["cohort"]

    def share(x):
        return round(x / n, 6) if n else None
    return {"servers": state["servers"], "stable": state["lam_s"] < c * state["mu_s"], "cohort": n,
            "share_waited": share(m["n_waited"]), "mean_wait_s": share(m["sum_wait"]),
            "mean_system_s": share(m["sum_system"]), "p_wait_gt_t1": share(m["gt1"]), "p_wait_gt_t3": share(m["gt3"]),
            "lq_time_avg": round(m["area_q"] / T, 6), "utilization": round(m["busy"] / (c * T), 6),
            "peak_outstanding": m["peak_outstanding"]}


POLICIES = {"manager": {
    "c1": lambda obs: {"servers": 1},
    "c2": lambda obs: {"servers": 2},
    "c3": lambda obs: {"servers": 3},
}}
