"""
Declarative scenarios - a model of nodes and triggers, compiled into an
ordinary scenario module. One engine, two
ways to write a scenario: the compiled module schedules events with
core.schedule, draws with core.internal and returns deciders from handle(), as
a procedural scenario does. Event-driven: nothing is evaluated without a
trigger, there is no global tick.

Inspired by the R packages simcausal (Sofrygin, van der Laan & Neugebauer,
JSS 81(2), 2017) and simDAG (Denz & Timmesfeld, JSS 116(2), 2026);
implemented independently.

    M = Model("example", version="0.1.0", horizon_min=7 * 1440, subjects=10, arrival="(index - 1) * 60",
              params={"p_a": 0.3})
    M.baseline("age", "uniform(1, 16)", observed=True)
    M.state("factor_a", init="bernoulli(p_a)")
    M.state("factor_b", init="5", update="previous('factor_b') + (20 if factor_a else -2) + normal(0, 2)",
            on=[every(360)])
    M.measure("test_1", of="factor_b + normal(0, 3)", on=["start", "decided:order_test"], delay=60)
    M.event("critical", when="factor_b > 150", mode="once", terminal=True)
    M.action("treat", role="physician", fields={"treatment": {"type": "bool"}},
             on=["released:test_1"], effects=[set_("factor_a", "False", delay=720, when="treatment")])
    M.outcome("critical", "occurred('critical')", kind="flag", better="lower", safety=True)
    compile_into(globals(), M)          # in the scenario's module: it now has the scenario contract

Triggers: "start" (the subject's start), an event's name, "released:<measure>",
"decided:<action>", every(minutes, origin=0, until=None) (a periodic schedule
from the subject's start). Effects: set_(node, expr, delay=0, when=None),
fire(event, delay=0, when=None).
"""
import copy
from typing import Any, Callable, Dict, List, Optional, Union

from .. import core
from .expr import Expr, ExprError, parse

COMPILER_VERSION = "0.5.5"
# the canonical model's own schema: 2 records the declaration order - the compiler
# evaluates nodes, hooks, interventions, outcomes and an action's fields in it, and canonical JSON
# sorts keys, so without it two models that behave differently had one digest. A spec without
# "model_schema" is schema 1: its digest is computed as it was recorded, and it binds no order.
MODEL_SCHEMA = 2
TEMPORAL_SEMANTICS = "event-first/2.3"
KINDS = ("baseline", "state", "measure", "event", "action")
EVENT_MODES = ("once", "rising")
RESERVED = {"index", "start", "now", "t", "via"}      # via: the trigger that caused an operation


class ModelError(ValueError):
    pass


def every(minutes: int, origin: int = 0, until: Optional[int] = None) -> Dict:
    """A periodic trigger from the subject's start: origin, origin + minutes, ... (< until)."""
    if not isinstance(minutes, int) or minutes <= 0:
        raise ModelError("every(): a positive whole number of minutes")
    return {"every": minutes, "origin": int(origin), "until": until}


def set_(node: str, expr, delay: int = 0, when=None) -> Dict:
    """An effect of an action: `node` takes the value of `expr` after `delay` minutes."""
    return {"set": node, "to": parse(expr).text, "delay": int(delay),
            "when": parse(when).text if when is not None else None}


def fire(event: str, delay: int = 0, when=None) -> Dict:
    """An effect of an action: the event occurs after `delay` minutes."""
    return {"fire": event, "delay": int(delay), "when": parse(when).text if when is not None else None}


def _trigger(t) -> Union[str, Dict]:
    if isinstance(t, dict):
        if set(t) != {"every", "origin", "until"}:
            raise ModelError(f"trigger {t}: use every()")
        return dict(t)
    if not isinstance(t, str) or not t:
        raise ModelError(f"trigger {t!r}: a name, released:<measure>, decided:<action> or every()")
    return t


