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
        "horizon_contract":   2 since 0.5.4 (horizon_contract()),
        "sampling_protocol":  1 - the world-sampling protocol, written explicitly
                       from 0.5.5; read by protocol_of(): a record
                       without it is protocol 1 only for a verified release
                       (RELEASES: version, simulation and source digest),
        "fingerprint_schema": 2 - the package's files split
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
from typing import Any, Dict, Optional, Tuple

ROOT = os.path.dirname(os.path.abspath(__file__))     # inside the package's repository (git -C works from any subfolder)
SOURCE = (".py", ".toml", ".cfg", ".ini", ".json", ".md", ".yaml", ".yml")   # source and resources

# ---------------------------------------------------------------- fingerprints (schema 2)
FINGERPRINT_SCHEMA = 2
# the analysis and its reporting - files, relative to the package; reporting rules are scientifically
# relevant (warnings, interval presentation, estimand descriptions, conclusions)
ANALYSIS = ("analysis.py", "stats.py", "conditions.py", "tested_conditions.json", "tested_environments.json",
            "report.py", "explain.py", "validation.py", "validation3.py")
# the application: the browser interface (studio/ - every file in it, templates and static assets
# included; absent from releases without it) - and the package
# version (__init__.py holds nothing else; tests/test_identity_split.py enforces it)
APPLICATION_DIR = "studio/"
APPLICATION_FILES = ("__init__.py",)
# evidence: records about the code - what a procedure found for it (temporal-integrity records, temporal.py).
# Data only: JSON, never imported and never read as configuration. The directory is in no digest of the package -
# a record names the simulation digest of the code it was made with, so it cannot be part of what that digest
# covers - and has a digest of its own (evidence_digest), which a release states beside the others.
EVIDENCE_DIR = "evidence/"


def _git(*args: str, root: str = ROOT) -> Optional[str]:
    try:
        out = subprocess.run(["git", "-C", root, *args], capture_output=True, timeout=10)
        return out.stdout.decode("utf-8", "replace") if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


# NumPy and SciPy compute the keyed draws (sampling protocol 2) and the intervals: their versions are part of the
# environment a world was made in and an analysis ran in (0.5.5). None where a package is not installed.
DEPENDENCIES = ("gleitzeit", "pydantic", "PyYAML", "numpy", "scipy")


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
        if (os.path.relpath(folder, root).replace(os.sep, "/") + "/").startswith(EVIDENCE_DIR):
            continue                                           # records about the code, not the code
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
    simulation: the conservative default (a new file can change a world until it is shown not to). A file under
    EVIDENCE_DIR is "evidence": in no digest of the package."""
    if rel.startswith(EVIDENCE_DIR):
        return "evidence"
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
            if kind == "evidence":
                continue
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


def evidence_digest(root: str = ROOT) -> str:
    """SHA-256 over the files under EVIDENCE_DIR (sorted relative paths, each path and its bytes) - the digest
    of the packaged records, stated apart from the package's own digests, which do not cover them."""
    base = os.path.join(root, *EVIDENCE_DIR.strip("/").split("/"))
    rels = [os.path.relpath(os.path.join(folder, n), root).replace(os.sep, "/")
            for folder, dirs, names in os.walk(base) for n in names if not n.startswith(".")]
    return _digest_files(root, rels)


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


def environment() -> Dict:
    """The environment of this process, as every identity it writes records it: the interpreter, the platform,
    the dependency versions (NumPy and SciPy among them) and Gleitzeit's source digest."""
    return engine_identity()["environment"]


def numerical_tuple(environment: Any) -> Dict:
    """The tuple a recorded `environment` is classified by (stats.environment_state): the interpreter's
    major.minor (`python`; the full version beside it as `python_full`, recorded and not matched), `numpy`,
    `scipy`, `system` and `machine`. A part that the record does not hold is None - a record written before
    NumPy and SciPy were recorded, a package that is not installed, no environment at all. This is the one
    function that classifies an environment. The tuple leaves out the C library, the processor's features and
    the build of the SciPy wheel."""
    env = environment if isinstance(environment, dict) else {}
    deps = env.get("dependencies") if isinstance(env.get("dependencies"), dict) else {}
    full = env.get("python") if isinstance(env.get("python"), str) else None
    parts = (full or "").split(".")
    where = env.get("platform").split(" ") if isinstance(env.get("platform"), str) else []
    return {"python": ".".join(parts[:2]) if len(parts) >= 2 and all(parts[:2]) else None, "python_full": full,
            "numpy": deps.get("numpy"), "scipy": deps.get("scipy"),
            "system": where[0] if len(where) == 2 and where[0] else None,
            "machine": where[1] if len(where) == 2 and where[1] else None}


