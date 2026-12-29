# ADEMP 3 - action-level intervention effects - protocol (revision 3, approved and frozen 2026-12-11)

Revision 2 follows the protocol review of 2026-12-11;
revision 3 its second review: Z made a genuine stochastic null, the ratio estimators' cluster-t standard
error specified, the negative-control acceptance on one prespecified setting with diagnostics, R's
applied truths completed. After
approval it moved here and is committed before any code of the benchmark.
Gates as ADEMP 2: protocol committed - generators and deterministic tests - pilot (500 repetitions,
namespace `pilot3|...`) - amendments recorded before - the final run (5,000 repetitions, 2,000 resamples,
namespace `final3|...`, disjoint). No production inference changes before the user's review of the
final results.

## 1. Aims

Can Planspiel attach valid intervals to the effects of action-level interventions, for which estimands,
with which method, from how many independent seeds? In particular:

1. attempting an intervention against the effect among applied ones (a conditional, selected estimand);
2. recipient, peer, total-system and per-subject system effects under partial interference;
3. world-weighted against patient-weighted, and - with several branches per seed - branch-weighted against
   seed-weighted targets;
4. the seed as the independent unit when several branches share one world.

Out of scope: all-decider against named-decider interventions (no generator has simultaneous deciders -
a later module); model agents; late interventions in long worlds.

## 2. Data-generating mechanisms

Generated from the reference scenarios' closed forms (no kernel, no Gleitzeit), Python's
`random.Random("<namespace>|<setting>|data|<rep>")`. A world = one seed. Each subject: X ~ Bernoulli(0.5),
U ~ Uniform(0, 1); p(t, X): untreated 0.20 / 0.40, treated 0.10 / 0.20, times a world factor r_s where
stated; Y(t) = 1[U < p(t, X)]. A branch replaces one action of the original and the policy continues
(never several interventions in one branch); every branch is compared with the original world.

| DGM | world | policy; intervention | recipient chosen | branches per seed |
|---|---|---|---|---|
| I independent | N singles | treat_none; do(treat) | uniformly | 1 |
| S shared, 1 slot | P pairs (N = 2P), one slot per pair | treat_all; do(first: not treat) | the FIRST patient of a uniformly chosen pair | 1 |
| N shared, 2 slots (negative control) | P pairs, two slots | as S | as S | 1 |
| R informative rejection | N singles | treat_none; do(treat), refused with probability rho(X) = 0 (low) / 0.8 (high); a refusal restores the original action and leaves the rest of the world unchanged | uniformly | 1 |
| Z stochastic null | N singles; each subject independently of X benefits (p(1, X) = 0.5 p(0, X)) or is harmed (p(1, X) = 1.5 p(0, X)), equally likely | treat_none; do(treat) | uniformly | 1 |
| M multi-branch (clustering) | N = 10 singles, world factor r_s in {1 - d, 1 + d} equally likely | treat_none; do(treat) | K distinct subjects, uniformly without replacement, one branch each | K |

World sizes: equal (N = 5 singles, P = 5 pairs) or unequal (N in {2, 10}, P in {2, 10}, equally likely).
M: d in {0.5 (moderate), 0.8 (strong - the negative-control setting)}; K = 4 (equal), K in {2, 8} equally
likely and independent of r_s (unequal), or K = 8 if r_s = 1 + d else 2 (informative); plus, for d = 0.8
only, K = 8 (equal) - the prespecified negative-control setting (section 6). Seeds S in
{10, 30, 100}.

**Peers** are every other subject of the world. With one slot per pair the peer sum equals the pair
partner's effect (no other subject is affected) - stated, not assumed in general.

## 3. Estimands and population truths (exact values used in every calculation)

