"""Scenarios as plug-ins: the registry, the generic checks, the tutorial's
example (cauda_equina), the kernel's guard on observe(), and inspecting an
archive by replay - all without Gleitzeit."""
import copy
import types

import pytest

from planspiel import core
from planspiel.checks import check_scenario
from planspiel.scenarios import cauda_equina, load, resolve, spondylodiscitis


def test_load_by_name_and_by_module_path():
    assert load("cauda_equina") is cauda_equina
    assert load("planspiel.scenarios.spondylodiscitis") is spondylodiscitis
    with pytest.raises(TypeError, match="lacks"):
        load("planspiel.scenarios.spondylodiscitis_policies")       # a module, not a scenario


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


def test_spondylodiscitis_hashes_did_not_move():
    """The plug-in refactoring left the reference scenario's worlds byte for byte as they were."""
    from planspiel.scenarios.spondylodiscitis_policies import POLICIES
    final, _ = core.run(spondylodiscitis.initial_state(7, patients=2, spacing_min=0), POLICIES["mri_now"],
                        spondylodiscitis)
    assert core.digest(copy.deepcopy(final)) == REFERENCE_7_TWO_TOGETHER_MRI_NOW


REFERENCE_7_TWO_TOGETHER_MRI_NOW = "sha256:26665960ae6ae8d8621fc483afb1d8b55d8500f65d8c9e083b9239bb70679852"
# 0.5.4: horizon contract 2 (F9) - the second patient's tick at exactly H (4320) is processed; under contract 1
# it was left in the queue after the first event at H ended the world. Nothing else in the world differs
# (clock, end, decisions, discharges compared). Contract 1 (0.3.0 - 0.5.3):
# sha256:48f6dbe51e306b10b6078e3022d80a78277a28419534218993a8b14caf700d3a
# 0.3.0: booking ids, `until` on every booking, finished bookings pruned - the state changed, the course
# did not (every reference world's steps, allocations and outcomes compared with 0.2.2: identical).
# Before 0.3.0 (recorded at f2a1685): sha256:9ca3648dcc068ec57ba039079d83469957f731e2a22178a1109be8d4d8054988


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




# ---------------------------------------------------------------- budget and calibration (lessons of an agent-written scenario)

def _bloated():
    """cauda_equina with an hourly history in the state - what an agent-written scenario did."""
    import types
    from planspiel.scenarios import cauda_equina as base
    m = types.ModuleType("bloated")
    m.__dict__.update({k: v for k, v in vars(base).items() if not k.startswith("__")})

    def handle(state, event):
        for p in state["patients"].values():
            p.setdefault("history", []).append({"t": state["clock"], "pad": "x" * 10000})
        return base.handle(state, event)
    m.handle = handle
    return m


def test_a_state_over_budget_fails_the_checks():
    from planspiel.checks import STATE_BUDGET, check_scenario
    details = {}
    res = check_scenario(_bloated(), range(1), [{}], details=details)
    assert res["budget"] and "playback rebuilds history" in res["budget"][0]
    assert max(r["max_state_bytes"] for r in details["run_stats"]) > STATE_BUDGET
    from planspiel.scenarios import cauda_equina
    details = {}
    assert check_scenario(cauda_equina, range(2), [{}], details=details)["budget"] == []
    assert {"max_state_bytes", "decision_moments", "repeated_share"} <= set(details["run_stats"][0])


def test_calibration_flags_a_free_intervention_and_a_measure_without_contrast():
    import types
    from planspiel.checks import calibration
    from planspiel.scenarios import causal_reference as base
    m = types.ModuleType("free")
    m.__dict__.update({k: v for k, v in vars(base).items() if not k.startswith("__")})
    m.SCENARIO = {**base.SCENARIO, "risk": {"untreated": {"low": 0.9, "high": 0.9},
                                            "treated": {"low": 0.0, "high": 0.0}}}
    m.initial_state = lambda seed, patients=10, noise="keyed", scenario=None: base.initial_state(
        seed, patients, noise, scenario or m.SCENARIO)
    flags = calibration(m, range(10), policies={"none": base.POLICIES["treat_none"],
                                                "all": base.POLICIES["treat_all"]})["flags"]
    assert any("does the intervention have a cost or a harm" in f for f in flags)
    assert calibration(base, range(10))["flags"] == []
    from planspiel.scenarios import triage_desk
    assert any("harmed" in f and "no contrast" in f for f in calibration(triage_desk, range(10))["flags"])


# ---------------------------------------------------------------- review of 3db11b6

def test_a_generator_of_seeds_checks_every_world():
    from planspiel.checks import check_scenario
    from planspiel.scenarios import cauda_equina
    details = {}
    check_scenario(cauda_equina, (s for s in range(2)), [{}, {"patients": 2, "spacing_min": 0}], details=details)
    assert {r["where"].split(" world ")[1].split(" policy")[0] for r in details["run_stats"]} == \
        {"{}", "{'patients': 2, 'spacing_min': 0}"}
    assert all("max_growth_bytes_per_step" in r for r in details["run_stats"])


def test_the_state_budget_is_configurable():
    from planspiel.checks import check_scenario
    from planspiel.scenarios import cauda_equina
    assert check_scenario(cauda_equina, range(1), [{}], state_budget=500)["budget"]
    assert not check_scenario(cauda_equina, range(1), [{}])["budget"]


def test_calibration_per_world_incomplete_worlds_and_categories():
    from planspiel.checks import calibration, calibration_report
    from planspiel.scenarios import triage_desk, cauda_equina
    res = calibration(triage_desk, (s for s in range(10)), [{"patients": 4},
                                                            {"patients": 12, "spacing_min": 0, "doctors": 1}])
    assert len(res["per_world"]) == 2
    # the uninformative world is named even though the pooled 'harmed' rate is not zero
    assert any(f.startswith("world {'patients': 4}: harmed") for f in res["flags"])
    assert not any(f.startswith("world {'patients': 12") and "harmed" in f for f in res["flags"])
    # a category is summarised by its frequencies
    res = calibration(cauda_equina, range(5))
    assert "counts" in next(iter(res["policies"].values()))["bladder"]
    assert "bladder " in calibration_report(res)
    short = calibration(cauda_equina, range(3), budget=1)
    assert short["incomplete"] and any("did not end within 1 decisions" in f for f in short["flags"])


def test_a_good_outcome_one_policy_never_reaches_is_worded_as_such():
    import types
    from planspiel.checks import _flags
    e = types.SimpleNamespace(METRICS={"cured": {"kind": "flag", "safety": True, "better": "higher"}})
    flags = _flags({"none": {"cured": {"rate": 0.0}}, "drug": {"cured": {"rate": 0.8}}}, e)
    assert flags and "none (nearly) never reaches it" in flags[0] and "eliminates" not in flags[0]