# The kernel's horizon contract (core.run_events): 2 since 0.5.4 - inclusive observation window [0, H],
# exclusive decision window [0, H). An identity without the field was recorded under contract 1 (0.5.3
# and earlier: the horizon checked after an event). Kept here - core imports identity, not the reverse.
HORIZON_CONTRACT = 2


# The world-sampling protocol a producer writes:
#   1  the sampling of 0.5.4 and earlier (no field: a verified release) and of the 0.5.5 development builds before
#      the sampling switch, which wrote the field explicitly (interim producers);
#   2  the kernel of 0.5.5: the midpoint uniform, internal addresses, static expression sites, the library
#      transforms, one uniform per normal, and the stream names of the renamed scenarios.
# A record's protocol says how its numbers were drawn; this code draws under 2 and reads 1 and 2. Kept outside
# the simulation state and outside a model's specification digest.
SAMPLING_PROTOCOL = 2
KNOWN_PROTOCOLS = (1, 2)

# Verified release fingerprints: version, simulation digest and source digest together, computed from each
# release's tagged package tree with that release's own identity code (the published wheels hold the same package
# files). A record without the field is protocol 1 only when its producer is one of these - a version alone, or a
# development build calling itself 0.5.4, is not.
RELEASES = (
    {"version": "0.5.3", "commit": "47e4f4b8b1ac5270f7af305cbda8c76cc8d557b9",
     "simulation_digest": "sha256:86ab613384d71c7c7aec8ff24db1c314fa50d18c6351c1c5295d310b4abb8183",
     "source_digest": "sha256:5ac2c4dde377a24d386a793dd1b32192a5cc974c7a4469cfc9e3f7385cc63ae8"},
    {"version": "0.5.4", "commit": "6157168891f143cf650b823b14f0969eeacca4a0",
     "simulation_digest": "sha256:04d645e63940d74899bbf421c5dd276f2c81842b1a8626e9c66edc8eb278a280",
     "source_digest": "sha256:67b84e56aee8cfffd88703d5d7e76312bf28224c4f540db56b53ab12b54151e7"},
)


class ProducerRefused(ValueError):
    """A producer identity that cannot be read, or that is not compatible - refused with its reason, before the
    record is used (resume, replay, analysis, export) or before a worker does new work."""


def protocol_of(identity: Any) -> int:
    """The sampling protocol a record was made under - or ProducerRefused, naming why:
    a field present is its value (an exact integer, a known protocol, never on a verified release); a field absent
    is 1 only for a verified release fingerprint (RELEASES: version, simulation digest and source digest); anything
    else - no identity, a version alone, an unknown or contradictory producer, a wrong type - is refused."""
    if not isinstance(identity, dict) or not identity:
        raise ProducerRefused(f"no producer identity ({type(identity).__name__}) - its sampling protocol is unknown")
    for field in ("version", "simulation_digest", "source_digest"):
        if field in identity and identity[field] is not None and type(identity[field]) is not str:
            raise ProducerRefused(f"producer {field}: a string, not {identity[field]!r}")
    if "horizon_contract" in identity and type(identity["horizon_contract"]) is not int:
        raise ProducerRefused(f"producer horizon_contract: an exact integer, not {identity['horizon_contract']!r}")
    tup = (identity.get("version"), identity.get("simulation_digest"), identity.get("source_digest"))
    release = next((r for r in RELEASES if (r["version"], r["simulation_digest"], r["source_digest"]) == tup), None)
    if "sampling_protocol" in identity:
        value = identity["sampling_protocol"]
        if type(value) is not int:
            raise ProducerRefused(f"sampling_protocol: an exact integer, not {value!r}")
        if release is not None:
            raise ProducerRefused(f"sampling_protocol {value} on the verified release {release['version']} - the "
                                  "releases wrote no such field: the identity contradicts itself")
        if value not in KNOWN_PROTOCOLS:
            raise ProducerRefused(f"sampling_protocol: protocol {value} is not one this Planspiel knows "
                                  f"({list(KNOWN_PROTOCOLS)})")
        # the compatibility core, on its own: a producer that writes the field writes all of it
        for field in ("simulation_digest", "source_digest"):
            if not isinstance(identity.get(field), str) or not identity[field]:
                raise ProducerRefused(f"producer {field}: missing - an identity with a sampling protocol names its "
                                      "code; without it no two producers can be shown to be the same")
        if "horizon_contract" not in identity:
            raise ProducerRefused("producer horizon_contract: missing - an identity with a sampling protocol names "
                                  "its horizon contract")
        return value
    if release is not None:
        return 1
    named = [r for r in RELEASES if r["version"] == tup[0]]
    same_code = [r for r in RELEASES if (r["simulation_digest"], r["source_digest"]) == tup[1:]]
    if same_code:
        raise ProducerRefused(f"version {tup[0]!r} and the digests of release {same_code[0]['version']} contradict "
                              "each other - an unverified producer with no sampling protocol")
    if named:
        raise ProducerRefused(f"version {tup[0]} with other digests than the verified {tup[0]} release (simulation "
                              f"{str(tup[1])[:19]}, source {str(tup[2])[:19]}) - not a verified release, and no "
                              "sampling protocol recorded")
    if tup[1] is not None and tup[0] is not None and "fingerprint_schema" in identity and "horizon_contract" in identity:
        raise ProducerRefused(f"no sampling protocol in the identity of a current producer ({tup[0]}, simulation "
                              f"{str(tup[1])[:19]}) - a development build from before the field")
    raise ProducerRefused(f"no sampling protocol, and not a verified release (version {tup[0]!r}, simulation "
                          f"{str(tup[1])[:19]}, source {str(tup[2])[:19]}) - an unknown producer")


