#!/usr/bin/env python3
"""D14 (P11, 0.5.5) on a live, ISOLATED Gleitzeit at a non-default address (CI's `isolated` job: nothing listens on
localhost:8000 there, so anything sent to the default address fails):

  - nothing answers at localhost:8000 (the isolation is real);
  - `dataset rows` read the experiment's worlds from the configured address (the manifest names it) and every source
    run verified;
  - the rows equal the run's records: each world's final hash is the one runs.jsonl recorded, and every outcome and
    every realized pathway time equals an independent kernel run of the same JSON model with the world's seed and
    configuration;
  - `dataset export` refuses this address (exit 2) instead of reading localhost:8000 inside its task.

    python tests/live/check_rows.py EXPERIMENT_OUT ROWS_DIR [--isolated]

--isolated (CI): also probe localhost:8000 and require that nothing answers there. Leave it out on a machine
where another Gleitzeit legitimately runs at the default address (the probe would contact it).
"""
import json
import os
import subprocess
import sys
import types
import urllib.error
import urllib.request

from planspiel import core
from planspiel.dataset import DEFAULT_API, path_rows
from planspiel.model import Model, compile_into

out_dir, rows_dir = sys.argv[1], sys.argv[2]
isolated = "--isolated" in sys.argv[3:]
fail = []
api = os.environ.get("GLEITZEIT_API_URL", "")
if not api or api.rstrip("/") == DEFAULT_API:
    sys.exit(f"GLEITZEIT_API_URL must name a non-default Gleitzeit, got {api!r}")
if isolated:
    try:
        urllib.request.urlopen(DEFAULT_API + "/health", timeout=3)
        fail.append(f"something answers at {DEFAULT_API} - not an isolated Gleitzeit")
    except (urllib.error.URLError, OSError):
        pass                                                # refused: a run sent there fails

m = json.load(open(os.path.join(rows_dir, "manifest.json")))
if m["gleitzeit"] != api:
    fail.append(f"rows read {m['gleitzeit']}, the configured Gleitzeit is {api}")
recorded = {r["id"]: r for r in map(json.loads, open(os.path.join(out_dir, "runs.jsonl"))) if r["ok"]}
exported = {w["world_id"]: w for w in m["worlds"]}
if set(exported) != set(recorded):
    fail.append(f"worlds: rows have {sorted(exported)}, the experiment recorded {sorted(recorded)}")
for wid, w in exported.items():
    if w["final_hash"] != recorded.get(wid, {}).get("final_hash"):
        fail.append(f"{wid}: final hash {w['final_hash']} is not the recorded one")
    if not all(v["verified"] for v in (w["source_histories"] or {}).values()) or not w["source_histories"]:
        fail.append(f"{wid}: a source run did not verify")

outcomes = [json.loads(l) for l in open(os.path.join(rows_dir, "outcomes.jsonl"))]
paths = [json.loads(l) for l in open(os.path.join(rows_dir, "paths.jsonl"))]
exp = __import__("yaml").safe_load(open(os.path.join(out_dir, "experiment.yaml")))
model_path = exp["scenario"][len("model:"):]
if not os.path.isabs(model_path):
    model_path = os.path.join("experiments", model_path)
mod = types.ModuleType("_rows_check")
sys.modules["_rows_check"] = mod
compile_into(mod.__dict__, Model.from_spec(json.load(open(model_path))))
for wid, r in recorded.items():
    cfg = dict(r["config"])
    seed, patients = cfg.pop("seed"), cfg.pop("patients")
    params = {k: v for k, v in cfg.items() if k in mod.MODEL["params"]}
    final, _ = core.run(mod.initial_state(seed, patients=patients, **params), lambda o: {}, mod)
    if core.digest(final) != r["final_hash"]:
        fail.append(f"{wid}: the independent kernel run ends elsewhere than the recorded world")
    mine = {(x["subject"], x["measure"]): x for x in outcomes if x["world_id"] == wid}
    for sid in sorted(final["patients"]):
        for measure, v in mod.outcome(final, sid).items():
            x = mine.get((sid, measure))
            got = None if x is None else (None if x["value_type"] == "null" else
                                          x["value_int"] if x["value_type"] in ("int", "bool") else x["value_num"])
            if x is None or (bool(got) if isinstance(v, bool) else got) != v:
                fail.append(f"{wid} {sid} {measure}: row {got!r}, independent {v!r}")
    keep = ("subject", "name", "kind", "leg", "departure", "ready", "depart", "arrive", "access", "combination",
            "leaves", "failed")
    independent = [{k: x.get(k) for k in keep} for x in path_rows(mod, final, {})]
    exported_paths = [{k: x.get(k) for k in keep} for x in paths if x["world_id"] == wid]
    if exported_paths != independent:
        fail.append(f"{wid}: the pathway rows differ from the independent kernel run")
    if not exported_paths:
        fail.append(f"{wid}: no pathway rows")

refused = subprocess.run([sys.executable, "-m", "planspiel.dataset", "export", out_dir], capture_output=True, text=True)
if refused.returncode != 2 or "rows" not in refused.stderr:
    fail.append(f"dataset export at {api}: exit {refused.returncode} ({refused.stderr.strip()[:200]}) - not refused")

print(f"rows from {api}: {len(exported)} worlds, {len(outcomes)} outcome rows, {len(paths)} pathway rows")
if fail:
    print("\n".join(fail))
    sys.exit(1)
print("all equal to the recorded worlds and to an independent kernel run; export refused at this address")
