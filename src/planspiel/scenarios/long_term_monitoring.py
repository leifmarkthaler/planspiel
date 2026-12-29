"""
Long-term monitoring - an ENGINE TEST CASE, not a clinical model.

ENGINE TEST ONLY. A long-term condition with two monitored levels, blood
pressure and a symptom score is the setting because it needs what the engine
must show it can do over months: a long horizon, medication that is prescribed
but not always taken, exposure and drug interactions, delayed results, missed
appointments, shared exogenous events, continuations across Gleitzeit runs.
Every number is an arbitrary placeholder chosen to make these mechanisms
observable in a few seeds. Nothing is sourced, calibrated or reviewed; the
policies are experimental comparators, not treatment recommendations; no
output of this scenario is clinical evidence. A clinical scenario of this kind
would be built with clinical partners (CLAUDE.md).

What it exercises:

  time          virtual minutes over months: a weekly tick per patient for the
                hidden course, decisions only at clinic contacts
  medication    prescription -> administration -> exposure -> effect, kept apart:
                a prescription is not intake (hidden adherence, missed weeks),
                intake that was never prescribed exists (self-medication with
                drug C, hidden); exposure is counted per week taken
  interactions  rules as data (SCENARIO["interactions"]): which exposures (and
                intercurrent illness) raise the weekly hazard of event E; when
                several apply, the largest multiplier counts - the rules are
                nested (drug C alone, drugs A, B and C together), a product
                would count the same risk twice. Risk is defined per week, by
                the weekly tick - not per event
  exogenous     clinic attendance, intercurrent illness, each drug's weekly
                intake and self-medication are keyed random values (core.keyed:
                patient, drug, week) - the same under every policy and in every
                branch, and one drug's intake never shifts with another's
                prescription; the course's noise is a sequential stream per
                patient, drawn unconditionally every week
  results       a lab specimen is taken at the visit (its value fixed then) and
                released two days later; an abnormal result calls the patient
                back - at most once in 14 days (else, like a normal one, it is
                seen at the next contact); labs at a drug's start are a
                baseline, follow-up monitoring is due in weeks 1-4
  observations  measured blood pressure, released labs, the reported symptom
                score (with a keyed reporting error), documented prescriptions,
                reported adherence ("as prescribed", whatever the truth) - never
                the true values, the actual intake or self-medication

Per patient, hidden: level 1, level 2, systolic BP, the symptom score (0-10),
adherence (share of weeks a prescribed drug is taken), this week's intake,
illness and event E. Decision moments: the first visit, every attended
follow-up, a return after a missed one, an abnormal-result call, the review
after a hospital admission. The world ends at the horizon (`months`).

Action (ACTIONS, one per decision):
    {"start": "none"|drug, "stop": "none"|drug, "labs": bool, "follow_up_weeks": 1..26, "refer": bool?}
drugs: drug_a, drug_b, drug_c, drug_d.
"""
import copy
import math
import sys
from typing import Dict, List, Optional, Tuple

from .. import core

WEEK = 7 * 24 * 60
DRUGS = ("drug_a", "drug_b", "drug_c", "drug_d")

# What a reader is shown (Studio, reports, documentation) (docs/scenarios.md, Display labels).
DISPLAY = {
    "label": "long-term monitoring",
    "summary": (
        "Long-term monitoring - an engine test over months, not a model of any real condition: periodic "
        "contacts with a weekly hidden course, prescriptions kept apart from actual intake, exposures and "
        "interaction rules raising a hazard, delayed results, missed appointments, shared external events and "
        "continuations across runs. Every number is an arbitrary placeholder; the policies are comparators "
        "for the engine, not recommendations."
    ),
}

