# Experiment causal-reference

Engine None (dirty: False), Gleitzeit 0.5.6 .
Scenario analytical causal reference (MATHEMATICAL TEST - artificial parameters) 0.1.0-reference (planspiel.scenarios.causal_reference).
150 original worlds (150 complete), 350 Gleitzeit runs, 1341.9 s.

| Check | status | n | passed | 95 % CI |
|---|---|---|---|---|
| runs completed (world ended, every Gleitzeit run succeeded) | passed | 350 | 350 | [0.9891, 1.0] |
| E1 exact playback | passed | 350 | 350 | [0.9891, 1.0] |
| E2 replay branch = fresh full run (same final state; deterministic agents) | passed | 100 | 100 | [0.963, 1.0] |
| E2 same policy converges (branch = original; deterministic agents) | passed | 50 | 50 | [0.9286, 1.0] |
| E2 the branch shares decisions 1..k with the original | passed | 100 | 100 | [0.963, 1.0] |
| E2 Gleitzeit reused exactly the original's decisions 1..k | passed | 100 | 100 | [0.963, 1.0] |
| E3 original untouched by its branches | passed | 50 | 50 | [0.9286, 1.0] |
| E5 scenario invariants | passed | 350 | 350 | [0.9891, 1.0] |
| E7 scenario oracle (every complete world against its closed form) | passed | 350 | 350 | [0.9891, 1.0] |
| E6 every run verified by Gleitzeit (history against its seal) | passed | 350 | 350 | [0.9891, 1.0] |

Contention: 0 allocations of a shared resource with competing patients.

Outcomes per agent (original worlds, every patient) - synthetic, no clinical evidence.
Estimand: the mean (a rate: the share) over patients - patient-weighted - among patients with a
value (n of all patients; a time never reached is missing, not zero). 95 % interval: bootstrap
over seeds (the patients of one seed share a world); 'seeds': the seeds contributing a value;
'-' with fewer than two; marked (few seeds) below 10 - too few for robust inference.

| Agent | Measure | Safety | Better | n | seeds | Value |
|---|---|---|---|---|---|---|
| treat_none | adverse | yes | lower | 500/500 | 50 | 148/500 = 0.296 [0.25, 0.342] |
| treat_none | high_risk |  |  | 500/500 | 50 | 233/500 = 0.466 [0.428, 0.504] |
| treat_none | treated |  |  | 500/500 | 50 | 0/500 = 0.0 [0.0, 0.0] |
| treat_high | adverse | yes | lower | 500/500 | 50 | 102/500 = 0.204 [0.168, 0.24] |
| treat_high | high_risk |  |  | 500/500 | 50 | 233/500 = 0.466 [0.428, 0.504] |
| treat_high | treated |  |  | 500/500 | 50 | 233/500 = 0.466 [0.428, 0.504] |
| treat_all | adverse | yes | lower | 500/500 | 50 | 77/500 = 0.154 [0.12, 0.188] |
| treat_all | high_risk |  |  | 500/500 | 50 | 233/500 = 0.466 [0.428, 0.504] |
| treat_all | treated |  |  | 500/500 | 50 | 500/500 = 1.0 [1.0, 1.0] |

Primary outcome, fixed before the run: adverse (analysis digest f965092f1ffd). Paired per patient, agent minus reference; estimand patient_weighted.

| Comparison | Measure | Safety | Better | n | Difference | 95 % CI (seeds) | Favours | |
|---|---|---|---|---|---|---|---|---|
| treat_all - treat_none | adverse | yes | lower | 500/500 | -0.142 | [-0.18, -0.108] | treat_all |  |
| treat_high - treat_none | adverse | yes | lower | 500/500 | -0.092 | [-0.122, -0.064] | treat_high |  |

Primary outcome per world configuration:

| Comparison | Measure | Safety | Better | n | Difference | 95 % CI (seeds) | Favours | |
|---|---|---|---|---|---|---|---|---|
| treat_all - treat_none | noise=keyed, patients=10 | yes | lower | 500/500 | -0.142 | [-0.18, -0.108] | treat_all |  |
| treat_high - treat_none | noise=keyed, patients=10 | yes | lower | 500/500 | -0.092 | [-0.122, -0.064] | treat_high |  |

Exploratory comparisons (not fixed in advance, no correction for multiple comparisons):

| Comparison | Measure | Safety | Better | n | Difference | 95 % CI (seeds) | Favours | |
|---|---|---|---|---|---|---|---|---|
| treat_all - treat_none | treated |  |  | 500/500 | +1.0 | [1.0, 1.0] |  | degenerate interval (every resample equal) - not demonstrated certainty |
| treat_high - treat_none | treated |  |  | 500/500 | +0.466 | [0.428, 0.504] |  |  |

Wall times are measured under load (runs share the workers) - the ratios of decision moments
and agent calls are the robust measure. Complete pairs only; 'k': the decision moment a
requested depth landed on (clipped to the original's first run). Recorded bytes: the
simulation's serialized records and states - not Gleitzeit's storage.

| Depth | k | n | full rerun: moments / agent calls / s | replay branch: moments run / agent calls / s | branch / full: moments, agent calls, s | playback: s |
|---|---|---|---|---|---|---|
| 0.5 | [5] | 100 | 10.0 / 10.0 / 36.3961 | 2.5 / 2.5 / 19.3054 | 0.25, 0.25, 0.5335 | 0.002 |

350 Gleitzeit runs - each verified by Gleitzeit (history against its seal); Gleitzeit archives and exports them (PROV / RO-Crate).
