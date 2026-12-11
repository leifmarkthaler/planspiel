#!/usr/bin/env python3
"""
The queueing reference's benchmark (docs/validation/queueing-reference-spec.md,
section 7) - on the kernel directly, not through Gleitzeit.

    python independent/queue_benchmark.py --reps 200 --workers 6 --json out.json --markdown out.md

Per setting (c, rho) and replication r:
  1. continuous SimPy (its own draws) against the analytical targets;
  2. discretized SimPy against continuous SimPy on the same draws - the discretization bias;
  3. discretized Planspiel (queue_mmc, keyed draws) against discretized SimPy fed the same draws -
     every customer's start and end exactly; Planspiel's means against target + bias.
Acceptance (fixed in the specification): every primary deviation within the simultaneous Bonferroni
interval z x MCSE (z for 0.05 over 36 targets) plus 2 % of the target; for Planspiel the bias's MCSE
added in quadrature. The replication is the unit.
"""
import argparse
import json
import math
import os
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from statistics import NormalDist, mean, stdev

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "tests", "reference"))     # the scenario lives with the tests
import queue_simpy  # noqa: E402

MU_PER_MIN = 0.5
SETTINGS = [(c, rho) for c in (1, 2, 3) for rho in (0.5, 0.8, 0.9)]
PRIMARY = ("share_waited", "mean_wait_s", "lq_time_avg", "utilization")
SECONDARY = ("mean_system_s", "p_wait_gt_t1", "p_wait_gt_t3")
FAMILY = len(SETTINGS) * len(PRIMARY)
Z = NormalDist().inv_cdf(1 - 0.05 / (2 * FAMILY))
TOLERANCE = 0.02


def windows(c, rho, factor=1.0):
    lam = rho * c * MU_PER_MIN
    w_min = 50 / (c * MU_PER_MIN - lam) * factor
    return lam, int(round(w_min * 60)), int(round(20 * 50 / (c * MU_PER_MIN - lam) * 60))


def targets(c, lam_min):
    from queue_mmc import mmc
    lam, mu = lam_min / 60, MU_PER_MIN / 60
    m = mmc(lam, mu, c)
    return {"share_waited": m["p_wait"], "mean_wait_s": m["wq"], "lq_time_avg": m["lq"], "utilization": m["rho"],
            "mean_system_s": m["w"], "p_wait_gt_t1": m["p_wait"] * math.exp(-m["decay"] / mu),
            "p_wait_gt_t3": m["p_wait"] * math.exp(-m["decay"] * 3 / mu)}


def one(job):
    """One replication of one setting: the three comparisons."""
    from planspiel import core
    import queue_mmc as q
    c, rho, r, factor = job
    lam, warmup, window = windows(c, rho, factor)
    mu = MU_PER_MIN
    rng = random.Random(f"queue|final|c{c}|rho{rho}|w{factor}|{r}")
    a, s = queue_simpy.draws(lam / 60, mu / 60, warmup + window, rng)
    cont = queue_simpy.measures(a, s, queue_simpy.serve(a, s, c), c, mu / 60, warmup, window)
    ad, sd = queue_simpy.rounded(a), queue_simpy.rounded(s)
    keep = [i for i, x in enumerate(ad) if x < warmup + window]
    ad, sd = [ad[i] for i in keep], [sd[i] for i in keep]
    disc = queue_simpy.measures(ad, sd, queue_simpy.serve(ad, sd, c), c, mu / 60, warmup, window)
    t0 = time.perf_counter()
    start = q.initial_state(r, lambda_per_min=lam, mu_per_min=mu, warmup_s=warmup, window_s=window)
    final, records = core.run(start, q.POLICIES["manager"][f"c{c}"], q)
    runtime = time.perf_counter() - t0
    pl = q.outcome(final, "system")
    times = [(x["start"], x["until"]) for rec in records for x in rec["allocations"]]
    pa, ps = q.customer_draws(r, len(times), lam / 60, mu / 60)
    pa, ps = queue_simpy.rounded(pa), queue_simpy.rounded(ps)
    pathwise = queue_simpy.serve(pa, ps, c) == times
    return {"c": c, "rho": rho, "rep": r, "factor": factor, "continuous": cont, "discretized": disc,
            "planspiel": {k: pl[k] for k in PRIMARY + SECONDARY + ("cohort",)}, "pathwise_exact": pathwise,
            "customers": len(times), "runtime_s": runtime, "peak_outstanding": pl["peak_outstanding"],
            "state_bytes": len(core.canonical(final)), "record_bytes": max(len(core.canonical(x)) for x in records),
            "realized_gap_s": (pa[-1] / len(pa)) if pa else None, "realized_service_s": mean(ps) if ps else None}


