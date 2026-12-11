"""
Which engine produced a record - from git, not from a hand-kept version number.

    engine_identity() -> {
        "commit":      the engine repository's HEAD (or None outside git),
        "dirty":       uncommitted changes to tracked or untracked source files,
        "diff_hash":   SHA-256 of `git diff HEAD` plus untracked source files -
                       a dirty tree is still identifiable, never just "dirty",
        "source_digest": SHA-256 over Planspiel's package files - source and
                       resources (.py, .json, .yaml, ...; sorted relative paths
                       and their bytes): the code a transition depends on,
                       wherever it came from (a checkout, a wheel, a container
                       without git). What same_engine compares.
        "environment": where it ran - python, platform, dependency versions,
                       and Gleitzeit's own source digest (a changed checkout
                       with an unchanged version shows). Recorded and compared
                       by same_environment; not a condition for replay: the
                       kernel imports nothing from Gleitzeit (a test enforces
                       it), so Gleitzeit's code takes no part in a transition.
                       Python and the platform could in principle (floating
                       point, math libraries) - which is why playback compares
                       every step's state hash: a replay elsewhere is allowed,
                       and verified, never assumed.
        "python":      interpreter version, "platform": OS / machine (also in
                       "environment"; kept for records from before it),
        "gleitzeit":   the Gleitzeit version where it is importable - and, when it
                       runs from a git checkout, its commit and whether that
                       checkout has uncommitted changes (a release number is
                       not bumped until the release),
    }

Computed once per process (a Gleitzeit task is one process per step).
"""

import functools
import hashlib
import os
import platform
import subprocess
from typing import Dict, Optional

ROOT = os.path.dirname(os.path.abspath(__file__))     # inside the package's repository (git -C works from any subfolder)
SOURCE = (".py", ".toml", ".cfg", ".ini", ".json", ".md", ".yaml", ".yml")   # source and resources


def _git(*args: str, root: str = ROOT) -> Optional[str]:
    try:
        out = subprocess.run(["git", "-C", root, *args], capture_output=True, timeout=10)
        return out.stdout.decode("utf-8", "replace") if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


DEPENDENCIES = ("gleitzeit", "pydantic", "PyYAML")


def dependencies() -> Dict[str, Optional[str]]:
    from importlib import metadata
    out = {}
    for name in DEPENDENCIES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = None
    return out


def source_digest(root: str = ROOT, deps: Optional[Dict] = None) -> str:
    """SHA-256 over the source and resource files under `root` (sorted relative
    paths, each path and its bytes) - independent of git, so a wheel or a
    container image is identified by what it holds. `deps`: versions to mix in
    (none by default)."""
    h = hashlib.sha256()
    files = []
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        files += [os.path.join(folder, n) for n in names if n.endswith(SOURCE)]
    for path in sorted(files, key=lambda f: os.path.relpath(f, root).replace(os.sep, "/")):
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        with open(path, "rb") as f:
            h.update(rel.encode() + b"\0" + f.read() + b"\0")
    if deps:
        h.update(repr(sorted(deps.items())).encode())
    return "sha256:" + h.hexdigest()


def untracked_sources(root: str = ROOT) -> list:
    """Untracked source files under `root`, as paths relative to it (git
    prints them relative to the directory it runs in - `-C root`)."""
    return [p for p in (_git("ls-files", "--others", "--exclude-standard", root=root) or "").splitlines()
            if p.endswith(SOURCE)]


def engine_identity() -> Dict:
    """The identity of this process's engine - a copy: changing it changes
    nothing for the next caller."""
    import copy
    return copy.deepcopy(_engine_identity())


