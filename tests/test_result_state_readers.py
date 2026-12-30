"""The report and Studio print what the state shows, with the state and its reasons beside it - by one shared
reading, so that the two cannot differ. A summary written before states existed is shown as recorded and said
to be."""
import copy

import pytest

from planspiel import stats
from planspiel.studio import plots
from test_result_state_comparisons import axis, flag_rows, one, passed, primary, rows_for


@pytest.fixture(scope="module")
def many():
    return rows_for(range(300))


def report(res, stratum=0):
    return "\n".join(stats.lines(res["strata"][stratum], {"primary": "revision", "_digest": "sha256:abc"}))


# ------------------------------------------------------------------------------------------------ the report

def test_a_confirmatory_comparison_says_so_and_shows_its_interval_and_direction(many):
    res = axis(many, passed(many))
    text, c = report(res), primary(res)
    assert "confirmatory: a prespecified primary contrast, within tested conditions" in text
    assert f"[{round(c['ci'][0], 4) + 0.0}, {round(c['ci'][1], 4) + 0.0}]" in text
    assert "| intervention=low_exposure |" in text                    # the Favours column


def test_a_descriptive_comparison_shows_the_estimate_only_and_why(many):
    text = report(axis(many))
    assert "- (estimate only)" in text
    assert "descriptive only: computed without the checks of an experiment" in text
    assert "confirmatory:" not in text


def test_an_exploratory_interval_is_marked(many):
    text = report(axis(many, exploratory_intervals=True))
    assert "(exploratory)" in text and "exploratory: computed without the checks of an experiment" in text


def test_every_reason_has_its_sentence():
    for code in ("not_primary", "no_checks", "invalid_checks", "check_failed", "check_not_executed", "family_scope_not_stated",
                 "stratum_missing", "known_inadequate", "outside_tested_conditions", "family_not_validated",
                 "outcome_missing", "execution_missing", "population_mismatch", "conditional_on_reaching",
                 "estimate_unavailable", "interval_unavailable"):
        text = stats.reason_text({"code": code, "checks": ["e1_playback"], "subjects": 3, "worlds": 2, "strata": 1,
                                  "role": "other"})
        assert text and code not in text, code


def test_the_reasons_name_their_checks_and_counts():
    assert stats.reason_text({"code": "check_failed", "checks": ["e1_playback", "e6_verified"]}) == \
        "a check in scope failed (e1_playback, e6_verified)"
    assert stats.reason_text({"code": "outcome_missing", "subjects": 3}) == \
        "3 matched subjects have a missing outcome - the estimate is over complete cases"
    assert stats.reason_text({"code": "execution_missing", "worlds": 1}) == "1 world not complete under both sides"


def test_the_sensitivity_direction_is_a_sentence_not_a_conclusion():
    engine, rows = flag_rows(a_missing=True)
    res = stats.compare(rows, engine, {"primary": "f"}, ["B", "A"], checks=passed(rows))
    text = "\n".join(stats.lines(res, {"primary": "f", "_digest": "sha256:abc"}))
    assert ("sensitivity: the direction (B better) holds over every completion of the missing values in this "
            "sample - not a significance statement, no interval") in text
    row = next(line for line in text.splitlines() if line.startswith("| A - B | f |"))
    assert row.split("|")[8].strip() == ""                              # the Favours column stays empty


def test_a_state_decided_under_an_unknown_rule_is_shown_as_recorded(many):
    res = axis(many, passed(many))
    primary(res)["state"]["rule"] = "result-state/9"
    text = report(res)
    assert "decided under a rule this version does not know (result-state/9): shown as recorded" in text


# ------------------------------------------------------------ summaries written before states existed

def legacy(c):
    """A comparison as 0.5.4 saved it: no state, the computed interval kept beside the reported one."""
    old = copy.deepcopy(c)
    old.pop("state")
    old.pop("interval_available")
    old["interval_computed"] = [-0.06, -0.03]
    return old


def test_a_saved_comparison_without_a_state_is_shown_as_recorded_and_said_to_be(many):
    res = axis(many, passed(many))
    st = res["strata"][0]
    st["primary"] = [legacy(primary(res))]
    text = "\n".join(stats.lines(st, {"primary": "revision", "_digest": "sha256:abc"}))
    assert stats.LEGACY_NOTE in text
    assert "written before result states existed" in stats.LEGACY_NOTE
    assert "confirmatory:" not in text and "descriptive only:" not in text
    assert "| intervention=low_exposure |" in text                     # its recorded direction, as recorded


def test_a_saved_withheld_interval_is_still_not_printed(many):
    res = axis(many)
    st = res["strata"][0]
    old = legacy(primary(res))
    st["primary"] = [old]
    text = "\n".join(stats.lines(st, {"primary": "revision", "_digest": "sha256:abc"}))
    assert "- (estimate only)" in text and "-0.06" not in text


def test_a_summary_of_this_version_has_no_legacy_note(many):
    assert stats.LEGACY_NOTE not in report(axis(many, passed(many)))


# -------------------------------------------------------------------------------------------------- Studio

def test_studio_reads_the_same_interval_cell_as_the_report(many):
    for res in (axis(many), axis(many, passed(many)), axis(many, exploratory_intervals=True)):
        c = primary(res)
        assert plots.interval_text(c) == stats.interval_cell(c)
    assert plots.interval_text(primary(axis(many))) == "- (estimate only)"


def test_studio_gives_each_comparison_its_state_first(many):
    kind, text = plots.notes(primary(axis(many, passed(many))))[0]
    assert kind == "state-confirmatory" and text.startswith("confirmatory:")
    kind, text = plots.notes(primary(axis(many)))[0]
    assert kind == "state-descriptive" and text == stats.state_note(primary(axis(many)))


def test_studio_and_the_report_give_the_same_sensitivity_sentence():
    engine, rows = flag_rows(a_missing=True)
    c = one(engine, rows)
    assert ("info", stats.sensitivity_note(c)) in plots.notes(c)


def test_studio_draws_no_line_for_an_interval_that_is_not_shown(many):
    fig = plots.forest([primary(axis(many))])
    assert fig["rows"][0]["line"] is None and fig["rows"][0]["favours"] is None
    drawn = plots.forest([primary(axis(many, passed(many)))])
    assert drawn["rows"][0]["line"] is not None


def test_studio_shows_a_saved_comparison_without_a_state_as_recorded(many):
    old = legacy(primary(axis(many, passed(many))))
    kinds = [k for k, _ in plots.notes(old)]
    assert not [k for k in kinds if k.startswith("state-")]
    assert plots.interval_text(old).startswith("[")
