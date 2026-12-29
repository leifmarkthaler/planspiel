"""The experiment runner's control flow (experiment.Runner, branch_jobs,
evaluate) against a stand-in for Gleitzeit that runs the kernel: a run holds
at most max_moments decision moments, like a Gleitzeit loop. The real thing
is exercised by the live CI job and tests/live/."""

import asyncio
import itertools

import pytest

from planspiel import core
from planspiel.experiment import Experiment, Runner, branch_jobs, check, evaluate, prefix_reused
from planspiel.scenarios import resolve
from planspiel.scenarios import illness_x as engine

_ids = itertools.count(1)


class FakeRun:
    def __init__(self, status, results, tasks=None):
        self.workflow_id = f"wf-{next(_ids)}"
        self.status, self.results = status, results
        self.tasks = tasks if tasks is not None else {n: {"task_id": f"{self.workflow_id}-{n}", "status": "completed"}
                                                      for n in results}

    @property
    def ok(self):
        return self.status in ("completed", "completed_with_skips", "completed_with_warnings")


def simulate(start, agent, max_moments, first="admit", stall=False):
    """A run: up to max_moments decision moments from `start`."""
    from planspiel.identity import engine_identity            # the start records its producer (0.5.5, S5)
    from forced_provenance import annotate
    # what a real run records (0.5.5): the scenario beside every state, decision provenance and decision results
    results, state = {first: {"state": start, "engine": engine_identity(), "scenario": "illness_x"}}, start
    for i in range(1, max_moments + 1):
        if state["done"] or stall:
            break
        obs = engine.observations(state)
        n = state["decisions"] + 1
        actions = {p: resolve(engine, agent, n)(o) for p, o in obs.items()}
        state, _, record = core.step(state, actions, engine)
        annotate(record, agent if isinstance(agent, str) else None, actions, engine)
        results[f"due#{i}"] = __import__("forced_provenance").due_list(record)   # the due list, as due records it
        for j, actor in enumerate(record["decided"]):
            results[f"decide#{i}[{j}]"] = {"actor": actor, "action": record["proposed_actions"][actor]}
        results[f"advance#{i}"] = {"state": state, "record": record, "done": state["done"],
                                   "scenario": "illness_x"}
    return FakeRun("completed" if state["done"] or stall else "completed_with_warnings", results)


class FakeRunner(Runner):
    """Runner with Gleitzeit replaced: encounter / encounter_from run the kernel; every run's results kept as the
    service holds them (a continuation's lineage with its source), read back and verified for checkpoint branches."""

    def __init__(self, exp, stall_continuations=False, fail_continuations=False):
        super().__init__(exp)
        self.stall, self.fail, self.submitted, self.store = stall_continuations, fail_continuations, [], {}

    async def _submit(self, fn, *args, **kwargs):          # kwargs: keys - the bounds K was computed with
        self.submitted.append(fn)
        if fn is self.encounter:
            seed, agent, *_, max_moments, scenario, world = args
            run = simulate(engine.initial_state(seed, **world), agent, max_moments)
        else:
            state, agent, branch_of, after, cp_hash, kind, *_, max_moments, scenario = args
            if self.fail:
                return FakeRun("failed", {}), 0.01
            run = simulate(state, agent, max_moments, first="resume", stall=self.stall)
            run.results["lineage"] = {"kind": kind, "branch_of": branch_of, "after_decision": after,
                                      "checkpoint_hash": cp_hash, "source": kwargs.get("source")}
            run.results["resume"]["origin"] = cp_hash                  # as resume records it
        self.store[run.workflow_id] = run.results
        return run, 0.01

    async def _sources(self, run_ids):
        return [(rid, self.store[rid]) for rid in run_ids]

    async def _seals(self, run_ids):
        return {rid: {"verified": True} for rid in run_ids}


def experiment(**extra):
    return Experiment.model_validate({"name": "t", "seeds": [4], "agents": ["scan_now"], **extra})


def config(exp):
    (cfg,) = exp.world_configs()
    return cfg


