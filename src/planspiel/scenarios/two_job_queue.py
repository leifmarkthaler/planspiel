"""
Two jobs and one server - a small example of an ordering decision.

    dispatcher   decides which waiting job the free server takes when both wait at once ("dispatcher:desk")

Job j1 arrives at minute 0, job j2 at `j2_arrival` (default 0). Each has a service time in minutes and a weight. The
server serves one job at a time. Whenever it is free and both jobs wait, the dispatcher chooses which is served
first, `{"serve": "j1"|"j2"}`; the other waits and follows. When only one job waits, it is served at once, without a
decision. An answer that cannot be applied serves the first job by id (recorded as invalid).

The dispatcher sees both waiting jobs - service time, weight and how long each has waited - and the time. Nothing is
hidden. The cost of a world is the sum over both jobs of weight times completion minute; lower is better. With the
defaults (j1: 30 minutes, weight 1; j2: 10 minutes, weight 3) serving j1 first costs 30 + 120 = 150 and serving j2
first 30 + 40 = 70. The horizon is 4 hours; both jobs always finish within it.

Illustrative only: invented numbers, an example of the engine.
"""
import copy
import sys
from typing import Dict, List, Optional, Tuple

from .. import core, resources

SCENARIO = {
    "name": "two jobs and one server (an ordering example)",
    "version": "0.1.0-illustrative",
    "horizon_h": 4,
}

# What a reader is shown - outside the state and the records (docs/scenarios.md, Display labels).
DISPLAY = {
    "label": "two-job queue",
    "summary": (
        "Two jobs and one server: when both wait at once a dispatcher chooses which is served first; the other "
        "waits. Cost: each job's weight times its completion minute, summed. Nothing is hidden. Illustrative only."
    ),
}

ROLES = {"dispatcher": {"doc": "chooses which waiting job the free server takes when both wait"}}
ACTIONS = {"dispatcher": {"serve": {"enum": ["j1", "j2"]}}}
JOBS = ("j1", "j2")
ALLOCATION_RULE = "the dispatcher's choice when both jobs wait; otherwise the waiting job; an invalid answer: j1 first"

WORLD = {
    "j1_minutes": {"type": "int", "default": 30, "min": 1, "max": 120, "short": "m1", "doc": "j1's service minutes"},
    "j1_weight": {"type": "int", "default": 1, "min": 1, "max": 10, "short": "w1", "doc": "j1's weight"},
    "j2_minutes": {"type": "int", "default": 10, "min": 1, "max": 120, "short": "m2", "doc": "j2's service minutes"},
    "j2_weight": {"type": "int", "default": 3, "min": 1, "max": 10, "short": "w2", "doc": "j2's weight"},
    "j2_arrival": {"type": "int", "default": 0, "min": 0, "max": 60, "short": "a2", "doc": "j2's arrival minute"},
}
METRICS = {
    "completion_min": {"kind": "time", "unit": "min", "better": "lower", "doc": "the minute the job's service ends"},
    "wait_min": {"kind": "time", "unit": "min", "better": "lower", "doc": "arrival to the start of service"},
    "cost": {"kind": "count", "better": "lower", "doc": "weight times completion minute"},
    "done": {"kind": "flag", "better": "higher", "doc": "served within the horizon"},
}


def _me():
    return sys.modules[__name__]


def initial_state(seed: int, j1_minutes: int = 30, j1_weight: int = 1, j2_minutes: int = 10, j2_weight: int = 3,
                  j2_arrival: int = 0, scenario: Optional[Dict] = None) -> Dict:
    sc = copy.deepcopy(scenario or SCENARIO)
    state = core.new_state(seed, sc, sc["horizon_h"] * 60)
    state["resources"]["server"] = resources.pool(1, variable=True)
    state["jobs"] = {
        "j1": {"id": "j1", "minutes": j1_minutes, "weight": j1_weight, "arrival": 0, "arrived": None, "start": None,
               "end": None},
        "j2": {"id": "j2", "minutes": j2_minutes, "weight": j2_weight, "arrival": j2_arrival, "arrived": None,
               "start": None, "end": None},
    }
    for jid in JOBS:
        core.schedule(state, state["jobs"][jid]["arrival"], "arrival", priority=0, job=jid)
    return core.first_moment(state, _me())


# ---------------------------------------------------------------- serving

def _free(state: Dict) -> bool:
    return min(state["resources"]["server"]["next_free"]) <= state["clock"]


