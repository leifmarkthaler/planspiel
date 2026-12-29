"""roles_world: two roles asked together, without a declared maximum of pending keys (no MAX_PENDING) - a model
cast cannot be bounded and is refused; a scripted cast is bounded by the map's item limit"""
import sys

from roles_world import build

m = build(__name__, ["triage", "doctor"], "subject", sys.modules[__name__], together=True)
del m.MAX_PENDING