def world_moments(seed, agent):
    final, records = core.run(engine.initial_state(seed), resolve(engine, agent, 1), engine)
    return final, records


def test_a_world_longer_than_a_run_is_continued():
    final, records = world_moments(4, "scan_now")
    assert len(records) >= 4                                   # needs several runs at max_moments 2
    exp = experiment(max_moments=2)
    r = FakeRunner(exp)
    row = asyncio.run(r.world(config(exp), "scan_now"))
    assert row["ok"] and row["incomplete"] is None and len(row["runs"]) > 1
    assert row["final_hash"] == core.digest(final) and row["moments"] == len(records)


def test_a_full_rerun_is_continued_like_the_original():
    """The audit's P0: full_rerun used to record the first run only - a world
    longer than one run was compared truncated."""
    exp = experiment(max_moments=2)
    r = FakeRunner(exp)
    original = asyncio.run(r.world(config(exp), "scan_now"))
    full = asyncio.run(r.full_rerun(original, 1, "scan_now"))
    assert full["ok"] and len(full["runs"]) > 1
    assert full["final_hash"] == original["final_hash"] and full["moments"] == original["moments"]


def test_a_continuation_that_makes_no_progress_stops_the_world():
    exp = experiment(max_moments=2)
    r = FakeRunner(exp, stall_continuations=True)
    row = asyncio.run(r.world(config(exp), "scan_now"))
    # the one completeness check's verdict (planspiel.trajectory, 0.5.5) - the same as run_world's
    assert not row["ok"] and "took the world on by no decision" in row["incomplete"]
    assert len(row["runs"]) == 2                               # no endless loop


def test_a_failed_continuation_makes_the_world_incomplete():
    exp = experiment(max_moments=2)
    r = FakeRunner(exp, fail_continuations=True)
    row = asyncio.run(r.world(config(exp), "scan_now"))
    assert not row["ok"] and "failed" in row["incomplete"]


def test_continuations_are_bounded():
    exp = experiment(max_moments=1, max_runs=2)
    r = FakeRunner(exp)
    row = asyncio.run(r.world(config(exp), "scan_now"))
    assert not row["ok"] and len(row["runs"]) == 2 and "max_runs" in row["incomplete"]


def test_completed_with_warnings_alone_is_not_a_complete_world():
    """Gleitzeit's Run.ok includes completed_with_warnings (the loop hit its
    limit) - the world is complete only when it ended."""
    run = simulate(engine.initial_state(4), "scan_now", 1)
    assert run.ok and run.status == "completed_with_warnings"
    r = FakeRunner(experiment(max_moments=1))
    row = r._record("x", {"seed": 4}, "scan_now", "original", [run], run.results["admit"]["state"],
                    r._steps(run), 0.1)
    assert not row["ok"] and row["incomplete"] == "the world did not end"


# ---------------------------------------------------------------- the prefix Gleitzeit reused

def _replay(original_row, k, reuse):
    tasks = {f"advance#{i}": {"reused_from": reuse(i)} for i in range(1, original_row["moments"] + 1)}
    return FakeRun("completed", {}, tasks)


def test_exactly_the_originals_decisions_must_be_reused():
    exp = experiment()
    r = FakeRunner(exp)
    o = asyncio.run(r.world(config(exp), "scan_now"))
    wid, ids = o["runs"][0], o["advance_tasks"]
    good = _replay(o, 2, lambda i: f"{wid}/{ids[f'advance#{i}']}" if i <= 2 else None)
    assert prefix_reused(good, wid, ids, 2)
    # as many reused tasks, but not decisions 1..k of this original
    shifted = _replay(o, 2, lambda i: f"{wid}/{ids[f'advance#{i}']}" if i in (2, 3) else None)
    assert not prefix_reused(shifted, wid, ids, 2)
    elsewhere = _replay(o, 2, lambda i: f"wf-other/{ids[f'advance#{i}']}" if i <= 2 else None)
    assert not prefix_reused(elsewhere, wid, ids, 2)


# ---------------------------------------------------------------- jobs and checks

