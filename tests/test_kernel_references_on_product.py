"""The independent references against the product.

The references import nothing from planspiel; the independent hash gives fixed values; two implementations of the
hash agree on a grid; the declarative oracle and the closed form of the exposure reference hold on the product; the
stored u of the dataset is exactly the uniform rounded to twelve places; the live check and the SimPy reference
compute that uniform in their own code.
The causal oracles and the SimPy simulation are compared with the product by tests/test_independent_oracles.py and
tests/test_independent_comparator.py.
"""
import ast
import hashlib
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "reference"))

from planspiel import core, scenarios  # noqa: E402
from planspiel.scenarios import declarative_reference as dr  # noqa: E402
import independent_k1 as k  # noqa: E402

REFERENCES = ["reference/independent_k1.py", "reference/independent_oracles.py", "reference/independent_declarative.py",
              "reference/exposure_expected.py", "reference/independent_arrivals.py", "live/check_dataset.py",
              "../independent/causal_reference_simpy.py"]
DECLARED = {"treat_all": "d_treat_all", "treat_none": "d_treat_none", "treat_high": "d_treat_high"}


def own_r(path):
    """The imports and the function R of a script that cannot be imported here (it needs a stack, or SimPy)."""
    tree = ast.parse(open(os.path.join(HERE, path), encoding="utf-8").read())
    source = "\n\n".join(ast.unparse(n) for n in tree.body
                         if (isinstance(n, (ast.Import, ast.ImportFrom)) and "simpy" not in ast.unparse(n))
                         or (isinstance(n, ast.FunctionDef) and n.name == "R"))
    scope = {}
    exec(source, scope)
    return scope["R"]


