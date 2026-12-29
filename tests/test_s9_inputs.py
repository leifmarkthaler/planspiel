"""S9 input checks: a field that looks like the family or the decision policy is refused by name before any method is
chosen - whatever surrounds it (any Python whitespace, a zero-width space, a byte-order mark) and whatever mapping
carries the plan; a family occurrence given directly must agree with the run it is built on; the worker-refusal
fixture is checked run by run. Every refusal before anything is planned, approved or sent."""
import asyncio
import collections
import copy
import json
import os
import sys
import types

import pytest
import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))

from planspiel import experiment as x  # noqa: E402
from planspiel.experiment import Experiment, read_file  # noqa: E402
from planspiel.settings import read_yaml  # noqa: E402
from test_s9_continuations import LOCAL, STUDIO_FAMILY, STUDIO_MODEL, plan, reason_of  # noqa: E402
from test_s9_correction import PARENT_FAMILY, _args, _child_definition, _parent_definition, _state_after  # noqa: E402

EDGES = [" ", "\t", "\n", " ", " ", "　", "​", "﻿"]


def mangled_keys():
    for ch in EDGES:
        yield f"continuations{ch}"
        yield f"{ch}continuations"
    yield "Continuation "
    yield " continuations-"
    yield "continuations_ "
    yield "​Continuations﻿"
    yield "\tCONTINUATION\n"


KEYS = list(mangled_keys())


def with_key(key, agents=True):
    p = plan(**({"agents": [LOCAL]} if agents else {}))
    p[key] = p.pop("continuations")
    return p


# ---- A · the family key, whatever surrounds it ----------------------------------------------------------------------

@pytest.mark.parametrize("key", KEYS, ids=[repr(k) for k in KEYS])
def test_a_family_key_with_anything_around_it_is_refused_by_name_beside_an_ordinary_model_agent(key):
    with pytest.raises(ValueError) as e:
        Experiment.model_validate(with_key(key))
    assert "did you mean 'continuations'" in reason_of(e.value)


@pytest.mark.parametrize("key", KEYS, ids=[repr(k) for k in KEYS])
def test_the_same_key_read_from_a_file_is_refused(key, tmp_path):
    f = tmp_path / "e.yml"
    f.write_text(yaml.safe_dump(with_key(key), allow_unicode=True))
    with pytest.raises(ValueError) as e:
        Experiment.model_validate(read_file(str(f)))
    assert "did you mean 'continuations'" in reason_of(e.value)


NBSP_YAML = """name: family
scenario: triage_desk
role: doctor
cast: {triage: by_pain}
agents: ["ollama:small-test"]
seeds: [1]
continuations :
  prefix: {agent: by_exam, decisions: 1}
  children: [{agent: "ollama:small-test", count: 2}]
"""


def test_the_unquoted_non_breaking_space_example_is_refused():
    raw = read_yaml(NBSP_YAML)
    assert "continuations " in raw
    with pytest.raises(ValueError) as e:
        Experiment.model_validate(raw)
    assert "did you mean 'continuations'" in reason_of(e.value)


def test_the_exact_family_alone_the_exact_family_beside_agents_and_an_ordinary_plan():
    exact = NBSP_YAML.replace("continuations :", "continuations:")
    family = Experiment.model_validate(read_yaml(exact.replace('agents: ["ollama:small-test"]\n', "")))
    assert family.continuations.prefix.decisions == 1
    with pytest.raises(ValueError) as e:
        Experiment.model_validate(read_yaml(exact))
    assert "continuations: not with agents" in reason_of(e.value)
    ordinary = Experiment.model_validate(read_yaml(exact.split("continuations:")[0]))
    assert ordinary.continuations is None and ordinary.agents == [LOCAL]


def test_metadata_and_unrelated_keys_keep_their_treatment():
    p = {k: v for k, v in plan(agents=[LOCAL]).items() if k != "continuations"}
    Experiment.model_validate({**p, "_continuations ": {"note": 1}, "notes ": "free", "family": 3})


