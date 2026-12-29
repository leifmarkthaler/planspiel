"""An independent exact reference for the spread between seeds, and the cases the tests share.

Nothing here is imported from Planspiel, and nothing uses `statistics.variance` or `statistics.stdev`: the
variance is formed twice in `fractions.Fraction` (the usual form and the pairwise form), and a square root is
accepted as a binary64 only when it is certified by exact midpoints - the squares of the midpoints to both
neighbouring binary64 values bracket the exact variance, and at an equality only the neighbour whose stored
significand is even is correct. A decimal square root with many digits is not a certificate: it can sit on the
wrong side of such a midpoint.

    exact_scores(differences, weighting)   the seeds' scores, exact
    spread(differences, weighting)         zero | undetermined | positive-unrepresentable | positive, with the
                                           certified SD and the SE that binary64 gives from it
    rounded_sqrt(v), certify_sqrt(v, r)    the certified conversion
    planning(sd, seeds, delta, alpha, power)
    cases()                                the named inputs, as per-seed values of two agents or as differences

`differences` is {seed: [binary64 matched differences]}: a - b exactly as a comparison forms it.
"""
import math
import struct
from fractions import Fraction
from statistics import NormalDist

WEIGHTINGS = ("seed_weighted", "patient_weighted")
MAX = Fraction(float.fromhex("0x1.fffffffffffffp+1023"))
TINY = 5e-324                                              # the smallest positive binary64
OVERFLOW_MIDPOINT = MAX + Fraction(2) ** 970              # the largest value plus half its step: out of range
NON_FINITE = "non-finite matched difference"
FEW = "fewer than two contributing seeds"
SD_OVERFLOW = "SD beyond binary64"
SD_ZERO = "SD rounds to zero in binary64"
SE_ZERO = "SE rounded to zero"


# ------------------------------------------------------------------------------------------------ binary64
def bits(x):
    return struct.unpack(">Q", struct.pack(">d", x))[0]


def low_bit(x):
    """The low bit of the stored significand."""
    return bits(x) & 1


def steps_between(a, b):
    """How many binary64 steps separate two finite non-negative values."""
    return abs(bits(a) - bits(b))


def certify_sqrt(v, r):
    """Is the binary64 r >= 0 the correctly rounded square root of the rational v >= 0? (certified, why)"""
    if v < 0 or r < 0 or math.isnan(r) or math.isinf(r):
        return False, "not a finite non-negative candidate"
    fr = Fraction(r)
    up = math.nextafter(r, math.inf)
    hi = (fr + Fraction(up)) / 2 if not math.isinf(up) else OVERFLOW_MIDPOINT
    if r == 0.0:
        if v < hi * hi:
            return True, "below the midpoint to the smallest positive value"
        if v == hi * hi:
            return True, "tie at the midpoint to the smallest positive value: zero is even"
        return False, "candidate too small"
    lo = (Fraction(math.nextafter(r, 0.0)) + fr) / 2
    if v < lo * lo:
        return False, "candidate too large"
    if v > hi * hi:
        return False, "candidate too small"
    if v == hi * hi and math.isinf(up):
        return False, "tie at the overflow midpoint: rounds out of range"
    if v == lo * lo or v == hi * hi:
        even = low_bit(r) == 0
        return even, "tie: this neighbour is even" if even else "tie: this neighbour is odd"
    return True, "strictly inside the midpoints"


