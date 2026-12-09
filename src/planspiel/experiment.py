#!/usr/bin/env python3
"""
Batch experiments in Gleitzeit - the runner for the pilot (P0.6).

    python -m planspiel.experiment experiments/pilot-smoke.yaml [--out DIR]

An experiment (YAML, checked by the pydantic model `Experiment` below):

    name: pilot-smoke
    scenario: spondylodiscitis           # a scenario of the package, or any importable module
    seeds: {start: 0, stop: 10}          # or a list: seeds: [3, 7, 11]
    worlds:                              # the scenario's WORLD axes; every combination is one world
      patients: [1, 2]                   # configuration; an axis left out takes its default
      spacing_min: [30, 0]               # 0: patients arrive together (they compete for the MRI)
      mri_units: [1, 2]
    agents: [mri_now, mri_12h, no_mri]   # the scenario's scripted policies or ollama:<model>;
                                         # each world x each agent = one original run
    branching:                           # optional, per original run of these agents
      of_agents: [mri_now]
      depths: [0.2, 0.5, 0.8]            # fraction of the original's decision moments
      alternatives: [no_mri]             # the original's own policy is added (convergence)
    concurrency: 8                       # Gleitzeit runs at once
    max_moments: 90                      # decision moments per run (see workflow.MAX_MOMENTS)

Every world runs as Gleitzeit runs (one per world, continued if its loop
reaches max_moments). The experiments:

  E1 exact playback        every run: the kernel re-executes its recorded actions
                           from its start state - every step's hash must match
  E2 branch vs. full rerun per original, depth k, alternative B: the branch is a Gleitzeit
                           replay of the original with the agent "A>B@k" - it must share
                           decisions 1..k with the original, Gleitzeit must have reused
                           them, and it must end where a fresh full run of "A>B@k" ends;
                           with B = A it must end in the original's state
  E3 isolation             the original's records and verified history are the
                           same before and after its branches
  E4 efficiency            per method (full rerun, replay branch, playback): wall
                           time, decision moments and agent calls actually run (a
                           replay's reused ones not counted), recorded bytes
  E5 invariants            every run: the scenario's invariants(final) hold (spondylo-
                           discitis: never more scans than scanners at a time, a
                           scanner's slots a full slot apart); how often patients
                           really competed for a resource
  E6 Gleitzeit verifies    every run: Gleitzeit's history against its seal (the
                           runs are Gleitzeit's records - archived, exportable as
                           PROV / RO-Crate by Gleitzeit)

The runner knows no clinic: world axes, outcome meanings and invariants come
from the scenario (WORLD, METRICS, invariants - scenarios/__init__.py); the
summary reports every METRICS field per agent, safety measures first.

Every expected agreement is 100 %; a discrepancy is a defect, not variance.
It refuses to run with uncommitted changes in the simulator (--allow-dirty for a
trial): a run can be replayed later only with the recorded commit.
Output (DIR, default experiments/out/<name>-<time>):
  experiment.yaml   the experiment as run, with the engine identity
  runs.jsonl        one line per Gleitzeit run (world, agent, method, hashes, timing)
  checks.json       E1-E5, each with n, passed, failures
  summary.md        the tables
"""
import argparse
import asyncio
import itertools
import json
import os
import sys
import time
from datetime import datetime, timezone
from types import ModuleType
from typing import Any, Dict, List, Optional, Union

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from . import core
from .identity import engine_identity
from . import stats
from .scenarios import DEFAULT, TYPES, contract, deciding, load, policies, subjects
from .stats import COMPARED


# ---------------------------------------------------------------- the experiment description

class SeedRange(BaseModel):
    start: int = 0
    stop: int


class Branching(BaseModel):
    of_agents: List[str]
    depths: List[float] = [0.2, 0.5, 0.8]
    alternatives: List[str] = []

    @field_validator("depths")
    @classmethod
    def _fractions(cls, v):
        if not all(0 < d < 1 for d in v):
            raise ValueError("depths are fractions between 0 and 1")
        return v


