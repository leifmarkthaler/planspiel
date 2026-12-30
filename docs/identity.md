# Computational identity

Every step record and every result carries the identity of the code that produced it
(`planspiel.identity.engine_identity`, `engine` in `checks.json` and in each record). Since 0.5.3 it
has three fingerprints - so a change to the application, or to how a result is
reported, no longer makes recorded worlds "another engine".

| Fingerprint | Covers | Decides |
|---|---|---|
| `simulation_digest` | everything that can influence a world: initial states, scenarios and the declarative model, randomness, event scheduling, transitions, actions and observations, resources, interventions, and the orchestration that runs worlds (`core`, `dist`, `resources`, `actions`, `agents`, `geo`, `regions/`, `scenarios/`, `model/`, `workflow`, `branch`, `experiment`, `dataset`, `checks`, `leakage`, `identity`) - and **every file not listed below** | whether a recorded world may be played back (`identity.same_engine`, `core.playback`, check E1) |
| `analysis_digest` | the analysis and its reporting: `analysis.py` (outcomes, comparisons, interventions, the report), `stats.py`, `conditions.py`, `tested_conditions.json`, `tested_environments.json`, `report.py`, `explain.py`, `validation.py`, `validation3.py` | whether a later rendering is the original analysis; never blocks playback |
| `application_digest` | Studio - every file under `studio/`, templates, styles, scripts and images included - and the package version (`__init__.py`) | nothing for playback |

Each fingerprint is a SHA-256 over its files' sorted relative paths and bytes (the same rule as the
legacy digest), so a checkout, a wheel and a container with the same files have the same
fingerprints (tested: a wheel built from the source tree).

The packaged temporal records under `evidence/` have a separate digest. Each record names the
simulation fingerprint it tested. Run `python -m planspiel.temporal digest` to identify the records
and `python -m planspiel.temporal compare` to regenerate and check them.

Playback also requires the same horizon contract and sampling protocol. An explicit protocol must
agree with the producer identity. A missing field identifies protocol 1 only for a recognised
release with matching version, simulation digest and source digest. Comparisons cannot pool
worlds from different sampling protocols.

## What each kind of change does

| Change | Playback of recorded worlds | Analysis identity |
|---|---|---|
| Studio (a style, a template, its code) or the package version | unaffected | unchanged |
| A statistical estimator | unaffected | changed |
| A reporting rule (a warning, an interval's presentation, an estimand's description) | unaffected | changed |
| A kernel transition | refused - another engine | evaluated on its own |
| A scenario's semantics | refused - another engine | evaluated on its own |
| A file not classified | refused - another engine (the conservative default) | evaluated on its own |

Reporting rules count as analysis because they shape the scientific reading of a result even when no
estimate changes. With another analysis digest, a report rendered later from a saved result says so:
the numbers and decisions are the saved ones, the wording and layout are the renderer's - a
rendering, not a reproduction of the original analysis (`explain.renderer_note`).

## Boundaries, enforced

`tests/test_identity_split.py`:

- every package file is in exactly one set; unlisted files are simulation; `__init__.py` may hold
  nothing but its docstring and `__version__`;
- nothing a world's execution reaches - the kernel, the Gleitzeit tasks, every scenario, the
  declarative model, and everything they import, lazily imported modules included - imports
  analysis or application code; the only declared crossings are `experiment.py` (it runs the worlds,
  then calls the analysis, and validates an experiment's analysis section) and `identity.py` (it
  records the package version);
- non-Python resources are read by their own kind (`tested_conditions.json` by analysis code,
  `regions/*.json` by `geo`);
- the change matrix above, one case per row; exactly one fingerprint moves per change.

A file that influences both a world and its analysis is simulation: correctness before a tidy split.

## Records from before 0.5.3 (migration)

Nothing is migrated and nothing is reinterpreted:

- New records carry `fingerprint_schema: 2`, the three fingerprints **and** the legacy
  `source_digest`, computed exactly as before.
- `same_engine(a, b)` rejects differing horizon contracts or sampling protocols.
  An unreadable explicit protocol prevents playback. If both records lack the field and the
  protocol cannot be established, the legacy comparison still applies to those two records.
  After these checks, compare simulation digests if both exist, otherwise source digests
  if both exist, otherwise the commits and uncommitted changes. This legacy fallback does
  not admit an unknown producer to a new analysis.
- `same_analysis(a, b)` is unknown (`None`) for a record without an analysis digest; a report rendered
  later says the analysis code "cannot be compared".
- Archived experiments keep their meaning; re-running them under 0.5.3 records schema 2.

## What a fingerprint does not establish

Code identity is not complete reproducibility. The scenario of an experiment that is not packaged
(`scenario_identity`), the experiment's parameters (`experiment.yaml`), dependency versions, the
Python version and platform (`environment`), and external inputs (model answers, files a scenario
reads) are recorded separately - and a world played back elsewhere is still verified step by step
against its recorded state hashes, never assumed.
