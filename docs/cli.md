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
| `scenario` | a scenario of the package (`cauda_equina`) or any importable module (`mylab.scenarios.sepsis`) |
| `--seeds N` | seeds 0..N-1 (default 20) |
| `--world JSON` | `initial_state`'s arguments - repeat for several world shapes (default `{}`) |
| `--state-budget BYTES` | the largest state allowed (default 50,000) |
| `--calibrate` | also the calibration report: every measure per scripted policy, with flags |
| `--temporal` | also temporal integrity verification: every draw effective after a cut replaced, earlier observations and decisions must not change (5 seeds; reports its coverage - "not tested" when nothing was perturbed) |
| `--strict` | with `--temporal`: a stream drawn at setup without `at=` fails |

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
| `--scenario NAME` | a scenario module (default `spondylodiscitis`) |
| `--world JSON` | `initial_state`'s arguments (instead of the three below) |
| `--policy NAME`, `--agent NAME` | a scripted policy or `ollama:<model>` (default `mri_now`) |
| `--seed N` | the world's seed (default 7) |
| `--patients N` | spondylodiscitis: patients (default 1) |
| `--together` | spondylodiscitis: the patients arrive at the same time |
| `--mri-units N` | spondylodiscitis: scanners (default the scenario's 1) |
| `--max-moments N` | decision moments per run (default 90; more needs raised Gleitzeit limits) |
| `--options JSON` | a model agent's sampling settings, e.g. `'{"temperature": 0, "seed": 1}'` |

### `python -m planspiel.branch`

An original world and its branches as Gleitzeit replays (spondylodiscitis - a demonstration of
`replay_workflow`; experiments branch through `planspiel.experiment`).

| Option | |
|---|---|
| `--seed N` | the world's seed (default 7) |
| `--policy NAME` | the original's policy (default `mri_now`) |
| `--after K` | branch after decision K (default 2) |
| `--policies NAME ...` | the branches' policies (default `mri_12h no_mri`) |

### `python -m planspiel.experiment <experiment.yaml>`

A batch experiment: every world, branch and full rerun as Gleitzeit runs, the checks E1-E7, outcomes,
comparisons ([tutorial, batch experiments](tutorial-scenarios.md#batch-experiments)). Exits 1 when a
check fails or was not executed.

A scenario without decisions (`DECIDES = False`, or a declarative model without actions) runs without
agents; its conditions are compared by world axis with `analysis.compare: {axis, reference}`, paired by
seed, one comparison per combination of the other axes. Each comparison is reported within / known
inadequate / outside the [empirically tested operating conditions](validation/conditions.md);
`analysis.rare` declares rare outcomes, `analysis.exploratory_intervals: true` shows a marked interval
outside them.

| Option | |
|---|---|
| `experiment` | the experiment's YAML file |
| `--out DIR` | the output folder (default `experiments/out/<name>-<time>`): experiment.yaml, runs.jsonl, checks.json, summary.md |
| `--educational` | also write summary-educational.md: the report plus "How to interpret this report" ([reports](#reports---standard-and-educational)) |
| `--allow-dirty` | run with uncommitted changes - for trials, not results |
| `--snapshot sha256:<hex>` | the Studio snapshot this experiment was approved for (Studio passes it): an input of every world's first Gleitzeit run, recorded in `experiment.yaml` (`_snapshot`) and `checks.json` (`snapshot`) |
| `--submissions <file>` | every Gleitzeit submission is noted there as it happens - before it is sent, and with its run id once Gleitzeit gives it (Studio passes it, so that a preview's runs can be cancelled; a submission without its id is one whose outcome is not known) |
| `--frozen-identity <file>` | the code identity a Studio snapshot froze (Studio passes it): version, horizon contract, the three fingerprints and the model's digest. Checked before anything is submitted; on a difference nothing runs and nothing is written (exit 3) |

## Datasets

### `python -m planspiel.dataset export <experiment output>`

The complete worlds of an experiment, replayed, verified and written as four tables and a manifest -
by a Gleitzeit run, whose files they become ([tutorial, limits](tutorial-scenarios.md#limits-today)).
Only against the default Gleitzeit (`http://localhost:8000`): its task cannot reach another address or its token,
so with `GLEITZEIT_API_URL` set elsewhere it refuses (exit 2) and points to `rows` (0.5.5, P11).

| Option | |
|---|---|
| `experiment_out` | the experiment's output folder (runs.jsonl, experiment.yaml) |
| `--split FRACTIONS` | e.g. `0.7,0.15,0.15` - train, validation, test, by seed (one to three positive fractions) |
| `--split-mode stable\|exact` | `stable` (default): a seed's partition is a hash fraction - adding seeds never moves one; `exact`: exact counts, adding seeds can move seeds |
| `--split-salt TEXT` | the hash's namespace (default `planspiel`) - keep it to extend a dataset |
| `--truth full\|changes` | truth rows: every value after every input, action and event (default), or only what changed since the subject's last row |
| `--format parquet\|jsonl` | Parquet (default; needs `planspiel[dataset]`) or JSON lines |
| `--deep` | verify every source run's evidence deep - every value and file behind its digests re-hashed - not only the records' digests (needs a Gleitzeit client that offers it; otherwise the export fails rather than checking shallow) |

### `python -m planspiel.dataset download <run id>`

The files of an export run, each checked against its recorded SHA-256.

| Option | |
|---|---|
| `run_id` | the export's Gleitzeit run |
| `--to DIR` | where to write them |

### `python -m planspiel.dataset rows <experiment output>`

(0.5.5) The raw rows of an experiment's complete worlds from the configured Gleitzeit at **any** address - read in
this process with `GLEITZEIT_API_URL` and the client's own token; every source run verified, every world replayed
and checked: `outcomes.jsonl` (each subject's outcomes per world), `paths.jsonl` (every realized requirement and
pathway leg - departure, arrival, access, combination, leaving, ready, failed) and `manifest.json` (the address, the
worlds with their final hashes and source runs, file digests).

| Option | |
|---|---|
| `experiment_out` | the experiment's output folder (runs.jsonl, experiment.yaml) |
| `--to DIR` | where to write them |
| `--scenario NAME` | the scenario, if not the one in experiment.yaml |
| `--deep` | verify every source run's evidence deep |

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
| `--folder PATH` | where the archived results are (default: the repository's `docs/validation`) |

## Reports - standard and educational

### `python -m planspiel.report <result.json>`

Renders a saved result again - an experiment's `checks.json`, or a validation result (the benchmark,
ADEMP, ADEMP 2 modules A-D) - without running anything: no simulation, no Gleitzeit. Every report, in
both modes, ends with the calculation's provenance and methodology references linked at the revision
the result was calculated with (a document or section that did not exist then is named, not linked as
if it applied). The educational mode adds "How to interpret this report": fixed explanations chosen by
what the result contains (estimands, the paired seed design, intervals, missing values and bounds,
multiplicity, the limits of causal and clinical claims; for ADEMP results the measures, pilot and final,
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

Planspiel Studio (stage 1.1, read-only; needs `planspiel[studio]`; pages and guarantees:
[docs/studio.md](studio.md)): the experiment results found under
the folders (default `experiments/out`) - the saved reports (standard and educational; an educational
report not saved is rendered from `checks.json` by `planspiel.report`), the checks,
the worlds with a link to each Gleitzeit run, the experiment as run - and the packaged scenarios and
the tested statistical operating conditions. A world's steps are loaded from Gleitzeit with every
source run verified (`GLEITZEIT_API_URL`; links go to Gleitzeit's UI, `GLEITZEIT_UI_URL`, default `http://localhost:8004`) and
played back by the kernel: observations per step and, separately, the hidden truth at the end - only
when the records were made by this installation's engine code. Each run's state is shown - verified,
pending (evidence still being sealed, waited for up to 20 s), unavailable, not found, mismatch - and
nothing of a world whose runs did not all verify. Studio computes nothing and never
writes into a result folder.

| Option | |
|---|---|
| `DIR ...` | folders searched for experiment output (a folder with `runs.jsonl` and `checks.json`), up to 4 levels deep |
| `--host HOST` | a loopback address only - 127.0.0.1 (default), ::1 or localhost. Access: Gleitzeit's single token (log in once in the browser; [studio.md](studio.md#access)) - without a token Studio does not start |
| `--port N` | the port (default 8765) |
| `--scenario-module MODULE` | a scenario module besides the packaged ones that playback may import (repeatable). Playback runs scenario code: a result folder names its scenario, but only packaged scenarios and the modules named here are imported - others show "not allowed" |
