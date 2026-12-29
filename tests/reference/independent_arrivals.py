"""The arrivals of the sampling kernel in their own code - an independent reference. NO Planspiel import.

Written from the rule in docs/random-streams.md: thinning of a homogeneous process at `max_rate`.
Candidate k of a call has two uniforms, at the internal addresses

    [seed, stream, "arrival", "arrival-gap",    [start, end, clock0, k], 0, 0]
    [seed, stream, "arrival", "arrival-accept", [start, end, clock0, k], 0, 0]

The time advances by  -60 / max_rate * log(1 - gap)  minutes; the first time at or beyond `end` ends the call (its
gap is hashed, its acceptance is not). A candidate inside the window is an arrival at its whole minute when
accept < rate(minute of the day) / max_rate. The hash is this directory's own (independent_k1.py).
"""
import math

import independent_k1 as k1


def candidates(seed, stream, max_rate, start, end, clock0=0):
    """[(k, time, minute, accept uniform)] of the candidates inside the window, and the number of hashes."""
    out, t, k = [], float(start), 0
    while True:
        t += -60.0 / max_rate * math.log(1.0 - k1.internal(seed, stream, "arrival", "arrival-gap", [start, end, clock0, k]))
        if t >= end:
            return out, 2 * k + 1
        out.append((k, t, int(t), k1.internal(seed, stream, "arrival", "arrival-accept", [start, end, clock0, k])))
        k += 1


def arrivals(seed, stream, rate, max_rate, start, end, clock0=0):
    """`rate`: a function of the minute of the day, per hour. The arrival minutes."""
    found, _ = candidates(seed, stream, max_rate, start, end, clock0)
    return [minute for _, _, minute, u in found if u < rate((clock0 + minute) % 1440) / max_rate]
