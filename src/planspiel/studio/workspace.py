"""Studio's drafts - in its own workspace folder, nowhere else (decisions 0029, 0030).

    <workspace>/drafts/<draft id>/model.json    the canonical spec (when the draft reads as a model)
                                   source.py     the source as last saved (kept even when it does not read)
                                   meta.json     {"revision", "title", "saved", "kind"}
                                   experiment.yaml   the experiment for the model (its text)
    <workspace>/snapshots/<64 hex>/snapshot.json    frozen: what one approval approves (named by its hash)
    <workspace>/approvals/<32 hex>.json             open approvals - one snapshot, kind, plan
    <workspace>/used/<32 hex>.json                  approvals used up by a start (moved there atomically)
    <workspace>/runs/<32 hex>.json                  what a start launched, and how it ended
    <workspace>/launch/<32 hex>/                    the runner's input files of that start

Writes cannot be redirected by a symlink, also not one placed between a check and the write: every
operation goes through directory descriptors opened one component at a time with O_NOFOLLOW from the
workspace root; a file is written to a new temporary name (O_CREAT | O_EXCL | O_NOFOLLOW) in that open
directory and renamed into place within it (os.replace with the same dir_fd) - the path is never
resolved again. Draft ids are generated ([0-9a-f]{20}); a save carries the revision it was based on and
is refused when the draft has moved on (one user, but two tabs) - the read, the compare and the write
under an exclusive flock on the draft's directory descriptor (released when it is closed). Result folders
and installed
examples are never written.
"""
import errno
import fcntl
import json
import os
import secrets
import time
from contextlib import contextmanager
from typing import Callable, Dict, Iterator, List, Optional, Tuple

_DIR = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | os.O_NOFOLLOW
_ID_CHARS = set("0123456789abcdef")
FILES = ("model.json", "source.py", "meta.json", "experiment.yaml")
AREAS = ("drafts", "snapshots", "approvals", "used", "runs", "launch", "executions")


class WorkspaceError(ValueError):
    pass


class Conflict(WorkspaceError):
    """The draft was saved since the revision this save is based on."""


def _valid_id(draft_id: str) -> str:
    if not (isinstance(draft_id, str) and len(draft_id) == 20 and set(draft_id) <= _ID_CHARS):
        raise WorkspaceError("not a draft id")
    return draft_id


