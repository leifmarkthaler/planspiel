"""Temporal-integrity records: evidence made once and read by experiments.

`checks.temporal_integrity` runs a scenario again with every later draw replaced and compares what was decided
before each cut. That is a property of a scenario's code in a world configuration, shown on a sample of seeds;
an experiment does not repeat it. It reads a **record** of it.

What a record establishes: that the scenario it names, in each world configuration it names, passed this
procedure - the implementation and rule version it names, on the seeds, cuts and limits it names - with the
code it names. It does not establish temporal integrity for every execution: other seeds, other configurations,
other policies and code the declarations do not describe are outside it.

A record is bound to
- the simulation digest of the code that made it (identity.fingerprints - computed without the records);
- the sampling protocol, the rule (RULE), the format (FORMAT) and the implementation;
- the scenario: its module, and for a scenario or model outside the package its own digest
  (identity.scenario_identity);
- each world configuration, complete: every world axis of the scenario with its value, defaults filled in;
- the seeds, the cut shares, the decision budget and the policies it ran.

`status_for` gives a world configuration the status of the first record that matches all of that: passed,
failed, not applicable (nothing is drawn after any cut and no draw is undeclared, in every run of that
configuration) - or "not executed": no record, a record of other code, another rule, format or protocol,
another scenario, a configuration it does not name, a configuration whose cuts were not all tested (a course
ended by the decision budget is never a successful verification), a record that is malformed. Never "passed".

The packaged records live in `evidence/temporal/<scenario>.json`: data only, in a directory that no digest of
the package covers (identity.EVIDENCE_DIR), with a digest of their own (identity.evidence_digest). No module
imports from it; this module reads it. Because a record names the simulation digest, any change to a
simulation-class file makes every record stale: `python -m planspiel.temporal write` makes them again and
`compare` makes them again and compares them with the packaged ones - the release step.

    python -m planspiel.temporal make <scenario> --out record.json [--world '{"jobs": 3}' ...]
    python -m planspiel.temporal write | compare | digest
"""
import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

from . import identity
from .checks import CUTS, casts, temporal_integrity
from .scenarios import load

RULE = "temporal-integrity/1"
FORMAT = 1
IMPLEMENTATION = "planspiel.checks.temporal_integrity"
SEEDS = (0, 1, 2, 3, 4)
BUDGET = 500
STATUSES = ("passed", "failed", "not tested", "not applicable")
CAUTION = ("failed", "not tested", "passed", "not applicable")     # which of several matching records decides
SCOPE = ("Each configuration listed here passed this procedure, or did not, as its status says: the scenario was "
         "run again on the seeds, cut shares, decision budget and policies listed, with every draw effective after "
         "a cut replaced, and what was decided before the cut compared. That is not temporal integrity for every "
         "execution: other seeds, configurations and policies, and code that the scenario's `at` declarations do "
         "not describe, are outside this record.")
FOLDER = os.path.join(identity.ROOT, *identity.EVIDENCE_DIR.strip("/").split("/"), "temporal")

# The world configurations of the packaged records: each scenario's default world and the configurations the
# packaged experiment files use (experiments/*.yaml), as given there; `complete` fills in the defaults.
PACKAGED: Dict[str, List[Dict]] = {
    "causal_reference": [{}, {"patients": 10}, {"patients": 10, "noise": "sequential"}, {"patients": 6}],
    "causal_reference_shared": [{}, {"pairs": 3, "slots": 1}, {"pairs": 3, "slots": 2}],
    "declarative_reference": [{}, {"patients": 6}],
    "illness_x": [{}, {"patients": 2, "spacing_min": 0}] + [
        {"patients": p, "spacing_min": s, "scan_2_units": 1} for p in (1, 2) for s in (30, 0)],
    "illness_y": [{}] + [{"patients": p, "spacing_min": s} for p in (1, 2) for s in (30, 0)],
    "information_acquisition": [{}] + [{"subjects": 10, "prevalence": p} for p in (0.1, 0.3, 0.6)],
    "long_term_monitoring": [{}, {"months": 24}],
    "shared_bay": [{}] + [{"jobs": j, "south_delay_min": d, "bay_free_min": b}
                          for j in (1, 2) for d in (0, 10) for b in (0, 20)],
    "triage_desk": [{}, {"patients": 6, "spacing_min": 0, "doctors": 1}, {"patients": 6, "spacing_min": 0, "doctors": 2}],
    "two_job_queue": [{}] + [{"j1_minutes": m, "j1_weight": w} for m in (30, 20) for w in (1, 4)],
}


