"""Runtime refusals in experiment results (0.5.5, S4b correction, item 5). A run that fails because a moment's pending
keys exceed their bound (a named Planspiel capacity refusal, raised before the map expands) leaves an incomplete row
that says so - the refusal, which task, which run (a continuation included) - with its run ids and capacity records
kept. A failure at a Gleitzeit run limit is told apart (the server's limits may differ from the fixed deployment
profile Planspiel plans with); any other failure reads as before."""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_runner import FakeRun, simulate  # noqa: E402

from planspiel import branch  # noqa: E402
from planspiel.experiment import Experiment, Runner  # noqa: E402
from planspiel.scenarios import load  # noqa: E402

REFUSAL = ("[TASK_EXECUTION_FAILED] Python execution failed: ValueError: Planspiel capacity refusal: role 'triage' "
           "has 2 pending decision keys at moment 1 - more than its declared maximum 1; the map was not expanded")


class ErrorRun(FakeRun):
    def __init__(self, status, results, errors):
        super().__init__(status, results)
        self.errors = errors


def runner_with(monkeypatch, exp, runs):
    queue = list(runs)

    async def submit(definition, **k):
        return queue.pop(0)
    monkeypatch.setattr(branch, "submit_and_collect", submit)
    return Runner(exp)


def triage_experiment():
    return Experiment(name="rows", scenario="triage_desk", seeds=[0],
                      worlds={"patients": [2], "spacing_min": [0], "doctors": [1]}, role="triage",
                      agents=["ollama:triage-urgent"], cast={"doctor": "by_exam"}, max_pending={"triage": 1})


def test_a_refusal_at_the_first_moment_is_in_the_row(monkeypatch):
    e = triage_experiment()
    start = load("triage_desk").initial_state(0, patients=2, spacing_min=0, doctors=1)
    run = ErrorRun("failed", {"admit": {"state": start}}, {"due-s6-triage#1": REFUSAL})
    r = runner_with(monkeypatch, e, [run])
    (cfg,) = e.world_configs()
    row = asyncio.run(r.world(cfg, "ollama:triage-urgent"))
    assert "Planspiel capacity refusal: role 'triage' has 2 pending decision keys" in row["incomplete"]
    assert "due-s6-triage#1" in row["incomplete"] and run.workflow_id in row["incomplete"]
    assert row["capacity_refusal"].startswith("Planspiel capacity refusal") and row["capacity"]
    assert row["runs"] == [run.workflow_id]


def test_a_refusal_on_a_continuation_is_in_the_row(monkeypatch):
    e = Experiment(name="rows", seeds=[4], agents=["scan_now"], max_moments=1)
    (cfg,) = e.world_configs()
    eng = load("illness_x")
    first = simulate(eng.initial_state(cfg["seed"], patients=cfg.get("patients", 1)), "scan_now", 1)
    assert first.status == "completed_with_warnings"
    second = ErrorRun("failed", {}, {"due#1": REFUSAL.replace("role 'triage'", "role 'patient'")})
    r = runner_with(monkeypatch, e, [first, second])
    row = asyncio.run(r.world(cfg, "scan_now"))
    assert "continuation" in row["incomplete"] and "Planspiel capacity refusal" in row["incomplete"]
    assert row["runs"] == [first.workflow_id, second.workflow_id] and len(row["capacity"]) == 2


def test_a_generic_failure_reads_as_before(monkeypatch):
    e = Experiment(name="rows", seeds=[4], agents=["scan_now"])
    (cfg,) = e.world_configs()
    start = load("illness_x").initial_state(cfg["seed"], patients=cfg.get("patients", 1))
    run = ErrorRun("failed", {"admit": {"state": start}}, {"advance#1": "ZeroDivisionError: x"})
    row = asyncio.run(runner_with(monkeypatch, e, [run]).world(cfg, "scan_now"))
    assert row["incomplete"] == f"run {run.workflow_id}: failed" and row["capacity_refusal"] is None


def test_a_gleitzeit_run_limit_is_told_apart(monkeypatch):
    e = Experiment(name="rows", seeds=[4], agents=["scan_now"])
    (cfg,) = e.world_configs()
    start = load("illness_x").initial_state(cfg["seed"], patients=cfg.get("patients", 1))
    run = ErrorRun("failed", {"admit": {"state": start}},
                   {"decide": "the map would add 9 tasks - the run would have 50, at most 44"})
    row = asyncio.run(runner_with(monkeypatch, e, [run]).world(cfg, "scan_now"))
    assert "Gleitzeit run limit" in row["incomplete"] and "deployment profile" in row["incomplete"]
    assert row["capacity_refusal"] is None
