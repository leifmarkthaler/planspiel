"""The blocking distribution checks of the sampling kernel (docs/validation/README.md) - TEST CODE.

    plan()            the list of statistical tests: its length m is fixed in blocking_tests.json before any run
    run(test, n)      one test at sample size n -> {"p": two-sided p-value, ...}; for the independence tests the
                      p-value is that of |r| * sqrt(n) under the normal approximation
    ALPHA             0.01 / m (Bonferroni, family-wise 0.01)

Seeds 1, 2, 3; keys 0 .. n-1 (full size: n = 200,000; the suite runs a smaller n, the same tests and the same
ALPHA). Arrivals: 1,000 seeds, rate 60 an hour over [0, 600) - once with max_rate 60 (every candidate accepted)
and once with max_rate 120 (the acceptance draw decides); the mean count against 600 and the Poisson index
of dispersion of the counts. Routes: "keyed" (dist with key=), "counter" (dist without a key, one state), "expr" (a model expression's
random call at the compiler's address). The reference distributions are SciPy's.
"""
import json
import math
import os

from planspiel import core, dist
from planspiel.model.expr import Expr

HERE = os.path.dirname(os.path.abspath(__file__))
SEEDS = (1, 2, 3)
ROUTES = ("keyed", "counter", "expr")
CONTINUOUS = {"exponential": (2.5,), "normal": (10.0, 2.0), "lognormal": (3.0, 0.5), "weibull": (60.0, 1.5)}
BERNOULLI_P = (0.001, 0.1, 0.5, 0.9)
WEIGHTS = {"equal": [1, 1, 1], "unequal": [0.7, 0.2, 0.1], "zero": [0.5, 0, 0.5], "rare": [1e-6, 1 - 1e-6]}
DESIGN_N = 200_000


def state(seed):
    return {"seed": seed, "rng": {}, "clock": 0, "decisions": 0}


def plan():
    tests = []
    for family in CONTINUOUS:
        tests += [{"id": f"ks|{family}|{route}|{seed}", "kind": "ks", "family": family, "route": route, "seed": seed}
                  for route in ROUTES for seed in SEEDS]
    tests += [{"id": f"chi2|uniform|{route}|{seed}", "kind": "uniform", "family": "uniform", "route": route, "seed": seed}
              for route in ROUTES for seed in SEEDS]
    tests += [{"id": f"binomial|bernoulli|{p}|{route}|{seed}", "kind": "bernoulli", "family": "bernoulli", "p": p,
               "route": route, "seed": seed} for p in BERNOULLI_P for route in ROUTES for seed in SEEDS]
    tests += [{"id": f"categorical|{name}|{route}|{seed}", "kind": "categorical", "family": "categorical", "weights": name,
               "route": route, "seed": seed} for name in WEIGHTS for route in ("keyed", "counter") for seed in SEEDS]
    tests.append({"id": "z|arrivals", "kind": "arrivals", "family": "arrivals"})
    tests += [{"id": "z|arrivals|thinned", "kind": "arrivals", "family": "arrivals", "case": "thinned", "statistic": "mean"},
              {"id": "dispersion|arrivals", "kind": "arrivals", "family": "arrivals", "case": "plain", "statistic": "dispersion"},
              {"id": "dispersion|arrivals|thinned", "kind": "arrivals", "family": "arrivals", "case": "thinned",
               "statistic": "dispersion"}]
    tests += [{"id": f"r|{pair}|{seed}", "kind": "independence", "family": "independence", "pair": pair, "seed": seed}
              for pair in ("keys k and k+1", "streams a and b", "uniform and normal on one key") for seed in SEEDS]
    return tests


with open(os.path.join(HERE, "blocking_tests.json")) as _f:
    LIST = json.load(_f)
M = LIST["m"]
ALPHA = 0.01 / M


def draws(family, args, route, seed, n):
    """n draws of a family on a route."""
    stream = f"f2-{family}"
    function = getattr(dist, family)
    if route == "keyed":
        s = state(seed)
        return [function(s, stream, *args, key=k) for k in range(n)]
    if route == "counter":
        s = state(seed)
        return [function(s, stream, *args) for _ in range(n)]
    expression = Expr(f"{family}({', '.join(repr(a) for a in args)})")
    s = state(seed)
    return [expression.evaluate({}, lambda site, fam, k=k: core.internal(s, "model:f2", "expr", fam, [k, "f2", "init"], site))
            for k in range(n)]


ARRIVAL_CASES = {"plain": ("f2-arr", 60), "thinned": ("f2-arr-thin", 120)}        # stream, max_rate; the rate is 60
SUITE_ARRIVAL_SEEDS = 200
_COUNTS = {}


def arrival_counts(case, seeds):
    """The arrival counts of seeds 1 .. `seeds` over [0, 600) at rate 60 an hour - computed once per case."""
    stream, max_rate = ARRIVAL_CASES[case]
    have = _COUNTS.setdefault(case, [])
    for seed in range(len(have) + 1, seeds + 1):
        have.append(len(dist.arrivals(state(seed), stream, 60, 0, 600, max_rate=max_rate)))
    return have[:seeds]


def _frozen(family, args):
    from scipy import stats
    if family == "exponential":
        return stats.expon(scale=args[0])
    if family == "normal":
        return stats.norm(args[0], args[1])
    if family == "lognormal":
        return stats.lognorm(s=args[1], scale=args[0])
    return stats.weibull_min(args[1], scale=args[0])


