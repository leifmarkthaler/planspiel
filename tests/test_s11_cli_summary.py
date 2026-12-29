"""S11 (PSF-1): the closing summary of `python -m planspiel.workflow` for any declared action. The world runs locally
here (run_world replaced by the kernel's own steps, the same records); the summary is what is checked: each actor's
applied value as applied - the existing action-and-hours form where an action has one, the value itself otherwise -
nulls, empty moments and several roles; the outcomes of the scenario's own subjects; a world that does not end, or a
run that fails, still fails."""
import io
import json
import os
import sys
from contextlib import redirect_stdout

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))

from planspiel import core, workflow  # noqa: E402
from planspiel.scenarios import load, resolve, subjects  # noqa: E402


def local_run(answer=None, end=True, fail=None):
    """run_world, locally: every decision by the agent's scripted policy in its role (or `answer(key, obs)`), the
    kernel's own steps; `end=False` stops after the first moment; `fail` raises as a failed run does."""
    def run_world(seed, agent, options=None, max_moments=None, statuses=None, scenario=None, world=None, **_):
        if fail:
            raise fail
        engine = load(scenario)
        state = engine.initial_state(seed, **(world or {}))
        obs, records = engine.observations(state), []
        while not state["done"]:
            n = state["decisions"] + 1
            acts = {}
            for key, o in obs.items():
                w = core.who(key, engine)
                acts[key] = answer(key, o) if answer else resolve(engine, agent, n, w["role"], w["actor"])(o)
            state, obs, rec = core.step(state, acts, engine)
            records.append(rec)
            if not end:
                break
        if statuses is not None:
            statuses.append("completed")
        return ["local"], records, state
    return run_world


def cli(monkeypatch, argv, **run):
    monkeypatch.setattr(workflow, "run_world", local_run(**run))
    out = io.StringIO()
    with redirect_stdout(out):
        workflow.main(argv)
    return json.loads(out.getvalue())


def test_a_triage_world_ends_with_its_summary(monkeypatch):
    """The original failure: a successful world, then KeyError 'action' in the summary and exit 1."""
    s = cli(monkeypatch, ["--scenario", "triage_shared_script", "--agent", "shared_first", "--world",
                          '{"patients": 3, "spacing_min": 10}', "--seed", "1"])
    assert s["world_ended"] and s["records_chain"] and s["playback_hash_matches"]
    first = s["actions"][0].split(" ")
    assert first == ['triage:desk/p1:{"category":"standard"}'] or first[0].startswith("triage:desk/p1:{\"category\":")
    shown = " ".join(s["actions"])
    assert '"disposition":' in shown and '"category":' in shown          # both roles, as applied
    assert sorted(s["outcomes"]) == ["p1", "p2", "p3"]


def test_every_applied_value_is_shown_as_applied_for_its_actor(monkeypatch):
    engine = load("triage_shared_script")
    world = {"patients": 3, "spacing_min": 10}
    s = cli(monkeypatch, ["--scenario", "triage_shared_script", "--agent", "shared_first", "--world",
                          json.dumps(world), "--seed", "1"])
    runs, records, final = local_run()(1, "shared_first", scenario="triage_shared_script", world=world)
    assert s["actions"] == [" ".join(f"{k}:{json.dumps(v, sort_keys=True, separators=(',', ':'), ensure_ascii=False)}"
                                     for k, v in sorted(r["applied_actions"].items())) for r in records]
    assert s["outcomes"] == {p: engine.outcome(final, p) for p in sorted(final["patients"])}


def test_the_existing_action_and_hours_display_is_kept(monkeypatch):
    s = cli(monkeypatch, ["--policy", "scan_12h", "--seed", "7"])
    assert s["world_ended"]
    assert all(":" in part and "{" not in part for line in s["actions"] for part in line.split(" ") if part)
    assert any(part.endswith("h)") for line in s["actions"] for part in line.split(" ") if part)


def test_a_rejected_answer_is_shown_null_beside_the_others_and_listed_as_invalid(monkeypatch):
    def answer(key, obs):
        return None if key.startswith("hosted:") else {"choice": "a"}
    s = cli(monkeypatch, ["--scenario", "roles_world_matrix", "--agent", "first", "--world", '{"subjects": 1}'],
            answer=answer)
    line = s["actions"][0].split(" ")
    assert "hosted:desk/s1:null" in line and 'local:desk/s1:{"choice":"a"}' in line and len(line) == 4
    assert s["invalid_actions"] and "hosted:desk/s1" in s["invalid_actions"][0]


@pytest.mark.parametrize("records, shown", [
    ([{"applied_actions": {}}], [""]),                                                  # a moment with nobody applied
    ([{"applied_actions": {"a:x/1": None, "b:x/1": {"action": "go", "hours": 2}}}], ["a:x/1:null b:x/1:go(2h)"]),
    ([{"applied_actions": {"r:x/1": {"choice": "a", "note": "ü"}}}], ['r:x/1:{"choice":"a","note":"ü"}']),
    ([{"applied_actions": {"r:x/1": {"action": "wait"}}}], ["r:x/1:wait"]),
    ([{"applied_actions": {"r:x/1": ["a", 1]}}], ['r:x/1:["a",1]']),
])
def test_the_summary_of_arbitrary_applied_values(records, shown):
    assert workflow.action_summary(records) == shown


