"""Resource lifecycle (0.3.0): booking ids, release, cancel, block, move,
available, joint bookings, pruning, runtime and historical invariants -
the acceptance tests of the 0.3.0 resources and time design."""
import copy
import json

import pytest

from planspiel import core, resources


def world(clock=0, **pools):
    s = core.new_state(1, {"version": "t"}, 100_000)
    s["clock"] = clock
    s["resources"].update(pools)
    return s


def ops(s, name):
    return s["resources"][name].get("last_ops", [])


# ---------------------------------------------------------------- release, cancel

def test_early_release_frees_the_unit_from_that_minute():
    s = world(amb=resources.pool(1, variable=True))
    a = resources.allocate(s, "amb", ["p1"], "r", 120)[0]
    s["clock"] = 40
    op = resources.release(s, "amb", a["booking"], reason="patient handed over early")
    assert op["result"] == "done" and op["before"]["until"] == 120 and op["after"]["until"] == 40
    assert resources.available(s, "amb", 40) == [0] and s["resources"]["amb"]["next_free"] == [40]
    assert resources.allocate(s, "amb", ["p2"], "r", 30)[0]["start"] == 40


def test_release_never_pulls_later_bookings_forward():
    s = world(amb=resources.pool(1, variable=True))
    first, second = resources.allocate(s, "amb", ["p1", "p2"], "r", 60)
    assert second["start"] == 60
    s["clock"] = 10
    resources.release(s, "amb", first["booking"])
    b2 = next(b for b in s["resources"]["amb"]["bookings"] if b["id"] == second["booking"])
    assert b2["start"] == 60                                   # unchanged: no implicit rescheduling
    assert s["resources"]["amb"]["next_free"] == [120]


def test_cancel_removes_a_future_booking_and_refuses_a_started_one():
    s = world(scanner=resources.pool(1))
    a, b = resources.allocate(s, "scanner", ["p1", "p2"], "r", 60)
    op = resources.cancel(s, "scanner", b["booking"], reason="no longer needed")
    assert op["result"] == "done" and [x["id"] for x in s["resources"]["scanner"]["bookings"]] == [a["booking"]]
    assert s["resources"]["scanner"]["next_free"] == [60]
    refused = resources.cancel(s, "scanner", a["booking"])          # starts at 0 = now: started
    assert refused["result"].startswith("refused") and len(s["resources"]["scanner"]["bookings"]) == 1


def test_a_stale_release_leaves_the_next_mission_alone():
    """'Ambulance back' for a mission that ended (or was cancelled) must not end the next one."""
    s = world(amb=resources.pool(1, variable=True))
    m1 = resources.allocate(s, "amb", ["p1"], "r", 30)[0]
    s["clock"] = 30
    m2 = resources.allocate(s, "amb", ["p2"], "r", 60)[0]
    s["clock"] = 45
    op = resources.release(s, "amb", m1["booking"], reason="late 'back at base' event")
    assert op["result"] == "stale"
    assert next(b for b in s["resources"]["amb"]["bookings"] if b["id"] == m2["booking"])["until"] == 90
    assert resources.release(s, "amb", "amb:999")["result"] == "stale"


def test_release_of_a_future_booking_is_refused():
    s = world(amb=resources.pool(1, variable=True))
    resources.allocate(s, "amb", ["p1"], "r", 30)
    b = resources.allocate(s, "amb", ["p2"], "r", 30)[0]      # starts at 30
    assert resources.release(s, "amb", b["booking"])["result"].startswith("refused")


# ---------------------------------------------------------------- block, move

