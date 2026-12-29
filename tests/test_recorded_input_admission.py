"""Recorded rows are admitted on every public call that takes them - not only by `analysis.analyse`.

The comparison and table functions (`stats.paired`, `pairs`, `bounds`, `denominators`, `operating_conditions`,
`compare`, `compare_axis`; `analysis.outcomes`, `outcomes_with_settings`, `intervention_effects`, `analyse`) read
recorded worlds. Each of them takes rows of one readable, homogeneous producer or nothing: every complete row
that is supplied is checked - also one outside the contrast that was asked for - before anything is paired,
counted or computed, by the rule `analysis.producer_intake` already applies. A world without steps needs its
recorded start producer, given by the keyword `starts` ({row id: producer}); a summary row (no steps, no start)
is never evidence. A refusal is `identity.ProducerRefused` and names the row. Rows that are not complete are
not data: they are counted as attempted, as before, and are not read.

A pair of an intervention is admitted with all its members: the original, the branch and the full rerun, each
complete member with the same producer; a member that failed and left no record still counts as failed.
Through `analyse` a pair's original must be one of the admitted rows - the same record, not merely the same id.

Arithmetic on numbers and clusters (`estimate`, `clusters_of`, `percentile_interval`, `bounds_from_values`, ...)
takes no rows and is not concerned.

The rows here are constructed in memory with a real producer identity in their step records; no world is run
through a service. What is not claimed: any change of the producer rules themselves (which identities are
readable or compatible), of a saved format, or of what a valid call returns.
"""
import copy
import inspect

import pytest

import spread_reference as ref
import test_interventions as ti
from planspiel import analysis, identity, stats
from spread_reference import Checks

HERE = identity.engine_identity()
V054 = {"version": "0.5.4", "fingerprint_schema": 2, "horizon_contract": 2,
        "simulation_digest": "sha256:04d645e63940d74899bbf421c5dd276f2c81842b1a8626e9c66edc8eb278a280",
        "source_digest": "sha256:67b84e56aee8cfffd88703d5d7e76312bf28224c4f540db56b53ab12b54151e7"}
ABSENT = object()                                         # a step record without any producer


def world(agent, seed, values, producer=HERE, ok=True, steps=True, start=True, level=None):
    """One recorded original world: its final state in its one step, the step's record naming its producer."""
    state = {"patients": {f"p{i}": {"y": v} for i, v in enumerate(values)}}
    record = {"decision": 1} if producer is ABSENT else {"decision": 1, "engine": copy.deepcopy(producer)}
    row = {"id": f"{agent}-{seed}" + (f"-{level}" if level else ""), "method": "original", "agent": agent, "ok": ok,
           "config": {"seed": seed, **({"level": level} if level else {})},
           "steps": [{"state": state, "record": record}] if steps else []}
    if start:
        row["start"] = state
    return row


def two_agents(producer_b=HERE, **kw):
    """A and B over four seeds; B's worlds carry `producer_b`."""
    return ([world("A", s, [1.0, 2.0 + s]) for s in range(4)]
            + [world("B", s, [0.0, 1.0 + s], producer=producer_b, **kw) for s in range(4)])


ENGINE = ref.engine("grade")


def _flag_state(state):
    return {**state, "patients": {pid: {**p, "y": float(p["y"] >= 2.0)} for pid, p in state["patients"].items()}}


def _flag_row(r):
    out = dict(r)
    if isinstance(out.get("start"), dict):
        out["start"] = _flag_state(out["start"])
    if out.get("steps"):
        out["steps"] = [{**s, "state": _flag_state(s["state"])} for s in out["steps"]]
    return out


def as_flags(rows):
    """The same rows with every value as 0.0 or 1.0 - `stats.bounds` is for a 0/1 measure. A list stays a list,
    anything else stays something that can be read once."""
    return [_flag_row(r) for r in rows] if isinstance(rows, list) else (_flag_row(r) for r in rows)

