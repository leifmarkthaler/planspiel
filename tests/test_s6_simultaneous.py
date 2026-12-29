"""S6 · valid simultaneous maps at collection. Two roles due at the same
moment have independent maps and indices: a decision instance or bound result is read against its own map's due list,
never another role's. Every valid cast - each role a script, a local or a hosted model, one or two subjects - passes;
an assigned agent missing, null or not text in a current due item stops the check (it cannot disable the
assigned-agent comparison). Fixtures: real Gleitzeit decision records (tests/provenance_runs.decide_model), the
packaged due, decide, bind and advance tasks, the graph's real task names."""
import copy
import itertools
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))
from provenance_runs import decide_model  # noqa: E402
from roles_world import build  # noqa: E402

from planspiel import names, trajectory, workflow  # noqa: E402
from planspiel.identity import compatibility  # noqa: E402

EXP = compatibility()
NAME, ROLES = "s6_simultaneous", ["red", "red_model"]
AGENTS = {"script": "first", "local": "ollama:m", "hosted": "openai:stack-hosted/m"}


def segment(red, red_model, subjects, damage=None):
    engine = build(NAME, ROLES, "subject", together=True, simultaneous=True)
    pre = workflow.admit.fn(5, NAME, {"subjects": subjects}, expected=EXP)
    results, parts, n = {"admit": pre}, [], 0
    for role, kind in zip(ROLES, (red, red_model)):
        agent = AGENTS[kind]
        due = workflow.due.fn(pre, role, agent, expected=EXP)
        if damage and role == ROLES[0]:
            damage(due)
        results[f"{names.due(role, True)}#1"] = due
        ds = []
        for j, item in enumerate(due):
            if kind == "script":
                d = workflow.decide.fn(copy.deepcopy(item), NAME, expected=EXP)
                results[f"{names.scripted_map(role, True)}#1[{j}]"] = d
            else:
                n += 1
                g = decide_model("w", f"t{n}", item, NAME, agent, '{"choice":"a"}')
                results[f"{names.decision(role)}#1[{j}]"] = g
                d = workflow.bind.fn(item, g, expected=EXP)
                results[f"{names.bind(role)}#1[{j}]"] = d
            ds.append(d)
        parts.append(ds)
    step = workflow.advance.fn(copy.deepcopy(pre), parts, expected=EXP, roles=ROLES)
    results.update({"advance#1": step, "course": copy.deepcopy(step)})
    ids = {k: f"aux{i}" for i, k in enumerate(results)}
    for k, v in results.items():
        if isinstance(v, dict) and isinstance(v.get("decision_id"), str):
            ids[k] = v["decision_id"].split("/", 1)[1]              # a model decision task's own id
    tasks = {k: {"task_id": v, "status": "completed", "name": k} for k, v in ids.items()}
    return engine, [{"run": "w", "results": results, "tasks": tasks, "status": "completed_with_warnings",
                     "state": step["state"]}]


CASTS = list(itertools.product(AGENTS, AGENTS, (1, 2)))


@pytest.mark.parametrize("red, red_model, subjects", CASTS, ids=[f"{a}-{b}-{n}" for a, b, n in CASTS])
def test_every_valid_simultaneous_cast_passes_collection(red, red_model, subjects):
    engine, segs = segment(red, red_model, subjects)
    v = trajectory.check(segs, engine, NAME, allow_prefix=True)
    assert v["ok"], v


@pytest.mark.parametrize("damage", ["missing", "null", "not text"])
@pytest.mark.parametrize("kind", ["script", "local"])
def test_a_due_item_without_its_assigned_agent_stops_a_current_check(kind, damage):
    how = {"missing": lambda due: due[0].pop("agent"), "null": lambda due: due[0].__setitem__("agent", None),
           "not text": lambda due: due[0].__setitem__("agent", 7)}[damage]
    engine, segs = segment(kind, "script", 1)
    # the due result as collected names no usable agent (the decision itself was made with the assigned one)
    how(segs[0]["results"][f"{names.due(ROLES[0], True)}#1"])
    v = trajectory.check(segs, engine, NAME, allow_prefix=True)
    assert not v["ok"] and "agent" in v["problem"], v


BOTH = [("script", "script"), ("script", "local"), ("local", "script"), ("local", "hosted"), ("hosted", "hosted")]


@pytest.mark.parametrize("red, red_model", BOTH, ids=[f"{a}-{b}" for a, b in BOTH])
def test_both_clients_accept_a_valid_simultaneous_cast(red, red_model, monkeypatch):
    from types import SimpleNamespace
    import asyncio
    import gleitzeit as gz
    from planspiel import branch
    from planspiel.experiment import Experiment, Runner
    engine, segs = segment(red, red_model, 2)
    seg = segs[0]
    cast = {"red": AGENTS[red], "red_model": AGENTS[red_model]}

    class Collected(Runner):                            # the experiment client: a bare gz.Run, no run result
        async def _submit(self, fn, *a, **k):
            return gz.Run(seg["run"], seg["status"], seg["tasks"], copy.deepcopy(seg["results"])), 0.01
    e = Experiment.model_validate(dict(name="sim", scenario=NAME, role="red", agents=[cast["red"]],
                                       cast={"red_model": cast["red_model"]}, seeds=[5], worlds={"subjects": [2]},
                                       max_moments=1, max_runs=1))
    (cfg,) = e.world_configs()
    row = asyncio.run(Collected(e).world(cfg, cast["red"]))
    # the experiment marks a one-run unfinished world incomplete by its run limit, not by the evidence
    assert row["incomplete"] is None or "max_runs" in row["incomplete"], row["incomplete"]
    run = SimpleNamespace(workflow_id=seg["run"], tasks=seg["tasks"], status=seg["status"], errors={},
                          result=seg["results"]["course"])
    monkeypatch.setattr(workflow.encounter, "run", lambda *a, **k: run)

    async def results(rid, *a, **k):
        return copy.deepcopy(seg["results"])
    monkeypatch.setattr(branch, "task_results", results)
    workflow.run_world(5, cast, scenario=NAME, world={"subjects": 2}, max_runs=1, max_moments=1)   # a prefix stop