def test_a_breakdown_prevents_allocation_and_reports_conflicts():
    s = world(amb=resources.pool(2, variable=True))
    a = resources.allocate(s, "amb", ["p1"], "r", 60)[0]       # unit 0, 0-60
    s["clock"] = 20
    op = resources.block(s, "amb", a["unit"], 20, 200, reason="breakdown")
    assert op["conflicts"] == [{"booking": a["booking"], "kind": "active"}]
    assert any("booked during a block" in x for x in resources.problems(s["resources"]["amb"]))   # unresolved
    resources.release(s, "amb", a["booking"], at=20, reason="breakdown")
    assert resources.problems(s["resources"]["amb"]) == []      # resolved by the scenario
    nxt = resources.allocate(s, "amb", ["p2", "p3"], "r", 30)
    assert [(x["unit"], x["start"]) for x in nxt] == [(1, 20), (1, 50)]   # unit 0 is blocked until 200
    assert resources.available(s, "amb", 60) == []              # unit 0 blocked, unit 1 on p3
    assert resources.available(s, "amb", 100) == [1]
    assert resources.available(s, "amb", 200) == [0, 1]


def test_a_block_over_future_bookings_leaves_them_as_conflicts():
    s = world(scanner=resources.pool(1))
    a, b = resources.allocate(s, "scanner", ["p1", "p2"], "r", 60)
    op = resources.block(s, "scanner", 0, 90, 150, reason="maintenance")
    assert op["conflicts"] == [{"booking": b["booking"], "kind": "future"}]
    assert len(s["resources"]["scanner"]["bookings"]) == 2          # nothing moved or cancelled implicitly
    resources.cancel(s, "scanner", b["booking"], reason="maintenance")
    assert resources.allocate(s, "scanner", ["p2"], "r", 60)[0]["start"] == 150   # never into the block


def test_a_booking_that_would_run_into_a_block_starts_after_it():
    s = world(scanner=resources.pool(1))
    resources.block(s, "scanner", 0, 50, 80)
    assert resources.allocate(s, "scanner", ["p1"], "r", 60)[0]["start"] == 80   # 0-60 would cross the block


def test_relocation_changes_the_next_nearest_unit_choice():
    stations = [{"location": 0}, {"location": 30}]
    s = world(amb=resources.pool(2, attrs=stations, variable=True))

    def nearest_to(km):
        return lambda u, nf, now, attrs: (max(now, nf[u]), abs(attrs[u]["location"] - km), u)
    assert resources.allocate(s, "amb", ["c1"], "r", 10, choose=nearest_to(25))[0]["unit"] == 1
    s["clock"] = 10
    op = resources.move(s, "amb", 0, 24, reason="relocated to cover the north")
    assert (op["before"], op["after"]) == (0, 24)
    assert resources.allocate(s, "amb", ["c2"], "r", 10, choose=nearest_to(25))[0]["unit"] == 0


# ---------------------------------------------------------------- joint bookings

def test_a_joint_booking_books_all_pools():
    s = world(amb=resources.pool(1, variable=True), doc=resources.pool(1, variable=True))
    resources.allocate(s, "doc", ["earlier"], "r", 40)          # the doctor is free from 40
    out, problem = resources.allocate_joint(s, [{"pool": "amb", "patient": "p", "duration": 60},
                                                {"pool": "doc", "patient": "p", "duration": 60}], "r",
                                            together=True)
    assert problem is None and [(a["resource"], a["start"]) for a in out] == [("amb", 40), ("doc", 40)]
    assert out[0]["joint"] == out[1]["joint"]


def test_a_failed_joint_booking_leaves_no_partial_booking():
    s = world(amb=resources.pool(1, variable=True), doc=resources.pool(1, variable=True))
    resources.allocate(s, "doc", ["earlier"], "r", 100)
    before = copy.deepcopy(s["resources"])
    out, problem = resources.allocate_joint(s, [{"pool": "amb", "patient": "p", "duration": 30},
                                                {"pool": "doc", "patient": "p", "duration": 30, "latest": 50}], "r")
    assert out == [] and "after the latest acceptable" in problem
    assert s["resources"] == before                             # the ambulance is not booked either


def test_a_joint_booking_together_moves_past_a_block():
    s = world(amb=resources.pool(1, variable=True), doc=resources.pool(1, variable=True))
    resources.block(s, "amb", 0, 10, 50)
    out, problem = resources.allocate_joint(s, [{"pool": "amb", "patient": "p", "duration": 30},
                                                {"pool": "doc", "patient": "p", "duration": 30}], "r",
                                            together=True)
    assert problem is None and {a["start"] for a in out} == {50}


# ---------------------------------------------------------------- bounded state, records, history

