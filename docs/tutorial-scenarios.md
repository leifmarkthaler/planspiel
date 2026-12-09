# Writing a scenario

This tutorial builds a complete scenario - suspected cauda equina syndrome,
`src/planspiel/scenarios/cauda_equina.py` - checks it, runs it in
Gleitzeit, and inspects the runs afterwards without Gleitzeit.

> The clinical content of the example is a placeholder. Its numbers make the
> machinery testable (hidden truth, time, a shared scanner, consequences of
> delay); they are not calibrated or reviewed, and nothing it produces is
> clinical evidence.

## Creating scenarios with AI coding agents

When an AI coding agent (or a person) implements a new scenario:

1. Read this tutorial and `src/planspiel/scenarios/cauda_equina.py`.
2. Write down the clinical assumptions first: hidden state, observable
   findings, available actions, shared resources, outcome measures.
3. Implement the scenario as an independent module with the interface below.
4. Keep every clinical parameter in `SCENARIO`, with a `version`.
5. Implement at least three scripted policies that represent different
   decision strategies.
6. Run `python -m planspiel.checks <scenario>` across several seeds
   and every world shape it will run with (e.g. one patient; several arriving
   together; more than one unit of each shared resource).
7. Add scenario-specific invariant tests in `tests/` (e.g. a resource never
   double-booked, a treatment applied at most once, the allocation rule
   followed), plus a test that calls `check_scenario`.
8. Do not modify the kernel (`core.py`) or other scenarios to accommodate a
   scenario unless explicitly asked to.
9. Mark every clinical number as illustrative unless it comes from a cited,
   reviewed source; say which.

A scenario is complete when the checks and its own tests pass. That
establishes computational consistency - determinism, exact playback,
isolation of hidden state - not clinical validity.

Declare in `REVEALING` what observations are *meant* to reveal about the
hidden truth, with a reason (section 4). The information check fails on any
revelation not declared there.

What the checks cannot judge, so a reviewer reads it:

- **Whether the declared revelations are clinically right** - a reason in
  `REVEALING` is a claim, not evidence.
- **Combinations of fields.** The information check looks at one observed
  field at a time; two fields together may still give the truth away.
- **Whether the allocation rule uses only observable information.**

In a first trial, an AI agent's pulmonary embolism scenario passed every other
check. The information check then showed that the pretest score, the D-dimer
value and the vital signs proved the hidden diagnosis for 36-91 % of
observations: their ranges with and without a PE did not overlap.

## The division of labour

| | Where | Needs Gleitzeit |
|---|---|---|
| **Running** worlds - agents decide, the world advances | `workflow.py`, `branch.py`, `experiment.py` | yes - every world is a Gleitzeit run |
| **Checking** a scenario before it runs | `checks.py` | no |
| **Archiving** runs | `branch.archive_runs` (reads the runs), `archive.py` (writes) | to read the runs |
| **Verifying** an archive | `verify.py` (level 1: standard library only; `--replay`: the kernel) | no |
| **Inspecting** an archived world, decision by decision | `replay.py` | no |

A scenario is a Python module. The kernel (`core.py`) calls its functions; it
never imports Gleitzeit, and neither does a scenario.

## 1. The rules a scenario lives by

- **The state is plain JSON** - dicts, lists, strings, numbers, booleans,
  `None`. No tuples, sets, objects or generators. The state is hashed after
  every step, stored as a checkpoint and sent between Gleitzeit tasks.
- **Randomness only from keyed streams**: `core.draw(state, "stream name")`
  (uniform in [0, 1)) and `core.gauss(state, "stream name", mu, sigma)`. A
  draw is a hash of (seed, stream, counter); the counters live in the state.
  Name streams per patient and purpose (`course:p1`, `bladder:p1`): two
  branches that do the same thing draw the same numbers, and a change in one
  stream never shifts another. Never `random`, `time`, files or the network.
- **A value that belongs to a key, not to a sequence** - the weather of hour
  14, the arrival of call 37, a property of a place - comes from
  `core.keyed(state, "stream", key)` (or `core.keyed_gauss`): a hash of
  (seed, stream, key) with no counter, so it is the same in every branch,
  however often and in whatever order it is asked for, and it may be used in
  `observe`. A counter draw follows the course of events; a keyed value
  does not depend on it.