class Model:
    def __init__(self, name: str, version: str, horizon_min: int, subjects: int = 10, arrival="0",
                 params: Optional[Dict[str, Any]] = None, doc: str = ""):
        if not isinstance(horizon_min, int) or horizon_min <= 0:
            raise ModelError("horizon_min: a positive whole number of minutes")
        self.name, self.version, self.horizon_min, self.doc = name, version, horizon_min, doc
        self.subjects = int(subjects)
        self.arrival = parse(arrival)
        self.params = dict(params or {})
        from .compile import number_problem
        for k, v in self.params.items():
            problem = number_problem(v)
            if problem:
                raise ModelError(f"parameter {k}: {problem}")
        self.nodes: Dict[str, Dict] = {}
        self.outcomes: Dict[str, Dict] = {}
        self.interventions: Dict[str, Dict] = {}
        self.hooks: Dict[str, Dict] = {}
        self.policies: Dict[str, Dict] = {}
        self.revealing: Dict[str, Dict[str, str]] = {}
        self._hook_fns: Dict[str, Callable] = {}

    def _add(self, name: str, kind: str, **spec) -> None:
        if not name.isidentifier() or name in RESERVED or name in self.params:
            raise ModelError(f"{kind} {name!r}: a new identifier (not a parameter or {sorted(RESERVED)})")
        if name in self.nodes:
            raise ModelError(f"{name!r} is declared twice")
        self.nodes[name] = {"kind": kind, **spec}

    def baseline(self, name: str, expr, observed: bool = False, visible_to: Optional[List[str]] = None,
                 doc: str = "") -> "Model":
        """Drawn once at the subject's start."""
        self._add(name, "baseline", expr=parse(expr).text, observed=observed, visible_to=visible_to, doc=doc)
        return self

    def state(self, name: str, init, update=None, on=(), doc: str = "") -> "Model":
        """Latent: set at the start by `init`, changed only when one of its triggers fires (`update`)."""
        if update is None and on:
            raise ModelError(f"state {name}: triggers without an update")
        self._add(name, "state", init=parse(init).text, update=parse(update).text if update is not None else None,
                  on=[_trigger(t) for t in on], doc=doc)
        return self

    def measure(self, name: str, of, on=(), delay: int = 0, visible_to: Optional[List[str]] = None,
                opportunity=None, doc: str = "") -> "Model":
        """Collected when a trigger fires (`of`, from the state at collection, with its own noise),
        released `delay` minutes later - visible from release."""
        if not on:
            raise ModelError(f"measure {name}: at least one trigger")
        if opportunity is not None and parse(opportunity).draws:
            raise ModelError(f"measure {name}: a random call in its opportunity - an opportunity names a draw, "
                             f"it is not drawn")
        self._add(name, "measure", of=parse(of).text, on=[_trigger(t) for t in on], delay=int(delay),
                  visible_to=visible_to, opportunity=parse(opportunity).text if opportunity is not None else None,
                  doc=doc)
        return self

    def event(self, name: str, at=None, after=None, when=None, on=(), mode: str = "once",
              refractory: Optional[int] = None, terminal: bool = False, observed: bool = False,
              visible_to: Optional[List[str]] = None, doc: str = "") -> "Model":
        """A named occurrence: at a scheduled minute after the start (`at`), at a drawn time after the
        start (`after` - drawn at the start), on a condition's rising edge (`when`), or when a trigger
        fires (`on`). `terminal`: the subject takes no further updates or decisions."""
        given = [x for x in (at, after, when) if x is not None] + ([1] if on else [])
        if len(given) > 1:
            raise ModelError(f"event {name}: at most one of at, after, when, on (none: only an action's "
                             "effect fires it)")
        if mode not in EVENT_MODES:
            raise ModelError(f"event {name}: mode one of {EVENT_MODES}")
        self._add(name, "event", at=parse(at).text if at is not None else None,
                  after=parse(after).text if after is not None else None,
                  when=parse(when).text if when is not None else None, on=[_trigger(t) for t in on],
                  mode=mode, refractory=refractory, terminal=terminal, observed=observed,
                  visible_to=visible_to, doc=doc)
        return self

    def action(self, name: str, role: str, fields: Dict[str, Dict], on=(), available=None,
               effects: Optional[List[Dict]] = None, doc: str = "") -> "Model":
        """Decided by the agent of `role` when a trigger fires; `fields` is the form (ACTIONS);
        `available`: when the decision may be taken (over what the role sees); effects scheduled."""
        if not on:
            raise ModelError(f"action {name}: at least one trigger")
        if not fields:
            raise ModelError(f"action {name}: at least one field")
        self._add(name, "action", role=role, fields=copy.deepcopy(fields), on=[_trigger(t) for t in on],
                  available=parse(available).text if available is not None else None,
                  effects=list(effects or []), doc=doc)
        return self

    def outcome(self, name: str, expr, kind: str, unit: Optional[str] = None, better: Optional[str] = None,
                safety: bool = False, doc: str = "") -> "Model":
        """What the METRICS report, computed on the finished world (its own namespace -
        an outcome may be named like the node it reports)."""
        if name in self.outcomes or not name.isidentifier():
            raise ModelError(f"outcome {name!r}: a new identifier")
        self.outcomes[name] = {"expr": parse(expr).text, "metric": {"kind": kind, "unit": unit, "better": better,
                                                                    "safety": safety, "doc": doc or name}}
        return self

    def intervention(self, name: str, node: str, value, from_min: int = 0, until_min: Optional[int] = None,
                     doc: str = "") -> "Model":
        """do(node = value) in a window of world minutes - a WORLD axis value `intervention=name`."""
        if name in self.interventions or name == "none":
            raise ModelError(f"intervention {name!r}: a new name")
        self.interventions[name] = {"node": node, "value": parse(value).text, "from": int(from_min),
                                    "until": until_min, "doc": doc}
        return self

    def policy(self, name: str, role: str, fields: Dict[str, Any], doc: str = "") -> "Model":
        """A scripted policy in the model's own language - no Python. For every action of `role` that
        is available at a decision, each field named here takes the value of its expression. An
        expression reads only what the role observes: released measurements (their value), observed
        baselines and events, the role's own earlier action fields, `now` and `since_start` - and the
        model's parameters. A name the role cannot see, a random draw or a node function
        (occurred/when/previous/elapsed: they read the subject's record) is refused when the model is
        built. A field whose expression gives None is not set (an unreleased measurement is None)."""
        if not name.isidentifier() or name in self.policies:
            raise ModelError(f"policy {name!r}: a new identifier")
        if not fields:
            raise ModelError(f"policy {name}: at least one field")
        self.policies[name] = {"role": role, "fields": {f: parse(e).text for f, e in fields.items()}, "doc": doc}
        return self

    def hook(self, name: str, fn: Callable, on=()) -> "Model":
        """Procedural code at a trigger - fn(state, subject) - e.g. the resource lifecycle
        (planspiel.resources). Identified in the model by its module and name."""
        if not on:
            raise ModelError(f"hook {name}: at least one trigger")
        self.hooks[name] = {"fn": f"{fn.__module__}.{fn.__qualname__}", "on": [_trigger(t) for t in on]}
        self._hook_fns[name] = fn
        return self

    def reveals(self, node: str, field: str, reason: str) -> "Model":
        """Declare that an observed field reveals a hidden node - intended (the information
        check then reports it as declared). `field`: the observation's path, e.g.
        "measurements.test_1.value", or "*" for every field."""
        self.revealing.setdefault(node, {})[field] = reason
        return self

    # ------------------------------------------------------------ the canonical model

    def spec(self) -> Dict:
        """The canonical model - plain JSON, everything that defines the scenario, its declaration
        order included ("order": canonical JSON sorts the keys of the dicts, the order is a list)."""
        return {"name": self.name, "version": self.version, "doc": self.doc, "horizon_min": self.horizon_min,
                "subjects": self.subjects, "arrival": self.arrival.text, "params": self.params,
                "nodes": self.nodes, "outcomes": self.outcomes, "revealing": self.revealing, "interventions": self.interventions, "hooks": self.hooks,
                "policies": self.policies,
                "order": declaration_order(self.nodes, self.hooks, self.interventions, self.outcomes, self.policies),
                "model_schema": MODEL_SCHEMA,
                "priorities": PRIORITIES, "key_scheme": KEY_SCHEME, "compiler": COMPILER_VERSION,
                "temporal_semantics": TEMPORAL_SEMANTICS}

    def digest(self) -> str:
        return core.digest(self.spec())

    @classmethod
    def from_spec(cls, spec: Dict, hooks: Optional[Dict[str, Callable]] = None) -> "Model":
        """The model a canonical spec describes - rebuilt through the same constructors, so every
        check runs again; the result's digest must equal the spec's (else ModelError: the spec is not
        a canonical model of this compiler). `hooks`: the functions a spec's hooks name, by hook name -
        a hook is code and is never looked up from the spec itself; a spec with hooks and no
        functions for them is refused. Only model schema 2 (the order is part of it); the compiler's
        version, priorities, key scheme and temporal semantics must be this one's."""
        if not isinstance(spec, dict) or spec.get("model_schema") != MODEL_SCHEMA:
            raise ModelError(f"from_spec: model schema {spec.get('model_schema') if isinstance(spec, dict) else '?'} "
                             f"- this Planspiel reads schema {MODEL_SCHEMA}")
        for key, here in (("compiler", COMPILER_VERSION), ("temporal_semantics", TEMPORAL_SEMANTICS),
                          ("key_scheme", KEY_SCHEME), ("priorities", PRIORITIES)):
            if spec.get(key) != here:
                raise ModelError(f"from_spec: {key} {spec.get(key)!r} - this compiler's is {here!r}")
        found = order_problems(spec)
        if found:
            raise ModelError("from_spec: " + "; ".join(found))
        spec = in_declared_order(spec)
        M = cls(spec["name"], version=spec["version"], horizon_min=spec["horizon_min"], subjects=spec["subjects"],
                arrival=spec["arrival"], params=spec["params"], doc=spec.get("doc", ""))

        def effects(es):
            out = []
            for e in es or []:
                if "set" in e:
                    out.append(set_(e["set"], e["to"], e.get("delay", 0), e.get("when")))
                elif "fire" in e:
                    out.append(fire(e["fire"], e.get("delay", 0), e.get("when")))
                else:
                    raise ModelError(f"from_spec: effect {e!r}")
            return out

        for k, n in spec["nodes"].items():
            kind = n.get("kind")
            if kind == "baseline":
                M.baseline(k, n["expr"], observed=n["observed"], visible_to=n["visible_to"], doc=n.get("doc", ""))
            elif kind == "state":
                M.state(k, n["init"], update=n["update"], on=n["on"], doc=n.get("doc", ""))
            elif kind == "measure":
                M.measure(k, n["of"], on=n["on"], delay=n["delay"], visible_to=n["visible_to"],
                          opportunity=n["opportunity"], doc=n.get("doc", ""))
            elif kind == "event":
                M.event(k, at=n["at"], after=n["after"], when=n["when"], on=n["on"], mode=n["mode"],
                        refractory=n["refractory"], terminal=n["terminal"], observed=n["observed"],
                        visible_to=n["visible_to"], doc=n.get("doc", ""))
            elif kind == "action":
                M.action(k, n["role"], n["fields"], on=n["on"], available=n["available"],
                         effects=effects(n["effects"]), doc=n.get("doc", ""))
            else:
                raise ModelError(f"from_spec: node {k!r} of kind {kind!r}")
        for k, o in spec["outcomes"].items():
            m = o["metric"]
            M.outcome(k, o["expr"], kind=m["kind"], unit=m["unit"], better=m["better"], safety=m["safety"],
                      doc=m["doc"] if m["doc"] != k else "")
        for k, iv in spec["interventions"].items():
            M.intervention(k, iv["node"], iv["value"], from_min=iv["from"], until_min=iv["until"], doc=iv["doc"])
        for node, fields in spec["revealing"].items():
            for field, reason in fields.items():
                M.reveals(node, field, reason)
        for k, pol in (spec.get("policies") or {}).items():
            M.policy(k, pol["role"], pol["fields"], doc=pol.get("doc", ""))
        for k, h in spec["hooks"].items():
            fn = (hooks or {}).get(k)
            if fn is None:
                raise ModelError(f"from_spec: hook {k} is code ({h['fn']}) - pass its function in hooks=")
            if f"{fn.__module__}.{fn.__qualname__}" != h["fn"]:
                raise ModelError(f"from_spec: hook {k}: the spec names {h['fn']}, the function given is "
                                 f"{fn.__module__}.{fn.__qualname__}")
            M.hook(k, fn, on=h["on"])
        if M.digest() != core.digest(spec):
            raise ModelError("from_spec: the rebuilt model's digest differs from the spec's - not a canonical "
                             "model of this compiler")
        return M

    def problems(self) -> List[str]:
        return problems(self.spec())


