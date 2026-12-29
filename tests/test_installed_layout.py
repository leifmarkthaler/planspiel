"""The tests read the package they test: the checkout's src/planspiel, or the installed distribution.

`ci/installed-check.sh` runs a release's own tests against the installed package, from an export of the release's
tag that holds no source tree. There, every test that reads the package's files must read the installed
distribution, the separate interpreter of the analysis payload must import it too, and no scan may pass over
nothing. In a checkout, the same tests read src/planspiel as before. The mode is explicit:
PLANSPIEL_INSTALLED_CHECK=1, set by the installed check (tests/reference/tree_under_test.py).
"""
import json
import os
import re
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "reference"))
BUILD_CHECK = os.path.join(HERE, "reference", "build_check.py")
SCRIPT = os.path.join(ROOT, "ci", "installed-check.sh")


def tree():
    import tree_under_test                      # imported here: each test fails on its own if it is missing
    return tree_under_test


def installed():
    return os.environ.get("PLANSPIEL_INSTALLED_CHECK") == "1"


# ---------------------------------------------------------------- which tree is read

def test_the_tree_read_is_the_one_under_test():
    t = tree()
    found = t.package_dir()
    if installed():
        import planspiel
        assert found == t.distribution_dir()
        assert os.path.realpath(os.path.dirname(planspiel.__file__)) == str(found)
        assert not str(found).startswith(os.path.realpath(ROOT) + os.sep)
    else:
        assert str(found) == os.path.realpath(os.path.join(ROOT, "src", "planspiel"))


def test_a_scan_sees_the_intended_package():
    t = tree()
    names = {p.relative_to(t.package_dir()).as_posix() for p in t.python_files()}
    assert set(t.INTENDED) <= names and "studio/app.py" in names and len(names) >= 50
    templates = [p for p in t.files((".html",)) if "studio" in p.parts]
    assert templates


def test_a_scan_over_nothing_fails(tmp_path):
    t = tree()
    (tmp_path / "empty").mkdir()
    with pytest.raises(AssertionError, match="proves nothing"):
        t.files((".py",), folder=tmp_path / "empty")


def test_a_scan_without_the_intended_modules_fails(tmp_path):
    t = tree()
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "other.py").write_text("x = 1\n")
    with pytest.raises(AssertionError, match="not the planspiel package"):
        t.python_files(folder=tmp_path / "pkg")


def test_a_checkout_without_its_source_tree_is_not_read_silently(tmp_path):
    t = tree()
    with pytest.raises(AssertionError, match="no source tree"):
        t.package_dir(root=tmp_path, installed_mode=False)


def test_an_installed_check_refuses_a_second_source_tree(tmp_path):
    t = tree()
    (tmp_path / "src" / "planspiel").mkdir(parents=True)
    (tmp_path / "src" / "planspiel" / "__init__.py").write_text("")
    with pytest.raises(AssertionError, match="second importable source tree"):
        t.package_dir(root=tmp_path, installed_mode=True)


def test_the_documentation_is_read_from_the_test_root():
    t = tree()
    assert t.doc("validation", "validation-functions.md") == os.path.join(ROOT, "docs", "validation",
                                                                         "validation-functions.md")
    assert os.path.isfile(t.doc("validation", "validation-functions.md"))


# ---------------------------------------------------------------- the analysis payload's own interpreter

def _origin(root, out, env=None):
    return subprocess.run([sys.executable, BUILD_CHECK, "--origin", str(root), str(out)], capture_output=True,
                          text=True, env=env)


def test_the_payload_helper_imports_the_package_under_test(tmp_path):
    run = _origin(ROOT, tmp_path)
    assert run.returncode == 0, run.stdout[-1500:] + run.stderr[-1500:]
    with open(tmp_path / "origin.json", encoding="utf-8") as f:
        origin = json.load(f)
    assert origin["mode"] == ("installed" if installed() else "source")
    assert origin["planspiel"] == str(tree().package_dir())


def test_in_an_installed_check_the_payload_helper_refuses_a_source_copy(tmp_path):
    """A package copy at the test root under src: the helper's interpreter must not resolve it (it never imports
    it - the copy's __init__ would leave a mark) and must say why it stopped."""
    root = tmp_path / "export"
    (root / "src" / "planspiel").mkdir(parents=True)
    mark = tmp_path / "imported"
    (root / "src" / "planspiel" / "__init__.py").write_text(f"open({str(mark)!r}, 'w').close()\n")
    env = {**os.environ, "PLANSPIEL_INSTALLED_CHECK": "1"}
    run = _origin(root, tmp_path / "out", env=env)
    assert run.returncode == 3, run.stdout[-1500:] + run.stderr[-1500:]
    assert "second importable source tree" in run.stderr
    assert not mark.exists()


