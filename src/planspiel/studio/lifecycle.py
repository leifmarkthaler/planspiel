"""The lifecycle of one execution started from Studio (F7, 0.5.4) - its status file and how Studio reads it.

Each Start has its own execution id (uuid4) and folder in Studio's workspace (executions/<id>/):
    launch.json       what the supervisor starts (the runner's command, the Gleitzeit address, the time limit)
    status.json       the lifecycle status - written atomically, by Studio before the supervisor runs and by
                      the supervisor after
    submissions.jsonl every Gleitzeit submission of the runner, noted before it is sent and with its run id
    supervisor.log    the supervisor's own output

States: preparing -> launching -> running -> (resolving) -> completed | failed | timed_out; not_started when a
Start failed before anything ran. Studio shows a non-final status whose supervisor stopped reporting (it writes
a heartbeat every HEARTBEAT_S seconds while it runs - also while it resolves Gleitzeit runs) as unknown, and a
Start that never reached its supervisor as interrupted - saying what is known about the approval only after
asking the approval store.
The heartbeat in the execution's own file is the trustworthy identity - not a process id, which the system
may give to another process."""
import json
import os
import time
from typing import Callable, Dict, Optional

FINAL = ("completed", "failed", "timed_out", "not_started")
HEARTBEAT_S = 5
STALE_S = 30                    # no heartbeat for this long: the supervisor is gone
LAUNCH_GRACE_S = 60             # launching without any supervisor report for this long: it never started


def path(folder: str) -> str:
    return os.path.join(folder, "status.json")


def read(folder: str) -> Dict:
    try:
        with open(path(folder)) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def write(folder: str, **changes) -> Dict:
    """Merge `changes` into the status and replace the file atomically (a reader sees the old or the new)."""
    status = {**read(folder), **changes}
    tmp = os.path.join(folder, f".status.{os.getpid()}.tmp")
    with open(tmp, "w") as f:
        json.dump(status, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path(folder))
    return status


def view(status: Dict, now: Optional[float] = None,
         approval_used: Optional[Callable[[str], Optional[bool]]] = None) -> Dict:
    """The status as Studio shows it: a non-final status whose supervisor stopped reporting is `unknown` -
    with what is known, never as running or as stopped. A Start that never reached its supervisor (still
    `preparing` or `launching` after LAUNCH_GRACE_S, no heartbeat) is `interrupted`; what it says about the
    approval comes from the approval store (`approval_used(id)`: True, False, or None when it cannot say)."""
    now = time.time() if now is None else now
    state = status.get("state")
    if state in FINAL or not state:
        return status
    beat = status.get("heartbeat")
    if state in ("preparing", "launching") and beat is None:
        if now - (status.get("launched_at") or now) <= LAUNCH_GRACE_S:
            return status
        used = approval_used(status["approval"]) if approval_used and status.get("approval") else None
        if used is False:
            detail = ("the Start was interrupted before anything ran (Studio stopped while preparing) - nothing was "
                      "started; the approval is still unused (checked in the approval store)")
        elif used is True:
            detail = ("the Start was interrupted after its approval was used up, before the supervisor reported - "
                      "whether the runner ran is not known: check Gleitzeit and the results folder for this "
                      "execution before starting again")
        else:
            detail = ("the Start was interrupted - whether its approval was used and whether anything ran is not "
                      "known: check Gleitzeit before starting again")
        return {**status, "state": "interrupted", "detail": detail}
    if beat is not None and now - beat > STALE_S:
        return {**status, "state": "unknown",
                "detail": f"the supervisor stopped reporting {int(now - beat)} s ago without a final status (Studio's "
                          "machine restarted, or it was killed) - its runs in Gleitzeit may still be running: check "
                          "there before starting again"}
    return status
