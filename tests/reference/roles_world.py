"""
A test scenario (not packaged): roles named as a test needs and the three decision-key shapes. Each subject is
asked once per role, one role after the other, in the roles' given order; every role has the same declared form
(a choice "a" or "b") and two scripted policies. For names and keys in the decision body - nothing clinical.

    build(module_name, roles, shape, together=False, simultaneous=False) -> module
        shape: "bare" (one role only), "actor" (role:actor), "subject" (role:actor/subject)
        together: every role of a subject is asked at the same moment (two maps, one advance)
        simultaneous: every subject is asked at the first moment - one actor ("desk") with several subjects gives
            several pending keys per role at once
    MAX_PENDING(state): the most pending decision keys per role at any moment - 1 (one subject at a time), or the
    number of subjects when simultaneous (planspiel.capacity).

Fixed variants are separate modules (roles_world_*.py) so that Gleitzeit's workers can import them by name.
"""
import sys
import types
from typing import Dict, List, Optional

from planspiel import core

SHAPES = ("bare", "actor", "subject")


def build(name: str, roles: List[str], shape: str = "subject", module: Optional[types.ModuleType] = None,
          together: bool = False, simultaneous: bool = False):
    if shape not in SHAPES:
        raise ValueError(f"shape {shape!r} - one of {SHAPES}")
    if shape == "bare" and len(roles) != 1:
        raise ValueError("a bare key names no role: one role only")
    m = module or types.ModuleType(name)
    roles = list(roles)

    def key(role: str, i: int) -> str:
        sid = f"s{i}"
        return {"bare": sid, "actor": f"{role}:{sid}", "subject": f"{role}:desk/{sid}"}[shape]

    def parse(k: str):
        w = core.who(k, m)
        return w["role"], (w["subject"] or w["actor"])

    def initial_state(seed: int, subjects: int = 2) -> Dict:
        sc = dict(m.SCENARIO)
        state = core.new_state(seed, sc, 10 * (subjects + 1) * len(roles) + 10)
        for i in range(1, subjects + 1):
            state["patients"][f"s{i}"] = {"id": f"s{i}", "choices": {r: None for r in roles}}
            for j, role in enumerate(roles):
                at = (0 if simultaneous else 10 * (i - 1)) if together else 10 * ((i - 1) * len(roles) + j)
                core.schedule(state, at, "ask", priority=j, key=key(role, i))
        return core.first_moment(state, m)

    def validate(state, k, action):
        return action, None

    def apply(state, actions):
        for k in sorted(actions):
            role, sid = parse(k)
            state["patients"][sid]["choices"][role] = (actions[k] or {}).get("choice", "none")

    def handle(state, event):
        return event["key"]

    def observe(state, k):
        role, sid = parse(k)
        return {"role": role, "subject": sid, "asked": sum(v is not None for v in state["patients"][sid]["choices"].values())}

    def observations(state):
        return {k: observe(state, k) for k in state["pending"]}

    def finished(state):
        return all(v is not None for p in state["patients"].values() for v in p["choices"].values())

    def outcome(state, sid):
        return {"chose_a": sum(v == "a" for v in state["patients"][sid]["choices"].values())}

    def prompt(observation, role=None):
        return (f"You decide as {observation['role']} for subject {observation['subject']}. "
                'Answer with one JSON object: {"choice": "a"} or {"choice": "b"}.')

    m.__name__ = name
    m.SCENARIO = {"name": name, "version": "1"}
    m.WORLD = {"subjects": {"type": "int", "default": 2, "min": 1, "max": 6}}
    m.METRICS = {"chose_a": {"kind": "count", "better": "higher"}}
    if shape != "bare" or roles != ["patient"]:
        m.ROLES = {r: {"doc": f"role {r}"} for r in roles}
    m.ACTIONS = {r: {"choice": {"enum": ["a", "b"]}} for r in roles}
    m.POLICIES = ({r: {"first": (lambda o: {"choice": "a"}), "second": (lambda o: {"choice": "b"})} for r in roles}
                  if hasattr(m, "ROLES") else {"first": (lambda o: {"choice": "a"}), "second": (lambda o: {"choice": "b"})})
    for f in (initial_state, validate, apply, handle, observe, observations, finished, outcome, prompt):
        setattr(m, f.__name__, f)
    m.redundant = lambda world: False
    m.MAX_PENDING = lambda state: {r: (len(state["patients"]) if simultaneous else 1) for r in roles}
    sys.modules[name] = m
    return m
