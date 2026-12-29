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

    def to_dict(self, *args, **kwargs):                  # S4b: capacity is counted from the definition built
        from planspiel.workflow import encounter
        return getattr(encounter, "__wrapped_real__", None).to_dict(*args, **kwargs)

    async def run_async(self, *args, **kwargs):
        self.calls.append(kwargs.get("api_url"))
        return self.result


class FakeClient:
    """Gleitzeit's client, recording the address it was made for and what it was asked."""
    made, log = [], []

    def __init__(self, address, **kwargs):
        FakeClient.made.append(address)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def submit_workflow(self, definition):
        FakeClient.log.append("submit")

        class R:
            workflow_id = "wf-42"
        return R()

    async def wait_for_workflow(self, wid, timeout=None):
        FakeClient.log.append(("wait", wid))

        class S:
            status = "completed"
        return S()

    async def get_workflow_tasks(self, wid):
        return []


def test_the_experiment_runner_submits_to_the_configured_gleitzeit(monkeypatch, tmp_path):
    """The runner submits through branch.submit_and_collect to the configured address (F12), and notes the
    run's id in its submission record before it waits for the run (F6/F7)."""
    import json
    monkeypatch.setattr(branch, "API", ADDRESS)
    monkeypatch.setattr(branch, "GleitzeitClient", FakeClient)
    FakeClient.made, FakeClient.log = [], []

    class Definition:
        name = "encounter"

        def to_dict(self, *args, **kwargs):
            return {"name": "encounter", "tasks": [], "args": list(args)}
    exp = experiment.Experiment.model_validate({"name": "a", "seeds": [1], "agents": ["scan_now"]})
    record = tmp_path / "submissions.jsonl"
    runner = experiment.Runner(exp, None, str(record))
    run, _ = asyncio.run(runner._submit(Definition(), 1, 2))
    assert run.workflow_id == "wf-42" and FakeClient.made == [ADDRESS]
    lines = [json.loads(line) for line in record.read_text().splitlines()]
    assert [x["event"] for x in lines] == ["submitting", "submitted", "collected"] and lines[1]["workflow_id"] == "wf-42"
    assert lines[2]["status"] == "completed"                       # how the wait for it ended


def test_a_world_run_submits_to_the_configured_gleitzeit(monkeypatch):
    class Run:
        workflow_id, status, result = "wf-1", "failed", None
    monkeypatch.setattr(branch, "API", ADDRESS)
    seen = Seen(result=Run())
    seen.__class__.__wrapped_real__ = workflow.encounter
    real = workflow.encounter
    monkeypatch.setattr(workflow, "encounter", seen)
    monkeypatch.setattr(Seen, "to_dict", lambda self, *a, **k: real.to_dict(*a, **k), raising=False)
    with pytest.raises(RuntimeError, match="failed"):
        workflow.run_world(1, "scan_now")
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