OWN = object()      # "this process's engine" - a default no recorded value (None included) can stand for


def compatibility(identity: Any = OWN) -> Dict:
    """What a graph carries to its workers, and what new work must share with the code it continues: the horizon
    contract, the simulation digest and the sampling protocol - of `identity`, read by protocol_of (None or a
    missing identity is refused, never taken for this process's), or of this process's engine when no identity is
    given at all. Platform, timing, the environment and run identity are not part of it."""
    e = engine_identity() if identity is OWN else identity
    protocol = protocol_of(e)                  # refuses no identity, an unreadable or unknown one; exact types
    # protocol_of has checked the horizon's type where it is given; absent, a release's default (1) applies
    return {"horizon_contract": e.get("horizon_contract", 1), "simulation_digest": e.get("simulation_digest"),
            "sampling_protocol": protocol}


TRIPLE_TYPES = {"horizon_contract": int, "simulation_digest": str, "sampling_protocol": int}


def _exact(field: str, value: Any) -> bool:
    """The triple's types, exactly: an integer is no boolean, float or text; a digest is text."""
    return type(value) is TRIPLE_TYPES[field] and (field != "simulation_digest" or bool(value))


def check_worker(expected: Dict) -> None:
    """A worker's own code against the triple its graph carries (compatibility) - before the task draws or does
    any other work: ProducerRefused ("Planspiel compatibility refusal: <field> ...") on the first difference, or
    when the triple is incomplete."""
    mine = compatibility()
    if not isinstance(expected, dict):
        raise ProducerRefused(f"Planspiel compatibility refusal: the graph carries no compatibility triple "
                              f"({expected!r})")
    for field in ("horizon_contract", "simulation_digest", "sampling_protocol"):
        if field not in expected:
            raise ProducerRefused(f"Planspiel compatibility refusal: {field} missing from the graph's triple")
        if not _exact(field, expected[field]):
            raise ProducerRefused(f"Planspiel compatibility refusal: {field} - the graph carries {expected[field]!r}, "
                                  f"not an exact {TRIPLE_TYPES[field].__name__}; nothing was drawn")
        if expected[field] != mine[field]:
            raise ProducerRefused(f"Planspiel compatibility refusal: {field} - the graph expects "
                                  f"{str(expected[field])[:26]}, this worker has {str(mine[field])[:26]}; nothing "
                                  "was drawn")


def known_protocols() -> Dict[str, Tuple[int, str]]:
    """The sampling protocol that is known for a simulation digest independently of any record:
    {simulation digest: (protocol, how it is known)} - this process's own code (the protocol it writes) and the
    verified releases (protocol 1, the release table). A digest that is not here says nothing: another build is
    not dated by its digest. Reads this process's identity once."""
    mine = compatibility()
    known = {r["simulation_digest"]: (1, f"the verified release {r['version']}") for r in RELEASES}
    known[mine["simulation_digest"]] = (mine["sampling_protocol"], "this code")
    return known


