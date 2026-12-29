"""Decision provenance (0.5.5). Every decision a record names carries its actor, role, moment,
kind, the digest of the observation the actor saw and the applied action. A model decision binds Gleitzeit's
decision id, its actual task and producer, the prompt and form hashes and the answer's original and derived hashes
and transformations - all from Gleitzeit's record, no copy of the answer; a scripted decision its policy; a forced
one the supplied action. The engine step recomputes each observation and rebuilds each model prompt from the
pre-step state before it draws. A binding check tells a verified binding from a mismatch and from an unavailable
source; transformations are counted per model, rejected answers included. Decisions here are assembled by
Gleitzeit's own decision record (contract 2), so their shape is Gleitzeit's."""
import copy
import hashlib
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
from gleitzeit.core import decision_record  # noqa: E402  (tests only: the shape of a real decision)

from planspiel import core, identity, workflow  # noqa: E402
from planspiel.scenarios import load, pending_items  # noqa: E402

TWIN = "twin_roles"


def pv():
    """planspiel.provenance - imported when a test runs (absent before the change: that test fails)."""
    import importlib
    return importlib.import_module("planspiel.provenance")
EXP = identity.compatibility()


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def items_of(state, scenario=TWIN):
    engine = load(scenario)        # as the moment's due task gives them: each item with its decision moment
    return {i["actor"]: {**i, "decision": state["decisions"] + 1}
            for i in pending_items(engine, {k: engine.observe(state, k) for k in state["pending"]}, state)}


def request_of(item, scenario=TWIN):
    return workflow.prompt.fn(item, scenario, expected=EXP)


def decision(item, run="run-1", task="task-L", original='{"choice": "a"}', derived=None, accepted=True,
             transformations=(), identity_="ollama:choice-a", scenario=TWIN, valid=True):
    derived = original if derived is None else derived
    prompt = request_of(item, scenario)
    return decision_record.assemble_v2(
        run, task,
        {"target": {"provider": "ollama", "model": identity_.split(":", 1)[1], "identity": identity_},
         "options": {}, "schema": {"type": "object"}},
        {"response": derived, "completion": {"reported_model": "m-reported", "response_id": "resp-1",
                                             "transformations": list(transformations)},
         "visible": {"state": "present", "sha256": sha(original), "chars": len(original)}},
        {"accepted": accepted, "value": {"choice": "a"} if accepted else None, "stage": None if accepted else "syntax",
         "reason": None if accepted else "no object", "readings": {"strict-v1": "a", "other": "a"}, "agree": True},
        {"valid": valid}, prompt, "strict-v1")


def start():
    return workflow.admit.fn(1, TWIN, {"subjects": 1}, expected=EXP)


# ---------------------------------------------------------------- what each kind records


def test_a_model_decision_binds_its_task_producer_and_gleitzeits_hashes():
    s = start()
    item = items_of(s["state"])["left:desk/s1"]
    d = decision(item, original='<think>a thought</think>{"choice": "a"}', derived='{"choice": "a"}',
                 transformations=["removed_thoughts"])
    out = workflow.bind.fn(item, d, None, expected=EXP)
    p = out["provenance"]
    assert (p["actor"], p["role"], p["moment"], p["kind"]) == ("left:desk/s1", "left", 1, "model")
    assert p["observation_sha256"] == core.digest(item["observation"])
    assert p["decision_id"] == "run-1/task-L" and p["task"] == "task-L"
    assert p["model"]["identity"] == "ollama:choice-a" and p["model"]["reported_model"] == "m-reported"
    assert p["model"]["response_id"] == "resp-1"
    assert p["prompt_sha256"] == d["hashes"]["prompt_sha256"] == sha(request_of(item))     # Gleitzeit's, as recorded
    assert p["form_sha256"] == d["hashes"]["schema_sha256"]
    assert p["proposal"] == {"choice": "a"} and p["status"] == "accepted" and p["reader"] == "strict-v1"
    assert p["readings"] == {"strict-v1": "a", "other": "a"} and p["readers_agree"] is True
    assert p["answer"]["original_sha256"] == sha('<think>a thought</think>{"choice": "a"}')
    assert p["answer"]["derived_sha256"] == sha('{"choice": "a"}') and p["answer"]["transformed"] is True
    assert p["answer"]["transformations"] == ["removed_thoughts"]
    assert "a thought" not in json.dumps(p)                                                # no copy of the answer
    assert p["identity"] == "ollama:choice-a"                                              # the earlier keys stay


def test_a_rejected_decision_keeps_its_evidence_and_marks_a_transformation():
    s = start()
    item = items_of(s["state"])["left:desk/s1"]
    d = decision(item, original='<think>x</think>{"choice": "c"}', derived='{"choice": "c"}', accepted=False,
                 transformations=["removed_thoughts"])
    p = workflow.bind.fn(item, d, None, expected=EXP)["provenance"]
    assert p["status"] == "rejected" and p["proposal"] is None and p["rejection"]["stage"] == "syntax"
    assert p["answer"]["transformed"] is True