ROW_CALLS = {
    "stats.paired": lambda rows, **kw: stats.paired(rows, ENGINE, "A", "B", "y", **kw),
    "stats.pairs": lambda rows, **kw: stats.pairs(rows, ENGINE, "A", "B", "y", **kw),
    "stats.bounds": lambda rows, **kw: stats.bounds(as_flags(rows), ENGINE, "A", "B", "y", **kw),
    "stats.denominators": lambda rows, **kw: stats.denominators(rows, ENGINE, "A", "B", **kw),
    "stats.operating_conditions": lambda rows, **kw: stats.operating_conditions(rows, ENGINE, "y", ["A", "B"], **kw),
    "stats.compare": lambda rows, **kw: stats.compare(rows, ENGINE, {"primary": "y"}, ["A", "B"], **kw),
    "analysis.outcomes": lambda rows, **kw: analysis.outcomes(rows, ENGINE, **kw),
    "analysis.outcomes_with_settings": lambda rows, **kw: analysis.outcomes_with_settings(rows, ENGINE, **kw),
}
ROW_FUNCTIONS = {"stats.paired": stats.paired, "stats.pairs": stats.pairs, "stats.bounds": stats.bounds,
                 "stats.denominators": stats.denominators, "stats.operating_conditions": stats.operating_conditions,
                 "stats.compare": stats.compare, "stats.compare_axis": stats.compare_axis,
                 "analysis.outcomes": analysis.outcomes,
                 "analysis.outcomes_with_settings": analysis.outcomes_with_settings}


def attempt(fn):
    """(result, exception): whatever is raised is returned, with its type intact."""
    try:
        return fn(), None
    except Exception as e:                               # noqa: BLE001 - the kind of error is what is examined
        return None, e


def refused_by_name(raised, *names):
    """The intended refusal: identity.ProducerRefused, naming every given location - not a KeyError or TypeError
    that happens to stop the call."""
    return isinstance(raised, identity.ProducerRefused) and all(n in str(raised) for n in names)


def said(raised):
    return f"{type(raised).__name__}: {raised}" if raised is not None else "nothing raised"


# ---- positive controls: valid rows give what they gave ---------------------------------------------------------------

@pytest.mark.parametrize("name", list(ROW_CALLS))
def test_rows_of_one_producer_are_read_as_before(name):
    got, raised = attempt(lambda: ROW_CALLS[name](two_agents()))
    ck = Checks(f"valid, {name}")
    ck.eq("nothing is raised", raised, None)
    ck.true("a result is returned", got is not None, got)
    ck.done(2)


def test_the_numbers_of_a_valid_comparison():
    """Four seeds, two subjects each: A minus B is 1.0 for every subject."""
    rows = two_agents()
    c = stats.paired(rows, ENGINE, "A", "B", "y")
    ck = Checks("numbers")
    ck.eq("the difference", c["difference"], 1.0)
    ck.eq("seeds and subjects", (c["seeds"], c["n"]), (4, 8))
    ck.eq("the matched subjects", len(stats.pairs(rows, ENGINE, "A", "B", "y")), 8)
    ck.eq("the denominators", stats.denominators(rows, ENGINE, "A", "B")["matched_worlds"], 4)
    ck.eq("the table", [(t["agent"], t["mean"]) for t in analysis.outcomes(rows, ENGINE)], [("A", 2.25), ("B", 1.25)])
    ck.done(5)


@pytest.mark.parametrize("name", list(ROW_CALLS))
def test_one_verified_earlier_release_throughout_is_read(name):
    """Homogeneous history stays analysable: every row from the same verified release."""
    rows = [world(a, s, [1.0 + (a == "A"), 2.0 + s], producer=V054) for a in ("A", "B") for s in range(4)]
    got, raised = attempt(lambda: ROW_CALLS[name](rows))
    assert raised is None and got is not None, said(raised)


