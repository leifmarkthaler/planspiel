"""The computational identity split: simulation, analysis, application.

- the partition: every file of the package in exactly one set, unlisted files in simulation;
- the dependency boundaries: nothing a world's execution reaches imports analysis or application code;
- the change matrix: what a change to each kind of file does to playback and to the analysis identity;
- legacy records keep the legacy rule; a later report says whether it is the original analysis;
- the fingerprints of an installed wheel equal the source tree's."""
import ast
import os
import shutil
import subprocess
import sys
import zipfile

import pytest

from planspiel import core, identity, scenarios
from planspiel.identity import classify, fingerprints, package_files, same_analysis, same_engine

ROOT = identity.ROOT


# ---------------------------------------------------------------- the partition

def test_every_file_is_in_exactly_one_set_and_the_listed_ones_exist():
    files = package_files()
    every = [f for v in files.values() for f in v]
    assert len(every) == len(set(every))
    assert set(identity.ANALYSIS) <= set(files["analysis"])               # no listed file has gone missing
    assert all(f.startswith("studio/") or f == "__init__.py" for f in files["application"])
    assert "__init__.py" in files["application"]
    # every file under studio/ is application, whatever its kind (Studio itself is not in this release)
    for rel in ("studio/static/x.css", "studio/templates/x.html", "studio/static/vendor/x.min.js", "studio/app.py"):
        assert classify(rel) == "application"
    assert {"core.py", "dist.py", "resources.py", "workflow.py", "experiment.py", "identity.py",
            "regions/toy.json", "scenarios/causal_reference.py", "model/compile.py"} <= set(files["simulation"])


def test_an_unlisted_file_is_simulation():
    for rel in ("newmodule.py", "data/table.yaml", "scenarios/new_scenario.py", "stats_helpers.py"):
        assert classify(rel) == "simulation"


def test_the_package_init_holds_only_its_docstring_and_version():
    """__init__.py is application (the version); if it ever held code a world could run, it could not be."""
    tree = ast.parse(open(os.path.join(ROOT, "__init__.py")).read())
    body = tree.body
    assert isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
    assert len(body) == 2 and isinstance(body[1], ast.Assign) and body[1].targets[0].id == "__version__"


# ---------------------------------------------------------------- dependency boundaries

def _module(rel):
    m = rel[:-3].replace("/", ".")
    if m == "__init__":
        return "planspiel"
    return "planspiel." + (m[:-len(".__init__")] if m.endswith(".__init__") else m)


def _graph():
    files = {_module(r): r for v in package_files().values() for r in v if r.endswith(".py")}
    edges = {}
    for m, rel in files.items():
        tree = ast.parse(open(os.path.join(ROOT, rel)).read())
        pkg = m if rel.endswith("__init__.py") else m.rsplit(".", 1)[0]
        out = set()
        for n in ast.walk(tree):                             # every import, lazy ones inside functions too
            if isinstance(n, ast.ImportFrom):
                if n.level:
                    parts = pkg.split(".")
                    target = ".".join(parts[:len(parts) - n.level + 1] + ([n.module] if n.module else []))
                else:
                    target = n.module or ""
                for a in n.names:
                    for cand in (f"{target}.{a.name}", target):
                        if cand in files:
                            out.add(cand)
                            break
            elif isinstance(n, ast.Import):
                out.update(a.name for a in n.names if a.name in files)
        edges[m] = out
    return files, edges


# what a world's execution runs: the kernel, the Gleitzeit tasks (workflow, branch), every scenario,
# the declarative models - and everything they import
EXECUTION = ("planspiel.core", "planspiel.workflow", "planspiel.branch", "planspiel.dist", "planspiel.resources",
             "planspiel.actions", "planspiel.agents", "planspiel.geo", "planspiel.model", "planspiel.scenarios")


def test_nothing_a_world_executes_reaches_analysis_or_application_code():
    files, edges = _graph()
    start = [m for m in files if m.startswith(EXECUTION)]
    seen, todo = set(), list(start)
    while todo:
        m = todo.pop()
        if m in seen:
            continue
        seen.add(m)
        todo += edges[m]
    kinds = {m: classify(files[m]) for m in seen}
    # the one allowed edge: identity records the package version (planspiel/__init__.py holds nothing else)
    leaks = sorted(m for m, k in kinds.items() if k != "simulation" and m != "planspiel")
    assert not leaks, f"reached from a world's execution: {leaks}"
    assert "planspiel.experiment" not in seen and "planspiel.stats" not in seen


