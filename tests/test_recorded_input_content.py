"""What "the same record" means for a pair, where the start producers are looked up, and how often rows are admitted.

Supplement to tests/test_recorded_input_admission.py, after the clarification of the input contract:

- Through `analysis.analyse` a pair's original is matched to a supplied row by its id and must then be the same
  record by the content the analysis reads: id, method, ok, agent, config, start and steps - compared by typed
  content. A deep copy with another order of keys is the same record; a boolean is not a number; a volatile
  field outside the records (a timing) need not match; an equal id or an equal stored digest proves nothing. A
  complete copy of a row that is supplied as failed, or the reverse, is refused; two failures are a failed pair
  without an effect. A reference to an id that two supplied rows carry is ambiguous and refused. A branch or a
  full rerun that is also among the rows may not differ from that row.
- Every guarded function takes the start producers as the keyword `starts`: only the ids in use are looked up,
  None is absence, and a summary row stays refused whatever is supplied. `intervention_effects` takes it too.
- One public call admits its rows once, and what it computes from is what it admitted: an input that can be
  read only once is neither read twice nor silently dropped.

Constructed in memory; no world is run through a service. Not claimed: anything about which producers are
readable or compatible.
"""
import copy
import inspect

import pytest

import test_interventions as ti
import test_recorded_input_admission as adm
from planspiel import analysis, identity, stats
from spread_reference import Checks

HERE, V054, ENGINE = adm.HERE, adm.V054, adm.ENGINE
attempt, said, refused_by_name, applied = adm.attempt, adm.said, adm.refused_by_name, adm.applied


def trio():
    """An admitted original with its branch and full rerun, ids and methods as the runner records them."""
    original, branch, full = adm.members()
    branch = {**branch, "id": "w1>do1@3", "method": "checkpoint_branch", "agent": "treat_none",
              "config": copy.deepcopy(original["config"])}
    full = {**full, "id": "w1>do1@3/full", "method": "full_rerun", "agent": "treat_none",
            "config": copy.deepcopy(original["config"])}
    return original, branch, full


def analysed(rows, pairs, starts=None):
    return attempt(lambda: analysis.analyse(adm.Plan(), rows, pairs, ti.cr, [], starts))


def reordered(o):
    """The same content with every mapping's keys in the opposite order."""
    if isinstance(o, dict):
        return {k: reordered(o[k]) for k in reversed(list(o))}
    if isinstance(o, list):
        return [reordered(v) for v in o]
    return o


def _alter_first_leaf(o):
    """Change one value in place, wherever the structure holds its first boolean or number: (True if changed)."""
    items = o.items() if isinstance(o, dict) else enumerate(o) if isinstance(o, list) else ()
    for k, v in list(items):
        if isinstance(v, bool):
            o[k] = not v
            return True
        if isinstance(v, (int, float)):
            o[k] = v + 1
            return True
        if isinstance(v, (dict, list)) and _alter_first_leaf(v):
            return True
    return False


def last_state_changed(row):
    """A copy whose final state has one value altered - whatever the scenario keeps there."""
    out = copy.deepcopy(row)
    assert _alter_first_leaf(out["steps"][-1]["state"]), "the final state holds no boolean or number to alter"
    assert out["steps"][-1]["state"] != row["steps"][-1]["state"]
    return out


# ---- the same record: accepted ------------------------------------------------------------------------------------------

def test_the_same_record_in_other_clothes_is_the_same_record():
    original, branch, full = trio()
    ck = Checks("same record")
    for label, copy_of in (("the very object", original),
                           ("a deep copy", copy.deepcopy(original)),
                           ("a deep copy with every mapping in the opposite key order", reordered(original)),
                           ("a copy with another timing", {**copy.deepcopy(original), "wall_s": 123.456}),
                           ("a copy with other run ids and statuses", {**copy.deepcopy(original), "runs": ["r9"],
                                                                      "statuses": ["completed"]})):
        found, raised = analysed([original], [adm.pair(copy_of, branch, full)])
        ck.eq(label, (raised, applied((found or {}).get("interventions"))), (None, [(1, 1, 0)]))
    ck.done(5)