def test_a_scenario_with_its_own_subjects_reports_their_outcomes(monkeypatch):
    engine = load("shared_bay")
    world = {"jobs": 2, "south_delay_min": 10, "bay_free_min": 20}
    s = cli(monkeypatch, ["--scenario", "shared_bay", "--agent", "always", "--world", json.dumps(world), "--seed", "1"])
    runs, records, final = local_run()(1, "always", scenario="shared_bay", world=world)
    assert sorted(s["outcomes"]) == ["n1", "n2", "s1", "s2"] == subjects(engine, final)
    assert s["outcomes"] == {j: engine.outcome(final, j) for j in subjects(engine, final)}
    assert s["world_ended"] and all(o["served"] for o in s["outcomes"].values())


def test_a_world_that_does_not_end_still_fails(monkeypatch):
    with pytest.raises(SystemExit) as e:
        cli(monkeypatch, ["--scenario", "shared_bay", "--agent", "always", "--world", '{"jobs": 2}'], end=False)
    assert "did not end" in str(e.value.code)


def test_a_failed_run_still_fails(monkeypatch):
    with pytest.raises(RuntimeError, match="failed"):
        cli(monkeypatch, ["--scenario", "shared_bay", "--agent", "always"], fail=RuntimeError("run x: failed"))


@pytest.mark.parametrize("applied, shown", [
    ({"action": "route", "bay": 0}, 'j1:{"action":"route","bay":0}'),
    ({"action": "route", "bay": 1}, 'j1:{"action":"route","bay":1}'),
    ({"action": "route", "bay": 0, "hours": 2}, 'j1:{"action":"route","bay":0,"hours":2}'),
    ({"action": "route", "bay": 1, "hours": 2}, 'j1:{"action":"route","bay":1,"hours":2}'),
    ({"action": "route"}, "j1:route"),                         # the compact legacy shapes, exactly these two
    ({"action": "route", "hours": 2}, "j1:route(2h)"),
])
def test_only_the_exact_legacy_shapes_are_shown_compact(applied, shown):
    """Two different legal actions never print alike: a value with fields beyond action (and hours) is shown whole."""
    assert workflow.action_summary([{"applied_actions": {"j1": applied}}]) == [shown]


def test_a_world_without_a_decision_moment_reports_every_subjects_outcome(monkeypatch):
    """The bay is free only after the horizon: nobody is ever asked, the world ends at H, both jobs are reported."""
    engine = load("shared_bay")
    world = {"jobs": 1, "south_delay_min": 10, "bay_free_min": 500}
    s = cli(monkeypatch, ["--scenario", "shared_bay", "--agent", "always", "--world", json.dumps(world), "--seed", "1"])
    assert s["decision_moments"] == 0 and s["actions"] == [] and s["world_ended"]
    assert s["outcomes"] == {"n1": engine.outcome(engine.initial_state(1, **world), "n1"),
                             "s1": engine.outcome(engine.initial_state(1, **world), "s1")}
    assert {j: (o["weighted_min"], o["served"]) for j, o in s["outcomes"].items()} == {"n1": (480, False),
                                                                                        "s1": (1880, False)}


@pytest.mark.parametrize("applied, shown", [
    ({"action": "wait(2h)"}, 'j1:{"action":"wait(2h)"}'),            # a literal action that looks compact
    ({"action": "wait", "hours": 2}, "j1:wait(2h)"),                   # the legacy shape it would collide with
    ({"action": 1}, 'j1:{"action":1}'),                                # numeric and string 1 never print alike
    ({"action": "1"}, 'j1:{"action":"1"}'),
    ({"action": "wait", "hours": "1"}, 'j1:{"action":"wait","hours":"1"}'),
    ({"action": "wait", "hours": 1}, "j1:wait(1h)"),
    ({"action": "wait", "hours": 1.5}, "j1:wait(1.5h)"),
    ({"action": "wait", "hours": True}, 'j1:{"action":"wait","hours":true}'),
    ({"action": "order_scan_2"}, "j1:order_scan_2"),
])
def test_compact_only_for_an_ordinary_action_token_with_numeric_hours(applied, shown):
    assert workflow.action_summary([{"applied_actions": {"j1": applied}}]) == [shown]


def test_distinct_applied_values_of_one_declared_form_never_print_alike():
    values = [{"action": "wait(2h)"}, {"action": "wait", "hours": 2}, {"action": 1}, {"action": "1"},
              {"action": "wait", "hours": 1}, {"action": "wait", "hours": "1"}]
    shown = [workflow.action_summary([{"applied_actions": {"j1": v}}])[0] for v in values]
    assert len(set(shown)) == len(values)
