#!/usr/bin/env python3
"""
The empirically tested operating conditions of Planspiel's statistics -
derived from the archived ADEMP results (docs/validation/*-final-*.json),
never typed by hand.

    python -m planspiel.conditions --write        derive, write tested_conditions.json (packaged)
                                                  and docs/validation/conditions.md
    lookup(kind, ...) -> {"state", "method", "reason", "evidence"}    for reports

A group is one comparison type under one set of conditions (outcome kind,
declared rarity, equal or unequal world sizes, estimand, method), tested at
seed counts 10 / 30 / 100. Its "tested from" is the smallest tested seed count
from which the method was adequate (coverage >= 0.95 - 3 MCSE - 0.01, failures
and - for nulls - rejection within the limits) at every larger tested count.

Reporting states:
    within      the experiment's conditions match a group and its seeds >= "tested from"
    inadequate  they match a group that was tested at those seeds and found inadequate:
                descriptive (estimate only) by default
    outside     no group matches, or more seeds than ever tested without adequacy at the
                largest: an exploratory interval only if asked for, with the warning
"Within" means within empirically tested operating conditions - not that a
scenario has the properties of an ADEMP mechanism.
"""
import argparse
import json
import os
import re
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGED = os.path.join(HERE, "tested_conditions.json")
# the final runs made again with the code of 0.5.5 (docs/validation: each with a note beside it)
SOURCES = {"ademp1": "ademp-final-7fbd15a.json", "ademp2a": "ademp2a-final-5ce30b6.json",
           "ademp2b": "ademp2b-final-5ce30b6.json", "ademp2c": "ademp2c-final-5ce30b6.json",
           "ademp2d": "ademp2d-final-5ce30b6.json", "ademp3": "ademp3-final-5ce30b6.json"}
SEEDS = (10, 30, 100)


def _seeds(name: str, row: Dict) -> int:
    return row.get("seeds") or row.get("S") or int(re.search(r"S(\d+)", name).group(1))


def _group(groups: Dict, key: tuple, meta: Dict, S: int, adequate: bool, setting: str) -> None:
    g = groups.setdefault(key, {**meta, "by_seeds": {}, "settings": []})
    g["by_seeds"][str(S)] = g["by_seeds"].get(str(S), True) and bool(adequate)
    g["settings"].append(setting)


def derive(folder: str) -> Dict:
    """The table from the archived results in `folder` (docs/validation)."""
    def load(k):
        with open(os.path.join(folder, SOURCES[k])) as f:
            return json.load(f)
    groups: Dict[tuple, Dict] = {}

    for r in load("ademp1")["rows"]:                                    # paired agents, binary
        name = r["setting"]
        if "-NC-" in name:
            continue
        clusters = "unequal" if "-unequal-" in name else "equal"
        rare = "-rare-" in name
        meta = {"comparison": "agents", "outcome": "binary", "rare": rare, "clusters": clusters,
                "estimand": r["estimand"], "method": r["method"], "source": "ademp1"}
        _group(groups, tuple(sorted(meta.items())), meta, _seeds(name, r), r["adequate"], name)

    for r in load("ademp2b")["rows"]:                                   # paired agents, continuous / count
        if r.get("negative_control"):
            continue
        outcome = {"count_rare": "count"}.get(r["group"], r["group"])
        meta = {"comparison": "agents", "outcome": outcome, "rare": r["group"] == "count_rare",
                "clusters": r["clusters"], "estimand": r["estimand"], "method": r["method"], "source": "ademp2b"}
        _group(groups, tuple(sorted(meta.items())), meta, _seeds(r["setting"], r), r["adequate"], r["setting"])

    for r in load("ademp2c")["rows"]:                                   # alternative intervals
        if r.get("negative_control") or r["method"] == "percentile":    # the percentile: from 1 and 2B
            continue
        name = r["setting"]
        meta = {"comparison": "agents", "outcome": r["outcome_kind"], "rare": "-rare" in name,
                "clusters": "unequal" if "unequal" in name else "equal", "estimand": r["estimand"],
                "method": r["method"], "source": "ademp2c"}
        _group(groups, tuple(sorted(meta.items())), meta, _seeds(name, r), r["adequate"], name)

    d2 = load("ademp2d")
    for r in d2["rows"]:                                                # a family of primary comparisons
        if r["method"] != "bonferroni":
            continue
        # labelled by what the study generated and evaluated: jointly normal differences (a continuous outcome),
        # the percentile interval with Bonferroni levels, its family size, level and resamples - and a family is
        # within the tested conditions only where all of these are the analysis's own
        meta = {"comparison": "family", "outcome": "continuous", "rare": False, "clusters": r["clusters"],
                "estimand": "patient_weighted", "method": "percentile-bonferroni", "missing": r["missing"],
                "family_size": len(r["coverage"]), "alpha": d2["alpha"], "resamples": d2["bootstrap"],
                "source": "ademp2d"}
        ok = r["fwer_ok"] and r["simultaneous_adequate"]
        _group(groups, tuple(sorted(meta.items())), meta, r["seeds"], ok, r["setting"])

    for r in load("ademp3")["rows"]:                                    # action-level interventions
        if r.get("cross") or r["method"] == "branch_bootstrap" or r.get("structural_zero"):
            continue
        meta = {"comparison": "intervention", "outcome": "binary", "mechanism": r["dgm"],
                "clusters": r["sizes"] if r["dgm"] != "M" else f"branches {r['K']} (d {r['d']})",
                "estimand": r["estimand"],
                "method": r["method"], "source": "ademp3"}
        _group(groups, tuple(sorted(meta.items())), meta, r["S"], r["adequate"], r["setting"])

    table = []
    for g in groups.values():
        tested = sorted(int(s) for s in g["by_seeds"])
        frm = None
        for s in tested:
            if all(g["by_seeds"][str(t)] for t in tested if t >= s):
                frm = s
                break
        table.append({**g, "tested_seeds": tested, "tested_from": frm, "settings": sorted(set(g["settings"]))})
    a = load("ademp2a")["decision"]
    missing = {"source": "ademp2a",
               "outside": sorted(set(a.get("bias_warning_mechanisms") or [])
                                 | set(a.get("false_superiority_warning_mechanisms") or [])),
               "note": "with missing outcomes or lost worlds: the worst/best-case bounds first; these "
                       "missingness mechanisms biased the complete-case analysis or produced false winners"}
    return {"sources": SOURCES, "groups": sorted(table, key=lambda g: json.dumps(
        {k: g[k] for k in g if k not in ("by_seeds", "settings", "tested_seeds", "tested_from")}, sort_keys=True)),
            "missingness": missing}


