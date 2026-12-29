"""roles_world: one role, bare keys"""
import sys

from roles_world import build

build(__name__, ['patient'], "bare", sys.modules[__name__])