def declaration_order(nodes: Dict, hooks: Dict, interventions: Dict, outcomes: Dict, policies: Dict) -> Dict:
    """The order of everything the compiler iterates over - as lists, which canonical JSON keeps."""
    return {"nodes": list(nodes), "hooks": list(hooks), "interventions": list(interventions),
            "outcomes": list(outcomes), "policies": list(policies),
            "fields": {k: list(n["fields"]) for k, n in nodes.items() if n.get("kind") == "action"}}


def in_declared_order(spec: Dict) -> Dict:
    """A spec whose dicts follow its recorded declaration order (schema 2) - so a spec read back from
    JSON, where key order is not guaranteed, compiles exactly as the model it came from. A schema-1
    spec is returned as it is."""
    order = spec.get("order")
    if not order:
        return spec
    out = dict(spec)
    out["nodes"] = {k: dict(spec["nodes"][k]) for k in order["nodes"]}
    for k, names in (order.get("fields") or {}).items():
        out["nodes"][k]["fields"] = {f: spec["nodes"][k]["fields"][f] for f in names}
    for part in ("hooks", "interventions", "outcomes", "policies"):
        out[part] = {k: spec[part][k] for k in order[part]}
    return out


def order_problems(spec: Dict) -> List[str]:
    """The recorded order must name exactly what the model holds."""
    order = spec.get("order")
    if order is None:
        return [] if spec.get("model_schema") is None else ["model_schema 2 without its declaration order"]
    out = []
    for part in ("nodes", "hooks", "interventions", "outcomes", "policies"):
        if sorted(order.get(part) or []) != sorted(spec.get(part) or {}) or \
                len(set(order.get(part) or [])) != len(spec.get(part) or {}):
            out.append(f"order.{part} does not name exactly the model's {part}")
    for k, n in spec["nodes"].items():
        if n.get("kind") == "action" and sorted((order.get("fields") or {}).get(k) or []) != sorted(n["fields"]):
            out.append(f"order.fields.{k} does not name exactly the action's fields")
    return out


