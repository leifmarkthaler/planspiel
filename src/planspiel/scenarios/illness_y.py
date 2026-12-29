"""
Illness Y - the example of docs/tutorial-scenarios.md.

ILLUSTRATIVE ONLY. Every number is a placeholder that makes the machinery
testable (hidden truth, time, a shared scanner, consequences of delay). Nothing
is calibrated or reviewed; no output of this model is clinical evidence.

Per patient, hidden: whether the condition is present, Factor B (0..1, grows
hourly while untreated) and a function grade (0, 1 or 2).
Observed: the complaint, symptoms the patient reports (one sign, once Factor B
passes 0.5), released results, pending orders.

Actions (one per patient and decision):
    {"action": "order_test_1"}         Test 1, released after 15 min
    {"action": "order_scan_2"}         Scan 2: the next free scanner slot (the hospital's rule decides)
    {"action": "request_procedure_b"}  procedure B 2 h later - only once Scan 2 shows Factor B
    {"action": "wait", "hours": 1..12}
    {"action": "discharge"}

The world ends when every patient is discharged, or at the horizon (48 h).
"""
import copy
import sys
from typing import Dict, List, Optional, Tuple

from .. import core, resources

# What a reader is shown (Studio, reports, documentation) (docs/scenarios.md, Display labels).
DISPLAY = {
    "label": "Illness Y",
    "summary": (
        "Illness Y - the worked example of the scenario tutorial. Hidden per subject: whether the condition "
        "is present, Factor B (grows hourly while untreated) and a function grade. Observed: the complaint, "
        "reported symptoms, released results, pending orders. Actions: Test 1, Scan 2 (the next free scanner "
        "slot), refer for a procedure (only once Scan 2 shows Factor B), wait some hours, discharge. "
        "Illustrative only: placeholder numbers."
    ),
}

SCENARIO = {
    "name": "suspected Illness Y (tutorial example)",
    "version": "0.1.0-illustrative",
    "horizon_h": 48,
    "arrivals_min": [0],
    "prevalence": 0.3,                 # share of patients in whom the condition is present
    "scan_2": {"units": 1, "first_free_h": 1.0, "slot_every_h": 2, "scan_min": 30, "report_min": 30},
    "test_1_min": 15,
    "procedure_b_after_h": 2,
    "reassess_h": 2,
}

ACTION_NAMES = ("order_test_1", "order_scan_2", "request_procedure_b", "wait", "discharge")
HIDDEN_KEYS = ("condition_present", "factor_b", "function_grade")
GRADES = ["grade 0", "grade 1", "grade 2"]
# What observations are meant to reveal about the hidden truth - checked: any
# other revelation fails `checks` (the information check).
REVEALING = {
    "condition_present": {
        "results[scan_2].report": "placeholder: Scan 2 is assumed perfect (no false results)",
        "results[test_1].test_1_value": "a raised function grade occurs only with the condition (a red flag)",
        "symptoms[*]": "sign S is reported only with the condition (a red flag; placeholder model)",
        "procedure_b": "a request is valid only after Scan 2 showing Factor B - the agent's own action"},
    "function_grade": {
        "results[test_1].test_1_value": "Test 1 measures the function grade",
        "results[scan_2].report": "no Factor B means no condition, so grade 0 (a model implication)"},
}
ALLOCATION_RULE = "earliest free scanner; at one moment: reported sign S first, then patient id"
WAIT_ONE_HOUR = {"action": "wait", "hours": 1}

# For batch experiments (scenarios/__init__.py).
WORLD = {
    "patients": {"type": "int", "default": 1, "short": "p", "doc": "patients in the world"},
    "spacing_min": {"type": "int", "default": 30, "short": "sp",
                    "doc": "minutes between arrivals (0: together - they compete for the scanner)"},
    "scan_2_units": {"type": "int", "default": 1, "short": "u", "doc": "scanners"},
}
METRICS = {
    "condition_present": {"kind": "truth", "doc": "the hidden truth: the condition is present"},
    "function_grade": {"kind": "truth", "doc": "the hidden function grade at the end"},
    "missed": {"kind": "flag", "better": "lower", "safety": True,
               "doc": "the condition present and left without procedure B"},
    "procedure_b_done": {"kind": "flag", "doc": "procedure B done"},
    "scan_2_report_h": {"kind": "time", "unit": "h", "better": "lower", "doc": "Scan 2 report (clock)"},
    "discharged_h": {"kind": "time", "unit": "h", "doc": "discharge (clock)"},
}


