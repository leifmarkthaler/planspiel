"""S3 corrections (0.5.5): replay accounting over every decision family, and the stated role limit everywhere.

1. A branch's executed agent calls are its logical decisions minus the decisions Gleitzeit reused. Every reused
   decision counts once, whatever made it: a model decision (0.5.5 `agent-<tok>#k[i]`, 0.5.4 `agent#k[i]`) or a
   scripted one (`decide#k[i]`, `decide_<role>#k[i]`, `scripted-<tok>#k[i]`). The steps inside a model decision
   (`_request`, `_model`, `_read`, `_check`, prompt, form, bind, 0.5.4's `read_action`) and the maps' collectors
   (`model-<tok>#k`, `decide#k`) are not decisions. Before this correction a single model decision made every
   scripted one invisible.
2. A deciding role's name is at most 64 UTF-8 bytes - for every deciding role, whatever its agent: a shared
   scripted agent, a shared model agent or a cast; refused when an experiment is validated and before anything is
   submitted, for initial and restored worlds. A role that does not decide (an informant) is not limited."""
import json
import sys

import pytest

sys.path.insert(0, __file__.rsplit("/", 1)[0] + "/reference")
import roles_world  # noqa: E402

from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, core, names, workflow  # noqa: E402
from planspiel.experiment import Experiment  # noqa: E402


class Run:
    def __init__(self, tasks):
        self.tasks = tasks


R = {"reused_from": "task-in-the-original"}
T, D = names.tok("triage"), names.tok("doctor")


def model_decision_tasks(tok, k, i, reused):
    """Every task one 0.5.5 model decision makes - all reused or none."""
    x = R if reused else {}
    return {f"{n}#{k}[{i}]": dict(x) for n in (f"prompt-{tok}", f"form-{tok}", f"agent-{tok}_request",
                                              f"agent-{tok}_model", f"agent-{tok}_read", f"agent-{tok}_check",
                                              f"agent-{tok}", f"bind-{tok}")}


def together_branch(changed):
    """roles_world_together, two subjects, a replay branch after decision 1: moment 1 (triage model, doctor
    scripted) reused; at moment 2 the triage model decision reused (same input), the doctor's scripted decision
    reused unless the branch changes the doctor's policy."""
    tasks = {"admit": R, "course": {}, f"due-{T}#1": R, f"due-{D}#1": R, f"model-{T}#1": R, "decide_doctor#1": R,
             "advance#1": R, f"due-{T}#2": {}, f"due-{D}#2": {}, f"model-{T}#2": {}, "decide_doctor#2": {},
             "advance#2": {}}
    tasks.update(model_decision_tasks(T, 1, 0, True))
    tasks.update(model_decision_tasks(T, 2, 0, True))
    tasks["decide_doctor#1[0]"] = dict(R)
    tasks["decide_doctor#2[0]"] = {} if changed else dict(R)
    return Run(tasks)


def test_the_reported_branch_case():
    logical = 4                                                        # 2 moments x 2 roles
    assert logical - branch.reused_calls(together_branch(changed=False)) == 0
    assert logical - branch.reused_calls(together_branch(changed=True)) == 1
    ratios = [(logical - branch.reused_calls(together_branch(c))) / logical for c in (False, True)]
    assert sum(ratios) / len(ratios) == 0.125                          # E4's mean branch/full agent-call ratio


def test_every_family_counts_once_and_nothing_else_counts():
    tasks = {}
    tasks.update(model_decision_tasks(T, 1, 0, True))                  # one 0.5.5 model decision
    tasks.update({"agent#2[0]": R, "prompt#2[0]": R, "read_action#2[0]": R})     # one 0.5.4 model decision
    tasks.update({"decide#3[0]": R, "decide_doctor#3[0]": R, "decide_red-team#3[0]": R,
                  f"scripted-{names.tok('red.team')}#3[0]": R})       # four scripted decisions, every family
    tasks.update({"decide#3": R, f"model-{T}#1": R, "decide_doctor#3": R, "advance#1": R, f"due-{T}#1": R})
    tasks.update({"decide#4[0]": {}, f"agent-{T}#4[0]": {}})          # not reused
    assert branch.reused_calls(Run(tasks)) == 6