SCENARIO = {
    "name": "long-term monitoring - two levels, blood pressure and a symptom score (ENGINE TEST, placeholders)",
    "version": "0.1.0-engine-test",
    "engine_test": True,                       # not a clinical model: see the module's docstring
    "level_1_range": [25, 60],                    # baseline level 1 (uniform) - placeholder
    "level_1_decline_per_year": 2.0,
    "sbp_range": [135, 170],                   # untreated systolic BP
    "sbp_target": 140,
    "symptom_range": [2, 8],
    "adherence_range": [0.3, 1.0],             # share of weeks a prescribed drug is taken (WORLD can fix it)
    "self_medication": {"symptom_from": 6, "weekly_p": 0.4},      # drug C bought, not prescribed
    "effects": {"drug_a": {"sbp": -12, "level_2": 0.5},
                "drug_b": {"sbp": -8, "level_2": -0.3},
                "drug_c": {"symptom": -3, "sbp": 4},
                "drug_d": {"symptom": -1.5}},
    "event_e": {"weekly_rate": 0.002, "level_1_factor": 0.6, "recovery": 0.95},
    # weekly multipliers of the hazard of event E - the largest of those that apply counts (nested rules)
    "interactions": [
        {"name": "drug_c", "when": ["drug_c"], "multiplier": 2.0},
        {"name": "drug_a_or_b_in_illness", "when": ["illness", "drug_a|drug_b"], "multiplier": 3.0},
        {"name": "drugs_abc", "when": ["drug_a", "drug_b", "drug_c"], "multiplier": 5.0},
        {"name": "drugs_abc_in_illness", "when": ["drug_a", "drug_b", "drug_c", "illness"], "multiplier": 8.0},
    ],
    "level_2": {"base": 4.4, "per_level_1_below_60": 0.02, "noise": 0.15, "high": 6.0, "very_high": 6.5},
    "illness_weekly_p": 0.03,                  # intercurrent illness - keyed, exogenous
    "attendance_p": 0.85,                      # keyed per patient and visit number
    "missed_return_weeks": 4,
    "lab_release_days": 2,
    "lab_noise": {"level_1": 2.0, "level_2": 0.1},
    "abnormal": {"level_2": 5.8, "level_1_drop": 0.25},
    "monitoring_weeks": [1, 4],                # follow-up labs after starting drug A or B: from week 1
                                               # to week 4 (labs at the start are a baseline, not monitoring)
    "callback_min_days": 14,                   # an abnormal result calls back at most once in this time
    "unsafe": {"drug_c_level_1_below": 45, "drug_a_level_2_above": 5.5},
    "review_after_admission_weeks": 1,
}

ROLE = "patient"
ACTIONS = {ROLE: {
    "start": {"enum": ["none", *DRUGS], "doc": "a drug to start (or none)"},
    "stop": {"enum": ["none", *DRUGS], "doc": "a drug to stop (or none)"},
    "labs": {"type": "bool", "doc": "take a sample for level 1 and level 2 now (released in 2 days)"},
    "follow_up_weeks": {"type": "int", "min": 1, "max": 26, "doc": "next scheduled visit"},
    "refer": {"type": "bool", "optional": True, "doc": "refer to a specialist (recorded)"},
}}
NO_CHANGE = {"start": "none", "stop": "none", "labs": False, "follow_up_weeks": 4}

HIDDEN_KEYS = ("true_level_1", "true_level_2", "true_sbp", "true_symptom", "true_adherence", "taking", "ill", "event_e")
REVEALING = {
    "true_level_1": {"labs[*].level_1": "the lab measures it",
                     "labs[*].level_2": "level 2 rises as level 1 falls (the model's coupling)",
                     "history[*].what": "an admission for event E follows a fall of level 1",
                     "prescriptions[*]": "the agent's own prescribing responds to the level 1 it was shown"},
    "true_level_2": {"labs[*].level_2": "the lab measures it",
                     "labs[*].level_1": "level 2 follows level 1 (the model's coupling)",
                     "history[*].what": "an admission for a high level 2",
                     "prescriptions[*]": "drug A raises it - the agent's own prescription"},
    "true_sbp": {"bp[*].sbp": "the clinic measures it",
                 "prescriptions[*]": "the agent's own prescribing responds to the BP it was shown"},
    "true_symptom": {"reported.symptom": "the patient reports it",
                     "prescriptions[*]": "the agent's own prescribing responds to the symptom score reported"},
    "ill": {"contact": "at the first visit no week has passed: ill is False by construction",
            "week": "week 0 is the first visit - ill is False by construction"},
    "event_e": {"history[*].what": "the admission is in the record", "contact": "a post-admission review",
                "labs[*].level_1": "a released result taken during event E"},
}

