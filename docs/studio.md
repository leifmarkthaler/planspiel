# Planspiel Studio

Planspiel Studio is an experimental browser interface for authoring scenarios, controlling
execution and inspecting results. You can configure experiments, approve snapshots and
monitor runs executed by Gleitzeit. Inspection of saved results is read-only. Studio displays
the recorded estimates without recomputing them.


    uv pip install "planspiel[studio]"
    python -m planspiel.studio [DIR ...]          # http://127.0.0.1:8765

Options and environment: [docs/cli.md](cli.md#studio---results-in-the-browser).

## Authoring (drafts)

**Drafts** holds declarative models being written - in Studio's own workspace (`~/.planspiel/studio`,
or `create_app(workspace=...)`), never in a result folder or the installed package. A draft starts
blank or as a copy of a packaged declarative scenario, and is one text: native `planspiel.model`
source. Three views of it:

- **Source** - the text itself.
- **Visual** - the model that text describes: parameter values and every expression (baselines, states,
  measures, events, actions' effects, outcomes, declared policies) as fields; *Apply to source* writes
  the changed values into the model and the source anew. Elements are added or removed in the source.
- **Split** - both.

Source is read with Python's `ast` - never imported or executed - and only the model's own calls with
literal values are accepted; they are made on the real `Model`, whose constructors check everything.
*Validate* is static: the model's checks and the carried-model limits, with the line of each problem -
no world is created. A visual edit that would make the model invalid is refused, the source unchanged.
*Save* writes the draft (its revision must be the one the edit started from) - atomically, inside the
workspace; a symlink in the way is refused, also one placed between the check and the write. A source
that does not read as a model is kept as it is.

Each saved revision is a folder of its own (`drafts/<id>/revisions/<n>/`) holding the source, the experiment,
the canonical model and the metadata. It is written in full and synced to disk, and only then published by
replacing one pointer file (`current`). A revision number therefore names exactly one coherent set of
inputs, also after an interrupted save: the draft is at the old revision or the new one, never a mix.
Readers and Snapshot resolve the pointer once. A draft saved before 0.5.4 is read as it is and migrated by
its next save. Before a snapshot, the saved model is checked against the saved source: it must be the model
the source describes.

The visual fields name the source text they were built from. Once the source changes, the visual view
is marked out of date and *Apply to source* is off; a forced apply is refused by Studio, and nothing on
the page changes - so the visual fields never overwrite source edits. *Update view from source* rebuilds
the view from the source exactly as typed (comments and layout kept); visual edits not yet applied are
discarded then, and Studio asks first. *Apply to source* writes the source anew from the model, so its
comments and layout are not kept. The divider between the two panes of Split can be dragged (or moved
with the arrow keys); its position is kept.

What is not saved is shown beside the revision, each part on its own - the source, visual edits not yet
applied, the experiment, the title; leaving the page then makes the browser ask. Only a successful *Save*
clears it; a refused save (another tab saved first) keeps everything on the page. The checks show in two
labelled lines, each naming what it describes. **This page**: *Model* (*Validate*) and *Experiment*
(*Check experiment*, against the model as the source on the page reads) - the text being edited, saved
or not; a check whose input changed since is marked out of date. **Saved revision N**: its model, its
experiment and whether it can be snapshot - exactly the checks *Snapshot* makes, run by Studio on every
save. *Snapshot* is off while anything is not saved, since it freezes the saved revision, not the page.

Studio runs nothing new itself: a preview or an experiment of a draft is a Gleitzeit run.

## Running a draft (snapshot, approval, start)

A draft runs only in Gleitzeit, and only after three explicit steps (each a POST from Studio's pages,
with the session's CSRF token - never a link or a GET):

1. **Snapshot** - the draft *as saved* (its model and its experiment, the Experiment view's YAML) is frozen
   with the identities of the code that will run it. Its hash names it; the same content is the same
   snapshot; a changed draft is a new one. A snapshot whose stored content no longer has its hash is refused.
2. **Approve** - the snapshot's page shows two plans:
   - a **preview**: the first 2 seeds, at most 30 decision moments per world in **exactly one Gleitzeit run
     per world** (never continued), and no branching or interventions. The runner itself enforces these
     limits (`preview: true` in the experiment). A world that does not end within its run is reported as
     **truncated**, not as completed, and a preview's summary draws no inferential comparison;
   - the **run** as written.

   Each plan names the agents, seeds, subjects per world, parameter combinations, the worlds, the Gleitzeit
   address and the results folder. It also gives **upper bounds** of what the runner may do
   (`experiment.execution_bound`):
   - the submitted Gleitzeit runs, counting every job: originals, checkpoint branches and full reruns (the
     convergence branch included), and intervention jobs, each with its continuations up to `max_runs`;
   - the logical decisions: per run up to `max_moments` moments, and per moment at most the declared pending
     decision keys of every map (the scenario's `MAX_PENDING` for each configuration's own initial state, or
     `max_pending`);
   - the model decisions: those of them made by model agents - bounded;
   - the model-call attempts: what those decisions' model tasks may try under Gleitzeit's default retry policy
     (3 attempts per task: the first and up to 2 retries) - *conditional*: a task's or the workflow's retry
     settings at runtime can change it, and the plan states that assumption;
   - the provider requests: *not bounded* whenever a model agent is in the plan - an attempt can send more than
     one HTTP request (e.g. following a redirect), delivery is at-least-once and retries are configurable; zero
     only for a plan with no model at all. Metadata requests (e.g. `/api/show`) are separate and not bounded.

   The page and the approval say which quantity is bounded, which conditional and which not bounded, never
   "at most unknown". Where no bound can be given, the plan says "unknown" and why. (Before 0.5.5's S4b
   follow-up the plan showed the model decisions as "model calls (provider requests)".) These numbers
   describe *intended* execution: what the runner intends to submit. A submission is sent at most once; one
   whose answer is lost has an unknown outcome, so the numbers do not say what ran under submission failures.

   The approve form carries the digest of the plan the page showed. The plan is computed again at the
   approval, and when it is no longer that one (the Gleitzeit address, the code or the installation
   changed), nothing is approved: reload the page and approve what it shows.

   **The frozen code is enforced.** A snapshot freezes the identity of the code that will run it: the
   Planspiel version, the horizon contract, the sampling protocol (since 0.5.5 - a snapshot from before it needs
   to be taken again), and the simulation, analysis and application fingerprints. It is
   compared with the running code:
   - on the snapshot's page;
   - at the approval;
   - at Start;
   - by the runner itself before it submits anything (`--frozen-identity`; on a difference it exits without
     submitting or writing).

   The model is also checked: the running compiler must read it as the same model. On any difference the
   snapshot cannot be approved or run here; take a new snapshot. The page says which part differs and
   why, for example "the runner or Studio code differs (for example after a Planspiel update)". An approval names exactly
   one snapshot by hash, its kind and that plan.
3. **Start** goes through these steps in order:
   1. It checks the snapshot's hash, its frozen identity, and that the plan is still the one approved.
   2. It prepares the start: its own **execution id** (a uuid, never a time stamp), its folder in the
      workspace (`executions/<id>/`), the runner's inputs and its results folder.
   3. Only then does it use the approval up, atomically: a reload or a double click finds it gone.
   4. It starts the execution's **supervisor** (`python -m planspiel.studio.supervise`) in its own session.

   A failure before step 3 is recorded and leaves the approval usable. A failure after it is recorded too,
   and nothing is retried silently: a new approval is needed.

   The supervisor runs apart from Studio and outlives it. It starts the runner (`python -m
   planspiel.experiment ... --snapshot <hash> --frozen-identity ... --submissions ...`), writes the
   execution's status, and enforces the preview's time limit itself:
   - **The status** goes through `preparing`, `launching`, `running` and, when Gleitzeit runs are being
     resolved, `resolving`; then `completed`, `failed` or `timed_out`. It is written atomically to
     `status.json`, with a heartbeat that stays current while the supervisor waits on Gleitzeit. A failed
     launch or a runner that ends at once is recorded with its reason.
   - **Every end accounts for every submission.** Whether the runner finished, failed or was stopped, the
     final record accounts for every submission the runner recorded:
     - runs collected in a final state are done;
     - each other run is asked about in Gleitzeit (and cancelled, for a preview) and reported as confirmed
       ended, possibly still running, or unresolved;
     - a submission without a run id is reported with an unknown outcome.

     A full run's runs are not cancelled by Studio, but a run the runner stopped waiting for is disclosed.
     The runner waits up to 3600 s for each run, then records it as `timeout` and goes on, while the run may
     still be going in Gleitzeit. The resolution has a total limit of 300 s; runs it did not reach are
     reported unresolved.
   - **Every Gleitzeit submission** of the runner is noted before it is sent, and again with its run id
     once Gleitzeit gives it (`submissions.jsonl`).
   - **At the time limit** (10 minutes for a preview) the supervisor stops the local runner. Then it asks
     Gleitzeit about every run the runner submitted, cancels each that is still going, and asks again until
     each is **confirmed ended**. A run it cannot confirm is reported **unresolved**. A submission without a
     run id is reported with an **unknown outcome**: an absent run id does not prove that nothing was
     submitted. The preview is reported as fully stopped only when nothing is unresolved or unknown.
     Stopping the local runner is never presented as stopping the remote runs. A confirmed cancellation
     means Gleitzeit stopped the run; a model call already under way inside it may still have completed.

   **Runs** shows each execution's status as its supervisor wrote it. A supervisor that stopped reporting
   (Studio's machine restarted, or it was killed) is shown as **unknown**, never as running or stopped,
   and a restarted Studio reads the status again. A Start that never reached its supervisor (Studio stopped
   while preparing it, or right after using up its approval) is shown as **interrupted**. It says the
   approval is still unused only after checking the approval store; otherwise it says that whether the
   runner ran is not known. Every world's first Gleitzeit run carries the snapshot's
   hash as an input, and `experiment.yaml` and `checks.json` name it.

Studio passes the Gleitzeit address explicitly (`GLEITZEIT_API_URL`); the token is never in a snapshot,
an approval, a run record or the runner's arguments - the runner's Gleitzeit client authenticates as the
CLI does. Results are written under Studio's first results folder (`create_app(results_dir=...)`).

## Access

Studio is single-user and uses **Gleitzeit's single token** - found as Gleitzeit finds
it: `GLEITZEIT_API_TOKEN`, `auth.token` in `gleitzeit.yaml`, or the token file `gleitzeit serve`
writes (`~/.gleitzeit/api_token`). Without one Studio does not start. A browser logs in once with it;
the cookie holds a random session id signed with the token - never the token - (HttpOnly,
SameSite=Strict), and a new token ends every session. Every page needs a session; every request that
changes something must come from Studio's own pages (Origin, else Referer) and carry the session's CSRF
token (HTMX sends it with every request). Gleitzeit's own authentication system, when it exists,
replaces this - Planspiel inherits it.

Sessions are stateless - Studio keeps no list of them. Logging out clears the cookie in that browser
only; a copied session cookie stays valid until the token changes (at most 30 days, the cookie's
lifetime). To end every session at once, **change the token** (a new token file, or a new
`GLEITZEIT_API_TOKEN`) - which also logs every browser out of the Gleitzeit UI.

## Pages

| Page | What it shows | Source |
|---|---|---|
| Experiments | every result folder under the given folders; one that cannot be read, with its reason | `checks.json`, `experiment.yaml` |
| Experiment - Overview | completion, Gleitzeit runs verified at run time (E6), the design, coupling, operating conditions | `checks.json`, `experiment.yaml` |
| Experiment - Results | forest plots of the comparisons (per family and measure; agent-free conditions per stratum), outcomes per agent, single-decision interventions (descriptive), the standard and educational reports | `checks.json` (structured), `summary*.md` |
| Experiment - Worlds | every world, filtered by id, method and agent, 50 per page | `runs.jsonl`, read as a stream |
| Experiment - Checks / Definition | checks, verification counts; the experiment as run, engine and scenario identity | `checks.json`, `experiment.yaml` |
| World | its runs' verification, a timeline on the virtual clock (decisions, events, resource transitions), a step inspector, the hidden truth apart | Gleitzeit (verified), kernel playback |
| Family | an original and every world derived from it - branches, interventions, full reruns - with branch points and shared history | `runs.jsonl` |
| Compare | two recorded worlds side by side by decision, the first difference, the hidden truth per subject | Gleitzeit (verified), kernel playback |
| Scenarios, Validation | the packaged scenarios (unavailable ones with the reason); the tested operating conditions | the package |

Every tab and page has its own address (`?tab=`, filters, page) - links, reload and browser history
work.

JSON - actions, events, observations, resources, the hidden truth, identities, check failures - shows
as a tree: an object or a list on one line with + / - to open it, closed a short preview, the path of
a part on hover and a button to copy it (long lists 200 entries at a time). *Text* switches every JSON
view on the page to the formatted text in colours; the choice is kept. The experiment as run shows as
YAML in colours, and the draft's source (Python) and experiment (YAML) are code editors with line
numbers. These are CodeMirror 5.65.2 and the JSON tree of Gleitzeit's UI, both shipped with the
package (CodeMirror's MIT licence beside it) - nothing is loaded from elsewhere. Without JavaScript the
same content shows as plain text.

In a world's step, panels with nothing in them (no invalid actions, no events, no resource operations)
are named in one line instead of taking space. The *verified* badge over the observations opens what it
covers: which decisions were replayed, the observation hashes they were checked against (recorded with
the previous decision; for the first, the start state bound to `runs.jsonl`), the resulting-state hashes
- and what it does not: it is a replay in Studio, not a run in Gleitzeit; actions, events and resources
are shown as read from the verified records; the hidden truth is derived, with no recorded hash. The
hidden truth lists its subjects closed, with a filter by name or value.

## What a world page guarantees

A world is shown only when all of the following hold - otherwise its state says why, and nothing of
the world is shown:

1. **Every source run verified by Gleitzeit** (`branch.history`, the history endpoint with
   `verify=true`): the run's history graph re-hashed, and its records recomputed against its latest
   seal - the seal covers every task's input, result, error, attempts and files by their digests
   (Gleitzeit, `docs/features/evidence.md`). States per run: `verified`, `pending` (not sealed yet -
   Studio waits up to 20 s when nothing else stands in the way), `unavailable` (Gleitzeit could not
   be asked), `not found` (the connected Gleitzeit does not have the run), `mismatch` (history or
   records do not match the seal), `not checked` (no answer before the load's bound of 60 s).
2. **The records read are consistent with the experiment's own record.** Gleitzeit verifies the
   records at the moment of the request; Studio reads them in a second request
   (`branch.task_results`, as `planspiel.dataset.load_worlds` does). The records read are checked
   against `runs.jsonl`, written when the experiment ran: the start state must have the recorded
   `start_hash`, every step must continue the one before (`previous_state_hash`), and the last must
   end in the recorded `final_hash`; a difference is shown as `mismatch`. This is a consistency
   check on the state chain, not a binding of every field: with playback (3.) the applied actions
   and inputs are bound as well - they must reproduce every state hash - but fields that do not
   enter the state (proposed and invalid actions, the listing of processed events, observation
   hashes) are not checked against the seal. Binding every retrieved record to the verified
   evidence needs Gleitzeit to expose the sealed per-task result digests to its clients (requested;
   Gleitzeit's seal holds them, its verification answer does not return them).
   A line of `runs.jsonl` without `start_hash` / `final_hash` (an older format) cannot bind the records:
   the page says "verified, not bound to runs.jsonl" instead of plain verified.
3. **Replay, not rerun.** To show what the deciders observed and the hidden truth - neither is recorded
   (records hold only the observations' hashes) - Studio replays the recorded world locally: the recorded
   actions again, no agent, nothing new executed or written, no branch or intervention. Every step's
   resulting state hash and observations' hashes must equal the record's; any divergence refuses the whole
   replay. Only with the same engine identity and the allowed scenario modules (below). A decision is shown
   with the observations it was made on - decision 1 with the start state's, decision n with those recorded
   after step n - 1 - marked verified; the hidden truth at the end is marked "derived by replay, not
   recorded". New executions - experiments, previews, branches, changed models or parameters - are never
   run by Studio itself; they go through Gleitzeit.

**Playback runs scenario code.** The scenario a result folder names is imported only when it is one of
Planspiel's packaged scenarios, or a module named when Studio was started
(`--scenario-module mylab.scenarios.queue`, repeatable). Anything else is not imported - the world's steps are
shown, its observations and hidden truth are not ("scenario module ... not allowed"). A result folder
never chooses what code runs. Records in a format Studio does not read (a field missing) are a stated
problem, not an error page.

What this does not establish: the window between verification and reading is narrowed, not closed
(see 2.); a seal is not a signature - it detects changes against the sealed
copy, not who wrote the records or edits before sealing, nor someone replacing records, seals and
`runs.jsonl` together. `runs.jsonl` is a local file: a result folder is as trustworthy as the place
it is kept.

## Statistics

Studio shows the saved results: the reports as the runner wrote them (an educational report not
saved is rendered from `checks.json` by `planspiel.report`, labelled as such). Intervals are the
reported ones (`ci`), which is where the comparison's state shows one: an interval that is not shown is not
drawn and is in no field of the saved result. Each comparison's row begins with its state (confirmatory,
exploratory or descriptive only) and the reasons.

Figures draw the saved numbers only, with every annotation the report gives the same comparison
(tested-conditions state and reason, CAUTION, few seeds, degenerate or zero-width intervals, favours
or direction only, missing data). Single-decision interventions are descriptive - counts and mean
differences, no interval. A comparison of two worlds is a description of two trajectories, not a
statistical comparison.

## Known limitations

- **A submission can have an unknown outcome.** Gleitzeit's client sends a submission at most once (required
  version 0.6.0; in Gleitzeit since 0.5.9). When the answer is lost - no answer in time, the connection lost
  after sending, a server error - the run may exist or not. At-most-once is not exactly-once.
  - Planspiel adds no retry of its own.
  - A failed submission is recorded as of **unknown outcome** and reported as "outcome unknown - check
    Gleitzeit before resubmitting". It is never presented as "not created" and never sent again.
  - Gleitzeit says so itself (`gleitzeit.client.OutcomeUnknownError`, recognised by its class). Any other
    failure of a submission is reported the same way.
  - An approval plan's counts are therefore intended execution: they do not say what ran under submission
    failures.

- **Records from before 0.5.3** are compared by the legacy fingerprint, which covers every package file:
  after any change - Studio included - their observations and hidden truth are not replayed (their
  steps are shown). Records from 0.5.3 on compare by the simulation fingerprint
  ([identity.md](identity.md)): a Studio update no longer affects them.
- **Outcome distributions** are the saved per-agent summaries (mean or rate, interval over seeds,
  min/max); per-subject values are not stored in `checks.json`.
- **Older result formats** (early 0.5.x) lack per-check status, tested-conditions fields and
  verification counts; Studio says "not recorded". `planspiel.report` drops the word "OUTSIDE" when
  rendering such a summary (recorded for the core); the saved report keeps it.
- **Large worlds**: the timeline and inspector render every step of a world; worlds with thousands of
  decisions are not paginated yet.
- **A world is loaded twice** when it is opened and then compared - nothing is cached between pages.
