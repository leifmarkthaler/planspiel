"""What the reference worlds cover (tests/data/reference_hashes.json): which actions, stored texts and drugs the
180 worlds of Illness X, of Illness Y and of long-term monitoring reach - and which they do not. A reference hash
protects only what its world goes through; what no world reaches needs a direct test of its own."""
import pytest

from make_reference_hashes import SEEDS, WORLDS
from planspiel import core
from planspiel.checks import casts
from planspiel.scenarios import load


def worlds(name):
    engine = load(name)
    out = []
    for world in WORLDS[name]:
        for _, policy in sorted(casts(engine).items()):
            for seed in SEEDS:
                final, records = core.run(engine.initial_state(seed, **world), policy, engine, max_decisions=500)
                assert final["done"]
                out.append((final, records))
    assert len(out) == 180
    return out


def applied(runs, field="action"):
    return {a[field] for _, records in runs for r in records for a in r["applied_actions"].values()}


def stored(runs, *lists):
    return {str(x[f]) for final, _ in runs for p in final["patients"].values() for k in lists for x in p[k]
            for f in ("what", "report") if f in x}


@pytest.fixture(scope="module")
def illness_x():
    return worlds("illness_x")


@pytest.fixture(scope="module")
def illness_y():
    return worlds("illness_y")


@pytest.fixture(scope="module")
def monitoring():
    return worlds("long_term_monitoring")


def test_illness_x_every_action_but_discharge(illness_x):
    assert applied(illness_x) == {"order_test_1", "order_scan_2", "start_treatment_a", "request_procedure_b", "wait"}
    assert not any(r["invalid_actions"] for _, records in illness_x for r in records)


def test_illness_x_what_is_reached_and_what_is_not(illness_x):
    assert stored(illness_x, "orders") == {"test_1", "scan_2"}
    assert stored(illness_x, "treatments") == {"treatment A", "procedure B requested", "procedure B"}
    events = stored(illness_x, "events")
    assert {"admitted", "Scan 2 performed", "procedure B"} <= events
    assert any(e.startswith("Grade 1 deterioration to ") for e in events)
    reports = {x["report"] for final, _ in illness_x for p in final["patients"].values() for x in p["results"]
               if "report" in x}
    # not reached by any reference world, so shown by direct tests only: a change of Grade 2, a report without
    # the finding, a request before the scan, a discharge (no scripted policy discharges)
    assert not any(e.startswith("Grade 2") for e in events)
    assert reports and all(x.startswith("Illness X with Factor B, size ") for x in reports)
    assert not any("requested" in e or "request" in e for e in events) and "discharged" not in events


def test_illness_y_every_action(illness_y):
    assert applied(illness_y) == {"order_test_1", "order_scan_2", "request_procedure_b", "wait", "discharge"}
    assert not any(r["invalid_actions"] for _, records in illness_y for r in records)


def test_illness_y_what_is_reached_and_what_is_not(illness_y):
    assert stored(illness_y, "orders") == {"test_1", "scan_2"}
    assert {"Factor B present", "Factor B absent"} <= stored(illness_y, "results")
    assert stored(illness_y, "events") == {"reports sign S", "procedure B"}       # no change of the function grade
    assert {s for final, _ in illness_y for p in final["patients"].values() for s in p["symptoms"]} == {"sign S"}
    assert {p["procedure_b"] for final, _ in illness_y for p in final["patients"].values()} == {None, "done"}


DRUGS = {"drug_a", "drug_b", "drug_c", "drug_d"}


def test_monitoring_all_four_drugs_are_prescribed_and_taken(monitoring):
    patients = [p for final, _ in monitoring for p in final["patients"].values()]
    assert {d for p in patients for d in p["prescriptions"]} == DRUGS
    assert {d for p in patients for d, weeks in p["exposure"].items() if weeks} == DRUGS
    assert applied(monitoring, "start") - {"none"} <= DRUGS and applied(monitoring, "stop") - {"none"} <= DRUGS
    assert applied(monitoring, "labs") == {True, False}


def test_monitoring_what_is_reached(monitoring):
    assert stored(monitoring, "history") == {"admitted: event E", "missed visit"}
    # not reached by any reference world under sampling protocol 2 (it was under protocol 1): an admission for a
    # high level 2 - its text and rule need a direct test
    assert not any(r["invalid_actions"] for _, records in monitoring for r in records)