def _row(id_, agent="scan_now", ok=True, moments=10, first=10, final="h", method="original", **extra):
    return {"id": id_, "agent": agent, "ok": ok, "moments": moments, "first_run_moments": first,
            "final_hash": final, "method": method, "incomplete": None if ok else "the world did not end",
            "steps": [], "start": None, "statuses": [], "runs": [], **extra}


def test_depths_that_land_on_one_moment_are_one_branch_with_both_depths():
    b = experiment(branching={"of_agents": ["scan_now"], "depths": [0.2, 0.25, 0.8],
                              "alternatives": ["no_scan"]}).branching
    jobs = branch_jobs([_row("w", moments=10, first=4)], b)
    ks = {(j["k"], j["alt"]): j["depths"] for j in jobs}
    # 0.2 and 0.25 -> 2; 0.8 -> 8: the global cut (checkpoint branches, 0.5.5) - before, clipped to the first run (4)
    assert ks[(2, "scan_now")] == [0.2, 0.25] and ks[(8, "no_scan")] == [0.8]
    assert len(jobs) == 4


def test_an_incomplete_original_is_not_branched():
    b = experiment(branching={"of_agents": ["scan_now"]}).branching
    assert branch_jobs([_row("w", ok=False)], b) == []


def test_a_check_without_cases_is_not_executed():
    assert check("x", [])["status"] == "not executed"
    assert check("x", [None])["status"] == "passed" and check("x", ["bad"])["status"] == "failed"


def test_requested_branches_with_no_complete_world_are_not_executed():
    ev = evaluate([], [], engine, True, {}, {})
    e2 = [c for c in ev["checks"] if c["check"].startswith("E2")]
    # the call does not say which kinds of branch were requested: every branch check applies, and none ran
    assert e2 and all(c["status"] == "not executed" for c in e2)
    without = [c for c in evaluate([], [], engine, False, {}, {})["checks"] if c["check"].startswith("E2")]
    assert without and all(c["status"] == "not applicable" and "no branches" in c["reason"] for c in without)


def test_an_incomplete_full_rerun_fails_the_comparison_with_its_reason():
    o = _row("w")
    br = _row("w/k2-no_scan", agent="no_scan", method="checkpoint_branch", final="b", fresh_suffix=True,
              inherited_moments=2,
              executed_moments=8, executed_agent_calls=8, agent_calls=10, wall_s=0.0, recorded_bytes=1)
    full = _row("w/full-k2-no_scan", agent="scan_now>no_scan@2", method="full_rerun", final="b", ok=False,
                agent_calls=0, wall_s=0.0, recorded_bytes=1)
    pairs = [{"original": o, "branch": br, "full": full, "k": 2, "alt": "no_scan", "depths": [0.2]}]
    ev = evaluate([], pairs, engine, True, {}, {})
    same = next(c for c in ev["checks"] if c["check"].startswith("E2 checkpoint branch = fresh"))
    assert same["status"] == "failed" and "full_rerun w/full-k2-no_scan: the world did not end" in same["failures"][0]
    eff = ev["efficiency"][0]
    assert eff["n"] == 0 and eff["incomplete"] == 1 and eff["branch_over_full"]["wall_s"] is None


def test_zero_denominators_give_no_ratio():
    """A pair whose evidence holds (a real checkpoint pair, the packaged task functions behind the stand-in), its
    rerun's wall time and agent calls zero: no ratio for those, the moments' ratio as measured."""
    import sys as _sys
    _sys.path.insert(0, __import__("os").path.dirname(__file__))
    from service_stand_in import ServiceRunner, experiment as _exp
    from planspiel.experiment import branch_jobs as _jobs
    e = _exp(scenario="causal_reference", agents=["treat_none"], seeds=[0], worlds={"patients": [3]}, max_moments=1,
             max_runs=16, branching={"of_agents": ["treat_none"], "depths": [0.5], "alternatives": []})
    runner = ServiceRunner(e)
    (cfg,) = e.world_configs()
    o = asyncio.run(runner.world(cfg, "treat_none"))
    (j,) = _jobs([o], e.branching, [])
    br, full = asyncio.run(runner.pair(j))
    full = {**full, "agent_calls": 0, "wall_s": 0.0}
    good = {"verified": True, "graph": {"verified": True}, "evidence": {"status": "verified"}}
    verified = {rid: good for row in (o, br, full) for rid in row["runs"]}
    ev = evaluate([], [{**j, "branch": br, "full": full}], runner.engine, True, {o["id"]: None}, verified)
    r = ev["efficiency"][0]["branch_over_full"]
    assert ev["efficiency"][0]["n"] == 1
    assert r["wall_s"] is None and r["agent_calls"] is None and r["moments"] == round(1 / 3, 4)