def test_a_scripted_and_a_forced_decision():
    s = start()
    item = items_of(s["state"])["left:desk/s1"]
    out = workflow.decide.fn({**item, "agent": "first"}, TWIN, expected=EXP)
    p = out["provenance"]
    assert (p["kind"], p["policy"], p["moment"], p["role"]) == ("scripted", "first", 1, "left")
    assert p["observation_sha256"] == core.digest(item["observation"]) and p["agent"] == "scripted"
    forced = workflow.decide.fn({**item, "agent": 'do:{"choice": "b"}'}, TWIN, expected=EXP)
    f = forced["provenance"]
    assert f["kind"] == "forced" and f["action"] == {"choice": "b"} and forced["action"] == {"choice": "b"}
    assert "policy" not in f or f["policy"] is None


# ---------------------------------------------------------------- the engine step checks before it draws


def both_bound(s, tasks=("task-L", "task-R"), originals=None):
    items = items_of(s["state"])
    out = []
    for (actor, item), task in zip(sorted(items.items()), tasks):
        out.append(workflow.bind.fn(item, decision(item, task=task), None, expected=EXP))
    return out


def test_the_step_records_the_applied_action_and_what_it_checked():
    s = start()
    nxt = workflow.advance.fn(s, [both_bound(s)], expected=EXP)
    for actor, p in nxt["record"]["agents"].items():
        assert p["applied_action"] == nxt["record"]["applied_actions"][actor]
        assert p["checked"] == {"observation": "recomputed from the pre-step state",
                                "prompt": "rebuilt from the pre-step state: equal to Gleitzeit's prompt hash"}


