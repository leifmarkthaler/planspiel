"""The MVP's computational acceptance criteria (validation level 1) - no model,
no Gleitzeit: the deterministic core on its own, one patient and two."""

import copy
import json
import time

import os

import pytest

from planspiel import core
from planspiel.scenarios import illness_x as engine
from planspiel.scenarios.illness_x_policies import POLICIES


def world(policy="scan_now", seed=7, patients=1):
    start = engine.initial_state(seed, patients=patients)
    final, records = core.run(start, POLICIES[policy], engine)
    return start, final, records


def only(action):
    return {"p1": action}


# ---------------------------------------------------------------- one patient

def test_same_seed_same_actions_same_final_state():
    _, a, ra = world()
    _, b, rb = world()
    assert core.digest(a) == core.digest(b) and ra == rb
    _, c, _ = world(seed=8)
    assert core.digest(c) != core.digest(a)            # the seed matters


def test_step_is_pure():
    state = engine.initial_state(3)
    before = copy.deepcopy(state)
    first = core.step(state, only({"action": "order_scan_2"}), engine)
    second = core.step(state, only({"action": "order_scan_2"}), engine)    # run twice (at-least-once delivery)
    assert state == before                             # input untouched
    assert first == second                             # identical result


def test_state_is_plain_json():
    _, final, records = world(patients=2)
    assert json.loads(json.dumps(final)) == final
    assert json.loads(json.dumps(records)) == records


def test_hidden_state_never_reaches_an_observation():
    """Across policies and seeds, one and two patients: no hidden key, no
    unreported Factor B, nothing of another patient."""
    for patients in (1, 2):
        for policy in POLICIES:
            for seed in range(15):
                state = engine.initial_state(seed, patients=patients)
                observations = engine.observations(state)
                for _ in range(120):
                    for pid, obs in observations.items():
                        text = json.dumps(obs)
                        for key in engine.HIDDEN_KEYS + ("hidden", "scan_2_seen", "queue", "rng", "seed", "bookings"):
                            assert f'"{key}"' not in text, (policy, seed, key)
                        if not any(r["what"] == "scan_2" for r in obs["results"]):
                            assert "Factor B" not in text, (policy, seed)
                        others = [p for p in state["patients"] if p != pid]
                        assert obs["patient"] == pid and not any(f'"{o}"' in text for o in others)
                    if state["done"]:
                        break
                    state, observations, _ = core.step(
                        state, {pid: POLICIES[policy](o) for pid, o in observations.items()}, engine)


def test_virtual_time_does_not_wait():
    t0 = time.perf_counter()
    _, final, _ = world("no_scan", patients=2)
    assert final["clock"] >= final["horizon"]          # 72 virtual hours
    assert time.perf_counter() - t0 < 2


def test_results_only_after_release_and_scan_2_waits_for_its_slot():
    state = engine.initial_state(5)
    state, obs, _ = core.step(state, only({"action": "order_scan_2"}), engine)
    report = next(r for r in obs["p1"]["results"] if r["what"] == "scan_2")
    sc = state["scenario"]["scan_2"]
    assert report["released_at"] == sc["first_free_h"] * 60 + sc["scan_min"] + sc["report_min"]
    state, obs, _ = core.step(state, only({"action": "order_test_1"}), engine)
    labs = next(r for r in obs["p1"]["results"] if r["what"] == "test_1")
    ordered = next(o["at"] for o in state["patients"]["p1"]["orders"] if o["what"] == "test_1")
    assert labs["released_at"] == ordered + state["scenario"]["test_1_min"]


def test_an_invalid_action_is_recorded_not_silently_fixed():
    state = engine.initial_state(1)
    state, _, record = core.step(state, only({"action": "amputate"}), engine)
    assert record["invalid_actions"] == {"p1": {"category": "unknown", "reason": "unknown action 'amputate'"}}
    assert record["applied_actions"] == {"p1": {"action": "wait", "hours": 1}}
    assert record["proposed_actions"] == {"p1": {"action": "amputate"}}