def summarize(rows, factor=1.0):
    out = []
    for c, rho in SETTINGS:
        sel = [x for x in rows if x["c"] == c and x["rho"] == rho and x["factor"] == factor]
        if not sel:
            continue
        lam = rho * c * MU_PER_MIN
        tg = targets(c, lam)
        res = {"c": c, "rho": rho, "reps": len(sel), "pathwise_exact": sum(x["pathwise_exact"] for x in sel),
               "empty_cohorts": sum(1 for x in sel if not x["planspiel"]["cohort"]),
               "runtime_s_mean": mean(x["runtime_s"] for x in sel),
               "peak_outstanding_max": max(x["peak_outstanding"] for x in sel),
               "state_bytes_max": max(x["state_bytes"] for x in sel), "record_bytes_max": max(x["record_bytes"] for x in sel),
               "realized_gap_s": mean(x["realized_gap_s"] for x in sel), "realized_service_s": mean(x["realized_service_s"] for x in sel),
               "nominal_gap_s": 60 / lam, "nominal_service_s": 60 / MU_PER_MIN, "measures": {}}
        for k in PRIMARY + SECONDARY:
            cont = [x["continuous"][k] for x in sel if x["continuous"][k] is not None]
            disc = [x["discretized"][k] for x in sel if x["discretized"][k] is not None]
            diff = [x["discretized"][k] - x["continuous"][k] for x in sel
                    if x["discretized"][k] is not None and x["continuous"][k] is not None]
            pl = [x["planspiel"][k] for x in sel if x["planspiel"][k] is not None]
            se = lambda v: stdev(v) / math.sqrt(len(v)) if len(v) > 1 else float("nan")  # noqa: E731
            t, bias, bias_se = tg[k], mean(diff), se(diff)
            m = {"target": t, "continuous": mean(cont), "continuous_mcse": se(cont), "discretized": mean(disc),
                 "bias": bias, "bias_mcse": bias_se, "planspiel": mean(pl), "planspiel_mcse": se(pl)}
            m["continuous_ok"] = abs(m["continuous"] - t) <= Z * m["continuous_mcse"] + TOLERANCE * abs(t)
            m["planspiel_ok"] = (abs(m["planspiel"] - t - bias)
                                 <= Z * math.sqrt(m["planspiel_mcse"] ** 2 + bias_se ** 2) + TOLERANCE * abs(t))
            m["primary"] = k in PRIMARY
            res["measures"][k] = m
        lq = res["measures"]["lq_time_avg"]["planspiel"]
        res["little"] = {"lq": lq, "lambda_times_wq": lam / 60 * res["measures"]["mean_wait_s"]["planspiel"]}
        out.append(res)
    return out


