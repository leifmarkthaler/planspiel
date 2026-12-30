# Statistical Foundations of Planspiel

## 1. Simulation as an experimental method

Planspiel is a discrete-event simulation framework for the reproducible evaluation of agents operating in dynamic environments.

Rather than evaluating agents against isolated questions or static datasets, Planspiel evaluates sequences of decisions within evolving simulated worlds. Actions may alter future states, influence subsequent observations, consume shared resources and affect the outcomes of multiple simulated individuals.

The statistical objective is to estimate differences between decision-making policies under controlled experimental conditions, while accounting for environmental stochasticity, dependencies between observations and uncertainty in the resulting estimates.

Although healthcare provides an important application domain, the underlying experimental methodology is domain-independent.

## 2. Experimental design

A Planspiel experiment consists of a population of simulated worlds, a set of decision-making policies and a collection of predefined outcome measures.

Each world is determined by:

- An initial state.
- A scenario configuration.
- A random seed.
- Structural transition mechanisms.
- One or more decision-making policies.

A policy may be a deterministic algorithm, a rule-based system, a human decision-maker or a language-model-based agent.

By evaluating alternative policies under comparable initial conditions, Planspiel supports controlled experiments in which the decision-making policy is the primary experimental intervention.

## 3. Paired experimental comparisons

Planspiel uses a paired experimental design in which alternative agents encounter matched simulated populations.

Let $Y_i(\pi)$ denote the outcome of simulated individual $i$ under policy $\pi$.

The individual paired difference between two policies is:

```math
D_i = Y_i(\pi_A)-Y_i(\pi_B)
```

The average paired difference estimates the effect of replacing one policy with another within the specified simulation model.

Pairing reduces variation attributable to differences in baseline characteristics and environmental conditions. Consequently, differences between policies can often be estimated more precisely than in experiments using independently generated populations.

This approach is closely related to the use of common random numbers in statistical simulation.

## 4. Stochastic processes and common random numbers

Simulated environments contain stochastic processes representing uncertainty in disease progression, external events, observations, resource availability and other environmental factors.

Planspiel provides deterministic, seed-based random-number generation and keyed random disturbances.

Keyed disturbances allow corresponding stochastic variables to remain aligned across alternative trajectories, even when interventions alter the number or ordering of events.

For example, an adverse outcome may be represented as:

```math
Y(a,x)=\mathbf{1}[U<p(a,x)]
```

where:

- $a$ is an intervention.
- $x$ represents baseline characteristics.
- $U$ is an exogenous random variable.
- $p(a,x)$ is the intervention-dependent probability of the outcome.

Alternative interventions may share the same realization of $U$, while producing different outcomes through their effects on $p(a,x)$.

The objective is not to force alternative worlds to remain identical, but to preserve the intended underlying sources of randomness while allowing intervention-dependent consequences to differ.

Importantly, using the same random seed does not, by itself, establish counterfactual equivalence. The interpretation of shared randomness must be defined by the scenario's structural assumptions.

## 5. Statistical units and clustered observations

Individuals within a simulated world are not necessarily statistically independent.

Patients may compete for diagnostic resources, share healthcare personnel or experience common environmental disturbances. Similarly, different world configurations generated from the same seed may share underlying stochastic characteristics.

Planspiel therefore treats the seed as the primary independent sampling unit for statistical uncertainty estimation.

For seed $s$, let $N_s$ denote the number of contributing paired observations and $D_{si}$ the paired difference for individual $i$.

Two relevant estimands are:

### Patient-weighted effect

```math
\hat{\Delta}_{P} = \frac{\sum_s\sum_{i=1}^{N_s}D_{si}} {\sum_s N_s}
```

This estimates the average effect across simulated individuals.

### Seed-weighted effect

```math
\hat{\Delta}_{S} = \frac{1}{S} \sum_{s=1}^{S} \left( \frac{1}{N_s} \sum_{i=1}^{N_s}D_{si} \right)
```

