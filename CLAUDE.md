# Planspiel - rules for working on it

## Planspiel is a layer over Gleitzeit - never a second runtime

Planspiel **defines**; Gleitzeit **runs, records, branches, archives and
compares** the simulation. Every step of a simulated world - agents
deciding, the world advancing, a branch - runs as a Gleitzeit task in a
Gleitzeit run, so it is recorded (inputs, outputs, versions, seal,
provenance). A Python task runs on Gleitzeit too - "it is just Python" is
never a reason to run a world's step outside. Evaluating finished worlds
(checks, statistics, measures) is Planspiel's own - see below.

What Planspiel is:

- the **kernel** (`core`, `actions`, `resources`, `dist`, `geo`, ...) and the
  **scenarios**: pure functions. They import nothing from Gleitzeit so that
  they can run *inside* Gleitzeit tasks and be unit-tested - not so that a
  second way of running worlds exists;
- **workflow definitions** (`@gz.task`, `@gz.workflow`) that put the kernel,
  agents, checks, measures and evaluations into Gleitzeit runs;
- the scenario-specific logic those tasks execute.

What Planspiel must not build (Gleitzeit has it - use it):

| Need | Gleitzeit's mechanism |
|---|---|
| run, retry, continue | runs, loops, maps, `retry_workflow` |
| a counterfactual branch | `replay_workflow(run, workflow=<changed definition>)` - only what gets a different input runs again; `get_lineage` |
| compare two runs | `diff_runs` |
| archive, verify, export | archive (S3), seal, `get_workflow_history(verify=True)`, `export_run` (PROV, RO-Crate) |
| a report of a run | `get_workflow_report` |
| model calls, providers, provenance | `gz.ollama`, `gz.openai` endpoints, `gz.shell` (Claude CLI), `gz.validate_json` |
| a human decision | `gz.approval(signal)` |
| evaluation, statistics, leakage, scenario checks | Python tasks in a Gleitzeit run |

When Gleitzeit lacks something Planspiel needs, it goes on **Gleitzeit's**
list (`gleitzeit 0.0.7/TODO.md`) - Planspiel does not work around it.
Known gaps (2026-12-10): a run holds at most ~90 decision moments (loop and
commit limits - continuation runs are a workaround, not a design); a replay
in Python needs the client (no `Workflow.replay` returning a `Run`).
Before calling something a gap, read Gleitzeit's docs (`docs/features/`) and
check the run's tasks - e.g. replay *does* reuse loop iterations one by one.

Local, without Gleitzeit, only: the unit tests (`pytest`), and nothing that
produces a result someone will use.

**Removed (2026-12-10):** Planspiel's own archive, verification, replay
viewer and provenance-graph export (`archive.py`, `verify.py`, `replay.py`,
`export.py`) - Gleitzeit's seal, history, archive, `diff_runs`, `export_run`
and UI do this.

**Moved (2026-12-10):** branching - a branch is `replay_workflow` with the
agent "A>B@k"; every decision's input carries only its moment's agent
(`workflow.due`), so Gleitzeit reuses decisions 1..k. Keep it that way: no
parameter that changes between original and branch may reach a task whose
decision lies before the branch point.

**Evaluation and statistics are Planspiel's** (user, 2026-12-10): they are
not part of the simulation, so they run in Planspiel - the experiment's checks
(E1-E6), outcomes, paired comparisons and sizing (`experiment.py`,
`stats.py`), the leakage measure (`leakage.py`). They read the worlds from
Gleitzeit's runs; they never run, branch or record worlds themselves.
The scenario checks (`checks.py`) drive worlds with the kernel directly - as
tests of a scenario while it is written, like unit tests; a world whose
result is used runs in Gleitzeit.

## Other rules

- Synthetic data only; the clinical models are placeholders - no clinical claim.
- Clinical content (case mix, parameters, rules, harm) comes from the clinical
  partners; the engine is built by the user with Claude.
- Commit locally between steps; push once at the end of a batch (CI runs once).
- `docs/design/` is private working space (gitignored).
- Every packaged scenario's worlds must end as recorded
  (`tests/data/reference_hashes.json`); an intended change regenerates the file
  in its own, explained commit.
