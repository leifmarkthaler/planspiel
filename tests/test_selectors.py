"""Model selector identity (0.5.5): one table of agent specs through every entry point.

Gleitzeit's public `decisions.parse_selector` is the authority for model selectors: an identity or its refusal.
Planspiel keeps its own syntax around them - a scripted policy, a switch A>B@k, an intervention A!k=<action> -
and its existing restrictions. A scripted policy or a model agent; a model agent uses a model backend, named by
its actual route (Ollama, OpenAI-compatible), never by a guessed location - an endpoint alias such as `local` is
the operator's name. An OpenAI-compatible selector is recognised, never run as Ollama or as a script; this
version declines it before anything is submitted. Every model agent counts as non-deterministic for the
repeatability checks, and each model role counts once in the execution bound. A static refusal submits no run
(so no provider request can follow)."""
import json

import pytest

from gleitzeit import decisions
from planspiel import selectors, workflow
from planspiel.experiment import Experiment, deterministic
from planspiel.scenarios import cast, load, switch_problem

INTERVENTION = 'scan_now!2={"action": "wait"}'
# 0.5.5 S3: an OpenAI-compatible model agent runs through gz.model_decision like an Ollama one (it was recognised
# and declined before S3)
RUNNABLE = ("scripted", "ollama", "openai")

# (spec, kind, reason substring for a refusal)
#   scripted   a scripted policy, a scripted switch or a scripted intervention
#   ollama     an Ollama model agent (alone, or the same model on both sides of a switch)
#   openai     an OpenAI-compatible model agent: recognised, declined before submission by this version
#   refused    no identity (Gleitzeit's refusal - reason None: its own message - or Planspiel's syntax)
TABLE = [
    ("scan_now", "scripted", None),
    ("ollama:qwen3:4b", "ollama", None),
    ("ollama:library/qwen3:4b", "ollama", None),                    # slashes in an Ollama model name
    ("openai:lab/m", "openai", None),
    ("openai:lab/org/m:v1", "openai", None),                    # more slashes: endpoint 'lab'
    ("openai:local/team/model", "openai", None),                # alias 'local': a name, not a location
    ("openai:lab/team/model", "openai", None),
    ("openai:lab/qwen3:4b", "openai", None),                    # same model spelling as ollama:qwen3:4b
    ("local:qwen3:4b", "refused", None),                           # no provider is guessed
    ("hosted:lab/team/model", "refused", None),
    ("vllm:model", "refused", None),
    ("https://invalid.example/v1", "refused", None),
    ("openai:lab", "refused", "endpoint alias and model are both needed"),
    ("openai:/m", "refused", "endpoint alias and model are both needed"),      # a missing alias
    ("openai:lab/", "refused", "endpoint alias and model are both needed"),
    ("openai:http://host/m", "refused", "not a URL"),
    ("ollama:http://localhost:11434/qwen3", "refused", "not a URL"),
    ("ollama:", "refused", "the model name is missing"),
    ("OLLAMA:qwen3", "refused", "the provider is never guessed"),
    ("anthropic:lab/m", "refused", "the provider is never guessed"),
    ("ollama:qwen3 4b", "refused", "no spaces"),
    ("ollama:qwen3@4b", "refused", "switch"),                       # '@', '>' or '!' in a model: ambiguous
    ("ollama:q!x", "refused", "an intervention is A!k="),
    ("scan_now>no_scan@3", "scripted", None),
    ("ollama:qwen3>ollama:qwen3@3", "ollama", None),                # one model on both sides
    ("ollama:qwen3>scan_now@3", "refused", "between a scripted and a model agent"),
    ("scan_now>ollama:qwen3@3", "refused", "between a scripted and a model agent"),
    ("ollama:qwen3>ollama:llama3@3", "refused", "between two models"),
    ("ollama:qwen3>openai:lab/m@3", "refused", "between two models"),
    ("openai:lab/m>openai:lab/m@3", "openai", None),
    ("scan_now>no_scan@x", "refused", "A>B@k"),
    (INTERVENTION, "scripted", None),
    ('ollama:qwen3!2={"action": "wait"}', "refused", "continues a scripted policy"),
    ('openai:lab/m!2={"action": "wait"}', "refused", "continues a scripted policy"),
]
IDS = [t[0] for t in TABLE]


