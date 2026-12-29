"""S8: the experiment's decision policy - `reader` (strict-v1 default, compat-v0) and `constraints` (require default,
omit) - chosen explicitly at the experiment level, refused anywhere else and in any other form, bound to the plan and
to every run's definition (the request's constraint, the reading's and the decision's reader), and checked offline
against the plan. Old records keep the rule they were made with."""
import copy
import json
import os
import socket
import sys
from itertools import product

import pytest
import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))

from planspiel import branch, core, verify  # noqa: E402
from planspiel import workflow as wf  # noqa: E402
from planspiel.experiment import Experiment, read_file  # noqa: E402
from s7_records import load  # noqa: E402

READERS = ("strict-v1", "compat-v0")
CONSTRAINTS = ("require", "omit")
ROUTES = ("ollama:small-test", "openai:stack-hosted/synthetic-model")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refused(*a, **k):
        raise AssertionError("opened a connection")
    monkeypatch.setattr(socket.socket, "connect", refused)
    monkeypatch.setattr(socket, "create_connection", refused)


def base(route):
    return {"name": "policy", "role": "doctor", "scenario": "triage_desk", "agents": [route],
            "cast": {"triage": "by_pain"}, "seeds": [1]}


def via_file(tmp_path, text):
    p = tmp_path / "e.yml"
    p.write_text(text)
    return Experiment.model_validate(read_file(str(p)))


# ---- the fields -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("reader, constraints", list(product((None, *READERS), (None, *CONSTRAINTS))))
def test_the_choices_and_their_defaults(tmp_path, route, reader, constraints):
    d = base(route)
    if reader is not None:
        d["reader"] = reader
    if constraints is not None:
        d["constraints"] = constraints
    for exp in (Experiment.model_validate(d), via_file(tmp_path, yaml.safe_dump(d))):
        saved = exp.model_dump(mode="json")
        assert (saved["reader"], saved["constraints"]) == (reader or "strict-v1", constraints or "require")
        assert exp.decision_policy() == {"reader": reader or "strict-v1", "constraints": constraints or "require"}


BAD = [False, True, 0, 1, 1.0, [], {}, "", None, "unknown", "strict-v1 ", "STRICT-V1", "require", "omit",
       ["strict-v1"], {"doctor": "compat-v0"}]


@pytest.mark.parametrize("field", ["reader", "constraints"])
@pytest.mark.parametrize("value", BAD)
def test_any_other_value_is_refused_early(tmp_path, field, value):
    legal = READERS if field == "reader" else CONSTRAINTS
    if value in legal and isinstance(value, str):
        pytest.skip("legal for this field")
    d = {**base(ROUTES[0]), field: value}
    with pytest.raises(ValueError):
        Experiment.model_validate(d)
    with pytest.raises(ValueError):
        via_file(tmp_path, yaml.safe_dump(d))


@pytest.mark.parametrize("field", ["reader", "constraints"])
@pytest.mark.parametrize("where", ["flat", "selector", "roles"])
def test_not_a_provider_option(field, where):
    value = "compat-v0" if field == "reader" else "omit"
    options = {"flat": {field: value}, "selector": {ROUTES[0]: {field: value}},
               "roles": {"roles": {"doctor": {field: value}}}}[where]
    with pytest.raises(ValueError):
        Experiment.model_validate({**base(ROUTES[0]), "options": options})


def written(field, a, b, form):
    return {"twice": f"{field}: {a}\n\"{field}\": {b}\n",
            "inherited": f"<<: [{{{field}: {a}, {field}: {b}}}]\n",
            "override": f"<<: {{{field}: {a}}}\n{field}: {b}\n",
            "priority": f"<<: [{{{field}: {a}}}, {{{field}: {b}}}]\n"}[form]


