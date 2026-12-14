# Two ways to write a scenario

A Planspiel scenario is a module with the scenario contract - `initial_state`,
`handle`, `apply`, `observe`, `outcome` and their declarations. You can write
it in two ways:

- **Declarative** (`planspiel.model`): describe the world as a model - what
  is drawn at the start, what changes and when, what is measured, what may
  be decided, what is reported - and compile it into the contract.
- **Procedural**: write the contract's functions yourself in Python.

There is one engine. A compiled model schedules events, draws keyed random
numbers and returns deciders exactly as a hand-written module does, so every
check, experiment, branch, replay and dataset export works the same for both.
The examples below show each world both ways - **the declarative version
first, the procedural one below it** (click to open). Both versions of each
example are taken from this page by a test
([`tests/test_scenarios_page.py`](../tests/test_scenarios_page.py)) and run
side by side: they produce the same worlds (outcomes, decision times, actions -
and for the second example the same observations, byte for byte), and each
passes every scenario check.

**The examples are synthetic.** Their numbers - risks, CRP rise, sepsis
threshold, treatment effect - are invented to show how a scenario is written;
they are not calibrated models and say nothing about real patients.

| | Declarative | Procedural |
|---|---|---|
| You write | nodes, triggers, expressions | the event handling in Python |
| Event order, random keys, effective times | given by the compiler | your responsibility |
| Information rules | checked before compiling | checked by `planspiel.checks` afterwards |
| Arbitrary logic | through a `hook` | anywhere |
| Shared resources (`planspiel.resources`) | through a `hook` | directly |
| Good for | models whose structure should be read and reviewed | worlds with complex logistics or custom rules |

## Example 1 - a treatment decision

Each patient arrives an hour after the previous one with a risk group that the
agent sees, is treated or not, and has an adverse outcome or not 30 minutes
later. Treatment halves the risk. The true risk difference between treating
everyone and no one is -0.15 - the packaged `declarative_reference` is this
model, checked against its closed form.

```python
# binary.py - declarative
from planspiel.model import Model, compile_into, fire, set_

M = Model("binary", version="0.1.0", horizon_min=24 * 60, subjects=10, arrival="(index - 1) * 60",
          params={"p_high": 0.5, "risk_low": 0.20, "risk_high": 0.40, "treated_factor": 0.5})
M.baseline("high_risk", "bernoulli(p_high)", observed=True)
M.state("treated", init="False")
M.state("adverse", init="False",
        update="uniform(0, 1) < (risk_high if high_risk else risk_low) * (treated_factor if treated else 1)",
        on=["outcome"])
M.event("outcome", terminal=True)
M.action("decide", role="patient", fields={"treat": {"type": "bool"}}, on=["start"],
         effects=[set_("treated", "treat"), fire("outcome", delay=30)])
M.outcome("adverse", "adverse", kind="flag", better="lower", safety=True)

compile_into(globals(), M, policies={"patient": {
    "treat_none": lambda o: {"treat": False},
    "treat_all": lambda o: {"treat": True},
    "treat_high": lambda o: {"treat": bool(o["known"]["high_risk"])}}})
```

<details>
<summary><b>Procedural version / plain Python</b> (74 lines against 19)</summary>

