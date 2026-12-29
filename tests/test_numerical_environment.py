"""The numerical environment of a comparison: where the worlds were made, where the analysis runs.

NumPy and SciPy compute the draws (sampling protocol 2) and the intervals. A comparison is confirmatory only when
the environment of every world it reads and the environment of the analysis are combinations that were actually
tested together - rows of `tested_environments.json`: interpreter (major.minor), NumPy, SciPy, system, machine.
An untested or unknown environment leaves a comparison exploratory at most; a combination known to give other
numbers is an analysis error. The table is about numerical agreement between builds, not about whether an
interval method is valid.

These tests use the real environment of the machine and tuples they build: the suite's fixture, which classifies
the test process's own environment as a listed one, is switched off here (`real_environment`)."""
import copy
import platform

import pytest

import spread_reference as ref
from planspiel import analysis, identity, stats
from test_result_state_comparisons import flag_rows, passed

pytestmark = pytest.mark.real_environment

KEYS = ("python", "numpy", "scipy", "system", "machine")


def env(python="3.12.7", numpy="2.5.5", scipy="1.18.1", platform_="Darwin arm64", **more):
    deps = {"gleitzeit": "0.6.0", "pydantic": "2.0", "PyYAML": "6.0"}
    if numpy is not None:
        deps["numpy"] = numpy
    if scipy is not None:
        deps["scipy"] = scipy
    return {"python": python, "platform": platform_, "dependencies": deps, "gleitzeit_source_digest": None, **more}


LISTED = env()
PAIRS = (("3.11", "2.4.6", "1.17.1"), ("3.12", "2.5.5", "1.18.1"))
PLATFORMS = ("Darwin arm64", "Linux aarch64", "Linux x86_64")


def on(platform_, pair, patch="1"):
    python, numpy, scipy = pair
    return env(python=f"{python}.{patch}", numpy=numpy, scipy=scipy, platform_=platform_)


# ---------------------------------------------------------------------------------------- what is recorded

def test_numpy_and_scipy_are_recorded_with_every_identity():
    assert identity.DEPENDENCIES == ("gleitzeit", "pydantic", "PyYAML", "numpy", "scipy")
    import numpy
    import scipy
    here = identity.environment()
    assert here["dependencies"]["numpy"] == numpy.__version__ and here["dependencies"]["scipy"] == scipy.__version__
    assert here == identity.engine_identity()["environment"] and here["python"] == platform.python_version()


def test_the_tuple_of_an_environment():
    assert identity.numerical_tuple(env(python="3.11.18", numpy="2.4.6", scipy="1.17.1", platform_="Linux aarch64")) == {
        "python": "3.11", "python_full": "3.11.18", "numpy": "2.4.6", "scipy": "1.17.1", "system": "Linux",
        "machine": "aarch64"}


@pytest.mark.parametrize("broken", [None, {}, "3.12", env(numpy=None), env(scipy=None), env(python=None),
                                    env(platform_=None), env(python="3"), env(platform_="Darwin"),
                                    {"python": "3.12.7", "platform": "Darwin arm64"}])
def test_an_environment_with_a_missing_part_has_a_tuple_with_a_missing_part(broken):
    t = identity.numerical_tuple(broken)
    assert sorted(t) == sorted(KEYS + ("python_full",)) and any(t[k] is None for k in KEYS)


# ----------------------------------------------------------------------------------------------- the table

def test_the_table_lists_native_builds_only_each_with_what_was_measured():
    """The rows themselves are in the table and nowhere else; here: what must hold of them."""
    table = stats.tested_environments()
    assert table["rows"] and all(r["native"] is True and r["measured"] and r["measured_python"] for r in table["rows"])
    assert not [r for r in table["rows"] if r["machine"] == "amd64"]                   # one spelling of the machine
    assert {(r["python"], r["numpy"], r["scipy"]) for r in table["rows"]} == set(PAIRS)
    assert sorted((r["system"] + " " + r["machine"], r["python"]) for r in table["rows"]) == sorted(
        (p, pair[0]) for p in PLATFORMS for pair in PAIRS)                              # each pair on each platform, once
    assert table["incompatible"] == []


