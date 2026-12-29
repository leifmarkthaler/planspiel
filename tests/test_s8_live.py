"""S8, on genuine records: the decision policy as experiments ran it against synthetic Ollama and OpenAI-compatible
services - both routes, five policies (none given, the defaults explicit, and the other three combinations), four
answers each (a legal whole answer, the same object in prose, a schema violation, a legal object with a length stop),
and a checkpoint pair from a model original under a non-default policy. Read offline, nothing sent."""
import copy
import json
import os
import re
import socket
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))

from planspiel import verify  # noqa: E402
from planspiel.experiment import Experiment  # noqa: E402
from s7_records import load  # noqa: E402

POLICIES = {"default": ("strict-v1", "require"), "explicit": ("strict-v1", "require"),
            "strict-omit": ("strict-v1", "omit"), "compat-require": ("compat-v0", "require"),
            "compat-omit": ("compat-v0", "omit")}
KINDS = {1: "legal", 2: "prose", 3: "schema", 4: "length"}          # each world's first answer, by its budget
CASES = [(route, policy) for route in ("local", "hosted") for policy in POLICIES]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refused(*a, **k):
        raise AssertionError("opened a connection")
    monkeypatch.setattr(socket.socket, "connect", refused)
    monkeypatch.setattr(socket, "create_connection", refused)


def case(route, policy):
    return load(f"policy_{route}-{policy}")


def verified(d):
    exp = Experiment.model_validate(d["plan"])
    lines = [json.loads(x) for x in d["facts"]["ledger"]]
    return verify.verify(exp, lines, copy.deepcopy(d["manifests"]), collected=d["collected"])


def first_decisions(d):
    """{answer kind: the world's first decision}, by the world's budget and its first run's first item."""
    out = {}
    by = {(x["run"], x["task"]): x for x in d["facts"]["decisions"]}
    for row in d["facts"]["rows"]:
        first = row["runs"][0]
        name = next(t for (r, t) in by if r == first and t.endswith("#1[0]"))
        out[KINDS[row["config"]["budget"]]] = by[(first, name)]
    return out


@pytest.mark.parametrize("route, policy", CASES)
def test_verified_live_archived_and_offline_without_traffic(route, policy):
    d = case(route, policy)
    for k in ("verify_live", "verify_archived"):
        assert d["facts"][k]["verified"] and d["facts"][k]["traffic"] == [0, 0], (k, d["facts"][k]["problems"][:3])
    out = verified(d)
    assert out["verified"], out["problems"][:3]


@pytest.mark.parametrize("route, policy", CASES)
def test_the_plan_and_every_decision_carry_the_policy(route, policy):
    d = case(route, policy)
    reader, constraints = POLICIES[policy]
    exp = Experiment.model_validate(d["plan"])
    assert exp.decision_policy() == {"reader": reader, "constraints": constraints}
    assert ("reader" in d["plan"]) == (policy != "default")      # the default: nothing written, the default resolved
    assert d["facts"]["decisions"]
    for x in d["facts"]["decisions"]:
        assert (x["reader"], x["constraints"]) == (reader, constraints), x


@pytest.mark.parametrize("route, policy", CASES)
def test_the_wire_with_and_without_the_constraint(route, policy):
    d = case(route, policy)
    _, constraints = POLICIES[policy]
    answered = d["facts"]["answered"]
    assert answered and all(a["dialect"] == ("ollama" if route == "local" else "openai") for a in answered)
    assert all(a["constraint"] is (constraints == "require") for a in answered), answered


@pytest.mark.parametrize("route, policy", CASES)
def test_both_readings_and_the_governing_outcome(route, policy):
    d = case(route, policy)
    reader, _ = POLICIES[policy]
    first = first_decisions(d)
    assert set(first) == set(KINDS.values())
    legal, prose, schema, length = (first[k] for k in ("legal", "prose", "schema", "length"))
    assert legal["status"] == "accepted" and legal["strict_accepted"] and legal["compat_accepted"]
    assert prose["strict_accepted"] is False and prose["compat_accepted"] is True       # the readers differ here
    assert prose["status"] == ("accepted" if reader == "compat-v0" else "rejected")
    assert prose["stage"] == (None if reader == "compat-v0" else "syntax")
    assert schema["status"] == "rejected" and schema["stage"] == "schema"
    assert length["status"] == "rejected" and length["stage"] == "completion"         # whichever reader governs


@pytest.mark.parametrize("route, policy", CASES)
def test_the_engine_receives_the_governing_decision_only(route, policy):
    d = case(route, policy)
    for x in d["facts"]["decisions"]:
        assert x["engine_input"] == (x["proposal"] if x["status"] == "accepted" else None), x


MODEL_STEP = re.compile(r"^agent-(?P<tok>.+)_model(?P<pos>#\d+\[\d+\])$")


