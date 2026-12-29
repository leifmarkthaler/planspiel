"""
Answer contracts for model agents - what a model agent's answer must look like, per role, and the checks
before anything is submitted.

A model agent answers with one JSON object. Its contract comes from the scenario's declaration:

    declared form       ACTIONS[role] (planspiel.actions): its JSON Schema, from the same declaration the
                        kernel's check() uses
    legacy-actions/1    the two older built-ins without ACTIONS - illness_x and illness_y - get a
                        versioned contract of their own (below)

Five declaration states are told apart, and none of them means "any answer" for a model agent:

    none          the scenario has no ACTIONS (or None): refused, except for the two legacy built-ins
    empty         ACTIONS = {}: refused - no role is declared
    other-roles   ACTIONS declares other roles only: refused for this role
    no-fields     ACTIONS[role] = {}: a declaration error (actions.problems), refused
    declared      a form - an all-optional form is valid and accepts {}

A conditional field (`when`) is refused for model agents: its form needs if/then/else, which a model backend
cannot be sent faithfully, and no equivalent rewrite is proven. No field is dropped to make a form sendable.
Scripted policies are not affected by any of this: actions.check and validate() are unchanged.

legacy-actions/1 (model decisions only; `validate` and every scripted policy unchanged):

    shape         an object: "action" from the scenario's actions; "hours" only with "wait"; no other key
    hours         illness_x: a JSON number 1..12 - validate applies int(hours) (1.5 -> 1, 2.0 -> 2);
                  illness_y: a JSON integer 1..12 - JSON Schema's integer also admits 2.0, which validate
                  refuses (invalid parameter: wait one hour, the reason recorded)
    omitted hours schema-valid; validate applies the scenario's default (illness_x reassess_h,
                  illness_y 1) - recorded as applied, not proposed

Three different things happen to an answer, and they are reported apart:

    a schema refusal       the answer breaks the contract - a rejected decision (Gleitzeit validates)
    the kernel's ruling    a schema-valid answer the world does not allow - validate() applies "wait one
                           hour" and records the reason
    default application    validate() fills in what the answer left out (an omitted hours)

Tightenings against 0.5.4 on the model route (scripted routes unchanged):

    - a model agent on a scenario whose role has no declared form - other than the two built-ins - is
      refused before submission (0.5.4 passed any answer to the kernel)
    - hours: true is a schema refusal for illness_x (the kernel alone would apply it as 1)
    - extra keys, and hours with an action other than wait, are schema refusals (the kernel ignores them)
    - model settings are judged by Gleitzeit for the model backend's route before submission: a setting of
      the other route, or of the wrong type, is refused (0.5.4 passed them to Ollama unchecked)

The checks use Gleitzeit's public decisions.preflight with the selector string: the settings and a static form
(no enum_from) before submission, for every role the model agent serves, and the actual form an item carries
(item_problem) before its inference. Gleitzeit is imported only when a model agent is judged.
"""
import json
from typing import Any, Dict, Optional

from .actions import json_schema, spec_of

LEGACY = "legacy-actions/1"
LEGACY_HOURS = {"planspiel.scenarios.illness_x": "number", "planspiel.scenarios.illness_y": "integer"}


class ContractRefused(ValueError):
    """No contract a model agent can answer under, with the reason."""


def declaration_state(engine, role: str) -> str:
    declared = getattr(engine, "ACTIONS", None)
    if declared is None:
        return "none"
    if not declared:
        return "empty"
    if role not in declared:
        return "other-roles"
    if not declared[role]:
        return "no-fields"
    return "declared"


def legacy_schema(engine) -> Dict[str, Any]:
    """legacy-actions/1 for one of the two built-ins: wait (with optional hours) or any other action, alone."""
    hours = LEGACY_HOURS[engine.__name__]
    names = list(engine.ACTION_NAMES)
    return {"type": "object", "anyOf": [
        {"type": "object", "properties": {"action": {"const": "wait"},
                                          "hours": {"type": hours, "minimum": 1, "maximum": 12}},
         "required": ["action"], "additionalProperties": False},
        {"type": "object", "properties": {"action": {"enum": [n for n in names if n != "wait"]}},
         "required": ["action"], "additionalProperties": False}]}


