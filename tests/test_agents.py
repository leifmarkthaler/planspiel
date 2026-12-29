"""P0.5: what a decision record keeps of the agent that decided."""

import pytest

from planspiel.agents import model_provenance, parse_action, scripted_provenance


@pytest.mark.parametrize("text, action", [
    ('{"action": "order_scan_2"}', {"action": "order_scan_2"}),
    ('Sure. {"action": "wait", "hours": 4, "why": "observe"}', {"action": "wait", "hours": 4}),
    ("order a scan", {"action": None}),                       # no JSON: not guessed
    ('{"action": ', {"action": None}),
    ('["order_scan_2"]', {"action": None}),
    ("", {"action": None}),
])
def test_an_answer_is_read_not_repaired(text, action):
    assert parse_action(text) == action


def test_model_provenance_names_model_settings_and_hashes():
    reply = {"response": '{"action": "order_labs"}', "model": "qwen3.5:4b", "model_digest": "7f32",
             "options": {"temperature": 0, "seed": 1}, "model_parameters": {"temperature": 1, "top_k": 20},
             "model_details": {"family": "qwen3_5"}, "prompt_eval_count": 372, "eval_count": 9}
    p = model_provenance(reply, "the prompt")
    assert p["agent"] == "model" and p["model"] == "qwen3.5:4b" and p["model_digest"] == "7f32"
    assert p["options"] == {"temperature": 0, "seed": 1} and p["model_parameters"]["temperature"] == 1
    assert p["prompt_hash"] == model_provenance(reply, "the prompt")["prompt_hash"]
    assert p["prompt_hash"] != model_provenance(reply, "another prompt")["prompt_hash"]
    # 0.5.5: the helper keeps no copy of the answer - its hash only
    assert "answer" not in p and p["tokens"] == {"prompt": 372, "answer": 9}


def test_scripted_provenance():
    assert scripted_provenance("scan_now") == {"agent": "scripted", "policy": "scan_now"}
