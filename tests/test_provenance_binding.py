"""The binding check, field by field (0.5.5, S5 correction).

provenance.binding_problems binds each model decision of a record to the exact decision task its id names in the
supplied source: the local iteration and map index give the due item; the item's actor, role and global decision,
the record's moment and the observation digest recomputed from the item are cross-checked with exact types; the
task's own decision result is compared field by field - decision id, task, all six producer fields, the governing
outcome and both readings, the prompt, form and answer hashes, the answer's length, transformations and mark - JSON
type-sensitively; the applied action against its record. Missing evidence is "unavailable: ...", a contradiction
"mismatch: ...", never an exception and never a verified default. The scope of "verified": the binding against the
supplied source (not which run supplied it to another consumer, not settings derivation - S7)."""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))
import provenance_runs as pr  # noqa: E402

from planspiel import names, workflow  # noqa: E402

ANSWERS = {"triage": '{"category": "urgent"}', "doctor": '{"disposition": "discharge"}'}
CAST = {"triage": "ollama:triage-urgent", "doctor": "openai:hosted/dispose-discharge"}
WORLD = {"patients": 2, "spacing_min": 0}


def pv():
    import importlib
    return importlib.import_module("planspiel.provenance")


def world(moments_per_run=90):
    return pr.simulate("triage_desk", CAST, ANSWERS, seed=0, world=WORLD, moments_per_run=moments_per_run)


def verdicts(runs, records):
    return pv().binding_problems(pr.as_sources(runs), records)


def first_model(records, role="doctor"):
    for r in records:
        for actor, p in r["agents"].items():
            if p.get("role") == role:
                return r, actor, p
    raise AssertionError("no decision of " + role)


# ---------------------------------------------------------------- valid worlds


@pytest.mark.parametrize("split", [90, 1], ids=["one run", "a run per moment"])
def test_valid_decisions_are_verified_in_one_run_and_split_runs(split):
    runs, records = world(split)
    assert len(runs) == (1 if split == 90 else 3) and [r["decision"] for r in records] == [1, 2, 3]
    found = verdicts(runs, records)
    assert len(found) == 4 and set(found.values()) == {"verified"}, found


def test_both_routes_and_legitimate_nulls():
    runs, records = world(1)
    _, _, local = first_model(records, "triage")
    _, _, hosted = first_model(records, "doctor")
    assert local["model"]["endpoint"] is None and local["model"]["response_id"] is None
    assert hosted["model"]["endpoint"] == "hosted" and hosted["model"]["response_id"]
    assert set(verdicts(runs, records).values()) == {"verified"}


# ---------------------------------------------------------------- one field altered: a mismatch naming it

ALTER = {
    "task": lambda p: p.update(task="run-1-other#1[0]"),
    "actor": lambda p: p.update(actor="doctor:d0/p9"),
    "moment (int)": lambda p: p.update(moment=p["moment"] + 1),
    "moment (bool)": lambda p: p.update(moment=True),
    "role": lambda p: p.update(role="triage"),
    "decision_id": lambda p: p.update(decision_id=p["decision_id"] + "x"),
    "identity (legacy key)": lambda p: p.update(identity="ollama:else"),
    **{f"producer {f}": (lambda f: lambda p: p["model"].update({f: "changed"}))(f)
       for f in ("provider", "endpoint", "model", "identity", "reported_model", "response_id")},
    "status": lambda p: p.update(status="rejected"),
    "proposal": lambda p: p.update(proposal={"disposition": "admit"}),
    "proposal (type)": lambda p: p.update(proposal={"disposition": 1}),
    "rejection": lambda p: p.update(rejection={"stage": "x"}),
    "reader": lambda p: p.update(reader="compat-v0"),
    "readings": lambda p: p.update(readings={"strict-v1": "other"}),
    "readers_agree": lambda p: p.update(readers_agree=False),
    "readers_agree (type)": lambda p: p.update(readers_agree=1),
    "prompt_sha256": lambda p: p.update(prompt_sha256="0" * 64),
    "form_sha256": lambda p: p.update(form_sha256="0" * 64),
    "answer original_sha256": lambda p: p["answer"].update(original_sha256="0" * 64),
    "answer original_chars": lambda p: p["answer"].update(original_chars=1),
    "answer derived_sha256": lambda p: p["answer"].update(derived_sha256="0" * 64),
    "answer transformations": lambda p: p["answer"].update(transformations=["x"]),
    "answer transformed": lambda p: p["answer"].update(transformed=True),
    "observation_sha256": lambda p: p.update(observation_sha256="sha256:" + "0" * 64),
    "applied_action": lambda p: p.update(applied_action={"disposition": "admit"}),
}