def x86_rows():
    return sorted((r for r in stats.tested_environments()["rows"] if r["machine"] == "x86_64"), key=lambda r: r["python"])


def test_the_two_linux_x86_64_rows_say_exactly_what_the_native_run_measured():
    """Listed after one native run per tuple on 28 December 2026 (not the emulated runs of 26 December): the 700
    reference worlds, and the numbers of the fixed analysis. The whole payload with its states was not measured on
    a listed x86-64 build when the rows were written, so no row says `analysis_payload`."""
    first, second = x86_rows()
    for r, pair, measured_python in ((first, PAIRS[0], "3.11.18"), (second, PAIRS[1], "3.12.16")):
        assert (r["python"], r["numpy"], r["scipy"], r["system"], r["machine"]) == pair + ("Linux", "x86_64")
        assert r["measured_python"] == measured_python and r["native"] is True
        (m,) = r["measured"]                                                            # one measurement, no more
        assert m["what"] == "reference_worlds" and m["date"] == "2026-12-28"
        text = " ".join(m["evidence"].split())
        assert "700 of 700" in text and "native" in text and "emulat" not in text
        assert "numbers" in text and "byte for byte" in text                           # the numerical equality, in words
        assert "states" in text and "not" in text                                      # and what it does not cover


def test_no_x86_64_row_claims_the_payload_a_suite_or_a_study():
    for r in x86_rows():
        assert not {m["what"] for m in r["measured"]} & {"analysis_payload", "full_suites", "validation_studies"}


def test_the_rows_listed_before_keep_what_they_said():
    rows = stats.tested_environments()["rows"]
    assert len(rows) == 6 and [r["machine"] for r in rows] == ["arm64", "arm64", "aarch64", "aarch64", "x86_64", "x86_64"]
    assert [[m["what"] for m in r["measured"]] for r in rows[:4]] == [
        ["full_suites", "reference_worlds", "analysis_payload"],
        ["full_suites", "reference_worlds", "analysis_payload", "validation_studies"],
        ["reference_worlds", "analysis_payload"], ["reference_worlds", "analysis_payload"]]
    assert all(m["date"] == "2026-12-26" for r in rows[:4] for m in r["measured"])
    assert [r["measured_python"] for r in rows[:4]] == ["3.11.10", "3.12.7", "3.11.18", "3.12.16"]


def test_every_platform_meant_to_be_supported_has_a_row_and_the_control_still_fails():
    from planspiel import conditions
    table = stats.tested_environments()
    have = {(r["system"], r["machine"]) for r in table["rows"]}
    assert {(p["system"], p["machine"]) for p in table["supported_platforms"]} == have
    assert [p for p in conditions.environment_problems() if "no row" in p] == []
    missing = copy.deepcopy(table)
    missing["rows"] = [r for r in missing["rows"] if r["machine"] != "x86_64"]         # the table as it was before
    (problem,) = conditions.environment_problems(missing)
    assert problem.startswith("Linux x86_64: meant to be supported and no row")


@pytest.mark.parametrize("platform_", PLATFORMS)
def test_the_crossed_pairs_are_not_listed(platform_):
    for python, numpy, scipy in (("3.11", "2.5.5", "1.18.1"), ("3.12", "2.4.6", "1.17.1")):
        crossed = env(python=f"{python}.1", numpy=numpy, scipy=scipy, platform_=platform_)
        got = stats.environment_state([crossed], LISTED)
        assert got["status"] == "untested" and [u["side"] for u in got["untested"]] == ["simulation"]
        got = stats.environment_state([LISTED], crossed)
        assert got["status"] == "untested" and [u["side"] for u in got["untested"]] == ["analysis"]


def test_the_table_is_part_of_the_analysis_class():
    assert "tested_environments.json" in identity.ANALYSIS
    assert identity.classify("tested_environments.json") == "analysis"


# ------------------------------------------------------------------------------------- the classification

def test_listed_on_both_sides_is_tested():
    got = stats.environment_state([LISTED, env(python="3.11.10", numpy="2.4.6", scipy="1.17.1")], LISTED)
    assert got["status"] == "tested" and got["untested"] == [] and got["unknown"] == []
    assert got["analysis"]["numpy"] == "2.5.5" and len(got["simulation"]) == 2


