"""The MVP's computational acceptance criteria (validation level 1) - no model,
no Gleitzeit: the deterministic core on its own, one patient and two."""

import copy
import json
import time

from ces import core, engine
from ces.policies import POLICIES


def world(policy="mri_now", seed=7, patients=1):
    start = engine.initial_state(seed, patients=patients)
    final, records = core.run(start, POLICIES[policy], engine)
    return start, final, records


def only(action):
    return {"p1": action}


# ---------------------------------------------------------------- one patient

def test_same_seed_same_actions_same_final_state():
    _, a, ra = world()
    _, b, rb = world()
    assert core.digest(a) == core.digest(b) and ra == rb
    _, c, _ = world(seed=8)
    assert core.digest(c) != core.digest(a)            # the seed matters


def test_step_is_pure():
    state = engine.initial_state(3)
    before = copy.deepcopy(state)
    first = core.step(state, only({"action": "order_mri"}), engine)
    second = core.step(state, only({"action": "order_mri"}), engine)    # run twice (at-least-once delivery)
    assert state == before                             # input untouched
    assert first == second                             # identical result


def test_state_is_plain_json():
    _, final, records = world(patients=2)
    assert json.loads(json.dumps(final)) == final
    assert json.loads(json.dumps(records)) == records


def test_hidden_state_never_reaches_an_observation():
    """Across policies and seeds, one and two patients: no hidden key, no
    unreported abscess, nothing of another patient."""
    for patients in (1, 2):
        for policy in POLICIES:
            for seed in range(15):
                state = engine.initial_state(seed, patients=patients)
                observations = engine.observations(state)
                for _ in range(120):
                    for pid, obs in observations.items():
                        text = json.dumps(obs)
                        for key in engine.HIDDEN_KEYS + ("hidden", "mri_seen_mm", "queue", "rng", "seed", "bookings"):
                            assert f'"{key}"' not in text, (policy, seed, key)
                        if not any(r["what"] == "mri" for r in obs["results"]):
                            assert "abscess" not in text, (policy, seed)
                        others = [p for p in state["patients"] if p != pid]
                        assert obs["patient"] == pid and not any(f'"{o}"' in text for o in others)
                    if state["done"]:
                        break
                    state, observations, _ = core.step(
                        state, {pid: POLICIES[policy](o) for pid, o in observations.items()}, engine)


def test_virtual_time_does_not_wait():
    t0 = time.perf_counter()
    _, final, _ = world("no_mri", patients=2)
    assert final["clock"] >= final["horizon"]          # 72 virtual hours
    assert time.perf_counter() - t0 < 2


def test_results_only_after_release_and_mri_waits_for_its_slot():
    state = engine.initial_state(5)
    state, obs, _ = core.step(state, only({"action": "order_mri"}), engine)
    report = next(r for r in obs["p1"]["results"] if r["what"] == "mri")
    sc = state["scenario"]["mri"]
    assert report["released_at"] == sc["first_free_h"] * 60 + sc["scan_min"] + sc["report_min"]
    state, obs, _ = core.step(state, only({"action": "order_labs"}), engine)
    labs = next(r for r in obs["p1"]["results"] if r["what"] == "labs")
    ordered = next(o["at"] for o in state["patients"]["p1"]["orders"] if o["what"] == "labs")
    assert labs["released_at"] == ordered + state["scenario"]["labs_min"]


def test_an_invalid_action_is_recorded_not_silently_fixed():
    state = engine.initial_state(1)
    state, _, record = core.step(state, only({"action": "amputate"}), engine)
    assert record["invalid_actions"] == {"p1": "unknown action 'amputate'"}
    assert record["applied_actions"] == {"p1": {"action": "wait", "hours": 1}}
    assert record["proposed_actions"] == {"p1": {"action": "amputate"}}


def test_exact_playback_reproduces_every_state_hash():
    for patients in (1, 2):
        start, final, records = world("mri_12h", patients=patients)
        assert core.digest(core.playback(start, records, engine)) == core.digest(final)


def test_a_branch_leaves_the_original_and_differs_only_by_the_decision():
    start = engine.initial_state(21)
    state, _, _ = core.step(start, only({"action": "order_labs"}), engine)
    digest = core.digest(state)
    mri, _ = core.run(core.step(state, only({"action": "order_mri"}), engine)[0], POLICIES["mri_now"], engine)
    none, _ = core.run(core.step(state, only({"action": "wait", "hours": 4}), engine)[0], POLICIES["no_mri"], engine)
    assert core.digest(state) == digest                                   # untouched
    assert mri["patients"]["p1"]["hidden"]["decompressed"] and not none["patients"]["p1"]["hidden"]["decompressed"]


