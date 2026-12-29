"""S6 · complete current evidence before a client continues a model world.
The first moment of a current model world, collected with all its evidence: each client continues it (a sentinel
stands in for the continuation's submission). A record that relabels its model decision as scripted or forced - with
or without the model's own task - or lacks its adjudication fields, or carries an incoherent stage, applied or invalid
actions for keys that were not due, or a bound result without its task in the supplied list, must stop both clients
before the continuation. A decision's kind is read from the collected instances at its due position, not from the
record's label. Fixtures: real Gleitzeit decision records (tests/provenance_runs.decide_model) through the packaged
bind and advance tasks; one field changed per case (an injected fault)."""
import asyncio
import copy
import os
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from provenance_runs import decide_model  # noqa: E402

import gleitzeit as gz  # noqa: E402
from planspiel import branch, names, workflow  # noqa: E402
from planspiel.experiment import Experiment, Runner, world_of  # noqa: E402
from planspiel.identity import compatibility  # noqa: E402

SC, SEL, ROLE, WID = "illness_x", "ollama:six", "patient", "parent"
EXP = Experiment.model_validate(dict(name="current", scenario=SC, agents=[SEL], seeds=[3], max_runs=2, max_moments=1,
                                     worlds={"patients": [1], "spacing_min": [30]}))
(CFG,) = EXP.world_configs()
TOKEN = compatibility()


def initial(mode):
    p = workflow.admit.fn(3, SC, world_of(CFG), expected=TOKEN)
    items = workflow.due.fn(p, ROLE, SEL, expected=TOKEN)
    (item,) = items
    key = item["actor"]
    task, bound = f"{names.decision(ROLE)}#1[0]", f"{names.bind(ROLE)}#1[0]"
    d = decide_model(WID, "d1", item, SC, SEL, '{"action":"wait"}')
    val = workflow.bind.fn(item, d, expected=TOKEN)
    step = workflow.advance.fn(copy.deepcopy(p), [[copy.deepcopy(val)]], expected=TOKEN, roles=[ROLE])
    assert not step["done"]
    record = step["record"]
    ag = record["agents"][key]
    if mode == "relabelled scripted":
        ag["kind"] = "scripted"
    elif mode == "relabelled forced":
        ag["kind"] = "forced"
    elif mode == "no adjudication fields":
        del ag["adjudication_input"], ag["reason"]
    elif mode == "a domain stage on a success":
        ag["reason"]["stage"] = "domain"
    elif mode == "a null reason":
        ag["reason"] = None
    elif mode == "an applied key not due":
        record["applied_actions"]["nobody"] = None
    elif mode == "an invalid reason for a key not due":
        record["invalid_actions"]["nobody"] = {"category": "unknown"}
    data = {"admit": p, f"{names.due(ROLE, False)}#1": items, task: d, bound: val, "advance#1": step,
            "course": copy.deepcopy(step)}
    ids = {k: f"aux{n}" for n, k in enumerate(data)}
    ids[task] = "d1"
    if mode == "relabelled scripted, no model task":
        ag["kind"] = "scripted"
        data["course"] = copy.deepcopy(step)
        del data[task], ids[task]
    if mode == "a bound result without its task":
        del ids[bound]
    tasks = {k: {"task_id": v, "name": k, "status": "completed"} for k, v in ids.items()}
    return gz.Run(WID, "completed_with_skips", tasks, data)


def client_continues(mode, client):
    parent = initial(mode)
    seen = []

    def sentinel(*a, **k):
        seen.append("continuation")
        raise RuntimeError("sentinel: the continuation would be submitted")

    async def get(wid, with_ids=False):
        return (parent.results, {k: t["task_id"] for k, t in parent.tasks.items()}) if with_ids else parent.results
    if client == "direct":
        run = SimpleNamespace(workflow_id=WID, tasks=parent.tasks, status=parent.status, errors={},
                              result=parent.results["course"])
        with patch.object(branch, "task_results", get), patch.object(workflow.encounter, "run", return_value=run), \
                patch.object(branch.encounter_from, "run", sentinel):
            with pytest.raises((ValueError, RuntimeError)):
                workflow.run_world(3, SEL, world=world_of(CFG), scenario=SC, max_runs=2, max_moments=1)
    else:
        runner = Runner(EXP)

        async def submit(fn, *a, **k):
            if fn is runner.encounter:
                return parent, 0.1
            sentinel()
        runner._submit = submit
        asyncio.run(runner.world(CFG, SEL))
    return bool(seen)


STOP = ["relabelled scripted", "relabelled forced", "relabelled scripted, no model task", "no adjudication fields",
        "a domain stage on a success", "a null reason", "an applied key not due", "an invalid reason for a key not due",
        "a bound result without its task"]


@pytest.mark.parametrize("client", ["direct", "experiment"])
def test_complete_current_evidence_continues(client):
    assert client_continues("complete", client)


@pytest.mark.parametrize("client", ["direct", "experiment"])
@pytest.mark.parametrize("mode", STOP)
def test_incomplete_or_relabelled_current_evidence_stops_before_the_continuation(mode, client):
    assert not client_continues(mode, client), mode