def test_simulation_modules_import_analysis_or_application_code_only_where_declared():
    """experiment.py orchestrates: it runs the worlds, then calls the analysis (analysis.analyse) and
    validates an experiment's analysis section (stats.COMPARED); identity records the version."""
    files, edges = _graph()
    allowed = {("planspiel.experiment", "planspiel.analysis"), ("planspiel.experiment", "planspiel.stats"),
               ("planspiel.identity", "planspiel")}
    crossing = {(m, t) for m in files for t in edges[m]
                if classify(files[m]) == "simulation" and classify(files[t]) != "simulation"}
    assert crossing == allowed, sorted(crossing - allowed)


def test_non_python_resources_are_read_by_their_own_kind():
    """tested_conditions.json (analysis) is read by analysis code only; regions/*.json by geo."""
    files, _ = _graph()
    for m, rel in files.items():
        text = open(os.path.join(ROOT, rel)).read()
        if "tested_conditions" in text:
            assert classify(rel) != "simulation" or rel in ("identity.py",), rel


# ---------------------------------------------------------------- the change matrix

@pytest.fixture
def tree(tmp_path):
    copy = tmp_path / "planspiel"
    shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return copy


def _identity_after(tree, rel, change):
    before = {**fingerprints(str(tree)), "fingerprint_schema": 2}
    path = tree / rel
    if change is None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# a new file\n")
    else:
        path.write_text(change(path.read_text()))
    after = {**fingerprints(str(tree)), "fingerprint_schema": 2}
    return before, after


MATRIX = [
    # change, file, playback allowed, analysis identity unchanged
    ("an application style", "studio/static/studio.css", None, True, True),
    ("an application template", "studio/templates/base.html", None, True, True),
    ("statistical estimator", "stats.py", lambda t: t + "\n# estimator changed\n", True, False),
    ("reporting rule", "explain.py", lambda t: t + "\n# a warning reworded\n", True, False),
    ("report renderer", "report.py", lambda t: t + "\n# layout\n", True, False),
    ("analysis orchestration", "analysis.py", lambda t: t + "\n# orchestration\n", True, False),
    ("kernel transition", "core.py", lambda t: t + "\n# transition changed\n", False, True),
    ("scenario semantics", "scenarios/causal_reference.py", lambda t: t + "\n# semantics\n", False, True),
    ("experiment orchestration", "experiment.py", lambda t: t + "\n# orchestration\n", False, True),
    ("a non-Python simulation resource", "regions/toy.json", lambda t: t.replace("{", "{ ", 1), False, True),
    ("an unclassified new file", "newmodule.py", None, False, True),
    ("the package version", "__init__.py", lambda t: t.replace('"0.', '"9.'), True, True),
]


@pytest.mark.parametrize("what,rel,change,playback,analysis_same", MATRIX, ids=[m[0] for m in MATRIX])
def test_the_change_matrix(tree, what, rel, change, playback, analysis_same):
    before, after = _identity_after(tree, rel, change)
    assert same_engine(before, after) is playback, what
    assert same_analysis(before, after) is analysis_same, what
    changed = {k for k in before if before[k] != after[k]}
    assert len(changed) == 1, (what, changed)                     # exactly one fingerprint moves


def test_playback_follows_the_simulation_fingerprint_only():
    """core.playback: records whose analysis or application code differs play back; records of other
    simulation code are refused - unless allow_other_engine."""
    engine = scenarios.load("causal_reference")
    start = engine.initial_state(seed=0, patients=3)
    _, records = core.run(start, scenarios.policies(engine)["treat_all"], engine)
    here = identity.engine_identity()
    other_ui = [{**r, "engine": {**here, "analysis_digest": "sha256:a", "application_digest": "sha256:b",
                                 "source_digest": "sha256:legacy-differs"}} for r in records]
    core.playback(start, other_ui, engine)                                 # allowed
    other_sim = [{**r, "engine": {**here, "simulation_digest": "sha256:other"}} for r in records]
    with pytest.raises(ValueError, match="made by engine"):
        core.playback(start, other_sim, engine)
    core.playback(start, other_sim, engine, allow_other_engine=True)


