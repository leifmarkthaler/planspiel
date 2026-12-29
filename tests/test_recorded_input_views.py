"""One view of the input, and records that are malformed in a stable way.

Third supplement to tests/test_recorded_input_admission.py.

- **One view.** What is admitted is what is used. An input whose iteration gives different rows each time it is
  read - here a subclass of list that gives valid rows on the first read and rows of another producer on every
  later one - is read once: the result is that of the first view, or the call is refused by name; it is never
  computed from rows that were not admitted. The same for the pairs of an intervention.
- **A complete record has its last state.** A complete row whose last step has no state, and a complete original
  or branch of a pair without it, are refused by name - not by a KeyError or a TypeError where the state is
  read. Earlier records keep a state only in their last step: the steps before it need none.
- **A complete row has its steps.** No `steps` entry is refused by name also when a start producer is supplied for
  the row: a world that took no step says so with an empty list.

No attempt is made to validate arbitrary nested objects; these are the stable malformations a record can have.
Constructed in memory; no world is run through a service.
"""
import copy

import pytest

import test_interventions as ti
import test_recorded_input_admission as adm
from planspiel import analysis, identity, stats
from spread_reference import Checks

HERE, V054, ENGINE = adm.HERE, adm.V054, adm.ENGINE
attempt, said, applied = adm.attempt, adm.said, adm.applied


class Shifting(list):
    """A list whose first iteration gives its own items and every later one gives `later`."""

    def __init__(self, first, later):
        super().__init__(first)
        self.later, self.reads = list(later), 0

    def __iter__(self):
        self.reads += 1
        return super().__iter__() if self.reads == 1 else iter(self.later)


def refused(raised):
    return isinstance(raised, (identity.ProducerRefused, ValueError))


def named(raised, *names):
    return isinstance(raised, ValueError) and all(n in str(raised) for n in names)


# ---- one view -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", list(adm.ROW_CALLS))
def test_rows_that_change_between_reads_are_used_as_first_read(name):
    """First read: A and B of the current producer. Later reads: the same worlds with B from another producer
    and other values. The result is the first view's, or a named refusal."""
    valid = adm.two_agents()
    later = ([adm.world("A", s, [1.0, 2.0 + s]) for s in range(4)]
             + [adm.world("B", s, [5.0, 0.0 + s], producer=V054) for s in range(4)])
    call = adm.ROW_CALLS[name]
    if name == "stats.bounds":                           # its 0/1 values prepared here, so that the call itself
        valid, later = adm.as_flags(valid), adm.as_flags(later)      # receives the shifting input unread
        call = lambda rows: stats.bounds(rows, ENGINE, "A", "B", "y")                               # noqa: E731
    want, _ = attempt(lambda: call(list(valid)))
    got, raised = attempt(lambda: call(Shifting(valid, later)))
    ck = Checks(f"shifting rows, {name}")
    ck.true("the first view's result, or a refusal by name", (raised is None and got == want) or refused(raised),
            said(raised) if raised is not None else got)
    ck.done(1)


def test_rows_that_change_between_reads_through_analyse():
    original, branch, full = adm.members()
    other = adm.with_producer(adm.other_world(), V054)
    want, _ = attempt(lambda: analysis.analyse(adm.Plan(), [original], [adm.pair(original, branch, full)], ti.cr, []))
    got, raised = attempt(lambda: analysis.analyse(adm.Plan(), Shifting([original], [original, other]),
                                                   [adm.pair(original, branch, full)], ti.cr, []))
    ck = Checks("shifting rows, analyse")
    ck.true("the first view's result, or a refusal by name", (raised is None and got == want) or refused(raised),
            said(raised) if raised is not None else got)
    ck.done(1)


@pytest.mark.parametrize("route", ["intervention_effects", "analyse"])
def test_pairs_that_change_between_reads_are_used_as_first_read(route):
    """First read: a valid pair. Later reads: the same pair with a branch of another producer."""
    original, branch, full = adm.members()
    first = [adm.pair(original, branch, full)]
    later = [adm.pair(original, adm.with_producer(branch, V054), full)]
    if route == "analyse":
        call = lambda pairs: (analysis.analyse(adm.Plan(), [original], pairs, ti.cr, []) or {}).get("interventions")  # noqa: E731
    else:
        call = lambda pairs: analysis.intervention_effects(pairs, ti.cr, "adverse")                                   # noqa: E731
    want, _ = attempt(lambda: call(first))
    got, raised = attempt(lambda: call(Shifting(first, later)))
    ck = Checks(f"shifting pairs, {route}")
    ck.eq("the valid pair alone gives its effect", applied(want), [(1, 1, 0)])
    ck.true("the first view's result, or a refusal by name", (raised is None and got == want) or refused(raised),
            said(raised) if raised is not None else got)
    ck.done(2)


