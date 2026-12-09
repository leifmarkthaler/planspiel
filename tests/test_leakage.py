"""The leakage measure (planspiel.leakage) - and its own sensitivity: a
planted leak that no single field shows."""

import hashlib
import types

import pytest

pytest.importorskip("sklearn")

from planspiel import leakage  # noqa: E402
from planspiel.checks import _drive, information  # noqa: E402
from planspiel.scenarios import cauda_equina, policies  # noqa: E402

SEEDS = range(100)
WORLDS = [{}, {"patients": 3, "spacing_min": 0}]


def planted(base):
    """cauda_equina with two extra observed fields: form_a, a coin per patient;
    form_b = form_a XOR ces. Each alone is independent of the diagnosis;
    together they give it away."""
    m = types.ModuleType(base.__name__ + "_planted")
    m.__dict__.update({k: v for k, v in vars(base).items() if not k.startswith("__")})

    def observe(state, pid):
        o = base.observe(state, pid)
        coin = int(hashlib.sha256(f"{state['seed']}:{pid}".encode()).hexdigest(), 16) & 1
        return {**o, "form_a": coin, "form_b": coin ^ int(state["patients"][pid]["hidden"]["ces"])}

    m.observe = observe
    m.observations = lambda state: {pid: observe(state, pid) for pid in base.observations(state)}
    return m


def _result(res, target, fields, model):
    return next(r for r in res["results"]
                if r["target"] == target and r["fields"] == fields and r["model"] == model)


@pytest.fixture(scope="module")
def measured():
    return {"base": leakage.leakage(cauda_equina, SEEDS, WORLDS, keys=["ces"]),
            "planted": leakage.leakage(planted(cauda_equina), SEEDS, WORLDS, keys=["ces"])}


def test_the_one_field_check_misses_the_planted_leak():
    pairs = []
    sc = planted(cauda_equina)
    for seed in range(60):
        for world in WORLDS:
            for policy in policies(sc).values():
                _drive(sc, sc.initial_state(seed, **world), policy, 500, pairs)
    assert not [f for f in information(pairs, sc.REVEALING) if f["field"].startswith("form_")]


def test_the_trees_find_it_and_name_the_fields(measured):
    base = _result(measured["base"], "ces = True", "undeclared", "trees")
    found = _result(measured["planted"], "ces = True", "undeclared", "trees")
    assert base["overall"]["auroc"] < leakage.FLAG and not base["flag"]
    assert found["overall"]["auroc"] >= 0.95 and found["flag"]
    assert {d["feature"] for d in found["drivers"][:2]} == {"form_a", "form_b"}


def test_a_linear_model_cannot_see_an_interaction(measured):
    """Why both models: the XOR is invisible to logistic regression."""
    trees = _result(measured["planted"], "ces = True", "undeclared", "trees")["overall"]["auroc"]
    linear = _result(measured["planted"], "ces = True", "undeclared", "logistic")["overall"]["auroc"]
    base = _result(measured["base"], "ces = True", "undeclared", "logistic")["overall"]["auroc"]
    assert linear < trees - 0.15 and linear <= base + 0.03     # no gain from the planted fields


def test_training_and_evaluation_never_share_a_world(measured):
    rows = leakage.collect(cauda_equina, range(10), [{}], policies(cauda_equina))
    seeds = sorted({r["seed"] for r in rows})
    assert seeds == list(range(10))
    res = leakage.measure(rows)                     # 6 seeds train, 4 evaluate - fine if unjudged
    assert all("unjudged" in r or r["overall"]["n"] < len(rows) for r in res)


def test_declared_fields_are_removed_and_everything_is_reported(measured):
    res = measured["base"]
    allf = _result(res, "ces = True", "all", "trees")["overall"]["auroc"]
    undeclared = _result(res, "ces = True", "undeclared", "trees")["overall"]["auroc"]
    assert allf > undeclared                        # the MRI and the bladder scan are declared
    for r in res["results"]:
        if r["model"]:
            o = r["overall"]
            assert 0 <= o["brier"] <= 1 and 0 <= o["ece"] <= 1 and o["auroc95"][0] <= o["auroc"] <= o["auroc95"][1]
    assert "relies on:" in leakage.report(measured["planted"])


def test_features():
    f = leakage.features({"patient": "p1", "symptoms": ["saddle numbness"], "results": [{"what": "mri", "report": "x"}],
                          "time_h": 2.5, "surgery": None}, drop=["results[mri].report"])
    assert f == {"symptoms[*]?": 1.0, "symptoms[*]#": 1.0, "symptoms[*]=saddle numbness": 1.0,
                 "results[mri].what?": 1.0, "results[mri].what#": 1.0, "results[mri].what=mri": 1.0,
                 "time_h?": 1.0, "time_h#": 1.0, "time_h": 2.5}
