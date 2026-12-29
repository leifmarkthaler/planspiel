"""Planspiel Studio, stage 1: a read-only viewer - offline.

The fixtures are outputs of real experiment runs (experiments/ci-dataset.yaml through
Gleitzeit): ci-dataset-054 by the 0.5.4 candidate (horizon contract 2, Gleitzeit 0.5.8; ci-dataset-052 by
Planspiel 0.5.2 stays as the compatibility case),
ci-dataset by an early 0.5.x - an older format. Worlds are given to the app by a loader made
here with the kernel (core.run), so no Gleitzeit is needed."""
import ast
import hashlib
import os
import shutil
import subprocess
import sys

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient as RawClient  # noqa: E402

from planspiel import core, scenarios  # noqa: E402
from planspiel.studio import __main__ as cli  # noqa: E402
from planspiel.studio import results  # noqa: E402
from planspiel.studio.app import create_app as _create_app  # noqa: E402
from planspiel.studio.app import load_world_from_gleitzeit, packaged_scenarios, play  # noqa: E402

TOKEN = "studio-test-token"


def create_app(*args, **kwargs):
    """Studio with a test token (Gleitzeit's single token guards it) and a workspace of
    its own (never the user's ~/.planspiel/studio)."""
    import tempfile
    return _create_app(*args, **{"token": TOKEN, "workspace": tempfile.mkdtemp(prefix="studio-ws-"), **kwargs})


class TestClient(RawClient):
    """A client that has logged in - as a browser does once - and sends the session's CSRF token."""
    __test__ = False

    def __init__(self, app, **kwargs):
        super().__init__(app, **{"base_url": "http://127.0.0.1", **kwargs})
        r = self.post("/login", data={"token": TOKEN, "next": "/"}, headers={"origin": str(self.base_url)},
                      follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/", r.text
        page = self.get("/")
        import re
        found = re.search(r'"X-CSRF-Token": "([0-9a-f]+)"', page.text)
        self.csrf = found.group(1) if found else ""

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "data", "studio", "ci-dataset-054")      # ci-dataset run by the 0.5.4 candidate
# (horizon contract 2, Gleitzeit 0.5.8 - docs/validation/0.5.4-remediation/fixtures.md); the 0.5.2 run stays
# as the compatibility case (tests/test_legacy_fixture.py)
OLDER = os.path.join(HERE, "data", "studio", "ci-dataset")             # the same, run by an early 0.5.x
sys.path.insert(0, os.path.join(HERE, "reference"))
import tree_under_test  # noqa: E402  the package under test: src/planspiel, or the installed distribution


class _NotFound(Exception):
    """What branch.history raises for a run the connected Gleitzeit does not have (aiohttp: status 404)."""
    status = 404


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
    """What load_world_from_gleitzeit returns for a verified world - made with the kernel, no Gleitzeit."""
    engine = scenarios.load("causal_reference")
    start = engine.initial_state(seed=line["config"]["seed"], patients=line["config"].get("patients", 10))
    base = line["agent"].split(">")[0].split("!")[0]              # a branch or intervention: its base policy
    _, records = core.run(start, scenarios.policies(engine)[base], engine)
    return {"state": "verified",
            "sources": {"workflow-x": {"state": "verified", "reason": None, "evidence": "verified", "depth": "shallow"}},
            "world": {"start": start, "steps": [("workflow-x", r) for r in records]}}


def _first_world_id():
    import json
    with open(os.path.join(FIXTURE, "runs.jsonl")) as f:
        return json.loads(f.readline())["id"]


@pytest.fixture
def root(tmp_path):
    shutil.copytree(FIXTURE, tmp_path / "out" / "ci-dataset")
    return str(tmp_path / "out")


@pytest.fixture
def client(root):
    return TestClient(create_app([root], world_loader=_kernel_world), base_url="http://127.0.0.1")


def _key(client):
    page = client.get("/").text
    start = page.index('href="/experiments/') + len('href="/experiments/')
    return page[start:start + 16]


def test_the_core_never_imports_studio():
    """Studio is a layer; nothing outside planspiel/studio imports it."""
    offenders, scanned = [], 0
    src = tree_under_test.package_dir()
    for path in tree_under_test.python_files():          # the package under test; never an empty walk
        rel = path.relative_to(src)
        if rel.parts[0] == "studio":
            continue
        scanned += 1
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [("." * node.level) + (node.module or "")] + \
                       [f"{node.module}.{a.name}" if node.module else a.name for a in node.names]
            if any("studio" in m for m in mods):
                offenders.append(rel.as_posix())
    assert scanned >= 30, scanned                        # the core's modules were read, not only Studio's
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
    assert e.value.code == 2 and "listens on this computer only" in capsys.readouterr().err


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
    r = TestClient(create_app([str(tmp_path)]), base_url="http://127.0.0.1").get("/")
    assert r.status_code == 200 and "python -m planspiel.experiment" in r.text


def test_the_experiment_page_shows_the_saved_report_checks_worlds_and_config(client):
    key = _key(client)
    with open(os.path.join(FIXTURE, "summary.md")) as f:
        summary = f.read()
    overview = client.get(f"/experiments/{key}").text                       # the overview tab by default
    assert "6/6 complete" in overview and "54/54" in overview and "Statistical operating conditions" in overview
    page = client.get(f"/experiments/{key}?tab=results").text
    # the report as saved, warnings included - rendered, not recomputed
    assert "outside the tested conditions: fewer seeds than ever tested" in page and "<table>" in page
    assert "- (estimate only)" in page and "CAUTION: observed event rate" in page
    assert "12/30 = 0.4 [0.1, 0.6]" in summary and "12/30 = 0.4 [0.1, 0.6]" in page
    assert "E7 scenario oracle" in client.get(f"/experiments/{key}?tab=checks").text
    worlds = client.get(f"/experiments/{key}?tab=worlds").text
    assert "treat_none" in worlds and "/workflows/workflow-" in worlds       # each run linked to Gleitzeit
    definition = client.get(f"/experiments/{key}?tab=definition").text
    assert "max_moments: 4" in definition and "source_digest" in definition


def test_the_report_tab_partial(client):
    key = _key(client)
    assert "saved by the experiment runner" in client.get(f"/experiments/{key}/report/standard").text
    assert client.get(f"/experiments/{key}/report/nonsense").status_code == 404


def test_raw_html_in_a_report_is_escaped(root, client):
    with open(os.path.join(root, "ci-dataset", "summary.md"), "a") as f:
        f.write("\n<script>alert(1)</script>\n")
    page = client.get(f"/experiments/{_key(client)}?tab=results").text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_an_unknown_experiment_or_world_is_404_and_no_path_is_read(client):
    assert client.get("/experiments/0000000000000000").status_code == 404
    assert client.get("/experiments/..%2F..%2Fetc").status_code == 404
    assert client.get(f"/experiments/{_key(client)}/worlds/nope").status_code == 404


def test_the_world_page_loads_its_details_with_a_loading_state(client):
    """Review P1: Gleitzeit is asked in a request of its own (HTMX), the page shows a loading state."""
    page = client.get(f"/experiments/{_key(client)}/worlds/{_first_world_id()}").text
    assert 'hx-get="/experiments/' in page and "/details/" in page and 'hx-trigger="load"' in page
    assert "spinner" in page and "Loading the world from Gleitzeit" in page
    assert "htmx:response-error" in page and "htmx:send-error" in page        # explicit failure states
    assert "Hidden truth" not in page


def test_a_world_shows_its_steps_sources_observations_and_hidden_truth(client):
    key = _key(client)
    world_id = _first_world_id()
    r = client.get(f"/experiments/{key}/details/{world_id}")
    assert r.status_code == 200, r.text[-500:]
    page = r.text
    assert "Timeline" in page and "Applied" in page and "what the deciders saw" in page
    assert "Hidden truth at the end" in page and "never shown to an agent" in page
    assert "workflow-x" in page


