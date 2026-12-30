# Command line

Every command Planspiel has, with every option (`tests/test_cli_reference.py` checks that this page
names them all). Commands that run worlds need a running Gleitzeit (`GLEITZEIT_API_URL`, default
`http://localhost:8000`) with Planspiel installed where its workers run; the checks, leakage and
validation run without one - they test a scenario or the statistics, they produce no results.

## Scenarios - before anything runs

### `python -m planspiel.checks <scenario>`

The kernel's rules for a scenario (interface, plain JSON, determinism, playback, ends, no leak,
invalid actions, branching, information, budget), run statistics, and optionally the calibration
report ([tutorial, section 4](tutorial-scenarios.md)).

| Option | |
|---|---|
| `scenario` | a scenario of the package (`illness_y`) or any importable module (`mylab.scenarios.queue`) |
| `--seeds N` | seeds 0..N-1 (default 20) |
| `--world JSON` | `initial_state`'s arguments - repeat for several world shapes (default `{}`) |
| `--state-budget BYTES` | the largest state allowed (default 50,000) |
| `--calibrate` | also the calibration report: every measure per scripted policy, with flags |
| `--temporal` | also temporal integrity verification: every draw effective after a cut replaced, earlier observations and decisions must not change (5 seeds; reports its coverage - "not tested" when nothing was perturbed) |
| `--strict` | with `--temporal`: a stream drawn at setup without `at=` fails |

### `python -m planspiel.temporal <command>`

Temporal-integrity records: what the temporal-integrity procedure (`python -m planspiel.checks --temporal`) found
for a scenario in the world configurations a record names. An experiment does not repeat the procedure; it reads a
record, and without a usable one for a world configuration no comparison of that configuration is confirmatory.
A record establishes that the configurations it names passed this procedure with the code, seeds, cuts and
limits it names - not temporal integrity for every execution.

