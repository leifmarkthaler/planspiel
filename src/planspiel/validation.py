#!/usr/bin/env python3
"""
Monte Carlo validation of Planspiel's paired statistics - a permanent,
re-runnable benchmark of the estimator and interval the experiments use
(stats.estimate, stats.percentile_interval), on generated data with known
answers. Pure statistics: no worlds, no kernel, no Gleitzeit (worlds are
validated by the causal reference through Gleitzeit - experiments/).

    python -m planspiel.validation                       # every setting, 5,000 repetitions
    python -m planspiel.validation --reps 1000 --bootstrap 1000 --json out.json
    python -m planspiel.validation --setting reference_effect

Settings (per repetition: `seeds` clusters of paired differences, generated
with their own RNG namespace "<setting>|data|<rep>"; the bootstrap uses
seed = rep - the two never share a stream):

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

from . import explain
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
    """One repetition of the default benchmark: the estimate and the production percentile interval, each as it
    came out. `est` is null with `est_reason` when the point estimate cannot be formed; the interval is computed
    all the same. `ci` is null with `ci_reason` when the interval is unavailable (too few contributing seeds, a
    value that is not finite, a bootstrap replicate that cannot be computed, an end that is not finite) - no
    replicate is redrawn, replaced or dropped. `degenerate` (every replicate equal) and `zero_width` (the two
    reported ends coincide) are the interval's own flags; both are false without an interval."""
    name, rep, alpha, boot = args
    gen, estimand, transform, pick, _neg = SETTINGS[name]
    clusters, truth = gen(random.Random(f"{name}|data|{rep}"))
    if pick:
        truth = truth[pick]
    if transform:
        clusters = transform(clusters)
    out = {"est": None, "truth": truth}
    try:
        out["est"] = stats.estimate(clusters, estimand)
    except stats.Unavailable as e:                       # null with its reason; the interval is its own question
        out["est_reason"] = e.reason
    # the production percentile interval, this repetition's index as its seed
    drawn = stats.percentile_interval(clusters, estimand, alpha, boot, seed=rep, batch=stats.BATCH)
    out.update(ci=list(drawn.interval) if drawn.interval is not None else None,
               degenerate=bool(drawn.degenerate), zero_width=bool(drawn.zero_width),
               bootstrap={"requested": drawn.requested, "failed": drawn.failed} if drawn.seeds >= 2 else None)
    if drawn.interval is None:
        out["ci_reason"] = drawn.reason or "not recorded"
    return out


INCOMPLETE = "incomplete"
ONE_AVAILABLE_ESTIMATE = "one available estimate among several repetitions"
NO_INTERVAL = "no interval available"
DEFAULT_DENOMINATORS = {
    "mean_estimate": "available estimates", "bias": "available estimates", "empirical_sd": "available estimates",
    "coverage": "available intervals", "coverage_mcse": "available intervals", "mean_width": "available intervals",
    "excludes_zero": "available intervals", "zero_width": "available intervals",
    "coverage_unconditional": "all repetitions", "excludes_zero_unconditional": "all repetitions",
    "degenerate": "all repetitions"}


def _counted(reasons) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for why in reasons:
        out[why] = out.get(why, 0) + 1
    return out


def _incomplete_reason(reps: int, n_ci: int, ci_why: Dict[str, int], n_est: int, est_why: Dict[str, int],
                       gaps: Dict[str, str]) -> Optional[str]:
    """Why a setting of the default benchmark has no overall verdict, or None when it is complete."""
    parts = []
    if n_ci < reps:
        parts.append(f"{reps - n_ci} of {reps} intervals unavailable ("
                     + ", ".join(f"{why}: {k}" for why, k in sorted(ci_why.items())) + ")")
    if n_est < reps:
        parts.append(f"{reps - n_est} of {reps} estimates unavailable ("
                     + ", ".join(f"{why}: {k}" for why, k in sorted(est_why.items())) + ")")
    if not parts and gaps:                               # every repetition is there, but a required figure is not
        parts.append("a summary cannot be formed (" + ", ".join(f"{f}: {why}" for f, why in sorted(gaps.items())) + ")")
    return f"{INCOMPLETE}: " + "; ".join(parts) if parts else None


