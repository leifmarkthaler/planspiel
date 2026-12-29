"""The outcome table exports no interval that treats the subjects of a world as independent.

The seed is the independent unit: a flag's rate has the seed-level interval (`ci95_seeds`) and its counts. A
Wilson interval over all subjects of all seeds counted correlated subjects as separate observations; it is not
exported, not printed and not drawn.
"""
import spread_reference as ref
from planspiel import analysis

FLAG = ref.engine("flag", better="lower")


def two_correlated_worlds(subjects=1000):
    """Two seeds of 1,000 subjects each, perfectly correlated within the seed: all 1 in one, all 0 in the other."""
    return ref.rows({0: [True] * subjects, 1: [False] * subjects}, {0: [False] * subjects, 1: [False] * subjects})


def test_two_worlds_of_correlated_subjects_export_no_patient_level_interval():
    """Before: `wilson95` of 1,000 of 2,000 = [0.4781, 0.5219] beside a seed-level interval over two seeds."""
    table = analysis.outcomes(two_correlated_worlds(), FLAG)
    a = next(t for t in table if t["agent"] == "A")
    assert (a["true"], a["n"], a["rate"], a["seeds"]) == (1000, 2000, 0.5, 2)
    assert "wilson95" not in a
    for row in table:
        assert not [k for k in row if "wilson" in k.lower()], row


def test_the_seed_level_interval_and_the_counts_stay():
    table = analysis.outcomes(ref.rows({s: [True, False, s % 2 == 0] for s in range(12)},
                                       {s: [False, False, False] for s in range(12)}), FLAG)
    a = next(t for t in table if t["agent"] == "A")
    assert sorted(a) == ["agent", "better", "ci95_seeds", "kind", "metric", "n", "patients", "rate", "safety", "seeds",
                         "true", "unit"]
    low, high = a["ci95_seeds"]
    assert 0.0 <= low < a["rate"] < high <= 1.0


def test_the_report_prints_the_seed_interval_only():
    table = analysis.outcomes(two_correlated_worlds(50), FLAG)
    text = "\n".join(analysis.outcome_lines(table))
    assert "50/100 = 0.5" in text and "wilson" not in text.lower()
    assert "[0.4" not in text                                   # the interval that took 100 subjects as independent