```python
# binary.py - procedural
import sys

from planspiel import core

SCENARIO = {"version": "0.1.0", "horizon_min": 24 * 60,
            "params": {"p_high": 0.5, "risk_low": 0.20, "risk_high": 0.40, "treated_factor": 0.5}}
ROLES = {"patient": {"doc": "the patient"}}
ACTIONS = {"patient": {"treat": {"type": "bool", "optional": True, "doc": "treat"}}}
WORLD = {"patients": {"type": "int", "default": 10, "min": 1, "max": 999, "short": "p", "doc": "subjects"}}
METRICS = {"adverse": {"kind": "flag", "better": "lower", "safety": True, "doc": "adverse"}}
HIDDEN_KEYS = ("treated", "adverse", "outcome")


def u(state, mechanism, pid, opportunity, at):
    return core.keyed(state, f"model:{mechanism}", [pid, mechanism, opportunity, 0], at=at)


def initial_state(seed, patients=10):
    s = core.new_state(seed, SCENARIO, SCENARIO["horizon_min"])
    for i in range(1, patients + 1):
        pid = f"p{i:02d}"
        s["patients"][pid] = {"id": pid, "hidden": {}, "seen": {}, "treat": None, "done": False}
        core.schedule(s, (i - 1) * 60, "arrive", 0, subject=pid)
    return core.first_moment(s, sys.modules[__name__])


def handle(s, e):
    p, prm, now = s["patients"][e["subject"]], s["scenario"]["params"], s["clock"]
    if e["kind"] == "arrive":
        p["seen"]["high_risk"] = u(s, "high_risk", p["id"], "baseline", now) < prm["p_high"]
        p["hidden"].update(treated=False, adverse=False)
        return f"patient:patient/{p['id']}"
    risk = (prm["risk_high"] if p["seen"]["high_risk"] else prm["risk_low"]) * \
        (prm["treated_factor"] if p["hidden"]["treated"] else 1)
    p["hidden"]["adverse"] = u(s, "adverse", p["id"], [now, 0], now) < risk     # the outcome, 30 min later
    p["done"] = True
    return None


def validate(s, key, action):
    return action, None


def apply(s, actions):
    for key in sorted(actions):
        p = s["patients"][core.who(key)["subject"]]
        p["treat"] = (actions[key] or {}).get("treat")
        if p["treat"] is not None:
            p["hidden"]["treated"] = p["treat"]
            core.schedule(s, s["clock"] + 30, "outcome", 2, subject=p["id"])


def observe(s, key):
    p = s["patients"][core.who(key)["subject"]]
    return {"known": dict(p["seen"])}


def observations(s):
    return {k: observe(s, k) for k in s["pending"]}


def finished(s):
    return all(p["done"] for p in s["patients"].values())


def outcome(s, pid):
    return {"adverse": s["patients"][pid]["hidden"]["adverse"]}


POLICIES = {"patient": {
    "treat_none": lambda o: {"treat": False},
    "treat_all": lambda o: {"treat": True},
    "treat_high": lambda o: {"treat": bool(o["known"]["high_risk"])}}}
```

</details>

What the compiler did in the declarative version: the outcome's disturbance
`uniform(0, 1)` is keyed by patient, mechanism and the minute it is drawn, so
the same patient has the same disturbance under every policy - treating them
can only prevent the outcome, never cause it. In the procedural version that
is the call `u(s, "adverse", p["id"], [now, 0], now)`, written by hand.

## Example 2 - infection, a lab test, sepsis

A longitudinal world. Some patients are infected; inflammation (CRP) rises
every six hours while they are, and they develop sepsis when it passes 150. A
CRP test is taken every twelve hours and its result comes an hour later. At
each result the physician may start antibiotics - asked again at every result
until they do; the infection clears 12 hours after treatment, the patient is
cured two days later, and everyone leaves by day 3.

```python
# infection.py - declarative
from planspiel.model import Model, compile_into, every, fire, set_

M = Model("infection", version="0.1.0", horizon_min=7 * 1440, subjects=10, arrival="(index - 1) * 60",
          params={"p_inf": 0.3, "growth": 20})
M.baseline("age", "uniform(1, 16)", observed=True)
M.state("infected", init="bernoulli(p_inf)")
M.state("crp", init="5", update="max(0, crp + (growth if infected else -5) + normal(0, 2))", on=[every(360)])
M.measure("crp_lab", of="crp + normal(0, 3)", on=[every(720)], delay=60)
M.event("sepsis", when="crp > 150", terminal=True)
M.event("cured", terminal=True)
M.event("discharged", at="3 * 1440", terminal=True)
M.action("treat", role="physician", fields={"antibiotics": {"type": "bool"}}, on=["released:crp_lab"],
         available="not antibiotics",                    # asked at each result until treated
         effects=[set_("infected", "False", delay=720, when="antibiotics"),
                  fire("cured", delay=2880, when="antibiotics")])
M.reveals("infected", "measurements.crp_lab.value", "the lab measures the inflammation an infection causes")
for field in ("minute", "since_start", "measurements.crp_lab.collected", "measurements.crp_lab.released"):
    M.reveals("infected", field, "late in a stay only survivors are still observed")
M.outcome("sepsis", "occurred('sepsis')", kind="flag", better="lower", safety=True)
M.outcome("treated", "antibiotics == True", kind="flag", better="lower")

compile_into(globals(), M, policies={"physician": {
    "never": lambda o: {"antibiotics": False},
    "always": lambda o: {"antibiotics": True},
    "threshold": lambda o: {"antibiotics": o["measurements"]["crp_lab"]["value"] > 40}}})
```