@functools.lru_cache(maxsize=1)
def _engine_identity() -> Dict:
    commit = (_git("rev-parse", "HEAD") or "").strip() or None
    diff = _git("diff", "HEAD", "--binary") or ""
    untracked = untracked_sources(ROOT)
    h = hashlib.sha256(diff.encode())
    for path in sorted(untracked):
        h.update(path.encode())
        with open(os.path.join(ROOT, path), "rb") as f:
            h.update(f.read())
    dirty = bool(diff.strip() or untracked)
    gz = {"version": None, "commit": None, "dirty": None}
    try:
        import gleitzeit
        gz["version"] = getattr(gleitzeit, "__version__", None)
        where = os.path.dirname(os.path.abspath(gleitzeit.__file__))
        top = (_git("rev-parse", "--show-toplevel", root=where) or "").strip()
        if top and "site-packages" not in where:          # a checkout, not an installed wheel
            gz["commit"] = (_git("rev-parse", "HEAD", root=where) or "").strip() or None
            gz["dirty"] = bool((_git("status", "--porcelain", "--untracked-files=no", root=where) or "").strip())
        gz["source_digest"] = source_digest(where)
    except Exception:
        pass
    deps = dependencies()
    from . import __version__
    return {
        "version": __version__,                    # the package's version - with no commit (an installed
                                                   # release) the reports link its tag v<version>
        "source_digest": source_digest(ROOT),
        "environment": {"python": platform.python_version(), "platform": f"{platform.system()} {platform.machine()}",
                        "dependencies": deps, "gleitzeit_source_digest": gz.get("source_digest")},
        "commit": commit,
        "dirty": dirty,
        "diff_hash": "sha256:" + h.hexdigest() if dirty else None,
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
        "gleitzeit": gz,
    }


def scenario_identity(engine) -> Dict:
    """A scenario's source: packaged in Planspiel (covered by the source
    digest) or an external module - then a digest of its own source file (a
    package: its folder) and its _policies module, if any."""
    import importlib
    path = getattr(engine, "__file__", None)
    if path and os.path.abspath(path).startswith(ROOT + os.sep):
        return {"module": engine.__name__, "packaged": True}
    h = hashlib.sha256()
    mods = [engine]
    try:
        mods.append(importlib.import_module(engine.__name__ + "_policies"))
    except ImportError:
        pass
    # helper modules the scenario imports - declared by it (SOURCE_MODULES = ["mylab.helpers", ...])
    declared = list(getattr(engine, "SOURCE_MODULES", []) or [])
    mods += [importlib.import_module(name) for name in declared]
    if not getattr(engine, "__file__", None):
        return {"module": engine.__name__, "packaged": False, "source_digest": None,
                "note": "no source file (built in memory) - cannot be identified"}
    for mod in mods:
        name, f = mod.__name__, getattr(mod, "__file__", None)
        if not f:
            continue
        if os.path.basename(f) == "__init__.py":
            h.update(source_digest(os.path.dirname(f)).encode())
        else:
            with open(f, "rb") as fh:
                h.update(name.encode() + b"\0" + fh.read())
    return {"module": engine.__name__, "packaged": False, "source_digest": "sha256:" + h.hexdigest(),
            "modules": [m.__name__ for m in mods],
            "note": "covers the scenario, its _policies module and its SOURCE_MODULES - other imports and files "
                    "it reads are not identified"}


def same_environment(a: Dict, b: Dict) -> bool:
    """Ran in the same environment (interpreter, platform, dependency versions,
    Gleitzeit's source) - False when either did not record one."""
    ea, eb = (a or {}).get("environment"), (b or {}).get("environment")
    return bool(ea) and ea == eb


def same_engine(a: Dict, b: Dict) -> bool:
    """Same code. With a source digest on both sides: the same digest
    (Planspiel's package files and resources - dependency versions are in the
    environment, not here). Records from before the digest:
    the same commit and the same uncommitted changes. Two identities with
    neither a digest nor a commit are never the same engine - nothing says so."""
    a, b = a or {}, b or {}
    if a.get("source_digest") and b.get("source_digest"):
        return a["source_digest"] == b["source_digest"]
    if a.get("commit") is None or b.get("commit") is None:
        return False
    return a["commit"] == b["commit"] and a.get("diff_hash") == b.get("diff_hash")
