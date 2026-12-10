#!/usr/bin/env python3
"""
Monte Carlo validation of Planspiel's paired statistics - a permanent,
re-runnable benchmark of the estimator and interval the experiments use
(stats.estimate, stats.cluster_bootstrap), on generated data with known
answers. Pure statistics: no worlds, no kernel, no Gleitzeit (worlds are
validated by the causal reference through Gleitzeit - experiments/).

    python -m planspiel.validation                       # every setting, 5,000 repetitions
    python -m planspiel.validation --reps 1000 --bootstrap 1000 --json out.json
    python -m planspiel.validation --setting reference_effect

Settings (per repetition: `seeds` clusters of paired differences, generated
with their own RNG namespace "<setting>|data|<rep>"; the bootstrap uses
rng_seed = rep - the two never share a stream):

  null_independent     both agents Bernoulli(0.3), independent - true difference 0
  reference_effect     the causal reference: X ~ Bern(0.5), shared U, risks
                       0.20/0.40 -> 0.10/0.20 - true difference -0.15
  unequal_clusters     clusters of 2 or 18 patients; small: 0.40 -> 0.10, large:
                       0.20 -> 0.15 - patient-weighted -0.075, seed-weighted -0.175
                       (both estimands, each against its own truth)
  clustered_outcomes   a seed-level risk (0.10 or 0.50, halved by treatment) - a
                       strong intra-seed correlation; true difference -0.15
  rare_events          0.02 -> 0.01 - true difference -0.01

Negative controls - defects the benchmark must expose:

  patient_bootstrap    clustered_outcomes analysed as if patients were independent
                       (every patient its own cluster): the interval is too narrow
  wrong_weighting      unequal_clusters estimated seed-weighted but judged against
                       the patient-weighted truth: biased

Per setting: bias, empirical SD, mean interval width, coverage with its Monte
Carlo standard error sqrt(c(1-c)/reps), how often the interval excludes 0,
degenerate intervals, runtime. Coverage is judged against the nominal level
with a tolerance stated before the run (TOLERANCE: 3 Monte Carlo SEs plus
SMALL_SAMPLE for the known undercoverage of a percentile bootstrap with few
clusters) - the verdict is reported, not tuned.
"""
import argparse
import json
import math
import random
import sys
import time
from typing import Dict, List, Optional, Tuple

from . import stats

Clusters = List[Tuple[float, int]]
SMALL_SAMPLE = 0.02                 # percentile bootstrap, ~30 clusters: a known slight undercoverage


def _ref_pair(rng: random.Random, p0: float, p1: float) -> float:
    u = rng.random()
    return float(u < p1) - float(u < p0)              # shared U: Y(1) - Y(0)


def null_independent(rng, seeds=30, size=10) -> Tuple[Clusters, float]:
    return [(sum(float(rng.random() < 0.3) - float(rng.random() < 0.3) for _ in range(size)), size)
            for _ in range(seeds)], 0.0


def reference_effect(rng, seeds=30, size=10) -> Tuple[Clusters, float]:
    out = []
    for _ in range(seeds):
        d = 0.0
        for _ in range(size):
            high = rng.random() < 0.5
            d += _ref_pair(rng, 0.40 if high else 0.20, 0.20 if high else 0.10)
        out.append((d, size))
    return out, -0.15


def unequal_clusters(rng, seeds=30) -> Tuple[Clusters, Dict[str, float]]:
    out = []
    for _ in range(seeds):
        small = rng.random() < 0.5
        n, p0, p1 = (2, 0.40, 0.10) if small else (18, 0.20, 0.15)
        out.append((sum(_ref_pair(rng, p0, p1) for _ in range(n)), n))
    return out, {"patient_weighted": (2 * -0.30 + 18 * -0.05) / 20, "seed_weighted": (-0.30 - 0.05) / 2}


def clustered_outcomes(rng, seeds=30, size=10) -> Tuple[Clusters, float]:
    out = []
    for _ in range(seeds):
        p0 = 0.10 if rng.random() < 0.5 else 0.50
        out.append((sum(_ref_pair(rng, p0, p0 / 2) for _ in range(size)), size))
    return out, -0.15


def rare_events(rng, seeds=30, size=10) -> Tuple[Clusters, float]:
    return [(sum(_ref_pair(rng, 0.02, 0.01) for _ in range(size)), size) for _ in range(seeds)], -0.01


