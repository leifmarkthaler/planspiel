"""Model settings bound to roles (0.5.5).

`options` - an experiment's `options:`, `run_world(options=...)`, `encounter(options=...)`, the command line's
`--options` - is one JSON object with three kinds of key:

    roles: {<role>: {<setting>: value}}     level "role":  the role's own settings
    "<selector>": {<setting>: value}         level "agent": an agent selector's settings - a key with ':'
                                                            ("ollama:<model>", "openai:<endpoint>/<model>")
    <setting>: value                         level "flat":  the 0.5.4 form - Ollama settings, for Ollama roles only

For each setting separately the first level that names it decides, in this order: role, agent, flat (Ollama roles
only), then Planspiel's default (only `think: false`, Ollama roles only); a setting no level names is not sent and
the provider's own default applies. An explicit `null` is a value of its level: the setting is not sent, and no
lower level - not even the default - fills it in; Gleitzeit omits it on the wire and records it under
`request.omitted`. An absent key inherits; `0` and `false` are values like any other.

Nothing is translated: settings are judged by Gleitzeit's public `decisions.preflight` on the route of the role they
reach (names and value types), and flat settings - Ollama's - never reach an OpenAI-compatible role (they are listed
under `not_applied` for it). A role's resolution (`resolve`) is recorded with every decision it made
(`record["agents"][actor]["settings"]`): the selector, the route, the settings sent and the level each came from.
"""
import json
from typing import Any, Dict, List, Optional

LEVELS = ("role", "agent", "flat", "default")
DEFAULT = {"ollama": {"think": False}}      # Planspiel's default, per route
SETTINGS_ONLY = {"type": "object"}          # a stand-in form: judges the settings alone

__all__ = ["LEVELS", "resolve", "plan", "problem", "static_problem", "model_assignments", "eligibility_problem",
           "same", "loads_json", "read_yaml",
           "difference", "copies_difference", "duplicate_problems"]


def _is_selector_key(key: str) -> bool:
    return ":" in key


def _shape(options: Any) -> None:
    """The containers, checked before anything is read from them or coerced (ValueError)."""
    from gleitzeit import decisions
    if options is None:
        return
    if not isinstance(options, dict):
        raise ValueError(f"options: the model settings must be a JSON object, not {json.dumps(options, default=str)}")
    for key, value in options.items():
        if not isinstance(key, str):
            raise ValueError(f"options: keys are texts, not {key!r}")
        if key == "roles":
            if not isinstance(value, dict):
                raise ValueError(f"options.roles must be a JSON object {{role: {{setting: value}}}}, not "
                                 f"{json.dumps(value, default=str)}")
            for role, own in value.items():
                if not isinstance(own, dict):
                    raise ValueError(f"options.roles[{role!r}] must be a JSON object of settings, not "
                                     f"{json.dumps(own, default=str)}")
        elif _is_selector_key(key):
            try:
                decisions.parse_selector(key)
            except decisions.RequestRefused as e:
                raise ValueError(f"options key {key!r} is not a selector: {e}")
            if not isinstance(value, dict):
                raise ValueError(f"options[{key!r}] must be a JSON object of settings for that agent, not "
                                 f"{json.dumps(value, default=str)}")


def _flat(options: Optional[Dict]) -> Dict:
    return {k: v for k, v in (options or {}).items() if k != "roles" and not _is_selector_key(k)}


def _judge(selector: str, values: Dict, where: str) -> None:
    """Gleitzeit's own judgement of the settings on the selector's route (names, types) - ValueError."""
    from gleitzeit import decisions
    try:
        decisions.preflight(selector, SETTINGS_ONLY, values or None)
    except decisions.RequestRefused as e:
        raise ValueError(f"{where}: {e}")


def static_problem(options: Any) -> Optional[str]:
    """Everything that can be judged without a role, or None: the containers; each selector's own settings on
    its route; the flat settings as Ollama settings (they are the 0.5.4 Ollama form, whatever roles they reach)."""
    try:
        _shape(options)
        for key, value in (options or {}).items():
            if key != "roles" and _is_selector_key(key):
                _judge(key, value, f"options[{key!r}]")
        flat = _flat(options)
        if flat:
            _judge("ollama:flat-settings", flat, "options (the flat 0.5.4 form - Ollama settings, for Ollama roles)")
    except ValueError as e:
        return str(e)
    return None


