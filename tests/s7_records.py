"""The S7 fixtures: genuine records acquired in an isolated stack (tests/data/s7), loaded for the verifier's tests.

Playback needs the producer's simulation (planspiel.identity: the simulation digest covers every file not listed as
analysis or application, the verifier included). While the code changes between acquisitions, `load` gives a copy
whose producer identity is this host's - every recorded identity and expected simulation digest replaced alike,
nothing else - and says so (`stamped`); test_the_fixtures_are_the_candidates_own (test_s7_correction) asserts that
the committed fixtures need no such copy, so at a candidate the tests play back the genuine records as recorded.
A stamped copy of a record made before the decision policy was a recorded input is also given that input, the
default, in its first step - so it reads as this host's record would. The default was the fixed rule of the interim
builds whose records are stamped here; it was not the rule of the released versions, which had no such policy."""
import copy
import gzip
import json
import os

DATA = os.path.join(os.path.dirname(__file__), "data", "s7")


def raw(case):
    with gzip.open(os.path.join(DATA, case + ".json.gz"), "rt") as f:
        return json.load(f)


def producer(d):
    for m in (d if isinstance(d, list) else d["manifests"]):
        for t in m.get("tasks") or []:
            if t.get("key") in ("admit", "resume"):
                r = (t.get("state") or {}).get("result")
                if isinstance(r, dict) and isinstance(r.get("engine"), dict):
                    return r["engine"]
    return None


def _stamp(value, old, new):
    if isinstance(value, dict):
        if value == old:
            return copy.deepcopy(new)
        return {k: (new["simulation_digest"] if k == "simulation_digest" and v == old.get("simulation_digest")
                    else _stamp(v, old, new)) for k, v in value.items()}
    if isinstance(value, list):
        return [_stamp(v, old, new) for v in value]
    return value


def load(case):
    """The fixture, its producer this host's when it was not (then `stamped` is True)."""
    from planspiel.identity import engine_identity
    d = raw(case)
    old, host = producer(d), engine_identity()
    stamped = bool(old) and old.get("simulation_digest") != host["simulation_digest"]
    if stamped:
        d = _stamp(d, old, host)
        for m in (d if isinstance(d, list) else d.get("manifests") or []):
            for t in (m.get("definition") or {}).get("tasks") or []:
                args = ((t.get("params") or {}).get("inputs") or {}).get("__args__")
                if t.get("key") in ("admit", "resume") and isinstance(args, dict):
                    args.setdefault("decision", {"reader": "strict-v1", "constraints": "require"})
    if isinstance(d, dict):
        d["stamped"] = stamped
    return d
