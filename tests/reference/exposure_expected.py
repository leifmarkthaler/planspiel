"""The closed form of the agentless exposure reference (tests/reference/exposure_reference.py).
NO Planspiel import: the draws are reproduced through this
directory's own hash (independent_k1.py), not through the kernel.

    X ~ Bernoulli(0.3) at the start          "model:sensitive", bernoulli, [subject, "sensitive", "baseline"], site 0
    U ~ Uniform(0, 1) at the follow-up       "model:revision",  uniform,   [subject, "revision", [1440, 0]],  site 0
    revision = 1[U < 0.05 + 0.3 x exposure x X]
"""
import independent_k1 as k

EXPOSURE = {"none": 1.0, "low_exposure": 0.5, "same": 1.0}


def _expected(world, sensitive, disturbance):
    exposure = EXPOSURE[world.get("intervention", "none")]
    out = {}
    for i in range(1, world.get("patients", 50) + 1):
        pid = f"p{i:02d}"
        x = sensitive(pid) < 0.3
        out[pid] = {"revision": disturbance(pid) < 0.05 + 0.3 * exposure * (1 if x else 0)}
    return out


def expected(seed, world):
    return _expected(world,
                     lambda pid: k.internal(seed, "model:sensitive", "expr", "bernoulli", [pid, "sensitive", "baseline"], 0),
                     lambda pid: k.internal(seed, "model:revision", "expr", "uniform", [pid, "revision", [1440, 0]], 0))