def test_pure_controls_and_empty_maps():
    pure_model = {}
    pure_model.update(model_decision_tasks(T, 1, 0, True))
    pure_model.update(model_decision_tasks(T, 2, 0, False))
    assert branch.reused_calls(Run(pure_model)) == 1
    pure_script = {"decide#1[0]": R, "decide#1[1]": R, "decide#2[0]": {}}
    assert branch.reused_calls(Run(pure_script)) == 2
    empty_maps = {f"model-{T}#1": R, "decide_doctor#1": R, f"due-{T}#1": R, f"due-{D}#1": R}   # nobody due
    assert branch.reused_calls(Run(empty_maps)) == 0
    historical = {"agent#1[0]": R, "agent#2[0]": R, "read_action#1[0]": R, "decide#1": R}
    assert branch.reused_calls(Run(historical)) == 2


# ---------------------------------------------------------------- the role limit

ASCII64, ASCII65 = "r" * 64, "r" * 65
MULTI64, MULTI65 = "r" + "é" * 31 + "x", "r" + "é" * 31 + "xy"


@pytest.fixture
def long_roles():
    made = {}
    for label, role in (("a64", ASCII64), ("a65", ASCII65), ("m64", MULTI64), ("m65", MULTI65)):
        made[label] = roles_world.build(f"rw_single_{label}", [role], "subject")
        made[label + "_cast"] = roles_world.build(f"rw_cast_{label}", ["triage", role], "subject")
    return made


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


@pytest.mark.parametrize("label", ["a64", "a65", "m64", "m65"])
@pytest.mark.parametrize("agent", ["first", "ollama:m"])
def test_the_limit_on_every_path(long_roles, submissions, label, agent):
    single, cast_mod = long_roles[label], long_roles[label + "_cast"]
    role = [r for r in cast_mod.ROLES if r != "triage"][0]
    over = label.endswith("65")
    want = ("refused", "refused") if over else ("accepted", "submit")
    state = single.initial_state(1)
    paths = {
        "shared, initial graph": lambda: workflow.encounter.to_dict(1, agent, scenario=single.__name__),
        "shared, restored graph": lambda: branch.encounter_from.to_dict(state, agent, "p", 0, core.digest(state),
                                                                       scenario=single.__name__, source=recorded(state, "p")),
        "shared, run_world": lambda: workflow.run_world(1, agent, scenario=single.__name__, world={"subjects": 1}),
        "shared, CLI": lambda: workflow.main(["--scenario", single.__name__, "--agent", agent,       # S4b: a world
                                              "--world", '{"subjects": 1}']),                        # admit accepts
        "cast, initial graph": lambda: workflow.encounter.to_dict(1, {"triage": "first", role: agent},
                                                                  scenario=cast_mod.__name__),
        "cast, run_world": lambda: workflow.run_world(1, {"triage": "first", role: agent}, scenario=cast_mod.__name__,
                                                      world={"subjects": 1}),
        "experiment, shared": lambda: Experiment(name="e", scenario=single.__name__, seeds=[1],
                                                 agents=["second", agent] if agent != "second" else [agent]),
        "experiment, cast": lambda: Experiment(name="e", scenario=cast_mod.__name__, seeds=[1], role="triage",
                                               agents=["first"], cast={role: agent}),
    }
    got = {name: outcome(fn) for name, fn in paths.items()}
    for name, result in got.items():
        expect = "refused" if over else ("submit" if "run_world" in name or "CLI" in name else "accepted")
        assert result == expect, (name, result)
    if over:
        assert submissions == []
        with pytest.raises(ValueError, match="64 UTF-8 bytes"):
            workflow.encounter.to_dict(1, agent, scenario=single.__name__)


def test_an_informant_role_is_not_limited():
    m = roles_world.build("rw_informant", ["triage"], "subject")
    m.ROLES = {**m.ROLES, ASCII65: {"doc": "answers, does not decide", "decides": False}}
    from planspiel.scenarios import deciding
    assert deciding(m) == ["triage"]
    assert workflow.encounter.to_dict(1, "first", scenario="rw_informant")
    assert Experiment(name="e", scenario="rw_informant", seeds=[1], agents=["first", "second"])


def test_valid_historical_names_stay_within_the_limit():
    d = json.dumps(workflow.encounter.to_dict(1, {"triage": "first", "doctor": "second"}, scenario="roles_world_cast"))
    assert '"decide_triage"' in d and '"decide_doctor"' in d
