"""The tested conditions say what was generated and which method was evaluated, and every sentence about them
comes from the table.

A family of primary comparisons is within the tested conditions only when the evidence matches the outcome kind
analysed, the interval method used, the family size, the level and the number of resamples. The one family study
(ADEMP 2 module D) generated jointly normal differences and evaluated the percentile interval with a Bonferroni
family of three. So no family is within tested conditions here: a binary family has no evidence, and a
continuous family is analysed with the cluster t interval, for which there is none either.
"""
import copy
import random

import pytest

import spread_reference as ref
import on_request
from planspiel import conditions, stats


def confirmed_paired(*args, **kw):
    """stats.paired as the prespecified primary contrast of an experiment whose checks passed - what a
    comparison within the tested conditions needs to show its interval and a direction (0.5.5) - with the
    interval that is there on request beside it (`interval_computed`, on_request)."""
    return on_request.paired(*args, **{**on_request.CONFIRMED, **kw})


def confirmed_compare(rows, engine, analysis, agents, **kw):
    return on_request.compare(rows, engine, analysis, agents, **{"checks": on_request.PASSED, **kw})


def confirmed_axis(rows, engine, analysis, **kw):
    return on_request.compare_axis(rows, engine, analysis, **{"checks": on_request.PASSED, **kw})


FAMILY_EVIDENCE = dict(comparison="family", outcome="continuous", method="percentile-bonferroni", family_size=3,
                       alpha=0.05, resamples=2000, rare=False, estimand="patient_weighted")


def three_agents(kind, seeds, values):
    """Reference R and two agents A, B over `seeds` seeds, four subjects each; `values(agent, seed, i)`."""
    engine = ref.engine(kind, better="lower")
    rows = []
    for agent in ("R", "A", "B"):
        rows += [r for r in ref.rows({s: [values(agent, s, i) for i in range(4)] for s in range(seeds)}, {},
                                     names=(agent, "unused"))]
    return engine, rows


def noisy(agent, seed, i):
    rng = random.Random(f"{agent}|{seed}|{i}")
    return round(rng.gauss({"R": 0.0, "A": 0.5, "B": 1.0}[agent], 1.0), 6)


def coin(agent, seed, i):
    return random.Random(f"{agent}|{seed}|{i}").random() < {"R": 0.3, "A": 0.4, "B": 0.5}[agent]


# ---------------------------------------------------------------- the table

def family_groups():
    return [g for g in conditions.load_table()["groups"] if g["comparison"] == "family"]


def test_the_family_evidence_is_labelled_by_what_was_generated_and_evaluated():
    groups = family_groups()
    assert groups and all(g["source"] == "ademp2d" for g in groups)
    assert {(g["outcome"], g["method"], g["family_size"], g["alpha"], g["resamples"]) for g in groups} == \
        {("continuous", "percentile-bonferroni", 3, 0.05, 2000)}
    assert {g["missing"] for g in groups} == {False, True}


def test_no_group_claims_a_binary_family():
    assert not [g for g in family_groups() if g["outcome"] == "binary"]


def test_the_table_is_derived_from_the_reruns_of_0_5_5():
    assert conditions.SOURCES == {
        "ademp1": "ademp-final-7fbd15a.json", "ademp2a": "ademp2a-final-5ce30b6.json",
        "ademp2b": "ademp2b-final-5ce30b6.json", "ademp2c": "ademp2c-final-5ce30b6.json",
        "ademp2d": "ademp2d-final-5ce30b6.json", "ademp3": "ademp3-final-5ce30b6.json"}
    assert conditions.load_table()["sources"] == conditions.SOURCES


@pytest.mark.parametrize("change", [{"outcome": "binary"}, {"method": "t-bonferroni"}, {"family_size": 2},
                                    {"family_size": 4}, {"alpha": 0.01}, {"resamples": 10000}],
                         ids=lambda c: f"{list(c)[0]} {list(c.values())[0]}")
def test_a_family_query_matches_only_the_evidence_it_states(change):
    table = conditions.load_table()
    exact = dict(FAMILY_EVIDENCE, clusters="equal", missing=False)
    assert conditions.lookup(table, 100, **exact)["evidence"]              # the evidence exists and is found ...
    other = conditions.lookup(table, 100, **{**exact, **change})
    assert other["state"] == "outside" and other["evidence"] == []         # ... and nothing else matches it


# ---------------------------------------------------------------- the external probe: both families

@pytest.mark.parametrize("kind,values,outcome,method", [("flag", coin, "binary", "percentile-bonferroni"),
                                                        ("grade", noisy, "continuous", "t-bonferroni")],
                         ids=["a binary family", "a continuous family"])
