# The horizon contract: oracle specification (F9, 0.5.4)

The expected results the F9 tests compare against. They are derived here by hand from the contract,
before and independently of the implementation: no expected value was obtained by running Planspiel.
Tests: `tests/test_horizon_contract.py` (sections 1–2), `tests/test_horizon_reference.py` (sections 3–4).

## 1. The contract (horizon contract 2)

For a world with horizon H (an integer minute):

1. **Observation window [0, H].** Every event at a minute t <= H is processed, in queue order: time, then
   priority, then order of scheduling. This includes events at exactly H and events *created* at H.
2. **Nothing after H.** An event at t > H is never handled; it stays in the queue.
3. **Decision window [0, H).** A decider who becomes due at t < H is asked (the step ends there). A
   decider who becomes due at t = H is not asked, and the remaining events at H are still processed.
4. **Actions before H.** An action applied at a decision before H takes effect. Its consequences are
   events, and those at t <= H are processed.
5. **The end at the horizon.** When the next event is after H, or the events at H are done, the world
   ends: `end = "horizon"`, nobody pending, **clock = H**. Final outcomes are evaluated at that clock.
6. **The order of ends** (after a moment's events):
   1. A terminal event does not stop processing at once. The moment's remaining events, and later ones up
      to the next decision or H, still run.
   2. The horizon first: if events at H were processed, or events after H remain queued, the world ends
      at the horizon, with clock H, even when the scenario's `finished()` would also say it is over.
   3. Then the scenario's `finished()`: if it says so, the world ends with its own reason, at the clock of
      the last event.
   4. Then an empty queue with nobody deciding: "no more events", at the last event. A subject still
      present is censored there, not at H.
7. **Same-time cascades.** More than 1,000,000 events at one minute is an execution error. It never
   produces a completed or a truncated world.
8. **One implementation.** `first_moment()` and `step()` both run events through `core.run_events()`.
   Continuations, replay (`replay_step`, `playback`) and branches go through `step()`, so the contract is
   the same on every path.

## 2. The probe cases (`test_horizon_contract.py`), H = 100

The probe engine only records `(clock, name)` for each event it handles. Its time outcome is defined as
leaving time minus arrival, or the final clock minus arrival when the subject never leaves (arrival 10).

| Case | Events (minute: name) | Expected trace | Clock, end | Left in queue |
|---|---|---|---|---|
| before / at / after | 99 a, 100 b, 101 c | 99 a, 100 b | 100, horizon | 101 |
| several at H | 100 late (p7), 100 first (p1), 100 second (p1) | first, second, late | 100, horizon | – |
| created at H | 100 parent, which creates child at 100 and too_late at 101 | parent, child | 100, horizon | 101 |
| first arrival after H | 150 arrival | – | 100, horizon | 150 |
| terminal, then queued | 50 discharge (finished), 60 x, 120 y | 50, 60 | 100, horizon | 120 |
| terminal, nothing after | 50 discharge (finished), 60 x | 50, 60 | 60, the scenario's own | – |
| finished, nothing left | 50 discharge (finished) | 50 | **50, the scenario's own** (order 3) | – |
| finished, an event after H queued | 50 discharge (finished), 120 y | 50 | **100, horizon** (order 2: the horizon wins) | 120 |
| finished exactly at H | 100 discharge (finished) | 100 | **100, horizon** (order 2: events at H processed) | – |
| terminal, same minute after it | 50 discharge (finished), 50 same (p6), 60 x | 50 discharge, 50 same, 60 | 60, the scenario's own (order 1: not stopped at once) | – |
| decider before H | 90 ask (d1), 95 x | 90 | 90; d1 pending | 95 |
| decider due at H | 90 ask d1; d1's action creates effect at 100; also 100 ask_at_h (p1, d2), 100 after (p6) | 90; then ask_at_h, effect, after | 100, horizon; nobody pending | – |
| action's effect after H | as above, effect at 101 | 90 | 100, horizon | 101 |
| step after H | 90 ask d1, 150 late | 90 | 100, horizon | 150 |
| decisions, replay, branch, rerun | asks at 20, 45, 80, 96; each action creates an effect 7 later; 130 late | 20, 27, 45, 52, 80, 87, 96 | 100, horizon | 103, 130 |

**Censored time outcome** (arrival 10):

| Events | Clock | Time in system |
|---|---|---|
| 70 x, 130 y | 100 | 100 − 10 = **90**: censored at H, not 120 |
| 100 leave, 130 y | 100 | 100 − 10 = **90**: leaving at H is observed |
| 70 x, 130 leave | 100 | **90**: leaving after H is not observed |

In the replay, branch and rerun case, playing back the recorded actions, a branch after decision 2
continued with the same policy, and a full rerun all end in the same final state.

## 3. The reference scenario, by hand (`tests/reference/horizon_window.py`)

**Parameters:**
- H = 600.
- A subject arriving at minute a:
  - is checked at a, a+60, … while present;
  - is asked once at a+30, choosing an extension e;
  - leaves at a + 240 + e.

**Equal-time order:** arrive (priority 0), leave (1), ask (3), check (5). A check at the leaving minute
comes after the leaving, so it does not count. The policy: s1 extends by 30, everyone else by 0.

| Subject | Arrival | Asked at | Leaves | Arrived | Asked | Left (≤ H) | Checks | Time in system |
|---|---|---|---|---|---|---|---|---|
| s1 | 0 | 30 | 0+240+30 = 270 | yes | yes | yes | 0, 60, 120, 180, 240: **5** | **270** |
| s2 | 360 | 390 | 600 | yes | yes | yes, at H | 360, 420, 480, 540 (the one at 600 follows the leaving): **4** | **240** |
| s3 | 361 | 391 | 601 | yes | yes | no | 361, 421, 481, 541: **4** | 600 − 361 = **239** (censored) |
| s4 | 569 | 599 | 809 | yes | yes | no | 569: **1** | **31** |
| s5 | 570 | 600 = H | 810 | yes | **no** (due at H) | no | 570: **1** | **30** |
| s6 | 600 | 630 | 840 | yes (at H) | no | no | 600: **1** | **0** |
| s7 | 601 | – | – | **no** | no | no | – | – |

The world ends at the horizon, clock 600.

**The events at minute 600, in order:**
1. s6 arrives (priority 0).
2. s2 leaves (1).
3. s5's ask (3): processed, nobody asked.
4. s2's check (5, scheduled at 540): not counted, s2 has left.
5. s6's check (5, scheduled at 600, so later in order).

## 4. The reference scenario's closed forms

One subject, arrival a, extension 0 (H = 600, period 60, stay 240, asked after 30):

- arrived: a ≤ H;
- asked: a + 30 < H (the decision window excludes H);
- leaves at L = a + 240, observed when L ≤ H;
- checks: (last − a) div 60 + 1, where last = min(H, L − 1) when L ≤ H, else H;
- time in system: (L if L ≤ H, else H) − a.

These are evaluated as plain arithmetic for every arrival minute 0–700 and compared with the scenario.

## 5. Results

The two runs are recorded in `negative-controls.md`: the candidate (all pass) and `5df5f00` (the
contract's cases fail on their trace, clock, end or censored time, never on a missing name).
