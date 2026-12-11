"""Temporal integrity verification (0.3.0): draws with an effective time (`at=`),
the future-perturbation check, its coverage, and its negative controls - a
planted leak must be found, an honest forecast must pass."""
import sys
import types

from planspiel import core, dist
from planspiel.checks import check_scenario, temporal_integrity, temporal_report
from planspiel.scenarios import causal_reference, load


def _variant(name, **overrides):
    """causal_reference with some functions replaced - its initial_state runs the
    first moment with the variant's handle, not the original's."""
    m = types.ModuleType(name)
    m.__dict__.update({k: getattr(causal_reference, k) for k in dir(causal_reference) if not k.startswith("__")})
    m.__dict__.update(overrides)

    def initial_state(seed, patients=10, noise="keyed", scenario=None):
        sc = dict(scenario or causal_reference.SCENARIO)
        state = core.new_state(seed, sc, (patients + 1) * sc["arrival_every_min"], noise=noise)
        for i in range(1, patients + 1):
            pid = causal_reference._pid(i)
            state["patients"][pid] = {"id": pid, "index": i, "x": None, "treated": None, "monitored": False,
                                      "hidden": {}, "adverse": None}
            core.schedule(state, (i - 1) * sc["arrival_every_min"], "arrival", priority=0, patient=pid)
        return core.first_moment(state, m)
    m.initial_state = initial_state
    sys.modules[name] = m
    return m


def test_at_is_metadata_values_are_unchanged_without_the_check():
    s = core.new_state(3, {"version": "t"}, 100)
    assert core.keyed(s, "w", 7) == core.keyed(s, "w", 7, at=500)
    assert core.keyed_gauss(s, "w", 7) == core.keyed_gauss(s, "w", 7, at=500)
    a, b = core.new_state(3, {"version": "t"}, 100), core.new_state(3, {"version": "t"}, 100)
    assert core.draw(a, "x") == core.draw(b, "x", at=99) and a["rng"] == b["rng"]
    assert dist.normal(s, "n", 0, 1, key=1) == dist.normal(s, "n", 0, 1, key=1, at=10)
    assert dist.arrivals(s, "arr", 2.0, 0, 600) == dist.arrivals(core.new_state(3, {"version": "t"}, 100), "arr",
                                                                 2.0, 0, 600)


def test_the_perturbation_replaces_only_draws_after_the_cut():
    s = core.new_state(3, {"version": "t"}, 100)
    early, late, undeclared = core.keyed(s, "w", 1, at=10), core.keyed(s, "w", 2, at=90), core.keyed(s, "w", 3)
    with core.perturb_future(50) as cov:
        assert core.keyed(s, "w", 1, at=10) == early            # effective before the cut: kept
        assert core.keyed(s, "w", 2, at=90) != late             # after the cut: replaced
        assert core.keyed(s, "w", 3) == undeclared              # undeclared, drawn at clock 0: kept
        s["clock"], s["decisions"] = 60, 1
        assert core.keyed(s, "w", 3) != undeclared              # undeclared, drawn at 60 > 50: replaced
    assert cov["w"] == {"perturbed": 2, "kept": 2, "undeclared_setup": 1, "undeclared_later": 1}
    assert core.keyed(s, "w", 2, at=90) == late                 # outside the block: as before


def test_the_packaged_scenarios_pass_or_say_what_was_not_tested():
    for name, worlds in [("causal_reference", None), ("triage_desk", None), ("spondylodiscitis", None),
                         ("cauda_equina", [{"patients": 3, "spacing_min": 60}]), ("ckd_outpatient", None)]:
        res = temporal_integrity(load(name), range(2), worlds)
        assert res["status"] == "passed", (name, temporal_report(res))


def test_a_world_where_nothing_is_perturbed_is_not_tested_never_passed():
    res = temporal_integrity(load("cauda_equina"), range(2))  # one patient: its draws are all at setup
    assert res["status"] == "not tested" and "init:p1" in res["undeclared_setup"]
    assert "no evidence either way" in temporal_report(res)


def test_a_planted_temporal_leak_is_detected_and_the_other_checks_miss_it():
    """Negative control: U drawn at arrival with its effective time (the outcome),
    kept in the state, and shown as a 'risk forecast' - the future in an ordinary
    number. Neither the key check nor the information check is what finds it."""
    def handle(state, event):
        p, sc = state["patients"][event["patient"]], state["scenario"]
        if event["kind"] == "arrival":
            p["x"] = core.keyed(state, "baseline_x", p["id"]) < sc["p_high"]
            p["future_u"] = core.keyed(state, "outcome_u", p["id"],
                                       at=state["clock"] + sc["outcome_after_min"])
            return p["id"]
        if event["kind"] == "outcome":
            u = p["future_u"]
            p["hidden"] = {"u": round(u, 12), "y0": u < causal_reference.risk(sc, False, p["x"]),
                           "y1": u < causal_reference.risk(sc, True, p["x"])}
            p["adverse"] = p["hidden"]["y1"] if p["treated"] else p["hidden"]["y0"]
            return None
        return causal_reference.handle(state, event)

    def observe(state, pid):
        p = state["patients"][pid]
        return {"patient": pid, "risk_group": "high" if p["x"] else "low",
                "risk_forecast": round(1 - p["future_u"], 3)}                       # the leak

    leaky = _variant("leaky_causal_reference", handle=handle, observe=observe,
                     observations=lambda st: {pid: observe(st, pid) for pid in st["pending"]})
    res = temporal_integrity(leaky, range(3))
    assert res["status"] == "failed"
    assert any("observation of" in f and "risk_forecast" in f for f in res["failures"])
    assert check_scenario(leaky, range(3))["no leak"] == []                 # the key check cannot see it


def test_an_honest_forecast_passes():
    """A forecast from released information only (the risk group): passes."""
    def observe(state, pid):
        p, sc = state["patients"][pid], state["scenario"]
        return {"patient": pid, "risk_group": "high" if p["x"] else "low",
                "risk_forecast": causal_reference.risk(sc, False, p["x"])}

    honest = _variant("honest_causal_reference", observe=observe,
                      observations=lambda st: {pid: observe(st, pid) for pid in st["pending"]})
    assert temporal_integrity(honest, range(3))["status"] == "passed"


def test_strict_mode_fails_on_setup_draws_without_at():
    res = temporal_integrity(load("triage_desk"), range(1), strict=True)
    assert res["status"] == "failed" and any("drawn at setup without `at`" in f for f in res["failures"])