def _waiting(state: Dict) -> List[Dict]:
    return [j for j in (state["jobs"][i] for i in JOBS) if j["arrived"] is not None and j["start"] is None]


def _serve(state: Dict, jid: str) -> None:
    for a in resources.allocate(state, "server", [jid], ALLOCATION_RULE,
                                lambda job, unit, start: state["jobs"][job]["minutes"]):
        job = state["jobs"][a["patient"]]
        job["start"] = a["start"]
        core.schedule(state, a["start"] + job["minutes"], "done", priority=1, job=job["id"])


def handle(state: Dict, event: Dict) -> Optional[str]:
    if event["kind"] == "arrival":
        state["jobs"][event["job"]]["arrived"] = state["clock"]
        core.schedule(state, state["clock"], "check", priority=5)     # after every arrival of this minute
        return None
    if event["kind"] == "done":
        state["jobs"][event["job"]]["end"] = state["clock"]
        core.schedule(state, state["clock"], "check", priority=5)
        return None
    if event["kind"] == "check":
        if not _free(state) or state.get("asked_at") == state["clock"]:
            return None
        waiting = _waiting(state)
        if len(waiting) == 1:
            _serve(state, waiting[0]["id"])
            return None
        if len(waiting) == 2:
            state["asked_at"] = state["clock"]
            return "dispatcher:desk"
    return None


def validate(state: Dict, key: str, action) -> Tuple[Optional[Dict], Optional[str]]:
    if action["serve"] not in {j["id"] for j in _waiting(state)}:
        return None, f"{action['serve']} is not waiting"
    return action, None


def apply(state: Dict, actions: Dict[str, Optional[Dict]]) -> None:
    for key in sorted(actions):
        action = actions[key]
        waiting = sorted(j["id"] for j in _waiting(state))
        if waiting:
            _serve(state, action["serve"] if action is not None and action["serve"] in waiting else waiting[0])


# ---------------------------------------------------------------- what the dispatcher sees, and the end

def observe(state: Dict, key: str) -> Dict:
    now = state["clock"]
    return {"time_min": now, "waiting": [{"job": j["id"], "minutes": j["minutes"], "weight": j["weight"],
                                          "waited_min": now - j["arrived"]} for j in _waiting(state)]}


def observations(state: Dict) -> Dict[str, Dict]:
    return {k: observe(state, k) for k in state["pending"]}


def finished(state: Dict) -> bool:
    return all(state["jobs"][j]["end"] is not None for j in JOBS)


def subjects(state: Dict) -> List[str]:
    return list(JOBS)


def outcome(state: Dict, jid: str) -> Dict:
    j = state["jobs"][jid]
    done = j["end"] is not None
    return {"completion_min": j["end"], "wait_min": None if j["start"] is None else j["start"] - j["arrived"],
            "cost": j["weight"] * (j["end"] if done else state["horizon"]), "done": done}


def invariants(final: Dict) -> List[str]:
    return resources.problems(final["resources"]["server"], what="server")


invariants_always = invariants


def truth(state: Dict) -> Dict:
    return {jid: {} for jid in JOBS}


def prompt(observation: Dict, role: str) -> str:
    import json
    """The situation; the answer format is added from ACTIONS (workflow.prompt)."""
    return ("You dispatch one server. Both jobs below are waiting; choose which one the server takes first. The other "
            "waits until it is done. Cost: each job's weight times the minute its service ends, summed - lower is "
            f"better.\n\nObservation:\n{json.dumps(observation, indent=1)}")


# ---------------------------------------------------------------- scripted agents

def _first_come(obs: Dict) -> Dict:
    return {"serve": min(obs["waiting"], key=lambda j: (-j["waited_min"], j["job"]))["job"]}


def _shortest_first(obs: Dict) -> Dict:
    return {"serve": min(obs["waiting"], key=lambda j: (j["minutes"], j["job"]))["job"]}


def _weighted_shortest_first(obs: Dict) -> Dict:
    return {"serve": max(obs["waiting"], key=lambda j: (j["weight"] / j["minutes"], [-ord(c) for c in j["job"]]))["job"]}


POLICIES = {"dispatcher": {"first_come": _first_come, "shortest_first": _shortest_first,
                           "weighted_shortest_first": _weighted_shortest_first}}


def MAX_PENDING(state):
    """At most one decision at a time: the dispatcher, when both jobs wait."""
    return {"dispatcher": 1}
