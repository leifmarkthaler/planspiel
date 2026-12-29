"""S7 · the expected run inventory. The verifier's completeness rests on an inventory
that does not come from the evidence under test: the experiment's plan (worlds, casts, seeds, pairs) and the client's
submission record, written and flushed at submission time - every run's place (world, method, entry, parent, k,
checkpoint, cast, submitted K) before its id exists. Independent of what is read back, not of the client: a trust
limit the report states. Fixtures: the stand-in service on the packaged task functions."""
import asyncio
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from service_stand_in import ServiceRunner, causal  # noqa: E402

from planspiel import verify  # noqa: E402
from planspiel.experiment import intervention_jobs  # noqa: E402


class Recording(ServiceRunner):
    """The stand-in service, submissions noted as the real _submit notes them."""
    async def _submit(self, fn, *args, keys=None, source=None):
        seq, submitted, collected = self._recorded(getattr(fn, "name", None) or "workflow")
        run, wall = await super()._submit(fn, *args, keys=keys, source=source)
        submitted(run.workflow_id)
        collected(run.workflow_id, run.status)
        return run, wall


def recorded(tmp_path, cap=1):
    exp = causal(cap, max_runs=8)
    ledger = tmp_path / "submissions.jsonl"
    r = Recording(exp)
    r.submissions = str(ledger)
    (cfg,) = exp.world_configs()
    o = asyncio.run(r.world(cfg, exp.agents[0]))
    (j,) = intervention_jobs([o], exp.interventions, [])
    br, full = asyncio.run(r.pair(j))
    lines = [json.loads(x) for x in ledger.read_text().splitlines()]
    return exp, r, o, br, full, lines


def test_every_submission_notes_its_place_before_its_id(tmp_path):
    exp, r, o, br, full, lines = recorded(tmp_path)
    sub = [x for x in lines if x["event"] == "submitting"]
    assert len(sub) == len(r.sent) and all("place" in x for x in sub)
    places = [x["place"] for x in sub]
    assert {p["method"] for p in places} == {"original", "checkpoint_branch", "full_rerun"}
    for p in places:
        assert isinstance(p["K"], int) and p["world"] and p["entry"] in ("initial", "continuation", "branch")
    first = [p for p in places if p["method"] == "original"]
    assert first[0]["entry"] == "initial" and first[0]["parent"] is None
    assert all(p["parent"] for p in first[1:])                    # continuations name the run they continue
    b = [p for p in places if p["method"] == "checkpoint_branch"][0]
    assert b["entry"] == "branch" and b["parent"] in o["runs"] and isinstance(b["k"], int) and b["checkpoint"]
    assert [p for p in places if p["method"] == "full_rerun"][0]["entry"] == "initial"


def test_the_inventory_from_plan_and_record(tmp_path):
    exp, r, o, br, full, lines = recorded(tmp_path)
    inv = verify.expected_inventory(exp, lines, originals=[o])
    assert inv["source"] == "plan+submission record" and not inv["problems"]
    worlds = {w["world"]: w for w in inv["worlds"]}
    assert worlds[o["id"]]["runs"] == [x["run"] for x in worlds[o["id"]]["chain"]] == o["runs"]
    assert worlds[br["id"]]["method"] == "checkpoint_branch" and worlds[br["id"]]["runs"] == br["runs"]
    assert worlds[full["id"]]["runs"] == full["runs"]
    for w in inv["worlds"]:
        for e in w["chain"]:
            assert e["K"] == r.submitted_k[e["run"]]


def test_a_planned_world_absent_from_the_record_and_a_surplus_one_are_named(tmp_path):
    exp, r, o, br, full, lines = recorded(tmp_path)
    kept = [x for x in lines if (x.get("place") or {}).get("method") != "full_rerun"]
    inv = verify.expected_inventory(exp, kept, originals=[o])
    assert any("full_rerun" in p and "not in the submission record" in p for p in inv["problems"])
    extra = lines + [{"event": "submitting", "seq": 99, "kind": "encounter",
                      "place": {**lines[0]["place"], "world": "elsewhere"}},
                     {"event": "submitted", "seq": 99, "workflow_id": "w99"}]
    inv = verify.expected_inventory(exp, extra, originals=[o])
    assert any("elsewhere" in p and "not in the plan" in p for p in inv["problems"])


