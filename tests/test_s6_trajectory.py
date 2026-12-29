"""S6 · one trajectory completeness check. planspiel.trajectory.check, called by
workflow.run_world and by the experiment runner alike, checks a world's runs: a consistent checkpoint, an unbroken
chain, every due key decided, progress, every listed step's result present, the final state equal to the final
step's, an intended prefix stop allowed, a run with skips accepted only when the evidence is complete. The five-case
control runs on both clients with the same verdict. Fixtures: a world's real runs, made by the packaged task
functions behind the stand-in service (tests/service_stand_in.py), then given back by a stand-in Gleitzeit to either
client - altered in a case (an injected fault)."""
import asyncio
import copy
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))
import adjudication_desk  # noqa: E402,F401
from service_stand_in import ServiceRunner, experiment  # noqa: E402

from planspiel import branch, trajectory, workflow  # noqa: E402
from planspiel.experiment import Runner  # noqa: E402
from planspiel.scenarios import load  # noqa: E402

DESK = "adjudication_desk"
OK_STATUSES = ("completed", "completed_with_warnings", "completed_with_skips")


def desk(max_runs=16):
    return experiment(scenario=DESK, agents=["step"], seeds=[0], worlds={"subjects": [2], "budget": [3]},
                      max_moments=1, max_runs=max_runs)


def chain():
    """The original world's runs as the service holds them: [{"run", "status", "results", "tasks", "state"}]."""
    e = desk()
    r = ServiceRunner(e)
    (cfg,) = e.world_configs()
    o = asyncio.run(r.world(cfg, "step"))
    assert o["ok"] and len(o["runs"]) >= 3
    out = []
    for i, rid in enumerate(o["runs"]):
        res = copy.deepcopy(r.store[rid])
        last = max((int(n.split("#")[1]) for n in res if n.startswith("advance#")), default=0)
        final = res[f"advance#{last}"]["state"] if last else (res.get("resume") or res["admit"])["state"]
        out.append({"run": rid, "status": "completed" if final["done"] else "completed_with_warnings",
                    "results": res, "tasks": copy.deepcopy(r.tasks[rid]), "state": final})
    return out


def case(name):
    runs = chain()
    if name == "clean":
        pass
    elif name == "changed child previous hash":
        runs[1]["results"]["advance#1"]["record"]["previous_state_hash"] = "sha256:" + "0" * 64
    elif name == "child repeats the prefix":
        runs[1]["results"] = {n: v for n, v in runs[1]["results"].items() if not n.startswith(("advance#", "due",
                                                                                               "decide"))}
        runs[1]["tasks"] = {n: t for n, t in runs[1]["tasks"].items() if n in runs[1]["results"]}
        runs[1]["state"] = runs[1]["results"]["resume"]["state"]
    elif name == "skips, complete evidence":
        runs[0]["status"] = "completed_with_skips"
    elif name == "skips, incomplete evidence":
        runs[0]["status"] = "completed_with_skips"
        name_ = next(n for n in runs[0]["results"] if names.decision_instance(n))
        del runs[0]["results"][name_]
    elif name == "final advance missing":
        last = runs[-1]
        n = max(int(k.split("#")[1]) for k in last["results"] if k.startswith("advance#"))
        del last["results"][f"advance#{n}"]                   # listed in the run's tasks, its result missing
    return runs


EXPECTED = {"clean": True, "changed child previous hash": False, "child repeats the prefix": False,
            "skips, complete evidence": True, "skips, incomplete evidence": False, "final advance missing": False}


@pytest.mark.parametrize("name", list(EXPECTED))
def test_the_check_on_the_five_cases(name):
    v = trajectory.check(case(name), load(DESK), DESK)
    assert v["ok"] is EXPECTED[name], v
    assert (v["problem"] is None) is EXPECTED[name]


def test_an_intended_prefix_stop_is_allowed_only_as_one():
    runs = chain()[:2]
    assert not trajectory.check(runs, load(DESK), DESK)["ok"]                     # the world did not end
    v = trajectory.check(runs, load(DESK), DESK, allow_prefix=True)
    assert v["ok"] and v["stop"] == "prefix"


