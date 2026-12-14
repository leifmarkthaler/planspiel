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
seed, quantiles by linear interpolation (Hyndman-Fan type 7). Values are kept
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

Times compare only patients who reached the event under both agents - a
conditional, descriptive subset, not the overall policy effect: a policy that
treats more patients can look slower among those both treated. How many
reached it under each agent is reported beside it.
"""
import math
import random
from statistics import NormalDist
from typing import Dict, List, Optional, Sequence, Tuple

from .scenarios import subjects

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


# ---------------------------------------------------------------- the one cluster bootstrap

def quantile(xs: Sequence[float], q: float) -> float:
    """The q-quantile of sorted values, linear between order statistics (type 7)."""
    if not xs:
        raise ValueError("no values")
    h = (len(xs) - 1) * q
    lo = math.floor(h)
    return xs[lo] + (h - lo) * (xs[min(lo + 1, len(xs) - 1)] - xs[lo])


def estimate(clusters: Sequence[Cluster], estimand: str = "patient_weighted") -> float:
    """The estimand from per-seed (sum, count): patient_weighted sum/sum,
    seed_weighted the mean of the seeds' means."""
    if estimand not in ESTIMANDS:
        raise ValueError(f"estimand {estimand!r} - one of {ESTIMANDS}")
    if estimand == "patient_weighted":
        return sum(d for d, _ in clusters) / sum(n for _, n in clusters)
    return sum(d / n for d, n in clusters) / len(clusters)


def bootstrap_distribution(clusters: Sequence[Cluster], estimand: str = "patient_weighted", reps: int = BOOTSTRAP,
                           rng_seed: int = RNG_SEED) -> Optional[List[float]]:
    """The estimand over `reps` resamples of whole clusters, sorted; None with
    fewer than two clusters."""
    clusters = [c for c in clusters if c[1] > 0]
    k = len(clusters)
    if k < 2:
        return None
    rng, idx, out = random.Random(rng_seed), range(k), []
    for _ in range(reps):
        out.append(estimate([clusters[i] for i in rng.choices(idx, k=k)], estimand))
    out.sort()
    return out


