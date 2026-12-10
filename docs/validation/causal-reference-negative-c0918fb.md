# Experiment causal-reference-negative

Engine None (dirty: False), Gleitzeit 0.5.6 .
Scenario analytical causal reference (MATHEMATICAL TEST - artificial parameters) 0.1.0-reference (planspiel.scenarios.causal_reference).
20 original worlds (20 complete), 20 Gleitzeit runs, 89.1 s.

| Check | status | n | passed | 95 % CI |
|---|---|---|---|---|
| runs completed (world ended, every Gleitzeit run succeeded) | passed | 20 | 20 | [0.8389, 1.0] |
| E1 exact playback | passed | 20 | 20 | [0.8389, 1.0] |
| E5 scenario invariants | passed | 20 | 20 | [0.8389, 1.0] |
| E7 scenario oracle (every complete world against its closed form) | failed | 20 | 0 | [0.0, 0.1611] |
| E6 every run verified by Gleitzeit (history against its seal) | passed | 20 | 20 | [0.8389, 1.0] |

Contention: 0 allocations of a shared resource with competing patients.

Outcomes per agent (original worlds, every patient) - synthetic, no clinical evidence.
Estimand: the mean (a rate: the share) over patients - patient-weighted - among patients with a
value (n of all patients; a time never reached is missing, not zero). 95 % interval: bootstrap
over seeds (the patients of one seed share a world); 'seeds': the seeds contributing a value;
'-' with fewer than two; marked (few seeds) below 10 - too few for robust inference.

| Agent | Measure | Safety | Better | n | seeds | Value |
|---|---|---|---|---|---|---|
| treat_none | adverse | yes | lower | 100/100 | 10 | 36/100 = 0.36 [0.23, 0.52] |
| treat_none | high_risk |  |  | 100/100 | 10 | 56/100 = 0.56 [0.4, 0.7] |
| treat_none | treated |  |  | 100/100 | 10 | 0/100 = 0.0 [0.0, 0.0] |
| treat_all | adverse | yes | lower | 100/100 | 10 | 15/100 = 0.15 [0.08, 0.22] |
| treat_all | high_risk |  |  | 100/100 | 10 | 54/100 = 0.54 [0.45, 0.63] |
| treat_all | treated |  |  | 100/100 | 10 | 100/100 = 1.0 [1.0, 1.0] |

Exploratory comparisons (not fixed in advance, no correction for multiple comparisons):

| Comparison | Measure | Safety | Better | n | Difference | 95 % CI (seeds) | Favours | |
|---|---|---|---|---|---|---|---|---|
| treat_all - treat_none | adverse | yes | lower | 100/100 | -0.21 | [-0.33, -0.09] | treat_all |  |
| treat_all - treat_none | treated |  |  | 100/100 | +1.0 | [1.0, 1.0] |  | degenerate interval (every resample equal) - not demonstrated certainty |

Wall times are measured under load (runs share the workers) - the ratios of decision moments
and agent calls are the robust measure. Complete pairs only; 'k': the decision moment a
requested depth landed on (clipped to the original's first run). Recorded bytes: the
simulation's serialized records and states - not Gleitzeit's storage.

| Depth | k | n | full rerun: moments / agent calls / s | replay branch: moments run / agent calls / s | branch / full: moments, agent calls, s | playback: s |
|---|---|---|---|---|---|---|

20 Gleitzeit runs - each verified by Gleitzeit (history against its seal); Gleitzeit archives and exports them (PROV / RO-Crate).
- FAIL E7 scenario oracle (every complete world against its closed form): s0-p10-nsequential-treat_none: p01: simulated {'high_risk': True, 'adverse': True, 'treated': False}, structural model {'high_risk': False, 'treated': False, 'adverse': False} (+5 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s1-p10-nsequential-treat_all: p02: simulated {'high_risk': True, 'adverse': False, 'treated': True}, structural model {'high_risk': False, 'treated': True, 'adverse': True} (+6 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s1-p10-nsequential-treat_none: p04: simulated {'high_risk': False, 'adverse': False, 'treated': False}, structural model {'high_risk': True, 'treated': False, 'adverse': True} (+6 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s2-p10-nsequential-treat_none: p01: simulated {'high_risk': True, 'adverse': True, 'treated': False}, structural model {'high_risk': False, 'treated': False, 'adverse': True} (+6 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s0-p10-nsequential-treat_all: p01: simulated {'high_risk': True, 'adverse': False, 'treated': True}, structural model {'high_risk': False, 'treated': True, 'adverse': False} (+5 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s3-p10-nsequential-treat_all: p02: simulated {'high_risk': True, 'adverse': True, 'treated': True}, structural model {'high_risk': True, 'treated': True, 'adverse': False} (+7 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s3-p10-nsequential-treat_none: p01: simulated {'high_risk': True, 'adverse': True, 'treated': False}, structural model {'high_risk': True, 'treated': False, 'adverse': False} (+8 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s2-p10-nsequential-treat_all: p01: simulated {'high_risk': True, 'adverse': True, 'treated': True}, structural model {'high_risk': False, 'treated': True, 'adverse': True} (+7 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s7-p10-nsequential-treat_none: p01: simulated {'high_risk': False, 'adverse': False, 'treated': False}, structural model {'high_risk': True, 'treated': False, 'adverse': False} (+4 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s6-p10-nsequential-treat_none: p03: simulated {'high_risk': True, 'adverse': True, 'treated': False}, structural model {'high_risk': False, 'treated': False, 'adverse': False} (+5 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s7-p10-nsequential-treat_all: p01: simulated {'high_risk': False, 'adverse': False, 'treated': True}, structural model {'high_risk': True, 'treated': True, 'adverse': False} (+6 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s4-p10-nsequential-treat_all: p01: simulated {'high_risk': True, 'adverse': False, 'treated': True}, structural model {'high_risk': True, 'treated': True, 'adverse': True} (+7 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s6-p10-nsequential-treat_all: p02: simulated {'high_risk': True, 'adverse': True, 'treated': True}, structural model {'high_risk': False, 'treated': True, 'adverse': False} (+4 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s5-p10-nsequential-treat_all: p02: simulated {'high_risk': True, 'adverse': False, 'treated': True}, structural model {'high_risk': True, 'treated': True, 'adverse': True} (+4 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s5-p10-nsequential-treat_none: p02: simulated {'high_risk': False, 'adverse': False, 'treated': False}, structural model {'high_risk': True, 'treated': False, 'adverse': True} (+3 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s4-p10-nsequential-treat_none: p01: simulated {'high_risk': True, 'adverse': False, 'treated': False}, structural model {'high_risk': True, 'treated': False, 'adverse': True} (+8 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s9-p10-nsequential-treat_none: p01: simulated {'high_risk': False, 'adverse': False, 'treated': False}, structural model {'high_risk': True, 'treated': False, 'adverse': False} (+7 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s8-p10-nsequential-treat_all: p02: simulated {'high_risk': True, 'adverse': False, 'treated': True}, structural model {'high_risk': True, 'treated': True, 'adverse': True} (+6 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s8-p10-nsequential-treat_none: p02: simulated {'high_risk': False, 'adverse': False, 'treated': False}, structural model {'high_risk': True, 'treated': False, 'adverse': True} (+4 more)
- FAIL E7 scenario oracle (every complete world against its closed form): s9-p10-nsequential-treat_all: p01: simulated {'high_risk': False, 'adverse': False, 'treated': True}, structural model {'high_risk': True, 'treated': True, 'adverse': False} (+3 more)
