"""
Action schemas - what an action of a role looks like, declared once.

A scenario may declare ACTIONS = {role: {field: spec}}; a scenario with one
role uses that role's name (scenarios.roles - "patient" without ROLES). A
field's spec:

    {"enum": [values]}                        one of these
    {"enum_from": "hospitals"}                one of the scenario's choices(state, key, "hospitals")
    {"type": "int" | "number" | "bool" | "str", "min": .., "max": ..}
    "when": {"action": "wait"}                only (and then required) when another field has that value
    "optional": True                          may be left out
    "doc": "..."                              for the answer format

From the declaration:

    check(engine, state, key, action) -> (action, problem)    the form, before validate()
    json_schema(engine, state, key) -> JSON Schema            for Gleitzeit (gz.validate_json)
    answer_format(engine, state, key) -> text                 the answer instructions in a prompt

check() is strict: an unknown field, a missing one, a value outside its enum
or range is a problem - recorded as invalid, never repaired. The scenario's
validate() then sees only well-formed actions and checks the world's rules
(air transport in a storm, a referral without the finding it needs).
"""
import json
import math
from typing import Any, Dict, List, Optional, Tuple

from . import core

TYPES = {"int": int, "number": (int, float), "bool": bool, "str": str}
SPEC_KEYS = {"enum", "enum_from", "type", "min", "max", "when", "optional", "doc"}


def spec_of(engine, key: str) -> Optional[Dict[str, Dict]]:
    """The action spec of the key's role, or None (the scenario declares none)."""
    declared = getattr(engine, "ACTIONS", None)
    if not declared:
        return None
    return declared.get(core.who(key, engine)["role"])


def _choices(engine, state: Dict, key: str, field: str, spec: Dict) -> Optional[List]:
    if "enum" in spec:
        return list(spec["enum"])
    if "enum_from" in spec:
        return list(engine.choices(state, key, spec["enum_from"]))
    return None


def _same(a: Any, b: Any) -> bool:
    """Equal as JSON values: a boolean is never a number (in Python True == 1;
    in JSON Schema's enum and const it is not)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    return a == b


def _applies(spec: Dict, action: Dict) -> bool:
    """The field's `when` holds: each named field is present with that value
    (a missing discriminator: the field does not apply)."""
    return all(f in action and _same(action[f], v) for f, v in (spec.get("when") or {}).items())


def check(engine, state: Dict, key: str, action: Any) -> Tuple[Optional[Dict], Optional[str]]:
    spec = spec_of(engine, key)
    if spec is None:
        return action, None
    if not isinstance(action, dict):
        return None, "not an object"
    unknown = sorted(f for f in action if f not in spec)
    if unknown:
        return None, f"unknown field {unknown[0]!r}"
    out = {}
    for field, s in spec.items():
        applies = _applies(s, action)
        if field not in action:
            if applies and not s.get("optional"):
                return None, f"missing {field!r}"
            continue
        if not applies:
            return None, f"{field!r} only when {s['when']}"
        value = action[field]
        choices = _choices(engine, state, key, field, s)
        if choices is not None and not any(_same(value, c) for c in choices):
            return None, f"{field!r}: not one of {choices}"
        if "type" in s:
            if not isinstance(value, TYPES[s["type"]]) or (s["type"] != "bool" and isinstance(value, bool)):
                return None, f"{field!r}: not {s['type']}"
            if isinstance(value, float) and not math.isfinite(value):
                return None, f"{field!r}: not a finite number"
            if "min" in s and value < s["min"] or "max" in s and value > s["max"]:
                return None, f"{field!r}: outside [{s.get('min')}, {s.get('max')}]"
        out[field] = value
    return out, None


def json_schema(engine, state: Dict, key: str) -> Optional[Dict]:
    """The role's actions as a JSON Schema (draft 2020-12) that accepts what
    check() accepts: a field with `when` is required (unless optional) when
    each named field is present with that value, and forbidden otherwise
    (if / then / else - the discriminator must be present for `if` to hold).

    What check() adds: non-finite numbers (NaN, Infinity - not JSON) are
    refused. The schema travels with the agent's item (item["answer"]["schema"])
    for gz.validate_json or a provider's structured output; the model call
    itself (workflow.model_decision) asks Ollama only for JSON (format="json")
    and gets the answer format as text - the kernel's check() is what counts."""
    spec = spec_of(engine, key)
    if spec is None:
        return None
    props, required = {}, []
    for field, s in spec.items():
        p: Dict[str, Any] = {}
        choices = _choices(engine, state, key, field, s)
        if choices is not None:
            p["enum"] = choices
        if "type" in s:
            p["type"] = {"int": "integer", "number": "number", "bool": "boolean", "str": "string"}[s["type"]]
            if "min" in s:
                p["minimum"] = s["min"]
            if "max" in s:
                p["maximum"] = s["max"]
        if s.get("doc") or s.get("when"):
            p["description"] = " ".join(x for x in (s.get("doc"), f"only when {s['when']}" if s.get("when") else None)
                                        if x)
        props[field] = p
        if not s.get("optional") and not s.get("when"):
            required.append(field)
    schema = {"type": "object", "properties": props, "required": required, "additionalProperties": False}
    conditions = []
    for field, s in spec.items():
        when = s.get("when")
        if not when:
            continue
        cond: Dict[str, Any] = {"if": {"properties": {f: {"const": v} for f, v in when.items()},
                                       "required": sorted(when)},
                                "else": {"not": {"required": [field]}}}
        if not s.get("optional"):
            cond["then"] = {"required": [field]}
        conditions.append(cond)
    if conditions:
        schema["allOf"] = conditions
    return schema


