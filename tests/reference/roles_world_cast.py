"""roles_world: two roles, role:actor/subject keys"""
import sys

from roles_world import build

build(__name__, ['triage', 'doctor'], "subject", sys.modules[__name__])
