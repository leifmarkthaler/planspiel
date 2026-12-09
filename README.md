# Planspiel

(Formerly Gleitzeit Simulator - renamed 2026-12-09; archives written under the old
name still verify and replay.) Part of dosagents.com, next to
[Gleitzeit](https://github.com/leifmarkthaler/gleitzeit), which it runs on.

Reproducible stochastic discrete-event simulation for the evaluation of
clinical AI agents. Work in progress, synthetic data only; the clinical model
is a placeholder - nothing it produces is clinical evidence.

- **Engine** (`planspiel.core`): a serialisable world state, keyed
  random streams, a virtual clock and event queue, a pure `step(state,
  actions)` per decision moment, a transition record per step, exact playback.
- **Scenarios** (`planspiel.scenarios`): plug-in modules - lumbar
  spondylodiscitis with an epidural abscess (the reference), suspected cauda
  equina syndrome (the tutorial's example); one or more patients, a shared
  scanner. **[Writing a scenario](docs/tutorial-scenarios.md)** - build,
  check, run in Gleitzeit, inspect.
- **Runs through Gleitzeit** (`workflow`, `branch`, `experiment`, `export`) -
  a Gleitzeit extension: worlds as Gleitzeit runs, counterfactual branches,
  chained runs, batch experiments, provenance graph export.
- **Without Gleitzeit** - the kernel (`core`, `identity`, `scenarios`) does not
  import Gleitzeit: checking a scenario (`checks`), verifying an archive
  (`verify`, level 1 with the standard library only) and inspecting archived
  worlds decision by decision (`replay`) need no running Gleitzeit, Redis or
  model. Worlds are run in Gleitzeit.

Inspired by the Clinical Environment Simulator concept of Luo et al. (Nature
Medicine 2026, doi:10.1038/s41591-026-04252-6); an independent
implementation.

    pip install -e ".[test]"
    pytest

Licensed under the Apache License 2.0 (see LICENSE).
