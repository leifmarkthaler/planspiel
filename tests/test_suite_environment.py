"""The suite's own rule for the numerical environment (tests/conftest.py): the test process's environment is
classified as a listed one, whatever machine the suite runs on; records keep the real versions; every other
environment is classified by the real function."""
import platform

from conftest import FIXED
from planspiel import identity, stats


def test_the_test_process_is_classified_as_the_fixed_listed_build():
    here = identity.environment()
    t = identity.numerical_tuple(here)
    assert {k: t[k] for k in stats.ENVIRONMENT_KEYS} == FIXED
    assert stats.environment_state([here], here)["status"] == "tested"


def test_what_is_recorded_stays_the_real_environment():
    import numpy
    import scipy
    here = identity.engine_identity()["environment"]
    assert here["python"] == platform.python_version()
    assert here["dependencies"]["numpy"] == numpy.__version__ and here["dependencies"]["scipy"] == scipy.__version__
    assert identity.numerical_tuple(here)["python_full"] == platform.python_version()


def test_another_environment_is_classified_as_it_is():
    other = {"python": "3.13.1", "platform": "Linux x86_64", "dependencies": {"numpy": "2.6.0", "scipy": "1.19.0"}}
    t = identity.numerical_tuple(other)
    assert (t["python"], t["numpy"], t["scipy"], t["system"], t["machine"]) == ("3.13", "2.6.0", "1.19.0", "Linux", "x86_64")
    assert stats.environment_state([other], identity.environment())["status"] == "untested"


def test_the_fixed_build_is_a_row_of_the_table():
    assert FIXED in [{k: r[k] for k in stats.ENVIRONMENT_KEYS} for r in stats.tested_environments()["rows"]]
