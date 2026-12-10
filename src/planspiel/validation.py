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
from typing import Callable, Dict, List, Tuple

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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Monte Carlo validation of Planspiel's paired statistics.")
    parser.add_argument("--setting", action="append", default=None, choices=sorted(SETTINGS))
    parser.add_argument("--reps", type=int, default=5000)
    parser.add_argument("--bootstrap", type=int, default=2000)
    parser.add_argument("--alpha", type=float, default=0.05)
    parser.add_argument("--workers", type=int, default=0, help="processes (default: all CPUs)")
    parser.add_argument("--json", default=None, help="write the results here")
    args = parser.parse_args()
    import os
    workers = args.workers or os.cpu_count() or 1
    results = [run_setting(s, args.reps, args.alpha, args.bootstrap, workers) for s in (args.setting or SETTINGS)]
    print(report(results))
    if args.json:
        with open(args.json, "w") as f:
            json.dump({"engine": __import__("planspiel.identity", fromlist=["x"]).engine_identity(),
                       "results": results}, f, indent=1)
    bad = [r for r in results if r["verdict"] in ("UNDERCOVERS", "NOT DETECTED")]
    sys.exit(1 if bad else 0)
