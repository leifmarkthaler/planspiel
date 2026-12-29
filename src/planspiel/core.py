"""
Planspiel kernel - a discrete-event simulation of a clinical world as pure steps on a plain-JSON state.

    (state', observation, record) = step(state, action)

- The state is plain JSON (dicts, lists, numbers, strings): it can be stored,
  hashed, sent through Gleitzeit (`${previous}`) and restored at any point. No
  generators, no objects, no hidden state between steps.
- `step` is pure: it never changes its input, it reads no clock and no global
  random generator. Same state + same action -> same result, byte for byte.
- Random numbers come from keyed streams: a draw is a hash of (seed, stream
  name, counter), the counters live in the state. Branches that do the same
  thing draw the same numbers (common random numbers); a change in one stream
  does not shift another. A value that belongs to a key rather than a
  sequence (the weather of hour 14) comes from keyed(state, stream, key): a
  hash of (seed, stream, key), no counter - the same in every branch, however
  often or in whatever order it is asked for.
- Time is virtual (minutes since admission). Events wait in a priority queue
  in the state, ordered by (time, priority, sequence number).
- One step = one decision: the agent's action is applied, then every event is
  processed until the next moment someone has to decide (a result is released,
  a reassessment is due) - or the encounter ends.
- The agent sees an observation built from what was measured and reported -
  never the hidden disease state.

The scenarios (planspiel.scenarios) are illustrative: their parameters are
placeholders until clinically reviewed, not validated physiology. Exact
playback and the reference hashes show that the code computes what it
computed before - not that what it computes is clinically right.
"""

import contextlib
import contextvars
import copy
import hashlib
import heapq
import json
from typing import Any, Dict, List, Optional, Tuple

from .identity import HORIZON_CONTRACT as _HORIZON_CONTRACT, engine_identity, same_engine

SCHEMA_VERSION = 1
# The engine's version is its git commit (+ a hash of uncommitted changes) -
# identity.engine_identity(); a hand-kept number was not bumped once.

# ---------------------------------------------------------------- hashing and random streams


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def digest(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical(value)).hexdigest()


# Temporal integrity verification (checks.py "no future"): while a perturbation is
# active, every draw whose effective time lies after its cut gets other numbers.
# Off (always, outside the check) a draw's value never depends on `at`.
_TEMPORAL: contextvars.ContextVar = contextvars.ContextVar("planspiel_temporal", default=None)


@contextlib.contextmanager
def perturb_future(after: float, salt: str = "future"):
    """Within this block draws effective after minute `after` are replaced
    (declared `at=` later than it, or undeclared and drawn at a clock later than
    it). Yields the coverage: per stream, the draws perturbed, kept, and
    undeclared (at setup - clock 0 before any decision - or later)."""
    coverage: Dict[str, Dict[str, int]] = {}
    token = _TEMPORAL.set({"after": after, "salt": salt, "coverage": coverage})
    try:
        yield coverage
    finally:
        _TEMPORAL.reset(token)


def _temporal_salt(state: Dict, stream: str, at: Optional[float]) -> bytes:
    t = _TEMPORAL.get()
    if t is None:
        return b""
    c = t["coverage"].setdefault(stream, {"perturbed": 0, "kept": 0, "undeclared_setup": 0,
                                         "undeclared_later": 0})
    if at is None:
        setup = state.get("clock", 0) == 0 and state.get("decisions", 0) == 0
        c["undeclared_setup" if setup else "undeclared_later"] += 1
        effective = state.get("clock", 0)
    else:
        effective = at
    if effective > t["after"]:
        c["perturbed"] += 1
        return ("|" + t["salt"]).encode()
    c["kept"] += 1
    return b""


