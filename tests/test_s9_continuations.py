"""S9: a bounded scripted parent and model children from its checkpoint (`continuations`). The family is declared
on its own - a prefix naming a scripted agent and k decisions, children naming an agent or a whole cast, their
settings and a count - and every unsupported combination is refused before anything runs. The parent is one scripted
run of exactly k transitions, never shortened or split; before any child is submitted the parent is read back,
proved at k and every child bound to its plan and its own parent; children start fresh from the checkpoint by
encounter_from, each repetition distinct. Offline: Gleitzeit is stood in by the kernel."""
import asyncio
import copy
import itertools
import json
import os
import sys

import pytest
import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))

from forced_provenance import annotate, due_list  # noqa: E402
from planspiel import core, verify  # noqa: E402
from planspiel.experiment import Experiment, Runner, read_file  # noqa: E402
from planspiel.identity import engine_identity  # noqa: E402
from planspiel.scenarios import resolve  # noqa: E402
from planspiel.settings import read_yaml  # noqa: E402

LOCAL, HOSTED = "ollama:small-test", "openai:stack-hosted/synthetic-model"
STAND_IN = {"doctor": "by_exam", "triage": "by_pain"}        # what the kernel plays for a model in these tests


def plan(**extra):
    base = {"name": "family", "scenario": "triage_desk", "role": "doctor", "cast": {"triage": "by_pain"},
            "seeds": [1, 2],
            "continuations": {"prefix": {"agent": "by_exam", "decisions": 2},
                              "children": [{"agent": LOCAL, "options": {"temperature": 0}, "count": 2},
                                           {"agent": HOSTED, "options": {HOSTED: {"temperature": 1}}, "count": 1},
                                           {"cast": {"triage": LOCAL, "doctor": "by_exam"}, "count": 1}]}}
    return {**base, **extra}


def family(**extra):
    return {**plan()["continuations"], **extra}


def validated(p, how="python", tmp_path=None):
    if how == "python":
        return Experiment.model_validate(p)
    if how == "yaml":
        return Experiment.model_validate(read_yaml(yaml.safe_dump(p)))
    f = tmp_path / "e.yml"
    f.write_text(yaml.safe_dump(p))
    return Experiment.model_validate(read_file(str(f)))


HOW = ["python", "yaml"]


# ---- 1 · the family declared: accepted, kept, distinct --------------------------------------------------------------

@pytest.mark.parametrize("how", HOW)
def test_the_family_is_accepted_and_kept(how):
    exp = validated(plan(), how)
    out = exp.model_dump(mode="json", exclude_none=True)
    assert out["continuations"]["prefix"] == {"agent": "by_exam", "decisions": 2}
    assert [c["count"] for c in out["continuations"]["children"]] == [2, 1, 1]
    assert exp.agents == []                                 # the family names its own agents


def test_every_child_occurrence_is_its_own_planned_world_even_with_identical_inputs():
    exp = Experiment.model_validate(plan(continuations=family(children=[
        {"agent": LOCAL, "count": 2}, {"agent": LOCAL, "count": 1}])))
    jobs = exp.child_jobs()
    assert [(j["child"], j["repetition"]) for j in jobs] == [(1, 1), (1, 2), (2, 1)]
    assert len({j["suffix"] for j in jobs}) == 3
    assert jobs[0]["cast"] == jobs[2]["cast"] == {"triage": "by_pain", "doctor": LOCAL}
    ids = exp.family_world_ids()
    assert len(ids) == len(set(ids)) == 2 * (1 + 3)         # two seeds: one parent and three children each


def test_the_planned_casts_are_the_parent_and_every_child():
    exp = Experiment.model_validate(plan())
    casts = exp.planned_casts()
    assert {"triage": "by_pain", "doctor": "by_exam"} in casts
    assert {"triage": "by_pain", "doctor": LOCAL} in casts and {"triage": "by_pain", "doctor": HOSTED} in casts
    assert {"triage": LOCAL, "doctor": "by_exam"} in casts


def test_each_child_records_its_own_assignment_settings_and_policy():
    exp = Experiment.model_validate(plan(reader="compat-v0", constraints="omit"))
    jobs = exp.child_jobs()
    assert jobs[0]["options"] == {"temperature": 0} and jobs[2]["options"] == {HOSTED: {"temperature": 1}}
    assert jobs[3]["options"] is None
    assert all(j["decision"] == {"reader": "compat-v0", "constraints": "omit"} for j in jobs)


