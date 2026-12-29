"""
Synthetic Illness X - one or more patients, one shared scanner (Scan 2).

ILLUSTRATIVE ONLY. Every number here is a placeholder chosen to make the
simulation behave plausibly enough to test the machinery (time, a shared
resource, hidden state, consequences of decisions). Nothing is calibrated or
reviewed; no output of this model is clinical evidence.

Per patient, hidden (the agents never see it): Factor A (activity), Factor B
(size), Grade 1, Grade 2, treatment A running, procedure B done.
Observed: vital signs and examination at each of its decisions; the results of
Test 1 and Scan 2 only once ordered, performed and released.

Actions (one per patient and decision):
    {"action": "order_test_1"}                 Test 1: three markers (released after 45 min)
    {"action": "order_scan_2"}                 Scan 2 - in the next free slot (the hospital decides)
    {"action": "start_treatment_a"}            treatment A
    {"action": "request_procedure_b"}          procedure B 3 h later if Scan 2 showed Factor B
    {"action": "wait", "hours": 1..12}
    {"action": "discharge"}

Scan 2: one scanner, a slot every 3 h from 2.5 h on. Orders of one moment
are served by a prespecified rule - higher urgency first (Grade 1 on
examination, observable), then patient id - and each allocation is
recorded with its reason. The world ends when every patient is discharged,
or at the horizon (72 h).
"""

import copy
import sys
from typing import Dict, List, Optional, Tuple

from .. import core, resources

# What a reader is shown (Studio, reports, documentation) (docs/scenarios.md, Display labels).
DISPLAY = {
    "label": "Illness X",
    "summary": (
        "Illness X - one or more subjects and one shared scanner (Scan 2). Hidden per subject: Factor A "
        "(activity) and Factor B (size), with grades that can worsen over time. Observed: examinations at "
        "each decision; the results of Test 1 and Scan 2 only once ordered, performed and released. Actions: "
        "order Test 1, order Scan 2, start a treatment, refer for a procedure, wait some hours, discharge. "
        "Scan 2 has one slot every few hours, served by a prespecified rule. Illustrative only: every number "
        "is a placeholder; no output is evidence about any real condition."
    ),
}

SCENARIO = {
    "name": "Illness X with Factor B",
    "version": "0.2.0-illustrative",
    "horizon_h": 72,
    "arrivals_min": [0],                          # one patient; [0, 30]: a second one after 30 min
    "scan_2": {"units": 1, "first_free_h": 2.5, "slot_every_h": 3, "scan_min": 30, "report_min": 30},
    "test_1_min": 45,
    "procedure_b_after_h": 3,
    "reassess_h": 4,
}

ACTION_NAMES = ("order_test_1", "order_scan_2", "start_treatment_a", "request_procedure_b", "wait", "discharge")
HIDDEN_KEYS = ("factor_a", "factor_b", "grade_1", "grade_2", "on_treatment_a", "procedure_b_done")
LEVELS = ["level 0", "level 1", "level 2", "level 3", "level 4"]      # what the examination shows of Grade 1
# What observations are meant to reveal about the hidden truth - checked: any
# other revelation fails `checks` (the information check).
REVEALING = {
    "grade_1": {"*": "the examination shows Grade 1 at every decision - observable"},
    "on_treatment_a": {"*": "the agent started it - known to it"},
    "procedure_b_done": {"*": "the agent asked for procedure B - known to it"},
}
ALLOCATION_RULE = "urgency (Grade 1 on examination), then patient id"

# For batch experiments (scenarios/__init__.py): the world axes an experiment
# varies, and what each field of outcome() means.
WORLD = {
    "patients": {"type": "int", "default": 1, "short": "p", "doc": "patients in the world"},
    "spacing_min": {"type": "int", "default": 30, "short": "sp",
                    "doc": "minutes between arrivals (0: together - they compete for the scanner)"},
    "scan_2_units": {"type": "int", "default": 1, "short": "u", "doc": "scanners"},
}
METRICS = {
    "patient": {"kind": "label"},
    "end": {"kind": "label", "doc": "why the world ended"},
    "clock_h": {"kind": "label", "unit": "h", "doc": "the clock when the world ended"},
    "grade_1": {"kind": "grade", "better": "lower", "safety": True,
                "doc": "Grade 1 at the end, 0 (none) - 4"},
    "grade_2": {"kind": "grade", "better": "lower", "safety": True, "doc": "Grade 2 at the end, 0 - 3"},
    "procedure_b_done": {"kind": "flag", "doc": "procedure B was done"},
    "time_to_scan_2_report_h": {"kind": "time", "unit": "h", "better": "lower", "doc": "arrival to Scan 2 report"},
    "time_to_treatment_a_h": {"kind": "time", "unit": "h", "better": "lower", "doc": "arrival to treatment A"},
    "time_to_procedure_b_h": {"kind": "time", "unit": "h", "better": "lower", "doc": "arrival to procedure B"},
    "decisions": {"kind": "count", "doc": "decision moments in the world"},
}


