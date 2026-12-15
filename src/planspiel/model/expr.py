"""
Expressions of a declarative model - a restricted language, parsed with
Python's `ast` and evaluated by a dedicated interpreter (never `eval`).

    parse("0.8 + 0.01 * crp") -> Expr
    Expr.names        the model names it reads (its dependencies)
    Expr.draws        how many random draws it makes (calls of normal, bernoulli, ...)
    Expr.text         its canonical text (ast.unparse - the same for "a+b" and "a + b")
    Expr.evaluate(env, draw=None) -> value

Allowed: numbers, booleans, strings (as arguments of the event functions),
names, + - * / // % **, unary - + not, and / or, comparisons (chained),
`a if c else b`, and calls of the functions below. Nothing else: no
attributes, subscripts, lambdas, comprehensions, assignments.

Bounds (deterministic, the same on every machine - decision 0029):
    MAX_NODES   syntax nodes in one expression (its complexity; evaluation is linear in it)
    MAX_VALUE   the largest magnitude of any number an evaluation reads or produces, intermediate
                results included (1e15: above any plausible quantity, and below 2**53, where floats stop
                representing whole numbers exactly); a power is refused before it is computed.
                The invariant (F8, 0.5.4): every number is finite and within MAX_VALUE - the numbers
                written in an expression (checked when it is parsed), the model's parameters (when
                declared and when a world sets them), and at run time every value read by name, every
                unary, arithmetic, function and node-function result, and the final value. Before 0.5.4
                a written number, a parameter or a value read could reach a comparison, a conditional
                or min/max unchecked (inf, nan, 1e20).
                when its result would exceed it
    arithmetic  on numbers and booleans only - text appears only as a model name in
                occurred/when/previous/elapsed; a complex result (a negative base to a fractional
                power) or a non-finite one is refused
A bound is an ExprError - at validation for a part of an expression made only of constants, at run
time otherwise (values known only during a simulation).

Functions:
    min max abs exp log sqrt floor ceil round clip(x, lo, hi)
    normal(mu, sd) lognormal(median, sigma) uniform(lo, hi) bernoulli(p)
    exponential(mean)                        random - each call is one draw (`draw`)
    occurred("event") when("event")           an event of the subject: happened? at which minute (None)
    previous("node") elapsed("node")          a node's value before its last update; minutes since it
    realized("name", "what")                  a requirement's or pathway's realized time (0.5.5; None until then)
    free("pool")                              the units of an observable pool free now (0.5.5, D28)
"""
import ast
import math
from typing import Any, Callable, Dict, List, Optional, Set

MAX_NODES = 300                                  # an expression's size bound
MAX_VALUE = 1e15                                 # the largest magnitude of any value an evaluation produces

RANDOM = {"normal", "lognormal", "uniform", "bernoulli", "exponential"}
NODE_FUNCTIONS = {"occurred", "when", "previous", "elapsed"}   # their argument is a model name (a string)
REALIZED = "realized"                     # realized("requirement or pathway", "what") - 0.5.5, two names in quotes
FREE = "free"                             # free("pool") - D28: the units of an observable pool free now
PURE = {
    "min": min, "max": max, "abs": abs,
    "exp": math.exp, "log": math.log, "sqrt": math.sqrt,
    "floor": math.floor, "ceil": math.ceil, "round": round,
    "clip": lambda x, lo, hi: max(lo, min(hi, x)),
}
FUNCTIONS = set(PURE) | RANDOM | NODE_FUNCTIONS | {REALIZED, FREE}

_BIN = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b, ast.FloorDiv: lambda a, b: a // b, ast.Mod: lambda a, b: a % b,
        ast.Pow: lambda a, b: a ** b}
_CMP = {ast.Lt: lambda a, b: a < b, ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b,
        ast.GtE: lambda a, b: a >= b, ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b}
_ALLOWED = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp, ast.Call,
            ast.Name, ast.Constant, ast.Load, ast.And, ast.Or, ast.Not, ast.USub, ast.UAdd,
            *_BIN, *_CMP)


class ExprError(ValueError):
    pass


def _number(v, what: str):
    """An operand of arithmetic: a number or a boolean - text is not (it is a model name only)."""
    if v is None or isinstance(v, (bool, int, float)):
        return v
    raise ExprError(f"{what}: arithmetic on {type(v).__name__} ({v!r:.40})")


def bounded(v, what: str):
    """Every number an evaluation produces: finite, real, |v| <= MAX_VALUE."""
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return v
    if isinstance(v, complex):
        raise ExprError(f"{what}: a complex result (a negative base to a fractional power?)")
    if isinstance(v, float) and not math.isfinite(v):
        raise ExprError(f"{what}: not a finite value ({v})")
    if isinstance(v, (int, float)) and abs(v) > MAX_VALUE:
        raise ExprError(f"{what}: |{v:.6g}| exceeds the bound {MAX_VALUE:g}")
    return v


