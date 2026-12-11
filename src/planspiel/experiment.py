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
    interventions:                       # optional: action-level - one decision replaced, the policy
      of_agents: [mri_now]               # continuing (agent "A!k=<action>", do(A_k+1 = a))
      depths: [0.5]
      actions: [{action: "order_mri"}]   # each checked against the role's action form
      decider: all                       # all deciders due at k+1, or the first only
    analysis:                            # optional, fixed before the run (stats.py)
      primary: neuro_grade
      compare: [mri_now, no_mri]         # reference first - or {axis, reference} without agents
      rare: [death]                      # declared rare in advance (never read off the results)
      exploratory_intervals: false       # outside the tested conditions: no interval unless true
    concurrency: 8                       # Gleitzeit runs at once
    max_moments: 90                      # decision moments per run (see workflow.MAX_MOMENTS)

A scenario in which nobody decides (DECIDES = False - a declarative model
without actions) runs without agents: no agents, branching or interventions;
its conditions are compared by world axis, paired by seed, one comparison per
combination of the other axes (never pooled):

    analysis:
      primary: revision
      compare: {axis: intervention, reference: none}

Such a world runs as ONE Gleitzeit task from its start to its end - no
checkpoints in between: a long world is one long task, lost whole if its worker
is interrupted, and its intermediate states are not recorded by Gleitzeit
(playback from the start state reproduces them). Keep such worlds short or
split them into a decision-free scenario with checkpoint events if that matters.

