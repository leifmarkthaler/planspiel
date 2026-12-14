"""The observation-window reference (F9, 0.5.4): tests/reference/horizon_window.py against its oracle.

Two independent expectations, neither computed by running the scenario:
- a table derived by hand (docs/validation/0.5.4-remediation/horizon-oracle.md, section 3) for seven
  subjects placed on the boundaries - including the event trace at exactly H;
- the closed forms of section 4, evaluated here as plain arithmetic for every arrival minute 0..700.
On 5df5f00 the trace at H, the asked flags and the censored times differ (the record shows the run)."""
import os
import sys

import pytest

from planspiel import core

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "reference"))            # test scenarios: not part of the package
import horizon_window as hw  # noqa: E402

ARRIVALS = [0, 360, 361, 569, 570, 600, 601]


def policy(o):
    return {"extend": 30 if o["subject"] == "s1" else 0}


def run(arrivals):
    final, records = core.run(hw.initial_state(1, arrivals), policy, hw, max_decisions=100)
    assert final["done"]
    return final, records


# section 3: by hand (H 600, stay 240, checks every 60, asked 30 after arriving; s1 extends by 30)
TABLE = {  # subject: (arrived, asked, left, checks, time in system)
    "s1": (True, True, True, 5, 270),        # leaves 270; checks 0,60,120,180,240
    "s2": (True, True, True, 4, 240),        # leaves at 600 = H (observed); the check at 600 comes after
    "s3": (True, True, False, 4, 239),       # would leave at 601: censored at 600
    "s4": (True, True, False, 1, 31),        # asked at 599
    "s5": (True, False, False, 1, 30),       # due at 600 = H: not asked
    "s6": (True, False, False, 1, 0),        # arrives at H: its check at H counts
    "s7": (False, False, False, None, None), # arrives at 601: never
}


def test_the_hand_derived_table():
    final, _ = run(ARRIVALS)
    assert (final["clock"], final["end"]) == (600, "horizon")
    for pid, (arrived, asked, left, checks, tis) in TABLE.items():
        o = hw.outcome(final, pid)
        assert (o["arrived"], o["asked"], o["left"], o["checks"], o["time_in_system"]) == \
            (arrived, asked, left, checks, tis), pid


def test_the_event_trace_at_h():
    final, _ = run(ARRIVALS)
    at_h = [(k, sub) for t, k, sub in final["trace"] if t == 600]
    # priority, then order of scheduling: s6 arrives; s2 leaves; s5 is due (not asked); s2's check
    # (scheduled at 540) - not counted, s2 has left; s6's check (scheduled at 600)
    assert at_h == [("arrive", "s6"), ("leave", "s2"), ("ask", "s5"), ("check", "s2"), ("check", "s6")]
    assert all(t <= 600 for t, _, _ in final["trace"])
    assert min(e[0] for e in final["queue"]) > 600                  # what is left is after H


def closed_form(a):
    """Section 4: one subject arriving at minute a, extension 0."""
    H, E, S, A = hw.H, hw.EVERY, hw.STAY, hw.ASK_AFTER
    if a > H:
        return (False, False, False, None, None)
    leave = a + S
    left = leave <= H
    last = min(H, leave - 1) if left else H                          # a check at the leaving minute: after it
    checks = (last - a) // E + 1
    return (True, a + A < H, left, checks, (leave if left else H) - a)


@pytest.mark.parametrize("a", range(0, 701, 1))
def test_the_closed_forms(a):
    final, _ = core.run(hw.initial_state(1, [a]), lambda o: {"extend": 0}, hw, max_decisions=10)
    o = hw.outcome(final, "s1")
    assert (o["arrived"], o["asked"], o["left"], o["checks"], o["time_in_system"]) == closed_form(a)
