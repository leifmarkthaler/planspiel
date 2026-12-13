"""A declarative model as native Python source, and back - without executing the source.

    to_source(spec) -> str           the model as `planspiel.model` calls (deterministic)
    from_source(text) -> (Model | None, [problems])

Reading source never imports, `exec`s or `eval`s it. It is parsed with `ast`; only this shape is
accepted:

    from planspiel.model import ...                      (names from planspiel.model only)
    M = Model(<literals>)                                 (exactly once, first)
    M.<method>(<literals>, set_/fire/every(<literals>))  (the model's own methods; not hook)
    compile_into(globals(), M)                            (optional, last; no Python policies)

Literal values are taken with ast.literal_eval; set_/fire/every are called with those literals. The
accepted calls are then made on the real Model - its constructors do every check (names, expressions
and their bounds, triggers, visibility), so no semantics is reimplemented here. Anything else is a
problem with its line and column, and the text is kept as it is.
"""
import ast
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from planspiel.model import Model, ModelError, every, fire, set_
from planspiel.model.expr import ExprError

METHODS = {"baseline", "state", "measure", "event", "action", "outcome", "intervention", "reveals", "policy"}
HELPERS = {"set_": set_, "fire": fire, "every": every}
IMPORTABLE = {"Model", "compile_into", "every", "fire", "set_"}

# ---------------------------------------------------------------- model -> source


def _lit(v: Any) -> str:
    """A Python literal for a JSON value (repr; JSON's true/false/null as Python's)."""
    return repr(v)


def _call(name: str, args: List[str], kwargs: List[Tuple[str, Any]]) -> str:
    parts = args + [f"{k}={v}" for k, v in kwargs]
    line = f"{name}({', '.join(parts)})"
    if len(line) <= 100:
        return line
    pad = " " * (len(name) + 1)
    return f"{name}(" + (",\n" + pad).join(parts) + ")"


def _trigger(t) -> str:
    if isinstance(t, dict):
        kw = [("origin", t["origin"])] + ([("until", t["until"])] if t.get("until") is not None else [])
        return _call("every", [repr(t["every"])], [(k, repr(v)) for k, v in kw if not (k == "origin" and v == 0)])
    return repr(t)


def _on(ts) -> str:
    return "[" + ", ".join(_trigger(t) for t in ts) + "]"


def _effect(e: Dict) -> str:
    kw = []
    if e.get("delay"):
        kw.append(("delay", repr(e["delay"])))
    if e.get("when") is not None:
        kw.append(("when", repr(e["when"])))
    if "set" in e:
        return _call("set_", [repr(e["set"]), repr(e["to"])], kw)
    return _call("fire", [repr(e["fire"])], kw)


