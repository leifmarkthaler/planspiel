"""A decision policy that a run did not record is absent evidence - named as such, never attributed (S12 D2).

Since the policy became an input of a run's first step (`admit` or `resume`), every producer records it, and
records `family` beside it - also when the family is null. Records from before carry neither key. The verifier
compares a recorded policy with the plan's. For a run without one:

  replayable here (this host's simulation)     a problem: a run of this code records it
  `family` recorded and no `decision`          a problem, replayable or not, also with a null family: no producer
                                                wrote such a first step
  not replayable, neither key, default plan    no problem - and the policy is listed among what could not be
                                                checked for the run; the run is "unavailable on this host", never
                                                verified
  not replayable, neither key, another plan    a problem that names the absent evidence. It does not say which
                                                policy the run was made under or which producer made it: neither
                                                the version nor replayability can establish that, and the released
                                                versions had no such policy at all

Independent problems are not masked and a failed run keeps its class.

Not in this file: the checks of these rules on recorded runs - on records of an interim build that carry neither
key, and on a record of another simulation that carries both. Such records are not kept in this suite; those
checks are run apart from it, on the records as they were recorded. tests/test_s8_policy.py checks the rules on
this suite's own records.

  DIRECT HELPER        `verify.planned_inputs` takes `replayable` from its caller: the flag is the caller's
                       statement and is not checked against the record.
"""
import inspect

from planspiel import verify


def test_the_direct_helper_keeps_its_interface():
    params = inspect.signature(verify.planned_inputs).parameters
    assert list(params) == ["manifest", "exp", "entry", "cfg", "replayable", "children"]
    assert params["replayable"].default is True and params["children"].default is None
