"""
A test scenario (not packaged) for adjudication (0.5.5 S6) - adjudication_flat: the same, its form without a
conditional field (model agents refuse conditional fields, Q13), for runs with model agents. - nothing clinical. One actor (the desk "clerk") serves
several subjects at once: the keys clerk:desk/s1, clerk:desk/s2, ... are due together at every moment, so one actor
has several subjects. Each subject has a budget of steps; at each moment the clerk proposes for each subject:

    {"move": "go" | "stop", "steps": 1..3 (optional, default 1, only with go), "rejected": bool (optional)}

- "stop" is an intentional stop: the subject is finished by the agent's choice.
- "steps" omitted: the default 1 is applied (validate fills it in).
- "rejected" is an ordinary field of this form - an action may legally carry it; it is recorded, never read as a
  marker.
- domain rule: more steps than the subject has left is invalid (stage domain) - the consequence: the subject waits.
- absent action (null - a rejected model answer, or nothing): the documented consequence is that the subject waits;
  the reason "no action".
A subject is asked again while it has steps left and has not stopped. Hidden: each subject's "luck" (never observed).
Private: each subject's "note" (observed only by its own key).
"""
import sys
from typing import Dict

from planspiel import core

NAME = "adjudication_flat"
ABSENT = {"move": "wait"}                     # the documented consequence of no action: the subject waits


def key(i: int) -> str:
    return f"clerk:desk/s{i}"


def initial_state(seed: int, subjects: int = 2, budget: int = 3) -> Dict:
    state = core.new_state(seed, dict(SCENARIO), 100)
    for i in range(1, subjects + 1):
        state["patients"][f"s{i}"] = {"id": f"s{i}", "left": budget, "moved": 0, "waits": 0, "stopped": False,
                                      "marked": 0, "note": f"private-{i}", "hidden": {"luck": i % 2}}
        core.schedule(state, 0, "ask", key=key(i))
    return core.first_moment(state, sys.modules[NAME])


def _subject(state, k):
    return state["patients"][core.who(k, sys.modules[NAME])["subject"]]


def validate(state, k, action):
    p = _subject(state, k)
    if action is None:
        return dict(ABSENT), {"category": "unparseable", "reason": "no action"}
    if action.get("move") == "stop":
        return {"move": "stop"}, None
    steps = action.get("steps", 1)                      # the default, applied here
    out = {"move": "go", "steps": steps, **({"rejected": action["rejected"]} if "rejected" in action else {})}
    if steps > p["left"]:
        return dict(ABSENT), {"category": "domain", "reason": f"{steps} steps, {p['left']} left"}
    return out, None


def apply(state, actions):
    for k in sorted(actions):
        p, a = _subject(state, k), actions[k] or ABSENT
        if a["move"] == "stop":
            p["stopped"] = True
        elif a["move"] == "go":
            p["left"] -= a["steps"]
            p["moved"] += a["steps"]
            p["marked"] += bool(a.get("rejected"))
        else:
            p["waits"] += 1
        if not p["stopped"] and p["left"] > 0:
            core.schedule(state, state["clock"] + 10, "ask", key=k)


def handle(state, event):
    return event["key"]


def observe(state, k):
    p = _subject(state, k)
    return {"subject": p["id"], "left": p["left"], "moved": p["moved"], "waits": p["waits"], "note": p["note"]}


def observations(state):
    return {k: observe(state, k) for k in state["pending"]}


def finished(state):
    if all(p["stopped"] or p["left"] <= 0 for p in state["patients"].values()):
        return "every subject stopped or used its steps"
    return False


def outcome(state, sid):
    p = state["patients"][sid]
    return {"moved": p["moved"], "stopped": p["stopped"]}


def prompt(observation, role=None):
    return (f"You are the desk clerk for subject {observation['subject']} ({observation['note']}): "
            f"{observation['left']} steps left, {observation['moved']} moved, {observation['waits']} waits.")


SCENARIO = {"name": NAME, "version": "1"}
WORLD = {"subjects": {"type": "int", "default": 2, "min": 1, "max": 4},
         "budget": {"type": "int", "default": 3, "min": 1, "max": 6}}
METRICS = {"moved": {"kind": "count", "better": "higher"}}
ROLES = {"clerk": {"doc": "the desk clerk - one actor for every subject"}}
ACTIONS = {"clerk": {"move": {"enum": ["go", "stop"]},
                     "steps": {"type": "int", "min": 1, "max": 3, "optional": True},
                     "rejected": {"type": "bool", "optional": True}}}
POLICIES = {"clerk": {"step": (lambda o: {"move": "go"}), "halt": (lambda o: {"move": "stop"})}}
MAX_PENDING = lambda state: {"clerk": len(state["patients"])}       # noqa: E731
redundant = lambda world: False                                     # noqa: E731
