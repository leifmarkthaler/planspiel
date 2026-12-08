"""Scenarios as plug-ins: the registry, the generic checks, the tutorial's
example (cauda_equina), the kernel's guard on observe(), and inspecting an
archive by replay - all without Gleitzeit."""
import copy
import types

import pytest

from gleitzeit_simulator import core
from gleitzeit_simulator.archive import write_archive
from gleitzeit_simulator.checks import check_scenario
from gleitzeit_simulator.replay import diff, load_archive, replay
from gleitzeit_simulator.scenarios import cauda_equina, load, resolve, spondylodiscitis


def test_load_by_name_and_by_module_path():
    assert load("cauda_equina") is cauda_equina
    assert load("gleitzeit_simulator.scenarios.spondylodiscitis") is spondylodiscitis
    with pytest.raises(TypeError, match="lacks"):
        load("gleitzeit_simulator.scenarios.spondylodiscitis_policies")       # a module, not a scenario


def test_policies_and_switching_for_any_scenario():
    assert resolve(cauda_equina, "mri_all>discharge@2", 2) is cauda_equina.POLICIES["mri_all"]
    assert resolve(cauda_equina, "mri_all>discharge@2", 3) is cauda_equina.POLICIES["discharge"]
    assert resolve(spondylodiscitis, "no_mri", 1)({"results": [], "orders_pending": [], "treatments": [],
                                                    "time_h": 0}) == {"action": "order_labs"}
    with pytest.raises(KeyError, match="scripted"):
        resolve(cauda_equina, "mri_now", 1)


@pytest.mark.parametrize("engine, worlds", [
    (cauda_equina, [{}, {"patients": 3, "spacing_min": 0}, {"patients": 3, "spacing_min": 0, "mri_units": 2}]),
    (spondylodiscitis, [{}, {"patients": 2, "spacing_min": 0}]),
])
def test_the_scenarios_pass_the_generic_checks(engine, worlds):
    failures = check_scenario(engine, range(8), worlds)
    assert not any(failures.values()), {k: v[:3] for k, v in failures.items() if v}


def test_the_checks_catch_a_leak_and_nondeterminism():
    leaky = types.ModuleType("leaky")
    leaky.__dict__.update({k: getattr(cauda_equina, k) for k in dir(cauda_equina) if not k.startswith("__")})
    leaky.observe = lambda state, pid: {**cauda_equina.observe(state, pid),
                                        "hidden": state["patients"][pid]["hidden"]}
    leaky.observations = lambda state: {pid: leaky.observe(state, pid) for pid in state["pending"]}
    assert check_scenario(leaky, range(2))["no leak"]

    calls = {"n": 0}

    def drifting(seed, **world):
        calls["n"] += 1
        state = cauda_equina.initial_state(seed, **world)
        state["scenario"] = {**state["scenario"], "note": calls["n"]}       # a different world each call
        return state
    drifty = types.ModuleType("drifty")
    drifty.__dict__.update(leaky.__dict__)
    drifty.observe, drifty.observations = cauda_equina.observe, cauda_equina.observations
    drifty.initial_state = drifting
    assert check_scenario(drifty, range(2))["determinism"]


def test_observe_must_not_change_the_state():
    broken = types.ModuleType("broken")
    broken.__dict__.update({k: getattr(cauda_equina, k) for k in dir(cauda_equina) if not k.startswith("__")})

    def observe(state, pid):
        core.draw(state, f"exam:{pid}")             # a draw on the real state, not a copy
        return cauda_equina.observe(state, pid)
    broken.observe = observe
    start = cauda_equina.initial_state(3)
    with pytest.raises(AssertionError, match="observe"):
        core.step(start, {p: {"action": "order_mri"} for p in start["pending"]}, broken)


