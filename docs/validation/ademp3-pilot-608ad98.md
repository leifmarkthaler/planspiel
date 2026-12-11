# ADEMP 3 - action-level intervention effects - pilot3

Protocol: docs/validation/ademp3.md (revision 3). 500 repetitions, 2000 resamples, 32.3 s. Adequacy threshold 0.9108; null rejection limit 0.0892. Engine 608ad9846a98.

Decision 1 - the interval per estimand (adequate at S = 30 and 100 in every setting):

- I:recipient: percentile (mean width 0.1907)
- I:sys_patient: percentile (mean width 0.0362)
- I:sys_world: descriptive - no method adequate at S = 30 and 100
- I:total: percentile (mean width 0.1907)
- M:branch_weighted: descriptive - no method adequate at S = 30 and 100
- M:seed_weighted: percentile (mean width 0.1047)
- N:recipient: percentile (mean width 0.1893)
- N:sys_patient: percentile (mean width 0.0180)
- N:sys_world: descriptive - no method adequate at S = 30 and 100
- N:total: percentile (mean width 0.1893)
- R:applied_recipient: descriptive - no method adequate at S = 30 and 100
- R:applied_sys_patient: descriptive - no method adequate at S = 30 and 100
- R:applied_sys_world: descriptive - no method adequate at S = 30 and 100
- R:recipient: descriptive - no method adequate at S = 30 and 100
- R:sys_patient: descriptive - no method adequate at S = 30 and 100
- R:sys_world: descriptive - no method adequate at S = 30 and 100
- R:total: descriptive - no method adequate at S = 30 and 100
- S:peer: percentile (mean width 0.1873)
- S:recipient: percentile (mean width 0.1892)
- S:sys_patient: percentile (mean width 0.0252)
- S:sys_world: t (mean width 0.0395)
- S:total: percentile (mean width 0.2702)
- Z:recipient: percentile (mean width 0.2052)
- Z:sys_patient: percentile (mean width 0.0384)
- Z:sys_world: percentile (mean width 0.0561)
- Z:total: percentile (mean width 0.2052)

Decision 4 - negative control (M-d0.8-K8-S100): branch bootstrap coverage 0.8580 - detected; within-seed correlation 0.1096015803663921, variance inflation 1.9020137722897736.
Structural zeros exact in every repetition: True.