def run(test, n=DESIGN_N):
    from scipy import stats
    kind = test["kind"]
    if kind == "ks":
        args = CONTINUOUS[test["family"]]
        x = draws(test["family"], args, test["route"], test["seed"], n)
        result = stats.kstest(x, _frozen(test["family"], args).cdf)
        return {"p": float(result.pvalue), "statistic": float(result.statistic), "n": n}
    if kind == "uniform":
        x = draws("uniform", (0.0, 1.0), test["route"], test["seed"], n)
        counts = [0] * 1000
        for u in x:
            counts[min(999, int(u * 1000))] += 1
        result = stats.chisquare(counts)
        return {"p": float(result.pvalue), "statistic": float(result.statistic), "n": n,
                "inside": all(0.0 < u < 1.0 for u in x)}
    if kind == "bernoulli":
        x = draws("bernoulli", (test["p"],), test["route"], test["seed"], n)
        k = sum(1 for v in x if v)
        return {"p": float(stats.binomtest(k, n, test["p"]).pvalue), "count": k, "n": n,
                "booleans": all(type(v) is bool for v in x)}
    if kind == "categorical":
        weights = WEIGHTS[test["weights"]]
        s = state(test["seed"])
        if test["route"] == "keyed":
            x = [dist.categorical(s, "f2-categorical", weights, key=k) for k in range(n)]
        else:
            x = [dist.categorical(s, "f2-categorical", weights) for _ in range(n)]
        counts = [x.count(i) for i in range(len(weights))]
        zero_cells_empty = all(c == 0 for c, w in zip(counts, weights) if w == 0)
        if test["weights"] == "rare":
            p = float(stats.binomtest(counts[0], n, weights[0] / math.fsum(weights)).pvalue)
        else:
            kept = [(c, w) for c, w in zip(counts, weights) if w > 0]          # structural zeros removed
            total = math.fsum(w for _, w in kept)
            p = float(stats.chisquare([c for c, _ in kept], [n * w / total for _, w in kept]).pvalue)
        return {"p": p, "counts": counts, "n": n, "zero_cells_empty": zero_cells_empty}
    if kind == "arrivals":
        case, statistic = test.get("case", "plain"), test.get("statistic", "mean")
        # the first arrival test always runs its full 1,000 seeds; the three added ones 200 in the suite
        seeds = 1000 if "case" not in test or n >= DESIGN_N else SUITE_ARRIVAL_SEEDS
        counts = arrival_counts(case, seeds)
        mean = sum(counts) / len(counts)
        if statistic == "mean":
            z = (mean - 600.0) / math.sqrt(600.0 / len(counts))
            return {"p": float(2 * stats.norm.sf(abs(z))), "mean": mean, "z": z, "seeds": len(counts)}
        d = sum((c - mean) ** 2 for c in counts) / mean            # the Poisson index of dispersion
        df = len(counts) - 1
        p = 2 * min(float(stats.chi2.cdf(d, df)), float(stats.chi2.sf(d, df)))
        return {"p": min(1.0, p), "index": d, "df": df, "ratio": d / df, "mean": mean, "seeds": len(counts)}
    if kind == "independence":
        s = state(test["seed"])
        if test["pair"] == "keys k and k+1":
            pairs = n // 2
            a = [dist.uniform(s, "f2-ind", 0.0, 1.0, key=2 * i) for i in range(pairs)]
            b = [dist.uniform(s, "f2-ind", 0.0, 1.0, key=2 * i + 1) for i in range(pairs)]
        elif test["pair"] == "streams a and b":
            pairs = n
            a = [dist.uniform(s, "a", 0.0, 1.0, key=k) for k in range(pairs)]
            b = [dist.uniform(s, "b", 0.0, 1.0, key=k) for k in range(pairs)]
        else:
            pairs = n
            a = [dist.uniform(s, "f2-ind", 0.0, 1.0, key=k) for k in range(pairs)]
            b = [dist.normal(s, "f2-ind", 0.0, 1.0, key=k) for k in range(pairs)]
        r = float(stats.pearsonr(a, b)[0])
        value = abs(r) * math.sqrt(pairs)
        return {"p": float(2 * stats.norm.sf(value)), "r": r, "r_sqrt_n": value, "pairs": pairs,
                "threshold": float(stats.norm.ppf(1 - 0.005 / M))}
    raise ValueError(kind)


if __name__ == "__main__":                                  # the full-size run: release evidence
    import sys
    import time
    n = int(sys.argv[2]) if len(sys.argv) > 2 else DESIGN_N
    out, t0 = [], time.time()
    only = sys.argv[3:]                                     # optional: the ids to run (the others are not run)
    for test in plan():
        if only and test["id"] not in only:
            continue
        result = run(test, n)
        out.append({**test, **result, "pass": result["p"] >= ALPHA})
        print(test["id"], f"p={result['p']:.6g}", "pass" if out[-1]["pass"] else "FAIL", flush=True)
    summary = {"m": M, "alpha": ALPHA, "n": n, "tests": len(out), "failed": [t["id"] for t in out if not t["pass"]],
               "smallest_p": min(t["p"] for t in out), "python": sys.version.split()[0],
               "seconds": round(time.time() - t0, 1)}
    with open(sys.argv[1], "w") as f:
        json.dump({"summary": summary, "tests": out}, f, indent=1)
    print(json.dumps(summary))
    sys.exit(1 if summary["failed"] else 0)