This gives each contributing seed equal weight.

The two estimands coincide under equal contributing population sizes but may differ when cluster sizes vary.

The appropriate estimand depends on the research question and should be specified before the experiment is conducted.

## 6. Estimation of statistical uncertainty

Planspiel uses cluster-level bootstrap resampling to estimate uncertainty in paired outcome differences.

Rather than independently resampling individual observations, entire seed clusters are resampled with replacement. All corresponding individuals and matched policy outcomes remain together during resampling.

This preserves the dependence structure within clusters and the pairing between alternative policies.

Bootstrap confidence intervals quantify uncertainty arising from sampling simulated worlds under the specified model.

They do not automatically account for uncertainty in the structural assumptions or domain parameters of the simulation.

The reliability of these intervals depends on the number of independent seeds, the distribution of outcomes and the statistical properties of the estimator. Rare events and small numbers of clusters require particular caution.

### Reporting within empirically tested operating conditions

The reporting rules are fixed in advance using the simulation studies (ADEMP 1–3). Eligibility is evaluated on the recorded experiment. For example, missing outcomes can withhold an interval and zero spread can withhold a direction. The analyst does not choose a different interval method after seeing the estimate. The table of [tested operating conditions](validation/conditions.md) is generated from the archived study results. Each comparison is placed in one of three states:

| State | Reported |
|---|---|
| Within empirically tested operating conditions | the estimate and the recommended interval |
| Known inadequate (tested, coverage below the criterion) | the estimate only |
| Outside the tested conditions | the estimate; an exploratory interval, marked, only on request |

This classification is one of the conditions of a comparison's **state**. A comparison is **confirmatory** only when it is a primary contrast fixed before the run, within the tested conditions, in a defined family, with every check in scope passed or not applicable and nothing missing (no outcome missing among matched subjects, no world lost, no subject under one condition only); then its interval is shown, and a direction when the interval excludes zero. It is **exploratory** when it is not confirmatory, an interval was asked for and no reason forbids one - the interval is shown, marked, without a direction. Otherwise it is **descriptive**: the estimate only. Known inadequacy, anything missing and a failed or unexecuted check forbid every interval. The state is decided once, where the numbers are computed, and an interval that is not shown is in no field of the result. A comparison of times is over the subjects who reached the event under both conditions and is always descriptive; whether the event is reached is a confirmatory question only when the experiment file names `reached:<metric>` as its primary beforehand. The reach flag declares no better direction, and none is inferred from the time: a confirmatory reach comparison shows its interval and no "favours". The report names the mechanisms of missingness that lie outside the tested conditions whenever an outcome is missing among matched subjects or a world is lost. An effect of an intervention that is derived from a branch for which a check failed, or whose checks did not run, is kept and marked "shown as recorded, not established". Temporal integrity is one of the checks a confirmatory comparison needs. It is read from a record of the procedure for the scenario and the world configuration, bound to the code that made it; without a usable record the check is "not executed" and the comparison is not confirmatory. A record establishes that the stated configuration passed that procedure, not temporal integrity for every execution. The numerical environment is a condition too: the worlds a comparison reads and the analysis itself must have been made with a combination of interpreter, NumPy, SciPy and platform that was actually tested together (`tested_environments.json`); on any other build, and for records that do not name the two libraries, results are exploratory at most. That table shows that builds agree numerically; it does not validate a method. The validation studies estimate coverage over every repetition of a setting; coverage conditional on the reporting rule permitting inference was not estimated - that study was not done - so their figures are not the coverage among the comparisons a report shows as confirmatory.

A family of several primary comparisons is looked up with what it is: the outcome kind analysed, the interval method used, the size of the family, its level and its number of resamples. The one family study (ADEMP 2, module D) generated jointly normal differences and evaluated the percentile interval for a family of three at alpha 0.05 with 2,000 resamples. A binary family has no evidence, and a continuous family is analysed with the cluster t interval, for which there is none either: in 0.5.5 no primary family is within the tested conditions. For a single comparison the studies used alpha 0.05 and 2,000 resamples; other values are not refused and were not tested. What the tests say about a number of seeds is stated per comparison, from the table.

