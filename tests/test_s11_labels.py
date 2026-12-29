"""S11 (E1, E2, E4): neutral reader-facing labels. What a reader is shown - Studio's scenario descriptions, an
experiment's page, the command line's descriptions and help, the report's wording, the package summary, the README and
the documentation - uses the display labels of a module's `DISPLAY`, which is not part of the state. Since 0.5.5 three
packaged scenarios carry neutral names themselves - modules, fields, policy ids, prompts and states; the
documentation lists the one setting that kept an earlier spelling. Which words may not appear is checked by a
release check kept outside the repository, not here."""
import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from planspiel import core  # noqa: E402
from planspiel.scenarios import load  # noqa: E402
from test_studio import client, root  # noqa: E402,F401  (the Studio test app on its fixture results)

ROOT = os.path.join(os.path.dirname(__file__), "..")
SUMMARY = "Reproducible discrete-event simulation and counterfactual experiments with scripted and AI agents."
STUDIO_NOTICE = ("The Planspiel Studio user interface is still under active development. Screens, controls and "
                 "workflows may change between releases.")
LABELS = {"illness_x": "Illness X", "illness_y": "Illness Y", "triage_desk": "priority queue",
          "long_term_monitoring": "long-term monitoring"}

# ---- the package summary and the Studio notice -------------------------------------------------------------------------

def test_the_package_summary():
    with open(os.path.join(ROOT, "pyproject.toml")) as f:
        assert f'description = "{SUMMARY}"' in f.read()
    import planspiel
    assert planspiel.__doc__ and planspiel.__doc__.strip()


def test_the_studio_notice_by_the_first_studio_mention_in_the_release_material():
    for name in ("CHANGELOG.md", "README.md"):
        with open(os.path.join(ROOT, name)) as f:
            text = f.read()
        if name == "CHANGELOG.md":
            text = text.split("\n## ", 2)[1]                       # the unreleased 0.5.5 section
        first = text.index("Studio")                                  # the notice may itself be the first mention
        assert STUDIO_NOTICE in text[max(0, first - 200):first + 900], name


# ---- display labels outside the state ------------------------------------------------------------------------------

@pytest.mark.parametrize("module, label", sorted(LABELS.items()))
def test_a_scenarios_display_label_is_outside_its_state(module, label):
    engine = load(module)
    assert engine.DISPLAY["label"] == label and engine.DISPLAY["summary"]
    state = engine.initial_state(0)
    text = json.dumps(state)
    assert engine.DISPLAY["summary"] not in text
    if module == "triage_desk":                      # the others carry their neutral names in the state itself
        assert label not in text
    assert "DISPLAY" not in engine.SCENARIO and core.digest(engine.SCENARIO) == core.digest(state["scenario"])


def test_studio_describes_the_packaged_scenarios_by_their_labels(client):
    from planspiel.studio.app import packaged_scenarios
    rows = {r["module"]: r for r in packaged_scenarios()}
    for module, label in LABELS.items():
        assert rows[module]["label"] == label and rows[module]["description"]
    page = client.get("/scenarios").text
    assert all(label in page for label in LABELS.values())


def test_an_experiments_page_names_its_scenario_by_its_label(client):
    """A packaged scenario by its display label; any other by the name its summary recorded (never rewritten)."""
    from planspiel.studio.app import scenario_label
    from test_studio import _key
    for module, label in LABELS.items():
        assert scenario_label({"module": f"planspiel.scenarios.{module}", "name": "recorded"}) == label
        assert scenario_label({"module": module, "name": "recorded"}) == "recorded"      # only the packaged module
    assert scenario_label({"module": "custom.triage_desk", "name": "our own desk"}) == "our own desk"
    assert scenario_label({"module": "mylab.queue", "name": "recorded"}) == "recorded"
    assert scenario_label({"module": "mylab.queue"}) == "mylab.queue"
    page = client.get(f"/experiments/{_key(client)}").text               # the fixture: causal_reference, unlabelled
    assert "analytical causal reference" in page


# ---- the command line -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("module", ["planspiel.workflow", "planspiel.branch", "planspiel.leakage",
                                    "planspiel.experiment", "planspiel.checks", "planspiel.dataset"])
def test_command_line_help_is_the_imported_packages(module):
    """The help of the package actually imported here (its own root on the path, a checkout's src or an installed
    wheel's site-packages), checked to be the same file in the child process."""
    import planspiel
    package_root = os.path.dirname(os.path.dirname(planspiel.__file__))
    env = {**os.environ, "PYTHONPATH": package_root}
    where = subprocess.run([sys.executable, "-c", "import planspiel; print(planspiel.__file__)"], capture_output=True,
                           text=True, env=env, cwd=os.path.dirname(package_root))
    assert where.stdout.strip() == planspiel.__file__, (where.stdout, planspiel.__file__)
    out = subprocess.run([sys.executable, "-m", module, "--help"], capture_output=True, text=True, env=env,
                         cwd=os.path.dirname(package_root))
    assert out.returncode == 0, out.stderr
    assert out.stdout.startswith("usage:")


# ---- the README and the documentation ----------------------------------------------------------------------------------

def test_the_names_are_listed():
    with open(os.path.join(ROOT, "docs", "scenarios.md")) as f:
        text = f.read()
    assert "## Display labels" in text
    for module, label in LABELS.items():
        assert f"`{module}`" in text and label in text
    assert "`scan_2_units`" in text
