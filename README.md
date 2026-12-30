<img src="https://raw.githubusercontent.com/leifmarkthaler/planspiel/v0.5.5/docs/images/planspiel.svg" alt="planspiel" width="56">

# Planspiel

**Reproducible World Simulation and Counterfactual Experiments**

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25163549.svg)](https://doi.org/10.5281/zenodo.25163549)

A Python framework for defining, simulating and evaluating dynamic worlds, interventions and decision-making strategies.

The central principle is that simulation should make experimental assumptions explicit, interventions controllable, uncertainty measurable and results reproducible.

Planspiel combines discrete-event simulation, counterfactual experimentation and statistical evaluation within a unified framework.

Worlds are defined through entities, events, resources and stochastic processes. They can evolve independently or interact with deterministic policies and AI agents.

Simulation states can be branched to evaluate alternative interventions while preserving controlled stochastic conditions.

Planspiel provides paired statistical inference, synthetic dataset generation and access to underlying simulation ground truth.

Execution, persistence, replay and provenance are handled by [Gleitzeit](https://github.com/leifmarkthaler/gleitzeit), while exported results and datasets can be viewed and analysed independently.

## Quickstart

```bash
uv pip install planspiel               # brings Gleitzeit along
```

**For confirmatory analyses**, use a tested numerical environment on both the simulation workers
and the analysis machine. For example, from this source checkout in a fresh Python 3.12 environment
on Apple silicon macOS or Linux (x86-64 or aarch64), run

```bash
python -m pip install . "gleitzeit==0.6.0" "numpy==2.5.5" "scipy==1.18.1"
```

The general install can select newer libraries. An unlisted combination permits exploratory results
at most. A [tested environment](src/planspiel/tested_environments.json) is only one of the
[requirements for confirmatory inference](docs/api.md). Use the complete experiment checks.

**1. Describe a world.** Patients arrive one an hour, each in a high- or
low-risk group the agent can see; the agent treats or not; 30 minutes later
the patient has an adverse outcome or not. Treatment halves the risk. Save as
`treatment.py`:

```python
from planspiel.model import Model, compile_into, fire, set_

M = Model(
    "treatment",
    version="0.1.0",
    horizon_min=24 * 60,
    subjects=20,
    arrival="(index - 1) * 60",                       # one patient an hour
    params={"p_high": 0.5, "risk_low": 0.2, "risk_high": 0.4, "treated_factor": 0.5},
)

M.baseline("high_risk", "bernoulli(p_high)", observed=True)   # the agent sees the risk group
M.state("treated", init="False")
M.state(
    "adverse",
    init="False",
    on=["outcome"],                                   # drawn when the outcome is due
    update="uniform(0, 1) < (risk_high if high_risk else risk_low) * (treated_factor if treated else 1)",
)
M.event("outcome", terminal=True)
M.action(
    "decide",
    role="patient",
    fields={"treat": {"type": "bool"}},
    on=["start"],
    effects=[set_("treated", "treat"), fire("outcome", delay=30)],
)
M.outcome("adverse", "adverse", kind="flag", better="lower", safety=True)

compile_into(globals(), M, policies={
    "patient": {
        "treat_none": lambda o: {"treat": False},
        "treat_all": lambda o: {"treat": True},
        "treat_high_risk": lambda o: {"treat": o["known"]["high_risk"]},
    },
})
```

<details>
<summary><b>Procedural version / plain Python</b></summary>

```python
import sys

from planspiel import core

SCENARIO = {
    "name": "treatment",
    "version": "0.1.0",
    "horizon_min": 24 * 60,
    "params": {"p_high": 0.5, "risk_low": 0.2, "risk_high": 0.4, "treated_factor": 0.5},
}
ROLES = {"patient": {"doc": "the patient"}}
ACTIONS = {"patient": {"treat": {"type": "bool", "optional": True, "doc": "treat"}}}
WORLD = {"patients": {"type": "int", "default": 20, "min": 1, "max": 999, "short": "p", "doc": "subjects"}}
METRICS = {"adverse": {"kind": "flag", "better": "lower", "safety": True, "doc": "adverse"}}
HIDDEN_KEYS = ("treated", "adverse")


def u(state, mechanism, family, pid, opportunity, at):
    """A uniform number addressed by what it means - the same under every policy."""
    return core.internal(state, f"model:{mechanism}", "expr", family, [pid, mechanism, opportunity], 0, at)


def initial_state(seed, patients=20):
    s = core.new_state(seed, SCENARIO, SCENARIO["horizon_min"])
    for i in range(1, patients + 1):
        pid = f"p{i:02d}"
        s["patients"][pid] = {"id": pid, "hidden": {}, "seen": {}, "done": False}
        core.schedule(s, (i - 1) * 60, "arrive", 0, subject=pid)          # one patient an hour
    return core.first_moment(s, sys.modules[__name__])


def handle(s, e):
    p, prm, now = s["patients"][e["subject"]], s["scenario"]["params"], s["clock"]
    if e["kind"] == "arrive":
        p["seen"]["high_risk"] = u(s, "high_risk", "bernoulli", p["id"], "baseline", now) < prm["p_high"]
        p["hidden"].update(treated=False, adverse=False)
        return f"patient:patient/{p['id']}"                                # the patient decides now
    risk = (prm["risk_high"] if p["seen"]["high_risk"] else prm["risk_low"])
    risk *= prm["treated_factor"] if p["hidden"]["treated"] else 1
    p["hidden"]["adverse"] = u(s, "adverse", "uniform", p["id"], [now, 0], now) < risk
    p["done"] = True
    return None


def validate(s, key, action):
    return action, None


def apply(s, actions):
    for key in sorted(actions):
        p = s["patients"][core.who(key)["subject"]]
        treat = (actions[key] or {}).get("treat")
        if treat is not None:
            p["hidden"]["treated"] = treat
            core.schedule(s, s["clock"] + 30, "outcome", 2, subject=p["id"])  # 30 minutes later


def observe(s, key):
    return {"known": dict(s["patients"][core.who(key)["subject"]]["seen"])}


def observations(s):
    return {k: observe(s, k) for k in s["pending"]}


def finished(s):
    return all(p["done"] for p in s["patients"].values())


def outcome(s, pid):
    return {"adverse": s["patients"][pid]["hidden"]["adverse"]}


POLICIES = {
    "patient": {
        "treat_none": lambda o: {"treat": False},
        "treat_all": lambda o: {"treat": True},
        "treat_high_risk": lambda o: {"treat": o["known"]["high_risk"]},
    },
}
```

Both versions give the same worlds - a test takes them from this README and
compares them. [Two ways to write a scenario](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/scenarios.md)
shows more examples both ways.

</details>

**2. Check it** - locally, before anything runs: determinism, exact playback,
no hidden information in observations, bounded state, and what each policy's
outcomes look like.

```
$ python -m planspiel.checks treatment --calibrate
ok   interface
ok   determinism
ok   playback
ok   no leak
...
calibration - every measure per scripted policy, pooled over the worlds (...):
  treat_all: adverse 15%
  treat_high_risk: adverse 20%
  treat_none: adverse 32%
```

**3. Run an experiment in Gleitzeit.** Start Gleitzeit from the same folder -
its workers import `treatment.py` from there:

```bash
docker run -d --name redis -p 6379:6379 redis:7-alpine   # optional: if no Redis is running yet
gleitzeit serve
```

**Gleitzeit in Docker.** Gleitzeit's own Docker setup (`install-docker.sh`, `gleitzeit docker init`)
installs Gleitzeit only. Its workers run Planspiel's tasks, which import `planspiel` (and a scenario
module such as `treatment.py`), so experiments cannot run there as shipped. Use either:

- `gleitzeit serve` natively, as above; or
- your own image: Gleitzeit and Planspiel installed in the same environment
  (`pip install gleitzeit==<version> planspiel==<version>`), your scenario modules on the workers'
  import path, and Redis.

A declarative model given as a file (`scenario: model:models/treatment.json`) travels with each task,
so it needs only Planspiel on the workers, no scenario module. Point the experiment runner (and Studio)
at the container with `GLEITZEIT_API_URL` and its token (`GLEITZEIT_API_TOKEN`). Runner and workers
should have the same Planspiel version, because the runs record the engine that played them.

> The Planspiel Studio user interface is still under active development. Screens, controls and workflows may change between releases.

Save as `treatment.yaml` and run it:

```yaml
name: treatment
scenario: treatment
seeds: {start: 0, stop: 30}
worlds:
  patients: [5]
agents: [treat_none, treat_all, treat_high_risk]
analysis:                         # fixed before the run
  primary: adverse
  compare: [treat_none, treat_all, treat_high_risk]
```

```bash
python -m planspiel.experiment treatment.yaml --out out/treatment
```

Every world is a Gleitzeit run, recorded, replayed and verified;
`out/treatment/summary.md` reports the checks (exact playback, invariants,
every run verified against its seal), the outcomes per agent and the paired
comparisons against the reference - the same seeds, so the same patients,
under each policy:

| Comparison | Measure | Seeds | Patients (paired) | Difference | 97.5 % CI (over seeds) | Favours |
|---|---|---|---|---|---|---|
| treat_all - treat_none | adverse | 30 | 150 | -0.127 | [-0.187, -0.073] | treat_all |
| treat_high_risk - treat_none | adverse | 30 | 150 | -0.073 | [-0.113, -0.033] | treat_high_risk |

The true differences are -0.15 and -0.10. The seeds are the independent units
(the patients of one seed share a world). The Bonferroni-adjusted intervals
target 95 % simultaneous coverage across the two comparisons - a nominal
target; the validation benchmarks report where the coverage achieved falls
short (for several comparisons, at 30 seeds). Synthetic numbers, illustrative only.

From here: add `branching:` to switch a policy part-way through a world and
compare the branch with a fresh rerun, or export the worlds as datasets with
their hidden truth (`python -m planspiel.dataset export out/treatment`). Every
command and option:
[docs/cli.md](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/cli.md).

## What is in it

- **Two ways to write a scenario** - declaratively, as a model of baselines,
  latent states, measurements, events, actions and outcomes compiled by
  `planspiel.model` (as above), or procedurally, as Python functions. One
  engine, the same checks and experiments for both:
  [Two ways to write a scenario](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/scenarios.md) shows worlds both ways,
  tested to give the same results.
- **A deterministic kernel** (`planspiel.core`) - a serialisable state, a
  virtual clock and event queue, keyed random disturbances that stay aligned
  across policies wherever the scenario defines corresponding opportunities, a
  transition record per decision, exact playback.
- **Shared resources** (`planspiel.resources`) - scanners, ambulances, beds:
  bookings with a lifecycle (release, cancel, breakdowns, relocation, joint
  bookings that succeed in every pool or none), every operation recorded,
  the timeline checked from the records.
- **Checks before running** (`planspiel.checks`) - determinism, playback,
  information leaks, bounded state, calibration of the scripted policies, and
  temporal integrity: everything after a cut is replaced and nothing earlier
  may change - evidence against information from the future, not a proof that
  none can exist.
- **Experiments in Gleitzeit** (`planspiel.experiment`) - worlds, branches and
  full reruns as recorded Gleitzeit runs, verified (playback, branch = rerun,
  invariants, Gleitzeit's own seal), compared with paired, seed-clustered
  statistics fixed before the run. Policies, single decisions (action-level
  interventions) or - in worlds where nobody decides - world conditions can
  be compared; each comparison says whether it lies within the empirically
  tested operating conditions.
- **Datasets** (`planspiel.dataset`) - recorded worlds exported as verified
  tables (observations, hidden truth, events, outcomes), split by seed.
- **Studio** (`python -m planspiel.studio`, extra `planspiel[studio]`) - the
  results in the browser, read-only: reports and figures of the saved
  comparisons, every world's timeline with its runs verified, counterfactual
  families side by side. It computes nothing:
  [Planspiel Studio](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/studio.md).
- **Computational identity** - every record names its simulation, analysis
  and application code by separate fingerprints: a new report wording or a
  Studio update leaves recorded worlds replayable, and a later report says
  whether it is the original analysis:
  [identity](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/identity.md).
- **Packaged scenarios** - Illness X (`illness_x`, the reference: hidden
  Factor A and Factor B, Test 1 and a shared Scan 2), Illness Y
  (`illness_y`, the tutorial's), a priority queue (`triage_desk`, several
  roles), long-term monitoring over months (`long_term_monitoring`, an engine test),
  two dispatchers sharing a bay (`shared_bay`), two small examples to check by
  hand (a two-job queue, `two_job_queue`, and information at a cost,
  `information_acquisition`; `docs/examples.md`), and three analytical references
  with closed-form answers: `causal_reference`, `declarative_reference`, and
  `causal_reference_shared` - subjects in pairs sharing a treatment slot, so one
  subject's treatment can harm another (direct and spillover effects). None is a
  model of a real system. Factor A and Factor B are hidden quantities, Test 1 a
  test and Scan 2 a scanner a world shares; since 0.5.5 the modules, fields,
  actions and policy ids carry these neutral names themselves, and the earlier
  scenario names are gone. Their definition is in
  [docs/scenarios.md](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/scenarios.md#display-labels)
  (Display labels).

<img src="https://raw.githubusercontent.com/leifmarkthaler/planspiel/v0.5.5/docs/images/illness-x-timeline.svg" alt="One synthetic subject of the Illness X scenario under three policies: Scan 2 at once - procedure at 8.8 h; Scan 2 after 12 h - procedure at 16.8 h; no Scan 2 - the grade worsens at 63 and 66 h, no procedure" width="100%">

*One synthetic subject of Illness X (seed 7), three scripted policies - regenerate with
`docs/images/make_illness_x_timeline.py`. Synthetic, illustrative only. The image was drawn
under sampling protocol 1; 0.5.5 draws other numbers from the same seed, so a regenerated
image can differ.*

## How Planspiel is validated

Validation combines analytical targets, pathwise consistency checks, independently implemented
reference models, statistical simulation studies and execution-integrity checks. The degree of
implementation independence is documented for each reference; shared-code checks do not constitute
independent validation of the shared components
([docs/validation](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/validation/README.md)):

| | What is checked | Against |
|---|---|---|
| 1. Simulation correctness | the event queue, shared resources, waiting times | M/M/c queueing theory (Erlang C, Little's law) and an independent SimPy model - customer by customer identical in every replication |
| 2. Counterfactual correctness | branches, action-level interventions, interference through a shared resource | closed-form potential outcomes, every world exactly: for `causal_reference` and `causal_reference_shared` from oracles written independently from their specifications (no shared code; an independent SimPy model for `causal_reference`); the scenarios' built-in oracles (check E7, `exposure_reference`) are shared-code consistency checks |
| 3. Statistical validity | estimators and intervals: binary, continuous and count outcomes, missingness, multiplicity, intervention effects | Monte Carlo studies (ADEMP 1-3), about 450 settings at 5,000 repetitions each - which designs they hold for, and where they fail |
| 4. Computational reproducibility | playback, branch = fresh rerun, isolation of the original | every run of every experiment (checks E1-E3) |
| 5. Execution integrity | the recorded history and the sealed task results | Gleitzeit's graph and evidence verification (check E6) |

Reports use the statistical results directly: each comparison says whether it
lies within the [empirically tested operating conditions](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/validation/conditions.md),
which are generated from the archived study results. Outside them a report
gives the estimate without an interval unless one is requested. Known
inadequate conditions get the estimate only. None of this validates a
scenario's content against the real system it stands for.

## Documentation

| | |
|---|---|
| [Two ways to write a scenario](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/scenarios.md) | declarative and procedural, side by side; the model reference |
| [Writing a scenario](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/tutorial-scenarios.md) | the rules every scenario lives by, checks, calibration, experiments, inspection |
| [API reference](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/api.md) | the scenario contract, the declarative model, the experiment file and analysis, dataset export |
| [Command line](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/cli.md) | every command and option |
| [Planspiel Studio](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/studio.md) | the read-only browser view: pages, guarantees, how figures treat intervals |
| [Computational identity](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/identity.md) | simulation, analysis and application fingerprints; records from before 0.5.3 |
| [Statistical foundations](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/statistical-foundations.md) | estimands, inference, assumptions |
| [Validation](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/validation/README.md) | the ADEMP benchmarks and what they validate |
| [Reproducing the validation](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/validation/reproduce.md) | every result with its commit, command, expected outcome and cost |
| [Random streams](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/random-streams.md) | which disturbances each scenario keeps aligned across policies |
| [Changelog](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/CHANGELOG.md) | what changed, release by release |

## Planspiel and Gleitzeit

Planspiel defines - the kernel and the scenarios as pure functions, and the
workflows that run them. Gleitzeit runs, records, branches (a fresh
continuation from a verified checkpoint), compares, archives and exports every step. The kernel
imports nothing from Gleitzeit, so it runs inside Gleitzeit tasks and can be
tested on its own - it is not a second way to run worlds; evaluation and
statistics of finished worlds are Planspiel's.

**Current limits:**

- A Gleitzeit run holds at most `max_moments` decision moments (90 by
  default); a longer world continues in further runs. A branch starts fresh
  from the original's verified state after decision k, in whichever run k lies.
- Branching switches a whole policy from decision k on (`A>B@k`);
  interventions replace one decision while a scripted policy continues
  (`A!k=<action>`) - their effects without intervals so far.
- Within one world an agent may switch between scripted policies, or keep
  one model; switching between a scripted and a model agent is refused.
- A branch equals a fresh rerun only for deterministic agents; model agents
  at a non-zero temperature may legitimately differ.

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

Computational reproducibility, statistical validity and causal validity are distinct properties. Conclusions remain conditional on the structural assumptions and parameterization of the simulated environment. Real-world applicability requires independent validation.

See [Statistical Foundations](https://github.com/leifmarkthaler/planspiel/blob/v0.5.5/docs/statistical-foundations.md) for the underlying methodology, assumptions and limitations.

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

Let $H_t$ represent the recorded history before decision $t$, and let $\pi_0$ and $\pi_1$ represent alternative continuation policies.

The conditional policy effect - what Planspiel's branches estimate today - can be expressed as:

```math
\Delta_t(H_t) = Y(H_t,\pi_1) - Y(H_t,\pi_0)
```

The comparison holds the preceding history fixed and continues it under each policy from decision $t$ on (a branch `A>B@t` against the original), with the same disturbances wherever the scenario defines corresponding stochastic opportunities.

A finer contrast replaces a single decision while the original policy continues afterwards:

```math
\Delta_t(H_t) = Y(H_t,do(A_t=a)) - Y(H_t,do(A_t=a'))
```

Planspiel runs these action-level interventions too (`interventions:` in an
experiment, the agent `A!k=<action>`): a replay of the original with the
decisions before t reused, checked like branches and, where a scenario has a
closed form, against it. Their effects are reported descriptively for now -
statistical intervals for them need their own validated estimand.

Policy branching answers questions such as:

- At what point would switching to another policy have improved the outcome?
- Would an alternative continuation have prevented deterioration?
- Did a change of policy benefit one individual at the expense of another?

Action-level interventions add questions about single decisions - answered
descriptively now, with inference once their estimand is validated:

- Could one alternative action - the policy otherwise unchanged - have prevented deterioration?
- Which decisions contributed most to an adverse outcome?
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

## Citation

If you use Planspiel in your research, please cite this software:

> Markthaler, L. (2026). *Planspiel: Reproducible Discrete-Event Simulation and Counterfactual Analysis*.
> Zenodo. [doi:10.5281/zenodo.25163549](https://doi.org/10.5281/zenodo.25163549)

## Acknowledgements

Planspiel is an independent implementation; no code was taken from any of
these works. SimPy is used only to validate Planspiel - a test dependency,
never part of the simulation kernel or needed at run time.

- The **simulated environment** in which agents are evaluated follows the
  Clinical Environment Simulator concept.
- The **declarative modelling interface** draws on two R packages for simulating data
  from causal models, and extends their declarative approach to event-driven
  simulation, interactive agents and reproducible counterfactual experiments.
- **SimPy** serves as an independent reference implementation for validating
  Planspiel's discrete-event simulation, resource allocation and queueing
  behaviour: models written in SimPy from written specifications alone, compared
  with Planspiel's worlds (the exact SimPy version is recorded with each
  validation result). We thank its developers and contributors.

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
- **SimPy** - SimPy Development Team. SimPy: Process-based discrete-event simulation framework for
  Python. [simpy.readthedocs.io](https://simpy.readthedocs.io/)

Licensed under the Apache License 2.0 (see LICENSE).