def run_setting(name: str, reps: int = 5000, alpha: float = 0.05, bootstrap: int = 2000,
                workers: int = 1) -> Dict:
    """One setting of the default benchmark. Every repetition is kept and counted.

    The empirical SD needs two estimates: with one estimate available among several repetitions it is null
    with its reason (a complete one-repetition control keeps its SD of 0, as before).

    `estimates` / `estimate_failures` / `estimate_failure_reasons` and `intervals` / `interval_failures` /
    `failure_reasons` say what was available and why something was not. The mean, bias and empirical SD use
    the available estimates; `coverage`, `coverage_mcse`, `mean_width`, `excludes_zero` and `zero_width` are
    among the available intervals; `coverage_unconditional`, `excludes_zero_unconditional` and `degenerate`
    are over all repetitions - a failed interval is in no numerator. `denominators` states this by field. A
    figure that cannot be formed is null and `summary_reasons` gives the reason by field; nothing that is not
    finite is saved.

    `degenerate` is the share of repetitions whose bootstrap distribution is constant; `zero_width` the share
    of reported intervals whose two ends coincide. In summaries saved before 0.5.5, which have no `zero_width`,
    `degenerate` recorded coincident ends and says nothing about the distribution.

    The verdict (ok / UNDERCOVERS, detected / NOT DETECTED for a negative control) is the comparison of the
    coverage among available intervals with the nominal level less the tolerance, as before - for a complete
    setting. If an estimate or an interval is missing, or a required summary cannot be formed, the setting is
    incomplete: `complete` is false, `verdict` is null and `verdict_reason` says why. That is neither
    undercoverage nor a detected negative control."""
    t0 = time.perf_counter()
    jobs = [(name, rep, alpha, bootstrap) for rep in range(reps)]
    if workers > 1:
        from multiprocessing import Pool
        with Pool(workers) as pool:
            res = pool.map(_one, jobs, chunksize=max(1, reps // (workers * 8)))
    else:
        res = [_one(j) for j in jobs]
    truth = res[0]["truth"]
    gaps: Dict[str, str] = {}                            # field -> why this summary is unavailable
    ests = [r["est"] for r in res if r["est"] is not None]
    n_est = len(ests)
    est_why = _counted(r.get("est_reason") or "not recorded" for r in res if r["est"] is None)
    mean, sd = None, None
    if not n_est:
        gaps.update(mean_estimate=NO_ESTIMATE, bias=NO_ESTIMATE, empirical_sd=NO_ESTIMATE)
    else:
        total, why = _added(ests, "the estimates")
        if total is None:
            gaps.update(mean_estimate=why, bias=why, empirical_sd=why)
        else:
            mean = total / n_est
            if n_est > 1:
                squares, why = _squares(ests, mean, "deviation")
                sd = (squares / (n_est - 1)) ** 0.5 if squares is not None else None
                if sd is None:
                    gaps["empirical_sd"] = why
            elif reps == 1:
                sd = 0.0                                 # a complete one-repetition control: the earlier convention
            else:                                        # one survivor among several: no spread to report
                gaps["empirical_sd"] = ONE_AVAILABLE_ESTIMATE
    bias = _finite(mean - truth, "the bias exceeds binary64", gaps, "bias") if mean is not None else None
    cis = [r["ci"] for r in res if r["ci"]]
    n_ci = len(cis)
    ci_why = _counted(r.get("ci_reason") or "not recorded" for r in res if not r["ci"])
    covered = sum(1 for lo, hi in cis if lo <= truth <= hi)
    excluded = sum(1 for lo, hi in cis if lo > 0 or hi < 0)
    nominal = 1 - alpha
    cover = mcse = tolerance = width = exclusion = zero_width = None
    if not n_ci:
        for field in ("coverage", "coverage_mcse", "tolerance", "mean_width", "excludes_zero", "zero_width"):
            gaps[field] = NO_INTERVAL
    else:
        cover = covered / n_ci
        mcse = math.sqrt(cover * (1 - cover) / n_ci)
        tolerance = 3 * math.sqrt(nominal * alpha / n_ci) + SMALL_SAMPLE
        exclusion = excluded / n_ci
        zero_width = sum(1 for lo, hi in cis if lo == hi) / n_ci
        widths = [hi - lo for lo, hi in cis]
        if not all(math.isfinite(w) for w in widths):
            gaps["mean_width"] = "an interval's width exceeds binary64"
        else:
            total, why = _added(widths, "the widths")
            width = total / n_ci if total is not None else None
            if width is None:
                gaps["mean_width"] = why
    negative = SETTINGS[name][4]
    withheld = _incomplete_reason(reps, n_ci, ci_why, n_est, est_why, gaps)
    verdict = None
    if withheld is None:                                 # complete: the comparison and the labels as before
        covers = cover >= nominal - tolerance
        verdict = ("detected" if not covers else "NOT DETECTED") if negative else ("ok" if covers else "UNDERCOVERS")
    out = {"setting": name, "negative_control": negative, "reps": reps, "bootstrap": bootstrap, "alpha": alpha,
           "estimand": SETTINGS[name][1], "truth": truth, "mean_estimate": mean, "bias": bias,
           "empirical_sd": sd, "mean_width": width,
           "coverage": cover, "coverage_mcse": mcse, "nominal": nominal, "tolerance": tolerance,
           "excludes_zero": exclusion,
           "degenerate": sum(1 for r in res if r.get("degenerate")) / reps,
           "zero_width": zero_width,
           "coverage_unconditional": covered / reps, "excludes_zero_unconditional": excluded / reps,
           "estimates": n_est, "estimate_failures": reps - n_est, "estimate_failure_reasons": est_why,
           "intervals": n_ci, "interval_failures": reps - n_ci, "failure_reasons": ci_why,
           "denominators": dict(DEFAULT_DENOMINATORS),
           "complete": withheld is None, "verdict": verdict,
           "runtime_s": round(time.perf_counter() - t0, 1)}
    if withheld:
        out["verdict_reason"] = withheld
    if gaps:
        out["summary_reasons"] = gaps
    return out


def _cell(value, form: str) -> str:
    """A figure of the default table, or a dash where it is unavailable."""
    return "-" if value is None else format(value, form)


def default_status(results: List[Dict]) -> int:
    """The exit status of the default benchmark: 1 for an adverse verdict, as before, and 1 for a setting that
    is incomplete (no verdict); 0 otherwise. Summaries saved before 0.5.5 have no `complete` and count by their
    verdict alone."""
    adverse = [r for r in results if r.get("verdict") in ("UNDERCOVERS", "NOT DETECTED")]
    incomplete = [r for r in results if r.get("complete") is False]
    return 1 if adverse or incomplete else 0


def report(results: List[Dict], educational: bool = False, identity: Optional[Dict] = None,
           renderer: Optional[Dict] = None) -> str:
    """The Monte Carlo benchmark's table; educational adds the explanations (opt-in). Rows saved before 0.5.5
    (without `zero_width`) are shown with the fields they have and are named below the table."""
    lines = ["| Setting | estimand | truth | bias | emp. SD | intervals | width | coverage (MCSE) | coverage, all reps "
             "| excl. 0, available intervals | excl. 0, all reps | constant dist. | zero width | verdict |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    earlier, incomplete, unavailable = [], [], []
    for r in results:
        new = "zero_width" in r                        # the marker of a summary of this form
        if not new:
            earlier.append(r["setting"])
        if r.get("complete") is False:
            incomplete.append(r)
        unavailable += [(r["setting"], f, why) for f, why in sorted((r.get("summary_reasons") or {}).items())]
        mcse = _cell(r.get("coverage_mcse"), ".4f")
        lines.append(
            f"| {r['setting']}{' (negative control)' if r['negative_control'] else ''} | {r['estimand']} | "
            f"{r['truth']:+.4f} | {_cell(r.get('bias'), '+.4f')} | {_cell(r.get('empirical_sd'), '.4f')} | "
            f"{(str(r['intervals']) + '/' + str(r['reps'])) if new else '-'} | {_cell(r.get('mean_width'), '.4f')} | "
            f"{_cell(r.get('coverage'), '.4f')} ({mcse}) | {_cell(r.get('coverage_unconditional'), '.4f')} | "
            f"{_cell(r.get('excludes_zero'), '.3f')} | {_cell(r.get('excludes_zero_unconditional'), '.3f')} | "
            f"{_cell(r.get('degenerate'), '.3f') if new else '-'} | "
            f"{_cell(r.get('zero_width'), '.3f') if new else _cell(r.get('degenerate'), '.3f') + ' (earlier)'} | "
            f"{r['verdict'] if r.get('verdict') else INCOMPLETE} |")
    lines += ["", "Denominators: bias and emp. SD use the available estimates; width, coverage (MCSE), excl. 0, available intervals, "
                  "and zero width are among available intervals; coverage, all reps, excl. 0, all reps, and constant "
                  "dist. are over all repetitions - a repetition without an interval is in no numerator. A dash is a figure that is "
                  "unavailable.",
              "Constant dist.: every bootstrap replicate equal. Zero width: the two reported ends coincide - the "
              "replicates may differ."]
    if incomplete:
        lines += ["", "Incomplete settings - no overall verdict (this is neither undercoverage nor a detected negative "
                      "control):"]
        lines += [f"- {r['setting']}: {r.get('verdict_reason') or INCOMPLETE}" for r in incomplete]
    if unavailable:
        lines += ["", "Unavailable figures - setting, field: reason"]
        lines += [f"- {s}, {f}: {why}" for s, f, why in unavailable]
    if earlier:
        lines += ["", "Earlier summaries (saved before 0.5.5; shown with the fields they have): "
                      + ", ".join(earlier) + ". Their `degenerate` counted intervals with coincident ends among the "
                      "intervals - shown under zero width, marked (earlier); it does not establish a constant "
                      "distribution, and no count of repetitions, failures or reasons was recorded."]
    lines += _footer(identity, renderer, [(explain.VALIDATION, None, "Validation results"),
                                          (explain.FOUNDATIONS, None, "Statistical foundations")])
    if educational:
        lines += explain.interpretation(["ademp_measures", "paired_seeds", "estimand_patient", "estimand_seed",
                                         "bootstrap_interval", "degenerate"], identity)
    return "\n".join(lines)


def _footer(identity: Optional[Dict], renderer: Optional[Dict], refs: List[tuple], **facts) -> List[str]:
    """Provenance and methodology references - in both modes."""
    return ([""] + explain.provenance(identity, **facts) + explain.references(identity, refs)
            + [""] + explain.renderer_note(identity, renderer))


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
    return _intervals(clusters, spec, alpha, boot, rep)


def _intervals(clusters, spec: Dict, alpha: float, boot: int, rep: int) -> Dict:
    """One repetition: the estimate and each method's interval (ADEMP 1 and 2B share it).

    The t interval is called on the generated totals - here the totals are the data, so the spread of the
    supplied totals is the right basis. `res["t"]` says how the interval came about: the state of the spread,
    the kind of zero standard error if one was computed ("exact": the spread is exactly zero; "rounded": the
    spread is positive and the computed SE is 0.0 - no interval), and the reason an interval is missing. An SD
    beyond binary64 or an interval never computed is a failure with its reason and no zero-SE observation.
    `res["degenerate"]["t"]` keeps its earlier meaning: a computed SE of 0."""
    res = {"est": None, "ci": {}, "se": {}, "degenerate": {}, "reason": {}}
    try:
        res["est"] = stats.estimate(clusters, spec["estimand"])
    except stats.Unavailable as e:                       # null with its reason; the repetition stays counted
        res["est_reason"] = e.reason
    # the distribution is valid only when every requested replicate was computed; an interval that needs an
    # invalid one is a failure with the reason - nothing is removed or redrawn, and no degeneracy is claimed
    # (the production function, once per repetition, with the repetition's index as its seed; BCa - an evaluated
    # alternative - reads the same resamples from the sorted copy)
    drawn = stats.percentile_interval(clusters, spec["estimand"], alpha, boot, seed=rep, batch=stats.BATCH)
    dist = drawn.distribution_sorted
    for m in spec["methods"]:
        if m in ("percentile", "bca"):
            res["degenerate"][m] = drawn.degenerate            # the common rule; False without a valid distribution
            ci, why = None, drawn.reason
            if dist is not None:
                if m == "percentile":                          # its own end may fail: only this method's interval
                    ci = list(drawn.interval) if drawn.interval is not None else None
                else:
                    try:
                        ci, why = stats.bca_interval(clusters, spec["estimand"], alpha, dist=dist), None
                    except stats.Unavailable as e:       # a later step failed: only this method's interval
                        why = e.reason
            res["ci"][m] = ci
            if why:
                res["reason"][m] = why
        else:
            t = stats.t_details(clusters, spec["estimand"], alpha)
            res["ci"][m], res["se"][m] = t["ci"], t["se"]
            res["degenerate"][m] = res["se"][m] == 0
            zero_se = "exact" if t["between_seed_spread"] == "zero" else "rounded" if t["se"] == 0 else None
            res["t"] = {"between_seed_spread": t["between_seed_spread"], "zero_se": zero_se,
                        "reason": t["interval_reason"]}
            if t["interval_reason"]:
                res["reason"][m] = t["interval_reason"]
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
    threshold = _threshold(alpha, reps)
    rows = []
    for k, (name, spec) in enumerate(settings.items()):
        rows += _method_rows(name, spec, res[k * reps:(k + 1) * reps], reps, threshold)
    return {"phase": phase, "reps": reps, "bootstrap": bootstrap, "alpha": alpha, "threshold": threshold,
            "runtime_s": round(time.perf_counter() - t0, 1), "rows": rows, "decision": decide(rows)}


def _threshold(alpha: float, reps: int) -> float:
    nominal = 1 - alpha
    return nominal - 3 * math.sqrt(nominal * alpha / reps) - 0.01


NO_ESTIMATE = "no estimate available"
TOO_FEW_ESTIMATES = "fewer than two estimates"


def _added(terms, what: str):
    """(the sum of the terms in their order, None), or (None, why) when it is not a finite binary64."""
    total = sum(terms)
    return (total, None) if math.isfinite(total) else (None, f"the sum of {what} exceeds binary64")


def _finite(value: float, reason: str, why: Dict[str, str], field: str) -> Optional[float]:
    if math.isfinite(value):
        return value
    why[field] = reason
    return None


def _squares(values, centre: float, what: str):
    """(the sum of the squared differences from `centre`, None), or (None, why): one square, or their sum, can
    leave binary64 although every value is finite."""
    squares = []
    for v in values:
        try:
            square = (v - centre) ** 2
        except OverflowError:
            square = float("inf")
        if not math.isfinite(square):
            return None, f"a squared {what} exceeds binary64"
        squares.append(square)
    return _added(squares, f"the squared {what}s")


def _summary_reason_lines(rows: List[Dict]) -> List[str]:
    """Beside a table: every summary that is unavailable (a dash in its cell), with setting, method, field and
    reason. Nothing for results without any, or saved before the reasons were recorded."""
    found = [(r["setting"], r["method"], field, reason) for r in rows
             for field, reason in sorted((r.get("summary_reasons") or {}).items())]
    if not found:
        return []
    return ["", "Unavailable summaries (a dash in the table) - setting, method, field: reason"] + [
        f"- {s}, {m}, {field}: {reason}" for s, m, field, reason in found]


def _method_rows(name: str, spec: Dict, part: List[Dict], reps: int, threshold: float,
                 extra: Optional[Dict] = None) -> List[Dict]:
    """The ADEMP measures of one setting, per method (ADEMP 1, 2B and 2C share them).

    Each summary keeps its order, arithmetic and denominator. Where an operation it needs leaves binary64, or
    too few estimates exist, that summary alone is null and `summary_reasons` gives the reason by field - kept
    apart from `failure_reasons`, which counts why repetitions have no interval. Bias and RMSE need one
    estimate; the empirical SD and the bias MCSE need two (an observed SD of 0 is a number). An interval with
    two finite ends counts for coverage, rejection and the width denominator even when the mean width cannot be
    formed. No term is removed or replaced and nothing is rescaled."""
    rows = []
    # estimates that could not be computed are counted (estimate_failures) and take no part in bias, empirical
    # SE or RMSE; the repetition itself stays in `reps` and in every unconditional rate
    ests = [r["est"] for r in part if r["est"] is not None]
    n_est = len(ests)
    truth = spec["truth"]
    gaps: Dict[str, str] = {}                          # field -> why this summary is unavailable
    mean, mean_why = _added(ests, "the estimates") if n_est else (None, NO_ESTIMATE)
    mean = mean / n_est if mean is not None else None
    bias = _finite(mean - truth, "the bias exceeds binary64", gaps, "bias") if mean is not None else None
    if mean is None:
        gaps["bias"] = mean_why
    if n_est < 2:
        emp_se, gaps["empirical_se"] = None, TOO_FEW_ESTIMATES
    elif mean is None:
        emp_se, gaps["empirical_se"] = None, mean_why
    else:
        squares, squares_why = _squares(ests, mean, "deviation")
        emp_se = (squares / (n_est - 1)) ** 0.5 if squares is not None else None
        if emp_se is None:
            gaps["empirical_se"] = squares_why
    bias_mcse = emp_se / math.sqrt(n_est) if emp_se is not None else None
    if bias_mcse is None:
        gaps["bias_mcse"] = gaps["empirical_se"]
    squares, squares_why = _squares(ests, truth, "deviation from the truth") if n_est else (None, NO_ESTIMATE)
    rmse = math.sqrt(squares / n_est) if squares is not None else None
    if rmse is None:
        gaps["rmse"] = squares_why
    for m in spec["methods"]:
        cis = [r["ci"][m] for r in part]
        ok = [c for c in cis if c]
        cover = sum(1 for lo, hi in ok if lo <= truth <= hi) / len(ok) if ok else None
        ses = [r["se"][m] for r in part if r["se"].get(m) is not None]
        mine = dict(gaps)                                # this method's own: the model SE and the width
        model_se, se_why = _added(ses, "the model SEs") if ses else (None, None)
        if ses and model_se is None:
            mine["mean_model_se"] = se_why
        widths = [hi - lo for lo, hi in ok]
        if not all(math.isfinite(x) for x in widths):    # both ends are finite and stay counted
            width, mine["mean_width"] = None, "an interval's width exceeds binary64"
        else:
            width, width_why = _added(widths, "the widths") if ok else (None, None)
            if ok and width is None:
                mine["mean_width"] = width_why
        rows.append({
            "setting": name, "method": m, "negative_control": spec["negative"], "seeds": spec["seeds"],
            "estimand": spec["estimand"], "truth": truth, "reps": reps,
            "bias": bias, "bias_mcse": bias_mcse,
            "empirical_se": emp_se, "estimate_failures": reps - n_est,
            "mean_model_se": model_se / len(ses) if model_se is not None else None,
            "rmse": rmse,
            "coverage": cover, "coverage_mcse": math.sqrt(cover * (1 - cover) / len(ok)) if ok else None,
            "coverage_unconditional": sum(1 for c in cis if c and c[0] <= truth <= c[1]) / len(cis),
            "mean_width": width / len(ok) if width is not None else None,
            "rejection": sum(1 for lo, hi in ok if lo > 0 or hi < 0) / len(ok) if ok else None,
            "degenerate": sum(1 for r in part if r["degenerate"].get(m)) / reps,
            "zero_width": sum(1 for lo, hi in ok if lo == hi) / len(ok) if ok else None,
            "failures": len(cis) - len(ok),
            "adequate": cover is not None and cover >= threshold, **(extra or {})})
        if mine:                                         # only where a summary is unavailable: by field
            rows[-1]["summary_reasons"] = mine
        if m != "t" and any("reason" in r for r in part):        # why an interval is missing, by reason
            reasons: Dict[str, int] = {}
            for r in part:
                if not r["ci"][m]:
                    why = (r.get("reason") or {}).get(m) or "not recorded"
                    reasons[why] = reasons.get(why, 0) + 1
            rows[-1]["failure_reasons"] = reasons
        if m == "t" and any("t" in r for r in part):
            # the two kinds of a computed zero SE, apart; "degenerate" above stays their sum (its earlier meaning)
            kinds = [(r.get("t") or {}).get("zero_se") for r in part]
            reasons: Dict[str, int] = {}
            for r in part:
                if not r["ci"][m]:
                    why = (r.get("t") or {}).get("reason") or "not recorded"
                    reasons[why] = reasons.get(why, 0) + 1
            rows[-1].update(t_zero_se_exact=kinds.count("exact") / reps, t_zero_se_rounded=kinds.count("rounded") / reps,
                            failure_reasons=reasons)
    return rows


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
    elif len(q) == 1:                                    # one qualifier: no width comparison is needed
        out["verdict"] = f"{q[0]} qualifies to replace the percentile interval"
    else:
        # several qualify: the mean width over the assessed settings breaks the tie - only if every width it
        # needs, and their sum, is available and finite. A missing width is not ranked, and order never decides
        widths, problems = {}, []
        for a in q:
            missing = [s for s in by if not _is_finite(by[s][a].get("mean_width"))]
            if missing:
                problems.append(f"{a}: mean width unavailable in " + ", ".join(
                    f"{s} ({(by[s][a].get('summary_reasons') or {}).get('mean_width', 'not a finite number')})"
                    for s in sorted(missing)))
                continue
            total = sum(by[s][a]["mean_width"] for s in by)
            if not math.isfinite(total):
                problems.append(f"{a}: the sum of its mean widths over the settings exceeds binary64")
            else:
                widths[a] = total / len(by)
        if problems:
            out["undetermined"] = problems
            out["verdict"] = (f"{', '.join(q)} qualify; no winner can be determined ({'; '.join(problems)}) - "
                              "the percentile interval stays the default")
        else:
            out["verdict"] = f"{min(widths, key=widths.get)} qualifies to replace the percentile interval"
    return out


def _is_finite(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _t_zero_se_lines(rows: List[Dict]) -> List[str]:
    """Below the table, for results that recorded them: the two kinds of a zero standard error of the t interval
    and the reasons of its failures. The table's 'degenerate' column keeps its earlier meaning for t rows."""
    new = [r for r in rows if "t_zero_se_exact" in r]
    if not new:
        return []
    out = ["", "t rows: the degenerate column is 't: SE 0', the share of repetitions with a computed standard error "
               "of 0, as in earlier results. Its two kinds, and the intervals that could not be computed:"]
    for r in new:
        if r["t_zero_se_exact"] or r["t_zero_se_rounded"] or r["failure_reasons"]:
            why = ", ".join(f"{k} {v}" for k, v in sorted(r["failure_reasons"].items())) or "none"
            out.append(f"- {r['setting']}: SE 0 by exact zero spread {r['t_zero_se_exact']:.3f}, SE rounded to 0 "
                       f"with positive spread {r['t_zero_se_rounded']:.3f}; no interval: {why}")
    if len(out) == 2:
        out.append("- none in any setting")
    return out


def ademp_report(res: Dict, educational: bool = False, identity: Optional[Dict] = None,
                 renderer: Optional[Dict] = None) -> str:
    lines = [f"ADEMP benchmark - phase {res['phase']}, {res['reps']} repetitions, {res['bootstrap']} resamples, "
             f"adequate: coverage >= {res['threshold']:.4f}", "",
             "| Setting | method | truth | bias (MCSE) | emp. SE | model SE | RMSE | coverage (MCSE) | uncond. | width | "
             "rejects 0 | degenerate | zero-width | fail | adequate |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    f = lambda x, d=4: "-" if x is None else f"{x:.{d}f}"  # noqa: E731
    signed = lambda x: "-" if x is None else f"{x:+.4f}"     # noqa: E731 - a row without an estimate has no bias
    for r in res["rows"]:
        lines.append(f"| {r['setting']} | {r['method']} | {r['truth']:+.4f} | {signed(r['bias'])} ({f(r['bias_mcse'])}) | "
                     f"{f(r['empirical_se'])} | {f(r['mean_model_se'])} | {f(r['rmse'])} | {f(r['coverage'])} "
                     f"({f(r['coverage_mcse'])}) | {f(r['coverage_unconditional'])} | {f(r['mean_width'])} | "
                     f"{f(r['rejection'], 3)} | {f(r['degenerate'], 3)} | {f(r['zero_width'], 3)} | {r['failures']} | "
                     f"{'yes' if r['adequate'] else 'NO'} |")
    lines += _summary_reason_lines(res["rows"])
    lines += _t_zero_se_lines(res["rows"])
    d = res["decision"]
    lines += ["", f"Decision (rule fixed before the run): {d['verdict']}.",
              f"Percentile inadequate (S >= 30): {', '.join(d['percentile_inadequate']) or 'none'}."]
    for a, v in d["alternatives"].items():
        lines.append(f"- {a}: adequate in {v['adequate_where_percentile_is_not']} of {v['of']} of those; more than "
                     f"1 point worse than the percentile in {len(v['more_than_1_point_worse_in'])} settings")
    identity = identity or res.get("engine")
    lines += _footer(identity, renderer, [(explain.ADEMP, None, "ADEMP protocol"),
                                          (explain.VALIDATION, None, "Validation results"),
                                          (explain.VALIDATION_CODE, None, "Benchmark implementation")],
                     phase_and_namespace=res.get("phase"), repetitions=res.get("reps"),
                     bootstrap_resamples=res.get("bootstrap"), alpha=res.get("alpha"),
                     independent_unit="the seed")
    if educational:
        lines += explain.interpretation(["ademp_measures", "pilot_final", "paired_seeds", "estimand_patient",
                                         "estimand_seed", "bootstrap_interval", "degenerate"], identity)
    return "\n".join(lines)


# ---------------------------------------------------------------- ADEMP 2, module A: informative missingness
# docs/validation/ademp2.md - the equations, truths and decisions are fixed there; this implements them.

A_MECHANISMS = ("subject_mcar", "subject_mar", "subject_mnar", "subject_mnar_diff", "cluster_mcar",
                "cluster_informative_diff")
A_RATES = (0.10, 0.30)
A_SEEDS = (30, 100)
M_X = {0: 0.6, 1: 1.4}
A_TRUTH = {("strong", "null"): {"patient_weighted": 0.0, "seed_weighted": 0.0},
           ("strong", "rr0.5"): {"patient_weighted": -0.125, "seed_weighted": -0.125},
           ("unequal", "null"): {"patient_weighted": 0.0, "seed_weighted": 0.0},
           ("unequal", "rr0.5"): {"patient_weighted": -0.11, "seed_weighted": -0.15}}
A_PI = {("strong", "null"): (0.25, 0.25), ("strong", "rr0.5"): (0.25, 0.125),       # (pi_0, pi_1) - patient means
        ("unequal", "null"): (0.22, 0.22), ("unequal", "rr0.5"): (0.22, 0.11)}
A_EA = {("strong", "null"): 0.25, ("strong", "rr0.5"): 0.125,                       # seed mean of the agent's adverse share
        ("unequal", "null"): 0.30, ("unequal", "rr0.5"): 0.15}


def a_full_data(rng: random.Random, dgm: str, effect: str, seeds: int) -> List[List[Tuple[int, int, int]]]:
    """Per seed, per subject (X, Y0, Y1) - Y_a = 1[U < p_a], shared U."""
    out = []
    for _ in range(seeds):
        if dgm == "strong":
            size, base = 10, (0.10 if rng.random() < 0.5 else 0.40)
        else:
            size, base = (2, 0.40) if rng.random() < 0.5 else (18, 0.20)
        world = []
        for _ in range(size):
            x = 1 if rng.random() < 0.5 else 0
            p0 = base * M_X[x]
            p1 = p0 / 2 if effect == "rr0.5" else (p0 * 1.5 if rng.random() < 0.5 else p0 * 0.5)
            u = rng.random()
            world.append((x, int(u < p0), int(u < p1)))
        out.append(world)
    return out


def a_mask(rng: random.Random, data, mechanism: str, q: float, dgm: str, effect: str) -> Dict:
    """Which outcomes are observed: {"lost": [(arm0 lost, arm1 lost) per seed],
    "missing": [[(arm0 missing, arm1 missing) per subject] per seed]}."""
    pi0, pi1 = A_PI[(dgm, effect)]
    lost = [(False, False)] * len(data)
    missing = [[(False, False)] * len(w) for w in data]
    if mechanism in ("subject_mcar", "subject_mar", "subject_mnar", "subject_mnar_diff"):
        c = (q / (1 + 2 * pi0), q / (1 + 2 * pi1))
        for s, world in enumerate(data):
            row = []
            for x, y0, y1 in world:
                flags = []
                for arm, y in ((0, y0), (1, y1)):
                    if mechanism == "subject_mcar":
                        p = q
                    elif mechanism == "subject_mar":
                        p = q * (0.5 if x == 0 else 1.5)
                    elif mechanism == "subject_mnar_diff" and arm == 0:
                        p = 0.0
                    else:                                   # MNAR on the outcome itself
                        p = c[arm] * (3 if y else 1)
                    flags.append(rng.random() < p)
                row.append(tuple(flags))
            missing[s] = row
    elif mechanism == "cluster_mcar":
        lost = [(rng.random() < q, rng.random() < q) for _ in data]
    elif mechanism == "cluster_informative_diff":
        ea = A_EA[(dgm, effect)]
        lost = [(False, rng.random() < min(1.0, q * (sum(y1 for _, _, y1 in w) / len(w)) / ea)) for w in data]
    return {"lost": lost, "missing": missing}


def a_analyse(data, mask, alpha: float, boot: int, rep: int) -> Dict:
    """Both estimands: the full-data sample estimand, the complete-case estimate
    and percentile interval (production), the patient-weighted bounds."""
    full = [(sum(y1 - y0 for _, y0, y1 in w), len(w)) for w in data]
    out = {"sample": {e: stats.estimate(full, e) for e in ("patient_weighted", "seed_weighted")}}
    cc, a_vals, b_vals = [], {}, {}
    sub_cells = sub_missing = 0
    for s, world in enumerate(data):
        lost0, lost1 = mask["lost"][s]
        d = n = 0
        for i, (x, y0, y1) in enumerate(world):
            m0 = lost0 or mask["missing"][s][i][0]
            m1 = lost1 or mask["missing"][s][i][1]
            sub_cells += 2
            sub_missing += m0 + m1
            if not lost1:                                   # the subject is known under the agent
                a_vals[(s, i)] = None if m1 else float(y1)
            if not lost0:
                b_vals[(s, i)] = None if m0 else float(y0)
            if not m0 and not m1:
                d, n = d + (y1 - y0), n + 1
        if n:
            cc.append((float(d), n))
    out["missing_share"] = sub_missing / sub_cells
    out["lost_share"] = sum(l0 + l1 for l0, l1 in mask["lost"]) / (2 * len(data))
    out["lost_both"] = sum(1 for l0, l1 in mask["lost"] if l0 and l1)
    out["complete_seeds"] = len(cc)
    for e in ("patient_weighted", "seed_weighted"):
        if not cc:
            out[e] = {"est": None, "ci": None, "favours": False, "zero_width": False, "ci_reason": A_NO_ESTIMATE}
            continue
        est = stats.estimate(cc, e)
        drawn = stats.percentile_interval(cc, e, alpha, boot, seed=rep, batch=stats.BATCH)
        ci = list(drawn.interval) if drawn.interval is not None else None
        zero = bool(ci) and ci[0] == ci[1]
        # the report's rule, copied: also a positive spread between seeds - identical contrasts in every seed
        # give no preference, whatever the interval. Here the complete-case totals are the data (integer counts)
        varies = stats.spread(cc, e)["between_seed_spread"] == "positive"
        favours = bool(ci) and not zero and varies and len(cc) >= stats.FEW_SEEDS and (ci[0] > 0 or ci[1] < 0)
        out[e] = {"est": est, "ci": ci, "favours": favours, "zero_width": zero}
        if ci is None and drawn.reason:                     # why there is no interval, kept with the repetition
            out[e]["ci_reason"] = drawn.reason
    # bounds: patient-weighted only; unavailable when a world is lost under both agents
    out["bounds"] = None if out["lost_both"] else stats.bounds_from_values(a_vals, b_vals)
    return out


A_NO_ESTIMATE = "no complete estimate"          # 2A: no seed has a complete pair - nothing to estimate from


def a_settings(seed_counts=A_SEEDS) -> Dict[str, Dict]:
    out = {}
    for dgm in ("strong", "unequal"):
        for effect in ("null", "rr0.5"):
            for S in seed_counts:
                out[f"A-{dgm}-{effect}-S{S}-none"] = {"dgm": dgm, "effect": effect, "seeds": S,
                                                      "mechanism": "none", "q": 0.0}
                for mech in A_MECHANISMS:
                    for q in A_RATES:
                        out[f"A-{dgm}-{effect}-S{S}-{mech}-q{q:g}"] = {"dgm": dgm, "effect": effect, "seeds": S,
                                                                       "mechanism": mech, "q": q}
    return out


def _a_one(args) -> Dict:
    name, spec, rep, alpha, boot, phase = args
    data = a_full_data(random.Random(f"{phase}|{spec['dgm']}-{spec['effect']}-S{spec['seeds']}|data|{rep}"),
                       spec["dgm"], spec["effect"], spec["seeds"])
    mask = a_mask(random.Random(f"{phase}|{name}|mask|{rep}"), data, spec["mechanism"], spec["q"], spec["dgm"],
                  spec["effect"])
    return a_analyse(data, mask, alpha, boot, rep)


def run_ademp2a(reps: int = 5000, alpha: float = 0.05, bootstrap: int = 2000, workers: int = 1,
                phase: str = "final2a", only: Optional[List[str]] = None) -> Dict:
    settings = {k: v for k, v in a_settings().items() if only is None or k in only}
    jobs = [(name, spec, rep, alpha, bootstrap, phase) for name, spec in settings.items() for rep in range(reps)]
    t0 = time.perf_counter()
    if workers > 1:
        from multiprocessing import Pool
        with Pool(workers) as pool:
            res = pool.map(_a_one, jobs, chunksize=max(1, len(jobs) // (workers * 16)))
    else:
        res = [_a_one(j) for j in jobs]
    fs_limit = 0.05 + 3 * math.sqrt(0.05 * 0.95 / reps)
    rows = []
    for k, (name, spec) in enumerate(settings.items()):
        part = res[k * reps:(k + 1) * reps]
        for e in ("patient_weighted", "seed_weighted"):
            truth = A_TRUTH[(spec["dgm"], spec["effect"])][e]
            got = [r for r in part if r[e]["est"] is not None]
            ests = [r[e]["est"] for r in got]
            mean = sum(ests) / len(ests) if ests else None
            emp = (sum((x - mean) ** 2 for x in ests) / (len(ests) - 1)) ** 0.5 if len(ests) > 1 else None
            with_ci = [r for r in got if r[e]["ci"]]
            cover = [r[e]["ci"][0] <= truth <= r[e]["ci"][1] for r in with_ci]
            b = [r for r in part if r["bounds"] and r["bounds"]["subjects"]] if e == "patient_weighted" else []
            row = {
                "setting": name, "estimand": e, **spec, "reps": reps, "truth": truth,
                "missing_share": sum(r["missing_share"] for r in part) / reps,
                "lost_share": sum(r["lost_share"] for r in part) / reps,
                "no_estimate": reps - len(got), "complete_seeds": sum(r["complete_seeds"] for r in part) / reps,
                "bias": None if mean is None else mean - truth,
                "bias_mcse": None if emp is None else emp / math.sqrt(len(ests)),
                "displacement": sum(r[e]["est"] - r["sample"][e] for r in got) / len(got) if got else None,
                "empirical_se": emp,
                "rmse": math.sqrt(sum((x - truth) ** 2 for x in ests) / len(ests)) if ests else None,
                "coverage": sum(cover) / len(cover) if cover else None,
                "coverage_unconditional": sum(cover) / reps,
                # diagnostic, additive: how many intervals there were, and why the others are missing
                "intervals": len(with_ci),
                "interval_failure_reasons": _counted(r[e].get("ci_reason") or "not recorded" for r in part
                                                     if not r[e]["ci"]),
                "excludes_zero": sum(1 for r in with_ci if r[e]["ci"][0] > 0 or r[e]["ci"][1] < 0) / reps,
                "favours": sum(1 for r in part if r[e]["favours"]) / reps,
                "zero_width": sum(1 for r in part if r[e]["zero_width"]) / reps,
                "bounds_available": (len(b) / reps) if e == "patient_weighted" else None,
                "bounds_sample_containment": (sum(1 for r in b if r["bounds"]["lower"] - 1e-12 <= r["sample"][e]
                                                  <= r["bounds"]["upper"] + 1e-12) / len(b)) if b else None,
                "bounds_population_containment": (sum(1 for r in b if r["bounds"]["lower"] <= truth
                                                      <= r["bounds"]["upper"]) / len(b)) if b else None,
                "bounds_width": (sum(r["bounds"]["upper"] - r["bounds"]["lower"] for r in b) / len(b)) if b else None,
            }
            if spec["effect"] == "null":                      # amendment 3: per-repetition indicators, paired
                row["favours_by_rep"] = "".join("1" if r[e]["favours"] else "0" for r in part)
            row["bias_flag"] = (row["bias"] is not None and row["bias_mcse"] is not None
                                and abs(row["bias"]) > 4 * row["bias_mcse"] and abs(row["bias"]) > 0.01)
            rows.append(row)
    return {"phase": phase, "reps": reps, "bootstrap": bootstrap, "alpha": alpha, "false_superiority_limit": fs_limit,
            "runtime_s": round(time.perf_counter() - t0, 1), "rows": rows, "decision": decide_2a(rows, fs_limit)}


def _paired_excess(r: Dict, c: Dict) -> bool:
    """Amendment 3: mean(d) > 3 sd(d)/sqrt(n), d_r = F_m,r - F_c,r per shared repetition."""
    fm, fc = r.get("favours_by_rep"), c.get("favours_by_rep")
    if not fm or not fc or len(fm) != len(fc):
        raise ValueError(f"{r['setting']}: paired indicators missing or misaligned")
    d = [int(a) - int(b) for a, b in zip(fm, fc)]
    n = len(d)
    mean = sum(d) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in d) / (n - 1)) if n > 1 else 0.0
    return mean > 0 if sd == 0 else mean > 3 * sd / math.sqrt(n)


def decide_2a(rows: List[Dict], fs_limit: Optional[float] = None) -> Dict:
    """The decisions fixed in ademp2.md, module A (decision 4 as amended: against
    the absolute limit and the mechanism's own control)."""
    defects = [(r["setting"], r["bounds_sample_containment"]) for r in rows
               if r["bounds_sample_containment"] is not None and r["bounds_sample_containment"] < 1.0]
    bias = sorted({r["mechanism"] for r in rows if r["bias_flag"]})
    control = {(r["dgm"], r["effect"], r["seeds"], r["estimand"]): r for r in rows if r["mechanism"] == "none"}
    fs, baseline = set(), []
    for r in rows:
        if r.get("effect") != "null" or fs_limit is None:
            continue
        c = control.get((r["dgm"], r["effect"], r["seeds"], r["estimand"]))
        if r["mechanism"] == "none":
            r["false_superiority_flag"] = False
            if r["favours"] > fs_limit:
                baseline.append((r["setting"], r["estimand"], r["favours"]))
            continue
        r["false_superiority_flag"] = r["favours"] > fs_limit and (c is None or _paired_excess(r, c))
        if r["false_superiority_flag"]:
            fs.add(r["mechanism"])
    return {"sample_containment_defects": defects, "bias_warning_mechanisms": bias,
            "false_superiority_warning_mechanisms": sorted(fs), "baseline_false_superiority": baseline,
            "verdict": ("DEFECT: bounds failed to contain the sample estimand" if defects else
                        "bounds contained the sample estimand wherever available")}


def _decision4(res: Dict) -> str:
    """Decision 4 in the version the result was decided under - a saved result keeps its own rule."""
    d, limit = res["decision"], res["false_superiority_limit"]
    named = ", ".join(d["false_superiority_warning_mechanisms"]) or "none"
    if "baseline_false_superiority" not in d:
        rule = f"false superiority > {limit:.4f} under the null - the original rule, before amendments 2 and 3"
    elif any("favours_by_rep" in r for r in res["rows"]):
        rule = (f"false superiority > {limit:.4f} under the null and above the mechanism's own control, paired by "
                "repetition - amendment 3")
    else:
        rule = (f"false superiority > {limit:.4f} under the null and above the mechanism's own control, unpaired - "
                "amendment 2")
    return f"Decision 4 ({rule}): {named}."


def ademp2a_example(res: Dict) -> List[str]:
    """The worked example, from the result itself: the null, patient-weighted
    setting with the highest false superiority, against its own control."""
    null = [r for r in res["rows"] if r["effect"] == "null" and r["estimand"] == "patient_weighted"
            and r["mechanism"] != "none" and r.get("favours") is not None]
    if not null:
        return []
    r = max(null, key=lambda x: x["favours"])
    c = next((x for x in res["rows"] if x["mechanism"] == "none" and x["estimand"] == r["estimand"]
              and (x["dgm"], x["effect"], x["seeds"]) == (r["dgm"], r["effect"], r["seeds"])), None)
    f = lambda x, d=3: "-" if x is None else f"{x:.{d}f}"  # noqa: E731
    status = ("pilot - method development, not a finding of the benchmark" if str(res["phase"]).startswith("pilot")
              else "final run")
    rate = (f"q = {r['q']:g} in the affected (agent's) arm - {f(r['missing_share'])} of all outcomes missing"
            if r["mechanism"].endswith("_diff") else f"q = {r['q']:g} - {f(r['missing_share'])} of all outcomes missing")
    lines = ["### Worked example from these results", "",
             f"Setting {r['setting']} ({status}; {r['reps']} repetitions): no true difference (truth "
             f"{r['truth']:+.3f}), {r['seeds']} seeds, mechanism {r['mechanism']}, {rate}.", "",
             "| Measure | Result | Its control (no missing data) | Reading |", "|---|---|---|---|",
             f"| Bias | {f(r['bias'], 4)} | {f(c and c['bias'], 4)} | "
             + ("the complete-case estimate is pulled away from 0 - an apparent difference created by who goes "
                "missing |" if r.get("bias_flag") else "no material bias by the protocol's rule |"),
             f"| Coverage | {f(r['coverage'])} | {f(c and c['coverage'])} | how often the nominal 95 % interval contains "
             "the truth here |",
             f"| Interval excludes 0 | {f(r['excludes_zero'])} | {f(c and c['excludes_zero'])} | raw exclusion, before "
             "the decision rule |",
             f"| Production 'favours' | {f(r['favours'])} | {f(c and c['favours'])} | how often the report's rule "
             "declares a winner although there is none |", "",
             "These rates hold for this data-generating mechanism only; they are not general error rates.", ""]
    return lines


def ademp2a_report(res: Dict, educational: bool = False, identity: Optional[Dict] = None,
                   renderer: Optional[Dict] = None) -> str:
    f = lambda x, d=4: "-" if x is None else f"{x:.{d}f}"  # noqa: E731
    lines = [f"ADEMP 2 module A - phase {res['phase']}, {res['reps']} repetitions, {res['bootstrap']} resamples, "
             f"{res['runtime_s']} s", "",
             "| Setting | estimand | truth | missing | lost | no est. | bias (MCSE) | displ. | cov. | uncond. | "
             "excl. 0 | favours | bounds avail. | sample cont. | pop. cont. | width |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in res["rows"]:
        lines.append(f"| {r['setting']} | {r['estimand'][:7]} | {r['truth']:+.3f} | {f(r['missing_share'], 3)} | "
                     f"{f(r['lost_share'], 3)} | {r['no_estimate']} | {f(r['bias'])} ({f(r['bias_mcse'])}) | "
                     f"{f(r['displacement'])} | {f(r['coverage'], 3)} | {f(r['coverage_unconditional'], 3)} | "
                     f"{f(r['excludes_zero'], 3)} | {f(r['favours'], 3)} | {f(r['bounds_available'], 3)} | "
                     f"{f(r['bounds_sample_containment'], 3)} | {f(r['bounds_population_containment'], 3)} | "
                     f"{f(r['bounds_width'], 3)} |")
    d = res["decision"]
    lines += ["", f"Decision 1 (sample containment): {d['verdict']}.",
              f"Decision 3 (bias > 4 MCSE and > 0.01) - mechanism classes to name in the warnings: "
              f"{', '.join(d['bias_warning_mechanisms']) or 'none'}.",
              _decision4(res)]
    if "baseline_false_superiority" in d:
        lines.append("Controls (no missing data) above the limit - the baseline, not caused by missingness: " +
                     (", ".join(f"{s} {e} {p:.3f}" for s, e, p in d["baseline_false_superiority"]) or "none") + ".")
    low = [r for r in res["rows"] if r["bounds_available"] is not None and r["bounds_available"] < 0.5]
    lines += ["", "Bounds availability (patient-weighted) - settings where bounds were available in fewer than "
              "half the repetitions (a world lost under both agents leaves them unidentified):", ""]
    lines += ([f"- {r['setting']}: {r['bounds_available']:.3f}" for r in low] or ["- none"])
    lines += ["", "Missingness rates: q is the rate per arm; for the differential mechanisms (`*_diff`) q is the "
              "rate in the affected (agent's) arm only - about q/2 over both arms (column 'missing' / 'lost')."]
    identity = identity or res.get("engine")
    lines += _footer(identity, renderer, [(explain.ADEMP2, "Module A - informative missingness", "ADEMP 2 protocol, module A"),
                                          (explain.ADEMP2, "Amendments", "its amendments"),
                                          (explain.VALIDATION_CODE, None, "Benchmark implementation")],
                     phase_and_namespace=res.get("phase"), repetitions=res.get("reps"),
                     bootstrap_resamples=res.get("bootstrap"), alpha=res.get("alpha"),
                     independent_unit="the seed", estimands="patient-weighted and seed-weighted")
    if educational:
        lines += explain.interpretation(["pilot_final", "mechanisms", "missing", "seeds_vs_bias", "bounds",
                                         "containment", "favours_rule", "ademp_measures", "estimand_patient",
                                         "estimand_seed"], identity, ademp2a_example(res))
    return "\n".join(lines)


# ---------------------------------------------------------------- ADEMP 2, module B: continuous and count outcomes
# docs/validation/ademp2.md, module B - the equations, truths and decisions are fixed there; this implements them.

B_SEEDS = (10, 30, 100)
B_SHAPES = ("normal", "skewed", "heavy", "heterogeneous")
B_COUNTS = ("poisson", "overdispersed", "zero_inflated", "rare")
_E = math.e
_HET = (0.5 / math.sqrt(1.25), 1.5 / math.sqrt(1.25))


def _shape(rng: random.Random, shape: str, m_s: float) -> float:
    """The subject component's standardized shape: mean 0, variance 1."""
    z = rng.gauss(0.0, 1.0)
    if shape == "skewed":
        return (math.exp(z) - math.exp(0.5)) / math.sqrt((_E - 1) * _E)
    if shape == "heavy":
        chi2 = sum(rng.gauss(0.0, 1.0) ** 2 for _ in range(3))
        return z / math.sqrt(chi2 / 3) / math.sqrt(3)
    if shape == "heterogeneous":
        return z * m_s
    return z


def _cluster_size(rng: random.Random, clusters: str) -> int:
    return 10 if clusters == "equal" else (2 if rng.random() < 0.5 else 18)


def b_continuous(rng: random.Random, spec: Dict) -> List[List[float]]:
    """Per seed, the paired differences D = delta + kappa_s + c_s + d_si."""
    rho, var, shift = spec["rho"], spec["var"], spec["effect"] == "shift"
    out = []
    for _ in range(spec["seeds"]):
        n = _cluster_size(rng, spec["clusters"])
        c = rng.gauss(0.0, math.sqrt(rho * var))
        m_s = _HET[0] if rng.random() < 0.5 else _HET[1]
        kappa = (0.1 if n == 2 else -0.1) if (spec["clusters"] == "unequal" and shift) else 0.0
        sd = math.sqrt((1 - rho) * var)
        world = []
        for _ in range(n):
            if not shift:
                delta = 0.0
            elif spec["shape"] == "heterogeneous":
                delta = 0.3 * (1 + 0.8 * (2 * (rng.random() < 0.5) - 1))
            else:
                delta = 0.3
            world.append(delta + kappa + c + sd * _shape(rng, spec["shape"], m_s))
        out.append(world)
    return out


def _poisson(rng: random.Random, lam: float) -> int:
    """Poisson by inversion of its cumulative distribution (exact for any mean used here)."""
    u, k, p = rng.random(), 0, math.exp(-lam)
    c = p
    while u > c:
        k += 1
        p *= lam / k
        c += p
        if p == 0.0 and k > lam:                       # numerical tail - u is above every representable c
            break
    return k


def b_counts(rng: random.Random, spec: Dict) -> List[List[float]]:
    """Per seed, the paired count differences Y1 - Y0 with seed and shared subject frailties."""
    dist = spec["dist"]
    alpha = math.log(0.2) if dist == "rare" else math.log(2.0)
    rr = 0.7 if spec["effect"] == "shift" else 1.0
    out = []
    for _ in range(spec["seeds"]):
        n = _cluster_size(rng, spec["clusters"])
        u = rng.gauss(0.0, 0.5)
        world = []
        for _ in range(n):
            lam0 = math.exp(alpha + u + rng.gauss(0.0, 0.5))
            lam1 = lam0 * rr
            if dist == "zero_inflated" and rng.random() < 0.4:
                y0 = y1 = 0
            elif dist == "overdispersed":
                y0 = _poisson(rng, lam0 * rng.expovariate(1.0))
                y1 = _poisson(rng, lam1 * rng.expovariate(1.0))
            else:
                y0, y1 = _poisson(rng, lam0), _poisson(rng, lam1)
            world.append(float(y1 - y0))
        out.append(world)
    return out


def b_truth(spec: Dict) -> float:
    if spec["effect"] == "null":
        return 0.0
    if spec["kind"] == "continuous":
        if spec["clusters"] == "unequal":
            return 0.22 if spec["estimand"] == "patient_weighted" else 0.30
        return 0.3
    base = (0.2 if spec["dist"] == "rare" else 2.0) * math.exp(0.25) * (0.7 - 1.0)
    return base * (0.6 if spec["dist"] == "zero_inflated" else 1.0)


def b_settings(seed_counts=B_SEEDS) -> Dict[str, Dict]:
    out = {}

    def add(name, **spec):
        spec.setdefault("methods", METHODS)
        spec.setdefault("negative", False)
        spec["truth"] = b_truth(spec)
        out[name] = spec

    for S in seed_counts:
        for effect in ("null", "shift"):
            for shape in B_SHAPES:
                for clusters in ("equal", "unequal"):
                    for est in (("patient_weighted",) if clusters == "equal" else ("patient_weighted", "seed_weighted")):
                        add(f"B-cont-{shape}-{clusters}-{effect}-S{S}-{est[:4]}", kind="continuous", shape=shape,
                            clusters=clusters, effect=effect, seeds=S, rho=0.30, var=1.6, estimand=est)
            for rho, var, tag in ((0.05, 1.6, "rho0.05"), (0.70, 1.6, "rho0.70"), (0.30, 0.4, "var0.4")):
                add(f"B-cont-normal-equal-{effect}-S{S}-{tag}", kind="continuous", shape="normal", clusters="equal",
                    effect=effect, seeds=S, rho=rho, var=var, estimand="patient_weighted")
            for dist in B_COUNTS:
                for clusters in ("equal", "unequal"):
                    for est in (("patient_weighted",) if clusters == "equal" else ("patient_weighted", "seed_weighted")):
                        add(f"B-count-{dist}-{clusters}-{effect}-S{S}-{est[:4]}", kind="count", dist=dist,
                            clusters=clusters, effect=effect, seeds=S, estimand=est)
        add(f"B-NC-subject-bootstrap-S{S}", kind="continuous", shape="normal", clusters="equal", effect="shift",
            seeds=S, rho=0.70, var=1.6, estimand="patient_weighted", methods=("percentile",), negative=True,
            patients_as_clusters=True)
    return out


def _b_one(args) -> Dict:
    name, spec, rep, alpha, boot, phase = args
    rng = random.Random(f"{phase}|{name}|data|{rep}")
    data = b_continuous(rng, spec) if spec["kind"] == "continuous" else b_counts(rng, spec)
    clusters = ([(d, 1) for ds in data for d in ds] if spec.get("patients_as_clusters")
                else [(sum(ds), len(ds)) for ds in data])
    return _intervals(clusters, spec, alpha, boot, rep)


def _b_regime(spec: Dict) -> Dict:
    group = ("count_rare" if spec.get("dist") == "rare" else "count") if spec["kind"] == "count" else "continuous"
    return {"outcome_kind": spec["kind"], "group": group, "shape": spec.get("shape") or spec.get("dist"),
            "clusters": spec["clusters"], "effect": spec["effect"], "rho": spec.get("rho"), "var": spec.get("var")}


def run_ademp2b(reps: int = 5000, alpha: float = 0.05, bootstrap: int = 2000, workers: int = 1,
                phase: str = "final2b", only: Optional[List[str]] = None) -> Dict:
    settings = {k: v for k, v in b_settings().items() if only is None or k in only}
    jobs = [(name, spec, rep, alpha, bootstrap, phase) for name, spec in settings.items() for rep in range(reps)]
    t0 = time.perf_counter()
    if workers > 1:
        from multiprocessing import Pool
        with Pool(workers) as pool:
            res = pool.map(_b_one, jobs, chunksize=max(1, len(jobs) // (workers * 16)))
    else:
        res = [_b_one(j) for j in jobs]
    threshold = _threshold(alpha, reps)
    rows = []
    for k, (name, spec) in enumerate(settings.items()):
        rows += _method_rows(name, spec, res[k * reps:(k + 1) * reps], reps, threshold, _b_regime(spec))
    return {"phase": phase, "reps": reps, "bootstrap": bootstrap, "alpha": alpha, "threshold": threshold,
            "runtime_s": round(time.perf_counter() - t0, 1), "rows": rows, "decision": decide_2b(rows, reps)}


def decide_2b(rows: List[Dict], reps: int) -> Dict:
    """The decisions fixed in ademp2.md, module B."""
    real = [r for r in rows if not r["negative_control"]]
    pct = [r for r in real if r["method"] == "percentile"]
    validated = {}
    for group in ("continuous", "count", "count_rare"):
        g = [r for r in pct if r["group"] == group]
        if not g:
            continue
        validated[group] = next((S for S in (30, 100) if all(r["adequate"] for r in g if r["seeds"] == S)
                                 and any(r["seeds"] == S for r in g)), None)
    inadequate = [{"setting": r["setting"], "seeds": r["seeds"], "coverage": r["coverage"],
                   **{k: r[k] for k in ("group", "shape", "clusters", "estimand", "rho", "var", "effect")}}
                  for r in pct if not r["adequate"]]
    replacement = {}
    for kind in ("continuous", "count"):
        sub = [r for r in real if r["outcome_kind"] == kind]
        if sub:
            replacement[kind] = decide(sub)
    nc = [r for r in rows if r["negative_control"]]
    nc_ok = bool(nc) and all(r["coverage"] is not None and not r["adequate"] for r in nc)
    band = 3 * math.sqrt(0.05 * 0.95 / reps) + 0.01
    type1 = [{"setting": r["setting"], "method": r["method"], "rejection": r["rejection"]} for r in real
             if r["effect"] == "null" and r["rejection"] is not None and abs(r["rejection"] - 0.05) > band]
    return {"validated_seeds": validated, "percentile_inadequate": inadequate, "replacement": replacement,
            "negative_control_detected": nc_ok, "type1_outside_band": type1, "type1_band": band,
            "verdict": ("DEFECT: the negative control was not detected" if not nc_ok else
                        "; ".join(f"{g}: validated from S = {S}" if S else f"{g}: not validated at S <= 100"
                                  for g, S in validated.items()))}


def ademp2b_report(res: Dict, educational: bool = False, identity: Optional[Dict] = None,
                   renderer: Optional[Dict] = None) -> str:
    f = lambda x, d=4: "-" if x is None else f"{x:.{d}f}"  # noqa: E731
    lines = [f"ADEMP 2 module B - phase {res['phase']}, {res['reps']} repetitions, {res['bootstrap']} resamples, "
             f"adequate: coverage >= {res['threshold']:.4f}", "",
             "| Setting | method | truth | bias (MCSE) | emp. SE | RMSE | coverage (MCSE) | uncond. | width | "
             "rejects 0 | degenerate | fail | adequate |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in res["rows"]:
        lines.append(f"| {r['setting']}{' (negative control)' if r['negative_control'] else ''} | {r['method']} | "
                     f"{r['truth']:+.4f} | {f(r['bias'])} ({f(r['bias_mcse'])}) | {f(r['empirical_se'])} | "
                     f"{f(r['rmse'])} | {f(r['coverage'])} ({f(r['coverage_mcse'])}) | "
                     f"{f(r['coverage_unconditional'])} | {f(r['mean_width'])} | {f(r['rejection'], 3)} | "
                     f"{f(r['degenerate'], 3)} | {r['failures']} | {'yes' if r['adequate'] else 'NO'} |")
    lines += _summary_reason_lines(res["rows"])
    d = res["decision"]
    lines += ["", f"Decision 1 (validated conditions, percentile adequate in every setting of the group): {d['verdict']}."]
    lines += ["", "Decision 2 - settings where the percentile interval is not adequate:", ""]
    lines += [f"- {x['setting']}: coverage {f(x['coverage'])}" for x in d["percentile_inadequate"]] or ["- none"]
    lines += ["", "Decision 3 - the ADEMP 1 replacement rule per outcome kind (reported, no default changes):"]
    lines += [f"- {k}: {v['verdict']}" for k, v in d["replacement"].items()]
    lines += ["", f"Decision 4 - negative control (subject bootstrap) detected at every S: "
                  f"{'yes' if d['negative_control_detected'] else 'NO - a defect'}.",
              f"Decision 5 - type I error outside 0.05 +- {d['type1_band']:.4f}: "
              + (", ".join(f"{x['setting']} {x['method']} {x['rejection']:.3f}" for x in d["type1_outside_band"])
                 or "none") + "."]
    identity = identity or res.get("engine")
    lines += _footer(identity, renderer, [(explain.ADEMP2, "Module B - continuous and count outcomes",
                                           "ADEMP 2 protocol, module B"),
                                          (explain.VALIDATION_CODE, None, "Benchmark implementation")],
                     phase_and_namespace=res.get("phase"), repetitions=res.get("reps"),
                     bootstrap_resamples=res.get("bootstrap"), alpha=res.get("alpha"),
                     independent_unit="the seed", estimands="patient-weighted and seed-weighted")
    if educational:
        lines += explain.interpretation(["ademp_measures", "pilot_final", "outcome_shapes", "paired_seeds",
                                         "estimand_patient", "estimand_seed", "bootstrap_interval", "degenerate"],
                                        identity)
    return "\n".join(lines)


# ---------------------------------------------------------------- ADEMP 2, module C: studentized and wild cluster bootstrap
# docs/validation/ademp2.md, module C - the algorithms are fixed there; investigation only, not production.

C_SEEDS = (10, 30)
C_METHODS = ("percentile", "studentized", "wild_rademacher", "wild_webb")
WEBB = (-math.sqrt(1.5), -1.0, -math.sqrt(0.5), math.sqrt(0.5), 1.0, math.sqrt(1.5))
RADEMACHER = (-1.0, 1.0)


def _score_ab(clusters, estimand: str) -> Tuple[List[float], List[float]]:
    """U_s(theta) = a_s - theta b_s."""
    if estimand == "seed_weighted":
        return [d / n for d, n in clusters], [1.0] * len(clusters)
    nbar = sum(n for _, n in clusters) / len(clusters)
    return [d / nbar for d, _ in clusters], [n / nbar for _, n in clusters]


def lin_se(clusters, estimand: str, theta: float) -> float:
    """sd_s(U_s(theta)) / sqrt(S), divisor S - 1 - stats.t_interval's SE."""
    a, b = _score_ab(clusters, estimand)
    u = [x - theta * y for x, y in zip(a, b)]
    k = len(u)
    m = sum(u) / k
    return (sum((x - m) ** 2 for x in u) / (k - 1)) ** 0.5 / k ** 0.5


def studentized_interval(clusters, estimand: str, alpha: float, reps: int = 2000,
                         rng_seed: int = 0) -> Tuple[Optional[List[float]], Optional[str]]:
    """Bootstrap-t over whole seeds (ademp2.md, module C, method 2): (interval, failure reason)."""
    clusters = [c for c in clusters if c[1] > 0]
    k = len(clusters)
    if k < 2:
        return None, "fewer than two seeds"
    theta = stats.estimate(clusters, estimand)
    se = lin_se(clusters, estimand, theta)
    if se == 0:
        return None, "se 0"
    rng, idx, ts, failed = random.Random(rng_seed), range(k), [], 0
    for _ in range(reps):
        sample = [clusters[i] for i in rng.choices(idx, k=k)]
        th = stats.estimate(sample, estimand)
        s_b = lin_se(sample, estimand, th)
        if s_b == 0:
            failed += 1
            continue
        ts.append((th - theta) / s_b)
    if failed > 0.01 * reps:
        return None, "failed replicates"
    ts.sort()
    return [theta - stats.quantile(ts, 1 - alpha / 2) * se, theta - stats.quantile(ts, alpha / 2) * se], None


def _tstat(total: float, squares: float, k: int) -> Optional[float]:
    """mean / (sd / sqrt(k)) from the sum and the sum of squares; None when the sd is 0."""
    mean = total / k
    var = (squares - k * mean * mean) / (k - 1)
    scale = max(abs(squares), 1e-300)
    if var <= 1e-12 * scale:
        return None
    return mean / math.sqrt(var / k)


def wild_interval(clusters, estimand: str, alpha: float, weights=WEBB, reps: int = 999,
                  rng_seed: int = 0) -> Tuple[Optional[List[float]], Optional[str], bool]:
    """The wild cluster score test with the null imposed, inverted (ademp2.md,
    module C, methods 3-4): (interval, failure reason, disconnected)."""
    clusters = [c for c in clusters if c[1] > 0]
    k = len(clusters)
    if k < 2:
        return None, "fewer than two seeds", False
    theta = stats.estimate(clusters, estimand)
    se = lin_se(clusters, estimand, theta)
    if se == 0:
        return None, "se 0", False
    a, b = _score_ab(clusters, estimand)
    sa, sb = sum(a), sum(b)
    saa, sab, sbb = sum(x * x for x in a), sum(x * y for x, y in zip(a, b)), sum(y * y for y in b)
    rng = random.Random(rng_seed)
    pre = []
    for _ in range(reps):
        w = [rng.choice(weights) for _ in range(k)]
        pre.append((sum(wi * x for wi, x in zip(w, a)), sum(wi * y for wi, y in zip(w, b)),
                    sum(wi * wi * x * x for wi, x in zip(w, a)), sum(wi * wi * x * y for wi, x, y in zip(w, a, b)),
                    sum(wi * wi * y * y for wi, y in zip(w, b))))

    def p(theta0: float) -> float:
        m = sa - theta0 * sb
        t = _tstat(m, saa - 2 * theta0 * sab + theta0 * theta0 * sbb, k)
        if t is None:
            return 1.0 if abs(m) <= 1e-12 * (abs(sa) + abs(theta0 * sb) + 1e-300) else 0.0
        at, count = abs(t), 0
        for A, B_, C, E, F in pre:
            mb = A - theta0 * B_
            tb = _tstat(mb, C - 2 * theta0 * E + theta0 * theta0 * F, k)
            if tb is None:
                tb = 0.0 if mb == 0 else math.inf
            if abs(tb) >= at:
                count += 1
        return (1 + count) / (reps + 1)

    grid = [theta + se * (-6 + 12 * j / 24) for j in range(25)]
    accepted = [p(g) > alpha for g in grid]
    if accepted[0] or accepted[-1]:
        return None, "unbounded", False
    acc = [j for j, ok in enumerate(accepted) if ok]
    if not acc:
        return None, "empty", False
    disconnected = acc != list(range(acc[0], acc[-1] + 1))

    def edge(inside: float, outside: float) -> float:
        for _ in range(40):
            if abs(outside - inside) < 1e-4 * se:
                break
            mid = (inside + outside) / 2
            if p(mid) > alpha:
                inside = mid
            else:
                outside = mid
        return (inside + outside) / 2

    return [edge(grid[acc[0]], grid[acc[0] - 1]), edge(grid[acc[-1]], grid[acc[-1] + 1])], None, disconnected


def c_settings(seed_counts=C_SEEDS) -> Dict[str, Dict]:
    out = {}
    for S in seed_counts:
        for between in ("none", "strong"):
            for rate in ("common", "rare"):
                for effect in ("null", "rr0.5"):
                    out[f"C-bin-fixed-{between}-{rate}-{effect}-S{S}"] = {
                        "kind": "binary", "gen": "fixed", "between": between, "rate": rate, "effect": effect,
                        "seeds": S, "estimand": "patient_weighted", "truth": truth_fixed(rate, effect)}
        for effect in ("null", "rr0.5"):
            for est in ("patient_weighted", "seed_weighted"):
                out[f"C-bin-unequal-{effect}-S{S}-{est[:4]}"] = {
                    "kind": "binary", "gen": "unequal", "effect": effect, "seeds": S, "estimand": est,
                    "truth": truth_unequal(effect, est)}
        for shape in ("skewed", "heavy"):
            for clusters in ("equal", "unequal"):
                for est in (("patient_weighted",) if clusters == "equal" else ("patient_weighted", "seed_weighted")):
                    for effect in ("null", "shift"):
                        spec = {"kind": "continuous", "shape": shape, "clusters": clusters, "effect": effect,
                                "seeds": S, "rho": 0.30, "var": 1.6, "estimand": est}
                        spec["truth"] = b_truth(spec)
                        out[f"C-cont-{shape}-{clusters}-{effect}-S{S}-{est[:4]}"] = spec
        for dist in ("overdispersed", "rare"):
            for clusters in ("equal", "unequal"):
                for effect in ("null", "shift"):
                    spec = {"kind": "count", "dist": dist, "clusters": clusters, "effect": effect, "seeds": S,
                            "estimand": "patient_weighted"}
                    spec["truth"] = b_truth(spec)
                    out[f"C-count-{dist}-{clusters}-{effect}-S{S}"] = spec
    for spec in out.values():
        spec.update(methods=C_METHODS, negative=False)
    return out


def _c_one(args) -> Dict:
    name, spec, rep, alpha, boot, phase = args
    rng = random.Random(f"{phase}|{name}|data|{rep}")
    if spec["kind"] == "binary":
        data = (gen_fixed(rng, spec["seeds"], spec["between"], spec["rate"], spec["effect"]) if spec["gen"] == "fixed"
                else gen_unequal(rng, spec["seeds"], spec["effect"]))
    elif spec["kind"] == "continuous":
        data = b_continuous(rng, spec)
    else:
        data = b_counts(rng, spec)
    clusters = [(sum(ds), len(ds)) for ds in data]
    est = stats.estimate(clusters, spec["estimand"])
    res = {"est": est, "ci": {}, "se": {}, "degenerate": {}, "reason": {}, "disconnected": {}}
    drawn = stats.percentile_interval(clusters, spec["estimand"], alpha, boot, seed=rep, batch=stats.BATCH)
    res["ci"]["percentile"] = list(drawn.interval) if drawn.interval is not None else None
    res["degenerate"]["percentile"] = drawn.degenerate
    if drawn.interval is None and drawn.reason:
        res["reason"]["percentile"] = drawn.reason
    ci, why = studentized_interval(clusters, spec["estimand"], alpha, boot, rep)
    res["ci"]["studentized"], res["reason"]["studentized"] = ci, why
    for m, w in (("wild_rademacher", RADEMACHER), ("wild_webb", WEBB)):
        ci, why, disc = wild_interval(clusters, spec["estimand"], alpha, w, 999, rep)
        res["ci"][m], res["reason"][m], res["disconnected"][m] = ci, why, disc
    return res


def _kind_regime(spec: Dict) -> Dict:
    return {"outcome_kind": spec["kind"], "effect": spec["effect"]}


def run_ademp2c(reps: int = 5000, alpha: float = 0.05, bootstrap: int = 2000, workers: int = 1,
                phase: str = "final2c", only: Optional[List[str]] = None) -> Dict:
    settings = {k: v for k, v in c_settings().items() if only is None or k in only}
    jobs = [(name, spec, rep, alpha, bootstrap, phase) for name, spec in settings.items() for rep in range(reps)]
    t0 = time.perf_counter()
    if workers > 1:
        from multiprocessing import Pool
        with Pool(workers) as pool:
            res = pool.map(_c_one, jobs, chunksize=max(1, len(jobs) // (workers * 16)))
    else:
        res = [_c_one(j) for j in jobs]
    threshold = _threshold(alpha, reps)
    rows = []
    for k, (name, spec) in enumerate(settings.items()):
        part = res[k * reps:(k + 1) * reps]
        for row in _method_rows(name, spec, part, reps, threshold, _kind_regime(spec)):
            m = row["method"]
            reasons: Dict[str, int] = {}
            for r in part:
                why = r["reason"].get(m)
                if why:
                    reasons[why] = reasons.get(why, 0) + 1
            row["failure_reasons"] = reasons
            row["disconnected"] = sum(1 for r in part if r["disconnected"].get(m)) / reps
            if row["failures"] > 0.01 * reps:                         # decision 3
                row["adequate"] = False
            rows.append(row)
    return {"module": "2c", "phase": phase, "reps": reps, "bootstrap": bootstrap, "alpha": alpha,
            "threshold": threshold, "runtime_s": round(time.perf_counter() - t0, 1), "rows": rows,
            "decision": decide_2c(rows)}


def decide_2c(rows: List[Dict]) -> Dict:
    out = {"replacement": {}, "small_seeds": None}
    for kind in ("binary", "continuous", "count"):
        sub = [r for r in rows if r["outcome_kind"] == kind]
        if not sub:
            continue
        by = {}
        for r in sub:
            if r["seeds"] >= 30:
                by.setdefault(r["setting"], {})[r["method"]] = r
        weak = sorted(s for s, m in by.items() if not m["percentile"]["adequate"])
        alts = {}
        for alt in ("studentized", "wild_rademacher", "wild_webb"):
            fixes = [s for s in weak if by[s][alt]["adequate"]]
            worse = sorted(s for s, m in by.items() if m[alt]["coverage"] is not None
                           and m["percentile"]["coverage"] is not None
                           and m[alt]["coverage"] < m["percentile"]["coverage"] - 0.01)
            alts[alt] = {"adequate_where_percentile_is_not": len(fixes), "of": len(weak),
                         "more_than_1_point_worse_in": worse,
                         "qualifies": bool(weak) and len(fixes) >= 2 / 3 * len(weak) and not worse}
        q = [a for a, v in alts.items() if v["qualifies"]]
        out["replacement"][kind] = {"percentile_inadequate": weak, "alternatives": alts,
                                    "verdict": (f"{', '.join(q)} would qualify - a proposal, no default changes" if q
                                                else "no alternative qualifies; the percentile interval stays")}
    small = [r for r in rows if r["seeds"] == 10]
    below = {m: sum(1 for r in small if r["method"] == m and not r["adequate"]) for m in ("wild_rademacher", "wild_webb")}
    if small:
        named = "wild_rademacher" if below["wild_rademacher"] < below["wild_webb"] else "wild_webb"
        out["small_seeds"] = {"below_threshold_at_S10": below, "named": named}
    out["verdict"] = "; ".join(f"{k}: {v['verdict']}" for k, v in out["replacement"].items())
    return out


def ademp2c_report(res: Dict, educational: bool = False, identity: Optional[Dict] = None,
                   renderer: Optional[Dict] = None) -> str:
    f = lambda x, d=4: "-" if x is None else f"{x:.{d}f}"  # noqa: E731
    lines = [f"ADEMP 2 module C - phase {res['phase']}, {res['reps']} repetitions, {res['bootstrap']} resamples "
             f"(wild: 999 draws), adequate: coverage >= {res['threshold']:.4f} and failures <= 1 %", "",
             "| Setting | method | truth | bias (MCSE) | coverage (MCSE) | uncond. | width | rejects 0 | fail | "
             "reasons | disconnected | adequate |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in res["rows"]:
        reasons = ", ".join(f"{k} {v}" for k, v in sorted(r["failure_reasons"].items())) or "-"
        lines.append(f"| {r['setting']} | {r['method']} | {r['truth']:+.4f} | {f(r['bias'])} ({f(r['bias_mcse'])}) | "
                     f"{f(r['coverage'])} ({f(r['coverage_mcse'])}) | {f(r['coverage_unconditional'])} | "
                     f"{f(r['mean_width'])} | {f(r['rejection'], 3)} | {r['failures']} | {reasons} | "
                     f"{f(r['disconnected'], 3)} | {'yes' if r['adequate'] else 'NO'} |")
    lines += _summary_reason_lines(res["rows"])
    d = res["decision"]
    lines += ["", "Decision 1 - the ADEMP 1 replacement rule per outcome kind (S >= 30):"]
    for k, v in d["replacement"].items():
        alts = "; ".join(f"{a} adequate in {x['adequate_where_percentile_is_not']} of {x['of']}"
                         + (f", >1 point worse in {len(x['more_than_1_point_worse_in'])}" if x["more_than_1_point_worse_in"] else "")
                         for a, x in v["alternatives"].items())
        lines.append(f"- {k}: {v['verdict']} ({alts}).")
    if d.get("small_seeds"):
        sm = d["small_seeds"]
        lines += ["", f"Decision 2 - Rademacher against Webb at S = 10: settings below the threshold "
                      f"{sm['below_threshold_at_S10']}; named: {sm['named']}."]
    lines += ["", "Decision 3: a method with failures above 1 % of repetitions is inadequate in that setting "
                  "(applied in the table)."]
    identity = identity or res.get("engine")
    lines += _footer(identity, renderer, [(explain.ADEMP2, "Module C - studentized and wild cluster bootstrap",
                                           "ADEMP 2 protocol, module C"),
                                          (explain.VALIDATION_CODE, None, "Benchmark implementation")],
                     phase_and_namespace=res.get("phase"), repetitions=res.get("reps"),
                     bootstrap_resamples=res.get("bootstrap"), alpha=res.get("alpha"), independent_unit="the seed")
    if educational:
        lines += explain.interpretation(["ademp_measures", "pilot_final", "alternative_intervals", "paired_seeds",
                                         "bootstrap_interval"], identity)
    return "\n".join(lines)


# ---------------------------------------------------------------- ADEMP 2, module D: multiplicity

D_METHODS = ("bonferroni", "unadjusted")


def _chol3(r: float) -> List[List[float]]:
    """Cholesky factor of the 3 x 3 equicorrelation matrix R(r)."""
    m = [[1.0 if i == j else r for j in range(3)] for i in range(3)]
    L = [[0.0] * 3 for _ in range(3)]
    for i in range(3):
        for j in range(i + 1):
            v = m[i][j] - sum(L[i][k] * L[j][k] for k in range(j))
            L[i][j] = math.sqrt(v) if i == j else v / L[j][j]
    return L


def _mvn3(rng: random.Random, L, sd: float) -> List[float]:
    z = [rng.gauss(0.0, 1.0) for _ in range(3)]
    return [sd * sum(L[i][k] * z[k] for k in range(i + 1)) for i in range(3)]


def d_data(rng: random.Random, spec: Dict) -> List[List[List[Optional[float]]]]:
    """Per seed, per subject, the three contrasts' differences (None = missing)."""
    L = _chol3(spec["r"])
    delta = (0.0, 0.0, 0.3) if spec["pattern"] == "partial" else (0.0, 0.0, 0.0)
    out = []
    for _ in range(spec["seeds"]):
        n = _cluster_size(rng, spec["clusters"])
        c = _mvn3(rng, L, math.sqrt(0.30 * 1.6))
        world = []
        for _ in range(n):
            d = _mvn3(rng, L, math.sqrt(0.70 * 1.6))
            row = [delta[j] + c[j] + d[j] for j in range(3)]
            if spec["missing"]:
                row = [None if rng.random() < 0.10 else x for x in row]
            world.append(row)
        out.append(world)
    return out


def d_settings(seed_counts=(30, 100)) -> Dict[str, Dict]:
    out = {}
    for S in seed_counts:
        for clusters in ("equal", "unequal"):
            for pattern in ("global", "partial"):
                for r in (0.5, 0.1, -0.4):
                    out[f"D-{pattern}-r{r:g}-{clusters}-S{S}"] = {"pattern": pattern, "r": r, "clusters": clusters,
                                                                  "seeds": S, "missing": False}
                out[f"D-{pattern}-r0.5-{clusters}-S{S}-missing"] = {"pattern": pattern, "r": 0.5,
                                                                     "clusters": clusters, "seeds": S, "missing": True}
    return out


D_NO_DATA = "no data"                         # 2D: a contrast without any value in any seed


def _d_one(args) -> Dict:
    name, spec, rep, alpha, boot, phase = args
    data = d_data(random.Random(f"{phase}|{name}|data|{rep}"), spec)
    truth = (0.0, 0.0, 0.3) if spec["pattern"] == "partial" else (0.0, 0.0, 0.0)
    out = {m: {"reject": [], "cover": [], "fail": [], "reason": []} for m in D_METHODS}
    for j in range(3):
        clusters = []
        for world in data:
            vals = [row[j] for row in world if row[j] is not None]
            if vals:
                clusters.append((sum(vals), len(vals)))
        # the adjusted level first; the unadjusted level is read from the same resamples by reuse - zero new
        # draws - where the first call drew any. A result is reused for its own contrast only: the same
        # clusters in the same order, estimand, resamples, batch and seed; only the level differs
        first = (stats.percentile_interval(clusters, "patient_weighted", alpha / 3, boot, seed=rep, batch=stats.BATCH)
                 if clusters else None)
        second = (stats.percentile_interval(clusters, "patient_weighted", alpha, boot, seed=rep, batch=stats.BATCH,
                                            reuse=first)
                  if first is not None and first.raw is not None else first)
        for m, drawn in (("bonferroni", first), ("unadjusted", second)):     # the family stays 3
            if drawn is None or drawn.interval is None:
                out[m]["reject"].append(False)
                out[m]["cover"].append(False)
                out[m]["fail"].append(True)
                out[m]["reason"].append(D_NO_DATA if drawn is None else drawn.reason or "not recorded")
                continue
            out[m]["reason"].append(None)
            lo, hi = drawn.interval
            out[m]["reject"].append(lo > 0 or hi < 0)
            out[m]["cover"].append(lo <= truth[j] <= hi)
            out[m]["fail"].append(False)
    return out


def run_ademp2d(reps: int = 5000, alpha: float = 0.05, bootstrap: int = 2000, workers: int = 1,
                phase: str = "final2d", only: Optional[List[str]] = None) -> Dict:
    settings = {k: v for k, v in d_settings().items() if only is None or k in only}
    jobs = [(name, spec, rep, alpha, bootstrap, phase) for name, spec in settings.items() for rep in range(reps)]
    t0 = time.perf_counter()
    if workers > 1:
        from multiprocessing import Pool
        with Pool(workers) as pool:
            res = pool.map(_d_one, jobs, chunksize=max(1, len(jobs) // (workers * 16)))
    else:
        res = [_d_one(j) for j in jobs]
    limit = alpha + 3 * math.sqrt(alpha * (1 - alpha) / reps)
    threshold = _threshold(alpha, reps)
    rows = []
    for k, (name, spec) in enumerate(settings.items()):
        part = res[k * reps:(k + 1) * reps]
        nulls = [0, 1, 2] if spec["pattern"] == "global" else [0, 1]
        for m in D_METHODS:
            fwer = sum(1 for r in part if any(r[m]["reject"][j] for j in nulls)) / reps
            simult = sum(1 for r in part if all(r[m]["cover"])) / reps
            row = {"setting": name, "method": m, **spec, "reps": reps, "fwer": fwer,
                   "fwer_mcse": math.sqrt(fwer * (1 - fwer) / reps), "simultaneous_coverage": simult,
                   "coverage": [sum(1 for r in part if r[m]["cover"][j]) / reps for j in range(3)],
                   "power": (sum(1 for r in part if r[m]["reject"][2]) / reps) if spec["pattern"] == "partial" else None,
                   "failures": sum(sum(r[m]["fail"]) for r in part),
                   # diagnostic, additive: the failures above by reason (results saved before have none)
                   "failure_reasons": _counted(why for r in part for why in r[m].get("reason", []) if why),
                   "fwer_ok": fwer <= limit, "simultaneous_adequate": simult >= threshold}
            rows.append(row)
    return {"module": "2d", "phase": phase, "reps": reps, "bootstrap": bootstrap, "alpha": alpha,
            "fwer_limit": limit, "threshold": threshold, "runtime_s": round(time.perf_counter() - t0, 1),
            "rows": rows, "decision": decide_2d(rows, limit)}


def decide_2d(rows: List[Dict], limit: float) -> Dict:
    bonf = [r for r in rows if r["method"] == "bonferroni"]
    above = [(r["setting"], r["fwer"]) for r in bonf if r["fwer"] > limit]
    nc = [r for r in rows if r["method"] == "unadjusted" and r["pattern"] == "global" and r["r"] == 0.1]
    nc_ok = bool(nc) and all(r["fwer"] > limit for r in nc)
    low = [(r["setting"], r["simultaneous_coverage"]) for r in bonf if not r["simultaneous_adequate"]]
    return {"bonferroni_above_limit": above, "negative_control_detected": nc_ok,
            "simultaneous_coverage_below_threshold": low,
            "verdict": ("DEFECT: the unadjusted negative control was not detected" if not nc_ok else
                        "Bonferroni stays (FWER within the limit everywhere)" if not above else
                        f"Bonferroni above the limit in {len(above)} settings - a remedy to propose")}


def ademp2d_report(res: Dict, educational: bool = False, identity: Optional[Dict] = None,
                   renderer: Optional[Dict] = None) -> str:
    f = lambda x, d=4: "-" if x is None else f"{x:.{d}f}"  # noqa: E731
    lines = [f"ADEMP 2 module D - phase {res['phase']}, {res['reps']} repetitions, {res['bootstrap']} resamples; "
             f"FWER limit {res['fwer_limit']:.4f}", "",
             "| Setting | method | FWER (MCSE) | simultaneous coverage | coverage per contrast | power | failures |",
             "|---|---|---|---|---|---|---|"]
    for r in res["rows"]:
        lines.append(f"| {r['setting']} | {r['method']} | {f(r['fwer'])} ({f(r['fwer_mcse'])}) | "
                     f"{f(r['simultaneous_coverage'])} | {', '.join(f(c, 3) for c in r['coverage'])} | "
                     f"{f(r['power'], 3)} | {r['failures']} |")
    d = res["decision"]
    lines += ["", f"Decision 1: {d['verdict']}." + ("" if not d["bonferroni_above_limit"] else " Above: " + ", ".join(
                  f"{s} {x:.4f}" for s, x in d["bonferroni_above_limit"])),
              f"Decision 2 - the unadjusted negative control exceeds the limit (global null, r = 0.1): "
              f"{'yes' if d['negative_control_detected'] else 'NO - a defect'}.",
              "Decision 3 - simultaneous coverage below the adequacy threshold: "
              + (", ".join(f"{s} {x:.4f}" for s, x in d["simultaneous_coverage_below_threshold"]) or "none") + ".",
              "Decision 4: Holm deferred."]
    identity = identity or res.get("engine")
    lines += _footer(identity, renderer, [(explain.ADEMP2, "Module D - multiplicity", "ADEMP 2 protocol, module D"),
                                          (explain.VALIDATION_CODE, None, "Benchmark implementation")],
                     phase_and_namespace=res.get("phase"), repetitions=res.get("reps"),
                     bootstrap_resamples=res.get("bootstrap"), alpha=res.get("alpha"), independent_unit="the seed")
    if educational:
        lines += explain.interpretation(["ademp_measures", "pilot_final", "multiplicity", "paired_seeds"], identity)
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Monte Carlo validation of Planspiel's paired statistics.")
    parser.add_argument("--setting", action="append", default=None, choices=sorted(SETTINGS))
    parser.add_argument("--ademp", action="store_true", help="the extended benchmark (docs/validation/ademp.md)")
    parser.add_argument("--educational", action="store_true",
                        help="add 'How to interpret this report' to the markdown report (same numbers)")
    parser.add_argument("--ademp2c", action="store_true",
                        help="ADEMP 2 module C, studentized and wild cluster bootstrap (docs/validation/ademp2.md)")
    parser.add_argument("--ademp2d", action="store_true",
                        help="ADEMP 2 module D, multiplicity (docs/validation/ademp2.md)")
    parser.add_argument("--ademp2b", action="store_true",
                        help="ADEMP 2 module B, continuous and count outcomes (docs/validation/ademp2.md)")
    parser.add_argument("--ademp2a", action="store_true",
                        help="ADEMP 2 module A, informative missingness (docs/validation/ademp2.md)")
    parser.add_argument("--phase", default="final", choices=["pilot", "final", "pilot2a", "final2a", "pilot2b",
                                                             "final2b", "pilot2c", "final2c", "pilot2d", "final2d"],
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
    for flag, letter, run_fn, report_fn, ok in (
            (args.ademp2c, "c", run_ademp2c, ademp2c_report, lambda r: True),
            (args.ademp2d, "d", run_ademp2d, ademp2d_report, lambda r: r["decision"]["negative_control_detected"])):
        if flag:
            phase = {"pilot": f"pilot2{letter}", "final": f"final2{letter}"}.get(args.phase, args.phase)
            res = run_fn(args.reps, args.alpha, args.bootstrap, workers, phase)
            text = report_fn(res, educational=args.educational, identity=identity)
            print(text)
            if args.markdown:
                with open(args.markdown, "w") as f:
                    f.write(text + "\n")
            if args.json:
                with open(args.json, "w") as f:
                    json.dump({"engine": identity, **res}, f, indent=1)
            sys.exit(0 if ok(res) else 1)
    if args.ademp2b:
        phase = {"pilot": "pilot2b", "final": "final2b"}.get(args.phase, args.phase)     # module B's own namespaces
        res = run_ademp2b(args.reps, args.alpha, args.bootstrap, workers, phase)
        text = ademp2b_report(res, educational=args.educational, identity=identity)
        print(text)
        if args.markdown:
            with open(args.markdown, "w") as f:
                f.write(text + "\n")
        if args.json:
            with open(args.json, "w") as f:
                json.dump({"engine": identity, **res}, f, indent=1)
        sys.exit(0 if res["decision"]["negative_control_detected"] else 1)
    if args.ademp2a:
        phase = {"pilot": "pilot2a", "final": "final2a"}.get(args.phase, args.phase)     # module A's own namespaces
        res = run_ademp2a(args.reps, args.alpha, args.bootstrap, workers, phase)
        text = ademp2a_report(res, educational=args.educational, identity=identity)
        print(text)
        if args.markdown:
            with open(args.markdown, "w") as f:
                f.write(text + "\n")
        if args.json:
            with open(args.json, "w") as f:
                json.dump({"engine": identity, **res}, f, indent=1)
        sys.exit(1 if res["decision"]["sample_containment_defects"] else 0)
    if args.ademp:
        res = run_ademp(args.reps, args.alpha, args.bootstrap, workers, args.phase)
        text = ademp_report(res, educational=args.educational, identity=identity)
        print(text)
        if args.markdown:
            with open(args.markdown, "w") as f:
                f.write(text + "\n")
        if args.json:
            with open(args.json, "w") as f:
                json.dump({"engine": identity, **res}, f, indent=1)
        sys.exit(0)
    results = [run_setting(s, args.reps, args.alpha, args.bootstrap, workers) for s in (args.setting or SETTINGS)]
    print(report(results, educational=args.educational, identity=identity))
    if args.json:
        with open(args.json, "w") as f:
            json.dump({"engine": identity, "results": results}, f, indent=1)
    sys.exit(default_status(results))      # an adverse verdict, or a setting without one because it is incomplete
