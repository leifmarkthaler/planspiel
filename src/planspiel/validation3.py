#!/usr/bin/env python3
"""
ADEMP 3 - action-level intervention effects (docs/validation/ademp3.md,
revision 3, frozen before this code).

    python -m planspiel.validation3 --phase pilot --reps 500 --json out.json --markdown out.md

Data generated from the reference scenarios' closed forms (no kernel, no
Gleitzeit). Per repetition and setting: S seeds, each a world; per world one or
more branches, each replacing one action of the original (the policy
continuing) and compared with it. Every estimand is a ratio or a seed mean of
per-seed sums (A_s, B_s):

    ratio      theta = sum A / sum B     (patient-weighted, branch-weighted, applied-only)
    seed mean  theta = mean_s A_s / B_s  (world-weighted, seed-weighted)

Methods: the percentile cluster bootstrap over seeds (the production method -
seeds resampled with replacement, type-7 quantiles; numpy here for speed, the
same algorithm), the cluster t (Student t, S - 1 df; for a ratio the linearised
SE sqrt(sum (A_s - theta B_s)^2 / (S (S - 1) B-bar^2)) - the production rule, computed here in this
module's own exact arithmetic: see t_spread),
and in DGM M the branch bootstrap (branches as if independent - the negative
control). Needs numpy (a development tool, not part of the package's runtime).
"""
import argparse
import decimal
import json
import math
import os
import struct
import sys
import time
from fractions import Fraction
from typing import Dict, List, Optional, Tuple

from . import stats

BASE = {False: 0.20, True: 0.40}            # untreated risk by X (high: True)
TREATED = {False: 0.10, True: 0.20}
SEED_COUNTS = (10, 30, 100)
METHODS = ("percentile", "t")
STOCHASTIC_NULLS = {("S", "total"), ("S", "sys_world"), ("S", "sys_patient"),
                    ("Z", "recipient"), ("Z", "total"), ("Z", "sys_world"), ("Z", "sys_patient")}
STRUCTURAL_ZEROS = {("I", "peer"), ("N", "peer"), ("R", "peer"), ("Z", "peer")}
NEGATIVE_CONTROL = "M-d0.8-K8-S100"


# ---------------------------------------------------------------- settings and truths

def settings() -> Dict[str, Dict]:
    out = {}
    for dgm in ("I", "S", "N", "R", "Z"):
        for sizes in ("equal", "unequal"):
            for S in SEED_COUNTS:
                out[f"{dgm}-{sizes}-S{S}"] = {"dgm": dgm, "sizes": sizes, "S": S}
    for d in (0.5, 0.8):
        for K in ("equal", "unequal", "informative") + (("K8",) if d == 0.8 else ()):
            for S in SEED_COUNTS:
                out[f"M-d{d}-{K}-S{S}" if K != "K8" else f"M-d{d}-K8-S{S}"] = {"dgm": "M", "d": d, "K": K, "S": S}
    return out


def _size_factors(sizes: str, pairs: bool) -> Tuple[float, float]:
    """E[1 / size] and E[size] of a world: singles N in {2, 10} (or 5), pairs 2P with P in {2, 10} (or 5)."""
    vals = (2, 10) if sizes == "unequal" else (5,)
    sz = [2 * v if pairs else v for v in vals]
    return sum(1 / x for x in sz) / len(sz), sum(sz) / len(sz)


def truths(spec: Dict) -> Dict[str, float]:
    """The population truths of section 3 - exact values, every estimand of the setting."""
    dgm = spec["dgm"]
    if dgm == "M":
        d, K = spec["d"], spec["K"]
        branch = -0.15 * ((8 * (1 + d) + 2 * (1 - d)) / 10 if K == "informative" else 1.0)
        return {"branch_weighted": branch, "seed_weighted": -0.15}
    inv, mean = _size_factors(spec["sizes"], dgm in ("S", "N"))
    rec = {"I": -0.15, "S": 0.15, "N": 0.15, "R": -0.07, "Z": 0.0}[dgm]
    peer = {"S": -0.15}.get(dgm, 0.0)
    total = rec + peer
    out = {"recipient": rec, "peer": peer, "total": total, "sys_world": total * inv, "sys_patient": total / mean}
    if dgm == "R":
        applied = -0.07 / 0.6
        out.update(applied_recipient=applied, applied_sys_world=applied * inv, applied_sys_patient=applied / mean)
    return out


