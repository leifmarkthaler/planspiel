"""An experiment's analysis names the seed of its comparisons' percentile bootstrap: `bootstrap_seed`.

A typed non-negative integer with the default 0, serialised with the analysis also when it was not written.
Leaving it out and writing 0 are the same typed analysis and the same plan; the experiment's text as given is
another matter and is not touched here. The value is validated strictly - no boolean, no decimal, no text, no
null, nothing structured, nothing negative - and may be larger than an ordinary JSON reader holds exactly. A
seed given in Python, in an experiment file or in the text Studio checks survives the typed model and is the
seed the reviewed percentile function is called with, in every comparison of the experiment; the outcome
table keeps its own seed 0.

What is not claimed: a model's or a provider's seed (they are other things and unchanged), any reading of a
large integer by JavaScript, any eligibility of a method, and nothing about a world - no world is run here.
"""
import glob
import json
import os
import sys

import pytest
import yaml
from pydantic import ValidationError

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))

import spread_reference as ref  # noqa: E402
import test_percentile_consumers as pc  # noqa: E402
import on_request
from planspiel import analysis, core, stats, verify  # noqa: E402
from planspiel import experiment as x  # noqa: E402
from planspiel.experiment import Analysis, Experiment, read_file  # noqa: E402
from spread_reference import Checks, attempt  # noqa: E402


def confirmed_paired(*args, **kw):
    """stats.paired as the prespecified primary contrast of an experiment whose checks passed - what a
    comparison within the tested conditions needs to show its interval and a direction (0.5.5) - with the
    interval that is there on request beside it (`interval_computed`, on_request)."""
    return on_request.paired(*args, **{**on_request.CONFIRMED, **kw})


def confirmed_compare(rows, engine, analysis, agents, **kw):
    return on_request.compare(rows, engine, analysis, agents, **{"checks": on_request.PASSED, **kw})


def confirmed_axis(rows, engine, analysis, **kw):
    return on_request.compare_axis(rows, engine, analysis, **{"checks": on_request.PASSED, **kw})


ROOT = os.path.join(os.path.dirname(__file__), "..")
LARGE = 2 ** 64 + 12345678901234567                 # beyond 2**53 and beyond an unsigned 64-bit word
BASE = {"name": "t", "scenario": "illness_x", "seeds": [1, 2, 3], "agents": ["scan_now", "no_scan"]}
FIXED = {"primary": "procedure_b_done", "compare": ["scan_now", "no_scan"]}
PRODUCER = ref.producer()        # the producer the constructed rows name in their records (spread_reference.recorded)


def typed(**given):
    return Analysis(primary="y", **given)


def seed_of(a):
    return getattr(a, "bootstrap_seed", "no such field")


# ---- the field ---------------------------------------------------------------------------------------------------

def test_the_default_is_zero_and_is_serialised():
    ck = Checks("default")
    a = typed()
    ck.eq("left out: 0", (seed_of(a), type(seed_of(a)) is int), (0, True))
    ck.eq("written 0: 0", seed_of(typed(bootstrap_seed=0)), 0)
    ck.eq("the default is in the dump", a.model_dump().get("bootstrap_seed", "absent"), 0)
    ck.eq("and in the JSON dump", a.model_dump(mode="json").get("bootstrap_seed", "absent"), 0)
    ck.eq("left out and written 0 are the same typed analysis", a.model_dump() == typed(bootstrap_seed=0).model_dump(),
          True)
    ck.eq("another seed is another analysis", a.model_dump() == typed(bootstrap_seed=37).model_dump(), False)
    ck.eq("no alias for the earlier result key", (seed_of(typed(rng_seed=37)), "rng_seed" in typed(rng_seed=37).model_dump()),
          (0, False))
    ck.done(7)


@pytest.mark.parametrize("value", [0, 1, 37, 2 ** 53, 2 ** 53 + 1, LARGE], ids=str)
def test_a_non_negative_integer_is_kept_exactly(value):
    a, escaped = attempt(lambda: typed(bootstrap_seed=value))
    ck = Checks(f"accepted {value}")
    ck.eq("accepted", escaped, None)
    ck.eq("kept exactly, as an int", (seed_of(a), type(seed_of(a)) is int), (value, True))
    ck.eq("through JSON text and back", json.loads(json.dumps(a.model_dump(mode="json"))).get("bootstrap_seed", "absent") if a else None,
          value)
    ck.done(3)