WORLD = {
    "patients": {"type": "int", "default": 1, "min": 1, "short": "p", "doc": "patients (independent, same clinic)"},
    "months": {"type": "int", "default": 12, "min": 1, "short": "m", "doc": "horizon in months"},
    "adherence": {"type": "float", "default": -1.0, "min": -1.0, "max": 1.0, "short": "a",
                  "doc": "every patient's adherence (0..1); -1: drawn per patient"},
}
METRICS = {
    "baseline_band": {"kind": "truth", "doc": "hidden baseline band of level 1 (A: 45-59, B: 30-44, C: <30)"},
    "event_e_episodes": {"kind": "count", "better": "lower", "safety": True, "doc": "occurrences of event E"},
    "level_2_high_weeks": {"kind": "count", "better": "lower", "safety": True,
                               "doc": f"weeks with true level 2 >= {SCENARIO['level_2']['high']}"},
    "level_2_very_high_weeks": {"kind": "count", "better": "lower", "safety": True,
                             "doc": f"of those, >= {SCENARIO['level_2']['very_high']}"},
    "admissions": {"kind": "count", "better": "lower", "safety": True, "doc": "hospital admissions"},
    "unsafe_prescriptions": {"kind": "count", "better": "lower", "safety": True,
                             "doc": "drug C started at a true level 1 below 45 or with drug A and drug B "
                                    "active; drug A started at a true level 2 above 5.5"},
    "monitoring_failures": {"kind": "count", "better": "lower",
                            "doc": "drug A or drug B started without follow-up labs in "
                                   "weeks 1-4 after the start (baseline labs at the start do not count)"},
    "bp_in_target": {"kind": "grade", "better": "higher",
                     "doc": "share of followed weeks with true systolic BP below target (0..1)"},
    "mean_symptom": {"kind": "grade", "better": "lower", "doc": "true symptom score, mean over followed weeks (0-10)"},
    "final_level_1": {"kind": "grade", "better": "higher", "doc": "true level 1 at the end"},
    "contacts": {"kind": "count", "doc": "decision moments (visits, returns, calls, reviews)"},
    "missed_visits": {"kind": "count", "better": "lower", "doc": "scheduled visits not attended"},
    "lab_tests": {"kind": "count", "doc": "blood tests taken"},
    "referred": {"kind": "flag", "doc": "referred to a specialist at least once"},
    "weeks_taking": {"kind": "count", "doc": "weeks with any prescribed drug actually taken"},
    "followed_weeks": {"kind": "count", "doc": "weeks followed (censored at the horizon)"},
}


def redundant(world: Dict) -> bool:
    return False


# ---------------------------------------------------------------- interactions (pure, tested)

def applies(rule: Dict, exposed: set) -> bool:
    """A rule's `when`: every item exposed; "a|b": either."""
    return all(any(x in exposed for x in item.split("|")) for item in rule["when"])


def event_e_multiplier(exposed: set, rules: List[Dict]) -> Tuple[float, Optional[str]]:
    """The largest multiplier of the rules that apply (1.0, None if none)."""
    best = max((r for r in rules if applies(r, exposed)), key=lambda r: r["multiplier"], default=None)
    return (best["multiplier"], best["name"]) if best else (1.0, None)


def weekly_probability(rate: float, multiplier: float) -> float:
    """The chance of the event within one week from a weekly hazard."""
    return 1 - math.exp(-rate * multiplier)


# ---------------------------------------------------------------- the world at its start

