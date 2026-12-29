"""S9 correction: what the user asked the family to run, exactly. The one-value rule throughout the family (every
child's settings at every level, repeated family, prefix, children, decisions, count, assignment and cast roles,
through merges and aliases, typed); near spellings of the family refused by name; every child's first run checked
on its restored path with its own assignment and settings, whatever max_runs; an aggregate limit on child
occurrences computed before anything is expanded; one expected child lookup per verification pass; typed ledger
jobs on every submission; the parent's recorded completion flags agreeing with its states before any child."""
import asyncio
import copy
import json
import os
import sys

import pytest
import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))

from planspiel import experiment as x  # noqa: E402
from planspiel import verify  # noqa: E402
from planspiel.experiment import Experiment, read_file  # noqa: E402
from planspiel.settings import read_yaml  # noqa: E402
from test_s9_continuations import (HOSTED, LOCAL, STUDIO_FAMILY, STUDIO_MODEL, FamilyRunner, ledger,  # noqa: E402
                                   plan, reason_of)

BASE = """name: family
scenario: triage_desk
role: doctor
cast: {triage: by_pain}
seeds: [1, 2]
"""


def family_text(body):
    return BASE + body


GOOD = """continuations:
  prefix: {agent: by_exam, decisions: 2}
  children:
    - {agent: ollama:small-test, options: {temperature: 0}, count: 2}
    - {agent: openai:stack-hosted/synthetic-model, count: 1}
"""


# ---- A · one value per setting, throughout the family ---------------------------------------------------------------

CONFLICTS = {
    "the family twice": GOOD + """continuations:
  prefix: {agent: by_exam, decisions: 1}
  children: [{agent: ollama:small-test, count: 1}]
""",
    "decisions twice": """continuations:
  prefix: {agent: by_exam, decisions: 2, decisions: 1}
  children: [{agent: ollama:small-test, count: 1}]
""",
    "the prefix twice": """continuations:
  prefix: {agent: by_exam, decisions: 2}
  prefix: {agent: by_exam, decisions: 1}
  children: [{agent: ollama:small-test, count: 1}]
""",
    "children twice": """continuations:
  prefix: {agent: by_exam, decisions: 2}
  children: [{agent: ollama:small-test, count: 1}]
  children: [{agent: ollama:small-test, count: 2}]
""",
    "a count twice": """continuations:
  prefix: {agent: by_exam, decisions: 2}
  children: [{agent: ollama:small-test, count: 2, count: 1}]
""",
    "an assignment twice": """continuations:
  prefix: {agent: by_exam, decisions: 2}
  children: [{agent: ollama:small-test, agent: openai:stack-hosted/synthetic-model, count: 1}]
""",
    "a cast role twice": """continuations:
  prefix: {agent: by_exam, decisions: 2}
  children: [{cast: {triage: by_pain, doctor: ollama:small-test, doctor: by_exam}, count: 1}]
""",
    "a later child's seed in alternating order": """continuations:
  prefix: {agent: by_exam, decisions: 2}
  children:
    - {agent: ollama:small-test, options: {seed: 5}, count: 1}
    - {agent: ollama:small-test, options: {seed: 8, seed: 5}, count: 1}
""",
    "false then 0": """continuations:
  prefix: {agent: by_exam, decisions: 2}
  children: [{agent: ollama:small-test, options: {temperature: false, temperature: 0}, count: 1}]
""",
    "a selector's setting twice": """continuations:
  prefix: {agent: by_exam, decisions: 2}
  children: [{agent: ollama:small-test, options: {ollama:small-test: {seed: 1, seed: 2}}, count: 1}]
""",
    "a role's setting twice": """continuations:
  prefix: {agent: by_exam, decisions: 2}
  children: [{agent: ollama:small-test, options: {roles: {doctor: {seed: 1, seed: 2}}}, count: 1}]
""",
    "inside a merge source": """base: &b {seed: 1, seed: 2}
continuations:
  prefix: {agent: by_exam, decisions: 2}
  children: [{agent: ollama:small-test, options: {<<: *b}, count: 1}]
""",
    "inside a merge list": """a: &a {temperature: 0}
b: &b {seed: 3, seed: 4}
continuations:
  prefix: {agent: by_exam, decisions: 2}
  children: [{agent: ollama:small-test, options: {<<: [*a, *b]}, count: 1}]
""",
}
WHERE = {"the family twice": "continuations", "decisions twice": "continuations.prefix",
         "the prefix twice": "continuations", "children twice": "continuations",
         "a count twice": "continuations.children[0]", "an assignment twice": "continuations.children[0]",
         "a cast role twice": "continuations.children[0].cast",
         "a later child's seed in alternating order": "continuations.children[1].options",
         "false then 0": "continuations.children[0].options",
         "a selector's setting twice": "continuations.children[0].options.ollama:small-test",
         "a role's setting twice": "continuations.children[0].options.roles.doctor",
         "inside a merge source": "continuations.children[0].options",
         "inside a merge list": "continuations.children[0].options"}