POLICY_NAMES = {"now", "since_start"}


def policy_inputs(spec: Dict, role: str) -> set:
    """What a policy of `role` may read: what the role sees, its own fields, the parameters, the clock."""
    return visible_names(spec, role) | set(spec["params"]) | POLICY_NAMES


def policy_parameters(spec: Dict) -> Dict[str, List[str]]:
    """{parameter: [the declared policies whose expressions read it]}. A declared policy reads the
    model's *default* value of a parameter - never a world's varied value (blinded; F5, 0.5.4)."""
    from .expr import parse
    out: Dict[str, set] = {}
    for pname, pol in sorted((spec.get("policies") or {}).items()):
        for text in pol["fields"].values():
            for name in parse(text).names & set(spec["params"]):
                out.setdefault(name, set()).add(pname)
    return {k: sorted(v) for k, v in sorted(out.items())}


def policy_problems(spec: Dict) -> List[str]:
    out = []
    roles = {n["role"] for n in spec["nodes"].values() if n["kind"] == "action"}
    fields = fields_of(spec)
    for k, pol in (spec.get("policies") or {}).items():
        role = pol["role"]
        if role not in roles:
            out.append(f"policy {k}: no action of role {role!r}")
            continue
        allowed = policy_inputs(spec, role)
        for f, text in pol["fields"].items():
            if fields.get(f) is None or spec["nodes"][fields[f]]["role"] != role:
                out.append(f"policy {k}: {f} is not a field of an action of role {role}")
            e = parse(text)
            hidden = sorted(e.names - allowed)
            if hidden:
                out.append(f"policy {k}.{f}: reads {hidden} - a policy sees only what role {role} observes")
            if e.draws:
                out.append(f"policy {k}.{f}: a random draw - a scripted policy is deterministic")
            if e.refs:
                out.append(f"policy {k}.{f}: occurred/when/previous/elapsed read the subject's record - not "
                           "what the role observes")
    return out


