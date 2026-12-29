"""Model decisions, attempts and provider requests are told apart (0.5.5, S4b follow-up, item 4). The bound gives:

    model_decisions_at_most   logical model decisions - each map's declared keys over jobs, runs and moments
    model_attempts_at_most    conditional: the attempts those decisions' model tasks may make under Gleitzeit's
                              default retry policy (3 per task: 1 + 2 retries) - a task's or workflow's retry
                              settings at runtime can change it
    provider_requests_at_most "unknown", with the reason - an attempt can send more than one HTTP request (a
                              redirect), delivery is at-least-once, retries are configurable - or 0 for a plan
                              with no model at all
    metadata_requests         not bounded (model metadata, apart from inference)

Studio's plan and approval say which quantity is bounded, which conditional, which unknown - never "at most unknown".
Earlier tests that equated model decisions with provider requests are superseded (test_execution_bound,
test_role_scoped_names, test_execution_bound_keys)."""
import html
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))
from planspiel.experiment import Experiment, execution_bound  # noqa: E402


def two_reviewers(**kw):
    return Experiment(name="r", scenario="audit_team", seeds=[3], worlds={"patients": [1]}, agents=["ollama:choice-a"],
                      max_runs=1, max_moments=1, **kw)


def test_decisions_attempts_and_requests():
    b = execution_bound(two_reviewers())
    assert b["model_decisions_at_most"] == 2
    assert b["model_attempts_at_most"] == 2 * 3 and "3 attempts" in b["attempts_assumption"]
    assert "retry" in b["attempts_assumption"] and "conditional" in b["attempts_assumption"]
    assert b["provider_requests_at_most"] == "unknown"
    assert all(x in b["provider_requests_reason"] for x in ("redirect", "at-least-once", "retr"))
    assert b["metadata_requests"].startswith("not bounded")
    assert b["logical_decisions_at_most"] == 2


def test_a_provider_free_plan_is_zero():
    b = execution_bound(Experiment(name="r", scenario="illness_x", seeds=[1], agents=["scan_now", "no_scan"]))
    assert (b["model_decisions_at_most"], b["model_attempts_at_most"], b["provider_requests_at_most"]) == (0, 0, 0)


def test_unknown_stays_unknown_for_informants():
    b = execution_bound(Experiment(name="r", scenario="triage_desk", seeds=[0], worlds={"patients": [2]},
                                   role="triage", agents=["ollama:m"], cast={"doctor": "ollama:m"}))
    assert b["provider_requests_at_most"] == "unknown" and b["model_attempts_at_most"] == "unknown"


def test_the_counts_hold_across_branches_and_reruns():
    e = Experiment(name="r", scenario="roles_world_together", seeds=[1], worlds={"subjects": [2]}, role="doctor",
                   agents=["first", "second"], cast={"triage": "ollama:choice-a"},
                   branching={"of_agents": ["first"], "depths": [0.5], "alternatives": ["second"]},
                   max_runs=1, max_moments=2)
    b = execution_bound(e)
    assert b["model_decisions_at_most"] == 6 * 2 and b["model_attempts_at_most"] == 6 * 2 * 3
    assert b["provider_requests_at_most"] == "unknown"


# ---------------------------------------------------------------- Studio: the plan and both approvals

from test_settings_sources import MODEL, save, studio  # noqa: E402,F401
from planspiel.studio import execution  # noqa: E402


def text(page):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))


def test_studio_says_what_is_bounded(studio):
    c, ws, draft, launcher = studio
    revision = save(c, draft, "", 1)
    r = c.post(f"/drafts/{draft}/snapshot", data={"revision": str(revision)})
    h = r.headers["HX-Redirect"].rsplit("/", 1)[1]
    snap = ws.snapshot(h)
    for kind in ("preview", "run"):
        p = execution.plan(snap, kind)
        assert p["model_decisions_at_most"] >= 1 and p["model_attempts_at_most"] == 3 * p["model_decisions_at_most"]
        assert p["provider_requests_at_most"] == "unknown" and p["provider_requests_reason"]
        assert "3 attempts" in p["attempts_assumption"]
    page = text(c.get(f"/snapshots/{h}").text)
    assert "Model decisions, at most" in page and "Model-call attempts, at most" in page and "conditional" in page
    assert "Provider requests" in page and "not bounded" in page and "at most unknown" not in page
    assert "model calls" not in page.lower().replace("model-call", "")
    raw = c.get(f"/snapshots/{h}").text
    for kind in ("preview", "run"):
        digest = re.search(rf'name="kind" value="{kind}">\s*<input type="hidden" name="plan_digest" value="([^"]+)"',
                           raw).group(1)
        bad = c.post(f"/snapshots/{h}/approve", data={"kind": kind, "plan_digest": "sha256:" + "0" * 64})
        assert "no longer the one" in text(bad.text)                       # the digest guard
        ok = text(c.post(f"/snapshots/{h}/approve", data={"kind": kind, "plan_digest": digest}).text)
        assert "model decisions" in ok and "attempts" in ok and "conditional" in ok
        assert "provider requests not bounded" in ok and "at most unknown" not in ok
        a = ws.approval(re.search(r"/approvals/([0-9a-f]{32})/start", c.post(
            f"/snapshots/{h}/approve", data={"kind": kind, "plan_digest": digest}).text).group(1))
        assert a["plan"]["attempts_assumption"] and a["plan"]["provider_requests_reason"]
    assert launcher.calls == []