@pytest.mark.parametrize("split", [90, 1], ids=["one run", "split"])
@pytest.mark.parametrize("field", ALTER)
def test_each_recorded_field_is_bound(field, split):
    runs, records = world(split)
    records = copy.deepcopy(records)
    record, actor, p = first_model(records)
    ALTER[field](p)
    found = verdicts(runs, records)
    assert found[(actor, record["decision"])].startswith("mismatch"), (field, found[(actor, record["decision"])])
    others = {k: v for k, v in found.items() if k != (actor, record["decision"])}
    if field not in ("actor", "moment (int)", "moment (bool)"):
        assert set(others.values()) == {"verified"}, others


def test_settings_are_outside_the_verdict():
    """The binding does not establish the role's settings derivation (an independent plan does - S7): altered
    settings leave the verdict as it is, which says so."""
    runs, records = world()
    records = copy.deepcopy(records)
    _, _, p = first_model(records)
    p["settings"] = {"sent": {"seed": 9}}
    assert set(verdicts(runs, records).values()) == {"verified"}
    assert any("settings" in line for line in pv().VERIFIED_SCOPE["not"])


# ---------------------------------------------------------------- swaps: whole bindings and parts


def test_exchanged_bindings_within_a_role_and_across_roles_are_mismatches():
    runs, records = world()
    for pick in (lambda rs: [(rs[0], a) for a in rs[0]["agents"]],                       # two triage actors
                 lambda rs: [(rs[0], next(iter(rs[0]["agents"]))), (rs[1], next(iter(rs[1]["agents"])))]):  # roles
        recs = copy.deepcopy(records)
        (ra, a), (rb, b) = pick(recs)
        pa, pb = ra["agents"][a], rb["agents"][b]
        for key in ("decision_id", "task", "model"):
            pa[key], pb[key] = pb[key], pa[key]
        found = verdicts(runs, recs)
        assert found[(a, ra["decision"])].startswith("mismatch") and found[(b, rb["decision"])].startswith("mismatch")


def test_a_sub_task_of_a_decision_is_not_its_decision_task():
    runs, records = world()
    records = copy.deepcopy(records)
    record, actor, p = first_model(records)
    run, results, ids = runs[0]
    name = next(n for n, i in ids.items() if i == p["task"])
    sub = name.replace(names.decision("doctor"), names.decision("doctor") + "_model")
    ids[sub], results[sub] = "run-1-sub", results[name]
    p["task"], p["decision_id"] = "run-1-sub", "run-1/run-1-sub"
    assert verdicts(runs, records)[(actor, record["decision"])].startswith("mismatch")


def test_a_due_item_of_another_role_or_moment_is_a_mismatch():
    runs, records = world()
    record, actor, p = first_model(records)
    run, results, ids = runs[0]
    due = f"{names.due('doctor', True)}#{record['decision']}"
    results[due] = [dict(results[due][0], decision=7)]
    assert verdicts(runs, records)[(actor, record["decision"])].startswith("mismatch")
    results[due] = [dict(results[due][0], decision=record["decision"], role="triage")]
    assert verdicts(runs, records)[(actor, record["decision"])].startswith("mismatch")


