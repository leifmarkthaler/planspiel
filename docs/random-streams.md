# Random streams per scenario - what stays aligned across policies

Two kinds of randomness (`core.py`):

- **keyed** (`core.keyed`, `keyed_gauss`, `dist.*` with `key=`): a value of (seed, variable, key) - the
  same under every policy and in every branch, whatever else is drawn. Aligned by its key. A distribution
  with a key draws at an address of its own family (`core.internal`), so two families on one key, and a
  family and a raw `core.keyed` on that key, never share a number.
- **sequential** (`core.draw`, `core.gauss`, `dist.*` without `key`): the n-th draw of a named stream
  (counter in the state). Aligned by its count: under two policies the n-th draw is the same number, but
  it belongs to the same moment only if both policies made the same draws of that stream before.

A stream drawn **unconditionally** at fixed times (every hour, every week) stays aligned by time until a
policy ends it (discharge, a procedure). A stream drawn **behind a policy-dependent guard** or **per
policy-dependent event** (a test ordered, a contact) shifts: its k-th draw belongs to different moments
under different policies - consistent and reproducible within a world, but not the same disturbance
across worlds. That is a common-random-number design, not a counterfactual coupling
(docs/statistical-foundations.md, section 4).

**What a report says about it (0.5.5).** Where a compared world draws from a sequential stream, the report's
statement on stochastic disturbance correspondence is "not established", with the streams named. That is the case
for `illness_x`, `illness_y` and `long_term_monitoring`, whose per-subject streams (`init:p`, `course:p`, ...) are
drawn in sequence. It stays so in 0.5.5, also for the streams the table below marks as aligned: nothing in the
package verifies the alignment. A per-subject sequence could be accepted as corresponding under a stronger
contract, which is later work: identical stream initialisation; a fixed or verifiable draw schedule; stable
mechanism identities; no policy-dependent insertion, omission or reordering of draws; and a verification that the
disturbances correspond. Only keyed draws correspond by construction, and even for them the same key gives the
same number - not necessarily the same scientific event.

Every uniform is the middle of one of 2^52 equal bins of (0, 1) - never 0, never 1 - and every distribution
takes one uniform; a normal without a key advances its stream's counter by two, so the positions of a stream
are those of the audit below. Sampling protocol 2 (0.5.5); protocol 1 divided the hash by 2^64 and took two
uniforms for a normal.

**Three kinds of producer.** A record names the code that made it. A *release* (0.5.3, 0.5.4) wrote no protocol
field and is recognised by its version and digests; it drew under protocol 1. A *current* producer writes
protocol 2. An *interim* producer writes the field with an earlier protocol than this code: the development
commits of 0.5.5 before the sampling switch wrote `sampling_protocol: 1`. Records of an interim producer can be
checked for integrity (their hashes, links and record forms) but replayed by no released package: no release
writes protocol 1 with the field, and this version does not draw under protocol 1. **A limit:** this code knows
the protocol of its own simulation digest and of the two releases, and of nothing else. Another build is not
dated by its digest, so a record that states protocol 2 under the digest of a build from before the switch is
read as a current producer of another build, not as a contradiction. A contradiction is reported only for this
code's digest with protocol 1 and for a protocol field on a release.

Audited at commit a51130d (every `core.draw` / `gauss` / `keyed` / `dist` call in `scenarios/`); the stream names
below are those of 0.5.5.

| Scenario | Variable (stream) | Kind | Drawn | Aligned across policies |
|---|---|---|---|---|
| `causal_reference` | risk group X (`baseline_x`) | keyed (patient) | at arrival | yes |
| | outcome disturbance U (`outcome_u`) | keyed (patient) | at the outcome | yes |
| | monitoring (`shared`) | sequential | per treated patient | no - deliberately; with `noise: sequential` X and U come from it (negative control) |
| `illness_x` (Illness X) | Factor A and Factor B at arrival (`init:p`) | sequential | once, before any decision | yes |
| | course noise (`course:p`) | sequential | hourly, unconditional until discharge | yes, by hour |
| | the grade worsening (`grade_1:p`) | sequential | hourly, only while Factor B > 7 and before the procedure | **shifts**: the treatment slows Factor B, so the guard opens later |
| `illness_y` (Illness Y) | the condition and Factor B at arrival (`init:p`) | sequential | once, before any decision | yes |
| | course noise (`course:p`) | sequential | hourly while the condition is untreated | yes, by hour, until the procedure |
| | the function grade worsening (`function_grade:p`) | sequential | hourly, only while Factor B > 0.7 | **shifts** with the course |
| | the result of Test 1 (`test_1:p`) | sequential | per test ordered | **shifts**: the n-th test, not the test at a time |
| `triage_desk` (priority queue) | severity (`severity`) | keyed (subject) | at the start | yes |
| | the two observed signs (`pain`, `breathing`) | keyed (subject) | in the observation | yes |
| `information_acquisition` | Factor A (`factor_a`) | keyed (subject) | at the start | yes |
| `two_job_queue` | - (no random draw) | - | - | - |
| `shared_bay` | the bay's tie break (`tie`) | keyed (job) | when two waiting jobs have waited equally long | yes - the job's own draw, whichever dispatcher owns it |
| `long_term_monitoring` (long-term monitoring) | baseline values and adherence (`init:p`) | sequential | once, before any decision | yes |
| | course noise of three measured values (`course:p`) | sequential | weekly, unconditional | yes, by week |
| | an adverse event (`event_e:p`) | sequential | weekly, unconditional (the hazard depends on the policy, the draw does not) | yes, by week |
| | intercurrent illness (`illness:p`) | keyed (patient, week) | weekly | yes |
| | intake per drug (`adherence:p:drug`) | keyed (patient, drug, week) | weekly, per prescribed drug | yes |
| | self-medication (`selfmed:p`) | keyed (patient, week) | weekly, when the symptom score is high | yes |
| | attendance (`attend:p`) | keyed (patient, visit number) | per scheduled visit | **by visit number**, which depends on the policy's follow-up |
| | error of the reported symptom score (`symptom_report:p`) | keyed (patient, clock) | in the observation | yes, by time |
| | clinic BP measurement (`bp_measure:p`) | sequential | per contact | **shifts**: the n-th contact |
| | lab noise (`lab:p`) | sequential | per specimen | **shifts**: the n-th specimen |

Consequences:

- Only causal_reference couples every disturbance by meaning (and checks it against a closed form, E7).
- For Illness X, Illness Y and long-term monitoring, paired comparisons are common-random-number designs: valid paired
  comparisons of policies, but an individual "what would have happened to this subject" is defined only
  for the aligned rows above.
- Keying a shifting stream by its moment (hour, week, contact time) aligns it. Doing so changes the
  scenario's courses - its reference hashes are regenerated in their own commit.

Sampling protocol 2 uses one uniform and the normal quantile (`scipy.special.ndtri`).
A sequential normal still advances its counter by two. CI checks the macOS-generated
reference hashes (`tests/data/reference_hashes.json`) on Linux and macOS. Matching hashes
establish agreement for those cases. They do not guarantee identical results for every platform.