<details>
<summary><b>Procedural version / plain Python</b> (134 lines against 26)</summary>

```python
# infection.py - procedural
import math
import sys

from planspiel import core

SCENARIO = {"version": "0.1.0", "params": {"p_inf": 0.3, "growth": 20}, "horizon_min": 7 * 1440}
ROLES = {"physician": {"doc": "the physician"}}
ACTIONS = {"physician": {"antibiotics": {"type": "bool", "optional": True, "doc": "treat"}}}
WORLD = {"patients": {"type": "int", "default": 10, "min": 1, "max": 999, "short": "p", "doc": "subjects"}}
METRICS = {"sepsis": {"kind": "flag", "better": "lower", "safety": True, "doc": "sepsis"},
           "treated": {"kind": "flag", "better": "lower", "doc": "treated"}}
HIDDEN_KEYS = ("infected", "crp", "sepsis", "cured", "discharged")
LATE = "late in a stay only survivors are still observed"
REVEALING = {"physician": {"infected": {
    "measurements.crp_lab.value": "the lab measures the inflammation an infection causes",
    "minute": LATE, "since_start": LATE, "measurements.crp_lab.collected": LATE,
    "measurements.crp_lab.released": LATE}}}
# same-minute order, as the compiler's: updates and effects, events, collections, releases,
# conditions, decisions
UPDATE, EVENT, COLLECT, RELEASE, CONDITION, DECIDE = 1, 2, 3, 4, 5, 6


def u(state, mechanism, pid, opportunity, slot, at):
    """The compiler's key scheme: one uniform per (subject, mechanism, opportunity, slot)."""
    return core.keyed(state, f"model:{mechanism}", [pid, mechanism, opportunity, slot], at=at)


def normal(state, mechanism, pid, opportunity, at, mu, sd):
    u1, u2 = u(state, mechanism, pid, opportunity, 0, at), u(state, mechanism, pid, opportunity, 1, at)
    z = math.sqrt(-2 * math.log(max(u1, 1e-12))) * math.cos(2 * math.pi * u2)     # Box-Muller
    return mu + sd * z


def initial_state(seed, patients=10):
    s = core.new_state(seed, SCENARIO, SCENARIO["horizon_min"])
    for i in range(1, patients + 1):
        pid = f"p{i:02d}"
        s["patients"][pid] = {"id": pid, "start": (i - 1) * 60, "hidden": {}, "seen": {}, "released": {},
                              "antibiotics": None, "due": False, "terminal": None, "sepsis_checked": None}
        core.schedule(s, (i - 1) * 60, "start", 0, subject=pid)
    return core.first_moment(s, sys.modules[__name__])


def handle(s, e):
    p, now, prm = s["patients"][e["subject"]], s["clock"], s["scenario"]["params"]
    if p["terminal"] is not None and (now > p["terminal"] or e["kind"] == "decide"):
        return None                                   # nothing after the end of a stay
    kind = e["kind"]
    if kind == "start":
        p["seen"]["age"] = 1 + 15 * u(s, "age", p["id"], "baseline", 0, now)
        p["hidden"]["infected"] = u(s, "infected", p["id"], "init", 0, now) < prm["p_inf"]
        p["hidden"]["crp"] = 5
        core.schedule(s, p["start"] + 3 * 1440, "end", EVENT, subject=p["id"], why="discharged")
        core.schedule(s, now, "crp", UPDATE, subject=p["id"], g=0)
        core.schedule(s, now, "lab", COLLECT, subject=p["id"], g=0)
    elif kind == "crp":                               # every 6 hours
        h = p["hidden"]
        h["crp"] = max(0, h["crp"] + (prm["growth"] if h["infected"] else -5)
                       + normal(s, "crp", p["id"], e["g"], now, 0, 2))
        if p["sepsis_checked"] != now:                # the threshold, re-checked when crp changes
            p["sepsis_checked"] = now
            core.schedule(s, now, "check", CONDITION, subject=p["id"])
        if now + 360 < s["horizon"]:
            core.schedule(s, now + 360, "crp", UPDATE, subject=p["id"], g=e["g"] + 1)
    elif kind == "check":
        if p["hidden"]["crp"] > 150 and "sepsis" not in p["hidden"]:
            core.schedule(s, now, "end", EVENT, subject=p["id"], why="sepsis")
    elif kind == "lab":                               # every 12 hours, the result an hour later
        value = p["hidden"]["crp"] + normal(s, "crp_lab", p["id"], ["g", e["g"]], now, 0, 3)
        core.schedule(s, now + 60, "result", RELEASE, subject=p["id"], value=value, collected=now)
        if now + 720 < s["horizon"]:
            core.schedule(s, now + 720, "lab", COLLECT, subject=p["id"], g=e["g"] + 1)
    elif kind == "result":
        p["released"]["crp_lab"] = {"value": e["value"], "collected": e["collected"], "released": now}
        core.schedule(s, now, "decide", DECIDE, subject=p["id"])
    elif kind == "decide":
        if not p["antibiotics"]:                      # asked at each result until treated
            p["due"] = True
            return f"physician:physician/{p['id']}"
    elif kind == "cleared":
        p["hidden"]["infected"] = False
    elif kind == "end":
        p["hidden"][e["why"]] = now
        p["terminal"], p["due"] = now, False
    return None


def validate(s, key, action):
    p = s["patients"][core.who(key)["subject"]]
    if action and action.get("antibiotics") is not None and not (p["due"] and not p["antibiotics"]):
        return action, "antibiotics: the action treat is not available now"
    return action, None


def apply(s, actions):
    for key in sorted(actions):
        p = s["patients"][core.who(key)["subject"]]
        p["due"] = False
        choice = (actions[key] or {}).get("antibiotics")
        if choice is None:
            continue
        p["antibiotics"] = choice
        if choice:
            core.schedule(s, s["clock"] + 720, "cleared", UPDATE, subject=p["id"])
            core.schedule(s, s["clock"] + 2880, "end", EVENT, subject=p["id"], why="cured")


def observe(s, key):
    p = s["patients"][core.who(key)["subject"]]
    return {"subject": p["id"], "minute": s["clock"], "since_start": s["clock"] - p["start"],
            "measurements": {k: dict(v) for k, v in p["released"].items()},
            "known": dict(p["seen"]),
            "own_actions": {"treat": {"antibiotics": p["antibiotics"]}} if p["antibiotics"] is not None else {},
            "decide": ["treat"] if p["due"] and not p["antibiotics"] else []}


def observations(s):
    return {k: observe(s, k) for k in s["pending"]}


def finished(s):
    return all(p["terminal"] is not None for p in s["patients"].values())


def outcome(s, pid):
    p = s["patients"][pid]
    return {"sepsis": "sepsis" in p["hidden"], "treated": p["antibiotics"] is True}


POLICIES = {"physician": {
    "never": lambda o: {"antibiotics": False},
    "always": lambda o: {"antibiotics": True},
    "threshold": lambda o: {"antibiotics": o["measurements"]["crp_lab"]["value"] > 40}}}
```

