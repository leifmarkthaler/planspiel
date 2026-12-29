"""
Scenarios - each a module with the functions the kernel calls (see
docs/tutorial-scenarios.md):

    initial_state(seed, **world) -> state      the world at its first decision moment
    validate(state, pid, action) -> (applied, problem)
    apply(state, {pid: action})                the valid actions of one moment
    handle(state, event) -> pid | None         one event; a patient who must decide now
    observe(state, pid) -> observation         what that patient's agent sees (no hidden state)
    observations(state) -> {pid: observation}
    finished(state) -> bool
    outcome(state, subject) -> dict            the outcome of one subject (a patient by default)

plus SCENARIO (its parameters, with a version), POLICIES (scripted agents:
observation -> action) and, for model agents, prompt(observation) -> str.

Optional, for a world that hears from outside (a parent on the phone, simulated
by a model in Gleitzeit - core.step's `inputs`):

    receive(state, pid, input) -> problem | None   takes in what came from outside before the
                                               decision (a transcript), into the state
    informant(state, pid) -> view              what the informant knows (more than the agent
                                               observes, less than the hidden state) - only
                                               for the informant's simulator, never the agent

Optional, the form of an action (actions.py) - checked before validate():

    ACTIONS                                    {role: {field: spec}} - enum, enum_from, type/min/max, when
    choices(state, key, name) -> [values]      for enum_from (e.g. the region's hospitals)

Optional, for worlds whose units are not (only) patients:

    subjects(state) -> [id]                    what outcomes are reported for (default: the patients)
    finished(state) -> bool | str              a string: the world's own end reason
                                               (True: "all patients discharged")

For batch experiments (experiment.py) - the runner knows no clinic, only these:

    WORLD                                      its world axes: {name: {type, default, short, doc, min?, max?}} -
                                               initial_state's keyword arguments an experiment varies
    METRICS                                    each field of outcome(): {kind, unit, better, safety, doc}
                                               kind: time | grade | count | flag | category | truth | label
                                               better: "lower" | "higher" | None; safety: a harm measure
    invariants(final) -> [problem]             optional: what must hold in every finished world
    invariants_always(state) -> [problem]      optional: what must hold in every state the world passes
                                               (checked at the start and after every decision)
    redundant(world) -> bool                   optional: a combination that repeats another (left out)
    SOURCE_MODULES = ["mylab.helpers", ...]    optional: helper modules an external scenario imports -
                                               part of its source identity (identity.scenario_identity)
    truth(state) -> {subject: {variable: value}} optional: the hidden truth a dataset exports
                                               (planspiel.dataset; default: each patient's `hidden`)
    oracle(final, agent, world) -> [problem]   optional: the world against a closed-form model of
                                               the scenario (experiment check E7) - causal_reference
    timeline(state, pid) -> [item]             optional: what happened to a patient, for pages and images

    load("illness_x")                          a scenario of this package
    load("mylab.scenarios.queue")              any importable module
    load("treatment")                          a top-level module (treatment.py on the path)
"""
import importlib
import math
import json
from types import ModuleType
from typing import Any, Callable, Dict, List, Optional

from ..core import who

DEFAULT = "illness_x"
# The one scenario of the runs made before scenarios were selectable: a record without a scenario field.
EARLIEST = "illness_x"
REQUIRED = ("initial_state", "validate", "apply", "handle", "observe", "observations", "finished", "outcome",
            "SCENARIO")


CARRIED_PREFIX = "planspiel_model_"         # the module name of a carried model: + its digest's first 16 hex
# what a carried model may be - it is compiled and run on a worker from a task's input, so its size is
# bounded before anything is built (expressions have their own bounds - model.expr; a world at most 999
# subjects - the compiler; a task its timeout - Gleitzeit)
CARRIED_LIMITS = {
    "spec_bytes": 1_000_000,         # the canonical JSON
    "parts": 500,                    # nodes + outcomes + interventions + policies
    "horizon_min": 10 * 365 * 1440,  # ten years of minutes
    "periodic_per_subject": 100_000, # opportunities of every() triggers over the horizon, per subject
}


