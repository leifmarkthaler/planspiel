"""
Paired comparisons of agents - the statistics of an experiment's outcomes.

Agents in an experiment meet the same patients: the same seed and world
configuration give the same patients with the same hidden courses (common
random numbers), until the agents' decisions make them differ. So a
comparison is paired: per patient, agent minus reference.

    paired(rows, engine, agent, reference, metric)   one comparison
    compare(rows, engine, analysis, agents)          the experiment's comparisons

Per comparison:

  difference   mean of the per-patient differences (a flag: the difference of
               rates; a time: only patients for whom both reached it - how
               many reached it under one agent only is reported beside it)
  95 % CI      bootstrap over seeds: whole seeds are resampled, since the
               patients of one seed (and of its world configurations) are not
               independent of each other
  favours      which agent the difference favours, by the metric's direction
               (METRICS "better"), when the interval excludes 0
  sizing       from the per-seed mean differences: the seeds needed to detect
               the stated minimal difference (two-sided, alpha, power - normal
               approximation, paired) - a pilot sizes the real experiment

Only complete worlds are compared (every run succeeded, the world ended);
how many original worlds of the two agents were incomplete and left out is
reported with each comparison (incomplete_worlds) - a world that fails under
one agent more often than under the other biases the comparison.

Kinds compared: time, grade, count, flag. Not compared: category, truth (the
hidden state - the same across agents at the start), label.

The analysis is fixed before the experiment runs (its `analysis:` section):
the primary outcome, the reference agent, the minimal difference that
matters. Its digest goes into the summary. Everything else is reported as
exploratory, without correction for multiple comparisons.
"""
import math
import random
from statistics import NormalDist
from typing import Dict, List, Optional

from .scenarios import subjects

COMPARED = ("time", "grade", "count", "flag")
BOOTSTRAP = 2000


def _value(v):
    return None if v is None else float(v)


def pairs(rows: List[Dict], engine, agent: str, reference: str, metric: str) -> Dict:
    """Per patient, (seed, world key, agent's value, reference's value)."""
    def by_patient(name):
        out = {}
        for r in rows:
            if r["method"] == "original" and r["ok"] and r["agent"] == name:
                final = r["steps"][-1]["state"] if r["steps"] else r["start"]
                world = tuple(sorted((k, v) for k, v in r["config"].items() if k != "seed"))
                for pid in subjects(engine, final):
                    out[(r["config"]["seed"], world, pid)] = _value(engine.outcome(final, pid).get(metric))
        return out
    a, b = by_patient(agent), by_patient(reference)
    return {k: (a[k], b[k]) for k in sorted(set(a) & set(b), key=str)}


def _ci(diffs_by_seed: Dict[int, List[float]], rng: random.Random, alpha: float):
    seeds = sorted(diffs_by_seed)
    means = []
    for _ in range(BOOTSTRAP):
        pick = [s for s in (rng.choice(seeds) for _ in seeds)]
        values = [d for s in pick for d in diffs_by_seed[s]]
        means.append(sum(values) / len(values))
    means.sort()
    lo, hi = means[int(alpha / 2 * BOOTSTRAP)], means[int((1 - alpha / 2) * BOOTSTRAP) - 1]
    return [round(lo, 4), round(hi, 4)]


def seeds_needed(sd: Optional[float], delta: Optional[float], alpha: float = 0.05, power: float = 0.8) -> Optional[int]:
    """Seeds to detect a mean paired difference `delta`, given the SD of the
    per-seed mean differences (two-sided, normal approximation)."""
    if not delta or sd is None:
        return None
    if sd == 0:
        return 2
    z = NormalDist().inv_cdf(1 - alpha / 2) + NormalDist().inv_cdf(power)
    return max(2, math.ceil((z * sd / abs(delta)) ** 2))


