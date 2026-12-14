# API reference

The interfaces a researcher uses: defining a scenario (procedurally or declaratively), configuring an
experiment, the statistical analysis, interventions, and dataset export. Signatures are the code's -
`tests/test_api_reference.py` checks every one listed here against the installed package. How the
pieces fit together: [tutorial](tutorial-scenarios.md); both ways of writing a scenario side by side:
[scenarios.md](scenarios.md); the command line: [cli.md](cli.md).

Time is in whole **minutes** of the world's clock unless a scenario states otherwise (the queueing
reference counts seconds). Everything in a state is plain JSON.

## 1. A procedural scenario - the module contract

A scenario is a Python module. Load one with

```python
planspiel.scenarios.load(name='spondylodiscitis')
```

`name`: a packaged scenario, any importable module (`mylab.sepsis`), or a top-level module
(`treatment` for a file `treatment.py` on the path).

**Required:**

| Name | Signature | Returns / meaning |
|---|---|---|
| `SCENARIO` | dict | the scenario's parameters, with a `version` |
| `initial_state` | `initial_state(seed, **world)` | the world at its first decision moment (`core.new_state`, then `core.first_moment`) |
| `handle` | `handle(state, event)` | processes one event; returns the key of a decider who must decide now, or `None` |
| `validate` | `validate(state, key, action)` | `(applied, problem)` - the action as applied, or why not |
| `apply` | `apply(state, {key: action})` | applies the valid actions of one moment |
| `observe` | `observe(state, key)` | what that decider may see - never the hidden state |
| `observations` | `observations(state)` | `{key: observation}` for every pending decider |
| `finished` | `finished(state)` | `True`, `False`, or a string: the world's own end reason |
| `outcome` | `outcome(state, subject)` | `{measure: value}` for one subject |

**For experiments** (the runner knows no domain, only these):

| Name | Meaning |
|---|---|
| `WORLD` | the world axes: `{name: {type, default, short, doc, min?, max?}}` - `initial_state`'s keyword arguments an experiment varies |
| `METRICS` | each field of `outcome()`: `{kind, unit, better, safety, doc}`; `kind` time / grade / count / flag / category / truth / label; `better` `"lower"`, `"higher"` or `None`; `safety` marks a harm measure |
| `POLICIES` | scripted agents: `{name: observation -> action}`, or `{role: {name: ...}}` with `ROLES`; may live in a module `<scenario>_policies` |
| `ROLES` | `{role: {doc, decides}}` - several deciding roles; `decides: False` for an informant |
| `DECIDES = False` | nobody decides: every world runs to its end in `initial_state`, compared by world axis (no agents) |

**Optional:**