# ---- 2 · refused before anything runs ---------------------------------------------------------------------------------

BAD_NUMBERS = [0, -1, None, False, True, "1", 1.0, 1.9, [], {}]


def refusals():
    yield "alongside agents", plan(agents=["by_exam"]), "agents"
    yield "with branching", plan(branching={"of_agents": ["by_exam"], "depths": [0.5], "alternatives": ["discharge_all"]}), "branching"
    yield "with interventions", plan(interventions={"of_agents": ["by_exam"], "depths": [0.5],
                                                    "actions": [{"discharge": True}]}), "interventions"
    yield "a preview", plan(preview=True, seeds=[1]), "preview"
    yield "experiment options", plan(options={"temperature": 0}), "options"
    yield "an analysis", plan(analysis={"primary": "x"}), "analysis"
    yield "a model parent", plan(continuations=family(prefix={"agent": LOCAL, "decisions": 2})), "scripted"
    yield "a switch parent", plan(continuations=family(prefix={"agent": "by_exam>discharge_all@1", "decisions": 2})), "scripted"
    yield "a model in the parent's cast", plan(cast={"triage": LOCAL}), "scripted"
    yield "an unknown parent", plan(continuations=family(prefix={"agent": "nobody", "decisions": 2})), "nobody"
    for v in BAD_NUMBERS:
        yield f"k {v!r}", plan(continuations=family(prefix={"agent": "by_exam", "decisions": v})), "decisions"
        yield f"second count {v!r}", plan(continuations=family(children=[
            plan()["continuations"]["children"][0], {"agent": HOSTED, "count": v}])), "count"
    yield "no children", plan(continuations=family(children=[])), "children"
    yield "a child with agent and cast", plan(continuations=family(children=[
        {"agent": LOCAL, "cast": {"triage": LOCAL, "doctor": LOCAL}, "count": 1}])), "agent or a cast"
    yield "a child with neither", plan(continuations=family(children=[{"count": 1}])), "agent or a cast"
    yield "a child cast missing a role", plan(continuations=family(children=[
        {"cast": {"doctor": LOCAL}, "count": 1}])), "triage"
    yield "an unsupported route, last", plan(continuations=family(children=[
        plan()["continuations"]["children"][0], {"agent": "local:x", "count": 1}])), "local:x"
    yield "a child's settings reach none of its models", plan(continuations=family(children=[
        {"agent": "discharge_all", "options": {"temperature": 0}, "count": 1}])), "settings"
    yield "a child's settings for another selector", plan(continuations=family(children=[
        {"agent": LOCAL, "options": {HOSTED: {"temperature": 0}}, "count": 1}])), "settings"
    yield "an unknown key in the prefix", plan(continuations=family(prefix={"agent": "by_exam", "decisions": 2,
                                                                          "k": 2})), "k"
    yield "an unknown key in a child", plan(continuations=family(children=[{"agent": LOCAL, "count": 1,
                                                                           "seed": 3}])), "seed"
    yield "an unknown key in the family", plan(continuations={**family(), "parents": 2}), "parents"
    yield "over capacity", plan(max_moments=1), "capacity"


@pytest.mark.parametrize("how", HOW)
@pytest.mark.parametrize("name, p, word", list(refusals()), ids=[r[0] for r in refusals()])
def test_an_unsupported_family_is_refused_by_name(name, p, word, how):
    with pytest.raises(ValueError) as e:
        validated(p, how)
    reason = reason_of(e.value)
    assert "continuations" in reason and word in reason, reason[:400]


def reason_of(exc):
    """The refusal itself: pydantic's text without the input it echoes ([type=..., input_value=...])."""
    import re
    return re.sub(r"\[type=[^\]]*\]?", "", str(exc))


@pytest.mark.parametrize("how", HOW)
def test_k_at_the_parents_capacity_is_accepted_and_just_over_it_refused(how):
    exp = validated(plan(), how)
    k_max = min(exp.parent_capacity(cfg)["K"] for cfg in exp.world_configs())
    at = validated(plan(continuations=family(prefix={"agent": "by_exam", "decisions": k_max})), how)
    assert at.continuations.prefix.decisions == k_max
    with pytest.raises(ValueError) as e:
        validated(plan(continuations=family(prefix={"agent": "by_exam", "decisions": k_max + 1})), how)
    assert "capacity" in reason_of(e.value) and "continuations" in reason_of(e.value)


