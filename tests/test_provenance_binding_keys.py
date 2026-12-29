"""The binding check's verdicts, keys and evidence (0.5.5, S5 correction after fdfd598).

1. Verdict keys: a record's moment is an exact int, its actor key a string - else a named verdict under a key of its
   own, and the good siblings keep theirs; one (actor, moment) recorded more than once with different evidence is a
   mismatch in either order; identical duplicates are one decision (the identical-duplicate rule).
2. Evidence must be present, with exact JSON types, on both sides before it is compared: a fact both sides omit, or
   both give as null where Gleitzeit never does, is unavailable, not verified; legitimate nulls (a rejected
   decision's proposal, an accepted one's rejection, a local route's endpoint and response id, a reply without a
   reported model) still verify; two copies of one fact in Gleitzeit's record must agree.
3. Exact task names: the name is regenerated from the parsed role, iteration and index and must be the name as
   emitted - no leading zeros, no other digits, a positive iteration."""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))
import provenance_runs as pr  # noqa: E402

from planspiel import names  # noqa: E402
from planspiel import provenance as pv  # noqa: E402

ANSWERS = {"triage": '{"category": "urgent"}', "doctor": '{"disposition": "discharge"}'}
CAST = {"triage": "ollama:triage-urgent", "doctor": "openai:hosted/dispose-discharge"}
WORLD = {"patients": 2, "spacing_min": 0}


def world(moments_per_run=90, **kw):
    runs, records = pr.simulate("triage_desk", CAST, ANSWERS, seed=0, world=WORLD, moments_per_run=moments_per_run,
                                **kw)
    return pr.as_sources(runs), records


def doctor(records, n=0):
    found = [(r, a) for r in records for a, p in r["agents"].items() if p.get("role") == "doctor"]
    return found[n]


# ---------------------------------------------------------------- 1. verdict keys


@pytest.mark.parametrize("order", ["altered first", "altered last"])
def test_a_duplicate_with_different_evidence_is_a_mismatch_in_either_order(order):
    sources, records = world(1)
    altered = copy.deepcopy(records[0])
    actor = next(iter(altered["agents"]))
    altered["agents"][actor]["task"] = "changed"
    recs = [altered, records[0]] + records[1:] if order == "altered first" else records + [altered]
    found = pv.binding_problems(sources, recs)
    assert found[(actor, 1)].startswith("mismatch") and "more than once" in found[(actor, 1)]
    for a in records[0]["agents"]:
        if a != actor:
            assert found[(a, 1)] == "verified"                       # its sibling keeps its verdict


def test_an_identical_duplicate_is_one_decision():
    sources, records = world()
    found = pv.binding_problems(sources, records + [copy.deepcopy(records[0])])
    assert set(found.values()) == {"verified"} and len(found) == 4


@pytest.mark.parametrize("bad", [True, 1.0, "1", None, [1], {"n": 1}], ids=repr)
def test_a_malformed_moment_is_a_named_verdict_and_spares_its_siblings(bad):
    sources, records = world()
    recs = copy.deepcopy(records)
    recs[0]["decision"] = bad
    found = pv.binding_problems(sources, recs)                     # no exception
    malformed = [v for k, v in found.items() if k[0].startswith("record 0")]
    assert malformed and all(v.startswith("mismatch") and "moment" in v for v in malformed), found
    assert all(found[(a, r["decision"])] == "verified" for r in recs[1:] for a in r["agents"])
    assert not any(k == (a, 1) for a in recs[0]["agents"] for k in found)   # never confused with moment 1


def test_a_malformed_actor_key_is_a_named_verdict():
    sources, records = world()
    recs = copy.deepcopy(records)
    actor = next(iter(recs[0]["agents"]))
    recs[0]["agents"] = {7: recs[0]["agents"][actor], **{a: p for a, p in recs[0]["agents"].items() if a != actor}}
    found = pv.binding_problems(sources, recs)
    assert any(k[0].startswith("record 0") and v.startswith("mismatch") for k, v in found.items())


# ---------------------------------------------------------------- 2. missing or coerced evidence

MISSING = {"prompt_sha256": ("hashes", "prompt_sha256"), "form_sha256": ("hashes", "schema_sha256"),
           "status": (None, "status"), "reader": (None, "reader"), "readings": (None, "readings"),
           "readers_agree": (None, "readers_agree")}


@pytest.mark.parametrize("field", MISSING)
@pytest.mark.parametrize("how", ["absent", "null"])
def test_a_fact_both_sides_lack_is_not_verified(field, how):
    sources, records = world()
    recs = copy.deepcopy(records)
    r, actor = doctor(recs)
    p = r["agents"][actor]
    run, task = p["decision_id"].split("/", 1)
    results, ids = sources[run]
    name = next(n for n, i in ids.items() if i == task)
    decision = results[name]
    where, key = MISSING[field]
    container = decision[where] if where else decision
    if how == "absent":
        p.pop(field, None)
        container.pop(key, None)
    else:
        p[field] = None
        container[key] = None
    v = pv.binding_problems(sources, recs)[(actor, r["decision"])]
    assert not v == "verified" and v.split(":")[0] in ("unavailable", "mismatch"), v


def test_an_accepted_decision_must_carry_its_null_rejection():
    sources, records = world()
    recs = copy.deepcopy(records)
    r, actor = doctor(recs)
    del recs[recs.index(r)]["agents"][actor]["rejection"]
    assert pv.binding_problems(sources, recs)[(actor, r["decision"])] != "verified"


