"""Action-level interventions (0.4.1): "A!k=<action>" - after decision k the next
decision is replaced by the action and the policy A continues (do(A_k+1 = a)),
unlike the policy switch "A>B@k". Checked against causal_reference's closed form."""
import json

import pytest

from forced_provenance import annotate
from planspiel import core
from planspiel.experiment import Experiment, intervention_effects, intervention_jobs
from planspiel.scenarios import causal_reference as cr
from planspiel.scenarios import effective, intervention, resolve, switch_problem


def test_the_spec_is_parsed_and_wrong_ones_are_refused():
    assert intervention('treat_none!3={"treat": true}') == {"base": "treat_none", "k": 3, "decider": None,
                                                            "deciders": [], "action": {"treat": True}}
    assert intervention('treat_none!0|p01={"treat": true}')["decider"] == "p01"
    # a bound key set (0.5.5): exactly these deciders, whoever else is due decides by the policy
    two = intervention('treat_none!0|p01|p02={"treat": true}')
    assert two["deciders"] == ["p01", "p02"] and two["decider"] == "p01"
    assert effective('treat_none!0|p01|p02={"treat": true}', 1, "p03") == "treat_none"
    assert effective('treat_none!0|p01|p02={"treat": true}', 1, "p02").startswith("do:")
    assert switch_problem('treat_none!0||p02={"treat": true}')
    assert intervention("treat_none") is None and intervention("treat_none>treat_all@2") is None
    for bad in ['treat_none!x={"treat": true}', 'treat_none!2={not json', 'treat_none!2=[1]',
                'treat_none!2', 'ollama:qwen!2={"treat": true}', 'a>b@1!2={"treat": true}']:
        assert switch_problem(bad), bad
    assert switch_problem('treat_none!2={"treat": true}') is None


def test_effective_replaces_only_the_decision_after_k_and_only_for_its_decider():
    spec = 'treat_none!2={"treat": true}'
    assert [effective(spec, n) for n in (1, 2, 4)] == ["treat_none"] * 3
    assert effective(spec, 3) == 'do:{"treat": true}'
    one = 'treat_none!2|p03={"treat": true}'
    assert effective(one, 3, "p03").startswith("do:") and effective(one, 3, "p04") == "treat_none"
    assert resolve(cr, spec, 3)({"patient": "p03", "risk_group": "low"}) == {"treat": True}
    assert resolve(cr, spec, 4)({"patient": "p04", "risk_group": "low"}) == {"treat": False}


def run_spec(engine, start, spec, budget=200):
    """A world with an agent spec resolved per decision moment and decider - as
    Gleitzeit's decide task does (workflow.due / decide)."""
    state, records = start, []
    observations = engine.observations(state)
    for _ in range(budget):
        if state["done"]:
            break
        n = state["decisions"] + 1
        actions = {k: resolve(engine, spec, n, None, k)(o) for k, o in observations.items()}
        state, observations, rec = core.step(state, actions, engine)
        records.append(annotate(rec, spec, actions, engine))      # the provenance advance records (forced or scripted)
    return state, records


@pytest.mark.parametrize("base,action", [("treat_none", {"treat": True}), ("treat_all", {"treat": False}),
                                         ("treat_high", {"treat": True})])
def test_an_intervention_changes_exactly_its_patients_outcome_by_the_closed_form(base, action):
    """causal_reference: patient i decides at moment i. do(treat) for patient k+1 changes
    patient k+1 by Y(a) - Y(policy) and nobody else; the oracle (E7) agrees."""
    for seed in range(25):
        world = {"patients": 8}
        original, _ = run_spec(cr, cr.initial_state(seed, **world), base)
        for k in (0, 3, 7):
            spec = f"{base}!{k}=" + json.dumps(action)
            final, _ = run_spec(cr, cr.initial_state(seed, **world), spec)
            target = cr._pid(k + 1)
            for pid in final["patients"]:
                a, b = cr.outcome(original, pid), cr.outcome(final, pid)
                if pid != target:
                    assert a == b
                else:
                    assert b["treated"] == action["treat"]
                    h = final["patients"][pid]["hidden"]
                    assert b["adverse"] == (h["y1"] if action["treat"] else h["y0"])
            assert cr.oracle(final, spec, world) == []
            assert {pid: cr.outcome(final, pid) for pid in final["patients"]} == cr.expected(seed, world, spec)


def test_the_experiment_takes_an_interventions_block_and_refuses_wrong_ones():
    base = {"name": "x", "scenario": "causal_reference", "seeds": [0], "agents": ["treat_none", "treat_all"]}
    Experiment.model_validate({**base, "interventions": {"of_agents": ["treat_none"],
                                                         "actions": [{"treat": True}]}})
    with pytest.raises(ValueError, match="fields"):
        Experiment.model_validate({**base, "interventions": {"of_agents": ["treat_none"],
                                                             "actions": [{"dose": 3}]}})
    with pytest.raises(ValueError, match="not among"):
        Experiment.model_validate({**base, "interventions": {"of_agents": ["treat_high"],
                                                             "actions": [{"treat": True}]}})


def original_row(seed=1, agent="treat_none", patients=6):
    final, records = run_spec(cr, cr.initial_state(seed, patients=patients), agent)
    return {"id": f"w{seed}", "agent": agent, "ok": True, "moments": len(records), "first_run_moments": len(records),
            "steps": [{"record": r, "state": None} for r in records], "final": final}


