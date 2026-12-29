#!/usr/bin/env python3
"""
For the sampling kernel of 0.5.5 (sampling protocol 2): the keyed uniform R is the K1 uniform
(docs/random-streams.md).

An independent implementation of the causal reference in SimPy - written from
docs/validation/causal-reference-spec.md only. It imports nothing from Planspiel
(tests/test_independent_comparator.py enforces it), so agreement with Planspiel
is evidence that both implement the specification, not that one copies the other.

    python independent/causal_reference_simpy.py                 # agreement + CRN efficiency
    python independent/causal_reference_simpy.py --seeds 200 --replications 500 --json out.json

    simulate(seed, n, agent, coupling="keyed") -> {pid: {high_risk, treated, adverse}}
    closed_form(seed, n, agent) -> the same from the specification's equations, without events

The efficiency comparison separates what common random numbers buy statistically: the risk
difference treat_all - treat_none over S seeds, estimated R times
  matched:      both policies on the same seeds (keyed coupling: the same X and U)
  independent:  each policy on its own seeds (no shared randomness)
- the empirical SD of the estimate under each design. Checkpoint branching is not involved here:
its efficiency (fewer decisions run) is a computational question, measured in Gleitzeit.
"""
import argparse
import hashlib
import json
import random
import statistics
import sys
from typing import Dict

import simpy

RISK = {(0, 0): 0.20, (0, 1): 0.40, (1, 0): 0.10, (1, 1): 0.20}       # (treated, X)


def R(seed: int, variable: str, key: str) -> float:
    """The keyed uniform of section 2."""
    payload = json.dumps([seed, variable, key], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    h = hashlib.sha256(b"keyed|" + payload.encode("utf-8")).digest()
    m = int.from_bytes(h[:8], "big") >> 12                # K1: the first eight bytes without their lowest 12 bits
    return (2 * m + 1) / 2 ** 53                         # the middle of one of 2**52 equal bins


def rule(agent: str, decision: int) -> str:
    """A>B@k: A for decisions 1..k, B after."""
    if ">" not in agent:
        return agent
    first, rest = agent.split(">", 1)
    then, k = rest.rsplit("@", 1)
    return first if decision <= int(k) else then


def decide(policy: str, group: str) -> bool:
    return {"treat_none": False, "treat_all": True, "treat_high": group == "high"}[policy]


def simulate(seed: int, n: int, agent: str, coupling: str = "keyed") -> Dict[str, Dict]:
    """The world as a SimPy discrete-event simulation (sections 3-5)."""
    env = simpy.Environment()
    stream = random.Random(seed)                         # this implementation's sequential stream
    out: Dict[str, Dict] = {}
    decisions = [0]

    def uniform(variable, pid):
        return R(seed, variable, pid) if coupling == "keyed" else stream.random()

    def monitoring():
        yield env.timeout(10)
        stream.random()                                  # consumed, not used

    def patient(i):
        yield env.timeout((i - 1) * 60)
        pid = f"p{i:02d}"
        x = 1 if uniform("baseline_x", pid) < 0.5 else 0
        decisions[0] += 1
        treated = decide(rule(agent, decisions[0]), "high" if x else "low")
        if treated:
            env.process(monitoring())
        yield env.timeout(30)
        u = uniform("outcome_u", pid)
        out[pid] = {"high_risk": bool(x), "treated": treated, "adverse": u < RISK[(int(treated), x)]}

    for i in range(1, n + 1):
        env.process(patient(i))
    env.run()
    return dict(sorted(out.items()))


def closed_form(seed: int, n: int, agent: str) -> Dict[str, Dict]:
    """Section 1 directly - no events."""
    out = {}
    for i in range(1, n + 1):
        pid = f"p{i:02d}"
        x = 1 if R(seed, "baseline_x", pid) < 0.5 else 0
        treated = decide(rule(agent, i), "high" if x else "low")
        out[pid] = {"high_risk": bool(x), "treated": treated,
                    "adverse": R(seed, "outcome_u", pid) < RISK[(int(treated), x)]}
    return out


def risk(seeds, n, agent) -> float:
    ys = [v["adverse"] for s in seeds for v in closed_form(s, n, agent).values()]
    return sum(ys) / len(ys)


def efficiency(seeds_per_estimate: int = 30, replications: int = 500, n: int = 10) -> Dict:
    """Empirical SD of the risk difference, matched (same seeds) vs independent seeds."""
    matched, independent = [], []
    for r in range(replications):
        base = r * 2 * seeds_per_estimate
        a = range(base, base + seeds_per_estimate)
        b = range(base + seeds_per_estimate, base + 2 * seeds_per_estimate)
        matched.append(risk(a, n, "treat_all") - risk(a, n, "treat_none"))
        independent.append(risk(a, n, "treat_all") - risk(b, n, "treat_none"))
    sd_m, sd_i = statistics.stdev(matched), statistics.stdev(independent)
    return {"seeds_per_estimate": seeds_per_estimate, "replications": replications, "patients": n,
            "true": -0.15, "matched": {"mean": statistics.fmean(matched), "sd": sd_m},
            "independent": {"mean": statistics.fmean(independent), "sd": sd_i},
            "variance_ratio_independent_over_matched": (sd_i / sd_m) ** 2}


AGENTS = ["treat_none", "treat_all", "treat_high", "treat_none>treat_all@5", "treat_all>treat_none@3"]


def agreement(seeds: int, n: int = 10) -> Dict:
    """Per patient: the SimPy simulation against the closed form; the broken coupling against both."""
    same = sum(simulate(s, n, a) == closed_form(s, n, a) for s in range(seeds) for a in AGENTS)
    broken = sum(simulate(s, n, a, "sequential") != closed_form(s, n, a) for s in range(seeds) for a in AGENTS)
    shifted = sum(any(simulate(s, n, "treat_all", "sequential")[p]["high_risk"] !=
                      simulate(s, n, "treat_none", "sequential")[p]["high_risk"] for p in closed_form(s, n, "treat_all"))
                  for s in range(seeds))
    return {"worlds": seeds * len(AGENTS), "simpy_equals_closed_form": same,
            "sequential_differs_from_closed_form": broken,
            "sequential_baseline_shifts_between_policies": shifted, "seeds": seeds}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--seeds", type=int, default=200)
    parser.add_argument("--replications", type=int, default=500)
    parser.add_argument("--json", default=None)
    args = parser.parse_args()
    res = {"agreement": agreement(args.seeds), "efficiency": efficiency(replications=args.replications),
           "simpy": simpy.__version__}
    print(json.dumps(res, indent=1))
    if args.json:
        with open(args.json, "w") as f:
            json.dump(res, f, indent=1)
    ok = res["agreement"]["simpy_equals_closed_form"] == res["agreement"]["worlds"]
    sys.exit(0 if ok else 1)