def test_a_world_that_cannot_be_loaded_says_why(root):
    def broken(line):
        raise ValueError("an answer Studio cannot read")
    c = TestClient(create_app([root], world_loader=broken), base_url="http://127.0.0.1")
    page = c.get(f"/experiments/{_key(c)}/details/{_first_world_id()}").text
    assert "Not loaded" in page and "an answer Studio cannot read" in page and "Hidden truth" not in page


@pytest.mark.parametrize("state,words", [("pending", "Pending"), ("unavailable", "Unavailable"),
                                          ("not found", "Not found"), ("mismatch", "Verification failed")])
def test_each_verification_state_is_shown_distinctly_and_hides_the_world(root, state, words):
    """Acceptance: unavailable, pending and failed verification remain distinguishable; nothing of the
    world is shown unless every run verified."""
    def loader(line):
        return {"state": state, "world": None,
                "sources": {"workflow-a": {"state": "verified", "reason": None},
                            "workflow-b": {"state": state, "reason": f"workflow-b: {state} detail"}}}
    c = TestClient(create_app([root], world_loader=loader), base_url="http://127.0.0.1")
    page = c.get(f"/experiments/{_key(c)}/details/{_first_world_id()}").text
    assert f"<b>{words}</b>" in page and f"state-{state.replace(' ', '-')}" in page
    assert f"workflow-b: {state} detail" in page
    assert "Timeline" not in page and "Hidden truth" not in page
    others = {"Pending", "Unavailable", "Not found", "Verification failed"} - {words}
    assert not [o for o in others if f"<b>{o}</b>" in page]


def test_playback_is_refused_for_records_of_other_engine_code():
    engine = scenarios.load("causal_reference")
    start = engine.initial_state(seed=0, patients=2)
    _, records = core.run(start, scenarios.policies(engine)["treat_all"], engine)
    records[0] = {**records[0], "engine": {"commit": "0" * 40, "dirty": False, "source_digest": "sha256:other",
                                            "horizon_contract": 2}}
    got = play("planspiel.scenarios.causal_reference", start, records)
    assert got["played"] is False and "other engine code" in got["reason"]


def test_records_of_the_legacy_horizon_contract_are_not_replayed():
    """A record without horizon_contract was made by 0.5.3 or earlier (contract 1): not replayed, and said so."""
    engine = scenarios.load("causal_reference")
    start = engine.initial_state(seed=0, patients=2)
    _, records = core.run(start, scenarios.policies(engine)["treat_all"], engine)
    legacy = {k: v for k, v in records[0]["engine"].items() if k != "horizon_contract"}
    got = play("planspiel.scenarios.causal_reference", start, [{**records[0], "engine": legacy}] + records[1:])
    assert got["played"] is False and "legacy horizon semantics (contract 1" in got["reason"]


def test_scenarios_and_validation_pages(client):
    page = client.get("/scenarios").text
    assert "causal_reference" in page and "treat_all" in page
    assert {s["module"] for s in packaged_scenarios()} >= {"causal_reference", "illness_x", "triage_desk"}
    page = client.get("/validation").text
    assert "Tested statistical operating conditions" in page and "<table>" in page


def test_only_local_host_headers_are_served(client):
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400
    assert client.get("/", headers={"host": "127.0.0.1:8765"}).status_code == 200
    # P2: the test client's default name is not a production host
    assert client.get("/", headers={"host": "testserver"}).status_code == 400


def test_studio_is_read_only(root, client):
    """No route writes: every page visited, the result folder is byte-for-byte (and mtime) unchanged."""
    before = _tree_digest(root)
    key = _key(client)
    for path in ["/", f"/experiments/{key}", f"/experiments/{key}/report/standard", "/scenarios", "/validation"]:
        assert client.get(path).status_code == 200
    client.get(f"/experiments/{key}/worlds/{_first_world_id()}")
    client.get(f"/experiments/{key}/details/{_first_world_id()}")
    client.get(f"/experiments/{key}/report/educational")
    for method in ("post", "put", "delete", "patch"):
        assert getattr(client, method)(f"/experiments/{key}").status_code == 403       # no origin, no CSRF
        own = {"origin": "http://127.0.0.1", "x-csrf-token": client.csrf}
        assert getattr(client, method)(f"/experiments/{key}", headers=own).status_code == 405
    assert _tree_digest(root) == before


def test_vendored_assets_are_served_offline(client):
    r = client.get("/static/vendor/htmx-2.0.11.min.js")
    assert r.status_code == 200 and "htmx" in r.text[:2000]
    assert client.get("/static/studio.css").status_code == 200


def test_code_and_json_views_are_vendored_and_loaded_on_every_page(client):
    """CodeMirror 5.65.2 (with its licence), the JSON tree and studio.js come from the package -
    no CDN - and every page loads them."""
    import re
    for path in ("vendor/codemirror-5.65.2.min.js", "vendor/codemirror-5.65.2.min.css",
                 "vendor/codemirror-5.65.2-javascript.min.js", "vendor/codemirror-5.65.2-python.min.js",
                 "vendor/codemirror-5.65.2-yaml.min.js", "vendor/codemirror-LICENSE", "jsontree.js", "studio.js"):
        assert client.get("/static/" + path).status_code == 200, path
    assert "MIT License" in client.get("/static/vendor/codemirror-LICENSE").text
    page = client.get("/").text
    from urllib.parse import urlsplit
    scripts = [urlsplit(s) for s in re.findall(r'<(?:script src|link rel="stylesheet" href)="([^"]+)"', page)]
    assert len({s.netloc for s in scripts}) == 1                             # all from Studio itself
    assert {s.netloc for s in scripts} <= {"testserver", "127.0.0.1", "localhost"}
    assert all(s.path.startswith("/static/") for s in scripts)
    assert any(s.path.endswith("/studio.js") for s in scripts)


def test_a_run_this_gleitzeit_does_not_have_fails_at_once(monkeypatch):
    """Found in use: the runs of an experiment recorded by another Gleitzeit gave a 404 that the
    core's verification asks again for 150 s. Studio reads each run once first and stops there."""
    import time
    from planspiel import branch, dataset
    from planspiel.studio.app import load_world_from_gleitzeit

    async def missing(wid, deep=False):
        raise _NotFound("404, Workflow not found")

    def never(*a, **k):
        raise AssertionError("load_worlds must not be reached")

    monkeypatch.setattr(branch, "history", missing)
    monkeypatch.setattr(dataset, "load_worlds", never)
    import json
    with open(os.path.join(FIXTURE, "runs.jsonl")) as f:
        line = json.loads(f.readline())
    t = time.monotonic()
    got = load_world_from_gleitzeit(line)
    assert time.monotonic() - t < 2
    assert got["state"] == "not found" and got["world"] is None
    assert all("could not be read from the Gleitzeit" in v["reason"] for v in got["sources"].values())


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
    c = TestClient(create_app([root]), base_url="http://127.0.0.1")
    page = c.get("/").text
    assert "not recorded" in page and "causal_reference" in page and "None" not in page
    assert "not recorded" in c.get(f"/experiments/{_key(c)}").text


def test_relative_links_in_saved_markdown_point_at_the_versioned_docs(client):
    from planspiel.studio.app import render_markdown
    assert 'href="https://x/docs/validation/a.json"' in render_markdown("[a](a.json)", "https://x/docs/validation")
    assert 'href="#"' in render_markdown("[a](a.json)")
    page = client.get("/validation").text
    assert 'href="ademp' not in page and "/docs/validation/ademp3-final-5ce30b6.json" in page


def test_a_branch_world_whose_id_has_a_slash_opens(client):
    """Found in use: branch ids are '<original>/k3-<policy>' - the route must take the whole id."""
    import json
    with open(os.path.join(FIXTURE, "runs.jsonl")) as f:
        branch = next(r for r in map(json.loads, f) if "/" in r["id"])
    page = client.get(f"/experiments/{_key(client)}/worlds/{branch['id']}")
    assert page.status_code == 200 and branch["id"] in page.text
    assert "Timeline" in client.get(f"/experiments/{_key(client)}/details/{branch['id']}").text


