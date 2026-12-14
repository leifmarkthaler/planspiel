"""The horizon contract (F9, 0.5.4): observation window [0, H], decision window [0, H).

Every expected value here is derived by hand from the contract (docs/validation/0.5.4-remediation/
horizon-oracle.md), never computed by the kernel: the event trace each case must produce, the final clock,
the end reason, what stays in the queue, the censored time outcome. The probe engine only records what it
is given - it has no logic of its own that the expectations could depend on.

Only API that existed at 5df5f00 is used (new_state, schedule, first_moment, step, run, playback, digest),
so on 5df5f00 these tests fail for the substantive reason - the trace, clock or end - not a missing name."""
import copy

import pytest

from planspiel import core

H = 100


class Probe:
    """Records every event it handles as (clock, name). An event's payload says what else happens:
    spawn  - schedule these (name, at-offset, priority) now (offset 0: at the same minute)
    ask    - this decider becomes due
    leave  - the subject leaves (time outcome stops)
    end    - finished() says so afterwards (the scenario's own end)
    An applied action {"effect_at": t, "name": n} schedules event n at t (its effect)."""

    def handle(self, s, ev):
        s.setdefault("trace", []).append((s["clock"], ev["name"]))
        for name, offset, priority in ev.get("spawn", []):
            core.schedule(s, s["clock"] + offset, "e", priority=priority, name=name)
        if ev.get("leave"):
            s["left_at"] = s["clock"]
        if ev.get("end"):
            s["finished"] = True
        return ev.get("ask")

    def validate(self, s, pid, action):
        return action, None

    def apply(self, s, applied):
        for pid, a in sorted(applied.items()):
            if a and "effect_at" in a:
                core.schedule(s, a["effect_at"], "e", priority=5, name=a["name"])

    def finished(self, s):
        return "all done" if s.get("finished") else False

    def observe(self, s, pid):
        return {"minute": s["clock"]}

    def observations(self, s):
        return {pid: self.observe(s, pid) for pid in s["pending"]}


def world(*events, horizon=H, arrived=10):
    """events: (at, name, extras) - scheduled in this order (equal times keep it)."""
    s = core.new_state(1, {"version": 1}, horizon, arrived=arrived)
    for at, name, extra in events:
        core.schedule(s, at, "e", priority=extra.pop("priority", 5), name=name, **extra)
    return s


def time_in_system(s):
    """The censored time outcome the oracle defines: from arrival to leaving, or to the end of the
    world's observation (its final clock) when the subject never left."""
    return s.get("left_at", s["clock"]) - s["arrived"]


def queue_times(s):
    return sorted(e[0] for e in s["queue"])


# ---------------------------------------------------------------- no decider: first_moment


def test_before_at_and_after_the_horizon():
    s = core.first_moment(world((99, "a", {}), (100, "b", {}), (101, "c", {})), Probe())
    assert s["trace"] == [(99, "a"), (100, "b")]                 # at H: processed; after H: not
    assert (s["clock"], s["done"], s["end"]) == (100, True, "horizon")
    assert queue_times(s) == [101]                                 # left untouched, never handled


def test_several_events_at_the_horizon_all_processed_in_queue_order():
    s = core.first_moment(world((100, "late", {"priority": 7}), (100, "first", {"priority": 1}),
                                (100, "second", {"priority": 1})), Probe())
    # order: time, then priority, then order of scheduling
    assert s["trace"] == [(100, "first"), (100, "second"), (100, "late")]
    assert (s["clock"], s["end"]) == (100, "horizon") and s["queue"] == []


def test_events_created_at_the_horizon_are_processed():
    s = core.first_moment(world((100, "parent", {"spawn": [("child", 0, 5), ("too_late", 1, 5)]})), Probe())
    assert s["trace"] == [(100, "parent"), (100, "child")]
    assert queue_times(s) == [101] and s["end"] == "horizon"


def test_a_first_arrival_after_the_horizon_changes_nothing():
    s = core.first_moment(world((150, "arrival", {})), Probe())
    assert "trace" not in s                                        # nothing handled
    assert (s["clock"], s["done"], s["end"]) == (100, True, "horizon")   # observed to H
    assert queue_times(s) == [150]


def test_a_terminal_event_then_queued_events():
    # the scenario's finished() is asked after the events of a moment (unchanged): the events before the
    # horizon still run; the event after H does not; the horizon ends the world first
    s = core.first_moment(world((50, "discharge", {"end": True}), (60, "x", {}), (120, "y", {})), Probe())
    assert s["trace"] == [(50, "discharge"), (60, "x")]
    assert (s["clock"], s["end"]) == (100, "horizon") and queue_times(s) == [120]
    # with nothing after it, the scenario's own end, at its own time
    s = core.first_moment(world((50, "discharge", {"end": True}), (60, "x", {})), Probe())
    assert (s["clock"], s["end"]) == (60, "all done")


def test_the_time_outcome_is_censored_at_the_horizon():
    # arrived at 10, never leaves; last event 70, next event 130: observed to H = 100 -> 90 minutes
    s = core.first_moment(world((70, "x", {}), (130, "y", {})), Probe())
    assert s["clock"] == 100 and time_in_system(s) == 90
    # leaving at H counts (the window includes H): 100 - 10
    s = core.first_moment(world((100, "leave", {"leave": True}), (130, "y", {})), Probe())
    assert time_in_system(s) == 90 and s["left_at"] == 100
    # leaving after H is not observed: censored at H
    s = core.first_moment(world((70, "x", {}), (130, "leave", {"leave": True})), Probe())
    assert "left_at" not in s and time_in_system(s) == 90


