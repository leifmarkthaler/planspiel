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
6. Run `python -m planspiel.checks <scenario> --calibrate` across several
   seeds and every world shape it will run with (e.g. one patient; several
   arriving together; more than one unit of each shared resource) - the
   checks, the run statistics (state size, decision moments) and the
   calibration report (section 4).
7. Add scenario-specific invariant tests in `tests/` (e.g. a resource never
   double-booked, a treatment applied at most once, the allocation rule
   followed), plus a test that calls `check_scenario`.
8. Do not modify the kernel (`core.py`) or other scenarios to accommodate a
   scenario unless explicitly asked to.
9. Mark every clinical number as illustrative unless it comes from a cited,
   reviewed source; say which.

**Done means run, not written.** A scenario is complete when the checks pass
(the state budget among them), its own tests pass, and the calibration
report has been read and its flags answered - all attached to the change as
the commands' output. Code that has not been executed is a draft. Passing
establishes computational consistency - determinism, exact playback,
isolation of hidden state, a state Gleitzeit can afford - not clinical
validity, and not that the scenario can tell policies apart.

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

In a second trial (2026-12-10), an agent wrote a laboratory world from this
tutorial without running it. The API was right throughout; the economics and
the science were not: the state carried every hourly value of every patient
(430 kB, Gleitzeit stores it at every decision - some 50 MB per world); the
agent was asked at every lab result, also after treating (three quarters of
its decisions could change nothing); 94 % of patients fell ill under every
policy, and a free treatment prevented every event - so "treat everyone" was
perfect and every comparison 0 or 1. The rules in section 1 and the budget
and calibration in section 4 come from it.

## The division of labour

Planspiel is a layer over Gleitzeit: Planspiel defines, Gleitzeit runs,
records, branches, compares and archives.

| | Planspiel | Gleitzeit |
|---|---|---|
| **The world** - its rules | the scenario module, called by the kernel (`core.py`) | - |
| **Running** worlds - agents decide, the world advances | the workflow definitions (`workflow.py`, `experiment.py`) | every world is a run; every step a recorded task |
| **Branching** - another agent from decision k on | the changed definition (agent `A>B@k`) | `replay_workflow`: only what gets a different input runs again; `get_lineage` |
| **Comparing** two worlds | - | `diff_runs` - task by task |
| **Verifying, archiving, exporting** | - | history against the seal, archive (S3), PROV / RO-Crate |
| **Checking** a scenario while you write it | `checks.py`, `leakage.py` | (to run as Gleitzeit runs - being moved) |

A scenario is a Python module. The kernel calls its functions; neither
imports Gleitzeit - so they run inside Gleitzeit's tasks and can be
unit-tested, not so that worlds run anywhere else.

## 1. The rules a scenario lives by

- **The state is plain JSON** - dicts, lists, strings, numbers, booleans,
  `None`. No tuples, sets, objects or generators. The state is hashed after
  every step, stored as a checkpoint and sent between Gleitzeit tasks.