# ---- 3 · the runner: one bounded parent, proved, then the children -----------------------------------------------------

_ids = itertools.count(1)


class FakeRun:
    def __init__(self, status, results):
        self.workflow_id = f"wf-{next(_ids)}"
        self.status, self.results = status, results
        self.tasks = {n: {"task_id": f"{self.workflow_id}-{n}", "status": "completed"} for n in results}

    @property
    def ok(self):
        return self.status in ("completed", "completed_with_warnings")


def scripted(cast):
    """A model in a cast played by the kernel's stand-in script (offline: no model)."""
    if isinstance(cast, dict):
        return {r: (STAND_IN[r] if ":" in a else a) for r, a in cast.items()}
    return cast


def simulate(engine, start, cast, max_moments, first="admit", lineage=None, scenario=None):
    results, state = {first: {"state": start, "scenario": scenario, "engine": engine_identity()}}, start
    if lineage is not None:
        results["lineage"] = lineage
        results[first]["origin"] = lineage["checkpoint_hash"]
    play = scripted(cast)
    for i in range(1, max_moments + 1):
        if state["done"]:
            break
        obs = engine.observations(state)
        n = state["decisions"] + 1
        def spec(p):
            role = core.who(p, engine)["role"]
            return resolve(engine, play[role] if isinstance(play, dict) else play, n, role, p)
        state, _, record = core.step(state, {p: spec(p)(o) for p, o in obs.items()}, engine)
        annotate(record, play, None, engine)
        results[f"due#{i}"] = due_list(record)
        for j, actor in enumerate(record["decided"]):
            results[f"decide#{i}[{j}]"] = {"actor": actor, "action": record["proposed_actions"][actor]}
        results[f"advance#{i}"] = {"state": state, "record": record, "done": state["done"], "scenario": scenario}
    return FakeRun("completed" if state["done"] else "completed_with_warnings", results)


class FamilyRunner(Runner):
    """Runner with Gleitzeit replaced by the kernel; every submission and readback kept."""

    def __init__(self, exp, unsealed=(), parent_status=None, tamper=None):
        super().__init__(exp)
        self.store, self.submitted, self.read = {}, [], []
        self.unsealed, self.parent_status, self.tamper = set(unsealed), parent_status, tamper

    async def _submit(self, fn, *args, keys=None, source=None, **more):
        engine = self.engine
        if fn is self.encounter:
            seed, cast, _, _, _, options, max_moments, scenario, world = args
            self.submitted.append({"fn": "encounter", "cast": cast, "options": options, "K": max_moments,
                                   **({"family": more["family"]} if "family" in more else {})})
            run = simulate(engine, engine.initial_state(seed, **world), cast, max_moments, scenario=scenario)
            if self.parent_status:
                run.status = self.parent_status
        else:
            state, cast, branch_of, after, cp_hash, kind, options, max_moments, scenario = args[:9]
            self.submitted.append({"fn": "encounter_from", "cast": cast, "options": options, "kind": kind,
                                   "branch_of": branch_of, "after": after, "checkpoint": cp_hash, "K": max_moments,
                                   "source": source, **({"family": more["family"]} if "family" in more else {})})
            run = simulate(engine, state, cast, max_moments, first="resume", scenario=scenario,
                           lineage={"kind": kind, "branch_of": branch_of, "after_decision": after,
                                    "checkpoint_hash": cp_hash, "source": source})
        self.store[run.workflow_id] = run.results
        seq, submitted, collected = self._recorded("encounter" if fn is self.encounter else "encounter_from")
        submitted(run.workflow_id)                 # noted as the real _submit notes it
        collected(run.workflow_id, run.status)
        return run, 0.01

    async def _sources(self, run_ids):
        self.read.append(list(run_ids))
        out = [(rid, copy.deepcopy(self.store[rid])) for rid in run_ids]
        if self.tamper:
            out = self.tamper(out, self.store)
        return out

    async def _seals(self, run_ids):
        return {rid: {"verified": rid not in self.unsealed, "graph": {"verified": True},
                      "evidence": {"status": "verified" if rid not in self.unsealed else "mismatch"}}
                for rid in run_ids}


def run_family(exp, **kw):
    r = FamilyRunner(exp, **kw)
    (cfg, *_) = exp.world_configs()
    rows = asyncio.run(r.family(cfg))
    return r, rows