# ---- the same id, another record: refused ------------------------------------------------------------------------------

def variants(original):
    o = copy.deepcopy
    with_hash = {**o(original), "final_hash": "sha256:" + "a" * 64}
    return {
        "a value in the final state": last_state_changed(original),
        "the final state, with the stored digest left as it was": {**last_state_changed(with_hash)},
        "another agent": {**o(original), "agent": "treat_all"},
        "another world configuration": {**o(original), "config": {**original["config"], "patients": 7}},
        "a configuration value of another type (6.0 for 6)": {**o(original), "config": {**original["config"],
                                                                                         "patients": 6.0}},
        "ok as the number 1": {**o(original), "ok": 1},
        "another method": {**o(original), "method": "full_rerun"},
        "one step fewer": {**o(original), "steps": o(original["steps"][:-2]) + o(original["steps"][-1:])},
        "a step record's applied actions": _record_changed(original, "applied_actions"),
        "a step record's producer platform": _producer_field_changed(original),
        "a start state beside the same steps": {**o(original), "start": {"changed": True}},
    }


def _record_changed(original, field):
    out = copy.deepcopy(original)
    out["steps"][0]["record"][field] = {"changed": True}
    return out


def _producer_field_changed(original):
    out = copy.deepcopy(original)
    out["steps"][0]["record"]["engine"] = {**out["steps"][0]["record"]["engine"], "platform": "another machine"}
    return out


VARIANTS = ["a value in the final state", "the final state, with the stored digest left as it was",
            "another agent", "another world configuration", "a configuration value of another type (6.0 for 6)",
            "ok as the number 1", "another method", "one step fewer", "a step record's applied actions",
            "a step record's producer platform", "a start state beside the same steps"]


@pytest.mark.parametrize("what", VARIANTS)
def test_the_same_id_with_another_record_is_refused(what):
    original, branch, full = trio()
    other = variants(original)[what]
    assert other["id"] == original["id"]
    found, raised = analysed([original], [adm.pair(other, branch, full)])
    ck = Checks(what)
    ck.eq("no result", found, None)
    ck.true("refused by name: a ValueError naming the pair's original",
            isinstance(raised, ValueError) and original["id"] in str(raised), said(raised))
    ck.done(2)


def test_a_stored_digest_does_not_stand_for_the_content():
    """Both carry the same `final_hash`; the states differ. And the reverse: equal content under different stored
    digests is the same record - the digest is not what is compared."""
    original, branch, full = trio()
    supplied = {**original, "final_hash": "sha256:" + "a" * 64}
    ck = Checks("digest")
    found, raised = analysed([supplied], [adm.pair(last_state_changed(supplied), branch, full)])
    ck.true("equal digest, other state: refused", found is None and isinstance(raised, ValueError)
            and supplied["id"] in str(raised), said(raised))
    found, raised = analysed([supplied], [adm.pair({**copy.deepcopy(original), "final_hash": "sha256:" + "b" * 64},
                                                    branch, full)])
    ck.eq("other digest, equal content: the same record", (raised, applied((found or {}).get("interventions"))),
          (None, [(1, 1, 0)]))
    ck.done(2)


def test_success_and_failure_must_agree():
    original, branch, full = trio()
    failed = {**original, "ok": False, "steps": []}
    lost = {"ok": False, "steps": []}
    ck = Checks("ok")
    found, raised = analysed([failed], [adm.pair(copy.deepcopy(failed), lost, lost)])
    ck.eq("two failures: a failed pair, no effect", (raised, applied((found or {}).get("interventions"))),
          (None, [(1, 0, 1)]))
    found, raised = analysed([failed], [adm.pair(original, branch, full)])
    ck.true("supplied as failed, the pair's copy complete: refused", found is None and isinstance(raised, ValueError)
            and original["id"] in str(raised), said(raised))
    found, raised = analysed([original], [adm.pair(failed, branch, full)])
    ck.true("supplied as complete, the pair's copy failed: refused", found is None and isinstance(raised, ValueError)
            and original["id"] in str(raised), said(raised))
    ck.done(3)


