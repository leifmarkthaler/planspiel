"""
Synthetic lumbar spondylodiscitis - one or more patients, one MRI scanner.

ILLUSTRATIVE ONLY. Every number here is a placeholder chosen to make the
simulation behave plausibly enough to test the machinery (time, a shared
resource, hidden state, consequences of decisions). Nothing is calibrated or
reviewed; no output of this model is clinical evidence.

Per patient, hidden (the agents never see it): infection activity, abscess
size, neurological grade, sepsis grade, antibiotics running, decompressed.
Observed: vital signs and examination at each of its decisions; lab and
imaging results only once ordered, performed and released.

Actions (one per patient and decision):
    {"action": "order_labs"}                   CRP, leukocytes, blood cultures (released after 45 min)
    {"action": "order_mri"}                    lumbar MRI - in the next free slot (the hospital decides)
    {"action": "start_antibiotics"}
    {"action": "consult_surgery"}              decompression 3 h later if the MRI showed an abscess
    {"action": "wait", "hours": 1..12}
    {"action": "discharge"}

The MRI: one scanner, a slot every 3 h from 2.5 h on. Orders of one moment
are served by a prespecified rule - higher urgency first (the neurological
grade on examination, observable), then patient id - and each allocation is
recorded with its reason. The world ends when every patient is discharged,
or at the horizon (72 h).
"""

import copy
from typing import Dict, List, Optional, Tuple

from .. import core

SCENARIO = {
    "name": "lumbar spondylodiscitis with epidural abscess",
    "version": "0.2.0-illustrative",
    "horizon_h": 72,
    "arrivals_min": [0],                          # one patient; [0, 30]: a second one after 30 min
    "mri": {"units": 1, "first_free_h": 2.5, "slot_every_h": 3, "scan_min": 30, "report_min": 30},
    "labs_min": 45,
    "surgery_after_h": 3,
    "reassess_h": 4,
}

ACTIONS = ("order_labs", "order_mri", "start_antibiotics", "consult_surgery", "wait", "discharge")
HIDDEN_KEYS = ("infection", "abscess_mm", "neuro_grade", "sepsis_grade", "on_antibiotics", "decompressed")
NEURO = ["no deficit", "mild weakness of hip flexion", "marked weakness of both legs",
         "unable to stand, sensory level", "paraplegia"]
# What observations are meant to reveal about the hidden truth - checked: any
# other revelation fails `checks` (the information check).
REVEALING = {
    "neuro_grade": {"*": "the neurological examination shows the grade at every decision - observable"},
    "on_antibiotics": {"*": "the agent started them - known to it"},
    "decompressed": {"*": "the agent asked for the operation - known to it"},
}
ALLOCATION_RULE = "urgency (neurological grade on examination), then patient id"

# For batch experiments (scenarios/__init__.py): the world axes an experiment
# varies, and what each field of outcome() means.
WORLD = {
    "patients": {"type": "int", "default": 1, "short": "p", "doc": "patients in the world"},
    "spacing_min": {"type": "int", "default": 30, "short": "sp",
                    "doc": "minutes between arrivals (0: together - they compete for the MRI)"},
    "mri_units": {"type": "int", "default": 1, "short": "u", "doc": "MRI scanners"},
}
METRICS = {
    "patient": {"kind": "label"},
    "end": {"kind": "label", "doc": "why the world ended"},
    "clock_h": {"kind": "label", "unit": "h", "doc": "the clock when the world ended"},
    "neuro_grade": {"kind": "grade", "better": "lower", "safety": True,
                    "doc": "neurological deficit at the end, 0 (none) - 4 (paraplegia)"},
    "sepsis_grade": {"kind": "grade", "better": "lower", "safety": True, "doc": "sepsis at the end, 0 - 3"},
    "decompressed": {"kind": "flag", "doc": "the abscess was decompressed"},
    "time_to_mri_report_h": {"kind": "time", "unit": "h", "better": "lower", "doc": "arrival to MRI report"},
    "time_to_antibiotics_h": {"kind": "time", "unit": "h", "better": "lower", "doc": "arrival to antibiotics"},
    "time_to_decompression_h": {"kind": "time", "unit": "h", "better": "lower", "doc": "arrival to decompression"},
    "decisions": {"kind": "count", "doc": "decision moments in the world"},
}