| Name | Meaning |
|---|---|
| `ACTIONS`, `choices(state, key, name)` | the form of an action per role (`enum`, `enum_from`, `type`/`min`/`max`, `when`), checked before `validate` |
| `REVEALING` | `{hidden variable: {observed field path: reason}}` - what observations are meant to reveal (the information check reports the rest) |
| `subjects(state)` | what outcomes are reported for (default: the patients) |
| `invariants(final)`, `invariants_always(state)` | what must hold at the end / in every state (check E5) |
| `oracle(final, agent, world)` | the world against a closed-form model (check E7) - problems, empty when it agrees |
| `truth(state)` | `{subject: {variable: value}}` - the hidden truth a dataset exports (default: each patient's `hidden`) |
| `redundant(world)` | a configuration that repeats another (left out of experiments) |
| `receive(state, key, input)`, `informant(state, key)` | a world that hears from outside (an informant simulated in Gleitzeit) |
| `prompt(observation)` | the text a model agent receives |
| `timeline(state, key)` | what happened to a subject, for pages and images |
| `SOURCE_MODULES` | helper modules of an external scenario - part of its source identity |

**Kernel functions a scenario uses** (`planspiel.core`):

```python
planspiel.core.new_state(seed, scenario, horizon_min, **extra)
planspiel.core.schedule(state, at, kind, priority=5, **payload)
planspiel.core.keyed(state, stream, key, at=None)
planspiel.core.keyed_gauss(state, stream, key, mu=0.0, sigma=1.0, at=None)
planspiel.core.draw(state, stream, at=None)
planspiel.core.gauss(state, stream, mu=0.0, sigma=1.0, at=None)
```

**The horizon** (`horizon_min`, contract 2 since 0.5.4; `docs/validation/0.5.4-remediation/horizon-oracle.md`):
- **Observation window [0, H]:** every event at a minute up to and including H is processed, in queue order
  (time, priority, order of scheduling), including events created at H.
- **After H:** no event is handled; such events stay in the queue.
- **Decision window [0, H):** nobody is asked to decide at H.

**The order of ends**, after each moment's events (all events at one minute, up to the next decision):
1. A terminal event (a scenario's handler noting that the world is over) does **not** stop processing at
   once. The remaining events of that moment, and of later moments up to the next decision or H, still run.
2. The horizon is checked first. If events at H were processed, or events after H remain in the queue, the
   world ends at the horizon, with clock H, even when the scenario's `finished()` would also say it is over.
3. Otherwise the scenario's `finished()` is asked. If it says so, the world ends with its own reason, at the
   clock of the last event.
4. Otherwise, if the queue is empty and nobody decides, the world ends with "no more events", also at the
   last event's clock. Subjects still present are then censored there, not at H.

`keyed` gives the uniform number that belongs to `(seed, stream, key)` - the same in every branch and
policy, whatever the order of asking; use it for anything that should stay aligned across
counterfactual worlds ([random-streams.md](random-streams.md)). `draw` is a counter per stream - its
values depend on how often it was asked. `at`: the minute the value takes effect (used by the temporal
integrity check).

```python
planspiel.core.step(state, actions, engine, inputs=None, observer=None)
planspiel.core.run(state, policy, engine, max_decisions=200)
planspiel.core.playback(start, records, engine, allow_other_engine=False)
planspiel.core.digest(value)
```

`step` returns `(state, observations, record)` - the new state, `{key: observation}` of the deciders
due next, and the transition record that replays the step exactly; `run` runs a world
locally with a policy (a function or a name) and returns `(final, records)`; `playback` re-executes
records and refuses another engine unless allowed.

**Shared resources** (`planspiel.resources`) - scanners, beds, vehicles, with bookings that have a
lifecycle:

```python
planspiel.resources.pool(units, free_from=0, attrs=None, variable=False)
planspiel.resources.allocate(state, name, ranked, rule, duration, choose='earliest_available')
planspiel.resources.allocate_joint(state, requests, rule, together=False)
planspiel.resources.release(state, name, booking, at=None, reason='')
planspiel.resources.cancel(state, name, booking, reason='')
planspiel.resources.block(state, name, unit, start, until, reason='')
planspiel.resources.move(state, name, unit, location, reason='')
planspiel.resources.available(state, name, at)
```

`allocate_joint` books in every pool or in none. Every operation is recorded; the timeline is checked
from the records.

## 2. A declarative scenario - `planspiel.model`

```python
planspiel.model.Model(name, version, horizon_min, subjects=10, arrival='0', params=None, doc='')
```

`arrival`: an expression for each subject's start minute (`index` is 1, 2, ...); `params`: named
constants the expressions use. Build the model, then give the module the contract:

```python
planspiel.model.compile_into(namespace, model, policies=None)
```

called in the scenario's module as `compile_into(globals(), M)`.

| Method | Meaning |
|---|---|
| `Model.baseline(name, expr, observed=False, visible_to=None, doc='')` | drawn once at the subject's start |
| `Model.state(name, init, update=None, on=(), doc='')` | latent; set by `init`, changed only when a trigger in `on` fires |
| `Model.measure(name, of, on=(), delay=0, visible_to=None, opportunity=None, doc='')` | collected at a trigger from the state then, released `delay` minutes later |
| `Model.event(name, at=None, after=None, when=None, on=(), mode='once', refractory=None, terminal=False, observed=False, visible_to=None, doc='')` | at a minute, after a drawn time, on a condition's rising edge (`when`), or on a trigger; `terminal` ends the subject |
| `Model.action(name, role, fields, on=(), available=None, effects=None, doc='')` | a role's decision at a trigger; `fields` is its form; `available` when it may be taken |
| `Model.outcome(name, expr, kind, unit=None, better=None, safety=False, doc='')` | a METRICS field, computed on the finished world |
| `Model.intervention(name, node, value, from_min=0, until_min=None, doc='')` | do(node = value) in a window - a WORLD axis value `intervention=name` |
| `Model.hook(name, fn, on=())` | procedural code at a trigger, `fn(state, subject)` (e.g. resources) |
| `Model.reveals(node, field, reason)` | declares an intended revelation (see `REVEALING`) |
| `Model.spec()`, `Model.digest()`, `Model.problems()` | the canonical model as JSON (model schema 2: with its declaration order), its digest, what is wrong with it |
| `Model.policy(name, role, fields, doc='')` | a declared scripted policy - `{field: expression}` over what `role` observes and the parameters; in `POLICIES` after `compile_into` |
| `Model.from_spec(spec, hooks=None)` | the model a canonical spec describes, rebuilt through the same constructors (every check again); its digest must equal the spec's. Schema 2 and this compiler's version, priorities, key scheme and temporal semantics only; hooks are code - their functions are passed in `hooks`, never looked up from the spec |

A model without actions decides nothing (`DECIDES = False`).

**Triggers** (`on=`): `"start"`, an event's name, `"released:<measure>"`, `"decided:<action>"`, and

```python
planspiel.model.every(minutes, origin=0, until=None)
```

**Effects** of an action:

```python
planspiel.model.set_(node, expr, delay=0, when=None)
planspiel.model.fire(event, delay=0, when=None)
```

**Expressions** are a restricted language, parsed and interpreted - never `eval`: numbers, names,
arithmetic, comparisons, `a if c else b`; `min max abs exp log sqrt floor ceil round clip`; the random
`normal lognormal uniform bernoulli exponential` (keyed - aligned across counterfactual worlds);
`occurred when previous elapsed` of a node; `index start now t via`. Element by element with examples:
[scenarios.md](scenarios.md#reference).

## 3. The experiment file

`python -m planspiel.experiment <file.yaml>` ([cli.md](cli.md)). Every field:

| Field | Default | Meaning |
|---|---|---|
| `name` | required | the experiment's name (output folder) |
| `scenario` | `spondylodiscitis` | a scenario name or module (`scenarios.load`), or `model:<path>` - a carried declarative model, its canonical spec as a JSON file, relative to the experiment file (since 0.5.4; [scenarios.md](scenarios.md#carried-models---a-model-as-data-since-054)) |
| `seeds` | required | `{start, stop}` or a list of seeds |
| `worlds` | `{}` | `{axis: [values]}` - every combination with every seed is one world; an axis left out takes its default |
| `parameters` | `{}` | a declarative model's parameters `{name: [values]}` - more world axes for sensitivity analysis (since 0.5.4): each combination is a world configuration, paired by seed and stratified like any axis; the world's values are in its scenario (every record's `scenario_hash`) and its effective model's digest in `runs.jsonl` (`model_digest`); a name the model does not declare, a world axis, or a value of another type is refused. Declared policies read the model's declared values, never a world's varied ones (blinded) - varying a parameter a declared policy reads needs `fixed_policy_parameters` |
| `fixed_policy_parameters` | `[]` | since 0.5.4 (F5): the acknowledgement, by name, that a varied parameter is also read by a declared policy, which keeps the model's default while the world takes the varied value. Without it such an experiment is refused; a name that is not both varied here and read by a declared policy is refused too (no general bypass). Recorded with the run (`experiment.yaml`, `checks.json`). Observations never carry parameters: a varied hidden parameter does not become visible to a policy |
| `description` | none | descriptive metadata (since 0.5.4) - in the summary and at the top of the report; not part of any identity |
| `research_question` | none | descriptive metadata (since 0.5.4), as `description` |
| `authors` | `[]` | descriptive metadata, a list of names (since 0.5.4) |
| `tags` | `[]` | descriptive metadata, a list of words (since 0.5.4) |
| `role` | the only deciding role | the role whose agents are compared |
| `agents` | `[]` | that role's agents (see agent specs below); empty for a scenario without decisions |
| `cast` | `{}` | one fixed agent for every other deciding role |
| `branching` | none | `{of_agents, depths [0.2, 0.5, 0.8], alternatives}` - switch the policy after decision k |
| `interventions` | none | `{of_agents, depths [0.5], actions, decider all/first}` - replace one decision, the policy continues |
| `analysis` | none | the prespecified analysis (section 4) |
| `concurrency` | 8 | Gleitzeit runs at once |
| `max_moments` | 90 | decision moments per Gleitzeit run (a longer world continues in further runs) |
| `gleitzeit_max_moments` | 90 | what one run holds with the server's limits |
| `max_runs` | 20 | runs per world (an original and its continuations) |
| `preview` | `false` | since 0.5.4 (F1): a preview - set by Studio. At most 2 seeds and 30 decision moments per world, exactly one Gleitzeit run per world (`max_runs` 1, never continued), no branching or interventions - refused otherwise. A world that does not end in its run is recorded as `truncated` (not completed); the summary counts truncated worlds and draws no inferential comparison |
| `options` | none | a model agent's sampling settings |
| `evidence_timeout_s` | 150 | how long check E6 waits for runs to be sealed |

**Agent specs:** a scripted policy's name; `ollama:<model>` for a model agent; `A>B@k` - policy A
until decision k, then B (a branch); `A!k=<json action>` - A, with its decision k+1 replaced by the
action (`A!k|<decider>=...` for one decider) - an action-level intervention.

**Output folder:** `experiment.yaml` (as run, with the engine identity), `runs.jsonl` (one line per
Gleitzeit run), `checks.json` (E1-E7 with status, counts and failures), `summary.md` (and
`summary-educational.md` with `--educational`). Exit 1 if a check failed or was not executed.

## 4. The statistical analysis

The `analysis` block, fixed before the run:

| Field | Default | Meaning |
|---|---|---|
| `primary` | required | the primary measure (a METRICS field) |
| `compare` | all agents | agents, reference first - or `{axis, reference}` to compare world conditions (paired by seed, one comparison per combination of the other axes) |
| `minimal_difference` | none | the difference that matters - adds a sample-size calculation |
| `alpha` | 0.05 | |
| `power` | 0.8 | for the sizing |
| `estimand` | `patient_weighted` | or `seed_weighted` ([statistical foundations](statistical-foundations.md)) |
| `primary_contrasts` | every agent vs the reference | the primary family |
| `multiplicity` | `bonferroni` | or `none` (one primary contrast only) |
| `bootstrap` | 2000 | resamples (at least 200) |
| `rare` | `[]` | measures **declared** rare in advance - never inferred from the results |
| `exploratory_intervals` | false | outside the tested conditions, show the interval, marked |

Every comparison is placed against the [tested operating conditions](validation/conditions.md):
**within** (the estimate and the recommended interval - percentile bootstrap for binary outcomes, the
cluster t interval for continuous and count outcomes, the percentile as a sensitivity analysis),
**known inadequate** (the estimate only), **outside** (the estimate; an interval only with
`exploratory_intervals`). A comparison "favours" a side only within. In the JSON summary each
comparison carries `difference`, `ci` (as reported), `interval_computed`, `tested` (state, reason,
evidence, conditions), `favours`, `direction`, `seeds`, `n` / `patients` and the denominators of
missing outcomes.

The same functions in Python:

```python
planspiel.stats.compare(rows, engine, analysis, agents)
planspiel.stats.compare_axis(rows, engine, analysis)
planspiel.stats.paired(rows, engine, agent, reference, metric, alpha=0.05, minimal_difference=None, power=0.8, estimand='patient_weighted', reps=2000, rare=False, comparison='agents', exploratory_intervals=False)
planspiel.stats.estimate(clusters, estimand='patient_weighted')
planspiel.stats.cluster_bootstrap(clusters, estimand='patient_weighted', alpha=0.05, reps=2000, rng_seed=0)
planspiel.stats.t_interval(clusters, estimand='patient_weighted', alpha=0.05)
planspiel.conditions.load_table()
planspiel.conditions.lookup(table, seeds, **conditions)
```

`rows` are the lines of `runs.jsonl`; a cluster is one seed: `(sum of differences, number of
subjects)`.

## 5. Interventions

```yaml
interventions:
  of_agents: [treat_none]       # originals of these agents
  depths: [0.5]                 # after this fraction of the original's decisions (k)
  actions: [{treat: true}]      # each checked against the role's action form
  decider: all                  # every decider due at k+1, or the first only
```

Each intervention is a Gleitzeit replay of the original (decisions 1..k reused) and a fresh full run,
checked like branches (E2, E3). The report counts worlds failed / not eligible / rejected / applied,
with reasons, and gives outcome differences over the applied worlds for recipients, peers and the
whole system - descriptive, without intervals (ADEMP 3 tested intervals for intervention effects only
under its own mechanisms). Structural interventions on the model's equations are `Model.intervention`
(section 2), compared as world conditions.

## 6. Checks before running

```python
planspiel.checks.check_scenario(engine, seeds=range(0, 10), worlds=None, policies=None, budget=500, details=None, state_budget=50000)
planspiel.checks.temporal_integrity(engine, seeds=range(0, 5), worlds=None, policies=None, cuts=(0.25, 0.5, 0.75), budget=500, strict=False)
planspiel.checks.calibration(engine, seeds=range(0, 30), worlds=None, policies=None, budget=2000)
```

Determinism, playback, ending, information leaks, invalid actions, branching, state budget, resources;
whether anything before a cut changes when everything after it is replaced; whether the scripted
policies can be told apart. Command line: `python -m planspiel.checks <scenario>` ([cli.md](cli.md)).

## 7. Dataset export

`python -m planspiel.dataset export <experiment output folder> [--split 0.7,0.15,0.15]` and
`download <run id> --to DIR` ([cli.md](cli.md#datasets)). In Python:

```python
planspiel.dataset.export_to(folder, worlds, scenario, experiment_id, split, fmt='parquet', left_out=None, experiment_summary=None, truth_mode='full', split_mode='stable', split_salt='planspiel', verify_sources=True, deep=False)
planspiel.dataset.assign_splits(seeds, fractions, salt='planspiel', mode='stable')
```

Every world is replayed from its records and verified before a row is written; every source run is
verified by Gleitzeit (fails closed). Tables, in long format with the same columns for every scenario:
`observations` (what deciders saw), `truth` (the hidden state - every value, or only changes),
`events` (inputs, actions, every event, in causal order), `outcomes`; plus `manifest.json`
(provenance, worlds, counterfactual coupling per world, splits, per-table digests). Splits are by
seed: every world of a seed lies in one partition.
