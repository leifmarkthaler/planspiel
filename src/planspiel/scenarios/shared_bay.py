"""
Two dispatchers and one shared bay - an example of decisions that interact through a common objective.

    north, south   dispatchers: each owns a queue of jobs ("north:north/n1" - north about its job n1). Whenever the
                   bay is free and jobs wait, each dispatcher with a waiting job decides, at the same moment, about
                   its oldest one: dispatch it to the bay now, or hold it back for this moment.

The bay serves one job at a time. Among the jobs dispatched at a moment the bay takes the one that has waited
longest; a tie is broken by a draw keyed on the job itself - never on a role. The others wait for the next moment.
An answer that cannot be read counts as a hold (recorded). Each dispatcher sees its own oldest job, the other
dispatcher's oldest job (a shared board: urgency and wait), whether the bay is free, the time and the common
objective - never the other's answer at this moment.

The common objective, the same for both: urgency-weighted minutes in the system within the eight-hour window - the
sum over every job of its weight (urgent 4, routine 1) times its minutes from arrival to the end of its service or to
the horizon H (minute 480), whichever comes first, queue and service alike. Lower is better. A job still waiting or in
service at the end counts through H and stays unserved - no completion time is ever assumed for it; a job arriving
at or after H counts zero. Completion (`served`) and the actual wait (`wait_min`) are reported apart from the
objective's term (`weighted_min`). Holding can help it (an older routine job held back, so that a younger urgent job
is served first) and can hurt it (holding while nobody else needs the bay leaves it idle).

The objective is the total over a world's jobs. An experiment's summary averages the per-job terms over all jobs -
the total divided by the number of jobs: it ranks two policies on the same worlds as the totals do, but compares
worlds of different sizes per job, not per world (a world with twice the jobs and the same mean has twice the total).

Timing: north's jobs arrive at minutes 0, 30, 60, ... (routine first, then alternating); south's `south_delay_min`
later (urgent first, then alternating). The bay is free from `bay_free_min`; a routine job takes 20 minutes, an
urgent one 10. Dispatchers are asked whenever the bay is free and jobs wait: when a job arrives, when the bay frees,
and 10 minutes after a moment at which a job was left waiting - so an arrival can prompt a fresh decision before the
ten-minute check. Nobody is asked at H itself.

Illustrative only: invented parameters - an example of the engine, not of any real dispatch service.
"""
import copy
import sys
from typing import Dict, List, Optional, Tuple

from .. import core, resources

SCENARIO = {
    "name": "two dispatchers and one shared bay (example of interacting decisions with a common objective)",
    "version": "0.1.0-illustrative",
    "horizon_h": 8,
    "service_min": {"routine": 20, "urgent": 10},
    "weight": {"routine": 1, "urgent": 4},
    "again_min": 10,                              # a dispatcher who held is asked again after this, at the latest
    "arrival_gap_min": 30,                        # between one dispatcher's own jobs
}

ROLES = {
    "north": {"doc": "a dispatcher - dispatches or holds its oldest waiting job"},
    "south": {"doc": "a dispatcher - dispatches or holds its oldest waiting job"},
}
URGENCY = ("routine", "urgent")
FIRST = {"north": "routine", "south": "urgent"}
ALLOCATION_RULE = "longest wait first; a tie by a draw keyed on the job (never on a role)"
OBJECTIVE = ("common objective, the same for both dispatchers: the sum over every job of its weight (4 for an urgent job, "
             "1 for a routine one) times its minutes in the system - from its arrival until the end of service, or until "
             "minute 480 (the end of the eight-hour window) if it is not finished by then, waiting or in service. "
             "Lower is better.")

