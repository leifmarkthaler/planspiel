"""A test scenario (not packaged): one or two reviewers of the same role give simultaneous independent votes per
subject - one reviewer for an even seed, two for an odd one. The pending keys per role therefore depend on the seed
(MAX_PENDING: reviewers x subjects) - the two-reviewer fixture for seed-dependent capacity and the
execution bound."""
import sys

from planspiel import core

SCENARIO = {"name": "audit_team", "version": "1"}
ROLES = {"reviewer": {"doc": "votes"}}
WORLD = {"patients": {"type": "int", "default": 1, "min": 1, "max": 5}}
ACTIONS = {"reviewer": {"choice": {"enum": ["a", "b"]}}}
POLICIES = {"reviewer": {"first": lambda o: {"choice": "a"}}}
METRICS = {"votes": {"kind": "count", "better": "higher"}}


def initial_state(seed, patients=1):
    s = core.new_state(seed, dict(SCENARIO), 10)
    s["reviewers"] = 1 + seed % 2
    for i in range(patients):
        pid = f"s{i + 1}"
        s["patients"][pid] = {"id": pid, "votes": {}}
        for j in range(s["reviewers"]):
            core.schedule(s, 0, "vote", priority=j, key=f"reviewer:r{j}/{pid}")
    return core.first_moment(s, sys.modules[__name__])


def MAX_PENDING(state):
    return {"reviewer": state["reviewers"] * len(state["patients"])}


def handle(s, event):
    return event["key"]


def observe(s, key):
    return core.who(key)


def observations(s):
    return {k: observe(s, k) for k in s["pending"]}


def validate(state, key, action):
    return action, None


def apply(state, actions):
    for k, v in actions.items():
        w = core.who(k)
        state["patients"][w["subject"]]["votes"][w["actor"]] = (v or {}).get("choice")


def finished(s):
    return all(len(p["votes"]) == s["reviewers"] for p in s["patients"].values())


def outcome(state, sid):
    return {"votes": len(state["patients"][sid]["votes"])}


def prompt(observation, role=None):
    return "Give one vote as a JSON object with choice a or b."


def redundant(world):
    return False
