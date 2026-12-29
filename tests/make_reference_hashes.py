"""Writes tests/data/reference_hashes.json - the final state of every packaged
scenario over seeds, world shapes and scripted policies. Regenerate ONLY when
a change of the worlds' course is intended (and say so in the commit):
    PYTHONPATH=src python tests/make_reference_hashes.py"""
import json
import os

from planspiel import core
from planspiel.scenarios import load

SCAN_WORLDS = [{"patients": 1}, {"patients": 2, "spacing_min": 0}, {"patients": 3, "spacing_min": 0, "scan_2_units": 2}]
WORLDS = {"illness_x": SCAN_WORLDS, "illness_y": SCAN_WORLDS,
          "triage_desk": [{"patients": 4}, {"patients": 8, "spacing_min": 0, "doctors": 2}],
          "long_term_monitoring": [{}, {"patients": 2, "months": 24}, {"adherence": 0.0}]}
SCENARIOS = list(WORLDS)
SEEDS = range(20)


def compute():
    from planspiel.checks import casts
    out = {}
    for name in SCENARIOS:
        sc = load(name)
        for w, world in enumerate(WORLDS[name]):
            for policy_name, policy in sorted(casts(sc).items()):   # one role: its policies; several: every cast
                for seed in SEEDS:
                    final, _ = core.run(sc.initial_state(seed, **world), policy, sc, max_decisions=500)
                    # a reference is a whole world, never one cut off at the decision cap
                    assert final["done"], f"{name} w{w} {policy_name} seed {seed}: not ended in 500 decisions"
                    out[f"{name}|w{w}|{policy_name}|{seed}"] = core.digest(final)
    return out


if __name__ == "__main__":
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "reference_hashes.json")
    with open(path, "w") as f:
        json.dump({"worlds": WORLDS, "hashes": compute()}, f, indent=0, sort_keys=True)
    print(path)
