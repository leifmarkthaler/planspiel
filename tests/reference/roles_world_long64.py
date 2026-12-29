"""roles_world: a role of exactly 64 UTF-8 bytes"""
import sys

from roles_world import build

build(__name__, ['r' + 'é' * 31 + 'x'], "subject", sys.modules[__name__])
