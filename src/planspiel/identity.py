"""
Which engine produced a record - from git, not from a hand-kept version number.

    engine_identity() -> {
        "commit":      the engine repository's HEAD (or None outside git),
        "dirty":       uncommitted changes to tracked or untracked source files,
        "diff_hash":   SHA-256 of `git diff HEAD` plus untracked source files -
                       a dirty tree is still identifiable, never just "dirty",
        "source_digest": SHA-256 over Planspiel's package files - source and
                       resources (.py, .json, .yaml, ...; sorted relative paths
                       and their bytes), wherever it came from (a checkout, a
                       wheel, a container without git). The legacy fingerprint
                       (schema 1): kept unchanged in every record; what
                       same_engine compares for records without schema 2.
        "fingerprint_schema": 2 (decision 0028) - the package's files split
                       into three sets, each with its own digest (fingerprints):
        "simulation_digest":  everything that can influence a world - initial
                       states, scenarios, randomness, events, transitions,
                       actions, observations, resources, interventions, and the
                       orchestration running them; every file not listed as
                       analysis or application. What same_engine compares.
        "analysis_digest":    the analysis and its reporting (ANALYSIS) - a
                       difference never blocks playback; it forbids presenting a
                       later rendering as a reproduction of the original analysis.
        "application_digest": the package version (__init__.py) and the application
                       layer - every file under studio/ (a browser interface, not
                       in every release) - never compared for playback.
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

# ---------------------------------------------------------------- fingerprints (schema 2, decision 0028)
FINGERPRINT_SCHEMA = 2
# the analysis and its reporting - files, relative to the package; reporting rules are scientifically
# relevant (warnings, interval presentation, estimand descriptions, conclusions)
ANALYSIS = ("analysis.py", "stats.py", "conditions.py", "tested_conditions.json", "report.py", "explain.py",
            "validation.py", "validation3.py")
# the application: the browser interface (studio/ - every file in it, templates and static assets
# included; absent from releases without it) - and the package
# version (__init__.py holds nothing else; tests/test_identity_split.py enforces it)
APPLICATION_DIR = "studio/"
APPLICATION_FILES = ("__init__.py",)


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


def classify(rel: str) -> str:
    """simulation, analysis or application - for a path relative to the package. Unlisted files are
    simulation: the conservative default (a new file can change a world until it is shown not to)."""
    if rel.startswith(APPLICATION_DIR) or rel in APPLICATION_FILES:
        return "application"
    if rel in ANALYSIS:
        return "analysis"
    return "simulation"


def package_files(root: str = ROOT) -> Dict[str, list]:
    """{kind: [relative paths]}: the source and resource files of each kind - for Studio every file
    (templates, styles, scripts, images), elsewhere the SOURCE extensions. Caches and hidden files
    are never part of an identity."""
    out: Dict[str, list] = {"simulation": [], "analysis": [], "application": []}
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__" and not d.startswith("."))
        for name in names:
            if name.startswith(".") or name.endswith((".pyc", ".pyo")):
                continue
            rel = os.path.relpath(os.path.join(folder, name), root).replace(os.sep, "/")
            kind = classify(rel)
            if kind == "application" or name.endswith(SOURCE):
                out[kind].append(rel)
    return {k: sorted(v) for k, v in out.items()}


def _digest_files(root: str, rels: list) -> str:
    h = hashlib.sha256()
    for rel in sorted(rels):
        with open(os.path.join(root, rel), "rb") as f:
            h.update(rel.encode() + b"\0" + f.read() + b"\0")
    return "sha256:" + h.hexdigest()


def fingerprints(root: str = ROOT) -> Dict[str, str]:
    """{"simulation_digest", "analysis_digest", "application_digest"} - each over its own files,
    by the same rule as source_digest (sorted relative paths, each path and its bytes)."""
    files = package_files(root)
    return {f"{kind}_digest": _digest_files(root, rels) for kind, rels in files.items()}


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


# The kernel's horizon contract (core.run_events): 2 since 0.5.4 - inclusive observation window [0, H],
# exclusive decision window [0, H). An identity without the field was recorded under contract 1 (0.5.3
# and earlier: the horizon checked after an event). Kept here - core imports identity, not the reverse.
HORIZON_CONTRACT = 2


def horizon_contract(identity: Optional[Dict]) -> int:
    """The horizon contract a record was made under - 1 when it does not say (0.5.3 and earlier)."""
    return int((identity or {}).get("horizon_contract") or 1)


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
        "source_digest": source_digest(ROOT),      # schema 1, unchanged (legacy records compare by it)
        "fingerprint_schema": FINGERPRINT_SCHEMA,
        "horizon_contract": HORIZON_CONTRACT,
        **fingerprints(ROOT),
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
    if getattr(engine, "CARRIED", False):
        return {"module": engine.__name__, "packaged": False, "carried": True, "model_digest": engine.MODEL_DIGEST,
                "note": "a declarative model carried as data (its canonical spec) - identified by the model's "
                        "digest; no code"}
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


FROZEN = ("version", "horizon_contract", "simulation_digest", "analysis_digest", "application_digest")
FROZEN_WHY = {"version": "Planspiel was updated",
              "horizon_contract": "the horizon semantics differ",
              "simulation_digest": "the simulation code differs",
              "analysis_digest": "the analysis code differs",
              "application_digest": "the runner or Studio code differs (for example after a Planspiel update)"}


def frozen_identity() -> Dict:
    """What a Studio snapshot freezes of the code that will run it, and what must still hold when it is
    approved, started, and before the runner submits anything (F3, 0.5.4): the version, the horizon contract
    and the three fingerprints."""
    e = engine_identity()
    return {k: e.get(k) for k in FROZEN}


def frozen_differences(frozen: Dict, now: Optional[Dict] = None) -> list:
    """Why the running code is not the code `frozen` names - [] when it is. A part the snapshot does not
    record (a snapshot from before 0.5.4) counts as different: a new snapshot is needed."""
    now = now if now is not None else frozen_identity()
    out = []
    for k in FROZEN:
        if (frozen or {}).get(k) != now.get(k):
            out.append(f"{k}: the snapshot's {str((frozen or {}).get(k))[:26]}, this installation's "
                       f"{str(now.get(k))[:26]} - {FROZEN_WHY[k]}")
    return out


def same_environment(a: Dict, b: Dict) -> bool:
    """Ran in the same environment (interpreter, platform, dependency versions,
    Gleitzeit's source) - False when either did not record one."""
    ea, eb = (a or {}).get("environment"), (b or {}).get("environment")
    return bool(ea) and ea == eb


def same_engine(a: Dict, b: Dict) -> bool:
    """Same simulation code - may a world recorded under `a` be played back under `b`?
    Both with schema 2 fingerprints: the same simulation digest (analysis and
    application code do not take part in a transition). Otherwise - a record from
    before schema 2 - the legacy rule, unchanged: the same source digest
    (Planspiel's package files and resources - dependency versions are in the
    environment, not here); records from before the digest: the same commit and
    the same uncommitted changes. Two identities with neither a digest nor a
    commit are never the same engine - nothing says so."""
    a, b = a or {}, b or {}
    if horizon_contract(a) != horizon_contract(b):
        return False                       # other horizon semantics: another experiment, whatever the digests
    if a.get("simulation_digest") and b.get("simulation_digest"):
        return a["simulation_digest"] == b["simulation_digest"]
    if a.get("source_digest") and b.get("source_digest"):
        return a["source_digest"] == b["source_digest"]
    if a.get("commit") is None or b.get("commit") is None:
        return False
    return a["commit"] == b["commit"] and a.get("diff_hash") == b.get("diff_hash")


def same_analysis(a: Dict, b: Dict) -> Optional[bool]:
    """The same analysis and reporting code (schema 2 analysis digests): True, False - or None when
    either identity predates schema 2 (then only the legacy source digest can say: equal means
    every file was the same)."""
    a, b = a or {}, b or {}
    if a.get("analysis_digest") and b.get("analysis_digest"):
        return a["analysis_digest"] == b["analysis_digest"]
    if a.get("source_digest") and a.get("source_digest") == b.get("source_digest"):
        return True
    return None