def _power(a, b, what: str):
    """a ** b, refused before it is computed when its magnitude would exceed MAX_VALUE."""
    if a not in (0, 1, -1) and b > 0 and b * math.log10(abs(a)) > math.log10(MAX_VALUE):
        raise ExprError(f"{what}: {a!r:.20} ** {b!r:.20} exceeds the bound {MAX_VALUE:g}")
    if a == 0 and b < 0:
        raise ExprError(f"{what}: 0 to a negative power")
    return a ** b


def inverse(kind: str, u: float, u2: Optional[float], args: List[float]) -> Any:
    """A distribution applied to keyed uniforms by its inverse (Box-Muller for the normal)."""
    if kind == "uniform":
        lo, hi = args
        return lo + (hi - lo) * u
    if kind == "bernoulli":
        (p,) = args
        if not 0 <= p <= 1:
            raise ExprError(f"bernoulli: p {p} not in [0, 1]")
        return u < p
    if kind == "exponential":
        (mean,) = args
        if mean <= 0:
            raise ExprError("exponential: mean > 0")
        return -mean * math.log(1.0 - u)
    z = math.sqrt(-2 * math.log(max(u, 1e-12))) * math.cos(2 * math.pi * u2)
    if kind == "normal":
        mu, sd = args
        if sd < 0:
            raise ExprError("normal: sd >= 0")
        return mu + sd * z
    if kind == "lognormal":
        median, sigma = args
        if median <= 0:
            raise ExprError("lognormal: median > 0")
        return median * math.exp(sigma * z)
    raise ExprError(f"unknown distribution {kind}")


ARITY = {"normal": 2, "lognormal": 2, "uniform": 2, "bernoulli": 1, "exponential": 1,
         "occurred": 1, "when": 1, "previous": 1, "elapsed": 1, "clip": 3, "realized": 2, "free": 1}
UNIFORMS = {"normal": 2, "lognormal": 2, "uniform": 1, "bernoulli": 1, "exponential": 1}


