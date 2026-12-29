"""The default validation benchmark keeps what each repetition actually produced.

`validation._one` and `run_setting` (the default `python -m planspiel.validation`, not `--ademp`): the interval's
own flags - a constant distribution apart from coincident ends -, an unavailable interval or estimate with its
reason, every repetition counted, conditional and unconditional rates with their denominators, and no overall
verdict for a setting that is incomplete. Plus additive reason counts in 2A and 2D. The separate method summary
of `--ademp`, its decisions and every eligibility rule are not touched; a control asserts that.

All inputs are fixed and injected in the test process; the eight built-in settings are run on a small fixed
control. Nothing here is a benchmark result.
"""
import hashlib
import inspect
import json
import math
import random
import runpy
import sys

import numpy as np
import pytest

import spread_reference as ref
from planspiel import stats, validation
from spread_reference import Checks, attempt

W = ref.WEIGHTINGS
REPLICATE = "bootstrap replicate unavailable"
SUM_BEYOND = "an intermediate sum exceeds binary64"
NEXT = math.nextafter(1.0, 2.0)
NEAR_ONE = [(1.0, 1), (1.0, 1), (1.0, 1), (NEXT, 1)]                 # three totals 1 and the next float above
CONSTANT = [(1.0, 1)] * 4
OVERFLOW = [(1e308, 1), (-1e308, 1)] + [(0.0, 1)] * 38              # forty unit clusters
ZEROS = [(0.0, 1)] * 40
POINT_FAILS = [(0.0, 1), (0.0, 1), (1e308, 1), (1e308, 1), (-1e308, 1)]
ADVERSE = ("UNDERCOVERS", "NOT DETECTED")
REAL = stats.percentile_interval
ONE_SURVIVOR = "one available estimate among several repetitions"


def independent(clusters, weighting, seed, reps):
    d = np.array([x for x, _ in clusters], dtype=np.float64)
    n = np.array([x for _, x in clusters], dtype=np.float64)
    idx = np.random.Generator(np.random.PCG64(seed)).integers(0, len(clusters), (reps, len(clusters)))
    with np.errstate(all="ignore"):
        if weighting == "patient_weighted":
            return np.array([d[row].sum() / n[row].sum() for row in idx])
        return np.array([(d[row] / n[row]).sum() / len(row) for row in idx])


def inject(monkeypatch, name, sequence, weighting="patient_weighted", truth=0.0, negative=False):
    """A setting whose repetitions are the given cluster lists, in order - fixed data, no generator."""
    it = iter(sequence)
    monkeypatch.setitem(validation.SETTINGS, name, (lambda rng: (list(next(it)), truth), weighting, None, None, negative))


def one(monkeypatch, clusters, weighting, rep=0, alpha=0.05, boot=2000, truth=0.0):
    inject(monkeypatch, "fixed", [clusters], weighting, truth)
    return attempt(lambda: validation._one(("fixed", rep, alpha, boot)))


def run(monkeypatch, sequence, weighting="patient_weighted", truth=0.0, negative=False, boot=2000):
    inject(monkeypatch, "fixed", sequence, weighting, truth, negative)
    return attempt(lambda: validation.run_setting("fixed", len(sequence), 0.05, boot, 1))


# ---------------------------------------------------------------- one repetition

@pytest.mark.parametrize("weighting", W)
def test_a_repetition_keeps_the_intervals_own_flags(weighting, monkeypatch):
    """Four unit clusters, three totals 1 and one the next float above 1, 2,000 resamples, seed 0, 95 %. The
    index matrix gives 1,957 replicates equal to 1 and 43 at the next float: both ends are 1 and the
    distribution is not constant. Four totals of 1 are the truly constant control."""
    ck = Checks(f"flags {weighting}")
    dist = independent(NEAR_ONE, weighting, 0, 2000)
    ck.eq("the independent index matrix: 1,957 at 1 and 43 at the next float",
          (int((dist == 1.0).sum()), int((dist == NEXT).sum())), (1957, 43))
    r, escaped = one(monkeypatch, NEAR_ONE, weighting)
    r = r or {}
    ck.eq("both ends 1: zero width, not a constant distribution",
          (escaped, r.get("ci"), r.get("zero_width"), r.get("degenerate")), (None, [1.0, 1.0], True, False))
    r, escaped = one(monkeypatch, CONSTANT, weighting)
    r = r or {}
    ck.eq("the constant control: zero width and a constant distribution",
          (escaped, r.get("ci"), r.get("zero_width"), r.get("degenerate")), (None, [1.0, 1.0], True, True))
    ck.done(3)


