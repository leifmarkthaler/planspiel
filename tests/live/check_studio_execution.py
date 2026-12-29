"""Studio's execution against a real Gleitzeit (CI's live job): a draft, its snapshot, an approved
preview started from Studio - the runner in its own process, every world submitted to the configured
Gleitzeit - and the result.

    python tests/live/check_studio_execution.py OUT_DIR

- the preview completes with every check passed and its results appear under Studio's results folder;
- the results name the snapshot (checks.json, experiment.yaml), and every world's first Gleitzeit run
  carries the snapshot's hash as an input, at the configured address;
- the approval is used up: a second start is refused and starts nothing."""
import asyncio
import json
import os
import re
import sys
import tempfile
import time

import yaml
from fastapi.testclient import TestClient

from planspiel import branch
from planspiel.studio.access import gleitzeit_token
from planspiel.studio.app import create_app
from planspiel.studio.source import to_source

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = json.load(open(os.path.join(HERE, "..", "..", "experiments", "models", "declared-treatment.json")))
EXPERIMENT = """name: ci-studio-preview
seeds: {start: 0, stop: 4}
worlds:
  patients: [3]
agents: [d_treat_none, d_treat_all]
max_moments: 6
"""


async def recorded(workflow_id):
    from gleitzeit.client import GleitzeitClient
    async with GleitzeitClient(branch.API) as c:
        return json.dumps(await c.get_workflow(workflow_id)) + json.dumps(await c.get_workflow_tasks(workflow_id))


def main(out_dir: str) -> int:
    os.makedirs(out_dir, exist_ok=True)
    token, _ = gleitzeit_token()
    c = TestClient(create_app([out_dir], token=token, workspace=tempfile.mkdtemp(prefix="studio-ws-")),
                   base_url="http://127.0.0.1")
    c.post("/login", data={"token": token}, headers={"origin": "http://127.0.0.1"})
    csrf = re.search(r'"X-CSRF-Token": "([^"]+)"', c.get("/drafts").text).group(1)   # as a browser gets it
    c.headers.update({"origin": "http://127.0.0.1", "x-csrf-token": csrf})
    problems = []

    def check(ok, what):
        print(("ok    " if ok else "FAIL  ") + what)
        if not ok:
            problems.append(what)

    draft = c.post("/drafts", data={"start": "blank"}, follow_redirects=False).headers["location"].rsplit("/", 1)[1]
    c.post(f"/drafts/{draft}/save", data={"source": to_source(MODEL), "title": "CI", "revision": "1",
                                         "experiment": EXPERIMENT})
    h = c.post(f"/drafts/{draft}/snapshot", data={"revision": "2"}).headers["HX-Redirect"].rsplit("/", 1)[1]
    shown = re.search(r'name="kind" value="preview">\s*<input type="hidden" name="plan_digest" value="([^"]+)"',
                      c.get(f"/snapshots/{h}").text).group(1)          # the plan the page showed (R4)
    approval = re.search(r"/approvals/([0-9a-f]{32})/start",
                         c.post(f"/snapshots/{h}/approve", data={"kind": "preview", "plan_digest": shown}).text).group(1)
    check("Started" in c.post(f"/approvals/{approval}/start").text, f"preview of {h[:19]}... started")
    check("used up" in c.post(f"/approvals/{approval}/start").text, "a second start with the same approval is refused")

    deadline = time.time() + 900
    final = re.compile(r"state-(completed|failed|timed-out|unknown|not-started)")
    while time.time() < deadline:
        page = c.get("/runs").text
        if final.search(page):
            break
        time.sleep(5)
    page = c.get("/runs").text
    check("state-completed" in page, "the preview completed (its supervisor's final status)")
    folders = [f for f in os.listdir(out_dir) if f.startswith("ci-studio-preview-preview-")]
    check(len(folders) == 1, f"one result folder: {folders}")
    if not folders:
        return 1
    folder = os.path.join(out_dir, folders[0])
    if not os.path.isfile(os.path.join(folder, "checks.json")):
        print(open(os.path.join(folder, "studio-run.log")).read()[-4000:])
        check(False, "checks.json written")
        return 1
    summary = json.load(open(os.path.join(folder, "checks.json")))
    failed = [x["check"] for x in summary["checks"] if x["status"] not in ("passed", "not applicable")]
    check(not failed, f"every check passed {failed or ''}")
    check(summary.get("snapshot") == h, "checks.json names the snapshot")
    check(yaml.safe_load(open(os.path.join(folder, "experiment.yaml"))).get("_snapshot") == h,
          "experiment.yaml names the snapshot")
    check(summary["worlds"] == 4 and summary["gleitzeit_runs"] >= 4, f"{summary['worlds']} worlds (2 seeds x 2 agents)")
    firsts = sorted({json.loads(l)["runs"][0] for l in open(os.path.join(folder, "runs.jsonl"))})
    carried = [w for w in firsts if h in asyncio.run(recorded(w))]
    check(carried == firsts, f"every world's first run carries the snapshot in Gleitzeit ({len(carried)}/{len(firsts)})")
    check("open" in c.get("/runs").text, "Runs links to the results")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
