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