class Analysis(BaseModel):
    """Fixed before the run (stats.py): the primary outcome, the reference
    agent (first of `compare`), the minimal difference that matters."""
    primary: str
    compare: List[str] = []                    # reference first; default: the experiment's agents
    minimal_difference: Optional[float] = None
    alpha: float = Field(default=0.05, gt=0, lt=1)
    power: float = Field(default=0.8, gt=0, lt=1)


class Experiment(BaseModel):
    name: str
    scenario: str = DEFAULT
    seeds: Union[SeedRange, List[int]]
    worlds: Dict[str, List[Any]] = {}          # the scenario's WORLD axes -> values
    role: Optional[str] = None                 # the role whose agents are compared (default: the only one)
    agents: List[str] = Field(min_length=1)    # that role's agents - the experiment's alternatives
    cast: Dict[str, str] = {}                  # the other deciding roles: one fixed agent each
    branching: Optional[Branching] = None
    concurrency: int = Field(default=8, ge=1)
    max_moments: int = Field(default=90, ge=1)
    options: Optional[Dict] = None             # a model agent's sampling settings
    analysis: Optional[Analysis] = None

    @model_validator(mode="after")
    def _against_the_scenario(self):
        try:
            engine = load(self.scenario)
        except (ImportError, TypeError) as e:
            raise ValueError(f"scenario {self.scenario!r}: {e}")
        problems = contract(engine)
        if problems:
            raise ValueError(f"scenario {self.scenario!r} cannot run in batch experiments: {'; '.join(problems)}")
        for axis, values in self.worlds.items():
            if axis not in engine.WORLD:
                raise ValueError(f"world axis {axis!r} - scenario {self.scenario!r} has {sorted(engine.WORLD)}")
            kind = engine.WORLD[axis]["type"]
            wrong = [v for v in values if not isinstance(v, TYPES[kind]) or (kind != "bool" and isinstance(v, bool))]
            if not values or wrong:
                raise ValueError(f"world axis {axis!r}: values must be a non-empty list of {kind}, got {values}")
        if self.analysis:
            a = self.analysis
            m = engine.METRICS.get(a.primary)
            if m is None or m["kind"] not in COMPARED:
                raise ValueError(f"primary {a.primary!r}: one of {sorted(k for k, x in engine.METRICS.items() if x['kind'] in COMPARED)}")
            if [x for x in a.compare if x not in self.agents] or len(a.compare or self.agents) < 2:
                raise ValueError(f"analysis.compare: two or more of the experiment's agents {self.agents}")
        need = deciding(engine)
        if self.role is None:
            if len(need) > 1:
                raise ValueError(f"name the compared role - {need} decide in {self.scenario!r}")
            self.role = need[0]
        if self.role not in need:
            raise ValueError(f"role {self.role!r} - the deciding roles of {self.scenario!r} are {need}")
        others = [r for r in need if r != self.role]
        if sorted(self.cast) != sorted(others):
            raise ValueError(f"cast: one fixed agent for each other deciding role {others}, got {sorted(self.cast)}")

        def check(role, names):
            known = policies(engine, role)
            unknown = [a for a in names if not a.startswith("ollama:") and a not in known]
            if unknown:
                raise ValueError(f"unknown agents {unknown} for role {role!r} - scripted: {sorted(known)} "
                                 "or ollama:<model>")
        check(self.role, self.agents + (self.branching.alternatives if self.branching else []))
        for role, agent in self.cast.items():
            check(role, [agent])
        return self

    def cast_of(self, agent: str):
        """What a world runs with: the agent alone (one deciding role), or the
        cast with `agent` in the compared role."""
        if not self.cast:
            return agent
        return {**self.cast, self.role: agent}

    def engine(self) -> ModuleType:
        return load(self.scenario)

    def seed_list(self) -> List[int]:
        return list(self.seeds) if isinstance(self.seeds, list) else list(range(self.seeds.start, self.seeds.stop))

    def world_configs(self) -> List[Dict]:
        """{"seed": s, <axis>: value, ...} for every seed and combination of the
        axes' values (an axis not given: its default); combinations the
        scenario calls redundant are left out."""
        engine = self.engine()
        axes = list(engine.WORLD)
        values = [self.worlds.get(a, [engine.WORLD[a]["default"]]) for a in axes]
        redundant = getattr(engine, "redundant", lambda world: False)
        out = []
        for seed in self.seed_list():
            for combo in itertools.product(*values):
                world = dict(zip(axes, combo))
                if not redundant(world):
                    out.append({"seed": seed, **world})
        return out


