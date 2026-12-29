"""S11: newly rendered reports name a packaged scenario by its display label - both modes, the Scenario line included -
from the scenario fields exactly as the experiment runner records them; the module id stays beside it. A module
outside the package keeps the name its summary recorded, and rendering loads no user module. The saved result is not
changed. The generic explanations speak of subjects."""
import copy
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from planspiel import report  # noqa: E402
from planspiel.scenarios import load  # noqa: E402
from test_reports import _comparison, _comparisons, _summary  # noqa: E402
from test_s11_labels import LABELS  # noqa: E402
from test_studio import client, root  # noqa: E402,F401  (the Studio test app on its fixture results)


def recorded(module):
    """The summary's scenario fields as the runner records them (experiment.py: engine.__name__ and SCENARIO)."""
    engine = load(module)
    return {"module": engine.__name__, "name": engine.SCENARIO.get("name"), "version": engine.SCENARIO.get("version")}


def scenario_line(text):
    (line,) = [l for l in text.splitlines() if l.startswith("Scenario ")]
    return line


@pytest.mark.parametrize("module", sorted(LABELS))
@pytest.mark.parametrize("educational", [False, True])
def test_a_packaged_scenario_is_shown_by_its_label_in_a_rendered_report(module, educational):
    s = _summary(_comparisons(_comparison()))
    s["scenario"] = recorded(module)
    saved = copy.deepcopy(s)
    text = report.render(s, educational=educational)
    assert s == saved                                                       # the saved result is not changed
    line = scenario_line(text)
    assert line == f"Scenario {LABELS[module]} {s['scenario']['version']} (planspiel.scenarios.{module})."
    assert s["scenario"]["name"] not in text


@pytest.mark.parametrize("educational", [False, True])
def test_a_module_outside_the_package_keeps_its_recorded_name_and_is_not_loaded(educational):
    s = _summary(_comparisons(_comparison()))
    s["scenario"] = {"module": "custom.triage_desk", "name": "our own desk", "version": "3"}
    text = report.render(s, educational=educational)
    assert scenario_line(text) == "Scenario our own desk 3 (custom.triage_desk)."
    assert "custom" not in sys.modules and "custom.triage_desk" not in sys.modules


def test_the_generic_explanations_speak_of_subjects():
    s = _summary(_comparisons(_comparison()))
    edu = report.render(s, educational=True)
    tail = edu.split("How to interpret this report", 1)[1]
    assert "nothing here is evidence about any real system" in tail
    assert "simulated subject" in tail and "real patients" not in tail


def test_studio_shows_the_label_on_the_overview_and_in_a_newly_rendered_report(tmp_path):
    """In-process Studio on a copy of a saved result whose scenario fields are the runner's for a packaged scenario:
    the overview and the educational report (rendered now) show the label; the stored report is served as stored."""
    import json
    import shutil
    from test_studio import FIXTURE, TestClient, _kernel_world, create_app, _key
    folder = tmp_path / "out" / "ci-dataset"
    shutil.copytree(FIXTURE, folder)
    checks = json.loads((folder / "checks.json").read_text())
    checks["scenario"] = recorded("illness_x")
    (folder / "checks.json").write_text(json.dumps(checks))
    stored = (folder / "summary.md").read_text()
    client = TestClient(create_app([str(tmp_path / "out")], world_loader=_kernel_world), base_url="http://127.0.0.1")
    key = _key(client)
    overview = client.get(f"/experiments/{key}").text
    educational = client.get(f"/experiments/{key}/report/educational").text
    assert "Illness X" in overview and "Illness X" in educational
    assert checks["scenario"]["name"] not in overview and checks["scenario"]["name"] not in educational
    assert "planspiel.scenarios.illness_x" in educational                    # the module id beside it
    assert (folder / "summary.md").read_text() == stored                              # a stored report is not rewritten


PATIENT_PROSE = re.compile(r"\bpatients?\b", re.I)          # the prose word - the technical estimand names stay


def reader_prose(text):
    """The rendered text without the technical names a reader also sees: the estimand ids and their headings."""
    return re.sub(r"patient[-_ ]weighted", " ", text, flags=re.I)


@pytest.mark.parametrize("educational", [False, True])
def test_the_outcome_block_of_a_scenario_without_patients_speaks_of_subjects(educational):
    """shared_bay's subjects are jobs: the generic outcome block and the contention line name no patients."""
    s = _summary(_comparisons(_comparison()))
    s["scenario"] = recorded("shared_bay")
    text = report.render(s, educational=educational)
    block = text[text.index("Outcomes per agent"):text.index("| Agent | Measure")]
    contention = [l for l in text.splitlines() if l.startswith("Contention:")]
    assert not PATIENT_PROSE.search(reader_prose(block)), block
    assert contention and "competing subjects" in contention[0] and not PATIENT_PROSE.search(contention[0])
    assert "patient-weighted" in block                                   # the estimand's technical name is kept


def test_studios_outcome_caption_speaks_of_subjects(client):
    from test_studio import _key
    page = client.get(f"/experiments/{_key(client)}/tab/results").text      # the results tab draws the outcomes
    assert "Outcomes per agent" in page
    caption = page[page.index("Outcomes per agent"):][:600]
    assert "every subject" in caption and not PATIENT_PROSE.search(reader_prose(re.sub(r"<[^>]+>", " ", caption)))
