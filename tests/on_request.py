"""For tests of the numbers of an interval: what a comparison computed, where its result shows none.

A comparison holds only the interval its state shows; an interval that is not shown is in no field of the
result (0.5.5). A test of the arithmetic still has to see it. Two ways, neither part of the package:

- `paired`: one call of `stats.paired`, watched: the interval the comparison computed for its own method is
  read where it is computed (the return values of `stats.t_details` and `stats.percentile_interval`) and put
  beside the result under test-side keys - `interval_computed`, `percentile_computed`,
  `percentile_reason_computed`. The result itself is untouched: what it shows is what the state shows.
- `compare`, `compare_axis`: the same call again with the interval requested, as a user would
  (`exploratory_intervals`); `interval_computed` is then what that request shows (None where the state forbids
  every interval)."""
from planspiel import stats
from planspiel.experiment import CHECKS

LISTS = ("primary", "exploratory", "primary_by_world")
PASSED = object()  # request comparison-specific evidence in the wrappers below
CONFIRMED = {"primary": True, "checks": PASSED}


def passed(rows, engine=None):
    """Synthetic all-pass evidence covering these worlds and their configurations."""
    from planspiel.experiment import check
    from planspiel.temporal import complete
    worlds = []
    for row in rows:
        world = complete(engine, row.get("config"))
        if world not in worlds:
            worlds.append(world)
    records = []
    for name, spec in CHECKS.items():
        if spec["scope"] != "world":
            continue
        if name == "temporal_integrity":
            records.append(dict(check(name, [None] * len(worlds)),
                                by_configuration=[{"world": w, "status": "passed"} for w in worlds]))
        else:
            records.append(check(name, [None] * len(rows), rows))
    return records


def _evidence(kw, rows, engine):
    if kw.get("checks") is PASSED:
        kw["checks"] = passed(rows, engine)


def paired(*args, **kw):
    _evidence(kw, *args[:2])
    seen = {}
    real_t, real_p = stats.t_details, stats.percentile_interval

    def t_details(*a, **k):
        seen["t"] = real_t(*a, **k)
        return seen["t"]

    def percentile_interval(*a, **k):
        seen["p"] = real_p(*a, **k)
        return seen["p"]

    stats.t_details, stats.percentile_interval = t_details, percentile_interval
    try:
        r = stats.paired(*args, **kw)
    finally:
        stats.t_details, stats.percentile_interval = real_t, real_p
    boot = seen.get("p")
    percentile = list(boot.interval) if boot is not None and boot.interval is not None else None
    t = (seen.get("t") or {}).get("ci")
    by_t = (r.get("tested") or {}).get("method") == "t"
    return {**r, "interval_computed": (list(t) if t else None) if by_t else percentile,
            "percentile_computed": percentile,
            "percentile_reason_computed": boot.reason if boot is not None else r.get("difference_reason")}


def _beside(plain, asked):
    return {**plain, "interval_computed": asked.get("ci")}


def compare(rows, engine, analysis, agents, **kw):
    _evidence(kw, rows, engine)
    plain = stats.compare(rows, engine, analysis, agents, **kw)
    asked = stats.compare(rows, engine, {**(analysis or {}), "exploratory_intervals": True}, agents, **kw)
    return {**plain, **{key: [_beside(a, b) for a, b in zip(plain[key], asked[key])] for key in LISTS}}


def compare_axis(rows, engine, analysis, **kw):
    _evidence(kw, rows, engine)
    plain = stats.compare_axis(rows, engine, analysis, **kw)
    asked = stats.compare_axis(rows, engine, {**analysis, "exploratory_intervals": True}, **kw)
    return {**plain, "strata": [{**p, **{key: [_beside(a, b) for a, b in zip(p[key], q[key])] for key in LISTS}}
                                for p, q in zip(plain["strata"], asked["strata"])]}


def asked_compare(rows, engine, analysis, agents, **kw):
    """One call, with the interval requested: for tests that count what a comparison calls."""
    _evidence(kw, rows, engine)
    res = stats.compare(rows, engine, {"exploratory_intervals": True, **(analysis or {})}, agents, **kw)
    return {**res, **{key: [{**c, "interval_computed": c.get("ci")} for c in res[key]] for key in LISTS}}