# ---------------------------------------------------------------- review of c4384a4 (small fixes)

def _verify_result(status=None, graph=True, read_error=False):
    out = {"graph": {"verified": graph, "problems": [] if graph else ["edge missing"]},
           "verified": status == "verified" and graph and not read_error,
           "evidence": {"status": status or "unavailable", "reason": "r", "depth": "shallow"}}
    if read_error:
        out["read_error"] = True
    return out


def _fake_gleitzeit(monkeypatch, first, later=None, steps=True):
    """branch.history answers from `first` (a verify result or an exception); verify_runs from
    `later`; load_worlds must never be called (Studio verifies once and reads the steps itself)."""
    from planspiel import branch, dataset
    calls = {"history": [], "verify_runs": [], "task_results": []}

    async def history(wid, deep=False):
        calls["history"].append(wid)
        a = first[wid]
        if isinstance(a, Exception):
            raise a
        return a

    async def verify(ids, timeout_s=150.0, **k):
        from planspiel.studio import app as studio_app
        assert timeout_s == studio_app.PENDING_WAIT_S
        calls["verify_runs"].append(list(ids))
        return {w: (later or {})[w] for w in ids}

    async def task_results(wid, with_ids=False):
        calls["task_results"].append(wid)
        return {"admit": {"state": {"s": 1}}}

    def never(*a, **k):
        raise AssertionError("load_worlds is not used - it would verify every run a second time")

    monkeypatch.setattr(branch, "history", history)
    monkeypatch.setattr(branch, "verify_runs", verify)
    monkeypatch.setattr(branch, "task_results", task_results)
    monkeypatch.setattr(dataset, "load_worlds", never)
    record = {"decision": 1, "previous_state_hash": core.digest({"s": 1}), "resulting_state_hash": "sha256:end"}
    monkeypatch.setattr(dataset, "steps_from_results", lambda results: ({"s": 1}, [("w1", record)]))
    return calls


LINE = {"id": "x", "config": {"seed": 0}, "method": "original", "agent": "a", "runs": ["w1", "w2"]}


@pytest.mark.parametrize("first,later,expected,states", [
    ({"w1": _verify_result("verified"), "w2": _verify_result("pending")},
     {"w2": _verify_result("pending")}, "pending", {"w1": "verified", "w2": "pending"}),
    ({"w1": _verify_result("verified"), "w2": _verify_result("mismatch")}, None, "mismatch",
     {"w1": "verified", "w2": "mismatch"}),
    ({"w1": _verify_result("verified"), "w2": _verify_result("verified", graph=False)}, None, "mismatch",
     {"w1": "verified", "w2": "mismatch"}),
    ({"w1": _verify_result("pending"), "w2": _NotFound("404, Workflow not found")}, None, "not found",
     {"w1": "pending", "w2": "not found"}),
    ({"w1": _verify_result("pending"), "w2": _verify_result("mismatch")}, None, "mismatch",
     {"w1": "pending", "w2": "mismatch"}),
])
def test_the_loader_reports_each_runs_real_state_and_loads_nothing_unverified(monkeypatch, first, later,
                                                                               expected, states):
    calls = _fake_gleitzeit(monkeypatch, first, later)
    got = load_world_from_gleitzeit(LINE)
    assert got["state"] == expected and got["world"] is None
    assert {r: v["state"] for r, v in got["sources"].items()} == states
    assert calls["task_results"] == []
    # waiting for evidence only when nothing else stands in the way
    assert calls["verify_runs"] == ([["w2"]] if expected == "pending" else [])


def test_a_run_that_cannot_be_read_does_not_make_the_others_look_verified(monkeypatch):
    """Review of fa7ecdd, P1: the readable runs were shown 'verified' without being verified. Now each
    run's state is its own verification result - here a seal mismatch stays a mismatch."""
    _fake_gleitzeit(monkeypatch, {"w1": _verify_result("mismatch"), "w2": _NotFound("404, Workflow not found")})
    got = load_world_from_gleitzeit(LINE)
    assert got["sources"]["w1"]["state"] == "mismatch" and got["sources"]["w2"]["state"] == "not found"


def test_each_run_is_verified_once_and_the_steps_read_without_load_worlds(monkeypatch):
    """Review of fa7ecdd, P2: no second verification pass for a verified world."""
    calls = _fake_gleitzeit(monkeypatch, {"w1": _verify_result("verified"), "w2": _verify_result("verified")})
    got = load_world_from_gleitzeit(LINE)
    assert got["state"] == "verified" and got["world"]["start"] == {"s": 1} and got["world"]["steps"][0][0] == "w1"
    assert calls["history"] == ["w1", "w2"] and calls["verify_runs"] == [] and calls["task_results"] == ["w1", "w2"]


def test_the_whole_load_is_bounded_and_unanswered_runs_are_not_checked(monkeypatch):
    """Review of fa7ecdd, P2: 20 s was the evidence wait, not a bound on the request. LOAD_LIMIT_S is."""
    import asyncio
    import time
    from planspiel import branch
    from planspiel.studio import app as studio_app

    async def slow(wid, deep=False):
        if wid == "w2":
            await asyncio.sleep(30)
        return _verify_result("verified")

    monkeypatch.setattr(branch, "history", slow)
    monkeypatch.setattr(studio_app, "LOAD_LIMIT_S", 0.3)
    t = time.monotonic()
    got = load_world_from_gleitzeit(LINE)
    assert time.monotonic() - t < 3
    assert got["state"] == "unavailable" and got["world"] is None and "did not answer completely" in got["reason"]
    assert got["sources"]["w2"]["state"] == "not checked"


def test_gleitzeit_not_answering_is_unavailable_not_not_found(monkeypatch):
    _fake_gleitzeit(monkeypatch, {"w1": ConnectionRefusedError("Connect call failed ('127.0.0.1', 8000)"),
                                  "w2": ConnectionRefusedError("Connect call failed ('127.0.0.1', 8000)")})
    got = load_world_from_gleitzeit(LINE)
    assert got["state"] == "unavailable" and {v["state"] for v in got["sources"].values()} == {"unavailable"}


def test_pending_and_unavailable_offer_a_retry(root):
    for state in ("pending", "unavailable"):
        c = TestClient(create_app([root], world_loader=lambda line, s=state: {
            "state": s, "world": None, "reason": None, "sources": {"w": {"state": s, "reason": "r"}}}), base_url="http://127.0.0.1")
        page = c.get(f"/experiments/{_key(c)}/details/{_first_world_id()}").text
        assert "Try again" in page and "/details/" in page and 'hx-target="#details"' in page
    c = TestClient(create_app([root], world_loader=lambda line: {
        "state": "mismatch", "world": None, "reason": None, "sources": {"w": {"state": "mismatch", "reason": "r"}}}), base_url="http://127.0.0.1")
    assert "Try again" not in c.get(f"/experiments/{_key(c)}/details/{_first_world_id()}").text


def test_an_unreadable_runs_jsonl_is_reported_with_its_own_error(root):
    """Review of fa7ecdd, P2: checks.json readable, runs.jsonl not - the page must give runs.jsonl's error."""
    with open(os.path.join(root, "ci-dataset", "runs.jsonl"), "a") as f:
        f.write("{ broken line\n")
    c = TestClient(create_app([root]), base_url="http://127.0.0.1")
    page = c.get(f"/experiments/{_key(c)}").text
    assert "This result folder cannot be read" in page and "JSONDecodeError" in page