def midpoint_uniform(h) -> float:
    """The 52-bit midpoint uniform of a draw's hash (K1 in docs/random-streams.md): the first eight
    bytes of `h`, big-endian, without their lowest 12 bits, name one of 2**52
    equal bins, and the value is the middle of that bin - (2m + 1) / 2**53.
    Exact in binary64, as is 1 - u; never 0 and never 1: the smallest value is
    2**-53, the largest 1 - 2**-53. Integer arithmetic and one exact division,
    so the same on every build.

    Every uniform of the kernel is this one (sampling protocol 2): draw(),
    keyed() and internal(). Up to protocol 1 the eight bytes were divided by
    2**64, which could give exactly 0."""
    if not isinstance(h, (bytes, bytearray)):
        raise TypeError(f"the midpoint uniform needs the bytes of a hash, got {type(h).__name__}")
    if len(h) < 8:
        raise ValueError(f"the midpoint uniform needs at least eight bytes of a hash, got {len(h)}")
    m = int.from_bytes(h[:8], "big") >> 12
    return (2 * m + 1) / 2 ** 53


def draw(state: Dict, stream: str, at: Optional[float] = None) -> float:
    """A uniform number in (0, 1) - the middle of one of 2**52 bins (midpoint_uniform) - from the keyed stream
    `stream`; advances its counter.
    `at`: the minute the value takes effect, when it is drawn earlier (metadata -
    the value is the same with or without it; temporal integrity verification
    replaces it when `at` lies after the cut)."""
    counters = state["rng"]
    n = counters.get(stream, 0)
    counters[stream] = n + 1
    h = hashlib.sha256(f"{state['seed']}|{stream}|{n}".encode() + _temporal_salt(state, stream, at)).digest()
    return midpoint_uniform(h)


def keyed(state: Dict, stream: str, key: Any, at: Optional[float] = None) -> float:
    """A uniform number in (0, 1) (midpoint_uniform) that belongs to (seed, stream, key) - no
    counter, the state is not changed. For values that belong to a key, not
    to a sequence: the weather of hour 14, call number 37. The same key gives
    the same number however often, in whatever order, in any branch - and
    asking for it inside observe() is allowed. `key`: anything plain JSON
    (int, str, a list of them). Its own hash domain: never equal to, or
    correlated with, the counter draws of a stream of the same name. `at`: the
    minute the value takes effect (a deterioration at hour 30 drawn at setup) -
    metadata, as for draw()."""
    h = hashlib.sha256(b"keyed|" + canonical([state["seed"], stream, key])
                       + _temporal_salt(state, stream, at)).digest()
    return midpoint_uniform(h)


# ---------------------------------------------------------------- the internal address domain
#
# The distributions (dist), the random calls of a model expression and arrivals draw at addresses of their own,
# apart from the two domains a scenario reaches with draw() and keyed(): an address names who draws (the origin),
# the family, the key, and for an expression the static site of the call. Two families on one key never share a
# number, and a number a scenario asks for with keyed() is never one a distribution drew.

INTERNAL_PREFIX = b"planspiel-internal|2|"
ORIGINS = ("dist", "expr", "arrival")


def check_seed(seed: Any) -> int:
    """A seed is an integer (a NumPy integer is taken as its plain value); a bool is not. The counter address
    starts with its decimal form."""
    import numbers
    if isinstance(seed, bool) or not isinstance(seed, numbers.Integral):
        raise TypeError(f"the seed must be an integer (int), got {type(seed).__name__}: {seed!r:.40}")
    return int(seed)


def internal_address(seed: int, stream: str, origin: str, family: str, key: Any, site: int = 0) -> bytes:
    """The canonical bytes of an internal address:

        b"planspiel-internal|2|" + canonical([seed, stream, origin, family, key, site, 0])

    `origin`: "dist", "expr" or "arrival" - set by the library, never by a scenario. `site`: the static site of an
    expression's random call; 0 otherwise. The last element is reserved and always 0."""
    seed = check_seed(seed)
    if origin not in ORIGINS:
        raise ValueError(f"internal address: origin {origin!r} is not one of {', '.join(ORIGINS)}")
    if type(site) is not int or site < 0:
        raise ValueError(f"internal address: site must be an integer >= 0, got {site!r}")
    return INTERNAL_PREFIX + canonical([seed, stream, origin, family, key, site, 0])