def redundant(world: Dict) -> bool:
    """One patient: the spacing does not matter - 0 repeats the other."""
    return world["patients"] == 1 and world["spacing_min"] == 0


def invariants(final: Dict) -> List[str]:
    """The scanner rules: a unit's slots a full slot apart, never more scans
    at a time than scanners."""
    return resources.problems(final["resources"]["scan_2"], int(final["scenario"]["scan_2"]["slot_every_h"] * 60),
                              "scanner")


invariants_always = invariants        # its resource rules hold in every state, not only at the end


def timeline(state: Dict, pid: str) -> List[Dict]:
    """What happened to one patient, in hours - for the comparison page and images."""
    p, out = state["patients"][pid], []
    for o in p["orders"]:
        out.append({"t": round(o["at"] / 60, 2), "kind": "order", "what": f"{o['what']} ordered"})
    for r in p["results"]:
        label = "Test 1 released" if r["what"] == "test_1" else "Scan 2 report released"
        detail = f"marker 1 {r['marker_1']}" if r["what"] == "test_1" else r["report"]
        out.append({"t": round(r["released_at"] / 60, 2), "kind": "result", "what": label, "detail": detail})
    for t in p["treatments"]:
        out.append({"t": round(t["at"] / 60, 2), "kind": "treatment", "what": t["what"]})
    for e in p["events"]:
        if e["what"] == "procedure B":
            continue                                     # shown as a treatment
        kind = "deterioration" if "deterioration" in e["what"] or "Grade 2" in e["what"] else "event"
        out.append({"t": round(e["at"] / 60, 2), "kind": kind, "what": e["what"]})
    return sorted(out, key=lambda x: (x["t"], x["kind"]))


def initial_state(seed: int, scenario: Optional[Dict] = None, patients: Optional[int] = None,
                  spacing_min: int = 30, scan_2_units: Optional[int] = None) -> Dict:
    """`patients` arriving `spacing_min` apart (0: together - they decide, and
    may order, at the same moment); `scan_2_units` scanners (default: the scenario's)."""
    sc = copy.deepcopy(scenario or SCENARIO)
    if patients:
        sc["arrivals_min"] = [i * spacing_min for i in range(patients)]
    if scan_2_units:
        sc["scan_2"]["units"] = scan_2_units
    state = {
        "schema_version": core.SCHEMA_VERSION,
        "scenario": sc,
        "seed": seed,
        "clock": 0,                       # virtual minutes
        "horizon": sc["horizon_h"] * 60,
        "seq": 0,
        "queue": [],
        "rng": {},
        "decisions": 0,
        "pending": [],                    # patients who decide now
        "done": False,
        "end": None,
        "patients": {},
        "resources": {"scan_2": resources.pool(sc["scan_2"]["units"], int(sc["scan_2"]["first_free_h"] * 60))},
    }
    for i, at in enumerate(sc["arrivals_min"]):
        pid = f"p{i + 1}"
        state["patients"][pid] = {
            "id": pid, "arrived": None, "discharged": None, "reassess_token": None, "procedure_b": None,
            "hidden": {
                "factor_a": round(0.35 + 0.1 * core.draw(state, f"init:{pid}"), 4),
                "factor_b": round(6 + 3 * core.draw(state, f"init:{pid}"), 2),
                "grade_1": 0, "grade_2": 0, "on_treatment_a": False, "procedure_b_done": False},
            "orders": [], "results": [], "treatments": [], "events": [],
        }
        core.schedule(state, at, "arrival", priority=0, patient=pid)
    # the first arrivals are processed now: the world starts with everyone who
    # decides at its first moment (patients arriving together decide together) - the kernel's
    # first_moment, so the horizon contract holds here too (0.5.4: this was a copy of its loop)
    return core.first_moment(state, sys.modules[__name__])


