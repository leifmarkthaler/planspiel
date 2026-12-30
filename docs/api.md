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
planspiel.scenarios.load(name='illness_x')
```

`name`: a packaged scenario, any importable module (`mylab.scenarios.queue`), or a top-level module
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

Every uniform of the kernel is the middle of one of 2^52 equal bins of (0, 1): never 0, never 1, the same on
every build (sampling protocol 2). `keyed` gives the uniform number that belongs to `(seed, stream, key)` - the same in every branch and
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

**Producer identity and compatibility** (`planspiel.identity`, since 0.5.5). Every record's `engine` identity
carries `sampling_protocol: 1`. `protocol_of(identity)` reads a record's protocol: a field present is its value (an
exact integer, a protocol this Planspiel knows, never on a released producer); a field absent is 1 only for a
verified release - `RELEASES`, version, simulation digest and source digest together (0.5.3 and 0.5.4). A version
alone, a development build calling itself 0.5.4, a Studio fixture, a contradiction or a wrong type is refused with
its reason (`ProducerRefused`). An identity with the field must carry its whole compatibility core - simulation
digest, source digest and horizon contract - and every value its exact type (an integer is no `True`, `1.0` or
`"2"`). `same_engine` and the frozen identity compare the protocol too.

New work shares `compatibility()` with the code it builds on - the horizon contract, the simulation digest and the
sampling protocol; platform, timing, the environment and run identity are not part of it.
- **Workers.** Every Planspiel task of a graph (`admit`, `resume`, `lineage`, `advance`, `due`, `decide`,
  `prompt`, `form`, `bind`) carries the client's triple as `expected` and checks its own worker before it draws or
  does any work ("Planspiel compatibility refusal: <field> ..."), the triple's types exactly. A reused task is not
  new work and is not checked
  again. The model request itself is Gleitzeit's task: no Planspiel check runs in it, and checking the tasks
  around it does not establish what is installed on the worker making the request - that needs a deployment with
  separately verified package contents.
- **The start** (`admit`, `resume`) records its producer as `engine`, beside the state, never in it.
- **Continuations.** `branch.encounter_from` and `capacity.plan("restored", ...)` require `source`: the checkpoint's
  verified source, `branch.source_from(results, checkpoint, run_id)` (or `await branch.checkpoint_source(run_id,
  checkpoint)` from Gleitzeit) - the step record whose resulting state the checkpoint is, or for zero steps the
  run's recorded start; its producer readable and compatible with this code. It is checked before anything is
  planned with the checkpoint: the source names its run, decision, state hash and how it was taken (`via`), and the
  lineage given with it - the parent run (`branch_of`), the cut (`after_decision`) and `checkpoint_hash` - must
  agree with it; the run's `lineage` records it. Without it, or with a source that does not match, the
  continuation is refused before submission. `run_world` and experiments derive it from the previous run, and
  `capacity.plan` derives its lineage from the source. `read_back` (an exact `bool`, refused otherwise before any
  conversion) is the caller's assertion that the results were read from the producer - `checkpoint_source` and the
  managed clients set it; `source_from` on supplied results defaults to `False`, a declaration. A declaration is
  checked for shape, agreement and compatibility and never taken for proof that the run exists; publication
  evidence needs the named run's verified records whatever the marker says, and graph construction makes no
  network request.
- **Checkpoint branches** (0.5.5). An experiment's branch no longer replays the original: it starts fresh from the
  original's verified state after decision k. The cut is global, `k = max(1, min(n - 1, round(d * n)))` on the
  original's n actual moments - neither the first run's length nor a run's capacity enters it; depths that land on
  one k are one branch. Before either side of a pair is submitted, `branch.checkpoint(runs, k)` verifies the
  original's ordered runs as read back from the service (the start and every producer, each continuation's lineage
  to the run before, contiguous decisions, each step starting where the one before ended), locates the state after
  k inside its own run (`owner_run`, `local`), reconciles the next pending keys with the original's decision k + 1
  and returns the checkpoint's exact source; the runner also requires every run's seals to verify, the target to
  be due at k + 1 and both sides to fit their capacity. The branch is an `encounter_from` continuation of lineage
  kind `branch` from that state with that source - nothing of the prefix is submitted or decided again; the paired
  full rerun starts from the original's start only after the branch succeeded. A pair that cannot be placed is
  withheld on both sides with its reason (`BranchWithheld`); an original that cannot be branched (incomplete,
  fewer than 2 moments) or an intervention with no decider at k + 1 is listed in the summary's
  `branching.withheld` and fails E2 "every requested branch was placed". A branch row has `method:
  "checkpoint_branch"`, `placement` (depths, n, k, k + 1, the owner run and local index of both), `inherited`
  (the original's runs through k), `inherited_moments` (counted once in the history, executed zero times),
  `executed_moments`, and `fresh_suffix`; `dataset.assemble` and `dataset.runs_of` read the world with its
  inherited prefix. Results from before 0.5.5 keep their `replay_branch` rows and are read as recorded.
  What is verified before spending (`branch.verify_chain`, `branch.checkpoint(runs, k, engine, row, scenario)`):
  every start and its producer, restored ones included; the scenario; each continuation's lineage (kind
  `continuation`, parent run, cut, checkpoint and source the end of the run before, the source's producer) and
  its start's `origin`; moments numbered without a gap or an extra; each record contiguous, linked, of a
  compatible producer, with decision provenance for exactly its decided keys and the scenario hash of its start;
  each moment's decision results (one per decided key, with the record's actor and proposed action; an empty map
  none); every transition again from its start and recorded decisions (`core.replay_step` - no agent, no model);
  and the service against the original's own row (start, start hash, decisions, every record, final state). A seal
  says the service's history is intact, not that it is this world. Each branch segment is established before
  anything depends on it - before its continuation and before the full rerun: no reused task, a completed task for
  every step and every decision instance, the service's records equal to the steps collected, a verified chain
  from the checkpoint (lineage kind `branch`), every segment sealed, the intervention carried out; a read or
  verification that does not answer stops the pair with its ids (nothing is resent). An intervention binds the
  compared role's keys at k + 1 in their recorded order - the first, or all - as `targets`, and the spec names
  them (`A!k|<key>|<key>=action`; a key's `%`, `|`, `=` written `%25`, `%7C`, `%3D`, read back exactly): on the
  branch and on the rerun only those keys are forced; a key newly due decides by the policy. A role with no
  decision at k + 1, or targets that cannot be named, is withheld alone with its reason. The outcome per target
  (`analysis.intervention_outcome`): `not_eligible`, `not_forced` (no forced provenance with exactly the supplied
  action), `altered`, `rejected`, `applied` (the scenario's normalised action), `substituted` (a decision forced
  outside the bound keys); the rerun's own reading keeps `lost` eligibility apart. E2 and the effects read it alike.
  E3 compares every run of the original; a pair the runner withheld fails "every requested branch was placed" and is
  listed in `branching.withheld`; E4 counts a pair only when its own evidence holds - complete, not refused, the
  intervention carried out, its original isolated (E3), every run it depends on finally verified (E6; missing is not
  verified), the shared history and every fresh-start condition (E2), playback of its three rows (E1) - and lists
  every other pair by reason; it states what it does not measure as `unknown`.
  Export and Studio verify a branch world's prefix as the original's chain and its link to the suffix.
  `branch.replay` remains for the separate engine controls and requires a verified original: its
  recorded start producer and every step record readable and compatible with this code - checked before the
  replay is submitted. An original from before the producer field is refused; a fresh run from the
  same seed is a separate, explicit request. Playback of historical records is unchanged (`core.playback`, pinned
  environments).
- **Intake.** The analysis (`analysis.analyse`) and the dataset export take one readable, homogeneous producer -
  the same horizon contract, simulation digest and protocol in every record - also with `allow_other_engine`, and
  none that states another sampling protocol than the one known for its simulation digest (this code's own, and
  protocol 1 for the verified releases'; `identity.known_protocols` - one record or a whole identical set; new
  work is held to the same by `identity.verify_producer`). By one rule: a recorded start producer is compared with the steps whenever it is there; a world with steps whose
  start records none (a release, or a graph from a client before the field) is read by its steps; a complete world
  without steps (an agentless world) needs its recorded start producer; a row without steps or a start (a summary)
  is never evidence. The core `stats` functions take rows as given (the validation
  harnesses call them on generated rows).

**Decision provenance** (`planspiel.provenance`, since 0.5.5). Each record's `agents[actor]` carries the actor, its
role, the decision `moment`, the `kind` (`model`, `scripted` or `forced`), `observation_sha256` (the digest of the
observation the actor saw), the `applied_action` and what the step `checked`. A model decision binds Gleitzeit's
record of it, never a copy of the answer: `decision_id` and its `task`, the producer (`model`: provider, endpoint,
model, identity, reported model, response id), Gleitzeit's `prompt_sha256` and `form_sha256` (UTF-8, as Gleitzeit
records them), the `proposal`, `status`, `rejection`, governing `reader`, both `readings` and `readers_agree`, and
`answer` (original and derived hashes, original length, `transformations`, `transformed`), with the role's
settings and their origins. A scripted decision records its `policy`, a forced one (an intervention's moment) the
supplied `action`. Before the engine step draws, it recomputes each observation and rebuilds each model prompt from
the pre-step state; a difference is refused ("Planspiel provenance refusal: ..."), a missing hash is marked
unavailable, never verified. `provenance.binding_problems(runs, records)` binds each model decision to the exact
decision task of its role that its id names in the supplied run (`runs`: `{run_id: (results, ids)}` as
`branch.task_results(run, with_ids=True)` gives them): the run's local iteration, offset by its start decision, and
the map index lead to the due item, whose actor, role and global decision must be the record's; the observation
digest is recomputed from that item; the task's decision result is compared field by field, JSON type-sensitively
(decision id, task, all six producer fields, outcome, both readings, the prompt, form and answer hashes, the
answer's length, transformations and mark), and the applied action against its record. The verdict is
`verified`, `mismatch: ...` for a contradiction or `unavailable: ...` for missing evidence - never an exception,
never a verified default. Each fact is checked on both sides for presence and its exact JSON type before it is
compared (a null only where Gleitzeit gives one: a rejected decision's proposal, an accepted one's rejection, a local
route's endpoint and response id, a reply without a reported model); a fact neither side establishes is
unavailable, a coerced one a mismatch, and both copies of one fact within Gleitzeit's record must be there and
equal, null included (a null beside a value is a mismatch, a missing copy unavailable). The answer's state is one of
Gleitzeit's (`present`, `empty`, `null`, `missing`, `not_text`), never null; a text answer carries its hashes and
length; a decision without an answer text is `unavailable` - not verified by this check. It carries no original hash
or length on either route (an empty text's hash is never put in for it); its derived hash is the handler's - none on
the local (Ollama) route, the hash of the empty display (SHA-256 of `""`) on the hosted (OpenAI-compatible) one - and
anything else is a mismatch. The endpoint follows the route: a hosted (OpenAI-compatible) producer
names its endpoint alias, a local (Ollama) one has none. The task's
name must be the one Planspiel emits, regenerated from its parts (no leading zeros or other digits). Verdicts are
keyed by the record's text actor and exact int moment - a malformed key gets a named verdict of its own and spares
its siblings; one (actor, moment) recorded more than once with different evidence is a mismatch in any order - an
explicit null applied action, an actor the applied actions omit and a missing mapping are different evidence - and
identical duplicates are one decision. The check is defined for the records and sources Planspiel and Gleitzeit emit
and the tested alterations of them. A model decision relabelled as another kind while it carries model fields is
a mismatch; two decisions with byte-identical prompts and answers but exchanged tasks or producers do not verify.
`provenance.VERIFIED_SCOPE` states what `verified` covers and what it does not: it binds against the source it is
given, not which run supplied the decision to another consumer (lineage); not the settings derivation; not a full
re-verification; and not the expected inventory - an omitted actor, or a model decision relabelled as scripted with
its model fields removed, needs the plan or the run's task list. All of these belong to a later stage. `provenance.transformations_by_model(records)` counts per model the
decisions, transformed answers, rejections and transformed rejections. The full offline verifier is a later stage.

**Adjudication** (0.5.5). Before the engine step reduces a moment's decisions to actions, `workflow.advance` joins them
to the pre-step state (`provenance.join`): the expected keys are the state's pending decision keys (`role:actor`, or
`role:actor/subject` - one actor may have several subjects), and exactly one record per key is required - its
provenance's actor the key, its role the key's and its map's (the course passes each map's role), its moment the
step's; the observation digest is then recomputed from the pre-step state. Gleitzeit's status governs a model
decision: `accepted` gives its proposal, `rejected` gives `null` - the answer's text is never read. Per key and moment
four fields are recorded apart in `agents[actor]`: `proposal` (Gleitzeit's, none for a script or a forced action),
`adjudication_input` (what the engine received), `applied_action` (the scenario's, with its defaults and
normalisation) and `reason` (`{"scenario": the scenario's invalid reason, "rejection": the rejection's stage and
reason}` - both kept). The scenario's consequence applies once per key.

| Case | Engine receives | Consequence | Recorded |
|---|---|---|---|
| a role with nobody due | nothing for that role | none for it | an empty map |
| missing, duplicate, extra, swapped or stale record | nothing: the step is refused | none - the pre-step state stays the last verified boundary (the initial state on a first-moment failure) | "Planspiel adjudication refusal: ..." |
| infrastructure failure | nothing: Gleitzeit's failure stands | none | the failed task; the run incomplete |
| refusal before a call (a form that cannot be sent) or before fan-out (keys above a declared maximum or the item limit) | nothing | none | the named refusal; no step; the run incomplete |
| rejected (completion, syntax, schema) | `null` | the scenario's absent-action consequence, once (built-ins: wait one hour, "unparseable"; a declared form: nothing applied, its form reason) | proposal none, input `null`, the rejection's stage and reason and the scenario's |
| accepted, domain-illegal | the proposal | the scenario's invalid consequence, once | proposal kept, the scenario's reason (stage domain) |
| accepted, intentional stop | the proposal | the scenario's stop | proposal, applied, no reason - told from a rejection by status and reason |
| accepted, valid (a default or normalisation included) | the proposal | applied | proposal and applied recorded apart |

An action that merely looks like a marker (a declared field named `rejected`) is an action. Scripted and forced
decisions record the same fields with their own kinds. `reason.stage` is the rejection's stage, or `domain` where the
world refused an accepted proposal or a script's action.

Before the kernel, each joined record must agree with itself (`provenance.integrity`): a kind of model, scripted or
forced; an observation digest; an exact-int moment; for a model record Gleitzeit's typed decision and the provenance
beside it naming the same status, decision id and task, proposal, rejection and prompt hash, the action exactly the
accepted proposal (JSON-typed: `1.0` is not `1`, `true` is not `1`) or null for a rejection with a stage of
`completion`, `syntax` or `schema` and a reason, and one decision id per key; a script's action its policy's again for
the pre-step observation; a forced action its recorded one. Which mapped task produced a record of equal content is
not knowable at reduction: the completeness check binds each model decision to its own task by the ids the client
collected (`provenance.binding_problems`).

**One completeness check** (`planspiel.trajectory.check`, 0.5.5). `workflow.run_world` and the experiment runner check
a world's runs alike, before continuing them: every run a success (`completed_with_skips` only with complete
evidence), the chain (`branch.verify_chain`), every due key decided, progress of every continuation, every listed
step's result, Gleitzeit's result of a run equal to its final step, and the world ended - or an intended prefix stop
(`run_world` at its `max_runs`; the runner reports a world not ended within `max_runs` as incomplete, as before).
With a task list it also requires
every step, due list, decision instance and bound result completed and present, the loop's `course` result equal to
the final step (the experiment client collects a run without its result), each record's provenance entries typed and
complete, its due results naming exactly the decided keys with each decision and bound result at its due position,
and each model decision bound to its own task (a mismatch, or missing evidence other than an answer without text,
stops the world). On a current run every decision records all four adjudication fields with a coherent stage, the
proposed and applied actions name exactly the decided keys, a decision's kind is the collected instance's at its due
position (not the record's label), and its producer is the due item's assigned agent - the policy, the forced action
or the model selector. Both clients give the same verdict on the same records.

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
| `scenario` | `illness_x` | a scenario name or module (`scenarios.load`), or `model:<path>` - a carried declarative model, its canonical spec as a JSON file, relative to the experiment file (since 0.5.4; [scenarios.md](scenarios.md#carried-models---a-model-as-data-since-054)) |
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
| `cast` | `{}` | one fixed agent for every other deciding role (a mapping `{role: agent}`; together with `role` it names every deciding role exactly once) |
| `branching` | none | `{of_agents, depths [0.2, 0.5, 0.8], alternatives}` - switch the policy after decision k |
| `interventions` | none | `{of_agents, depths [0.5], actions, decider all/first}` - replace one decision, the policy continues |
| `continuations` | none | `{prefix: {agent, decisions}, children: [{agent or cast, options, count}]}` - a bounded scripted parent and model children from its checkpoint (since 0.5.5, S9; section 5a) |
| `analysis` | none | the prespecified analysis (section 4) |
| `concurrency` | 8 | Gleitzeit runs at once |
| `max_moments` | 90 | a cap on decision moments per Gleitzeit run (since 0.5.5): a run holds K = min(this, the run capacity computed for the cast and world - see **Run capacity** below); a longer world continues in further runs |
| `gleitzeit_max_moments` | 90 | a second cap (0.5.4: what one run holds with the server's limits) - kept, tightening only: the run holds at most the smaller of the two caps (a value of 2 works with the default `max_moments`); since 0.5.5 `max_moments` above it is no longer refused |
| `limits` | none | caps on Gleitzeit's limits for this experiment - a mapping `{graph_versions \| loop_iterations \| run_tasks: n}` - which only tighten them (since 0.5.5) |
| `max_pending` | none | declared maximum pending decision keys per role, a mapping `{role: n}` (n may be 0), over the scenario's `MAX_PENDING` (since 0.5.5) |
| `max_runs` | 20 | runs per world (an original and its continuations); 1: a single run - the world is not continued |
| `preview` | `false` | since 0.5.4 (F1): a preview - set by Studio. At most 2 seeds and 30 decision moments per world, exactly one Gleitzeit run per world (`max_runs` 1, never continued), no branching or interventions - refused otherwise. A world that does not end in its run is recorded as `truncated` (not completed); the summary counts truncated worlds and draws no inferential comparison |
| `options` | none | the model agents' settings, bound to roles - see **Model settings** below (since 0.5.5) |
| `evidence_timeout_s` | 150 | how long check E6 waits for runs to be sealed |
| `reader` | `strict-v1` | the decision policy (since 0.5.5, S8): the whole-message reader that governs every model decision of the experiment - `strict-v1`, or `compat-v0` only by this explicit choice. Both readings are always recorded; the other never rescues a rejected answer |
| `constraints` | `require` | the decision policy (since 0.5.5, S8): `require` sends each decision's answer form as the provider's structured-output constraint; `omit` - only by this explicit choice - does not. The form, Gleitzeit's validation, the status and the completion rule govern either way |

`reader` and `constraints` are experiment fields only: exactly one of their texts, as given (`true`, `""`,
`"STRICT-V1"`, `"strict-v1 "` and a mapping per role are refused); inside `options` they are refused; written twice
with two values at one level of the file (or of a mapping merged into it) refused, as `options` is - YAML's own merge
rules apply otherwise; a key close to either (`readers`, `constrains`, ...) is refused by name rather than dropped.
The resolved values are in Studio's check, snapshot and plans, in `experiment.yaml`, and in every run: an input of the
run's first step (`admit`, or `resume` for a continuation - model-free runs included) and, for each model role, in
its request's constraint and its reading's and decision's reader. The verifier binds all of them to the plan; a run
of this code without its recorded policy fails, and a record made before the policy was recorded (none in its first
step) matches only the default it was made with.

`max_moments`, `gleitzeit_max_moments`, `max_runs` and every `limits` value are whole numbers of at least 1, and each
`max_pending` value a whole number of at least 0, **as given** (since 0.5.5): `true`, `2.0`, `2.5` and `"3"` are
refused, naming the field, before anything is converted or submitted - in Python and in an experiment file alike;
`limits` and `max_pending` must be mappings, also when empty. A mapping is read once - a dict, or a subclass read as the dict itself - and
that copy is what is checked, planned with, used for every continuation and recorded. `run_world` refuses an explicit
`None` for `max_runs` and `max_moments` by name (omitted, they take their defaults). A scenario's own `MAX_PENDING`
values are checked like a caller's `max_pending` - whole numbers from 0 to 1,000, naming the source and the role -
before anything uses them; a caller's value for a role replaces the scenario's.

The direct workflow functions (`workflow.encounter`, `branch.encounter_from`, `workflow.run_world`) take the agent
as a shared agent name (a string - one agent for every deciding role) or an explicit dict `{role: agent}` naming
exactly the scenario's deciding roles (an ordinary dict subclass such as `OrderedDict` is accepted, read as the dict
itself). Other representations - `UserDict`, `ChainMap`, `MappingProxyType` - are refused before anything is built
or submitted; pass `dict(...)` of them (since 0.5.5).

**Run capacity** (since 0.5.5; `planspiel.capacity`). A Gleitzeit run holds K complete decision moments; a longer
world continues at a moment boundary in a further run (`encounter_from`, lineage kind `continuation`), and a moment
is never split. Both clients - `workflow.run_world` and the experiment runner - compute K with one function, per run
and path (the initial run; each restored continuation; checkpoint branches and full reruns), from the definition they
build for the actual cast and world:

| | |
|---|---|
| `b` | the path's base - its top-level tasks, the loop's collector once (initial 2, restored 3 for a two-role cast) |
| `f` | the loop body's tasks per moment - each role's `due`, one collector per potential map (even an empty one), `advance` |
| `n_max`, `t_item` | per map: the declared maximum pending decision keys (the scenario's `MAX_PENDING`, or `max_pending`) and the tasks one item instantiates (scripted 1, model 8) |
| `K_v` | `floor((V - 1 - H) / (1 + M))` - `V` graph versions, `M` potential maps per moment (an empty map adds no version: counting it is conservative), `H` other expansions |
| `K_t` | `floor((T - b) / (f + sum(n_max * t_item)))` - `T` tasks per run |
| `K` | `min(max_moments, MAX_MOMENTS = 90, I, K_v, K_t)` - `I` loop iterations |

The limits are Gleitzeit's fixed deployment profile, `gleitzeit.limits.DEFAULTS` (200 versions, 100 loop iterations,
10,000 tasks, 100 items per map by default and at most 1,000) - what a server and the workers it starts apply when
launched from an environment without `GLEITZEIT_MAX_*` overrides. The client cannot certify a deployment it did not
launch: with workers started separately or a server with overrides, K is not guaranteed and a run may fail at a
limit - a failed run, never a clean continuation. `limits` (an experiment field, a `run_world` argument) only
tightens them. Each run's record - K, its limiting factor, `K_v`, `K_t`, the base, the body, each map's bound and
cost, the limits and their source - is in the experiment's rows (`capacity`) and `run_world(capacity_log=[])`.
Refused before anything is submitted: K < 1; for a world allowed to continue (more than one run, not a preview, not
finished at its start), a restored path with no room for one moment - checked with the restored path's own shape and
the world's declarations, at a stand-in checkpoint (`capacity.plan_world`; each real continuation is recalculated for
its own checkpoint); a model agent for a role with no declared maximum; a declaration above Gleitzeit's maximum map
limit; a world the scenario's `initial_state` refuses. An experiment checks every seed and world of every planned
cast before its first job - the initial state, and so the declared bounds, can depend on the seed. At every moment
each role's `due` task checks its pending keys against its declared maximum - on a shared scripted map each role's
own maximum as well as the map's total - and the map's item limit: a named "Planspiel capacity refusal" before the
map expands. In an experiment the refusal, its task and its run (a continuation included) are in the incomplete row
(`incomplete`, `capacity_refusal`), with the run ids and capacity records; a failure at a Gleitzeit run limit is
told apart (the server's limits may differ from the fixed profile). `capacity.require_moments(record, k)` refuses a
bounded parent needing more than K moments in one run. `execution_bound` takes, per job and configuration, each
map's declared bound from the same calculation: `logical_decisions_at_most` (all maps), `model_decisions_at_most`
(model maps - the figure `provider_requests_at_most` gave before the S4b follow-up), `model_attempts_at_most`
(conditional: 3 attempts per model task under Gleitzeit's default retry policy, stated in `attempts_assumption`),
and `provider_requests_at_most` - `0` for a plan with no model, otherwise `"unknown"` with `provider_requests_reason`
(an attempt can send more than one HTTP request, delivery is at-least-once, retries are configurable). Metadata
requests (e.g. `/api/show`) are not bounded.

**Direct graphs.** `workflow.encounter` and `branch.encounter_from` (`.to_dict`, `.run`) apply the same declarations
without the planner, for the one graph they build: per deciding role, the scenario's `MAX_PENDING` of that world's
state (the initial state, or the checkpoint), overridden only by a whole number given for that role in `keys`. An
omitted entry, an empty mapping or `None` inherits the scenario's value - it never erases it. `keys` is a dict
(`{role: n or None}`, an ordinary subclass read as the dict itself); another form, a role name that is not a string,
an informant or another unknown role is refused naming `keys`. Refused before the graph exists, as by the planner:
a malformed effective declaration, a model agent for a role with no declared maximum (a script keeps the map's item
limit), and a map whose combined known maximum exceeds Gleitzeit's maximum map limit - one shared scripted map sums
its roles, an explicit cast of the same scripts makes one map per role. A world the scenario's `initial_state`
refuses builds and is refused by `admit` at runtime, before any decision. The direct graphs do not compute K: run
splitting, the restored-path check and continuations are the managed clients' (`run_world`, experiments), which pass
the planner's complete `keys`. Role names in `max_pending` must be strings too.

**Agent specs:** a scripted policy's name; a model agent by its selector - `ollama:<model>` (a local Ollama
model, e.g. `ollama:qwen3:4b`) or `openai:<endpoint>/<model>` (an OpenAI-compatible endpoint by its configured
alias, e.g. `openai:stack-hosted/some-model`); `A>B@k` - policy A until decision k, then B (a branch);
`A!k=<json action>` - A, with its decision k+1 replaced by the action (`A!k|<decider>=...` for one decider) - an
action-level intervention.

**Model settings** (`options`, since 0.5.5; `planspiel.settings`). One JSON object with three kinds of key:

| Key | Level | Applies to |
|---|---|---|
| `roles: {<role>: {<setting>: value}}` | role | that deciding role's model agent |
| `"<selector>": {<setting>: value}` (a key with `:`) | agent | every role that agent decides for |
| `<setting>: value` | flat (the 0.5.4 form) | Ollama roles only - Ollama settings |

For each setting separately the first level that names it decides: role, then agent, then flat (Ollama roles),
then Planspiel's default - only `think: false`, for Ollama roles. A setting no level names is not sent: the
provider's own default applies. `null` is a value of its level: the setting is **not sent**, and no lower level, not
even the default, fills it in (Gleitzeit records it under `request.omitted`). An absent key inherits; `0` and
`false` are values like any other. Nothing is translated: each role's settings are checked by Gleitzeit for that
role's route before anything is submitted (Ollama: `temperature`, `seed`, `num_predict`, `top_p`, `top_k`, `num_ctx`,
`repeat_penalty`, `min_p`, `stop`, `think`; OpenAI-compatible: `temperature`, `seed`, `max_tokens`, `top_p`,
`stop`), and the other route's name is refused, naming the role. Flat settings never reach an OpenAI-compatible role.
A role under `roles` must be a deciding role. A setting written twice with two different values is refused before
either is used, naming the setting and where it is: a key given twice at any depth of an experiment file's `options:`
(or Studio's experiment text - one reader, `settings.read_yaml`), `options:` itself given twice at the top, a key given
twice in the command line's `--options`, and `--options` given more than once with different contents. Values are
compared as they are checked and sent - `false` is not `0`, `true` is not `1`, `1` is not `1.0`, and `null` differs
from any concrete value;
the same value twice, object keys in another order and a YAML merge key (`<<: *anchor`) overridden by an explicit key
are accepted. Mappings merged into settings count as places too: a key written twice inside a merge source - `<<: {...}`,
`<<: [{...}, ...]`, a merge inside a merge source, an alias, a mapping merged into the document's top level that carries
`options` - is refused like one written twice in `options:` itself (`options: {<<: {seed: 1, seed: 2}}` and
`options: {<<: [{seed: 1, seed: 2}]}` give the same refusal). YAML's merge rules stay: an explicit key overrides an
inherited one (`options: {<<: [{seed: 2}], seed: 4}` sends 4), and an earlier merge source wins over a later one.
A merge is a plain `<<` only (YAML's merge tag): a quoted `"<<"` or `'<<'` and `!!str <<` are ordinary keys - a role
may be named `"<<"` - and two values under them are refused like any other duplicate. Studio refuses such an experiment before a snapshot is made; the draft stays editable.

Settings must reach a model of the plan (since 0.5.5). Before the first submission `options` is checked against the
planned assignments - a direct call's own cast (a shared agent serves every deciding role); an experiment's every
compared agent with its fixed cast and every branching alternative. Refused, naming the path and what is present:

| Refused | Give the settings instead |
|---|---|
| a non-empty `"<selector>"` block no role is assigned (e.g. a misspelled selector) | under an assigned model's selector |
| a non-empty `roles.<role>` block for a role a scripted policy decides in every assignment | under a role a model decides |
| flat settings when no Ollama model is assigned anywhere in the plan | an OpenAI-compatible model: under its selector or its role |

A scenario without deciding roles has no model target: a shared selector there assigns no model, so any named setting
is refused - whatever its value, `null` included (it names the setting even though it would suppress sending it) -
and `settings.plan` is empty there; empty blocks and no settings are fine. Empty blocks, a setting used by only one compared agent,
a role with nobody due at a moment and a shared selector are fine. An experiment builds every graph - worlds, continuations, checkpoint branches, full reruns - with its whole plan
(`encounter(..., planned=...)`, `encounter_from(..., planned=...)`), so a world never refuses settings meant for
another agent of the same experiment. `planned` is public: the caller declares the wider plan. Every cast in it must
be valid by the checks the call's own cast passes - the accepted forms, exactly the deciding roles (no missing or extra
role, no informant), valid selectors, its model roles' admission - before it can make a setting eligible, and it must
include the call's own models; otherwise the call is refused, naming the cast (`planned[i]`). `planned` is a list or
tuple, read once - its own contents are what is checked and used; a generator, an iterator, a set or a mapping is
refused.
Each decision records its role's resolution (`record["agents"][actor]["settings"]`: the selector, the route, the
settings sent and the level each came from); `settings.plan(agent, scenario, options)` gives it before a run.

One selector for two roles, with a seed of their own each (the rest from the selector):

```yaml
role: doctor
agents: ["ollama:qwen3:4b"]
cast: {triage: "ollama:qwen3:4b"}
options:
  "ollama:qwen3:4b": {temperature: 0.2}
  roles:
    triage: {seed: 1}
    doctor: {seed: 2}