def protocol_contradiction(triple: Dict, known: Dict[str, Tuple[int, str]]) -> Optional[str]:
    """Why a readable producer's triple (compatibility) contradicts what is known for its simulation code - or
    None. A record cannot have been made by known code under another protocol than that code's."""
    found = known.get(triple.get("simulation_digest"))
    if found is None or found[0] == triple["sampling_protocol"]:
        return None
    return (f"its producer states sampling protocol {triple['sampling_protocol']} for simulation "
            f"{str(triple['simulation_digest'])[:26]}, and protocol {found[0]} is known for that code ({found[1]}) "
            "- the record contradicts the code it names")


def verify_producer(identity: Any, where: str, against: Any = OWN) -> int:
    """A recorded producer that new work would build on (a checkpoint's source, a replayed original): readable
    (protocol_of), not in contradiction with the protocol known for its simulation code (known_protocols - an
    explicit `against` is held to that too and cannot hide it), and compatible with `against` (this process's
    engine, by default) - the same horizon contract, simulation digest and sampling protocol. Returns the
    protocol; ProducerRefused naming `where` otherwise."""
    try:
        theirs = compatibility(identity)
    except ProducerRefused as e:
        raise ProducerRefused(f"{where}: {e}") from None
    mine = compatibility(against)
    known = known_protocols()
    for triple in (theirs, mine):
        why = protocol_contradiction(triple, known)
        if why:
            raise ProducerRefused(f"{where}: {why}")
    for field in ("horizon_contract", "sampling_protocol", "simulation_digest"):
        if theirs[field] != mine[field]:
            raise ProducerRefused(f"{where}: recorded under {field} {str(theirs[field])[:26]} - this code has "
                                  f"{str(mine[field])[:26]}; new work cannot continue it (a fresh run from the seed "
                                  "is a separate request)")
    return theirs["sampling_protocol"]


def homogeneous(identities, what: str) -> int:
    """One readable, homogeneous producer across `identities` ((where, identity) pairs) - for the intake of recorded
    rows into analysis or export: every protocol readable, none in contradiction with the protocol known for its
    simulation code (known_protocols: this process's identity is read once per call, not per record), and the
    same horizon contract, simulation digest and protocol throughout. Returns the protocol; ProducerRefused on the
    first unreadable, contradicting or mixed identity. A homogeneous set of another build, or of a verified
    release, is read as before: it need not be replayable here."""
    first, at = None, None
    known = None
    for where, ident in identities:
        try:
            c = compatibility(ident)
        except ProducerRefused as e:
            raise ProducerRefused(f"{what}: {where}: {e}") from None
        if known is None:
            known = known_protocols()
        why = protocol_contradiction(c, known)
        if why:
            raise ProducerRefused(f"{what}: {where}: {why}")
        if first is None:
            first, at = c, where
        elif c != first:
            field = next(f for f in ("sampling_protocol", "horizon_contract", "simulation_digest") if c[f] != first[f])
            raise ProducerRefused(f"{what}: mixed producers - {where} has {field} {str(c[field])[:26]}, {at} has "
                                  f"{str(first[field])[:26]}; one homogeneous producer is required (an engine "
                                  "override does not change this)")
    if first is None:
        raise ProducerRefused(f"{what}: no producer identity to read")
    return first["sampling_protocol"]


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
        "sampling_protocol": SAMPLING_PROTOCOL,     # explicit from the first producer with the field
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


FROZEN = ("version", "horizon_contract", "sampling_protocol", "simulation_digest", "analysis_digest",
          "application_digest")
FROZEN_WHY = {"version": "Planspiel was updated",
              "horizon_contract": "the horizon semantics differ",
              "sampling_protocol": "the sampling protocol differs",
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
    try:
        if protocol_of(a) != protocol_of(b):
            return False                   # another sampling protocol: another experiment, whatever the digests
    except ProducerRefused:
        if "sampling_protocol" in a or "sampling_protocol" in b:
            return False                   # a field that cannot be read: never the same engine
        # neither records a protocol and neither is a verified release: the legacy rule below decides, unchanged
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
