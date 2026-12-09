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
    outcome(state, pid) -> dict

plus SCENARIO (its parameters, with a version), POLICIES (scripted agents:
observation -> action) and, for model agents, prompt(observation) -> str.

Optional, for a world that hears from outside (a parent on the phone, simulated
by a model in Gleitzeit - core.step's `inputs`):

    receive(state, pid, input) -> problem | None   takes in what came from outside before the
                                               decision (a transcript), into the state
    informant(state, pid) -> view              what the informant knows (more than the agent
                                               observes, less than the hidden state) - only
                                               for the informant's simulator, never the agent

For batch experiments (experiment.py) - the runner knows no clinic, only these:

    WORLD                                      its world axes: {name: {type, default, short, doc}} -
                                               initial_state's keyword arguments an experiment varies
    METRICS                                    each field of outcome(): {kind, unit, better, safety, doc}
                                               kind: time | grade | count | flag | category | truth | label
                                               better: "lower" | "higher" | None; safety: a harm measure
    invariants(final) -> [problem]             optional: what must hold in every finished world
    redundant(world) -> bool                   optional: a combination that repeats another (left out)
    timeline(state, pid) -> [item]             optional: what happened to a patient, for pages and images

    load("spondylodiscitis")                   a scenario of this package
    load("mylab.scenarios.sepsis")             any importable module
"""
import importlib
from types import ModuleType
from typing import Callable, Dict, List

DEFAULT = "spondylodiscitis"
REQUIRED = ("initial_state", "validate", "apply", "handle", "observe", "observations", "finished", "outcome",
            "SCENARIO")


def load(name: str = DEFAULT) -> ModuleType:
    module = importlib.import_module(name if "." in name else f"{__name__}.{name}")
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
        shorts = [spec.get("short", name) for name, spec in world.items()]
        if len(set(shorts)) != len(shorts):
            problems.append("WORLD: two axes share a short name (world ids would collide)")
    metrics = getattr(engine, "METRICS", None)
    if not isinstance(metrics, dict) or not metrics:
        problems.append("no METRICS (the meaning of outcome()'s fields)")
    else:
        for name, m in metrics.items():
            if m.get("kind") not in KINDS:
                problems.append(f"METRICS {name}: kind {m.get('kind')!r} - one of {list(KINDS)}")
            if m.get("better") not in ("lower", "higher", None):
                problems.append(f"METRICS {name}: better {m.get('better')!r} - lower, higher or None")
    return problems


def booking_problems(resource: Dict, slot_min: int, what: str = "scanner") -> List[str]:
    """A slotted resource ({next_free: [per unit], bookings: [{unit, start}]}):
    never two bookings of a unit within a slot, never more at once than units."""
    from collections import Counter
    out = []
    units = len(resource["next_free"])
    for unit in range(units):
        starts = sorted(b["start"] for b in resource["bookings"] if b["unit"] == unit)
        if any(b - a < slot_min for a, b in zip(starts, starts[1:])):
            out.append(f"{what} {unit} booked twice within a slot")
    if max(Counter(b["start"] for b in resource["bookings"]).values(), default=0) > units:
        out.append(f"more bookings at one time than {what}s")
    return out


def policies(engine: ModuleType) -> Dict[str, Callable[[Dict], Dict]]:
    """The scenario's scripted agents: its POLICIES, or those of <module>_policies."""
    if hasattr(engine, "POLICIES"):
        return engine.POLICIES
    return importlib.import_module(engine.__name__ + "_policies").POLICIES


def resolve(engine: ModuleType, spec: str, decision: int) -> Callable[[Dict], Dict]:
    """A policy by name - or a switching one, "A>B@k": A for decision moments
    1..k, B from k+1 on (the full-rerun counterpart of a branch after k)."""
    known = policies(engine)
    if ">" in spec:
        first, rest = spec.split(">", 1)
        then, at = rest.rsplit("@", 1)
        return known[first] if decision <= int(at) else known[then]
    if spec not in known:
        raise KeyError(f"no policy {spec!r} - scripted: {sorted(known)}")
    return known[spec]