def plain(spec):
    return ">" not in spec and "!" not in spec


def _reason(spec, reason):
    """The expected reason: as given, or - None - Gleitzeit's own refusal message for the selector."""
    if reason is not None:
        return reason
    with pytest.raises(decisions.RequestRefused) as e:
        decisions.parse_selector(spec)
    return str(e.value)


# ---------------------------------------------------------------- the identity itself

@pytest.mark.parametrize("spec,kind,reason", TABLE, ids=IDS)
def test_identity_against_the_pinned_public_interface(spec, kind, reason):
    if kind == "refused":
        with pytest.raises(selectors.AgentRefused) as ours:
            selectors.classify(spec)
        assert reason is None or reason in str(ours.value)
        if plain(spec) and not any(c in spec for c in "@!"):          # Gleitzeit's own refusal is the reason given
            with pytest.raises(decisions.RequestRefused) as gz_refusal:
                decisions.parse_selector(spec)
            assert str(gz_refusal.value) in str(ours.value)
        return
    found = selectors.classify(spec)
    for part in found["agents"]:
        if part["kind"] == "model":
            sel = decisions.parse_selector(part["identity"])
            assert {k: part[k] for k in sel} == sel                    # identity exactly as Gleitzeit gives it
    kinds = {p["kind"] for p in found["agents"]}
    assert kinds == ({"scripted"} if kind == "scripted" else {"model"})
    if kind in ("ollama", "openai"):
        assert {p["provider"] for p in found["agents"]} == {"ollama" if kind == "ollama" else "openai"}


@pytest.mark.parametrize("spec,kind,reason", TABLE, ids=IDS)
def test_what_this_version_can_run(spec, kind, reason):
    problem = selectors.run_problem(spec)
    if kind in RUNNABLE:
        assert problem is None
    else:
        assert problem and _reason(spec, reason) in problem


def test_a_selector_with_planspiel_syntax_characters_names_the_ambiguity():
    with pytest.raises(selectors.AgentRefused, match="switch"):
        selectors.classify("ollama:qwen3@4b")
    assert decisions.parse_selector("ollama:qwen3@4b")["model"] == "qwen3@4b"   # Gleitzeit alone would accept it


# ---------------------------------------------------------------- scenario and cast handling

@pytest.mark.parametrize("spec,kind,reason", TABLE, ids=IDS)
def test_cast(spec, kind, reason):
    engine = load("illness_x")
    if kind in RUNNABLE:
        assert cast(engine, spec) == {"patient": spec}
    else:
        with pytest.raises(ValueError) as e:
            cast(engine, spec)
        assert _reason(spec, reason) in str(e.value)


@pytest.mark.parametrize("spec,kind,reason", TABLE, ids=IDS)
def test_switch_problem_keeps_its_restrictions_and_knows_every_model_route(spec, kind, reason):
    problem = switch_problem(spec)
    if ">" in spec or "!" in spec:
        if kind in ("scripted", "ollama", "openai"):
            assert problem is None
        else:
            assert problem and _reason(spec, reason) in problem
    else:
        assert problem is None                       # a plain spec is no switch: its identity is judged elsewhere


def test_roles_sharing_a_selector_keep_their_own_identity():
    engine = load("triage_desk")
    both = cast(engine, {"triage": "ollama:qwen3:4b", "doctor": "ollama:qwen3:4b"})
    assert both == {"triage": "ollama:qwen3:4b", "doctor": "ollama:qwen3:4b"}
    assert cast(engine, {"triage": "ollama:qwen3:4b", "doctor": "openai:lab/m"})["doctor"] == "openai:lab/m"
    with pytest.raises(ValueError, match="the provider is never guessed"):
        cast(engine, {"triage": "Ollama:qwen3:4b", "doctor": "by_exam"})