def test_rows_that_are_not_complete_are_counted_and_not_read():
    """A failed world left no producer record: it is attempted, lost, and no reason to refuse the others."""
    rows = two_agents() + [world("A", 9, [], producer=ABSENT, ok=False, steps=False, start=False),
                           {"id": "B-9", "method": "original", "agent": "B", "ok": False, "config": {"seed": 9},
                            "steps": [{"record": {"decision": 1}}]}]
    den, raised = attempt(lambda: stats.denominators(rows, ENGINE, "A", "B"))
    ck = Checks("failed rows")
    ck.eq("nothing is raised", raised, None)
    ck.eq("attempted and complete", (den or {}).get("worlds"), {"A": {"attempted": 5, "complete": 4},
                                                              "B": {"attempted": 5, "complete": 4}})
    ck.eq("lost worlds", (den or {}).get("lost_worlds"), 1)
    c, raised = attempt(lambda: stats.paired(rows, ENGINE, "A", "B", "y"))
    ck.eq("the comparison of the complete worlds", (raised, (c or {}).get("difference"), (c or {}).get("seeds")),
          (None, 1.0, 4))
    ck.done(4)


def test_arithmetic_on_numbers_and_clusters_takes_no_rows():
    ck = Checks("numbers only")
    ck.eq("estimate", stats.estimate([(2.0, 2), (4.0, 2)], "patient_weighted"), 1.5)
    ck.eq("clusters", stats.clusters_of({0: [1.0, 2.0], 1: [3.0]}), [(3.0, 2), (3.0, 1)])
    ck.eq("bounds from values", stats.bounds_from_values({"a": 1.0, "b": None}, {"a": 0.0, "b": 0.0})["subjects"], 2)
    ck.done(3)


# ---- refusals: every complete row, before anything is computed ----------------------------------------------------------

DAMAGE = {
    "another producer (a verified release beside the current one)": dict(V054),
    "no producer in the record": ABSENT,
    "a protocol that is not an integer": {**HERE, "sampling_protocol": True},
    "an unknown protocol": {**HERE, "sampling_protocol": 3},
    "another simulation": {**HERE, "simulation_digest": "sha256:" + "5" * 64},
}


@pytest.mark.parametrize("damage", list(DAMAGE))
@pytest.mark.parametrize("name", list(ROW_CALLS))
def test_a_second_producer_among_the_compared_rows_is_refused(name, damage):
    got, raised = attempt(lambda: ROW_CALLS[name](two_agents(DAMAGE[damage])))
    ck = Checks(f"{name}, {damage}")
    ck.eq("no result", got, None)
    ck.true("refused by name, at a row of B", refused_by_name(raised, "B-"), said(raised))
    ck.done(2)


@pytest.mark.parametrize("position", ["first", "last"])
@pytest.mark.parametrize("name", list(ROW_CALLS))
def test_a_row_outside_the_contrast_is_checked_too(name, position):
    """A complete world of a third agent, of another producer - not part of A against B - first or last."""
    stranger = world("C", 0, [5.0, 5.0], producer=V054)
    rows = [stranger] + two_agents() if position == "first" else two_agents() + [stranger]
    got, raised = attempt(lambda: ROW_CALLS[name](rows))
    ck = Checks(f"{name}, stranger {position}")
    ck.eq("no result", got, None)
    ck.true("refused by name", refused_by_name(raised), said(raised))
    ck.true("the refusal names a row", raised is not None and ("C-0" in str(raised) or "A-" in str(raised)
                                                               or "B-" in str(raised)), said(raised))
    ck.done(3)


MALFORMED = {
    "a step without a record": lambda r: {**r, "steps": [{"state": r["steps"][0]["state"]}]},
    "a record that is not a mapping": lambda r: {**r, "steps": [{"state": r["steps"][0]["state"], "record": "lost"}]},
    "a step that is not a mapping": lambda r: {**r, "steps": ["lost"]},
    "steps that are not a list": lambda r: {**r, "steps": {"0": r["steps"][0]}},
    "no steps entry": lambda r: {k: v for k, v in r.items() if k != "steps"},
    "a producer that is not a mapping": lambda r: {**r, "steps": [{"state": r["steps"][0]["state"],
                                                                 "record": {"decision": 1, "engine": "0.5.5"}}]},
}


@pytest.mark.parametrize("how", list(MALFORMED))
@pytest.mark.parametrize("name", ["stats.paired", "stats.compare", "stats.denominators", "analysis.outcomes"])
def test_a_malformed_complete_row_is_refused_by_name_not_by_accident(name, how):
    rows = two_agents()
    rows[5] = MALFORMED[how](rows[5])                     # B-1
    got, raised = attempt(lambda: ROW_CALLS[name](rows))
    ck = Checks(f"{name}, {how}")
    ck.eq("no result", got, None)
    ck.true("the named refusal, at B-1 - not a KeyError, TypeError or AttributeError",
            refused_by_name(raised, "B-1"), said(raised))
    ck.done(2)


