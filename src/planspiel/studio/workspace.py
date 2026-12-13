"""Studio's drafts - in its own workspace folder, nowhere else (decisions 0029, 0030).

    <workspace>/drafts/<draft id>/model.json    the canonical spec (when the draft reads as a model)
                                   source.py     the source as last saved (kept even when it does not read)
                                   meta.json     {"revision", "title", "saved", "kind"}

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
from typing import Callable, Dict, Iterator, List, Optional

_DIR = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | os.O_NOFOLLOW
_ID_CHARS = set("0123456789abcdef")
FILES = ("model.json", "source.py", "meta.json")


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
            try:
                os.mkdir("drafts", 0o700, dir_fd=d)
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

    def save(self, draft_id: str, source: str, title: str, based_on: Optional[int], model: Optional[Dict] = None,
             kind: Optional[str] = None) -> int:
        """Write a draft; returns its new revision. `based_on`: the revision the edit started from - a
        draft saved since is a Conflict (None only for the first save). `model`: the canonical spec when
        the source reads as one, else None (model.json is then removed - it would be stale)."""
        _valid_id(draft_id)
        with self._dir("drafts", draft_id) as d:
            # read - compare - write under an exclusive lock on the draft's directory descriptor: two
            # near-simultaneous saves (two tabs) cannot both pass the revision check
            fcntl.flock(d, fcntl.LOCK_EX)
            if self._between:
                self._between(draft_id)
            meta = json.loads(self._read(d, "meta.json") or "null")
            current = meta["revision"] if meta else 0
            if meta is not None and based_on != current:
                raise Conflict(f"draft {draft_id} is at revision {current}, this edit started from {based_on}")
            revision = current + 1
            self._write(d, "source.py", source)
            if model is not None:
                self._write(d, "model.json", json.dumps(model, indent=1, sort_keys=True))
            else:
                try:
                    os.unlink("model.json", dir_fd=d)
                except FileNotFoundError:
                    pass
            self._write(d, "meta.json", json.dumps({"revision": revision, "title": title,
                                                    "kind": kind or (meta or {}).get("kind", "scenario"),
                                                    "saved": time.strftime("%Y-%m-%d %H:%M:%S")}))
        return revision

    def read(self, draft_id: str) -> Dict:
        _valid_id(draft_id)
        with self._dir("drafts", draft_id) as d:
            meta = self._read(d, "meta.json")
            if meta is None:
                raise WorkspaceError("no such draft")
            model = self._read(d, "model.json")
            return {"id": draft_id, **json.loads(meta), "source": self._read(d, "source.py") or "",
                    "model": json.loads(model) if model else None}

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


def default_workspace() -> str:
    return os.path.join(os.path.expanduser("~"), ".planspiel", "studio")
