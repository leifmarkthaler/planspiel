"""roles_world: two roles asked at the same moment, one of them literally named "<<" - the fixture for a
YAML key that is a role name, not a merge key"""
import sys

from roles_world import build

build(__name__, ["triage", "<<"], "subject", sys.modules[__name__], together=True)
