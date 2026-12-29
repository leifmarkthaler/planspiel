"""Agent names resolved in their assigned role (0.5.5).

A scripted name matches only a policy declared for the role the agent is assigned to; another role's policy table
has no effect. A model selector's identity is Gleitzeit's (public parse_selector). A name that is both a policy of
the assigned role and a valid selector is ambiguous: refused before any plan or submission. An agent given for
every deciding role is resolved in each of them; a refusal in any served role refuses the whole request.

The table, with the name assigned to triage (doctor on by_exam) and to the doctor (triage on by_pain), each as the
varied agent (the experiment's compared role) and as the fixed agent (the cast):

    name           declared as a policy by          result
    ollama:qwen3   neither role, or only the other  one Ollama model role; non-repeatable; the graph has the model task
    ollama:qwen3   the assigned role (or both)      ambiguous: refused before a plan or a submission
    team:wait      neither role, or only the other  refused before submission: no such script for that role
    team:wait      the assigned role (or both)      scripted; repeatable with a scripted partner; zero model roles

Bounds (one seed, four subjects, 20 runs, 90 moments, no informant): 0, 7,200 and 14,400 provider requests for
zero, one and two model roles; with the triage informant the bound stays unknown. No inference is needed."""
import copy
import json
import sys
import types

import pytest

from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, core, workflow
from planspiel.experiment import Experiment, _model_roles, declared_names, deterministic, execution_bound
from planspiel.scenarios import cast, load

MODEL, SCRIPT = "ollama:qwen3", "team:wait"
OTHER = {"triage": "doctor", "doctor": "triage"}
PARTNER = {"triage": "by_pain", "doctor": "by_exam"}          # the other role's fixed scripted agent
ALTERNATIVE = {"triage": "all_urgent", "doctor": "discharge_all"}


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
    except (ValueError, SystemExit):
        return "refused"


def triage_with(monkeypatch, name, roles, informant=True):
    """triage_desk with `name` declared as a policy of `roles` (a copy of each role's first policy)."""
    src = load("triage_desk")
    engine = types.ModuleType(f"rs_{abs(hash((name, tuple(sorted(roles)), informant)))}")
    for k in dir(src):
        if not k.startswith("_") and (informant or k != "informant"):
            setattr(engine, k, getattr(src, k))
    policies = copy.deepcopy(src.POLICIES)
    for role in roles:
        policies[role][name] = policies[role][PARTNER[role]]
    engine.POLICIES = policies
    monkeypatch.setitem(sys.modules, engine.__name__, engine)
    return engine


DECLARED = {"neither": lambda a: [], "other": lambda a: [OTHER[a]], "assigned": lambda a: [a],
            "both": lambda a: [a, OTHER[a]]}


def expected(name, declared):
    mine = declared in ("assigned", "both")
    if name == MODEL:
        return "ambiguous" if mine else "model"
    return "scripted" if mine else "refused"


REASON = {"ambiguous": "both a declared scripted policy and a model selector",
          "refused": "the provider is never guessed"}

CASES = [(n, d, a) for n in (MODEL, SCRIPT) for d in DECLARED for a in ("triage", "doctor")]
IDS = [f"{n}-declared:{d}-assigned:{a}" for n, d, a in CASES]


def experiments(engine, name, assigned):
    """The name as the varied agent and as the fixed agent - one seed, four subjects, 20 runs, 90 moments."""
    base = dict(name="e", scenario=engine.__name__, seeds=[0], worlds={"patients": [4]}, max_runs=20, max_moments=90)
    other = OTHER[assigned]
    varied = dict(base, role=assigned, agents=[ALTERNATIVE[assigned], name], cast={other: PARTNER[other]})
    fixed = dict(base, role=other, agents=[PARTNER[other], ALTERNATIVE[other]], cast={assigned: name})
    return {"varied": varied, "fixed": fixed}


