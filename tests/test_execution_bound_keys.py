"""The execution bound from declared keys (0.5.5, S4b correction, item 3). Per job, per run, per moment: the declared
maximum pending decision keys of every deciding role (MAX_PENDING of that configuration's own initial state, or
max_pending) for logical decisions, and of every role a model decides for provider requests - fixed model roles,
branches, interventions and reruns alike. A scripted role without a declaration is bounded by its map's item limit;
a number that cannot be justified is "unknown", with the reason. Metadata requests are not inference requests."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
from planspiel.experiment import Experiment, execution_bound  # noqa: E402


def test_two_reviewers_of_one_role():
    e = Experiment(name="b", scenario="audit_team", seeds=[3], worlds={"patients": [1]}, agents=["ollama:choice-a"],
                   limits={"run_tasks": 21}, max_runs=1, max_moments=1)
    b = execution_bound(e)
    assert (b["logical_decisions_at_most"], b["model_decisions_at_most"]) == (2, 2)


def test_seed_dependent_bounds_add_up():
    e = Experiment(name="b", scenario="audit_team", seeds=[2, 3], worlds={"patients": [1]},
                   agents=["ollama:choice-a"], max_runs=1, max_moments=1)
    b = execution_bound(e)
    assert (b["logical_decisions_at_most"], b["model_decisions_at_most"]) == (3, 3)


def test_a_fixed_model_role_in_every_job_branches_and_reruns():
    e = Experiment(name="b", scenario="roles_world_together", seeds=[1], worlds={"subjects": [2]}, role="doctor",
                   agents=["first", "second"], cast={"triage": "ollama:choice-a"},
                   branching={"of_agents": ["first"], "depths": [0.5], "alternatives": ["second"]},
                   max_runs=1, max_moments=2)
    b = execution_bound(e)
    jobs = sum(b["jobs"].values())
    assert jobs == 6                                           # 2 originals, 2 branch replays, 2 full reruns
    assert b["logical_decisions_at_most"] == jobs * 1 * 2 * 2  # runs x moments x (triage 1 + doctor 1 keys)
    assert b["model_decisions_at_most"] == jobs * 1 * 2 * 1    # only triage is a model


def test_an_undeclared_scripted_map_is_bounded_by_its_item_limit():
    e = Experiment(name="b", scenario="roles_world_undeclared", seeds=[1], worlds={"subjects": [2]}, role="doctor",
                   agents=["first"], cast={"triage": "first"}, max_runs=1, max_moments=1)
    b = execution_bound(e)
    assert b["logical_decisions_at_most"] == 2 * 100 and b["provider_requests_at_most"] == 0   # two scripted maps
    assert any("item limit" in x for x in b["basis"])


def test_metadata_requests_are_counted_apart():
    e = Experiment(name="b", scenario="audit_team", seeds=[3], worlds={"patients": [1]}, agents=["ollama:choice-a"],
                   max_runs=1, max_moments=1)
    assert execution_bound(e)["metadata_requests"].startswith("not bounded")


def test_the_built_ins_keep_their_bound():
    e = Experiment(name="b", scenario="illness_x", seeds=[1, 2], worlds={"patients": [3]},
                   agents=["scan_now", "ollama:m"])
    b = execution_bound(e)
    per_job = e.max_runs * e.max_moments * 3                   # one key per patient, one role
    assert b["logical_decisions_at_most"] == 4 * per_job and b["model_decisions_at_most"] == 2 * per_job
