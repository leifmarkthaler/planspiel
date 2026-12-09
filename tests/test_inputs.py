"""Recorded external inputs (core.step's `inputs`) and the informant's view."""

import copy
import types

import pytest

from planspiel import core
from planspiel.scenarios import cauda_equina


def hearing(base=cauda_equina):
    """cauda_equina with a phone: receive() keeps what the parent said, observe()
    shows it, informant() is what the parent knows (symptoms, and whether
    the bladder has changed - not the scan results nor the diagnosis)."""
    m = types.ModuleType("hearing")
    m.__dict__.update({k: v for k, v in vars(base).items() if not k.startswith("__")})

    def receive(state, pid, value):
        if not isinstance(value, dict) or "said" not in value:
            return "an input is {said: [...]}"
        state["patients"][pid].setdefault("heard", []).append(value["said"])
        return None

    def observe(state, pid):
        return {**base.observe(state, pid), "heard": state["patients"][pid].get("heard", [])}

    def informant(state, pid):
        p = state["patients"][pid]
        return {"symptoms": list(p["symptoms"]), "wetting": p["hidden"]["bladder"] > 0}

    m.receive, m.observe, m.informant = receive, observe, informant
    m.observations = lambda state: {pid: observe(state, pid) for pid in state["pending"]}
    return m


def _start(sc, seed=3):
    return sc.initial_state(seed, patients=2, spacing_min=0)


def _run_with_inputs(sc, seed=3):
    """Each moment: a parent's words (from the informant's view) as the input."""
    state, records = _start(sc, seed), []
    obs = sc.observations(state)
    while not state["done"]:
        views = core.informants(state, sc)
        said = {pid: {"said": ["numb" if v["symptoms"] else "fine", state["decisions"]]} for pid, v in views.items()}
        actions = {pid: cauda_equina.POLICIES["scan_first"](o) for pid, o in obs.items()}
        state, obs, record = core.step(state, actions, sc, said)
        records.append(record)
    return state, records


def test_an_input_is_received_recorded_and_seen_next():
    sc = hearing()
    state = _start(sc)
    obs = sc.observations(state)
    pid = state["pending"][0]
    nxt, nxt_obs, record = core.step(state, {p: {"action": "wait", "hours": 1} for p in obs},
                                     sc, {pid: {"said": ["since this morning"]}})
    assert record["inputs"] == {pid: {"said": ["since this morning"]}}
    assert record["input_hash"] == core.digest(record["inputs"]) and record["invalid_inputs"] == {}
    assert nxt["patients"][pid]["heard"] == [["since this morning"]]
    assert "heard" not in state["patients"][pid]                    # the input state is not changed
    if pid in nxt_obs:
        assert nxt_obs[pid]["heard"] == [["since this morning"]]


def test_playback_feeds_the_recorded_inputs_back():
    sc = hearing()
    final, records = _run_with_inputs(sc)
    assert any(r["inputs"] for r in records)
    assert core.digest(core.playback(_start(sc), records, sc)) == core.digest(final)
    without = [{**r, "inputs": {}} for r in records]                 # the inputs matter
    with pytest.raises(AssertionError, match="diverged"):
        core.playback(_start(sc), without, sc)


def test_a_rejected_input_is_recorded_not_raised():
    sc = hearing()
    state = _start(sc)
    pid = state["pending"][0]
    _, _, record = core.step(state, {}, sc, {pid: {"words": "?"}})
    assert record["invalid_inputs"] == {pid: "an input is {said: [...]}"}


@pytest.mark.parametrize("make,match", [
    (lambda sc, s: core.step(s, {}, sc, {"p9": {"said": []}}), "do not decide"),
    (lambda sc, s: core.step(s, {}, cauda_equina, {s["pending"][0]: {"said": []}}), "takes no inputs"),
    (lambda sc, s: core.step(s, {}, sc, {s["pending"][0]: {"said": (1, 2)}}), "not plain JSON"),
])
def test_a_wrong_input_is_an_error(make, match):
    sc = hearing()
    with pytest.raises(ValueError, match=match):
        make(sc, _start(sc))


def test_the_informant_knows_more_than_the_agent_and_changes_nothing():
    sc = hearing()
    state = _start(sc, seed=7)
    before = core.digest(state)
    views = core.informants(state, sc)
    assert set(views) == set(state["pending"]) and core.digest(state) == before
    assert all("wetting" not in o for o in sc.observations(state).values())
    assert core.informants(state, cauda_equina) == {}                # a scenario without one


def test_an_informant_that_changes_the_state_is_caught():
    sc = hearing()

    def meddling(state, pid):
        state["patients"][pid]["symptoms"].append("told")
        return {}
    sc.informant = meddling
    with pytest.raises(AssertionError, match="informant"):
        core.informants(_start(sc), sc)