def complete(engine, world: Optional[Dict]) -> Dict:
    """The complete world configuration: every world axis of the scenario with its value - the given one, else
    its default - and any other given key (a declarative model's parameter) as given. Without a seed."""
    given = {k: v for k, v in (world or {}).items() if k != "seed"}
    out = {axis: given.get(axis, spec.get("default")) for axis, spec in (getattr(engine, "WORLD", None) or {}).items()}
    out.update({k: v for k, v in given.items() if k not in out})
    return out


def _same(a: Any, b: Any) -> bool:
    """Typed equality of configurations: 1 is not 1.0 and not True."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(v, b[k]) for k, v in a.items())
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def _scenario(engine) -> Dict:
    found = dict(identity.scenario_identity(engine))
    found.pop("note", None)
    return found


def make(engine, worlds: List[Dict], seeds=SEEDS, cuts=CUTS, budget: int = BUDGET) -> Dict:
    """The record of the scenario in the given world configurations: the procedure run once per configuration,
    with the scenario's scripted policies. A configuration is "not applicable" when, over all its runs, no draw
    was perturbed (nothing is drawn after any cut) and no draw was undeclared, at setup or later, and every cut
    was tested; "not tested" when a course ended by the decision budget or nothing was perturbed otherwise."""
    seeds, cuts = [int(s) for s in seeds], [float(c) for c in cuts]
    configurations, seen = [], []
    for world in worlds:
        full = complete(engine, world)
        if any(_same(full, other) for other in seen):
            continue
        seen.append(full)
        given = {k: v for k, v in full.items() if v is not None}
        res = temporal_integrity(engine, seeds, [given], cuts=tuple(cuts), budget=budget)
        draws = {k: sum(c[k] for c in res["coverage"].values())
                 for k in ("perturbed", "kept", "undeclared_setup", "undeclared_later")}
        status = res["status"]
        if (status == "not tested" and not res["not_tested"] and draws["perturbed"] == 0
                and draws["undeclared_setup"] == 0 and draws["undeclared_later"] == 0):
            status = "not applicable"
        configurations.append({"world": full, "status": status, "failures": res["failures"][:50],
                               "failed": len(res["failures"]), "not_tested": len(res["not_tested"]),
                               "draws": draws})
    return {"format": FORMAT, "rule": RULE, "implementation": IMPLEMENTATION,
            "simulation_digest": identity.fingerprints()["simulation_digest"],
            "sampling_protocol": identity.SAMPLING_PROTOCOL, "scenario": _scenario(engine),
            "seeds": seeds, "cuts": cuts, "budget": budget, "policies": sorted(casts(engine)),
            "configurations": configurations, "scope": SCOPE}


def problems(record: Any) -> List[str]:
    """Why something is not a well-formed record - the fields, their types and the statuses - or []."""
    if not isinstance(record, dict):
        return [f"a record is a mapping, not {type(record).__name__}"]
    out = []
    for field, kind in (("format", int), ("rule", str), ("implementation", str), ("simulation_digest", str),
                        ("sampling_protocol", int), ("scenario", dict), ("seeds", list), ("cuts", list),
                        ("budget", int), ("policies", list), ("configurations", list)):
        value = record.get(field)
        if not isinstance(value, kind) or isinstance(value, bool):
            out.append(f"{field}: {'missing' if field not in record else type(value).__name__}")
    if out:
        return out
    for i, c in enumerate(record["configurations"]):
        if not isinstance(c, dict) or not isinstance(c.get("world"), dict) or c.get("status") not in STATUSES:
            out.append(f"configuration {i}: a world and a status of {STATUSES}")
    return out


def read(path: str) -> Tuple[Optional[Dict], Optional[str]]:
    """(record, None), or (None, why it cannot be used): a file that is absent, not JSON, or not a record."""
    try:
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
    except (OSError, ValueError) as e:
        return None, f"{path}: {type(e).__name__}: {e}"
    wrong = problems(record)
    return (None, f"{path}: malformed - {'; '.join(wrong)}") if wrong else (record, None)


def write(path: str, record: Dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=1, sort_keys=True)
        f.write("\n")


def _mismatch(engine, record: Any) -> Optional[str]:
    """Why a record says nothing about this scenario with this code, or None."""
    wrong = problems(record)
    if wrong:
        return f"malformed record - {'; '.join(wrong)}"
    if record["format"] != FORMAT:
        return f"a record of format {record['format']}; this code reads format {FORMAT}"
    if record["rule"] != RULE:
        return f"a record under the rule {record['rule']}; this code knows {RULE}"
    if record["implementation"] != IMPLEMENTATION:
        return f"a record of another implementation ({record['implementation']})"
    if record["sampling_protocol"] != identity.SAMPLING_PROTOCOL:
        return (f"a record of sampling protocol {record['sampling_protocol']}; this code draws under "
                f"{identity.SAMPLING_PROTOCOL}")
    if record["simulation_digest"] != identity.fingerprints()["simulation_digest"]:
        return "a record of other code (its simulation digest is not this code's) - stale"
    if not _same(record["scenario"], _scenario(engine)):
        return "a record of another scenario, or of another source of this scenario"
    return None


def status_for(engine, world: Optional[Dict], records: List[Any]) -> Dict:
    """{"status", "reason"} of one world configuration: the status of the first record that matches this
    scenario and code and names the configuration - passed, failed or not applicable - else "not executed" with
    the reason. A configuration whose record says "not tested" is not executed."""
    full, reasons, found = complete(engine, world), [], []
    for record in records:
        why = _mismatch(engine, record)
        if why:
            reasons.append(why)
            continue
        named = [c for c in record["configurations"] if _same(c["world"], full)]
        found += [(c["status"], record) for c in named]
        if not named:
            reasons.append("no record names this world configuration")
    if found:
        # several matching records: the most cautious status wins - a record that says "passed" cannot overrule one
        # that says "failed", nor one that did not test every cut; the order of the records plays no part
        status, record = min(found, key=lambda x: CAUTION.index(x[0]))
        procedure = {k: record[k] for k in ("seeds", "cuts", "budget", "policies")}
        if status == "not tested":
            return {"status": "not executed", "procedure": procedure,
                            "reason": "the record's procedure did not test every cut of this configuration (a course "
                                      "ended by the decision budget, or nothing was perturbed while draws were "
                                      "undeclared)"}
        return {"status": status, "reason": None, "procedure": procedure}
    return {"status": "not executed",
            "reason": "; ".join(dict.fromkeys(reasons)) or "no temporal-integrity record for this scenario"}


def packaged(engine) -> Tuple[Optional[Dict], Optional[str]]:
    """The packaged record of a packaged scenario, or (None, why there is none)."""
    name = engine.__name__.rsplit(".", 1)[-1]
    path = os.path.join(FOLDER, f"{name}.json")
    if not _scenario(engine).get("packaged") or not os.path.exists(path):
        return None, f"no packaged record for {engine.__name__}"
    return read(path)


def experiment_check(engine, rows: List[Dict], records: Optional[List[Any]] = None) -> Dict:
    """The check `temporal_integrity` of an experiment: per world configuration of its original worlds, the
    status the records give it (those supplied, then the packaged one). Failed: the rows of the failed
    configurations are the affected cases. Not executed: the rows of the configurations without a usable record
    (`not_executed_for`) - it blocks inference for the comparisons that read them and does not fail the run
    (`blocks`: the worlds themselves ran). Not applicable: every configuration is. Passed: otherwise."""
    from .experiment import CHECKS
    found = list(records or [])
    own, _ = packaged(engine)
    if own is not None:
        found.append(own)
    configs: List[Dict] = []
    for r in rows:
        if r.get("method", "original") != "original":
            continue
        full = complete(engine, r.get("config") or {})
        entry = next((c for c in configs if _same(c["world"], full)), None)
        if entry is None:
            entry = {"world": full, "procedure": None, **status_for(engine, full, found), "rows": []}
            configs.append(entry)
        entry["rows"].append(r.get("id"))
    failed = [c for c in configs if c["status"] == "failed"]
    missing = [c for c in configs if c["status"] == "not executed"]
    if failed:
        status = "failed"
    elif missing or not configs:
        status = "not executed"
    elif all(c["status"] == "not applicable" for c in configs):
        status = "not applicable"
    else:
        status = "passed"
    reason = None
    if status == "not executed":
        reason = ("no world to read a record for" if not configs else
                  "temporal integrity is not established for " + str(len(missing)) + " of " + str(len(configs))
                  + " world configurations: " + "; ".join(dict.fromkeys(c["reason"] for c in missing)))
    elif status == "not applicable":
        reason = "nothing is drawn after any cut and no draw is undeclared, in every recorded configuration"
    known = CHECKS["temporal_integrity"]
    return {"check": known["name"], "id": "temporal_integrity", "scope": known["scope"], "status": status,
            "n": len(configs), "passed": sum(1 for c in configs if c["status"] in ("passed", "not applicable")),
            "seeds": None, "configurations": len(configs),
            "by_configuration": [{"world": c["world"], "status": c["status"], "reason": c["reason"],
                                  "procedure": c["procedure"]} for c in configs],
            "procedures": _procedures(configs),
            "failures": [f"temporal integrity failed for the world configuration {json.dumps(c['world'], sort_keys=True)} "
                         "in its record" for c in failed][:50]
            + [f for record in found if isinstance(record, dict) and not _mismatch(engine, record)
               for rc in record["configurations"] for c in failed if _same(rc["world"], c["world"])
               for f in rc.get("failures", [])][:50],
            "affected": [{"row": i} for c in failed for i in c["rows"]], "unidentified": 0,
            "not_executed_for": [i for c in missing for i in c["rows"]],
            "blocks": "inference", **({"reason": reason} if reason else {})}


def _procedures(configs: List[Dict]) -> List[Dict]:
    """How large the recorded procedure was, over the configurations that have a record: the distinct (number of
    seeds, cut shares, decision budget) with the number of configurations each covers."""
    sizes: Dict[tuple, int] = {}
    for c in configs:
        p = c.get("procedure")
        if p:
            key = (len(p["seeds"]), tuple(p["cuts"]), p["budget"])
            sizes[key] = sizes.get(key, 0) + 1
    return [{"seeds": k[0], "cuts": list(k[1]), "budget": k[2], "configurations": n} for k, n in sorted(sizes.items())]


def make_packaged(names: Optional[List[str]] = None) -> Dict[str, Dict]:
    return {name: make(load(name), PACKAGED[name]) for name in (names or sorted(PACKAGED))}


def compare_packaged(names: Optional[List[str]] = None) -> List[str]:
    """The packaged records made again and compared with those in the package: [] when each is the same record,
    else what differs - the release step that no digest can replace."""
    out = []
    for name, fresh in make_packaged(names).items():
        stored, problem = read(os.path.join(FOLDER, f"{name}.json"))
        if problem:
            out.append(problem)
        elif stored != fresh:
            keys = sorted(k for k in set(stored) | set(fresh) if stored.get(k) != fresh.get(k))
            out.append(f"{name}: the packaged record differs from the record made now in {keys}")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Temporal-integrity records: make one for a scenario, or make, "
                                                 "compare and digest the packaged ones.")
    parser.add_argument("command", choices=["make", "write", "compare", "digest"],
                        help="make: a record for one scenario; write: the packaged records again; compare: the "
                             "packaged records made again against those in the package (exit 1 on a difference); "
                             "digest: the digest of the packaged records")
    parser.add_argument("scenario", nargs="?", help="make: a packaged scenario, a module or model:<file>")
    parser.add_argument("--out", help="make: the file to write the record to")
    parser.add_argument("--world", action="append", default=[],
                        help='make: a world configuration as JSON, e.g. \'{"jobs": 3}\' (repeatable; default: the '
                             "scenario's default world)")
    parser.add_argument("--seeds", type=int, default=len(SEEDS), help="make: seeds 0..n-1 (default 5)")
    parser.add_argument("--budget", type=int, default=BUDGET, help="make: decisions per course (default 500)")
    args = parser.parse_args()
    if args.command == "make":
        if not args.scenario or not args.out:
            sys.exit("make: a scenario and --out FILE")
        made = make(load(args.scenario), [json.loads(w) for w in args.world] or [{}], range(args.seeds),
                    budget=args.budget)
        write(args.out, made)
        for conf in made["configurations"]:
            print(f"{conf['status']}: {json.dumps(conf['world'], sort_keys=True)}")
        sys.exit(1 if any(conf["status"] == "failed" for conf in made["configurations"]) else 0)
    if args.command == "write":
        for scenario_name, made in make_packaged().items():
            write(os.path.join(FOLDER, f"{scenario_name}.json"), made)
            print(f"{scenario_name}: " + ", ".join(conf["status"] for conf in made["configurations"]))
        print(f"records digest {identity.evidence_digest()}")
    elif args.command == "compare":
        differences = compare_packaged()
        print("\n".join(differences) or f"every packaged record is the record made now; records digest "
                                        f"{identity.evidence_digest()}")
        sys.exit(1 if differences else 0)
    else:
        print(identity.evidence_digest())