def test_the_records_trace_every_transition():
    _, final, records = world(patients=2)
    for a, b in zip(records, records[1:]):
        assert b["previous_state_hash"] == a["resulting_state_hash"]     # an unbroken chain
    assert records[-1]["resulting_state_hash"] == core.digest(final)


def test_the_three_policies_differ_in_outcome():
    outcomes = {p: engine.outcome(world(p, seed=7)[1]) for p in POLICIES}
    assert outcomes["mri_now"]["time_to_mri_report_h"] < outcomes["mri_12h"]["time_to_mri_report_h"]
    assert outcomes["no_mri"]["time_to_mri_report_h"] is None and not outcomes["no_mri"]["decompressed"]


# ---------------------------------------------------------------- two patients, one MRI

def test_invariants_hold_every_step():
    for patients in (1, 2, 3):
        for policy in POLICIES:
            state = engine.initial_state(11, patients=patients)
            observations, last = engine.observations(state), -1
            while not state["done"]:
                state, observations, _ = core.step(
                    state, {pid: POLICIES[policy](o) for pid, o in observations.items()}, engine)
                assert state["clock"] >= last                                    # monotonic clock
                assert all(e[0] >= state["clock"] for e in state["queue"])       # nothing due in the past
                for p in state["patients"].values():
                    assert all(r["released_at"] <= state["clock"] for r in p["results"])
                starts = [b["start"] for b in state["resources"]["mri"]["bookings"]]
                assert len(starts) == len(set(starts))                           # never two scans in one slot
                slot = state["scenario"]["mri"]["slot_every_h"] * 60
                assert all(b - a >= slot for a, b in zip(sorted(starts), sorted(starts)[1:]))
                last = state["clock"]


def test_two_patients_ordering_at_once_get_slots_by_the_rule_and_it_is_recorded():
    """Both decide at the same moment and both order an MRI: the scanner has one
    slot - the hospital ranks them, records why, and the second waits."""
    state = engine.initial_state(4, patients=2)
    state["pending"] = ["p1", "p2"]                       # a moment both decide (constructed)
    state["patients"]["p2"]["arrived"] = 0
    state["patients"]["p2"]["hidden"]["neuro_grade"] = 1  # p2 is more urgent
    state, _, record = core.step(state, {"p1": {"action": "order_mri"}, "p2": {"action": "order_mri"}}, engine)
    alloc = {a["patient"]: a for a in record["allocations"]}
    assert alloc["p2"]["rank"] == 1 and alloc["p1"]["rank"] == 2                # urgency first
    assert alloc["p1"]["slot_start"] - alloc["p2"]["slot_start"] == 3 * 60      # the next slot
    assert all(a["competing"] == 2 and a["rule"] == engine.ALLOCATION_RULE for a in alloc.values())


def test_the_answer_order_does_not_matter():
    """Actions arrive as a dict - who answered first is not part of it; same
    actions in another order give the same world."""
    state = engine.initial_state(4, patients=2)
    state["pending"] = ["p1", "p2"]
    a = core.step(state, {"p1": {"action": "order_mri"}, "p2": {"action": "order_mri"}}, engine)
    b = core.step(state, {"p2": {"action": "order_mri"}, "p1": {"action": "order_mri"}}, engine)
    assert a[2]["resulting_state_hash"] == b[2]["resulting_state_hash"]


def test_sharing_the_scanner_costs_the_second_patient_time():
    """The same patient (same seed streams), alone vs. with a second one who
    takes the scanner first - its MRI comes later."""
    alone = engine.outcome(world("mri_now", seed=9, patients=1)[1], "p1")
    _, shared, _ = world("mri_now", seed=9, patients=2)
    both = {pid: engine.outcome(shared, pid) for pid in ("p1", "p2")}
    assert both["p1"]["time_to_mri_report_h"] == alone["time_to_mri_report_h"]   # p1 came first
    assert both["p2"]["time_to_mri_report_h"] > both["p1"]["time_to_mri_report_h"]


# ---------------------------------------------------------------- engine identity

def test_every_record_names_the_engine_and_scenario():
    _, final, records = world()
    for r in records:
        assert r["engine"]["python"] and r["engine"]["platform"] and "commit" in r["engine"]
        assert r["engine"]["dirty"] == (r["engine"]["diff_hash"] is not None)
        assert r["scenario_hash"] == core.digest(final["scenario"])


def test_playback_refuses_records_of_other_engine_code():
    import pytest
    start, final, records = world()
    other = [dict(r, engine=dict(r["engine"], commit="0" * 40)) for r in records]
    with pytest.raises(ValueError, match="made by engine"):
        core.playback(start, other, engine)
    assert core.digest(core.playback(start, other, engine, allow_other_engine=True)) == core.digest(final)