def test_one_bounded_scripted_parent_then_every_child_from_its_proved_checkpoint():
    exp = Experiment.model_validate(plan(seeds=[1]))
    r, rows = run_family(exp)
    k = exp.continuations.prefix.decisions
    parent = rows["parent"]
    assert r.submitted[0]["fn"] == "encounter" and r.submitted[0]["K"] == k                # exactly k, one run
    assert r.submitted[0]["cast"] == {"triage": "by_pain", "doctor": "by_exam"} and r.submitted[0]["options"] is None
    assert [s["fn"] for s in r.submitted[1:]] == ["encounter_from"] * 4                     # no replay, no prefix
    assert parent["ok"] and parent["method"] == "prefix_parent" and parent["moments"] == k and len(parent["runs"]) == 1
    state_k = parent["steps"][k - 1]["state"]
    assert r.read[0] == parent["runs"]                       # the parent read back by its own run id, before children
    for s in r.submitted[1:]:
        assert s["kind"] == "branch" and s["branch_of"] == parent["runs"][0] and s["after"] == k
        assert s["checkpoint"] == core.digest(state_k) and s["source"]["decision"] == k
    assert [s["options"] for s in r.submitted[1:]] == [{"temperature": 0}, {"temperature": 0},
                                                      {HOSTED: {"temperature": 1}}, None]
    assert [s["cast"]["doctor"] for s in r.submitted[1:4]] == [LOCAL, LOCAL, HOSTED]
    assert r.submitted[4]["cast"] == {"triage": LOCAL, "doctor": "by_exam"}
    children = rows["children"]
    assert [c["id"] for c in children] == [parent["id"] + s for s in ("/c1r1", "/c1r2", "/c2r1", "/c3r1")]
    assert all(c["method"] == "continuation_child" and c["parent"] == parent["id"] and c["after_decision"] == k
               for c in children)
    assert children[0]["runs"] != children[1]["runs"]        # identical inputs, two occurrences


@pytest.mark.parametrize("status", ["failed", "cancelled"])
def test_a_failed_parent_spends_no_child(status):
    exp = Experiment.model_validate(plan(seeds=[1]))
    r, rows = run_family(exp, parent_status=status)
    assert [s["fn"] for s in r.submitted] == ["encounter"]
    assert all(not c["ok"] and "no child" in c["incomplete"] for c in rows["children"])


def test_an_unsealed_parent_spends_no_child():
    exp = Experiment.model_validate(plan(seeds=[1]))
    r = FamilyRunner(exp)
    r.unsealed = {"wf-any"}
    r._seals = lambda ids: asyncio.sleep(0, {i: {"verified": False} for i in ids})
    (cfg,) = exp.world_configs()
    rows = asyncio.run(r.family(cfg))
    assert [s["fn"] for s in r.submitted] == ["encounter"]
    assert all(not c["ok"] and "seal" in c["incomplete"] for c in rows["children"])


def drop_last_step(out, store):
    rid, results = out[0]
    last = max(int(n.split("#")[1]) for n in results if n.startswith("advance#"))
    results.pop(f"advance#{last}")
    return out


def other_parent(out, store):
    """The readback of another run with the same content under another id."""
    rid, results = out[0]
    return [("wf-somebody-else", results)]


@pytest.mark.parametrize("tamper, word", [(drop_last_step, "decision"), (other_parent, "run")],
                         ids=["an incomplete readback", "another run's records"])
def test_a_parent_not_proved_at_k_spends_no_child(tamper, word):
    exp = Experiment.model_validate(plan(seeds=[1]))
    r, rows = run_family(exp, tamper=tamper)
    assert [s["fn"] for s in r.submitted] == ["encounter"]
    assert all(not c["ok"] and word in c["incomplete"] for c in rows["children"]), rows["children"][0]["incomplete"]


def test_a_world_that_ends_before_k_is_described_and_has_no_child():
    exp = Experiment.model_validate(plan(seeds=[1], continuations=family(prefix={"agent": "discharge_all",
                                                                                 "decisions": 30})))
    r, rows = run_family(exp)
    assert [s["fn"] for s in r.submitted] == ["encounter"]
    p = rows["parent"]
    assert p["moments"] < 30 and p["incomplete"] is None and p["ended_before_k"] is True
    assert all(not c["ok"] and "ended at decision" in c["incomplete"] for c in rows["children"])