WORLD = {
    "jobs": {"type": "int", "default": 1, "short": "j", "min": 1, "max": 6, "doc": "jobs per dispatcher"},
    "south_delay_min": {"type": "int", "default": 10, "short": "sd", "min": 0,
                        "doc": "minutes between north's and south's first arrivals"},
    "bay_free_min": {"type": "int", "default": 20, "short": "bf", "min": 0, "doc": "the bay is free from this minute"},
}
METRICS = {
    "urgency": {"kind": "category", "doc": "routine or urgent"},
    "served": {"kind": "flag", "better": "higher", "doc": "service completed by the horizon (minute 480)"},
    "wait_min": {"kind": "time", "unit": "min", "better": "lower", "doc": "arrival to the start of service"},
    "weighted_min": {"kind": "time", "unit": "min", "better": "lower",
                     "doc": "the common objective's term: weight (urgent 4, routine 1) times the minutes from arrival "
                            "to the end of service or to the horizon (minute 480), whichever is first; 0 for a job "
                            "arriving at or after minute 480"},
}
ACTIONS = {role: {"choice": {"enum": ["dispatch", "hold"]}} for role in ROLES}


def _me():
    return sys.modules[__name__]


# ---------------------------------------------------------------- the world at its start

def initial_state(seed: int, jobs: int = 1, south_delay_min: int = 10, bay_free_min: int = 20,
                  scenario: Optional[Dict] = None) -> Dict:
    sc = copy.deepcopy(scenario or SCENARIO)
    state = core.new_state(seed, sc, sc["horizon_h"] * 60)
    state["resources"]["bay"] = resources.pool(1, free_from=bay_free_min)
    state["jobs"] = {}
    for role, prefix, start in (("north", "n", 0), ("south", "s", south_delay_min)):
        for i in range(jobs):
            urgency = FIRST[role] if i % 2 == 0 else [u for u in URGENCY if u != FIRST[role]][0]
            jid = f"{prefix}{i + 1}"
            state["jobs"][jid] = {"id": jid, "role": role, "urgency": urgency, "arrived": None, "start": None,
                                  "end": None}
            core.schedule(state, start + i * sc["arrival_gap_min"], "arrival", priority=0, job=jid)
    core.schedule(state, bay_free_min, "ask", priority=3)
    return core.first_moment(state, _me())


# ---------------------------------------------------------------- who waits, and when to ask

def _waiting(state: Dict, role: str) -> List[Dict]:
    return sorted((j for j in state["jobs"].values() if j["role"] == role and j["arrived"] is not None
                   and j["start"] is None), key=lambda j: (j["arrived"], j["id"]))


def _bay_free(state: Dict) -> bool:
    return min(state["resources"]["bay"]["next_free"]) <= state["clock"]


def handle(state: Dict, event: Dict) -> Optional[str]:
    now = state["clock"]
    if event["kind"] == "arrival":
        state["jobs"][event["job"]]["arrived"] = now
        core.schedule(state, now, "ask", priority=3)          # a new job: ask at this minute if the bay is free
        return None
    if event["kind"] == "ask":
        if not _bay_free(state) or state.get("asked_at") == now:
            return None
        state["asked_at"] = now                               # once per minute: one moment, both dispatchers
        heads = [_waiting(state, role)[0] for role in ROLES if _waiting(state, role)]
        if not heads:
            return None
        for j in heads[1:]:
            core.schedule(state, now, "ask_one", priority=4, job=j["id"])
        return _key(heads[0])
    if event["kind"] == "ask_one":
        return _key(state["jobs"][event["job"]])
    if event["kind"] == "done":
        state["jobs"][event["job"]]["end"] = now
        core.schedule(state, now, "ask", priority=3)
        return None
    return None


def _key(job: Dict) -> str:
    return f"{job['role']}:{job['role']}/{job['id']}"


# ---------------------------------------------------------------- actions

def validate(state: Dict, key: str, action) -> Tuple[Optional[Dict], Optional[str]]:
    """The form is checked already (ACTIONS); this world has no further rules."""
    return action, None