def test_a_submission_without_its_id_is_an_unknown_outcome(tmp_path):
    exp, r, o, br, full, lines = recorded(tmp_path)
    last = max(x["seq"] for x in lines)
    cut = [x for x in lines if not (x["seq"] == last and x["event"] != "submitting")]
    inv = verify.expected_inventory(exp, cut)
    assert any("outcome unknown" in p for p in inv["problems"])


def test_an_inventory_rebuilt_from_the_records_is_not_proof_of_completeness():
    with pytest.raises(verify.InventoryRefused, match="not independent"):
        verify.check_inventory({"source": "records", "worlds": []})


# The inventory binds the plan - its digest, each original's planned
# capacity, and the pairs the plan asks for, placed on the verified original trajectories with their cut,
# alternative and action - and accounts for every receipt that carries a run id.

def plan_variant(change):
    import copy as _copy
    from service_stand_in import experiment
    spec = dict(scenario="causal_reference", agents=["treat_none"], seeds=[0], max_runs=8, max_moments=2,
                worlds={"patients": [4]},
                interventions={"of_agents": ["treat_none"], "depths": [0.5], "actions": [{"treat": True}],
                               "decider": "first"})
    spec = _copy.deepcopy(spec)
    change(spec)
    return experiment(**spec)


VARIANTS = {
    "no interventions": lambda s: s.pop("interventions"),
    "cut 0.25": lambda s: s["interventions"].update(depths=[0.25]),
    "opposite forced treatment": lambda s: s["interventions"].update(actions=[{"treat": False}]),
    "cap 1": lambda s: s.update(max_moments=1),
}


@pytest.mark.parametrize("name", sorted(VARIANTS))
def test_a_different_plan_with_the_same_runs_is_named(tmp_path, name):
    exp, r, o, br, full, lines = recorded(tmp_path, cap=2)
    honest = verify.expected_inventory(exp, lines, originals=[o])
    assert not honest["problems"] and honest["pairs_checked"], honest["problems"]
    other = verify.expected_inventory(plan_variant(VARIANTS[name]), lines, originals=[o])
    assert other["problems"], name
    assert other["plan_digest"] != honest["plan_digest"]


def test_pairs_the_plan_asks_for_but_the_record_lacks_are_named(tmp_path):
    exp, r, o, br, full, lines = recorded(tmp_path, cap=2)
    kept = [x for x in lines if (x.get("place") or {}).get("method") in (None, "original")]
    seqs = {x["seq"] for x in kept if x["event"] == "submitting"}
    kept = [x for x in kept if x["seq"] in seqs]
    inv = verify.expected_inventory(exp, kept, originals=[o])
    assert any("planned" in p and "checkpoint_branch" in p for p in inv["problems"]), inv["problems"]
    assert any("planned" in p and "full_rerun" in p for p in inv["problems"]), inv["problems"]


def test_without_the_verified_originals_the_pairs_are_not_checked(tmp_path):
    exp, r, o, br, full, lines = recorded(tmp_path, cap=2)
    inv = verify.expected_inventory(exp, lines)
    assert inv["pairs_checked"] is False


def test_a_submitted_id_without_intent_and_a_contradicting_collected_id_are_named(tmp_path):
    exp, r, o, br, full, lines = recorded(tmp_path, cap=2)
    surplus = lines + [{"event": "submitted", "seq": 99, "workflow_id": "elsewhere"}]
    inv = verify.expected_inventory(exp, surplus, originals=[o])
    assert any("elsewhere" in p and "no submission intent" in p for p in inv["problems"]), inv["problems"]
    seq = next(x["seq"] for x in lines if x["event"] == "collected")
    wrong = lines + [{"event": "collected", "seq": seq, "workflow_id": "another-run", "status": "completed"}]
    inv = verify.expected_inventory(exp, wrong, originals=[o])
    assert any("another-run" in p for p in inv["problems"]), inv["problems"]


