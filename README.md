<img src="https://raw.githubusercontent.com/leifmarkthaler/planspiel/main/docs/images/planspiel.svg" alt="planspiel" width="56">

# Planspiel

**Reproducible World Simulation and Counterfactual Experiments**

A Python framework for defining, simulating and evaluating dynamic worlds, interventions and decision-making strategies.

The central principle is that simulation should make experimental assumptions explicit, interventions controllable, uncertainty measurable and results reproducible.

Planspiel combines discrete-event simulation, counterfactual experimentation and statistical evaluation within a unified framework.

Worlds are defined through entities, events, resources and stochastic processes. They can evolve independently or interact with deterministic policies and AI agents.

Simulation states can be branched to evaluate alternative interventions while preserving controlled stochastic conditions.

Planspiel provides paired statistical inference, synthetic dataset generation and access to underlying simulation ground truth.

Execution, persistence, replay and provenance are handled by [Gleitzeit](https://github.com/leifmarkthaler/gleitzeit), while exported results and datasets can be viewed and analysed independently.

- **Engine** (`planspiel.core`): a serialisable world state, keyed
  random streams, a virtual clock and event queue, a pure `step(state,
  actions)` per decision moment, a transition record per step, exact playback.
  Shared resources with a booking lifecycle (`planspiel.resources`: release,
  cancel, breakdowns, relocation, joint bookings - all or none - every
  operation recorded, finished bookings out of the state, the whole timeline
  checked from the records), and temporal integrity verification (draws
  declare when they take effect; everything after a cut is replaced and
  nothing earlier may change - `python -m planspiel.checks <scenario> --temporal`).
- **Scenarios** (`planspiel.scenarios`): plug-in modules - lumbar
  spondylodiscitis with an epidural abscess (the reference), suspected cauda
  equina syndrome (the tutorial's example); one or more patients, a shared
  scanner. Not clinical models: a triage desk (an example of several roles and
  declared actions) and an engine test of longitudinal outpatient care over
  months (`ckd_outpatient` - medication intake and interactions, delayed
  results, missed visits; placeholder numbers). And an analytical
  causal reference (`causal_reference`): known structural equations and a
  closed-form oracle that every run, branch and rerun is checked against.
  **[Writing a scenario](https://github.com/leifmarkthaler/planspiel/blob/main/docs/tutorial-scenarios.md)** - build, check, run
  in Gleitzeit, inspect.
- **Declarative scenarios** (`planspiel.model`): a scenario written as a
  model of baselines, latent states, measurements, events, actions and
  outcomes with triggers, compiled into the same contract - event-driven, no
  global tick; a restricted expression language (never `eval`); every draw
  keyed by subject, mechanism and opportunity, with its effective time; static
  checks for names, triggers, information and same-minute cycles; the
  canonical model recorded with every Gleitzeit run. `declarative_reference`
  is checked against its closed form.
  **[Two ways to write a scenario](https://github.com/leifmarkthaler/planspiel/blob/main/docs/scenarios.md)** -
  examples declarative and procedural side by side, tested to give the same worlds.
- **Validation** ([docs/validation](https://github.com/leifmarkthaler/planspiel/blob/main/docs/validation/README.md)): a Monte
  Carlo benchmark of the paired statistics (bias, coverage, negative
  controls - `python -m planspiel.validation`; the
  [final ADEMP report](https://github.com/leifmarkthaler/planspiel/blob/main/docs/validation/ademp-final-9454736.md):
  48 settings, 5,000 repetitions - validated for paired, seed-clustered,
  **binary** outcomes; the percentile interval adequate in every tested
  setting at 100 seeds, in 11 of 16 at 30), its extension
  [ADEMP 2](https://github.com/leifmarkthaler/planspiel/blob/main/docs/validation/README.md#ademp-2-module-a---informative-missingness---final-run-commit-274137f)
  (informative missingness - bias and false winners under outcome-dependent
  loss, which more seeds do not cure; **continuous and count** outcomes -
  the percentile interval adequate everywhere from 100 seeds; alternative
  intervals; three agents at once - Bonferroni needs 100 seeds; not
  validated: time-to-event outcomes), the causal reference
  through Gleitzeit, and an independent SimPy implementation of it built
  from its written specification (`independent/`).
- **Datasets** (`planspiel.dataset`): recorded worlds exported as verified
  tables - what the agents observed, the hidden truth after every event, the
  events and actions, the outcomes - by a Gleitzeit run of its own, split by
  seed so related worlds never straddle training and test.
<img src="https://raw.githubusercontent.com/leifmarkthaler/planspiel/main/docs/images/spondylodiscitis-timeline.svg" alt="One synthetic patient of the spondylodiscitis scenario under three policies: MRI at once - decompressed at 8.8 h; MRI after 12 h - decompressed at 16.8 h; no MRI - neurological deterioration at 63 and 66 h, not decompressed" width="100%">

*One synthetic patient (seed 7), three scripted policies - regenerate with
`docs/images/make_spondylodiscitis_timeline.py`. Synthetic, no clinical evidence.*

- **A layer over Gleitzeit.** Planspiel defines - the kernel and the
  scenarios as pure functions, and the workflows that run them; Gleitzeit
  runs, records, branches (replay with a changed definition), compares,
  archives and exports every step, evaluations included. The kernel imports
  nothing from Gleitzeit so that it runs inside Gleitzeit tasks and can be
  unit-tested - it is not a second way to run worlds. A counterfactual
  branch is a Gleitzeit replay of the original run; evaluation and
  statistics of finished worlds are Planspiel's own (see `CLAUDE.md`).

**Current limits** (documented, not yet lifted):

- A Gleitzeit run holds at most `max_moments` decision moments (90 by
  default); a longer world continues in further runs. **A branch can start
  only within the original's first run** - a requested depth beyond it is
  clipped, and the experiment report shows the decision moment it landed on.
- Within one world an agent may switch between scripted policies, or keep
  one model; switching between a scripted and a model agent, or between two
  models, is refused before anything runs.
- Branching switches a whole policy from decision k on (`A>B@k`); a
  decision intervention - replacing one action while the original policy
  continues - is not built yet.
- Exact playback (E1) re-executes recorded actions - deterministic by
  construction. A branch equalling a fresh full rerun (E2) is expected only
  for deterministic agents; model agents at a non-zero temperature may
  legitimately differ.

Inspired by the Clinical Environment Simulator concept of Luo et al. and, for
declarative scenarios, by the R packages simcausal and simDAG - see
[Acknowledgements](#acknowledgements).

    pip install planspiel                 # or, for development: pip install -e ".[test]" and pytest

Every command and option: [docs/cli.md](https://github.com/leifmarkthaler/planspiel/blob/main/docs/cli.md). Changes: [CHANGELOG.md](https://github.com/leifmarkthaler/planspiel/blob/main/CHANGELOG.md).

## Statistical methodology

Planspiel treats agent evaluation as a controlled simulation experiment rather than a static benchmark.

Alternative policies encounter matched simulated populations under comparable initial conditions. Seed-based random generation and keyed stochastic disturbances allow environmental variation to be separated from the consequences of agent decisions.

The statistical framework is based on:

- **Paired experimental comparisons** using common random numbers to reduce sampling variance.
- **Cluster-aware inference** with bootstrap resampling over independent simulation seeds, accounting for dependencies between individuals sharing an environment.
- **Explicit estimands** defining how policy effects are measured and aggregated.
- **Prespecified analysis** with primary outcomes, reference policies, effect sizes and statistical power considerations.
- **Counterfactual experimentation** through branching from recorded decision trajectories.

Execution, lineage and provenance are recorded through Gleitzeit, making experimental results reproducible and independently inspectable.

Computational reproducibility, statistical validity and causal validity are distinct properties. Conclusions remain conditional on the structural assumptions and parameterization of the simulated environment. Clinical applicability requires independent validation.

See [Statistical Foundations](https://github.com/leifmarkthaler/planspiel/blob/main/docs/statistical-foundations.md) for the underlying methodology, assumptions and limitations.

## Interpretability and decision attribution

Conventional agent benchmarks primarily evaluate outcomes. While outcome measures establish whether a policy performs well, they provide limited insight into how individual decisions contribute to its performance.

Planspiel approaches interpretability at the level of the interaction between an agent and its environment.

The recorded simulation trajectory connects observations, decisions, state transitions and subsequent outcomes. This allows researchers to investigate not only whether an agent succeeds or fails, but also which decisions contribute to the observed result.

### Trajectory-level interpretability

Each simulation trajectory provides a temporal representation of the decision-making process, including:

- Information available to the agent at each decision point.
- Proposed and applied actions.
- Changes in the simulated environment.
- Subsequent observations and decisions.
- Resource allocation and interactions between individuals.
- Intermediate and final outcomes.

This enables the reconstruction of decision pathways and the identification of potentially consequential actions, omissions and delays.

### Counterfactual interpretability

Counterfactual branching provides an intervention-based approach to interpreting agent behavior.

Let $H_t$ represent the recorded history before decision $t$, and let $a$ and $a'$ represent alternative actions.

The conditional decision effect can be expressed as:

```math
\Delta_t(H_t) = Y(H_t,do(A_t=a)) - Y(H_t,do(A_t=a'))
```

The comparison holds the preceding history fixed while modifying a specified decision and evaluating its subsequent consequences under an explicitly defined continuation policy.

This makes it possible to investigate questions such as:

- Which decisions contributed most to an adverse outcome?
- Could an alternative action have prevented deterioration?
- At what point would switching to another policy have improved the outcome?
- Did a decision benefit one individual at the expense of another?
- Was a failure attributable to insufficient information, inappropriate action or environmental constraints?

Unlike retrospective explanations generated by an agent, counterfactual explanations can be evaluated through actual interventions within the simulated environment.

### Statistical interpretability

Decision attribution should not rely exclusively on individual trajectories.

By repeating counterfactual interventions across simulated populations, researchers can estimate the distribution of decision effects and investigate how these effects vary with baseline characteristics, environmental conditions and resource constraints.

Relevant quantities include:

- Average conditional intervention effects.
- Heterogeneity of decision effects.
- Probability of preventing an adverse outcome.
- Sensitivity to intervention timing.
- Effects on other individuals sharing the environment.

Such analyses require explicit estimands, appropriate statistical uncertainty estimates and clearly defined eligibility criteria for counterfactual interventions.

### Interpretability through provenance

Gleitzeit provides the execution history and lineage underlying each simulation trajectory.

This allows interpretations to be linked to recorded computational events rather than reconstructed solely from aggregate outcomes or post-hoc explanations.

The combination of execution provenance, deterministic simulation playback and counterfactual branching provides a foundation for independently inspectable decision attribution.

### Scope and limitations

Planspiel addresses behavioral and system-level interpretability rather than mechanistic interpretability of neural networks.

It does not attempt to explain the internal representations, attention mechanisms or reasoning processes of a language model. Instead, it investigates the observable relationship between agent decisions and their consequences within a defined environment.

Counterfactual explanations remain conditional on the assumptions of the simulation model. Interactions between decisions may prevent their individual effects from being uniquely or additively attributed.

The objective is to move beyond descriptive explanations toward experimentally testable explanations of agent behavior.

## Acknowledgements

Planspiel is an independent implementation; no code was taken from any of
these works.

- The **simulated clinical environment** in which agents are evaluated follows the
  Clinical Environment Simulator concept.
- The **declarative modelling interface** draws on two R packages for simulating data
  from causal models, and extends their declarative approach to event-driven
  simulation, interactive agents and reproducible counterfactual experiments.

**References**

- **Clinical Environment Simulator** - Luo et al. (2026). *Nature Medicine*.
  [doi:10.1038/s41591-026-04252-6](https://doi.org/10.1038/s41591-026-04252-6)
- **simcausal** - Sofrygin O, van der Laan MJ, Neugebauer R (2017). simcausal R Package: Conducting
  Transparent and Reproducible Simulation Studies of Causal Effect Estimation with Complex Longitudinal
  Data. *Journal of Statistical Software* 81(2), 1-47.
  [doi:10.18637/jss.v081.i02](https://doi.org/10.18637/jss.v081.i02)
- **simDAG** - Denz R, Timmesfeld N (2026). Simulating Complex Cross-Sectional and Longitudinal Data
  Using the simDAG R Package. *Journal of Statistical Software* 116(2), 1-40.
  [doi:10.18637/jss.v116.i02](https://doi.org/10.18637/jss.v116.i02)

Licensed under the Apache License 2.0 (see LICENSE).
