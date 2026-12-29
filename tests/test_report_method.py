"""A saved report names the branch method it was recorded with - once, the same in every section - and none where no
branch was run. Through the public path (`python -m planspiel.report <checks.json> [--educational] --out ...`), in
both modes, on small neutral data: a historical replay report with and without interventions, a report without any
branch, a historical report with interventions and no efficiency entry (no method recorded), and current checkpoint
reports - with interventions, with no eligible pair and with withheld requests. Every number is kept."""
import asyncio
import copy
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from service_stand_in import ServiceRunner, causal  # noqa: E402
from test_checkpoint_correction import _experiment_run  # noqa: E402

from planspiel import report  # noqa: E402

BASE = Path(__file__).parent / "data" / "studio" / "ci-dataset" / "checks.json"

GROUP = {"agent": "treat_none", "after_decision": 2, "action": {"treat": True}, "decider": "p03",
         "world": {"patients": 4}, "metric": "adverse", "worlds": 3, "failed": 0, "not_eligible": 1, "rejected": 0,
         "applied": 2, "reasons": {}, "replaced_decisions": 2,
         "recipients": {"subjects": 2, "changed": 1, "mean_difference": -0.5},
         "peers": {"subjects": 6, "changed": 0, "mean_difference": 0.0},
         "system": {"subjects": 8, "changed": 1, "mean_difference": -0.125}}


def historical(interventions=False, efficiency=True):
    s = json.loads(BASE.read_text())
    assert s["efficiency"] and all("replay_branch" in e for e in s["efficiency"]) and "branching" not in s
    if not efficiency:
        s["efficiency"] = []
    if interventions:
        s["interventions"] = [copy.deepcopy(GROUP)]
    return s


def no_branch():
    s = json.loads(BASE.read_text())
    s["efficiency"] = []
    s.pop("interventions", None)
    s["checks"] = [c for c in s["checks"] if not c["check"].startswith(("E2", "E3"))]
    return s


def current(tmp, block=False):
    r = ServiceRunner(causal())
    if block:
        r.block.add("w02")                     # a run of the original not sealed: the pair is withheld
    _experiment_run(r, tmp)
    return json.loads((tmp / "checks.json").read_text())


def render(s, tmp, educational):
    src, out = tmp / "in.json", tmp / ("edu.md" if educational else "std.md")
    src.write_text(json.dumps(s))
    assert report.main([str(src), "--out", str(out)] + (["--educational"] if educational else [])) == 0
    assert json.loads(src.read_text()) == s                          # the saved result is not changed
    return out.read_text()


def rows(text, head):
    lines = text.splitlines()
    try:
        i = next(n for n, line in enumerate(lines) if line.startswith(head))
    except StopIteration:
        return []
    out = []
    for x in lines[i + 2:]:                   # the table's own rows: up to its first non-table line
        if not x.startswith("|"):
            break
        out.append(x)
    return out


@pytest.mark.parametrize("educational", [False, True])
@pytest.mark.parametrize("interventions", [False, True])
def test_a_historical_replay_report_names_replay_throughout(tmp_path, educational, interventions):
    s = historical(interventions)
    text = render(s, tmp_path, educational)
    assert "replay branch" in text and "Recorded with the replay method" in text
    assert "checkpoint" not in text and "global cut" not in text
    eff = rows(text, "| Depth | k | n |")
    assert len(eff) == len(s["efficiency"]) and eff[0].startswith(f"| {s['efficiency'][0]['depth']} |")
    if interventions:
        (row,) = rows(text, "| Agent | World |")
        assert "| 2 | p03 |" in row and "0 / 1 / 0 / 2" in row and "1 of 2 changed (as recorded: missing outcomes not separated), -0.5" in row \
            and "adverse: 1 of 8 changed (as recorded: missing outcomes not separated), -0.125" in row


@pytest.mark.parametrize("educational", [False, True])
def test_a_report_without_a_branch_claims_no_method(tmp_path, educational):
    text = render(no_branch(), tmp_path, educational)
    for word in ("checkpoint", "replay branch", "global cut", "| Depth | k | n |", "inherited moments"):
        assert word not in text, word


@pytest.mark.parametrize("educational", [False, True])
def test_interventions_without_a_recorded_method_say_so(tmp_path, educational):
    text = render(historical(interventions=True, efficiency=False), tmp_path, educational)
    # the saved check names stay as recorded ("E2 replay branch = ..."); no method is claimed in the report's text
    assert "checkpoint" not in text and "Recorded with the replay method" not in text
    assert "| Depth | k | n |" not in text
    assert "Over the applied worlds, the branch (its method is not recorded in this report)" in text
    assert len(rows(text, "| Agent | World |")) == 1


@pytest.mark.parametrize("educational", [False, True])
def test_a_current_report_names_the_checkpoint_method_throughout(tmp_path, educational):
    s = current(tmp_path)
    assert s["interventions"] and s["branching"]["method"]
    text = render(s, tmp_path, educational)
    assert "checkpoint branch" in text and "replay branch" not in text and "Recorded with the replay method" not in text
    assert "Over the applied worlds, the checkpoint branch" in text


@pytest.mark.parametrize("educational", [False, True])
def test_a_current_report_with_no_eligible_pair_shows_its_withheld_requests(tmp_path, educational):
    s = current(tmp_path, block=True)
    assert s["efficiency"][0]["n"] == 0 and s["branching"]["withheld"]
    text = render(s, tmp_path, educational)
    assert "checkpoint branch" in text and "replay branch" not in text
    (eff,) = rows(text, "| Depth | k | n |")
    assert eff.startswith("| 0.5 |") and "| 0 |" in eff
    w = s["branching"]["withheld"][0]
    assert "Requests not placed" in text and w["original"] in text
