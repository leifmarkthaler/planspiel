"""A link stated by either copy of a pair member must be the pair's own - checked before any outcome is read.

Fourth supplement to tests/test_recorded_input_admission.py. Through `analysis.analyse` a branch or a full rerun
can be present twice: as the pair's member and as a supplied row of the same id. Each copy may say where the
record belongs:

  parent           on a branch: the id of its original
  after_decision   on a branch (checkpoint or, in earlier records, replay): the decision after which it branches -
                   the pair's `k`
  compares_to      on a full rerun: the id of the branch it is compared with

If **either** copy states one of these and the statement is not the pair's actual relation - another original,
another decision, another branch - the pair is refused by name, with a ValueError naming the pair's original,
the role and the field, before any outcome is read; also when the pair's own copy says nothing. With several
supplied rows of that id, each one is examined.

Kept: one correct statement with the other copy silent; both silent (the documented limit - the link of such a
member cannot be checked); a direct call of `intervention_effects`, which has only the pair's copies; a member
that did not complete, which is counted as failed and not examined. The comparison is typed: the text "7" is not
the id 7, 3.0 is not decision 3. This is a check of the links only: where a branch is placed is not concerned,
and rows that merely share an id are not refused for that.

Constructed in memory from real records of the packaged causal reference; no world is run through a service.
"""
import copy
import itertools

import pytest

import test_interventions as ti
import test_recorded_input_admission as adm
import test_recorded_input_links as lk
from planspiel import analysis
from spread_reference import Checks

attempt, said, applied = adm.attempt, adm.said, adm.applied
ABSENT = "(absent)"                                       # a marker for "the copy does not carry the field"
K = 3                                                     # the pair's decision: adm.pair(...)["k"]


def named(raised, *names):
    return isinstance(raised, ValueError) and all(n in str(raised) for n in names)


def with_field(member, field, value):
    out = copy.deepcopy(member)
    if value == ABSENT and isinstance(value, str):
        out.pop(field, None)
    else:
        out[field] = value
    return out


def analysed(rows, pairs):
    found, raised = attempt(lambda: analysis.analyse(adm.Plan(), rows, pairs, ti.cr, []))
    return (applied((found or {}).get("interventions")) if found is not None else None), raised


def two_copies(role, field, in_pair, in_row):
    """(rows, pair): the runner's three records as rows, and a pair whose `role` member is a copy - the field
    set, or left out, independently in the pair's copy and in the supplied row."""
    original, branch, full = lk.recorded()
    members = {"branch": branch, "full": full}
    row = with_field(members[role], field, in_row)
    mine = with_field(members[role], field, in_pair)
    rows = [original, row if role == "branch" else branch, row if role == "full" else full]
    pair = adm.pair(original, mine if role == "branch" else copy.deepcopy(branch),
                    mine if role == "full" else copy.deepcopy(full))
    return rows, pair


# ---- parent and compares_to: either copy --------------------------------------------------------------------------------

LINK = {"parent": ("branch", "w1", "w2"), "compares_to": ("full", "w1/k3-do1", "w2/k3-do1")}
STATES = ["absent", "correct", "wrong"]


@pytest.mark.parametrize("in_row", STATES)
@pytest.mark.parametrize("in_pair", STATES)
@pytest.mark.parametrize("field", list(LINK))
def test_a_link_stated_by_either_copy_must_be_the_pairs(field, in_pair, in_row):
    role, right, wrong = LINK[field]
    value = {"absent": ABSENT, "correct": right, "wrong": wrong}
    rows, pair = two_copies(role, field, value[in_pair], value[in_row])
    got, raised = analysed(rows, [pair])
    ck = Checks(f"{field}: pair {in_pair}, row {in_row}")
    if "wrong" in (in_pair, in_row):
        ck.eq("no effect", got, None)
        ck.true(f"a ValueError naming the pair's original, the {role} and `{field}`", named(raised, "w1", role, field),
                said(raised))
    else:
        ck.eq("nothing is raised", raised, None)
        ck.eq("the effect", got, [(1, 1, 0)])
    ck.done(2)


