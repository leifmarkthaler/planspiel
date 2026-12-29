"""roles_world, the S9b cast matrix: two model roles (`local`, `hosted`), a scripted role (`desk`), a role nobody
needs (`idle` - declared and deciding, never asked: its map is empty at every moment) and a role whose 0.5.4 map
name would be invalid for Gleitzeit (`red.team`). Every asked role of a subject decides at the same moment."""
import sys

from roles_world import build

ASKED = ["local", "hosted", "desk", "red.team"]
ROLES_ALL = ASKED + ["idle"]

_m = build(__name__, ASKED, "subject", sys.modules[__name__], together=True)
_m.ROLES["idle"] = {"doc": "role idle - nobody is ever due"}
_m.ACTIONS["idle"] = {"choice": {"enum": ["a", "b"]}}
_m.POLICIES["idle"] = {"first": (lambda o: {"choice": "a"}), "second": (lambda o: {"choice": "b"})}
_asked_max = _m.MAX_PENDING
_m.MAX_PENDING = lambda state: {**_asked_max(state), "idle": 0}