@pytest.mark.parametrize("weighting", W)
def test_a_repetition_keeps_an_unavailable_interval_and_an_unavailable_estimate_apart(weighting, monkeypatch):
    """The forty-cluster overflow: the estimate is 0 and the interval is unavailable with the count and the
    reason; no width and no degeneracy are assigned to missing bounds. A single contributing seed: an
    estimate, no interval, the reason of too few seeds. Five clusters whose point sum overflows while two
    resamples do not: no estimate with its reason, and the interval stays."""
    ck = Checks(f"apart {weighting}")
    dist = independent(OVERFLOW, weighting, 0, 2000)
    failed = int((~np.isfinite(dist)).sum())
    ck.eq("counted from the index matrix: 699 of 2,000 replicates are not finite", failed, 699)
    r, escaped = one(monkeypatch, OVERFLOW, weighting)
    r = r or {}
    ck.eq("overflow: the estimate stays, no interval, the reason and the count",
          (escaped, r.get("est"), r.get("est_reason"), r.get("ci", 0), r.get("ci_reason"), r.get("bootstrap")),
          (None, 0.0, None, None, REPLICATE, {"requested": 2000, "failed": failed}))
    ck.eq("overflow: no width and no degeneracy for missing bounds", (r.get("zero_width"), r.get("degenerate")), (False, False))
    r, escaped = one(monkeypatch, [(1.0, 3)], weighting)
    r = r or {}
    ck.eq("a single seed: an estimate, no interval, too few seeds",
          (escaped, r.get("est"), r.get("ci", 0), r.get("ci_reason"), r.get("zero_width"), r.get("degenerate")),
          (None, 1 / 3 if weighting == "patient_weighted" else 1 / 3, None, ref.FEW, False, False))
    want = stats.percentile_interval(POINT_FAILS, weighting, 0.05, 2, 0)
    r, escaped = one(monkeypatch, POINT_FAILS, weighting, boot=2)
    r = r or {}
    ck.eq("the point sum fails: no estimate, its reason", (escaped, r.get("est", 0), r.get("est_reason")), (None, None, SUM_BEYOND))
    ck.eq("and the interval of the two resamples stays", (r.get("ci"), r.get("ci_reason")), (want.interval, None))
    ck.true("which is [-1.9e307, 1.9e307]", r.get("ci") is not None and all(
        abs(x - y) <= 1e-9 * 1.9e307 for x, y in zip(r["ci"], (-1.9e307, 1.9e307))), r.get("ci"))
    ck.eq("strict JSON", attempt(lambda: json.dumps(r, allow_nan=False))[1], None)
    ck.done(8)


def test_the_rare_event_setting_at_a_narrow_and_at_the_default_level():
    """The packaged rare_events setting, repetition 0, 2,000 resamples. At alpha 0.95 - a deliberately narrow
    central 5 % - both ends are -1/60 while the distribution has 13 distinct values: zero width, not constant.
    At the default level the interval has a width."""
    ck = Checks("rare events")
    gen, estimand, _, _, _ = validation.SETTINGS["rare_events"]
    clusters, _ = gen(random.Random("rare_events|data|0"))
    dist = independent(clusters, estimand, 0, 2000)
    ck.eq("the independent distribution has 13 distinct values", len(set(dist.tolist())), 13)
    narrow, escaped = attempt(lambda: validation._one(("rare_events", 0, 0.95, 2000)))
    narrow = narrow or {}
    ck.true("alpha 0.95: both ends -1/60", escaped is None and narrow.get("ci") is not None
            and all(abs(x + 1 / 60) < 1e-12 for x in narrow["ci"]), escaped or narrow.get("ci"))
    ck.eq("alpha 0.95: zero width, not constant", (narrow.get("zero_width"), narrow.get("degenerate")), (True, False))
    usual, escaped = attempt(lambda: validation._one(("rare_events", 0, 0.05, 2000)))
    usual = usual or {}
    ck.true("alpha 0.05: a width", escaped is None and usual.get("ci") is not None and usual["ci"][0] < usual["ci"][1],
            escaped or usual.get("ci"))
    ck.eq("alpha 0.05: neither flag", (usual.get("zero_width"), usual.get("degenerate")), (False, False))
    ck.done(5)


# ---------------------------------------------------------------- one setting

def test_every_repetition_is_counted_and_an_incomplete_setting_has_no_verdict(monkeypatch):
    """A valid all-zero repetition beside the overflow: among the one available interval coverage is 1; over
    both repetitions it is 0.5. The failed interval is in neither numerator. The setting is incomplete: no
    overall verdict, with the counts and the reason. The same holds for a single contributing seed."""
    ck = Checks("some invalid")
    r, escaped = run(monkeypatch, [ZEROS, OVERFLOW])
    ck.eq("no error escapes", escaped, None)
    r = r or {}
    ck.eq("repetitions, estimates, intervals, failures by reason",
          (r.get("reps"), r.get("estimates"), r.get("intervals"), r.get("interval_failures"), r.get("failure_reasons")),
          (2, 2, 1, 1, {REPLICATE: 1}))
    ck.eq("coverage among available intervals, and over all repetitions", (r.get("coverage"), r.get("coverage_unconditional")),
          (1.0, 0.5))
    ck.eq("null exclusion among available intervals, and over all repetitions",
          (r.get("excludes_zero"), r.get("excludes_zero_unconditional")), (0.0, 0.0))
    ck.eq("the mean width is of the available interval", r.get("mean_width"), 0.0)
    ck.eq("constant distributions over all repetitions; zero width among reported intervals",
          (r.get("degenerate"), r.get("zero_width")), (0.5, 1.0))
    ck.eq("incomplete: no overall verdict", (r.get("complete"), r.get("verdict", 0)), (False, None))
    why = r.get("verdict_reason") or ""
    ck.true("the reason names the setting incomplete, the count and the cause",
            "incomplete" in why and "1 of 2" in why and REPLICATE in why, why)
    ck.true("each denominator is stated", all(k in (r.get("denominators") or {}) for k in (
        "coverage", "coverage_unconditional", "excludes_zero", "excludes_zero_unconditional", "mean_width", "degenerate",
        "zero_width")), r.get("denominators"))
    ck.eq("the estimates stay: mean and bias", (r.get("mean_estimate"), r.get("bias")), (0.0, 0.0))
    ck.eq("strict JSON, no raw array", attempt(lambda: json.dumps(r, allow_nan=False))[1], None)
    r, escaped = run(monkeypatch, [ZEROS, [(1.0, 3)]])
    r = r or {}
    ck.eq("a single contributing seed: counted with its reason, no verdict",
          (escaped, r.get("intervals"), r.get("failure_reasons"), r.get("complete"), r.get("verdict", 0)),
          (None, 1, {ref.FEW: 1}, False, None))
    ck.done(12)


