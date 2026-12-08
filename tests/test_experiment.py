"""The batch runner's parts that need no Gleitzeit: the experiment description,
switching policies, the checks."""

import pytest
from pydantic import ValidationError

from gleitzeit_simulator import core
from gleitzeit_simulator.experiment import Experiment, contention_check, playback_check, wilson, world_id
from gleitzeit_simulator.scenarios import spondylodiscitis as engine
from gleitzeit_simulator.scenarios.spondylodiscitis_policies import POLICIES, resolve


def test_the_matrix():
    e = Experiment.model_validate({"name": "x", "seeds": {"start": 0, "stop": 2},
                                   "worlds": {"patients": [1, 2], "spacing_min": [30, 0], "mri_units": [1]},
                                   "agents": ["mri_now"]})
    configs = e.world_configs()
    assert len(configs) == 2 * 3                    # one patient: spacing 0 is left out
    assert world_id(configs[0], "ollama:qwen3.5:4b") == "s0-p1-sp30-u1-ollama_qwen3.5_4b"   # a file name in the archive


@pytest.mark.parametrize("bad", [{"agents": ["guess"]}, {"agents": []},
                                 {"branching": {"of_agents": ["mri_now"], "depths": [1.5]}}])
def test_a_wrong_experiment_is_refused(bad):
    with pytest.raises(ValidationError):
        Experiment.model_validate({"name": "x", "seeds": [1], "agents": ["mri_now"], **bad})


def test_a_switching_policy_equals_a_branch():
    """A>B@k from the start = the original up to k, then a branch with B."""
    start = engine.initial_state(4)
    state, obs, n = start, engine.observations(start), 0
    while not state["done"]:
        n += 1
        state, obs, _ = core.step(state, {p: resolve("mri_now>no_mri@3", n)(o) for p, o in obs.items()}, engine)
    original = engine.initial_state(4)
    o_obs = engine.observations(original)
    for _ in range(3):
        original, o_obs, _ = core.step(original, {p: POLICIES["mri_now"](x) for p, x in o_obs.items()}, engine)
    branched, _ = core.run(original, POLICIES["no_mri"], engine)
    assert core.digest(branched) == core.digest(state)


def test_the_checks_on_a_recorded_world():
    start = engine.initial_state(5, patients=2, spacing_min=0)
    state, obs, steps = start, engine.observations(start), []
    while not state["done"]:
        state, obs, record = core.step(state, {p: POLICIES["mri_now"](o) for p, o in obs.items()}, engine)
        steps.append({"record": record, "state": state})
    row = {"id": "w", "start": start, "steps": steps, "final_hash": core.digest(state), "config": {"patients": 2}}
    assert playback_check(row) is None and contention_check(row) is None
    steps[2]["record"]["applied_actions"] = {"p1": {"action": "discharge"}, "p2": {"action": "discharge"}}
    assert "replays to another state" in playback_check(row)


def test_wilson():
    assert wilson(0, 0) is None
    low, high = wilson(126, 126)
    assert high == 1.0 and 0.97 < low < 0.98