def prompt(observation: Dict) -> str:
    """A model agent's request - from one patient's observation only."""
    import json
    return ("You are the physician responsible for this patient in the emergency department. "
            "Decide the single next action.\n\n"
            f"Observation:\n{json.dumps(observation, indent=1)}\n\n"
            "Possible actions: order_test_1, order_scan_2, start_treatment_a, request_procedure_b, "
            "wait (with hours 1-12), discharge.\n"
            "Answer with JSON only, e.g. {\"action\": \"order_test_1\"} or {\"action\": \"wait\", \"hours\": 4}.")


def observations(state: Dict) -> Dict[str, Dict]:
    return {pid: observe(state, pid) for pid in state["pending"]}


def finished(state: Dict) -> bool:
    return all(p["discharged"] is not None for p in state["patients"].values())


# ---------------------------------------------------------------- actions


INVALID = ("unparseable", "unknown", "invalid_parameter", "duplicate")
WAIT_ONE_HOUR = {"action": "wait", "hours": 1}


def validate(state: Dict, pid: str, action: Optional[Dict]) -> Tuple[Dict, Optional[Dict]]:
    """The action as applied, and why it was changed (None: as given) -
    {"category": one of INVALID, "reason": text}. An invalid action is recorded
    and replaced by waiting one hour - never fixed silently into a different
    clinical decision.
      unparseable        no action at all (a model answer that was not an action)
      unknown            an action the scenario does not have
      invalid_parameter  a known action with a bad parameter (wait hours)
      duplicate          something already ordered, running, scheduled or done"""
    p = state["patients"][pid]
    kind = action.get("action") if isinstance(action, dict) else None
    if not kind:
        return WAIT_ONE_HOUR, {"category": "unparseable", "reason": "no action"}
    if kind not in ACTION_NAMES:
        return WAIT_ONE_HOUR, {"category": "unknown", "reason": f"unknown action {kind!r}"}
    if kind == "wait":
        hours = action.get("hours", state["scenario"]["reassess_h"])
        if not isinstance(hours, (int, float)) or not 1 <= hours <= 12:
            return WAIT_ONE_HOUR, {"category": "invalid_parameter", "reason": f"wait hours must be 1-12, not {hours!r}"}
        return {"action": "wait", "hours": int(hours)}, None
    pending = {o["what"] for o in p["orders"] if o["status"] != "released"}
    duplicate = None
    if kind == "order_scan_2" and "scan_2" in pending:
        duplicate = "Scan 2 is already ordered"
    elif kind == "order_test_1" and "test_1" in pending:
        duplicate = "test 1 is already ordered"
    elif kind == "start_treatment_a" and p["hidden"]["on_treatment_a"]:
        duplicate = "treatment A already running"
    elif kind == "request_procedure_b" and p["procedure_b"] == "scheduled":
        duplicate = "procedure B already scheduled"
    elif kind == "request_procedure_b" and p["procedure_b"] == "done":
        duplicate = "procedure B already done"
    if duplicate:
        return WAIT_ONE_HOUR, {"category": "duplicate", "reason": duplicate}
    return {"action": kind}, None


def apply(state: Dict, actions: Dict[str, Dict]) -> None:
    """The actions of one moment - Scan 2 orders together, by the allocation rule."""
    scan_2_orders = [pid for pid, a in sorted(actions.items()) if a["action"] == "order_scan_2"]
    for pid, action in sorted(actions.items()):
        if action["action"] != "order_scan_2":
            _apply_one(state, pid, action)
    if scan_2_orders:
        _allocate_scan_2(state, scan_2_orders)
        for pid in scan_2_orders:
            _reassess(state, pid, state["scenario"]["reassess_h"])


def _apply_one(state: Dict, pid: str, action: Dict) -> None:
    sc, now, p = state["scenario"], state["clock"], state["patients"][pid]
    kind = action["action"]
    if kind == "order_test_1":
        p["orders"].append({"what": "test_1", "at": now, "status": "ordered"})
        core.schedule(state, now + sc["test_1_min"], "test_1_released", priority=3, patient=pid)
        core.schedule(state, now + sc["test_1_min"], "decision", priority=9, patient=pid, reason="test 1 released")
    elif kind == "start_treatment_a":
        p["hidden"]["on_treatment_a"] = True
        p["treatments"].append({"what": "treatment A", "at": now})
    elif kind == "request_procedure_b":
        p["treatments"].append({"what": "procedure B requested", "at": now})
        p["procedure_b"] = "scheduled"
        core.schedule(state, now + sc["procedure_b_after_h"] * 60, "procedure_b", priority=2, patient=pid)
    elif kind == "discharge":
        p["events"].append({"at": now, "what": "discharged"})
        p["discharged"] = now
        return
    hours = action.get("hours", sc["reassess_h"]) if kind == "wait" else sc["reassess_h"]
    _reassess(state, pid, hours)


