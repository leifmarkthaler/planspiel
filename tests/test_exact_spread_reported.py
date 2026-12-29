"""Zero width is a property of the interval a comparison reports.

`zero_width` says that the two ends of the reported interval (`ci`) coincide. When the tested conditions
withhold the interval, there is no reported interval: `ci` is None, `zero_width` is false, and neither the report
nor the figure says that bounds coincide. The computed interval stays in `interval_computed`, the bootstrap's own
`degenerate` flag, the exact spread between seeds and every eligibility rule stay as they are. Where an
exploratory interval is really shown, its two ends are compared like any other.
"""
import copy
import math

import pytest

import spread_reference as ref
import on_request
from planspiel import stats
from planspiel.studio import plots
from spread_reference import Checks

W = ref.WEIGHTINGS
COINCIDE = ("the bounds coincide", "the quantiles coincide", "zero-width interval")
UP = math.nextafter(2.0 ** 24, math.inf)


def one_step_at_2_24(seeds=30):
    """Two subjects per seed, B = 0, A = 2**24, except one seed where it is one floating-point step higher:
    a positive spread whose computed t interval has two equal ends."""
    return ({s: [UP, UP] if s == 0 else [2.0 ** 24, 2.0 ** 24] for s in range(seeds)},
            {s: [0.0, 0.0] for s in range(seeds)})


def constant(seeds=30, size=lambda s: 4, a=1.2, b=1.0):
    return {s: [a] * size(s) for s in range(seeds)}, {s: [b] * size(s) for s in range(seeds)}


