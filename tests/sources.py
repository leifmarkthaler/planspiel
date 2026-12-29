"""A checkpoint's verified source for tests that build restored graphs directly (0.5.5, S5): the source
branch.source_from reads from a run whose recorded start is that checkpoint - admit's result with this code's
producer identity ("engine") beside the state. The real verification path, with the run's recorded start
simulated; it never stands in for a source a run did not record."""
from planspiel import branch
from planspiel.identity import engine_identity


def recorded(state, run="test-run"):
    return branch.source_from({"admit": {"state": state, "engine": engine_identity()}}, state, run)
