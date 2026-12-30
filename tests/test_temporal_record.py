"""Temporal-integrity records: what a record states, what it is bound to, and when an experiment may read it.

A record establishes that one scenario, in the world configurations it names, passed the temporal-integrity
procedure of one version of this code on the seeds, cuts and limits it names. It does not establish temporal
integrity for every execution. An experiment reads a record only when everything it is bound to is that of the
experiment; a stale, absent, unreadable, malformed or mismatched record is "not executed", never "passed".
The packaged records are data only, in a directory that no digest of the package covers."""
import copy
import json
import os
import shutil

import pytest

from planspiel import identity, stats, temporal
from planspiel.experiment import CHECKS, check, checks_failed, evaluate
from planspiel.scenarios import load
from test_temporal_prefixes import anticipating

ROOT = identity.ROOT


@pytest.fixture(scope="module")
def queue_record():
    return temporal.make(load("two_job_queue"), [{}])


@pytest.fixture(scope="module")
def bay_record():
    return temporal.make(load("shared_bay"), [{"jobs": 1}, {"jobs": 2, "south_delay_min": 0}])


# ------------------------------------------------- the directory: data only, outside every digest

def test_the_directory_is_no_class_of_the_package():
    assert identity.classify("evidence/temporal/two_job_queue.json") == "evidence"
    files = identity.package_files()
    assert sorted(files) == ["analysis", "application", "simulation"]
    assert not [f for kind in files.values() for f in kind if f.startswith("evidence/")]


def test_a_record_added_or_changed_moves_no_digest_of_the_package(tmp_path):
    copy_of = tmp_path / "planspiel"
    shutil.copytree(ROOT, copy_of, ignore=shutil.ignore_patterns("__pycache__"))
    before = (identity.fingerprints(str(copy_of)), identity.source_digest(str(copy_of)))
    records = identity.evidence_digest(str(copy_of))
    target = copy_of / "evidence" / "temporal" / "another.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('{"status": "passed"}')
    assert (identity.fingerprints(str(copy_of)), identity.source_digest(str(copy_of))) == before
    assert identity.evidence_digest(str(copy_of)) != records          # the records have a digest of their own
    target.write_text('{"status": "failed"}')
    assert (identity.fingerprints(str(copy_of)), identity.source_digest(str(copy_of))) == before


def test_the_digest_of_the_records_is_over_their_paths_and_bytes(tmp_path):
    root = tmp_path / "p"
    (root / "evidence" / "temporal").mkdir(parents=True)
    empty = identity.evidence_digest(str(root))
    (root / "evidence" / "temporal" / "a.json").write_text("{}")
    one = identity.evidence_digest(str(root))
    (root / "evidence" / "temporal" / "a.json").rename(root / "evidence" / "temporal" / "b.json")
    assert len({empty, one, identity.evidence_digest(str(root))}) == 3 and one.startswith("sha256:")


def test_the_directory_holds_json_only():
    folder = os.path.join(ROOT, "evidence")
    found = [os.path.join(d, n) for d, _, names in os.walk(folder) for n in names]
    assert found and all(n.endswith(".json") for n in found), [n for n in found if not n.endswith(".json")]
    for path in found:
        with open(path, encoding="utf-8") as f:
            assert isinstance(json.load(f), dict)


def test_no_module_imports_from_the_directory_and_one_module_reads_it():
    import re
    readers = []
    for d, dirs, names in os.walk(ROOT):
        dirs[:] = [x for x in dirs if x not in ("__pycache__", "evidence")]
        for n in names:
            if n.endswith(".py"):
                text = open(os.path.join(d, n), encoding="utf-8").read()
                assert not re.search(r"^\s*(from|import)\s+\.?(planspiel\.)?evidence\b", text, re.M), n   # an import line
                if "EVIDENCE_DIR" in text:
                    readers.append(os.path.relpath(os.path.join(d, n), ROOT))
    assert sorted(readers) == ["identity.py", "temporal.py"]