def test_finished_bookings_leave_the_state_and_stay_in_the_records():
    from planspiel.scenarios import illness_x as engine
    from planspiel.scenarios.illness_x_policies import POLICIES
    final, records = core.run(engine.initial_state(5, patients=3, spacing_min=0), POLICIES["scan_now"], engine)
    allocs = [a for r in records for a in r["allocations"]]
    assert allocs and all(a["booking"].startswith("scan_2:") for a in allocs)
    assert all(b["until"] > final["clock"] for b in final["resources"]["scan_2"]["bookings"])
    rebuilt = resources.history(engine.initial_state(5, patients=3, spacing_min=0), records)["scan_2"]
    assert sorted(rebuilt["bookings"]) == sorted(a["booking"] for a in allocs)
    assert resources.history_problems(engine.initial_state(5, patients=3, spacing_min=0), records) == []


def test_operations_go_to_the_record_not_the_state():
    """A tiny world whose event releases a booking early and blocks a unit."""
    class E:
        SCENARIO = {"version": "t"}

        @staticmethod
        def apply(s, actions):
            for pid, a in actions.items():
                if a.get("action") == "go":
                    b = resources.allocate(s, "amb", [pid], "r", 100)[0]
                    core.schedule(s, s["clock"] + 30, "early", booking=b["booking"])

        @staticmethod
        def handle(s, ev):
            if ev["kind"] == "early":
                resources.release(s, "amb", ev["booking"], reason="early")
                resources.block(s, "amb", 0, s["clock"], s["clock"] + 10, reason="cleaning")
            return None

        @staticmethod
        def validate(s, pid, a):
            return a, None

        @staticmethod
        def observe(s, pid):
            return {}

        @staticmethod
        def finished(s):
            return False

    s = core.new_state(1, E.SCENARIO, 1000)
    s["resources"]["amb"] = resources.pool(1, variable=True)
    s["pending"] = ["p1"]
    s2, _, rec = core.step(s, {"p1": {"action": "go"}}, E)
    assert [o["op"] for o in rec["resource_ops"]] == ["release", "block"]
    assert all(set(o) >= {"op", "resource", "booking", "unit", "at", "before", "after", "reason", "result"}
               for o in rec["resource_ops"])
    assert "last_ops" not in s2["resources"]["amb"] and "last_allocations" not in s2["resources"]["amb"]
    assert s2["resources"]["amb"]["bookings"] == []             # ended at 30, pruned
    assert s2["resources"]["amb"]["blocks"][0]["until"] == 40   # still active at 30


def test_history_finds_a_double_booking_across_a_continuation_boundary():
    """The pruned state cannot show it; the records of both runs together do."""
    start = world(amb=resources.pool(1, variable=True))
    run1 = [{"allocations": [{"resource": "amb", "booking": "amb:1", "patient": "a", "unit": 0, "start": 0,
                              "until": 100, "units": 1}], "resource_ops": []}]
    run2 = [{"allocations": [{"resource": "amb", "booking": "amb:2", "patient": "b", "unit": 0, "start": 50,
                              "until": 120, "units": 1}], "resource_ops": []}]
    assert resources.history_problems(start, run1) == [] and resources.history_problems(start, run2) == []
    found = resources.history_problems(start, run1 + run2)
    assert any("booked twice at once (history)" in x for x in found)
    released = [{"allocations": [], "resource_ops": [
        {"op": "release", "resource": "amb", "booking": "amb:1", "unit": 0, "at": 50, "before": {},
         "after": {"until": 50}, "reason": "", "result": "done"}]}]
    assert resources.history_problems(start, run1 + released + run2) == []   # released in time: fine
    ghost = [{"allocations": [], "resource_ops": [
        {"op": "cancel", "resource": "amb", "booking": "amb:7", "unit": 0, "at": 0, "before": {}, "after": None,
         "reason": "", "result": "done"}]}]
    assert any("never allocated" in x for x in resources.history_problems(start, ghost))