def paired(rows: List[Dict], engine, agent: str, reference: str, metric: str, alpha: float = 0.05,
           minimal_difference: Optional[float] = None, power: float = 0.8) -> Dict:
    m = engine.METRICS[metric]
    got = pairs(rows, engine, agent, reference, metric)
    both = {k: v for k, v in got.items() if v[0] is not None and v[1] is not None}
    # worlds left out because a run of either agent did not complete - counted, never silent
    incomplete = sum(1 for r in rows if r["method"] == "original" and not r["ok"] and r["agent"] in (agent, reference))
    out = {"metric": metric, "kind": m["kind"], "unit": m.get("unit"), "better": m.get("better"),
           "safety": bool(m.get("safety")), "agent": agent, "reference": reference,
           "patients": len(got), "n": len(both), "incomplete_worlds": incomplete,
           "only_agent": sum(1 for a, b in got.values() if a is not None and b is None),
           "only_reference": sum(1 for a, b in got.values() if a is None and b is not None)}
    if not both:
        return {**out, "difference": None, "ci": None, "favours": None}
    by_seed: Dict[int, List[float]] = {}
    for (seed, _w, _p), (a, b) in both.items():
        by_seed.setdefault(seed, []).append(a - b)
    diffs = [d for ds in by_seed.values() for d in ds]
    mean = sum(diffs) / len(diffs)
    ci = _ci(by_seed, random.Random(0), alpha) if len(by_seed) >= 2 else None
    favours = None
    if ci and m.get("better") and (ci[0] > 0 or ci[1] < 0):
        agent_better = (mean < 0) == (m["better"] == "lower")
        favours = agent if agent_better else reference
    seed_means = [sum(ds) / len(ds) for ds in by_seed.values()]
    sd = (sum((x - sum(seed_means) / len(seed_means)) ** 2 for x in seed_means) / (len(seed_means) - 1)) ** 0.5 \
        if len(seed_means) >= 2 else None
    out.update(difference=round(mean, 4), ci=ci, favours=favours, seeds=len(by_seed),
               agent_mean=round(sum(a for a, _ in both.values()) / len(both), 4),
               reference_mean=round(sum(b for _, b in both.values()) / len(both), 4),
               sd_seed_means=None if sd is None else round(sd, 4))
    if minimal_difference:
        need = seeds_needed(sd, minimal_difference, alpha, power)
        out["sizing"] = {"minimal_difference": minimal_difference, "power": power, "seeds_needed": need,
                         "seeds_run": len(by_seed), "enough": need is not None and len(by_seed) >= need}
    return out


def compare(rows: List[Dict], engine, analysis: Optional[Dict], agents: List[str]) -> Dict:
    """The experiment's comparisons: the primary (if an analysis was fixed),
    then every other comparable metric as exploratory; per world
    configuration for the primary."""
    analysis = analysis or {}
    names = analysis.get("compare") or agents
    reference, others = names[0], names[1:]
    alpha = analysis.get("alpha", 0.05)
    primary = analysis.get("primary")
    metrics = [k for k, m in engine.METRICS.items() if m["kind"] in COMPARED]
    out = {"reference": reference, "primary": [], "exploratory": [], "primary_by_world": []}
    for agent in others:
        for metric in metrics:
            is_primary = metric == primary
            c = paired(rows, engine, agent, reference, metric, alpha,
                       analysis.get("minimal_difference") if is_primary else None, analysis.get("power", 0.8))
            out["primary" if is_primary else "exploratory"].append(c)
        if primary:
            worlds = sorted({tuple(sorted((k, v) for k, v in r["config"].items() if k != "seed")) for r in rows},
                            key=str)
            for w in worlds:
                sub = [r for r in rows
                       if tuple(sorted((k, v) for k, v in r["config"].items() if k != "seed")) == w]
                out["primary_by_world"].append({"world": dict(w), **paired(sub, engine, agent, reference,
                                                                           primary, alpha)})
    out["exploratory"].sort(key=lambda c: not c["safety"])
    return out


def lines(result: Dict, analysis: Optional[Dict]) -> List[str]:
    """Markdown for the summary."""
    def row(c, world=""):
        unit = f" {c['unit']}" if c.get("unit") else ""
        if c["difference"] is None:
            value, ci = "-", "-"
        else:
            value = f"{c['difference']:+}{unit}"
            ci = str(c["ci"]) if c["ci"] else "(one seed)"
        extra = []
        if c["only_agent"] or c["only_reference"]:
            extra.append(f"reached under one only: {c['agent']} {c['only_agent']}, "
                         f"{c['reference']} {c['only_reference']}")
        if c.get("incomplete_worlds"):
            extra.append(f"{c['incomplete_worlds']} incomplete worlds left out")
        if c.get("sizing"):
            s = c["sizing"]
            extra.append(f"seeds needed for {s['minimal_difference']} at power {s['power']}: "
                         f"{s['seeds_needed']} (run: {s['seeds_run']})")
        return (f"| {c['agent']} - {c['reference']} | {world or c['metric']} | {'yes' if c['safety'] else ''} | "
                f"{c['better'] or ''} | {c['n']}/{c['patients']} | {value} | {ci} | {c['favours'] or ''} | "
                f"{'; '.join(extra)} |")
    head = ["| Comparison | Measure | Safety | Better | n | Difference | 95 % CI (seeds) | Favours | |",
            "|---|---|---|---|---|---|---|---|---|"]
    out = []
    if result["primary"]:
        out += ["", f"Primary outcome, fixed before the run: {analysis['primary']} (analysis digest "
                    f"{analysis.get('_digest', '?').split(':')[-1][:12]}). Paired per patient, agent minus reference.", ""]
        out += head + [row(c) for c in result["primary"]]
        if result["primary_by_world"]:
            out += ["", "Primary outcome per world configuration:", ""] + head
            out += [row(c, ", ".join(f"{k}={v}" for k, v in c["world"].items())) for c in result["primary_by_world"]]
    out += ["", "Exploratory comparisons (not fixed in advance, no correction for multiple comparisons):", ""]
    out += head + [row(c) for c in result["exploratory"]]
    return out