def apply(state: Dict, actions: Dict[str, Optional[Dict]]) -> None:
    sc, now = state["scenario"], state["clock"]
    dispatched = []
    for key in sorted(actions):                               # the order answers arrived in changes nothing
        action = actions[key]
        if action is not None and action.get("choice") == "dispatch":     # no answer, or hold: the job waits
            dispatched.append(state["jobs"][core.who(key, _me())["subject"]])
    if dispatched:
        first = min(dispatched, key=lambda j: (j["arrived"], core.keyed(state, "tie", j["id"], at=now)))
        for a in resources.allocate(state, "bay", [first["id"]], ALLOCATION_RULE,
                                    lambda jid, unit, start: sc["service_min"][state["jobs"][jid]["urgency"]]):
            job = state["jobs"][a["patient"]]
            job["start"] = a["start"]
            core.schedule(state, a["start"] + sc["service_min"][job["urgency"]], "done", priority=1, job=job["id"])
    if any(j["start"] is None for j in state["jobs"].values() if j["arrived"] is not None):
        core.schedule(state, now + sc["again_min"], "ask", priority=3)


# ---------------------------------------------------------------- what each dispatcher sees

def _board(job: Optional[Dict], now: int) -> Optional[Dict]:
    return None if job is None else {"job": job["id"], "urgency": job["urgency"], "waited_min": now - job["arrived"]}


def observe(state: Dict, key: str) -> Dict:
    w, now = core.who(key, _me()), state["clock"]
    other = [r for r in ROLES if r != w["role"]][0]
    theirs = _waiting(state, other)
    return {"time_min": now, "my_job": _board(state["jobs"][w["subject"]], now),
            "other_job": _board(theirs[0] if theirs else None, now), "bay_free": _bay_free(state),
            "objective": OBJECTIVE}


def observations(state: Dict) -> Dict[str, Dict]:
    return {k: observe(state, k) for k in state["pending"]}


def finished(state: Dict) -> bool:
    return all(j["end"] is not None for j in state["jobs"].values())


def subjects(state: Dict) -> List[str]:
    return sorted(state["jobs"])


def outcome(state: Dict, jid: str) -> Dict:
    """A job's term counts its minutes in the system up to the horizon H: to its completion, or through H when it is
    unfinished (waiting or in service); a job that never arrived before H counts zero."""
    j, sc, horizon = state["jobs"][jid], state["scenario"], state["horizon"]
    served = j["end"] is not None
    if j["arrived"] is None or j["arrived"] >= horizon:
        minutes = 0
    else:
        minutes = min(j["end"] if served else horizon, horizon) - j["arrived"]
    return {"urgency": j["urgency"], "served": served,
            "wait_min": None if j["start"] is None or j["arrived"] is None else j["start"] - j["arrived"],
            "weighted_min": sc["weight"][j["urgency"]] * minutes}


def invariants(final: Dict) -> List[str]:
    return resources.problems(final["resources"]["bay"], what="bay")


invariants_always = invariants


def truth(state: Dict) -> Dict:
    return {jid: {"urgency": j["urgency"]} for jid, j in state["jobs"].items()}


def prompt(observation: Dict, role: str) -> str:
    import json
    """The situation; the answer format is added from ACTIONS (workflow.prompt)."""
    return (f"You are the {role} dispatcher. One bay is shared with another dispatcher; it serves one job at a time. "
            "Dispatch your oldest job to the bay now, or hold it for this moment. If both dispatch, the job that "
            "has waited longest is served. A held job waits; it is not served unless it is dispatched later.\n"
            f"{OBJECTIVE}\n\n"
            f"Observation:\n{json.dumps(observation, indent=1)}")


# ---------------------------------------------------------------- scripted agents, per role

def _yield_to_urgent(obs: Dict) -> Dict:
    mine, theirs = obs["my_job"], obs["other_job"]
    if mine["urgency"] == "routine" and theirs is not None and theirs["urgency"] == "urgent":
        return {"choice": "hold"}
    return {"choice": "dispatch"}


POLICIES = {role: {"always": lambda obs: {"choice": "dispatch"}, "yield_to_urgent": _yield_to_urgent}
            for role in ROLES}


def MAX_PENDING(state):
    """One pending decision per dispatcher at a moment: about its oldest waiting job."""
    return {"north": 1, "south": 1}
