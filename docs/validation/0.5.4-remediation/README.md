# 0.5.4 remediation: evidence

*Names updated in 0.5.5: scenario and test names are written here as they are since 0.5.5, also inside quoted
output and commands. No number, date or finding was changed. A rerun against the sources of that time
needs the names found in those sources; the commands and the quoted output here show today's names, which those
sources did not print.*

**Scope:** 0.5.4 is a stabilisation release. The
frozen comparison point is `5df5f00`. This folder holds the evidence per finding, Group A first.

## Group A: scientific correctness

| Finding | Commit | What | Oracle / evidence |
|---|---|---|---|
| F9 | `e40bff3` | horizon contract 2 in the kernel: one event loop for `first_moment`, `step`, continuations, replay and branches | [horizon-oracle.md](horizon-oracle.md): hand-derived probe cases, an analytical reference scenario (hand table and closed forms), a censored time outcome |
| F9 | `eaf1062` | reference hashes regenerated | [reference-hashes.md](reference-hashes.md): 245 of 740 worlds changed, each explained |
| F9 | `ec9380d` | legacy labelling; historical validation labelled historical | `tests/test_legacy_fixture.py` (the original 0.5.2 fixture as the compatibility case); `../README.md`, "Status of this evidence" |
| F10 | `7f2400c` | outcome missingness, execution missingness, population mismatch; the last two put a comparison outside tested conditions | [f10-oracle.md](f10-oracle.md): 30 paired seeds, hand-derived estimates, an independent recomputation |
| F5 | `4159cff` | `fixed_policy_parameters`: an explicit acknowledgement, recorded, not a bypass | `tests/test_policy_parameters.py`: the threshold case (0.3 vs 0.5) |
| F8 | `c274a38` | the numeric invariant for every number read or produced | `tests/test_numeric_invariant.py`: the reproduction first, then the invariant |
| Fixtures | `4e21108` | Studio fixtures regenerated with the corrected engine and Gleitzeit 0.5.8 | [fixtures.md](fixtures.md) |

## Group B: execution integrity

| Finding | Commit | What | Evidence |
|---|---|---|---|
| GA-1, 2, 4, 5 | `dcf62d9` | the Group A review's items: the acknowledgement in a real `checks.json`, eligibility that never increases what may be reported, the changelog's assessment guidance, the order of ends | GA-1: [group-b-live.md](group-b-live.md) section 3; GA-2: its test fails on `4e21108`; GA-5: [horizon-oracle.md](horizon-oracle.md) |
| F1 | `54685f7` | a preview: exactly one Gleitzeit run per world, at most 30 moments, truncated worlds, no inference | `tests/test_preview_contract.py` |
| F2 | `f0ecd75` | the approval plan is an upper bound (`execution_bound`) | `tests/test_execution_bound.py`, `tests/test_plan_bound.py` |
| R4 | `c8ed5df` | an approval binds the plan the page showed | `tests/test_studio_execution.py`, `tests/test_start_lifecycle.py` |
| F3 | `95d428e` | the frozen identity enforced before approval, at Start, and in the runner | the same |
| F7, F6 | `c93bbd9`, `0150974` | an execution per Start, supervised outside Studio; at the time limit every submitted run confirmed ended or reported | `tests/test_supervisor.py`, `tests/test_start_lifecycle.py`; live: [group-b-live.md](group-b-live.md) |

## Group C: persistence and compatibility; the Group B review's items

| Finding | Commit | What | Evidence |
|---|---|---|---|
| GB-1 to GB-4 | `357158d` | every end accounts for every submission; `resolving` under a heartbeat with a total limit; interrupted starts with the approval store checked; the record's durability | `tests/test_supervisor.py`, `tests/test_studio_execution.py`; the reproductions on the candidate: [gb1](gb1-failed_runner_demo-on-candidate.txt), [gb2](gb2-heartbeat_gap_demo-on-candidate.txt) |
| F4 | `6d25f02` | immutable revision folders published by one atomic pointer; the model checked against the source before freezing | `tests/test_revisions.py` |
| R2 | `a47eba2` | a failed submission is "outcome unknown", recorded, never resent; Gleitzeit 0.5.8's duplicates documented | `tests/test_outcome_unknown.py` |
| R3 | `a00a851` | `gleitzeit>=0.5.8` | `tests/test_api_reference.py` |
| GB-5 | `d0509d6` | `ci/live-from-wheel.sh`: the live checks from a clean wheel of an exact commit | [group-c-live-d0509d6.txt](group-c-live-d0509d6.txt) |

**Live evidence (GB-5):** `ci/live-from-wheel.sh d0509d6`. It used a wheel built from a clean clone of
`d0509d6` (sha256 `694de998...`) and Gleitzeit 0.5.8 in a throwaway container. All three checks passed:
- Studio's preview, end to end;
- a real execution stopped at its limit, with 8 Gleitzeit runs cancelled and confirmed by Gleitzeit;
- `fixed_policy_parameters` in a real `checks.json`.

The candidate's commits after `d0509d6` change only `docs/`, so the wheel of the candidate is the one
tested. The integrated audit runs the same script on the exact final commit.

**Negative controls (X3), Group A and B, with each test's own failure message (GA-3):**
[negative-controls.md](negative-controls.md). F6's defect is demonstrated on `5df5f00` with its own
launcher in [f6_f7_demo_5df5f00.py](f6_f7_demo_5df5f00.py) ([output](f6_f7_demo_5df5f00-output.txt)).

## Rerunning the negative controls

```sh
git worktree add --detach /tmp/base-5df5f00 5df5f00
cp -r tests /tmp/base-5df5f00/nc_all            # the candidate's tests against the old source
cd /tmp/base-5df5f00/nc_all
PYTHONPATH=/tmp/base-5df5f00/src python -c "import planspiel; print(planspiel.__file__)"   # must be the worktree
PYTHONPATH=/tmp/base-5df5f00/src python -m pytest -p no:cacheprovider --junitxml=old.xml \
  test_horizon_contract.py test_horizon_reference.py test_unmatched_subjects.py test_policy_parameters.py \
  test_numeric_invariant.py \
  test_model_references.py::test_an_ar1_trajectory_equals_its_hand_recursion_exactly \
  test_model_semantics.py::test_conditions_rising_edge_once_and_refractory \
  test_model_semantics.py::test_an_intervention_replaces_an_equation_in_its_window \
  test_scenarios.py::test_illness_x_hashes_did_not_move test_reference_hashes.py
```

For the candidate, run the same list from `tests/` without `PYTHONPATH`.

## Fingerprints

| Fingerprint | Changes | Because |
|---|---|---|
| `simulation_digest` | yes | `core.py` (F9), `model/compile.py` (F9: periodic operations at H; F8: parameters), `model/expr.py` and `model/__init__.py` (F8), `scenarios/illness_x.py` (F9) |
| `analysis_digest` | yes | `stats.py` (F10), `analysis.py` (the report names the horizon contract) |
| `application_digest` | yes | the runner (`experiment.py`, F5) and Studio (legacy labels) |
| engine identity | new field `horizon_contract: 2` | records without it were made under contract 1 |

Existing archives keep their recorded identities. They are read and labelled; they are not replayed
under contract 2 (X2).