PRIORITIES = {"start": 0, "update": 1, "set": 1, "occur": 2, "collect": 3, "release": 4, "condition": 5,
              "hook": 5, "decide": 6}
KEY_SCHEME = ("[subject, mechanism, opportunity] with the draw's family and its static site in the expression; "
              "opportunity: baseline | init | at | after | [minute, n] | g of a periodic update | "
              "['g', g] of a periodic measure | a measure's declared opportunity | "
              "['do', opportunity] under an intervention on an assignment | "
              "['do', minute] under an intervention on a delayed set effect")


# ---------------------------------------------------------------- static checks

def _exprs(spec: Dict):
    """Every expression of the model: (where, Expr)."""
    yield "arrival", parse(spec["arrival"])
    for name, n in spec["nodes"].items():
        for key in ("expr", "init", "update", "of", "at", "after", "when", "available", "opportunity"):
            if n.get(key) is not None:
                yield f"{name}.{key}", parse(n[key])
        for e in n.get("effects", []):
            if "set" in e:
                yield f"{name}.effect", parse(e["to"])
            if e.get("when") is not None:
                yield f"{name}.effect.when", parse(e["when"])
    for name, iv in spec["interventions"].items():
        yield f"intervention {name}", parse(iv["value"])
    for name, o in spec["outcomes"].items():
        yield f"outcome {name}", parse(o["expr"])


