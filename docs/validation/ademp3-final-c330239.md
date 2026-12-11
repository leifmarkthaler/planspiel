# ADEMP 3 - action-level intervention effects - final3

Protocol: docs/validation/ademp3.md (revision 3). 5000 repetitions, 2000 resamples, 325.1 s. Adequacy threshold 0.9308; null rejection limit 0.0692. Engine c330239c87d8.

Decision 1 - the interval per estimand (adequate at S = 30 and 100 in every setting):

- I:recipient: percentile (mean width 0.1893)
- I:sys_patient: percentile (mean width 0.0361)
- I:sys_world: descriptive - no method adequate at S = 30 and 100
- I:total: percentile (mean width 0.1893)
- M:branch_weighted: descriptive - no method adequate at S = 30 and 100
- M:seed_weighted: percentile (mean width 0.1051)
- N:recipient: percentile (mean width 0.1890)
- N:sys_patient: descriptive - no method adequate at S = 30 and 100
- N:sys_world: descriptive - no method adequate at S = 30 and 100
- N:total: percentile (mean width 0.1890)
- R:applied_recipient: descriptive - no method adequate at S = 30 and 100
- R:applied_sys_patient: descriptive - no method adequate at S = 30 and 100
- R:applied_sys_world: descriptive - no method adequate at S = 30 and 100
- R:recipient: descriptive - no method adequate at S = 30 and 100
- R:sys_patient: descriptive - no method adequate at S = 30 and 100
- R:sys_world: descriptive - no method adequate at S = 30 and 100
- R:total: descriptive - no method adequate at S = 30 and 100
- S:peer: percentile (mean width 0.1894)
- S:recipient: percentile (mean width 0.1889)
- S:sys_patient: percentile (mean width 0.0254)
- S:sys_world: t (mean width 0.0397)
- S:total: percentile (mean width 0.2718)
- Z:recipient: percentile (mean width 0.2052)
- Z:sys_patient: percentile (mean width 0.0385)
- Z:sys_world: t (mean width 0.0597)
- Z:total: percentile (mean width 0.2052)

Decision 4 - negative control (M-d0.8-K8-S100): branch bootstrap coverage 0.8570 - detected; within-seed correlation 0.11483320152230514, variance inflation 1.8519214558948591.
Structural zeros exact in every repetition: True.

