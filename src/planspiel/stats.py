"""
Paired comparisons of agents - the statistics of an experiment's outcomes.

Agents in an experiment meet the same patients: the same seed and world
configuration give the same patients with the same hidden courses (common
random numbers), until the agents' decisions make them differ. So a
comparison is paired: per patient, agent minus reference.

    paired(rows, engine, agent, reference, metric)   one comparison
    compare(rows, engine, analysis, agents)          the experiment's comparisons

Per comparison:

  difference   the estimand (below) of the paired differences (a flag: the
               difference of rates; a time: only patients for whom both
               reached it - how many reached it under each is reported beside it)
  CI           (1 - alpha) bootstrap interval over seeds (below)
  favours      which agent the difference favours, by the metric's direction
               (METRICS "better"), when the interval excludes 0 (full precision)
  sizing       the seeds needed to detect the stated minimal difference
               (planning, below) - a pilot sizes the real experiment
  denominators attempted / complete worlds per agent, matched and lost worlds,
               subjects present under one agent only

Only complete worlds are compared (every run succeeded, the world ended);
how many original worlds of the two agents were incomplete and left out is
reported with each comparison (incomplete_worlds) - a world that fails under
one agent more often than under the other biases the comparison.

Kinds compared: time, grade, count, flag. Not compared: category, truth (the
hidden state - the same across agents at the start), label.

The analysis is fixed before the experiment runs (its `analysis:` section):
the primary outcome, the reference agent, the primary contrasts, the
minimal difference that matters. Its digest goes into the summary. A
primary family of more than one contrast gets Bonferroni simultaneous
intervals (alpha / m each); per-world and every other comparison are
exploratory, without correction. "favours" is an inferential conclusion -
only with an interval that excludes 0, is not of zero width, from at least
FEW_SEEDS seeds; otherwise only the descriptive direction is reported.

Estimands (Analysis.estimand - fixed before the run, in its digest):

  patient_weighted (default)  sum of all paired differences / number of pairs:
                              the effect on the average simulated patient - a
                              ratio estimator when seeds contribute unequal
                              numbers of pairs
  seed_weighted               the mean over seeds of each seed's mean
                              difference: the average effect per simulated world

The two agree only when every seed contributes as many pairs. Point
estimate, interval and sizing always target the same estimand.

Inference: a percentile bootstrap over seeds (whole seeds resampled - the
patients of one seed share a world; their configurations and both agents are
resampled together, the pair stays intact), `reps` resamples from a fixed RNG
seed (`percentile_interval`: scipy.stats.bootstrap on numpy's PCG64, seed 0 unless
given), quantiles by linear interpolation (Hyndman-Fan type 7). Values are kept
at full precision; only the report rounds. Fewer than FEW_SEEDS seeds is
flagged: an interval is computable from two seeds but is weak evidence; an
interval of width 0 (every resample equal) is flagged as degenerate - not
demonstrated certainty.

Sizing is a planning tool (normal approximation), not a guarantee: for
seed_weighted from the SD of the per-seed means, for patient_weighted from
the SD of the seeds' linearised contributions (D_s - theta N_s) / mean(N) -
an approximation for a ratio estimator (simulation-based power is the better
tool and not built yet). A pilot without variation between seeds gives no
size ("indeterminate"), not the minimum.

The spread between seeds is decided exactly (`spread`): the seeds' scores are
formed in rational arithmetic from the matched differences, before any rounded
total exists, and no tolerance is involved. Exactly the same contrast in every
seed is zero spread: no seed count, no "favours", and a t interval whose two
ends are the estimate - the data say nothing about the uncertainty between
seeds. Any exact difference between seeds, even one floating-point step, is
real variation and is used as computed. A comparison records the state
(between_seed_spread: zero, positive, undetermined, positive-unrepresentable),
its basis and, where there is no interval, the reason. Three notions stay
apart: zero spread, a degenerate bootstrap (every resample equal) and a
zero-width interval (its two computed ends coincide).

Times compare only patients who reached the event under both agents - a
conditional, descriptive subset, not the overall policy effect: a policy that
treats more patients can look slower among those both treated. How many
reached it under each agent is reported beside it.
"""
import math
import random
import statistics
from fractions import Fraction
from statistics import NormalDist
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .scenarios import checked_outcome, subjects

COMPARED = ("time", "grade", "count", "flag")
BOOTSTRAP = 2000
RNG_SEED = 0
FEW_SEEDS = 10
ESTIMANDS = ("patient_weighted", "seed_weighted")
QUANTILE = "linear interpolation between order statistics (Hyndman-Fan type 7)"

Cluster = Tuple[float, int]          # (sum of the seed's values, how many)


def _value(v):
    if v is None:
        return None
    v = float(v)
    if not math.isfinite(v):
        raise ValueError(f"a non-finite outcome value {v!r}")
    return v


# ---------------------------------------------------------------- sums, and what cannot be computed

SUM_BEYOND = "an intermediate sum exceeds binary64"
NON_FINITE_VALUE = "non-finite value"
REPLICATE_UNAVAILABLE = "bootstrap replicate unavailable"
QUANTILE_NOT_FINITE = "quantile not finite"
BCA_NOT_FINITE = "BCa adjustment not finite"
JACKKNIFE_UNAVAILABLE = "jackknife estimate unavailable"
ESTIMATE_UNAVAILABLE = "estimate unavailable"


class Unavailable(ArithmeticError):
    """A quantity that cannot be computed as a finite binary64. `reason` says why. The functions that add
    (`total`, `clusters_of`, `estimate`) and the bootstrap functions raise it instead of returning a number
    that is not finite; a comparison, a descriptive table and a benchmark repetition catch it and record the
    quantity as null with the reason beside it - each quantity on its own."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def total(values) -> float:
    """The exact sum of the values, correctly rounded (math.fsum), in the order given. Raises Unavailable when a
    value is not finite, or when the sum leaves binary64 on the way - which depends on the order: the order is
    the caller's and is not changed to avoid it."""
    values = list(values)
    try:
        s = math.fsum(values)
    except (OverflowError, ValueError):
        s = float("nan")
    if math.isfinite(s):
        return s
    raise Unavailable(SUM_BEYOND if all(math.isfinite(v) for v in values) else NON_FINITE_VALUE)


# ---------------------------------------------------------------- the one cluster bootstrap

def quantile(xs: Sequence[float], q: float) -> float:
    """The q-quantile of sorted values, linear between order statistics (type 7). Raises Unavailable when the
    interpolation is not finite (two finite neighbours can be further apart than binary64 holds)."""
    if not xs:
        raise ValueError("no values")
    h = (len(xs) - 1) * q
    lo = math.floor(h)
    value = xs[lo] + (h - lo) * (xs[min(lo + 1, len(xs) - 1)] - xs[lo])
    if not math.isfinite(value):
        raise Unavailable(QUANTILE_NOT_FINITE)
    return value


def estimate(clusters: Sequence[Cluster], estimand: str = "patient_weighted") -> float:
    """The estimand from per-seed (sum, count): patient_weighted sum/sum,
    seed_weighted the mean of the seeds' means. Exact sums (`total`), in the order of the clusters; raises
    Unavailable where a sum cannot be formed."""
    if estimand not in ESTIMANDS:
        raise ValueError(f"estimand {estimand!r} - one of {ESTIMANDS}")
    if estimand == "patient_weighted":
        value = total(d for d, _ in clusters) / total(n for _, n in clusters)
    else:
        value = total(d / n for d, n in clusters) / len(clusters)
    if not math.isfinite(value):
        raise Unavailable(SUM_BEYOND)
    return value


def bootstrap_details(clusters: Sequence[Cluster], estimand: str = "patient_weighted", reps: int = BOOTSTRAP,
                      rng_seed: int = RNG_SEED) -> Optional[Dict]:
    """The earlier bootstrap (Python's generator, exact sums) with its account - kept for comparing the two
    generators and as an independent control; since 0.5.5 no comparison, table or benchmark reports it
    (they use `percentile_interval`). {requested, failed, distribution, reason}; None with fewer than two
    clusters. Every one of the `reps` resamples of whole clusters is drawn and its estimand computed. The
    distribution is valid only when all of them are finite: then `distribution` is the sorted list, repeated
    values included. If any replicate cannot be computed, `distribution` is None and `reason` says so - no
    replicate is removed, replaced or redrawn, and what remains is not a distribution to take quantiles of."""
    clusters = [c for c in clusters if c[1] > 0]
    k = len(clusters)
    if k < 2:
        return None
    rng, idx, out, failed = random.Random(rng_seed), range(k), [], 0
    for _ in range(reps):
        try:
            out.append(estimate([clusters[i] for i in rng.choices(idx, k=k)], estimand))
        except Unavailable:
            failed += 1
    if failed:
        return {"requested": reps, "failed": failed, "distribution": None, "reason": REPLICATE_UNAVAILABLE}
    out.sort()
    return {"requested": reps, "failed": 0, "distribution": out, "reason": None}


def bootstrap_distribution(clusters: Sequence[Cluster], estimand: str = "patient_weighted", reps: int = BOOTSTRAP,
                           rng_seed: int = RNG_SEED) -> Optional[List[float]]:
    """The estimand over `reps` resamples of whole clusters, sorted; None with
    fewer than two clusters. Raises Unavailable when any replicate cannot be computed (`bootstrap_details`
    gives the count)."""
    details = bootstrap_details(clusters, estimand, reps, rng_seed)
    if details is None:
        return None
    if details["distribution"] is None:
        raise Unavailable(details["reason"])
    return details["distribution"]


def cluster_bootstrap(clusters: Sequence[Cluster], estimand: str = "patient_weighted", alpha: float = 0.05,
                      reps: int = BOOTSTRAP, rng_seed: int = RNG_SEED) -> Optional[List[float]]:
    """A (1 - alpha) percentile interval, resampling whole clusters with the earlier bootstrap (Python's
    generator - see `bootstrap_details`); None with fewer than two clusters. Full precision. Not what a result
    reports since 0.5.5: that is `percentile_interval`. Raises Unavailable when the distribution is
    not valid or a quantile is not finite."""
    if not 0 < alpha < 1:
        raise ValueError(f"alpha {alpha} - between 0 and 1")
    dist = bootstrap_distribution(clusters, estimand, reps, rng_seed)
    if dist is None:
        return None
    return [quantile(dist, alpha / 2), quantile(dist, 1 - alpha / 2)]


def bca_interval(clusters: Sequence[Cluster], estimand: str = "patient_weighted", alpha: float = 0.05,
                 reps: int = BOOTSTRAP, rng_seed: int = RNG_SEED,
                 dist: Optional[List[float]] = None) -> Optional[List[float]]:
    """Bias-corrected and accelerated cluster bootstrap (Efron 1987): the
    percentile interval's quantiles shifted by the bias z0 (the share of
    resamples below the estimate) and the acceleration a (the skewness of the
    seed jackknife). `dist`: a bootstrap distribution already drawn for the
    same clusters (it is shared with the percentile interval). Not the default -
    evaluated by the benchmark (docs/validation/ademp.md). Raises Unavailable when the distribution is not
    valid, a jackknife estimate cannot be formed, or the adjustment or a quantile is not finite - the percentile
    interval of the same distribution does not depend on any of that."""
    clusters = [c for c in clusters if c[1] > 0]
    dist = dist if dist is not None else bootstrap_distribution(clusters, estimand, reps, rng_seed)
    if dist is None:
        return None
    if degenerate(dist):
        return [dist[0], dist[0]]                      # degenerate - every resample equal
    theta = estimate(clusters, estimand)
    below = sum(1 for x in dist if x < theta) + 0.5 * sum(1 for x in dist if x == theta)
    share = min(max(below / len(dist), 0.5 / len(dist)), 1 - 0.5 / len(dist))
    nd = NormalDist()
    z0 = nd.inv_cdf(share)
    try:
        jack = [estimate(clusters[:i] + clusters[i + 1:], estimand) for i in range(len(clusters))]
    except Unavailable:
        raise Unavailable(JACKKNIFE_UNAVAILABLE) from None
    try:
        mean = sum(jack) / len(jack)
        num = sum((mean - j) ** 3 for j in jack)
        den = 6 * sum((mean - j) ** 2 for j in jack) ** 1.5
        a = num / den if den else 0.0
        probabilities = []
        for q in (alpha / 2, 1 - alpha / 2):
            z = nd.inv_cdf(q)
            probabilities.append(min(max(nd.cdf(z0 + (z0 + z) / (1 - a * (z0 + z))), 0.0), 1.0))
    except (OverflowError, ZeroDivisionError, ValueError):
        raise Unavailable(BCA_NOT_FINITE) from None
    if not all(math.isfinite(p) for p in probabilities):
        raise Unavailable(BCA_NOT_FINITE)
    return [quantile(dist, p) for p in probabilities]


# ---------------------------------------------------------------- the percentile interval on SciPy with PCG64
# The comparison (`paired`) takes its percentile interval from it. The helpers above (Python's generator) are
# kept for the comparison of the two generators and as independent controls; no comparison reports them.

SCIPY_QUANTILE = "SciPy percentile method (linear interpolation between order statistics, Hyndman-Fan type 7)"