# ------------------------------------------------------------------------- what a record states

def test_a_record_names_everything_it_is_bound_to(queue_record):
    r = queue_record
    assert r["format"] == temporal.FORMAT and r["rule"] == temporal.RULE == "temporal-integrity/1"
    assert r["implementation"] == "planspiel.checks.temporal_integrity"
    assert r["simulation_digest"] == identity.fingerprints()["simulation_digest"]
    assert r["sampling_protocol"] == identity.SAMPLING_PROTOCOL
    assert r["scenario"] == {"module": "planspiel.scenarios.two_job_queue", "packaged": True}
    assert r["seeds"] == [0, 1, 2, 3, 4] and r["cuts"] == [0.25, 0.5, 0.75] and r["budget"] == 500
    assert r["policies"] == sorted(r["policies"]) and r["policies"]
    assert "passed this procedure" in r["scope"] and "not temporal integrity for every execution" in r["scope"]
    assert temporal.problems(r) == []


def test_each_configuration_is_complete_and_has_its_own_result(bay_record):
    worlds = [c["world"] for c in bay_record["configurations"]]
    assert worlds == [{"jobs": 1, "south_delay_min": 10, "bay_free_min": 20},
                      {"jobs": 2, "south_delay_min": 0, "bay_free_min": 20}]         # every axis, defaults filled
    for c in bay_record["configurations"]:
        assert c["status"] == "passed" and c["failures"] == [] and c["not_tested"] == 0
        assert sorted(c["draws"]) == ["kept", "perturbed", "undeclared_later", "undeclared_setup"]
        assert c["draws"]["perturbed"] > 0


def test_nothing_drawn_after_any_cut_and_nothing_undeclared_is_not_applicable(queue_record):
    (c,) = queue_record["configurations"]
    assert c["status"] == "not applicable"
    assert c["draws"] == {"perturbed": 0, "kept": 0, "undeclared_setup": 0, "undeclared_later": 0}


def test_a_scenario_that_anticipates_is_recorded_as_failed():
    r = temporal.make(anticipating(), [{}], seeds=[0, 1])
    (c,) = r["configurations"]
    assert c["status"] == "failed" and c["failures"]
    assert r["scenario"]["packaged"] is False


def test_a_course_ended_by_the_budget_is_never_a_successful_verification():
    r = temporal.make(load("shared_bay"), [{"jobs": 2}], seeds=[0], budget=1)
    (c,) = r["configurations"]
    assert c["status"] == "not tested" and c["not_tested"] > 0
    assert temporal.status_for(load("shared_bay"), {"jobs": 2}, [r])["status"] == "not executed"


def test_undeclared_draws_keep_a_scenario_from_being_not_applicable():
    r = temporal.make(load("illness_y"), [{"patients": 1}], seeds=[0])
    (c,) = r["configurations"]
    assert c["draws"]["undeclared_setup"] > 0 and c["status"] != "not applicable"


# ---------------------------------------------------------------------------------- reading a record

BAY = {"jobs": 1}


def status(record, engine="shared_bay", world=BAY):
    return temporal.status_for(load(engine), world, [record] if record is not None else [])


def test_a_matching_record_gives_its_status(bay_record, queue_record):
    got = status(bay_record)
    assert (got["status"], got["reason"]) == ("passed", None) and got["procedure"]["budget"] == 500
    assert status(queue_record, "two_job_queue", {})["status"] == "not applicable"


def test_the_configuration_is_matched_complete_whatever_was_left_to_its_default(bay_record):
    spelled = {"jobs": 1, "south_delay_min": 10, "bay_free_min": 20}
    assert status(bay_record, world=spelled)["status"] == "passed"
    assert status(bay_record, world={"jobs": 2, "south_delay_min": 0})["status"] == "passed"