# ---------------------------------------------------------------- deciders: step


def test_a_decider_due_before_the_horizon_is_asked():
    """Positive control - unchanged behaviour (passes on 5df5f00 too, by design)."""
    s = core.first_moment(world((90, "ask", {"ask": "d1"}), (95, "x", {})), Probe())
    assert s["pending"] == ["d1"] and s["clock"] == 90 and not s["done"]


def test_a_decider_due_at_the_horizon_is_not_asked_and_does_not_stop_the_other_events_at_h():
    # at H: the effect of the action committed at 90 (scheduled by apply), then the events at H scheduled
    # before it - in queue order; a decider due at H is not asked, the later events at H still run
    s = core.first_moment(world((90, "ask", {"ask": "d1"}), (100, "ask_at_h", {"ask": "d2", "priority": 1}),
                                (100, "after", {"priority": 6})), Probe())
    s2, obs, rec = core.step(s, {"d1": {"effect_at": 100, "name": "effect"}}, Probe())
    assert s2["trace"] == [(90, "ask"), (100, "ask_at_h"), (100, "effect"), (100, "after")]
    assert s2["pending"] == [] and obs == {} and (s2["clock"], s2["done"], s2["end"]) == (100, True, "horizon")
    assert [e["name"] for e in rec["processed_events"]] == ["ask_at_h", "effect", "after"]


def test_an_action_committed_before_the_horizon_takes_effect_at_it_but_not_after():
    s = core.first_moment(world((90, "ask", {"ask": "d1"})), Probe())
    at_h, _, _ = core.step(s, {"d1": {"effect_at": 100, "name": "effect"}}, Probe())
    assert at_h["trace"][-1] == (100, "effect")
    after_h, _, _ = core.step(s, {"d1": {"effect_at": 101, "name": "effect"}}, Probe())
    assert after_h["trace"] == [(90, "ask")] and after_h["clock"] == 100 and queue_times(after_h) == [101]


def test_a_step_never_handles_an_event_after_the_horizon():
    s = core.first_moment(world((90, "ask", {"ask": "d1"}), (150, "late", {})), Probe())
    s2, _, rec = core.step(s, {"d1": {}}, Probe())
    assert s2["trace"] == [(90, "ask")] and rec["processed_events"] == []
    assert (s2["clock"], s2["end"]) == (100, "horizon") and queue_times(s2) == [150]


# ---------------------------------------------------------------- replay, branches, full reruns


def _policy(o):
    return {"effect_at": o["minute"] + 7, "name": "effect"}


def _world_with_decisions():
    events = [(t, f"ask{t}", {"ask": "d1"}) for t in (20, 45, 80, 96)] + [(130, "late", {})]
    return core.first_moment(world(*events), Probe())


def test_replay_branch_and_full_rerun_end_alike():
    start = _world_with_decisions()
    final, records = core.run(copy.deepcopy(start), _policy, Probe())
    # hand-derived: decisions at 20, 45, 80, 96; effects at 27, 52, 87, 103 (after H: never handled)
    assert [t for t, _ in final["trace"]] == [20, 27, 45, 52, 80, 87, 96]
    assert (final["clock"], final["end"]) == (100, "horizon") and queue_times(final) == [103, 130]
    # replay: the recorded actions again - the same final state
    assert core.digest(core.playback(copy.deepcopy(start), records, Probe())) == core.digest(final)
    # a branch after decision 2 continued with the same policy, and a full rerun: the same end
    state = copy.deepcopy(start)
    for record in records[:2]:
        state, _, _ = core.replay_step(state, record, Probe())
    branched, _ = core.run(state, _policy, Probe())
    rerun, _ = core.run(copy.deepcopy(start), _policy, Probe())
    assert core.digest(branched) == core.digest(final) == core.digest(rerun)


def test_a_same_time_cascade_beyond_the_limit_is_an_error_never_a_world(monkeypatch):
    monkeypatch.setattr(core, "CASCADE_LIMIT", 100, raising=False)

    class Cascade(Probe):
        def handle(self, s, ev):
            s["n"] = s.get("n", 0) + 1
            if s["n"] < 300:                                       # 300 events at minute 50
                core.schedule(s, 50, "e", name="again")
            return None

    with pytest.raises(Exception) as caught:
        core.first_moment(world((50, "again", {})), Cascade())
    assert "cascade" in str(caught.value)


# ---------------------------------------------------------------- the order of ends (GA-5)


def test_finished_with_nothing_left_ends_on_its_own_terms_at_its_own_time():
    s = core.first_moment(world((50, "discharge", {"end": True})), Probe())
    assert s["trace"] == [(50, "discharge")] and (s["clock"], s["end"]) == (50, "all done")


def test_finished_with_an_event_after_h_queued_ends_at_the_horizon():
    s = core.first_moment(world((50, "discharge", {"end": True}), (120, "y", {})), Probe())
    assert s["trace"] == [(50, "discharge")]
    assert (s["clock"], s["end"]) == (100, "horizon") and queue_times(s) == [120]


def test_finished_exactly_at_h_ends_at_the_horizon():
    s = core.first_moment(world((100, "discharge", {"end": True})), Probe())
    assert s["trace"] == [(100, "discharge")] and (s["clock"], s["end"]) == (100, "horizon")


def test_a_terminal_event_does_not_stop_the_moment_at_once():
    s = core.first_moment(world((50, "discharge", {"end": True}), (50, "same", {"priority": 6}), (60, "x", {})),
                          Probe())
    assert s["trace"] == [(50, "discharge"), (50, "same"), (60, "x")] and (s["clock"], s["end"]) == (60, "all done")
