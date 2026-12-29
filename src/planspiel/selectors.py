"""
Agent specs and model selector identity.

An agent spec is one of:

    scan_now                        a scripted policy of the scenario
    ollama:<model>                  a model agent whose backend is Ollama (as configured on the Gleitzeit workers)
    openai:<endpoint>/<model>       a model agent whose backend is OpenAI-compatible (an endpoint alias
                                    configured on the workers)
    A>B@k                           a switch: A decides at moments 1..k, B from k+1 on
    A!k=<action as JSON>            an intervention: A everywhere, the given action at moment k+1

A model selector's identity - or its refusal - is Gleitzeit's (`gleitzeit.decisions.parse_selector`): the
provider is never guessed, an endpoint is an alias and not a URL, the model may contain further slashes.
Planspiel keeps its own syntax around a selector, so '>', '@' and '!' inside a model selector are refused as
ambiguous. Its restrictions stay: a switch between a scripted and a model agent or between two different
models, and an intervention on a model agent or a switch, are not supported.

A model agent is named by its backend's route, never by where it runs: an Ollama server can be remote and an
OpenAI-compatible one can run on the same machine; an endpoint alias (`local`, `lab`) is the operator's name.

Both model routes run through Gleitzeit's public gz.model_decision (the decision body in workflow); a selector is
never run as another route or as a script.

A scripted policy keeps its name, colon or not (0.5.4 compatibility) - in the role it is declared for: a name
matches only a policy of the role the agent is assigned to, and another role's policies have no effect. Callers
that know the scenario pass the declared names per role (`scripted`: {role: names}, or the names of the one
role). An agent given for every deciding role is resolved in each, and a refusal in any refuses it. A declared name
that is also a valid model selector is refused as ambiguous; a name that is neither is judged as a selector and
refused by Gleitzeit - never run as a script.

Gleitzeit is imported only when a model selector is judged: the simulation kernel stays free of it, and
`deterministic` needs only the syntax and the declared names.
"""
from typing import Collection, Dict, List, Mapping, Optional, Union

Declared = Union[Collection[str], Mapping[str, Collection[str]]]   # names, or names per role

FORCED = "do:"                   # an agent that answers with a given action (an intervention's moment)
RESERVED = (">", "@", "!")       # Planspiel's switch and intervention syntax


class AgentRefused(ValueError):
    """An agent spec without an identity this version can use, with the reason."""


def is_model_candidate(part: str) -> bool:
    """A part written as a model selector (provider:...): judged by Gleitzeit, never taken for a policy name."""
    return isinstance(part, str) and ":" in part and not part.startswith(FORCED)


def model_identity(part: str) -> Dict[str, Optional[str]]:
    """{kind: model, provider, endpoint, model, identity} - Gleitzeit's parse of the selector; AgentRefused
    with Gleitzeit's reason, or for Planspiel's syntax characters inside the selector."""
    from gleitzeit import decisions
    try:
        sel = decisions.parse_selector(part)
    except decisions.RequestRefused as e:
        raise AgentRefused(f"agent {part!r}: {e}") from None
    if any(c in (sel.get("model") or "") + (sel.get("endpoint") or "") for c in RESERVED):
        raise AgentRefused(f"agent {part!r}: '>', '@' and '!' belong to Planspiel's switch (A>B@k) and "
                           "intervention (A!k=<action>) syntax - not in a model selector")
    return {"kind": "model", **sel}


def _part(part: str, scripted: Collection[str] = ()) -> Dict:
    if not isinstance(part, str) or not part:
        raise AgentRefused(f"agent {part!r}: an empty agent")
    if part in scripted:
        if is_model_candidate(part):
            try:
                model_identity(part)
            except AgentRefused:
                pass                                     # not a selector: the declared policy, unambiguously
            else:
                raise AgentRefused(f"agent {part!r} is both a declared scripted policy and a model selector - "
                                   "rename the policy")
        return {"kind": "scripted", "name": part}
    if is_model_candidate(part):
        return model_identity(part)
    return {"kind": "scripted", "name": part}


