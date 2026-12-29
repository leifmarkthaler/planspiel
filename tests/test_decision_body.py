"""The model decision body (0.5.5): every fresh model decision through Gleitzeit's public gz.model_decision, in the
shared `course` of initial and restored worlds, with explicit stable names per role.

Per moment and role (names: planspiel.names):

    due / due-<tok>                     the role's due items (single-role worlds keep `due`)
    decide / decide_<role>              a scripted role's map - the 0.5.4 name where it is valid for Gleitzeit,
    scripted-<tok>                      else the encoded family
    model-<tok>                         a model role's map; per item:
        prompt-<tok>                    the scenario's prompt
        form-<tok>                      the item's actual answer form (declared, or legacy-actions/1)
        agent-<tok>_request/_model/_read/_check, agent-<tok>     gz.model_decision (strict-v1, require)
        bind-<tok>                      Gleitzeit's status decides: the proposal, or null for a rejection - the
                                        whole decision kept beside it
    advance                             the engine

Only the graph and the Planspiel tasks' own functions are checked here, offline; the live parity with standalone
Gleitzeit, the providers' requests and the readings are observed on an isolated stack (the AC2 evidence).
Adjudication of a null, settings precedence, capacity and provenance fields are tested in their own files."""
import json
import re
import sys

import pytest

sys.path.insert(0, __file__.rsplit("/", 1)[0] + "/reference")
import roles_world  # noqa: E402

from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, core, workflow  # noqa: E402

OLLAMA, HOSTED = "ollama:qwen3:4b", "openai:stack-hosted/syn"
VALID = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]*$")        # Gleitzeit's task-name rule (core/naming.py)
STEPS = ("_request", "_model", "_read", "_check", "")


def flat(tasks, out=None, parent=None):
    """[(name, method, task, parent map name)] of a definition, loops and maps unfolded."""
    out = [] if out is None else out
    for t in tasks:
        out.append((t.get("name"), t.get("method") or t.get("type"), t, parent))
        if isinstance(t.get("loop"), dict):
            flat(t["loop"].get("tasks", []), out, parent)
        if isinstance(t.get("tasks"), list):
            flat(t["tasks"], out, t.get("name"))
    return out


def body(definition, map_name):
    return [(n, m, t) for n, m, t, p in flat(definition["tasks"]) if p == map_name]


def names(definition):
    return [n for n, *_ in flat(definition["tasks"])]


def tok(role):
    raw = role if re.fullmatch(r"[A-Za-z0-9_]+", role) else role.encode().hex()
    return ("s" if raw == role else "h") + str(len(raw)) + "-" + raw


# ---------------------------------------------------------------- the body is Gleitzeit's operation

@pytest.mark.parametrize("selector,method", [(OLLAMA, "ollama/generate"), (HOSTED, "openai/chat")])
def test_the_model_map_body_is_gz_model_decision(selector, method):
    d = workflow.encounter.to_dict(7, selector, scenario="illness_y")
    t = tok("patient")
    got = body(d, f"model-{t}")
    assert [n for n, *_ in got] == [f"prompt-{t}", f"form-{t}"] + [f"agent-{t}{s}" for s in STEPS] + [f"bind-{t}"]
    methods = {n: m for n, m, _ in got}
    assert [methods[f"agent-{t}{s}"] for s in STEPS] == ["json/model_request", method, "json/read", "json/validate",
                                                           "json/decision"]
    request = next(task for n, _, task in got if n == f"agent-{t}_request")["params"]
    assert request["model"] == selector and request["constraints"] == "require"
    read = next(task for n, _, task in got if n == f"agent-{t}_read")["params"]
    assert read["reader"] == "strict-v1"
    if selector == OLLAMA:
        assert request["options"] == {"think": False}             # Ollama's explicit default
    else:
        assert "think" not in json.dumps(request["options"])
        model = next(task for n, _, task in got if n == f"agent-{t}_model")["params"]
        assert model["endpoint"] == "stack-hosted" and model["model"] == "syn"


