"""The analytical causal reference (scenarios/causal_reference.py): known
structural equations, checked against an oracle that shares no code with the
simulation - and negative controls that must fail."""

import hashlib
import json

import pytest

from planspiel import core
from planspiel.checks import check_scenario
from planspiel.scenarios import causal_reference as c, contract, effective
from planspiel.experiment import evaluate, oracle_check

RISK = {(False, False): 0.20, (False, True): 0.40, (True, False): 0.10, (True, True): 0.20}   # (treated, high)


def keyed(seed, stream, key):
    """core.keyed reimplemented from its definition - the oracle shares no code with the kernel."""
    h = hashlib.sha256(b"keyed|" + json.dumps([seed, stream, key], sort_keys=True, separators=(",", ":"),
                                              ensure_ascii=False).encode()).digest()
    return int.from_bytes(h[:8], "big") / 2 ** 64


def oracle(seed, patients, agent):
    out = {}
    for i in range(1, patients + 1):
        pid = f"p{i:02d}"
        x = keyed(seed, "baseline_x", pid) < 0.5
        rule = effective(agent, i)
        treat = {"treat_none": False, "treat_all": True, "treat_high": x}[rule]
        out[pid] = {"high_risk": x, "treated": treat, "adverse": keyed(seed, "outcome_u", pid) < RISK[(treat, x)]}
    return out


def simulate(seed, agent, patients=10, noise="keyed"):
    state, records, n = c.initial_state(seed, patients=patients, noise=noise), [], 0
    while not state["done"]:
        n += 1
        obs = c.observations(state)
        state, _, rec = core.step(state, {k: c.POLICIES[effective(agent, n)](o) for k, o in obs.items()}, c)
        records.append(rec)
    return state, records


def test_the_scenario_passes_its_checks_and_contract():
    assert contract(c) == []
    assert not any(check_scenario(c, range(10), [{}, {"patients": 3}]).values())


@pytest.mark.parametrize("agent", ["treat_none", "treat_all", "treat_high", "treat_none>treat_all@5",
                                   "treat_all>treat_none@3"])
def test_every_patient_matches_the_independent_oracle(agent):
    for seed in range(60):
        final, _ = simulate(seed, agent)
        assert {pid: c.outcome(final, pid) for pid in final["patients"]} == oracle(seed, 10, agent)
        assert c.oracle(final, agent, {"patients": 10}) == []


def test_individual_counterfactuals_share_the_disturbance():
    """The same patient under both actions: X and U identical, Y(1) <= Y(0)."""
    for seed in range(100):
        none, _ = simulate(seed, "treat_none")
        all_, _ = simulate(seed, "treat_all")
        for pid in none["patients"]:
            a, b = none["patients"][pid], all_["patients"][pid]
            assert a["x"] == b["x"] and a["hidden"]["u"] == b["hidden"]["u"]
            assert b["adverse"] <= a["adverse"]


def test_the_risks_and_the_effect_within_monte_carlo_error():
    """0.30 untreated, 0.15 treated, difference -0.15 - over 1,000 seeds x 10
    patients (patients are independent here; the tolerance is 4 standard errors)."""
    y0 = y1 = n = 0
    for seed in range(1000):
        for v in oracle(seed, 10, "treat_none").values():
            y0 += v["adverse"]
        for v in oracle(seed, 10, "treat_all").values():
            y1 += v["adverse"]
        n += 10
    for got, true in ((y0 / n, 0.30), (y1 / n, 0.15)):
        assert abs(got - true) < 4 * (true * (1 - true) / n) ** 0.5
    d = (y1 - y0) / n
    assert abs(d - (-0.15)) < 4 * (0.15 * 0.85 / n) ** 0.5            # the difference is a 0/-1 variable