def carried_problems(spec: Dict) -> List[str]:
    """Why a spec exceeds what a carried model may be (CARRIED_LIMITS) - checked before it is built."""
    from .. import core
    out = []
    size = len(core.canonical(spec))
    if size > CARRIED_LIMITS["spec_bytes"]:
        out.append(f"{size} bytes of canonical JSON - at most {CARRIED_LIMITS['spec_bytes']}")
    parts = sum(len(spec.get(k) or {}) for k in ("nodes", "outcomes", "interventions", "policies"))
    if parts > CARRIED_LIMITS["parts"]:
        out.append(f"{parts} nodes, outcomes, interventions and policies - at most {CARRIED_LIMITS['parts']}")
    horizon = spec.get("horizon_min")
    if not isinstance(horizon, int) or horizon > CARRIED_LIMITS["horizon_min"]:
        out.append(f"horizon {horizon!r} minutes - at most {CARRIED_LIMITS['horizon_min']}")
        return out
    periodic = 0
    for n in (spec.get("nodes") or {}).values():
        for t in n.get("on") or []:
            if isinstance(t, dict) and isinstance(t.get("every"), int) and t["every"] > 0:
                end = horizon if t.get("until") is None else min(horizon, t["until"])
                periodic += max(0, (end - int(t.get("origin") or 0)) // t["every"] + 1)
    if periodic > CARRIED_LIMITS["periodic_per_subject"]:
        out.append(f"{periodic} periodic opportunities per subject - at most {CARRIED_LIMITS['periodic_per_subject']}")
    return out


def carried(spec: Dict) -> ModuleType:
    """A declarative model carried as data - its canonical spec (model schema 2) - compiled in memory:
    rebuilt through the model's constructors (Model.from_spec: every check again, the digest must be
    reproduced), never imported from a file. No code travels: a model with hooks is refused (a hook is
    Python); its scripted policies are the ones it declares (Model.policy). One module per digest and
    process (sys.modules[planspiel_model_<digest>])."""
    import sys
    import types
    from .. import core
    from ..model import Model, ModelError, compile_into
    if not isinstance(spec, dict):
        raise TypeError("a carried model is its canonical spec (a dict)")
    if spec.get("hooks"):
        raise ModelError(f"carried model {spec.get('name')}: hooks {sorted(spec['hooks'])} are code - a carried "
                         "model has none")
    too_big = carried_problems(spec)
    if too_big:
        raise ModelError(f"carried model {spec.get('name')}: " + "; ".join(too_big))
    digest = core.digest(spec)
    name = CARRIED_PREFIX + digest.split(":", 1)[1][:16]
    module = sys.modules.get(name)
    if module is not None and getattr(module, "MODEL_DIGEST", None) == digest:
        return module
    model = Model.from_spec(spec)
    module = types.ModuleType(name)
    module.__dict__["CARRIED"] = True
    sys.modules[name] = module
    try:
        compile_into(module.__dict__, model)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return module


def model_file(reference: str) -> Dict:
    """The canonical spec a 'model:<path>' reference names (a JSON file written from Model.spec())."""
    path = reference[len("model:"):]
    with open(path) as f:
        return json.load(f)


def load(name=DEFAULT) -> ModuleType:
    """A packaged scenario by its name, else any importable module
    (`mylab.scenarios.queue`, or a top-level `treatment` - a file treatment.py on the path); or a carried
    declarative model: its canonical spec as a dict (how Gleitzeit tasks receive
    it), or 'model:<path>' to a JSON file of it (submitting side) - see carried()."""
    if isinstance(name, dict):
        return carried(name)
    if name.startswith("model:"):
        return carried(model_file(name))
    if "." in name:
        module = importlib.import_module(name)
    else:
        try:
            module = importlib.import_module(f"{__name__}.{name}")
        except ModuleNotFoundError as e:
            if e.name != f"{__name__}.{name}":
                raise                               # the scenario exists, an import inside it failed
            module = importlib.import_module(name)
    missing = [f for f in REQUIRED if not hasattr(module, f)]
    if missing:
        raise TypeError(f"scenario {name} lacks {', '.join(missing)}")
    return module


KINDS = ("time", "grade", "count", "flag", "category", "truth", "label")
TYPES = {"int": int, "float": (int, float), "str": str, "bool": bool}


def contract(engine: ModuleType) -> List[str]:
    """What keeps a scenario out of batch experiments - [] when nothing does."""
    problems = []
    world = getattr(engine, "WORLD", None)
    if not isinstance(world, dict) or not world:
        problems.append("no WORLD (its world axes)")
    else:
        for name, spec in world.items():
            if name == "seed":
                problems.append("WORLD axis 'seed' - the seed is every experiment's own axis")
            if spec.get("type") not in TYPES:
                problems.append(f"WORLD axis {name}: type {spec.get('type')!r} - one of {sorted(TYPES)}")
            elif not isinstance(spec.get("default"), TYPES[spec["type"]]):
                problems.append(f"WORLD axis {name}: default {spec.get('default')!r} is not {spec['type']}")
            else:
                lo, hi = spec.get("min"), spec.get("max")
                if any(b is not None and (isinstance(b, bool) or not isinstance(b, (int, float))) for b in (lo, hi)):
                    problems.append(f"WORLD axis {name}: min / max must be numbers")
                elif (lo is not None and spec["default"] < lo) or (hi is not None and spec["default"] > hi):
                    problems.append(f"WORLD axis {name}: default {spec['default']!r} outside [{lo}, {hi}]")
        shorts = [spec.get("short", name) for name, spec in world.items()]
        if len(set(shorts)) != len(shorts):
            problems.append("WORLD: two axes share a short name (world ids would collide)")
    from ..actions import problems as action_problems
    problems += action_problems(engine)
    metrics = getattr(engine, "METRICS", None)
    if not isinstance(metrics, dict) or not metrics:
        problems.append("no METRICS (the meaning of outcome()'s fields)")
    else:
        problems += metric_problems(metrics)
    return problems


def booking_problems(resource: Dict, slot_min: int, what: str = "scanner") -> List[str]:
    """A pool of fixed slots checked (resources.problems)."""
    from ..resources import problems
    return problems(resource, slot_min, what)


def roles(engine: ModuleType) -> Dict[str, Dict]:
    """The scenario's roles - ROLES, or the one role of a scenario without:
    the patient deciding about itself. {role: {doc, decides (default True)}}."""
    return getattr(engine, "ROLES", None) or {"patient": {"doc": "the patient's own decider"}}


def deciding(engine: ModuleType) -> List[str]:
    """The roles that decide (an informant answers, it does not decide); none for a
    scenario that declares DECIDES = False - its worlds evolve without decisions."""
    if getattr(engine, "DECIDES", True) is False:
        return []
    return [r for r, spec in roles(engine).items() if spec.get("decides", True)]


def _all_policies(engine: ModuleType) -> Dict:
    if hasattr(engine, "POLICIES"):
        return engine.POLICIES
    return importlib.import_module(engine.__name__ + "_policies").POLICIES


def policies(engine: ModuleType, role: Optional[str] = None) -> Dict[str, Callable[[Dict], Dict]]:
    """The scripted agents of a role: with ROLES, POLICIES is {role: {name:
    policy}}; without, {name: policy} for the one role."""
    known = _all_policies(engine)
    if not hasattr(engine, "ROLES"):
        return known
    role = role or deciding(engine)[0]
    return known.get(role, {})


def display_label(module) -> Optional[str]:
    """A packaged scenario's display label (its DISPLAY - what a reader is shown, outside the state and the records)
    for its full module name `planspiel.scenarios.<name>`, as an experiment records it; None for any other name. Only
    a module of this package is ever imported here - a user's module (custom.triage_desk) never is: it keeps the name
    its own records give it."""
    import importlib
    import importlib.util
    prefix = __name__ + "."
    if not isinstance(module, str) or not module.startswith(prefix) or not module[len(prefix):].isidentifier():
        return None
    try:
        if importlib.util.find_spec(module) is None:
            return None
        label = (getattr(importlib.import_module(module), "DISPLAY", None) or {}).get("label")
    except Exception:                          # noqa: BLE001 - unavailable here: no label, the recorded name stands
        return None
    return label if isinstance(label, str) and label else None


class OutcomeDomainError(ValueError):
    """An outcome outside the domain of its declared kind: an error of the analysis, never a result."""


def _number(value: Any) -> bool:
    """An int or a float - never a bool, which is a flag."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _not_finite(value: Any) -> bool:
    return isinstance(value, float) and not math.isfinite(value)


def outcome_problem(kind: str, value: Any, metric: Optional[Dict] = None) -> Optional[str]:
    """Why `value` is not an outcome of the declared `kind`, or None. Missing (None) is always allowed.
        flag    0 or 1 - as a bool, an int or a float
        count   a whole number, not negative; zero is an observed value
        time    a number, not negative; None means the event was not reached, which is an observed
                non-occurrence and no error
        grade   a number, within the `min` and `max` its metric declares (`metric`), where it declares them
    A bool is a flag only. Truth, category and label metrics are not compared and have no rule. A count, a time
    or a grade that is not finite (NaN, +inf, -inf) is outside its kind: an analysis error in every reader, never
    read as missing, as zero or as "not reached"."""
    if value is None:
        return None
    if kind == "flag":
        if isinstance(value, bool) or (isinstance(value, (int, float)) and value in (0, 1)):
            return None
        return f"a flag is 0, 1 or missing, not {value!r}"
    if kind in ("count", "time", "grade") and _not_finite(value):
        return f"a non-finite outcome value {value!r}: a {kind} is a finite number"
    if kind == "count":
        if _number(value) and not _not_finite(value) and value >= 0 and float(value).is_integer():
            return None
        return f"a count is a whole number, not negative, or missing, not {value!r}"
    if kind == "time":
        if _number(value) and value >= 0:
            return None
        return f"a time is a number, not negative, or None (not reached), not {value!r}"
    if kind == "grade":
        if not _number(value):
            return f"a grade is a number, or missing, not {value!r}"
        low, high = (metric or {}).get("min"), (metric or {}).get("max")
        if (low is not None and value < low) or (high is not None and value > high):
            if low is not None and high is not None:
                return f"a grade of this metric lies in [{low}, {high}], not {value!r}"
            return (f"a grade of this metric is at least {low}, not {value!r}" if low is not None else
                    f"a grade of this metric is at most {high}, not {value!r}")
    return None


def metric_problems(metrics: Dict) -> List[str]:
    """What is wrong with a scenario's METRICS: a kind that is none of KINDS, a direction that is not lower,
    higher or None, and a declared range (`min`, `max`) that is not numbers in order or not on a grade."""
    problems = []
    for name, m in metrics.items():
        if m.get("kind") not in KINDS:
            problems.append(f"METRICS {name}: kind {m.get('kind')!r} - one of {list(KINDS)}")
        if m.get("better") not in ("lower", "higher", None):
            problems.append(f"METRICS {name}: better {m.get('better')!r} - lower, higher or None")
        low, high = m.get("min"), m.get("max")
        if low is None and high is None:
            continue
        if m.get("kind") != "grade":
            problems.append(f"METRICS {name}: min / max are for a grade, not a {m.get('kind')}")
        elif any(b is not None and not _number(b) for b in (low, high)):
            problems.append(f"METRICS {name}: min / max must be numbers")
        elif low is not None and high is not None and low > high:
            problems.append(f"METRICS {name}: min {low} above max {high}")
    return problems


def checked_outcome(engine: ModuleType, state: Dict, subject: str, where: str = "") -> Dict:
    """The scenario's outcome of one subject, every value within the domain of its metric's kind - or
    OutcomeDomainError naming the metric, the subject and the value. Every statistic reads outcomes through
    this, whatever its estimand."""
    out = engine.outcome(state, subject)
    for metric, m in engine.METRICS.items():
        problem = outcome_problem(m.get("kind"), out.get(metric), m)
        if problem:
            raise OutcomeDomainError(f"metric {metric}: subject {subject}{where}: {problem}")
    return out


def subjects(engine: ModuleType, state: Dict) -> List[str]:
    """What outcomes are reported for - the scenario's subjects(state) (a
    dispatch shift: its calls), else the patients. Sorted."""
    if hasattr(engine, "subjects"):
        return sorted(engine.subjects(state))
    return sorted(state.get("patients", {}))


def hidden(engine: ModuleType, state: Dict, key: str) -> Dict:
    """The hidden truth a decision is about - the scenario's hidden_of(state,
    key), else the hidden values of the key's subject patient ({} if none)."""
    if hasattr(engine, "hidden_of"):
        return engine.hidden_of(state, key)
    subject = who(key, engine)["subject"]
    patient = state["patients"].get(subject) if subject else None
    return dict((patient or {}).get("hidden") or {})


