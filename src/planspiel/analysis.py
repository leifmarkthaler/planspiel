"""The analysis of an experiment's worlds - what is computed and reported from them.

Split out of experiment.py (decision 0028) so the analysis has its own fingerprint
(identity.analysis_digest): per-agent outcomes and their intervals, the comparisons
(stats.compare / compare_axis), the descriptive intervention effects, the coupling
statement, and the report (markdown). Nothing here runs a world or changes one; the
simulation never imports this module (tests/test_identity_split.py). Moved unchanged -
methods, interfaces and result formats are the same; experiment.py re-exports every
name.
"""
import json
from types import ModuleType
from typing import Any, Dict, List, Optional

from . import core, explain, stats
from .scenarios import subjects


def final_state(row: Dict) -> Optional[Dict]:
    """A recorded world's last state (its start when it took no step)."""
    return row["steps"][-1]["state"] if row["steps"] else row["start"]


def outcomes(rows: List[Dict], engine: ModuleType) -> List[Dict]:
    """Per agent, every METRICS field over the patients of its original worlds
    (ok runs only) - safety measures first, then in METRICS order. No score
    across fields: each is reported in its own terms."""
    by_agent: Dict[str, List[Dict]] = {}
    seed_of: Dict[str, List] = {}               # per agent: the seed of each outcome (the cluster)
    for r in rows:
        if r["method"] == "original" and r["ok"]:
            final = final_state(r)
            pids = subjects(engine, final)
            by_agent.setdefault(r["agent"], []).extend(engine.outcome(final, pid) for pid in pids)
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
            if m["kind"] in ("flag", "truth") and all(isinstance(v, bool) for v in values):
                row.update(true=sum(values), rate=round(sum(values) / len(values), 4) if values else None,
                           ci95_seeds=seed_interval([(float(v), s) for v, s in got]),
                           wilson95=wilson(sum(values), len(values)))
            elif m["kind"] in ("category", "truth"):
                row.update(counts={str(v): values.count(v) for v in sorted(set(values), key=str)})
            else:
                row.update(mean=round(sum(values) / len(values), 3) if values else None,
                           ci95_seeds=seed_interval([(float(v), s) for v, s in got]),
                           min=min(values, default=None), max=max(values, default=None))
            table.append(row)
    return table


FEW_SEEDS = 10      # fewer contributing seeds: an interval is reported, marked as weak


def seed_interval(values: List, reps: int = 2000, alpha: float = 0.05) -> Optional[List[float]]:
    """(1 - alpha) interval of a patient-weighted mean (a rate: of 0/1), by the
    one cluster bootstrap (stats.cluster_bootstrap): whole seeds resampled.
    values: [(value, seed)]. None with fewer than two seeds. Rounded for the
    descriptive table."""
    by_seed: Dict[Any, List[float]] = {}
    for v, s in values:
        by_seed.setdefault(s, []).append(v)
    ci = stats.cluster_bootstrap(stats.clusters_of(by_seed), "patient_weighted", alpha, reps)
    return None if ci is None else [round(ci[0], 4), round(ci[1], 4)]


def wilson(passed: int, n: int, z: float = 1.96):
    if n == 0:
        return None
    p = passed / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]