- **Randomness only from Planspiel's streams** - never `random`, `time`,
  files or the network. Two kinds, and the choice matters:
  - **keyed by meaning - the default for anything that should be the same
    disturbance under every policy**: `core.keyed(state, "variable", key)`
    (or `core.keyed_gauss`, `dist.*(..., key=...)`), a hash of (seed,
    variable, key) with no counter. Key it by what it means - (patient,
    hour), (patient, drug, week), call 37 - never by how many draws came
    before: the illness of week 14, the noise of hour 30, a patient's outcome
    disturbance are then the same in every branch and under every policy,
    however events are ordered, and may be read in `observe`.
  - **sequential**: `core.draw(state, "stream")` / `core.gauss(...)`, the
    n-th number of a named stream (counters in the state). Fine for what
    happens once in fixed order (a patient's values at arrival) or every hour
    unconditionally. **Behind a policy-dependent guard or per
    policy-dependent event it shifts**: under two policies its k-th draw
    belongs to different moments - reproducible, but no longer the same
    disturbance ([random-streams.md](random-streams.md) audits every
    packaged scenario). Name streams per patient and purpose (`course:p1`).
- **Measurement noise apart from the course**: a lab value's error is its
  own variable (keyed by patient and time of the specimen), not the
  disease's noise - so measuring more often never changes the disease.
- **Distributions** come from `planspiel.dist` on the same streams, as a
  sequence or per key: `uniform`, `bernoulli`, `categorical`, `normal`,
  `lognormal`, `exponential`, and `arrivals` (a Poisson process whose rate
  may vary by hour of the day - fully keyed, so every branch sees the same
  arrivals).
- **A sequential draw only where it is needed** - `if compression > 0.7 and
  core.draw(...) < 0.1` draws only when the guard holds and leaves the stream
  untouched otherwise; but such a guarded stream shifts between policies
  (above) - for a disturbance that should be shared, key it instead.
- **Declare when a value takes effect** if it is drawn before it happens:
  `core.keyed(state, "deterioration", pid, at=minute)` (every draw and every
  `dist` function takes `at=`). A deterioration at hour 30 drawn at
  admission, tomorrow's weather drawn this morning - `at` says when it
  becomes real. It changes no value; it lets temporal integrity verification
  (section 4) replace everything after a cut and prove nothing earlier
  depended on it. Undeclared, a draw counts as taking effect when it is drawn:
  a setup draw without `at` is an initial condition - or a future the check
  cannot see. A forecast is never a draw of its own: compute it from what is
  already known.
- **Time is virtual**: `state["clock"]`, in minutes. Things happen as events
  in the state's queue: `core.schedule(state, at, kind, priority, **payload)`.
- **The agent sees an observation, never the state.** The hidden truth lives
  under each patient's `hidden`; `observe()` builds what an agent may know.
- **`observe()` must not change the state** - not even a random counter. The
  kernel checks this on every step and raises if it happens. A noisy
  measurement draws on a copy (`copy.deepcopy(state)`), as the
  spondylodiscitis scenario does - or, better, keys its noise.
- **The state is what the next steps need - not a history.** Gleitzeit
  stores the whole state at every decision moment (it is each step's input
  and result). A list that grows by an entry per hour and patient costs
  hundreds of kB per world after a week and tens of MB in Gleitzeit. History
  is not lost by leaving it out: exact playback rebuilds every state from
  the records, and the records keep every action and event. Keep running
  totals where an outcome needs them (`tally`); keep the last few results an
  observation shows. The checks fail a state over 50 kB (section 4).
- **Ask an agent only when its choice can still change something.** Every
  decision moment is a Gleitzeit task with the whole state; a run holds
  about 90 moments, a longer world continues in further runs, and a branch
  can start only within the first run. After an absorbing choice (treated,
  discharged, referred), do not return the patient from `handle` for that
  choice again; batch what can be batched (one contact, not one decision per
  lab value).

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
booking, unit, requested, start, until, rank, competing, rule), not into the
state.

**A booking's life.** Every booking has an id (`mri:7`); operations name it,
never just the unit, so a stale "ambulance back" event cannot end the unit's
next mission:

| Operation | What it does |
|---|---|
| `resources.release(state, pool, booking, at=None, reason)` | an active booking ends early; later bookings keep their start (nothing is pulled forward) |
| `resources.cancel(state, pool, booking, reason)` | a booking that has not started leaves the pool |
| `resources.block(state, pool, unit, start, until, reason)` | breakdown, maintenance, end of shift; returns the bookings it overlaps as `conflicts` |
| `resources.move(state, pool, unit, location, reason)` | the unit's location from now (allowed during a mission) |
| `resources.available(state, pool, at)` | the units free at a minute (read-only) |
| `resources.allocate_joint(state, requests, rule, together=False)` | several pools at once (ambulance and emergency doctor): all booked or none |

Nothing is rescheduled for you: a block over bookings leaves them, and the
scenario releases or cancels each conflict in the same step - left as it is,
the invariant fails. `allocate` never books into a block. Every operation
goes into the record (`resource_ops`: op, booking, unit, minute, before,
after, reason, result). Finished bookings leave the state after every step
(the records keep them), so a pool stays small however long the world runs.
`resources.problems(pool)` checks the state (for `invariants_always`); the
scenario checks and the experiment's E5 also rebuild each pool's whole
timeline from the records (`resources.history_problems`) - across
continuation runs - and find a double booking the state no longer shows.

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
| resources | a pool breaks its invariants in a recorded state, or its timeline rebuilt from the records shows a unit booked twice at once or during a block |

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

### Temporal integrity: nothing from the future

