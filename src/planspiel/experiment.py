#!/usr/bin/env python3
"""
Batch experiments in Gleitzeit - the runner for the pilot (P0.6).

    python -m planspiel.experiment experiments/pilot-smoke.yaml [--out DIR]

An experiment (YAML, checked by the pydantic model `Experiment` below):

    name: pilot-smoke
    scenario: illness_x                  # a scenario of the package, or any importable module
    seeds: {start: 0, stop: 10}          # or a list: seeds: [3, 7, 11]
    worlds:                              # the scenario's WORLD axes; every combination is one world
      patients: [1, 2]                   # configuration; an axis left out takes its default
      spacing_min: [30, 0]               # 0: patients arrive together (they compete for the scanner)
      scan_2_units: [1, 2]
    agents: [scan_now, scan_12h, no_scan]  # the scenario's scripted policies or ollama:<model>;
                                         # each world x each agent = one original run
    branching:                           # optional, per original run of these agents
      of_agents: [scan_now]
      depths: [0.2, 0.5, 0.8]            # fraction of the original's decision moments
      alternatives: [no_scan]            # the original's own policy is added (convergence)
    interventions:                       # optional: action-level - one decision replaced, the policy
      of_agents: [scan_now]              # continuing (agent "A!k=<action>", do(A_k+1 = a))
      depths: [0.5]
      actions: [{action: "order_scan_2"}]  # each checked against the role's action form
      decider: all                       # all deciders due at k+1, or the first only
    analysis:                            # optional, fixed before the run (stats.py)
      primary: grade_1
      compare: [scan_now, no_scan]       # reference first - or {axis, reference} without agents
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
  E2 branch vs. full rerun per original, depth k, alternative B: the branch starts fresh
                           from the original's verified state after k (a checkpoint
                           branch, agent "A>B@k" - no replay, no prefix submitted); it
                           must share decisions 1..k with the original, its suffix must
                           be fresh (no reused task), a requested branch that cannot be
                           placed fails visibly; with scripted agents only (deterministic) it must end
                           where a fresh full run of "A>B@k" ends, and with B = A in the
                           original's state. With a model agent a fresh run may
                           legitimately differ (sampling; temperature 0 is no proof of
                           a provider's determinism): how often they agree is
                           measured and reported, not checked
  E3 isolation             the original's records and verified history are the
                           same before and after its branches
  E4 efficiency            per method (full rerun, checkpoint branch, playback), descriptive: wall
                           time, decision moments and agent calls newly executed (a
                           branch's inherited moments 1..k counted zero times), the simulation's
                           serialized records and states (not Gleitzeit's storage);
                           complete pairs only
  E5 invariants            every run: the scenario's invariants_always(state) hold at
                           the start and after every decision, its invariants(final)
                           on the finished world (illness_x: never more scans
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
  checks.json       every check with its id, scope and status (passed / failed / not executed / not applicable), n, passed, failures, affected
  summary.md        the tables
"""
import argparse
import copy
import contextvars
import re
import asyncio
import itertools
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from types import ModuleType
from typing import Any, Dict, List, Literal, Optional, Tuple, Union

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_serializer, model_validator

from . import core, resources
from .identity import engine_identity
# the analysis of the worlds - its own module and fingerprint; re-exported here,
# the public interface of planspiel.experiment is unchanged
from .analysis import intervention_outcome  # noqa: F401 - E2 and the effects read interventions alike
from .analysis import (FEW_SEEDS, analyse, analysis_spec, by_condition, coupling_lines, coupling_statements,  # noqa: F401
                       educational_keys, final_state, intervention_effects, markdown, outcome_lines, outcomes,
                       seed_interval)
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
    checkpoint branch - a fresh continuation from the original's verified state after k - and a fresh
    full run of the same spec, checked like branches (E2, E3) and for the action's application."""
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


INVISIBLE_EDGES = "\u200b\ufeff"          # a zero-width space and a byte-order mark: not Python whitespace


def _plain_key(key: str) -> str:
    """A top-level key as it was meant: whitespace of any kind (str.strip), zero-width spaces and byte-order marks,
    dashes and underscores taken off its edges, lower case - only to name a look-alike, never to accept it."""
    plain, previous = key, None
    while plain != previous:
        previous = plain
        plain = plain.strip().strip(INVISIBLE_EDGES).strip("_-")
    return plain.lower()


def _whole_at_least_one(value, what: str) -> int:
    """A whole number of at least 1, exactly as given - never a converted text, float or boolean."""
    if type(value) is not int or value < 1:
        raise ValueError(f"{what}: a whole number of at least 1, not {value!r}")
    return value


class Prefix(BaseModel):
    """The bounded parent of a continuation family: one scripted run of exactly `decisions` transitions."""
    model_config = ConfigDict(extra="forbid")
    agent: str
    decisions: int

    @field_validator("decisions", mode="before")
    @classmethod
    def _k(cls, v):
        return _whole_at_least_one(v, "decisions")

    @field_validator("agent", mode="before")
    @classmethod
    def _agent(cls, v):
        if type(v) is not str or not v:
            raise ValueError(f"agent: the parent's scripted agent, a name - not {v!r}")
        return v


class Child(BaseModel):
    """One requested child of the family: an agent in the compared role (the fixed cast for the others) or a whole
    cast, its own sampling settings, and how many independent repetitions."""
    model_config = ConfigDict(extra="forbid")
    agent: Optional[str] = None
    cast: Optional[Dict[str, str]] = None
    options: Optional[Dict] = None
    count: int

    @field_validator("count", mode="before")
    @classmethod
    def _count(cls, v):
        return _whole_at_least_one(v, "count")

    @model_validator(mode="after")
    def _one_assignment(self):
        if (self.agent is None) == (self.cast is None):
            raise ValueError("a child names an agent or a cast - exactly one of them")
        return self


FAMILY_EXCLUDES = (("agents", "the prefix names the parent's agent and each child its own"),
                   ("branching", "children start from the parent's checkpoint; a branch is another method"),
                   ("interventions", "children start from the parent's checkpoint; an intervention is another "
                                     "method"),
                   ("preview", "a preview runs one run per world, not a parent and its children"),
                   ("options", "each child carries its own settings (children: options)"),
                   ("analysis", "the family is descriptive here - no comparison over children is defined"))


# A local implementation limit, not a Gleitzeit run or map limit: the child occurrences one experiment may plan,
# counted by arithmetic (every child's count, times the world configurations) before any list is built. Each
# occurrence is a world of its own in the plan, the submission record, the expected inventory and the approval -
# this keeps them small enough to hold and check at once. A larger study is split into several experiments (by
# seeds, worlds or children).
MAX_CHILD_OCCURRENCES = 10_000