def as_run(seg):
    run = SimpleNamespace(workflow_id=seg["run"], status=seg["status"], results=seg["results"], tasks=seg["tasks"],
                          ok=seg["status"] in OK_STATUSES, errors={})
    run.result = {"state": seg["state"]}
    return run


class Replaying(Runner):
    """The experiment runner's client against a stand-in Gleitzeit that gives back prepared runs in order."""
    def __init__(self, exp, runs):
        super().__init__(exp)
        self.prepared = [as_run(s) for s in runs]

    async def _submit(self, fn, *args, **kwargs):
        return self.prepared.pop(0), 0.01


def runner_verdict(runs):
    e = desk(max_runs=len(runs))
    r = Replaying(e, runs)
    (cfg,) = e.world_configs()
    row = asyncio.run(r.world(cfg, "step"))
    return row["ok"], row["incomplete"]


def run_world_verdict(runs, monkeypatch):
    prepared = [as_run(s) for s in runs]
    store = {s["run"]: s["results"] for s in runs}
    monkeypatch.setattr(workflow.encounter, "run", lambda *a, **k: prepared.pop(0))
    monkeypatch.setattr(branch.encounter_from, "run", lambda *a, **k: prepared.pop(0))

    async def results(rid, *a, **k):
        return copy.deepcopy(store[rid])
    monkeypatch.setattr(branch, "task_results", results)
    try:
        workflow.run_world(0, "step", scenario=DESK, world={"subjects": 2, "budget": 3}, max_runs=len(runs),
                           max_moments=1)
        return True, None
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def incremental(runs):
    """The verdict as a client reaches it: each prefix checked before it is continued, the first failure stands."""
    for j in range(1, len(runs) + 1):
        v = trajectory.check(runs[:j], load(DESK), DESK, allow_prefix=j < len(runs))
        if not v["ok"]:
            return v
    return v


@pytest.mark.parametrize("name", list(EXPECTED))
def test_both_clients_give_the_checks_verdict(name, monkeypatch):
    v = incremental(case(name))
    assert v["ok"] is EXPECTED[name]
    a_ok, a_why = runner_verdict(case(name))
    b_ok, b_why = run_world_verdict(case(name), monkeypatch)
    assert a_ok is b_ok is v["ok"], (a_why, b_why, v)
    if not v["ok"]:
        assert v["problem"] in a_why and v["problem"] in b_why


# ---------------------------------------------------------------- the runs as the client collects them

import gleitzeit as gz  # noqa: E402


def with_course(runs):
    """Each run's loop result as Gleitzeit records it: the course task's result is its final step's."""
    for s in runs:
        last = max((int(n.split("#")[1]) for n in s["results"] if n.startswith("advance#")), default=0)
        if last:
            s["results"]["course"] = copy.deepcopy(s["results"][f"advance#{last}"])
            s["tasks"]["course"] = {"status": "completed", "task_id": f"{s['run']}-course"}
    return runs


def collected(runs):
    """The runs with Gleitzeit's result of each run only in its course result (the bare gz.Run _collect gives)."""
    return [{**s, "state": None} for s in runs]


def mutate(name):
    runs = with_course(chain())
    child = runs[1]["results"]
    adv = child["advance#1"]
    rec = adv["record"]
    if name == "the course result altered":
        child["course"]["state"]["clock"] += 1
    elif name == "the course result is an earlier step":
        child["course"]["state"] = copy.deepcopy(runs[1]["results"]["resume"]["state"])
    elif name == "the course record's hash altered":
        child["course"]["record"]["resulting_state_hash"] = "sha256:" + "a" * 64
    elif name == "a null provenance entry":
        runs[1]["status"] = "completed_with_skips"
        for a in rec["agents"]:
            rec["agents"][a] = None
    elif name == "an empty provenance entry":
        for a in rec["agents"].values():
            a.clear()
    elif name == "a provenance moment that is not the record's":
        for a in rec["agents"].values():
            a["moment"] = 78
    elif name == "a provenance actor that is not the key":
        for a in rec["agents"].values():
            a["actor"] = "unassigned"
    elif name == "a decision number of true":
        runs[0]["results"]["advance#1"]["record"]["decision"] = True
    elif name == "no applied actions":
        del rec["applied_actions"]
    elif name == "a step whose task is not listed":
        runs[1]["tasks"].pop("advance#1")
    elif name == "a skipped step":
        runs[1]["status"] = "completed_with_skips"
        runs[1]["tasks"]["advance#1"]["status"] = "skipped"
    elif name == "empty applied actions":
        rec["applied_actions"].clear()
    elif name == "no due result":
        for n in [n for n in child if n.startswith("due")]:
            del child[n]
    elif name == "an empty first run of an unfinished world":
        first = runs[0]
        for n in [n for n in first["results"] if "#" in n or n == "course"]:
            del first["results"][n]
        first["tasks"] = {n: t for n, t in first["tasks"].items() if n in first["results"]}
    return runs