# ---------------------------------------------------------------- legacy records

def test_a_legacy_record_keeps_the_legacy_rule():
    here = identity.engine_identity()
    # a record from before schema 2 - and so from before the sampling protocol field (0.5.5 S5: an identity with the
    # field and without its simulation digest is incomplete, never the legacy shape)
    legacy = {k: v for k, v in here.items()
              if k not in ("fingerprint_schema", "simulation_digest", "analysis_digest", "application_digest",
                           "sampling_protocol")}
    # across the protocol field: a record without it that is no verified release has no readable protocol, so it is
    # never the same engine as a current one (0.5.5 S5); between two such records the legacy rule decides, unchanged
    assert same_engine(legacy, here) is False
    assert same_engine(legacy, dict(legacy)) is True             # same files: the legacy digest agrees
    assert same_engine({**legacy, "source_digest": "sha256:older"}, legacy) is False   # as before - not reinterpreted
    assert same_engine({"commit": "a" * 40, "diff_hash": None}, {"commit": "a" * 40, "diff_hash": None}) is True
    assert same_engine({}, {}) is False
    assert same_analysis({**legacy, "source_digest": "sha256:older"}, here) is None       # cannot be compared


def test_new_records_carry_the_schema_the_three_fingerprints_and_the_legacy_one():
    e = identity.engine_identity()
    assert e["fingerprint_schema"] == 2
    for k in ("simulation_digest", "analysis_digest", "application_digest", "source_digest"):
        assert e[k].startswith("sha256:") and len(e[k]) == 71
    assert e["source_digest"] == identity.source_digest()        # the legacy algorithm, unchanged
    engine = scenarios.load("causal_reference")
    _, records = core.run(engine.initial_state(seed=0, patients=2), scenarios.policies(engine)["treat_all"], engine)
    assert records[0]["engine"]["simulation_digest"] == e["simulation_digest"]


# ---------------------------------------------------------------- a later report

def test_a_later_rendering_says_whether_it_is_the_original_analysis():
    from planspiel.explain import renderer_note
    here = identity.engine_identity()
    calc = {**here, "source_digest": "sha256:calc", "commit": "c" * 40}
    same = renderer_note(calc, {**here, "commit": "d" * 40})
    assert "the calculation's own analysis and reporting code" in same[0] and "not a reproduction" not in same[0]
    other = renderer_note(calc, {**here, "commit": "d" * 40, "analysis_digest": "sha256:" + "e" * 64})
    assert "different analysis and reporting code" in other[0] and "not a reproduction of the original analysis" in other[0]
    old = {k: v for k, v in calc.items() if k != "analysis_digest"}
    assert "cannot be compared" in renderer_note(old, {**here, "commit": "d" * 40})[0]
    assert renderer_note(here, here) == []


# ---------------------------------------------------------------- equivalent installations

def test_an_installed_wheel_has_the_source_trees_fingerprints(tmp_path):
    """The wheel holds exactly the files the fingerprints cover - built here (no network)."""
    pytest.importorskip("setuptools")
    repo = os.path.dirname(os.path.dirname(ROOT))
    if not os.path.exists(os.path.join(repo, "pyproject.toml")):
        pytest.skip("not run from a source tree")
    work = tmp_path / "src"                       # a copy: the build writes build/ and *.egg-info
    shutil.copytree(repo, work, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git", "build", "dist",
                                                              "*.egg-info", "audit", "decisions", "paperplanning"))
    script = ("import sys; from setuptools import build_meta; "
              "print(build_meta.build_wheel(sys.argv[1]))")
    out = subprocess.run([sys.executable, "-c", script, str(tmp_path / "dist")], cwd=work,
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-1500:]
    wheel = next((tmp_path / "dist").glob("planspiel-*.whl"))
    with zipfile.ZipFile(wheel) as z:
        z.extractall(tmp_path / "installed")
    installed = str(tmp_path / "installed" / "planspiel")
    assert package_files(installed) == package_files(ROOT)
    assert fingerprints(installed) == fingerprints(ROOT)
    assert identity.source_digest(installed) == identity.source_digest(ROOT)
