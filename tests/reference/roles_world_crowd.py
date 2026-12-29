"""roles_world: two roles, every subject asked at the first moment - one actor (desk) with several subjects, so several
pending keys per role at once (MAX_PENDING: the number of subjects)"""
import sys

from roles_world import build

build(__name__, ["triage", "doctor"], "subject", sys.modules[__name__], together=True, simultaneous=True)
