"""0.5.5 no lookahead (owner decision 0414dae; consultation 2026-12-15): unannounced blocks. A block with announced=False
enters the pool only at its start minute (revealed before anything else at that minute); a running booking finishes
(interrupts=False, default - the block applies from its end to the block's original end) or is released at the
block's start (interrupts=True); a booking starting at that minute loses; later conflicting bookings are cancelled;
each affected requirement is handled once (its companions cut too) with its D26 consequence and original deadline.
Tests first; values derived by hand in the comments."""
import sys
import types


from planspiel import core
from planspiel.model import Model, compile_into


def compiled(model: Model):
    name = f"_test_unann_{model.name}"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    compile_into(mod.__dict__, model)
    return mod


def world(model: Model, seed: int = 1):
    m = compiled(model)
    final, records = core.run(m.initial_state(seed), lambda o: {}, m)
    assert final["done"]
    return m, final


def theatre(block, second_at=None, **requirement):
    """One OR. p01 asks at 10 for 30 minutes (latest none); p02 (if any) asks at second_at for 10 minutes."""
    subjects = 1 if second_at is None else 2
    M = Model("unann", "0.1", horizon_min=600, subjects=subjects,
              arrival="10" if second_at is None else f"10 if index == 1 else {second_at}")
    M.facility("centre", place="city", capabilities=["surgery"])
    M.pool("or_room", units=1, at="centre", provides=["surgery"], blocks=[block])
    M.requirement("operate", alternatives=[[{"pool": "or_room", "minutes": "30"}]], on=["start"],
                  when="index == 1", **requirement)
    M.requirement("short", alternatives=[[{"pool": "or_room", "minutes": "10"}]], on=["start"], when="index == 2")
    M.outcome("access", "realized('operate', 'access')", kind="time")
    M.outcome("failed", "realized('operate', 'failed')", kind="flag")
    M.outcome("short_access", "realized('short', 'access')", kind="time")
    return M


SURPRISE = {"start": "20", "until": "50", "when": None, "announced": False}



def test_an_announced_block_is_known_from_the_start_as_before():
    # D3: [20, 50) known at 10 - the 30-minute booking cannot fit before it: [50, 80)
    m, final = world(theatre({"start": "20", "until": "50"}))
    assert m.outcome(final, "p01")["access"] == 50


def test_an_unannounced_block_is_not_known_before_its_start_and_a_running_booking_finishes():
    # at 10 nobody knows of [20, 50): booked [10, 40). At 20 it is revealed: the running booking finishes (interrupts
    # False), the block applies from 40 to its original end 50. p02 asks at 25 for 10 minutes: the OR is free at 50
    m, final = world(theatre(SURPRISE, second_at=25))
    assert m.outcome(final, "p01") == {"access": 10, "failed": False, "short_access": None}
    assert m.outcome(final, "p02")["short_access"] == 50
    blocks = [(b["start"], b["until"]) for b in final["resources"]["or_room"].get("blocks", [])]
    assert blocks in ([(40, 50)], [])                     # pruned once it has ended
    assert final["patients"]["p01"]["paths"]["operate"]["bookings"][0]["until"] == 40


def test_a_surprise_that_ends_before_the_running_booking_leaves_no_block():
    # [20, 25) unannounced, the booking [10, 40) runs past it: no residual block; p02 at 30 gets 40
    m, final = world(theatre({"start": "20", "until": "25", "when": None, "announced": False}, second_at=30))
    assert m.outcome(final, "p02")["short_access"] == 40


def test_interrupts_releases_the_running_booking_and_the_consequence_applies_once():
    # interrupts True: released at 20 - the requirement is cut: continue (default) -> failed, no access
    m, final = world(theatre({**SURPRISE, "interrupts": True}))
    assert m.outcome(final, "p01")["failed"] is True and m.outcome(final, "p01")["access"] is None
    b = final["patients"]["p01"]["paths"]["operate"]["bookings"][0]
    assert (b["start"], b["until"]) == (10, 20)
    # wait every 5 with latest 60 (deadline 10 + 60 = 70): asked again at 25 - the OR is blocked until 50: [50, 80)
    m, final = world(theatre({**SURPRISE, "interrupts": True}, latest="60", unavailable="wait", retry_every="5"))
    assert m.outcome(final, "p01") == {"access": 50, "failed": False, "short_access": None}