def test_an_unverified_run_fails_e6_and_the_report_says_so():
    from planspiel.experiment import markdown
    from planspiel.branch import classify
    ok = classify({"verified": True, "evidence": {"verified": True}}, False)
    bad = classify({"verified": True, "evidence": {"verified": False, "changed": ["advance#2"]}}, False)
    ev = evaluate([], [], engine, False, {}, {"wf-1": ok, "wf-2": bad})
    e6 = next(c for c in ev["checks"] if c["check"].startswith("E6"))
    assert e6["status"] == "failed"
    summary = {"experiment": "t", "engine": {"commit": "c", "dirty": False, "gleitzeit": {"version": "v"}},
               "scenario": {"name": "s", "version": 1, "module": "m"}, "worlds": 0, "gleitzeit_runs": 2,
               "wall_total_s": 0, "checks": ev["checks"], "contention_events": 0, "outcomes": [],
               "efficiency": [], "runs": ["wf-1", "wf-2"], "unverified_runs": ["wf-2"]}
    text = markdown(summary)
    assert "1 NOT verified" in text and "each verified" not in text


def test_playback_refuses_a_broken_chain_and_another_engine():
    from planspiel.experiment import playback_check
    start = engine.initial_state(5)
    run = simulate(start, "scan_now", 50)
    steps = Runner._steps(run)
    row = {"id": "w", "start": start, "steps": steps, "final_hash": core.digest(steps[-1]["state"])}
    assert playback_check(row, engine) is None
    import copy
    other = copy.deepcopy(row)
    other["steps"][1]["record"]["previous_state_hash"] = "sha256:0"
    assert "does not start where" in playback_check(other, engine)
    other = copy.deepcopy(row)
    other["steps"][0]["record"]["engine"] = {**other["steps"][0]["record"]["engine"],
                                             "simulation_digest": "sha256:" + "0" * 64}
    assert "made by engine" in playback_check(other, engine)
    other = copy.deepcopy(row)
    other["steps"][0]["state"]["clock"] += 1
    assert "not the one its record names" in playback_check(other, engine)
    assert "no start state" in playback_check({**row, "start": None}, engine)


@pytest.mark.parametrize("bad,why", [
    ({"branching": {"of_agents": ["no_scan"]}}, "not among the experiment's agents"),
    ({"branching": {"of_agents": []}}, "at least 1"),
    ({"branching": {"of_agents": ["scan_now"], "depths": []}}, "at least 1"),
    ({"branching": {"of_agents": ["scan_now"], "depths": [0.2, 0.2]}}, "more than once"),
    ({"branching": {"of_agents": ["scan_now"], "alternatives": ["ollama:m"]}}, "scripted and a model"),
    ({"agents": ["ollama:a"], "branching": {"of_agents": ["ollama:a"], "alternatives": ["ollama:b"]}},
     "two models"),
    ({"seeds": []}, "empty list"),
    ({"seeds": [1, 1]}, "more than once"),
    ({"seeds": {"start": 5, "stop": 5}}, "must be above start"),
    ({"seeds": {"start": 5, "stop": 2}}, "must be above start"),
    ({"agents": ["scan_now", "scan_now"]}, "more than once"),
    ({"worlds": {"patients": [1, 1]}}, "more than once"),
])
def test_an_experiment_that_would_compare_nothing_or_the_wrong_thing_is_refused(bad, why):
    from pydantic import ValidationError
    with pytest.raises(ValidationError, match=why):
        Experiment.model_validate({"name": "x", "seeds": [1], "agents": ["scan_now"], **bad})


