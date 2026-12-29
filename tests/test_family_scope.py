"""The scope of a family of comparisons by world axis is stated in the experiment file, never assumed.

A comparison by world axis is made once per combination of the other world axes (a stratum). Whether each
stratum is a separately prespecified question (`per_stratum`: level alpha / contrasts in the stratum) or the
strata together are one question (`across_strata`: level alpha / all contrasts) is a decision made before the
run. With several strata the file states it; with one stratum, or for a comparison of agents, the field is
refused, so that it is never a setting without effect. A file without the field keeps its analysis digest."""
import os
import sys

import pytest
from pydantic import ValidationError

from planspiel import stats
from planspiel.analysis import analysis_spec
from planspiel.experiment import Experiment, read_file

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference"))
import exposure_reference as ex  # noqa: E402

AXIS = {"primary": "revision", "compare": {"axis": "intervention", "reference": "none"}}
BASE = {"name": "x", "scenario": "exposure_reference", "seeds": {"start": 0, "stop": 3}}

# the analysis digest of each packaged experiment file that needs no scope, as it was before the field existed
UNCHANGED = {
    "causal-reference-1000.yaml": "sha256:fa079eb748e4b1afd51e2a17565e5bf99a2255bc3782fa37eafcc56da45f14fe",
    "causal-reference.yaml": "sha256:8ef4f00beaca4cdd56cb6ab539c52b1780ca8d47e8a48c9204e5e5fe752b77f8",
    "ci-declarative.yaml": "sha256:98ca1b266f162cbe41ba82b935e38b0bbae552968f5856622aba29b293f99e5c",
    "ci-parameters.yaml": "sha256:d8707f951f1888e09f00eb58b433e076bbb09f7d6674ba442345b5d2acff6e9b",
    "ci-smoke.yaml": "sha256:ef18794f9949e944453397fd67daaff302818d45eef4a1d3d6f4cb7025daca39",
    "ci-triage.yaml": "sha256:93c850de1b8aa282aa2d2097eadfab8a096bc68578a40204275031d753799c1e",
    "information-acquisition.yaml": "sha256:eab12f78746e895a1fe5db30a295ab6d8fc4192a966d04e65a20dcb225b37d13",
    "monitoring-engine-test.yaml": "sha256:6bd17b3f1f07642dfa919f1aa529b39f5d298642289934f5ac6e658e556e1340",
    "pilot-50.yaml": "sha256:ef18794f9949e944453397fd67daaff302818d45eef4a1d3d6f4cb7025daca39",
    "pilot-smoke.yaml": "sha256:ef18794f9949e944453397fd67daaff302818d45eef4a1d3d6f4cb7025daca39",
    "shared-bay-scripted.yaml": "sha256:f3e32a5f00a95e7c56614cefb627594e280a1d1b185d3596750fec57d8fa43f3",
    "two-job-queue.yaml": "sha256:87bbf1e98575fc0f49ad43f5bd67cb8cca82ab3f6f02643e2589cb69b2ac4a83",
}


def packaged(name):
    here = os.getcwd()
    os.chdir(os.path.join(ROOT, "experiments"))            # a model's path is relative to its experiment file
    try:
        return Experiment.model_validate(read_file(name))
    finally:
        os.chdir(here)


def exp(worlds, **analysis):
    return Experiment.model_validate({**BASE, "worlds": worlds, "analysis": {**AXIS, **analysis}})


def refused(worlds, **analysis):
    with pytest.raises(ValidationError) as e:
        exp(worlds, **analysis)
    return str(e.value)


def rows_for(seeds, conditions, patients):
    out = []
    for seed in seeds:
        for iv in conditions:
            for n in patients:
                final = ex.initial_state(seed, patients=n, intervention=iv)
                out.append({"id": f"s{seed}-{iv}-{n}", "agent": "none", "method": "original", "ok": True,
                            "config": {"seed": seed, "patients": n, "intervention": iv}, "steps": [],
                            "start": final, "runs": [f"run-{seed}-{iv}-{n}"]})
    return out


def compared(analysis, conditions=("none", "low_exposure", "same"), patients=(10, 20), seeds=range(6)):
    from planspiel import identity
    rows = rows_for(seeds, conditions, patients)
    return stats.compare_axis(rows, ex, {**AXIS, **analysis}, starts={r["id"]: identity.engine_identity() for r in rows})


THREE = ["none", "low_exposure", "same"]


# ------------------------------------------------------------------ the twelve files whose digest must not move

@pytest.mark.parametrize("name", sorted(UNCHANGED))
def test_a_packaged_file_that_needs_no_scope_keeps_its_analysis_digest(name):
    spec = analysis_spec(packaged(name))
    assert spec["_digest"] == UNCHANGED[name]
    assert "family_scope" not in spec


def test_every_packaged_file_with_an_analysis_is_either_pinned_or_states_a_scope():
    folder = os.path.join(ROOT, "experiments")
    with_analysis = {n for n in os.listdir(folder) if n.endswith(".yaml") and "analysis" in read_file(os.path.join(folder, n))}
    assert with_analysis == set(UNCHANGED) | {"ci-agentless.yaml"}
    assert packaged("ci-agentless.yaml").analysis.family_scope == "per_stratum"