def test_neither_a_binary_nor_a_continuous_family_is_within_tested_conditions(kind, values, outcome, method):
    """Before: a binary family of two contrasts at 100 seeds was 'within', on evidence generated for jointly
    normal differences; a continuous family asked for the percentile evidence while it reported a t interval."""
    engine, rows = three_agents(kind, 100, values)
    result = confirmed_compare(rows, engine, {"primary": "y", "compare": ["R", "A", "B"]}, ["R", "A", "B"])
    assert len(result["primary"]) == 2
    for c in result["primary"]:
        tested = c["tested"]
        assert tested["state"] == "outside", tested
        assert tested["conditions"]["comparison"] == "family"
        assert (tested["conditions"]["outcome"], tested["conditions"]["method"]) == (outcome, method)
        assert (tested["conditions"]["family_size"], tested["conditions"]["alpha"], tested["conditions"]["resamples"]) \
            == (2, 0.05, 2000)
        assert "no family of primary comparisons is within the tested conditions" in tested["reason"]
        assert c["ci"] is None and c["favours"] is None


def test_the_reason_names_the_family_evidence_from_the_table():
    engine, rows = three_agents("grade", 100, noisy)
    c = confirmed_compare(rows, engine, {"primary": "y", "compare": ["R", "A", "B"]}, ["R", "A", "B"])["primary"][0]
    assert "continuous, percentile-bonferroni, a family of 3, alpha 0.05, 2000 resamples (ademp2d)" in c["tested"]["reason"]


def test_a_single_primary_contrast_is_looked_up_as_before():
    engine, rows = three_agents("grade", 100, noisy)
    result = confirmed_compare(rows, engine, {"primary": "y", "compare": ["R", "A", "B"], "primary_contrasts": ["A"]},
                           ["R", "A", "B"])
    (c,) = result["primary"]
    assert c["tested"]["state"] == "within" and c["tested"]["conditions"]["comparison"] == "agents"
    assert "family_size" not in c["tested"]["conditions"] and c["ci"] is not None


# ---------------------------------------------------------------- sentences from the table (S10)

def two_agents(seeds, kind="grade"):
    engine = ref.engine(kind, better="lower")
    a = {s: [noisy("R", s, i) for i in range(4)] for s in range(seeds)}
    b = {s: [noisy("B", s, i) for i in range(4)] for s in range(seeds)}
    return engine, ref.rows(b, a, names=("B", "R"))


def test_ten_seeds_and_a_continuous_outcome_give_one_consistent_statement():
    """Before: the comparison was 'within' (the t interval is tested from 10 seeds) while the general note said
    'no comparison was found adequate below 30 seeds in the tests'."""
    engine, rows = two_agents(10)
    result = confirmed_compare(rows, engine, {"primary": "y", "compare": ["R", "B"]}, ["R", "B"])
    (c,) = result["primary"]
    assert c["tested"]["state"] == "within" and "from 10 seeds" in c["tested"]["reason"]
    notes = result["operating_conditions"]
    assert not [n for n in notes if "below 30 seeds" in n or "30 seeds" in n]
    assert any("continuous outcome, t interval" in n and "from 10 seeds" in n for n in notes), notes


def test_the_sentence_is_the_tables_not_a_typed_number(monkeypatch):
    """The same data against a table that says 100: the sentence says 100."""
    table = copy.deepcopy(conditions.load_table())
    for g in table["groups"]:
        if g["comparison"] == "agents" and g["outcome"] == "continuous" and g["method"] == "t":
            g["tested_from"] = 100
            g["by_seeds"] = {s: s == "100" for s in g["by_seeds"]}
    monkeypatch.setattr(conditions, "load_table", lambda: table)
    engine, rows = two_agents(10)
    result = confirmed_compare(rows, engine, {"primary": "y", "compare": ["R", "B"]}, ["R", "B"])
    assert result["primary"][0]["tested"]["state"] == "inadequate"
    assert any("continuous outcome, t interval" in n and "found inadequate" in n for n in result["operating_conditions"])
    assert not [n for n in result["operating_conditions"] if "from 10 seeds" in n]


@pytest.mark.parametrize("seeds", [10, 12, 29, 30, 100])
def test_no_sentence_contradicts_its_comparison(seeds):
    engine, rows = two_agents(seeds)
    result = confirmed_compare(rows, engine, {"primary": "y", "compare": ["R", "B"]}, ["R", "B"])
    (c,) = result["primary"]
    stated = [n for n in result["operating_conditions"] if "continuous outcome, t interval" in n]
    assert len(stated) == 1 and c["tested"]["reason"] in stated[0]


def test_the_general_notes_keep_what_does_not_come_from_a_threshold():
    engine, rows = two_agents(12)
    rows[0]["ok"] = False
    notes = stats.operating_conditions(rows, engine, "y", ["R", "B"], rare=["y"])
    assert any("1 worlds incomplete" in n for n in notes) and any("declared rare: y" in n for n in notes)
    assert not [n for n in notes if "30 seeds" in n]