def internal(state: Dict, stream: str, origin: str, family: str, key: Any, site: int = 0,
             at: Optional[float] = None) -> float:
    """The uniform of an internal address - no counter, the state is not changed; `at` as for keyed(). Not for
    scenarios: the distributions and the model compiler call it."""
    address = internal_address(state["seed"], stream, origin, family, key, site)
    return midpoint_uniform(hashlib.sha256(address + _temporal_salt(state, stream, at)).digest())


def keyed_gauss(state: Dict, stream: str, key: Any, mu: float = 0.0, sigma: float = 1.0,
                at: Optional[float] = None) -> float:
    """A normal that belongs to (seed, stream, key): dist.normal with that key - one uniform, the normal
    quantile. Up to protocol 1: Box-Muller on the keys [key, 0] and [key, 1]."""
    from . import dist
    return dist.normal(state, stream, mu, sigma, key, at)


def gauss(state: Dict, stream: str, mu: float = 0.0, sigma: float = 1.0, at: Optional[float] = None) -> float:
    """A normal from the stream's counter: dist.normal without a key - one uniform, the normal quantile; the
    counter advances by two, as it did when a normal took two uniforms, so every later draw of the stream keeps
    its position. A negative sigma is refused (up to protocol 1 it was accepted and mirrored the value)."""
    from . import dist
    return dist.normal(state, stream, mu, sigma, None, at)


# ---------------------------------------------------------------- the event queue


def schedule(state: Dict, at: int, kind: str, priority: int = 5, **payload) -> None:
    """An event at virtual minute `at` (never before now). Ties: priority, then order of scheduling."""
    if at < state["clock"]:
        raise ValueError(f"event {kind} at {at} is before now ({state['clock']})")
    state["seq"] += 1
    heapq.heappush(state["queue"], [at, priority, state["seq"], {"kind": kind, **payload}])


def pop(state: Dict) -> Tuple[int, Dict]:
    at, _priority, _seq, event = heapq.heappop(state["queue"])
    return at, event


# ---------------------------------------------------------------- a new world


def new_state(seed: int, scenario: Dict, horizon_min: int, **extra) -> Dict:
    """The fields every world has (`step` relies on them); a scenario adds
    `patients`, `resources` and whatever else it needs. `scenario` is its
    parameters - it must have a `version`; its hash goes into every record."""
    if "version" not in scenario:
        raise ValueError("the scenario's parameters need a 'version'")
    seed = check_seed(seed)
    return {"schema_version": SCHEMA_VERSION, "scenario": scenario, "seed": seed, "clock": 0,
            "horizon": horizon_min, "seq": 0, "queue": [], "rng": {}, "decisions": 0, "pending": [],
            "done": False, "end": None, "patients": {}, "resources": {}, **extra}


# ---------------------------------------------------------------- the horizon contract
#
# Version 2 of the horizon contract (0.5.4), the same in first_moment, step, continuations, replay and
# branches - they all run events through run_events():
#   - the observation window is [0, H]: every event at exactly H is processed, in queue order (time,
#     priority, order of scheduling), including events created at H;
#   - nothing after H changes the state: an event later than H is never popped - it stays in the queue;
#   - the decision window is [0, H): nobody is asked to decide at H - deciders who become due at H are
#     dropped and the world ends at H ("horizon"); actions committed before H whose effects are events
#     at H take effect;
#   - a world that ends by the horizon has its clock at H - final outcomes are evaluated at H;
#   - the other ends are unchanged: the scenario's finished(), "no more events" before H.
# The order of ends (after a moment's events; unchanged from contract 1 except that the horizon is now
# checked here, never inside the loop):
#   1. a terminal event does not stop processing at once - the moment's remaining events (and later ones,
#      up to the next decision or H) still run;
#   2. the horizon first: events at H processed, or events after H still queued -> end "horizon", clock H
#      (even when finished() would also say so);
#   3. then the scenario's finished() -> its own end, at the clock of the last event;
#   4. then an empty queue with nobody deciding -> "no more events", at the last event (a subject still
#      present is censored there, not at H).
# Before 0.5.4 (contract 1) the horizon was checked after an event: the first event after H was handled
# (and set the clock past H), and the events at H after the first were dropped. Records carry the
# contract (engine identity "horizon_contract"); without it they were made under contract 1.