@pytest.mark.parametrize("field", ["reader", "constraints"])
@pytest.mark.parametrize("form", ["twice", "inherited", "override", "priority"])
@pytest.mark.parametrize("which", ["differ", "differ-reversed", "same"])
def test_written_twice(tmp_path, field, form, which):
    v, w = READERS if field == "reader" else CONSTRAINTS
    a, b = {"differ": (v, w), "differ-reversed": (w, v), "same": (v, v)}[which]
    text = yaml.safe_dump(base(ROUTES[0])) + written(field, a, b, form)
    if form in ("twice", "inherited") and a != b:
        with pytest.raises(ValueError):
            via_file(tmp_path, text)                 # two values, neither taken silently
        return
    want = b if form == "override" else a           # YAML's own merge rules: the mapping's key, then the first merged
    assert getattr(via_file(tmp_path, text), field) == want


# ---- Studio --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("reader, constraints", list(product((None, *READERS), (None, *CONSTRAINTS))))
def test_studio_check_snapshot_and_plans_carry_the_resolved_choices(route, reader, constraints):
    from planspiel.studio import execution
    spec = json.loads(open(os.path.join(os.path.dirname(__file__), "..", "experiments", "models",
                                        "declared-treatment.json")).read())
    d = {"name": "policy", "seeds": [1], "agents": [route]}
    if reader:
        d["reader"] = reader
    if constraints:
        d["constraints"] = constraints
    raw, problems = execution.check_experiment(yaml.safe_dump(d), spec)
    assert not problems, problems
    want = (reader or "strict-v1", constraints or "require")
    snap = execution.freeze(spec, raw, {"title": "p", "id": "p", "revision": 1})
    found = [snap["experiment"]] + [execution.plan(snap, k)["experiment"] for k in ("preview", "full")]
    assert all((x.get("reader"), x.get("constraints")) == want for x in found)


@pytest.mark.parametrize("value", [True, "", "STRICT-V1"])
def test_studio_refuses_a_bad_choice(value):
    from planspiel.studio import execution
    spec = json.loads(open(os.path.join(os.path.dirname(__file__), "..", "experiments", "models",
                                        "declared-treatment.json")).read())
    _, problems = execution.check_experiment(yaml.safe_dump({"name": "p", "seeds": [1], "agents": [ROUTES[0]],
                                                             "reader": value}), spec)
    assert problems


# ---- the definition -------------------------------------------------------------------------------------------------

def _key(t):
    return t.get("key") or t.get("name")             # the server's records name tasks by key, a built graph by name


def model_members(definition):
    course = next(t for t in definition["tasks"] if _key(t) == "course")
    out = {}
    for m in course["loop"]["tasks"]:
        if _key(m).startswith("model-"):
            out[_key(m)] = {_key(t): t for t in m["tasks"]}
    return out


def policy_of(members):
    got = set()
    for mkey, tasks in members.items():
        tok = mkey[len("model-"):]
        got.add((tasks[f"agent-{tok}_read"]["params"]["reader"], tasks[f"agent-{tok}"]["params"]["reader"],
                 tasks[f"agent-{tok}_request"]["params"]["constraints"]))
    return got


@pytest.mark.parametrize("reader, constraints", list(product(READERS, CONSTRAINTS)))
@pytest.mark.parametrize("cast", [
    {"doctor": "openai:stack-hosted/synthetic-model", "triage": "by_pain"},         # hosted, a mixed cast
    "ollama:small-test",                                                              # shared, every deciding role
    {"doctor": "ollama:small-test", "triage": "ollama:small-test"},                  # the same selector on two roles
])
def test_every_model_map_of_both_workflows_carries_the_policy(reader, constraints, cast):
    policy = {"reader": reader, "constraints": constraints}
    first = wf.encounter.to_dict(1, cast, scenario="triage_desk", decision=policy)
    members = model_members(first)
    assert members and policy_of(members) == {(reader, reader, constraints)}
    from planspiel.scenarios import load
    st = load("triage_desk").initial_state(1)
    source = {"run": "parent", "decision": 0, "state_hash": core.digest(st), "via": "recorded start",
              "read_back": False, "producer": None}
    try:
        again = branch.encounter_from.to_dict(st, cast, "parent", 0, core.digest(st), scenario="triage_desk",
                                              source=source, decision=policy)
    except Exception as exc:              # the source's producer is checked first; the policy is a definition input
        assert "producer" in str(exc).lower() or "source" in str(exc).lower(), exc
        return
    assert policy_of(model_members(again)) == {(reader, reader, constraints)}