def lookup(table: Dict, seeds: int, **conditions) -> Dict:
    """The reporting state for an analysis under `conditions` (comparison, outcome, rare,
    clusters, estimand, method, mechanism, missing - as far as known) with `seeds` seeds."""
    matches = [g for g in table["groups"] if all(g.get(k) == v for k, v in conditions.items())]
    if not matches:
        return {"state": "outside", "reason": "no empirically tested condition matches", "evidence": []}
    evidence = [{"source": g["source"], "tested_from": g["tested_from"], "settings": len(g["settings"])}
                for g in matches]
    tested = sorted({s for g in matches for s in g["tested_seeds"]})
    if all(g["tested_from"] is not None and seeds >= g["tested_from"] for g in matches):
        frm = max(g["tested_from"] for g in matches)
        return {"state": "within", "reason": f"within empirically tested operating conditions (from {frm} seeds)",
                "evidence": evidence}
    if seeds < min(tested):
        return {"state": "outside", "reason": f"fewer seeds than ever tested ({min(tested)})", "evidence": evidence}
    if seeds > max(tested):
        return {"state": "outside", "reason": f"more seeds than ever tested ({max(tested)}) without adequacy there",
                "evidence": evidence}
    return {"state": "inadequate", "reason": f"tested at {', '.join(map(str, tested))} seeds and found inadequate "
                                             f"at {seeds} or the nearest tested count", "evidence": evidence}


def load_table() -> Dict:
    with open(PACKAGED) as f:
        return json.load(f)


def markdown(table: Dict) -> str:
    lines = ["# Empirically tested operating conditions", "",
             "Derived by `python -m planspiel.conditions --write` from the archived final runs "
             "(" + ", ".join(f"[{k}]({v})" for k, v in table["sources"].items()) + ") - not typed by hand. "
             "\"Tested from\": the smallest tested seed count from which the method was adequate at every "
             "larger tested count (coverage >= 0.95 - 3 MCSE - 0.01; failures and, for nulls, rejection within "
             "their limits); \"-\": not adequate at the largest tested count. Within these conditions an "
             "analysis is within empirically tested operating conditions - this does not make a scenario one "
             "of the tested data-generating mechanisms.", "",
             "| Comparison | Outcome | Rare | World sizes | Mechanism | Estimand | Method | Adequate at 10 / 30 / 100 "
             "seeds | Tested from | Source |", "|---|---|---|---|---|---|---|---|---|---|"]
    for g in table["groups"]:
        cells = " / ".join({True: "yes", False: "no"}[g["by_seeds"][str(s)]] if str(s) in g["by_seeds"] else "-"
                           for s in SEEDS)
        family = (f" of {g['family_size']}, alpha {g['alpha']}, {g['resamples']} resamples" if "family_size" in g else "")
        lines.append(f"| {g['comparison']}{family}{' (missing)' if g.get('missing') else ''} | {g['outcome']} | "
                     f"{'yes' if g.get('rare') else ''} | {g['clusters']} | {g.get('mechanism', '')} | {g['estimand']} | "
                     f"{g['method']} | {cells} | {g['tested_from'] or '-'} | {g['source']} |")
    m = table["missingness"]
    lines += ["", f"Missing outcomes and lost worlds ({m['source']}): {m['note']}: " + ", ".join(m["outside"]) + "."]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- the table of numerical environments