def test_an_absent_scope_is_in_no_form_of_the_analysis():
    e = exp({"intervention": ["none", "low_exposure"]})
    assert e.analysis.family_scope is None
    assert "family_scope" not in e.analysis.model_dump()
    assert "family_scope" not in e.model_dump()["analysis"]
    assert "family_scope" not in e.analysis.model_dump(mode="json")


def test_a_stated_scope_is_part_of_the_analysis_and_of_its_digest():
    per = exp({"intervention": THREE, "patients": [10, 20]}, family_scope="per_stratum")
    across = exp({"intervention": THREE, "patients": [10, 20]}, family_scope="across_strata")
    assert per.analysis.model_dump()["family_scope"] == "per_stratum"
    assert analysis_spec(per)["_digest"] != analysis_spec(across)["_digest"]


# ------------------------------------------------------------------------------- what the file must state

def test_several_strata_without_a_scope_are_refused_naming_both_choices():
    text = refused({"intervention": THREE, "patients": [10, 20]})
    assert "analysis.family_scope" in text and "2 strata" in text and "patients" in text
    assert "per_stratum" in text and "across_strata" in text


def test_the_strata_are_counted_over_every_other_axis():
    text = refused({"intervention": THREE, "patients": [10, 20, 30]})
    assert "3 strata" in text


def test_one_stratum_needs_no_scope_and_refuses_one():
    assert exp({"intervention": THREE}).analysis.family_scope is None
    assert exp({"intervention": THREE, "patients": [20]}).analysis.family_scope is None
    text = refused({"intervention": THREE}, family_scope="per_stratum")
    assert "analysis.family_scope" in text and "one stratum" in text


def test_a_scope_is_refused_for_a_comparison_of_agents():
    with pytest.raises(ValidationError) as e:
        Experiment.model_validate({"name": "x", "scenario": "two_job_queue", "seeds": {"start": 0, "stop": 3},
                                   "agents": ["first_come", "shortest_first"],
                                   "analysis": {"primary": "cost", "family_scope": "per_stratum"}})
    assert "analysis.family_scope" in str(e.value) and "world axis" in str(e.value)


def test_an_unknown_scope_is_refused():
    assert "family_scope" in refused({"intervention": THREE, "patients": [10, 20]}, family_scope="pooled")


def test_primary_contrasts_name_values_of_the_axis_other_than_the_reference():
    ok = exp({"intervention": THREE}, primary_contrasts=["low_exposure"])
    assert ok.analysis.primary_contrasts == ["low_exposure"]
    for bad in (["none"], ["nope"], ["intervention=low_exposure"]):
        text = refused({"intervention": THREE}, primary_contrasts=bad)
        assert "analysis.primary_contrasts" in text and "low_exposure" in text and "same" in text


def test_no_adjustment_needs_one_primary_contrast_on_an_axis_too():
    assert "analysis.multiplicity" in refused({"intervention": THREE}, multiplicity="none")
    assert exp({"intervention": THREE}, multiplicity="none", primary_contrasts=["low_exposure"])
    assert exp({"intervention": ["none", "low_exposure"]}, multiplicity="none")
    # per stratum each stratum is its own question: one contrast in each is one contrast
    assert exp({"intervention": ["none", "low_exposure"], "patients": [10, 20]}, multiplicity="none",
               family_scope="per_stratum")
    # across strata the contrasts of every stratum are one family: never a single contrast
    text = refused({"intervention": ["none", "low_exposure"], "patients": [10, 20]}, multiplicity="none",
                   family_scope="across_strata")
    assert "analysis.multiplicity" in text and "across_strata" in text


# ----------------------------------------------------------------------------------------------- the levels

def test_per_stratum_divides_by_the_contrasts_of_the_stratum():
    res = compared({"family_scope": "per_stratum"})
    assert res["family_scope"] == {"scope": "per_stratum", "strata": 2, "contrasts_per_stratum": 2, "contrasts": 2}
    for st in res["strata"]:
        assert st["multiplicity"]["alpha_per_contrast"] == pytest.approx(0.05 / 2)
        assert st["multiplicity"]["scope"] == "per_stratum"
        assert len(st["primary"]) == 2


def test_across_strata_divides_by_every_contrast_of_every_stratum():
    res = compared({"family_scope": "across_strata"})
    assert res["family_scope"] == {"scope": "across_strata", "strata": 2, "contrasts_per_stratum": 2, "contrasts": 4}
    for st in res["strata"]:
        assert st["multiplicity"]["alpha_per_contrast"] == pytest.approx(0.05 / 4)
        assert st["multiplicity"]["scope"] == "across_strata"


def test_across_strata_one_contrast_per_stratum_is_still_a_family():
    res = compared({"family_scope": "across_strata"}, conditions=("none", "low_exposure"))
    assert res["family_scope"]["contrasts"] == 2
    for st in res["strata"]:
        (c,) = st["primary"]
        assert st["multiplicity"]["alpha_per_contrast"] == pytest.approx(0.025)
        assert c["tested"]["state"] != "within"                 # a family of two: no family evidence in 0.5.5
        assert "this family: binary, percentile-bonferroni, 2 contrasts" in c["tested"]["reason"]


