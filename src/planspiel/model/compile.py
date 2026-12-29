"""
The compiler: a Model -> the scenario contract (scenarios/__init__.py).

Everything a compiled scenario does is an event in the kernel's queue,
`{"kind": "op", "op": ..., "subject": ..., "node": ...}`, with the
priorities of PRIORITIES (lower first among the events of one minute):

    start     the subject arrives: baselines drawn, states initialised, the
              trigger "start" fires, drawn and scheduled events queued,
              periodic schedules begun
    update    a state node takes its `update` value (periodic: and the next is queued)
    set       an action's effect on a state node
    occur     an event happens: its time recorded, its trigger fires
    collect   a measure is collected - its value frozen now - and its release queued
    release   the value becomes visible; "released:<measure>" fires
    condition an event's `when` re-evaluated after one of its inputs changed (rising edge)
    hook      procedural code (fn(state, subject))
    decide    the decision of a role about the subject is due - handle() returns its key

Randomness: every draw is core.internal(state, "model:<mechanism>", "expr",
<family>, [subject, mechanism, opportunity], <static site>, at=<the minute it
takes effect>) - no counters, so an opportunity that exists under two
policies gets the same disturbance, and a branch of an expression that is
not evaluated does not move the other calls. Opportunities: "baseline", "init", "at" and "after" for an
event's drawn time (initial conditions: drawn at the start, at = start), the
schedule index g of a periodic update, ["g", g] of a periodic measure,
[minute, n] for an update, a condition or a collection triggered at a minute
(n: its index among this mechanism's opportunities of the subject in that
minute), a measure's declared `opportunity`, ["do", opportunity] under an
intervention on an assignment and ["do", minute] under an intervention on a
delayed set effect.

Subject state (state["patients"][id]): `hidden` (states, unobserved baselines,
hidden event times), `seen` (observed baselines and events), `released`
(measures: value, collected, released), `actions` (each action's last
fields), `pending` (specimens), `prev`/`updated` (previous(), elapsed()),
`cond` (each condition's last value and firing), `due` (decisions due per
role), `terminal`, `n` (this minute's opportunity counts - bounded).
"""
import copy
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

from .. import core
from . import (COMPILER_VERSION, POLICY_NAMES, PRIORITIES, Model, ModelError, fields_of, in_declared_order,
               policy_inputs, visible_names)
from .expr import parse

MAX_OPS_PER_MINUTE = 1000


def _pid(i: int) -> str:
    return f"p{i:02d}"


def parameter_problem(declared: Dict, given: Dict) -> Optional[str]:
    """Why parameter values cannot be set for a world: an undeclared name, or a value whose type is
    not the declared value's (an int is accepted for a float)."""
    for k, v in given.items():
        if k not in declared:
            return f"parameter {k!r}: the model declares {sorted(declared)}"
        d = declared[k]
        same = (type(v) is type(d)) or (isinstance(d, float) and isinstance(v, int) and not isinstance(v, bool))
        if not same:
            return f"parameter {k}: {v!r} is not a {type(d).__name__} like its declared value {d!r}"
        problem = number_problem(v)
        if problem:
            return f"parameter {k}: {problem}"
    return None


def number_problem(v) -> Optional[str]:
    """A parameter value an expression may read: a number must be finite and within the expressions'
    bound (F8, 0.5.4) - inf, nan or 1e20 would reach comparisons unchecked."""
    import math
    from .expr import MAX_VALUE
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if isinstance(v, float) and not math.isfinite(v):
        return f"{v!r} is not a finite number"
    if abs(v) > MAX_VALUE:
        return f"|{v!r}| exceeds the bound {MAX_VALUE:g}"
    return None