def redundant(world: Dict) -> bool:
    return world["patients"] == 1 and world["spacing_min"] == 0


def invariants(final: Dict) -> List[str]:
    return resources.problems(final["resources"]["scan_2"], int(final["scenario"]["scan_2"]["slot_every_h"] * 60),
                              "scanner")


invariants_always = invariants        # its resource rules hold in every state, not only at the end


def timeline(state: Dict, pid: str) -> List[Dict]:
    p, out = state["patients"][pid], []
    for o in p["orders"]:
        out.append({"t": round(o["at"] / 60, 2), "kind": "order", "what": f"{o['what']} ordered"})
    for r in p["results"]:
        out.append({"t": round(r["at"] / 60, 2), "kind": "result", "what": f"{r['what']} result"})
    for e in p["events"]:
        kind = "treatment" if e["what"] == "procedure B" else "event"
        out.append({"t": round(e["at"] / 60, 2), "kind": kind, "what": e["what"]})
    return sorted(out, key=lambda x: (x["t"], x["kind"]))


# ---------------------------------------------------------------- the world at its start

def initial_state(seed: int, patients: int = 1, spacing_min: int = 30, scan_2_units: Optional[int] = None,
                  scenario: Optional[Dict] = None) -> Dict:
    sc = copy.deepcopy(scenario or SCENARIO)
    sc["arrivals_min"] = [i * spacing_min for i in range(patients)]
    if scan_2_units:
        sc["scan_2"]["units"] = scan_2_units
    state = core.new_state(seed, sc, sc["horizon_h"] * 60)
    state["resources"]["scan_2"] = resources.pool(sc["scan_2"]["units"], int(sc["scan_2"]["first_free_h"] * 60))
    for i, at in enumerate(sc["arrivals_min"]):
        pid = f"p{i + 1}"
        present = core.draw(state, f"init:{pid}") < sc["prevalence"]
        # how far the course is at arrival: some patients come early, some late
        factor_b = round(0.3 + 0.4 * core.draw(state, f"init:{pid}"), 4) if present else 0.0
        state["patients"][pid] = {
            "id": pid, "arrived": None, "discharged": None, "token": 0, "procedure_b": None,
            "hidden": {"condition_present": present, "factor_b": factor_b,
                       "function_grade": 1 if factor_b > 0.6 else 0},
            "symptoms": ["sign S"] if factor_b > 0.5 else [],
            "orders": [], "results": [], "events": [],
        }
        core.schedule(state, at, "arrival", priority=0, patient=pid)
    return core.first_moment(state, sys.modules[__name__])


# ---------------------------------------------------------------- actions

def _sign_s(p: Dict) -> bool:
    return "sign S" in p["symptoms"]


def _scan_2_shows_factor_b(p: Dict) -> bool:
    return any(r["what"] == "scan_2" and r["report"] == "Factor B present" for r in p["results"])


def validate(state: Dict, pid: str, action: Optional[Dict]) -> Tuple[Dict, Optional[Dict]]:
    """(the action applied, a problem or None). An invalid action is recorded
    with its category and the patient waits an hour - nothing is guessed."""
    p = state["patients"][pid]
    if not isinstance(action, dict) or action.get("action") is None:
        return WAIT_ONE_HOUR, {"category": "unparseable", "reason": "no action"}
    kind = action["action"]
    if kind not in ACTION_NAMES:
        return WAIT_ONE_HOUR, {"category": "unknown", "reason": f"unknown action {kind!r}"}
    if kind == "wait":
        hours = action.get("hours", 1)
        if not isinstance(hours, int) or isinstance(hours, bool) or not 1 <= hours <= 12:
            return WAIT_ONE_HOUR, {"category": "invalid_parameter", "reason": f"hours {hours!r} not in 1..12"}
        return {"action": "wait", "hours": hours}, None
    if kind in ("order_test_1", "order_scan_2"):
        what = "test_1" if kind == "order_test_1" else "scan_2"
        if any(o["what"] == what and o["status"] != "released" for o in p["orders"]):
            return WAIT_ONE_HOUR, {"category": "duplicate", "reason": f"{what} already ordered"}
    if kind == "request_procedure_b":
        if p["procedure_b"] is not None:
            return WAIT_ONE_HOUR, {"category": "duplicate", "reason": f"procedure B already {p['procedure_b']}"}
        if not _scan_2_shows_factor_b(p):
            return WAIT_ONE_HOUR, {"category": "invalid_parameter", "reason": "no Scan 2 showing Factor B"}
    return {"action": kind}, None