def fields_of(spec: Dict) -> Dict[str, str]:
    """Every action field -> its action node."""
    return {f: name for name, n in spec["nodes"].items() if n["kind"] == "action" for f in n["fields"]}


def problems(spec: Dict) -> List[str]:
    """What is wrong with a model, before it is compiled - names, triggers,
    information, same-minute cycles."""
    out: List[str] = order_problems(spec)
    if out:
        return out
    spec = in_declared_order(spec)
    out += policy_problems(spec)
    nodes = spec["nodes"]
    fields = fields_of(spec)
    clash = sorted(set(fields) & (set(nodes) | set(spec["params"]) | RESERVED))
    if clash:
        out.append(f"action fields named like nodes or parameters: {clash}")
    known = set(nodes) | set(spec["params"]) | set(fields) | RESERVED
    for where, e in _exprs(spec):
        unknown = sorted(e.names - known)
        if unknown:
            out.append(f"{where}: unknown names {unknown}")
        bad_refs = sorted(r for r in e.refs if r not in nodes)
        if bad_refs:
            out.append(f"{where}: occurred/when/previous/elapsed of unknown nodes {bad_refs}")
    roles = {n["role"] for n in nodes.values() if n["kind"] == "action"}
    events = {k for k, n in nodes.items() if n["kind"] == "event"}
    measures = {k for k, n in nodes.items() if n["kind"] == "measure"}
    actions = {k for k, n in nodes.items() if n["kind"] == "action"}
    triggered = [(k, t) for k, n in nodes.items() for t in n.get("on", [])] + \
                [(f"hook {k}", t) for k, h in spec["hooks"].items() for t in h["on"]]
    for name, t in triggered:
        if isinstance(t, dict):
            continue
        ok = t == "start" or t in events or (t.startswith("released:") and t[9:] in measures) or \
            (t.startswith("decided:") and t[8:] in actions)
        if not ok:
            out.append(f"{name}: trigger {t!r} names no start, event, released:<measure> or decided:<action>")
    for k, n in nodes.items():
        for r in (n.get("visible_to") or []):
            if r not in roles:
                out.append(f"{k}: visible_to names {r!r}, which no action has")
        for e in n.get("effects", []):
            target = e.get("set") or e.get("fire")
            if "set" in e and (target not in nodes or nodes[target]["kind"] != "state"):
                out.append(f"{k}: effect sets {target!r}, which is no state node")
            if "fire" in e and target not in events:
                out.append(f"{k}: effect fires {target!r}, which is no event")
        if n["kind"] == "state" and n.get("update") is None and n.get("on"):
            out.append(f"state {k}: triggers without an update")
    for name in spec.get("revealing", {}):
        if name not in nodes:
            out.append(f"reveals: {name!r} is no node")
    for name, iv in spec["interventions"].items():
        if iv["node"] not in nodes or nodes[iv["node"]]["kind"] not in ("state", "baseline"):
            out.append(f"intervention {name}: {iv['node']!r} is no state or baseline node")
    # information: what decides when an action is taken reads only what its role may see
    for k, n in nodes.items():
        if n["kind"] == "action" and n.get("available"):
            seen = visible_names(spec, n["role"])
            hidden = sorted((parse(n["available"]).names - seen - set(spec["params"]) - RESERVED
                             - set(n["fields"])) | (parse(n["available"]).refs - seen))
            if hidden:
                out.append(f"action {k}: available= reads {hidden}, which {n['role']} cannot see")
    out += _zero_delay_cycles(spec)
    return out


