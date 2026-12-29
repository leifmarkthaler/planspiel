# Empirically tested operating conditions

Derived by `python -m planspiel.conditions --write` from the archived final runs ([ademp1](ademp-final-7fbd15a.json), [ademp2a](ademp2a-final-5ce30b6.json), [ademp2b](ademp2b-final-5ce30b6.json), [ademp2c](ademp2c-final-5ce30b6.json), [ademp2d](ademp2d-final-5ce30b6.json), [ademp3](ademp3-final-5ce30b6.json)) - not typed by hand. "Tested from": the smallest tested seed count from which the method was adequate at every larger tested count (coverage >= 0.95 - 3 MCSE - 0.01; failures and, for nulls, rejection within their limits); "-": not adequate at the largest tested count. Within these conditions an analysis is within empirically tested operating conditions - this does not make a scenario one of the tested data-generating mechanisms.

| Comparison | Outcome | Rare | World sizes | Mechanism | Estimand | Method | Adequate at 10 / 30 / 100 seeds | Tested from | Source |
|---|---|---|---|---|---|---|---|---|---|
| family of 3, alpha 0.05, 2000 resamples | continuous |  | equal |  | patient_weighted | percentile-bonferroni | - / no / yes | 100 | ademp2d |
| family of 3, alpha 0.05, 2000 resamples (missing) | continuous |  | equal |  | patient_weighted | percentile-bonferroni | - / no / yes | 100 | ademp2d |
| family of 3, alpha 0.05, 2000 resamples | continuous |  | unequal |  | patient_weighted | percentile-bonferroni | - / no / no | - | ademp2d |
| family of 3, alpha 0.05, 2000 resamples (missing) | continuous |  | unequal |  | patient_weighted | percentile-bonferroni | - / no / yes | 100 | ademp2d |
| intervention | binary |  | branches K8 (d 0.8) | M | branch_weighted | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches K8 (d 0.8) | M | branch_weighted | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches K8 (d 0.8) | M | seed_weighted | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches K8 (d 0.8) | M | seed_weighted | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches equal (d 0.5) | M | branch_weighted | percentile | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | branches equal (d 0.5) | M | branch_weighted | t | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | branches equal (d 0.5) | M | seed_weighted | percentile | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | branches equal (d 0.5) | M | seed_weighted | t | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | branches equal (d 0.8) | M | branch_weighted | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches equal (d 0.8) | M | branch_weighted | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches equal (d 0.8) | M | seed_weighted | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches equal (d 0.8) | M | seed_weighted | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches informative (d 0.5) | M | branch_weighted | percentile | no / no / yes | 100 | ademp3 |
| intervention | binary |  | branches informative (d 0.5) | M | branch_weighted | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches informative (d 0.5) | M | seed_weighted | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches informative (d 0.5) | M | seed_weighted | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches informative (d 0.8) | M | branch_weighted | percentile | no / no / yes | 100 | ademp3 |
| intervention | binary |  | branches informative (d 0.8) | M | branch_weighted | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches informative (d 0.8) | M | seed_weighted | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches informative (d 0.8) | M | seed_weighted | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches unequal (d 0.5) | M | branch_weighted | percentile | no / no / yes | 100 | ademp3 |
| intervention | binary |  | branches unequal (d 0.5) | M | branch_weighted | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches unequal (d 0.5) | M | seed_weighted | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches unequal (d 0.5) | M | seed_weighted | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches unequal (d 0.8) | M | branch_weighted | percentile | no / no / yes | 100 | ademp3 |
| intervention | binary |  | branches unequal (d 0.8) | M | branch_weighted | t | no / no / yes | 100 | ademp3 |
| intervention | binary |  | branches unequal (d 0.8) | M | seed_weighted | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | branches unequal (d 0.8) | M | seed_weighted | t | no / yes / yes | 30 | ademp3 |
| agents | binary |  | equal |  | patient_weighted | bca | no / no / yes | 100 | ademp1 |
| agents | binary | yes | equal |  | patient_weighted | bca | no / no / no | - | ademp1 |
| agents | continuous |  | equal |  | patient_weighted | bca | no / no / yes | 100 | ademp2b |
| agents | count |  | equal |  | patient_weighted | bca | no / no / no | - | ademp2b |
| agents | count | yes | equal |  | patient_weighted | bca | no / no / yes | 100 | ademp2b |
| agents | binary |  | equal |  | patient_weighted | percentile | no / yes / yes | 30 | ademp1 |
| agents | binary | yes | equal |  | patient_weighted | percentile | no / no / yes | 100 | ademp1 |
| agents | continuous |  | equal |  | patient_weighted | percentile | no / no / yes | 100 | ademp2b |
| agents | count |  | equal |  | patient_weighted | percentile | no / no / yes | 100 | ademp2b |
| agents | count | yes | equal |  | patient_weighted | percentile | no / yes / yes | 30 | ademp2b |
| agents | binary |  | equal |  | patient_weighted | studentized | no / yes / - | 30 | ademp2c |
| agents | binary | yes | equal |  | patient_weighted | studentized | no / no / - | - | ademp2c |
| agents | continuous |  | equal |  | patient_weighted | studentized | yes / yes / - | 10 | ademp2c |
| agents | count |  | equal |  | patient_weighted | studentized | no / no / - | - | ademp2c |
| agents | count | yes | equal |  | patient_weighted | studentized | yes / yes / - | 10 | ademp2c |
| agents | binary |  | equal |  | patient_weighted | t | yes / yes / yes | 10 | ademp1 |
| agents | binary | yes | equal |  | patient_weighted | t | no / no / yes | 100 | ademp1 |
| agents | continuous |  | equal |  | patient_weighted | t | yes / yes / yes | 10 | ademp2b |
| agents | count |  | equal |  | patient_weighted | t | yes / yes / yes | 10 | ademp2b |
| agents | count | yes | equal |  | patient_weighted | t | yes / yes / yes | 10 | ademp2b |
| agents | binary |  | equal |  | patient_weighted | wild_rademacher | no / yes / - | 30 | ademp2c |
| agents | binary | yes | equal |  | patient_weighted | wild_rademacher | no / no / - | - | ademp2c |
| agents | continuous |  | equal |  | patient_weighted | wild_rademacher | yes / yes / - | 10 | ademp2c |
| agents | count |  | equal |  | patient_weighted | wild_rademacher | yes / yes / - | 10 | ademp2c |
| agents | count | yes | equal |  | patient_weighted | wild_rademacher | yes / yes / - | 10 | ademp2c |
| agents | binary |  | equal |  | patient_weighted | wild_webb | yes / yes / - | 10 | ademp2c |
| agents | binary | yes | equal |  | patient_weighted | wild_webb | no / no / - | - | ademp2c |
| agents | continuous |  | equal |  | patient_weighted | wild_webb | yes / yes / - | 10 | ademp2c |
| agents | count |  | equal |  | patient_weighted | wild_webb | yes / yes / - | 10 | ademp2c |
| agents | count | yes | equal |  | patient_weighted | wild_webb | yes / yes / - | 10 | ademp2c |
| intervention | binary |  | equal | R | applied_recipient | percentile | no / no / no | - | ademp3 |
| intervention | binary |  | equal | R | applied_recipient | t | no / no / no | - | ademp3 |
| intervention | binary |  | equal | R | applied_sys_patient | percentile | no / no / no | - | ademp3 |
| intervention | binary |  | equal | R | applied_sys_patient | t | no / no / no | - | ademp3 |
| intervention | binary |  | equal | R | applied_sys_world | percentile | no / no / no | - | ademp3 |
| intervention | binary |  | equal | R | applied_sys_world | t | no / no / no | - | ademp3 |
| intervention | binary |  | equal | S | peer | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | S | peer | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | I | recipient | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | I | recipient | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | N | recipient | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | N | recipient | t | no / yes / no | - | ademp3 |
| intervention | binary |  | equal | R | recipient | percentile | no / no / yes | 100 | ademp3 |
| intervention | binary |  | equal | R | recipient | t | no / no / no | - | ademp3 |
| intervention | binary |  | equal | S | recipient | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | S | recipient | t | no / yes / no | - | ademp3 |
| intervention | binary |  | equal | Z | recipient | percentile | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | equal | Z | recipient | t | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | equal | I | sys_patient | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | I | sys_patient | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | N | sys_patient | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | N | sys_patient | t | no / yes / no | - | ademp3 |
| intervention | binary |  | equal | R | sys_patient | percentile | no / no / no | - | ademp3 |
| intervention | binary |  | equal | R | sys_patient | t | no / no / no | - | ademp3 |
| intervention | binary |  | equal | S | sys_patient | percentile | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | equal | S | sys_patient | t | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | equal | Z | sys_patient | percentile | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | equal | Z | sys_patient | t | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | equal | I | sys_world | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | I | sys_world | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | N | sys_world | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | N | sys_world | t | no / yes / no | - | ademp3 |
| intervention | binary |  | equal | R | sys_world | percentile | no / no / yes | 100 | ademp3 |
| intervention | binary |  | equal | R | sys_world | t | no / no / no | - | ademp3 |
| intervention | binary |  | equal | S | sys_world | percentile | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | equal | S | sys_world | t | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | equal | Z | sys_world | percentile | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | equal | Z | sys_world | t | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | equal | I | total | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | I | total | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | N | total | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | equal | N | total | t | no / yes / no | - | ademp3 |
| intervention | binary |  | equal | R | total | percentile | no / no / yes | 100 | ademp3 |
| intervention | binary |  | equal | R | total | t | no / no / no | - | ademp3 |
| intervention | binary |  | equal | S | total | percentile | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | equal | S | total | t | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | equal | Z | total | percentile | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | equal | Z | total | t | yes / yes / yes | 10 | ademp3 |
| agents | binary |  | unequal |  | patient_weighted | bca | no / yes / yes | 30 | ademp1 |
| agents | continuous |  | unequal |  | patient_weighted | bca | no / no / yes | 100 | ademp2b |
| agents | count |  | unequal |  | patient_weighted | bca | no / no / yes | 100 | ademp2b |
| agents | count | yes | unequal |  | patient_weighted | bca | no / no / yes | 100 | ademp2b |
| agents | binary |  | unequal |  | patient_weighted | percentile | no / no / yes | 100 | ademp1 |
| agents | continuous |  | unequal |  | patient_weighted | percentile | no / no / yes | 100 | ademp2b |
| agents | count |  | unequal |  | patient_weighted | percentile | no / no / yes | 100 | ademp2b |
| agents | count | yes | unequal |  | patient_weighted | percentile | no / no / yes | 100 | ademp2b |
| agents | binary |  | unequal |  | patient_weighted | studentized | no / yes / - | 30 | ademp2c |
| agents | continuous |  | unequal |  | patient_weighted | studentized | no / yes / - | 30 | ademp2c |
| agents | count |  | unequal |  | patient_weighted | studentized | no / no / - | - | ademp2c |
| agents | count | yes | unequal |  | patient_weighted | studentized | no / yes / - | 30 | ademp2c |
| agents | binary |  | unequal |  | patient_weighted | t | yes / yes / yes | 10 | ademp1 |
| agents | continuous |  | unequal |  | patient_weighted | t | no / yes / yes | 30 | ademp2b |
| agents | count |  | unequal |  | patient_weighted | t | no / yes / yes | 30 | ademp2b |
| agents | count | yes | unequal |  | patient_weighted | t | no / yes / yes | 30 | ademp2b |
| agents | binary |  | unequal |  | patient_weighted | wild_rademacher | no / yes / - | 30 | ademp2c |
| agents | continuous |  | unequal |  | patient_weighted | wild_rademacher | no / yes / - | 30 | ademp2c |
| agents | count |  | unequal |  | patient_weighted | wild_rademacher | no / yes / - | 30 | ademp2c |
| agents | count | yes | unequal |  | patient_weighted | wild_rademacher | no / yes / - | 30 | ademp2c |
| agents | binary |  | unequal |  | patient_weighted | wild_webb | no / yes / - | 30 | ademp2c |
| agents | continuous |  | unequal |  | patient_weighted | wild_webb | no / yes / - | 30 | ademp2c |
| agents | count |  | unequal |  | patient_weighted | wild_webb | no / yes / - | 30 | ademp2c |
| agents | count | yes | unequal |  | patient_weighted | wild_webb | no / yes / - | 30 | ademp2c |
| agents | binary |  | unequal |  | seed_weighted | bca | no / no / yes | 100 | ademp1 |
| agents | continuous |  | unequal |  | seed_weighted | bca | no / no / yes | 100 | ademp2b |
| agents | count |  | unequal |  | seed_weighted | bca | no / no / no | - | ademp2b |
| agents | count | yes | unequal |  | seed_weighted | bca | no / no / no | - | ademp2b |
| agents | binary |  | unequal |  | seed_weighted | percentile | no / no / yes | 100 | ademp1 |
| agents | continuous |  | unequal |  | seed_weighted | percentile | no / no / yes | 100 | ademp2b |
| agents | count |  | unequal |  | seed_weighted | percentile | no / no / yes | 100 | ademp2b |
| agents | count | yes | unequal |  | seed_weighted | percentile | no / no / yes | 100 | ademp2b |
| agents | binary |  | unequal |  | seed_weighted | studentized | no / no / - | - | ademp2c |
| agents | continuous |  | unequal |  | seed_weighted | studentized | yes / yes / - | 10 | ademp2c |
| agents | binary |  | unequal |  | seed_weighted | t | no / no / yes | 100 | ademp1 |
| agents | continuous |  | unequal |  | seed_weighted | t | yes / yes / yes | 10 | ademp2b |
| agents | count |  | unequal |  | seed_weighted | t | yes / yes / yes | 10 | ademp2b |
| agents | count | yes | unequal |  | seed_weighted | t | yes / yes / yes | 10 | ademp2b |
| agents | binary |  | unequal |  | seed_weighted | wild_rademacher | no / no / - | - | ademp2c |
| agents | continuous |  | unequal |  | seed_weighted | wild_rademacher | yes / yes / - | 10 | ademp2c |
| agents | binary |  | unequal |  | seed_weighted | wild_webb | no / no / - | - | ademp2c |
| agents | continuous |  | unequal |  | seed_weighted | wild_webb | yes / yes / - | 10 | ademp2c |
| intervention | binary |  | unequal | R | applied_recipient | percentile | no / no / no | - | ademp3 |
| intervention | binary |  | unequal | R | applied_recipient | t | no / no / no | - | ademp3 |
| intervention | binary |  | unequal | R | applied_sys_patient | percentile | no / no / no | - | ademp3 |
| intervention | binary |  | unequal | R | applied_sys_patient | t | no / no / no | - | ademp3 |
| intervention | binary |  | unequal | R | applied_sys_world | percentile | no / no / no | - | ademp3 |
| intervention | binary |  | unequal | R | applied_sys_world | t | no / no / no | - | ademp3 |
| intervention | binary |  | unequal | S | peer | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | unequal | S | peer | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | unequal | I | recipient | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | unequal | I | recipient | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | unequal | N | recipient | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | unequal | N | recipient | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | unequal | R | recipient | percentile | no / no / yes | 100 | ademp3 |
| intervention | binary |  | unequal | R | recipient | t | no / no / no | - | ademp3 |
| intervention | binary |  | unequal | S | recipient | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | unequal | S | recipient | t | no / yes / no | - | ademp3 |
| intervention | binary |  | unequal | Z | recipient | percentile | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | unequal | Z | recipient | t | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | unequal | I | sys_patient | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | unequal | I | sys_patient | t | no / no / yes | 100 | ademp3 |
| intervention | binary |  | unequal | N | sys_patient | percentile | no / no / yes | 100 | ademp3 |
| intervention | binary |  | unequal | N | sys_patient | t | no / no / yes | 100 | ademp3 |
| intervention | binary |  | unequal | R | sys_patient | percentile | no / no / no | - | ademp3 |
| intervention | binary |  | unequal | R | sys_patient | t | no / no / no | - | ademp3 |
| intervention | binary |  | unequal | S | sys_patient | percentile | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | unequal | S | sys_patient | t | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | unequal | Z | sys_patient | percentile | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | unequal | Z | sys_patient | t | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | unequal | I | sys_world | percentile | no / no / yes | 100 | ademp3 |
| intervention | binary |  | unequal | I | sys_world | t | no / no / no | - | ademp3 |
| intervention | binary |  | unequal | N | sys_world | percentile | no / no / yes | 100 | ademp3 |
| intervention | binary |  | unequal | N | sys_world | t | no / no / no | - | ademp3 |
| intervention | binary |  | unequal | R | sys_world | percentile | no / no / no | - | ademp3 |
| intervention | binary |  | unequal | R | sys_world | t | no / no / no | - | ademp3 |
| intervention | binary |  | unequal | S | sys_world | percentile | yes / no / yes | 100 | ademp3 |
| intervention | binary |  | unequal | S | sys_world | t | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | unequal | Z | sys_world | percentile | yes / yes / no | - | ademp3 |
| intervention | binary |  | unequal | Z | sys_world | t | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | unequal | I | total | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | unequal | I | total | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | unequal | N | total | percentile | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | unequal | N | total | t | no / yes / yes | 30 | ademp3 |
| intervention | binary |  | unequal | R | total | percentile | no / no / yes | 100 | ademp3 |
| intervention | binary |  | unequal | R | total | t | no / no / no | - | ademp3 |
| intervention | binary |  | unequal | S | total | percentile | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | unequal | S | total | t | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | unequal | Z | total | percentile | yes / yes / yes | 10 | ademp3 |
| intervention | binary |  | unequal | Z | total | t | yes / yes / yes | 10 | ademp3 |

Missing outcomes and lost worlds (ademp2a): with missing outcomes or lost worlds: the worst/best-case bounds first; these missingness mechanisms biased the complete-case analysis or produced false winners: cluster_informative_diff, cluster_mcar, subject_mar, subject_mcar, subject_mnar, subject_mnar_diff.
