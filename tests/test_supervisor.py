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
    assert lifecycle.view(never, now)["state"] == "unknown"
    assert lifecycle.view({"state": "completed", "heartbeat": now - 9999}, now)["state"] == "completed"
