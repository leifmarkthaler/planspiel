"""The package's version: stated once in the package and once in its metadata, and the same in both."""
import os
import re

import planspiel

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def test_the_package_states_version_0_5_5():
    assert planspiel.__version__ == "0.5.5"


def test_the_metadata_states_the_packages_version():
    text = open(os.path.join(ROOT, "pyproject.toml")).read()
    assert re.findall(r'(?m)^version = "([^"]+)"$', text) == [planspiel.__version__]