def world_of(cfg: Dict) -> Dict:
    """initial_state's keyword arguments of a configuration."""
    return {k: v for k, v in cfg.items() if k != "seed"}


def world_id(cfg: Dict, agent: str, axes: Dict) -> str:
    """s<seed>-<short><value>-...-<agent>, e.g. s0-p1-sp30-u1-mri_now - unique per world in an experiment."""
    parts = [f"s{cfg['seed']}"] + [f"{spec.get('short', name)}{cfg[name]}" for name, spec in axes.items()]
    return "-".join(parts + [agent]).replace(":", "_").replace("/", "_")


# ---------------------------------------------------------------- running through Gleitzeit

class Runner:
    def __init__(self, exp: Experiment):
        from .branch import encounter_from, replay
        from .workflow import encounter
        self.exp, self.encounter, self.encounter_from, self.replay = exp, encounter, encounter_from, replay
        self.engine = exp.engine()
        self.gate = asyncio.Semaphore(exp.concurrency)
        self.rows: List[Dict] = []

    async def _submit(self, fn, *args):
        async with self.gate:
            t0 = time.perf_counter()
            run = await fn.run_async(*args, timeout=3600)
            return run, time.perf_counter() - t0

    @staticmethod
    def _steps(run) -> List[Dict]:
        results, out, i = run.results, [], 1
        while f"advance#{i}" in results:
            out.append(results[f"advance#{i}"])
            i += 1
        return out

    async def _follow(self, run, agent, wall):
        """A run and - while its world goes on past the run's loop limit - its
        continuation runs: (runs, steps, wall)."""
        e = self.exp
        runs, steps, walls = [run], self._steps(run), [wall]
        while run.ok and steps and not steps[-1]["done"]:
            state = steps[-1]["state"]
            run, wall = await self._submit(self.encounter_from, state, agent, run.workflow_id,
                                           state["decisions"], core.digest(state), "continuation", e.options,
                                           e.max_moments, e.scenario)
            runs.append(run)
            walls.append(wall)
            steps += self._steps(run)
        return runs, steps, sum(walls)

    async def world(self, cfg: Dict, agent: str) -> Dict:
        """An original world - one Gleitzeit run, continued while its loop
        reaches max_moments before the world ends."""
        e = self.exp
        run, wall = await self._submit(self.encounter, cfg["seed"], e.cast_of(agent), None, None, None, e.options,
                                       e.max_moments, e.scenario, world_of(cfg))
        start = run.results["admit"]["state"]
        runs, steps, wall = await self._follow(run, e.cast_of(agent), wall)
        row = self._record(world_id(cfg, agent, self.engine.WORLD), cfg, agent, "original", runs, start, steps, wall)
        row["first_run_moments"] = len(self._steps(runs[0]))
        return row

    async def branch(self, original: Dict, k: int, alt: str) -> Dict:
        """The counterfactual "original's agent up to k, then `alt`" as a Gleitzeit
        replay of the original's first run with that agent: decisions 1..k are
        reused (same input), from k+1 on it decides anew."""
        from .branch import reused, reused_calls
        e, cfg = self.exp, original["config"]
        spec = f"{original['agent']}>{alt}@{k}"
        definition = self.encounter.to_dict(cfg["seed"], e.cast_of(spec), None, None, None, e.options,
                                            e.max_moments, e.scenario, world_of(cfg))
        async with self.gate:
            t0 = time.perf_counter()
            run = await self.replay(original["runs"][0], definition)
            wall = time.perf_counter() - t0
        runs, steps, wall = await self._follow(run, e.cast_of(spec), wall)
        rec = self._record(f"{original['id']}/k{k}-{alt}", cfg, alt, "replay_branch", runs, original["start"],
                           steps, wall)
        rec.update(parent=original["id"], after_decision=k, replay_of=original["runs"][0],
                   reused_moments=reused(run, "advance"))
        rec["executed_moments"] = rec["moments"] - rec["reused_moments"]
        rec["executed_agent_calls"] = rec["agent_calls"] - reused_calls(run)
        return rec

    async def full_rerun(self, original: Dict, k: int, alt: str) -> Dict:
        """The same counterfactual from the start: the original's policy up to k, then `alt`."""
        e, cfg = self.exp, original["config"]
        spec = f"{original['agent']}>{alt}@{k}"
        run, wall = await self._submit(self.encounter, cfg["seed"], e.cast_of(spec), None, None, None, e.options,
                                       e.max_moments, e.scenario, world_of(cfg))
        rec = self._record(f"{original['id']}/full-k{k}-{alt}", cfg, spec, "full_rerun", [run],
                           run.results["admit"]["state"], self._steps(run), wall)
        rec.update(compares_to=f"{original['id']}/k{k}-{alt}")
        return rec

    def _record(self, wid, cfg, agent, method, runs, start, steps, wall) -> Dict:
        records = [s["record"] for s in steps]
        final = steps[-1]["state"] if steps else start
        row = {"id": wid, "config": cfg, "agent": agent, "method": method,
               "runs": [r.workflow_id for r in runs], "statuses": [r.status for r in runs],
               "ok": all(r.ok for r in runs) and bool(steps) and final["done"],
               "start_hash": core.digest(start), "final_hash": core.digest(final),
               "moments": len(records), "agent_calls": sum(len(r["decided"]) for r in records),
               "executed_moments": len(records),           # a replay: without those Gleitzeit reused
               "executed_agent_calls": sum(len(r["decided"]) for r in records),
               "recorded_bytes": len(core.canonical(records)) + sum(len(core.canonical(s["state"])) for s in steps),
               "wall_s": round(wall, 3),
               "start": start, "steps": steps}
        self.rows.append(row)
        return row