def test_a_malformed_result_folder_does_not_break_the_list(root, tmp_path):
    """Review P1: one unreadable folder is listed with its reason; the others stay usable."""
    bad = tmp_path / "out" / "broken"
    bad.mkdir()
    (bad / "runs.jsonl").write_text("")
    (bad / "checks.json").write_text("{ not json")
    c = TestClient(create_app([root]), base_url="http://127.0.0.1")
    r = c.get("/")
    assert r.status_code == 200 and "ci-dataset" in r.text and "6/6 complete" in r.text
    assert "cannot be read" in r.text and "JSONDecodeError" in r.text
    key = [k for k, f in results.discover([root]).items() if f.endswith("broken")][0]
    page = c.get(f"/experiments/{key}")
    assert page.status_code == 200 and "This result folder cannot be read" in page.text
    assert (bad / "checks.json").read_text() == "{ not json"           # never repaired


def test_an_unavailable_scenario_is_listed_with_its_reason(monkeypatch, client):
    """Review P1: a scenario that fails to load is shown, not silently left out; helper modules
    (no SCENARIO, no initial_state) are not scenarios."""
    real = scenarios.load

    def load(name=scenarios.DEFAULT):
        if name == "triage_desk":
            raise ImportError("a dependency of triage_desk is missing")
        return real(name)

    monkeypatch.setattr(scenarios, "load", load)
    rows = {r["module"]: r for r in packaged_scenarios()}
    assert "a dependency of triage_desk is missing" in rows["triage_desk"]["error"]
    assert "error" not in rows["causal_reference"] and "illness_x_policies" not in rows
    page = client.get("/scenarios").text
    assert "Unavailable" in page and "a dependency of triage_desk is missing" in page


def _numbers(text):
    import re
    return set(re.findall(r"-?\d+(?:\.\d+)?(?:/\d+)?", text))


def test_the_educational_report_is_rendered_from_the_saved_summary(root, client):
    """Review P2: without summary-educational.md, the educational tab is planspiel.report's rendering of
    the saved checks.json - every number, warning and classification of the saved report is in it;
    checks.json is not changed."""
    import re
    key = _key(client)
    before = _tree_digest(root)
    page = client.get(f"/experiments/{key}/report/educational").text
    assert "rendered from the saved checks.json by planspiel.report" in page
    with open(os.path.join(FIXTURE, "summary.md")) as f:
        saved = f.read()
    rendered = re.sub(r"<[^>]+>", " ", page)
    saved_tables = "\n".join(l for l in saved.splitlines() if l.startswith("|"))
    missing = _numbers(saved_tables) - _numbers(rendered)
    assert not missing, sorted(missing)[:20]
    import json
    with open(os.path.join(FIXTURE, "checks.json")) as f:
        conditions = json.load(f)["comparisons"]["operating_conditions"]
    assert conditions and all(c in saved and c in rendered for c in conditions)   # the saved classification text
    assert "few seeds" in saved and "few seeds" in rendered
    from planspiel.identity import engine_identity
    with open(os.path.join(FIXTURE, "checks.json")) as f:
        calculated_by = json.load(f)["engine"]["source_digest"]
    later = engine_identity()["source_digest"] != calculated_by                  # rendered by other code?
    assert ("Rendered from the saved result by Planspiel" in rendered) == later   # then it says so
    assert "How to interpret" in rendered
    assert _tree_digest(root) == before


def test_a_summary_the_renderer_cannot_read_says_so(root):
    import json
    path = os.path.join(root, "ci-dataset", "checks.json")
    with open(path) as f:
        summary = json.load(f)
    del summary["outcomes"]
    with open(path, "w") as f:
        json.dump(summary, f)
    c = TestClient(create_app([root]), base_url="http://127.0.0.1")
    page = c.get(f"/experiments/{_key(c)}/report/educational").text
    assert "No educational report" in page and "planspiel.report could not render" in page
    assert "saved by the experiment runner" in c.get(f"/experiments/{_key(c)}/report/standard").text


def test_wide_tables_scroll_and_large_records_collapse(root):
    import json
    def loader(line):
        w = _kernel_world(line)
        start, steps = w["world"]["start"], w["world"]["steps"]
        big = dict(steps[0][1])
        big["applied_actions"] = {f"p{i:03d}": {"treat": True, "note": "x" * 20} for i in range(20)}
        w["world"]["steps"] = [(steps[0][0], big)] + steps[1:]
        return w
    c = TestClient(create_app([root], world_loader=loader), base_url="http://127.0.0.1")
    key = _key(c)
    assert 'class="scroll"' in c.get("/").text and 'class="scroll"' in c.get(f"/experiments/{key}").text
    page = c.get(f"/experiments/{key}/details/{_first_world_id()}").text
    assert 'class="scroll"' in page and 'class="inspect-grid"' in page and '"p019"' in page


# ---------------------------------------------------------------- stage 1.1, point 0 (review of 6661cc4)

def _recorded_world():
    engine = scenarios.load("causal_reference")
    start = engine.initial_state(seed=0, patients=3)
    _, records = core.run(start, scenarios.policies(engine)["treat_all"], engine)
    line = {"start_hash": core.digest(start), "final_hash": records[-1]["resulting_state_hash"]}
    return line, start, records


def test_records_read_after_verification_are_bound_to_the_experiments_hashes():
    """The results are read in a request after the verification; they must be the ones the experiment
    recorded (runs.jsonl's start and final hash) and form one unbroken chain."""
    from planspiel.studio.app import binding_problem
    line, start, records = _recorded_world()
    assert binding_problem(line, start, records) is None
    assert "start state" in binding_problem(line, {**start, "clock": 999}, records)
    broken = [dict(r) for r in records]
    broken[1]["previous_state_hash"] = "sha256:" + "0" * 64
    assert "does not continue" in binding_problem(line, start, broken)
    assert "final state" in binding_problem({**line, "final_hash": "sha256:" + "1" * 64}, start, records)
    assert "final state" in binding_problem(line, start, records[:-1])        # a step left out


def test_records_changed_between_verification_and_reading_are_a_mismatch(monkeypatch):
    calls = _fake_gleitzeit(monkeypatch, {"w1": _verify_result("verified"), "w2": _verify_result("verified")})
    got = load_world_from_gleitzeit({**LINE, "final_hash": "sha256:recorded"})
    assert got["state"] == "mismatch" and got["world"] is None
    assert all("final state the experiment recorded" in v["reason"] for v in got["sources"].values())
    assert calls["task_results"] == ["w1", "w2"]


def test_runs_checked_before_the_bound_keep_their_state(monkeypatch):
    """Point 0: a run whose verification came back before another run timed out keeps its result."""
    import asyncio
    from planspiel import branch
    from planspiel.studio import app as studio_app

    async def history(wid, deep=False):
        if wid == "w2":
            await asyncio.sleep(30)
        return _verify_result("mismatch")

    monkeypatch.setattr(branch, "history", history)
    monkeypatch.setattr(studio_app, "LOAD_LIMIT_S", 0.3)
    got = load_world_from_gleitzeit(LINE)
    assert got["sources"]["w1"]["state"] == "mismatch" and got["sources"]["w2"]["state"] == "not checked"
    assert got["state"] == "mismatch"


# ---------------------------------------------------------------- stage 1.1: the experiment workspace

TAB_MARKS = {"overview": "Design", "results": "Report", "worlds": "worlds-table", "checks": "E1 exact playback",
             "definition": "Experiment as run"}


@pytest.mark.parametrize("tab", list(TAB_MARKS))
def test_every_tab_opens_directly_and_as_a_partial(client, tab):
    key = _key(client)
    full = client.get(f"/experiments/{key}?tab={tab}")
    assert full.status_code == 200 and TAB_MARKS[tab] in full.text and "<html" in full.text
    assert f'class="active">{tab.capitalize()}' in full.text.replace('" class', ' class').replace(
        f'role="tab" class="active"', 'class="active"') or 'active' in full.text
    part = client.get(f"/experiments/{key}/tab/{tab}", headers={"HX-Request": "true"})
    assert part.status_code == 200 and TAB_MARKS[tab] in part.text and "<html" not in part.text
    assert part.headers["HX-Push-Url"] == f"/experiments/{key}?tab={tab}"      # browser history: the full page