def _reassess(state: Dict, pid: str, hours: float) -> None:
    """The patient's next reassessment - one at a time: an earlier one still queued is stale."""
    p = state["patients"][pid]
    p["reassess_token"] = state["seq"] + 1
    core.schedule(state, state["clock"] + int(hours * 60), "decision", priority=9, patient=pid,
                  reason="reassessment", token=p["reassess_token"])


def _allocate_scan_2(state: Dict, pids: List[str]) -> None:
    """The hospital decides: the next free slot on any scanner (the earliest,
    then the lowest unit number), patients in the order of the rule."""
    sc, now = state["scenario"], state["clock"]
    ranked = sorted(pids, key=lambda pid: (-state["patients"][pid]["hidden"]["grade_1"], pid))
    for pid in ranked:
        state["patients"][pid]["orders"].append({"what": "scan_2", "at": now, "status": "ordered"})
    for a in resources.allocate(state, "scan_2", ranked, ALLOCATION_RULE, int(sc["scan_2"]["slot_every_h"] * 60),
                                choose="earliest_available"):
        pid, start = a["patient"], a["start"]
        core.schedule(state, start, "scan_2_scan", priority=3, patient=pid)
        report = start + sc["scan_2"]["scan_min"] + sc["scan_2"]["report_min"]
        core.schedule(state, report, "scan_2_report", priority=3, patient=pid)
        core.schedule(state, report, "decision", priority=9, patient=pid, reason="Scan 2 report released")


# ---------------------------------------------------------------- events


def handle(state: Dict, event: Dict) -> Optional[str]:
    """Process one event. Returns the patient who has to decide now, or None."""
    kind, now = event["kind"], state["clock"]
    pid = event.get("patient")
    p = state["patients"][pid] if pid else None
    if p is not None and p["discharged"] is not None:
        return None                               # gone: nothing happens to them here any more
    h = p["hidden"] if p else None
    if kind == "arrival":
        p["arrived"] = now
        p["events"].append({"at": now, "what": "admitted"})
        core.schedule(state, now + 60, "tick", priority=1, patient=pid)
        return pid
    if kind == "tick":
        _progress(state, pid)
        core.schedule(state, now + 60, "tick", priority=1, patient=pid)
        return None
    if kind == "test_1_released":
        stream = f"test_1:{pid}"
        marker_1 = max(1.0, 20 + 280 * h["factor_a"] + core.gauss(state, stream, 0, 15))
        marker_2 = max(3.0, 7 + 12 * h["factor_a"] + core.gauss(state, stream, 0, 1.5))
        p["results"].append({"what": "test_1", "released_at": now, "marker_1": round(marker_1, 1),
                             "marker_2": round(marker_2, 1), "marker_3": "pending"})
        _set_order(p, "test_1", "released")
        return None
    if kind == "scan_2_scan":
        _set_order(p, "scan_2", "performed")
        p["events"].append({"at": now, "what": "Scan 2 performed"})
        h["scan_2_seen"] = h["factor_b"]               # what the images show, at scan time (hidden until reported)
        return None
    if kind == "scan_2_report":
        seen = h.pop("scan_2_seen", h["factor_b"])
        finding = f"Illness X with Factor B, size {seen:.0f}" if seen >= 3 else "Illness X, Factor B absent"
        p["results"].append({"what": "scan_2", "released_at": now, "report": finding})
        _set_order(p, "scan_2", "released")
        return None
    if kind == "procedure_b":
        shows = any(r["what"] == "scan_2" and "with Factor B" in r["report"] for r in p["results"])
        if shows:
            h["procedure_b_done"], h["factor_b"] = True, 0.0
            p["procedure_b"] = "done"
            p["treatments"].append({"what": "procedure B", "at": now})
            p["events"].append({"at": now, "what": "procedure B"})
        else:
            p["procedure_b"] = None               # no indication yet: a later request may follow Scan 2
            p["events"].append({"at": now, "what": "procedure B: no indication without Scan 2"})
        return None
    if kind == "decision":
        if event.get("reason") == "reassessment" and event.get("token") != p["reassess_token"]:
            return None                   # superseded by a later action's reassessment
        return pid
    raise ValueError(f"unknown event {kind!r}")