def rounded_sqrt(v):
    """The correctly rounded binary64 square root of the rational v >= 0, found with integers and certified:
    (value, "ok"), (0.0, "rounds to zero") for a positive v at or below the first midpoint, or (None, "overflow")
    at or above the overflow midpoint."""
    if v < 0:
        raise ValueError("negative")
    if v == 0:
        return 0.0, "ok"
    if v >= OVERFLOW_MIDPOINT * OVERFLOW_MIDPOINT:
        return None, "overflow"
    p, q = v.numerator, v.denominator
    k = max(0, 100 - (p.bit_length() - q.bit_length()) // 2)
    s = math.isqrt((p << (2 * k)) // q)
    try:
        r = float(Fraction(s, 1 << k))
    except OverflowError:
        r = float(MAX)
    for _ in range(8):                                     # the start is within a step or two
        good, why = certify_sqrt(v, r)
        if good:
            return r, ("ok" if r > 0.0 else "rounds to zero")
        if why == "candidate too large" or why == "tie: this neighbour is odd" and r > 0.0 and v == (
                (Fraction(math.nextafter(r, 0.0)) + Fraction(r)) / 2) ** 2:
            r = math.nextafter(r, 0.0)
        else:
            r = math.nextafter(r, math.inf)
    raise AssertionError("no certified square root found")


# ------------------------------------------------------------------------------------------------ scores, spread
def contributing(differences):
    return {s: list(v) for s, v in differences.items() if len(v) > 0}


def has_non_finite(differences):
    return any(math.isnan(x) or math.isinf(x) for v in differences.values() for x in v)


def exact_scores(differences, weighting):
    """(scores, exact estimate): seed means for seed weighting; for patient weighting the linearised
    contributions (D_s - theta n_s) / mean(n) around the exact ratio theta."""
    d = contributing(differences)
    sums = {s: sum((Fraction(x) for x in v), Fraction(0)) for s, v in d.items()}
    counts = {s: len(v) for s, v in d.items()}
    k = len(d)
    if weighting == "seed_weighted":
        u = [sums[s] / counts[s] for s in d]
        return u, sum(u, Fraction(0)) / k
    if weighting != "patient_weighted":
        raise ValueError(weighting)
    theta = sum(sums.values(), Fraction(0)) / sum(counts.values())
    nbar = Fraction(sum(counts.values()), k)
    return [(sums[s] - theta * counts[s]) / nbar for s in d], theta


def variance(u):
    k = len(u)
    m = sum(u, Fraction(0)) / k
    return sum(((x - m) ** 2 for x in u), Fraction(0)) / (k - 1)


def variance_pairwise(u):
    k = len(u)
    return sum(((u[i] - u[j]) ** 2 for i in range(k) for j in range(i + 1, k)), Fraction(0)) / (k * (k - 1))


def _state(u):
    k = len(u)
    out = {"seeds": k, "reason": None, "sd": None, "se": None, "se_certified": None}
    v = variance(u)
    if v != variance_pairwise(u):
        raise AssertionError("the two variance formulas disagree")
    if v == 0:
        return {**out, "state": "zero", "sd": 0.0, "se": 0.0, "se_certified": 0.0}
    sd, status = rounded_sqrt(v)
    if status == "overflow":
        return {**out, "state": "positive-unrepresentable", "reason": SD_OVERFLOW}
    out["sd"] = sd
    if status == "rounds to zero":
        return {**out, "state": "positive-unrepresentable", "reason": SD_ZERO, "se": 0.0}
    out["se"] = se = sd / math.sqrt(k)
    out["se_certified"] = rounded_sqrt(v / k)[0]
    if se == 0.0:
        return {**out, "state": "positive-unrepresentable", "reason": SE_ZERO}
    return {**out, "state": "positive"}


def spread(differences, weighting):
    """The spread of one comparison from its matched differences. A non-finite difference is decided first."""
    if has_non_finite(differences):
        return {"state": "undetermined", "reason": NON_FINITE, "seeds": len(contributing(differences)), "sd": None,
                "se": None, "se_certified": None}
    d = contributing(differences)
    if len(d) < 2:
        return {"state": "undetermined", "reason": FEW, "seeds": len(d), "sd": None, "se": None,
                "se_certified": None}
    return _state(exact_scores(d, weighting)[0])


def spread_of_totals(clusters, weighting):
    """What (total, count) pairs alone can establish: the supplied totals read as exact rationals."""
    use = [(t, n) for t, n in clusters if n > 0]
    if any(math.isnan(t) or math.isinf(t) for t, _ in use):
        return {"state": "undetermined", "reason": "non-finite supplied total", "seeds": len(use), "sd": None,
                "se": None, "se_certified": None}
    if len(use) < 2:
        return {"state": "undetermined", "reason": FEW, "seeds": len(use), "sd": None, "se": None,
                "se_certified": None}
    k = len(use)
    if weighting == "seed_weighted":
        u = [Fraction(t) / n for t, n in use]
    else:
        theta = sum((Fraction(t) for t, _ in use), Fraction(0)) / sum(n for _, n in use)
        nbar = Fraction(sum(n for _, n in use), k)
        u = [(Fraction(t) - theta * n) / nbar for t, n in use]
    return _state(u)


def planning(sd, seeds, delta, alpha, power):
    """(seeds needed, enough, why not): ceil((z (SD / |delta|))^2), dividing first, at least 2."""
    z = NormalDist().inv_cdf(1 - alpha / 2) + NormalDist().inv_cdf(power)
    try:
        need = max(2, math.ceil((z * (sd / abs(delta))) ** 2))
    except OverflowError:
        return None, False, "planning count beyond binary64"
    return need, seeds >= need, None


# ------------------------------------------------------------------------------------------------ the cases
S30 = range(30)
SIZES = (3, 9, 8, 11, 10)


def eights_and_nines(s):
    """24 seeds of 8 subjects, then 6 of 9."""
    return 8 if s < 24 else 9


def five_sizes(s):
    """Sizes 3, 9, 8, 11, 10, repeated."""
    return SIZES[s % 5]


def eight(s):
    return 8


def constant(a, b, size, seeds=S30):
    return {"a": {s: [a] * size(s) for s in seeds}, "b": {s: [b] * size(s) for s in seeds}}


def differences_of(case):
    if "differences" in case:
        return {s: list(v) for s, v in case["differences"].items()}
    return {s: [x - y for x, y in zip(case["a"][s], case["b"][s])] for s in case["a"]}


def as_two_agents(case):
    """A case given as differences becomes A = d, B = 0, so that a - b is the same binary64."""
    if "a" in case:
        return case["a"], case["b"]
    d = case["differences"]
    return d, {s: [0.0] * len(v) for s, v in d.items()}


def cases():
    """{name: case}. `state` is the expected state under both weightings, `totals` the state the totals alone
    show where that differs, `delta` a minimal difference for planning, `sd` an approximate SD per weighting
    for orientation (the tests compare with the certified value, not with this)."""
    c = {}

    def add(name, data, state, **extra):
        c[name] = {**data, "state": state, **extra}

    def diffs(d):
        return {"differences": {s: list(v) for s, v in d.items()}}

    # every seed has exactly the same contrast, built from values binary64 cannot store exactly
    for lname, lay in (("eights_and_nines", eights_and_nines), ("five_sizes", five_sizes)):
        for vname, (a, b) in (("1.2-1.0", (1.2, 1.0)), ("0.2-0.0", (0.2, 0.0))):
            add(f"constant.{lname}.{vname}", constant(a, b, lay), "zero", delta=0.1)
    add("constant.exact.equal", constant(1.5, 1.0, eight), "zero", theta=Fraction(1, 2))
    add("constant.exact.unequal", constant(1.5, 1.0, five_sizes), "zero", theta=Fraction(1, 2))
    add("constant.0.7-0.4", constant(0.7, 0.4, eight), "zero")
    # equal seed means from unequal 0/1 values: 7 of 10 and 63 of 90
    a710 = {s: ([1.0] * 7 + [0.0] * 3 if s % 2 == 0 else [1.0] * 63 + [0.0] * 27) for s in S30}
    add("equal_means.7_of_10.63_of_90", {"a": a710, "b": {s: [0.0] * len(v) for s, v in a710.items()}}, "zero",
        theta=Fraction(7, 10))
    add("equal_means.shifted_reference", {"a": {s: [x + (s % 3) for x in v] for s, v in a710.items()},
                                          "b": {s: [float(s % 3)] * len(v) for s, v in a710.items()}}, "zero",
        theta=Fraction(7, 10))
    same = {s: [1.0 + 0.1 * i for i in range(five_sizes(s))] for s in S30}
    add("no_contrast", {"a": same, "b": {s: list(v) for s, v in same.items()}}, "zero", theta=Fraction(0))

    # real variation, however small, is kept
    add("varying.0.2_pm_1e-9", diffs({s: [0.2 + (1e-9 if s % 2 == 0 else -1e-9)] * 8 for s in S30}), "positive")
    add("varying.10000_pm_1e-9", diffs({s: [10000 + (1e-9 if s % 2 == 0 else -1e-9)] * 8 for s in S30}),
        "positive")
    add("varying.2^-50.equal", diffs({s: [2.0 ** -50 * (1 + s % 3)] * 8 for s in S30}), "positive")
    add("varying.2^-50.five_sizes", diffs({s: [2.0 ** -50 * (1 + s % 3)] * five_sizes(s) for s in S30}),
        "positive", sd={"seed_weighted": 7.4e-16, "patient_weighted": 7.8e-16})
    for lname, lay, sds in (("equal", eight, (2.82301e-17, 2.82301e-17)),
                            ("five_sizes", five_sizes, (2.82301e-17, 2.98146e-17))):
        add(f"varying.two_steps.{lname}", {"a": {s: [1.2 if s % 2 == 0 else 0.2] * lay(s) for s in S30},
                                           "b": {s: [1.0 if s % 2 == 0 else 0.0] * lay(s) for s in S30}},
            "positive", sd=dict(zip(WEIGHTINGS, sds)))
    step = math.nextafter(0.2, 1.0)
    add("varying.one_step_in_one_seed",
        diffs({**{s: [0.2] * (3 + s % 5) for s in range(29)}, 29: [0.2, 0.2, 0.2, 0.2, step]}), "positive",
        sd={"seed_weighted": 1.01349e-18, "patient_weighted": 1.02806e-18})

    # what totals alone cannot show
    up = math.nextafter(1.0, 2.0)
    add("hidden_in_totals.two_seeds", diffs({0: [1.0, 1.0], 1: [1.0, up]}), "positive", totals="zero")
    add("invented_by_totals", diffs({0: [0.1], 1: [0.1, 0.1, 0.1]}), "zero", totals="positive")
    add("hidden_in_totals.30_seeds", diffs({s: ([1.0, 1.0] if s % 2 == 0 else [1.0, up]) for s in S30}),
        "positive", totals="zero", sd={w: 5.64601e-17 for w in WEIGHTINGS})
    add("hidden_in_totals.30_seeds.times_2^24",
        diffs({s: ([2.0 ** 24, 2.0 ** 24] if s % 2 == 0 else [2.0 ** 24, up * 2.0 ** 24]) for s in S30}),
        "positive", totals="zero", sd={w: 9.47244e-10 for w in WEIGHTINGS})

    # the ends of the binary64 range
    add("range.near_1e-200", diffs({s: [(1 + s % 3) * 1e-200] * 4 for s in S30}), "positive")
    add("range.near_1e200", diffs({s: [(1 + s % 3) * 1e200] * 4 for s in S30}), "positive")
    add("range.sd_below_half_the_smallest", diffs({**{s: [0.0] * 4 for s in range(29)}, 29: [0.0, 0.0, 0.0, TINY]}),
        "positive-unrepresentable", reason=SD_ZERO)
    add("range.se_rounds_to_zero", diffs({s: [TINY * (s % 2)] for s in S30}), "positive-unrepresentable",
        reason=SE_ZERO)
    add("range.sd_overflows", diffs({0: [1.7e308], 1: [-1.7e308]}), "positive-unrepresentable", reason=SD_OVERFLOW)
    add("range.bounds_coincide_at_2^24",
        diffs({s: [2.0 ** 24 if s % 2 == 0 else math.nextafter(2.0 ** 24, math.inf)] for s in S30}), "positive",
        zero_width=True)
    add("range.bounds_differ_below_half_a_step",
        diffs({s: [1 - 2.0 ** -52 if s % 2 == 0 else 1 + 2.0 ** -52] for s in S30}), "positive", zero_width=False,
        bounds=("0x1.fffffffffffffp-1", "0x1.0000000000000p+0"))
    add("range.bounds_overflow", diffs({0: [1.2e308], 1: [-1.0e308]}), "positive",
        interval_reason="bounds beyond binary64")
    a = 2.0 ** -200
    b = math.nextafter(a, 1.0)
    add("range.midpoint_tie", diffs({0: [0.0, 0.0], 1: [a, b], 2: [2 * a, 2 * b]}), "positive", sd_exact=a,
        wrong_neighbour=b)
    add("range.pm_1e200", diffs({s: [1e200 if s % 2 == 0 else -1e200] for s in S30}), "positive", delta=1.0,
        need=None, sd={w: 1.0171e200 for w in WEIGHTINGS})
    add("range.pm_1e308", diffs({s: [1e308 if s % 2 == 0 else -1e308] for s in S30}), "positive", delta=1e308,
        need=9, sd={w: 1.0171e308 for w in WEIGHTINGS})

    # fewer than two contributing seeds
    add("one_seed", diffs({0: [0.2, 0.2, 0.2]}), "undetermined", reason=FEW)
    add("second_seed_empty", diffs({0: [0.2, 0.2], 1: []}), "undetermined", reason=FEW)

    # differences without an exact value (given as differences; an outcome itself may not be non-finite)
    add("non_finite.nan", diffs({0: [0.2, float("nan")], 1: [0.2, 0.2]}), "undetermined", reason=NON_FINITE)
    add("non_finite.infinity", diffs({0: [0.2, float("inf")], 1: [0.2, 0.2]}), "undetermined", reason=NON_FINITE)
    add("non_finite.both_infinities", diffs({0: [float("inf"), float("-inf")], 1: [0.2, 0.2]}), "undetermined",
        reason=NON_FINITE)
    return c


def finite(case):
    return not has_non_finite(differences_of(case))


# ------------------------------------------------------------------------------------------------ test helpers
def producer():
    """The identity of this test process's own engine - what a record constructed here names as its producer."""
    from planspiel import identity
    return identity.engine_identity()


def recorded(row, ident=None):
    """A constructed world as a complete, identified record - what the comparison functions admit (S12 G6): an id
    (from its agent and configuration unless it has one or `ident` is given) and, for a complete world, its final
    state in a step whose decision record names this process's producer. A world constructed with `steps: []`
    and its state in `start` gets one such step; steps that are there get the record they lack. The final state,
    and so every number read from the row, is the same. A world that did not complete is left as it is."""
    import json
    out = dict(row)
    if "id" not in out:
        out["id"] = ident or f"{out.get('agent')}|{json.dumps(out.get('config'), sort_keys=True, default=str)}"
    if out.get("ok"):
        steps = out.get("steps") or [{"state": out.get("start")}]
        out["steps"] = [s if "record" in s else {**s, "record": {"decision": n, "engine": producer()}}
                        for n, s in enumerate(steps, 1)]
    return out


def engine(kind="grade", better="higher"):
    import types
    m = types.ModuleType("spread")
    m.METRICS = {"y": {"kind": kind, "better": better}}
    m.outcome = lambda state, pid: dict(state["patients"][pid])
    return m


def rows(a, b, names=("A", "B"), ok=None):
    """One world per seed and agent from {seed: [values]} (or {seed: {subject: value}})."""
    out = []
    for agent, by_seed in zip(names, (a, b)):
        for seed, vals in by_seed.items():
            vals = vals if isinstance(vals, dict) else {f"p{i}": v for i, v in enumerate(vals)}
            final = {"patients": {pid: {"y": v} for pid, v in vals.items()}}
            out.append(recorded({"method": "original", "agent": agent, "ok": (ok or {}).get((agent, seed), True),
                                 "config": {"seed": seed}, "start": final, "steps": []}))
    return out


def attempt(fn):
    """(result, None), or (None, 'ErrorType: message') when an arithmetic or other error escapes."""
    try:
        return fn(), None
    except Exception as e:                                  # noqa: BLE001 - the escape itself is what is reported
        return None, f"{type(e).__name__}: {e}"


class Checks:
    """Every comparison of a test is made and counted; the test fails once, at the end, naming each one that did
    not hold with the expected and the observed value. `planned` makes an empty or shortened test fail."""

    def __init__(self, label=""):
        self.label, self.n, self.failed = label, 0, []

    def eq(self, what, observed, expected):
        self.n += 1
        same = observed is expected if expected is None or isinstance(expected, bool) else (
            type(observed) is not bool and observed == expected)
        if not same:
            self.failed.append(f"{what}: expected {expected!r}, observed {observed!r}")
        return same

    def true(self, what, condition, observed=""):
        self.n += 1
        if condition is not True:
            self.failed.append(f"{what}: does not hold" + (f" (observed {observed!r})" if observed != "" else ""))
        return condition is True

    def done(self, planned):
        print(f"checks {self.label}: {self.n} made, {planned} planned, {len(self.failed)} failed")
        assert not self.failed, f"{self.label}: {len(self.failed)} of {self.n} checks failed\n  " + "\n  ".join(
            self.failed)
        assert self.n == planned, f"{self.label}: {self.n} checks made, {planned} planned"