def answer_format(engine, state: Dict, key: str) -> Optional[str]:
    """The answer instructions for a model's prompt - from the same declaration
    as the check, so the two cannot disagree."""
    spec = spec_of(engine, key)
    if spec is None:
        return None
    lines = ["Answer with one JSON object only, with these fields:"]
    for field, s in spec.items():
        choices = _choices(engine, state, key, field, s)
        what = (" | ".join(json.dumps(c) for c in choices) if choices is not None
                else s.get("type", "value") + (f" from {s['min']}" if "min" in s else "")
                + (f" to {s['max']}" if "max" in s else ""))
        cond = f" (only when {', '.join(f'{k} is {json.dumps(v)}' for k, v in s['when'].items())})" if s.get("when") else ""
        opt = " (optional)" if s.get("optional") else ""
        doc = f" - {s['doc']}" if s.get("doc") else ""
        lines.append(f'  "{field}": {what}{cond}{opt}{doc}')
    return "\n".join(lines)


def problems(engine) -> List[str]:
    """What is wrong with a scenario's ACTIONS declaration."""
    from .scenarios import roles
    declared = getattr(engine, "ACTIONS", None)
    if declared is None:
        return []
    out = []
    known_roles = roles(engine)
    for role, spec in declared.items():
        if role not in known_roles:
            out.append(f"ACTIONS: {role!r} is not a role ({sorted(known_roles)})")
            continue
        if not spec:
            out.append(f"ACTIONS {role}: no fields")
        for field, s in spec.items():
            extra = set(s) - SPEC_KEYS
            if extra:
                out.append(f"ACTIONS {role}.{field}: unknown {sorted(extra)}")
            if sum(k in s for k in ("enum", "enum_from", "type")) != 1:
                out.append(f"ACTIONS {role}.{field}: exactly one of enum, enum_from, type")
            if "enum" in s and not s["enum"]:
                out.append(f"ACTIONS {role}.{field}: an empty enum")
            if "type" in s and s["type"] not in TYPES:
                out.append(f"ACTIONS {role}.{field}: type one of {sorted(TYPES)}")
            if "enum_from" in s and not hasattr(engine, "choices"):
                out.append(f"ACTIONS {role}.{field}: enum_from needs choices(state, key, name)")
            for f in (s.get("when") or {}):
                if f not in spec:
                    out.append(f"ACTIONS {role}.{field}: when names an unknown field {f!r}")
    return out