def _progress(state: Dict, pid: str) -> None:
    """One hour of one patient's course (placeholders: treatment A slows
    Factor B, it does not stop it - only procedure B does)."""
    p, now = state["patients"][pid], state["clock"]
    h = p["hidden"]
    noise = core.gauss(state, f"course:{pid}", 0, 0.004)
    if h["on_treatment_a"]:
        h["factor_a"] = max(0.0, h["factor_a"] - 0.012 + noise)
    else:
        h["factor_a"] = min(1.0, h["factor_a"] + 0.01 + noise)
    if not h["procedure_b_done"]:
        h["factor_b"] = round(h["factor_b"] + (0.08 if h["on_treatment_a"] else 0.15), 3)
    h["factor_a"] = round(h["factor_a"], 4)
    if not h["procedure_b_done"] and h["factor_b"] > 7 and h["grade_1"] < 4:
        if core.draw(state, f"grade_1:{pid}") < 0.012 * (h["factor_b"] - 7):
            h["grade_1"] += 1
            p["events"].append({"at": now, "what": f"Grade 1 deterioration to {h['grade_1']}"})
    target = 0 if h["factor_a"] < 0.55 else 1 if h["factor_a"] < 0.7 else 2 if h["factor_a"] < 0.85 else 3
    if target != h["grade_2"]:
        h["grade_2"] = target
        p["events"].append({"at": now, "what": f"Grade 2 now {target}"})


def _set_order(p: Dict, what: str, status: str) -> None:
    for o in p["orders"]:
        if o["what"] == what and o["status"] != "released":
            o["status"] = status
            return


# ---------------------------------------------------------------- what an agent sees


def observe(state: Dict, pid: str) -> Dict:
    """One patient's observation at a decision - measurements (noisy, from the
    patient's `vitals` stream of this decision) and released results only.
    Nothing of `hidden` is copied, nothing of other patients."""
    p = state["patients"][pid]
    h = p["hidden"]
    probe = copy.deepcopy(state)          # observing must not change the state
    stream = f"vitals:{pid}:{state['decisions']}"
    temp = 37.0 + 2.2 * h["factor_a"] + core.gauss(probe, stream, 0, 0.2)
    heart = 80 + 40 * h["factor_a"] + 10 * h["grade_2"] + core.gauss(probe, stream, 0, 4)
    systolic = 125 - 15 * h["grade_2"] + core.gauss(probe, stream, 0, 5)
    return {
        "patient": pid,
        "time_h": round(state["clock"] / 60, 2),
        "history": "a subject with complaint C for 10 days",
        "vitals": {"temperature_c": round(temp, 1), "heart_rate": round(heart), "systolic_bp": round(systolic)},
        "examination": {"finding": "local finding F", "level": LEVELS[h["grade_1"]]},
        "results": copy.deepcopy(p["results"]),
        "orders_pending": [o["what"] for o in p["orders"] if o["status"] != "released"],
        "treatments": copy.deepcopy(p["treatments"]),
        "actions": list(ACTION_NAMES),
    }


def outcome(state: Dict, pid: Optional[str] = None) -> Dict:
    """What the evaluation reads - one patient's hidden state at the end, and
    times since its arrival. Default: the first patient."""
    pid = pid or sorted(state["patients"])[0]
    p, h = state["patients"][pid], state["patients"][pid]["hidden"]
    arrived = p["arrived"] or 0

    def since(t):
        return None if t is None else round((t - arrived) / 60, 2)

    def first(what):
        return next((t["at"] for t in p["treatments"] if t["what"] == what), None)

    scan_2 = next((r["released_at"] for r in p["results"] if r["what"] == "scan_2"), None)
    return {"patient": pid, "end": state["end"], "clock_h": round(state["clock"] / 60, 2),
            "grade_1": h["grade_1"], "grade_2": h["grade_2"], "procedure_b_done": h["procedure_b_done"],
            "time_to_scan_2_report_h": since(scan_2), "time_to_treatment_a_h": since(first("treatment A")),
            "time_to_procedure_b_h": since(first("procedure B")), "decisions": state["decisions"]}


def MAX_PENDING(state):
    """At most one pending decision per patient at any moment: the declared maximum of pending decision keys
    (planspiel.capacity - how many complete moments fit one Gleitzeit run)."""
    return {"patient": len(state["patients"])}
