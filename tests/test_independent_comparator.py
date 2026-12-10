"""The independent SimPy implementation of the causal reference
(independent/causal_reference_simpy.py, written from
docs/validation/causal-reference-spec.md): it shares no code with Planspiel,
and both agree with the specification patient by patient."""

import ast
import importlib.util
import os

import pytest

simpy = pytest.importorskip("simpy")

from planspiel import core  # noqa: E402
from planspiel.scenarios import causal_reference as planspiel_ref, effective  # noqa: E402

PATH = os.path.join(os.path.dirname(__file__), "..", "independent", "causal_reference_simpy.py")
spec = importlib.util.spec_from_file_location("causal_reference_simpy", PATH)
ind = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ind)


def test_it_imports_nothing_from_planspiel():
    tree = ast.parse(open(PATH).read())
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    names += [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert not [m for m in names if m.split(".")[0] in ("planspiel", "gleitzeit")], names
    assert set(m.split(".")[0] for m in names) <= {"argparse", "hashlib", "json", "random", "statistics", "sys",
                                                   "typing", "simpy"}


@pytest.mark.parametrize("agent", ind.AGENTS)
def test_the_simpy_simulation_equals_the_specification(agent):
    for seed in range(100):
        assert ind.simulate(seed, 10, agent) == ind.closed_form(seed, 10, agent)


def _planspiel(seed, agent, n=10, noise="keyed"):
    state, k = planspiel_ref.initial_state(seed, patients=n, noise=noise), 0
    while not state["done"]:
        k += 1
        obs = planspiel_ref.observations(state)
        state = core.step(state, {p: planspiel_ref.POLICIES[effective(agent, k)](o) for p, o in obs.items()},
                          planspiel_ref)[0]
    return {pid: planspiel_ref.outcome(state, pid) for pid in sorted(state["patients"])}


@pytest.mark.parametrize("agent", ind.AGENTS)
def test_planspiel_and_simpy_agree_patient_by_patient(agent):
    for seed in range(100):
        assert _planspiel(seed, agent) == ind.simulate(seed, 10, agent)


def test_the_keyed_uniform_is_the_same_function():
    for seed in range(20):
        for var in ("baseline_x", "outcome_u"):
            for pid in ("p01", "p10"):
                assert ind.R(seed, var, pid) == core.keyed({"seed": seed}, var, pid)


def test_a_broken_coupling_is_seen_in_the_independent_implementation_too():
    """Its own sequential generator: different numbers than Planspiel's, the
    same defect - the baseline shifts between policies."""
    res = ind.agreement(seeds=30)
    assert res["simpy_equals_closed_form"] == res["worlds"]
    assert res["sequential_differs_from_closed_form"] > 0.9 * res["worlds"]
    assert res["sequential_baseline_shifts_between_policies"] >= 25


def test_common_random_numbers_reduce_the_variance_of_the_comparison():
    """Matched seeds against independent seeds, same estimator: both unbiased,
    the matched estimate several times less variable (shared U: Y(1) <= Y(0))."""
    e = ind.efficiency(seeds_per_estimate=20, replications=150)
    for design in ("matched", "independent"):
        assert abs(e[design]["mean"] - -0.15) < 4 * e[design]["sd"] / 150 ** 0.5
    assert e["variance_ratio_independent_over_matched"] > 2


# ---------------------------------------------------------------- fixed vectors, derived outside Python

# Seed 3, ten patients. R(3, variable, pid) computed with `shasum -a 256` and `bc` from the spec's
# definition (no Python); outcomes derived by hand from the spec's risk table:
# X high: p01 .216, p02 .454, p03 .250, p05 .464, p08 .384, p09 .431; low: p04 .666, p06 .910,
# p07 .851, p10 .746. Untreated adverse (U < p0): p03 (U .3176 < .40), p09 (U .2867 < .40); no other.
HIGH = {"p01", "p02", "p03", "p05", "p08", "p09"}
R_VECTORS = {("baseline_x", "p01"): 0.216322366532, ("outcome_u", "p03"): 0.317646115042,
             ("outcome_u", "p09"): 0.286742682769, ("baseline_x", "p04"): 0.666435827293}
EXPECTED = {   # agent -> (treated patients, adverse patients)
    "treat_none": (set(), {"p03", "p09"}),
    "treat_all": ({f"p{i:02d}" for i in range(1, 11)}, set()),
    "treat_high": (HIGH, set()),
    "treat_none>treat_all@5": ({"p06", "p07", "p08", "p09", "p10"}, {"p03"}),    # the switch after decision 5
    "treat_all>treat_none@3": ({"p01", "p02", "p03"}, {"p09"}),
}


def test_the_keyed_uniform_matches_vectors_computed_with_shasum_and_bc():
    for (var, pid), want in R_VECTORS.items():
        assert ind.R(3, var, pid) == pytest.approx(want, abs=1e-11)
        assert core.keyed({"seed": 3}, var, pid) == pytest.approx(want, abs=1e-11)


@pytest.mark.parametrize("agent", sorted(EXPECTED))
def test_all_three_implementations_match_the_hand_derived_vectors(agent):
    treated, adverse = EXPECTED[agent]
    for name, got in (("simpy", ind.simulate(3, 10, agent)), ("closed form", ind.closed_form(3, 10, agent)),
                      ("planspiel", _planspiel(3, agent))):
        assert {p for p, v in got.items() if v["treated"]} == treated, name
        assert {p for p, v in got.items() if v["adverse"]} == adverse, name
        assert {p for p, v in got.items() if v["high_risk"]} == HIGH, name


@pytest.mark.parametrize("u, adverse_untreated_low", [(0.2, False), (0.19999999, True)])
def test_the_threshold_is_strict_in_every_implementation(monkeypatch, u, adverse_untreated_low):
    """Y = 1[U < p]: U exactly at p(0, low) = 0.20 is not adverse."""
    def fake_r(seed, variable, key):
        return 0.9 if variable == "baseline_x" else u              # every patient low risk
    monkeypatch.setattr(ind, "R", fake_r)
    for got in (ind.simulate(1, 3, "treat_none"), ind.closed_form(1, 3, "treat_none")):
        assert all(v["adverse"] is adverse_untreated_low for v in got.values())
    monkeypatch.setattr(planspiel_ref, "_noise", lambda state, variable, pid: fake_r(0, variable, pid))
    assert all(v["adverse"] is adverse_untreated_low for v in _planspiel(1, "treat_none", n=3).values())
