"""Execution from Studio: snapshot -> approval -> start, everything in Gleitzeit."""
import json
import os
import re
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_studio import TOKEN, TestClient, create_app  # noqa: E402

from planspiel import core  # noqa: E402
from planspiel.studio import execution  # noqa: E402
from planspiel.studio.source import to_source  # noqa: E402
from planspiel.studio.workspace import Workspace, WorkspaceError  # noqa: E402

HERE = os.path.dirname(__file__)
MODEL = json.load(open(os.path.join(HERE, "..", "experiments", "models", "declared-treatment.json")))
ADDRESS = "http://gleitzeit.example:9999"
EXPERIMENT = """name: studio-trial
seeds: {start: 0, stop: 5}
worlds:
  patients: [4]
agents: [d_treat_none, d_treat_all]
branching:
  of_agents: [d_treat_none]
  depths: [0.5]
  alternatives: [d_treat_high]
max_moments: 40
"""


class Launcher:
    """Stands in for starting the supervisor: records the execution folder and its launch.json."""
    def __init__(self):
        self.calls = []

    def __call__(self, folder):
        with open(os.path.join(folder, "launch.json")) as f:
            launch = json.load(f)
        self.calls.append({"folder": folder, "launch": launch, "cmd": launch["cmd"],
                           "env": {"GLEITZEIT_API_URL": launch["gleitzeit"]}, "timeout": launch["timeout_s"]})
        return os.getpid()


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setenv("GLEITZEIT_API_URL", ADDRESS)
    launcher = Launcher()
    results = tmp_path / "results"
    results.mkdir()
    c = TestClient(create_app([str(results)], workspace=str(tmp_path / "ws"), launcher=launcher))
    c.headers.update({"origin": "http://127.0.0.1", "x-csrf-token": c.csrf})
    r = c.post("/drafts", data={"start": "blank"}, follow_redirects=False)
    draft = r.headers["location"].rsplit("/", 1)[1]
    r = c.post(f"/drafts/{draft}/save", data={"source": to_source(MODEL), "title": "Treatment", "revision": "1",
                                             "experiment": EXPERIMENT})
    assert "Saved - revision 2" in r.text
    return c, Workspace(str(tmp_path / "ws")), draft, launcher, results


def _snapshot(c, draft, revision="2"):
    r = c.post(f"/drafts/{draft}/snapshot", data={"revision": revision})
    assert r.status_code == 200 and "HX-Redirect" in r.headers, r.text
    return r.headers["HX-Redirect"].rsplit("/", 1)[1]


def _approve(c, h, kind):
    """Approve what the snapshot's page shows: its form carries the shown plan's digest (R4)."""
    page = c.get(f"/snapshots/{h}").text
    digest = re.search(rf'name="kind" value="{kind}">\s*<input type="hidden" name="plan_digest" value="([^"]+)"',
                       page).group(1)
    r = c.post(f"/snapshots/{h}/approve", data={"kind": kind, "plan_digest": digest})
    assert r.status_code == 200, r.text
    return re.search(r"/approvals/([0-9a-f]{32})/start", r.text).group(1)