def test_exact_playback_reproduces_every_state_hash():
    for patients in (1, 2):
        start, final, records = world("scan_12h", patients=patients)
        assert core.digest(core.playback(start, records, engine)) == core.digest(final)


def test_a_branch_leaves_the_original_and_differs_only_by_the_decision():
    start = engine.initial_state(21)
    state, _, _ = core.step(start, only({"action": "order_test_1"}), engine)
    digest = core.digest(state)
    scanned, _ = core.run(core.step(state, only({"action": "order_scan_2"}), engine)[0], POLICIES["scan_now"], engine)
    none, _ = core.run(core.step(state, only({"action": "wait", "hours": 4}), engine)[0], POLICIES["no_scan"], engine)
    assert core.digest(state) == digest                                   # untouched
    assert scanned["patients"]["p1"]["hidden"]["procedure_b_done"] and not none["patients"]["p1"]["hidden"]["procedure_b_done"]


def test_the_records_trace_every_transition():
    _, final, records = world(patients=2)
    for a, b in zip(records, records[1:]):
        assert b["previous_state_hash"] == a["resulting_state_hash"]     # an unbroken chain
    assert records[-1]["resulting_state_hash"] == core.digest(final)


def test_the_three_policies_differ_in_outcome():
    outcomes = {p: engine.outcome(world(p, seed=7)[1]) for p in POLICIES}
    assert outcomes["scan_now"]["time_to_scan_2_report_h"] < outcomes["scan_12h"]["time_to_scan_2_report_h"]
    assert outcomes["no_scan"]["time_to_scan_2_report_h"] is None and not outcomes["no_scan"]["procedure_b_done"]


# ---------------------------------------------------------------- two patients, one scanner

def test_invariants_hold_every_step():
    for patients in (1, 2, 3):
        for policy in POLICIES:
            state = engine.initial_state(11, patients=patients)
            observations, last = engine.observations(state), -1
            while not state["done"]:
                state, observations, _ = core.step(
                    state, {pid: POLICIES[policy](o) for pid, o in observations.items()}, engine)
                assert state["clock"] >= last                                    # monotonic clock
                assert all(e[0] >= state["clock"] for e in state["queue"])       # nothing due in the past
                for p in state["patients"].values():
                    assert all(r["released_at"] <= state["clock"] for r in p["results"])
                _scanner_invariants(state)
                last = state["clock"]


def test_two_patients_ordering_at_once_get_slots_by_the_rule_and_it_is_recorded():
    """Both decide at the same moment and both order Scan 2: the scanner has one
    slot - the hospital ranks them, records why, and the second waits."""
    state = engine.initial_state(4, patients=2)
    state["pending"] = ["p1", "p2"]                       # a moment both decide (constructed)
    state["patients"]["p2"]["arrived"] = 0
    state["patients"]["p2"]["hidden"]["grade_1"] = 1  # p2 is more urgent
    state, _, record = core.step(state, {"p1": {"action": "order_scan_2"}, "p2": {"action": "order_scan_2"}}, engine)
    alloc = {a["patient"]: a for a in record["allocations"]}
    assert alloc["p2"]["rank"] == 1 and alloc["p1"]["rank"] == 2                # urgency first
    assert alloc["p1"]["start"] - alloc["p2"]["start"] == 3 * 60      # the next slot
    assert all(a["competing"] == 2 and a["rule"] == engine.ALLOCATION_RULE for a in alloc.values())


def test_the_answer_order_does_not_matter():
    """Actions arrive as a dict - who answered first is not part of it; same
    actions in another order give the same world."""
    state = engine.initial_state(4, patients=2)
    state["pending"] = ["p1", "p2"]
    a = core.step(state, {"p1": {"action": "order_scan_2"}, "p2": {"action": "order_scan_2"}}, engine)
    b = core.step(state, {"p2": {"action": "order_scan_2"}, "p1": {"action": "order_scan_2"}}, engine)
    assert a[2]["resulting_state_hash"] == b[2]["resulting_state_hash"]