- **Distributions** come from `planspiel.dist` on the same streams, as a
  sequence or per key: `uniform`, `bernoulli`, `categorical`, `normal`,
  `lognormal`, `exponential`, and `arrivals` (a Poisson process whose rate
  may vary by hour of the day - fully keyed, so every branch sees the same
  arrivals).
- **Draw only where the draw is needed.** `if compression > 0.7 and
  core.draw(...) < 0.1` draws only when the guard holds. A branch in which
  the guard does not hold leaves the stream untouched.
- **Time is virtual**: `state["clock"]`, in minutes. Things happen as events
  in the state's queue: `core.schedule(state, at, kind, priority, **payload)`.
- **The agent sees an observation, never the state.** The hidden truth lives
  under each patient's `hidden`; `observe()` builds what an agent may know.
- **`observe()` must not change the state** - not even a random counter. The
  kernel checks this on every step and raises if it happens. A noisy
  measurement draws on a copy (`copy.deepcopy(state)`), as the
  spondylodiscitis scenario does.

## 2. The interface

```python
SCENARIO = {...}                                  # its parameters - with a "version"

initial_state(seed, **world) -> state             # the world at its first decision moment
validate(state, pid, action) -> (applied, problem)
apply(state, {pid: action})                       # the valid actions of one moment
handle(state, event) -> pid | None                # one event; a patient who must decide now
observe(state, pid) -> observation
observations(state) -> {pid: observation}         # for state["pending"]
finished(state) -> bool                           # e.g. everyone discharged
outcome(state, pid) -> dict                       # what the evaluation reads

POLICIES = {name: observation -> action}          # scripted agents
prompt(observation) -> str                        # for model agents
HIDDEN_KEYS = (...)                               # checked: never in an observation
```

`core.step(state, actions, engine)` does the rest. It validates and applies
the actions, then processes events until someone has to decide (or the world
ends). It writes the transition record and returns the new state. The input
state is never changed.

## 3. Building the example

### Parameters

```python
SCENARIO = {
    "name": "suspected cauda equina syndrome (tutorial example)",
    "version": "0.1.0-illustrative",
    "horizon_h": 48,
    "arrivals_min": [0],
    "prevalence": 0.3,
    "mri": {"units": 1, "first_free_h": 1.0, "slot_every_h": 2, "scan_min": 30, "report_min": 30},
    "bladder_scan_min": 15,
    "surgery_after_h": 2,
    "reassess_h": 2,
}
```

Everything a reviewer may want to change belongs here, not in the code. The
dict is copied into the state; its hash (`scenario_hash`) and `version` go
into every record. A changed parameter is therefore a different, recognisable
scenario.

### The start: `initial_state`

```python
def initial_state(seed, patients=1, spacing_min=30, mri_units=None, scenario=None):
    sc = copy.deepcopy(scenario or SCENARIO)
    sc["arrivals_min"] = [i * spacing_min for i in range(patients)]
    if mri_units:
        sc["mri"]["units"] = mri_units
    state = core.new_state(seed, sc, sc["horizon_h"] * 60)        # the fields every world has
    state["resources"]["mri"] = resources.pool(sc["mri"]["units"], int(sc["mri"]["first_free_h"] * 60))
    for i, at in enumerate(sc["arrivals_min"]):
        pid = f"p{i + 1}"
        ces = core.draw(state, f"init:{pid}") < sc["prevalence"]
        compression = round(0.3 + 0.4 * core.draw(state, f"init:{pid}"), 4) if ces else 0.0
        state["patients"][pid] = {
            "id": pid, "arrived": None, "discharged": None, "token": 0, "surgery": None,
            "hidden": {"ces": ces, "compression": compression, "bladder": 1 if compression > 0.6 else 0},
            "symptoms": ["saddle numbness"] if compression > 0.5 else [],
            "orders": [], "results": [], "events": [],
        }
        core.schedule(state, at, "arrival", priority=0, patient=pid)
    return core.first_moment(state, sys.modules[__name__])          # run up to the first decision
```

- `core.new_state` sets what `step` relies on: clock, queue, random counters,
  `pending`, `done`, `patients`, `resources`.
- The keyword arguments (`patients`, `spacing_min`, `mri_units`) are the
  scenario's **world arguments**. Gleitzeit passes them on as `world={...}`.
