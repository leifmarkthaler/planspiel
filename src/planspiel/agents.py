"""
Agents' answers and their provenance - what a decision record keeps of who
decided. No Gleitzeit import: the workflow's tasks call these.

    parse_action(text)                  a model's answer -> an action dict (not repaired)
    model_provenance(reply, prompt)     which model answered, with which settings
    scripted_provenance(policy)         a scripted policy
"""
import hashlib
import json
import re
from typing import Any, Dict


def _sha(text: str) -> str:
    return "sha256:" + hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def parse_action(text: str, declared: bool = False) -> Any:
    """The first JSON object in a model's answer. Nothing is guessed.

    declared (the scenario has ACTIONS): the object as it is - the kernel
    checks its form (actions.check) and records what is wrong; no object:
    the text itself, recorded as "not an object".
    Not declared (the first scenarios' shape): reduced to action and hours;
    no object, or not an action, gives {"action": None}."""
    try:
        found = re.search(r"\{.*\}", text or "", re.S)
        action = json.loads(found.group(0)) if found else None
    except ValueError:
        action = None
    if declared:
        return action if isinstance(action, dict) else (text or "")
    if not isinstance(action, dict):
        return {"action": None}
    return {k: v for k, v in action.items() if k in ("action", "hours")}


def model_provenance(reply: Any, prompt: str, provider: str = "ollama") -> Dict[str, Any]:
    """The 0.5.4 decision form's summary of a Gleitzeit model task's result (no current decision path calls it -
    decisions are bound by planspiel.provenance from Gleitzeit's record): the model, its digest, the options sent,
    the model's default parameters, its details, the prompt's and the answer's hashes. No copy of the answer."""
    reply = reply if isinstance(reply, dict) else {"response": str(reply)}
    text = reply.get("response") or ""
    return {
        "agent": "model",
        "provider": provider,
        "model": reply.get("model"),
        "model_digest": reply.get("model_digest"),
        "options": reply.get("options"),
        "model_parameters": reply.get("model_parameters"),
        "model_details": reply.get("model_details"),
        "prompt_hash": _sha(prompt),
        "answer_hash": _sha(text),
        # no copy of the answer, truncated or not: decisions keep Gleitzeit's record and its hashes
        "tokens": {"prompt": reply.get("prompt_eval_count"), "answer": reply.get("eval_count")},
    }


def scripted_provenance(policy: str) -> Dict[str, Any]:
    return {"agent": "scripted", "policy": policy}
