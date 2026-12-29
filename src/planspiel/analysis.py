"""The analysis of an experiment's worlds - what is computed and reported from them.

Split out of experiment.py so the analysis has its own fingerprint
(identity.analysis_digest): per-agent outcomes and their intervals, the comparisons
(stats.compare / compare_axis), the descriptive intervention effects, the coupling
statement, and the report (markdown). Nothing here runs a world or changes one; the
simulation never imports this module (tests/test_identity_split.py). Moved unchanged -
methods, interfaces and result formats are the same; experiment.py re-exports every
name.
"""
import json
import math
from types import ModuleType
from typing import Any, Dict, List, Optional

from . import core, explain, stats
from .scenarios import checked_outcome, display_label, subjects


def final_state(row: Dict) -> Optional[Dict]:
    """A recorded world's last state (its start when it took no step)."""
    return row["steps"][-1]["state"] if row["steps"] else row["start"]


def outcomes(rows: List[Dict], engine: ModuleType, *, starts: Optional[Dict] = None) -> List[Dict]:
    """Per agent, every METRICS field over the patients of its original worlds
    (ok runs only) - safety measures first, then in METRICS order. No score
    across fields: each is reported in its own terms."""
    return outcomes_with_settings(rows, engine, starts=starts)[0]


def outcomes_with_settings(rows: List[Dict], engine: ModuleType, *, starts: Optional[Dict] = None):
    """`_outcomes_with_settings` of recorded rows in memory, admitted first (stats.admitted): every complete row of
    one readable producer; `starts`: {row id: producer} - the recorded start producer of a world without steps."""
    return _outcomes_with_settings(stats.admitted(rows, starts), engine)


def _outcomes_with_settings(rows: List[Dict], engine: ModuleType):
    """(the table of `outcomes`, the settings of its intervals). The intervals of the table (`ci95_seeds`) are
    descriptive: each policy's own subject-weighted mean, at 95 %, with the table's own repetitions and seed
    (DESCRIPTIVE_INTERVAL) - never a comparison's estimand, adjusted level or seed. The settings are given
    once for the table, with the library versions of a call that gave an interval - and only where at least
    one row has an interval: None for a table without any (no rows, only counts, too few seeds, every
    interval unavailable); the rows keep their counts and reasons."""
    used: Dict = {}
    by_agent: Dict[str, List[Dict]] = {}
    seed_of: Dict[str, List] = {}               # per agent: the seed of each outcome (the cluster)
    for r in rows:
        if r["method"] == "original" and r["ok"]:
            final = final_state(r)
            pids = subjects(engine, final)
            where = f" of seed {(r.get('config') or {}).get('seed')} under {r['agent']}"
            by_agent.setdefault(r["agent"], []).extend(checked_outcome(engine, final, pid, where) for pid in pids)
            seed_of.setdefault(r["agent"], []).extend([(r.get("config") or {}).get("seed")] * len(pids))
    seeds = {a: set(v) for a, v in seed_of.items()}
    order = sorted(engine.METRICS, key=lambda k: not engine.METRICS[k].get("safety"))
    table = []
    for agent, outs in by_agent.items():
        for field in order:
            m = engine.METRICS[field]
            if m["kind"] == "label":
                continue
            got = [(o[field], s) for o, s in zip(outs, seed_of[agent]) if o.get(field) is not None]
            values = [v for v, _ in got]
            row = {"agent": agent, "metric": field, "kind": m["kind"], "unit": m.get("unit"),
                   "better": m.get("better"), "safety": bool(m.get("safety")), "patients": len(outs),
                   "seeds": len({sd for _, sd in got}), "n": len(values)}
            # a flag is a rate in any spelling (bool, 0 / 1): its domain is checked where it is read. A truth
            # metric is a rate only when every value is a bool
            if m["kind"] == "flag" or (m["kind"] == "truth" and all(isinstance(v, bool) for v in values)):
                ci, ci_reason = seed_interval_details([(float(v), s) for v, s in got], used=used)
                # the seed is the independent unit: no interval over the subjects of all seeds as if independent
                true = sum(1 for v in values if v)
                row.update(true=true, rate=round(true / len(values), 4) if values else None,
                           ci95_seeds=ci)
                if ci_reason:
                    row["ci95_reason"] = ci_reason
            elif m["kind"] in ("category", "truth"):
                row.update(counts={str(v): values.count(v) for v in sorted(set(values), key=str)})
            else:
                # the mean: an exact sum in the order the values were met; unavailable with its reason when it
                # cannot be formed - never a number that is not finite, and no observation is dropped to get one
                mean, mean_reason = None, None
                try:
                    mean = round(stats.total(values) / len(values), 3) if values else None
                except stats.Unavailable as e:
                    mean_reason = e.reason
                ci, ci_reason = seed_interval_details([(float(v), s) for v, s in got], used=used)
                low, high = min(values, default=None), max(values, default=None)
                row.update(mean=mean, ci95_seeds=ci, min=low, max=high)
                if not all(math.isfinite(v) for v in values):   # min and max treat a NaN by where it stands
                    row.update(min=None, max=None, extrema_reason=stats.NON_FINITE_VALUE)
                if mean_reason:
                    row["mean_reason"] = mean_reason
                if ci_reason:
                    row["ci95_reason"] = ci_reason
            table.append(row)
    # the settings say something only where an interval was obtained: read from the rows, not from the defaults
    return table, ({**DESCRIPTIVE_INTERVAL, **used} if any(has_interval(row) for row in table) else None)


def has_interval(row: Dict) -> bool:
    """A row of the outcome table with a descriptive seed interval: two finite numbers ([0, 0] is one)."""
    ci = row.get("ci95_seeds")
    return (isinstance(ci, list) and len(ci) == 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in ci))


FEW_SEEDS = 10      # fewer contributing seeds: an interval is reported, marked as weak


# the descriptive intervals of the outcome table: their own settings, apart from a comparison's
DESCRIPTIVE_SEED = stats.RNG_SEED
DESCRIPTIVE_INTERVAL = {"method": "percentile bootstrap over seeds", "implementation": stats.PERCENTILE_METHOD,
                        "generator": stats.PCG64_GENERATOR, "bootstrap_seed": DESCRIPTIVE_SEED, "reps": 2000,
                        "batch": stats.BATCH, "alpha": 0.05, "estimand": "patient_weighted",
                        "quantile": stats.SCIPY_QUANTILE, "rounded_to": 4}


def seed_interval(values: List, reps: int = 2000, alpha: float = 0.05) -> Optional[List[float]]:
    """(1 - alpha) interval of a patient-weighted mean (a rate: of 0/1), by the
    percentile bootstrap over seeds (stats.percentile_interval, seed 0): whole seeds resampled.
    values: [(value, seed)]. None with fewer than two seeds. Rounded for the
    descriptive table."""
    return seed_interval_details(values, reps, alpha)[0]


def seed_interval_details(values: List, reps: int = 2000, alpha: float = 0.05, used: Optional[Dict] = None):
    """(interval, None), (None, None) with fewer than two seeds, or (None, reason) when the interval cannot be
    computed: a seed's sum that cannot be formed, a bootstrap replicate that cannot be computed (the
    distribution is then not valid - no replicate is removed or redrawn), or a quantile that is not finite."""
    by_seed: Dict[Any, List[float]] = {}
    for v, s in values:
        by_seed.setdefault(s, []).append(v)
    try:
        clusters = stats.clusters_of(by_seed)                # seeds in the order of their text, exact sums
    except stats.Unavailable as e:
        return None, e.reason
    result = stats.percentile_interval(clusters, "patient_weighted", alpha, reps, DESCRIPTIVE_SEED, stats.BATCH)
    if result.seeds < 2:
        return None, None
    if result.interval is None:
        return None, result.reason
    if used is not None:                                    # the library versions of a call that gave an interval
        used.update(numpy=result.settings["numpy"], scipy=result.settings["scipy"])
    return [round(result.interval[0], 4), round(result.interval[1], 4)], None


