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
| `Model.hook(name, fn, on=())` | procedural code at a trigger, `fn(state, subject)` |
| `Model.region(name=None, digest=None, inline=None, clock0=0, night_ok=False)` | 0.5.5: the region (`planspiel.geo`) - a file by name **and** digest, or inline - [resources](#resources-capabilities-joint-requirements-and-regions-055) |
| `Model.weather(every=60, wind_ms='3', visibility_km='30', area=None, places=None)` | 0.5.5: the weather of each slot, drawn per world; with `area` and `places`: local weather for those places |
| `Model.facility(name, place, capabilities=(), calendar=None)` | 0.5.5: a facility at a place, with its structural capabilities; `calendar`: its opening times |
| `Model.calendar(name, open, clock0=None, weekday0=0)` | 0.5.5: recurring opening windows (weekdays, minutes of the day, across midnight) for pools and facilities |
| `Model.pool(name, units, at=None, provides=(), occupied_until=None, blocks=(), base=None, returns=None, calendar=None, observable=None)` | 0.5.5: capacity, unit attributes and per-world availability; vehicles: a `base` and `returns='base'` |
| `Model.requirement(name, alternatives, latest=None, on=(), when=None, choose=None, unavailable=None, retry_every=None, retries=None, priority=None)` | 0.5.5: alternative combinations of resources needed together; `choose`: `'first'` (default) or `'earliest'`; `unavailable`: `'continue'` (default), `'wait'` or `'abort'`; `priority`: competing requests of a minute by it |
| `Model.pathway(name, origin, legs, on=(), when=None)` | 0.5.5: transport legs, stops and a requirement at each facility |
| `Model.demand(name, needs, interarrival, start='0', until=None, latest=None)` | 0.5.5: background demand competing for the pools - arrivals drawn per world, each booking its needs together |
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
planspiel.model.follow(pathway, delay=0, when=None)        # 0.5.5: the subject sets out on a declared pathway
planspiel.model.request(requirement, delay=0, when=None)   # 0.5.5: a declared requirement is requested
```

**Expressions** are a restricted language, parsed and interpreted - never `eval`: numbers, names,
arithmetic, comparisons, `a if c else b`; `min max abs exp log sqrt floor ceil round clip`; the random
`normal lognormal uniform bernoulli exponential` (keyed - aligned across counterfactual worlds);
`occurred when previous elapsed` of a node; `realized("name", "what")` of a requirement or pathway (0.5.5);
`index start now t via`. Element by element with examples: [scenarios.md](scenarios.md#reference).

### Resources, capabilities, joint requirements and regions (0.5.5)

What `planspiel.resources` and `planspiel.geo` offer a procedural scenario, declared as data - a model that uses
them needs no scenario code and no `Model.hook`. Four layers, each its own construct:

| Layer | Construct | |
|---|---|---|
| capability | `facility(name, place, capabilities, calendar)` | what a facility can do (structural) |
| capacity | `pool(name, units, at, provides)` | `units`: a count, or one attribute dict per unit (`{"min_age": 6}`, `{"qualification": "senior"}`); `at`: a facility, or none for a shared pool (vehicles) |
| availability | `pool(..., occupied_until=expr, blocks=[{start, until, when, announced, interrupts}], calendar)` | drawn per world and unit on keyed randomness (stream `model:pool`, key `[pool, unit, field, i]`); `when` decides whether a block exists (`bernoulli(0.3)`); expressions read the parameters, `unit` and the unit's attributes; `calendar(...)`: recurring opening windows |
| access | `requirement(name, alternatives, latest, ...)` | the joint result: when a combination is actually available |

**A requirement** lists alternative combinations. A combination is a list of needs - `{"pool": p}` or
`{"capability": c, "at": facility}` (every pool there that provides it), with `"minutes"` (how long the unit is
held) or `"hold": event` (held until that event of the subject, then released), an optional `"where"` (a condition
on the unit's attributes and the subject's names, e.g. `"min_age <= age"`) and an optional `"offset"` (minutes
relative to the combination's reference start, e.g. `"-15"`: before it). All needs of a combination are booked
together or not at all, with a common start (or each at the reference start plus its offset) no later than
`latest` minutes after the request (`resources.allocate_joint(..., together=True)`). The unit of each need is the
one whose **whole booking** can start first, across every pool that may serve it (ties: the unit free soonest,
then pool names and the lowest numbers); a unit whose attributes fail `where` is never chosen.

| Option | Default | Meaning |
|---|---|---|
| `choose` | `"first"` | the first combination that can be booked; `"earliest"`: the one with the earliest start (ties: declared order) |
| `unavailable` | `"continue"` | not available: the pathway goes on; `"abort"`: it stops; `"wait"`: asked again every `retry_every` minutes, at most `retries` more times and never after the first request's deadline |
| `priority` | none (first come) | an expression of the subject: the requests of one minute are served together at its end, the highest first, ties by request; recorded with each booking |

**A pathway** starts at `origin` (a place, or a facility) and has legs `{"to": facility, "mode": m}` (routed in the
region by `geo.route`, waiting for links, grounded by weather and darkness) or `{"to": facility, "minutes": expr}`.
A leg may have:
- `"vehicle"`: a pool, booked for the trip. A vehicle pool with a `base` has a location: its trip books the
  **approach** from where the unit is (its base, or where its last trip ended) to the pick-up, then the trip; it
  stays at the destination, or returns to its base (`returns="base"` on the pool, `"return": "base"` on the leg -
  the return trip booked). The unit that reaches the pick-up first is taken.
- `"stop"`: minutes at the destination before the next leg.
- `"requirement"`, or a `"sequence"` of steps `{requirement, after: "start" | "end", minutes}` - each requested a
  number of minutes after the previous step's start (an offset) or end (a gap).
- `"divert"`: candidate destinations `[{to, requirement, minutes | mode}]` - when the requirement where the subject
  is is not available within its `latest`, it travels on to the next (the requirement's `unavailable` applies at
  the last candidate). The next leg starts where the diversion ended.

A leg that cannot be travelled (no route, not flyable) ends the pathway as failed.

**Background demand** (`demand(name, needs, interarrival, start, until, latest)`) competes for the pools: arrivals
from `start`, each `interarrival` minutes after the previous (drawn per world and arrival; a rate `r` is
`exponential(1 / r)`), each booking its needs together; one that cannot start within `latest` is lost. Recorded in
`state["demand"]`.

**Weather** (`weather(every, wind_ms, visibility_km)`) is drawn per world and slot; `weather(..., area=a,
places=[...])` declares local weather for those places (drawn per world and area), the region-wide weather staying
the default.

**No lookahead.** A decision, a booking and an observation use only what is known at that minute. A block is
**announced** by default - a published closure, known from the start (D3). `announced: false` puts it into the pool
only at its start minute: a running booking finishes and the block applies from its end to the block's original
end (with `interrupts: true` the running booking is released at the block's start); a booking due to start at that
minute loses; later conflicting bookings are cancelled; each affected requirement is handled once - its companions
cut too - by its `unavailable` consequence with its original deadline; a cut trip fails its leg (its arrival void,
the vehicle back where it was). Calendars and drawn occupancy are announced.

**Observation.** A pool may be `observable`: `"status"` (each unit free now, and how many) or `"release"` (also the
end of what occupies a unit now; unknown for a hold). Deciders see it in their observation (`resources`), declared
policies and `available=` through `free("pool")` - never a later booking or block.

**Start** a requirement or pathway with `on=` (a trigger; `when` must hold) or from a decision with the effects
`request()` and `follow()`. Same-minute starts are handled by name (with `priority`: by priority).

**Read** what happened with `realized(name, what)` - in outcomes or any expression of the subject (not in policies
or `available=`, which see only observations). `None` until it happened:

| `what` | requirement | pathway |
|---|---|---|
| `"access"` | the (reference) start of the booked combination | - |
| `"combination"` | which alternative was booked (1-based) | - |
| `"attempts"` | how often it was asked (`wait`) | - |
| `"failed"` | not available | a leg failed or a requirement was not available |
| `"aborted"` | - | stopped by an `abort` |
| `"departure"`, `"ready"` | - | the first departure (the pick-up); the last leg's access (its arrival if it has no requirement) |
| `"arrival:n"`, `"access:n"`, `"combination:n"`, `"facility:n"` | - | of leg n (1-based); with a sequence `access:n` is its last step's |
| `"step:n:i"` | - | step i of leg n's sequence |
| `"facility"`, `"diversions"` | - | where the last leg ended up; how many diversions |
| `"access@<capability>"` | - | the first access to the capability along the pathway, intermediate facilities (and sequence steps) included when it came no later than the subject left |

**Common random numbers.** The pools, their drawn availability, calendars, weather and background demand belong to
the world, set up before any subject: every subject and every pathway of a world meets the same draws, and only its
own consequences differ.

**Canonical form.** The constructs are part of `spec()`, `digest()` and `from_spec()` - but only when a model uses
them (`resources_schema: 1`), and every option only when it is not its default: every model without them keeps its
spec and digest. `problems()` names an unknown place, facility, pool, capability, requirement, pathway, calendar or
event, a capability no pool at the facility provides, a `where` reading an attribute no unit has, a mode the region
lacks, a `free()` of an unobservable pool, and a `realized()` of something that does not exist.

**Limits of 0.5.5** (stated, not hidden):
- **Variable road travel (D30) is not in 0.5.5:** road speeds are fixed (`geo.route`); time-of-day factors and
  closures need a kernel change, proposed and awaiting approval.
- A routed trip sees the **weather of its origin** (`geo.route`'s weather has no place): exact for air (take-off);
  a ferry sails by the weather at the trip's origin, not at its port.
- A **hold** (`"hold"`) is written to a far-future end until its event; a request while a unit is held cannot queue
  behind the release - it is not available (then `unavailable` decides). A held need on a pool with a calendar is
  never available.
- An **unannounced block**: a cut sequence step acts as `continue`; a cut leg requirement waits (`wait`) only while
  the subject is still at that facility; an interrupted trip returns its vehicle to where it was before the trip.
- A vehicle's location changes when its trip is booked (to where the trip will end); during the trip it is not
  modelled. Background demand arrives at least one minute apart.
- Choosing units by their whole booking probes every eligible unit and every assignment of units to a
  combination's needs - the cost grows with the product over the needs.

Complete worked examples (invented values): [tutorial-scenarios.md](tutorial-scenarios.md#resources-capabilities-and-pathways-declared);
every option together: `experiments/models/declared-resources-all.json`.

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
`download <run id> --to DIR` ([cli.md](cli.md#datasets)). The export runs as a Gleitzeit task, where neither
`GLEITZEIT_API_URL` nor the token reaches it: it refuses to start unless the configured Gleitzeit is the default
`http://localhost:8000` (0.5.5, P11). For a Gleitzeit at any address:

`python -m planspiel.dataset rows <experiment output folder> --to DIR` (0.5.5) reads every complete world in this
process from the configured Gleitzeit (`GLEITZEIT_API_URL` and the client's own token), verifies each source run,
replays and checks each world as the export does, and writes `outcomes.jsonl` (each subject's outcomes per world),
`paths.jsonl` (every realized requirement, and every pathway leg: departure, arrival, access, combination, leaving,
ready, failed) and `manifest.json` (the address, the worlds, their final hashes and source runs, file digests).
In Python: `planspiel.dataset.rows(out_dir, to, scenario=None, deep=False)`.

In Python:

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