def test_no_interval_at_all_gives_null_rates_and_no_division(monkeypatch):
    """Two overflow repetitions: nothing among available intervals can be computed - null with a reason; the
    unconditional coverage is 0; no numerical verdict; nothing that is not finite is saved."""
    ck = Checks("none valid")
    r, escaped = run(monkeypatch, [OVERFLOW, OVERFLOW])
    ck.eq("no error escapes (before: a division by zero)", escaped, None)
    r = r or {}
    ck.eq("counts", (r.get("reps"), r.get("intervals"), r.get("interval_failures"), r.get("failure_reasons")),
          (2, 0, 2, {REPLICATE: 2}))
    ck.eq("conditional quantities are null", (r.get("coverage", 0), r.get("coverage_mcse", 0), r.get("mean_width", 0),
                                              r.get("excludes_zero", 0), r.get("zero_width", 0), r.get("tolerance", 0)),
          (None,) * 6)
    reasons = r.get("summary_reasons") or {}
    ck.true("each with a reason", all(reasons.get(k) for k in ("coverage", "coverage_mcse", "mean_width", "excludes_zero",
                                                               "zero_width", "tolerance")), reasons)
    ck.eq("unconditional coverage and exclusion are 0; no constant distribution",
          (r.get("coverage_unconditional"), r.get("excludes_zero_unconditional"), r.get("degenerate")), (0.0, 0.0, 0.0))
    ck.eq("no verdict", (r.get("complete"), r.get("verdict", 0)), (False, None))
    ck.eq("strict JSON", attempt(lambda: json.dumps(r, allow_nan=False))[1], None)
    ck.done(7)


def test_an_unavailable_estimate_is_handled_apart_from_the_interval(monkeypatch):
    """One repetition whose point sum overflows while its interval is available, beside an ordinary one: both
    intervals are counted, one estimate is missing with its reason, the mean and bias come from the available
    estimate, and the setting is incomplete."""
    ck = Checks("estimate only")
    r, escaped = run(monkeypatch, [POINT_FAILS, ZEROS], boot=2)       # the control is defined at seed 0: repetition 0
    ck.eq("no error escapes", escaped, None)
    r = r or {}
    ck.eq("intervals: both; estimates: one, the other with its reason",
          (r.get("intervals"), r.get("interval_failures"), r.get("estimates"), r.get("estimate_failures"),
           r.get("estimate_failure_reasons")), (2, 0, 1, 1, {SUM_BEYOND: 1}))
    # corrected (two report details): this test expected an SD of 0.0 here, by the single-observation convention.
    # That convention is for a complete one-repetition control; one surviving estimate of two requested has no
    # spread to report - the SD is unavailable with its reason, the mean and the bias stay
    ck.eq("mean and bias from the available estimate; no SD from one survivor of two",
          (r.get("mean_estimate"), r.get("bias"), r.get("empirical_sd", 0), (r.get("summary_reasons") or {}).get("empirical_sd")),
          (0.0, 0.0, None, ONE_SURVIVOR))
    ck.eq("coverage over both intervals", (r.get("coverage"), r.get("coverage_unconditional")), (1.0, 1.0))
    ck.true("incomplete, no verdict, the reason names the estimate",
            r.get("complete") is False and r.get("verdict", 0) is None and "estimate" in (r.get("verdict_reason") or ""),
            r.get("verdict_reason"))
    none, escaped = run(monkeypatch, [POINT_FAILS], boot=2)
    none = none or {}
    ck.eq("no estimate at all: mean, bias and SD are null with a reason, the interval stays",
          (escaped, none.get("mean_estimate", 0), none.get("bias", 0), none.get("empirical_sd", 0), none.get("intervals"),
           sorted(k for k in ("mean_estimate", "bias", "empirical_sd") if (none.get("summary_reasons") or {}).get(k))),
          (None, None, None, None, 1, ["bias", "empirical_sd", "mean_estimate"]))
    ck.eq("strict JSON", attempt(lambda: json.dumps([r, none], allow_nan=False))[1], None)
    ck.done(7)


