"""The analysis payload of a fixed regression set, against the payload saved from the listed builds.

`tests/reference/build_check.py` makes two analyses on worlds the kernel makes here (a continuous primary with
the cluster t interval and its percentile range; a binary primary with the percentile bootstrap) and writes
their payload: estimates, intervals, states and counts, without provenance. `tests/data/analysis_payload/` holds
that payload as the four builds listed on 26 December 2026 gave it, byte for byte.

On every build the numbers must be the saved numbers. On a listed build the whole payload - the states too - must
be the saved one; on a build that is not listed the states are exploratory at most and are not compared. This is
step (2) of adding a row to the table of numerical environments (docs/validation/README.md)."""
import json
import os
import subprocess
import sys

import pytest

from planspiel import identity, stats

pytestmark = pytest.mark.real_environment
HERE = os.path.dirname(os.path.abspath(__file__))
SAVED = os.path.join(HERE, "data", "analysis_payload")


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    out = tmp_path_factory.mktemp("payload")
    run = subprocess.run([sys.executable, os.path.join(HERE, "reference", "build_check.py"),
                          os.path.join(HERE, ".."), str(out), "this-build"], capture_output=True, text=True)
    assert run.returncode == 0, run.stdout[-2000:] + run.stderr[-2000:]
    return out


def load(folder, name):
    with open(os.path.join(str(folder), name), encoding="utf-8") as f:
        return json.load(f)


def test_the_numbers_are_the_saved_numbers_on_every_build(made):
    assert load(made, "numbers.json") == load(SAVED, "numbers.json")


def test_on_a_listed_build_the_whole_payload_is_the_saved_one(made):
    here = identity.environment()
    summary = load(made, "summary.json")
    if stats.environment_state([here], here)["status"] == "tested":
        assert load(made, "payload.json") == load(SAVED, "payload.json")
        assert summary["primary_A"]["state"] == summary["primary_B"]["state"] == "confirmatory"
    else:
        assert summary["status"] != "tested" and "confirmatory" not in summary["states"]


def test_the_reference_worlds_end_as_recorded_in_the_same_run(made):
    summary = load(made, "summary.json")
    assert summary["worlds_equal"] == summary["worlds"] == 700


def test_the_saved_payload_has_no_provenance_and_both_kinds_of_interval():
    saved = load(SAVED, "payload.json")
    text = json.dumps(saved)
    assert '"environment"' not in text and '"numpy"' not in text and '"scipy"' not in text
    methods = {c["inference"]["method"] for part in saved.values() for c in part["comparisons"]}
    assert any("cluster t" in m for m in methods) and any("percentile bootstrap" in m for m in methods)
    assert load(SAVED, "numbers.json")["A"]["comparisons"][0]["ci"] is not None