| Command or option | |
|---|---|
| `make <scenario> --out FILE` | a record for one scenario (a packaged one, a module, or `model:<file>`) |
| `--world JSON` | with `make`: a world configuration - repeat for several (default: the scenario's default world) |
| `--seeds N` | with `make`: seeds 0..N-1 (default 5) |
| `--budget N` | with `make`: decisions per course (default 500); a course ended by it is "not tested" |
| `--out FILE` | with `make`: where the record is written |
| `write` | makes the packaged records again (`evidence/temporal/` in the package) |
| `compare` | makes the packaged records again and compares them with those in the package; exit 1 on a difference. **A release step:** no digest of the package covers the records |
| `digest` | the digest of the packaged records, stated in a release beside the package's digests |

### `python -m planspiel.leakage <scenario>`

How much the observations reveal of the hidden state - classifiers over all observed fields, trained
and evaluated on separate seeds (needs `planspiel[leakage]`).

| Option | |
|---|---|
| `--seeds N` | seeds 0..N-1 (default 200) |
| `--world JSON` | `initial_state`'s arguments, repeatable (default `{}`) |
| `--hidden NAME` | only this hidden value, repeatable (default: all) |
| `--json` | the result as JSON instead of the table |

## Worlds and experiments - in Gleitzeit

### `python -m planspiel.workflow`

One world as a Gleitzeit run (continued while it is longer than a run holds).

| Option | |
|---|---|
| `--scenario NAME` | a scenario module (default `illness_x`) |
| `--world JSON` | `initial_state`'s arguments (instead of the three below) |
| `--policy NAME`, `--agent NAME` | a scripted policy or `ollama:<model>` (default `scan_now`) |
| `--seed N` | the world's seed (default 7) |
| `--patients N` | the default scenario (`illness_x`, Illness X): subjects (default 1) |
| `--together` | the default scenario: the subjects arrive at the same time |
| `--scan-2-units N` | the default scenario: shared scanners, its world argument `scan_2_units` (default 1) |
| `--max-moments N` | a cap on decision moments per run - a whole number of at least 1 (default 90); a run holds the run capacity computed for the cast and world, at most this ([api.md](api.md), **Run capacity**) |
| `--options JSON` | the model agents' settings, bound to roles ([api.md](api.md), **Model settings**), e.g. `'{"temperature": 0, "seed": 1}'` (flat: Ollama roles) or `'{"roles": {"triage": {"seed": 1}}}'`; a key given twice with different values is refused, and so is `--options` given more than once unless every copy is the same; settings that would reach no model of the run (a selector not assigned, a role a script decides, flat settings without an Ollama model) are refused |

It ends with a summary as JSON: the runs, whether the world ended, `outcomes` per subject (the scenario's own
`subjects` - its jobs, calls or patients), `allocations`, and `actions` - one human-readable line per decision
moment, each actor with its applied value: an ordinary action token alone or with numeric hours in the compact
form (`p1:order_scan_2`, `p1:wait(2h)`), anything else whole as JSON (`triage:desk/p1:{"category":"urgent"}`). The
value shown is the one applied, which for a rejected or missing answer is the scenario's own: Illness X and Illness Y
apply their default (`p1:wait(1h)`), the priority queue and the shared bay apply none (`null`). The rejection itself
is listed under `invalid_actions`, with its reason. The line is a summary to read, not an encoding to
parse - the records hold the applied values. A world that does not end, or a run that fails, exits non-zero.

### `python -m planspiel.branch`

An original world and its branches as Gleitzeit replays (`illness_x`, Illness X - a demonstration of
`replay_workflow`; experiments branch through `planspiel.experiment`).

| Option | |
|---|---|
| `--seed N` | the world's seed (default 7) |
| `--policy NAME` | the original's policy (default `scan_now`) |
| `--after K` | branch after decision K (default 2) |
| `--policies NAME ...` | the branches' policies (default `scan_12h no_scan`) |

### `python -m planspiel.experiment <experiment.yaml>`

A batch experiment: every world, branch and full rerun as Gleitzeit runs, the checks E1-E7, outcomes,
comparisons ([tutorial, batch experiments](tutorial-scenarios.md#batch-experiments)). A failed check or an applicable check that did not run
normally gives exit code 1. Missing temporal evidence is the exception. The run can succeed
while `temporal_integrity` is marked `not executed`. A comparison that reads any affected
world then has no interval or policy preference. A failed temporal check still fails the experiment.
A check marked `not applicable` does not affect the exit code.

A scenario without decisions (`DECIDES = False`, or a declarative model without actions) runs without
agents; its conditions are compared by world axis with `analysis.compare: {axis, reference}`, paired by
seed, one comparison per combination of the other axes. Each comparison is placed within / known
inadequate / outside the [empirically tested operating conditions](validation/conditions.md) and has one
state - confirmatory, exploratory or descriptive ([API reference](api.md)); `analysis.rare` declares rare
outcomes, `analysis.exploratory_intervals: true` shows a marked interval where no reason forbids one.

| Option | |
|---|---|
| `experiment` | the experiment's YAML file |
| `--out DIR` | the output folder (default `experiments/out/<name>-<time>`): experiment.yaml, runs.jsonl, checks.json, summary.md |
| `--educational` | also write summary-educational.md: the report plus "How to interpret this report" ([reports](#reports---standard-and-educational)) |
| `--allow-dirty` | run with uncommitted changes - for trials, not results |
| `--snapshot sha256:<hex>` | the Studio snapshot this experiment was approved for (Studio passes it): an input of every world's first Gleitzeit run, recorded in `experiment.yaml` (`_snapshot`) and `checks.json` (`snapshot`) |
| `--submissions <file>` | every Gleitzeit submission is noted there as it happens - before it is sent, and with its run id once Gleitzeit gives it (Studio passes it, so that a preview's runs can be cancelled; a submission without its id is one whose outcome is not known) |
| `--temporal-record FILE` | a temporal-integrity record of the scenario for this experiment's world configurations (`python -m planspiel.temporal make`), read before the packaged one; repeatable. For a world configuration without a usable record the check `temporal_integrity` is "not executed": the run stands, and no comparison of that configuration is confirmatory |
| `--frozen-identity <file>` | the code identity a Studio snapshot froze (Studio passes it): version, horizon contract, sampling protocol, the three fingerprints and the model's digest. Checked before anything is submitted; on a difference nothing runs and nothing is written (exit 3) |

## Datasets

### `python -m planspiel.dataset export <experiment output>`

The complete worlds of an experiment, replayed, verified and written as four tables and a manifest -
by a Gleitzeit run, whose files they become ([tutorial, limits](tutorial-scenarios.md#limits-today)).

| Option | |
|---|---|
| `experiment_out` | the experiment's output folder (runs.jsonl, experiment.yaml) |
| `--split FRACTIONS` | e.g. `0.7,0.15,0.15` - train, validation, test, by seed (one to three positive fractions) |
| `--split-mode stable\|exact` | `stable` (default): a seed's partition is a hash fraction - adding seeds never moves one; `exact`: exact counts, adding seeds can move seeds |
| `--split-salt TEXT` | the hash's namespace (default `planspiel`) - keep it to extend a dataset |
| `--truth full\|changes` | truth rows: every value after every input, action and event (default), or only what changed since the subject's last row |
| `--format parquet\|jsonl` | Parquet (default; needs `planspiel[dataset]`) or JSON lines |
| `--deep` | verify every source run's evidence deep - every value and file behind its digests re-hashed - not only the records' digests (needs a Gleitzeit client that offers it; otherwise the export fails rather than checking shallow) |

### `python -m planspiel.verify <experiment.yaml>`

Verify an experiment's runs offline against the expected inventory - the plan and the runner's submission record -
with Gleitzeit's public decision check on every run ([api.md](api.md#8-offline-verification)). No request of any
kind. Exit 0 verified, 1 not verified, 2 an input unreadable; the machine-readable result is written as JSON.

| Option | |
|---|---|
| `experiment` | the experiment file (the plan) |
| `--submissions FILE` | the runner's submission record (`python -m planspiel.experiment --submissions`) |
| `--manifests DIR\|FILE` | the runs' Gleitzeit manifests - a folder of `.json` files or one JSON list; acquiring them needs access to Gleitzeit's store or archive |
| `--sources DIR\|FILE` | further manifests a reuse link may lead to |
| `--collected FILE` | `{run id: {"results", "ids"}}` - what a client read for each run through Gleitzeit's API, checked against the manifest |
| `--out FILE` | where to write the result (standard output otherwise) |

### `python -m planspiel.dataset download <run id>`

The files of an export run, each checked against its recorded SHA-256.

| Option | |
|---|---|
| `run_id` | the export's Gleitzeit run |
| `--to DIR` | where to write them |

## Validation of the statistics

### `python -m planspiel.validation`

The Monte Carlo benchmark of the paired statistics ([validation](validation/README.md)); local, pure
statistics. Exits 1 when a setting undercovers or a negative control is not detected.

| Option | |
|---|---|
| `--setting NAME` | only this setting, repeatable (default: all) |
| `--ademp` | the extended benchmark of [ademp.md](validation/ademp.md) instead |
| `--ademp2a` | ADEMP 2 module A - informative missingness ([ademp2.md](validation/ademp2.md)) |
| `--ademp2b` | ADEMP 2 module B - continuous and count outcomes ([ademp2.md](validation/ademp2.md)) |
| `--ademp2c` | ADEMP 2 module C - studentized and wild cluster bootstrap ([ademp2.md](validation/ademp2.md)) |
| `--ademp2d` | ADEMP 2 module D - multiplicity ([ademp2.md](validation/ademp2.md)) |
| `--phase pilot\|final` | ADEMP: the data namespace - pilot and final never share data (default `final`; modules A-D use `pilot2a` / `final2a` to `pilot2d` / `final2d`) |
| `--reps N` | repetitions (default 5,000) |
| `--bootstrap N` | resamples per interval (default 2,000) |
| `--alpha A` | 1 - the confidence level (default 0.05) |
| `--workers N` | processes (default: all CPUs) |
| `--json FILE` | write the results, with the engine identity |
| `--markdown FILE` | ADEMP: write the report |
| `--educational` | add "How to interpret this report" to the report ([reports](#reports---standard-and-educational)) |

The independent comparator of the causal reference: `python independent/causal_reference_simpy.py
[--seeds N] [--replications N] [--json FILE]` (needs `simpy`; not part of the package).

### `python -m planspiel.validation3`

ADEMP 3 - action-level intervention effects ([ademp3.md](validation/ademp3.md)): recipient, peer and
system effects, attempted against applied, the clustering negative control. Needs numpy (a development
tool, not part of the package's runtime).

| Option | |
|---|---|
| `--phase pilot\|final` | the data namespace (`pilot3`, `final3`) - pilot and final never share data |
| `--reps N` | repetitions per setting (protocol: 500 pilot, 5,000 final) |
| `--bootstrap N` | resamples (default 2,000) |
| `--alpha A` | 0.05 |
| `--workers N` | processes (default: all CPUs) |
| `--json PATH` | the results |
| `--markdown PATH` | the report |

### `python -m planspiel.conditions`

The empirically tested operating conditions, derived from the archived ADEMP results
([conditions.md](validation/conditions.md)) - what the reports use to say whether an analysis is within
them.

| Option | |
|---|---|
| `--write` | write the packaged table (`tested_conditions.json`) and `docs/validation/conditions.md` |
| `--environments` | the table of numerical environments (`tested_environments.json`), this build's status in it, and what a release must not ship with: a platform meant to be supported without a row, a row that does not say what was measured, this build known incompatible (exit 1) |
| `--folder PATH` | where the archived results are (default: the repository's `docs/validation`) |

## Reports - standard and educational

### `python -m planspiel.report <result.json>`

Renders a saved result again - an experiment's `checks.json`, or a validation result (the benchmark,
ADEMP, ADEMP 2 modules A-D) - without running anything: no simulation, no Gleitzeit. Every report, in
both modes, ends with the calculation's provenance and methodology references linked at the revision
the result was calculated with (a document or section that did not exist then is named, not linked as
if it applied). The educational mode adds "How to interpret this report": fixed explanations chosen by
what the result contains (estimands, the paired seed design, intervals, missing values and bounds,
multiplicity, the limits of causal and real-world claims; for ADEMP results the measures, pilot and final,
and a worked example taken from the result itself). The numbers, warnings and decisions are the same in
both modes; a later Planspiel rendering a saved result says so. Exits 2 for a file that is not a saved
result.

| Option | |
|---|---|
| `result` | `checks.json` of an experiment, or a validation result JSON |
| `--educational` | add "How to interpret this report" |
| `--out FILE` | write the report here instead of printing it |

Examples, both from the same saved pilot result:
[standard](validation/examples/ademp2a-pilot-7033050.standard.md),
[educational](validation/examples/ademp2a-pilot-7033050.educational.md).

## Studio - results in the browser

### `python -m planspiel.studio [DIR ...]`

[Planspiel Studio](studio.md) is an experimental browser interface requiring `planspiel[studio]`.
Use it to author scenarios, approve snapshots, launch and monitor runs through Gleitzeit,
and inspect saved results.

Studio searches the specified folders (default `experiments/out`) for saved reports (standard and educational).
An educational report can also be rendered from `checks.json` by `planspiel.report`. Studio shows the checks,
the worlds with a link to each Gleitzeit run, the experiment as run - and the packaged scenarios and
the tested statistical operating conditions. A world's steps are loaded from Gleitzeit with every
source run verified (`GLEITZEIT_API_URL`; links go to Gleitzeit's UI, `GLEITZEIT_UI_URL`, default `http://localhost:8004`) and
played back by the kernel: observations per step and, separately, the hidden truth at the end - only
when the records were made by this installation's engine code. Each run's state is shown - verified,
pending (evidence still being sealed, waited for up to 20 s), unavailable, not found, mismatch - and
nothing of a world whose runs did not all verify. Inspecting saved results leaves them unchanged. Studio does not recompute the statistical estimates.

| Option | |
|---|---|
| `DIR ...` | folders searched for experiment output (a folder with `runs.jsonl` and `checks.json`), up to 4 levels deep |
| `--host HOST` | a loopback address only - 127.0.0.1 (default), ::1 or localhost. Access: Gleitzeit's single token (log in once in the browser; [studio.md](studio.md#access)) - without a token Studio does not start |
| `--port N` | the port (default 8765) |
| `--scenario-module MODULE` | a scenario module besides the packaged ones that playback may import (repeatable). Playback runs scenario code: a result folder names its scenario, but only packaged scenarios and the modules named here are imported - others show "not allowed" |
