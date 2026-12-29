"""
Planspiel - reproducible discrete-event simulation and counterfactual
experiments with scripted and AI agents.

A Gleitzeit extension: worlds run, branch and are recorded as Gleitzeit runs
(`workflow`, `branch`, `export`). The simulation kernel (`core`, `identity`,
`scenarios`) imports nothing from Gleitzeit, so a world can be stepped, replayed
and verified without a running Gleitzeit, Redis or a model. Inspired by the Clinical Environment
Simulator concept of Luo et al., Nature Medicine 2026
(doi:10.1038/s41591-026-04252-6); an independent implementation.
"""

__version__ = "0.5.5"