# ---------------------------------------------------------------- missing evidence: unavailable, no exception


@pytest.mark.parametrize("remove", ["run", "task id", "decision result", "decision result null", "due result",
                                    "start record", "observation in the due item"])
def test_missing_evidence_is_unavailable(remove):
    runs, records = world()
    record, actor, p = first_model(records)
    run, results, ids = runs[0]
    name = next(n for n, i in ids.items() if i == p["task"])
    due = f"{names.due('doctor', True)}#{int(name.split('#')[1].split('[')[0])}"
    sources = pr.as_sources(runs)
    if remove == "run":
        sources = {}
    elif remove == "task id":
        del ids[name]
    elif remove == "decision result":
        del results[name]
    elif remove == "decision result null":
        results[name] = None
    elif remove == "due result":
        del results[due]
    elif remove == "start record":
        del results["admit"]
    else:
        results[due] = [{k: v for k, v in item.items() if k != "observation"} for item in results[due]]
    found = pv().binding_problems(sources, records)
    assert found[(actor, record["decision"])].startswith("unavailable"), found[(actor, record["decision"])]


def test_malformed_inputs_give_verdicts_not_exceptions():
    runs, records = world()
    for broken in ([{"decision": 1, "agents": {"x": None}}], [{"decision": 1, "agents": {"x": "text"}}],
                   [{"decision": "1", "agents": {"x": {"kind": "model"}}}], [{"agents": None}], ["text"]):
        found = pv().binding_problems(pr.as_sources(runs), broken)
        assert all(isinstance(v, str) for v in found.values())
    assert pv().binding_problems({"run-1": "not a pair"}, records)


# ---------------------------------------------------------------- kinds: relabelled, scripted, forced, historical


def test_a_model_decision_relabelled_as_scripted_is_a_mismatch():
    runs, records = world()
    records = copy.deepcopy(records)
    record, actor, p = first_model(records)
    p["kind"] = "scripted"
    assert verdicts(runs, records)[(actor, record["decision"])].startswith("mismatch")


def test_scripted_forced_and_historical_decisions():
    found = pv().binding_problems({}, [{"decision": 1, "agents": {
        "a": {"kind": "scripted", "policy": "first", "agent": "scripted"},
        "b": {"kind": "forced", "action": {"choice": "b"}, "agent": "forced"},
        "c": {"agent": "scripted", "policy": "first"},                                        # 0.5.4 scripted
        "d": {"kind": "model", "identity": "ollama:m", "decision_id": "r/t", "status": "accepted"}}}])  # 0.5.5 S3
    assert found[("a", 1)] == "scripted: no model task" and found[("b", 1)] == "forced: no model task"
    assert found[("c", 1)] == "scripted: no model task"
    assert found[("d", 1)].startswith("unavailable") and "before" in found[("d", 1)]


# ---------------------------------------------------------------- replay reuse: against the actual source


def test_a_reused_decision_is_bound_to_its_source_run_only():
    runs, records = world(1)
    replay_sources = {"replay-1": ({}, {})}
    assert all(v.startswith("unavailable") for v in pv().binding_problems(replay_sources, records).values())
    assert set(pv().binding_problems({**pr.as_sources(runs), **replay_sources}, records).values()) == {"verified"}


# ---------------------------------------------------------------- the step's check: eligibility first


def test_the_step_refuses_an_actor_that_is_not_due_before_any_lookup():
    from planspiel import identity, provenance
    from planspiel.scenarios import load
    start = workflow.admit.fn(0, "triage_desk", WORLD, None, None, expected=identity.compatibility())
    with pytest.raises(ValueError, match="Planspiel provenance refusal: nobody:x is not due"):
        provenance.checked_decisions(start, load("triage_desk"),
                                     [{"actor": "nobody:x", "provenance": {"kind": "model", "prompt_sha256": "0" * 64}}])
