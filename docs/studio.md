# Planspiel Studio

A local, read-only view of Planspiel's results in the browser (decision 0027). Studio is a layer: it
reads result folders and calls existing Planspiel functions; it computes no statistic, runs no
simulation and never writes into a result folder. The core never imports it.

    uv pip install "planspiel[studio]"
    python -m planspiel.studio [DIR ...]          # http://127.0.0.1:8765

Options and environment: [docs/cli.md](cli.md#studio---results-in-the-browser).

## What a world page guarantees

A world is shown only when all of the following hold - otherwise its state says why, and nothing of
the world is shown:

1. **Every source run verified by Gleitzeit** (`branch.history`, the history endpoint with
   `verify=true`): the run's history graph re-hashed, and its records recomputed against its latest
   seal - the seal covers every task's input, result, error, attempts and files by their digests
   (Gleitzeit, `docs/features/evidence.md`). States per run: `verified`, `pending` (not sealed yet -
   Studio waits up to 20 s when nothing else stands in the way), `unavailable` (Gleitzeit could not
   be asked), `not found` (the connected Gleitzeit does not have the run), `mismatch` (history or
   records do not match the seal), `not checked` (no answer before the load's bound of 60 s).
2. **The records read are the ones the experiment recorded.** Gleitzeit verifies the records at the
   moment of the request; Studio reads them in a second request (`branch.task_results`, as
   `planspiel.dataset.load_worlds` does). The window between the two is closed by the experiment's
   own record, written when it ran (`runs.jsonl`): the start state must have the recorded
   `start_hash`, every step must continue the one before (`previous_state_hash`), and the last must
   end in the recorded `final_hash`. A difference is shown as `mismatch`.
3. **Kernel playback** reproduces every step's state hash - only when the records were made by the
   same engine code as the installed Planspiel; otherwise observations and hidden truth are not
   shown, with the reason.

What this does not establish: a seal is not a signature - it detects changes against the sealed
copy, not who wrote the records or edits before sealing, nor someone replacing records, seals and
`runs.jsonl` together. `runs.jsonl` is a local file: a result folder is as trustworthy as the place
it is kept.

## Statistics

Studio shows the saved results: the reports as the runner wrote them (an educational report not
saved is rendered from `checks.json` by `planspiel.report`, labelled as such). Intervals are the
reported ones (`ci`): an interval Planspiel suppressed - outside or known inadequate for the tested
operating conditions - is not drawn, even though the computed one is stored (`interval_computed`).