def _bootstrap_seed(value) -> int:
    """The seed of the percentile bootstrap as given at the statistical boundary: a non-negative integer, not a
    boolean - the rule of `percentile_interval`. Raises ValueError otherwise."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"bootstrap seed {value!r} - a non-negative integer")
    return value


BATCH = 500                                           # resamples evaluated at a time: memory ~ BATCH x seeds
PCG64_GENERATOR = "numpy.random.Generator(numpy.random.PCG64)"
PERCENTILE_METHOD = "percentile bootstrap over seeds (scipy.stats.bootstrap)"


def degenerate(distribution) -> bool:
    """Every replicate equal: the minimum of the distribution is its maximum. A property of the distribution -
    never a comparison of the first and the last element of a list that may not be sorted, and not the same as
    an interval of zero width."""
    values = list(distribution)
    return bool(values) and min(values) == max(values)


class PercentileResult:
    """What `percentile_interval` returns.

    interval             [lower, upper] at the level asked for, as SciPy computed it, or None with `reason`
    linear_endpoints     the two ends by explicit linear interpolation between order statistics of the sorted
                         copy (`quantile`, at alpha / 2 and 1 - alpha / 2); the same where an end falls on a
                         replicate, possibly different in the last digits where it is interpolated; None
                         without a valid distribution
    distribution_sorted  the replicates as a sorted list of floats (a copy), or None when the distribution is
                         not valid
    degenerate           `degenerate(distribution_sorted)`; False without a valid distribution
    zero_width           the two ends coincide; False without an interval
    reason               None, or why there is no interval
    seeds                contributing seeds (count > 0)
    requested, failed    resamples asked for, and how many of them are not finite
    settings             generator, seed, reps, batch, alpha, estimand, the numpy and scipy versions, the method,
                         and whether the resamples were reused from an earlier result
    raw                  the SciPy result, unmodified - it can hold values that are not finite and is never part
                         of `record()`. It is the caller's to read. Reuse does not trust it: the result keeps a
                         private, read-only copy of the replicates as they were drawn, reads another level from
                         that copy, and refuses if `raw` no longer holds the same replicates. The copy lives
                         as long as the result object and is not saved

    `record()` is what may be saved: plain values, strict JSON, without `raw` and without the distribution."""

    __slots__ = ("interval", "linear_endpoints", "distribution_sorted", "degenerate", "zero_width", "reason",
                 "seeds", "requested", "failed", "settings", "raw", "_inputs", "_drawn")

    def __init__(self, **fields):
        for name in self.__slots__:
            setattr(self, name, fields.get(name))

    def record(self) -> Dict:
        return {"interval": None if self.interval is None else list(self.interval),
                "linear_endpoints": None if self.linear_endpoints is None else list(self.linear_endpoints),
                "degenerate": self.degenerate,
                "zero_width": self.zero_width, "reason": self.reason, "seeds": self.seeds,
                "requested": self.requested, "failed": self.failed, "settings": dict(self.settings)}


def percentile_interval(clusters: Sequence[Cluster], estimand: str = "patient_weighted", alpha: float = 0.05,
                        reps: int = BOOTSTRAP, seed: int = RNG_SEED, batch: int = BATCH,
                        reuse: Optional[PercentileResult] = None) -> PercentileResult:
    """The (1 - alpha) percentile bootstrap interval over seeds: whole seeds resampled, each seed's total and
    size together (`scipy.stats.bootstrap`, paired, the statistic evaluated on `batch` resamples at a time),
    with `numpy.random.Generator(PCG64(seed))` made for this call - no shared generator is touched and the
    caller's clusters are not changed. A cluster's size is a number of subjects: a non-negative whole number up to
    2**53 (an int, a NumPy integer, or a float that is exactly a whole number; no other type, not a boolean). Sizes are checked first; a
    size of zero is an empty seed and is dropped, its total unused; any other size that is not a whole number of
    subjects raises ValueError before anything is drawn. The clusters are used in the order given.

    No interval, with `reason`: fewer than two contributing seeds; a total or a size that is not finite (nothing
    is drawn); a replicate that is not finite - the distribution is then not valid, whatever its two nominal
    quantiles are, and nothing is removed or redrawn; an end that is not finite.

    `reuse`: an earlier result of this function for exactly the same clusters in the same order, estimand,
    `reps`, `batch` and `seed`. Only `alpha` may differ: the interval at the new level is read from the same
    resamples as they were drawn and nothing is drawn anew. Reuse checks two things - the inputs, and that the
    public `raw` still holds the ordered replicates of the protected copy - and derives the new result from the
    protected values. Anything else raises ValueError: a different input, a changed `raw`, an object that is
    not such a result, and any `reuse` given with a size that is not finite (it cannot match an earlier draw).
    `settings["reused"]` is true only where the replicates were in fact reused. Other public fields of the
    earlier result (its interval, sorted copy, reason, settings) are not read and may be changed freely.

    numpy and scipy are imported here, not with the module. The estimate of a comparison is not computed here
    and does not depend on the vectorised statistic."""
    if estimand not in ESTIMANDS:
        raise ValueError(f"estimand {estimand!r} - one of {ESTIMANDS}")
    if not 0 < alpha < 1:
        raise ValueError(f"alpha {alpha} - between 0 and 1")
    for name, value in (("reps", reps), ("batch", batch)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"{name} {value!r} - a positive integer")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError(f"seed {seed!r} - a non-negative integer")
    import dataclasses
    import warnings
    import numpy
    import scipy
    from scipy.stats import bootstrap
    # sizes first: before an empty seed is dropped and before reuse is considered
    sized, size_not_finite = [], False
    for d, n in clusters:
        count = _subject_count(n)
        if count is None:
            size_not_finite = True
        elif count > 0:                               # only a genuine zero is an empty seed; its total is unused
            sized.append((d, count))
    use, total_not_finite = [], False
    for d, count in sized:
        try:
            value = float(d)
        except OverflowError:                         # an integer total that binary64 cannot hold
            value = float("nan")
        total_not_finite = total_not_finite or not math.isfinite(value)
        use.append((value, float(count)))
    inputs = (estimand, reps, batch, seed, tuple(d for d, _ in use), tuple(n for _, n in use))
    settings = {"generator": PCG64_GENERATOR, "seed": seed, "reps": reps, "batch": batch, "alpha": alpha,
                "estimand": estimand, "numpy": numpy.__version__, "scipy": scipy.__version__,
                "method": PERCENTILE_METHOD, "reused": reuse is not None}
    out = {"interval": None, "linear_endpoints": None, "distribution_sorted": None, "degenerate": False,
           "zero_width": False, "reason": None, "seeds": len(use), "requested": reps, "failed": 0,
           "settings": settings, "raw": None, "_inputs": inputs, "_drawn": None}
    if size_not_finite:                               # never a missing seed, never an interval; nothing is drawn
        if reuse is not None:                         # and it cannot match an earlier draw: no reuse is recorded
            raise ValueError("reuse: a cluster's size that is not finite cannot match the clusters of an "
                             "earlier result - call without reuse")
        return PercentileResult(**{**out, "reason": NON_FINITE_VALUE})
    drawn = None
    if reuse is not None:
        if not isinstance(reuse, PercentileResult) or reuse.raw is None or reuse._drawn is None:
            raise ValueError("reuse: a result of percentile_interval that holds its resamples")
        if reuse._inputs != inputs:
            raise ValueError("reuse: only alpha may differ - the clusters and their order, the estimand, reps, "
                             "batch and seed must be those of the earlier result")
        drawn = reuse._drawn                          # the replicates as they were drawn: a private, read-only copy
        public = getattr(reuse.raw, "bootstrap_distribution", None)
        if not (isinstance(public, numpy.ndarray) and public.shape == drawn.shape and public.dtype == drawn.dtype
                and public.tobytes() == drawn.tobytes()):
            raise ValueError("reuse: the raw result of the earlier call was changed after it was returned - its "
                             "replicates are no longer the ones that were drawn; call without reuse to draw again")
    if len(use) < 2:
        return PercentileResult(**{**out, "reason": FEW_CONTRIBUTING})
    if total_not_finite:
        return PercentileResult(**{**out, "reason": NON_FINITE_VALUE})
    totals = numpy.array([d for d, _ in use], dtype=numpy.float64)
    sizes = numpy.array([n for _, n in use], dtype=numpy.float64)

    def statistic(d, n, axis=-1):
        if estimand == "patient_weighted":
            return d.sum(axis=axis) / n.sum(axis=axis)
        return (d / n).mean(axis=axis)

    earlier = None
    if drawn is not None:                             # SciPy reads the private original, in its order and number
        earlier = dataclasses.replace(reuse.raw, bootstrap_distribution=drawn.copy())
    with warnings.catch_warnings(), numpy.errstate(all="ignore"):
        warnings.simplefilter("ignore")               # a replicate that overflows is counted below, not announced
        raw = bootstrap((totals, sizes), statistic, paired=True, vectorized=True, method="percentile",
                        confidence_level=1 - alpha, n_resamples=0 if earlier is not None else reps, batch=batch,
                        bootstrap_result=earlier, rng=numpy.random.Generator(numpy.random.PCG64(seed)))
    out["raw"] = raw
    replicates = numpy.array(raw.bootstrap_distribution, dtype=numpy.float64)      # this result's own copy
    replicates.setflags(write=False)
    out["_drawn"] = replicates
    failed = int((~numpy.isfinite(replicates)).sum())
    if failed:                                        # not a distribution to take quantiles of
        return PercentileResult(**{**out, "failed": failed, "reason": REPLICATE_UNAVAILABLE})
    ordered = sorted(float(x) for x in replicates)
    interval = [float(raw.confidence_interval.low), float(raw.confidence_interval.high)]
    if not all(math.isfinite(x) for x in interval):
        return PercentileResult(**{**out, "distribution_sorted": ordered, "degenerate": degenerate(ordered),
                                   "reason": QUANTILE_NOT_FINITE})
    try:                                              # the same ends by this module's own linear interpolation
        linear = [quantile(ordered, alpha / 2), quantile(ordered, 1 - alpha / 2)]
    except Unavailable:
        linear = None
    return PercentileResult(**{**out, "interval": interval, "linear_endpoints": linear, "distribution_sorted": ordered,
                               "degenerate": degenerate(ordered), "zero_width": interval[0] == interval[1]})


def _subject_count(n) -> Optional[int]:
    """A cluster's size as a number of subjects. The supported types are decided first, before any conversion:
    an int or a NumPy integer (signed or unsigned, by its dtype kind), or a float (Python's or NumPy's) whose value is exactly a whole number - callers
    carry sizes in these forms. A boolean, a Fraction, a Decimal, a NumPy duration or date (a duration is an instance
    of numpy.integer, but not a count) or any other type is refused outright, whatever its value. Returns the count, or None for a float that is not finite (the caller's non-finite route). A
    fraction, a negative number or a count above 2**53 raises ValueError. 2**53 is a deliberately conservative
    limit: the end of the range in which binary64 holds every consecutive whole number (larger whole numbers can
    be representable, but not all of them). No tolerance; the conversions made here are exact."""
    import numpy
    refused = ValueError(f"a cluster's size {n!r} - a whole number of subjects, not {type(n).__name__}")
    if isinstance(n, numpy.generic):                  # a NumPy scalar: by its kind, never by its class - a duration
        kind = n.dtype.kind                           # (kind 'm') is an instance of numpy.integer
        if kind in "iu":
            count = int(n)                            # exact
            as_float = None
        elif kind == "f" and n.dtype.itemsize <= 8:
            as_float = float(n)                       # exact: a NumPy float up to binary64 is a binary64 value
        else:                                         # durations, dates, booleans, wider floats, complex, anything else
            raise refused
    elif isinstance(n, bool):
        raise refused
    elif isinstance(n, int):
        count, as_float = n, None
    elif isinstance(n, float):
        as_float = n
    else:
        raise refused
    if as_float is not None:
        if not math.isfinite(as_float):
            return None
        if not as_float.is_integer():
            raise ValueError(f"a cluster's size {n!r} - a whole number of subjects, not a fraction")
        count = int(as_float)
    if count < 0:
        raise ValueError(f"a cluster's size {n!r} - a number of subjects cannot be negative")
    if count > 2 ** 53:
        raise ValueError("a cluster's size above 2**53 - the limit for a number of subjects here, the end of the "
                         "range in which binary64 holds every consecutive whole number")
    return count


def t_quantile(p: float, df: int) -> float:
    """The p-quantile of Student's t with integer df (exact finite sums for its
    distribution function, Abramowitz and Stegun 26.7.3-4; bisection)."""
    if df < 1:
        raise ValueError("df >= 1")
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -t_quantile(1 - p, df)

    def central(t):                                    # P(|T| < t)
        th = math.atan(t / math.sqrt(df))
        c, s_ = math.cos(th), math.sin(th)
        if df == 1:
            return 2 * th / math.pi
        if df % 2:                                     # odd
            term, total = c, c
            for k in range(1, (df - 3) // 2 + 1):
                term *= (2 * k) / (2 * k + 1) * c * c
                total += term
            return 2 / math.pi * (th + s_ * total)
        term, total = 1.0, 1.0                         # even
        for k in range(1, (df - 2) // 2 + 1):
            term *= (2 * k - 1) / (2 * k) * c * c
            total += term
        return s_ * total

    target, lo, hi = 2 * p - 1, 0.0, 1.0
    while central(hi) < target:
        hi *= 2
    for _ in range(200):
        mid = (lo + hi) / 2
        if central(mid) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# ---------------------------------------------------------------- the spread between seeds, exactly

SPREAD_STATES = ("zero", "positive", "undetermined", "positive-unrepresentable")
MATCHED, TOTALS = "matched differences", "supplied totals"
FEW_CONTRIBUTING = "fewer than two contributing seeds"
NON_FINITE_DIFFERENCE = "non-finite matched difference"
NON_FINITE_TOTAL = "non-finite supplied total"
SD_BEYOND, SD_TO_ZERO, SE_TO_ZERO = "SD beyond binary64", "SD rounds to zero in binary64", "SE rounded to zero"
BOUNDS_BEYOND = "bounds beyond binary64"
COUNT_BEYOND = "planning count beyond binary64"


def _exact_sum(values) -> Fraction:
    """The exact sum of binary64 (or integer) values. Each is a ratio of an integer and a power of two no
    larger than 2**1074, so the sum is one integer over 2**1074 - no rounding, and no gcd per term."""
    total = 0
    for x in values:
        n, d = x.as_integer_ratio()
        total += n << (1075 - d.bit_length())
    return Fraction(total, 1 << 1074)


def _exact_sums(clusters: Optional[Sequence[Cluster]], differences: Optional[Dict]):
    """Per contributing seed (exact sum, count) as fractions, the basis, and the reason there is none. Checked
    for finiteness before anything is added up."""
    if differences is not None:
        seeds = [v for _, v in sorted(differences.items(), key=lambda kv: str(kv[0])) if v]
        if any(not math.isfinite(x) for v in seeds for x in v):
            return None, MATCHED, NON_FINITE_DIFFERENCE, len(seeds)
        return [(_exact_sum(v), len(v)) for v in seeds], MATCHED, None, len(seeds)
    use = [(d, n) for d, n in (clusters or []) if n > 0]
    if any(not math.isfinite(d) or not math.isfinite(n) for d, n in use):
        return None, TOTALS, NON_FINITE_TOTAL, len(use)
    return [(Fraction(d), Fraction(n)) for d, n in use], TOTALS, None, len(use)


def spread(clusters: Optional[Sequence[Cluster]], estimand: str = "patient_weighted",
           differences: Optional[Dict] = None) -> Dict:
    """The spread between seeds of one contrast, decided in exact rational arithmetic.

    `differences`: {seed: [matched differences]} - when given, the scores come from them and `clusters` is
    ignored (basis "matched differences"). Without it only the supplied (total, count) pairs can be read, each
    as an exact rational (basis "supplied totals"): that is a statement about the totals, not about the data
    behind them - totals can hide a real spread ([1, 1] and [1, nextafter(1, 2)] have equal totals) and can
    invent one (one 0.1 and three 0.1s have equal means and unequal total ratios).

    The seeds' scores are their means D_s / n_s (seed-weighted) or their linearised contributions
    (D_s - theta n_s) / mean(n) around the exact ratio theta (patient-weighted). No tolerance decides anything:

      zero                      at least two contributing seeds, every exact score equal
      positive                  the exact variance is > 0 and SD and SE are positive binary64 values
      undetermined              fewer than two contributing seeds, or a value that is not finite
      positive-unrepresentable  the exact variance is > 0, but the SD is beyond binary64 or rounds to 0.0,
                                or the SE rounds to 0.0

    The SD is statistics.stdev of the exact scores (correctly rounded); the SE is SD / sqrt(seeds) in binary64.
    {between_seed_spread, spread_basis, reason, seeds, sd, se} - sd and se None where they do not exist."""
    if estimand not in ESTIMANDS:
        raise ValueError(f"estimand {estimand!r} - one of {ESTIMANDS}")
    sums, basis, reason, k = _exact_sums(clusters, differences)
    out = {"between_seed_spread": "undetermined", "spread_basis": basis, "reason": reason, "seeds": k,
           "sd": None, "se": None}
    if sums is None:
        return out
    if k < 2:
        return {**out, "reason": FEW_CONTRIBUTING}
    if estimand == "seed_weighted":
        u = [d / n for d, n in sums]
    else:
        total_n = Fraction(sum(n for _, n in sums))                  # a Fraction: int / int would be a float
        theta = sum(d for d, _ in sums) / total_n
        mean_n = total_n / k
        u = [(d - theta * n) / mean_n for d, n in sums]
    if all(x == u[0] for x in u):
        return {**out, "between_seed_spread": "zero", "sd": 0.0, "se": 0.0}
    try:
        sd = statistics.stdev(u)
    except OverflowError:
        return {**out, "between_seed_spread": "positive-unrepresentable", "reason": SD_BEYOND}
    if math.isinf(sd):
        return {**out, "between_seed_spread": "positive-unrepresentable", "reason": SD_BEYOND}
    se = sd / math.sqrt(k)
    if sd == 0.0:
        return {**out, "between_seed_spread": "positive-unrepresentable", "reason": SD_TO_ZERO, "sd": sd, "se": se}
    if se == 0.0:
        return {**out, "between_seed_spread": "positive-unrepresentable", "reason": SE_TO_ZERO, "sd": sd, "se": se}
    return {**out, "between_seed_spread": "positive", "sd": sd, "se": se}


def t_details(clusters: Sequence[Cluster], estimand: str, alpha: float, differences: Optional[Dict] = None) -> Dict:
    """The t interval with everything said about it: `spread`'s fields and {ci, theta, interval_reason}. A `ci`
    of None has its `interval_reason`: the spread's reason, "bounds beyond binary64", or "estimate unavailable"
    (then `theta` is None and `theta_reason` says why - an interval needs its centre)."""
    if differences is None:
        clusters = [c for c in clusters if c[1] > 0]
    sp = spread(clusters, estimand, differences)       # finiteness is decided here, on the values themselves,
    out = {**sp, "ci": None, "theta": None, "interval_reason": sp["reason"]}     # before any total is formed
    if sp["between_seed_spread"] not in ("zero", "positive"):
        return out
    try:
        if differences is not None:
            clusters = clusters_of(differences)        # only now: every matched difference is finite
        theta = out["theta"] = estimate(clusters, estimand)
    except Unavailable as e:                           # the spread stands; the interval has no centre
        return {**out, "theta_reason": e.reason, "interval_reason": ESTIMATE_UNAVAILABLE}
    if sp["between_seed_spread"] == "zero":
        return {**out, "ci": [theta, theta], "interval_reason": None}
    h = t_quantile(1 - alpha / 2, sp["seeds"] - 1) * sp["se"]
    lower, upper = theta - h, theta + h
    if not (math.isfinite(lower) and math.isfinite(upper)):
        return {**out, "interval_reason": BOUNDS_BEYOND}
    return {**out, "ci": [lower, upper], "interval_reason": None}


def t_interval(clusters: Sequence[Cluster], estimand: str = "patient_weighted", alpha: float = 0.05,
               differences: Optional[Dict] = None) -> Optional[Tuple[List[float], float]]:
    """A cluster-robust t interval without resampling: the estimate +- t(S-1) x SE, SE from the seeds' exact
    scores (see `spread`) - their means (seed-weighted) or their linearised contributions
    (D_s - theta N_s) / mean(N) (patient-weighted, a ratio estimator). ([lower, upper], SE).

    With `differences` ({seed: [matched differences]}) the scores come from them and the totals are ignored;
    without, only the spread of the supplied totals can be read - `spread` states that limit.

    With zero spread the SE is 0.0 and both ends are the estimate. None with fewer than two contributing seeds,
    with a value that is not finite, when the spread is positive but its SD or SE is not representable in
    binary64 (earlier: an interval of width 0), or when the estimate or an end is not finite. `spread` gives
    the state and the reason. Not the default - evaluated by the benchmark."""
    t = t_details(clusters, estimand, alpha, differences)
    return None if t["ci"] is None else (t["ci"], t["se"])


def clusters_of(values_by_seed: Dict) -> List[Cluster]:
    """{seed: [values]} -> [(sum, count)], seeds in the order of their text. Each sum is exact (`total`); raises
    Unavailable where a seed's sum cannot be formed."""
    return [(total(v), len(v)) for _, v in sorted(values_by_seed.items(), key=lambda kv: str(kv[0])) if v]