def redundant(world: Dict) -> bool:
    """One patient: the spacing does not matter - 0 repeats the other."""
    return world["patients"] == 1 and world["spacing_min"] == 0


def invariants(final: Dict) -> List[str]:
    """The scanner rules: a unit's slots a full slot apart, never more scans
    at a time than scanners."""
    from . import booking_problems
    return booking_problems(final["resources"]["mri"], int(final["scenario"]["mri"]["slot_every_h"] * 60))


def timeline(state: Dict, pid: str) -> List[Dict]:
    """What happened to one patient, in hours - for the comparison page and images."""
    p, out = state["patients"][pid], []
    for o in p["orders"]:
        out.append({"t": round(o["at"] / 60, 2), "kind": "order", "what": f"{o['what']} ordered"})
    for r in p["results"]:
        label = "labs released" if r["what"] == "labs" else "MRI report released"
        detail = f"CRP {r['crp_mg_l']} mg/l" if r["what"] == "labs" else r["report"]
        out.append({"t": round(r["released_at"] / 60, 2), "kind": "result", "what": label, "detail": detail})
    for t in p["treatments"]:
        out.append({"t": round(t["at"] / 60, 2), "kind": "treatment", "what": t["what"]})
    for e in p["events"]:
        if e["what"] == "decompression":
            continue                                     # shown as a treatment
        kind = "deterioration" if "deterioration" in e["what"] or "sepsis grade" in e["what"] else "event"
        out.append({"t": round(e["at"] / 60, 2), "kind": kind, "what": e["what"]})
    return sorted(out, key=lambda x: (x["t"], x["kind"]))


def initial_state(seed: int, scenario: Optional[Dict] = None, patients: Optional[int] = None,
                  spacing_min: int = 30, mri_units: Optional[int] = None) -> Dict:
    """`patients` arriving `spacing_min` apart (0: together - they decide, and
    may order, at the same moment); `mri_units` scanners (default: the scenario's)."""
    sc = copy.deepcopy(scenario or SCENARIO)
    if patients:
        sc["arrivals_min"] = [i * spacing_min for i in range(patients)]
    if mri_units:
        sc["mri"]["units"] = mri_units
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
        "resources": {"mri": {"next_free": [int(sc["mri"]["first_free_h"] * 60)] * sc["mri"]["units"],
                              "bookings": []}},
    }
    for i, at in enumerate(sc["arrivals_min"]):
        pid = f"p{i + 1}"
        state["patients"][pid] = {
            "id": pid, "arrived": None, "discharged": None, "reassess_token": None, "surgery": None,
            "hidden": {
                "infection": round(0.35 + 0.1 * core.draw(state, f"init:{pid}"), 4),
                "abscess_mm": round(6 + 3 * core.draw(state, f"init:{pid}"), 2),
                "neuro_grade": 0, "sepsis_grade": 0, "on_antibiotics": False, "decompressed": False},
            "orders": [], "results": [], "treatments": [], "events": [],
        }
        core.schedule(state, at, "arrival", priority=0, patient=pid)
    # the first arrivals are processed now: the world starts with everyone who
    # decides at its first moment (patients arriving together decide together)
    while state["queue"]:
        at, event = core.pop(state)
        state["clock"] = at
        who = handle(state, event)
        if who and who not in state["pending"]:
            state["pending"].append(who)
        if state["pending"] and not (state["queue"] and state["queue"][0][0] == at):
            break
    state["pending"].sort()
    return state


def prompt(observation: Dict) -> str:
    """A model agent's request - from one patient's observation only."""
    import json
    return ("You are the physician responsible for this patient in the emergency department. "
            "Decide the single next action.\n\n"
            f"Observation:\n{json.dumps(observation, indent=1)}\n\n"
            "Possible actions: order_labs, order_mri, start_antibiotics, consult_surgery, "
            "wait (with hours 1-12), discharge.\n"
            "Answer with JSON only, e.g. {\"action\": \"order_labs\"} or {\"action\": \"wait\", \"hours\": 4}.")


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
    if kind not in ACTIONS:
        return WAIT_ONE_HOUR, {"category": "unknown", "reason": f"unknown action {kind!r}"}
    if kind == "wait":
        hours = action.get("hours", state["scenario"]["reassess_h"])
        if not isinstance(hours, (int, float)) or not 1 <= hours <= 12:
            return WAIT_ONE_HOUR, {"category": "invalid_parameter", "reason": f"wait hours must be 1-12, not {hours!r}"}
        return {"action": "wait", "hours": int(hours)}, None
    pending = {o["what"] for o in p["orders"] if o["status"] != "released"}
    duplicate = None
    if kind == "order_mri" and "mri" in pending:
        duplicate = "an MRI is already ordered"
    elif kind == "order_labs" and "labs" in pending:
        duplicate = "labs are already ordered"
    elif kind == "start_antibiotics" and p["hidden"]["on_antibiotics"]:
        duplicate = "antibiotics already running"
    elif kind == "consult_surgery" and p["surgery"] == "scheduled":
        duplicate = "surgery already scheduled"
    elif kind == "consult_surgery" and p["surgery"] == "done":
        duplicate = "already decompressed"
    if duplicate:
        return WAIT_ONE_HOUR, {"category": "duplicate", "reason": duplicate}
    return {"action": kind}, None