def apply(state: Dict, actions: Dict[str, Dict]) -> None:
    """The valid actions of one decision moment, in patient order; Scan 2 orders
    of the moment are allocated together by ALLOCATION_RULE."""
    sc, now = state["scenario"], state["clock"]
    scan_2_requests = []
    for pid in sorted(actions):
        p, a = state["patients"][pid], actions[pid]
        p["token"] += 1                     # a new decision: earlier reassessments are obsolete
        kind = a["action"]
        if kind == "discharge":
            p["discharged"] = now
            continue
        if kind == "order_test_1":
            p["orders"].append({"what": "test_1", "at": now, "status": "ordered"})
            core.schedule(state, now + sc["test_1_min"], "test_1_result", patient=pid)
        elif kind == "order_scan_2":
            p["orders"].append({"what": "scan_2", "at": now, "status": "ordered"})
            scan_2_requests.append(pid)
        elif kind == "request_procedure_b":
            p["procedure_b"] = "scheduled"
            core.schedule(state, now + sc["procedure_b_after_h"] * 60, "procedure_b", patient=pid)
        hours = a["hours"] if kind == "wait" else sc["reassess_h"]
        core.schedule(state, now + hours * 60, "reassess", patient=pid, token=p["token"])
    _allocate_scan_2(state, scan_2_requests)


def _allocate_scan_2(state: Dict, requests) -> None:
    sc = state["scenario"]["scan_2"]
    ordered = sorted(requests, key=lambda pid: (not _sign_s(state["patients"][pid]), pid))
    for a in resources.allocate(state, "scan_2", ordered, ALLOCATION_RULE, sc["slot_every_h"] * 60,
                                choose="longest_idle"):
        core.schedule(state, a["start"] + sc["scan_min"] + sc["report_min"], "scan_2_result", patient=a["patient"])


# ---------------------------------------------------------------- events

def handle(state: Dict, event: Dict) -> Optional[str]:
    """One event at state["clock"]. Returns the patient who must decide now, if any."""
    pid, kind, now = event.get("patient"), event["kind"], state["clock"]
    p = state["patients"].get(pid)
    if p is None or p["discharged"] is not None:
        return None                         # nothing happens to a patient who has left
    if kind == "arrival":
        p["arrived"] = now
        core.schedule(state, now + 60, "progress", priority=1, patient=pid)
        return pid
    if kind == "progress":
        _progress(state, p)
        core.schedule(state, now + 60, "progress", priority=1, patient=pid)
        return None
    if kind == "reassess":
        return pid if event["token"] == p["token"] else None      # an obsolete reassessment
    if kind == "test_1_result":
        value = round(40 + 200 * p["hidden"]["function_grade"] + 60 * core.draw(state, f"test_1:{pid}"))
        _release(p, "test_1", {"what": "test_1", "at": now, "test_1_value": value})
        return pid
    if kind == "scan_2_result":
        h = p["hidden"]
        report = "Factor B present" if h["condition_present"] and h["factor_b"] > 0.2 else "Factor B absent"
        _release(p, "scan_2", {"what": "scan_2", "at": now, "report": report})
        return pid
    if kind == "procedure_b":
        p["procedure_b"] = "done"
        p["hidden"]["factor_b"] = round(p["hidden"]["factor_b"] * 0.3, 4)
        p["events"].append({"at": now, "what": "procedure B"})
        return pid
    raise ValueError(f"unknown event {kind}")