def test_no_other_model_task_and_no_0_5_4_reader():
    text = json.dumps(workflow.encounter.to_dict(7, OLLAMA, scenario="illness_y"))
    assert "read_action" not in text and "parse_action" not in text
    models = [n for n, m, *_ in flat(workflow.encounter.to_dict(7, OLLAMA, scenario="illness_y")["tasks"])
              if m in ("ollama/generate", "openai/chat")]
    assert models == [f"agent-{tok('patient')}_model"]
    assert not hasattr(workflow, "read_action")                   # the 0.5.4 decision form is gone


def test_a_user_think_setting_is_kept():
    d = workflow.encounter.to_dict(7, OLLAMA, options={"think": True, "temperature": 0}, scenario="illness_y")
    request = next(t for n, _, t, _p in flat(d["tasks"]) if n == f"agent-{tok('patient')}_request")
    assert request["params"]["options"] == {"think": True, "temperature": 0}


def test_initial_and_restored_worlds_share_the_decision_body():
    start = workflow.admit.fn(7, "illness_y", {}, None)
    initial = workflow.encounter.to_dict(7, OLLAMA, scenario="illness_y")
    restored = branch.encounter_from.to_dict(start["state"], OLLAMA, "parent", 0, core.digest(start["state"]),
                                             scenario="illness_y", source=recorded(start["state"], "parent"))

    def course(d):
        loop = next(t for t in d["tasks"] if isinstance(t.get("loop"), dict))
        return json.dumps(loop["loop"]["tasks"], sort_keys=True)
    assert course(initial) == course(restored)


# ---------------------------------------------------------------- names

def test_suffix_like_roles_do_not_collide():
    cast = {"red": OLLAMA, "red_model": OLLAMA, "red_request": HOSTED}
    d = workflow.encounter.to_dict(1, cast, scenario="roles_world_suffix")
    all_names = names(d)
    assert len(all_names) == len(set(all_names)) and all(VALID.fullmatch(n) for n in all_names if n)
    for role in cast:
        t = tok(role)
        assert f"model-{t}" in all_names and f"agent-{t}_request" in all_names and f"due-{t}" in all_names
    assert "agent-s3-red_request" in all_names and "agent-s11-red_request" in all_names


def test_inserting_an_earlier_role_changes_no_name_of_a_later_one():
    roles_world.build("roles_world_only_red", ["red"], "subject")
    roles_world.build("roles_world_blue_red", ["blue", "red"], "subject")
    one = names(workflow.encounter.to_dict(1, {"red": OLLAMA}, scenario="roles_world_only_red"))
    two = names(workflow.encounter.to_dict(1, {"blue": "first", "red": OLLAMA}, scenario="roles_world_blue_red"))
    red = [n for n in one if n and "red" in n]
    assert red and set(red) <= set(two)


@pytest.mark.parametrize("role,scripted", [
    ("red-team", "decide_red-team"),                     # a valid 0.5.4 name with a hyphen: kept
    ("red.team", f"scripted-{tok('red.team')}"),         # invalid for Gleitzeit: the encoded family
    ("red team", f"scripted-{tok('red team')}"),
    ("rôle", f"scripted-{tok('rôle')}"),
    ("急诊", f"scripted-{tok('急诊')}"),
])
def test_one_rule_for_every_role_scripted_and_model(role, scripted):
    others = [r for r in ["red-team", "red.team", "red team", "rôle", "急诊"] if r != role]
    as_script = workflow.encounter.to_dict(1, {role: "first", **{r: "first" for r in others}},
                                           scenario="roles_world_names")
    as_model = workflow.encounter.to_dict(1, {role: OLLAMA, **{r: "first" for r in others}},
                                          scenario="roles_world_names")
    assert scripted in names(as_script)
    t = tok(role)
    assert f"model-{t}" in names(as_model) and f"agent-{t}" in names(as_model) and f"due-{t}" in names(as_model)
    for d in (as_script, as_model):
        assert all(VALID.fullmatch(n) for n in names(d) if n)
        assert len(names(d)) == len(set(names(d)))