def test_a_configuration_the_record_does_not_name_is_not_executed(bay_record):
    got = status(bay_record, world={"jobs": 2})                      # south_delay_min 10: not in the record
    assert got["status"] == "not executed" and "no record names this world configuration" in got["reason"]
    typed = status(bay_record, world={"jobs": 1.0})                  # 1.0 is not 1
    assert typed["status"] == "not executed"


def test_no_record_is_not_executed():
    got = status(None)
    assert got == {"status": "not executed", "reason": "no temporal-integrity record for this scenario"}       # no procedure


@pytest.mark.parametrize("field, value, word", [
    ("simulation_digest", "sha256:" + "0" * 64, "other code"),
    ("rule", "temporal-integrity/9", "rule"),
    ("format", 99, "format"),
    ("sampling_protocol", 1, "sampling protocol"),
    ("sampling_protocol", 99, "sampling protocol"),
    ("implementation", "another.function", "implementation"),
    ("scenario", {"module": "planspiel.scenarios.two_job_queue", "packaged": True}, "another scenario"),
])
def test_a_stale_or_mismatched_record_is_not_executed_never_passed(bay_record, field, value, word):
    got = status({**bay_record, field: value})
    assert got["status"] == "not executed" and word in got["reason"]


@pytest.mark.parametrize("damage", [
    lambda r: r.pop("configurations"), lambda r: r.pop("seeds"), lambda r: r.update(configurations="all"),
    lambda r: r["configurations"][0].pop("status"), lambda r: r["configurations"][0].update(status="fine"),
    lambda r: r["configurations"][0].update(world=None), lambda r: r.update(budget="much"),
    lambda r: r.pop("simulation_digest"),
])
def test_a_malformed_record_is_not_executed(bay_record, damage):
    r = copy.deepcopy(bay_record)
    damage(r)
    assert temporal.problems(r)
    got = status(r)
    assert got["status"] == "not executed" and "malformed" in got["reason"]


@pytest.mark.parametrize("record", [None, [], "passed", 3, {"status": "passed"}])
def test_something_that_is_not_a_record_is_not_executed(record):
    assert temporal.status_for(load("shared_bay"), BAY, [record])["status"] == "not executed"


def test_a_file_that_cannot_be_read_is_not_executed(tmp_path, bay_record):
    for name, text in (("absent.json", None), ("broken.json", "{not json"), ("list.json", "[1, 2]")):
        path = tmp_path / name
        if text is not None:
            path.write_text(text)
        record, problem = temporal.read(str(path))
        assert record is None and problem
    good = tmp_path / "good.json"
    temporal.write(str(good), bay_record)
    record, problem = temporal.read(str(good))
    assert problem is None and record == bay_record and status(record)["status"] == "passed"


def test_a_failed_configuration_is_failed_and_an_untested_one_is_not_executed(bay_record):
    r = copy.deepcopy(bay_record)
    r["configurations"][0].update(status="failed", failures=["seed 0: decision 1 differs"])
    assert status(r)["status"] == "failed"
    r["configurations"][0].update(status="not tested", failures=[], not_tested=3)
    assert status(r)["status"] == "not executed"


def test_a_scenario_outside_the_package_is_bound_to_its_own_digest():
    engine = anticipating()
    r = temporal.make(engine, [{}], seeds=[0])
    assert temporal.status_for(engine, {}, [r])["status"] == "failed"
    other = anticipating(declared_at=5)                              # the same name, another source
    got = temporal.status_for(other, {}, [r])
    assert r["scenario"] != identity.scenario_identity(other) or got["status"] == "failed"


def test_the_first_matching_record_is_used_and_a_stale_one_beside_it_does_no_harm(bay_record):
    stale = {**bay_record, "simulation_digest": "sha256:" + "0" * 64}
    assert temporal.status_for(load("shared_bay"), BAY, [stale, bay_record])["status"] == "passed"


# ------------------------------------------------------------------------------ the packaged records

