"""Reading result folders - read-only. Nothing here computes a statistic: every
number shown comes from the files the experiment runner wrote."""
import hashlib
import json
import os
from datetime import datetime, timezone
from typing import Dict, List, Optional

import yaml

MARKERS = ("runs.jsonl", "checks.json")       # an experiment's output folder holds both
MAX_DEPTH = 4                                 # how deep below a root folders are searched
REPORTS = (("standard", "summary.md"), ("educational", "summary-educational.md"))


def _key(path: str) -> str:
    """A stable, opaque id for a folder - the URL never carries a path."""
    return hashlib.sha256(os.path.realpath(path).encode()).hexdigest()[:16]


def discover(roots: List[str]) -> Dict[str, str]:
    """{id: folder} for every experiment output folder under the roots."""
    found = {}
    for root in roots:
        root = os.path.realpath(root)
        if not os.path.isdir(root):
            continue
        base = root.count(os.sep)
        for here, dirs, files in os.walk(root):
            if here.count(os.sep) - base >= MAX_DEPTH:
                dirs[:] = []
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            if all(m in files for m in MARKERS):
                found[_key(here)] = here
                dirs[:] = []
    return found


def _json(path: str):
    with open(path) as f:
        return json.load(f)


def _runs(folder: str) -> List[Dict]:
    with open(os.path.join(folder, "runs.jsonl")) as f:
        return [json.loads(line) for line in f if line.strip()]


def _check_status(checks: List[Dict]) -> str:
    states = {c.get("status") for c in checks}
    if not checks:
        return "no checks"
    if None in states:
        return "not recorded"         # an older output format: the runner wrote no status per check
    if "failed" in states:
        return "failed"
    if states - {"passed"}:
        return "incomplete"           # a check not executed fails the experiment, like a failed one
    return "passed"


def _yaml(folder: str):
    path = os.path.join(folder, "experiment.yaml")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return yaml.safe_load(f)


def overview(key: str, folder: str) -> Dict:
    """One line of the experiment list."""
    summary = _json(os.path.join(folder, "checks.json"))
    engine = summary.get("engine") or {}
    scenario = summary.get("scenario")
    if not scenario:                  # older outputs: the scenario only in experiment.yaml
        config = _yaml(folder) or {}
        scenario = {"module": config.get("scenario")} if config.get("scenario") else {}
    return {
        "id": key, "folder": folder, "name": summary.get("experiment") or os.path.basename(folder),
        "place": os.path.basename(os.path.dirname(folder)) + "/" + os.path.basename(folder),
        "scenario": scenario, "worlds": summary.get("worlds"),
        "complete": summary.get("complete_worlds"), "runs": summary.get("gleitzeit_runs"),
        "checks": _check_status(summary.get("checks") or []), "dirty": engine.get("dirty"),
        "commit": engine.get("commit"),
        "modified": datetime.fromtimestamp(os.path.getmtime(os.path.join(folder, "checks.json")),
                                           timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }


def experiment(key: str, folder: str) -> Dict:
    """Everything the experiment page shows, as written by the runner."""
    summary = _json(os.path.join(folder, "checks.json"))
    reports = {}
    for mode, name in REPORTS:
        path = os.path.join(folder, name)
        if os.path.exists(path):
            with open(path) as f:
                reports[mode] = f.read()
    config = None
    path = os.path.join(folder, "experiment.yaml")
    if os.path.exists(path):
        with open(path) as f:
            config = f.read()
    return {**overview(key, folder), "summary": summary, "reports": reports, "config": config,
            "config_parsed": yaml.safe_load(config) if config else None, "worlds_list": _runs(folder)}


def world(folder: str, world_id: str) -> Optional[Dict]:
    """A world's line of runs.jsonl (None if there is none)."""
    for r in _runs(folder):
        if r.get("id") == world_id:
            return r
    return None


def safe_overview(key: str, folder: str) -> Dict:
    """overview(), or - for a folder whose files cannot be read - a line saying why,
    so one broken folder does not hide the others."""
    try:
        return overview(key, folder)
    except Exception as exc:                   # noqa: BLE001 - shown in the list
        return {"id": key, "folder": folder, "name": os.path.basename(folder),
                "place": os.path.basename(os.path.dirname(folder)) + "/" + os.path.basename(folder),
                "problem": f"{type(exc).__name__}: {exc}",
                "modified": datetime.fromtimestamp(os.path.getmtime(folder), timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
