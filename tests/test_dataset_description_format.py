"""The dataset description (manifest.json): no aggregate word for coupling, a format version, readers that
refuse what they do not know.

Format 2 said `coupling.status: "established"` when the scenario's oracle passed on every exported world. That
oracle is checked world by world and compares no two worlds. Format 3 has no aggregate status: the four
statements are what the description says. The package's readers refuse a format they do not support, by name,
and read a format-2 "established" as within-world correctness only - never as correspondence between worlds."""
import copy

import pytest

from planspiel import dataset

PASSED = [{"world_id": "a", "oracle": "passed"}, {"world_id": "b", "oracle": "passed"}]


class WithOracle:
    __name__ = "with_oracle"

    @staticmethod
    def oracle(*a, **k):
        return []


class NoOracle:
    __name__ = "no_oracle"


# ---------------------------------------------------------------------------------------- a new description

def test_the_format_is_three_and_the_readers_support_two_and_three():
    assert dataset.SCHEMA_VERSION == 3 and dataset.SUPPORTED_SCHEMAS == (2, 3)


def test_a_new_description_has_no_aggregate_status():
    c = dataset.coupling(WithOracle, PASSED)
    assert "status" not in c
    assert c["statements"] == {"within_world": "verified", "subject_identifiers": "not_compared",
                               "baseline_state": "not_verified", "disturbances": "not_stated"}
    assert "established" not in repr(c).lower()
    assert "world by world" in c["note"] and "compares no two worlds" in c["note"]


@pytest.mark.parametrize("engine, summaries, why", [
    (WithOracle, [{"world_id": "a", "oracle": "failed"}], "the oracle failed"),
    (WithOracle, [{"world_id": "a", "oracle": None}], "the oracle did not run"),
    (NoOracle, PASSED, "no closed-form oracle"),
    (WithOracle, [], "no world"),
])
def test_within_world_is_not_verified_without_a_passed_oracle_on_every_world(engine, summaries, why):
    c = dataset.coupling(engine, summaries)
    assert c["statements"]["within_world"] == "not_verified" and "status" not in c, why
    assert c["within_world_reason"]


def test_the_counts_and_the_experiments_check_stay_beside_the_statements():
    e7 = {"check": "E7 scenario oracle", "status": "passed", "n": 2, "passed": 2}
    c = dataset.coupling(WithOracle, PASSED, e7)
    assert c["experiment_e7"]["status"] == "passed" and c["oracle_ran"] == 2 and c["oracle_failed"] == []
    assert c["worlds"] == 2


# ------------------------------------------------------------------------------------------------ reading

def description(version, coupling):
    return {"schema_version": version, "coupling": coupling}


NEW = description(3, dataset.coupling(WithOracle, PASSED))
OLD_ESTABLISHED = description(2, {"status": "established", "by": "the scenario's closed-form oracle - passed for "
                                                                 "every exported world (2)", "experiment_e7": None})
OLD_NOT = description(2, {"status": "not established", "oracle_ran": 1, "oracle_failed": ["a"], "worlds": 2})
OLD_ASSUMED = description(2, {"status": "assumed", "note": "no closed-form oracle"})


def test_a_new_description_is_read_as_its_statements():
    got = dataset.read_coupling(NEW)
    assert got == {"format": 3, "legacy": False, "within_world": "verified", "subject_identifiers": "not_compared",
                   "baseline_state": "not_verified", "disturbances": "not_stated"}


def test_an_old_established_is_within_world_correctness_and_nothing_about_two_worlds():
    got = dataset.read_coupling(OLD_ESTABLISHED)
    assert got["format"] == 2 and got["legacy"] is True
    assert got["within_world"] == "verified"
    assert got["subject_identifiers"] == "not_compared" and got["baseline_state"] == "not_verified"
    assert got["disturbances"] == "not_stated"
    assert "status" not in got and "established" not in repr({k: v for k, v in got.items() if k != "note"})
    assert "within-world correctness only" in got["note"] and "never as correspondence between worlds" in got["note"]


@pytest.mark.parametrize("old", [OLD_NOT, OLD_ASSUMED])
def test_an_old_description_that_was_not_established_is_not_verified(old):
    got = dataset.read_coupling(old)
    assert got["legacy"] is True and got["within_world"] == "not_verified"


def test_an_old_description_that_carried_the_interim_statements_is_still_read_by_its_status():
    """An interim state of 0.5.5 wrote format 2 with both `status` and `statements`."""
    interim = copy.deepcopy(OLD_ESTABLISHED)
    interim["coupling"]["statements"] = {"within_world": "verified", "subject_identifiers": "not_compared",
                                         "baseline_state": "not_verified", "disturbances": "not_stated", "note": "x"}
    assert dataset.read_coupling(interim)["within_world"] == "verified"


@pytest.mark.parametrize("version", [1, 4, 99, "3", None, 3.0, True])
def test_an_unsupported_format_is_refused_by_name(version):
    with pytest.raises(dataset.UnsupportedDescription) as e:
        dataset.read_coupling(description(version, NEW["coupling"]))
    assert "formats 2 and 3" in str(e.value) and repr(version) in str(e.value)


def test_a_description_without_a_format_is_refused():
    with pytest.raises(dataset.UnsupportedDescription):
        dataset.read_coupling({"coupling": NEW["coupling"]})


@pytest.mark.parametrize("bad", [
    description(3, {"status": "established"}),                               # format 3 has no status to read
    description(3, {"statements": {"within_world": "established"}}),
    description(3, {"statements": {"within_world": "verified"}}),            # the other statements are missing
    description(2, {"status": "certainly"}),
    description(2, {}),
    description(3, None),
])
def test_a_description_that_does_not_say_what_its_format_says_is_refused(bad):
    with pytest.raises(ValueError):
        dataset.read_coupling(bad)


def test_the_exported_description_is_of_the_new_format_and_readable():
    """Through the export itself: tests/test_dataset.py's run, read back with the package's reader."""
    import test_dataset as t
    keyed = [t.record_world(t.ref, s, a) for s in range(2) for a in ("treat_none", "treat_all")]
    _, m = t.run_export(t.ref, keyed)
    assert m["schema_version"] == 3 and "status" not in m["coupling"]
    assert dataset.read_coupling(m)["within_world"] == "verified"


# ------------------------------------------------------------------- the live check and the documentation

def test_the_live_check_reads_the_new_format_and_refuses_others():
    import os
    text = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "live", "check_dataset.py")).read()
    assert '["coupling"]["status"]' not in text
    assert "unsupported description format" in text and '["statements"]["within_world"]' in text


def test_the_tutorial_does_not_call_coupling_established():
    import os
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    for name in ("docs/tutorial-scenarios.md", "docs/api.md", "docs/statistical-foundations.md"):
        text = open(os.path.join(root, name), encoding="utf-8").read()
        for line in text.splitlines():
            if "coupling" in line.lower():
                assert '"established"' not in line or "format 2" in line or "format-2" in line, (name, line[:120])
