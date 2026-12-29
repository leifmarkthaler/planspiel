# Validation of Planspiel's statistics and counterfactual runs

Mathematical verification - no clinical claim, no patient data. Where the reports and records here
name one of the three scenarios renamed in 0.5.5, the name was updated to that of 0.5.5 (names only; no number,
date or finding changed). How to rerun every result below:
[reproduce.md](reproduce.md). Which random variables stay aligned
across policies, per scenario: [random-streams.md](../random-streams.md). The planned extension of the
statistics benchmark: [ademp.md](ademp.md). Three layers, each where it belongs:

| Layer | What | Where it runs |
|---|---|---|
| Estimator | `stats.estimate`, `stats.cluster_bootstrap` on generated data with known truth | local (`python -m planspiel.validation`) - pure statistics, no worlds |
| Structural equations | `scenarios/causal_reference.py` and `causal_reference_shared.py` against oracles written from their specifications that import nothing from Planspiel (`tests/reference/independent_oracles.py`) | local / CI (`tests/test_independent_oracles.py`, `tests/test_causal_reference.py`) |
| Runs, branches, reruns | the causal reference as Gleitzeit runs: every original, branch and full rerun checked against the oracle (E7) | Gleitzeit (`experiments/causal-reference*.yaml`) |

## Status of this evidence after 0.5.4

0.5.4 corrected the kernel's horizon (F9: horizon contract 2) and the eligibility of paired comparisons (F10:
unmatched subjects). Everything below this section was produced before those corrections. It stays as
recorded, and it is **historical validation evidence**, not validation of the corrected engine. There are three
kinds of evidence:

| Kind | What | Where |
|---|---|---|
| **Historical validation evidence** | every result below: made under horizon contract 1, and for statistics before the F10 rule | this page, as recorded |
| **Current regression evidence** | the test suite at the release commit, the oracles of the corrections (hand-derived and analytical), and the negative controls against `5df5f00` | CI; [0.5.4-remediation/](0.5.4-remediation/) |
| **Validation run again** | the six ADEMP studies, with the code of 0.5.5 | [below](#the-validation-studies-run-again-for-055) |
| **Validation awaiting regeneration** | the other results below: the estimator benchmark, the queueing benchmark, and the causal reference through Gleitzeit | no rerun with the corrected engine and analysis is recorded here |

The test suite in this repository does not hold the controls that need a record of an earlier producer or an
original Gleitzeit archive. The maintainers run a separate regression suite on original recordings from earlier
producers and on historical Gleitzeit archives, against the same candidate; its result is part of a release's
checks and is not reproducible from the public tree.

How each historical result relates to the corrections:

| Result | Kernel worlds (F9) | Paired classification (F10) |
|---|---|---|
| Estimator benchmark; ADEMP; ADEMP 2 (A–D); ADEMP 3 | none: generated data, no worlds | the methods' coverage is unaffected. The classification a comparison now receives can differ when worlds are lost or subjects unmatched |
| Causal reference through Gleitzeit (`c0918fb`, `116acf7`); interference | yes: recorded under contract 1 | yes, where comparisons are reported |
| Queueing reference and its benchmark (`608ad98`) | yes: recorded under contract 1 | no paired comparison |
| Studio's execution check (`711ba9b`) | yes: recorded under contract 1 | – |

Results recorded under contract 1 are labelled "legacy horizon semantics" in Studio, in reports and in dataset
exports. Whether the defect affected a particular outcome has to be assessed per result: it changes a world
only when events fall at or after its horizon (see the [CHANGELOG](../../CHANGELOG.md), 0.5.4).

## What the validation studies do not show: coverage given that inference was permitted

The studies estimate the coverage of each interval method over **every** repetition of a setting. Since 0.5.5 a
comparison shows an interval and a direction only in the confirmatory state: a prespecified primary contrast,
within the tested conditions, with every check passed, nothing missing and a tested numerical environment. That
rule selects the comparisons that are reported with inference. **Coverage conditional on the reporting rule
permitting inference was not estimated; that study was not done.** The figures on this page and in
`conditions.md` are unconditional and must not be read as the coverage among reported confirmatory comparisons.
ADEMP 2A's false-superiority figures describe the direction rule of the version that ran it (an interval that
excludes zero, within the tested conditions), not the three-state rule.

## The validation studies run again for 0.5.5

The six studies below were run again with the code of 0.5.5, each under its own protocol and with a dated note
in that protocol ([ademp.md](ademp.md), [ademp2.md](ademp2.md), [ademp3.md](ademp3.md)). The tested operating
conditions ([conditions.md](conditions.md)) are derived from these reruns. The sections further down describe
the runs of 0.5.4 and stay as their record.

| Study | Rerun | Report, raw, note | Run time (6 workers) |
|---|---|---|---|
| ADEMP 1 | 7fbd15a | [report](ademp-final-7fbd15a.md), [raw](ademp-final-7fbd15a.json), [note](ademp-final-7fbd15a-note.md) | 339 s |
| ADEMP 2, module A | 5ce30b6 | [report](ademp2a-final-5ce30b6.md), [raw](ademp2a-final-5ce30b6.json), [note](ademp2a-final-5ce30b6-note.md) | 770 s |
| ADEMP 2, module B | 5ce30b6 | [report](ademp2b-final-5ce30b6.md), [raw](ademp2b-final-5ce30b6.json), [note](ademp2b-final-5ce30b6-note.md) | 911 s |
| ADEMP 2, module C | 5ce30b6 | [report](ademp2c-final-5ce30b6.md), [raw](ademp2c-final-5ce30b6.json), [note](ademp2c-final-5ce30b6-note.md) | 7,861 s |
| ADEMP 2, module D | 5ce30b6 | [report](ademp2d-final-5ce30b6.md), [raw](ademp2d-final-5ce30b6.json), [note](ademp2d-final-5ce30b6-note.md) | 432 s |
| ADEMP 3 | 5ce30b6 | [report](ademp3-final-5ce30b6.md), [raw](ademp3-final-5ce30b6.json), [note](ademp3-final-5ce30b6-note.md) | 504 s |