def test_a_new_definition_without_a_policy_gets_the_default():
    """Renamed from test_no_policy_is_the_recorded_rule_of_earlier_runs (S12 D2): it checks the default of a new
    definition. The earlier name said the default was the rule of earlier runs, which is false for the releases."""
    members = model_members(wf.encounter.to_dict(1, "ollama:small-test", scenario="triage_desk"))
    assert policy_of(members) == {("strict-v1", "strict-v1", "require")}


@pytest.mark.parametrize("bad", [{"reader": "compat-v0"}, {"reader": "x", "constraints": "require"},
                                 {"reader": "strict-v1", "constraints": True}, "strict-v1",
                                 {"reader": "strict-v1", "constraints": "require", "other": 1}])
def test_a_malformed_policy_input_is_refused_before_the_graph(bad):
    with pytest.raises(ValueError):
        wf.encounter.to_dict(1, "ollama:small-test", scenario="triage_desk", decision=bad)


def test_the_runner_submits_the_experiments_policy(monkeypatch):
    from planspiel import experiment as ex
    exp = Experiment.model_validate({**base(ROUTES[0]), "reader": "compat-v0", "constraints": "omit"})
    seen = []

    async def fake(definition, **k):
        seen.append(definition)
        raise RuntimeError("stop here")
    monkeypatch.setattr(branch, "submit_and_collect", fake)
    runner = ex.Runner(exp)
    import asyncio
    with pytest.raises(RuntimeError):
        asyncio.run(runner._submit(runner.encounter, 1, exp.cast_of(exp.agents[0]), 1, 30, None, None, 3,
                                   exp.scenario_arg(), {}))
    assert policy_of(model_members(seen[0])) == {("compat-v0", "compat-v0", "omit")}


# ---- verification against the plan --------------------------------------------------------------------------------

def experiment_case(case):
    d = load(case)
    return d, [json.loads(x) for x in d["facts"]["ledger"]]


def verdict(d, plan, lines, ms):
    return verify.verify(Experiment.model_validate(plan), copy.deepcopy(lines), ms, collected=d["collected"])


def test_the_recorded_experiment_verifies_under_its_own_default():
    d, lines = experiment_case("experiment_model")
    assert "reader" not in d["plan"] and "constraints" not in d["plan"]
    assert verdict(d, d["plan"], lines, copy.deepcopy(d["manifests"]))["verified"]
    explicit = {**d["plan"], "reader": "strict-v1", "constraints": "require"}
    assert verdict(d, explicit, lines, copy.deepcopy(d["manifests"]))["verified"]


@pytest.mark.parametrize("change", [{"reader": "compat-v0"}, {"constraints": "omit"},
                                    {"reader": "compat-v0", "constraints": "omit"}])
def test_a_plan_with_another_policy_does_not_verify_these_runs(change):
    d, lines = experiment_case("experiment_model")
    clean_first(d, lines)
    out = verdict(d, {**d["plan"], **change}, lines, copy.deepcopy(d["manifests"]))
    assert not out["verified"] and any("reader" in p or "constraint" in p for p in out["problems"])


