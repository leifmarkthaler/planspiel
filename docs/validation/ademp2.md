# ADEMP 2 - protocol

Fixed before any run of the module it describes. Modules A, B, C and D are specified in full and
approved (B-D for an unattended run, 2026-12-11). The percentile cluster bootstrap stays the production default within its ADEMP 1 operating
conditions; nothing here changes production inference unless a rule below says so.

Gates for every module: (1) this protocol committed; (2) generators and deterministic tests; (3) a
pilot (500 repetitions, RNG namespace `pilot2a|...` - modules B-D: `pilot2b|...` to `pilot2d|...`) reported with runtime, failures, bias, coverage,
widths, realized missingness and MC uncertainty; (4) any amendment recorded below, dated, before
(5) the final run (5,000 repetitions, 2,000 resamples, namespace `final2a|...` to `final2d|...`, disjoint from the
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

## Module B - continuous and count outcomes

Approved by the user on 2026-12-11 (02:07), to be built, tested and run unattended overnight; this
specification is committed before any code. Amendments after the pilot are recorded here before the
final run and listed for the user's review; an amendment that would change a decision rule (below) is
not made unattended - the final run then waits.

### Aims

Do the paired, seed-clustered estimands and their intervals (percentile - the default -, BCa, cluster
t) hold for continuous ("grade") and count outcomes - normal, skewed, heavy-tailed, heterogeneous;
across intracluster correlation of the paired differences, potential-outcome correlation and unequal
clusters; Poisson, overdispersed, zero-inflated and rare counts - and at how many seeds? Time-to-event
outcomes and rates with exposure are not in scope.

### Data-generating mechanisms

Full data per repetition; seeds independent; each seed s has N_s subjects - equal clusters N_s = 10;
unequal clusters N_s = 2 or 18 with probability 1/2 each. Every repetition's data come from
`random.Random("<namespace>|<setting>|data|<rep>")`.

**Continuous.** The paired difference of subject i in seed s,

    D_si = delta_si + kappa_s + c_s + d_si

- c_s ~ N(0, rho sigma_D^2): the seed component; rho is the intracluster correlation of the
  differences.
- d_si: the subject component, variance (1 - rho) sigma_D^2, its shape:
  - `normal`: sqrt((1 - rho) sigma_D^2) Z, Z ~ N(0, 1);
  - `skewed`: scaled (exp(Z) - e^(1/2)) / sqrt((e - 1) e) - a standardized lognormal(0, 1), mean 0,
    variance 1, skewness about 6.2;
  - `heavy`: scaled T / sqrt(3), T = Z / sqrt(chi2_3 / 3), chi2_3 the sum of three squared independent
    N(0, 1) - Student t with 3 degrees of freedom, variance 1;
  - `heterogeneous`: scaled Z m_s, m_s = 0.5 / sqrt(1.25) or 1.5 / sqrt(1.25) per seed with probability
    1/2 (variance differing between seeds, mean variance 1), and the effect varying by a subject
    covariate (below).
- sigma_D^2 = 1.6 (weak potential-outcome correlation: unit marginal variances, correlation 0.2,
  var(Y1 - Y0) = 2 (1 - 0.2)) or 0.4 (strong: correlation 0.8).
- delta_si: `null` delta = 0; `shift` delta = 0.3; for `heterogeneous` under shift, delta_si =
  0.3 (1 + 0.8 (2 X_si - 1)), X_si ~ Bernoulli(0.5) - mean 0.3.
- kappa_s: 0, except unequal clusters under shift: +0.1 for N_s = 2, -0.1 for N_s = 18 (the effect
  differs with world size, so the estimands differ).

Truths: equal clusters - delta for both estimands (0 or 0.3). Unequal clusters, shift - patient-weighted
E[sum D] / E[sum N] = (2 (0.4) + 18 (0.2)) / 20 = **0.22**; seed-weighted (0.4 + 0.2) / 2 = **0.30**;
null - 0.

**Counts.** Subject means lambda_a,si = exp(alpha + u_s + v_si + a log(rr)), u_s ~ N(0, 0.5^2) (seed),
v_si ~ N(0, 0.5^2) (subject, shared by both arms - the pairing), a = 0 reference, 1 agent; Y_0, Y_1
drawn independently given the means:

- `poisson`: Y_a ~ Poisson(lambda_a);
- `overdispersed`: Y_a ~ Poisson(lambda_a G_a), G_a ~ Gamma(shape 1, scale 1) independent per arm
  (negative binomial, dispersion k = 1);
- `zero_inflated`: with probability 0.4 the subject is a structural zero in both arms (Y_0 = Y_1 = 0),
  else Poisson;
- `rare`: Poisson with alpha = log(0.2).

alpha = log(2) except `rare`; rr = 1 (`null`) or 0.7 (`shift`). Truth (both estimands - u_s does not
depend on N_s): E[D] = (rr - 1) e^alpha e^0.25, times 0.6 for `zero_inflated`: shift - poisson and
overdispersed **-0.770 4**, zero_inflated **-0.462 2**, rare **-0.077 04**; null - 0. (e^0.25 =
1.284 025; 2 x 1.284 025 x 0.3 = 0.770 415.) The D_s, N_s per seed enter the estimators as for binary
outcomes.

### Settings

- Continuous core: shape (4) x clusters (equal; unequal - both estimands) x effect (null, shift) x
  S (10, 30, 100), rho = 0.30, sigma_D^2 = 1.6: 72 setting-estimand rows per method.
- Continuous stress (normal, equal, patient-weighted): rho 0.05 and 0.70 (sigma_D^2 1.6), and
  sigma_D^2 = 0.4 (rho 0.30), each x effect x S: 18.
- Counts: distribution (4) x clusters (equal; unequal - both estimands) x effect x S: 72.
- Negative control (percentile): continuous normal, equal, rho 0.70, shift, the bootstrap resampling
  subjects instead of seeds, x S: 3.

165 rows per method; 500 repetitions in the pilot, 5,000 final (coverage MCSE about 0.3 points),
2,000 resamples, alpha 0.05; namespaces `pilot2b` and `final2b`.

### Methods and measures

Percentile (production), BCa and cluster t - exactly as in ADEMP 1 (`stats`). Measures as in ADEMP 1:
bias with MCSE, empirical and model SE, RMSE, coverage (conditional, with MCSE; unconditional),
width, rejection of 0 (type I error under null, power under shift), degenerate and zero-width
intervals, failures. Adequate: coverage >= 0.95 - 3 MCSE - 0.01, as in ADEMP 1.

### Decisions fixed now

1. **Validated conditions per outcome kind.** For continuous outcomes, and separately for counts, the
   smallest S in {30, 100} at which the percentile interval is adequate in every setting of that kind
   (core and stress; for counts `rare` separately as its own regime) is reported as the validated
   condition. The change to the reports' operating-condition warnings that follows is proposed in the
   results and applied only after the user's review - not unattended.
2. Every setting where the percentile interval is inadequate is listed, with its regime (shape, rho,
   clusters, estimand) - these become named warnings in the same proposal.
3. The ADEMP 1 replacement rule (an alternative adequate in >= 2/3 of the settings with S >= 30 where
   the percentile is not, and nowhere more than 1 point worse) is evaluated per outcome kind and
   reported; no default changes from this module.
4. The negative control must be detected (coverage below the adequacy threshold at rho 0.70) at every
   S; otherwise it is a defect of the benchmark, fixed before any conclusion.
5. Type I error: under null, rejection outside 0.05 +- (3 MCSE + 0.01) is reported per setting.

### Cost

About 2 hours for the final run on 6 cores (ADEMP 1's measured rate, scaled to 165 rows), about 12
minutes for the pilot.

### Amendments

None. **Pilot (55f9dda, 500 repetitions, 442 s) reviewed 2026-12-11 03:00, before the final run:** the
negative control detected at every S (coverage 0.53-0.55), the generators' truths as specified, the
percentile interval weak only at 10 seeds in the pilot; projected final run about 75 minutes. No
change to the protocol. The pilot is method development, not a finding: [report](ademp2b-pilot-55f9dda.md).

## Modules C and D - approved for an unattended run

Approved by the user on 2026-12-11 (about 02:40) to follow module B overnight: built, tested, piloted
and run without the user. As for module B: this specification is committed before any code; an
amendment after a pilot is recorded here before the final run; an amendment that would change a
decision rule is not made unattended - that final run then waits for the user. Neither module changes
a production default; what follows from them is proposed in the results.

## Module C - studentized and wild cluster bootstrap

### Aims

Do two intervals not yet in Planspiel - a studentized (bootstrap-t) cluster bootstrap and a wild
cluster bootstrap inverted from a score test - hold where the percentile interval was weak in ADEMP 1
and may be in module B (few seeds, unequal clusters, rare or skewed outcomes)? Investigation only.

### Notation (both estimands; clusters (D_s, N_s), s = 1..S)

- Patient-weighted theta-hat = sum D_s / sum N_s; seed-weighted theta-hat = mean_s(D_s / N_s).
- Score of seed s at theta: patient-weighted U_s(theta) = (D_s - theta N_s) / N-bar (N-bar the mean
  of N_s); seed-weighted U_s(theta) = D_s / N_s - theta. Both are linear in theta:
  U_s(theta) = a_s - theta b_s.
- Linearised SE: se = sd_s(U_s(theta-hat)) / sqrt(S), sd with divisor S - 1 - exactly
  `stats.t_interval`'s SE.

### Methods

1. **percentile** - the production interval, recomputed on the same data as the reference.
2. **studentized** - B = 2,000 resamples of whole seeds, drawn exactly as `stats.bootstrap_distribution`
   draws them (`random.Random(rep)`, `choices`); per resample b: theta*_b and se*_b (the formula above
   on the resample, its own N-bar), t*_b = (theta*_b - theta-hat) / se*_b. A resample with se*_b = 0 is a
   failed replicate and left out; more than 1 % failed replicates (more than 20), or se = 0 in the
   sample, make the interval unavailable (a failure). Interval [theta-hat - q(1 - alpha/2) se,
   theta-hat - q(alpha/2) se], q the type-7 quantiles (`stats.quantile`) of the t*. No further
   finite-sample correction.
3. **wild_rademacher** and 4. **wild_webb** - a score test with the null imposed, inverted:
   - T(theta0) = mean_s U_s(theta0) / (sd_s U_s(theta0) / sqrt(S)) (sd divisor S - 1);
   - bootstrap: B = 999 multiplier vectors w_b (fixed per repetition: `random.Random(rep)`; Rademacher
     +-1 with probability 1/2; Webb six-point +-sqrt(1/2), +-1, +-sqrt(3/2), each 1/6), the scores
     under the null U*_s = w_s U_s(theta0) - not re-centred (the null makes their mean 0) -, T*_b the
     same statistic on U*;
   - p(theta0) = (1 + #{b : |T*_b| >= |T(theta0)|}) / (B + 1), two-sided and symmetric; if the sd in
     T(theta0) is 0, p = 1 when the mean is 0, else 0;
   - the interval {theta0 : p(theta0) > alpha}, found by bisection on each side between theta-hat and
     theta-hat -+ 6 se (tolerance 1e-4 se, at most 40 steps), the same w_b for every theta0 (so p is a
     deterministic function of theta0). The set is checked on a grid of 25 equally spaced points over
     [theta-hat - 6 se, theta-hat + 6 se]: if the accepted points are not contiguous the interval is the
     outermost accepted range and the repetition counted as "disconnected"; if p > alpha still at an end
     of the range the interval is unavailable ("unbounded", a failure); se = 0 is a failure.
     Linearity in theta0 makes every evaluation cost O(B) after an O(B S) precomputation.
   Failures and their reasons are counted per method; unconditional coverage counts a failure as
   not covering.

### Settings - where the percentile interval is under strain, S in {10, 30}

- Binary (ADEMP 1's generators, unchanged): fixed clusters, between-seed variation none / strong,
  rate common / rare, effect null / rr0.5 (16); unequal clusters, effect null / rr0.5, both estimands (8).
- Continuous (module B's generators): skewed and heavy, clusters equal / unequal (both estimands),
  effect null / shift, rho 0.30, var 1.6 (24).
- Counts (module B's generators): overdispersed and rare, clusters equal / unequal patient-weighted,
  null / shift (16).

64 settings x 4 methods; 500 repetitions in the pilot, 5,000 final; namespaces `pilot2c`, `final2c`.
Runtime contingency fixed now: if the pilot projects the final above 4 hours on 6 cores, the final
uses 2,000 repetitions (recorded as an amendment; the adequacy threshold follows its MCSE).

### Decisions fixed now

1. Per outcome kind (binary, continuous, count), the ADEMP 1 replacement rule (an alternative adequate
   in at least 2/3 of the settings with S >= 30 where the percentile is not, and nowhere more than 1
   point worse) - reported; a change of the production default is only proposed.
2. Rademacher against Webb at S = 10: the one with fewer settings below the adequacy threshold is
   named; ties - Webb (fewer distinct draws are Rademacher's known weakness at small S).
3. Failures above 1 % of repetitions in a setting make that method inadequate there, whatever its
   conditional coverage.

## Module D - multiplicity

### Aims

Does the production Bonferroni family (`primary_contrasts`: intervals at alpha / m) control the
family-wise error rate for three agents compared with one reference on shared seeds?

### Data-generating mechanism

Per seed s, N_s subjects (equal 10; unequal 2 or 18 with probability 1/2); for each subject the three
contrasts' paired differences jointly normal:

    (D_1, D_2, D_3)_si = delta + c_s + d_si,   c_s ~ N3(0, rho var R(r)),   d_si ~ N3(0, (1 - rho) var R(r))

R(r) = (1 - r) I + r 1 1' (equicorrelation r), rho = 0.30, var = 1.6. r = 0.5 (positive - typical of a
shared reference arm), 0.1 (weak), -0.4 (negative; feasible as r > -1/2). delta: `global` (0, 0, 0) or
`partial` (0, 0, 0.3). Missingness variant: each D_j,si missing independently with probability 0.10
(complete case per contrast, as production). Truths: delta_j for both estimands (no cluster-size
dependent effects).

### Settings

null pattern (2) x r (3) x clusters (equal; unequal patient-weighted) x S (30, 100) without
missingness (24), plus the missingness variant at r = 0.5 (8): 32 settings. Methods on the same
resamples (one bootstrap per contrast, the indices drawn as in production with `random.Random(rep)`):
**bonferroni** (percentile at alpha / 3 - production for a family of three) and **unadjusted**
(percentile at alpha - a negative control). The family size stays 3 even if a contrast had no
estimate. 500 repetitions pilot, 5,000 final; namespaces `pilot2d`, `final2d`.

### Measures

FWER: the share of repetitions in which any contrast with true delta 0 has an interval excluding 0;
simultaneous coverage (every contrast's interval covers its truth); per-contrast coverage; power of the
non-null contrast (partial); failures (no estimate).

### Decisions fixed now

1. Bonferroni stays if its FWER <= 0.05 + 3 sqrt(0.05 x 0.95 / n) (5.925 % at 5,000) in every setting;
   settings above are named and a remedy proposed, not applied.
2. The unadjusted negative control must exceed that limit in every global-null setting with r = 0.1;
   otherwise the benchmark has a defect, fixed before any conclusion.
3. Simultaneous coverage below the ADEMP adequacy threshold is reported per setting.
4. Holm deferred.

### Pilots of C and D (55f9dda, 500 repetitions) - reviewed 2026-12-11 03:00, before the final runs

- C: 616 s - the final at 5,000 repetitions projects to about 1.7 hours, below the 4-hour contingency:
  5,000 repetitions stay. No amendment. [Report](ademp2c-pilot-55f9dda.md).
- D: 262 s. The unadjusted negative control exceeds the limit everywhere (FWER 0.13-0.22). Bonferroni
  exceeds it at 30 seeds (0.07-0.10): its per-contrast coverage is about 0.965 against a nominal 0.983,
  the unadjusted percentile's about 0.93 against 0.95 - the known small-S under-coverage of the
  percentile interval, carried into the tails Bonferroni uses (checked: consistent with
  1 - 0.93^3 for the unadjusted family). Not a defect of the benchmark; no amendment - the final run
  decides. [Report](ademp2d-pilot-55f9dda.md).

Afterwards (own designs): a simulation-based power tool with the exact planned estimand, seed unit,
cluster sizes, missingness, multiplicity and production decision rule; survival / RMST with an
event, censoring and competing-event contract.

## Note - 2026-12-26, before the reruns for 0.5.5

Modules A to D are run again with the code of 0.5.5: the pilots on 26 December 2026, the final runs after this
note. This is a note, not an amendment: no rule changes.

- **What changed in the code:** the percentile interval of the product (`stats.percentile_interval`), which
  every module uses, is now computed through `scipy.stats.bootstrap` with a PCG64 generator. The alternative
  methods of module C and the bounds of module A are the modules' own code, as before.
- **What did not change:** the data-generating mechanisms and their RNG namespaces (the reruns reproduce the
  earlier data), the estimands, the performance measures, and each module's decisions and thresholds, with the
  amendments recorded above.
- **Standing of the results:** the 0.5.5 results replace the 0.5.4 ones as the basis of the tested conditions
  ([conditions.md](conditions.md)) once that table is regenerated from all reruns; the earlier result files stay
  as the record of 0.5.4.