REFUSED = {"negative": -1, "true": True, "false": False, "a whole decimal": 1.0, "a fraction": 0.5,
           "text digits": "1", "empty text": "", "null": None, "a list": [1], "a mapping": {"seed": 1},
           "not a number": float("nan"), "infinity": float("inf"), "a large negative": -LARGE}


@pytest.mark.parametrize("name", list(REFUSED))
def test_anything_else_is_refused_and_not_coerced(name):
    value = REFUSED[name]
    ck = Checks(f"refused {name}")
    try:
        got, refusal = typed(bootstrap_seed=value), None
    except ValidationError as e:
        got, refusal = None, e
    ck.true("refused by the model", refusal is not None, seed_of(got) if got is not None else "")
    ck.true("the refusal names the field", refusal is not None and "bootstrap_seed" in str(refusal))
    whole, escaped = attempt(lambda: Experiment.model_validate({**BASE, "analysis": {**FIXED, "bootstrap_seed": value}}))
    ck.true("the experiment is refused too", whole is None and escaped is not None and "bootstrap_seed" in escaped,
            escaped)
    ck.done(3)


def test_unrelated_keys_of_the_analysis_are_read_as_before():
    """Only the new field is validated here: an unknown key is still ignored, as it was."""
    a = typed(something_else=1)
    assert "something_else" not in a.model_dump() and seed_of(a) == 0


# ---- identities: the analysis and the plan ---------------------------------------------------------------------------

def test_leaving_it_out_and_writing_zero_are_one_analysis_and_one_plan():
    ck = Checks("identities")
    left_out = Experiment.model_validate({**BASE, "analysis": dict(FIXED)})
    zero = Experiment.model_validate({**BASE, "analysis": {**FIXED, "bootstrap_seed": 0}})
    other = Experiment.model_validate({**BASE, "analysis": {**FIXED, "bootstrap_seed": 37}})
    spec = analysis.analysis_spec(left_out)
    ck.eq("the recorded analysis carries the default", spec.get("bootstrap_seed", "absent"), 0)
    ck.eq("its digest is the digest of what it carries",
          spec["_digest"], core.digest({k: v for k, v in spec.items() if k != "_digest"}))
    ck.eq("the same analysis digest", analysis.analysis_spec(zero)["_digest"], spec["_digest"])
    ck.eq("the same plan digest", verify.plan_digest(zero), verify.plan_digest(left_out))
    ck.eq("another seed: another analysis digest", analysis.analysis_spec(other)["_digest"] == spec["_digest"], False)
    ck.eq("another seed: another plan digest", verify.plan_digest(other) == verify.plan_digest(left_out), False)
    ck.eq("the plan holds the seed", left_out.model_dump(mode="json")["analysis"].get("bootstrap_seed", "absent"), 0)
    without = {k: v for k, v in spec.items() if k not in ("_digest", "bootstrap_seed")}
    ck.eq("the digest is not the one of the analysis without the field", spec["_digest"] == core.digest(without), False)
    ck.done(8)


def packaged():
    return sorted(glob.glob(os.path.join(ROOT, "experiments", "*.yaml")))


def load(path):
    raw = read_file(path)
    if str(raw.get("scenario", "")).startswith("model:"):          # as the command line resolves a model file
        p = raw["scenario"][len("model:"):]
        raw["scenario"] = "model:" + (p if os.path.isabs(p) else os.path.join(os.path.dirname(os.path.abspath(path)), p))
    return raw, Experiment.model_validate(raw)


def test_the_thirteen_packaged_experiments_with_an_analysis():
    """None of them writes a seed; each typed analysis carries 0, and so its analysis digest is the digest of
    its earlier fields with `bootstrap_seed: 0` - not the digest it had without the field. The files' texts
    are as they were (their own check is the Git tree)."""
    ck = Checks("packaged")
    with_analysis = []
    for path in packaged():
        raw, exp = load(path)
        if exp.analysis is None:
            ck.true(f"{os.path.basename(path)}: no analysis, none invented", "analysis" not in raw)
            continue
        name = os.path.basename(path)
        with_analysis.append(name)
        spec = analysis.analysis_spec(exp)
        earlier = {k: v for k, v in spec.items() if k not in ("_digest", "bootstrap_seed")}
        ck.eq(f"{name}: the text names no seed", "bootstrap_seed" in (raw.get("analysis") or {}), False)
        ck.eq(f"{name}: the typed analysis carries 0", spec.get("bootstrap_seed", "absent"), 0)
        ck.eq(f"{name}: the analysis digest is that of the earlier fields and the seed",
              spec["_digest"], core.digest({**earlier, "bootstrap_seed": 0}))
        ck.eq(f"{name}: the plan carries 0", exp.model_dump(mode="json")["analysis"].get("bootstrap_seed", "absent"), 0)
    ck.eq("thirteen, ci-smoke among them", (len(with_analysis), "ci-smoke.yaml" in with_analysis), (13, True))
    ck.done(13 * 4 + (len(packaged()) - 13) + 1)