@pytest.mark.parametrize("where", ["read", "decision", "request"])
def test_a_changed_stored_template_does_not_verify(where):
    d, lines = experiment_case("experiment_model")
    clean_first(d, lines)
    ms = copy.deepcopy(d["manifests"])
    m = ms[0]
    mm = next(t for t in verify._loop(m["definition"])["tasks"] if t["key"].startswith("model-"))
    tok = mm["key"][len("model-"):]
    t = next(x for x in mm["tasks"] if x["key"] == {"read": f"agent-{tok}_read", "decision": f"agent-{tok}",
                                                     "request": f"agent-{tok}_request"}[where])
    if where == "request":
        t["params"]["constraints"] = "omit"
    else:
        t["params"]["reader"] = "compat-v0"
    out = verdict(d, d["plan"], lines, ms)
    assert not out["verified"]


def test_a_changed_decision_reader_does_not_verify():
    d, lines = experiment_case("experiment_model")
    clean_first(d, lines)
    ms = copy.deepcopy(d["manifests"])
    m = ms[0]
    res = verify.segment_of(m)["results"]
    name = next(n for n, v in res.items() if isinstance(v, dict) and v.get("reader") == "strict-v1"
                and n.startswith("agent-") and "_" not in n.split("#")[0][len("agent-"):].replace("-", ""))
    res[name]["reader"] = "compat-v0"
    assert not verdict(d, d["plan"], lines, ms)["verified"]


@pytest.mark.parametrize("case", ["experiment_no_agent", "experiment_scripted_intervention", "crowd_script-script"])
def test_agentless_and_scripted_controls_verify_under_their_plan(case):
    d, lines = experiment_case(case)
    out = verdict(d, d["plan"], lines, copy.deepcopy(d["manifests"]))
    assert out["verified"], (case, out["problems"][:3])


# ---- the named components of a recorded run ---------------------------------------------------------------------

TOK = "s5-clerk"                                     # the clerk role's model steps in experiment_model


def clean_first(d, lines):
    """Every negative series starts from the unchanged record verifying."""
    out = verdict(d, d["plan"], lines, copy.deepcopy(d["manifests"]))
    assert out["verified"], out["problems"][:3]


def one_run(case="experiment_model"):
    d, lines = experiment_case(case)
    clean_first(d, lines)
    return d, lines, copy.deepcopy(d["manifests"])


def first_added(m, key):
    return next(a["task"] for a in m["graph"]["added"] if a["task"]["key"].split("#")[0] == key)


def test_the_graphs_committed_request_carries_the_constraint():
    d, lines, ms = one_run()
    first_added(ms[0], f"agent-{TOK}_request")["params"]["constraints"] = "omit"
    assert not verdict(d, d["plan"], lines, ms)["verified"]


@pytest.mark.parametrize("step", [f"agent-{TOK}_read", f"agent-{TOK}"])
def test_the_graphs_committed_reading_and_decision_carry_the_reader(step):
    d, lines, ms = one_run()
    first_added(ms[0], step)["params"]["reader"] = "compat-v0"
    assert not verdict(d, d["plan"], lines, ms)["verified"]


def test_a_stored_graph_object_of_a_model_step_is_bound():
    d, lines, ms = one_run()
    m = ms[0]
    obj = next(o for o in m["graph"]["objects"].values()
               if isinstance(o, dict) and (o.get("key") or "").split("#")[0] == f"agent-{TOK}_request")
    obj["params"]["constraints"] = "omit"
    assert verify.policy_problems(m, {"reader": "strict-v1", "constraints": "require"}, [TOK])


@pytest.mark.parametrize("task, field", [(f"agent-{TOK}_request", ("constraints",)),
                                         (f"agent-{TOK}", ("reader",)),
                                         (f"agent-{TOK}", ("request", "constraints")),
                                         (f"bind-{TOK}", ("decision", "reader")),
                                         (f"bind-{TOK}", ("provenance", "reader"))])
def test_a_task_records_result_is_bound(task, field):
    d, lines, ms = one_run()
    m = ms[0]
    t = next(x for x in m["tasks"] if x["key"].split("#")[0] == task)
    target = t["state"]["result"]
    for k in field[:-1]:
        target = target[k]
    target[field[-1]] = "compat-v0" if field[-1] == "reader" else "omit"
    assert verify.policy_problems(m, {"reader": "strict-v1", "constraints": "require"}, [TOK])


