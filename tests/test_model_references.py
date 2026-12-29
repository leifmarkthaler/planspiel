"""Reference models of the declarative compiler against independently derived
solutions: closed forms written from the
key scheme by hand, sample moments against known values, and a hand-written
procedural twin of the binary model that must give identical worlds."""
import math
import sys
import types

from planspiel import core
from planspiel.checks import casts
from planspiel.model import Model, compile_into, every
from planspiel.scenarios import declarative_reference as ref


def compiled(model, policies=None):
    name = f"_test_ref_{model.name}"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    compile_into(mod.__dict__, model, policies)
    return mod


def U(seed, mechanism, family, key, at):
    """The uniform of a model's random call: the internal address of its family, key and site 0."""
    return core.internal({"seed": seed}, f"model:{mechanism}", "expr", family, key, 0, at)


def quantile(u):
    """The standard normal quantile of one uniform, by the library (scipy.special.ndtri) - not through Planspiel."""
    from scipy import special
    return float(special.ndtri(u))


# ---------------------------------------------------------------- 1: static binary treatment

def closed_form(seed, patients, policy):
    """Every subject's X and Y from the key scheme by hand: X at its start (bernoulli: one
    uniform), the decision on X, Y = 1[U < risk] with U drawn at start + 30 (opportunity [minute, 0])."""
    sc = ref.SCENARIO["params"]
    out = {}
    for i in range(1, patients + 1):
        pid, start = f"p{i:02d}", (i - 1) * 60
        x = U(seed, "high_risk", "bernoulli", [pid, "high_risk", "baseline"], start) < sc["p_high"]
        treat = ref.POLICIES["patient"][policy]({"known": {"high_risk": x}})["treat"]
        risk = (sc["risk_high"] if x else sc["risk_low"]) * (sc["treated_factor"] if treat else 1)
        y = U(seed, "adverse", "uniform", [pid, "adverse", [start + 30, 0]], start + 30) < risk
        out[pid] = {"high_risk": x, "adverse": y, "treated": treat}
    return out


def test_the_binary_model_equals_its_closed_form_in_every_world_and_policy():
    for policy in ("treat_none", "treat_all", "treat_high"):
        for seed in range(30):
            final, _ = core.run(ref.initial_state(seed, patients=12), ref.POLICIES["patient"][policy], ref)
            assert final["done"]
            assert {pid: ref.outcome(final, pid) for pid in final["patients"]} == closed_form(seed, 12, policy)


def test_the_binary_model_is_an_exact_individual_counterfactual_with_the_known_effect():
    none_y, all_y = [], []
    for seed in range(150):
        fn, _ = core.run(ref.initial_state(seed, patients=20), ref.POLICIES["patient"]["treat_none"], ref)
        fa, _ = core.run(ref.initial_state(seed, patients=20), ref.POLICIES["patient"]["treat_all"], ref)
        for pid in fn["patients"]:
            y0, y1 = ref.outcome(fn, pid)["adverse"], ref.outcome(fa, pid)["adverse"]
            assert not (y1 and not y0)                       # same U: treatment never causes harm here
            none_y.append(y0)
            all_y.append(y1)
    rd = sum(all_y) / len(all_y) - sum(none_y) / len(none_y)
    assert abs(rd - (-0.15)) < 0.03                          # 3,000 subjects: MC error ~0.01


# ---------------------------------------------------------------- 2: linear Gaussian

def test_a_linear_gaussian_model_has_its_known_moments():
    M = Model("gauss", "0.1", horizon_min=10, subjects=500, arrival="0")
    M.baseline("a", "normal(0, 1)")
    M.baseline("b", "2 * a + normal(0, 1)")
    m = compiled(M)
    a, b = [], []
    for seed in range(10):
        s = m.initial_state(seed)
        for p in s["patients"].values():
            a.append(p["hidden"]["a"])
            b.append(p["hidden"]["b"])
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    var_b = sum((x - mb) ** 2 for x in b) / (n - 1)
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (n - 1)
    assert abs(mb) < 0.1 and abs(var_b - 5) < 0.35 and abs(cov - 2) < 0.2


# ---------------------------------------------------------------- 3, 13: AR(1) on a declared periodic schedule

