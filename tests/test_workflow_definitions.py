"""The Gleitzeit layer can be defined: every @gz.task and @gz.workflow of the
workflow modules passes Gleitzeit's definition checks (a task only uses its
arguments and imported modules) - without a server."""


def test_the_workflow_modules_import():
    import planspiel.branch  # noqa: F401
    import planspiel.experiment  # noqa: F401
    import planspiel.workflow  # noqa: F401
    import planspiel.dataset  # noqa: F401


# ---------------------------------------------------------------- the tasks' bodies, without a server

import pytest  # noqa: E402

from planspiel import core  # noqa: E402
from planspiel.scenarios import spondylodiscitis as engine  # noqa: E402
from planspiel.scenarios.spondylodiscitis_policies import POLICIES  # noqa: E402


def _ended():
    final, _ = core.run(engine.initial_state(4), POLICIES["mri_now"], engine)
    assert final["done"]
    return final


def test_a_world_over_at_its_start_is_admitted_as_over(monkeypatch):
    """admit used to say done=False whatever the state - the loop then ran an
    iteration whose advance failed ("the world has ended")."""
    from planspiel.workflow import admit, advance, records_of
    final = _ended()
    monkeypatch.setattr(engine, "initial_state", lambda seed, **world: final)
    start = admit.fn(4, "spondylodiscitis", {})
    assert start["done"] is True and start["pending"] == []
    # a loop checks `until` after its first iteration: that iteration changes nothing, records nothing
    after = advance.fn(start, [])
    assert after["done"] is True and after["record"] is None and after["state"] == final
    assert records_of({"advance#1": after}) == []


def test_a_continuation_starts_only_from_the_state_its_lineage_names():
    from planspiel.branch import lineage, resume
    state = core.run(engine.initial_state(4), POLICIES["mri_now"], engine, max_decisions=2)[0]
    good = lineage.fn("wf-1", state["decisions"], core.digest(state), "mri_now")
    assert resume.fn(state, good)["state"] == state
    with pytest.raises(ValueError, match="hash"):
        resume.fn(state, {**good, "checkpoint_hash": "sha256:0"})
    with pytest.raises(ValueError, match="after decision"):
        resume.fn(state, {**good, "after_decision": state["decisions"] + 1})