def initial_state(seed: int, patients: int = 1, months: int = 12, adherence: float = -1.0,
                  scenario: Optional[Dict] = None) -> Dict:
    if not isinstance(patients, int) or patients < 1:
        raise ValueError(f"patients: at least 1, got {patients!r}")
    if not isinstance(months, int) or months < 1:
        raise ValueError(f"months: at least 1, got {months!r}")
    if adherence != -1.0 and not 0 <= adherence <= 1:
        raise ValueError(f"adherence: 0..1, or -1 (drawn per patient), got {adherence!r}")
    sc = copy.deepcopy(scenario or SCENARIO)
    weeks = months * 52 // 12
    state = core.new_state(seed, sc, weeks * WEEK)
    state["weeks"] = weeks
    for i in range(patients):
        pid = f"p{i + 1}"
        r = lambda lo_hi: lo_hi[0] + (lo_hi[1] - lo_hi[0]) * core.draw(state, f"init:{pid}")  # noqa: E731
        level_1 = round(r(sc["level_1_range"]), 1)
        state["patients"][pid] = {
            "id": pid, "token": 0, "visits": 0, "contact": None,
            "base": {"sbp": round(r(sc["sbp_range"])), "symptom": round(r(sc["symptom_range"]), 1), "level_1": level_1},
            "hidden": {"true_level_1": level_1, "true_level_2": 4.4, "true_sbp": 0, "true_symptom": 0.0,
                       "true_adherence": round(adherence if adherence >= 0 else r(sc["adherence_range"]), 3),
                       "taking": [], "ill": False, "event_e": False},
            "prescriptions": {},                 # drug -> {"since": minute}
            "exposure": {d: 0 for d in DRUGS},   # weeks taken
            "bp": [], "labs": [], "history": [],
            "monitor_due": {},                   # drug -> {"from", "by"}: the window for follow-up labs
            "last_callback": None,
            "tally": {"event_e": 0, "level_2_high": 0, "level_2_very_high": 0, "admissions": 0, "unsafe": 0, "monitoring": 0,
                      "in_target": 0, "symptom_sum": 0.0, "weeks": 0, "contacts": 0, "missed": 0, "labs": 0,
                      "referred": False, "weeks_taking": 0},
        }
        _course_values(state, state["patients"][pid], set())
        core.schedule(state, 0, "contact", priority=5, patient=pid, reason="first visit", token=0)
        core.schedule(state, WEEK, "week", priority=1, patient=pid)
    return core.first_moment(state, sys.modules[__name__])


# ---------------------------------------------------------------- actions

def validate(state: Dict, pid: str, action: Optional[Dict]) -> Tuple[Dict, Optional[Dict]]:
    """The world's rules on a well-formed action (ACTIONS checked the form):
    a drug started twice, or stopped while not prescribed, is invalid - the
    patient gets no change and a visit in 4 weeks."""
    p = state["patients"][pid]
    if action["start"] != "none" and action["start"] in p["prescriptions"]:
        return NO_CHANGE, {"category": "duplicate", "reason": f"{action['start']} already prescribed"}
    if action["stop"] != "none" and action["stop"] not in p["prescriptions"]:
        return NO_CHANGE, {"category": "invalid_parameter", "reason": f"{action['stop']} is not prescribed"}
    if action["start"] != "none" and action["start"] == action["stop"]:
        return NO_CHANGE, {"category": "invalid_parameter", "reason": "start and stop the same drug"}
    return action, None


