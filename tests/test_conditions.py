"""The tested operating conditions (planspiel.conditions): the packaged table is
exactly what the archived ADEMP results give - it cannot claim more - and
lookup() returns the three reporting states."""
import os

from planspiel import conditions

DOCS = os.path.join(os.path.dirname(__file__), "..", "docs", "validation")


def test_the_packaged_table_is_derived_from_the_archived_results():
    assert conditions.load_table() == __import__("json").loads(__import__("json").dumps(conditions.derive(DOCS)))
    with open(os.path.join(DOCS, "conditions.md")) as f:
        assert f.read() == conditions.markdown(conditions.derive(DOCS))


def test_every_group_names_its_source_and_settings():
    t = conditions.load_table()
    assert len(t["groups"]) > 50 and all(g["source"] in conditions.SOURCES and g["settings"] for g in t["groups"])


def test_the_three_states():
    t = conditions.load_table()
    binary = dict(comparison="agents", outcome="binary", rare=False, clusters="equal",
                  estimand="patient_weighted", method="percentile")
    assert conditions.lookup(t, 30, **binary)["state"] == "within"
    assert conditions.lookup(t, 10, **binary)["state"] == "inadequate"
    assert conditions.lookup(t, 30, **{**binary, "rare": True})["state"] == "inadequate"     # rare: from 100
    assert conditions.lookup(t, 100, **{**binary, "rare": True})["state"] == "within"
    assert conditions.lookup(t, 30, **{**binary, "outcome": "time"})["state"] == "outside"   # never tested
    rejected = dict(comparison="intervention", mechanism="R", estimand="applied_recipient", method="percentile")
    assert conditions.lookup(t, 100, **rejected)["state"] == "inadequate"
    assert conditions.lookup(t, 1000, **rejected)["state"] == "outside"                       # beyond the tested


def test_missingness_names_the_mechanisms_outside():
    m = conditions.load_table()["missingness"]
    assert "subject_mnar_diff" in m["outside"] and m["source"] == "ademp2a"
