"""Gleitzeit 0.6.0 is the dependency of Planspiel 0.5.5.

- the floor in pyproject.toml is gleitzeit>=0.6.0, the tested version;
- no module of the package imports a Gleitzeit module outside its public surface - Studio's token lookup is the
  public gleitzeit.client.find_token (0.6.0), not the internal gleitzeit.core.api_token;
- Studio's behaviour is the same: the same token, the same statement of where it came from, and a lookup that
  fails still fails loudly.
"""
import ast
import importlib.metadata
import os
import re
import sys

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference"))
import tree_under_test  # noqa: E402  the package under test: src/planspiel, or the installed distribution
# what the package imports of Gleitzeit: the top-level package, the client, the limits and the decision records
PUBLIC = {"gleitzeit", "gleitzeit.client", "gleitzeit.limits", "gleitzeit.decisions"}


def version_tuple(text):
    return tuple(int(x) for x in re.match(r"(\d+)\.(\d+)\.(\d+)", text).groups())


def gleitzeit_imports():
    found = []
    base = tree_under_test.package_dir().parent
    for path in tree_under_test.python_files():          # the package under test; never an empty walk
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            modules = []
            if isinstance(node, ast.Import):
                modules = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                modules = [node.module] + [f"{node.module}.{a.name}" for a in node.names
                                           if node.module == "gleitzeit"]
            for m in modules:
                if m == "gleitzeit" or m.startswith("gleitzeit."):
                    found.append((path.relative_to(base).as_posix(), node.lineno, m))
    return found


# ---------------------------------------------------------------- the floor and the installed version


def test_the_floor_is_gleitzeit_0_6_0_and_says_it_is_the_tested_version():
    text = open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8").read()
    line = next(row for row in text.splitlines() if row.startswith("dependencies = "))
    assert '"gleitzeit>=0.6.0"' in line
    assert "0.6.0: the tested version" in line and "0.5.8" not in line
    assert not re.search(r"gleitzeit[<=>!~]=?\s*0\.5", text)


def test_the_installed_gleitzeit_meets_the_floor_and_offers_the_public_lookup():
    import gleitzeit
    import gleitzeit.client
    assert version_tuple(importlib.metadata.version("gleitzeit")) >= (0, 6, 0)
    assert version_tuple(gleitzeit.__version__) >= (0, 6, 0)
    assert "find_token" in gleitzeit.client.__all__ and callable(gleitzeit.client.find_token)


# ---------------------------------------------------------------- no internal module


def test_the_package_imports_gleitzeit_and_the_search_sees_it():
    found = gleitzeit_imports()
    assert len(found) >= 15 and {m for _, _, m in found} >= {"gleitzeit", "gleitzeit.client"}


def test_no_module_of_the_package_imports_a_gleitzeit_internal_module():
    internal = [f"{path}:{line} {module}" for path, line, module in gleitzeit_imports()
                if module not in PUBLIC and not any(module.startswith(p + ".") and p != "gleitzeit" for p in PUBLIC)]
    assert internal == []


def test_no_module_of_the_package_imports_gleitzeit_by_a_string():
    hits = []
    for path in tree_under_test.python_files():          # the package under test; never an empty walk
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in \
                    ("import_module", "__import__") and node.args and isinstance(node.args[0], ast.Constant) \
                    and str(node.args[0].value).startswith("gleitzeit"):
                hits.append((path.name, node.lineno))
    assert hits == []


# ---------------------------------------------------------------- the same behaviour


@pytest.fixture
def lookup(monkeypatch, tmp_path):
    """Gleitzeit's three sources, all in a temporary home; nothing of this machine is read."""
    monkeypatch.delenv("GLEITZEIT_API_TOKEN", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GLEITZEIT_TOKEN_FILE", str(tmp_path / "token-file"))
    return tmp_path


def test_the_token_of_the_environment_is_found_with_its_source(lookup, monkeypatch):
    from planspiel.studio import access
    monkeypatch.setenv("GLEITZEIT_API_TOKEN", "  from-the-environment ")
    assert access.gleitzeit_token() == ("from-the-environment", "$GLEITZEIT_API_TOKEN")


def test_the_token_of_the_token_file_is_found_with_its_path(lookup):
    from planspiel.studio import access
    (lookup / "token-file").write_text("from-the-file\n")
    assert access.gleitzeit_token() == ("from-the-file", str(lookup / "token-file"))


def test_without_a_token_the_lookup_names_the_file_it_looked_for(lookup):
    from planspiel.studio import access
    assert access.gleitzeit_token() == (None, str(lookup / "token-file"))


def test_the_lookup_is_gleitzeits_public_one_and_gives_what_the_internal_one_gave(lookup, monkeypatch):
    import gleitzeit.client
    from gleitzeit.core import api_token                      # the earlier route, for comparison only (test code)
    from planspiel.studio import access
    for prepare in (lambda: None, lambda: (lookup / "token-file").write_text("t-file"),
                    lambda: monkeypatch.setenv("GLEITZEIT_API_TOKEN", "t-env")):
        prepare()
        assert access.gleitzeit_token() == gleitzeit.client.find_token() == api_token.find_token()
    monkeypatch.setattr(gleitzeit.client, "find_token", lambda: ("through-the-public-name", "a test"))
    assert access.gleitzeit_token() == ("through-the-public-name", "a test")


def test_studio_starts_with_the_found_token_and_names_the_source_when_there_is_none(lookup, monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from starlette.testclient import TestClient
    from planspiel.studio.access import NoToken
    from planspiel.studio.app import create_app
    with pytest.raises(NoToken) as none:
        create_app([str(tmp_path)], workspace=str(tmp_path / "ws"))
    assert str(none.value) == (f"no Gleitzeit token ({lookup / 'token-file'}, or GLEITZEIT_API_TOKEN): Studio uses "
                               "Gleitzeit's single token - start `gleitzeit serve` once, or set GLEITZEIT_API_TOKEN")
    (lookup / "token-file").write_text("the-file-token")
    client = TestClient(create_app([str(tmp_path)], workspace=str(tmp_path / "ws")), base_url="http://127.0.0.1")
    own = {"origin": "http://127.0.0.1"}
    assert "error=1" in client.post("/login", data={"token": "another"}, headers=own,
                                    follow_redirects=False).headers["location"]
    assert client.post("/login", data={"token": "the-file-token"}, headers=own,
                       follow_redirects=False).headers["location"] == "/"


def test_a_lookup_that_fails_fails_loudly(lookup, monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    import gleitzeit.client
    from planspiel.studio import access
    from planspiel.studio.app import create_app

    def broken():
        raise PermissionError("the token file cannot be read")
    monkeypatch.setattr(gleitzeit.client, "find_token", broken)
    with pytest.raises(PermissionError, match="cannot be read"):
        access.gleitzeit_token()
    with pytest.raises(PermissionError, match="cannot be read"):
        create_app([str(tmp_path)], workspace=str(tmp_path / "ws"))
    monkeypatch.delattr(gleitzeit.client, "find_token")
    with pytest.raises(ImportError):                               # a Gleitzeit without the public name: no fallback
        access.gleitzeit_token()