class Continuations(BaseModel):
    """A bounded scripted parent and model children from its checkpoint."""
    model_config = ConfigDict(extra="forbid")
    prefix: Prefix
    children: List[Child]

    @field_validator("children")
    @classmethod
    def _some(cls, v):
        if not v:
            raise ValueError("children: at least one")
        return v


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
    # the seed of the comparisons' percentile bootstrap (stats.percentile_interval): a non-negative integer, never
    # coerced; part of the typed analysis also when it is left out (0). Not a model's or a provider's seed.
    bootstrap_seed: int = Field(default=0, ge=0, strict=True)
    rare: List[str] = []                       # measures DECLARED rare in advance (rare-outcome conditions) -
                                               # never classified from the observed outcomes
    exploratory_intervals: bool = False        # outside the tested conditions: show the interval, marked
    # a comparison by world axis over several strata (combinations of the other axes): each stratum its own
    # prespecified question (alpha / contrasts in the stratum), or all strata one question (alpha / all contrasts).
    # Stated when there are several strata, refused otherwise; absent, it is in no form of the analysis
    family_scope: Optional[Literal["per_stratum", "across_strata"]] = None

    @model_serializer(mode="wrap")
    def _without_an_absent_scope(self, handler):
        out = handler(self)
        if out.get("family_scope") is None:
            out.pop("family_scope", None)
        return out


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
    # decision moments per Gleitzeit run, a cap (0.5.5): a run holds K = min(this, the capacity computed for the
    # cast and world from the definition and Gleitzeit's fixed-profile limits - planspiel.capacity)
    max_moments: int = Field(default=90, ge=1)
    # a second cap (0.5.4 meaning: what one run holds with the server's limits) - kept, tightening only; the
    # computed capacity now covers what it stood for
    gleitzeit_max_moments: int = Field(default=90, ge=1)
    limits: Optional[Dict[str, int]] = None     # caps tightening Gleitzeit's limits (graph_versions, loop_iterations,
                                                # run_tasks) - planspiel.capacity
    max_pending: Optional[Dict[str, int]] = None  # declared maximum pending decision keys per role, over the
                                                  # scenario's MAX_PENDING
    max_runs: int = Field(default=20, ge=1)    # Gleitzeit runs per world (an original and its continuations)
    # a preview (F1, 0.5.4): at most PREVIEW_SEEDS seeds and PREVIEW_MAX_MOMENTS moments per world, exactly one
    # Gleitzeit run per world (no continuation), no branching or interventions; a world that does not end in
    # it is "truncated", and no inferential comparison is drawn
    preview: bool = False
    options: Optional[Dict] = None             # a model agent's sampling settings
    # the decision policy of every model decision: the governing whole-message reader and the provider's
    # structured-output constraint - Gleitzeit's own choices, explicit here and nowhere else
    reader: str = "strict-v1"                  # or "compat-v0", only by an explicit choice
    constraints: str = "require"               # or "omit", only by an explicit choice
    analysis: Optional[Analysis] = None
    # a bounded scripted parent and model children from its checkpoint: an experiment family of its own -
    # not with agents, branching, interventions, a preview, experiment-wide options or an analysis
    continuations: Optional[Continuations] = None
    evidence_timeout_s: float = Field(default=150.0, ge=0)   # E6: how long to wait for runs to be sealed

    @model_validator(mode="after")
    def _a_preview(self):
        if not self.preview:
            return self
        if self.continuations is not None:     # named here, before the preview's own limits are checked
            raise ValueError("continuations: not with preview - " + dict(FAMILY_EXCLUDES)["preview"])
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

    @field_validator("max_moments", "gleitzeit_max_moments", "max_runs", "limits", "max_pending", mode="before")
    @classmethod
    def _capacity_inputs(cls, value, info):
        """Before pydantic converts anything: whole numbers as given; a mapping copied once to a plain dict, validated
        and stored as that copy (planspiel.capacity.take_inputs)."""
        from .capacity import take_inputs
        return take_inputs(**{info.field_name: value})[info.field_name]

    @model_validator(mode="before")
    @classmethod
    def _look_alikes(cls, data):
        """A key that is close to reader or constraints but neither (readers, constrains, Reader, ...) is refused by name
        rather than dropped - the policy would otherwise silently take its default. Other unknown keys, and recorded
        metadata (_engine, _snapshot), are left as before. Any mapping the model accepts is read once as a plain dict -
        checked here and consumed by the model alike; a key is compared after stripping whitespace of any kind,
        zero-width spaces, byte-order marks, dashes and underscores from its edges."""
        from collections.abc import Mapping
        if not isinstance(data, Mapping):
            return data
        if isinstance(data, dict):             # a dict subclass by its stored entries, whatever its own methods say
            data = dict(dict.items(data))
        else:
            data = dict(data)                  # one stable input: what is checked is what the model reads
        import difflib
        for key in data:
            if not isinstance(key, str) or key in cls.model_fields or key.startswith("_"):
                continue
            plain = _plain_key(key)
            if plain in ("continuations", "continuation"):      # the family's key written otherwise
                raise ValueError(f"{key!r}: not a field - did you mean 'continuations'? (the continuation family's key; "
                                 "written otherwise the family would be dropped and the experiment run as ordinary "
                                 "agents)")
            for field in ("reader", "constraints"):
                if plain == field or difflib.SequenceMatcher(None, plain, field).ratio() >= 0.75:
                    raise ValueError(f"{key!r}: not a field - did you mean {field!r}? (the decision policy is "
                                     "reader: strict-v1 | compat-v0 and constraints: require | omit)")
        return data

    @field_validator("reader", "constraints", mode="before")
    @classmethod
    def _decision_policy(cls, value, info):
        """Exactly one of the field's values, as given - a text, never converted, trimmed or matched loosely."""
        from .workflow import DECISION_POLICY
        legal = DECISION_POLICY[info.field_name]
        if type(value) is not str or value not in legal:
            raise ValueError(f"{info.field_name}: {value!r} - one of {', '.join(legal)} (the default {legal[0]})")
        return value

    def decision_policy(self) -> Dict[str, str]:
        """The resolved policy every model decision of this experiment is built with."""
        return {"reader": self.reader, "constraints": self.constraints}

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
        from .names import deciding_roles_problem
        problem = deciding_roles_problem(engine)          # the stated role limit, for every deciding role
        if problem:
            raise ValueError(f"scenario {self.scenario!r}: {problem}")
        from .settings import problem as settings_problem
        problem = settings_problem(self.options, self.scenario)    # the containers and the roles they name
        if problem:
            raise ValueError(problem)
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
        if self.continuations is not None:              # a family of its own: its own checks, then the plan's
            self._family_checks(engine, need)
            return self._settings_reach_models(engine)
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
            _primary_problem(engine, a.primary)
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
            contrasts = [str(v) for v in values if v != a.compare.reference]
            if [x for x in a.primary_contrasts if x not in contrasts]:
                raise ValueError(f"analysis.primary_contrasts: values of axis {ax!r} other than the reference - "
                                 f"one of {contrasts}")
            other = {k: v for k, v in {**self.worlds, **self.parameters}.items() if k != ax}
            strata = math.prod(len(v) for v in other.values())
            several = sorted(k for k, v in other.items() if len(v) > 1)
            if strata > 1 and a.family_scope is None:
                raise ValueError(
                    f"analysis.family_scope: this comparison has {strata} strata (other world axes: "
                    f"{', '.join(several)}). State `per_stratum` (a separately prespecified question in each "
                    "stratum, level alpha / contrasts in the stratum) or `across_strata` (one question over all "
                    "strata, level alpha / all contrasts).")
            if strata == 1 and a.family_scope is not None:
                raise ValueError("analysis.family_scope: there is one stratum; remove the field")
            per = len(a.primary_contrasts or contrasts)
            if a.multiplicity == "none" and per * (strata if a.family_scope == "across_strata" else 1) > 1:
                raise ValueError(
                    "analysis.multiplicity none needs one primary contrast - name it in primary_contrasts, or keep "
                    "bonferroni for the family" + (" (across_strata: the contrasts of every stratum are one family)"
                                                   if a.family_scope == "across_strata" and per == 1 else ""))
        elif self.analysis:
            a = self.analysis
            if a.family_scope is not None:
                raise ValueError("analysis.family_scope: for a comparison by world axis (analysis.compare: "
                                 "{axis, reference}) with several strata - remove the field")
            _primary_problem(engine, a.primary)
            if [x for x in a.compare if x not in self.agents] or len(a.compare or self.agents) < 2:
                raise ValueError(f"analysis.compare: two or more of the experiment's agents {self.agents}")
            others = (a.compare or self.agents)[1:]
            if [x for x in a.primary_contrasts if x not in others]:
                raise ValueError(f"analysis.primary_contrasts: agents compared with the reference - one of {others}")
            if a.multiplicity == "none" and len(a.primary_contrasts or others) > 1:
                raise ValueError("analysis.multiplicity none needs one primary contrast - name it in "
                                 "primary_contrasts, or keep bonferroni for the family")
        if not need:
            return self._settings_reach_models(engine)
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
            from .selectors import classify, run_problem
            known = policies(engine, role)
            from .contracts import admission_problem
            from .selectors import model_of
            for a in names:
                problem = run_problem(a, known)
                model = model_of(a, known) if problem is None else None
                if model is not None:              # the answer contract and the settings for this role
                    problem = admission_problem(engine, role, model["identity"], self.options)
                if problem:
                    raise ValueError(problem)
            def model_agent(a):                    # a model alone, or the same model on both sides of a switch
                c = classify(a, known)
                return c["form"] in ("plain", "switch") and all(p["kind"] == "model" for p in c["agents"])
            unknown = [a for a in names if not model_agent(a) and a not in known]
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
        mine = policies(engine, self.role)                # a name is a script only in the role that declares it
        for role, agent in [(self.role, a) for a in self.agents] + list(self.cast.items()):
            own = policies(engine, role)
            if switch_problem(agent, own):
                raise ValueError(switch_problem(agent, own))
        b = self.branching
        if b:
            # every branch is "A>B@k" - refused here, before anything runs, not by the workers
            others = [a for a in b.of_agents if a not in self.agents]
            if others:
                raise ValueError(f"branching.of_agents {others}: not among the experiment's agents {self.agents}")
            for a in b.of_agents:
                for alt in [a] + b.alternatives:
                    problem = switch_problem(f"{a}>{alt}@1", mine)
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
                    problem = switch_problem(f"{a}!1={json.dumps(action)}", mine)
                    if problem:
                        raise ValueError(f"interventions: {problem}")
                    unknown = sorted(set(action) - set(form)) if form else []
                    if unknown:
                        raise ValueError(f"interventions.actions {action}: fields {unknown} - the form of "
                                         f"{self.role!r} has {sorted(form)}")
        return self._settings_reach_models(engine)

    def _family_checks(self, engine, need) -> None:
        """A continuation family, refused by name before anything runs: not with the fields of other methods;
        a parent that is scripted in every role (no inference) and whose k fits one run of every world it starts;
        every child's assignment admitted in every role it names, with settings that reach a model of that child."""
        c = self.continuations
        configs = self.world_configs()
        occurrences = sum(child.count for child in c.children) * len(configs)     # arithmetic, nothing expanded
        if occurrences > MAX_CHILD_OCCURRENCES:
            raise ValueError(f"continuations: {occurrences} child occurrences ({sum(ch.count for ch in c.children)} "
                             f"per world configuration, {len(configs)} configuration(s)) - above this "
                             f"implementation's limit of {MAX_CHILD_OCCURRENCES} per experiment (each occurrence is a "
                             "world of its own in the plan, the submission record and the expected inventory); split "
                             "the study into several experiments, by seeds, worlds or children")
        for field, why in FAMILY_EXCLUDES:
            if getattr(self, field):
                raise ValueError(f"continuations: not with {field} - {why}")
        if not need:
            raise ValueError(f"continuations: scenario {self.scenario!r} has no decisions - nothing to continue")
        if self.role is None:
            if len(need) > 1:
                raise ValueError(f"continuations: name the role the prefix and the children's agent take - {need} "
                                 f"decide in {self.scenario!r}")
            self.role = need[0]
        if self.role not in need:
            raise ValueError(f"continuations: role {self.role!r} - the deciding roles of {self.scenario!r} are {need}")
        others = [r for r in need if r != self.role]
        if sorted(self.cast) != sorted(others):
            raise ValueError(f"continuations: cast - one fixed agent for each other deciding role {others}, got "
                             f"{sorted(self.cast)}")
        from .contracts import admission_problem
        from .selectors import classify, model_of, run_problem
        parent = self.parent_cast()
        for role, agent in (parent.items() if isinstance(parent, dict) else [(self.role, parent)]):
            known = policies(engine, role)
            if agent not in known:
                raise ValueError(f"continuations: the parent is scripted - {agent!r} is not a scripted policy of role "
                                 f"{role!r} ({sorted(known)}); the parent makes no inference")
        for i, child in enumerate(c.children, 1):
            cast = self._child_cast(child)
            if sorted(cast) != sorted(need):
                raise ValueError(f"continuations: child {i}: its cast names roles {sorted(cast)}, the deciding roles "
                                 f"of {self.scenario!r} are {sorted(need)}")
            for role, agent in cast.items():
                known = policies(engine, role)
                problem = run_problem(agent, known)
                model = model_of(agent, known) if problem is None else None
                if model is not None:
                    problem = admission_problem(engine, role, model["identity"], child.options)
                if problem is None:
                    problem = switch_problem(agent, known)
                if problem is None:
                    form = classify(agent, known)
                    if not (form["form"] in ("plain", "switch") and all(p["kind"] == "model" for p in form["agents"])) \
                            and agent not in known:
                        problem = (f"unknown agent {agent!r} for role {role!r} - scripted: {sorted(known)} or a model "
                                   "selector")
                if problem:
                    raise ValueError(f"continuations: child {i}, role {role!r}: {problem}")
            from .settings import eligibility_problem, model_assignments
            from .settings import problem as settings_problem
            problem = settings_problem(child.options, self.scenario) or eligibility_problem(
                child.options, model_assignments([cast], self.scenario), self.scenario)
            if problem:
                raise ValueError(f"continuations: child {i}: its settings - {problem}")
        from .capacity import CapacityRefused, plan_restored
        for cfg in configs:                    # every child's first run is restored - whatever max_runs is
            for i, child in enumerate(c.children, 1):
                try:
                    plan_restored(self._child_cast(child), self.scenario_arg(), seed=cfg["seed"], world=world_of(cfg),
                                  options=child.options, planned=self.planned_casts(), max_moments=self.moment_cap(),
                                  limits=self.limits, max_pending=self.max_pending)
                except CapacityRefused as e:
                    raise ValueError(f"continuations: child {i}, seed {cfg['seed']}, world {world_of(cfg)}: {e}")
        k = c.prefix.decisions
        for cfg in configs:
            cap = self.parent_capacity(cfg)["K"]
            if k > cap:
                raise ValueError(f"continuations: prefix decisions {k} - above the parent's capacity K {cap} for seed "
                                 f"{cfg['seed']}, world {world_of(cfg)} (one run holds at most K moments; the parent "
                                 "is never shortened or split)")

    def parent_cast(self):
        """The parent's assignment: the prefix's scripted agent in the compared role, the fixed cast for the others."""
        return self.cast_of(self.continuations.prefix.agent)

    def _child_cast(self, child) -> Dict[str, str]:
        if child.cast is not None:
            return dict(child.cast)
        out = self.cast_of(child.agent)
        return out if isinstance(out, dict) else {self.role: out}

    def parent_capacity(self, cfg: Dict) -> Dict:
        """The parent's one run: its capacity record for this world (the initial path; it never continues)."""
        from .capacity import plan_world
        return plan_world(self.parent_cast(), self.scenario_arg(), seed=cfg["seed"], world=world_of(cfg),
                          continues=False, options=None, planned=self.planned_casts(),
                          max_moments=self.moment_cap(), limits=self.limits, max_pending=self.max_pending)

    def child_jobs(self) -> List[Dict]:
        """Every planned child occurrence, in order - child i's repetitions 1..count, each its own world (suffix
        /c<i>r<r>) even when two are identical - with its assignment, settings and the decision policy; `job` is
        what each submission notes (the expected inventory compares it)."""
        c = self.continuations
        if c is None:
            return []
        out = []
        for i, child in enumerate(c.children, 1):
            cast = self._child_cast(child)
            if not self.cast and child.cast is None:
                cast = child.agent                      # one deciding role: the agent itself, as cast_of gives it
            for r in range(1, child.count + 1):
                out.append({"child": i, "repetition": r, "suffix": f"/c{i}r{r}", "cast": cast,
                            "options": copy.deepcopy(child.options), "decision": self.decision_policy(),
                            "job": {"k": c.prefix.decisions, "child": i, "repetition": r,
                                    "options": copy.deepcopy(child.options)}})
        return out

    def family_world_ids(self, cfg: Optional[Dict] = None) -> List[str]:
        """The planned family's world ids: each world's parent, then its children (for one world, or all)."""
        engine = self.engine()
        out = []
        for c in ([cfg] if cfg is not None else self.world_configs()):
            pid = world_id(c, self.continuations.prefix.agent, self.axes(engine))
            out += [pid] + [pid + j["suffix"] for j in self.child_jobs()]
        return out

    def _settings_reach_models(self, engine):
        """Settings that reach no model of the whole plan (every varied and fixed assignment, every branch
        alternative) are refused before anything runs (planspiel.settings.eligibility_problem)."""
        from .settings import eligibility_problem, model_assignments
        problem = eligibility_problem(self.options, model_assignments(self.planned_casts(), self.scenario),
                                      self.scenario)
        if problem:
            raise ValueError(problem)
        out = self._world_checks(engine)
        self._capacity_checks()
        return out

    def moment_cap(self) -> int:
        return min(self.max_moments, self.gleitzeit_max_moments)

    def continues(self) -> bool:
        """Whether a world may continue past its first run (not a preview, more than one run)."""
        return self.max_runs > 1 and not self.preview

    def capacity_world(self, cast, seed: int, world: Dict) -> Dict:
        """planspiel.capacity.plan_world for one world of this experiment: its initial run, and a restored moment
        for a world that may continue - the one calculation run_world uses too."""
        from .capacity import plan_world
        return plan_world(cast, self.scenario_arg(), seed=seed, world=world, continues=self.continues(),
                          options=self.options, planned=self.planned_casts(), max_moments=self.moment_cap(),
                          limits=self.limits, max_pending=self.max_pending)

    def capacity(self, path: str, cast, **at) -> Dict:
        """planspiel.capacity.plan for one run of this experiment - the one calculation run_world uses too."""
        from .capacity import plan
        return plan(path, cast, self.scenario_arg(), options=self.options, planned=self.planned_casts(),
                    max_moments=self.moment_cap(), limits=self.limits, max_pending=self.max_pending, **at)

    def _capacity_checks(self):
        """Every planned cast in every world configuration - every seed: the initial state and its declared bounds
        can depend on it - fits one complete moment per run (and a restored one, for a world that may continue),
        with declared bounds for its model maps: refused here, before any job runs (planspiel.capacity). A
        configuration is checked once per cast: the key is every input its bounds depend on."""
        seen = set()
        for cfg in self.world_configs():
            world = world_of(cfg)
            for cast in self.planned_casts():
                key = json.dumps([cast, cfg["seed"], world], sort_keys=True, default=str)
                if key in seen:
                    continue
                seen.add(key)
                self.capacity_world(cast, cfg["seed"], world)

    def _world_checks(self, engine):
        configs = self.world_configs()
        if not configs:
            raise ValueError("no world: every combination of the world axes is redundant for the scenario")
        for axis, values in self.worlds.items():
            _unique(f"world axis {axis!r}", values)
        ids = [world_id(c, a, self.axes(engine)) for c in configs for a in self.agents_or_none()]
        _unique("world ids (two worlds would share one name - an axis value or agent name collides)", ids)
        return self

    def planned_casts(self) -> List:
        """The experiment's planned assignments: what each world runs with - every agent of the compared role with
        the fixed cast - and every branching alternative. Settings are checked against all of them, and every graph
        the runner builds is given them (encounter/encounter_from `planned`)."""
        if self.continuations is not None:          # the family: the parent, then every distinct child assignment
            out = [self.parent_cast()]
            for child in self.continuations.children:
                cast = self._child_cast(child) if (self.cast or child.cast is not None) else child.agent
                if cast not in out:
                    out.append(cast)
            return out
        agents = list(self.agents_or_none())
        if self.branching:
            agents += [a for a in self.branching.alternatives if a not in agents]
        return [self.cast_of(a) for a in agents]

    def agents_or_none(self) -> List[str]:
        """The agents worlds run with - NO_AGENT for a scenario without decisions; a family's parent agent."""
        if self.continuations is not None:
            return [self.continuations.prefix.agent]
        return self.agents or [NO_AGENT]

    def axis_mode(self) -> bool:
        return bool(self.analysis) and isinstance(self.analysis.compare, CompareAxis)

    def notices(self, engine=None) -> List[str]:
        """What a reader of the file should know before it runs - not errors. A time as the primary: its
        comparison is descriptive only; the confirmatory question is whether the event is reached."""
        if not self.analysis:
            return []
        engine = engine or self.engine()
        primary = self.analysis.primary
        if (engine.METRICS.get(primary) or {}).get("kind") == "time":
            return [f"analysis.primary {primary} is a time: its comparison is over the subjects who reached the "
                    "event under both sides and is descriptive only. For a confirmatory statement on whether the "
                    f"event is reached, name reached:{primary} as the primary."]
        return []

    def strata_declared(self) -> int:
        """The strata of a comparison by world axis as the file declares them: the combinations of the other
        world axes and parameters (1 without an axis comparison)."""
        if not self.axis_mode():
            return 1
        ax = self.analysis.compare.axis
        return math.prod(len(v) for k, v in {**self.worlds, **self.parameters}.items() if k != ax)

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
    """s<seed>-<short><value>-...-<agent>, e.g. s0-p1-sp30-u1-scan_now - unique per world in an experiment."""
    parts = [f"s{cfg['seed']}"] + [f"{spec.get('short', name)}{cfg[name]}" for name, spec in axes.items()]
    return "-".join(parts + [agent]).replace(":", "_").replace("/", "_")


