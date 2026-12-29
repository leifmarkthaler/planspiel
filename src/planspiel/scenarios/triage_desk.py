"""
An emergency department with several roles - the example of a scenario whose
deciders are not the patients themselves (core.who, scenarios.ROLES).

    triage   the desk: decides each arriving patient's category
             ("triage:desk/p3" - the desk about patient 3)
    doctor   decides the disposition of a patient it sees
             ("doctor:d0/p3" - doctor 0 about patient 3)
    companion  the person who came with the patient: an informant - decides
             nothing, knows the history (informant), can be heard (receive)

Patients arrive `spacing_min` apart. Their severity (0 minor, 1 moderate,
2 serious) is hidden; the desk sees a pain score (noisy) and the breathing;
the doctor examines. The doctors are a pool (resources.py): the order of
the waiting patients by category (immediate, urgent, standard), then arrival;
a consultation lasts by severity. A serious patient not seen within the hour
is harmed. The world ends when every patient is discharged or admitted.

Illustrative only: invented parameters - an example of the engine, not of
emergency medicine.
"""
import copy
import sys
from typing import Dict, List, Optional, Tuple

from .. import core, dist, resources

# What a reader is shown (Studio, reports, documentation) - outside the state and the records: the module, its
# fields, policy ids, prompts and trajectories keep their names (docs/scenarios.md, Display labels).
DISPLAY = {
    "label": "priority queue",
    "summary": (
        "A priority queue with several roles: an intake desk assigns each arrival a priority category; "
        "servers from a pool see the waiting subjects in priority order, then arrival, and decide an outcome "
        "for each; a companion is an informant who decides nothing. A hidden grade sets how long service "
        "takes and whether a long wait does harm. Illustrative only: invented parameters."
    ),
}

SCENARIO = {
    "name": "emergency department with a triage desk and doctors (example of several roles)",
    "version": "0.1.0-illustrative",
    "horizon_h": 12,
    "severity": [0.6, 0.3, 0.1],                  # minor, moderate, serious
    "consult_min": [15, 30, 45],                  # by severity
    "harm_after_min": 60,                         # serious and not seen by then
    "recheck_min": 10,                            # an invalid doctor's decision: asked again
}

ROLES = {
    "triage": {"doc": "the triage desk - a category for each arriving patient"},
    "doctor": {"doc": "a doctor - the disposition of a patient it sees"},
    "companion": {"doc": "who came with the patient - an informant", "decides": False},
}
CATEGORIES = ("immediate", "urgent", "standard")
DISPOSITIONS = ("admit", "discharge")
HIDDEN_KEYS = ("severity",)
EXAM = ["minor findings", "moderate findings", "serious findings"]
ALLOCATION_RULE = "triage category (immediate, urgent, standard), then arrival, then patient id"
REVEALING = {                                     # per role (a scenario with ROLES)
    "triage": {"severity": {"breathing": "laboured breathing occurs only when serious (a red flag)",
                            "pain_score": "the pain score rises with severity - the highest scores come from "
                                          "serious patients (informative by design, overlapping below)"}},
    "doctor": {"severity": {"exam": "the doctor's examination finds the severity",
                            "category": "the doctor sees the desk's category - the desk's judgement"}},
}

WORLD = {
    "patients": {"type": "int", "default": 4, "short": "p", "doc": "patients in the shift"},
    "spacing_min": {"type": "int", "default": 10, "short": "sp", "doc": "minutes between arrivals"},
    "doctors": {"type": "int", "default": 1, "short": "d", "doc": "doctors on duty"},
}
METRICS = {
    "severity": {"kind": "truth", "doc": "the hidden severity"},
    "harmed": {"kind": "flag", "better": "lower", "safety": True, "doc": "serious and not seen within the hour"},
    "undertriaged": {"kind": "flag", "better": "lower", "safety": True,
                     "doc": "serious, but not triaged immediate"},
    "overtriaged": {"kind": "flag", "better": "lower", "doc": "minor, but triaged immediate"},
    "right_disposition": {"kind": "flag", "better": "higher", "doc": "admitted if and only if not minor"},
    "wait_min": {"kind": "time", "unit": "min", "better": "lower", "doc": "arrival to the doctor"},
}


