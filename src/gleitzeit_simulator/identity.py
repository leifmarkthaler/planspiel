"""
Which engine produced a record - from git, not from a hand-kept version number.

    engine_identity() -> {
        "commit":      the engine repository's HEAD (or None outside git),
        "dirty":       uncommitted changes to tracked or untracked source files,
        "diff_hash":   SHA-256 of `git diff HEAD` plus untracked source files -
                       a dirty tree is still identifiable, never just "dirty",
        "python":      interpreter version, "platform": OS / machine,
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
SOURCE = (".py", ".toml", ".cfg", ".ini", ".json", ".md")             # what counts for the diff hash


def _git(*args: str, root: str = ROOT) -> Optional[str]:
    try:
        out = subprocess.run(["git", "-C", root, *args], capture_output=True, timeout=10)
        return out.stdout.decode("utf-8", "replace") if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


@functools.lru_cache(maxsize=1)
def engine_identity() -> Dict:
    commit = (_git("rev-parse", "HEAD") or "").strip() or None
    diff = _git("diff", "HEAD", "--binary") or ""
    untracked = [p for p in (_git("ls-files", "--others", "--exclude-standard") or "").splitlines()
                 if p.endswith(SOURCE)]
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
    except Exception:
        pass
    return {
        "commit": commit,
        "dirty": dirty,
        "diff_hash": "sha256:" + h.hexdigest() if dirty else None,
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
        "gleitzeit": gz,
    }


def same_engine(a: Dict, b: Dict) -> bool:
    """Same code: same commit and the same uncommitted changes (if any)."""
    return (a or {}).get("commit") == (b or {}).get("commit") and \
        (a or {}).get("diff_hash") == (b or {}).get("diff_hash")