def test_sharing_the_scanner_costs_the_second_patient_time():
    """The same patient (same seed streams), alone vs. with a second one who
    takes the scanner first - its scan comes later."""
    alone = engine.outcome(world("scan_now", seed=9, patients=1)[1], "p1")
    _, shared, _ = world("scan_now", seed=9, patients=2)
    both = {pid: engine.outcome(shared, pid) for pid in ("p1", "p2")}
    assert both["p1"]["time_to_scan_2_report_h"] == alone["time_to_scan_2_report_h"]   # p1 came first
    assert both["p2"]["time_to_scan_2_report_h"] > both["p1"]["time_to_scan_2_report_h"]


# ---------------------------------------------------------------- engine identity

def test_every_record_names_the_engine_and_scenario():
    _, final, records = world()
    for r in records:
        assert r["engine"]["python"] and r["engine"]["platform"] and "commit" in r["engine"]
        assert r["engine"]["dirty"] == (r["engine"]["diff_hash"] is not None)
        assert r["scenario_hash"] == core.digest(final["scenario"])


def test_playback_refuses_records_of_other_engine_code():
    import pytest
    start, final, records = world()
    # schema 2: other simulation code is another engine
    other = [dict(r, engine=dict(r["engine"], simulation_digest="sha256:" + "0" * 64)) for r in records]
    with pytest.raises(ValueError, match="made by engine"):
        core.playback(start, other, engine)
    assert core.digest(core.playback(start, other, engine, allow_other_engine=True)) == core.digest(final)
    # a legacy record (no schema 2 fingerprints): the legacy source digest decides, as before
    legacy = [dict(r, engine={k: v for k, v in dict(r["engine"], source_digest="sha256:" + "0" * 64).items()
                              if not k.endswith("_digest") or k == "source_digest"}) for r in records]
    with pytest.raises(ValueError, match="made by engine"):
        core.playback(start, legacy, engine)


def test_the_source_digest_identifies_the_code_wherever_it_lies(tmp_path):
    """A copy of the package outside any git repository (as in a wheel or a
    container) has the same digest; one changed byte gives another."""
    import shutil
    from planspiel import identity
    here = identity.source_digest()
    copy = tmp_path / "planspiel"
    shutil.copytree(identity.ROOT, copy, ignore=shutil.ignore_patterns("__pycache__"))
    assert identity.source_digest(str(copy)) == here
    (copy / "core.py").write_text((copy / "core.py").read_text() + "\n# changed\n")
    assert identity.source_digest(str(copy)) != here
    assert identity.source_digest(identity.ROOT, {"gleitzeit": "0.0.0"}) != here     # another dependency version
    assert identity.engine_identity()["source_digest"] == here


def test_resources_count_and_the_environment_records_gleitzeit_itself(tmp_path, monkeypatch):
    """A changed YAML resource changes the source digest; changed Gleitzeit
    code with an unchanged version changes the environment, not the engine."""
    import shutil
    import gleitzeit
    from planspiel import identity
    copy = tmp_path / "planspiel"
    shutil.copytree(identity.ROOT, copy, ignore=shutil.ignore_patterns("__pycache__"))
    before = identity.source_digest(str(copy))
    (copy / "regions" / "extra.yaml").write_text("a: 1\n")
    assert identity.source_digest(str(copy)) != before
    gz = tmp_path / "gleitzeit"
    shutil.copytree(os.path.dirname(gleitzeit.__file__), gz, ignore=shutil.ignore_patterns("__pycache__"))
    same_version = identity.source_digest(str(gz))
    (gz / "__init__.py").write_text((gz / "__init__.py").read_text() + "\n# patched\n")
    assert identity.source_digest(str(gz)) != same_version
    # which directory the identity hashes - not its content, which may change under a live checkout
    hashed = []
    real = identity.source_digest
    monkeypatch.setattr(identity, "source_digest", lambda root=identity.ROOT, deps=None: hashed.append(root) or
                        real(root, deps))
    identity._engine_identity.cache_clear()
    try:
        me = identity.engine_identity()
    finally:
        identity._engine_identity.cache_clear()
    assert os.path.dirname(os.path.abspath(gleitzeit.__file__)) in hashed and identity.ROOT in hashed
    assert me["environment"]["gleitzeit_source_digest"].startswith("sha256:")
    assert me["environment"]["dependencies"]["gleitzeit"] == gleitzeit.__version__