For binary outcomes the percentile cluster bootstrap is used. For continuous and count outcomes the cluster t interval is primary and the percentile interval is shown as a sensitivity analysis. Rare outcomes must be declared in advance; declared rarity alone decides the tested conditions and the method, and the observed data never change it.

Observed rarity is reported separately, as a diagnostic: for a binary outcome whose event rate in either compared arm is strictly below 5% or above 95% with fewer than 100 usable paired seeds, and that was not declared rare, the report keeps the prespecified estimate and interval but marks the interval ("coverage may be inadequate in this regime") and asserts no direction. Each arm is checked on its own, over the comparison's complete pairs (missing outcomes are not non-events), under its estimand; with no complete pair the rate is reported as unavailable. The thresholds are those of the earlier diagnostic, not a guarantee, and the diagnostic is data-dependent by nature: it withholds a conclusion, it never selects a method. ADEMP 1 found the percentile interval inadequate for rare outcomes at 30 seeds (docs/validation/conditions.md). "Within tested conditions" is evidence from comparable settings, not a guarantee for a particular scenario: matching the number of seeds and world sizes does not make a scenario one of the tested data-generating mechanisms.

## 7. Outcome measures

Planspiel scenarios define explicit outcome measures describing the consequences of agent decisions.

These may include:

- Binary outcomes, such as adverse events or successful treatment.
- Continuous outcomes, such as physiological measurements.
- Ordinal outcomes, such as disease severity.
- Count outcomes, such as resource utilization.
- Temporal outcomes, such as diagnostic or treatment delays.
- Safety outcomes, such as inappropriate interventions.

Outcome measures retain their individual interpretation rather than being combined into an arbitrary composite performance score.

For time-to-event outcomes, a distinction must be made between the probability of experiencing an event and the time at which it occurs. Comparisons restricted to individuals experiencing the event under both policies describe a selected population and must not be interpreted as unconditional policy effects.

More comprehensive time-to-event analysis requires explicit definitions of observation horizons, censoring and, where applicable, competing events.

## 8. Counterfactual experiments

Worlds without decision-makers can be compared in the same way: the conditions of one world axis (for example an exposure level) are compared against a reference condition, paired by seed, separately for every combination of the other axes. Pairing by seed is not the same as counterfactual coupling. The same seed yields the same population and the same disturbances under every condition only where the scenario's keyed draws are aligned. Reports make four separate statements, each only as far as it was established: within-world correctness (verified where the scenario's closed-form oracle passed for every complete world - it is checked world by world and compares no two worlds); subject identifier correspondence (the same identifiers under both conditions, or how many exist under one only - matching identifiers are not reported as the same subjects); baseline-state correspondence (not verified: no check compares the baseline of matched subjects across conditions in this version); and stochastic disturbance correspondence (by construction where every draw of the compared worlds is keyed, with the sampling protocol named; not established where a stream is drawn in sequence, since its n-th number corresponds across conditions only if both draw in the same order). Even keyed draws show only that the same key gives the same number, not that the same key is the same scientific event under both conditions.

In addition to comparing complete policies from initialization, Planspiel supports branching from previously recorded simulation trajectories.

A branch preserves the preceding history and introduces a modified decision or policy at a defined checkpoint.

This enables several distinct experimental questions:

| Experiment | Research question |
|---|---|
| Population policy comparison | What changes when policy A is replaced by policy B from initialization? |
| Conditional policy switch | What changes when policy B replaces policy A at a specified checkpoint? |
| Decision intervention | What changes when a particular decision is replaced while subsequent behavior is explicitly defined? |

These experiments correspond to different statistical estimands and should not be treated as interchangeable.

Counterfactual comparisons are conditional on the structural model, the inherited history, the intervention definition and the specified coupling of stochastic disturbances.

