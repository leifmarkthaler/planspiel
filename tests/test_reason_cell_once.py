"""The report's notes cell and Studio's notes name a comparison's relation to the tested conditions once: the
state line gives it as the reason with the condition after it, and no separate note repeats it. Both readers
take the two notes from planspiel.stats, so they cannot differ."""
import pytest

from planspiel import stats
from planspiel.studio import plots
from test_result_state_comparisons import axis, passed, primary, rows_for


def cells(res):
    """The notes cell of every comparison row of the report."""
    rows = [line for line in stats.lines(res["strata"][0], {"primary": "revision", "_digest": "sha256:abc"})
            if line.startswith("| ") and " - " in line.split("|")[1]]
    assert rows
    return [row.rstrip("|").rsplit("|", 1)[-1] for row in rows]


@pytest.fixture(scope="module")
def few():
    rows = rows_for(range(3))
    return axis(rows, passed(rows))


def test_outside_the_tested_conditions_is_said_once_with_its_condition(few):
    c = primary(few)
    assert c["tested"]["state"] == "outside"
    assert "outside_tested_conditions" in [r["code"] for r in c["state"]["reasons"]]
    for cell in cells(few):
        assert cell.count("outside the tested conditions") == 1, cell
    assert any(f"outside the tested conditions: {c['tested']['reason']}" in cell for cell in cells(few))


def test_a_comparison_within_the_tested_conditions_keeps_its_line():
    rows = rows_for(range(300))
    res = axis(rows, passed(rows))
    c = primary(res)
    assert c["tested"]["state"] == "within"
    text = "\n".join(cells(res))
    assert f"within empirically tested conditions: {c['tested']['reason']}" in text


def test_without_a_state_the_label_is_still_printed(few):
    """A comparison saved before states existed has no state line, so the label stays with its condition."""
    import copy
    res = copy.deepcopy(few)
    for group in ("primary", "exploratory"):
        for c in res["strata"][0].get(group, []):
            c.pop("state", None)
    text = "\n".join(cells(res))
    assert "outside the tested conditions: " in text


def test_studio_says_it_once_too_and_in_the_reports_words(few):
    c = primary(few)
    texts = [text for _, text in plots.notes(c)]
    assert " | ".join(texts).count("outside the tested conditions") == 1, texts
    assert f"outside the tested conditions: {c['tested']['reason']}" in texts[0]
    row = "\n".join(cells(few))
    assert all(text in row for text in texts if not text.startswith("CAUTION"))


def test_the_separate_note_is_given_by_one_function_for_both_readers(few):
    c = primary(few)
    assert stats.tested_note(c) is None                              # said in the state line
    rows = rows_for(range(300))
    within = primary(axis(rows, passed(rows)))
    assert stats.tested_note(within) == f"within empirically tested conditions: {within['tested']['reason']}"
    legacy = {k: v for k, v in c.items() if k != "state"}
    assert stats.tested_note(legacy) == f"outside the tested conditions: {c['tested']['reason']}"
    assert stats.tested_note({"difference": 1.0}) is None            # nothing recorded about tested conditions
