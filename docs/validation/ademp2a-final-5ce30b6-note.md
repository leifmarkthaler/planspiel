# ADEMP 2 module A, rerun for 0.5.5 - note to `ademp2a-final-5ce30b6.md`

Module A of [ademp2.md](ademp2.md) (informative missingness) run again with the code of 0.5.5 (commit 5ce30b6,
Python 3.12.7, NumPy 2.5.5, SciPy 1.18.1, 5,000 repetitions, 2,000 resamples, namespace `final2a`). The earlier
run is [ademp2a-final-274137f.md](ademp2a-final-274137f.md). The namespace reproduces the same generated data;
the percentile interval is now computed through `scipy.stats.bootstrap`.

- **Verdict:** "bounds contained the sample estimand wherever available", as in the earlier run; no
  sample-containment defect. The mechanisms with a bias warning and with a false-superiority warning are the same.
- **Estimates** agree with the earlier run to 1e-15; coverage differs by at most 0.0046.
- **Baseline false superiority** (limit 0.0592): two settings exceed it, three in the earlier run.
  `A-unequal-null-S100-none` (seed-weighted) was 0.0608 and is now at or below the limit.
- **Two false-superiority flags changed** from not flagged to flagged, both seed-weighted at 100 seeds with
  unequal clusters: `A-unequal-null-S100-subject_mar-q0.3` (share of intervals excluding zero 0.0728, now 0.0734)
  and `A-unequal-null-S100-cluster_mcar-q0.3` (0.0726, now 0.0712). The flag compares a mechanism with its
  baseline setting, so the second changes through the baseline's value, not its own.
- The table of tested conditions (`conditions.md`) is regenerated once, after all validation studies have been
  run again.
