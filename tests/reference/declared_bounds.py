"""roles_world with one deciding role (one key per moment) whose MAX_PENDING is chosen by the seed - valid (1) or not
(True, 1.0, -1, 1.5, -3, "1", 1001): a scenario's own declarations are checked like a caller's"""
import sys

from roles_world import build

build(__name__, ["observer"], "subject", sys.modules[__name__])
DECLARED = {1: 1, 2: True, 3: 1.0, 4: -1, 5: 1.5, 6: -3, 7: "1", 8: 1001}


def MAX_PENDING(state):
    return {"observer": DECLARED.get(state["seed"], 1)}