def _key_of(engine, role: str) -> str:
    """A decision key of the role (for json_schema, which reads the role from a key)."""
    return f"{role}:_" if getattr(engine, "ROLES", None) else "_"


def contract(engine, role: str) -> Dict[str, Any]:
    """{name, state, static, schema} - the role's answer contract; ContractRefused with the reason.
    `static`: the form does not depend on the world's state (no enum_from), so `schema` is complete now;
    otherwise `schema` is None and each item carries its actual form."""
    state = declaration_state(engine, role)
    scenario = getattr(engine, "__name__", "?")
    if state == "none":
        if scenario in LEGACY_HOURS:
            return {"name": LEGACY, "state": state, "static": True, "schema": legacy_schema(engine)}
        raise ContractRefused(f"scenario {scenario!r} declares no ACTIONS - model agents need a declared action "
                              "form")
    if state == "empty":
        raise ContractRefused(f"scenario {scenario!r}: ACTIONS is empty - model agents need a declared action form")
    if state == "other-roles":
        raise ContractRefused(f"scenario {scenario!r} declares no action form for role {role!r} - model agents "
                              "need one")
    if state == "no-fields":
        raise ContractRefused(f"scenario {scenario!r}: ACTIONS {role} has no fields (a declaration error)")
    form = spec_of(engine, _key_of(engine, role))
    conditional = sorted(f for f, s in form.items() if s.get("when"))
    if conditional:
        raise ContractRefused(f"scenario {scenario!r}, role {role!r}: conditional fields {conditional} (when) "
                              "cannot be sent to a model backend faithfully and no equivalent rewrite is proven - "
                              "model agents are refused for this form")
    static = not any("enum_from" in s for s in form.values())
    return {"name": "declared", "state": state, "static": static,
            "schema": json_schema(engine, None, _key_of(engine, role)) if static else None}


def route_options(selector: str, options: Optional[Dict], role: Optional[str] = None) -> Optional[Dict]:
    """The settings the role's decision sends on the selector's route, resolved setting by setting
    (planspiel.settings: role, agent, flat for Ollama roles, think: false for Ollama roles). Settings are a JSON
    object or absent: anything else is refused before it is read or completed with defaults (ValueError)."""
    from planspiel.settings import resolve
    return resolve(options, role, selector)["sent"]


def preflight_problem(selector: str, schema: Dict, options: Optional[Dict] = None,
                      role: Optional[str] = None) -> Optional[str]:
    """Gleitzeit's judgement whether the form and the role's settings can be sent faithfully on the route, or
    None."""
    from gleitzeit import decisions
    from planspiel.settings import static_problem
    where = f"model agent {selector!r}" + (f", role {role!r}" if role is not None else "")
    found = static_problem(options)              # the containers, the selectors' and the flat settings
    if found:
        return f"{where}: {found}"
    try:
        sent = route_options(selector, options, role)
    except ValueError as e:
        return f"{where}: {e}"
    try:
        decisions.preflight(selector, schema, sent)
    except decisions.RequestRefused as e:
        return f"{where}: {e}"
    return None


SETTINGS_ONLY = {"type": "object"}     # a stand-in form: judges the settings alone, the actual form waits for the item


def admission_problem(engine, role: str, selector: str, options: Optional[Dict] = None) -> Optional[str]:
    """Why a model agent with this selector cannot answer for the role - before anything is submitted - or
    None. The settings are known now and always judged now; a form that depends on the world's state is judged
    per item (item_problem), and the settings meanwhile against a stand-in form (the actual form is untouched)."""
    try:
        c = contract(engine, role)
    except ContractRefused as e:
        return str(e)
    return preflight_problem(selector, c["schema"] if c["static"] else SETTINGS_ONLY, options, role)


def item_problem(engine, item: Dict, selector: str, options: Optional[Dict] = None) -> Optional[str]:
    """The actual form one due item carries (item["answer"]["schema"], else the role's contract), judged
    before its inference, or None."""
    schema = (item.get("answer") or {}).get("schema")
    if schema is None:
        try:
            schema = contract(engine, item["role"])["schema"]
        except ContractRefused as e:
            return str(e)
    return preflight_problem(selector, schema, options, item.get("role"))