def test_a_later_conflicting_booking_is_cancelled():
    # p01 [10, 40) runs; p02 asks at 15 and is booked [40, 50). [30, 60) is revealed at 30: p01 finishes at 40, the
    # block applies [40, 60) - p02's booking (not started) is cancelled: continue -> failed
    M = theatre({"start": "30", "until": "60", "when": None, "announced": False}, second_at=15)
    M.outcome("short_failed", "realized('short', 'failed')", kind="flag")
    m, final = world(M)
    assert m.outcome(final, "p01")["access"] == 10
    assert m.outcome(final, "p02")["short_access"] is None and m.outcome(final, "p02")["short_failed"] is True


def test_a_booking_starting_at_the_reveal_minute_loses():
    # p01 asks at 10 for 30 but the OR is announced-blocked [10, 20) (known): booked [20, 50). The surprise [20, 30)
    # is revealed at 20 - the minute the booking would start: it loses without service (released at 20)
    M = theatre({"start": "10", "until": "20"})
    M.pools["or_room"]["blocks"].append({"start": "20", "until": "30", "when": None, "announced": False})
    m, final = world(Model.from_spec(M.spec()))
    assert m.outcome(final, "p01") == {"access": None, "failed": True, "short_access": None}


def test_a_joint_companion_is_cut_with_its_requirement():
    # OR and anaesthetist together for 30 from 10; the OR's [20, 50) surprise interrupts: both released at 20
    M = Model("joint", "0.1", horizon_min=600, subjects=1, arrival="10")
    M.facility("centre", place="city", capabilities=["surgery", "anaesthesia"])
    M.pool("or_room", units=1, at="centre", provides=["surgery"], blocks=[{**SURPRISE, "interrupts": True}])
    M.pool("anaesthetist", units=1, at="centre", provides=["anaesthesia"])
    M.requirement("operate", alternatives=[[{"pool": "or_room", "minutes": "30"},
                                            {"pool": "anaesthetist", "minutes": "30"}]], on=["start"])
    M.outcome("failed", "realized('operate', 'failed')", kind="flag")
    m, final = world(M)
    assert m.outcome(final, "p01")["failed"] is True
    assert sorted((b["resource"], b["start"], b["until"]) for b in
                  final["patients"]["p01"]["paths"]["operate"]["bookings"]) == \
        [("anaesthetist", 10, 20), ("or_room", 10, 20)]


def test_paired_worlds_are_equal_up_to_the_reveal():
    """The auditors' test: two worlds that differ only in a hidden future block - equal observations, decisions and
    bookings up to (excluding) its reveal; a difference at the reveal; the announced positive control differs before."""
    def run(blocks):
        M = theatre(SURPRISE, second_at=15)
        M.pools["or_room"]["blocks"] = blocks
        m = compiled(Model.from_spec(M.spec()))
        state = m.initial_state(1)
        final, _ = core.run(state, lambda o: {}, m)
        return final
    without = run([])
    surprise = run([SURPRISE])
    announced = run([{"start": "20", "until": "50"}])
    booked = lambda f: [(b["resource"], b["start"]) for sid in ("p01", "p02")
                        for b in f["patients"][sid]["paths"].get("operate" if sid == "p01" else "short",
                                                                {"bookings": []})["bookings"]]
    # decided before 20 (p01 at 10, p02 at 15): identical without and with the surprise
    assert booked(without) == booked(surprise) == [("or_room", 10), ("or_room", 40)]
    # the announced control: known at 10 - p01 is booked after it
    assert booked(announced)[0] == ("or_room", 50)
    # at the reveal (20) the surprise world changes: [40, 50) applies, p02's [40, 50) is cancelled
    assert final_short(surprise) is None and final_short(without) == 40


def final_short(final):
    return final["patients"]["p02"]["paths"]["short"]["access"]


def test_the_flags_are_canonical():
    M = theatre(SURPRISE)
    b = M.spec()["pools"]["or_room"]["blocks"][0]
    assert b["announced"] is False and "interrupts" not in b
    assert "announced" not in theatre({"start": "20", "until": "50"}).spec()["pools"]["or_room"]["blocks"][0]
    assert Model.from_spec(M.spec()).digest() == M.digest()
