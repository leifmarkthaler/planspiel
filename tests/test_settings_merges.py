"""Conflicting settings inside YAML merge sources (0.5.5, S4 correction 2, item 1).

Every mapping that supplies settings is checked for an explicit key written twice with two values: the literal
`options:` blocks, mappings merged into them (<<: a mapping, a sequence of mappings, a merge inside a merge source,
an alias to any of these), mappings merged at the document's root that carry `options`, and the same inside `roles`
and selector blocks. The refusal names the effective setting path. YAML's own merge rules are kept: an explicit key
overrides an inherited one, an earlier source in a merge sequence wins over a later one - those are not two values
at one place. Equal copies, reordered keys and type-sensitive comparison as before."""
import html
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from planspiel import settings  # noqa: E402

HEAD = "name: e\nscenario: roles_world_cast\nseeds: [1]\nrole: doctor\nagents: ['ollama:choice-a']\ncast: {triage: first}\n"


def refusal(text):
    with pytest.raises(ValueError) as e:
        settings.read_yaml(HEAD + text)
    return str(e.value)


# the brief's independent examples, each in both orders: (YAML, the effective place, the two values)
EXAMPLES = [
    ("<<: {{options: {{seed: {a}, seed: {b}}}}}\n", "options"),
    ("<<: {{options: {{seed: {a}}}, options: {{seed: {b}}}}}\n", "options"),
    ("options: {{<<: [{{seed: {a}, seed: {b}}}]}}\n", "options"),
    ("options: {{roles: {{doctor: {{<<: [{{seed: {a}, seed: {b}}}]}}}}}}\n", "options.roles.doctor"),
    ("options: {{'ollama:choice-a': {{<<: [{{seed: {a}, seed: {b}}}]}}}}\n", "options.ollama:choice-a"),
]
PAIRS = [("5", "8"), ("2", "9"), ("false", "0"), ("true", "1"), ("2", "6")]


@pytest.mark.parametrize("i", range(len(EXAMPLES)))
@pytest.mark.parametrize("reverse", [False, True], ids=["order", "reversed"])
def test_the_briefs_examples_are_refused_in_either_order(i, reverse):
    template, where = EXAMPLES[i]
    a, b = PAIRS[i][::-1] if reverse else PAIRS[i]
    got = refusal(template.format(a=a, b=b))
    assert f"{where}: two different values for 'seed'" in got or (i == 1 and "'seed'" in got and where in got), got
    assert a in got and b in got, got


def test_a_merge_source_and_a_merge_sequence_get_the_same_refusal():
    one = refusal("options: {<<: {seed: 1, seed: 2}}\n")
    seq = refusal("options: {<<: [{seed: 1, seed: 2}]}\n")
    assert one == seq == "options: two different values for 'seed': 1 and 2"


def test_an_alias_a_merge_chain_and_a_later_sequence_member():
    assert "'seed'" in refusal("x-defaults: &bad {seed: 1, seed: 2}\noptions: {<<: *bad}\n")             # an alias
    assert "'seed'" in refusal("x-defaults: &bad {seed: 1, seed: 2}\noptions: {<<: [{top_k: 1}, *bad]}\n")
    assert "'seed'" in refusal("options: {<<: {<<: {seed: 1, seed: 2}}}\n")                               # a chain
    assert "'seed'" in refusal("options: {<<: [{temperature: 0}, {seed: 1, seed: 2}]}\n")                 # not first
    assert "'top_k'" in refusal("options: {<<: [{temperature: 0}, {<<: [{seed: 1}, {top_k: 1, top_k: 2}]}]}\n")
    assert "options.roles.doctor" in refusal(
        "x-r: &r {seed: true, seed: 1}\noptions: {roles: {doctor: {<<: [{temperature: 0}, *r]}}}\n")
    assert "options" in refusal("<<: [{name: e}, {options: {seed: 5, seed: 8}}]\n")                       # root seq
    assert "options" in refusal("<<: {<<: {options: {seed: 5, seed: 8}}}\n")                              # root chain