`python -m planspiel.checks <scenario> --temporal` runs each world again
with every draw that takes effect after a cut replaced (cuts at 25, 50 and
75 % of the world's end; `at=` declared later than the cut, or undeclared and
drawn after it). Every observation and every decision up to the cut must
stay byte-identical. The report says what it covered - per stream the draws
replaced, kept, and drawn without `at` - and a world in which nothing was
replaced is **not tested**, never passed. `--strict` fails on any stream
drawn at setup without `at`. A planted leak (an outcome disturbance drawn
early and shown as a "risk forecast") is what the test suite uses to show it
finds one; the key check (`no leak`) cannot. Passing is evidence against a
leak through the declared draws, not proof that none exists.

### What it costs, and whether it can tell policies apart

The checks also report run statistics and fail a state over the budget:

```
$ python -m planspiel.checks ckd_outpatient --world '{"patients": 3, "months": 24}' --calibrate
...
ok   budget

run statistics: largest state 9,302 bytes (+161 per decision at most), up to 46 decision
moments per world, repeated actions 49% on average
```

(`budget`: no state larger than 50,000 bytes.)

More than 90 decision moments in a world prints a warning: it needs
continuation runs, and branches start only within the first run. "Repeated
actions" is information only - waiting is a real choice - but a high share
of decisions after an absorbing choice is a scenario asking too often.

`--calibrate` adds every outcome measure per scripted policy, and flags what
would make an experiment uninformative:

```
calibration - every measure per scripted policy (kernel only, a test of the scenario):
  threshold: renal_event 95%, treated 92%, infected 93%, ...
  treat_all: renal_event 0%, treated 100%, infected 93%, ...
  FLAG renal_event: treat_all nearly eliminates it (0%) while another policy reaches 96%
       - does the intervention have a cost or a harm?
  FLAG infected: the hidden condition is present in 93%-93% under every policy
```

Calibrate before any experiment: a safety outcome near 0 or 1 under every
policy, a free intervention that prevents everything, a condition nearly
everyone (or no one) has, policies that never differ - each makes the
comparison say nothing. Give interventions a cost or a harm, a time window
in which they help, and rates well inside (0, 1); the scripted policies
should span sensible strategies, not only extremes. The calibration found,
for instance, that the triage desk's default world (4 patients) never harms
anyone under any policy - harm appears only when patients crowd (8 patients
and 2 doctors: 0.4-4 %).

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

or from Python, with a branch - a Gleitzeit replay with a changed agent:

```python
import asyncio
from gleitzeit.client import GleitzeitClient
from planspiel.workflow import encounter

world = {"patients": 2, "spacing_min": 0}
original = encounter.run(176, "scan_first", None, None, None, None, 90, "cauda_equina", world, timeout=600)

# from decision 2 on, mri_all: the same definition with the switching agent "A>B@k"
changed = encounter.to_dict(176, "scan_first>mri_all@1", None, None, None, None, 90, "cauda_equina", world)

async def branch():
    async with GleitzeitClient("http://localhost:8000") as c:
        r = await c.replay_workflow(original.workflow_id, workflow=changed)
        return r["workflow_id"]        # a linked run: get_lineage, diff_runs(original, branch)

branch_id = asyncio.run(branch())
```

The branch ends in the state a fresh run of `scan_first>mri_all@1` ends in;
Gleitzeit links it to the original (`get_lineage`) and
compares the two task by task (`diff_runs`).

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
def invariants_always(state): ...  # optional: [problem] - what must hold in every state
                                 #   (checked at the start and after every decision)
def redundant(world): ...      # optional: True for a combination that repeats another
def timeline(state, pid): ...  # optional: what happened to a patient, for pages and images
```

**Defining an outcome.** A `time` has an origin (arrival, onset, the first
contact) and a unit; say what `None` means (not reached - never zero) and
what happens when the act comes before the origin (a treatment before the
onset is not "a delay of 0"). A `flag` says who is in its denominator. A
measure the scripted policies cannot move is not worth reporting; a measure
every policy maxes out compares nothing (`--calibrate`). Thresholds the
policies use belong in `SCENARIO`, read from there - not copied.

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

**Replacing one decision.** `branching` switches the whole policy from
decision k on (`A>B@k`). `interventions` replaces a single decision while the
policy continues - after decision k, the next decision gets a given action,
do(A_k+1 = a), and the agent goes on as before:

```yaml
interventions:
  of_agents: [scan_first]
  depths: [0.5]                    # where k lands - as for branches, within the first run
  actions: [{action: "order_mri"}, {action: "refer_surgery"}]
  decider: first                   # the first decider due at k+1 (default: all of them)