def _patients_as_clusters(clusters: Clusters) -> Clusters:
    """The defect: every patient its own cluster. Differences here are 0 or -1
    per patient: the cluster sum d over n patients is |d| patients of -1."""
    out = []
    for d, n in clusters:
        k = int(round(-d))
        out += [(-1.0, 1)] * k + [(0.0, 1)] * (n - k)
    return out


# setting -> (generator, estimand, transform of the clusters, truth selector, is a negative control)
SETTINGS: Dict[str, Tuple] = {
    "null_independent": (null_independent, "patient_weighted", None, None, False),
    "reference_effect": (reference_effect, "patient_weighted", None, None, False),
    "unequal_clusters_patient": (unequal_clusters, "patient_weighted", None, "patient_weighted", False),
    "unequal_clusters_seed": (unequal_clusters, "seed_weighted", None, "seed_weighted", False),
    "clustered_outcomes": (clustered_outcomes, "patient_weighted", None, None, False),
    "rare_events": (rare_events, "patient_weighted", None, None, False),
    "patient_bootstrap": (clustered_outcomes, "patient_weighted", _patients_as_clusters, None, True),
    "wrong_weighting": (unequal_clusters, "seed_weighted", None, "patient_weighted", True),
}


def _one(args) -> Dict:
    name, rep, alpha, boot = args
    gen, estimand, transform, pick, _neg = SETTINGS[name]
    clusters, truth = gen(random.Random(f"{name}|data|{rep}"))
    if pick:
        truth = truth[pick]
    if transform:
        clusters = transform(clusters)
    est = stats.estimate(clusters, estimand)
    ci = stats.cluster_bootstrap(clusters, estimand, alpha, boot, rng_seed=rep)
    return {"est": est, "truth": truth, "ci": ci}


