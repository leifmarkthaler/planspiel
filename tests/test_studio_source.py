"""Studio's source view: a declarative model as native Python and back - never executed
(lossless visual/source round trip)."""
import json
import os
import sys

import pytest

from planspiel import core, scenarios
from planspiel.model import Model, every, fire, set_
from planspiel.studio.source import from_source, round_trip_problem, to_source

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))


def _every_feature():
    M = Model("all", version="0.2", horizon_min=3 * 1440, subjects=4, arrival="(index - 1) * 30",
              params={"p": 0.3, "cutoff": 40, "label": "x"}, doc="every element once")
    M.baseline("sick", "bernoulli(p)", doc="hidden")
    M.baseline("age", "uniform(20, 80)", observed=True, visible_to=["clinician"])
    M.state("factor_b", init="80 if sick else 5", update="factor_b * 0.9", on=[every(60, origin=30, until=2000), "review"])
    M.measure("test_1", of="factor_b + normal(0, 2)", on=["start", every(240)], delay=45, visible_to=["clinician"],
              opportunity="0")
    M.event("review", at="120", observed=True)
    M.event("critical", when="factor_b > 150", mode="rising", refractory=60)
    M.event("visit", after="exponential(300)")
    M.event("end", on=["decided:treat"], terminal=True)
    M.action("treat", role="clinician", fields={"treatment": {"type": "bool"}, "dose": {"type": "int"}},
             on=["review"], available="not treatment",
             effects=[set_("factor_b", "factor_b / 2", delay=30, when="treatment"), fire("end", delay=60)])
    M.outcome("factor_b_end", "factor_b", kind="count", unit="mg/l", better="lower", safety=True, doc="Factor B at the end")
    M.outcome("sick", "sick", kind="truth")
    M.intervention("cure", node="sick", value="False", from_min=10, until_min=500, doc="Factor A absent")
    M.reveals("sick", "measurements.test_1.value", "Test 1 is meant to show Factor A")
    M.policy("threshold", "clinician", {"treatment": "test_1 > cutoff", "dose": "2"}, doc="a rule")
    return M


def _specs():
    import test_model_policies as tmp
    out = {"every feature": _every_feature().spec(),
           "declarative_reference": scenarios.load("declarative_reference").MODEL,
           "exposure_reference": scenarios.load("exposure_reference").MODEL,
           "declared policies": tmp._reference_with_declared_policies().spec()}
    return {k: json.loads(json.dumps(v)) for k, v in out.items()}


@pytest.mark.parametrize("name", list(_specs()))
def test_model_to_source_to_model_is_lossless(name):
    spec = _specs()[name]
    assert round_trip_problem(spec) is None
    text = to_source(spec)
    assert to_source(from_source(text)[0].spec()) == text                  # source -> model -> source


def test_the_source_is_native_and_deterministic():
    text = to_source(_every_feature().spec())
    assert text.startswith("from planspiel.model import Model, compile_into, every, fire, set_")
    assert "M.policy('threshold', 'clinician'" in text and "every(60, origin=30, until=2000)" in text
    assert text.rstrip().endswith("compile_into(globals(), M)") and text == to_source(_every_feature().spec())
    namespace = {"__name__": "_studio_source_native"}
    sys.modules["_studio_source_native"] = type(sys)("_studio_source_native")
    sys.modules["_studio_source_native"].__dict__.update(namespace)
    exec(compile(text, "<generated>", "exec"), sys.modules["_studio_source_native"].__dict__)   # the core runs it as is
    assert sys.modules.pop("_studio_source_native").MODEL_DIGEST == core.digest(_every_feature().spec())


MARK = "/tmp/planspiel-studio-source-marker"


@pytest.mark.parametrize("bad,message", [
    (f"__import__('os').system('touch {MARK}')", "not supported"),
    (f"import os\nos.system('touch {MARK}')", "not supported"),
    ("M = Model('x', version='1', horizon_min=10)\nM.state('s', init=open('/etc/passwd').read())", "only literal"),
    ("M = Model('x', version='1', horizon_min=10)\nfor i in range(3):\n    M.state(f's{i}', init='0')", "not supported"),
    ("M = Model('x', version='1', horizon_min=10)\nM.hook('h', print, on=['start'])", "Python function"),
    ("M = Model('x', version='1', horizon_min=10)\nf = lambda: 1", "not supported"),
    ("M = Model('x', version='1', horizon_min=10)\nM.__class__.__init__(M, 'y', '1', 5)", "not supported|not a model method"),
    ("M = Model('x', version='1', horizon_min=10)\ncompile_into(globals(), M, policies={'r': {'p': print}})", "Python policies"),
    ("from os import system\nM = Model('x', version='1', horizon_min=10)", "not supported"),
    ("M = Model('x', version='1', horizon_min=10)\nM.state('s', init='__import__(\"os\")')", "not allowed in a model expression|Attribute|only the functions"),
    ("M = Model('x', version='1', horizon_min=10)\nM.state('s', init='10 ** 10 ** 10')", "exceeds the bound"),
    ("M = Model('x', version='1', horizon_min=10)\nM.state('s', init='0'", "line"),
])
def test_unsupported_source_is_refused_and_never_executed(bad, message):
    if os.path.exists(MARK):
        os.remove(MARK)
    model, problems = from_source(bad)
    assert model is None and problems and any(__import__("re").search(message, p) for p in problems), problems
    assert all(p.startswith("line ") or p.startswith("model:") or p.startswith("no M") for p in problems)
    assert not os.path.exists(MARK)


def test_a_model_with_hooks_says_so_in_its_source_and_does_not_round_trip():
    M = Model("hooked", version="0.1", horizon_min=100, subjects=1)
    M.state("x", init="0")
    M.event("tick", at="10")
    M.hook("grow", print, on=["tick"])
    spec = json.loads(json.dumps(M.spec()))
    assert "# hooks (Python functions) are not part of a source view: grow" in to_source(spec)
    assert round_trip_problem(spec) == "the source reads back to another model"