```

Each becomes a Gleitzeit replay of the original - decisions 1..k reused - and
a fresh full run of the same agent spec (`scan_first!k|<decider>=<action>`),
checked like branches (E2, E3; E7 where the scenario has an oracle). The
summary lists per action how many subjects' outcomes changed against the
original world and the mean difference - descriptive, without an interval:
the estimand's inference is not validated yet.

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

## 6. Inspect it - in Gleitzeit

Every world is a Gleitzeit run, so everything Gleitzeit offers for a run
applies:

- **The UI** (`gleitzeit serve`, port 8004): the run's tasks - each
  decision's `decide` (what the agent saw and answered) and `advance` (the
  transition record: actions, events, allocations, hashes) - and its history,
  version by version.
- **Verification:** `get_workflow_history(run, verify=True)` checks the run's
  records against its seal; the batch runner does it for every run (E6).
- **Comparison:** `diff_runs(original, branch)` - task by task, where two
  worlds part.
- **Export and archive:** `export_run(run, format="prov-json" | "ro-crate")`;
  Gleitzeit archives finished runs to the object store.
- **The kernel's own check:** each transition record carries the hashes of
  the state before and after and of the observations; `core.playback` re-
  executes the recorded actions (the batch runner's E1).

Run anything you want to replay later **from a clean commit.** A run from a
tree with uncommitted changes records only their hash (`identity.py`), not the
changes. The batch runner refuses such a tree unless given `--allow-dirty`.

## 7. Where a scenario lives

- **In this package**: `src/planspiel/scenarios/<name>.py`. It is
  loaded by its short name (`cauda_equina`).
- **Anywhere else**: any importable module, by its dotted name
  (`--scenario mylab.scenarios.sepsis`). It must be installed where the
  Gleitzeit workers run (e.g. `uv pip install --no-deps -e .` into their
  environment).

Scripted policies are the module's `POLICIES`, or those of a module
`<name>_policies` next to it (as spondylodiscitis does).

### Worlds over months: `ckd_outpatient` (an engine test)

`scenarios/ckd_outpatient.py` is an **engine test case**, not a clinical
model: outpatient care over 12-24 months with placeholder numbers, to show
what longitudinal worlds need - with the same interface, no kernel change:

- **time**: decisions only at contacts; the hidden course in a weekly tick
  per patient (`core.schedule(state, now + WEEK, "week", ...)`);
- **medication**: prescription, intake (hidden adherence; self-medication
  nobody documents), exposure counted per week taken, effects - kept apart;
- **interaction rules as data**: the largest applicable multiplier counts
  (nested rules - a product would count the same risk twice), a hazard per
  week;
- **exogenous events** (attendance, intercurrent illness) as keyed values -
  the same under every policy and in every branch;
- **delayed results**: the value fixed when the specimen is taken, released
  later, an abnormal one calls the patient back;
- **invariants**: `invariants_always(state)` (no result before its specimen,
  exposure within the weeks followed) and the terminal `invariants(final)`
  (every patient followed to the horizon);
- **continuations**: `experiments/ckd-engine-test.yaml` runs with
  `max_moments: 4`, so every world needs several Gleitzeit runs.

Events cannot be removed from the queue: an obsolete one (a visit replaced
by a later decision) carries a token and is ignored in `handle`.

## Declarative scenarios (`planspiel.model`)

A scenario can also be written as a model of nodes and triggers and compiled
into this same contract - one engine, two ways to write a scenario. The page
**[Two ways to write a scenario](scenarios.md)** shows two worlds both ways,
declarative and procedural side by side (tested to give the same worlds), and
is the reference for the model's elements, triggers, expressions and
guarantees.

### Resources, capabilities and pathways, declared

(0.5.5.) Facilities, resource pools, their availability, requirements that need several resources at once, and
the transport between facilities are part of the model too - no `Model.hook`, no scenario code
([api.md](api.md#resources-capabilities-joint-requirements-and-regions-055)). A complete example with invented,
non-clinical values: a heavy part must be repaired at a works, where a **crane and a certified welder** have to be
free at the same time; trucks are shared; the part goes directly to the works, or via an inspection yard with a
30-minute stop. Which route is a world parameter, so both routes meet the same drawn world.

```python
from planspiel.model import Model

