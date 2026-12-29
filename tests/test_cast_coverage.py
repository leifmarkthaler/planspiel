"""A cast is validated before it is expanded (0.5.5): at the shared graph boundary (`course`, for initial and restored
worlds) and before submission (`run_world`, the CLI), once per agent.

- The deciding-role limit (64 UTF-8 bytes) is checked even for an empty mapping, which builds no map at all.
- An explicit mapping {role: agent} names exactly the scenario's deciding roles: a missing role, an extra role and a
  role that does not decide (an informant) are refused, naming the role. An empty mapping is a missing assignment
  wherever a role decides.
- The shared string form - one agent for every deciding role - stays supported, scripted and model alike.
- Left alone: a world without deciding roles (no agent), a complete cast in which a role has nobody due at a moment,
  long names of informants."""
import sys

import pytest

sys.path.insert(0, __file__.rsplit("/", 1)[0] + "/reference")
import roles_world  # noqa: E402

from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, core, workflow  # noqa: E402

ROLE64, ROLE65 = "r" * 64, "r" * 65


class Submitted(Exception):
    pass


@pytest.fixture
def submissions(monkeypatch):
    seen = []

    async def submit(self, definition, *a, **k):
        seen.append(definition)
        raise Submitted(definition.get("name"))
    from gleitzeit.client import GleitzeitClient
    monkeypatch.setattr(GleitzeitClient, "submit_workflow", submit)
    return seen


def outcome(fn):
    try:
        fn()
        return "accepted"
    except Submitted:
        return "submit"
    except (ValueError, SystemExit) as e:
        return f"refused: {e}"


def admissible_world(scenario):
    """S4b: run_world computes the initial state before submitting - give the reference worlds their own argument
    (the illness_x shorthand it defaults to is not theirs; admit would refuse it)."""
    from planspiel.scenarios import load
    return {"world": {"subjects": 1}} if "subjects" in (getattr(load(scenario), "WORLD", None) or {}) else {}


def paths(agent, scenario, state):
    """Definition construction and submission, initial and restored, and run_world."""
    return {
        "encounter definition": lambda: workflow.encounter.to_dict(1, agent, scenario=scenario),
        "encounter submission": lambda: workflow.encounter.run(1, agent, scenario=scenario, api_url="http://127.0.0.1:9"),
        "encounter_from definition": lambda: branch.encounter_from.to_dict(state, agent, "p", 0, core.digest(state),
                                                                          scenario=scenario, source=recorded(state, "p")),
        "encounter_from submission": lambda: branch.encounter_from.run(state, agent, "p", 0, core.digest(state),
                                                                      scenario=scenario, api_url="http://127.0.0.1:9", source=recorded(state, "p")),
        "run_world": lambda: workflow.run_world(1, agent, scenario=scenario, **admissible_world(scenario)),
    }


@pytest.mark.parametrize("role,agent,expect", [
    (ROLE65, {}, "64 UTF-8 bytes"),                 # the limit, although an empty mapping builds no map
    (ROLE64, {}, "missing"),                        # an empty mapping where a role decides: a missing assignment
    (ROLE64, {ROLE64: "first"}, None),              # the valid assignment
])
def test_an_empty_or_valid_mapping_on_a_custom_scenario(submissions, role, agent, expect):
    m = roles_world.build(f"cov_{len(role)}", [role], "subject")
    state = m.initial_state(1)
    got = {name: outcome(fn) for name, fn in paths(agent, m.__name__, state).items()}
    for name, result in got.items():
        if expect:
            assert result.startswith("refused") and expect in result, (name, result)
        else:
            assert result in ("accepted", "submit"), (name, result)
    if expect:
        assert submissions == []


TRIAGE = "triage_desk"


def triage_state():
    from planspiel.scenarios import load
    return load(TRIAGE).initial_state(0, patients=1, spacing_min=0, doctors=1)


@pytest.mark.parametrize("agent,role", [
    ({"triage": "ollama:triage-urgent"}, "doctor"),                                  # the doctor missing
    ({"doctor": "by_exam"}, "triage"),                                               # the other direction
    ({"triage": "by_pain", "doctor": "by_exam", "nurse": "by_exam"}, "nurse"),       # an extra role
    ({"triage": "by_pain", "doctor": "by_exam", "companion": "by_pain"}, "companion"),   # an informant
])
def test_a_mapping_names_exactly_the_deciding_roles(submissions, agent, role):
    got = {name: outcome(fn) for name, fn in paths(agent, TRIAGE, triage_state()).items()}
    for name, result in got.items():
        assert result.startswith("refused") and repr(role) in result, (name, result)
    assert submissions == []


def test_a_complete_cast_still_runs(submissions):
    agent = {"triage": "ollama:triage-urgent", "doctor": "by_exam"}
    got = {name: outcome(fn) for name, fn in paths(agent, TRIAGE, triage_state()).items()}
    assert got == {"encounter definition": "accepted", "encounter submission": "submit",
                   "encounter_from definition": "accepted", "encounter_from submission": "submit",
                   "run_world": "submit"}


@pytest.mark.parametrize("agent", ["first", "ollama:choice-a"])
def test_the_shared_form_serves_every_deciding_role(submissions, agent):
    state = __import__("roles_world_cast").initial_state(1)
    got = {name: outcome(fn) for name, fn in paths(agent, "roles_world_cast", state).items()}
    assert set(got.values()) <= {"accepted", "submit"}, got


def test_a_complete_cast_with_a_role_nobody_needs_at_a_moment(submissions):
    """roles_world_cast asks one role at a time: at every moment one role's map is empty."""
    state = __import__("roles_world_cast").initial_state(1)
    got = {name: outcome(fn) for name, fn in paths({"triage": "first", "doctor": "ollama:choice-a"},
                                                    "roles_world_cast", state).items()}
    assert set(got.values()) <= {"accepted", "submit"}, got


def test_a_world_without_deciding_roles_needs_no_agent(submissions):
    from planspiel.scenarios import deciding, load
    engine = load("exposure_reference")
    assert deciding(engine) == []
    assert outcome(lambda: workflow.encounter.to_dict(1, "none", scenario="exposure_reference")) == "accepted"
    assert outcome(lambda: workflow.encounter.to_dict(1, {}, scenario="exposure_reference")) == "accepted"


def test_a_long_informant_name_is_left_alone(submissions):
    m = roles_world.build("cov_informant", ["triage"], "subject")
    m.ROLES = {**m.ROLES, ROLE65: {"doc": "answers, does not decide", "decides": False}}
    assert outcome(lambda: workflow.encounter.to_dict(1, {"triage": "first"}, scenario="cov_informant")) == "accepted"
    assert outcome(lambda: workflow.encounter.to_dict(1, "first", scenario="cov_informant")) == "accepted"
    refused = outcome(lambda: workflow.encounter.to_dict(1, {"triage": "first", ROLE65: "first"}, scenario="cov_informant"))
    assert refused.startswith("refused")                               # assigning an agent to it is the mistake
