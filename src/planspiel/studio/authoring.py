"""Authoring: what the draft editor shows and does - static only (decision 0030: Studio runs no model).

The source is the single text a draft is; the visual view is the model that text describes
(studio/source.py: read with ast, never executed). A visual edit changes values in that model's
canonical spec, rebuilds it through the model's constructors (Model.from_spec - every check), and
writes the source anew (to_source). Validation is the constructors' and the model's own checks plus the
carried-model limits - no initial state, no step, no Gleitzeit run.
"""
import ast
import copy
import json
from typing import Dict, List, Optional, Tuple

from planspiel.model import Model, ModelError
from planspiel.model.expr import ExprError, parse

from .source import from_source, to_source

BLANK = '''from planspiel.model import Model, compile_into, every, fire, set_

M = Model("new_model", version="0.1.0", horizon_min=1440, subjects=10, arrival="0", params={"p_risk": 0.3})
M.baseline("at_risk", "bernoulli(p_risk)", doc="hidden")
M.event("end", at="60", terminal=True)
M.outcome("at_risk", "at_risk", kind="truth")

compile_into(globals(), M)
'''

EXPR_FIELDS = ("expr", "init", "update", "of", "at", "after", "when", "available", "opportunity")


def starting_points() -> List[Dict]:
    """A blank model, or a copy of a packaged declarative scenario (without hooks)."""
    import pkgutil
    from planspiel import scenarios
    out = [{"key": "blank", "title": "A blank declarative model"}]
    for info in pkgutil.iter_modules(scenarios.__path__):
        try:
            engine = scenarios.load(info.name)
        except Exception:                                    # noqa: BLE001 - not offered
            continue
        spec = getattr(engine, "MODEL", None)
        if spec and not spec.get("hooks"):
            python = sorted((getattr(engine, "POLICIES", {}) or {}).keys())
            note = " - its Python policies are not part of the copy" if python else ""
            out.append({"key": info.name, "title": f"A copy of {info.name}{note}"})
    return out


def starting_source(start: str) -> Tuple[str, str]:
    if start == "blank":
        return BLANK, "New model"
    if start not in {p["key"] for p in starting_points()}:
        raise ValueError(f"no starting point {start!r}")
    from planspiel import scenarios
    return to_source(scenarios.load(start).MODEL), f"Copy of {start}"


def read(source: str) -> Tuple[Optional[Model], List[str]]:
    return from_source(source)


def elements(spec: Dict) -> List[Dict]:
    """The model's editable values, in declaration order - one row per value."""
    from planspiel.model import in_declared_order
    spec = in_declared_order(spec)
    rows = [{"key": f"param:{k}", "section": "Parameters", "name": k, "field": "value", "value": json.dumps(v)}
            for k, v in spec["params"].items()]
    for k, n in spec["nodes"].items():
        for f in EXPR_FIELDS:
            if n.get(f) is not None:
                rows.append({"key": f"node:{k}:{f}", "section": n["kind"].capitalize() + "s", "name": k, "field": f,
                             "value": n[f]})
        if n["kind"] == "action":
            for i, e in enumerate(n["effects"]):
                if "set" in e:
                    rows.append({"key": f"effect:{k}:{i}", "section": "Actions", "name": k,
                                 "field": f"effect: set {e['set']} to", "value": e["to"]})
    for k, o in spec["outcomes"].items():
        rows.append({"key": f"outcome:{k}", "section": "Outcomes", "name": k, "field": o["metric"]["kind"],
                     "value": o["expr"]})
    for k, p in (spec.get("policies") or {}).items():
        for f, text in p["fields"].items():
            rows.append({"key": f"policy:{k}:{f}", "section": "Policies", "name": f"{k} ({p['role']})", "field": f,
                         "value": text})
    return rows


def summary(spec: Dict) -> Dict:
    nodes = spec["nodes"].values()
    return {"name": spec["name"], "version": spec["version"], "horizon_min": spec["horizon_min"],
            "subjects": spec["subjects"],
            "counts": {kind: sum(1 for n in nodes if n["kind"] == kind)
                       for kind in ("baseline", "state", "measure", "event", "action")},
            "roles": sorted({n["role"] for n in nodes if n["kind"] == "action"}),
            "outcomes": list(spec["outcomes"]), "policies": list(spec.get("policies") or {}),
            "interventions": list(spec["interventions"])}


def state(source: str, validated: bool = False, extra: Optional[List[str]] = None) -> Dict:
    """What the editor knows about the current text: readable or not (with the problems), the model's
    summary and editable values - and, after Validate, the carried-model limits too."""
    from planspiel import core
    from planspiel.scenarios import carried_problems
    model, problems = read(source)
    out = {"ok": model is not None, "problems": list(extra or []) + problems, "validated": validated,
           "spec": None, "rows": [], "summary": None, "digest": None}
    if model is not None:
        spec = model.spec()
        out.update(spec=spec, rows=elements(spec), summary=summary(spec), digest=core.digest(spec))
        if validated:
            limits = carried_problems(spec)
            out["problems"] += [f"carried-model limit: {p}" for p in limits]
            out["ok"] = not out["problems"]
    return out


def text_digest(text: str) -> str:
    """The editor's text as a browser holds it - newlines as \\n, one leading newline dropped (HTML drops
    it after <textarea>) - hashed: the visual view names the source its fields were built from."""
    import hashlib
    t = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    if t.startswith("\n"):
        t = t[1:]
    return "sha256:" + hashlib.sha256(t.encode()).hexdigest()


def apply_edits(source: str, form: Dict[str, str]) -> Tuple[str, List[str]]:
    """The visual edits (form fields 'e:<key>') applied to the model the source describes; the new
    source - or the old one and why not."""
    model, problems = read(source)
    if model is None:
        return source, ["the source does not read as a model - repair it in the source view first"] + problems
    spec = copy.deepcopy(model.spec())
    try:
        for name, value in form.items():
            if not name.startswith("e:"):
                continue
            key = name[2:]
            kind, _, rest = key.partition(":")
            if kind == "param":
                if rest not in spec["params"]:
                    raise ModelError(f"no parameter {rest}")
                try:
                    spec["params"][rest] = ast.literal_eval(value.strip())
                except (ValueError, SyntaxError):
                    raise ModelError(f"parameter {rest}: {value!r} is not a literal value") from None
            elif kind == "node":
                node, _, field = rest.partition(":")
                if node not in spec["nodes"] or field not in EXPR_FIELDS or spec["nodes"][node].get(field) is None:
                    raise ModelError(f"no expression {rest}")
                spec["nodes"][node][field] = parse(value).text
            elif kind == "effect":
                node, _, index = rest.partition(":")
                spec["nodes"][node]["effects"][int(index)]["to"] = parse(value).text
            elif kind == "outcome":
                spec["outcomes"][rest]["expr"] = parse(value).text
            elif kind == "policy":
                pol, _, field = rest.partition(":")
                spec["policies"][pol]["fields"][field] = parse(value).text
            else:
                raise ModelError(f"not an editable value: {key}")
        rebuilt = Model.from_spec(spec)
        invalid = rebuilt.problems()
        if invalid:
            raise ModelError("; ".join(invalid))
    except (ModelError, ExprError, KeyError, ValueError, IndexError) as exc:
        return source, [f"edit refused (the source is unchanged): {exc}"]
    return to_source(rebuilt.spec()), []