def _mean_of(values_by_seed: Dict, estimand: str) -> Tuple[Optional[float], Optional[str]]:
    """(the estimand of the values, None) or (None, why it cannot be computed)."""
    try:
        return estimate(clusters_of(values_by_seed), estimand), None
    except Unavailable as e:
        return None, e.reason


def _planning_count(sd: float, delta: float, alpha: float, power: float) -> Optional[int]:
    """ceil((z (SD / |delta|))^2), dividing before multiplying; None when a step leaves binary64."""
    z = NormalDist().inv_cdf(1 - alpha / 2) + NormalDist().inv_cdf(power)
    ratio = z * (sd / abs(delta))
    square = ratio * ratio
    if not math.isfinite(square):
        return None
    return max(2, math.ceil(square))


def seeds_needed(sd: Optional[float], delta: Optional[float], alpha: float = 0.05, power: float = 0.8) -> Optional[int]:
    """Seeds to detect `delta` (two-sided, normal approximation) from the SD of
    the per-seed quantity - None without a delta, an SD, or with SD 0 (a pilot
    without variation says nothing about the variance), and None when the count
    is beyond binary64 (it never raises)."""
    if not delta or sd is None or sd == 0 or not math.isfinite(sd) or not math.isfinite(delta):
        return None
    return _planning_count(sd, delta, alpha, power)


SIZING_NOTES = {
    "zero": "indeterminate: no variation between the pilot's seeds - between-seed uncertainty cannot be estimated "
            "from seeds with identical contrasts, not evidence of zero variance",
    "positive-unrepresentable": "indeterminate: positive spread beyond binary64's range - not a constant pilot",
}


def sizing(clusters: Sequence[Cluster], estimand: str, delta: float, alpha: float, power: float,
           differences: Optional[Dict] = None) -> Dict:
    """Planning: seeds needed for `delta`, for the estimand reported. With `differences` the SD comes from the
    matched differences and the totals are ignored (see `spread`). A count exists only for a positive,
    representable spread; every other case says why not in `note` and `spread_reason`."""
    sp = spread(clusters, estimand, differences)
    # with the matched differences the seeds that contribute are counted from them: no total is needed, and
    # none is formed (a difference that is not finite must not reach a sum)
    seeds_run = sp["seeds"] if differences is not None else len(clusters)
    out = {"minimal_difference": delta, "power": power, "alpha": alpha, "seeds_run": seeds_run,
           "method": "normal approximation, two-sided - planning only, not a guarantee",
           "between_seed_spread": sp["between_seed_spread"], "spread_basis": sp["spread_basis"],
           "spread_reason": sp["reason"]}
    state = sp["between_seed_spread"]
    if state == "undetermined":
        note = ("indeterminate: no contributing seed" if sp["reason"] == FEW_CONTRIBUTING and sp["seeds"] == 0
                else "indeterminate: one seed - no variance between seeds" if sp["reason"] == FEW_CONTRIBUTING
                else f"indeterminate: {sp['reason']}")
        return {**out, "seeds_needed": None, "sd": None, "enough": False, "note": note}
    out["basis"] = ("SD of the per-seed mean differences" if estimand == "seed_weighted" else
                    "SD of the seeds' linearised contributions (D_s - theta N_s) / mean(N) - ratio estimator")
    if state != "positive":
        note = SIZING_NOTES[state] + (f" ({sp['reason']})" if sp["reason"] else "")
        return {**out, "sd": sp["sd"], "seeds_needed": None, "enough": False, "note": note}
    need = seeds_needed(sp["sd"], delta, alpha, power)
    out.update(sd=sp["sd"], seeds_needed=need, enough=need is not None and seeds_run >= need)
    if need is None and delta:
        out["note"] = f"indeterminate: {COUNT_BEYOND}"
    return out


# ---------------------------------------------------------------- pairing

def _world_key(r: Dict):
    return r["config"]["seed"], tuple(sorted((k, v) for k, v in r["config"].items() if k != "seed"))


REACHED = "reached:"


def metric_of(engine, metric: str) -> Dict:
    """The declaration of a compared metric. `reached:<metric>` is the flag "the event of that time metric
    occurred": 1 where the time is a number, 0 where the scenario reports it as None (not reached), missing
    where the scenario produced no status. It declares no better direction: none is inferred from the time."""
    if not metric.startswith(REACHED):
        return engine.METRICS[metric]
    base = metric[len(REACHED):]
    times = sorted(k for k, m in engine.METRICS.items() if m["kind"] == "time")
    if base not in times:
        raise ValueError(f"{metric} - `reached:` names a time metric: one of {times}")
    return {"kind": "flag", "better": None, "unit": None, "safety": bool(engine.METRICS[base].get("safety")),
            "reach_of": base}


def _by_patient(rows: List[Dict], engine, name: str, metric: str, absent: Optional[set] = None) -> Dict:
    """(seed, world key, patient) -> value, over the agent's complete worlds.
    A key twice is an error, never overwritten. `absent`: a set that receives the keys of subjects whose
    outcome does not hold the metric at all (for a time or its reach flag: no status, as opposed to None)."""
    out = {}
    base = metric[len(REACHED):] if metric.startswith(REACHED) else metric
    reach = base != metric
    for r in rows:
        if r["method"] == "original" and r["ok"] and r["agent"] == name:
            final = r["steps"][-1]["state"] if r["steps"] else r["start"]
            seed, world = _world_key(r)
            for pid in subjects(engine, final):
                key = (seed, world, pid)
                if key in out:
                    raise ValueError(f"{name}: patient {pid} of seed {seed} {dict(world)} twice")
                # the declared kind before any statistic: a value outside its domain is an error, for every estimand
                where = f" of seed {seed} {dict(world)} under {name}"
                found = checked_outcome(engine, final, pid, where)
                if absent is not None and base not in found:
                    absent.add(key)
                value = _value(found.get(base))
                out[key] = value if not reach else None if base not in found else float(value is not None)
    return out


def _pairs(rows: List[Dict], engine, agent: str, reference: str, metric: str, absent: Optional[set] = None) -> Dict:
    """Per patient, (seed, world key, patient) -> (agent's value, reference's
    value), over worlds complete under both agents."""
    a, b = _by_patient(rows, engine, agent, metric, absent), _by_patient(rows, engine, reference, metric, absent)
    return {k: (a[k], b[k]) for k in sorted(set(a) & set(b), key=str)}


def bounds_from_values(a: Dict, b: Dict) -> Dict:
    """The worst/best-case patient-weighted difference (a - b) over every key
    of a or b, a missing value (None, or a key absent on one side) set to the
    worst and the best 0/1. The keys are the subjects known to exist; a
    subject neither side knows of is not bounded (its existence is unknown)."""
    lo = hi = 0.0
    missing = 0
    keys = set(a) | set(b)
    for k in keys:
        x, y = a.get(k), b.get(k)
        if x is not None and y is not None:
            lo, hi = lo + x - y, hi + x - y
            continue
        missing += 1
        if x is not None:
            lo, hi = lo + x - 1, hi + x
        elif y is not None:
            lo, hi = lo - y, hi + 1 - y
        else:
            lo, hi = lo - 1, hi + 1
    return {"lower": lo / len(keys) if keys else None, "upper": hi / len(keys) if keys else None,
            "subjects": len(keys), "missing_values": missing}


def _bounds(rows: List[Dict], engine, agent: str, reference: str, metric: str) -> Dict:
    """For a flag (0/1): the patient-weighted difference if every missing value
    were the worst, or the best, possible - over every patient seen in a
    complete world of either agent (a patient whose world was lost under one
    agent has the other agent's value; a missing value under one agent is 0 or
    1). Worlds lost under both agents have an unknown number of patients: they
    are counted, not bounded. The bounds concern every patient seen; the
    complete-case estimate concerns the patients observed under both - a
    different population, so it need not lie within them. They show how much
    the missing could move the comparison, not a correction. They contain the
    full-data difference of the patients seen (validated: docs/validation/ademp2.md)."""
    a, b = _by_patient(rows, engine, agent, metric), _by_patient(rows, engine, reference, metric)
    bad = sorted({v for v in list(a.values()) + list(b.values()) if v is not None and v not in (0.0, 1.0)})
    if bad:
        raise ValueError(f"{metric}: bounds need 0/1 values, got {bad[:5]}")
    den = _denominators(rows, engine, agent, reference)
    complete = {w for name in (agent, reference) for w in _complete_worlds(rows, name)}
    attempted = {_world_key(r) for r in rows if r["method"] == "original" and r["agent"] in (agent, reference)}
    return {**bounds_from_values(a, b), "worlds_unknown_size": len(attempted - complete),
            "lost_worlds": den["lost_worlds"]}


def _complete_worlds(rows: List[Dict], name: str) -> set:
    return {_world_key(r) for r in rows if r["method"] == "original" and r["ok"] and r["agent"] == name}


