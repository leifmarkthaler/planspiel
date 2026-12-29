# ADEMP 3, rerun for 0.5.5 - note to `ademp3-final-5ce30b6.md`

The benchmark of [ademp3.md](ademp3.md) (action-level intervention effects) run again with the code of 0.5.5
(commit 5ce30b6, Python 3.12.7, NumPy 2.5.5, SciPy 1.18.1, 5,000 repetitions, 2,000 resamples, namespace
`final3`). The earlier run is [ademp3-final-c330239.md](ademp3-final-c330239.md). The module resamples with its
own code, which did not change.

- **Decision:** the same choice for every estimand, the negative control detected, the structural zeros exact.
- Coverage and rejection rates are identical to the earlier run in every row; no adequacy flag changed. Estimates
  and widths agree to 1e-13.
- As in the earlier run, the bias exceeds four Monte Carlo standard errors in 12 rows at ten seeds (for example
  `I-unequal-S10`, `M-d0.5-informative-S10`); settings with ten seeds are reported and not decided on.
- The table of tested conditions (`conditions.md`) is regenerated once, after all validation studies have been
  run again.