OUTCOME_ORDER = ("substituted", "not_eligible", "not_forced", "altered", "rejected", "applied")


BRANCH_LABEL = {"checkpoint": "checkpoint branch",
                "replay": "replay branch (recorded with the replay method)",
                None: "branch (its method is not recorded in this report)"}


def branch_method_of(s: Dict) -> Optional[str]:
    """The branch method a saved report was recorded with: "checkpoint" (the summary's branching block, or efficiency
    entries of checkpoint_branch - since 0.5.5), "replay" (efficiency entries of replay_branch - before), or None
    (no branch recorded - nothing to claim)."""
    if (s.get("branching") or {}).get("method"):
        return "checkpoint"
    entries = s.get("efficiency") or []
    if any("checkpoint_branch" in e for e in entries):
        return "checkpoint"
    if any("replay_branch" in e for e in entries):
        return "replay"
    return None


def intervention_outcome(world: Dict, job: Dict) -> Dict:
    """What happened to an intervention in one world (a checkpoint branch or its full rerun) at decision k + 1, per
    bound target (`job["targets"]`, else `job["decider"]`, else every decider of the record): due there; the
    decision's provenance - forced, with the supplied action, and the action proposed to the engine; accepted or
    rejected by the scenario (invalid_actions); the action the engine applied (its normalised form - a default
    filled in is still the supplied action). Per target and for the world: not_eligible (not due), not_forced (no
    forced provenance with exactly the supplied action - a coincident scripted answer is no intervention),
    altered (accepted, but the applied action contradicts a supplied value), rejected, applied. {"status", "supplied", "targets": {key: {...}}}; "unknown" without the record."""
    k = job["k"]
    supplied = job.get("action")
    steps = world.get("steps") or []
    if len(steps) <= k:
        return {"status": "unknown", "supplied": supplied, "targets": {},
                "reason": f"no decision {k + 1} recorded"}
    record = steps[k]["record"]
    decided = list(record.get("decided") or [])
    targets = list(job.get("targets") or ([job["decider"]] if job.get("decider") else decided))
    agents = record.get("agents") or {}
    out = {}
    for t in targets:
        prov = agents.get(t) or {}
        due = t in decided
        forced = prov.get("kind") == "forced" and prov.get("action") == supplied \
            and (record.get("proposed_actions") or {}).get(t) == supplied
        rejected = (record.get("invalid_actions") or {}).get(t)
        applied = (record.get("applied_actions") or {}).get(t)
        # normalisation may fill in what was not supplied; it may not change what was
        kept = isinstance(applied, dict) and isinstance(supplied, dict) and all(
            k in applied and applied[k] == v for k, v in supplied.items())
        status = ("not_eligible" if not due else "not_forced" if not forced else
                  "rejected" if rejected is not None else "applied" if kept else "altered")
        out[t] = {"status": status, "due": due, "kind": prov.get("kind"), "supplied": prov.get("action"),
                  "proposed": (record.get("proposed_actions") or {}).get(t), "accepted": due and rejected is None,
                  "rejection": rejected, "applied": (record.get("applied_actions") or {}).get(t)}
    statuses = [v["status"] for v in out.values()]
    # a decision forced on a key outside the bound set: the intervention reached someone else
    elsewhere = sorted(a for a, p in agents.items() if a not in targets and (p or {}).get("kind") == "forced")
    if elsewhere:
        statuses.append("substituted")
    status = next((s for s in OUTCOME_ORDER if s in statuses), "not_eligible")   # no target: not eligible
    return {"status": status, "supplied": supplied, "targets": out, "forced_elsewhere": elsewhere,
            # bound keys not due in this world (a rerun may lose eligibility): kept apart from the eligible ones
            "lost": sorted(t for t, v in out.items() if not v["due"]),
            "eligible": sorted(t for t, v in out.items() if v["due"])}


# ---------------------------------------------------------------- pairs: admitted with all their members

SUBSTANTIVE = ("id", "method", "ok", "agent", "config", "start", "steps")     # what is evidence in a recorded row
BRANCH_METHODS = ("checkpoint_branch", "replay_branch")                       # replay_branch: records before 0.5.5
PLACES = {"original": ("original",), "branch": BRANCH_METHODS, "full": ("full_rerun",)}
ROLE = {"original": "original", "branch": "branch", "full": "full rerun"}


def _differs(a: Dict, b: Dict) -> Optional[str]:
    """The first substantive field in which two records differ (typed content, stats.same_record) - or None."""
    for field in SUBSTANTIVE:
        if (field in a) != (field in b) or (field in a and not stats.same_record(a[field], b[field])):
            return field
    return None


def _same_completion(a: Dict, b: Dict) -> bool:
    return type(a.get("ok")) is type(b.get("ok")) and a.get("ok") == b.get("ok")


def _contradictions(name: str, original: Dict, branch, full) -> None:
    """Explicit contradictions of method and configuration between the complete members of one pair - a
    ValueError naming the pair, the role and the field (the links a member states: _links). What a member does
    not say (no method or configuration - earlier and hand-built inputs) is not a contradiction."""
    members = {"original": original, "branch": branch, "full": full}
    for role, m in members.items():
        if not isinstance(m, dict) or not m.get("ok"):
            continue
        if "method" in m and m["method"] not in PLACES[role]:
            raise ValueError(f"{stats.INTAKE}: {name}: the {ROLE[role]} names its `method` as {m['method']!r} - in "
                             f"this place a record is {' or '.join(PLACES[role])}")
        if role != "original" and "config" in m and "config" in original \
                and not stats.same_record(m["config"], original["config"]):
            raise ValueError(f"{stats.INTAKE}: {name}: the {ROLE[role]}'s `config` {m['config']!r} is not the "
                             f"original's {original['config']!r} - a pair is one world, seed included")


def _copies(member, rows: Optional[List[Dict]]) -> List[Dict]:
    """A pair member and, where rows are given, every supplied row of its id: the copies of that record."""
    out = [member]
    if rows is not None and "id" in member:
        out += [r for r in rows if isinstance(r, dict) and r is not member and "id" in r
                and stats.same_record(r["id"], member["id"])]
    return out


def _links(name: str, k, original: Dict, branch, full, rows: Optional[List[Dict]]) -> None:
    """What a complete branch or full rerun states about where it belongs must be this pair's own relation - in
    the pair's copy and in every supplied row of the same id, also where the pair's copy states nothing: a
    `parent` on the branch is the original's id, an `after_decision` on the branch is the pair's k, a
    `compares_to` on the full rerun is the id of the pair's branch (where that branch has an id). Typed
    comparison (stats.same_record). ValueError naming the pair, the role and the field. A copy that does not state
    a link is not a contradiction - such a member's link cannot be checked; a copy that did not complete is not
    examined."""
    if isinstance(branch, dict) and branch.get("ok"):
        for copy_ in _copies(branch, rows):
            if not copy_.get("ok"):
                continue
            if "parent" in copy_ and not stats.same_record(copy_["parent"], original.get("id")):
                raise ValueError(f"{stats.INTAKE}: {name}: the branch names its `parent` as {copy_['parent']!r}, "
                                 "not this original")
            if "after_decision" in copy_ and not stats.same_record(copy_["after_decision"], k):
                raise ValueError(f"{stats.INTAKE}: {name}: the branch records `after_decision` "
                                 f"{copy_['after_decision']!r}, the pair is of decision {k!r}")
    if isinstance(full, dict) and full.get("ok") and isinstance(branch, dict) and "id" in branch:
        for copy_ in _copies(full, rows):
            if copy_.get("ok") and "compares_to" in copy_ \
                    and not stats.same_record(copy_["compares_to"], branch["id"]):
                raise ValueError(f"{stats.INTAKE}: {name}: the full rerun names `compares_to` as "
                                 f"{copy_['compares_to']!r}, not this pair's branch {branch['id']!r}")


