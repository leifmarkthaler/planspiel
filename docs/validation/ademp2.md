# ADEMP 2 - protocol

Fixed before any run of the module it describes. Module A is specified in full and approved; modules
B-D are proposed and need their own protocol gate (an exact specification committed here) before they
are built. The percentile cluster bootstrap stays the production default within its ADEMP 1 operating
conditions; nothing here changes production inference unless a rule below says so.

Gates for every module: (1) this protocol committed; (2) generators and deterministic tests; (3) a
pilot (500 repetitions, RNG namespace `pilot2a|...`) reported with runtime, failures, bias, coverage,
widths, realized missingness and MC uncertainty; (4) any amendment recorded below, dated, before
(5) the final run (5,000 repetitions, 2,000 resamples, namespace `final2a|...`, disjoint from the
pilot's). Every setting reported, conditional and unconditional results; artifacts with the engine
identity. Defaults are not tuned on final results outside the rules fixed here.

## Module A - informative missingness

### Aims

How does the complete-case paired analysis (today's production behaviour: pairs with an outcome under
both agents, percentile cluster bootstrap over seeds) behave when outcomes are missing, by mechanism?
Do the worst/best-case bounds (`stats.bounds`) always contain the realized full-data sample estimand
when they are reported as available?

### Data-generating mechanisms

Two policies: a reference (arm 0) and an agent (arm 1). Per seed s a cluster of subjects; per subject i
an observed risk group X ~ Bernoulli(0.5) and a shared disturbance U ~ Uniform(0, 1); potential outcomes
Y_a = 1[U < p_a]. Generated with Python's `random.Random("<namespace>|<setting>|data|<rep>")`.

| DGM | cluster sizes | untreated risk p0 |
|---|---|---|
| strong | 10 | r_s x m_X, r_s in {0.10, 0.40} per seed (equally likely), m_X = 0.6 (X = 0) or 1.4 (X = 1) |
| unequal | 2 or 18 per seed (equally likely) | b x m_X, b = 0.40 (size 2) or 0.20 (size 18), m_X as above |

Effects: **null** (discordant): p1 = 1.5 p0 or 0.5 p0, equally likely per subject - equal marginal
risks, outcomes discordant; **rr0.5**: p1 = p0 / 2. All risks stay below 1 (largest 0.84).

Population truths (agent minus reference):

| DGM | effect | patient-weighted | seed-weighted |
|---|---|---|---|
| strong | null | 0 | 0 |
| strong | rr0.5 | -0.125 (E[p0] = 0.25) | -0.125 |
| unequal | null | 0 | 0 |
| unequal | rr0.5 | (2 x -0.20 + 18 x -0.10) / 20 = -0.11 | (-0.20 - 0.10) / 2 = -0.15 |

Missingness - applied to the full data; a subject-arm value missing means its outcome under that
agent is unknown, a cluster-arm loss means the agent's whole world for that seed failed (no subject of
that world observed under that agent). q is the target marginal rate (0.10 or 0.30).

| Mechanism | unit | equation |
|---|---|---|
| none | - | control (once per DGM x effect x S; not crossed with q) |
| subject MCAR | subject-arm | P(missing) = q, independently per subject and arm |
| subject MAR | subject-arm | P(missing \| X) = 0.5 q (X = 0) or 1.5 q (X = 1) - depends on the observed group |
| subject MNAR | subject-arm | P(missing \| Y_a) = c_a (Y_a = 0) or 3 c_a (Y_a = 1), c_a = q / (1 + 2 pi_a), pi_a = E[p_a] of the DGM and effect - depends on the outcome itself |
| subject MNAR, differential | subject-arm | as subject MNAR, in the agent's arm only; the reference arm complete |
| cluster MCAR | cluster-arm | P(world lost) = q, independently per seed and arm |
| cluster informative, differential | cluster-arm | agent's arm only: P(lost) = min(1, q x A_s / E[A]), A_s the share of adverse outcomes in the seed's world under the agent, E[A] its mean over seeds - worlds with more adverse outcomes fail more often |

