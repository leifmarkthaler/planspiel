"""One fixture for the whole suite: the numerical environment of the test process is classified as a listed one.

Since 0.5.5 a comparison is confirmatory only when the environment of its worlds and of the analysis is a tested
combination (planspiel/tested_environments.json). Most worlds in the suite are made by the test process itself,
so without this a test's state would depend on the machine it runs on - a NumPy patch release, or a platform that
is not listed yet. `identity.numerical_tuple` is the one function that classifies an environment; here it
returns a fixed listed tuple for the test process's own environment and is unchanged for every other (a record
written elsewhere, a tuple a test builds). Records keep the real versions.

A test marked `real_environment` gets the real function (tests/test_numerical_environment.py)."""
import pytest

FIXED = {"python": "3.12", "numpy": "2.5.5", "scipy": "1.18.1", "system": "Darwin", "machine": "arm64"}


@pytest.fixture(autouse=True)
def listed_environment(request, monkeypatch):
    if request.node.get_closest_marker("real_environment"):
        yield
        return
    from planspiel import identity
    real, own = identity.numerical_tuple, identity.environment()

    def fixed(environment):
        found = real(environment)
        return {**found, **FIXED} if environment == own else found
    monkeypatch.setattr(identity, "numerical_tuple", fixed)
    yield


def pytest_report_header(config):
    """The real build's status, since the fixture below keeps it out of every test's state: whether this machine's
    numerical environment is a row of the table, is not, or is known incompatible."""
    from planspiel import identity, stats
    here = identity.environment()
    t = identity.numerical_tuple(here)
    try:
        status = stats.environment_state([here], here)["status"]
    except stats.EnvironmentIncompatible:
        status = "KNOWN INCOMPATIBLE"
    return [f"planspiel numerical environment: python {t['python_full']}, numpy {t['numpy']}, scipy {t['scipy']}, "
            f"{t['system']} {t['machine']}: {status} (the suite classifies its own environment as "
            f"{', '.join(f'{k} {v}' for k, v in FIXED.items())}; tests marked real_environment use the real one)"]
