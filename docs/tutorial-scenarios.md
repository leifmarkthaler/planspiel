# Writing a scenario

This tutorial builds a complete scenario - Illness Y,
`src/planspiel/scenarios/illness_y.py` - checks it, runs it in
Gleitzeit, and inspects the runs afterwards without Gleitzeit. The code and
the prose use the same neutral names
([scenarios.md](scenarios.md#display-labels)): the condition, Factor B, the
function grade, Test 1, Scan 2 and procedure B.

> The content of the example is a placeholder. Its numbers make the
> machinery testable (hidden truth, time, a shared scanner, consequences of
> delay); they are not calibrated or reviewed, and nothing it produces is
> evidence about any real condition.

## Creating scenarios with AI coding agents

When an AI coding agent (or a person) implements a new scenario:

1. Read this tutorial and `src/planspiel/scenarios/illness_y.py`.
2. Write down the domain assumptions first: hidden state, observable
   findings, available actions, shared resources, outcome measures.
3. Implement the scenario as an independent module with the interface below.
4. Keep every domain parameter in `SCENARIO`, with a `version`.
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
9. Mark every domain number as illustrative unless it comes from a cited,
   reviewed source; say which.

**Done means run, not written.** A scenario is complete when the checks pass
(the state budget among them), its own tests pass, and the calibration
report has been read and its flags answered - all attached to the change as
the commands' output. Code that has not been executed is a draft. Passing
establishes computational consistency - determinism, exact playback,
isolation of hidden state, a state Gleitzeit can afford - not real-world
validity, and not that the scenario can tell policies apart.

Declare in `REVEALING` what observations are *meant* to reveal about the
hidden truth, with a reason (section 4). The information check fails on any
revelation not declared there.

What the checks cannot judge, so a reviewer reads it:

- **Whether the declared revelations are right for the domain** - a reason in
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
| **Experiment branches** | verify the checkpoint after decision k and change policy at k + 1 | execute a fresh continuation linked to the checkpoint |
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
- **A sequential draw only where it is needed** - `if factor_b > 0.7 and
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
  Illness X scenario (`illness_x`) does - or, better, keys its noise.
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
  about 90 moments, and a longer world continues in further runs (a branch
  starts from the verified state after any moment k). After an absorbing choice (treated,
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
MAX_PENDING(state) -> {role: n}                   # the most pending decision keys per role at any moment
```

`MAX_PENDING` (since 0.5.5) bounds how many decision keys a role can have pending at once anywhere in the world the
state belongs to - for the built-ins, one per patient. It sizes Gleitzeit runs (planspiel.capacity: how many complete
decision moments fit one run). A scenario without it still runs scripted agents (each map is bounded by its item
limit, 100); a model agent is refused until it is declared, or given per run (`max_pending`). A moment with more
pending keys than declared is refused before its map expands.

`core.step(state, actions, engine)` does the rest. It validates and applies
the actions, then processes events until someone has to decide (or the world
ends). It writes the transition record and returns the new state. The input
state is never changed.

## 3. Building the example

### Parameters

```python
SCENARIO = {
    "name": "suspected Illness Y (tutorial example)",
    "version": "0.1.0-illustrative",
    "horizon_h": 48,
    "arrivals_min": [0],
    "prevalence": 0.3,
    "scan_2": {"units": 1, "first_free_h": 1.0, "slot_every_h": 2, "scan_min": 30, "report_min": 30},
    "test_1_min": 15,
    "procedure_b_after_h": 2,
    "reassess_h": 2,
}
```

Everything a reviewer may want to change belongs here, not in the code. The
dict is copied into the state; its hash (`scenario_hash`) and `version` go
into every record. A changed parameter is therefore a different, recognisable
scenario.

### The start: `initial_state`

```python
def initial_state(seed, patients=1, spacing_min=30, scan_2_units=None, scenario=None):
    sc = copy.deepcopy(scenario or SCENARIO)
    sc["arrivals_min"] = [i * spacing_min for i in range(patients)]
    if scan_2_units:
        sc["scan_2"]["units"] = scan_2_units
    state = core.new_state(seed, sc, sc["horizon_h"] * 60)        # the fields every world has
    state["resources"]["scan_2"] = resources.pool(sc["scan_2"]["units"], int(sc["scan_2"]["first_free_h"] * 60))
    for i, at in enumerate(sc["arrivals_min"]):
        pid = f"p{i + 1}"
        present = core.draw(state, f"init:{pid}") < sc["prevalence"]
        factor_b = round(0.3 + 0.4 * core.draw(state, f"init:{pid}"), 4) if present else 0.0
        state["patients"][pid] = {
            "id": pid, "arrived": None, "discharged": None, "token": 0, "procedure_b": None,
            "hidden": {"condition_present": present, "factor_b": factor_b,
                       "function_grade": 1 if factor_b > 0.6 else 0},
            "symptoms": ["sign S"] if factor_b > 0.5 else [],
            "orders": [], "results": [], "events": [],
        }
        core.schedule(state, at, "arrival", priority=0, patient=pid)
    return core.first_moment(state, sys.modules[__name__])          # run up to the first decision
```

- `core.new_state` sets what `step` relies on: clock, queue, random counters,
  `pending`, `done`, `patients`, `resources`.
- The keyword arguments (`patients`, `spacing_min`, `scan_2_units`) are the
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
    if kind == "scan_2_result":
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
    if not h["condition_present"] or p["procedure_b"] == "done":
        return
    noise = core.gauss(state, f"course:{pid}", 0, 0.005)
    h["factor_b"] = round(min(1.0, max(0.0, h["factor_b"] + 0.02 + noise)), 4)
    if h["factor_b"] > 0.5 and "sign S" not in p["symptoms"]:
        p["symptoms"].append("sign S")                   # observable from now on
    if h["factor_b"] > 0.7 and h["function_grade"] < 2 and core.draw(state, f"function_grade:{pid}") < 0.1:
        h["function_grade"] += 1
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
    if kind == "request_procedure_b" and not _scan_2_shows_factor_b(p):
        return WAIT_ONE_HOUR, {"category": "invalid_parameter", "reason": "no Scan 2 showing Factor B"}
    return {"action": kind}, None
```

The categories (`unparseable`, `unknown`, `invalid_parameter`, `duplicate`)
end up in the record's `invalid_actions`, so a model agent's malformed answers
can be counted.

`apply` gets the valid actions of one moment, `{pid: action}`, and applies
them in patient order. **Shared resources are allocated by a stated rule,
never by who answered first:**

```python
ALLOCATION_RULE = "earliest free scanner; at one moment: reported sign S first, then patient id"

def _allocate_scan_2(state, requests):
    sc = state["scenario"]["scan_2"]
    ordered = sorted(requests, key=lambda pid: (not _sign_s(state["patients"][pid]), pid))
    for a in resources.allocate(state, "scan_2", ordered, ALLOCATION_RULE, sc["slot_every_h"] * 60,
                                choose="longest_idle"):
        core.schedule(state, a["start"] + sc["scan_min"] + sc["report_min"], "scan_2_result", patient=a["patient"])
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

**A booking's life.** Every booking has an id (`scan_2:7`); operations name it,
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
            "complaint": "complaint C",
            "symptoms": list(p["symptoms"]), "results": copy.deepcopy(p["results"]),
            "orders_pending": [o["what"] for o in p["orders"] if o["status"] != "released"],
            "procedure_b": p["procedure_b"]}
```

No `hidden`, nothing of other patients. `outcome(state, pid)` is what an
evaluation reads (here: whether the condition was present, the function grade,
whether the procedure was done, the time of the Scan 2 report, missed). It may
use the hidden truth: the agent never sees it.

### Agents

`POLICIES` maps names to functions `observation -> action`: here `scan_all`,
`test_first`, `discharge`. They are the deterministic baselines; a switching
policy `"test_first>scan_all@1"` (the first for decisions 1..1, then the
second) works for every scenario. `prompt(observation)` is the request a
model agent gets (`--agent ollama:<model>`).

## 4. Check it - before it runs anywhere

```
$ python -m planspiel.checks illness_y --seeds 30 \
      --world '{}' --world '{"patients": 3, "spacing_min": 0}' \
      --world '{"patients": 3, "spacing_min": 0, "scan_2_units": 2}'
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
    "condition_present": {
        "results[scan_2].report": "placeholder: Scan 2 is assumed perfect (no false results)",
        "results[test_1].test_1_value": "a raised function grade occurs only with the condition (a red flag)",
        "symptoms[*]": "sign S is reported only with the condition (a red flag; placeholder model)",
        "procedure_b": "a request is valid only after Scan 2 showing Factor B - the agent's own action"},
    "function_grade": {
        "results[test_1].test_1_value": "Test 1 measures the function grade",
        "results[scan_2].report": "no Factor B means no condition, so grade 0 (a model implication)"},
}
```

- **Field paths:** dict keys joined by `.`. A list of dicts with a `"what"`
  becomes `[what]`, any other list `[*]`. `"*"` stands for every field, e.g.
  for a hidden value the agent knows because it caused it (a treatment it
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
$ python -m planspiel.checks long_term_monitoring --world '{"patients": 3, "months": 24}' --calibrate
...
ok   budget

run statistics: largest state 9,302 bytes (+161 per decision at most), up to 46 decision
moments per world, repeated actions 49% on average
```