def test_a_plain_list_and_a_tuple_are_read_as_they_are():
    rows = adm.two_agents()
    want = stats.paired(rows, ENGINE, "A", "B", "y")
    ck = Checks("ordinary containers")
    ck.eq("a tuple of rows", attempt(lambda: stats.paired(tuple(rows), ENGINE, "A", "B", "y")), (want, None))
    ck.eq("the caller's list is not changed", rows == adm.two_agents(), True)
    ck.done(2)


# ---- the last state of a complete record --------------------------------------------------------------------------------

LAST_STATE = {
    "no state in the last step": lambda r: {**r, "steps": [{"record": r["steps"][-1]["record"]}]},
    "a last state of None": lambda r: {**r, "steps": [{"record": r["steps"][-1]["record"], "state": None}]},
}
ROW_ENTRIES = ["stats.paired", "stats.compare", "stats.denominators", "analysis.outcomes"]


@pytest.mark.parametrize("how", list(LAST_STATE))
@pytest.mark.parametrize("name", ROW_ENTRIES)
def test_a_complete_row_without_its_last_state_is_refused_by_name(name, how):
    rows = adm.two_agents()
    rows[5] = LAST_STATE[how](rows[5])                    # B-1
    got, raised = attempt(lambda: adm.ROW_CALLS[name](rows))
    ck = Checks(f"{name}, {how}")
    ck.eq("no result", got, None)
    ck.true("a ValueError naming the row and `state` - not a KeyError or TypeError", named(raised, "B-1", "state"),
            said(raised))
    ck.done(2)


def test_states_before_the_last_step_are_not_required():
    """Earlier records and constructed ones keep only the last state: read as before."""
    rows = []
    for r in adm.two_agents():
        last = r["steps"][-1]
        rows.append({**r, "steps": [{"record": copy.deepcopy(last["record"]), "state": None},
                                    {"record": copy.deepcopy(last["record"])}, last]})
    got, raised = attempt(lambda: stats.paired(rows, ENGINE, "A", "B", "y"))
    assert raised is None and got["difference"] == 1.0 and got["seeds"] == 4, said(raised)


@pytest.mark.parametrize("role", ["original", "branch"])
@pytest.mark.parametrize("how", list(LAST_STATE))
def test_a_complete_original_or_branch_without_its_last_state_is_refused_by_name(role, how):
    m = dict(zip(("original", "branch", "full"), adm.members()))
    last = m[role]["steps"][-1]
    m[role] = {**m[role], "steps": m[role]["steps"][:-1] + [
        {"record": last["record"]} if how.startswith("no state") else {"record": last["record"], "state": None}]}
    groups, raised = attempt(lambda: analysis.intervention_effects([adm.pair(m["original"], m["branch"], m["full"])],
                                                                    ti.cr, "adverse"))
    ck = Checks(f"pair {role}, {how}")
    ck.eq("no effect", groups, None)
    ck.true("a ValueError naming the pair's original, the role and `state`", named(raised, "w1", role, "state"),
            said(raised))
    ck.done(2)


def test_a_full_rerun_without_its_last_state_is_read_for_what_it_supplies():
    """The full rerun supplies its decision record at k + 1, not a final state: an earlier record without one is
    taken as before."""
    original, branch, full = adm.members()
    full = {**full, "steps": [{"record": s["record"], "state": None} for s in full["steps"]]}
    groups, raised = attempt(lambda: analysis.intervention_effects([adm.pair(original, branch, full)], ti.cr, "adverse"))
    assert raised is None and applied(groups) == [(1, 1, 0)] and groups[0]["rerun"]["applied"] == 1, said(raised)


# ---- the steps of a complete row ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ROW_ENTRIES)
def test_no_steps_entry_is_refused_also_with_a_start_producer(name):
    rows = adm.two_agents()
    rows[5] = {k: v for k, v in rows[5].items() if k != "steps"}        # B-1: its start is there, no steps entry
    ck = Checks(f"{name}, no steps entry")
    for label, kw in (("without starts", {}), ("with its start producer", {"starts": {"B-1": copy.deepcopy(HERE)}})):
        got, raised = attempt(lambda: adm.ROW_CALLS[name](rows, **kw))
        ck.true(f"{label}: refused by name at B-1 - a ValueError, not a KeyError",
                got is None and named(raised, "B-1", "steps"), said(raised))
    ck.done(2)


def test_an_empty_list_of_steps_with_its_start_producer_is_a_world_without_steps():
    rows, starts = adm.stepless()
    got, raised = attempt(lambda: stats.paired(rows, ENGINE, "A", "B", "y", starts=starts))
    assert raised is None and got is not None, said(raised)
