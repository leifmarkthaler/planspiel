"""The optional educational report mode: presentation only.

The standard report is unchanged and carries no extended explanations; the
educational one adds 'How to interpret this report' after it, with the same
numbers, warnings and decisions; rendering a saved result runs nothing and
changes nothing; links point to the calculation's revision and their sections
exist there."""

import copy
import json
import os
import re
import subprocess

import pytest

from planspiel import explain, report, validation
from planspiel.experiment import educational_keys, markdown

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAVED = [os.path.join(ROOT, "docs", "validation", f) for f in
         ("ademp2a-pilot-7033050.json", "ademp-final-9454736.json", "stats-benchmark-c0918fb.json")]
HEAD = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()


def _comparison(**kw):
    c = {"agent": "b", "reference": "a", "metric": "harmed", "safety": True, "better": "lower", "n": 40,
         "patients": 40, "difference": -0.1, "ci": [-0.2, -0.01], "favours": "b", "seeds": 12, "unit": None,
         "only_agent": 0, "only_reference": 0}
    c.update(kw)
    return c


def _summary(comparisons=None, commit=None, complete=4):
    return {"experiment": "t", "engine": {"source_digest": "sha256:abc", "commit": commit, "dirty": False,
                                          "gleitzeit": {"version": "v"}},
            "scenario": {"name": "s", "version": 1, "module": "m"}, "worlds": 4, "complete_worlds": complete,
            "gleitzeit_runs": 4, "wall_total_s": 0, "checks": [], "contention_events": 0,
            "outcomes": [{"agent": "a", "metric": "harmed", "safety": True, "better": "lower", "n": 40,
                          "patients": 40, "seeds": 12, "true": 4, "rate": 0.1, "ci95_seeds": [0.02, 0.2]}],
            "efficiency": [], "runs": [], "unverified_runs": [], "analysis": None,
            "comparisons": comparisons}


def _comparisons(*cs, family=1, estimand="patient_weighted"):
    return {"reference": "a", "alpha": 0.05, "estimand": estimand,
            "multiplicity": {"family": ["b", "c"][:family], "method": "bonferroni", "alpha_per_contrast": 0.05},
            "primary": [], "exploratory": list(cs), "primary_by_world": [], "operating_conditions": []}


def _load(path):
    with open(path) as f:
        return json.load(f)


# ---------------------------------------------------------------- modes

@pytest.mark.parametrize("path", SAVED)
def test_saved_results_render_in_both_modes_without_changing_them(path, monkeypatch):
    for name in ("run_ademp", "run_ademp2a", "run_setting"):          # rendering never simulates
        monkeypatch.setattr(validation, name, lambda *a, **k: pytest.fail("a simulation was started"))
    result = _load(path)
    before = copy.deepcopy(result)
    std = report.render(result)
    edu = report.render(result, educational=True)
    assert result == before
    assert "How to interpret this report" not in std and "Methodology references" in std
    assert edu.startswith(std) and "## How to interpret this report" in edu[len(std):]


def test_the_experiment_report_default_and_educational():
    s = _summary(_comparisons(_comparison()))
    before = copy.deepcopy(s)
    std, edu = markdown(s), markdown(s, educational=True)
    assert s == before
    assert "How to interpret this report" not in std
    assert edu.startswith(std.rstrip("\n")) and "How to interpret this report" in edu
    assert "cannot show how often its own intervals are right" in edu         # no claim of known truth
    assert "nothing here is evidence about any real system" in edu             # S11: neutral wording


# ---------------------------------------------------------------- what gets explained

def test_the_explanations_follow_the_content():
    plain = educational_keys(_summary(_comparisons(_comparison())))
    assert "favours_rule" in plain and "causal" in plain
    assert not {"degenerate", "bounds", "missing", "multiplicity", "estimand_seed"} & set(plain)
    hard = educational_keys(_summary(_comparisons(
        _comparison(degenerate=True, ci=[0.0, 0.0], favours=None),
        _comparison(incomplete_worlds=1, bounds={"lower": -0.3, "upper": 0.2, "subjects": 30, "missing_values": 4,
                                                 "worlds_unknown_size": 1}),
        _comparison(difference=None, ci=None, favours=None, few_seeds=True, seeds=0),   # zero complete pairs
        family=2, estimand="seed_weighted"), complete=3))
    assert {"degenerate", "bounds", "missing", "multiplicity", "estimand_seed", "few_seeds"} <= set(hard)
    edu = markdown(_summary(_comparisons(_comparison(bounds={"lower": -0.3, "upper": 0.2, "subjects": 30,
                                                             "missing_values": 4, "worlds_unknown_size": 1})),
                            complete=3), educational=True)
    assert "not a confidence interval" in edu and "number of subjects is unknown" in edu     # S11: subject wording
    assert "More seeds do not remove that bias" in edu


