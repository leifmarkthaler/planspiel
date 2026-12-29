"""roles_world: roles whose names look like step suffixes"""
import sys

from roles_world import build

build(__name__, ['red', 'red_model', 'red_request'], "subject", sys.modules[__name__])
