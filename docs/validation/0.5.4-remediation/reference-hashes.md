# Reference hashes under the horizon contract 2 (F9, 0.5.4)

*Names updated in 0.5.5: three scenarios, a policy id and a test are written here under the names they have
since 0.5.5, also inside quoted output. No date or finding was changed, and one number: the count of worlds in
the first paragraph read 740 and is corrected to 700, the sum of the table below and the size of the file.*

`tests/data/reference_hashes.json` pins the final state of every packaged scenario's reference worlds:
700 worlds, made by seeds × world shapes × scripted policies. The horizon contract changes the course of
some of them. This records which changed, and why.

| Scenario | Changed | Of |
|---|---|---|
| long_term_monitoring | 125 | 180 |
| illness_x | 120 | 180 |
| illness_y | 0 | 180 |
| triage_desk | 0 | 160 |

## How each change was explained

Every changed world was run under `5df5f00` (horizon contract 1) and under the candidate (contract 2), and
the two recorded trajectories were compared:

- the same number of decisions, and every step before the last with the same resulting state hash;
- in the last step, the events contract 1 processed at t ≤ H come first, in the same order. Any further
  events processed under contract 2 are all at exactly H;
- no event after H is processed under contract 2, and the final clock is H.

**Result: 245 of 245 changed worlds are explained, and none is unexplained.** In every one, contract 2
processes further events at exactly H that contract 1 left in the queue, after the first event at H had
ended the world. No world changed for any other reason.

In the pinned `illness_x` world of `tests/test_scenarios.py` (seed 7, two patients arriving
together, `scan_now`), the second patient's tick at minute 4320 (= H) is now processed. The clock, end,
decisions and discharges are otherwise identical.

The contract-1 file is kept as `tests/data/reference_hashes.json` in commit `5df5f00` (git history).
