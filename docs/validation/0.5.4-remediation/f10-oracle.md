# Unmatched subjects: oracle specification (F10, 0.5.4)

The expected results of `tests/test_unmatched_subjects.py`, derived by hand before running anything. The
test also recomputes each estimate with its own plain arithmetic (`by_hand`), never with `stats.py`.

## The rule

A paired comparison counts three things, each in its own unit:

| Label | What | Unit |
|---|---|---|
| outcome missingness | subjects present under both agents whose outcome is missing under one or both | subjects |
| execution missingness | worlds attempted but not complete under both agents | worlds: never turned into subjects, since a lost world's subjects are not known |
| population mismatch | subjects of worlds complete under both agents that exist under one agent only | subjects |

Execution missingness or a population mismatch makes the comparison **outside tested conditions**:
- the paired estimate over the shared subjects stays, as a descriptive result;
- no validated interval is reported, and no direction is asserted;
- the estimand is not changed;
- the reasons are machine-readable (`tested.reasons`: code and count).

Outcome missingness alone keeps the existing rules. Binary bounds already use the union of subjects, so the
unmatched subject appears in them as a missing value.

## The data

30 seeds, one world per seed and agent, four subjects p1–p4 in every world: equal clusters of four complete
pairs.

- **Continuous:** A = 1 + 0.1 · (seed mod 5) for every subject, B = 1.0. The difference per subject is
  0.1 · (seed mod 5). Each residue 0–4 occurs 6 times in 30 seeds, so the mean residue is 2 and the
  patient-weighted difference is **0.2**.
- **Count:** A = seed mod 3, B = 0. The residues 0, 1, 2 occur equally often, so the difference is **1.0**.
- **Time (conditional):** A = 10 + (seed mod 2), B = 10, so the difference is **0.5**.
- **Flag:** A = 1 for p1 and 0 for the others, B = 0, so the difference is 1/4 = **0.25**.

## The cases and their expected results

| Case | Classification | Reasons | Estimate |
|---|---|---|---|
| fully matched (control) | within | – | 0.2 |
| A has an extra subject p5 in seed 0 | **outside**, no interval | population_mismatch: 1 | 0.2 (120 shared pairs, unchanged estimand) |
| A: p5 in seed 0; B: p6 in seed 7 | **outside** | population_mismatch: 2 | 0.2 |
| A's world of seed 5 lost | **outside** | execution_missingness: 1 (world) | Σ over s ≠ 5 of 0.1 · (s mod 5), divided by 29 |
| p2's outcome missing under A in seed 3 (control) | within (unchanged rules) | – | the mean over the 119 complete pairs |
| count with A's p5 in seed 0 | **outside** | population_mismatch | 1.0 |
| conditional time with B's p9 in seed 4 | **outside** | population_mismatch | 0.5 |
| flag with A's p5 in seed 0 | **outside** | population_mismatch: 1 | 0.25; the bounds count 1 missing value |

## Results

- **Candidate:** 9 of 9 pass.
- **`5df5f00`:**
  - the six cases with execution missingness or a population mismatch fail on their classification:
    "within" where the rule gives "outside";
  - the two controls pass;
  - the test of the labels themselves fails, because the labels did not exist.

Both runs are recorded in `negative-controls.md`.
