"""
An analytical causal reference - a MATHEMATICAL TEST SCENARIO, not a model of
any real system. Its true effects are known in closed form, so Planspiel's runs,
branches and statistics can be checked against them.

Structural model (artificial parameters, no real-world meaning):

    X  ~ Bernoulli(0.5)                       baseline risk group (1: high)
    U  ~ Uniform(0, 1)                        the patient's outcome disturbance
    p(a, X): untreated 0.20 / 0.40, treated 0.10 / 0.20   (low / high group)
    Y(a) = 1[U < p(a, X)]                     the adverse outcome under action a

    risk untreated 0.30, treated 0.15: risk difference -0.15, relative risk 0.50.
    The same U under both actions: Y(1) <= Y(0) for every patient - in this
    model treatment never harms anyone (a property of the model, not a finding).

Noise identities: X and U are keyed values (core.keyed) of (seed, variable,
patient) - the same whatever the policy, the order of events or any other
draw. A treated patient gets a monitoring event that draws from a sequential
stream ("shared"), an unrelated consumer of randomness: it must not move X
or U. With the world axis noise="sequential", X and U are drawn from that
same sequential stream instead - a deliberately broken coupling (a negative
control): the oracle check must then fail.

Patients arrive one per hour (p01, p02, ...); each is decided on arrival
(treat or not - ACTIONS), the outcome follows 30 minutes later. The decision
moment of patient i is i, so a switching agent "A>B@k" applies A to the
first k patients and B to the rest - the conditional policy switch.

    oracle(final, agent, world) -> [problem]   every patient's treatment and
        outcome against the structural equations, computed in closed form
        from the keyed values and the agent's rule - not by the simulation
"""
import copy
import json
import sys
from typing import Dict, List, Optional, Tuple

from .. import core

SCENARIO = {
    "name": "analytical causal reference (MATHEMATICAL TEST - artificial parameters)",
    "version": "0.1.0-reference",
    "engine_test": True,
    "p_high": 0.5,
    "risk": {"untreated": {"low": 0.20, "high": 0.40}, "treated": {"low": 0.10, "high": 0.20}},
    "arrival_every_min": 60,
    "outcome_after_min": 30,
    "monitoring_after_min": 10,
}
TRUE = {"risk_untreated": 0.30, "risk_treated": 0.15, "risk_difference": -0.15, "relative_risk": 0.50}

ACTIONS = {"patient": {"treat": {"type": "bool", "doc": "treat this patient"}}}
HIDDEN_KEYS = ("u", "y0", "y1")
# the risk group X is observed by design (it is not hidden); U and the potential outcomes are
# set only after the patient's decision and never observed
REVEALING: Dict = {}

WORLD = {
    "patients": {"type": "int", "default": 10, "min": 1, "max": 99, "short": "p", "doc": "patients per world"},
    "noise": {"type": "str", "default": "keyed", "short": "n",
              "doc": "keyed (X, U keyed per patient) or sequential (a broken coupling - negative control)"},
}
METRICS = {
    "high_risk": {"kind": "truth", "doc": "the baseline risk group X (1: high)"},
    "adverse": {"kind": "flag", "better": "lower", "safety": True, "doc": "Y: the adverse outcome"},
    "treated": {"kind": "flag", "doc": "treated"},
}


def redundant(world: Dict) -> bool:
    return False


def risk(scenario: Dict, treated: bool, high: bool) -> float:
    return scenario["risk"]["treated" if treated else "untreated"]["high" if high else "low"]


def _pid(i: int) -> str:
    return f"p{i:02d}"


# ---------------------------------------------------------------- the world

def initial_state(seed: int, patients: int = 10, noise: str = "keyed", scenario: Optional[Dict] = None) -> Dict:
    if noise not in ("keyed", "sequential"):
        raise ValueError(f"noise {noise!r} - keyed or sequential")
    if not isinstance(patients, int) or not 1 <= patients <= 99:
        raise ValueError(f"patients: 1..99, got {patients!r}")
    sc = copy.deepcopy(scenario or SCENARIO)
    state = core.new_state(seed, sc, (patients + 1) * sc["arrival_every_min"], noise=noise)
    for i in range(1, patients + 1):
        pid = _pid(i)
        state["patients"][pid] = {"id": pid, "index": i, "x": None, "treated": None, "monitored": False,
                                  "hidden": {}, "adverse": None}
        core.schedule(state, (i - 1) * sc["arrival_every_min"], "arrival", priority=0, patient=pid)
    return core.first_moment(state, sys.modules[__name__])


def _noise(state: Dict, variable: str, pid: str) -> float:
    if state["noise"] == "keyed":
        return core.keyed(state, variable, pid)
    return core.draw(state, "shared")                  # the negative control: one sequential stream


def validate(state: Dict, pid: str, action: Optional[Dict]) -> Tuple[Dict, Optional[Dict]]:
    return action, None                                # the form (ACTIONS) is all there is


