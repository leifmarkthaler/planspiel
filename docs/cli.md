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

| Option | |
|---|---|
| `experiment` | the experiment's YAML file |
| `--out DIR` | the output folder (default `experiments/out/<name>-<time>`): experiment.yaml, runs.jsonl, checks.json, summary.md |
| `--allow-dirty` | run with uncommitted changes - for trials, not results |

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
| `--phase pilot\|final` | ADEMP: the data namespace - pilot and final never share data (default `final`; module A uses `pilot2a` / `final2a`) |
| `--reps N` | repetitions (default 5,000) |
| `--bootstrap N` | resamples per interval (default 2,000) |
| `--alpha A` | 1 - the confidence level (default 0.05) |
| `--workers N` | processes (default: all CPUs) |
| `--json FILE` | write the results, with the engine identity |
| `--markdown FILE` | ADEMP: write the report |

The independent comparator of the causal reference: `python independent/causal_reference_simpy.py
[--seeds N] [--replications N] [--json FILE]` (needs `simpy`; not part of the package).