The commits 7fbd15a and 5ce30b6 are development commits that are not in the public repository;
[reproduce.md](reproduce.md#development-commits) says what a reader can check and rerun without them.

Python 3.12.7, NumPy 2.5.5, SciPy 1.18.1, 5,000 repetitions, 2,000 resamples, the same RNG namespaces as the runs
of 0.5.4: the generated data are the same, and estimates agree with the earlier runs to 1e-13 or better. What
changed in the code is the product's percentile interval, now computed through `scipy.stats.bootstrap`; ADEMP 3
resamples with its own code and its coverage is identical to the earlier run in every row.

**Every decision is the same as in the run of 0.5.4.** Coverage differs by at most 0.005. The table of tested
conditions derived from the reruns has the same 200 groups with the same verdicts; four groups carry a corrected
label (below).

Statements of the sections below that read differently in the reruns:

| Section | Run of 0.5.4 | Rerun |
|---|---|---|
| ADEMP 1 | decision and all counts | the same (inadequate in 5 of the 16 settings at 30 seeds; BCa and t adequate in 2 of those 5) |
| Module A, baseline above the limit | seed-weighted at 30 seeds (6.8 %, 8.6 %) and unequal at 100 (6.1 %) | seed-weighted at 30 seeds (6.4 %, 8.3 %); unequal at 100 is no longer above the limit |
| Module B, percentile at S = 100 | adequate in all 54 settings, lowest coverage 0.932 | adequate in all 54, lowest 0.935 |
| Module B, percentile at S = 30 and S = 10 | 24 of 54; none | 24 of 54; none |
| Module B, cluster t | qualifies: 12 of 12 continuous, 18 of 18 counts; adequate in 54 of 54 at S = 30, 39 of 54 at S = 10 | the same |
| Module C, continuous | alternatives would qualify, 8 of 8 settings | would qualify, 7 of 7 |
| Module C, counts | both wild bootstraps would qualify, 5 of 5; studentized 2 of 5 | both would qualify, 7 of 7; studentized 4 of 7 |
| Module C, binary | no alternative qualifies | the same (2 of the 3 settings fixed) |
| Module D | Bonferroni above the limit in 13 settings | the same 13 settings |
| ADEMP 3 | a choice per estimand | the same choices |

Where a count moved (module C), a setting at 30 seeds crossed the adequacy threshold of 0.9308 by less than
0.002 in one direction or the other. Such a single setting is a property of the threshold, not a finding about
a method; the verdicts and the tested conditions rest on groups of settings and did not move.

**The family evidence, labelled by what was studied.** Module D generates jointly normal differences and
evaluates the percentile interval with Bonferroni levels for a family of three contrasts at alpha 0.05 with
2,000 resamples. The table states exactly that (outcome continuous, method percentile-bonferroni, family of 3).
In 0.5.4 these groups were labelled as binary family evidence. A primary family of an experiment is within the
tested conditions only when its outcome kind, its interval method, its size, its level and its resamples are
those of the evidence. A binary family has no evidence, and a continuous family is analysed with the cluster t
interval, for which there is none: **in 0.5.5 no primary family is within tested conditions.** For a single
comparison the tested values are alpha 0.05 and 2,000 resamples; the lookup does not use them.

**The functions the studies call.** The reruns record the analysis digest of the commit they ran at. Later
changes to the analysis move that digest without touching what the studies measured. That is shown function by
function: [validation-functions.md](validation-functions.md) lists every definition of `stats.py` that
`validation.py` and `validation3.py` use, directly or through one another, with the SHA-256 of its source at the
rerun commit, and `tests/test_validation_functions.py` fails when one of them differs.

## Estimator benchmark - commit c0918fb

`python -m planspiel.validation --reps 5000 --bootstrap 2000` (raw results: `stats-benchmark-c0918fb.json`).
30 seeds per repetition; nominal 95 %; tolerance stated in the code before the run: 3 Monte Carlo
SEs + 0.02 (the known small-sample undercoverage of a percentile bootstrap with ~30 clusters).

| Setting | estimand | truth | bias | emp. SD | width | coverage (MCSE) | excl. 0 | degenerate | verdict |
|---|---|---|---|---|---|---|---|---|---|
| null_independent | patient_weighted | +0.0000 | +0.0002 | 0.0371 | 0.1428 | 0.9438 (0.0033) | 0.056 | 0.000 | ok |
| reference_effect | patient_weighted | -0.1500 | -0.0003 | 0.0206 | 0.0783 | 0.9446 (0.0032) | 1.000 | 0.000 | ok |
| unequal_clusters_patient | patient_weighted | -0.0750 | -0.0009 | 0.0173 | 0.0689 | 0.9378 (0.0034) | 1.000 | 0.000 | ok |
| unequal_clusters_seed | seed_weighted | -0.1750 | +0.0001 | 0.0483 | 0.1813 | 0.9224 (0.0038) | 1.000 | 0.000 | ok |
| clustered_outcomes | patient_weighted | -0.1500 | +0.0006 | 0.0269 | 0.1020 | 0.9402 (0.0034) | 1.000 | 0.000 | ok |
| rare_events | patient_weighted | -0.0100 | +0.0000 | 0.0058 | 0.0199 | 0.9486 (0.0031) | 0.316 | 0.046 | ok |
| patient_bootstrap (negative control) | patient_weighted | -0.1500 | +0.0004 | 0.0269 | 0.0799 | 0.8754 (0.0047) | 1.000 | 0.000 | detected |
| wrong_weighting (negative control) | seed_weighted | -0.0750 | -0.1006 | 0.0483 | 0.1816 | 0.3494 (0.0067) | 1.000 | 0.000 | detected |

Reading it:

- The patient-weighted estimator is unbiased in every setting; its percentile interval covers 93.8-94.9 %
  (nominal 95 %; MCSE about 0.3 points) - slightly below nominal, as expected for a percentile bootstrap
  with 30 clusters. The null rejects in 5.6 % of repetitions.
- **Seed-weighted with unequal clusters covers 92.2 %** - inside the stated tolerance but at its edge:
  with few, heterogeneous clusters the percentile interval is too narrow by ~3 points. Prefer more
  seeds, or a better interval (studentised / BCa) evaluated by this benchmark before it is adopted.
- Rare events (1 % vs 2 %): unbiased and covering, but 4.6 % of intervals are degenerate and the
  effect is detected in 32 % of repetitions - 30 seeds of 10 patients are too few for such rates.
  (In this recorded table "degenerate" counts intervals whose two ends coincide. It does not say
  that every bootstrap replicate was equal. The figure is as recorded and was not recomputed. A
  default summary made since 0.5.5 gives the two apart: `degenerate` is the share of repetitions
  with a constant distribution, `zero_width` the share of intervals with coincident ends; a summary
  without `zero_width` has the earlier meaning.)
- Both negative controls are exposed: analysing clustered patients as independent narrows the
  interval by a fifth and covers 87.5 %; estimating seed-weighted against a patient-weighted target is
  biased by -0.10 (the difference of the two estimands) and covers 35 %.

Coverage at 5,000 repetitions has a Monte Carlo SE of about 0.3 percentage points. Rerun the
benchmark whenever `stats.py` changes and add the result here with its commit.

## The causal reference through Gleitzeit - commit c0918fb

Gleitzeit 0.5.6 in an isolated container (its own Redis; Planspiel at c0918fb - the image has no git,
so the records' engine identity reads None). Summaries: `causal-reference-c0918fb.md`,
`causal-reference-negative-c0918fb.md`.

`experiments/causal-reference.yaml` - 50 seeds x 10 patients, three policies, the conditional switch
treat_none -> treat_all after 5 patients (branch and independent full rerun), 350 Gleitzeit runs:

- every check passed: playback 350/350, branch = full rerun 100/100, exact reuse of decisions 1..k
  100/100, original untouched 50/50, Gleitzeit verification 350/350, and **E7: every original, branch
  and full rerun equals the closed-form structural model, 350/350**;
- the primary comparison recovers the known effects: treat_all - treat_none -0.142 [-0.180, -0.108]
  (true -0.15), treat_high - treat_none -0.092 [-0.122, -0.064] (true -0.10).

`experiments/causal-reference-negative.yaml` - the coupling deliberately broken (noise: sequential),
10 seeds: **E7 fails for 20 of 20 worlds** and the experiment exits 1 - while playback, invariants and
Gleitzeit's verification all pass. Reproducibility checks cannot see a broken coupling; the oracle does.

The 1,000-seed run (`experiments/causal-reference-1000.yaml`, about 7,000 Gleitzeit runs) is opt-in.

### Rerun with a source-digest engine identity - commit 116acf7

The c0918fb run above recorded no usable engine identity (no git in the image; `same_engine` then
treated two missing identities as equal - fixed in b7adf3d). Rerun at 116acf7, same container setup,
every record now identified by its source digest
`sha256:3437aa083347fc235e1dafb1c1902220c2e1ca110c1ad92ee061428353a691d8` (the package at 116acf7 with
gleitzeit 0.5.6, pydantic 2.14.4, PyYAML 6.0.4 - checked equal to the local commit's digest before the
run). The summaries' header line still prints the git commit only ("Engine None"); the digest is in
each run's checks.json and in every transition record. Summaries, unedited:
`causal-reference-116acf7.md`, `causal-reference-negative-116acf7.md`.

Results identical to c0918fb (the scenario is deterministic): every check passed for 350 runs, E7
350/350, E1 now with a meaningful engine check 350/350; effects -0.142 [-0.180, -0.108] and -0.092
[-0.122, -0.064]; the negative control fails E7 for 20 of 20 worlds and exits 1.

## Studio's execution against a real Gleitzeit - commit 711ba9b

A preview approved and started from Studio, run by Gleitzeit 0.5.8 (PyPI) in a throwaway container
whose API listened on port 8010 only: completed with every check passed. The snapshot's hash was in
`checks.json`, in `experiment.yaml` and in every world's first Gleitzeit run (4/4). A second start with
the same approval was refused, and the token was found in no result, log or workspace file. Setup
(wheel hash, image digest) and output: [studio-execution-711ba9b.md](studio-execution-711ba9b.md).
CI's live job runs the same check (`tests/live/check_studio_execution.py`).

## An independent implementation - SimPy

`independent/causal_reference_simpy.py` implements the causal reference in SimPy 4.1.2 from its
written specification ([causal-reference-spec.md](causal-reference-spec.md)) - no Planspiel code; a
test enforces that it imports only the standard library and SimPy. Three implementations of one model:

| Comparison | Where | Result |
|---|---|---|
| SimPy discrete-event simulation = the specification's closed form | `python independent/causal_reference_simpy.py --seeds 1000` | 5,000 / 5,000 worlds (1,000 seeds x 5 agents incl. two switches) |
| Planspiel through Gleitzeit = closed form (E7) | the Gleitzeit runs above | 350 / 350 |
| Planspiel kernel = SimPy, patient by patient | `tests/test_independent_comparator.py` (CI) | 500 worlds (100 seeds x 5 agents) |
| keyed uniform: SimPy's = `core.keyed` | same test | equal |

Negative control in the independent implementation (its own sequential generator): every world
differs from the closed form (5,000 / 5,000) and the baseline shifts between policies in 996 of 1,000
seeds - the defect is a property of the coupling, not of Planspiel's code.

**What common random numbers buy** (separate from checkpoint efficiency - a computational question
for Gleitzeit): the risk difference treat_all - treat_none from 30 seeds x 10 patients, estimated 2,000
times on the same seeds for both policies (matched) or on separate seeds (independent): both unbiased
(-0.1494, -0.1493; true -0.15); empirical SD 0.0203 matched vs 0.0338 independent - a variance ratio
of 2.77. Raw: `simpy-comparator.json`.

## The ADEMP benchmark - final run, commit 9454736

Protocol: [ademp.md](ademp.md) with amendment 1 (recorded before this run). 48 settings x
{percentile, BCa, cluster-robust t} + 6 negative controls, 5,000 repetitions, 2,000 resamples,
2,067 s on 6 cores, no failures. Full table: `ademp-final-9454736.md`; raw: `ademp-final-9454736.json`.
Pilots (method development, not used for the decision): `ademp-pilot-c2e74ce.*` (unamended
protocol), `ademp-pilot-9454736.*`. "Adequate": coverage >= 0.9308 (0.95 - 3 MCSE - 0.01).

**Decision, by the rule fixed before the run: the percentile interval stays the default.** It is
inadequate in 5 of the 16 settings at 30 seeds; BCa and the t interval are each adequate in only 2 of
those 5, and each is more than 1 point of coverage worse than the percentile elsewhere (BCa in 9
settings, t in 4) - neither qualifies.

| Seeds | percentile adequate | BCa adequate | t adequate | lowest coverage (percentile / BCa / t) |
|---|---|---|---|---|
| 30 | 11 / 16 | 8 / 16 | 13 / 16 | 0.871 / 0.846 / 0.890 |
| 100 | 16 / 16 | 14 / 16 | 16 / 16 | 0.939 / 0.929 / 0.932 |

Findings (each with 5,000 repetitions; coverage MCSE about 0.003):

- **30 seeds are not enough for rare outcomes with a mixed (benefit and harm) effect**: coverage
  0.87-0.89 under every method, 5 % of intervals degenerate. At 100 seeds all methods are adequate.
- **Unequal clusters at 30 seeds**: the percentile interval covers 0.920-0.928 (seed-weighted null,
  both effect estimands) - below the threshold, by up to 1 point.
- **BCa is the weakest here**: its acceleration from a seed jackknife does not help these
  distributions; it never beats the percentile where it matters and is worse in 9 settings.
- **The t interval** is adequate in more settings at 30 seeds (13 vs 11) but undercovers by more than
  1 point relative to the percentile in four rare-event settings at 100 seeds (still adequate there:
  >= 0.932) - so, by the rule, it does not replace the percentile. Recorded as an observation, not a
  decision; a different rule would need a new protocol.
- **Type I error** (null, percentile, interval excludes 0): 0.046-0.061 at 30 and 100 seeds except
  the seed-weighted unequal null at 30 seeds (0.078); rare-event nulls are conservative at 30 seeds
  (0.022-0.027).
- **Bias**: within 4 MCSE everywhere except unequal clusters, patient-weighted, 10 seeds (-0.002 - the
  small-sample bias of a ratio estimator, as expected).
- **10 seeds**: inadequate for many settings under every method (rare events: 40 % degenerate
  intervals) - the evidence behind the "few seeds" flag; reported, not decided on.
- **Negative controls**: the patient-level bootstrap covers 0.877-0.884 (too narrow at every S);
  wrong weighting is biased by -0.040 at every S, coverage falling to 0.503 at 100 seeds.

Consequences for experiments: plan at least 30 seeds, 100 for rare outcomes or unequal world sizes;
treat 30-seed intervals for rare mixed effects as optimistic. General statistical validity is not
claimed - only for the paired, clustered, binary designs these mechanisms cover.

## ADEMP 2, module A - informative missingness - final run, commit 274137f

Protocol: [ademp2.md](ademp2.md#module-a---informative-missingness) with amendments 1-3, all recorded
before this run. 104 settings x 2 estimands, 5,000 repetitions, 2,000 resamples, namespace `final2a`,
5,317 s on 6 cores. Results: [report](ademp2a-final-274137f.md), [raw](ademp2a-final-274137f.json).
Pilot: [as generated](ademp2a-pilot-7033050.md) (original decision 4) and
[re-analysed under amendment 3](ademp2a-pilot-reanalysis-274137f.md) - method development, not findings.

Decisions (fixed in advance):

1. **Bounds contained the realized full-data sample estimand in every repetition where they were
   available** (sample containment 1.000 in all 103 settings with bounds) - the logical requirement
   holds. Population containment is not guaranteed and is not: down to 0.644 where the bounds are narrow
   (10 % differential whole-world loss, 30 seeds).
2. Bounds availability: with whole-world loss under both agents they are unavailable - 0 % at 100 seeds
   and 30 % world loss, 5-6 % at 30 seeds (12 settings below 50 %; listed in the report).
3. **Bias** (> 4 MCSE and > 0.01) under MAR (an effect differing by the observed group: +0.021 at
   q = 0.3), MNAR (+0.050 at q = 0.3 with a true -0.125), differential MNAR (-0.035 under the null) and
   informative differential world loss (-0.010) - none under MCAR (|bias| <= 0.008).
4. **False superiority** above the limit and above its own control (paired by repetition, amendment 3):
   differential MNAR names a false winner in **80.6 %** of experiments at 100 seeds (q = 0.3; 35.8 % at
   30 seeds; 12.7 % at q = 0.1), informative world loss 14.3 %. Also named: MCAR, MAR and whole-world
   MCAR - all only in the setting with unequal worlds, the seed-weighted estimand and 30 seeds, where
   the control without missing data is already at 8.6 % (ADEMP 1's known weakness); missingness adds
   1.4-2.2 points there by thinning the small worlds, without bias. Controls above the limit (the
   baseline): seed-weighted at 30 seeds (6.8 %, 8.6 %) and unequal at 100 (6.1 %).

What follows (a proposal - not applied, for review): the reports' operating-condition warnings name
outcome-dependent missingness (MAR on an effect modifier, MNAR, differential and informative world
loss) as outside the validated conditions whenever values are missing or worlds lost, show the bounds
first in that case, and keep the seed-weighted warning at 30 seeds with unequal worlds - stronger when
values are missing. More seeds do not help: under differential MNAR coverage falls from 0.642 at 30
seeds to 0.194 at 100.

## ADEMP 2, module B - continuous and count outcomes - final run, commit 5968213

Protocol: [ademp2.md](ademp2.md#module-b---continuous-and-count-outcomes), no amendments (pilot
reviewed before this run). 165 settings x 3 methods (percentile, BCa, cluster t) + the negative
control, 5,000 repetitions, 2,000 resamples, namespace `final2b`, 4,510 s on 7 cores. Results:
[report](ademp2b-final-5968213.md), [raw](ademp2b-final-5968213.json). Pilot:
[report](ademp2b-pilot-55f9dda.md) - method development, not a finding.

Decisions (fixed in advance):

1. **Validated conditions:** the percentile interval is adequate in every setting from **S = 100**, for
   continuous outcomes, counts and rare counts alike (lowest coverage 0.932 against the threshold
   0.931 - at the edge). At S = 30 it is adequate in 24 of 54 settings, at S = 10 in none.
2. **Where the percentile interval falls short** (84 settings, listed in the report): every setting at
   S = 10 (0.866-0.911), and at S = 30 mostly unequal world sizes with the patient-weighted estimand and
   the overdispersed and zero-inflated counts (0.911-0.931). Shape matters less than cluster count:
   skewed and heavy-tailed differences behave like normal ones.
3. **Replacement rule (ADEMP 1's, per outcome kind): the cluster t-interval qualifies** for continuous
   outcomes (adequate in 12 of the 12 settings at S >= 30 where the percentile is not, nowhere more than
   1 point worse) and for counts (18 of 18). It is adequate in all 54 settings at S = 30 and in 39 of 54
   at S = 10 (short only with unequal worlds, 0.896-0.930). BCa does not qualify (0 of 12, 0 of 18; for
   counts up to 1 point worse in 19 settings).
4. **Negative control detected at every S:** the patient-level bootstrap covers 0.516-0.531.
5. **Type I error** outside 0.05 +- 0.019 in 101 setting-method pairs: 63 at S = 10 (all three
   methods), 35 at S = 30 (percentile 14, BCa 21, t none), 3 at S = 100 (BCa only, overdispersed and
   rare counts, up to 8.7 %). Largest |bias| 0.009 - the estimators are unbiased; the problem is
   interval width at few seeds.

What follows (a proposal - not applied, for review): (a) the reports' operating-condition warnings
extend the validated conditions to continuous and count outcomes at S >= 100 and name S < 100 with
unequal worlds or overdispersed counts as outside them; (b) the cluster t-interval becomes a candidate
default **for continuous and count outcomes only** - not for binary ones, where ADEMP 1 found it more
than 1 point worse in four rare-event settings at S = 100. Choosing the interval by outcome kind is a
design change of its own and needs your decision; until then the percentile stays the default.

## ADEMP 2, module C - studentized and wild cluster bootstrap - final run, commit 5968213

Protocol: [ademp2.md](ademp2.md#module-c---studentized-and-wild-cluster-bootstrap), no amendments
(pilot reviewed before this run). 64 settings (binary, continuous, counts; S = 10 and 30) x 4 methods,
5,000 repetitions, namespace `final2c`, 5,311 s of computing on 7 cores (the run took longer in wall
time because the machine slept for part of it - the results are unaffected). Results:
[report](ademp2c-final-5968213.md), [raw](ademp2c-final-5968213.json). Pilot:
[report](ademp2c-pilot-55f9dda.md) - method development, not a finding.

Decisions (fixed in advance):

1. **Replacement rule (ADEMP 1's) per outcome kind:**
   - **binary - no alternative qualifies; the percentile interval stays.** All three fix 2 of the 3
     settings where the percentile falls short, but fail in rare events: the studentized interval cannot
     be computed in 82-85 % of repetitions at S = 30 (the resampled standard error is 0 - unconditional
     coverage 0.14-0.16), the wild bootstraps cover 0.61-0.84 there.
   - **continuous - studentized, wild Rademacher and wild Webb would all qualify** (8 of 8 settings -
     skewed and heavy-tailed differences with unequal worlds - nowhere more than 1 point worse).
   - **counts - both wild bootstraps would qualify** (5 of 5: overdispersed and rare counts); the
     studentized does not (2 of 5).
2. **At S = 10, Webb is named over Rademacher** (13 against 18 settings below the threshold). For
   continuous outcomes both wild bootstraps are adequate in all 12 settings even at S = 10, where the
   percentile is adequate in none.
3. **Failures above 1 %:** the studentized interval in every binary setting at S = 10 and in rare
   binary events at S = 30; the wild bootstraps in rare binary events and, at S = 10, with unequal
   worlds (also continuous and count settings, 1.1-5.6 %). Those settings count as inadequate for that
   method.

What follows (a proposal - not applied, for review): together with module B, the evidence points to an
interval chosen **by outcome kind** - the percentile for binary outcomes; for continuous and count
outcomes the cluster t (module B) or a wild bootstrap with Webb weights (this module, the stronger at
10 seeds). Which of the two, and whether the reports should choose by outcome kind at all, is a design
decision for you; nothing changes until then.

## ADEMP 2, module D - multiplicity - final run, commit 5968213

Protocol: [ademp2.md](ademp2.md#module-d---multiplicity), no amendments (pilot reviewed before this
run). Three agents against one reference, correlated contrasts (r = 0.5, 0.1, -0.4), global and partial
nulls, equal and unequal worlds, with and without 10 % MCAR; 32 settings x 2 methods (Bonferroni, and
unadjusted as the negative control), 5,000 repetitions, namespace `final2d`, 1,994 s on 7 cores.
Results: [report](ademp2d-final-5968213.md), [raw](ademp2d-final-5968213.json). Pilot:
[report](ademp2d-pilot-55f9dda.md) - method development, not a finding.

Provenance: the run records `dirty: true` (diff hash `sha256:b32557b1...`). The uncommitted change was
documentation only - module B's results section in this README, written while C and D were queued. The
calculation source is the committed 5968213: the run's package source digest
(`sha256:c9f5b92b...`) is identical to modules B and C, which ran on a clean tree, and the recorded
diff hash is reproduced exactly by checking out 5968213 and adding only that README section (the text
of this file up to "## ADEMP 2, module C", without a final newline).

Decisions (fixed in advance):

1. **Bonferroni is above the family-wise limit (5.925 %) in 13 settings** - so by the rule a remedy is
   proposed. 12 of them are at **S = 30**: global null 7.0-9.5 % (unequal worlds the worst), partial
   null with unequal worlds 6.3-6.5 %. At **S = 100** only one: global null, r = 0.1, unequal worlds,
   6.2 %; the other 15 settings at S = 100 are at 3.4-5.7 %. Correlation and missing values change
   little; the cause is the number of seeds - the percentile interval's tails at the 1/6-percent level
   Bonferroni uses (alpha / 3 per contrast) are too short at 30 seeds, as module B found for single
   intervals at 95 %.
2. **Negative control detected:** unadjusted testing exceeds the limit everywhere (10.0-20.3 %).
3. Simultaneous coverage below the adequacy threshold in 13 settings, all at S = 30 (0.905-0.930; the
   12 above plus the partial null with r = 0.1 and equal worlds); adequate in every setting at S = 100.
4. Holm stays deferred.

What follows (a proposal - not applied, for review): the reports' operating-condition warning for a
primary family names S < 100 as outside the validated conditions (family-wise error up to about 9.5 %
at 30 seeds), with unequal world sizes the strongest case. A remedy in the method itself - a
studentized or t-based interval for the family, or a max-statistic bootstrap over the contrasts
instead of Bonferroni - would need its own protocol before it is used.

## Interference - causal_reference_shared (0.4.1)

A second analytical reference, with **interference**: patients in pairs share one treatment slot,
so one patient's treatment can take it from the other. Specification, written before the code:
[causal-reference-shared-spec.md](causal-reference-shared-spec.md). The closed form gives each
patient's potential outcomes and, for an intervention on a pair's first patient, the direct effect on
that patient and the spillover on the second (e.g. -0.10 and +0.20 with a low-risk first and a
high-risk second patient - the intervention helps its recipient and harms the pair). Two slots per
pair is the negative control: the spillover is 0.

Verified by tests (`tests/test_causal_reference_shared.py`, 30 seeds): every world - policies, a policy
switch, interventions, one and two slots - equals the closed form; the direct, spillover and total
effects of do(A_first) are exact per pair; X and U are identical across counterfactuals; allocations
follow the analytical rule; a replay from a checkpoint equals a fresh run; a no-op intervention
reproduces the original world; an intervention in one pair changes no other pair. Through Gleitzeit
(`experiments/ci-interference.yaml`, in CI): originals, replay branches and full reruns, every one
against the closed form (E7), with E1-E3, E5 and E6.

## What E6 verifies (0.4.1, after the independent audit)

Gleitzeit's history endpoint (`get_workflow_history(verify=True)`) answers two separate questions, and
Planspiel keeps them apart (`branch.classify`, `branch.verify_runs`):

| Part | What Gleitzeit checks | Planspiel records |
|---|---|---|
| **graph** | the run's history re-hashed: every commit, the parent chain, the backed-up head | `verified` and its problems |
| **evidence** | the run's records against its seals: the seal chain, the current records against the latest seal (which tasks changed), earlier seals against archived snapshots; `deep`: every value and file behind the digests re-hashed | status `verified`, `mismatch` (with the changed tasks), `pending` (not sealed yet), `unavailable`; seal count, chain, anchoring in the archive, depth |

A run is **verified only when both are**. Before 0.4.1 Planspiel read only the graph - a run whose
sealed records had been changed while its history stayed intact still passed E6. Now E6 and the dataset
export's source check both require the evidence. Gleitzeit seals a run once it has settled (up to about
a minute): runs not sealed yet are asked again, all together, until a bound (`evidence_timeout_s` in an
experiment, 150 s by default); still pending then, they are reported pending - never verified. An
unreachable API, or a Gleitzeit that returns no evidence, is reported unavailable. The verification is
shallow (the records' digests) unless deep is asked for (`dataset export --deep`), and the summary and
the manifest say which; a deep check that the client cannot perform is reported unavailable, never
quietly done shallow. E3 (the original untouched by its branches) compares the graph only - the
evidence's state may move on (pending to sealed) without any change.

Tested: every combination - graph and evidence verified, evidence mismatch, graph failing alone,
pending then sealed, pending at the bound, no evidence, an unreachable API, deep asked of a client
without it (`tests/test_verification.py`); the export failing closed for each (`tests/test_dataset.py`).
Live, in CI (`tests/live/check_evidence.py`, Gleitzeit 0.5.6): a sealed run verifies; one task's result
is changed in Redis, the graph still verifies, the evidence does not - E6 rejects the run and names the
changed task and the tasks whose input changed with it.

**What a seal is not.** Gleitzeit's seals are unsigned digests. They detect a record that no longer
matches the seal taken of it, relative to a trusted copy (the anchored seal in the archive). They do not
prove who wrote the records, do not cover edits made before sealing, and do not resist someone who
replaces every record and every hash together. Anchoring in the archive is a second copy, not immutable
storage or an external authentication. Signing and independently protected archives would be separate
design decisions.

**How independent each reference is** (0.5.2, after the audit of 0.5.1). A check that shares a component
with the code it checks cannot find a defect in that component.

| Reference | Shares with the production code | Independent of |
|---|---|---|
| Scenario oracles `causal_reference.expected` / `oracle`, `causal_reference_shared.expected` / `oracle` (check E7 in experiments) | the keyed draws (`core.keyed`), the risk function, the policies, the agent-spec parser | the event queue, the resource pool - a **shared-code pathwise consistency check** |
| `tests/reference/exposure_reference.py` (agentless) | the keyed draws, the declarative model compiler | the event queue - a shared-code consistency check |
| `tests/reference/independent_oracles.py` - both causal references | nothing: written from the specifications; only variable names, patient ids, policy names and the agent-spec syntax are shared inputs | everything - keyed draws, risk, policies, agent specs, queue, pool |
| `independent/causal_reference_simpy.py` | nothing (SimPy, from the specification) | everything |
| `independent/queue_simpy.py`, Erlang C | nothing | everything |

`tests/test_independent_oracles.py` shows the difference: a defect put into the production policy, risk
function, draw alignment or agent-spec parser - and only there - is found by the independent oracles; the
scenario's own oracle passes the first three, because it shares them. Pinned keyed-draw vectors fix the
specification's hash mapping for both sides. Experiments still run E7 with the scenario oracles: it checks
that runs, branches and reruns agree pathwise, not the shared components.

## Queueing reference - M/M/c against Erlang C and an independent SimPy model (0.4.1)

Specification: [queueing-reference-spec.md](queueing-reference-spec.md). The scenario is a test scenario
(`tests/reference/queue_mmc.py`, not part of the installed package); the SimPy model
(`independent/queue_simpy.py`) is written from the specification alone. In CI: the Erlang-C function
against hand values, hand-computed traces (FCFS, simultaneous arrivals, an arrival in the second a
server frees, the lowest free server, a waiting line, a 0-second service, window clipping), pathwise
agreement with SimPy, checkpoints that change nothing, and the live experiment `ci-queue` through
Gleitzeit - worlds of 100 decision moments over two runs (a continuation), a branch and a full rerun,
E1-E3, E5, E6 passed (workers import the test scenario through a path set in the CI job only).
## Queueing reference - benchmark, commit 608ad98

[Report](queue-benchmark-608ad98.md), [raw](queue-benchmark-608ad98.json); SimPy 4.1.2; 200 replications x 9
settings (c 1-3, rho 0.5 / 0.8 / 0.9) plus the warm-up sensitivity, on the kernel directly. All three
comparisons passed: continuous SimPy against Erlang C for all 36 primary targets (Bonferroni over the
family plus 2 %); Planspiel against SimPy customer by customer - every start and end equal in every
replication; Planspiel against the targets after the measured discretization bias (at most 0.4 % of
P(wait), with its MCSE). Doubling the warm-up at rho = 0.9 changed no primary mean beyond its MCSE;
Little's law holds to the third decimal. A first full run (from 8bf54f5) also passed but recorded its
engine identity at the end, after the working tree had changed - it was discarded and the benchmark
rerun from a clean commit with the identity read at the start. The run's processes were stopped by an
outside signal for about an hour and resumed - a pause, no effect on the numbers; its wall time (5,477 s)
reflects it.

## ADEMP 3 - pilot, commit 608ad98

[Report](ademp3-pilot-608ad98.md), [raw](ademp3-pilot-608ad98.json); 500 repetitions, namespace `pilot3`,
32 s. Method development, not a finding: the generators agree with the truths (largest |bias| 2.2 MCSE
over 186 estimates), structural zeros exact, the negative control as predicted (within-seed correlation
0.11, variance inflation 1.9, branch bootstrap coverage 0.858 against 0.936 cluster-aware). No amendment.

## ADEMP 3 - action-level intervention effects - final run, commit c330239

Protocol: [ademp3.md](ademp3.md) (revision 3, frozen before the code; no amendment). 51 settings, 5,000
repetitions, 2,000 resamples, namespace `final3`, 325 s on 6 cores, a clean commit. Results:
[report](ademp3-final-c330239.md), [raw](ademp3-final-c330239.json). Pilot: [report](ademp3-pilot-608ad98.md).

Decisions (fixed in advance):

1. **Intervals adequate at 30 and 100 seeds** (decision 1): the percentile interval for the recipient and
   total effects of I, N, S and Z, S's peer (spillover) effect, the patient-weighted system effects of I, S
   and Z, and M's seed-weighted effect; the cluster t for the world-weighted system effects of S and Z. **No
   method adequate**, so descriptive: every estimand of R (informative rejection - outcomes change in about 7 %
   of interventions, coverage 0.88 at 30 seeds; R's world-weighted system effect with unequal worlds 0.67),
   M's branch-weighted effect (0.92-0.93 at 30 seeds with unequal or informative branch counts), the
   world-weighted system effects of I and N, and N's patient-weighted one (0.89-0.93 at 30 seeds).
2. **Attempted is primary** whenever interventions can be refused; the applied interval covers the attempted
   truth less often than its own - it must not be read as one.
3. **Stochastic nulls**: rejection above the limit only for S's world-weighted system effect at 30 seeds
   (percentile, 8.6 %) and Z's at 100 (7.0 %) - world-weighted with unequal worlds; the patient-weighted
   nulls hold.
4. **Negative control detected** in the prespecified setting (M, d = 0.8, 8 branches, 100 seeds): the branch
   bootstrap covers 0.857 against 0.936 for the cluster-aware methods; within-seed correlation 0.115,
   variance inflation 1.85 - as predicted (0.11, 1.8). Structural zeros exact in every repetition.

Also found: the ratio estimators (branch-weighted with informative counts, patient-weighted with unequal
worlds) are biased at 10 seeds - up to 0.0065 on -0.222, 7 MCSE - shrinking with the seed count (3.5 MCSE at
30, none at 100): the small-sample bias of a ratio of sums, not an error in the truths.

What follows (a proposal - not applied, for review): intervention reports attach intervals only to the
estimands of decision 1 and only from 30 seeds, the method per estimand as chosen; everything else stays
descriptive with the reason; refused interventions make the attempted effect the primary one; with fewer
than 30 seeds no intervention interval at all (ratio bias, under-coverage).

## The temporal-integrity records - a release step (0.5.5)

The packaged temporal-integrity records (`planspiel/evidence/temporal/`) are in no digest of the package: a
record names the simulation digest, so it cannot be part of it. No digest therefore detects a changed record.
Before a release, after the last change to any simulation-class file, on every supported Python:

    python -m planspiel.temporal write      # only when a simulation-class file changed since they were made
    python -m planspiel.temporal compare    # makes every record again and compares; exit 1 on a difference
    python -m planspiel.temporal digest     # the digest of the records

The digest of the records is stated in the release notes beside the package's digests (simulation, analysis,
application, source). A record establishes that the configurations it names passed the procedure with the code,
seeds, cuts and limits it names; it does not establish temporal integrity for every execution. For the packaged
experiments, a release also checks that none whose result is published has `temporal_integrity` "not executed".

## The table of numerical environments - a release step (0.5.5)

A comparison is confirmatory only on builds that are rows of `planspiel/tested_environments.json`; on any other
build results are exploratory at most. Before a release:

    python -m planspiel.conditions --environments

prints the table, this build's status in it, and exits 1 when a platform that is meant to be supported
(`supported_platforms`) has no row, a row does not say what was measured on it, or this build is on the
incompatible list. The test suite does not show this: it classifies its own environment as a listed build
(`tests/conftest.py`) and prints the real build's status in its header.

**Adding a row.** On the new build, natively, in this order:

1. *Before the row.* The 700 reference worlds end as recorded (`tests/test_reference_hashes.py`), and the numbers
   of the fixed regression set equal the saved numbers (`python tests/reference/build_check.py . <out> <label>`,
   compared by `tests/test_analysis_payload.py` with `tests/data/analysis_payload/numbers.json`). The whole payload
   cannot be compared yet: on a build that is not listed the states are exploratory at most, so they differ from
   the saved ones by design.
2. *The row.* Then one row is added, saying what was measured on it and when (`measured`, in the table's words),
   with the interpreter that was measured. A build that ran under emulation is not added. A row moves the analysis
   digest: it is a release.
3. *After the row.* On the build, now listed, at the commit that holds the row, the whole payload equals the saved
   payload of the listed builds (`tests/data/analysis_payload/payload.json`; the payload is a result without its
   provenance, states included). The result is recorded in this document. If it fails, the row is taken out again.

From the commit of step 2 on, the product treats the build as tested: it decides by the presence of a row, not by
what the row says was measured. A head between steps 2 and 3 is therefore not released.
A combination found to give other numbers goes on the `incompatible` list with its evidence.

The four rows of 26 December 2026 (macOS arm64 and Linux aarch64) were measured together in one build check at
one commit, as their evidence text says; the order above is the one used since.

**The two Linux x86-64 rows (28 December 2026).** Two native runs on hosted Linux x86-64 machines (Ubuntu 24.04,
glibc 2.39), both on 28 December 2026, each with one job per tuple: the first at commit `c56d63b`, before the rows
existed; the second at commit `52209e9`, which holds the rows. Both are development commits that are not in the
public repository ([reproduce.md](reproduce.md#development-commits)).

| Tuple | Run | Commit | Processor | Result |
|---|---|---|---|---|
| CPython 3.11.18, NumPy 2.4.6, SciPy 1.17.1 | before the rows | `c56d63b` | AMD EPYC 7763 | 700 of 700 reference worlds; the numbers equal the saved numbers byte for byte |
| CPython 3.12.16, NumPy 2.5.5, SciPy 1.18.1 | before the rows | `c56d63b` | Intel Xeon 6973P-C | the same |
| CPython 3.11.18, NumPy 2.4.6, SciPy 1.17.1 | after the rows | `52209e9` | Intel Xeon Platinum 8370C | 700 of 700; the numbers and the whole payload equal the saved files byte for byte; both primary comparisons confirmatory |
| CPython 3.12.16, NumPy 2.5.5, SciPy 1.18.1 | after the rows | `52209e9` | AMD EPYC 7763 | the same |

| | Before the rows | After the rows | In the table |
|---|---|---|---|
| The 700 reference worlds end as recorded | yes, on both | yes, on both | `reference_worlds` |
| The numbers of the fixed analysis equal the saved numbers, byte for byte | yes, on both | yes, on both | in the evidence text of `reference_worlds` |
| The whole payload with its states equals the saved payload, byte for byte | no: the build was not listed, so its states were exploratory at most | yes, on both: ten comparisons, both primary comparisons confirmatory, status "tested" | not in the table; recorded here |
| The full offline suite; the validation studies | no | no | not claimed |

- **The table is left as it is.** The two rows say `reference_worlds` and not `analysis_payload`, although the whole
  payload has since been measured on both builds: an edit of the table moves the analysis digest again and would
  need the measurement again. The table's own sentence about payload comparison "where `analysis_payload` is
  listed" therefore does not name these two rows; this section does.
- **What was run:** in each job the 700 reference worlds, the fixed analysis, and five named tests, all passing.
  Not the full offline suite and not the validation studies: nothing is claimed for them on Linux x86-64.
- **Limits:** one job per tuple and run, each on one processor model; each tuple was seen on one AMD and one Intel
  model across the two runs. A tuple leaves the processor out.
- The x86-64 runs of 26 December 2026 were under emulation and no row rests on them. The statements about the
  four rows of 26 December 2026 are those of that date and are unchanged.

## The sampling kernel's distribution checks - a release step (0.5.5)

Before a release whose simulation code changed, the distribution checks of the sampling kernel are run at their
design size on every supported Python, from the repository root:

    python tests/reference/family_checks.py family-checks.json

It runs the 118 tests listed in `tests/reference/blocking_tests.json` (every family on every route at 200,000
draws, arrivals over 1,000 seeds with and without thinning, their dispersion, independence) at 0.01/118 each,
writes every p-value to the file and exits 1 if one fails. It takes about 40 minutes per interpreter. The same
tests run in the test suite at 5,000 draws (`tests/test_kernel_distribution.py`): at that size they are pins
that catch gross errors - a wrong family, a shared address, a badly scaled draw - and do not stand for the
design-size run. A moderate parameter error, or a rare event that no longer occurs, is seen only at design size.
