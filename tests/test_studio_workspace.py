"""Studio's drafts workspace: writes stay inside it - also against a symlink placed between the check
and the write (the auditor's spot-check of 9c90fe5)."""
import json
import os

import pytest

from planspiel.studio.workspace import Conflict, Workspace, WorkspaceError


def _outside(tmp_path):
    out = tmp_path / "outside"
    out.mkdir()
    (out / "keep.txt").write_text("untouched")
    return out


def _snapshot(folder):
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir())}


def test_drafts_are_created_read_saved_and_listed(tmp_path):
    ws = Workspace(str(tmp_path / "ws"))
    i = ws.create("M = 1", "first", model={"name": "m"})
    d = ws.read(i)
    assert d["revision"] == 1 and d["source"] == "M = 1" and d["model"] == {"name": "m"} and d["kind"] == "scenario"
    assert ws.save(i, "M = 2", "first", based_on=1) == 2
    assert ws.read(i)["model"] is None                                   # a source that no longer reads: no stale model
    assert [x["id"] for x in ws.list()] == [i]
    mode = os.stat(tmp_path / "ws" / "drafts" / i / "revisions" / "2" / "source.py").st_mode & 0o777
    assert mode == 0o600


def test_a_save_from_an_old_revision_is_a_conflict(tmp_path):
    ws = Workspace(str(tmp_path / "ws"))
    i = ws.create("a", "t")
    ws.save(i, "b", "t", based_on=1)
    with pytest.raises(Conflict, match="revision 2"):
        ws.save(i, "c", "t", based_on=1)                                  # the other tab
    assert ws.read(i)["source"] == "b"


@pytest.mark.parametrize("bad", ["../../etc", "a" * 20 + "/x", "ABCDEFABCDEFABCDEFAB", "", "0" * 19])
def test_only_generated_ids_are_accepted(tmp_path, bad):
    ws = Workspace(str(tmp_path / "ws"))
    with pytest.raises(WorkspaceError, match="not a draft id"):
        ws.read(bad)


def test_a_symlinked_draft_folder_is_refused(tmp_path):
    out = _outside(tmp_path)
    ws = Workspace(str(tmp_path / "ws"))
    i = ws.create("a", "t")
    target = tmp_path / "ws" / "drafts" / i
    import shutil
    shutil.rmtree(target)
    target.symlink_to(out)
    with pytest.raises(WorkspaceError, match="symlink"):
        ws.save(i, "evil", "t", based_on=1)
    with pytest.raises(WorkspaceError, match="symlink"):
        ws.read(i)
    assert _snapshot(out) == {"keep.txt": b"untouched"}


def test_a_symlink_placed_between_the_check_and_the_write_does_not_redirect_it(tmp_path):
    """The race: the draft folder is replaced by a symlink to another folder after it was opened and
    before anything is written. The write goes through the open descriptor - into the original folder."""
    out = _outside(tmp_path)
    drafts = tmp_path / "ws" / "drafts"
    swapped = []

    def swap(draft_id):
        if swapped:
            return
        (drafts / draft_id).rename(drafts / "moved-away")
        (drafts / draft_id).symlink_to(out)
        swapped.append(draft_id)

    ws = Workspace(str(tmp_path / "ws"))
    i = ws.create("a", "t")
    racing = Workspace(str(tmp_path / "ws"), between=swap)
    racing.save(i, "after the swap", "t", based_on=1)
    assert swapped == [i]
    assert _snapshot(out) == {"keep.txt": b"untouched"}                   # nothing written through the symlink
    assert (drafts / "moved-away" / "revisions" / "2" / "source.py").read_text() == "after the swap"
    with pytest.raises(WorkspaceError, match="symlink"):
        ws.read(i)                                                         # and the symlink is refused from now on


