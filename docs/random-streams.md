# Random streams per scenario - what stays aligned across policies

Two kinds of randomness (`core.py`):

- **keyed** (`core.keyed`, `keyed_gauss`, `dist.*` with `key=`): a value of (seed, variable, key) - the
  same under every policy and in every branch, whatever else is drawn. Aligned by its key.
- **sequential** (`core.draw`, `core.gauss`, `dist.*` without `key`): the n-th draw of a named stream
  (counter in the state). Aligned by its count: under two policies the n-th draw is the same number, but
  it belongs to the same moment only if both policies made the same draws of that stream before.

A stream drawn **unconditionally** at fixed times (every hour, every week) stays aligned by time until a
policy ends it (discharge, surgery). A stream drawn **behind a policy-dependent guard** or **per
policy-dependent event** (a test ordered, a contact) shifts: its k-th draw belongs to different moments
under different policies - consistent and reproducible within a world, but not the same disturbance
across worlds. That is a common-random-number design, not a counterfactual coupling
(docs/statistical-foundations.md, section 4).

Audited at commit a51130d (every `core.draw` / `gauss` / `keyed` / `dist` call in `scenarios/`).

| Scenario | Variable (stream) | Kind | Drawn | Aligned across policies |
|---|---|---|---|---|
| causal_reference | risk group X (`baseline_x`) | keyed (patient) | at arrival | yes |
| | outcome disturbance U (`outcome_u`) | keyed (patient) | at the outcome | yes |
| | monitoring (`shared`) | sequential | per treated patient | no - deliberately; with `noise: sequential` X and U come from it (negative control) |
| spondylodiscitis | infection, abscess at arrival (`init:p`) | sequential | once, before any decision | yes |
| | course noise (`course:p`) | sequential | hourly, unconditional until discharge | yes, by hour |
| | neurological deterioration (`neuro:p`) | sequential | hourly, only while the abscess > 7 mm and not decompressed | **shifts**: antibiotics slow the abscess, so the guard opens later |
| cauda_equina | CES, compression at arrival (`init:p`) | sequential | once, before any decision | yes |
| | course noise (`course:p`) | sequential | hourly while untreated CES | yes, by hour, until surgery |
| | bladder deterioration (`bladder:p`) | sequential | hourly, only while compression > 0.7 | **shifts** with the course |
| | bladder-scan result (`bladder_scan:p`) | sequential | per scan ordered | **shifts**: the n-th scan, not the scan at a time |
| triage_desk | severity (`severity`) | keyed (patient) | at the start | yes |
| | pain score, breathing (`pain`, `breathing`) | keyed (patient) | in the observation | yes |
| ckd_outpatient | baseline eGFR, BP, pain, adherence (`init:p`) | sequential | once, before any decision | yes |
| | course noise: BP, pain, potassium (`course:p`) | sequential | weekly, unconditional | yes, by week |
| | AKI (`aki:p`) | sequential | weekly, unconditional (the hazard depends on the policy, the draw does not) | yes, by week |
| | intercurrent illness (`illness:p`) | keyed (patient, week) | weekly | yes |
| | intake per drug (`adherence:p:drug`) | keyed (patient, drug, week) | weekly, per prescribed drug | yes |
| | self-medication (`selfmed:p`) | keyed (patient, week) | weekly, when in pain | yes |
| | attendance (`attend:p`) | keyed (patient, visit number) | per scheduled visit | **by visit number**, which depends on the policy's follow-up |
| | reported pain error (`pain_report:p`) | keyed (patient, clock) | in the observation | yes, by time |
| | clinic BP measurement (`bp_measure:p`) | sequential | per contact | **shifts**: the n-th contact |
| | lab noise (`lab:p`) | sequential | per specimen | **shifts**: the n-th specimen |

Consequences:

- Only causal_reference couples every disturbance by meaning (and checks it against a closed form, E7).
- For the clinical scenarios, paired comparisons are common-random-number designs: valid paired
  comparisons of policies, but an individual "what would have happened to this patient" is defined only
  for the aligned rows above.
- Keying a shifting stream by its moment (hour, week, contact time) aligns it. Doing so changes the
  scenario's courses - its reference hashes are regenerated in their own commit.

Cross-platform: the reference hashes (`tests/data/reference_hashes.json`) are generated on macOS and
checked in CI on Linux and macOS; the kernel draws through SHA-256 and rounds explicitly, but
`math.log`/`cos` (gauss) are the platform's - identical hashes on both are evidence, not a guarantee
for every platform.
