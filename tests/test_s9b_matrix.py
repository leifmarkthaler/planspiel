"""S9b: the cast matrix in one world (reference world roles_world_matrix) - two model roles on the two routes (a local
Ollama model and an OpenAI-compatible endpoint alias), one selector with different settings per role, a scripted role
beside them, a role nobody needs (its map is empty at every moment) and a role whose 0.5.4 map name would be invalid,
as a scripted and as a model role. The graph each builds, and the decisions as the kernel applies them: replies in
reverse order, identical answers from two roles, one rejection; each actor's decision kept apart from decision to
record, and the names the same in an initial and a restored world. The live runs of the same matrix are the
acquisition's."""
import copy
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))

from sources import recorded  # noqa: E402
from planspiel import branch, core, names, workflow  # noqa: E402
from planspiel.scenarios import deciding, load  # noqa: E402

SCENARIO = "roles_world_matrix"
M = load(SCENARIO)
LOCAL = "ollama:qwen3:4b"
HOSTED = "openai:stack-hosted/m1"
SECOND = "openai:stack-hosted-2/m1"
OPTIONS = {"roles": {"local": {"seed": 1}, "idle": {"seed": 3}, "hosted": {"max_tokens": 64}}}
RED = names.tok("red.team")


def cast(red="second", hosted=HOSTED):
    return {"local": LOCAL, "hosted": hosted, "desk": "first", "red.team": red, "idle": LOCAL}


def tasks(definition):
    """{name: task} for every task of the definition, the loop's and the map bodies' included."""
    out = {}

    def walk(ts):
        for t in ts:
            out[t["name"]] = t
            if isinstance(t.get("tasks"), list):
                walk(t["tasks"])
            if isinstance(t.get("loop"), dict):
                walk(t["loop"]["tasks"])
            body = t.get("body")
            walk(body.get("tasks", []) if isinstance(body, dict) else body or [])
    walk(definition["tasks"])
    return out


def args(task):
    params = task.get("params") or {}
    return (params.get("inputs") or {}).get("__args__", params)


def build(c, **k):
    return tasks(workflow.encounter.to_dict(1, c, scenario=SCENARIO, world={"subjects": 1}, options=OPTIONS, **k))


# ---- the graph ---------------------------------------------------------------------------------------------------------

def test_every_role_of_the_matrix_decides():
    assert deciding(M) == ["local", "hosted", "desk", "red.team", "idle"]


@pytest.mark.parametrize("red", ["second", LOCAL])
def test_one_map_per_role_named_by_its_token_every_name_valid_and_distinct(red):
    t = build(cast(red))
    model_red = red == LOCAL
    want = {"decide_desk", f"model-{names.tok('local')}", f"model-{names.tok('hosted')}", f"model-{names.tok('idle')}",
            f"model-{RED}" if model_red else f"scripted-{RED}"}
    maps = {n for n, task in t.items() if task.get("map")}
    assert maps == want
    assert all(names.GLEITZEIT_NAME.match(n) for n in t)
    assert not any(n.startswith("decide_red") for n in t)          # the 0.5.4 name, invalid here, is never built
    assert {args(t[f"due-{names.tok(r)}"])["role"] for r in deciding(M)} == set(deciding(M))


def test_one_selector_sends_each_roles_own_settings_and_the_hosted_route_its_own():
    t = build(cast())
    local, idle = args(t[f"agent-{names.tok('local')}_request"]), args(t[f"agent-{names.tok('idle')}_request"])
    assert local["model"] == idle["model"] == LOCAL
    assert (local["options"]["seed"], idle["options"]["seed"]) == (1, 3)
    hosted = args(t[f"agent-{names.tok('hosted')}_model"])
    assert (hosted["endpoint"], hosted["model"]) == ("stack-hosted", "m1")
    assert args(t[f"agent-{names.tok('hosted')}_request"])["options"] == {"max_tokens": 64}
    assert t[f"agent-{names.tok('hosted')}_model"]["type"] == "openai"
    assert t[f"agent-{names.tok('local')}_model"]["type"] == "ollama"


def test_the_role_nobody_needs_is_declared_with_no_pending_key():
    assert args(build(cast())[f"due-{names.tok('idle')}"])["limit"]["declared"] == 0
    state = M.initial_state(1, subjects=2)
    assert not [k for k in state["pending"] if core.who(k, M)["role"] == "idle"]