@pytest.mark.parametrize("negative", [False, True], ids=["positive_control", "negative_control"])
def test_complete_settings_keep_their_verdicts_and_incomplete_ones_claim_nothing(negative, monkeypatch):
    """Both polarities. With every repetition complete the verdict is the earlier one: ok / UNDERCOVERS, or
    detected / NOT DETECTED for a negative control. With an interval missing there is none - a missing
    interval is neither undercoverage nor a detected negative control."""
    ck = Checks(f"polarity {negative}")
    covers, _ = run(monkeypatch, [ZEROS, ZEROS], truth=0.0, negative=negative)
    misses, _ = run(monkeypatch, [ZEROS, ZEROS], truth=5.0, negative=negative)
    ck.eq("complete and covering", ((covers or {}).get("complete"), (covers or {}).get("verdict")),
          (True, "NOT DETECTED" if negative else "ok"))
    ck.eq("complete and not covering", ((misses or {}).get("complete"), (misses or {}).get("verdict")),
          (True, "detected" if negative else "UNDERCOVERS"))
    for label, truth in (("covering", 0.0), ("not covering", 5.0)):
        r, escaped = run(monkeypatch, [ZEROS, OVERFLOW], truth=truth, negative=negative)
        r = r or {}
        ck.eq(f"incomplete, {label}: no verdict of either kind", (escaped, r.get("complete"), r.get("verdict", 0)),
              (None, False, None))
    ck.done(4)


def old_summary(part, reps, alpha, negative):
    """The figures of a default summary by the earlier formulas, restated here from the repetitions."""
    truth = part[0]["truth"]
    ests = [r["est"] for r in part]
    mean = sum(ests) / reps
    sd = (sum((e - mean) ** 2 for e in ests) / (reps - 1)) ** 0.5 if reps > 1 else 0.0
    cis = [r["ci"] for r in part if r["ci"]]
    cover = sum(1 for lo, hi in cis if lo <= truth <= hi) / len(cis)
    nominal = 1 - alpha
    tolerance = 3 * math.sqrt(nominal * alpha / len(cis)) + validation.SMALL_SAMPLE
    covers = cover >= nominal - tolerance
    return {"truth": truth, "mean_estimate": mean, "bias": mean - truth, "empirical_sd": sd,
            "mean_width": sum(hi - lo for lo, hi in cis) / len(cis), "coverage": cover,
            "coverage_mcse": math.sqrt(cover * (1 - cover) / len(cis)), "nominal": nominal, "tolerance": tolerance,
            "excludes_zero": sum(1 for lo, hi in cis if lo > 0 or hi < 0) / len(cis),
            "equal_ends": sum(1 for lo, hi in cis if lo == hi) / len(cis),
            "verdict": ("detected" if not covers else "NOT DETECTED") if negative else ("ok" if covers else "UNDERCOVERS")}


def test_the_eight_built_in_settings_keep_their_figures_and_verdicts():
    """A small fixed control at the ordinary level (six repetitions, 200 resamples): every figure an earlier
    summary had is the same, the verdict included; the earlier `degenerate` (equal ends) equals the new
    zero-width rate; no repetition fails; and a constant distribution is never more frequent than equal ends."""
    ck = Checks("built-ins")
    for name in validation.SETTINGS:
        part = [validation._one((name, rep, 0.05, 200)) for rep in range(6)]
        want = old_summary(part, 6, 0.05, validation.SETTINGS[name][4])
        r = validation.run_setting(name, 6, 0.05, 200, 1)
        ck.eq(f"{name}: the earlier figures and the verdict", {k: r.get(k) for k in want if k != "equal_ends"},
              {k: v for k, v in want.items() if k != "equal_ends"})
        ck.eq(f"{name}: complete, no failure of an interval or an estimate",
              (r.get("complete"), r.get("interval_failures"), r.get("estimate_failures"), r.get("intervals")), (True, 0, 0, 6))
        ck.eq(f"{name}: the earlier equal-ends rate is the new zero-width rate", r.get("zero_width"), want["equal_ends"])
        ck.true(f"{name}: constant distributions are not more frequent than equal ends",
                r.get("degenerate") is not None and r["degenerate"] <= want["equal_ends"], r.get("degenerate"))
        ck.eq(f"{name}: unconditional equals conditional when nothing is missing",
              (r.get("coverage_unconditional"), r.get("excludes_zero_unconditional")), (want["coverage"], want["excludes_zero"]))
    ck.done(5 * len(validation.SETTINGS))


# ---------------------------------------------------------------- the report, new and earlier summaries

OLD_ROW = {"setting": "rare_events", "negative_control": False, "reps": 5000, "bootstrap": 2000, "alpha": 0.05,
           "estimand": "patient_weighted", "truth": -0.01, "mean_estimate": -0.0101, "bias": -0.0001,
           "empirical_sd": 0.0101, "mean_width": 0.0385, "coverage": 0.9432, "coverage_mcse": 0.0033, "nominal": 0.95,
           "tolerance": 0.0292, "excludes_zero": 0.32, "degenerate": 0.046, "verdict": "ok", "runtime_s": 12.3}