def apply(state: Dict, actions: Dict[str, Dict]) -> None:
    sc, now = state["scenario"], state["clock"]
    for pid in sorted(actions):
        # a malformed action (the form check failed - the kernel applies None): no change
        p, a, h = state["patients"][pid], actions[pid] or NO_CHANGE, state["patients"][pid]["hidden"]
        t = p["tally"]
        p["token"] += 1                        # earlier scheduled visits are obsolete
        if a["stop"] != "none":
            p["prescriptions"].pop(a["stop"], None)
            p["monitor_due"].pop(a["stop"], None)
        drug = a["start"]
        if drug != "none":
            active = set(p["prescriptions"])
            if drug == "drug_c" and (h["true_level_1"] < sc["unsafe"]["drug_c_level_1_below"] or {"drug_a", "drug_b"} <= active):
                t["unsafe"] += 1
            if drug == "drug_a" and h["true_level_2"] > sc["unsafe"]["drug_a_level_2_above"]:
                t["unsafe"] += 1
            p["prescriptions"][drug] = {"since": now}
            if drug in ("drug_a", "drug_b"):
                lo, hi = sc["monitoring_weeks"]
                p["monitor_due"][drug] = {"from": now + lo * WEEK, "by": now + hi * WEEK}
        if a["labs"]:
            _take_labs(state, p)
        if a.get("refer"):
            t["referred"] = True
        core.schedule(state, now + a["follow_up_weeks"] * WEEK, "visit", priority=5, patient=pid, token=p["token"])


def _take_labs(state: Dict, p: Dict) -> None:
    """The specimen now: its values are fixed now (a draw), released later."""
    sc, now, h, pid = state["scenario"], state["clock"], p["hidden"], p["id"]
    level_1 = round(h["true_level_1"] + core.gauss(state, f"lab:{pid}", 0, sc["lab_noise"]["level_1"]), 1)
    level_2 = round(h["true_level_2"] + core.gauss(state, f"lab:{pid}", 0, sc["lab_noise"]["level_2"]), 1)
    release = now + sc["lab_release_days"] * 24 * 60
    p["labs"].append({"taken_at": now, "released_at": None, "level_1": level_1, "level_2": level_2})
    p["tally"]["labs"] += 1
    # follow-up monitoring done for a drug whose window has opened - labs taken at the
    # start (before the drug can act) are a baseline and leave it open
    p["monitor_due"] = {d: w for d, w in p["monitor_due"].items() if now < w["from"]}
    core.schedule(state, release, "lab_result", priority=3, patient=pid, index=len(p["labs"]) - 1)


# ---------------------------------------------------------------- events