@pytest.mark.parametrize("field, value", [("transformed", 0), ("transformed", None), ("transformations", False),
                                          ("transformations", {}), ("original_chars", True),
                                          ("original_chars", 15.0)], ids=repr)
@pytest.mark.parametrize("side", ["record", "source", "both"])
def test_coerced_answer_evidence_is_not_verified(field, value, side):
    sources, records = world()
    recs = copy.deepcopy(records)
    r, actor = doctor(recs)
    p = r["agents"][actor]
    run, task = p["decision_id"].split("/", 1)
    results, ids = sources[run]
    decision = results[next(n for n, i in ids.items() if i == task)]
    if side in ("record", "both"):
        p["answer"][field] = value
    if side in ("source", "both"):
        decision["answer"][field] = value
    assert pv.binding_problems(sources, recs)[(actor, r["decision"])] != "verified"


@pytest.mark.parametrize("copy_of", ["length", "hash"])
def test_two_copies_of_one_fact_in_gleitzeits_record_must_agree(copy_of):
    sources, records = world()
    r, actor = doctor(records)
    p = r["agents"][actor]
    run, task = p["decision_id"].split("/", 1)
    results, ids = sources[run]
    decision = results[next(n for n, i in ids.items() if i == task)]
    if copy_of == "length":
        decision["answer_chars"] = decision["answer_chars"] + 1
    else:
        decision["hashes"]["answer_sha256"] = "0" * 64
    v = pv.binding_problems(sources, records)[(actor, r["decision"])]
    assert v.startswith("mismatch") and "copies" in v, v


@pytest.mark.parametrize("field", ["provider", "identity", "model"])
def test_a_null_producer_core_on_both_sides_is_not_verified(field):
    sources, records = world()
    recs = copy.deepcopy(records)
    r, actor = doctor(recs)
    p = r["agents"][actor]
    run, task = p["decision_id"].split("/", 1)
    results, ids = sources[run]
    decision = results[next(n for n, i in ids.items() if i == task)]
    p["model"][field] = None
    decision["model"][field] = None
    if field == "identity":
        p["identity"] = None
    assert pv.binding_problems(sources, recs)[(actor, r["decision"])] != "verified"


def test_legitimate_nulls_still_verify():
    sources, records = world(1, rejected=("doctor",), metadata=False)          # rejected answers, no metadata
    found = pv.binding_problems(sources, records)
    assert set(found.values()) == {"verified"}, found
    r, actor = doctor(records)
    p = r["agents"][actor]
    assert p["status"] == "rejected" and p["proposal"] is None and p["model"]["reported_model"] is None
    _, local = next((r, a) for r in records for a, q in r["agents"].items() if q.get("role") == "triage")
    triage = next(q for r in records for a, q in r["agents"].items() if a == local)
    assert triage["model"]["endpoint"] is None and triage["model"]["response_id"] is None


# ---------------------------------------------------------------- 3. exact task names


ARABIC = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


@pytest.mark.parametrize("alias", ["leading zero", "padded index", "arabic-indic", "iteration 0"])
def test_a_task_name_alias_is_a_mismatch(alias):
    """The same iteration and index written another way - an alias, not the name Planspiel emits."""
    sources, records = world()
    r, actor = doctor(records)
    p = r["agents"][actor]
    run, task = p["decision_id"].split("/", 1)
    results, ids = sources[run]
    name = next(n for n, i in ids.items() if i == task)
    base, rest = name.split("#")
    k, i = rest.rstrip("]").split("[")
    renamed = base + {"leading zero": f"#0{k}[{i}]", "padded index": f"#{k}[0{i}]",
                      "arabic-indic": f"#{k.translate(ARABIC)}[{i}]", "iteration 0": "#0[0]"}[alias]
    ids[renamed] = ids.pop(name)
    results[renamed] = results.pop(name)
    v = pv.binding_problems(sources, records)[(actor, r["decision"])]
    assert v.startswith("mismatch") and "task" in v, v


@pytest.mark.parametrize("scenario, roles", [("roles_world_names", ["red-team", "red.team", "red team", "rôle", "急诊"]),
                                             ("roles_world_suffix", ["red", "red_model", "red_request"])])
@pytest.mark.parametrize("split", [90, 1], ids=["one run", "split"])
def test_odd_role_names_bind_by_their_exact_names(scenario, roles, split):
    runs, records = pr.simulate(scenario, {r: "ollama:choice-a" for r in roles}, {r: '{"choice": "a"}' for r in roles},
                                world={"subjects": 1}, moments_per_run=split)
    found = pv.binding_problems(pr.as_sources(runs), records)
    assert found and set(found.values()) == {"verified"}, found


def test_the_same_actor_twice_with_exchanged_tasks():
    sources, records = world(1)
    recs = copy.deepcopy(records)
    (ra, a), (rb, b) = doctor(recs, 0), doctor(recs, 1)
    pa, pb = ra["agents"][a], rb["agents"][b]
    for key in ("decision_id", "task", "model"):
        pa[key], pb[key] = pb[key], pa[key]
    found = pv.binding_problems(sources, recs)
    assert found[(a, ra["decision"])].startswith("mismatch") and found[(b, rb["decision"])].startswith("mismatch")


def test_the_scope_names_what_needs_the_expected_inventory():
    text = " ".join(pv.VERIFIED_SCOPE["not"])
    assert "omitted" in text and "relabelled" in text