def test_a_later_childs_capacity_failure_spends_on_no_child(monkeypatch):
    exp = Experiment.model_validate(plan(seeds=[1]))
    r = FamilyRunner(exp)
    real = r._capacity
    calls = []

    def capacity(path, cast, plans=None, **at):
        calls.append(path)
        if path == "restored" and len([c for c in calls if c == "restored"]) == 3:
            raise ValueError("capacity: no complete moment fits")
        return real(path, cast, plans, **at)
    monkeypatch.setattr(r, "_capacity", capacity)
    (cfg,) = exp.world_configs()
    rows = asyncio.run(r.family(cfg))
    assert [s["fn"] for s in r.submitted] == ["encounter"]
    assert all(not c["ok"] and "capacity" in c["incomplete"] for c in rows["children"])


def test_a_child_bound_to_another_plan_spends_nothing(monkeypatch):
    exp = Experiment.model_validate(plan(seeds=[1]))
    r = FamilyRunner(exp)
    jobs = exp.child_jobs()
    jobs[1] = {**jobs[1], "options": {"temperature": 5}}
    monkeypatch.setattr(r, "_child_jobs", lambda: jobs)
    (cfg,) = exp.world_configs()
    rows = asyncio.run(r.family(cfg))
    assert [s["fn"] for s in r.submitted] == ["encounter"]
    assert all(not c["ok"] and "plan" in c["incomplete"] for c in rows["children"])


def test_children_continue_past_their_run_limit_with_their_own_settings():
    exp = Experiment.model_validate(plan(seeds=[1], max_moments=2, max_runs=20,
                                         continuations=family(prefix={"agent": "by_exam", "decisions": 1})))
    r, rows = run_family(exp)
    child = rows["children"][0]
    assert child["ok"] and len(child["runs"]) > 1
    conts = [s for s in r.submitted if s.get("kind") == "continuation"]
    assert conts and {json.dumps(s["options"], sort_keys=True) for s in conts} <= {
        json.dumps(j["options"], sort_keys=True) for j in exp.child_jobs()}
    first = [s for s in r.submitted if s.get("kind") == "branch"][0]
    later = [s for s in conts if s["branch_of"] == child["runs"][0]]
    assert later and later[0]["options"] == first["options"] == {"temperature": 0}


# ---- 4 · the expected inventory: parent and child occurrences -----------------------------------------------------------

def ledger(exp, rows_of, k=None):
    """A submission record as the runner writes it, for the planned family of each world."""
    lines, seq = [], 0
    for cfg in exp.world_configs():
        pid = exp.family_world_ids(cfg)[0]
        seq += 1
        parent_run = f"run-{seq}"
        lines += [{"event": "submitting", "seq": seq, "kind": "encounter",
                   "place": {"world": pid, "method": "prefix_parent", "job": {"k": exp.continuations.prefix.decisions},
                             "entry": "initial", "parent": None, "k": None, "checkpoint": None,
                             "cast": exp.parent_cast(), "K": exp.continuations.prefix.decisions}},
                  {"event": "submitted", "seq": seq, "workflow_id": parent_run}]
        for j in exp.child_jobs():
            seq += 1
            lines += [{"event": "submitting", "seq": seq, "kind": "encounter_from",
                       "place": {"world": pid + j["suffix"], "method": "continuation_child", "job": j["job"],
                                 "entry": "branch", "parent": parent_run, "k": k or exp.continuations.prefix.decisions,
                                 "checkpoint": "sha256:x", "cast": j["cast"], "K": 3}},
                      {"event": "submitted", "seq": seq, "workflow_id": f"run-{seq}"}]
    return lines


def test_the_inventory_places_parents_and_every_child_occurrence():
    exp = Experiment.model_validate(plan())
    inv = verify.expected_inventory(exp, ledger(exp, None))
    methods = sorted(w["method"] for w in inv["worlds"])
    assert methods.count("prefix_parent") == 2 and methods.count("continuation_child") == 8
    assert not [p for p in inv["problems"] if "not checked" not in p], inv["problems"]


def at_seq(seq, **change):
    """The submission `seq`'s noted place changed (the first world: 1 its parent, 2 to 5 its children; 6 the second
    world's parent)."""
    return lambda ls: [{**x, "place": {**x["place"], **change}} if x.get("seq") == seq and "place" in x else x
                       for x in ls]


