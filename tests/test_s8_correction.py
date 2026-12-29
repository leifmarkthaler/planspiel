"""S8 correction: a run's start step is stored three times - in the run's definition, in the definition its first
commit submitted (graph.objects[graph.commits[0]].definition, tasks by name) and as the start's own node among that
commit's nodes - and every copy must agree, the decision policy included; every stored graph object must have the
content address it is filed under, and the first commit's references must resolve. Each a named failure of the run,
never a clean verdict and never an exception. On genuine records: initial and restored runs, model, scripted and
agentless worlds, both provider routes, a non-default pair; with and without a separately collected copy."""
import copy
import gzip
import hashlib
import json
import os
import socket
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))

from planspiel import verify  # noqa: E402
from planspiel.experiment import Experiment  # noqa: E402
from s7_records import DATA, load  # noqa: E402

CASES = ["experiment_model", "experiment_no_agent", "experiment_scripted_intervention", "pair_model_role",
         "policy_local-compat-omit", "policy_hosted-compat-require", "policy_local-default", "policy_pair"]
FLIP = {"strict-v1": "compat-v0", "compat-v0": "strict-v1", "require": "omit", "omit": "require"}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refused(*a, **k):
        raise AssertionError("the verifier opened a connection")
    monkeypatch.setattr(socket.socket, "connect", refused)
    monkeypatch.setattr(socket, "create_connection", refused)


def experiment(case):
    d = load(case)
    return d, Experiment.model_validate(d["plan"]), [json.loads(x) for x in d["facts"]["ledger"]]


def verdict(d, exp, lines, ms, collected=True):
    return verify.verify(exp, lines, ms, collected=d["collected"] if collected else None)


def start_key(m):
    return next(t["key"] for t in m["definition"]["tasks"] if t.get("key") in ("admit", "resume"))


def submitted(m):
    """The definition the run's first commit submitted, as stored."""
    g = m["graph"]
    return g["objects"][g["objects"][g["commits"][0]]["definition"]]


def submitted_start(m):
    return next(t for t in submitted(m)["tasks"] if t.get("name") == start_key(m))


def start_node(m):
    g = m["graph"]
    return next(g["objects"][n] for n in g["objects"][g["commits"][0]]["nodes"]
                if g["objects"][n].get("key") == start_key(m))


def args_of(task):
    return task["params"]["inputs"]["__args__"]


PLACES = {"submitted definition": submitted_start, "start node": start_node}


def runs(d):
    """The first and the last run of a case - an initial run and, where the case has one, a restored run."""
    ms = d["manifests"]
    return sorted({0, len(ms) - 1, next((i for i, m in enumerate(ms) if start_key(m) == "resume"), 0)})


# ---- the genuine records: unchanged, they verify -------------------------------------------------------------------

@pytest.mark.parametrize("collected", [True, False])
@pytest.mark.parametrize("case", CASES)
def test_the_unchanged_records_verify(case, collected):
    d, exp, lines = experiment(case)
    out = verdict(d, exp, lines, copy.deepcopy(d["manifests"]), collected)
    assert out["verified"], out["problems"][:3]


def every_manifest():
    for name in sorted(os.listdir(DATA)):
        with gzip.open(os.path.join(DATA, name), "rt") as f:
            d = json.load(f)
        for m in (d if isinstance(d, list) else d.get("manifests") or []):
            yield name, m
        for m in ((d.get("recovered") or {}).values() if isinstance(d, dict) else []):
            if isinstance(m, dict) and "graph" in m:
                yield name + " (recovered)", m


def test_every_stored_record_has_consistent_graph_copies():
    """Every recorded case of tests/data/s7 as recorded, with its recovered copies: no graph problem. The same on
    the earlier unsealed record and on Gleitzeit's own contract-1 archives - that nothing older is refused by the
    rule - is checked apart from this suite, where those originals are kept."""
    seen = 0
    for name, m in every_manifest():
        seen += 1
        assert verify.graph_problems(m) == [], (name, m.get("workflow_id"), verify.graph_problems(m)[:3])
    assert seen > 100


# ---- one copy changed: the run fails, and says where and what -----------------------------------------------------