Per branch b in world s: D_b (recipient's Y(intervention) - Y(original)), Z_b (sum over peers),
T_b = D_b + Z_b (total system), with N_s subjects.

| Estimand | Definition |
|---|---|
| recipient | E[D] |
| peer sum | E[Z] |
| total system | E[T] |
| system per subject, world-weighted | E[T_s / N_s] (each world counts once) |
| system per subject, patient-weighted | E[T] / E[N] |
| M: branch-weighted | mean over all branches (worlds with more branches count more) |
| M: seed-weighted | mean over seeds of each seed's branch mean |
| R: attempted | over eligible attempts, the actual branch outcome minus the original (a refusal: the original action restored, contributing 0) |
| R: applied | over applied interventions only - conditional on application |

Truths (fixed sizes in brackets):

| DGM | recipient | peer sum | total | per subject, world-weighted | per subject, patient-weighted |
|---|---|---|---|---|---|
| I | -0.15 | 0 (structural) | -0.15 | -0.15 E[1/N] = -0.045 [N = 5: -0.03] | -0.15 / E[N] = -0.025 [-0.03] |
| S | +0.15 | -0.15 | 0 (stochastic null) | 0 | 0 |
| N | +0.15 | 0 (structural) | +0.15 | +0.15 E[1/(2P)] = +0.0225 [P = 5: +0.015] | +0.15 / E[2P] = +0.0125 [+0.015] |
| R attempted | -0.07 | 0 (structural) | -0.07 | -0.07 x 0.3 = -0.021 [-0.014] | -0.07 / 6 = -0.0116667 [-0.014] |
| R applied | -0.1166667 (= -0.07 / 0.6) | 0 | -0.1166667 | -0.1166667 x 0.3 = -0.035 [N = 5: -0.0233333] | -0.1166667 / 6 = -0.0194444 [-0.0233333] |
| Z | 0 (stochastic null: E[p(1) - p(0)] = 0.5 (-0.5) E[p0] + 0.5 (+0.5) E[p0] = 0; individual effects -1, 0, +1) | 0 (structural) | 0 | 0 | 0 |
| M (any d) | E[r_s] x -0.15 = -0.15 | 0 | -0.15 | n/a (recipient only) | n/a |
| M, informative K, d = 0.5: branch-weighted | (8 x -0.225 + 2 x -0.075) / 10 = -0.195 | | | | |
| M, informative K, d = 0.5: seed-weighted | (-0.225 - 0.075) / 2 = -0.15 | | | | |

(R applied: application is independent of the world's size, so the size factors are those of R
attempted. E[1/N] = 0.3 and E[N] = 6 for N in {2, 10}; E[1/(2P)] = 0.15 and E[2P] = 12 for P in {2, 10}. R:
P(applied) = 0.5 + 0.5 x 0.2 = 0.6. M with d = 0.8: informative branch-weighted (8 x -0.27 + 2 x -0.03) / 10
= -0.222, seed-weighted -0.15.) The hypothetical universally applied effect in R is -0.15 - never observed,
not a target.

**Structural zeros** (peer sums in I, N, R, Z) are exactly 0 in every repetition: generator and oracle
checks, zero-width intervals expected - not tests of type I error. **Stochastic nulls** (S total and
per-subject system, Z recipient) are 0 in expectation with nonzero realized effects: their rejection rate
is the type I error.

## 4. Methods

1. **percentile**: the production cluster bootstrap over seeds.
2. **cluster t** over seeds, Student t with S - 1 degrees of freedom. For a seed-weighted mean, the
   standard error of the seed means. For a ratio estimand - branch-weighted, patient-weighted, applied-only
   - theta-hat = sum_s A_s / sum_s B_s (A_s: the seed's summed effects, B_s: its branches, subjects or
   applied interventions), with the linearised standard error

       SE(theta-hat) = sqrt( sum_s (A_s - theta-hat B_s)^2 / (S (S - 1) B-bar^2) ),   B-bar = sum_s B_s / S

   - the variation of numerator and denominator together. Implemented once, used by the benchmark and (if
   adopted) by reports; tested against a hand computation on fixed data with informative branch counts and
   with applied-only subsets, and against stats.t_interval where both apply. The percentile bootstrap
   resamples seeds and recomputes the same ratio - both methods target the same estimand.
3. **branch bootstrap** (negative control, M only): branches resampled as if independent - for the SAME
   estimand as 1 and 2.

An applied-effect estimate with no applied intervention in the replication, or in a bootstrap resample,
is undefined: counted as a failure (the replication's interval fails; a resample is redrawn up to 3 times,
then the interval fails).

## 5. Performance measures

Population coverage is primary (against the truths above). Reported per setting, estimand and method: bias
and its MCSE, empirical SE, unconditional coverage (failures count as non-covering) and conditional
coverage (diagnostic), mean width, failures, zero-width intervals, rejection rate for stochastic nulls,
effective independent seeds. The realized sample effect is reported as a diagnostic only - for a complete
paired sample it is the estimator itself. R: applied and attempted estimates side by side; each interval's
coverage of its own truth, and the applied interval's coverage of the attempted truth (to show it must not be
read as one).