def test_type_sensitive_inside_merge_sources():
    assert "1.0" in refusal("options: {<<: [{seed: 1, seed: 1.0}]}\n")
    assert "null" in refusal("options: {<<: {seed: null, seed: 3}}\n")


@pytest.mark.parametrize("text,expect", [
    ("options: {<<: [{seed: 2}], seed: 4}\n", {"seed": 4}),                             # explicit override
    ("options: {<<: {seed: 1}, seed: 2}\n", {"seed": 2}),
    ("options: {<<: [{seed: 1}, {seed: 2}]}\n", {"seed": 1}),                           # merge priority
    ("options: {<<: [{seed: 1, seed: 1}]}\n", {"seed": 1}),                             # an equal copy
    ("options: {<<: {seed: 1, temperature: 0}, roles: {doctor: {seed: 3}}}\n", {"seed": 1, "temperature": 0,
                                                                                "roles": {"doctor": {"seed": 3}}}),
    ("<<: {options: {seed: 1}}\noptions: {seed: 2}\n", {"seed": 2}),                    # inherited vs explicit
    ("x-d: &d {seed: 1, temperature: 0}\noptions: {<<: *d, seed: 5}\n", {"seed": 5, "temperature": 0}),
])
def test_yaml_merge_rules_are_kept(text, expect):
    assert settings.read_yaml(HEAD + text)["options"] == expect


# ---------------------------------------------------------------- the experiment file and Studio

def test_the_experiment_file_reader(tmp_path):
    from planspiel.experiment import read_file
    p = tmp_path / "e.yaml"
    p.write_text(HEAD + "options: {<<: [{seed: 1, seed: 2}]}\n")
    with pytest.raises(ValueError, match="'seed'"):
        read_file(str(p))


from test_settings_sources import MODEL, STUDIO_EXPERIMENT, save, studio  # noqa: E402,F401
from planspiel.studio import execution  # noqa: E402
from planspiel.studio.source import to_source  # noqa: E402

STUDIO_CONFLICTS = [                       # the Studio fixture's model role is `patient`
    "options: {<<: [{seed: 1, seed: 2}]}\n",
    "options: {roles: {patient: {<<: [{seed: true, seed: 1}]}}}\n",
    "options: {'ollama:m': {<<: [{seed: 2, seed: 6}]}}\n",
    "<<: {options: {seed: 5, seed: 8}}\n",
]


@pytest.mark.parametrize("block", STUDIO_CONFLICTS, ids=["options-seq", "role-seq", "selector-seq", "root"])
def test_studio_refuses_a_merge_conflict_before_a_snapshot(studio, block):
    c, ws, draft, launcher = studio
    text = STUDIO_EXPERIMENT.format(options=block)
    raw, problems = execution.check_experiment(text, MODEL)
    assert raw is None and any("'seed'" in p for p in problems), problems
    r = c.post(f"/drafts/{draft}/experiment/check", data={"source": to_source(MODEL), "experiment": text})
    assert "'seed'" in html.unescape(r.text)
    revision = save(c, draft, block, 1)                                   # the draft stays editable
    r = c.post(f"/drafts/{draft}/snapshot", data={"revision": str(revision)})
    assert "HX-Redirect" not in r.headers and "'seed'" in html.unescape(r.text)
    assert [n for n in os.listdir(os.path.join(ws.root, "snapshots")) if not n.startswith(".")] == []
    assert launcher.calls == []


def test_studio_keeps_an_explicit_override_of_a_merge(studio):
    c, ws, draft, launcher = studio
    revision = save(c, draft, "options: {<<: [{seed: 2}], seed: 4}\n", 1)
    r = c.post(f"/drafts/{draft}/snapshot", data={"revision": str(revision)})
    assert "HX-Redirect" in r.headers, r.text
    snap = ws.snapshot(r.headers["HX-Redirect"].rsplit("/", 1)[1])
    assert snap["experiment"]["options"] == {"seed": 4}
    assert json.dumps(execution.plan(snap, "run")["experiment"]["options"]) == '{"seed": 4}'