def intervention_effects(pairs: List[Dict], engine: ModuleType, primary: Optional[str]) -> List[Dict]:
    """Descriptive effects of the action-level interventions: per agent, world
    configuration, k, action and unit (every decider due at k+1, or one
    decider - different interventions, kept apart), what happened in each
    world - failed (the original or the branch did not complete), not eligible
    (the targeted deciders were not due), rejected (the scenario refused the
    action in that state - with the reasons), applied - and, over the applied
    worlds, the outcome in the replay branch against the original for the
    recipients (the subjects whose decision was replaced), their peers (every
    other subject of the world - interference) and all subjects (the system).
    No interval - the estimand and its inference need their own validation."""
    # per world configuration too: a world with one slot and one with two are different conditions
    metric = primary or next((k for k, m in engine.METRICS.items() if m.get("safety") and m["kind"] == "flag"),
                             next(iter(engine.METRICS)))
    groups: Dict[tuple, Dict] = {}

    def part():
        return {"subjects": 0, "changed": 0, "sum": 0.0, "n": 0}

    for p in pairs:
        if not p.get("intervention"):
            continue
        unit = p.get("decider") or "all"
        world = {k: v for k, v in (p["original"].get("config") or {}).items() if k != "seed"}
        key = (p["original"]["agent"], p["k"], json.dumps(p["action"], sort_keys=True), unit,
               json.dumps(world, sort_keys=True))
        g = groups.setdefault(key, {"agent": key[0], "after_decision": key[1], "action": p["action"],
                                    "decider": unit, "world": world, "metric": metric, "worlds": 0, "failed": 0,
                                    "not_eligible": 0, "rejected": 0, "applied": 0, "reasons": {},
                                    "replaced_decisions": 0, "recipients": part(), "peers": part(),
                                    "system": part()})
        g["worlds"] += 1
        if not p["branch"].get("ok") or not p["original"].get("ok"):
            g["failed"] += 1
            continue
        record = p["branch"]["steps"][p["k"]]["record"] if len(p["branch"]["steps"]) > p["k"] else None
        decided = record["decided"] if record else []
        targeted = [p["decider"]] if p.get("decider") else list(decided)
        if not targeted or any(t not in decided for t in targeted):
            g["not_eligible"] += 1
            continue
        refused = {t: record["invalid_actions"][t] for t in targeted if t in record["invalid_actions"]}
        if refused:
            g["rejected"] += 1
            for problem in refused.values():
                reason = str(problem)[:100]
                g["reasons"][reason] = g["reasons"].get(reason, 0) + 1
            continue
        g["applied"] += 1
        g["replaced_decisions"] += len(targeted)
        recipients = {core.who(t, engine)["subject"] for t in targeted}
        o, b = final_state(p["original"]), final_state(p["branch"])
        for sid in subjects(engine, o):
            x, y = engine.outcome(o, sid).get(metric), engine.outcome(b, sid).get(metric)
            for name in ("recipients" if sid in recipients else "peers", "system"):
                c = g[name]
                c["subjects"] += 1
                c["changed"] += x != y
                if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                    c["sum"] += float(y) - float(x)
                    c["n"] += 1
    out = []
    for g in groups.values():
        for name in ("recipients", "peers", "system"):
            c = g[name]
            c["mean_difference"] = round(c.pop("sum") / c["n"], 4) if c["n"] else None
            c.pop("n")
        out.append(g)
    return out


def by_condition(rows: List[Dict]) -> List[Dict]:
    """Rows labelled by their whole world configuration (an experiment without agents): the outcomes
    table then shows each condition, not one pooled 'none'."""
    return [{**r, "agent": ", ".join(f"{k}={v}" for k, v in sorted(r["config"].items()) if k != "seed") or r["agent"]}
            for r in rows]


def coupling_statement(engine: ModuleType, checks: List[Dict]) -> str:
    """Worlds paired by seed are not therefore counterfactually coupled: established only where the
    scenario's closed-form oracle passed for every world (E7), otherwise assumed."""
    e7 = next((c for c in checks if c["check"].startswith("E7")), None)
    if e7 and e7["status"] == "passed":
        return ("established: the scenario's closed-form oracle passed for every complete world (E7) - the "
                "same seed is the same population under every condition")
    return ("assumed, not established: worlds are paired by seed; whether the same seed gives the same population "
            "and the same disturbances under every condition depends on the scenario's keyed draws (see "
            "docs/random-streams.md) - no oracle checked it here")


def analysis_spec(exp) -> Optional[Dict]:
    """The analysis as fixed in the experiment file, with its digest."""
    if not exp.analysis:
        return None
    spec = exp.analysis.model_dump()
    return {**spec, "_digest": core.digest(spec)}


