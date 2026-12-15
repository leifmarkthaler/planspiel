"""D14 (P11, 0.5.5): raw per-world results out of a run on a Gleitzeit at any address. The end-to-end proof runs in
CI against an isolated Gleitzeit at a non-default address (tests/live/check_rows.py); these tests need no server."""
import os
import subprocess
import sys
import types


from planspiel import branch, core, dataset
from planspiel.model import Model, compile_into

ADDRESS = "http://gleitzeit.example:9999"


def test_export_refuses_a_non_default_address_and_names_the_rows_path():
    assert dataset.export_problem(dataset.DEFAULT_API) is None
    assert dataset.export_problem(dataset.DEFAULT_API + "/") is None
    why = dataset.export_problem(ADDRESS)
    assert why and ADDRESS in why and "rows" in why and dataset.DEFAULT_API in why


def test_the_export_command_refuses_before_reading_anything(tmp_path):
    """At a non-default address the command exits 2 before it reads the experiment or contacts any server (the
    folder does not even exist)."""
    env = dict(os.environ, GLEITZEIT_API_URL=ADDRESS)
    r = subprocess.run([sys.executable, "-m", "planspiel.dataset", "export", str(tmp_path / "missing")],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 2 and "rows" in r.stderr


def test_rows_read_from_the_configured_gleitzeit(monkeypatch):
    monkeypatch.setattr(branch, "API", ADDRESS)
    assert dataset.configured_api() == ADDRESS


def _world():
    M = Model("rows", "0.1", horizon_min=600, subjects=2, arrival="(index - 1) * 10")
    M.facility("centre", place="city", capabilities=["surgery"])
    M.pool("or_room", units=1, at="centre", provides=["surgery"], occupied_until="25")
    M.requirement("operate", alternatives=[[{"pool": "or_room", "minutes": "60"}]])
    M.pathway("go", origin="town", on=["start"], legs=[{"to": "centre", "minutes": "30", "requirement": "operate"}])
    M.requirement("check", alternatives=[[{"pool": "or_room", "minutes": "5"}]], latest="0", on=["start"])
    mod = types.ModuleType("_rows_world")
    sys.modules["_rows_world"] = mod
    compile_into(mod.__dict__, M)
    final, _ = core.run(mod.initial_state(1), lambda o: {}, mod)
    return mod, final


def test_path_rows_are_every_realized_time():
    # OR busy until 25. p01 starts 0: check at 0 refused (latest 0); goes 30 min, OR at 30 -> ready 30, held to 90.
    # p02 starts 10: check at 10 refused; arrives 40, OR free at 90 -> ready 90.
    mod, final = _world()
    rows = dataset.path_rows(mod, final, {"world_id": "w"})
    keep = ("subject", "name", "kind", "leg", "depart", "arrive", "access", "ready", "failed", "combination")
    assert [{k: r.get(k) for k in keep} for r in rows] == [
        {"subject": "p01", "name": "check", "kind": "requirement", "leg": None, "depart": None, "arrive": None,
         "access": None, "ready": None, "failed": True, "combination": None},
        {"subject": "p01", "name": "go", "kind": "pathway", "leg": 1, "depart": 0, "arrive": 30, "access": 30,
         "ready": 30, "failed": False, "combination": 1},
        {"subject": "p02", "name": "check", "kind": "requirement", "leg": None, "depart": None, "arrive": None,
         "access": None, "ready": None, "failed": True, "combination": None},
        {"subject": "p02", "name": "go", "kind": "pathway", "leg": 1, "depart": 10, "arrive": 40, "access": 90,
         "ready": 90, "failed": False, "combination": 1}]
    assert all(r["world_id"] == "w" for r in rows)


def test_a_model_without_resources_has_no_path_rows():
    M = Model("plain", "0.1", horizon_min=100, subjects=1)
    M.baseline("x", "1")
    mod = types.ModuleType("_rows_plain")
    sys.modules["_rows_plain"] = mod
    compile_into(mod.__dict__, M)
    final, _ = core.run(mod.initial_state(1), lambda o: {}, mod)
    assert dataset.path_rows(mod, final, {}) == []