# ---- files ---------------------------------------------------------------------------------------------------------

TEXT = """name: t
scenario: illness_x
seeds: [1, 2, 3]
agents: [scan_now, no_scan]
analysis:
  primary: procedure_b_done
  compare: [scan_now, no_scan]
{line}"""


@pytest.mark.parametrize("line, want", [("", 0), ("  bootstrap_seed: 0\n", 0), ("  bootstrap_seed: 37\n", 37),
                                        (f"  bootstrap_seed: {LARGE}\n", LARGE)],
                         ids=["left out", "zero", "37", "large"])
def test_an_experiment_file_sets_the_seed(tmp_path, line, want):
    p = tmp_path / "e.yaml"
    p.write_text(TEXT.format(line=line))
    raw, exp = load(str(p))
    ck = Checks(f"file {want}")
    ck.eq("the typed analysis", seed_of(exp.analysis), want)
    ck.eq("the text as read is as written", (raw["analysis"].get("bootstrap_seed", "left out")),
          want if line else "left out")
    ck.eq("what the comparisons are given", exp.analysis.model_dump().get("bootstrap_seed", "absent"), want)
    ck.done(3)


@pytest.mark.parametrize("line", ["  bootstrap_seed: true\n", "  bootstrap_seed: 1.0\n", "  bootstrap_seed: '1'\n",
                                  "  bootstrap_seed: -1\n", "  bootstrap_seed:\n", "  bootstrap_seed: [1]\n",
                                  "  bootstrap_seed: 1e3\n", "  bootstrap_seed: .nan\n"])
def test_an_experiment_file_with_another_value_is_refused(tmp_path, line):
    p = tmp_path / "e.yaml"
    p.write_text(TEXT.format(line=line))
    got, escaped = attempt(lambda: load(str(p)))
    assert got is None and escaped is not None and "bootstrap_seed" in escaped, (line, got and seed_of(got[1].analysis))


# ---- Studio's check of an experiment text -----------------------------------------------------------------------------

def studio_model():
    return json.loads(open(os.path.join(ROOT, "experiments", "models", "declared-treatment.json")).read())


def studio_text(seed_line=""):
    spec = studio_model()
    agents = sorted(spec.get("policies") or {})[:2]
    primary = "adverse"
    return yaml.safe_dump({"name": "t", "seeds": [1, 2], "agents": agents}) + (
        f"analysis:\n  primary: {primary}\n  compare: [{', '.join(agents)}]\n{seed_line}")


def test_studio_keeps_the_seed_in_the_checked_text_and_in_the_typed_experiment():
    """Two steps: the checked text (what a snapshot holds) kept a written seed before; the typed experiment
    rebuilt from it dropped the seed. Both carry it now."""
    from planspiel.studio import execution
    ck = Checks("studio")
    spec = studio_model()
    raw, problems = execution.check_experiment(studio_text("  bootstrap_seed: 37\n"), spec)
    ck.eq("the text is accepted", problems, [])
    ck.eq("step 1 - the checked text holds the seed", ((raw or {}).get("analysis") or {}).get("bootstrap_seed", "absent"), 37)
    rebuilt, escaped = attempt(lambda: Experiment.model_validate(
        {**raw, "scenario": "model:" + os.path.join(ROOT, "experiments", "models", "declared-treatment.json")}))
    ck.eq("step 2 - the typed experiment rebuilt from it holds the seed",
          (escaped, seed_of(rebuilt.analysis) if rebuilt else None), (None, 37))
    raw0, problems0 = execution.check_experiment(studio_text(), spec)
    ck.eq("left out: the checked text is as written", (problems0, "bootstrap_seed" in (raw0 or {}).get("analysis", {})),
          ([], False))
    for bad in ("true", "1.0", "'1'", "-1"):
        _, refused = execution.check_experiment(studio_text(f"  bootstrap_seed: {bad}\n"), spec)
        ck.true(f"{bad}: refused by the check, naming the field", bool(refused) and "bootstrap_seed" in refused[0],
                refused)
    ck.done(8)