def _pair_members(pairs: List[Dict], starts, rows: Optional[List[Dict]] = None) -> List:
    """The complete members of the intervention pairs that are not already among `rows`, for one producer
    comparison with them: [(location, record, start producer)]. Before that, per pair: no explicit contradiction
    between its members (_contradictions); and, where rows are given (analyse), its original is exactly one of
    them - the same record by its substantive content, not merely the same id - and a branch or full rerun that
    is also among the rows does not differ from the row of its id. ValueError naming the pair otherwise. A member
    that did not complete is not read: it counts as failed where the effects are formed."""
    out = []
    for p in pairs:
        if not p.get("intervention"):
            continue
        original, branch, full = p.get("original"), p.get("branch"), p.get("full")
        if not isinstance(original, dict):
            raise ValueError(f"{stats.INTAKE}: a pair without its original record")
        oid = original.get("id")
        name = f"pair of original {oid}"
        if original.get("ok") and isinstance(branch, dict) and branch.get("ok"):
            _contradictions(name, original, branch, full)
            _links(name, p.get("k"), original, branch, full, rows)
            for role, m in (("original", original), ("branch", branch)):       # their final states form the effect
                steps = m.get("steps")
                if isinstance(steps, list) and steps and (not isinstance(steps[-1], dict)
                                                          or steps[-1].get("state") is None):
                    raise ValueError(f"{stats.INTAKE}: {name}: the {ROLE[role]} is complete and its last step has "
                                     "no `state`")
        matched = set()
        if rows is not None:
            same_id = [r for r in rows if isinstance(r, dict) and "id" in r and stats.same_record(r["id"], oid)]
            if not same_id:
                raise ValueError(f"{stats.INTAKE}: {name}: no supplied row has this id - an effect needs its "
                                 "original among the admitted rows")
            if len(same_id) > 1:
                raise ValueError(f"{stats.INTAKE}: {name}: {len(same_id)} supplied rows have this id - the "
                                 "reference is ambiguous")
            if not _same_completion(same_id[0], original):
                raise ValueError(f"{stats.INTAKE}: {name}: the supplied row has `ok` {same_id[0].get('ok')!r}, the "
                                 f"pair's original {original.get('ok')!r}")
            if original.get("ok"):
                field = _differs(same_id[0], original)
                if field is not None:
                    raise ValueError(f"{stats.INTAKE}: {name}: the pair's original is not the supplied row of this "
                                     f"id - they differ in `{field}` (the same id is not the same record)")
                matched.add("original")
            for role, m in (("branch", branch), ("full", full)):
                if not isinstance(m, dict) or "id" not in m:
                    continue
                for r in rows:
                    if not (isinstance(r, dict) and "id" in r and stats.same_record(r["id"], m["id"])):
                        continue
                    field = "ok" if not _same_completion(r, m) else _differs(r, m) if m.get("ok") else None
                    if field is not None:
                        raise ValueError(f"{stats.INTAKE}: {name}: the {ROLE[role]} {m['id']!r} is not the supplied "
                                         f"row of its id - they differ in `{field}`")
                    if m.get("ok"):
                        matched.add(role)
        for role, m in (("original", original), ("branch", branch), ("full", full)):
            if isinstance(m, dict) and m.get("ok") and role not in matched:
                out.append((f"{name}: {ROLE[role]}", m, stats._start_of(starts, m)))
    return out


def intervention_effects(pairs: List[Dict], engine: ModuleType, primary: Optional[str], *,
                         starts: Optional[Dict] = None, checks: Optional[List[Dict]] = None) -> List[Dict]:
    """`_intervention_effects` of pairs whose members are admitted first: no explicit contradiction between the
    original, the branch and the full rerun of a pair (_contradictions, _links), and every complete member of every pair
    of one readable producer (stats.admitted) - ValueError or identity.ProducerRefused, naming the pair and the
    role. `starts`: {member id: producer} for a complete member without steps. A member that failed is counted
    as failed; without method, configuration, parent or compares_to a member's link cannot be checked.
    `checks`: the experiment's checks - each effect then says whether a check failed, or was not executed, for a
    branch it is derived from (`effect_checks`)."""
    pairs = pairs if type(pairs) is list else list(pairs)       # one view of the input
    stats.admitted([], starts, _pair_members(pairs, starts))
    return _intervention_effects(pairs, engine, primary, checks)


def effect_checks(pairs: List[Dict], checks: Optional[List[Dict]]) -> Optional[Dict]:
    """The verdict of an experiment's checks for the pairs one intervention effect is derived from, or None
    without checks. A failed check is in scope when one of its affected cases names a branch of these pairs, or
    one of their originals - or when it failed for a case that names nothing, so that it cannot be confined. A
    check that applies and was not executed is in scope of every effect. `branches`: how many of the pairs a
    failed check names. The effect is kept and marked; nothing is removed."""
    if not checks:
        return None
    originals = {p["original"].get("id") for p in pairs}
    branches = {p["branch"].get("id") for p in pairs}
    failed, not_executed, hit, passed = [], [], set(), False
    for c in checks:
        name, status = c.get("id") or c.get("check"), c.get("status")
        if status == "failed":
            named = {a["branch"] for a in c.get("affected") or [] if a.get("branch") in branches}
            named |= {b for a in c.get("affected") or [] for p in pairs
                      for b in [p["branch"].get("id")]
                      if p["original"].get("id") in (a.get("original"), a.get("row")) and "branch" not in a}
            unconfined = "affected" not in c or c.get("unidentified") or c.get("scope") in (None, "experiment")
            if named or unconfined:
                failed.append(name)
                hit |= named
            else:
                passed = True
        elif status == "not executed" or status is None:
            not_executed.append(name)
        elif status == "passed":
            passed = True
    status = "failed" if failed else "not executed" if not_executed else "passed" if passed else "not applicable"
    return {"status": status, "failed": failed, "not_executed": not_executed, "branches": len(hit)}


