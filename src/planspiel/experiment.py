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
import re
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

from . import core, resources
from .identity import engine_identity
# the analysis of the worlds - its own module and fingerprint (decision 0028); re-exported here,
# the public interface of planspiel.experiment is unchanged
from .analysis import (FEW_SEEDS, analyse, analysis_spec, by_condition, coupling_statement,  # noqa: F401
                       educational_keys, final_state, intervention_effects, markdown, outcome_lines, outcomes,
                       seed_interval, wilson)
from .scenarios import DEFAULT, TYPES, contract, deciding, load, policies, switch_problem
from .stats import COMPARED


# ---------------------------------------------------------------- the experiment description

PREVIEW_SEEDS = 2                 # a preview (F1): its seeds, moments per world, and one Gleitzeit run per world
PREVIEW_MAX_MOMENTS = 30
TRUNCATED = "truncated"           # a preview world that did not end in its one run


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
    # descriptive metadata - it travels with the experiment (experiment.yaml, the summary, the report);
    # it is not part of any identity and changes nothing that runs
    description: Optional[str] = None
    research_question: Optional[str] = None
    authors: List[str] = []
    tags: List[str] = []
    scenario: str = DEFAULT
    seeds: Union[SeedRange, List[int]]
    worlds: Dict[str, List[Any]] = {}          # the scenario's WORLD axes -> values
    parameters: Dict[str, List[Any]] = {}      # a declarative model's parameters -> values: more world axes
                                               # (sensitivity analysis); each world's values in its scenario
    # varied parameters that a declared policy reads: the policy keeps the model's default (blinded) while
    # the world varies - refused unless acknowledged here, by name; recorded with the run (F5, 0.5.4)
    fixed_policy_parameters: List[str] = []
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
    # a preview (F1, 0.5.4): at most PREVIEW_SEEDS seeds and PREVIEW_MAX_MOMENTS moments per world, exactly one
    # Gleitzeit run per world (no continuation), no branching or interventions; a world that does not end in
    # it is "truncated", and no inferential comparison is drawn
    preview: bool = False
    options: Optional[Dict] = None             # a model agent's sampling settings
    analysis: Optional[Analysis] = None
    evidence_timeout_s: float = Field(default=150.0, ge=0)   # E6: how long to wait for runs to be sealed

    @model_validator(mode="after")
    def _a_preview(self):
        if not self.preview:
            return self
        if "max_runs" in self.model_fields_set and self.max_runs != 1:
            raise ValueError(f"max_runs {self.max_runs}: a preview has exactly one Gleitzeit run per world")
        self.max_runs = 1
        seeds = self.seed_list()
        if len(seeds) > PREVIEW_SEEDS:
            raise ValueError(f"a preview has at most {PREVIEW_SEEDS} seeds, not {len(seeds)}")
        if self.max_moments > PREVIEW_MAX_MOMENTS:
            raise ValueError(f"a preview has at most {PREVIEW_MAX_MOMENTS} moments per world, not {self.max_moments}")
        if self.branching or self.interventions:
            raise ValueError("a preview has no branching or interventions")
        return self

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
        if self.fixed_policy_parameters and not self.parameters:
            raise ValueError("fixed_policy_parameters: only for parameters this experiment varies (parameters:)")
        if self.parameters:
            from .model import policy_parameters
            from .model.compile import parameter_problem
            declared = (getattr(engine, "MODEL", None) or {}).get("params")
            if declared is None:
                raise ValueError(f"parameters: scenario {self.scenario!r} is not a declarative model - vary a "
                                 "procedural scenario through its WORLD axes")
            for name, values in self.parameters.items():
                if name in engine.WORLD:
                    raise ValueError(f"parameters: {name!r} is a world axis of the scenario - give it in worlds")
                if not isinstance(values, list) or not values:
                    raise ValueError(f"parameters: {name!r} - a non-empty list of values")
                _unique(f"parameter {name!r}", values)
                for v in values:
                    problem = parameter_problem(declared, {name: v})
                    if problem:
                        raise ValueError(f"parameters: {problem}")
            readers = policy_parameters(engine.MODEL)
            conflicting = sorted(set(self.parameters) & set(readers))
            _unique("fixed_policy_parameters", self.fixed_policy_parameters)
            for name in self.fixed_policy_parameters:
                if name not in declared:
                    raise ValueError(f"fixed_policy_parameters: {name!r} is not a parameter of the model")
                if name not in conflicting:
                    raise ValueError(f"fixed_policy_parameters: {name!r} is not both varied here and read by a "
                                     "declared policy - list only those")
            for name in conflicting:
                if name not in self.fixed_policy_parameters:
                    raise ValueError(
                        f"parameters: {name!r} is varied, and declared polic{'ies' if len(readers[name]) > 1 else 'y'} "
                        f"{', '.join(readers[name])} read{'' if len(readers[name]) > 1 else 's'} it - a declared policy "
                        f"keeps the model's default ({declared[name]!r}) while the world takes the varied value. To run "
                        f"it like that, acknowledge it: fixed_policy_parameters: [{name}] (recorded with the run)")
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
            axes = self.axes(engine)
            if ax not in axes:
                raise ValueError(f"analysis.compare.axis {ax!r} - scenario {self.scenario!r} has {sorted(axes)}")
            values = self.parameters.get(ax) or self.worlds.get(ax, [axes[ax]["default"]])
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
        ids = [world_id(c, a, self.axes(engine)) for c in configs for a in self.agents_or_none()]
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

    def scenario_arg(self):
        """What the Gleitzeit tasks receive as their scenario: a module name - or, for a carried
        declarative model ('model:<path>'), the canonical spec itself, so every task in every process
        gets the model with its input (the worker has no file and imports nothing)."""
        return self.engine().MODEL if self.scenario.startswith("model:") else self.scenario

    def seed_list(self) -> List[int]:
        return list(self.seeds) if isinstance(self.seeds, list) else list(range(self.seeds.start, self.seeds.stop))

    def axes(self, engine=None) -> Dict[str, Dict]:
        """The world axes: the scenario's WORLD, then the varied parameters (only those given)."""
        engine = engine or self.engine()
        declared = (getattr(engine, "MODEL", None) or {}).get("params") or {}
        return {**engine.WORLD, **{p: {"short": p, "default": declared.get(p), "parameter": True}
                                  for p in self.parameters}}

    def world_configs(self) -> List[Dict]:
        """{"seed": s, <axis>: value, ...} for every seed and combination of the
        axes' values (an axis not given: its default; varied parameters included); combinations the
        scenario calls redundant are left out."""
        engine = self.engine()
        all_axes = self.axes(engine)
        axes = list(all_axes)
        values = [self.parameters[a] if a in self.parameters else self.worlds.get(a, [all_axes[a]["default"]])
                  for a in axes]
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
    def __init__(self, exp: Experiment, snapshot: Optional[str] = None, submissions: Optional[str] = None):
        from .branch import encounter_from
        from .workflow import encounter
        self.exp, self.encounter, self.encounter_from, self.replay = exp, encounter, encounter_from, self._replay
        self.engine = exp.engine()
        self.gate = asyncio.Semaphore(exp.concurrency)
        self.rows: List[Dict] = []
        self.snapshot = snapshot           # a Studio snapshot's hash: an input of every world's first run
        self.submissions = submissions     # a file: every submission noted when sent and when it has its id
        self._seq = 0

    def _note(self, entry: Dict) -> None:
        """One line of the submission record (F6/F7): written and flushed to disk at once, so that whoever
        must cancel this experiment's runs knows them - also when the runner is stopped."""
        if not self.submissions:
            return
        with open(self.submissions, "a") as f:
            f.write(json.dumps({**entry, "at": time.time()}) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def _recorded(self, kind: str):
        """(seq, submitted, collected): note a submission before it is sent - durable before the request
        leaves (GB-4) - its id once Gleitzeit gives it, and how the wait for it ended ("timeout": the runner
        gave up after its wait; the run may still be going). A 'submitting' without its id is a submission
        whose outcome is not known."""
        self._seq += 1
        seq = self._seq
        self._note({"event": "submitting", "seq": seq, "kind": kind})
        return (seq, lambda wid: self._note({"event": "submitted", "seq": seq, "workflow_id": wid}),
                lambda wid, status: self._note({"event": "collected", "seq": seq, "workflow_id": wid,
                                                "status": status}))

    async def _submit(self, fn, *args):
        kwargs = {"snapshot": self.snapshot} if self.snapshot and fn is self.encounter else {}
        async with self.gate:
            t0 = time.perf_counter()
            from . import branch
            # the configured Gleitzeit (GLEITZEIT_API_URL) explicitly - Gleitzeit 0.5.8's builder ignores it
            # and goes to localhost:8000 (F12) - and the run's id recorded as soon as it exists (F6)
            seq, submitted, collected = self._recorded(getattr(fn, "name", None) or getattr(fn, "__name__", "workflow"))
            try:
                run = await branch.submit_and_collect(fn.to_dict(*args, **kwargs), timeout=3600, submitted=submitted,
                                                      collected=collected)
            except branch.SubmissionOutcomeUnknown as exc:
                self._note({"event": "outcome_unknown", "seq": seq, "error": str(exc)[:500]})
                raise                                  # never sent again - the world is incomplete, said why
            except Exception as exc:
                self._note({"event": "failed", "seq": seq, "error": f"{type(exc).__name__}: {exc}"[:500]})
                raise
            return run, time.perf_counter() - t0

    async def _replay(self, of, definition):
        from . import branch
        seq, submitted, collected = self._recorded("replay")
        try:
            return await branch.replay(of, definition, submitted=submitted, collected=collected)
        except branch.SubmissionOutcomeUnknown as exc:
            self._note({"event": "outcome_unknown", "seq": seq, "error": str(exc)[:500]})
            raise
        except Exception as exc:
            self._note({"event": "failed", "seq": seq, "error": f"{type(exc).__name__}: {exc}"[:500]})
            raise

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
                if e.preview:
                    return runs, steps, sum(walls), (f"{TRUNCATED}: the preview's one Gleitzeit run of at most "
                                                     f"{e.max_moments} moments ended before the world did")
                return runs, steps, sum(walls), f"the world did not end within {len(runs)} runs (max_runs)"
            try:
                run, wall = await self._submit(self.encounter_from, state, agent, run.workflow_id,
                                               state["decisions"], core.digest(state), "continuation", e.options,
                                               e.max_moments, e.scenario_arg())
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
                                       e.max_moments, e.scenario_arg(), world_of(cfg))
        start = (run.results.get("admit") or {}).get("state")
        if start is None:
            return self._record(world_id(cfg, agent, self.exp.axes(self.engine)), cfg, agent, "original", [run], None, [],
                                wall, f"run {run.workflow_id}: {run.status} - no start state")
        runs, steps, wall, problem = await self._follow(run, e.cast_of(agent), wall, start)
        row = self._record(world_id(cfg, agent, self.exp.axes(self.engine)), cfg, agent, "original", runs, start, steps, wall,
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
                                            e.max_moments, e.scenario_arg(), world_of(cfg))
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
                                       e.max_moments, e.scenario_arg(), world_of(cfg))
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
               # a preview world that did not end in its one run (F1): not completed - truncated
               "truncated": bool(problem and problem.startswith(TRUNCATED)),
               "start_hash": core.digest(start) if start is not None else None,
               "final_hash": core.digest(final) if final is not None else None,
               "moments": len(records), "agent_calls": sum(len(r["decided"]) for r in records),
               "executed_moments": len(records),           # a replay: without those Gleitzeit reused
               "executed_agent_calls": sum(len(r["decided"]) for r in records),
               # the simulation's records and states, serialized - not Gleitzeit's storage
               # (Redis, archive), which holds them with every task's inputs and metadata
               "recorded_bytes": len(core.canonical(records)) + sum(len(core.canonical(s["state"])) for s in steps),
               # varied parameters: the effective model of this world - the declared one with this world's
               # values - by its digest (each world's scenario_hash in every record covers it too)
               **({"model_digest": core.digest({**self.engine.MODEL, "params": {
                   **self.engine.MODEL["params"], **{k: cfg[k] for k in self.exp.parameters}}})}
                  if self.exp.parameters else {}),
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