# ---------------------------------------------------------------- running through Gleitzeit

SENT: contextvars.ContextVar = contextvars.ContextVar("planspiel_sent", default=None)  # the job's run ids
# the job a submission belongs to - {"world": row id, "method": original | checkpoint_branch | full_rerun | ...} - and
# the submission's own place, noted in the submission record before it is sent (planspiel.verify's inventory)
PLACE: contextvars.ContextVar = contextvars.ContextVar("planspiel_place", default=None)
SUBMITTING: contextvars.ContextVar = contextvars.ContextVar("planspiel_submitting", default=None)


class Runner:
    def __init__(self, exp: Experiment, snapshot: Optional[str] = None, submissions: Optional[str] = None):
        from .branch import encounter_from
        from .workflow import encounter
        self.exp, self.encounter, self.encounter_from = exp, encounter, encounter_from
        self.engine = exp.engine()
        self.gate = asyncio.Semaphore(exp.concurrency)
        self.starts: Dict[str, Optional[Dict]] = {}   # world id -> its recorded start producer (admit's "engine")
        self.submitted_k: Dict[str, int] = {}         # run id -> the capacity K it was submitted with
        self.rows: List[Dict] = []
        self.snapshot = snapshot           # a Studio snapshot's hash: an input of every world's first run
        self.submissions = submissions     # a file: every submission noted when sent and when it has its id
        self._seq = 0
        self.capacity_log: List[Dict] = []  # every run's capacity record (planspiel.capacity), in submission order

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
        place = SUBMITTING.get()
        self._note({"event": "submitting", "seq": seq, "kind": kind, **({"place": place} if place else {})})
        return (seq, lambda wid: self._note({"event": "submitted", "seq": seq, "workflow_id": wid}),
                lambda wid, status: self._note({"event": "collected", "seq": seq, "workflow_id": wid,
                                                "status": status}))

    def _capacity(self, path: str, cast, plans: Optional[List] = None, **at) -> Dict:
        record = (self.exp.capacity_world(cast, at["seed"], at["world"]) if path == "initial"
                  else self.exp.capacity(path, cast, **at))
        self.capacity_log.append(record)
        if plans is not None:
            plans.append(record)
        return record

    def _segment(self, run) -> Dict:
        """A collected run as trajectory.check reads it, with the capacity K it was submitted with."""
        return {**segment(run), "K": self.submitted_k.get(run.workflow_id)}

    async def _send(self, fn, *args, **kwargs):
        """Every submission of the runner: _submit, and the run's id noted for the job being executed (SENT) - so a
        job that fails after submitting still names every run it started (and may have spent on)."""
        k_submitted = args[6] if fn is self.encounter else args[7]
        place = dict(PLACE.get() or {})
        if fn is self.encounter:
            place.update(entry="initial", parent=None, k=None, checkpoint=None)
        else:
            place.update(entry=args[5], parent=args[2], k=args[3], checkpoint=args[4])
        place.update(cast=args[1], K=k_submitted)
        token = SUBMITTING.set(place)          # noted with the submission, before it is sent
        try:
            run, wall = await self._submit(fn, *args, **kwargs)
        finally:
            SUBMITTING.reset(token)
        # the capacity K this run was submitted with - an unfinished run must hold exactly K moments (trajectory)
        self.submitted_k[run.workflow_id] = k_submitted
        sent = SENT.get()
        if sent is not None:
            sent.append(run.workflow_id)
        return run, wall

    async def _submit(self, fn, *args, keys=None, source=None, family=None):
        kwargs = {"planned": self.exp.planned_casts(),    # settings checked against the whole plan, not one world
                  "decision": self.exp.decision_policy()}  # the experiment's decision policy, in every definition
        if family is not None:
            kwargs["family"] = family                      # a family's occurrence: a recorded input
        if keys is not None:
            kwargs["keys"] = keys                          # the declared bounds K was computed with
        if source is not None:
            kwargs["source"] = source                      # a continuation's verified checkpoint source
        if self.snapshot and fn is self.encounter:
            kwargs["snapshot"] = self.snapshot
        async with self.gate:
            t0 = time.perf_counter()
            from . import branch
            # the configured Gleitzeit (GLEITZEIT_API_URL) explicitly - the address never depends on a default
            # (Gleitzeit's builder ignored the variable before 0.5.9, F12) - and the run's id recorded as soon as
            # it exists (F6)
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

    async def _follow(self, run, agent, wall, start, plans=None, check=None, first=None, options="experiment",
                      family=None):
        """A run and - while its world goes on past the run's loop limit - its
        continuation runs: (runs, steps, wall, problem). The same for originals,
        branches and full reruns. At most `max_runs` runs; a continuation that
        does not take the world on from where the run before left it (no new
        step, or another state) stops it. problem: None, or why the world is
        incomplete."""
        e = self.exp
        runs, steps, walls = [run], self._steps(run), [wall]
        from . import trajectory
        while run.ok:
            state = steps[-1]["state"] if steps else start
            # the one completeness check, as workflow.run_world makes it (planspiel.trajectory) - the runs so far,
            # before anything continues them; an unfinished world here is a prefix, its limits judged below
            verdict = trajectory.check([self._segment(r) for r in runs], self.engine, e.scenario_arg(), first,
                                       allow_prefix=True)
            if not verdict["ok"]:
                return runs, steps, sum(walls), verdict["problem"]
            if check is not None:                  # every segment so far established before anything depends on it
                problem = await check(runs)
                if problem:
                    return runs, steps, sum(walls), f"branch not verified: {problem}"
            if state["done"]:
                return runs, steps, sum(walls), None
            if len(runs) >= e.max_runs:
                if e.preview:
                    return runs, steps, sum(walls), (f"{TRUNCATED}: the preview's one Gleitzeit run of at most "
                                                     f"{e.max_moments} moments ended before the world did")
                return runs, steps, sum(walls), f"the world did not end within {len(runs)} runs (max_runs)"
            try:
                from .branch import source_from      # the checkpoint's verified source, before planning with it
                source = source_from(run.results, state, run.workflow_id, read_back=True)   # collected from Gleitzeit
                cap = self._capacity("restored", agent, plans, state=state, source=source)
                run, wall = await self._send(self.encounter_from, state, agent, run.workflow_id,
                                               state["decisions"], core.digest(state), "continuation",
                                               e.options if options == "experiment" else options,
                                               cap["K"], e.scenario_arg(), keys=cap["keys"], source=source,
                                               **({"family": family} if family is not None else {}))
            except Exception as exc:  # noqa: BLE001 - the runs so far are kept; the world is incomplete
                return runs, steps, sum(walls), \
                    f"error after decision {state['decisions']} (continuation): {type(exc).__name__}: {exc}"
            runs.append(run)
            walls.append(wall)
            if run.ok:                             # the continuation as the one check reads it, first
                verdict = trajectory.check([self._segment(r) for r in runs], self.engine, e.scenario_arg(), first,
                                           allow_prefix=True)
                if not verdict["ok"]:
                    return runs, steps, sum(walls), verdict["problem"]
            new = self._steps(run)
            if run.ok and (not new or new[0]["record"]["previous_state_hash"] != core.digest(state)
                           or new[-1]["state"]["decisions"] <= state["decisions"]):
                return runs, steps + new, sum(walls), \
                    f"continuation {run.workflow_id} did not take the world on from decision {state['decisions']}"
            steps += new
        return runs, steps, sum(walls), failure_of(run, len(runs) - 1)[0]

    async def world(self, cfg: Dict, agent: str) -> Dict:
        """An original world - one Gleitzeit run, continued while its loop
        reaches max_moments before the world ends."""
        token = PLACE.set({"world": world_id(cfg, agent, self.exp.axes(self.engine)), "method": "original"})
        try:
            return await self._world(cfg, agent)
        finally:
            PLACE.reset(token)

    async def _world(self, cfg: Dict, agent: str) -> Dict:
        e = self.exp
        plans: List[Dict] = []
        cap = self._capacity("initial", e.cast_of(agent), plans, seed=cfg["seed"], world=world_of(cfg))
        run, wall = await self._send(self.encounter, cfg["seed"], e.cast_of(agent), None, None, None, e.options,
                                       cap["K"], e.scenario_arg(), world_of(cfg), keys=cap["keys"])
        start = (run.results.get("admit") or {}).get("state")
        self.starts[world_id(cfg, agent, self.exp.axes(self.engine))] = (run.results.get("admit") or {}).get("engine")
        if start is None:
            row = self._record(world_id(cfg, agent, self.exp.axes(self.engine)), cfg, agent, "original", [run], None,
                               [], wall, f"run {run.workflow_id}: {run.status} - no start state")
            row["capacity"] = plans
            return row
        runs, steps, wall, problem = await self._follow(run, e.cast_of(agent), wall, start, plans)
        row = self._record(world_id(cfg, agent, self.exp.axes(self.engine)), cfg, agent, "original", runs, start, steps, wall,
                           problem)
        row["capacity"] = plans
        row["first_run_moments"] = len(self._steps(runs[0]))
        row["spec"] = agent
        # the compared role, and the role of every key decided per moment: interventions bind the role's own keys
        row["role"] = e.role
        row["decided_roles"] = [[core.who(key, self.engine)["role"] for key in s["record"]["decided"]] for s in steps]
        # the first run's advance tasks: a branch must reuse exactly these for decisions 1..k
        row["advance_tasks"] = {n: t.get("task_id") for n, t in runs[0].tasks.items() if n.startswith("advance#")}
        return row

    # ---- a continuation family: one bounded scripted parent, proved at k, then its children

    def _child_jobs(self) -> List[Dict]:
        return self.exp.child_jobs()

    def _child_label(self, job: Dict) -> str:
        cast = job["cast"]
        return cast if isinstance(cast, str) else ", ".join(f"{r}={a}" for r, a in sorted(cast.items()))

    async def family(self, cfg: Dict) -> Dict:
        """One world's family: its parent - one scripted run of exactly k transitions, never shortened or split -
        then, only once the parent is read back from the service by its own run id and proved at k (its seals, its
        chain and row, its producer and sampling protocol, the start the plan gives) and every child is bound to its
        plan and this parent and has room (each child's capacity planned before any is sent), every child afresh
        from the checkpoint by encounter_from - no replay, no prefix submitted again. A child that cannot start is a
        row withheld with the reason; nothing is invented when the parent's world ends at or before k."""
        e = self.exp
        k = e.continuations.prefix.decisions
        pid = world_id(cfg, e.continuations.prefix.agent, e.axes(self.engine))
        jobs = self._child_jobs()
        token = PLACE.set({"world": pid, "method": "prefix_parent", "job": {"k": k}})
        try:
            parent = await self._parent(cfg, pid, k)
        except Exception as exc:  # noqa: BLE001 - the parent's row says why; no child
            parent = self._record(pid, cfg, e.continuations.prefix.agent, "prefix_parent", [], None, [], 0.0,
                                  f"error: {type(exc).__name__}: {exc}")
        finally:
            PLACE.reset(token)
        if parent.get("ended_before_k"):
            reason = (f"the parent's world ended at decision {parent['moments']} (prefix k {k}) - no suffix can "
                      "start, no child decision is invented")
        elif not parent["ok"]:
            reason = f"the parent did not complete its prefix: {parent.get('incomplete')}"
        else:
            reason = None
        caps = []
        if reason is None:
            t0 = time.perf_counter()
            try:
                cp = await self._prove_parent(parent, cfg, k)
                jobs = self._bind_children(jobs, parent, cp, k)       # the outgoing dispatch, checked
                for j in jobs:                         # every child's room before any child is sent
                    plans: List[Dict] = []
                    caps.append((self._capacity("restored", j["cast"], plans, state=cp["state"],
                                                source=cp["source"]), plans))
            except Exception as exc:  # noqa: BLE001 - nothing sent for any child; the reason on every child row
                reason = f"{type(exc).__name__}: {exc}"
            parent["verification_s"] = round(time.perf_counter() - t0, 3)
        if reason is not None:
            return {"parent": parent, "children": [self._family_withheld(pid, cfg, j, parent, reason) for j in jobs]}
        children = await asyncio.gather(*(self.guarded(self._child(j, parent, cp, cap, plans, cfg, pid),
                                                       pid + j["suffix"], cfg, self._child_label(j),
                                                       "continuation_child", j["job"])
                                          for j, (cap, plans) in zip(jobs, caps)))
        return {"parent": parent, "children": list(children)}

    async def _parent(self, cfg: Dict, pid: str, k: int) -> Dict:
        e = self.exp
        agent = e.continuations.prefix.agent
        cap = e.parent_capacity(cfg)
        self.capacity_log.append(cap)
        if k > cap["K"]:
            row = self._record(pid, cfg, agent, "prefix_parent", [], None, [], 0.0,
                               f"withheld: the prefix k {k} is above the parent's capacity K {cap['K']} - never "
                               "shortened or split")
            row["capacity"] = [cap]
            return row
        run, wall = await self._send(self.encounter, cfg["seed"], e.parent_cast(), None, None, None, None, k,
                                     e.scenario_arg(), world_of(cfg), keys=cap["keys"],
                                     family={"kind": "prefix_parent", "k": k})
        start = (run.results.get("admit") or {}).get("state")
        self.starts[pid] = (run.results.get("admit") or {}).get("engine")
        steps = self._steps(run)
        if start is None:
            problem = f"run {run.workflow_id}: {run.status} - no start state"
        elif not run.ok:
            problem = failure_of(run)[0] or f"run {run.workflow_id}: {run.status}"
        else:
            problem = None
        row = self._record(pid, cfg, agent, "prefix_parent", [run], start, steps, wall, problem)
        final = steps[-1]["state"] if steps else start
        ended = problem is None and final is not None and bool(final.get("done"))
        if problem is None and not ended:
            if len(steps) == k:                        # the intended prefix: exactly k, unfinished
                row.update(ok=True, incomplete=None)
            else:
                row.update(ok=False, incomplete=f"the parent holds {len(steps)} decision(s), its prefix is {k}")
        row.update(capacity=[cap], spec=agent, prefix={"agent": agent, "decisions": k}, ended_before_k=ended,
                   cast=e.parent_cast())
        return row

    async def _prove_parent(self, parent: Dict, cfg: Dict, k: int) -> Dict:
        """The parent as the service holds it, proved at k before any child is sent (BranchWithheld otherwise)."""
        from . import workflow as wf
        from .branch import BranchWithheld, prefix_checkpoint
        from .identity import verify_producer
        e = self.exp
        self._verified_original(parent)            # its recorded start producer and every step readable here
        verify_producer(self.starts.get(parent["id"]), f"the parent {parent['runs'][0]}")   # simulation, protocol
        seals = await self._seals(parent["runs"])
        bad = [rid for rid in parent["runs"] if not (seals.get(rid) or {}).get("verified")]
        if bad:
            raise BranchWithheld(f"the parent's run(s) {bad} not verified by Gleitzeit against their seals")
        cp = prefix_checkpoint(await self._sources(parent["runs"]), k, parent["runs"][0], engine=self.engine,
                               row=parent, scenario=e.scenario_arg())
        planned = wf.admit.fn(seed=cfg["seed"], scenario=e.scenario_arg(), world=world_of(cfg))["state"]
        if core.digest(planned) != parent["start_hash"]:
            raise BranchWithheld("the parent's start is not the one the plan's seed, world and scenario give")
        return cp

    def _declared_children(self, k: int, parent_run: str) -> List[Dict]:
        """What the declared plan asks each child occurrence to be sent with - read from the experiment's
        `continuations` directly, not through the job builder: its world suffix, assignment, settings, decision
        policy and family occurrence."""
        e = self.exp
        out = []
        for i, child in enumerate(e.continuations.children, 1):
            if child.cast is not None:
                cast = dict(child.cast)
            elif e.cast:
                cast = {**e.cast, e.role: child.agent}
            else:
                cast = child.agent
            for r in range(1, child.count + 1):
                out.append({"suffix": f"/c{i}r{r}", "cast": cast, "options": child.options,
                            "decision": e.decision_policy(),
                            "family": {"kind": "child", "k": k, "child": i, "repetition": r, "parent": parent_run}})
        return out

    def _bind_children(self, jobs: List[Dict], parent: Dict, cp: Dict, k: int) -> List[Dict]:
        """The children's outgoing dispatch - each job's assignment, settings, policy and family occurrence, exactly
        as they will be sent - against the declared plan (_declared_children, independent of the job builder) and
        this parent at this cut. Returns the jobs with their family occurrence; BranchWithheld otherwise, and nothing
        is sent for any child."""
        from .branch import BranchWithheld
        if cp["owner_run"] != parent["runs"][0] or cp["n"] != k:
            raise BranchWithheld(f"the checkpoint is run {cp['owner_run']} at {cp['n']}, the parent is run "
                                 f"{parent['runs'][0]} at {k}")
        declared = self._declared_children(k, cp["owner_run"])
        outgoing = [{**j, "family": {"kind": "child", "k": k, "child": j.get("child"),
                                     "repetition": j.get("repetition"), "parent": cp["owner_run"]}} for j in jobs]
        if len(outgoing) != len(declared):
            raise BranchWithheld(f"{len(outgoing)} children to send, the declared plan has {len(declared)}")
        for got, want in zip(outgoing, declared):
            for field in ("suffix", "cast", "options", "decision", "family"):
                if core.canonical(got.get(field)) != core.canonical(want[field]):
                    raise BranchWithheld(f"child {want['suffix'][1:]}: its outgoing {field} "
                                         f"{str(got.get(field))[:80]} is not the declared plan's "
                                         f"{str(want[field])[:80]}")
        return outgoing

    async def _child(self, j: Dict, parent: Dict, cp: Dict, cap: Dict, plans: List[Dict], cfg: Dict, pid: str) -> Dict:
        e = self.exp
        k = cp["n"]
        state = cp["state"]
        run, wall = await self._send(self.encounter_from, state, j["cast"], cp["owner_run"], k, core.digest(state),
                                     "branch", j["options"], cap["K"], e.scenario_arg(), keys=cap["keys"],
                                     source=cp["source"], family=j["family"])

        async def check(segments):                 # every segment as the service holds it, before it is continued
            return await self._segments_problem(segments, {"k": k}, cp)
        first = {"kind": "branch", "branch_of": cp["owner_run"], "after_decision": k, "state": state}
        runs, new, wall, problem = await self._follow(run, j["cast"], wall, state, plans, check=check, first=first,
                                                      options=j["options"], family=j["family"])
        new = new if new is not None else []
        inherited = [{"record": h["record"], "state": h["state"]} for h in cp["history"]]
        rec = self._record(pid + j["suffix"], cfg, self._child_label(j), "continuation_child", runs, parent["start"],
                           inherited + new, wall, problem)
        rec.update(parent=pid, parent_run=cp["owner_run"], after_decision=k, child=j["child"],
                   repetition=j["repetition"], cast=j["cast"], options=j["options"], decision=j["decision"],
                   capacity=plans, inherited_moments=k, executed_moments=len(new),
                   executed_agent_calls=sum(len(s["record"]["decided"]) for s in new))
        return rec

    def _family_withheld(self, pid: str, cfg: Dict, j: Dict, parent: Dict, reason: str) -> Dict:
        row = self._record(pid + j["suffix"], cfg, self._child_label(j), "continuation_child", [], parent.get("start"),
                           [], 0.0, f"withheld: no child - {reason}")
        row.update(parent=pid, child=j["child"], repetition=j["repetition"], cast=j["cast"], options=j["options"])
        return row

    async def _sources(self, run_ids: List[str]) -> List[Tuple[str, Dict]]:
        """The runs' task results as Gleitzeit holds them, in order (read back from the service)."""
        from .branch import task_results
        return [(rid, await task_results(rid)) for rid in run_ids]

    async def _seals(self, run_ids: List[str]) -> Dict[str, Dict]:
        """Gleitzeit's verification of each run: its history and its evidence against its seals."""
        from .branch import verify_runs
        return await verify_runs(list(run_ids), timeout_s=self.exp.evidence_timeout_s)

    def _withheld_row(self, wid, cfg, agent, method, original, reason) -> Dict:
        return self._record(wid, cfg, agent, method, [], original.get("start"), [], 0.0, f"withheld: {reason}")

    async def pair(self, job: Dict) -> Tuple[Dict, Dict]:
        """One scientific pair: the checkpoint branch and its fresh full rerun. Before either side is submitted,
        the original is read from the service and its ordered runs verified (branch.checkpoint), every run's seals
        checked, and both sides' capacity planned; then the branch starts fresh from the verified state after k -
        no replay, no prefix - and only once it succeeded the full rerun starts from the original's start. A pair
        that cannot be placed is withheld on both sides with its reason; a failed branch starts no rerun."""
        from .branch import BranchWithheld, checkpoint
        o, k, alt = job["original"], job["k"], job["alt"]
        e, cfg = self.exp, o["config"]
        spec = job.get("spec") or f"{o['agent']}>{alt}@{k}"
        bid, fid = f"{o['id']}/k{k}-{alt}", f"{o['id']}/full-k{k}-{alt}"
        t0 = time.perf_counter()
        try:
            self._verified_original(o)
            seals = await self._seals(o["runs"])
            bad = [rid for rid in o["runs"] if not (seals.get(rid) or {}).get("verified")]
            if bad:
                raise BranchWithheld(f"the original's run(s) {bad} not verified by Gleitzeit (history and evidence "
                                     "against their seals)")
            # the original as the service holds it, against its own row - every link, start, producer, record and
            # transition (again from its start and recorded decisions), before anything is spent
            cp = checkpoint(await self._sources(o["runs"]), k, engine=self.engine, row=o, scenario=e.scenario_arg())
            self._bind(job, o, cp)                 # the exact operation and targets, from the verified source
            plans: List[Dict] = []
            cap = self._capacity("restored", e.cast_of(spec), plans, state=cp["state"], source=cp["source"])
            # the rerun's capacity checked now too - full_rerun plans (and logs) it again when it starts
            self.exp.capacity_world(e.cast_of(spec), cfg["seed"], world_of(cfg))
        except Exception as exc:  # noqa: BLE001 - withheld: nothing submitted on either side
            reason = f"{type(exc).__name__}: {exc}"
            return (self._withheld_row(bid, cfg, alt, "checkpoint_branch", o, reason),
                    self._withheld_row(fid, cfg, spec, "full_rerun", o, reason))
        verification_s = time.perf_counter() - t0
        planned = {"k": k, "alt": alt, "spec": spec}          # the pair's job, noted with each of its submissions
        br = await self.guarded(self.checkpoint_branch(o, job, spec, cp, cap, plans), bid, cfg, alt,
                                "checkpoint_branch", planned)
        br["verification_s"] = round(verification_s, 3)           # the original's checks before spending
        if not br["ok"]:
            return br, self._withheld_row(fid, cfg, spec, "full_rerun", o,
                                          f"not started: the checkpoint branch did not complete "
                                          f"({br.get('incomplete')})")
        if job.get("intervention"):
            br["intervention"] = intervention_outcome(br, job)
        problem = await self._branch_problem(br, job, cp)
        if problem:                                    # nothing depends on a branch that is not established
            br.update(ok=False, incomplete=f"branch not verified: {problem}")
            return br, self._withheld_row(fid, cfg, spec, "full_rerun", o,
                                          f"not started: the checkpoint branch is not verified ({problem})")
        full = await self.guarded(self.full_rerun(o, k, alt, job.get("spec")), fid, cfg, spec, "full_rerun", planned)
        if job.get("intervention"):
            full["intervention"] = intervention_outcome(full, job)    # its own reading: eligibility may diverge
        return br, full

    async def _segments_problem(self, runs, job: Dict, cp: Dict) -> Optional[str]:
        """Why the branch's segments so far are not established, or None - before a continuation is submitted and
        when the branch ends: no reused task; every step and every decision instance (one per decided key, an
        empty map none) in the run's task list, completed; the segments as the service holds them a verified chain
        from exactly the checkpoint (lineage kind branch, every continuation linked, every decision result and
        transition); every segment sealed; for an intervention, the operation carried out at k + 1. A readback or
        verification that does not answer is a problem too - stated, never raised."""
        from . import names
        from .branch import BranchWithheld, verify_chain
        k = job["k"]
        try:
            for r in runs:
                tasks = getattr(r, "tasks", None) or {}
                reused = sorted(n for n, t in tasks.items() if isinstance(t, dict) and t.get("reused_from"))
                if reused:
                    return f"reused tasks in the suffix {reused}"
                for name, value in r.results.items():
                    if not name.startswith("advance#") or not isinstance(value, dict) or value.get("record") is None:
                        continue
                    if (tasks.get(name) or {}).get("status") != "completed":
                        return f"no completed task for {r.workflow_id}/{name}"
                    i = name.split("#", 1)[1]
                    instances = [n for n, t in tasks.items() if names.decision_instance(n)
                                 and n.rsplit("#", 1)[1].split("[")[0] == i and (t or {}).get("status") == "completed"]
                    if len(instances) != len(value["record"].get("decided") or []):
                        return (f"{r.workflow_id}/{name}: {len(instances)} completed decision task(s) for "
                                f"{len(value['record'].get('decided') or [])} decided key(s)")
            ids = [r.workflow_id for r in runs]
            _, entries = verify_chain(await self._sources(ids), self.engine, self.exp.scenario_arg(),
                                      first={"kind": "branch", "branch_of": cp["owner_run"], "after_decision": k,
                                             "state": cp["state"]})
            # the service's records are the steps collected, run by run - a readback that omits steps is not an
            # empty run (a legitimately empty run collected no step either)
            collected = [(r.workflow_id, core.canonical(st["record"])) for r in runs for st in self._steps(r)]
            read = [(x["run"], core.canonical(x["record"])) for x in entries]
            if read != collected:
                return (f"the service's records of the branch's segments {sorted({rid for rid, _ in read})} are not "
                        f"the {len(collected)} step(s) collected ({len(read)} read back)")
            seals = await self._seals(ids)
            unsealed = [rid for rid in ids if not (seals.get(rid) or {}).get("verified")]
            if unsealed:
                return f"run(s) {unsealed} not verified by Gleitzeit against their seals"
            if job.get("intervention") and entries:
                out = intervention_outcome({"steps": [None] * k + [{"record": entries[0]["record"]}]}, job)
                if out["status"] not in ("applied", "rejected"):
                    return f"the intervention was {out['status']} at decision {k + 1}"
        except BranchWithheld as exc:
            return str(exc)
        except Exception as exc:  # noqa: BLE001 - a read or verification that did not answer: stated, ids kept
            return f"verification unavailable: {type(exc).__name__}: {exc}"
        return None

    async def _branch_problem(self, br: Dict, job: Dict, cp: Dict) -> Optional[str]:
        """Why a completed checkpoint branch is not established, or None - checked before the full rerun: a fresh
        suffix (no reused task) with task evidence for every step; its runs as the service holds them a verified
        chain from exactly the checkpoint (lineage kind branch, the owner run, k, the state; every continuation
        linked; every transition again) agreeing with the branch's row; every run's seals; for an intervention, the
        operation carried out (forced on its bound targets with the supplied action)."""
        from .branch import BranchWithheld, verify_chain
        k = job["k"]
        if br.get("fresh_suffix") is not True:
            return f"reused tasks in the suffix {br.get('suffix_reused_tasks')}"
        if br.get("task_evidence_missing"):
            return f"no completed task for {br['task_evidence_missing'][:5]}"
        try:
            _, entries = verify_chain(await self._sources(br["runs"]), self.engine, self.exp.scenario_arg(),
                                      first={"kind": "branch", "branch_of": cp["owner_run"], "after_decision": k,
                                             "state": cp["state"]})
            own = [s["record"] for s in br["steps"][k:]]
            if [core.canonical(x["record"]) for x in entries] != [core.canonical(r) for r in own]:
                return "the service's records of the branch are not the branch's row"
            seals = await self._seals(br["runs"])
        except BranchWithheld as exc:
            return str(exc)
        except Exception as exc:  # noqa: BLE001 - a read or verification that did not answer: stated, ids kept
            return f"verification unavailable: {type(exc).__name__}: {exc}"
        unsealed = [rid for rid in br["runs"] if not (seals.get(rid) or {}).get("verified")]
        if unsealed:
            return f"run(s) {unsealed} not verified by Gleitzeit against their seals"
        if job.get("intervention") and (br.get("intervention") or {}).get("status") not in ("applied", "rejected"):
            return f"the intervention was {br['intervention']['status']} at decision {k + 1}"
        return None

    def _bind(self, job: Dict, o: Dict, cp: Dict) -> None:
        """The job against the verified original: the spec it submits is the one its operation names, and for an
        intervention the targets are exactly the role's keys at k + 1 by its rule (first / all), read from the
        service's record of decision k + 1 - not another moment, actor or role. BranchWithheld otherwise."""
        from .branch import BranchWithheld
        k = job["k"]
        if job.get("intervention"):
            roles = [core.who(key, self.engine)["role"] for key in cp["next"]["decided"]]
            role, rule = job.get("role") or self.exp.role, job.get("rule") or (
                "first" if job.get("decider") else "all")
            keys = [key for key, r in zip(cp["next"]["decided"], roles) if r == role]
            expected = keys[:1] if rule == "first" else keys
            targets = list(job["targets"] if "targets" in job else ([job["decider"]] if job.get("decider") else []))
            if not expected:
                raise BranchWithheld(f"no decision of role {role!r} at decision {k + 1} (the service records "
                                     f"{cp['next']['decided']})")
            if targets != expected:
                raise BranchWithheld(f"the intervention's targets {targets} are not the role's {rule} keys at decision "
                                     f"{k + 1} - {expected}, as the service records them")
            if job.get("decider") is not None and job["decider"] != expected[0]:
                raise BranchWithheld(f"the decider {job['decider']} is not the first of role {role!r} at {k + 1}")
            spec = intervention_spec(o["agent"], k, expected, job["action"])
        else:
            spec = f"{o['agent']}>{job['alt']}@{k}"
        if (job.get("spec") or spec) != spec:
            raise BranchWithheld(f"the job's spec {job.get('spec')!r} is not its operation's {spec!r}")

    async def checkpoint_branch(self, original: Dict, job: Dict, spec: str, cp: Dict, cap: Dict,
                                plans: List[Dict]) -> Dict:
        """The branch side of a pair: a fresh continuation (lineage kind "branch") from the verified state after k,
        with the checkpoint's exact source - nothing of the prefix submitted or decided again - continued like any
        world. Its row holds the inherited history 1..k (counted once, executed zero times) and its own steps."""
        e, cfg, k = self.exp, original["config"], job["k"]
        state = cp["state"]
        sent: List[str] = []
        SENT.set(sent)                                 # this task's own list (a pair runs in its own task)
        bid = f"{original['id']}/k{k}-{job['alt']}"
        try:
            return await self._checkpoint_branch(original, job, spec, cp, cap, plans, state, sent)
        except Exception as exc:  # noqa: BLE001 - a malformed result: the runs it started are kept and named
            if not sent:
                raise
            row = self._record(bid, cfg, job["alt"], "checkpoint_branch", [], original["start"], [], 0.0,
                               f"error after submission: {type(exc).__name__}: {exc} - runs {sent} were submitted "
                               "and may have spent; not resent")
            row.update(runs=list(sent), parent=original["id"], after_decision=k, spec=spec, branch_method="checkpoint")
            return row

    async def _checkpoint_branch(self, original, job, spec, cp, cap, plans, state, sent) -> Dict:
        e, cfg, k = self.exp, original["config"], job["k"]
        run, wall = await self._send(self.encounter_from, state, e.cast_of(spec), cp["owner_run"], k,
                                     core.digest(state), "branch", e.options, cap["K"], e.scenario_arg(),
                                     keys=cap["keys"], source=cp["source"])
        async def check(segments):
            return await self._segments_problem(segments, job, cp)
        runs, new, wall, problem = await self._follow(run, e.cast_of(spec), wall, state, plans, check=check,
                                                      first={"kind": "branch", "branch_of": cp["owner_run"],
                                                             "after_decision": k, "state": state})
        new = new if new is not None else []
        inherited = [{"record": h["record"], "state": h["state"]} for h in cp["history"]]
        rec = self._record(f"{original['id']}/k{k}-{job['alt']}", cfg, job["alt"], "checkpoint_branch", runs,
                           original["start"], inherited + new, wall, problem)
        owner_index = original["runs"].index(cp["owner_run"])
        reused = sorted(n for r in runs for n, t in (getattr(r, "tasks", None) or {}).items()
                        if isinstance(t, dict) and t.get("reused_from"))
        # every step of the branch has its task in the run's task list, completed (no evidence is not fresh)
        evidence = [f"{r.workflow_id}/{name}" for r in runs for name in r.results
                    if name.startswith("advance#") and ((getattr(r, "tasks", None) or {}).get(name) or {}).get(
                        "status") not in ("completed",)]
        rec.update(parent=original["id"], after_decision=k, spec=spec, capacity=plans, branch_method="checkpoint",
                   placement={**job.get("placement", {}), "owner_run": cp["owner_run"], "local": cp["local"],
                              "next_owner_run": cp["next"]["owner_run"], "next_local": cp["next"]["local"],
                              "next_decided": cp["next"]["decided"]},
                   inherited={"runs": original["runs"][:owner_index + 1], "through_decision": k},
                   inherited_moments=k, executed_moments=len(new),
                   executed_agent_calls=sum(len(s["record"]["decided"]) for s in new),
                   fresh_suffix=not reused, suffix_reused_tasks=reused,
                   task_evidence_missing=evidence)
        return rec

    async def full_rerun(self, original: Dict, k: int, alt: str, spec: Optional[str] = None) -> Dict:
        """The same counterfactual from the start: the original's policy up to k,
        then `alt` (or `spec`) - continued past the run's loop limit like the
        original and the branch, so it is compared as a whole world."""
        self._verified_original(original)     # the pair is scheduled on a verified original only
        e, cfg = self.exp, original["config"]
        spec = spec or f"{original['agent']}>{alt}@{k}"
        plans: List[Dict] = []
        cap = self._capacity("initial", e.cast_of(spec), plans, seed=cfg["seed"], world=world_of(cfg))
        run, wall = await self._send(self.encounter, cfg["seed"], e.cast_of(spec), None, None, None, e.options,
                                       cap["K"], e.scenario_arg(), world_of(cfg), keys=cap["keys"])
        start = (run.results.get("admit") or {}).get("state")
        if start is None:
            runs, steps, problem = [run], [], f"run {run.workflow_id}: {run.status} - no start state"
        else:
            runs, steps, wall, problem = await self._follow(run, e.cast_of(spec), wall, start, plans)
        rec = self._record(f"{original['id']}/full-k{k}-{alt}", cfg, spec, "full_rerun", runs, start, steps, wall,
                           problem)
        rec["capacity"] = plans
        rec.update(compares_to=f"{original['id']}/k{k}-{alt}", spec=spec)
        return rec

    async def guarded(self, job, wid: str, cfg: Dict, agent: str, method: str, planned: Optional[Dict] = None) -> Dict:
        """A world, branch or full rerun - and if it raises (the API unreachable, a
        client error), an incomplete row with the error instead: one failure
        never ends the experiment; the others are still run, checked and reported."""
        token = PLACE.set({"world": wid, "method": method, **({"job": planned} if planned else {})})
        try:
            return await job
        except Exception as e:  # noqa: BLE001 - reported as the row's reason
            return self._record(wid, cfg, agent, method, [], None, [], 0.0, f"error: {type(e).__name__}: {e}")
        finally:
            PLACE.reset(token)

    def _verified_original(self, original: Dict) -> None:
        """An original a branch or its full rerun builds on: its recorded start producer (kept from its first run)
        and every step record readable and compatible with this code - ProducerRefused before anything is planned
        or scheduled for the pair."""
        problem = original_problem(original, self.starts.get(original["id"]))
        if problem:
            from .identity import ProducerRefused
            raise ProducerRefused(problem)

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
               "executed_moments": len(records),           # a checkpoint branch: without its inherited 1..k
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
               # a named Planspiel capacity refusal at a moment of one of its runs, if any (its map not expanded)
               "capacity_refusal": next((f for f in (failure_of(r)[1] for r in runs if not r.ok) if f), None),
               "start": start, "steps": steps}
        self.rows.append(row)
        return row