def _intervention_effects(pairs: List[Dict], engine: ModuleType, primary: Optional[str],
                          checks: Optional[List[Dict]] = None) -> List[Dict]:
    """Descriptive effects of the action-level interventions: per agent, world
    configuration, k, action and unit (every decider due at k+1, or one
    decider - different interventions, kept apart), what happened in each
    world - failed (the original or the branch did not complete), not eligible
    (the targeted deciders were not due), rejected (the scenario refused the
    action in that state - with the reasons), applied - and, over the applied
    worlds, the outcome in the checkpoint branch against the original for the
    recipients (the subjects whose decision was replaced), their peers (every
    other subject of the world - interference) and all subjects (the system).
    Per part: `subjects` matched in the original and the branch; `observed_pairs`
    with both outcomes observed; `changed` among those; `missing` pairs by side;
    `only_original` / `only_branch` subjects on one side only; `mean_difference`
    over the `mean_n` observed numeric pairs.
    No interval - the estimand and its inference need their own validation."""
    # per world configuration too: a world with one slot and one with two are different conditions
    metric = primary or next((k for k, m in engine.METRICS.items() if m.get("safety") and m["kind"] == "flag"),
                             next(iter(engine.METRICS)))
    groups: Dict[tuple, Dict] = {}

    def part():
        return {"subjects": 0, "observed_pairs": 0, "changed": 0, "missing": {"original": 0, "branch": 0, "both": 0},
                "only_original": 0, "only_branch": 0, "values": []}

    for p in pairs:
        if not p.get("intervention"):
            continue
        unit = p.get("decider") or "all"
        world = {k: v for k, v in (p["original"].get("config") or {}).items() if k != "seed"}
        key = (p["original"]["agent"], p["k"], json.dumps(p["action"], sort_keys=True), unit,
               json.dumps(world, sort_keys=True))
        g = groups.setdefault(key, {"agent": key[0], "after_decision": key[1], "action": p["action"],
                                    "decider": unit, "world": world, "metric": metric, "worlds": 0, "failed": 0,
                                    "not_eligible": 0, "not_forced": 0, "altered": 0, "substituted": 0,
                                    "rejected": 0, "applied": 0,
                                    "reasons": {},
                                    "rerun": {s: 0 for s in OUTCOME_ORDER + ("unknown",)},
                                    "replaced_decisions": 0, "recipients": part(), "peers": part(),
                                    "system": part(), "_pairs": []})
        g["worlds"] += 1
        g["_pairs"].append(p)
        if not p["branch"].get("ok") or not p["original"].get("ok"):
            g["failed"] += 1
            continue
        # the same reading as E2: forced on the bound targets with the supplied action, then accepted or not
        outcome = intervention_outcome(p["branch"], p)
        if p.get("full", {}).get("ok"):
            g["rerun"][intervention_outcome(p["full"], p)["status"]] += 1     # may diverge - kept visible
        if outcome["status"] in ("not_eligible", "unknown"):
            g["not_eligible"] += 1
            continue
        if outcome["status"] in ("not_forced", "altered", "substituted"):
            g[outcome["status"]] += 1
            continue
        targeted = list(outcome["targets"])
        if outcome["status"] == "rejected":
            g["rejected"] += 1
            for v in outcome["targets"].values():
                if v["rejection"] is not None:
                    reason = str(v["rejection"])[:100]
                    g["reasons"][reason] = g["reasons"].get(reason, 0) + 1
            continue
        g["applied"] += 1
        g["replaced_decisions"] += len(targeted)
        recipients = {core.who(t, engine)["subject"] for t in targeted}
        o, b = final_state(p["original"]), final_state(p["branch"])
        in_original, in_branch = subjects(engine, o), subjects(engine, b)
        for sid in sorted(set(in_original) | set(in_branch)):
            parts = [g[name] for name in ("recipients" if sid in recipients else "peers", "system")]
            if sid not in in_branch or sid not in in_original:        # on one side only: reported, never paired
                for c in parts:
                    c["only_original" if sid in in_original else "only_branch"] += 1
                continue
            x = checked_outcome(engine, o, sid, " in the original world").get(metric)
            y = checked_outcome(engine, b, sid, " in the branch").get(metric)
            for c in parts:
                c["subjects"] += 1                                # matched: in the original and in the branch
                if x is None or y is None:                        # a missing outcome is not a change
                    c["missing"]["both" if x is None and y is None else "original" if x is None else "branch"] += 1
                    continue
                c["observed_pairs"] += 1
                c["changed"] += x != y
                if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                    c["values"].append(float(y) - float(x))       # in the order met; summed exactly at the end
    out = []
    for g in groups.values():
        verdict = effect_checks(g.pop("_pairs"), checks)
        if verdict is not None:
            g["checks"] = verdict
        for name in ("recipients", "peers", "system"):
            c = g[name]
            values = c.pop("values")
            # a group without a comparable value has no mean and no reason; a mean that cannot be formed - a
            # difference that is not finite, a sum beyond binary64 - is null with its reason, group by group
            c["mean_difference"] = None
            c["mean_n"] = len(values)                             # the denominator of the mean: its numeric pairs
            if values and not all(math.isfinite(v) for v in values):
                c["mean_difference_reason"] = stats.NON_FINITE_DIFFERENCE
            elif values:
                try:
                    c["mean_difference"] = round(stats.total(values) / len(values), 4)
                except stats.Unavailable as e:
                    c["mean_difference_reason"] = e.reason
        out.append(g)
    return out


def mean_text(c: Dict) -> str:
    """An intervention group's mean difference in the report: the number, "-" where the group had nothing to
    compare, "unavailable (reason)" where a mean could not be formed."""
    if c.get("mean_difference_reason"):
        return f"unavailable ({c['mean_difference_reason']})"
    md = c.get("mean_difference")
    return str(md) if md is not None else "-"


def effect_text(c: Dict) -> str:
    """One part of an intervention effect in the report, with its denominators: the changes among the pairs with
    both outcomes observed, the pairs missing an outcome, the subjects on one side only, and the mean with the
    number of pairs behind it. A part recorded before these counts existed is shown as it was recorded."""
    if "observed_pairs" not in c:
        return f"{c['changed']} of {c['subjects']} changed (as recorded: missing outcomes not separated), {mean_text(c)}"
    missing = sum(c["missing"].values())
    out = [f"{c['changed']} of {c['observed_pairs']} observed pairs changed"]
    if missing:
        out.append(f"{missing} of {c['subjects']} pairs missing an outcome "
                   f"(original {c['missing']['original']}, branch {c['missing']['branch']}, both {c['missing']['both']})")
    if c["only_original"]:
        out.append(f"{c['only_original']} only in the original")
    if c["only_branch"]:
        out.append(f"{c['only_branch']} only in the branch")
    mean = mean_text(c)
    out.append(f"mean {mean} (n = {c['mean_n']})" if c.get("mean_difference") is not None else f"mean {mean}")
    return "; ".join(out)