HORIZON_CONTRACT = _HORIZON_CONTRACT   # (identity.HORIZON_CONTRACT - recorded in every engine identity)
CASCADE_LIMIT = 1_000_000          # events at one virtual minute, at most - beyond: an error, never a world


class CascadeError(RuntimeError):
    """More than CASCADE_LIMIT events at one virtual minute: an execution failure - the world is neither
    completed nor truncated."""


def run_events(s: Dict, engine, processed: Optional[List[Dict]] = None, observer=None) -> None:
    """Process the queue up to the next decision moment before the horizon, or to the horizon (see the
    contract above). Changes `s`: clock, queue, pending, done/end."""
    horizon = s["horizon"]
    same_at, same = None, 0
    while s["queue"] and not s.get("done"):
        if s["queue"][0][0] > horizon:
            break                                      # after the horizon: never handled
        at, event = pop(s)
        if at < s["clock"]:
            raise AssertionError("the clock would run backwards")      # invariant
        same = same + 1 if at == same_at else 1
        same_at = at
        if same > CASCADE_LIMIT:
            raise CascadeError(f"more than {CASCADE_LIMIT} events at minute {at} - a same-time cascade")
        s["clock"] = at
        decides = engine.handle(s, event)
        if processed is not None:
            processed.append({"at": at, **event})
        if observer is not None:
            observer("after_event", {"event": copy.deepcopy({"at": at, **event})}, copy.deepcopy(s))
        if decides and decides not in s["pending"]:
            s["pending"].append(decides)
        if at < horizon and s["pending"] and not (s["queue"] and s["queue"][0][0] == at):
            return                     # everyone who decides at this moment (before H) is collected
    if s.get("done"):
        return
    if s["clock"] >= horizon or (s["queue"] and s["queue"][0][0] > horizon):
        s["clock"] = horizon                            # the end of the observation window
        s["pending"] = []                               # no decision at H
        s["done"], s["end"] = True, s.get("end") or "horizon"


def first_moment(state: Dict, engine) -> Dict:
    """Run the events up to the first decision moment (e.g. the first arrivals)
    - the end of a scenario's initial_state. Changes and returns `state`.
    The horizon contract applies (run_events)."""
    run_events(state, engine)
    state["pending"].sort()
    if not state["pending"] and not state.get("done"):     # nobody decides: the world ran to its end here
        ended = engine.finished(state)
        if ended or not state["queue"]:
            state["done"] = True
            state["end"] = ended if isinstance(ended, str) else ("all patients discharged" if ended
                                                                  else "no more events")
    return state


# ---------------------------------------------------------------- one step


