# ADEMP 2 module B, rerun for 0.5.5 - note to `ademp2b-final-5ce30b6.md`

Module B of [ademp2.md](ademp2.md) (continuous and count outcomes) run again with the code of 0.5.5 (commit
5ce30b6, Python 3.12.7, NumPy 2.5.5, SciPy 1.18.1, 5,000 repetitions, 2,000 resamples, namespace `final2b`). The
earlier run is [ademp2b-final-5968213.md](ademp2b-final-5968213.md). The namespace reproduces the same generated
data; the percentile and BCa intervals are now computed through `scipy.stats.bootstrap`.

- **Verdict:** continuous, count and rare count outcomes each "validated from S = 100", as in the earlier run;
  the negative control is detected. For continuous and for count outcomes "t qualifies to replace the percentile
  interval", as before.
- **Estimates** agree with the earlier run to 1e-14; coverage differs by at most 0.0042. The threshold is 0.9308.
- **Six rows changed adequacy,** all at 30 seeds and all within 0.004 of the threshold:

  | Setting | Method | Earlier | Now |
  |---|---|---|---|
  | `B-cont-skewed-unequal-null-S30-pati` | percentile | 0.9306, not adequate | 0.9314, adequate |
  | `B-cont-skewed-unequal-null-S30-seed` | percentile | 0.9344, adequate | 0.9302, not adequate |
  | `B-cont-normal-equal-null-S30-pati` | BCa | 0.9306, not adequate | 0.9308, adequate |
  | `B-cont-normal-equal-shift-S30-rho0.05` | BCa | 0.9304, not adequate | 0.9322, adequate |
  | `B-cont-normal-equal-shift-S30-rho0.70` | BCa | 0.9322, adequate | 0.9298, not adequate |
  | `B-cont-normal-equal-shift-S30-var0.4` | BCa | 0.9304, not adequate | 0.9334, adequate |

  The number of settings where the percentile is inadequate is 84 in both runs; one continuous setting at 30
  seeds left the list and one entered it.
- Type I error outside the band in 100 rows, 101 in the earlier run.
- The table of tested conditions (`conditions.md`) is regenerated once, after all validation studies have been
  run again.