In environments with shared resources, interventions affecting one individual may also influence the outcomes of others. Such interference is part of the simulated system and must be considered when defining the experimental unit and interpreting effects.

## 9. Prespecified statistical analysis

A reproducible experiment requires not only reproducible execution but also a clearly defined analysis strategy.

Before conducting a confirmatory experiment, researchers should specify:

- The primary outcome and target population.
- The policies and contrasts being compared.
- The statistical estimand and weighting strategy.
- The minimum relevant effect size.
- The intended number of independent seeds.
- The confidence level and statistical power.
- The handling of missing outcomes and incomplete simulations.
- The distinction between confirmatory and exploratory comparisons.

Planspiel supports prespecified primary outcomes, reference policies and analysis configurations.

Additional outcomes may be evaluated exploratorily, provided that their interpretation accounts for multiple comparisons and the absence of confirmatory prespecification.

## 10. Sample size and statistical power

The number of independent simulation seeds determines the precision with which population-level effects can be estimated.

Pilot experiments can provide estimates of between-seed variation and inform the design of larger experiments.

For an equally weighted seed-level comparison, an approximate sample size is:

```math
S \approx \left( \frac{(z_{1-\alpha/2}+z_{1-\beta})\sigma_D} {\delta} \right)^2
```

where $\sigma_D$ is the standard deviation of seed-level paired differences and $\delta$ is the minimum relevant effect.

This approximation depends on the selected estimand and distributional assumptions. Patient-weighted effects, unequal cluster sizes, rare outcomes and complex dependencies may require simulation-based power estimation.

Unlike conventional empirical studies, simulation experiments permit systematic investigation of statistical power under known data-generating mechanisms.

## 11. Statistical and causal validity

Planspiel distinguishes four levels of experimental validity:

| Level | Requirement |
|---|---|
| Computational validity | Recorded trajectories can be reproduced. |
| Counterfactual consistency | Alternative trajectories preserve the intended structural assumptions and disturbances. |
| Statistical validity | Estimated effects and uncertainty intervals exhibit appropriate statistical properties. |
| External validity | The simulation adequately represents the real-world system relevant to the research question. |

These levels require different forms of verification.

Computational reproducibility can be established through deterministic playback and independent execution checks.

Counterfactual consistency can be investigated using structural models with analytically known potential outcomes.

Statistical validity requires repeated experiments evaluating estimator bias, confidence interval coverage, statistical power and false-positive rates.

External validity requires independent evidence, calibration and domain-specific validation.

A reproducible simulation is therefore not necessarily a statistically valid experiment, and a statistically valid simulation does not necessarily provide evidence about real-world effectiveness.

## 12. Reproducible computational experiments

Planspiel delegates workflow execution, lineage tracking and execution-history verification to Gleitzeit.

This separation allows simulation mechanisms and statistical analysis to remain independent of the underlying orchestration infrastructure while preserving a verifiable record of experimental execution.

Scenario definitions, experimental configurations, agent identities, analysis specifications and execution histories together establish the computational context in which statistical results were generated.

The objective is to make experimental results not only repeatable, but inspectable and independently assessable.

## 13. Scope and interpretation

Planspiel provides infrastructure for controlled in-silico experiments.

Its statistical framework is intended to support:

- Comparative evaluation of autonomous agents.
- Investigation of sequential decision-making policies.
- Counterfactual analysis of simulated trajectories.
- Evaluation of resource-constrained systems.
- Investigation of safety and failure mechanisms.
- Methodological research into agent evaluation.

The conclusions of an experiment remain conditional on the assumptions of its simulation model.

Planspiel does not establish the real-world validity of a scenario merely by executing it reproducibly. Real-world interpretation requires appropriate population definitions, evidence-based parameters, structural assumptions and independent validation.

The central principle is that simulation should make experimental assumptions explicit, interventions controllable, uncertainty measurable and results reproducible.