def test_jobs_per_depth_and_action_with_the_decider():
    from planspiel.experiment import Interventions
    o = original_row()
    jobs = intervention_jobs([o], Interventions(of_agents=["treat_none"], depths=[0.5],
                                                actions=[{"treat": True}, {"treat": False}], decider="first"))
    assert [j["k"] for j in jobs] == [3, 3]
    assert jobs[0]["spec"] == 'treat_none!3|p04={"treat":true}' and jobs[0]["alt"] == "do1"
    assert intervention(jobs[1]["spec"])["action"] == {"treat": False}
    assert intervention_jobs([o], None) == []


def test_descriptive_effects_count_changed_subjects():
    o = original_row()
    spec = 'treat_none!3={"treat":true}'
    final, records = run_spec(cr, cr.initial_state(1, patients=6), spec)
    branch = {"ok": True, "steps": [{"record": r, "state": s} for r, s in zip(records, [None] * (len(records) - 1)
                                                                               + [final])]}
    orig = {**o, "steps": o["steps"][:-1] + [{"record": o["steps"][-1]["record"], "state": o["final"]}]}
    pairs = [{"intervention": True, "original": orig, "branch": branch, "k": 3, "action": {"treat": True},
              "decider": None}]
    (g,) = intervention_effects(pairs, cr, "adverse")
    y0 = cr.outcome(o["final"], "p04")["adverse"]
    y1 = cr.outcome(final, "p04")["adverse"]
    assert g["worlds"] == 1 and g["applied"] == 1 and g["rejected"] == 0 and g["not_eligible"] == 0
    assert g["system"]["subjects"] == 6 and g["system"]["changed"] == int(y0 != y1) and g["replaced_decisions"] == 1
    assert g["system"]["mean_difference"] == round((int(y1) - int(y0)) / 6, 4)
    assert g["recipients"]["subjects"] == 1 and g["recipients"]["mean_difference"] == int(y1) - int(y0)
    assert g["peers"] == {"subjects": 5, "observed_pairs": 5, "changed": 0,                   # no interference here
                          "missing": {"original": 0, "branch": 0, "both": 0}, "only_original": 0, "only_branch": 0,
                          "mean_difference": 0.0, "mean_n": 5}


def test_a_rejected_intervention_is_counted_with_its_reason_and_left_out_of_the_effect():
    """An action the scenario refuses in that state is not an applied intervention."""
    o = original_row()
    spec = 'treat_none!3|p04={"treat":"yes"}'                 # not a bool: the form refuses it
    final, records = run_spec(cr, cr.initial_state(1, patients=6), spec)
    assert records[3]["invalid_actions"]
    branch = {"ok": True, "steps": [{"record": r, "state": None} for r in records[:-1]]
              + [{"record": records[-1], "state": final}]}
    orig = {**o, "steps": o["steps"][:-1] + [{"record": o["steps"][-1]["record"], "state": o["final"]}]}
    pairs = [{"intervention": True, "original": orig, "branch": branch, "k": 3, "action": {"treat": "yes"},
              "decider": "p04"}]
    (g,) = intervention_effects(pairs, cr, "adverse")
    assert (g["applied"], g["rejected"], g["not_eligible"], g["failed"]) == (0, 1, 0, 0)
    assert g["system"]["subjects"] == 0 and g["system"]["mean_difference"] is None
    assert sum(g["reasons"].values()) == 1
    pairs[0]["decider"] = "p05"                               # not due at decision 4, and p04 was forced instead:
    (g,) = intervention_effects(pairs, cr, "adverse")           # a substitute, not merely not eligible (0.5.5)
    assert g["substituted"] == 1 and g["not_eligible"] == 0 and g["decider"] == "p05"


def test_effects_are_kept_apart_per_world_configuration():
    o = original_row()
    final, records = run_spec(cr, cr.initial_state(1, patients=6), 'treat_none!3={"treat":true}')
    branch = {"ok": True, "steps": [{"record": r, "state": None} for r in records[:-1]]
              + [{"record": records[-1], "state": final}]}
    orig = {**o, "steps": o["steps"][:-1] + [{"record": o["steps"][-1]["record"], "state": o["final"]}]}
    pairs = [{"intervention": True, "original": {**orig, "config": {"seed": 1, "patients": n}}, "branch": branch,
              "k": 3, "action": {"treat": True}, "decider": None} for n in (6, 7)]
    groups = intervention_effects(pairs, cr, "adverse")
    assert sorted(g["world"]["patients"] for g in groups) == [6, 7] and all(g["worlds"] == 1 for g in groups)


def test_failed_worlds_are_counted_not_dropped():
    o = original_row()
    pairs = [{"intervention": True, "original": o, "branch": {"ok": False, "steps": []}, "k": 3,
              "action": {"treat": True}, "decider": None}]
    (g,) = intervention_effects(pairs, cr, "adverse")
    assert g["worlds"] == 1 and g["failed"] == 1 and g["applied"] == 0


def test_the_oracle_applies_a_named_intervention_only_to_its_decider():
    """A!k|<decider> naming someone not due at moment k+1: the world and the closed form
    are the policy's - the oracle must not apply it to whoever decides then."""
    world = {"patients": 6}
    for seed in range(15):
        wrong = 'treat_none!3|p02={"treat": true}'          # p02 decides at moment 2, not 4
        final, _ = run_spec(cr, cr.initial_state(seed, **world), wrong)
        assert cr.oracle(final, wrong, world) == []
        assert cr.expected(seed, world, wrong) == cr.expected(seed, world, "treat_none")