DUPLICATE_SUBMISSION_NOTE = (
    "intended execution: Gleitzeit 0.5.8's client may send a submission again when the first attempt times out "
    "(its known limitation F18), so a workflow can run twice - these counts are what the runner intends, not a "
    "guaranteed maximum under submission failures")


def _model_roles(exp: "Experiment", spec: str) -> int:
    """How many deciding roles of a world with `spec` are played by model agents (each decision a model call)."""
    cast = exp.cast_of(spec)
    parts = list(cast.values()) if isinstance(cast, dict) else [cast]
    return sum(0 if deterministic(p) else 1 for p in parts)


def execution_bound(exp: "Experiment", engine: Optional[ModuleType] = None) -> Dict:
    """An upper bound of what the runner may do for `exp` (F2, 0.5.4) - computed from the experiment alone,
    nothing is run. Counts every job the runner can start - originals; per branched original, per depth and
    per alternative (its own agent first: the convergence branch), a replay branch and a full rerun; per
    intervention original, per depth and per action, a replay and a full rerun - each with up to max_runs
    Gleitzeit runs (its continuations), each run up to max_moments decision moments, each moment up to one
    decision per subject per deciding role, with the population of each configuration. Distinguishes the
    submitted workflows (Gleitzeit runs), the logical decisions, and the provider requests (decisions by model
    agents - each a model call). A bound that cannot be given is "unknown", with the reason."""
    from .scenarios import deciding
    engine = engine or exp.engine()
    roles = deciding(engine)
    default_pop = ((getattr(engine, "WORLD", {}) or {}).get("patients") or {}).get("default") \
        or (getattr(engine, "MODEL", None) or {}).get("subjects")
    jobs = {"originals": 0, "branch_replays": 0, "branch_reruns": 0, "intervention_replays": 0,
            "intervention_reruns": 0}
    decisions, requests, unknown = 0, 0, []
    populations = []
    for cfg in exp.world_configs():
        pop = cfg.get("patients", default_pop)
        populations.append(pop)
        for agent in exp.agents_or_none():
            specs = [("originals", agent)]
            b, iv = exp.branching, exp.interventions
            if b and agent in b.of_agents:
                for _ in b.depths:
                    for alt in [agent] + [a for a in b.alternatives if a != agent]:
                        specs += [("branch_replays", f"{agent}>{alt}@1"), ("branch_reruns", f"{agent}>{alt}@1")]
            if iv and agent in iv.of_agents:
                for _ in iv.depths:
                    for _a in iv.actions:
                        specs += [("intervention_replays", agent), ("intervention_reruns", agent)]
            for kind, spec in specs:
                jobs[kind] += 1
                if pop is None or not roles:
                    continue
                per_job = exp.max_runs * exp.max_moments * int(pop)
                decisions += per_job * len(roles)
                requests += per_job * _model_roles(exp, spec)
    total_jobs = sum(jobs.values())
    if roles and any(p is None for p in populations):
        unknown.append("the scenario's population per world is not declared (no 'patients' axis or default)")
    informants = hasattr(engine, "informant")
    out = {"jobs": jobs, "worlds": jobs["originals"], "max_runs": exp.max_runs, "max_moments": exp.max_moments,
           "deciding_roles": roles, "population_per_configuration": populations,
           "submitted_workflows_at_most": total_jobs * exp.max_runs,
           "decision_moments_at_most": total_jobs * exp.max_runs * exp.max_moments,
           "logical_decisions_at_most": "unknown" if unknown else decisions,
           "provider_requests_at_most": "unknown" if (unknown or informants) else requests,
           "unknown": unknown + (["informants answer through models: their requests are not bounded here"]
                                 if informants else []),
           "intended_execution": DUPLICATE_SUBMISSION_NOTE}
    return out


