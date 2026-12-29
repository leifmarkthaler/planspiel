"""The package tree the tests read, and where the documentation is (a test helper, not part of the package).

In a checkout the tests read src/planspiel. In an installed check (ci/installed-check.sh sets
PLANSPIEL_INSTALLED_CHECK=1) they read the installed planspiel distribution, which must also be the planspiel the
test process imported. The export of the release's tag must then hold no second importable source tree. Either way
a scan must see the intended package: a scan over nothing proves nothing. Documentation is read relative to the
tests' root (the checkout, or the export), never relative to the package.
"""
import importlib.metadata
import os
from pathlib import Path

ENV = "PLANSPIEL_INSTALLED_CHECK"
ROOT = Path(__file__).resolve().parent.parent.parent          # tests/reference/ -> the checkout or the export
# modules every scan of the package must see
INTENDED = ("__init__.py", "core.py", "stats.py", "analysis.py", "identity.py", "experiment.py")


def installed():
    return os.environ.get(ENV) == "1"


def distribution_dir():
    """The folder of the installed planspiel distribution, by its own file list."""
    dist = importlib.metadata.distribution("planspiel")
    listed = {str(f).replace(os.sep, "/") for f in (dist.files or [])}
    if "planspiel/__init__.py" not in listed:
        raise AssertionError("the installed planspiel distribution does not list planspiel/__init__.py")
    return Path(dist.locate_file("planspiel/__init__.py")).resolve().parent


def package_dir(root=None, installed_mode=None):
    """The planspiel folder the tests read; AssertionError when it is not the package under test."""
    root = Path(root).resolve() if root is not None else ROOT
    mode = installed() if installed_mode is None else installed_mode
    copy = root / "src" / "planspiel"
    if not mode:
        if not copy.is_dir():
            raise AssertionError(f"no source tree at {copy}: a checkout's tests read src/planspiel "
                                 f"(an installed check sets {ENV}=1)")
        return copy.resolve()
    if copy.exists():
        raise AssertionError(f"a second importable source tree at {copy}: an installed check reads the installed "
                             "distribution only")
    found = distribution_dir()
    if found == root or root in found.parents:
        raise AssertionError(f"the installed distribution at {found} lies inside the tests' root {root}")
    import planspiel
    imported = Path(planspiel.__file__).resolve().parent
    if imported != found:
        raise AssertionError(f"planspiel is imported from {imported}, the installed distribution is at {found}")
    return found


def files(suffixes, folder=None):
    """Every file of the package (or of `folder`) with one of the suffixes, sorted; never an empty list."""
    base = Path(folder) if folder is not None else package_dir()
    found = sorted(p for p in base.rglob("*")
                   if p.is_file() and p.suffix in suffixes and "__pycache__" not in p.relative_to(base).parts)
    if not found:
        raise AssertionError(f"no {'/'.join(suffixes)} file under {base}: a scan over nothing proves nothing")
    return found


def python_files(suffixes=(".py",), folder=None):
    """files(), checked to hold the intended modules - the planspiel package, not some other tree."""
    base = Path(folder) if folder is not None else package_dir()
    found = files(suffixes, base)
    names = {p.relative_to(base).as_posix() for p in found}
    missing = [n for n in INTENDED if n not in names]
    if missing:
        raise AssertionError(f"{base} is not the planspiel package: no {', '.join(missing)}")
    return found


def doc(*parts):
    """A documentation file, relative to the tests' root - as the tests spell that root (not resolved: on macOS
    /tmp is a link to /private/tmp)."""
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(os.path.dirname(os.path.dirname(here)), "docs", *parts)
