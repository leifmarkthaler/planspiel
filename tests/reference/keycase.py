"""A test scenario (not packaged): one role, one pending key; only the declaration varies, by seed -
1: 1, 2: True (malformed), 3: 0 (an empty map), 4: none declared. For the direct graphs' declared-key rule."""
import sys
from roles_world import build
build(__name__, ["observer"], "subject", sys.modules[__name__])
DECLARED = {1: {"observer": 1}, 2: {"observer": True}, 3: {"observer": 0}, 4: {}}


def MAX_PENDING(state):
    return DECLARED[state["seed"]]