def test_single_role_scripted_worlds_keep_their_0_5_4_names():
    d = workflow.encounter.to_dict(7, "scan_now")
    assert {"due", "decide", "advance"} <= set(names(d))


@pytest.mark.parametrize("shape,module", [("bare", "roles_world_bare"), ("actor", "roles_world_actor"),
                                          ("subject", "roles_world_cast")])
def test_the_original_pending_key_is_the_identity(shape, module):
    engine = __import__(module)
    state = engine.initial_state(1)
    key = state["pending"][0]
    item = {"actor": key, "role": core.who(key, engine)["role"], "decision": 1, "agent": OLLAMA}
    accepted = {"status": "accepted", "proposal": {"choice": "a"}, "decision_id": "r/agent"}
    assert workflow.bind.fn(item, accepted)["actor"] == key        # never reparsed into another identity
    assert workflow.form.fn(item, module)["properties"]["choice"]["enum"] == ["a", "b"]


# ---------------------------------------------------------------- the stated role length

def test_the_role_length_limit_is_stated_and_tested():
    from planspiel import names as plnames
    assert plnames.MAX_ROLE_BYTES == 64
    d = workflow.encounter.to_dict(1, {"r" + "é" * 31 + "x": OLLAMA}, scenario="roles_world_long64")
    assert all(VALID.fullmatch(n) for n in names(d) if n)
    roles_world.build("roles_world_long65", ["r" + "é" * 31 + "xy"], "subject")
    with pytest.raises(ValueError, match="64 UTF-8 bytes"):
        workflow.encounter.to_dict(1, {"r" + "é" * 31 + "xy": OLLAMA}, scenario="roles_world_long65")
    with pytest.raises(ValueError, match="64 UTF-8 bytes"):
        workflow.encounter.to_dict(1, {"r" + "é" * 31 + "xy": "first"}, scenario="roles_world_long65")


# ---------------------------------------------------------------- casts

def test_a_mixed_cast_shared_selectors_and_both_routes():
    mixed = workflow.encounter.to_dict(1, {"triage": OLLAMA, "doctor": "first"}, scenario="roles_world_cast")
    assert f"model-{tok('triage')}" in names(mixed) and "decide_doctor" in names(mixed)
    assert names(mixed).count("advance") == 1
    shared = workflow.encounter.to_dict(1, {"triage": OLLAMA, "doctor": OLLAMA}, scenario="roles_world_cast")
    for role in ("triage", "doctor"):
        assert f"agent-{tok(role)}" in names(shared)
    routes = workflow.encounter.to_dict(1, {"triage": OLLAMA, "doctor": HOSTED}, scenario="roles_world_cast")
    by = {n: m for n, m, *_ in flat(routes["tasks"])}
    assert by[f"agent-{tok('triage')}_model"] == "ollama/generate"
    assert by[f"agent-{tok('doctor')}_model"] == "openai/chat"


def test_one_selector_for_every_role_gets_a_map_per_role():
    d = workflow.encounter.to_dict(1, OLLAMA, scenario="roles_world_cast")
    for role in ("triage", "doctor"):
        assert f"model-{tok(role)}" in names(d) and f"due-{tok(role)}" in names(d)


# ---------------------------------------------------------------- the result is Gleitzeit's

ITEM = {"actor": "s1", "role": "patient", "decision": 1, "agent": OLLAMA}


def test_an_accepted_decision_gives_its_proposal_with_the_whole_decision():
    d = {"status": "accepted", "proposal": {"action": "wait"}, "readings": {"strict-v1": {}, "compat-v0": {}},
         "decision_id": "r/agent", "model": {"identity": OLLAMA}}
    out = workflow.bind.fn(ITEM, d)
    assert out["action"] == {"action": "wait"} and out["decision"] == d


