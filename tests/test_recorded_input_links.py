"""Rows that identify themselves, and pairs whose members do not contradict each other.

Second supplement to tests/test_recorded_input_admission.py.

A complete row that is supplied to a public function says what it is: it has an id, a method, an agent, a world
configuration and its completion. One that lacks any of these is refused with a ValueError naming the field
(and the row, where it has an id) - not by a KeyError further down, and not read as something else.

The members of a pair are guarded against explicit contradictions, also when no other rows are supplied:

  - the original is an `original`, the branch a `checkpoint_branch` (or, in earlier records, a `replay_branch`),
    the full rerun a `full_rerun` - where a member names its method, the positions may not be interchanged;
  - a configuration supplied on the branch or the full rerun, seed included, is the original's;
  - a `parent` given on the branch names the original;
  - a `compares_to` given on the full rerun names the branch.

A contradiction is a ValueError that names the pair's original and the role. What is missing is not a
contradiction: a member without method, configuration, `parent` or `compares_to` - as earlier inputs and
hand-built pairs have them - is taken as before. **That is a limit:** for such members nothing here can show
that the branch belongs to this original; only the producer is compared. Nothing is inferred from how an id
is spelled, and no second copy of a member among the rows is required.

Failed members are counted as failed, as before. Two pairs of the same original are two pairs, as before.

Constructed in memory from real records of the packaged causal reference; no world is run through a service.
"""
import copy

import pytest

import test_interventions as ti
import test_recorded_input_admission as adm
from planspiel import analysis, identity
from spread_reference import Checks

HERE, V054 = adm.HERE, adm.V054
attempt, said, applied = adm.attempt, adm.said, adm.applied


def named(raised, *names):
    """The refusal for content: a ValueError that names every given thing - not a KeyError, TypeError or
    AttributeError that merely stops the call."""
    return isinstance(raised, ValueError) and all(n in str(raised) for n in names)


# ---- C3: a complete row identifies itself ---------------------------------------------------------------------------------

FIELDS = ["id", "method", "agent", "config", "ok"]
ROW_ENTRIES = ["stats.paired", "stats.compare", "stats.denominators", "analysis.outcomes"]


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("name", ROW_ENTRIES)
def test_a_complete_row_without_one_of_its_identifying_fields_is_refused(name, field):
    rows = adm.two_agents()
    rows[5] = {k: v for k, v in rows[5].items() if k != field}        # B-1
    got, raised = attempt(lambda: adm.ROW_CALLS[name](rows))
    ck = Checks(f"{name}, no {field}")
    ck.eq("no result", got, None)
    ck.true(f"a ValueError naming `{field}`" + ("" if field == "id" else " and the row"),
            named(raised, field) and (field == "id" or "B-1" in str(raised)), said(raised))
    ck.done(2)


def test_a_row_with_all_its_fields_and_more_is_read():
    """What a row carries beyond these fields is its own matter."""
    rows = [{**r, "wall_s": 1.5, "note": "extra"} for r in adm.two_agents()]
    got, raised = attempt(lambda: adm.ROW_CALLS["stats.paired"](rows))
    assert raised is None and got["difference"] == 1.0, said(raised)


# ---- members as the runner records them ------------------------------------------------------------------------------------

def recorded():
    """Original, checkpoint branch and full rerun with the metadata the runner writes: ids, methods, the shared
    configuration, the branch's parent and the rerun's compares_to."""
    original, branch, full = adm.members()
    cfg = copy.deepcopy(original["config"])
    bid = f"{original['id']}/k3-do1"
    branch = {**branch, "id": bid, "method": "checkpoint_branch", "agent": "do1", "config": copy.deepcopy(cfg),
              "parent": original["id"], "after_decision": 3}
    full = {**full, "id": f"{original['id']}/full-k3-do1", "method": "full_rerun", "agent": "do1",
            "config": copy.deepcopy(cfg), "compares_to": bid}
    return original, branch, full


def effects(pairs, **kw):
    return attempt(lambda: analysis.intervention_effects(pairs, ti.cr, "adverse", **kw))


