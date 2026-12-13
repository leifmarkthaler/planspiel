"""Planspiel Studio against a real Gleitzeit and real experiment output (CI's live job).

    python tests/live/check_studio.py DIR

DIR holds the live job's result folders (ci-dataset, ci-interventions, ci-agentless,
and corrupt - ci-dataset with the first world's final hash changed). Studio's own
loader is used: every source run verified by Gleitzeit, the records bound to
runs.jsonl's hashes, kernel playback.

- every kind of world (original, branch, full rerun, intervention) loads verified,
  with as many steps as runs.jsonl records, observations and the hidden truth;
- the corrupted world is a mismatch and nothing of it is shown (negative control);
- families and a comparison of real worlds render; the Results tab draws no
  interval Planspiel suppressed; every page renders; nothing in DIR changes."""
import hashlib
import json
import os
import re
import sys

from fastapi.testclient import TestClient

from planspiel.studio import results
from planspiel.studio.app import create_app


def digest(folder):
    h = hashlib.sha256()
    for here, dirs, files in sorted(os.walk(folder)):
        dirs.sort()
        for name in sorted(files):
            with open(os.path.join(here, name), "rb") as f:
                h.update(name.encode() + f.read())
    return h.hexdigest()


def main(root: str) -> int:
    before = digest(root)
    from planspiel.studio.access import gleitzeit_token
    token, _ = gleitzeit_token()                                   # the live Gleitzeit's own token
    import tempfile
    c = TestClient(create_app([root], token=token, workspace=tempfile.mkdtemp(prefix="studio-ws-")),
                   base_url="http://127.0.0.1")
    c.post("/login", data={"token": token}, headers={"origin": "http://127.0.0.1"})
    found = {os.path.basename(f): k for k, f in results.discover([root]).items()}
    problems = []

    def check(ok, what):
        print(("ok    " if ok else "FAIL  ") + what)
        if not ok:
            problems.append(what)

    for name, kinds in (("ci-dataset", {"original", "branch", "full rerun"}),
                        ("ci-interventions", {"original", "intervention", "full rerun"})):
        key = found[name]
        rows = list(results.iter_runs(os.path.join(root, name)))
        seen = set()
        for r in rows:
            kind = results.kind_of(r)
            if kind in seen or not r["ok"]:
                continue
            seen.add(kind)
            page = c.get(f"/experiments/{key}/details/{r['id']}").text
            steps = len(re.findall(r'<section class="step" id="step-', page))
            check("Verification failed" not in page and "state-verified" in page and steps == r["moments"]
                  and "what the deciders saw" in page and "Hidden truth at the end" in page,
                  f"{name}: {kind} {r['id']} verified, {steps}/{r['moments']} steps, observations, truth")
        check(kinds <= seen, f"{name}: kinds {sorted(seen)}")
        original = next(r["id"] for r in rows if r["method"] == "original"
                        and any(results.original_of(x) == r["id"] for x in rows))
        fam = c.get(f"/experiments/{key}/family/{original}").text
        check(fam.count('<g class="world') > 1, f"{name}: family of {original}")
        member = next(x["id"] for x in rows if results.original_of(x) == original)
        cmp = c.get(f"/experiments/{key}/compare-details", params={"a": original, "b": member}).text
        check("First difference" in cmp and "Verification failed" not in cmp, f"{name}: compare {original} / {member}")
        for tab in ("overview", "results", "worlds", "checks", "definition"):
            check(c.get(f"/experiments/{key}?tab={tab}").status_code == 200, f"{name}: tab {tab}")
        summary = json.load(open(os.path.join(root, name, "checks.json")))
        suppressed = [x for x in (summary.get("comparisons") or {}).get("exploratory") or [] if x.get("ci") is None]
        page = c.get(f"/experiments/{key}?tab=results").text
        drawn = re.findall(r'data-interval="(reported|not-reported)"', page[:page.find("Outcomes per agent")])
        check(drawn.count("not-reported") >= len([x for x in suppressed if x.get("difference") is not None]),
              f"{name}: {len(suppressed)} suppressed intervals not drawn")
    key = found["corrupt"]
    first = next(results.iter_runs(os.path.join(root, "corrupt")))
    page = c.get(f"/experiments/{key}/details/{first['id']}").text
    check("Verification failed" in page and "final state the experiment recorded" in page
          and "Timeline" not in page and "Hidden truth" not in page,
          "corrupt: a changed final hash is a mismatch, nothing shown")

    if "ci-agentless" in found:
        page = c.get(f"/experiments/{found['ci-agentless']}?tab=results").text
        check("Conditions by" in page, "ci-agentless: conditions per stratum drawn")
    check(digest(root) == before, "the result folders are unchanged")
    print(f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
