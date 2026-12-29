# ADEMP 2 module D, rerun for 0.5.5 - note to `ademp2d-final-5ce30b6.md`

Module D of [ademp2.md](ademp2.md) (three agents, multiplicity) run again with the code of 0.5.5 (commit 5ce30b6,
Python 3.12.7, NumPy 2.5.5, SciPy 1.18.1, 5,000 repetitions, 2,000 resamples, namespace `final2d`). The earlier
run is [ademp2d-final-5968213.md](ademp2d-final-5968213.md). The namespace reproduces the same generated data;
the percentile interval is now computed through `scipy.stats.bootstrap`.

- **Verdict:** "Bonferroni above the limit in 13 settings - a remedy to propose", as in the earlier run, in the
  same 13 settings; simultaneous coverage below the threshold in the same 13 settings; the negative control is
  detected.
- No setting's family-wise or simultaneous-coverage flag changed. Family-wise error rates differ from the earlier
  run by at most 0.0048, simultaneous coverage by at most 0.0054.
- The table of tested conditions (`conditions.md`) is regenerated once, after all validation studies have been
  run again.
