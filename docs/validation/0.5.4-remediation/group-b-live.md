# Group B: live execution evidence (0.5.4)

Three live checks were run against a real Gleitzeit, from a wheel of the candidate. All three passed.

## Setup (a throwaway container, removed afterwards)

| | |
|---|---|
| Planspiel | wheel built from a clean clone of `0150974` (Group B's code complete), sha256 `454e2ad6cf4f6c9d4931da44bf18000dd1ea9c4bec42afd148287164707c94ed` |
| Gleitzeit | 0.5.8 from PyPI (`gleitzeit==0.5.8`) |
| Image | `python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34` (python:3.11-slim); Python 3.11.18 |
| Redis | inside the container (Debian's redis-server 8.0.2) |
| Gleitzeit API | port 8011 inside the container. Nothing was published to the host, and the owner's Gleitzeit (:8000) and Redis (:6379) were never contacted |

## 1. Studio's execution: a preview through the supervisor (`tests/live/check_studio_execution.py`)

A draft, its snapshot, the approval of the preview the page showed (R4), and a Start. The supervisor runs
the runner, whose frozen-identity check (F3) passes, and the preview ends in its supervisor's final status.

```
ok    preview of sha256:eca59af87409... started
ok    a second start with the same approval is refused
ok    the preview completed (its supervisor's final status)
ok    one result folder: ['ci-studio-preview-preview-eca59af87409-31f4c40bc37a']
ok    every check passed 
ok    checks.json names the snapshot
ok    experiment.yaml names the snapshot
ok    4 worlds (2 seeds x 2 agents)
ok    every world's first run carries the snapshot in Gleitzeit (4/4)
ok    Runs links to the results
```

## 2. The time limit (F6, F7): a real execution stopped while its runs were in Gleitzeit (`tests/live/check_supervisor_timeout.py`)

The runner, started by the supervisor, submitted 20 worlds, and a 12 s limit fell while they ran. By then the
runner had submitted 8 Gleitzeit runs. The supervisor stopped the local runner. It then cancelled the 7 runs
still going and confirmed the one that had already completed. Gleitzeit itself, asked afterwards, has every
one of them in a final state. Nothing was unresolved and no submission had an unknown outcome, so the
execution is reported as fully stopped.

```
ok    the supervisor stopped the preview at its limit (timed_out)
ok    the runner had submitted 8 Gleitzeit runs before the limit
ok    the supervisor accounted for every submitted run
ok    each known run is confirmed ended or reported unresolved
ok    workflow-36cd6640-5507-44d1-b863-975e9eb66b20: confirmed cancelled - Gleitzeit says cancelled
ok    workflow-3f8789be-68d9-4a24-9ab9-bc0f9c8798b4: confirmed cancelled - Gleitzeit says cancelled
ok    workflow-56c8982d-7204-4b1a-a964-dcae660497b7: confirmed completed - Gleitzeit says completed
ok    workflow-57c3eafa-d02a-44e4-baa9-2dab38e11ce1: confirmed cancelled - Gleitzeit says cancelled
ok    workflow-c5a25458-8977-4689-988e-e9561bb76b6b: confirmed cancelled - Gleitzeit says cancelled
ok    workflow-e1192666-061b-45bb-8e27-db80de6c6bc7: confirmed cancelled - Gleitzeit says cancelled
ok    workflow-e7f5ce07-2be1-4ba4-91de-e699c6a0dc96: confirmed cancelled - Gleitzeit says cancelled
ok    workflow-ef4c8106-9d20-4189-9eac-b52f4dc7ae8b: confirmed cancelled - Gleitzeit says cancelled
ok    'fully stopped' only when nothing is unresolved or unknown
ok    the detail never claims a remote stop it has not confirmed
ok    the local runner is gone
```

The supervisor's final status:

```json
{
 "state": "timed_out",
 "detail": "stopped after 12 s (the preview's time limit): the local runner was stopped; 8 Gleitzeit runs confirmed ended (7 cancelled now). a confirmed cancellation means Gleitzeit stopped the run; a model call already under way in it may still have completed",
 "remote": {
  "cancelled": [
   "workflow-57c3eafa-d02a-44e4-baa9-2dab38e11ce1",
   "workflow-e7f5ce07-2be1-4ba4-91de-e699c6a0dc96",
   "workflow-ef4c8106-9d20-4189-9eac-b52f4dc7ae8b",
   "workflow-3f8789be-68d9-4a24-9ab9-bc0f9c8798b4",
   "workflow-e1192666-061b-45bb-8e27-db80de6c6bc7",
   "workflow-c5a25458-8977-4689-988e-e9561bb76b6b",
   "workflow-36cd6640-5507-44d1-b863-975e9eb66b20"
  ],
  "confirmed": {
   "workflow-36cd6640-5507-44d1-b863-975e9eb66b20": "cancelled",
   "workflow-3f8789be-68d9-4a24-9ab9-bc0f9c8798b4": "cancelled",
   "workflow-56c8982d-7204-4b1a-a964-dcae660497b7": "completed",
   "workflow-57c3eafa-d02a-44e4-baa9-2dab38e11ce1": "cancelled",
   "workflow-c5a25458-8977-4689-988e-e9561bb76b6b": "cancelled",
   "workflow-e1192666-061b-45bb-8e27-db80de6c6bc7": "cancelled",
   "workflow-e7f5ce07-2be1-4ba4-91de-e699c6a0dc96": "cancelled",
   "workflow-ef4c8106-9d20-4189-9eac-b52f4dc7ae8b": "cancelled"
  },
  "fully_stopped": true,
  "known": [
   "workflow-57c3eafa-d02a-44e4-baa9-2dab38e11ce1",
   "workflow-e7f5ce07-2be1-4ba4-91de-e699c6a0dc96",
   "workflow-ef4c8106-9d20-4189-9eac-b52f4dc7ae8b",
   "workflow-3f8789be-68d9-4a24-9ab9-bc0f9c8798b4",
   "workflow-56c8982d-7204-4b1a-a964-dcae660497b7",
   "workflow-e1192666-061b-45bb-8e27-db80de6c6bc7",
   "workflow-c5a25458-8977-4689-988e-e9561bb76b6b",
   "workflow-36cd6640-5507-44d1-b863-975e9eb66b20"
  ],
  "outcome_unknown": [],
  "unresolved": {}
 }
}
```

## 3. GA-1: `fixed_policy_parameters` in a real run's `checks.json` (`experiments/ci-policy-parameters.yaml`)

```
ok    4 worlds; fixed_policy_parameters recorded in checks.json and experiment.yaml; the policy acted at its default
```

From the run's `checks.json`: `fixed_policy_parameters` ['threshold'], `parameters`
{'threshold': [0.5]}, 4 worlds, 4 complete, 4 Gleitzeit runs,
engine `horizon_contract` 2.

All three checks also run in CI's live job.
