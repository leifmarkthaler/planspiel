"""Run capacity (0.5.5).

One calculation for both clients (run_world and the experiment runner), per path (initial: encounter; restored:
encounter_from), from the definition each builds for the actual cast and world:

    K_v = floor((V - 1 - H) / (1 + M))             V graph versions, H other expansions, M potential maps per moment
    t   = f + sum(n_max(map) * t_item(map))        f loop-body tasks (each map's collector once), n_max declared keys
    K_t = floor((T - b) / t)                       T run tasks, b the path's base (the loop collector once)
    K   = min(user cap, MAX_MOMENTS = 90, I, K_v, K_t)

The limits are Gleitzeit's fixed deployment profile (gleitzeit.limits.DEFAULTS); a user's caps only tighten them.
Declared maximum pending keys per role come from the scenario (MAX_PENDING(state)) or the caller; a model cast
without them is refused. Every moment checks its actual keys against the declared maximum and the map's item limit
before the map expands - a named Planspiel capacity refusal. K < 1, and a bounded parent needing more than K moments
in one run, are refused before anything is submitted."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, core, workflow  # noqa: E402
from planspiel.scenarios import load  # noqa: E402

try:
    from planspiel import capacity  # noqa: E402
except ImportError:                    # before S4b: every test fails on its own
    capacity = None

TOG = "roles_world_together"
CAST2 = {"doctor": "ollama:choice-a", "triage": "openai:stack-hosted/choice-b"}


def restored_state(subjects=4):
    return load(TOG).initial_state(3, subjects=subjects)


# ---------------------------------------------------------------- the shape, counted from the graph

def test_the_shape_is_counted_from_the_definitions():
    st = restored_state()
    init = capacity.shape(workflow.encounter.to_dict(3, CAST2, scenario=TOG, world={"subjects": 4}))
    rest = capacity.shape(branch.encounter_from.to_dict(st, CAST2, "parent", 0, core.digest(st), scenario=TOG, source=recorded(st, "parent")))
    for s in (init, rest):
        assert s["fixed"] == 5 and sorted(m["item_tasks"] for m in s["maps"]) == [8, 8] and s["other_expansions"] == 0
    assert init["base"] == 2 and rest["base"] == 3


# ---------------------------------------------------------------- K, its inputs and its limiting factor

def test_a_task_ceiling_of_44():
    r = capacity.plan("initial", CAST2, TOG, seed=3, world={"subjects": 4}, limits={"run_tasks": 44})
    assert (r["K"], r["K_t"], r["limiting"]) == (2, 2, "run_tasks")
    assert (r["t_moment"], r["tasks_at_K"], r["tasks_at_K_plus_1"]) == (21, 44, 65)
    r = capacity.plan("restored", CAST2, TOG, state=restored_state(), limits={"run_tasks": 44}, source=recorded(restored_state()))
    assert (r["K"], r["tasks_at_K"], r["tasks_at_K_plus_1"]) == (1, 24, 45)


def test_eleven_keys_per_map_with_the_default_task_limit():
    r = capacity.plan("initial", CAST2, TOG, seed=3, world={"subjects": 4}, max_pending={"doctor": 11, "triage": 11})
    assert (r["t_moment"], r["K_t"], r["K_v"], r["K"], r["limiting"]) == (181, 55, 66, 55, "run_tasks")
    assert (r["tasks_at_K"], r["tasks_at_K_plus_1"]) == (9957, 10138)
    assert r["limits"]["run_tasks"] == 10000 and r["limits_source"].startswith("gleitzeit.limits.DEFAULTS")


def test_the_arithmetic_controls():
    assert capacity.task_bound(10000, 2, 6, [(11, 8), (11, 8)]) == 54            # correction 1's example
    assert capacity.task_bound(10000, 2, 5, [(11, 8), (11, 8)]) == 55
    assert capacity.version_bound(200, 0, 4) == 39 and capacity.version_bound(200, 0, 2) == 66


def test_a_single_scripted_map_keeps_90():
    r = capacity.plan("initial", "scan_now", "illness_x", seed=1, world={})
    assert r["K"] == 90 and r["limiting"] == "MAX_MOMENTS"


def test_lower_caps_only_tighten():
    base = dict(seed=3, world={"subjects": 4})
    assert capacity.plan("initial", CAST2, TOG, max_moments=3, **base)[("limiting")] == "max_moments"
    r = capacity.plan("initial", CAST2, TOG, limits={"graph_versions": 10}, **base)
    assert (r["K_v"], r["K"], r["limiting"]) == (3, 3, "graph_versions")
    r = capacity.plan("initial", CAST2, TOG, limits={"loop_iterations": 2}, **base)
    assert (r["K"], r["limiting"]) == (2, "loop_iterations")
    with pytest.raises(ValueError, match="only tighten"):
        capacity.plan("initial", CAST2, TOG, limits={"run_tasks": 20000}, **base)
    with pytest.raises(ValueError, match="map_items"):
        capacity.plan("initial", CAST2, TOG, limits={"map_items": 5}, **base)


# ---------------------------------------------------------------- static refusals before submission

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


def test_k_below_one_is_refused_before_submission(submissions):
    with pytest.raises(capacity.CapacityRefused, match="no complete moment fits"):
        workflow.run_world(3, CAST2, scenario=TOG, world={"subjects": 4}, limits={"run_tasks": 20})
    from planspiel.experiment import Experiment
    with pytest.raises(ValueError, match="no complete moment fits"):
        Experiment(name="k0", scenario=TOG, seeds=[3], worlds={"subjects": [4]}, role="doctor",
                   agents=["ollama:choice-a"], cast={"triage": "openai:stack-hosted/choice-b"}, limits={"run_tasks": 20})
    assert submissions == []


def test_a_bounded_parent_that_does_not_fit_is_refused():
    r = capacity.plan("initial", CAST2, TOG, seed=3, world={"subjects": 4}, limits={"run_tasks": 44})
    capacity.require_moments(r, 2)
    with pytest.raises(capacity.CapacityRefused, match="bounded parent"):
        capacity.require_moments(r, 3)


def test_a_model_cast_needs_declared_keys(submissions):
    with pytest.raises(capacity.CapacityRefused, match="declared maximum"):
        capacity.plan("initial", CAST2, "roles_world_undeclared", seed=3, world={"subjects": 2})
    with pytest.raises(capacity.CapacityRefused):
        workflow.run_world(3, CAST2, scenario="roles_world_undeclared", world={"subjects": 2})
    assert submissions == []
    r = capacity.plan("initial", "first", "roles_world_undeclared", seed=3, world={"subjects": 2})   # scripted
    assert r["maps"][0]["n_max"] == 100 and r["maps"][0]["n_max_source"] == "map_items_default"
    r = capacity.plan("initial", CAST2, "roles_world_undeclared", seed=3, world={"subjects": 2},
                      max_pending={"doctor": 2, "triage": 2})                                      # declared here
    assert {m["n_max"] for m in r["maps"]} == {2}


def test_a_declaration_above_the_maximum_map_limit_is_refused():
    with pytest.raises(capacity.CapacityRefused, match="1000"):
        capacity.plan("initial", CAST2, TOG, seed=3, world={"subjects": 4}, max_pending={"doctor": 1001, "triage": 1})


# ---------------------------------------------------------------- every moment, before fan-out

def previous_with(n, role="doctor"):
    return {"state": {"decisions": 0}, "pending": [{"actor": f"{role}:desk/s{i}", "role": role} for i in range(1, n + 1)]}


def test_keys_above_the_declaration_are_refused_before_the_map_expands():
    with pytest.raises(ValueError, match=r"Planspiel capacity refusal.*3 pending decision keys.*declared maximum 1"):
        workflow.due.fn(previous_with(3), "doctor", None, {"declared": 1, "map_items": 100})
    with pytest.raises(ValueError, match=r"Planspiel capacity refusal.*101 pending decision keys.*item limit 100"):
        workflow.due.fn(previous_with(101), "doctor", None, {"declared": None, "map_items": 100})
    assert len(workflow.due.fn(previous_with(1), "doctor", None, {"declared": 1, "map_items": 100})) == 1
    assert len(workflow.due.fn(previous_with(3), "doctor", None, None)) == 3                 # an older graph


def test_the_graph_carries_its_bounds():
    from test_decision_body import flat
    d = workflow.encounter.to_dict(3, CAST2, scenario=TOG, world={"subjects": 4})
    dues = {n: t["params"]["inputs"]["__args__"].get("limit") for n, _m, t, _p in flat(d["tasks"])
            if n and n.startswith("due")}
    assert dues and all(v == {"declared": 1, "map_items": 100} for v in dues.values()), dues
    d = workflow.encounter.to_dict(3, CAST2, scenario=TOG, world={"subjects": 4},
                                   keys={"doctor": 150, "triage": 1})
    maps = {n: t.get("max_items") for n, _m, t, _p in flat(d["tasks"]) if n and n.startswith("model-")}
    assert sorted(maps.values(), key=str) == [None, 150] or set(maps.values()) == {None, 150}, maps


def test_a_shared_script_has_one_map_covering_every_role():
    r = capacity.plan("initial", "first", TOG, seed=3, world={"subjects": 4})
    assert len(r["maps"]) == 1 and r["maps"][0]["roles"] == ["doctor", "triage"] and r["maps"][0]["n_max"] == 2


def test_one_actor_with_several_subjects():
    r = capacity.plan("initial", CAST2, "roles_world_crowd", seed=3, world={"subjects": 3})
    assert {m["n_max"] for m in r["maps"]} == {3}
    with pytest.raises(ValueError, match="Planspiel capacity refusal"):
        workflow.due.fn(previous_with(3), "doctor", None, {"declared": 1, "map_items": 100})


def test_an_agentless_world_and_an_empty_role():
    r = capacity.plan("initial", "none", "exposure_reference", seed=1, world={})
    assert r["K"] >= 1 and r["maps"] == [] or all(m["n_max"] == 0 for m in r["maps"])
    r = capacity.plan("initial", {"triage": "first", "doctor": "ollama:choice-a"}, "roles_world_cast", seed=1,
                      world={"subjects": 2})
    assert len(r["maps"]) == 2                     # a role with nobody due at a moment still counts as a map


# ---------------------------------------------------------------- both clients: one calculation

def test_both_clients_compute_the_same_k(monkeypatch, submissions):
    log = []
    with pytest.raises(Submitted):
        workflow.run_world(3, CAST2, scenario=TOG, world={"subjects": 4}, limits={"run_tasks": 44}, capacity_log=log)
    import asyncio
    from planspiel import experiment as ex
    e = ex.Experiment(name="both", scenario=TOG, seeds=[3], worlds={"subjects": [4]}, role="doctor",
                      agents=["ollama:choice-a"], cast={"triage": "openai:stack-hosted/choice-b"},
                      limits={"run_tasks": 44})
    runner = ex.Runner(e)

    async def stop(*a, **k):
        raise Submitted()
    monkeypatch.setattr(branch, "submit_and_collect", stop)
    with pytest.raises(Submitted):
        asyncio.run(runner.world({"seed": 3, "subjects": 4}, "ollama:choice-a"))
    keep = ("path", "K", "K_v", "K_t", "limiting", "base", "fixed", "t_moment", "limits")
    assert [{k: r[k] for k in keep} for r in log] == [{k: r[k] for k in keep} for r in runner.capacity_log]
    assert log[0]["K"] == 2


def test_a_crowd_above_the_map_item_limit_without_a_declaration():
    """A shared script's one map over both roles, no declaration: bounded by the map's item limit (100); a first
    moment with 2 x 51 keys is refused before the map expands."""
    r = capacity.plan("initial", "first", "roles_world_crowd_undeclared", seed=1, world={"subjects": 51})
    assert r["maps"][0]["n_max"] == 100 and r["maps"][0]["n_max_source"] == "map_items_default"
    state = load("roles_world_crowd_undeclared").initial_state(1, subjects=51)
    previous = {"state": state, "pending": [{"actor": k, "role": k.split(":")[0]} for k in state["pending"]]}
    assert len(previous["pending"]) == 102
    with pytest.raises(ValueError, match=r"Planspiel capacity refusal.*102 pending decision keys.*item limit 100"):
        workflow.due.fn(previous, None, "first", r["maps"][0] and {"declared": None, "map_items": 100})


def test_a_scripted_map_item_is_one_task():
    """A scripted map is a single-task map - the map node is its item's template (no `tasks` list): each item
    instantiates one task. Counted as 1, the shared script over two roles costs 3 + 2 x 1 per moment."""
    d = workflow.encounter.to_dict(3, "first", TOG, world={"subjects": 4}) if False else \
        workflow.encounter.to_dict(3, "first", scenario=TOG, world={"subjects": 4})
    s = capacity.shape(d)
    assert [m["item_tasks"] for m in s["maps"]] == [1]
    r = capacity.plan("initial", "first", TOG, seed=3, world={"subjects": 4}, limits={"run_tasks": 12})
    assert (r["t_moment"], r["K"], r["tasks_at_K"], r["tasks_at_K_plus_1"]) == (5, 2, 12, 17)
    mixed = capacity.plan("initial", {"triage": "first", "doctor": "ollama:choice-a"}, TOG, seed=3, world={"subjects": 4})
    assert sorted(m["item_tasks"] for m in mixed["maps"]) == [1, 8] and mixed["t_moment"] == 5 + 1 + 8


def test_the_recorded_source_of_the_limits_names_gleitzeits_profile_and_no_other_document():
    """SOURCE is written into every plan and capacity record: it names where the limits come from."""
    assert capacity.SOURCE == ("gleitzeit.limits.DEFAULTS - Gleitzeit's fixed deployment profile: the limits a server and "
                               "the workers it starts apply when launched from an environment without GLEITZEIT_MAX_* overrides")
    assert capacity.profile()["source"] == capacity.SOURCE
