"""Settings sources (0.5.5, S4 correction A): two values for one setting at one place are detected before either
survives - in the command line's JSON (also across repeated --options), in an experiment file and in Studio's
experiment text, which share one settings-aware YAML reader (settings.read_yaml).

Values are compared as validation and transmission see them: false is not 0, true is not 1, the integer 1 is not
1.0, null is not a value. Equal duplicates, reordered object keys and YAML merge keys overridden by an explicit key
stay valid. A refusal names the setting and where it is."""
import html
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from planspiel import settings, workflow  # noqa: E402

DIFFERENT = [                                  # (a, b): one setting, two values that are not the same value
    ("false", "0"), ("true", "1"), ("1", "1.0"), ("null", "1"), ("0.5", "0.25"), ('"x"', '["x"]'),
]


def json_text(path, a, b):
    """{"<path...>": {"seed": a, "seed": b}} as JSON text, the key written twice at the innermost level."""
    inner = f'{{"seed": {a}, "seed": {b}}}'
    for key in reversed(path):
        inner = f'{{"{key}": {inner}}}'
    return inner


@pytest.mark.parametrize("path", [[], ["roles", "doctor"], ["ollama:m"]], ids=["flat", "role", "selector"])
@pytest.mark.parametrize("a,b", DIFFERENT + [(y, x) for x, y in DIFFERENT])
def test_json_two_values_for_one_setting_are_refused_in_either_order(path, a, b):
    with pytest.raises(ValueError) as e:
        settings.loads_json(json_text(path, a, b))
    where = ".".join(["options"] + path)
    assert "'seed'" in str(e.value) and where in str(e.value), str(e.value)


def test_json_think_zero_is_not_false():
    with pytest.raises(ValueError, match="'think'"):
        settings.loads_json('{"think": 0, "think": false}')


def test_json_repeated_nested_objects():
    with pytest.raises(ValueError, match=r"options\.roles\.doctor.*'seed'|'seed'.*options\.roles\.doctor"):
        settings.loads_json('{"roles": {"doctor": {"seed": 1}}, "roles": {"doctor": {"seed": 2}}}')
    with pytest.raises(ValueError, match="'temperature'"):
        settings.loads_json('{"roles": {"doctor": {"seed": 1}}, "roles": {"doctor": {"seed": 1, "temperature": 0}}}')


def test_json_equal_duplicates_and_reordered_keys_stay_valid():
    assert settings.loads_json('{"seed": 7, "seed": 7}') == {"seed": 7}
    assert settings.loads_json('{"roles": {"d": {"seed": 1, "temperature": 0}}, '
                               '"roles": {"d": {"temperature": 0, "seed": 1}}}') == {"roles": {"d": {"seed": 1,
                                                                                                    "temperature": 0}}}
    got = settings.loads_json('{"seed": false, "seed": false}')
    assert got == {"seed": False} and got["seed"] is False


# ---------------------------------------------------------------- YAML: one reader for experiment files and Studio

YAML_VALUE = {"false": "false", "0": "0", "true": "true", "1": "1", "1.0": "1.0", "null": "null", "0.5": "0.5",
              "0.25": "0.25", '"x"': "x", '["x"]': "[x]"}


def experiment_text(options_block, root_extra=""):
    return ("name: e\nscenario: roles_world_cast\nseeds: [1]\nrole: doctor\nagents: ['ollama:m']\n"
            "cast: {triage: first}\n" + options_block + root_extra)


@pytest.mark.parametrize("a,b", DIFFERENT + [(y, x) for x, y in DIFFERENT])
@pytest.mark.parametrize("where,block", [
    ("options", "options:\n  seed: {a}\n  seed: {b}\n"),
    ("options.roles.doctor", "options:\n  roles:\n    doctor:\n      seed: {a}\n      seed: {b}\n"),
    ("options.ollama:m", "options:\n  'ollama:m':\n    seed: {a}\n    seed: {b}\n"),
], ids=["flat", "role", "selector"])
def test_yaml_two_values_for_one_setting_are_refused_in_either_order(where, block, a, b):
    text = experiment_text(block.format(a=YAML_VALUE[a], b=YAML_VALUE[b]))
    with pytest.raises(ValueError) as e:
        settings.read_yaml(text)
    assert "'seed'" in str(e.value) and where in str(e.value), str(e.value)