def attempt_table(d):
    """Every model step of a case's manifests, keyed by run and exact task id: (rows, problems). Each row joins its
    manifest entry, the run's collected id map and the decision of the same run and position; every join must be
    complete and unique. (The acquisition's own summary, facts["attempts"], is keyed by task key alone, which repeats
    across a case's runs - it is kept as recorded and not used.)"""
    rows, problems, decisions, runs = {}, [], {}, set()
    for x in d["facts"]["decisions"]:
        k = (x["run"], x["task"])
        if k in decisions:
            problems.append(f"decision {k} twice")
        decisions[k] = x
    for m in d["manifests"]:
        rid = m.get("workflow_id")
        if rid in runs:
            problems.append(f"run {rid} twice")
        runs.add(rid)
        ids = (d["collected"].get(rid) or {}).get("ids") or {}
        for t in m.get("tasks") or []:
            hit = MODEL_STEP.match(t.get("key") or "")
            if not hit:
                continue
            key, tid = t["key"], t.get("task_id")
            if (rid, tid) in rows:
                problems.append(f"{rid}: task {tid} twice")
                continue
            if ids.get(key) != tid:
                problems.append(f"{rid}: {key} is {tid} in the manifest, {ids.get(key)} as collected")
            attempts = t.get("attempts") or []
            if [a.get("attempt") for a in attempts] != list(range(1, len(attempts) + 1)):
                problems.append(f"{rid}: {key} attempts not numbered 1..n")
            if str((t.get("state") or {}).get("attempts")) != str(len(attempts)):
                problems.append(f"{rid}: {key} counter {(t.get('state') or {}).get('attempts')} for {len(attempts)}")
            bind = (rid, f"bind-{hit['tok']}{hit['pos']}")
            if bind not in decisions:
                problems.append(f"{rid}: {key} has no decision")
            rows[(rid, tid)] = {"key": key, "attempts": len(attempts), "decision": bind}
    joined = [r["decision"] for r in rows.values()]
    if sorted(joined) != sorted(decisions) or len(set(joined)) != len(joined):
        problems.append("decisions and model steps do not join one to one")
    return rows, problems


@pytest.mark.parametrize("route, policy", CASES)
def test_decisions_attempts_and_requests_counted_apart(route, policy):
    """Counted from the manifests by run and exact task id; the requests the services answered checked against them."""
    d = case(route, policy)
    f = d["facts"]
    rows, problems = attempt_table(d)
    assert not problems, problems
    assert f["requests"] == len(f["answered"])                 # one inference request per attempt
    assert sum(r["attempts"] for r in rows.values()) == f["requests"]
    assert len(rows) == len(f["decisions"])                    # one decision per model step
    assert isinstance(f["metadata"], int)


@pytest.mark.parametrize("route, policy", CASES)
def test_the_acquisitions_own_attempt_table_agrees(route, policy):
    """The acquisition records its own table (by run and exact task id, reached from each binding's decision); it
    agrees with the one counted here, step by step, and its dropped and duplicated controls flagged."""
    d = case(route, policy)
    own = d["facts"].get("attempt_table")
    assert own is not None, "an acquisition without its attempt table"
    rows, problems = attempt_table(d)
    assert not problems and not own["problems"]
    assert own["controls"] == {"dropped": True, "duplicated": True}
    assert {(r["run"], r["task_id"]): r["attempts"] for r in own["rows"]} == \
        {k: r["attempts"] for k, r in rows.items()}
    assert own["attempts"] == d["facts"]["requests"]


def test_the_attempt_table_refuses_a_dropped_or_duplicated_step():
    d = case("local", "default")
    assert not attempt_table(d)[1]
    m = next(m for m in d["manifests"] if any(MODEL_STEP.match(t["key"]) for t in m["tasks"]))
    i = d["manifests"].index(m)
    step = next(t for t in m["tasks"] if MODEL_STEP.match(t["key"]))
    dropped = copy.deepcopy(d)
    dropped["manifests"][i]["tasks"].remove(step)
    assert any("one to one" in p for p in attempt_table(dropped)[1])
    doubled = copy.deepcopy(d)
    doubled["manifests"][i]["tasks"].append(copy.deepcopy(step))
    assert any("twice" in p for p in attempt_table(doubled)[1])
    run_twice = copy.deepcopy(d)
    run_twice["manifests"].append(copy.deepcopy(m))
    assert any("twice" in p for p in attempt_table(run_twice)[1])
    decision_twice = copy.deepcopy(d)
    decision_twice["facts"]["decisions"].append(copy.deepcopy(decision_twice["facts"]["decisions"][0]))
    assert any("twice" in p for p in attempt_table(decision_twice)[1])
    other_id = copy.deepcopy(d)
    other_id["manifests"][i]["tasks"][m["tasks"].index(step)]["task_id"] = "not-the-collected-id"
    assert any("as collected" in p for p in attempt_table(other_id)[1])


@pytest.mark.parametrize("route", ["local", "hosted"])
def test_no_fields_and_the_explicit_defaults_run_alike(route):
    a, b = case(route, "default"), case(route, "explicit")
    def shape(d):
        return sorted((k, x["status"], x["stage"]) for k, x in first_decisions(d).items())
    assert shape(a) == shape(b)
    assert [x["constraint"] for x in a["facts"]["answered"]] == [x["constraint"] for x in b["facts"]["answered"]]


def test_a_pair_from_a_model_original_carries_the_policy_in_every_run():
    d = load("policy_pair")
    assert all(d["facts"]["ok"])
    runs = d["facts"]["original"] + d["facts"]["branch"] + d["facts"]["full"]
    for rid in runs:
        (m,) = [m for m in d["manifests"] if m["workflow_id"] == rid]
        tokens = ["s5-clerk"]
        assert verify.policy_problems(m, {"reader": "compat-v0", "constraints": "omit"}, tokens) == []
        assert verify.policy_problems(m, {"reader": "strict-v1", "constraints": "require"}, tokens)
        first = next(t for t in m["definition"]["tasks"] if t.get("key") in ("admit", "resume"))
        assert first["params"]["inputs"]["__args__"]["decision"] == {"reader": "compat-v0", "constraints": "omit"}