def _denominators(rows: List[Dict], engine, agent: str, reference: str) -> Dict:
    """Worlds and subjects behind a comparison: attempted and complete worlds
    per agent, matched worlds, worlds lost (attempted by either, not complete
    under both - each counted once), subjects of matched worlds present under
    one agent only."""
    worlds = {name: {"attempted": set(), "complete": set()} for name in (agent, reference)}
    subj = {name: {} for name in (agent, reference)}
    for r in rows:
        if r["method"] == "original" and r["agent"] in worlds:
            key = _world_key(r)
            worlds[r["agent"]]["attempted"].add(key)
            if r["ok"]:
                worlds[r["agent"]]["complete"].add(key)
                final = r["steps"][-1]["state"] if r["steps"] else r["start"]
                subj[r["agent"]][key] = set(subjects(engine, final))
    matched = worlds[agent]["complete"] & worlds[reference]["complete"]
    attempted = worlds[agent]["attempted"] | worlds[reference]["attempted"]
    unmatched = sum(len(subj[agent][k] ^ subj[reference][k]) for k in matched)
    return {"worlds": {name: {"attempted": len(w["attempted"]), "complete": len(w["complete"])}
                       for name, w in worlds.items()},
            "matched_worlds": len(matched), "lost_worlds": len(attempted - matched),
            "unmatched_subjects": unmatched}


OUTCOME_KIND = {"flag": "binary", "truth": "binary", "count": "count"}     # everything else: continuous


def tested_state(kind: str, seeds: int, clusters: str, estimand: str, rare: bool, comparison: str,
                 missing: bool, family: Optional[Dict] = None) -> Dict:
    """The analysis's state against the empirically tested operating conditions
    (planspiel.conditions, from the archived ADEMP results): the interval method the
    tests recommend for this outcome kind and whether these conditions were tested -
    within / inadequate / outside, with the reason. Fixed rules - never a method chosen
    from the results."""
    from . import conditions
    outcome = OUTCOME_KIND.get(kind, "continuous")
    method = "percentile" if outcome == "binary" else "t"       # cluster t primary for continuous / count (2B, 2C)
    query = dict(comparison=comparison, outcome=outcome, rare=bool(rare), clusters=clusters, estimand=estimand)
    table = conditions.load_table()
    if comparison == "family":
        # a family is within the tested conditions only where the evidence is for the outcome kind analysed, the
        # interval method used (with Bonferroni levels), the family's size, its level and its resamples
        family = family or {}
        query.update(method=f"{method}-bonferroni", missing=bool(missing), family_size=family.get("size"),
                     alpha=family.get("alpha"), resamples=family.get("resamples"))
    else:
        query["method"] = method
    state = conditions.lookup(table, seeds, **query)
    if comparison == "family" and not state["evidence"]:
        tested = sorted({(g["outcome"], g["method"], g["family_size"], g["alpha"], g["resamples"], g["source"])
                         for g in table["groups"] if g["comparison"] == "family" and "family_size" in g})
        evidence = "; ".join(f"{o}, {m}, a family of {k}, alpha {a}, {r} resamples ({s})" for o, m, k, a, r, s in tested)
        state = {**state, "reason": "no family of primary comparisons is within the tested conditions - the family "
                 f"evidence is for: {evidence or 'none'}; this family: {outcome}, {query['method']}, "
                 f"{query['family_size']} contrasts, alpha {query['alpha']}, {query['resamples']} resamples"}
    return {**state, "method": method, "outcome": outcome, "conditions": query}


RARE_LOW, RARE_HIGH, RARE_SEEDS = 0.05, 0.95, 100


def rarity(by_seed: Dict, estimand: str, declared: bool, agent: str, reference: str) -> Dict:
    """Observed rarity of a binary outcome - a reporting diagnostic, separate from the rarity
    declared in advance (which alone chooses the tested conditions). Fires when an arm's observed
    event proportion is strictly below 5% or above 95% with fewer than 100 usable paired seeds -
    the thresholds of the earlier diagnostic, not a statistical guarantee. Each arm on its own (a
    pooled rate can hide one rare arm), over the comparison's population (complete pairs only:
    missing outcomes are not non-events), under the comparison's estimand (patient-weighted:
    events / patients; seed-weighted: the mean of the seeds' proportions). Data-dependent by
    nature: it never changes the method, the estimand, the declared rarity or the classification -
    it only withholds an unqualified conclusion (see `paired`)."""
    seeds = len(by_seed)
    arms = {}
    for i, name in ((0, agent), (1, reference)):
        values = [p[i] for v in by_seed.values() for p in v]
        n = len(values)
        events = sum(values)
        events = int(events) if float(events).is_integer() else events
        if not n:
            arms[name] = {"events": 0, "denominator": 0, "rate": None}
            continue
        if estimand == "seed_weighted":
            rate = sum(sum(p[i] for p in v) / len(v) for v in by_seed.values() if v) / seeds
        else:
            rate = events / n
        arms[name] = {"events": events, "denominator": n, "rate": rate}
    rare_arms = [a for a, v in arms.items() if v["rate"] is not None and (v["rate"] < RARE_LOW or v["rate"] > RARE_HIGH)]
    fires = bool(rare_arms) and seeds < RARE_SEEDS
    if declared:
        state = "declared"                       # the declared-rare conditions govern; never upgraded by data
    elif fires:
        state = "caution"
    else:
        state = "none"
    reasons = [f"observed event rate {arms[a]['rate']:.1%} in arm {a} ({arms[a]['events']} of "
               f"{arms[a]['denominator']})" for a in rare_arms] if fires else []
    return {"state": state, "observed_rare": fires, "declared_rare": bool(declared), "seeds": seeds,
            "estimand": estimand, "arms": arms, "reasons": reasons,
            "thresholds": {"below": RARE_LOW, "above": RARE_HIGH, "seeds_below": RARE_SEEDS}}


def missingness(got: Dict, den: Dict) -> Dict:
    """The three ways a comparison's subjects can fall short of the intended population (F10, 0.5.4),
    each counted in its own unit and never converted into another:
    - outcome missingness: subjects present under both agents whose outcome is missing under one or both
      (subjects);
    - execution missingness: worlds attempted but not complete under both agents (worlds - a lost world's
      subjects are not known, so it is never turned into a subject count);
    - population mismatch: subjects of worlds complete under both agents that exist under one agent only
      (subjects) - a population that depends on the agent, or a scenario defect."""
    return {"outcome": {"subjects": sum(1 for a, b in got.values() if a is None or b is None)},
            "execution": {"worlds": den["lost_worlds"]},
            "population_mismatch": {"subjects": den["unmatched_subjects"]}}


def eligibility(tested: Dict, miss: Dict) -> Dict:
    """Execution missingness or a population mismatch puts a comparison outside the tested operating
    conditions (F10, 0.5.4): the paired estimate is over the subjects both agents share, a narrower question
    than the intended population - it stays a descriptive result, with no validated interval, and the estimand
    is not changed. The reasons are machine-readable (code and count). Outcome missingness among matched
    subjects keeps the existing rules. It never increases what may be reported: a comparison already known
    inadequate (the estimate only, never an interval) stays inadequate and only gains the reasons."""
    reasons = []
    if miss["execution"]["worlds"]:
        reasons.append({"code": "execution_missingness", "worlds": miss["execution"]["worlds"]})
    if miss["population_mismatch"]["subjects"]:
        reasons.append({"code": "population_mismatch", "subjects": miss["population_mismatch"]["subjects"]})
    if not reasons:
        return {**tested, "reasons": []}
    text = "; ".join(f"execution missingness: {r['worlds']} world{'s' if r['worlds'] != 1 else ''} not complete "
                     f"under both agents" if r["code"] == "execution_missingness" else
                     f"population mismatch: {r['subjects']} subject{'s' if r['subjects'] != 1 else ''} under one "
                     f"agent only" for r in reasons)
    if tested["state"] == "inadequate":
        # never more than before (GA-2): known inadequate reports the estimate only - it stays that way and
        # gains the reasons; becoming "outside" would allow an exploratory interval 0.5.3 never showed
        return {**tested, "reason": f"{tested['reason']}; also {text}", "reasons": reasons,
                "before_eligibility": "inadequate"}
    return {**tested, "state": "outside", "reason": f"outside tested conditions - {text}; the estimate is over the "
            "subjects both agents share, descriptive only", "reasons": reasons, "before_eligibility": tested["state"]}


# ---------------------------------------------------------------- the numerical environment

ENVIRONMENT_KEYS = ("python", "numpy", "scipy", "system", "machine")


class EnvironmentIncompatible(ValueError):
    """An analysis in, or of worlds from, a numerical environment that is known to give other numbers."""


def tested_environments() -> Dict:
    """The table of numerical environments that were tested together (tested_environments.json): `rows`, the
    listed combinations, and `incompatible`, combinations known to give other numbers."""
    import json
    import os
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tested_environments.json")) as f:
        return json.load(f)


def environment_state(simulation: Sequence, analysis: Any) -> Dict:
    """How the numerical environments of a comparison stand to the table: those the worlds it reads were made in
    (`simulation`: the recorded environments) and the one the analysis runs in (`analysis`). Each is classified
    by its tuple (identity.numerical_tuple).

    tested    every environment is a row of the table;
    untested  a complete tuple that is no row;
    unknown   a tuple with a part missing - a record without NumPy or SciPy, as every record before 0.5.5 - or no
              world read at all. Reported before untested.
    A tuple on the table's `incompatible` list raises EnvironmentIncompatible: nothing is computed.

    Untested and unknown leave a comparison exploratory at most. The table is about numerical agreement between
    builds - the worlds and the analysis give the same numbers there - not about whether a method is valid."""
    from . import identity
    table = tested_environments()

    def key(t):
        return tuple(t[k] for k in ENVIRONMENT_KEYS)
    rows = {tuple(r[k] for k in ENVIRONMENT_KEYS) for r in table["rows"]}
    refused = {tuple(r[k] for k in ENVIRONMENT_KEYS) for r in table["incompatible"]}
    sims, seen = [], set()
    for e in simulation:
        t = identity.numerical_tuple(e)
        if tuple(t.values()) not in seen:
            seen.add(tuple(t.values()))
            sims.append(t)
    ana = identity.numerical_tuple(analysis)
    sided = [("simulation", t) for t in sims] + [("analysis", ana)]
    for side, t in sided:
        if key(t) in refused:
            raise EnvironmentIncompatible(
                f"the numerical environment of the {'worlds' if side == 'simulation' else 'analysis'} "
                f"({', '.join(f'{k} {t[k]}' for k in ENVIRONMENT_KEYS)}) is known to give other numbers "
                "(tested_environments.json) - nothing was computed")
    unknown = [{"side": side, "tuple": t} for side, t in sided if None in key(t)]
    if not sims:
        unknown.insert(0, {"side": "simulation", "tuple": None})
    untested = [{"side": side, "tuple": t} for side, t in sided if None not in key(t) and key(t) not in rows]
    return {"status": "unknown" if unknown else "untested" if untested else "tested",
            "simulation": sims, "analysis": ana, "untested": untested, "unknown": unknown}


def environments_of(rows: Sequence[Dict], starts: Optional[Dict]) -> List:
    """The distinct environments the given recorded worlds were made in: of **every** decision record's producer
    of every world - a world whose steps were made on several builds has several - and, for a world that took no
    step, of its recorded start producer. None stands for a step or start whose record names no environment.
    A comparison is classified by all of them, so the most cautious decides."""
    found: List = []
    for row in rows:
        steps = row.get("steps") or []
        producers = [((s.get("record") or {}).get("engine") if isinstance(s, dict) else None) for s in steps]
        if not steps:
            producers = [_start_of(starts, row)]
        for p in producers:
            e = p.get("environment") if isinstance(p, dict) else None
            if e not in found:
                found.append(e)
    return found


# ---------------------------------------------------------------- the result state: one decision, in one place

RULE = "result-state/1"
# reasons that forbid every interval, also one asked for with exploratory_intervals
NO_INTERVAL = ("known_inadequate", "outcome_missing", "execution_missing", "population_mismatch", "check_failed",
               "check_not_executed", "invalid_checks", "conditional_on_reaching", "estimate_unavailable", "interval_unavailable")
CHECK_ORDER = ("failed", "not executed", "passed", "not applicable")


def _temporal_coverage(record, engine, configs):
    """Require evidence for each configuration read."""
    from .experiment import STATUSES
    entries = record.get("by_configuration")
    if type(record.get("n")) is not int or type(record.get("passed")) is not int:
        return False
    if not isinstance(entries, list) or not entries or len(entries) != record.get("n"):
        return False
    from .temporal import complete, _same
    if any(not isinstance(c, dict) or not isinstance(c.get("world"), dict)
           or c.get("status") not in STATUSES for c in entries):
        return False
    statuses = [c["status"] for c in entries]
    if record["status"] != next(s for s in CHECK_ORDER if s in statuses):
        return False
    if record.get("passed") != sum(s in ("passed", "not applicable") for s in statuses):
        return False
    for config in configs:
        world = complete(engine, config)
        matches = [c["status"] for c in entries if _same(c["world"], world)]
        if matches not in (["passed"], ["not applicable"]):
            return False
    return True


def _run_count(rows):
    """Count distinct workflow IDs, including continuations. Assume one run per unlabelled world."""
    known, unlabelled = set(), 0
    for row in rows:
        if "runs" not in row:
            unlabelled += 1
            continue
        runs = row["runs"]
        if not isinstance(runs, list) or not runs or not all(isinstance(r, str) and r for r in runs):
            return -1
        known.update(runs)
    return len(known) + unlabelled


