"""An independent oracle for declarative_reference played by declared policies - written from the
model's specification and the documented key scheme (docs/scenarios.md, docs/random-streams.md), with
no Planspiel import: a check that the compiler, the declared policies and the kernel give what the
specification says, not merely what they computed before.

The model: subject i (p01, p02, ...) arrives at minute (i - 1) * 60; high_risk ~ Bernoulli(p_high),
drawn once at its start; the patient's decision at its start sets treated = treat and fires the outcome
30 minutes later; then adverse = 1[U < risk(high) * (treated_factor if treated else 1)].
Keys: u = first 8 bytes of SHA-256("keyed|" + canonical JSON [seed, "model:<mechanism>",
[subject, mechanism, opportunity, slot]]) / 2**64; opportunity "baseline" for a baseline, [minute, n]
for the n-th triggered update of that mechanism in a minute.
"""
import hashlib
import json
from typing import Dict

PARAMS = {"p_high": 0.5, "risk_low": 0.20, "risk_high": 0.40, "treated_factor": 0.5, "outcome_after_min": 30}
POLICIES = {"d_treat_all": lambda high: True, "d_treat_none": lambda high: False,
            "d_treat_high": lambda high: high}


def keyed(seed: int, stream: str, key) -> float:
    j = json.dumps([seed, stream, key], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return int.from_bytes(hashlib.sha256(b"keyed|" + j.encode("utf-8")).digest()[:8], "big") / 2 ** 64


def world(seed: int, patients: int, policy: str, params: Dict = None) -> Dict[str, Dict]:
    """{subject: {"high_risk", "treated", "adverse"}} - every subject's hidden truth at the end;
    `params`: the model's parameters set for this world (an experiment's parameters: axes)."""
    P = {**PARAMS, **(params or {})}
    out = {}
    for i in range(1, patients + 1):
        pid = f"p{i:02d}"
        start = (i - 1) * 60
        high = keyed(seed, "model:high_risk", [pid, "high_risk", "baseline", 0]) < P["p_high"]
        treated = POLICIES[policy](high)
        minute = start + P["outcome_after_min"]
        risk = (P["risk_high"] if high else P["risk_low"]) * (P["treated_factor"] if treated else 1)
        u = keyed(seed, "model:adverse", [pid, "adverse", [minute, 0], 0])
        out[pid] = {"high_risk": high, "treated": treated, "adverse": u < risk}
    return out