Every world runs as Gleitzeit runs (one per world, continued if its loop
reaches max_moments). The experiments:

  E1 exact playback        every run: the kernel re-executes its recorded actions
                           from its start state - every step's hash must match
  E2 branch vs. full rerun per original, depth k, alternative B: the branch is a Gleitzeit
                           replay of the original with the agent "A>B@k" - it must share
                           decisions 1..k with the original, Gleitzeit must have reused
                           them; with scripted agents only (deterministic) it must end
                           where a fresh full run of "A>B@k" ends, and with B = A in the
                           original's state. With a model agent a fresh run may
                           legitimately differ (sampling; temperature 0 is no proof of
                           a provider's determinism): how often they agree is
                           measured and reported, not checked
  E3 isolation             the original's records and verified history are the
                           same before and after its branches
  E4 efficiency            per method (full rerun, replay branch, playback): wall
                           time, decision moments and agent calls actually run (a
                           replay's reused ones not counted), the simulation's
                           serialized records and states (not Gleitzeit's storage);
                           complete pairs only
  E5 invariants            every run: the scenario's invariants_always(state) hold at
                           the start and after every decision, its invariants(final)
                           on the finished world (spondylodiscitis: never more scans
                           than scanners at a time, a scanner's slots a full slot
                           apart); how often patients really competed for a resource
  E6 Gleitzeit verifies    every run: Gleitzeit's history against its seal (the
                           runs are Gleitzeit's records - archived, exportable as
                           PROV / RO-Crate by Gleitzeit)
  E7 oracle                a scenario with a closed-form model (oracle(final, agent,
                           world) - scenarios/causal_reference.py): every complete
                           world, branch and full rerun against it

The runner knows no clinic: world axes, outcome meanings and invariants come
from the scenario (WORLD, METRICS, invariants - scenarios/__init__.py); the
summary reports every METRICS field per agent, safety measures first.

Every expected agreement is 100 %; a discrepancy is a defect, not variance.
A comparison needs complete worlds (every run succeeded, the world ended): a
pair with an incomplete run fails E2 with its reason. A check with no case is
"not executed" - and fails the experiment, like a failed one. Originals,
branches and full reruns are continued past a run's loop limit alike (at most
max_runs runs per world).
It refuses to run with uncommitted changes in the simulator (--allow-dirty for a
trial): a run can be replayed later only with the recorded commit.
Output (DIR, default experiments/out/<name>-<time>):
  experiment.yaml   the experiment as run, with the engine identity
  runs.jsonl        one line per Gleitzeit run (world, agent, method, hashes, timing)
  checks.json       E1-E6, each with status (passed / failed / not executed), n, passed, failures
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
from typing import Any, Dict, List, Literal, Optional, Union

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from . import explain
from . import core, resources
from .identity import engine_identity
from . import stats
from .scenarios import DEFAULT, TYPES, contract, deciding, load, policies, subjects, switch_problem
from .stats import COMPARED


# ---------------------------------------------------------------- the experiment description

def _unique(what: str, values: List) -> None:
    dup = sorted({str(v) for v in values if values.count(v) > 1})
    if dup:
        raise ValueError(f"{what}: {dup} given more than once")


class SeedRange(BaseModel):
    start: int = 0
    stop: int

    @model_validator(mode="after")
    def _not_empty(self):
        if self.stop <= self.start:
            raise ValueError(f"seeds: stop ({self.stop}) must be above start ({self.start}) - no seed otherwise")
        return self


class Branching(BaseModel):
    of_agents: List[str] = Field(min_length=1)
    depths: List[float] = Field(default=[0.2, 0.5, 0.8], min_length=1)
    alternatives: List[str] = []

    @field_validator("depths")
    @classmethod
    def _fractions(cls, v):
        if not all(0 < d < 1 for d in v):
            raise ValueError("depths are fractions between 0 and 1")
        _unique("depths", v)
        return v

    @model_validator(mode="after")
    def _distinct(self):
        _unique("branching.of_agents", self.of_agents)
        _unique("branching.alternatives", self.alternatives)
        return self


class Interventions(BaseModel):
    """Action-level interventions (0.4.1): in an original world of `of_agents`,
    after decision k (from `depths`) the next decision is replaced by each of
    `actions` - do(A_k+1 = a) - and the agent's policy continues. Each is a
    Gleitzeit replay of the original with decisions 1..k reused, and a fresh
    full run of the same spec, checked like branches (E2, E3)."""
    of_agents: List[str] = Field(min_length=1)
    depths: List[float] = Field(default=[0.5], min_length=1)
    actions: List[Dict[str, Any]] = Field(min_length=1)
    decider: Literal["all", "first"] = "all"      # every decider due at k+1, or the first one only

    @field_validator("depths")
    @classmethod
    def _fractions(cls, v):
        if not all(0 < d < 1 for d in v):
            raise ValueError("depths are fractions between 0 and 1")
        _unique("depths", v)
        return v


class CompareAxis(BaseModel):
    """Conditions compared instead of agents: the values of one world axis against
    `reference`, paired by seed, one comparison per combination of the other axes."""
    axis: str
    reference: Any


NO_AGENT = "none"           # the agent label of worlds in which nobody decides


class Analysis(BaseModel):
    """Fixed before the run (stats.py): the primary outcome, the reference
    agent (first of `compare`) - or the compared world axis - the minimal
    difference that matters."""
    primary: str
    compare: Union[List[str], CompareAxis] = []   # agents (reference first; default: all), or {axis, reference}
    minimal_difference: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    alpha: float = Field(default=0.05, gt=0, lt=1)
    power: float = Field(default=0.8, gt=0, lt=1)
    estimand: Literal["patient_weighted", "seed_weighted"] = "patient_weighted"   # stats.py
    primary_contrasts: List[str] = []          # agents compared with the reference as primary (default: all)
    multiplicity: Literal["bonferroni", "none"] = "bonferroni"   # for a primary family of more than one
    bootstrap: int = Field(default=2000, ge=200)   # resamples (e.g. 2,000 exploratory, 10,000 final)
    rare: List[str] = []                       # measures DECLARED rare in advance (rare-outcome conditions) -
                                               # never classified from the observed outcomes
    exploratory_intervals: bool = False        # outside the tested conditions: show the interval, marked


class Experiment(BaseModel):
    name: str
    scenario: str = DEFAULT
    seeds: Union[SeedRange, List[int]]
    worlds: Dict[str, List[Any]] = {}          # the scenario's WORLD axes -> values
    role: Optional[str] = None                 # the role whose agents are compared (default: the only one)
    agents: List[str] = []                     # that role's agents - the experiment's alternatives; none: a
                                               # scenario without decisions (DECIDES = False), compared by world axis
    cast: Dict[str, str] = {}                  # the other deciding roles: one fixed agent each
    branching: Optional[Branching] = None
    interventions: Optional[Interventions] = None
    concurrency: int = Field(default=8, ge=1)
    max_moments: int = Field(default=90, ge=1)
    # what one Gleitzeit run holds: 100 loop iterations, 200 graph commits (two per moment) by default -
    # raise GLEITZEIT_MAX_LOOP_ITERATIONS and GLEITZEIT_MAX_COMMITS_PER_RUN on the server, then this
    gleitzeit_max_moments: int = Field(default=90, ge=1)
    max_runs: int = Field(default=20, ge=1)    # Gleitzeit runs per world (an original and its continuations)
    options: Optional[Dict] = None             # a model agent's sampling settings
    analysis: Optional[Analysis] = None
    evidence_timeout_s: float = Field(default=150.0, ge=0)   # E6: how long to wait for runs to be sealed

    @field_validator("seeds")
    @classmethod
    def _seeds(cls, v):
        if isinstance(v, list):
            if not v:
                raise ValueError("seeds: an empty list - no world would run")
            _unique("seeds", v)
        return v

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
            lo, hi = engine.WORLD[axis].get("min"), engine.WORLD[axis].get("max")
            outside = [v for v in values if (lo is not None and v < lo) or (hi is not None and v > hi)]
            if outside:
                raise ValueError(f"world axis {axis!r}: {outside} outside [{lo}, {hi}]")
        need = deciding(engine)
        if not need:                                    # nobody decides: no agents, no branches
            if self.agents or self.cast or self.branching or self.interventions:
                raise ValueError(f"scenario {self.scenario!r} has no decisions - no agents, cast, branching or "
                                 "interventions; compare conditions with analysis.compare: {axis, reference}")
            if self.analysis and not isinstance(self.analysis.compare, CompareAxis):
                raise ValueError("without agents, analysis.compare names a world axis: {axis, reference}")
        elif not self.agents:
            raise ValueError(f"agents: at least one - {need} decide in {self.scenario!r}")
        if self.analysis and isinstance(self.analysis.compare, CompareAxis):
            a = self.analysis
            m = engine.METRICS.get(a.primary)
            if m is None or m["kind"] not in COMPARED:
                raise ValueError(f"primary {a.primary!r}: one of {sorted(k for k, x in engine.METRICS.items() if x['kind'] in COMPARED)}")
            ax = a.compare.axis
            if ax not in engine.WORLD:
                raise ValueError(f"analysis.compare.axis {ax!r} - scenario {self.scenario!r} has {sorted(engine.WORLD)}")
            values = self.worlds.get(ax, [engine.WORLD[ax]["default"]])
            if a.compare.reference not in values or len(values) < 2:
                raise ValueError(f"analysis.compare: the reference {a.compare.reference!r} and at least one other "
                                 f"value of {ax!r} among the experiment's {values}")
            if len(self.agents) > 1:
                raise ValueError("analysis.compare by world axis: at most one agent")
        elif self.analysis:
            a = self.analysis
            m = engine.METRICS.get(a.primary)
            if m is None or m["kind"] not in COMPARED:
                raise ValueError(f"primary {a.primary!r}: one of {sorted(k for k, x in engine.METRICS.items() if x['kind'] in COMPARED)}")
            if [x for x in a.compare if x not in self.agents] or len(a.compare or self.agents) < 2:
                raise ValueError(f"analysis.compare: two or more of the experiment's agents {self.agents}")
            others = (a.compare or self.agents)[1:]
            if [x for x in a.primary_contrasts if x not in others]:
                raise ValueError(f"analysis.primary_contrasts: agents compared with the reference - one of {others}")
            if a.multiplicity == "none" and len(a.primary_contrasts or others) > 1:
                raise ValueError("analysis.multiplicity none needs one primary contrast - name it in "
                                 "primary_contrasts, or keep bonferroni for the family")
        if not need:
            return self._world_checks(engine)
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
        _unique("agents", self.agents)
        for axis, values in self.worlds.items():
            _unique(f"world axis {axis!r}", values)
        if self.analysis and not isinstance(self.analysis.compare, CompareAxis):
            _unique("analysis.compare", self.analysis.compare)
        check(self.role, self.agents + (self.branching.alternatives if self.branching else []))
        for role, agent in self.cast.items():
            check(role, [agent])
        for agent in self.agents + list(self.cast.values()):
            if switch_problem(agent):
                raise ValueError(switch_problem(agent))
        b = self.branching
        if b:
            # every branch is "A>B@k" - refused here, before anything runs, not by the workers
            others = [a for a in b.of_agents if a not in self.agents]
            if others:
                raise ValueError(f"branching.of_agents {others}: not among the experiment's agents {self.agents}")
            for a in b.of_agents:
                for alt in [a] + b.alternatives:
                    problem = switch_problem(f"{a}>{alt}@1")
                    if problem:
                        raise ValueError(f"branching: {problem}")
        iv = self.interventions
        if iv:
            others = [a for a in iv.of_agents if a not in self.agents]
            if others:
                raise ValueError(f"interventions.of_agents {others}: not among the experiment's agents {self.agents}")
            form = (getattr(engine, "ACTIONS", None) or {}).get(self.role)
            for a in iv.of_agents:
                for action in iv.actions:
                    problem = switch_problem(f"{a}!1={json.dumps(action)}")
                    if problem:
                        raise ValueError(f"interventions: {problem}")
                    unknown = sorted(set(action) - set(form)) if form else []
                    if unknown:
                        raise ValueError(f"interventions.actions {action}: fields {unknown} - the form of "
                                         f"{self.role!r} has {sorted(form)}")
        return self._world_checks(engine)

    def _world_checks(self, engine):
        if self.max_moments > self.gleitzeit_max_moments:
            raise ValueError(f"max_moments {self.max_moments}: a Gleitzeit run holds {self.gleitzeit_max_moments} decision "
                             "moments with the server's default limits - a world longer than that continues in further "
                             "runs anyway. Raise GLEITZEIT_MAX_LOOP_ITERATIONS and GLEITZEIT_MAX_COMMITS_PER_RUN on the "
                             "server and set gleitzeit_max_moments, or keep max_moments within it")
        configs = self.world_configs()
        if not configs:
            raise ValueError("no world: every combination of the world axes is redundant for the scenario")
        for axis, values in self.worlds.items():
            _unique(f"world axis {axis!r}", values)
        ids = [world_id(c, a, engine.WORLD) for c in configs for a in self.agents_or_none()]
        _unique("world ids (two worlds would share one name - an axis value or agent name collides)", ids)
        return self

    def agents_or_none(self) -> List[str]:
        """The agents worlds run with - NO_AGENT for a scenario without decisions."""
        return self.agents or [NO_AGENT]

    def axis_mode(self) -> bool:
        return bool(self.analysis) and isinstance(self.analysis.compare, CompareAxis)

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
        """The run's steps (advance#1, #2, ...) - without an advance that recorded
        nothing (the world was over at the run's start)."""
        results, out, i = run.results, [], 1
        while f"advance#{i}" in results:
            if results[f"advance#{i}"].get("record") is not None:
                out.append(results[f"advance#{i}"])
            i += 1
        return out

    async def _follow(self, run, agent, wall, start):
        """A run and - while its world goes on past the run's loop limit - its
        continuation runs: (runs, steps, wall, problem). The same for originals,
        branches and full reruns. At most `max_runs` runs; a continuation that
        does not take the world on from where the run before left it (no new
        step, or another state) stops it. problem: None, or why the world is
        incomplete."""
        e = self.exp
        runs, steps, walls = [run], self._steps(run), [wall]
        while run.ok:
            state = steps[-1]["state"] if steps else start
            if state["done"]:
                return runs, steps, sum(walls), None
            if len(runs) >= e.max_runs:
                return runs, steps, sum(walls), f"the world did not end within {len(runs)} runs (max_runs)"
            try:
                run, wall = await self._submit(self.encounter_from, state, agent, run.workflow_id,
                                               state["decisions"], core.digest(state), "continuation", e.options,
                                               e.max_moments, e.scenario)
            except Exception as exc:  # noqa: BLE001 - the runs so far are kept; the world is incomplete
                return runs, steps, sum(walls), \
                    f"error after decision {state['decisions']} (continuation): {type(exc).__name__}: {exc}"
            runs.append(run)
            walls.append(wall)
            new = self._steps(run)
            if run.ok and (not new or new[0]["record"]["previous_state_hash"] != core.digest(state)
                           or new[-1]["state"]["decisions"] <= state["decisions"]):
                return runs, steps + new, sum(walls), \
                    f"continuation {run.workflow_id} did not take the world on from decision {state['decisions']}"
            steps += new
        return runs, steps, sum(walls), f"run {run.workflow_id}: {run.status}"

    async def world(self, cfg: Dict, agent: str) -> Dict:
        """An original world - one Gleitzeit run, continued while its loop
        reaches max_moments before the world ends."""
        e = self.exp
        run, wall = await self._submit(self.encounter, cfg["seed"], e.cast_of(agent), None, None, None, e.options,
                                       e.max_moments, e.scenario, world_of(cfg))
        start = (run.results.get("admit") or {}).get("state")
        if start is None:
            return self._record(world_id(cfg, agent, self.engine.WORLD), cfg, agent, "original", [run], None, [],
                                wall, f"run {run.workflow_id}: {run.status} - no start state")
        runs, steps, wall, problem = await self._follow(run, e.cast_of(agent), wall, start)
        row = self._record(world_id(cfg, agent, self.engine.WORLD), cfg, agent, "original", runs, start, steps, wall,
                           problem)
        row["first_run_moments"] = len(self._steps(runs[0]))
        row["spec"] = agent
        # the first run's advance tasks: a branch must reuse exactly these for decisions 1..k
        row["advance_tasks"] = {n: t.get("task_id") for n, t in runs[0].tasks.items() if n.startswith("advance#")}
        return row

    async def branch(self, original: Dict, k: int, alt: str, spec: Optional[str] = None) -> Dict:
        """The counterfactual "original's agent up to k, then `alt`" as a Gleitzeit
        replay of the original's first run with that agent: decisions 1..k are
        reused (same input), from k+1 on it decides anew. `spec`: another
        counterfactual of the same shape - an intervention "A!k=<action>"."""
        from .branch import reused, reused_calls
        e, cfg = self.exp, original["config"]
        spec = spec or f"{original['agent']}>{alt}@{k}"
        definition = self.encounter.to_dict(cfg["seed"], e.cast_of(spec), None, None, None, e.options,
                                            e.max_moments, e.scenario, world_of(cfg))
        async with self.gate:
            t0 = time.perf_counter()
            run = await self.replay(original["runs"][0], definition)
            wall = time.perf_counter() - t0
        runs, steps, wall, problem = await self._follow(run, e.cast_of(spec), wall, original["start"])
        rec = self._record(f"{original['id']}/k{k}-{alt}", cfg, alt, "replay_branch", runs, original["start"],
                           steps, wall, problem)
        rec.update(parent=original["id"], after_decision=k, replay_of=original["runs"][0], spec=spec,
                   reused_moments=reused(run, "advance"),
                   prefix_reused=prefix_reused(run, original["runs"][0], original.get("advance_tasks") or {}, k))
        rec["executed_moments"] = rec["moments"] - rec["reused_moments"]
        rec["executed_agent_calls"] = rec["agent_calls"] - reused_calls(run)
        return rec

    async def full_rerun(self, original: Dict, k: int, alt: str, spec: Optional[str] = None) -> Dict:
        """The same counterfactual from the start: the original's policy up to k,
        then `alt` (or `spec`) - continued past the run's loop limit like the
        original and the branch, so it is compared as a whole world."""
        e, cfg = self.exp, original["config"]
        spec = spec or f"{original['agent']}>{alt}@{k}"
        run, wall = await self._submit(self.encounter, cfg["seed"], e.cast_of(spec), None, None, None, e.options,
                                       e.max_moments, e.scenario, world_of(cfg))
        start = (run.results.get("admit") or {}).get("state")
        if start is None:
            runs, steps, problem = [run], [], f"run {run.workflow_id}: {run.status} - no start state"
        else:
            runs, steps, wall, problem = await self._follow(run, e.cast_of(spec), wall, start)
        rec = self._record(f"{original['id']}/full-k{k}-{alt}", cfg, spec, "full_rerun", runs, start, steps, wall,
                           problem)
        rec.update(compares_to=f"{original['id']}/k{k}-{alt}", spec=spec)
        return rec

    async def guarded(self, job, wid: str, cfg: Dict, agent: str, method: str) -> Dict:
        """A world, branch or full rerun - and if it raises (the API unreachable, a
        client error), an incomplete row with the error instead: one failure
        never ends the experiment; the others are still run, checked and reported."""
        try:
            return await job
        except Exception as e:  # noqa: BLE001 - reported as the row's reason
            return self._record(wid, cfg, agent, method, [], None, [], 0.0, f"error: {type(e).__name__}: {e}")

    def _record(self, wid, cfg, agent, method, runs, start, steps, wall, problem=None) -> Dict:
        records = [s["record"] for s in steps]
        final = steps[-1]["state"] if steps else start
        if problem is None and final is not None and not final["done"]:
            problem = "the world did not end"
        if problem is None and not all(r.ok for r in runs):
            problem = f"runs {[r.status for r in runs]}"
        row = {"id": wid, "config": cfg, "agent": agent, "method": method,
               "runs": [r.workflow_id for r in runs], "statuses": [r.status for r in runs],
               # complete: every run succeeded (Run.ok - completed_with_warnings included, its
               # world is continued) and the world ended; else `incomplete` says why
               "ok": problem is None and final is not None, "incomplete": problem,
               "start_hash": core.digest(start) if start is not None else None,
               "final_hash": core.digest(final) if final is not None else None,
               "moments": len(records), "agent_calls": sum(len(r["decided"]) for r in records),
               "executed_moments": len(records),           # a replay: without those Gleitzeit reused
               "executed_agent_calls": sum(len(r["decided"]) for r in records),
               # the simulation's records and states, serialized - not Gleitzeit's storage
               # (Redis, archive), which holds them with every task's inputs and metadata
               "recorded_bytes": len(core.canonical(records)) + sum(len(core.canonical(s["state"])) for s in steps),
               "wall_s": round(wall, 3),
               "start": start, "steps": steps}
        self.rows.append(row)
        return row


def prefix_reused(run, original_run: str, advance_tasks: Dict[str, str], k: int) -> bool:
    """Gleitzeit reused exactly the original's decisions 1..k: each of the
    replay's advance#1..k took its result from that task of the original run
    (reused_from "<run>/<task>") - not just some reused task somewhere."""
    for i in range(1, k + 1):
        name = f"advance#{i}"
        task_id = advance_tasks.get(name)
        got = (run.tasks.get(name) or {}).get("reused_from")
        if task_id is None or got != f"{original_run}/{task_id}":
            return False
    return True


# ---------------------------------------------------------------- the checks

def playback_check(row: Dict, engine: ModuleType) -> Optional[str]:
    """E1 - None if the kernel reproduces every recorded step: the records were
    made by this engine (commit and uncommitted changes, as core.playback
    demands), they chain (the first starts at the start state, each at the one
    before), each step replays to its recorded hash, and the state the run
    returned is the state the record names."""
    from .identity import engine_identity, same_engine
    if row.get("start") is None:
        return f"{row['id']}: no start state - nothing to play back"
    state, t0, here = row["start"], time.perf_counter(), engine_identity()
    for i, step in enumerate(row["steps"], 1):
        record = step["record"]
        if not same_engine(record.get("engine"), here):
            return f"{row['id']}: step {i} was made by engine {record.get('engine')} - this is {here}"
        if record["previous_state_hash"] != core.digest(state):
            return f"{row['id']}: step {i} does not start where the step before ended"
        state, _, again = core.replay_step(state, record, engine)
        if again["resulting_state_hash"] != record["resulting_state_hash"]:
            return f"{row['id']}: step {i} replays to another state"
        if core.digest(step["state"]) != record["resulting_state_hash"]:
            return f"{row['id']}: step {i}'s state is not the one its record names"
    row["playback_s"] = round(time.perf_counter() - t0, 4)
    return None if core.digest(state) == row["final_hash"] else f"{row['id']}: final state differs"


def final_state(row: Dict) -> Optional[Dict]:
    return row["steps"][-1]["state"] if row["steps"] else row["start"]


def invariants_check(row: Dict, engine: ModuleType) -> Optional[str]:
    """E5 - the scenario's rules: invariants_always(state) at the start and
    after every decision (the states a run records - events within one step
    are not visited one by one), invariants(final) on the finished world only
    (a terminal rule is never applied on the way), and the resource history over
    all recorded steps (resources.history_problems)."""
    final = final_state(row)
    if final is None:
        return f"{row['id']}: no state - not checked"
    always = getattr(engine, "invariants_always", None)
    if always is not None:
        states = [("start", row["start"])] + [(f"after decision {s['record']['decision']}", s["state"])
                                             for s in row["steps"]]
        for where, state in states:
            problems = always(state)
            if problems:
                return f"{row['id']} {where}: {'; '.join(problems)}"
    if (row["start"] or {}).get("resources"):
        # the resource history over all of the world's records - every continuation run,
        # a branch's inherited prefix: finished bookings are no longer in the state
        problems = resources.history_problems(row["start"], [s["record"] for s in row["steps"]])
        if problems:
            return f"{row['id']} resource history: {'; '.join(problems)}"
    terminal = getattr(engine, "invariants", None)
    if terminal is not None and terminal is not always and final.get("done"):
        problems = terminal(final)
        if problems:
            return f"{row['id']} at the end: {'; '.join(problems)}"
    return None


def outcomes(rows: List[Dict], engine: ModuleType) -> List[Dict]:
    """Per agent, every METRICS field over the patients of its original worlds
    (ok runs only) - safety measures first, then in METRICS order. No score
    across fields: each is reported in its own terms."""
    by_agent: Dict[str, List[Dict]] = {}
    seed_of: Dict[str, List] = {}               # per agent: the seed of each outcome (the cluster)
    for r in rows:
        if r["method"] == "original" and r["ok"]:
            final = final_state(r)
            pids = subjects(engine, final)
            by_agent.setdefault(r["agent"], []).extend(engine.outcome(final, pid) for pid in pids)
            seed_of.setdefault(r["agent"], []).extend([(r.get("config") or {}).get("seed")] * len(pids))
    seeds = {a: set(v) for a, v in seed_of.items()}
    order = sorted(engine.METRICS, key=lambda k: not engine.METRICS[k].get("safety"))
    table = []
    for agent, outs in by_agent.items():
        for field in order:
            m = engine.METRICS[field]
            if m["kind"] == "label":
                continue
            got = [(o[field], s) for o, s in zip(outs, seed_of[agent]) if o.get(field) is not None]
            values = [v for v, _ in got]
            row = {"agent": agent, "metric": field, "kind": m["kind"], "unit": m.get("unit"),
                   "better": m.get("better"), "safety": bool(m.get("safety")), "patients": len(outs),
                   "seeds": len({sd for _, sd in got}), "n": len(values)}
            if m["kind"] in ("flag", "truth") and all(isinstance(v, bool) for v in values):
                row.update(true=sum(values), rate=round(sum(values) / len(values), 4) if values else None,
                           ci95_seeds=seed_interval([(float(v), s) for v, s in got]),
                           wilson95=wilson(sum(values), len(values)))
            elif m["kind"] in ("category", "truth"):
                row.update(counts={str(v): values.count(v) for v in sorted(set(values), key=str)})
            else:
                row.update(mean=round(sum(values) / len(values), 3) if values else None,
                           ci95_seeds=seed_interval([(float(v), s) for v, s in got]),
                           min=min(values, default=None), max=max(values, default=None))
            table.append(row)
    return table


FEW_SEEDS = 10      # fewer contributing seeds: an interval is reported, marked as weak


def seed_interval(values: List, reps: int = 2000, alpha: float = 0.05) -> Optional[List[float]]:
    """(1 - alpha) interval of a patient-weighted mean (a rate: of 0/1), by the
    one cluster bootstrap (stats.cluster_bootstrap): whole seeds resampled.
    values: [(value, seed)]. None with fewer than two seeds. Rounded for the
    descriptive table."""
    by_seed: Dict[Any, List[float]] = {}
    for v, s in values:
        by_seed.setdefault(s, []).append(v)
    ci = stats.cluster_bootstrap(stats.clusters_of(by_seed), "patient_weighted", alpha, reps)
    return None if ci is None else [round(ci[0], 4), round(ci[1], 4)]


def wilson(passed: int, n: int, z: float = 1.96):
    if n == 0:
        return None
    p = passed / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def oracle_check(row: Dict, engine: ModuleType) -> Optional[str]:
    """E7 - a scenario with a closed-form model (oracle(final, agent, world) ->
    [problem]): the world the runs produced against it, for originals,
    branches ("A>B@k") and full reruns alike."""
    problems = engine.oracle(final_state(row), row.get("spec") or row["agent"], world_of(row["config"]))
    if not problems:
        return None
    return f"{row['id']}: {problems[0]}" + (f" (+{len(problems) - 1} more)" if len(problems) > 1 else "")


def check(name: str, results: List[Optional[str]]) -> Dict:
    """A check over its cases: passed, failed - or not executed (no case: zero
    comparisons are no evidence; a requested check that was not executed fails
    the experiment)."""
    failures = [r for r in results if r]
    n = len(results)
    status = "not executed" if n == 0 else "failed" if failures else "passed"
    return {"check": name, "status": status, "n": n, "passed": n - len(failures),
            "wilson95": wilson(n - len(failures), n), "failures": failures[:50]}


def branch_jobs(originals: List[Dict], b: Optional["Branching"]) -> List[Dict]:
    """The branches to run: per complete original of a branched agent, per
    decision moment k a requested depth lands on, per alternative (the
    original's own agent first - convergence). Depths that land on the same k
    are one branch ({"k", "depths": [requested ...]}). A branch replays the
    original's first run, so k lies within it (a world longer than one run
    branches within its first run - Gleitzeit's run size, see CLAUDE.md)."""
    jobs = []
    if not b:
        return jobs
    for o in originals:
        if o["agent"] not in b.of_agents or not o["ok"]:
            continue
        n = o["moments"]
        top = min(n - 1, o.get("first_run_moments", n))
        if top < 1:
            continue
        ks: Dict[int, List[float]] = {}
        for d in b.depths:
            ks.setdefault(max(1, min(top, round(d * n))), []).append(d)
        for k, depths in sorted(ks.items()):
            for alt in [o["agent"]] + [a for a in b.alternatives if a != o["agent"]]:
                jobs.append({"original": o, "k": k, "alt": alt, "depths": depths})
    return jobs


def intervention_jobs(originals: List[Dict], iv: Optional["Interventions"]) -> List[Dict]:
    """The interventions to run: per complete original of `of_agents`, per k a
    depth lands on (as for branches - within the first run, and decision k+1
    must exist), per action. {"original", "k", "alt" (a label), "spec",
    "action", "depths"}; with decider "first" the spec names the first decider
    of decision k+1 in the original (the branch shares decisions 1..k, so the
    same deciders are due)."""
    jobs = []
    if not iv:
        return jobs
    for o in originals:
        if o["agent"] not in iv.of_agents or not o["ok"]:
            continue
        n = o["moments"]
        top = min(n - 1, o.get("first_run_moments", n))
        if top < 1:
            continue
        ks: Dict[int, List[float]] = {}
        for d in iv.depths:
            ks.setdefault(max(1, min(top, round(d * n))), []).append(d)
        for k, depths in sorted(ks.items()):
            decider = None
            if iv.decider == "first":
                decided = o["steps"][k]["record"]["decided"] if len(o["steps"]) > k else []
                if not decided:
                    continue
                decider = decided[0]
            for i, action in enumerate(iv.actions):
                spec = f"{o['agent']}!{k}" + (f"|{decider}" if decider else "") + "=" + \
                    json.dumps(action, sort_keys=True, separators=(",", ":"))
                jobs.append({"original": o, "k": k, "alt": f"do{i + 1}", "spec": spec, "action": action,
                             "decider": decider, "depths": depths, "intervention": True})
    return jobs


def deterministic(agent) -> bool:
    """Every agent of the spec (or cast) is a scripted policy - a fresh run
    must then repeat the world exactly. A model agent (ollama:...) is not
    assumed deterministic, whatever its settings."""
    specs = list(agent.values()) if isinstance(agent, dict) else [agent]
    specs = [s.split("!", 1)[0] for s in specs]            # an intervention: its policy decides the rest
    return not any(part.startswith("ollama:") for spec in specs
                   for part in [spec.split(">", 1)[0]] + ([spec.split(">", 1)[1].rpartition("@")[0]]
                                                          if ">" in spec else []))


def _ratio(a, b) -> Optional[float]:
    return a / b if a is not None and b else None


def _mean(xs) -> Optional[float]:
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 4) if xs else None