def checks_in_scope(checks, row_ids, *, engine=None, configs=(), run_count=None, complete_count=None):
    """Require one record for each world check before interpreting scoped results.

    Branch checks cannot establish world coverage. A nonempty malformed or partial table
    blocks intervals even when exploratory intervals were requested.
    """
    if checks is None or (isinstance(checks, list) and not checks):
        return None
    from .experiment import CHECKS, STATUSES
    seen, invalid, valid = set(), [], []
    if not isinstance(checks, list):
        checks = [None]
    for c in checks:
        name = c.get("id") if isinstance(c, dict) else None
        if not isinstance(name, str) or name not in CHECKS:
            invalid.append("unknown check")
            continue
        status = c.get("status")
        scope = CHECKS[name]["scope"]
        experiment_failure = name == "e6_verified" and status == "failed" and c.get("scope") == "experiment"
        if (name in seen or status not in STATUSES
                or (c.get("scope") != scope and not experiment_failure)):
            invalid.append(name)
        seen.add(name)
        if scope == "branch":
            continue
        if status == "passed":
            n = c.get("n")
            if (type(n) is not int or n <= 0 or type(c.get("passed")) is not int or c["passed"] != n
                    or c.get("failures") or c.get("affected") or c.get("unidentified") or c.get("not_executed_for")):
                invalid.append(name)
        elif status == "not applicable":
            exempt = ((name == "e7_oracle" and engine is not None and not hasattr(engine, "oracle"))
                      or (name == "e3_untouched" and c.get("reason") == "the experiment has no branches"
                          and not any(isinstance(b, dict) and b.get("scope") == "branch"
                                      and b.get("status") != "not applicable" for b in checks))
                      or name == "temporal_integrity")
            if (not exempt or not c.get("reason") or c.get("failures") or c.get("affected")
                    or c.get("unidentified") or c.get("not_executed_for")
                    or (name != "temporal_integrity" and (c.get("n") != 0 or c.get("passed") != 0))):
                invalid.append(name)
        if status == "failed":
            cases = c.get("affected")
            if (not isinstance(cases, list) or not cases or c.get("unidentified")
                    or type(c.get("passed")) is not int or c["passed"] <= 0
                    or type(c.get("n")) is not int or c["n"] <= c["passed"]
                    or (name != "temporal_integrity" and len(cases) != c["n"] - c["passed"])
                    or any(not isinstance(a, dict) or not isinstance(a.get("row"), str) for a in cases)):
                c = {**c, "scope": "experiment"}
        if status == "not executed" and "not_executed_for" in c:
            ids = c["not_executed_for"]
            if name != "temporal_integrity" or not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
                c = {**c, "not_executed_for": []}
        valid.append(c)

    invalid.extend(k for k, spec in CHECKS.items() if spec["scope"] == "world" and k not in seen)
    row_ids = list(row_ids)
    verdict = _case_verdict(valid, row_ids) or {"status": "not executed", "failed": [], "not_executed": []}
    # A wider table can cover a subset. Failed cases elsewhere cannot count towards its minimum.
    minimum = dict.fromkeys(("runs_completed", "e1_playback", "e5_invariants"), len(row_ids))
    if hasattr(engine, "oracle"):
        minimum["e7_oracle"] = len(row_ids) if complete_count is None else complete_count
    minimum["e6_verified"] = len(row_ids) if run_count is None else run_count
    for c in valid:
        name = c["id"]
        if name in verdict["failed"] or name in verdict["not_executed"]:
            continue
        if name == "temporal_integrity" and not _temporal_coverage(c, engine, configs):
            invalid.append(name)
        if name in minimum and (type(minimum[name]) is not int or minimum[name] < 0
                                or type(c.get("passed")) is not int or c["passed"] < minimum[name]):
            invalid.append(name)
    if invalid:
        verdict["invalid"] = list(dict.fromkeys(invalid))
        if not verdict["failed"]:
            verdict["status"] = "not executed"
    return verdict


def _case_verdict(checks: Optional[List[Dict]], row_ids) -> Optional[Dict]:
    """Reduce individual cases by row after table validation. Return None without checks (no
    list, or an empty one: nothing shows that anything passed). `row_ids`: the ids of the rows the comparison
    reads. A world-scope check that failed is in scope when one of its affected cases names such a row - or when
    it cannot be confined: a failed case that names nothing, the scope "experiment", or a check without a scope
    or without recorded cases (a summary written before checks had ids). A world-scope check that was not
    executed is in scope of every comparison. A branch-scope check concerns the effects derived from branches,
    never a comparison of originals. The worst status wins: failed, not executed, passed; not applicable only
    when nothing in scope ran."""
    if not checks:
        return None
    rows = set(row_ids)
    failed, not_executed, passed = [], [], False
    for c in checks:
        name, scope, status = c.get("id") or c.get("check"), c.get("scope"), c.get("status")
        if scope == "branch":
            continue
        if status == "failed":
            confined = scope == "world" and "affected" in c and not c.get("unidentified")
            if not confined or any(a.get("row") in rows for a in c["affected"]):
                failed.append(name)
            else:
                passed = True                      # it failed elsewhere: for these rows its cases passed
        elif status == "not executed" or status is None:
            # a check that names the rows it was not executed for (the temporal-integrity record, per world
            # configuration) is in scope of the comparisons that read one of them; any other, of every comparison
            if "not_executed_for" not in c or any(i in rows for i in c["not_executed_for"]) or not c["not_executed_for"]:
                not_executed.append(name)
            else:
                passed = True
        elif status == "passed":
            passed = True
    status = "failed" if failed else "not executed" if not_executed else "passed" if passed else "not applicable"
    return {"status": status, "failed": failed, "not_executed": not_executed}


def result_state(facts: Dict) -> Dict:
    """The state of one comparison - confirmatory, exploratory or descriptive - with the reasons it is not
    confirmatory and what a reader may show. The whole rule is here; nothing changes a state afterwards.

    Confirmatory: a prespecified primary contrast, within tested conditions, in a defined family, every check in
    scope passed or not applicable, nothing missing, an estimate and an interval. Then the primary interval is
    shown, and a direction when the interval excludes zero and the numeric conditions hold (enough seeds, a
    positive spread, no rarity caution, an interval that is not of zero width).
    Exploratory: not confirmatory, an interval was asked for (exploratory_intervals) and no reason forbids one
    (NO_INTERVAL): the interval, marked, never a direction.
    Descriptive: everything else - the estimate only. For a patient-weighted flag with missing outcomes whose
    worst-case and best-case bounds exclude zero, with no world of unknown size and no population mismatch, the
    direction is shown as a sensitivity statement over this sample, never as a conclusion.

    `facts`: role (primary, other, by_world), tested (within, inadequate, outside), family (the lookup was for a
    family), missingness, checks (checks_in_scope's verdict or None), kind, estimand, bounds, scope_not_stated,
    stratum_missing, exploratory_intervals, estimate and interval (available), excludes_zero, few_seeds, spread,
    caution, zero_width."""
    f = facts
    miss, verdict = f["missingness"], f.get("checks")
    lost = miss["execution"]["worlds"]
    reasons: List[Dict] = []
    if f["role"] != "primary":
        reasons.append({"code": "not_primary", "role": f["role"]})
    if verdict is None:
        reasons.append({"code": "no_checks"})
    else:
        if verdict.get("invalid") or (verdict.get("status") != "passed"
                                      and not verdict.get("failed") and not verdict.get("not_executed")):
            reasons.append({"code": "invalid_checks", "checks": verdict.get("invalid") or ["world evidence"]})
        # a lost world always fails `runs_completed`: one finding, reported as execution missingness
        failed = [c for c in verdict["failed"] if not (lost and c == "runs_completed")]
        if failed:
            reasons.append({"code": "check_failed", "checks": failed})
        if verdict["not_executed"]:
            reasons.append({"code": "check_not_executed", "checks": list(verdict["not_executed"])})
    if f.get("scope_not_stated"):
        reasons.append({"code": "family_scope_not_stated"})
    if f.get("stratum_missing"):
        reasons.append({"code": "stratum_missing", "strata": f["stratum_missing"]})
    found = f.get("environment")                 # the numerical environment: untested or unknown is exploratory
    if found and found["status"] != "tested":     # at most (no entry: a caller that gives none decides nothing)
        which = found["unknown"] if found["status"] == "unknown" else found["untested"]
        reasons.append({"code": f"environment_{found['status']}",
                        "sides": sorted({u["side"] for u in which}, reverse=True)})
    if f["tested"] == "inadequate":
        reasons.append({"code": "known_inadequate"})
    elif f["tested"] not in ("within", None):          # None: nothing was classified (no complete pair)
        reasons.append({"code": "family_not_validated" if f.get("family") else "outside_tested_conditions"})
    if miss["outcome"]["subjects"]:
        reasons.append({"code": "outcome_missing", "subjects": miss["outcome"]["subjects"]})
    if lost:
        reasons.append({"code": "execution_missing", "worlds": lost})
    if miss["population_mismatch"]["subjects"]:
        reasons.append({"code": "population_mismatch", "subjects": miss["population_mismatch"]["subjects"]})
    if f["kind"] == "time":
        reasons.append({"code": "conditional_on_reaching"})
    if not f["estimate"]:
        reasons.append({"code": "estimate_unavailable"})
    if not f["interval"]:
        reasons.append({"code": "interval_unavailable"})
    codes = {r["code"] for r in reasons}
    withheld: List[str] = []
    shows = {"estimate": True, "interval": None, "direction": None}
    if not reasons:
        state = "confirmatory"
        withheld = [code for code, holds in (
            ("too_few_seeds", f["few_seeds"]), ("zero_spread", f["spread"] == "zero"),
            ("spread_undetermined", f["spread"] not in ("positive", "zero")),
            ("rarity_caution", f["caution"]), ("zero_width", f["zero_width"]),
            ("interval_includes_zero", not f["excludes_zero"])) if holds]
        shows.update(interval="primary", direction=None if withheld else "confirmatory")
    elif f.get("exploratory_intervals") and not codes & set(NO_INTERVAL):
        state = "exploratory"
        shows["interval"] = "exploratory"
    else:
        state = "descriptive"
        b = f.get("bounds")
        if (f["kind"] == "flag" and f["estimand"] == "patient_weighted" and miss["outcome"]["subjects"]
                and not miss["population_mismatch"]["subjects"] and b and not b.get("worlds_unknown_size")
                and b.get("lower") is not None and b.get("upper") is not None
                and (b["lower"] > 0 or b["upper"] < 0)):
            shows["direction"] = "sensitivity"
    return {"state": state, "reasons": reasons, "direction_withheld": withheld, "shows": shows,
            "checks": verdict if verdict is not None else {"status": "not executed", "failed": [], "not_executed": []},
            "rule": RULE}


