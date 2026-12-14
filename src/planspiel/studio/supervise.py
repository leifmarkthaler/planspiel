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
import threading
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


class Writer:
    """The supervisor's status writes - one at a time (the main loop and the heartbeat thread share it)."""

    def __init__(self, folder: str):
        self.folder, self.lock = folder, threading.Lock()

    def write(self, **changes) -> dict:
        with self.lock:
            return lifecycle.write(self.folder, **changes)


class Heartbeat:
    """A thread that keeps the heartbeat current while the supervisor blocks - in remote calls while it
    resolves (GB-2): Studio must never take a supervisor that is working for one that is gone."""

    def __init__(self, writer: Writer):
        self.writer, self.stop = writer, threading.Event()
        self.thread = threading.Thread(target=self._beat, daemon=True)

    def _beat(self):
        while not self.stop.wait(lifecycle.HEARTBEAT_S):
            self.writer.write(heartbeat=time.time())

    def __enter__(self):
        self.writer.write(heartbeat=time.time())
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join()
        return False


RESOLVE_TOTAL_S = 300.0           # the whole resolution, at most - runs left after it are reported unresolved


def account(writer: Writer, folder: str, launch: dict, remote, cancel: bool) -> dict:
    """GB-1: every recorded submission accounted for, whatever the runner's end - the known runs not collected
    as ended asked about (and cancelled, for a preview), the submissions without a run id reported as of
    unknown outcome. Under a heartbeat, in the 'resolving' state, within RESOLVE_TOTAL_S."""
    sent = remote_side.submissions(os.path.join(folder, "submissions.jsonl"))
    collected = sent["collected"]
    # a run the runner collected in a final state is done; one it gave up on ("timeout") or never collected
    # (it was stopped, or failed while waiting) may still be going
    outstanding = [w for w in sent["known"] if collected.get(w) not in remote_side.FINAL]
    done = {w: collected[w] for w in sent["known"] if collected.get(w) in remote_side.FINAL}
    resolved = {"confirmed": {}, "cancelled": [], "unresolved": {}, "still_running": {}}
    if outstanding:
        with Heartbeat(writer):
            writer.write(state="resolving")
            resolved = remote_side.resolve(outstanding, remote or remote_side.Gleitzeit(launch["gleitzeit"]),
                                           cancel=cancel, total_s=RESOLVE_TOTAL_S)
    said = remote_side.summary({**resolved, "confirmed": {**done, **resolved["confirmed"]}}, sent["unknown"])
    return {"record": {**resolved, "confirmed": {**done, **resolved["confirmed"]}, "known": sent["known"],
                       "collected": collected, "outcome_unknown": sent["unknown"],
                       "fully_stopped": said["fully_stopped"]},
            "said": said, "open": bool(outstanding or sent["unknown"])}


def run(folder: str, remote=None, poll_s: float = 1.0) -> dict:
    """Supervise the execution in `folder` to its end; returns the final status."""
    with open(os.path.join(folder, "launch.json")) as f:
        launch = json.load(f)
    writer = Writer(folder)
    preview = launch.get("kind", "preview" if launch.get("timeout_s") else "run") == "preview"
    log_path = os.path.join(launch["out"], "studio-run.log")
    writer.write(supervisor={"pid": os.getpid(), "started": time.time()}, heartbeat=time.time())
    env = {**os.environ, "GLEITZEIT_API_URL": launch["gleitzeit"]}
    try:
        log = open(log_path, "ab")
        proc = subprocess.Popen(launch["cmd"], env=env, stdout=log, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True)
    except Exception as exc:                          # noqa: BLE001 - the launch error, recorded
        return writer.write(state="failed", ended=time.time(), heartbeat=time.time(),
                            detail=f"the runner could not be started: {type(exc).__name__}: {exc}"[:500])
    t0 = time.monotonic()
    writer.write(state="running", runner_pid=proc.pid, heartbeat=time.time())
    limit = launch.get("timeout_s")
    beat = 0.0
    while True:
        code = proc.poll()
        if code is not None:
            break
        if limit is not None and time.monotonic() - t0 >= limit:
            break
        if time.monotonic() - beat >= lifecycle.HEARTBEAT_S:
            writer.write(heartbeat=time.time())
            beat = time.monotonic()
        time.sleep(poll_s)
    log.close()
    if code is None:                                  # the time limit: the local runner first
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()
        writer.write(heartbeat=time.time(), detail="time limit reached: local runner stopped; resolving its "
                     "Gleitzeit runs")
    # whatever the end: every recorded submission accounted for (GB-1)
    got = account(writer, folder, launch, remote, cancel=preview and (code is None or code != 0))
    said, remote_record = got["said"], got["record"]
    if code is None:
        detail = (f"stopped after {limit:.0f} s (the preview's time limit): the local runner was stopped; "
                  + said["text"] + ". " + said["note"])
        return writer.write(state="timed_out", ended=time.time(), heartbeat=time.time(), remote=remote_record,
                            detail=detail)
    took = time.monotonic() - t0
    detail = "the runner finished" if code == 0 else f"the runner failed (exit {code})"
    if code == 3:
        detail = "not run: the code is not the code the snapshot froze (the runner's own check) - nothing submitted"
    if code != 0 and took < IMMEDIATE_S:
        detail += f" right after its start ({took:.1f} s): " + _tail(log_path)[-800:]
    if got["open"]:
        detail += "; its Gleitzeit runs: " + said["text"] + (". " + said["note"] if remote_record["cancelled"] else "")
    return writer.write(state="completed" if code == 0 else "failed", exit_code=code, ended=time.time(),
                        heartbeat=time.time(), remote=remote_record, detail=detail)


def main(argv: Optional[list] = None) -> int:
    folder = (argv if argv is not None else sys.argv[1:])[0]
    try:
        final = run(folder)
    except Exception as exc:                          # noqa: BLE001 - never leave a running status behind
        started = lifecycle.read(folder).get("runner_pid")
        try:                                          # keep the evidence: what the runner had submitted
            sent = remote_side.submissions(os.path.join(folder, "submissions.jsonl"))
            lifecycle.write(folder, remote={"known": sent["known"], "collected": sent["collected"],
                                            "outcome_unknown": sent["unknown"], "fully_stopped": False,
                                            "unresolved": {w: "not resolved - the supervisor failed" for w in sent["known"]
                                                           if sent["collected"].get(w) not in remote_side.FINAL}})
        except Exception:                             # noqa: BLE001 - the record below still says what is known
            pass
        lifecycle.write(folder, state="unknown" if started else "failed", ended=time.time(), heartbeat=time.time(),
                        detail=(f"the supervisor failed: {type(exc).__name__}: {exc}"[:400]
                                + (" - the runner it started may still be running, and its Gleitzeit runs too: check "
                                   "Gleitzeit before starting again" if started else " - the runner was not started")))
        return 1
    return 0 if final.get("state") == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