# ---- the seed reaches the resampling --------------------------------------------------------------------------------

class Plan:
    """What `analysis.analyse` reads of an experiment - with a real typed analysis; no world, no service."""

    def __init__(self, agents, fixed, preview=False):
        self.agents, self.analysis, self.preview = agents, fixed, preview

    def axis_mode(self):
        return bool(self.analysis) and isinstance(self.analysis.compare, x.CompareAxis)

    def model_copy(self, update=None):
        return Plan(self.agents, (update or {}).get("analysis", self.analysis), self.preview)


def three_agents():
    a, b = pc.unequal()
    c = {s: [v + (s % 3) / 2 for v in vals] for s, vals in a.items()}
    rows = [{**r, "id": f"w{i}"} for i, r in enumerate(ref.rows(b, a, names=("R", "A")) + ref.rows(c, {}, names=("C", "-")))]
    return rows, {r["id"]: PRODUCER for r in rows}


def axis_worlds():
    a, b = pc.unequal()
    rows = []
    for level, by_seed in (("low", b), ("high", a)):
        rows += [{**r, "config": {**r["config"], "level": level}} for r in ref.rows(by_seed, {}, names=("none", "-"))]
    rows = [{**r, "id": f"w{i}"} for i, r in enumerate(rows)]
    return rows, {r["id"]: PRODUCER for r in rows}


def inference_seeds(found):
    out = []

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("inference"), dict):
                out.append(o["inference"].get("bootstrap_seed", "absent"))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(found)
    return out


@pytest.mark.parametrize("seed", [None, 0, 37, LARGE], ids=["left out", "zero", "37", "large"])
@pytest.mark.parametrize("estimand", ref.WEIGHTINGS)
def test_every_comparison_of_an_experiment_is_drawn_with_its_seed(seed, estimand, monkeypatch):
    """Three agents: a primary family of two contrasts at the adjusted level, every exploratory comparison, and
    the per-world comparisons. Every call for a comparison has the experiment's seed - nominal and adjusted
    levels of one contrast are read from one set of resamples - and the outcome table's calls keep seed 0."""
    want = 0 if seed is None else seed
    fixed = Analysis(primary="y", compare=["R", "A", "C"], estimand=estimand, bootstrap=400,
                     **({} if seed is None else {"bootstrap_seed": seed}))
    rows, starts = three_agents()
    seen = pc.watch(monkeypatch)
    found, escaped = attempt(lambda: analysis.analyse(Plan(["R", "A", "C"], fixed), rows, [], ref.engine(), [], starts))
    ck = Checks(f"reach {seed} {estimand}")
    ck.eq("analysed", escaped, None)
    table = [c for c in seen[:3]]
    compared = seen[3:]
    ck.eq("the table: three policies, its own settings", [{k: c[k] for k in pc.DESCRIPTIVE} for c in table],
          [pc.DESCRIPTIVE] * 3)
    ck.true("comparisons were drawn", len(compared) >= 2, len(compared))
    ck.eq("every comparison call has the experiment's seed", sorted({c["bootstrap_seed"] for c in compared}, key=str),
          [want])
    ck.eq("with the experiment's repetitions and weighting", sorted({(c["reps"], c["estimand"]) for c in compared}),
          [(400, estimand)])
    by_clusters = {}
    for c in compared:
        by_clusters.setdefault(json.dumps(c["clusters"]), []).append(c)
    several = [calls for calls in by_clusters.values() if len({c["alpha"] for c in calls}) > 1]
    ck.true("two levels of one contrast: one index matrix - the earlier draw reused, or the same seed, repetitions and batch",
            len(several) >= 1 and all(any(c["reuse"] is not None for c in calls)
                                      or len({(c["bootstrap_seed"], c["reps"], c["batch"]) for c in calls}) == 1
                                      for calls in several), len(several))
    recorded = inference_seeds((found or {}).get("comparisons"))
    ck.true("the results record a seed", len(recorded) >= 2, recorded)
    ck.eq("every recorded seed is the one used", sorted(set(recorded), key=str), [want])
    ck.eq("the recorded analysis names it", ((found or {}).get("analysis") or {}).get("bootstrap_seed", "absent"), want)
    ck.eq("the table's settings keep seed 0", ((found or {}).get("outcome_intervals") or {}).get("bootstrap_seed"), 0)
    ck.done(10)