# ---- worlds without steps: the recorded start -------------------------------------------------------------------------

def stepless():
    rows = [world(a, s, [1.0 + (a == "A"), 2.0 + s], steps=False) for a in ("A", "B") for s in range(4)]
    return rows, {r["id"]: copy.deepcopy(HERE) for r in rows}


@pytest.mark.parametrize("name", list(ROW_FUNCTIONS))
def test_the_start_producers_are_a_keyword(name):
    params = inspect.signature(ROW_FUNCTIONS[name]).parameters
    ck = Checks(f"signature {name}")
    ck.true("`starts` is a parameter", "starts" in params, list(params))
    ck.true("keyword-only, None by default", "starts" in params and params["starts"].kind is inspect.Parameter.KEYWORD_ONLY
            and params["starts"].default is None, params.get("starts"))
    ck.done(2)


def test_analyse_keeps_its_arguments():
    params = list(inspect.signature(analysis.analyse).parameters)
    assert params[:6] == ["exp", "rows", "pairs", "engine", "checks", "starts"], params


@pytest.mark.parametrize("name", list(ROW_CALLS))
def test_worlds_without_steps_need_their_recorded_start(name):
    rows, starts = stepless()
    ck = Checks(f"stepless, {name}")
    got, raised = attempt(lambda: ROW_CALLS[name](rows))
    ck.eq("without starts: no result", got, None)
    ck.true("without starts: refused by name, naming a row", refused_by_name(raised, "A-0"), said(raised))
    got, raised = attempt(lambda: ROW_CALLS[name](rows, starts=starts))
    ck.eq("with starts: nothing is raised", raised, None)
    ck.true("with starts: a result", got is not None, got)
    partial = {k: v for k, v in starts.items() if k != "B-2"}
    got, raised = attempt(lambda: ROW_CALLS[name](rows, starts=partial))
    ck.true("one start missing: refused, naming that row", got is None and refused_by_name(raised, "B-2"), said(raised))
    other = {**starts, "B-2": dict(V054)}
    got, raised = attempt(lambda: ROW_CALLS[name](rows, starts=other))
    ck.true("one start of another producer: refused", got is None and refused_by_name(raised), said(raised))
    ck.done(6)


@pytest.mark.parametrize("name", ["stats.paired", "stats.compare", "analysis.outcomes"])
def test_a_summary_row_is_never_evidence(name):
    """No steps and no start - what a saved runs.jsonl line holds: refused, with or without a start producer."""
    rows = two_agents()
    rows[5] = {k: v for k, v in rows[5].items() if k not in ("start",)} | {"steps": []}
    ck = Checks(f"summary, {name}")
    for label, kw in (("without starts", {}), ("with a start producer", {"starts": {"B-1": copy.deepcopy(HERE)}})):
        got, raised = attempt(lambda: ROW_CALLS[name](rows, **kw))
        ck.true(f"{label}: refused by name at B-1", got is None and refused_by_name(raised, "B-1"), said(raised))
    ck.done(2)


def test_a_supplied_start_is_compared_with_the_steps(monkeypatch):
    rows = two_agents()
    ck = Checks("start beside steps")
    got, raised = attempt(lambda: stats.paired(rows, ENGINE, "A", "B", "y", starts={"B-1": copy.deepcopy(HERE)}))
    ck.eq("the same producer: read", (raised, (got or {}).get("difference")), (None, 1.0))
    got, raised = attempt(lambda: stats.paired(rows, ENGINE, "A", "B", "y", starts={"B-1": dict(V054)}))
    ck.true("another producer at the start: refused by name", got is None and refused_by_name(raised, "B-1"), said(raised))
    ck.done(2)


# ---- conditions instead of agents ---------------------------------------------------------------------------------------

