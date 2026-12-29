"""A shared scripted map keeps each role's declaration (0.5.5, S4b correction, item 4). One scripted agent for every
role is one `decide` map over all roles: each role's known maximum is validated on its own (a declaration above
Gleitzeit's maximum map limit is refused whatever its siblings declare), and every moment checks each role's pending
keys against its own maximum as well as the map's total, before the map expands - as an explicit cast of the same
scripts does with one map per role. Unknown roles keep the scripted fallback (the map's item limit); empty maps
(a maximum of 0) are allowed."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
from test_decision_body import flat  # noqa: E402

from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, capacity, core, workflow  # noqa: E402
from planspiel.scenarios import load  # noqa: E402

SHARED, EXPLICIT = "first", {"triage": "first", "doctor": "first"}


def dues(definition):
    return {n: t["params"]["inputs"]["__args__"].get("limit") for n, _m, t, _p in flat(definition["tasks"])
            if n and n.startswith("due")}


def graphs(agent, scenario, keys):
    st = load(scenario).initial_state(1, subjects=1)
    return (workflow.encounter.to_dict(1, agent, scenario=scenario, world={"subjects": 1}, keys=keys),
            branch.encounter_from.to_dict(st, agent, "p", 0, core.digest(st), scenario=scenario, keys=keys, source=recorded(st, "p")))


def previous(keys):
    return {"state": {"decisions": 0}, "pending": [{"actor": k, "role": k.split(":")[0]} for k in keys]}


def test_the_shared_map_carries_each_roles_maximum():
    r = capacity.plan("initial", SHARED, "roles_world_cast", seed=1, world={"subjects": 1}, max_pending={"triage": 0})
    (m,) = r["maps"]
    assert m["roles_declared"] == {"triage": 0, "doctor": 1} and m["n_max"] == 1
    for d in graphs(SHARED, "roles_world_cast", {"triage": 0, "doctor": 1}):
        (limit,) = dues(d).values()
        assert limit["roles"] == {"triage": 0, "doctor": 1} and limit["declared"] == 1


@pytest.mark.parametrize("agent", [SHARED, EXPLICIT], ids=["shared", "explicit"])
def test_a_role_capped_at_zero_is_refused_at_its_moment(agent):
    keys = {"triage": 0, "doctor": 1}
    for d in graphs(agent, "roles_world_cast", keys):
        for name, limit in dues(d).items():
            role = None if name == "due" else ("triage" if "triage" in name else "doctor")
            if role in (None, "triage"):
                with pytest.raises(ValueError, match=r"role 'triage' has 1 pending decision keys.*declared maximum 0"):
                    workflow.due.fn(previous(["triage:desk/s1"]), role, agent if role is None else "first", limit)


@pytest.mark.parametrize("agent", [SHARED, EXPLICIT], ids=["shared", "explicit"])
def test_an_undeclared_sibling_never_hides_another_roles_bound(agent):
    with pytest.raises(capacity.CapacityRefused, match="1001.*1000"):
        capacity.plan("initial", agent, "roles_world_undeclared", seed=1, world={"subjects": 1},
                      max_pending={"doctor": 1001})
    r = capacity.plan("initial", agent, "roles_world_undeclared", seed=1, world={"subjects": 1},
                      max_pending={"doctor": 0})
    limits = [lim for d in graphs(agent, "roles_world_undeclared", {"doctor": 0, "triage": None})
              for lim in dues(d).values()]
    assert r["maps"]
    with pytest.raises(ValueError, match=r"role 'doctor' has 1 pending decision keys.*declared maximum 0"):
        workflow.due.fn(previous(["doctor:desk/s1", "triage:desk/s1"]), None if agent == SHARED else "doctor",
                        agent if agent == SHARED else "first",
                        limits[0] if agent == SHARED else [lim for lim in limits if lim.get("declared") == 0][0])


def test_the_scripted_fallback_and_empty_maps_are_kept():
    r = capacity.plan("initial", SHARED, "roles_world_undeclared", seed=1, world={"subjects": 1})
    (m,) = r["maps"]
    assert m["n_max"] == 100 and m["n_max_source"] == "map_items_default"
    assert workflow.due.fn(previous([]), None, SHARED,
                           {"declared": None, "map_items": 100, "roles": {"triage": 0, "doctor": None}}) == []


def test_the_shared_map_refusal_reads_correctly():
    with pytest.raises(ValueError, match="the roles of this map have 3 pending decision keys"):
        workflow.due.fn(previous(["a:x/1", "b:x/1", "a:x/2"]), None, SHARED, {"declared": 2, "map_items": 100})