def _paired(rows: List[Dict], engine, agent: str, reference: str, metric: str, alpha: float = 0.05,
            minimal_difference: Optional[float] = None, power: float = 0.8,
            estimand: str = "patient_weighted", reps: int = BOOTSTRAP, rare: bool = False,
            comparison: str = "agents", exploratory_intervals: bool = False,
            bootstrap_seed: int = RNG_SEED, family: Optional[Dict] = None,
            role: str = "other", checks: Optional[List[Dict]] = None, scope_not_stated: bool = False,
            stratum_missing: int = 0, starts: Optional[Dict] = None,
            original_configs: Optional[Dict] = None) -> Dict:
    """One comparison with its state. `role`: primary (a prespecified primary contrast), other (another metric)
    or by_world (the primary in one world configuration); `checks`: the experiment's checks, or None;
    `scope_not_stated`, `stratum_missing`: of a comparison by world axis (`_compare_axis`). The state is decided
    here, once (`result_state`); the interval, the direction and the sensitivity range are written from it, and
    an interval that is not shown is in no field of the result."""
    bootstrap_seed = _bootstrap_seed(bootstrap_seed)              # checked before anything is read or drawn
    m = metric_of(engine, metric)
    timed = m["kind"] == "time" or "reach_of" in m      # a time, or the flag that its event occurred
    absent: set = set()
    got = _pairs(rows, engine, agent, reference, metric, absent if timed else None)
    both = {k: v for k, v in got.items() if v[0] is not None and v[1] is not None}
    den = _denominators(rows, engine, agent, reference)
    out = {"metric": metric, "kind": m["kind"], "unit": m.get("unit"), "better": m.get("better"),
           "safety": bool(m.get("safety")), "agent": agent, "reference": reference, "estimand": estimand,
           "patients": len(got), "n": len(both),
           # worlds left out because a run of either agent did not complete - counted, never silent
           "incomplete_worlds": den["lost_worlds"], "denominators": den,
           "only_agent": sum(1 for a, b in got.values() if a is not None and b is None),
           "only_reference": sum(1 for a, b in got.values() if a is None and b is not None),
           "neither": sum(1 for a, b in got.values() if a is None and b is None),
           "missingness": missingness(got, den),
           # the settings actually used; the library versions are added below where the bootstrap ran
           "inference": {"method": "percentile bootstrap over seeds", "implementation": PERCENTILE_METHOD,
                         "generator": PCG64_GENERATOR, "bootstrap_seed": bootstrap_seed, "reps": reps,
                         "batch": BATCH, "alpha": alpha, "quantile": SCIPY_QUANTILE}}
    # the checks in scope: those of the rows this comparison reads (the original worlds of its two sides)
    compared = [r for r in rows if r.get("method") == "original" and r.get("agent") in (agent, reference)]
    configs = [original_configs[r["id"]] if original_configs is not None else r.get("config") or {}
               for r in compared]
    verdict = checks_in_scope(checks, [r.get("id") for r in compared], engine=engine, configs=configs,
                              run_count=_run_count(compared), complete_count=sum(1 for r in compared if r.get("ok")))
    # the numerical environments: of the worlds this comparison reads (their records) and of this analysis. A
    # combination known to give other numbers stops here, before anything is computed
    from . import identity
    out["environment"] = environment_state(
        environments_of([r for r in rows if r.get("method") == "original" and r.get("ok")
                         and r.get("agent") in (agent, reference)], starts),
        identity.environment())
    facts = {"role": role, "tested": None, "family": family is not None, "missingness": out["missingness"],
             "environment": out["environment"],
             "checks": verdict, "kind": m["kind"], "estimand": estimand, "bounds": None,
             "scope_not_stated": scope_not_stated, "stratum_missing": stratum_missing,
             "exploratory_intervals": exploratory_intervals, "estimate": False, "interval": False,
             "excludes_zero": False, "few_seeds": True, "spread": "undetermined", "caution": False,
             "zero_width": False}
    if timed:
        # the paired occurrence table over the matched subjects: reached under both, under one, under neither -
        # and those without a status (the scenario did not produce the field), who are missing, never "not reached"
        if "reach_of" in m:
            out["reach_of"] = m["reach_of"]
        hit = (lambda v: v == 1.0) if "reach_of" in m else (lambda v: v is not None)
        known = {k: v for k, v in got.items() if k not in absent}
        occ = {"both": sum(1 for a, b in known.values() if hit(a) and hit(b)),
               "only_agent": sum(1 for a, b in known.values() if hit(a) and not hit(b)),
               "only_reference": sum(1 for a, b in known.values() if not hit(a) and hit(b)),
               "neither": sum(1 for a, b in known.values() if not hit(a) and not hit(b)),
               "status_missing": len(got) - len(known)}
        out["occurrence"] = occ
    if m["kind"] == "time":
        # "not reached" is an outcome, not a missing value: only a subject without a status is missing
        out["neither"] = occ["neither"]
        out["missingness"] = {**out["missingness"], "outcome": {"subjects": occ["status_missing"]}}
        out["conditional"] = ("among the subjects who reached the event under both sides. Who belongs to that "
                              "group depends on the outcomes under both sides, so this difference is not the "
                              "effect on all subjects and may depend on how the two sides are coupled")
        out["reached"] = {agent: out["n"] + out["only_agent"], reference: out["n"] + out["only_reference"]}
    facts["missingness"] = out["missingness"]
    # bounds before anything else: with no complete pair they are all there is
    if m["kind"] == "flag" and estimand == "patient_weighted":
        b = _bounds(rows, engine, agent, reference, metric)
        if b["missing_values"] or b["worlds_unknown_size"]:
            out["bounds"] = b
            facts["bounds"] = b
    binary = OUTCOME_KIND.get(m["kind"]) == "binary"
    if not both:
        if binary:                               # no complete pair: no denominator - unavailable, not zero
            out["rarity"] = {"state": "unavailable", "observed_rare": None, "declared_rare": bool(rare),
                             "reasons": ["no complete pair - no denominator for an event rate"]}
        return {**out, "difference": None, "ci": None, "favours": None, "seeds": 0, "few_seeds": True,
                "interval_available": False, "state": result_state(facts)}
    by_seed: Dict = {}
    for (seed, _w, _p), (a, b) in both.items():
        by_seed.setdefault(seed, []).append((a, b))
    matched = {s: [a - b for a, b in v] for s, v in by_seed.items()}      # the matched differences, as formed
    finite = all(math.isfinite(x) for v in matched.values() for x in v)  # decided before any reduction
    ordered = [v for _, v in sorted(matched.items(), key=lambda kv: str(kv[0])) if v]   # seeds by their text
    n_seeds, sizes = len(ordered), {len(v) for v in ordered}
    if not 0 < alpha < 1:
        raise ValueError(f"alpha {alpha} - between 0 and 1")
    # the contrast: null with its reason when a difference is not finite or a sum leaves binary64 - never a
    # number that is not finite. What does not depend on it (spread, seed count, each arm's mean) stays
    diffs, diff, diff_reason = None, None, None
    if not finite:
        diff_reason = NON_FINITE_DIFFERENCE
    else:
        try:
            diffs = clusters_of(matched)
            diff = estimate(diffs, estimand)
        except Unavailable as e:
            diff_reason = e.reason
    # the bootstrap: valid only when every requested replicate was computed; nothing removed or redrawn
    # (`percentile_interval`: SciPy's percentile method on PCG64 resamples of whole seeds, in the order of the
    # seeds' text, at this comparison's alpha). The interval is SciPy's own; the estimate above is not its
    boot = (percentile_interval(diffs, estimand, alpha, reps, bootstrap_seed, BATCH)
            if diffs is not None else None)
    percentile_ci, percentile_reason = None, diff_reason
    if boot is not None:
        percentile_ci = list(boot.interval) if boot.interval is not None else None
        percentile_reason = boot.reason
        if boot.seeds >= 2:                                        # the bootstrap ran: say with what
            out["inference"] = {**out["inference"], "numpy": boot.settings["numpy"], "scipy": boot.settings["scipy"]}
    missing = bool(out["only_agent"] or out["only_reference"] or out["neither"] or out["incomplete_worlds"])
    tested = tested_state(m["kind"], n_seeds, "equal" if len(sizes) == 1 else "unequal", estimand, rare,
                          comparison, missing, family)
    facts["tested"] = tested["state"]                              # the classification itself; what is missing
    tested = eligibility(tested, out["missingness"])               # is a reason of its own
    t = t_details([], estimand, alpha, matched)                    # the spread between seeds, from the differences
    spread_state = t["between_seed_spread"]
    if tested["method"] == "t":                                    # continuous / count: the cluster t primary,
        ci = list(t["ci"]) if t["ci"] else None                    # the percentile a sensitivity analysis
        interval_reason = t["interval_reason"]
        sensitivity = (percentile_ci, percentile_reason)
        out["inference"] = {**out["inference"], "method": "cluster t over seeds (Student t, S - 1 df)",
                            "sensitivity": "percentile bootstrap over seeds"}
    else:
        ci = percentile_ci
        interval_reason = percentile_reason
        sensitivity = None
    is_degenerate = bool(boot is not None and boot.degenerate)     # every resample equal (`degenerate`)
    few = n_seeds < FEW_SEEDS
    out["tested"] = tested
    better_side = None
    if diff and m.get("better"):                                   # no direction without an estimate
        better_side = agent if (diff < 0) == (m["better"] == "lower") else reference
    # an inferential conclusion needs a positive spread between seeds, an interval with finite ends that
    # excludes 0 and is not of zero width, and enough seeds; otherwise only the descriptive direction is
    # reported. Zero spread withholds it by rule: identical contrasts say nothing about the uncertainty
    caution = False
    if binary:
        out["rarity"] = rarity(by_seed, estimand, rare, agent, reference)
        caution = out["rarity"]["state"] == "caution"
        if caution:                              # the interval stays; it is marked, and no direction is asserted
            out["interval_caution"] = ("rarity was not prespecified and an arm's observed event rate is extreme "
                                       "with few seeds - coverage may be inadequate in this regime; the "
                                       "prespecified interval method is unchanged")
    # the state: decided once, here, from what was computed above - and everything shown is written from it.
    # An interval the state does not show stays a local value: it is in no field of the result
    finite_ends = bool(ci) and math.isfinite(ci[0]) and math.isfinite(ci[1])
    facts.update(estimate=diff is not None, interval=finite_ends, few_seeds=few, spread=spread_state,
                 caution=caution, zero_width=bool(ci) and ci[0] == ci[1],
                 excludes_zero=finite_ends and (ci[0] > 0 or ci[1] < 0))
    state = result_state(facts)
    shows = state["shows"]
    reported = ci if shows["interval"] else None
    if shows["interval"] == "exploratory":
        out["exploratory"] = True
    if shows["interval"] and sensitivity is not None:    # the percentile range beside a shown t interval only
        out["sensitivity_ci"], out["sensitivity_reason"] = sensitivity
    # zero width is a property of the interval that is reported: its two ends, compared as they are
    zero_width = bool(reported) and reported[0] == reported[1]
    favours = better_side if shows["direction"] == "confirmatory" else None
    if shows["direction"] == "sensitivity":      # a flag's worst and best case agree in sign: over this sample only
        lower_is_agent = facts["bounds"]["upper"] < 0
        if m.get("better"):
            out["sensitivity_direction"] = agent if lower_is_agent == (m["better"] == "lower") else reference
    agent_mean, agent_reason = _mean_of({s: [a for a, _ in v] for s, v in by_seed.items()}, estimand)
    reference_mean, reference_reason = _mean_of({s: [b for _, b in v] for s, v in by_seed.items()}, estimand)
    out.update(difference=diff, difference_reason=diff_reason, ci=reported, interval_available=ci is not None,
               favours=favours, state=state,
               direction=better_side, seeds=n_seeds, few_seeds=few,
               degenerate=is_degenerate, zero_width=zero_width,
               between_seed_spread=spread_state, spread_basis=t["spread_basis"], spread_reason=t["reason"],
               interval_reason=interval_reason,
               bootstrap=({"requested": boot.requested, "failed": boot.failed}
                          if boot is not None and boot.seeds >= 2 else None),
               agent_mean=agent_mean, agent_mean_reason=agent_reason,
               reference_mean=reference_mean, reference_mean_reason=reference_reason)
    if minimal_difference:
        out["sizing"] = sizing([], estimand, minimal_difference, alpha, power, differences=matched)
    return out


VALIDATED = ("empirically tested operating conditions: docs/validation/conditions.md (derived from the archived "
             "ADEMP runs) - each comparison below says whether it lies within them")


def _operating_conditions(rows: List[Dict], engine, primary: Optional[str], agents: List[str],
                          estimand: str = "patient_weighted", rare: Optional[List[str]] = None) -> List[str]:
    """General notes on the analysis's conditions (each comparison carries its own state):
    missing outcomes and the missingness mechanisms ADEMP 2A found outside, the declared rare
    outcomes. What the tests say about a number of seeds is said per comparison, from the
    table (`condition_sentences`) - no sentence here states a threshold of its own."""
    from . import conditions
    ok = [r for r in rows if r["method"] == "original" and r["ok"] and r["agent"] in agents]
    out = []
    lost = [r for r in rows if r["method"] == "original" and r["agent"] in agents and not r["ok"]]
    if lost:
        m = conditions.load_table()["missingness"]
        out.append(f"{len(lost)} worlds incomplete - complete-case analysis; outcome-dependent loss "
                   f"({', '.join(m['outside'])}) lies outside the tested conditions: read the bounds first")
    if rare:
        out.append(f"declared rare: {', '.join(rare)} - compared under the rare-outcome conditions")
    return out


def _compare(rows: List[Dict], engine, analysis: Optional[Dict], agents: List[str], strata_in_family: int = 1,
             checks: Optional[List[Dict]] = None, scope_not_stated: bool = False, stratum_missing: int = 0,
             starts: Optional[Dict] = None, original_configs: Optional[Dict] = None) -> Dict:
    """The experiment's comparisons: the primary (if an analysis was fixed),
    then every other comparable metric as exploratory; per world
    configuration for the primary. `strata_in_family`: for a comparison by world axis whose strata are one
    question (family scope across_strata) - the family is this stratum's contrasts times that number."""
    analysis = analysis or {}
    names = analysis.get("compare") or agents
    reference, others = names[0], names[1:]
    alpha = analysis.get("alpha", 0.05)
    estimand = analysis.get("estimand", "patient_weighted")
    reps = analysis.get("bootstrap", BOOTSTRAP)
    # the seed of the percentile bootstrap: the analysis default unless the mapping names one - an experiment's
    # typed analysis always does (Analysis.bootstrap_seed, 0 when left out)
    seed = _bootstrap_seed(analysis["bootstrap_seed"]) if "bootstrap_seed" in analysis else RNG_SEED
    primary = analysis.get("primary")
    metrics = [k for k, m in engine.METRICS.items() if m["kind"] in COMPARED]
    # whether an event is reached: the primary when the analysis names `reached:<time metric>` beforehand; beside
    # a time primary it is shown as another metric - in no family, with no interval unless asked for, and never
    # in the primary's place. With any other primary no reach flag is formed
    if primary and primary.startswith(REACHED):
        metric_of(engine, primary)
        metrics.append(primary)
    elif primary and (engine.METRICS.get(primary) or {}).get("kind") == "time":
        metrics.append(REACHED + primary)
    # the primary family: the contrasts named in advance (default: every agent against the reference);
    # more than one -> Bonferroni simultaneous intervals at alpha / m
    family = analysis.get("primary_contrasts") or others
    method = analysis.get("multiplicity", "bonferroni")
    size = len(family) * strata_in_family               # the contrasts the level is divided by
    alpha_primary = alpha / size if method == "bonferroni" and size > 1 else alpha
    rare = list(analysis.get("rare") or [])
    explore = bool(analysis.get("exploratory_intervals"))
    out = {"reference": reference, "alpha": alpha, "estimand": estimand,
           "multiplicity": {"family": list(family), "method": method if size > 1 else "none (one contrast)",
                            "alpha_per_contrast": alpha_primary},
           "primary": [], "exploratory": [], "primary_by_world": [],
           "operating_conditions": _operating_conditions(rows, engine, primary, names, estimand, rare)}
    as_family = method == "bonferroni" and size > 1
    for agent in others:
        for metric in metrics:
            is_primary = metric == primary and agent in family
            c = _paired(rows, engine, agent, reference, metric, alpha_primary if is_primary else alpha,
                       analysis.get("minimal_difference") if is_primary else None, analysis.get("power", 0.8),
                       estimand, reps, rare=metric in rare,
                       comparison="family" if is_primary and as_family else "agents", exploratory_intervals=explore,
                       bootstrap_seed=seed,
                       family={"size": size, "alpha": alpha, "resamples": reps} if is_primary and as_family
                       else None,
                       role="primary" if is_primary else "other", checks=checks,
                       scope_not_stated=scope_not_stated, stratum_missing=stratum_missing if is_primary else 0,
                       starts=starts, original_configs=original_configs)
            out["primary" if is_primary else "exploratory"].append(c)
        if primary:
            worlds = sorted({tuple(sorted((k, v) for k, v in r["config"].items() if k != "seed")) for r in rows},
                            key=str)
            for w in worlds:
                sub = [r for r in rows
                       if tuple(sorted((k, v) for k, v in r["config"].items() if k != "seed")) == w]
                out["primary_by_world"].append({"world": dict(w), **_paired(
                    sub, engine, agent, reference, primary, alpha, None, 0.8, estimand, reps,
                    rare=primary in rare, exploratory_intervals=explore, bootstrap_seed=seed,
                    role="by_world", checks=checks, starts=starts, original_configs=original_configs)})
    out["exploratory"].sort(key=lambda c: not c["safety"])
    # outcomes missing among matched subjects: the same warning as for a lost world - a complete-case estimate,
    # and the mechanisms the validation found outside the tested conditions
    absent = max((c["missingness"]["outcome"]["subjects"] for c in out["primary"] + out["exploratory"]), default=0)
    if absent:
        from . import conditions
        outside = ", ".join(conditions.load_table()["missingness"]["outside"])
        out["operating_conditions"].append(
            f"{absent} matched {'subject has' if absent == 1 else 'subjects have'} a missing outcome in a comparison - "
            f"complete-case analysis; outcome-dependent loss ({outside}) lies outside the tested conditions: read the "
            "bounds first")
    out["operating_conditions"] = condition_sentences(out["primary"] or out["exploratory"]) + out["operating_conditions"]
    return out


def condition_sentences(comparisons: List[Dict]) -> List[str]:
    """What the tested conditions say for the comparisons made - one sentence per distinct condition (outcome
    kind, interval method, estimand, world sizes, declared rarity, family), each with the reason the table
    gave (`tested_state`). Generated from the comparisons' own states: never a threshold written here."""
    out = []
    for c in comparisons:
        tested = c.get("tested")
        if not tested or c.get("difference") is None and not c.get("difference_reason"):
            continue
        q = tested["conditions"]
        what = (f"{q['outcome']} outcome, {tested['method']} interval, {q['estimand'].replace('_', '-')}, "
                f"{q['clusters']} world sizes" + (", declared rare" if q.get("rare") else "")
                + (f", a family of {q['family_size']} contrasts" if q["comparison"] == "family" else ""))
        sentence = f"{c['seeds']} seeds - {what}: {tested['reason']}"
        if sentence not in out:
            out.append(sentence)
    return out


def relabel(rows: List[Dict], axis: str) -> List[Dict]:
    """Rows of a comparison by world axis: the axis value becomes the 'agent' (`axis=value`) and
    leaves the configuration, so worlds pair by seed and the other axes."""
    out = []
    for r in rows:
        cfg = {k: v for k, v in r["config"].items() if k != axis}
        out.append({**r, "agent": f"{axis}={r['config'][axis]}", "config": cfg})
    return out