def test_members_as_the_runner_records_them_give_the_effect():
    original, branch, full = recorded()
    groups, raised = effects([adm.pair(original, branch, full)])
    ck = Checks("recorded members")
    ck.eq("directly", (raised, applied(groups)), (None, [(1, 1, 0)]))
    found, raised = attempt(lambda: analysis.analyse(adm.Plan(), [original], [adm.pair(original, branch, full)],
                                                     ti.cr, []))
    ck.eq("through analyse, the original alone among the rows", (raised, applied((found or {}).get("interventions"))),
          (None, [(1, 1, 0)]))
    earlier = {**branch, "method": "replay_branch"}
    groups, raised = effects([adm.pair(original, earlier, full)])
    ck.eq("an earlier record's replay_branch in the branch's place", (raised, applied(groups)), (None, [(1, 1, 0)]))
    ck.done(3)


def test_members_without_the_optional_metadata_are_taken_as_before():
    """The limit, stated: without method, configuration, parent or compares_to nothing can show the link."""
    original, branch, full = adm.members()                     # branch and full: only `ok` and `steps`
    ck = Checks("missing metadata")
    groups, raised = effects([adm.pair(original, branch, full)])
    ck.eq("no metadata on branch and full", (raised, applied(groups)), (None, [(1, 1, 0)]))
    _, rb, rf = recorded()
    for label, b, f in (("no parent on the branch", {k: v for k, v in rb.items() if k != "parent"}, rf),
                        ("no compares_to on the full rerun", rb, {k: v for k, v in rf.items() if k != "compares_to"}),
                        ("no configuration on the branch", {k: v for k, v in rb.items() if k != "config"}, rf),
                        ("no method on the full rerun", rb, {k: v for k, v in rf.items() if k != "method"}),
                        ("a compares_to on the rerun, a branch without an id",
                         {k: v for k, v in rb.items() if k != "id"}, rf)):
        groups, raised = effects([adm.pair(original, b, f)])
        ck.eq(label, (raised, applied(groups)), (None, [(1, 1, 0)]))
    ck.done(6)


def test_nothing_is_inferred_from_the_spelling_of_an_id():
    """Ids that look like another world's, with consistent metadata: the effect. Ids that look right, with a
    parent that names another world: refused (below). The id's text decides nothing."""
    original, branch, full = recorded()
    odd_branch = {**branch, "id": "w999/k7-other"}
    odd_full = {**full, "id": "something else entirely", "compares_to": "w999/k7-other"}
    groups, raised = effects([adm.pair(original, odd_branch, odd_full)])
    assert raised is None and applied(groups) == [(1, 1, 0)], said(raised)


# ---- D8: the positions are not interchangeable -----------------------------------------------------------------------------

def test_branch_and_full_rerun_exchanged_are_refused():
    original, branch, full = recorded()
    groups, raised = effects([adm.pair(original, full, branch)])
    ck = Checks("exchanged")
    ck.eq("no effect", groups, None)
    ck.true("a ValueError naming the pair's original and a role", named(raised, original["id"])
            and ("branch" in str(raised) or "full" in str(raised)), said(raised))
    found, raised = attempt(lambda: analysis.analyse(adm.Plan(), [original], [adm.pair(original, full, branch)],
                                                     ti.cr, []))
    ck.true("through analyse too", found is None and named(raised, original["id"]), said(raised))
    ck.done(3)


POSITIONS = {
    "a full rerun in the branch's place": ("branch", lambda o, b, f: {**b, "method": "full_rerun"}),
    "an original in the branch's place": ("branch", lambda o, b, f: {**b, "method": "original"}),
    "a checkpoint branch in the full rerun's place": ("full", lambda o, b, f: {**f, "method": "checkpoint_branch"}),
    "a replay branch in the full rerun's place": ("full", lambda o, b, f: {**f, "method": "replay_branch"}),
    "an original in the full rerun's place": ("full", lambda o, b, f: {**f, "method": "original"}),
    "a checkpoint branch in the original's place": ("original", lambda o, b, f: {**o, "method": "checkpoint_branch"}),
    "a full rerun in the original's place": ("original", lambda o, b, f: {**o, "method": "full_rerun"}),
    "an unknown method in the branch's place": ("branch", lambda o, b, f: {**b, "method": "prefix_parent"}),
}