def test_an_ar1_trajectory_equals_its_hand_recursion_exactly():
    M = Model("ar1", "0.1", horizon_min=600, subjects=4, arrival="0")
    M.state("x", init="normal(0, 1)", update="0.5 * x + normal(0, 1)", on=[every(60)])
    m = compiled(M)
    for seed in range(5):
        s = m.initial_state(seed)                             # no decider: the whole world
        for pid, p in s["patients"].items():
            x = quantile(U(seed, "x", "normal", [pid, "x", "init"], 0))
            for g in range(11):                               # updates at 0, 60, ..., 600: the observation
                                                              # window includes H (horizon contract 2, 0.5.4)
                x = 0.5 * x + quantile(U(seed, "x", "normal", [pid, "x", g], 60 * g))
            assert math.isclose(p["hidden"]["x"], x, rel_tol=0, abs_tol=1e-12)


# ---------------------------------------------------------------- 4: threshold event

def test_a_threshold_event_occurs_at_its_computed_minute_and_triggers_in_order():
    M = Model("threshold", "0.1", horizon_min=1000, subjects=1)
    M.state("x", init="0", update="x + 7", on=[every(10)])
    M.event("crossed", when="x >= 50")
    M.state("x_at_cross", init="-1", update="x", on=["crossed"])
    m = compiled(M)
    h = m.initial_state(1)["patients"]["p01"]["hidden"]
    assert h["crossed"] == 70 and h["x_at_cross"] == 56      # 7 (g + 1) >= 50 first at g = 7


# ---------------------------------------------------------------- 14: equivalence with a procedural twin

def procedural_twin():
    """The binary model written by hand as a procedural scenario with the same keys and times."""
    sc = ref.SCENARIO
    tw = types.ModuleType("_procedural_twin")
    sys.modules["_procedural_twin"] = tw

    def initial_state(seed, patients=10):
        s = core.new_state(seed, sc, sc["horizon_min"], intervention="none")
        for i in range(1, patients + 1):
            pid = f"p{i:02d}"
            s["patients"][pid] = {"id": pid, "start": (i - 1) * 60, "hidden": {}, "seen": {}, "done": False}
            core.schedule(s, (i - 1) * 60, "arrive", 0, subject=pid)
        return core.first_moment(s, tw)

    def handle(s, e):
        p, prm = s["patients"][e["subject"]], s["scenario"]["params"]
        if e["kind"] == "arrive":
            p["seen"]["high_risk"] = core.internal(s, "model:high_risk", "expr", "bernoulli", [p["id"], "high_risk", "baseline"], 0,
                                                   s["clock"]) < prm["p_high"]
            p["hidden"]["treated"], p["hidden"]["adverse"] = False, False
            return f"patient:patient/{p['id']}"
        u = core.internal(s, "model:adverse", "expr", "uniform", [p["id"], "adverse", [s["clock"], 0]], 0, s["clock"])
        risk = (prm["risk_high"] if p["seen"]["high_risk"] else prm["risk_low"]) * \
            (prm["treated_factor"] if p["hidden"]["treated"] else 1)
        p["hidden"]["adverse"], p["done"] = u < risk, True
        return None

    def apply(s, actions):
        for key in sorted(actions):
            p = s["patients"][core.who(key)["subject"]]
            p["hidden"]["treated"] = bool(actions[key]["treat"])
            core.schedule(s, s["clock"] + 30, "outcome", 2, subject=p["id"])

    tw.__dict__.update(
        SCENARIO=sc, ROLES={"patient": {}}, initial_state=initial_state, handle=handle, apply=apply,
        validate=lambda s, k, a: (a, None),
        observe=lambda s, k: {"known": dict(s["patients"][core.who(k)["subject"]]["seen"])},
        observations=lambda s: {k: tw.observe(s, k) for k in s["pending"]},
        finished=lambda s: all(p["done"] for p in s["patients"].values()),
        outcome=lambda s, pid: {"high_risk": s["patients"][pid]["seen"]["high_risk"],
                                "adverse": s["patients"][pid]["hidden"]["adverse"],
                                "treated": s["patients"][pid]["hidden"]["treated"]})
    return tw


def test_the_compiled_model_equals_a_procedural_twin_with_the_same_keys():
    tw = procedural_twin()
    for policy in ("treat_none", "treat_all", "treat_high"):
        pol = ref.POLICIES["patient"][policy]
        for seed in range(20):
            fd, rd = core.run(ref.initial_state(seed, patients=8), pol, ref)
            fp, rp = core.run(tw.initial_state(seed, patients=8), pol, tw)
            assert {pid: ref.outcome(fd, pid) for pid in fd["patients"]} == \
                {pid: tw.outcome(fp, pid) for pid in fp["patients"]}
            assert [r["clock"] for r in rd] == [r["clock"] for r in rp]
            assert [r["applied_actions"] for r in rd] == [r["applied_actions"] for r in rp]


def test_the_packaged_declarative_scenario_has_scripted_casts():
    assert set(casts(ref)) == {"treat_none", "treat_all", "treat_high"}
