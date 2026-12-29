"""
An analytical causal reference with interference - a MATHEMATICAL TEST
SCENARIO, not a model of any real system (docs/validation/causal-reference-shared-spec.md).

causal_reference's structural model, with patients in pairs that share one
treatment slot: the first patient's treatment can take the slot from the
second. So replacing one decision changes two outcomes - the recipient's
(direct effect) and the other patient's (spillover) - and both are known in
closed form.

    X ~ Bernoulli(0.5), U ~ Uniform(0, 1)        keyed per patient (seed, variable, patient)
    p(t, X): untreated 0.20 / 0.40, treated 0.10 / 0.20
    Y(t) = 1[U < p(t, X)]
    T_first = A_first;  T_second = A_second (1 - T_first) with one slot, A_second with two

Pair j arrives at minute 60 (j - 1): its first patient then, its second 10
minutes later; each decides on arrival (moments 2j - 1 and 2j). A treated
patient holds the pair's slot (planspiel.resources) for 60 minutes; a request
without a free slot is not treated (`refused_slot`), not an invalid action.
The outcome follows 30 minutes after the decision. Pairs share nothing.

World axis slots = 2 is the negative control: the interference disappears.

    oracle(final, agent, world) -> [problem]   every patient against the closed form,
        computed from the keyed X and U and the agent spec - no queue, no pool
"""
import copy
import json
import sys
from typing import Dict, List, Optional, Tuple

from .. import core, resources

SCENARIO = {
    "name": "analytical causal reference with interference (MATHEMATICAL TEST - artificial parameters)",
    "version": "0.1.0-reference",
    "engine_test": True,
    "p_high": 0.5,
    "risk": {"untreated": {"low": 0.20, "high": 0.40}, "treated": {"low": 0.10, "high": 0.20}},
    "pair_every_min": 60,
    "second_after_min": 10,
    "slot_hold_min": 60,
    "outcome_after_min": 30,
}
ALLOCATION_RULE = "the pair's slot, first come first served at the moment of the request; none free: not treated"

ACTIONS = {"patient": {"treat": {"type": "bool", "doc": "request treatment for this patient"}}}
HIDDEN_KEYS = ("u", "y0", "y1")
REVEALING: Dict = {}

WORLD = {
    "pairs": {"type": "int", "default": 5, "min": 1, "max": 49, "short": "pr", "doc": "pairs of patients per world"},
    "slots": {"type": "int", "default": 1, "min": 1, "max": 2, "short": "s",
              "doc": "treatment slots per pair - 2: no interference (negative control)"},
}
METRICS = {
    "high_risk": {"kind": "truth", "doc": "the baseline risk group X (1: high)"},
    "adverse": {"kind": "flag", "better": "lower", "safety": True, "doc": "Y: the adverse outcome"},
    "requested": {"kind": "flag", "doc": "treatment requested (the agent's action)"},
    "treated": {"kind": "flag", "doc": "treated (a slot was free)"},
}


def redundant(world: Dict) -> bool:
    return False


def risk(scenario: Dict, treated: bool, high: bool) -> float:
    return scenario["risk"]["treated" if treated else "untreated"]["high" if high else "low"]


def _pid(i: int) -> str:
    return f"p{i:02d}"


# ---------------------------------------------------------------- the world

def initial_state(seed: int, pairs: int = 5, slots: int = 1, scenario: Optional[Dict] = None) -> Dict:
    if not isinstance(pairs, int) or not 1 <= pairs <= 49:
        raise ValueError(f"pairs: 1..49, got {pairs!r}")
    if slots not in (1, 2):
        raise ValueError(f"slots: 1 or 2, got {slots!r}")
    sc = copy.deepcopy(scenario or SCENARIO)
    state = core.new_state(seed, sc, (pairs + 1) * sc["pair_every_min"], slots=slots)
    for j in range(1, pairs + 1):
        state["resources"][f"slot{j}"] = resources.pool(slots, variable=True)
        for position, offset in (("first", 0), ("second", sc["second_after_min"])):
            i = 2 * j - (1 if position == "first" else 0)
            pid = _pid(i)
            state["patients"][pid] = {"id": pid, "index": i, "pair": j, "position": position, "x": None,
                                      "requested": None, "treated": None, "refused_slot": False, "hidden": {},
                                      "adverse": None}
            core.schedule(state, (j - 1) * sc["pair_every_min"] + offset, "arrival", priority=0, patient=pid)
    return core.first_moment(state, sys.modules[__name__])


def validate(state: Dict, pid: str, action: Optional[Dict]) -> Tuple[Dict, Optional[Dict]]:
    return action, None                                # the form (ACTIONS) is all there is