@pytest.mark.parametrize("educational", [False, True], ids=["ordinary", "educational"])
def test_the_report_shows_new_and_earlier_summaries_for_what_they_are(educational, monkeypatch):
    """Both forms of the default report, on static rows: a complete new row, an incomplete one, one without
    any interval, and a row saved before this step. Missing quantities are shown as unavailable, never as a
    number or as the text 'None' or 'nan'; an incomplete setting is named with its counts and reasons; an
    earlier row keeps its fields and is labelled: its `degenerate` meant coincident ends."""
    ck = Checks(f"report {educational}")
    complete, _ = run(monkeypatch, [ZEROS, ZEROS])
    some, _ = run(monkeypatch, [ZEROS, OVERFLOW])
    none, _ = run(monkeypatch, [OVERFLOW, OVERFLOW])
    old = dict(OLD_ROW)
    rows = [dict(complete or {}, setting="complete"), dict(some or {}, setting="some missing"),
            dict(none or {}, setting="none available"), old]
    text, escaped = attempt(lambda: validation.report(rows, educational=educational))
    ck.eq("no error escapes", escaped, None)
    text = text or ""
    table = [line for line in text.splitlines() if line.startswith("| ")]
    ck.eq("one row per setting under the header", len(table), 1 + len(rows))
    ck.true("nothing is printed as None, nan or inf", not any(w in text for w in ("None", "nan", "inf ")), text[:400])
    line = next((l for l in table if l.startswith("| some missing")), "")
    ck.true("the incomplete row: no verdict, 1 of 2 intervals", "incomplete" in line and "1/2" in line and "| ok |" not in line, line)
    line = next((l for l in table if l.startswith("| none available")), "")
    ck.true("the row without intervals: 0 of 2, unavailable figures", "incomplete" in line and "0/2" in line, line)
    ck.true("the counts and reasons of the incomplete settings are stated", REPLICATE in text and "1 of 2" in text
            and "2 of 2" in text, text[-900:])
    ck.true("the denominators are stated", "among available intervals" in text and "over all repetitions" in text)
    line = next((l for l in table if l.startswith("| rare_events")), "")
    ck.true("the earlier row keeps its figures", "0.046" in line and "| ok |" in line and "0.9432" in line, line)
    ck.true("and is labelled: its degenerate meant coincident ends",
            "coincident ends" in text and "earlier" in text.lower(), text[-900:])
    ck.eq("the earlier row is not rewritten", old, OLD_ROW)
    ck.eq("the rows are strict JSON", attempt(lambda: json.dumps(rows, allow_nan=False))[1], None)
    ck.done(11)


# ---------------------------------------------------------------- the default command line

def command(monkeypatch, capsys, tmp_path, argv, broken=()):
    """`python -m planspiel.validation` as it runs, in this process: the module is executed as __main__. With
    `broken`, the interval of those repetitions of the named setting is made unavailable - a constructed
    failure, entered at the statistics function the benchmark calls."""
    real = REAL                                    # the function itself, not an earlier stand-in of this helper

    def percentile_interval(clusters, estimand="patient_weighted", alpha=0.05, reps=stats.BOOTSTRAP, seed=0, batch=500,
                            reuse=None):
        r = real(clusters, estimand, alpha, reps, seed, batch, reuse)
        if seed in broken:
            fields = {k: getattr(r, k) for k in r.__slots__}
            return stats.PercentileResult(**{**fields, "interval": None, "linear_endpoints": None, "distribution_sorted": None,
                                             "degenerate": False, "zero_width": False, "failed": 3, "reason": REPLICATE})
        return r
    monkeypatch.setattr(stats, "percentile_interval", percentile_interval)
    out = tmp_path / "out.json"
    monkeypatch.setattr(sys, "argv", ["planspiel.validation", "--workers", "1", "--json", str(out), *argv])
    code = None
    try:
        runpy.run_module("planspiel.validation", run_name="__main__")
    except SystemExit as e:
        code = e.code
    printed = capsys.readouterr().out
    saved = json.loads(out.read_text()) if out.exists() else None
    return code, printed, saved