def test_world_ids_that_collide_are_refused(monkeypatch):
    import planspiel.experiment as ex
    from pydantic import ValidationError
    monkeypatch.setattr(ex, "world_id", lambda cfg, agent, axes: f"s{cfg['seed']}")
    with pytest.raises(ValidationError, match="world ids"):
        Experiment.model_validate({"name": "x", "seeds": [1], "agents": ["scan_now", "no_scan"]})


# ---------------------------------------------------------------- follow-up review (1e3da2e)

class RaisingRunner(FakeRunner):
    async def _submit(self, fn, *args, **kwargs):
        if args and args[0] == 5:                       # the world of seed 5: the API is gone
            raise ConnectionError("API unreachable")
        return await super()._submit(fn, *args, **kwargs)


def test_one_raising_world_does_not_end_the_experiment():
    from planspiel.experiment import world_id
    exp = Experiment.model_validate({"name": "t", "seeds": [4, 5], "agents": ["scan_now"]})
    r = RaisingRunner(exp)

    async def both():
        return await asyncio.gather(*(r.guarded(r.world(c, "scan_now"), world_id(c, "scan_now", engine.WORLD), c,
                                                "scan_now", "original") for c in exp.world_configs()))
    good, bad = asyncio.run(both())
    assert good["ok"] and not bad["ok"]
    assert bad["incomplete"] == "error: ConnectionError: API unreachable" and bad["id"].startswith("s5")
    ev = evaluate(r.rows, [], engine, False, {}, {})
    done = next(c for c in ev["checks"] if c["check"].startswith("runs completed"))
    assert done["n"] == 2 and done["passed"] == 1


def test_an_invariant_broken_on_the_way_is_found(monkeypatch):
    from planspiel.experiment import invariants_check
    start = engine.initial_state(5)
    steps = Runner._steps(simulate(start, "scan_now", 50))
    row = {"id": "w", "start": start, "steps": steps}
    assert invariants_check(row, engine) is None
    broken_at = steps[1]["state"]["clock"]
    monkeypatch.setattr(engine, "invariants_always", lambda s: ["double booking"] if s["clock"] == broken_at else [])
    assert invariants_check(row, engine) == f"w after decision {steps[1]['record']['decision']}: double booking"


def test_a_terminal_rule_is_checked_on_the_finished_world_only(monkeypatch):
    """invariants(final) is the contract's terminal rule: e.g. 'every patient
    has a disposition' - false on the way, true at the end."""
    from planspiel.experiment import invariants_check
    start = engine.initial_state(5)
    steps = Runner._steps(simulate(start, "scan_now", 50))
    row = {"id": "w", "start": start, "steps": steps}
    monkeypatch.setattr(engine, "invariants_always", lambda s: [])
    monkeypatch.setattr(engine, "invariants", lambda s: [] if s["done"] else ["no disposition yet"])
    assert invariants_check(row, engine) is None
    monkeypatch.setattr(engine, "invariants", lambda s: ["no disposition"])
    assert invariants_check(row, engine) == "w at the end: no disposition"


def test_outcome_intervals_resample_seeds_not_patients():
    """Ten patients of one seed are one world: the interval over seeds is wider
    than a patient-level Wilson interval that counts them as ten (30 of 60 at 95 %: 0.3774 to 0.6226, written
    out here - the package no longer computes one)."""
    from planspiel.experiment import seed_interval
    values = [(1.0 if s % 2 else 0.0, s) for s in range(6) for _ in range(10)]
    lo, hi = seed_interval(values)
    w_lo, w_hi = 0.3774, 0.6226
    assert hi - lo > 2 * (w_hi - w_lo)
    assert seed_interval([(1.0, 0)] * 10) is None              # one seed: no interval