@pytest.mark.parametrize("what", list(POSITIONS))
def test_a_member_whose_method_contradicts_its_place_is_refused(what):
    role, change = POSITIONS[what]
    m = dict(zip(("original", "branch", "full"), recorded()))
    m[role] = change(m["original"], m["branch"], m["full"])
    groups, raised = effects([adm.pair(m["original"], m["branch"], m["full"])])
    ck = Checks(what)
    ck.eq("no effect", groups, None)
    ck.true("a ValueError naming the pair's original, the role and `method`",
            named(raised, "w1", role, "method"), said(raised))
    ck.done(2)


# ---- D9: a member of another world -----------------------------------------------------------------------------------------

LINKS = {
    "the branch's parent names another world": ("branch", "parent", lambda o, b, f: {**b, "parent": "w2"}),
    "the branch's seed is another": ("branch", "config", lambda o, b, f: {**b, "config": {**b["config"], "seed": 2}}),
    "the branch's world configuration is another": ("branch", "config",
                                                    lambda o, b, f: {**b, "config": {**b["config"], "patients": 7}}),
    "the branch's seed is of another type (1.0 for 1)": ("branch", "config",
                                                         lambda o, b, f: {**b, "config": {**b["config"], "seed": 1.0}}),
    "the full rerun's seed is another": ("full", "config", lambda o, b, f: {**f, "config": {**f["config"], "seed": 2}}),
    "the full rerun compares to another branch": ("full", "compares_to",
                                                  lambda o, b, f: {**f, "compares_to": "w2/k3-do1"}),
    "the full rerun compares to the original": ("full", "compares_to", lambda o, b, f: {**f, "compares_to": o["id"]}),
}


@pytest.mark.parametrize("what", list(LINKS))
def test_a_member_that_says_it_belongs_elsewhere_is_refused(what):
    role, field, change = LINKS[what]
    m = dict(zip(("original", "branch", "full"), recorded()))
    m[role] = change(m["original"], m["branch"], m["full"])
    ck = Checks(what)
    groups, raised = effects([adm.pair(m["original"], m["branch"], m["full"])])
    ck.eq("directly: no effect", groups, None)
    ck.true(f"directly: a ValueError naming the pair's original, the role and `{field}`",
            named(raised, "w1", role, field), said(raised))
    found, raised = attempt(lambda: analysis.analyse(adm.Plan(), [m["original"]],
                                                     [adm.pair(m["original"], m["branch"], m["full"])], ti.cr, []))
    ck.true("through analyse: refused the same way", found is None and named(raised, "w1", role, field), said(raised))
    ck.done(3)


def test_a_whole_branch_of_another_world_is_refused_by_what_it_says():
    """The real thing: the branch and rerun of seed 2, recorded as such, beside the original of seed 1."""
    original, _, _ = recorded()
    o2 = adm.other_world()
    final, records = ti.run_spec(ti.cr, ti.cr.initial_state(2, patients=6), 'treat_none!3={"treat":true}')
    steps = [{"record": r, "state": None} for r in records[:-1]] + [{"record": records[-1], "state": final}]
    b2 = {"ok": True, "steps": steps, "id": f"{o2['id']}/k3-do1", "method": "checkpoint_branch",
          "config": copy.deepcopy(o2["config"]), "parent": o2["id"]}
    f2 = {"ok": True, "steps": copy.deepcopy(steps), "id": f"{o2['id']}/full-k3-do1", "method": "full_rerun",
          "config": copy.deepcopy(o2["config"]), "compares_to": b2["id"]}
    ck = Checks("another world's branch")
    groups, raised = effects([adm.pair(o2, b2, f2)])
    ck.eq("with its own original: the effect", (raised, [g[:2] for g in applied(groups)]), (None, [(1, 1)]))
    groups, raised = effects([adm.pair(original, b2, f2)])
    ck.true("with the original of seed 1: refused, naming it and the branch", groups is None
            and named(raised, original["id"], "branch"), said(raised))
    ck.done(2)