def test_a_second_alias_changes_only_the_endpoint_the_hosted_task_names():
    first, second = build(cast()), build(cast(hosted=SECOND))
    assert set(first) == set(second)
    h = names.tok("hosted")
    leaves = {n for n in first if not first[n].get("tasks") and not first[n].get("loop")}
    differ = {n for n in leaves if json.dumps(first[n], sort_keys=True) != json.dumps(second[n], sort_keys=True)}
    assert differ <= {f"due-{h}", f"agent-{h}_request", f"agent-{h}_model", f"bind-{h}"}
    assert args(second[f"agent-{h}_model"])["endpoint"] == "stack-hosted-2"


def test_a_restored_world_builds_the_same_names():
    state = M.initial_state(1, subjects=2)
    state, _, _ = core.step(state, {k: {"choice": "a"} for k in state["pending"]}, M)
    restored = tasks(branch.encounter_from.to_dict(state, cast(), "p", 1, core.digest(state), scenario=SCENARIO,
                                                   options=OPTIONS, source=recorded(state, "p")))
    initial = build(cast())
    assert {n for n in restored if n not in ("lineage", "resume")} >= {n for n in initial if n != "admit"}


# ---- the decisions as the kernel applies them ---------------------------------------------------------------------------

def first_moment():
    state = M.initial_state(1, subjects=1)
    assert sorted(core.who(k, M)["role"] for k in state["pending"]) == ["desk", "hosted", "local", "red.team"]
    return state


def test_replies_in_reverse_order_give_the_same_world_and_record():
    state = first_moment()
    answers = {k: {"choice": "a" if i % 2 else "b"} for i, k in enumerate(state["pending"])}
    a = core.step(copy.deepcopy(state), dict(answers), M)
    b = core.step(copy.deepcopy(state), dict(reversed(list(answers.items()))), M)
    assert core.digest(a[0]) == core.digest(b[0]) and core.canonical(a[2]) == core.canonical(b[2])


def test_identical_answers_stay_each_actors_own():
    state = first_moment()
    by_role = {core.who(k, M)["role"]: k for k in state["pending"]}
    _, _, rec = core.step(copy.deepcopy(state), {k: {"choice": "a"} for k in state["pending"]}, M)
    assert by_role["local"] != by_role["hosted"]
    assert rec["applied_actions"][by_role["local"]] == rec["applied_actions"][by_role["hosted"]] == {"choice": "a"}
    assert set(rec["applied_actions"]) == set(state["pending"])


def test_one_rejection_is_recorded_for_its_actor_alone():
    state = first_moment()
    by_role = {core.who(k, M)["role"]: k for k in state["pending"]}
    answers = {k: {"choice": "a"} for k in state["pending"]}
    answers[by_role["hosted"]] = {"choice": "c"}
    final, _, rec = core.step(copy.deepcopy(state), answers, M)
    assert set(rec["invalid_actions"]) == {by_role["hosted"]}
    assert rec["proposed_actions"][by_role["hosted"]] == {"choice": "c"}
    assert final["patients"]["s1"]["choices"] == {"local": "a", "hosted": "none", "desk": "a", "red.team": "a"}


def test_two_active_roles_on_one_selector_send_their_own_settings_in_the_same_moment():
    """local and red.team, both due at every moment, one selector, distinct seeds - beside the idle role's own."""
    options = {"roles": {**OPTIONS["roles"], "red.team": {"seed": 2}}}
    t = tasks(workflow.encounter.to_dict(1, cast(LOCAL), scenario=SCENARIO, world={"subjects": 1}, options=options))
    seeds = {r: args(t[f"agent-{names.tok(r)}_request"])["options"]["seed"] for r in ("local", "red.team", "idle")}
    assert seeds == {"local": 1, "red.team": 2, "idle": 3}
    assert {args(t[f"agent-{names.tok(r)}_request"])["model"] for r in ("local", "red.team", "idle")} == {LOCAL}
    state = M.initial_state(1, subjects=1)
    assert {"local", "red.team"} <= {core.who(k, M)["role"] for k in state["pending"]}
