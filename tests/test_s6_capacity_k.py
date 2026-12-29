"""S6 · H-3 extended: an unfinished run holds exactly the moments its submitted capacity K allowed (the cases
s6_bare and s6_survivor). A moment can vanish from a run with no trace - its step, due
list and decisions all absent - and a loop copy can end at the last step kept; the only independent evidence is the K
submitted for that run (initial and restored capacities can differ). Both clients record the K of every submission -
originals, continuations, checkpoint branches and full reruns - and the one check requires an unfinished run to hold
exactly K steps; a world that ended earlier is shorter legitimately. A completed later model step or its preparation
(prompt, form, request, model, read, check) is evidence of an attempted moment too; a skipped or unrelated task is not.
Fixtures: the packaged task functions behind the stand-in service, one run's returned records altered."""
import asyncio
import copy
import itertools
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from service_stand_in import ServiceRunner, causal  # noqa: E402

import gleitzeit as gz  # noqa: E402
from planspiel import names, trajectory  # noqa: E402
from planspiel.experiment import intervention_jobs  # noqa: E402
from planspiel.scenarios import load  # noqa: E402


class Vanishing(ServiceRunner):
    """The run submitted `target`-th loses every trace of its last moment; its loop copy skipped or ending at the last
    step kept."""
    def __init__(self, exp, target, skipped, mode="removed"):
        super().__init__(exp)
        self.target, self.skipped, self.mode = target, skipped, mode

    async def _submit(self, *a, **k):
        raw, wall = await super()._submit(*a, **k)
        data, tasks, wid, status = raw.results, raw.tasks, raw.workflow_id, raw.status
        n = len([x for x in data if x.startswith("advance#")])
        last = n
        if len(self.sent) == self.target and self.mode == "removed" and n > 1:
            for name in [x for x in data if f"#{n}" in x]:
                del data[name], tasks[name]
            last = n - 1
        if len(self.sent) == self.target and self.skipped:
            status = "completed_with_skips"
            tasks["course"] = {"task_id": f"{wid}-course", "status": "skipped"}
        else:
            data["course"] = copy.deepcopy(data[f"advance#{last}"])
            tasks["course"] = {"task_id": f"{wid}-course", "status": "completed"}
        self.store[wid], self.tasks[wid] = copy.deepcopy(data), copy.deepcopy(tasks)
        return gz.Run(wid, status, tasks, data), wall


CASES = list(itertools.product(("complete", "removed"), (True, False), (1, 2, 3)))


@pytest.mark.parametrize("mode, skipped, target", CASES,
                         ids=[f"{m}-{'skip' if s else 'short copy'}-run {t}" for m, s, t in CASES])
def test_a_run_short_of_its_submitted_capacity_is_not_continued(mode, skipped, target):
    exp = causal(2, max_runs=6, worlds={"patients": [6]})
    (cfg,) = exp.world_configs()
    r = Vanishing(exp, target, skipped, mode)
    row = asyncio.run(r.world(cfg, exp.agents[0]))
    if mode == "complete":
        assert row["ok"] and len(r.sent) == 3 and row["moments"] == 6
    else:
        assert not row["ok"] and len(r.sent) == target, (row["incomplete"], r.sent)     # nothing submitted past it
        assert "capacity" in row["incomplete"] or "K" in row["incomplete"]


def test_a_branch_and_its_full_rerun_are_held_to_their_submitted_capacity():
    exp = causal(1, max_runs=8)
    r = Vanishing(exp, 0, False, "complete")
    (cfg,) = exp.world_configs()
    o = asyncio.run(r.world(cfg, exp.agents[0]))
    (j,) = intervention_jobs([o], exp.interventions, [])
    # the branch's first run (one moment of K = 1) given back without its moment
    r.mode, r.target = "removed-all", len(r.sent) + 1
    original = Vanishing._submit

    async def emptied(self, *a, **k):
        got, wall = await original(self, *a, **k)
        if len(self.sent) == self.target:
            for name in [x for x in got.results if "#" in x or x == "course"]:
                got.results.pop(name, None)
                got.tasks.pop(name, None)
            self.store[got.workflow_id] = copy.deepcopy(got.results)
        return got, wall
    r._submit = emptied.__get__(r)
    n = len(r.sent)
    br, full = asyncio.run(r.pair(j))
    assert not br["ok"] and "not started" in full["incomplete"] and len(r.sent) == n + 1, (br["incomplete"], r.sent)


def one_run_segment(extra=None, status="completed"):
    """A real first run of a model-free world cut at K = 1, its K recorded; `extra`: later-moment task names."""
    exp = causal(1, max_runs=1)
    r = Vanishing(exp, 0, False, "complete")
    (cfg,) = exp.world_configs()
    asyncio.run(r.world(cfg, exp.agents[0]))
    wid = r.sent[0][0]
    data, tasks = copy.deepcopy(r.store[wid]), copy.deepcopy(r.tasks[wid])
    for i, (name, task_status) in enumerate(extra or []):
        tasks[name] = {"task_id": f"later{i}", "status": task_status}
        if task_status == "completed":
            data[name] = {"stand-in": True}
    return [{"run": wid, "status": status, "results": data, "tasks": tasks, "state": None, "K": 1}]


STEP = names.decision("patient")
LATER = {
    "a completed later model step": [(f"{STEP}_model#2[0]", "completed")],
    "its preparation": [(f"{names.prompt('patient')}#2[0]", "completed"), (f"{names.form('patient')}#2[0]", "completed"),
                        (f"{STEP}_request#2[0]", "completed")],
    "a later bound result": [(f"{names.bind('patient')}#2[0]", "completed")],
    "a later decision instance": [(f"{STEP}#2[0]", "completed")],
}
NOT_EVIDENCE = {"an unrelated task": [("other#2[0]", "completed")],
                "a skipped later model step": [(f"{STEP}_model#2[0]", "skipped")]}


@pytest.mark.parametrize("case", list(LATER))
def test_completed_later_model_work_is_evidence_of_an_attempted_moment(case):
    v = trajectory.check(one_run_segment(LATER[case]), load("causal_reference"), "causal_reference", allow_prefix=True)
    assert not v["ok"] and "beyond its last step" in v["problem"], v


@pytest.mark.parametrize("case", list(NOT_EVIDENCE))
def test_unrelated_or_skipped_tasks_are_not(case):
    v = trajectory.check(one_run_segment(NOT_EVIDENCE[case], "completed_with_skips"), load("causal_reference"),
                         "causal_reference", allow_prefix=True)
    assert v["ok"], v


def test_a_world_that_ended_before_its_capacity_is_complete():
    segs = one_run_segment()
    segs[0]["K"] = 90                                    # submitted far larger than the world needed
    exp = causal(90, max_runs=1)
    r = Vanishing(exp, 0, False, "complete")
    (cfg,) = exp.world_configs()
    row = asyncio.run(r.world(cfg, exp.agents[0]))
    assert row["ok"] and len(r.sent) == 1                 # ended in its one run, shorter than K