- `core.first_moment` processes the first events (the arrivals). The world
  therefore starts with everyone who decides at its first moment: patients
  arriving together decide together.

### Events: `handle`

`handle` gets one event at `state["clock"]` and returns the patient who must
decide now, or `None`:

```python
def handle(state, event):
    pid, kind, now = event.get("patient"), event["kind"], state["clock"]
    p = state["patients"].get(pid)
    if p is None or p["discharged"] is not None:
        return None
    if kind == "arrival":
        p["arrived"] = now
        core.schedule(state, now + 60, "progress", priority=1, patient=pid)
        return pid
    if kind == "progress":                       # the hidden course, hourly
        _progress(state, p)
        core.schedule(state, now + 60, "progress", priority=1, patient=pid)
        return None
    if kind == "reassess":                       # obsolete if the patient decided since
        return pid if event["token"] == p["token"] else None
    if kind == "mri_result":
        ...
        return pid                               # a result: the patient's agent decides again
```

Two patterns worth copying:

- **Obsolete events.** Every decision raises the patient's `token`. A
  reassessment scheduled earlier carries the old token and is ignored. It
  still appears in the record's processed events, but it triggers no
  decision.
- **Priorities.** At the same minute, events run by `(time, priority,
  sequence)`: the course (priority 1) before results and reassessments (5).

### The hidden course

```python
def _progress(state, p):
    h, pid, now = p["hidden"], p["id"], state["clock"]
    if not h["ces"] or p["surgery"] == "done":
        return
    noise = core.gauss(state, f"course:{pid}", 0, 0.005)
    h["compression"] = round(min(1.0, max(0.0, h["compression"] + 0.02 + noise)), 4)
    if h["compression"] > 0.5 and "saddle numbness" not in p["symptoms"]:
        p["symptoms"].append("saddle numbness")          # observable from now on
    if h["compression"] > 0.7 and h["bladder"] < 2 and core.draw(state, f"bladder:{pid}") < 0.1:
        h["bladder"] += 1
```

Rounding is part of the model: it keeps states readable and hashes stable
across platforms. Round explicitly, in the scenario.

### Actions: `validate` and `apply`

`validate` decides whether an action is acceptable and never guesses. An
invalid action is recorded with a category, and the patient waits an hour:

```python
def validate(state, pid, action):
    if not isinstance(action, dict) or action.get("action") is None:
        return WAIT_ONE_HOUR, {"category": "unparseable", "reason": "no action"}
    kind = action["action"]
    if kind not in ACTION_NAMES:
        return WAIT_ONE_HOUR, {"category": "unknown", "reason": f"unknown action {kind!r}"}
    ...
    if kind == "refer_surgery" and not _mri_shows_compression(p):
        return WAIT_ONE_HOUR, {"category": "invalid_parameter", "reason": "no MRI showing compression"}
    return {"action": kind}, None
```

The categories (`unparseable`, `unknown`, `invalid_parameter`, `duplicate`)
end up in the record's `invalid_actions`, so a model agent's malformed answers
can be counted.

`apply` gets the valid actions of one moment, `{pid: action}`, and applies
them in patient order. **Shared resources are allocated by a stated rule,
never by who answered first:**

```python
ALLOCATION_RULE = "earliest free scanner; at one moment: reported saddle numbness first, then patient id"

def _allocate_mri(state, requests):
    sc = state["scenario"]["mri"]
    ordered = sorted(requests, key=lambda pid: (not _numb(state["patients"][pid]), pid))
    for a in resources.allocate(state, "mri", ordered, ALLOCATION_RULE, sc["slot_every_h"] * 60,
                                choose="longest_idle"):
        core.schedule(state, a["start"] + sc["scan_min"] + sc["report_min"], "mri_result", patient=a["patient"])
```

The rule uses only what is observable (a reported symptom), not the hidden
truth. The scenario decides the **order** of the requests; the pool
(`planspiel.resources`) decides the **unit** by a stated choice -
`"earliest_available"`, `"longest_idle"` or a function (the nearest
ambulance) - and books it, for a fixed slot or for a duration per booking
(`resources.pool(units, variable=True)`, e.g. a mission that lasts by its
travel time). Every allocation goes into the step's record (`allocations`:
unit, requested, start, until, rank, competing, rule), not into the state.
`resources.problems(pool, slot)` checks a pool's invariants for
`invariants()`.