def pending_items(engine: ModuleType, observations: Dict[str, Dict], state: Optional[Dict] = None) -> List[Dict]:
    """What an agent's task gets in Gleitzeit: who decides (the decision key,
    its role), that decider's observation and - with ACTIONS - the answer's
    JSON schema and format; nothing else."""
    from ..actions import answer_format, json_schema
    out = []
    for k, o in observations.items():
        item = {"actor": k, "role": who(k, engine)["role"], "observation": o}
        if state is not None and getattr(engine, "ACTIONS", None):
            item["answer"] = {"schema": json_schema(engine, state, k), "format": answer_format(engine, state, k)}
        out.append(item)
    return out


def cast(engine: ModuleType, agent) -> Dict[str, str]:
    """Who plays every deciding role: an agent spec ("scan_now", "ollama:<model>",
    "A>B@k") for a scenario with one deciding role, or {role: spec} covering
    them all."""
    need = deciding(engine)
    if isinstance(agent, str):
        if len(need) != 1:
            raise ValueError(f"name an agent per role - {need} decide")
        from ..selectors import cast_problems
        problems = cast_problems({need[0]: agent}, scripted_names(engine))
        if problems:
            raise ValueError("; ".join(problems))
        return {need[0]: agent}
    missing = [r for r in need if r not in agent]
    extra = [r for r in agent if r not in need]
    if missing or extra:
        raise ValueError(f"the cast must name an agent for each deciding role {need}"
                         + (f" - missing {missing}" if missing else "") + (f" - not roles: {extra}" if extra else ""))
    from ..selectors import cast_problems
    problems = cast_problems(agent, scripted_names(engine))
    if problems:
        raise ValueError("; ".join(problems))
    return dict(agent)


