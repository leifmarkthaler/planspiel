"""Worlds whose units are not patients: subjects() and the scenario's own end reason."""

import types

from planspiel import core
from planspiel.experiment import outcomes
from planspiel.scenarios import cauda_equina, subjects
from planspiel.stats import pairs


def shift(base=cauda_equina):
    """cauda_equina reporting per 'case' (its patients, renamed in the report)
    and ending with its own reason."""
    m = types.ModuleType("shift")
    m.__dict__.update({k: v for k, v in vars(base).items() if not k.startswith("__")})
    m.subjects = lambda state: [f"case-{pid}" for pid in state["patients"]]
    m.outcome = lambda state, subject: base.outcome(state, subject.removeprefix("case-"))
    m.finished = lambda state: base.finished(state) and "every case closed"
    return m


def test_the_default_subjects_are_the_patients():
    s = cauda_equina.initial_state(1, patients=3, spacing_min=0)
    assert subjects(cauda_equina, s) == ["p1", "p2", "p3"]


def test_a_scenarios_own_subjects_and_end_reason():
    sc = shift()
    final, _ = core.run(sc.initial_state(4, patients=2, spacing_min=0), cauda_equina.POLICIES["mri_all"], sc)
    assert final["end"] == "every case closed"
    assert subjects(sc, final) == ["case-p1", "case-p2"]
    row = {"method": "original", "ok": True, "agent": "mri_all", "config": {"seed": 4}, "start": None,
           "steps": [{"state": final}]}
    table = outcomes([row], sc)
    assert table and all(t["patients"] == 2 for t in table)
    assert set(k[2] for k in pairs([row], sc, "mri_all", "mri_all", "missed")) == {"case-p1", "case-p2"}


def test_true_keeps_the_old_end_reason():
    final, _ = core.run(cauda_equina.initial_state(4), cauda_equina.POLICIES["mri_all"], cauda_equina)
    assert final["end"] in ("all patients discharged", "horizon", "no more events")
