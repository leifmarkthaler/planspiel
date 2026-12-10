#!/usr/bin/env python3
"""Independent checks of a downloaded causal-reference dataset (CI's live job):
the files against the manifest, schema 2 columns, one partition per seed, run
attribution and lineage, every exported U against the specification's closed
form (hashlib only - no Planspiel code), coupling established by the oracle,
no hidden variable among the observations.

    python tests/live/check_dataset.py DIR"""
import hashlib
import json
import os
import sys

import pyarrow.parquet as pq

d = sys.argv[1]
m = json.load(open(os.path.join(d, "manifest.json")))
fail = []
for name, digest in m["files"].items():
    if "sha256:" + hashlib.sha256(open(os.path.join(d, name), "rb").read()).hexdigest() != digest:
        fail.append(f"{name}: digest")
t = {n: pq.read_table(os.path.join(d, f"{n}.parquet")).to_pylist() for n in m["tables"]}
for n, rows in t.items():
    if len(rows) != m["tables"][n]["rows"]:
        fail.append(f"{n}: rows")
if m["schema_version"] != 2 or m["coupling"]["status"] != "established":
    fail.append(f"schema {m['schema_version']}, coupling {m['coupling']['status']}")
seed_split = {}
for r in t["outcomes"]:
    seed_split.setdefault(r["seed"], set()).add(r["split"])
if any(len(v) != 1 for v in seed_split.values()):
    fail.append("a seed in two partitions")
runs = {}
for r in t["events"]:
    runs.setdefault(r["world_id"], set()).add(r["run_id"])
if min(len(v) for v in runs.values()) < 2:
    fail.append("no world spans continuation runs")
if not any(r["branch_of"] for r in t["truth"]):
    fail.append("no branch world")


def R(seed, var, key):
    p = json.dumps([seed, var, key], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return int.from_bytes(hashlib.sha256(b"keyed|" + p.encode()).digest()[:8], "big") / 2 ** 64


us = [r for r in t["truth"] if r["variable"] == "/u" and r["value_num"] is not None]
if not us or any(abs(r["value_num"] - R(r["seed"], "outcome_u", r["subject"])) > 1e-11 for r in us):
    fail.append("U differs from the specification")
if {r["path"].split("/")[1] for r in t["observations"] if r["path"]} & {"u", "y0", "y1"}:
    fail.append("a hidden variable among the observations")
print(json.dumps({"worlds": len(m["worlds"]), "u_checked": len(us), "runs_per_world": sorted({len(v) for v in runs.values()}),
                  "failures": fail}, indent=1))
sys.exit(1 if fail else 0)