# ---------------------------------------------------------------- data

def _world_size(rng, sizes: str) -> int:
    return 5 if sizes == "equal" else rng.choice((2, 10))


def world(rng, spec: Dict) -> Dict:
    """One seed's world: per branch (recipient effect D, peer sum Z, applied), the world's size."""
    dgm = spec["dgm"]
    if dgm == "M":
        d = spec["d"]
        r = 1 + d if rng.random() < 0.5 else 1 - d
        K = {"equal": 4, "K8": 8, "unequal": rng.choice((2, 8)),
             "informative": 8 if r > 1 else 2}[spec["K"]]
        subjects = []
        for _ in range(10):
            x, u = rng.random() < 0.5, rng.random()
            subjects.append(int(u < r * TREATED[x]) - int(u < r * BASE[x]))
        branches = [(subjects[i], 0, True) for i in rng.sample(range(10), K)]
        return {"branches": branches, "size": 10}
    if dgm in ("S", "N"):
        P = _world_size(rng, spec["sizes"])
        j = rng.randrange(P)
        D = Z = 0
        for k in range(P):
            x1, u1, x2, u2 = rng.random() < 0.5, rng.random(), rng.random() < 0.5, rng.random()
            if k == j:      # do(first: not treated) under treat_all: the first loses treatment ...
                D = int(u1 < BASE[x1]) - int(u1 < TREATED[x1])
                if dgm == "S":  # ... and with one slot the second gains it
                    Z = int(u2 < TREATED[x2]) - int(u2 < BASE[x2])
        return {"branches": [(D, Z, True)], "size": 2 * P}
    N = _world_size(rng, spec["sizes"])
    j = rng.randrange(N)
    D, applied = 0, True
    for k in range(N):
        x, u, w, v = rng.random() < 0.5, rng.random(), rng.random(), rng.random()
        if k != j:
            continue
        p0 = BASE[x]
        p1 = (0.5 * p0 if w < 0.5 else 1.5 * p0) if dgm == "Z" else TREATED[x]
        effect = int(u < p1) - int(u < p0)
        if dgm == "R":
            applied = not (x and v < 0.8)          # refused with probability 0.8 when high risk
            effect = effect if applied else 0      # a refusal restores the original action
        D = effect
    return {"branches": [(D, 0, applied)], "size": N}


def clusters(worlds: List[Dict], dgm: str) -> Dict[str, List[Tuple[float, float]]]:
    """Per estimand, per seed (A_s, B_s)."""
    if dgm == "M":
        c = [(sum(b[0] for b in w["branches"]), len(w["branches"])) for w in worlds]
        return {"branch_weighted": c, "seed_weighted": c}
    out = {"recipient": [], "peer": [], "total": [], "sys_world": [], "sys_patient": []}
    if dgm == "R":
        out.update(applied_recipient=[], applied_sys_world=[], applied_sys_patient=[])
    for w in worlds:
        (D, Z, applied), n = w["branches"][0], w["size"]
        out["recipient"].append((D, 1))
        out["peer"].append((Z, 1))
        out["total"].append((D + Z, 1))
        out["sys_world"].append((D + Z, n))
        out["sys_patient"].append((D + Z, n))
        if dgm == "R":
            a = 1 if applied else 0
            out["applied_recipient"].append((D * a, a))
            out["applied_sys_world"].append(((D + Z) * a, n * a))
            out["applied_sys_patient"].append(((D + Z) * a, n * a))
    return out


SEED_MEAN = {"sys_world", "seed_weighted", "applied_sys_world"}


def estimate(c: List[Tuple[float, float]], name: str) -> Optional[float]:
    if name in SEED_MEAN:
        vals = [a / b for a, b in c if b > 0]
        return sum(vals) / len(vals) if vals else None
    den = sum(b for _, b in c)
    return sum(a for a, _ in c) / den if den else None


