"""The original 0.5.2 fixture as a compatibility case (X2, F9 - 0.5.4).

tests/data/studio/ci-dataset-052 stays unchanged: an experiment recorded by Planspiel 0.5.2, under horizon
contract 1. It must still be read; its recorded identities must be preserved; it must be labelled with the
legacy horizon semantics; replay under contract 2 must be refused; and no newly computed statistic may be
presented as a historical verified result."""
import hashlib
import json
import os
import shutil

import pytest

import sys  # noqa: E402

pytest.importorskip("fastapi")
sys.path.insert(0, os.path.dirname(__file__))
from test_studio import TestClient, create_app  # noqa: E402 - logged in, a workspace of its own

from planspiel import core, scenarios  # noqa: E402

HERE = os.path.dirname(__file__)
LEGACY = os.path.join(HERE, "data", "studio", "ci-dataset-052")


def _tree_digest(root):
    h = hashlib.sha256()
    for d, _, files in sorted(os.walk(root)):
        for f in sorted(files):
            p = os.path.join(d, f)
            h.update(os.path.relpath(p, root).encode())
            with open(p, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()


def _recorded_engine():
    with open(os.path.join(LEGACY, "checks.json")) as f:
        return json.load(f)["engine"]


def _as_recorded(line):
    """The world as 0.5.2 recorded it: its steps carry 0.5.2's engine identity (no horizon_contract)."""
    engine = scenarios.load("causal_reference")
    start = engine.initial_state(seed=line["config"]["seed"], patients=line["config"].get("patients", 10))
    base = line["agent"].split(">")[0].split("!")[0]
    _, records = core.run(start, scenarios.policies(engine)[base], engine)
    recorded = _recorded_engine()
    return {"state": "verified",
            "sources": {"workflow-x": {"state": "verified", "reason": None, "evidence": "verified", "depth": "shallow"}},
            "world": {"start": start, "steps": [("workflow-x", {**r, "engine": recorded}) for r in records]}}


@pytest.fixture
def legacy(tmp_path):
    shutil.copytree(LEGACY, tmp_path / "out" / "ci-dataset-052")
    root = str(tmp_path / "out")
    return TestClient(create_app([root], world_loader=_as_recorded)), root


def _key(c):
    import re
    return re.search(r'href="/experiments/([0-9a-f]+)"', c.get("/").text).group(1)


def test_the_fixture_itself_is_unchanged_and_has_no_horizon_contract():
    engine = _recorded_engine()
    assert engine["version"] == "0.5.2" and "horizon_contract" not in engine          # recorded under contract 1
    assert os.path.isfile(os.path.join(LEGACY, "runs.jsonl"))


def test_it_is_still_read_and_labelled_legacy(legacy):
    c, root = legacy
    before = _tree_digest(root)
    listing = c.get("/").text
    assert "ci-dataset" in listing and "legacy horizon semantics" in listing
    key = _key(c)
    overview = c.get(f"/experiments/{key}?tab=overview").text
    assert "legacy - contract 1" in overview
    results = c.get(f"/experiments/{key}?tab=results").text
    assert "data-legacy-horizon" in results and "shown as recorded - not\nrecomputed" in results
    assert _tree_digest(root) == before                                                # nothing written


def test_its_recorded_identities_are_shown_as_recorded(legacy):
    c, _ = legacy
    key = _key(c)
    definition = c.get(f"/experiments/{key}?tab=definition").text
    engine = _recorded_engine()
    assert engine["source_digest"] in definition                    # the recorded identity, not this one's
    assert "horizon_contract" not in definition


def test_replay_under_contract_2_is_refused(legacy):
    c, _ = legacy
    key = _key(c)
    with open(os.path.join(LEGACY, "runs.jsonl")) as f:
        first = json.loads(f.readline())["id"]
    page = c.get(f"/experiments/{key}/details/{first}").text
    assert "legacy" in page and "horizon semantics (contract 1" in page
    assert "Hidden truth at the end" not in page and "what the deciders saw" not in page


def test_the_saved_results_are_rendered_not_recomputed(legacy, monkeypatch):
    """No statistic is computed for the legacy results: with the analysis code made to fail, every tab
    renders the same - what is shown is the saved checks.json, labelled legacy."""
    c, _ = legacy
    key = _key(c)
    pages = {t: c.get(f"/experiments/{key}?tab={t}").text for t in ("overview", "results", "checks")}
    from planspiel import analysis, stats

    def refuse(*a, **k):
        raise AssertionError("Studio computed a statistic")
    for module, names in ((stats, ("paired", "compare", "compare_axis", "estimate", "bootstrap_distribution")),
                          (analysis, ("analyse", "outcomes"))):
        for name in names:
            monkeypatch.setattr(module, name, refuse)
    again = {t: c.get(f"/experiments/{key}?tab={t}").text for t in ("overview", "results", "checks")}
    assert again == pages
    assert "data-legacy-horizon" in pages["results"]
    with open(os.path.join(LEGACY, "checks.json")) as f:
        assert "missingness" not in f.read()                       # nothing of 0.5.4's analysis written into it