### The form of an action: `ACTIONS`

A scenario can declare what an action of each role looks like, once:

```python
ACTIONS = {
    "dispatcher": {
        "care":        {"enum": ["outpatient", "inpatient"]},
        "destination": {"enum_from": "hospitals"},          # choices(state, key, "hospitals")
        "transport":   {"enum": ["parents", "ambulance", "air"]},
        "minutes":     {"type": "int", "min": 1, "max": 120, "when": {"transport": "parents"}},
    },
}
```

The kernel checks the form before `validate` (strictly: an unknown,
missing or out-of-range field is recorded as invalid, never repaired), so
`validate` checks only the world's rules. A model agent's prompt gets the
answer format generated from the same declaration (`actions.answer_format`),
and Gleitzeit the JSON schema (`actions.json_schema`) - prompt and check
cannot disagree. `scenarios/triage_desk.py` is the example; the first two
scenarios still validate by hand (`ACTION_NAMES`).

### What the agent sees, and the end

```python
def observe(state, pid):
    p = state["patients"][pid]
    return {"patient": pid, "time_h": round(state["clock"] / 60, 2),
            "complaint": "low back pain radiating to both legs",
            "symptoms": list(p["symptoms"]), "results": copy.deepcopy(p["results"]),
            "orders_pending": [o["what"] for o in p["orders"] if o["status"] != "released"],
            "surgery": p["surgery"]}
```

No `hidden`, nothing of other patients. `outcome(state, pid)` is what an
evaluation reads (here: true CES, bladder function, decompressed, time of the
MRI report, missed). It may use the hidden truth: the agent never sees it.

### Agents

`POLICIES` maps names to functions `observation -> action`: here `mri_all`,
`scan_first`, `discharge`. They are the deterministic baselines; a switching
policy `"scan_first>mri_all@1"` (the first for decisions 1..1, then the
second) works for every scenario. `prompt(observation)` is the request a
model agent gets (`--agent ollama:<model>`).

## 4. Check it - before it runs anywhere

```
$ python -m planspiel.checks cauda_equina --seeds 30 \
      --world '{}' --world '{"patients": 3, "spacing_min": 0}' \
      --world '{"patients": 3, "spacing_min": 0, "mri_units": 2}'
ok   interface
ok   plain JSON
ok   determinism
ok   playback
ok   ends
ok   no leak
ok   invalid
ok   branching
```

| Check | Fails when |
|---|---|
| interface | a function or `SCENARIO["version"]` is missing |
| plain JSON | a state does not survive canonical JSON unchanged (a tuple, a set, an object) |
| determinism | the same seed and policy give different records - e.g. a draw from `random` |
| playback | the recorded actions alone do not reproduce every step |
| ends | a world is still running after the decision budget |
| no leak | an observation contains `hidden` or a key from `HIDDEN_KEYS` |
| invalid | a malformed action raises, or is accepted as valid |
| branching | a branch with the original's policy does not end in the original's state |
| information | an observed field reveals hidden truth and the scenario does not declare it in `REVEALING` |

**The information check** pairs every observation with the patient's hidden
values at that moment, over all seeds, worlds and policies:

- **Categorical hidden values** (a bool, a category, a grade): a field fails
  when one of its values never occurs under another hidden value. That means
  a number outside the other class's range, or a category the other class
  never shows. It is reported when this proves the truth for at least 10 % of
  a class's observations.
- **Continuous hidden values:** a field that copies the value, or follows it
  perfectly monotonically.

Passing the information check does not prove that the observations keep the
diagnosis uncertain. It finds single fields with disjoint ranges, and copies.
It does not find information spread over several fields, or effects too rare
for the samples. Its sensitivity has not been measured beyond one example.

Overlapping distributions are the cure. A test with 90 % sensitivity must
sometimes be negative with the disease; a score must overlap between the
groups.

Intended revelations are declared, with a reason:

```python
REVEALING = {
    "ces": {"results[mri].report": "placeholder: the MRI is assumed perfect (no false results)",
            "results[bladder_scan].residual_ml": "retention occurs only with a true CES (a red flag)",
            "symptoms[*]": "saddle numbness is reported only with a true CES (a red flag; placeholder model)",
            "surgery": "a referral is valid only after an MRI showing compression - the agent's own action"},
    "bladder": {"results[bladder_scan].residual_ml": "the bladder scan measures retention",
                "results[mri].report": "no compression means no CES, so no retention (a model implication)"},
}
```

- **Field paths:** dict keys joined by `.`. A list of dicts with a `"what"`
  becomes `[what]`, any other list `[*]`. `"*"` stands for every field, e.g.
  for a hidden value the agent knows because it caused it (antibiotics it
  started).
- **The output:** the CLI lists the declared revelations with their reasons,
  so a reviewer sees every one.
- **Rare values are not judged.** A hidden value seen in fewer than 30
  observations (e.g. a rare complication) cannot be judged; the CLI lists it
  under "not judged". No finding there is no evidence of no leak: run more
  seeds or world shapes until the list is empty.
- **A field that only exists under one hidden value** reveals it by being
  there - a symptom list that is empty without the disease. The check
  reports it ("present only when").
- **Not analysed here:** time fields (`time_h`, `*.at`, `*_at`), since when
  things happen is the world's structure, and combinations of fields. Both
  are measured by the next check.

### How much the observations reveal: `leakage`

```
$ python -m planspiel.leakage cauda_equina --seeds 300 --world '{}' \
      --world '{"patients": 3, "spacing_min": 0}'
```

The one-field check finds fields that prove a hidden value. This measures
how much all fields together reveal: two classifiers (logistic regression
for linear combinations, gradient-boosted trees for interactions) learn to
predict each hidden value from the observation, trained on 60 % of the seeds
and evaluated on the others. Per hidden value: AUROC with a 95 % interval
(bootstrap over seeds), Brier score, calibration error, sensitivity and
specificity, and the AUROC per decision moment. Once with every field, once
without the fields `REVEALING` declares ("undeclared"). An undeclared AUROC
of 0.8 or more is marked, with the fields the model relies on.

A mark is a prompt to look, not a verdict: clinical signs are meant to be
informative. Whether the amount is right is the clinical review's question;
this makes the amount visible. Its own sensitivity is tested with a planted
leak (two fields, each unrelated to the diagnosis, together revealing it),
which only the trees find. Needs scikit-learn: `pip install "planspiel[leakage]"`.

The checks drive the worlds with the scripted policies in plain Python - as a
test of the scenario. In `tests/`, `check_scenario(engine, seeds, worlds)`
does the same, so a scenario is checked in CI.

## 5. Run it in Gleitzeit

With a Gleitzeit server running (`GLEITZEIT_API_URL`, default
`http://localhost:8000`), from the command line:

```
$ python -m planspiel.workflow --scenario cauda_equina \
      --world '{"patients": 2, "spacing_min": 0}' --seed 176 --agent scan_first
```

or from Python, with a branch:

```python
import asyncio
from planspiel import core
from planspiel.workflow import run_world
from planspiel.branch import encounter_from, world_steps, archive_runs

world = {"patients": 2, "spacing_min": 0}
runs, records, final = run_world(176, "scan_first", scenario="cauda_equina", world=world)

start, steps = asyncio.run(world_steps(runs))
checkpoint = steps[0][1]                                   # the state after decision 1
branch = encounter_from.run(checkpoint, "mri_all", runs[0], 1, core.digest(checkpoint),
                            "branch", None, 90, "cauda_equina", timeout=600)

archive_runs("archives/cauda-176", [
    {"id": "original", "runs": runs},
    {"id": "mri_all_after_1", "runs": [branch.workflow_id], "kind": "branch",
     "parent": {"world": "original", "after_decision": 1}},
], scenario="cauda_equina")
```