LIMIT_MARKERS = ("the run would have", "versions already (limit", "max_items is")   # Gleitzeit's run limits


def segment(run) -> Dict:
    """A collected run as planspiel.trajectory.check reads it; Gleitzeit's result of the run where the client has it."""
    try:
        result = getattr(run, "result", None)
    except Exception:  # noqa: BLE001 - a run collected without its workflow function's result
        result = None
    state = result.get("state") if isinstance(result, dict) else None
    return {"run": run.workflow_id, "status": run.status, "results": run.results,
            "tasks": getattr(run, "tasks", None) or {}, "state": state}


def failure_of(run, continuation: int = 0) -> Tuple[str, Optional[str]]:
    """(why a run failed, the named Planspiel capacity refusal or None): a capacity refusal at a moment - with its
    task and run, a continuation counted; a failure at a Gleitzeit run limit - which Planspiel planned within the
    fixed deployment profile, so the server's limits may differ from it; any other failure as before."""
    from .capacity import REFUSAL
    errors = getattr(run, "errors", None) or {}
    where = f"run {run.workflow_id}" + (f" (continuation {continuation})" if continuation else "") + f": {run.status}"
    for name, error in errors.items():
        if REFUSAL in error:
            refusal = error[error.index(REFUSAL):]
            return f"{where} - {refusal} (task {name})", refusal
    for name, error in errors.items():
        if any(m in error for m in LIMIT_MARKERS):
            return (f"{where} - a Gleitzeit run limit: {error} (task {name}); Planspiel planned within the fixed "
                    "deployment profile (gleitzeit.limits.DEFAULTS) - the server's limits may differ from it", None)
    return f"run {run.workflow_id}: {run.status}", None