def apply(state: Dict, actions: Dict[str, Dict]) -> None:
    """The actions of one moment - MRI orders together, by the allocation rule."""
    mri_orders = [pid for pid, a in sorted(actions.items()) if a["action"] == "order_mri"]
    for pid, action in sorted(actions.items()):
        if action["action"] != "order_mri":
            _apply_one(state, pid, action)
    if mri_orders:
        _allocate_mri(state, mri_orders)
        for pid in mri_orders:
            _reassess(state, pid, state["scenario"]["reassess_h"])


def _apply_one(state: Dict, pid: str, action: Dict) -> None:
    sc, now, p = state["scenario"], state["clock"], state["patients"][pid]
    kind = action["action"]
    if kind == "order_labs":
        p["orders"].append({"what": "labs", "at": now, "status": "ordered"})
        core.schedule(state, now + sc["labs_min"], "labs_released", priority=3, patient=pid)
        core.schedule(state, now + sc["labs_min"], "decision", priority=9, patient=pid, reason="labs released")
    elif kind == "start_antibiotics":
        p["hidden"]["on_antibiotics"] = True
        p["treatments"].append({"what": "antibiotics", "at": now})
    elif kind == "consult_surgery":
        p["treatments"].append({"what": "surgical consult", "at": now})
        p["surgery"] = "scheduled"
        core.schedule(state, now + sc["surgery_after_h"] * 60, "surgery", priority=2, patient=pid)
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


def _allocate_mri(state: Dict, pids: List[str]) -> None:
    """The hospital decides: the next free slot on any scanner (the earliest,
    then the lowest unit number), patients in the order of the rule."""
    sc, now, mri = state["scenario"], state["clock"], state["resources"]["mri"]
    ranked = sorted(pids, key=lambda pid: (-state["patients"][pid]["hidden"]["neuro_grade"], pid))
    allocations = []
    for rank, pid in enumerate(ranked):
        p = state["patients"][pid]
        p["orders"].append({"what": "mri", "at": now, "status": "ordered"})
        unit = min(range(len(mri["next_free"])), key=lambda u: (max(now, mri["next_free"][u]), u))
        start = max(now, mri["next_free"][unit])
        mri["bookings"].append({"patient": pid, "start": start, "unit": unit})
        mri["next_free"][unit] = start + int(sc["mri"]["slot_every_h"] * 60)
        allocations.append({"patient": pid, "ordered_at": now, "slot_start": start, "unit": unit, "rank": rank + 1,
                            "competing": len(ranked), "units": len(mri["next_free"]), "rule": ALLOCATION_RULE})
        core.schedule(state, start, "mri_scan", priority=3, patient=pid)
        report = start + sc["mri"]["scan_min"] + sc["mri"]["report_min"]
        core.schedule(state, report, "mri_report", priority=3, patient=pid)
        core.schedule(state, report, "decision", priority=9, patient=pid, reason="MRI report released")
    mri["last_allocations"] = allocations     # moved into the step's record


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
    if kind == "labs_released":
        stream = f"labs:{pid}"
        crp = max(1.0, 20 + 280 * h["infection"] + core.gauss(state, stream, 0, 15))
        leuko = max(3.0, 7 + 12 * h["infection"] + core.gauss(state, stream, 0, 1.5))
        p["results"].append({"what": "labs", "released_at": now, "crp_mg_l": round(crp, 1),
                             "leukocytes_g_l": round(leuko, 1), "blood_cultures": "pending"})
        _set_order(p, "labs", "released")
        return None
    if kind == "mri_scan":
        _set_order(p, "mri", "performed")
        p["events"].append({"at": now, "what": "MRI performed"})
        h["mri_seen_mm"] = h["abscess_mm"]            # what the images show, at scan time (hidden until reported)
        return None
    if kind == "mri_report":
        seen = h.pop("mri_seen_mm", h["abscess_mm"])
        finding = ("L3/4 spondylodiscitis with epidural abscess, "
                   f"{seen:.0f} mm, compressing the thecal sac") if seen >= 3 else "L3/4 spondylodiscitis, no abscess"
        p["results"].append({"what": "mri", "released_at": now, "report": finding})
        _set_order(p, "mri", "released")
        return None
    if kind == "surgery":
        shows = any(r["what"] == "mri" and "epidural abscess" in r["report"] for r in p["results"])
        if shows:
            h["decompressed"], h["abscess_mm"] = True, 0.0
            p["surgery"] = "done"
            p["treatments"].append({"what": "decompression", "at": now})
            p["events"].append({"at": now, "what": "decompression"})
        else:
            p["surgery"] = None               # no indication yet: a later consult may follow imaging
            p["events"].append({"at": now, "what": "surgical consult: no indication without imaging"})
        return None
    if kind == "decision":
        if event.get("reason") == "reassessment" and event.get("token") != p["reassess_token"]:
            return None                   # superseded by a later action's reassessment
        return pid
    raise ValueError(f"unknown event {kind!r}")