def report(summary, sensitivity, meta) -> str:
    lines = [f"# Queueing reference benchmark - commit {meta['commit']}", "",
             f"Specification: [queueing-reference-spec.md](queueing-reference-spec.md). {meta['reps']} replications "
             f"per setting, {meta['runtime_s']:.0f} s on {meta['workers']} workers, SimPy {meta.get('simpy', '?')}. Acceptance: every primary deviation "
             f"within z = {Z:.2f} x MCSE (Bonferroni, 0.05 over {FAMILY} targets) + {TOLERANCE:.0%} of the target; "
             "Planspiel against target + the discretization bias, its MCSE added in quadrature.", ""]
    ok_c = all(m["continuous_ok"] for s in summary for m in s["measures"].values() if m["primary"])
    ok_p = all(m["planspiel_ok"] for s in summary for m in s["measures"].values() if m["primary"])
    exact = all(s["pathwise_exact"] == s["reps"] for s in summary)
    lines += [f"- Comparison 1, continuous SimPy against the targets: **{'passed' if ok_c else 'FAILED'}**",
              f"- Comparison 3, Planspiel against SimPy pathwise (every start and end): "
              f"**{'exact in every replication' if exact else 'NOT exact'}**",
              f"- Planspiel against target + discretization bias: **{'passed' if ok_p else 'FAILED'}**", "",
              "| c | rho | measure | target | SimPy cont. (MCSE) | discretization bias (MCSE) | Planspiel (MCSE) | ok |",
              "|---|---|---|---|---|---|---|---|"]
    for s in summary:
        for k, m in s["measures"].items():
            flag = ("yes" if m["continuous_ok"] and m["planspiel_ok"] else "NO") if m["primary"] else "(secondary)"
            lines.append(f"| {s['c']} | {s['rho']} | {k} | {m['target']:.4g} | {m['continuous']:.4g} "
                         f"({m['continuous_mcse']:.2g}) | {m['bias']:+.3g} ({m['bias_mcse']:.2g}) | "
                         f"{m['planspiel']:.4g} ({m['planspiel_mcse']:.2g}) | {flag} |")
    lines += ["", "Diagnostics per setting: realized mean gap / service (s, after rounding) against nominal; Little's "
              "law (time-weighted Lq against lambda x mean wait); performance of the Planspiel run.", "",
              "| c | rho | gap s (nominal) | service s (nominal) | Lq / lambda Wq | peak outstanding | state bytes | "
              "largest record bytes | s per replication |", "|---|---|---|---|---|---|---|---|---|"]
    for s in summary:
        lines.append(f"| {s['c']} | {s['rho']} | {s['realized_gap_s']:.1f} ({s['nominal_gap_s']:.1f}) | "
                     f"{s['realized_service_s']:.1f} ({s['nominal_service_s']:.1f}) | {s['little']['lq']:.3f} / "
                     f"{s['little']['lambda_times_wq']:.3f} | {s['peak_outstanding_max']} | {s['state_bytes_max']} | "
                     f"{s['record_bytes_max']} | {s['runtime_s_mean']:.2f} |")
    if sensitivity:
        lines += ["", "Warm-up sensitivity (rho = 0.9, warm-up doubled): change of each primary mean (Planspiel), "
                  "with its MCSE.", "", "| c | measure | W | 2 W | change (MCSE) |", "|---|---|---|---|---|"]
        base = {(s["c"], s["rho"]): s for s in summary}
        for s in sensitivity:
            b = base[(s["c"], s["rho"])]
            for k in PRIMARY:
                m, n = b["measures"][k], s["measures"][k]
                lines.append(f"| {s['c']} | {k} | {m['planspiel']:.4g} | {n['planspiel']:.4g} | "
                             f"{n['planspiel'] - m['planspiel']:+.3g} "
                             f"({math.sqrt(m['planspiel_mcse'] ** 2 + n['planspiel_mcse'] ** 2):.2g}) |")
    lines += ["", "Scope: FCFS M/M/c in steady state on this kernel - not other disciplines, priorities, abandonment, "
              "finite capacity or any clinical environment."]
    return "\n".join(lines) + "\n"


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--reps", type=int, default=200)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--json", required=True)
    p.add_argument("--markdown", required=True)
    args = p.parse_args()
    from planspiel.identity import engine_identity
    ident = engine_identity()          # at the start: the code that runs, not the tree at the end
    jobs = [(c, rho, r, 1.0) for c, rho in SETTINGS for r in range(args.reps)]
    jobs += [(c, rho, r, 2.0) for c, rho in SETTINGS if rho == 0.9 for r in range(args.reps)]
    t0 = time.perf_counter()
    with ProcessPoolExecutor(args.workers) as ex:
        rows = list(ex.map(one, jobs, chunksize=4))
    runtime = time.perf_counter() - t0
    summary, sensitivity = summarize(rows, 1.0), summarize(rows, 2.0)
    meta = {"commit": ident.get("commit") or ident.get("source_digest"), "dirty": ident.get("dirty"), "reps": args.reps,
            "workers": args.workers, "runtime_s": runtime, "z": Z, "tolerance": TOLERANCE,
            "simpy": queue_simpy.simpy.__version__}
    with open(args.json, "w") as f:
        json.dump({"meta": meta, "engine": ident, "summary": summary, "sensitivity": sensitivity}, f, indent=1)
    with open(args.markdown, "w") as f:
        f.write(report(summary, sensitivity, meta))
    ok = all(m["continuous_ok"] and m["planspiel_ok"] for s in summary for m in s["measures"].values() if m["primary"])
    exact = all(s["pathwise_exact"] == s["reps"] for s in summary + sensitivity)
    print(f"done in {runtime:.0f} s - acceptance {'passed' if ok else 'FAILED'}, pathwise {'exact' if exact else 'NOT exact'}")
    return 0 if ok and exact else 1


if __name__ == "__main__":
    sys.exit(main())