def prefix_reused(run, original_run: str, advance_tasks: Dict[str, str], k: int) -> bool:
    """Historical (replay branches, before 0.5.5) and the separate engine controls: Gleitzeit reused exactly the
    original's decisions 1..k - each of the replay's advance#1..k took its result from that task of the original
    run (reused_from "<run>/<task>"). A scientific branch no longer replays (checkpoint branches)."""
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


def _case_config(case) -> Optional[Dict]:
    """The world configuration a check's case belongs to: a row's own, a pair's original's - None if it names none."""
    row = case.get("original") if isinstance(case, dict) and isinstance(case.get("original"), dict) else case
    config = row.get("config") if isinstance(row, dict) else None
    return config if isinstance(config, dict) else None


def check(name: str, results: List[Optional[str]], cases: Optional[List] = None) -> Dict:
    """A check over its cases: passed, failed - or not executed (no case: zero
    comparisons are no evidence; a requested check that was not executed fails
    the experiment). Counts only: the cases of a check are replays, branches and
    reruns of the same worlds, not independent observations, so no interval is
    attached. `cases`: the rows or pairs the results belong to, one per result -
    then `seeds` and `configurations` are the independent seeds and the world
    configurations they cover; None where a case names no world, and `seeds`
    None where a configuration names no seed."""
    known = CHECKS.get(name)
    failures = [r for r in results if r]
    n = len(results)
    status = "not executed" if n == 0 else "failed" if failures else "passed"
    seeds = configurations = None
    affected: List[Dict] = []
    unidentified = len(failures)
    if cases is not None:
        cases = list(cases)
        if len(cases) != n:
            raise ValueError(f"check {name!r}: {n} results for {len(cases)} cases")
        configs = [_case_config(c) for c in cases]
        if all(c is not None for c in configs):
            if all("seed" in c for c in configs):            # a configuration without a seed names no seed
                seeds = len({json.dumps(c["seed"], sort_keys=True, default=str) for c in configs})
            configurations = len({json.dumps({k: v for k, v in c.items() if k != "seed"}, sort_keys=True, default=str)
                                  for c in configs})
        affected = [a for a in (_case_name(c) for c, r in zip(cases, results) if r) if a is not None]
        unidentified = len(failures) - len(affected)
    return {"check": known["name"] if known else name, "id": name if known else None,
            "scope": known["scope"] if known else None, "status": status, "n": n, "passed": n - len(failures),
            "seeds": seeds, "configurations": configurations, "failures": failures[:50],
            "affected": affected, "unidentified": unidentified}


def checks_word(checks: List[Dict]) -> str:
    """The checks of an experiment in one word, wherever one is shown: "failed" when a check failed or a check
    that applies did not run; "passed" when every check passed or does not apply. A run whose temporal-integrity
    check was not executed is never "passed" alone: its worlds ran and its other checks passed, and no comparison
    of the world configurations without a record is confirmatory."""
    if checks_failed(checks):
        return "failed"
    unrecorded = any(c.get("blocks") == "inference" and c.get("status") == "not executed" for c in checks)
    return "passed; temporal integrity not executed" if unrecorded else "passed"


def closing_lines(summary: Dict) -> List[str]:
    """The last line the command prints: the checks in one word, and what that word withholds."""
    word = checks_word(summary.get("checks") or [])
    more = (" - no comparison of the world configurations without a record is confirmatory"
            if word.endswith("not executed") else "")
    return ["", f"checks: {word}{more}"]