COLLECTED = ["the course result altered", "the course result is an earlier step", "the course record's hash altered",
             "a null provenance entry", "an empty provenance entry", "a provenance moment that is not the record's",
             "a provenance actor that is not the key", "a decision number of true", "no applied actions",
             "a step whose task is not listed", "a skipped step", "empty applied actions", "no due result",
             "an empty first run of an unfinished world"]


def test_a_collected_clean_world_is_accepted_with_and_without_the_runs_result():
    assert trajectory.check(with_course(chain()), load(DESK), DESK)["ok"]
    assert trajectory.check(collected(with_course(chain())), load(DESK), DESK)["ok"]


@pytest.mark.parametrize("name", COLLECTED)
def test_collected_runs_that_do_not_hold_are_refused_by_the_check(name):
    v = trajectory.check(collected(mutate(name)), load(DESK), DESK)
    assert not v["ok"] and v["problem"], (name, v)


class Collected(Replaying):
    """The experiment client against prepared runs given back as the bare gz.Run branch._collect returns."""
    def __init__(self, exp, runs):
        Runner.__init__(self, exp)
        self.prepared = [gz.Run(s["run"], s["status"], s["tasks"], s["results"]) for s in runs]


@pytest.mark.parametrize("name", ["clean"] + COLLECTED)
def test_both_clients_agree_on_collected_runs(name, monkeypatch):
    runs = with_course(chain()) if name == "clean" else mutate(name)
    assert gz.Run("x", "completed", {}, {}).result is None                     # the bare Run carries no result
    e = desk(max_runs=len(runs))
    r = Collected(e, copy.deepcopy(runs))
    (cfg,) = e.world_configs()
    try:
        row = asyncio.run(r.world(cfg, "step"))
        a_ok, a_why = row["ok"], row["incomplete"]
    except Exception as exc:  # noqa: BLE001
        a_ok, a_why = None, f"{type(exc).__name__}: {exc}"
    b_ok, b_why = run_world_verdict(copy.deepcopy(runs), monkeypatch)
    assert a_ok is b_ok and a_ok is (name == "clean"), (name, a_why, b_why)
    assert "Error" not in (a_why or "")[:20]                                    # a refusal, never an internal error


# ---------------------------------------------------------------- equal prompts and answers: the task ids decide
# (the case s6_equal). A fully consistent swap is invisible at reduction; at collection each mapped
# decision task has its own id, so the one check binds each model decision to its task (provenance.binding_problems).

from planspiel import names  # noqa: E402
from planspiel.identity import compatibility  # noqa: E402
from provenance_runs import decide_model  # noqa: E402
from roles_world import build  # noqa: E402

EQUAL, ROLE, SEL = "s6_equal_desk", "duty", "ollama:m"