Every decision moment is one iteration of a Gleitzeit loop: a map over the
patients who decide (each agent sees only its patient's observation), then
`advance`, which calls `core.step`. The scenario's name travels next to the
state from task to task. Gleitzeit workers import the scenario module, so it
has to be importable where the workers run (see section 7).

A model agent: `--agent ollama:qwen3.5:4b --options '{"temperature": 0, "seed": 1}'`.
Model, digest, settings and the prompt's hash are recorded per decision.

### Batch experiments

`experiment.py` runs many worlds, branches them and checks every run (exact
playback, branch = full rerun, isolation, the scenario's invariants), then
archives and verifies them. It knows no clinic - a scenario declares what it
needs:

```python
WORLD = {    # the keyword arguments of initial_state an experiment varies
    "patients":    {"type": "int", "default": 1, "short": "p", "doc": "patients in the world"},
    "spacing_min": {"type": "int", "default": 30, "short": "sp", "doc": "minutes between arrivals"},
    "mri_units":   {"type": "int", "default": 1, "short": "u", "doc": "MRI scanners"},
}
METRICS = {  # every field of outcome(), with its meaning
    "missed":       {"kind": "flag", "better": "lower", "safety": True,
                     "doc": "a true CES left without decompression"},
    "ces":          {"kind": "truth", "doc": "the hidden truth"},
    "mri_report_h": {"kind": "time", "unit": "h", "better": "lower"},
    ...
}

def invariants(final): ...     # optional: [problem] - what must hold in every finished world
def redundant(world): ...      # optional: True for a combination that repeats another
def timeline(state, pid): ...  # optional: what happened to a patient, for pages and images
```

Kinds: `time`, `grade`, `count`, `flag`, `category`, `truth` (the hidden
state, reported as prevalence) and `label` (not reported). `METRICS` must
cover `outcome()` exactly - a test checks it, so a new outcome field cannot
go unreported. `resources.problems` checks a pool (fixed slots or variable bookings)
(scanners) for `invariants`.

An experiment names its scenario and gives values for its axes; an axis left
out takes its default:

```yaml
name: cauda-smoke
scenario: cauda_equina
seeds: {start: 0, stop: 3}
worlds: {patients: [1, 2], spacing_min: [30, 0]}
agents: [scan_first, mri_all]
branching: {of_agents: [scan_first], depths: [0.5], alternatives: [mri_all]}
```

```
$ python -m planspiel.experiment experiments/cauda-smoke.yaml
```

With two or more agents the summary also compares them, **paired**: the
same seed and world give the same patients (common random numbers), so each
patient yields a difference, agent minus reference, and the 95 % interval is
a bootstrap over seeds (a seed's patients are not independent). What is to be
shown is fixed before the run, in the experiment file:

```yaml
analysis:
  primary: neuro_grade          # a time, grade, count or flag of METRICS
  compare: [mri_now, no_mri]    # reference first (default: the agents)
  minimal_difference: 1.0       # the smallest difference that matters
  alpha: 0.05                   # optional, as power (0.8)
```

The primary comparison comes first, with its digest, per world configuration
and with the seeds the minimal difference needs (from the spread of the
per-seed differences - a pilot sizes the real experiment); all other
measures follow as exploratory, without correction for multiple
comparisons. A time reached under one agent only is counted, not compared.

An axis the scenario lacks, a value of the wrong type or an agent the
scenario does not have is refused before anything runs. The summary reports
every measure per agent in its own terms - a rate with its 95 % interval, a
mean and range, counts - safety measures first, never one score across them.

## 6. Inspect it - without Gleitzeit

The archive holds content-addressed state snapshots and the records. Verify
it, then replay it:

```
$ python archives/cauda-176/verify.py archives/cauda-176 --replay
{"verified": true, ..., "checked": {"states": 10, "worlds": 2, "records": 9, "replayed_steps": 9}}

$ python -m planspiel.replay archives/cauda-176
original                 original        4 decisions
mri_all_after_1          branch          5 decisions

$ python -m planspiel.replay archives/cauda-176 original
#1     0.00 h
  p1 saw      {"complaint": "low back pain radiating to both legs", "symptoms": [], ...}
  p1 decided  bladder_scan  (scan_first)
  p2 saw      {"complaint": "low back pain radiating to both legs", "symptoms": ["saddle numbness"], ...}
  p2 decided  bladder_scan  (scan_first)
      0.25 h  bladder_result  {"patient": "p1"}
      0.25 h  bladder_result  {"patient": "p2"}

#2     0.25 h
  p1 saw      {..., "results": [{"what": "bladder_scan", "at": 15, "residual_ml": 43}], ...}
  p1 decided  discharge  (scan_first)
  p2 saw      {..., "results": [{"what": "bladder_scan", "at": 15, "residual_ml": 260}], ...}
  p2 decided  order_mri  (scan_first)
  mri -> p2: unit 0 at 1.00 h, rank 1 of 1
...
end: all patients discharged at 5.00 h
  p1 {"ces": true, "bladder": "normal", "decompressed": false, ..., "missed": true}
  p2 {"ces": true, "bladder": "incomplete retention", "decompressed": true, ...}

4 decisions replayed; every state and every observation matches the record.
```

Both `verify.py --replay` and `replay.py` refuse an archive recorded by other
engine code than the installed one (another commit, or other uncommitted
changes). Check out the recorded commit (the records name it) to replay it;
`--allow-other-engine` replays anyway and says so, since that is a different
experiment.

Run anything you want to replay later **from a clean commit.** A run from a
tree with uncommitted changes records only their hash, not the changes, so
it can never be replayed exactly. The batch runner refuses such a tree unless
given `--allow-dirty`.

The replay re-executes every step from the archived start state with the
recorded actions:

- **States:** every resulting state must have the recorded hash.
- **Observations:** they are not stored. The replay recomputes them, and the
  record's observation hashes prove they are what the agents got.

A changed record makes the replay stop at the step where it leaves the
recorded course.

| Option | Shows |
|---|---|
| `--hidden` | the hidden truth at each decision, and the hourly course events |
| `--at 3` | the complete state after decision 3 (JSON) |
| `--diff OTHER` | where two worlds part, and how each ends |
| `--json` | the replay as data |

```
$ python -m planspiel.replay archives/cauda-176 original --diff mri_all_after_1
{"same_state_until_decision": 1, "first_different_decision": 2, "same_final_state": false,
 "ends": {"original": {... "p1": {..., "missed": true}},
          "mri_all_after_1": {... "p1": {..., "decompressed": true, "missed": false}}}}
```

Here both worlds are the same through decision 1. At decision 2 the original
discharges p1 after a normal bladder scan (the compression had not yet caused
symptoms), while the branch orders an MRI and finds it.

## 7. Where a scenario lives

- **In this package**: `src/planspiel/scenarios/<name>.py`. It is
  loaded by its short name (`cauda_equina`).
- **Anywhere else**: any importable module, by its dotted name
  (`--scenario mylab.scenarios.sepsis`). It must be installed where the
  Gleitzeit workers run (e.g. `uv pip install --no-deps -e .` into their
  environment). The archive records the module name, and `verify.py --replay`
  and `replay.py` import it from there.

Scripted policies are the module's `POLICIES`, or those of a module
`<name>_policies` next to it (as spondylodiscitis does).

## 8. Checklist

- [ ] `SCENARIO` with a `version`; every tunable number in it.
- [ ] The state is plain JSON; `core.new_state` + `core.first_moment`.
- [ ] Randomness only via `core.draw` / `core.gauss` (a sequence) or `core.keyed` / `core.keyed_gauss` (a value per key), streams named per patient and purpose, draws only behind their guard.
- [ ] Rounding explicit, in the scenario.
- [ ] `observe` returns no hidden key, nothing of other patients, and changes nothing.
- [ ] `HIDDEN_KEYS` lists the hidden keys.
- [ ] Tests and scores overlap between diagnoses where they should; every intended revelation is in `REVEALING` with its reason.
- [ ] Invalid actions categorised; nothing guessed.
- [ ] Shared resources through `planspiel.resources`: the order by a stated rule on observable information, the unit by a stated choice.
- [ ] Obsolete events ignored (tokens).
- [ ] `outcome` reports what an evaluation needs.
- [ ] `python -m planspiel.checks <scenario>` passes for every world shape you will run.
- [ ] A test in `tests/` calls `check_scenario`.

## Limits today

- The comparison page (`export.py` and its demo data) is still written for
  spondylodiscitis (its MRI allocations and the demo runs it reads); the
  batch runner is not - it runs any scenario that declares `WORLD` and
  `METRICS`.
- Scenarios are code. `checks.py` catches mistakes; it is no sandbox for
  scenario files from unknown authors. A declarative layer is planned (P1.1):
  parameters and state as pydantic models with generated JSON Schema, rules
  still in Python. It would generate the interface above, so everything in
  this tutorial stays valid. Restricted expressions (CEL) are under
  evaluation for scenarios from outside.