def binary(seeds, size=lambda s: 4):
    """A = 1, 1, 0, 0, ... and B = 0, 1, 0, 0, ...: the same contrast 1/4 in every seed."""
    return ({s: [1.0, 1.0, 0.0, 0.0] * (size(s) // 4) for s in range(seeds)},
            {s: [0.0, 1.0, 0.0, 0.0] * (size(s) // 4) for s in range(seeds)})


def with_extra_subject(a):
    a = {s: {f"p{i}": v for i, v in enumerate(vals)} for s, vals in a.items()}
    a[0]["only_here"] = 9.0
    return a


def paired(*args, **kw):
    """The prespecified primary contrast of an experiment whose checks passed - so that "within the tested
    conditions" shows its interval - with the interval available on request beside it (`interval_computed`)."""
    return on_request.paired(*args, **{**on_request.CONFIRMED, **kw})


def rendered(c):
    text = stats.lines({"primary": [], "exploratory": [c], "primary_by_world": [], "reference": "B"}, None)
    line = next(l for l in text if l.startswith("| A - B |"))
    return line, [x.strip() for x in line.split("|")][7]


def check_reported(ck, c, state, spread, computed_coincide, differences):
    """What must hold of any comparison (12 checks)."""
    ck.eq("tested state", c["tested"]["state"], state)
    ck.eq("between_seed_spread", c.get("between_seed_spread"), spread)
    ci, computed = c["ci"], c["interval_computed"]
    ck.eq("zero_width is the reported interval's", c["zero_width"], bool(ci) and ci[0] == ci[1])
    # `computed`: what the comparison computed, read where it is computed (on_request) - it is in no field of
    # the result unless the state shows it
    ck.true("the interval was computed", bool(computed) and (
        computed_coincide is None or (computed[0] == computed[1]) is computed_coincide), computed)
    ck.true("a reported interval is the computed one", ci is None or ci == computed, ci)
    dist = stats.bootstrap_distribution(stats.clusters_of(differences), c["estimand"], c["inference"]["reps"])
    ck.eq("degenerate is the bootstrap's own flag", c["degenerate"], dist[0] == dist[-1])
    ck.eq("favours", c["favours"], None)
    line, cell = rendered(c)
    said = [w for w in COINCIDE if w in line]
    figure = [w for w in COINCIDE if any(w in text for _, text in plots.notes(c))]
    if ci is None:
        ck.eq("no reported interval: the report does not say that bounds coincide", said, [])
        ck.eq("no reported interval: neither does the figure", figure, [])
        ck.eq("the interval cell", cell, "- (estimate only)")
    else:
        ck.eq("a reported interval: the report says so exactly when its ends coincide",
              bool(said) or stats.ZERO_SPREAD_NOTE in line, ci[0] == ci[1])
        ck.eq("the figure says what the report says", figure, said)
        ck.true("the interval cell shows the interval", cell.startswith("["), cell)
    ck.eq("the figure's interval text is the report's", plots.interval_text(c), cell)
    missing = [text for kind, text in plots.notes(c) if kind != "favours" and text not in line]
    ck.eq("every note of the figure is in the row", missing, [])


def differences(a, b):
    def values(v):
        return list(v.values()) if isinstance(v, dict) else list(v)
    return {s: [x - y for x, y in zip(values(a[s]), values(b[s]))] for s in a if s in b}


# ---------------------------------------------------------------- a positive spread whose computed ends coincide

@pytest.mark.parametrize("exploratory", [False, True], ids=["plain", "exploratory"])
@pytest.mark.parametrize("weighting", W)
def test_one_step_at_2_24(weighting, exploratory):
    """30 equal seeds: within the tested conditions patient-weighted, outside them seed-weighted. Outside, the
    interval is withheld unless an exploratory interval is asked for - only then are there ends to compare."""
    a, b = one_step_at_2_24()
    ck = Checks(f"2^24 {weighting} {'exploratory' if exploratory else 'plain'}")
    c = paired(ref.rows(a, b), ref.engine(), "A", "B", "y", estimand=weighting,
                     exploratory_intervals=exploratory)
    state = "within" if weighting == "patient_weighted" else "outside"
    check_reported(ck, c, state, "positive", True, differences(a, b))
    shown = state == "within" or exploratory
    ck.eq("the interval is reported", c["ci"] is not None, shown)
    ck.eq("zero_width", c["zero_width"], shown)
    ck.eq("marked exploratory", bool(c.get("exploratory")), state == "outside" and exploratory)
    line, _ = rendered(c)
    ck.eq("the note of a positive spread whose ends coincide", line.count(stats.COINCIDENT_NOTE), 1 if shown else 0)
    ck.eq("in the figure too", sum(1 for _, t in plots.notes(c) if t == stats.COINCIDENT_NOTE), 1 if shown else 0)
    ck.done(17)


@pytest.mark.parametrize("seeds", [5, 200])
def test_one_step_at_2_24_with_few_and_with_many_seeds(seeds):
    for w in W:
        a, b = one_step_at_2_24(seeds)
        ck = Checks(f"2^24 {seeds} seeds {w}")
        c = paired(ref.rows(a, b), ref.engine(), "A", "B", "y", estimand=w)
        table = stats.tested_state("grade", seeds, "equal", w, False, "agents", False)["state"]
        check_reported(ck, c, table, "positive", None, differences(a, b))     # with 5 seeds the ends differ
        computed = c["interval_computed"]
        ck.eq("zero_width", c["zero_width"], table == "within" and computed[0] == computed[1])
        ck.done(13)


# ---------------------------------------------------------------- exactly constant contrasts

@pytest.mark.parametrize("exploratory", [False, True], ids=["plain", "exploratory"])
@pytest.mark.parametrize("weighting", W)
def test_a_constant_contrast(weighting, exploratory):
    """Zero spread: the t interval's ends are the estimate. That is said of the interval only where it is
    reported; the zero spread itself is reported either way."""
    a, b = constant()
    ck = Checks(f"constant {weighting} {'exploratory' if exploratory else 'plain'}")
    c = paired(ref.rows(a, b), ref.engine(), "A", "B", "y", estimand=weighting,
                     exploratory_intervals=exploratory)
    state = "within" if weighting == "patient_weighted" else "outside"
    check_reported(ck, c, state, "zero", True, differences(a, b))
    shown = state == "within" or exploratory
    ck.eq("zero_width", c["zero_width"], shown)
    line, _ = rendered(c)
    ck.eq("the zero spread is named in the report either way", line.count(stats.ZERO_SPREAD_NOTE), 1)
    ck.eq("and in the figure", sum(1 for _, t in plots.notes(c) if t == stats.ZERO_SPREAD_NOTE), 1)
    ck.eq("direction is kept", c["direction"], "A")
    ck.done(16)


@pytest.mark.parametrize("weighting", W)
@pytest.mark.parametrize("why", ["lost_world", "population_mismatch"])
def test_a_lost_world_or_a_population_mismatch_withholds_and_nothing_coincides(why, weighting):
    for label, (a, b), spread in (("constant", constant(), "zero"), ("2^24", one_step_at_2_24(), "positive")):
        ck = Checks(f"{why} {label} {weighting}")
        if why == "lost_world":
            rows = ref.rows(a, b, ok={("A", 29): False})
            d = {s: v for s, v in differences(a, b).items() if s != 29}
        else:
            rows = ref.rows(with_extra_subject(a), {s: {f"p{i}": v for i, v in enumerate(x)} for s, x in b.items()})
            d = differences(a, b)
        c = paired(rows, ref.engine(), "A", "B", "y", estimand=weighting)
        check_reported(ck, c, "outside", spread, True, d)
        ck.eq("ci, zero_width", (c["ci"], c["zero_width"]), (None, False))
        ck.eq("the reason is eligibility", [r["code"] for r in c["tested"]["reasons"]],
              ["execution_missingness" if why == "lost_world" else "population_mismatch"])
        c = paired(rows, ref.engine(), "A", "B", "y", estimand=weighting, exploratory_intervals=True)
        ck.eq("asked for, there is still no interval: what is missing forbids every interval",
              (c["ci"], c["zero_width"], c.get("exploratory")), (None, False, None))
        ck.done(15)


# ---------------------------------------------------------------- a binary outcome known to be inadequate

@pytest.mark.parametrize("exploratory", [False, True], ids=["plain", "exploratory"])
@pytest.mark.parametrize("weighting", W)
def test_a_known_inadequate_binary_comparison_never_has_a_reported_width(weighting, exploratory):
    """30 seeds of unequal size, a binary outcome: tested and found inadequate under both weightings. The estimate
    only - no interval even when exploratory intervals are asked for. Every resample is equal (the bootstrap's own
    flag stays); nothing is said about coinciding bounds."""
    a, b = binary(30, size=lambda s: 4 if s % 2 else 8)
    ck = Checks(f"inadequate binary {weighting} {'exploratory' if exploratory else 'plain'}")
    c = paired(ref.rows(a, b), ref.engine("flag"), "A", "B", "y", estimand=weighting,
                     exploratory_intervals=exploratory)
    check_reported(ck, c, "inadequate", "zero", True, differences(a, b))
    ck.eq("ci, zero_width, exploratory", (c["ci"], c["zero_width"], c.get("exploratory")), (None, False, None))
    ck.eq("degenerate", c["degenerate"], True)
    ck.eq("the interval that was computed and is not shown", c["interval_computed"], [0.25, 0.25])
    ck.done(15)


def test_a_binary_comparison_within_the_tested_conditions_keeps_its_zero_width():
    a, b = binary(100)
    ck = Checks("binary within")
    c = paired(ref.rows(a, b), ref.engine("flag"), "A", "B", "y")
    check_reported(ck, c, "within", "zero", True, differences(a, b))
    ck.eq("ci, zero_width, degenerate", (c["ci"], c["zero_width"], c["degenerate"]), ([0.25, 0.25], True, True))
    ck.done(13)


# ---------------------------------------------------------------- ordinary intervals and saved results

def test_an_ordinary_interval_is_untouched():
    """A control, true before and after: a reported interval with two different ends."""
    a = {s: [1.0 + 0.1 * (s % 5)] * 4 for s in range(30)}
    b = {s: [1.0] * 4 for s in range(30)}
    for w in W:
        ck = Checks(f"ordinary {w}")
        c = paired(ref.rows(a, b), ref.engine(), "A", "B", "y", estimand=w, exploratory_intervals=True)
        ck.eq("zero_width, degenerate", (c["zero_width"], c["degenerate"]), (False, False))
        ck.true("two different ends", c["ci"][0] < c["ci"][1], c["ci"])
        line, _ = rendered(c)
        ck.eq("nothing about coinciding", [x for x in COINCIDE if x in line], [])
        ck.done(3)


def test_a_saved_result_keeps_what_it_recorded():
    """A control, true before and after: rendering never recomputes a saved flag. A result saved by an earlier
    release (no spread fields) with zero_width true and no reported interval is shown as that release showed it;
    a result saved with the spread fields is shown by its own fields."""
    a, b = one_step_at_2_24()
    ck = Checks("saved")
    new = paired(ref.rows(a, b), ref.engine(), "A", "B", "y", estimand="seed_weighted")
    old = copy.deepcopy(new)
    for k in ("between_seed_spread", "spread_basis", "spread_reason", "interval_reason"):
        old.pop(k, None)
    old.update(ci=None, zero_width=True, degenerate=False)
    line, cell = rendered(old)
    ck.eq("an earlier result: the earlier note", line.count(stats.ZERO_WIDTH_NOTE), 1)
    ck.eq("an earlier result: the earlier cell", cell, "- (estimate only)")
    ck.eq("the figure agrees", [t for _, t in plots.notes(old) if "coincide" in t], [stats.ZERO_WIDTH_NOTE])
    old.update(degenerate=True)
    line, _ = rendered(old)
    ck.eq("an earlier degenerate result: the earlier note", line.count(stats.DEGENERATE_NOTE), 1)
    ck.done(4)
