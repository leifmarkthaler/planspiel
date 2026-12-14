"""Live (F6, F7): a preview stopped by its time limit, against a real Gleitzeit.

The experiment runner (as Studio starts it, through the supervisor) submits worlds to Gleitzeit; the time
limit (here a few seconds) stops it while its runs are still there. The supervisor must then account for
every run the runner submitted - each confirmed ended (cancelled if it was going), or reported unresolved -
and every submission without a run id as an unknown outcome. This check asks Gleitzeit itself afterwards:
every run the supervisor says is confirmed ended is in a final state there.

    python tests/live/check_supervisor_timeout.py <out folder>       (GLEITZEIT_API_URL set)"""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid

from planspiel import branch
from planspiel.studio import lifecycle, remote

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(HERE, "..", "..", "experiments", "models", "declared-treatment.json")
# enough work that the limit falls while runs are still in Gleitzeit: 20 worlds of up to 30 moments
EXPERIMENT = """name: live-timeout
scenario: model:{model}
seeds: {{start: 0, stop: 10}}
worlds:
  patients: [8]
agents: [d_treat_none, d_treat_all]
max_moments: 30
concurrency: 8
"""


async def final_status(wid):
    from gleitzeit.client import GleitzeitClient
    async with GleitzeitClient(branch.API) as c:
        return (await c.get_workflow_status(wid)).status


def main(out_dir: str, limit_s: float = 12.0) -> int:
    problems = []

    def check(ok, what):
        print(("ok    " if ok else "FAIL  ") + what)
        if not ok:
            problems.append(what)

    ws = tempfile.mkdtemp(prefix="supervisor-live-")
    folder = os.path.join(ws, uuid.uuid4().hex)
    os.makedirs(folder)
    out = os.path.join(out_dir, "live-timeout")
    os.makedirs(out, exist_ok=True)
    exp_file = os.path.join(folder, "experiment.yaml")
    with open(exp_file, "w") as f:
        f.write(EXPERIMENT.format(model=os.path.abspath(MODEL)))
    sub = os.path.join(folder, "submissions.jsonl")
    with open(os.path.join(folder, "launch.json"), "w") as f:
        json.dump({"execution_id": os.path.basename(folder), "out": out, "gleitzeit": branch.API, "timeout_s": limit_s,
                   "cmd": [sys.executable, "-m", "planspiel.experiment", exp_file, "--out", out, "--allow-dirty",
                           "--submissions", sub]}, f)
    lifecycle.write(folder, state="launching", launched_at=time.time())
    code = subprocess.run([sys.executable, "-m", "planspiel.studio.supervise", folder], timeout=600).returncode
    s = lifecycle.read(folder)
    print(json.dumps({k: s.get(k) for k in ("state", "detail", "remote")}, indent=1))
    check(code != 0 and s.get("state") == "timed_out", "the supervisor stopped the preview at its limit (timed_out)")
    r = s.get("remote") or {}
    sent = remote.submissions(sub)
    check(bool(sent["known"]), f"the runner had submitted {len(sent['known'])} Gleitzeit runs before the limit")
    check(sorted(r.get("known") or []) == sorted(sent["known"]), "the supervisor accounted for every submitted run")
    accounted = set(r.get("confirmed") or {}) | set(r.get("unresolved") or {})
    check(accounted == set(sent["known"]), "each known run is confirmed ended or reported unresolved")
    for wid, said in (r.get("confirmed") or {}).items():
        now = asyncio.run(final_status(wid))
        check(now in remote.FINAL, f"{wid}: confirmed {said} - Gleitzeit says {now}")
    check(r.get("fully_stopped") == (not r.get("unresolved") and not r.get("outcome_unknown")),
          "'fully stopped' only when nothing is unresolved or unknown")
    check("stopped" not in (s.get("detail") or "").split(":")[0] or r.get("fully_stopped") or "not confirmed" in s["detail"],
          "the detail never claims a remote stop it has not confirmed")
    try:
        os.kill(s["runner_pid"], 0)
        check(False, "the local runner is gone")
    except ProcessLookupError:
        check(True, "the local runner is gone")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
