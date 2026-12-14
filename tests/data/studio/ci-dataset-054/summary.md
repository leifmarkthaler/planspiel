# Experiment ci-dataset

Engine sha256:79aac3f959197a7d6655caea8153836b1e90817ff97fc6f1ef5ebfee2f7d2eef - commit unknown (no git) (dirty: False), Gleitzeit 0.5.8 . Horizon contract 2.
Scenario analytical causal reference (MATHEMATICAL TEST - artificial parameters) 0.1.0-reference (planspiel.scenarios.causal_reference).
6 original worlds (6 complete), 54 Gleitzeit runs, 64.3 s.

| Check | status | n | passed | 95 % CI |
|---|---|---|---|---|
| runs completed (world ended, every Gleitzeit run succeeded) | passed | 18 | 18 | [0.8241, 1.0] |
| E1 exact playback | passed | 18 | 18 | [0.8241, 1.0] |
| E2 replay branch = fresh full run (same final state; deterministic agents) | passed | 6 | 6 | [0.6097, 1.0] |
| E2 same policy converges (branch = original; deterministic agents) | passed | 3 | 3 | [0.4385, 1.0] |
| E2 the branch shares decisions 1..k with the original | passed | 6 | 6 | [0.6097, 1.0] |
| E2 Gleitzeit reused exactly the original's decisions 1..k | passed | 6 | 6 | [0.6097, 1.0] |
| E3 original untouched by its branches | passed | 3 | 3 | [0.4385, 1.0] |
| E5 scenario invariants | passed | 18 | 18 | [0.8241, 1.0] |
| E7 scenario oracle (every complete world against its closed form) | passed | 18 | 18 | [0.8241, 1.0] |
| E6 every run verified by Gleitzeit (history and evidence against its seals) | passed | 54 | 54 | [0.9336, 1.0] |

Execution environments in the records: 1

Contention: 0 allocations of a shared resource with competing patients.

Outcomes per agent (original worlds, every patient) - synthetic, no clinical evidence.
Estimand: the mean (a rate: the share) over patients - patient-weighted - among patients with a
value (n of all patients; a time never reached is missing, not zero). 95 % interval: bootstrap
over seeds (the patients of one seed share a world); 'seeds': the seeds contributing a value;
'-' with fewer than two; marked (few seeds) below 10 - too few for robust inference.

| Agent | Measure | Safety | Better | n | seeds | Value |
|---|---|---|---|---|---|---|
| treat_none | adverse | yes | lower | 30/30 | 3 (few seeds) | 12/30 = 0.4 [0.1, 0.6] |
| treat_none | high_risk |  |  | 30/30 | 3 (few seeds) | 8/30 = 0.2667 [0.2, 0.3] |
| treat_none | treated |  |  | 30/30 | 3 (few seeds) | 0/30 = 0.0 [0.0, 0.0] |
| treat_all | adverse | yes | lower | 30/30 | 3 (few seeds) | 9/30 = 0.3 [0.0, 0.5] |
| treat_all | high_risk |  |  | 30/30 | 3 (few seeds) | 8/30 = 0.2667 [0.2, 0.3] |
| treat_all | treated |  |  | 30/30 | 3 (few seeds) | 30/30 = 1.0 [1.0, 1.0] |

Statistics - empirically tested operating conditions: docs/validation/conditions.md (derived from the archived ADEMP runs) - each comparison below says whether it lies within them.
- 3 seeds - no comparison was found adequate below 30 seeds in the tests

Exploratory comparisons (not fixed in advance, no correction for multiple comparisons):

| Comparison | Measure | Safety | Better | n | Difference | 95 % CI (seeds) | Favours | |
|---|---|---|---|---|---|---|---|---|
| treat_all - treat_none | adverse | yes | lower | 30/30 | -0.1 | - (estimate only) |  | outside the tested conditions: fewer seeds than ever tested (10); few seeds (3) - weak evidence; direction only: treat_all (descriptive - no inferential conclusion) |
| treat_all - treat_none | treated |  |  | 30/30 | +1.0 | - (estimate only) |  | outside the tested conditions: fewer seeds than ever tested (10); CAUTION: observed event rate 100.0% in arm treat_all (30 of 30); observed event rate 0.0% in arm treat_none (0 of 30) (patient-weighted, 3 usable paired seeds); rarity was not prespecified. Coverage may be inadequate in this regime. The prespecified interval method is unchanged; no directional conclusion is asserted; few seeds (3) - weak evidence; degenerate interval (every resample equal) - not demonstrated certainty |

Counterfactual coupling: established: the scenario's closed-form oracle passed for every complete world (E7) - the same seed is the same population under every condition.

Wall times are measured under load (runs share the workers) - the ratios of decision moments
and agent calls are the robust measure. Complete pairs only; 'k': the decision moment a
requested depth landed on (clipped to the original's first run). Recorded bytes: the
simulation's serialized records and states - not Gleitzeit's storage.

| Depth | k | n | full rerun: moments / agent calls / s | replay branch: moments run / agent calls / s | branch / full: moments, agent calls, s | playback: s |
|---|---|---|---|---|---|---|
| 0.3 | [3] | 6 | 10.0 / 10.0 / 26.2968 | 6.5 / 6.5 / 22.7545 | 0.65, 0.65, 0.8647 | 0.0028 |

54 Gleitzeit runs - each verified by Gleitzeit: its history (graph) and its evidence against its seals (shallow: the records' digests). Gleitzeit archives and exports them (PROV / RO-Crate).

Methodology references:

- [Statistical foundations](https://github.com/leifmarkthaler/planspiel/blob/v0.5.4/docs/statistical-foundations.md) (release 0.5.4's tag - the calculation ran an installed package, identified by its source digest)
- [Validation results and validated conditions](https://github.com/leifmarkthaler/planspiel/blob/v0.5.4/docs/validation/README.md) (release 0.5.4's tag - the calculation ran an installed package, identified by its source digest)
- [Statistical implementation](https://github.com/leifmarkthaler/planspiel/blob/v0.5.4/src/planspiel/stats.py) (release 0.5.4's tag - the calculation ran an installed package, identified by its source digest)

