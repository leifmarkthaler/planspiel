"""Carried declarative models (decision 0029, 0.5.4): a model travels as its canonical spec - the
scenario argument every Gleitzeit task receives - and is compiled in memory on the worker; no file to
install, no code imported. Checked here through the task functions themselves (offline)."""
import json
import os
import sys

import pytest

from planspiel import core, scenarios
from planspiel.model import Model, ModelError, compile_into
from planspiel.workflow import admit, advance, decide

sys.path.insert(0, os.path.dirname(__file__))
from test_model_policies import _module, _reference_with_declared_policies  # noqa: E402


def _spec():
    return json.loads(json.dumps(_reference_with_declared_policies().spec(), sort_keys=True))


def test_a_carried_model_compiles_in_memory_once_per_digest():
    spec = _spec()
    m = scenarios.load(spec)
    assert m.__name__.startswith(scenarios.CARRIED_PREFIX) and m.CARRIED
    assert m.MODEL_DIGEST == core.digest(spec) and scenarios.load(json.loads(json.dumps(spec))) is m
    assert sorted(scenarios.policies(m)) == ["d_treat_all", "d_treat_high", "d_treat_none"]
    assert not hasattr(m, "__file__")                                     # nothing was imported from a file


def test_a_carried_model_gives_the_native_models_trajectories():
    native = _module(_reference_with_declared_policies(), "native")
    carried = scenarios.load(_spec())
    try:
        for policy in ("d_treat_all", "d_treat_none", "d_treat_high"):
            for seed in range(6):
                a = core.run(native.initial_state(seed=seed, patients=4), scenarios.policies(native)[policy], native)
                b = core.run(carried.initial_state(seed=seed, patients=4), scenarios.policies(carried)[policy], carried)
                assert [r["resulting_state_hash"] for r in a[1]] == [r["resulting_state_hash"] for r in b[1]]
                assert core.digest(a[0]) == core.digest(b[0])
    finally:
        sys.modules.pop("_policy_native", None)


def test_the_tasks_run_a_carried_model_from_their_input():
    """admit -> decide -> advance with the spec as their scenario: what a worker does."""
    spec = _spec()
    start = admit.fn(3, spec, {"patients": 2}, model=spec)
    assert start["scenario"] == spec and start["pending"]
    item = {**start["pending"][0], "agent": "d_treat_high", "decision": 1}
    decision = decide.fn(item, spec)
    after = advance.fn(start, [decision])
    assert after["record"]["decision"] == 1 and after["scenario"] == spec
    native = scenarios.load(spec)
    state, _, record = core.step(start["state"], {decision["actor"]: decision["action"]}, native)
    assert record["resulting_state_hash"] == after["record"]["resulting_state_hash"]


def test_a_run_whose_model_differs_from_its_scenario_is_refused():
    spec = _spec()
    other = json.loads(json.dumps(spec))
    other["params"]["p_high"] = 0.9
    with pytest.raises(ValueError, match="not the one"):
        admit.fn(3, spec, {"patients": 1}, model=other)


def test_what_a_carried_model_may_not_be():
    spec = _spec()
    with pytest.raises(ModelError, match="model schema"):
        scenarios.load({k: v for k, v in spec.items() if k not in ("order", "model_schema")})
    tampered = json.loads(json.dumps(spec))
    k = next(k for k, n in tampered["nodes"].items() if n.get("update"))
    tampered["nodes"][k]["update"] = tampered["nodes"][k]["update"].replace(" ", "")
    with pytest.raises(ModelError, match="digest differs"):
        scenarios.load(tampered)                                           # not canonical
    bad = json.loads(json.dumps(spec))
    bad["policies"]["d_treat_high"]["fields"]["treat"] = "adverse"         # a hidden node
    with pytest.raises(ModelError, match="sees only what"):
        scenarios.load(bad)

    def hook(state, subject):
        return None
    M = Model("hooked", version="0.1", horizon_min=100, subjects=1)
    M.state("x", init="0")
    M.event("tick", at="10")
    M.hook("h", hook, on=["tick"])
    with pytest.raises(ModelError, match="hooks .* are code"):
        scenarios.load(json.loads(json.dumps(M.spec())))


def test_a_model_file_and_an_experiment_that_names_it(tmp_path):
    from planspiel.experiment import Experiment
    path = tmp_path / "model.json"
    path.write_text(json.dumps(_spec()))
    m = scenarios.load(f"model:{path}")
    assert m.MODEL_DIGEST == core.digest(_spec())
    exp = Experiment.model_validate({"name": "carried", "scenario": f"model:{path}", "seeds": {"start": 0, "stop": 2},
                                     "agents": ["d_treat_none", "d_treat_all"], "worlds": {"patients": [3]}})
    assert exp.scenario_arg() == m.MODEL                                   # the tasks get the spec, not the path
    from planspiel.identity import scenario_identity
    ident = scenario_identity(exp.engine())
    assert ident["carried"] and ident["model_digest"] == m.MODEL_DIGEST


def test_the_ci_model_file_is_the_current_canonical_model():
    """experiments/models/declared-treatment.json (CI's live carried experiment) is rebuilt by this
    compiler - regenerate it when the canonical model changes."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "experiments", "models",
                        "declared-treatment.json")
    with open(path) as f:
        spec = json.load(f)
    assert Model.from_spec(spec).digest() == core.digest(spec) == core.digest(_spec())


@pytest.mark.parametrize("change,message", [
    (lambda s: s["params"].update({f"p{i}": "x" * 1000 for i in range(1100)}), "bytes of canonical JSON"),
    (lambda s: s.update(horizon_min=11 * 365 * 1440), "horizon"),
])
def test_a_carried_model_is_bounded_before_it_is_built(change, message):
    """Executable content from data (the auditor's boundary): size, horizon and periodic triggers are
    bounded before anything is compiled."""
    spec = _spec()
    change(spec)
    with pytest.raises(ModelError, match=message):
        scenarios.load(spec)


def test_too_many_parts_or_periodic_opportunities_are_refused():
    from planspiel.model import every
    M = Model("big", version="0.1", horizon_min=1440 * 365, subjects=1)
    for i in range(scenarios.CARRIED_LIMITS["parts"] + 1):
        M.state(f"s{i}", init="0")
    with pytest.raises(ModelError, match="at most 500"):
        scenarios.load(json.loads(json.dumps(M.spec())))
    M = Model("ticking", version="0.1", horizon_min=1440 * 365, subjects=1)
    M.state("x", init="0", update="x + 1", on=[every(1)])
    with pytest.raises(ModelError, match="periodic opportunities"):
        scenarios.load(json.loads(json.dumps(M.spec())))
    M = Model("ticking_ok", version="0.1", horizon_min=1440 * 30, subjects=1)
    M.state("x", init="0", update="x + 1", on=[every(60)])
    M.event("end", at="1440 * 29", terminal=True)
    assert scenarios.load(json.loads(json.dumps(M.spec()))).CARRIED