def cluster_bootstrap(clusters: Sequence[Cluster], estimand: str = "patient_weighted", alpha: float = 0.05,
                      reps: int = BOOTSTRAP, rng_seed: int = RNG_SEED) -> Optional[List[float]]:
    """A (1 - alpha) percentile interval, resampling whole clusters; None with
    fewer than two clusters. Full precision. The default interval."""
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
    evaluated by the benchmark (docs/validation/ademp.md)."""
    clusters = [c for c in clusters if c[1] > 0]
    dist = dist if dist is not None else bootstrap_distribution(clusters, estimand, reps, rng_seed)
    if dist is None:
        return None
    if dist[0] == dist[-1]:
        return [dist[0], dist[0]]                      # degenerate - every resample equal
    theta = estimate(clusters, estimand)
    below = sum(1 for x in dist if x < theta) + 0.5 * sum(1 for x in dist if x == theta)
    share = min(max(below / len(dist), 0.5 / len(dist)), 1 - 0.5 / len(dist))
    nd = NormalDist()
    z0 = nd.inv_cdf(share)
    jack = [estimate(clusters[:i] + clusters[i + 1:], estimand) for i in range(len(clusters))]
    mean = sum(jack) / len(jack)
    num = sum((mean - j) ** 3 for j in jack)
    den = 6 * sum((mean - j) ** 2 for j in jack) ** 1.5
    a = num / den if den else 0.0
    out = []
    for q in (alpha / 2, 1 - alpha / 2):
        z = nd.inv_cdf(q)
        adj = nd.cdf(z0 + (z0 + z) / (1 - a * (z0 + z)))
        out.append(quantile(dist, min(max(adj, 0.0), 1.0)))
    return out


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


def t_interval(clusters: Sequence[Cluster], estimand: str = "patient_weighted",
               alpha: float = 0.05) -> Optional[Tuple[List[float], float]]:
    """A cluster-robust t interval without resampling: the estimate +- t(S-1)
    x SE, SE from the seeds' contributions - their means (seed-weighted) or
    their linearised contributions (D_s - theta N_s) / mean(N) (patient-
    weighted, a ratio estimator). ([lower, upper], SE); None with fewer than
    two clusters. Not the default - evaluated by the benchmark."""
    clusters = [c for c in clusters if c[1] > 0]
    k = len(clusters)
    if k < 2:
        return None
    theta = estimate(clusters, estimand)
    if estimand == "seed_weighted":
        u = [d / n for d, n in clusters]
    else:
        mean_n = sum(n for _, n in clusters) / k
        u = [(d - theta * n) / mean_n for d, n in clusters]
    m = sum(u) / k
    se = (sum((x - m) ** 2 for x in u) / (k - 1)) ** 0.5 / k ** 0.5
    h = t_quantile(1 - alpha / 2, k - 1) * se
    return [theta - h, theta + h], se


def clusters_of(values_by_seed: Dict) -> List[Cluster]:
    """{seed: [values]} -> [(sum, count)] in seed order."""
    return [(sum(v), len(v)) for _, v in sorted(values_by_seed.items(), key=lambda kv: str(kv[0])) if v]


def seeds_needed(sd: Optional[float], delta: Optional[float], alpha: float = 0.05, power: float = 0.8) -> Optional[int]:
    """Seeds to detect `delta` (two-sided, normal approximation) from the SD of
    the per-seed quantity - None without a delta, an SD, or with SD 0 (a pilot
    without variation says nothing about the variance)."""
    if not delta or sd is None or sd == 0:
        return None
    z = NormalDist().inv_cdf(1 - alpha / 2) + NormalDist().inv_cdf(power)
    return max(2, math.ceil((z * sd / abs(delta)) ** 2))


def sizing(clusters: Sequence[Cluster], estimand: str, delta: float, alpha: float, power: float) -> Dict:
    """Planning: seeds needed for `delta`, for the estimand reported."""
    out = {"minimal_difference": delta, "power": power, "alpha": alpha, "seeds_run": len(clusters),
           "method": "normal approximation, two-sided - planning only, not a guarantee"}
    if len(clusters) < 2:
        return {**out, "seeds_needed": None, "sd": None, "enough": False,
                "note": "indeterminate: one seed - no variance between seeds"}
    if estimand == "seed_weighted":
        u = [d / n for d, n in clusters]
        out["basis"] = "SD of the per-seed mean differences"
    else:
        theta = estimate(clusters, estimand)
        mean_n = sum(n for _, n in clusters) / len(clusters)
        u = [(d - theta * n) / mean_n for d, n in clusters]
        out["basis"] = "SD of the seeds' linearised contributions (D_s - theta N_s) / mean(N) - ratio estimator"
    m = sum(u) / len(u)
    sd = (sum((x - m) ** 2 for x in u) / (len(u) - 1)) ** 0.5
    need = seeds_needed(sd, delta, alpha, power)
    out.update(sd=sd, seeds_needed=need, enough=need is not None and len(clusters) >= need)
    if sd == 0:
        out["note"] = "indeterminate: no variation between the pilot's seeds - not evidence of zero variance"
    return out


# ---------------------------------------------------------------- pairing

def _world_key(r: Dict):
    return r["config"]["seed"], tuple(sorted((k, v) for k, v in r["config"].items() if k != "seed"))


def _by_patient(rows: List[Dict], engine, name: str, metric: str) -> Dict:
    """(seed, world key, patient) -> value, over the agent's complete worlds.
    A key twice is an error, never overwritten."""
    out = {}
    for r in rows:
        if r["method"] == "original" and r["ok"] and r["agent"] == name:
            final = r["steps"][-1]["state"] if r["steps"] else r["start"]
            seed, world = _world_key(r)
            for pid in subjects(engine, final):
                key = (seed, world, pid)
                if key in out:
                    raise ValueError(f"{name}: patient {pid} of seed {seed} {dict(world)} twice")
                out[key] = _value(engine.outcome(final, pid).get(metric))
    return out


def pairs(rows: List[Dict], engine, agent: str, reference: str, metric: str) -> Dict:
    """Per patient, (seed, world key, patient) -> (agent's value, reference's
    value), over worlds complete under both agents."""
    a, b = _by_patient(rows, engine, agent, metric), _by_patient(rows, engine, reference, metric)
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


def bounds(rows: List[Dict], engine, agent: str, reference: str, metric: str) -> Dict:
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
    den = denominators(rows, engine, agent, reference)
    complete = {w for name in (agent, reference) for w in _complete_worlds(rows, name)}
    attempted = {_world_key(r) for r in rows if r["method"] == "original" and r["agent"] in (agent, reference)}
    return {**bounds_from_values(a, b), "worlds_unknown_size": len(attempted - complete),
            "lost_worlds": den["lost_worlds"]}


def _complete_worlds(rows: List[Dict], name: str) -> set:
    return {_world_key(r) for r in rows if r["method"] == "original" and r["ok"] and r["agent"] == name}


def denominators(rows: List[Dict], engine, agent: str, reference: str) -> Dict:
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
                 missing: bool) -> Dict:
    """The analysis's state against the empirically tested operating conditions
    (planspiel.conditions, from the archived ADEMP results): the interval method the
    tests recommend for this outcome kind and whether these conditions were tested -
    within / inadequate / outside, with the reason. Fixed rules - never a method chosen
    from the results."""
    from . import conditions
    outcome = OUTCOME_KIND.get(kind, "continuous")
    method = "percentile" if outcome == "binary" else "t"       # cluster t primary for continuous / count (2B, 2C)
    query = dict(comparison=comparison, outcome=outcome, rare=bool(rare), clusters=clusters, estimand=estimand)
    if comparison == "family":
        query.update(method="percentile-bonferroni", missing=bool(missing))
    else:
        query["method"] = method
    state = conditions.lookup(conditions.load_table(), seeds, **query)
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


def paired(rows: List[Dict], engine, agent: str, reference: str, metric: str, alpha: float = 0.05,
           minimal_difference: Optional[float] = None, power: float = 0.8,
           estimand: str = "patient_weighted", reps: int = BOOTSTRAP, rare: bool = False,
           comparison: str = "agents", exploratory_intervals: bool = False) -> Dict:
    m = engine.METRICS[metric]
    got = pairs(rows, engine, agent, reference, metric)
    both = {k: v for k, v in got.items() if v[0] is not None and v[1] is not None}
    den = denominators(rows, engine, agent, reference)
    out = {"metric": metric, "kind": m["kind"], "unit": m.get("unit"), "better": m.get("better"),
           "safety": bool(m.get("safety")), "agent": agent, "reference": reference, "estimand": estimand,
           "patients": len(got), "n": len(both),
           # worlds left out because a run of either agent did not complete - counted, never silent
           "incomplete_worlds": den["lost_worlds"], "denominators": den,
           "only_agent": sum(1 for a, b in got.values() if a is not None and b is None),
           "only_reference": sum(1 for a, b in got.values() if a is None and b is not None),
           "neither": sum(1 for a, b in got.values() if a is None and b is None),
           "missingness": missingness(got, den),
           "inference": {"method": "percentile bootstrap over seeds", "reps": reps, "rng_seed": RNG_SEED,
                         "alpha": alpha, "quantile": QUANTILE}}
    if m["kind"] == "time":
        out["conditional"] = "among patients who reached it under both agents - not the overall policy effect"
        out["reached"] = {agent: out["n"] + out["only_agent"], reference: out["n"] + out["only_reference"]}
    # bounds before anything else: with no complete pair they are all there is
    if m["kind"] == "flag" and estimand == "patient_weighted":
        b = bounds(rows, engine, agent, reference, metric)
        if b["missing_values"] or b["worlds_unknown_size"]:
            out["bounds"] = b
    binary = OUTCOME_KIND.get(m["kind"]) == "binary"
    if not both:
        if binary:                               # no complete pair: no denominator - unavailable, not zero
            out["rarity"] = {"state": "unavailable", "observed_rare": None, "declared_rare": bool(rare),
                             "reasons": ["no complete pair - no denominator for an event rate"]}
        return {**out, "difference": None, "ci": None, "favours": None, "seeds": 0, "few_seeds": True}
    by_seed: Dict = {}
    for (seed, _w, _p), (a, b) in both.items():
        by_seed.setdefault(seed, []).append((a, b))
    diffs = clusters_of({s: [a - b for a, b in v] for s, v in by_seed.items()})
    diff = estimate(diffs, estimand)
    if not 0 < alpha < 1:
        raise ValueError(f"alpha {alpha} - between 0 and 1")
    dist = bootstrap_distribution(diffs, estimand, reps)
    percentile_ci = None if dist is None else [quantile(dist, alpha / 2), quantile(dist, 1 - alpha / 2)]
    sizes = {n for _, n in diffs}
    missing = bool(out["only_agent"] or out["only_reference"] or out["neither"] or out["incomplete_worlds"])
    tested = tested_state(m["kind"], len(diffs), "equal" if len(sizes) == 1 else "unequal", estimand, rare,
                          comparison, missing)
    tested = eligibility(tested, out["missingness"])
    if tested["method"] == "t":                                    # continuous / count: the cluster t primary,
        t = t_interval(diffs, estimand, alpha)                     # the percentile a sensitivity analysis
        ci = list(t[0]) if t else None
        out["sensitivity_ci"] = percentile_ci
        out["inference"] = {**out["inference"], "method": "cluster t over seeds (Student t, S - 1 df)",
                            "sensitivity": "percentile bootstrap over seeds"}
    else:
        ci = percentile_ci
    degenerate = dist is not None and dist[0] == dist[-1]          # every resample equal
    zero_width = bool(ci) and ci[0] == ci[1]                       # equal bounds - resamples may still differ
    few = len(diffs) < FEW_SEEDS
    # the three reporting states: within tested conditions - the interval; known inadequate - the
    # estimate only; outside - the estimate, an exploratory interval only if asked for
    out["tested"] = tested
    if tested["state"] == "within":
        reported = ci
    elif tested["state"] == "outside" and exploratory_intervals:
        reported, out["exploratory"] = ci, True
    else:
        reported = None
    better_side = None
    if diff and m.get("better"):
        better_side = agent if (diff < 0) == (m["better"] == "lower") else reference
    # an inferential conclusion needs an interval that excludes 0, is not of zero width, and
    # enough seeds; otherwise only the descriptive direction is reported
    caution = False
    if binary:
        out["rarity"] = rarity(by_seed, estimand, rare, agent, reference)
        caution = out["rarity"]["state"] == "caution"
        if caution:                              # the interval stays; it is marked, and no direction is asserted
            out["interval_caution"] = ("rarity was not prespecified and an arm's observed event rate is extreme "
                                       "with few seeds - coverage may be inadequate in this regime; the "
                                       "prespecified interval method is unchanged")
    favours = better_side if (reported and tested["state"] == "within" and not zero_width and not few
                              and not caution and (ci[0] > 0 or ci[1] < 0)) else None
    out.update(difference=diff, ci=reported, interval_computed=ci, favours=favours, direction=better_side, seeds=len(diffs), few_seeds=few,
               degenerate=degenerate, zero_width=zero_width,
               agent_mean=estimate(clusters_of({s: [a for a, _ in v] for s, v in by_seed.items()}), estimand),
               reference_mean=estimate(clusters_of({s: [b for _, b in v] for s, v in by_seed.items()}), estimand))
    if minimal_difference:
        out["sizing"] = sizing(diffs, estimand, minimal_difference, alpha, power)
    return out


VALIDATED = ("empirically tested operating conditions: docs/validation/conditions.md (derived from the archived "
             "ADEMP runs) - each comparison below says whether it lies within them")


def operating_conditions(rows: List[Dict], engine, primary: Optional[str], agents: List[str],
                         estimand: str = "patient_weighted", rare: Optional[List[str]] = None) -> List[str]:
    """General notes on the analysis's conditions (each comparison carries its own state):
    fewer than 30 seeds, missing outcomes and the missingness mechanisms ADEMP 2A found
    outside, the declared rare outcomes."""
    from . import conditions
    ok = [r for r in rows if r["method"] == "original" and r["ok"] and r["agent"] in agents]
    seeds = {r["config"]["seed"] for r in ok}
    out = []
    if len(seeds) < 30:
        out.append(f"{len(seeds)} seeds - no comparison was found adequate below 30 seeds in the tests")
    lost = [r for r in rows if r["method"] == "original" and r["agent"] in agents and not r["ok"]]
    if lost:
        m = conditions.load_table()["missingness"]
        out.append(f"{len(lost)} worlds incomplete - complete-case analysis; outcome-dependent loss "
                   f"({', '.join(m['outside'])}) lies outside the tested conditions: read the bounds first")
    if rare:
        out.append(f"declared rare: {', '.join(rare)} - compared under the rare-outcome conditions")
    return out


def compare(rows: List[Dict], engine, analysis: Optional[Dict], agents: List[str]) -> Dict:
    """The experiment's comparisons: the primary (if an analysis was fixed),
    then every other comparable metric as exploratory; per world
    configuration for the primary."""
    analysis = analysis or {}
    names = analysis.get("compare") or agents
    reference, others = names[0], names[1:]
    alpha = analysis.get("alpha", 0.05)
    estimand = analysis.get("estimand", "patient_weighted")
    reps = analysis.get("bootstrap", BOOTSTRAP)
    primary = analysis.get("primary")
    metrics = [k for k, m in engine.METRICS.items() if m["kind"] in COMPARED]
    # the primary family: the contrasts named in advance (default: every agent against the reference);
    # more than one -> Bonferroni simultaneous intervals at alpha / m
    family = analysis.get("primary_contrasts") or others
    method = analysis.get("multiplicity", "bonferroni")
    alpha_primary = alpha / len(family) if method == "bonferroni" and len(family) > 1 else alpha
    rare = list(analysis.get("rare") or [])
    explore = bool(analysis.get("exploratory_intervals"))
    out = {"reference": reference, "alpha": alpha, "estimand": estimand,
           "multiplicity": {"family": list(family), "method": method if len(family) > 1 else "none (one contrast)",
                            "alpha_per_contrast": alpha_primary},
           "primary": [], "exploratory": [], "primary_by_world": [],
           "operating_conditions": operating_conditions(rows, engine, primary, names, estimand, rare)}
    as_family = method == "bonferroni" and len(family) > 1
    for agent in others:
        for metric in metrics:
            is_primary = metric == primary and agent in family
            c = paired(rows, engine, agent, reference, metric, alpha_primary if is_primary else alpha,
                       analysis.get("minimal_difference") if is_primary else None, analysis.get("power", 0.8),
                       estimand, reps, rare=metric in rare,
                       comparison="family" if is_primary and as_family else "agents", exploratory_intervals=explore)
            out["primary" if is_primary else "exploratory"].append(c)
        if primary:
            worlds = sorted({tuple(sorted((k, v) for k, v in r["config"].items() if k != "seed")) for r in rows},
                            key=str)
            for w in worlds:
                sub = [r for r in rows
                       if tuple(sorted((k, v) for k, v in r["config"].items() if k != "seed")) == w]
                out["primary_by_world"].append({"world": dict(w), **paired(
                    sub, engine, agent, reference, primary, alpha, None, 0.8, estimand, reps,
                    rare=primary in rare, exploratory_intervals=explore)})
    out["exploratory"].sort(key=lambda c: not c["safety"])
    return out


def relabel(rows: List[Dict], axis: str) -> List[Dict]:
    """Rows of a comparison by world axis: the axis value becomes the 'agent' (`axis=value`) and
    leaves the configuration, so worlds pair by seed and the other axes."""
    out = []
    for r in rows:
        cfg = {k: v for k, v in r["config"].items() if k != axis}
        out.append({**r, "agent": f"{axis}={r['config'][axis]}", "config": cfg})
    return out


def compare_axis(rows: List[Dict], engine, analysis: Dict) -> Dict:
    """Conditions compared instead of agents (an experiment without decisions): each value of
    analysis.compare.axis against its reference, paired by seed - one comparison per combination
    of the other world axes, never pooled across them."""
    axis, reference = analysis["compare"]["axis"], analysis["compare"]["reference"]
    labelled = relabel([r for r in rows if r["method"] == "original"], axis)
    names = [f"{axis}={reference}"] + sorted({r["agent"] for r in labelled} - {f"{axis}={reference}"}, key=str)
    strata = sorted({tuple(sorted((k, v) for k, v in r["config"].items() if k != "seed")) for r in labelled}, key=str)
    out = {"axis": axis, "reference": names[0], "strata": []}
    for st in strata:
        sub = [r for r in labelled if tuple(sorted((k, v) for k, v in r["config"].items() if k != "seed")) == st]
        res = compare(sub, engine, {**analysis, "compare": names}, names)
        res["primary_by_world"] = []                      # the stratum is one world configuration
        out["strata"].append({"stratum": dict(st), **res})
    return out


def lines(result: Dict, analysis: Optional[Dict]) -> List[str]:
    """Markdown for the summary."""
    alpha = result.get("alpha", (analysis or {}).get("alpha", 0.05))

    def r4(x):
        return round(x, 4) + 0.0                    # presentation only; -0.0 shown as 0.0

    def row(c, world=""):
        unit = f" {c['unit']}" if c.get("unit") else ""
        if c["difference"] is None:
            value, ci = "-", "-"
        else:
            value = f"{r4(c['difference']):+}{unit}"
            tested = c.get("tested") or {}
            if c["ci"]:
                ci = f"[{r4(c['ci'][0])}, {r4(c['ci'][1])}]" + (" (exploratory)" if c.get("exploratory") else "")
            elif c.get("interval_computed") is None:
                ci = "(one seed)"
            else:
                ci = "- (estimate only)"
        extra = []
        tested = c.get("tested") or {}
        if tested and c["difference"] is not None:
            label = {"within": "within empirically tested conditions", "inadequate": "known inadequate here",
                     "outside": "outside the tested conditions"}[tested["state"]]
            extra.append(f"{label}: {tested['reason']}")
        if c.get("sensitivity_ci"):
            extra.append(f"sensitivity (percentile): [{r4(c['sensitivity_ci'][0])}, {r4(c['sensitivity_ci'][1])}]")
        rr = c.get("rarity") or {}
        if rr.get("state") == "caution":                 # one line per comparison, every rare arm in it
            extra.append(f"CAUTION: {'; '.join(rr['reasons'])} ({rr['estimand'].replace('_', '-')}, {rr['seeds']} "
                         "usable paired seeds); rarity was not prespecified. Coverage may be inadequate in this "
                         "regime. The prespecified interval method is unchanged; no directional conclusion is "
                         "asserted")
        elif rr.get("state") == "unavailable":
            extra.append("event rate unavailable: no complete pair")
        if c.get("few_seeds") and c["difference"] is not None:
            extra.append(f"few seeds ({c['seeds']}) - weak evidence")
        if c.get("degenerate"):
            extra.append("degenerate interval (every resample equal) - not demonstrated certainty")
        elif c.get("zero_width"):
            extra.append("zero-width interval (resamples differ, the quantiles coincide) - not demonstrated certainty")
        if c.get("direction") and not c.get("favours") and c["difference"] is not None:
            extra.append(f"direction only: {c['direction']} (descriptive - no inferential conclusion)")
        if c.get("conditional"):
            extra.append(f"conditional: both reached it ({c['agent']} {c['reached'][c['agent']]}, "
                         f"{c['reference']} {c['reached'][c['reference']]} of {c['patients']})")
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
    conditions = result.get("operating_conditions")
    if conditions is not None:
        out += ["", f"Statistics - {VALIDATED}."]
        out += [f"- {c}" for c in conditions]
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