def model() -> Model:
    M = Model("declared_resources", version="0.1.0", horizon_min=1440, subjects=5, arrival="(index - 1) * 20",
              params={"route": 1}, doc="invented example: repairs needing a crane and a certified welder together")
    M.baseline("weight_kg", "uniform(100, 1500)")
    M.facility("yard", place="yard", capabilities=["inspection"])
    M.facility("works", place="works", capabilities=["lifting", "welding"])
    M.pool("truck", units=2, occupied_until="uniform(0, 40)")
    M.pool("inspector", units=1, at="yard", provides=["inspection"], occupied_until="uniform(0, 30)")
    M.pool("crane", units=1, at="works", provides=["lifting"], occupied_until="uniform(0, 90)",
           blocks=[{"start": "120", "until": "180", "when": "bernoulli(0.3)"}])                # maintenance
    M.pool("welder", units=[{"certified_kg": 500}, {"certified_kg": 2000}], at="works", provides=["welding"],
           occupied_until="uniform(0, 60)")
    M.requirement("inspect", alternatives=[[{"capability": "inspection", "at": "yard", "minutes": "20"}]])
    M.requirement("repair", latest="240", alternatives=[[
        {"capability": "lifting", "at": "works", "minutes": "45"},
        {"capability": "welding", "at": "works", "minutes": "45", "where": "certified_kg >= weight_kg"}]])
    M.pathway("direct", origin="depot", on=["start"], when="route == 1",
              legs=[{"to": "works", "minutes": "70", "vehicle": "truck", "requirement": "repair"}])
    M.pathway("via_yard", origin="depot", on=["start"], when="route == 2",
              legs=[{"to": "yard", "minutes": "25", "vehicle": "truck", "stop": "30", "requirement": "inspect"},
                    {"to": "works", "minutes": "50", "requirement": "repair"}])
    M.outcome("ready", "realized('direct', 'ready') if route == 1 else realized('via_yard', 'ready')",
              kind="time", unit="min", better="lower")
    M.outcome("not_repaired", "realized('direct', 'failed') if route == 1 else realized('via_yard', 'failed')",
              kind="flag", better="lower")
    M.outcome("welding_from", "realized('direct', 'access@welding') if route == 1 else "
                              "realized('via_yard', 'access@welding')", kind="time", unit="min")
    return M

```

(The file is `tests/reference/resources_example.py`; its canonical spec is
`experiments/models/declared-resources.json`, which a test keeps equal to it.) What it declares, layer by layer:

- **capabilities** - the works *can* lift and weld (`facility`); the yard can inspect;
- **capacity** - one crane, two welders with an attribute `certified_kg`, one inspector, two shared trucks
  (`pool`);
- **availability, per world** - each unit is busy for a drawn time at the start (`occupied_until`), and the crane
  has a maintenance block in 30 % of the worlds (`blocks` with `when`);
- **access** - `repair` needs the crane *and* a welder certified for the part's weight, for 45 minutes, starting
  together, at the latest 240 minutes after the request (`requirement`).

One world (seed 3) on the direct route. At the start the drawn availability is: truck 0 busy until 31, truck 1 until
3; crane until 73; welder 0 (500 kg) until 24, welder 1 (2000 kg) until 14. Part p01 weighs 797 kg:

| | p01 (797 kg) | p02 (332 kg, starts at 20) |
|---|---|---|
| truck | unit 1, free at 3: departs 3, arrives 73 | unit 0, free at 31: departs 31, arrives 101 |
| crane + welder | crane free at 73, welder 0 excluded (500 < 797), welder 1 free: **ready 73** | the crane is p01's until 118; welder 0 now eligible and free: **ready 118** |

The second part waits for the first part's crane - capacity is shared by every subject of a world. (The trucks
here have no `base`, so a truck is booked for the trip alone; give the pool a `base` and its trips book the approach
from where the truck is, and with `returns="base"` the way back - [api.md](api.md#resources-capabilities-joint-requirements-and-regions-055).) Via the yard,
the same world gives p01 inspection at 28, departure from the yard at 58 (the stop), the works at 108 - `ready` 108.
The outcomes read it with `realized()`; `access@welding` is when welding was first available along the way.

Run it as data - an experiment needs no scenario module (`experiments/ci-resources.yaml`):

```yaml
scenario: model:models/declared-resources.json
seeds: {start: 0, stop: 4}
worlds:
  patients: [5]
parameters:
  route: [1, 2]
analysis:
  primary: ready
  compare: {axis: route, reference: 1}