def test_a_world_records_model_provenance_is_bound():
    d, lines, ms = one_run()
    m = ms[0]
    t = next(x for x in m["tasks"] if x["key"].startswith("advance#") and x["state"]["result"].get("record"))
    actor = next(a for a, p in t["state"]["result"]["record"]["agents"].items() if p.get("kind") == "model")
    t["state"]["result"]["record"]["agents"][actor]["reader"] = "compat-v0"
    assert verify.policy_problems(m, {"reader": "strict-v1", "constraints": "require"}, [TOK])


def test_a_resumed_runs_steps_are_bound_too():
    d, lines, ms = one_run("pair_model_role")
    resumed = [i for i, m in enumerate(ms) if any(t["key"] == "resume" for t in m["tasks"])]
    assert resumed
    m = ms[resumed[0]]                                # here the model map had no items: its members stay templates
    mm = next(a["task"] for a in m["graph"]["added"] if a["task"]["key"].split("#")[0].startswith("model-"))
    req = next(t for t in mm["tasks"] if (t.get("key") or t.get("name") or "").split("#")[0].endswith("_request"))
    req["params"]["constraints"] = "omit"
    assert not verdict(d, d["plan"], lines, ms)["verified"]


def test_a_map_with_no_items_still_has_its_template_bound():
    d, lines, ms = one_run("pair_model_role")
    mm = next(t for t in verify._loop(ms[0]["definition"])["tasks"] if t["key"].startswith("model-"))
    next(x for x in mm["tasks"] if x["key"].endswith("_request"))["params"]["constraints"] = "omit"
    assert not verdict(d, d["plan"], lines, ms)["verified"]


# ---- the run's own recorded policy: every run, model-free ones included ------------------------------------

def test_every_runs_first_step_records_the_resolved_policy():
    policy = {"reader": "compat-v0", "constraints": "omit"}
    for cast in ("by_pain", "ollama:small-test"):
        d = wf.encounter.to_dict(1, cast, scenario="triage_desk", decision=policy)
        admit = next(t for t in d["tasks"] if _key(t) == "admit")
        assert admit["params"]["inputs"]["__args__"]["decision"] == policy
    plain = next(t for t in wf.encounter.to_dict(1, "by_pain", scenario="triage_desk")["tasks"] if _key(t) == "admit")
    assert plain["params"]["inputs"]["__args__"]["decision"] == {"reader": "strict-v1", "constraints": "require"}


@pytest.mark.parametrize("case", ["experiment_no_agent", "crowd_script-script"])
def test_an_earlier_model_free_record_matches_only_the_default_policy(case):
    d, lines = experiment_case(case)
    ok = verdict(d, d["plan"], lines, copy.deepcopy(d["manifests"]))
    other = verdict(d, {**d["plan"], "reader": "compat-v0"}, lines, copy.deepcopy(d["manifests"]))
    assert ok["verified"] and not other["verified"]


# ---- structural, not a search of data --------------------------------------------------------------------------------

LOOKALIKE = {"method": "json/read", "params": {"reader": "compat-v0", "constraints": "omit"}, "reader": "compat-v0",
             "constraints": "omit", "readings": {"x": {"reader": "compat-v0"}}, "key": "agent-x_read"}


