# Reproducing the validation

Every result in [the validation report](README.md), with the command that produced it, the code it
ran, what to expect and what it costs. Synthetic data only; no network access is needed (live
experiments need a local Gleitzeit server, not the internet).

## Setup

```bash
git clone https://github.com/leifmarkthaler/planspiel && cd planspiel
git checkout <commit>                   # the commit named for the result - see "Which code" below
python -m venv .venv && . .venv/bin/activate
pip install -e ".[test]"                # SimPy, scikit-learn, pyarrow, jsonschema, pytest
```

**Which code.** Each archived result records the code it ran: the git commit (in its file name) and
the source digest of the Planspiel package, with the Python version, platform and dependency versions
(`engine` in the JSON). Rerun a result from **its** commit - a later commit may have changed the
generator or the statistics. The commits of the studies run again for 0.5.5 are not public: see
"Development commits" below. To check that your checkout is the code a result ran:

```bash
python -c "from planspiel.identity import engine_identity as e; print(e()['source_digest'])"
```

and compare it with `engine.source_digest` in the result's JSON. The digest covers Planspiel's own
files; dependency versions are listed separately (`engine.environment.dependencies`). Results from
0.5.3 on also carry the simulation, analysis and application fingerprints
([identity.md](../identity.md)): a validation result's statistics are the analysis fingerprint's.

**Exact or statistical.** The simulation studies draw every random number from fixed, documented
seeds - a rerun from the same commit is expected to give the same numbers. Checked on 2026-12-11: the
ADEMP 3 final (from c330239) and the ADEMP 1 pilot (from 9454736), rerun from their commits, gave
**every value identical** to the archived results (453 / 453 and 150 / 150 rows; same source digest;
same Python 3.11.4, platform and dependency versions as recorded). Not checked: another platform or
other dependency versions (numpy in particular) - they may change the last digits of resampling
results. The conclusions are judged against Monte Carlo standard errors (MCSE), which every report
gives, not against the last digit.

**Cost.** Wall times below were measured on an Apple M-series laptop with 6-7 worker processes
(`--workers`). They scale roughly inversely with the number of cores.

## The results

### Simulation correctness - the kernel against queueing theory and SimPy

| Result | Commit | Command | Expected | Time |
|---|---|---|---|---|
| M/M/c benchmark ([report](queue-benchmark-608ad98.md), [raw](queue-benchmark-608ad98.json)) | 608ad98 | `python independent/queue_benchmark.py --reps 200 --workers 6 --json out.json --markdown out.md` | `acceptance passed, pathwise exact`; all 36 primary targets within tolerance; Planspiel and SimPy identical customer by customer in every replication; exit 0 | 5,477 s wall (6), of which about an hour an outside pause |
| Hand-computed traces, Erlang C, pathwise agreement | any | `python -m pytest tests/test_queue_mmc.py` | all pass | seconds |

Specification: [queueing-reference-spec.md](queueing-reference-spec.md). The SimPy model
(`independent/queue_simpy.py`) imports nothing from Planspiel.

### Counterfactual correctness - closed-form potential outcomes

| Result | Commit | Command | Expected | Time |
|---|---|---|---|---|
| Causal reference in SimPy = closed form; what common random numbers buy ([raw](simpy-comparator.json)) | any (since c0918fb) | `python independent/causal_reference_simpy.py --seeds 1000 --replications 2000 --json out.json` | 5,000 / 5,000 worlds equal the closed form; the broken coupling differs in 5,000 / 5,000; variance ratio matched vs independent about 2.8; exit 0 | not recorded |
| Planspiel kernel = SimPy, patient by patient | any | `python -m pytest tests/test_independent_comparator.py` | all pass | seconds |
| Causal reference through Gleitzeit ([summary](causal-reference-116acf7.md)) | 116acf7 | `python -m planspiel.experiment experiments/causal-reference.yaml` (a running `gleitzeit serve`) | every check passed for 350 runs, E7 350 / 350; effects -0.142 [-0.180, -0.108] and -0.092 [-0.122, -0.064]; exit 0 | 1,318 s |
| Negative control ([summary](causal-reference-negative-116acf7.md)) | 116acf7 | `python -m planspiel.experiment experiments/causal-reference-negative.yaml` | E7 fails for 20 / 20 worlds, every other check passes; **exit 1 is the expected result** | not recorded |
| Interference (`causal_reference_shared`) | any (since 0.4.1) | `python -m pytest tests/test_causal_reference_shared.py`; through Gleitzeit `experiments/ci-interference.yaml` | all pass; E7 for every world | seconds / minutes |
| Agentless reference (`exposure_reference`) | any (since 0.5.0) | `python -m pytest tests/test_agentless.py`; through Gleitzeit `experiments/ci-agentless.yaml` | all pass; E7 for every world; the no-effect control exactly 0 | seconds / minutes |

Specifications: [causal-reference-spec.md](causal-reference-spec.md),
[causal-reference-shared-spec.md](causal-reference-shared-spec.md). The 1,000-seed run
(`experiments/causal-reference-1000.yaml`, about 7,000 Gleitzeit runs) is opt-in.

### Statistical validity - the Monte Carlo studies (ADEMP)

Protocols, fixed before their runs: [ademp.md](ademp.md) (ADEMP 1), [ademp2.md](ademp2.md),
[ademp3.md](ademp3.md). Pilots and finals use separate data namespaces (`--phase`) and never share
random numbers. Every command takes `--json` and `--markdown` for the output.