def test_a_run_goes_from_snapshot_through_approval_to_gleitzeit(studio):
    c, ws, draft, launcher, results = studio
    h = _snapshot(c, draft)
    snap = ws.snapshot(h)
    assert core.digest(snap) == h and snap["model_digest"] == core.digest(MODEL)
    assert snap["draft"] == {"id": draft, "revision": 2, "title": "Treatment"}
    page = c.get(f"/snapshots/{h}").text
    assert "Preview" in page and "Run" in page and ADDRESS in page
    approval = _approve(c, h, "run")
    a = ws.approval(approval)
    assert a["snapshot"] == h and a["kind"] == "run" and not a["used"]
    # F2: 5 seeds x d_treat_none x 1 depth x (convergence + d_treat_high) x (replay + full rerun) = 20 branch jobs
    # (5df5f00 counted 10 - without the convergence branch); every job up to max_runs (20) runs
    assert a["plan"]["worlds"] == 10 and a["plan"]["branch_jobs"] == 20 and a["plan"]["gleitzeit"] == ADDRESS
    assert a["plan"]["runs_at_most"] == (10 + 20) * 20
    started = c.post(f"/approvals/{approval}/start").text
    assert "Started" in started and str(os.getpid()) in started
    [call] = launcher.calls
    # the runner: a separate process, the snapshot's hash on its command line, the configured Gleitzeit
    assert call["cmd"][1:3] == ["-m", "planspiel.experiment"] and call["cmd"][-2:] == ["--snapshot", h]
    assert call["env"]["GLEITZEIT_API_URL"] == ADDRESS and call["timeout"] is None
    inputs = os.path.dirname(call["cmd"][3])
    import yaml
    exp = yaml.safe_load(open(call["cmd"][3]))
    assert exp["scenario"] == "model:model.json" and exp["seeds"] == {"start": 0, "stop": 5}
    assert json.load(open(os.path.join(inputs, "model.json"))) == MODEL
    out = call["cmd"][call["cmd"].index("--out") + 1]
    assert os.path.dirname(out) == os.path.realpath(results) and h[7:19] in out
    runs = c.get("/runs").text
    assert "studio-trial" in runs and "launching" in runs and h[7:19] in runs
    from planspiel.studio import lifecycle
    import time as _time
    lifecycle.write(call["folder"], state="running", heartbeat=_time.time())          # the supervisor reports
    assert "running" in c.get("/runs").text
    lifecycle.write(call["folder"], state="completed", ended=_time.time(), detail="the runner finished")
    assert ws.executions()[0]["state"] == "completed" and "completed" in c.get("/runs").text
    lifecycle.write(call["folder"], state="running", heartbeat=_time.time() - 300)    # a supervisor gone unseen
    assert "stopped reporting" in c.get("/runs").text


def test_an_approval_starts_once(studio):
    c, ws, draft, launcher, _ = studio
    approval = _approve(c, _snapshot(c, draft), "preview")
    assert "Started" in c.post(f"/approvals/{approval}/start").text
    again = c.post(f"/approvals/{approval}/start").text          # a reload, a double click
    assert "Not started" in again and "used up" in again
    assert len(launcher.calls) == 1