</details>

## What the compiler guarantees

What the declarative versions get without code, and the procedural versions
write by hand:

- **Order within a minute.** Updates and effects, then events, collections,
  releases, conditions and hooks, then decisions - among the operations
  waiting at that minute (a cascade may add more); every event of a minute is
  handled before any decision. In Example 2 the CRP update at minute 720 runs
  before the lab is collected, so the specimen sees the new value; the result
  is the value frozen at collection, not at release. By hand: the priority
  constants.
- **Randomness that stays put.** Every draw is keyed `[subject, mechanism,
  opportunity, slot]` - the CRP noise of update g, the lab noise of collection
  g - never by a counter. Under two policies the same opportunity gets the
  same disturbance, and an extra measurement changes no other draw. Two
  specimens at one minute differ (`[minute, n]`); `opportunity=` (e.g. `via`,
  the trigger that caused it) makes one independent of concurrent orders.
- **When each value takes effect** (`at=`), so temporal integrity verification
  (`--temporal --strict`) passes with nothing undeclared.
- **Asking only while there is a choice.** An action is put to its role only
  while its `available=` holds: `available="not antibiotics"` stops the
  questions once treated, and the observation's `decide` lists what can be
  decided now. `available=` is evaluated from what that role may see - its
  released measurements, observed baselines and events, its own actions -
  never from hidden state: `antibiotics` here is the physician's own last
  choice. An `available=` that reads a hidden node is refused before compiling.