@pytest.mark.parametrize("damage, word", [
    (lambda ls: [x for x in ls if x.get("seq") != 3], "planned, not in the submission record"),
    (at_seq(2, parent="run-6"), "parent"),
    (at_seq(2, k=1), "decision"),
    (at_seq(2, cast={"triage": "by_pain", "doctor": HOSTED}), "cast"),
    (at_seq(1, K=99), "K"),
], ids=["a child missing", "the other parent", "another cut", "another assignment", "the parent's K"])
def test_the_inventory_names_a_wrong_child_or_parent(damage, word):
    exp = Experiment.model_validate(plan())
    inv = verify.expected_inventory(exp, damage(ledger(exp, None)))
    assert any(word in p for p in inv["problems"]), inv["problems"]


# ---- 5 · the experiment run: the family recorded, nothing else run --------------------------------------------------

def test_run_experiment_runs_each_worlds_family_and_records_it(tmp_path, monkeypatch):
    from planspiel import branch
    from planspiel import experiment as x
    exp = Experiment.model_validate(plan())
    made = []

    class Recording(FamilyRunner):
        def __init__(self, exp, snapshot=None, submissions=None):
            FamilyRunner.__init__(self, exp)
            self.snapshot, self.submissions = snapshot, submissions
            made.append(self)

    async def verified(ids, **kw):
        return {i: {"verified": True, "graph": {"verified": True}, "evidence": {"status": "verified"}} for i in ids}
    monkeypatch.setattr(x, "Runner", Recording)
    monkeypatch.setattr(branch, "verify_runs", verified)
    summary = asyncio.run(x.run_experiment(exp, str(tmp_path), submissions=str(tmp_path / "s.jsonl")))
    (r,) = made
    fam = summary["continuations"]
    assert fam["prefix"] == {"agent": "by_exam", "decisions": 2} and fam["parents"] == 2
    assert fam["children"] == {"planned": 8, "complete": 8, "withheld": []}
    assert [s["fn"] for s in r.submitted].count("encounter") == 2                    # the two parents only
    rows = [json.loads(line) for line in (tmp_path / "runs.jsonl").read_text().splitlines()]
    assert sorted({row["method"] for row in rows}) == ["continuation_child", "prefix_parent"]
    assert summary["worlds"] == 2 and summary["complete_worlds"] == 2
    lines = [json.loads(line) for line in (tmp_path / "s.jsonl").read_text().splitlines()]
    inv = verify.expected_inventory(exp, lines)
    assert not inv["problems"], inv["problems"][:3]


# ---- 6 · the approval bound: parent work and child work apart ------------------------------------------------------

def test_the_execution_bound_counts_one_bounded_run_per_parent_and_each_child_occurrence():
    from planspiel.experiment import execution_bound
    exp = Experiment.model_validate(plan(max_runs=3))
    b = execution_bound(exp)
    k, cap = exp.continuations.prefix.decisions, exp.moment_cap()
    assert b["jobs"]["prefix_parents"] == 2 and b["jobs"]["continuation_children"] == 8
    assert b["worlds"] == 2
    assert b["submitted_workflows_at_most"] == 2 * 1 + 8 * 3
    assert b["decision_moments_at_most"] == 2 * k + 8 * 3 * cap
    assert b["model_decisions_at_most"] > 0 and b["provider_requests_at_most"] == "unknown"


def test_a_scripted_family_bounds_no_model_work():
    from planspiel.experiment import execution_bound
    exp = Experiment.model_validate(plan(continuations=family(children=[{"agent": "discharge_all", "count": 2}])))
    b = execution_bound(exp)
    ordinary = execution_bound(Experiment.model_validate({k: v for k, v in plan(agents=["by_exam"]).items()
                                                          if k != "continuations"}))
    assert b["model_decisions_at_most"] == 0 and b["logical_decisions_at_most"] > 0
    # the requests as for an ordinary scripted plan of the scenario (its informants answer through models)
    assert b["provider_requests_at_most"] == ordinary["provider_requests_at_most"]


# ---- 7 · Studio and the command line ------------------------------------------------------------------------------

STUDIO_MODEL = json.load(open(os.path.join(os.path.dirname(__file__), "..", "experiments", "models",
                                           "declared-treatment.json")))
STUDIO_FAMILY = """name: studio-family
seeds: [0, 1]
worlds:
  patients: [4]
continuations:
  prefix: {agent: d_treat_none, decisions: 1}
  children:
    - {agent: d_treat_all, count: 2}
    - {agent: d_treat_high, count: 1}
"""


