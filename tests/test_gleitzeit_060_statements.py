"""What Planspiel says and does about submissions with the floor at Gleitzeit 0.6.0 (cleanup of text and code that
existed because of Gleitzeit 0.5.8 and 0.5.9; owner go-ahead of 25 December 2026).

Gleitzeit 0.6.0 (published wheel, gleitzeit/client/mixins/retry.py:18-19 and 145-147; docs/CLIENT_GUIDE.md:84-91):
a write is sent at most once; when its outcome is unknown the client raises gleitzeit.client.OutcomeUnknownError
(public: gleitzeit/client/__init__.py, __all__).

- that error is recognised by its class, not by a class name;
- every other failure of a submission is reported as before, with the same words but one: nothing says any more
  that the run may exist more than once;
- the plan's note says what holds now and names no Gleitzeit version below the floor.
"""
import asyncio
import os
import re
import sys

import pytest

from gleitzeit.client import OutcomeUnknownError

from planspiel import branch
from planspiel.experiment import DUPLICATE_SUBMISSION_NOTE

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference"))
import tree_under_test  # noqa: E402  the package under test: src/planspiel, or the installed distribution
TAIL = " - Gleitzeit may have created the run; it is not sent again: check Gleitzeit before resubmitting"


def gleitzeits(reason="no answer within the timeout"):
    return OutcomeUnknownError("POST", "/workflows", "http://127.0.0.1:9", reason)


# ---------------------------------------------------------------- recognised by the class


def test_gleitzeits_own_error_is_named_as_gleitzeits():
    cause = gleitzeits()
    e = branch.SubmissionOutcomeUnknown("submitting w", cause)
    assert str(e) == f"outcome unknown - submitting w (Gleitzeit: OutcomeUnknownError: {cause}){TAIL}"
    assert e.cause is cause


def test_a_subclass_of_gleitzeits_error_is_gleitzeits_too():
    class Later(OutcomeUnknownError):
        pass
    assert "(Gleitzeit: Later: " in str(branch.SubmissionOutcomeUnknown("w", Later("POST", "/x", "http://h", "r")))


def test_another_class_of_the_same_name_is_not_gleitzeits():
    Foreign = type("OutcomeUnknownError", (Exception,), {})
    text = str(branch.SubmissionOutcomeUnknown("submitting w", Foreign("someone else's")))
    assert text == f"outcome unknown - submitting w (OutcomeUnknownError: someone else's){TAIL}"


# ---------------------------------------------------------------- every other failure, as before


@pytest.mark.parametrize("cause", [asyncio.TimeoutError("the answer did not come"), ConnectionResetError("reset"),
                                   ValueError("not JSON"), RuntimeError("anything")], ids=lambda c: type(c).__name__)
def test_every_other_failure_is_an_unknown_outcome_in_the_same_words(cause):
    async def failing():
        raise cause
    with pytest.raises(branch.SubmissionOutcomeUnknown) as got:
        asyncio.run(branch._send("submitting w", failing()))
    assert str(got.value) == f"outcome unknown - submitting w ({type(cause).__name__}: {cause}){TAIL}"
    assert got.value.cause is cause and got.value.__cause__ is cause


def test_nothing_says_the_run_may_exist_more_than_once():
    for cause in (gleitzeits(), asyncio.TimeoutError("late")):
        text = str(branch.SubmissionOutcomeUnknown("w", cause))
        assert "more than once" not in text and "may have created the run" in text


def test_a_base_exception_is_not_turned_into_an_unknown_outcome():
    async def stopped():
        raise KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        asyncio.run(branch._send("w", stopped()))


# ---------------------------------------------------------------- the plan's note and the texts


def test_the_plans_note_says_what_holds_with_gleitzeit_0_6_0():
    note = DUPLICATE_SUBMISSION_NOTE
    assert note.startswith("intended execution: ")              # the Studio page reads "These numbers are the ..."
    assert "at most once" in note and "unknown outcome" in note
    assert "0.5.8" not in note and "run twice" not in note and "F18" not in note


def test_no_source_text_gives_gleitzeit_0_5_8_as_a_reason():
    hits = []
    base = tree_under_test.package_dir().parent
    for path in tree_under_test.python_files((".py", ".html")):   # code and templates; never an empty walk
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"Gleitzeit 0\.5\.8|0\.5\.8's", line):
                hits.append(f"{path.relative_to(base).as_posix()}:{n}")
    assert hits == []
    assert any(p.suffix == ".html" for p in tree_under_test.python_files((".py", ".html")))


def test_the_studio_guide_describes_the_floor_and_not_gleitzeit_0_5_8():
    # CORRECTED after the first run: the guide wraps its lines, so the text is compared with whitespace folded
    text = " ".join(open(os.path.join(ROOT, "docs", "studio.md"), encoding="utf-8").read().split())
    assert "Gleitzeit 0.5.8" not in text and "recognised by name" not in text
    assert "at most once" in text and "outcome unknown - check Gleitzeit before resubmitting" in text