# what a row of tested_environments.json may say was measured on its build (the table explains each word)
MEASUREMENTS = ("reference_worlds", "analysis_payload", "full_suites", "validation_studies")


def environment_problems(table: Optional[Dict] = None) -> List[str]:
    """What a release must not ship with, in the table of numerical environments: a platform that is meant to be
    supported (`supported_platforms`) and has no row - a user there gets exploratory results at most, and nothing
    else says so; a row that names a measurement the table does not explain; this build on the incompatible
    list. [] when there is none."""
    from . import identity, stats
    table = table if table is not None else stats.tested_environments()
    have = {(r["system"], r["machine"]) for r in table["rows"]}
    out = [f"{p['system']} {p['machine']}: meant to be supported and no row of the table lists it - a user there "
           "gets exploratory results at most"
           for p in table.get("supported_platforms", []) if (p["system"], p["machine"]) not in have]
    for r in table["rows"]:
        unknown = [m.get("what") for m in r.get("measured", []) if m.get("what") not in MEASUREMENTS]
        if unknown or not r.get("measured"):
            out.append(f"{r['python']} {r['numpy']} {r['scipy']} {r['system']} {r['machine']}: a row says what was "
                       f"measured on it, in the table's words (found {unknown or 'nothing'})")
    here = identity.numerical_tuple(identity.environment())
    if tuple(here[k] for k in stats.ENVIRONMENT_KEYS) in {tuple(r[k] for k in stats.ENVIRONMENT_KEYS)
                                                          for r in table["incompatible"]}:
        out.append("this build is on the table's incompatible list")
    return out


def environment_report() -> str:
    """The table, this build's status in it and the problems - what `--environments` prints."""
    from . import identity, stats
    table, here = stats.tested_environments(), identity.environment()
    t = identity.numerical_tuple(here)
    lines = ["Numerical environments that were measured (planspiel/tested_environments.json):"]
    for r in table["rows"]:
        lines.append(f"  CPython {r['python']} (measured {r['measured_python']}), NumPy {r['numpy']}, SciPy {r['scipy']}, "
                     f"{r['system']} {r['machine']}: " + "; ".join(f"{m['what']} {m['date']}" for m in r["measured"]))
    lines.append(f"  known incompatible: {len(table['incompatible'])}")
    try:
        status = stats.environment_state([here], here)["status"]
    except stats.EnvironmentIncompatible:
        status = "KNOWN INCOMPATIBLE"
    lines.append(f"this build: CPython {t['python_full']}, NumPy {t['numpy']}, SciPy {t['scipy']}, {t['system']} "
                 f"{t['machine']}: {status}")
    return "\n".join(lines + [f"PROBLEM {p}" for p in environment_problems(table)])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="The empirically tested operating conditions, from the archived ADEMP results.")
    p.add_argument("--environments", action="store_true",
                   help="the table of numerical environments, this build's status in it, and what a release must "
                        "not ship with (exit 1): a platform meant to be supported without a row, a row that does "
                        "not say what was measured, this build known incompatible")
    p.add_argument("--write", action="store_true", help="write tested_conditions.json and docs/validation/conditions.md")
    p.add_argument("--folder", default=os.path.join(HERE, "..", "..", "docs", "validation"),
                   help="where the archived results are (default: the repository's docs/validation)")
    args = p.parse_args()
    if args.environments:
        import sys
        print(environment_report())
        sys.exit(1 if environment_problems() else 0)
    t = derive(args.folder)
    if args.write:
        with open(PACKAGED, "w") as f:
            json.dump(t, f, indent=1, sort_keys=True)
        with open(os.path.join(args.folder, "conditions.md"), "w") as f:
            f.write(markdown(t))
    print(markdown(t))