class Workspace:
    def __init__(self, root: str, between: Optional[Callable[[str], None]] = None):
        """`root`: the workspace folder (created 0700 if missing; itself not a symlink). `between`: a test
        hook, called with the draft id after its directory is opened and before anything is written."""
        os.makedirs(root, mode=0o700, exist_ok=True)
        if os.path.islink(root):
            raise WorkspaceError(f"the workspace {root} is a symlink")
        self.root = os.path.abspath(root)
        self._between = between
        with self._dir() as d:
            for area in AREAS:
                try:
                    os.mkdir(area, 0o700, dir_fd=d)
                except FileExistsError:
                    pass

    @contextmanager
    def _dir(self, *parts: str) -> Iterator[int]:
        """A descriptor of <root>/<parts...>, every component opened with O_NOFOLLOW."""
        fds = [os.open(self.root, _DIR)]
        try:
            for p in parts:
                try:
                    fds.append(os.open(p, _DIR, dir_fd=fds[-1]))
                except FileNotFoundError:
                    raise WorkspaceError("no such draft") from None
                except OSError as e:
                    if e.errno in (errno.ELOOP, errno.ENOTDIR, errno.EMLINK):
                        raise WorkspaceError(f"{'/'.join(parts)}: not a plain folder (a symlink?)") from None
                    raise
            yield fds[-1]
        finally:
            for fd in reversed(fds):
                os.close(fd)

    @contextmanager
    def _sub(self, d: int, name: str) -> Iterator[int]:
        """A descriptor of the folder `name` inside the folder of descriptor `d` (O_NOFOLLOW) - opened
        through the descriptor already held, never by a path from the root again."""
        try:
            fd = os.open(name, _DIR, dir_fd=d)
        except OSError as e:
            if e.errno in (errno.ELOOP, errno.ENOTDIR, errno.EMLINK):
                raise WorkspaceError(f"{name}: not a plain folder (a symlink?)") from None
            raise
        try:
            yield fd
        finally:
            os.close(fd)

    def _read(self, d: int, name: str) -> Optional[str]:
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=d)
        except FileNotFoundError:
            return None
        except OSError as e:
            if e.errno == errno.ELOOP:
                raise WorkspaceError(f"{name}: a symlink") from None
            raise
        with os.fdopen(fd, "r", encoding="utf-8") as f:
            return f.read()

    def _write(self, d: int, name: str, text: str) -> None:
        tmp = f".{name}.{secrets.token_hex(6)}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=d)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, name, src_dir_fd=d, dst_dir_fd=d)
        except BaseException:
            try:
                os.unlink(tmp, dir_fd=d)
            except OSError:
                pass
            raise

    # ------------------------------------------------------------ drafts

    def create(self, source: str, title: str, kind: str = "scenario", model: Optional[Dict] = None) -> str:
        draft_id = secrets.token_hex(10)
        with self._dir("drafts") as d:
            os.mkdir(draft_id, 0o700, dir_fd=d)
        self.save(draft_id, source, title, based_on=None, model=model, kind=kind)
        return draft_id

    # A draft's revisions (F4, 0.5.4): each revision is a folder of its own, revisions/<n>/ - source.py,
    # experiment.yaml, model.json (when the source reads as a model), meta.json - written in full under a
    # temporary name, synced to disk with its folder, renamed to <n>, and only then published by replacing
    # the one pointer file `current` (written, synced, renamed, the folder synced). A reader resolves the
    # pointer once and reads everything from that revision's folder, which never changes after it is
    # published - so a revision number names exactly one coherent set of inputs, also after an interrupted
    # save: the pointer names the old revision or the new one, never a mix. A revision left unpublished by an
    # interruption is set aside by the next save. A draft from before 0.5.4 (its files directly in its folder,
    # no pointer) is read as it is, and migrated by its next save.

    def _fault(self, point: str) -> None:
        """Tests: an interruption at a persistence boundary (see save)."""

    @staticmethod
    def _sync(d: int) -> None:
        os.fsync(d)

    def _current(self, d: int) -> Optional[int]:
        text = self._read(d, "current")
        return int(text) if text is not None else None

    def save(self, draft_id: str, source: str, title: str, based_on: Optional[int], model: Optional[Dict] = None,
             kind: Optional[str] = None, experiment: Optional[str] = None) -> int:
        """Write a draft as a new revision; returns its number. `based_on`: the revision the edit started from
        - a draft saved since is a Conflict (None only for the first save). `model`: the canonical spec when
        the source reads as one, else None (the revision then has none). `experiment`: None keeps the
        previous revision's experiment."""
        _valid_id(draft_id)
        with self._dir("drafts", draft_id) as d:
            # read - compare - write under an exclusive lock on the draft's directory descriptor: two
            # near-simultaneous saves (two tabs) cannot both pass the revision check
            fcntl.flock(d, fcntl.LOCK_EX)
            if self._between:
                self._between(draft_id)
            previous = self._read_revision(d)
            meta = previous["meta"] if previous else None
            current = meta["revision"] if meta else 0
            if meta is not None and based_on != current:
                raise Conflict(f"draft {draft_id} is at revision {current}, this edit started from {based_on}")
            revision = current + 1
            if experiment is None and previous:
                experiment = previous["experiment"]
            files = {"source.py": source, "meta.json": json.dumps({
                "revision": revision, "title": title, "kind": kind or (meta or {}).get("kind", "scenario"),
                "saved": time.strftime("%Y-%m-%d %H:%M:%S")})}
            if experiment is not None:
                files["experiment.yaml"] = experiment
            if model is not None:
                files["model.json"] = json.dumps(model, indent=1, sort_keys=True)
            try:
                os.mkdir("revisions", 0o700, dir_fd=d)
            except FileExistsError:
                pass
            with self._sub(d, "revisions") as r:
                if str(revision) in os.listdir(r):              # left unpublished by an interrupted save
                    os.rename(str(revision), f".abandoned-{revision}-{secrets.token_hex(4)}", src_dir_fd=r,
                              dst_dir_fd=r)
                tmp = f".new-{revision}-{secrets.token_hex(4)}"
                os.mkdir(tmp, 0o700, dir_fd=r)
                with self._sub(r, tmp) as t:
                    for name in ("source.py", "experiment.yaml", "model.json", "meta.json"):
                        if name in files:
                            self._write(t, name, files[name])
                            self._fault(f"file:{name}")
                    self._sync(t)
                os.rename(tmp, str(revision), src_dir_fd=r, dst_dir_fd=r)
                self._sync(r)
                self._fault("revision-renamed")
            self._write(d, "current", str(revision))                    # the one atomic step that publishes it
            self._sync(d)
            self._fault("published")
        return revision

    def _read_revision(self, d: int) -> Optional[Dict]:
        """The published revision of the draft at descriptor `d`: {meta, source, experiment, model} - all from
        one revision folder (the pointer resolved once), or from the pre-0.5.4 layout when there is no pointer."""
        current = self._current(d)
        if current is None:
            meta = self._read(d, "meta.json")                           # a draft from before 0.5.4
            if meta is None:
                return None
            r = d
            files = {n: self._read(r, n) for n in ("source.py", "experiment.yaml", "model.json")}
            return {"meta": json.loads(meta), "source": files["source.py"] or "",
                    "experiment": files["experiment.yaml"],
                    "model": json.loads(files["model.json"]) if files["model.json"] else None, "layout": "flat"}
        with self._sub(d, "revisions") as fd, self._sub(fd, str(current)) as rd:
            meta = json.loads(self._read(rd, "meta.json"))
            model = self._read(rd, "model.json")
            return {"meta": meta, "source": self._read(rd, "source.py") or "",
                    "experiment": self._read(rd, "experiment.yaml"),
                    "model": json.loads(model) if model else None, "layout": "revisions"}

    def read(self, draft_id: str) -> Dict:
        _valid_id(draft_id)
        with self._dir("drafts", draft_id) as d:
            got = self._read_revision(d)
            if got is None:
                raise WorkspaceError("no such draft")
            return {"id": draft_id, **got["meta"], "source": got["source"], "model": got["model"],
                    "experiment": got["experiment"]}

    def list(self) -> List[Dict]:
        out = []
        with self._dir("drafts") as d:
            names = sorted(n for n in os.listdir(d) if len(n) == 20 and set(n) <= _ID_CHARS)
        for n in names:
            try:
                r = self.read(n)
                out.append({k: r[k] for k in ("id", "title", "kind", "revision", "saved")})
            except (WorkspaceError, ValueError, OSError):
                out.append({"id": n, "title": "(unreadable)", "kind": "?", "revision": None, "saved": None})
        return out


    # ------------------------------------------------------------ snapshots, approvals, runs

    def freeze(self, content: Dict) -> Tuple[str, bool]:
        """Store a snapshot; (its hash, whether it is new). Written in a fresh folder and renamed into
        place in one step - a snapshot folder exists only complete; the same content again (a second
        click, a second tab) finds the existing snapshot."""
        from planspiel import core
        h = core.digest(content)
        name = h.split(":", 1)[1]
        tmp = f".tmp-{secrets.token_hex(8)}"
        with self._dir("snapshots") as d:
            os.mkdir(tmp, 0o700, dir_fd=d)
            with self._dir("snapshots", tmp) as t:
                self._write(t, "snapshot.json", json.dumps(content, indent=1, sort_keys=True))
            try:
                os.rename(tmp, name, src_dir_fd=d, dst_dir_fd=d)
                return h, True
            except OSError as e:
                if e.errno not in (errno.EEXIST, errno.ENOTEMPTY):
                    raise
                with self._dir("snapshots", tmp) as t:
                    os.unlink("snapshot.json", dir_fd=t)
                os.rmdir(tmp, dir_fd=d)
        self.snapshot(h)                                       # the existing one must be intact
        return h, False

    def snapshot(self, h: str) -> Dict:
        """A snapshot's content - refused unless it still has its hash."""
        from planspiel import core
        name = _valid_hash(h)
        try:
            with self._dir("snapshots", name) as d:
                text = self._read(d, "snapshot.json")
        except WorkspaceError:
            text = None
        if text is None:
            raise WorkspaceError("no such snapshot")
        content = json.loads(text)
        if core.digest(content) != h:
            raise WorkspaceError(f"snapshot {h[:19]}...: its content no longer has its hash - changed after freezing")
        return content

    def snapshot_folder(self, h: str) -> str:
        return os.path.join(self.root, "snapshots", _valid_hash(h))

    def approve(self, snapshot_hash: str, kind: str, plan: Dict) -> str:
        """An approval of exactly one snapshot (by hash), kind and plan - usable once."""
        from planspiel import core
        if kind not in ("run", "preview"):
            raise WorkspaceError("an approval is for a run or a preview")
        self.snapshot(snapshot_hash)
        approval_id = secrets.token_hex(16)
        with self._dir("approvals") as d:
            self._write(d, f"{approval_id}.json", json.dumps(
                {"id": approval_id, "snapshot": snapshot_hash, "kind": kind, "plan": plan,
                 "plan_digest": core.digest(plan), "approved": time.strftime("%Y-%m-%d %H:%M:%S")}))
        return approval_id

    def approval(self, approval_id: str) -> Dict:
        name = f"{_valid_approval(approval_id)}.json"
        for area in ("approvals", "used"):
            with self._dir(area) as d:
                text = self._read(d, name)
            if text is not None:
                return {**json.loads(text), "used": area == "used"}
        raise WorkspaceError("no such approval")

    def consume(self, approval_id: str) -> Dict:
        """Use an approval up - atomically (a rename into used/): of two starts with the same approval,
        one gets it, the other a WorkspaceError."""
        name = f"{_valid_approval(approval_id)}.json"
        with self._dir("approvals") as a, self._dir("used") as u:
            try:
                os.rename(name, name, src_dir_fd=a, dst_dir_fd=u)
            except FileNotFoundError:
                raise WorkspaceError("this approval is used up or unknown - approve again to start") from None
        with self._dir("used") as d:
            return json.loads(self._read(d, name))

    def new_execution(self, execution_id: str, files: Dict[str, str]) -> str:
        """A new folder for one Start (F7: its own id - uuid4 - never a time stamp): its input files, and
        later its launch.json, status.json and submissions.jsonl. Its path. An id that exists is an error."""
        name = _valid_approval(execution_id)
        with self._dir("executions") as d:
            os.mkdir(name, 0o700, dir_fd=d)
        with self._dir("executions", name) as d:
            for file, text in files.items():
                self._write(d, file, text)
        return os.path.join(self.root, "executions", name)

    def add_to_execution(self, execution_id: str, files: Dict[str, str]) -> None:
        name = _valid_approval(execution_id)
        with self._dir("executions", name) as d:
            for file, text in files.items():
                self._write(d, file, text)

    def executions(self) -> List[Dict]:
        """Every execution's status (lifecycle.py), newest first."""
        from . import lifecycle
        with self._dir("executions") as d:
            names = [n for n in os.listdir(d) if len(n) == 32 and set(n) <= _ID_CHARS]
        out = [{**lifecycle.read(os.path.join(self.root, "executions", n)), "execution_id": n} for n in names]
        return sorted(out, key=lambda r: r.get("launched_at") or 0, reverse=True)

    def record_run(self, approval_id: str, record: Dict) -> None:
        """(Runs recorded before 0.5.4's executions - read for the Runs page, no longer written.)"""
        name = f"{_valid_approval(approval_id)}.json"
        with self._dir("runs") as d:
            fcntl.flock(d, fcntl.LOCK_EX)
            old = json.loads(self._read(d, name) or "{}")
            self._write(d, name, json.dumps({**old, **record}, sort_keys=True))

    def runs(self) -> List[Dict]:
        with self._dir("runs") as d:
            names = [n for n in os.listdir(d) if n.endswith(".json") and len(n) == 37]
            out = [json.loads(self._read(d, n)) for n in names]
        return sorted(out, key=lambda r: r.get("started", ""), reverse=True)


def _valid_hash(h: str) -> str:
    if not (isinstance(h, str) and h.startswith("sha256:") and len(h) == 71 and set(h[7:]) <= _ID_CHARS):
        raise WorkspaceError("not a snapshot hash")
    return h[7:]


def _valid_approval(approval_id: str) -> str:
    if not (isinstance(approval_id, str) and len(approval_id) == 32 and set(approval_id) <= _ID_CHARS):
        raise WorkspaceError("not an approval id")
    return approval_id


def default_workspace() -> str:
    return os.path.join(os.path.expanduser("~"), ".planspiel", "studio")