def test_ordinary_data_that_looks_like_a_policy_is_not_checked():
    d, _ = experiment_case("experiment_model")
    m = copy.deepcopy(d["manifests"][0])
    tokens = ["s5-clerk"]
    assert verify.policy_problems(m, {"reader": "strict-v1", "constraints": "require"}, tokens) == []
    for t in m["tasks"]:                                   # a world state, an action and a prompt carrying look-alikes
        res = (t.get("state") or {}).get("result")
        if t["key"].startswith(("advance", "prompt-")) and isinstance(res, dict):
            res["scenario_data"] = copy.deepcopy(LOOKALIKE)
            if isinstance(res.get("state"), dict):
                res["state"]["notes"] = [copy.deepcopy(LOOKALIKE)]
    m["definition"]["description"] = copy.deepcopy(LOOKALIKE)
    assert verify.policy_problems(m, {"reader": "strict-v1", "constraints": "require"}, tokens) == []


@pytest.mark.parametrize("step", ["_request", "_read", ""])
def test_a_named_step_without_its_method_does_not_verify(step):
    d, lines = experiment_case("experiment_model")
    clean_first(d, lines)
    m = copy.deepcopy(d["manifests"][0])
    mm = next(t for t in verify._loop(m["definition"])["tasks"] if t["key"].startswith("model-"))
    t = next(x for x in mm["tasks"] if x["key"] == f"agent-s5-clerk{step}")
    t.pop("method")
    assert verify.policy_problems(m, {"reader": "strict-v1", "constraints": "require"}, ["s5-clerk"])


def test_a_scripted_world_has_no_policy_places_to_bind():
    d, _ = experiment_case("crowd_script-script")
    for m in d["manifests"]:
        assert verify.policy_problems(m, {"reader": "compat-v0", "constraints": "omit"}, []) == []


# ---- look-alike experiment keys (refused by name; other metadata kept) ------------------------------------------------

@pytest.mark.parametrize("key", ["readers", "Reader", "reader_", "constrains", "constraint", "Constraints",
                                 "constraints_", "contraints", "reeder"])
def test_a_look_alike_of_a_policy_field_is_refused_by_name(tmp_path, key):
    d = {**base(ROUTES[0]), key: "compat-v0" if "r" == key[0].lower() else "omit"}
    with pytest.raises(ValueError, match="reader|constraints"):
        Experiment.model_validate(d)
    with pytest.raises(ValueError, match="reader|constraints"):
        via_file(tmp_path, yaml.safe_dump(d))


def test_studio_refuses_a_look_alike_instead_of_keeping_it():
    from planspiel.studio import execution
    spec = json.loads(open(os.path.join(os.path.dirname(__file__), "..", "experiments", "models",
                                        "declared-treatment.json")).read())
    _, problems = execution.check_experiment(yaml.safe_dump({"name": "p", "seeds": [1], "agents": [ROUTES[0]],
                                                             "readers": "compat-v0"}), spec)
    assert problems and "reader" in problems[0]


def test_recorded_metadata_is_kept():
    for extra in ({"_engine": {"commit": "x"}}, {"_snapshot": "sha256:" + "0" * 64}, {"description": "readings"}):
        Experiment.model_validate({**base(ROUTES[0]), **extra})


# ---- a current run without its recorded policy; a model map without its named steps ----------------------------

def admit_args(m, key):
    t = next(t for t in m["definition"]["tasks"] if t.get("key") == key)
    return t["params"]["inputs"]["__args__"]


def first_entry(d, m):
    exp = Experiment.model_validate(d["plan"])
    key = "resume" if any(t.get("key") == "resume" for t in m["definition"]["tasks"]) else "admit"
    return exp, key


@pytest.mark.parametrize("case", ["experiment_model", "pair_model_role"])
def test_a_current_run_without_its_recorded_policy_does_not_verify(case):
    d, lines = experiment_case(case)
    clean_first(d, lines)
    for i, m in enumerate(d["manifests"]):
        ms = copy.deepcopy(d["manifests"])
        exp, key = first_entry(d, ms[i])
        admit_args(ms[i], key).pop("decision", None)
        assert not verdict(d, d["plan"], lines, ms)["verified"], (case, i, key)