def intervention(spec: str) -> Optional[Dict]:
    """An action-level intervention spec, or None:

        A!k={"treat": true}             A decides at moments 1..k and after k+1; at moment k+1 every
                                        decider due gets the given action (do(A_k+1 = a))
        A!k|<decider>={"treat": true}   ... only that decider (its decision key); the others: A
        A!k|<d1>|<d2>={"treat": true}   ... exactly these deciders (a bound key set: whoever else is due at
                                        k+1 decides by A - never a substitute)

    The policy A continues afterwards - unlike the switch A>B@k. {"base", "k", "decider", "deciders", "action"}
    ("decider": the first named key, or None; "deciders": every named key). A named key's '%', '|' and '='
    are written %25, %7C and %3D (encode_key) and read back exactly - decision keys are opaque."""
    if "!" not in spec or spec.startswith(FORCED):
        return None
    base, rest = spec.split("!", 1)
    head, eq, action = rest.partition("=")
    at, *named = head.split("|")
    named = [decode_key(d) for d in named]
    if not eq or not at.isdigit() or int(at) < 0 or any(not d for d in named):
        raise ValueError(f"agent {spec!r}: an intervention is A!k=<action as JSON> or A!k|<decider>=<action>")
    try:
        parsed = json.loads(action)
    except json.JSONDecodeError as e:
        raise ValueError(f"agent {spec!r}: the action is not JSON ({e.msg})") from None
    if not isinstance(parsed, dict):
        raise ValueError(f"agent {spec!r}: the action is a JSON object")
    return {"base": base, "k": int(at), "decider": named[0] if named else None, "deciders": named, "action": parsed}