@pytest.mark.parametrize("name", list(CONFLICTS))
def test_a_setting_given_twice_with_two_values_is_refused_naming_its_path_and_both_values(name):
    with pytest.raises(ValueError) as e:
        read_yaml(family_text(CONFLICTS[name]))
    text = str(e.value)
    assert WHERE[name] in text and "two different values" in text, text


def test_false_and_zero_are_two_values():
    with pytest.raises(ValueError) as e:
        read_yaml(family_text(CONFLICTS["false then 0"]))
    assert "false" in str(e.value) and "0" in str(e.value)


EQUAL_OR_OVERRIDE = {
    "an equal copy": """continuations:
  prefix: {agent: by_exam, decisions: 2, decisions: 2}
  children: [{agent: ollama:small-test, options: {seed: 5, seed: 5}, count: 1}]
""",
    "an explicit override of a merged setting": """base: &b {seed: 1, temperature: 0}
continuations:
  prefix: {agent: by_exam, decisions: 2}
  children: [{agent: ollama:small-test, options: {<<: *b, seed: 2}, count: 1}]
""",
    "an earlier merge source over a later one": """a: &a {seed: 1}
b: &b {seed: 2}
continuations:
  prefix: {agent: by_exam, decisions: 2}
  children: [{agent: ollama:small-test, options: {<<: [*a, *b]}, count: 1}]
""",
    "an unused anchor": """unused: &u {seed: 1, seed: 2}
""" + GOOD,
}


@pytest.mark.parametrize("name", list(EQUAL_OR_OVERRIDE))
def test_equal_copies_and_yamls_own_overrides_stay_valid(name):
    raw = read_yaml(family_text(EQUAL_OR_OVERRIDE[name]))
    Experiment.model_validate({k: v for k, v in raw.items() if k not in ("base", "a", "b", "unused")})