def analysis_of(exp: "Experiment", rows: List[Dict], pairs: List[Dict], engine: ModuleType, checks: List[Dict]) -> Dict:
    """The summary's analysis entries; a preview's worlds are descriptive only (F1): outcomes, no
    comparison, no conditions, no intervention effects - nothing inferential is drawn from a preview."""
    if exp.preview:
        out = analyse(exp.model_copy(update={"analysis": None}), rows, [], engine, checks)
        return {**out, "comparisons": None, "conditions": None, "interventions": []}
    return analyse(exp, rows, pairs, engine, checks)


def recorded_variation(exp: "Experiment") -> Dict:
    """What the summary (checks.json) records of the parameter variation: the varied parameters and the
    acknowledgement that declared policies keep their defaults (F5) - experiment.yaml has both as given."""
    return {**({"parameters": exp.parameters} if exp.parameters else {}),
            **({"fixed_policy_parameters": exp.fixed_policy_parameters} if exp.fixed_policy_parameters else {})}


async def run_experiment(exp: Experiment, out: str, snapshot: Optional[str] = None,
                         submissions: Optional[str] = None) -> Dict:
    """snapshot: the hash of the Studio snapshot (model + experiment + identities) this experiment was
    approved for - an input of every world's first Gleitzeit run, and in the summary."""
    from .branch import history, task_results, verification_counts, verify_runs
    runner = Runner(exp, snapshot, submissions)
    engine = runner.engine
    t_start = time.perf_counter()
    configs = exp.world_configs()
    originals = await asyncio.gather(*(runner.guarded(runner.world(c, a), world_id(c, a, exp.axes(engine)), c, a,
                                                      "original") for c in configs for a in exp.agents_or_none()))

    jobs = branch_jobs(originals, exp.branching) + intervention_jobs(originals, exp.interventions)
    to_branch = {j["original"]["id"]: j["original"] for j in jobs}
    # E3 before: what the originals that will be branched look like now
    async def graph_state(wid):
        # the graph only: the evidence's state may move on (pending -> sealed) without any change
        try:
            h = await history(wid)
            return {"graph": h["graph"], "versions": h["versions"]}, core.digest(await task_results(wid))
        except Exception as e:  # noqa: BLE001 - E3 reports it
            return {"graph": {"verified": None}, "error": f"{type(e).__name__}: {e}"}, None

    before = {i: await graph_state(o["runs"][0]) for i, o in to_branch.items()}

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
    after = {i: await graph_state(o["runs"][0]) for i, o in to_branch.items()}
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
    found = analysis_of(exp, rows, pairs, engine, ev["checks"])      # the analysis (analysis.py)
    summary = {"experiment": exp.name, **({"snapshot": snapshot} if snapshot else {}),
               "engine": engine_identity(), "scenario_identity": scenario_identity(engine),
               "scenario": {"module": engine.__name__, "name": engine.SCENARIO.get("name"),
                            "version": engine.SCENARIO.get("version")},
               # a carried declarative model: the model itself (data, no code) - what Studio and a
               # later reader replay; its digest is in scenario_identity
               **({"scenario_model": engine.MODEL} if getattr(engine, "CARRIED", False) else {}),
               "metadata": {k: getattr(exp, k) for k in ("description", "research_question", "authors", "tags")
                            if getattr(exp, k)},
               **recorded_variation(exp),
               "outcomes": found["outcomes"],
               "worlds": len(originals),
               **({"preview": {"truncated_worlds": sum(1 for o in originals if o.get("truncated")),
                               "runs_per_world": 1, "max_moments": exp.max_moments,
                               "inference": "none - a preview is descriptive only"}} if exp.preview else {}),
               "complete_worlds": sum(1 for o in originals if o["ok"]),
               "analysis": found["analysis"],
               "comparisons": found["comparisons"],
               "conditions": found["conditions"],
               "coupling": found["coupling"],
               "gleitzeit_runs": sum(len(r["runs"]) for r in rows), "wall_total_s": wall_total,
               "checks": ev["checks"], "contention_events": competed, "efficiency": ev["efficiency"],
               "model_agreement": ev["model_agreement"], "environments": environments,
               "interventions": found["interventions"],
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



def frozen_problems(frozen: Dict, raw: Dict) -> List[str]:
    """F3: the runner's own check, before it submits anything - the code running now is the code the Studio
    snapshot froze, and the model file is the snapshot's model (by digest)."""
    from .identity import frozen_differences
    problems = frozen_differences(frozen)
    scenario = str(raw.get("scenario", ""))
    if frozen.get("model_digest") and scenario.startswith("model:"):
        import json as _json
        with open(scenario[len("model:"):]) as f:
            if core.digest(_json.load(f)) != frozen["model_digest"]:
                problems.append("model: the model file is not the snapshot's model")
    return problems


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="Run a Planspiel experiment.")
    parser.add_argument("experiment", help="the experiment's YAML file")
    parser.add_argument("--out", default=None)
    parser.add_argument("--educational", action="store_true",
                        help="also write summary-educational.md - the report with 'How to interpret this "
                             "report' (same numbers; regenerate later with python -m planspiel.report)")
    parser.add_argument("--allow-dirty", action="store_true",
                        help="run with uncommitted changes - the runs then cannot be replayed later "
                             "(only their hash is recorded, not the changes): for trials, not results")
    parser.add_argument("--snapshot", default=None,
                        help="the hash of the Studio snapshot this experiment was approved for (Studio passes "
                             "it): an input of every world's first run, in experiment.yaml and the summary")
    parser.add_argument("--submissions", default=None,
                        help="a file every Gleitzeit submission is noted in - before it is sent, and with its "
                             "run id once Gleitzeit gives it (Studio passes it, to cancel a preview's runs)")
    parser.add_argument("--frozen-identity", default=None,
                        help="a JSON file with the code identity a Studio snapshot froze (Studio passes it): "
                             "checked before anything is submitted - on a difference nothing runs (exit 3)")
    args = parser.parse_args(argv)
    if args.snapshot is not None and not re.fullmatch(r"sha256:[0-9a-f]{64}", args.snapshot):
        sys.exit("--snapshot: a snapshot hash, sha256:<64 hex digits>")
    identity_now = engine_identity()
    if identity_now["dirty"] and not args.allow_dirty:
        sys.exit("the simulator has uncommitted changes - runs recorded now could not be replayed "
                 "later with the same code. Commit first, or --allow-dirty for a trial.")
    with open(args.experiment) as f:
        raw = yaml.safe_load(f)
    if str(raw.get("scenario", "")).startswith("model:"):       # a model file: relative to the experiment file
        path = raw["scenario"][len("model:"):]
        if not os.path.isabs(path):
            raw["scenario"] = "model:" + os.path.join(os.path.dirname(os.path.abspath(args.experiment)), path)
    if args.frozen_identity:
        import json as _json
        with open(args.frozen_identity) as f:
            problems = frozen_problems(_json.load(f), raw)
        if problems:
            print("Not run - the code is not the code the snapshot froze; a new snapshot is needed:", file=sys.stderr)
            for p in problems:
                print("  " + p, file=sys.stderr)
            sys.exit(3)                              # nothing submitted, nothing written
    exp = Experiment.model_validate(raw)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = args.out or os.path.join("experiments", "out", f"{exp.name}-{stamp}")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "experiment.yaml"), "w") as f:
        yaml.safe_dump({**raw, "_engine": engine_identity(), **({"_snapshot": args.snapshot} if args.snapshot else {})},
                       f, sort_keys=False)
    summary = asyncio.run(run_experiment(exp, out, args.snapshot, args.submissions))
    if args.educational:
        with open(os.path.join(out, "summary-educational.md"), "w") as f:
            f.write(markdown(summary, educational=True))
    print(markdown(summary, educational=args.educational))
    # a check not executed (no case) fails too: zero comparisons are no evidence
    failed = [c for c in summary["checks"] if c["status"] != "passed"]
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