def test_a_symlinked_file_inside_a_draft_is_not_followed(tmp_path):
    out = _outside(tmp_path)
    ws = Workspace(str(tmp_path / "ws"))
    i = ws.create("a", "t")
    draft = tmp_path / "ws" / "drafts" / i
    source = draft / "revisions" / "1" / "source.py"                      # the published revision's file
    source.unlink()
    source.symlink_to(out / "keep.txt")
    with pytest.raises(WorkspaceError, match="symlink"):
        ws.read(i)                                                         # not followed
    with pytest.raises(WorkspaceError, match="symlink"):
        ws.save(i, "replaced", "t", based_on=1)                           # a save reads it too: refused
    source.unlink()
    source.write_text("a")
    assert ws.save(i, "replaced", "t", based_on=1) == 2                   # a new revision folder
    assert (out / "keep.txt").read_text() == "untouched" and ws.read(i)["source"] == "replaced"
    pointer = draft / "current"                                            # the pointer itself as a symlink
    pointer.unlink()
    pointer.symlink_to(out / "keep.txt")
    with pytest.raises(WorkspaceError, match="symlink"):
        ws.read(i)
    pointer.unlink()
    pointer.write_text("2")
    revisions = draft / "revisions"                                        # the revisions folder as a symlink
    revisions.rename(draft / "moved")
    revisions.symlink_to(out)
    with pytest.raises(WorkspaceError, match="symlink"):
        ws.read(i)
    assert _snapshot(out) == {"keep.txt": b"untouched"}


def test_a_symlinked_workspace_or_drafts_folder_is_refused(tmp_path):
    out = _outside(tmp_path)
    (tmp_path / "ws-link").symlink_to(out)
    with pytest.raises(WorkspaceError, match="symlink"):
        Workspace(str(tmp_path / "ws-link"))
    ws_dir = tmp_path / "ws2"
    ws_dir.mkdir()
    (ws_dir / "drafts").symlink_to(out)
    with pytest.raises(WorkspaceError, match="symlink"):
        Workspace(str(ws_dir)).create("a", "t")
    assert _snapshot(out) == {"keep.txt": b"untouched"}


def test_two_saves_at_the_same_time_cannot_both_pass_the_revision_check(tmp_path, monkeypatch):
    """Two tabs saving from the same revision at once (the auditor's point on 81b7690): the second
    waits for the first's lock, then sees revision 2 and is a conflict - never two revisions 2."""
    import threading
    import time
    ws = Workspace(str(tmp_path / "ws"))
    i = ws.create("a", "t")
    gate = threading.Barrier(2)
    # the same window as the control below: between reading the revision and writing
    write = Workspace._write

    def late_write(self, d, name, text):
        time.sleep(0.3)
        return write(self, d, name, text)
    monkeypatch.setattr(Workspace, "_write", late_write)
    racer = Workspace(str(tmp_path / "ws"))
    results = []

    def save(text):
        gate.wait()
        try:
            results.append(("saved", racer.save(i, text, "t", based_on=1)))
        except Conflict as exc:
            results.append(("conflict", str(exc)))
    threads = [threading.Thread(target=save, args=(t,)) for t in ("tab one", "tab two")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(r[0] for r in results) == ["conflict", "saved"], results
    assert [r[1] for r in results if r[0] == "saved"] == [2]
    assert ws.read(i)["revision"] == 2 and ws.read(i)["source"] in ("tab one", "tab two")


def test_without_the_lock_the_race_is_real(tmp_path, monkeypatch):
    """The control: with flock made a no-op, the same race lets both saves pass."""
    import fcntl
    import threading
    import time
    monkeypatch.setattr(fcntl, "flock", lambda fd, op: None)
    ws = Workspace(str(tmp_path / "ws"))
    i = ws.create("a", "t")
    gate = threading.Barrier(2)
    # the window between reading the revision and writing: both saves read revision 1 before either writes
    write = Workspace._write

    def late_write(self, d, name, text):
        time.sleep(0.3)
        return write(self, d, name, text)
    monkeypatch.setattr(Workspace, "_write", late_write)
    racer = Workspace(str(tmp_path / "ws"))
    outcomes = []

    def save(text):
        gate.wait()
        try:
            outcomes.append(("saved", racer.save(i, text, "t", based_on=1)))
        except Conflict:
            outcomes.append(("conflict", None))
        except Exception as exc:                  # noqa: BLE001 - two saves built revision 2 at once
            outcomes.append(("error", type(exc).__name__))
    threads = [threading.Thread(target=save, args=(t,)) for t in ("one", "two")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    # both passed the revision check: never the locked result (one saved, one conflict)
    assert sorted(o[0] for o in outcomes) != ["conflict", "saved"], outcomes