def by_level(producer_high=HERE, steps=True):
    return ([world("none", s, [0.0, 1.0 + s], level="low", steps=steps) for s in range(4)]
            + [world("none", s, [1.0, 2.0 + s], producer=producer_high, level="high", steps=steps) for s in range(4)])


AXIS = {"primary": "y", "compare": {"axis": "level", "reference": "low"}}


def test_a_comparison_by_world_axis_admits_its_rows():
    ck = Checks("axis")
    got, raised = attempt(lambda: stats.compare_axis(by_level(), ENGINE, AXIS))
    ck.eq("one producer: read", (raised, got is not None), (None, True))
    got, raised = attempt(lambda: stats.compare_axis(by_level(dict(V054)), ENGINE, AXIS))
    ck.true("two producers: refused by name", got is None and refused_by_name(raised, "none-"), said(raised))
    rows = by_level(steps=False)
    got, raised = attempt(lambda: stats.compare_axis(rows, ENGINE, AXIS))
    ck.true("no steps, no starts: refused by name", got is None and refused_by_name(raised, "none-"), said(raised))
    starts = {r["id"]: copy.deepcopy(HERE) for r in rows}
    got, raised = attempt(lambda: stats.compare_axis(rows, ENGINE, AXIS, starts=starts))
    ck.eq("no steps, with their starts: read", (raised, got is not None), (None, True))
    ck.done(4)


# ---- interventions: every member of a pair ------------------------------------------------------------------------------

def members():
    """An original, its checkpoint branch with one replaced decision, and a full rerun - real records of the
    packaged causal reference, as the existing intervention tests build them."""
    o = ti.original_row()
    final, records = ti.run_spec(ti.cr, ti.cr.initial_state(1, patients=6), 'treat_none!3={"treat":true}')
    branch = {"ok": True, "steps": [{"record": r, "state": None} for r in records[:-1]]
              + [{"record": records[-1], "state": final}]}
    original = {**o, "method": "original", "config": {"seed": 1, "patients": 6},
                "steps": o["steps"][:-1] + [{"record": o["steps"][-1]["record"], "state": o["final"]}]}
    return original, branch, copy.deepcopy(branch)


def with_producer(member, producer):
    out = copy.deepcopy(member)
    for s in out["steps"]:
        if producer is ABSENT:
            s["record"].pop("engine", None)
        else:
            s["record"]["engine"] = copy.deepcopy(producer)
    return out


def pair(original, branch, full):
    return {"intervention": True, "original": original, "branch": branch, "full": full, "k": 3,
            "action": {"treat": True}, "decider": None}


def applied(groups):
    return [(g["worlds"], g["applied"], g["failed"]) for g in groups or []]


def test_a_pair_of_one_producer_gives_its_effect_as_before():
    original, branch, full = members()
    groups, raised = attempt(lambda: analysis.intervention_effects([pair(original, branch, full)], ti.cr, "adverse"))
    ck = Checks("valid pair")
    ck.eq("nothing is raised", raised, None)
    ck.eq("one world, applied", applied(groups), [(1, 1, 0)])
    ck.eq("the full rerun is reported", (groups or [{}])[0].get("rerun", {}).get("applied"), 1)
    release = [with_producer(m, V054) for m in (original, branch, full)]
    groups, raised = attempt(lambda: analysis.intervention_effects([pair(*release)], ti.cr, "adverse"))
    ck.eq("one verified earlier release throughout: read", (raised, applied(groups)), (None, [(1, 1, 0)]))
    ck.done(4)


PAIR_DAMAGE = {k: DAMAGE[k] for k in ("another producer (a verified release beside the current one)",
                                      "no producer in the record", "a protocol that is not an integer")}


@pytest.mark.parametrize("damage", list(PAIR_DAMAGE))
@pytest.mark.parametrize("role", ["original", "branch", "full"])
def test_a_member_of_another_producer_refuses_the_pair(role, damage):
    """Each member on its own: the original, the branch, and the full rerun, whose status is reported too."""
    m = dict(zip(("original", "branch", "full"), members()))
    m[role] = with_producer(m[role], PAIR_DAMAGE[damage])
    groups, raised = attempt(lambda: analysis.intervention_effects([pair(m["original"], m["branch"], m["full"])],
                                                                    ti.cr, "adverse"))
    ck = Checks(f"{role}, {damage}")
    ck.eq("no effect", groups, None)
    ck.true("refused by name, naming the pair's original and the role", refused_by_name(raised, "w1", role), said(raised))
    ck.done(2)