def test_the_example_allocates_the_scanner_by_its_rule():
    start = cauda_equina.initial_state(176, patients=2, spacing_min=0)
    assert start["pending"] == ["p1", "p2"] and start["patients"]["p2"]["symptoms"] == ["saddle numbness"]
    _, _, record = core.step(start, {"p1": {"action": "order_mri"}, "p2": {"action": "order_mri"}}, cauda_equina)
    first, second = record["allocations"]
    assert (first["patient"], first["rank"], second["patient"]) == ("p2", 1, "p1")   # numbness first
    assert second["start"] - first["start"] == 120 and first["competing"] == 2


def _world(engine, seed, policy, start=None, **world):
    state = start or engine.initial_state(seed, **world)
    s, obs, steps = state, engine.observations(state), []
    while not s["done"]:
        s, obs, record = core.step(s, {p: policy(o) for p, o in obs.items()}, engine)
        steps.append((record, s))
    return state, steps


def test_an_archive_can_be_inspected_by_replay(tmp_path):
    e = cauda_equina
    start, steps = _world(e, 176, e.POLICIES["scan_first"], patients=2, spacing_min=0)
    checkpoint = steps[0][1]
    _, branch_steps = _world(e, 176, e.POLICIES["mri_all"], start=checkpoint)
    write_archive(str(tmp_path), [
        {"id": "original", "start_state": start, "steps": steps},
        {"id": "branch", "kind": "branch", "parent": {"world": "original", "after_decision": 1},
         "start_state": checkpoint, "steps": branch_steps},
    ], "gleitzeit_simulator.scenarios.cauda_equina")
    archive = load_archive(str(tmp_path))
    replayed = replay(archive, "original")
    assert [s["decision"] for s in replayed] == [1, 2, 3, 4]
    assert all(s["observations_verified"] for s in replayed[1:])
    assert replayed[0]["observations"]["p2"]["symptoms"] == ["saddle numbness"]
    d = diff(archive, "original", "branch")
    assert d["same_state_until_decision"] == 1 and d["first_different_decision"] == 2
    assert d["ends"]["original"]["outcomes"]["p1"]["missed"] and not d["ends"]["branch"]["outcomes"]["p1"]["missed"]

    # a changed record is caught by the replay
    path = tmp_path / "records" / "original.jsonl"
    lines = path.read_text().splitlines()
    import json
    r = json.loads(lines[1])
    r["applied_actions"]["p1"] = {"action": "order_mri"}
    lines[1] = json.dumps(r, sort_keys=True)
    path.write_text("\n".join(lines) + "\n")
    with pytest.raises(AssertionError, match="leaves the recorded course"):
        replay(load_archive(str(tmp_path)), "original")


def test_spondylodiscitis_hashes_did_not_move():
    """The plug-in refactoring left the reference scenario's worlds byte for byte as they were."""
    from gleitzeit_simulator.scenarios.spondylodiscitis_policies import POLICIES
    final, _ = core.run(spondylodiscitis.initial_state(7, patients=2, spacing_min=0), POLICIES["mri_now"],
                        spondylodiscitis)
    assert core.digest(copy.deepcopy(final)) == REFERENCE_7_TWO_TOGETHER_MRI_NOW


REFERENCE_7_TWO_TOGETHER_MRI_NOW = "sha256:9ca3648dcc068ec57ba039079d83469957f731e2a22178a1109be8d4d8054988"   # recorded at f2a1685, before the refactoring


def _variant(name, **overrides):
    m = types.ModuleType(name)
    m.__dict__.update({k: getattr(cauda_equina, k) for k in dir(cauda_equina) if not k.startswith("__")})
    m.__dict__.update(overrides)
    return m