def test_the_runners_own_records_twice_give_the_effect():
    """The positive control as the runner has it: the pair's members are the very rows."""
    original, branch, full = lk.recorded()
    got, raised = analysed([original, branch, full], [adm.pair(original, branch, full)])
    assert raised is None and got == [(1, 1, 0)], said(raised)


# ---- the same seed under two originals ----------------------------------------------------------------------------------

def second_original():
    """Another original of the same world configuration - seed and all - under another policy."""
    o = ti.original_row(agent="treat_all")
    return {**o, "id": "w1-treat_all", "method": "original", "config": {"seed": 1, "patients": 6},
            "steps": o["steps"][:-1] + [{"record": o["steps"][-1]["record"], "state": o["final"]}]}


def test_a_branch_that_its_row_assigns_to_another_original_of_the_same_seed_is_refused():
    """Two originals share the configuration, so the configuration cannot tell them apart. The supplied branch
    row names the other one as its parent; the pair's copy says nothing. The effect would be computed from a
    branch that its own record gives to another original."""
    original, branch, full = lk.recorded()
    other = second_original()
    silent = with_field(branch, "parent", ABSENT)
    ck = Checks("two originals, one seed")
    ck.eq("the two originals have the same configuration and different ids",
          (other["config"] == original["config"], other["id"] != original["id"]), (True, True))
    got, raised = analysed([original, other, with_field(branch, "parent", other["id"]), full],
                           [adm.pair(original, silent, full)])
    ck.eq("the row names the other original: no effect", got, None)
    ck.true("refused by name: the pair's original, the branch, `parent`", named(raised, "w1", "branch", "parent"),
            said(raised))
    got, raised = analysed([original, other, branch, full], [adm.pair(original, silent, full)])
    ck.eq("the row names this original: the effect", (raised, got), (None, [(1, 1, 0)]))
    got, raised = analysed([original, other, silent, full], [adm.pair(original, silent, full)])
    ck.eq("neither copy says anything: taken as before (the limit)", (raised, got), (None, [(1, 1, 0)]))
    ck.done(5)


# ---- typed -----------------------------------------------------------------------------------------------------------------

def numbered(ident):
    """The runner's three records with the original's id replaced by `ident` everywhere it is named."""
    original, branch, full = lk.recorded()
    return {**original, "id": ident}, {**branch, "parent": ident}, full


@pytest.mark.parametrize("ident, stated, same", [(7, 7, True), (7, "7", False), (7, 7.0, False), (1, True, False),
                                                 ("7", 7, False), ("w1", "w1", True)],
                         ids=["7 and 7", "7 and the text 7", "7 and 7.0", "1 and True", "the text 7 and 7", "text and text"])
@pytest.mark.parametrize("where", ["pair", "row"])
def test_a_parent_is_compared_with_the_originals_id_by_type(where, ident, stated, same):
    original, branch, full = numbered(ident)
    said_so = with_field(branch, "parent", stated)
    silent = with_field(branch, "parent", ABSENT)
    rows = [original, said_so if where == "row" else silent, full]
    pair = adm.pair(original, said_so if where == "pair" else silent, full)
    got, raised = analysed(rows, [pair])
    ck = Checks(f"typed parent, {where}: {ident!r} and {stated!r}")
    if same:
        ck.eq("the same id: the effect", (raised, got), (None, [(1, 1, 0)]))
    else:
        ck.true("not the same id: refused by name", got is None and named(raised, "branch", "parent"), said(raised))
    ck.done(1)


# ---- permutations, and every matching row -------------------------------------------------------------------------------

