"""An execution's lifecycle and its time limit (F7, F6 - 0.5.4).

F7: a persistent status (launching, running, completed, failed, timed_out, unknown); preparation and launch
errors recorded; a unique execution id per Start; the deadline enforced by the supervisor, outside Studio;
after a Studio restart the status is read again and a supervisor that stopped reporting is "unknown"; one
approval starts once. F6: at the time limit the submitted Gleitzeit runs are cancelled and each confirmed
ended - or reported unresolved; a submission without a run id is reported with an unknown outcome; local
termination is never reported as remote termination.

The runner here is a stand-in process that writes the submission record as the real one does; Gleitzeit is
a stand-in object (status, cancel) - nothing here reaches a Gleitzeit."""
import json
import os
import subprocess
import sys
import threading
import time

import pytest

from planspiel.studio import lifecycle, remote, supervise

RUNNER = r'''
import json, sys, time
path, ids, unknown, sleep = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
with open(path, "a") as f:
    for i, wid in enumerate(filter(None, ids.split(","))):
        f.write(json.dumps({"event": "submitting", "seq": i + 1}) + "\n")
        f.write(json.dumps({"event": "submitted", "seq": i + 1, "workflow_id": wid}) + "\n")
    for j in range(int(unknown)):
        f.write(json.dumps({"event": "submitting", "seq": 100 + j}) + "\n")   # sent; no id came back
time.sleep(sleep)
sys.exit(int(sys.argv[5]) if len(sys.argv) > 5 else 0)
'''


def execution(tmp_path, ids="", unknown=0, sleep=60.0, exit_code=0, timeout_s=1.0):
    folder = tmp_path / "executions" / ("e" * 32)
    folder.mkdir(parents=True)
    out = tmp_path / "out"
    out.mkdir()
    script = tmp_path / "runner.py"
    script.write_text(RUNNER)
    sub = folder / "submissions.jsonl"
    (folder / "launch.json").write_text(json.dumps({
        "execution_id": "e" * 32, "out": str(out), "gleitzeit": "http://127.0.0.1:9", "timeout_s": timeout_s,
        "cmd": [sys.executable, str(script), str(sub), ids, str(unknown), str(sleep), str(exit_code)]}))
    lifecycle.write(str(folder), state="launching", launched_at=time.time())
    return str(folder)


class Remote:
    """Gleitzeit as the supervisor sees it: {run id: status}; cancel moves a going run to cancelled."""
    def __init__(self, runs, broken=False):
        self.runs, self.broken, self.cancelled = dict(runs), broken, []

    def status(self, wid):
        if self.broken:
            raise ConnectionError("Gleitzeit unreachable")
        return self.runs[wid]

    def cancel(self, wid):
        if self.broken:
            raise ConnectionError("Gleitzeit unreachable")
        self.cancelled.append(wid)
        self.runs[wid] = "cancelled"


# ---------------------------------------------------------------- F6: the time limit


def test_at_the_limit_an_active_remote_run_is_cancelled_and_confirmed(tmp_path):
    folder = execution(tmp_path, ids="wf-1")
    gz = Remote({"wf-1": "running"})
    final = supervise.run(folder, remote=gz, poll_s=0.1)
    assert final["state"] == "timed_out" and gz.cancelled == ["wf-1"]
    assert final["remote"]["confirmed"] == {"wf-1": "cancelled"} and final["remote"]["fully_stopped"]
    assert "1 Gleitzeit run confirmed ended (1 cancelled now)" in final["detail"]
    assert "may still have completed" in final["detail"]                 # a model call under way: said


def test_an_already_completed_remote_run_is_confirmed_without_a_cancel(tmp_path):
    folder = execution(tmp_path, ids="wf-1,wf-2")
    gz = Remote({"wf-1": "completed", "wf-2": "running"})
    final = supervise.run(folder, remote=gz, poll_s=0.1)
    assert gz.cancelled == ["wf-2"] and final["remote"]["confirmed"] == {"wf-1": "completed", "wf-2": "cancelled"}
    assert final["remote"]["fully_stopped"]