def test_studio_checks_a_family_and_its_run_plan_counts_parents_and_children():
    from planspiel.studio import execution
    raw, problems = execution.check_experiment(STUDIO_FAMILY, STUDIO_MODEL)
    assert not problems and raw["continuations"]["prefix"] == {"agent": "d_treat_none", "decisions": 1}
    p = execution.plan({"experiment": raw, "model": STUDIO_MODEL}, "run")
    assert p["family"] == {"parents": 2, "children": 6, "prefix": {"agent": "d_treat_none", "decisions": 1}}
    assert p["runs_at_most"] == p["bound"]["submitted_workflows_at_most"] == 2 + 6 * p["max_runs"]
    assert p["branch_jobs"] == 0 and p["intervention_jobs"] == 0


def test_a_studio_preview_of_a_family_is_refused_not_run_as_another_design():
    from planspiel.studio import execution
    raw, _ = execution.check_experiment(STUDIO_FAMILY, STUDIO_MODEL)
    with pytest.raises(ValueError) as e:
        execution.plan({"experiment": raw, "model": STUDIO_MODEL}, "preview")
    assert "continuations: not with preview" in reason_of(e.value)


def test_studio_refuses_an_unsupported_family_before_a_snapshot():
    from planspiel.studio import execution
    raw, problems = execution.check_experiment(STUDIO_FAMILY + "agents: [d_treat_all]\n", STUDIO_MODEL)
    assert raw is None and any("continuations: not with agents" in p for p in problems), problems


def test_the_command_line_runs_a_family_file_and_keeps_it(tmp_path, monkeypatch):
    from planspiel import experiment as x
    f = tmp_path / "family.yml"
    f.write_text(yaml.safe_dump(plan(seeds=[1])))
    seen = []

    async def fake_run(exp, out, snapshot=None, submissions=None):
        seen.append(exp)
        return {"experiment": exp.name, "checks": [], "worlds": 1, "complete_worlds": 1}
    monkeypatch.setattr(x, "run_experiment", fake_run)
    monkeypatch.setattr(x, "markdown", lambda s, educational=False: "")
    with pytest.raises(SystemExit) as e:
        x.main([str(f), "--out", str(tmp_path / "out"), "--allow-dirty"])
    assert e.value.code == 0
    (exp,) = seen
    assert exp.continuations.prefix.decisions == 2 and len(exp.child_jobs()) == 4
    kept = yaml.safe_load((tmp_path / "out" / "experiment.yaml").read_text())
    assert kept["continuations"] == plan()["continuations"]


def test_the_command_line_refuses_an_unsupported_family_before_running(tmp_path, monkeypatch):
    from planspiel import experiment as x
    f = tmp_path / "family.yml"
    f.write_text(yaml.safe_dump(plan(agents=["by_exam"])))
    monkeypatch.setattr(x, "run_experiment", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ran")))
    with pytest.raises(Exception) as e:
        x.main([str(f), "--out", str(tmp_path / "out"), "--allow-dirty"])
    assert "continuations: not with agents" in reason_of(e.value)


def test_the_approval_page_shows_the_family_it_approves(tmp_path, monkeypatch):
    from planspiel.studio.source import to_source
    from test_studio import TestClient, create_app
    from test_studio_execution import ADDRESS, Launcher, _snapshot
    monkeypatch.setenv("GLEITZEIT_API_URL", ADDRESS)
    results = tmp_path / "results"
    results.mkdir()
    c = TestClient(create_app([str(results)], workspace=str(tmp_path / "ws"), launcher=Launcher()))
    c.headers.update({"origin": "http://127.0.0.1", "x-csrf-token": c.csrf})
    draft = c.post("/drafts", data={"start": "blank"}, follow_redirects=False).headers["location"].rsplit("/", 1)[1]
    r = c.post(f"/drafts/{draft}/save", data={"source": to_source(STUDIO_MODEL), "title": "Family", "revision": "1",
                                             "experiment": STUDIO_FAMILY})
    assert "Saved - revision 2" in r.text
    page = c.get(f"/snapshots/{_snapshot(c, draft)}").text
    assert "Continuation family" in page and "2 parents" in page and "6 child occurrences" in page
    assert "d_treat_none" in page and "1 decision" in page