@pytest.mark.parametrize("collected", [True, False])
@pytest.mark.parametrize("field", ["reader", "constraints"])
@pytest.mark.parametrize("place", list(PLACES))
@pytest.mark.parametrize("case", CASES)
def test_a_changed_policy_in_a_stored_copy_is_a_named_failure(case, place, field, collected):
    d, exp, lines = experiment(case)
    for i in runs(d):
        ms = copy.deepcopy(d["manifests"])
        decision = args_of(PLACES[place](ms[i]))["decision"]
        decision[field] = FLIP[decision[field]]
        out = verdict(d, exp, lines, ms, collected)
        assert not out["verified"]
        rid = ms[i]["workflow_id"]
        named = [p for p in out["problems"] if rid in p and place in p and "decision policy" in p]
        assert named, out["problems"][:4]


def change_start(place, how):
    def change(m):
        task = PLACES[place](m)
        if how == "policy removed":
            del args_of(task)["decision"]
        elif how == "inputs removed":
            del task["params"]["inputs"]["__args__"]
        elif how == "seed":
            args_of(task)["seed"] = (args_of(task).get("seed") or 0) + 1
        elif how == "code":
            task["params"]["code"] += "\n# changed"
    return change


def remove_submitted_start(m):
    sub = submitted(m)
    sub["tasks"] = [t for t in sub["tasks"] if t.get("name") != start_key(m)]


def rename_submitted_start(m):
    submitted_start(m)["name"] = "start"


def duplicate_submitted_start(m):
    twin = copy.deepcopy(submitted_start(m))
    args_of(twin)["decision"] = {"reader": "compat-v0", "constraints": "omit"}
    submitted(m)["tasks"].append(twin)


def unresolved_definition(m):
    g = m["graph"]
    g["objects"][g["commits"][0]]["definition"] = "sha256:" + "0" * 64


def definition_is_another_object(m):
    g = m["graph"]
    c0 = g["objects"][g["commits"][0]]
    c0["definition"] = c0["nodes"][-1]


def node_dropped(m):
    g = m["graph"]
    c0 = g["objects"][g["commits"][0]]
    c0["nodes"] = [n for n in c0["nodes"] if g["objects"][n].get("key") != start_key(m)]


def node_missing(m):
    g = m["graph"]
    c0 = g["objects"][g["commits"][0]]
    n = next(n for n in c0["nodes"] if g["objects"][n].get("key") == start_key(m))
    del g["objects"][n]