def test_the_command_line_refuses_before_any_submission(tmp_path, monkeypatch):
    f = tmp_path / "e.yml"
    f.write_text(NBSP_YAML)
    monkeypatch.setattr(x, "run_experiment", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ran")))
    with pytest.raises(Exception) as e:
        x.main([str(f), "--out", str(tmp_path / "out"), "--allow-dirty"])
    assert "did you mean 'continuations'" in reason_of(e.value)
    assert not (tmp_path / "out").exists()


def test_studio_refuses_before_a_snapshot_or_a_plan():
    from planspiel.studio import execution
    text = STUDIO_FAMILY.replace("continuations:", "continuations :") + "agents: [d_treat_all]\n"
    raw, problems = execution.check_experiment(text, STUDIO_MODEL)
    assert raw is None and any("did you mean 'continuations'" in p for p in problems), problems


def test_studio_gives_no_snapshot_for_the_mangled_family(tmp_path, monkeypatch):
    from planspiel.studio.source import to_source
    from test_studio import TestClient, create_app
    from test_studio_execution import ADDRESS, Launcher
    monkeypatch.setenv("GLEITZEIT_API_URL", ADDRESS)
    results = tmp_path / "results"
    results.mkdir()
    launcher = Launcher()
    c = TestClient(create_app([str(results)], workspace=str(tmp_path / "ws"), launcher=launcher))
    c.headers.update({"origin": "http://127.0.0.1", "x-csrf-token": c.csrf})
    draft = c.post("/drafts", data={"start": "blank"}, follow_redirects=False).headers["location"].rsplit("/", 1)[1]
    text = STUDIO_FAMILY.replace("continuations:", "continuations :") + "agents: [d_treat_all]\n"
    c.post(f"/drafts/{draft}/save", data={"source": to_source(STUDIO_MODEL), "title": "Family", "revision": "1",
                                         "experiment": text})
    r = c.post(f"/drafts/{draft}/snapshot", data={"revision": "2"})
    assert "HX-Redirect" not in r.headers and "did you mean" in r.text
    snapshots = tmp_path / "ws" / "snapshots"
    assert (not snapshots.exists() or not [p for p in snapshots.iterdir() if not p.name.startswith(".")]) \
        and launcher.calls == []


# ---- A · every mapping the model accepts ----------------------------------------------------------------------------

MAPPINGS = {"UserDict": collections.UserDict, "ChainMap": lambda d: collections.ChainMap(d),
            "MappingProxyType": types.MappingProxyType}


@pytest.mark.parametrize("kind", list(MAPPINGS))
@pytest.mark.parametrize("key", ["continuation", "Continuations", "continuations ", "continuations "])
def test_a_look_alike_family_key_is_refused_in_any_mapping(kind, key):
    with pytest.raises(ValueError) as e:
        Experiment.model_validate(MAPPINGS[kind](with_key(key)))
    assert "did you mean 'continuations'" in reason_of(e.value)


@pytest.mark.parametrize("kind", list(MAPPINGS))
@pytest.mark.parametrize("key, value", [("Reader", "compat-v0"), ("Constraints", "omit"), ("reader ", "compat-v0")])
def test_a_look_alike_policy_key_is_refused_in_any_mapping(kind, key, value):
    p = {k: v for k, v in plan(agents=[LOCAL]).items() if k != "continuations"}
    with pytest.raises(ValueError) as e:
        Experiment.model_validate(MAPPINGS[kind]({**p, key: value}))
    assert "did you mean" in reason_of(e.value)


@pytest.mark.parametrize("kind", list(MAPPINGS))
def test_a_valid_plan_in_any_mapping_is_the_same_plan(kind):
    p = plan(reader="compat-v0", constraints="omit")
    want = Experiment.model_validate(copy.deepcopy(p)).model_dump(mode="json")
    assert Experiment.model_validate(MAPPINGS[kind](copy.deepcopy(p))).model_dump(mode="json") == want
    o = {k: v for k, v in plan(agents=[LOCAL]).items() if k != "continuations"}
    assert Experiment.model_validate(MAPPINGS[kind](copy.deepcopy(o))).agents == [LOCAL]


# ---- B · a family occurrence given directly ------------------------------------------------------------------------

def _model_parent(cast, family=PARENT_FAMILY, limit=2):
    from planspiel import workflow as wf
    return wf.encounter.to_dict(0, cast, None, None, None, None, limit, "triage_desk",
                                {"patients": 3, "doctors": 1, "spacing_min": 10}, family=family)


# Revised (interim follow-up): a marked prefix follows the experiment's own prefix rule - a
# declared scripted policy of each role, by name. A scripted switch (by_exam>discharge_all@1), which the first version
# of this test accepted, is not a declared name, so it is refused like a forced action.
@pytest.mark.parametrize("cast", [{"triage": "by_pain", "doctor": LOCAL}, {"triage": LOCAL, "doctor": "by_exam"},
                                  LOCAL, {"triage": "by_pain", "doctor": "by_exam>discharge_all@1"},
                                  {"triage": "by_pain", "doctor": f"by_exam>{LOCAL}@1"},
                                  {"triage": "by_pain", "doctor": "by_pain"}, {"triage": "by_exam", "doctor": "by_exam"},
                                  "by_exam", "by_pain", "no_such_script",
                                  {"triage": "by_pain", "doctor": 'do:{"disposition": "admit"}'}],
                         ids=["model doctor", "model triage", "shared model", "a scripted switch", "a switch to a model",
                              "triage's script as doctor", "the doctor's script as triage", "shared by_exam",
                              "shared by_pain", "an undeclared name", "a forced action"])
def test_a_marked_prefix_parent_is_a_declared_script_of_every_role(cast):
    with pytest.raises(ValueError) as e:
        _model_parent(cast)
    assert "family" in str(e.value), str(e.value)


def test_a_marked_prefix_parent_of_declared_scripts_builds_and_unmarked_runs_are_unchanged():
    assert _args(_model_parent({"triage": "by_pain", "doctor": "by_exam"}), "admit")["family"] == PARENT_FAMILY
    for cast in ({"triage": "by_pain", "doctor": "by_exam>discharge_all@1"}, "by_exam", LOCAL,
                 {"triage": "by_pain", "doctor": 'do:{"disposition": "admit"}'}):
        try:
            d = _model_parent(cast, family=None)
        except ValueError as exc:             # an unmarked run is refused only by the rules it always had
            assert "family" not in str(exc), (cast, exc)
        else:
            assert _args(d, "admit").get("family") is None


def test_a_model_run_without_a_family_marker_is_unchanged():
    d = _model_parent({"triage": "by_pain", "doctor": LOCAL}, family=None)
    assert _args(d, "admit").get("family") is None


@pytest.mark.parametrize("limit", [True, 1.0])
def test_a_prefix_parents_limit_is_its_k_as_a_whole_number(limit):
    with pytest.raises(ValueError) as e:
        _model_parent({"triage": "by_pain", "doctor": "by_exam"}, family={"kind": "prefix_parent", "k": 1},
                      limit=limit)
    assert "family" in str(e.value)
    assert _args(_model_parent({"triage": "by_pain", "doctor": "by_exam"}, family={"kind": "prefix_parent", "k": 1},
                               limit=1), "admit")["family"]["k"] == 1


CHILD2 = {"kind": "child", "k": 2, "child": 1, "repetition": 1, "parent": "wf-parent"}


@pytest.mark.parametrize("cut", [0, 1, 2])
def test_a_later_segment_before_or_at_the_original_cut_is_refused(cut):
    with pytest.raises(ValueError) as e:
        _child_definition(CHILD2, kind="continuation", branch_of="wf-segment-1", cut=cut)
    assert "family" in str(e.value)


@pytest.mark.parametrize("kind", ["sibling", None])
def test_an_unknown_or_missing_lineage_kind_is_refused_for_a_family_child(kind):
    with pytest.raises(ValueError) as e:
        _child_definition(CHILD2, kind=kind, branch_of="wf-parent", cut=2)
    assert "family" in str(e.value)


def test_a_later_segment_from_the_prefix_parent_itself_is_refused():
    with pytest.raises(ValueError) as e:
        _child_definition(CHILD2, kind="continuation", branch_of="wf-parent", cut=3)
    assert "family" in str(e.value)


@pytest.mark.parametrize("k, ok", [(1, True), (6, False)])
@pytest.mark.parametrize("cut", [3, 5])
def test_a_later_segment_after_the_cut_builds_and_one_claiming_a_later_cut_does_not(cut, k, ok):
    family = {"kind": "child", "k": k, "child": 1, "repetition": 1, "parent": "wf-parent"}
    if ok:
        d = _child_definition(family, kind="continuation", branch_of="wf-segment-1", cut=cut)
        assert _args(d, "resume")["family"] == family
    else:
        with pytest.raises(ValueError):
            _child_definition(family, kind="continuation", branch_of="wf-segment-1", cut=cut)


def test_the_genuine_later_segments_of_the_main_family_build_from_their_own_records():
    """Every continuation of the genuine family_main record rebuilt from its own recorded inputs. Its source names
    this code as producer: the producer check (unchanged, separately tested) is not what this exercises - the family
    binding at each segment's real checkpoint is."""
    from s7_records import raw
    from planspiel import branch, core
    d = raw("family_main")
    seen = 0
    for m in d["manifests"]:
        tasks = {t.get("key"): t for t in m["definition"]["tasks"]}
        if "lineage" not in tasks:
            continue
        lin = tasks["lineage"]["params"]["inputs"]["__args__"]
        res = tasks["resume"]["params"]["inputs"]["__args__"]
        if lin["kind"] != "continuation":
            continue
        seen += 1
        branch.encounter_from.to_dict(res["checkpoint"], lin["policy"], lin["branch_of"], lin["after_decision"],
                                      lin["checkpoint_hash"], "continuation", None, 2, res["scenario"],
                                      source={**lin["source"], "producer": core.engine_identity()},
                                      family=res["family"])
    assert seen >= 4


# ---- C · the worker-refusal fixture, run by run --------------------------------------------------------------------

def test_the_worker_refusals_are_this_codes_run_by_run_with_the_one_deliberate_exception():
    from s7_records import raw
    from test_s7_correction import worker_refusal_problems
    from planspiel.identity import engine_identity
    d = raw("family_worker_refusals")
    host = engine_identity()["simulation_digest"]
    assert worker_refusal_problems(d, host) == []
    for damage in ("stale", "missing"):
        changed = copy.deepcopy(d)
        m = next(m for m in changed["manifests"]
                 if m["workflow_id"] == changed["facts"]["cases"]["cut"]["run"])
        t = next(t for t in m["definition"]["tasks"] if t.get("key") == "resume")
        if damage == "stale":
            t["params"]["inputs"]["__args__"]["expected"]["simulation_digest"] = "sha256:" + "2" * 64
        else:
            del t["params"]["inputs"]["__args__"]["expected"]
        assert worker_refusal_problems(changed, host), damage



# ---- interim follow-up · one stable input, whatever dict subclass carries it ------------------------------------------

class HidingIteration(dict):
    """Its own iteration hides near spellings; its stored entries hold them."""
    def __iter__(self):
        return (k for k in dict.__iter__(self) if k in Experiment.model_fields or k.startswith("_"))

    def keys(self):
        return list(iter(self))

    def items(self):
        return [(k, dict.__getitem__(self, k)) for k in self]


class HidingFamily(dict):
    """Its get hides the exact family; its stored entries hold it."""
    def get(self, key, default=None):
        return default if key == "continuations" else dict.get(self, key, default)

    def __getitem__(self, key):
        if key == "continuations":
            raise KeyError(key)
        return dict.__getitem__(self, key)


class OverriddenEntries(dict):
    """keys and items that report something other than what is stored."""
    def keys(self):
        return [k for k in dict.keys(self) if k != "reader"]

    def items(self):
        return [(k, ("strict-v1" if k == "reader" else v)) for k, v in dict.items(self)]


def outcome(data):
    try:
        e = Experiment.model_validate(data)
    except ValueError as exc:
        text = reason_of(exc)
        return ("refused", "did you mean" in text, "not with agents" in text)
    return ("accepted", json.dumps(e.model_dump(mode="json"), sort_keys=True))


def stored_plans():
    family = plan(seeds=[1], reader="compat-v0", constraints="omit")
    yield "a valid family, non-default policy", family
    yield "an ordinary plan", {k: v for k, v in plan(seeds=[1], agents=[LOCAL]).items() if k != "continuations"}
    yield "the exact family beside agents", plan(seeds=[1], agents=[LOCAL])
    for key in ("continuation", "Continuations", "continuations\u00a0"):
        p = plan(seeds=[1], agents=[LOCAL])
        p[key] = p.pop("continuations")
        yield f"{key!r} beside agents", p
    for key, value in (("Reader", "compat-v0"), ("Constraints", "omit")):
        o = {k: v for k, v in plan(seeds=[1], agents=[LOCAL]).items() if k != "continuations"}
        yield f"{key} beside an ordinary plan", {**o, key: value}


PLANS = list(stored_plans())


@pytest.mark.parametrize("cls", [HidingIteration, HidingFamily, OverriddenEntries])
@pytest.mark.parametrize("name, stored", PLANS, ids=[n for n, _ in PLANS])
def test_a_dict_subclass_is_judged_by_its_stored_entries(cls, name, stored):
    assert outcome(cls(copy.deepcopy(stored))) == outcome(copy.deepcopy(stored)), name


# ---- interim follow-up · the worker-refusal fixture, strictly ------------------------------------------------------

def _fixture():
    from s7_records import raw
    from test_s7_correction import worker_refusal_problems
    d = raw("family_worker_refusals")
    by_run = {m["workflow_id"]: m for m in d["manifests"]}
    host = by_run[d["facts"]["cases"]["cut"]["run"]]
    host = next(t for t in host["definition"]["tasks"] if t.get("key") == "lineage")["params"]["inputs"]["__args__"][
        "expected"]["simulation_digest"]                  # the fixture's own pin: a control at its old digest only
    return d, host, worker_refusal_problems


def _run(d, name):
    return next(m for m in d["manifests"] if m["workflow_id"] == d["facts"]["cases"][name]["run"])


def test_the_worker_refusal_fixture_at_its_own_pin_and_a_valid_reorder():
    d, host, check = _fixture()
    assert check(d, host) == []
    d2 = copy.deepcopy(d)
    d2["manifests"].reverse()
    assert check(d2, host) == []


def _dup_manifest(first):
    def damage(d):
        dup = copy.deepcopy(_run(d, "cut"))
        t = next(t for t in dup["definition"]["tasks"] if t.get("key") == "resume")
        t["params"]["inputs"]["__args__"]["expected"]["simulation_digest"] = "sha256:" + "3" * 64
        d["manifests"].insert(0 if first else len(d["manifests"]), dup)
    return damage


def _dup_input(first):
    def damage(d):
        tasks = _run(d, "cut")["definition"]["tasks"]
        dup = copy.deepcopy(next(t for t in tasks if t.get("key") == "lineage"))
        dup["params"]["inputs"]["__args__"]["expected"]["simulation_digest"] = "sha256:" + "3" * 64
        tasks.insert(0 if first else len(tasks), dup)
    return damage


def _cases(change):
    def damage(d):
        change(d["facts"]["cases"])
    return damage


STRICT = {
    "a conflicting duplicate run, before": _dup_manifest(True),
    "a conflicting duplicate run, after": _dup_manifest(False),
    "a conflicting duplicate input, before": _dup_input(True),
    "a conflicting duplicate input, after": _dup_input(False),
    "a missing case": _cases(lambda c: c.pop("protocol")),
    "an extra case": _cases(lambda c: c.update(another=dict(c["cut"]))),
    "a reused run id": _cases(lambda c: c["checkpoint"].update(run=c["cut"]["run"])),
    "an empty run id": _cases(lambda c: c["checkpoint"].update(run="")),
    "a missing run id": _cases(lambda c: c["checkpoint"].pop("run")),
    "a case without its run": lambda d: d["manifests"].remove(_run(d, "cut")),
    "no lineage input": lambda d: _run(d, "cut")["definition"]["tasks"].remove(
        next(t for t in _run(d, "cut")["definition"]["tasks"] if t.get("key") == "lineage")),
    "malformed: cases not an object": lambda d: d["facts"].update(cases=["cut"]),
    "malformed: a manifest without a definition": lambda d: _run(d, "cut").pop("definition"),
}


@pytest.mark.parametrize("name", list(STRICT))
def test_the_worker_refusal_fixture_check_names_each_malformation(name):
    d, host, check = _fixture()
    d = copy.deepcopy(d)
    STRICT[name](d)
    problems = check(d, host)                   # a clear failure, never an exception
    assert problems, name


# ---- after acquisition · malformed containers in the worker-refusal fixture are named, never raised ------------------

def _set_workflow_id(value):
    def damage(d):
        _run(d, "cut")["workflow_id"] = value
    return damage


def _set_part(part, value):
    def damage(d):
        t = next(t for t in _run(d, "cut")["definition"]["tasks"] if t.get("key") == "lineage")
        if part == "params":
            t["params"] = value
        elif part == "inputs":
            t["params"]["inputs"] = value
        else:
            t["params"]["inputs"]["__args__"] = value
    return damage


CONTAINERS = {f"workflow_id {v!r}": _set_workflow_id(v) for v in ([], {})}
CONTAINERS.update({f"{part} {v!r}": _set_part(part, v) for part in ("params", "inputs", "__args__")
                   for v in (["x"], "text", True)})


@pytest.mark.parametrize("name", list(CONTAINERS))
def test_a_malformed_container_in_the_worker_refusal_fixture_is_a_named_problem(name):
    d, host, check = _fixture()
    d = copy.deepcopy(d)
    CONTAINERS[name](d)
    problems = check(d, host)                   # named, never an exception
    assert problems and all(isinstance(p, str) for p in problems), name