def evaluate(rows: List[Dict], pairs: List[Dict], engine: ModuleType, branching: bool,
             isolation: Dict[str, Optional[str]], verified: Dict[str, Any]) -> Dict:
    """The checks (E1-E3, E5, E6) and E4 from the rows and pairs the runs gave.
    isolation: per branched original, None or why it changed (E3); verified:
    per Gleitzeit run, Gleitzeit's verdict on its history (E6). A comparison
    needs complete worlds: a pair with an incomplete original, branch or full
    rerun fails E2 with the reason - it is never left out silently."""
    def incomplete(p):
        bad = [f"{x['method']} {x['id']}: {x['incomplete'] or 'incomplete'}"
               for x in (p["original"], p["branch"], p["full"]) if not x["ok"]]
        return "; ".join(bad) or None

    def compared(p, ok):
        return incomplete(p) or ok(p)

    exact = [p for p in pairs if p.get("deterministic", True)]
    sampled = [p for p in pairs if not p.get("deterministic", True)]

    checks = [
        check("runs completed (world ended, every Gleitzeit run succeeded)",
              [None if r["ok"] else f"{r['id']}: {r.get('incomplete') or r['statuses']}" for r in rows]),
        check("E1 exact playback", [playback_check(r, engine) for r in rows]),
    ]
    if branching:
        if exact or not sampled:     # model agents only: measured below, not checked
            checks += [
                check("E2 replay branch = fresh full run (same final state; deterministic agents)",
                      [compared(p, lambda p: None if p["branch"]["final_hash"] == p["full"]["final_hash"] else
                                f"{p['branch']['id']}: the replay and a fresh run differ") for p in exact]),
            ]
            if any(not p.get("intervention") for p in pairs):   # policy switches (interventions have no "same")
                checks.append(
                    check("E2 same policy converges (branch = original; deterministic agents)",
                          [compared(p, lambda p: None if p["branch"]["final_hash"] == p["original"]["final_hash"]
                                    else f"{p['branch']['id']}: differs from the original")
                           for p in exact if p["alt"] == p["original"]["agent"]]))
        checks += [
            check("E2 the branch shares decisions 1..k with the original",
                  [None if len(p["branch"]["steps"]) >= p["k"] and
                   [s["record"]["resulting_state_hash"] for s in p["branch"]["steps"][:p["k"]]]
                   == [s["record"]["resulting_state_hash"] for s in p["original"]["steps"][:p["k"]]]
                   else f"{p['branch']['id']}: differs before decision {p['k']}" for p in pairs]),
            check("E2 Gleitzeit reused exactly the original's decisions 1..k",
                  [None if p["branch"].get("prefix_reused")
                   else f"{p['branch']['id']}: decisions 1..{p['k']} not all reused from the original's tasks "
                        f"({p['branch'].get('reused_moments')} advance tasks reused)" for p in pairs]),
            check("E3 original untouched by its branches", list(isolation.values())),
        ]
    checks.append(check("E5 scenario invariants", [invariants_check(r, engine) for r in rows]))
    if hasattr(engine, "oracle"):
        checks.append(check("E7 scenario oracle (every complete world against its closed form)",
                            [oracle_check(r, engine) for r in rows if r["ok"]]))
    from .branch import verification_problem
    checks.append(check("E6 every run verified by Gleitzeit (history and evidence against its seals)",
                        [verification_problem(wid, v) for wid, v in verified.items()]))

    # E4 efficiency per requested depth - complete pairs only; ratios per pair, a
    # zero denominator (a wall time rounded to 0) gives no ratio
    efficiency = []
    for depth in sorted({d for p in pairs for d in p["depths"]}):
        sel = [p for p in pairs if depth in p["depths"] and not incomplete(p)]
        efficiency.append({
            "depth": depth, "n": len(sel), "after_decision": sorted({p["k"] for p in sel}),
            "incomplete": sum(1 for p in pairs if depth in p["depths"] and incomplete(p)),
            "branch_over_full": {
                "moments": _mean([_ratio(p["branch"]["executed_moments"], p["full"]["moments"]) for p in sel]),
                "agent_calls": _mean([_ratio(p["branch"]["executed_agent_calls"], p["full"]["agent_calls"])
                                      for p in sel]),
                "wall_s": _mean([_ratio(p["branch"]["wall_s"], p["full"]["wall_s"]) for p in sel])},
            "full_rerun": {"wall_s": _mean([p["full"]["wall_s"] for p in sel]),
                           "moments": _mean([p["full"]["moments"] for p in sel]),
                           "agent_calls": _mean([p["full"]["agent_calls"] for p in sel]),
                           "recorded_bytes": _mean([p["full"]["recorded_bytes"] for p in sel])},
            "replay_branch": {"wall_s": _mean([p["branch"]["wall_s"] for p in sel]),
                              "moments": _mean([p["branch"]["executed_moments"] for p in sel]),
                              "agent_calls": _mean([p["branch"]["executed_agent_calls"] for p in sel]),
                              "recorded_bytes": _mean([p["branch"]["recorded_bytes"] for p in sel])},
            "playback": {"wall_s": _mean([p["full"].get("playback_s") for p in sel]),
                         "moments": _mean([p["full"]["moments"] for p in sel]), "agent_calls": 0},
        })
    # model agents: agreement of a replay branch with a fresh run - a measurement
    agreement = None
    if sampled:
        done = [p for p in sampled if not incomplete(p)]
        same = sum(1 for p in done if p["branch"]["final_hash"] == p["full"]["final_hash"])
        conv = [p for p in done if p["alt"] == p["original"]["agent"]]
        agreement = {"pairs": len(sampled), "complete": len(done),
                     "branch_equals_full_rerun": same,
                     "same_policy_equals_original": sum(1 for p in conv
                                                        if p["branch"]["final_hash"] == p["original"]["final_hash"]),
                     "same_policy_pairs": len(conv)}
    return {"checks": checks, "efficiency": efficiency, "model_agreement": agreement}