def to_source(spec: Dict) -> str:
    """The canonical model as native `planspiel.model` source - its declaration order kept, defaults
    left out. Deterministic: the same spec gives the same text."""
    from planspiel.model import in_declared_order
    spec = in_declared_order(spec)
    out = ["from planspiel.model import Model, compile_into, every, fire, set_", ""]
    kw = [("version", _lit(spec["version"])), ("horizon_min", _lit(spec["horizon_min"])),
          ("subjects", _lit(spec["subjects"])), ("arrival", _lit(spec["arrival"]))]
    if spec["params"]:
        kw.append(("params", _lit(spec["params"])))
    if spec.get("doc"):
        kw.append(("doc", _lit(spec["doc"])))
    out.append("M = " + _call("Model", [_lit(spec["name"])], kw))

    def doc(n, k="doc"):
        return [("doc", _lit(n[k]))] if n.get(k) else []

    for k, n in spec["nodes"].items():
        kind = n["kind"]
        if kind == "baseline":
            kw = ([("observed", "True")] if n["observed"] else []) + \
                 ([("visible_to", _lit(n["visible_to"]))] if n["visible_to"] is not None else []) + doc(n)
            out.append(_call("M.baseline", [_lit(k), _lit(n["expr"])], kw))
        elif kind == "state":
            kw = ([("update", _lit(n["update"]))] if n["update"] is not None else []) + \
                 ([("on", _on(n["on"]))] if n["on"] else []) + doc(n)
            out.append(_call("M.state", [_lit(k)], [("init", _lit(n["init"]))] + kw))
        elif kind == "measure":
            kw = [("of", _lit(n["of"])), ("on", _on(n["on"]))] + \
                 ([("delay", _lit(n["delay"]))] if n["delay"] else []) + \
                 ([("visible_to", _lit(n["visible_to"]))] if n["visible_to"] is not None else []) + \
                 ([("opportunity", _lit(n["opportunity"]))] if n["opportunity"] is not None else []) + doc(n)
            out.append(_call("M.measure", [_lit(k)], kw))
        elif kind == "event":
            kw = [(f, _lit(n[f])) for f in ("at", "after", "when") if n[f] is not None] + \
                 ([("on", _on(n["on"]))] if n["on"] else []) + \
                 ([("mode", _lit(n["mode"]))] if n["mode"] != "once" else []) + \
                 ([("refractory", _lit(n["refractory"]))] if n["refractory"] is not None else []) + \
                 ([("terminal", "True")] if n["terminal"] else []) + \
                 ([("observed", "True")] if n["observed"] else []) + \
                 ([("visible_to", _lit(n["visible_to"]))] if n["visible_to"] is not None else []) + doc(n)
            out.append(_call("M.event", [_lit(k)], kw))
        elif kind == "action":
            kw = [("role", _lit(n["role"])), ("fields", _lit(n["fields"])), ("on", _on(n["on"]))] + \
                 ([("available", _lit(n["available"]))] if n["available"] is not None else []) + \
                 ([("effects", "[" + ", ".join(_effect(e) for e in n["effects"]) + "]")] if n["effects"] else []) + \
                 doc(n)
            out.append(_call("M.action", [_lit(k)], kw))
    for k, o in spec["outcomes"].items():
        m = o["metric"]
        kw = [("kind", _lit(m["kind"]))] + [(f, _lit(m[f])) for f in ("unit", "better") if m[f] is not None] + \
             ([("safety", "True")] if m["safety"] else []) + ([("doc", _lit(m["doc"]))] if m["doc"] != k else [])
        out.append(_call("M.outcome", [_lit(k), _lit(o["expr"])], kw))
    for k, iv in spec["interventions"].items():
        kw = [("node", _lit(iv["node"])), ("value", _lit(iv["value"]))] + \
             ([("from_min", _lit(iv["from"]))] if iv["from"] else []) + \
             ([("until_min", _lit(iv["until"]))] if iv["until"] is not None else []) + \
             ([("doc", _lit(iv["doc"]))] if iv.get("doc") else [])
        out.append(_call("M.intervention", [_lit(k)], kw))
    for node, fields in spec["revealing"].items():
        for field, reason in fields.items():
            out.append(_call("M.reveals", [_lit(node), _lit(field), _lit(reason)], []))
    for k, p in (spec.get("policies") or {}).items():
        out.append(_call("M.policy", [_lit(k), _lit(p["role"]), _lit(p["fields"])],
                         [("doc", _lit(p["doc"]))] if p.get("doc") else []))
    if spec.get("hooks"):
        out.append("# hooks (Python functions) are not part of a source view: "
                   + ", ".join(sorted(spec["hooks"])))
    out += ["", "compile_into(globals(), M)", ""]
    return "\n".join(out)


# ---------------------------------------------------------------- source -> model

class SourceProblem(ValueError):
    def __init__(self, message: str, node: Optional[ast.AST] = None):
        self.line = getattr(node, "lineno", None)
        self.col = getattr(node, "col_offset", None)
        super().__init__(f"line {self.line}, column {self.col}: {message}" if self.line else message)