(`budget`: no state larger than 50,000 bytes.)

More than 90 decision moments in a world prints a warning: it needs
continuation runs (branches start from the verified state after k, in any run). "Repeated
actions" is information only - waiting is a real choice - but a high share
of decisions after an absorbing choice is a scenario asking too often.

`--calibrate` adds every outcome measure per scripted policy, and flags what
would make an experiment uninformative:

```
calibration - every measure per scripted policy (kernel only, a test of the scenario):
  threshold: adverse_event 95%, treated 92%, factor_a 93%, ...
  treat_all: adverse_event 0%, treated 100%, factor_a 93%, ...
  FLAG adverse_event: treat_all nearly eliminates it (0%) while another policy reaches 96%
       - does the intervention have a cost or a harm?
  FLAG factor_a: the hidden condition is present in 93%-93% under every policy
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
$ python -m planspiel.leakage illness_y --seeds 300 --world '{}' \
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

A mark is a prompt to look, not a verdict: observed signs are meant to be
informative. Whether the amount is right is the domain review's question;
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
$ python -m planspiel.workflow --scenario illness_y \
      --world '{"patients": 2, "spacing_min": 0}' --seed 176 --agent test_first
```

For a low-level Gleitzeit replay with a changed scripted agent, use the Python example below.
The batch experiment runner instead starts a fresh continuation from a verified checkpoint.