# ---------------------------------------------------------------- an experiment

async def run_experiment(exp: Experiment, out: str) -> Dict:
    from .branch import history, task_results, verification_counts, verify_runs
    runner = Runner(exp)
    engine = runner.engine
    t_start = time.perf_counter()
    configs = exp.world_configs()
    originals = await asyncio.gather(*(runner.guarded(runner.world(c, a), world_id(c, a, engine.WORLD), c, a,
                                                      "original") for c in configs for a in exp.agents_or_none()))

    jobs = branch_jobs(originals, exp.branching) + intervention_jobs(originals, exp.interventions)
    to_branch = {j["original"]["id"]: j["original"] for j in jobs}
    # E3 before: what the originals that will be branched look like now
    async def snapshot(wid):
        # the graph only: the evidence's state may move on (pending -> sealed) without any change
        try:
            h = await history(wid)
            return {"graph": h["graph"], "versions": h["versions"]}, core.digest(await task_results(wid))
        except Exception as e:  # noqa: BLE001 - E3 reports it
            return {"graph": {"verified": None}, "error": f"{type(e).__name__}: {e}"}, None

    before = {i: await snapshot(o["runs"][0]) for i, o in to_branch.items()}

    def pair(j):
        o, k, alt = j["original"], j["k"], j["alt"]
        spec = j.get("spec") or f"{o['agent']}>{alt}@{k}"
        return asyncio.gather(
            runner.guarded(runner.branch(o, k, alt, j.get("spec")), f"{o['id']}/k{k}-{alt}", o["config"], alt,
                           "replay_branch"),
            runner.guarded(runner.full_rerun(o, k, alt, j.get("spec")), f"{o['id']}/full-k{k}-{alt}", o["config"],
                           spec, "full_rerun"))
    results = await asyncio.gather(*(pair(j) for j in jobs))
    pairs = []
    for j, (br, full) in zip(jobs, results):
        br["requested_depths"] = full["requested_depths"] = j["depths"]
        spec = exp.cast_of(j.get("spec") or f"{j['original']['agent']}>{j['alt']}@{j['k']}")
        pairs.append({**j, "branch": br, "full": full, "deterministic": deterministic(spec)})
    after = {i: await snapshot(o["runs"][0]) for i, o in to_branch.items()}
    isolation = {i: (f"{i}: could not be read - {after[i][0].get('error') or before[i][0].get('error')}"
                     if after[i][1] is None or before[i][1] is None
                     else None if before[i] == after[i] and after[i][0]["graph"].get("verified")
                     else f"{i}: changed")
                 for i in before}
    wall_total = round(time.perf_counter() - t_start, 1)

    rows = runner.rows
    competed = sum(1 for r in rows for s in r["steps"] for a in s["record"].get("allocations", [])
                   if a.get("competing", 1) >= 2)
    # E6: Gleitzeit's own verification of every run - its history (graph) AND its evidence
    # against its seals; runs not sealed yet are asked again, together, up to a bound
    verified = await verify_runs([wid for r in rows for wid in r["runs"]], timeout_s=exp.evidence_timeout_s)
    ev = evaluate(rows, pairs, engine, exp.branching is not None or exp.interventions is not None, isolation,
                  verified)
    environments = sorted({core.digest(s["record"]["engine"].get("environment")) for r in rows for s in r["steps"]
                           if s["record"].get("engine", {}).get("environment")})

    from .identity import scenario_identity
    summary = {"experiment": exp.name, "engine": engine_identity(), "scenario_identity": scenario_identity(engine),
               "scenario": {"module": engine.__name__, "name": engine.SCENARIO.get("name"),
                            "version": engine.SCENARIO.get("version")},
               "outcomes": outcomes(by_condition(rows) if exp.axis_mode() else rows, engine),
               "worlds": len(originals),
               "complete_worlds": sum(1 for o in originals if o["ok"]),
               "analysis": analysis_spec(exp),
               "comparisons": stats.compare(rows, engine, exp.analysis.model_dump() if exp.analysis else None,
                                            exp.agents) if len(exp.agents) >= 2 and not exp.axis_mode() else None,
               "conditions": stats.compare_axis(rows, engine, exp.analysis.model_dump()) if exp.axis_mode() else None,
               "coupling": coupling_statement(engine, ev["checks"]),
               "gleitzeit_runs": sum(len(r["runs"]) for r in rows), "wall_total_s": wall_total,
               "checks": ev["checks"], "contention_events": competed, "efficiency": ev["efficiency"],
               "model_agreement": ev["model_agreement"], "environments": environments,
               "interventions": intervention_effects(pairs, engine, exp.analysis.primary if exp.analysis else None),
               "runs": sorted(verified), "unverified_runs": sorted(w for w, v in verified.items() if not v["verified"]),
               "verification": {"counts": verification_counts(verified),
                                "runs": {w: {"graph": v["graph"]["verified"], **v["evidence"]}
                                         for w, v in sorted(verified.items())}}}
    with open(os.path.join(out, "runs.jsonl"), "w") as f:
        for r in rows:
            f.write(json.dumps({k: v for k, v in r.items() if k not in ("start", "steps", "advance_tasks")},
                               sort_keys=True) + "\n")
    with open(os.path.join(out, "checks.json"), "w") as f:
        json.dump(summary, f, indent=1)
    with open(os.path.join(out, "summary.md"), "w") as f:
        f.write(markdown(summary))
    return summary