@pytest.mark.parametrize("seed", [None, 37], ids=["left out", "37"])
def test_a_comparison_by_world_axis_is_drawn_with_its_seed(seed, monkeypatch):
    want = 0 if seed is None else seed
    fixed = Analysis(primary="y", compare={"axis": "level", "reference": "low"}, bootstrap=400,
                     **({} if seed is None else {"bootstrap_seed": seed}))
    rows, starts = axis_worlds()
    seen = pc.watch(monkeypatch)
    found, escaped = attempt(lambda: analysis.analyse(Plan([], fixed), rows, [], ref.engine(), [], starts))
    ck = Checks(f"axis {seed}")
    ck.eq("analysed", escaped, None)
    ck.eq("the table: two conditions at seed 0", [c["bootstrap_seed"] for c in seen[:2]], [0, 0])
    ck.eq("every comparison call has the experiment's seed", sorted({c["bootstrap_seed"] for c in seen[2:]}, key=str),
          [want])
    recorded = inference_seeds((found or {}).get("conditions"))
    ck.eq("recorded", (len(recorded) >= 1, sorted(set(recorded), key=str)), (True, [want]))
    ck.done(4)


def test_a_preview_reports_no_comparison_and_uses_no_experiment_seed(monkeypatch):
    """A preview is analysed without its analysis: nothing inferential is reported, the fixed seed is not read.
    (The exploratory comparisons of two or more agents are still computed there and then dropped, as before -
    with the default seed.)"""
    rows, starts = three_agents()
    seen = pc.watch(monkeypatch)
    fixed = Analysis(primary="y", compare=["R", "A", "C"], bootstrap_seed=37)
    found = x.analysis_of(Plan(["R", "A", "C"], fixed, preview=True), rows, [], ref.engine(), [], starts)
    assert found["comparisons"] is None and found["analysis"] is None
    assert [c["bootstrap_seed"] for c in seen[:3]] == [0, 0, 0]            # the table, at its own seed
    assert 37 not in {c["bootstrap_seed"] for c in seen}


def comparisons(seed_given):
    """The comparisons of the typed analysis (seed as given), as JSON text."""
    # the intervals are asked for (0.5.5): twelve seeds and a family of two show none otherwise
    fixed = Analysis(primary="y", compare=["R", "A", "C"], bootstrap=400, exploratory_intervals=True, **seed_given)
    rows, starts = three_agents()
    return json.dumps(analysis.analyse(Plan(["R", "A", "C"], fixed), rows, [], ref.engine(), [], starts)["comparisons"],
                      sort_keys=True, allow_nan=False)


def test_another_seed_gives_other_resamples_on_a_fixed_example():
    """Twelve seeds of unequal size. With seed 37 the comparisons are those of the reviewed statistics given
    37 directly, and they are not those of seed 0; a seed need not change every number, this example's
    percentile ranges do. Left out and 0 are the same results."""
    ck = Checks("fixed example")
    rows, _ = three_agents()
    base = {"primary": "y", "compare": ["R", "A", "C"], "bootstrap": 400, "exploratory_intervals": True}
    direct = lambda seed: json.dumps(stats.compare(rows, ref.engine(), {**Analysis(**base).model_dump(),      # noqa: E731
                                                                         "bootstrap_seed": seed}, ["R", "A", "C"]),
                                     sort_keys=True, allow_nan=False)
    left_out, zero, other = comparisons({}), comparisons({"bootstrap_seed": 0}), comparisons({"bootstrap_seed": 37})
    ck.eq("left out is seed 0", left_out == zero, True)
    ck.eq("seed 0 is the reviewed statistics at 0", zero == direct(0), True)
    ck.eq("seed 37 is the reviewed statistics at 37", other == direct(37), True)
    ck.eq("and not those of seed 0", other == zero, False)
    fixed = lambda text: [{k: c[k] for k in NOT_RESAMPLED} for c in json.loads(text)["primary"]]              # noqa: E731
    ck.eq("what does not come from resampling is the same: estimates, t intervals, means, counts", fixed(other), fixed(zero))
    ranges = lambda text: [c["sensitivity_ci"] for c in json.loads(text)["primary"]]                         # noqa: E731
    ck.true("the percentile ranges beside the t intervals are numbers and differ",
            all(isinstance(v, float) for r in ranges(other) + ranges(zero) for v in r) and ranges(other) != ranges(zero),
            (ranges(zero), ranges(other)))
    ck.done(6)


NOT_RESAMPLED = ("difference", "ci", "agent_mean", "reference_mean", "n", "seeds", "between_seed_spread")
