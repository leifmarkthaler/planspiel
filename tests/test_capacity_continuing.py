"""Both paths before any inference (0.5.5, S4b correction, item 1). A world allowed to continue (more than one run:
not max_runs 1, not a preview, not finished at its start) must fit a restored moment as well as an initial one -
the restored path's own constructed shape and the world's conservative declarations - or it is refused before
anything is submitted. Each continuation is still recalculated for its real checkpoint."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
import roles_world  # noqa: E402
from planspiel import capacity, workflow  # noqa: E402

TOG = "roles_world_together"
CAST2 = {"doctor": "ollama:choice-a", "triage": "openai:stack-hosted/choice-b"}
TRIAGE = {"triage": "ollama:triage-urgent", "doctor": "ollama:act-discharge"}
ONE_PATIENT = {"patients": 1, "spacing_min": 0, "doctors": 1}


class Submitted(Exception):
    pass


@pytest.fixture
def submissions(monkeypatch):
    seen = []

    async def submit(self, definition, *a, **k):
        seen.append(definition)
        raise Submitted()
    from gleitzeit.client import GleitzeitClient
    monkeypatch.setattr(GleitzeitClient, "submit_workflow", submit)
    return seen


def plan_world(T, continues, **kw):
    return capacity.plan_world(CAST2, TOG, seed=3, world={"subjects": 2}, limits={"run_tasks": T},
                               continues=continues, **kw)


def test_t22_fits_no_moment():
    for continues in (False, True):
        with pytest.raises(capacity.CapacityRefused, match="no complete moment fits"):
            plan_world(22, continues)


def test_t23_fits_an_initial_moment_but_no_restored_one():
    r = plan_world(23, False)
    assert (r["K"], r["tasks_at_K"]) == (1, 23) and r["restored_check"]["reason"].startswith("single run")
    with pytest.raises(capacity.CapacityRefused, match=r"restored path.*K = 0.*24 tasks"):
        plan_world(23, True)


def test_t24_fits_both():
    r = plan_world(24, True)
    assert (r["K"], r["restored_check"]["K"], r["restored_check"]["tasks_at_K"]) == (1, 1, 24)


def test_the_t44_boundary_is_kept():
    r = capacity.plan_world(CAST2, TOG, seed=3, world={"subjects": 4}, limits={"run_tasks": 44}, continues=True)
    assert (r["K"], r["restored_check"]["K"]) == (2, 1)


def test_run_world_refuses_an_impossible_continuation_before_submission(submissions):
    with pytest.raises(capacity.CapacityRefused, match="restored path"):
        workflow.run_world(3, CAST2, scenario=TOG, world={"subjects": 2}, limits={"run_tasks": 23})
    assert submissions == []
    with pytest.raises(Submitted):                        # a single-run world: intentional, allowed
        workflow.run_world(3, CAST2, scenario=TOG, world={"subjects": 2}, limits={"run_tasks": 23}, max_runs=1)


def test_the_packaged_triage_case_with_one_patient(submissions):
    with pytest.raises(capacity.CapacityRefused, match="restored path"):
        workflow.run_world(0, TRIAGE, scenario="triage_desk", world=ONE_PATIENT, limits={"run_tasks": 23})
    assert submissions == []
    for kw in ({"limits": {"run_tasks": 23}, "max_runs": 1}, {"limits": {"run_tasks": 24}}):
        with pytest.raises(Submitted):
            workflow.run_world(0, TRIAGE, scenario="triage_desk", world=ONE_PATIENT, **kw)


def test_experiments_check_both_paths_unless_single_run():
    from planspiel.experiment import Experiment
    base = dict(name="c", scenario=TOG, seeds=[3], worlds={"subjects": [2]}, role="doctor",
                agents=["ollama:choice-a"], cast={"triage": "openai:stack-hosted/choice-b"}, limits={"run_tasks": 23})
    with pytest.raises(ValueError, match="restored path"):
        Experiment(**base)
    Experiment(**base, max_runs=1)
    Experiment(**base, preview=True, max_moments=30)        # a preview: one run, at most 30 moments


def test_a_world_finished_at_its_start_is_not_continued():
    m = roles_world.build("rw_finished", ["triage", "doctor"], "subject", together=True)
    real = m.initial_state

    def finished(seed, subjects=2):
        s = real(seed, subjects)
        s["done"] = True
        return s
    m.initial_state = finished
    r = capacity.plan_world(CAST2, "rw_finished", seed=3, world={"subjects": 2}, limits={"run_tasks": 23},
                            continues=True)
    assert r["restored_check"]["reason"].startswith("finished")