def node_twice(m):
    g = m["graph"]
    c0 = g["objects"][g["commits"][0]]
    twin = copy.deepcopy(start_node(m))
    args_of(twin)["decision"] = {"reader": "compat-v0", "constraints": "omit"}
    raw = json.dumps(twin, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    addr = "sha256:" + hashlib.sha256(raw).hexdigest()
    g["objects"][addr] = twin
    c0["nodes"].append(addr)


def node_of_another_task(m):
    start_node(m)["id"] = "not-the-start-task"


def commit_missing(m):
    g = m["graph"]
    del g["objects"][g["commits"][0]]


def other_object_changed(m):
    g = m["graph"]
    g["objects"][g["commits"][-1]]["time"] = "2000-01-01T00:00:00"


CHANGES = {
    "submitted start: policy removed": change_start("submitted definition", "policy removed"),
    "submitted start: inputs removed": change_start("submitted definition", "inputs removed"),
    "submitted start: seed": change_start("submitted definition", "seed"),
    "submitted start: code": change_start("submitted definition", "code"),
    "start node: policy removed": change_start("start node", "policy removed"),
    "start node: inputs removed": change_start("start node", "inputs removed"),
    "start node: seed": change_start("start node", "seed"),
    "submitted start removed": remove_submitted_start,
    "submitted start renamed": rename_submitted_start,
    "submitted start twice, contradicting": duplicate_submitted_start,
    "submitted definition unresolved": unresolved_definition,
    "submitted definition another object": definition_is_another_object,
    "start node dropped from the commit": node_dropped,
    "start node object missing": node_missing,
    "start node twice, contradicting": node_twice,
    "start node of another task": node_of_another_task,
    "first commit missing": commit_missing,
    "another graph object changed": other_object_changed,
}


@pytest.mark.parametrize("change", list(CHANGES))
@pytest.mark.parametrize("case", ["experiment_model", "experiment_no_agent", "policy_pair"])
def test_a_missing_ambiguous_or_contradicting_copy_is_a_named_failure(case, change):
    d, exp, lines = experiment(case)
    for i in runs(d):
        ms = copy.deepcopy(d["manifests"])
        CHANGES[change](ms[i])
        for collected in (True, False):
            out = verdict(d, exp, lines, ms, collected)
            assert not out["verified"], (change, i)
            rid = ms[i]["workflow_id"]
            assert any(rid in p and ("graph" in p or "start" in p or "commit" in p) for p in out["problems"]), \
                out["problems"][:4]
            assert not any("Error:" in p for p in out["problems"]), out["problems"][:4]
        others = [m["workflow_id"] for j, m in enumerate(ms) if j != i]
        assert not any(o in p for o in others for p in verify.graph_problems(ms[i]))   # named for its own run


@pytest.mark.parametrize("case", ["experiment_model", "policy_pair"])
def test_a_neighbour_of_a_contradicting_run_keeps_its_own_verdict(case):
    d, exp, lines = experiment(case)
    ms = copy.deepcopy(d["manifests"])
    args_of(submitted_start(ms[0]))["decision"]["reader"] = "compat-v0" \
        if args_of(submitted_start(ms[0]))["decision"]["reader"] == "strict-v1" else "strict-v1"
    for m in ms[1:]:
        assert verify.graph_problems(m) == []
    assert verify.graph_problems(ms[0])


def test_a_graph_object_that_is_not_json_is_named_not_raised():
    d, exp, lines = experiment("experiment_model")
    ms = copy.deepcopy(d["manifests"])
    g = ms[0]["graph"]
    g["objects"][g["commits"][-1]]["time"] = float("nan")
    out = verdict(d, exp, lines, ms)
    assert not out["verified"] and any("graph object" in p for p in out["problems"]), out["problems"][:3]


def test_the_graph_rule_reports_its_scope_for_a_record_without_a_graph():
    """A run of this code always records its graph; a record without one cannot verify. An earlier producer's run
    without a graph is reported, not silently passed (there is none among the stored records)."""
    d, exp, lines = experiment("experiment_model")
    ms = copy.deepcopy(d["manifests"])
    del ms[0]["graph"]
    out = verdict(d, exp, lines, ms)
    assert not out["verified"] and any("graph" in p for p in out["problems"]), out["problems"][:3]



def first_commit_as(value):
    def change(m):
        m["graph"]["commits"][0] = value
    return change


def first_nodes_as(value):
    def change(m):
        g = m["graph"]
        g["objects"][g["commits"][0]]["nodes"] = value
    return change


TYPED = {"first commit []": first_commit_as([]), "first commit {}": first_commit_as({}),
         "first commit's nodes true": first_nodes_as(True), "first commit's nodes 1": first_nodes_as(1),
         "first commit's nodes {}": first_nodes_as({}), "first commit's nodes 'x'": first_nodes_as("x"),
         "commits not a list": lambda m: m["graph"].__setitem__("commits", {"a": 1}),
         "a commit's parent []": lambda m: m["graph"]["objects"][m["graph"]["commits"][-1]].__setitem__("parent", []),
         "first commit's definition {}": lambda m: m["graph"]["objects"][m["graph"]["commits"][0]].__setitem__(
             "definition", {})}


@pytest.mark.parametrize("change", list(TYPED))
@pytest.mark.parametrize("case", ["experiment_model", "policy_pair"])
def test_a_wrongly_typed_graph_reference_is_a_named_failure_not_an_exception(case, change):
    d, exp, lines = experiment(case)
    for i in runs(d):
        ms = copy.deepcopy(d["manifests"])
        TYPED[change](ms[i])
        named = verify.graph_problems(ms[i])                 # never raises
        assert named, change
        out = verdict(d, exp, lines, ms)
        rid = ms[i]["workflow_id"]
        assert not out["verified"]
        assert any(rid in p and "graph copies" in p for p in out["problems"]), out["problems"][:4]
        assert not any("not checkable" in p for p in out["problems"]), out["problems"][:4]
        assert not any("Error" in p for p in out["problems"] if "graph copies" in p)   # ours: named, not raised
        # (Gleitzeit's own check, given a commit that is not an address, reports that it could not run - named)