def test_the_default_command_exits_nonzero_for_an_incomplete_setting(monkeypatch, capsys, tmp_path):
    """The actual default path. Complete settings keep the established statuses: 0, and 1 for an adverse
    verdict. A setting with a missing interval is reported, its reasons are written to the requested file, and
    the exit status is not zero - also when another setting has an adverse verdict. No new flag."""
    ck = Checks("command")
    base = ["--setting", "reference_effect", "--reps", "4", "--bootstrap", "200"]
    code, printed, saved = command(monkeypatch, capsys, tmp_path, base)
    row = ((saved or {}).get("results") or [{}])[0]
    ck.eq("complete and ok: exit 0, the verdict saved", (code, row.get("verdict"), row.get("complete")), (0, "ok", True))
    code, printed, saved = command(monkeypatch, capsys, tmp_path, base, broken=(1,))
    row = ((saved or {}).get("results") or [{}])[0]
    ck.eq("one interval missing: exit 1", code, 1)
    ck.eq("the file has the counts and the reason, and no verdict",
          (row.get("intervals"), row.get("failure_reasons"), row.get("verdict", 0), row.get("complete")),
          (3, {REPLICATE: 1}, None, False))
    ck.true("the printed report names the setting incomplete with the reason",
            "incomplete" in printed and "reference_effect" in printed and REPLICATE in printed, printed[-600:])
    code, printed, saved = command(monkeypatch, capsys, tmp_path, base, broken=(0, 1, 2, 3))
    row = ((saved or {}).get("results") or [{}])[0]
    ck.eq("no interval at all: exit 1, written, no verdict", (code, row.get("intervals"), row.get("verdict", 0)), (1, 0, None))
    two = ["--setting", "reference_effect", "--setting", "wrong_weighting", "--reps", "6", "--bootstrap", "200"]
    code, printed, saved = command(monkeypatch, capsys, tmp_path, two)
    verdicts = [r.get("verdict") for r in (saved or {}).get("results") or []]
    ck.eq("an adverse verdict on complete results: exit 1 as before", (code, any(v in ADVERSE for v in verdicts)), (1, True))
    code, printed, saved = command(monkeypatch, capsys, tmp_path, two, broken=(1,))
    rows = (saved or {}).get("results") or []
    ck.eq("incomplete settings beside each other: exit 1, both written without a verdict",
          (code, [r.get("verdict", 0) for r in rows], [r.get("complete") for r in rows]), (1, [None, None], [False, False]))
    ck.eq("what is written is strict JSON", attempt(lambda: json.dumps(saved, allow_nan=False))[1], None)
    ck.true("no new flag", "--incomplete" not in inspect.getsource(validation) and "--strict" not in inspect.getsource(validation))
    ck.done(9)


# ---------------------------------------------------------------- 2A and 2D: reasons, additively

def a_case(seeds):
    """Ten worlds of three subjects; `seeds` of them complete, the rest lost under the reference."""
    data = [[(1.0, float((s + i) % 2), float((s + 2 * i) % 2)) for i in range(3)] for s in range(10)]
    mask = {"lost": [(s >= seeds, False) for s in range(10)], "missing": [[(False, False)] * 3 for _ in range(10)]}
    return data, mask


def test_2a_keeps_why_an_interval_is_missing(monkeypatch):
    """Three repetitions with ten, one and no complete seeds: one interval, one estimate without an interval
    (too few seeds) and one unavailable estimate. The row keeps its earlier figures and adds the number of
    intervals and the reasons; the cases that share a coverage flag are told apart."""
    ck = Checks("2A")
    reps = [validation.a_analyse(*a_case(k), 0.05, 200, i) for i, k in enumerate((10, 1, 0))]
    e = "patient_weighted"
    ck.eq("the repetitions: interval, estimate only, nothing",
          [(r[e]["est"] is not None, r[e]["ci"] is not None, r[e].get("ci_reason")) for r in reps],
          [(True, True, None), (True, False, ref.FEW), (False, False, "no complete estimate")])
    it = iter(reps)
    monkeypatch.setattr(validation, "_a_one", lambda args: next(it))
    name = "A-strong-null-S30-none"
    res, escaped = attempt(lambda: validation.run_ademp2a(reps=3, bootstrap=200, only=[name], phase="test"))
    ck.eq("no error escapes", escaped, None)
    row = next((r for r in (res or {}).get("rows") or [] if r["estimand"] == e), {})
    ck.eq("added: intervals and reasons", (row.get("intervals"), row.get("interval_failure_reasons")),
          (1, {ref.FEW: 1, "no complete estimate": 1}))
    truth = validation.A_TRUTH[("strong", "null")][e]
    lo, hi = reps[0][e]["ci"]
    ck.eq("kept: no_estimate, coverage and its unconditional form, exclusion",
          (row.get("no_estimate"), row.get("coverage"), row.get("coverage_unconditional"), row.get("excludes_zero")),
          (1, float(lo <= truth <= hi), (lo <= truth <= hi) / 3, (lo > 0 or hi < 0) / 3))
    ck.eq("strict JSON", attempt(lambda: json.dumps(res, allow_nan=False))[1], None)
    ck.done(5)


def d_case(third):
    """Forty worlds, one row each: contrast 0 overflows in resampling, contrast 1 is valid, contrast 2 has the
    given number of contributing seeds."""
    worlds = []
    for s in range(40):
        first = 1e308 if s == 0 else -1e308 if s == 1 else 0.0
        worlds.append([[first, float(s % 3) - 1.0, 1.0 if s < third else None]])
    return worlds