# ---------------------------------------------------------------- experiment files

@pytest.mark.parametrize("spec,kind,reason", [t for t in TABLE if plain(t[0])], ids=[t[0] for t in TABLE if plain(t[0])])
def test_experiment_files(spec, kind, reason):
    exp = dict(name="e", scenario="illness_x", seeds=[1], agents=["scan_now", spec] if spec != "scan_now" else [spec])
    if kind in RUNNABLE:
        assert Experiment(**exp).agents[-1] == spec
    else:
        with pytest.raises(ValueError) as e:
            Experiment(**exp)
        assert _reason(spec, reason) in str(e.value)


def test_an_unknown_scripted_policy_is_still_refused():
    with pytest.raises(ValueError, match="unknown agents"):
        Experiment(name="e", scenario="illness_x", seeds=[1], agents=["scan_now", "scan_soon"])


def test_experiment_cast_and_branching_use_the_same_rule():
    base = dict(name="e", scenario="triage_desk", seeds=[1], role="triage", agents=["by_pain", "all_urgent"])
    assert Experiment(**base, cast={"doctor": "ollama:qwen3:4b"}).cast == {"doctor": "ollama:qwen3:4b"}
    assert Experiment(**base, cast={"doctor": "openai:lab/m"}).cast == {"doctor": "openai:lab/m"}
    with pytest.raises(ValueError, match="no spaces"):
        Experiment(**base, cast={"doctor": "ollama:a b"})
    with pytest.raises(ValueError, match="between a scripted and a model agent"):     # the switch rule, as for Ollama
        Experiment(name="e", scenario="illness_x", seeds=[1], agents=["scan_now"],
                   branching={"of_agents": ["scan_now"], "alternatives": ["openai:lab/m"]})


# ---------------------------------------------------------------- repeatability

@pytest.mark.parametrize("spec,kind,reason", TABLE, ids=IDS)
def test_every_model_agent_is_non_deterministic(spec, kind, reason):
    if kind == "scripted":
        assert deterministic(spec)
    elif kind in ("ollama", "openai"):
        assert not deterministic(spec)
    elif ":" in spec.split(">")[0].split("!")[0] or ":" in spec.split(">")[-1]:
        assert not deterministic(spec)               # a model candidate, valid or not, is never assumed exact


def test_deterministic_needs_no_gleitzeit_and_reads_casts():
    assert deterministic({"triage": "by_pain", "doctor": "by_exam"})
    assert not deterministic({"triage": "by_pain", "doctor": "openai:lab/m"})
    assert not deterministic({"triage": "by_pain", "doctor": "ollama:qwen3"})


# ---------------------------------------------------------------- the workflow: graph build and CLI

class Submitted(Exception):
    pass


@pytest.fixture
def submissions(monkeypatch):
    """Every submission to Gleitzeit is recorded and stopped (no server is reached in these tests)."""
    seen = []

    async def submit(self, definition, *a, **k):
        seen.append(definition)
        raise Submitted(definition.get("name"))
    from gleitzeit.client import GleitzeitClient
    monkeypatch.setattr(GleitzeitClient, "submit_workflow", submit)
    return seen


@pytest.mark.parametrize("spec,kind,reason", TABLE, ids=IDS)
def test_graph_build(spec, kind, reason):
    if kind in RUNNABLE:
        definition = workflow.encounter.to_dict(7, spec)
        text = json.dumps(definition)
        if kind in ("ollama", "openai"):
            model = selectors.classify(spec)["agents"][0]["model"]
            assert json.dumps(model) in text
    else:
        with pytest.raises(ValueError) as e:
            workflow.encounter.to_dict(7, spec)
        assert _reason(spec, reason) in str(e.value)


def test_an_openai_compatible_selector_is_never_built_as_ollama_or_as_a_script():
    text = json.dumps(workflow.encounter.to_dict(7, "openai:lab/m"))
    assert '"openai/chat"' in text and '"ollama/generate"' not in text           # its own route
    assert '"decide"' not in text                                                # not a script