def run_setting(name: str, reps: int = 5000, alpha: float = 0.05, bootstrap: int = 2000,
                workers: int = 1) -> Dict:
    t0 = time.perf_counter()
    jobs = [(name, rep, alpha, bootstrap) for rep in range(reps)]
    if workers > 1:
        from multiprocessing import Pool
        with Pool(workers) as pool:
            res = pool.map(_one, jobs, chunksize=max(1, reps // (workers * 8)))
    else:
        res = [_one(j) for j in jobs]
    truth = res[0]["truth"]
    ests = [r["est"] for r in res]
    mean = sum(ests) / reps
    sd = (sum((e - mean) ** 2 for e in ests) / (reps - 1)) ** 0.5 if reps > 1 else 0.0
    cis = [r["ci"] for r in res if r["ci"]]
    cover = sum(1 for lo, hi in cis if lo <= truth <= hi) / len(cis)
    mcse = math.sqrt(cover * (1 - cover) / len(cis)) if cis else None
    nominal = 1 - alpha
    tolerance = 3 * math.sqrt(nominal * alpha / len(cis)) + SMALL_SAMPLE
    negative = SETTINGS[name][4]
    covers = cover >= nominal - tolerance
    return {"setting": name, "negative_control": negative, "reps": reps, "bootstrap": bootstrap, "alpha": alpha,
            "estimand": SETTINGS[name][1], "truth": truth, "mean_estimate": mean, "bias": mean - truth,
            "empirical_sd": sd, "mean_width": sum(hi - lo for lo, hi in cis) / len(cis),
            "coverage": cover, "coverage_mcse": mcse, "nominal": nominal, "tolerance": tolerance,
            "excludes_zero": sum(1 for lo, hi in cis if lo > 0 or hi < 0) / len(cis),
            "degenerate": sum(1 for lo, hi in cis if lo == hi) / len(cis),
            "verdict": ("detected" if not covers else "NOT DETECTED") if negative else
                       ("ok" if covers else "UNDERCOVERS"),
            "runtime_s": round(time.perf_counter() - t0, 1)}


def report(results: List[Dict]) -> str:
    lines = ["| Setting | estimand | truth | bias | emp. SD | width | coverage (MCSE) | excl. 0 | degenerate | verdict |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['setting']}{' (negative control)' if r['negative_control'] else ''} | {r['estimand']} | "
                     f"{r['truth']:+.4f} | {r['bias']:+.4f} | {r['empirical_sd']:.4f} | {r['mean_width']:.4f} | "
                     f"{r['coverage']:.4f} ({r['coverage_mcse']:.4f}) | {r['excludes_zero']:.3f} | "
                     f"{r['degenerate']:.3f} | {r['verdict']} |")
    return "\n".join(lines)


# ---------------------------------------------------------------- the ADEMP benchmark (docs/validation/ademp.md)

ADEMP_SEEDS = (10, 30, 100)
METHODS = ("percentile", "bca", "t")
RISK = {"common": {"none": (0.30,), "strong": (0.10, 0.50)}, "rare": {"none": (0.02,), "strong": (0.005, 0.035)}}


def _patient_diff(rng: random.Random, p0: float, effect: str) -> float:
    """One patient's Y(1) - Y(0) with a shared U (ademp.md, amendment 1).
    null: discordant - risk x1.5 or x0.5, equally likely (equal marginal risks;
    a plain treated = untreated would make every difference 0); rr0.5: risk
    halved; mixed: risk x0.25 or x1.25 - benefit and harm, mean x0.75."""
    u = rng.random()
    if effect == "rr0.5":
        p1 = p0 / 2
    elif effect == "mixed":
        p1 = p0 * 0.25 if rng.random() < 0.5 else p0 * 1.25
    else:
        p1 = p0 * 1.5 if rng.random() < 0.5 else p0 * 0.5
    return float(u < p1) - float(u < p0)


def gen_fixed(rng, seeds, between, rate, effect, size=10) -> List[List[float]]:
    levels = RISK[rate][between]
    return [[_patient_diff(rng, p0, effect) for _ in range(size)]
            for p0 in (rng.choice(levels) for _ in range(seeds))]


def truth_fixed(rate, effect) -> float:
    mean_p0 = sum(RISK[rate]["none"])                   # the same mean under "strong"
    return {"null": 0.0, "rr0.5": -mean_p0 / 2, "mixed": -0.25 * mean_p0}[effect]


def gen_unequal(rng, seeds, effect) -> List[List[float]]:
    out = []
    for _ in range(seeds):
        n, p0 = (2, 0.40) if rng.random() < 0.5 else (18, 0.20)
        out.append([_patient_diff(rng, p0, effect) for _ in range(n)])
    return out


def truth_unequal(effect, estimand) -> float:
    if effect == "null":
        return 0.0
    return (2 * -0.20 + 18 * -0.10) / 20 if estimand == "patient_weighted" else (-0.20 + -0.10) / 2


def ademp_settings(seed_counts=ADEMP_SEEDS) -> Dict[str, Dict]:
    """name -> {seeds, kind, ..., estimand, truth, methods, negative}."""
    out = {}
    for S in seed_counts:
        for between in ("none", "strong"):
            for rate in ("common", "rare"):
                for effect in ("null", "rr0.5", "mixed"):
                    out[f"S{S}-fixed-{between}-{rate}-{effect}"] = {
                        "seeds": S, "kind": "fixed", "between": between, "rate": rate, "effect": effect,
                        "estimand": "patient_weighted", "truth": truth_fixed(rate, effect), "methods": METHODS,
                        "negative": False}
        for effect in ("null", "rr0.5"):
            for estimand in ("patient_weighted", "seed_weighted"):
                out[f"S{S}-unequal-{effect}-{estimand}"] = {
                    "seeds": S, "kind": "unequal", "effect": effect, "estimand": estimand,
                    "truth": truth_unequal(effect, estimand), "methods": METHODS, "negative": False}
        out[f"S{S}-NC-patient-bootstrap"] = {
            "seeds": S, "kind": "fixed", "between": "strong", "rate": "common", "effect": "rr0.5",
            "estimand": "patient_weighted", "truth": truth_fixed("common", "rr0.5"), "methods": ("percentile",),
            "negative": True, "patients_as_clusters": True}
        out[f"S{S}-NC-wrong-weighting"] = {
            "seeds": S, "kind": "unequal", "effect": "rr0.5", "estimand": "seed_weighted",
            "truth": truth_unequal("rr0.5", "patient_weighted"), "methods": ("percentile",), "negative": True}
    return out


def _ademp_one(args) -> Dict:
    name, spec, rep, alpha, boot, phase = args
    rng = random.Random(f"{phase}|{name}|data|{rep}")
    if spec["kind"] == "fixed":
        data = gen_fixed(rng, spec["seeds"], spec["between"], spec["rate"], spec["effect"])
    else:
        data = gen_unequal(rng, spec["seeds"], spec["effect"])
    clusters = ([(d, 1) for ds in data for d in ds] if spec.get("patients_as_clusters")
                else [(sum(ds), len(ds)) for ds in data])
    est = stats.estimate(clusters, spec["estimand"])
    res = {"est": est, "ci": {}, "se": {}, "degenerate": {}}
    dist = stats.bootstrap_distribution(clusters, spec["estimand"], boot, rng_seed=rep)
    for m in spec["methods"]:
        if m == "percentile":
            res["ci"][m] = None if dist is None else [stats.quantile(dist, alpha / 2), stats.quantile(dist, 1 - alpha / 2)]
            res["degenerate"][m] = dist is not None and dist[0] == dist[-1]
        elif m == "bca":
            res["ci"][m] = stats.bca_interval(clusters, spec["estimand"], alpha, dist=dist)
            res["degenerate"][m] = dist is not None and dist[0] == dist[-1]
        else:
            t = stats.t_interval(clusters, spec["estimand"], alpha)
            res["ci"][m], res["se"][m] = (t if t else (None, None))
            res["degenerate"][m] = res["se"][m] == 0
    return res


def run_ademp(reps: int = 5000, alpha: float = 0.05, bootstrap: int = 2000, workers: int = 1, phase: str = "final",
              seed_counts=ADEMP_SEEDS, only: Optional[List[str]] = None) -> Dict:
    settings = {k: v for k, v in ademp_settings(seed_counts).items() if only is None or k in only}
    jobs = [(name, spec, rep, alpha, bootstrap, phase) for name, spec in settings.items() for rep in range(reps)]
    t0 = time.perf_counter()
    if workers > 1:
        from multiprocessing import Pool
        with Pool(workers) as pool:
            res = pool.map(_ademp_one, jobs, chunksize=max(1, len(jobs) // (workers * 16)))
    else:
        res = [_ademp_one(j) for j in jobs]
    nominal = 1 - alpha
    threshold = nominal - 3 * math.sqrt(nominal * alpha / reps) - 0.01
    rows = []
    for k, (name, spec) in enumerate(settings.items()):
        part = res[k * reps:(k + 1) * reps]
        ests = [r["est"] for r in part]
        mean = sum(ests) / reps
        emp_se = (sum((e - mean) ** 2 for e in ests) / (reps - 1)) ** 0.5 if reps > 1 else 0.0
        truth = spec["truth"]
        for m in spec["methods"]:
            cis = [r["ci"][m] for r in part]
            ok = [c for c in cis if c]
            cover = sum(1 for lo, hi in ok if lo <= truth <= hi) / len(ok) if ok else None
            ses = [r["se"][m] for r in part if r["se"].get(m) is not None]
            rows.append({
                "setting": name, "method": m, "negative_control": spec["negative"], "seeds": spec["seeds"],
                "estimand": spec["estimand"], "truth": truth, "reps": reps,
                "bias": mean - truth, "bias_mcse": emp_se / math.sqrt(reps), "empirical_se": emp_se,
                "mean_model_se": sum(ses) / len(ses) if ses else None,
                "rmse": math.sqrt(sum((e - truth) ** 2 for e in ests) / reps),
                "coverage": cover, "coverage_mcse": math.sqrt(cover * (1 - cover) / len(ok)) if ok else None,
                "coverage_unconditional": sum(1 for c in cis if c and c[0] <= truth <= c[1]) / len(cis),
                "mean_width": sum(hi - lo for lo, hi in ok) / len(ok) if ok else None,
                "rejection": sum(1 for lo, hi in ok if lo > 0 or hi < 0) / len(ok) if ok else None,
                "degenerate": sum(1 for r in part if r["degenerate"].get(m)) / reps,
                "zero_width": sum(1 for lo, hi in ok if lo == hi) / len(ok) if ok else None,
                "failures": len(cis) - len(ok),
                "adequate": cover is not None and cover >= threshold})
    return {"phase": phase, "reps": reps, "bootstrap": bootstrap, "alpha": alpha, "threshold": threshold,
            "runtime_s": round(time.perf_counter() - t0, 1), "rows": rows, "decision": decide(rows)}


def decide(rows: List[Dict]) -> Dict:
    """The rule fixed in docs/validation/ademp.md: an alternative replaces the
    percentile interval only if it is adequate in at least two thirds of the
    settings with S >= 30 where the percentile is not, and nowhere (S >= 30)
    more than 1 point of coverage worse; S = 10 reported, not decided on."""
    by = {}
    for r in rows:
        if not r["negative_control"] and r["seeds"] >= 30:
            by.setdefault(r["setting"], {})[r["method"]] = r
    weak = [s for s, m in by.items() if not m["percentile"]["adequate"]]
    out = {"percentile_inadequate": sorted(weak), "alternatives": {}}
    for alt in ("bca", "t"):
        fixes = [s for s in weak if by[s][alt]["adequate"]]
        worse = [s for s, m in by.items() if m[alt]["coverage"] is not None and m["percentile"]["coverage"] is not None
                 and m[alt]["coverage"] < m["percentile"]["coverage"] - 0.01]
        qualifies = bool(weak) and len(fixes) >= 2 / 3 * len(weak) and not worse
        out["alternatives"][alt] = {"adequate_where_percentile_is_not": len(fixes), "of": len(weak),
                                    "more_than_1_point_worse_in": sorted(worse), "qualifies": qualifies}
    q = [a for a, v in out["alternatives"].items() if v["qualifies"]]
    if not q:
        out["verdict"] = "the percentile interval stays the default" + ("" if weak else " (adequate everywhere, S >= 30)")
    else:
        widths = {a: sum(by[s][a]["mean_width"] for s in by) / len(by) for a in q}
        out["verdict"] = f"{min(widths, key=widths.get)} qualifies to replace the percentile interval"
    return out


def ademp_report(res: Dict) -> str:
    lines = [f"ADEMP benchmark - phase {res['phase']}, {res['reps']} repetitions, {res['bootstrap']} resamples, "
             f"adequate: coverage >= {res['threshold']:.4f}", "",
             "| Setting | method | truth | bias (MCSE) | emp. SE | model SE | RMSE | coverage (MCSE) | uncond. | width | "
             "rejects 0 | degenerate | zero-width | fail | adequate |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    f = lambda x, d=4: "-" if x is None else f"{x:.{d}f}"  # noqa: E731
    for r in res["rows"]:
        lines.append(f"| {r['setting']} | {r['method']} | {r['truth']:+.4f} | {r['bias']:+.4f} ({f(r['bias_mcse'])}) | "
                     f"{f(r['empirical_se'])} | {f(r['mean_model_se'])} | {f(r['rmse'])} | {f(r['coverage'])} "
                     f"({f(r['coverage_mcse'])}) | {f(r['coverage_unconditional'])} | {f(r['mean_width'])} | "
                     f"{f(r['rejection'], 3)} | {f(r['degenerate'], 3)} | {f(r['zero_width'], 3)} | {r['failures']} | "
                     f"{'yes' if r['adequate'] else 'NO'} |")
    d = res["decision"]
    lines += ["", f"Decision (rule fixed before the run): {d['verdict']}.",
              f"Percentile inadequate (S >= 30): {', '.join(d['percentile_inadequate']) or 'none'}."]
    for a, v in d["alternatives"].items():
        lines.append(f"- {a}: adequate in {v['adequate_where_percentile_is_not']} of {v['of']} of those; more than "
                     f"1 point worse than the percentile in {len(v['more_than_1_point_worse_in'])} settings")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Monte Carlo validation of Planspiel's paired statistics.")
    parser.add_argument("--setting", action="append", default=None, choices=sorted(SETTINGS))
    parser.add_argument("--ademp", action="store_true", help="the extended benchmark (docs/validation/ademp.md)")
    parser.add_argument("--phase", default="final", choices=["pilot", "final"],
                        help="ADEMP data namespace: pilot and final never share data")
    parser.add_argument("--reps", type=int, default=5000)
    parser.add_argument("--bootstrap", type=int, default=2000)
    parser.add_argument("--alpha", type=float, default=0.05)
    parser.add_argument("--workers", type=int, default=0, help="processes (default: all CPUs)")
    parser.add_argument("--json", default=None, help="write the results here")
    parser.add_argument("--markdown", default=None, help="ADEMP: write the report here")
    args = parser.parse_args()
    import os
    workers = args.workers or os.cpu_count() or 1
    identity = __import__("planspiel.identity", fromlist=["x"]).engine_identity()
    if args.ademp:
        res = run_ademp(args.reps, args.alpha, args.bootstrap, workers, args.phase)
        text = ademp_report(res)
        print(text)
        if args.markdown:
            with open(args.markdown, "w") as f:
                f.write(text + "\n")
        if args.json:
            with open(args.json, "w") as f:
                json.dump({"engine": identity, **res}, f, indent=1)
        sys.exit(0)
    results = [run_setting(s, args.reps, args.alpha, args.bootstrap, workers) for s in (args.setting or SETTINGS)]
    print(report(results))
    if args.json:
        with open(args.json, "w") as f:
            json.dump({"engine": identity, "results": results}, f, indent=1)
    bad = [r for r in results if r["verdict"] in ("UNDERCOVERS", "NOT DETECTED")]
    sys.exit(1 if bad else 0)
