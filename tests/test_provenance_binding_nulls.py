"""The binding check's null cases (0.5.5, S5 correction after 1cba9a2; with scope controls).

1. Duplicates: an actor's applied action given as null is evidence of its own - a record that omits the actor, or has
   no applied-actions mapping or a malformed one, is different evidence: a mismatch in either order. Identical
   duplicates stay one decision; siblings keep their verdicts.
2. Copies of one fact in Gleitzeit's record (hashes.answer_sha256 and answer.original_sha256, hashes.derived_sha256 and
   answer.derived_sha256, answer_chars and answer.original_chars) are required and compared with exact JSON equality,
   null included: a missing key is unavailable, a null beside a value a mismatch.
3. The contract's fields: the answer's state is one of Gleitzeit's (present, empty, null, missing, not_text) and never
   null; a text answer (present or empty) carries its hashes and length; a decision without an answer text is
   unavailable - this check does not verify it - and a hash or length on it (an empty text's hash included) is a
   mismatch; a hosted (OpenAI-compatible) producer names its endpoint, a local (Ollama) one has none."""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))
import provenance_runs as pr  # noqa: E402

from planspiel import provenance as pv  # noqa: E402

ANSWERS = {"triage": '{"category": "urgent"}', "doctor": '{"disposition": "discharge"}'}
CAST = {"triage": "ollama:triage-urgent", "doctor": "openai:hosted/dispose-discharge"}
WORLD = {"patients": 2, "spacing_min": 0}


def world(moments_per_run=1, **kw):
    runs, records = pr.simulate("triage_desk", CAST, ANSWERS, seed=0, world=WORLD, moments_per_run=moments_per_run,
                                **kw)
    return pr.as_sources(runs), records


def doctor(records, n=0):
    return [(r, a) for r in records for a, p in r["agents"].items() if p.get("role") == "doctor"][n]


def source_decision(sources, p):
    run, task = p["decision_id"].split("/", 1)
    results, ids = sources[run]
    return results[next(n for n, i in ids.items() if i == task)]


# ---------------------------------------------------------------- 1. a null applied action in duplicates

DAMAGE = {"actor omitted": lambda r, a: r["applied_actions"].pop(a),
          "mapping null": lambda r, a: r.__setitem__("applied_actions", None),
          "mapping empty": lambda r, a: r.__setitem__("applied_actions", {}),
          "mapping malformed": lambda r, a: r.__setitem__("applied_actions", [a])}


@pytest.mark.parametrize("damage", DAMAGE)
@pytest.mark.parametrize("order", ["damaged first", "damaged last"])
def test_a_null_applied_action_is_not_an_absent_one(damage, order):
    sources, records = world(rejected=("doctor",))
    r, actor = doctor(records)
    assert r["applied_actions"][actor] is None and r["agents"][actor]["applied_action"] is None   # rejected: null
    damaged = copy.deepcopy(r)
    DAMAGE[damage](damaged, actor)
    recs = [damaged] + records if order == "damaged first" else records + [damaged]
    found = pv.binding_problems(sources, recs)
    assert found[(actor, r["decision"])].startswith("mismatch") and "more than once" in found[(actor, r["decision"])]
    for (a, m), v in found.items():
        if m != r["decision"]:
            assert v == "verified"                                    # the other records keep their verdicts


def test_an_identical_duplicate_with_a_null_action_is_one_decision():
    sources, records = world(rejected=("doctor",))
    r, actor = doctor(records)
    found = pv.binding_problems(sources, records + [copy.deepcopy(r)])
    assert set(found.values()) == {"verified"}


# ---------------------------------------------------------------- 2. both copies, null included

COPIES = {"hashes.answer_sha256": ("hashes", "answer_sha256"), "hashes.derived_sha256": ("hashes", "derived_sha256"),
          "answer_chars": (None, "answer_chars")}


@pytest.mark.parametrize("field", COPIES)
def test_a_null_copy_beside_a_value_is_a_mismatch(field):
    sources, records = world()
    r, actor = doctor(records)
    d = source_decision(sources, r["agents"][actor])
    where, key = COPIES[field]
    (d[where] if where else d)[key] = None
    v = pv.binding_problems(sources, records)[(actor, r["decision"])]
    assert v.startswith("mismatch") and "copies" in v, v


@pytest.mark.parametrize("field", COPIES)
def test_a_missing_copy_is_unavailable(field):
    sources, records = world()
    r, actor = doctor(records)
    d = source_decision(sources, r["agents"][actor])
    where, key = COPIES[field]
    del (d[where] if where else d)[key]
    v = pv.binding_problems(sources, records)[(actor, r["decision"])]
    assert v.startswith("unavailable"), v


def test_a_derived_hash_dropped_on_both_answer_sides_beside_gleitzeits_copy():
    sources, records = world()
    recs = copy.deepcopy(records)
    r, actor = doctor(recs)
    p = r["agents"][actor]
    d = source_decision(sources, p)
    assert d["hashes"]["derived_sha256"] is not None
    p["answer"]["derived_sha256"] = None
    d["answer"]["derived_sha256"] = None
    v = pv.binding_problems(sources, recs)[(actor, r["decision"])]
    assert v != "verified" and v.split(":")[0] in ("mismatch", "unavailable"), v


