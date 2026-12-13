"""Planspiel Studio, stage 1 (decision 0027): a read-only viewer - offline.

The fixture tests/data/studio/ci-dataset is the output of a real experiment run
(ci-dataset, through Gleitzeit). Worlds are given to the app by a loader made
here with the kernel (core.run), so no Gleitzeit is needed."""
import ast
import hashlib
import os
import shutil
import subprocess
import sys

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from planspiel import core, scenarios  # noqa: E402
from planspiel.studio import __main__ as cli  # noqa: E402
from planspiel.studio import results  # noqa: E402
from planspiel.studio.app import create_app, packaged_scenarios, play  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "data", "studio", "ci-dataset")
SRC = os.path.join(os.path.dirname(HERE), "src", "planspiel")


def _tree_digest(folder):
    h = hashlib.sha256()
    for here, dirs, files in sorted(os.walk(folder)):
        dirs.sort()
        for name in sorted(files):
            path = os.path.join(here, name)
            h.update(os.path.relpath(path, folder).encode())
            with open(path, "rb") as f:
                h.update(f.read())
            h.update(str(os.stat(path).st_mtime_ns).encode())
    return h.hexdigest()


def _kernel_world(line):
    """What load_worlds returns for a world - made with the kernel, no Gleitzeit."""
    engine = scenarios.load("causal_reference")
    start = engine.initial_state(seed=line["config"]["seed"], patients=line["config"].get("patients", 10))
    _, records = core.run(start, scenarios.policies(engine)[line["agent"]], engine)
    return {"start": start, "steps": [("workflow-x", r) for r in records],
            "source_histories": {"workflow-x": {"verified": True, "graph": True, "evidence": "verified",
                                                "depth": "shallow"}}}


@pytest.fixture
def root(tmp_path):
    shutil.copytree(FIXTURE, tmp_path / "out" / "ci-dataset")
    return str(tmp_path / "out")


@pytest.fixture
def client(root):
    return TestClient(create_app([root], world_loader=_kernel_world))


def _key(client):
    page = client.get("/").text
    start = page.index('href="/experiments/') + len('href="/experiments/')
    return page[start:start + 16]


def test_the_core_never_imports_studio():
    """Decision 0027: Studio is a layer; nothing outside planspiel/studio imports it."""
    offenders = []
    for here, _, files in os.walk(SRC):
        if os.path.join(SRC, "studio") in here:
            continue
        for name in files:
            if not name.endswith(".py"):
                continue
            path = os.path.join(here, name)
            with open(path) as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                mods = []
                if isinstance(node, ast.Import):
                    mods = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    mods = [("." * node.level) + (node.module or "")] + \
                           [f"{node.module}.{a.name}" if node.module else a.name for a in node.names]
                if any("studio" in m for m in mods):
                    offenders.append(os.path.relpath(path, SRC))
    assert not offenders, offenders


def test_planspiel_imports_without_the_studio_extra():
    script = ("import sys; sys.modules['fastapi'] = None; sys.modules['uvicorn'] = None; "
              "import planspiel, planspiel.experiment, planspiel.dataset; print('ok')")
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.strip() == "ok", out.stderr[-800:]


