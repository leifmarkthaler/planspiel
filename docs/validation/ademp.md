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

## Amendment 1 - 2026-12-10, before the final run

Recorded after the external review of bb425dd and after a pilot under the protocol above (c2e74ce,
500 repetitions - method development only; not used for the decision). The final run follows this
amended protocol.

1. **The null was misstated above.** "treated = untreated" with a shared U makes every paired
   difference 0 - no test of type I error. Implemented since c2e74ce and now the protocol: a
   **discordant null** - per patient the treated risk is 1.5 x or 0.5 x the untreated risk, equally
   likely: equal marginal risks, P(Y0=1, Y1=0) = P(Y0=0, Y1=1) > 0 (benefit and harm cancel).
2. **A heterogeneous effect** is added (fixed-size settings): treated risk 0.25 x or 1.25 x the
   untreated risk, equally likely - benefit and harm, mean relative risk 0.75. The effect factor
   is now null / rr0.5 / mixed: 12 fixed-size settings per S, 48 settings in all.
3. **Numerical definitions** (truths derived before the run):

   | Setting | Untreated risk per seed | Treated risk per patient | True risk difference |
   |---|---|---|---|
   | common, none | 0.30 | null: 0.45 or 0.15; rr0.5: 0.15; mixed: 0.075 or 0.375 | 0; -0.15; -0.075 |
   | common, strong | 0.10 or 0.50 (equally likely) | as above, per seed's risk | 0; -0.15; -0.075 |
   | rare, none | 0.02 | null: 0.03 or 0.01; rr0.5: 0.01; mixed: 0.005 or 0.025 | 0; -0.01; -0.005 |
   | rare, strong | 0.005 or 0.035 | as above | 0; -0.01; -0.005 |
   | unequal | 2 patients at 0.40 or 18 at 0.20 (equally likely) | null as above; rr0.5 halved | 0; patient-weighted -0.11, seed-weighted -0.15 |

4. **Informative missingness is deferred** to a separate benchmark: outcome-dependent world failure,
   complete-case bias and the coverage of the worst/best-case bounds need their own design. Not part
   of this run; no claim about missing data is made from it.
5. **Reporting:** coverage both conditional (among repetitions with an interval) and unconditional
   (a repetition without an interval counts as not covering). Degenerate = every bootstrap resample
   equal (percentile, BCa) or SE 0 (t); zero-width = equal bounds - reported separately. BCa: a
   degenerate distribution gives the zero-width interval at its value; an undefined acceleration
   (jackknife without spread) is set to 0.
6. The decision rule is unchanged; it uses conditional coverage, with unconditional coverage and
   failures reported beside it.

General statistical validity is not claimed from these data-generating mechanisms - they cover the
designs Planspiel's experiments produce (paired, clustered, binary), nothing more.

## Note - 2026-12-26, the rerun for 0.5.5 (written after the rerun's final run)

The benchmark was run again with the code of 0.5.5: pilot and final run on 26 December 2026, results in
[ademp-final-7fbd15a.md](ademp-final-7fbd15a.md) with a [note](ademp-final-7fbd15a-note.md). This note was
written after that final run, not before it; it records what the rerun was run under.

- **What changed in the code:** the percentile and BCa intervals of the product (`stats.percentile_interval`)
  are now computed through `scipy.stats.bootstrap` with a PCG64 generator; the t interval is unchanged.
- **What did not change:** the data-generating mechanisms and their RNG namespaces (the rerun reproduces the
  earlier data), the estimands, the performance measures, the adequacy threshold and the decision rule, all as
  fixed above and in Amendment 1.
- **Standing of the results:** the 0.5.5 results replace the 0.5.4 ones (`ademp-final-9454736`) as the basis of
  the tested conditions ([conditions.md](conditions.md)) once that table is regenerated from all reruns; the
  earlier files stay as the record of 0.5.4.