def test_network_loss_leaves_the_runs_unresolved_never_stopped(tmp_path):
    folder = execution(tmp_path, ids="wf-1")
    final = supervise.run(folder, remote=Remote({"wf-1": "running"}, broken=True), poll_s=0.1)
    assert final["state"] == "timed_out" and not final["remote"]["fully_stopped"]
    assert "wf-1" in final["remote"]["unresolved"] and "not confirmed ended - check Gleitzeit" in final["detail"]
    shown = lifecycle.view(final)
    assert shown["state"] == "timed_out"                                 # not "completed", not "stopped"


def test_a_submission_without_a_run_id_has_an_unknown_outcome(tmp_path):
    """An absent local run id does not prove that nothing was submitted."""
    folder = execution(tmp_path, ids="", unknown=1)
    final = supervise.run(folder, remote=Remote({}), poll_s=0.1)
    assert final["remote"]["outcome_unknown"] == [100] and not final["remote"]["fully_stopped"]
    assert "unknown outcome" in final["detail"]


def test_the_limit_holds_when_studio_is_gone(tmp_path):
    """The supervisor is its own process: started (as Studio does), it enforces the limit with no Studio at all."""
    folder = execution(tmp_path, sleep=60, timeout_s=1.0)
    proc = subprocess.Popen([sys.executable, "-m", "planspiel.studio.supervise", folder],
                            start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert proc.wait(timeout=60) == 1                                    # not completed
    final = lifecycle.read(folder)
    assert final["state"] == "timed_out" and final["remote"]["fully_stopped"]   # nothing was submitted
    runner_pid = final["runner_pid"]
    with pytest.raises(ProcessLookupError):
        os.kill(runner_pid, 0)                                           # the local runner is gone


# ---------------------------------------------------------------- F7: the lifecycle


def test_a_runner_that_ends_at_once_is_recorded_with_its_reason(tmp_path):
    folder = execution(tmp_path, sleep=0, exit_code=2, timeout_s=None)
    final = supervise.run(folder, remote=Remote({}), poll_s=0.05)
    assert final["state"] == "failed" and final["exit_code"] == 2 and "right after its start" in final["detail"]


def test_a_runner_that_cannot_be_started_is_a_recorded_launch_error(tmp_path):
    folder = execution(tmp_path, timeout_s=None)
    launch = json.load(open(os.path.join(folder, "launch.json")))
    launch["cmd"] = [str(tmp_path / "no-such-program")]
    json.dump(launch, open(os.path.join(folder, "launch.json"), "w"))
    final = supervise.run(folder, remote=Remote({}), poll_s=0.05)
    assert final["state"] == "failed" and "could not be started" in final["detail"]


def test_a_completed_runner(tmp_path):
    folder = execution(tmp_path, sleep=0, timeout_s=None)
    final = supervise.run(folder, remote=Remote({}), poll_s=0.05)
    assert final["state"] == "completed" and final["exit_code"] == 0


def test_after_a_restart_a_silent_supervisor_is_unknown_never_running():
    now = time.time()
    running = {"state": "running", "heartbeat": now - 5}
    assert lifecycle.view(running, now)["state"] == "running"
    silent = {"state": "running", "heartbeat": now - 120}
    got = lifecycle.view(silent, now)
    assert got["state"] == "unknown" and "may still be running" in got["detail"]
    never = {"state": "launching", "launched_at": now - 300}
    assert lifecycle.view(never, now)["state"] == "interrupted"          # never reached its supervisor (GB-3)
    assert lifecycle.view({"state": "completed", "heartbeat": now - 9999}, now)["state"] == "completed"


# ---------------------------------------------------------------- GB-1: every end accounts for every submission

COLLECTING = r'''
import json, sys, time
path, plan, code = sys.argv[1], json.loads(sys.argv[2]), int(sys.argv[3])
with open(path, "a") as f:
    for seq, wid, collected in plan:          # wid None: sent, no id came back; collected None: not collected
        f.write(json.dumps({"event": "submitting", "seq": seq}) + "\n")
        if wid:
            f.write(json.dumps({"event": "submitted", "seq": seq, "workflow_id": wid}) + "\n")
        if wid and collected:
            f.write(json.dumps({"event": "collected", "seq": seq, "workflow_id": wid, "status": collected}) + "\n")
sys.exit(code)
'''


def ending(tmp_path, plan, code, kind="run", timeout_s=None):
    folder = tmp_path / "executions" / ("f" * 32)
    folder.mkdir(parents=True)
    out = tmp_path / "out"
    out.mkdir()
    script = tmp_path / "collecting.py"
    script.write_text(COLLECTING)
    (folder / "launch.json").write_text(json.dumps({
        "execution_id": "f" * 32, "out": str(out), "gleitzeit": "http://127.0.0.1:9", "timeout_s": timeout_s,
        "kind": kind, "cmd": [sys.executable, str(script), str(folder / "submissions.jsonl"), json.dumps(plan),
                              str(code)]}))
    return str(folder)


class Asked(Remote):
    def __init__(self, runs):
        super().__init__(runs)
        self.asked = []

    def status(self, wid):
        self.asked.append(wid)
        return super().status(wid)


def test_a_failed_runner_with_an_open_run_and_a_submission_without_an_id(tmp_path):
    """The auditor's reproduction (failed_runner_demo.py): a full run's runner fails after submitting
    workflow-A (not collected) and sending a second submission with no id. 999bf1e said only 'failed'."""
    folder = ending(tmp_path, [[1, "workflow-A", None], [2, None, None]], code=1)
    gz = Asked({"workflow-A": "running"})
    final = supervise.run(folder, remote=gz, poll_s=0.05)
    assert final["state"] == "failed"
    r = final["remote"]
    assert r["still_running"] == {"workflow-A": "running"} and r["outcome_unknown"] == [2]
    assert not r["fully_stopped"] and gz.cancelled == []                 # a full run: reported, not cancelled
    assert "possibly still running" in final["detail"] and "unknown outcome" in final["detail"]


def test_a_failed_preview_cancels_its_open_runs(tmp_path):
    folder = ending(tmp_path, [[1, "workflow-A", None]], code=1, kind="preview", timeout_s=600)
    gz = Asked({"workflow-A": "running"})
    final = supervise.run(folder, remote=gz, poll_s=0.05)
    assert final["state"] == "failed" and gz.cancelled == ["workflow-A"]
    assert final["remote"]["confirmed"] == {"workflow-A": "cancelled"} and final["remote"]["fully_stopped"]


def test_a_runner_that_exits_0_after_a_collection_timeout_discloses_the_run(tmp_path):
    """The runner gave up waiting for workflow-B (its 3600 s wait - 'timeout') and finished: the run may still
    be going in Gleitzeit - the completed record says so."""
    folder = ending(tmp_path, [[1, "workflow-A", "completed"], [2, "workflow-B", "timeout"]], code=0)
    gz = Asked({"workflow-A": "completed", "workflow-B": "running"})
    final = supervise.run(folder, remote=gz, poll_s=0.05)
    assert final["state"] == "completed" and gz.asked == ["workflow-B"]   # the collected one not asked again
    assert final["remote"]["still_running"] == {"workflow-B": "running"} and not final["remote"]["fully_stopped"]
    assert "possibly still running" in final["detail"]


def test_a_clean_success_needs_no_question(tmp_path):
    folder = ending(tmp_path, [[1, "workflow-A", "completed"]], code=0)
    gz = Asked({})
    final = supervise.run(folder, remote=gz, poll_s=0.05)
    assert final["state"] == "completed" and gz.asked == [] and final["remote"]["fully_stopped"]
    assert final["detail"] == "the runner finished"


# ---------------------------------------------------------------- GB-2: resolving under a heartbeat


def test_a_resolution_longer_than_the_stale_limit_is_never_shown_unknown(tmp_path, monkeypatch):
    """The auditor's reproduction (heartbeat_gap_demo.py), shrunk: runs that never end after the cancel, each
    remote call slow; the resolution takes far longer than STALE_S. Studio's view must never say the
    supervisor is gone, and the resolution must end at its total limit with the runs unresolved."""
    monkeypatch.setattr(lifecycle, "HEARTBEAT_S", 0.1)
    monkeypatch.setattr(lifecycle, "STALE_S", 0.5)
    monkeypatch.setattr(supervise, "RESOLVE_TOTAL_S", 3.0)

    class Slow(Remote):
        def status(self, wid):
            time.sleep(0.3)
            return "running"

        def cancel(self, wid):
            time.sleep(0.3)
    folder = execution(tmp_path, ids="workflow-A,workflow-B", timeout_s=0.5)
    seen, done = [], threading.Event()

    def watch():
        while not done.is_set():
            st = lifecycle.read(folder)
            seen.append((st.get("state"), lifecycle.view(st).get("state")))
            time.sleep(0.05)
    t = threading.Thread(target=watch)
    t.start()
    t0 = time.time()
    final = supervise.run(folder, remote=Slow({}), poll_s=0.05)
    done.set()
    t.join()
    took = time.time() - t0
    assert took > 3 * 0.5                                            # longer than STALE_S, several times
    assert "unknown" not in {shown for _, shown in seen}, sorted(set(seen))
    assert "resolving" in {written for written, _ in seen}
    assert final["state"] == "timed_out" and set(final["remote"]["unresolved"]) == {"workflow-A", "workflow-B"}
    assert took < 3.0 + 5                                            # bounded by the total limit


# ---------------------------------------------------------------- GB-4: the submission record's durability


def test_a_death_after_sending_leaves_the_submission_unknown(tmp_path):
    """The runner dies after the request left (inside the client's submit) and before the run id is noted:
    the submission must stay 'outcome unknown'. Run as a separate process killed hard (os._exit)."""
    record = tmp_path / "submissions.jsonl"
    script = tmp_path / "dies.py"
    script.write_text(f'''
import asyncio, os
from planspiel import branch, experiment

class DiesAfterSending:
    def __init__(self, *a, **k): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *e): return False
    async def submit_workflow(self, definition):
        os._exit(9)                      # the request is out; the process is gone before the id comes back

branch.GleitzeitClient = DiesAfterSending
class Definition:
    name = "encounter"
    def to_dict(self, *a, **k): return {{"name": "encounter", "tasks": []}}
exp = experiment.Experiment.model_validate({{"name": "a", "seeds": [1], "agents": ["mri_now"]}})
runner = experiment.Runner(exp, None, {str(record)!r})
asyncio.run(runner._submit(Definition(), 1))
''')
    code = subprocess.run([sys.executable, str(script)], timeout=120).returncode
    assert code == 9
    lines = [json.loads(line) for line in record.read_text().splitlines()]
    assert lines == [{**lines[0], "event": "submitting", "seq": 1}]       # the intent was on disk before sending
    assert remote.submissions(str(record))["unknown"] == [1]


def test_a_partly_written_line_never_erases_an_obligation(tmp_path):
    record = tmp_path / "submissions.jsonl"
    record.write_text(json.dumps({"event": "submitting", "seq": 1}) + "\n"
                      + '{"event": "submitted", "seq": 1, "workfl')        # cut short by a kill
    got = remote.submissions(str(record))
    assert got["unknown"] == [1] and got["known"] == []
    record.write_text(json.dumps({"event": "submitting", "seq": 1}) + "\n"
                      + json.dumps({"event": "submitted", "seq": 1, "workflow_id": "wf-1"}) + "\n"
                      + '{"event": "collected", "seq": 1, "workflow_id": "wf-1", "sta')
    got = remote.submissions(str(record))
    assert got["known"] == ["wf-1"] and got["collected"] == {}           # not collected: still outstanding


def test_the_final_statuses_are_gleitzeits_own():
    from gleitzeit.core.statuses import WORKFLOW_FINAL
    assert remote.FINAL == set(WORKFLOW_FINAL) and "timeout" not in remote.FINAL
