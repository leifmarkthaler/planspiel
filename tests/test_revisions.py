"""Coherent draft revisions (F4, 0.5.4): a revision number names exactly one coherent set of inputs - source,
experiment, canonical model, metadata - also after an interrupted save; readers and Snapshot use one
revision throughout; existing drafts stay readable and are migrated; the saved model corresponds to the
saved source before it is frozen.

The interruption is injected at every file write of a save (Workspace._write - the interface 5df5f00 had
too) and, for 0.5.4's revision folders, at its publication steps. On 5df5f00 a save wrote its four files one
by one in place, so an interruption left a mix: the new source with the old metadata."""
import json
import os
import sys
import threading

import pytest

from planspiel.studio.workspace import Conflict, Workspace

FIELDS = ("source", "experiment", "title", "revision")


def coherent(d):
    """The test's own encoding: source S<n>, experiment E<n>, title T<n> at revision n."""
    n = str(d["revision"])
    return d["source"] == "S" + n and d["experiment"] == "E" + n and d["title"] == "T" + n


def make(tmp_path):
    ws = Workspace(str(tmp_path / "ws"))
    i = ws.create("S1", "T1")
    ws.save(i, "S1", "T1", based_on=1)            # revision 2 with an experiment ...
    ws.save(i, "S3", "T3", based_on=2, experiment="E3")
    return ws, i


class Interrupted(Exception):
    pass


@pytest.mark.parametrize("k", [1, 2, 3])          # the writes of a save that both versions make
def test_an_interrupted_save_leaves_the_old_or_the_new_revision_never_a_mix(tmp_path, monkeypatch, k):
    ws, i = make(tmp_path)
    assert coherent(ws.read(i)) and ws.read(i)["revision"] == 3
    write = Workspace._write
    count = [0]

    def failing(self, d, name, text):
        count[0] += 1
        if count[0] == k:
            raise Interrupted(f"interrupted at write {k} ({name})")
        return write(self, d, name, text)
    monkeypatch.setattr(Workspace, "_write", failing)
    with pytest.raises(Interrupted):
        ws.save(i, "S4", "T4", based_on=3, experiment="E4")
    monkeypatch.setattr(Workspace, "_write", write)
    got = Workspace(ws.root).read(i)
    assert coherent(got) and got["revision"] in (3, 4), {f: got[f] for f in FIELDS}
    assert Workspace(ws.root).save(i, "S%d" % (got["revision"] + 1), "T%d" % (got["revision"] + 1),
                                   based_on=got["revision"], experiment="E%d" % (got["revision"] + 1))


@pytest.mark.parametrize("point", ["file:source.py", "file:experiment.yaml", "file:meta.json",
                                   "revision-renamed", "published"])
def test_every_publication_step(tmp_path, point):
    ws, i = make(tmp_path)

    class Stops(Workspace):
        def _fault(self, at):
            if at == point:
                raise Interrupted(at)
    with pytest.raises(Interrupted):
        Stops(ws.root).save(i, "S4", "T4", based_on=3, experiment="E4")
    got = Workspace(ws.root).read(i)
    assert coherent(got) and got["revision"] == (4 if point == "published" else 3)
    after = Workspace(ws.root)                     # the next save sets an unpublished revision aside
    assert after.save(i, "S%d" % (got["revision"] + 1), "T%d" % (got["revision"] + 1), based_on=got["revision"],
                      experiment="E%d" % (got["revision"] + 1)) == got["revision"] + 1
    assert coherent(after.read(i))


def test_a_reader_during_saves_always_sees_one_revision(tmp_path):
    ws, i = make(tmp_path)
    seen, stop = [], threading.Event()

    def read():
        r = Workspace(ws.root)
        while not stop.is_set():
            d = r.read(i)
            seen.append({f: d[f] for f in FIELDS})
    t = threading.Thread(target=read)
    t.start()
    for n in range(4, 40):
        ws.save(i, f"S{n}", f"T{n}", based_on=n - 1, experiment=f"E{n}")
    stop.set()
    t.join()
    mixed = [x for x in seen if not coherent(x)]
    assert len(seen) > 10 and not mixed, mixed[:3]


