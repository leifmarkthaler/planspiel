"""S6 · an incomplete run is never a continuation source (H-3). Before a
run is continued - or returned as a valid prefix - the one completeness check requires progress from an unfinished
start (also for the first, only run) and refuses evidence of a moment attempted beyond the run's last step (a due list,
a decision instance or a bound result of a later iteration). Each case is collected by both clients: the experiment
runner (a bare gz.Run, no run result) and run_world (with Gleitzeit's run result), both continuing dynamically from
what they collected (the stand-in runs the real continuation), so a repeated step would show as a further submission.
Fixtures: the packaged task functions behind the stand-in service; one run's returned records altered."""
import asyncio
import copy
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from service_stand_in import ServiceRunner, causal  # noqa: E402

import gleitzeit as gz  # noqa: E402
from planspiel import branch, workflow  # noqa: E402
from planspiel.experiment import world_of  # noqa: E402


class Damaging(ServiceRunner):
    """The stand-in service, the run `target` given back damaged as `mode` says; the loop copy (course) as Gleitzeit
    records it unless the mode drops or skips it."""
    def __init__(self, exp, mode, target):
        super().__init__(exp)
        self.mode, self.target = mode, target

    async def _submit(self, *a, **k):
        raw, wall = await super()._submit(*a, **k)
        data, tasks, wid, status = raw.results, raw.tasks, raw.workflow_id, raw.status
        n = len([x for x in data if x.startswith("advance#")])
        damaged = wid == self.target
        if not damaged or self.mode in ("clean", "trailing, course kept"):
            data["course"] = copy.deepcopy(data[f"advance#{n}"])
            tasks["course"] = {"task_id": f"{wid}-course", "status": "completed"}
        elif self.mode.endswith("skipped"):
            status = "completed_with_skips"
            tasks["course"] = {"task_id": f"{wid}-course", "status": "skipped"}
        if damaged:
            if self.mode.startswith("zero"):
                for name in [x for x in data if "#" in x]:
                    del data[name], tasks[name]
            if self.mode.startswith("trailing"):
                del data[f"advance#{n}"], tasks[f"advance#{n}"]
            if self.mode.startswith("listed"):
                del data[f"advance#{n}"]
        self.store[wid], self.tasks[wid] = copy.deepcopy(data), copy.deepcopy(tasks)
        return gz.Run(wid, status, tasks, data), wall


MODES = {"clean": True, "no course": True, "course skipped": True, "trailing, course kept": False,
         "listed, course skipped": False, "zero, no course": False, "zero, course skipped": False,
         "trailing, no course": False, "trailing, course skipped": False}


def runner_case(mode, target):
    exp = causal(2, max_runs=4)
    (cfg,) = exp.world_configs()
    r = Damaging(exp, mode, target)
    row = asyncio.run(r.world(cfg, exp.agents[0]))
    return row, r


def submissions_after(r, target):
    ids = [w for w, _, _ in r.sent]
    return ids[ids.index(target) + 1:] if target in ids else []


@pytest.mark.parametrize("target", ["w01", "w02"], ids=["initial run", "restored run"])
@pytest.mark.parametrize("mode", list(MODES))
def test_the_experiment_client(mode, target):
    row, r = runner_case(mode, target)
    assert row["ok"] is MODES[mode], (mode, target, row["incomplete"])
    if not MODES[mode]:
        assert submissions_after(r, target) == [], (mode, target, r.sent)      # nothing past the defective run


def run_world_case(mode, target, monkeypatch, max_runs=4):
    exp = causal(2, max_runs=max_runs)
    (cfg,) = exp.world_configs()
    r = Damaging(exp, mode, target)

    def submit(fn):
        def run(*args, **kwargs):
            got, _ = asyncio.run(r._submit(fn, *args[:9], keys=kwargs.get("keys"), source=kwargs.get("source")))
            last = max([int(x.split("#")[1]) for x in got.results if x.startswith("advance#")], default=0)
            true_end = r._last_true_state                         # Gleitzeit's own result of the run
            return SimpleNamespace(workflow_id=got.workflow_id, status=got.status, tasks=got.tasks, errors={},
                                   results=got.results, result={"state": true_end})
        return run
    original = ServiceRunner._submit

    async def keep_end(self, fn, *args, **kwargs):
        got, wall = await original(self, fn, *args, **kwargs)
        n = max([int(x.split("#")[1]) for x in got.results if x.startswith("advance#")], default=0)
        self._last_true_state = got.results[f"advance#{n}"]["state"] if n else (
            got.results.get("resume") or got.results["admit"])["state"]
        return got, wall
    monkeypatch.setattr(ServiceRunner, "_submit", keep_end)
    monkeypatch.setattr(workflow.encounter, "run", submit(r.encounter))
    monkeypatch.setattr(branch.encounter_from, "run", submit(r.encounter_from))

    async def results(wid, *a, **k):
        return copy.deepcopy(r.store[wid])
    monkeypatch.setattr(branch, "task_results", results)
    try:
        workflow.run_world(cfg["seed"], exp.agents[0], scenario=exp.scenario, world=world_of(cfg), max_runs=max_runs,
                           max_moments=2)
        return True, r
    except (RuntimeError, ValueError) as exc:
        return False, r


@pytest.mark.parametrize("target", ["w01", "w02"], ids=["initial run", "restored run"])
@pytest.mark.parametrize("mode", list(MODES))
def test_the_direct_client(mode, target, monkeypatch):
    ok, r = run_world_case(mode, target, monkeypatch)
    assert ok is MODES[mode], (mode, target)
    if not MODES[mode]:
        assert submissions_after(r, target) == [], (mode, target, r.sent)


def test_an_intended_nonempty_prefix_stays_allowed(monkeypatch):
    ok, r = run_world_case("clean", "none", monkeypatch, max_runs=1)          # run_world's run limit: a prefix
    assert ok and len(r.sent) == 1