def intervention_effects(pairs: List[Dict], engine: ModuleType, primary: Optional[str]) -> List[Dict]:
    """Descriptive effects of the action-level interventions: per agent, world
    configuration, k, action and unit (every decider due at k+1, or one
    decider - different interventions, kept apart), what happened in each
    world - failed (the original or the branch did not complete), not eligible
    (the targeted deciders were not due), rejected (the scenario refused the
    action in that state - with the reasons), applied - and, over the applied
    worlds, the outcome in the replay branch against the original for the
    recipients (the subjects whose decision was replaced), their peers (every
    other subject of the world - interference) and all subjects (the system).
    No interval - the estimand and its inference need their own validation."""
    # per world configuration too: a world with one slot and one with two are different conditions
    metric = primary or next((k for k, m in engine.METRICS.items() if m.get("safety") and m["kind"] == "flag"),
                             next(iter(engine.METRICS)))
    groups: Dict[tuple, Dict] = {}

    def part():
        return {"subjects": 0, "changed": 0, "sum": 0.0, "n": 0}

    for p in pairs:
        if not p.get("intervention"):
            continue
        unit = p.get("decider") or "all"
        world = {k: v for k, v in (p["original"].get("config") or {}).items() if k != "seed"}
        key = (p["original"]["agent"], p["k"], json.dumps(p["action"], sort_keys=True), unit,
               json.dumps(world, sort_keys=True))
        g = groups.setdefault(key, {"agent": key[0], "after_decision": key[1], "action": p["action"],
                                    "decider": unit, "world": world, "metric": metric, "worlds": 0, "failed": 0,
                                    "not_eligible": 0, "rejected": 0, "applied": 0, "reasons": {},
                                    "replaced_decisions": 0, "recipients": part(), "peers": part(),
                                    "system": part()})
        g["worlds"] += 1
        if not p["branch"].get("ok") or not p["original"].get("ok"):
            g["failed"] += 1
            continue
        record = p["branch"]["steps"][p["k"]]["record"] if len(p["branch"]["steps"]) > p["k"] else None
        decided = record["decided"] if record else []
        targeted = [p["decider"]] if p.get("decider") else list(decided)
        if not targeted or any(t not in decided for t in targeted):
            g["not_eligible"] += 1
            continue
        refused = {t: record["invalid_actions"][t] for t in targeted if t in record["invalid_actions"]}
        if refused:
            g["rejected"] += 1
            for problem in refused.values():
                reason = str(problem)[:100]
                g["reasons"][reason] = g["reasons"].get(reason, 0) + 1
            continue
        g["applied"] += 1
        g["replaced_decisions"] += len(targeted)
        recipients = {core.who(t, engine)["subject"] for t in targeted}
        o, b = final_state(p["original"]), final_state(p["branch"])
        for sid in subjects(engine, o):
            x, y = engine.outcome(o, sid).get(metric), engine.outcome(b, sid).get(metric)
            for name in ("recipients" if sid in recipients else "peers", "system"):
                c = g[name]
                c["subjects"] += 1
                c["changed"] += x != y
                if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                    c["sum"] += float(y) - float(x)
                    c["n"] += 1
    out = []
    for g in groups.values():
        for name in ("recipients", "peers", "system"):
            c = g[name]
            c["mean_difference"] = round(c.pop("sum") / c["n"], 4) if c["n"] else None
            c.pop("n")
        out.append(g)
    return out