def test_a_wrong_observation_digest_is_refused_before_the_step(monkeypatch):
    s = start()
    bound = both_bound(s)
    bound[0]["provenance"]["observation_sha256"] = "sha256:" + "0" * 64
    calls = []
    real = core.step
    monkeypatch.setattr(core, "step", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    with pytest.raises(ValueError, match="Planspiel provenance refusal: left:desk/s1.*observation"):
        workflow.advance.fn(s, [bound], expected=EXP)
    assert calls == []


def test_a_prompt_that_the_state_does_not_rebuild_is_refused_before_the_step():
    s = start()
    bound = both_bound(s)
    bound[1]["provenance"]["prompt_sha256"] = sha("another prompt")
    # since S6 the record's own disagreement (Gleitzeit's prompt hash against the provenance's) is refused first
    with pytest.raises(ValueError, match="Planspiel (provenance|adjudication) refusal.*right:desk/s1.*prompt"):
        workflow.advance.fn(s, [bound], expected=EXP)


def test_a_decision_without_a_prompt_hash_is_refused_before_the_step():
    """Before S6: committed and marked unavailable. Since S6 a model record without its prompt hash is refused before
    the kernel - the step is not taken on evidence the engine task cannot bind."""
    s = start()
    bound = both_bound(s)
    bound[0]["provenance"]["prompt_sha256"] = None
    with pytest.raises(ValueError, match="Planspiel adjudication refusal.*left:desk/s1.*prompt hash"):
        workflow.advance.fn(s, [bound], expected=EXP)


# ---------------------------------------------------------------- the binding: identical content, swapped tasks
# (on real records from the workflow's own task functions - tests/provenance_runs.py; superseded: hand-built run
# data without a start record or applied actions, which the binding check now reports as unavailable)

TWIN_ANSWERS = {"left": '{"choice": "a"}', "right": '{"choice": "a"}'}


def twin_world(cast, subjects=1, moments_per_run=90):
    import provenance_runs as pr
    runs, records = pr.simulate(TWIN, cast, TWIN_ANSWERS, world={"subjects": subjects},
                                moments_per_run=moments_per_run)
    return pr.as_sources(runs), records


def test_identical_content_is_verified_by_its_actual_task():
    sources, records = twin_world({"left": "ollama:choice-a", "right": "ollama:choice-a"})
    found = pv().binding_problems(sources, records)
    assert found == {("left:desk/s1", 1): "verified", ("right:desk/s1", 1): "verified"}


def test_swapped_tasks_with_identical_content_are_detected():
    sources, records = twin_world({"left": "ollama:choice-a", "right": "ollama:choice-a"})
    records = copy.deepcopy(records)
    a, b = records[0]["agents"]["left:desk/s1"], records[0]["agents"]["right:desk/s1"]
    assert a["prompt_sha256"] == b["prompt_sha256"] and a["answer"] == b["answer"]      # byte-identical content
    a["decision_id"], b["decision_id"] = b["decision_id"], a["decision_id"]
    a["task"], b["task"] = b["task"], a["task"]
    found = pv().binding_problems(sources, records)
    assert all(v.startswith("mismatch") for v in found.values()), found


def test_swapped_producers_are_detected():
    sources, records = twin_world({"left": "ollama:choice-a", "right": "openai:hosted/choice-a"})
    records = copy.deepcopy(records)
    a, b = records[0]["agents"]["left:desk/s1"], records[0]["agents"]["right:desk/s1"]
    a["model"], b["model"] = b["model"], a["model"]
    found = pv().binding_problems(sources, records)
    assert all(v.startswith("mismatch") and "model differs" in v for v in found.values()), found


def test_an_unavailable_source_is_not_verified_evidence():
    _, records = twin_world({"left": "ollama:choice-a", "right": "ollama:choice-a"})
    found = pv().binding_problems({}, records)
    assert all(v.startswith("unavailable") for v in found.values()), found


def test_a_reused_decision_is_checked_against_its_own_run():
    sources, records = twin_world({"left": "ollama:choice-a", "right": "ollama:choice-a"})
    assert set(pv().binding_problems({**sources, "replay-1": ({}, {})}, records).values()) == {"verified"}
    assert all(v.startswith("unavailable") for v in pv().binding_problems({"replay-1": ({}, {})},
                                                                           records).values())


def test_scripted_and_forced_decisions_are_not_bound_to_a_model_task():
    s = start()
    items = items_of(s["state"])
    agents = {a: workflow.decide.fn({**i, "agent": "first"}, TWIN, expected=EXP)["provenance"] for a, i in items.items()}
    found = pv().binding_problems({}, [{"decision": 1, "agents": agents}])
    assert set(found.values()) == {"scripted: no model task"}


# ---------------------------------------------------------------- transformations, per model


def test_transformations_are_counted_per_model_rejections_included():
    s = start()
    items = items_of(s["state"])
    left, right = items["left:desk/s1"], items["right:desk/s1"]
    rec = {"decision": 1, "agents": {
        "left:desk/s1": workflow.bind.fn(left, decision(left, original="<think>x</think>{}", derived="{}",
                                                        transformations=["removed_thoughts"]), None,
                                         expected=EXP)["provenance"],
        "right:desk/s1": workflow.bind.fn(right, decision(right, original="<think>y</think>{}", derived="{}",
                                                          accepted=False, transformations=["removed_thoughts"],
                                                          identity_="openai:hosted/choice-a"), None,
                                          expected=EXP)["provenance"]}}
    counts = pv().transformations_by_model([rec])
    assert counts == {"ollama:choice-a": {"decisions": 1, "transformed": 1, "rejected": 0, "rejected_transformed": 0},
                      "openai:hosted/choice-a": {"decisions": 1, "transformed": 1, "rejected": 1,
                                                 "rejected_transformed": 1}}


# ---------------------------------------------------------------- no truncated copy


@pytest.mark.parametrize("n", [1999, 2000, 2001])
def test_lengths_around_the_old_boundary_keep_gleitzeits_utf8_hashes(n):
    s = start()
    item = items_of(s["state"])["left:desk/s1"]
    body = '{"choice": "a"}'
    filler = ("éü中" * 1000)[:n - len(body) - len("<think></think>")]
    original = "<think>" + filler + "</think>" + body
    assert len(original) == n and len(original.encode("utf-8")) > n                     # multibyte, combining
    p = workflow.bind.fn(item, decision(item, original=original, derived=body, transformations=["removed_thoughts"]),
                         None, expected=EXP)["provenance"]
    assert p["answer"]["original_sha256"] == sha(original) and p["answer"]["original_chars"] == n
    assert filler[:20] not in json.dumps(p, ensure_ascii=False)


def test_the_legacy_helper_keeps_no_truncated_copy():
    from planspiel.agents import model_provenance
    p = model_provenance({"response": "x" * 3000, "model": "m"}, "the prompt")
    assert "answer" not in p and "x" * 100 not in json.dumps(p)


# ---------------------------------------------------------------- read_back: a caller's assertion, an exact bool


@pytest.mark.parametrize("value", ["false", "true", 1, 0, None, [True]], ids=repr)
def test_read_back_is_an_exact_bool_before_any_conversion(value):
    from planspiel import branch
    s = start()
    with pytest.raises(identity.ProducerRefused, match="read_back"):
        branch.source_from({"admit": s}, s["state"], "run-1", read_back=value)
    assert branch.source_from({"admit": s}, s["state"], "run-1", read_back=False)["read_back"] is False
    assert branch.source_from({"admit": s}, s["state"], "run-1", read_back=True)["read_back"] is True


def test_a_continuation_run_counts_its_tasks_from_its_own_start():
    """A continuation's loop counts iterations from its own start: its first moment's tasks are #1, the record's
    moment is the world's (here 2) - the binding check takes the run's start decision into account."""
    sources, records = twin_world({"left": "ollama:choice-a", "right": "ollama:choice-a"}, subjects=2,
                                  moments_per_run=1)
    assert len(sources) == 2 and [r["decision"] for r in records] == [1, 2]
    assert set(pv().binding_problems(sources, records).values()) == {"verified"}