def _compare_axis(rows: List[Dict], engine, analysis: Dict, strata_declared: Optional[int] = None,
                  checks: Optional[List[Dict]] = None, starts: Optional[Dict] = None) -> Dict:
    """Conditions compared instead of agents (an experiment without decisions): each value of
    analysis.compare.axis against its reference, paired by seed - one comparison per combination
    of the other world axes, never pooled across them."""
    axis, reference = analysis["compare"]["axis"], analysis["compare"]["reference"]
    # Pair after removing the axis, but check temporal records against the actual worlds on both sides.
    originals = [r for r in rows if r["method"] == "original"]
    original_configs = {r["id"]: r["config"] for r in originals}
    labelled = relabel(originals, axis)
    names = [f"{axis}={reference}"] + sorted({r["agent"] for r in labelled} - {f"{axis}={reference}"}, key=str)
    strata = sorted({tuple(sorted((k, v) for k, v in r["config"].items() if k != "seed")) for r in labelled}, key=str)
    # the family: the contrasts named in advance (values of the axis; default: every value but the reference),
    # in each stratum - and, with the scope across_strata, over all strata together. The scope is stated in the
    # experiment file; a direct call with several strata and none keeps the level per stratum and says so
    named = [f"{axis}={v}" for v in analysis.get("primary_contrasts") or []]
    per = len(named or names[1:])
    # the strata of the family: those the experiment file declares, where given - a stratum whose worlds are all
    # lost stays part of the family, so the level per contrast does not rise with a loss
    if strata_declared is not None and strata_declared < len(strata):
        raise ValueError(f"strata_declared {strata_declared} - the rows hold {len(strata)} strata")
    n = strata_declared if strata_declared is not None else len(strata)
    scope = analysis.get("family_scope") if n > 1 else None
    out = {"axis": axis, "reference": names[0],
           "family_scope": {"scope": scope or ("not stated" if n > 1 else None), "strata": n,
                            **({"strata_found": len(strata), "strata_missing": n - len(strata)}
                               if strata_declared is not None else {}),
                            "contrasts_per_stratum": per,
                            "contrasts": per * (n if scope == "across_strata" else 1)},
           "strata": []}
    for st in strata:
        sub = [r for r in labelled if tuple(sorted((k, v) for k, v in r["config"].items() if k != "seed")) == st]
        res = _compare(sub, engine, {**analysis, "compare": names, "primary_contrasts": named}, names,
                       strata_in_family=n if scope == "across_strata" else 1, checks=checks,
                       scope_not_stated=n > 1 and scope is None, original_configs=original_configs,
                       stratum_missing=(n - len(strata)) if scope == "across_strata" else 0, starts=starts)
        if n > 1:
            res["multiplicity"]["scope"] = out["family_scope"]["scope"]
        res["primary_by_world"] = []                      # the stratum is one world configuration
        out["strata"].append({"stratum": dict(st), **res})
    return out


# ---------------------------------------------------------------- recorded rows: admitted on every public call

IDENTIFYING = ("id", "method", "agent", "config", "ok")     # what a complete row says about itself
INTAKE = "analysis intake"


def same_record(a, b) -> bool:
    """Typed equality of recorded content: a boolean is not a number, 6 is not 6.0; mappings are equal whatever
    the order of their keys; a deep copy is the same record. Two values that are not numbers are equal."""
    if a is b:
        return True
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same_record(v, b[k]) for k, v in a.items())
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(same_record(x, y) for x, y in zip(a, b))
    if isinstance(a, float) and a != a:
        return b != b
    return a == b


def _row_name(row, position: int) -> str:
    return f"row {row['id']!r}" if isinstance(row, dict) and "id" in row else f"the row at position {position}"


def record_identities(where: str, row: Dict, start_producer) -> List:
    """The producers a complete record names - [(location, identity)], one per decision and one for a supplied
    recorded start - or identity.ProducerRefused, naming the location, where its steps cannot be read. A record
    without steps needs its recorded start producer; one without steps or a start (a summary) is never evidence,
    whatever is supplied beside it."""
    from .identity import ProducerRefused
    if "steps" not in row:
        raise ProducerRefused(f"{INTAKE}: {where}: no `steps` entry - a world that took no step records an empty list")
    steps = row["steps"]
    if steps is not None and not isinstance(steps, list):
        raise ProducerRefused(f"{INTAKE}: {where}: its steps are {type(steps).__name__}, not a list of recorded steps")
    found = [] if start_producer is None else [(f"{where} start", start_producer)]
    if not steps:
        if row.get("start") is None:
            raise ProducerRefused(f"{INTAKE}: {where}: a complete row without steps or a start (a summary) - no "
                                  "record names its producer; it is not evidence for the analysis")
        if start_producer is None:
            raise ProducerRefused(f"{INTAKE}: {where}: a world without steps and without a recorded start producer")
        return found
    for n, step in enumerate(steps, 1):
        record = step.get("record") if isinstance(step, dict) else None
        if not isinstance(record, dict):
            raise ProducerRefused(f"{INTAKE}: {where} step {n}: no decision record to read its producer from")
        found.append((f"{where} decision {record.get('decision')}", record.get("engine")))
    return found


def _start_of(starts, row):
    """The recorded start producer of a row: looked up by the row's own id only; None is absence."""
    if starts is None:
        return None
    try:
        return starts.get(row.get("id"))
    except TypeError:                                    # an id that cannot be a key: nothing is recorded under it
        return None


def admitted(rows, starts=None, members: Sequence = ()) -> List[Dict]:
    """The rows as a list, admitted: read once (an input that can be read only once is not read twice), every
    complete row identifying itself (IDENTIFYING - ValueError naming the field otherwise) and all complete rows,
    with `members` ([(location, record, start producer)] - the further complete records of the same call, a
    pair's branch and full rerun), of one readable, homogeneous producer (identity.homogeneous -
    identity.ProducerRefused naming the location otherwise). Rows that are not complete are not data: they are
    not read. The producers are compared once, over everything; nothing is computed before."""
    from . import identity
    rows = rows if type(rows) is list else list(rows)      # one view: a subclass may give other rows when read again
    identities = []
    for position, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"{INTAKE}: the row at position {position} is {type(row).__name__}, not a recorded row")
        if "ok" not in row:
            raise ValueError(f"{INTAKE}: {_row_name(row, position)} has no `ok` - whether the world completed is "
                             "not recorded")
        if not row["ok"]:
            continue
        for field in IDENTIFYING:
            if field not in row:
                raise ValueError(f"{INTAKE}: {_row_name(row, position)} is complete and has no `{field}` - a "
                                 "recorded row names its id, method, agent and configuration")
        if not isinstance(row["config"], dict):
            raise ValueError(f"{INTAKE}: {_row_name(row, position)}: its `config` is "
                             f"{type(row['config']).__name__}, not a world configuration")
        identities += record_identities(f"row {row['id']}", row, _start_of(starts, row))
        if row["steps"] and row["steps"][-1].get("state") is None:
            raise ValueError(f"{INTAKE}: row {row['id']} is complete and its last step has no `state` - the world's "
                             "final state is what is read from it")
    for where, record, start_producer in members:
        identities += record_identities(where, record, start_producer)
    if identities:
        identity.homogeneous(identities, INTAKE)
    return rows


def pairs(rows: List[Dict], engine, agent: str, reference: str, metric: str, *, starts: Optional[Dict] = None) -> Dict:
    """Per patient, (seed, world key, patient) -> (agent's value, reference's value), over worlds complete under
    both agents. `rows`: recorded rows of one readable producer (`admitted`); `starts`: {row id: producer} for
    worlds without steps."""
    return _pairs(admitted(rows, starts), engine, agent, reference, metric)


def bounds(rows: List[Dict], engine, agent: str, reference: str, metric: str, *, starts: Optional[Dict] = None) -> Dict:
    """The worst- and best-case difference of a 0/1 measure over every patient seen (see `_bounds`). `rows`:
    recorded rows of one readable producer (`admitted`); `starts`: {row id: producer} for worlds without steps."""
    return _bounds(admitted(rows, starts), engine, agent, reference, metric)


def denominators(rows: List[Dict], engine, agent: str, reference: str, *, starts: Optional[Dict] = None) -> Dict:
    """Worlds and subjects behind a comparison (see `_denominators`). `rows`: recorded rows of one readable
    producer (`admitted`); `starts`: {row id: producer} for worlds without steps."""
    return _denominators(admitted(rows, starts), engine, agent, reference)


def paired(rows: List[Dict], engine, agent: str, reference: str, metric: str, alpha: float = 0.05,
           minimal_difference: Optional[float] = None, power: float = 0.8,
           estimand: str = "patient_weighted", reps: int = BOOTSTRAP, rare: bool = False,
           comparison: str = "agents", exploratory_intervals: bool = False,
           bootstrap_seed: int = RNG_SEED, *, starts: Optional[Dict] = None, primary: bool = False,
           checks: Optional[List[Dict]] = None) -> Dict:
    """One comparison of two agents on one measure, paired by seed. `rows`: recorded rows in memory - every
    complete row with its steps and their decision records, of one readable producer; they are admitted first
    (`admitted`), every row that is supplied, and a refusal names the row. `starts`: {row id: producer} - the
    recorded start producer of a world that took no step.
    `primary`: this is the prespecified primary contrast; `checks`: the checks of the experiment the rows come
    from (its summary's `checks`). Without both, the comparison is never confirmatory: it carries the estimate,
    its state with the reasons, and an interval only on request (`exploratory_intervals`), marked."""
    bootstrap_seed = _bootstrap_seed(bootstrap_seed)              # checked before anything is read or drawn
    return _paired(admitted(rows, starts), engine, agent, reference, metric, alpha, minimal_difference, power,
                   estimand, reps, rare, comparison, exploratory_intervals, bootstrap_seed,
                   role="primary" if primary else "other", checks=checks, starts=starts)


def operating_conditions(rows: List[Dict], engine, primary: Optional[str], agents: List[str],
                         estimand: str = "patient_weighted", rare: Optional[List[str]] = None, *,
                         starts: Optional[Dict] = None) -> List[str]:
    """General notes on the analysis's conditions (see `_operating_conditions`). `rows`: recorded rows of one
    readable producer (`admitted`); `starts`: {row id: producer} for worlds without steps."""
    return _operating_conditions(admitted(rows, starts), engine, primary, agents, estimand, rare)


def compare(rows: List[Dict], engine, analysis: Optional[Dict], agents: List[str], *,
            starts: Optional[Dict] = None, checks: Optional[List[Dict]] = None) -> Dict:
    """The experiment's comparisons: the primary (if an analysis was fixed), then every other comparable metric
    as exploratory; per world configuration for the primary. `rows`: recorded rows in memory, admitted once for
    the whole call (`admitted`); `starts`: {row id: producer} for worlds without steps. `checks`: the checks of the
    experiment the rows come from - without them no comparison is confirmatory (reason `no_checks`)."""
    return _compare(admitted(rows, starts), engine, analysis, agents, checks=checks, starts=starts)


def compare_axis(rows: List[Dict], engine, analysis: Dict, *, starts: Optional[Dict] = None,
                 strata_declared: Optional[int] = None, checks: Optional[List[Dict]] = None) -> Dict:
    """Conditions compared instead of agents (an experiment without decisions): each value of
    analysis.compare.axis against its reference, paired by seed - one comparison per combination of the other
    world axes, never pooled across them. `rows`: recorded rows in memory, admitted once for the whole call
    (`admitted`); `starts`: {row id: producer} - worlds without decisions took no step and need theirs.
    `strata_declared`: the number of strata the experiment file declares - the family of the scope across_strata
    is counted over them, also when a stratum has no complete world; without it, over the strata found.
    `checks`: the checks of the experiment the rows come from - without them no comparison is confirmatory."""
    return _compare_axis(admitted(rows, starts), engine, analysis, strata_declared, checks, starts)


DEGENERATE_NOTE = "degenerate interval (every resample equal) - not demonstrated certainty"
ZERO_WIDTH_NOTE = "zero-width interval (resamples differ, the quantiles coincide) - not demonstrated certainty"
ZERO_SPREAD_NOTE = ("no variation between seeds: between-seed uncertainty cannot be estimated from seeds with "
                    "identical contrasts - interval width and sizing indeterminate, not demonstrated certainty")
COINCIDENT_NOTE = "positive spread; the bounds coincide in binary64 - not demonstrated certainty"


def no_interval_text(c: Dict) -> str:
    """The interval cell of a comparison without a computed interval: one seed, or the reason. A result saved
    before the spread was recorded has no reason and is shown as it was."""
    reason = c.get("interval_reason")
    if "between_seed_spread" not in c or reason in (None, FEW_CONTRIBUTING):
        return "(one seed)"
    return f"- (no interval: {reason})"


def sensitivity_suffix(c: Dict) -> str:
    """'Every resample equal' belongs to the bootstrap: beside the percentile sensitivity range when the
    reported interval is the t interval."""
    recorded = "between_seed_spread" in c
    return " - a degenerate interval (every resample equal)" if recorded and c.get("degenerate") else ""


def unavailable_notes(c: Dict) -> List[str]:
    """What could not be computed, and why: the estimate, and the percentile interval or range when its
    bootstrap distribution is not valid (with how many of the requested resamples failed)."""
    out = []
    if c.get("difference") is None and c.get("difference_reason"):
        out.append(f"estimate unavailable: {c['difference_reason']}")
    primary = "sensitivity_ci" not in c               # the reported interval is the percentile interval itself
    reason = c.get("interval_reason") if primary else c.get("sensitivity_reason")
    if reason and reason not in (FEW_CONTRIBUTING, c.get("difference_reason")) and not (
            c.get("ci") if primary else c.get("sensitivity_ci")) and (not primary or "bootstrap" in c):
        boot = c.get("bootstrap") or {}
        count = f" ({boot['failed']} of {boot['requested']} resamples)" if boot.get("failed") else ""
        what = "percentile interval" if primary else "sensitivity (percentile)"
        out.append(f"{what} unavailable: {reason}{count}")
    return out


