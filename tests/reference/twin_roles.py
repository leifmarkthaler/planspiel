"""A test scenario (not packaged): two roles, "left" and "right", asked together about one subject, with the same
prompt whatever the role - byte-identical prompts, so a model gives both the same answer. For the binding of a
decision to its actual task and producer."""
import sys
from roles_world import build
m = build(__name__, ["left", "right"], "subject", sys.modules[__name__], together=True)


def prompt(observation, role=None):
    return 'Answer with one JSON object: {"choice": "a"} or {"choice": "b"}.'


m.prompt = prompt