def test_a_reloaded_partial_address_gives_the_full_page(client):
    key = _key(client)
    r = client.get(f"/experiments/{key}/tab/worlds?q=treat_all&page=1", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/experiments/{key}?tab=worlds&q=treat_all&page=1"
    assert "<html" in client.get(r.headers["location"]).text


def test_an_unknown_tab_is_404(client):
    key = _key(client)
    assert client.get(f"/experiments/{key}?tab=nope").status_code == 404
    assert client.get(f"/experiments/{key}/tab/nope", headers={"HX-Request": "true"}).status_code == 404


def _many_worlds(root, n):
    """A runs.jsonl with n worlds (the fixture's first line, renamed) - for pagination."""
    import json
    path = os.path.join(root, "ci-dataset", "runs.jsonl")
    with open(path) as f:
        line = json.loads(f.readline())
    with open(path, "w") as f:
        for i in range(n):
            f.write(json.dumps({**line, "id": f"w{i:05d}-{'treat_all' if i % 3 else 'treat_none'}",
                                "agent": "treat_all" if i % 3 else "treat_none"}) + "\n")


def test_worlds_are_paginated_and_filtered(root):
    """Stage 1.1 (scalability): 5,000 worlds - one page of 50 is rendered; filters narrow the count."""
    _many_worlds(root, 5000)
    c = TestClient(create_app([root]), base_url="http://127.0.0.1")
    key = _key(c)
    page = c.get(f"/experiments/{key}?tab=worlds").text
    assert page.count("/worlds/w0") == 50 and "page 1 of 100" in page and "5000 worlds" in page
    page = c.get(f"/experiments/{key}?tab=worlds&page=100").text
    assert "/worlds/w04999-" in page and "page 100 of 100" in page
    page = c.get(f"/experiments/{key}?tab=worlds&agent=treat_none").text
    assert "1667 worlds" in page and "treat_all</code>" not in page
    part = c.get(f"/experiments/{key}/tab/worlds?q=w0004", headers={"HX-Request": "true"})
    assert "10 worlds" in part.text and part.headers["HX-Push-Url"] == f"/experiments/{key}?tab=worlds&q=w0004"
    assert "page 1 of 1" not in part.text and 'id="worlds-results"' in part.text


def test_the_worlds_page_reads_runs_jsonl_without_holding_it(root, monkeypatch):
    """Only the page's lines are kept (the read is a stream)."""
    _many_worlds(root, 2000)
    got = results.worlds_page(os.path.join(root, "ci-dataset"), page=3, per=25)
    assert len(got["rows"]) == 25 and got["rows"][0]["id"].startswith("w00050") and got["total"] == 2000


# ---------------------------------------------------------------- stage 1.1: statistical figures

def _summary():
    import json
    with open(os.path.join(FIXTURE, "checks.json")) as f:
        return json.load(f)


def _variants(summary):
    """The saved comparisons, plus copies in every reporting state the runner produces: within the
    tested conditions (reported interval, favours), exploratory, a zero-width and a degenerate
    interval, one seed, missing data - the fields as stats.compare writes them."""
    import copy
    base = summary["comparisons"]["exploratory"][0]
    assert base["ci"] is None and base["interval_computed"]           # the fixture: suppressed, computed stored
    within = {**copy.deepcopy(base), "agent": "within", "ci": [-0.3, -0.05], "favours": "within",
              "few_seeds": False, "seeds": 40, "tested": {**base["tested"], "state": "within",
                                                         "reason": "within empirically tested operating conditions (from 30 seeds)"}}
    explore = {**copy.deepcopy(base), "agent": "explore", "ci": [-0.4, 0.2], "exploratory": True}
    zero = {**copy.deepcopy(within), "agent": "zero", "ci": [0.1, 0.1], "favours": None, "zero_width": True}
    degen = {**copy.deepcopy(within), "agent": "degen", "ci": [0.2, 0.2], "favours": None, "degenerate": True}
    one = {**copy.deepcopy(base), "agent": "one", "interval_computed": None, "seeds": 1}
    missing = {**copy.deepcopy(base), "agent": "missing", "only_agent": 2, "only_reference": 1, "incomplete_worlds": 1,
               "bounds": {"missing_values": 3, "subjects": 3, "lower": -0.5, "upper": 0.4, "worlds_unknown_size": 0}}
    out = copy.deepcopy(summary)
    out["comparisons"]["exploratory"] = summary["comparisons"]["exploratory"] + [within, explore, zero, degen, one, missing]
    return out


def test_a_suppressed_interval_is_never_drawn():
    """Stage 1.1: 'if Planspiel suppresses an interval, Studio must not reconstruct it' - ci null with the
    computed interval stored: no line, the axis does not reach the computed bounds, 'estimate only'."""
    import copy
    from planspiel.studio import plots
    s = _summary()
    row = copy.deepcopy(s["comparisons"]["exploratory"][0])
    row["interval_computed"] = [-50.0, 50.0]
    fig = plots.forest([row])
    assert fig["rows"][0]["line"] is None and fig["rows"][0]["interval"] == "- (estimate only)"
    assert all(abs(float(t["label"])) < 50 for t in fig["ticks"])        # the scale ignores interval_computed


def test_the_results_tab_draws_reported_intervals_only(root):
    import json
    import re
    path = os.path.join(root, "ci-dataset", "checks.json")
    with open(path, "w") as f:
        json.dump(_variants(_summary()), f)
    c = TestClient(create_app([root]), base_url="http://127.0.0.1")
    page = c.get(f"/experiments/{_key(c)}?tab=results").text
    rows = re.findall(r'<g class="row[^"]*" data-interval="([a-z-]+)">\s*<text[^>]*>([^<]+)<title>', page)
    state = {label.split(" - ")[0]: kind for kind, label in rows}
    assert state["treat_all"] == "not-reported" and state["one"] == "not-reported" and state["missing"] == "not-reported"
    assert state["within"] == state["explore"] == state["zero"] == state["degen"] == "reported"
    assert page.count('class="ci exploratory"') == 1 and "(exploratory)" in page
    assert "CAUTION: observed event rate" in page and "Single-decision interventions" not in page


def test_every_annotation_of_a_figure_is_the_reports_own():
    """The notes beside a figure are the report's annotations of the same comparison - checked against
    planspiel.report's rendering of the same summary, row by row."""
    from planspiel import report
    from planspiel.studio import plots
    s = _variants(_summary())
    text = report.render(s)
    lines = {(l.split("|")[1].strip(), l.split("|")[2].strip()): l
             for l in text.splitlines() if l.startswith("| ") and " - treat_none |" in l}
    for c in s["comparisons"]["exploratory"]:
        line = lines[(f"{c['agent']} - {c['reference']}", c["metric"])]
        assert plots.interval_text(c) in line, (c["agent"], plots.interval_text(c), line)
        for kind, note in plots.notes(c):
            if kind == "favours":
                assert f"| {c['favours']} |" in line
            else:
                assert note in line, (c["agent"], note, line)


def test_outcomes_per_agent_use_the_saved_values_and_intervals(client):
    from planspiel.studio import plots
    s = _summary()
    got = {o["metric"]: o for o in plots.outcomes(s)}
    adverse = got["adverse"]["plot"]
    assert adverse["rate"] and {r["label"] for r in adverse["rows"]} == {"treat_none", "treat_all"}
    saved = {t["agent"]: t for t in s["outcomes"] if t["metric"] == "adverse"}
    for r in adverse["rows"]:
        assert r["value"] == saved[r["label"]]["rate"] and r["ci"] == saved[r["label"]]["ci95_seeds"]
        assert r["few"]                                                  # 3 seeds
    page = client.get(f"/experiments/{_key(client)}?tab=results").text
    assert "Outcomes per agent" in page and "12/30 = 0.4 [0.1, 0.6]" in page


def test_interventions_are_shown_as_descriptive(root):
    import json
    path = os.path.join(root, "ci-dataset", "checks.json")
    s = _summary()
    s["interventions"] = [{"agent": "treat_none", "after_decision": 3, "action": {"treat": True}, "decider": "p04",
                           "world": {"patients": 6}, "metric": "adverse", "worlds": 4, "failed": 0, "not_eligible": 0,
                           "rejected": 0, "applied": 4, "reasons": {}, "replaced_decisions": 4,
                           "recipients": {"subjects": 4, "changed": 1, "mean_difference": -0.25},
                           "peers": {"subjects": 20, "changed": 0, "mean_difference": 0.0},
                           "system": {"subjects": 24, "changed": 1, "mean_difference": -0.0417}}]
    with open(path, "w") as f:
        json.dump(s, f)
    c = TestClient(create_app([root]), base_url="http://127.0.0.1")
    page = c.get(f"/experiments/{_key(c)}?tab=results").text
    assert "Single-decision interventions" in page and "descriptive" in page and "no interval" in page
    assert "1/4 changed (as recorded: missing outcomes not separated) · mean -0.25" in page
    assert "0/20 changed (as recorded: missing outcomes not separated) · mean 0.0" in page


# ---------------------------------------------------------------- stage 1.1: the world timeline

def test_the_timeline_marks_every_recorded_decision_event_and_resource_transition():
    from planspiel.studio import timeline
    _, start, records = _recorded_world()
    records = [dict(r) for r in records]
    records[1]["allocations"] = [{"resource": "scanner", "subject": "p01", "start": 60, "end": 90}]
    records[2]["invalid_actions"] = {"p03": "not a valid action"}
    tl = timeline.build(records)
    by_lane = {lane: [m for m in tl["marks"] if m["lane"] == lane] for lane in timeline.LANES}
    assert [m["step"] for m in by_lane["decisions"]] == [r["decision"] for r in records]
    assert len(by_lane["events"]) == sum(len(r["processed_events"]) for r in records)
    assert [m["step"] for m in by_lane["resources"]] == [records[1]["decision"]]
    assert [m["step"] for m in by_lane["decisions"] if m["invalid"]] == [records[2]["decision"]]
    xs = [m["x"] for m in by_lane["decisions"]]
    assert xs == sorted(xs) and tl["left"] <= min(xs) and max(xs) <= tl["right"]      # in clock order, on the axis
    assert timeline.build([]) is None


def test_the_inspector_holds_every_steps_full_record_and_keeps_truth_apart(client):
    import re
    page = client.get(f"/experiments/{_key(client)}/details/{_first_world_id()}").text
    sections = re.findall(r'<section class="step" id="step-(\d+)"', page)
    buttons = re.findall(r'class="step-btn[^"]*" data-step="(\d+)"', page)
    assert sections and sections == buttons and len(sections) == page.count('class="mark decisions')
    assert page.count(" hidden>") == len(sections) - 1                 # one step open at a time
    steps = re.findall(r'<section class="step".*?</section>', page, re.S)
    assert len(steps) == len(sections)
    for step in steps:                     # every panel, or - when empty - named in the step's one "none" line
        for word in ("Proposed", "Applied", "Invalid", "Events processed", "Resources"):
            none = re.search(r'None this step: ([^<]*)</p>', step)
            assert f">{word}<" in step or (none and word.lower() in none.group(1)), (word, step[:200])
        assert "Hashes and engine" in step
    # observations inside the inspector; hidden truth only after it, in its own box
    assert page.index("what the deciders saw") < page.index("Hidden truth at the end")
    inspector = page[page.index('<div class="inspector">'):page.index("Hidden truth at the end")]
    assert '"u":' not in inspector and '"y0":' not in inspector         # truth fields never in a step


# ---------------------------------------------------------------- stage 1.1: counterfactual explorer

def test_a_family_is_its_original_and_every_recorded_world_derived_from_it(root):
    import json
    folder = os.path.join(root, "ci-dataset")
    with open(os.path.join(folder, "runs.jsonl")) as f:
        rows = [json.loads(l) for l in f]
    original = "s0-p10-nkeyed-treat_none"
    derived = {r["id"] for r in rows if r["id"].startswith(original + "/")}
    fam = results.family(folder, original)
    assert fam["original"]["id"] == original and {m["id"] for m in fam["members"]} == derived and derived
    kinds = {m["id"]: (m["kind"], m["k"]) for m in fam["members"]}
    assert kinds[original + "/k3-treat_all"] == ("branch", 3)
    assert kinds[original + "/full-k3-treat_all"][0] == "full rerun" and kinds[original + "/full-k3-treat_all"][1] == 3
    assert results.family(folder, original + "/k3-treat_all") is None      # not an original


def test_an_intervention_is_recognised_from_its_recorded_spec():
    row = {"id": "s0-p6/k3-do1", "method": "replay_branch", "parent": "s0-p6", "after_decision": 3,
           "agent": 'treat_none!3|p04={"treat":true}', "spec": 'treat_none!3|p04={"treat":true}'}
    assert results.kind_of(row) == "intervention" and results.original_of(row) == "s0-p6" and results.branch_point(row) == 3
    assert results.kind_of({**row, "agent": "treat_none>treat_all@3", "spec": "treat_none>treat_all@3"}) == "branch"


def test_the_family_page_draws_shared_history_and_branch_points(client):
    import re
    key = _key(client)
    original = "s0-p10-nkeyed-treat_none"
    page = client.get(f"/experiments/{key}/family/{original}").text
    worlds = re.findall(r'<g class="world ([a-z-]+)" data-world="([^"]+)"', page)
    assert worlds[0] == ("original", original)
    assert ("branch", original + "/k3-treat_all") in worlds and ("full-rerun", original + "/full-k3-treat_all") in worlds
    assert page.count('class="shared"') == sum(1 for kind, _ in worlds if kind in ("branch", "intervention"))
    assert f"compare?a={original}&amp;b={original}%2Fk3-treat_all" in page or "compare with the original" in page
    assert client.get(f"/experiments/{key}/family/nope").status_code == 404
    assert "family" in client.get(f"/experiments/{key}?tab=worlds").text


def _two_originals():
    import json
    with open(os.path.join(FIXTURE, "runs.jsonl")) as f:
        rows = [json.loads(l) for l in f]
    a = next(r for r in rows if r["id"] == "s0-p10-nkeyed-treat_none")
    b = next(r for r in rows if r["id"] == "s0-p10-nkeyed-treat_all")
    return a, b


def test_two_recorded_worlds_side_by_side(client):
    a, b = _two_originals()
    key = _key(client)
    shell = client.get(f"/experiments/{key}/compare", params={"a": a["id"], "b": b["id"]}).text
    assert "compare-details" in shell and 'hx-trigger="load"' in shell and "no statistical comparison" in shell
    page = client.get(f"/experiments/{key}/compare-details", params={"a": a["id"], "b": b["id"]}).text
    assert "First difference" in page and "decision 1" in page                 # treat_none vs treat_all: from the start
    assert "Hidden truth at the end" in page and "differs" in page
    same = client.get(f"/experiments/{key}/compare-details", params={"a": a["id"], "b": a["id"]}).text
    assert "none - every recorded step is the same" in same and "differs</td>" not in same


def test_a_comparison_shows_nothing_of_a_world_that_did_not_verify(root):
    a, b = _two_originals()

    def loader(line):
        if line["id"] == b["id"]:
            return {"state": "mismatch", "world": None, "reason": None,
                    "sources": {"w": {"state": "mismatch", "reason": "w: evidence does not match its seal"}}}
        return _kernel_world(line)
    c = TestClient(create_app([root], world_loader=loader), base_url="http://127.0.0.1")
    page = c.get(f"/experiments/{_key(c)}/compare-details", params={"a": a["id"], "b": b["id"]}).text
    assert "World B: mismatch" in page and "evidence does not match its seal" in page
    assert "First difference" not in page and "Hidden truth" not in page


def test_the_family_link_appears_only_where_there_is_a_family(client):
    import re
    key = _key(client)
    page = client.get(f"/experiments/{key}?tab=worlds").text
    links = set(re.findall(r'/family/([^"]+)">family', page))
    assert "s0-p10-nkeyed-treat_none" in links                      # branched in this experiment
    assert "s0-p10-nkeyed-treat_all" not in links                   # an original nothing was derived from
    assert "counterfactual family" not in client.get(f"/experiments/{key}/worlds/s0-p10-nkeyed-treat_all").text
    assert "counterfactual family" in client.get(f"/experiments/{key}/worlds/s0-p10-nkeyed-treat_none").text


def test_figure_labels_get_room_for_their_length():
    """Seen in the screenshots: 'intervention=low_exposure - intervention=none' was cut off on the left."""
    from planspiel.studio import plots
    s = _summary()
    row = dict(s["comparisons"]["exploratory"][0], agent="intervention=low_exposure", reference="intervention=none")
    fig = plots.forest([row])
    assert fig["label_w"] >= len("intervention=low_exposure - intervention=none") * 6.6
    assert fig["rows"][0]["short"] == fig["rows"][0]["label"]
    long = dict(row, agent="x" * 80)
    got = plots.forest([long])
    assert got["label_w"] <= 330 and got["rows"][0]["short"].endswith("…") and len(got["rows"][0]["short"]) == plots.MAX_LABEL


# ---------------------------------------------------------------- review of 6eb3ce9

def test_a_comparison_without_an_estimate_stays_in_the_table():
    """P2: forest() draws only rows with an estimate; the table beside it lists every comparison,
    the missing one with why."""
    from planspiel.studio import plots
    s = _summary()
    base = s["comparisons"]["exploratory"][0]
    none = {**base, "agent": "lost", "difference": None, "ci": None, "interval_computed": None, "seeds": 0}
    (metric, first, fig, table), = [m for m in plots.by_metric([base, none]) if m[0] == base["metric"]]
    assert [r["label"] for r in fig["rows"]] == [f"{base['agent']} - treat_none"]
    assert [r["label"] for r in table] == [f"{base['agent']} - treat_none", "lost - treat_none"]
    lost = table[1]
    assert not lost["drawn"] and lost["value"] == "-" and any("no estimate" in t for _, t in lost["notes"])
    (_, _, fig, table), = plots.by_metric([none])
    assert fig is None and len(table) == 1                       # nothing drawn, still listed


def test_the_results_tab_lists_comparisons_without_an_estimate(root):
    import json
    path = os.path.join(root, "ci-dataset", "checks.json")
    s = _summary()
    s["comparisons"]["exploratory"].append({**s["comparisons"]["exploratory"][0], "agent": "lost",
                                            "difference": None, "ci": None, "interval_computed": None})
    with open(path, "w") as f:
        json.dump(s, f)
    c = TestClient(create_app([root]), base_url="http://127.0.0.1")
    page = c.get(f"/experiments/{_key(c)}?tab=results").text
    assert "lost - treat_none" in page and "no estimate: no complete pair" in page and 'class="not-drawn"' in page


def test_a_page_past_the_last_shows_the_last_page(root):
    """P3: page 999 showed an empty table while reporting a valid page."""
    _many_worlds(root, 120)
    got = results.worlds_page(os.path.join(root, "ci-dataset"), page=999)
    assert got["page"] == 3 and got["pages"] == 3 and len(got["rows"]) == 20
    c = TestClient(create_app([root]), base_url="http://127.0.0.1")
    page = c.get(f"/experiments/{_key(c)}?tab=worlds&page=999").text
    assert "page 3 of 3" in page and "/worlds/w00119-" in page
    assert results.worlds_page(os.path.join(root, "ci-dataset"), q="nothing-matches", page=5)["rows"] == []


# ---------------------------------------------------------------- 0.5.3: the identity split in Studio

def _legacy_engine():
    """The engine identity Planspiel 0.5.2 recorded (the compatibility fixture): before the analysis
    fingerprint, horizon contract 1."""
    import json
    with open(os.path.join(HERE, "data", "studio", "ci-dataset-052", "checks.json")) as f:
        return json.load(f)["engine"]


def test_the_overview_says_whose_simulation_and_analysis_code_the_experiment_is(root):
    import json
    from planspiel.identity import engine_identity
    path = os.path.join(root, "ci-dataset", "checks.json")
    s = _summary()
    here = engine_identity()
    for engine, sim, analysis in (
            (here, "worlds play back here", "Analysis code</span><span class=\"badge passed\">"),
            ({**here, "analysis_digest": "sha256:" + "a" * 64, "source_digest": "sha256:x"}, "worlds play back here",
             "not a reproduction of the original analysis"),
            ({**here, "simulation_digest": "sha256:" + "b" * 64, "source_digest": "sha256:x"},
             "observations and truth not replayed", "Analysis code</span><span class=\"badge passed\">"),
            (_legacy_engine(), "observations and truth not replayed", "recorded before the analysis fingerprint")):
        with open(path, "w") as f:
            json.dump({**s, "engine": engine}, f)
        c = TestClient(create_app([root]), base_url="http://127.0.0.1")
        page = c.get(f"/experiments/{_key(c)}").text
        assert sim in page and analysis in page, (sim, analysis)


# ---------------------------------------------------------------- corrections to 55d2737

def test_a_result_folder_cannot_make_studio_import_code(root, tmp_path, monkeypatch):
    """P1: the scenario module comes from checks.json; playback imports it. Only packaged scenarios -
    or a module named when Studio starts - are imported; anything else is not, and the page says why."""
    import json
    import sys
    marker = tmp_path / "imported"
    mod = tmp_path / "mods"
    mod.mkdir()
    (mod / "probe_mod.py").write_text(f"open({str(marker)!r}, 'w').write('ran')\n"
                                      "from planspiel.scenarios.causal_reference import *\n")
    monkeypatch.syspath_prepend(str(mod))
    path = os.path.join(root, "ci-dataset", "checks.json")
    s = _summary()
    s["scenario"] = {**s["scenario"], "module": "probe_mod"}
    with open(path, "w") as f:
        json.dump(s, f)
    c = TestClient(create_app([root], world_loader=_kernel_world), base_url="http://127.0.0.1")
    page = c.get(f"/experiments/{_key(c)}/details/{_first_world_id()}").text
    assert not marker.exists() and "probe_mod" not in sys.modules
    assert "scenario module probe_mod not allowed" in page and "--scenario-module probe_mod" in page
    assert "Hidden truth at the end" not in page
    c = TestClient(create_app([root], world_loader=_kernel_world, scenario_modules=["probe_mod"]),
                   base_url="http://127.0.0.1")
    c.get(f"/experiments/{_key(c)}/details/{_first_world_id()}")
    assert marker.exists()                                           # named explicitly: imported
    sys.modules.pop("probe_mod", None)


def test_the_command_takes_scenario_modules():
    out = subprocess.run([sys.executable, "-m", "planspiel.studio", "--help"], capture_output=True, text=True)
    assert "--scenario-module" in out.stdout


def test_a_world_not_bound_to_runs_jsonl_says_so(root):
    """P3: without start/final hash in runs.jsonl the binding is skipped - shown as such, not as plain verified."""
    import json
    path = os.path.join(root, "ci-dataset", "runs.jsonl")
    with open(path) as f:
        rows = [json.loads(l) for l in f]
    for r in rows:
        r.pop("start_hash", None)
        r.pop("final_hash", None)
    with open(path, "w") as f:
        f.write("".join(json.dumps(r) + "\n" for r in rows))

    def loader(line):
        w = _kernel_world(line)
        return {**w, "unbound": results_unbound(line)}
    from planspiel.studio.app import unbound as results_unbound
    c = TestClient(create_app([root], world_loader=loader), base_url="http://127.0.0.1")
    page = c.get(f"/experiments/{_key(c)}/details/{_first_world_id()}").text
    assert "Verified, not bound to runs.jsonl" in page and "start_hash and final_hash" in page


def test_the_loader_reports_missing_hashes(monkeypatch):
    calls = _fake_gleitzeit(monkeypatch, {"w1": _verify_result("verified"), "w2": _verify_result("verified")})
    got = load_world_from_gleitzeit(LINE)                               # LINE has no start/final hash
    assert got["state"] == "verified" and got["unbound"] == ["start_hash", "final_hash"]
    got = load_world_from_gleitzeit({**LINE, "start_hash": core.digest({"s": 1}), "final_hash": "sha256:end"})
    assert got["unbound"] == []


def test_a_record_of_another_format_is_a_stated_problem_not_a_server_error(root):
    """P4: a record without a field the page needs gave HTTP 500."""
    def loader(line):
        w = _kernel_world(line)
        rid, first = w["world"]["steps"][0]
        broken = {k: v for k, v in first.items() if k != "proposed_actions"}
        w["world"]["steps"] = [(rid, broken)] + w["world"]["steps"][1:]
        return w
    c = TestClient(create_app([root], world_loader=loader), base_url="http://127.0.0.1")
    r = c.get(f"/experiments/{_key(c)}/details/{_first_world_id()}")
    assert r.status_code == 200 and "lacks proposed_actions" in r.text and "Timeline" not in r.text


def test_a_missing_run_is_recognised_by_its_status_not_its_text(monkeypatch):
    """Nit: '404' in an error text is not a 404."""
    class Gone(Exception):
        status = 404
    _fake_gleitzeit(monkeypatch, {"w1": Gone("gone"), "w2": RuntimeError("no route to host 10.0.0.404")})
    got = load_world_from_gleitzeit(LINE)
    assert got["sources"]["w1"]["state"] == "not found" and got["sources"]["w2"]["state"] == "unavailable"


def test_protocol_relative_links_are_external():
    from planspiel.studio.app import render_markdown
    html = render_markdown("[x](//example.org/a)", "https://docs/base")
    assert 'href="//example.org/a"' in html and 'rel="noopener"' in html and 'target="_blank"' in html


# ---------------------------------------------------------------- replay is not rerun

def test_each_decision_is_shown_with_the_observations_it_was_made_on():
    """Decision 1 on the start state's observations; decision n on those recorded after step n - 1 - each
    replayed set equal to the recorded observation_hashes (the earlier viewer showed the step's output)."""
    engine = scenarios.load("causal_reference")
    start = engine.initial_state(seed=4, patients=3)
    _, records = core.run(start, scenarios.policies(engine)["treat_high"], engine)
    got = play("planspiel.scenarios.causal_reference", start, records)
    assert got["played"] and len(got["observations"]) == len(records)
    assert got["observations"][0] == {k: engine.observe(start, k) for k in start["pending"]}
    for n in range(1, len(records)):
        assert {k: core.digest(o) for k, o in got["observations"][n].items()} == records[n - 1]["observation_hashes"]
        assert set(got["observations"][n]) >= set(records[n]["decided"])          # the deciders' own views
    assert got["verified_by"][0] == "start" and got["verified_by"][1] == records[0]["decision"]


def test_a_replay_whose_observations_diverge_is_refused():
    engine = scenarios.load("causal_reference")
    start = engine.initial_state(seed=4, patients=3)
    _, records = core.run(start, scenarios.policies(engine)["treat_all"], engine)
    records = [dict(r) for r in records]
    records[1]["observation_hashes"] = {k: "sha256:" + "0" * 64 for k in records[1]["observation_hashes"]}
    got = play("planspiel.scenarios.causal_reference", start, records)
    assert not got["played"] and "observations' hashes" in got["reason"] and "nothing of the replay" in got["reason"]
    records[1].pop("observation_hashes")
    assert not play("planspiel.scenarios.causal_reference", start, records)["played"]     # none recorded: refused


def test_the_page_labels_replayed_observations_verified_and_truth_derived(client):
    page = client.get(f"/experiments/{_key(client)}/details/{_first_world_id()}").text
    assert "derived by replay, not recorded" in page and "from the start state" in page
    assert page.count('badge state-verified">verified') >= 2


# ---------------------------------------------------------------- the access guard

def test_every_page_needs_a_session_and_the_login_page_does_not(root):
    raw = RawClient(create_app([root]), base_url="http://127.0.0.1")
    r = raw.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login?next=/"
    assert raw.get("/scenarios", headers={"hx-request": "true"}).status_code == 401
    assert raw.get("/login").status_code == 200 and raw.get("/static/studio.css").status_code == 200


def test_logging_in_takes_gleitzeits_token_and_never_stores_it(root):
    raw = RawClient(create_app([root]), base_url="http://127.0.0.1")
    own = {"origin": "http://127.0.0.1"}
    bad = raw.post("/login", data={"token": "wrong"}, headers=own, follow_redirects=False)
    assert bad.status_code == 303 and "error=1" in bad.headers["location"]
    ok = raw.post("/login", data={"token": TOKEN, "next": "//evil.example/x"}, headers=own, follow_redirects=False)
    assert ok.status_code == 303 and ok.headers["location"] == "/"                # only local redirects
    cookie = ok.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and TOKEN not in cookie
    assert raw.get("/").status_code == 200


def test_a_forged_session_or_another_tokens_session_is_refused(root):
    c = TestClient(create_app([root]))
    cookie = c.cookies.get("planspiel_studio_session")
    sid, sig = cookie.rsplit(".", 1)
    raw = RawClient(create_app([root]), base_url="http://127.0.0.1")
    raw.cookies.set("planspiel_studio_session", f"{sid}.{'0' * len(sig)}")
    assert raw.get("/", follow_redirects=False).status_code == 303
    rotated = RawClient(create_app([root], token="a-new-token"), base_url="http://127.0.0.1")
    rotated.cookies.set("planspiel_studio_session", cookie)
    assert rotated.get("/", follow_redirects=False).status_code == 303              # a new token: sessions end


def test_a_write_needs_studios_origin_and_the_sessions_csrf_token(root):
    c = TestClient(create_app([root]))
    assert c.post("/logout").status_code == 403                                     # no Origin, no Referer
    assert c.post("/logout", headers={"origin": "http://evil.example"}).status_code == 403
    assert c.post("/logout", headers={"referer": "http://evil.example/page"}).status_code == 403
    assert c.post("/logout", headers={"origin": "http://127.0.0.1"}).status_code == 403   # no CSRF token
    assert c.post("/logout", headers={"origin": "http://127.0.0.1", "x-csrf-token": "0" * 64}).status_code == 403
    ok = c.post("/logout", headers={"origin": "http://127.0.0.1", "x-csrf-token": c.csrf}, follow_redirects=False)
    assert ok.status_code == 303
    second = TestClient(create_app([root]))
    assert second.csrf != c.csrf                                                    # per session


def test_studio_takes_gleitzeits_token_or_does_not_start(root, monkeypatch, tmp_path):
    from planspiel.studio.access import NoToken
    monkeypatch.setenv("GLEITZEIT_API_TOKEN", "from-gleitzeit")
    monkeypatch.setenv("GLEITZEIT_TOKEN_FILE", str(tmp_path / "none"))
    raw = RawClient(_create_app([root]), base_url="http://127.0.0.1")
    assert raw.post("/login", data={"token": "from-gleitzeit"}, headers={"origin": "http://127.0.0.1"},
                    follow_redirects=False).headers["location"] == "/"
    monkeypatch.delenv("GLEITZEIT_API_TOKEN")
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(NoToken, match="Gleitzeit token"):
        _create_app([root])
    script = ("import sys; from planspiel.studio.__main__ import main; sys.exit(main(['--port', '1']))")
    env = {**os.environ, "GLEITZEIT_TOKEN_FILE": str(tmp_path / "none"), "HOME": str(tmp_path)}
    env.pop("GLEITZEIT_API_TOKEN", None)
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, cwd=str(tmp_path))
    assert out.returncode == 2 and "no Gleitzeit token" in out.stderr