@pytest.mark.parametrize("pair", PAIRS)
def test_both_measured_pairs_on_linux_x86_64_are_tested_on_either_side(pair):
    x86 = on("Linux x86_64", pair, patch="18" if pair[0] == "3.11" else "16")
    both = stats.environment_state([x86], x86)
    assert both["status"] == "tested" and both["untested"] == [] and both["unknown"] == []
    assert both["analysis"]["machine"] == "x86_64" and both["simulation"][0]["machine"] == "x86_64"
    for other in (on(p, q) for p in PLATFORMS for q in PAIRS):                         # with every listed build
        assert stats.environment_state([x86, other], LISTED)["status"] == "tested"     # as the worlds' side
        assert stats.environment_state([other], x86)["status"] == "tested"            # as the analysis side


def test_the_patch_level_of_the_interpreter_is_recorded_and_not_matched():
    got = stats.environment_state([env(python="3.12.99")], env(python="3.12.0"))
    assert got["status"] == "tested" and got["simulation"][0]["python_full"] == "3.12.99"


@pytest.mark.parametrize("change", [{"numpy": "2.3.0"}, {"scipy": "1.16.0"}, {"python": "3.13.1"},
                                    {"platform_": "Linux riscv64"}, {"platform_": "Windows AMD64"},
                                    {"platform_": "Linux amd64"}, {"platform_": "Darwin x86_64"},
                                    {"platform_": "Linux x86_64", "numpy": "2.3.0"},
                                    {"platform_": "Linux x86_64", "scipy": "1.16.0"},
                                    {"platform_": "Linux x86_64", "python": "3.13.1"},
                                    {"platform_": "Linux x86_64", "python": "3.10.14"}])
def test_a_complete_tuple_that_is_no_row_is_untested_on_the_side_it_stands(change):
    odd = env(**change)
    sim = stats.environment_state([LISTED, odd], LISTED)
    assert sim["status"] == "untested" and [u["side"] for u in sim["untested"]] == ["simulation"]
    ana = stats.environment_state([LISTED], odd)
    assert ana["status"] == "untested" and [u["side"] for u in ana["untested"]] == ["analysis"]
    assert ana["untested"][0]["tuple"]["python_full"] == odd["python"]


@pytest.mark.parametrize("missing", [None, {}, env(numpy=None), env(scipy=None),
                                     {"python": "3.12.7", "platform": "Darwin arm64",
                                      "dependencies": {"gleitzeit": "0.6.0", "pydantic": "2.0", "PyYAML": "6.0"}}])
def test_a_record_without_the_versions_is_unknown(missing):
    """The last form is what every record written before 0.5.5 holds."""
    got = stats.environment_state([LISTED, missing], LISTED)
    assert got["status"] == "unknown" and [u["side"] for u in got["unknown"]] == ["simulation"]
    assert stats.environment_state([LISTED], missing)["status"] == "unknown"


def test_no_world_read_is_unknown():
    assert stats.environment_state([], LISTED)["status"] == "unknown"


def test_unknown_is_reported_before_untested():
    got = stats.environment_state([env(numpy=None), env(numpy="2.3.0")], LISTED)
    assert got["status"] == "unknown" and got["untested"] and got["unknown"]


def test_a_combination_known_to_give_other_numbers_is_an_analysis_error(monkeypatch):
    bad = {"python": "3.12", "numpy": "2.0.0", "scipy": "1.18.1", "system": "Darwin", "machine": "arm64"}
    table = copy.deepcopy(stats.tested_environments())
    table["incompatible"].append({**bad, "evidence": "a test's entry"})
    monkeypatch.setattr(stats, "tested_environments", lambda: table)
    for sims, ana in (([env(numpy="2.0.0")], LISTED), ([LISTED], env(numpy="2.0.0"))):
        with pytest.raises(stats.EnvironmentIncompatible) as e:
            stats.environment_state(sims, ana)
        assert "2.0.0" in str(e.value) and "known to give other numbers" in str(e.value)
    assert isinstance(stats.EnvironmentIncompatible("x"), ValueError)
    assert stats.environment_state([LISTED], LISTED)["status"] == "tested"


