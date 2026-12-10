# ADEMP design - the extended statistics benchmark (planned, not run)

Aims, data-generating mechanisms, estimands, methods, performance measures (Morris, White and
Crowther 2019), fixed before the benchmark is extended or run. The current benchmark
(`planspiel.validation`, results in [README.md](README.md)) is its first, smaller instance.

## Aims

1. Bias and calibration of the paired estimator and its intervals as the number of independent
   seeds, cluster heterogeneity, intra-seed correlation and event rates vary.
2. Whether an alternative interval improves on the percentile bootstrap - in particular for
   seed-weighted estimands with unequal clusters (92.2 % at 30 seeds) and for few seeds.
3. Whether the negative controls stay detectable across the grid.

## Data-generating mechanisms

Paired binary outcomes with a shared disturbance per patient (the causal reference's structure:
`Y(a) = 1[U < p(a)]`), generated directly (no worlds, no kernel). Factors:

| Factor | Levels |
|---|---|
| seeds S | 10, 30, 100 |
| patients per seed | fixed 10; unequal (2 or 18, equally likely, the effect differing by size) |
| between-seed variation of risk | none; strong (seed risk 0.10 or 0.50) |
| untreated risk | common (0.30 mean); rare (0.02) |
| effect | null (treated = untreated); relative risk 0.5 |

Fixed-size settings: 2 x 2 x 2 = 8 per S; unequal settings: 2 estimands x 2 effects = 4 per S;
36 settings in all. Plus the two negative controls (patient-level resampling under strong
between-seed variation; seed-weighted estimate against the patient-weighted truth) at each S.

## Estimands

Patient-weighted and seed-weighted risk difference (stats.py), each against its own true value,
derived in closed form per setting (listed with the results). Both reported only where they differ
(unequal clusters).

## Methods

| Method | What | Status |
|---|---|---|
| percentile cluster bootstrap | the current method (type 7 quantiles) | built |
| BCa cluster bootstrap | bias-corrected and accelerated; acceleration from the seed jackknife | to build |
| cluster-robust t | the estimate +- t(S-1) x SE from the seeds' linearised contributions (no resampling) | to build |
| patient-level percentile | negative control - ignores the clustering | built |

Every method sees the same generated data per repetition; bootstrap and data RNGs in separate
namespaces (`<setting>|data|<rep>`, bootstrap seed = rep); pilot (500 repetitions, namespace
`pilot`) and final (5,000, namespace `final`) use disjoint data.

## Performance measures

Per setting and method: bias, empirical SE, mean estimated SE (where the method has one), RMSE,
coverage, mean interval width, rejection rate (type I error under the null, power under the
effect), degenerate intervals, failures - each with its Monte Carlo SE (coverage at 5,000
repetitions: about 0.003).

## Decisions fixed now

- **Adequate** in a setting: coverage >= 0.95 - 3 MCSE - 0.01 (the allowance halved from the current
  0.02 - the extension tests whether a method needs it).
- **Change of the default interval**: only if an alternative is adequate in at least two thirds of
  the settings with S >= 30 where the percentile is not, and is nowhere more than 1 point of coverage
  worse; ties broken by width. Otherwise the percentile stays and its limits are documented.
- Settings with S = 10 are reported, not used for the decision (too few seeds for any of the
  methods to be relied on - the result is the evidence for the "few seeds" flag).
- Every setting is reported - none dropped after the run.

## Cost

Measured: the current benchmark (8 settings at S = 30, 5,000 x 2,000) runs in 147 s on 8 cores;
bootstrap work grows with S. Estimate for 36 settings + controls, percentile and BCa with 2,000
resamples, the t-interval without resampling: about 30-45 minutes on 8 cores, local (pure
statistics, no worlds - see the validation layers in README.md).