- **What the agent may see.** Hidden states never reach an observation;
  measurements are visible from their release, to the roles in `visible_to`.
  What an observation is meant to reveal is declared with `reveals`, so the
  information check reports it as intended.
- **Identity.** The canonical model's digest is in `SCENARIO`, so in every
  transition record; every Gleitzeit run carries the whole model as an input,
  and a run whose model differs from the module is refused. Declaration order
  is part of the model: nodes, hooks, interventions, outcomes and an action's
  fields are evaluated in the order they were declared, so the canonical model
  records that order (`"order"`, `"model_schema": 2`, since 0.5.4) - two models
  declared in a different order have different digests. A model recorded
  before (no `model_schema`) keeps its recorded digest and binds no order.

## Carried models - a model as data (since 0.5.4)

A declarative model can travel as its canonical spec instead of as an installed module: an
experiment names a JSON file of it (`scenario: model:models/treatment.json`, written from
`Model.spec()`), and every Gleitzeit task receives the spec itself as its scenario and compiles it in
memory (`scenarios.load(spec)`). No file has to be installed on the workers. What a worker compiles
and runs from that input is bounded:

- **No code.** A spec is JSON; it is never imported or executed. Hooks (Python functions) are refused;
  the only policies are declared ones (`Model.policy`), expressions over what their role observes.
- **Every check again.** The model is rebuilt through its constructors (`Model.from_spec`): names,
  triggers, information visibility, same-minute cycles, policies; the rebuilt digest must be the
  spec's; only model schema 2 and this compiler's version, priorities, key scheme and temporal
  semantics. A run's recorded model must equal its scenario (`check_run_model`).
- **Bounded expressions** (above): at most 300 syntax nodes, every intermediate value at most 1e15,
  numbers only, constant parts checked when the model is built.
- **Bounded size** (`scenarios.CARRIED_LIMITS`), checked before anything is built: at most 1,000,000
  bytes of canonical JSON, 500 nodes, outcomes, interventions and policies, a ten-year horizon, and
  100,000 periodic opportunities per subject. A world has at most 999 subjects; a task is bounded by
  its timeout.
- **Identity.** The summary records the model (`scenario_model`) and `scenario_identity` names it by
  its digest (`carried: true`); Studio replays it from the recorded spec - data, not a module.

## Checking and running - the same for both

```
python -m planspiel.checks mylab.infection --seeds 30 --temporal --strict --calibrate
python -m planspiel.experiment my-experiment.yaml --out experiments/out/infection
```

A module outside the package is named by its import path (`mylab.infection`)
and must be importable where Gleitzeit's workers run, as for every scenario.
The tutorial ([tutorial-scenarios.md](tutorial-scenarios.md)) covers the rules
every scenario lives by, the checks, calibration and experiments in detail.

## Reference

