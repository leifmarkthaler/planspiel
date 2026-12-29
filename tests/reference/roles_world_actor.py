"""roles_world: role:actor keys"""
import sys

from roles_world import build

build(__name__, ['triage', 'doctor'], "actor", sys.modules[__name__])