def test_the_command_line_refuses_a_family_setting_given_twice_before_running(tmp_path, monkeypatch):
    f = tmp_path / "f.yml"
    f.write_text(family_text(CONFLICTS["a later child's seed in alternating order"]))
    monkeypatch.setattr(x, "run_experiment", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ran")))
    with pytest.raises(SystemExit) as e:
        x.main([str(f), "--out", str(tmp_path / "out"), "--allow-dirty"])
    assert "continuations.children[1].options" in str(e.value.code)
    assert not (tmp_path / "out").exists()


def test_studio_refuses_a_family_setting_given_twice_before_a_snapshot():
    from planspiel.studio import execution
    text = STUDIO_FAMILY.replace("- {agent: d_treat_all, count: 2}", "- {agent: d_treat_all, count: 2, count: 3}")
    raw, problems = execution.check_experiment(text, STUDIO_MODEL)
    assert raw is None and any("continuations.children[0]" in p for p in problems), problems


# ---- A · near spellings of the family -------------------------------------------------------------------------------

NEAR = ["continuation", "Continuations", "CONTINUATIONS", " continuations", "continuations ", "Continuation",
        "continuations_", "_Continuations"]


@pytest.mark.parametrize("key", NEAR)
def test_a_near_spelling_of_the_family_is_refused_by_name_not_run_as_ordinary_agents(key):
    p = plan(agents=["by_exam"])
    p[key] = p.pop("continuations")
    if key.startswith("_"):                     # recorded metadata keys stay metadata: not a near spelling
        Experiment.model_validate(p)
        return
    with pytest.raises(ValueError) as e:
        Experiment.model_validate(p)
    assert "did you mean 'continuations'" in reason_of(e.value)
    with pytest.raises(ValueError) as e:
        Experiment.model_validate(read_yaml(yaml.safe_dump(p)))
    assert "did you mean 'continuations'" in reason_of(e.value)


def test_studio_refuses_a_near_spelling_of_the_family():
    from planspiel.studio import execution
    raw, problems = execution.check_experiment(STUDIO_FAMILY.replace("continuations:", "Continuation:")
                                               + "agents: [d_treat_all]\n", STUDIO_MODEL)
    assert raw is None and any("did you mean 'continuations'" in p for p in problems), problems


def test_an_unrelated_unknown_key_keeps_its_old_treatment():
    p = {k: v for k, v in plan(agents=["by_exam"]).items() if k != "continuations"}
    Experiment.model_validate({**p, "notes": "free text", "family": 3})


# ---- B · every child's first run is restored -------------------------------------------------------------------------

def child_plan(patients, cap, route, scripted_first=False):
    children = ([{"agent": "discharge_all", "count": 1}] if scripted_first else []) + [{"agent": route, "count": 1}]
    return plan(seeds=[0], worlds={"patients": [patients], "doctors": [1], "spacing_min": [10]}, max_runs=1,
                limits={"run_tasks": cap}, continuations={"prefix": {"agent": "by_exam", "decisions": 1},
                                                          "children": children})


@pytest.mark.parametrize("route", [LOCAL, HOSTED])
@pytest.mark.parametrize("patients, cap", [(1, 16), (2, 25), (4, 43)])
def test_a_child_whose_restored_first_run_cannot_fit_is_refused_before_any_parent(patients, cap, route):
    with pytest.raises(ValueError) as e:                       # the cap at which only the restored path fails
        Experiment.model_validate(child_plan(patients, cap, route))
    assert "continuations: child 1" in reason_of(e.value) and "restored" in reason_of(e.value)
    with pytest.raises(ValueError):
        Experiment.model_validate(child_plan(patients, cap - 1, route))
    Experiment.model_validate(child_plan(patients, cap + 1, route))


@pytest.mark.parametrize("route", [LOCAL, HOSTED])
def test_a_scripted_child_before_an_impossible_one_does_not_let_the_plan_through(route):
    with pytest.raises(ValueError) as e:
        Experiment.model_validate(child_plan(2, 25, route, scripted_first=True))
    assert "continuations: child 2" in reason_of(e.value)


# ---- B · an aggregate limit on child occurrences -------------------------------------------------------------------

def counted(counts, seeds):
    return plan(seeds=list(range(seeds)), continuations={"prefix": {"agent": "by_exam", "decisions": 1},
                                                         "children": [{"agent": LOCAL, "count": c} for c in counts]})


def test_an_impractical_count_is_refused_by_arithmetic_before_anything_is_expanded(monkeypatch):
    calls = []
    monkeypatch.setattr(Experiment, "child_jobs", lambda self: calls.append(1) or [])
    with pytest.raises(ValueError) as e:
        Experiment.model_validate(counted([10 ** 18], 1))
    text = reason_of(e.value)
    assert "continuations" in text and str(10 ** 18) in text and "split" in text
    assert calls == []


def test_the_occurrence_limit_below_at_and_above_across_entries_and_worlds():
    limit = x.MAX_CHILD_OCCURRENCES
    per_world = limit // 2
    Experiment.model_validate(counted([per_world // 4] * 4, 2))                     # below
    Experiment.model_validate(counted([per_world // 2, per_world - per_world // 2], 2))   # at
    with pytest.raises(ValueError) as e:                                            # above, by one, over two worlds
        Experiment.model_validate(counted([per_world // 2, per_world - per_world // 2 + 1], 2))
    assert str(limit) in reason_of(e.value) and str(limit + 2) in reason_of(e.value)


# ---- B · one expected lookup per verification pass -------------------------------------------------------------------

def test_the_inventory_builds_its_child_lookup_once(monkeypatch):
    exp = Experiment.model_validate(plan(seeds=[1, 2, 3, 4], continuations={
        "prefix": {"agent": "by_exam", "decisions": 2},
        "children": [{"agent": LOCAL, "count": 8}, {"agent": HOSTED, "count": 8}]}))
    lines = ledger(exp, None)
    real = Experiment.child_jobs
    calls = []

    def counting(self):
        calls.append(1)
        return real(self)
    monkeypatch.setattr(Experiment, "child_jobs", counting)
    inv = verify.expected_inventory(exp, lines)
    assert len(calls) <= 2, len(calls)
    assert sum(1 for w in inv["worlds"] if w["method"] == "continuation_child") == 4 * 16


# ---- C · typed ledger jobs -------------------------------------------------------------------------------------------

def at_seq(seq, **change):
    def damage(ls):
        out = copy.deepcopy(ls)
        for line in out:
            if line.get("seq") == seq and "place" in line:
                job = line["place"].get("job")
                for k, v in change.items():
                    if k in ("child", "repetition", "k", "options") and isinstance(job, dict):
                        job[k] = v
                    else:
                        line["place"][k] = v
        return out
    return damage


TYPED = {"child True": at_seq(2, child=True), "repetition 1.0": at_seq(2, repetition=1.0),
         "k True": at_seq(2, k=True), "k 1.0": at_seq(2, k=1.0),
         "temperature False": at_seq(2, options={"temperature": False}),
         "temperature 0.0": at_seq(2, options={"temperature": 0.0}),
         "the parent's k True": lambda ls: [{**line, "place": {**line["place"], "job": {"k": True}}}
                                            if line.get("seq") == 1 and "place" in line else line for line in ls]}


@pytest.mark.parametrize("name", list(TYPED))
def test_a_job_value_of_another_type_is_named_even_when_python_calls_it_equal(name):
    exp = Experiment.model_validate(plan())
    inv = verify.expected_inventory(exp, TYPED[name](ledger(exp, None)))
    assert inv["problems"], name
    assert any("job" in p or "decision" in p for p in inv["problems"]), inv["problems"]


def test_a_reordered_job_object_is_the_same_job():
    exp = Experiment.model_validate(plan())
    lines = ledger(exp, None)
    for line in lines:
        if line.get("seq") == 2 and "place" in line:
            line["place"]["job"] = dict(reversed(list(line["place"]["job"].items())))
    assert not [p for p in verify.expected_inventory(exp, lines)["problems"] if "job" in p]


def test_a_malformed_job_is_named_and_the_other_worlds_kept():
    exp = Experiment.model_validate(plan())
    lines = ledger(exp, None)
    for line in lines:
        if line.get("seq") == 3 and "place" in line:
            line["place"]["job"] = ["not", "a", "job"]
    inv = verify.expected_inventory(exp, lines)
    assert any("submission 3" in p for p in inv["problems"])
    assert sum(1 for w in inv["worlds"] if w["method"] == "continuation_child") == 7


def test_every_submission_of_a_split_child_carries_the_same_typed_job():
    exp = Experiment.model_validate(plan())
    lines = ledger(exp, None)
    seq = max(line["seq"] for line in lines) + 1
    first = next(line for line in lines if line.get("seq") == 2 and "place" in line)
    lines += [{"event": "submitting", "seq": seq, "kind": "encounter_from",
               "place": {**first["place"], "job": {**first["place"]["job"], "child": True}, "entry": "continuation",
                         "parent": "run-2"}},
              {"event": "submitted", "seq": seq, "workflow_id": f"run-{seq}"}]
    inv = verify.expected_inventory(exp, lines)
    assert any("two methods or jobs" in p for p in inv["problems"]), inv["problems"]


# ---- C · the parent's recorded completion flags ------------------------------------------------------------------------

def flags(step, value):
    def tamper(out, store):
        rid, results = out[0]
        name = f"advance#{step}"
        if value == "missing":
            results[name].pop("done", None)
        else:
            results[name]["done"] = value
        return out
    return tamper


@pytest.mark.parametrize("step", [1, 2])
@pytest.mark.parametrize("value", ["missing", True, "false", 0])
def test_a_parent_completion_flag_missing_or_contradicting_its_state_withholds_every_child(step, value):
    exp = Experiment.model_validate(plan(seeds=[1]))          # k = 2: step 1 and step k
    r = FamilyRunner(exp, tamper=flags(step, value))
    (cfg,) = exp.world_configs()
    rows = asyncio.run(r.family(cfg))
    assert [s["fn"] for s in r.submitted] == ["encounter"]
    assert all(not c["ok"] and "done" in c["incomplete"] for c in rows["children"]), rows["children"][0]["incomplete"]


def test_a_terminal_parent_is_still_described_without_a_child():
    exp = Experiment.model_validate(plan(seeds=[1], continuations={"prefix": {"agent": "discharge_all",
                                                                              "decisions": 30},
                                                                   "children": [{"agent": LOCAL, "count": 1}]}))
    r = FamilyRunner(exp)
    (cfg,) = exp.world_configs()
    rows = asyncio.run(r.family(cfg))
    assert rows["parent"]["ended_before_k"] and [s["fn"] for s in r.submitted] == ["encounter"]


# ---- supplement · the family and the occurrence in the run's own inputs --------------------------------------------

def _args(d, key):
    return next(t for t in d["tasks"] if (t.get("key") or t.get("name")) == key)["params"]["inputs"]["__args__"]


PARENT_FAMILY = {"kind": "prefix_parent", "k": 2}
CHILD_FAMILY = {"kind": "child", "k": 2, "child": 1, "repetition": 2, "parent": "wf-parent"}


def _state_after(n):
    """The triage_desk world after n scripted decisions - a genuine checkpoint at decision n."""
    from planspiel import core
    from planspiel.scenarios import load, resolve
    e = load("triage_desk")
    st = e.initial_state(0, patients=3, doctors=1, spacing_min=10)
    for _ in range(n):
        obs = e.observations(st)
        d = st["decisions"] + 1
        st, _, _ = core.step(st, {p: resolve(e, {"triage": "by_pain", "doctor": "by_exam"}[core.who(p, e)["role"]], d,
                                             core.who(p, e)["role"], p)(o) for p, o in obs.items()}, e)
    return st


def _child_definition(family=None, kind="branch", branch_of="wf-parent", cut=2):
    """A child's definition from a genuine checkpoint after `cut` decisions of run `branch_of` - consistent with its
    family occurrence unless a case changes one side."""
    from planspiel import branch, core
    st = _state_after(cut)
    src = {"run": branch_of, "decision": cut, "state_hash": core.digest(st), "via": "step record",
           "read_back": True, "producer": core.engine_identity()}
    return branch.encounter_from.to_dict(st, {"triage": "by_pain", "doctor": LOCAL}, branch_of, cut, core.digest(st),
                                         kind, None, 2, "triage_desk", source=src,
                                         **({"family": family} if family is not None else {}))


def _parent_definition(family=None, limit=2):
    from planspiel import workflow as wf
    return wf.encounter.to_dict(0, {"triage": "by_pain", "doctor": "by_exam"}, None, None, None, None, limit,
                                "triage_desk", {"patients": 3, "doctors": 1, "spacing_min": 10},
                                **({"family": family} if family is not None else {}))


def test_a_family_runs_occurrence_is_an_input_of_its_first_step_and_of_nothing_sent_to_a_provider():
    d = _parent_definition(PARENT_FAMILY)
    assert _args(d, "admit")["family"] == PARENT_FAMILY
    c = _child_definition(CHILD_FAMILY)
    assert _args(c, "resume")["family"] == CHILD_FAMILY
    for definition in (d, c):
        text = json.dumps(definition["tasks"])
        assert text.count('"family"') == 1                        # the first step's input only - no model task
        assert "wf-parent" not in json.dumps(_model_templates(definition))


def _model_templates(d):
    out = []

    def walk(node):
        if isinstance(node, dict):
            if str(node.get("key") or node.get("name") or "").startswith("agent-"):
                out.append(node)
            for k in ("tasks", "loop", "task"):
                if k in node:
                    walk(node[k])
        elif isinstance(node, list):
            for x in node:
                walk(x)
    walk(d["tasks"])
    return out


def test_an_ordinary_run_records_no_family():
    d = _parent_definition()
    assert _args(d, "admit").get("family") is None
    assert _args(_child_definition(), "resume").get("family") is None


@pytest.mark.parametrize("family", [
    {"kind": "child", "k": 2, "child": True, "repetition": 1, "parent": "wf-parent"},
    {"kind": "child", "k": 2.0, "child": 1, "repetition": 1, "parent": "wf-parent"},
    {"kind": "child", "k": 2, "child": 1, "repetition": 1},
    {"kind": "prefix_parent", "k": 2, "child": 1},
    {"kind": "sibling", "k": 2},
    "child",
], ids=["boolean index", "float k", "no parent", "a parent with a child index", "unknown kind", "text"])
def test_a_malformed_family_input_is_refused_before_anything_is_built(family):
    with pytest.raises(ValueError):
        _child_definition(family)


def test_the_runner_sends_the_occurrence_with_every_submission_of_the_family():
    exp = Experiment.model_validate(plan(seeds=[1], max_moments=2, max_runs=20,
                                         continuations={"prefix": {"agent": "by_exam", "decisions": 1},
                                                        "children": [{"agent": LOCAL, "count": 2}]}))
    r = FamilyRunner(exp)
    (cfg,) = exp.world_configs()
    rows = asyncio.run(r.family(cfg))
    prun = rows["parent"]["runs"][0]
    assert r.submitted[0]["family"] == {"kind": "prefix_parent", "k": 1}
    by_child = {}
    for s in r.submitted[1:]:
        by_child.setdefault((s["family"]["child"], s["family"]["repetition"]), []).append(s)
    assert sorted(by_child) == [(1, 1), (1, 2)]
    for (i, rep), subs in by_child.items():
        assert len(subs) > 1                                     # a split chain: every segment carries it
        assert all(s["family"] == {"kind": "child", "k": 1, "child": i, "repetition": rep, "parent": prun}
                   for s in subs)


def test_an_ordinary_experiment_sends_no_family():
    from test_checkpoint_branches import CheckpointRunner, experiment
    r = CheckpointRunner(experiment())
    seen = []
    real = r._submit

    async def spy(fn, *args, **kw):
        seen.append(kw.get("family"))
        return await real(fn, *args, **{k: v for k, v in kw.items() if k != "family"})
    r._submit = spy
    (cfg,) = r.exp.world_configs()
    asyncio.run(r.world(cfg, "scan_now"))
    assert seen and all(f is None for f in seen)


@pytest.mark.parametrize("change", ["options", "cast"])
def test_a_later_childs_dispatch_differing_from_the_declared_plan_sends_no_child(change, monkeypatch):
    """The job builder itself altered - the outgoing and any expectation derived through it alike - while the declared
    plan stays unchanged: checked against the declared children, no child is sent."""
    exp = Experiment.model_validate(plan(seeds=[1]))
    real = Experiment.child_jobs

    def altered(self):
        jobs = real(self)
        last = jobs[-1]
        if change == "options":
            last["options"] = last["job"]["options"] = {"temperature": 0.9}
        else:
            last["cast"] = {"triage": "by_pain", "doctor": HOSTED}
        return jobs
    monkeypatch.setattr(Experiment, "child_jobs", altered)
    r = FamilyRunner(exp)
    (cfg,) = exp.world_configs()
    rows = asyncio.run(r.family(cfg))
    assert [s["fn"] for s in r.submitted] == ["encounter"]
    assert all(not c["ok"] and "declared" in c["incomplete"] for c in rows["children"]), rows["children"][0]["incomplete"]


def test_the_recorded_family_against_the_expected_occurrence():
    want = {"kind": "child", "k": 2, "child": 1, "repetition": 2, "parent": "run-1"}
    assert verify.family_problem(dict(reversed(list(want.items()))), want) is None      # reordered: the same
    assert "no recorded family" in verify.family_problem(None, want)
    assert "repetition" in verify.family_problem({**want, "repetition": 1}, want)
    assert "repetition" in verify.family_problem({**want, "repetition": 2.0}, want)
    assert "family" in verify.family_problem(want, None)                                 # outside a family: none
    assert verify.family_problem(None, None) is None



# ---- supplement · the occurrence bound to the run it is built on ---------------------------------------------------

BOUND_REFUSALS = {
    "a child occurrence naming another parent than its lineage": lambda: _child_definition(
        {**CHILD_FAMILY, "parent": "wf-other"}),
    "a child occurrence with another k than its cut": lambda: _child_definition({**CHILD_FAMILY, "k": 1}),
    "a prefix-parent occurrence on a restored run": lambda: _child_definition(PARENT_FAMILY),
    "a child occurrence on an initial run": lambda: _parent_definition(CHILD_FAMILY),
    "a prefix parent whose k is not its run's limit": lambda: _parent_definition({"kind": "prefix_parent", "k": 5},
                                                                                 limit=2),
}


@pytest.mark.parametrize("name", list(BOUND_REFUSALS))
def test_an_occurrence_that_contradicts_its_run_is_refused_before_anything_is_built(name):
    with pytest.raises(ValueError) as e:
        BOUND_REFUSALS[name]()
    assert "family" in str(e.value), str(e.value)


def test_a_later_segment_keeps_its_childs_original_parent_and_cut():
    """A continuation of a split child: its lineage names its predecessor and a later cut; its occurrence keeps the
    child's own parent and cut - accepted."""
    d = _child_definition(CHILD_FAMILY, kind="continuation", branch_of="wf-segment-1", cut=4)
    assert _args(d, "resume")["family"] == CHILD_FAMILY


def test_a_consistent_first_branch_and_parent_are_accepted():
    assert _args(_child_definition(CHILD_FAMILY), "resume")["family"] == CHILD_FAMILY
    assert _args(_parent_definition(PARENT_FAMILY), "admit")["family"] == PARENT_FAMILY


@pytest.mark.parametrize("extra", [{"parent": None}, {"child": None}, {"note": None}])
def test_an_extra_key_is_another_occurrence_even_when_null(extra):
    parent = {"kind": "prefix_parent", "k": 2}
    child = {"kind": "child", "k": 2, "child": 1, "repetition": 1, "parent": "run-1"}
    for want in (parent, child):
        if set(extra) <= set(want):
            continue
        problem = verify.family_problem({**want, **extra}, want)
        assert problem and "keys" in problem, problem