| Study | Commit | Command | Final: settings x repetitions | Time (cores) |
|---|---|---|---|---|
| Estimator benchmark ([raw](stats-benchmark-c0918fb.json)) | c0918fb | `python -m planspiel.validation --reps 5000 --bootstrap 2000` | 30 seeds per repetition, 5,000 repetitions | not recorded |
| ADEMP 1 - binary outcomes, intervals ([report](ademp-final-9454736.md)) | 9454736 | `python -m planspiel.validation --ademp --phase final --reps 5000 --bootstrap 2000` | 48 x 3 methods + 6 negative controls, x 5,000 | 2,067 s (6) |
| ADEMP 2A - informative missingness ([report](ademp2a-final-274137f.md)) | 274137f | `python -m planspiel.validation --ademp2a --phase final2a` | 104 x 2 estimands x 5,000 | 5,317 s (6) |
| ADEMP 2B - continuous and count outcomes ([report](ademp2b-final-5968213.md)) | 5968213 | `python -m planspiel.validation --ademp2b --phase final2b` | 165 x 3 methods + the negative control, x 5,000 | 4,510 s (7) |
| ADEMP 2C - studentized and wild bootstrap ([report](ademp2c-final-5968213.md)) | 5968213 | `python -m planspiel.validation --ademp2c --phase final2c` | 64 x 4 methods x 5,000 | 5,311 s of computing (7) |
| ADEMP 2D - multiplicity ([report](ademp2d-final-5968213.md)) | 5968213 + uncommitted changes, see below | `python -m planspiel.validation --ademp2d --phase final2d` | 32 x 2 methods x 5,000 | 1,994 s (7) |
| ADEMP 3 - action-level intervention effects ([report](ademp3-final-c330239.md)) | c330239 | `python -m planspiel.validation3 --phase final` | 51 x 5,000 | 325 s (6) |

Pilots: the same commands with `--phase pilot` (`pilot2a` ... `pilot2d`) and `--reps 500`; their
reports are archived next to the finals.

**Run again for 0.5.5** (the basis of the tested conditions; Python 3.12.7, NumPy 2.5.5, SciPy 1.18.1, 6 workers,
the commands above with `--reps 5000 --bootstrap 2000 --workers 6`):

| Study | Commit | Report | Time |
|---|---|---|---|
| ADEMP 1 | 7fbd15a | [report](ademp-final-7fbd15a.md) | 339 s |
| ADEMP 2A | 5ce30b6 | [report](ademp2a-final-5ce30b6.md) | 770 s |
| ADEMP 2B | 5ce30b6 | [report](ademp2b-final-5ce30b6.md) | 911 s |
| ADEMP 2C | 5ce30b6 | [report](ademp2c-final-5ce30b6.md) | 7,861 s |
| ADEMP 2D | 5ce30b6 | [report](ademp2d-final-5ce30b6.md) | 432 s |
| ADEMP 3 | 5ce30b6 | [report](ademp3-final-5ce30b6.md) | 504 s |

<a id="development-commits"></a>
**Development commits.** 7fbd15a and 5ce30b6 are commits of the development of 0.5.5 that are not in the public
repository, so `git checkout` cannot find them, and their exact package source is not published. They stay in the
file names and the raw results because they identify what ran. The commits `c56d63b` and `52209e9` (the Linux x86-64
runs in [README.md](README.md)), `064eecd` and `a28fa22` (the evidence texts of
`planspiel/tested_environments.json`) are not public either. For the studies, without the two commits:

- **What ran:** all six results record one and the same package source digest,
  `sha256:01457f3d034d416eee1375553816f77afdb0cf9936c45f366455ce0a5136aa21` (`engine.source_digest`).
- **What the release holds:** the two study modules, byte for byte, and every definition of `planspiel/stats.py`
  they use, unchanged ([validation-functions.md](validation-functions.md)). `python -m pytest
  tests/test_validation_functions.py` checks both. The rest of the package has changed since, so the source digest
  of the release is another one.
- **Rerunning:** run the commands above from the tag `v0.5.5`, with the options and the versions of Python, NumPy and
  SciPy given above the table. This runs the same study code, but it is a new run of the release, not a rerun of the
  recorded commit. No such run is recorded here; compare its numbers with the archived ones and report a difference.

**ADEMP 2D records `dirty: true`**: it ran with an uncommitted change on top of 5968213 - documentation
only (the validation README). Its package source digest equals that of ADEMP 2B and 2C, which ran on the
clean 5968213, so the calculation's code is 5968213; check it with the digest as above.

The [tested operating conditions](conditions.md) the reports use are derived from the six final
results: `python -m planspiel.conditions --write` regenerates the table, and
`tests/test_conditions.py` checks that the shipped table equals a fresh derivation.

### Computational reproducibility and execution integrity

Inspect the check table in `checks.json`. E1 checks playback of the original worlds and E6
checks the Gleitzeit runs against their seals. E2 and E3 cover branch comparisons and isolation
when applicable. For example, a run without branches has no branch comparisons to verify.
A check marked `not applicable` or `not executed` supplies no passing cases. To see the tamper
detection: with a running `gleitzeit serve`, `python tests/live/check_evidence.py` changes a sealed
record behind an intact history and expects verification to reject it.

## The installed package

`ci/installed-check.sh pinned|latest <version> [--live]` installs a published release in a fresh
environment and runs that release's own tests against it - `pinned` with the dependency versions it
was released with (`ci/constraints/<version>.txt`). CI runs it weekly and on every release. It needs a
package index (or a mirror via `PIP_INDEX_URL`); nothing else on this page does.
The release's tests come from its tag (`git archive`: the tests, docs, experiments and `pyproject.toml`, the
script too where the tag has it, never `src/`). With `PLANSPIEL_INSTALLED_CHECK=1`, which the script sets, the tests that read the package's
files read the installed distribution. The analysis payload's separate interpreter confirms that it imported that
distribution (`tests/reference/tree_under_test.py`, `tests/reference/build_check.py`).