def classify(spec: str, scripted: Collection[str] = ()) -> Dict:
    """{spec, form: plain | switch | intervention | forced, agents: [part]} - each part scripted
    ({kind, name}) or a model ({kind, provider, endpoint, model, identity}). AgentRefused when the spec has no
    identity or breaks Planspiel's restrictions (whatever the version can run - see run_problem)."""
    if not isinstance(spec, str) or not spec:
        raise AgentRefused(f"agent {spec!r}: an empty agent")
    if spec.startswith(FORCED):
        return {"spec": spec, "form": "forced", "agents": []}
    if "!" in spec:
        from .scenarios import intervention
        try:
            iv = intervention(spec)
        except ValueError as e:
            raise AgentRefused(str(e)) from None
        if iv is None:                                   # "!" outside the intervention form
            raise AgentRefused(f"agent {spec!r}: an intervention is A!k=<action as JSON>")
        if ">" in iv["base"] or (is_model_candidate(iv["base"]) and iv["base"] not in scripted):
            raise AgentRefused(f"agent {spec!r}: an intervention continues a scripted policy (A!k=...) - not a "
                               "model agent or a switch, yet")
        return {"spec": spec, "form": "intervention", "agents": [_part(iv["base"], scripted)], "k": iv["k"]}
    if ">" in spec:
        first, rest = spec.split(">", 1)
        then, _, at = rest.rpartition("@")
        if not then or not at.isdigit():
            raise AgentRefused(f"agent {spec!r}: a switching spec is A>B@k (k a decision moment)")
        parts = [_part(first, scripted), _part(then, scripted)]
        models = [p for p in parts if p["kind"] == "model"]
        if len(models) == 1:
            raise AgentRefused(f"agent {spec!r}: switching between a scripted and a model agent within one world "
                               "is not supported yet")
        if len(models) == 2 and models[0]["identity"] != models[1]["identity"]:
            raise AgentRefused(f"agent {spec!r}: switching between two models within one world is not supported "
                               "yet")
        return {"spec": spec, "form": "switch", "agents": parts, "k": int(at)}
    return {"spec": spec, "form": "plain", "agents": [_part(spec, scripted)]}


def run_problem(spec: str, scripted: Collection[str] = ()) -> Optional[str]:
    """Why this version cannot run the spec, or None: no identity, or a broken restriction."""
    try:
        classify(spec, scripted)
    except AgentRefused as e:
        return str(e)
    return None


def _in_role(scripted: Declared, role: Optional[str]) -> Collection[str]:
    """The names declared for one role (a mapping), or the names given (a plain collection)."""
    if isinstance(scripted, Mapping):
        return scripted.get(role, ()) if role is not None else ()
    return scripted


def served(agent, scripted: Declared) -> List:
    """(role, spec, names) for every role the agent serves: each role of a cast; an agent given for every role,
    in each declared role (a plain collection: once, without a role)."""
    if isinstance(agent, dict):
        return [(role, spec, _in_role(scripted, role)) for role, spec in agent.items()]
    if isinstance(scripted, Mapping) and scripted:
        return [(role, agent, names) for role, names in scripted.items()]
    return [(None, agent, _in_role(scripted, None))]


def cast_problems(agent, scripted: Declared = ()) -> List[str]:
    """run_problem for an agent spec or every spec of a cast {role: spec}, each in the role(s) it serves - one
    refusal in any served role refuses the request."""
    out = []
    for role, spec, names in served(agent, scripted):
        problem = run_problem(spec, names)
        if problem:
            out.append(problem + (f" (role {role!r})" if role is not None and isinstance(scripted, Mapping) else ""))
    return list(dict.fromkeys(out))


def model_of(spec: str, scripted: Collection[str] = ()) -> Optional[Dict]:
    """The model part of a spec (its first part, as the workflow decides), or None."""
    found = classify(spec, scripted)
    first = found["agents"][0] if found["agents"] else None
    return first if first and first["kind"] == "model" else None


def deterministic(agent, scripted: Declared = ()) -> bool:
    """Every agent of the spec (or cast) is a scripted policy - a fresh run must then repeat the world
    exactly. Any model agent - whatever its backend, valid or not, whatever its settings - is not assumed
    deterministic. From the syntax and the declared policy names alone: no Gleitzeit needed. Each spec is read
    with the names of the role it serves; an agent for every role is scripted only where every role declares it."""
    if isinstance(agent, dict):
        return all(deterministic(spec, _in_role(scripted, role)) for role, spec in agent.items())
    if isinstance(scripted, Mapping):
        sets = [set(v) for v in scripted.values()]
        scripted = set.intersection(*sets) if sets else set()
    for spec in [agent]:
        if spec.startswith(FORCED):
            continue
        base = spec.split("!", 1)[0] if "!" in spec else spec       # an intervention: its policy decides the rest
        parts = [base]
        if ">" in base:
            first, rest = base.split(">", 1)
            parts = [first, rest.rpartition("@")[0] or rest]
        if any(is_model_candidate(p) and p not in scripted for p in parts):
            return False
    return True