def test_a_member_that_failed_without_a_record_still_counts():
    original, branch, full = members()
    ck = Checks("failed members")
    for label, p, want in (("the branch failed", pair(original, {"ok": False, "steps": []}, {"ok": False, "steps": []}),
                            [(1, 0, 1)]),
                           ("the original failed", pair({**original, "ok": False, "steps": []}, branch, full), [(1, 0, 1)]),
                           ("no full rerun", {k: v for k, v in pair(original, branch, full).items() if k != "full"},
                            [(1, 1, 0)]),
                           ("the full rerun failed", pair(original, branch, {"ok": False, "steps": []}), [(1, 1, 0)])):
        groups, raised = attempt(lambda: analysis.intervention_effects([p], ti.cr, "adverse"))
        ck.eq(label, (raised, applied(groups)), (None, want))
    ck.done(4)


# ---- analyse: a pair belongs to an admitted original ------------------------------------------------------------------

class Plan:
    """What `analysis.analyse` reads of an experiment: one agent, no fixed analysis, no preview."""
    agents, analysis, preview = ["treat_none"], None, False

    def axis_mode(self):
        return False


def analysed(rows, pairs):
    return attempt(lambda: analysis.analyse(Plan(), rows, pairs, ti.cr, []))


def test_analyse_gives_the_effect_of_a_pair_of_an_admitted_original():
    original, branch, full = members()
    found, raised = analysed([original], [pair(original, branch, full)])
    ck = Checks("analyse, valid")
    ck.eq("nothing is raised", raised, None)
    ck.eq("the effect", applied((found or {}).get("interventions")), [(1, 1, 0)])
    equal_copy = copy.deepcopy(original)
    found, raised = analysed([original], [pair(equal_copy, branch, full)])
    ck.eq("an equal copy of the admitted original is that original", (raised, applied((found or {}).get("interventions"))),
          (None, [(1, 1, 0)]))
    failed = {**original, "ok": False, "steps": []}
    found, raised = analysed([failed], [pair(failed, {"ok": False, "steps": []}, {"ok": False, "steps": []})])
    ck.eq("a failed original and its pair: counted as failed", (raised, applied((found or {}).get("interventions"))),
          (None, [(1, 0, 1)]))
    ck.done(4)


def other_world():
    """Another complete original of the same producer: seed 2."""
    o = ti.original_row(seed=2)
    return {**o, "method": "original", "config": {"seed": 2, "patients": 6},
            "steps": o["steps"][:-1] + [{"record": o["steps"][-1]["record"], "state": o["final"]}]}


def test_analyse_refuses_a_pair_without_its_admitted_original():
    """An effect needs the original it belongs to among the admitted rows - the same record. A pair of an
    unrelated world, a pair whose original only shares the id, and pairs beside no row at all give no effect."""
    original, branch, full = members()
    stranger = other_world()
    same_id_other_content = {**stranger, "id": original["id"], "config": original["config"]}
    ck = Checks("analyse, orphans")
    for label, rows, pairs in (
            ("the original is not among the rows", [stranger], [pair(original, branch, full)]),
            ("only the id matches", [original], [pair(same_id_other_content, branch, full)]),
            ("no rows at all", [], [pair(original, branch, full)]),
            ("only failed rows", [{**stranger, "ok": False, "steps": []}], [pair(original, branch, full)])):
        found, raised = analysed(rows, pairs)
        ck.eq(f"{label}: no result", found, None)
        ck.true(f"{label}: refused by name, naming the pair's original",
                isinstance(raised, ValueError) and original["id"] in str(raised), said(raised))
    mixed = with_producer(branch, V054)
    found, raised = analysed([original], [pair(original, mixed, full)])
    ck.true("a branch of another producer beside admitted rows: refused by name",
            found is None and refused_by_name(raised, "w1", "branch"), said(raised))
    ck.done(9)
