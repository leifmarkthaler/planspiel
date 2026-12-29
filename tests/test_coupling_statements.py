"""Four separate statements about the coupling of compared worlds, each only as far as it was established.

A scenario's closed-form oracle is checked world by world: it shows that each world agrees with the closed form,
not that two worlds of one seed hold the same subjects. So the summary no longer has one sentence that says
"established"; it has four statements - within-world correctness, subject identifier correspondence,
baseline-state correspondence, stochastic disturbance correspondence - each with its own status."""
import os
import sys

import pytest

from planspiel import analysis, identity, stats
from planspiel.experiment import Experiment

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference"))
import exposure_reference as ex  # noqa: E402

AXIS = {"primary": "revision", "compare": {"axis": "intervention", "reference": "none"}}
E7_PASSED = [{"check": "E7 scenario oracle", "status": "passed", "n": 4, "passed": 4}]
ORDER = ["within_world", "subject_identifiers", "baseline_state", "disturbances"]


def rows_for(seeds, cells):
    """cells: [(intervention, patients)] - one original world of each per seed."""
    out = []
    for seed in seeds:
        for iv, n in cells:
            final = ex.initial_state(seed, patients=n, intervention=iv)
            out.append({"id": f"s{seed}-{iv}-{n}", "agent": "none", "method": "original", "ok": True,
                        "config": {"seed": seed, "patients": n, "intervention": iv}, "steps": [],
                        "start": final, "runs": [f"run-{seed}-{iv}-{n}"]})
    return out


def statements(rows, checks=E7_PASSED, engine=ex, conditions=True):
    cond = (stats.compare_axis(rows, engine, AXIS, starts={r["id"]: identity.engine_identity() for r in rows})
            if conditions else None)
    return analysis.coupling_statements(engine, checks, None, cond, rows)


EQUAL = [("none", 20), ("low_exposure", 20)]


def test_there_are_four_statements_each_with_a_status_and_a_sentence():
    out = statements(rows_for(range(4), EQUAL))
    assert list(out) == ORDER
    for name in ORDER:
        assert set(out[name]) >= {"status", "text"} and out[name]["text"]


def test_no_statement_says_the_same_population_or_the_same_subjects():
    for checks in (E7_PASSED, []):
        text = " ".join(s["text"] for s in statements(rows_for(range(4), EQUAL), checks).values()).lower()
        assert "same population" not in text and "the same subjects" not in text and "established:" not in text


# ------------------------------------------------------------------ the external example: 2 and 3 subjects

def test_two_and_three_subjects_under_one_seed_with_a_passed_oracle_claim_no_common_population():
    """One seed, 2 subjects under one condition and 3 under the other, the oracle passed in both worlds."""
    rows = rows_for(range(4), [("none", 2), ("low_exposure", 3)])
    for r in rows:                                     # the oracle passes in each world on its own
        assert ex.oracle(r["start"], "none", {k: v for k, v in r["config"].items() if k != "seed"}) == []
    paired = [{**r, "config": {"seed": r["config"]["seed"], "intervention": r["config"]["intervention"]}} for r in rows]
    cond = stats.compare_axis(paired, ex, AXIS, starts={r["id"]: identity.engine_identity() for r in paired})
    out = analysis.coupling_statements(ex, E7_PASSED, None, cond, paired)
    assert out["within_world"]["status"] == "verified"
    assert out["subject_identifiers"]["status"] == "mismatch"
    assert out["subject_identifiers"]["subjects"] == 4                # one unmatched subject in each of 4 seeds
    assert "exist under one condition only" in out["subject_identifiers"]["text"]
    assert out["baseline_state"]["status"] == "not_verified"
    text = " ".join(s["text"] for s in out.values()).lower()
    assert "same population" not in text and "the same subjects" not in text


# ------------------------------------------------------------------------------------ within-world correctness

def test_within_world_is_verified_only_by_a_passed_oracle_check():
    rows = rows_for(range(4), EQUAL)
    assert statements(rows)["within_world"]["status"] == "verified"
    assert "each world agrees with the scenario's closed form" in statements(rows)["within_world"]["text"]
    assert "world by world" in statements(rows)["within_world"]["text"]
    for checks in ([], [{"check": "E7 scenario oracle", "status": "failed", "n": 4, "passed": 3}],
                   [{"check": "E7 scenario oracle", "status": "not executed"}]):
        assert statements(rows, checks)["within_world"]["status"] == "not_verified"


# -------------------------------------------------------------------------------------- subject identifiers

def test_matching_identifiers_are_reported_as_identifiers():
    s = statements(rows_for(range(4), EQUAL))["subject_identifiers"]
    assert s["status"] == "same_identifiers" and s["subjects"] == 0
    assert "the same identifiers exist under both conditions" in s["text"]
    assert "does not show that an identifier names the same subject" in s["text"]


def test_without_a_comparison_identifiers_were_not_compared():
    s = statements(rows_for(range(4), EQUAL), conditions=False)["subject_identifiers"]
    assert s["status"] == "not_compared"


# -------------------------------------------------------------------------------------------- baseline state

def test_baseline_correspondence_is_not_verified_whatever_else_holds():
    for checks in (E7_PASSED, []):
        s = statements(rows_for(range(4), EQUAL), checks)["baseline_state"]
        assert s["status"] == "not_verified"
        assert "no check compares the baseline state of matched subjects across conditions" in s["text"]


# ---------------------------------------------------------------------------------------------- disturbances

