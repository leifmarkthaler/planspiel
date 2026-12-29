"""roles_world: two roles asked at the same moment"""
import sys

from roles_world import build

build(__name__, ["triage", "doctor"], "subject", sys.modules[__name__], together=True)
