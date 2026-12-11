"""ADEMP 2 module A (docs/validation/ademp2.md): the generators against their
truths, the missingness equations against their target rates, and - the
protocol's logical requirement - the worst/best-case bounds contain the
realized full-data sample estimand whenever they are available."""

import random

import pytest

from planspiel import stats, validation as v

DGMS = [("strong", "null"), ("strong", "rr0.5"), ("unequal", "null"), ("unequal", "rr0.5")]


@pytest.mark.parametrize("dgm,effect", DGMS)
def test_the_generators_match_their_truths(dgm, effect):
    rng = random.Random(f"test|{dgm}|{effect}")
    data = v.a_full_data(rng, dgm, effect, 20000)
    clusters = [(sum(y1 - y0 for _, y0, y1 in w), len(w)) for w in data]
    for e in ("patient_weighted", "seed_weighted"):
        se = 4 * (0.5 / sum(n for _, n in clusters)) ** 0.5 * (3 if dgm == "unequal" else 1)
        assert stats.estimate(clusters, e) == pytest.approx(v.A_TRUTH[(dgm, effect)][e], abs=se)
    pi0 = sum(y0 for w in data for _, y0, _ in w) / sum(len(w) for w in data)
    pi1 = sum(y1 for w in data for _, _, y1 in w) / sum(len(w) for w in data)
    assert (pi0, pi1) == pytest.approx(v.A_PI[(dgm, effect)], abs=0.01)
    ea = sum(sum(y1 for _, _, y1 in w) / len(w) for w in data) / len(data)
    assert ea == pytest.approx(v.A_EA[(dgm, effect)], abs=0.01)


@pytest.mark.parametrize("mech", v.A_MECHANISMS)
@pytest.mark.parametrize("q", v.A_RATES)
def test_the_missingness_is_calibrated(mech, q):
    dgm, effect = "strong", "rr0.5"
    data = v.a_full_data(random.Random("cal"), dgm, effect, 6000)
    mask = v.a_mask(random.Random(f"cal|{mech}|{q}"), data, mech, q, dgm, effect)
    arm = {0: [], 1: []}
    for s, w in enumerate(data):
        for i in range(len(w)):
            for a in (0, 1):
                arm[a].append(mask["lost"][s][a] or mask["missing"][s][i][a])
    rate = {a: sum(arm[a]) / len(arm[a]) for a in (0, 1)}
    if mech.endswith("_diff"):
        assert rate[0] == 0 and rate[1] == pytest.approx(q, abs=0.02)
    else:
        assert rate[0] == pytest.approx(q, abs=0.02) and rate[1] == pytest.approx(q, abs=0.02)


def test_mnar_and_mar_depend_on_what_they_should():
    data = v.a_full_data(random.Random("dep"), "strong", "null", 6000)
    mnar = v.a_mask(random.Random("m1"), data, "subject_mnar", 0.3, "strong", "null")
    mar = v.a_mask(random.Random("m2"), data, "subject_mar", 0.3, "strong", "null")
    def rate(mask, pick):
        cells = [mask["missing"][s][i][0] for s, w in enumerate(data) for i, t in enumerate(w) if pick(t)]
        return sum(cells) / len(cells)
    assert rate(mnar, lambda t: t[1] == 1) == pytest.approx(3 * rate(mnar, lambda t: t[1] == 0), rel=0.15)
    assert rate(mar, lambda t: t[0] == 1) == pytest.approx(3 * rate(mar, lambda t: t[0] == 0), rel=0.15)


def _analyse(data, lost=None, missing=None):
    mask = {"lost": lost or [(False, False)] * len(data),
            "missing": missing or [[(False, False)] * len(w) for w in data]}
    return v.a_analyse(data, mask, 0.05, 200, 0)


def _contains(res):
    b = res["bounds"]
    return b["lower"] - 1e-12 <= res["sample"]["patient_weighted"] <= b["upper"] + 1e-12


def test_bounds_contain_the_sample_estimand_in_the_edge_cases():
    data = [[(0, 1, 0), (1, 0, 1)], [(0, 1, 1)] * 5, [(1, 0, 0)] * 3]              # unequal clusters
    every = [[(True, True)] * len(w) for w in data]
    res = _analyse(data, missing=every)                                           # zero complete pairs
    assert res["patient_weighted"]["est"] is None and res["bounds"]["missing_values"] == 10 and _contains(res)
    one_arm = [[(False, True)] * len(w) for w in data]
    assert _contains(_analyse(data, missing=one_arm))                             # one arm missing everywhere
    res = _analyse(data, lost=[(True, False), (False, False), (False, True)])     # a world lost under one agent
    assert res["bounds"]["subjects"] == 10 and _contains(res)
    res = _analyse(data, lost=[(True, True), (False, False), (False, False)])     # lost under both: not identified
    assert res["bounds"] is None and res["lost_both"] == 1
    assert _contains(_analyse(data))                                              # nothing missing: bounds = estimate
    assert _analyse(data)["bounds"]["lower"] == pytest.approx(_analyse(data)["sample"]["patient_weighted"])