def test_yaml_two_root_options_blocks():
    with pytest.raises(ValueError) as e:
        settings.read_yaml(experiment_text("options: {seed: 5}\n", "options: {seed: 8}\n"))
    assert "'seed'" in str(e.value) and "options" in str(e.value) and "5" in str(e.value) and "8" in str(e.value)
    with pytest.raises(ValueError, match="'temperature'"):
        settings.read_yaml(experiment_text("options: {seed: 5}\n", "options: {seed: 5, temperature: 0}\n"))
    assert settings.read_yaml(experiment_text("options: {seed: 5}\n", "options: {seed: 5}\n"))["options"] == {"seed": 5}


def test_yaml_role_seed_true_then_1():
    with pytest.raises(ValueError, match="'seed'"):
        settings.read_yaml(experiment_text("options:\n  roles:\n    doctor: {seed: true}\n    doctor: {seed: 1}\n"))


def test_yaml_equal_duplicates_reordered_keys_and_merge_overrides_stay_valid():
    raw = settings.read_yaml(experiment_text("options:\n  seed: 7\n  seed: 7\n"))
    assert raw["options"] == {"seed": 7}
    raw = settings.read_yaml(experiment_text(
        "options:\n  roles:\n    doctor: {seed: 1, temperature: 0}\n    doctor: {temperature: 0, seed: 1}\n"))
    assert raw["options"] == {"roles": {"doctor": {"seed": 1, "temperature": 0}}}
    raw = settings.read_yaml(experiment_text(
        "options:\n  'ollama:m': &base {seed: 1, temperature: 0.2}\n"
        "  roles:\n    doctor:\n      <<: *base\n      seed: 2\n"))
    assert raw["options"]["roles"]["doctor"] == {"seed": 2, "temperature": 0.2}


def test_the_experiment_file_reader_is_the_shared_one(tmp_path):
    from planspiel.experiment import read_file
    p = tmp_path / "e.yaml"
    p.write_text(experiment_text("options: {seed: 5}\n", "options: {seed: 8}\n"))
    with pytest.raises(ValueError, match="'seed'"):
        read_file(str(p))


# ---------------------------------------------------------------- the command line: repeated --options

class Submitted(Exception):
    pass


@pytest.fixture
def submissions(monkeypatch):
    seen = []

    async def submit(self, definition, *a, **k):
        seen.append(definition)
        raise Submitted()
    from gleitzeit.client import GleitzeitClient
    monkeypatch.setattr(GleitzeitClient, "submit_workflow", submit)
    return seen


def cli(*options):
    argv = ["--scenario", "triage_desk", "--agent", "ollama:triage-urgent", "--world",
            '{"patients": 1, "spacing_min": 0, "doctors": 1}']
    for o in options:
        argv += (["--options", o] if not o.startswith("=") else ["--options" + o])
    try:
        workflow.main(argv)
    except Submitted:
        return "submitted"
    except SystemExit as e:
        return f"refused: {e}"
    return "ran"


@pytest.mark.parametrize("first,second", [('{"seed": false}', '{"seed": 0}'), ('{"seed": 0}', '{"seed": false}'),
                                          ('{"seed": 1}', '{"seed": 2}'), ('{"seed": 1}', '={"seed": 1.0}'),
                                          ('{"roles": {"doctor": {"seed": 1}}}', '{"roles": {"doctor": {"seed": 2}}}')])
def test_repeated_command_line_options_that_differ_are_refused(submissions, first, second):
    got = cli(first, second)
    assert got.startswith("refused") and "'seed'" in got and "--options" in got, got
    assert submissions == []


def test_repeated_equal_command_line_options_work(submissions):
    assert cli('{"seed": 7}', '{"seed": 7}') == "submitted"
    assert cli('{"seed": 7}', '={"seed": 7}') == "submitted"
    assert cli('{"seed": 7, "temperature": 0}', '{"temperature": 0, "seed": 7}') == "submitted"


def test_a_setting_in_only_one_copy_is_a_difference(submissions):
    got = cli('{"seed": 7}', '{"seed": 7, "temperature": 0}')
    assert got.startswith("refused") and "'temperature'" in got, got


# ---------------------------------------------------------------- Studio: validation, snapshot, plan, the generated file

from test_studio import TestClient, create_app  # noqa: E402
from planspiel.studio import execution  # noqa: E402
from planspiel.studio.source import to_source  # noqa: E402
from planspiel.studio.workspace import Workspace  # noqa: E402

