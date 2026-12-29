"""planned is read once (0.5.5, S4 correction 3, item 3). The casts are collected once - a list's or tuple's own
contents, not whatever a subclass's iteration yields - and that one collection is validated, checked for the call's
own models and used for eligibility. Other containers (a generator, an iterator, a set, a mapping) are refused: a
one-shot iterator cannot be read once to check and again to use."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, core, workflow  # noqa: E402
from planspiel.scenarios import load  # noqa: E402

CAST = "roles_world_cast"
S = {"triage": "first", "doctor": "first"}
MODEL = {"triage": "first", "doctor": "ollama:other"}
INVALID = {"triage": "vllm:x", "doctor": "ollama:other"}
OPTIONS = {"ollama:other": {"seed": 1}}


class Changing(list):
    """Its contents are scripted casts; every iteration after the first yields one more cast."""
    def __init__(self, items, extra):
        super().__init__(items)
        self.extra, self.reads = extra, 0

    def __iter__(self):
        self.reads += 1
        return iter(list.copy(self) + ([self.extra] if self.reads > 1 else []))


def graphs(planned):
    st = load(CAST).initial_state(1, subjects=1)
    return {"initial": lambda: workflow.encounter.to_dict(1, S, scenario=CAST, world={"subjects": 1}, options=OPTIONS,
                                                          planned=planned),
            "restored": lambda: branch.encounter_from.to_dict(st, S, "p", 0, core.digest(st), scenario=CAST,
                                                              options=OPTIONS, planned=planned, source=recorded(st, "p"))}


@pytest.mark.parametrize("path", ["initial", "restored"])
@pytest.mark.parametrize("extra", [MODEL, INVALID], ids=["valid-later-cast", "invalid-later-cast"])
def test_a_later_cast_never_contributes(path, extra):
    with pytest.raises(ValueError) as e:
        graphs(Changing([S], extra))[path]()
    assert "options['ollama:other']" in str(e.value), str(e.value)       # only the scripted casts counted


@pytest.mark.parametrize("path", ["initial", "restored"])
@pytest.mark.parametrize("planned", [iter([S, MODEL]), (c for c in [S, MODEL]), {"a": S}, frozenset()],
                         ids=["iterator", "generator", "mapping", "set"])
def test_other_containers_are_refused(path, planned):
    with pytest.raises(ValueError, match="planned: a list or tuple of casts"):
        graphs(planned)[path]()


@pytest.mark.parametrize("path", ["initial", "restored"])
@pytest.mark.parametrize("planned", [[S, MODEL], (S, MODEL)], ids=["list", "tuple"])
def test_lists_and_tuples_with_a_genuine_alternative(path, planned):
    graphs(planned)[path]()


@pytest.mark.parametrize("path", ["initial", "restored"])
def test_indexed_refusals_are_kept(path):
    with pytest.raises(ValueError, match=r"planned\[1\]"):
        graphs([S, INVALID])[path]()
