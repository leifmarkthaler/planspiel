# ADEMP 1, rerun for 0.5.5 - note to `ademp-final-7fbd15a.md`

The benchmark of [ademp.md](ademp.md) run again with the code of 0.5.5 (commit 7fbd15a, Python 3.12.7, NumPy 2.5.5,
SciPy 1.18.1, 5,000 repetitions, 2,000 resamples, namespace `final`). The earlier run is
[ademp-final-9454736.md](ademp-final-9454736.md). The namespace reproduces the same generated data; the percentile
and BCa intervals are now computed through `scipy.stats.bootstrap`.

- **Decision:** the percentile interval stays the default, as in the earlier run. The threshold (0.9308) and the
  five settings where the percentile is inadequate at 30 seeds or more are the same.
- **Coverage against the earlier run:** identical for the t interval in all 48 settings; at most 0.003 different
  for the percentile and BCa intervals. Two BCa rows at 30 seeds change from not adequate to adequate within
  0.002 of the threshold (`S30-fixed-none-common-mixed`, `S30-fixed-strong-common-mixed`).
- **A known small-sample bias at ten seeds with unequal clusters.** In `S10-unequal-rr0.5-patient_weighted` the
  estimate's bias is -0.0021 with a Monte Carlo standard error of 0.00048, 4.4 standard errors. The earlier run
  has the same numbers. At 30 seeds the bias is 2.2 standard errors and at 100 seeds 0.1. Its cause was not
  examined. Settings with ten seeds are reported and not used for the decision.
- The table of tested conditions (`conditions.md`) is not regenerated from this run alone; it is regenerated
  once, after all validation studies have been run again.