@pytest.mark.parametrize("third,why", [(1, ref.FEW), (0, "no data")], ids=["one_seed", "no_data"])
def test_2d_keeps_the_reason_of_each_failed_contrast(third, why, monkeypatch):
    """One contrast with an invalid distribution, one valid, one with too few seeds or no data. The failure
    flags are as before - true, false, true under both levels - and the valid contrast is kept; the reason of
    each failed contrast is kept per level, and the saved row counts them by reason."""
    ck = Checks(f"2D {why}")
    monkeypatch.setattr(validation, "d_data", lambda rng, spec: d_case(third))
    name = "D-global-r0.5-equal-S30"
    spec = validation.d_settings()[name]
    out, escaped = attempt(lambda: validation._d_one((name, spec, 0, 0.05, 300, "test")))
    ck.eq("no error escapes", escaped, None)
    out = out or {m: {} for m in validation.D_METHODS}
    for m in validation.D_METHODS:
        ck.eq(f"{m}: the failure flags are as before", out[m].get("fail"), [True, False, True])
        ck.eq(f"{m}: the reasons, per contrast", out[m].get("reason"), [REPLICATE, None, why])
        ck.true(f"{m}: the valid contrast is kept", isinstance(out[m].get("cover", [None, None])[1], bool)
                and out[m]["reject"][0] is False and out[m]["reject"][2] is False)
    res, escaped = attempt(lambda: validation.run_ademp2d(reps=2, bootstrap=300, only=[name], phase="test"))
    rows = {r["method"]: r for r in (res or {}).get("rows") or []}
    for m in validation.D_METHODS:
        ck.eq(f"{m}: the saved row keeps its failure count and adds the reasons",
              (escaped, rows.get(m, {}).get("failures"), rows.get(m, {}).get("failure_reasons")),
              (None, 4, {REPLICATE: 2, why: 2}))
    ck.eq("strict JSON", attempt(lambda: json.dumps(res, allow_nan=False))[1], None)
    ck.done(1 + 3 * 2 + 2 + 1)


# ---------------------------------------------------------------- the separate method route is not touched

ADEMP_SOURCE = {"_method_rows": "8ae59aeac0a5de8727dbd4f9d949d1383347f8f238d9b83b066eba04fbc6956a", "decide": "0568324beff2996cbb8fe71c89aa4945ed9f3e48d1604cc2ea71bee5ec2bfc5f", "_threshold": "a299b5334271709ec12b7ecb0b815dc63d56ccc30bffb5d7ce30da198f6c75b3",
                "run_ademp": "e53745cd0b407ca4c532ced7c0a6a98fb56d4b1122517ef932fb5c51a4e50e6f", "_ademp_one": "fa99a11720de298e9cc33de1053be5950a51e4fa418ae4cb02f9edf1d7a627f6", "_intervals": "a83bcd92e0eea010d6d1df45ef5cb6cb8aec4b5936b0172e259c64070674070c",
                "ademp_report": "c0d1cdcbd52aee428733ece8ed7e9c0fa40918f399a75311cd28cfc4009d6894", "decide_2a": "e731f108a5c5f29b53e11bc735e4512d61923602ad5d38b15b2bc1f58c7003b2", "_c_one": "5cc45be18742cc56f12c4b85a5f51c3215dc0c72a5dd4684e1c9c92d829407f9",
                "_b_one": "b58e1745b55ab00e4f3b9051af33de805bc2ac195a420f9bbce1e609ed912323"}


def test_the_separate_method_summary_and_its_decisions_are_as_they_were():
    """A control, true before and after: the functions of the `--ademp` route and the decision rules have the
    source they had at f94057a, and the method summary of two fixed records - one with a failed percentile
    interval - gives the figures it gave."""
    ck = Checks("--ademp route")
    for name, digest in ADEMP_SOURCE.items():
        ck.eq(f"{name}: the source of f94057a", hashlib.sha256(inspect.getsource(getattr(validation, name)).encode()).hexdigest(),
              digest)
    part = [{"est": 0.1, "ci": {"percentile": [0.0, 0.2], "t": [-0.1, 0.3]}, "se": {"t": 0.1},
             "degenerate": {"percentile": False, "t": False}, "reason": {}},
            {"est": 0.3, "ci": {"percentile": None, "t": [0.1, 0.5]}, "se": {"t": 0.1},
             "degenerate": {"percentile": False, "t": False}, "reason": {"percentile": REPLICATE}}]
    spec = {"truth": 0.15, "methods": ("percentile", "t"), "negative": False, "seeds": 10, "estimand": "patient_weighted"}
    rows = validation._method_rows("fixed", spec, part, 2, validation._threshold(0.05, 2))
    p = rows[0]
    ck.eq("the percentile row: coverage, unconditional coverage, failures, reasons, adequacy",
          (p["coverage"], p["coverage_unconditional"], p["failures"], p["failure_reasons"], p["adequate"], p["zero_width"],
           p["degenerate"]), (1.0, 0.5, 1, {REPLICATE: 1}, True, 0.0, 0.0))
    ck.done(len(ADEMP_SOURCE) + 1)


# ---------------------------------------------------------------- two details of the default report

def cells(text, setting):
    """The row of a setting as {heading: cell}, read against the table's own header."""
    table = [[c.strip() for c in line.strip().strip("|").split("|")] for line in text.splitlines() if line.startswith("| ")]
    header = table[0]
    row = next((r for r in table[1:] if r[0].startswith(setting)), None)
    return dict(zip(header, row)) if row and len(row) == len(header) else {}


AVAILABLE, ALL = "excl. 0, available intervals", "excl. 0, all reps"