# ---------------------------------------------------------------- the checks

def playback_check(row: Dict, engine: ModuleType) -> Optional[str]:
    """E1 - None if the kernel reproduces every recorded step."""
    state, t0 = row["start"], time.perf_counter()
    for i, step in enumerate(row["steps"], 1):
        state, _, again = core.replay_step(state, step["record"], engine)
        if again["resulting_state_hash"] != step["record"]["resulting_state_hash"]:
            return f"{row['id']}: step {i} replays to another state"
    row["playback_s"] = round(time.perf_counter() - t0, 4)
    return None if core.digest(state) == row["final_hash"] else f"{row['id']}: final state differs"


def final_state(row: Dict) -> Dict:
    return row["steps"][-1]["state"] if row["steps"] else row["start"]


def invariants_check(row: Dict, engine: ModuleType) -> Optional[str]:
    """E5 - the scenario's invariants on the world's final state."""
    problems = getattr(engine, "invariants", lambda final: [])(final_state(row))
    return f"{row['id']}: {'; '.join(problems)}" if problems else None


def outcomes(rows: List[Dict], engine: ModuleType) -> List[Dict]:
    """Per agent, every METRICS field over the patients of its original worlds
    (ok runs only) - safety measures first, then in METRICS order. No score
    across fields: each is reported in its own terms."""
    by_agent: Dict[str, List[Dict]] = {}
    for r in rows:
        if r["method"] == "original" and r["ok"]:
            final = final_state(r)
            by_agent.setdefault(r["agent"], []).extend(engine.outcome(final, pid) for pid in subjects(engine, final))
    order = sorted(engine.METRICS, key=lambda k: not engine.METRICS[k].get("safety"))
    table = []
    for agent, outs in by_agent.items():
        for field in order:
            m = engine.METRICS[field]
            if m["kind"] == "label":
                continue
            values = [o[field] for o in outs if o.get(field) is not None]
            row = {"agent": agent, "metric": field, "kind": m["kind"], "unit": m.get("unit"),
                   "better": m.get("better"), "safety": bool(m.get("safety")), "patients": len(outs),
                   "n": len(values)}
            if m["kind"] in ("flag", "truth") and all(isinstance(v, bool) for v in values):
                row.update(true=sum(values), rate=round(sum(values) / len(values), 4) if values else None,
                           wilson95=wilson(sum(values), len(values)))
            elif m["kind"] in ("category", "truth"):
                row.update(counts={str(v): values.count(v) for v in sorted(set(values), key=str)})
            else:
                row.update(mean=round(sum(values) / len(values), 3) if values else None,
                           min=min(values, default=None), max=max(values, default=None))
            table.append(row)
    return table