| Element | What it is | The agent sees it |
|---|---|---|
| `baseline` | drawn once at the subject's start | if `observed` (and `visible_to` its role) |
| `state` | latent; changes only when a trigger fires (`update`) | never |
| `measure` | collected at a trigger from the state at that moment, released `delay` minutes later | from release, with collection and release times |
| `event` | at a minute (`at`), at a drawn time (`after`), on a condition's rising edge (`when`, `mode`, `refractory`), on a trigger (`on`), or fired by an action's effect | if `observed` |
| `action` | a role's decision at a trigger; `fields` is its form; `available=` when it may be taken; `effects` | its own past actions; `decide` lists what is available now |
| `outcome` | what the METRICS report, on the finished world | never during the run |
| `intervention` | do(node = value) in a window - a WORLD axis `intervention` | - |
| `hook` | procedural code at a trigger (e.g. `planspiel.resources`) | - |
| `reveals` | declares that an observed field is meant to reveal a hidden node (the information check reports it as intended) | - |
| `policy` | a scripted policy in the model's own language: per field of the role's available actions, an expression over what the role observes - released measurements, observed baselines and events, its own earlier fields, `now`, `since_start` - and the parameters (since 0.5.4) at the model's declared values: a world's varied value never reaches a policy (blinded; an experiment varying a parameter a policy reads must say so in `fixed_policy_parameters`) | name, role, fields |

Triggers: `"start"`, an event's name, `"released:<measure>"`,
`"decided:<action>"`, `every(minutes, origin, until)`. Expressions are a
restricted language: numbers, names, arithmetic, comparisons, `a if c else
b`, `min max abs exp log sqrt floor ceil round clip`, the random
`normal lognormal uniform bernoulli exponential`, `occurred when previous
elapsed` of a node, and `via` - the trigger that caused an operation. They are
parsed and interpreted, never passed to `eval`, and bounded (since 0.5.4): at most
300 syntax nodes; every number an evaluation reads or produces - the numbers written
in it, the parameters, every value read by name, intermediate results included - at
most 1e15 in magnitude, finite and real (a power is refused before it is computed when
it would exceed that); arithmetic on numbers and booleans only. The numbers written and
a part made only of constants are checked when the model is built, the parameters when
declared and when a world sets them, the rest when a world reaches it - an `ExprError`,
the same on every machine (all of it since 0.5.4, F8).

A `policy` needs no Python and no model: `M.policy("threshold", "clinician", {"antibiotics": "crp_lab > cutoff"})`.
It sees exactly what its role observes - a hidden node, a random draw or a node function
(`occurred`, `when`, `previous`, `elapsed`) is refused when the model is built - and it is part of the
model and its digest. Declared policies appear in `POLICIES` next to any given in Python (one name,
one policy).

An `intervention` replaces a node's equation - do(infected = False) for a
whole world, a structural intervention compared across worlds with the same
seeds. It is not the replacement of one recorded agent action while the
original policy continues - that is an action-level intervention of an
experiment (`interventions:`, agent spec `A!k=<action>`, since 0.4.1);
branches switch the whole policy from a decision on (`A>B@k`). Procedural
`hook`s run arbitrary Python: the model alone then no longer states every
dependency - their modules (and the policies') join the scenario's source
identity automatically (`SOURCE_MODULES`), but what they compute is theirs
to document. Automatic opportunity numbers (`[minute, n]`) can shift when a
policy adds or removes an order in the same minute; where a counterfactual
depends on it, give the measure an explicit `opportunity=`.

Limits of v1: one actor per role and subject (`role:role/subject`);
scripted policies are Python functions; shared resources only through a
`hook`; conflicting effects of two roles on one node in one minute follow the
order of the decision keys (no declared resolution yet); several action forms
of one role at one moment are merged, not tested.

## Acknowledgements

The declarative interface draws on two R packages for simulating data from
causal models, and extends their declarative approach to event-driven
simulation, interactive agents and reproducible counterfactual experiments.
It is an independent implementation; no code was taken from either package.

- **simcausal** - Sofrygin O, van der Laan MJ, Neugebauer R (2017). simcausal R Package: Conducting
  Transparent and Reproducible Simulation Studies of Causal Effect Estimation with Complex Longitudinal
  Data. *Journal of Statistical Software* 81(2), 1-47.
  [doi:10.18637/jss.v081.i02](https://doi.org/10.18637/jss.v081.i02)
- **simDAG** - Denz R, Timmesfeld N (2026). Simulating Complex Cross-Sectional and Longitudinal Data
  Using the simDAG R Package. *Journal of Statistical Software* 116(2), 1-40.
  [doi:10.18637/jss.v116.i02](https://doi.org/10.18637/jss.v116.i02)