def test_valid_interruption_and_interleaving_stay_clean(tmp_path):
    exp, r, o, br, full, lines = recorded(tmp_path, cap=2)
    last = max(x["seq"] for x in lines if x["event"] == "collected")
    interrupted = [x for x in lines if not (x["event"] == "collected" and x["seq"] == last)]
    inv = verify.expected_inventory(exp, interrupted, originals=[o])
    assert not inv["problems"], inv["problems"]                  # no collection receipt: an interruption, not a fault
    import random
    shuffled = lines[:]
    random.Random(3).shuffle(shuffled)                           # receipts written by concurrent jobs interleave
    inv2 = verify.expected_inventory(exp, shuffled, originals=[o])
    assert not inv2["problems"] and inv2["worlds"] == verify.expected_inventory(exp, lines, originals=[o])["worlds"]


def test_without_the_verified_originals_a_plan_with_pairs_is_not_accepted(tmp_path):
    exp, r, o, br, full, lines = recorded(tmp_path, cap=2)
    inv = verify.expected_inventory(exp, lines)
    assert any("not checked" in p for p in inv["problems"]), inv["problems"]       # fail closed, no positive claim
    none = plan_variant(VARIANTS["no interventions"])
    inv = verify.expected_inventory(none, lines)
    assert any("not a pair the plan asks for" in p for p in inv["problems"]), inv["problems"]


@pytest.mark.parametrize("field, value", [("parent", "unrelated"), ("k", 3), ("checkpoint", "sha256:00")])
def test_an_initial_entry_names_no_parent_cut_or_checkpoint(tmp_path, field, value):
    exp, r, o, br, full, lines = recorded(tmp_path, cap=2)
    lines[0]["place"][field] = value
    inv = verify.expected_inventory(exp, lines, originals=[o])
    assert any("initial" in p and field in p for p in inv["problems"]), inv["problems"]


def test_a_branch_checkpoint_other_than_the_originals_verified_state_is_named(tmp_path):
    exp, r, o, br, full, lines = recorded(tmp_path, cap=2)
    b = next(x for x in lines if (x.get("place") or {}).get("entry") == "branch")
    b["place"]["checkpoint"] = "sha256:" + "0" * 64
    inv = verify.expected_inventory(exp, lines, originals=[o])
    assert any("checkpoint" in p for p in inv["problems"]), inv["problems"]


def test_a_no_agent_plan_is_inventoried_as_the_runner_runs_it(tmp_path):
    """agents=[] runs every world with the runner's no-agent policy (agents_or_none); the planned
    originals are the same, and an empty submission record cannot verify the plan."""
    import os as _os
    import sys as _sys
    _sys.path.insert(0, _os.path.join(_os.path.dirname(__file__), "reference"))
    from service_stand_in import experiment
    exp = experiment(scenario="exposure_reference", seeds=[1, 2], worlds={"intervention": ["none", "low_exposure"]})
    assert exp.agents == []
    from planspiel import branch, experiment as x

    class Client:                    # the real _submit builds and sends the declarative graph; a stand-in answers
        n = 0

        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def submit_workflow(self, definition):
            assert definition["tasks"]
            Client.n += 1

            class R:
                workflow_id = f"wf-{Client.n}"
            return R()

        async def wait_for_workflow(self, wid, timeout=None):
            class S:
                status = "failed"
            return S()

        async def get_workflow_tasks(self, wid):
            return []
    import pytest as _pytest
    mp = _pytest.MonkeyPatch()
    mp.setattr(branch, "GleitzeitClient", Client)
    ledger = tmp_path / "submissions.jsonl"
    r = x.Runner(exp, None, str(ledger))
    try:
        rows = [asyncio.run(r.world(cfg, agent)) for cfg in exp.world_configs() for agent in exp.agents_or_none()]
    finally:
        mp.undo()
    lines = [json.loads(x) for x in ledger.read_text().splitlines()]
    inv = verify.expected_inventory(exp, lines, originals=rows)
    assert not inv["problems"] and len(inv["worlds"]) == 4, inv["problems"]
    empty = verify.expected_inventory(exp, [], originals=[])
    assert sum("planned, not in the submission record" in p for p in empty["problems"]) == 4