```python
import asyncio
from gleitzeit.client import GleitzeitClient
from planspiel.workflow import encounter

world = {"patients": 2, "spacing_min": 0}
original = encounter.run(176, "test_first", None, None, None, None, 90, "illness_y", world, timeout=600)

# from decision 2 on, scan_all: the same definition with the switching agent "A>B@k"
changed = encounter.to_dict(176, "test_first>scan_all@1", None, None, None, None, 90, "illness_y", world)

async def branch():
    async with GleitzeitClient("http://localhost:8000") as c:
        r = await c.replay_workflow(original.workflow_id, workflow=changed)
        return r["workflow_id"]        # a linked run: get_lineage, diff_runs(original, branch)

branch_id = asyncio.run(branch())
```

The branch ends in the state a fresh run of `test_first>scan_all@1` ends in;
Gleitzeit links it to the original (`get_lineage`) and
compares the two task by task (`diff_runs`).

Every decision moment is one iteration of a Gleitzeit loop: a map over the
patients who decide (each agent sees only its patient's observation), then
`advance`, which calls `core.step`. The scenario's name travels next to the
state from task to task. Gleitzeit workers import the scenario module, so it
has to be importable where the workers run (see section 7).

A model agent: `--agent ollama:qwen3.5:4b --options '{"temperature": 0, "seed": 1}'`.
Model, digest, settings and the prompt's hash are recorded per decision. Playback uses the
recorded decision. A new request can return another answer even at temperature zero.

### Batch experiments

`experiment.py` runs many worlds and checks playback, invariants and run seals.
When branches are requested it checks isolation and compares deterministic
branches with fresh full reruns. The scenario declares the inputs and outcomes it needs.

```python
WORLD = {    # the keyword arguments of initial_state an experiment varies
    "patients":    {"type": "int", "default": 1, "short": "p", "doc": "patients in the world"},
    "spacing_min": {"type": "int", "default": 30, "short": "sp", "doc": "minutes between arrivals"},
    "scan_2_units": {"type": "int", "default": 1, "short": "u", "doc": "scanners"},
}
METRICS = {  # every field of outcome(), with its meaning
    "missed":       {"kind": "flag", "better": "lower", "safety": True,
                     "doc": "the condition present and left without procedure B"},
    "condition_present": {"kind": "truth", "doc": "the hidden truth"},
    "scan_2_report_h": {"kind": "time", "unit": "h", "better": "lower"},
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
name: illness-y-smoke
scenario: illness_y
seeds: {start: 0, stop: 3}
worlds: {patients: [1, 2], spacing_min: [30, 0]}
agents: [test_first, scan_all]
branching: {of_agents: [test_first], depths: [0.5], alternatives: [scan_all]}
```

```
$ python -m planspiel.experiment experiments/illness-y-smoke.yaml
```

**Replacing one decision.** `branching` switches the whole policy from
decision k + 1 on (`A>B@k`). `interventions` replaces a single decision while the
policy continues - after decision k, the next decision gets a given action,
do(A_k+1 = a), and the agent goes on as before:

```yaml
interventions:
  of_agents: [test_first]
  depths: [0.5]                    # where k lands - as for branches: round(d * n) on the original's n moments
  actions: [{action: "order_scan_2"}, {action: "request_procedure_b"}]
  decider: first                   # the first decider due at k+1 (default: all of them)
```

Each placed intervention starts from the verified state after decision k. The experiment
compares that continuation with a fresh full run of the same agent spec (`test_first!k|<decider>=<action>`),
checked like branches (E2, E3; E7 where the scenario has an oracle). The
summary lists per action how many subjects' outcomes changed against the
original world and the mean difference - descriptive, without an interval:
the estimand's inference is not validated yet.

With two or more agents the summary compares each agent with a reference. It pairs
subjects by identifier within a seed and world configuration. Check that the scenario
preserves the intended population and aligns the relevant random disturbances.
A common seed alone cannot establish either property. Patients within a world can
share exposures, so uncertainty calculations use independent seed groups.

Specify the comparison before running the experiment.

```yaml
analysis:
  primary: grade_1              # a time, grade, count or flag of METRICS
  compare: [scan_now, no_scan]  # reference first (default: the agents)
  minimal_difference: 1.0       # the smallest difference that matters
  alpha: 0.05                   # optional, as power (0.8)
```

Read the state beside each comparison.

- **Confirmatory** comparisons report a primary interval. A direction appears only when
  the interval excludes zero and the remaining safeguards permit it.
- **Exploratory** comparisons can show an explicitly requested, permitted interval.
  They give no confirmatory preference.
- **Descriptive** comparisons report the estimate when available, without an interval.

The outcome type and tested conditions determine the interval method. A time reached
under only one agent is counted separately. The summary describes each agent's
outcomes using rates, means, ranges or counts. It lists safety measures first.
For a flag, a per-agent rate can carry its own 95% bootstrap interval over seeds.
That interval describes one policy. To compare policies, read the paired difference
and its eligibility reasons. The comparison can be descriptive even when both
individual rates have intervals.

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
  loaded by its short name (`illness_y`).
- **Anywhere else**: any importable module, by its dotted name
  (`--scenario mylab.scenarios.queue`). It must be installed where the
  Gleitzeit workers run (e.g. `uv pip install --no-deps -e .` into their
  environment).

Scripted policies are the module's `POLICIES`, or those of a module
`<name>_policies` next to it (as `illness_x` does).

### Worlds over months: `long_term_monitoring` (an engine test)

`scenarios/long_term_monitoring.py` (long-term monitoring) is an **engine test case**, not a model of
any real condition: outpatient care over 12-24 months with placeholder numbers, to show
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
- **continuations**: `experiments/monitoring-engine-test.yaml` runs with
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
  The manifest's `coupling.statements` say what is known: `within_world` is
  "verified" only where the scenario's closed-form oracle ran on every exported
  world and passed - never by replay. That oracle is checked world by world: it
  shows within-world correctness, not that two worlds hold the same subjects,
  so the other three statements say "not compared", "not verified" and "not
  stated". There is no aggregate status (description format 3;
  `dataset.read_coupling` reads formats 2 and 3 and refuses any other). The truth is the scenario's `truth(state)`, else each patient's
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
- **Branching and interventions** use decision indices across the entire original trajectory,
  including continuations. Interventions continue a scripted policy (not a model agent yet);
  their effects are reported descriptively - intervals for them need their own
  validated estimand.

- A comparison page across scenarios is not built yet (the old one was
  for Illness X only and is removed); until then: Gleitzeit's UI and
  `diff_runs`.
- Scenarios are code. `checks.py` catches mistakes; it is no sandbox for
  scenario files from unknown authors. A declarative model's expressions are
  restricted (parsed and interpreted, never `eval`), but the module that
  compiles it, its hooks and its policies are still Python - so a declarative
  scenario from an unknown author is no sandbox either.