@pytest.mark.parametrize("educational", [False, True], ids=["ordinary", "educational"])
def test_the_report_shows_exclusion_of_zero_under_both_denominators(educational, monkeypatch):
    """Three repetitions: an interval [1, 1] that excludes 0, an interval [0, 0] that does not, and one that is
    unavailable. Exclusion is 1 of 2 among available intervals and 1 of 3 over all repetitions; with the truth
    at 5 the coverage is 0 under both denominators, so 0.333 in the text can only be the exclusion. Each figure
    is read under its own heading. Without any interval the first is unavailable and the second is 0. An
    earlier row has only the first; the second is shown as unavailable, not reconstructed."""
    ck = Checks(f"exclusion {educational}")
    three, escaped = run(monkeypatch, [CONSTANT * 10, ZEROS, OVERFLOW], truth=5.0)
    ck.eq("no error escapes", escaped, None)
    three = three or {}
    ck.eq("the row: 1 of 2 and 1 of 3; coverage 0 and 0",
          (three.get("excludes_zero"), three.get("excludes_zero_unconditional"), three.get("coverage"),
           three.get("coverage_unconditional"), three.get("intervals")), (0.5, 1 / 3, 0.0, 0.0, 2))
    none, _ = run(monkeypatch, [OVERFLOW, OVERFLOW])
    rows = [dict(three, setting="one of two"), dict(none or {}, setting="none available"), dict(OLD_ROW)]
    text, escaped = attempt(lambda: validation.report(rows, educational=educational))
    text = text or ""
    got = cells(text, "one of two")
    ck.eq("both headings are in the table", (escaped, AVAILABLE in got, ALL in got), (None, True, True))
    ck.eq("one of two available, one of three repetitions - each under its heading",
          (got.get(AVAILABLE), got.get(ALL)), ("0.500", "0.333"))
    ck.eq("coverage under its headings is 0, so 0.333 is the exclusion",
          (got.get("coverage (MCSE)", "").split(" ")[0], got.get("coverage, all reps")), ("0.0000", "0.0000"))
    got = cells(text, "none available")
    ck.eq("no interval: unavailable among available intervals, 0 over all repetitions",
          (got.get(AVAILABLE), got.get(ALL)), ("-", "0.000"))
    got = cells(text, "rare_events")
    ck.eq("the earlier row: its recorded rate, and the missing field unavailable", (got.get(AVAILABLE), got.get(ALL)),
          ("0.320", "-"))
    ck.true("the denominators of both are identified",
            "excl. 0, available intervals" in text and "among available intervals" in text and "over all repetitions" in text)
    ck.true("nothing is printed as None or nan", "None" not in text and "nan" not in text)
    ck.done(9)


def test_one_surviving_estimate_among_several_repetitions_has_no_sd(monkeypatch):
    """The empirical SD needs two estimates. With two or three repetitions requested and one estimate
    available it is unavailable with a specific reason, shown as unavailable; the mean and the bias stay. A
    complete one-repetition control keeps its SD of 0; several equal estimates have a real SD of 0; two
    distinct estimates have theirs; no estimate at all is handled as before."""
    ck = Checks("one survivor")
    for label, sequence in (("two requested", [ZEROS, POINT_FAILS]), ("three requested", [ZEROS, POINT_FAILS, POINT_FAILS])):
        r, escaped = run(monkeypatch, sequence, boot=2)
        r = r or {}
        ck.eq(f"{label}: one estimate, the mean and the bias stay",
              (escaped, r.get("estimates"), r.get("estimate_failures"), r.get("mean_estimate"), r.get("bias")),
              (None, 1, len(sequence) - 1, 0.0, 0.0))
        ck.eq(f"{label}: the SD is unavailable with its reason",
              (r.get("empirical_sd", 0), (r.get("summary_reasons") or {}).get("empirical_sd")), (None, ONE_SURVIVOR))
        text = validation.report([dict(r, setting="survivor")])
        ck.eq(f"{label}: shown as unavailable, the bias as a number",
              (cells(text, "survivor").get("emp. SD"), cells(text, "survivor").get("bias")), ("-", "+0.0000"))
        ck.true(f"{label}: the reason is printed", ONE_SURVIVOR in text, text[-500:])
        ck.eq(f"{label}: strict JSON", attempt(lambda: json.dumps(r, allow_nan=False))[1], None)
    single, escaped = run(monkeypatch, [ZEROS])
    single = single or {}
    ck.eq("a complete one-repetition control: SD 0 as before, a verdict",
          (escaped, single.get("empirical_sd"), single.get("complete"), single.get("verdict"),
           "empirical_sd" in (single.get("summary_reasons") or {})), (None, 0.0, True, "ok", False))
    equal, _ = run(monkeypatch, [ZEROS, ZEROS, ZEROS])
    ck.eq("three equal estimates: a real SD of 0", ((equal or {}).get("empirical_sd"), (equal or {}).get("estimates")), (0.0, 3))
    two, _ = run(monkeypatch, [ZEROS, CONSTANT * 10], truth=0.5)
    ck.eq("two distinct estimates, 0 and 1: mean 0.5, SD from the two",
          ((two or {}).get("mean_estimate"), (two or {}).get("empirical_sd")), (0.5, (0.5 ** 2 + 0.5 ** 2) ** 0.5))
    none, _ = run(monkeypatch, [POINT_FAILS, POINT_FAILS], boot=2)
    ck.eq("no estimate at all: as before", ((none or {}).get("empirical_sd", 0), ((none or {}).get("summary_reasons") or {}).get("empirical_sd")),
          (None, validation.NO_ESTIMATE))
    ck.done(2 * 5 + 4)