def test_an_ambiguous_reference_is_refused():
    original, branch, full = trio()
    twin = copy.deepcopy(original)
    other = adm.other_world()
    ck = Checks("ambiguous")
    for label, rows in (("two equal rows under one id", [original, twin]),
                        ("two different rows under one id", [original, {**other, "id": original["id"]}])):
        found, raised = analysed(rows, [adm.pair(original, branch, full)])
        ck.true(f"{label}: refused by name", found is None and isinstance(raised, ValueError)
                and original["id"] in str(raised), said(raised))
    ck.done(2)


def test_a_branch_or_full_rerun_among_the_rows_may_not_differ_from_the_pairs():
    original, branch, full = trio()
    ck = Checks("members among the rows")
    found, raised = analysed([original, branch, full], [adm.pair(original, branch, full)])
    ck.eq("all three among the rows, the same records: the effect", (raised, applied((found or {}).get("interventions"))),
          (None, [(1, 1, 0)]))
    found, raised = analysed([original], [adm.pair(original, branch, full)])
    ck.eq("the original alone among the rows: the effect", (raised, applied((found or {}).get("interventions"))),
          (None, [(1, 1, 0)]))
    for role, member in (("branch", branch), ("full", full)):
        changed = last_state_changed(member)
        rows = [original, branch, full]
        p = adm.pair(original, changed if role == "branch" else branch, changed if role == "full" else full)
        found, raised = analysed(rows, [p])
        ck.true(f"the pair's {role} differs from the row of its id: refused by name",
                found is None and isinstance(raised, ValueError) and member["id"] in str(raised), said(raised))
    found, raised = analysed([original, {**full, "id": branch["id"]}], [adm.pair(original, branch, full)])
    ck.true("another record under the branch's id among the rows: refused", found is None
            and isinstance(raised, ValueError) and branch["id"] in str(raised), said(raised))
    ck.done(5)


def test_a_row_that_is_not_an_original_is_admitted_too():
    """A complete branch or full rerun among the rows, of another producer: no statistic selects it, and it is
    checked all the same."""
    original, branch, full = trio()
    foreign = adm.with_producer(full, V054)
    rows = adm.two_agents() + [{**foreign, "agent": "A"}]
    ck = Checks("other methods")
    for name in ("stats.paired", "stats.compare", "analysis.outcomes"):
        got, raised = attempt(lambda: adm.ROW_CALLS[name](rows))
        ck.true(f"{name}: refused by name at the rerun's row", got is None and refused_by_name(raised, full["id"]),
                said(raised))
    ck.done(3)


# ---- the start producers ----------------------------------------------------------------------------------------------

def test_intervention_effects_takes_the_start_producers_too():
    params = inspect.signature(analysis.intervention_effects).parameters
    ck = Checks("signature")
    ck.eq("the first three stay", list(params)[:3], ["pairs", "engine", "primary"])
    ck.true("`starts`, keyword-only, None by default", "starts" in params
            and params["starts"].kind is inspect.Parameter.KEYWORD_ONLY and params["starts"].default is None,
            list(params))
    ck.done(2)


@pytest.mark.parametrize("name", list(adm.ROW_CALLS))
def test_only_the_ids_in_use_are_looked_up_and_none_is_absence(name):
    rows, starts = adm.stepless()
    ck = Checks(f"starts, {name}")
    extra = {**starts, "not-a-row": {"version": "nonsense"}, "another": None, 17: "not even a mapping"}
    got, raised = attempt(lambda: adm.ROW_CALLS[name](rows, starts=extra))
    ck.eq("entries for ids that are not rows are not read", (raised, got is not None), (None, True))
    none = {**starts, "B-2": None}
    got, raised = attempt(lambda: adm.ROW_CALLS[name](rows, starts=none))
    ck.true("None for a row in use is absence: refused, naming it", got is None and refused_by_name(raised, "B-2"),
            said(raised))
    with_steps = adm.two_agents()
    got, raised = attempt(lambda: adm.ROW_CALLS[name](with_steps, starts={"B-2": None, "A-0": None}))
    ck.eq("None beside steps: read by the steps", (raised, got is not None), (None, True))
    ck.done(3)


