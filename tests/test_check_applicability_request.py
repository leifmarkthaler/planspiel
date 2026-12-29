"""Whether a check of branches applies is decided from what the experiment requested, never from the pairs that
happen to exist. A kind of branch that was requested and has no pair is "not executed" (it applies; nothing ran),
which fails the experiment; only a kind that was not requested is "not applicable"."""
from planspiel.experiment import evaluate
from planspiel.scenarios import load

ENGINE = load("illness_x")


def statuses(requested, pairs=()):
    ev = evaluate([], list(pairs), ENGINE, True, {}, {}, requested=requested)
    return {c["id"]: c for c in ev["checks"]}


def test_switches_requested_and_none_placed_is_not_executed():
    got = statuses({"switches": True, "interventions": False})
    assert got["e2_converges"]["status"] == "not executed"
    assert got["e2_intervention_applied"]["status"] == "not applicable"
    assert got["e2_intervention_applied"]["reason"] == "no intervention was requested"


def test_interventions_requested_and_none_placed_is_not_executed():
    got = statuses({"switches": False, "interventions": True})
    assert got["e2_intervention_applied"]["status"] == "not executed"
    assert got["e2_converges"]["status"] == "not applicable"
    assert got["e2_converges"]["reason"] == "no policy switch was requested"


def test_both_requested_and_none_placed_are_both_not_executed():
    got = statuses({"switches": True, "interventions": True})
    assert got["e2_converges"]["status"] == got["e2_intervention_applied"]["status"] == "not executed"


def test_a_call_that_does_not_say_what_was_requested_assumes_nothing():
    got = {c["id"]: c for c in evaluate([], [], ENGINE, True, {}, {})["checks"]}
    assert got["e2_converges"]["status"] == got["e2_intervention_applied"]["status"] == "not executed"


def test_without_branching_nothing_was_requested():
    got = {c["id"]: c for c in evaluate([], [], ENGINE, False, {}, {})["checks"]}
    assert got["e2_converges"]["status"] == got["e2_intervention_applied"]["status"] == "not applicable"
    assert "no branches" in got["e2_converges"]["reason"]


def test_the_runner_passes_the_request_of_the_experiment_file():
    from planspiel.experiment import Experiment, requested_branches
    base = {"name": "x", "scenario": "illness_x", "seeds": [1], "agents": ["scan_now", "no_scan"]}
    assert requested_branches(Experiment.model_validate(base)) == {"switches": False, "interventions": False}
    switched = Experiment.model_validate({**base, "branching": {"of_agents": ["scan_now"]}})
    assert requested_branches(switched) == {"switches": True, "interventions": False}


def test_the_explanation_of_few_seeds_types_no_validated_threshold():
    from planspiel import explain
    title, text, _ = explain.BLOCKS["few_seeds"]
    assert "30 seeds" not in text and "100 for rare" not in text
    assert "table of tested conditions" in text