@pytest.mark.parametrize("order", list(itertools.permutations(range(3))), ids=lambda o: "".join(map(str, o)))
def test_the_order_of_the_rows_changes_nothing(order):
    original, branch, full = lk.recorded()
    silent = with_field(branch, "parent", ABSENT)
    ck = Checks(f"order {order}")
    good = [original, branch, full]
    got, raised = analysed([good[i] for i in order], [adm.pair(original, silent, full)])
    ck.eq("consistent rows in this order: the effect", (raised, got), (None, [(1, 1, 0)]))
    bad = [original, with_field(branch, "parent", "w2"), with_field(full, "compares_to", "w2/k3-do1")]
    for label, rows in (("the branch row", [bad[0], bad[1], full]), ("the rerun row", [bad[0], branch, bad[2]])):
        got, raised = analysed([rows[i] for i in order], [adm.pair(original, silent, with_field(full, "compares_to", ABSENT))])
        ck.true(f"{label} contradicts, in this order: refused by name", got is None and named(raised, "w1"), said(raised))
    ck.done(3)


@pytest.mark.parametrize("position", ["first", "second"])
def test_every_supplied_row_of_the_members_id_is_examined(position):
    """Two rows carry the branch's id with the same content; one of them names another parent."""
    original, branch, full = lk.recorded()
    wrong = with_field(branch, "parent", "w2")
    twins = [wrong, copy.deepcopy(branch)] if position == "first" else [copy.deepcopy(branch), wrong]
    got, raised = analysed([original, *twins, full], [adm.pair(original, with_field(branch, "parent", ABSENT), full)])
    ck = Checks(f"twin rows, the contradicting one {position}")
    ck.eq("no effect", got, None)
    ck.true("refused by name: the branch, `parent`", named(raised, "w1", "branch", "parent"), said(raised))
    ck.done(2)


def test_two_consistent_rows_of_one_id_are_not_refused_for_being_two():
    original, branch, full = lk.recorded()
    got, raised = analysed([original, branch, copy.deepcopy(branch), full], [adm.pair(original, branch, full)])
    assert raised is None and got == [(1, 1, 0)], said(raised)


# ---- after_decision ---------------------------------------------------------------------------------------------------------

DECISIONS = {"absent": ABSENT, "the pair's k": K, "another decision": K + 1, "k as 3.0": float(K), "k as text": str(K)}
AGREES = ("absent", "the pair's k")


@pytest.mark.parametrize("in_row", list(DECISIONS))
@pytest.mark.parametrize("in_pair", list(DECISIONS))
@pytest.mark.parametrize("method", ["checkpoint_branch", "replay_branch"])
def test_a_branchs_after_decision_stated_by_either_copy_is_the_pairs_k(method, in_pair, in_row):
    original, branch, full = lk.recorded()
    branch = {**branch, "method": method}
    row = with_field(branch, "after_decision", DECISIONS[in_row])
    mine = with_field(branch, "after_decision", DECISIONS[in_pair])
    pair = adm.pair(original, mine, full)
    assert pair["k"] == K
    got, raised = analysed([original, row, full], [pair])
    ck = Checks(f"after_decision, {method}: pair {in_pair}, row {in_row}")
    if in_pair in AGREES and in_row in AGREES:
        ck.eq("nothing is raised", raised, None)
        ck.eq("the effect", got, [(1, 1, 0)])
    else:
        ck.eq("no effect", got, None)
        ck.true("a ValueError naming the pair's original, the branch and `after_decision`",
                named(raised, "w1", "branch", "after_decision"), said(raised))
    ck.done(2)


@pytest.mark.parametrize("stated", list(DECISIONS))
def test_a_direct_call_checks_the_after_decision_its_pair_copy_states(stated):
    """`intervention_effects` has only the pair's copies: a stated decision that is not the pair's k is an
    explicit contradiction there too; an absent one is taken as before."""
    original, branch, full = lk.recorded()
    pair = adm.pair(original, with_field(branch, "after_decision", DECISIONS[stated]), full)
    groups, raised = attempt(lambda: analysis.intervention_effects([pair], ti.cr, "adverse"))
    ck = Checks(f"direct, after_decision {stated}")
    if stated in AGREES:
        ck.eq("the effect", (raised, applied(groups)), (None, [(1, 1, 0)]))
    else:
        ck.true("refused by name", groups is None and named(raised, "w1", "branch", "after_decision"), said(raised))
    ck.done(1)


