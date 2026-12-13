"""Declarative scripted policies (decision 0029, 0.5.4): a policy in the model's own language, reading
only what its role observes - so a model needs no Python and no LLM to be tested or compared."""
import json
import sys
import types

import pytest

from planspiel import core, scenarios
from planspiel.model import Model, ModelError, compile_into, set_, fire

REF = scenarios.load("declarative_reference")


def _module(M, tag, policies=None):
    name = f"_policy_{tag}"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    compile_into(mod.__dict__, M, policies=policies)
    return mod


def _reference_with_declared_policies():
    """declarative_reference's model, its three Python policies written as declared policies."""
    M = Model.from_spec(json.loads(json.dumps(REF.MODEL)))
    M.policy("d_treat_all", "patient", {"treat": "True"})
    M.policy("d_treat_none", "patient", {"treat": "False"})
    M.policy("d_treat_high", "patient", {"treat": "high_risk"})
    return M


def _trajectory(mod, seed, policy, **world):
    state = mod.initial_state(seed=seed, **world)
    final, records = core.run(state, policy, mod)
    return [(r["applied_actions"], r["resulting_state_hash"]) for r in records], core.digest(final)


@pytest.mark.parametrize("python,declared", [("treat_all", "d_treat_all"), ("treat_none", "d_treat_none"),
                                             ("treat_high", "d_treat_high")])
def test_a_declared_policy_acts_exactly_like_its_python_twin(python, declared):
    M = _reference_with_declared_policies()
    mod = _module(M, "twin")
    try:
        pols = scenarios.policies(mod)
        twin = scenarios.policies(REF)[python]
        for seed in range(8):
            for world in ({}, {"patients": 4}):
                ours = _trajectory(mod, seed, pols[declared], **world)
                theirs = _trajectory(mod, seed, twin, **world)
                assert ours == theirs, (python, seed, world)
    finally:
        sys.modules.pop("_policy_twin", None)


def _small(policy_fields, role="clinician", **extra):
    M = Model("p", version="0.1", horizon_min=600, subjects=2, arrival="0", params={"cutoff": 40})
    M.baseline("infected", "bernoulli(0.5)")                                      # hidden
    M.state("crp", init="80 if infected else 5")                                   # hidden
    M.measure("crp_lab", of="crp + normal(0, 1)", on=["start"], delay=60)          # released at 60
    M.event("review", at="120")
    M.action("treat", role=role, fields={"antibiotics": {"type": "bool"}}, on=["review"],
             effects=[set_("crp", "crp / 2")])
    M.event("end", at="300", terminal=True)
    M.outcome("crp", "crp", kind="count")
    M.policy("threshold", role, policy_fields, **extra)
    return M


def test_a_policy_reads_released_measurements_and_parameters():
    mod = _module(_small({"antibiotics": "crp_lab > cutoff"}), "threshold")
    try:
        state = mod.initial_state(seed=3)
        final, records = core.run(state, scenarios.policies(mod)["threshold"], mod)
        truth = mod.truth(final)
        decided = {pid: a["antibiotics"] for r in records for key, a in r["applied_actions"].items() if a
                   for pid in [core.who(key)["subject"]]}
        assert decided and all(decided[pid] == truth[pid]["infected"] for pid in decided)   # crp 80 vs 5
    finally:
        sys.modules.pop("_policy_threshold", None)


@pytest.mark.parametrize("fields,message", [
    ({"antibiotics": "infected"}, "sees only what role clinician observes"),       # a hidden baseline
    ({"antibiotics": "crp > 40"}, "sees only what role clinician observes"),       # a hidden state
    ({"antibiotics": "bernoulli(0.5)"}, "random draw"),
    ({"antibiotics": "occurred('review')"}, "read the subject's record"),
    ({"dose": "1"}, "not a field of an action of role clinician"),
])
def test_a_policy_cannot_see_hidden_truth_or_draw(fields, message):
    with pytest.raises(ModelError, match=message):
        _module(_small(fields), "bad")
    sys.modules.pop("_policy_bad", None)


def test_a_policy_of_a_role_without_actions_is_refused():
    M = _small({"antibiotics": "True"})
    M.policy("other", "nurse", {"antibiotics": "True"})
    with pytest.raises(ModelError, match="no action of role 'nurse'"):
        _module(M, "role")
    sys.modules.pop("_policy_role", None)


def test_policies_are_part_of_the_model_and_its_identity():
    a = _small({"antibiotics": "crp_lab > cutoff"})
    b = _small({"antibiotics": "crp_lab > 50"})
    assert a.digest() != b.digest()                                     # another policy, another model
    spec = json.loads(json.dumps(a.spec(), sort_keys=True))
    assert Model.from_spec(spec).digest() == a.digest() and spec["policies"]["threshold"]["role"] == "clinician"


def test_a_declared_and_a_python_policy_may_not_share_a_name():
    M = _small({"antibiotics": "True"})
    with pytest.raises(ModelError, match="declared in the model and given in Python"):
        _module(M, "clash", policies={"clinician": {"threshold": lambda o: {}}})
    sys.modules.pop("_policy_clash", None)


def test_declared_policies_against_an_independent_oracle():
    """Acceptance (decision 0029): the model played by declared policies gives, world by world, what an
    oracle written from the specification - no Planspiel code - says."""
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
    import independent_declarative as oracle
    mod = _module(_reference_with_declared_policies(), "oracle")
    try:
        pols = scenarios.policies(mod)
        compared = 0
        for policy in oracle.POLICIES:
            for seed in range(20):
                for patients in (1, 5, 10):
                    state = mod.initial_state(seed=seed, patients=patients)
                    final, _ = core.run(state, pols[policy], mod)
                    truth = {pid: {k: mod.outcome(final, pid)[k] for k in ("high_risk", "treated", "adverse")}
                             for pid in scenarios.subjects(mod, final)}
                    assert truth == oracle.world(seed, patients, policy), (policy, seed, patients)
                    compared += patients
        assert compared == 3 * 20 * 16
    finally:
        sys.modules.pop("_policy_oracle", None)


def test_the_oracle_catches_a_wrong_policy():
    """Negative control: the oracle is not a mirror - a policy that differs from the specification fails."""
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
    import independent_declarative as oracle
    M = Model.from_spec(json.loads(json.dumps(REF.MODEL)))
    M.policy("d_treat_high", "patient", {"treat": "not high_risk"})            # the opposite rule
    mod = _module(M, "wrong")
    try:
        mismatched = 0
        for seed in range(10):
            state = mod.initial_state(seed=seed, patients=5)
            final, _ = core.run(state, scenarios.policies(mod)["d_treat_high"], mod)
            truth = {pid: {k: mod.outcome(final, pid)[k] for k in ("high_risk", "treated", "adverse")}
                     for pid in scenarios.subjects(mod, final)}
            mismatched += truth != oracle.world(seed, 5, "d_treat_high")
        assert mismatched == 10
    finally:
        sys.modules.pop("_policy_wrong", None)