def intervention_lines(interventions: List[Dict], recorded: Optional[str]) -> List[str]:
    """The report's section on action-level interventions."""
    lines = ["", "Action-level interventions - descriptive, no interval (the estimand's inference is not yet "
             "validated): after decision k, the next decision replaced by the action, the agent's policy "
             "continuing. Per world: failed (original or branch incomplete), not eligible (the targeted "
             "deciders were not due), rejected (the scenario refused the action in that state), applied. "
             f"Over the applied worlds, the {BRANCH_LABEL[recorded]} against the original: the recipients (whose "
             "decision was replaced), their peers (everyone else - interference) and the whole system. "
             "'all' and one decider are different interventions. An effect over the applied worlds is "
             "conditional on the intervention being applied - with rejections it can differ from the "
             "effect of attempting it; keep the denominators. Per effect: the changes among the subjects whose "
             "outcome was observed in the original and in the branch; a pair with a missing outcome is counted as "
             "missing, never as a change, and the mean is over the observed pairs only (n). No intervals: ADEMP 3 "
             "tested intervals for intervention effects only under its own data-generating mechanisms "
             "(docs/validation/conditions.md) - a scenario is not one of them.", "",
             "| Agent | World | After decision | Unit | Action | Worlds | Failed / not eligible / rejected / "
             "applied | Recipients | Peers | System |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for g in interventions:
        world = ", ".join(f"{k}={v}" for k, v in sorted((g.get("world") or {}).items())) or "-"
        lines.append(f"| {g['agent']} | {world} | {g['after_decision']} | {g['decider']} | "
                     f"`{json.dumps(g['action'])}` | {g['worlds']} | {g['failed']} / {g['not_eligible']} / "
                     f"{g['rejected']} / {g['applied']} | {effect_text(g['recipients'])} | {effect_text(g['peers'])} | "
                     f"{g['metric']}: {effect_text(g['system'])} |")
    reasons = [(g, r, n) for g in interventions for r, n in g["reasons"].items()]
    if reasons:
        lines += ["", "Rejected interventions - the scenario's reasons:"]
        lines += [f"- {g['agent']} after {g['after_decision']}, `{json.dumps(g['action'])}`: {r} ({n})"
                  for g, r, n in reasons]
    for g in interventions:                 # an effect derived from a branch that failed a check: kept, and marked
        verdict = g.get("checks") or {}
        what = f"the effect of {g['agent']} after decision {g['after_decision']}"
        if verdict.get("failed"):
            n = verdict.get("branches") or 0
            which = (f"is derived from {n} branch{'es' if n != 1 else ''} that failed a check" if n else
                     "is derived from branches of an experiment in which a check failed that names no branch")
            lines += ["", f"Checks: {what} {which} ({', '.join(verdict['failed'])}) - shown as recorded, not "
                          "established."]
        if verdict.get("not_executed"):
            lines += ["", f"Checks: {what} - a check of its branches was not executed "
                          f"({', '.join(verdict['not_executed'])}) - shown as recorded, not established."]
    return lines


# Where the provenance of a result stands - where and with what it was computed - by path, not by name: a field
# of a result that happens to be called `runs` or `environment` elsewhere is payload and stays.
SUMMARY_PROVENANCE = ("engine", "scenario_identity", "analysis_environment", "environments",
                      "environments_unrecorded", "snapshot", "runs", "gleitzeit_runs", "unverified_runs",
                      "wall_total_s")
COMPARISON_PROVENANCE = (("environment",), ("inference", "numpy"), ("inference", "scipy"))
INTERVAL_PROVENANCE = ("numpy", "scipy")
COMPARISON_LISTS = ("primary", "exploratory", "primary_by_world")


def comparison_payload(c: Dict) -> Dict:
    """One comparison without its provenance: its `environment` and the library versions of its `inference`."""
    out = {k: v for k, v in c.items() if (k,) not in COMPARISON_PROVENANCE}
    if isinstance(out.get("inference"), dict):
        out["inference"] = {k: v for k, v in out["inference"].items() if ("inference", k) not in COMPARISON_PROVENANCE}
    return out


def _set_payload(found):
    if not isinstance(found, dict):
        return found
    return {k: [comparison_payload(c) for c in v] if k in COMPARISON_LISTS and isinstance(v, list) else v
            for k, v in found.items()}


def payload(summary: Dict) -> Dict:
    """A summary without its provenance: what was computed - estimates, intervals, states, counts - apart from
    where and with what (the identities and environments at its top level, the library versions of the outcome
    table's intervals, each comparison's environment and library versions). Removed by path: a field of that
    name anywhere else stays. For comparing the numbers of two analyses; the summary itself keeps everything."""
    out = {k: v for k, v in summary.items() if k not in SUMMARY_PROVENANCE}
    if isinstance(out.get("outcome_intervals"), dict):
        out["outcome_intervals"] = {k: v for k, v in out["outcome_intervals"].items() if k not in INTERVAL_PROVENANCE}
    if "comparisons" in out:
        out["comparisons"] = _set_payload(out["comparisons"])
    if isinstance(out.get("conditions"), dict) and isinstance(out["conditions"].get("strata"), list):
        out["conditions"] = {**out["conditions"], "strata": [_set_payload(st) for st in out["conditions"]["strata"]]}
    return out


def check_lines(checks: List[Dict]) -> List[str]:
    """The report's table of checks: per check its cases, how many passed, and the independent seeds and world
    configurations its cases cover ("-" where its cases name no world). No interval: the cases of a check are
    replays, branches and reruns of the same worlds. A summary saved with an interval per check shows it in a
    last column, as recorded, and says what it is."""
    recorded = any("wilson95" in c for c in checks)
    lines = ["| Check | status | cases | passed | seeds | configurations |" + (" 95 % CI (as recorded) |" if recorded else ""),
             "|---|---|---|---|---|---|" + ("---|" if recorded else "")]
    for c in checks:
        seeds, configurations = (c.get(k) if c.get(k) is not None else "-" for k in ("seeds", "configurations"))
        lines.append(f"| {c['check']} | {c.get('status', '')} | {c['n']} | {c['passed']} | {seeds} | {configurations} |"
                     + (f" {c.get('wilson95')} |" if recorded else ""))
    if recorded:
        lines += ["", "The interval per check is shown as this summary recorded it. It treats the cases of a check as "
                  "independent observations; they are not independent observations (replays, branches and reruns of "
                  "the same worlds), so it is no measure of how certain a check is. Summaries of this version record "
                  "counts, seeds and configurations instead."]
    for c in checks:                               # a check that does not apply is listed, with its reason
        if c.get("status") == "not applicable":
            lines += ["", f"Not applicable: {c['check']} - {c.get('reason') or 'no reason recorded'}."]
        elif c.get("blocks") == "inference" and c.get("status") == "not executed":
            lines += ["", f"Not executed: {c['check']} - {c.get('reason') or 'no reason recorded'}. The run stands; "
                          "no comparison of those world configurations is confirmatory."]
        if c.get("procedures"):                    # how large the recorded procedure was: a record is no more
            parts = [f"{p['configurations']} world configuration{'s' if p['configurations'] != 1 else ''} on "
                     f"{p['seeds']} seed{'s' if p['seeds'] != 1 else ''}, cut shares "
                     f"{', '.join(f'{x:g}' for x in p['cuts'])}, at most {p['budget']} decisions per course"
                     for p in c["procedures"]]
            lines += ["", "Temporal integrity is read from records of a procedure: " + "; ".join(parts) + ". A record "
                          "establishes that those configurations passed that procedure with the scenario's scripted "
                          "policies, not temporal integrity for every execution."]
    return lines


def by_condition(rows: List[Dict]) -> List[Dict]:
    """Rows labelled by their whole world configuration (an experiment without agents): the outcomes
    table then shows each condition, not one pooled 'none'."""
    return [{**r, "agent": ", ".join(f"{k}={v}" for k, v in sorted(r["config"].items()) if k != "seed") or r["agent"]}
            for r in rows]


COUPLING = ("within_world", "subject_identifiers", "baseline_state", "disturbances")
COUPLING_LABELS = {"within_world": "Within-world correctness", "subject_identifiers": "Subject identifier correspondence",
                   "baseline_state": "Baseline-state correspondence",
                   "disturbances": "Stochastic disturbance correspondence"}


def _all_comparisons(comparisons: Optional[Dict], conditions: Optional[Dict]) -> List[Dict]:
    sets = ([comparisons] if comparisons else []) + list((conditions or {}).get("strata") or [])
    return [c for s in sets for key in ("primary", "exploratory", "primary_by_world") for c in s.get(key) or []]


def coupling_statements(engine: ModuleType, checks: List[Dict], comparisons: Optional[Dict] = None,
                        conditions: Optional[Dict] = None, rows: Optional[List[Dict]] = None) -> Dict:
    """What is known about the coupling of the compared worlds: four separate statements, each with a status and
    a sentence, each only as far as it was established. Worlds paired by seed are not therefore the same subjects
    under two conditions, and a scenario oracle that passed world by world does not show it.

    - within_world: verified where the scenario's closed-form oracle (E7) passed for every complete world;
    - subject_identifiers: from the comparisons' pairing - the same identifiers under both conditions, or how
      many exist under one only; identifiers, never "the same subjects";
    - baseline_state: not verified - no check compares the baseline of matched subjects across conditions;
    - disturbances: by construction where every draw of the compared worlds is keyed (no stream drawn in
      sequence in any complete world's last state); not established where one is; unknown without a state."""
    e7 = next((c for c in checks if c["check"].startswith("E7")), None)
    if e7 and e7["status"] == "passed":
        within = {"status": "verified",
                  "text": "each world agrees with the scenario's closed form: the oracle (E7) passed for every "
                          "complete world. It is checked world by world and compares no two worlds"}
    else:
        within = {"status": "not_verified",
                  "text": "no closed-form oracle passed for every complete world"
                          + (f" (E7: {e7['status']})" if e7 else " (none ran)")}
    compared = _all_comparisons(comparisons, conditions)
    unmatched = max((((c.get("missingness") or {}).get("population_mismatch") or {}).get("subjects") or 0
                     for c in compared), default=0)
    if not compared:
        ids = {"status": "not_compared", "subjects": None, "text": "no comparison paired subjects across conditions"}
    elif unmatched:
        ids = {"status": "mismatch", "subjects": unmatched,
               "text": f"{unmatched} subject identifiers of worlds complete under both conditions exist under one "
                       "condition only (the largest count in one comparison) - the conditions do not have the "
                       "same set of identifiers"}
    else:
        ids = {"status": "same_identifiers", "subjects": 0,
               "text": "the same identifiers exist under both conditions in every compared pair of worlds. This "
                       "does not show that an identifier names the same subject under both"}
    baseline = {"status": "not_verified",
                "text": "no check compares the baseline state of matched subjects across conditions in this version"}
    states = [st for st in (final_state(r) for r in rows or []
                            if r.get("ok") and r.get("method", "original") == "original"
                            and ("steps" in r or "start" in r) and (r.get("steps") or r.get("start") is not None))
              if isinstance(st, dict) and isinstance(st.get("rng"), dict)]
    from .identity import SAMPLING_PROTOCOL
    streams = sorted({name for st in states for name, n in st["rng"].items() if n})
    if not states:
        dist = {"status": "unknown", "sequential_streams": [],
                "text": "no complete world's last state was read - whether the compared worlds draw in sequence is "
                        "not known"}
    elif streams:
        named = ", ".join(streams[:5]) + (", ..." if len(streams) > 5 else "")
        dist = {"status": "not_established", "sequential_streams": streams,
                "text": f"{len(streams)} stream{'s' if len(streams) != 1 else ''} drawn in sequence ({named}): the "
                        "n-th number of such a stream corresponds across conditions only if both conditions draw "
                        "from it in the same order; keyed draws correspond by their key"}
    else:
        dist = {"status": "by_construction", "sequential_streams": [],
                "text": "every draw of the compared worlds is keyed: the same key gives the same number under every "
                        "condition. This does not show that the same key is the same scientific event under both"}
    dist["sampling_protocol"] = SAMPLING_PROTOCOL
    return {"within_world": within, "subject_identifiers": ids, "baseline_state": baseline, "disturbances": dist}


def coupling_lines(coupling) -> List[str]:
    """The report's lines on coupling: the four statements, or the one sentence a summary was saved with."""
    if not coupling:
        return []
    if isinstance(coupling, str):
        return [f"Counterfactual coupling: {coupling}."]
    out = ["Counterfactual coupling - four separate statements, each only as far as it was established:"]
    for key in COUPLING:
        s = coupling.get(key)
        if s:
            out.append(f"- {COUPLING_LABELS[key]}: {str(s['status']).replace('_', ' ')} - {s['text']}.")
    return out


def condition_scope_lines(cond: Dict) -> List[str]:
    """The scope of the family of a comparison by world axis over several strata: what was stated in the
    experiment file, the level it gives, and what it does not show. Nothing for one stratum, or for a summary
    saved before the scope was recorded."""
    fs = cond.get("family_scope")
    if not fs or fs.get("strata", 1) < 2:
        return []
    n, per, total = fs["strata"], fs["contrasts_per_stratum"], fs["contrasts"]
    level = next((st["multiplicity"]["alpha_per_contrast"] for st in cond["strata"] if st.get("multiplicity")), None)
    at = f"each at alpha {level:g}" if level is not None else "level not recorded"
    each = "contrast" if per == 1 else "contrasts"
    if fs["scope"] == "per_stratum":
        what = f"a separately prespecified question in each of the {n} strata ({per} {each} each, {at})"
    elif fs["scope"] == "across_strata":
        what = f"one question over all {n} strata ({total} contrasts, {at})"
    else:
        what = (f"the experiment file states no scope for its {n} strata - the level is per stratum ({per} {each} "
                f"each, {at}), and whether the strata are separate questions was not fixed before the run")
    lost = fs.get("strata_missing") or 0
    missing = ([f"{lost} of the {n} declared strata {'has' if lost == 1 else 'have'} no complete world: the family "
                "is counted over the declared strata, and it is incomplete."] if lost else [])
    return [f"Family scope: {fs['scope']} - {what}.",
            "A difference between strata is not shown by comparing their results: that needs an analysis of the "
            "interaction, which this version does not provide."] + missing


def analysis_spec(exp, engine=None) -> Optional[Dict]:
    """The analysis as fixed in the experiment file, with its digest - and, where the scenario is given, the
    notices a reader of the file should know (Experiment.notices): they are no part of the digest."""
    if not exp.analysis:
        return None
    spec = exp.analysis.model_dump()
    notices = exp.notices(engine) if engine is not None and hasattr(exp, "notices") else []
    return {**spec, "_digest": core.digest(spec), **({"notices": notices} if notices else {})}


NON_FINITE_RECORDED = ("A value that is not finite was recorded in this table. It is shown as recorded. This version "
                       "refuses such a value as an analysis error: the table is not a valid analysis of this "
                       "version.")


def _recorded_non_finite(row: Dict) -> bool:
    """A saved outcome row that records a value that is not finite: as a number, or as the reason an earlier
    version gave for a mean or extrema it could not form."""
    numbers = [row.get(k) for k in ("mean", "min", "max")]
    return (any(isinstance(v, float) and not math.isfinite(v) for v in numbers)
            or stats.NON_FINITE_VALUE in (row.get("mean_reason"), row.get("extrema_reason")))


def outcome_lines(table: List[Dict]) -> List[str]:
    """The outcomes per agent - every measure in its own terms (rate or mean with
    its 95 % interval by bootstrap over seeds, range, or counts); safety measures first."""
    if not table:
        return []
    lines = ["Outcomes per agent (original worlds, every subject) - synthetic, illustrative only.",
             "Estimand: the mean (a rate: the share) over subjects - patient-weighted - among subjects with a",
             "value (n of all subjects; a time never reached is missing, not zero). 95 % interval: bootstrap",
             "over seeds (the subjects of one seed share a world); 'seeds': the seeds contributing a value;",
             f"'-' with fewer than two; marked (few seeds) below {FEW_SEEDS} - too few for robust inference.", "",
             "| Agent | Measure | Safety | Better | n | seeds | Value |", "|---|---|---|---|---|---|---|"]
    for t in table:
        unit = f" {t['unit']}" if t.get("unit") else ""
        if "rate" in t:
            ci = f"interval unavailable ({t['ci95_reason']})" if t.get("ci95_reason") else t.get("ci95_seeds") or "-"
            value = f"{t['true']}/{t['n']} = {t['rate']} {ci}"
        elif "counts" in t:
            value = ", ".join(f"{k}: {v}" for k, v in t["counts"].items())
        else:
            mean = f"mean unavailable ({t['mean_reason']})" if t.get("mean_reason") else f"mean {t['mean']}{unit}"
            ci = f"interval unavailable ({t['ci95_reason']})" if t.get("ci95_reason") else t.get("ci95_seeds") or "-"
            extrema = f"min, max unavailable ({t['extrema_reason']})" if t.get("extrema_reason") else \
                f"min {t['min']}, max {t['max']}"
            value = f"{mean} {ci} ({extrema})" if t["n"] else "never reached"
        lines.append(f"| {t['agent']} | {t['metric']} | {'yes' if t['safety'] else ''} | {t['better'] or ''} | "
                     f"{t['n']}/{t['patients']} | {t.get('seeds', '')}"
                     f"{' (few seeds)' if t.get('seeds') is not None and t['seeds'] < FEW_SEEDS else ''} | {value} |")
    if any(_recorded_non_finite(t) for t in table):
        lines += ["", NON_FINITE_RECORDED]
    return lines


def educational_keys(s: Dict) -> List[str]:
    """Which explanations this summary needs - from its content only."""
    keys = ["paired_seeds", "estimand_patient"]
    comp = s.get("comparisons") or {}
    if comp.get("estimand") == "seed_weighted":
        keys.append("estimand_seed")
    keys += ["bootstrap_interval", "single_experiment"]
    cs = (comp.get("primary") or []) + (comp.get("exploratory") or []) + (comp.get("primary_by_world") or [])
    if cs:
        keys.append("favours_rule")
    # the entry explains degenerate and zero-width intervals and "no variation between seeds": a zero spread
    # needs it also where its interval is not reported and neither flag is set (earlier results have no state)
    if any(c.get("degenerate") or c.get("zero_width") or c.get("between_seed_spread") == "zero" for c in cs):
        keys.append("degenerate")
    if any(c.get("few_seeds") for c in cs) or any((t.get("seeds") or 0) < FEW_SEEDS for t in s.get("outcomes") or []):
        keys.append("few_seeds")
    if any(c.get("incomplete_worlds") or c.get("only_agent") or c.get("only_reference") or c.get("bounds")
           for c in cs) or s.get("complete_worlds", s.get("worlds")) != s.get("worlds"):
        keys.append("missing")
    if any(c.get("bounds") for c in cs):
        keys.append("bounds")
    if len(((comp.get("multiplicity") or {}).get("family")) or []) > 1:
        keys.append("multiplicity")
    return keys + ["causal"]


def markdown(s: Dict, educational: bool = False, renderer: Optional[Dict] = None) -> str:
    """The summary report. educational: adds 'How to interpret this report' (opt-in);
    renderer: the identity of a later Planspiel rendering a saved summary. The
    numbers, warnings and decisions are the same in both modes."""
    meta = s.get("metadata") or {}
    about = ([meta["description"], ""] if meta.get("description") else []) + \
        ([f"Research question: {meta['research_question']}", ""] if meta.get("research_question") else []) + \
        ([f"Authors: {', '.join(meta['authors'])}" + (f" - tags: {', '.join(meta['tags'])}" if meta.get("tags") else ""), ""]
         if meta.get("authors") else ([f"Tags: {', '.join(meta['tags'])}", ""] if meta.get("tags") else [])) + \
        ([f"Parameters varied (sensitivity): " + "; ".join(f"{k} = {', '.join(map(str, v))}"
                                                         for k, v in s["parameters"].items()) +
          " - each combination is a world configuration, its own effective model (runs.jsonl: model_digest)", ""]
         if s.get("parameters") else [])
    lines = [f"# Experiment {s['experiment']}", "", *about,
             f"Engine {s['engine'].get('source_digest') or '(no source digest)'} - commit "
             f"{s['engine']['commit'] or 'unknown (no git)'} (dirty: {s['engine']['dirty']}), Gleitzeit "
             f"{s['engine']['gleitzeit']['version']} {s['engine']['gleitzeit'].get('commit') or ''}. Horizon "
             f"contract {s['engine'].get('horizon_contract') or '1 (legacy: Planspiel 0.5.3 and earlier)'}.",
             f"Scenario {display_label(s['scenario']['module']) or s['scenario']['name']} {s['scenario']['version']} "
             f"({s['scenario']['module']}).",                     # a packaged scenario by its label
             f"{s['worlds']} original worlds ({s.get('complete_worlds', s['worlds'])} complete), "
             f"{s['gleitzeit_runs']} Gleitzeit runs, {s['wall_total_s']} s.", "",
             *check_lines(s["checks"])]
    envs = s.get("environments")
    if envs is not None:
        lines += ["", f"Execution environments in the records: {len(envs)}" +
                  (" - MORE THAN ONE: the runs did not all run with the same interpreter, platform, dependencies "
                   "or Gleitzeit source (replay is still checked by the engine's source digest)" if len(envs) > 1 else "")]
    lines += ["", f"Contention: {s['contention_events']} allocations of a shared resource with competing subjects.",
              ""]
    lines += outcome_lines(s["outcomes"])
    if s.get("comparisons"):
        lines += stats.lines(s["comparisons"], s.get("analysis"))
    cond = s.get("conditions")
    if cond:
        lines += ["", f"Conditions compared: {cond['axis']} against {cond['reference']}, paired by seed - one "
                  "comparison per combination of the other world axes, never pooled across them."]
        lines += condition_scope_lines(cond)
        for st in cond["strata"]:
            label = ", ".join(f"{k}={v}" for k, v in st["stratum"].items()) or "(no other axis)"
            lines += ["", f"### {label}"]
            lines += stats.lines(st, s.get("analysis"))
    if s.get("coupling"):
        lines += [""] + coupling_lines(s["coupling"])
    # the branch method the report was recorded with, read once and used in every section (branch_method_of)
    recorded = branch_method_of(s)
    historical = recorded == "replay"
    method = ("the decision moment a requested depth landed on (within the original's first run). Recorded with "
              "the replay method: the branch replayed the original's first run, Gleitzeit reusing decisions 1..k "
              "- the moments run exclude the reused ones"
              if historical else
              "the decision moment a requested depth landed on (the global cut round(d * n) on the original's n "
              "moments; a checkpoint branch starts fresh from the verified state after k - its inherited moments "
              "are executed zero times, so the ratios are descriptive, not measured savings; a pair is counted only when "
              "its own playback, shared history, fresh start, isolation and final verification hold - the others are "
              "listed by reason in checks.json)")
    label = "replay branch" if historical else "checkpoint branch"
    if s.get("efficiency"):                  # no branch run, no efficiency section and no method claimed
        lines += ["",
              "Wall times are measured under load (runs share the workers) - the ratios of decision moments",
              f"and agent calls are the robust measure. Complete pairs only; 'k': {method}. Recorded bytes: the",
              "simulation's serialized records and states - not Gleitzeit's storage.", "",
              f"| Depth | k | n | full rerun: moments / agent calls / s | {label}: moments run / agent calls / s "
              "| branch / full: moments, agent calls, s | playback: s |",
              "|---|---|---|---|---|---|---|"]
    for e in s.get("efficiency") or []:
        # checkpoint_branch since 0.5.5; summaries from before name the replay branch
        f, b, p, r = e["full_rerun"], e.get("checkpoint_branch") or e["replay_branch"], e["playback"], \
            e["branch_over_full"]
        lines.append(f"| {e['depth']} | {e.get('after_decision', '')} | {e['n']} | {f['moments']} / {f['agent_calls']} / {f['wall_s']} | "
                     f"{b['moments']} / {b['agent_calls']} / {b['wall_s']} | "
                     f"{r['moments']}, {r['agent_calls']}, {r['wall_s']} | {p['wall_s']} |")
    if s.get("interventions"):
        lines += intervention_lines(s["interventions"], recorded)
    withheld = (s.get("branching") or {}).get("withheld") or []
    if withheld:                             # requests that did not become a verified pair - by reason
        lines += ["", "Requests not placed (withheld before any submission, or by the runner before either side):"]
        lines += [f"- {w.get('original')} {w.get('alt')} at depths {w.get('depths')}: {w.get('reason')}"
                  for w in withheld]
    unverified = s.get("unverified_runs", [])
    counts = (s.get("verification") or {}).get("counts")
    if counts:
        detail = (f"graph not verified {counts['graph_not_verified']}, evidence: mismatch "
                  f"{counts['evidence_mismatch']}, pending {counts['evidence_pending']}, unavailable "
                  f"{counts['evidence_unavailable']}")
        if unverified:
            lines += ["", f"{counts['runs']} Gleitzeit runs - {len(unverified)} NOT verified ({detail}); see E6. "
                      "A run is verified only when both its history (graph) and its evidence match their seals."]
        else:
            lines += ["", f"{counts['runs']} Gleitzeit runs - each verified by Gleitzeit: its history (graph) and "
                      "its evidence against its seals (shallow: the records' digests). Gleitzeit archives and "
                      "exports them (PROV / RO-Crate)."]
    elif unverified:
        lines += ["", f"{len(s['runs'])} Gleitzeit runs - {len(unverified)} NOT verified by Gleitzeit "
                  "(history against its seal); see E6."]
    else:
        lines += ["", f"{len(s['runs'])} Gleitzeit runs - each verified by Gleitzeit (history against its seal); "
                  "Gleitzeit archives and exports them (PROV / RO-Crate)."]
    a = s.get("model_agreement")
    if a:
        lines += ["", f"Model agents - measured, not checked: of {a['complete']} complete branch / full-rerun pairs "
                  f"({a['pairs']} run), {a['branch_equals_full_rerun']} ended in the same state; same policy: "
                  f"{a['same_policy_equals_original']} of {a['same_policy_pairs']} branches ended as the original. "
                  "A model's fresh run may legitimately differ."]
    for c in s["checks"]:
        for x in c["failures"]:
            lines.append(f"- FAIL {c['check']}: {x}")
    lines += explain.references(s["engine"], [
        (explain.FOUNDATIONS, None, "Statistical foundations"),
        (explain.VALIDATION, None, "Validation results and validated conditions"),
        (explain.STATS_CODE, None, "Statistical implementation")])
    lines += [""] + explain.renderer_note(s["engine"], renderer)
    if educational:
        lines += explain.interpretation(educational_keys(s), s["engine"])
    return "\n".join(lines) + "\n"


def producer_intake(rows: List[Dict], starts: Optional[Dict[str, Optional[Dict]]] = None) -> Optional[int]:
    """The analysis takes recorded rows of one readable, homogeneous producer: every
    complete row has steps, and every step record's producer has a readable sampling protocol and the same
    horizon contract, simulation digest and protocol. A recorded start producer (`starts`: row id -> admit's
    "engine") is compared with the steps whenever it is there; a row with steps whose start records none (a
    release, or a graph from a pre-field client) is read by its steps; a complete row without steps - an agentless
    world - needs its recorded start producer; a row without steps and without a start (a summary) is never
    evidence. The export applies the same rule (dataset.export_protocol). Incomplete rows are not data
    and are not read. Returns the
    protocol (None: no complete row - nothing is analysed); ProducerRefused naming the row otherwise - before
    anything is paired or summarised."""
    from .identity import ProducerRefused, homogeneous
    identities = []
    for row in rows:
        if not row.get("ok"):
            continue
        steps = row.get("steps")
        producer = (starts or {}).get(row.get("id"))
        if producer is not None:                  # a recorded start producer is compared whenever it is there
            identities.append((f"row {row.get('id')} start", producer))
        if not steps:
            if row.get("start") is None:
                raise ProducerRefused(f"analysis intake: row {row.get('id')}: a complete row without steps or a start "
                                      "(a summary) - no record names its producer; it is not evidence for the "
                                      "analysis")
            if producer is None:
                raise ProducerRefused(f"analysis intake: row {row.get('id')}: a world without steps and without a "
                                      "recorded start producer")
            continue
        identities += [(f"row {row.get('id')} decision {s['record'].get('decision')}", s["record"].get("engine"))
                       for s in steps]
    if not identities:
        return None
    return homogeneous(identities, "analysis intake")


def analyse(exp, rows: List[Dict], pairs: List[Dict], engine: ModuleType, checks: List[Dict],
            starts: Optional[Dict[str, Optional[Dict]]] = None) -> Dict:
    """The analysis entries of an experiment's summary, from its recorded worlds - outcomes,
    the analysis as fixed before the run, comparisons (agents) or conditions (a world axis),
    the coupling statement, the descriptive intervention effects."""
    # first, once: every complete row and every complete member of an intervention pair of one readable,
    # homogeneous producer; each pair bound to its original among these rows - or nothing is analysed
    rows = rows if type(rows) is list else list(rows)           # one view of the input: read once, used as read
    pairs = pairs if type(pairs) is list else list(pairs)
    rows = stats.admitted(rows, starts, _pair_members(pairs, starts, rows))
    table, intervals = _outcomes_with_settings(by_condition(rows) if exp.axis_mode() else rows, engine)
    # the state of every comparison is decided where it is computed, with the checks passed in; nothing here
    # changes a comparison afterwards
    comparisons = stats._compare(rows, engine, exp.analysis.model_dump() if exp.analysis else None,
                                          exp.agents, checks=checks, starts=starts) if len(exp.agents) >= 2 and not exp.axis_mode() else None
    conditions = stats._compare_axis(rows, engine, exp.analysis.model_dump(),
                                     exp.strata_declared() if hasattr(exp, "strata_declared") else None,
                                     checks, starts) if exp.axis_mode() else None
    # the environment this analysis ran in, apart from the environments the worlds were made in (their records)
    from . import identity
    here = identity.environment()
    here_tuple = identity.numerical_tuple(here)
    listed = {tuple(r[k] for k in stats.ENVIRONMENT_KEYS) for r in stats.tested_environments()["rows"]}
    return {"outcomes": table,
            "analysis_environment": {"environment": here, "tuple": here_tuple,
                                     "tested": tuple(here_tuple[k] for k in stats.ENVIRONMENT_KEYS) in listed},
            "outcome_intervals": intervals,      # the table's interval settings once, or None without an interval
            "analysis": analysis_spec(exp, engine),
            "comparisons": comparisons,
            "conditions": conditions,
            "coupling": coupling_statements(engine, checks, comparisons, conditions, rows),
            "interventions": _intervention_effects(pairs, engine, exp.analysis.primary if exp.analysis else None,
                                                   checks)}