def apply(state: Dict, actions: Dict[str, Optional[Dict]]) -> None:
    sc, now = state["scenario"], state["clock"]
    for pid in sorted(actions):
        p = state["patients"][pid]
        p["requested"] = bool((actions[pid] or {}).get("treat"))      # malformed: no request
        p["treated"] = False
        if p["requested"]:
            pool = f"slot{p['pair']}"
            if resources.available(state, pool, now):
                resources.allocate(state, pool, [pid], ALLOCATION_RULE, sc["slot_hold_min"])
                p["treated"] = True
            else:
                p["refused_slot"] = True
        core.schedule(state, now + sc["outcome_after_min"], "outcome", priority=2, patient=pid)


def handle(state: Dict, event: Dict) -> Optional[str]:
    p, sc = state["patients"][event["patient"]], state["scenario"]
    if event["kind"] == "arrival":
        p["x"] = core.keyed(state, "baseline_x", p["id"], at=state["clock"]) < sc["p_high"]
        return p["id"]
    if event["kind"] == "outcome":
        u = core.keyed(state, "outcome_u", p["id"], at=state["clock"])
        p["hidden"] = {"u": round(u, 12), "y0": u < risk(sc, False, p["x"]), "y1": u < risk(sc, True, p["x"])}
        p["adverse"] = p["hidden"]["y1"] if p["treated"] else p["hidden"]["y0"]
        return None
    raise ValueError(f"unknown event {event['kind']}")


def observe(state: Dict, pid: str) -> Dict:
    p = state["patients"][pid]
    return {"patient": pid, "risk_group": "high" if p["x"] else "low", "position": p["position"]}


def observations(state: Dict) -> Dict[str, Dict]:
    return {pid: observe(state, pid) for pid in state["pending"]}


def finished(state: Dict) -> bool:
    return all(p["adverse"] is not None for p in state["patients"].values())


def outcome(state: Dict, pid: str) -> Dict:
    p = state["patients"][pid]
    return {"high_risk": p["x"], "adverse": p["adverse"], "requested": p["requested"], "treated": p["treated"]}


def truth(state: Dict) -> Dict[str, Dict]:
    return {pid: {"x": p["x"], "u": p["hidden"].get("u"), "y0": p["hidden"].get("y0"), "y1": p["hidden"].get("y1"),
                  "treated": p["treated"], "pair": p["pair"]}
            for pid, p in sorted(state["patients"].items())}


def invariants_always(state: Dict) -> List[str]:
    """Y(1) <= Y(0) for every patient with an outcome; never both of a pair treated with one slot."""
    out = [f"{pid}: Y(1) > Y(0)" for pid, p in sorted(state["patients"].items())
           if p["hidden"] and p["hidden"]["y1"] and not p["hidden"]["y0"]]
    if state.get("slots", 1) == 1:
        pairs: Dict[int, int] = {}
        for p in state["patients"].values():
            pairs[p["pair"]] = pairs.get(p["pair"], 0) + bool(p["treated"])
        out += [f"pair {j}: two treated with one slot" for j, n in sorted(pairs.items()) if n > 1]
    return out


# ---------------------------------------------------------------- the closed-form oracle

def _decision(agent: str, n: int, observation: Dict) -> bool:
    """The agent's request at decision moment n - for the decider of that moment (its
    key is the patient id): an intervention naming another decider does not apply."""
    from . import effective
    spec = effective(agent, n, observation["patient"])
    if spec.startswith("do:"):                         # an intervention's moment: the given action
        return bool(json.loads(spec[3:]).get("treat"))
    return bool(POLICIES[spec](observation)["treat"])


def expected(seed: int, world: Dict, agent: str, scenario: Optional[Dict] = None) -> Dict[str, Dict]:
    """Every patient's X, request, treatment and Y from the structural equations:
    T_first = A_first, T_second = A_second (1 - T_first) with one slot - no events,
    no queue, no resource pool."""
    sc = scenario or SCENARIO
    ref = {"seed": seed}                               # core.keyed reads only the seed
    slots = world.get("slots", 1)
    out = {}
    for j in range(1, world.get("pairs", 5) + 1):
        treated_first = False
        for position in ("first", "second"):
            i = 2 * j - (1 if position == "first" else 0)
            pid = _pid(i)
            x = core.keyed(ref, "baseline_x", pid) < sc["p_high"]
            a = _decision(agent, i, {"patient": pid, "risk_group": "high" if x else "low", "position": position})
            t = a if position == "first" or slots >= 2 else a and not treated_first
            if position == "first":
                treated_first = t
            u = core.keyed(ref, "outcome_u", pid)
            out[pid] = {"high_risk": x, "adverse": u < risk(sc, t, x), "requested": a, "treated": t}
    return out


def oracle(final: Dict, agent: str, world: Dict) -> List[str]:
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
