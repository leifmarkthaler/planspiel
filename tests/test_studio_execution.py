"""Execution from Studio: snapshot -> approval -> start, everything in Gleitzeit (decision 0030; the
auditor's acceptance points, design note section 8)."""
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
    def __init__(self):
        self.calls = []

    def __call__(self, cmd, env, log, timeout, done):
        self.calls.append({"cmd": cmd, "env": env, "log": log, "timeout": timeout, "done": done})
        return os.getpid()                   # a live process: Runs shows the run as running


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
    assert "studio-trial" in runs and "running" in runs and h[7:19] in runs
    call["done"]({"status": "completed", "ended": "now"})
    assert ws.runs()[0]["status"] == "completed"
    ws.record_run(ws.runs()[0]["id"], {"status": "running", "pid": 2 ** 22 + 12345})   # a runner gone unseen
    assert "outcome not seen by this Studio" in c.get("/runs").text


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
                                         "experiment": "scenario: spondylodiscitis\nname: x\nseeds: [1]\n"})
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


def test_the_launcher_runs_a_separate_process_at_the_configured_address(tmp_path, monkeypatch):
    monkeypatch.setenv("GLEITZEIT_API_URL", ADDRESS)
    outcome = []
    log = tmp_path / "run.log"
    execution.launch([sys.executable, "-c", "import os; print(os.environ['GLEITZEIT_API_URL'])"],
                     execution.environment(), str(log), None, outcome.append)
    deadline = time.time() + 30
    while not outcome and time.time() < deadline:
        time.sleep(0.05)
    assert outcome[0]["status"] == "completed" and log.read_text().strip() == ADDRESS
    stopped = []
    execution.launch([sys.executable, "-c", "import time; time.sleep(60)"], execution.environment(),
                     str(tmp_path / "slow.log"), 0.5, stopped.append)
    deadline = time.time() + 30
    while not stopped and time.time() < deadline:
        time.sleep(0.05)
    assert stopped[0]["status"].startswith("stopped after")


def test_the_runner_carries_the_snapshot_into_every_worlds_first_run(monkeypatch):
    import asyncio
    from planspiel import branch, experiment
    monkeypatch.setattr(branch, "API", ADDRESS)
    seen = []

    class Fn:
        async def run_async(self, *args, **kwargs):
            seen.append(kwargs)
            return "run"
    runner = experiment.Runner.__new__(experiment.Runner)
    runner.gate, runner.snapshot = asyncio.Semaphore(1), "sha256:" + "ab" * 32
    runner.encounter, runner.encounter_from = Fn(), Fn()
    asyncio.run(runner._submit(runner.encounter, 1))
    asyncio.run(runner._submit(runner.encounter_from, 1))
    assert seen[0]["snapshot"] == runner.snapshot and seen[0]["api_url"] == ADDRESS
    assert "snapshot" not in seen[1] and seen[1]["api_url"] == ADDRESS     # a continuation: lineage names the run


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
