"""triage_desk with one scripted policy name declared in both deciding roles ("shared_first": the desk's first
policy and the doctor's first), so the command line's shared form can run it - for the closing summary only."""
import copy as _copy

from planspiel.scenarios.triage_desk import *  # noqa: F401,F403
from planspiel.scenarios.triage_desk import POLICIES as _POLICIES

POLICIES = _copy.deepcopy(_POLICIES)
POLICIES["triage"]["shared_first"] = POLICIES["triage"]["by_pain"]
POLICIES["doctor"]["shared_first"] = POLICIES["doctor"]["by_exam"]