def test_per_stratum_one_contrast_per_stratum_is_one_contrast_at_the_full_level():
    res = compared({"family_scope": "per_stratum"}, conditions=("none", "low_exposure"))
    for st in res["strata"]:
        assert st["multiplicity"]["alpha_per_contrast"] == 0.05
        assert st["multiplicity"]["method"] == "none (one contrast)"


def test_the_family_named_in_advance_restricts_the_primary_contrasts_of_every_stratum():
    res = compared({"family_scope": "across_strata", "primary_contrasts": ["low_exposure"]})
    assert res["family_scope"]["contrasts_per_stratum"] == 1 and res["family_scope"]["contrasts"] == 2
    for st in res["strata"]:
        assert [c["agent"] for c in st["primary"]] == ["intervention=low_exposure"]
        assert st["multiplicity"]["family"] == ["intervention=low_exposure"]
        assert "intervention=same" in {c["agent"] for c in st["exploratory"] if c["metric"] == "revision"}


def test_a_direct_call_without_a_scope_says_that_none_was_stated():
    res = compared({})
    assert res["family_scope"]["scope"] == "not stated" and res["family_scope"]["strata"] == 2
    for st in res["strata"]:
        assert st["multiplicity"]["alpha_per_contrast"] == pytest.approx(0.025)     # the level it had: per stratum


def test_one_stratum_has_no_scope():
    res = compared({}, patients=(20,))
    assert res["family_scope"] == {"scope": None, "strata": 1, "contrasts_per_stratum": 2, "contrasts": 2}


# ----------------------------------------------------------------------------------------------- the report

@pytest.mark.parametrize("scope, words", [
    ("per_stratum", "a separately prespecified question in each of the 2 strata (2 contrasts each, each at"),
    ("across_strata", "one question over all 2 strata (4 contrasts, each at"),
])
def test_the_report_names_the_scope_and_what_it_does_not_show(scope, words):
    from planspiel.analysis import condition_scope_lines
    text = " ".join(condition_scope_lines(compared({"family_scope": scope})))
    assert f"Family scope: {scope}" in text and words in text
    assert "A difference between strata is not shown by comparing their results" in text
    assert "interaction" in text


def test_the_report_says_when_no_scope_was_stated():
    from planspiel.analysis import condition_scope_lines
    text = " ".join(condition_scope_lines(compared({})))
    assert "Family scope: not stated" in text and "2 strata" in text


def test_one_stratum_gets_no_scope_line():
    from planspiel.analysis import condition_scope_lines
    assert condition_scope_lines(compared({}, patients=(20,))) == []


# --------------------------------------------------- the strata the file declares, not those found in the rows

def test_across_strata_divides_by_the_declared_strata_when_a_stratum_is_lost():
    """Every world of one stratum lost: the family is still the declared one, and the level does not rise."""
    from planspiel import identity
    rows = rows_for(range(6), THREE, (10,))                       # the stratum patients=20 has no row at all
    res = stats.compare_axis(rows, ex, {**AXIS, "family_scope": "across_strata"},
                             starts={r["id"]: identity.engine_identity() for r in rows}, strata_declared=2)
    assert res["family_scope"] == {"scope": "across_strata", "strata": 2, "strata_found": 1, "strata_missing": 1,
                                   "contrasts_per_stratum": 2, "contrasts": 4}
    (st,) = res["strata"]
    assert st["multiplicity"]["alpha_per_contrast"] == pytest.approx(0.05 / 4)


def test_without_a_declared_number_the_strata_found_are_used_and_said_to_be():
    res = compared({"family_scope": "across_strata"})
    assert "strata_found" not in res["family_scope"] and res["family_scope"]["strata"] == 2


def test_fewer_declared_strata_than_found_is_refused():
    from planspiel import identity
    rows = rows_for(range(3), THREE, (10, 20))
    with pytest.raises(ValueError, match="strata_declared 1 - the rows hold 2 strata"):
        stats.compare_axis(rows, ex, {**AXIS, "family_scope": "across_strata"},
                           starts={r["id"]: identity.engine_identity() for r in rows}, strata_declared=1)


def test_the_experiment_declares_its_strata():
    assert exp({"intervention": THREE, "patients": [10, 20, 30]}, family_scope="per_stratum").strata_declared() == 3
    assert exp({"intervention": THREE}).strata_declared() == 1


def test_the_report_names_a_missing_stratum():
    from planspiel import identity
    from planspiel.analysis import condition_scope_lines
    rows = rows_for(range(6), THREE, (10,))
    res = stats.compare_axis(rows, ex, {**AXIS, "family_scope": "across_strata"},
                             starts={r["id"]: identity.engine_identity() for r in rows}, strata_declared=2)
    text = " ".join(condition_scope_lines(res))
    assert "1 of the 2 declared strata has no complete world" in text