def test_the_information_check_finds_hidden_information_under_another_name():
    """A field that is no hidden key but carries the truth - the leak the key check cannot see."""
    def observe(state, pid):
        h = state["patients"][pid]["hidden"]
        return {**cauda_equina.observe(state, pid),
                "risk_score": round((2 + 5 * h["compression"]) if h["ces"] else 3 * h["compression"], 2)}
    leaky = _variant("leaky_score", observe=observe)
    leaky.observations = lambda state: {pid: observe(state, pid) for pid in state["pending"]}
    details = {}
    failures = check_scenario(leaky, range(30), [{}, {"patients": 3, "spacing_min": 0}], details=details)
    assert not failures["no leak"]                         # no hidden key in sight
    assert any("risk_score proves ces = True" in f for f in failures["information"])
    # declared, it is reported - not a failure
    declared = _variant("declared_score", observe=observe,
                        REVEALING={**cauda_equina.REVEALING,
                                   "ces": {**cauda_equina.REVEALING["ces"], "risk_score": "a test"},
                                   "compression": {"risk_score": "a test"}})
    declared.observations = leaky.observations
    assert not check_scenario(declared, range(30), [{}, {"patients": 3, "spacing_min": 0}])["information"]


def test_the_information_check_finds_a_copy_of_a_continuous_value():
    def observe(state, pid):
        return {**cauda_equina.observe(state, pid), "pressure": state["patients"][pid]["hidden"]["compression"]}
    copying = _variant("copying", observe=observe)
    copying.observations = lambda state: {pid: observe(state, pid) for pid in state["pending"]}
    failures = check_scenario(copying, range(30), [{"patients": 3, "spacing_min": 0}])
    assert any("pressure copies compression" in f for f in failures["information"])


def test_the_reference_scenarios_declare_what_they_reveal():
    for engine in (cauda_equina, spondylodiscitis):
        details = {}
        assert not check_scenario(engine, range(30), [{}, {"patients": 3, "spacing_min": 0}],
                                  details=details)["information"]
        assert details["information"] and all(f["declared"] for f in details["information"])


def test_replay_and_verify_refuse_another_engine(tmp_path, monkeypatch):
    """A replay proves an archive only under the engine that recorded it."""
    from gleitzeit_simulator import identity
    from gleitzeit_simulator.verify import verify
    start, steps = _world(cauda_equina, 176, cauda_equina.POLICIES["mri_all"], patients=2, spacing_min=0)
    write_archive(str(tmp_path), [{"id": "w", "start_state": start, "steps": steps}],
                  "gleitzeit_simulator.scenarios.cauda_equina")
    assert verify(str(tmp_path), replay=True)["replay_engine"]["same"]
    other = {**identity.engine_identity(), "commit": "0" * 40}
    monkeypatch.setattr(identity, "engine_identity", lambda: other)
    refused = verify(str(tmp_path), replay=True)
    assert not refused["verified"] and "replay refused" in refused["failures"][0]
    assert refused["checked"]["replayed_steps"] == 0
    allowed = verify(str(tmp_path), replay=True, allow_other_engine=True)
    assert allowed["verified"] and allowed["replay_engine"]["allowed_other"]
    assert verify(str(tmp_path))["verified"]                  # level 1 does not need the engine
    with pytest.raises(ValueError, match="allow-other-engine"):
        replay(load_archive(str(tmp_path)), "w")
    assert replay(load_archive(str(tmp_path)), "w", allow_other_engine=True)


@pytest.mark.parametrize("engine, policy", [(cauda_equina, "mri_all"), (spondylodiscitis, "mri_now")])
def test_replay_shows_any_scenario(tmp_path, capsys, engine, policy):
    """The inspection output works for every scenario's records (their allocation fields differ)."""
    from gleitzeit_simulator.replay import show
    from gleitzeit_simulator.scenarios import policies
    start, steps = _world(engine, 5, policies(engine)[policy], patients=2, spacing_min=0)
    write_archive(str(tmp_path), [{"id": "w", "start_state": start, "steps": steps}], engine.__name__)
    show(load_archive(str(tmp_path)), "w", hidden=True)
    out = capsys.readouterr().out
    assert "-> p1" in out or "-> p2" in out                 # an allocation was shown
    assert "under the engine that recorded them" in out