# The cluster t in this module's own arithmetic. The rule is the one the production interval follows - exact
# seed scores, four states of the spread between seeds - but nothing below uses the production calculation or
# the standard library's variance: the scores come from this module's own seed-mean and ratio formulas, the
# variance is the exact pairwise form, and the square root is certified here by exact midpoints.

FEW_SEEDS_REASON = "fewer than two contributing seeds"
NON_FINITE_REASON = "non-finite supplied total"
SD_BEYOND, SD_TO_ZERO, SE_TO_ZERO = "SD beyond binary64", "SD rounds to zero in binary64", "SE rounded to zero"
_LARGEST = Fraction(sys.float_info.max)
_BEYOND = _LARGEST + Fraction(2) ** 970              # the midpoint above the largest finite value: out of range


def _side(v: Fraction, r: float) -> int:
    """0 when the binary64 r is the correctly rounded square root of v; -1 when r is too large, 1 when too
    small. Decided by the squares of the exact midpoints to r's two neighbours; at a midpoint only the
    neighbour whose stored significand is even is correct."""
    even = struct.unpack(">Q", struct.pack(">d", r))[0] % 2 == 0
    if r > 0.0:
        lower = (Fraction(math.nextafter(r, 0.0)) + Fraction(r)) / 2
        if v < lower * lower or (v == lower * lower and not even):
            return -1
    above = math.nextafter(r, math.inf)
    upper = _BEYOND if math.isinf(above) else (Fraction(r) + Fraction(above)) / 2
    if v > upper * upper or (v == upper * upper and (not even or math.isinf(above))):
        return 1
    return 0


def certified_sqrt(v: Fraction) -> Optional[float]:
    """The correctly rounded binary64 square root of an exact v >= 0; None beyond the binary64 range. A decimal
    square root to 120 digits is only the candidate - it can fall on the wrong side of a midpoint - and is
    accepted, or moved to a neighbour, by `_side`."""
    if v < 0:
        raise ValueError("a negative variance")
    if v == 0:
        return 0.0
    if v >= _BEYOND * _BEYOND:
        return None
    with decimal.localcontext() as ctx:
        ctx.prec = 120
        r = float((decimal.Decimal(v.numerator) / decimal.Decimal(v.denominator)).sqrt())
    r = min(r, sys.float_info.max)
    for _ in range(6):
        side = _side(v, r)
        if side == 0:
            return r
        r = math.nextafter(r, 0.0 if side < 0 else math.inf)
        if math.isinf(r):
            return None
    raise ArithmeticError("no certified square root")