def test_a_record_without_a_policy_is_judged_by_what_its_first_step_records():
    """Renamed from test_an_earlier_producers_record_without_a_policy_matches_only_the_default (S12 D2). The record
    is a current one (read raw) with `decision` removed by this test; it was called an earlier producer's only
    through the helper's flag. Its first step still records `"family": null`, which no producer writes without a
    decision - that copy is now a problem under any plan (the one assertion that turned). The three original
    assertions are kept on a copy with neither key: no policy problem under the default plan when the caller says
    it is not replayable, a problem under another plan, a problem when replayable. Genuine earlier records are
    checked apart from this suite."""
    d = raw_case("experiment_model")
    m = copy.deepcopy(next(m for m in d["manifests"] if any(t.get("key") == "admit" for t in m["definition"]["tasks"])))
    admit_args(m, "admit").pop("decision", None)
    assert "family" in admit_args(m, "admit") and admit_args(m, "admit")["family"] is None
    exp = Experiment.model_validate(d["plan"])
    cfg = verify._planned_originals(exp)
    entry = {"entry": "initial", "cast": exp.cast_of(exp.agents[0])}
    world = next(iter(cfg.values()))["config"]
    inconsistent = verify.planned_inputs(m, exp, entry, world, replayable=False)
    assert any("family" in p and "decision policy" in p for p in inconsistent), inconsistent      # turned: was none
    neither = copy.deepcopy(m)
    admit_args(neither, "admit").pop("family", None)
    earlier = verify.planned_inputs(neither, exp, entry, world, replayable=False)
    assert not any("decision policy" in p for p in earlier), earlier
    other = Experiment.model_validate({**d["plan"], "reader": "compat-v0"})
    assert any("decision policy" in p for p in verify.planned_inputs(neither, other, entry, world, replayable=False))
    assert any("decision policy" in p for p in verify.planned_inputs(neither, exp, entry, world, replayable=True))
    assert any("decision policy" in p for p in verify.planned_inputs(m, other, entry, world, replayable=False))
    assert any("decision policy" in p for p in verify.planned_inputs(m, exp, entry, world, replayable=True))


def raw_case(case):
    from s7_records import raw
    return raw(case)


@pytest.mark.parametrize("change", ["remove", "rename"])
@pytest.mark.parametrize("step", ["_read", "_request", ""])
def test_a_committed_model_map_without_a_named_step_does_not_verify(change, step):
    d, lines, ms = one_run()
    mm = next(a["task"] for a in ms[0]["graph"]["added"] if a["task"]["key"].startswith(f"model-{TOK}#"))
    i = next(n for n, t in enumerate(mm["tasks"]) if t["key"].split("#")[0] == f"agent-{TOK}{step}")
    if change == "remove":
        mm["tasks"].pop(i)
    else:
        mm["tasks"][i]["key"] = mm["tasks"][i]["name"] = mm["tasks"][i]["key"].replace(f"agent-{TOK}{step}",
                                                                                      f"other-{TOK}{step}")
    assert verify.policy_problems(ms[0], {"reader": "strict-v1", "constraints": "require"}, [TOK])
    assert not verdict(d, d["plan"], lines, ms)["verified"]


@pytest.mark.parametrize("step", ["_read", "_request", ""])
def test_an_executed_item_without_a_named_step_does_not_verify(step):
    d, lines, ms = one_run()
    added = ms[0]["graph"]["added"]
    i = next(n for n, a in enumerate(added) if a["task"]["key"] == f"agent-{TOK}{step}#1[0]")
    added.pop(i)
    assert verify.policy_problems(ms[0], {"reader": "strict-v1", "constraints": "require"}, [TOK])


def test_a_template_map_without_a_named_step_does_not_verify():
    d, lines, ms = one_run()
    mm = next(t for t in verify._loop(ms[0]["definition"])["tasks"] if t["key"].startswith("model-"))
    mm["tasks"] = [t for t in mm["tasks"] if not t["key"].endswith("_read")]
    assert not verdict(d, d["plan"], lines, ms)["verified"]
