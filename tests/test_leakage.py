"""The leakage measure (planspiel.leakage) - and its own sensitivity: a
planted leak that no single field shows."""

import hashlib
import types

import pytest

pytest.importorskip("sklearn")

from planspiel import leakage  # noqa: E402
from planspiel.checks import _drive, information  # noqa: E402
from planspiel.scenarios import illness_y, policies  # noqa: E402

SEEDS = range(100)
WORLDS = [{}, {"patients": 3, "spacing_min": 0}]


def planted(base):
    """illness_y with two extra observed fields: form_a, a coin per patient;
    form_b = form_a XOR the diagnosis. Each alone is independent of the diagnosis;
    together they give it away."""
    m = types.ModuleType(base.__name__ + "_planted")
    m.__dict__.update({k: v for k, v in vars(base).items() if not k.startswith("__")})

    def observe(state, pid):
        o = base.observe(state, pid)
        coin = int(hashlib.sha256(f"{state['seed']}:{pid}".encode()).hexdigest(), 16) & 1
        return {**o, "form_a": coin, "form_b": coin ^ int(state["patients"][pid]["hidden"]["condition_present"])}

    m.observe = observe
    m.observations = lambda state: {pid: observe(state, pid) for pid in base.observations(state)}
    return m


def _result(res, target, fields, model):
    return next(r for r in res["results"]
                if r["target"] == target and r["fields"] == fields and r["model"] == model)


@pytest.fixture(scope="module")
def measured():
    return {"base": leakage.leakage(illness_y, SEEDS, WORLDS, keys=["condition_present"]),
            "planted": leakage.leakage(planted(illness_y), SEEDS, WORLDS, keys=["condition_present"])}


def test_the_one_field_check_misses_the_planted_leak():
    pairs = []
    sc = planted(illness_y)
    for seed in range(60):
        for world in WORLDS:
            for policy in policies(sc).values():
                _drive(sc, sc.initial_state(seed, **world), policy, 500, pairs)
    assert not [f for f in information(pairs, sc.REVEALING) if f["field"].startswith("form_")]


def test_the_trees_find_it_and_name_the_fields(measured):
    base = _result(measured["base"], "condition_present = True", "undeclared", "trees")
    found = _result(measured["planted"], "condition_present = True", "undeclared", "trees")
    assert base["overall"]["auroc"] < leakage.FLAG and not base["flag"]
    assert found["overall"]["auroc"] >= 0.95 and found["flag"]
    assert {d["feature"] for d in found["drivers"][:2]} == {"form_a", "form_b"}


def test_a_linear_model_cannot_see_an_interaction(measured):
    """Why both models: the XOR is invisible to logistic regression."""
    trees = _result(measured["planted"], "condition_present = True", "undeclared", "trees")["overall"]["auroc"]
    linear = _result(measured["planted"], "condition_present = True", "undeclared", "logistic")["overall"]["auroc"]
    base = _result(measured["base"], "condition_present = True", "undeclared", "logistic")["overall"]["auroc"]
    assert linear < trees - 0.15 and linear <= base + 0.03     # no gain from the planted fields


def test_training_and_evaluation_never_share_a_world(measured):
    rows = leakage.collect(illness_y, range(10), [{}], policies(illness_y))
    seeds = sorted({r["seed"] for r in rows})
    assert seeds == list(range(10))
    res = leakage.measure(rows)                     # 6 seeds train, 4 evaluate - fine if unjudged
    assert all("unjudged" in r or r["overall"]["n"] < len(rows) for r in res)


def test_declared_fields_are_removed_and_everything_is_reported(measured):
    res = measured["base"]
    allf = _result(res, "condition_present = True", "all", "trees")["overall"]["auroc"]
    undeclared = _result(res, "condition_present = True", "undeclared", "trees")["overall"]["auroc"]
    assert allf > undeclared                        # Scan 2 and Test 1 are declared
    for r in res["results"]:
        if r["model"]:
            o = r["overall"]
            assert 0 <= o["brier"] <= 1 and 0 <= o["ece"] <= 1 and o["auroc95"][0] <= o["auroc"] <= o["auroc95"][1]
    assert "relies on:" in leakage.report(measured["planted"])


def test_features():
    f = leakage.features({"patient": "p1", "symptoms": ["sign S"], "results": [{"what": "scan_2", "report": "x"}],
                          "time_h": 2.5, "procedure_b": None}, drop=["results[scan_2].report"])
    assert f == {"symptoms[*]?": 1.0, "symptoms[*]#": 1.0, "symptoms[*]=sign S": 1.0,
                 "results[scan_2].what?": 1.0, "results[scan_2].what#": 1.0, "results[scan_2].what=scan_2": 1.0,
                 "time_h?": 1.0, "time_h#": 1.0, "time_h": 2.5}


# ---------------------------------------------------------------- synthetic ground truth: the sampling unit

def _rows(n_seeds, per_seed, label_of_seed, value_of=lambda seed, i: 0.0):
    """Synthetic observations: `per_seed` per seed, the hidden flag fixed per
    seed (a world's patients share it), one observed number."""
    return [{"seed": s, "moment": 1, "role": "patient", "hidden": {"flag": label_of_seed(s), "level": value_of(s, i)},
             "observation": {"x": value_of(s, i)}}
            for s in range(n_seeds) for i in range(per_seed)]


def test_many_correlated_observations_of_few_seeds_are_not_enough():
    """3 positive seeds with 50 observations each pass an observation count of
    20 per class - but they are 3 independent worlds, not 150."""
    rows = _rows(40, 50, lambda s: s % 13 == 0, lambda s, i: float(s % 13 == 0))
    res = [r for r in leakage.measure(rows, keys=["flag"]) if r["target"] == "flag = True"]
    assert res and all(r["model"] is None for r in res)
    sup = res[0]["support"]
    assert sup["train"]["positives"] >= leakage.MIN_CLASS and sup["train"]["positive_seeds"] < leakage.MIN_SEEDS
    assert "seeds" in res[0]["unjudged"]


def test_enough_independent_seeds_are_judged_and_their_support_reported():
    rows = _rows(100, 3, lambda s: s % 2 == 0, lambda s, i: float(s % 2 == 0))
    res = [r for r in leakage.measure(rows, keys=["flag"]) if r["target"] == "flag = True" and r["model"]]
    assert res and res[0]["overall"]["auroc"] == 1.0
    assert res[0]["support"]["evaluation"] == {"observations": 120, "positives": 60, "seeds": 40,
                                               "positive_seeds": 20, "negative_seeds": 20}


def test_a_numeric_threshold_comes_from_the_training_seeds_only():
    """The evaluation seeds' values are all far above the training ones: a
    median over all rows would land among them; fitted on training it stays
    in the training range."""
    rows = _rows(100, 1, lambda s: False, lambda s, i: float(s) if s < 60 else 1000.0 + s)
    train = [r for r in rows if r["seed"] < 60]
    (t,) = [x for x in leakage.targets(train) if x["key"] == "level"]
    assert t["label"] == "level > 30.0"
    (everything,) = [x for x in leakage.targets(rows) if x["key"] == "level"]
    assert everything["label"] != t["label"]                     # what the old code did: the median of all rows
    res = [r for r in leakage.measure(rows, keys=["level"])]
    assert {r["target"] for r in res} == {"level > 30.0"}