def apply(state: Dict, actions: Dict[str, Optional[Dict]]) -> None:
    sc, now = state["scenario"], state["clock"]
    for pid in sorted(actions):
        p = state["patients"][pid]
        p["treated"] = bool((actions[pid] or {}).get("treat"))        # malformed: not treated
        if p["treated"]:
            core.schedule(state, now + sc["monitoring_after_min"], "monitoring", priority=1, patient=pid)
        core.schedule(state, now + sc["outcome_after_min"], "outcome", priority=2, patient=pid)


def handle(state: Dict, event: Dict) -> Optional[str]:
    p, kind, sc = state["patients"][event["patient"]], event["kind"], state["scenario"]
    if kind == "arrival":
        p["x"] = _noise(state, "baseline_x", p["id"]) < sc["p_high"]
        return p["id"]
    if kind == "monitoring":                          # an unrelated consumer of sequential randomness
        p["monitored"] = core.draw(state, "shared") < 0.5
        return None
    if kind == "outcome":
        u = _noise(state, "outcome_u", p["id"])
        p["hidden"] = {"u": round(u, 12), "y0": u < risk(sc, False, p["x"]), "y1": u < risk(sc, True, p["x"])}
        p["adverse"] = p["hidden"]["y1"] if p["treated"] else p["hidden"]["y0"]
        return None
    raise ValueError(f"unknown event {kind}")


def observe(state: Dict, pid: str) -> Dict:
    p = state["patients"][pid]
    return {"patient": pid, "risk_group": "high" if p["x"] else "low"}


def observations(state: Dict) -> Dict[str, Dict]:
    return {pid: observe(state, pid) for pid in state["pending"]}


def finished(state: Dict) -> bool:
    return all(p["adverse"] is not None for p in state["patients"].values())


def outcome(state: Dict, pid: str) -> Dict:
    p = state["patients"][pid]
    return {"high_risk": p["x"], "adverse": p["adverse"], "treated": p["treated"]}


def truth(state: Dict) -> Dict[str, Dict]:
    """The structural truth per patient for a dataset (planspiel.dataset):
    the risk group X, the disturbance U and both potential outcomes (once set)."""
    return {pid: {"x": p["x"], "u": p["hidden"].get("u"), "y0": p["hidden"].get("y0"), "y1": p["hidden"].get("y1"),
                  "treated": p["treated"]}
            for pid, p in sorted(state["patients"].items())}


def invariants_always(state: Dict) -> List[str]:
    """No harm in this model: Y(1) <= Y(0) for every patient with an outcome."""
    return [f"{pid}: Y(1) > Y(0)" for pid, p in sorted(state["patients"].items())
            if p["hidden"] and p["hidden"]["y1"] and not p["hidden"]["y0"]]


# ---------------------------------------------------------------- the closed-form oracle

def expected(seed: int, world: Dict, agent: str, scenario: Optional[Dict] = None) -> Dict[str, Dict]:
    """Every patient's X, treatment and Y in closed form: keyed X and U, the
    agent's rule applied to the observed risk group at decision i (a switching
    spec by decision moment; an intervention's action at its moment) - no
    events, no queue, no simulation."""
    from . import effective
    sc = scenario or SCENARIO
    ref = {"seed": seed}                               # core.keyed reads only the seed
    out = {}
    for i in range(1, world.get("patients", 10) + 1):
        pid = _pid(i)
        x = core.keyed(ref, "baseline_x", pid) < sc["p_high"]
        spec = effective(agent, i, pid)                 # the decider of moment i is patient i
        if spec.startswith("do:"):                     # an intervention's moment: the given action
            treat = bool(json.loads(spec[3:]).get("treat"))
        else:
            treat = bool(POLICIES[spec]({"patient": pid, "risk_group": "high" if x else "low"})["treat"])
        u = core.keyed(ref, "outcome_u", pid)
        out[pid] = {"high_risk": x, "treated": treat, "adverse": u < risk(sc, treat, x)}
    return out


def oracle(final: Dict, agent: str, world: Dict) -> List[str]:
    """[problem] - every patient against expected(); [] when the world is the
    structural model's."""
    want = expected(final["seed"], world, agent, final["scenario"])
    return [f"{pid}: simulated {outcome(final, pid)}, structural model {w}"
            for pid, w in want.items() if outcome(final, pid) != w]


# ---------------------------------------------------------------- policies

POLICIES = {
    "treat_none": lambda obs: {"treat": False},
    "treat_all": lambda obs: {"treat": True},
    "treat_high": lambda obs: {"treat": obs["risk_group"] == "high"},
}


def MAX_PENDING(state):
    """At most one pending decision per patient at any moment: the declared maximum of pending decision keys
    (planspiel.capacity - how many complete moments fit one Gleitzeit run)."""
    return {"patient": len(state["patients"])}