def test_the_returned_identity_is_a_copy():
    from planspiel import identity
    me = identity.engine_identity()
    me["source_digest"], me["environment"]["python"] = "changed", "changed"
    again = identity.engine_identity()
    assert again["source_digest"] != "changed" and again["environment"]["python"] != "changed"


def test_untracked_sources_are_relative_to_the_package_directory(tmp_path):
    import subprocess
    from planspiel import identity
    repo = tmp_path / "repo"
    pkg = repo / "src" / "pkg"
    pkg.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (pkg / "new.py").write_text("x = 1\n")
    (repo / "outside.py").write_text("y = 2\n")
    found = identity.untracked_sources(str(pkg))
    assert found == ["new.py"] and (pkg / found[0]).exists()


def test_the_same_environment():
    from planspiel.identity import same_environment
    env = {"python": "3.12", "platform": "Linux x86_64", "dependencies": {}, "gleitzeit_source_digest": "sha256:g"}
    assert same_environment({"environment": env}, {"environment": dict(env)})
    assert not same_environment({"environment": env}, {"environment": {**env, "gleitzeit_source_digest": "sha256:h"}})
    assert not same_environment({}, {})


def test_the_same_engine_needs_evidence():
    from planspiel.identity import same_engine
    d1, d2 = {"source_digest": "sha256:a"}, {"source_digest": "sha256:b"}
    assert same_engine({**d1, "commit": "x"}, {**d1, "commit": "y"})            # the content decides
    assert not same_engine({**d1, "commit": "x"}, {**d2, "commit": "x"})
    # no digest and no commit on either side (a container without git, before the digest): never the same
    assert not same_engine({"commit": None, "diff_hash": None}, {"commit": None, "diff_hash": None})
    assert not same_engine(None, None)
    # records from before the digest: commit and uncommitted changes, as before
    assert same_engine({"commit": "c", "diff_hash": None}, {"commit": "c", "diff_hash": None})
    assert not same_engine({"commit": "c", "diff_hash": "h"}, {"commit": "c", "diff_hash": None})


# ---------------------------------------------------------------- P0.2 / P0.3

def _scanner_invariants(state):
    """Per scanner one scan per slot, slots a full slot apart; never more scans
    at one time than scanners."""
    pool = state["resources"]["scan_2"]
    slot = state["scenario"]["scan_2"]["slot_every_h"] * 60
    for unit in range(len(pool["next_free"])):
        starts = sorted(b["start"] for b in pool["bookings"] if b["unit"] == unit)
        assert all(b - a >= slot for a, b in zip(starts, starts[1:]))
    from collections import Counter
    assert max(Counter(b["start"] for b in pool["bookings"]).values(), default=0) <= len(pool["next_free"])


@pytest.mark.parametrize("action, category", [
    (None, "unparseable"), ({"action": None}, "unparseable"), ("text", "unparseable"),
    ({"action": "amputate"}, "unknown"),
    ({"action": "wait", "hours": 30}, "invalid_parameter"), ({"action": "wait", "hours": "soon"}, "invalid_parameter"),
])
def test_an_invalid_proposal_has_a_category(action, category):
    state = engine.initial_state(1)
    _, _, record = core.step(state, only(action), engine)
    assert record["invalid_actions"]["p1"]["category"] == category
    assert record["applied_actions"]["p1"] == engine.WAIT_ONE_HOUR


