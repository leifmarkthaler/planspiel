"""The world path is the kernel of sampling protocol 2, and the rules that exist because two protocols exist
(docs/random-streams.md).

The tests of each kernel rule are in the other test_kernel_* files; this file states what holds of the package
as a whole.
"""
import hashlib
import importlib.util
import inspect
import os

import pytest

from planspiel import core, dist, identity, verify
from planspiel.model import Model, ModelError
from planspiel.model.expr import Expr


def state(seed=7):
    return {"seed": seed, "rng": {}, "clock": 0, "decisions": 0}


def here():
    return identity.engine_identity()


def interim():
    """A 0.5.5 development build before protocol 2: it wrote the field with protocol 1 (SYNTHETIC digests)."""
    return {**here(), "simulation_digest": "sha256:" + "7" * 64, "source_digest": "sha256:" + "8" * 64,
            "sampling_protocol": 1}


# ---------------------------------------------------------------- the kernel

def test_this_code_writes_protocol_2_and_reads_1_and_2():
    assert identity.SAMPLING_PROTOCOL == 2 and identity.KNOWN_PROTOCOLS == (1, 2)
    assert here()["sampling_protocol"] == 2 and identity.protocol_of(here()) == 2
    assert identity.protocol_of(interim()) == 1
    with pytest.raises(identity.ProducerRefused, match="is not one this Planspiel knows"):
        identity.protocol_of({**here(), "sampling_protocol": 3})


def test_every_uniform_is_the_midpoint_of_its_hash():
    s = state()
    a = core.draw(s, "x")
    assert a == core.midpoint_uniform(hashlib.sha256(b"7|x|0").digest()) and s["rng"] == {"x": 1}
    b = core.keyed(state(), "x", ["p1", 3])
    assert b == core.midpoint_uniform(hashlib.sha256(b"keyed|" + core.canonical([7, "x", ["p1", 3]])).digest())
    c = core.internal(state(), "x", "dist", "normal", "p1")
    assert c == core.midpoint_uniform(hashlib.sha256(b'planspiel-internal|2|[7,"x","dist","normal","p1",0,0]').digest())
    for u in (a, b, c):
        assert 2.0 ** -53 <= u <= 1 - 2.0 ** -53 and (u * 2 ** 53) % 2 == 1          # the middle of a bin, never 0 or 1


def test_the_internal_address_has_no_slot_and_three_origins():
    assert list(inspect.signature(core.internal_address).parameters) == ["seed", "stream", "origin", "family", "key", "site"]
    assert list(inspect.signature(core.internal).parameters) == ["state", "stream", "origin", "family", "key", "site", "at"]
    assert core.ORIGINS == ("dist", "expr", "arrival")
    with pytest.raises(ValueError, match="origin"):
        core.internal(state(), "x", "scenario", "normal", "p1")
    # the three domains never share a number: a raw key, a family on that key, an expression's call
    values = {core.keyed(state(), "x", "k"), core.internal(state(), "x", "dist", "uniform", "k"),
              core.internal(state(), "x", "expr", "uniform", "k"), core.internal(state(), "x", "dist", "bernoulli", "k")}
    assert len(values) == 4


def test_the_families_draw_one_uniform_at_their_own_address():
    s = state()
    assert dist.bernoulli(s, "x", 0.3, key="p1") == (core.internal(s, "x", "dist", "bernoulli", "p1") < 0.3)
    assert dist.uniform(s, "x", 1.0, 3.0, key="p1") == 1.0 + 2.0 * core.internal(s, "x", "dist", "uniform", "p1")
    assert dist.normal(s, "x", 5.0, 2.0, key="p1") == 5.0 + 2.0 * dist.normal_inverse(core.internal(s, "x", "dist", "normal", "p1"))
    assert s == state()                                             # a key changes no state
    assert core.keyed_gauss(s, "x", "p1", 5.0, 2.0) == dist.normal(s, "x", 5.0, 2.0, key="p1")
    a, b = state(), state()
    assert core.gauss(a, "v", 1.0, 2.0) == dist.normal(b, "v", 1.0, 2.0) and a["rng"] == b["rng"] == {"v": 2}
    assert core.draw(a, "v") == core.midpoint_uniform(hashlib.sha256(b"7|v|2").digest())     # the next position
    with pytest.raises(ValueError, match="sigma >= 0"):
        core.gauss(state(), "v", 0.0, -1.0)                         # accepted up to protocol 1


def test_the_normal_quantile_is_never_asked_outside_the_uniforms_range():
    for bad in (0.0, 1.0, 2.0 ** -54, 1.5, float("nan")):
        with pytest.raises(ValueError, match=r"normal: the uniform must lie in"):
            dist.normal_rule(0.0, 1.0)(bad)
        with pytest.raises(ValueError, match=r"lognormal: the uniform must lie in"):
            dist.lognormal_rule(1.0, 0.5)(bad)
    with pytest.raises(ValueError, match="uniform="):
        dist.normal(state(), "x", 0.0, 1.0, uniform=0.0)
    assert dist.normal_rule(3.0, 0.0)(0.0) == 3.0                    # sigma = 0: the centre, no quantile