| setting | estimand | method | truth | bias (MCSE) | coverage (uncond.) | width | failures | rejection |
|---|---|---|---|---|---|---|---|---|
| I-equal-S10 | recipient | percentile | -0.15 | -0.0021 (0.0016) | 0.7902 | 0.3487 | 0 |  |
| I-equal-S10 | recipient | t | -0.15 | -0.0021 (0.0016) | 0.7988 | 0.4516 | 0 |  |
| I-equal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-equal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-equal-S10 | total | percentile | -0.15 | -0.0021 (0.0016) | 0.7902 | 0.3487 | 0 |  |
| I-equal-S10 | total | t | -0.15 | -0.0021 (0.0016) | 0.7988 | 0.4516 | 0 |  |
| I-equal-S10 | sys_world | percentile | -0.03 | -0.0004 (0.0003) | 0.7902 | 0.0697 | 0 |  |
| I-equal-S10 | sys_world | t | -0.03 | -0.0004 (0.0003) | 0.7988 | 0.0903 | 0 |  |
| I-equal-S10 | sys_patient | percentile | -0.03 | -0.0004 (0.0003) | 0.7902 | 0.0697 | 0 |  |
| I-equal-S10 | sys_patient | t | -0.03 | -0.0004 (0.0003) | 0.7988 | 0.0903 | 0 |  |
| I-equal-S30 | recipient | percentile | -0.15 | +0.0005 (0.0009) | 0.9396 | 0.2407 | 0 |  |
| I-equal-S30 | recipient | t | -0.15 | +0.0005 (0.0009) | 0.9418 | 0.2609 | 0 |  |
| I-equal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-equal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-equal-S30 | total | percentile | -0.15 | +0.0005 (0.0009) | 0.9396 | 0.2407 | 0 |  |
| I-equal-S30 | total | t | -0.15 | +0.0005 (0.0009) | 0.9418 | 0.2609 | 0 |  |
| I-equal-S30 | sys_world | percentile | -0.03 | +0.0001 (0.0002) | 0.9396 | 0.0481 | 0 |  |
| I-equal-S30 | sys_world | t | -0.03 | +0.0001 (0.0002) | 0.9418 | 0.0522 | 0 |  |
| I-equal-S30 | sys_patient | percentile | -0.03 | +0.0001 (0.0002) | 0.9396 | 0.0481 | 0 |  |
| I-equal-S30 | sys_patient | t | -0.03 | +0.0001 (0.0002) | 0.9418 | 0.0522 | 0 |  |
| I-equal-S100 | recipient | percentile | -0.15 | +0.0003 (0.0005) | 0.9638 | 0.1372 | 0 |  |
| I-equal-S100 | recipient | t | -0.15 | +0.0003 (0.0005) | 0.9348 | 0.1409 | 0 |  |
| I-equal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-equal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-equal-S100 | total | percentile | -0.15 | +0.0003 (0.0005) | 0.9638 | 0.1372 | 0 |  |
| I-equal-S100 | total | t | -0.15 | +0.0003 (0.0005) | 0.9348 | 0.1409 | 0 |  |
| I-equal-S100 | sys_world | percentile | -0.03 | +0.0001 (0.0001) | 0.9620 | 0.0274 | 0 |  |
| I-equal-S100 | sys_world | t | -0.03 | +0.0001 (0.0001) | 0.9348 | 0.0282 | 0 |  |
| I-equal-S100 | sys_patient | percentile | -0.03 | +0.0001 (0.0001) | 0.9638 | 0.0274 | 0 |  |
| I-equal-S100 | sys_patient | t | -0.03 | +0.0001 (0.0001) | 0.9348 | 0.0282 | 0 |  |
| I-unequal-S10 | recipient | percentile | -0.15 | +0.0001 (0.0016) | 0.7904 | 0.3454 | 0 |  |
| I-unequal-S10 | recipient | t | -0.15 | +0.0001 (0.0016) | 0.7984 | 0.4490 | 0 |  |
| I-unequal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-unequal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-unequal-S10 | total | percentile | -0.15 | +0.0001 (0.0016) | 0.7904 | 0.3454 | 0 |  |
| I-unequal-S10 | total | t | -0.15 | +0.0001 (0.0016) | 0.7984 | 0.4490 | 0 |  |
| I-unequal-S10 | sys_world | percentile | -0.045 | +0.0000 (0.0006) | 0.6176 | 0.1117 | 0 |  |
| I-unequal-S10 | sys_world | t | -0.045 | +0.0000 (0.0006) | 0.6290 | 0.1497 | 0 |  |
| I-unequal-S10 | sys_patient | percentile | -0.025 | -0.0014 (0.0003) | 0.7874 | 0.0719 | 0 |  |
| I-unequal-S10 | sys_patient | t | -0.025 | -0.0014 (0.0003) | 0.7984 | 0.0836 | 0 |  |
| I-unequal-S30 | recipient | percentile | -0.15 | -0.0008 (0.0009) | 0.9458 | 0.2419 | 0 |  |
| I-unequal-S30 | recipient | t | -0.15 | -0.0008 (0.0009) | 0.9482 | 0.2621 | 0 |  |
| I-unequal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-unequal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-unequal-S30 | total | percentile | -0.15 | -0.0008 (0.0009) | 0.9458 | 0.2419 | 0 |  |
| I-unequal-S30 | total | t | -0.15 | -0.0008 (0.0009) | 0.9482 | 0.2621 | 0 |  |
| I-unequal-S30 | sys_world | percentile | -0.045 | -0.0006 (0.0003) | 0.9042 | 0.0863 | 0 |  |
| I-unequal-S30 | sys_world | t | -0.045 | -0.0006 (0.0003) | 0.9114 | 0.0943 | 0 |  |
| I-unequal-S30 | sys_patient | percentile | -0.025 | -0.0005 (0.0002) | 0.9336 | 0.0445 | 0 |  |
| I-unequal-S30 | sys_patient | t | -0.025 | -0.0005 (0.0002) | 0.9254 | 0.0464 | 0 |  |
| I-unequal-S100 | recipient | percentile | -0.15 | -0.0001 (0.0005) | 0.9652 | 0.1374 | 0 |  |
| I-unequal-S100 | recipient | t | -0.15 | -0.0001 (0.0005) | 0.9372 | 0.1411 | 0 |  |
| I-unequal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-unequal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| I-unequal-S100 | total | percentile | -0.15 | -0.0001 (0.0005) | 0.9652 | 0.1374 | 0 |  |
| I-unequal-S100 | total | t | -0.15 | -0.0001 (0.0005) | 0.9372 | 0.1411 | 0 |  |
| I-unequal-S100 | sys_world | percentile | -0.045 | +0.0000 (0.0002) | 0.9390 | 0.0505 | 0 |  |
| I-unequal-S100 | sys_world | t | -0.045 | +0.0000 (0.0002) | 0.9280 | 0.0518 | 0 |  |
| I-unequal-S100 | sys_patient | percentile | -0.025 | -0.0002 (0.0001) | 0.9442 | 0.0242 | 0 |  |
| I-unequal-S100 | sys_patient | t | -0.025 | -0.0002 (0.0001) | 0.9414 | 0.0246 | 0 |  |
| S-equal-S10 | recipient | percentile | 0.15 | +0.0000 (0.0016) | 0.7946 | 0.3466 | 0 |  |
| S-equal-S10 | recipient | t | 0.15 | +0.0000 (0.0016) | 0.8038 | 0.4508 | 0 |  |
| S-equal-S10 | peer | percentile | -0.15 | -0.0017 (0.0016) | 0.7990 | 0.3491 | 0 |  |
| S-equal-S10 | peer | t | -0.15 | -0.0017 (0.0016) | 0.8090 | 0.4545 | 0 |  |
| S-equal-S10 | total | percentile | 0 | -0.0017 (0.0023) | 0.9596 | 0.5434 | 0 | 0.0404 |
| S-equal-S10 | total | t | 0 | -0.0017 (0.0023) | 0.9742 | 0.6815 | 0 | 0.0258 |
| S-equal-S10 | sys_world | percentile | 0 | -0.0002 (0.0002) | 0.9596 | 0.0543 | 0 | 0.0404 |
| S-equal-S10 | sys_world | t | 0 | -0.0002 (0.0002) | 0.9742 | 0.0682 | 0 | 0.0258 |
| S-equal-S10 | sys_patient | percentile | 0 | -0.0002 (0.0002) | 0.9596 | 0.0543 | 0 | 0.0404 |
| S-equal-S10 | sys_patient | t | 0 | -0.0002 (0.0002) | 0.9742 | 0.0682 | 0 | 0.0258 |
| S-equal-S30 | recipient | percentile | 0.15 | -0.0005 (0.0009) | 0.9474 | 0.2408 | 0 |  |
| S-equal-S30 | recipient | t | 0.15 | -0.0005 (0.0009) | 0.9488 | 0.2609 | 0 |  |
| S-equal-S30 | peer | percentile | -0.15 | -0.0022 (0.0009) | 0.9392 | 0.2427 | 0 |  |
| S-equal-S30 | peer | t | -0.15 | -0.0022 (0.0009) | 0.9414 | 0.2630 | 0 |  |
| S-equal-S30 | total | percentile | 0 | -0.0027 (0.0013) | 0.9524 | 0.3493 | 0 | 0.0476 |
| S-equal-S30 | total | t | 0 | -0.0027 (0.0013) | 0.9556 | 0.3740 | 0 | 0.0444 |
| S-equal-S30 | sys_world | percentile | 0 | -0.0003 (0.0001) | 0.9512 | 0.0349 | 0 | 0.0488 |
| S-equal-S30 | sys_world | t | 0 | -0.0003 (0.0001) | 0.9556 | 0.0374 | 0 | 0.0444 |
| S-equal-S30 | sys_patient | percentile | 0 | -0.0003 (0.0001) | 0.9524 | 0.0349 | 0 | 0.0476 |
| S-equal-S30 | sys_patient | t | 0 | -0.0003 (0.0001) | 0.9556 | 0.0374 | 0 | 0.0444 |
| S-equal-S100 | recipient | percentile | 0.15 | +0.0005 (0.0005) | 0.9580 | 0.1377 | 0 |  |
| S-equal-S100 | recipient | t | 0.15 | +0.0005 (0.0005) | 0.9306 | 0.1412 | 0 |  |
| S-equal-S100 | peer | percentile | -0.15 | +0.0004 (0.0005) | 0.9638 | 0.1373 | 0 |  |
| S-equal-S100 | peer | t | -0.15 | +0.0004 (0.0005) | 0.9344 | 0.1409 | 0 |  |
| S-equal-S100 | total | percentile | 0 | +0.0009 (0.0007) | 0.9552 | 0.1955 | 0 | 0.0448 |
| S-equal-S100 | total | t | 0 | +0.0009 (0.0007) | 0.9452 | 0.1997 | 0 | 0.0548 |
| S-equal-S100 | sys_world | percentile | 0 | +0.0001 (0.0001) | 0.9486 | 0.0196 | 0 | 0.0514 |
| S-equal-S100 | sys_world | t | 0 | +0.0001 (0.0001) | 0.9452 | 0.0200 | 0 | 0.0548 |
| S-equal-S100 | sys_patient | percentile | 0 | +0.0001 (0.0001) | 0.9552 | 0.0196 | 0 | 0.0448 |
| S-equal-S100 | sys_patient | t | 0 | +0.0001 (0.0001) | 0.9452 | 0.0200 | 0 | 0.0548 |
| S-unequal-S10 | recipient | percentile | 0.15 | +0.0008 (0.0016) | 0.7918 | 0.3474 | 0 |  |
| S-unequal-S10 | recipient | t | 0.15 | +0.0008 (0.0016) | 0.8008 | 0.4509 | 0 |  |
| S-unequal-S10 | peer | percentile | -0.15 | +0.0016 (0.0016) | 0.7942 | 0.3441 | 0 |  |
| S-unequal-S10 | peer | t | -0.15 | +0.0016 (0.0016) | 0.8026 | 0.4485 | 0 |  |
| S-unequal-S10 | total | percentile | 0 | +0.0024 (0.0023) | 0.9622 | 0.5413 | 0 | 0.0378 |
| S-unequal-S10 | total | t | 0 | +0.0024 (0.0023) | 0.9786 | 0.6780 | 0 | 0.0214 |
| S-unequal-S10 | sys_world | percentile | 0 | +0.0006 (0.0004) | 0.9576 | 0.0897 | 0 | 0.0424 |
| S-unequal-S10 | sys_world | t | 0 | +0.0006 (0.0004) | 0.9950 | 0.1136 | 0 | 0.005 |
| S-unequal-S10 | sys_patient | percentile | 0 | +0.0003 (0.0002) | 0.9622 | 0.0548 | 0 | 0.0378 |
| S-unequal-S10 | sys_patient | t | 0 | +0.0003 (0.0002) | 0.9828 | 0.0611 | 0 | 0.0172 |
| S-unequal-S30 | recipient | percentile | 0.15 | -0.0006 (0.0009) | 0.9340 | 0.2402 | 0 |  |
| S-unequal-S30 | recipient | t | 0.15 | -0.0006 (0.0009) | 0.9354 | 0.2606 | 0 |  |
| S-unequal-S30 | peer | percentile | -0.15 | +0.0004 (0.0009) | 0.9382 | 0.2401 | 0 |  |
| S-unequal-S30 | peer | t | -0.15 | +0.0004 (0.0009) | 0.9400 | 0.2606 | 0 |  |
| S-unequal-S30 | total | percentile | 0 | -0.0002 (0.0013) | 0.9550 | 0.3471 | 0 | 0.045 |
| S-unequal-S30 | total | t | 0 | -0.0002 (0.0013) | 0.9582 | 0.3711 | 0 | 0.0418 |
| S-unequal-S30 | sys_world | percentile | 0 | -0.0001 (0.0002) | 0.9136 | 0.0618 | 0 | 0.0864 |
| S-unequal-S30 | sys_world | t | 0 | -0.0001 (0.0002) | 0.9614 | 0.0658 | 0 | 0.0386 |
| S-unequal-S30 | sys_patient | percentile | 0 | -0.0000 (0.0001) | 0.9550 | 0.0307 | 0 | 0.045 |
| S-unequal-S30 | sys_patient | t | 0 | -0.0000 (0.0001) | 0.9608 | 0.0316 | 0 | 0.0392 |
| S-unequal-S100 | recipient | percentile | 0.15 | -0.0008 (0.0005) | 0.9580 | 0.1370 | 0 |  |
| S-unequal-S100 | recipient | t | 0.15 | -0.0008 (0.0005) | 0.9302 | 0.1406 | 0 |  |
| S-unequal-S100 | peer | percentile | -0.15 | +0.0002 (0.0005) | 0.9592 | 0.1373 | 0 |  |
| S-unequal-S100 | peer | t | -0.15 | +0.0002 (0.0005) | 0.9314 | 0.1409 | 0 |  |
| S-unequal-S100 | total | percentile | 0 | -0.0006 (0.0007) | 0.9542 | 0.1953 | 0 | 0.0458 |
| S-unequal-S100 | total | t | 0 | -0.0006 (0.0007) | 0.9458 | 0.1994 | 0 | 0.0542 |
| S-unequal-S100 | sys_world | percentile | 0 | -0.0001 (0.0001) | 0.9372 | 0.0352 | 0 | 0.0628 |
| S-unequal-S100 | sys_world | t | 0 | -0.0001 (0.0001) | 0.9472 | 0.0358 | 0 | 0.0528 |
| S-unequal-S100 | sys_patient | percentile | 0 | -0.0001 (0.0001) | 0.9542 | 0.0166 | 0 | 0.0458 |
| S-unequal-S100 | sys_patient | t | 0 | -0.0001 (0.0001) | 0.9508 | 0.0167 | 0 | 0.0492 |
| N-equal-S10 | recipient | percentile | 0.15 | +0.0022 (0.0016) | 0.7978 | 0.3515 | 0 |  |
| N-equal-S10 | recipient | t | 0.15 | +0.0022 (0.0016) | 0.8076 | 0.4554 | 0 |  |
| N-equal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-equal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-equal-S10 | total | percentile | 0.15 | +0.0022 (0.0016) | 0.7978 | 0.3515 | 0 |  |
| N-equal-S10 | total | t | 0.15 | +0.0022 (0.0016) | 0.8076 | 0.4554 | 0 |  |
| N-equal-S10 | sys_world | percentile | 0.015 | +0.0002 (0.0002) | 0.7978 | 0.0352 | 0 |  |
| N-equal-S10 | sys_world | t | 0.015 | +0.0002 (0.0002) | 0.8076 | 0.0455 | 0 |  |
| N-equal-S10 | sys_patient | percentile | 0.015 | +0.0002 (0.0002) | 0.7978 | 0.0352 | 0 |  |
| N-equal-S10 | sys_patient | t | 0.015 | +0.0002 (0.0002) | 0.8076 | 0.0455 | 0 |  |
| N-equal-S30 | recipient | percentile | 0.15 | -0.0002 (0.0009) | 0.9408 | 0.2407 | 0 |  |
| N-equal-S30 | recipient | t | 0.15 | -0.0002 (0.0009) | 0.9422 | 0.2607 | 0 |  |
| N-equal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-equal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-equal-S30 | total | percentile | 0.15 | -0.0002 (0.0009) | 0.9408 | 0.2407 | 0 |  |
| N-equal-S30 | total | t | 0.15 | -0.0002 (0.0009) | 0.9422 | 0.2607 | 0 |  |
| N-equal-S30 | sys_world | percentile | 0.015 | -0.0000 (0.0001) | 0.9408 | 0.0241 | 0 |  |
| N-equal-S30 | sys_world | t | 0.015 | -0.0000 (0.0001) | 0.9422 | 0.0261 | 0 |  |
| N-equal-S30 | sys_patient | percentile | 0.015 | -0.0000 (0.0001) | 0.9408 | 0.0241 | 0 |  |
| N-equal-S30 | sys_patient | t | 0.015 | -0.0000 (0.0001) | 0.9422 | 0.0261 | 0 |  |
| N-equal-S100 | recipient | percentile | 0.15 | -0.0002 (0.0005) | 0.9596 | 0.1374 | 0 |  |
| N-equal-S100 | recipient | t | 0.15 | -0.0002 (0.0005) | 0.9280 | 0.1409 | 0 |  |
| N-equal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-equal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-equal-S100 | total | percentile | 0.15 | -0.0002 (0.0005) | 0.9596 | 0.1374 | 0 |  |
| N-equal-S100 | total | t | 0.15 | -0.0002 (0.0005) | 0.9280 | 0.1409 | 0 |  |
| N-equal-S100 | sys_world | percentile | 0.015 | -0.0000 (0.0001) | 0.9576 | 0.0137 | 0 |  |
| N-equal-S100 | sys_world | t | 0.015 | -0.0000 (0.0001) | 0.9280 | 0.0141 | 0 |  |
| N-equal-S100 | sys_patient | percentile | 0.015 | -0.0000 (0.0001) | 0.9596 | 0.0137 | 0 |  |
| N-equal-S100 | sys_patient | t | 0.015 | -0.0000 (0.0001) | 0.9280 | 0.0141 | 0 |  |
| N-unequal-S10 | recipient | percentile | 0.15 | +0.0016 (0.0016) | 0.7984 | 0.3501 | 0 |  |
| N-unequal-S10 | recipient | t | 0.15 | +0.0016 (0.0016) | 0.8082 | 0.4543 | 0 |  |
| N-unequal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-unequal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-unequal-S10 | total | percentile | 0.15 | +0.0016 (0.0016) | 0.7984 | 0.3501 | 0 |  |
| N-unequal-S10 | total | t | 0.15 | +0.0016 (0.0016) | 0.8082 | 0.4543 | 0 |  |
| N-unequal-S10 | sys_world | percentile | 0.0225 | +0.0001 (0.0003) | 0.6130 | 0.0558 | 0 |  |
| N-unequal-S10 | sys_world | t | 0.0225 | +0.0001 (0.0003) | 0.6266 | 0.0747 | 0 |  |
| N-unequal-S10 | sys_patient | percentile | 0.0125 | +0.0009 (0.0002) | 0.7948 | 0.0363 | 0 |  |
| N-unequal-S10 | sys_patient | t | 0.0125 | +0.0009 (0.0002) | 0.8070 | 0.0422 | 0 |  |
| N-unequal-S30 | recipient | percentile | 0.15 | -0.0002 (0.0009) | 0.9390 | 0.2405 | 0 |  |
| N-unequal-S30 | recipient | t | 0.15 | -0.0002 (0.0009) | 0.9406 | 0.2609 | 0 |  |
| N-unequal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-unequal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-unequal-S30 | total | percentile | 0.15 | -0.0002 (0.0009) | 0.9390 | 0.2405 | 0 |  |
| N-unequal-S30 | total | t | 0.15 | -0.0002 (0.0009) | 0.9406 | 0.2609 | 0 |  |
| N-unequal-S30 | sys_world | percentile | 0.0225 | -0.0000 (0.0002) | 0.8936 | 0.0426 | 0 |  |
| N-unequal-S30 | sys_world | t | 0.0225 | -0.0000 (0.0002) | 0.8996 | 0.0465 | 0 |  |
| N-unequal-S30 | sys_patient | percentile | 0.0125 | +0.0001 (0.0001) | 0.9226 | 0.0221 | 0 |  |
| N-unequal-S30 | sys_patient | t | 0.0125 | +0.0001 (0.0001) | 0.9154 | 0.0230 | 0 |  |
| N-unequal-S100 | recipient | percentile | 0.15 | +0.0005 (0.0005) | 0.9588 | 0.1376 | 0 |  |
| N-unequal-S100 | recipient | t | 0.15 | +0.0005 (0.0005) | 0.9314 | 0.1411 | 0 |  |
| N-unequal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-unequal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| N-unequal-S100 | total | percentile | 0.15 | +0.0005 (0.0005) | 0.9588 | 0.1376 | 0 |  |
| N-unequal-S100 | total | t | 0.15 | +0.0005 (0.0005) | 0.9314 | 0.1411 | 0 |  |
| N-unequal-S100 | sys_world | percentile | 0.0225 | +0.0001 (0.0001) | 0.9402 | 0.0253 | 0 |  |
| N-unequal-S100 | sys_world | t | 0.0225 | +0.0001 (0.0001) | 0.9276 | 0.0259 | 0 |  |
| N-unequal-S100 | sys_patient | percentile | 0.0125 | +0.0001 (0.0000) | 0.9414 | 0.0121 | 0 |  |
| N-unequal-S100 | sys_patient | t | 0.0125 | +0.0001 (0.0000) | 0.9398 | 0.0123 | 0 |  |
| R-equal-S10 | recipient | percentile | -0.07 | +0.0000 (0.0011) | 0.5162 | 0.1883 | 0 |  |
| R-equal-S10 | recipient | t | -0.07 | +0.0000 (0.0011) | 0.5240 | 0.2616 | 0 |  |
| R-equal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-equal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-equal-S10 | total | percentile | -0.07 | +0.0000 (0.0011) | 0.5162 | 0.1883 | 0 |  |
| R-equal-S10 | total | t | -0.07 | +0.0000 (0.0011) | 0.5240 | 0.2616 | 0 |  |
| R-equal-S10 | sys_world | percentile | -0.014 | +0.0000 (0.0002) | 0.5162 | 0.0377 | 0 |  |
| R-equal-S10 | sys_world | t | -0.014 | +0.0000 (0.0002) | 0.5240 | 0.0523 | 0 |  |
| R-equal-S10 | sys_patient | percentile | -0.014 | +0.0000 (0.0002) | 0.5162 | 0.0377 | 0 |  |
| R-equal-S10 | sys_patient | t | -0.014 | +0.0000 (0.0002) | 0.5240 | 0.0523 | 0 |  |
| R-equal-S10 | applied_recipient | percentile | -0.116667 | -0.0011 (0.0019) | 0.5186 | 0.3163 | 26 |  |
| R-equal-S10 | applied_recipient | t | -0.116667 | -0.0011 (0.0019) | 0.5220 | 0.5389 | 13 |  |
| R-equal-S10 | applied_sys_world | percentile | -0.0233333 | -0.0002 (0.0004) | 0.5186 | 0.0633 | 26 |  |
| R-equal-S10 | applied_sys_world | t | -0.0233333 | -0.0002 (0.0004) | 0.5220 | 0.1078 | 13 |  |
| R-equal-S10 | applied_sys_patient | percentile | -0.0233333 | -0.0002 (0.0004) | 0.5186 | 0.0633 | 26 |  |
| R-equal-S10 | applied_sys_patient | t | -0.0233333 | -0.0002 (0.0004) | 0.5220 | 0.1078 | 13 |  |
| R-equal-S10 | applied_recipient vs attempted truth | percentile | -0.07 | | 0.5142 | | | |
| R-equal-S10 | applied_recipient vs attempted truth | t | -0.07 | | 0.5218 | | | |
| R-equal-S30 | recipient | percentile | -0.07 | -0.0010 (0.0007) | 0.8842 | 0.1549 | 0 |  |
| R-equal-S30 | recipient | t | -0.07 | -0.0010 (0.0007) | 0.8842 | 0.1757 | 0 |  |
| R-equal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-equal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-equal-S30 | total | percentile | -0.07 | -0.0010 (0.0007) | 0.8842 | 0.1549 | 0 |  |
| R-equal-S30 | total | t | -0.07 | -0.0010 (0.0007) | 0.8842 | 0.1757 | 0 |  |
| R-equal-S30 | sys_world | percentile | -0.014 | -0.0002 (0.0001) | 0.8842 | 0.0310 | 0 |  |
| R-equal-S30 | sys_world | t | -0.014 | -0.0002 (0.0001) | 0.8842 | 0.0351 | 0 |  |
| R-equal-S30 | sys_patient | percentile | -0.014 | -0.0002 (0.0001) | 0.8842 | 0.0310 | 0 |  |
| R-equal-S30 | sys_patient | t | -0.014 | -0.0002 (0.0001) | 0.8842 | 0.0351 | 0 |  |
| R-equal-S30 | applied_recipient | percentile | -0.116667 | -0.0016 (0.0011) | 0.8790 | 0.2596 | 0 |  |
| R-equal-S30 | applied_recipient | t | -0.116667 | -0.0016 (0.0011) | 0.8850 | 0.2982 | 0 |  |
| R-equal-S30 | applied_sys_world | percentile | -0.0233333 | -0.0003 (0.0002) | 0.8790 | 0.0519 | 0 |  |
| R-equal-S30 | applied_sys_world | t | -0.0233333 | -0.0003 (0.0002) | 0.8850 | 0.0596 | 0 |  |
| R-equal-S30 | applied_sys_patient | percentile | -0.0233333 | -0.0003 (0.0002) | 0.8790 | 0.0519 | 0 |  |
| R-equal-S30 | applied_sys_patient | t | -0.0233333 | -0.0003 (0.0002) | 0.8850 | 0.0596 | 0 |  |
| R-equal-S30 | applied_recipient vs attempted truth | percentile | -0.07 | | 0.8450 | | | |
| R-equal-S30 | applied_recipient vs attempted truth | t | -0.07 | | 0.8714 | | | |
| R-equal-S100 | recipient | percentile | -0.07 | +0.0006 (0.0004) | 0.9592 | 0.0959 | 0 |  |
| R-equal-S100 | recipient | t | -0.07 | +0.0006 (0.0004) | 0.9130 | 0.0992 | 0 |  |
| R-equal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-equal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-equal-S100 | total | percentile | -0.07 | +0.0006 (0.0004) | 0.9592 | 0.0959 | 0 |  |
| R-equal-S100 | total | t | -0.07 | +0.0006 (0.0004) | 0.9130 | 0.0992 | 0 |  |
| R-equal-S100 | sys_world | percentile | -0.014 | +0.0001 (0.0001) | 0.9342 | 0.0192 | 0 |  |
| R-equal-S100 | sys_world | t | -0.014 | +0.0001 (0.0001) | 0.9130 | 0.0198 | 0 |  |
| R-equal-S100 | sys_patient | percentile | -0.014 | +0.0001 (0.0001) | 0.9146 | 0.0192 | 0 |  |
| R-equal-S100 | sys_patient | t | -0.014 | +0.0001 (0.0001) | 0.9130 | 0.0198 | 0 |  |
| R-equal-S100 | applied_recipient | percentile | -0.116667 | +0.0010 (0.0006) | 0.9274 | 0.1577 | 0 |  |
| R-equal-S100 | applied_recipient | t | -0.116667 | +0.0010 (0.0006) | 0.9194 | 0.1633 | 0 |  |
| R-equal-S100 | applied_sys_world | percentile | -0.0233333 | +0.0002 (0.0001) | 0.9274 | 0.0315 | 0 |  |
| R-equal-S100 | applied_sys_world | t | -0.0233333 | +0.0002 (0.0001) | 0.9194 | 0.0327 | 0 |  |
| R-equal-S100 | applied_sys_patient | percentile | -0.0233333 | +0.0002 (0.0001) | 0.9274 | 0.0315 | 0 |  |
| R-equal-S100 | applied_sys_patient | t | -0.0233333 | +0.0002 (0.0001) | 0.9194 | 0.0327 | 0 |  |
| R-equal-S100 | applied_recipient vs attempted truth | percentile | -0.07 | | 0.8176 | | | |
| R-equal-S100 | applied_recipient vs attempted truth | t | -0.07 | | 0.8744 | | | |
| R-unequal-S10 | recipient | percentile | -0.07 | -0.0004 (0.0012) | 0.5042 | 0.1873 | 0 |  |
| R-unequal-S10 | recipient | t | -0.07 | -0.0004 (0.0012) | 0.5134 | 0.2589 | 0 |  |
| R-unequal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-unequal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-unequal-S10 | total | percentile | -0.07 | -0.0004 (0.0012) | 0.5042 | 0.1873 | 0 |  |
| R-unequal-S10 | total | t | -0.07 | -0.0004 (0.0012) | 0.5134 | 0.2589 | 0 |  |
| R-unequal-S10 | sys_world | percentile | -0.021 | -0.0004 (0.0004) | 0.5112 | 0.0587 | 0 |  |
| R-unequal-S10 | sys_world | t | -0.021 | -0.0004 (0.0004) | 0.5138 | 0.0828 | 0 |  |
| R-unequal-S10 | sys_patient | percentile | -0.0116667 | -0.0007 (0.0002) | 0.5054 | 0.0388 | 0 |  |
| R-unequal-S10 | sys_patient | t | -0.0116667 | -0.0007 (0.0002) | 0.5138 | 0.0472 | 0 |  |
| R-unequal-S10 | applied_recipient | percentile | -0.116667 | -0.0004 (0.0019) | 0.5074 | 0.3132 | 20 |  |
| R-unequal-S10 | applied_recipient | t | -0.116667 | -0.0004 (0.0019) | 0.5130 | 0.5376 | 10 |  |
| R-unequal-S10 | applied_sys_world | percentile | -0.035 | -0.0006 (0.0007) | 0.5042 | 0.0996 | 20 |  |
| R-unequal-S10 | applied_sys_world | t | -0.035 | -0.0006 (0.0007) | 0.5120 | 0.1728 | 10 |  |
| R-unequal-S10 | applied_sys_patient | percentile | -0.0194444 | -0.0022 (0.0004) | 0.5084 | 0.0791 | 20 |  |
| R-unequal-S10 | applied_sys_patient | t | -0.0194444 | -0.0022 (0.0004) | 0.5116 | 0.1073 | 10 |  |
| R-unequal-S10 | applied_recipient vs attempted truth | percentile | -0.07 | | 0.5034 | | | |
| R-unequal-S10 | applied_recipient vs attempted truth | t | -0.07 | | 0.5118 | | | |
| R-unequal-S30 | recipient | percentile | -0.07 | +0.0003 (0.0007) | 0.8868 | 0.1531 | 0 |  |
| R-unequal-S30 | recipient | t | -0.07 | +0.0003 (0.0007) | 0.8868 | 0.1744 | 0 |  |
| R-unequal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-unequal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-unequal-S30 | total | percentile | -0.07 | +0.0003 (0.0007) | 0.8868 | 0.1531 | 0 |  |
| R-unequal-S30 | total | t | -0.07 | +0.0003 (0.0007) | 0.8868 | 0.1744 | 0 |  |
| R-unequal-S30 | sys_world | percentile | -0.021 | +0.0000 (0.0002) | 0.6724 | 0.0504 | 0 |  |
| R-unequal-S30 | sys_world | t | -0.021 | +0.0000 (0.0002) | 0.6886 | 0.0584 | 0 |  |
| R-unequal-S30 | sys_patient | percentile | -0.0116667 | -0.0001 (0.0001) | 0.8840 | 0.0280 | 0 |  |
| R-unequal-S30 | sys_patient | t | -0.0116667 | -0.0001 (0.0001) | 0.8894 | 0.0302 | 0 |  |
| R-unequal-S30 | applied_recipient | percentile | -0.116667 | +0.0003 (0.0011) | 0.8824 | 0.2582 | 0 |  |
| R-unequal-S30 | applied_recipient | t | -0.116667 | +0.0003 (0.0011) | 0.8874 | 0.2974 | 0 |  |
| R-unequal-S30 | applied_sys_world | percentile | -0.035 | +0.0000 (0.0004) | 0.6814 | 0.0856 | 0 |  |
| R-unequal-S30 | applied_sys_world | t | -0.035 | +0.0000 (0.0004) | 0.6862 | 0.1001 | 0 |  |
| R-unequal-S30 | applied_sys_patient | percentile | -0.0194444 | -0.0005 (0.0002) | 0.8816 | 0.0488 | 0 |  |
| R-unequal-S30 | applied_sys_patient | t | -0.0194444 | -0.0005 (0.0002) | 0.8860 | 0.0530 | 0 |  |
| R-unequal-S30 | applied_recipient vs attempted truth | percentile | -0.07 | | 0.8532 | | | |
| R-unequal-S30 | applied_recipient vs attempted truth | t | -0.07 | | 0.8774 | | | |
| R-unequal-S100 | recipient | percentile | -0.07 | +0.0006 (0.0004) | 0.9616 | 0.0962 | 0 |  |
| R-unequal-S100 | recipient | t | -0.07 | +0.0006 (0.0004) | 0.9078 | 0.0992 | 0 |  |
| R-unequal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-unequal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| R-unequal-S100 | total | percentile | -0.07 | +0.0006 (0.0004) | 0.9616 | 0.0962 | 0 |  |
| R-unequal-S100 | total | t | -0.07 | +0.0006 (0.0004) | 0.9078 | 0.0992 | 0 |  |
| R-unequal-S100 | sys_world | percentile | -0.021 | +0.0003 (0.0001) | 0.9096 | 0.0342 | 0 |  |
| R-unequal-S100 | sys_world | t | -0.021 | +0.0003 (0.0001) | 0.8786 | 0.0353 | 0 |  |
| R-unequal-S100 | sys_patient | percentile | -0.0116667 | +0.0001 (0.0001) | 0.9250 | 0.0166 | 0 |  |
| R-unequal-S100 | sys_patient | t | -0.0116667 | +0.0001 (0.0001) | 0.9168 | 0.0169 | 0 |  |
| R-unequal-S100 | applied_recipient | percentile | -0.116667 | +0.0011 (0.0006) | 0.9244 | 0.1577 | 0 |  |
| R-unequal-S100 | applied_recipient | t | -0.116667 | +0.0011 (0.0006) | 0.9154 | 0.1631 | 0 |  |
| R-unequal-S100 | applied_sys_world | percentile | -0.035 | +0.0006 (0.0002) | 0.9062 | 0.0563 | 0 |  |
| R-unequal-S100 | applied_sys_world | t | -0.035 | +0.0006 (0.0002) | 0.8928 | 0.0585 | 0 |  |
| R-unequal-S100 | applied_sys_patient | percentile | -0.0194444 | +0.0001 (0.0001) | 0.9280 | 0.0276 | 0 |  |
| R-unequal-S100 | applied_sys_patient | t | -0.0194444 | +0.0001 (0.0001) | 0.9210 | 0.0282 | 0 |  |
| R-unequal-S100 | applied_recipient vs attempted truth | percentile | -0.07 | | 0.8248 | | | |
| R-unequal-S100 | applied_recipient vs attempted truth | t | -0.07 | | 0.8782 | | | |
| Z-equal-S10 | recipient | percentile | 0 | -0.0021 (0.0017) | 0.9876 | 0.3688 | 0 | 0.0124 |
| Z-equal-S10 | recipient | t | 0 | -0.0021 (0.0017) | 0.9940 | 0.4758 | 0 | 0.006 |
| Z-equal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-equal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-equal-S10 | total | percentile | 0 | -0.0021 (0.0017) | 0.9876 | 0.3688 | 0 | 0.0124 |
| Z-equal-S10 | total | t | 0 | -0.0021 (0.0017) | 0.9940 | 0.4758 | 0 | 0.006 |
| Z-equal-S10 | sys_world | percentile | 0 | -0.0004 (0.0003) | 0.9876 | 0.0738 | 0 | 0.0124 |
| Z-equal-S10 | sys_world | t | 0 | -0.0004 (0.0003) | 0.9940 | 0.0952 | 0 | 0.006 |
| Z-equal-S10 | sys_patient | percentile | 0 | -0.0004 (0.0003) | 0.9876 | 0.0738 | 0 | 0.0124 |
| Z-equal-S10 | sys_patient | t | 0 | -0.0004 (0.0003) | 0.9940 | 0.0952 | 0 | 0.006 |
| Z-equal-S30 | recipient | percentile | 0 | -0.0003 (0.0010) | 0.9512 | 0.2610 | 0 | 0.0488 |
| Z-equal-S30 | recipient | t | 0 | -0.0003 (0.0010) | 0.9516 | 0.2812 | 0 | 0.0484 |
| Z-equal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-equal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-equal-S30 | total | percentile | 0 | -0.0003 (0.0010) | 0.9512 | 0.2610 | 0 | 0.0488 |
| Z-equal-S30 | total | t | 0 | -0.0003 (0.0010) | 0.9516 | 0.2812 | 0 | 0.0484 |
| Z-equal-S30 | sys_world | percentile | 0 | -0.0001 (0.0002) | 0.9510 | 0.0522 | 0 | 0.049 |
| Z-equal-S30 | sys_world | t | 0 | -0.0001 (0.0002) | 0.9516 | 0.0562 | 0 | 0.0484 |
| Z-equal-S30 | sys_patient | percentile | 0 | -0.0001 (0.0002) | 0.9512 | 0.0522 | 0 | 0.0488 |
| Z-equal-S30 | sys_patient | t | 0 | -0.0001 (0.0002) | 0.9516 | 0.0562 | 0 | 0.0484 |
| Z-equal-S100 | recipient | percentile | 0 | -0.0002 (0.0005) | 0.9588 | 0.1498 | 0 | 0.0412 |
| Z-equal-S100 | recipient | t | 0 | -0.0002 (0.0005) | 0.9552 | 0.1531 | 0 | 0.0448 |
| Z-equal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-equal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-equal-S100 | total | percentile | 0 | -0.0002 (0.0005) | 0.9588 | 0.1498 | 0 | 0.0412 |
| Z-equal-S100 | total | t | 0 | -0.0002 (0.0005) | 0.9552 | 0.1531 | 0 | 0.0448 |
| Z-equal-S100 | sys_world | percentile | 0 | -0.0000 (0.0001) | 0.9558 | 0.0300 | 0 | 0.0442 |
| Z-equal-S100 | sys_world | t | 0 | -0.0000 (0.0001) | 0.9552 | 0.0306 | 0 | 0.0448 |
| Z-equal-S100 | sys_patient | percentile | 0 | -0.0000 (0.0001) | 0.9588 | 0.0300 | 0 | 0.0412 |
| Z-equal-S100 | sys_patient | t | 0 | -0.0000 (0.0001) | 0.9552 | 0.0306 | 0 | 0.0448 |
| Z-unequal-S10 | recipient | percentile | 0 | -0.0007 (0.0017) | 0.9888 | 0.3731 | 0 | 0.0112 |
| Z-unequal-S10 | recipient | t | 0 | -0.0007 (0.0017) | 0.9960 | 0.4833 | 0 | 0.004 |
| Z-unequal-S10 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-unequal-S10 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-unequal-S10 | total | percentile | 0 | -0.0007 (0.0017) | 0.9888 | 0.3731 | 0 | 0.0112 |
| Z-unequal-S10 | total | t | 0 | -0.0007 (0.0017) | 0.9960 | 0.4833 | 0 | 0.004 |
| Z-unequal-S10 | sys_world | percentile | 0 | -0.0004 (0.0006) | 0.9884 | 0.1194 | 0 | 0.0116 |
| Z-unequal-S10 | sys_world | t | 0 | -0.0004 (0.0006) | 0.9996 | 0.1570 | 0 | 0.0004 |
| Z-unequal-S10 | sys_patient | percentile | 0 | -0.0002 (0.0003) | 0.9888 | 0.0750 | 0 | 0.0112 |
| Z-unequal-S10 | sys_patient | t | 0 | -0.0002 (0.0003) | 0.9968 | 0.0865 | 0 | 0.0032 |
| Z-unequal-S30 | recipient | percentile | 0 | -0.0003 (0.0010) | 0.9540 | 0.2612 | 0 | 0.046 |
| Z-unequal-S30 | recipient | t | 0 | -0.0003 (0.0010) | 0.9556 | 0.2810 | 0 | 0.0444 |
| Z-unequal-S30 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-unequal-S30 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-unequal-S30 | total | percentile | 0 | -0.0003 (0.0010) | 0.9540 | 0.2612 | 0 | 0.046 |
| Z-unequal-S30 | total | t | 0 | -0.0003 (0.0010) | 0.9556 | 0.2810 | 0 | 0.0444 |
| Z-unequal-S30 | sys_world | percentile | 0 | +0.0003 (0.0004) | 0.9352 | 0.0908 | 0 | 0.0648 |
| Z-unequal-S30 | sys_world | t | 0 | +0.0003 (0.0004) | 0.9818 | 0.0978 | 0 | 0.0182 |
| Z-unequal-S30 | sys_patient | percentile | 0 | -0.0001 (0.0002) | 0.9540 | 0.0464 | 0 | 0.046 |
| Z-unequal-S30 | sys_patient | t | 0 | -0.0001 (0.0002) | 0.9684 | 0.0480 | 0 | 0.0316 |
| Z-unequal-S100 | recipient | percentile | 0 | -0.0010 (0.0005) | 0.9554 | 0.1488 | 0 | 0.0446 |
| Z-unequal-S100 | recipient | t | 0 | -0.0010 (0.0005) | 0.9526 | 0.1520 | 0 | 0.0474 |
| Z-unequal-S100 | peer | percentile | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-unequal-S100 | peer | t | 0 | +0.0000 (0.0000) | 1.0000 | 0.0000 | 0 |  |
| Z-unequal-S100 | total | percentile | 0 | -0.0010 (0.0005) | 0.9554 | 0.1488 | 0 | 0.0446 |
| Z-unequal-S100 | total | t | 0 | -0.0010 (0.0005) | 0.9526 | 0.1520 | 0 | 0.0474 |
| Z-unequal-S100 | sys_world | percentile | 0 | -0.0004 (0.0002) | 0.9298 | 0.0533 | 0 | 0.0702 |
| Z-unequal-S100 | sys_world | t | 0 | -0.0004 (0.0002) | 0.9494 | 0.0542 | 0 | 0.0506 |
| Z-unequal-S100 | sys_patient | percentile | 0 | -0.0002 (0.0001) | 0.9554 | 0.0252 | 0 | 0.0446 |
| Z-unequal-S100 | sys_patient | t | 0 | -0.0002 (0.0001) | 0.9532 | 0.0255 | 0 | 0.0468 |
| M-d0.5-equal-S10 | branch_weighted | percentile | -0.15 | -0.0004 (0.0008) | 0.9310 | 0.2127 | 0 |  |
| M-d0.5-equal-S10 | branch_weighted | t | -0.15 | -0.0004 (0.0008) | 0.9376 | 0.2624 | 0 |  |
| M-d0.5-equal-S10 | branch_weighted | branch_bootstrap | -0.15 | -0.0004 (0.0008) | 0.9288 | 0.2115 | 0 |  |
| M-d0.5-equal-S10 | seed_weighted | percentile | -0.15 | -0.0004 (0.0008) | 0.9310 | 0.2127 | 0 |  |
| M-d0.5-equal-S10 | seed_weighted | t | -0.15 | -0.0004 (0.0008) | 0.9376 | 0.2624 | 0 |  |
| M-d0.5-equal-S30 | branch_weighted | percentile | -0.15 | +0.0008 (0.0005) | 0.9450 | 0.1312 | 0 |  |
| M-d0.5-equal-S30 | branch_weighted | t | -0.15 | +0.0008 (0.0005) | 0.9372 | 0.1403 | 0 |  |
| M-d0.5-equal-S30 | branch_weighted | branch_bootstrap | -0.15 | +0.0008 (0.0005) | 0.9428 | 0.1253 | 0 |  |
| M-d0.5-equal-S30 | seed_weighted | percentile | -0.15 | +0.0008 (0.0005) | 0.9450 | 0.1312 | 0 |  |
| M-d0.5-equal-S30 | seed_weighted | t | -0.15 | +0.0008 (0.0005) | 0.9372 | 0.1403 | 0 |  |
| M-d0.5-equal-S100 | branch_weighted | percentile | -0.15 | -0.0002 (0.0003) | 0.9522 | 0.0736 | 0 |  |
| M-d0.5-equal-S100 | branch_weighted | t | -0.15 | -0.0002 (0.0003) | 0.9466 | 0.0752 | 0 |  |
| M-d0.5-equal-S100 | branch_weighted | branch_bootstrap | -0.15 | -0.0002 (0.0003) | 0.9416 | 0.0695 | 0 |  |
| M-d0.5-equal-S100 | seed_weighted | percentile | -0.15 | -0.0002 (0.0003) | 0.9522 | 0.0736 | 0 |  |
| M-d0.5-equal-S100 | seed_weighted | t | -0.15 | -0.0002 (0.0003) | 0.9466 | 0.0752 | 0 |  |
| M-d0.5-unequal-S10 | branch_weighted | percentile | -0.15 | +0.0003 (0.0008) | 0.8842 | 0.2039 | 0 |  |
| M-d0.5-unequal-S10 | branch_weighted | t | -0.15 | +0.0003 (0.0008) | 0.9110 | 0.2421 | 0 |  |
| M-d0.5-unequal-S10 | branch_weighted | branch_bootstrap | -0.15 | +0.0003 (0.0008) | 0.8984 | 0.1922 | 0 |  |
| M-d0.5-unequal-S10 | seed_weighted | percentile | -0.15 | -0.0002 (0.0009) | 0.8948 | 0.2299 | 0 |  |
| M-d0.5-unequal-S10 | seed_weighted | t | -0.15 | -0.0002 (0.0009) | 0.9056 | 0.2850 | 0 |  |
| M-d0.5-unequal-S30 | branch_weighted | percentile | -0.15 | -0.0003 (0.0005) | 0.9268 | 0.1234 | 0 |  |
| M-d0.5-unequal-S30 | branch_weighted | t | -0.15 | -0.0003 (0.0005) | 0.9324 | 0.1307 | 0 |  |
| M-d0.5-unequal-S30 | branch_weighted | branch_bootstrap | -0.15 | -0.0003 (0.0005) | 0.9116 | 0.1134 | 0 |  |
| M-d0.5-unequal-S30 | seed_weighted | percentile | -0.15 | +0.0001 (0.0005) | 0.9342 | 0.1432 | 0 |  |
| M-d0.5-unequal-S30 | seed_weighted | t | -0.15 | +0.0001 (0.0005) | 0.9338 | 0.1530 | 0 |  |
| M-d0.5-unequal-S100 | branch_weighted | percentile | -0.15 | +0.0003 (0.0003) | 0.9372 | 0.0693 | 0 |  |
| M-d0.5-unequal-S100 | branch_weighted | t | -0.15 | +0.0003 (0.0003) | 0.9398 | 0.0706 | 0 |  |
| M-d0.5-unequal-S100 | branch_weighted | branch_bootstrap | -0.15 | +0.0003 (0.0003) | 0.9110 | 0.0622 | 0 |  |
| M-d0.5-unequal-S100 | seed_weighted | percentile | -0.15 | +0.0003 (0.0003) | 0.9438 | 0.0808 | 0 |  |
| M-d0.5-unequal-S100 | seed_weighted | t | -0.15 | +0.0003 (0.0003) | 0.9438 | 0.0825 | 0 |  |
| M-d0.5-informative-S10 | branch_weighted | percentile | -0.195 | +0.0050 (0.0008) | 0.8668 | 0.2039 | 0 |  |
| M-d0.5-informative-S10 | branch_weighted | t | -0.195 | +0.0050 (0.0008) | 0.9164 | 0.2422 | 0 |  |
| M-d0.5-informative-S10 | branch_weighted | branch_bootstrap | -0.195 | +0.0050 (0.0008) | 0.9184 | 0.2126 | 0 |  |
| M-d0.5-informative-S10 | seed_weighted | percentile | -0.15 | +0.0014 (0.0008) | 0.9036 | 0.2048 | 0 |  |
| M-d0.5-informative-S10 | seed_weighted | t | -0.15 | +0.0014 (0.0008) | 0.9210 | 0.2526 | 0 |  |
| M-d0.5-informative-S30 | branch_weighted | percentile | -0.195 | +0.0013 (0.0005) | 0.9232 | 0.1258 | 0 |  |
| M-d0.5-informative-S30 | branch_weighted | t | -0.195 | +0.0013 (0.0005) | 0.9364 | 0.1332 | 0 |  |
| M-d0.5-informative-S30 | branch_weighted | branch_bootstrap | -0.195 | +0.0013 (0.0005) | 0.9370 | 0.1257 | 0 |  |
| M-d0.5-informative-S30 | seed_weighted | percentile | -0.15 | +0.0003 (0.0005) | 0.9382 | 0.1274 | 0 |  |
| M-d0.5-informative-S30 | seed_weighted | t | -0.15 | +0.0003 (0.0005) | 0.9394 | 0.1360 | 0 |  |
| M-d0.5-informative-S100 | branch_weighted | percentile | -0.195 | +0.0005 (0.0003) | 0.9414 | 0.0703 | 0 |  |
| M-d0.5-informative-S100 | branch_weighted | t | -0.195 | +0.0005 (0.0003) | 0.9466 | 0.0716 | 0 |  |
| M-d0.5-informative-S100 | branch_weighted | branch_bootstrap | -0.195 | +0.0005 (0.0003) | 0.9394 | 0.0691 | 0 |  |
| M-d0.5-informative-S100 | seed_weighted | percentile | -0.15 | +0.0001 (0.0003) | 0.9498 | 0.0712 | 0 |  |
| M-d0.5-informative-S100 | seed_weighted | t | -0.15 | +0.0001 (0.0003) | 0.9500 | 0.0728 | 0 |  |
| M-d0.8-equal-S10 | branch_weighted | percentile | -0.15 | -0.0002 (0.0009) | 0.9172 | 0.2282 | 0 |  |
| M-d0.8-equal-S10 | branch_weighted | t | -0.15 | -0.0002 (0.0009) | 0.9242 | 0.2823 | 0 |  |
| M-d0.8-equal-S10 | branch_weighted | branch_bootstrap | -0.15 | -0.0002 (0.0009) | 0.9034 | 0.2097 | 0 |  |
| M-d0.8-equal-S10 | seed_weighted | percentile | -0.15 | -0.0002 (0.0009) | 0.9172 | 0.2282 | 0 |  |
| M-d0.8-equal-S10 | seed_weighted | t | -0.15 | -0.0002 (0.0009) | 0.9242 | 0.2823 | 0 |  |
| M-d0.8-equal-S30 | branch_weighted | percentile | -0.15 | -0.0007 (0.0005) | 0.9454 | 0.1425 | 0 |  |
| M-d0.8-equal-S30 | branch_weighted | t | -0.15 | -0.0007 (0.0005) | 0.9392 | 0.1525 | 0 |  |
| M-d0.8-equal-S30 | branch_weighted | branch_bootstrap | -0.15 | -0.0007 (0.0005) | 0.9206 | 0.1257 | 0 |  |
| M-d0.8-equal-S30 | seed_weighted | percentile | -0.15 | -0.0007 (0.0005) | 0.9454 | 0.1425 | 0 |  |
| M-d0.8-equal-S30 | seed_weighted | t | -0.15 | -0.0007 (0.0005) | 0.9392 | 0.1525 | 0 |  |
| M-d0.8-equal-S100 | branch_weighted | percentile | -0.15 | -0.0001 (0.0003) | 0.9478 | 0.0800 | 0 |  |
| M-d0.8-equal-S100 | branch_weighted | t | -0.15 | -0.0001 (0.0003) | 0.9424 | 0.0817 | 0 |  |
| M-d0.8-equal-S100 | branch_weighted | branch_bootstrap | -0.15 | -0.0001 (0.0003) | 0.9140 | 0.0695 | 0 |  |
| M-d0.8-equal-S100 | seed_weighted | percentile | -0.15 | -0.0001 (0.0003) | 0.9478 | 0.0800 | 0 |  |
| M-d0.8-equal-S100 | seed_weighted | t | -0.15 | -0.0001 (0.0003) | 0.9424 | 0.0817 | 0 |  |
| M-d0.8-unequal-S10 | branch_weighted | percentile | -0.15 | +0.0016 (0.0009) | 0.8770 | 0.2258 | 0 |  |
| M-d0.8-unequal-S10 | branch_weighted | t | -0.15 | +0.0016 (0.0009) | 0.8946 | 0.2715 | 0 |  |
| M-d0.8-unequal-S10 | branch_weighted | branch_bootstrap | -0.15 | +0.0016 (0.0009) | 0.8434 | 0.1893 | 0 |  |
| M-d0.8-unequal-S10 | seed_weighted | percentile | -0.15 | +0.0010 (0.0010) | 0.9006 | 0.2428 | 0 |  |
| M-d0.8-unequal-S10 | seed_weighted | t | -0.15 | +0.0010 (0.0010) | 0.9128 | 0.3012 | 0 |  |
| M-d0.8-unequal-S30 | branch_weighted | percentile | -0.15 | +0.0004 (0.0005) | 0.9252 | 0.1412 | 0 |  |
| M-d0.8-unequal-S30 | branch_weighted | t | -0.15 | +0.0004 (0.0005) | 0.9276 | 0.1500 | 0 |  |
| M-d0.8-unequal-S30 | branch_weighted | branch_bootstrap | -0.15 | +0.0004 (0.0005) | 0.8600 | 0.1128 | 0 |  |
| M-d0.8-unequal-S30 | seed_weighted | percentile | -0.15 | +0.0003 (0.0006) | 0.9364 | 0.1537 | 0 |  |
| M-d0.8-unequal-S30 | seed_weighted | t | -0.15 | +0.0003 (0.0006) | 0.9404 | 0.1642 | 0 |  |
| M-d0.8-unequal-S100 | branch_weighted | percentile | -0.15 | +0.0000 (0.0003) | 0.9446 | 0.0794 | 0 |  |
| M-d0.8-unequal-S100 | branch_weighted | t | -0.15 | +0.0000 (0.0003) | 0.9484 | 0.0809 | 0 |  |
| M-d0.8-unequal-S100 | branch_weighted | branch_bootstrap | -0.15 | +0.0000 (0.0003) | 0.8686 | 0.0623 | 0 |  |
| M-d0.8-unequal-S100 | seed_weighted | percentile | -0.15 | -0.0001 (0.0003) | 0.9488 | 0.0862 | 0 |  |
| M-d0.8-unequal-S100 | seed_weighted | t | -0.15 | -0.0001 (0.0003) | 0.9510 | 0.0881 | 0 |  |
| M-d0.8-informative-S10 | branch_weighted | percentile | -0.222 | +0.0065 (0.0009) | 0.8634 | 0.2231 | 0 |  |
| M-d0.8-informative-S10 | branch_weighted | t | -0.222 | +0.0065 (0.0009) | 0.9126 | 0.2638 | 0 |  |
| M-d0.8-informative-S10 | branch_weighted | branch_bootstrap | -0.222 | +0.0065 (0.0009) | 0.9126 | 0.2230 | 0 |  |
| M-d0.8-informative-S10 | seed_weighted | percentile | -0.15 | +0.0006 (0.0008) | 0.9088 | 0.2071 | 0 |  |
| M-d0.8-informative-S10 | seed_weighted | t | -0.15 | +0.0006 (0.0008) | 0.9248 | 0.2552 | 0 |  |
| M-d0.8-informative-S30 | branch_weighted | percentile | -0.222 | +0.0018 (0.0005) | 0.9234 | 0.1367 | 0 |  |
| M-d0.8-informative-S30 | branch_weighted | t | -0.222 | +0.0018 (0.0005) | 0.9390 | 0.1443 | 0 |  |
| M-d0.8-informative-S30 | branch_weighted | branch_bootstrap | -0.222 | +0.0018 (0.0005) | 0.9324 | 0.1317 | 0 |  |
| M-d0.8-informative-S30 | seed_weighted | percentile | -0.15 | +0.0001 (0.0005) | 0.9372 | 0.1278 | 0 |  |
| M-d0.8-informative-S30 | seed_weighted | t | -0.15 | +0.0001 (0.0005) | 0.9402 | 0.1365 | 0 |  |
| M-d0.8-informative-S100 | branch_weighted | percentile | -0.222 | +0.0005 (0.0003) | 0.9370 | 0.0761 | 0 |  |
| M-d0.8-informative-S100 | branch_weighted | t | -0.222 | +0.0005 (0.0003) | 0.9410 | 0.0775 | 0 |  |
| M-d0.8-informative-S100 | branch_weighted | branch_bootstrap | -0.222 | +0.0005 (0.0003) | 0.9292 | 0.0725 | 0 |  |
| M-d0.8-informative-S100 | seed_weighted | percentile | -0.15 | +0.0002 (0.0003) | 0.9438 | 0.0714 | 0 |  |
| M-d0.8-informative-S100 | seed_weighted | t | -0.15 | +0.0002 (0.0003) | 0.9434 | 0.0729 | 0 |  |
| M-d0.8-K8-S10 | branch_weighted | percentile | -0.15 | -0.0003 (0.0007) | 0.9126 | 0.1896 | 0 |  |
| M-d0.8-K8-S10 | branch_weighted | t | -0.15 | -0.0003 (0.0007) | 0.9298 | 0.2338 | 0 |  |
| M-d0.8-K8-S10 | branch_weighted | branch_bootstrap | -0.15 | -0.0003 (0.0007) | 0.8640 | 0.1515 | 0 |  |
| M-d0.8-K8-S10 | seed_weighted | percentile | -0.15 | -0.0003 (0.0007) | 0.9126 | 0.1896 | 0 |  |
| M-d0.8-K8-S10 | seed_weighted | t | -0.15 | -0.0003 (0.0007) | 0.9298 | 0.2338 | 0 |  |
| M-d0.8-K8-S30 | branch_weighted | percentile | -0.15 | +0.0006 (0.0004) | 0.9452 | 0.1167 | 0 |  |
| M-d0.8-K8-S30 | branch_weighted | t | -0.15 | +0.0006 (0.0004) | 0.9478 | 0.1246 | 0 |  |
| M-d0.8-K8-S30 | branch_weighted | branch_bootstrap | -0.15 | +0.0006 (0.0004) | 0.8756 | 0.0892 | 0 |  |
| M-d0.8-K8-S30 | seed_weighted | percentile | -0.15 | +0.0006 (0.0004) | 0.9452 | 0.1167 | 0 |  |
| M-d0.8-K8-S30 | seed_weighted | t | -0.15 | +0.0006 (0.0004) | 0.9478 | 0.1246 | 0 |  |
| M-d0.8-K8-S100 | branch_weighted | percentile | -0.15 | +0.0001 (0.0002) | 0.9436 | 0.0655 | 0 |  |
| M-d0.8-K8-S100 | branch_weighted | t | -0.15 | +0.0001 (0.0002) | 0.9420 | 0.0669 | 0 |  |
| M-d0.8-K8-S100 | branch_weighted | branch_bootstrap | -0.15 | +0.0001 (0.0002) | 0.8570 | 0.0492 | 0 |  |
| M-d0.8-K8-S100 | seed_weighted | percentile | -0.15 | +0.0001 (0.0002) | 0.9436 | 0.0655 | 0 |  |
| M-d0.8-K8-S100 | seed_weighted | t | -0.15 | +0.0001 (0.0002) | 0.9420 | 0.0669 | 0 |  |
