"""Reading result folders - read-only. Nothing here computes a statistic: every
number shown comes from the files the experiment runner wrote."""
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from typing import Dict, Iterator, List, Optional

import yaml

from planspiel.identity import HORIZON_CONTRACT, horizon_contract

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


def iter_runs(folder: str) -> Iterator[Dict]:
    """runs.jsonl one line at a time - an experiment with thousands of worlds is never held whole."""
    with open(os.path.join(folder, "runs.jsonl")) as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def _runs(folder: str) -> List[Dict]:
    return list(iter_runs(folder))


def _check_status(checks: List[Dict]) -> str:
    # a check that only blocks inference when it was not executed (the temporal-integrity record) does not make
    # the run incomplete: its worlds ran; its comparisons are not confirmatory
    states = {c.get("status") for c in checks
              if not (c.get("blocks") == "inference" and c.get("status") == "not executed")}
    if not checks:
        return "no checks"
    if None in states:
        return "not recorded"         # an older output format: the runner wrote no status per check
    if "failed" in states:
        return "failed"
    if states - {"passed", "not applicable"}:
        return "incomplete"           # a check not executed fails the experiment, like a failed one
    from planspiel.experiment import checks_word
    return checks_word(checks)        # "passed" - never alone when the temporal-integrity check did not run


def badge_class(word: str) -> str:
    """The style of a one-word check status: its own word, or "partial" for a status that is "passed" with a
    qualification (the temporal-integrity check not executed)."""
    return "partial" if ";" in (word or "") else (word or "").replace(" ", "-")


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
        "scenario_model": summary.get("scenario_model"),       # a carried declarative model: data, no code
        "complete": summary.get("complete_worlds"), "runs": summary.get("gleitzeit_runs"),
        "checks": _check_status(summary.get("checks") or []), "dirty": engine.get("dirty"),
        "commit": engine.get("commit"),
        "legacy_horizon": horizon_contract(engine) < HORIZON_CONTRACT,    # recorded under contract 1 (F9)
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
    lines = sum(1 for _ in iter_runs(folder))          # read through once: an unreadable line fails here
    return {**overview(key, folder), "summary": summary, "reports": reports, "config": config,
            "config_parsed": yaml.safe_load(config) if config else None, "lines": lines}


def world(folder: str, world_id: str) -> Optional[Dict]:
    """A world's line of runs.jsonl (None if there is none)."""
    for r in iter_runs(folder):
        if r.get("id") == world_id:
            return r
    return None


PAGE_SIZE = 50
_K = re.compile(r"/(?:full-)?k(\d+)-")


def original_of(r: Dict) -> Optional[str]:
    """The original world a branch, full rerun or intervention belongs to (None for an original).
    A branch (a checkpoint branch since 0.5.5, a replay branch before) names it (`parent`); a full rerun only by its
    id, '<original>/full-k<k>-<alt>'."""
    if r.get("method") == "original":
        return None
    return r.get("parent") or (r["id"].split("/", 1)[0] if "/" in r.get("id", "") else None)


def branch_point(r: Dict) -> Optional[int]:
    """After which decision a branch, rerun or intervention leaves its original's history."""
    if r.get("after_decision") is not None:
        return r["after_decision"]
    m = _K.search(r.get("id", ""))
    return int(m.group(1)) if m else None


def kind_of(r: Dict) -> str:
    """original, branch (a policy switch replayed from k), intervention (one decision replaced),
    full rerun - from the recorded method and agent spec (scenarios.intervention parses it)."""
    from planspiel import scenarios
    if r.get("method") == "original":
        return "original"
    if r.get("method") == "full_rerun":
        return "full rerun"
    try:
        if scenarios.intervention(r.get("spec") or r.get("agent") or ""):
            return "intervention"
    except ValueError:
        pass
    return "branch"


def worlds_page(folder: str, q: str = "", method: str = "", agent: str = "", page: int = 1,
                per: int = PAGE_SIZE) -> Dict:
    """One page of the worlds, filtered - read through once, only the page's lines kept."""
    q = q.strip().lower()
    rows, total, methods, agents, with_family = [], 0, set(), set(), set()
    first = (max(page, 1) - 1) * per
    for r in iter_runs(folder):
        methods.add(r.get("method"))
        agents.add(r.get("agent"))
        if original_of(r):
            with_family.add(original_of(r))
        if q and q not in r.get("id", "").lower():
            continue
        if method and r.get("method") != method:
            continue
        if agent and r.get("agent") != agent:
            continue
        if first <= total < first + per:
            rows.append({**r, "kind": kind_of(r), "original": original_of(r), "k": branch_point(r)})
        total += 1
    pages = max(1, -(-total // per))
    if page > pages and total:             # past the last page: show the last one, not an empty table
        return worlds_page(folder, q, method, agent, pages, per)
    for row in rows:                       # a family link only where there is a family
        row["family"] = row["original"] or (row["id"] if row["id"] in with_family else None)
    return {"rows": rows, "total": total, "page": min(max(page, 1), pages), "pages": pages, "per": per,
            "methods": sorted(m for m in methods if m), "agents": sorted(a for a in agents if a),
            "q": q, "method": method, "agent": agent}


def family(folder: str, original_id: str) -> Optional[Dict]:
    """An original world and every world derived from it (branches, full reruns, interventions),
    each with its branch point - read through once."""
    root, members = None, []
    for r in iter_runs(folder):
        if r.get("id") == original_id and r.get("method") == "original":
            root = r
        elif original_of(r) == original_id:
            members.append({**r, "kind": kind_of(r), "k": branch_point(r)})
    if root is None:
        return None
    members.sort(key=lambda m: (m["k"] if m["k"] is not None else 1e9, m["kind"], m["id"]))
    return {"original": {**root, "kind": "original", "k": None}, "members": members}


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