# what the packaged records do not establish, by scenario and world configuration - each is "not executed" for an
# experiment: with every subject arriving at minute 0, every draw of triage_desk is made at setup without a
# declared time, so the procedure can replace none and shows nothing (the worlds of experiments/ci-triage.yaml)
NOT_ESTABLISHED = {"triage_desk": [{"patients": 6, "spacing_min": 0, "doctors": 1},
                                   {"patients": 6, "spacing_min": 0, "doctors": 2}]}


def test_every_packaged_scenario_has_a_record_of_this_code():
    for name, worlds in temporal.PACKAGED.items():
        record, problem = temporal.packaged(load(name))
        assert problem is None and temporal.problems(record) == [], (name, problem)
        assert record["simulation_digest"] == identity.fingerprints()["simulation_digest"], \
            f"{name}: the packaged record is of other code - make the records again (python -m planspiel.temporal)"
        for world in worlds:
            got = temporal.status_for(load(name), world, [record])
            if world in NOT_ESTABLISHED.get(name, []):
                assert got["status"] == "not executed" and "did not test every cut" in got["reason"], (name, world)
            else:
                assert got["status"] in ("passed", "not applicable"), (name, world, got)


def test_what_the_packaged_records_do_not_establish_is_listed_exactly():
    missing = {}
    for name, worlds in temporal.PACKAGED.items():
        record, _ = temporal.packaged(load(name))
        bad = [w for w in worlds if temporal.status_for(load(name), w, [record])["status"] not in
               ("passed", "not applicable")]
        if bad:
            missing[name] = bad
    assert missing == NOT_ESTABLISHED


def test_the_two_scenarios_without_later_draws_are_not_applicable_in_every_packaged_configuration():
    for name in ("two_job_queue", "information_acquisition"):
        record, _ = temporal.packaged(load(name))
        assert {c["status"] for c in record["configurations"]} == {"not applicable"}, name
        for world in temporal.PACKAGED[name]:
            assert temporal.status_for(load(name), world, [record])["status"] == "not applicable"


def test_a_packaged_record_made_again_is_the_packaged_record():
    """The release step in small: one scenario made again and compared (python -m planspiel.temporal compare
    does every one)."""
    assert temporal.compare_packaged(["two_job_queue"]) == []


def test_a_scenario_without_a_packaged_record_has_none():
    record, problem = temporal.packaged(anticipating())
    assert record is None and "no packaged record" in problem


# ------------------------------------------------------------------- the check of an experiment

def bay_rows(configs, seeds=range(2), agents=("always", "yield_to_urgent")):
    return [{"id": f"{a}-{s}-{i}", "agent": a, "method": "original", "ok": True, "steps": [], "start": None,
             "config": {"seed": s, **c}, "runs": []} for a in agents for s in seeds for i, c in enumerate(configs)]


def temporal_check(rows, records, engine="shared_bay"):
    return temporal.experiment_check(load(engine), rows, records)


def test_the_check_is_one_of_the_experiments_checks():
    assert "temporal_integrity" in CHECKS and CHECKS["temporal_integrity"]["scope"] == "world"
    ev = evaluate([], [], load("two_job_queue"), False, {}, {})
    assert [c["id"] for c in ev["checks"]][-1] == "temporal_integrity"


def test_every_configuration_with_a_record_passes(bay_record):
    c = temporal_check(bay_rows([{"jobs": 1}, {"jobs": 2, "south_delay_min": 0}]), [bay_record])
    assert c["status"] == "passed" and c["n"] == 2 and c["passed"] == 2
    assert c["affected"] == [] and c["not_executed_for"] == []
    assert [x["status"] for x in c["by_configuration"]] == ["passed", "passed"] and c["configurations"] == 2


