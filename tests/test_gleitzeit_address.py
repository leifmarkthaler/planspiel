"""Every run Planspiel starts goes to the configured Gleitzeit (GLEITZEIT_API_URL) - the same server its
verification reads from. Gleitzeit 0.5.8's builder ignores the variable and goes to localhost:8000
unless api_url is passed (F12, fixed in Gleitzeit 0.5.9) - so Planspiel passes it on every submission."""
import asyncio

import pytest

pytest.importorskip("gleitzeit")
from planspiel import branch, experiment, workflow  # noqa: E402

ADDRESS = "http://gleitzeit.example:9999"


class Seen:
    def __init__(self, result=None):
        self.calls, self.result = [], result

    def run(self, *args, **kwargs):
        self.calls.append(kwargs.get("api_url"))
        return self.result

    async def run_async(self, *args, **kwargs):
        self.calls.append(kwargs.get("api_url"))
        return self.result


def test_the_experiment_runner_submits_to_the_configured_gleitzeit(monkeypatch):
    monkeypatch.setattr(branch, "API", ADDRESS)
    fn = Seen(result="run")
    runner = experiment.Runner.__new__(experiment.Runner)
    runner.gate, runner.snapshot, runner.encounter = asyncio.Semaphore(1), None, None
    run, _ = asyncio.run(runner._submit(fn, 1, 2))
    assert run == "run" and fn.calls == [ADDRESS]


def test_a_world_run_submits_to_the_configured_gleitzeit(monkeypatch):
    class Run:
        workflow_id, status, result = "wf-1", "failed", None
    monkeypatch.setattr(branch, "API", ADDRESS)
    seen = Seen(result=Run())
    monkeypatch.setattr(workflow, "encounter", seen)
    with pytest.raises(RuntimeError, match="failed"):
        workflow.run_world(1, "mri_now")
    assert seen.calls == [ADDRESS]


def test_no_submission_is_left_without_an_address():
    """Every builder call in the package passes api_url (a source check: a new call site must too)."""
    import os
    import re
    root = os.path.dirname(experiment.__file__)
    offenders = []
    for name in sorted(os.listdir(root)):
        if not name.endswith(".py"):
            continue
        text = open(os.path.join(root, name)).read()
        for m in re.finditer(r"\b(\w+)\.(run|run_async|submit|submit_async)\(", text):
            if m.group(1) in ("core", "asyncio", "subprocess", "self", "uvicorn"):
                continue
            depth, i = 1, m.end()
            while depth and i < len(text):
                depth += {"(": 1, ")": -1}.get(text[i], 0)
                i += 1
            if "api_url=" not in text[m.end():i]:
                offenders.append(f"{name}: {m.group(0)}")
    assert not offenders, offenders
