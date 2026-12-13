# Studio execution against a real Gleitzeit - 711ba9b (2026-12-13)

`tests/live/check_studio_execution.py`: a draft of `experiments/models/declared-treatment.json`, its
snapshot, an approved **preview** started from Studio - the experiment runner as its own process,
every world submitted to the configured Gleitzeit - and its results.

## Setup (a throwaway container, removed afterwards)

| | |
|---|---|
| Planspiel | 0.5.4 wheel built from a clean clone of 711ba9b, sha256 `b619ed0f7b870eb215c883d67d25728d819f0af42f4cc9171dbc509d5a8a0778` |
| Gleitzeit | 0.5.8 from PyPI (`gleitzeit==0.5.8`) |
| Image | `python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34` (python:3.11-slim) |
| Redis | inside the container (Debian's redis-server 8.0.2) |
| Gleitzeit API | `gleitzeit serve --api-port 8010`, published on 127.0.0.1:8010 only; nothing listened on port 8000 - a submission ignoring the address (Gleitzeit's F12) would have failed |
| Studio | in the container, logged in with that Gleitzeit's own token; `GLEITZEIT_API_URL=http://127.0.0.1:8010` |

## Result: exit 0

```
ok    preview of sha256:f6c620f321eb... started
ok    a second start with the same approval is refused
ok    the preview completed
ok    one result folder: ['ci-studio-preview-preview-f6c620f321eb-20261213T210751']
ok    every check passed
ok    checks.json names the snapshot
ok    experiment.yaml names the snapshot
ok    4 worlds (2 seeds x 2 agents)
ok    every world's first run carries the snapshot in Gleitzeit (4/4)
ok    Runs links to the results
```

The container's Gleitzeit token (43 characters) was searched for in the result folder, the runner's
log and Studio's workspace: not found.

## Found on the way

The first attempt (a2989ed) completed the runs but wrote no `checks.json`: inside `run_experiment` a
nested helper named `snapshot` (the E3 graph state) shadowed the new parameter, so the summary held a
function. Fixed in 711ba9b (renamed `graph_state`; a static test that nothing in `run_experiment`
rebinds the name). The offline suite had not run `run_experiment`; this live check now runs in CI's
live job.
