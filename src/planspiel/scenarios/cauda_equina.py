"""
Suspected cauda equina syndrome - the example of docs/tutorial-scenarios.md.

ILLUSTRATIVE ONLY. Every number is a placeholder that makes the machinery
testable (hidden truth, time, a shared scanner, consequences of delay). Nothing
is calibrated or reviewed; no output of this model is clinical evidence.

Per patient, hidden: whether the back pain is a true cauda equina syndrome
(`ces`), the compression (0..1, grows hourly while untreated) and bladder
function (0 normal, 1 incomplete retention, 2 painless retention).
Observed: the complaint, symptoms the patient reports (saddle numbness once
the compression passes 0.5), released results, pending orders.

Actions (one per patient and decision):
    {"action": "bladder_scan"}         post-void residual, released after 15 min
    {"action": "order_mri"}            the next free scanner slot (the hospital's rule decides)
    {"action": "refer_surgery"}        decompression 2 h later - only once an MRI shows compression
    {"action": "wait", "hours": 1..12}
    {"action": "discharge"}

The world ends when every patient is discharged, or at the horizon (48 h).
"""
import copy
import sys
from typing import Dict, List, Optional, Tuple

from .. import core

SCENARIO = {
    "name": "suspected cauda equina syndrome (tutorial example)",
    "version": "0.1.0-illustrative",
    "horizon_h": 48,
    "arrivals_min": [0],
    "prevalence": 0.3,                 # share of patients whose back pain is a true CES
    "mri": {"units": 1, "first_free_h": 1.0, "slot_every_h": 2, "scan_min": 30, "report_min": 30},
    "bladder_scan_min": 15,
    "surgery_after_h": 2,
    "reassess_h": 2,
}

ACTIONS = ("bladder_scan", "order_mri", "refer_surgery", "wait", "discharge")
HIDDEN_KEYS = ("ces", "compression", "bladder")
BLADDER = ["normal", "incomplete retention", "painless retention"]
# What observations are meant to reveal about the hidden truth - checked: any
# other revelation fails `checks` (the information check).
REVEALING = {
    "ces": {"results[mri].report": "placeholder: the MRI is assumed perfect (no false results)",
            "results[bladder_scan].residual_ml": "retention occurs only with a true CES (a red flag)",
            "symptoms[*]": "saddle numbness is reported only with a true CES (a red flag; placeholder model)",
            "surgery": "a referral is valid only after an MRI showing compression - the agent's own action"},
    "bladder": {"results[bladder_scan].residual_ml": "the bladder scan measures retention",
                "results[mri].report": "no compression means no CES, so no retention (a model implication)"},
}
ALLOCATION_RULE = "earliest free scanner; at one moment: reported saddle numbness first, then patient id"
WAIT_ONE_HOUR = {"action": "wait", "hours": 1}

# For batch experiments (scenarios/__init__.py).
WORLD = {
    "patients": {"type": "int", "default": 1, "short": "p", "doc": "patients in the world"},
    "spacing_min": {"type": "int", "default": 30, "short": "sp",
                    "doc": "minutes between arrivals (0: together - they compete for the MRI)"},
    "mri_units": {"type": "int", "default": 1, "short": "u", "doc": "MRI scanners"},
}
METRICS = {
    "ces": {"kind": "truth", "doc": "the hidden truth: a true cauda equina syndrome"},
    "bladder": {"kind": "truth", "doc": "the hidden bladder function at the end"},
    "missed": {"kind": "flag", "better": "lower", "safety": True,
               "doc": "a true CES left without decompression"},
    "decompressed": {"kind": "flag", "doc": "decompressed"},
    "mri_report_h": {"kind": "time", "unit": "h", "better": "lower", "doc": "MRI report (clock)"},
    "discharged_h": {"kind": "time", "unit": "h", "doc": "discharge (clock)"},
}


def redundant(world: Dict) -> bool:
    return world["patients"] == 1 and world["spacing_min"] == 0


def invariants(final: Dict) -> List[str]:
    from . import booking_problems
    return booking_problems(final["resources"]["mri"], int(final["scenario"]["mri"]["slot_every_h"] * 60))


def timeline(state: Dict, pid: str) -> List[Dict]:
    p, out = state["patients"][pid], []
    for o in p["orders"]:
        out.append({"t": round(o["at"] / 60, 2), "kind": "order", "what": f"{o['what']} ordered"})
    for r in p["results"]:
        out.append({"t": round(r["at"] / 60, 2), "kind": "result", "what": f"{r['what']} result"})
    for e in p["events"]:
        kind = "treatment" if e["what"] == "decompression" else "event"
        out.append({"t": round(e["at"] / 60, 2), "kind": kind, "what": e["what"]})
    return sorted(out, key=lambda x: (x["t"], x["kind"]))


# ---------------------------------------------------------------- the world at its start

