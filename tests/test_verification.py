"""E6 and source verification (0.4.1, after the independent audit): Gleitzeit's
history endpoint answers two things - the history's graph and the run's
evidence against its seals - and a run is verified only when both are. Pending
evidence is polled for, within a bound; nothing is ever taken for verified by
default."""
import asyncio

import pytest

from planspiel import branch
from planspiel.branch import classify, verification_counts, verification_problem, verify_runs

GOOD = {"verified": True, "version": 1, "state": "verified", "chain_verified": True, "anchored": True, "deep": False}


def answer(graph=True, evidence=GOOD, problems=()):
    r = {"verified": graph, "problems": list(problems), "versions": [{}, {}]}
    if evidence is not None:
        r["evidence"] = evidence
    return r


@pytest.mark.parametrize("response,status,verified", [
    (answer(), "verified", True),
    (answer(evidence={"verified": False, "changed": ["(the run)", "b"], "problems": []}), "mismatch", False),
    (answer(graph=False, problems=["commit 2: its hash"]), "verified", False),                # graph fails alone
    (answer(evidence={"verified": None, "reason": "not sealed yet", "state": "unsealed"}), "pending", False),
    (answer(evidence=None), "unavailable", False),                                         # a legacy server
])
def test_graph_and_evidence_are_kept_apart(response, status, verified):
    r = classify(response, deep=False)
    assert r["evidence"]["status"] == status and r["verified"] is verified
    assert r["graph"]["verified"] is response["verified"] and r["versions"] == 2


def test_a_deep_check_asked_for_but_answered_shallow_is_not_verified():
    r = classify(answer(), deep=True)
    assert not r["verified"] and r["evidence"]["status"] == "unavailable"
    assert classify(answer(evidence={**GOOD, "deep": True}), deep=True)["verified"]


def test_the_verdicts_say_why():
    assert verification_problem("w", classify(answer(), False)) is None
    assert "graph" in verification_problem("w", classify(answer(graph=False, problems=["x"]), False))
    assert "(the run), b" in verification_problem(
        "w", classify(answer(evidence={"verified": False, "changed": ["(the run)", "b"]}), False))
    assert "unavailable" in verification_problem("w", classify(answer(evidence=None), False))


def fake(monkeypatch, answers):
    """history() answering from a list per run (the last repeats); counts the calls."""
    calls = {}

    async def history(wid, deep=False):
        calls[wid] = calls.get(wid, 0) + 1
        seq = answers[wid]
        r = seq[min(calls[wid], len(seq)) - 1]
        if isinstance(r, Exception):
            raise r
        return classify(r, deep)
    monkeypatch.setattr(branch, "history", history)
    return calls


def test_pending_evidence_is_asked_again_until_sealed(monkeypatch):
    pending = answer(evidence={"verified": None, "reason": "not sealed yet"})
    calls = fake(monkeypatch, {"a": [pending, pending, answer()], "b": [answer()]})
    out = asyncio.run(verify_runs(["a", "b"], timeout_s=5, every_s=0.01))
    assert out["a"]["verified"] and out["b"]["verified"] and calls == {"a": 3, "b": 1}


def test_evidence_still_pending_at_the_bound_is_reported_pending(monkeypatch):
    calls = fake(monkeypatch, {"a": [answer(evidence={"verified": None, "reason": "not sealed yet"})]})
    out = asyncio.run(verify_runs(["a"], timeout_s=0.05, every_s=0.01))
    assert out["a"]["evidence"]["status"] == "pending" and out["a"]["evidence"]["timeout"] == 0.05
    assert not out["a"]["verified"] and calls["a"] >= 2
    assert "pending" in verification_problem("a", out["a"])


def test_an_unreachable_api_is_unavailable_never_verified(monkeypatch):
    fake(monkeypatch, {"a": [ConnectionError("refused")]})
    out = asyncio.run(verify_runs(["a"], timeout_s=0))
    assert out["a"]["evidence"]["status"] == "unavailable" and "refused" in out["a"]["evidence"]["reason"]
    assert not out["a"]["verified"]


def test_a_read_error_is_asked_again_and_named_if_it_stays(monkeypatch):
    """Gleitzeit 0.5.7 re-reads every record when it verifies: several long histories at once
    exceeded the client's 30 s - aiohttp's TimeoutError has no message ("no detail" before)."""
    calls = fake(monkeypatch, {"a": [TimeoutError(), answer()], "b": [TimeoutError()]})
    out = asyncio.run(verify_runs(["a", "b"], timeout_s=0.05, every_s=0.01))
    assert out["a"]["verified"] and calls["a"] == 2                       # transient: verified on retry
    assert not out["b"]["verified"] and calls["b"] >= 2
    assert verification_problem("b", out["b"]) == "b: not verified - reading the history failed: TimeoutError"


def test_counts_per_status():
    results = {"a": classify(answer(), False), "b": classify(answer(graph=False), False),
               "c": classify(answer(evidence={"verified": False, "changed": ["x"]}), False),
               "d": classify(answer(evidence=None), False)}
    c = verification_counts(results)
    assert (c["runs"], c["verified"], c["graph_not_verified"], c["evidence_mismatch"], c["evidence_unavailable"]) \
        == (4, 1, 1, 1, 1)


def test_history_without_a_deep_capable_client_does_not_claim_deep(monkeypatch):
    class Client:
        def __init__(self, url, timeout=None):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get_workflow_history(self, workflow_id, verify=False):         # 0.5.6: no deep
            return answer()
    monkeypatch.setattr(branch, "GleitzeitClient", Client)
    shallow = asyncio.run(branch.history("w"))
    deep = asyncio.run(branch.history("w", deep=True))
    assert shallow["verified"] and shallow["evidence"]["depth"] == "shallow"
    assert not deep["verified"] and "deep verification needs" in deep["evidence"]["reason"]
