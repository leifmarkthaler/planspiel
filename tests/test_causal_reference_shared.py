"""causal_reference_shared - interference through a shared treatment slot
(docs/validation/causal-reference-shared-spec.md). The acceptance criteria:
exact potential outcomes, exact direct / spillover / total effects, identical
disturbances across counterfactuals, allocation by the analytical rule,
replay = fresh run, the two-slot negative control, a no-op intervention, no
interference between pairs."""
import json

import pytest

from forced_provenance import annotate
from planspiel import core
from planspiel.checks import check_scenario
from planspiel.scenarios import causal_reference_shared as cs
from planspiel.scenarios import resolve

SEEDS = range(30)


def run_spec(start, spec, budget=500):
    """A world with an agent spec resolved per decision and decider (as Gleitzeit's decide task)."""
    state, records = start, []
    obs = cs.observations(state)
    for _ in range(budget):
        if state["done"]:
            break
        n = state["decisions"] + 1
        actions = {k: resolve(cs, spec, n, None, k)(o) for k, o in obs.items()}
        state, obs, rec = core.step(state, actions, cs)
        records.append(annotate(rec, spec, actions, cs))      # the provenance advance records (forced or scripted)
    return state, records


def do_first(base, j, treat):
    """Replace the first patient of pair j (decision 2j - 1): after decision 2j - 2."""
    return f"{base}!{2 * j - 2}=" + json.dumps({"treat": treat})


def ref(seed, pid, variable):
    return core.keyed({"seed": seed}, variable, pid)


def Y(seed, pid, treated):
    x = ref(seed, pid, "baseline_x") < cs.SCENARIO["p_high"]
    return ref(seed, pid, "outcome_u") < cs.risk(cs.SCENARIO, treated, x)


@pytest.mark.parametrize("slots", [1, 2])
def test_every_world_equals_the_closed_form(slots):
    world = {"pairs": 4, "slots": slots}
    specs = ["treat_none", "treat_all", "treat_high", "treat_none>treat_all@3", "treat_all!2={\"treat\": false}",
             "treat_high!4={\"treat\": true}"]
    for seed in SEEDS:
        for spec in specs:
            final, _ = run_spec(cs.initial_state(seed, **world), spec)
            assert final["done"] and cs.oracle(final, spec, world) == [], (seed, spec)


@pytest.mark.parametrize("slots", [1, 2])
def test_direct_spillover_and_total_effects_are_exact(slots):
    """do(A_first = 1) against do(A_first = 0), the second patient requesting (treat_all):
    D = Y_first(1) - Y_first(0); Z = Y_second(0) - Y_second(1) with one slot, 0 with two."""
    world = {"pairs": 4, "slots": slots}
    for seed in SEEDS:
        for j in range(1, 5):
            treated, _ = run_spec(cs.initial_state(seed, **world), do_first("treat_all", j, True))
            untreated, _ = run_spec(cs.initial_state(seed, **world), do_first("treat_all", j, False))
            first, second = cs._pid(2 * j - 1), cs._pid(2 * j)
            d = int(cs.outcome(treated, first)["adverse"]) - int(cs.outcome(untreated, first)["adverse"])
            z = int(cs.outcome(treated, second)["adverse"]) - int(cs.outcome(untreated, second)["adverse"])
            assert d == int(Y(seed, first, True)) - int(Y(seed, first, False))
            assert z == ((int(Y(seed, second, False)) - int(Y(seed, second, True))) if slots == 1 else 0)


def test_the_spillover_is_harmful_on_average_in_the_documented_case():
    """X_first low, X_second high: E[D] = -0.10, E[Z] = +0.20 (spec) - checked over many pairs."""
    d_sum = z_sum = n = 0
    for seed in range(400):
        for j in range(1, 6):
            first, second = cs._pid(2 * j - 1), cs._pid(2 * j)
            if ref(seed, first, "baseline_x") < 0.5 or ref(seed, second, "baseline_x") >= 0.5:
                continue                                   # keep low-risk first, high-risk second
            d_sum += int(Y(seed, first, True)) - int(Y(seed, first, False))
            z_sum += int(Y(seed, second, False)) - int(Y(seed, second, True))
            n += 1
    assert n > 300 and abs(d_sum / n - (-0.10)) < 0.04 and abs(z_sum / n - 0.20) < 0.05


