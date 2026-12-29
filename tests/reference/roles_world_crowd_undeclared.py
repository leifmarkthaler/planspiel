"""roles_world: two roles, every subject asked at the first moment, without MAX_PENDING - a scripted map is bounded by
the map's item limit only (100), so a crowd above it is refused before the map expands"""
import sys

from roles_world import build

m = build(__name__, ["triage", "doctor"], "subject", sys.modules[__name__], together=True, simultaneous=True)
del m.MAX_PENDING