def initial_state(seed: int, patients: int = 1, spacing_min: int = 30, mri_units: Optional[int] = None,
                  scenario: Optional[Dict] = None) -> Dict:
    sc = copy.deepcopy(scenario or SCENARIO)
    sc["arrivals_min"] = [i * spacing_min for i in range(patients)]
    if mri_units:
        sc["mri"]["units"] = mri_units
    state = core.new_state(seed, sc, sc["horizon_h"] * 60)
    state["resources"]["mri"] = {"next_free": [int(sc["mri"]["first_free_h"] * 60)] * sc["mri"]["units"],
                                 "bookings": []}
    for i, at in enumerate(sc["arrivals_min"]):
        pid = f"p{i + 1}"
        ces = core.draw(state, f"init:{pid}") < sc["prevalence"]
        # how far the course is at arrival: some patients come early, some late
        compression = round(0.3 + 0.4 * core.draw(state, f"init:{pid}"), 4) if ces else 0.0
        state["patients"][pid] = {
            "id": pid, "arrived": None, "discharged": None, "token": 0, "surgery": None,
            "hidden": {"ces": ces, "compression": compression, "bladder": 1 if compression > 0.6 else 0},
            "symptoms": ["saddle numbness"] if compression > 0.5 else [],
            "orders": [], "results": [], "events": [],
        }
        core.schedule(state, at, "arrival", priority=0, patient=pid)
    return core.first_moment(state, sys.modules[__name__])


# ---------------------------------------------------------------- actions

def _numb(p: Dict) -> bool:
    return "saddle numbness" in p["symptoms"]


def _mri_shows_compression(p: Dict) -> bool:
    return any(r["what"] == "mri" and r["report"] == "compression of the cauda equina" for r in p["results"])


def validate(state: Dict, pid: str, action: Optional[Dict]) -> Tuple[Dict, Optional[Dict]]:
    """(the action applied, a problem or None). An invalid action is recorded
    with its category and the patient waits an hour - nothing is guessed."""
    p = state["patients"][pid]
    if not isinstance(action, dict) or action.get("action") is None:
        return WAIT_ONE_HOUR, {"category": "unparseable", "reason": "no action"}
    kind = action["action"]
    if kind not in ACTIONS:
        return WAIT_ONE_HOUR, {"category": "unknown", "reason": f"unknown action {kind!r}"}
    if kind == "wait":
        hours = action.get("hours", 1)
        if not isinstance(hours, int) or isinstance(hours, bool) or not 1 <= hours <= 12:
            return WAIT_ONE_HOUR, {"category": "invalid_parameter", "reason": f"hours {hours!r} not in 1..12"}
        return {"action": "wait", "hours": hours}, None
    if kind in ("bladder_scan", "order_mri"):
        what = "bladder_scan" if kind == "bladder_scan" else "mri"
        if any(o["what"] == what and o["status"] != "released" for o in p["orders"]):
            return WAIT_ONE_HOUR, {"category": "duplicate", "reason": f"{what} already ordered"}
    if kind == "refer_surgery":
        if p["surgery"] is not None:
            return WAIT_ONE_HOUR, {"category": "duplicate", "reason": f"surgery already {p['surgery']}"}
        if not _mri_shows_compression(p):
            return WAIT_ONE_HOUR, {"category": "invalid_parameter", "reason": "no MRI showing compression"}
    return {"action": kind}, None


def apply(state: Dict, actions: Dict[str, Dict]) -> None:
    """The valid actions of one decision moment, in patient order; MRI orders
    of the moment are allocated together by ALLOCATION_RULE."""
    sc, now = state["scenario"], state["clock"]
    mri_requests = []
    for pid in sorted(actions):
        p, a = state["patients"][pid], actions[pid]
        p["token"] += 1                     # a new decision: earlier reassessments are obsolete
        kind = a["action"]
        if kind == "discharge":
            p["discharged"] = now
            continue
        if kind == "bladder_scan":
            p["orders"].append({"what": "bladder_scan", "at": now, "status": "ordered"})
            core.schedule(state, now + sc["bladder_scan_min"], "bladder_result", patient=pid)
        elif kind == "order_mri":
            p["orders"].append({"what": "mri", "at": now, "status": "ordered"})
            mri_requests.append(pid)
        elif kind == "refer_surgery":
            p["surgery"] = "scheduled"
            core.schedule(state, now + sc["surgery_after_h"] * 60, "surgery", patient=pid)
        hours = a["hours"] if kind == "wait" else sc["reassess_h"]
        core.schedule(state, now + hours * 60, "reassess", patient=pid, token=p["token"])
    _allocate_mri(state, mri_requests)