def test_disturbances_are_identical_across_counterfactuals_and_pairs_do_not_interfere():
    for seed in SEEDS:
        original, _ = run_spec(cs.initial_state(seed, pairs=4), "treat_high")
        changed, _ = run_spec(cs.initial_state(seed, pairs=4), do_first("treat_high", 2, True))
        for pid, p in original["patients"].items():
            q = changed["patients"][pid]
            assert (p["x"], p["hidden"]["u"]) == (q["x"], q["hidden"]["u"])        # the same X and U
            if p["pair"] != 2:
                assert cs.outcome(original, pid) == cs.outcome(changed, pid)        # other pairs untouched


def test_allocation_follows_the_analytical_rule():
    for seed in SEEDS:
        final, records = run_spec(cs.initial_state(seed, pairs=4), "treat_all")
        allocated = sorted(a["patient"] for r in records for a in r["allocations"])
        treated = sorted(pid for pid, p in final["patients"].items() if p["treated"])
        assert allocated == treated == [cs._pid(2 * j - 1) for j in range(1, 5)]    # every first, no second
        assert all(final["patients"][cs._pid(2 * j)]["refused_slot"] for j in range(1, 5))


def test_a_replay_from_a_checkpoint_equals_a_fresh_run():
    spec = do_first("treat_high", 3, True)
    for seed in range(10):
        start = cs.initial_state(seed, pairs=4)
        original, records = run_spec(start, "treat_high")
        k = 4                                          # decisions 1..4 shared, the intervention at 5
        checkpoint = core.playback(start, records[:k], cs)
        state, obs = checkpoint, cs.observations(checkpoint)
        while not state["done"]:
            n = state["decisions"] + 1
            state, obs, _ = core.step(state, {kk: resolve(cs, spec, n, None, kk)(o) for kk, o in obs.items()}, cs)
        fresh, _ = run_spec(cs.initial_state(seed, pairs=4), spec)
        assert core.digest(state) == core.digest(fresh)


def test_a_no_op_intervention_reproduces_the_original_world():
    for seed in SEEDS:
        original, _ = run_spec(cs.initial_state(seed, pairs=4), "treat_high")
        x = original["patients"]["p05"]["x"]                     # pair 3's first patient: treat_high's own choice
        same, _ = run_spec(cs.initial_state(seed, pairs=4), do_first("treat_high", 3, bool(x)))
        assert core.digest(same) == core.digest(original)


def test_the_scenario_passes_every_kernel_check():
    assert not any(check_scenario(cs, range(10), [{}, {"slots": 2}]).values())


def test_the_oracle_applies_a_named_intervention_only_to_its_decider():
    world = {"pairs": 3}
    for seed in range(15):
        wrong = 'treat_all!2|p01={"treat": false}'           # moment 3 is p03's, not p01's
        final, _ = run_spec(cs.initial_state(seed, **world), wrong)
        assert cs.oracle(final, wrong, world) == []
        assert cs.expected(seed, world, wrong) == cs.expected(seed, world, "treat_all")


def test_recipients_peers_and_system_are_reported_apart():
    """The intervention effects separate the recipient from the peer whose slot it takes."""
    from planspiel.experiment import intervention_effects
    for seed in range(40):
        o, ro = run_spec(cs.initial_state(seed, pairs=2), "treat_all")
        spec = do_first("treat_all", 2, False)            # pair 2's first patient: not treated
        b, rb = run_spec(cs.initial_state(seed, pairs=2), spec)
        row = lambda f, r: {"ok": True, "steps": [{"record": x, "state": None} for x in r[:-1]]
                            + [{"record": r[-1], "state": f}], "agent": "treat_all", "config": {"pairs": 2}}
        (g,) = intervention_effects([{"intervention": True, "original": row(o, ro), "branch": row(b, rb), "k": 2,
                                      "action": {"treat": False}, "decider": None}], cs, "adverse")
        d = int(Y(seed, "p03", False)) - int(Y(seed, "p03", True))
        z = int(Y(seed, "p04", True)) - int(Y(seed, "p04", False))
        assert g["recipients"]["mean_difference"] == d and g["recipients"]["subjects"] == 1
        assert g["peers"]["subjects"] == 3 and g["peers"]["mean_difference"] == round(z / 3, 4)
        assert g["system"]["mean_difference"] == round((d + z) / 4, 4)