@pytest.mark.parametrize("name,declared,assigned", CASES, ids=IDS)
def test_the_table_in_the_assigned_role(monkeypatch, submissions, name, declared, assigned):
    engine = triage_with(monkeypatch, name, DECLARED[declared](assigned))
    want = expected(name, declared)
    other = OTHER[assigned]
    team = {assigned: name, other: PARTNER[other]}
    state = engine.initial_state(0, patients=4)
    state, _, _ = core.step(state, {k: {"category": "urgent"} for k in state["pending"]}, engine)
    for form, spec in experiments(engine, name, assigned).items():
        if want in ("ambiguous", "refused"):
            with pytest.raises(ValueError, match=REASON[want]):
                Experiment(**spec)                         # no experiment, so no plan
            continue
        exp = Experiment(**spec)
        compared = name if form == "varied" else spec["agents"][0]
        cast_of = exp.cast_of(compared)
        assert cast_of[assigned] == name
        roles = _model_roles(exp, compared)
        assert roles == (1 if want == "model" else 0), (form, roles)
        assert deterministic(cast_of, declared_names(exp)) is (want == "scripted")
        assert execution_bound(exp)["provider_requests_at_most"] == "unknown"     # triage_desk has an informant
    # casts, graphs and run_world, with the name in its role and the scripted partner in the other
    got = [outcome(lambda: cast(engine, team)),
           outcome(lambda: workflow.encounter.to_dict(0, team, scenario=engine.__name__)),
           outcome(lambda: branch.encounter_from.to_dict(state, team, "parent", state["decisions"],
                                                         core.digest(state), scenario=engine.__name__, source=recorded(state, "parent"))),
           outcome(lambda: workflow.run_world(0, team, scenario=engine.__name__))]
    if want in ("model", "scripted"):
        assert got == ["accepted", "accepted", "accepted", "submit"]
        text = json.dumps(workflow.encounter.to_dict(0, team, scenario=engine.__name__))
        assert ("ollama" in text) is (want == "model")
    else:
        assert got == ["refused"] * 4
        with pytest.raises(ValueError, match=REASON[want]):
            cast(engine, team)
    # branch alternatives of the assigned role
    alt = outcome(lambda: Experiment(name="e", scenario=engine.__name__, seeds=[0], role=assigned,
                                     agents=[ALTERNATIVE[assigned]], cast={other: PARTNER[other]},
                                     branching={"of_agents": [ALTERNATIVE[assigned]], "alternatives": [name]}))
    assert alt == ("accepted" if want == "scripted" else "refused")   # a model alternative: the existing switch rule
    assert len(submissions) == (1 if want in ("model", "scripted") else 0)


ALL_ROLES = [(n, d) for n in (MODEL, SCRIPT) for d in ("none", "triage", "doctor", "both")]


@pytest.mark.parametrize("name,declared_by", ALL_ROLES, ids=[f"{n}-declared-by:{d}" for n, d in ALL_ROLES])
def test_one_agent_for_every_role_is_resolved_in_each(monkeypatch, submissions, name, declared_by):
    """The CLI and an agent given without roles serve every deciding role: a refusal in any refuses the request."""
    roles = {"none": [], "triage": ["triage"], "doctor": ["doctor"], "both": ["triage", "doctor"]}[declared_by]
    engine = triage_with(monkeypatch, name, roles)
    if name == MODEL:
        want = "model" if not roles else "ambiguous"           # a collision in any served role
    else:
        want = "scripted" if len(roles) == 2 else "refused"    # needed as a script in every served role
    got = [outcome(lambda: workflow.encounter.to_dict(0, name, scenario=engine.__name__)),
           outcome(lambda: workflow.run_world(0, name, scenario=engine.__name__)),
           outcome(lambda: workflow.main(["--scenario", engine.__name__, "--agent", name, "--seed", "0"]))]
    if want in ("model", "scripted"):
        assert got == ["accepted", "submit", "submit"]
        assert ("ollama" in json.dumps(workflow.encounter.to_dict(0, name, scenario=engine.__name__))) is (want == "model")
    else:
        assert got == ["refused"] * 3 and submissions == []


# ---------------------------------------------------------------- bounds and role counts

@pytest.mark.parametrize("triage,doctor,roles", [
    ("by_pain", "by_exam", 0), ("by_pain", MODEL, 1), (MODEL, "by_exam", 1), (MODEL, MODEL, 2)])
def test_bounds_without_an_informant(monkeypatch, triage, doctor, roles):
    engine = triage_with(monkeypatch, "unused", [], informant=False)
    assert not hasattr(engine, "informant")
    exp = Experiment(name="e", scenario=engine.__name__, seeds=[0], worlds={"patients": [4]}, max_runs=20,
                     max_moments=90, role="triage", agents=[triage], cast={"doctor": doctor})
    assert _model_roles(exp, triage) == roles                                   # the role count on its own
    b = execution_bound(exp)                                    # S4b follow-up: model decisions, not requests
    assert b["model_decisions_at_most"] == 7200 * roles                     # 1 seed x 20 runs x 90 moments x 4
    assert b["provider_requests_at_most"] == ("unknown" if roles else 0)


def test_with_the_triage_informant_the_bound_stays_unknown():
    exp = Experiment(name="e", scenario="triage_desk", seeds=[0], worlds={"patients": [4]}, max_runs=20,
                     max_moments=90, role="triage", agents=[MODEL], cast={"doctor": MODEL})
    assert _model_roles(exp, MODEL) == 2
    assert execution_bound(exp)["provider_requests_at_most"] == "unknown"


# ---------------------------------------------------------------- retained controls

def test_retained_controls(submissions):
    assert outcome(lambda: workflow.run_world(0, MODEL, scenario="triage_desk")) == "submit"          # shared model
    assert Experiment(name="e", scenario="illness_x", seeds=[1],
                      agents=["scan_now", "ollama:qwen3>ollama:qwen3@3"]).agents          # same-model switch
    assert outcome(lambda: workflow.run_world(0, "openai:lab/")) == "refused"             # no identity
    assert outcome(lambda: workflow.run_world(0, "ollama:")) == "refused"                 # offline refusal
    assert len(submissions) == 1