# ---------------------------------------------------------------- the world at its start

def initial_state(seed: int, patients: int = 4, spacing_min: int = 10, doctors: int = 1,
                  scenario: Optional[Dict] = None) -> Dict:
    sc = copy.deepcopy(scenario or SCENARIO)
    state = core.new_state(seed, sc, sc["horizon_h"] * 60)
    state["resources"]["doctors"] = resources.pool(doctors, variable=True)
    for i in range(patients):
        pid = f"p{i + 1}"
        severity = dist.categorical(state, "severity", sc["severity"], key=pid)
        state["patients"][pid] = {
            "id": pid, "arrived": None, "category": None, "seen": None, "doctor": None, "disposition": None,
            "harmed": False, "heard": [], "hidden": {"severity": severity}}
        core.schedule(state, i * spacing_min, "arrival", priority=0, patient=pid)
    return core.first_moment(state, sys.modules[__name__])


# ---------------------------------------------------------------- inputs and actions

def receive(state: Dict, key: str, value) -> Optional[str]:
    """What the companion said at the desk: {"said": [...]}."""
    if not isinstance(value, dict) or not isinstance(value.get("said"), list):
        return "an input is {said: [...]}"
    state["patients"][core.who(key, sys.modules[__name__])["subject"]]["heard"].extend(value["said"])
    return None


ACTIONS = {                                       # the form - checked by the kernel (actions.py)
    "triage": {"category": {"enum": list(CATEGORIES), "doc": "how soon a doctor must see the patient"}},
    "doctor": {"disposition": {"enum": list(DISPOSITIONS)}},
}


def validate(state: Dict, key: str, action) -> Tuple[Optional[Dict], Optional[str]]:
    """The form is checked already (ACTIONS); this world has no further rules."""
    return action, None


def apply(state: Dict, actions: Dict[str, Optional[Dict]]) -> None:
    sc, now = state["scenario"], state["clock"]
    me = sys.modules[__name__]
    waiting = []
    for key in sorted(actions):
        w, action = core.who(key, me), actions[key]
        p = state["patients"][w["subject"]]
        if w["role"] == "triage":
            p["category"] = (action or {}).get("category", "standard")      # invalid: standard - recorded
            waiting.append(p["id"])
        elif action is None:
            core.schedule(state, now + sc["recheck_min"], "seen", patient=p["id"], doctor=p["doctor"])
        else:
            p["disposition"] = {"what": action["disposition"], "at": now}
    order = sorted(waiting, key=lambda pid: (CATEGORIES.index(state["patients"][pid]["category"]),
                                             state["patients"][pid]["arrived"], pid))
    for a in resources.allocate(state, "doctors", order, ALLOCATION_RULE,
                                lambda pid, unit, start: sc["consult_min"][state["patients"][pid]["hidden"]["severity"]]):
        core.schedule(state, a["start"], "seen", priority=2, patient=a["patient"], doctor=a["unit"])


# ---------------------------------------------------------------- events

def handle(state: Dict, event: Dict) -> Optional[str]:
    p, now = state["patients"][event["patient"]], state["clock"]
    if event["kind"] == "arrival":
        p["arrived"] = now
        if p["hidden"]["severity"] == 2:
            core.schedule(state, now + state["scenario"]["harm_after_min"], "deteriorate", priority=1,
                          patient=p["id"])
        return f"triage:desk/{p['id']}"
    if event["kind"] == "deteriorate":
        if p["seen"] is None:
            p["harmed"] = True
        return None
    if event["kind"] == "seen":
        if p["disposition"] is not None:
            return None
        p["seen"] = p["seen"] if p["seen"] is not None else now
        p["doctor"] = event["doctor"]
        return f"doctor:d{event['doctor']}/{p['id']}"
    return None


# ---------------------------------------------------------------- what each role sees

