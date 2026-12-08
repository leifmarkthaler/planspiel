# Gleitzeit Simulator

Reproducible stochastic discrete-event simulation for the evaluation of
clinical AI agents. Work in progress, synthetic data only; the clinical model
is a placeholder - nothing it produces is clinical evidence.

- **Engine** (`gleitzeit_simulator.core`): a serialisable world state, keyed
  random streams, a virtual clock and event queue, a pure `step(state,
  actions)` per decision moment, a transition record per step, exact playback.
- **Scenarios** (`gleitzeit_simulator.scenarios`): lumbar spondylodiscitis with
  an epidural abscess, one or more patients, MRI capacity.
- **Runs through Gleitzeit** (`workflow`, `branch`, `export`) - a Gleitzeit
  extension: worlds as Gleitzeit runs, counterfactual branches, chained runs,
  provenance graph export. The kernel (`core`, `identity`, `scenarios`) does
  not import Gleitzeit: stepping, playback and verification need no running
  Gleitzeit, Redis or model.

Inspired by the Clinical Environment Simulator concept of Luo et al. (Nature
Medicine 2026, doi:10.1038/s41591-026-04252-6); an independent
implementation.

    pip install -e ".[test]"
    pytest

Licensed under the Apache License 2.0 (see LICENSE).
