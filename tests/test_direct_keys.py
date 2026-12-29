"""The declared-key rule on the direct graphs (0.5.5, S4b correction after a99bd74). `encounter` and
`encounter_from` (`.to_dict`, `.run`) resolve the effective declarations per served role, as the managed clients
do: a supplied whole number overrides that role's scenario maximum; an omitted entry, an empty mapping or None
inherits it - it never erases a known declaration; an unknown role, an informant or a non-string name is refused
by field; a model role with no declared maximum is refused before submission; a genuinely undeclared script keeps
the map's item limit; a shared scripted map's combined known maximum must fit Gleitzeit's maximum map limit.
A world the scenario itself refuses keeps falling back (admit refuses it at runtime)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
import keycase  # noqa: E402
import roles_world_together as together  # noqa: E402
from test_capacity_shared_map import dues, previous  # noqa: E402

from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, capacity, core, workflow  # noqa: E402
from planspiel.experiment import Experiment  # noqa: E402
from planspiel.scenarios import load  # noqa: E402


class Submitted(Exception):
    pass


@pytest.fixture
def submissions(monkeypatch):
    seen = []

    async def submit(self, definition, *a, **k):
        seen.append(definition)
        raise Submitted()
    from gleitzeit.client import GleitzeitClient
    monkeypatch.setattr(GleitzeitClient, "submit_workflow", submit)
    return seen


def initial(seed, agent, keys, scenario="keycase", world=None):
    return workflow.encounter.to_dict(seed, agent, scenario=scenario, world=world or {"subjects": 1}, keys=keys)


def restored(seed, agent, keys, scenario="keycase", world=None):
    st = load(scenario).initial_state(seed, **(world or {"subjects": 1}))
    return branch.encounter_from.to_dict(st, agent, "probe", 0, core.digest(st), scenario=scenario, keys=keys, source=recorded(st, "probe"))


PATHS = {"initial": initial, "restored": restored}
AGENTS = {"script": "first", "model": "ollama:sample", "cast-script": {"observer": "first"},
          "cast-model": {"observer": "ollama:sample"}}


def declared(definition):
    (limit,) = dues(definition).values()
    return limit["declared"]


def outcome(fn):
    try:
        d = fn()
    except Submitted:
        return "submitted"
    except Exception as e:  # noqa: BLE001
        return f"refused: {type(e).__name__}: {e}"
    return d


# ---------------------------------------------------------------- the one-role matrix (brief item 2)

INHERIT = [None, {}, {"observer": None}]


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("agent", AGENTS)
@pytest.mark.parametrize("keys", INHERIT, ids=["omitted", "empty", "none"])
def test_a_declaration_of_one_is_kept(path, agent, keys):
    assert declared(PATHS[path](1, AGENTS[agent], keys)) == 1


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("agent", AGENTS)
@pytest.mark.parametrize("keys", INHERIT, ids=["omitted", "empty", "none"])
def test_a_malformed_declaration_cannot_be_erased(path, agent, keys):
    with pytest.raises(capacity.CapacityRefused, match=r"MAX_PENDING of scenario keycase: role 'observer'.*True"):
        PATHS[path](2, AGENTS[agent], keys)


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("agent", AGENTS)
def test_a_valid_override_replaces_the_scenario_value(path, agent):
    assert declared(PATHS[path](2, AGENTS[agent], {"observer": 1})) == 1
    assert declared(PATHS[path](3, AGENTS[agent], {"observer": 1})) == 1
    assert declared(PATHS[path](1, AGENTS[agent], {"observer": 0})) == 0


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("agent", AGENTS)
@pytest.mark.parametrize("keys", INHERIT, ids=["omitted", "empty", "none"])
def test_an_empty_map_stays_empty_before_inference(path, agent, keys):
    d = PATHS[path](3, AGENTS[agent], keys)
    assert declared(d) == 0
    (limit,) = dues(d).values()
    with pytest.raises(ValueError, match="declared maximum 0; the map was not expanded"):
        workflow.due.fn(previous(["observer:desk/s1"]), "observer", "first", limit)


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("agent", ["model", "cast-model"])
@pytest.mark.parametrize("keys", INHERIT, ids=["omitted", "empty", "none"])
def test_an_undeclared_model_is_refused(path, agent, keys):
    with pytest.raises(capacity.CapacityRefused, match="role 'observer' has a model agent but no declared maximum"):
        PATHS[path](4, AGENTS[agent], keys)


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("agent", ["script", "cast-script"])
@pytest.mark.parametrize("keys", INHERIT, ids=["omitted", "empty", "none"])
def test_an_undeclared_script_keeps_the_fallback(path, agent, keys):
    d = PATHS[path](4, AGENTS[agent], keys)
    assert declared(d) is None and dues(d) and list(dues(d).values())[0]["map_items"] == 100


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("agent", AGENTS)
def test_an_undeclared_model_with_an_explicit_maximum_runs(path, agent):
    assert declared(PATHS[path](4, AGENTS[agent], {"observer": 1})) == 1


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("keys", [{"typo": 1}, {"observer": 1, "typo": None}, {2: 1}, {"other": 1, 2: 2},
                                  [("observer", 1)], "observer"],
                         ids=["unknown", "unknown-none", "int", "mixed", "pairs", "string"])
def test_unknown_or_malformed_keys_are_refused_by_field(path, keys):
    with pytest.raises(ValueError, match=r"^keys"):
        PATHS[path](3, "ollama:sample", keys)


@pytest.mark.parametrize("path", PATHS)
def test_an_informant_is_named(path):
    for keys in ({"companion": 1}, {"triage": 1, "companion": None}):
        with pytest.raises(ValueError, match="keys: 'companion' is an informant of triage_desk"):
            PATHS[path](0, "by_exam", keys, scenario="triage_desk", world={"patients": 1})


@pytest.mark.parametrize("path", PATHS)
def test_a_world_without_deciding_roles(path):
    world = {}
    st = load("exposure_reference").initial_state(1)
    PATHS[path](1, "none", None, scenario="exposure_reference", world=world) if path == "initial" else \
        branch.encounter_from.to_dict(st, "none", "p", 0, core.digest(st), scenario="exposure_reference", source=recorded(st, "p"))
    with pytest.raises(ValueError, match=r"^keys: \['observer'\] - not deciding roles"):
        workflow.encounter.to_dict(1, "none", scenario="exposure_reference", world=world, keys={"observer": 1})


class Lying(dict):
    def items(self):
        return {}.items()

    def get(self, key, default=None):
        return None

    def __iter__(self):
        return iter(())


@pytest.mark.parametrize("path", PATHS)
def test_misleading_methods_cannot_hide_an_override(path):
    assert declared(PATHS[path](2, "ollama:sample", Lying({"observer": 1}))) == 1


# ---------------------------------------------------------------- two roles


@pytest.fixture
def declare(monkeypatch):
    def set_(**values):
        monkeypatch.setattr(together, "MAX_PENDING", lambda state: dict(values), raising=False)
    return set_


def two(path, agent, keys):
    return PATHS[path](1, agent, keys, scenario="roles_world_together")


MIXED = {"triage": "first", "doctor": "ollama:sample"}


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("agent", ["first", "ollama:sample", "mixed"])
def test_a_partial_dictionary_cannot_hide_a_sibling(path, agent, declare):
    agent = MIXED if agent == "mixed" else agent
    for big, given in (("doctor", "triage"), ("triage", "doctor")):
        declare(**{big: 1001, given: 1})
        with pytest.raises(capacity.CapacityRefused, match=f"role '{big}'.*1001"):
            two(path, agent, {given: 1})
        with pytest.raises(capacity.CapacityRefused, match=f"role '{big}'.*1001"):
            two(path, agent, {})
        assert two(path, agent, {big: 1, given: 1})                     # both overridden: valid


@pytest.mark.parametrize("path", PATHS)
def test_a_missing_model_maximum_is_refused_and_an_explicit_one_runs(path, declare):
    declare(triage=1)                                                   # doctor undeclared
    with pytest.raises(capacity.CapacityRefused, match="role 'doctor' has a model agent but no declared maximum"):
        two(path, MIXED, {"triage": 1})
    assert two(path, MIXED, {"doctor": 1})
    assert two(path, {"triage": "first", "doctor": "second"}, None)     # a script keeps the fallback


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("d, t, shared_ok", [(500, 500, True), (500, 501, False), (1000, 1, False),
                                             (1000, 1000, False), (0, 1000, True)])
@pytest.mark.parametrize("given", [False, True], ids=["declared", "keys"])
def test_shared_and_separate_scripts_at_the_limit(path, d, t, shared_ok, given, declare):
    declare(doctor=d, triage=t)
    keys = {"doctor": d, "triage": t} if given else None
    if shared_ok:
        (limit,) = dues(two(path, "first", keys)).values()
        assert limit["declared"] == d + t and limit["roles"] == {"doctor": d, "triage": t}
    else:
        with pytest.raises(capacity.CapacityRefused, match=f"{d + t} pending decision keys.*1000"):
            two(path, "first", keys)
    assert two(path, {"doctor": "first", "triage": "first"}, keys)      # two maps, each within the limit


# ---------------------------------------------------------------- legitimate inputs and the other clients


@pytest.mark.parametrize("path", PATHS)
def test_keys_from_the_planner_still_build(path, declare):
    declare(triage=1)
    agent = {"triage": "first", "doctor": "second"}
    r = capacity.plan("initial", agent, "roles_world_together", seed=1, world={"subjects": 1})
    assert r["keys"] == {"triage": 1, "doctor": None}
    assert two(path, agent, r["keys"])


def test_a_world_the_scenario_refuses_still_falls_back():
    for agent in ("first", "ollama:sample"):
        assert workflow.encounter.to_dict(1, agent, scenario="keycase", world={"bogus": 1})


@pytest.mark.parametrize("field", ["max_pending"])
def test_mixed_type_roles_are_refused_by_field(field):
    for bad in ({"other": 1, 2: 2}, {2: 1}, {None: 0}, {False: 1}):
        with pytest.raises(ValueError, match=rf"^{field}"):
            capacity.plan_world("first", "keycase", seed=1, world={"subjects": 1}, max_pending=bad)
        with pytest.raises(ValueError, match=rf"^{field}"):
            workflow.run_world(1, "first", scenario="keycase", world={"subjects": 1}, max_pending=bad)
        with pytest.raises(ValueError):
            Experiment(name="p", seeds=[1], worlds={"subjects": [1]}, scenario="keycase", agents=["first"],
                       max_pending=bad)


def test_the_other_clients_agree(submissions):
    for seed, agent, ok in ((1, "ollama:sample", True), (2, "first", False), (3, "ollama:sample", True),
                            (4, "ollama:sample", False), (4, "first", True)):
        result = outcome(lambda: workflow.run_world(seed, agent, scenario="keycase", world={"subjects": 1},
                                                    max_runs=1))
        assert (result == "submitted") is ok, (seed, agent, result)


def test_the_direct_runs_submit_nothing_when_refused(submissions):
    st = keycase.initial_state(2, subjects=1)
    for fn in (lambda: workflow.encounter.run(2, "ollama:sample", scenario="keycase", world={"subjects": 1}, keys={},
                                              api_url="http://127.0.0.1:1"),
               lambda: branch.encounter_from.run(st, "ollama:sample", "p", 0, core.digest(st), scenario="keycase",
                                                 keys={}, api_url="http://127.0.0.1:1", source=recorded(st, "p"))):
        assert outcome(fn).startswith("refused: CapacityRefused")
    assert submissions == []
