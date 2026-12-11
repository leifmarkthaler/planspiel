# Planspiel documentation

New here? Start with the [quickstart in the main README](../README.md#quickstart),
then [Two ways to write a scenario](scenarios.md).

## Writing scenarios

| Page | What it covers |
|---|---|
| [Two ways to write a scenario](scenarios.md) | Worlds written declaratively (`planspiel.model`) and procedurally, side by side; the model's elements, triggers, expressions and guarantees |
| [Writing a scenario](tutorial-scenarios.md) | The full tutorial: the rules every scenario lives by, randomness, actions, resources, checks, calibration, temporal integrity, running in Gleitzeit, inspecting results |
| [Random streams](random-streams.md) | Which disturbances each packaged scenario keeps aligned across policies - and which it does not |

## Running and reference

| Page | What it covers |
|---|---|
| [Command line](cli.md) | Every command and option: checks, experiments, datasets, validation, reports |
| [Changelog](../CHANGELOG.md) | What changed, release by release |

## Statistics and validation

| Page | What it covers |
|---|---|
| [Statistical foundations](statistical-foundations.md) | Paired comparisons, estimands, cluster-aware inference, sample size, and the limits of what a simulation shows |
| [Tested operating conditions](validation/conditions.md) | One table: per comparison, outcome, world sizes, estimand and method - from how many seeds it was found adequate, and where not |
| [Validation](validation/README.md) | The Monte Carlo benchmarks (ADEMP) of the statistics, the causal reference through Gleitzeit and its independent SimPy implementation - results, and the conditions they validate |
| [ADEMP protocol](validation/ademp.md) and [ADEMP 2](validation/ademp2.md) | The benchmark protocols, fixed before their runs |
| [Causal reference specification](validation/causal-reference-spec.md) | The analytical model the independent implementation is built from |
| [Interference reference specification](validation/causal-reference-shared-spec.md) | Pairs sharing a treatment slot: direct and spillover effects in closed form |
| [Report examples](validation/examples/) | A benchmark result rendered as a standard and an educational report |

## Images

[`images/`](images/) holds the logo and the timeline figure of the main README;
`make_spondylodiscitis_timeline.py` regenerates the figure from the scenario.