def test_a_configuration_without_a_record_is_not_executed_for_its_rows_only(bay_record):
    rows = bay_rows([{"jobs": 1}, {"jobs": 3}])                      # the second is in no record
    c = temporal_check(rows, [bay_record])
    assert c["status"] == "not executed" and c["passed"] == 1 and c["n"] == 2
    assert sorted(c["not_executed_for"]) == sorted(r["id"] for r in rows if r["config"]["jobs"] == 3)
    assert "not established" in c["reason"]


def test_a_failed_configuration_names_its_rows(bay_record):
    r = copy.deepcopy(bay_record)
    r["configurations"][0].update(status="failed", failures=["seed 0: decision 1 differs"])
    rows = bay_rows([{"jobs": 1}, {"jobs": 2, "south_delay_min": 0}])
    c = temporal_check(rows, [r])
    assert c["status"] == "failed"
    assert sorted(a["row"] for a in c["affected"]) == sorted(x["id"] for x in rows if x["config"]["jobs"] == 1)
    assert c["failures"] and "decision 1 differs" in " ".join(c["failures"])


def test_only_not_applicable_configurations_make_the_check_not_applicable(queue_record):
    rows = [{"id": "w", "agent": "first_come", "method": "original", "ok": True, "steps": [], "start": None,
             "config": {"seed": 0}, "runs": []}]
    c = temporal_check(rows, [queue_record], "two_job_queue")
    assert c["status"] == "not applicable" and "nothing is drawn after any cut" in c["reason"]


def test_no_world_is_not_executed():
    c = temporal_check([], [])
    assert c["status"] == "not executed" and c["n"] == 0


def test_not_executed_blocks_inference_and_does_not_fail_the_run(bay_record):
    rows = bay_rows([{"jobs": 3}])
    c = temporal_check(rows, [bay_record])
    assert c["status"] == "not executed" and c["blocks"] == "inference"
    assert checks_failed([c, check("e1_playback", [None], [None])]) == []
    failed = copy.deepcopy(bay_record)
    failed["configurations"][0].update(status="failed", failures=["x"])
    assert [x["id"] for x in checks_failed([temporal_check(bay_rows([{"jobs": 1}]), [failed])])] == ["temporal_integrity"]


def test_without_the_check_passed_no_comparison_is_confirmatory(bay_record):
    with_record = [r["id"] for r in bay_rows([{"jobs": 1}])]
    rows = bay_rows([{"jobs": 1}, {"jobs": 3}])
    c = temporal_check(rows, [bay_record])
    other = [check(name, [None] * len(rows), rows) for name, spec in CHECKS.items()
             if spec["scope"] == "world" and name != "temporal_integrity"]
    ok = stats.checks_in_scope(other + [c], {i for i in (r["id"] for r in rows) if i.endswith("-0")})
    assert ok == {"status": "passed", "failed": [], "not_executed": []}
    blocked = stats.checks_in_scope(other + [c], {i for i in (r["id"] for r in rows) if i.endswith("-1")})
    assert blocked == {"status": "not executed", "failed": [], "not_executed": ["temporal_integrity"]}
    assert with_record


def test_the_experiment_reads_the_packaged_record_and_one_that_is_supplied(bay_record):
    rows = bay_rows([{"jobs": 2, "south_delay_min": 10, "bay_free_min": 20}])
    ev = evaluate(rows, [], load("shared_bay"), False, {}, {})
    packaged = next(c for c in ev["checks"] if c["id"] == "temporal_integrity")
    assert packaged["status"] == "passed"                            # a packaged configuration
    odd = bay_rows([{"jobs": 3}])
    ev = evaluate(odd, [], load("shared_bay"), False, {}, {})
    assert next(c for c in ev["checks"] if c["id"] == "temporal_integrity")["status"] == "not executed"
    supplied = temporal.make(load("shared_bay"), [{"jobs": 3}], seeds=[0])
    ev = evaluate(odd, [], load("shared_bay"), False, {}, {}, temporal_records=[supplied])
    assert next(c for c in ev["checks"] if c["id"] == "temporal_integrity")["status"] == "passed"
