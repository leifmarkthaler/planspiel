# Planspiel documentation

New here? Start with the [quickstart in the main README](../README.md#quickstart),
then [Two ways to write a scenario](scenarios.md).

## Writing scenarios

| Page | What it covers |
|---|---|
| [Two ways to write a scenario](scenarios.md) | Worlds written declaratively (`planspiel.model`) and procedurally, side by side; the model's elements, triggers, expressions and guarantees |
| [Two small examples](examples.md) | A two-job queue and information at a cost: the decision, the information, the costs, and how to check them by hand |
| [Writing a scenario](tutorial-scenarios.md) | The full tutorial: the rules every scenario lives by, randomness, actions, resources, checks, calibration, temporal integrity, running in Gleitzeit, inspecting results |
| [Random streams](random-streams.md) | Which disturbances each packaged scenario keeps aligned across policies - and which it does not |

## Running and reference

| Page | What it covers |
|---|---|
| [API reference](api.md) | The scenario contract, the declarative model, every field of the experiment file and the analysis, interventions, checks, dataset export - signatures checked against the code |
| [Command line](cli.md) | Every command and option: checks, experiments, datasets, validation, reports |
| [Computational identity](identity.md) | The simulation, analysis and application fingerprints: what decides playback, what a later report may claim, records from before 0.5.3 |
| [Planspiel Studio](studio.md) | The read-only browser view of results: pages, what a world page guarantees, how figures treat intervals |
| [Changelog](../CHANGELOG.md) | What changed, release by release |

## Statistics and validation

| Page | What it covers |
|---|---|
| [Statistical foundations](statistical-foundations.md) | Paired comparisons, estimands, cluster-aware inference, sample size, and the limits of what a simulation shows |
| [Tested operating conditions](validation/conditions.md) | One table: per comparison, outcome, world sizes, estimand and method - from how many seeds it was found adequate, and where not |
| [Validation](validation/README.md) | The Monte Carlo benchmarks (ADEMP) of the statistics, the causal reference through Gleitzeit and its independent SimPy implementation - results, and the conditions they validate |
| [Reproducing the validation](validation/reproduce.md) | Every validation result with its commit, command, expected outcome and cost - and how to check that a checkout is the code a result ran |
| [ADEMP protocol](validation/ademp.md) and [ADEMP 2](validation/ademp2.md) | The benchmark protocols, fixed before their runs |
| [Causal reference specification](validation/causal-reference-spec.md) | The analytical model the independent implementation is built from |
| [Interference reference specification](validation/causal-reference-shared-spec.md) | Pairs sharing a treatment slot: direct and spillover effects in closed form |
| [Report examples](validation/examples/) | A benchmark result rendered as a standard and an educational report |

## Images

[`images/`](images/) holds the logo and the timeline figure of the main README;
`make_illness_x_timeline.py` regenerates the figure from the scenario.

## Developing Planspiel

`pip install -e ".[test]"` and `python -m pytest` - once installed, the suite needs **no network
access** and no running Gleitzeit. A test whose optional package or browser is missing is skipped,
and pytest names the reason (`-rs`). Live experiments need a local Gleitzeit server
(`gleitzeit serve`, with Redis), not the internet.

Optional, and the only check that needs a package index: `ci/installed-check.sh pinned|latest
<version> [--live]` installs the published release in a fresh environment and runs its own tests
against it - CI runs it weekly and on every release. Behind restricted internet, point pip at a
mirror (`PIP_INDEX_URL`) and name the version; nothing in it is required for local development.