class FailingLaterRunner(FakeRunner):
    """The first run succeeds; the second continuation raises."""
    async def _submit(self, fn, *args, **kwargs):
        if fn is self.encounter_from and sum(1 for f in self.submitted if f is self.encounter_from) >= 1:
            self.submitted.append(fn)
            raise TimeoutError("API timed out")
        return await super()._submit(fn, *args, **kwargs)


def test_an_error_after_successful_runs_keeps_them():
    exp = experiment(max_moments=2)
    r = FailingLaterRunner(exp)
    row = asyncio.run(r.guarded(r.world(config(exp), "scan_now"), "w", config(exp), "scan_now", "original"))
    assert not row["ok"] and row["incomplete"].startswith("error after decision 4 (continuation): TimeoutError")
    assert len(row["runs"]) == 2 and row["moments"] == 4 and row["start"] is not None
    from planspiel.experiment import playback_check
    assert playback_check(row, engine) is None                  # what was recorded is still checked


def test_model_agents_are_measured_not_checked_for_equality():
    from planspiel.experiment import deterministic
    assert deterministic("scan_now>no_scan@3") and deterministic({"a": "x", "b": "y>z@2"})
    assert not deterministic("ollama:m>ollama:m@3") and not deterministic({"a": "x", "b": "ollama:m"})
    o = _row("w")
    br = _row("b", method="checkpoint_branch", final="x", fresh_suffix=True, inherited_moments=2, executed_moments=3,
              executed_agent_calls=3, agent_calls=3, wall_s=1.0, recorded_bytes=1)
    full = _row("f", method="full_rerun", final="y", agent_calls=3, wall_s=1.0, recorded_bytes=1)
    pair = {"original": o, "branch": br, "full": full, "k": 2, "alt": "no_scan", "depths": [0.2]}
    ev = evaluate([], [{**pair, "deterministic": False}], engine, True, {}, {})
    (measured,) = [c for c in ev["checks"] if "fresh full run" in c["check"]]
    assert measured["status"] == "not applicable" and "measured, not checked" in measured["reason"]
    assert ev["model_agreement"] == {"pairs": 1, "complete": 1, "branch_equals_full_rerun": 0,
                                     "same_policy_equals_original": 0, "same_policy_pairs": 0}
    fresh = next(c for c in ev["checks"] if "started fresh" in c["check"])
    assert fresh["status"] == "failed"                        # a fresh-suffix check for every agent: these rows
    assert "not a fresh suffix" in fresh["failures"][0]       # have no steps, so no state after k to start from
    ev = evaluate([], [{**pair, "deterministic": True}], engine, True, {}, {})
    same = next(c for c in ev["checks"] if "fresh full run" in c["check"])
    assert same["status"] == "failed" and ev["model_agreement"] is None


def test_the_summary_names_the_engine_by_its_digest():
    from planspiel.experiment import markdown
    summary = {"experiment": "t", "engine": {"source_digest": "sha256:abc", "commit": None, "dirty": False,
                                             "gleitzeit": {"version": "v"}},
               "scenario": {"name": "s", "version": 1, "module": "m"}, "worlds": 0, "gleitzeit_runs": 0,
               "wall_total_s": 0, "checks": [], "contention_events": 0, "outcomes": [], "efficiency": [],
               "runs": [], "unverified_runs": []}
    assert "Engine sha256:abc - commit unknown (no git)" in markdown(summary)


def test_more_than_one_execution_environment_is_flagged():
    from planspiel.experiment import markdown
    base = {"experiment": "t", "engine": {"source_digest": "sha256:a", "commit": "c", "dirty": False,
                                          "gleitzeit": {"version": "v"}},
            "scenario": {"name": "s", "version": 1, "module": "m"}, "worlds": 0, "gleitzeit_runs": 0,
            "wall_total_s": 0, "checks": [], "contention_events": 0, "outcomes": [], "efficiency": [],
            "runs": [], "unverified_runs": []}
    assert "environments in the records: 1\n" in markdown({**base, "environments": ["e1"]})
    assert "MORE THAN ONE" in markdown({**base, "environments": ["e1", "e2"]})