FORCED = "do:"                   # an agent that answers with a given action (an intervention's moment)

_KEY_CODES = (("%", "%25"), ("|", "%7C"), ("=", "%3D"))


def encode_key(key: str) -> str:
    """A decision key as an intervention spec names it: its '%', '|' and '=' escaped - an exact round trip."""
    for raw, code in _KEY_CODES:
        key = key.replace(raw, code)
    return key


def decode_key(text: str) -> str:
    """The decision key encode_key wrote."""
    out, i = [], 0
    codes = {code: raw for raw, code in _KEY_CODES}
    while i < len(text):
        if text.startswith(tuple(codes), i):
            code = text[i:i + 3]
            out.append(codes[code])
            i += 3
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def effective(spec: str, decision: int, actor: Optional[str] = None) -> str:
    """The agent that decides at decision moment `decision` (for the decider
    `actor`): the spec itself, or - a switching spec "A>B@k" - A for moments
    1..k, B from k+1 on (a branch after k), or - an intervention "A!k=<action>"
    - A everywhere but at moment k+1, where the decider gets "do:<action>"."""
    if spec.startswith(FORCED):
        return spec
    iv = intervention(spec)
    if iv is not None:
        if decision == iv["k"] + 1 and (not iv["deciders"] or actor is None or actor in iv["deciders"]):
            return FORCED + json.dumps(iv["action"], sort_keys=True)
        return iv["base"]
    if ">" not in spec:
        return spec
    first, rest = spec.split(">", 1)
    then, at = rest.rsplit("@", 1)
    return first if decision <= int(at) else then