def test_this_build_is_classified_by_the_table_and_not_assumed():
    here = identity.environment()
    got = stats.environment_state([here], here)
    listed = {k: identity.numerical_tuple(here)[k] for k in KEYS} in [
        {k: r[k] for k in KEYS} for r in stats.tested_environments()["rows"]]
    assert got["status"] == ("tested" if listed else "untested")


# ------------------------------------------------------------------------------------------ in a comparison

def worlds_recorded_in(environment):
    """A confirmatory flag comparison whose worlds name `environment` as their producer's (None: no environment)."""
    engine, rows = flag_rows()
    for r in rows:
        for s in r["steps"]:
            producer = copy.deepcopy(s["record"]["engine"])
            if environment is None:
                producer.pop("environment", None)
            else:
                producer["environment"] = environment
            s["record"]["engine"] = producer
    return engine, rows


def compared(environment, analysis_environment=LISTED, monkeypatch=None, **spec):
    engine, rows = worlds_recorded_in(environment)
    if monkeypatch is not None:
        monkeypatch.setattr(identity, "environment", lambda: analysis_environment)
    res = stats.compare(rows, engine, {"primary": "f", **spec}, ["B", "A"], checks=passed(rows))
    (c,) = res["primary"]
    return c


def codes(c):
    return [r["code"] for r in c["state"]["reasons"]]


@pytest.mark.parametrize("pair", [("3.11.10", "2.4.6", "1.17.1"), ("3.12.7", "2.5.5", "1.18.1")])
def test_both_supported_pairs_give_a_confirmatory_comparison(monkeypatch, pair):
    python, numpy, scipy = pair
    c = compared(env(python=python, numpy=numpy, scipy=scipy), LISTED, monkeypatch)
    assert c["state"]["state"] == "confirmatory" and c["favours"] == "B"
    assert c["environment"]["status"] == "tested"


@pytest.mark.parametrize("pair", PAIRS)
def test_worlds_and_analysis_on_linux_x86_64_give_a_confirmatory_comparison(monkeypatch, pair):
    x86 = on("Linux x86_64", pair)
    c = compared(x86, x86, monkeypatch)
    assert c["state"]["state"] == "confirmatory" and c["favours"] == "B" and c["environment"]["status"] == "tested"
    assert c["environment"]["analysis"]["machine"] == "x86_64"
    other = compared(env(platform_="Linux x86_64", numpy="2.3.0"), x86, monkeypatch)   # another build there: not listed
    assert other["state"]["state"] == "descriptive" and codes(other) == ["environment_untested"]


def test_worlds_of_an_untested_build_leave_the_comparison_exploratory_at_most(monkeypatch):
    c = compared(env(numpy="2.3.0"), LISTED, monkeypatch)
    assert c["state"]["state"] == "descriptive" and codes(c) == ["environment_untested"]
    assert c["ci"] is None and c["favours"] is None
    assert c["state"]["reasons"][0]["sides"] == ["simulation"]
    asked = compared(env(numpy="2.3.0"), LISTED, monkeypatch, exploratory_intervals=True)
    assert asked["state"]["state"] == "exploratory" and asked["ci"] is not None and asked["favours"] is None


def test_an_analysis_on_an_untested_build_does_the_same(monkeypatch):
    c = compared(LISTED, env(scipy="1.16.0"), monkeypatch)
    assert codes(c) == ["environment_untested"] and c["state"]["reasons"][0]["sides"] == ["analysis"]


def test_worlds_recorded_without_the_versions_are_unknown(monkeypatch):
    old = {"python": "3.12.7", "platform": "Darwin arm64",
           "dependencies": {"gleitzeit": "0.6.0", "pydantic": "2.0", "PyYAML": "6.0"}}
    for environment in (old, None):
        c = compared(environment, LISTED, monkeypatch)
        assert c["state"]["state"] == "descriptive" and codes(c) == ["environment_unknown"]
        assert compared(environment, LISTED, monkeypatch, exploratory_intervals=True)["state"]["state"] == "exploratory"