pi_a: strong - pi_0 = 0.25, pi_1 = 0.25 (null) or 0.125 (rr0.5); unequal - pi_0 = the patient mean of
p0 = (2 x 0.40 + 18 x 0.20) / 20 = 0.22, pi_1 = 0.22 (null) or 0.11 (rr0.5). Realized rates are
reported (the informative cluster mechanism's cap at 1 can lower it). E[A], the seed mean of the
world's adverse share under the agent: strong - 0.25 (null) or 0.125 (rr0.5); unequal - (0.40 + 0.20) / 2
= 0.30 (null) or 0.15 (rr0.5) - a seed mean, not the patient mean pi_1.

Settings: 2 DGMs x 2 effects x (1 control + 6 mechanisms x 2 rates) x S in {30, 100} = **104**; each
analysed for both estimands on the same data.

### Estimands

Patient-weighted and seed-weighted risk difference (stats.py), the same target before and after
masking. Two references per repetition:

- the **population truth** (table above);
- the **realized full-data sample estimand**: `stats.estimate` on the full data before masking.

### Methods

1. **Complete case** - production: per seed the pairs with an outcome under both agents (a seed with
   none contributes nothing), `stats.estimate` and the percentile `stats.cluster_bootstrap` (2,000
   resamples, rng seed = repetition).
2. **Bounds** - production `stats.bounds` logic (shared through `stats.bounds_from_values`): every
   subject of a seed whose world is observed under at least one agent; a missing outcome set to its
   worst and best value (0/1). Patient-weighted only (no seed-weighted bounds exist): reported
   unavailable for the seed-weighted estimand, and **unavailable** for a repetition in which a world is
   lost under both agents (its subjects unknown - not identified). With world sizes known only from an
   observed arm, the bounds' denominator is the subjects seen.

### Performance measures

Per setting and estimand: realized missingness (subject-arm share missing; cluster-arm share lost);
complete case - bias against the population truth (mean estimate - truth) with MCSE, displacement
against the sample estimand (mean of estimate - sample estimand), empirical SE, RMSE, coverage of the
population truth (conditional on an interval; unconditional - no estimate or no interval counts as not
covering), raw exclusion of 0, **false superiority** under the null by the production rule (`favours`:
an interval excluding 0, not of zero width, from >= 10 seeds with a complete pair), zero-width
intervals, repetitions without any estimate (no complete pair), mean effective seeds; bounds -
availability, **sample containment** (bounds contain the realized full-data sample estimand), population
containment, mean width.

### Decisions fixed now

1. **Sample containment**: in every setting, wherever bounds are available, they must contain the
   realized full-data sample estimand in every repetition. Any failure is a defect, fixed before a
   release; it is also tested deterministically (zero complete pairs, one arm missing, both arms
   missing, unequal clusters, a world lost under one agent, under both).
2. **Population containment** below 100 % is reported, not a defect (sampling variability).
3. **Complete-case bias**: a mechanism class is named in the reports' operating-condition warnings
   when, in any of its settings, |bias| > 4 MCSE **and** |bias| > 0.01 (an absolute risk difference
   of one percentage point - the practical threshold). Not exceeding it is not evidence of absence of
   bias; the table reports every bias.
4. **False superiority**: under the null the production rule should name a winner in at most
   0.05 + 3 MCSE of repetitions; a mechanism class exceeding it in any setting is named in the warnings.
5. No correction method (IPW, imputation) is adopted by this module - they need identification
   assumptions specified first.

### Cost

About 104 settings x 2 estimands x 2,000 resamples; from ADEMP 1's measured rate, ~45 minutes on 6
cores for the final run, ~5 minutes for the pilot - recalculated after the pilot.

### Amendments

**Amendment 1 - 2026-12-11, before the pilot (no data generated yet).** The full data of a repetition
are generated once per DGM, effect and S - `random.Random("<namespace>|<dgm>-<effect>-S<S>|data|<rep>")`
- and shared by the control and all six mechanisms at both rates; the masking draws from its own stream
`"<namespace>|<setting>|mask|<rep>"`. So mechanisms are compared on identical data (as ADEMP 1 compared
methods), and the realized full-data sample estimand is the same across them. The text above said
"<setting>|data|<rep>", which would have generated different data per mechanism.

**Amendment 2 - 2026-12-11, after the pilot (7033050, 500 repetitions, 505 s), before the final run.**
Decision 4 compared every mechanism with the absolute limit 0.05 + 3 MCSE. The pilot showed that the
control without missing data already exceeds it in one setting - unequal clusters, seed-weighted, 30
seeds: 10 % (ADEMP 1: 7.8 %; a known operating condition, already warned for) - and every mechanism in
that setting inherited the flag although missingness did not cause it (MCAR 8.4-9.6 % against the
control's 10 %). Decision 4 now: a mechanism class is named when, in a null setting, its false
superiority exceeds the absolute limit **and** its own control (same DGM, effect, S and estimand) by
more than 3 x sqrt(p_m(1 - p_m)/n + p_c(1 - p_c)/n); the controls above the limit are reported
separately as the baseline. Decisions 1-3 and 5 unchanged. The pilot's other results did not prompt
changes: sample containment 100 % wherever available; bias flags where theory expects them (MAR with an
effect that differs by the observed group; MNAR; differential and informative mechanisms), none for
MCAR. Runtime recalculated: ~85 minutes for the final run on 6 cores (the protocol estimated 45).

**Amendment 3 - 2026-12-11, before the final run (a final run started from d7b8f24 was stopped
unfinished after an external review; it wrote no results and none were seen).** Decision 4 as amended
compared a mechanism with its control by the standard error of two independent proportions. But a
mechanism and its control share each repetition's full data (amendment 1), so the comparison is paired.
Decision 4 now: per repetition r, d_r = F_m,r - F_c,r with F the false-superiority indicator of the
production rule (mechanism m, its control c: same DGM, effect, S, estimand, repetition); a mechanism
class is named when, in a null setting, its false-superiority rate exceeds the absolute limit
0.05 + 3 MCSE **and** mean(d) > 3 x sd(d) / sqrt(n) (when sd(d) = 0: mean(d) > 0). The per-repetition
indicators of every null setting are stored in the results (a string of 0/1 per row), so the decision
can be recomputed independently. Reporting, also fixed now: (a) the pilot's files stay exactly as
generated (their verdict under the original decision 4); the pilot is re-analysed under amendment 3 in
separate files - the same namespace `pilot2a` reproduces its data exactly - and both are shown;
(b) bounds availability gets its own table, every setting below 50 % listed (a bound that is rarely
available protects little); (c) for the differential mechanisms q is the rate in the affected (agent's)
arm - about q/2 over both arms - stated in the report. Decisions 1-3 and 5 unchanged.

## Modules B-D - proposed, not approved

Each needs its exact specification committed here first. Amendments already required by the review:

- **B continuous and counts**: the joint potential-outcome generator and analytical means specified;
  skewed and heavy-tailed differences centred; stress settings for intracluster correlation of the
  paired differences (0.05, 0.30, 0.70), weak/strong potential-outcome correlation, heterogeneous
  effects - not fully crossed; both estimands with unequal clusters; count differences only (rates with
  exposure deferred); operating conditions extended only to tested regimes; computations shared with C.
- **C studentized and wild cluster bootstrap**: algorithms fixed mathematically before coding
  (linearised SE and finite-sample correction, quantile convention, zero SE in the sample and in
  replicates, failure denominators and their place in unconditional coverage; for wild: the estimating
  score U_s(theta) = D_s - theta N_s or the seed mean minus theta, centring, null imposition,
  studentization, Rademacher and Webb multipliers compared, p-value convention, inversion grid, range
  and resolution, disconnected or unbounded acceptance sets); investigation only - the binary default
  changes only by the ADEMP 1 rule; outcome-specific recommendations defined in advance if wanted.
- **D multiplicity**: global and partial nulls, positive, weak and (where feasible) negative
  correlation between contrasts; the joint generator and the true-null family specified; the family
  size fixed even when a contrast is unavailable; FWER among true nulls, simultaneous and per-contrast
  coverage, power, failures; Bonferroni stays if FWER <= 5.925 % (0.05 + 3 MCSE at 5,000 repetitions)
  in every setting; Holm deferred.

Afterwards (own designs): a simulation-based power tool with the exact planned estimand, seed unit,
cluster sizes, missingness, multiplicity and production decision rule; survival / RMST with an
event, censoring and competing-event contract.