def test_a_failed_member_is_counted_whatever_else_it_carries():
    """Failure accounting stays: a member that did not complete is not examined for links."""
    original, branch, full = recorded()
    lost_branch = {"ok": False, "steps": [], "id": branch["id"], "method": "checkpoint_branch",
                   "config": copy.deepcopy(branch["config"]), "parent": original["id"]}
    lost_full = {"ok": False, "steps": [], "id": full["id"], "method": "full_rerun", "compares_to": branch["id"]}
    ck = Checks("failed members")
    groups, raised = effects([adm.pair(original, lost_branch, lost_full)])
    ck.eq("the branch failed: a failed world", (raised, applied(groups)), (None, [(1, 0, 1)]))
    groups, raised = effects([adm.pair(original, branch, lost_full)])
    ck.eq("only the full rerun failed: the effect stays", (raised, applied(groups)), (None, [(1, 1, 0)]))
    ck.done(2)


# ---- D2 and D3: producers, beside rows and across pairs ---------------------------------------------------------------------

@pytest.mark.parametrize("damage", list(adm.PAIR_DAMAGE))
@pytest.mark.parametrize("role", ["original", "branch", "full"])
def test_a_member_of_another_producer_is_refused_beside_a_valid_row_too(role, damage):
    """The nine again, through analyse with the valid original among the rows."""
    original, branch, full = recorded()
    m = {"original": original, "branch": branch, "full": full}
    m[role] = adm.with_producer(m[role], adm.PAIR_DAMAGE[damage])
    found, raised = attempt(lambda: analysis.analyse(adm.Plan(), [original],
                                                     [adm.pair(m["original"], m["branch"], m["full"])], ti.cr, []))
    ck = Checks(f"beside a row: {role}, {damage}")
    ck.eq("no result", found, None)
    ck.true("refused by name, naming the pair's original" + ("" if role == "original" else " and the role"),
            named(raised, "w1") and (role == "original" or role in str(raised)), said(raised))
    if role != "original":
        ck.true("as a producer refusal", isinstance(raised, identity.ProducerRefused), said(raised))
    ck.done(2 if role == "original" else 3)


def test_rows_of_one_producer_and_pairs_of_another_are_refused_together():
    """Each group is homogeneous on its own; together they are two producers."""
    original, branch, full = recorded()
    release = [adm.with_producer(m, V054) for m in (original, branch, full)]
    ck = Checks("two homogeneous groups")
    groups, raised = effects([adm.pair(*release)])
    ck.eq("the release's pair alone: the effect", (raised, applied(groups)), (None, [(1, 1, 0)]))
    groups, raised = effects([adm.pair(original, branch, full), adm.pair(*release)])
    ck.true("a current pair and a release pair in one call: refused by name", groups is None
            and isinstance(raised, identity.ProducerRefused) and "w1" in str(raised), said(raised))
    other = adm.other_world()
    found, raised = attempt(lambda: analysis.analyse(adm.Plan(), [other, release[0]], [adm.pair(*release)], ti.cr, []))
    ck.true("current rows beside a release original and its release pair: refused by name", found is None
            and isinstance(raised, identity.ProducerRefused), said(raised))
    found, raised = attempt(lambda: analysis.analyse(adm.Plan(), [release[0]], [adm.pair(*release)], ti.cr, []))
    ck.eq("the release throughout, rows and pair: the effect", (raised, applied((found or {}).get("interventions"))),
          (None, [(1, 1, 0)]))
    ck.done(4)


# ---- D11: as before -----------------------------------------------------------------------------------------------------------

def test_two_pairs_of_the_same_original_are_two_pairs_as_before():
    original, branch, full = recorded()
    groups, raised = effects([adm.pair(original, branch, full), adm.pair(original, copy.deepcopy(branch),
                                                                         copy.deepcopy(full))])
    assert raised is None and applied(groups) == [(2, 2, 0)], said(raised)