def test_a_known_incompatible_combination_stops_the_analysis_before_anything_is_computed(monkeypatch):
    table = copy.deepcopy(stats.tested_environments())
    table["incompatible"].append({"python": "3.12", "numpy": "2.0.0", "scipy": "1.18.1", "system": "Darwin",
                                  "machine": "arm64", "evidence": "a test's entry"})
    monkeypatch.setattr(stats, "tested_environments", lambda: table)
    called = []
    monkeypatch.setattr(stats, "percentile_interval", lambda *a, **k: called.append(1))
    with pytest.raises(stats.EnvironmentIncompatible):
        compared(env(numpy="2.0.0"), LISTED, monkeypatch)
    assert called == []


def test_the_numbers_are_the_same_whatever_the_environment_says(monkeypatch):
    """The payload - estimate, interval on request, counts - is compared apart from the provenance."""
    a = compared(LISTED, LISTED, monkeypatch, exploratory_intervals=True)
    b = compared(env(numpy="2.3.0"), LISTED, monkeypatch, exploratory_intervals=True)
    assert a["difference"] == b["difference"] and a["ci"] == b["ci"] and a["n"] == b["n"]
    assert analysis.comparison_payload(a) != analysis.comparison_payload(b)      # the state differs: it is payload
    plain = compared(env(python="3.12.1"), LISTED, monkeypatch, exploratory_intervals=True)
    assert analysis.comparison_payload(a) == analysis.comparison_payload(plain) and a["environment"] != plain["environment"]


def test_the_reasons_have_their_sentences():
    assert stats.reason_text({"code": "environment_untested", "sides": ["simulation"]}) == \
        "the numerical environment of the worlds is not a tested combination"
    assert stats.reason_text({"code": "environment_untested", "sides": ["simulation", "analysis"]}) == \
        "the numerical environment of the worlds and of the analysis is not a tested combination"
    assert stats.reason_text({"code": "environment_unknown", "sides": ["simulation"]}) == \
        "the numerical environment of the worlds is not recorded"


def test_neither_reason_forbids_an_interval_on_request():
    assert "environment_untested" not in stats.NO_INTERVAL and "environment_unknown" not in stats.NO_INTERVAL


# -------------------------------------------------------------------------------------------- the summary

def test_the_analysis_records_its_own_environment_apart_from_the_worlds(monkeypatch):
    from planspiel.experiment import Experiment
    import exposure_reference as ex
    from test_result_state_comparisons import AXIS, rows_for, starts
    rows = rows_for(range(40))
    exp = Experiment.model_validate({"name": "x", "scenario": "exposure_reference", "seeds": {"start": 0, "stop": 40},
                                     "worlds": {"intervention": ["none", "low_exposure"], "patients": [50]},
                                     "analysis": AXIS})
    monkeypatch.setattr(identity, "environment", lambda: env(scipy="1.16.0"))
    out = analysis.analyse(exp, rows, [], ex, passed(rows), starts(rows))
    assert out["analysis_environment"]["environment"]["dependencies"]["scipy"] == "1.16.0"
    assert out["analysis_environment"]["tuple"]["scipy"] == "1.16.0" and out["analysis_environment"]["tested"] is False
    c = out["conditions"]["strata"][0]["primary"][0]
    assert "environment_untested" in codes(c) and c["environment"]["simulation"][0]["scipy"] != "1.16.0"


def test_the_payload_of_a_summary_leaves_the_provenance_out_and_the_summary_keeps_it():
    summary = {"analysis_environment": {"tuple": {"numpy": "2.5.5"}}, "engine": {"version": "0.5.5"},
               "environments": ["x"], "outcomes": [{"mean": 1.0}],
               "comparisons": {"primary": [{"difference": 0.5, "inference": {"numpy": "2.5.5", "reps": 2000},
                                            "environment": {"status": "tested"}}]}}
    assert analysis.payload(summary) == {"outcomes": [{"mean": 1.0}],
                                         "comparisons": {"primary": [{"difference": 0.5, "inference": {"reps": 2000}}]}}
    assert summary["engine"] and summary["comparisons"]["primary"][0]["environment"]      # nothing was removed
    assert ref is not None