def observe(state: Dict, key: str) -> Dict:
    w = core.who(key, sys.modules[__name__])
    p = state["patients"][w["subject"]]
    if w["role"] == "triage":
        sev = p["hidden"]["severity"]
        pain = round(min(10.0, max(0.0, dist.normal(state, "pain", 2 * sev + 2, 2.0, key=p["id"]))), 1)
        laboured = sev == 2 and dist.bernoulli(state, "breathing", 0.7, key=p["id"])
        return {"patient": p["id"], "time_min": state["clock"], "pain_score": pain,
                "breathing": "laboured" if laboured else "normal", "heard": list(p["heard"])}
    return {"patient": p["id"], "time_min": state["clock"], "category": p["category"],
            "exam": EXAM[p["hidden"]["severity"]], "waited_min": state["clock"] - p["arrived"]}


def observations(state: Dict) -> Dict[str, Dict]:
    return {k: observe(state, k) for k in state["pending"]}


def informant(state: Dict, key: str) -> Dict:
    """The companion: how it started, how worried - not the findings."""
    p = state["patients"][core.who(key, sys.modules[__name__])["subject"]]
    return {"worried": p["hidden"]["severity"] >= 1, "since_hours": 1 + p["hidden"]["severity"]}


def finished(state: Dict) -> bool:
    return all(p["disposition"] is not None for p in state["patients"].values())


def outcome(state: Dict, pid: str) -> Dict:
    p = state["patients"][pid]
    sev = p["hidden"]["severity"]
    admitted = (p["disposition"] or {}).get("what") == "admit"
    return {"severity": sev, "harmed": p["harmed"],
            "undertriaged": sev == 2 and p["category"] != "immediate",
            "overtriaged": sev == 0 and p["category"] == "immediate",
            "right_disposition": p["disposition"] is not None and admitted == (sev >= 1),
            "wait_min": None if p["seen"] is None else p["seen"] - p["arrived"]}


def invariants(final: Dict) -> List[str]:
    return resources.problems(final["resources"]["doctors"], what="doctor")


invariants_always = invariants        # its resource rules hold in every state, not only at the end


def timeline(state: Dict, pid: str) -> List[Dict]:
    p, out = state["patients"][pid], []
    if p["arrived"] is not None:
        out.append({"t": round(p["arrived"] / 60, 2), "kind": "event", "what": f"arrived, triaged {p['category']}"})
    if p["seen"] is not None:
        out.append({"t": round(p["seen"] / 60, 2), "kind": "order", "what": f"seen by doctor {p['doctor']}"})
    if p["disposition"]:
        out.append({"t": round(p["disposition"]["at"] / 60, 2), "kind": "treatment", "what": p["disposition"]["what"]})
    return out


def prompt(observation: Dict, role: str) -> str:
    import json
    """The situation; the answer format is added from ACTIONS (workflow.prompt)."""
    if role == "triage":
        return ("You are the triage nurse of an emergency department. Assign a category to this patient.\n\n"
                f"Observation:\n{json.dumps(observation, indent=1)}")
    return ("You are the doctor who has just examined this patient. Decide the disposition.\n\n"
            f"Observation:\n{json.dumps(observation, indent=1)}")


# ---------------------------------------------------------------- scripted agents, per role

def _by_pain(obs: Dict) -> Dict:
    if obs["breathing"] == "laboured" or obs["pain_score"] >= 7:
        return {"category": "immediate"}
    return {"category": "urgent" if obs["pain_score"] >= 4 else "standard"}


POLICIES = {
    "triage": {
        "by_pain": _by_pain,                                   # red flag or pain decides
        "all_urgent": lambda obs: {"category": "urgent"},      # no triage at all
    },
    "doctor": {
        "by_exam": lambda obs: {"disposition": "discharge" if obs["exam"] == EXAM[0] else "admit"},
        "discharge_all": lambda obs: {"disposition": "discharge"},
    },
}


def MAX_PENDING(state):
    """At most one pending decision per patient and role at any moment - the desk about an arrival, a doctor about
    the patient it sees (one seen per patient): the declared maximum of pending decision keys (planspiel.capacity)."""
    n = len(state["patients"])
    return {"triage": n, "doctor": n}
