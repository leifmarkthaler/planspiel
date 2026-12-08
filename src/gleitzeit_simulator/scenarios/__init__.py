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

    load("spondylodiscitis")                   a scenario of this package
    load("mylab.scenarios.sepsis")             any importable module
"""
import importlib
from types import ModuleType
from typing import Callable, Dict

DEFAULT = "spondylodiscitis"
REQUIRED = ("initial_state", "validate", "apply", "handle", "observe", "observations", "finished", "outcome",
            "SCENARIO")


def load(name: str = DEFAULT) -> ModuleType:
    module = importlib.import_module(name if "." in name else f"{__name__}.{name}")
    missing = [f for f in REQUIRED if not hasattr(module, f)]
    if missing:
        raise TypeError(f"scenario {name} lacks {', '.join(missing)}")
    return module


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
