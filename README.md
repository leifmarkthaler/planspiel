<img src="https://raw.githubusercontent.com/leifmarkthaler/planspiel/main/docs/images/planspiel.svg" alt="planspiel" width="56">

# Planspiel


Reproducible stochastic discrete-event simulation for the evaluation of
clinical AI agents. Runs on [Gleitzeit](https://github.com/leifmarkthaler/gleitzeit). 
Work in progress, synthetic data only; the clinical model
is a placeholder - nothing it produces is clinical evidence.

- **Engine** (`planspiel.core`): a serialisable world state, keyed
  random streams, a virtual clock and event queue, a pure `step(state,
  actions)` per decision moment, a transition record per step, exact playback.
- **Scenarios** (`planspiel.scenarios`): plug-in modules - lumbar
  spondylodiscitis with an epidural abscess (the reference), suspected cauda
  equina syndrome (the tutorial's example); one or more patients, a shared
  scanner. Not clinical models: a triage desk (an example of several roles and
  declared actions) and an engine test of longitudinal outpatient care over
  months (`ckd_outpatient` - medication intake and interactions, delayed
  results, missed visits; placeholder numbers). **[Writing a scenario](docs/tutorial-scenarios.md)** - build,
  check, run in Gleitzeit, inspect.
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
- Exact playback (E1) re-executes recorded actions - deterministic by
  construction. A branch equalling a fresh full rerun (E2) is expected only
  for deterministic agents; model agents at a non-zero temperature may
  legitimately differ.

Inspired by the Clinical Environment Simulator concept of Luo et al. (Nature
Medicine 2026, doi:10.1038/s41591-026-04252-6); an independent
implementation.

    pip install -e ".[test]"
    pytest

Licensed under the Apache License 2.0 (see LICENSE).
