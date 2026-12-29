"""Worlds whose units are not patients: subjects() and the scenario's own end reason."""

import types

import spread_reference as ref
from planspiel import core
from planspiel.experiment import outcomes
from planspiel.scenarios import illness_y, subjects
from planspiel.stats import pairs


def shift(base=illness_y):
    """illness_y reporting per 'case' (its patients, renamed in the report)
    and ending with its own reason."""
    m = types.ModuleType("shift")
    m.__dict__.update({k: v for k, v in vars(base).items() if not k.startswith("__")})
    m.subjects = lambda state: [f"case-{pid}" for pid in state["patients"]]
    m.outcome = lambda state, subject: base.outcome(state, subject.removeprefix("case-"))
    m.finished = lambda state: base.finished(state) and "every case closed"
    return m


def test_the_default_subjects_are_the_patients():
    s = illness_y.initial_state(1, patients=3, spacing_min=0)
    assert subjects(illness_y, s) == ["p1", "p2", "p3"]


def test_a_scenarios_own_subjects_and_end_reason():
    sc = shift()
    final, _ = core.run(sc.initial_state(4, patients=2, spacing_min=0), illness_y.POLICIES["scan_all"], sc)
    assert final["end"] == "every case closed"
    assert subjects(sc, final) == ["case-p1", "case-p2"]
    row = ref.recorded({"method": "original", "ok": True, "agent": "scan_all", "config": {"seed": 4}, "start": None,
                        "steps": [{"state": final}]})
    table = outcomes([row], sc)
    assert table and all(t["patients"] == 2 for t in table)
    assert set(k[2] for k in pairs([row], sc, "scan_all", "scan_all", "missed")) == {"case-p1", "case-p2"}


def test_true_keeps_the_old_end_reason():
    final, _ = core.run(illness_y.initial_state(4), illness_y.POLICIES["scan_all"], illness_y)
    assert final["end"] in ("all patients discharged", "horizon", "no more events")
