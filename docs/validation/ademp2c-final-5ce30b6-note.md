# ADEMP 2 module C, rerun for 0.5.5 - note to `ademp2c-final-5ce30b6.md`

Module C of [ademp2.md](ademp2.md) (alternative intervals) run again with the code of 0.5.5 (commit 5ce30b6,
Python 3.12.7, NumPy 2.5.5, SciPy 1.18.1, 5,000 repetitions, 2,000 resamples, namespace `final2c`). The earlier
run is [ademp2c-final-5968213.md](ademp2c-final-5968213.md). The namespace reproduces the same generated data;
the percentile interval is now computed through `scipy.stats.bootstrap`, the alternatives by the module's own
code as before.

- **Verdict:** as in the earlier run. Binary: no alternative qualifies and the percentile interval stays.
  Continuous: studentized, wild Rademacher and wild Webb would qualify. Count: wild Rademacher and wild Webb
  would qualify. Both are proposals; no default changes.
- **Estimates** agree with the earlier run to 1e-14; coverage differs by at most 0.003; the failed repetitions
  are the same in every row. The threshold is 0.9308.
- **Three percentile rows changed adequacy,** all at 30 seeds and within 0.002 of the threshold:

  | Setting | Earlier | Now |
  |---|---|---|
  | `C-cont-skewed-unequal-null-S30-seed` | 0.9304, not adequate | 0.9320, adequate |
  | `C-count-rare-equal-null-S30` | 0.9326, adequate | 0.9306, not adequate |
  | `C-count-rare-equal-shift-S30` | 0.9320, adequate | 0.9306, not adequate |

  So the percentile is inadequate at 30 seeds or more in 7 continuous settings (8 before) and in 7 count
  settings (5 before); in each the wild intervals are adequate where the percentile is not.
- **Run time:** 7,861 s on six workers, under the protocol's contingency of four hours; the run was made in one
  piece.
- The table of tested conditions (`conditions.md`) is regenerated once, after all validation studies have been
  run again.