def equal_world(variant):
    engine = build(EQUAL, [ROLE], "subject", together=True, simultaneous=True)
    engine.observe = lambda state, k: {"role": "common", "subject": "common", "asked": 0}
    exp_ = compatibility()
    admit = workflow.admit.fn(3, EQUAL, {"subjects": 2}, expected=exp_)
    due = workflow.due.fn(admit, ROLE, SEL, expected=exp_)
    wid = "w-equal"
    items = [decide_model(wid, f"unique{i}", item, EQUAL, SEL, '{"choice":"a"}') for i, item in enumerate(due)]
    assert items[0]["proposal"] == items[1]["proposal"]
    assert items[0]["hashes"]["prompt_sha256"] == items[1]["hashes"]["prompt_sha256"]
    j = [1, 0] if variant == "swap inputs" else [0, 1]
    bindings = [workflow.bind.fn(due[i], copy.deepcopy(items[j[i]]), expected=exp_) for i in (0, 1)]
    step = workflow.advance.fn(copy.deepcopy(admit), copy.deepcopy([bindings]), expected=exp_, roles=[ROLE])
    record = step["record"]
    keys = sorted(record["agents"])
    d = [f"{names.decision(ROLE)}#1[{i}]" for i in (0, 1)]
    b = [f"{names.bind(ROLE)}#1[{i}]" for i in (0, 1)]
    results = {"admit": admit, f"{names.due(ROLE, False)}#1": due, d[0]: items[0], d[1]: items[1],
               b[0]: bindings[0], b[1]: bindings[1], "advance#1": step, "course": copy.deepcopy(step)}
    ids = {k: f"aux{n}" for n, k in enumerate(results)}
    ids[d[0]], ids[d[1]] = "unique0", "unique1"
    agents = record["agents"]
    if variant == "swap records":
        for f in ("decision_id", "task"):
            agents[keys[0]][f], agents[keys[1]][f] = agents[keys[1]][f], agents[keys[0]][f]
    elif variant == "swap bound results":
        results[b[0]], results[b[1]] = results[b[1]], results[b[0]]
    elif variant == "swap task ids":
        ids[d[0]], ids[d[1]] = ids[d[1]], ids[d[0]]
    elif variant == "swap decision results":
        results[d[0]], results[d[1]] = results[d[1]], results[d[0]]
    elif variant == "a decision result dropped":
        del results[d[1]], ids[d[1]]
    elif variant == "no adjudication input":
        del agents[keys[1]]["adjudication_input"]
    elif variant == "another reason":
        agents[keys[1]]["reason"] = {"stage": "completion", "scenario": None,
                                     "rejection": {"stage": "completion", "reason": "bad"}}
    elif variant == "another adjudication input":
        agents[keys[1]]["adjudication_input"] = {"choice": "b"}
    tasks = {k: {"task_id": v, "name": k, "status": "completed"} for k, v in ids.items()}
    status = "completed"
    if variant == "a decision task skipped":
        tasks[d[1]]["status"], status = "skipped", "completed_with_skips"
    return engine, [{"run": wid, "results": results, "status": status, "tasks": tasks, "state": None}]


EQUAL_CASES = ["positive", "swap inputs", "swap records", "swap bound results", "swap task ids",
               "swap decision results", "a decision result dropped", "no adjudication input", "another reason",
               "another adjudication input", "a decision task skipped"]


@pytest.mark.parametrize("variant", EQUAL_CASES)
def test_equal_content_is_bound_by_its_task_ids_at_collection(variant):
    engine, segments = equal_world(variant)
    v = trajectory.check(segments, engine, EQUAL)
    assert v["ok"] is (variant == "positive"), (variant, v)


@pytest.mark.parametrize("variant", EQUAL_CASES)
def test_neither_client_continues_on_an_equal_content_mismatch(variant, monkeypatch):
    engine, segments = equal_world(variant)
    seg = segments[0]
    expected = variant == "positive"
    # the experiment client: a bare gz.Run, its loop result in the course task only
    e = experiment(scenario=EQUAL, role=ROLE, agents=[SEL], seeds=[3], worlds={"subjects": [2]}, max_moments=1,
                   max_runs=1)
    r = Collected(e, [seg])
    (cfg,) = e.world_configs()
    row = asyncio.run(r.world(cfg, SEL))
    assert row["ok"] is expected, (variant, row["incomplete"])
    # the direct client: run_world on the same run - with its loop result, as workflow's .run() gives it
    prepared = [as_run({**seg, "state": seg["results"]["course"]["state"]})]
    monkeypatch.setattr(workflow.encounter, "run", lambda *a, **k: prepared.pop(0))

    async def results(rid, *a, **k):
        return copy.deepcopy(seg["results"])
    monkeypatch.setattr(branch, "task_results", results)
    try:
        workflow.run_world(3, SEL, scenario=EQUAL, world={"subjects": 2}, max_runs=1, max_moments=1)
        ok = True
    except Exception as exc:  # noqa: BLE001
        ok, why = False, str(exc)
    assert ok is expected, variant