def test_a_rejection_is_null_with_its_typed_evidence_apart():
    d = {"status": "rejected", "proposal": None, "rejection": {"stage": "completion", "reason": "length"},
         "readings": {"strict-v1": {"value": {"action": "discharge"}}, "compat-v0": {"value": {"action": "discharge"}}},
         "decision_id": "r/agent", "model": {"identity": OLLAMA}}
    out = workflow.bind.fn(ITEM, d)
    assert out["action"] is None                                   # a legal-looking reading is never executed
    assert out["decision"] == d and out["provenance"]["rejection"] == {"stage": "completion", "reason": "length"}


def test_an_unknown_status_is_not_guessed():
    with pytest.raises(ValueError, match="status"):
        workflow.bind.fn(ITEM, {"status": "maybe", "proposal": {"action": "wait"}})


def test_the_item_form_is_checked_before_inference():
    legacy = workflow.form.fn({**ITEM}, "illness_y")
    assert legacy["anyOf"][0]["properties"]["action"]["const"] == "wait"
    declared = {"actor": "triage:desk/s1", "role": "triage", "answer": {"schema": {"type": "object", "x": 1}}}
    assert workflow.form.fn(declared, "roles_world_cast") == {"type": "object", "x": 1}       # unchanged
    with pytest.raises(ValueError, match="declares no ACTIONS"):
        workflow.form.fn({"actor": "p1", "role": "patient"}, "causal_reference_no_actions_stub")


@pytest.fixture(autouse=True)
def _no_actions_stub(monkeypatch):
    import types
    from planspiel.scenarios import load
    src = load("causal_reference")
    m = types.ModuleType("causal_reference_no_actions_stub")
    for k in dir(src):
        if not k.startswith("_") and k != "ACTIONS":
            setattr(m, k, getattr(src, k))
    monkeypatch.setitem(sys.modules, m.__name__, m)


# ---------------------------------------------------------------- history

class FakeClient:
    def __init__(self, tasks):
        self.tasks, self.replays = tasks, []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get_workflow_tasks(self, run):
        return [{"name": n} for n in self.tasks]

    async def replay_workflow(self, run, **kw):
        self.replays.append(run)
        raise RuntimeError("submitted")


@pytest.mark.parametrize("tasks,refused", [
    (["admit", "due#1", "decide#1", "prompt#1[0]", "agent#1[0]", "read_action#1[0]", "advance#1"], True),
    (["admit", "due#1", "decide#1", "decide#1[0]", "advance#1"], False),
])
def test_a_replay_of_a_0_5_4_model_run_is_refused_before_submission(monkeypatch, tasks, refused):
    import asyncio
    fake = FakeClient(tasks)
    monkeypatch.setattr(branch, "GleitzeitClient", lambda *a, **k: fake)
    if refused:
        with pytest.raises(branch.HistoricalReplayRefused, match="0.5.4"):
            asyncio.run(branch.replay("run-old", {"name": "encounter", "tasks": []}))
        assert fake.replays == []
    else:                       # a scripted run goes on - once its original is verified (0.5.5, S5)
        from planspiel.identity import engine_identity

        async def verified(wid, with_ids=False):
            return {"admit": {"state": {}, "engine": engine_identity()}}
        monkeypatch.setattr(branch, "task_results", verified)
        with pytest.raises(RuntimeError, match="submitted"):
            asyncio.run(branch.replay("run-scripted", {"name": "encounter", "tasks": []}))
        assert fake.replays == ["run-scripted"]


def test_reused_calls_read_both_name_generations():
    class Run:
        def __init__(self, tasks):
            self.tasks = tasks
    t = tok("patient")
    new = Run({f"agent-{t}_model#1[0]": {"reused_from": "x"}, f"agent-{t}_model#2[0]": {},
               f"agent-{t}#1[0]": {"reused_from": "x"}})
    old = Run({"agent#1[0]": {"reused_from": "x"}, "agent#2[0]": {"reused_from": "x"}})
    scripted = Run({"decide#1[0]": {"reused_from": "x"}, "decide_doctor#1[0]": {"reused_from": "x"},
                    f"scripted-{tok('red.team')}#1[0]": {"reused_from": "x"}})
    assert branch.reused_calls(new) == 1 and branch.reused_calls(old) == 2 and branch.reused_calls(scripted) == 3