def test_duplicates_are_refused_with_their_reason():
    state = engine.initial_state(2)
    reasons = []
    for action in ({"action": "order_scan_2"}, {"action": "order_scan_2"}, {"action": "start_treatment_a"},
                   {"action": "start_treatment_a"}):
        state, _, record = core.step(state, only(action), engine)
        reasons.append((record["invalid_actions"].get("p1") or {}).get("reason"))
    assert reasons == [None, None, None, "treatment A already running"]   # Scan 2 was reported before the 2nd order


def test_procedure_b_once_per_indication():
    """A request with no Scan 2 yet ends without procedure B and may be repeated
    after Scan 2; once scheduled or done, another request is a duplicate."""
    state = engine.initial_state(3)
    state, _, _ = core.step(state, only({"action": "request_procedure_b"}), engine)       # no imaging: no indication
    state, _, record = core.step(state, only({"action": "request_procedure_b"}), engine)  # scheduled again (new) or not
    state, _, _ = core.step(state, only({"action": "order_scan_2"}), engine)
    while not any(r["what"] == "scan_2" for r in state["patients"]["p1"]["results"]):
        state, _, _ = core.step(state, only({"action": "wait", "hours": 1}), engine)
    scheduled = copy.deepcopy(state)
    scheduled["patients"]["p1"]["procedure_b"] = "scheduled"
    assert engine.validate(scheduled, "p1", {"action": "request_procedure_b"})[1] == \
        {"category": "duplicate", "reason": "procedure B already scheduled"}
    state, _, first = core.step(state, only({"action": "request_procedure_b"}), engine)
    assert not first["invalid_actions"]                  # with imaging: an indication
    for _ in range(6):
        state, _, last = core.step(state, only({"action": "request_procedure_b"}), engine)
    procedures = [t for t in state["patients"]["p1"]["treatments"] if t["what"] == "procedure B"]
    assert len(procedures) == 1
    assert last["invalid_actions"]["p1"]["reason"] == "procedure B already done"


def test_patients_arriving_together_compete_for_real():
    """Not constructed: two patients arrive together, follow the same policy,
    order Scan 2 at the same moment - the record shows two competing."""
    state = engine.initial_state(5, patients=2, spacing_min=0)
    assert state["pending"] == ["p1", "p2"]
    final, records = core.run(state, POLICIES["scan_now"], engine)
    allocations = [a for r in records for a in r["allocations"]]
    assert {a["competing"] for a in allocations} == {2}
    assert sorted(a["rank"] for a in allocations) == [1, 2]
    _scanner_invariants(final)


@pytest.mark.parametrize("seed", range(10))
def test_more_scanners_never_mean_longer_waits(seed):
    waits = []
    for units in (1, 2, 3):
        state = engine.initial_state(seed, patients=3, spacing_min=0, scan_2_units=units)
        final, records = core.run(state, POLICIES["scan_now"], engine)
        _scanner_invariants(final)
        waits.append(sum(a["start"] - a["requested_at"] for r in records for a in r["allocations"]))
    assert waits[0] >= waits[1] >= waits[2]
    assert waits[2] == 0                        # three scanners, three patients: nobody waits


