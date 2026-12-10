# Changelog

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