def test_keyed_draws_only_are_by_construction_and_no_more():
    s = statements(rows_for(range(4), EQUAL))["disturbances"]
    assert s["status"] == "by_construction" and s["sequential_streams"] == []
    assert "the same key gives the same number under every condition" in s["text"]
    assert "does not show that the same key is the same scientific event" in s["text"]
    assert s["sampling_protocol"] == identity.SAMPLING_PROTOCOL


def test_a_stream_drawn_in_sequence_is_not_by_construction():
    from planspiel.scenarios import load
    engine = load("causal_reference")
    worlds = {noise: [{"id": f"s{seed}-{noise}", "agent": "none", "method": "original", "ok": True,
                       "config": {"seed": seed, "noise": noise}, "steps": [],
                       "start": engine.initial_state(seed, noise=noise)} for seed in range(3)]
              for noise in ("keyed", "sequential")}
    keyed = analysis.coupling_statements(engine, [], None, None, worlds["keyed"])["disturbances"]
    assert keyed["status"] == "by_construction"
    seq = analysis.coupling_statements(engine, [], None, None, worlds["sequential"])["disturbances"]
    assert seq["status"] == "not_established" and seq["sequential_streams"] == ["shared"]
    assert "drawn in sequence" in seq["text"] and "shared" in seq["text"]
    assert "only if both conditions draw from it in the same order" in seq["text"]
    mixed = analysis.coupling_statements(engine, [], None, None, worlds["keyed"] + worlds["sequential"])["disturbances"]
    assert mixed["status"] == "not_established"


def test_the_packaged_scenarios_with_per_subject_sequences_are_named():
    from planspiel.scenarios import load
    engine = load("illness_y")
    rows = [{"id": "a", "agent": "x", "method": "original", "ok": True, "config": {"seed": 1}, "steps": [],
             "start": engine.initial_state(1)}]
    s = analysis.coupling_statements(engine, [], None, None, rows)["disturbances"]
    assert s["status"] == "not_established" and "init:p1" in s["sequential_streams"]


def test_many_streams_are_counted_and_five_are_named():
    rows = [{"id": "a", "agent": "x", "method": "original", "ok": True, "config": {"seed": 1}, "steps": [],
             "start": {"rng": {f"s{i}": 1 for i in range(12)}}}]
    s = analysis.coupling_statements(ex, [], None, None, rows)["disturbances"]
    assert len(s["sequential_streams"]) == 12 and "12 streams" in s["text"] and "s0, s1, s10, s11, s2" in s["text"]


def test_without_a_readable_state_the_disturbances_are_unknown():
    for rows in (None, [], [{"id": "a", "agent": "x", "method": "original", "ok": True, "config": {"seed": 1},
                             "steps": [], "start": {"no": "rng"}}]):
        assert analysis.coupling_statements(ex, [], None, None, rows)["disturbances"]["status"] == "unknown"


def test_a_world_that_did_not_complete_is_not_read():
    rows = rows_for(range(2), EQUAL) + [{"id": "lost", "agent": "none", "method": "original", "ok": False,
                                         "config": {"seed": 9, "patients": 20, "intervention": "none"}}]
    assert analysis.coupling_statements(ex, [], None, None, rows)["disturbances"]["status"] == "by_construction"


# ------------------------------------------------------------------------------------------- the summary

def test_the_summary_holds_the_four_statements_and_the_report_prints_each():
    out = statements(rows_for(range(4), EQUAL))
    lines = analysis.coupling_lines(out)
    text = "\n".join(lines)
    assert lines[0] == "Counterfactual coupling - four separate statements, each only as far as it was established:"
    for label in ("Within-world correctness: verified", "Subject identifier correspondence: same identifiers",
                  "Baseline-state correspondence: not verified",
                  "Stochastic disturbance correspondence: by construction"):
        assert label in text
    assert "not verified" in text                       # in every report, not only on request


def test_a_summary_saved_with_one_sentence_is_shown_as_recorded():
    old = "assumed, not established: worlds are paired by seed"
    assert analysis.coupling_lines(old) == [f"Counterfactual coupling: {old}."]
    assert analysis.coupling_lines(None) == []


def test_analyse_writes_the_statements_into_the_summary():
    rows = rows_for(range(4), EQUAL)
    exp = Experiment.model_validate({"name": "x", "scenario": "exposure_reference", "seeds": {"start": 0, "stop": 4},
                                     "worlds": {"intervention": ["none", "low_exposure"], "patients": [20]},
                                     "analysis": AXIS})
    out = analysis.analyse(exp, rows, [], ex, E7_PASSED, {r["id"]: identity.engine_identity() for r in rows})
    assert list(out["coupling"]) == ORDER
    assert out["coupling"]["baseline_state"]["status"] == "not_verified"
    assert out["coupling"]["subject_identifiers"]["status"] == "same_identifiers"


def test_the_one_sentence_function_is_gone():
    assert not hasattr(analysis, "coupling_statement")
    import planspiel.experiment as experiment
    assert not hasattr(experiment, "coupling_statement")


def test_the_dataset_manifest_has_the_four_statements_and_no_aggregate_status():
    from planspiel import dataset
    passed = [{"world_id": "a", "oracle": "passed"}, {"world_id": "b", "oracle": "passed"}]
    m = dataset.coupling(ex, passed)
    assert "status" not in m                                             # format 3: no aggregate word
    assert m["statements"]["within_world"] == "verified"
    assert m["statements"]["subject_identifiers"] == "not_compared"
    assert m["statements"]["baseline_state"] == "not_verified"
    assert "world by world" in m["note"] and "compares no two worlds" in m["note"]
    failed = dataset.coupling(ex, [{"world_id": "a", "oracle": "failed"}])
    assert "status" not in failed and failed["statements"]["within_world"] == "not_verified"