MODEL = json.load(open(os.path.join(os.path.dirname(__file__), "..", "experiments", "models", "declared-treatment.json")))
STUDIO_EXPERIMENT = """name: settings-sources
seeds: {{start: 0, stop: 3}}
worlds:
  patients: [2]
agents: [d_treat_none, "ollama:m"]
branching:
  of_agents: [d_treat_none]
  depths: [0.5]
  alternatives: [d_treat_high]
max_moments: 40
{options}"""


class Launcher:
    def __init__(self):
        self.calls = []

    def __call__(self, folder):
        with open(os.path.join(folder, "launch.json")) as f:
            launch = json.load(f)
        with open(os.path.join(folder, "experiment.yaml")) as f:
            experiment = f.read()
        self.calls.append({"folder": folder, "launch": launch, "experiment": experiment})
        return os.getpid()


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setenv("GLEITZEIT_API_URL", "http://gleitzeit.example:9999")
    launcher = Launcher()
    results = tmp_path / "results"
    results.mkdir()
    c = TestClient(create_app([str(results)], workspace=str(tmp_path / "ws"), launcher=launcher))
    c.headers.update({"origin": "http://127.0.0.1", "x-csrf-token": c.csrf})
    r = c.post("/drafts", data={"start": "blank"}, follow_redirects=False)
    draft = r.headers["location"].rsplit("/", 1)[1]
    return c, Workspace(str(tmp_path / "ws")), draft, launcher


def save(c, draft, options_block, revision):
    r = c.post(f"/drafts/{draft}/save", data={"source": to_source(MODEL), "title": "T", "revision": str(revision),
                                             "experiment": STUDIO_EXPERIMENT.format(options=options_block)})
    assert f"Saved - revision {revision + 1}" in r.text, r.text        # a draft stays editable
    return revision + 1


CONFLICTS = [
    "options:\n  seed: false\n  seed: 0\n",
    "options:\n  roles:\n    patient: {seed: true}\n    patient: {seed: 1}\n",
    "options: {seed: 5}\noptions: {seed: 8}\n",
]


@pytest.mark.parametrize("block", CONFLICTS, ids=["flat-false-0", "role-true-1", "two-root-blocks"])
def test_studio_refuses_a_conflict_before_a_snapshot(studio, block):
    c, ws, draft, launcher = studio
    text = STUDIO_EXPERIMENT.format(options=block)
    raw, problems = execution.check_experiment(text, MODEL)               # validation
    assert raw is None and any("'seed'" in p for p in problems), problems
    r = c.post(f"/drafts/{draft}/experiment/check", data={"source": to_source(MODEL), "experiment": text})
    assert "'seed'" in html.unescape(r.text)                              # the page escapes quotes
    revision = save(c, draft, block, 1)
    r = c.post(f"/drafts/{draft}/snapshot", data={"revision": str(revision)})     # snapshot
    assert "HX-Redirect" not in r.headers and "'seed'" in html.unescape(r.text)
    assert [n for n in os.listdir(os.path.join(ws.root, "snapshots")) if not n.startswith(".")] == []
    assert launcher.calls == []                                            # no preview, no plan, no launch


def test_studio_equal_duplicates_reach_the_generated_experiment_file(studio):
    c, ws, draft, launcher = studio
    revision = save(c, draft, "options:\n  seed: 7\n  seed: 7\n", 1)
    r = c.post(f"/drafts/{draft}/snapshot", data={"revision": str(revision)})
    assert r.status_code == 200 and "HX-Redirect" in r.headers, r.text
    h = r.headers["HX-Redirect"].rsplit("/", 1)[1]
    snap = ws.snapshot(h)
    assert snap["experiment"]["options"] == {"seed": 7}
    for kind in ("preview", "run"):                                         # preview and the full plan
        assert execution.plan(snap, kind)["experiment"]["options"] == {"seed": 7}
    page = c.get(f"/snapshots/{h}").text
    digest = re.search(r'name="kind" value="preview">\s*<input type="hidden" name="plan_digest" value="([^"]+)"',
                       page).group(1)
    r = c.post(f"/snapshots/{h}/approve", data={"kind": "preview", "plan_digest": digest})
    approval = re.search(r"/approvals/([0-9a-f]{32})/start", r.text).group(1)
    c.post(f"/approvals/{approval}/start")
    [call] = launcher.calls
    import yaml
    assert yaml.safe_load(call["experiment"])["options"] == {"seed": 7}
    assert settings.read_yaml(call["experiment"])["options"] == {"seed": 7}