def scripted_names(engine: ModuleType) -> Dict[str, set]:
    """The scripted policy names each deciding role declares: {role: names} - a name belongs to its role only."""
    return {role: set(policies(engine, role)) for role in deciding(engine)}


def switch_problem(spec: str, scripted=()) -> Optional[str]:
    """Why a switching or intervention spec cannot run in one world, or None (a plain spec: None - its
    identity is judged by selectors.run_problem). A switching spec "A>B@k" may switch between two scripted
    policies, or keep one model; a switch between a scripted and a model agent, or between two models, is not
    supported yet (one map per moment decides with one kind of agent). Model agents are recognised by
    Gleitzeit's selector identity (selectors), whatever their backend."""
    if spec.startswith(FORCED) or ("!" not in spec and ">" not in spec):
        return None
    from ..selectors import AgentRefused, classify
    try:
        classify(spec, scripted)
    except AgentRefused as e:
        return str(e)
    return None


def resolve(engine: ModuleType, spec: str, decision: int, role: Optional[str] = None,
            actor: Optional[str] = None) -> Callable[[Dict], Dict]:
    """A scripted policy by name - or by a switching or intervention spec (see
    effective); at an intervention's moment, the given action."""
    known = policies(engine, role)
    spec = effective(spec, decision, actor)
    if spec.startswith(FORCED):
        action = json.loads(spec[len(FORCED):])
        return lambda observation: dict(action)
    if spec not in known:
        raise KeyError(f"no policy {spec!r} - scripted: {sorted(known)}")
    return known[spec]
