"""A submission whose outcome is not known (R2, 0.5.4).

Gleitzeit 0.5.8's client sends a request again after a timeout, a connection error or a server error, so a
failed submission may still have created a run, even more than once. Planspiel reports such a world as
"outcome unknown - check Gleitzeit before resubmitting", records it in the submission record, and never sends
it again itself. Gleitzeit 0.5.9 raises OutcomeUnknownError for it, which is recognised by name; 0.5.4 does
not depend on 0.5.9.

The client is a stand-in, patched where both 5df5f00 (the builder's client) and 0.5.4 (branch's) take it:
on 5df5f00 the world's reason was the bare error ('error: TimeoutError: ...'), with nothing about the
outcome."""
import asyncio
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

import gleitzeit.builder  # noqa: E402

from planspiel import branch  # noqa: E402
from planspiel.experiment import Experiment, Runner  # noqa: E402


class OutcomeUnknownError(Exception):
    """What Gleitzeit 0.5.9 raises - recognised by its name; 0.5.4 does not import 0.5.9."""


def stand_in(error):
    class Client:
        sent = []

        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *e):
            return False

        async def submit_workflow(self, definition):
            Client.sent.append(definition.get("name"))
            raise error
    return Client


@pytest.mark.parametrize("error", [asyncio.TimeoutError("the answer did not come"),
                                   ConnectionResetError("connection reset after sending"),
                                   OutcomeUnknownError("sent; Gleitzeit cannot say whether it was created")])
def test_a_failed_submission_is_an_unknown_outcome_never_sent_again(monkeypatch, tmp_path, error):
    Client = stand_in(error)
    monkeypatch.setattr(gleitzeit.builder, "_client", lambda *a, **k: Client())     # 5df5f00's path
    monkeypatch.setattr(branch, "GleitzeitClient", Client)                         # 0.5.4's path
    monkeypatch.setattr(branch, "API", "http://127.0.0.1:9")
    exp = Experiment.model_validate({"name": "u", "scenario": "spondylodiscitis", "seeds": [4], "agents": ["mri_now"]})
    try:
        r = Runner(exp, None, str(tmp_path / "submissions.jsonl"))
    except TypeError:                                                              # 5df5f00: no record
        r = Runner(exp, None)
    (cfg,) = exp.world_configs()
    row = asyncio.run(r.guarded(r.world(cfg, "mri_now"), "w", cfg, "mri_now", "original"))
    assert not row["ok"] and "outcome unknown" in row["incomplete"], row["incomplete"]
    assert "check Gleitzeit before resubmitting" in row["incomplete"]
    assert len(Client.sent) == 1                                                   # Planspiel sends it once
    if type(error).__name__ == "OutcomeUnknownError":
        assert "(Gleitzeit: OutcomeUnknownError" in row["incomplete"]


def test_the_record_keeps_it_unknown(monkeypatch, tmp_path):
    from planspiel.studio import remote
    Client = stand_in(asyncio.TimeoutError("no answer"))
    monkeypatch.setattr(branch, "GleitzeitClient", Client)
    exp = Experiment.model_validate({"name": "u", "scenario": "spondylodiscitis", "seeds": [4], "agents": ["mri_now"]})
    record = tmp_path / "submissions.jsonl"
    r = Runner(exp, None, str(record))
    (cfg,) = exp.world_configs()
    asyncio.run(r.guarded(r.world(cfg, "mri_now"), "w", cfg, "mri_now", "original"))
    events = [json.loads(line)["event"] for line in record.read_text().splitlines()]
    assert events == ["submitting", "outcome_unknown"]
    assert remote.submissions(str(record))["unknown"] == [1]                       # the supervisor reports it