```

and take its raw rows - every outcome and every realized pathway time, per world and subject - from whichever
Gleitzeit it ran on: `python -m planspiel.dataset rows <experiment output> --to rows/`.

## 8. Checklist

- [ ] `SCENARIO` with a `version`; every tunable number in it.
- [ ] The state is plain JSON; `core.new_state` + `core.first_moment`.
- [ ] Randomness only via `core.draw` / `core.gauss` (a sequence) or `core.keyed` / `core.keyed_gauss` (a value per key), streams named per patient and purpose, draws only behind their guard.
- [ ] A variable that should be the same disturbance under every policy is keyed by its meaning (patient, variable, moment) - a sequential stream behind a policy-dependent guard shifts ([random-streams.md](random-streams.md)).
- [ ] Rounding explicit, in the scenario.
- [ ] `observe` returns no hidden key, nothing of other patients, and changes nothing.
- [ ] `HIDDEN_KEYS` lists the hidden keys.
- [ ] Tests and scores overlap between diagnoses where they should; every intended revelation is in `REVEALING` with its reason.
- [ ] Invalid actions categorised; nothing guessed.
- [ ] Shared resources through `planspiel.resources`: the order by a stated rule on observable information, the unit by a stated choice; releases, cancellations and conflicts by booking id, each conflict resolved in its step.
- [ ] A value drawn before it takes effect declares `at=`; `--temporal` passes (not "not tested") for the worlds you will run.
- [ ] Obsolete events ignored (tokens).
- [ ] `outcome` reports what an evaluation needs.
- [ ] `python -m planspiel.checks <scenario> --calibrate` passes for every world shape you will run - its output attached.
- [ ] The state holds what the next steps need - no per-hour history (budget 50 kB); playback rebuilds the past.
- [ ] An agent is asked only while its choice can still change something.
- [ ] The calibration flags are answered: interventions have a cost or harm, outcome rates lie well inside (0, 1), policies differ.
- [ ] Every `time` outcome has an origin and a meaning for `None`; policy thresholds are read from `SCENARIO`.
- [ ] A test in `tests/` calls `check_scenario`.

## Limits today

- **Datasets from recorded worlds** (for training and testing world models):
  `python -m planspiel.dataset export experiments/out/<experiment> --split
  0.7,0.15,0.15` runs a Gleitzeit workflow that replays every complete world
  with a read-only observer and verifies it against its records, failing
  closed: every field replay regenerates (clock, deciders, inputs, events,
  allocations, scenario hash, resulting state, observations), the engine,
  gaps and continuation links, the recorded final state. Four tables
  (observations, truth, events, outcomes - values with their type, JSON
  Pointer paths; Parquet with `planspiel[dataset]`, else JSON lines) and a
  manifest become files of the run; `python -m planspiel.dataset download
  <run> --to DIR` fetches them, checked against their recorded digests.
  Counterfactual coupling is "established" only where the scenario's
  closed-form oracle ran on every exported world and passed - never by
  replay. The truth is the scenario's `truth(state)`, else each patient's
  `hidden`; `--truth changes` writes only what changed, deletions included
  (a world of 99 patients: 172 x fewer truth rows). Every source run's
  history must verify against its Gleitzeit seal. Splits are by seed and stable: adding
  seeds never moves one. Coverage starts at each world's first checkpoint
  (events before it are not exported). Memory stays bounded (batches within
  a world: ~110 MB for 4 or 12 large worlds); one task holds the whole export
  (Gleitzeit's limit: an hour) - larger exports would need several tasks
  (not built).
- **Worlds without decisions** (`DECIDES = False`) run as one Gleitzeit task from start to end - no
  checkpoints between: a long world is one long task, lost whole if its worker is interrupted, its
  intermediate states not recorded by Gleitzeit (playback reproduces them). Measure representative
  world sizes before relying on it.
- **Branching and interventions** start within the original's first Gleitzeit
  run only. Interventions continue a scripted policy (not a model agent yet);
  their effects are reported descriptively - intervals for them need their own
  validated estimand.

- A comparison page across scenarios is not built yet (the old one was
  spondylodiscitis-only and is removed); until then: Gleitzeit's UI and
  `diff_runs`.
- Scenarios are code. `checks.py` catches mistakes; it is no sandbox for
  scenario files from unknown authors. A declarative model's expressions are
  restricted (parsed and interpreted, never `eval`), but the module that
  compiles it, its hooks and its policies are still Python - so a declarative
  scenario from an unknown author is no sandbox either.