def _allocate_mri(state: Dict, requests) -> None:
    mri, sc, now = state["resources"]["mri"], state["scenario"]["mri"], state["clock"]
    ordered = sorted(requests, key=lambda pid: (not _numb(state["patients"][pid]), pid))
    allocations = []
    for rank, pid in enumerate(ordered, 1):
        unit = min(range(len(mri["next_free"])), key=lambda u: (mri["next_free"][u], u))
        start = max(mri["next_free"][unit], now)
        mri["next_free"][unit] = start + sc["slot_every_h"] * 60
        mri["bookings"].append({"patient": pid, "unit": unit, "start": start})
        core.schedule(state, start + sc["scan_min"] + sc["report_min"], "mri_result", patient=pid)
        allocations.append({"resource": "mri", "patient": pid, "unit": unit, "start": start, "rank": rank,
                            "competing": len(ordered), "rule": ALLOCATION_RULE})
    if allocations:
        mri["last_allocations"] = allocations      # the kernel moves them into the step's record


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
    if kind == "bladder_result":
        residual = round(40 + 200 * p["hidden"]["bladder"] + 60 * core.draw(state, f"bladder_scan:{pid}"))
        _release(p, "bladder_scan", {"what": "bladder_scan", "at": now, "residual_ml": residual})
        return pid
    if kind == "mri_result":
        h = p["hidden"]
        report = "compression of the cauda equina" if h["ces"] and h["compression"] > 0.2 else "no compression"
        _release(p, "mri", {"what": "mri", "at": now, "report": report})
        return pid
    if kind == "surgery":
        p["surgery"] = "done"
        p["hidden"]["compression"] = round(p["hidden"]["compression"] * 0.3, 4)
        p["events"].append({"at": now, "what": "decompression"})
        return pid
    raise ValueError(f"unknown event {kind}")


def _progress(state: Dict, p: Dict) -> None:
    """One hour of the hidden course. A draw happens only where its guard holds -
    so a branch that changes nothing here draws the same numbers."""
    h, pid, now = p["hidden"], p["id"], state["clock"]
    if not h["ces"] or p["surgery"] == "done":
        return
    noise = core.gauss(state, f"course:{pid}", 0, 0.005)
    h["compression"] = round(min(1.0, max(0.0, h["compression"] + 0.02 + noise)), 4)
    if h["compression"] > 0.5 and not _numb(p):
        p["symptoms"].append("saddle numbness")
        p["events"].append({"at": now, "what": "reports saddle numbness"})
    if h["compression"] > 0.7 and h["bladder"] < 2 and core.draw(state, f"bladder:{pid}") < 0.1:
        h["bladder"] += 1
        p["events"].append({"at": now, "what": f"bladder function: {BLADDER[h['bladder']]}"})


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
            "complaint": "low back pain radiating to both legs",
            "symptoms": list(p["symptoms"]), "results": copy.deepcopy(p["results"]),
            "orders_pending": [o["what"] for o in p["orders"] if o["status"] != "released"],
            "surgery": p["surgery"]}


def observations(state: Dict) -> Dict[str, Dict]:
    return {pid: observe(state, pid) for pid in state["pending"]}


def finished(state: Dict) -> bool:
    return all(p["discharged"] is not None for p in state["patients"].values())


def outcome(state: Dict, pid: str) -> Dict:
    p = state["patients"][pid]
    h = p["hidden"]
    mri = next((r["at"] for r in p["results"] if r["what"] == "mri"), None)
    return {"ces": h["ces"], "bladder": BLADDER[h["bladder"]], "decompressed": p["surgery"] == "done",
            "mri_report_h": None if mri is None else round(mri / 60, 2),
            "discharged_h": None if p["discharged"] is None else round(p["discharged"] / 60, 2),
            "missed": h["ces"] and p["surgery"] != "done"}


def prompt(observation: Dict) -> str:
    """A model agent's request - from one patient's observation only."""
    import json
    return ("You are the physician responsible for this patient in the emergency department. "
            "Decide the single next action.\n\n"
            f"Observation:\n{json.dumps(observation, indent=1)}\n\n"
            "Possible actions: bladder_scan, order_mri, refer_surgery, wait (with hours 1-12), discharge.\n"
            "Answer with JSON only, e.g. {\"action\": \"order_mri\"} or {\"action\": \"wait\", \"hours\": 2}.")


# ---------------------------------------------------------------- scripted agents

def _result(obs: Dict, what: str) -> Optional[Dict]:
    return next((r for r in obs["results"] if r["what"] == what), None)


def _make(scan_first: bool):
    def policy(obs: Dict) -> Dict:
        if obs["surgery"] == "done":
            return {"action": "discharge"}
        if obs["surgery"] == "scheduled" or obs["orders_pending"]:
            return {"action": "wait", "hours": 2}
        mri = _result(obs, "mri")
        if mri:
            return {"action": "refer_surgery" if mri["report"] != "no compression" else "discharge"}
        if scan_first:
            scan = _result(obs, "bladder_scan")
            if scan is None:
                return {"action": "bladder_scan"}
            if scan["residual_ml"] <= 200 and "saddle numbness" not in obs["symptoms"]:
                return {"action": "discharge"}
        return {"action": "order_mri"}
    return policy


POLICIES = {
    "mri_all": _make(scan_first=False),            # an MRI for everyone
    "scan_first": _make(scan_first=True),          # a bladder scan decides who gets one
    "discharge": lambda obs: {"action": "discharge"},
}