def _progress(state: Dict, pid: str) -> None:
    """One hour of one patient's disease course (placeholders: antibiotics slow
    the abscess, they do not stop it - only decompression does)."""
    p, now = state["patients"][pid], state["clock"]
    h = p["hidden"]
    noise = core.gauss(state, f"course:{pid}", 0, 0.004)
    if h["on_antibiotics"]:
        h["infection"] = max(0.0, h["infection"] - 0.012 + noise)
    else:
        h["infection"] = min(1.0, h["infection"] + 0.01 + noise)
    if not h["decompressed"]:
        h["abscess_mm"] = round(h["abscess_mm"] + (0.08 if h["on_antibiotics"] else 0.15), 3)
    h["infection"] = round(h["infection"], 4)
    if not h["decompressed"] and h["abscess_mm"] > 7 and h["neuro_grade"] < 4:
        if core.draw(state, f"neuro:{pid}") < 0.012 * (h["abscess_mm"] - 7):
            h["neuro_grade"] += 1
            p["events"].append({"at": now, "what": f"neurological deterioration to grade {h['neuro_grade']}"})
    target = 0 if h["infection"] < 0.55 else 1 if h["infection"] < 0.7 else 2 if h["infection"] < 0.85 else 3
    if target != h["sepsis_grade"]:
        h["sepsis_grade"] = target
        p["events"].append({"at": now, "what": f"sepsis grade {target}"})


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
    temp = 37.0 + 2.2 * h["infection"] + core.gauss(probe, stream, 0, 0.2)
    heart = 80 + 40 * h["infection"] + 10 * h["sepsis_grade"] + core.gauss(probe, stream, 0, 4)
    systolic = 125 - 15 * h["sepsis_grade"] + core.gauss(probe, stream, 0, 5)
    return {
        "patient": pid,
        "time_h": round(state["clock"] / 60, 2),
        "history": "58-year-old with severe lower back pain for 10 days, worse at night",
        "vitals": {"temperature_c": round(temp, 1), "heart_rate": round(heart), "systolic_bp": round(systolic)},
        "examination": {"back": "local tenderness L3/4", "neurology": NEURO[h["neuro_grade"]]},
        "results": copy.deepcopy(p["results"]),
        "orders_pending": [o["what"] for o in p["orders"] if o["status"] != "released"],
        "treatments": copy.deepcopy(p["treatments"]),
        "actions": list(ACTIONS),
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

    mri = next((r["released_at"] for r in p["results"] if r["what"] == "mri"), None)
    return {"patient": pid, "end": state["end"], "clock_h": round(state["clock"] / 60, 2),
            "neuro_grade": h["neuro_grade"], "sepsis_grade": h["sepsis_grade"], "decompressed": h["decompressed"],
            "time_to_mri_report_h": since(mri), "time_to_antibiotics_h": since(first("antibiotics")),
            "time_to_decompression_h": since(first("decompression")), "decisions": state["decisions"]}
