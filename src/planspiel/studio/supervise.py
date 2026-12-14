"""The supervisor of one execution started from Studio (F6, F7 - 0.5.4):

    python -m planspiel.studio.supervise <execution folder>

Studio starts it in its own session, so it outlives Studio. It starts the experiment runner, writes the
lifecycle status (lifecycle.py) with a heartbeat while it runs, and enforces the time limit itself - not
Studio. At the limit it stops the local runner, then establishes what happened to its Gleitzeit runs
(remote.py): every run it submitted is confirmed ended (cancelled if still going) or reported unresolved,
and every submission without a run id is reported with an unknown outcome. It never reports more than it
knows: stopping the local runner is not presented as stopping the remote runs."""
import json
import os
import signal
import subprocess
import sys
import time
from typing import Optional

from . import lifecycle, remote as remote_side

IMMEDIATE_S = 3                   # a runner that ends this fast: reported with its log's last lines


def _tail(path: str, lines: int = 12) -> str:
    try:
        with open(path, "rb") as f:
            return b"".join(f.readlines()[-lines:]).decode("utf-8", "replace")
    except OSError:
        return ""


def run(folder: str, remote=None, poll_s: float = 1.0) -> dict:
    """Supervise the execution in `folder` to its end; returns the final status."""
    with open(os.path.join(folder, "launch.json")) as f:
        launch = json.load(f)
    log_path = os.path.join(launch["out"], "studio-run.log")
    lifecycle.write(folder, supervisor={"pid": os.getpid(), "started": time.time()}, heartbeat=time.time())
    env = {**os.environ, "GLEITZEIT_API_URL": launch["gleitzeit"]}
    try:
        log = open(log_path, "ab")
        proc = subprocess.Popen(launch["cmd"], env=env, stdout=log, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True)
    except Exception as exc:                          # noqa: BLE001 - the launch error, recorded
        return lifecycle.write(folder, state="failed", ended=time.time(), heartbeat=time.time(),
                               detail=f"the runner could not be started: {type(exc).__name__}: {exc}"[:500])
    t0 = time.monotonic()
    lifecycle.write(folder, state="running", runner_pid=proc.pid, heartbeat=time.time())
    limit = launch.get("timeout_s")
    beat = 0.0
    while True:
        code = proc.poll()
        if code is not None:
            break
        if limit is not None and time.monotonic() - t0 >= limit:
            break
        if time.monotonic() - beat >= lifecycle.HEARTBEAT_S:
            lifecycle.write(folder, heartbeat=time.time())
            beat = time.monotonic()
        time.sleep(poll_s)
    log.close()
    if code is not None:
        took = time.monotonic() - t0
        detail = "the runner finished" if code == 0 else f"the runner failed (exit {code})"
        if code == 3:
            detail = "not run: the code is not the code the snapshot froze (the runner's own check) - nothing submitted"
        if code != 0 and took < IMMEDIATE_S:
            detail += f" right after its start ({took:.1f} s): " + _tail(log_path)[-800:]
        return lifecycle.write(folder, state="completed" if code == 0 else "failed", exit_code=code,
                               ended=time.time(), heartbeat=time.time(), detail=detail)
    # the time limit: the local runner first - then what it left in Gleitzeit
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()
    lifecycle.write(folder, heartbeat=time.time(), detail="time limit reached: local runner stopped; resolving its "
                    "Gleitzeit runs")
    sent = remote_side.submissions(os.path.join(folder, "submissions.jsonl"))
    resolved = remote_side.resolve(sent["known"], remote or remote_side.Gleitzeit(launch["gleitzeit"]))
    said = remote_side.summary(resolved, sent["unknown"])
    detail = (f"stopped after {limit:.0f} s (the preview's time limit): the local runner was stopped; "
              + said["text"] + ". " + said["note"])
    return lifecycle.write(folder, state="timed_out", ended=time.time(), heartbeat=time.time(),
                           remote={**resolved, "known": sent["known"], "outcome_unknown": sent["unknown"],
                                   "fully_stopped": said["fully_stopped"]},
                           detail=detail)


def main(argv: Optional[list] = None) -> int:
    folder = (argv if argv is not None else sys.argv[1:])[0]
    try:
        final = run(folder)
    except Exception as exc:                          # noqa: BLE001 - never leave a running status behind
        started = lifecycle.read(folder).get("runner_pid")
        lifecycle.write(folder, state="unknown" if started else "failed", ended=time.time(), heartbeat=time.time(),
                        detail=(f"the supervisor failed: {type(exc).__name__}: {exc}"[:400]
                                + (" - the runner it started may still be running, and its Gleitzeit runs too: check "
                                   "Gleitzeit before starting again" if started else " - the runner was not started")))
        return 1
    return 0 if final.get("state") == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