class Expr:
    def __init__(self, source: str):
        if not isinstance(source, str):
            source = repr(source)            # a number or a boolean given as a value
        try:
            tree = ast.parse(source.strip(), mode="eval")
        except SyntaxError as e:
            raise ExprError(f"{source!r}: {e.msg}") from None
        count = 0
        self.names: Set[str] = set()
        self.refs: Set[str] = set()              # names given to occurred/when/previous/elapsed
        self.realized: Set[tuple] = set()        # (name, what) given to realized()
        self.frees: Set[str] = set()             # pools given to free()
        self.draws = 0
        for node in ast.walk(tree):
            count += 1
            if not isinstance(node, _ALLOWED):
                raise ExprError(f"{source!r}: {type(node).__name__} is not allowed in a model expression")
            if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float, bool, str)):
                raise ExprError(f"{source!r}: constant {node.value!r}")
            if isinstance(node, ast.Call):
                if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
                    raise ExprError(f"{source!r}: only the functions {sorted(FUNCTIONS)} may be called")
                if node.keywords:
                    raise ExprError(f"{source!r}: {node.func.id}() takes positional arguments only")
                f = node.func.id
                if f in ARITY and len(node.args) != ARITY[f]:
                    raise ExprError(f"{source!r}: {f}() takes {ARITY[f]} argument(s)")
                if f in NODE_FUNCTIONS:
                    a = node.args[0]
                    if not (isinstance(a, ast.Constant) and isinstance(a.value, str)):
                        raise ExprError(f"{source!r}: {f}() takes a model name in quotes")
                    self.refs.add(a.value)
                if f == REALIZED:
                    if not all(isinstance(a, ast.Constant) and isinstance(a.value, str) for a in node.args):
                        raise ExprError(f"{source!r}: realized() takes two names in quotes")
                    self.realized.add((node.args[0].value, node.args[1].value))
                if f == FREE:
                    if not (isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                        raise ExprError(f"{source!r}: free() takes a pool's name in quotes")
                    self.frees.add(node.args[0].value)
                if f in RANDOM:
                    self.draws += 1
        funcs = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
        self.names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and id(n) not in funcs}
        if count > MAX_NODES:
            raise ExprError(f"{source!r}: more than {MAX_NODES} syntax nodes")
        self.tree = tree
        self.text = ast.unparse(tree)
        for node in ast.walk(tree):                  # every number written in the expression (F8, 0.5.4)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
                    and not isinstance(node.value, bool):
                bounded(node.value, repr(self.text))
        self._check_constant_parts()

    def _check_constant_parts(self) -> None:
        """Validation: every part made only of constants is evaluated now, under the same bounds -
        `x + 10 ** 10 ** 10` is refused when the model is built, not when a world reaches it."""
        def constant(n) -> bool:
            return all(isinstance(m, (ast.Constant, ast.BinOp, ast.UnaryOp, ast.operator, ast.unaryop))
                       for m in ast.walk(n))
        for node in ast.walk(self.tree):
            if isinstance(node, (ast.BinOp, ast.UnaryOp)) and constant(node):
                part = Expr.__new__(Expr)
                part.text, part.tree = self.text, ast.Expression(body=node)
                try:
                    Expr.evaluate(part, {})
                except ExprError as e:
                    raise ExprError(f"{self.text!r}: {str(e).split(': ', 1)[-1]}") from None

    def __repr__(self) -> str:
        return f"Expr({self.text!r})"

    def evaluate(self, env: Dict[str, Any], draw: Optional[Callable[[int], float]] = None,
                 node_fn: Optional[Callable[[str, str], Any]] = None) -> Any:
        """`env`: name -> value; `draw(i)`: the i-th uniform of this evaluation
        (keyed by the caller); `node_fn(function, name)`: occurred/when/previous/elapsed."""
        counter = [0]

        def uni() -> float:
            if draw is None:
                raise ExprError(f"{self.text!r}: a random draw where none is allowed")
            u = draw(counter[0])
            counter[0] += 1
            return u

        def ev(n):
            if isinstance(n, ast.Expression):
                return ev(n.body)
            if isinstance(n, ast.Constant):
                return n.value
            if isinstance(n, ast.Name):
                if n.id not in env:
                    raise ExprError(f"{self.text!r}: unknown name {n.id!r}")
                return bounded(env[n.id], self.text)        # a value read: within the bound (F8, 0.5.4)
            if isinstance(n, ast.BinOp):
                a, b = _number(ev(n.left), self.text), _number(ev(n.right), self.text)
                if a is None or b is None:
                    return None                      # an unset value propagates
                if isinstance(n.op, ast.Pow):
                    return bounded(_power(a, b, self.text), self.text)
                return bounded(_BIN[type(n.op)](a, b), self.text)
            if isinstance(n, ast.UnaryOp):
                v = ev(n.operand)
                if isinstance(n.op, ast.Not):
                    return not v
                v = _number(v, self.text)
                if v is None:
                    return None
                return bounded(-v if isinstance(n.op, ast.USub) else +v, self.text)
            if isinstance(n, ast.BoolOp):
                if isinstance(n.op, ast.And):
                    v = True
                    for x in n.values:
                        v = ev(x)
                        if not v:
                            return v
                    return v
                v = False
                for x in n.values:
                    v = ev(x)
                    if v:
                        return v
                return v
            if isinstance(n, ast.Compare):
                left = ev(n.left)
                for op, right in zip(n.ops, n.comparators):
                    r = ev(right)
                    if left is None or r is None:
                        return False if not isinstance(op, ast.NotEq) else (left is not r)
                    if not _CMP[type(op)](left, r):
                        return False
                    left = r
                return True
            if isinstance(n, ast.IfExp):
                return ev(n.body) if ev(n.test) else ev(n.orelse)
            if isinstance(n, ast.Call):
                f = n.func.id
                if f in NODE_FUNCTIONS:
                    if node_fn is None:
                        raise ExprError(f"{self.text!r}: {f}() is not available here")
                    return bounded(node_fn(f, n.args[0].value), self.text)
                if f == REALIZED:
                    if node_fn is None:
                        raise ExprError(f"{self.text!r}: realized() is not available here")
                    return bounded(node_fn(f, n.args[0].value, n.args[1].value), self.text)
                if f == FREE:
                    if node_fn is None:
                        raise ExprError(f"{self.text!r}: free() is not available here")
                    return bounded(node_fn(f, n.args[0].value), self.text)
                args = [ev(a) for a in n.args]
                if f in RANDOM:
                    u = uni()
                    u2 = uni() if UNIFORMS[f] == 2 else None
                    if any(a is None for a in args):
                        return None
                    return bounded(inverse(f, u, u2, [_number(a, self.text) for a in args]), self.text)
                if any(a is None for a in args):
                    return None
                return bounded(PURE[f](*[_number(a, self.text) for a in args]), self.text)
            raise ExprError(f"{self.text!r}: cannot evaluate {type(n).__name__}")

        try:
            value = ev(self.tree)
        except ExprError:
            raise
        except (ArithmeticError, ValueError, TypeError) as e:
            raise ExprError(f"{self.text!r}: {type(e).__name__}: {e}") from None
        return bounded(value, self.text)

    @property
    def uniforms(self) -> int:
        """Uniforms one evaluation takes at most (a normal takes two)."""
        return sum(UNIFORMS[n.func.id] for n in ast.walk(self.tree)
                   if isinstance(n, ast.Call) and n.func.id in RANDOM)


def parse(source) -> Expr:
    return source if isinstance(source, Expr) else Expr(source)