def test_the_ademp2a_example_is_taken_from_the_result_and_states_its_status():
    res = _load(SAVED[0])
    edu = validation.ademp2a_report(res, educational=True)
    example = edu[edu.index("### Worked example"):]
    assert "pilot - method development, not a finding" in example
    assert "A-strong-null-S100-subject_mnar_diff-q0.3" in example and "0.852" in example    # from the JSON
    assert "in the affected (agent's) arm" in example and "raw exclusion" in example
    final = validation.ademp2a_report({**res, "phase": "final2a"}, educational=True)
    assert "(final run;" in final
    assert "Sample containment:" in edu and "Population containment:" in edu


def test_a_saved_result_keeps_its_own_decision_rule():
    res = _load(SAVED[0])                                     # decided before amendments 2 and 3
    assert "the original rule, before amendments 2 and 3" in validation.ademp2a_report(res)


# ---------------------------------------------------------------- links and provenance

def test_links_are_pinned_to_the_calculation_and_their_sections_exist_there():
    if not HEAD:
        pytest.skip("no git repository")
    identity = {"commit": HEAD, "dirty": False}
    for key, (_, _, refs) in explain.BLOCKS.items():
        for path, heading in refs:
            text = explain.link(path, heading, identity)
            assert text.startswith("[") and f"/blob/{HEAD}/{path}" in text, (key, text)
            assert "did not exist" not in text, (key, text)


def test_every_anchor_matches_a_heading_of_the_current_documents():
    for _, _, refs in explain.BLOCKS.values():
        for path, heading in refs:
            if heading:
                with open(os.path.join(ROOT, path)) as f:
                    assert explain.slug(heading) in explain.headings(f.read()), (path, heading)


def test_a_document_written_later_is_named_not_linked_as_if_it_applied():
    text = explain.link(explain.FOUNDATIONS, None, {"commit": "c0918fbe80e8ff857db603b596643eb7e958cda8"})
    if "not checked" in text:
        pytest.skip("that revision is not in this clone")
    assert "did not exist at the calculation's revision c0918fb" in text


def test_unknown_revision_and_later_renderer_are_stated():
    assert "revision of the calculation unknown - no link" in explain.link(explain.FOUNDATIONS, None, {})
    # an installed release (no checkout): its tag, said to be the tag
    installed = explain.link(explain.FOUNDATIONS, None, {"version": "0.5.0", "source_digest": "sha256:1"})
    assert f"blob/v0.5.0/{explain.FOUNDATIONS}" in installed and "release 0.5.0's tag" in installed
    assert "installed, no commit" in explain.provenance({"version": "0.5.0"})[0]
    calc = {"commit": "a" * 40, "dirty": False, "source_digest": "sha256:1"}
    assert explain.renderer_note(calc, {"commit": "b" * 40, "dirty": False, "source_digest": "sha256:2"})
    assert explain.renderer_note(calc, dict(calc)) == []


def test_the_report_command(tmp_path):
    out = tmp_path / "r.md"
    assert report.main([SAVED[0], "--educational", "--out", str(out)]) == 0
    assert "How to interpret this report" in out.read_text()
    bad = tmp_path / "x.json"
    bad.write_text("{}")
    assert report.main([str(bad)]) == 2


def test_the_github_slug():
    assert explain.slug("5. Statistical units and clustered observations") == \
        "5-statistical-units-and-clustered-observations"
    assert explain.slug("Module A - informative missingness") == "module-a---informative-missingness"
    assert re.fullmatch(r"[\w-]+", explain.slug("Patient-weighted effect"))