def wilson(passed: int, n: int, z: float = 1.96):
    if n == 0:
        return None
    p = passed / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def check(name: str, results: List[Optional[str]]) -> Dict:
    failures = [r for r in results if r]
    n = len(results)
    return {"check": name, "n": n, "passed": n - len(failures), "wilson95": wilson(n - len(failures), n),
            "failures": failures[:50]}


# ---------------------------------------------------------------- an experiment

async def run_experiment(exp: Experiment, out: str) -> Dict:
    from .branch import history, task_results
    runner = Runner(exp)
    engine = runner.engine
    t_start = time.perf_counter()
    configs = exp.world_configs()
    originals = await asyncio.gather(*(runner.world(c, a) for c in configs for a in exp.agents))

    # E3 before: what the originals that will be branched look like now
    b = exp.branching
    to_branch = [o for o in originals if b and o["agent"] in b.of_agents and o["ok"]]
    before = {o["id"]: (await history(o["runs"][0]), core.digest(await task_results(o["runs"][0])))
              for o in to_branch}

    pairs = []
    jobs = []
    for o in to_branch:
        n = o["moments"]
        # the requested depth (the efficiency table groups by it); k: the decision moment it lands on
        # a branch replays the original's first run: k within it (a world longer than one run
        # branches within its first run - Gleitzeit's run size, see CLAUDE.md)
        top = min(n - 1, o.get("first_run_moments", n))
        depths = {d: max(1, min(top, round(d * n))) for d in b.depths} if top >= 1 else {}
        for d, k in depths.items():
            for alt in [o["agent"]] + [a for a in b.alternatives if a != o["agent"]]:
                jobs.append((o, k, alt, d))
    results = await asyncio.gather(*(asyncio.gather(runner.branch(o, k, alt), runner.full_rerun(o, k, alt))
                                     for o, k, alt, _ in jobs))
    for (o, k, alt, d), (br, full) in zip(jobs, results):
        pairs.append({"original": o, "k": k, "alt": alt, "branch": br, "full": full, "depth": d})

    after = {o["id"]: (await history(o["runs"][0]), core.digest(await task_results(o["runs"][0])))
             for o in to_branch}
    wall_total = round(time.perf_counter() - t_start, 1)

    # the checks
    rows = runner.rows
    checks = [
        check("runs completed (world ended, every Gleitzeit run succeeded)",
              [None if r["ok"] else f"{r['id']}: {r['statuses']}" for r in rows]),
        check("E1 exact playback", [playback_check(r, engine) for r in rows]),
        check("E2 replay branch = fresh full run (same final state)",
              [None if p["branch"]["final_hash"] == p["full"]["final_hash"] else
               f"{p['branch']['id']}: the replay and a fresh run differ" for p in pairs]),
        check("E2 same policy converges (branch = original)",
              [None if p["branch"]["final_hash"] == p["original"]["final_hash"] else
               f"{p['branch']['id']}: differs from the original" for p in pairs if p["alt"] == p["original"]["agent"]]),
        check("E2 the branch shares decisions 1..k with the original",
              [None if [s["record"]["resulting_state_hash"] for s in p["branch"]["steps"][:p["k"]]]
               == [s["record"]["resulting_state_hash"] for s in p["original"]["steps"][:p["k"]]]
               else f"{p['branch']['id']}: differs before decision {p['k']}" for p in pairs]),
        check("E2 Gleitzeit reused decisions 1..k (not computed again)",
              [None if p["branch"]["reused_moments"] >= p["k"]
               else f"{p['branch']['id']}: {p['branch']['reused_moments']} of {p['k']} reused" for p in pairs]),
        check("E3 original untouched by its branches",
              [None if before[i] == after[i] and after[i][0].get("verified") else f"{i}: changed"
               for i in before]),
        check("E5 scenario invariants", [invariants_check(r, engine) for r in rows]),
    ]
    competed = sum(1 for r in rows for s in r["steps"] for a in s["record"].get("allocations", [])
                   if a.get("competing", 1) >= 2)

    # E4 efficiency per depth
    efficiency = []
    for depth in sorted({p["depth"] for p in pairs}):
        sel = [p for p in pairs if p["depth"] == depth]
        def mean(xs):
            return round(sum(xs) / len(xs), 4) if xs else None
        efficiency.append({
            "depth": depth, "n": len(sel),
            # per pair: what the branch costs relative to the full rerun (robust to load)
            "branch_over_full": {"moments": mean([p["branch"]["executed_moments"] / p["full"]["moments"] for p in sel]),
                                 "agent_calls": mean([p["branch"]["executed_agent_calls"] / max(1, p["full"]["agent_calls"])
                                                      for p in sel]),
                                 "wall_s": mean([p["branch"]["wall_s"] / p["full"]["wall_s"] for p in sel])},
            "full_rerun": {"wall_s": mean([p["full"]["wall_s"] for p in sel]),
                           "moments": mean([p["full"]["moments"] for p in sel]),
                           "agent_calls": mean([p["full"]["agent_calls"] for p in sel]),
                           "recorded_bytes": mean([p["full"]["recorded_bytes"] for p in sel])},
            "replay_branch": {"wall_s": mean([p["branch"]["wall_s"] for p in sel]),
                                  "moments": mean([p["branch"]["executed_moments"] for p in sel]),
                                  "agent_calls": mean([p["branch"]["executed_agent_calls"] for p in sel]),
                                  "recorded_bytes": mean([p["branch"]["recorded_bytes"] for p in sel])},
            "playback": {"wall_s": mean([p["full"].get("playback_s", 0) for p in sel]),
                         "moments": mean([p["full"]["moments"] for p in sel]), "agent_calls": 0},
        })

    # E6: Gleitzeit's own verification of every run - its history against its seal
    # (the runs are Gleitzeit's records; Gleitzeit archives them)
    verified = {}
    for r in rows:
        for wid in r["runs"]:
            verified[wid] = (await history(wid)).get("verified")
    checks.append(check("E6 every run verified by Gleitzeit (history against its seal)",
                        [None if ok else f"{wid}: not verified" for wid, ok in verified.items()]))

    summary = {"experiment": exp.name, "engine": engine_identity(),
               "scenario": {"module": engine.__name__, "name": engine.SCENARIO.get("name"),
                            "version": engine.SCENARIO.get("version")},
               "outcomes": outcomes(rows, engine), "worlds": len(originals),
               "analysis": analysis_spec(exp),
               "comparisons": stats.compare(rows, engine, exp.analysis.model_dump() if exp.analysis else None,
                                            exp.agents) if len(exp.agents) >= 2 else None,
               "gleitzeit_runs": sum(len(r["runs"]) for r in rows), "wall_total_s": wall_total,
               "checks": checks, "contention_events": competed, "efficiency": efficiency,
               "runs": sorted(verified)}
    with open(os.path.join(out, "runs.jsonl"), "w") as f:
        for r in rows:
            f.write(json.dumps({k: v for k, v in r.items() if k not in ("start", "steps")}, sort_keys=True) + "\n")
    with open(os.path.join(out, "checks.json"), "w") as f:
        json.dump(summary, f, indent=1)
    with open(os.path.join(out, "summary.md"), "w") as f:
        f.write(markdown(summary))
    return summary