def _value(node: ast.AST) -> Any:
    """A literal - or set_/fire/every called with literals (the real helpers, with those values)."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in HELPERS:
        args = [_value(a) for a in node.args]
        kwargs = {}
        for k in node.keywords:
            if k.arg is None:
                raise SourceProblem("**arguments are not supported", k)
            kwargs[k.arg] = _value(k.value)
        return HELPERS[node.func.id](*args, **kwargs)
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_value(e) for e in node.elts]
    if isinstance(node, ast.Dict):
        if any(k is None for k in node.keys):
            raise SourceProblem("**mappings are not supported", node)
        return {_value(k): _value(v) for k, v in zip(node.keys, node.values)}
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError):
        raise SourceProblem(f"only literal values here, not {ast.unparse(node)[:60]!r}", node) from None


def _args(call: ast.Call) -> Tuple[List, Dict]:
    args = [_value(a) for a in call.args]
    kwargs = {}
    for k in call.keywords:
        if k.arg is None:
            raise SourceProblem("**arguments are not supported", k)
        kwargs[k.arg] = _value(k.value)
    return args, kwargs


def from_source(text: str) -> Tuple[Optional[Model], List[str]]:
    """The Model the source describes, built through the real constructors - or None and the problems
    (with line and column). The source is never executed."""
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        return None, [f"line {e.lineno}, column {e.offset}: {e.msg}"]
    model: Optional[Model] = None
    name = None
    problems: List[str] = []
    compiled = False
    declared_at: Dict[str, int] = {}                  # an element's name -> the line declaring it
    for stmt in tree.body:
        try:
            if isinstance(stmt, ast.ImportFrom) and stmt.module == "planspiel.model" and stmt.level == 0:
                bad = [a.name for a in stmt.names if a.name not in IMPORTABLE]
                if bad:
                    raise SourceProblem(f"from planspiel.model import {', '.join(bad)} - not supported", stmt)
                continue
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                continue                                                   # a docstring
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name) \
                    and isinstance(stmt.value, ast.Call) and isinstance(stmt.value.func, ast.Name) \
                    and stmt.value.func.id == "Model":
                if model is not None:
                    raise SourceProblem("a second Model(...) - one model per source", stmt)
                args, kwargs = _args(stmt.value)
                model, name = Model(*args, **kwargs), stmt.targets[0].id
                continue
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                call = stmt.value
                if isinstance(call.func, ast.Name) and call.func.id == "compile_into":
                    if call.keywords:
                        raise SourceProblem("compile_into(..., policies=...) - Python policies are code; declare "
                                            "policies with M.policy(...)", stmt)
                    if len(call.args) != 2 or ast.unparse(call.args[0]) != "globals()" or \
                            not (isinstance(call.args[1], ast.Name) and call.args[1].id == name):
                        raise SourceProblem(f"compile_into(globals(), {name})", stmt)
                    compiled = True
                    continue
                if compiled:
                    raise SourceProblem("nothing after compile_into(...)", stmt)
                if isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name) \
                        and call.func.value.id == name and model is not None:
                    method = call.func.attr
                    if method == "hook":
                        raise SourceProblem("M.hook(...) takes a Python function - not in a source view", stmt)
                    if method not in METHODS:
                        raise SourceProblem(f"M.{method}(...) - not a model method", stmt)
                    args, kwargs = _args(call)
                    getattr(model, method)(*args, **kwargs)
                    if args and isinstance(args[0], str):
                        declared_at.setdefault(args[0], stmt.lineno)
                    continue
            raise SourceProblem(f"not supported here: {ast.unparse(stmt).splitlines()[0][:80]}", stmt)
        except SourceProblem as e:
            problems.append(str(e))
        except (ModelError, ExprError, TypeError, ValueError) as e:
            problems.append(f"line {stmt.lineno}, column {stmt.col_offset}: {e}")
    if model is None and not problems:
        problems.append("no M = Model(...)")
    if model is not None and not problems:
        for p in model.problems():
            found = sorted({line for name, line in declared_at.items()
                            if re.search(rf"(?<![\w.]){re.escape(name)}(?![\w])", p)})
            problems.append(f"line {found[0]}: {p}" if found else f"model: {p}")
    return (model if not problems else None), problems


def round_trip_problem(spec: Dict) -> Optional[str]:
    """None when to_source(spec) reads back to the same canonical model (the same digest)."""
    from planspiel import core
    model, problems = from_source(to_source(spec))
    if problems:
        return "; ".join(problems)
    return None if model.digest() == core.digest(spec) else "the source reads back to another model"


__all__ = ["from_source", "to_source", "round_trip_problem", "SourceProblem"]