def test_two_starts_at_once_use_one_approval_once(tmp_path):
    ws = Workspace(str(tmp_path / "ws"))
    h, _ = ws.freeze({"x": 1})
    approval = ws.approve(h, "run", {"p": 1})
    got, gate = [], threading.Barrier(8)

    def start():
        gate.wait()
        try:
            got.append(ws.consume(approval)["snapshot"])
        except WorkspaceError:
            pass
    threads = [threading.Thread(target=start) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert got == [h]


def test_a_preview_is_a_bounded_gleitzeit_run_approved_like_a_run(studio):
    c, ws, draft, launcher, _ = studio
    h = _snapshot(c, draft)
    approval = _approve(c, h, "preview")
    plan = ws.approval(approval)["plan"]
    assert plan["experiment"]["seeds"] == [0, 1] and plan["max_moments"] == 30
    assert "branching" not in plan["experiment"] and plan["branch_jobs"] == 0 and plan["worlds"] == 4
    assert plan["runs_at_most"] == 4                                   # one Gleitzeit run per preview world
    assert plan["experiment"]["name"] == "studio-trial-preview"
    c.post(f"/approvals/{approval}/start")
    [call] = launcher.calls
    assert call["timeout"] == execution.PREVIEW_TIMEOUT_S and call["cmd"][-1] == h
    assert call["env"]["GLEITZEIT_API_URL"] == ADDRESS
    # no shortcut: without an approval there is no start at all
    assert c.post("/approvals/" + "0" * 32 + "/start").status_code == 200
    assert len(launcher.calls) == 1


def test_a_changed_draft_is_a_new_snapshot_the_same_draft_the_same(studio):
    c, ws, draft, _, _ = studio
    h1 = _snapshot(c, draft)
    assert _snapshot(c, draft) == h1                              # a second click: the existing snapshot
    c.post(f"/drafts/{draft}/save", data={"source": to_source(MODEL), "title": "Treatment", "revision": "2",
                                         "experiment": EXPERIMENT.replace("stop: 5", "stop: 6")})
    h2 = _snapshot(c, draft, "3")
    assert h2 != h1 and ws.snapshot(h1)["draft"]["revision"] == 2
    stale = c.post(f"/drafts/{draft}/snapshot", data={"revision": "2"}).text
    assert "No snapshot" in stale and "revision 3" in stale


def test_the_approved_plan_must_still_be_the_plan(studio, monkeypatch):
    c, ws, draft, launcher, _ = studio
    approval = _approve(c, _snapshot(c, draft), "run")
    monkeypatch.setenv("GLEITZEIT_API_URL", "http://another-gleitzeit:8000")
    r = c.post(f"/approvals/{approval}/start").text
    assert "Not started" in r and "approve again" in r and not launcher.calls


def test_a_changed_snapshot_is_refused(studio):
    c, ws, draft, launcher, _ = studio
    h = _snapshot(c, draft)
    approval = _approve(c, h, "run")
    path = os.path.join(ws.snapshot_folder(h), "snapshot.json")
    os.chmod(path, 0o600)
    content = json.load(open(path))
    content["experiment"]["seeds"] = {"start": 0, "stop": 500}
    json.dump(content, open(path, "w"))
    assert c.get(f"/snapshots/{h}").status_code == 404
    r = c.post(f"/approvals/{approval}/start").text
    assert "Not started" in r and "no longer has its hash" in r and not launcher.calls


def test_invalid_drafts_and_experiments_get_no_snapshot(studio):
    c, ws, draft, _, _ = studio
    c.post(f"/drafts/{draft}/save", data={"source": to_source(MODEL), "title": "T", "revision": "2",
                                         "experiment": "name: x\nseeds: {start: 0, stop: 2}\nagents: [nobody]\n"})
    r = c.post(f"/drafts/{draft}/snapshot", data={"revision": "3"}).text
    assert "No snapshot" in r and "nobody" in r
    c.post(f"/drafts/{draft}/save", data={"source": to_source(MODEL), "title": "T", "revision": "3",
                                         "experiment": "scenario: illness_x\nname: x\nseeds: [1]\n"})
    r = c.post(f"/drafts/{draft}/snapshot", data={"revision": "4"}).text
    assert "No snapshot" in r and "set by Studio" in r
    checked = c.post(f"/drafts/{draft}/experiment/check", data={"source": to_source(MODEL), "experiment": EXPERIMENT}).text
    assert "valid for this model" in checked
    assert not os.listdir(os.path.join(ws.root, "snapshots"))


def test_starting_and_approving_are_posts_with_studios_csrf(studio):
    c, ws, draft, launcher, _ = studio
    h = _snapshot(c, draft)
    approval = _approve(c, h, "run")
    assert c.get(f"/approvals/{approval}/start").status_code == 405
    assert c.get(f"/snapshots/{h}/approve").status_code == 405
    bare = {"origin": "http://127.0.0.1", "x-csrf-token": "forged"}
    assert c.post(f"/approvals/{approval}/start", headers=bare).status_code == 403
    assert c.post(f"/snapshots/{h}/approve", data={"kind": "run"}, headers=bare).status_code == 403
    assert c.post(f"/drafts/{draft}/snapshot", data={"revision": "2"},
                  headers={"origin": "https://elsewhere.example", "x-csrf-token": c.csrf}).status_code == 403
    assert not ws.approval(approval)["used"] and not launcher.calls


def test_the_token_stays_out_of_everything_studio_writes_and_sends(studio):
    c, ws, draft, launcher, _ = studio
    c.post(f"/approvals/{_approve(c, _snapshot(c, draft), 'run')}/start")
    [call] = launcher.calls
    assert TOKEN not in json.dumps(call["cmd"])
    assert TOKEN not in json.dumps({k: v for k, v in call["env"].items() if os.environ.get(k) != v})
    for here, _, files in os.walk(ws.root):
        for name in files:
            assert TOKEN not in open(os.path.join(here, name), errors="replace").read(), name


def test_the_supervisor_is_started_apart_from_studio_at_the_configured_address(tmp_path, monkeypatch):
    """launch_supervisor: its own session, Studio's environment with the Gleitzeit address explicit (F12)."""
    monkeypatch.setenv("GLEITZEIT_API_URL", ADDRESS)
    seen = {}

    class Popen:
        def __init__(self, cmd, **kw):
            seen.update(cmd=cmd, **kw)
            self.pid = 4242
    monkeypatch.setattr(execution.subprocess, "Popen", Popen)
    assert execution.launch_supervisor(str(tmp_path)) == 4242
    assert seen["cmd"][1:] == ["-m", "planspiel.studio.supervise", str(tmp_path)]
    assert seen["start_new_session"] and seen["env"]["GLEITZEIT_API_URL"] == ADDRESS


def test_the_runner_carries_the_snapshot_into_every_worlds_first_run(monkeypatch):
    import asyncio
    from planspiel import branch, experiment
    seen = []

    async def collect(definition, timeout=3600, submitted=None, collected=None):
        seen.append(definition)
        return "run"
    monkeypatch.setattr(branch, "submit_and_collect", collect)

    class Fn:
        def __init__(self, name):
            self.name = name

        def to_dict(self, *args, **kwargs):
            return {"name": self.name, "kwargs": kwargs}
    runner = experiment.Runner.__new__(experiment.Runner)
    runner.gate, runner.snapshot, runner.submissions, runner._seq = asyncio.Semaphore(1), "sha256:" + "ab" * 32, None, 0
    runner.encounter, runner.encounter_from = Fn("encounter"), Fn("encounter_from")
    from types import SimpleNamespace                                 # S4 B: the runner passes the experiment's plan
    runner.exp = SimpleNamespace(planned_casts=lambda: ["d_treat_all"],      # S8: and its decision policy
                                 decision_policy=lambda: {"reader": "strict-v1", "constraints": "require"})
    asyncio.run(runner._submit(runner.encounter, 1))
    asyncio.run(runner._submit(runner.encounter_from, 1))
    assert seen[0]["kwargs"]["snapshot"] == runner.snapshot
    assert "snapshot" not in seen[1]["kwargs"]                       # a continuation: lineage names the run
    assert seen[0]["kwargs"]["planned"] == seen[1]["kwargs"]["planned"] == ["d_treat_all"]
    assert seen[0]["kwargs"]["decision"] == seen[1]["kwargs"]["decision"] == {"reader": "strict-v1",
                                                                              "constraints": "require"}


def test_a_snapshot_hash_is_an_input_of_the_first_task_in_gleitzeit():
    from planspiel.workflow import encounter
    h = "sha256:" + "cd" * 32
    d = encounter.to_dict(1, "d_treat_all", None, None, None, None, 6, MODEL, {"patients": 4}, snapshot=h)
    admit = [t for t in d["tasks"] if t["name"].startswith("admit")][0]
    assert admit["params"]["inputs"]["__args__"]["snapshot"] == h


def test_nothing_in_run_experiment_rebinds_the_snapshot_parameter():
    """The live check found it: a nested helper named `snapshot` (the E3 graph state) shadowed the
    parameter, so checks.json got a function. Nothing inside run_experiment may bind that name again."""
    import ast
    import inspect
    from planspiel import experiment
    tree = ast.parse(inspect.getsource(experiment.run_experiment))
    fn = tree.body[0]
    bound = [n for node in ast.walk(fn) for n in (
        [node.name] if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node is not fn else
        [t.id for t in getattr(node, "targets", []) if isinstance(t, ast.Name)] if isinstance(node, ast.Assign) else
        [node.target.id] if isinstance(node, (ast.AnnAssign, ast.AugAssign, ast.For)) and isinstance(node.target, ast.Name) else
        [])]
    assert "snapshot" not in bound


def test_an_approval_binds_the_plan_the_page_showed(studio, monkeypatch):
    """R4: the approve form carries the digest of the plan the page showed; approval is refused when the plan
    recomputed at the approval is another one (here: the Gleitzeit address changed in between) or when no
    digest comes - nothing is approved, and the shown plan is what an approval records."""
    c, ws, draft, launcher, _ = studio
    h = _snapshot(c, draft)
    page = c.get(f"/snapshots/{h}").text
    shown = re.search(r'name="kind" value="run">\s*<input type="hidden" name="plan_digest" value="([^"]+)"',
                      page).group(1)
    monkeypatch.setenv("GLEITZEIT_API_URL", "http://127.0.0.1:9999")       # the plan changes after the page
    r = c.post(f"/snapshots/{h}/approve", data={"kind": "run", "plan_digest": shown})
    assert "no longer the one this page showed" in r.text and "/start" not in r.text
    r = c.post(f"/snapshots/{h}/approve", data={"kind": "run"})
    assert "no longer the one this page showed" in r.text
    monkeypatch.setenv("GLEITZEIT_API_URL", ADDRESS)
    approval = _approve(c, h, "run")
    assert ws.approval(approval)["plan_digest"] == shown


# ---------------------------------------------------------------- F3: the frozen identity is enforced

def _changed_identity(monkeypatch, part="application_digest"):
    """The installation changes - here its application code (a Planspiel update)."""
    from planspiel import identity
    real = identity.frozen_identity()
    monkeypatch.setattr(identity, "frozen_identity", lambda: {**real, part: "sha256:" + "f" * 64})


def test_a_snapshot_of_other_code_cannot_be_approved(studio, monkeypatch):
    c, ws, draft, launcher, _ = studio
    h = _snapshot(c, draft)
    _changed_identity(monkeypatch)
    page = c.get(f"/snapshots/{h}").text
    assert "A new snapshot is needed" in page and "application_digest" in page and "Approve this" not in page
    r = c.post(f"/snapshots/{h}/approve", data={"kind": "run", "plan_digest": "x"})
    assert "a new snapshot is needed" in r.text and "for example after a Planspiel update" in r.text
    assert not launcher.calls


def test_a_change_between_approval_and_start_refuses_the_start(studio, monkeypatch):
    c, ws, draft, launcher, _ = studio
    h = _snapshot(c, draft)
    approval = _approve(c, h, "run")
    _changed_identity(monkeypatch, "simulation_digest")
    r = c.post(f"/approvals/{approval}/start").text
    assert "a new snapshot is needed" in r and "simulation code differs" in r
    assert not launcher.calls and not ws.approval(approval)["used"]          # nothing started, nothing used up


def test_the_runner_refuses_before_it_submits_anything(studio, monkeypatch, tmp_path):
    """Between Start and the runner's start: the runner checks the frozen identity itself - on a difference
    it exits 3 before any Gleitzeit run, and writes nothing."""
    import json
    from planspiel import experiment as ex
    c, ws, draft, launcher, _ = studio
    h = _snapshot(c, draft)
    snap = ws.snapshot(h)
    (tmp_path / "model.json").write_text(json.dumps(snap["model"]))
    (tmp_path / "experiment.yaml").write_text("name: x\nscenario: model:model.json\nseeds: [0]\n"
                                              "agents: [d_treat_none]\n")
    frozen = execution.frozen_for_the_runner(snap)
    (tmp_path / "identity.json").write_text(json.dumps({**frozen, "analysis_digest": "sha256:" + "e" * 64}))

    def never(*a, **k):
        raise AssertionError("submitted")
    monkeypatch.setattr(ex, "run_experiment", never)
    monkeypatch.setattr(ex.Runner, "_submit", never)
    out = tmp_path / "out"
    with pytest.raises(SystemExit) as stop:
        ex.main([str(tmp_path / "experiment.yaml"), "--out", str(out), "--allow-dirty",
                 "--frozen-identity", str(tmp_path / "identity.json"), "--snapshot", h])
    assert stop.value.code == 3 and not out.exists()
    # the model file is the snapshot's model, by digest
    (tmp_path / "identity.json").write_text(json.dumps({**frozen, "model_digest": "sha256:" + "d" * 64}))
    with pytest.raises(SystemExit) as stop:
        ex.main([str(tmp_path / "experiment.yaml"), "--out", str(out), "--allow-dirty",
                 "--frozen-identity", str(tmp_path / "identity.json"), "--snapshot", h])
    assert stop.value.code == 3 and not out.exists()
    # the unchanged identity passes the check (and would run)
    assert ex.frozen_problems(frozen, {"scenario": "model:" + str(tmp_path / "model.json")}) == []


def test_unchanged_code_runs_and_the_runner_gets_the_frozen_identity(studio):
    """Positive control: nothing changed - approved, started; the runner's command carries the identity file."""
    import json
    c, ws, draft, launcher, _ = studio
    h = _snapshot(c, draft)
    c.post(f"/approvals/{_approve(c, h, 'run')}/start")
    [call] = launcher.calls
    i = call["cmd"].index("--frozen-identity")
    with open(call["cmd"][i + 1]) as f:
        assert json.load(f) == execution.frozen_for_the_runner(ws.snapshot(h))


def test_a_snapshot_from_before_the_horizon_contract_needs_a_new_snapshot():
    from planspiel.identity import frozen_differences, frozen_identity
    old = {k: v for k, v in frozen_identity().items() if k != "horizon_contract"}
    assert any(p.startswith("horizon_contract") for p in frozen_differences(old))


# ---------------------------------------------------------------- F7: Start's lifecycle in Studio

def test_a_preparation_error_is_recorded_and_leaves_the_approval_unused(studio, monkeypatch):
    c, ws, draft, launcher, _ = studio
    approval = _approve(c, _snapshot(c, draft), "run")

    def broken(snap):
        raise OSError("disk full")
    monkeypatch.setattr(execution, "frozen_for_the_runner", broken)
    r = c.post(f"/approvals/{approval}/start").text
    assert "preparing failed" in r and "still unused" in r and not launcher.calls
    assert not ws.approval(approval)["used"]
    [e] = ws.executions()
    assert e["state"] == "not_started" and "disk full" in e["detail"]


def test_a_supervisor_that_cannot_be_started_is_recorded_and_not_retried(studio, tmp_path):
    from fastapi.testclient import TestClient as Raw  # noqa: F401
    c, ws, draft, launcher, results = studio

    def failing(folder):
        raise OSError("fork failed")
    app = create_app([str(results)], workspace=ws.root, launcher=failing)
    client = TestClient(app, base_url="http://127.0.0.1")
    client.headers.update({"origin": "http://127.0.0.1", "x-csrf-token": client.csrf})
    approval = _approve(client, _snapshot(client, draft), "run")
    r = client.post(f"/approvals/{approval}/start").text
    assert "supervisor could not be started" in r and "not retried" in r
    assert ws.approval(approval)["used"]
    [e] = ws.executions()
    assert e["state"] == "failed" and "fork failed" in e["detail"]
    assert "used up" in client.post(f"/approvals/{approval}/start").text       # nothing silently retried


def test_simultaneous_distinct_approvals_get_distinct_executions(studio):
    c, ws, draft, launcher, _ = studio
    h = _snapshot(c, draft)
    approvals = [_approve(c, h, "run"), _approve(c, h, "run")]
    got, gate = [], threading.Barrier(2)

    def start(a):
        gate.wait()
        got.append(c.post(f"/approvals/{a}/start").text)
    threads = [threading.Thread(target=start, args=(a,)) for a in approvals]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all("Started" in g for g in got) and len(launcher.calls) == 2
    folders = {call["folder"] for call in launcher.calls}
    outs = {call["launch"]["out"] for call in launcher.calls}
    assert len(folders) == 2 and len(outs) == 2                                  # same second, distinct ids
    assert len({e["execution_id"] for e in ws.executions()}) == 2


def test_a_restarted_studio_reads_the_execution_again(studio):
    """Studio restarts mid-run: the new Studio reads the execution's status - running while the supervisor
    reports, unknown once it stops reporting - never what the old Studio last thought."""
    from planspiel.studio import lifecycle
    c, ws, draft, launcher, results = studio
    c.post(f"/approvals/{_approve(c, _snapshot(c, draft), 'run')}/start")
    folder = launcher.calls[0]["folder"]
    lifecycle.write(folder, state="running", heartbeat=time.time())
    restarted = TestClient(create_app([str(results)], workspace=ws.root, launcher=launcher),
                           base_url="http://127.0.0.1")
    assert "running" in restarted.get("/runs").text
    lifecycle.write(folder, heartbeat=time.time() - 120)
    page = restarted.get("/runs").text
    assert "unknown" in page and "stopped reporting" in page


# ---------------------------------------------------------------- GB-3: an interrupted Start

def test_an_interrupted_start_says_what_the_approval_store_knows(studio, monkeypatch):
    """A Start that never reached its supervisor: stuck in 'preparing' (Studio stopped while preparing) or
    right after the approval was used up (a crash before the next lifecycle write). After the grace period
    the Runs page shows it as interrupted - and says the approval is unused only after asking the store."""
    from planspiel.studio import lifecycle
    c, ws, draft, launcher, results = studio
    h = _snapshot(c, draft)
    unused, used = _approve(c, h, "run"), _approve(c, h, "run")
    long_ago = time.time() - 10 * lifecycle.LAUNCH_GRACE_S
    for approval, execution_id in ((unused, "a" * 32), (used, "b" * 32)):
        folder = ws.new_execution(execution_id, {})
        lifecycle.write(folder, state="preparing", approval=approval, snapshot=h, kind="run", experiment="x",
                        launched_at=long_ago, started="earlier")
    ws.consume(used)                                     # the crash came after this, before the next write
    page = c.get("/runs").text
    rows = {e["execution_id"]: e for e in ws.executions()}
    assert set(rows) == {"a" * 32, "b" * 32}
    assert page.count("state-interrupted") == 2
    assert "the approval is still unused (checked in the approval store)" in page
    assert "after its approval was used up" in page and "whether the runner ran is not known" in page
    assert not ws.approval(unused)["used"] and ws.approval(used)["used"]


def test_a_notice_of_the_experiment_is_shown_before_and_at_the_approval(studio, monkeypatch):
    """What an experiment file's reader should know before it runs (a time as the primary: descriptive only) is
    part of the plan the page shows and the approval binds."""
    from planspiel.experiment import Experiment
    c, ws, draft, launcher, results = studio
    h = _snapshot(c, draft)
    assert "data-notice" not in c.get(f"/snapshots/{h}").text             # this experiment has none
    plain = _approve(c, h, "preview")
    assert "notices" not in ws.approval(plain)["plan"]
    notice = "analysis.primary t is a time: its comparison is descriptive only."
    monkeypatch.setattr(Experiment, "notices", lambda self, engine=None: [notice])
    page = c.get(f"/snapshots/{h}").text
    assert page.count(notice) == 2                                          # under the preview and under the run
    approval = _approve(c, h, "run")
    assert ws.approval(approval)["plan"]["notices"] == [notice]
    shown = c.post(f"/snapshots/{h}/approve", data={"kind": "run", "plan_digest": core.digest(ws.approval(approval)["plan"])})
    assert notice in shown.text and "Notice" in shown.text