def test_in_a_checkout_the_payload_helper_refuses_a_package_from_elsewhere(tmp_path):
    """Source mode with an export that holds no source tree: the helper must not fall back to whatever planspiel
    the interpreter finds."""
    env = {k: v for k, v in os.environ.items() if k != "PLANSPIEL_INSTALLED_CHECK"}
    run = _origin(tmp_path, tmp_path / "out", env=env)
    assert run.returncode == 3, run.stdout[-1500:] + run.stderr[-1500:]
    assert "no source tree" in run.stderr


# ---------------------------------------------------------------- the installed check's export (dry checks)
# Read from ci/installed-check.sh, never run. No copy and no walk of a tree: only named paths are looked at, so
# nothing outside what the export holds (an ignored folder of a working checkout, say) is read.

OLDEST_LAYOUT = {      # the top level of v0.5.0 (f92604c), the oldest release with constraints (ci/constraints/0.5.0.txt)
    ".github", ".gitignore", "CHANGELOG.md", "CLAUDE.md", "LICENSE", "README.md", "docs", "experiments",
    "independent", "pyproject.toml", "src", "tests"}
# what the tests of this release read beyond the package, each under an exported path
INPUTS = ("pyproject.toml", "docs/validation/validation-functions.md", "tests/reference/tree_under_test.py",
          "tests/reference/build_check.py", "ci/installed-check.sh")


def _script():
    with open(SCRIPT, encoding="utf-8") as f:
        return f.read()


def _export_lists():
    """The script's three lists: always exported, exported when the tag has it, the tests that need the latter."""
    text = _script()
    got = {}
    for name in ("EXPORT_REQUIRED", "EXPORT_OPTIONAL", "EXPORT_NEEDS"):
        found = re.findall(rf'(?m)^{name}="([^"]*)"$', text)
        assert len(found) == 1, name
        got[name] = found[0].split()
    return got["EXPORT_REQUIRED"], got["EXPORT_OPTIONAL"], got["EXPORT_NEEDS"], text


def _select(present):
    """The script's selection, as its text states it: every required path (a missing one stops git archive), an
    optional one when the tag has it, and a refusal when the tag's tests need an optional path it lacks."""
    required, optional, needs, _ = _export_lists()
    missing = [p for p in required if p not in present]
    if missing:
        return None, f"required paths missing: {missing}"
    chosen = list(required)
    for p in optional:
        if p in present:
            chosen.append(p)
        elif any(n in present for n in needs):
            return None, f"the tests read {p}, which the tag lacks"
    return chosen, None


def test_the_installed_check_exports_what_the_tests_read_and_no_source_tree():
    required, optional, needs, text = _export_lists()
    assert {"tests", "docs", "pyproject.toml"} <= set(required)
    assert optional == ["ci/installed-check.sh"] and needs == ["tests/test_installed_layout.py"]
    assert not any(p == "src" or p.startswith("src/") for p in required + optional)
    assert re.search(r'git -C "\$REPO" archive "v\$VERSION" \$PATHS \| tar -x', text)
    assert 'cat-file -e "v$VERSION:$p"' in text                     # optional: only when the tag has it
    assert 'cat-file -e "v$VERSION:$n"' in text                     # and refused when the tag's tests need it
    assert "export PLANSPIEL_INSTALLED_CHECK=1" in text
    assert text.index("export PLANSPIEL_INSTALLED_CHECK=1") < text.index('"$VPY" -m pytest')


def test_the_export_serves_the_oldest_and_the_current_layout():
    """v0.5.0 has no ci/: its export is the required paths alone. This release's export adds the script. A tag
    whose tests read the script but which lacks it is refused, never exported without it."""
    required, _, _, _ = _export_lists()
    old, why = _select(OLDEST_LAYOUT)
    assert why is None and old == required
    current = {p for p in ("tests", "independent", "docs", "experiments", "README.md", "CHANGELOG.md",
                           "pyproject.toml", "ci/installed-check.sh", "tests/test_installed_layout.py")
               if os.path.lexists(os.path.join(ROOT, p))}
    now, why = _select(current)
    assert why is None and now == required + ["ci/installed-check.sh"]
    broken, why = _select(current - {"ci/installed-check.sh"})
    assert broken is None and "ci/installed-check.sh" in why
    gone, why = _select(OLDEST_LAYOUT - {"pyproject.toml"})
    assert gone is None and "pyproject.toml" in why


def test_a_dry_export_holds_the_inputs_of_the_installed_tests():
    """The named inputs of the installed tests are files of the export: each under an exported path, present, and
    reached through no link. In an installed check this tree is the export; in a checkout the same paths are
    looked at in place (nothing is copied). A source tree is never exported."""
    required, optional, _, _ = _export_lists()
    exported = required + optional
    for p in INPUTS:
        assert any(p == e or p.startswith(e + "/") for e in exported), p
        parts = p.split("/")
        for i in range(1, len(parts) + 1):
            assert not os.path.islink(os.path.join(ROOT, *parts[:i])), p
        assert os.path.isfile(os.path.join(ROOT, p)), p
    if installed():
        assert not os.path.lexists(os.path.join(ROOT, "src"))