def outcome_lines(table: List[Dict]) -> List[str]:
    """The outcomes per agent - every measure in its own terms (rate or mean with
    its 95 % interval by bootstrap over seeds, range, or counts); safety measures first."""
    if not table:
        return []
    lines = ["Outcomes per agent (original worlds, every patient) - synthetic, no clinical evidence.",
             "Estimand: the mean (a rate: the share) over patients - patient-weighted - among patients with a",
             "value (n of all patients; a time never reached is missing, not zero). 95 % interval: bootstrap",
             "over seeds (the patients of one seed share a world); 'seeds': the seeds contributing a value;",
             f"'-' with fewer than two; marked (few seeds) below {FEW_SEEDS} - too few for robust inference.", "",
             "| Agent | Measure | Safety | Better | n | seeds | Value |", "|---|---|---|---|---|---|---|"]
    for t in table:
        unit = f" {t['unit']}" if t.get("unit") else ""
        if "rate" in t:
            value = f"{t['true']}/{t['n']} = {t['rate']} {t.get('ci95_seeds') or '-'}"
        elif "counts" in t:
            value = ", ".join(f"{k}: {v}" for k, v in t["counts"].items())
        else:
            value = (f"mean {t['mean']}{unit} {t.get('ci95_seeds') or '-'} (min {t['min']}, max {t['max']})"
                     if t["n"]
                     else "never reached")
        lines.append(f"| {t['agent']} | {t['metric']} | {'yes' if t['safety'] else ''} | {t['better'] or ''} | "
                     f"{t['n']}/{t['patients']} | {t.get('seeds', '')}"
                     f"{' (few seeds)' if t.get('seeds') is not None and t['seeds'] < FEW_SEEDS else ''} | {value} |")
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
    if any(c.get("degenerate") or c.get("zero_width") for c in cs):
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
             f"Scenario {s['scenario']['name']} {s['scenario']['version']} ({s['scenario']['module']}).",
             f"{s['worlds']} original worlds ({s.get('complete_worlds', s['worlds'])} complete), "
             f"{s['gleitzeit_runs']} Gleitzeit runs, {s['wall_total_s']} s.", "",
             "| Check | status | n | passed | 95 % CI |", "|---|---|---|---|---|"]
    for c in s["checks"]:
        lines.append(f"| {c['check']} | {c.get('status', '')} | {c['n']} | {c['passed']} | {c['wilson95']} |")
    envs = s.get("environments")
    if envs is not None:
        lines += ["", f"Execution environments in the records: {len(envs)}" +
                  (" - MORE THAN ONE: the runs did not all run with the same interpreter, platform, dependencies "
                   "or Gleitzeit source (replay is still checked by the engine's source digest)" if len(envs) > 1 else "")]
    lines += ["", f"Contention: {s['contention_events']} allocations of a shared resource with competing patients.",
              ""]
    lines += outcome_lines(s["outcomes"])
    if s.get("comparisons"):
        lines += stats.lines(s["comparisons"], s.get("analysis"))
    cond = s.get("conditions")
    if cond:
        lines += ["", f"Conditions compared: {cond['axis']} against {cond['reference']}, paired by seed - one "
                  "comparison per combination of the other world axes, never pooled across them."]
        for st in cond["strata"]:
            label = ", ".join(f"{k}={v}" for k, v in st["stratum"].items()) or "(no other axis)"
            lines += ["", f"### {label}"]
            lines += stats.lines(st, s.get("analysis"))
    if s.get("coupling"):
        lines += ["", f"Counterfactual coupling: {s['coupling']}."]
    lines += ["",
              "Wall times are measured under load (runs share the workers) - the ratios of decision moments",
              "and agent calls are the robust measure. Complete pairs only; 'k': the decision moment a",
              "requested depth landed on (clipped to the original's first run). Recorded bytes: the",
              "simulation's serialized records and states - not Gleitzeit's storage.", "",
              "| Depth | k | n | full rerun: moments / agent calls / s | replay branch: moments run / agent calls / s "
              "| branch / full: moments, agent calls, s | playback: s |",
              "|---|---|---|---|---|---|---|"]
    for e in s["efficiency"]:
        f, b, p, r = e["full_rerun"], e["replay_branch"], e["playback"], e["branch_over_full"]
        lines.append(f"| {e['depth']} | {e.get('after_decision', '')} | {e['n']} | {f['moments']} / {f['agent_calls']} / {f['wall_s']} | "
                     f"{b['moments']} / {b['agent_calls']} / {b['wall_s']} | "
                     f"{r['moments']}, {r['agent_calls']}, {r['wall_s']} | {p['wall_s']} |")
    if s.get("interventions"):
        lines += ["", "Action-level interventions - descriptive, no interval (the estimand's inference is not yet "
                  "validated): after decision k, the next decision replaced by the action, the agent's policy "
                  "continuing. Per world: failed (original or branch incomplete), not eligible (the targeted "
                  "deciders were not due), rejected (the scenario refused the action in that state), applied. "
                  "Over the applied worlds, the replay branch against the original: the recipients (whose "
                  "decision was replaced), their peers (everyone else - interference) and the whole system. "
                  "'all' and one decider are different interventions. An effect over the applied worlds is "
                  "conditional on the intervention being applied - with rejections it can differ from the "
                  "effect of attempting it; keep the denominators. No intervals: ADEMP 3 tested intervals for "
                  "intervention effects only under its own data-generating mechanisms "
                  "(docs/validation/conditions.md) - a scenario is not one of them.", "",
                  "| Agent | World | After decision | Unit | Action | Worlds | Failed / not eligible / rejected / "
                  "applied | Recipients: changed, mean diff. | Peers: changed, mean diff. | System: mean diff. |",
                  "|---|---|---|---|---|---|---|---|---|---|"]

        def cell(c):
            md = c["mean_difference"]
            return f"{c['changed']} of {c['subjects']}, {md if md is not None else '-'}"
        for g in s["interventions"]:
            world = ", ".join(f"{k}={v}" for k, v in sorted((g.get("world") or {}).items())) or "-"
            md = g["system"]["mean_difference"]
            lines.append(f"| {g['agent']} | {world} | {g['after_decision']} | {g['decider']} | "
                         f"`{json.dumps(g['action'])}` | {g['worlds']} | {g['failed']} / {g['not_eligible']} / "
                         f"{g['rejected']} / {g['applied']} | {cell(g['recipients'])} | {cell(g['peers'])} | "
                         f"{g['metric']}: {md if md is not None else '-'} |")
        reasons = [(g, r, n) for g in s["interventions"] for r, n in g["reasons"].items()]
        if reasons:
            lines += ["", "Rejected interventions - the scenario's reasons:"]
            lines += [f"- {g['agent']} after {g['after_decision']}, `{json.dumps(g['action'])}`: {r} ({n})"
                      for g, r, n in reasons]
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


def analyse(exp, rows: List[Dict], pairs: List[Dict], engine: ModuleType, checks: List[Dict]) -> Dict:
    """The analysis entries of an experiment's summary, from its recorded worlds - outcomes,
    the analysis as fixed before the run, comparisons (agents) or conditions (a world axis),
    the coupling statement, the descriptive intervention effects."""
    return {"outcomes": outcomes(by_condition(rows) if exp.axis_mode() else rows, engine),
            "analysis": analysis_spec(exp),
            "comparisons": stats.compare(rows, engine, exp.analysis.model_dump() if exp.analysis else None,
                                         exp.agents) if len(exp.agents) >= 2 and not exp.axis_mode() else None,
            "conditions": stats.compare_axis(rows, engine, exp.analysis.model_dump()) if exp.axis_mode() else None,
            "coupling": coupling_statement(engine, checks),
            "interventions": intervention_effects(pairs, engine, exp.analysis.primary if exp.analysis else None)}