# The experiment's checks: a stable id, the name reports show, and the scope of a failure - "world" (the world of
# the failed case: every comparison that reads it) or "branch" (the branch of the failed pair: the effects derived
# from it, no comparison of originals). E3 is world scope: the original it names feeds the comparisons. A failed
# case that names no world or branch (`unidentified`) cannot be confined; E6 then has the scope "experiment".
CHECKS: Dict[str, Dict[str, str]] = {
    "runs_completed": {"scope": "world", "name": "runs completed (world ended, every Gleitzeit run succeeded)"},
    "e1_playback": {"scope": "world", "name": "E1 exact playback"},
    "e2_branch_fresh": {"scope": "branch",
                        "name": "E2 checkpoint branch = fresh full run (same final state; deterministic agents)"},
    "e2_converges": {"scope": "branch", "name": "E2 same policy converges (branch = original; deterministic agents)"},
    "e2_shared_prefix": {"scope": "branch", "name": "E2 the branch shares decisions 1..k with the original"},
    "e2_fresh_suffix": {"scope": "branch", "name": "E2 the branch started fresh from the verified state after k (no "
                                                   "prefix submitted, no reused task)"},
    "e2_placed": {"scope": "branch", "name": "E2 every requested branch was placed"},
    "e3_untouched": {"scope": "world", "name": "E3 original untouched by its branches"},
    "e2_intervention_applied": {"scope": "branch",
                                "name": "E2 the intervention was applied to its targets at decision k + 1 (forced "
                                        "with the supplied action; accepted or rejected by the scenario)"},
    "e5_invariants": {"scope": "world", "name": "E5 scenario invariants"},
    "e7_oracle": {"scope": "world", "name": "E7 scenario oracle (every complete world against its closed form)"},
    "e6_verified": {"scope": "world", "name": "E6 every run verified by Gleitzeit (history and evidence against its "
                                              "seals)"},
    # read from a record made for the scenario and world configuration (temporal.py), not run by the experiment
    "temporal_integrity": {"scope": "world", "name": "temporal integrity (recorded for the scenario and each world "
                                                     "configuration)"},
}
# passed; failed; not executed - the check applies and no case ran (it fails the experiment, like a failed one);
# not applicable - it does not apply to this experiment, with the reason (it fails nothing)
STATUSES = ("passed", "failed", "not executed", "not applicable")


def _case_name(case) -> Optional[Dict]:
    """What a failed case names: a row by its id, a pair by its original, branch, alternative and cut, a Gleitzeit
    run by its id and the row that holds it - or None."""
    if not isinstance(case, dict):
        return None
    if "run" in case and "row" in case:
        return {"run": case["run"], "row": case["row"]}
    if isinstance(case.get("original"), dict):
        return {"original": case["original"].get("id"), "branch": (case.get("branch") or {}).get("id"),
                "alt": case.get("alt"), "k": case.get("k")}
    return {"row": case["id"]} if "id" in case else None


def not_applicable(name: str, reason: str) -> Dict:
    """A check that does not apply to this experiment: listed with its reason, so that it can be told from a
    check that was forgotten. It has no case and fails nothing."""
    known = CHECKS[name]
    return {"check": known["name"], "id": name, "scope": known["scope"], "status": "not applicable", "n": 0,
            "passed": 0, "seeds": None, "configurations": None, "failures": [], "affected": [], "unidentified": 0,
            "reason": reason}


def checks_failed(checks: List[Dict]) -> List[Dict]:
    """The checks that fail an experiment: failed, or not executed (zero cases are no evidence). A check that is
    not applicable fails nothing. A check that blocks inference only (`blocks`: the temporal-integrity record)
    fails the experiment when it failed; not executed, it withholds confirmatory statements (stats.checks_in_scope)
    and the run itself stands."""
    return [c for c in checks if c.get("status") not in ("passed", "not applicable")
            and not (c.get("blocks") == "inference" and c.get("status") == "not executed")]


def _primary_problem(engine, primary: str) -> None:
    """The primary of an analysis: a compared metric of the scenario, or `reached:<time metric>` - whether the
    event of a time metric occurred, named beforehand."""
    if primary.startswith("reached:"):
        times = sorted(k for k, x in engine.METRICS.items() if x["kind"] == "time")
        if primary[len("reached:"):] not in times:
            raise ValueError(f"primary {primary!r}: `reached:` names a time metric of the scenario - one of {times}")
        return
    m = engine.METRICS.get(primary)
    if m is None or m["kind"] not in COMPARED:
        raise ValueError(f"primary {primary!r}: one of {sorted(k for k, x in engine.METRICS.items() if x['kind'] in COMPARED)}")


def recorded_environments(rows: List[Dict], starts: Optional[Dict]) -> Dict:
    """The environments an experiment's worlds were made in, as its summary lists them: the digests of the
    distinct environments of every decision record's producer (and of the recorded start of a world without
    steps), and how many steps or starts record none. The same reading as a comparison's (stats.environments_of)."""
    from . import stats
    found = stats.environments_of(rows, starts)
    missing = 0
    for r in rows:
        steps = r.get("steps") or []
        producers = [((s.get("record") or {}).get("engine") if isinstance(s, dict) else None) for s in steps] \
            or [stats._start_of(starts, r)]
        missing += sum(1 for p in producers if not (isinstance(p, dict) and p.get("environment")))
    return {"environments": sorted(core.digest(e) for e in found if e), "unrecorded": missing}


def requested_branches(exp) -> Dict[str, bool]:
    """The kinds of branch an experiment asks for: policy switches (`branching`) and interventions."""
    return {"switches": exp.branching is not None, "interventions": exp.interventions is not None}


def original_problem(row: Dict, start_producer: Optional[Dict]) -> Optional[str]:
    """Why an original row cannot be branched (branch.original_problem on its recorded start producer and step
    records), or None."""
    from .branch import original_problem as problem_of
    results: Dict = {"admit": {"engine": start_producer} if start_producer is not None else {}}
    for i, step in enumerate(row.get("steps") or [], 1):
        results[f"advance#{i}"] = {"record": step["record"]}
    return problem_of(results, row["id"])


def cut(n: int, depth: float) -> int:
    """The global cut for a requested depth on an original of n actual moments (n >= 2): k = max(1, min(n - 1,
    round(d * n))) - neither the first run's length nor a run's capacity enters it."""
    return max(1, min(n - 1, round(depth * n)))


def _placed(originals: List[Dict], of_agents, depths, alternatives, withheld: Optional[List]):
    """(original, k, [depths]) per complete original of `of_agents` - depths landing on one k coalesced; an original
    that cannot be branched (incomplete, fewer than 2 moments) recorded in `withheld` with every affected request."""
    for o in originals:
        if o["agent"] not in of_agents:
            continue
        n = o.get("moments") or 0
        reason = (None if o["ok"] and n >= 2 else
                  f"the original is incomplete ({o.get('incomplete') or 'not ok'})" if not o["ok"] else
                  f"the original has fewer than 2 moments ({n}) - there is no cut before its last")
        if reason:
            if withheld is not None:
                for alt in (alternatives(o) if callable(alternatives) else alternatives):
                    withheld.append({"original": o["id"], "alt": alt, "depths": list(depths), "reason": reason})
            continue
        ks: Dict[int, List[float]] = {}
        for d in depths:
            ks.setdefault(cut(n, d), []).append(d)
        for k, ds in sorted(ks.items()):
            yield o, k, ds, n


def _placement(o: Dict, k: int, depths: List[float], n: int) -> Dict:
    return {"depths": list(depths), "n": n, "k": k, "next": k + 1, "method": "checkpoint"}


def branch_jobs(originals: List[Dict], b: Optional["Branching"], withheld: Optional[List] = None) -> List[Dict]:
    """The branches to run: per complete original of a branched agent, per global cut k a requested depth lands on
    (cut), per alternative - the original's own agent first (convergence). Depths that land on the same k are one
    branch ({"k", "depths": [requested ...]}). A branch starts fresh from the original's verified state after k
    (a checkpoint branch): k is the world's, wherever its runs end. An original that cannot be branched is
    recorded in `withheld` with its reason and every affected request - never skipped silently."""
    jobs = []
    if not b:
        return jobs
    alternatives = lambda o: [o["agent"]] + [a for a in b.alternatives if a != o["agent"]]   # noqa: E731
    for o, k, depths, n in _placed(originals, b.of_agents, b.depths, alternatives, withheld):
        for alt in alternatives(o):
            jobs.append({"original": o, "k": k, "alt": alt, "depths": depths, "placement": _placement(o, k, depths, n)})
    return jobs


def intervention_jobs(originals: List[Dict], iv: Optional["Interventions"],
                      withheld: Optional[List] = None) -> List[Dict]:
    """The interventions to run: per complete original of `of_agents`, per global cut k a depth lands on (as for
    branches), per action, at decision k + 1. {"original", "k", "alt" (a label), "spec", "action", "depths",
    "placement"}; with decider "first" the spec names the first decider of decision k + 1 in the original - none
    there: withheld with its reason, as an original that cannot be branched."""
    jobs = []
    if not iv:
        return jobs
    labels = [f"do{i + 1}" for i in range(len(iv.actions))]
    for o, k, depths, n in _placed(originals, iv.of_agents, iv.depths, labels, withheld):
        role = o.get("role")
        targets = role_targets(o, k, role, iv.decider)
        if not targets:
            if withheld is not None:
                for label in labels:
                    withheld.append({"original": o["id"], "alt": label, "depths": list(depths),
                                     "reason": (f"the original records no roles of its deciders, so none can be taken "
                                                f"for role {role!r} at decision {k + 1}"
                                                if role is not None and not o.get("decided_roles") else
                                                f"no decision of role {role!r} at decision {k + 1} in the original "
                                                f"(decided there: {decided_at(o, k)})")})
            continue
        decider = targets[0] if iv.decider == "first" else None
        for i, action in enumerate(iv.actions):
            # the bound keys named in the spec, for first and all alike: the rerun forces no one else
            try:
                spec = intervention_spec(o["agent"], k, targets, action)
            except ValueError as exc:        # this request alone: withheld before either side, the rest go on
                if withheld is not None:
                    withheld.append({"original": o["id"], "alt": f"do{i + 1}", "depths": list(depths),
                                     "reason": f"the targets {targets} cannot be named in an intervention spec: "
                                               f"{exc}"})
                continue
            jobs.append({"original": o, "k": k, "alt": f"do{i + 1}", "spec": spec,
                         "action": action, "decider": decider, "targets": targets, "role": role, "rule": iv.decider,
                         "depths": depths, "intervention": True,
                         "placement": {**_placement(o, k, depths, n), "target": decider, "targets": targets,
                                       "role": role, "rule": iv.decider}})
    return jobs


def decided_at(o: Dict, k: int) -> List[str]:
    return list(o["steps"][k]["record"]["decided"]) if len(o.get("steps") or []) > k else []


def role_targets(o: Dict, k: int, role: Optional[str], rule: str, roles: Optional[List[str]] = None) -> List[str]:
    """The keys an intervention after decision k binds: of the original's decided keys at k + 1 (in their recorded
    order), those of `role` - the first ("first") or all ("all"). `roles`: the role of each decided key; default the
    row's own reading (decided_roles). A row without it says nothing about roles: with a compared role no key is
    bound - no decider is taken for that role unseen; without one (a scenario with a single role) every key."""
    keys = decided_at(o, k)
    if roles is None:
        recorded = o.get("decided_roles")
        if recorded and len(recorded) > k:
            roles = recorded[k]
        elif role is not None:
            return []
        else:
            roles = [role] * len(keys)
    mine = [key for key, r in zip(keys, roles) if role is None or r == role]
    return mine[:1] if rule == "first" else mine


def intervention_spec(agent: str, k: int, targets, action: Dict) -> str:
    """The spec forcing `action` on exactly the bound keys `targets` at decision k + 1 (A!k|t1|t2=action) - each
    key encoded (scenarios.encode_key) and checked to read back as itself; ValueError if one does not."""
    from .scenarios import encode_key, intervention
    keys = [targets] if isinstance(targets, str) else list(targets or [])
    spec = f"{agent}!{k}" + "".join(f"|{encode_key(key)}" for key in keys) + "=" + \
        json.dumps(action, sort_keys=True, separators=(",", ":"))
    back = intervention(spec)
    if back is None or back["deciders"] != keys:
        raise ValueError(f"the decision keys {keys} do not read back from the intervention spec")
    return spec


def deterministic(agent, scripted=()) -> bool:
    """Every agent of the spec (or cast) is a scripted policy - a fresh run
    must then repeat the world exactly. A model agent (whatever its backend) is not
    assumed deterministic, whatever its settings (selectors.deterministic); `scripted`: the
    scenario's declared policy names, which stay scripted whatever their spelling."""
    from .selectors import deterministic as scripted_only
    return scripted_only(agent, scripted)


def declared_names(exp: "Experiment") -> Dict[str, set]:
    """The experiment scenario's declared scripted policy names per role - none when no scenario is known (a
    cast counted on its own)."""
    from .scenarios import scripted_names
    scenario = getattr(exp, "scenario", None)
    return scripted_names(load(scenario)) if scenario is not None else {}


def _ratio(a, b) -> Optional[float]:
    return a / b if a is not None and b else None


def _mean(xs) -> Optional[float]:
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 4) if xs else None


BRANCH_METHOD = ("checkpoint: each scientific branch starts fresh from the original's verified state after decision "
                 "k - no prefix submitted, no inference for it; moments 1..k are the original's history, counted once "
                 "and executed zero times; the full rerun starts from the original's start after the branch succeeded")


def runtime_withheld(pairs: List[Dict]) -> List[Dict]:
    """The pairs withheld by the runner before either submission (the source, target or capacity did not hold),
    as withheld requests: {"original", "alt", "depths", "reason"}."""
    return [{"original": p["original"]["id"], "alt": p["alt"], "depths": list(p["depths"]), "k": p["k"],
             "reason": p["branch"]["incomplete"]} for p in pairs
            if str(p["branch"].get("incomplete") or "").startswith("withheld")]