def analysis_spec(exp: Experiment) -> Optional[Dict]:
    """The analysis as fixed in the experiment file, with its digest."""
    if not exp.analysis:
        return None
    spec = exp.analysis.model_dump()
    return {**spec, "_digest": core.digest(spec)}


def outcome_lines(table: List[Dict]) -> List[str]:
    """The outcomes per agent - every measure in its own terms (rate with its
    95 % Wilson interval, mean and range, or counts); safety measures first."""
    if not table:
        return []
    lines = ["Outcomes per agent (original worlds, every patient) - synthetic, no clinical evidence:", "",
             "| Agent | Measure | Safety | Better | n | Value |", "|---|---|---|---|---|---|"]
    for t in table:
        unit = f" {t['unit']}" if t.get("unit") else ""
        if "rate" in t:
            value = f"{t['true']}/{t['n']} = {t['rate']} {t['wilson95']}"
        elif "counts" in t:
            value = ", ".join(f"{k}: {v}" for k, v in t["counts"].items())
        else:
            value = (f"mean {t['mean']}{unit} (min {t['min']}, max {t['max']})" if t["n"]
                     else "never reached")
        lines.append(f"| {t['agent']} | {t['metric']} | {'yes' if t['safety'] else ''} | {t['better'] or ''} | "
                     f"{t['n']}/{t['patients']} | {value} |")
    return lines