def visible_names(spec: Dict, role: str) -> set:
    """The nodes a role may see: released measures, observed baselines and events visible to it,
    its own action fields."""
    out = set()
    for k, n in spec["nodes"].items():
        vis = n.get("visible_to")
        allowed = vis is None or role in vis
        if n["kind"] == "measure" and allowed:
            out.add(k)
        if n["kind"] in ("baseline", "event") and n.get("observed") and allowed:
            out.add(k)
        if n["kind"] == "action" and n["role"] == role:
            out |= set(n["fields"])
            out.add(k)
    return out


def _zero_delay_cycles(spec: Dict) -> List[str]:
    """Same-minute cascades must be acyclic: state update -> conditions reading it -> event -> nodes
    triggered by it -> ... (a decision is a step of its own and breaks a cycle)."""
    nodes = spec["nodes"]
    edges: Dict[str, set] = {k: set() for k in nodes}

    def triggered_by(trigger: str):
        return [k for k, n in nodes.items() if trigger in [t for t in n.get("on", []) if isinstance(t, str)]]

    for k, n in nodes.items():
        if n["kind"] == "state":
            for c, m in nodes.items():                     # conditions reading k
                if m["kind"] == "event" and m.get("when") and (k in parse(m["when"]).names
                                                              or k in parse(m["when"]).refs):
                    edges[k].add(c)
        if n["kind"] == "event":
            edges[k] |= set(triggered_by(k)) - {x for x in triggered_by(k) if nodes[x]["kind"] == "action"}
        if n["kind"] == "measure" and n["delay"] == 0:
            edges[k] |= {x for x in triggered_by(f"released:{k}") if nodes[x]["kind"] != "action"}
    seen, stack, out = set(), [], []

    def visit(v):
        if v in stack:
            out.append("a same-minute cycle (declare a delay): " + " -> ".join(stack[stack.index(v):] + [v]))
            return
        if v in seen:
            return
        seen.add(v)
        stack.append(v)
        for w in sorted(edges.get(v, ())):
            visit(w)
        stack.pop()

    for v in sorted(edges):
        visit(v)
    return out[:1]


def compile_into(namespace: Dict, model: Model, policies: Optional[Dict] = None) -> None:
    """Give a module the scenario contract for `model` (called in the module: compile_into(globals(), M))."""
    from .compile import build
    found = model.problems()
    if found:
        raise ModelError(f"model {model.name}: " + "; ".join(found))
    namespace.update(build(model, namespace["__name__"]))
    declared = namespace.pop("DECLARED_POLICIES", {})
    if policies is not None or declared:
        merged = {role: dict(fns) for role, fns in (policies or {}).items()}
        for role, fns in declared.items():
            clash = sorted(set(fns) & set(merged.get(role, {})))
            if clash:
                raise ModelError(f"policies {clash} of role {role}: declared in the model and given in Python")
            merged.setdefault(role, {}).update(fns)
        namespace["POLICIES"] = merged
    # procedural code the model runs (hooks) or is played by (policies) is part of the scenario's
    # source identity: their modules go into SOURCE_MODULES (identity.scenario_identity), unless they
    # are the scenario's own module or Planspiel's (covered by the engine's source digest)
    fns = list(model._hook_fns.values()) + [f for role in (policies or {}).values() for f in role.values()]
    extra = sorted({f.__module__ for f in fns if getattr(f, "__module__", None)
                    and f.__module__ != namespace["__name__"] and not f.__module__.startswith("planspiel.")
                    and f.__module__ != "planspiel" and f.__module__ != "__main__"})
    if extra:
        namespace["SOURCE_MODULES"] = sorted(set(namespace.get("SOURCE_MODULES", [])) | set(extra))


def check_run_model(engine, model, scenario: str) -> None:
    """The model recorded with a Gleitzeit run must be the loaded module's - else the
    run is refused (a procedural scenario: nothing to check)."""
    if not hasattr(engine, "MODEL"):
        return
    if model is None:
        raise ValueError(f"{scenario} is a declarative scenario - its run must carry the model as an input")
    if core.digest(model) != engine.MODEL_DIGEST:
        raise ValueError(f"the model recorded with this run ({core.digest(model)}) is not the one {scenario} "
                         f"compiles ({engine.MODEL_DIGEST}) - a different scenario")


__all__ = ["check_run_model", "Model", "ModelError", "ExprError", "every", "set_", "fire", "compile_into", "problems", "Expr"]
