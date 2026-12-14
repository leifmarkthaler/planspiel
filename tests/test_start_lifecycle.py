"""Start's lifecycle through Studio's own HTTP interface (F7, 0.5.4) - the interface 5df5f00 had too, so on
5df5f00 these fail for the defect itself, not for a missing name:
- two distinct approvals started in the same second: 5df5f00 named the results folder by the second and
  used the approval up before creating it - the second start failed after its approval was gone;
- a launch that fails after the approval is used: 5df5f00 recorded nothing (an error page, no record).
The launcher here accepts either interface (5df5f00's runner launcher, 0.5.4's supervisor launcher)."""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from test_studio import TestClient, create_app  # noqa: E402 - logged in, with the test token
from test_studio_execution import EXPERIMENT, MODEL, ADDRESS, _snapshot  # noqa: E402

from planspiel.studio.source import to_source  # noqa: E402
from planspiel.studio.workspace import Workspace  # noqa: E402


class AnyLauncher:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __call__(self, *args, **kwargs):
        if self.fail:
            raise OSError("fork failed")
        self.calls.append(args)
        return os.getpid()


def studio(tmp_path, monkeypatch, launcher):
    monkeypatch.setenv("GLEITZEIT_API_URL", ADDRESS)
    results = tmp_path / "results"
    results.mkdir()
    c = TestClient(create_app([str(results)], workspace=str(tmp_path / "ws"), launcher=launcher))
    c.headers.update({"origin": "http://127.0.0.1", "x-csrf-token": c.csrf})
    draft = c.post("/drafts", data={"start": "blank"}, follow_redirects=False).headers["location"].rsplit("/", 1)[1]
    c.post(f"/drafts/{draft}/save", data={"source": to_source(MODEL), "title": "T", "revision": "1",
                                         "experiment": EXPERIMENT})
    return c, Workspace(str(tmp_path / "ws")), draft


def approve(c, h, kind="run"):
    page = c.get(f"/snapshots/{h}").text
    shown = re.search(rf'name="kind" value="{kind}">\s*(?:<input type="hidden" name="plan_digest" value="([^"]+)")?',
                      page)
    data = {"kind": kind, **({"plan_digest": shown.group(1)} if shown and shown.group(1) else {})}
    r = c.post(f"/snapshots/{h}/approve", data=data)
    return re.search(r"/approvals/([0-9a-f]{32})/start", r.text).group(1)


def test_two_approvals_started_in_the_same_second_both_start(tmp_path, monkeypatch):
    launcher = AnyLauncher()
    c, ws, draft = studio(tmp_path, monkeypatch, launcher)
    h = _snapshot(c, draft)
    first, second = approve(c, h), approve(c, h)
    frozen = time.strftime("%Y%m%dT%H%M%S")
    real = time.strftime
    monkeypatch.setattr(time, "strftime", lambda fmt, *a: frozen if fmt == "%Y%m%dT%H%M%S" else real(fmt, *a))
    r1 = c.post(f"/approvals/{first}/start")
    try:
        r2 = c.post(f"/approvals/{second}/start")
        text2 = r2.text
    except Exception as exc:                           # noqa: BLE001 - 5df5f00: FileExistsError after consume
        text2 = f"raised {type(exc).__name__}: {exc}"
    assert "Started" in r1.text
    assert "Started" in text2, text2[:300]
    assert len(launcher.calls) == 2


def test_a_launch_that_fails_after_the_approval_is_used_is_recorded(tmp_path, monkeypatch):
    c, ws, draft = studio(tmp_path, monkeypatch, AnyLauncher(fail=True))
    h = _snapshot(c, draft)
    approval = approve(c, h)
    try:
        text = c.post(f"/approvals/{approval}/start").text
    except Exception as exc:                           # noqa: BLE001 - 5df5f00: the error escaped, no record
        text = f"raised {type(exc).__name__}: {exc}"
    assert "could not be started" in text, text[:300]
    runs = c.get("/runs").text
    assert "fork failed" in runs and "failed" in runs                # the Runs page says what happened


def test_one_approval_starts_once(tmp_path, monkeypatch):
    """Control - unchanged (passes on 5df5f00 too)."""
    launcher = AnyLauncher()
    c, ws, draft = studio(tmp_path, monkeypatch, launcher)
    approval = approve(c, _snapshot(c, draft))
    assert "Started" in c.post(f"/approvals/{approval}/start").text
    assert "used up" in c.post(f"/approvals/{approval}/start").text and len(launcher.calls) == 1


def test_an_approval_is_refused_when_the_plan_is_no_longer_the_one_shown(tmp_path, monkeypatch):
    """R4: the page shows a plan; the Gleitzeit address changes; approving the form the page showed must not
    approve the other plan. 5df5f00 approved whatever plan it computed at the POST."""
    c, ws, draft = studio(tmp_path, monkeypatch, AnyLauncher())
    h = _snapshot(c, draft)
    page = c.get(f"/snapshots/{h}").text
    shown = re.search(r'name="kind" value="run">\s*(?:<input type="hidden" name="plan_digest" value="([^"]+)")?', page)
    monkeypatch.setenv("GLEITZEIT_API_URL", "http://127.0.0.1:9999")
    r = c.post(f"/snapshots/{h}/approve",
               data={"kind": "run", **({"plan_digest": shown.group(1)} if shown.group(1) else {})})
    assert "/start" not in r.text, "approved a plan the page did not show"


def test_a_start_is_refused_when_the_code_changed_after_the_snapshot(tmp_path, monkeypatch):
    """F3: the snapshot froze the code's identity; the installation changes (here its application
    fingerprint, as after an update) between approval and Start; nothing may start. 5df5f00 started it."""
    from planspiel import identity
    launcher = AnyLauncher()
    c, ws, draft = studio(tmp_path, monkeypatch, launcher)
    approval = approve(c, _snapshot(c, draft))
    real = identity.engine_identity()
    monkeypatch.setattr(identity, "engine_identity", lambda: {**real, "application_digest": "sha256:" + "f" * 64})
    r = c.post(f"/approvals/{approval}/start").text
    assert "Started" not in r and not launcher.calls, "started a snapshot under other code"