@pytest.mark.parametrize("path", REFERENCES)
def test_a_reference_imports_nothing_from_planspiel(path):
    tree = ast.parse(open(os.path.join(HERE, path), encoding="utf-8").read())
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names] + \
            [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert names and not [m for m in names if m.split(".")[0] == "planspiel"], names


def test_the_independent_hash_gives_the_designs_values():
    digest = lambda prefix: prefix.to_bytes(8, "big") + bytes(24)      # noqa: E731
    for prefix, hexed in ((0, "0x1.0000000000000p-53"), (2 ** 12 - 1, "0x1.0000000000000p-53"), (2 ** 12, "0x1.8000000000000p-52"),
                          (2 ** 64 - 2 ** 12 - 1, "0x1.ffffffffffffdp-1"), (2 ** 64 - 1025, "0x1.fffffffffffffp-1"),
                          (2 ** 64 - 1, "0x1.fffffffffffffp-1")):
        assert k.k1(digest(prefix)).hex() == hexed == core.midpoint_uniform(digest(prefix)).hex()
    assert k.keyed(2, "s", 0).hex() == "0x1.6989ebfac9505p-1"
    assert k.counter(7, "pain", 0) == k.k1(hashlib.sha256(b"7|pain|0").digest())
    assert k.internal(7, "pain", "dist", "normal", "p1") == \
        k.k1(hashlib.sha256(b'planspiel-internal|2|[7,"pain","dist","normal","p1",0,0]').digest())
    with pytest.raises(ValueError):
        k.internal_address(7, "pain", "scenario", "normal", "p1", 0, 0)


def test_two_implementations_of_the_hash_agree_on_a_grid():
    """The oracle's code against the product's - written apart, they must give the same."""
    for i in range(500):
        d = hashlib.sha256(f"f2-grid|{i}".encode()).digest()
        assert k.k1(d) == core.midpoint_uniform(d)
        key = [f"p{i % 7:02d}", "m", [i, i % 3]]
        assert k.internal_address(i, "model:m", "expr", "uniform", key, i % 4, 0) == \
            core.internal_address(i, "model:m", "expr", "uniform", key, i % 4)
        s = {"seed": i, "rng": {}}
        assert k.internal(i, "x", "dist", "bernoulli", key) == core.internal(s, "x", "dist", "bernoulli", key)
        assert k.keyed(i, "x", key) == core.keyed(s, "x", key)
        assert k.counter(i, "x", 0) == core.draw(s, "x") and k.counter(i, "x", 1) == core.draw(s, "x")


def test_the_declarative_oracle_holds_on_the_product():
    import independent_declarative as oracle
    for policy, declared in DECLARED.items():
        for seed in range(20):
            final, _ = core.run(dr.initial_state(seed=seed, patients=10), scenarios.policies(dr)[policy], dr)
            truth = {pid: {name: dr.outcome(final, pid)[name] for name in ("high_risk", "treated", "adverse")}
                     for pid in scenarios.subjects(dr, final)}
            assert truth == oracle.world(seed, 10, declared), (policy, seed)


def test_the_closed_form_of_the_exposure_reference_holds_on_the_product():
    import exposure_expected
    import exposure_reference as ex
    for iv in ("none", "low_exposure", "same"):
        for seed in range(15):
            world = {"patients": 20, "intervention": iv}
            final = ex.initial_state(seed, **world)
            got = {pid: ex.outcome(final, pid) for pid in sorted(final["patients"])}
            assert got == exposure_expected.expected(seed, world), (iv, seed)


def dataset_rows(seed):
    import test_dataset as td
    w = td.record_world(td.ref, seed, "treat_high")
    writer, _ = td.run_export(td.ref, [w])
    events = [e for e in writer.rows["events"] if e["kind"] == "outcome"]
    return {e["subject"]: {t["variable"]: t for t in writer.rows["truth"]
                           if t["event_index"] == e["event_index"] and t["subject"] == e["subject"]} for e in events}


def test_the_stored_u_is_exactly_the_uniform_rounded_to_twelve_places():
    for seed in (4, 1288):
        rows = dataset_rows(seed)
        assert len(rows) == 10
        for pid, row in rows.items():
            u = k.keyed(seed, "outcome_u", pid)
            assert row["/u"]["value_num"] == round(u, 12), (seed, pid)             # exact, no tolerance
            high = k.keyed(seed, "baseline_x", pid) < 0.5
            assert bool(row["/y0"]["value_int"]) == (u < (0.40 if high else 0.20))
    # the constructed case: 0.5.4's uniform rounded to ...388 here, the midpoint uniform to ...389
    new = k.keyed(1288, "outcome_u", "p02")
    assert new.hex() == "0x1.a0287ab55ab32p-2" and round(new, 12) == 0.406404416389
    assert dataset_rows(1288)["p02"]["/u"]["value_num"] == 0.406404416389


def test_the_live_check_has_the_uniform_in_its_own_code_and_the_exact_rule():
    r = own_r("live/check_dataset.py")
    for seed, pid in ((4, "p01"), (1288, "p02"), (7, "p10")):
        assert r(seed, "outcome_u", pid) == k.keyed(seed, "outcome_u", pid)
    text = open(os.path.join(HERE, "live", "check_dataset.py"), encoding="utf-8").read()
    assert 'round(R(r["seed"], "outcome_u", r["subject"]), 12)' in text and "1e-11" not in text


def test_the_simpy_references_r_is_the_midpoint_uniform_on_the_keyed_address():
    r, checked = own_r("../independent/causal_reference_simpy.py"), 0
    for seed in range(40):
        for var in ("baseline_x", "outcome_u"):
            for pid in ("p01", "p07", "p10"):
                payload = json.dumps([seed, var, pid], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                digest = hashlib.sha256(b"keyed|" + payload.encode("utf-8")).digest()
                u = r(seed, var, pid)
                assert u == core.midpoint_uniform(digest) == k.keyed(seed, var, pid) == core.keyed({"seed": seed}, var, pid)
                assert (u * 2 ** 53) % 2 == 1 and 0 < u < 1                 # the middle of a bin of 2**-52
                checked += 1
    assert checked == 240