def by_condition(rows: List[Dict]) -> List[Dict]:
    """Rows labelled by their whole world configuration (an experiment without agents): the outcomes
    table then shows each condition, not one pooled 'none'."""
    return [{**r, "agent": ", ".join(f"{k}={v}" for k, v in sorted(r["config"].items()) if k != "seed") or r["agent"]}
            for r in rows]


def coupling_statement(engine: ModuleType, checks: List[Dict]) -> str:
    """Worlds paired by seed are not therefore counterfactually coupled: established only where the
    scenario's closed-form oracle passed for every world (E7), otherwise assumed."""
    e7 = next((c for c in checks if c["check"].startswith("E7")), None)
    if e7 and e7["status"] == "passed":
        return ("established: the scenario's closed-form oracle passed for every complete world (E7) - the "
                "same seed is the same population under every condition")
    return ("assumed, not established: worlds are paired by seed; whether the same seed gives the same population "
            "and the same disturbances under every condition depends on the scenario's keyed draws (see "
            "docs/random-streams.md) - no oracle checked it here")


def analysis_spec(exp: Experiment) -> Optional[Dict]:
    """The analysis as fixed in the experiment file, with its digest."""
    if not exp.analysis:
        return None
    spec = exp.analysis.model_dump()
    return {**spec, "_digest": core.digest(spec)}