def test_a_metadata_only_edit_is_a_new_revision_with_the_same_inputs(tmp_path):
    ws = Workspace(str(tmp_path / "ws"))
    i = ws.create("M = 1", "first", model={"name": "m"})
    ws.save(i, "M = 1", "first", based_on=1, model={"name": "m"}, experiment="seeds: [0]")
    assert ws.save(i, "M = 1", "renamed", based_on=2, model={"name": "m"}) == 3
    d = ws.read(i)
    assert d["title"] == "renamed" and d["source"] == "M = 1" and d["model"] == {"name": "m"}
    assert d["experiment"] == "seeds: [0]"                              # carried, not lost


def test_invalid_source_has_no_model_and_a_stale_save_is_a_conflict(tmp_path):
    ws = Workspace(str(tmp_path / "ws"))
    i = ws.create("M = 1", "t", model={"name": "m"})
    ws.save(i, "half (", "t", based_on=1)
    assert ws.read(i)["model"] is None
    with pytest.raises(Conflict):
        ws.save(i, "x", "t", based_on=1)


def test_a_draft_from_before_the_revision_folders_is_read_and_migrated(tmp_path):
    ws = Workspace(str(tmp_path / "ws"))
    i = ws.create("placeholder", "t")
    draft = tmp_path / "ws" / "drafts" / i
    import shutil
    for p in list(draft.iterdir()):                                     # the pre-0.5.4 layout: files in place
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    (draft / "meta.json").write_text(json.dumps({"revision": 7, "title": "old", "kind": "scenario", "saved": "x"}))
    (draft / "source.py").write_text("old source")
    (draft / "experiment.yaml").write_text("old experiment")
    (draft / "model.json").write_text(json.dumps({"name": "old"}))
    d = ws.read(i)
    assert (d["revision"], d["source"], d["experiment"], d["model"]) == (7, "old source", "old experiment",
                                                                         {"name": "old"})
    assert ws.save(i, "new source", "new", based_on=7) == 8             # migrated by its next save
    d = ws.read(i)
    assert (d["revision"], d["source"], d["experiment"]) == (8, "new source", "old experiment")
    assert (draft / "revisions" / "8").is_dir() and (draft / "current").read_text() == "8"


def test_the_saved_model_must_correspond_to_the_saved_source_before_freezing(tmp_path, monkeypatch):
    sys.path.insert(0, os.path.dirname(__file__))
    from test_studio_execution import studio as _studio  # noqa: F401 - the fixture's pieces
    from test_studio import TestClient, create_app
    from planspiel.studio.authoring import BLANK
    results = tmp_path / "results"
    results.mkdir()
    monkeypatch.setenv("GLEITZEIT_API_URL", "http://127.0.0.1:9")
    c = TestClient(create_app([str(results)], workspace=str(tmp_path / "ws2")))
    c.headers.update({"origin": "http://127.0.0.1", "x-csrf-token": c.csrf})
    draft = c.post("/drafts", data={"start": "blank"}, follow_redirects=False).headers["location"].rsplit("/", 1)[1]
    ws = Workspace(str(tmp_path / "ws2"))
    d = ws.read(draft)
    wrong = {**d["model"], "params": {**d["model"]["params"], "p_risk": 0.99}}          # not what the source says
    ws.save(draft, BLANK, d["title"], based_on=d["revision"], model=wrong, experiment="name: x\nseeds: [0]\n")
    r = c.post(f"/drafts/{draft}/snapshot", data={"revision": str(d["revision"] + 1)})
    assert "HX-Redirect" not in r.headers and "does not correspond to the saved source" in r.text
