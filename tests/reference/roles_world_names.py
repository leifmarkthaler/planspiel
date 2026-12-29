"""roles_world: a hyphen, a dot, a space and non-ASCII text"""
import sys

from roles_world import build

build(__name__, ['red-team', 'red.team', 'red team', 'rôle', '急诊'], "subject", sys.modules[__name__])