def test_the_kernel_does_not_import_gleitzeit():
    """The simulation kernel stays free of Gleitzeit: a fresh interpreter that
    imports it must not load gleitzeit (identity looks Gleitzeit up only to
    record its version - in a separate check)."""
    import subprocess
    import sys
    code = ("import sys; import planspiel.core, planspiel.scenarios.illness_x, "
            "planspiel.scenarios.illness_x_policies, "
            "planspiel.agents, planspiel.actions, planspiel.resources, planspiel.dist, planspiel.geo, "
            "planspiel.stats, planspiel.scenarios.illness_y, planspiel.scenarios.triage_desk, "
            "planspiel.scenarios.long_term_monitoring, "
            "planspiel.checks; "
            "print('gleitzeit' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()
    assert out == "False"


OFFLINE_SCRIPT = r"""
import importlib.abc, json, os, sys, tempfile

class NoGleitzeit(importlib.abc.MetaPathFinder):           # as if Gleitzeit were not installed
    def find_spec(self, name, path=None, target=None):
        if name == "gleitzeit" or name.startswith("gleitzeit."):
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
sys.meta_path.insert(0, NoGleitzeit())

from planspiel import core, dataset
from planspiel.scenarios import causal_reference as c, effective

d = tempfile.mkdtemp()
seed, agent = 4, "treat_high"
start = c.initial_state(seed, patients=3)
state, steps, k = start, [], 0
while not state["done"]:                                     # the world, played back by the kernel
    k += 1
    obs = c.observations(state)
    state, _, rec = core.step(state, {key: c.POLICIES[effective(agent, k)](o) for key, o in obs.items()}, c)
    steps.append(("run-1", rec))
with open(os.path.join(d, "runs.jsonl"), "w") as f:          # an archived experiment's run list
    f.write(json.dumps({"id": "w1", "config": {"seed": seed, "patients": 3}, "method": "original",
                        "agent": agent, "spec": agent, "runs": ["run-1"], "ok": True,
                        "final_hash": core.digest(state)}) + "\n")
worlds, left, summary = dataset.read_experiment(d)
w = {**worlds[0], "start": start, "steps": steps}
rows = {}
s = dataset.export_world(w, c, "exp", "train", lambda t, r: rows.setdefault(t, []).extend(r))
print(json.dumps({"gz": dataset.gz is None, "worlds": len(worlds), "left": len(left),
                  "tables": sorted(t for t in rows if rows[t]), "gleitzeit_loaded": "gleitzeit" in sys.modules}))
"""


def test_an_archived_experiment_is_read_and_exported_without_gleitzeit_installed():
    """An archival environment without Gleitzeit (assessment revision 3, 2.3): an archived experiment's
    run list is read, a world played back by the kernel and exported row by row. Loading recorded
    worlds from Gleitzeit's run results (load_worlds) and the export task need Gleitzeit by design."""
    import json
    import subprocess
    import sys
    out = subprocess.run([sys.executable, "-c", OFFLINE_SCRIPT], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-1500:]
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["gz"] and got["worlds"] == 1 and got["left"] == 0 and not got["gleitzeit_loaded"]
    assert got["tables"], got


def test_a_broken_gleitzeit_installation_is_an_error_not_offline_mode():
    """Gleitzeit installed but failing inside (a missing dependency of its own) must surface."""
    import subprocess
    import sys
    code = ("import importlib.abc, sys\n"
            "class Broken(importlib.abc.MetaPathFinder):\n"
            "    def find_spec(self, name, path=None, target=None):\n"
            "        if name == 'gleitzeit':\n"
            "            raise ModuleNotFoundError(\"No module named 'some_dependency'\", name='some_dependency')\n"
            "sys.meta_path.insert(0, Broken())\n"
            "import planspiel.dataset\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.returncode != 0 and "some_dependency" in out.stderr


# ---------------------------------------------------------------- keyed values

def test_a_keyed_value_depends_on_its_key_only():
    s = engine.initial_state(3)
    before = core.digest(s)
    v = core.keyed(s, "weather", 14)
    for k in range(20):                                   # other keys, counter draws, in between
        core.keyed(s, "weather", k)
    core.draw(s, "weather")
    assert core.keyed(s, "weather", 14) == v
    assert core.keyed(copy.deepcopy(s), "weather", 14) == v
    t = engine.initial_state(3)
    assert core.digest(t) == before and core.keyed(t, "weather", 14) == v   # no counter, the state unchanged


def test_keyed_values_differ_by_seed_stream_and_key_and_never_equal_a_counter_draw():
    s, other = engine.initial_state(3), engine.initial_state(4)
    assert core.keyed(s, "a", 1) != core.keyed(other, "a", 1)
    assert core.keyed(s, "a", 1) != core.keyed(s, "b", 1) != core.keyed(s, "a", 2)
    assert core.keyed(s, "a", [1, 2]) != core.keyed(s, "a", [2, 1])
    t = copy.deepcopy(s)
    t["rng"].pop("x", None)
    counter = [core.draw(t, "x") for _ in range(50)]
    assert not set(counter) & {core.keyed(s, "x", n) for n in range(50)}   # separate hash domains


def test_keyed_values_are_uniform_and_normal():
    s = engine.initial_state(3)
    u = [core.keyed(s, "u", n) for n in range(20000)]
    assert all(0 <= x < 1 for x in u) and abs(sum(u) / len(u) - 0.5) < 0.01
    g = [core.keyed_gauss(s, "g", n, 10, 2) for n in range(20000)]
    mean = sum(g) / len(g)
    sd = (sum((x - mean) ** 2 for x in g) / len(g)) ** 0.5
    assert abs(mean - 10) < 0.05 and abs(sd - 2) < 0.05


def test_a_keyed_value_may_be_asked_for_in_observe():
    """observe() must not change the state - keyed() does not."""
    s = engine.initial_state(3)
    before = core.digest(s)
    core.keyed(s, "noise", ["p1", s["clock"]])
    assert core.digest(s) == before


def test_a_decision_due_when_the_queue_runs_empty_is_still_taken():
    """The last event of the queue makes someone decide: the world goes on to
    that decision (it used to end as "no more events" with the decider
    pending - 148 of 160 triage_desk reference worlds lost their last doctor's
    decision). Found by the causal reference's oracle."""
    from planspiel.scenarios import causal_reference as c, triage_desk as td
    from planspiel.checks import casts
    final, records = core.run(c.initial_state(1, patients=2), c.POLICIES["treat_all"], c)
    assert [r["decided"] for r in records] == [["p01"], ["p02"]]
    assert final["patients"]["p02"]["treated"] is True and final["end"] == "all patients discharged"
    final, records = core.run(td.initial_state(1, patients=4), casts(td)["triage=all_urgent,doctor=by_exam"], td)
    assert final["end"] == "all patients discharged" and not records[-1]["resulting_state_hash"] is None


# ---------------------------------------------------------------- the observer (dataset export)

def test_an_observer_changes_nothing_and_sees_every_phase_in_order():
    from planspiel.scenarios import long_term_monitoring as monitoring
    start = monitoring.initial_state(2, months=3)
    seen = []

    def watch(phase, info, snapshot):
        seen.append(phase)
        snapshot["clock"] = -1                                  # a detached copy: no effect
        snapshot["rng"]["anything"] = 99
        if phase == "after_event":
            info["event"]["kind"] = "tampered"

    a, b = start, start
    while not a["done"]:
        obs = monitoring.observations(a)
        acts = {k: monitoring.POLICIES["usual"](o) for k, o in obs.items()}
        a, _, ra = core.step(a, acts, monitoring)
        b, _, rb = core.step(b, acts, monitoring, observer=watch)
        assert ra["resulting_state_hash"] == rb["resulting_state_hash"]
        assert ra["processed_events"] == rb["processed_events"]
    assert seen[0] == "after_action" and "after_event" in seen and seen[-1] == "at_observation"
    # per step: one after_action, then events, then one at_observation
    steps = "".join({"after_action": "A", "after_event": "e", "at_observation": "O"}[p] for p in seen)
    import re
    assert re.fullmatch(r"(Ae*O)+", steps)