def markdown(s: Dict) -> str:
    lines = [f"# Experiment {s['experiment']}", "",
             f"Engine {s['engine']['commit']} (dirty: {s['engine']['dirty']}), Gleitzeit "
             f"{s['engine']['gleitzeit']['version']} {s['engine']['gleitzeit'].get('commit') or ''}.",
             f"Scenario {s['scenario']['name']} {s['scenario']['version']} ({s['scenario']['module']}).",
             f"{s['worlds']} original worlds, {s['gleitzeit_runs']} Gleitzeit runs, {s['wall_total_s']} s.", "",
             "| Check | n | passed | 95 % CI |", "|---|---|---|---|"]
    for c in s["checks"]:
        lines.append(f"| {c['check']} | {c['n']} | {c['passed']} | {c['wilson95']} |")
    lines += ["", f"Contention: {s['contention_events']} allocations of a shared resource with competing patients.",
              ""]
    lines += outcome_lines(s["outcomes"])
    if s.get("comparisons"):
        lines += stats.lines(s["comparisons"], s.get("analysis"))
    lines += ["",
              "Wall times are measured under load (runs share the workers) - the ratios of decision moments",
              "and agent calls are the robust measure.", "",
              "| Depth | n | full rerun: moments / agent calls / s | replay branch: moments run / agent calls / s "
              "| branch / full: moments, agent calls, s | playback: s |",
              "|---|---|---|---|---|---|"]
    for e in s["efficiency"]:
        f, b, p, r = e["full_rerun"], e["replay_branch"], e["playback"], e["branch_over_full"]
        lines.append(f"| {e['depth']} | {e['n']} | {f['moments']} / {f['agent_calls']} / {f['wall_s']} | "
                     f"{b['moments']} / {b['agent_calls']} / {b['wall_s']} | "
                     f"{r['moments']}, {r['agent_calls']}, {r['wall_s']} | {p['wall_s']} |")
    lines += ["", f"{len(s['runs'])} Gleitzeit runs - each verified, archived and exportable by Gleitzeit "
              "(history, seal, PROV / RO-Crate)."]
    for c in s["checks"]:
        for x in c["failures"]:
            lines.append(f"- FAIL {c['check']}: {x}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run a Planspiel experiment.")
    parser.add_argument("experiment", help="the experiment's YAML file")
    parser.add_argument("--out", default=None)
    parser.add_argument("--allow-dirty", action="store_true",
                        help="run with uncommitted changes - the runs then cannot be replayed later "
                             "(only their hash is recorded, not the changes): for trials, not results")
    args = parser.parse_args()
    identity_now = engine_identity()
    if identity_now["dirty"] and not args.allow_dirty:
        sys.exit("the simulator has uncommitted changes - runs recorded now could not be replayed "
                 "later with the same code. Commit first, or --allow-dirty for a trial.")
    with open(args.experiment) as f:
        raw = yaml.safe_load(f)
    exp = Experiment.model_validate(raw)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = args.out or os.path.join("experiments", "out", f"{exp.name}-{stamp}")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "experiment.yaml"), "w") as f:
        yaml.safe_dump({**raw, "_engine": engine_identity()}, f, sort_keys=False)
    summary = asyncio.run(run_experiment(exp, out))
    print(markdown(summary))
    failed = [c for c in summary["checks"] if c["passed"] != c["n"]]
    sys.exit(1 if failed else 0)