def test_long_runs_keep_the_state_bounded():
    """Bounded concurrent demand over a long horizon: the pool's size plateaus."""
    s = world(amb=resources.pool(3, variable=True))
    sizes = []
    for t in range(0, 20_000, 10):
        s["clock"] = t
        resources.allocate(s, "amb", [f"p{t}"], "r", 25)
        resources.take_records(s)
        resources.prune(s)
        sizes.append(len(json.dumps(s["resources"])))
    first, second = sizes[: len(sizes) // 2], sizes[len(sizes) // 2:]
    assert max(second) <= 1.1 * max(first) and max(sizes) < 2_000


def test_branch_equals_rerun_with_resource_operations():
    """Counterfactual replay with lifecycle operations: a branch from a checkpoint
    ends where the same policy from the start ends."""
    from planspiel.scenarios import triage_desk as engine
    from planspiel.checks import casts
    policy = next(iter(casts(engine).values()))
    start = engine.initial_state(3, patients=8, spacing_min=0, doctors=2)
    final, records = core.run(start, policy, engine)
    states = [start]
    for r in records:
        states.append(core.playback(states[-1], [r], engine))
    k = len(records) // 2
    branched, _ = core.run(states[k], policy, engine)
    assert core.digest(branched) == core.digest(final)


@pytest.mark.parametrize("call,match", [
    (lambda: resources.block(world(m=resources.pool(1)), "m", 3, 0, 10), "no unit"),
    (lambda: resources.block(world(m=resources.pool(1)), "m", 0, 10, 10), "end after"),
    (lambda: resources.move(world(m=resources.pool(1)), "m", 0, 5), "no unit attributes"),
])
def test_wrong_lifecycle_use_is_an_error(call, match):
    with pytest.raises(ValueError, match=match):
        call()


def test_a_random_workload_keeps_every_invariant_across_continuation_boundaries():
    """Stress: many units, random allocations, joint bookings, overlapping breakdowns, early
    releases and cancellations - the scenario resolves every conflict as it must; the runtime
    invariants hold after every step and the history over all records (split into 'runs') holds."""
    import random
    rnd = random.Random(7)
    s = world(amb=resources.pool(8, variable=True), doc=resources.pool(4, variable=True))
    start = copy.deepcopy(s)
    records = []
    for t in range(0, 6000, 15):
        s["clock"] = t
        for _ in range(rnd.randint(0, 3)):
            pool = rnd.choice(["amb", "doc"])
            resources.allocate(s, pool, [f"p{t}_{rnd.random():.6f}"], "r", rnd.randint(10, 120))
        if rnd.random() < 0.3:
            resources.allocate_joint(s, [{"pool": "amb", "patient": f"j{t}", "duration": rnd.randint(20, 90)},
                                         {"pool": "doc", "patient": f"j{t}", "duration": rnd.randint(20, 90),
                                          "latest": t + rnd.randint(0, 200)}], "r", together=rnd.random() < 0.5)
        if rnd.random() < 0.15:                                    # a breakdown: resolve every conflict
            pool = rnd.choice(["amb", "doc"])
            unit = rnd.randrange(len(s["resources"][pool]["next_free"]))
            op = resources.block(s, pool, unit, t, t + rnd.randint(30, 300), reason="breakdown")
            for c in op["conflicts"]:
                if c["kind"] == "active":
                    resources.release(s, pool, c["booking"], at=t, reason="breakdown")
                else:
                    resources.cancel(s, pool, c["booking"], reason="breakdown")
        for pool in ("amb", "doc"):
            for b in list(s["resources"][pool]["bookings"]):
                if rnd.random() < 0.03:
                    (resources.release if b["start"] <= t else resources.cancel)(s, pool, b["id"])
        allocations, ops = resources.take_records(s)
        resources.prune(s)
        records.append({"allocations": allocations, "resource_ops": ops})
        for name, p in s["resources"].items():
            assert resources.problems(p) == [], (t, name)
    assert sum(len(r["allocations"]) for r in records) > 500
    assert resources.history_problems(start, records) == []
    for cut in (100, 200, 300):                                    # the same history split into runs
        assert resources.history_problems(start, records[:cut] + records[cut:]) == []
    assert len(json.dumps(s["resources"])) < 6000                  # bounded