def outcome_lines(table: List[Dict]) -> List[str]:
    """The outcomes per agent - every measure in its own terms (rate or mean with
    its 95 % interval by bootstrap over seeds, range, or counts); safety measures first."""
    if not table:
        return []
    lines = ["Outcomes per agent (original worlds, every patient) - synthetic, no clinical evidence.",
             "Estimand: the mean (a rate: the share) over patients - patient-weighted - among patients with a",
             "value (n of all patients; a time never reached is missing, not zero). 95 % interval: bootstrap",
             "over seeds (the patients of one seed share a world); 'seeds': the seeds contributing a value;",
             f"'-' with fewer than two; marked (few seeds) below {FEW_SEEDS} - too few for robust inference.", "",
             "| Agent | Measure | Safety | Better | n | seeds | Value |", "|---|---|---|---|---|---|---|"]
    for t in table:
        unit = f" {t['unit']}" if t.get("unit") else ""
        if "rate" in t:
            value = f"{t['true']}/{t['n']} = {t['rate']} {t.get('ci95_seeds') or '-'}"
        elif "counts" in t:
            value = ", ".join(f"{k}: {v}" for k, v in t["counts"].items())
        else:
            value = (f"mean {t['mean']}{unit} {t.get('ci95_seeds') or '-'} (min {t['min']}, max {t['max']})"
                     if t["n"]
                     else "never reached")
        lines.append(f"| {t['agent']} | {t['metric']} | {'yes' if t['safety'] else ''} | {t['better'] or ''} | "
                     f"{t['n']}/{t['patients']} | {t.get('seeds', '')}"
                     f"{' (few seeds)' if t.get('seeds') is not None and t['seeds'] < FEW_SEEDS else ''} | {value} |")
    return lines


def educational_keys(s: Dict) -> List[str]:
    """Which explanations this summary needs - from its content only."""
    keys = ["paired_seeds", "estimand_patient"]
    comp = s.get("comparisons") or {}
    if comp.get("estimand") == "seed_weighted":
        keys.append("estimand_seed")
    keys += ["bootstrap_interval", "single_experiment"]
    cs = (comp.get("primary") or []) + (comp.get("exploratory") or []) + (comp.get("primary_by_world") or [])
    if cs:
        keys.append("favours_rule")
    if any(c.get("degenerate") or c.get("zero_width") for c in cs):
        keys.append("degenerate")
    if any(c.get("few_seeds") for c in cs) or any((t.get("seeds") or 0) < FEW_SEEDS for t in s.get("outcomes") or []):
        keys.append("few_seeds")
    if any(c.get("incomplete_worlds") or c.get("only_agent") or c.get("only_reference") or c.get("bounds")
           for c in cs) or s.get("complete_worlds", s.get("worlds")) != s.get("worlds"):
        keys.append("missing")
    if any(c.get("bounds") for c in cs):
        keys.append("bounds")
    if len(((comp.get("multiplicity") or {}).get("family")) or []) > 1:
        keys.append("multiplicity")
    return keys + ["causal"]


