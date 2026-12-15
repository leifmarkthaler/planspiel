# Changelog

## 0.5.5 - unreleased (declarative resources, capabilities, joint requirements and regions; P11)

Criteria D1-D14 (release register `fa9ec12`). What `planspiel.resources` and `planspiel.geo` offered only to Python
scenarios is now part of the declarative model - a model is data and needs no scenario code and no `Model.hook`
([api.md](docs/api.md#resources-capabilities-joint-requirements-and-regions-055)).

- **New constructs** (`planspiel.model`): `Model.region` (a region file by name **and** digest, or inline; `clock0`,
  `night_ok`), `Model.weather` (drawn per world and slot), `Model.facility` (structural capabilities),
  `Model.pool` (capacity; unit attributes; per-world availability - `occupied_until` and `blocks` - drawn on keyed
  randomness), `Model.requirement` (alternative combinations of resources needed together, with a latest start and
  attribute conditions) and `Model.pathway` (legs routed in the region or of given minutes, a vehicle, a stop, a
  requirement at each facility). New effects `follow()` and `request()`; new node function `realized(name, what)`
  (departure, arrival and access per leg, the booked combination, the first access per capability, ready, failed).
- **Compiled onto the kernel, not beside it:** pools are `resources.pool`, drawn availability `resources.block`,
  requirements `resources.allocate_joint(..., together=True)`, vehicles `resources.allocate` with `geo.route` as
  the duration. Every booking is in the step records as before. Pools and weather belong to the world and are set
  up before any subject: every pathway of a world meets the same draws (common random numbers).
- **Backward compatible:** the new parts enter `spec()` only when used (`resources_schema: 1`); the compiler
  version, model schema and key scheme are unchanged. Every existing declarative model of Planspiel - the packaged
  and reference scenarios and the CI model files, recorded with 0.5.4 (`tests/data/model_digests-0.5.4.json`) -
  keeps its spec and digest; `Model.hook` is unchanged. `problems()` names invalid references (unknown place, facility, pool,
  capability, requirement or pathway; an attribute no unit has; a mode the region lacks).
- **P11 fixed (D14):** `python -m planspiel.dataset rows` reads an experiment's worlds in the client process from
  the configured Gleitzeit at any address (`GLEITZEIT_API_URL` and the client's token), verifies every source run,
  replays and checks every world, and writes per-world, per-subject outcomes and realized pathway times as rows.
  `dataset export`, whose task cannot reach another address or its token and read `localhost:8000` instead, now
  refuses a non-default address and points to `rows`.
- **Tests and CI:** exact hand-derived references (a free resource, an occupied OR with a known release, a joint
  requirement where the second resource binds; a block in the way, a `latest` refusal, an attribute excluding a
  unit; a two-leg pathway with a stop; routes on `regions/toy.json` including a ferry and grounding weather),
  equivalence with hand-written `resources`/`geo` scenarios over named seeds, shared draws across pathways, the
  digests of every existing model. CI: the worked example (`experiments/ci-resources.yaml`, a model given as
  JSON) in the scenario checks, and a new job `isolated` - a Gleitzeit at a non-default address with nothing on
  8000 - in which `rows` must equal the recorded worlds and an independent kernel run, and `export` must refuse.
- **Docs:** `docs/api.md`, `docs/cli.md`, and a worked example with invented, non-clinical values in
  `docs/tutorial-scenarios.md`.

**Further constructs (D16-D31, owner decisions `ab73957`, `35e7dbc`; the kernel unchanged, `9f439c7`):**

- **D17 vehicles with a location:** a pool's `base`; a trip books the approach from where the unit is, the trip,
  and the return to base (`returns` / a leg's `return`); the unit reaching the pick-up first is taken.
- **D18** `choose="earliest"`; **D19** a capability need across every pool that provides it; units chosen by the
  start their whole booking gets (a correction found by both auditors, owner decision `0414dae`).
- **D20 diversion** between candidate facilities; **D24 holds** released on an event; **D25 sequences** of
  requirements with offsets or gaps; **D26** `unavailable` = continue / wait (retry) / abort; **D31 staggered
  starts** within a combination.
- **D22 background demand** (`Model.demand`); **D23 priority** among a minute's competing requests.
- **D27 calendars** (`Model.calendar`, weekdays and windows across midnight); **D29 local weather** (per area).
- **D28 observable current state** (`observable`, `free("pool")`).
- **No lookahead** (owner decision `0414dae`): blocks are `announced` (default) or revealed only at their start,
  with `interrupts`; affected requirements handled once with their D26 consequence and original deadline.
- **D21:** every option's default is not written into the spec - every model without them keeps its spec and digest;
  a model using all of them (`experiments/models/declared-resources-all.json`) is under CI's scenario checks.
- **D30 variable road travel is not in this release:** it needs a change to `geo` (a kernel change proposal awaits
  both auditors and the owner).
- **D16:** `docs/api.md` states every remaining limit.

Not in this release: P10, P12, P13 (separate items).

## 0.5.4 - unreleased (Planspiel Studio, complete; the declarative core it builds on)

**Corrections (stabilization, release register "Planspiel 0.5.4 remediation plan"):**

- **F1 - previews are bounded per world, not per run.** A preview's `max_moments` limited each Gleitzeit run,
  while the world was continued up to `max_runs` (20) runs - up to 600 moments. Now a preview (the
  experiment's `preview: true`, set by Studio) has exactly one Gleitzeit run per world, at most 2 seeds and
  30 moments, no branching or interventions - refused otherwise by the runner itself. A world that does not
  end in its run is recorded as `truncated` (not completed), the summary counts truncated worlds, and no
  inferential comparison is drawn from a preview. The approval plan names agents, seeds, subjects per world
  and parameter combinations.
- **F2: the approval plan is an upper bound.** Before, the plan counted one run of `max_moments` per world,
  branches once (without their continuations or the convergence branch), and the model's default population.
  Now `experiment.execution_bound()` counts every job the runner can start:
  - originals;
  - replay branches and full reruns, the convergence alternative included;
  - intervention jobs.

  Each job may have up to `max_runs` runs, each run up to `max_moments` moments, and each moment one decision
  per subject and deciding role, with each configuration's own population. The plan separates submitted
  workflows, logical decisions and provider requests (model calls). Where no bound can be given it says
  "unknown". With Gleitzeit 0.5.8 it states that it describes intended execution, because Gleitzeit 0.5.8
  may submit a workflow twice when a submission times out.
- **R4: an approval binds the plan that was shown.** The approve form carries the digest of the plan the
  snapshot's page showed. When the plan computed again at the approval is different, the approval is
  refused. Before, an approval recorded whatever plan was computed when the button was pressed.
- **F3: a snapshot's frozen code is enforced, not only recorded.** The snapshot's identity (version, horizon
  contract, simulation, analysis and application fingerprints) and its model (as the running compiler reads
  it) are compared with the running code:
  - on the snapshot's page and before an approval;
  - at Start, before the approval is used up;
  - by the runner itself before it submits anything (`--frozen-identity`, exit 3: nothing submitted,
    nothing written).

  On a difference a new snapshot is needed, and the reason is shown. Snapshots taken before 0.5.4 lack the
  horizon contract and need a new snapshot. They stay readable.
- **F7 and F6: an execution's lifecycle, and its time limit, outside Studio.** Before:
  - the approval was used up before the start was prepared;
  - "running" was recorded before the launch;
  - two starts in the same second collided (time-stamped folders);
  - a preview's time limit lived in a thread inside Studio, so it ended with Studio, and it only killed the
    local runner. Gleitzeit runs it had submitted went on, while Studio said "stopped".

  Now each Start has its own execution id and folder, and is checked and prepared before the approval is
  used up. A detached supervisor (`planspiel.studio.supervise`) starts the runner, writes the status
  (`launching`, `running`, then `completed`, `failed` or `timed_out`, with a heartbeat), records launch
  errors, and enforces the time limit itself. The runner notes every Gleitzeit submission before it is sent
  and again with its run id (`--submissions`). At the limit the supervisor stops the runner and confirms
  each submitted run ended, cancelling it if needed. Anything it cannot confirm is reported unresolved, and
  a submission without a run id is reported with an unknown outcome. Studio shows a supervisor that stopped
  reporting as `unknown`. An approval still starts at most once, and an uncertain outcome is reported, never
  retried.

  After the Group B review (GB-1 to GB-4):
  - **Every end accounts for every submission,** not only the time limit. Whether the runner finished,
    failed or was stopped, its recorded submissions are resolved: confirmed ended, cancelled (previews),
    possibly still running (full runs are not cancelled), unresolved, or of unknown outcome.
  - **The collection timeout is recorded.** The runner records how its wait for each run ended, so a run it
    gave up on after 3600 s is disclosed, not counted as done.
  - **While resolving,** the status is `resolving`, with a heartbeat from its own thread, and the whole
    resolution has a 300 s limit.
  - **An interrupted Start** (`preparing` or `launching` with no supervisor report) is shown as such, with
    the approval's state taken from the approval store.
  - **The submission record's intent** is on disk before a request is sent. A death after sending leaves
    the submission's outcome unknown, and a line cut short never erases it.
  - **Final statuses** are Gleitzeit's own: `timeout` is not final, and `completed_with_failures` is.
- **F4: coherent draft revisions.** A save wrote its four files one by one in place, and a read took no lock.
  An interruption, or a reader during a save, could see the new source with the old metadata or experiment,
  and a snapshot could freeze such a mix. Now each revision is an immutable folder, written in full and
  synced, then published by replacing one pointer file atomically. Readers and Snapshot use one revision
  throughout. A revision left unpublished by an interruption is set aside by the next save. Drafts saved
  before 0.5.4 stay readable and are migrated on their next save. Before freezing, the saved model must
  correspond to the saved source.
- **R2: a submission whose outcome is not known is said to be so - and Gleitzeit 0.5.8's duplicate
  submissions are a known limitation.** Gleitzeit 0.5.8's client sends a request again after a timeout, a
  connection error or a server error, so a submission may create a run more than once. Exactly-once
  submission is not guaranteed with that version, and Planspiel adds no retry of its own. A failed
  submission is now recorded as of unknown outcome. Its world reports "outcome unknown - check Gleitzeit
  before resubmitting", and the submission is never sent again. Gleitzeit 0.5.9's `OutcomeUnknownError` is
  recognised by name; 0.5.4 does not depend on 0.5.9. Before, such a world showed only the bare error.
- **R3: the dependency floor is the tested version:** `gleitzeit>=0.5.8` (it was `>=0.5.6`, which 0.5.4 was
  never tested with).

- **F9: the horizon contract 2 - results can change.** Until 0.5.3 the kernel checked the horizon *after* an
  event:
  - the first event after the horizon H was still handled, which could change the final state and moved the
    clock past H;
  - when several events fell at exactly H, only the first was processed;
  - `first_moment()` (worlds nobody decides in, and every world's start) did not check the horizon at all.

  Now `first_moment()` and `step()` share one event loop, and so do continuations, replay and branches:
  - every event at t <= H is processed in queue order, including events created at H;
  - no event after H is handled;
  - nobody is asked to decide at H;
  - a world ending by the horizon has its clock at H, so outcomes are evaluated at H;
  - more than 1,000,000 events at one minute is an execution error;
  - declarative periodic operations include H.

  The simulation fingerprint changes, and the engine identity records `horizon_contract: 2`. Reference worlds:
  245 of 740 end differently, each only by further events at exactly H
  (`docs/validation/0.5.4-remediation/reference-hashes.md`).

  **Earlier results:** worlds recorded by Planspiel 0.5.3 and earlier (no `horizon_contract` in their engine
  identity) are labelled "legacy horizon semantics" in Studio, in reports and in dataset exports. They are
  still read and their identities are unchanged, but they are not replayed under contract 2. **If you have
  results from 0.5.3 or earlier, assess whether the defect affected them.** Check each of these:
  - **An event after H was handled:** the first event later than H changed the state, and the clock ended
    past H.
  - **Several events at exactly H:** only the first was processed; the rest stayed in the queue.
  - **Repeating declarative operations at exactly H** (`every(...)` updates, measurements, events): contract
    1 never scheduled them, so they are missing from an old world *and* from its queue. Unlike the other two
    defects, they cannot be seen by looking for queued events at H.
  - **The final observation time:** a world that ended by the horizon has its clock at H under contract 2.
    Under contract 1 it was the time of the last handled event, possibly past H. Time outcomes cut off at
    the end (for example time in system for subjects still present) were measured to that clock.
  - **Decisions due at or after H:** within a step, contract 1 already ended the world and asked nobody.
    But a world's start (`first_moment()`, and `spondylodiscitis`'s own copy of it) did not check the
    horizon. A world whose first decider became due at or after H was asked, and that decision was applied
    past H. Under contract 2 nobody decides at H.
  - **Worlds without decisions** (`first_moment()` runs them whole): the horizon was not checked at all, so
    such a world ran through every event in its queue, however far past H.

  The other ends are unchanged and apply to both contracts. A world that runs out of events before H ends at
  its last event, so subjects still present are censored there, not at H. The order of ends is in
  `docs/api.md`. The archived validation results are labelled historical (`docs/validation/README.md`).
- **F10: unmatched subjects - classifications can change.** A paired comparison now reports, each in its
  own unit:
  - *outcome missingness*: missing outcomes among subjects both agents have;
  - *execution missingness*: worlds not complete under both agents, counted in worlds;
  - *population mismatch*: subjects of completed worlds present under one agent only.

  Before, the classification ignored the last two for comparisons of agents. Execution missingness or a
  population mismatch now puts a comparison **outside tested conditions**:
  - the estimate over the shared subjects stays, as a descriptive result;
  - no validated interval is reported and no direction is asserted;
  - the estimand is unchanged;
  - `tested.reasons` gives machine-readable codes and counts.

  The analysis fingerprint changes. A result analysed before 0.5.4 may have been reported "within" although
  subjects were unmatched or worlds lost; its `denominators` show whether that happened.
- **F5: varied parameters and declared policies.** The behaviour stays, and is now documented: a declared
  policy reads the model's *default* value of a parameter, never a world's varied value (blinded), and
  observations never carry parameters. An experiment that varies a parameter a declared policy reads is
  now **refused** unless it lists that parameter in `fixed_policy_parameters`, acknowledging that the policy
  keeps the default while the world varies. The acknowledgement is recorded with the run. A name that is
  not both varied and read by a declared policy is refused, so it is no general bypass. A separate schema
  for policy configuration is a later release.
- **F8: the numeric invariant of expressions holds everywhere.** Every number a declarative expression reads
  or produces is finite and at most 1e15 in magnitude. That covers numbers written in it (checked when the
  model is built), parameters (when declared and when a world sets them), and at run time every value read by
  name and every unary, function and node-function result. Before, `x < 1e999`, `min(1e20, x)` or a
  parameter of `inf`, `nan` (silently false in every comparison) or `1e20` passed validation and reached
  comparisons and conditionals unchecked. Such models and experiments are now refused. Valid trajectories are
  unchanged.

The declarative core (decision 0029):

- **The canonical model binds its declaration order** (`model_schema: 2`, `order`): the compiler
  evaluates nodes, hooks, interventions, outcomes and an action's fields in declaration order, and
  canonical JSON sorts keys - two models declared in a different order, behaving differently, had
  one digest. Now they have different digests; a spec read back from JSON is compiled in its recorded
  order. The digests of declarative models change; a model recorded before 0.5.4 (no
  `model_schema`) keeps its recorded digest and does not acquire the order guarantee.

- **Expression bounds**: every number an evaluation produces, intermediate results included, is
  finite, real and at most 1e15 in magnitude; a power is refused before it is computed when it would
  exceed it (`10 ** 10 ** 10` no longer hangs the interpreter); arithmetic on numbers and booleans
  only (`"a" * n` no longer allocates). Constant parts are checked when the model is built, the rest
  at run time. Deterministic; tested at the boundaries (`tests/test_expr_bounds.py`).

- **`Model.from_spec`**: a declarative model rebuilt from its canonical JSON through the same
  constructors; its digest must equal the spec's. Native and rebuilt models give identical
  trajectories (both declarative references, every policy, several world shapes and seeds). Hooks are
  code - passed in, never taken from a spec.

- **Declarative scripted policies** (`Model.policy(name, role, fields)`): a policy in the model's own
  language - each field of the role's available actions an expression over what the role observes and
  the parameters; hidden nodes, random draws and node functions are refused when the model is built.
  Part of the model and its digest; no Python and no LLM needed to test or compare a model. Declared
  twins of declarative_reference's Python policies give identical trajectories; against an
  independent oracle written from the specification (no Planspiel code), 960 subjects agree, and a
  policy with the opposite rule is caught in every world.

- **Carried declarative models**: an experiment may name a model file (`scenario: model:<path>`);
  every Gleitzeit task receives the canonical spec as its scenario and compiles it in memory - no file
  on the workers, no code: hooks refused, policies declared, every constructor check again, the digest
  reproduced, expressions bounded, and the model's size bounded before it is built (1 MB, 500 parts,
  ten-year horizon, 100,000 periodic opportunities per subject). The summary records the model;
  Studio replays it from there. CI's live job runs one (`experiments/ci-carried.yaml`).

- **Parameter variation** (`parameters: {name: [values]}` in an experiment): a declarative model's
  parameters as further world axes for sensitivity analysis. Each world's values are in its scenario
  (so in every record's `scenario_hash`) and its effective model's digest in `runs.jsonl`
  (`model_digest`); worlds are paired only with the same values, each combination is a stratum.
  Checked subject by subject against the independent oracle - the varied model, and every stratum's
  paired difference. Declared policies read the model's declared values, never a world's varied ones.
- **Experiment metadata** (`description`, `research_question`, `authors`, `tags`): in the summary and
  at the top of the report; descriptive, part of no identity.

- **Runs go to the configured Gleitzeit**: every submission (experiments, worlds, continuations, the
  branch demo, the dataset export) passes `GLEITZEIT_API_URL` as `api_url` - Gleitzeit 0.5.8's builder
  ignores the variable and went to localhost:8000 (its F12, fixed in Gleitzeit 0.5.9), while Planspiel
  verified the runs at the configured address. A source check keeps every new call site honest.

  **Affected: Planspiel 0.5.3 and earlier.** With `GLEITZEIT_API_URL` set to anything but
  `http://localhost:8000`, runs were submitted to localhost:8000 while reading and verification used the
  configured address. Archived results checked: experiment outputs do not record the Gleitzeit address,
  but check E6 verifies every run at the configured address - a run submitted elsewhere is not found
  there and E6 fails. Every archived result that ran through Gleitzeit has E6 passed for every run
  (the causal reference c0918fb and 116acf7: 350 / 350 each; its negative control 116acf7: 20 / 20; the
  Studio fixtures from CI-dataset runs: 54 / 54), so their runs were submitted to and verified at the
  same server - none is affected. The ADEMP benchmarks and the queueing benchmark do not use Gleitzeit;
  the 2026-12-08 pilots predate E6 and ran against the default local server.

Planspiel Studio - authoring and access (decisions 0029, 0030):

- **Drafts**: declarative models written in Studio - one native source text, three views (Visual,
  Source, Split); the source read with `ast`, never executed; model -> source -> model lossless by
  digest; *Validate* static only (the model's checks, the carried-model limits, problems with their
  lines); visual edits rebuilt through the constructors, invalid ones refused; *Save* with revisions,
  atomically inside Studio's workspace - symlinks refused, also one placed between check and write.
- **Access**: Gleitzeit's single token - log in once; a signed session cookie (never the token);
  every write from Studio's own pages with the session's CSRF token. Sessions are stateless: change
  the token to end them all.
- **Running a draft**: snapshot -> approval -> start, each an explicit POST. A snapshot freezes the saved
  draft's model and experiment with the code's identities (named by its hash, immutable, duplicates
  found); an approval names exactly one snapshot, its kind (a bounded preview or the run) and the plan
  shown - worlds, Gleitzeit runs and model calls at most, the Gleitzeit address; a start uses the
  approval up atomically and runs the experiment runner as a separate process against the configured
  Gleitzeit. Every world's first run carries the snapshot's hash as an input (`admit`'s `snapshot`);
  `experiment.yaml` and `checks.json` name it (`--snapshot`). A Runs page follows them.
- **Code and JSON**: JSON shows as a tree with + / - (the JSON tree of Gleitzeit's UI) or as formatted
  text in colours, one switch for the page, kept; the experiment as run in colours; the draft's source
  and experiment are code editors (CodeMirror 5.65.2 with its Python, YAML and JSON modes, shipped with
  the package with its MIT licence - nothing from a CDN); without JavaScript, plain text as before.
- **Editing safely**: the visual fields name the source text they were built from - after a source edit
  the visual view is out of date, *Apply* is off, and a forced apply is refused without changing anything
  (it used to write the visual values over the source edits); *Update view from source* keeps the source
  exactly as typed, asks before discarding visual edits not applied, and no longer sends the visual fields
  (it used to apply them too). Apply keeps the title and experiment typed on the page (they reverted to the
  saved ones). What is not saved is shown part by part (source, visual edits, experiment, title), the
  browser asks before leaving, and only a successful save clears it. The checks in two labelled lines:
  *This page* (model, experiment - the text being edited; marked out of date when it changes) and *Saved
  revision N* (its model, its experiment, snapshot readiness - by the checks *Snapshot* makes); *Snapshot*
  is off while anything is unsaved. The Split
  divider can be dragged.
- **World pages**: empty step panels in one line; the *verified* badge says what it covers - the
  observation hashes and resulting-state hashes checked, which decisions were replayed - and what not;
  the hidden truth's subjects closed, with a filter.
- Studio runs nothing new itself: previews and experiments go through Gleitzeit; a recorded world is
  replayed locally only to inspect it, every step and its observations checked against their hashes,
  the hidden truth marked as derived by replay.

Planspiel Studio (decisions 0027, 0029) - the read-only viewer, stages 1 and 1.1:

Stage 1.1 - an exploration environment, still read-only and computing nothing:
- **Experiment workspace**: Overview, Results, Worlds, Checks, Definition as tabs with their own
  addresses (direct links, reload, browser history); worlds filtered and paginated, `runs.jsonl`
  read as a stream.
- **Statistical figures** from the structured saved results: forest plots per comparison family
  and measure (agent-free conditions per stratum), outcomes per agent, interventions (descriptive).
  Only reported intervals are drawn - a suppressed one is not, the stored computed interval is
  never used; exploratory intervals dashed and labelled; each row carries the report's
  annotations (checked against `planspiel.report`).
- **World timeline** (decisions, events, resource transitions on the virtual clock) and a step
  inspector with the full record; observations from kernel playback; the hidden truth apart.
- **Counterfactual explorer**: an original and its branches, interventions and full reruns with
  their branch points and shared history; two recorded worlds side by side, the first difference.
- **Verification**: each run's own state (`not checked` for one not answered within the 60 s
  bound); the records read after verification bound to `runs.jsonl`'s start and final hash and an
  unbroken chain of steps (a difference is a mismatch).
- Tests: browser tests (Python Playwright, required in CI on 3.12); `tests/live/check_studio.py`
  in CI's live job (every kind of world, a corrupted one refused). Docs: `docs/studio.md`.

Stage 1:

- **`python -m planspiel.studio`** (extra `planspiel[studio]`): a local, read-only view of experiment
  results - the saved reports (standard and educational tabs), checks, worlds with links to their
  Gleitzeit runs, the experiment as run; a world's steps loaded from Gleitzeit (every source run
  verified) and played back by the kernel, with observations and the hidden truth shown apart; the
  packaged scenarios; the tested statistical operating conditions. FastAPI, Jinja2 and HTMX 2.0.11
  (vendored, 0BSD) - works offline, no JavaScript build.
- A world loads after its page (HTMX, with a loading state) and shows each run's own verification
  result - verified, pending (evidence still being sealed; Studio waits up to 20 s, only when nothing else
  stands in the way), unavailable, not found (the connected Gleitzeit does not have the run), mismatch,
  not checked (no answer within the load's bound of 60 s) - and nothing of the world unless every run
  verified. Each run is verified once (branch.history); the steps are read with the functions
  load_worlds uses, without verifying a second time. Pending and unavailable offer "Try again".
- Without a saved `summary-educational.md` the educational tab is `planspiel.report`'s rendering of the
  saved `checks.json` (labelled as such); a summary the renderer cannot read says so.
- A result folder that cannot be read is listed with its reason; a scenario that cannot be loaded is
  listed as unavailable with its reason; wide tables scroll, large records collapse.
- Studio is a layer: the core is unchanged and never imports it (tested); it computes no statistic,
  renders the reports as saved (Markdown with raw HTML escaped) and never writes into a result folder
  (tested). It listens on a loopback address only and serves only requests for a local host name.

## 0.5.3 - 2026-12-13 (computational identity)

The computational identity split (decision 0028); no new statistical method, no change to any result:

- **Three fingerprints** in every record and result (`fingerprint_schema: 2`): `simulation_digest`
  (everything that can influence a world, and every unlisted file), `analysis_digest` (the analysis
  and its reporting - `analysis.py`, `stats.py`, `conditions.py`, `tested_conditions.json`,
  `report.py`, `explain.py`, `validation*.py`), `application_digest` (the package version; the
  application layer, `studio/`, when present). The legacy `source_digest` is still recorded,
  unchanged.
- **Playback follows the simulation fingerprint**: a new report wording or a new package version no
  longer makes recorded worlds "another engine". Records from before 0.5.3 keep the legacy rule -
  nothing is reinterpreted.
- **A later report says whether it is the original analysis**: with other analysis code, the saved
  numbers and decisions are shown with this Planspiel's wording - "a rendering, not a reproduction
  of the original analysis"; for older results, "cannot be compared".
- **`planspiel.analysis`**: the analysis of an experiment, moved unchanged out of `experiment.py`
  (re-exported there - interfaces and result formats unchanged). Checked: every CI experiment run
  before and after the move gives identical comparisons, checks, intervention effects, outcomes,
  worlds and final states.
- Tests: the partition, the dependency boundaries (nothing a world executes reaches analysis or
  application code), the change matrix, legacy records, an installed wheel's fingerprints equal to
  the source tree's. Docs: `docs/identity.md`.

## 0.5.2 - 2026-12-12 (audit of 0.5.1: two correctness fixes; a stable baseline for research use)

- **Observed rarity of binary outcomes** (audit section 1): declared rarity still alone decides the
  tested conditions and the method; observed rarity is now a separate diagnostic again. When an arm's
  event rate is strictly below 5% or above 95% with fewer than 100 usable paired seeds and the outcome
  was not declared rare, the comparison keeps its prespecified estimate and interval, marks the
  interval (`interval_caution`) and asserts no `favours`; the report says why. Per arm, over the
  complete pairs, under the estimand; no complete pair: `unavailable`. In the structured results as
  `rarity`. Statistical methods, estimands and the tested-conditions table are unchanged.
- **Oracle independence** (audit section 2): the scenarios' own oracles (check E7) share the keyed
  draws, the risk function, the policies and the agent-spec parser with the scenarios - they are
  shared-code consistency checks, and the documentation now says so (README, docs/validation, with a
  table of what each reference shares). New: independent oracles for `causal_reference` and
  `causal_reference_shared`, written from their specifications with no Planspiel imports
  (`tests/reference/independent_oracles.py`), compared world by world, with pinned keyed-draw vectors,
  the specification's population targets and negative controls that perturb only the production side
  (policy, risk, draw alignment, agent-spec parsing) - the shared oracle misses the first three.
- **Archived experiments without Gleitzeit** (assessment revision 3): `planspiel.dataset` imports when
  Gleitzeit is not installed - reading an archived experiment's run list, playing a world back and
  exporting it work offline (tested in an interpreter where Gleitzeit cannot be imported); loading
  recorded worlds from Gleitzeit's run results and the export task need Gleitzeit by design. A
  Gleitzeit that is installed but broken is still an error, never a silent offline mode.
- `pyproject.toml` names the Gleitzeit version this release is tested with (0.5.8).

## 0.5.1 - 2026-12-11

- **The published package is tested as installed** (`.github/workflows/installed.yml`,
  `ci/installed-check.sh`): PyPI's release in a fresh environment, with the release's own tests (from its
  tag), a live experiment with E6, a dataset round trip and the tamper test - weekly, on every published
  release and by hand. Two modes: `pinned` reproduces the released environment
  (`ci/constraints/<version>.txt`, recorded at release), `latest` takes the newest dependencies,
  Gleitzeit included, to catch upstream regressions between releases. The check fails if Planspiel is
  imported from anywhere but the installed package. It is optional and the only check that needs a
  package index (a mirror via `PIP_INDEX_URL` works); the regular suite needs no network access -
  checked in a container without one (docs/README.md, "Developing Planspiel").
- **Reproducing the validation** (`docs/validation/reproduce.md`): every validation result with its
  commit, command, expected outcome and cost, and how to check a checkout's source digest against a
  result. Two results rerun from their commits reproduced every archived value exactly.
- **API reference** (`docs/api.md`): the scenario contract, the declarative model, every field of the
  experiment file and the analysis, agent specs, interventions, checks and dataset export.
  `tests/test_api_reference.py` checks every listed signature against the code and that every field
  is documented. Also corrected: `docs/scenarios.md` still called action-level interventions "not
  built" (they are, since 0.4.1); the tutorial's limits now name the one-task limit of worlds
  without decisions.
- **Fixed: reports of an installed release said "revision of the calculation unknown"** and linked the
  documentation on `main`. The engine identity now records Planspiel's version; without a checkout the
  methodology references link the release's tag, stated as such.

## 0.5.0 - 2026-12-11 (the first feature-complete scientific release - decision 0022)

Statistics reported within their empirically tested operating conditions:

- `planspiel.conditions` derives the tested operating conditions from the archived ADEMP results
  (ADEMP 1, 2A-D, 3 - never typed by hand) into a packaged table and `docs/validation/conditions.md`:
  per comparison, outcome, declared rarity, world sizes, estimand and method, from how many seeds the
  interval was adequate. A test requires the shipped table to equal a fresh derivation.
- Every comparison now carries its state against that table - **within** tested conditions (the
  recommended interval), **known inadequate** (the estimate only, by default), **outside** (the
  estimate; an exploratory interval, marked, only with `analysis.exploratory_intervals: true`) - with
  the reason and the evidence. "Favours" only within. Wording: "within empirically tested operating
  conditions" - matching seeds and world sizes does not make a scenario a tested mechanism.
- Continuous and count outcomes: the cluster t interval is primary (ADEMP 2B/2C), the percentile shown
  as a sensitivity analysis. Binary outcomes: the percentile, as before.
- Rare outcomes are DECLARED (`analysis.rare: [measure, ...]`), never read off the observed rates. A
  primary family (Bonferroni) is looked up as a family, with missing data as its own condition.
- Intervention effects stay descriptive: ADEMP 3 tested their intervals only under its own mechanisms.

Experiments without agents:

- A scenario in which nobody decides (`DECIDES = False`; a declarative model without actions is one)
  runs without agents: `agents` may be empty; agents, cast, branching and interventions are refused.
  Each world runs to its end in `initial_state` - one Gleitzeit task, no checkpoints between (documented
  limits: a long world is one long task, lost whole on interruption).
- `analysis.compare: {axis, reference}` compares the values of a world axis against a reference, paired
  by seed, one comparison per combination of the other axes - never pooled. The outcomes table lists
  each condition.
- Seed pairing is reported apart from counterfactual coupling: "established" only where the scenario's
  closed-form oracle (E7) passed for every world, "assumed" otherwise.
- An analytical agentless reference (`tests/reference/exposure_reference.py`, declarative, a test
  scenario): closed form, identical baselines across conditions, a no-effect control, stratified
  comparisons, a missing paired world, a dataset without decisions; live in CI (`ci-agentless`).
- `planspiel.checks` skips the malformed-action probe for worlds without decisions.

Fixed:

- **E6 failed on long runs with Gleitzeit 0.5.7** ("history (graph) not verified - no detail"):
  0.5.7 re-reads every record when it verifies a history - about 10 s for a 180-version run - and
  several at once exceeded the client's 30 s request timeout. Verification now has its own request
  timeout (300 s), a read error is asked again until the evidence deadline (`evidence_timeout_s`),
  and a run still unreadable then is reported with its error - never taken for verified.

- **Changed behaviour:** a comparison outside or below the tested conditions (e.g. fewer than 30 seeds for
  a binary outcome, fewer than 10 for any) no longer shows an interval by default.

## 0.4.1 - 2026-12-11 (released as part of 0.5.0)

Verification, after an independent audit:

- **E6 now requires the evidence, not only the graph.** Gleitzeit's history endpoint answers two things -
  the history's graph and the run's records against their seals - and Planspiel used to keep only the
  first: a run whose sealed records were changed while its history stayed intact still passed E6. Now a
  run is verified only when both are; E6 says which failed and why (graph, evidence mismatch with the
  changed tasks, pending, unavailable). Works with Gleitzeit 0.5.6, which already returns the evidence.
- Runs not sealed yet are polled together within a bound (`evidence_timeout_s`, default 150 s) and
  reported pending if still unsealed - never verified. E3 compares the graph only.
- The dataset export's source check uses the same verification and fails closed on any run not verified;
  `--deep` asks for the deep check (every value and file re-hashed) and fails rather than checking shallow
  when the client cannot. The manifest records the depth. Older manifests (a bare True/False) still read.
- A live test in CI changes a sealed task record behind an intact graph - E6 must reject it.
- docs/validation: what E6 verifies, and what an unsigned seal does not prove; the closed-form oracles
  described as independent of the queue and the pool, not of all code.

Action-level interventions - one decision replaced while the policy continues, do(A_k+1 = a):

- The agent spec `A!k=<action as JSON>` (all deciders due at decision k+1) or `A!k|<decider>=<action>`;
  A decides everywhere else. Gleitzeit reuses decisions 1..k unchanged (their inputs are the same).
  A model agent or a switch as A is refused before anything runs.
- `interventions:` in an experiment (`of_agents`, `depths`, `actions`, `decider: all | first`): each
  becomes a replay branch and a fresh full run, checked like policy switches (E2, E3) and by the
  scenario's oracle (E7); actions are checked against the role's form. The summary reports per action
  and unit (all deciders due, or one - different interventions, kept apart) how many worlds were
  eligible, rejected by the scenario in that state (with its reasons) and applied, and over the
  applied worlds the subjects whose outcome changed and the mean difference - descriptive, no
  interval yet.
- causal_reference's closed form covers interventions: replacing patient k+1's decision changes exactly
  that patient's outcome, by Y(a) - Y(policy). CI runs `ci-interventions`.
- Intervention effects are reported per world configuration as well, and the report says that an
  effect over applied worlds is conditional on application. Failed worlds (original or branch
  incomplete) are counted, not dropped; the outcome difference is reported for the recipients, their
  peers (interference) and the whole system.
- The closed-form oracles resolve an intervention for the decider of each moment: one naming another
  decider no longer applies to whoever decides then.

A second analytical reference, with interference - `causal_reference_shared`
([specification](https://github.com/leifmarkthaler/planspiel/blob/main/docs/validation/causal-reference-shared-spec.md)):

- Patients in pairs share one treatment slot (planspiel.resources): T_first = A_first,
  T_second = A_second (1 - T_first). Replacing the first patient's decision changes two outcomes - the
  direct effect on the recipient and the spillover on the other patient, both in closed form (e.g.
  -0.10 direct, +0.20 spillover: the intervention helps its recipient and harms the pair). Two slots
  (`slots: 2`) is the negative control: no interference.
- Its oracle (E7) checks every original, branch and full rerun from the keyed X and U and the agent
  spec, without the queue or the pool. Tests: exact potential outcomes, exact direct / spillover /
  total effects, identical disturbances across counterfactuals, allocation by the analytical rule,
  replay = fresh run, a no-op intervention, no interference between pairs. CI runs `ci-interference`.

- `docs/README.md`: an index of the documentation.
- README: the quickstart model laid out for reading, and the same world written procedurally in a
  collapsible block - a test takes both from the README and requires the same worlds.

## 0.4.0 - 2026-12-11

Declarative scenarios (`planspiel.model`):

- A scenario as a model - `baseline`, `state`, `measure`, `event`, `action`, `outcome`,
  `intervention`, `hook`, `reveals` - with triggers (`"start"`, an event, `"released:<measure>"`,
  `"decided:<action>"`, `every(...)`), compiled by `compile_into(globals(), M)` into the ordinary
  scenario contract. Event-driven: nothing is evaluated without a trigger; no global tick; no kernel
  change.
- A restricted expression language (`planspiel.model.expr`): parsed with `ast`, allowlisted nodes and
  functions, a dedicated interpreter (never `eval`), size bound, finite values.
- Randomness keyed `[subject, mechanism, opportunity, slot]` with the minute each value takes effect -
  the same disturbance for an opportunity under every policy; `--temporal --strict` passes for compiled
  models.
- Static checks before compiling: unknown names and triggers, effects on non-states, information (an
  action's `available=` reads only what its role sees), same-minute cycles. An action is asked for only
  while `available=` holds.
- The canonical model's digest is in `SCENARIO` (every record); every Gleitzeit run carries the model
  itself as a declared input of its first task (`admit`, `resume`), checked against the loaded module;
  the dataset manifest includes it.
- `declarative_reference`: the static binary treatment of `causal_reference`, checked against its
  closed form, an exact individual counterfactual, and a hand-written procedural twin with the same keys.
- `scenarios.load("treatment")` also finds a top-level module (a file `treatment.py` on the path) - a
  scenario next to where `gleitzeit serve` was started needs no package. Compiled scenarios carry their
  name in `SCENARIO`.
- README reworked around a quickstart: a declarative world, its checks and a Gleitzeit experiment (the
  quickstart model is tested as written in the README).
- A page "Two ways to write a scenario" (`docs/scenarios.md`): two worlds written declaratively and procedurally, side by side - a test takes both versions from the page and requires the same worlds and every check passed.

## 0.3.0 - 2026-12-11 (released as part of 0.4.0)

Resource lifecycle, bounded state and temporal integrity
([tutorial](https://github.com/leifmarkthaler/planspiel/blob/main/docs/tutorial-scenarios.md#a-bookings-life)):

- **Bookings have ids and a lifecycle** (`planspiel.resources`): `release` (an active booking ends
  early; later bookings keep their start), `cancel` (not yet started), `block` (breakdown,
  maintenance - overlapping bookings returned as conflicts, never moved), `move` (a unit's location),
  `available`, and `allocate_joint` (several pools, all booked or none; optionally one common
  start). `allocate` never books into a block. Operations name the booking, so a stale event cannot
  end the next mission.
- **Every resource operation is recorded** (`resource_ops` in the step record: op, booking, unit,
  minute, before, after, reason, result), like allocations; the dataset export verifies it on replay.
- **Bounded state:** finished bookings and blocks leave the state after every step. The runtime
  invariants check the state; `resources.history_problems` rebuilds each pool's timeline from the
  records - in the scenario checks (new check `resources`) and the experiment's E5, across all
  continuation runs and a branch's inherited prefix.
- **Temporal integrity verification:** every draw (`core.draw`, `core.keyed`, the `dist`
  functions) takes `at=`, the minute its value takes effect - metadata, values unchanged.
  `python -m planspiel.checks <scenario> --temporal [--strict]` replaces every draw effective after
  a cut and requires every earlier observation and decision to stay identical; it reports its
  coverage, and a world where nothing was replaced is "not tested", never "passed". A planted leak
  is found (the key check misses it); an honest forecast passes.

**Breaking:** the state of every scenario with a resource pool changes (booking ids, `until` on
every booking, pruning), so their state hashes change - the course of every reference world
(steps, actions, events, allocations, outcomes) was compared with 0.2.2 and is identical. The 0.2.2
reference hashes are kept (`tests/data/reference_hashes-0.2.2.json`). Runs recorded with 0.2.2 are
replayed with 0.2.2 (the engine identity refuses others).

## 0.2.2 - 2026-12-11

Statistics validation - ADEMP 2, modules A-D (informative missingness; continuous and count outcomes;
studentized and wild cluster bootstrap; multiplicity):

- The protocol ([docs/validation/ademp2.md](https://github.com/leifmarkthaler/planspiel/blob/main/docs/validation/ademp2.md))
  committed before any code or run, with three amendments recorded before the final run; the benchmark
  (`python -m planspiel.validation --ademp2a`): seven missingness mechanisms, complete case against
  worst/best-case bounds, decisions fixed in advance; `stats.bounds_from_values` shared by production and
  the benchmark.
- Modules B, C and D (`--ademp2b`, `--ademp2c`, `--ademp2d`), each protocol committed before its code:
  continuous outcomes in four shapes and counts (Poisson, overdispersed, zero-inflated, rare); the
  studentized cluster bootstrap and the wild cluster bootstrap (Rademacher, Webb) as validation-only
  intervals; three contrasts against a reference under Bonferroni. ADEMP 1's analysis is shared (its
  results unchanged).
- Final results of all four modules archived in `docs/validation/`, with their prespecified decisions.
  No production default or warning changed; the changes the results suggest are listed as proposals
  in `docs/validation/README.md`.

Reports:

- **Educational report mode (opt-in)**: `--educational` on `planspiel.experiment` and
  `planspiel.validation`, and `python -m planspiel.report <result.json> [--educational]`, which renders a
  saved result again without running anything. Adds "How to interpret this report" - fixed, reviewed
  explanations chosen by what the result contains, each linked to the documentation, and for ADEMP 2
  module A a worked example taken from the result. Presentation only: numbers, warnings and decisions are
  identical in both modes.
- Every report (both modes) ends with the calculation's provenance and methodology references, linked at
  the revision the result was calculated with; a document or section that did not exist then is named,
  not linked as if it applied; a later renderer is stated. A saved ADEMP 2 result shows decision 4 in the
  version it was decided under.

README: a new opening - reproducible world simulation and counterfactual experiments.

Dataset export, after a review of 0.2.1:

- **`--truth changes` now records deletions**: a variable (or subject) that disappears from the hidden
  state gets a row of value_type `deleted`. 0.2.1 omitted them, so a change-only export could be
  rebuilt with values that no longer existed (no packaged scenario drops a variable - re-export
  change-only datasets of your own scenarios that do). Tested: every full snapshot is rebuilt exactly.
- Every source run's history is verified by Gleitzeit against its seal before export (fails closed;
  recorded in the manifest).
- Atomic publication: tables, digests and manifest are written to a staging folder and moved into
  place only when complete.
- A requested partition that receives no seed is reported (manifest and run result: `warnings`).
- A scenario can declare `SOURCE_MODULES` (helper modules it imports) - part of its source identity.
- README: the final ADEMP report linked, with its validated scope (binary outcomes) and what it
  does not cover.

## 0.2.1 - 2026-12-11

Dataset export corrected and hardened after a review of 0.2.0. **0.2.0's manifest could call
counterfactual coupling "established" for worlds that were not coupled** (it only asked whether the
scenario has an oracle) - re-export datasets made with 0.2.0.

- Coupling from evidence: the scenario's closed-form oracle runs on every exported world; only
  worlds that pass are coupled; a failure or an oracle that could not run says so; the experiment's
  E7 result is cited beside it. Without an oracle coupling stays "assumed".
- Verification compares every field replay regenerates - decision, clock, deciders, inputs and
  their hash, processed events, allocations, scenario hash and versions - besides the state,
  actions and observations; continuation runs must start where the run before ended; gaps in a
  run's steps are rejected; worlds must have ended, with a recorded final state (`allow_partial`
  for a labelled partial export); an empty export is an error. Proposed actions and invalid-action
  diagnostics are not compared (replay applies the applied actions by design).
- An external scenario module's source is identified, recorded with the experiment
  (`scenario_identity` in checks.json) and compared at export.
- Schema 2: values keep their type (`value_type`, exact `value_int`), JSON Pointer paths, empty
  containers kept, all four tables always created; deciders as decider, role, actor, subject;
  external inputs as their own phase (`after_input` - a new observer phase in `core.step`).
- Coverage stated in the manifest (from each world's first checkpoint; unverified first
  observations counted).
- Bounded memory: batches within a world (peak ~110 MB for 4 or 12 worlds of 99 patients, 281 MB
  unbatched); `--truth changes` (only changed values, 172 x fewer rows there); chunked file hashing
  and streamed downloads; a failed export leaves no files.
- Stable splits (default): a seed keeps its partition when seeds are added; `--split-mode exact`
  for exact counts; fractions validated.
- CI's live job exports a dataset from real Gleitzeit runs with continuations and a branch, checks
  it independently (`tests/live/check_dataset.py`) and requires a corrupted source to be refused.

## 0.2.0 - 2026-12-10

Planspiel becomes a layer over Gleitzeit with built-in scientific quality controls. Synthetic data
and placeholder clinical models only - nothing it produces is clinical evidence.

**Requires gleitzeit >= 0.5.6.**

### Breaking changes

- Planspiel's own archive, verification, replay viewer, provenance-graph export and checkpoint
  branching are removed: Gleitzeit runs, records, branches (`replay_workflow`), seals, archives and
  exports every world.
- Kernel: a decision that becomes due when the event queue runs empty is now taken - the world no
  longer ends with a decider pending. `triage_desk` worlds change (148 of 160 reference worlds; the
  last doctor's decision used to be lost); other scenarios are unchanged.
- Statistics: estimates and intervals are kept at full precision (the report rounds); new fields
  (estimand, inference, denominators, bounds, direction, zero_width, multiplicity); `favours` only
  from an interval that excludes 0, is not of zero width, from at least 10 seeds.
- Engine identity: a source digest of the package (independent of git) plus a separate execution
  environment; identities without evidence are never "the same engine".
- Experiments: stricter validation - branching agents among the experiment's agents, non-empty and
  unique seeds, depths, agents and axis values, colliding world ids, unsupported agent switches,
  `max_moments` within a Gleitzeit run (`gleitzeit_max_moments`), world-axis ranges.

### Experiments

- Batch experiments for any scenario (WORLD, METRICS, invariants from the scenario); originals,
  branches and full reruns continued past a run's loop limit alike, bounded, with progress checked.
- Checks: exact playback (engine, chain, recorded state), branch = full rerun (deterministic agents;
  model agents measured, not checked), exact reuse of decisions 1..k, original isolation, invariants
  at every decision and at the end (`invariants_always`, `invariants`), Gleitzeit verification, a
  scenario oracle (E7); a check without cases is "not executed" and fails the run.
- Incomplete worlds reported with their reason; one failing world never ends the experiment.

### Statistics

- Paired comparisons with explicit estimands (patient- or seed-weighted), one cluster bootstrap over
  seeds, sizing for the estimand reported, a prespecified primary family with Bonferroni intervals,
  worst/best-case bounds for flag outcomes, denominators, conditional time comparisons labelled,
  validated operating conditions stated in every report.
- BCa and cluster-robust t intervals (not default - the benchmark decided).

### Validation (docs/validation)

- A Monte Carlo benchmark of the statistics (`python -m planspiel.validation`) and the ADEMP
  benchmark (48 settings, 5,000 repetitions, protocol and amendment fixed before the final run).
- `causal_reference`: an analytical scenario with a closed-form oracle and negative controls,
  verified through Gleitzeit; an independent SimPy implementation from a written specification.
- Randomness audit per scenario (docs/random-streams.md).

### Scenarios

- Kernel: keyed random values, recorded external inputs and informants, shared resource pools,
  actors with roles, distributions, subjects beyond patients, declared action forms (ACTIONS) with
  a JSON Schema equal to the runtime check, a read-only observer in `core.step`.
- `ckd_outpatient`: an engine test of longitudinal care (placeholder numbers).
- Scenario checks: a state budget, run statistics, and a calibration report (`--calibrate`) that
  flags outcomes without contrast, free interventions and uninformative prevalence.
- Leakage measured with classifiers, fitted on training seeds, support counted in seeds.

### Datasets

- `planspiel.dataset`: recorded worlds exported as verified tables (observations, truth, events,
  outcomes) and a manifest, by a Gleitzeit run of its own; split by seed; Parquet with
  `planspiel[dataset]`, else JSON lines.

## 0.1.0.dev0 - 2026-12-09

First pre-release under the name Planspiel (formerly Gleitzeit Simulator).