## 6. Decisions fixed now

1. **Interval selection, per estimand.** A method is adequate for an estimand if in every applicable
   setting at S = 30 and S = 100: unconditional coverage >= 0.95 - 3 MCSE - 0.01 (0.9308 at 5,000), failures
   <= 1 %, and for stochastic nulls a rejection rate <= 0.05 + 3 MCSE + 0.01. Among adequate methods the one
   with the smaller mean width; within 2 % of each other, percentile (the production method). No adequate
   method: the estimand stays descriptive in reports, with the reason. Minimum for an interval in reports:
   30 independent seeds. The pilot is not used to choose; only the final run decides.
2. **Attempted is primary** whenever interventions can be refused: reports show the attempted effect first
   and the applied one marked conditional, with the eligible, attempted, refused, applied and failed counts.
3. **Several estimands** in one report are marginal and labelled exploratory; no simultaneous coverage is
   claimed (none is validated here).
4. **Negative controls.** One prespecified strong-clustering setting: M with d = 0.8, K = 8 branches per
   seed (equal), S = 100. Expected: within-seed correlation of branch effects about Var(r) (E[p0 - p1])^2 /
   Var(D) = 0.64 x 0.0225 / 0.1275 = 0.11, a design effect about 1 + 7 x 0.11 = 1.8, so the branch bootstrap's
   interval too narrow by about sqrt(1.8) = 1.34 and its coverage near 0.86. Measured and reported for every
   M setting: the within-seed correlation of branch effects, the empirical variance inflation (the
   estimator's empirical variance against the branch bootstrap's), and the coverage difference between the
   branch bootstrap and the cluster-aware methods. Required: the branch bootstrap below the adequacy
   threshold in the prespecified setting. If it is not, the diagnostics decide whether the generated
   dependence was too weak (a design defect, fixed by amendment) or the implementation is wrong. Elsewhere
   under-coverage is reported, not required. The structural zeros must be exactly 0 in every repetition.
5. Any change after the pilot is an amendment recorded here, dated, before the final run.

## 7. Settings and cost

DGMs I, S, N, R, Z x {equal, unequal} x S {10, 30, 100} = 30 settings; M x d {0.5, 0.8} x K {equal, unequal,
informative} x S {10, 30, 100} = 18, plus M with d = 0.8 and K = 8 at S {10, 30, 100} = 3: 51 settings. Closed-form generation is cheap: the final run about 45-60 minutes on
6 cores (ADEMP 2's measured rate per setting and method), the pilot about 6 minutes. Building: generators,
truths and deterministic tests about one day.

## 8. Amendments

None yet. Any change after this commit is recorded here, dated, with its reason, before the final run.

**Note - 2026-12-26, before the rerun for 0.5.5.** The benchmark is run again with the code of 0.5.5: the pilot
on 26 December 2026, the final run after this note. This is a note, not an amendment: no rule changes.
The module resamples with its own code (NumPy generators seeded per repetition), not through
`stats.percentile_interval`, so the change of the product's percentile interval to `scipy.stats.bootstrap` does
not reach it; its pilot gave the earlier pilot's coverage in every row. The data-generating mechanisms and their
RNG namespaces, the estimands, the performance measures and the decisions of section 6 are unchanged. The 0.5.5
results replace the 0.5.4 ones as the basis of the tested conditions ([conditions.md](conditions.md)) once that
table is regenerated from all reruns; the earlier result files stay as the record of 0.5.4.
