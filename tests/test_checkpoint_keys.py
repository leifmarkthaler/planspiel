"""Checkpoint branches: decision keys are opaque. A scenario's actor
may spell its keys with the intervention spec's separators ('|', '=', '%'): the bound keys round-trip exactly
through the spec, the original and every pair are kept; a request that still cannot be encoded is withheld alone,
with its reason, before either side - never raising after the originals ran."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from service_stand_in import ServiceRunner, triage  # noqa: E402
from test_checkpoint_correction import _experiment_run  # noqa: E402

from planspiel import experiment as x  # noqa: E402
from planspiel.scenarios import intervention, triage_desk  # noqa: E402

LABELS = ["desk", "desk|west", "desk=west", "desk%7Cwest", "a b", "a>1", "a@1", "a!1", "a-ß"]


@pytest.fixture
def desk_as(tmp_path, monkeypatch):
    made = []

    def make(label):
        import uuid
        name = f"desk_{uuid.uuid4().hex}"                     # a new module per case (sys.modules caches by name)
        src = Path(triage_desk.__file__).read_text().replace("from .. import ", "from planspiel import ")
        assert "triage:desk/" in src
        (tmp_path / f"{name}.py").write_text(src.replace("triage:desk/", f"triage:{label}/"))
        made.append(name)
        return name
    monkeypatch.syspath_prepend(str(tmp_path))
    return make


@pytest.mark.parametrize("rule", ["first", "all"])
@pytest.mark.parametrize("label", LABELS)
def test_any_key_spelling_round_trips_and_the_experiment_is_kept(desk_as, tmp_path, label, rule):
    e = triage(8, scenario=desk_as(label), interventions={"of_agents": ["all_urgent"], "depths": [0.25, 0.75],
                                                           "decider": rule, "actions": [{"category": "urgent"}]})
    r = ServiceRunner(e)
    out = tmp_path / "out"
    out.mkdir()
    s = _experiment_run(r, out)
    rows = [json.loads(line) for line in (out / "runs.jsonl").read_text().splitlines()]
    assert any(row["method"] == "original" and row["ok"] for row in rows)
    branches = [row for row in rows if row["method"] == "checkpoint_branch"]
    assert len(branches) == 2 and all(b["ok"] for b in branches), [b["incomplete"] for b in branches]
    assert s["branching"]["withheld"] == []
    for b in branches:
        spec = intervention(b["spec"])
        assert spec["deciders"] == b["placement"]["targets"]                # exactly the bound keys, decoded
        assert all(label in key for key in spec["deciders"])


def test_a_request_that_cannot_be_encoded_is_withheld_alone(desk_as, tmp_path, monkeypatch):
    real = x.intervention_spec

    def refuse(agent, k, targets, action):
        if any(key.endswith("/p2") for key in ([targets] if isinstance(targets, str) else targets)):
            raise ValueError("this key cannot be encoded (a test's refusal)")
        return real(agent, k, targets, action)
    monkeypatch.setattr(x, "intervention_spec", refuse)
    e = triage(8, interventions={"of_agents": ["all_urgent"], "depths": [0.25, 0.75], "decider": "first",
                                 "actions": [{"category": "urgent"}]})
    r = ServiceRunner(e)
    out = tmp_path / "out"
    out.mkdir()
    s = _experiment_run(r, out)
    rows = [json.loads(line) for line in (out / "runs.jsonl").read_text().splitlines()]
    assert any(row["method"] == "original" and row["ok"] for row in rows)
    (w,) = s["branching"]["withheld"]
    assert w["depths"] == [0.25] and "cannot be encoded" in w["reason"] and "triage:desk/p2" in w["reason"]
    branches = [row for row in rows if row["method"] == "checkpoint_branch"]
    assert len(branches) == 1 and branches[0]["ok"]                        # the other request ran
    placed = next(c for c in s["checks"] if c["check"].startswith("E2 every requested branch was placed"))
    assert placed["status"] == "failed"
