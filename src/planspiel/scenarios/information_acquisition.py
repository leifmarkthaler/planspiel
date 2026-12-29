"""
Information at a cost - a small example of acquiring information before acting.

    decider   decides about each subject ("decider:desk/s1"): buy Test 1, treat, or release

Each subject may carry Factor A, drawn at the start with probability `prevalence` and hidden from the decider. At
minute 0 the decider sees the prevalence, the costs and that Test 1 has not been done, and chooses:

    {"choice": "test"}      Test 1: costs 1; its result arrives 30 minutes later and reveals Factor A exactly; the
                            decider is asked again with the result
    {"choice": "treat"}     costs 3; the subject's case ends
    {"choice": "release"}   costs nothing now, but 10 if Factor A is present; the case ends

A second Test 1 for the same subject is refused (recorded as invalid, not charged); an answer that cannot be applied
asks again 10 minutes later. The cost of a subject is the sum of what was bought plus 10 if Factor A was present and
the subject was not treated - also when nothing was decided by the horizon (2 hours). Lower is better.

With prevalence 0.3: treating everyone costs 3 per subject, releasing everyone 10 x 0.3 = 3 on average, testing first
and then acting on the result 1 + 3 x 0.3 = 1.9 on average - an illustration of the value of information.

Illustrative only: invented numbers, an example of the engine.
"""
import copy
import sys
from typing import Dict, List, Optional, Tuple

from .. import core

SCENARIO = {
    "name": "information at a cost (an acquisition example)",
    "version": "0.1.0-illustrative",
    "horizon_h": 2,
    "costs": {"test_1": 1, "treat": 3, "missed": 10},
    "test_minutes": 30,
    "again_min": 10,
}

# What a reader is shown - outside the state and the records (docs/scenarios.md, Display labels).
DISPLAY = {
    "label": "information acquisition",
    "summary": (
        "A subject may carry Factor A, hidden. The decider can buy Test 1 (a cost and a delay; it reveals Factor A), "
        "treat (a cost) or release (a larger cost if Factor A is present). Illustrative only."
    ),
}

ROLES = {"decider": {"doc": "tests, treats or releases each subject"}}
ACTIONS = {"decider": {"choice": {"enum": ["test", "treat", "release"]}}}
REVEALING = {"factor_a": {"test_1": "Test 1 reveals Factor A, by design"}}

WORLD = {
    "subjects": {"type": "int", "default": 1, "min": 1, "max": 50, "short": "n", "doc": "subjects"},
    "prevalence": {"type": "float", "default": 0.3, "min": 0.0, "max": 1.0, "short": "p",
                   "doc": "the probability that a subject carries Factor A"},
}
METRICS = {
    "factor_a": {"kind": "truth", "doc": "Factor A present (hidden from the decider)"},
    "tested": {"kind": "flag", "doc": "Test 1 bought"},
    "treated": {"kind": "flag", "doc": "treated"},
    "decided_min": {"kind": "time", "unit": "min", "better": "lower", "doc": "the minute the case ended"},
    "cost": {"kind": "count", "better": "lower",
             "doc": "Test 1 (1) + treatment (3) + 10 if Factor A was present and not treated"},
}


def _me():
    return sys.modules[__name__]


def initial_state(seed: int, subjects: int = 1, prevalence: float = 0.3, scenario: Optional[Dict] = None) -> Dict:
    sc = copy.deepcopy(scenario or SCENARIO)
    state = core.new_state(seed, sc, sc["horizon_h"] * 60)
    state["prevalence"] = prevalence
    state["subjects"] = {}
    for i in range(subjects):
        sid = f"s{i + 1}"
        present = core.keyed(state, "factor_a", sid, at=0) < prevalence
        state["subjects"][sid] = {"id": sid, "test_1": "not done", "tested": False, "treated": False,
                                  "released": False, "decided_min": None, "hidden": {"factor_a": present}}
        core.schedule(state, 0, "ask", priority=0, subject=sid)
    return core.first_moment(state, _me())


def _key(sid: str) -> str:
    return f"decider:desk/{sid}"


def handle(state: Dict, event: Dict) -> Optional[str]:
    s = state["subjects"][event["subject"]]
    if s["decided_min"] is not None:
        return None
    if event["kind"] == "result":
        s["test_1"] = "positive" if s["hidden"]["factor_a"] else "negative"
    return _key(s["id"])


def validate(state: Dict, key: str, action) -> Tuple[Optional[Dict], Optional[str]]:
    s = state["subjects"][core.who(key, _me())["subject"]]
    if action["choice"] == "test" and s["tested"]:
        return None, "Test 1 was already bought for this subject"
    return action, None


def apply(state: Dict, actions: Dict[str, Optional[Dict]]) -> None:
    sc, now = state["scenario"], state["clock"]
    for key in sorted(actions):
        s, action = state["subjects"][core.who(key, _me())["subject"]], actions[key]
        if action is None:                                   # not applied: asked again a little later
            core.schedule(state, now + sc["again_min"], "ask", priority=0, subject=s["id"])
        elif action["choice"] == "test":
            s["tested"], s["test_1"] = True, "pending"
            core.schedule(state, now + sc["test_minutes"], "result", priority=0, subject=s["id"])
        else:
            s["treated" if action["choice"] == "treat" else "released"] = True
            s["decided_min"] = now


def observe(state: Dict, key: str) -> Dict:
    s = state["subjects"][core.who(key, _me())["subject"]]
    return {"subject": s["id"], "time_min": state["clock"], "prevalence": state["prevalence"], "test_1": s["test_1"],
            "costs": dict(state["scenario"]["costs"])}


def observations(state: Dict) -> Dict[str, Dict]:
    return {k: observe(state, k) for k in state["pending"]}


def finished(state: Dict) -> bool:
    return all(s["decided_min"] is not None for s in state["subjects"].values())


def subjects(state: Dict) -> List[str]:
    return sorted(state["subjects"])


def outcome(state: Dict, sid: str) -> Dict:
    s, costs = state["subjects"][sid], state["scenario"]["costs"]
    present = s["hidden"]["factor_a"]
    cost = costs["test_1"] * s["tested"] + costs["treat"] * s["treated"] + costs["missed"] * (present and not s["treated"])
    return {"factor_a": present, "tested": s["tested"], "treated": s["treated"], "decided_min": s["decided_min"],
            "cost": cost}


def truth(state: Dict) -> Dict:
    return {sid: dict(s["hidden"]) for sid, s in state["subjects"].items()}


def prompt(observation: Dict, role: str) -> str:
    import json
    """The situation; the answer format is added from ACTIONS (workflow.prompt)."""
    return ("You decide about one subject, who may carry Factor A (you cannot see it). You may buy Test 1, which reveals "
            "Factor A after 30 minutes, treat, or release. Costs: Test 1 1, treatment 3, and 10 if Factor A is present "
            f"and the subject is not treated - lower is better.\n\nObservation:\n{json.dumps(observation, indent=1)}")


# ---------------------------------------------------------------- scripted agents

def _test_then_act(obs: Dict) -> Dict:
    if obs["test_1"] == "not done":
        return {"choice": "test"}
    return {"choice": "treat" if obs["test_1"] == "positive" else "release"}


POLICIES = {"decider": {"treat_all": lambda obs: {"choice": "treat"}, "release_all": lambda obs: {"choice": "release"},
                        "test_then_act": _test_then_act}}


def MAX_PENDING(state):
    """One pending decision per subject at most."""
    return {"decider": len(state["subjects"])}