def test_the_command_without_the_extra_says_what_to_install():
    script = ("import sys; sys.modules['uvicorn'] = None; from planspiel.studio.__main__ import main; "
              "sys.exit(main(['--port', '1']))")
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert out.returncode == 2 and 'planspiel[studio]' in out.stderr


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "example.org", "::"])
def test_a_non_loopback_host_is_refused(host, capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--host", host])
    assert e.value.code == 2 and "no authentication" in capsys.readouterr().err


@pytest.mark.parametrize("host", ["127.0.0.1", "::1", "[::1]", "localhost", "127.0.0.2"])
def test_loopback_hosts_are_accepted(host):
    assert cli.is_loopback(host)


def test_discovery_finds_result_folders_and_nothing_else(root, tmp_path):
    (tmp_path / "out" / "notes").mkdir()
    (tmp_path / "out" / "notes" / "runs.jsonl").write_text("")      # no checks.json: not a result folder
    found = results.discover([root, str(tmp_path / "missing")])
    assert list(found.values()) == [os.path.realpath(os.path.join(root, "ci-dataset"))]


def test_the_experiment_list(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "ci-dataset" in r.text and "causal_reference" in r.text and "6/6 complete" in r.text
    assert 'badge passed">passed' in r.text and "commit unknown" in r.text


def test_an_empty_folder_says_how_to_get_results(tmp_path):
    r = TestClient(create_app([str(tmp_path)])).get("/")
    assert r.status_code == 200 and "python -m planspiel.experiment" in r.text


def test_the_experiment_page_shows_the_saved_report_checks_worlds_and_config(client):
    key = _key(client)
    r = client.get(f"/experiments/{key}")
    assert r.status_code == 200
    page = r.text
    with open(os.path.join(FIXTURE, "summary.md")) as f:
        summary = f.read()
    # the report as saved, warnings included - rendered, not recomputed
    assert "OUTSIDE the validated conditions" in page and "<table>" in page
    assert "E7 scenario oracle" in page and "12/30 = 0.4 [0.1, 0.6]" in summary and "12/30 = 0.4 [0.1, 0.6]" in page
    assert "s0-p10-treat_none" in page or "treat_none" in page
    assert "workflow-04df3a73" in open(os.path.join(FIXTURE, "checks.json")).read()
    assert "/workflows/workflow-" in page                     # each run linked to Gleitzeit
    assert "max_moments: 4" in page and "source_digest" in page


def test_the_report_tab_partial(client):
    key = _key(client)
    assert client.get(f"/experiments/{key}/report/standard").status_code == 200
    assert client.get(f"/experiments/{key}/report/educational").status_code == 404   # not in this folder


def test_raw_html_in_a_report_is_escaped(root, client):
    with open(os.path.join(root, "ci-dataset", "summary.md"), "a") as f:
        f.write("\n<script>alert(1)</script>\n")
    page = client.get(f"/experiments/{_key(client)}").text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_an_unknown_experiment_or_world_is_404_and_no_path_is_read(client):
    assert client.get("/experiments/0000000000000000").status_code == 404
    assert client.get("/experiments/..%2F..%2Fetc").status_code == 404
    assert client.get(f"/experiments/{_key(client)}/worlds/nope").status_code == 404


def test_a_world_shows_its_steps_sources_observations_and_hidden_truth(client):
    key = _key(client)
    with open(os.path.join(FIXTURE, "runs.jsonl")) as f:
        import json
        world_id = json.loads(f.readline())["id"]
    r = client.get(f"/experiments/{key}/worlds/{world_id}")
    assert r.status_code == 200, r.text[-500:]
    page = r.text
    assert "Steps" in page and "Applied" in page and "Observed (by the deciders)" in page
    assert "Hidden truth at the end" in page and "never shown to an agent" in page
    assert "workflow-x" in page


def test_a_world_that_cannot_be_loaded_says_why(root):
    def unreachable(line):
        raise ConnectionError("Gleitzeit not reachable")
    c = TestClient(create_app([root], world_loader=unreachable))
    key = _key(c)
    import json
    with open(os.path.join(FIXTURE, "runs.jsonl")) as f:
        world_id = json.loads(f.readline())["id"]
    page = c.get(f"/experiments/{key}/worlds/{world_id}").text
    assert "could not be loaded" in page and "Gleitzeit not reachable" in page and "Hidden truth" not in page


def test_playback_is_refused_for_records_of_other_engine_code():
    engine = scenarios.load("causal_reference")
    start = engine.initial_state(seed=0, patients=2)
    _, records = core.run(start, scenarios.policies(engine)["treat_all"], engine)
    records[0] = {**records[0], "engine": {"commit": "0" * 40, "dirty": False, "source_digest": "sha256:other"}}
    got = play("planspiel.scenarios.causal_reference", start, records)
    assert got["played"] is False and "other engine code" in got["reason"]


def test_scenarios_and_validation_pages(client):
    page = client.get("/scenarios").text
    assert "causal_reference" in page and "treat_all" in page
    assert {s["module"] for s in packaged_scenarios()} >= {"causal_reference", "spondylodiscitis", "triage_desk"}
    page = client.get("/validation").text
    assert "Tested statistical operating conditions" in page and "<table>" in page


def test_only_local_host_headers_are_served(client):
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400
    assert client.get("/", headers={"host": "127.0.0.1:8765"}).status_code == 200


def test_studio_is_read_only(root, client):
    """No route writes: every page visited, the result folder is byte-for-byte (and mtime) unchanged."""
    before = _tree_digest(root)
    key = _key(client)
    for path in ["/", f"/experiments/{key}", f"/experiments/{key}/report/standard", "/scenarios", "/validation"]:
        assert client.get(path).status_code == 200
    client.get(f"/experiments/{key}/worlds/{results.experiment(key, list(results.discover([root]).values())[0])['worlds_list'][0]['id']}")
    for method in ("post", "put", "delete", "patch"):
        assert getattr(client, method)(f"/experiments/{key}").status_code == 405
    assert _tree_digest(root) == before


def test_vendored_assets_are_served_offline(client):
    r = client.get("/static/vendor/htmx-2.0.11.min.js")
    assert r.status_code == 200 and "htmx" in r.text[:2000]
    assert client.get("/static/studio.css").status_code == 200


def test_a_run_this_gleitzeit_does_not_have_fails_at_once(monkeypatch):
    """Found in use: the runs of an experiment recorded by another Gleitzeit gave a 404 that the
    core's verification asks again for 150 s. Studio reads each run once first and stops there."""
    import time
    from planspiel import branch, dataset
    from planspiel.studio.app import load_world_from_gleitzeit

    async def missing(wid, deep=False):
        raise RuntimeError("404, Workflow not found")

    def never(*a, **k):
        raise AssertionError("load_worlds must not be reached")

    monkeypatch.setattr(branch, "history", missing)
    monkeypatch.setattr(dataset, "load_worlds", never)
    import json
    with open(os.path.join(FIXTURE, "runs.jsonl")) as f:
        line = json.loads(f.readline())
    t = time.monotonic()
    with pytest.raises(LookupError, match="could not be read from the Gleitzeit"):
        load_world_from_gleitzeit(line)
    assert time.monotonic() - t < 2


def test_an_older_output_format_is_shown_without_inventing_a_status(root):
    """Outputs of earlier versions have no status per check and no scenario in checks.json: Studio says
    'not recorded' and takes the scenario from experiment.yaml - it does not derive a verdict."""
    import json
    path = os.path.join(root, "ci-dataset", "checks.json")
    with open(path) as f:
        summary = json.load(f)
    for c in summary["checks"]:
        del c["status"]
    del summary["scenario"], summary["complete_worlds"]
    with open(path, "w") as f:
        json.dump(summary, f)
    c = TestClient(create_app([root]))
    page = c.get("/").text
    assert "not recorded" in page and "causal_reference" in page and "None" not in page
    assert "not recorded" in c.get(f"/experiments/{_key(c)}").text


def test_relative_links_in_saved_markdown_point_at_the_versioned_docs(client):
    from planspiel.studio.app import render_markdown
    assert 'href="https://x/docs/validation/a.json"' in render_markdown("[a](a.json)", "https://x/docs/validation")
    assert 'href="#"' in render_markdown("[a](a.json)")
    page = client.get("/validation").text
    assert 'href="ademp' not in page and "/docs/validation/ademp3-final-c330239.json" in page


def test_a_branch_world_whose_id_has_a_slash_opens(client):
    """Found in use: branch ids are '<original>/k3-<policy>' - the route must take the whole id."""
    import json
    with open(os.path.join(FIXTURE, "runs.jsonl")) as f:
        branch = next(r for r in map(json.loads, f) if "/" in r["id"])
    page = client.get(f"/experiments/{_key(client)}/worlds/{branch['id']}")
    assert page.status_code == 200 and branch["id"] in page.text and "Steps" in page.text