def build(model: Model, module_name: str) -> Dict[str, Any]:
    spec = model.spec()
    model_digest = core.digest(spec)
    spec = in_declared_order(spec)              # evaluation follows the recorded declaration order
    nodes = spec["nodes"]
    E = {}                                                   # parsed expressions, by text
    for t in [spec["arrival"]] + [v for n in nodes.values() for k, v in n.items()
                                   if k in ("expr", "init", "update", "of", "at", "after", "when", "available",
                                            "opportunity") and v is not None] + \
            [e["to"] for n in nodes.values() for e in n.get("effects", []) if "set" in e] + \
            [e["when"] for n in nodes.values() for e in n.get("effects", []) if e.get("when")] + \
            [iv["value"] for iv in spec["interventions"].values()] + [o["expr"] for o in spec["outcomes"].values()]:
        E[t] = parse(t)
    fields = fields_of(spec)
    roles = sorted({n["role"] for n in nodes.values() if n["kind"] == "action"})
    by_trigger: Dict[str, List[str]] = {}
    periodic: Dict[str, Dict] = {}
    for k, n in nodes.items():
        for t in n.get("on", []):
            if isinstance(t, dict):
                periodic[k] = t
            else:
                by_trigger.setdefault(t, []).append(k)
    hooks_by_trigger: Dict[str, List[str]] = {}
    for h, spec_h in spec["hooks"].items():
        for t in spec_h["on"]:
            hooks_by_trigger.setdefault(t, []).append(h)
    hook_fns = dict(model._hook_fns)
    conditions = {k: E[n["when"]] for k, n in nodes.items() if n["kind"] == "event" and n.get("when")}
    readers: Dict[str, List[str]] = {}                       # node -> the conditions that read it
    for c, e in conditions.items():
        for name in e.names | e.refs:
            readers.setdefault(name, []).append(c)
    hidden_keys = sorted(k for k, n in nodes.items()
                         if n["kind"] == "state" or (n["kind"] in ("baseline", "event") and not n.get("observed")))
    SCENARIO = {"name": spec["name"], "version": spec["version"], "model": spec["name"], "model_digest": model_digest,
                "compiler": COMPILER_VERSION, "params": copy.deepcopy(spec["params"]),
                "horizon_min": spec["horizon_min"]}

    def module():
        return sys.modules[module_name]

    # ------------------------------------------------------------ values and draws

    def env(state: Dict, p: Dict, extra: Optional[Dict] = None) -> Dict:
        e = dict(state["scenario"]["params"])
        e.update(index=p["index"], start=p["start"], now=state["clock"], t=state["clock"] - p["start"], via=None)
        for k, n in nodes.items():
            if n["kind"] in ("state", "baseline"):
                e[k] = p["hidden"].get(k, p["seen"].get(k))
            elif n["kind"] == "measure":
                r = p["released"].get(k)
                e[k] = r["value"] if r else None
            elif n["kind"] == "event":
                e[k] = p["hidden"].get(k, p["seen"].get(k)) is not None
            elif n["kind"] == "action":
                e[k] = p["actions"].get(k) is not None
        for f, a in fields.items():
            e[f] = (p["actions"].get(a) or {}).get(f)
        e.update(extra or {})
        return e

    def node_fn(state: Dict, p: Dict) -> Callable[[str, str], Any]:
        def f(fn: str, name: str):
            n = nodes[name]
            if fn in ("occurred", "when"):
                if n["kind"] == "event":
                    at = p["hidden"].get(name, p["seen"].get(name))
                elif n["kind"] == "action":
                    at = p["decided"].get(name)
                elif n["kind"] == "measure":
                    at = (p["released"].get(name) or {}).get("released")
                else:
                    at = p["updated"].get(name)
                return (at is not None) if fn == "occurred" else at
            if fn == "previous":
                return p["prev"].get(name)
            at = p["updated"].get(name)
            return None if at is None else state["clock"] - at
        return f

    def this_minute(p: Dict, now: int) -> None:
        if p["n"].get("minute") != now:
            p["n"] = {"minute": now, "counts": {}}

    def opportunity(state: Dict, p: Dict, mechanism: str) -> List:
        """[minute, n]: this mechanism's n-th opportunity of the subject in this minute."""
        now = state["clock"]
        this_minute(p, now)
        n = p["n"]["counts"].get(mechanism, 0)
        p["n"]["counts"][mechanism] = n + 1
        return [now, n]

    def evaluate(state: Dict, p: Dict, text: str, mechanism: str, opp, at: int, extra=None) -> Any:
        e = E[text]
        draw = (lambda site, family: core.internal(state, f"model:{mechanism}", "expr", family,
                                                   [p["id"], mechanism, opp], site, at)) if e.draws else None
        return e.evaluate(env(state, p, extra), draw, node_fn(state, p))

    def intervened(state: Dict, node: str) -> Optional[Dict]:
        name = state.get("intervention", "none")
        iv = spec["interventions"].get(name)
        if not iv or iv["node"] != node:
            return None
        if state["clock"] < iv["from"] or (iv["until"] is not None and state["clock"] >= iv["until"]):
            return None
        return iv

    def assign(state: Dict, p: Dict, node: str, text: str, opp, at: int, extra=None) -> None:
        """A state or baseline node takes a value - its equation's, or an intervention's."""
        iv = intervened(state, node)
        if iv is not None:
            value = evaluate(state, p, iv["value"], node, ["do", opp], at, extra)
        else:
            value = evaluate(state, p, text, node, opp, at, extra)
        where = "seen" if nodes[node].get("observed") else "hidden"
        old = p[where].get(node)
        if node in p["updated"]:
            p["prev"][node] = old
        p[where][node] = value
        p["updated"][node] = state["clock"]
        changed(state, p, node)

    def changed(state: Dict, p: Dict, node: str) -> None:
        for c in readers.get(node, []):
            if p["cond"].get(c, {}).get("queued") != state["clock"]:
                p["cond"].setdefault(c, {})["queued"] = state["clock"]
                core.schedule(state, state["clock"], "op", PRIORITIES["condition"], op="condition",
                              subject=p["id"], node=c)

    # ------------------------------------------------------------ triggers

    def trigger(state: Dict, p: Dict, name: str) -> None:
        """Everything that `name` triggers, queued at this minute by its priority."""
        now = state["clock"]
        for k in by_trigger.get(name, []):
            kind = nodes[k]["kind"]
            op = {"state": "update", "measure": "collect", "event": "occur", "action": "decide"}[kind]
            core.schedule(state, now, "op", PRIORITIES[op], op=op, subject=p["id"], node=k, via=name)
        for h in hooks_by_trigger.get(name, []):
            core.schedule(state, now, "op", PRIORITIES["hook"], op="hook", subject=p["id"], node=h)

    def periodic_next(state: Dict, p: Dict, k: str, g: int) -> None:
        t = periodic[k]
        at = p["start"] + t["origin"] + g * t["every"]
        if t["until"] is not None and at >= p["start"] + t["until"]:
            return
        if at <= state["scenario"]["horizon_min"]:     # the observation window is [0, H] (horizon contract 2)
            core.schedule(state, at, "op", PRIORITIES["update"] if nodes[k]["kind"] == "state" else
                          PRIORITIES[{"measure": "collect", "event": "occur", "action": "decide"}[nodes[k]["kind"]]],
                          op="periodic", subject=p["id"], node=k, g=g)

    # ------------------------------------------------------------ the contract

    def initial_state(seed: int, patients: int = spec["subjects"], intervention: str = "none",
                      scenario: Optional[Dict] = None, **params) -> Dict:
        """`params`: model parameters set for this world (an experiment's `parameters:` axes) - in the
        world's scenario (state["scenario"]["params"]), so in every transition record's scenario_hash.
        A name the model does not declare, or a value of another type, is refused."""
        if intervention != "none" and intervention not in spec["interventions"]:
            raise ValueError(f"intervention {intervention!r}: none or one of {sorted(spec['interventions'])}")
        if not isinstance(patients, int) or not 1 <= patients <= 999:
            raise ValueError(f"patients: 1..999, got {patients!r}")
        problem = parameter_problem(spec["params"], params)
        if problem:
            raise ValueError(problem)
        sc = copy.deepcopy(scenario or SCENARIO)
        sc["params"].update(params)
        state = core.new_state(seed, sc, spec["horizon_min"], intervention=intervention)
        for i in range(1, patients + 1):
            pid = _pid(i)
            p = {"id": pid, "index": i, "start": 0, "hidden": {}, "seen": {}, "released": {}, "actions": {},
                 "decided": {}, "pending": [], "prev": {}, "updated": {}, "cond": {}, "due": {}, "terminal": False,
                 "n": {}, "ops": {}}
            arrival = E[spec["arrival"]].evaluate(env(state, p), None, None)
            p["start"] = int(arrival)
            state["patients"][pid] = p
            core.schedule(state, p["start"], "op", PRIORITIES["start"], op="start", subject=pid)
        return core.first_moment(state, module())

    def start(state: Dict, p: Dict) -> None:
        now = state["clock"]
        for k, n in nodes.items():
            if n["kind"] == "baseline":
                assign(state, p, k, n["expr"], "baseline", now)
        for k, n in nodes.items():
            if n["kind"] == "state":
                assign(state, p, k, n["init"], "init", now)
        for k, n in nodes.items():
            if n["kind"] == "event" and n.get("at") is not None:
                at = p["start"] + int(evaluate(state, p, n["at"], k, "at", now))
                core.schedule(state, max(at, now), "op", PRIORITIES["occur"], op="occur", subject=p["id"], node=k)
            if n["kind"] == "event" and n.get("after") is not None:
                delay = evaluate(state, p, n["after"], k, "after", now)      # an initial condition (at = start)
                core.schedule(state, now + max(0, int(round(delay))), "op", PRIORITIES["occur"], op="occur",
                              subject=p["id"], node=k)
        for k in periodic:
            periodic_next(state, p, k, 0)
        trigger(state, p, "start")

    def handle(state: Dict, event: Dict) -> Optional[str]:
        p = state["patients"][event["subject"]]
        op, k, now = event["op"], event.get("node"), state["clock"]
        count = p["ops"].get(str(now), 0) + 1
        p["ops"] = {str(now): count}                                  # this minute only - bounded
        if count > MAX_OPS_PER_MINUTE:
            raise ModelError(f"{p['id']}: more than {MAX_OPS_PER_MINUTE} operations at minute {now} "
                             "(a same-minute cascade - declare a delay)")
        if op == "start":
            start(state, p)
            return None
        if p["terminal"] is not False and (now > p["terminal"] or op == "decide"):
            return None                       # a terminal subject: its minute's cascade ends, nothing later
        if op == "update":
            assign(state, p, k, nodes[k]["update"], opportunity(state, p, k), now, {"via": event.get("via")})
        elif op == "periodic":
            kind = nodes[k]["kind"]
            if kind == "state":
                assign(state, p, k, nodes[k]["update"], event["g"], now)
            elif kind == "measure":
                collect(state, p, k, ["g", event["g"]], "every")
            elif kind == "event":
                occur(state, p, k)
            elif kind == "action":
                periodic_next(state, p, k, event["g"] + 1)
                return decide(state, p, k)
            periodic_next(state, p, k, event["g"] + 1)
        elif op == "set":
            iv = intervened(state, k)
            if k in p["updated"]:
                p["prev"][k] = p["hidden"].get(k)
            p["hidden"][k] = event["value"] if iv is None else evaluate(state, p, iv["value"], k, ["do", now], now)
            p["updated"][k] = now
            changed(state, p, k)
        elif op == "occur":
            occur(state, p, k)
        elif op == "collect":
            collect(state, p, k, None, event.get("via"))
        elif op == "release":
            spec_k = event["specimen"]
            p["pending"] = [s for s in p["pending"] if s != spec_k]
            p["released"][k] = {"value": spec_k["value"], "collected": spec_k["collected"], "released": now}
            p["updated"][k] = now
            changed(state, p, k)
            trigger(state, p, f"released:{k}")
        elif op == "condition":
            n, c = nodes[k], p["cond"].setdefault(k, {})
            value = bool(evaluate(state, p, n["when"], k, opportunity(state, p, k), now))
            was, c["last"] = c.get("last", False), value
            if value and not was:
                fired = c.get("fired")
                if n["mode"] == "once" and fired is not None:
                    return None
                if n.get("refractory") is not None and fired is not None and now - fired < n["refractory"]:
                    return None
                c["fired"] = now
                core.schedule(state, now, "op", PRIORITIES["occur"], op="occur", subject=p["id"], node=k)
        elif op == "hook":
            hook_fns[k](state, p["id"])
        elif op == "decide":
            return decide(state, p, k)
        return None

    def occur(state: Dict, p: Dict, k: str) -> None:
        n = nodes[k]
        where = "seen" if n.get("observed") else "hidden"
        if n["mode"] == "once" and p[where].get(k) is not None and not n.get("when"):
            return
        p[where][k] = state["clock"]
        p["updated"][k] = state["clock"]
        changed(state, p, k)
        if n.get("terminal"):
            p["terminal"] = state["clock"]    # the minute it became terminal
            p["due"] = {}
        trigger(state, p, k)

    def collect(state: Dict, p: Dict, k: str, opp, via: Optional[str]) -> None:
        n, now = nodes[k], state["clock"]
        if opp is None:
            opp = evaluate(state, p, n["opportunity"], k, "opportunity", now, {"via": via}) \
                if n.get("opportunity") else opportunity(state, p, k)
            if n.get("opportunity"):
                this_minute(p, now)
                used = p["n"].setdefault("explicit", {}).setdefault(k, [])
                if opp in used:
                    raise ModelError(f"{p['id']}: two collections of {k} with the opportunity {opp} at minute {now}")
                used.append(opp)
        value = evaluate(state, p, n["of"], k, opp, now, {"via": via})
        specimen = {"value": value, "collected": now, "release": now + n["delay"]}
        p["pending"].append(specimen)
        core.schedule(state, now + n["delay"], "op", PRIORITIES["release"], op="release", subject=p["id"], node=k,
                      specimen=specimen)

    def decide(state: Dict, p: Dict, k: str) -> Optional[str]:
        """Due - unless `available=` says the action cannot be taken now: an agent is asked
        only while its choice can change something."""
        n = nodes[k]
        role = n["role"]
        if n.get("available") and not E[n["available"]].evaluate(env(state, p), None, node_fn(state, p)):
            return None
        due = p["due"].setdefault(role, [])
        if k not in due:
            due.append(k)
        return f"{role}:{role}/{p['id']}"

    def _key(key: str) -> Tuple[str, Dict]:
        w = core.who(key)
        return w["role"], w["subject"]

    def available(state: Dict, key: str) -> Dict[str, bool]:
        """Per action node of the key's role: due now and available (its `available=`)."""
        role, sid = _key(key)
        p = state["patients"][sid]
        out = {}
        for k, n in nodes.items():
            if n["kind"] != "action" or n["role"] != role:
                continue
            ok = k in p["due"].get(role, [])
            if ok and n.get("available"):
                ok = bool(E[n["available"]].evaluate(env(state, p), None, node_fn(state, p)))
            out[k] = ok
        return out

    def validate(state: Dict, key: str, action: Optional[Dict]) -> Tuple[Optional[Dict], Optional[str]]:
        if action is None:
            return action, None
        avail = available(state, key)
        role, _ = _key(key)
        for f, v in action.items():
            node = fields.get(f)
            if node is None or nodes[node]["role"] != role:
                return action, f"unknown field {f}"
            if v is not None and not avail.get(node):
                return action, f"{f}: the action {node} is not available now"
        return action, None

    def apply(state: Dict, actions: Dict[str, Optional[Dict]]) -> None:
        now = state["clock"]
        for key in sorted(actions):
            role, sid = _key(key)
            p = state["patients"][sid]
            a = actions[key] or {}
            due = list(p["due"].get(role, []))
            p["due"][role] = []
            for k in due:
                n = nodes[k]
                values = {f: a.get(f) for f in n["fields"]}
                if all(v is None for v in values.values()):
                    continue                                     # not taken (optional) or invalid
                p["actions"][k] = values
                p["decided"][k] = now
                for eff in n["effects"]:
                    if eff.get("when") and not E[eff["when"]].evaluate(env(state, p, values), None,
                                                                       node_fn(state, p)):
                        continue
                    if "set" in eff:
                        value = E[eff["to"]].evaluate(env(state, p, values), None, node_fn(state, p))
                        core.schedule(state, now + eff["delay"], "op", PRIORITIES["set"], op="set", subject=sid,
                                      node=eff["set"], value=value)
                    else:
                        core.schedule(state, now + eff["delay"], "op", PRIORITIES["occur"], op="occur",
                                      subject=sid, node=eff["fire"])
                trigger(state, p, f"decided:{k}")

    def observe(state: Dict, key: str) -> Dict:
        role, sid = _key(key)
        p = state["patients"][sid]
        seen = visible_names(spec, role)
        avail = available(state, key)
        obs = {"subject": sid, "minute": state["clock"], "since_start": state["clock"] - p["start"],
               "measurements": {k: dict(v) for k, v in sorted(p["released"].items()) if k in seen},
               "known": {k: v for k, v in sorted(p["seen"].items()) if k in seen},
               "own_actions": {k: dict(v) for k, v in sorted(p["actions"].items()) if nodes[k]["role"] == role},
               "decide": sorted(k for k, ok in avail.items() if ok)}
        return obs

    def observations(state: Dict) -> Dict[str, Dict]:
        return {k: observe(state, k) for k in state["pending"]}

    def finished(state: Dict) -> bool:
        return all(p["terminal"] is not False for p in state["patients"].values())

    def outcome(state: Dict, sid: str) -> Dict:
        p = state["patients"][sid]
        return {k: E[o_["expr"]].evaluate(env(state, p), None, node_fn(state, p))
                for k, o_ in spec["outcomes"].items()}

    def truth(state: Dict) -> Dict[str, Dict]:
        return {sid: dict(p["hidden"]) for sid, p in sorted(state["patients"].items())}

    ACTIONS = {}
    for role in roles:
        mine = {k: n for k, n in nodes.items() if n["kind"] == "action" and n["role"] == role}
        form = {}
        for k, n in mine.items():
            for f, fs in n["fields"].items():
                fs = dict(fs)
                fs.setdefault("doc", n.get("doc") or k)
                fs["optional"] = True                        # a node not due has no value
                form[f] = fs
        ACTIONS[role] = form
    WORLD = {"patients": {"type": "int", "default": spec["subjects"], "min": 1, "max": 999, "short": "p",
                          "doc": "subjects per world"}}
    if spec["interventions"]:
        WORLD["intervention"] = {"type": "str", "default": "none", "short": "do",
                                 "doc": "none or one of " + ", ".join(sorted(spec["interventions"]))}
    METRICS = {k: {kk: vv for kk, vv in o_["metric"].items() if vv is not None or kk == "better"}
               for k, o_ in spec["outcomes"].items()}

    CAST = {"bool": bool, "int": int, "float": float, "str": str}

    def declared_policy(pname: str):
        """A policy of the model (Model.policy): its fields from the role's observation only."""
        pol = spec["policies"][pname]
        role = pol["role"]
        exprs = {f: parse(t) for f, t in pol["fields"].items()}
        inputs = sorted(policy_inputs(spec, role) - POLICY_NAMES - set(spec["params"]))

        def act(obs: Dict) -> Dict:
            env = dict(spec["params"])
            env.update({n: None for n in inputs})                           # not seen yet: None
            env.update(now=obs["minute"], since_start=obs["since_start"])
            env.update({k: v["value"] for k, v in obs["measurements"].items()})
            env.update(obs["known"])
            for k, values in obs["own_actions"].items():
                env[k] = True
                env.update(values)
            out = {}
            for k in obs["decide"]:                                          # the actions available now
                for f, fs in nodes[k]["fields"].items():
                    if f in exprs:
                        v = exprs[f].evaluate(env)
                        if v is not None:
                            out[f] = CAST.get(fs.get("type"), lambda x: x)(v)
            return out
        act.__qualname__ = act.__name__ = f"declared_policy_{pname}"
        return act

    DECLARED_POLICIES: Dict[str, Dict] = {}
    for pname, pol in spec["policies"].items():
        DECLARED_POLICIES.setdefault(pol["role"], {})[pname] = declared_policy(pname)
    return {
        "SCENARIO": SCENARIO, "MODEL": spec, "MODEL_DIGEST": model_digest, "ACTIONS": ACTIONS,
        # one pending key per role and subject ({role}:{role}/{subject}): the declared maximum (planspiel.capacity)
        "MAX_PENDING": lambda state: {r: len(state["patients"]) for r in roles},
        "ROLES": {r: {"doc": f"the {r}"} for r in roles}, "DECIDES": bool(roles), "WORLD": WORLD, "METRICS": METRICS,
        "HIDDEN_KEYS": tuple(hidden_keys), "DECLARED_POLICIES": DECLARED_POLICIES,
        "REVEALING": {r: copy.deepcopy(spec.get("revealing", {})) for r in roles},
        "initial_state": initial_state, "handle": handle, "validate": validate, "apply": apply,
        "observe": observe, "observations": observations, "finished": finished, "outcome": outcome,
        "truth": truth, "available": available,
    }
