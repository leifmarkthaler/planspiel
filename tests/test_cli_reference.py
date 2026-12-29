"""Every command line option of every Planspiel command is in docs/cli.md - a
new option is not done until it is referenced."""

import os
import re
import subprocess
import sys

import pytest

DOC = open(os.path.join(os.path.dirname(__file__), "..", "docs", "cli.md")).read()
COMMANDS = [["planspiel.checks"], ["planspiel.experiment"], ["planspiel.validation"], ["planspiel.validation3"], ["planspiel.conditions"], ["planspiel.leakage"],
            ["planspiel.workflow"], ["planspiel.branch"], ["planspiel.dataset", "export"],
            ["planspiel.dataset", "download"], ["planspiel.report"], ["planspiel.studio"], ["planspiel.verify"],
            ["planspiel.temporal"]]


@pytest.mark.parametrize("command", COMMANDS, ids=" ".join)
def test_every_option_is_in_the_reference(command):
    out = subprocess.run([sys.executable, "-m", *command, "--help"], capture_output=True, text=True, check=True).stdout
    options = sorted(set(re.findall(r"--[a-z][a-z-]+", out)) - {"--help"})
    assert options, out
    assert f"python -m {' '.join(command)}" in DOC
    assert not [o for o in options if f"`{o}" not in DOC]
