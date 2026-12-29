"""Names for the kernel tests. Several test_kernel_* files call the kernel's rules by names of their own
(l4_uniform, tagged_bernoulli, windowed_arrivals, evaluate_l4, ...). This module binds each of those names to the
product's function, so that every rule the tests state is asserted on planspiel.core, planspiel.dist and
planspiel.model.expr. TEST CODE.

    kernel        the names of the kernel's functions, each bound to the product's function
    kernel_expr   the names of the expression evaluator, on Expr.evaluate, Expr.sites and expr.random_call

Setting an attribute (monkeypatch) sets it on the product module, so a test that counts or replaces a draw
replaces the product's.
"""
from planspiel import core, dist
from planspiel.model import expr as model_expr

_CORE = {"internal": "internal", "INTERNAL_PREFIX": "INTERNAL_PREFIX", "ORIGINS": "ORIGINS", "check_seed": "check_seed",
         "l4_gauss": "gauss", "l4_keyed_gauss": "keyed_gauss"}
_DIST = {"l4_uniform": "uniform", "tagged_uniform": "uniform", "l4_bernoulli": "bernoulli", "tagged_bernoulli": "bernoulli",
         "l4_exponential": "exponential", "tagged_exponential": "exponential", "l4_weibull": "weibull",
         "l4_normal": "normal", "l4_lognormal": "lognormal", "tagged_categorical": "categorical",
         "windowed_arrivals": "arrivals"}


def _internal_address(seed, stream, origin, family, key, site=0, slot=0):
    """The address of the product; its last element is always 0."""
    if type(slot) is not int or slot != 0:
        raise ValueError(f"internal address: slot must be 0, got {slot!r}")
    return core.internal_address(seed, stream, origin, family, key, site)


class _Kernel:
    def __init__(self):
        object.__setattr__(self, "_original", {})        # what a replaced name was, to put it back

    def _where(self, name):
        if name in _CORE:
            return core, _CORE[name]
        if name in _DIST:
            return dist, _DIST[name]
        if hasattr(dist, name):
            return dist, name
        if hasattr(core, name):
            return core, name
        raise AttributeError(f"the product has nothing for the test name {name!r}")

    def __getattr__(self, name):
        if name == "internal_address":
            return _internal_address
        module, attr = self._where(name)
        return getattr(module, attr)

    def __setattr__(self, name, value):
        module, attr = self._where(name)
        self._original.setdefault(name, getattr(module, attr))
        setattr(module, attr, value)

    def __delattr__(self, name):                         # how monkeypatch undoes a replacement on this object
        module, attr = self._where(name)
        if name in self._original:
            setattr(module, attr, self._original.pop(name))


class _KernelExpr:
    ExprError = model_expr.ExprError
    RANDOM_L4 = model_expr.RANDOM
    PURE_L4 = {name: model_expr.PURE[name] for name in ("weibull_cdf", "weibull_sf", "weibull_ppf")}

    @staticmethod
    def _expr(expression):
        import ast
        if isinstance(expression, model_expr.Expr):
            return expression
        if isinstance(expression, ast.AST):                     # a syntax tree the test built itself
            return model_expr.Expr(ast.unparse(expression))
        return model_expr.Expr(getattr(expression, "text", expression))

    def sites(self, expression):
        return self._expr(expression).sites

    def evaluate(self, expression, env, draw=None, node_fn=None):
        return self._expr(expression).evaluate(env, draw, node_fn)

    evaluate_l4 = evaluate

    @staticmethod
    def random_call(site, family, args, draw):
        return model_expr.random_call(family, args, lambda: draw(site, family))

    random_call_l4 = random_call


kernel = _Kernel()
kernel_expr = _KernelExpr()