def step(state: Dict, actions: Dict[str, Dict], engine,
         inputs: Optional[Dict[str, Any]] = None, observer=None) -> Tuple[Dict, Dict, Dict]:
    """Apply the actions of the patients who had to decide ({patient: action}),
    run the events up to the next decision. Returns (the new state, the
    observations of the patients who decide next - {patient: observation},
    the transition record). The input state is not changed.

    Several patients may decide at the same virtual moment; their actions are
    applied in patient order, and shared resources are allocated by the
    engine's rule - never by who happened to answer first.

    `inputs` ({patient: plain JSON}): what came from outside the kernel at
    this moment, before the decision - e.g. the transcript of a conversation
    between a simulated parent and the dispatcher, produced by models in
    Gleitzeit. The scenario takes it in with receive(state, pid, input) (so it
    becomes part of the world's history and of later observations); the
    record keeps it and its hash, and replay feeds the recording back
    (replay_step) - no model needed.

    `observer` (optional - None changes nothing): observer(phase, info,
    snapshot), called with a detached copy of the state - it cannot change the
    world, its events or its random streams, and a step with an observer ends
    in the same state hash as one without:
      "after_input"     what came from outside at this moment (info: inputs) - only when there were inputs
      "after_action"    the actions applied (info: decision, actions) - one batch: the actions of
                        one decision moment are applied together, never one by one
      "after_event"     each event handled (info: the event with its time "at")
      "at_observation"  what the deciders of the next moment see (info: observations)
    In that order within a step - an intervention and an event at the same
    virtual time keep their causal order. Used to export recorded worlds
    (dataset.py), never to run them."""
    before = digest(state)
    s = copy.deepcopy(state)
    if s.get("done"):
        raise ValueError("the world has ended")
    due = list(s["pending"])
    inputs = inputs or {}
    stray = sorted(set(inputs) - set(due))
    if stray:
        raise ValueError(f"inputs for {stray}, who do not decide at this moment ({due})")
    if inputs and not hasattr(engine, "receive"):
        raise ValueError("this scenario takes no inputs (it has no receive(state, pid, input))")
    received, input_problems = {}, {}
    for pid in due:
        if pid in inputs:
            value = inputs[pid]
            if json.loads(canonical(value)) != value:
                raise ValueError(f"the input for {pid} is not plain JSON")
            received[pid] = value
            problem = engine.receive(s, pid, copy.deepcopy(value))
            if problem:
                input_problems[pid] = problem
    if observer is not None and received:
        observer("after_input", {"inputs": copy.deepcopy(received)}, copy.deepcopy(s))
    from .actions import check as check_form          # (actions imports core)
    applied, problems = {}, {}
    for pid in due:
        # the form first (the scenario's ACTIONS, if declared), then the world's rules
        action, problem = check_form(engine, s, pid, actions.get(pid))
        if problem is None:
            action, problem = engine.validate(s, pid, action)
        applied[pid] = action
        if problem:
            problems[pid] = problem
    s["decisions"] += 1
    engine.apply(s, applied)
    if observer is not None:
        observer("after_action", {"decision": s["decisions"], "actions": copy.deepcopy(applied)}, copy.deepcopy(s))
    s["pending"] = []
    processed: List[Dict] = []
    run_events(s, engine, processed, observer)          # the horizon contract
    ended = engine.finished(s)
    if ended and not s.get("done"):                 # a string: the scenario's own end reason
        s["done"], s["end"] = True, ended if isinstance(ended, str) else "all patients discharged"
    if not s["queue"] and not s.get("done") and not s["pending"]:   # a decider due ends nothing
        s["done"], s["end"] = True, "no more events"
    if s.get("done"):
        s["pending"] = []
    s["pending"].sort()
    # this step's allocations and resource operations go into its record, not the state -
    # before the state is hashed; finished bookings and blocks leave the state (bounded state)
    from .resources import prune, take_records
    allocations, resource_ops = take_records(s)
    prune(s)
    after = digest(s)
    observations = {pid: engine.observe(s, pid) for pid in s["pending"]}
    if digest(s) != after:
        raise AssertionError("observe() changed the state - it must work on a copy (draws included)")
    if hasattr(engine, "informant"):
        informants(s, engine)                       # checked here too: it must not change the state
    if observer is not None:
        observer("at_observation", {"observations": copy.deepcopy(observations)}, copy.deepcopy(s))
    record = {
        "decision": s["decisions"],
        "previous_state_hash": before,
        "resulting_state_hash": after,
        "observation_hashes": {pid: digest(o) for pid, o in observations.items()},
        "decided": due,
        "proposed_actions": {pid: actions.get(pid) for pid in due},
        "applied_actions": applied,
        "action_hash": digest(applied),
        "invalid_actions": problems,
        "inputs": received,
        "input_hash": digest(received),
        "invalid_inputs": input_problems,
        "allocations": allocations,
        "resource_ops": resource_ops,
        "processed_events": processed,
        "clock": s["clock"],
        "engine": engine_identity(),
        "schema_version": SCHEMA_VERSION,
        "scenario_version": s["scenario"]["version"],
        "scenario_hash": digest(s["scenario"]),
    }
    return s, observations, record