def test_unrelated_sequential_draws_do_not_move_the_keyed_noise():
    """treat_all triggers monitoring events that draw from a sequential stream;
    treat_none none - X and U are the same."""
    a, _ = simulate(3, "treat_all")
    b, _ = simulate(3, "treat_none")
    assert a["rng"].get("shared", 0) == 10 and b["rng"].get("shared", 0) == 0
    assert all(a["patients"][p]["hidden"]["u"] == b["patients"][p]["hidden"]["u"] for p in a["patients"])


def test_a_branch_from_a_checkpoint_equals_the_switch_and_the_oracle():
    """Original treat_none; after decision 4 continue with treat_all (kernel
    branch from the recorded state) = a fresh run of the switch spec = oracle."""
    state, n = c.initial_state(7), 0
    while n < 4:
        n += 1
        state = core.step(state, {k: c.POLICIES["treat_none"](o) for k, o in c.observations(state).items()}, c)[0]
    branched, _ = core.run(state, c.POLICIES["treat_all"], c)
    fresh, _ = simulate(7, "treat_none>treat_all@4")
    assert core.digest(branched) == core.digest(fresh)
    assert {p: c.outcome(fresh, p) for p in fresh["patients"]} == oracle(7, 10, "treat_none>treat_all@4")


# ---------------------------------------------------------------- negative controls: defects that must be caught

def test_a_broken_coupling_is_detected():
    """noise=sequential: X and U from one sequential stream that monitoring
    also draws from - baseline and disturbance shift with the policy."""
    shifted = 0
    for seed in range(50):
        none, _ = simulate(seed, "treat_none", noise="sequential")
        all_, _ = simulate(seed, "treat_all", noise="sequential")
        shifted += any(none["patients"][p]["hidden"]["u"] != all_["patients"][p]["hidden"]["u"]
                       for p in none["patients"])
        assert c.oracle(all_, "treat_all", {"patients": 10})             # the oracle sees it
    assert shifted == 50


def test_resampled_baseline_after_a_branch_is_detected(monkeypatch):
    """A defect that redraws the risk group after the branch point."""
    state, n = c.initial_state(5), 0
    while n < 4:
        n += 1
        state = core.step(state, {k: c.POLICIES["treat_none"](o) for k, o in c.observations(state).items()}, c)[0]
    real = c._noise
    monkeypatch.setattr(c, "_noise", lambda st, var, pid: 1 - real(st, var, pid) if var == "baseline_x" else
                        real(st, var, pid))
    branched, _ = core.run(state, c.POLICIES["treat_high"], c)
    assert c.oracle(branched, "treat_none>treat_high@4", {"patients": 10})


def test_a_stale_downstream_result_is_detected():
    """A branch that kept the original's outcomes after the switch (a reuse
    defect) disagrees with the oracle of the switch."""
    original, _ = simulate(11, "treat_none")
    stale = json.loads(json.dumps(original))
    for i in range(5, 11):
        stale["patients"][f"p{i:02d}"]["treated"] = True                # the decisions changed ...
    assert c.oracle(stale, "treat_none>treat_all@4", {"patients": 10})   # ... outcomes not recomputed


def test_e7_in_the_experiment_checks():
    good, _ = simulate(2, "treat_high")
    row = {"id": "w", "ok": True, "agent": "treat_high", "spec": "treat_high", "config": {"seed": 2, "patients": 10,
           "noise": "keyed"}, "start": c.initial_state(2), "steps": [{"state": good, "record": {"decision": 10}}],
           "method": "original",
           "incomplete": None, "statuses": [], "runs": []}
    assert oracle_check(row, c) is None
    bad, _ = simulate(2, "treat_high", noise="sequential")
    wrong = {**row, "steps": [{"state": bad, "record": {"decision": 10}}],
             "config": {**row["config"], "noise": "sequential"}}
    assert "structural model" in oracle_check(wrong, c)
    e7 = next(x for x in evaluate([row, wrong], [], c, False, {}, {})["checks"] if x["check"].startswith("E7"))
    assert e7["status"] == "failed" and e7["n"] == 2 and e7["passed"] == 1