def pair_invalid(p: Dict) -> Optional[str]:
    """Why a pair is not a valid comparison (not counted in E4), or None."""
    if str(p["branch"].get("incomplete") or "").startswith("withheld"):
        return "withheld before any submission"
    if not all(x["ok"] for x in (p["original"], p["branch"], p["full"])):
        return "incomplete"
    if p["branch"].get("fresh_suffix") is not True:
        return "not a fresh suffix"
    if p.get("intervention") and applied_problem(p):
        return "the intervention was not carried out"
    return None


def applied_problem(p: Dict) -> Optional[str]:
    """Why an intervention pair's branch did not carry out the requested operation at decision k + 1, or None: every
    bound target due, its decision forced with exactly the supplied action (intervention_outcome); the scenario's
    acceptance or rejection is the outcome, counted separately."""
    out = intervention_outcome(p["branch"], p)
    if out["status"] in ("applied", "rejected"):
        return None
    wrong = sorted(t for t, v in out["targets"].items() if v["status"] not in ("applied", "rejected"))
    return (f"{p['branch']['id']}: the action was not forced at decision {p['k'] + 1} on {wrong or 'its targets'} "
            f"({out['status']}{': ' + out['reason'] if out.get('reason') else ''})")


def evaluate(rows: List[Dict], pairs: List[Dict], engine: ModuleType, branching: bool,
             isolation: Dict[str, Optional[str]], verified: Dict[str, Any],
             withheld: Optional[List[Dict]] = None, requested: Optional[Dict[str, bool]] = None,
             temporal_records: Optional[List] = None) -> Dict:
    """The checks (E1-E3, E5, E6) and E4 from the rows and pairs the runs gave.
    requested: {"switches", "interventions"} - the kinds of branch the experiment asked for (requested_branches).
    Whether a check of one kind applies is decided from it, never from the pairs that exist: a kind that was
    requested and has no pair is "not executed". A call that does not say assumes nothing: both kinds apply.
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
    by_id = {r["id"]: r for r in rows}                 # a case named by its original's id: its world
    sampled = [p for p in pairs if not p.get("deterministic", True)]

    switches = [p for p in exact if p["alt"] == p["original"]["agent"]]
    intervened = [p for p in pairs if p.get("intervention")]
    asked = {"switches": True, "interventions": True, **(requested or {})}
    no_branches = "the experiment has no branches"

    def branch_check(name, results, cases, applies=True, why=""):
        """A check of branches: not applicable without branching, or where it has no kind of case to apply to."""
        if not branching:
            return not_applicable(name, no_branches)
        return check(name, results, cases) if applies else not_applicable(name, why)

    checks = [
        check("runs_completed", [None if r["ok"] else f"{r['id']}: {r.get('incomplete') or r['statuses']}"
                                 for r in rows], rows),
        check("e1_playback", [playback_check(r, engine) for r in rows], rows),
        branch_check("e2_branch_fresh",
                     [compared(p, lambda p: None if p["branch"]["final_hash"] == p["full"]["final_hash"] else
                               f"{p['branch']['id']}: the branch and a fresh run differ") for p in exact], exact,
                     bool(exact or not sampled),      # model agents only: measured below, not checked
                     "every pair has a model agent: the difference is measured, not checked"),
        branch_check("e2_converges",
                     [compared(p, lambda p: None if p["branch"]["final_hash"] == p["original"]["final_hash"]
                               else f"{p['branch']['id']}: differs from the original") for p in switches], switches,
                     bool(asked["switches"]) and bool(exact or not sampled),
                     "no policy switch was requested" if not asked["switches"] else
                     "every pair has a model agent: the difference is measured, not checked"),
        branch_check("e2_shared_prefix",
                     [None if len(p["branch"]["steps"]) >= p["k"] and
                      [s["record"]["resulting_state_hash"] for s in p["branch"]["steps"][:p["k"]]]
                      == [s["record"]["resulting_state_hash"] for s in p["original"]["steps"][:p["k"]]]
                      else f"{p['branch']['id']}: differs before decision {p['k']}" for p in pairs], pairs),
        branch_check("e2_fresh_suffix",
                     [compared(p, lambda p: None if p["branch"].get("fresh_suffix") is True
                               and p["branch"].get("inherited_moments") == p["k"]
                               and len(p["branch"]["steps"]) > p["k"]
                               and p["branch"]["steps"][p["k"]]["record"]["previous_state_hash"]
                               == p["original"]["steps"][p["k"] - 1]["record"]["resulting_state_hash"]
                               else f"{p['branch']['id']}: not a fresh suffix from the original's state after "
                                    f"{p['k']} (reused {p['branch'].get('suffix_reused_tasks')})") for p in pairs],
                     pairs),
        branch_check("e2_placed",
                     [f"{w['original']} {w['alt']} at depths {w['depths']}: {w['reason']}" for w in (withheld or [])]
                     + [f"{p['branch']['id']} at depths {p['depths']}: {p['branch']['incomplete']}"
                        if str(p["branch"].get("incomplete") or "").startswith("withheld") else None for p in pairs],
                     [by_id.get(w["original"]) for w in (withheld or [])] + list(pairs)),
        branch_check("e3_untouched", list(isolation.values()), [by_id.get(k) for k in isolation]),
        branch_check("e2_intervention_applied", [compared(p, applied_problem) for p in intervened], intervened,
                     bool(asked["interventions"]), "no intervention was requested"),
        check("e5_invariants", [invariants_check(r, engine) for r in rows], rows),
        check("e7_oracle", [oracle_check(r, engine) for r in rows if r["ok"]], [r for r in rows if r["ok"]])
        if hasattr(engine, "oracle") else not_applicable("e7_oracle", "the scenario has no closed-form oracle"),
    ]
    from .branch import verification_problem
    # E6 by Gleitzeit run: a failed run is named with the row that holds it; one that no row holds cannot be
    # confined to a world, so the check's scope is then the whole experiment
    holder = {rid: x["id"] for x in list(rows) + [p[s] for p in pairs for s in ("original", "branch", "full")]
              for rid in x.get("runs") or []}
    e6 = check("e6_verified", [verification_problem(wid, v) for wid, v in verified.items()],
               [{"run": wid, "row": holder.get(wid)} for wid in verified])
    e6["unidentified"] = sum(1 for a in e6["affected"] if a["row"] is None)
    if e6["unidentified"]:
        e6["scope"] = "experiment"
    checks.append(e6)
    # temporal integrity: not run here - read from the records made for the scenario and each world configuration
    # (those supplied, then the packaged one); without a usable record it is not executed, never passed
    from .temporal import experiment_check
    checks.append(experiment_check(engine, rows, temporal_records))

    # E4 efficiency per requested depth - valid pairs only (complete, a fresh suffix, the operation carried out);
    # ratios per pair, a zero denominator (a wall time rounded to 0) gives no ratio; every requested depth is
    # listed, also with no pair, and what was left out is counted by its reason
    from .branch import verification_problem as _unverified

    def evidence(p) -> Optional[str]:
        """Why this pair's own evidence does not hold (left out of E4), or None - the checks the report makes, joined
        to the pair: completion, refusal and the intervention (pair_invalid); its original's isolation (E3); the final
        verification of every run it depends on - original, branch, rerun (E6; missing is not verified); playback of
        its three rows (E1); the shared history 1..k and every fresh-start condition (E2). An outcome difference
        alone is a result, not a reason."""
        base = pair_invalid(p)
        if base:
            return base
        if isolation.get(p["original"]["id"]) is not None:
            return "isolation of its original failed (E3)"
        for side in ("original", "branch", "full"):
            for rid in p[side].get("runs") or []:
                v = verified.get(rid)
                if v is None or _unverified(rid, v):
                    return f"final verification of its {side}'s runs failed or is missing (E6)"
        b, o, k = p["branch"], p["original"], p["k"]
        if len(b["steps"]) < k or [s["record"]["resulting_state_hash"] for s in b["steps"][:k]] \
                != [s["record"]["resulting_state_hash"] for s in o["steps"][:k]]:
            return "the shared history 1..k differs (E2)"
        if not (b.get("inherited_moments") == k and len(b["steps"]) > k
                and b["steps"][k]["record"]["previous_state_hash"] == o["steps"][k - 1]["record"]["resulting_state_hash"]):
            return "not a fresh start from the original's state after k (E2)"
        for side in ("original", "branch", "full"):
            if playback_check(p[side], engine):
                return f"playback of its {side} failed (E1)"
        return None
    reasons = {id(p): evidence(p) for p in pairs}           # one selection for every E4 field

    efficiency = []
    for depth in sorted({d for p in pairs for d in p["depths"]} | {d for w in (withheld or []) for d in w["depths"]}):
        mine = [p for p in pairs if depth in p["depths"]]
        sel = [p for p in mine if reasons[id(p)] is None]
        excluded: Dict[str, int] = {}
        for p in mine:
            reason = reasons[id(p)]
            if reason:
                excluded[reason] = excluded.get(reason, 0) + 1
        not_placed = sum(1 for w in (withheld or []) if depth in w["depths"])
        if not_placed:
            excluded["not placed (withheld before any submission)"] = not_placed
        bad = [p for p in mine if reasons[id(p)]]
        efficiency.append({
            "depth": depth, "n": len(sel), "after_decision": sorted({p["k"] for p in sel}),
            "requested": len(mine) + not_placed, "excluded": excluded,
            "incomplete": sum(1 for p in mine if incomplete(p)),
            # what the runner does not measure: unknown, not zero
            "model_attempts": "unknown", "observed_requests": "unknown", "metadata_requests": "unknown",
            "verification_s": _mean([p["branch"].get("verification_s") for p in sel]) if sel else None,
            "failure_cost": {"pairs": len(bad), "runs": sum(len(p["branch"].get("runs") or []) +
                                                             len(p["full"].get("runs") or []) for p in bad),
                             "wall_s": round(sum((p["branch"].get("wall_s") or 0) + (p["full"].get("wall_s") or 0)
                                                 for p in bad), 3)},
            "branch_over_full": {
                "moments": _mean([_ratio(p["branch"]["executed_moments"], p["full"]["moments"]) for p in sel]),
                "agent_calls": _mean([_ratio(p["branch"]["executed_agent_calls"], p["full"]["agent_calls"])
                                      for p in sel]),
                "wall_s": _mean([_ratio(p["branch"]["wall_s"], p["full"]["wall_s"]) for p in sel])},
            "full_rerun": {"wall_s": _mean([p["full"]["wall_s"] for p in sel]),
                           "moments": _mean([p["full"]["moments"] for p in sel]),
                           "agent_calls": _mean([p["full"]["agent_calls"] for p in sel]),
                           "recorded_bytes": _mean([p["full"]["recorded_bytes"] for p in sel])},
            "checkpoint_branch": {"wall_s": _mean([p["branch"]["wall_s"] for p in sel]),
                                  "moments": _mean([p["branch"]["executed_moments"] for p in sel]),
                                  "agent_calls": _mean([p["branch"]["executed_agent_calls"] for p in sel]),
                                  "inherited_moments": _mean([p["branch"].get("inherited_moments") for p in sel]),
                                  "runs": _mean([len(p["branch"]["runs"]) for p in sel]),
                                  "recorded_bytes": _mean([p["branch"]["recorded_bytes"] for p in sel])},
            "basis": ("descriptive: newly executed work of the checkpoint branch relative to a fresh full run; the "
                      "inherited moments 1..k were executed zero times, not measured savings"),
            "playback": {"wall_s": _mean([p["full"].get("playback_s") for p in sel]),
                         "moments": _mean([p["full"]["moments"] for p in sel]), "agent_calls": 0},
        })
    # model agents: agreement of a checkpoint branch with a fresh run - a measurement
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

# What the counts of a plan are. The name is kept from 0.5.4, when Gleitzeit's client could send a submission twice;
# Gleitzeit 0.6.0's client sends a write at most once (client/mixins/retry.py; its CHANGELOG, 0.5.9).
DUPLICATE_SUBMISSION_NOTE = (
    "intended execution: these counts are what the runner intends to submit. A submission is sent at most once; "
    "one whose answer is lost has an unknown outcome - its run may exist or not - and is not sent again, so the "
    "counts do not say what ran under submission failures")


def _model_roles(exp: "Experiment", spec: str) -> int:
    """How many deciding roles of a world with `spec` are played by model agents (each decision a model call)."""
    cast = exp.cast_of(spec)
    names = declared_names(exp)                        # each role's agent read with that role's names
    parts = list(cast.items()) if isinstance(cast, dict) else [(None, cast)]
    return sum(0 if deterministic({r: p} if r is not None else p, names) else 1 for r, p in parts)


METADATA_NOTE = ("not bounded - Gleitzeit's workers may ask a provider about a model (e.g. Ollama /api/show, "
                 "/api/tags) apart from inference")
ATTEMPTS_PER_MODEL_TASK = 3          # Gleitzeit's default retry policy: 1 attempt + up to 2 retries (pinned 9a91ab944)
ATTEMPTS_ASSUMPTION = (
    "conditional on Gleitzeit's default retry policy: a model task without its own retry setting gets 3 attempts "
    "(the first and up to 2 retries - Gleitzeit docs/features/retries.md); a task's or the workflow's retry settings "
    "at runtime can change that, so this is an allowance under the stated policy, not a guarantee")
REQUESTS_REASON = (
    "no ceiling can be justified: an attempt can send more than one HTTP request to a provider (e.g. following a "
    "redirect), delivery is at-least-once, and retries are configurable at runtime - the model decisions and the "
    "conditional attempts are what is bounded")


def execution_bound(exp: "Experiment", engine: Optional[ModuleType] = None) -> Dict:
    """An upper bound of what the runner may do for `exp` (F2, 0.5.4; from declared keys since 0.5.5) - computed
    from the experiment alone, nothing is run. Counts every job the runner can start - originals; per branched
    original, per depth and per alternative (its own agent first: the convergence branch), a checkpoint branch and a
    full rerun; per intervention original, per depth and per action, a checkpoint branch and a full rerun - each with
    up to
    max_runs Gleitzeit runs (its continuations), each run up to the moment cap. Per moment, every map of the job's
    cast holds at most its declared maximum of pending decision keys (planspiel.capacity: the scenario's MAX_PENDING
    of that configuration's own initial state, or max_pending; a scripted map without one, its item limit) - all
    maps for logical decisions, model maps for model decisions. Distinguishes the submitted workflows (Gleitzeit
    runs), the logical decisions, the model decisions, the model-call attempts - conditional on Gleitzeit's default
    retry policy (attempts_assumption) - and the provider (HTTP) requests, which no attempt allowance bounds:
    "unknown" with provider_requests_reason whenever a model is in the plan, 0 only for a plan with no model.
    Metadata requests are not bounded. A bound that cannot be given is "unknown", with the reason."""
    from .capacity import CapacityRefused, plan
    from .scenarios import deciding
    engine = engine or exp.engine()
    roles = deciding(engine)
    fam = exp.continuations
    jobs = ({"prefix_parents": 0, "continuation_children": 0} if fam is not None else
            {"originals": 0, "branch_checkpoints": 0, "branch_reruns": 0, "intervention_checkpoints": 0,
             "intervention_reruns": 0})
    decisions, requests, unknown, basis = 0, 0, [], []
    runs_total = moments_total = 0
    populations = []
    per_run = exp.max_runs * exp.moment_cap()
    cache: Dict[str, Tuple[int, int]] = {}
    for cfg in exp.world_configs():
        populations.append(cfg.get("patients"))
        if fam is not None:            # a continuation family: one parent run of exactly k moments; each child occurrence its own runs
            entries = [("prefix_parents", exp.parent_cast(), None, 1, fam.prefix.decisions)] + [
                ("continuation_children", j["cast"], j["options"], exp.max_runs, per_run) for j in exp.child_jobs()]
        else:
            entries = []
        for agent in ([] if fam is not None else exp.agents_or_none()):
            specs = [("originals", agent)]
            b, iv = exp.branching, exp.interventions
            if b and agent in b.of_agents:
                for _ in b.depths:
                    for alt in [agent] + [a for a in b.alternatives if a != agent]:
                        specs += [("branch_checkpoints", f"{agent}>{alt}@1"), ("branch_reruns", f"{agent}>{alt}@1")]
            if iv and agent in iv.of_agents:
                for _ in iv.depths:
                    for _a in iv.actions:
                        specs += [("intervention_checkpoints", agent), ("intervention_reruns", agent)]
            entries += [(kind, exp.cast_of(spec), exp.options, exp.max_runs, per_run) for kind, spec in specs]
        for kind, cast, options, runs, moments in entries:
                jobs[kind] += 1
                runs_total += runs
                moments_total += moments
                if not roles:
                    continue
                spec = cast
                key = json.dumps([cast, options, cfg], sort_keys=True, default=str)
                if key not in cache:
                    try:
                        r = plan("initial", cast, exp.scenario_arg(), seed=cfg["seed"],
                                 world=world_of(cfg), options=options, planned=exp.planned_casts(),
                                 max_moments=exp.moment_cap(), limits=exp.limits, max_pending=exp.max_pending)
                        maps = r["maps"]
                        cache[key] = (sum(m["n_max"] for m in maps), sum(m["n_max"] for m in maps if m["model"]))
                        for m in maps:
                            if m["n_max_source"] != "declared":
                                basis.append(f"{m['name']}: no declared maximum - bounded by the map's item limit "
                                             f"{m['n_max']}")
                    except (CapacityRefused, ValueError, TypeError) as e:
                        cache[key] = None
                        unknown.append(f"configuration {cfg} with {spec}: no bound ({e})")
                if cache[key] is None:
                    continue
                per_moment, model_per_moment = cache[key]
                decisions += moments * per_moment
                requests += moments * model_per_moment
    total_jobs = sum(jobs.values())
    informants = hasattr(engine, "informant")
    out = {"jobs": jobs, "worlds": jobs["prefix_parents"] if fam is not None else jobs["originals"],
           "max_runs": exp.max_runs, "max_moments": exp.moment_cap(),
           # how a branch runs and what it costs: a fresh continuation from the original's verified state after k
           "branch_method": BRANCH_METHOD if (exp.branching or exp.interventions) else None,
           "deciding_roles": roles, "population_per_configuration": populations,
           "submitted_workflows_at_most": runs_total,
           "decision_moments_at_most": moments_total,
           "logical_decisions_at_most": "unknown" if unknown else decisions,
           # logical model decisions (this was provider_requests_at_most before the S4b follow-up)
           "model_decisions_at_most": "unknown" if unknown else requests,
           "model_attempts_at_most": "unknown" if (unknown or informants) else requests * ATTEMPTS_PER_MODEL_TASK,
           "attempts_assumption": ATTEMPTS_ASSUMPTION,
           "provider_requests_at_most": 0 if not (unknown or informants or requests) else "unknown",
           "provider_requests_reason": None if not (unknown or informants or requests) else (
               REQUESTS_REASON + ("; informants answer through models too" if informants else "")),
           "metadata_requests": METADATA_NOTE,
           "basis": ["per moment, each map's declared maximum of pending decision keys (planspiel.capacity), for "
                     "each configuration's own initial state"] + list(dict.fromkeys(basis)),
           "unknown": unknown + (["informants answer through models: their requests are not bounded here"]
                                 if informants else []),
           "intended_execution": DUPLICATE_SUBMISSION_NOTE}
    return out


def analysis_of(exp: "Experiment", rows: List[Dict], pairs: List[Dict], engine: ModuleType, checks: List[Dict],
                starts: Optional[Dict[str, Optional[Dict]]] = None) -> Dict:
    """The summary's analysis entries; a preview's worlds are descriptive only (F1): outcomes, no
    comparison, no conditions, no intervention effects - nothing inferential is drawn from a preview."""
    if exp.preview:
        out = analyse(exp.model_copy(update={"analysis": None}), rows, [], engine, checks, starts)
        return {**out, "comparisons": None, "conditions": None, "interventions": []}
    return analyse(exp, rows, pairs, engine, checks, starts)


def recorded_variation(exp: "Experiment") -> Dict:
    """What the summary (checks.json) records of the parameter variation: the varied parameters and the
    acknowledgement that declared policies keep their defaults (F5) - experiment.yaml has both as given."""
    return {**({"parameters": exp.parameters} if exp.parameters else {}),
            **({"fixed_policy_parameters": exp.fixed_policy_parameters} if exp.fixed_policy_parameters else {})}


async def run_experiment(exp: Experiment, out: str, snapshot: Optional[str] = None,
                         submissions: Optional[str] = None, temporal_records: Optional[List] = None) -> Dict:
    """snapshot: the hash of the Studio snapshot (model + experiment + identities) this experiment was
    approved for - an input of every world's first Gleitzeit run, and in the summary."""
    from .branch import history, task_results, verification_counts, verify_runs
    runner = Runner(exp, snapshot, submissions)
    engine = runner.engine
    t_start = time.perf_counter()
    configs = exp.world_configs()
    withheld: List[Dict] = []                  # requests that cannot be placed: visible, never skipped
    families: List[Dict] = []
    if exp.continuations is not None:          # a continuation family: each world's bounded parent, then its children - nothing else
        families = list(await asyncio.gather(*(runner.family(c) for c in configs)))
        originals = [f["parent"] for f in families]
        jobs: List[Dict] = []
    else:
        originals = await asyncio.gather(*(runner.guarded(runner.world(c, a), world_id(c, a, exp.axes(engine)), c,
                                                          a, "original") for c in configs
                                           for a in exp.agents_or_none()))
        jobs = branch_jobs(originals, exp.branching, withheld) + intervention_jobs(originals, exp.interventions,
                                                                                   withheld)
    to_branch = {j["original"]["id"]: j["original"] for j in jobs}
    # E3 before: what the originals that will be branched look like now
    async def graph_state(wid):
        # the graph only: the evidence's state may move on (pending -> sealed) without any change
        try:
            h = await history(wid)
            return {"graph": h["graph"], "versions": h["versions"]}, core.digest(await task_results(wid))
        except Exception as e:  # noqa: BLE001 - E3 reports it
            return {"graph": {"verified": None}, "error": f"{type(e).__name__}: {e}"}, None

    # every run of the original, before and after its pairs (E3) - a change to any of them fails it
    before = {i: [await graph_state(rid) for rid in o["runs"]] for i, o in to_branch.items()}

    # each pair: the checkpoint branch, and its full rerun only after the branch succeeded (Runner.pair)
    results = await asyncio.gather(*(runner.pair(j) for j in jobs))
    pairs = []
    for j, (br, full) in zip(jobs, results):
        br["requested_depths"] = full["requested_depths"] = j["depths"]
        spec = exp.cast_of(j.get("spec") or f"{j['original']['agent']}>{j['alt']}@{j['k']}")
        pairs.append({**j, "branch": br, "full": full, "deterministic": deterministic(spec, declared_names(exp))})
    after = {i: [await graph_state(rid) for rid in o["runs"]] for i, o in to_branch.items()}

    def isolated(i):
        for rid, b, a in zip(to_branch[i]["runs"], before[i], after[i]):
            if a[1] is None or b[1] is None:
                return f"{i}: run {rid} could not be read - {a[0].get('error') or b[0].get('error')}"
            if b != a or not a[0]["graph"].get("verified"):
                return f"{i}: run {rid} changed"
        return None
    isolation = {i: isolated(i) for i in before}
    wall_total = round(time.perf_counter() - t_start, 1)

    rows = runner.rows
    competed = sum(1 for r in rows for s in r["steps"] for a in s["record"].get("allocations", [])
                   if a.get("competing", 1) >= 2)
    # E6: Gleitzeit's own verification of every run - its history (graph) AND its evidence
    # against its seals; runs not sealed yet are asked again, together, up to a bound
    verified = await verify_runs([wid for r in rows for wid in r["runs"]], timeout_s=exp.evidence_timeout_s)
    ev = evaluate(rows, pairs, engine, exp.branching is not None or exp.interventions is not None, isolation,
                  verified, withheld, requested=requested_branches(exp), temporal_records=temporal_records)
    recorded = recorded_environments(rows, runner.starts)
    environments = recorded["environments"]

    from .identity import scenario_identity
    found = analysis_of(exp, rows, pairs, engine, ev["checks"], runner.starts)   # the analysis (analysis.py)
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
               # how the table's descriptive intervals were made, once - None when no row has one (analysis.py);
               # a summary written before 0.5.5 has no such entry
               "outcome_intervals": found["outcome_intervals"],
               # the environment the analysis ran in - apart from those of the worlds ("environments", from the records)
               "analysis_environment": found.get("analysis_environment"),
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
               "environments_unrecorded": recorded["unrecorded"],
               # every request that did not become a verified pair: withheld at placement, or by the runner
               **({"branching": {"method": BRANCH_METHOD, "pairs": len(pairs),
                                 "withheld": withheld + runtime_withheld(pairs),
                                 "placements": [{"original": p["original"]["id"], "alt": p["alt"],
                                                 **p.get("placement", {}),
                                                 **{k: p["branch"].get("placement", {}).get(k)
                                                    for k in ("owner_run", "local", "next_owner_run", "next_local")}}
                                                for p in pairs]}}
                  if exp.branching is not None or exp.interventions is not None else {}),
               "interventions": found["interventions"],
               **({"continuations": family_summary(exp, families)} if exp.continuations is not None else {}),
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



def family_summary(exp: Experiment, families: List[Dict]) -> Dict:
    """What a continuation family ran: the prefix, each parent, the parents whose world ended at or before k,
    and every child occurrence - complete, or withheld with its reason. Parent work and child work apart."""
    children = [c for f in families for c in f["children"]]
    return {"prefix": {"agent": exp.continuations.prefix.agent, "decisions": exp.continuations.prefix.decisions},
            "parents": len(families),
            "parents_complete": sum(1 for f in families if f["parent"]["ok"]),
            "ended_before_k": [f["parent"]["id"] for f in families if f["parent"].get("ended_before_k")],
            "parent_runs": sum(len(f["parent"]["runs"]) for f in families),
            "child_runs": sum(len(c["runs"]) for c in children),
            "children": {"planned": len(children), "complete": sum(1 for c in children if c["ok"]),
                         "withheld": [{"id": c["id"], "reason": c.get("incomplete")} for c in children
                                      if not c["ok"]]}}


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


def read_file(path: str) -> Dict:
    """An experiment file as a dict. In `options:` a key given twice with different values at one level is
    refused (YAML would keep the last silently); the same value twice is accepted."""
    from .settings import read_yaml
    with open(path) as f:
        return read_yaml(f.read())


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
    parser.add_argument("--temporal-record", action="append", default=[], metavar="FILE",
                        help="a temporal-integrity record of the scenario for this experiment's world configurations "
                             "(python -m planspiel.temporal make), read before the packaged one; repeatable. Without "
                             "a usable record no comparison is confirmatory")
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
    try:
        raw = read_file(args.experiment)
    except ValueError as e:                     # two values for one setting at one level
        sys.exit(f"{args.experiment}: {e}")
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
        yaml.safe_dump({**raw, **exp.decision_policy(), "_engine": engine_identity(), **({"_snapshot": args.snapshot} if args.snapshot else {})},
                       f, sort_keys=False)
    for notice in exp.notices():                # before anything runs: what this analysis can and cannot show
        print(f"notice: {notice}", file=sys.stderr)
    from . import temporal as _temporal
    records = [record if problem is None else problem
               for record, problem in (_temporal.read(path) for path in args.temporal_record)]
    summary = asyncio.run(run_experiment(exp, out, args.snapshot, args.submissions,
                                         **({"temporal_records": records} if records else {})))
    if args.educational:
        with open(os.path.join(out, "summary-educational.md"), "w") as f:
            f.write(markdown(summary, educational=True))
    print(markdown(summary, educational=args.educational))
    print("\n".join(closing_lines(summary)))
    # a check not executed (no case) fails too: zero comparisons are no evidence
    failed = checks_failed(summary["checks"])
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