def test_a_start_state_is_not_a_start_producer():
    """A row without steps whose `start` is there, with its state given where the producer belongs: refused."""
    rows, starts = adm.stepless()
    wrong = {**starts, "B-2": copy.deepcopy(rows[6]["start"])}
    got, raised = attempt(lambda: stats.paired(rows, ENGINE, "A", "B", "y", starts=wrong))
    assert got is None and refused_by_name(raised, "B-2"), said(raised)


# ---- admitted once, and used as admitted ---------------------------------------------------------------------------------

def counting(monkeypatch):
    """Every call of the producer comparison, with the number of identities it was given."""
    real, calls = identity.homogeneous, []

    def homogeneous(identities, what):
        identities = list(identities)
        calls.append(len(identities))
        return real(identities, what)
    monkeypatch.setattr(identity, "homogeneous", homogeneous)
    return calls


ONCE = {
    "stats.paired": lambda: adm.ROW_CALLS["stats.paired"](adm.two_agents()),
    "stats.pairs": lambda: adm.ROW_CALLS["stats.pairs"](adm.two_agents()),
    "stats.bounds": lambda: adm.ROW_CALLS["stats.bounds"](adm.two_agents()),
    "stats.denominators": lambda: adm.ROW_CALLS["stats.denominators"](adm.two_agents()),
    "stats.operating_conditions": lambda: adm.ROW_CALLS["stats.operating_conditions"](adm.two_agents()),
    "stats.compare": lambda: adm.ROW_CALLS["stats.compare"](adm.two_agents()),
    "stats.compare_axis": lambda: stats.compare_axis(adm.by_level(), ENGINE, adm.AXIS),
    "analysis.outcomes": lambda: adm.ROW_CALLS["analysis.outcomes"](adm.two_agents()),
    "analysis.outcomes_with_settings": lambda: adm.ROW_CALLS["analysis.outcomes_with_settings"](adm.two_agents()),
    "analysis.intervention_effects": lambda: analysis.intervention_effects([adm.pair(*adm.members())], ti.cr, "adverse"),
}


@pytest.mark.parametrize("name", list(ONCE))
def test_one_public_call_admits_once(name, monkeypatch):
    calls = counting(monkeypatch)
    got, raised = attempt(ONCE[name])
    ck = Checks(f"once, {name}")
    ck.eq("a result", (raised, got is not None), (None, True))
    ck.eq("the producers were compared once", len(calls), 1)
    ck.true("over every complete record supplied", len(calls) == 1 and calls[0] >= (3 if "intervention" in name else 8),
            calls)
    ck.done(3)


def test_analyse_admits_rows_and_pair_members_together_once(monkeypatch):
    original, branch, full = trio()
    steps = sum(len(m["steps"]) for m in (original, branch, full))
    calls = counting(monkeypatch)
    found, raised = analysed([original], [adm.pair(original, branch, full)])
    ck = Checks("once, analyse")
    ck.eq("the effect", (raised, applied((found or {}).get("interventions"))), (None, [(1, 1, 0)]))
    ck.eq("one comparison", len(calls), 1)
    ck.eq("over the steps of the original, the branch and the full rerun together", calls[:1], [steps])
    ck.done(3)


@pytest.mark.parametrize("name", list(adm.ROW_CALLS))
def test_rows_that_can_be_read_only_once_are_not_dropped(name):
    """Rows given as a generator: the same result as for the list, or the named refusal - never a result
    computed from fewer rows than were given."""
    want, _ = attempt(lambda: adm.ROW_CALLS[name](adm.two_agents()))
    got, raised = attempt(lambda: adm.ROW_CALLS[name](r for r in adm.two_agents()))
    ck = Checks(f"one-shot, {name}")
    ck.true("the list's result, or a named refusal",
            (raised is None and got == want) or isinstance(raised, identity.ProducerRefused),
            said(raised) if raised else got)
    ck.done(1)