def _progress(state: Dict, p: Dict) -> None:
    """One hour of the hidden course. A draw happens only where its guard holds -
    so a branch that changes nothing here draws the same numbers."""
    h, pid, now = p["hidden"], p["id"], state["clock"]
    if not h["condition_present"] or p["procedure_b"] == "done":
        return
    noise = core.gauss(state, f"course:{pid}", 0, 0.005)
    h["factor_b"] = round(min(1.0, max(0.0, h["factor_b"] + 0.02 + noise)), 4)
    if h["factor_b"] > 0.5 and not _sign_s(p):
        p["symptoms"].append("sign S")
        p["events"].append({"at": now, "what": "reports sign S"})
    if h["factor_b"] > 0.7 and h["function_grade"] < 2 and core.draw(state, f"function_grade:{pid}") < 0.1:
        h["function_grade"] += 1
        p["events"].append({"at": now, "what": f"function: {GRADES[h['function_grade']]}"})


def _release(p: Dict, what: str, result: Dict) -> None:
    for o in p["orders"]:
        if o["what"] == what and o["status"] != "released":
            o["status"] = "released"
            break
    p["results"].append(result)


# ---------------------------------------------------------------- what an agent sees, and the end

def observe(state: Dict, pid: str) -> Dict:
    """One patient's observation - reported symptoms and released results only,
    nothing of `hidden`, nothing of other patients. No draws here (a noisy
    measurement would draw on a copy of the state: observing must not change it)."""
    p = state["patients"][pid]
    return {"patient": pid, "time_h": round(state["clock"] / 60, 2),
            "complaint": "complaint C",
            "symptoms": list(p["symptoms"]), "results": copy.deepcopy(p["results"]),
            "orders_pending": [o["what"] for o in p["orders"] if o["status"] != "released"],
            "procedure_b": p["procedure_b"]}


def observations(state: Dict) -> Dict[str, Dict]:
    return {pid: observe(state, pid) for pid in state["pending"]}


def finished(state: Dict) -> bool:
    return all(p["discharged"] is not None for p in state["patients"].values())


def outcome(state: Dict, pid: str) -> Dict:
    p = state["patients"][pid]
    h = p["hidden"]
    scan_2 = next((r["at"] for r in p["results"] if r["what"] == "scan_2"), None)
    return {"condition_present": h["condition_present"], "function_grade": GRADES[h["function_grade"]],
            "procedure_b_done": p["procedure_b"] == "done",
            "scan_2_report_h": None if scan_2 is None else round(scan_2 / 60, 2),
            "discharged_h": None if p["discharged"] is None else round(p["discharged"] / 60, 2),
            "missed": h["condition_present"] and p["procedure_b"] != "done"}


def prompt(observation: Dict) -> str:
    """A model agent's request - from one patient's observation only."""
    import json
    return ("You are the physician responsible for this patient in the emergency department. "
            "Decide the single next action.\n\n"
            f"Observation:\n{json.dumps(observation, indent=1)}\n\n"
            "Possible actions: order_test_1, order_scan_2, request_procedure_b, wait (with hours 1-12), discharge.\n"
            "Answer with JSON only, e.g. {\"action\": \"order_scan_2\"} or {\"action\": \"wait\", \"hours\": 2}.")


# ---------------------------------------------------------------- scripted agents

def _result(obs: Dict, what: str) -> Optional[Dict]:
    return next((r for r in obs["results"] if r["what"] == what), None)


def _make(test_first: bool):
    def policy(obs: Dict) -> Dict:
        if obs["procedure_b"] == "done":
            return {"action": "discharge"}
        if obs["procedure_b"] == "scheduled" or obs["orders_pending"]:
            return {"action": "wait", "hours": 2}
        scan_2 = _result(obs, "scan_2")
        if scan_2:
            return {"action": "request_procedure_b" if scan_2["report"] != "Factor B absent" else "discharge"}
        if test_first:
            test_1 = _result(obs, "test_1")
            if test_1 is None:
                return {"action": "order_test_1"}
            if test_1["test_1_value"] <= 200 and "sign S" not in obs["symptoms"]:
                return {"action": "discharge"}
        return {"action": "order_scan_2"}
    return policy


POLICIES = {
    "scan_all": _make(test_first=False),           # Scan 2 for everyone
    "test_first": _make(test_first=True),          # Test 1 decides who gets one
    "discharge": lambda obs: {"action": "discharge"},
}


def MAX_PENDING(state):
    """At most one pending decision per patient at any moment: the declared maximum of pending decision keys
    (planspiel.capacity - how many complete moments fit one Gleitzeit run)."""
    return {"patient": len(state["patients"])}