# ---- before any outcome is read -----------------------------------------------------------------------------------------

def counting_outcomes(monkeypatch):
    real, calls = ti.cr.outcome, []

    def outcome(state, pid):
        calls.append(pid)
        return real(state, pid)
    monkeypatch.setattr(ti.cr, "outcome", outcome)
    return calls


CONTRADICTIONS = {
    "the branch row's parent": lambda o, b, f: ([o, with_field(b, "parent", "w2"), f],
                                                adm.pair(o, with_field(b, "parent", ABSENT), f)),
    "the rerun row's compares_to": lambda o, b, f: ([o, b, with_field(f, "compares_to", "w2/k3-do1")],
                                                    adm.pair(o, b, with_field(f, "compares_to", ABSENT))),
    "the branch row's after_decision": lambda o, b, f: ([o, with_field(b, "after_decision", K + 1), f],
                                                        adm.pair(o, with_field(b, "after_decision", ABSENT), f)),
    "the pair copy's after_decision": lambda o, b, f: ([o, b, f], adm.pair(o, with_field(b, "after_decision", K + 1), f)),
}


@pytest.mark.parametrize("what", list(CONTRADICTIONS))
def test_a_contradicted_link_is_refused_before_any_outcome_is_read(what, monkeypatch):
    rows, pair = CONTRADICTIONS[what](*lk.recorded())
    calls = counting_outcomes(monkeypatch)
    got, raised = analysed(rows, [pair])
    ck = Checks(f"before outcomes: {what}")
    ck.true("refused by name", got is None and named(raised, "w1"), said(raised))
    ck.eq("no outcome was read", len(calls), 0)
    ck.done(2)


def test_a_valid_call_does_read_outcomes(monkeypatch):
    """The control of the counter: with consistent records outcomes are read."""
    original, branch, full = lk.recorded()
    calls = counting_outcomes(monkeypatch)
    got, raised = analysed([original, branch, full], [adm.pair(original, branch, full)])
    assert raised is None and got == [(1, 1, 0)] and len(calls) > 0, (said(raised), len(calls))


# ---- kept ---------------------------------------------------------------------------------------------------------------------

def test_a_failed_branch_is_counted_and_not_examined_for_its_links():
    """Failure accounting as before: a branch that did not complete supplies no effect and is not examined -
    in the pair's copy and in its supplied row."""
    original, branch, full = lk.recorded()
    lost = {"ok": False, "steps": [], "id": branch["id"], "method": "checkpoint_branch",
            "config": copy.deepcopy(branch["config"]), "parent": "w2", "after_decision": K + 1}
    lost_full = {"ok": False, "steps": [], "id": full["id"], "method": "full_rerun", "compares_to": "w2/k3-do1"}
    got, raised = analysed([original, copy.deepcopy(lost), copy.deepcopy(lost_full)], [adm.pair(original, lost, lost_full)])
    assert raised is None and got == [(1, 0, 1)], said(raised)


def test_a_direct_call_with_silent_copies_is_taken_as_before():
    original, branch, full = lk.recorded()
    silent_branch = {k: v for k, v in branch.items() if k not in ("parent", "after_decision")}
    silent_full = {k: v for k, v in full.items() if k != "compares_to"}
    groups, raised = attempt(lambda: analysis.intervention_effects([adm.pair(original, silent_branch, silent_full)],
                                                                    ti.cr, "adverse"))
    assert raised is None and applied(groups) == [(1, 1, 0)], said(raised)