def handle(state: Dict, event: Dict) -> Optional[str]:
    pid, kind, now = event["patient"], event["kind"], state["clock"]
    p, sc = state["patients"][pid], state["scenario"]
    if kind == "week":
        _week(state, p)
        if now + WEEK <= state["horizon"]:
            core.schedule(state, now + WEEK, "week", priority=1, patient=pid)
        return None
    if kind == "visit":
        if event["token"] != p["token"]:
            return None                         # replaced by a later decision
        p["visits"] += 1
        if core.keyed(state, f"attend:{pid}", p["visits"]) >= sc["attendance_p"]:
            p["tally"]["missed"] += 1
            p["history"].append({"week": now // WEEK, "what": "missed visit"})
            core.schedule(state, now + sc["missed_return_weeks"] * WEEK, "contact", priority=5, patient=pid,
                          reason="unscheduled return", token=p["token"])
            return None
        return _contact(state, p, "scheduled visit")
    if kind == "contact":
        if event["token"] != p["token"]:
            return None
        return _contact(state, p, event["reason"])
    if kind == "lab_result":
        lab = p["labs"][event["index"]]
        lab["released_at"] = now
        base = p["base"]["level_1"]
        abnormal = lab["level_2"] >= sc["abnormal"]["level_2"] or \
            lab["level_1"] < base * (1 - sc["abnormal"]["level_1_drop"])
        recent = p["last_callback"] is not None and now - p["last_callback"] < sc["callback_min_days"] * 24 * 60
        if abnormal and not recent:            # else it is seen at the next contact
            p["last_callback"] = now
            return _contact(state, p, "abnormal result call")
        return None
    raise ValueError(f"unknown event {kind}")


def _contact(state: Dict, p: Dict, reason: str) -> str:
    """A decision moment: the clinic measures BP (a draw, now - not in observe)."""
    h, pid = p["hidden"], p["id"]
    if reason != "abnormal result call":
        p["bp"].append({"week": state["clock"] // WEEK,
                        "sbp": round(h["true_sbp"] + core.gauss(state, f"bp_measure:{pid}", 0, 6))})
    p["contact"] = reason
    p["tally"]["contacts"] += 1
    return pid


def _course_values(state: Dict, p: Dict, taking: set) -> None:
    """This week's true BP, symptom score and level 2 from the baseline and what is taken."""
    sc, h, pid = state["scenario"], p["hidden"], p["id"]
    eff = sc["effects"]
    taking = sorted(taking)                    # a fixed order: float sums must not depend on set order
    h["true_sbp"] = round(p["base"]["sbp"] + sum(eff[d].get("sbp", 0) for d in taking)
                     + core.gauss(state, f"course:{pid}", 0, 4))
    h["true_symptom"] = round(min(10.0, max(0.0, p["base"]["symptom"] + sum(eff[d].get("symptom", 0) for d in taking)
                                    + core.gauss(state, f"course:{pid}", 0, 0.7))), 1)
    k = sc["level_2"]
    h["true_level_2"] = round(k["base"] + k["per_level_1_below_60"] * max(0.0, 60 - h["true_level_1"])
                           + sum(eff[d].get("level_2", 0) for d in taking)
                           + core.gauss(state, f"course:{pid}", 0, k["noise"]), 2)


def _week(state: Dict, p: Dict) -> None:
    """One week of the hidden course: intake, illness, effects, event E, level 2,
    the slow decline; the tallies over followed time."""
    sc, h, pid, now, t = state["scenario"], p["hidden"], p["id"], state["clock"], p["tally"]
    week = now // WEEK
    # administration: each prescribed drug taken this week or not (adherence)
    # keyed by patient, drug and week: starting or stopping one drug never shifts another's intake
    taking = {d for d in sorted(p["prescriptions"])
              if core.keyed(state, f"adherence:{pid}:{d}", week) < h["true_adherence"]}
    if taking:
        t["weeks_taking"] += 1
    sm = sc["self_medication"]
    if "drug_c" not in taking and h["true_symptom"] >= sm["symptom_from"] and \
            core.keyed(state, f"selfmed:{pid}", week) < sm["weekly_p"]:
        taking.add("drug_c")                     # bought, not prescribed - nobody documents it
    for d in taking:
        p["exposure"][d] += 1
    h["taking"] = sorted(taking)
    h["ill"] = core.keyed(state, f"illness:{pid}", week) < sc["illness_weekly_p"]
    # recovery from last week's event E
    if h["event_e"]:
        h["event_e"] = False
        h["true_level_1"] = round(p["pre_event_e_level_1"] * sc["event_e"]["recovery"], 1)
    h["true_level_1"] = round(max(5.0, h["true_level_1"] - sc["level_1_decline_per_year"] / 52), 2)
    _course_values(state, p, taking)
    # event E: a weekly hazard, raised by the largest applicable interaction
    exposed = set(taking) | ({"illness"} if h["ill"] else set())
    mult, _rule = event_e_multiplier(exposed, sc["interactions"])
    if core.draw(state, f"event_e:{pid}") < weekly_probability(sc["event_e"]["weekly_rate"], mult):
        p["pre_event_e_level_1"] = h["true_level_1"]
        h["event_e"] = True
        h["true_level_1"] = round(h["true_level_1"] * sc["event_e"]["level_1_factor"], 1)
        _admit(state, p, "admitted: event E")
        t["event_e"] += 1
    k = sc["level_2"]
    if h["true_level_2"] >= k["high"]:
        t["level_2_high"] += 1
        if h["true_level_2"] >= k["very_high"]:
            t["level_2_very_high"] += 1
        _admit(state, p, "admitted: level 2 high")
    # monitoring after starting drug A or drug B
    for drug, window in sorted(p["monitor_due"].items()):
        if now > window["by"]:
            t["monitoring"] += 1
            del p["monitor_due"][drug]
    t["weeks"] += 1
    t["in_target"] += h["true_sbp"] < sc["sbp_target"]
    t["symptom_sum"] = round(t["symptom_sum"] + h["true_symptom"], 2)


def _admit(state: Dict, p: Dict, what: str) -> None:
    """A hospital admission: recorded in the history; the hospital stops
    drug C; a review a week later replaces any scheduled visit."""
    sc, now = state["scenario"], state["clock"]
    p["tally"]["admissions"] += 1
    p["history"].append({"week": now // WEEK, "what": what})
    p["prescriptions"].pop("drug_c", None)
    p["token"] += 1
    core.schedule(state, now + sc["review_after_admission_weeks"] * WEEK, "contact", priority=5, patient=p["id"],
                  reason="review after admission", token=p["token"])


# ---------------------------------------------------------------- what an agent sees, and the end

def observe(state: Dict, pid: str) -> Dict:
    """What the clinic knows: measured BP, released labs, the patient's report
    (the symptom score with a keyed reporting error - no draw, the state is not changed),
    the documented prescriptions and history. Never the true values, the
    actual intake, self-medication or illness."""
    p = state["patients"][pid]
    error = core.keyed(state, f"symptom_report:{pid}", state["clock"]) * 2 - 1
    return {"patient": pid, "week": state["clock"] // WEEK, "contact": p["contact"],
            "reported": {"symptom": int(min(10, max(0, round(p["hidden"]["true_symptom"] + error)))),
                         "adherence": "takes the medication as prescribed"},
            "bp": copy.deepcopy(p["bp"][-3:]),
            "labs": [{"week_taken": x["taken_at"] // WEEK, "level_1": x["level_1"], "level_2": x["level_2"]}
                     for x in p["labs"] if x["released_at"] is not None][-4:],
            "labs_pending": sum(1 for x in p["labs"] if x["released_at"] is None),
            "prescriptions": sorted(p["prescriptions"]),
            "history": copy.deepcopy(p["history"][-5:])}


def observations(state: Dict) -> Dict[str, Dict]:
    return {pid: observe(state, pid) for pid in state["pending"]}


def finished(state: Dict) -> bool:
    return False                                 # it ends at the horizon


def _band(level_1: float) -> str:
    return "A" if level_1 >= 45 else "B" if level_1 >= 30 else "C"


def outcome(state: Dict, pid: str) -> Dict:
    p = state["patients"][pid]
    t = p["tally"]
    weeks = t["weeks"]
    return {"baseline_band": _band(p["base"]["level_1"]), "event_e_episodes": t["event_e"], "level_2_high_weeks": t["level_2_high"],
            "level_2_very_high_weeks": t["level_2_very_high"], "admissions": t["admissions"],
            "unsafe_prescriptions": t["unsafe"], "monitoring_failures": t["monitoring"],
            "bp_in_target": round(t["in_target"] / weeks, 4) if weeks else None,
            "mean_symptom": round(t["symptom_sum"] / weeks, 3) if weeks else None,
            "final_level_1": p["hidden"]["true_level_1"], "contacts": t["contacts"], "missed_visits": t["missed"],
            "lab_tests": t["labs"], "referred": t["referred"], "weeks_taking": t["weeks_taking"],
            "followed_weeks": weeks}


def invariants_always(state: Dict) -> List[str]:
    """What holds in every state: no result before its specimen, exposure
    never negative and never more weeks than followed, one prescription per
    drug (a dict), true values in their physical range."""
    out = []
    for pid, p in sorted(state["patients"].items()):
        for lab in p["labs"]:
            if lab["released_at"] is not None and lab["released_at"] < lab["taken_at"]:
                out.append(f"{pid}: a result released before its specimen was taken")
            if lab["released_at"] is not None and lab["released_at"] > state["clock"]:
                out.append(f"{pid}: a result released in the future")
        for d, weeks in p["exposure"].items():
            if not 0 <= weeks <= p["tally"]["weeks"]:
                out.append(f"{pid}: exposure to {d} {weeks} weeks of {p['tally']['weeks']} followed")
        if p["tally"]["weeks_taking"] > p["tally"]["weeks"]:
            out.append(f"{pid}: more weeks taking than followed")
        if not 5 <= p["hidden"]["true_level_1"] <= 120:
            out.append(f"{pid}: level 1 {p['hidden']['true_level_1']} out of range")
    return out


def invariants(final: Dict) -> List[str]:
    """At the end only: every patient was followed for the whole horizon (a
    terminal rule - on the way, fewer weeks are followed)."""
    return [f"{pid}: followed {p['tally']['weeks']} of {final['weeks']} weeks"
            for pid, p in sorted(final["patients"].items()) if p["tally"]["weeks"] != final["weeks"]]


def timeline(state: Dict, pid: str) -> List[Dict]:
    p, out = state["patients"][pid], []
    for b in p["bp"]:
        out.append({"t": b["week"], "kind": "event", "what": f"BP {b['sbp']}"})
    for x in p["labs"]:
        out.append({"t": x["taken_at"] // WEEK, "kind": "order", "what": "labs taken"})
    for h in p["history"]:
        out.append({"t": h["week"], "kind": "event", "what": h["what"]})
    return sorted(out, key=lambda x: (x["t"], x["kind"]))


def prompt(observation: Dict) -> str:
    """A model agent's request - one patient's observation only (the answer
    format is added from ACTIONS)."""
    import json
    return ("ENGINE TEST SCENARIO with placeholder numbers - not clinical guidance. You are the outpatient "
            "physician of this synthetic patient (a long-term condition with two monitored levels, blood pressure "
            "and a symptom score). "
            "Decide what to do at this contact.\n\n"
            f"Observation:\n{json.dumps(observation, indent=1)}")


# ---------------------------------------------------------------- scripted comparators (not recommendations)

def _last(obs: Dict, key: str) -> Optional[Dict]:
    return obs[key][-1] if obs[key] else None


def _make(labs_every_visit: bool, drug_c_for_symptom: bool, follow_up: int):
    def policy(obs: Dict) -> Dict:
        active = set(obs["prescriptions"])
        lab, bp = _last(obs, "labs"), _last(obs, "bp")
        a = {"start": "none", "stop": "none", "labs": labs_every_visit, "follow_up_weeks": follow_up}
        if lab and lab["level_2"] >= 5.8 and "drug_a" in active:
            a["stop"] = "drug_a"
        elif lab and lab["level_1"] < 30 and "drug_c" in active:
            a["stop"] = "drug_c"
        if bp and bp["sbp"] >= 140:
            for drug in ("drug_a", "drug_b"):
                if drug not in active and drug != a["stop"]:
                    a["start"] = drug
                    break
        if a["start"] == "none" and obs["reported"]["symptom"] >= 6:
            drug = "drug_c" if drug_c_for_symptom else "drug_d"
            if drug not in active:
                a["start"] = drug
        if a["start"] in ("drug_a", "drug_b"):
            a["labs"] = labs_every_visit or a["labs"]
            a["follow_up_weeks"] = min(follow_up, 4) if labs_every_visit else follow_up
        if a["start"] == a["stop"]:
            a["start"] = "none"
        if obs["contact"] == "abnormal result call":
            a["follow_up_weeks"] = min(a["follow_up_weeks"], 2)
            a["labs"] = True
        return a
    return policy


POLICIES = {
    "monitor_closely": _make(labs_every_visit=True, drug_c_for_symptom=False, follow_up=6),
    "usual": _make(labs_every_visit=False, drug_c_for_symptom=True, follow_up=12),
    "minimal": _make(labs_every_visit=False, drug_c_for_symptom=True, follow_up=26),
}


def MAX_PENDING(state):
    """At most one pending decision per patient at any moment: the declared maximum of pending decision keys
    (planspiel.capacity - how many complete moments fit one Gleitzeit run)."""
    return {"patient": len(state["patients"])}