@pytest.mark.parametrize("spec,kind,reason", TABLE, ids=IDS)
def test_cli(spec, kind, reason, submissions):
    if kind in RUNNABLE:
        with pytest.raises(Submitted):
            workflow.main(["--agent", spec, "--seed", "7"])
        assert len(submissions) == 1                       # it got as far as submitting, once
    else:
        with pytest.raises(SystemExit) as e:
            workflow.main(["--agent", spec, "--seed", "7"])
        assert _reason(spec, reason) in str(e.value)
        assert submissions == []                           # refused before anything was submitted


def test_a_static_refusal_in_run_world_submits_nothing(submissions):
    for spec, kind, reason in TABLE:
        if kind == "refused":
            with pytest.raises(ValueError):
                workflow.run_world(7, spec)
    assert submissions == []


# ---------------------------------------------------------------- provider-neutral identity (revision 2)

def test_aliases_and_routes_give_distinct_identities_and_no_location():
    local, lab = (selectors.classify(s)["agents"][0] for s in ("openai:local/team/model", "openai:lab/team/model"))
    assert (local["endpoint"], local["model"]) == ("local", "team/model")      # 'team/model' kept intact
    assert (lab["endpoint"], lab["model"]) == ("lab", "team/model")
    assert local["identity"] != lab["identity"]
    same_spelling = [selectors.classify(s)["agents"][0] for s in ("ollama:qwen3:4b", "openai:lab/qwen3:4b")]
    assert same_spelling[0]["model"] == same_spelling[1]["model"] == "qwen3:4b"
    assert same_spelling[0]["identity"] != same_spelling[1]["identity"]
    assert not any(deterministic(p["identity"]) for p in [local, lab] + same_spelling)
    for part in [local, lab] + same_spelling:                                  # nothing claims where it runs
        assert set(part) == {"kind", "provider", "endpoint", "model", "identity"}


def test_messages_and_help_name_the_route_not_a_location():
    assert selectors.run_problem("openai:local/team/model") is None
    words = " ".join([selectors.__doc__, workflow_help()]).lower()
    for word in ("hosted", "local model", "local (ollama"):
        assert word not in words, word


def workflow_help():
    import contextlib
    import io
    out = io.StringIO()
    with contextlib.redirect_stdout(out), pytest.raises(SystemExit):
        workflow.main(["--help"])
    return out.getvalue()


class _Exp:
    """An experiment's cast in isolation - the counting layer only, without admission."""
    def __init__(self, cast):
        self.cast = cast

    def cast_of(self, spec):
        return {**self.cast, "triage": spec}


@pytest.mark.parametrize("triage,doctor,roles", [
    ("openai:local/team/model", "openai:lab/team/model", 2),      # two aliases
    ("openai:lab/team/model", "openai:lab/team/model", 2),        # two roles sharing one selector
    ("ollama:qwen3:4b", "openai:lab/qwen3:4b", 2),                # one agent on each route
    ("ollama:qwen3:4b", "ollama:qwen3:4b", 2),
    ("by_pain", "openai:lab/team/model", 1),                      # a scripted role beside one model
    ("by_pain", "ollama:qwen3:4b", 1),
    ("by_pain", "by_exam", 0),                                    # two scripted roles
])
def test_each_model_role_counts_once(triage, doctor, roles):
    from planspiel.experiment import _model_roles
    assert _model_roles(_Exp({"doctor": doctor}), triage) == roles


def test_the_execution_bound_counts_model_roles_of_an_admitted_experiment():
    from planspiel.experiment import _model_roles, execution_bound
    exp = Experiment(name="e", scenario="triage_desk", seeds=[1], role="triage",
                     agents=["by_pain", "ollama:qwen3:4b"], cast={"doctor": "ollama:qwen3:4b"})
    assert [_model_roles(exp, a) for a in exp.agents] == [1, 2]
    bound = execution_bound(exp)
    assert bound                                                  # a planned bound - not a count of requests