```

A cast on both routes - flat settings for the Ollama role, the hosted agent's own, and one setting not sent:

```python
run_world(0, {"triage": "ollama:qwen3:4b", "doctor": "openai:stack-hosted/some-model"},
          scenario="triage_desk", options={"temperature": 0.2,                      # Ollama roles only
                                           "openai:stack-hosted/some-model": {"max_tokens": 64},
                                           "roles": {"triage": {"think": None}}})  # not sent, no default
```

**Output folder:** `experiment.yaml` (as run, with the engine identity), `runs.jsonl` (one line per
Gleitzeit run), `checks.json` (E1-E7 with status, counts and failures), `summary.md` (and
`summary-educational.md` with `--educational`). Exit 1 if a check failed or was not executed.

**The checks.** Every check of an experiment is listed in `checks.json` and in the report, with a stable `id`,
its `scope` and one of four statuses: `passed`, `failed`, `not executed` (it applies and no case ran - this fails
the experiment, like a failed check) or `not applicable` (it does not apply to this experiment, with the `reason`
- this fails nothing). `affected` names every failed case, not capped: a row by its id, a branch pair by its
original, branch, alternative and cut, a Gleitzeit run with the row that holds it. `unidentified` counts failed
cases that name none.

| id | Check | Scope of a failure |
|---|---|---|
| `runs_completed` | runs completed | the world |
| `e1_playback` | E1 exact playback | the world |
| `e2_branch_fresh` | E2 checkpoint branch = fresh full run | the branch |
| `e2_converges` | E2 same policy converges | the branch |
| `e2_shared_prefix` | E2 the branch shares decisions 1..k | the branch |
| `e2_fresh_suffix` | E2 the branch started fresh after k | the branch |
| `e2_placed` | E2 every requested branch was placed | the branch |
| `e3_untouched` | E3 original untouched by its branches | the world (the original feeds the comparisons) |
| `e2_intervention_applied` | E2 the intervention was applied | the branch |
| `e5_invariants` | E5 scenario invariants | the world |
| `e7_oracle` | E7 scenario oracle | the world |
| `e6_verified` | E6 every run verified by Gleitzeit | the world of the run; the whole experiment when a failed run belongs to no recorded row |
| `temporal_integrity` | temporal integrity, read from a record | the worlds of the configurations the record fails or does not cover |

There is no check named after the sampling protocol or the global configuration: rows of mixed or unreadable
producers are refused before anything is computed, as an error.

**Temporal integrity is read from a record.** The thirteenth check, `temporal_integrity`, is not run by an
experiment. It reads what the temporal-integrity procedure found for the scenario in each world configuration of
the experiment: a record made with `python -m planspiel.temporal make` and given with `--temporal-record`, or the
packaged record of a packaged scenario. A record is bound to the simulation digest of the code that made it, the
sampling protocol, the procedure's rule and implementation, the scenario (for a scenario or model outside the
package: its own digest), each world configuration in full (every world axis, defaults filled in), and the seeds,
cut shares, decision budget and policies it ran. For a world configuration the check is

- `passed` or `failed` as the matching record says, `not applicable` where the record shows that nothing is
  drawn after any cut and no draw is undeclared, in that configuration;
- `not executed` - never passed - when there is no record, the record is of other code (any simulation-class
  change makes every record stale), of another rule, format, protocol or scenario, does not name the
  configuration, is malformed or unreadable, or did not test every cut (a course ended by the decision budget
  is never a successful verification; draws made at setup without a declared time cannot be replaced).

`not executed` here does not fail the run - its worlds ran - and withholds the confirmatory state from every
comparison that reads a world of such a configuration (`check_not_executed`); `failed` fails the experiment.
**A record establishes that the stated configurations passed this procedure with the stated code, seeds, cuts
and limits. It does not establish temporal integrity for every execution.**

The packaged records are data only (`planspiel/evidence/temporal/*.json`), in a directory that no digest of
the package covers: a record names the simulation digest, so it cannot be part of what that digest covers. They
have a digest of their own (`identity.evidence_digest()`, `python -m planspiel.temporal digest`), which a
release states beside the package's digests. Because no digest detects a changed record, a release makes the
packaged records again and compares them (`python -m planspiel.temporal compare`). In 0.5.5 the packaged records
cover each packaged scenario's default world and the world configurations of the packaged experiment files; they
do not establish the two configurations of `experiments/ci-triage.yaml` (`triage_desk` with every subject
arriving at minute 0: every draw is made at setup without a declared time).

```python
planspiel.temporal.make(engine, worlds, seeds=(0, 1, 2, 3, 4), cuts=(0.25, 0.5, 0.75), budget=500)
planspiel.temporal.status_for(engine, world, records)
planspiel.temporal.experiment_check(engine, rows, records=None)
planspiel.temporal.compare_packaged(names=None)
```

`planspiel.identity.evidence_digest()` gives the digest of the packaged records.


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
| `bootstrap_seed` | 0 | the seed of the comparisons' percentile bootstrap: a non-negative integer, not coerced (no boolean, decimal or text); recorded with the analysis also when left out. The outcome table keeps its own seed 0 |
| `rare` | `[]` | measures **declared** rare in advance - never inferred from the results |
| `exploratory_intervals` | false | outside the tested conditions, show the interval, marked |
| `family_scope` | none | a comparison by world axis over several strata (combinations of the other world axes): `per_stratum` - each stratum a separately prespecified question, level alpha / contrasts in the stratum - or `across_strata` - one question over all strata, level alpha / all contrasts. Required with several strata, refused with one and for a comparison of agents. A difference between strata needs an interaction analysis, which this version does not provide |

Every comparison is placed against the [tested operating conditions](validation/conditions.md) - **within**,
**known inadequate** or **outside** - and has one **state**, decided once where its numbers are computed:

| State | When | Shown |
|---|---|---|
| confirmatory | a primary contrast fixed before the run, within the tested conditions, in a defined family, every check in scope passed or not applicable, nothing missing | the estimate and the recommended interval (percentile bootstrap for binary outcomes; the cluster t interval for continuous and count outcomes, with the percentile range beside it); "favours" when the interval excludes zero, with at least 10 seeds, a positive spread between seeds and no rarity caution |
| exploratory | not confirmatory, `exploratory_intervals` is set, and no reason forbids an interval | the estimate and the interval, marked exploratory; never a direction |
| descriptive | everything else | the estimate only |

In the JSON summary each comparison carries `state` - `state`, `reasons` (codes with their counts), `shows`
(`estimate`, `interval`: primary, exploratory or null; `direction`: confirmatory, sensitivity or null), `checks`
(the verdict of the checks in scope) and `rule` (`result-state/1`) - and `difference`, `ci`, `favours`,
`direction`, `tested` (state, reason, evidence, conditions), `seeds`, `n` / `patients` and the denominators of
missing outcomes. `ci`, `favours` and `sensitivity_ci` are written from `shows`: **an interval that is not shown
is in no field of the result** (`interval_available` says whether one could be computed).

| Reason | Meaning | An interval on request |
|---|---|---|
| `not_primary` | another metric, or the primary in one world configuration | yes |
| `no_checks` | computed without an experiment's checks (a direct call without `checks=`) | yes |
| `family_scope_not_stated` | several strata and no `family_scope` | yes |
| `stratum_missing` | a declared stratum of a family across strata has no complete world | yes |
| `environment_untested`, `environment_unknown` | the numerical environment of the worlds or of the analysis is not a tested combination, or is not recorded | yes |
| `outside_tested_conditions`, `family_not_validated` | no tested condition matches; a family of primary contrasts has no matching evidence | yes |
| `known_inadequate` | tested and found inadequate | no |
| `invalid_checks` | incomplete or inconsistent verification table | no |
| `check_failed`, `check_not_executed` | a check in scope failed, or applied and did not run | no |
| `outcome_missing`, `execution_missing`, `population_mismatch` | an outcome missing among matched subjects; a world not complete under both sides; a subject under one side only | no |
| `conditional_on_reaching` | a time, compared among the subjects who reached the event under both sides | no |
| `estimate_unavailable`, `interval_unavailable` | could not be computed | no |

A check is in scope of a comparison when it failed for a world the comparison reads, when it cannot be confined
(a failed case that names nothing, a check without a scope), or when it applies and was not executed; a check
of branches concerns the effects derived from them, not a comparison of originals. For a patient-weighted flag
with missing outcomes whose worst-case and best-case bounds exclude zero (no world of unknown size, no
population mismatch) the report adds a sensitivity sentence: the direction holds over every completion of the
missing values in this sample. It is not a conclusion and carries no interval.

**Time outcomes.** A time is a number (reached), `None` (not reached - an observed non-occurrence, not a missing
value) or absent from the outcome (no status - missing, never "not reached"). A comparison of times is over the
subjects who reached the event under both sides: always descriptive, with the paired `occurrence` table (both,
only one side, neither, status missing) and no interval. Whether the event is reached can be the confirmatory
question only when the experiment file names it beforehand: `primary: reached:<time metric>` - a flag, 1 where
reached, 0 where not, missing without a status; a competing terminal event (a course ended earlier) counts as
not reached. **The reach flag declares no better direction, and none is inferred from the time metric:** a
confirmatory reach comparison shows its estimate and its interval, and never "favours" - whether reaching the
event is good is for the reader of the scenario to say. The report describes the estimate as an increase or a decrease of the
event's occurrence, never as better or worse. Beside a time primary the reach flag is shown as another
metric: in no family, with no interval unless asked for. A time as the primary is valid and gets a notice when
the file is loaded (`Experiment.notices()`), printed before the run and in the report.

**The numerical environment.** NumPy and SciPy compute the keyed draws and the intervals. Every identity records
their versions (`identity.DEPENDENCIES`), so a summary knows two environments: those its worlds were made in
(from their records; `environments`) and the one the analysis ran in (`analysis_environment`: the environment,
its tuple and whether the table lists it). A comparison is confirmatory only when both are combinations that were
actually tested together - rows of `planspiel/tested_environments.json`: interpreter (major.minor; the patch
level is recorded and not matched), NumPy, SciPy, system and machine. Each comparison carries `environment`
(`status`: tested, untested, unknown; the tuples).

| Environment | When | A comparison is at most |
|---|---|---|
| tested | every world's environment and the analysis environment are rows of the table | confirmatory |
| untested | a complete tuple that is no row (`environment_untested`) | exploratory |
| unknown | a tuple with a part missing - every record written before 0.5.5, which has no NumPy or SciPy version (`environment_unknown`) | exploratory |
| known incompatible | a tuple on the table's `incompatible` list | none: `stats.EnvironmentIncompatible`, nothing is computed |

**On a build that is not listed, results are exploratory at most:** a user with another NumPy or SciPy version,
another interpreter minor version or another platform gets estimates, and intervals on request, and no
confirmatory statement. 0.5.5 lists six native builds: CPython 3.11 with NumPy 2.4.6 and SciPy 1.17.1, and
CPython 3.12 with NumPy 2.5.5 and SciPy 1.18.1, each on macOS arm64, on Linux aarch64 and on Linux x86-64. The
crossed pairs are not listed. Each row says what was measured on its build. The two Linux x86-64 rows rest on a
native run of 28 December 2026 (the 700 reference worlds, and the numbers of the fixed analysis equal to the saved
ones); an earlier run under emulation is not what they rest on. After the rows existed, a second native run on
both builds gave the whole saved payload byte for byte, with both primary comparisons confirmatory; that result
is recorded in `docs/validation/README.md` and not in the table. Neither the full suite nor the validation
studies ran on Linux x86-64. The `incompatible` list is empty: no such
combination is known. A release adds a row after the 700 reference worlds and the numbers of the fixed analysis
agree on the new build, and then checks the whole payload (`analysis.payload`: a result without its provenance,
states included) on the build once it is listed: a build that is not listed has other states, so the whole
payload cannot agree before.

The table is about **numerical compatibility** - worlds and analysis results agree between builds. It is not
**statistical validation**: whether an interval method is adequate is what the validation studies show, on one
build. A tuple leaves out the C library, the processor's features and the build of the SciPy wheel: two machines
with the same tuple are assumed equal, not shown equal.

**Direct calls.** `stats.compare`, `compare_axis` and `paired` without `checks=` return no confirmatory
comparison and no direction (`no_checks`); pass the `checks` of the experiment's summary, and for `paired`
`primary=True`, to get the state the experiment itself reports. A summary saved before states existed is shown
as recorded, with a line that says so.

Pass the original check table unchanged. Each world check must appear once with its registered scope
and status. This includes completion, playback, isolation of originals, invariants, the scenario oracle,
Gleitzeit verification and temporal integrity. A branch check cannot replace a world check. A missing
or malformed record in a supplied nonempty table blocks all intervals and preferences. An experiment
without branches can exempt isolation, a scenario without an oracle can exempt the oracle, and a
temporal record must list each compared configuration in `by_configuration`, including exemptions.
Completion, playback and invariants each need at least one passing case per compared world.
If the scenario defines an oracle, E7 needs one pass per complete compared world.
Gleitzeit verification needs enough passes for all distinct run IDs, including continuations.
For rows without a `runs` field the minimum is one run per such row. These counts can expose
shortfalls, but cannot prove which worlds passed. Supply the actual evidence for these worlds.

The same functions in Python:

```python
planspiel.stats.compare(rows, engine, analysis, agents, starts=None, checks=None)
planspiel.stats.compare_axis(rows, engine, analysis, starts=None, strata_declared=None, checks=None)
planspiel.stats.paired(rows, engine, agent, reference, metric, alpha=0.05, minimal_difference=None, power=0.8, estimand='patient_weighted', reps=2000, rare=False, comparison='agents', exploratory_intervals=False, bootstrap_seed=0, starts=None, primary=False, checks=None)
planspiel.stats.result_state(facts)
planspiel.stats.environment_state(simulation, analysis)
planspiel.stats.tested_environments()
planspiel.identity.numerical_tuple(environment)
planspiel.identity.environment()
planspiel.analysis.payload(summary)
planspiel.analysis.comparison_payload(c)
planspiel.conditions.environment_problems(table=None)
planspiel.stats.environments_of(rows, starts)
planspiel.stats.checks_in_scope(checks, row_ids, engine=None, configs=(), run_count=None, complete_count=None)
planspiel.stats.state_note(c)
planspiel.stats.tested_note(c)
planspiel.stats.sensitivity_note(c)
planspiel.stats.reason_text(r)
planspiel.stats.interval_cell(c)
planspiel.stats.occurrence_note(c)
planspiel.stats.sensitivity_label(c)
planspiel.analysis.effect_checks(pairs, checks)
planspiel.stats.estimate(clusters, estimand='patient_weighted')
planspiel.stats.cluster_bootstrap(clusters, estimand='patient_weighted', alpha=0.05, reps=2000, rng_seed=0)
planspiel.stats.t_interval(clusters, estimand='patient_weighted', alpha=0.05, differences=None)
planspiel.stats.percentile_interval(clusters, estimand='patient_weighted', alpha=0.05, reps=2000, seed=0, batch=500, reuse=None)
planspiel.conditions.load_table()
planspiel.conditions.lookup(table, seeds, **conditions)
```

`rows` are recorded worlds **in memory**, as the runner holds them: each complete row names its `id`,
`method`, `agent`, `config` and `ok`, and carries its `steps` - each step with its decision `record`,
which names the producer, the last one with the world's final `state`. They are not the lines of
`runs.jsonl`: those are summaries without states or records, and are refused. A cluster is one seed:
`(sum of differences, number of subjects)`; the functions that take clusters or numbers read no rows.

Every function that takes rows - `compare`, `compare_axis`, `paired`, and `pairs`, `bounds`,
`denominators`, `operating_conditions`, `planspiel.analysis.outcomes`, `outcomes_with_settings` - first
admits them, once per call and before anything is paired or computed: every complete row that is
supplied, also one outside the contrast asked for, must come from one readable producer (the rule of
`planspiel.analysis.producer_intake`). `starts` is keyword-only: `{row id: producer}`, the recorded start
producer of a world that took no step (an experiment without decisions); only the ids of the rows are
looked up. A refusal names the row: `planspiel.identity.ProducerRefused` for a producer that is missing,
unreadable or mixed, a `ValueError` for a row that does not identify itself or has no final state. Rows
that did not complete are counted as attempted and are not read. The rows are read once; what is computed
is computed from what was admitted.

`planspiel.analysis.intervention_effects(pairs, engine, primary, starts=None)` admits every complete member
of every pair - the original, the branch and the full rerun - with one producer, and refuses a pair whose
members contradict each other: a `method` out of place (`original`; `checkpoint_branch`, or `replay_branch`
in earlier records; `full_rerun`), a `config` on the branch or rerun that is not the original's (seed
included), a `parent` on the branch that is not the original's id, an `after_decision` on the branch that is not
the pair's `k`, a `compares_to` on the rerun that is not the branch's id - by typed content (3.0 is not 3).
A member without these entries is taken as it is: its link to the original cannot be checked. Through `planspiel.analysis.analyse` a pair's original must be one of the rows - the same record by
its `id`, `method`, `ok`, `agent`, `config`, `start` and `steps`, compared by typed content, not merely the
same id - and a branch or rerun that is also among the rows may not differ from it. What such a row states
about its `parent`, `after_decision` or `compares_to` is checked like the pair's own copy, also when the pair's
copy states nothing: either copy may be silent, neither may name another original, decision or branch.

`t_interval` returns `([lower, upper], SE)`. Its standard error comes from the spread between
seeds, which is decided exactly. Pass the matched input as `differences`, `{seed: [difference per
matched subject]}`: the spread is then taken from those values and `clusters` is ignored.
Without `differences` only the supplied totals can be read, and that is a statement about the
totals, not about the data behind them: totals can hide a real spread and can invent one. The
interval is unavailable (`None`) with fewer than two contributing seeds, with a value that is not
finite, when a positive spread has no standard error representable as a float, and when the
estimate or an end of the interval is not finite. When every seed has exactly the same contrast,
the standard error is 0 and both ends are the estimate.

Sums are exact (`math.fsum`), added in the order of the seeds' text. `estimate`,
`cluster_bootstrap` and the functions under them never return a number that is not finite: where
a sum leaves the range of a float on the way, a value is not finite, or a bootstrap replicate
cannot be computed, they raise `planspiel.stats.Unavailable` with the reason. In a comparison the
affected quantity is `null` with its reason beside it - `difference` / `difference_reason`,
`agent_mean` / `agent_mean_reason`, `reference_mean` / `reference_mean_reason`, the interval with
`interval_reason`, the percentile sensitivity range with `sensitivity_reason`; `bootstrap` gives
the resamples requested and failed. A bootstrap distribution with a failed replicate is not valid:
no interval is taken from the rest. Quantities that do not depend on the failed one stay. The
descriptive table and the intervention effects do the same (`mean_reason`, `ci95_reason`,
`extrema_reason`, `mean_difference_reason`). A `null` estimate with a reason is "unavailable";
without one there was nothing to compare.

`percentile_interval` is the percentile bootstrap over seeds on `scipy.stats.bootstrap` with
`numpy.random.Generator(PCG64(seed))`. Since 0.5.5 the comparisons (`paired`, `compare`, `compare_axis`), the
descriptive table and the validation benchmarks take their percentile interval from it, at the
level each of them actually uses. `cluster_bootstrap` is the earlier calculation with Python's
generator; it is kept for comparing the two and is not what a result reports. It
returns the interval at the level asked for (`interval`), the replicates as a sorted list
(`distribution_sorted`), `degenerate` (every replicate equal) and `zero_width` (the two ends
coincide) as separate flags, the settings used, and `record()` - what may be saved. `interval` is SciPy's; `linear_endpoints`
are the same two ends by explicit linear interpolation between order statistics, which can differ
from it in the last digits where an end is interpolated. A result can
be passed back as `reuse` to read another level from the same resamples; only `alpha` may differ.

A comparison records what it used in its `inference` block: `generator`, `bootstrap_seed`, `reps`,
`batch`, `alpha` and, where the bootstrap ran, the `numpy` and `scipy` versions. The seed is 0
unless `paired` is given `bootstrap_seed`, or the mapping passed to `compare` has a
`bootstrap_seed` (a non-negative integer); an experiment sets it as `analysis.bootstrap_seed`. Results written
before 0.5.5 carry `rng_seed` instead and no `generator`: they were drawn with Python's generator
and are read as they are. The descriptive table (`ci95_seeds`) keeps its own settings, whatever
the comparison uses: each policy's subject-weighted mean at 95 %, 2,000 resamples, seed 0
(`planspiel.analysis.DESCRIPTIVE_INTERVAL`). A summary written from 0.5.5 on says so once, as
`outcome_intervals` beside `outcomes`: these settings with the generator, the implementation and the
library versions when at least one row of the table has an interval (`ci95_seeds`), `null` when none
has - no rows, only counts, fewer than two seeds, or every interval unavailable. An earlier summary
has no such entry.
There is no interval, with a `reason`, for fewer than two contributing seeds, a total or a size
that is not finite, or any replicate that is not finite.

A cluster's size is a number of subjects: a non-negative whole number up to 2**53, given as an
`int`, a NumPy integer, or a float that is exactly a whole number. Zero is an empty seed and is
dropped; a fraction, a negative number, a boolean or any other type (a `Fraction`, a `Decimal`, a
NumPy duration or date) is refused with `ValueError` before anything is drawn. The limit is a conservative one: up to
2**53 binary64 holds every consecutive whole number. The `raw`
SciPy result of a `PercentileResult` is yours to read. For reuse the result keeps its own private
copy of the replicates as drawn, for as long as the object lives; if `raw` was changed in the
meantime, reuse is refused with `ValueError` - call again without `reuse` to draw anew. Reuse
checks the inputs and those replicates only, and derives the new result from the private copy;
other fields of the earlier result are not read. `reuse` given together with a size that is not
finite is refused as well, and `settings["reused"]` is true only where replicates were reused.

"An intermediate sum exceeds binary64" is `math.fsum`'s own condition: it adds exactly but gives
up when a partial sum passes the largest float on the way, in the order the values are added,
even where the final sum would fit. The order is fixed and is not changed to avoid this, so a
few sums that fit are reported as unavailable. Because sums are exact, a result recomputed with
this version can differ in its last digit from one saved by an earlier version, whose running
sum also depended on the Python version; a saved result is shown as saved and is not recomputed.

## 5. Interventions

```yaml
interventions:
  of_agents: [treat_none]       # originals of these agents
  depths: [0.5]                 # after this fraction of the original's decisions (k)
  actions: [{treat: true}]      # each checked against the role's action form
  decider: all                  # every decider due at k+1, or the first only
```

Each intervention is a checkpoint branch - a fresh continuation from the original's verified state after k - and a
fresh full run, checked like branches (E2, E3) and for the action applied to its target at decision k + 1 (E2; an
action not applied is never reported as applied). The report counts worlds failed / not eligible / rejected / applied,
with reasons, and gives outcome differences over the applied worlds for recipients, peers and the
whole system - descriptive, without intervals (ADEMP 3 tested intervals for intervention effects only
under its own mechanisms). Structural interventions on the model's equations are `Model.intervention`
(section 2), compared as world conditions.

## 5a. A bounded parent and its children (`continuations`)

```yaml
role: doctor
cast: {triage: all_urgent}               # the other roles' fixed agents - scripted, for the parent
continuations:
  prefix: {agent: by_exam, decisions: 2} # the parent: one scripted run of exactly k = 2 transitions
  children:
    - {agent: ollama:small-test, options: {temperature: 0}, count: 2}            # the compared role's agent
    - {agent: openai:stack-hosted/synthetic-model, options: {openai:stack-hosted/synthetic-model: {temperature: 1}}, count: 1}
    - {cast: {triage: ollama:small-test, doctor: by_exam}, count: 1}             # a whole cast
```

**Its own method.** A family is the whole experiment: not with `agents`, `branching`, `interventions`, `preview`,
experiment-wide `options` or `analysis` - each refused by name. `seeds`, `worlds`, `parameters`, `cast`, `role`,
`reader`, `constraints`, `max_moments`, `max_runs`, `limits`, `max_pending`, `concurrency` and
`evidence_timeout_s` apply as elsewhere: each world (seed and configuration) has its own parent and children.

**Checked before anything runs.** The parent is scripted in every role (a model, a switch or an unknown name is
refused): it makes no inference. `decisions` and `count` are whole numbers of at least 1, as given. k must fit the
parent's one run in every world (the capacity K of its initial path, planspiel.capacity); above it the plan is
refused - the parent is never shortened or split. Each child names an `agent` (the compared role) or a `cast` (every
deciding role), never both; every role it names is admitted as for any agent, and its `options` - the experiment
settings' grammar - must reach a model of that child. Unknown keys are refused, and so is the family's key written
otherwise (`continuation`, `Continuations`, any whitespace - a non-breaking or thin space, a tab, a newline - a
zero-width space or a byte-order mark around it, in any mapping the plan is given as: refused by name before
anything is planned, never dropped or repaired; `reader` and `constraints` likewise). In YAML, a key
written twice with two values anywhere in the family - the family itself, `prefix`, `decisions`, `children`, a
child's `count`, assignment, cast roles or settings at any depth, merge sources and merge lists included - is
refused with its path (`continuations.children[1].options`) and both values; values are compared as written
(`false` and `0` are two values). This holds inside each merge source too; equal copies, an explicit key overriding a
merged one, and an earlier merge source over a later one (YAML's own rules) stay valid. Every child's first run is
restored, so its restored path must fit with its own assignment and settings in every world, whatever `max_runs`
(the actual checkpoint is recalculated at run time). One experiment plans at most 10,000 child occurrences (every
child's count times the world configurations, computed before any child is expanded) - a local implementation limit
on what the plan, the submission record and the inventory hold, not a Gleitzeit limit; split a larger study. The
limit applies after the world configurations are formed: it bounds the children, not the seeds or world axes, which
are materialised first as for any experiment. Checking a plan grows with its child entries (each entry's restored
capacity is planned in every world configuration).

**At run time.** Per world: the parent, one run submitted with K = k. Before any child is sent, the parent is read
back from the configured Gleitzeit by its own run id and proved at k: its seals, its chain and its row (every record
and transition again), exactly k transitions in its one run, unfinished, no model request, its producer and
sampling protocol, the start the plan's seed, world and scenario give, and each step's recorded completion flag a
boolean agreeing with its state. Every child is bound to its plan (occurrence,
assignment, settings, policy) and this parent, and every child's capacity is planned - one failure withholds all
children of that parent before anything is spent. Each child then starts afresh from the checkpoint by
`encounter_from` (lineage kind branch; the worker checks the checkpoint's digest, k and producer before any
inference), continues like any world under its own settings, and is checked segment by segment. A parent whose
world ends at or before k is described, and no child decision is invented.

**The family in each run's own inputs.** Every run of a family records its occurrence as an input of its first step
(`admit` or `resume`): `{"kind": "prefix_parent", "k"}`, or `{"kind": "child", "k", "child", "repetition",
"parent"}` - the parent's run id - on every segment of a split child alike. It is compact (the run's own place, never
the family's inventory - the plan and the submission record supply the family itself; this compact reading of
"recorded in the run inputs" is the one chosen), checked before anything is built and bound to the run it is built
on (an initial run carries only a prefix parent whose k is its limit; a restored run only a child, whose first
branch is from its own parent at its own cut; later segments keep the child's parent and cut), and only recorded: no provider request carries it, and
prompts and settings are those of any run. The verifier compares it with the place the plan and the submission
record give the run; a label exchanged in the record, a missing or a wrong occurrence fails. Before any child is
sent, the outgoing dispatch - each child's assignment, settings, decision policy and occurrence, as they will be
sent - is checked against the children declared in the plan, read directly and not through the code that builds
the jobs.

**What direct construction checks.** Building a family run directly (`encounter.to_dict`,
`encounter_from.to_dict` with `family`) checks what one run's own inputs can show: an initial run carries only a
prefix parent, scripted in every role, whose k is its whole-number limit; a restored run carries only a child, whose
first run branches from its own parent at its own cut, and whose later segments (lineage kind continuation) begin
after that cut from a preceding segment, never from the prefix parent. It cannot show that the named parent is the
family's actual parent, or that a later segment's predecessor is one of its own child's segments - that ancestry is
established at the experiment level (the plan, the submission record and every run's recorded occurrence). The
acquisition's worker refusals (a changed cut, checkpoint, state given, producer or protocol) exercise the worker's
general checks on a restored run, without a family occurrence; the family binding is shown separately, on the split
children of a genuine family.

**What a family child is.** A child is a fresh continuation of its parent's checkpoint: its lineage is the branch
kind (`branch_of` the parent's run, `after_decision` k) - the checkpoint-branch mechanics, unchanged - and its
family input says which occurrence of which family it is. A scripted child is allowed: it makes no inference, and
identical scripted repetitions run identical trajectories. The family's ancestry is experiment-level: the plan, the
submission record and each run's recorded occurrence together establish it. A single run verified on its own
shows its own records consistent and its occurrence as recorded - not that it belongs to a family the plan asked
for; that needs the plan and the record. The offline verifier checks internal consistency (records, copies,
addresses, recorded inputs); Gleitzeit's seals are checked by Gleitzeit when the runner reads the parent back -
this release adds no independent seal verifier.

**Recorded.** Parent and children are worlds of their own - `<world>` and `<world>/c<i>r<r>` (child i, repetition r;
identical repetitions stay distinct) - noted in the submission record with method `prefix_parent` or
`continuation_child` and their job; the summary's `continuations` gives the prefix, the parents (and those ended at
or before k) and every child occurrence, complete or withheld with its reason. The verifier's expected inventory
places them (section 8). Settings are recorded as sent; that a provider applied them is not claimed. Studio shows
a family's parents and children for approval; a preview of a family is refused.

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
(provenance, worlds, counterfactual coupling per world, splits, per-table digests). The description is format 3
(`schema_version`): its `coupling` holds four `statements` and no aggregate status - `within_world` is
"verified" only where the scenario's oracle ran on every exported world and passed; the export compares no two
worlds, so the other three say "not compared", "not verified" and "not stated".
`planspiel.dataset.read_coupling(description)` reads formats 2 and 3 (a format-2 "established" as within-world
correctness only) and refuses any other. Splits are by
seed: every world of a seed lies in one partition.


## 8. Offline verification

```python
planspiel.verify.expected_inventory(exp, lines, originals=None, children=None)    # the plan + the submission record
planspiel.verify.verify(exp, lines, manifests, sources=None, collected=None)
planspiel.verify.run_verdict(manifest, entry, cast, scenario, pool, reports, host=None, collected=None, exp=None, planned=None, children=None)
# children: planspiel.verify.planned_children(exp) - a family's expected child lookup, built once per pass
planspiel.verify.failure_accounting(manifest, report, segment, start=None, engine=None, scenario=None, first=None)
planspiel.verify.recovery(failed, recovered, kind, boundary=None, engine=None, scenario=None, first=None)  # "retry" | "replay"
planspiel.verify.recovery_evidence(manifest)    # {"kind": "in-place retry" | None | "not established", "detail"}
```

**Acquisition and verification are apart.** `verify` reads supplied Gleitzeit manifests - the records
`gleitzeit.decisions.check(manifest)` takes - and makes no request: no model call, no metadata request, no run, no
network. Gleitzeit serves no manifest through its HTTP API; a live run's manifest is built from its store and an
archived one read from its archive store - deployment access, not a client's. A run not supplied is "unavailable".

**The expected inventory** is built from the experiment (`exp`) and the runner's submission record (`lines`, the
parsed `--submissions` file), never from the evidence under test. Every submission notes its place before it is sent:
world, method (original, checkpoint_branch, full_rerun), the pair's job (`k`, `alt`, `spec`), entry (initial,
continuation, branch), parent, `k`, checkpoint, cast and `K`. The inventory is bound to the plan's digest, each
original's planned `K` and the moment cap, and the pairs the plan asks for - placed on the verified original
trajectories by the runner's own job builders (`originals`; without them a plan with pairs is not accepted). Every
receipt carrying a run id is accounted for; no world has more runs than the plan's `max_runs`; a submission without its id is an unknown outcome; a missing collection
receipt an interruption. `check_inventory` refuses an inventory whose source is not the plan and submission record.

**`verify` returns** `{"verified", "problems", "runs", "worlds", "failures", "inventory", "acquisition",
"integrity", "trust", "traffic"}`:

- per run (`run_verdict`, by check - `CHECKS`): the manifest's run id; Gleitzeit's check, its run-level verdict as
  well as each decision's; `K` from the run's recorded definition against the submitted `K`; the producer, apart
  from the verifying host (`host.differs`; `playback`: available on this host, or unavailable - the host's
  simulation differs: the start, the admitted state and scripted recomputation are then listed in `unavailable`,
  the run is classed `unavailable on this host` unless an independent check fails, and `integrity` counts them as
  unavailable, never as failed); a readable producer that states another sampling protocol than the one
  known for the simulation code it names (`identity.protocol_contradiction`) is a problem under `producer` - the
  run is `failed`, not `unavailable on this host`, and the `playback` text is kept; the producer of every later
  result (the decision record of `course` and of each `advance#i`, or the result's own `engine` where the world
  has no agent) is read the same way and held to the first step's - unreadable, in such a contradiction, or
  another horizon contract, simulation digest or sampling protocol is a problem under `producer` naming the step
  records (`step_producer_problems`), since a run's records then name more than one producer; a completed
  `course` or `advance#i` result that names no producer at all - no decision record and no `engine` of its own, or
  a `record` that is neither a mapping nor null - is a problem under `producer` naming that step result
  (`step_result_problems`), and a result carrying both a record and an `engine` has both read; where this
  process's own identity cannot be read, that is listed in `unavailable` and is no problem of the record; each decision's record form (`record forms`: current - contract 2; an earlier
  decision definition - contract 1; the 0.5.4 decision form; a contract is an exact integer; the form is judged by
  the producer as the typed reader reads it: an earlier form under a producer that writes the protocol field is
  fresh inference under an old form, a structured decision of either contract attributed to a verified release
  contradicts the release, an earlier form under an unreadable producer establishes nothing - each a problem;
  only a release's own 0.5.4 decision form is historical playback) and class (verified directly, verified through source, source unavailable,
  failed, not made); the task inventory from the recorded definition (G-2); every due item's agent against the
  submitted cast (H-2); scripted decisions and collectors recomputed; the collected readings against the manifest;
  the plan bound to the run's recorded inputs - only when a plan (`exp`) is supplied; `run_verdict` without one binds
  nothing to a plan (`planned inputs`: an initial run's seed, world and scenario those of its planned world, a
  restored run's scenario, every model request's selector and settings as `planspiel.settings.resolve` gives them
  for the plan; the decision policy recorded in the run's first step against the plan's - a run that this host can
  replay records it; a first step that records `family` and no policy is inconsistent; a run that records neither
  and cannot be replayed here has the policy listed in `unavailable` under the default plan and fails under any
  other, without a statement about which policy or producer made it); the status noted when the runner's wait ended against the
  run's final status (`collected status`: every receipt of a submission, in any order - two different statuses are a
  contradiction, a timeout or no note an interruption; a failure noted for a run that completed later needs an
  evidenced in-place recovery; the run state's own status must be its manifest's); the start computed again from
  the run's recorded inputs (`start`); every replayed field of every step (as the dataset export compares them) and
  each hash against its content, each step record holding exactly its contract's fields (`RECORD_FIELDS`); every
  map's collector against its items (count, order, content - an empty map an
  empty collector) and, in a completed run, every expected task completed with a result (`collectors and tasks`);
  each task record against its run (`task records`, `execution_problems` - the one evidence rule of the full
  verifier, the run verdict and the recovery helper): a completed task that ran has one consistent execution -
  attempts numbered 1..n (whole numbers), each with a status, a non-empty text execution id, its worker and usable
  ordered times, the earlier attempts unsuccessful and the last completed, the task's execution and worker the last
  attempt's, the state's attempt counter - when present - an exact count equal to the attempts recorded (a whole
  number, or the engine's decimal text compared as text; never a float, a boolean or a converted string), the times
  of one form (all with or all without an offset) checked before any ordering; a reused task has its link and no local
  execution; loops and collectors run none; an execution id names one attempt of one task. Reuse markers only in
  replays and only as links; an experiment's run is never a replay. A replay's origin is reconciled
  (`replay_origin`: its lineage and state copies agree; one copy alone is an older record; a non-run-id is
  malformed) and every reused task's links are proved (`link_problem`): `reused_via` names the origin and its task
  of the same name with the same result, itself proved at that hop; `reused_from` the ultimate supplier - the origin
  or a run reached from it through the supplied runs' own origins - which ran the task itself; a run on the path not
  supplied is unavailable, never verified; the plan
  against what ran (`planned inputs`): the admitted state computed again from the planned seed, world and scenario,
  each model role's map and request template found from the submitted cast (by name, not by the recorded method)
  with its method, protocol and settings type checked, every executed request equal to what
  `gleitzeit.decisions.preflight` gives for the plan's resolved settings
  (no settings: `None` and `{}` alike), every restored run's stored checkpoint and resume state the verified state it
  follows, its lineage's policy the cast it was submitted with, and its submission record's cut and checkpoint that
  state's; every run's submitted cast the one the plan gives its world (originals: the agent's cast; pairs: the
  job's spec, on every segment); the run's stored graph (`graph copies`, `graph_problems`): every stored graph object
  filed under its content address (Gleitzeit's canonical JSON - the internal consistency of what is present, not its
  authenticity), every commit's definition, nodes and parent stored, and the start step - stored three times, in the
  run's definition, in the definition its first commit submitted and as the start's own node (the start task's id) -
  the same in all three, the decision policy named when it differs; a manifest without a graph fails, as does a
  source, parent or recovery run whose copies disagree. A malformed record fails its run with the check named; each world is checked on
  its own, the others keep their verdicts;
- per world: the one trajectory check (`planspiel.trajectory`) from its start - a branch from its original's state
  after `k` - an intended prefix named (`prefix`), the final state hash;
- per failed run (`failure_accounting`, with `engine`): the boundary is proved, never assumed - the run's start
  computed again from its recorded inputs and its committed steps checked by the chain check and their replayed
  fields; the longest proved prefix gives the last verified state (`initial` or `restored` when no step is proved,
  `unavailable` when not even the start is; `prefix` names how far it is proved); no step beyond it is credited.
  Decisions by logical identity - each attributed by its own map, moment and item (role and actor from that item) -
  attempted, completed, applied (in a proved step only), unapplied (orphans, with Gleitzeit's verdict); transport
  attempts with their delivery (`DELIVERY`: delivered; not delivered - a refusal before sending kept apart; unknown);
- `recovery`, with the failed run's account as `boundary` and `engine`: a retry is the same run, keeps every attempt
  of the failed run (execution ids and statuses), retains every step completed before, and shows an evidenced
  in-place recovery; a replay is another run whose lineage names the failed run, each reused task linked to the task
  of the same name there with the same result. Decisions: the full inventory, retained or fresh (retry), reused -
  verified through the failed run - or fresh (replay); no credit for an empty inventory or an unresolved or forged
  link. The recovered run is proved by the chain check, reaches exactly the last verified state and its first new
  transition is present and proved (`first_transition`); the same assignments. Whether a failed run is repeated or
  excluded is not chosen here;
- `recovery_evidence`: an in-place recovery is named only from the run's own records - its finishes a consistent
  chain of this run's own (every seal names the run; versions 1..n; the first names no predecessor and each later
  one the digest of the seal before; finish generations whole numbers rising from 1; finish times usable, of one
  form and rising; the run state naming the last seal, version and generation) with a step whose attempts are in
  their own order at usable times, whose failed attempts ended before the first finish and whose success started
  after it and ended by the last. An ordinary transport retry (failed attempts, then success, within one first
  finish) is not a recovery (`None`); missing, malformed, inconsistent or contradictory facts - a lone later finish
  naming a predecessor, unusable or reversed times - are "not established", never a recovery. A failed collection
  receipt of a run that completed is explained by an established in-place recovery only. A consistent chain shows
  the run's own order; it cannot show that a store was not rewritten alike;
- `recovery` also: the input failed and the recovery completed (manifest and state alike); a retry keeps every task's
  id, its exact ordered attempt history, the failed run's completed work (execution and result) and its finishes - a
  failed record without the seal of its finish cannot support a retry (its earlier finish has nothing to be compared
  with); a
  model decision is credited only on Gleitzeit's verdict for its exact task, a scripted one only when its result is
  its policy's action on its own item and, if reused, its link holds; a disputed history denies the credit that
  depends on it; a supplied `boundary` is a claim, compared with the account the failed run proves;
- `integrity`: per check, runs checked and failed; `trust`: what no check here can establish - the plan and the
  submission record as supplied (independent of the records read back, not of the client), records rewritten
  consistently with their seals, provider-side requests (transport attempts are what Gleitzeit observed).