def resolve(options: Optional[Dict], role: Optional[str], selector: str) -> Dict[str, Any]:
    """What a model role sends, setting by setting: {selector, route, sent (None: nothing), origin {setting:
    level}, not_applied {level: [settings]}}. Resolution only - ValueError for a malformed container; the values
    are judged by Gleitzeit before submission (static_problem, contracts.preflight_problem)."""
    from gleitzeit import decisions
    _shape(options)
    try:
        route = decisions.parse_selector(selector)["provider"]
    except decisions.RequestRefused as e:
        raise ValueError(f"model agent {selector!r}: {e}")
    options = options or {}
    flat = _flat(options)
    levels = [("role", (options.get("roles") or {}).get(role) or {} if role is not None else {}),
              ("agent", options.get(selector) or {})]
    if route == "ollama":
        levels += [("flat", flat), ("default", DEFAULT["ollama"])]
    sent: Dict[str, Any] = {}
    origin: Dict[str, str] = {}
    for level, values in levels:
        for key in sorted(values):
            if key not in origin:              # the first level that names it decides - a null included
                sent[key], origin[key] = values[key], level
    not_applied = {"flat": sorted(flat)} if route != "ollama" and flat else {}
    return {"selector": selector, "route": route, "sent": sent or None, "origin": origin, "not_applied": not_applied}


def problem(options: Any, scenario: str) -> Optional[str]:
    """Why these settings cannot be used for the scenario at all - before any role is resolved - or None: a
    malformed container, settings Gleitzeit refuses for the selector or the flat form, a role under `roles` that is
    not one of the scenario's deciding roles."""
    found = static_problem(options)
    if found:
        return found
    own = (options or {}).get("roles") or {}
    if own:
        from planspiel.scenarios import deciding, load
        need = deciding(load(scenario))
        stray = [r for r in own if r not in need]
        if stray:
            return (f"options.roles: {', '.join(repr(r) for r in stray)} - not a deciding role of {scenario} "
                    f"(deciding roles: {need})")
    return None


def model_assignments(planned: List[Any], scenario: str) -> set:
    """{(role, selector)}: every model a role is assigned anywhere in a plan - a list of agents or casts (a shared
    agent serves every deciding role; both sides of a same-model switch). Specs Planspiel refuses are left to
    their own refusal."""
    from planspiel.scenarios import deciding, load
    from planspiel.selectors import AgentRefused, classify, served
    from planspiel.workflow import declared, plain_agent
    out = set()
    if not deciding(load(scenario)):           # nothing decides: a shared selector serves no role
        return out
    for agent in planned:
        for role, spec, names in served(plain_agent(agent), declared(scenario)):
            try:
                found = classify(spec, names)
            except AgentRefused:
                continue
            out |= {(role, p["identity"]) for p in found["agents"] if p["kind"] == "model"}
    return out


def eligibility_problem(options: Any, assignments: set, scenario: Optional[str] = None) -> Optional[str]:
    """Why settings would reach no model of the plan - or None: a non-empty selector block whose selector no
    role is assigned; a non-empty role block for a role no model decides in any assignment (a script always does);
    flat settings when no Ollama model is assigned; any non-empty settings in a scenario without deciding roles
    (`scenario` given). Empty blocks are left alone."""
    if not isinstance(options, dict):
        return None                            # malformed: refused by static_problem
    if scenario is not None:
        from planspiel.scenarios import deciding, load
        if not deciding(load(scenario)):
            # a named flat setting counts whatever its value - a null names it too (it would suppress sending it);
            # a block counts when it names a setting
            given = sorted(k for k, v in options.items()
                           if (k != "roles" and not _is_selector_key(k)) or (isinstance(v, dict) and v))
            if given:
                return (f"options ({', '.join(given)}): {scenario} has no deciding role - nothing decides, so model "
                        f"settings reach no model; run it without settings (empty blocks are fine)")
            return None
    selectors = sorted({s for _, s in assignments})
    model_roles = sorted({r for r, _ in assignments if r is not None})
    shown = ", ".join(selectors) if selectors else "no model is assigned"
    found: List[str] = []
    for key, value in options.items():
        if key == "roles" and isinstance(value, dict):
            for role, own in value.items():
                if own and role not in model_roles:
                    found.append(
                        f"options.roles.{role}: role {role!r} is decided by a scripted policy in every assignment of "
                        f"this plan - its settings would reach no model; give settings to a role a model decides "
                        f"({', '.join(repr(r) for r in model_roles) or 'no role is decided by a model'}) or under "
                        f"an assigned model's selector")
        elif key != "roles" and _is_selector_key(key) and value and key not in selectors:
            found.append(f"options[{key!r}]: no role is assigned the model {key!r} in this plan - its settings would "
                         f"reach no model; models assigned: {shown} - give settings under one of their selectors "
                         f"or under roles.<role>")
    flat = _flat(options)
    if flat and not any(s.startswith("ollama:") for s in selectors):
        found.append(f"options (flat: {', '.join(sorted(flat))}): the flat form is Ollama settings, for Ollama "
                     f"roles, and no Ollama model is assigned in this plan (models assigned: {shown}) - give an "
                     f"OpenAI-compatible model its settings under its selector or under roles.<role>")
    return "; ".join(found) or None