| setting | estimand | method | truth | bias (MCSE) | coverage (uncond.) | width | failures | rejection |
|---|---|---|---|---|---|---|---|---|
| I-equal-S10 | recipient | percentile | -0.15 | -0.0010 (0.0052) | 0.7780 | 0.3464 | 0 |  |
| I-equal-S10 | recipient | t | -0.15 | -0.0010 (0.0052) | 0.7880 | 0.4480 | 0 |  |
| I-equal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-equal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-equal-S10 | total | percentile | -0.15 | -0.0010 (0.0052) | 0.7780 | 0.3464 | 0 |  |
| I-equal-S10 | total | t | -0.15 | -0.0010 (0.0052) | 0.7880 | 0.4480 | 0 |  |
| I-equal-S10 | sys_world | percentile | -0.03 | -0.0002 (0.0010) | 0.7780 | 0.0693 | 0 |  |
| I-equal-S10 | sys_world | t | -0.03 | -0.0002 (0.0010) | 0.7880 | 0.0896 | 0 |  |
| I-equal-S10 | sys_patient | percentile | -0.03 | -0.0002 (0.0010) | 0.7780 | 0.0693 | 0 |  |
| I-equal-S10 | sys_patient | t | -0.03 | -0.0002 (0.0010) | 0.7880 | 0.0896 | 0 |  |
| I-equal-S30 | recipient | percentile | -0.15 | -0.0025 (0.0029) | 0.9520 | 0.2429 | 0 |  |
| I-equal-S30 | recipient | t | -0.15 | -0.0025 (0.0029) | 0.9540 | 0.2633 | 0 |  |
| I-equal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-equal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-equal-S30 | total | percentile | -0.15 | -0.0025 (0.0029) | 0.9520 | 0.2429 | 0 |  |
| I-equal-S30 | total | t | -0.15 | -0.0025 (0.0029) | 0.9540 | 0.2633 | 0 |  |
| I-equal-S30 | sys_world | percentile | -0.03 | -0.0005 (0.0006) | 0.9520 | 0.0486 | 0 |  |
| I-equal-S30 | sys_world | t | -0.03 | -0.0005 (0.0006) | 0.9540 | 0.0527 | 0 |  |
| I-equal-S30 | sys_patient | percentile | -0.03 | -0.0005 (0.0006) | 0.9520 | 0.0486 | 0 |  |
| I-equal-S30 | sys_patient | t | -0.03 | -0.0005 (0.0006) | 0.9540 | 0.0527 | 0 |  |
| I-equal-S100 | recipient | percentile | -0.15 | -0.0027 (0.0016) | 0.9560 | 0.1388 | 0 |  |
| I-equal-S100 | recipient | t | -0.15 | -0.0027 (0.0016) | 0.9440 | 0.1421 | 0 |  |
| I-equal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-equal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-equal-S100 | total | percentile | -0.15 | -0.0027 (0.0016) | 0.9560 | 0.1388 | 0 |  |
| I-equal-S100 | total | t | -0.15 | -0.0027 (0.0016) | 0.9440 | 0.1421 | 0 |  |
| I-equal-S100 | sys_world | percentile | -0.03 | -0.0005 (0.0003) | 0.9540 | 0.0278 | 0 |  |
| I-equal-S100 | sys_world | t | -0.03 | -0.0005 (0.0003) | 0.9440 | 0.0284 | 0 |  |
| I-equal-S100 | sys_patient | percentile | -0.03 | -0.0005 (0.0003) | 0.9560 | 0.0278 | 0 |  |
| I-equal-S100 | sys_patient | t | -0.03 | -0.0005 (0.0003) | 0.9440 | 0.0284 | 0 |  |
| I-unequal-S10 | recipient | percentile | -0.15 | +0.0004 (0.0054) | 0.7520 | 0.3360 | 0 |  |
| I-unequal-S10 | recipient | t | -0.15 | +0.0004 (0.0054) | 0.7600 | 0.4358 | 0 |  |
| I-unequal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-unequal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-unequal-S10 | total | percentile | -0.15 | +0.0004 (0.0054) | 0.7520 | 0.3360 | 0 |  |
| I-unequal-S10 | total | t | -0.15 | +0.0004 (0.0054) | 0.7600 | 0.4358 | 0 |  |
| I-unequal-S10 | sys_world | percentile | -0.045 | -0.0002 (0.0019) | 0.6200 | 0.1113 | 0 |  |
| I-unequal-S10 | sys_world | t | -0.045 | -0.0002 (0.0019) | 0.6300 | 0.1486 | 0 |  |
| I-unequal-S10 | sys_patient | percentile | -0.025 | -0.0014 (0.0010) | 0.7520 | 0.0714 | 0 |  |
| I-unequal-S10 | sys_patient | t | -0.025 | -0.0014 (0.0010) | 0.7640 | 0.0820 | 0 |  |
| I-unequal-S30 | recipient | percentile | -0.15 | -0.0031 (0.0029) | 0.9440 | 0.2433 | 0 |  |
| I-unequal-S30 | recipient | t | -0.15 | -0.0031 (0.0029) | 0.9480 | 0.2635 | 0 |  |
| I-unequal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-unequal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-unequal-S30 | total | percentile | -0.15 | -0.0031 (0.0029) | 0.9440 | 0.2433 | 0 |  |
| I-unequal-S30 | total | t | -0.15 | -0.0031 (0.0029) | 0.9480 | 0.2635 | 0 |  |
| I-unequal-S30 | sys_world | percentile | -0.045 | +0.0001 (0.0011) | 0.8760 | 0.0843 | 0 |  |
| I-unequal-S30 | sys_world | t | -0.045 | +0.0001 (0.0011) | 0.8860 | 0.0919 | 0 |  |
| I-unequal-S30 | sys_patient | percentile | -0.025 | -0.0006 (0.0005) | 0.9300 | 0.0441 | 0 |  |
| I-unequal-S30 | sys_patient | t | -0.025 | -0.0006 (0.0005) | 0.9380 | 0.0460 | 0 |  |
| I-unequal-S100 | recipient | percentile | -0.15 | -0.0005 (0.0016) | 0.9660 | 0.1377 | 0 |  |
| I-unequal-S100 | recipient | t | -0.15 | -0.0005 (0.0016) | 0.9420 | 0.1412 | 0 |  |
| I-unequal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-unequal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-unequal-S100 | total | percentile | -0.15 | -0.0005 (0.0016) | 0.9660 | 0.1377 | 0 |  |
| I-unequal-S100 | total | t | -0.15 | -0.0005 (0.0016) | 0.9420 | 0.1412 | 0 |  |
| I-unequal-S100 | sys_world | percentile | -0.045 | -0.0003 (0.0006) | 0.9540 | 0.0509 | 0 |  |
| I-unequal-S100 | sys_world | t | -0.045 | -0.0003 (0.0006) | 0.9380 | 0.0521 | 0 |  |
| I-unequal-S100 | sys_patient | percentile | -0.025 | -0.0001 (0.0003) | 0.9520 | 0.0242 | 0 |  |
| I-unequal-S100 | sys_patient | t | -0.025 | -0.0001 (0.0003) | 0.9400 | 0.0245 | 0 |  |
| S-equal-S10 | recipient | percentile | 0.15 | +0.0060 (0.0051) | 0.8160 | 0.3586 | 0 |  |
| S-equal-S10 | recipient | t | 0.15 | +0.0060 (0.0051) | 0.8280 | 0.4654 | 0 |  |
| S-equal-S10 | peer | percentile | -0.15 | +0.0014 (0.0051) | 0.7660 | 0.3410 | 0 |  |
| S-equal-S10 | peer | t | -0.15 | +0.0014 (0.0051) | 0.7740 | 0.4397 | 0 |  |
| S-equal-S10 | total | percentile | 0 | +0.0074 (0.0076) | 0.9560 | 0.5584 | 0 | 0.044 |
| S-equal-S10 | total | t | 0 | +0.0074 (0.0076) | 0.9740 | 0.6954 | 0 | 0.026 |
| S-equal-S10 | sys_world | percentile | 0 | +0.0007 (0.0008) | 0.9560 | 0.0558 | 0 | 0.044 |
| S-equal-S10 | sys_world | t | 0 | +0.0007 (0.0008) | 0.9740 | 0.0695 | 0 | 0.026 |
| S-equal-S10 | sys_patient | percentile | 0 | +0.0007 (0.0008) | 0.9560 | 0.0558 | 0 | 0.044 |
| S-equal-S10 | sys_patient | t | 0 | +0.0007 (0.0008) | 0.9740 | 0.0695 | 0 | 0.026 |
| S-equal-S30 | recipient | percentile | 0.15 | +0.0021 (0.0030) | 0.9280 | 0.2414 | 0 |  |
| S-equal-S30 | recipient | t | 0.15 | +0.0021 (0.0030) | 0.9320 | 0.2623 | 0 |  |
| S-equal-S30 | peer | percentile | -0.15 | +0.0039 (0.0029) | 0.9320 | 0.2372 | 0 |  |
| S-equal-S30 | peer | t | -0.15 | +0.0039 (0.0029) | 0.9340 | 0.2577 | 0 |  |
| S-equal-S30 | total | percentile | 0 | +0.0059 (0.0041) | 0.9580 | 0.3460 | 0 | 0.042 |
| S-equal-S30 | total | t | 0 | +0.0059 (0.0041) | 0.9600 | 0.3702 | 0 | 0.04 |
| S-equal-S30 | sys_world | percentile | 0 | +0.0006 (0.0004) | 0.9580 | 0.0346 | 0 | 0.042 |
| S-equal-S30 | sys_world | t | 0 | +0.0006 (0.0004) | 0.9600 | 0.0370 | 0 | 0.04 |
| S-equal-S30 | sys_patient | percentile | 0 | +0.0006 (0.0004) | 0.9580 | 0.0346 | 0 | 0.042 |
| S-equal-S30 | sys_patient | t | 0 | +0.0006 (0.0004) | 0.9600 | 0.0370 | 0 | 0.04 |
| S-equal-S100 | recipient | percentile | 0.15 | -0.0010 (0.0016) | 0.9540 | 0.1371 | 0 |  |
| S-equal-S100 | recipient | t | 0.15 | -0.0010 (0.0016) | 0.9260 | 0.1405 | 0 |  |
| S-equal-S100 | peer | percentile | -0.15 | +0.0020 (0.0016) | 0.9600 | 0.1365 | 0 |  |
| S-equal-S100 | peer | t | -0.15 | +0.0020 (0.0016) | 0.9220 | 0.1401 | 0 |  |
| S-equal-S100 | total | percentile | 0 | +0.0010 (0.0023) | 0.9580 | 0.1940 | 0 | 0.042 |
| S-equal-S100 | total | t | 0 | +0.0010 (0.0023) | 0.9560 | 0.1981 | 0 | 0.044 |
| S-equal-S100 | sys_world | percentile | 0 | +0.0001 (0.0002) | 0.9560 | 0.0194 | 0 | 0.044 |
| S-equal-S100 | sys_world | t | 0 | +0.0001 (0.0002) | 0.9560 | 0.0198 | 0 | 0.044 |
| S-equal-S100 | sys_patient | percentile | 0 | +0.0001 (0.0002) | 0.9580 | 0.0194 | 0 | 0.042 |
| S-equal-S100 | sys_patient | t | 0 | +0.0001 (0.0002) | 0.9560 | 0.0198 | 0 | 0.044 |
| S-unequal-S10 | recipient | percentile | 0.15 | +0.0100 (0.0052) | 0.8100 | 0.3612 | 0 |  |
| S-unequal-S10 | recipient | t | 0.15 | +0.0100 (0.0052) | 0.8240 | 0.4679 | 0 |  |
| S-unequal-S10 | peer | percentile | -0.15 | -0.0012 (0.0051) | 0.7900 | 0.3480 | 0 |  |
| S-unequal-S10 | peer | t | -0.15 | -0.0012 (0.0051) | 0.8020 | 0.4514 | 0 |  |
| S-unequal-S10 | total | percentile | 0 | +0.0088 (0.0073) | 0.9600 | 0.5550 | 0 | 0.04 |
| S-unequal-S10 | total | t | 0 | +0.0088 (0.0073) | 0.9760 | 0.6947 | 0 | 0.024 |
| S-unequal-S10 | sys_world | percentile | 0 | +0.0020 (0.0013) | 0.9520 | 0.0906 | 0 | 0.048 |
| S-unequal-S10 | sys_world | t | 0 | +0.0020 (0.0013) | 1.0000 | 0.1150 | 0 | 0.0 |
| S-unequal-S10 | sys_patient | percentile | 0 | +0.0007 (0.0007) | 0.9600 | 0.0556 | 0 | 0.04 |
| S-unequal-S10 | sys_patient | t | 0 | +0.0007 (0.0007) | 0.9860 | 0.0620 | 0 | 0.014 |
| S-unequal-S30 | recipient | percentile | 0.15 | -0.0007 (0.0029) | 0.9500 | 0.2403 | 0 |  |
| S-unequal-S30 | recipient | t | 0.15 | -0.0007 (0.0029) | 0.9500 | 0.2601 | 0 |  |
| S-unequal-S30 | peer | percentile | -0.15 | +0.0009 (0.0029) | 0.9380 | 0.2392 | 0 |  |
| S-unequal-S30 | peer | t | -0.15 | +0.0009 (0.0029) | 0.9400 | 0.2604 | 0 |  |
| S-unequal-S30 | total | percentile | 0 | +0.0003 (0.0041) | 0.9440 | 0.3458 | 0 | 0.056 |
| S-unequal-S30 | total | t | 0 | +0.0003 (0.0041) | 0.9480 | 0.3709 | 0 | 0.052 |
| S-unequal-S30 | sys_world | percentile | 0 | +0.0004 (0.0007) | 0.9000 | 0.0613 | 0 | 0.1 |
| S-unequal-S30 | sys_world | t | 0 | +0.0004 (0.0007) | 0.9560 | 0.0652 | 0 | 0.044 |
| S-unequal-S30 | sys_patient | percentile | 0 | +0.0002 (0.0003) | 0.9440 | 0.0303 | 0 | 0.056 |
| S-unequal-S30 | sys_patient | t | 0 | +0.0002 (0.0003) | 0.9500 | 0.0314 | 0 | 0.05 |
| S-unequal-S100 | recipient | percentile | 0.15 | +0.0020 (0.0016) | 0.9560 | 0.1382 | 0 |  |
| S-unequal-S100 | recipient | t | 0.15 | +0.0020 (0.0016) | 0.9280 | 0.1417 | 0 |  |
| S-unequal-S100 | peer | percentile | -0.15 | +0.0027 (0.0016) | 0.9500 | 0.1363 | 0 |  |
| S-unequal-S100 | peer | t | -0.15 | +0.0027 (0.0016) | 0.9280 | 0.1398 | 0 |  |
| S-unequal-S100 | total | percentile | 0 | +0.0047 (0.0024) | 0.9480 | 0.1949 | 0 | 0.052 |
| S-unequal-S100 | total | t | 0 | +0.0047 (0.0024) | 0.9440 | 0.1995 | 0 | 0.056 |
| S-unequal-S100 | sys_world | percentile | 0 | +0.0004 (0.0004) | 0.9380 | 0.0352 | 0 | 0.062 |
| S-unequal-S100 | sys_world | t | 0 | +0.0004 (0.0004) | 0.9460 | 0.0359 | 0 | 0.054 |
| S-unequal-S100 | sys_patient | percentile | 0 | +0.0004 (0.0002) | 0.9480 | 0.0166 | 0 | 0.052 |
| S-unequal-S100 | sys_patient | t | 0 | +0.0004 (0.0002) | 0.9480 | 0.0168 | 0 | 0.052 |
| N-equal-S10 | recipient | percentile | 0.15 | -0.0006 (0.0049) | 0.8100 | 0.3494 | 0 |  |
| N-equal-S10 | recipient | t | 0.15 | -0.0006 (0.0049) | 0.8160 | 0.4551 | 0 |  |
| N-equal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-equal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-equal-S10 | total | percentile | 0.15 | -0.0006 (0.0049) | 0.8100 | 0.3494 | 0 |  |
| N-equal-S10 | total | t | 0.15 | -0.0006 (0.0049) | 0.8160 | 0.4551 | 0 |  |
| N-equal-S10 | sys_world | percentile | 0.015 | -0.0001 (0.0005) | 0.8100 | 0.0349 | 0 |  |
| N-equal-S10 | sys_world | t | 0.015 | -0.0001 (0.0005) | 0.8160 | 0.0455 | 0 |  |
| N-equal-S10 | sys_patient | percentile | 0.015 | -0.0001 (0.0005) | 0.8100 | 0.0349 | 0 |  |
| N-equal-S10 | sys_patient | t | 0.015 | -0.0001 (0.0005) | 0.8160 | 0.0455 | 0 |  |
| N-equal-S30 | recipient | percentile | 0.15 | +0.0052 (0.0029) | 0.9580 | 0.2463 | 0 |  |
| N-equal-S30 | recipient | t | 0.15 | +0.0052 (0.0029) | 0.9600 | 0.2662 | 0 |  |
| N-equal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-equal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-equal-S30 | total | percentile | 0.15 | +0.0052 (0.0029) | 0.9580 | 0.2463 | 0 |  |
| N-equal-S30 | total | t | 0.15 | +0.0052 (0.0029) | 0.9600 | 0.2662 | 0 |  |
| N-equal-S30 | sys_world | percentile | 0.015 | +0.0005 (0.0003) | 0.9580 | 0.0246 | 0 |  |
| N-equal-S30 | sys_world | t | 0.015 | +0.0005 (0.0003) | 0.9600 | 0.0266 | 0 |  |
| N-equal-S30 | sys_patient | percentile | 0.015 | +0.0005 (0.0003) | 0.9580 | 0.0246 | 0 |  |
| N-equal-S30 | sys_patient | t | 0.015 | +0.0005 (0.0003) | 0.9600 | 0.0266 | 0 |  |
| N-equal-S100 | recipient | percentile | 0.15 | +0.0007 (0.0016) | 0.9640 | 0.1377 | 0 |  |
| N-equal-S100 | recipient | t | 0.15 | +0.0007 (0.0016) | 0.9340 | 0.1413 | 0 |  |
| N-equal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-equal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-equal-S100 | total | percentile | 0.15 | +0.0007 (0.0016) | 0.9640 | 0.1377 | 0 |  |
| N-equal-S100 | total | t | 0.15 | +0.0007 (0.0016) | 0.9340 | 0.1413 | 0 |  |
| N-equal-S100 | sys_world | percentile | 0.015 | +0.0001 (0.0002) | 0.9640 | 0.0138 | 0 |  |
| N-equal-S100 | sys_world | t | 0.015 | +0.0001 (0.0002) | 0.9340 | 0.0141 | 0 |  |
| N-equal-S100 | sys_patient | percentile | 0.015 | +0.0001 (0.0002) | 0.9640 | 0.0138 | 0 |  |
| N-equal-S100 | sys_patient | t | 0.015 | +0.0001 (0.0002) | 0.9340 | 0.0141 | 0 |  |
| N-unequal-S10 | recipient | percentile | 0.15 | +0.0048 (0.0052) | 0.7900 | 0.3524 | 0 |  |
| N-unequal-S10 | recipient | t | 0.15 | +0.0048 (0.0052) | 0.8000 | 0.4553 | 0 |  |
| N-unequal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-unequal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-unequal-S10 | total | percentile | 0.15 | +0.0048 (0.0052) | 0.7900 | 0.3524 | 0 |  |
| N-unequal-S10 | total | t | 0.15 | +0.0048 (0.0052) | 0.8000 | 0.4553 | 0 |  |
| N-unequal-S10 | sys_world | percentile | 0.0225 | +0.0006 (0.0009) | 0.6340 | 0.0573 | 0 |  |
| N-unequal-S10 | sys_world | t | 0.0225 | +0.0006 (0.0009) | 0.6440 | 0.0766 | 0 |  |
| N-unequal-S10 | sys_patient | percentile | 0.0125 | +0.0009 (0.0005) | 0.7840 | 0.0362 | 0 |  |
| N-unequal-S10 | sys_patient | t | 0.0125 | +0.0009 (0.0005) | 0.7980 | 0.0419 | 0 |  |
| N-unequal-S30 | recipient | percentile | 0.15 | -0.0057 (0.0029) | 0.9260 | 0.2366 | 0 |  |
| N-unequal-S30 | recipient | t | 0.15 | -0.0057 (0.0029) | 0.9260 | 0.2564 | 0 |  |
| N-unequal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-unequal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-unequal-S30 | total | percentile | 0.15 | -0.0057 (0.0029) | 0.9260 | 0.2366 | 0 |  |
| N-unequal-S30 | total | t | 0.15 | -0.0057 (0.0029) | 0.9260 | 0.2564 | 0 |  |
| N-unequal-S30 | sys_world | percentile | 0.0225 | -0.0012 (0.0005) | 0.8980 | 0.0413 | 0 |  |
| N-unequal-S30 | sys_world | t | 0.0225 | -0.0012 (0.0005) | 0.9040 | 0.0453 | 0 |  |
| N-unequal-S30 | sys_patient | percentile | 0.0125 | -0.0003 (0.0003) | 0.9160 | 0.0215 | 0 |  |
| N-unequal-S30 | sys_patient | t | 0.0125 | -0.0003 (0.0003) | 0.9080 | 0.0225 | 0 |  |
| N-unequal-S100 | recipient | percentile | 0.15 | -0.0012 (0.0017) | 0.9500 | 0.1366 | 0 |  |
| N-unequal-S100 | recipient | t | 0.15 | -0.0012 (0.0017) | 0.9260 | 0.1403 | 0 |  |
| N-unequal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-unequal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-unequal-S100 | total | percentile | 0.15 | -0.0012 (0.0017) | 0.9500 | 0.1366 | 0 |  |
| N-unequal-S100 | total | t | 0.15 | -0.0012 (0.0017) | 0.9260 | 0.1403 | 0 |  |
| N-unequal-S100 | sys_world | percentile | 0.0225 | -0.0002 (0.0003) | 0.9320 | 0.0250 | 0 |  |
| N-unequal-S100 | sys_world | t | 0.0225 | -0.0002 (0.0003) | 0.9220 | 0.0257 | 0 |  |
| N-unequal-S100 | sys_patient | percentile | 0.0125 | -0.0000 (0.0001) | 0.9280 | 0.0121 | 0 |  |
| N-unequal-S100 | sys_patient | t | 0.0125 | -0.0000 (0.0001) | 0.9340 | 0.0122 | 0 |  |
| R-equal-S10 | recipient | percentile | -0.07 | -0.0006 (0.0037) | 0.5040 | 0.1872 | 0 |  |
| R-equal-S10 | recipient | t | -0.07 | -0.0006 (0.0037) | 0.5120 | 0.2581 | 0 |  |
| R-equal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-equal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-equal-S10 | total | percentile | -0.07 | -0.0006 (0.0037) | 0.5040 | 0.1872 | 0 |  |
| R-equal-S10 | total | t | -0.07 | -0.0006 (0.0037) | 0.5120 | 0.2581 | 0 |  |
| R-equal-S10 | sys_world | percentile | -0.014 | -0.0001 (0.0007) | 0.5040 | 0.0374 | 0 |  |
| R-equal-S10 | sys_world | t | -0.014 | -0.0001 (0.0007) | 0.5120 | 0.0516 | 0 |  |
| R-equal-S10 | sys_patient | percentile | -0.014 | -0.0001 (0.0007) | 0.5040 | 0.0374 | 0 |  |
| R-equal-S10 | sys_patient | t | -0.014 | -0.0001 (0.0007) | 0.5120 | 0.0516 | 0 |  |
| R-equal-S10 | applied_recipient | percentile | -0.116667 | +0.0014 (0.0060) | 0.5060 | 0.3084 | 3 |  |
| R-equal-S10 | applied_recipient | t | -0.116667 | +0.0014 (0.0060) | 0.5120 | 0.5039 | 2 |  |
| R-equal-S10 | applied_sys_world | percentile | -0.0233333 | +0.0003 (0.0012) | 0.5060 | 0.0617 | 3 |  |
| R-equal-S10 | applied_sys_world | t | -0.0233333 | +0.0003 (0.0012) | 0.5120 | 0.1008 | 2 |  |
| R-equal-S10 | applied_sys_patient | percentile | -0.0233333 | +0.0003 (0.0012) | 0.5060 | 0.0617 | 3 |  |
| R-equal-S10 | applied_sys_patient | t | -0.0233333 | +0.0003 (0.0012) | 0.5120 | 0.1008 | 2 |  |
| R-equal-S10 | applied_recipient vs attempted truth | percentile | -0.07 | | 0.5040 | | | |
| R-equal-S10 | applied_recipient vs attempted truth | t | -0.07 | | 0.5100 | | | |
| R-equal-S30 | recipient | percentile | -0.07 | +0.0003 (0.0021) | 0.8940 | 0.1533 | 0 |  |
| R-equal-S30 | recipient | t | -0.07 | +0.0003 (0.0021) | 0.8940 | 0.1746 | 0 |  |
| R-equal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-equal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-equal-S30 | total | percentile | -0.07 | +0.0003 (0.0021) | 0.8940 | 0.1533 | 0 |  |
| R-equal-S30 | total | t | -0.07 | +0.0003 (0.0021) | 0.8940 | 0.1746 | 0 |  |
| R-equal-S30 | sys_world | percentile | -0.014 | +0.0001 (0.0004) | 0.8940 | 0.0307 | 0 |  |
| R-equal-S30 | sys_world | t | -0.014 | +0.0001 (0.0004) | 0.8940 | 0.0349 | 0 |  |
| R-equal-S30 | sys_patient | percentile | -0.014 | +0.0001 (0.0004) | 0.8940 | 0.0307 | 0 |  |
| R-equal-S30 | sys_patient | t | -0.014 | +0.0001 (0.0004) | 0.8940 | 0.0349 | 0 |  |
| R-equal-S30 | applied_recipient | percentile | -0.116667 | -0.0000 (0.0035) | 0.8860 | 0.2589 | 0 |  |
| R-equal-S30 | applied_recipient | t | -0.116667 | -0.0000 (0.0035) | 0.8920 | 0.2984 | 0 |  |
| R-equal-S30 | applied_sys_world | percentile | -0.0233333 | -0.0000 (0.0007) | 0.8860 | 0.0518 | 0 |  |
| R-equal-S30 | applied_sys_world | t | -0.0233333 | -0.0000 (0.0007) | 0.8920 | 0.0597 | 0 |  |
| R-equal-S30 | applied_sys_patient | percentile | -0.0233333 | -0.0000 (0.0007) | 0.8860 | 0.0518 | 0 |  |
| R-equal-S30 | applied_sys_patient | t | -0.0233333 | -0.0000 (0.0007) | 0.8920 | 0.0597 | 0 |  |
| R-equal-S30 | applied_recipient vs attempted truth | percentile | -0.07 | | 0.8380 | | | |
| R-equal-S30 | applied_recipient vs attempted truth | t | -0.07 | | 0.8680 | | | |
| R-equal-S100 | recipient | percentile | -0.07 | -0.0017 (0.0012) | 0.9660 | 0.0979 | 0 |  |
| R-equal-S100 | recipient | t | -0.07 | -0.0017 (0.0012) | 0.9180 | 0.1008 | 0 |  |
| R-equal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-equal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-equal-S100 | total | percentile | -0.07 | -0.0017 (0.0012) | 0.9660 | 0.0979 | 0 |  |
| R-equal-S100 | total | t | -0.07 | -0.0017 (0.0012) | 0.9180 | 0.1008 | 0 |  |
| R-equal-S100 | sys_world | percentile | -0.014 | -0.0003 (0.0002) | 0.9400 | 0.0196 | 0 |  |
| R-equal-S100 | sys_world | t | -0.014 | -0.0003 (0.0002) | 0.9180 | 0.0202 | 0 |  |
| R-equal-S100 | sys_patient | percentile | -0.014 | -0.0003 (0.0002) | 0.9220 | 0.0196 | 0 |  |
| R-equal-S100 | sys_patient | t | -0.014 | -0.0003 (0.0002) | 0.9180 | 0.0202 | 0 |  |
| R-equal-S100 | applied_recipient | percentile | -0.116667 | -0.0025 (0.0019) | 0.9320 | 0.1602 | 0 |  |
| R-equal-S100 | applied_recipient | t | -0.116667 | -0.0025 (0.0019) | 0.9340 | 0.1655 | 0 |  |
| R-equal-S100 | applied_sys_world | percentile | -0.0233333 | -0.0005 (0.0004) | 0.9320 | 0.0320 | 0 |  |
| R-equal-S100 | applied_sys_world | t | -0.0233333 | -0.0005 (0.0004) | 0.9340 | 0.0331 | 0 |  |
| R-equal-S100 | applied_sys_patient | percentile | -0.0233333 | -0.0005 (0.0004) | 0.9320 | 0.0320 | 0 |  |
| R-equal-S100 | applied_sys_patient | t | -0.0233333 | -0.0005 (0.0004) | 0.9340 | 0.0331 | 0 |  |
| R-equal-S100 | applied_recipient vs attempted truth | percentile | -0.07 | | 0.7900 | | | |
| R-equal-S100 | applied_recipient vs attempted truth | t | -0.07 | | 0.8580 | | | |
| R-unequal-S10 | recipient | percentile | -0.07 | -0.0022 (0.0037) | 0.5140 | 0.1922 | 0 |  |
| R-unequal-S10 | recipient | t | -0.07 | -0.0022 (0.0037) | 0.5180 | 0.2634 | 0 |  |
| R-unequal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-unequal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-unequal-S10 | total | percentile | -0.07 | -0.0022 (0.0037) | 0.5140 | 0.1922 | 0 |  |
| R-unequal-S10 | total | t | -0.07 | -0.0022 (0.0037) | 0.5180 | 0.2634 | 0 |  |
| R-unequal-S10 | sys_world | percentile | -0.021 | +0.0001 (0.0013) | 0.5200 | 0.0579 | 0 |  |
| R-unequal-S10 | sys_world | t | -0.021 | +0.0001 (0.0013) | 0.5200 | 0.0817 | 0 |  |
| R-unequal-S10 | sys_patient | percentile | -0.0116667 | -0.0009 (0.0007) | 0.5140 | 0.0387 | 0 |  |
| R-unequal-S10 | sys_patient | t | -0.0116667 | -0.0009 (0.0007) | 0.5180 | 0.0473 | 0 |  |
| R-unequal-S10 | applied_recipient | percentile | -0.116667 | -0.0023 (0.0061) | 0.5180 | 0.3183 | 2 |  |
| R-unequal-S10 | applied_recipient | t | -0.116667 | -0.0023 (0.0061) | 0.5180 | 0.5505 | 0 |  |
| R-unequal-S10 | applied_sys_world | percentile | -0.035 | +0.0006 (0.0021) | 0.5160 | 0.0969 | 2 |  |
| R-unequal-S10 | applied_sys_world | t | -0.035 | +0.0006 (0.0021) | 0.5180 | 0.1701 | 0 |  |
| R-unequal-S10 | applied_sys_patient | percentile | -0.0194444 | -0.0023 (0.0013) | 0.5180 | 0.0758 | 2 |  |
| R-unequal-S10 | applied_sys_patient | t | -0.0194444 | -0.0023 (0.0013) | 0.5180 | 0.1078 | 0 |  |
| R-unequal-S10 | applied_recipient vs attempted truth | percentile | -0.07 | | 0.5140 | | | |
| R-unequal-S10 | applied_recipient vs attempted truth | t | -0.07 | | 0.5180 | | | |
| R-unequal-S30 | recipient | percentile | -0.07 | -0.0008 (0.0021) | 0.8820 | 0.1540 | 0 |  |
| R-unequal-S30 | recipient | t | -0.07 | -0.0008 (0.0021) | 0.8820 | 0.1753 | 0 |  |
| R-unequal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-unequal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-unequal-S30 | total | percentile | -0.07 | -0.0008 (0.0021) | 0.8820 | 0.1540 | 0 |  |
| R-unequal-S30 | total | t | -0.07 | -0.0008 (0.0021) | 0.8820 | 0.1753 | 0 |  |
| R-unequal-S30 | sys_world | percentile | -0.021 | -0.0000 (0.0008) | 0.6640 | 0.0502 | 0 |  |
| R-unequal-S30 | sys_world | t | -0.021 | -0.0000 (0.0008) | 0.6760 | 0.0581 | 0 |  |
| R-unequal-S30 | sys_patient | percentile | -0.0116667 | -0.0003 (0.0004) | 0.8800 | 0.0279 | 0 |  |
| R-unequal-S30 | sys_patient | t | -0.0116667 | -0.0003 (0.0004) | 0.8860 | 0.0303 | 0 |  |
| R-unequal-S30 | applied_recipient | percentile | -0.116667 | -0.0017 (0.0035) | 0.8760 | 0.2595 | 0 |  |
| R-unequal-S30 | applied_recipient | t | -0.116667 | -0.0017 (0.0035) | 0.8840 | 0.2991 | 0 |  |
| R-unequal-S30 | applied_sys_world | percentile | -0.035 | -0.0001 (0.0013) | 0.6700 | 0.0851 | 0 |  |
| R-unequal-S30 | applied_sys_world | t | -0.035 | -0.0001 (0.0013) | 0.6780 | 0.0995 | 0 |  |
| R-unequal-S30 | applied_sys_patient | percentile | -0.0194444 | -0.0009 (0.0006) | 0.8760 | 0.0492 | 0 |  |
| R-unequal-S30 | applied_sys_patient | t | -0.0194444 | -0.0009 (0.0006) | 0.8800 | 0.0535 | 0 |  |
| R-unequal-S30 | applied_recipient vs attempted truth | percentile | -0.07 | | 0.8460 | | | |
| R-unequal-S30 | applied_recipient vs attempted truth | t | -0.07 | | 0.8700 | | | |
| R-unequal-S100 | recipient | percentile | -0.07 | +0.0008 (0.0011) | 0.9680 | 0.0963 | 0 |  |
| R-unequal-S100 | recipient | t | -0.07 | +0.0008 (0.0011) | 0.9140 | 0.0992 | 0 |  |
| R-unequal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-unequal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-unequal-S100 | total | percentile | -0.07 | +0.0008 (0.0011) | 0.9680 | 0.0963 | 0 |  |
| R-unequal-S100 | total | t | -0.07 | +0.0008 (0.0011) | 0.9140 | 0.0992 | 0 |  |
| R-unequal-S100 | sys_world | percentile | -0.021 | +0.0004 (0.0004) | 0.8980 | 0.0341 | 0 |  |
| R-unequal-S100 | sys_world | t | -0.021 | +0.0004 (0.0004) | 0.8640 | 0.0351 | 0 |  |
| R-unequal-S100 | sys_patient | percentile | -0.0116667 | +0.0001 (0.0002) | 0.9340 | 0.0166 | 0 |  |
| R-unequal-S100 | sys_patient | t | -0.0116667 | +0.0001 (0.0002) | 0.9260 | 0.0169 | 0 |  |
| R-unequal-S100 | applied_recipient | percentile | -0.116667 | +0.0014 (0.0019) | 0.9360 | 0.1578 | 0 |  |
| R-unequal-S100 | applied_recipient | t | -0.116667 | +0.0014 (0.0019) | 0.9240 | 0.1631 | 0 |  |
| R-unequal-S100 | applied_sys_world | percentile | -0.035 | +0.0006 (0.0007) | 0.9040 | 0.0561 | 0 |  |
| R-unequal-S100 | applied_sys_world | t | -0.035 | +0.0006 (0.0007) | 0.8860 | 0.0583 | 0 |  |
| R-unequal-S100 | applied_sys_patient | percentile | -0.0194444 | +0.0001 (0.0003) | 0.9360 | 0.0276 | 0 |  |
| R-unequal-S100 | applied_sys_patient | t | -0.0194444 | +0.0001 (0.0003) | 0.9280 | 0.0282 | 0 |  |
| R-unequal-S100 | applied_recipient vs attempted truth | percentile | -0.07 | | 0.8360 | | | |
| R-unequal-S100 | applied_recipient vs attempted truth | t | -0.07 | | 0.8740 | | | |
| Z-equal-S10 | recipient | percentile | 0 | +0.0006 (0.0053) | 0.9900 | 0.3786 | 0 | 0.01 |
| Z-equal-S10 | recipient | t | 0 | +0.0006 (0.0053) | 0.9960 | 0.4877 | 0 | 0.004 |
| Z-equal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-equal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-equal-S10 | total | percentile | 0 | +0.0006 (0.0053) | 0.9900 | 0.3786 | 0 | 0.01 |
| Z-equal-S10 | total | t | 0 | +0.0006 (0.0053) | 0.9960 | 0.4877 | 0 | 0.004 |
| Z-equal-S10 | sys_world | percentile | 0 | +0.0001 (0.0011) | 0.9900 | 0.0757 | 0 | 0.01 |
| Z-equal-S10 | sys_world | t | 0 | +0.0001 (0.0011) | 0.9960 | 0.0975 | 0 | 0.004 |
| Z-equal-S10 | sys_patient | percentile | 0 | +0.0001 (0.0011) | 0.9900 | 0.0757 | 0 | 0.01 |
| Z-equal-S10 | sys_patient | t | 0 | +0.0001 (0.0011) | 0.9960 | 0.0975 | 0 | 0.004 |
| Z-equal-S30 | recipient | percentile | 0 | +0.0039 (0.0031) | 0.9580 | 0.2621 | 0 | 0.042 |
| Z-equal-S30 | recipient | t | 0 | +0.0039 (0.0031) | 0.9600 | 0.2812 | 0 | 0.04 |
| Z-equal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-equal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-equal-S30 | total | percentile | 0 | +0.0039 (0.0031) | 0.9580 | 0.2621 | 0 | 0.042 |
| Z-equal-S30 | total | t | 0 | +0.0039 (0.0031) | 0.9600 | 0.2812 | 0 | 0.04 |
| Z-equal-S30 | sys_world | percentile | 0 | +0.0008 (0.0006) | 0.9560 | 0.0524 | 0 | 0.044 |
| Z-equal-S30 | sys_world | t | 0 | +0.0008 (0.0006) | 0.9600 | 0.0562 | 0 | 0.04 |
| Z-equal-S30 | sys_patient | percentile | 0 | +0.0008 (0.0006) | 0.9580 | 0.0524 | 0 | 0.042 |
| Z-equal-S30 | sys_patient | t | 0 | +0.0008 (0.0006) | 0.9600 | 0.0562 | 0 | 0.04 |
| Z-equal-S100 | recipient | percentile | 0 | +0.0019 (0.0018) | 0.9540 | 0.1506 | 0 | 0.046 |
| Z-equal-S100 | recipient | t | 0 | +0.0019 (0.0018) | 0.9540 | 0.1536 | 0 | 0.046 |
| Z-equal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-equal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-equal-S100 | total | percentile | 0 | +0.0019 (0.0018) | 0.9540 | 0.1506 | 0 | 0.046 |
| Z-equal-S100 | total | t | 0 | +0.0019 (0.0018) | 0.9540 | 0.1536 | 0 | 0.046 |
| Z-equal-S100 | sys_world | percentile | 0 | +0.0004 (0.0004) | 0.9520 | 0.0301 | 0 | 0.048 |
| Z-equal-S100 | sys_world | t | 0 | +0.0004 (0.0004) | 0.9540 | 0.0307 | 0 | 0.046 |
| Z-equal-S100 | sys_patient | percentile | 0 | +0.0004 (0.0004) | 0.9540 | 0.0301 | 0 | 0.046 |
| Z-equal-S100 | sys_patient | t | 0 | +0.0004 (0.0004) | 0.9540 | 0.0307 | 0 | 0.046 |
| Z-unequal-S10 | recipient | percentile | 0 | +0.0078 (0.0056) | 0.9820 | 0.3718 | 0 | 0.018 |
| Z-unequal-S10 | recipient | t | 0 | +0.0078 (0.0056) | 0.9900 | 0.4809 | 0 | 0.01 |
| Z-unequal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-unequal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-unequal-S10 | total | percentile | 0 | +0.0078 (0.0056) | 0.9820 | 0.3718 | 0 | 0.018 |
| Z-unequal-S10 | total | t | 0 | +0.0078 (0.0056) | 0.9900 | 0.4809 | 0 | 0.01 |
| Z-unequal-S10 | sys_world | percentile | 0 | +0.0021 (0.0021) | 0.9800 | 0.1232 | 0 | 0.02 |
| Z-unequal-S10 | sys_world | t | 0 | +0.0021 (0.0021) | 1.0000 | 0.1622 | 0 | 0.0 |
| Z-unequal-S10 | sys_patient | percentile | 0 | +0.0012 (0.0010) | 0.9820 | 0.0760 | 0 | 0.018 |
| Z-unequal-S10 | sys_patient | t | 0 | +0.0012 (0.0010) | 0.9980 | 0.0866 | 0 | 0.002 |
| Z-unequal-S30 | recipient | percentile | 0 | -0.0015 (0.0030) | 0.9660 | 0.2588 | 0 | 0.034 |
| Z-unequal-S30 | recipient | t | 0 | -0.0015 (0.0030) | 0.9680 | 0.2795 | 0 | 0.032 |
| Z-unequal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-unequal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-unequal-S30 | total | percentile | 0 | -0.0015 (0.0030) | 0.9660 | 0.2588 | 0 | 0.034 |
| Z-unequal-S30 | total | t | 0 | -0.0015 (0.0030) | 0.9680 | 0.2795 | 0 | 0.032 |
| Z-unequal-S30 | sys_world | percentile | 0 | +0.0001 (0.0011) | 0.9420 | 0.0886 | 0 | 0.058 |
| Z-unequal-S30 | sys_world | t | 0 | +0.0001 (0.0011) | 0.9880 | 0.0959 | 0 | 0.012 |
| Z-unequal-S30 | sys_patient | percentile | 0 | -0.0002 (0.0005) | 0.9660 | 0.0457 | 0 | 0.034 |
| Z-unequal-S30 | sys_patient | t | 0 | -0.0002 (0.0005) | 0.9780 | 0.0475 | 0 | 0.022 |
| Z-unequal-S100 | recipient | percentile | 0 | +0.0019 (0.0018) | 0.9420 | 0.1495 | 0 | 0.058 |
| Z-unequal-S100 | recipient | t | 0 | +0.0019 (0.0018) | 0.9380 | 0.1526 | 0 | 0.062 |
| Z-unequal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-unequal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-unequal-S100 | total | percentile | 0 | +0.0019 (0.0018) | 0.9420 | 0.1495 | 0 | 0.058 |
| Z-unequal-S100 | total | t | 0 | +0.0019 (0.0018) | 0.9380 | 0.1526 | 0 | 0.062 |
| Z-unequal-S100 | sys_world | percentile | 0 | +0.0002 (0.0006) | 0.9320 | 0.0534 | 0 | 0.068 |
| Z-unequal-S100 | sys_world | t | 0 | +0.0002 (0.0006) | 0.9500 | 0.0543 | 0 | 0.05 |
| Z-unequal-S100 | sys_patient | percentile | 0 | +0.0003 (0.0003) | 0.9420 | 0.0254 | 0 | 0.058 |
| Z-unequal-S100 | sys_patient | t | 0 | +0.0003 (0.0003) | 0.9380 | 0.0256 | 0 | 0.062 |
| M-d0.5-equal-S10 | branch_weighted | percentile | -0.15 | -0.0031 (0.0027) | 0.9320 | 0.2166 | 0 |  |
| M-d0.5-equal-S10 | branch_weighted | t | -0.15 | -0.0031 (0.0027) | 0.9400 | 0.2667 | 0 |  |
| M-d0.5-equal-S10 | branch_weighted | branch_bootstrap | -0.15 | -0.0031 (0.0027) | 0.9300 | 0.2128 | 0 |  |
| M-d0.5-equal-S10 | seed_weighted | percentile | -0.15 | -0.0031 (0.0027) | 0.9320 | 0.2166 | 0 |  |
| M-d0.5-equal-S10 | seed_weighted | t | -0.15 | -0.0031 (0.0027) | 0.9400 | 0.2667 | 0 |  |
| M-d0.5-equal-S30 | branch_weighted | percentile | -0.15 | -0.0026 (0.0015) | 0.9660 | 0.1333 | 0 |  |
| M-d0.5-equal-S30 | branch_weighted | t | -0.15 | -0.0026 (0.0015) | 0.9560 | 0.1428 | 0 |  |
| M-d0.5-equal-S30 | branch_weighted | branch_bootstrap | -0.15 | -0.0026 (0.0015) | 0.9600 | 0.1272 | 0 |  |
| M-d0.5-equal-S30 | seed_weighted | percentile | -0.15 | -0.0026 (0.0015) | 0.9660 | 0.1333 | 0 |  |
| M-d0.5-equal-S30 | seed_weighted | t | -0.15 | -0.0026 (0.0015) | 0.9560 | 0.1428 | 0 |  |
| M-d0.5-equal-S100 | branch_weighted | percentile | -0.15 | +0.0007 (0.0008) | 0.9460 | 0.0734 | 0 |  |
| M-d0.5-equal-S100 | branch_weighted | t | -0.15 | +0.0007 (0.0008) | 0.9380 | 0.0750 | 0 |  |
| M-d0.5-equal-S100 | branch_weighted | branch_bootstrap | -0.15 | +0.0007 (0.0008) | 0.9280 | 0.0694 | 0 |  |
| M-d0.5-equal-S100 | seed_weighted | percentile | -0.15 | +0.0007 (0.0008) | 0.9460 | 0.0734 | 0 |  |
| M-d0.5-equal-S100 | seed_weighted | t | -0.15 | +0.0007 (0.0008) | 0.9380 | 0.0750 | 0 |  |
| M-d0.5-unequal-S10 | branch_weighted | percentile | -0.15 | +0.0007 (0.0025) | 0.8880 | 0.1985 | 0 |  |
| M-d0.5-unequal-S10 | branch_weighted | t | -0.15 | +0.0007 (0.0025) | 0.9120 | 0.2364 | 0 |  |
| M-d0.5-unequal-S10 | branch_weighted | branch_bootstrap | -0.15 | +0.0007 (0.0025) | 0.8940 | 0.1909 | 0 |  |
| M-d0.5-unequal-S10 | seed_weighted | percentile | -0.15 | +0.0005 (0.0028) | 0.9080 | 0.2269 | 0 |  |
| M-d0.5-unequal-S10 | seed_weighted | t | -0.15 | +0.0005 (0.0028) | 0.9160 | 0.2809 | 0 |  |
| M-d0.5-unequal-S30 | branch_weighted | percentile | -0.15 | +0.0014 (0.0016) | 0.8980 | 0.1234 | 0 |  |
| M-d0.5-unequal-S30 | branch_weighted | t | -0.15 | +0.0014 (0.0016) | 0.9000 | 0.1307 | 0 |  |
| M-d0.5-unequal-S30 | branch_weighted | branch_bootstrap | -0.15 | +0.0014 (0.0016) | 0.8900 | 0.1126 | 0 |  |
| M-d0.5-unequal-S30 | seed_weighted | percentile | -0.15 | +0.0038 (0.0017) | 0.9240 | 0.1414 | 0 |  |
| M-d0.5-unequal-S30 | seed_weighted | t | -0.15 | +0.0038 (0.0017) | 0.9280 | 0.1510 | 0 |  |
| M-d0.5-unequal-S100 | branch_weighted | percentile | -0.15 | +0.0000 (0.0008) | 0.9400 | 0.0694 | 0 |  |
| M-d0.5-unequal-S100 | branch_weighted | t | -0.15 | +0.0000 (0.0008) | 0.9440 | 0.0706 | 0 |  |
| M-d0.5-unequal-S100 | branch_weighted | branch_bootstrap | -0.15 | +0.0000 (0.0008) | 0.9080 | 0.0624 | 0 |  |
| M-d0.5-unequal-S100 | seed_weighted | percentile | -0.15 | -0.0006 (0.0009) | 0.9500 | 0.0813 | 0 |  |
| M-d0.5-unequal-S100 | seed_weighted | t | -0.15 | -0.0006 (0.0009) | 0.9540 | 0.0828 | 0 |  |
| M-d0.5-informative-S10 | branch_weighted | percentile | -0.195 | -0.0005 (0.0025) | 0.8960 | 0.2089 | 0 |  |
| M-d0.5-informative-S10 | branch_weighted | t | -0.195 | -0.0005 (0.0025) | 0.9400 | 0.2481 | 0 |  |
| M-d0.5-informative-S10 | branch_weighted | branch_bootstrap | -0.195 | -0.0005 (0.0025) | 0.9440 | 0.2145 | 0 |  |
| M-d0.5-informative-S10 | seed_weighted | percentile | -0.15 | -0.0031 (0.0025) | 0.9300 | 0.2105 | 0 |  |
| M-d0.5-informative-S10 | seed_weighted | t | -0.15 | -0.0031 (0.0025) | 0.9440 | 0.2597 | 0 |  |
| M-d0.5-informative-S30 | branch_weighted | percentile | -0.195 | +0.0016 (0.0016) | 0.8980 | 0.1260 | 0 |  |
| M-d0.5-informative-S30 | branch_weighted | t | -0.195 | +0.0016 (0.0016) | 0.9120 | 0.1333 | 0 |  |
| M-d0.5-informative-S30 | branch_weighted | branch_bootstrap | -0.195 | +0.0016 (0.0016) | 0.9180 | 0.1255 | 0 |  |
| M-d0.5-informative-S30 | seed_weighted | percentile | -0.15 | +0.0003 (0.0015) | 0.9440 | 0.1277 | 0 |  |
| M-d0.5-informative-S30 | seed_weighted | t | -0.15 | +0.0003 (0.0015) | 0.9520 | 0.1365 | 0 |  |
| M-d0.5-informative-S100 | branch_weighted | percentile | -0.195 | +0.0008 (0.0008) | 0.9240 | 0.0701 | 0 |  |
| M-d0.5-informative-S100 | branch_weighted | t | -0.195 | +0.0008 (0.0008) | 0.9320 | 0.0713 | 0 |  |
| M-d0.5-informative-S100 | branch_weighted | branch_bootstrap | -0.195 | +0.0008 (0.0008) | 0.9180 | 0.0690 | 0 |  |
| M-d0.5-informative-S100 | seed_weighted | percentile | -0.15 | +0.0011 (0.0008) | 0.9340 | 0.0709 | 0 |  |
| M-d0.5-informative-S100 | seed_weighted | t | -0.15 | +0.0011 (0.0008) | 0.9280 | 0.0722 | 0 |  |
| M-d0.8-equal-S10 | branch_weighted | percentile | -0.15 | +0.0023 (0.0029) | 0.9140 | 0.2260 | 0 |  |
| M-d0.8-equal-S10 | branch_weighted | t | -0.15 | +0.0023 (0.0029) | 0.9200 | 0.2808 | 0 |  |
| M-d0.8-equal-S10 | branch_weighted | branch_bootstrap | -0.15 | +0.0023 (0.0029) | 0.8900 | 0.2078 | 0 |  |
| M-d0.8-equal-S10 | seed_weighted | percentile | -0.15 | +0.0023 (0.0029) | 0.9140 | 0.2260 | 0 |  |
| M-d0.8-equal-S10 | seed_weighted | t | -0.15 | +0.0023 (0.0029) | 0.9200 | 0.2808 | 0 |  |
| M-d0.8-equal-S30 | branch_weighted | percentile | -0.15 | +0.0021 (0.0017) | 0.9340 | 0.1411 | 0 |  |
| M-d0.8-equal-S30 | branch_weighted | t | -0.15 | +0.0021 (0.0017) | 0.9180 | 0.1509 | 0 |  |
| M-d0.8-equal-S30 | branch_weighted | branch_bootstrap | -0.15 | +0.0021 (0.0017) | 0.9120 | 0.1248 | 0 |  |
| M-d0.8-equal-S30 | seed_weighted | percentile | -0.15 | +0.0021 (0.0017) | 0.9340 | 0.1411 | 0 |  |
| M-d0.8-equal-S30 | seed_weighted | t | -0.15 | +0.0021 (0.0017) | 0.9180 | 0.1509 | 0 |  |
| M-d0.8-equal-S100 | branch_weighted | percentile | -0.15 | +0.0000 (0.0009) | 0.9460 | 0.0800 | 0 |  |
| M-d0.8-equal-S100 | branch_weighted | t | -0.15 | +0.0000 (0.0009) | 0.9440 | 0.0819 | 0 |  |
| M-d0.8-equal-S100 | branch_weighted | branch_bootstrap | -0.15 | +0.0000 (0.0009) | 0.9080 | 0.0695 | 0 |  |
| M-d0.8-equal-S100 | seed_weighted | percentile | -0.15 | +0.0000 (0.0009) | 0.9460 | 0.0800 | 0 |  |
| M-d0.8-equal-S100 | seed_weighted | t | -0.15 | +0.0000 (0.0009) | 0.9440 | 0.0819 | 0 |  |
| M-d0.8-unequal-S10 | branch_weighted | percentile | -0.15 | +0.0014 (0.0031) | 0.8700 | 0.2252 | 0 |  |
| M-d0.8-unequal-S10 | branch_weighted | t | -0.15 | +0.0014 (0.0031) | 0.8840 | 0.2707 | 0 |  |
| M-d0.8-unequal-S10 | branch_weighted | branch_bootstrap | -0.15 | +0.0014 (0.0031) | 0.8000 | 0.1873 | 0 |  |
| M-d0.8-unequal-S10 | seed_weighted | percentile | -0.15 | -0.0021 (0.0033) | 0.9100 | 0.2478 | 0 |  |
| M-d0.8-unequal-S10 | seed_weighted | t | -0.15 | -0.0021 (0.0033) | 0.9180 | 0.3077 | 0 |  |
| M-d0.8-unequal-S30 | branch_weighted | percentile | -0.15 | +0.0018 (0.0017) | 0.9340 | 0.1394 | 0 |  |
| M-d0.8-unequal-S30 | branch_weighted | t | -0.15 | +0.0018 (0.0017) | 0.9340 | 0.1481 | 0 |  |
| M-d0.8-unequal-S30 | branch_weighted | branch_bootstrap | -0.15 | +0.0018 (0.0017) | 0.8620 | 0.1120 | 0 |  |
| M-d0.8-unequal-S30 | seed_weighted | percentile | -0.15 | +0.0025 (0.0019) | 0.9160 | 0.1507 | 0 |  |
| M-d0.8-unequal-S30 | seed_weighted | t | -0.15 | +0.0025 (0.0019) | 0.9180 | 0.1611 | 0 |  |
| M-d0.8-unequal-S100 | branch_weighted | percentile | -0.15 | +0.0006 (0.0010) | 0.9240 | 0.0792 | 0 |  |
| M-d0.8-unequal-S100 | branch_weighted | t | -0.15 | +0.0006 (0.0010) | 0.9280 | 0.0808 | 0 |  |
| M-d0.8-unequal-S100 | branch_weighted | branch_bootstrap | -0.15 | +0.0006 (0.0010) | 0.8320 | 0.0621 | 0 |  |
| M-d0.8-unequal-S100 | seed_weighted | percentile | -0.15 | +0.0010 (0.0010) | 0.9320 | 0.0858 | 0 |  |
| M-d0.8-unequal-S100 | seed_weighted | t | -0.15 | +0.0010 (0.0010) | 0.9340 | 0.0876 | 0 |  |
| M-d0.8-informative-S10 | branch_weighted | percentile | -0.222 | +0.0036 (0.0028) | 0.8740 | 0.2258 | 0 |  |
| M-d0.8-informative-S10 | branch_weighted | t | -0.222 | +0.0036 (0.0028) | 0.9140 | 0.2651 | 0 |  |
| M-d0.8-informative-S10 | branch_weighted | branch_bootstrap | -0.222 | +0.0036 (0.0028) | 0.9140 | 0.2248 | 0 |  |
| M-d0.8-informative-S10 | seed_weighted | percentile | -0.15 | +0.0004 (0.0025) | 0.9200 | 0.2079 | 0 |  |
| M-d0.8-informative-S10 | seed_weighted | t | -0.15 | +0.0004 (0.0025) | 0.9340 | 0.2564 | 0 |  |
| M-d0.8-informative-S30 | branch_weighted | percentile | -0.222 | +0.0026 (0.0015) | 0.9520 | 0.1367 | 0 |  |
| M-d0.8-informative-S30 | branch_weighted | t | -0.222 | +0.0026 (0.0015) | 0.9660 | 0.1444 | 0 |  |
| M-d0.8-informative-S30 | branch_weighted | branch_bootstrap | -0.222 | +0.0026 (0.0015) | 0.9540 | 0.1320 | 0 |  |
| M-d0.8-informative-S30 | seed_weighted | percentile | -0.15 | +0.0017 (0.0015) | 0.9480 | 0.1275 | 0 |  |
| M-d0.8-informative-S30 | seed_weighted | t | -0.15 | +0.0017 (0.0015) | 0.9500 | 0.1359 | 0 |  |
| M-d0.8-informative-S100 | branch_weighted | percentile | -0.222 | +0.0011 (0.0008) | 0.9560 | 0.0761 | 0 |  |
| M-d0.8-informative-S100 | branch_weighted | t | -0.222 | +0.0011 (0.0008) | 0.9600 | 0.0775 | 0 |  |
| M-d0.8-informative-S100 | branch_weighted | branch_bootstrap | -0.222 | +0.0011 (0.0008) | 0.9480 | 0.0727 | 0 |  |
| M-d0.8-informative-S100 | seed_weighted | percentile | -0.15 | +0.0010 (0.0008) | 0.9540 | 0.0712 | 0 |  |
| M-d0.8-informative-S100 | seed_weighted | t | -0.15 | +0.0010 (0.0008) | 0.9500 | 0.0727 | 0 |  |
| M-d0.8-K8-S10 | branch_weighted | percentile | -0.15 | -0.0006 (0.0024) | 0.9260 | 0.1899 | 0 |  |
| M-d0.8-K8-S10 | branch_weighted | t | -0.15 | -0.0006 (0.0024) | 0.9400 | 0.2337 | 0 |  |
| M-d0.8-K8-S10 | branch_weighted | branch_bootstrap | -0.15 | -0.0006 (0.0024) | 0.8880 | 0.1522 | 0 |  |
| M-d0.8-K8-S10 | seed_weighted | percentile | -0.15 | -0.0006 (0.0024) | 0.9260 | 0.1899 | 0 |  |
| M-d0.8-K8-S10 | seed_weighted | t | -0.15 | -0.0006 (0.0024) | 0.9400 | 0.2337 | 0 |  |
| M-d0.8-K8-S30 | branch_weighted | percentile | -0.15 | +0.0006 (0.0014) | 0.9320 | 0.1168 | 0 |  |
| M-d0.8-K8-S30 | branch_weighted | t | -0.15 | +0.0006 (0.0014) | 0.9340 | 0.1247 | 0 |  |
| M-d0.8-K8-S30 | branch_weighted | branch_bootstrap | -0.15 | +0.0006 (0.0014) | 0.8620 | 0.0891 | 0 |  |
| M-d0.8-K8-S30 | seed_weighted | percentile | -0.15 | +0.0006 (0.0014) | 0.9320 | 0.1168 | 0 |  |
| M-d0.8-K8-S30 | seed_weighted | t | -0.15 | +0.0006 (0.0014) | 0.9340 | 0.1247 | 0 |  |
| M-d0.8-K8-S100 | branch_weighted | percentile | -0.15 | -0.0002 (0.0008) | 0.9360 | 0.0653 | 0 |  |
| M-d0.8-K8-S100 | branch_weighted | t | -0.15 | -0.0002 (0.0008) | 0.9360 | 0.0666 | 0 |  |
| M-d0.8-K8-S100 | branch_weighted | branch_bootstrap | -0.15 | -0.0002 (0.0008) | 0.8580 | 0.0492 | 0 |  |
| M-d0.8-K8-S100 | seed_weighted | percentile | -0.15 | -0.0002 (0.0008) | 0.9360 | 0.0653 | 0 |  |
| M-d0.8-K8-S100 | seed_weighted | t | -0.15 | -0.0002 (0.0008) | 0.9360 | 0.0666 | 0 |  |