# ---------------------------------------------------------------- actors

DEFAULT_ROLE = "patient"


def who(key: str, engine=None) -> Dict[str, Optional[str]]:
    """Who decides, from a decision key in `pending`:

        "role:actor/subject"   e.g. "dispatcher:desk1/c37" - desk 1 decides about call 37
        "role:actor"           an actor deciding about nothing in particular (a hospital's day)
        "p1"                   the scenario's one role: the patient deciding about itself

    The role of a key without one is the scenario's only role (ROLES, else
    "patient"). The kernel treats keys as opaque; this is for those who
    route by role - agents per role, checks per role."""
    if ":" in key:
        role, rest = key.split(":", 1)
        actor, _, subject = rest.partition("/")
        return {"role": role, "actor": actor, "subject": subject or None}
    roles = list(getattr(engine, "ROLES", None) or [DEFAULT_ROLE])
    return {"role": roles[0], "actor": key, "subject": key}


def policy_for(policy, key: str, engine=None):
    """A policy (observation -> action) for one decision key: `policy` itself,
    or - a cast {role: policy} - the one of the key's role."""
    if callable(policy):
        return policy
    role = who(key, engine)["role"]
    if role not in policy:
        raise KeyError(f"no agent for role {role!r} (key {key}) - the cast has {sorted(policy)}")
    return policy[role]


def informants(state: Dict, engine) -> Dict[str, Any]:
    """What an informant (a parent on the phone) knows of each patient who
    decides now - the scenario's informant(state, pid): more than the agent
    observes (symptoms, history), less than the hidden state. Goes only to the
    informant's simulator, never to the agent. Must not change the state."""
    if not hasattr(engine, "informant"):
        return {}
    before = digest(state)
    views = {pid: engine.informant(state, pid) for pid in state["pending"]}
    if digest(state) != before:
        raise AssertionError("informant() changed the state - it must work on a copy")
    return views


def replay_step(state: Dict, record: Dict, engine, observer=None) -> Tuple[Dict, Dict, Dict]:
    """One recorded step again: its applied actions and its recorded inputs
    (`observer`: see step)."""
    return step(state, record["applied_actions"], engine, record.get("inputs"), observer)


def run(state: Dict, policy, engine, max_decisions: int = 200) -> Tuple[Dict, List[Dict]]:
    """Run a world with a policy (observation -> action) - one for every
    decider, or a cast {role: policy} - without Gleitzeit, for tests and as
    the baseline. Returns (state, records) - after at most `max_decisions`
    steps: the state may be unfinished (state["done"] False); a caller that
    needs a whole world checks it."""
    observations = engine.observations(state)
    records = []
    for _ in range(max_decisions):
        if state.get("done"):
            break
        state, observations, record = step(
            state, {k: policy_for(policy, k, engine)(o) for k, o in observations.items()}, engine)
        records.append(record)
    return state, records


def playback(start: Dict, records: List[Dict], engine, allow_other_engine: bool = False) -> Dict:
    """Exact playback: the recorded applied actions again, no agent - must end
    in the recorded final state (same hash). Refuses records made by other
    engine code (commit or uncommitted changes) unless `allow_other_engine`:
    a playback under different code is a different experiment."""
    if not allow_other_engine:
        here = engine_identity()
        for record in records:
            if not same_engine(record.get("engine"), here):
                raise ValueError(f"decision {record['decision']} was made by engine {record.get('engine')} - "
                                 f"this is {here}; pass allow_other_engine=True to replay anyway")
    state = start
    for record in records:
        state, _, again = replay_step(state, record, engine)
        if again["resulting_state_hash"] != record["resulting_state_hash"]:
            raise AssertionError(f"playback diverged at decision {record['decision']}")
    return state