def plan(agent: Any, scenario: str, options: Optional[Dict]) -> Dict[str, Optional[Dict]]:
    """{role: resolve(...) for a model role, None for a scripted one} - what each deciding role will send; {} for a
    scenario without deciding roles (nothing decides: no role, no settings)."""
    from planspiel.scenarios import deciding, load
    from planspiel.selectors import model_of, served
    from planspiel.workflow import declared, plain_agent
    out: Dict[str, Optional[Dict]] = {}
    if not deciding(load(scenario)):
        return out
    for role, spec, names in served(plain_agent(agent), declared(scenario)):
        model = model_of(spec, names)
        out[role] = resolve(options, role, model["identity"]) if model is not None else None
    return out


# ---------------------------------------------------------------- one value per key and place in a source document

_ABSENT = object()


def same(a: Any, b: Any) -> bool:
    """One value, as validation and the wire see it: false is not 0, true is not 1, the integer 1 is not 1.0,
    null is not a value; objects are the same with their keys in any order, lists element by element."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def _shown(v: Any) -> str:
    return "(absent)" if v is _ABSENT else json.dumps(v, default=str)


def difference(where: str, key: Any, a: Any, b: Any) -> str:
    """Where two values for `key` at `where` first differ, as a sentence naming the setting and its place."""
    while isinstance(a, dict) and isinstance(b, dict):
        inner = next((k for k in list(a) + [k for k in b if k not in a]
                      if not same(a.get(k, _ABSENT), b.get(k, _ABSENT))), None)
        if inner is None:
            break
        where, key, a, b = f"{where}.{key}", inner, a.get(inner, _ABSENT), b.get(inner, _ABSENT)
    return f"{where}: two different values for {key!r}: {_shown(a)} and {_shown(b)}"


def copies_difference(a: Any, b: Any, where: str = "options") -> str:
    """Where two copies of one settings object first differ (repeated --options)."""
    if isinstance(a, dict) and isinstance(b, dict):
        key = next(k for k in list(a) + [k for k in b if k not in a] if not same(a.get(k, _ABSENT), b.get(k, _ABSENT)))
        return difference(where, key, a.get(key, _ABSENT), b.get(key, _ABSENT))
    return f"{where}: {_shown(a)} and {_shown(b)}"


class _Pairs(list):
    """A JSON object as written - its (key, value) pairs in order, a key possibly twice."""


def _merged(node: Any, where: str) -> Any:
    if isinstance(node, _Pairs):
        out: Dict[str, Any] = {}
        for key, value in node:
            value = _merged(value, f"{where}.{key}")
            if key in out and not same(out[key], value):
                raise ValueError(difference(where, key, out[key], value))
            out.setdefault(key, value)
        return out
    if isinstance(node, list):
        return [_merged(x, where) for x in node]
    return node


def loads_json(text: str, where: str = "options") -> Any:
    """Settings as JSON (the command line's `--options`): a key written twice in one object with two values is
    refused, naming the setting and its place (json.loads would keep the last silently); the same value twice -
    keys in any order - is accepted."""
    return _merged(json.loads(text, object_pairs_hook=_Pairs), where)


_MERGE = "tag:yaml.org,2002:merge"


def _is_merge(key_node) -> bool:
    """A YAML merge key by its resolved tag only: a plain << resolves to it; a quoted '<<' or "<<" and !!str << are
    ordinary keys (a role may be named "<<"), as YAML's own loader treats them."""
    return key_node.tag == _MERGE


def _contributors(node, seen=None) -> List:
    """A composed YAML mapping and every mapping merged into it - `<<: mapping`, `<<: [mappings]`, merges inside
    merge sources, aliases (the same node) - each once. Each is a place where keys are written explicitly."""
    import yaml
    seen = set() if seen is None else seen
    if not isinstance(node, yaml.MappingNode) or id(node) in seen:
        return []
    seen.add(id(node))
    out = [node]
    for key_node, value_node in node.value:
        if _is_merge(key_node):
            for source in (value_node.value if isinstance(value_node, yaml.SequenceNode) else [value_node]):
                out += _contributors(source, seen)
    return out


def _value(node) -> Any:
    import yaml
    return yaml.safe_load(yaml.serialize(node))


def duplicate_problems(node, where: str = "options", _checked=None) -> List[str]:
    """In a mapping that supplies settings (`options:` or below): a key written twice with two values in any one
    mapping that contributes to it - the mapping itself or one merged into it at any depth - then the same for every
    value. YAML's own merge rules are not conflicts: an explicit key overrides an inherited one, an earlier merge
    source wins over a later one. The refusal names the effective setting path."""
    import yaml
    checked = set() if _checked is None else _checked
    out: List[str] = []
    if not isinstance(node, yaml.MappingNode):
        return out
    for mapping in _contributors(node):
        if (id(mapping), where) in checked:
            continue
        checked.add((id(mapping), where))
        first: Dict[Any, Any] = {}
        for key_node, value_node in mapping.value:
            if _is_merge(key_node):
                continue
            key, value = key_node.value, _value(value_node)
            if key in first and not same(first[key], value):
                out.append(difference(where, key, first[key], value))
            first.setdefault(key, value)
            out += duplicate_problems(value_node, f"{where}.{key}", checked)
    return out


def nested_duplicate_problems(node, where: str, _checked=None) -> List[str]:
    """duplicate_problems for a whole structure (a continuation family): every mapping at any depth - lists
    included, each item named by its index - with the same rules: a key written twice with two values in any one
    mapping contributing to it (merge sources, merge lists, aliases) is refused, typed (false and 0 are two values);
    YAML's own overrides are not conflicts."""
    import yaml
    checked = set() if _checked is None else _checked
    out: List[str] = []
    if isinstance(node, yaml.SequenceNode):
        for i, item in enumerate(node.value):
            out += nested_duplicate_problems(item, f"{where}[{i}]", checked)
        return out
    if not isinstance(node, yaml.MappingNode):
        return out
    for mapping in _contributors(node):
        if (id(mapping), where) in checked:
            continue
        checked.add((id(mapping), where))
        first: Dict[Any, Any] = {}
        for key_node, value_node in mapping.value:
            if _is_merge(key_node):
                continue
            key, value = key_node.value, _value(value_node)
            if key in first and not same(first[key], value):
                out.append(difference(where, key, first[key], value))
            first.setdefault(key, value)
            out += nested_duplicate_problems(value_node, f"{where}.{key}", checked)
    return out


def read_yaml(text: str) -> Any:
    """An experiment as YAML - experiment files and Studio's experiment text alike. Settings written twice with
    two values are refused before either survives (ValueError): `options:` (and the decision policy's fields and a
    continuation family) given twice in the document's root or in a mapping merged into it, a key written twice
    anywhere inside a continuation family (nested_duplicate_problems), and a key written twice inside any mapping
    that supplies settings - merge sources,
    merge sequences, nested merges and aliases included (duplicate_problems). yaml.YAMLError for text that is not
    YAML."""
    import yaml
    root = yaml.compose(text or "")
    problems: List[str] = []
    checked: set = set()
    for mapping in _contributors(root):
        first: Dict[Any, Any] = {}
        for key_node, value_node in mapping.value:
            if _is_merge(key_node) or key_node.value not in ("options", "reader", "constraints", "continuations"):
                continue
            field = key_node.value             # the settings, and the decision policy's two choices
            value = _value(value_node)
            if field in first and not same(first[field], value):
                place = "at the top level" if mapping is root else "in a mapping merged into the top level"
                problems.append(f"{field} given twice {place} - " + copies_difference(first[field], value, field))
            first.setdefault(field, value)
            if field == "options":
                problems += duplicate_problems(value_node, "options", checked)
            elif field == "continuations":         # the family: every setting at every depth, lists included
                problems += nested_duplicate_problems(value_node, "continuations", checked)
    if problems:
        raise ValueError("; ".join(dict.fromkeys(problems)))
    return yaml.safe_load(text or "")