def markdown(s: Dict, educational: bool = False, renderer: Optional[Dict] = None) -> str:
    """The summary report. educational: adds 'How to interpret this report' (opt-in);
    renderer: the identity of a later Planspiel rendering a saved summary. The
    numbers, warnings and decisions are the same in both modes."""
    lines = [f"# Experiment {s['experiment']}", "",
             f"Engine {s['engine'].get('source_digest') or '(no source digest)'} - commit "
             f"{s['engine']['commit'] or 'unknown (no git)'} (dirty: {s['engine']['dirty']}), Gleitzeit "
             f"{s['engine']['gleitzeit']['version']} {s['engine']['gleitzeit'].get('commit') or ''}.",
             f"Scenario {s['scenario']['name']} {s['scenario']['version']} ({s['scenario']['module']}).",
             f"{s['worlds']} original worlds ({s.get('complete_worlds', s['worlds'])} complete), "
             f"{s['gleitzeit_runs']} Gleitzeit runs, {s['wall_total_s']} s.", "",
             "| Check | status | n | passed | 95 % CI |", "|---|---|---|---|---|"]
    for c in s["checks"]:
        lines.append(f"| {c['check']} | {c.get('status', '')} | {c['n']} | {c['passed']} | {c['wilson95']} |")
    envs = s.get("environments")
    if envs is not None:
        lines += ["", f"Execution environments in the records: {len(envs)}" +
                  (" - MORE THAN ONE: the runs did not all run with the same interpreter, platform, dependencies "
                   "or Gleitzeit source (replay is still checked by the engine's source digest)" if len(envs) > 1 else "")]
    lines += ["", f"Contention: {s['contention_events']} allocations of a shared resource with competing patients.",
              ""]
    lines += outcome_lines(s["outcomes"])
    if s.get("comparisons"):
        lines += stats.lines(s["comparisons"], s.get("analysis"))
    cond = s.get("conditions")
    if cond:
        lines += ["", f"Conditions compared: {cond['axis']} against {cond['reference']}, paired by seed - one "
                  "comparison per combination of the other world axes, never pooled across them."]
        for st in cond["strata"]:
            label = ", ".join(f"{k}={v}" for k, v in st["stratum"].items()) or "(no other axis)"
            lines += ["", f"### {label}"]
            lines += stats.lines(st, s.get("analysis"))
    if s.get("coupling"):
        lines += ["", f"Counterfactual coupling: {s['coupling']}."]
    lines += ["",
              "Wall times are measured under load (runs share the workers) - the ratios of decision moments",
              "and agent calls are the robust measure. Complete pairs only; 'k': the decision moment a",
              "requested depth landed on (clipped to the original's first run). Recorded bytes: the",
              "simulation's serialized records and states - not Gleitzeit's storage.", "",
              "| Depth | k | n | full rerun: moments / agent calls / s | replay branch: moments run / agent calls / s "
              "| branch / full: moments, agent calls, s | playback: s |",
              "|---|---|---|---|---|---|---|"]
    for e in s["efficiency"]:
        f, b, p, r = e["full_rerun"], e["replay_branch"], e["playback"], e["branch_over_full"]
        lines.append(f"| {e['depth']} | {e.get('after_decision', '')} | {e['n']} | {f['moments']} / {f['agent_calls']} / {f['wall_s']} | "
                     f"{b['moments']} / {b['agent_calls']} / {b['wall_s']} | "
                     f"{r['moments']}, {r['agent_calls']}, {r['wall_s']} | {p['wall_s']} |")
    if s.get("interventions"):
        lines += ["", "Action-level interventions - descriptive, no interval (the estimand's inference is not yet "
                  "validated): after decision k, the next decision replaced by the action, the agent's policy "
                  "continuing. Per world: failed (original or branch incomplete), not eligible (the targeted "
                  "deciders were not due), rejected (the scenario refused the action in that state), applied. "
                  "Over the applied worlds, the replay branch against the original: the recipients (whose "
                  "decision was replaced), their peers (everyone else - interference) and the whole system. "
                  "'all' and one decider are different interventions. An effect over the applied worlds is "
                  "conditional on the intervention being applied - with rejections it can differ from the "
                  "effect of attempting it; keep the denominators. No intervals: ADEMP 3 tested intervals for "
                  "intervention effects only under its own data-generating mechanisms "
                  "(docs/validation/conditions.md) - a scenario is not one of them.", "",
                  "| Agent | World | After decision | Unit | Action | Worlds | Failed / not eligible / rejected / "
                  "applied | Recipients: changed, mean diff. | Peers: changed, mean diff. | System: mean diff. |",
                  "|---|---|---|---|---|---|---|---|---|---|"]

        def cell(c):
            md = c["mean_difference"]
            return f"{c['changed']} of {c['subjects']}, {md if md is not None else '-'}"
        for g in s["interventions"]:
            world = ", ".join(f"{k}={v}" for k, v in sorted((g.get("world") or {}).items())) or "-"
            md = g["system"]["mean_difference"]
            lines.append(f"| {g['agent']} | {world} | {g['after_decision']} | {g['decider']} | "
                         f"`{json.dumps(g['action'])}` | {g['worlds']} | {g['failed']} / {g['not_eligible']} / "
                         f"{g['rejected']} / {g['applied']} | {cell(g['recipients'])} | {cell(g['peers'])} | "
                         f"{g['metric']}: {md if md is not None else '-'} |")
        reasons = [(g, r, n) for g in s["interventions"] for r, n in g["reasons"].items()]
        if reasons:
            lines += ["", "Rejected interventions - the scenario's reasons:"]
            lines += [f"- {g['agent']} after {g['after_decision']}, `{json.dumps(g['action'])}`: {r} ({n})"
                      for g, r, n in reasons]
    unverified = s.get("unverified_runs", [])
    counts = (s.get("verification") or {}).get("counts")
    if counts:
        detail = (f"graph not verified {counts['graph_not_verified']}, evidence: mismatch "
                  f"{counts['evidence_mismatch']}, pending {counts['evidence_pending']}, unavailable "
                  f"{counts['evidence_unavailable']}")
        if unverified:
            lines += ["", f"{counts['runs']} Gleitzeit runs - {len(unverified)} NOT verified ({detail}); see E6. "
                      "A run is verified only when both its history (graph) and its evidence match their seals."]
        else:
            lines += ["", f"{counts['runs']} Gleitzeit runs - each verified by Gleitzeit: its history (graph) and "
                      "its evidence against its seals (shallow: the records' digests). Gleitzeit archives and "
                      "exports them (PROV / RO-Crate)."]
    elif unverified:
        lines += ["", f"{len(s['runs'])} Gleitzeit runs - {len(unverified)} NOT verified by Gleitzeit "
                  "(history against its seal); see E6."]
    else:
        lines += ["", f"{len(s['runs'])} Gleitzeit runs - each verified by Gleitzeit (history against its seal); "
                  "Gleitzeit archives and exports them (PROV / RO-Crate)."]
    a = s.get("model_agreement")
    if a:
        lines += ["", f"Model agents - measured, not checked: of {a['complete']} complete branch / full-rerun pairs "
                  f"({a['pairs']} run), {a['branch_equals_full_rerun']} ended in the same state; same policy: "
                  f"{a['same_policy_equals_original']} of {a['same_policy_pairs']} branches ended as the original. "
                  "A model's fresh run may legitimately differ."]
    for c in s["checks"]:
        for x in c["failures"]:
            lines.append(f"- FAIL {c['check']}: {x}")
    lines += explain.references(s["engine"], [
        (explain.FOUNDATIONS, None, "Statistical foundations"),
        (explain.VALIDATION, None, "Validation results and validated conditions"),
        (explain.STATS_CODE, None, "Statistical implementation")])
    lines += [""] + explain.renderer_note(s["engine"], renderer)
    if educational:
        lines += explain.interpretation(educational_keys(s), s["engine"])
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run a Planspiel experiment.")
    parser.add_argument("experiment", help="the experiment's YAML file")
    parser.add_argument("--out", default=None)
    parser.add_argument("--educational", action="store_true",
                        help="also write summary-educational.md - the report with 'How to interpret this "
                             "report' (same numbers; regenerate later with python -m planspiel.report)")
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
    if args.educational:
        with open(os.path.join(out, "summary-educational.md"), "w") as f:
            f.write(markdown(summary, educational=True))
    print(markdown(summary, educational=args.educational))
    # a check not executed (no case) fails too: zero comparisons are no evidence
    failed = [c for c in summary["checks"] if c["status"] != "passed"]
    sys.exit(1 if failed else 0)