def t_spread(c, name) -> Dict:
    """The spread between seeds of the supplied (A_s, B_s), seeds with B_s > 0 only: {state, reason, seeds, sd,
    se}. state: zero (every exact score equal), positive, undetermined (fewer than two seeds, or a value that is
    not finite), positive-unrepresentable (the exact variance is > 0 but the SD is beyond binary64 or rounds to
    0.0, or the SE does). Scores: A_s / B_s for a seed mean; (A_s - theta B_s) / B-bar around the exact ratio
    theta otherwise. Variance: sum over i < j of (u_i - u_j)^2 / (S (S - 1)), exact."""
    use = [(a, b) for a, b in c if b > 0]
    k = len(use)
    out = {"state": "undetermined", "reason": None, "seeds": k, "sd": None, "se": None}
    if any(not math.isfinite(a) or not math.isfinite(b) for a, b in use):
        return {**out, "reason": NON_FINITE_REASON}
    if k < 2:
        return {**out, "reason": FEW_SEEDS_REASON}
    exact = [(Fraction(a), Fraction(b)) for a, b in use]
    if name in SEED_MEAN:
        u = [a / b for a, b in exact]
    else:
        den = sum(b for _, b in exact)
        theta, bbar = sum(a for a, _ in exact) / den, den / k
        u = [(a - theta * b) / bbar for a, b in exact]
    scale = math.lcm(*(x.denominator for x in u))                    # one denominator: the sum is over integers
    ints = [x.numerator * (scale // x.denominator) for x in u]
    pairwise = sum((ints[i] - ints[j]) ** 2 for i in range(k) for j in range(i + 1, k))
    if pairwise == 0:
        return {**out, "state": "zero", "sd": 0.0, "se": 0.0}
    sd = certified_sqrt(Fraction(pairwise, scale * scale * k * (k - 1)))
    if sd is None:
        return {**out, "state": "positive-unrepresentable", "reason": SD_BEYOND}
    se = sd / math.sqrt(k)
    if sd == 0.0:
        return {**out, "state": "positive-unrepresentable", "reason": SD_TO_ZERO, "sd": sd, "se": se}
    if se == 0.0:
        return {**out, "state": "positive-unrepresentable", "reason": SE_TO_ZERO, "sd": sd, "se": se}
    return {**out, "state": "positive", "sd": sd, "se": se}


def t_interval(c, name, alpha) -> Optional[Tuple[float, float]]:
    """Student t, S - 1 df, around this module's own estimate, with the SE of `t_spread`. Zero spread: both
    ends are the estimate. None where `t_spread` gives no SE, or where the estimate or an end is not finite."""
    spread = t_spread(c, name)
    if spread["state"] not in ("zero", "positive"):
        return None
    theta = estimate([(a, b) for a, b in c if b > 0], name)
    if theta is None or not math.isfinite(theta):
        return None
    if spread["state"] == "zero":
        return (theta, theta)
    h = stats.t_quantile(1 - alpha / 2, spread["seeds"] - 1) * spread["se"]
    if not (math.isfinite(theta - h) and math.isfinite(theta + h)):
        return None
    return (theta - h, theta + h)


def percentile(c, name, alpha, idx, np) -> Optional[Tuple[float, float]]:
    """The cluster bootstrap over seeds with the shared resample indices `idx` (boot x S);
    a resample with no denominator is redrawn up to 3 times, then the interval fails."""
    A = np.array([a for a, _ in c], dtype=float)
    B = np.array([b for _, b in c], dtype=float)
    if name in SEED_MEAN:
        ok = B > 0
        vals = np.where(ok, A / np.where(ok, B, 1), 0.0)
        num = vals[idx].sum(axis=1)
        den = ok[idx].sum(axis=1).astype(float)
    else:
        num, den = A[idx].sum(axis=1), B[idx].sum(axis=1)
    bad = den == 0
    tries = 0
    rng = np.random.default_rng(int(idx[0, 0]) + 7)
    while bad.any() and tries < 3:
        new = rng.integers(0, len(c), size=(int(bad.sum()), len(c)))
        if name in SEED_MEAN:
            num[bad], den[bad] = vals[new].sum(axis=1), ok[new].sum(axis=1)
        else:
            num[bad], den[bad] = A[new].sum(axis=1), B[new].sum(axis=1)
        bad = den == 0
        tries += 1
    if bad.any():
        return None
    dist = num / den
    return float(np.quantile(dist, alpha / 2, method="linear")), float(np.quantile(dist, 1 - alpha / 2, method="linear"))


def _seed(*parts) -> int:
    """A reproducible seed from names (Python's hash() differs between processes)."""
    import hashlib
    return int.from_bytes(hashlib.sha256("|".join(map(str, parts)).encode()).digest()[:8], "big")


def _one(job) -> Dict:
    """One repetition of one setting: every estimand's estimate and intervals."""
    import random
    import numpy as np
    name, spec, rep, alpha, boot, phase = job
    rng = random.Random(f"{phase}|{name}|data|{rep}")
    worlds = [world(rng, spec) for _ in range(spec["S"])]
    cl = clusters(worlds, spec["dgm"])
    idx = np.random.default_rng(_seed(phase, name, rep, "boot")).integers(0, spec["S"], size=(boot, spec["S"]))
    out = {}
    for est_name, c in cl.items():
        e = estimate(c, est_name)
        res = {"est": e, "ci": {"percentile": percentile(c, est_name, alpha, idx, np) if e is not None else None,
                                "t": t_interval(c, est_name, alpha) if e is not None else None},
               "t_spread": t_spread(c, est_name) if e is not None else None}
        if spec["dgm"] == "M" and est_name == "branch_weighted":
            units = [(b[0], 1) for w in worlds for b in w["branches"]]
            bidx = np.random.default_rng(_seed(phase, name, rep, "branch")).integers(
                0, len(units), size=(boot, len(units)))
            res["ci"]["branch_bootstrap"] = percentile(units, "branch_weighted", alpha, bidx, np)
            res["naive_var"] = None
            if res["ci"]["branch_bootstrap"]:
                vals = np.array([u for u, _ in units], dtype=float)
                res["naive_var"] = float(vals[bidx].mean(axis=1).var(ddof=1))
            # within-seed correlation of branch effects (pairs of branches of one seed)
            res["pairs"] = [(w["branches"][i][0], w["branches"][j][0]) for w in worlds
                            for i in range(len(w["branches"])) for j in range(i + 1, len(w["branches"]))][:200]
        out[est_name] = res
    if spec["dgm"] in ("I", "N", "R", "Z"):          # structural zero: exactly 0 in every repetition
        out["_structural_ok"] = all(b[1] == 0 for w in worlds for b in w["branches"])
    return out


# ---------------------------------------------------------------- the run

def _threshold(alpha: float, reps: int) -> float:
    nominal = 1 - alpha
    return nominal - 3 * math.sqrt(nominal * alpha / reps) - 0.01


def run(reps: int = 5000, alpha: float = 0.05, bootstrap: int = 2000, workers: int = 1, phase: str = "final3",
        only: Optional[List[str]] = None) -> Dict:
    specs = {k: v for k, v in settings().items() if only is None or k in only}
    jobs = [(name, spec, rep, alpha, bootstrap, phase) for name, spec in specs.items() for rep in range(reps)]
    t0 = time.perf_counter()
    if workers > 1:
        from multiprocessing import Pool
        with Pool(workers) as pool:
            res = pool.map(_one, jobs, chunksize=max(1, len(jobs) // (workers * 16)))
    else:
        res = [_one(j) for j in jobs]
    threshold = _threshold(alpha, reps)
    limit = alpha + 3 * math.sqrt(alpha * (1 - alpha) / reps) + 0.01
    rows, structural = [], {}
    for k, (name, spec) in enumerate(specs.items()):
        part = res[k * reps:(k + 1) * reps]
        if "_structural_ok" in part[0]:
            structural[name] = all(r["_structural_ok"] for r in part)
        for est_name, truth in truths(spec).items():
            rows += _rows(name, spec, est_name, truth, [r[est_name] for r in part], reps, threshold, limit)
        if spec["dgm"] == "R":   # the applied interval read against the attempted truth - it must not be
            t_att = truths(spec)["recipient"]
            for m in METHODS:
                cis = [r["applied_recipient"]["ci"][m] for r in part]
                rows.append({"setting": name, **spec, "estimand": "applied_recipient vs attempted truth", "method": m,
                             "truth": t_att, "coverage_unconditional":
                                 sum(1 for c in cis if c and c[0] <= t_att <= c[1]) / reps, "cross": True})
    return {"module": "3", "phase": phase, "reps": reps, "bootstrap": bootstrap, "alpha": alpha,
            "threshold": threshold, "null_limit": limit, "runtime_s": round(time.perf_counter() - t0, 1),
            "rows": rows, "structural_zeros_exact": structural, "decision": decide(rows, threshold, limit, structural)}


def _rows(name, spec, est_name, truth, part, reps, threshold, limit) -> List[Dict]:
    ests = [r["est"] for r in part if r["est"] is not None]
    n = len(ests)
    mean = sum(ests) / n if n else None
    emp_var = sum((e - mean) ** 2 for e in ests) / (n - 1) if n > 1 else None
    out = []
    methods = list(part[0]["ci"])
    for m in methods:
        cis = [r["ci"][m] for r in part]
        ok = [c for c in cis if c]
        failures = reps - len(ok)
        cov_u = sum(1 for lo, hi in ok if lo <= truth <= hi) / reps
        row = {"setting": name, **spec, "estimand": est_name, "method": m, "truth": truth, "reps": reps,
               "mean": mean, "bias": None if mean is None else mean - truth,
               "bias_mcse": None if emp_var is None else math.sqrt(emp_var / n), "empirical_se": None if emp_var is None
               else math.sqrt(emp_var), "coverage_unconditional": cov_u,
               "coverage_conditional": (sum(1 for lo, hi in ok if lo <= truth <= hi) / len(ok)) if ok else None,
               "width": (sum(hi - lo for lo, hi in ok) / len(ok)) if ok else None, "failures": failures,
               "failure_share": failures / reps, "zero_width": sum(1 for lo, hi in ok if hi == lo),
               "structural_zero": (spec["dgm"], est_name) in STRUCTURAL_ZEROS,
               "stochastic_null": (spec["dgm"], est_name) in STOCHASTIC_NULLS}
        if m == "t" and any("t_spread" in r for r in part):
            # a zero SE that is exact, one that was computed and rounded to 0, and the failures by reason - apart
            spreads = [r.get("t_spread") or {} for r in part]
            reasons: Dict[str, int] = {}
            for r, s in zip(part, spreads):
                if not r["ci"][m]:
                    why = s.get("reason") or ("no estimate" if r["est"] is None else "estimate or interval end not finite")
                    reasons[why] = reasons.get(why, 0) + 1
            row.update(t_zero_se_exact=sum(1 for s in spreads if s.get("state") == "zero"),
                       t_zero_se_rounded=sum(1 for s in spreads if s.get("state") != "zero" and s.get("se") == 0),
                       t_failure_reasons=reasons)
        if row["stochastic_null"]:
            row["rejection"] = sum(1 for lo, hi in ok if lo > 0 or hi < 0) / reps
        row["adequate"] = (cov_u >= threshold and row["failure_share"] <= 0.01
                           and (not row["stochastic_null"] or row["rejection"] <= limit))
        if spec["dgm"] == "M" and est_name == "branch_weighted":
            naive = [r["naive_var"] for r in part if r.get("naive_var")]
            row["variance_inflation"] = (emp_var / (sum(naive) / len(naive))) if naive and emp_var else None
            pairs = [p for r in part for p in r.get("pairs", [])]
            row["within_seed_correlation"] = _corr(pairs)
        out.append(row)
    return out


def _corr(pairs) -> Optional[float]:
    if len(pairs) < 3:
        return None
    xs = [a for a, _ in pairs] + [b for _, b in pairs]
    m = sum(xs) / len(xs)
    var = sum((x - m) ** 2 for x in xs) / len(xs)
    if var == 0:
        return None
    return sum((a - m) * (b - m) for a, b in pairs) / len(pairs) / var


def decide(rows: List[Dict], threshold: float, limit: float, structural: Dict) -> Dict:
    """Section 6: per estimand the adequate methods at S = 30 and 100, the choice; the negative
    control; the structural zeros."""
    main = [r for r in rows if not r.get("cross") and r["method"] in METHODS and not r["structural_zero"]]
    by_est: Dict[str, Dict] = {}
    for r in main:
        key = f"{r['dgm']}:{r['estimand']}"
        e = by_est.setdefault(key, {m: {"adequate": True, "widths": []} for m in METHODS})
        if r["S"] in (30, 100):
            e[r["method"]]["adequate"] &= r["adequate"]
            if r["width"] is not None:
                e[r["method"]]["widths"].append(r["width"])
    choice = {}
    for key, e in by_est.items():
        ok = {m: sum(v["widths"]) / len(v["widths"]) for m, v in e.items() if v["adequate"] and v["widths"]}
        if not ok:
            choice[key] = {"method": None, "verdict": "descriptive - no method adequate at S = 30 and 100"}
            continue
        best = min(ok, key=ok.get)
        if "percentile" in ok and ok["percentile"] <= 1.02 * ok[best]:
            best = "percentile"
        choice[key] = {"method": best, "adequate": sorted(ok), "verdict": f"{best} (mean width {ok[best]:.4f})"}
    nc = [r for r in rows if r["setting"] == NEGATIVE_CONTROL and r["method"] == "branch_bootstrap"]
    nc_row = nc[0] if nc else None
    return {"choice": choice,
            "negative_control": None if nc_row is None else {
                "setting": NEGATIVE_CONTROL, "coverage": nc_row["coverage_unconditional"],
                "detected": nc_row["coverage_unconditional"] < threshold,
                "within_seed_correlation": nc_row.get("within_seed_correlation"),
                "variance_inflation": nc_row.get("variance_inflation")},
            "structural_zeros_exact": all(structural.values()) if structural else None}


def report(res: Dict, identity: Optional[Dict] = None) -> str:
    d = res["decision"]
    lines = [f"# ADEMP 3 - action-level intervention effects - {res['phase']}", "",
             f"Protocol: docs/validation/ademp3.md (revision 3). {res['reps']} repetitions, {res['bootstrap']} "
             f"resamples, {res['runtime_s']} s. Adequacy threshold {res['threshold']:.4f}; null rejection limit "
             f"{res['null_limit']:.4f}. Engine {((identity or {}).get('commit') or '?')[:12]}.", "",
             "Decision 1 - the interval per estimand (adequate at S = 30 and 100 in every setting):", ""]
    lines += [f"- {k}: {v['verdict']}" for k, v in sorted(d["choice"].items())]
    nc = d["negative_control"]
    if nc:
        lines += ["", f"Decision 4 - negative control ({nc['setting']}): branch bootstrap coverage "
                  f"{nc['coverage']:.4f} - {'detected' if nc['detected'] else 'NOT detected'}; within-seed "
                  f"correlation {nc['within_seed_correlation']}, variance inflation {nc['variance_inflation']}."]
    lines += [f"Structural zeros exact in every repetition: {d['structural_zeros_exact']}.", "",
              "| setting | estimand | method | truth | bias (MCSE) | coverage (uncond.) | width | failures | rejection |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in res["rows"]:
        if r.get("cross"):
            lines.append(f"| {r['setting']} | {r['estimand']} | {r['method']} | {r['truth']:.6g} | | "
                         f"{r['coverage_unconditional']:.4f} | | | |")
            continue
        bias = "-" if r["bias"] is None else f"{r['bias']:+.4f} ({r['bias_mcse']:.4f})"
        width = "-" if r["width"] is None else f"{r['width']:.4f}"
        lines.append(f"| {r['setting']} | {r['estimand']} | {r['method']} | {r['truth']:.6g} | {bias} | "
                     f"{r['coverage_unconditional']:.4f} | {width} | {r['failures']} | "
                     f"{r.get('rejection', '') if r.get('rejection') is None else round(r['rejection'], 4)} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="ADEMP 3 - action-level intervention effects (docs/validation/ademp3.md)")
    p.add_argument("--phase", default="final", choices=["pilot", "final"],
                   help="the data namespace: pilot3 or final3 - never shared")
    p.add_argument("--reps", type=int, default=5000)
    p.add_argument("--bootstrap", type=int, default=2000)
    p.add_argument("--alpha", type=float, default=0.05)
    p.add_argument("--workers", type=int, default=0, help="processes (default: all CPUs)")
    p.add_argument("--json", default=None, help="write the results here")
    p.add_argument("--markdown", default=None, help="write the report here")
    args = p.parse_args()
    identity = __import__("planspiel.identity", fromlist=["x"]).engine_identity()
    out = run(args.reps, args.alpha, args.bootstrap, args.workers or os.cpu_count() or 1, f"{args.phase}3")
    text = report(out, identity)
    print(text[:4000])
    if args.markdown:
        with open(args.markdown, "w") as f:
            f.write(text)
    if args.json:
        with open(args.json, "w") as f:
            json.dump({"engine": identity, **out}, f, indent=1)
    nc = out["decision"]["negative_control"]
    sys.exit(0 if (nc is None or nc["detected"]) and out["decision"]["structural_zeros_exact"] is not False else 1)