def test_a_numpy_integer_is_taken_as_its_plain_value():
    numpy = pytest.importorskip("numpy")
    s = core.new_state(numpy.int64(7), {"version": "t"}, 10)
    assert s["seed"] == 7 and type(s["seed"]) is int
    for bad in (True, 7.0, "7", None):
        with pytest.raises(TypeError, match="seed"):
            core.new_state(bad, {"version": "t"}, 10)
    assert dist.uniform(state(), "x", numpy.float64(1.0), numpy.int64(3), key=1) == dist.uniform(state(), "x", 1.0, 3, key=1)
    assert dist.arrivals(state(), "a", 30, numpy.int64(0), numpy.int64(600), numpy.int64(5)) == \
        dist.arrivals(state(), "a", 30, 0, 600, 5)


def test_an_expression_names_its_draws_by_static_site():
    e = Expr("uniform(0, 1) if bernoulli(0.5) else normal(0, 1) + weibull(60, 1.5)")
    assert e.sites == [(0, "bernoulli"), (1, "uniform"), (2, "normal"), (3, "weibull")]       # the condition first
    assert e.uniforms == e.draws == 4
    asked = []
    value = e.evaluate({}, lambda site, family: asked.append((site, family)) or 0.25)
    assert asked == [(0, "bernoulli"), (1, "uniform")] and value == 0.25                      # the other branch: no draw
    assert Expr("weibull_cdf(60, 60, 1)").evaluate({}) == dist.weibull_cdf(60, 60, 1)


def test_a_random_call_in_an_opportunity_is_refused_when_the_model_is_built():
    m = Model("m", "1", horizon_min=60, subjects=1, arrival="0")
    m.state("x", init="1")
    with pytest.raises(ModelError, match="opportunity"):
        m.measure("y", of="x", on=["start"], opportunity="uniform(0, 1)")
    m.measure("y", of="x + normal(0, 1)", on=["start"], opportunity="x")                      # a draw in `of`: fine


def test_the_package_has_no_second_implementation():
    assert importlib.util.find_spec("planspiel.f2_pending") is None
    assert importlib.util.find_spec("planspiel.model.f2_pending_expr") is None
    root = os.path.dirname(core.__file__)
    for folder, _, names in os.walk(root):
        for name in names:
            if name.endswith(".py"):
                with open(os.path.join(folder, name)) as f:
                    text = f.read()
                assert "f2_pending" not in text and "ladder stage" not in text, name


# ---------------------------------------------------------------- two protocols

def test_the_three_kinds_of_producer():
    release = dict(identity.RELEASES[-1])
    assert verify.producer_kind(here()) == ("current", None)
    assert verify.producer_kind(interim()) == ("interim", None)
    assert verify.producer_kind(release) == ("release", release["version"])
    assert verify.producer_kind({"version": "0.5.5"})[0] == "unreadable"


def test_another_protocol_is_another_engine():
    assert identity.same_engine(here(), here()) is True
    assert identity.same_engine(here(), {**here(), "sampling_protocol": 1}) is False
    assert identity.same_engine(interim(), interim()) is True


def test_new_work_on_a_protocol_1_record_is_refused_before_any_draw():
    with pytest.raises(identity.ProducerRefused, match="sampling_protocol 1"):
        identity.verify_producer(interim(), "the checkpoint")
    with pytest.raises(identity.ProducerRefused, match="nothing was drawn"):
        identity.check_worker({**identity.compatibility(), "sampling_protocol": 1})
    identity.check_worker(identity.compatibility())


def test_this_codes_digest_with_protocol_1_is_a_contradiction():
    wrong = {**here(), "sampling_protocol": 1}
    assert identity.protocol_of(wrong) == 1                          # readable on its own ...
    with pytest.raises(identity.ProducerRefused, match="contradict"):
        identity.homogeneous([("r", wrong)], "analysis intake")      # ... but not as a record of this code


def test_rows_of_two_protocols_are_never_paired_or_exported_together():
    from planspiel.analysis import producer_intake
    from planspiel.dataset import export_protocol

    def row(i, engine):
        return {"id": i, "ok": True, "steps": [{"record": {"decision": 1, "engine": engine}}]}
    assert producer_intake([row("a", here()), row("b", here())]) == 2
    assert producer_intake([row("a", interim()), row("b", interim())]) == 1
    with pytest.raises(identity.ProducerRefused):
        producer_intake([row("a", here()), row("b", interim())])
    world = lambda i, engine: {"world_id": i, "steps": [("r", {"decision": 1, "engine": engine})]}     # noqa: E731
    assert export_protocol([world("a", here()), world("b", here())]) == 2
    with pytest.raises(identity.ProducerRefused):
        export_protocol([world("a", here()), world("b", interim())])