def interval_notes(c: Dict) -> List[str]:
    """The notes on a comparison's spread and interval. Three notions are kept apart: zero spread between seeds
    (exactly the same contrast in every seed), a degenerate bootstrap (every resample equal - said beside the
    bootstrap interval it describes) and zero width (the reported interval's two computed ends coincide). A
    result saved before the spread was recorded gets the two notes it had."""
    if "between_seed_spread" not in c:
        return [DEGENERATE_NOTE] if c.get("degenerate") else [ZERO_WIDTH_NOTE] if c.get("zero_width") else []
    state, reason, out = c["between_seed_spread"], c.get("spread_reason"), []
    if state == "zero":
        out.append(ZERO_SPREAD_NOTE)
    elif state == "positive-unrepresentable":
        out.append(f"positive spread beyond binary64's range ({reason}) - not a constant pilot, no interval")
    elif state == "undetermined" and reason != FEW_CONTRIBUTING:
        out.append(f"spread undetermined: {reason} - no interval, no seed count, no conclusion")
    if "sensitivity_ci" not in c:                     # the reported interval is the percentile interval itself
        if c.get("degenerate"):
            out.append(DEGENERATE_NOTE)
        elif c.get("zero_width"):
            out.append(ZERO_WIDTH_NOTE)
    elif state == "positive" and c.get("zero_width"):
        out.append(COINCIDENT_NOTE)
    return out


# ---------------------------------------------------------------- reading a state: the report and Studio alike

NON_FINITE_RECORDED = ("A value that is not finite was recorded in these comparisons. They are shown as recorded. "
                       "This version refuses such a value as an analysis error: they are not a valid analysis of this "
                       "version.")
LEGACY_NOTE = ("These comparisons were written before result states existed; they are shown as recorded and are "
               "not a confirmatory statement of this version.")
STATE_WORDS = {"confirmatory": "confirmatory", "exploratory": "exploratory", "descriptive": "descriptive only"}
WITHHELD_WORDS = {"too_few_seeds": f"fewer than {FEW_SEEDS} seeds", "zero_spread": "the same contrast in every seed",
                  "spread_undetermined": "the spread between seeds could not be determined",
                  "rarity_caution": "an extreme event rate that was not declared rare",
                  "zero_width": "the two ends of the interval are equal",
                  "interval_includes_zero": "the interval includes zero"}


def _count(n, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def reason_text(r: Dict) -> str:
    """One reason a comparison is not confirmatory, in words."""
    code = r["code"]
    if code == "not_primary":
        return ("the primary outcome in one world configuration, not the prespecified contrast"
                if r.get("role") == "by_world" else "not a prespecified primary contrast")
    if code == "invalid_checks":
        return "missing or invalid experiment checks (" + ", ".join(r["checks"]) + ")"
    if code == "no_checks":
        return "computed without the checks of an experiment"
    if code == "check_failed":
        return f"a check in scope failed ({', '.join(r.get('checks') or [])})"
    if code == "check_not_executed":
        return f"a check in scope was not executed ({', '.join(r.get('checks') or [])})"
    if code == "family_scope_not_stated":
        return "several strata and no stated family scope"
    if code in ("environment_untested", "environment_unknown"):
        sides = " and ".join("of the worlds" if x == "simulation" else "of the analysis" for x in r.get("sides") or [])
        return (f"the numerical environment {sides} is "
                + ("not a tested combination" if code == "environment_untested" else "not recorded"))
    if code == "stratum_missing":
        return f"{_count(r.get('strata'), 'declared stratum has', 'declared strata have')} no complete world"
    if code == "known_inadequate":
        return "known inadequate in the tested conditions"
    if code == "outside_tested_conditions":
        return "outside the tested conditions"
    if code == "family_not_validated":
        return "a family of primary contrasts without matching evidence"
    if code == "outcome_missing":
        return (f"{_count(r.get('subjects'), 'matched subject has', 'matched subjects have')} a missing outcome - "
                "the estimate is over complete cases")
    if code == "execution_missing":
        return f"{_count(r.get('worlds'), 'world', 'worlds')} not complete under both sides"
    if code == "population_mismatch":
        return f"{_count(r.get('subjects'), 'subject exists', 'subjects exist')} under one side only"
    if code == "conditional_on_reaching":
        return "a time among the subjects who reached the event under both sides"
    if code == "estimate_unavailable":
        return "the estimate is unavailable"
    if code == "interval_unavailable":
        return "no interval could be computed"
    return str(code)


def state_note(c: Dict) -> Optional[str]:
    """The state of a comparison and why, as the report and Studio print it - None for a comparison saved
    before states existed. A state decided under a rule this version does not know is shown as recorded."""
    st = c.get("state")
    if not st:
        return None
    if st.get("rule") != RULE:
        return (f"{st.get('state')} - decided under a rule this version does not know ({st.get('rule')}): shown as "
                "recorded")
    if st["state"] == "confirmatory":         # with why it has no direction, in words of its own: the notes on
        held = [WITHHELD_WORDS.get(w, w) for w in st.get("direction_withheld") or []]   # seeds and spread stay
        return ("confirmatory: a prespecified primary contrast, within tested conditions, every check in scope "
                "passed, nothing missing" + (f" - no direction: {', '.join(held)}" if held else ""))
    where = _outside_condition(c)             # "outside the tested conditions" is said once, with its condition
    return f"{STATE_WORDS[st['state']]}: " + "; ".join(
        where if where and r["code"] == "outside_tested_conditions" else reason_text(r) for r in st["reasons"])


TESTED_WORDS = {"within": "within empirically tested conditions", "inadequate": "known inadequate here",
                "outside": "outside the tested conditions"}


def _outside_condition(c: Dict) -> Optional[str]:
    """"outside the tested conditions: <which condition>" where the state of a comparison names that reason and
    the condition is recorded - then the state line carries it and no separate note repeats it."""
    st, tested = c.get("state") or {}, c.get("tested") or {}
    if st.get("rule") != RULE or st.get("state") == "confirmatory" or tested.get("state") != "outside":
        return None
    if not any(r.get("code") == "outside_tested_conditions" for r in st.get("reasons") or []):
        return None
    return f"{TESTED_WORDS['outside']}: {tested.get('reason')}"


def tested_note(c: Dict) -> Optional[str]:
    """The note on a comparison's relation to the tested conditions, as the report and Studio print it beside
    the state line - None where nothing is recorded, and where the state line already says it (a comparison
    outside the tested conditions whose state names that reason)."""
    tested = c.get("tested") or {}
    if not tested or _outside_condition(c):
        return None
    return f"{TESTED_WORDS.get(tested.get('state'), tested.get('state'))}: {tested.get('reason')}"


def sensitivity_note(c: Dict) -> Optional[str]:
    """For a flag with missing outcomes whose worst and best case agree in sign: a statement about this sample."""
    if ((c.get("state") or {}).get("shows") or {}).get("direction") != "sensitivity":
        return None
    side = f" ({c['sensitivity_direction']} better)" if c.get("sensitivity_direction") else ""
    return (f"sensitivity: the direction{side} holds over every completion of the missing values in this sample - "
            "not a significance statement, no interval")


def sensitivity_label(c: Dict) -> str:
    """The name of the percentile range beside a t interval: it carries the mark of the interval it stands
    beside - exploratory where that interval is shown on request."""
    return "sensitivity (percentile, exploratory)" if c.get("exploratory") else "sensitivity (percentile)"


def occurrence_note(c: Dict) -> Optional[str]:
    """For a reach endpoint (`reached:<time metric>`): the estimate as an increase or a decrease of the event's
    occurrence. Whether occurring is better or worse is not declared for it and is never said."""
    if not c.get("reach_of") or c.get("difference") is None:
        return None
    if c["difference"] == 0:
        return (f"occurrence of the event: no difference between {c['agent']} and {c['reference']} (no better or "
                "worse is declared for it)")
    return (f"occurrence of the event: {'an increase' if c['difference'] > 0 else 'a decrease'} under {c['agent']} "
            f"against {c['reference']} (no better or worse is declared for it)")


def interval_cell(c: Dict) -> str:
    """The interval column of a comparison: the reported interval, or why there is none. An interval that the
    state does not show is not in the result; a comparison saved before states existed keeps the reading it was
    saved with (its computed interval is never printed)."""
    if c.get("difference") is None and not c.get("difference_reason"):
        return "-"                                      # nothing to compare; an unavailable estimate goes on
    if c.get("ci"):
        r4 = lambda x: round(x, 4) + 0.0                # noqa: E731 - presentation only; -0.0 shown as 0.0
        return f"[{r4(c['ci'][0])}, {r4(c['ci'][1])}]" + (" (exploratory)" if c.get("exploratory") else "")
    available = c.get("interval_available") if "state" in c else c.get("interval_computed") is not None
    return "- (estimate only)" if available else no_interval_text(c)


def lines(result: Dict, analysis: Optional[Dict]) -> List[str]:
    """Markdown for the summary."""
    alpha = result.get("alpha", (analysis or {}).get("alpha", 0.05))

    def r4(x):
        return round(x, 4) + 0.0                    # presentation only; -0.0 shown as 0.0

    def row(c, world=""):
        unit = f" {c['unit']}" if c.get("unit") else ""
        # an estimate that could not be computed is "unavailable", with its reason in the notes; "-" is for
        # a comparison with nothing to compare
        unavailable = c["difference"] is None and bool(c.get("difference_reason"))
        shown = c["difference"] is not None or unavailable
        if not shown:
            value, ci = "-", "-"
        else:
            value = "unavailable" if unavailable else f"{r4(c['difference']):+}{unit}"
            ci = interval_cell(c)
        extra = [note for note in (state_note(c), sensitivity_note(c)) if note and shown]
        if shown and tested_note(c):
            extra.append(tested_note(c))
        extra += unavailable_notes(c)
        if c.get("sensitivity_ci"):
            extra.append(f"{sensitivity_label(c)}: [{r4(c['sensitivity_ci'][0])}, {r4(c['sensitivity_ci'][1])}]"
                         + sensitivity_suffix(c))
        rr = c.get("rarity") or {}
        if rr.get("state") == "caution":                 # one line per comparison, every rare arm in it
            extra.append(f"CAUTION: {'; '.join(rr['reasons'])} ({rr['estimand'].replace('_', '-')}, {rr['seeds']} "
                         "usable paired seeds); rarity was not prespecified. Coverage may be inadequate in this "
                         "regime. The prespecified interval method is unchanged; no directional conclusion is "
                         "asserted")
        elif rr.get("state") == "unavailable":
            extra.append("event rate unavailable: no complete pair")
        if c.get("few_seeds") and shown:
            extra.append(f"few seeds ({c['seeds']}) - weak evidence")
        extra += interval_notes(c)
        if c.get("direction") and not c.get("favours") and c["difference"] is not None:
            extra.append(f"direction only: {c['direction']} (descriptive - no inferential conclusion)")
        if c.get("conditional"):
            extra.append(f"conditional: both reached it ({c['agent']} {c['reached'][c['agent']]}, "
                         f"{c['reference']} {c['reached'][c['reference']]} of {c['patients']})")
        if occurrence_note(c):
            extra.append(occurrence_note(c))
        if c.get("occurrence"):
            o = c["occurrence"]
            extra.append(f"occurrence (matched subjects): both {o['both']}, only {c['agent']} {o['only_agent']}, "
                         f"only {c['reference']} {o['only_reference']}, neither {o['neither']}, status missing "
                         f"{o['status_missing']}")
        if c["only_agent"] or c["only_reference"]:
            extra.append(f"reached under one only: {c['agent']} {c['only_agent']}, "
                         f"{c['reference']} {c['only_reference']}")
        if c.get("incomplete_worlds"):
            extra.append(f"{c['incomplete_worlds']} incomplete worlds left out")
        if c.get("bounds"):
            b = c["bounds"]
            text = (f"worst/best case over {b['missing_values']} missing: [{r4(b['lower'])}, {r4(b['upper'])}]"
                    if b["subjects"] else "no patient to bound")
            if b["worlds_unknown_size"]:
                text += f" (+{b['worlds_unknown_size']} worlds lost under both - size unknown, not bounded)"
            extra.append(text)
        if c.get("sizing"):
            s = c["sizing"]
            need = s["seeds_needed"] if s["seeds_needed"] is not None else s.get("note", "indeterminate")
            extra.append(f"seeds needed for {s['minimal_difference']} at power {s['power']} (planning): "
                         f"{need} (run: {s['seeds_run']})")
        return (f"| {c['agent']} - {c['reference']} | {world or c['metric']} | {'yes' if c['safety'] else ''} | "
                f"{c['better'] or ''} | {c['n']}/{c['patients']} | {value} | {ci} | {c['favours'] or ''} | "
                f"{'; '.join(extra)} |")
    level = f"{(1 - alpha) * 100:g} %"
    head = [f"| Comparison | Measure | Safety | Better | n | Difference | {level} CI (seeds) | Favours | |",
            "|---|---|---|---|---|---|---|---|---|"]
    out = []
    every = (result.get("primary") or []) + (result.get("exploratory") or []) + (result.get("primary_by_world") or [])
    if any("state" not in c for c in every):
        out += ["", LEGACY_NOTE]
    if any(NON_FINITE_VALUE in (c.get(k) for k in ("difference_reason", "interval_reason", "sensitivity_reason",
                                                   "agent_mean_reason", "reference_mean_reason")) for c in every):
        out += ["", NON_FINITE_RECORDED]
    conditions = result.get("operating_conditions")
    if conditions is not None:
        out += ["", f"Statistics - {VALIDATED}."]
        out += [f"- {c}" for c in conditions]
    for notice in (analysis or {}).get("notices") or []:
        out += ["", f"Notice: {notice}"]
    if result["primary"]:
        mult = result.get("multiplicity") or {}
        a_p = mult.get("alpha_per_contrast", alpha)
        out += ["", f"Primary outcome, fixed before the run: {analysis['primary']} (analysis digest "
                    f"{analysis.get('_digest', '?').split(':')[-1][:12]}). Paired per patient, agent minus reference; "
                    f"estimand {result.get('estimand', 'patient_weighted')}. Primary family: "
                    f"{len(mult.get('family', result['primary']))} contrast(s), {mult.get('method', 'none')}"
                    + (f" - simultaneous intervals, each at {(1 - a_p) * 100:g} %." if a_p != alpha else "."), ""]
        out += [h.replace(f"{(1 - alpha) * 100:g} % CI", f"{(1 - a_p) * 100:g} % CI") for h in head]
        out += [row(c) for c in result["primary"]]
        if result["primary_by_world"]:
            out += ["", "Primary outcome per world configuration (exploratory, unadjusted):", ""] + head
            out += [row(c, ", ".join(f"{k}={v}" for k, v in c["world"].items())) for c in result["primary_by_world"]]
    out += ["", "Exploratory comparisons (not fixed in advance, no correction for multiple comparisons):", ""]
    out += head + [row(c) for c in result["exploratory"]]
    return out