# ---------------------------------------------------------------- 3. the contract's fields


@pytest.mark.parametrize("state", ["null", "missing", "not_text"])
def test_a_decision_without_an_answer_text_is_unavailable_and_says_so(state):
    sources, records = world(no_text={"doctor": state})
    r, actor = doctor(records)
    p = r["agents"][actor]
    assert p["answer"]["state"] == state and p["answer"]["original_sha256"] is None
    v = pv.binding_problems(sources, records)[(actor, r["decision"])]
    assert v.startswith("unavailable") and "no answer text" in v and state in v, v
    others = {k: x for k, x in pv.binding_problems(sources, records).items() if k[0].startswith("triage")}
    assert set(others.values()) == {"verified"}


@pytest.mark.parametrize("state", ["null", "missing", "not_text"])
@pytest.mark.parametrize("route", ["local", "hosted"])
def test_no_text_follows_each_handlers_display(route, state):
    """A genuine decision without an answer text, as each handler stores it: no original hash or length on either
    route; the derived hash null on the local route and the empty display's hash on the hosted one. Both are
    unavailable, never a mismatch."""
    import hashlib
    role = "doctor" if route == "hosted" else "triage"
    sources, records = world(no_text={role: state})
    r, actor = [(x, a) for x in records for a, q in x["agents"].items() if q.get("role") == role][0]
    a = r["agents"][actor]["answer"]
    assert a["original_sha256"] is None and a["original_chars"] is None
    assert a["derived_sha256"] == (hashlib.sha256(b"").hexdigest() if route == "hosted" else None)
    v = pv.binding_problems(sources, records)[(actor, r["decision"])]
    assert v.startswith("unavailable") and "no answer text" in v, v


@pytest.mark.parametrize("route, derived", [("hosted", None), ("hosted", "other"), ("local", "empty"),
                                            ("local", "other")])
def test_a_no_text_derived_hash_against_its_route_is_a_mismatch(route, derived):
    import hashlib
    role = "doctor" if route == "hosted" else "triage"
    sources, records = world(no_text={role: "missing"})
    recs = copy.deepcopy(records)
    r, actor = [(x, a) for x in recs for a, q in x["agents"].items() if q.get("role") == role][0]
    p = r["agents"][actor]
    d = source_decision(sources, p)
    value = {None: None, "other": "1" * 64, "empty": hashlib.sha256(b"").hexdigest()}[derived]
    for obj in (p["answer"], d["answer"]):
        obj["derived_sha256"] = value
    d["hashes"]["derived_sha256"] = value
    v = pv.binding_problems(sources, recs)[(actor, r["decision"])]
    assert v.startswith("mismatch") and "derived" in v, v


def test_an_empty_text_hash_is_never_put_in_for_an_absent_answer():
    import hashlib
    sources, records = world(no_text={"doctor": "missing"})
    recs = copy.deepcopy(records)
    r, actor = doctor(recs)
    p = r["agents"][actor]
    d = source_decision(sources, p)
    empty = hashlib.sha256(b"").hexdigest()
    for obj in (p["answer"], d["answer"]):
        obj["original_sha256"], obj["original_chars"] = empty, 0
    d["hashes"]["answer_sha256"], d["answer_chars"] = empty, 0
    v = pv.binding_problems(sources, recs)[(actor, r["decision"])]
    assert v.startswith("mismatch") and "without" in v, v


def test_an_empty_text_answer_is_a_text_and_verifies():
    runs, records = pr.simulate("triage_desk", CAST, {**ANSWERS, "doctor": ""}, seed=0, world=WORLD,
                                moments_per_run=1, rejected=("doctor",))
    sources = pr.as_sources(runs)
    r, actor = doctor(records)
    assert r["agents"][actor]["answer"]["state"] == "empty"
    assert pv.binding_problems(sources, records)[(actor, r["decision"])] == "verified"


@pytest.mark.parametrize("value", [None, "maybe", 1], ids=repr)
def test_the_answer_state_is_a_contract_field(value):
    sources, records = world()
    recs = copy.deepcopy(records)
    r, actor = doctor(recs)
    p = r["agents"][actor]
    p["answer"]["state"] = value
    source_decision(sources, p)["answer"]["state"] = value
    assert pv.binding_problems(sources, recs)[(actor, r["decision"])] != "verified"


@pytest.mark.parametrize("route, value", [("hosted", None), ("local", "lab")])
def test_the_endpoint_follows_the_route(route, value):
    sources, records = world()
    recs = copy.deepcopy(records)
    role = "doctor" if route == "hosted" else "triage"
    r, actor = [(x, a) for x in recs for a, q in x["agents"].items() if q.get("role") == role][0]
    p = r["agents"][actor]
    p["model"]["endpoint"] = value
    source_decision(sources, p)["model"]["endpoint"] = value
    v = pv.binding_problems(sources, recs)[(actor, r["decision"])]
    assert v != "verified" and "endpoint" in v, v