@pytest.mark.parametrize("mech", ("none",) + v.A_MECHANISMS)
def test_bounds_contain_the_sample_estimand_whenever_available(mech):
    """The protocol's logical requirement, over random data and masks of every mechanism."""
    for k in range(60):
        dgm, effect = DGMS[k % 4]
        data = v.a_full_data(random.Random(f"prop|{k}"), dgm, effect, 8)
        mask = v.a_mask(random.Random(f"prop|{mech}|{k}"), data, mech, 0.3, dgm, effect)
        res = v.a_analyse(data, mask, 0.05, 50, k)
        if res["bounds"] is not None and res["bounds"]["subjects"]:
            assert _contains(res), (mech, k)


def test_a_small_run_and_the_decisions():
    names = [n for n in v.a_settings() if n.startswith("A-unequal-rr0.5-S30-") and ("none" in n or "q0.3" in n)]
    res = v.run_ademp2a(reps=40, bootstrap=100, only=names, phase="test2a")
    assert len(res["rows"]) == 2 * len(names) == 14
    assert res["decision"]["sample_containment_defects"] == []
    pw = [r for r in res["rows"] if r["estimand"] == "patient_weighted"]
    assert all(r["bounds_sample_containment"] in (None, 1.0) for r in pw)
    sw = [r for r in res["rows"] if r["estimand"] == "seed_weighted"]
    assert all(r["bounds_available"] is None for r in sw)
    assert "Decision 1 (sample containment)" in v.ademp2a_report(res)
    assert len(v.a_settings()) == 104


def test_the_decision_rules():
    base = {"bounds_sample_containment": 1.0, "bias_flag": False, "false_superiority_flag": False,
            "mechanism": "subject_mcar", "setting": "x"}
    assert v.decide_2a([base])["verdict"].startswith("bounds contained")
    assert v.decide_2a([{**base, "bounds_sample_containment": 0.999}])["sample_containment_defects"]
    assert v.decide_2a([{**base, "bias_flag": True, "mechanism": "subject_mnar"}])["bias_warning_mechanisms"] == \
        ["subject_mnar"]


def _row(mech, bits, dgm="unequal"):
    return {"setting": f"{dgm}-{mech}", "dgm": dgm, "effect": "null", "seeds": 30, "estimand": "seed_weighted",
            "mechanism": mech, "favours": bits.count("1") / len(bits), "reps": len(bits), "favours_by_rep": bits,
            "bounds_sample_containment": None, "bias_flag": False}


LIMIT = 0.05 + 3 * (0.05 * 0.95 / 5000) ** 0.5


def test_false_superiority_is_judged_against_the_mechanisms_own_control():
    """Amendments 2 and 3: a control already above the limit is the baseline; a
    mechanism is named only above the limit and above its control, paired by repetition."""
    control = "1" * 390 + "0" * 4610                                        # 7.8 %: above the limit
    mcar = "1" * 380 + "0" * 10 + "1" * 10 + "0" * 4600                    # 7.8 %: 10 repetitions swapped
    mnar = "1" * 1500 + "0" * 3500                                         # 30 %
    d = v.decide_2a([_row("none", control), _row("subject_mcar", mcar), _row("subject_mnar_diff", mnar)], LIMIT)
    assert d["false_superiority_warning_mechanisms"] == ["subject_mnar_diff"]
    assert d["baseline_false_superiority"] == [("unequal-none", "seed_weighted", 0.078)]


def test_the_pairing_matters():
    """The same two rates: paired on shared repetitions the excess is clear;
    the independent-proportions margin (amendment 2) would have missed it."""
    control = "1" * 300 + "0" * 4700                                       # 6.0 %
    mech = "1" * 300 + "1" * 40 + "0" * 4660                               # 6.8 %: control's 300 + 40 more
    d = v.decide_2a([_row("none", control, "strong"), _row("cluster_mcar", mech, "strong")], LIMIT)
    assert d["false_superiority_warning_mechanisms"] == ["cluster_mcar"]
    pm, pc = 0.068, 0.06
    assert pm - pc < 3 * ((pm * (1 - pm) + pc * (1 - pc)) / 5000) ** 0.5   # unpaired: not named
    same = "1" * 300 + "0" * 4700
    d = v.decide_2a([_row("none", control, "strong"), _row("cluster_mcar", same, "strong")], LIMIT)
    assert d["false_superiority_warning_mechanisms"] == []                 # identical indicators: sd 0, mean 0


def test_missing_indicators_are_refused():
    r = _row("subject_mcar", "1" * 500 + "0" * 4500)
    c = _row("none", "1" * 500 + "0" * 4499)
    with pytest.raises(ValueError, match="misaligned"):
        v.decide_2a([c, r], LIMIT)


def test_the_report_lists_rare_bounds_and_the_differential_rate():
    names = [n for n in v.a_settings() if n.startswith("A-strong-null-S30-") and ("none" in n or "cluster_mcar-q0.3" in n)]
    res = v.run_ademp2a(reps=30, bootstrap=50, only=names, phase="test2a")
    assert all(len(r["favours_by_rep"]) == 30 for r in res["rows"])
    text = v.ademp2a_report(res)
    assert "fewer than half the repetitions" in text and "A-strong-null-S30-cluster_mcar-q0.3" in text
    assert "rate in the affected (agent's) arm only" in text
