"""A literal "<<" is a key, not a merge (0.5.5, S4 correction 3, item 1). YAML merges are recognised by the resolved
node tag (tag:yaml.org,2002:merge) only: a quoted '<<' or "<<" and !!str << are ordinary keys - here the name of a
role - and two different values under them are refused like any duplicate, naming the setting and path."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
from planspiel import settings  # noqa: E402
from planspiel.experiment import Experiment, read_file  # noqa: E402

HEAD = """name: test-input
scenario: audit_angles
worlds: {{subjects: [1]}}
seeds: [11]
role: "<<"
agents: ["ollama:choice-a"]
cast: {{triage: first}}
options: {{roles: {{{a}: {{seed: {x}}}, {b}: {{seed: {y}}}}}}}
"""
KEYS = ['"<<"', "'<<'", "!!str <<"]


@pytest.mark.parametrize("a", KEYS)
@pytest.mark.parametrize("b", KEYS)
@pytest.mark.parametrize("x,y", [(5, 8), (8, 5)])
def test_two_values_for_the_literal_role_are_refused(a, b, x, y):
    with pytest.raises(ValueError) as e:
        settings.read_yaml(HEAD.format(a=a, b=b, x=x, y=y))
    assert "options.roles.<<: two different values for 'seed'" in str(e.value) and str(x) in str(e.value), str(e.value)


def test_the_reproduced_experiment_through_the_file_route(tmp_path):
    p = tmp_path / "e.yaml"
    p.write_text(HEAD.format(a='"<<"', b='"<<"', x=5, y=8))
    with pytest.raises(ValueError, match=r"options\.roles\.<<: two different values for 'seed': 5 and 8"):
        read_file(str(p))


@pytest.mark.parametrize("key", KEYS)
def test_a_single_literal_role_and_equal_copies_work(key):
    for text in (HEAD.replace(", {b}: {{seed: {y}}}", "").format(a=key, x=5),
                 HEAD.format(a=key, b='"<<"', x=5, y=5)):
        raw = settings.read_yaml(text)
        assert raw["options"] == {"roles": {"<<": {"seed": 5}}}
        e = Experiment(**raw)
        assert settings.plan(e.cast_of("ollama:choice-a"), "audit_angles", e.options)["<<"]["sent"] == \
            {"seed": 5, "think": False}


def test_a_real_merge_beside_the_literal_role():
    text = HEAD.replace('options: {{roles: {{{a}: {{seed: {x}}}, {b}: {{seed: {y}}}}}}}',
                        'x-d: &d {{seed: 3}}\noptions: {{roles: {{"<<": {{<<: *d, temperature: 0}}, triage: {{<<: [{{seed: 1, seed: 2}}]}}}}}}').format()
    with pytest.raises(ValueError, match=r"options\.roles\.triage: two different values for 'seed'"):
        settings.read_yaml(text)
    ok = HEAD.replace('options: {{roles: {{{a}: {{seed: {x}}}, {b}: {{seed: {y}}}}}}}',
                      'x-d: &d {{seed: 3}}\noptions: {{roles: {{"<<": {{<<: *d, temperature: 0}}}}}}').format()
    assert settings.read_yaml(ok)["options"] == {"roles": {"<<": {"seed": 3, "temperature": 0}}}
