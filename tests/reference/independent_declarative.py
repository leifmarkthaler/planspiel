"""An independent oracle for declarative_reference under the sampling kernel. Written from the
model's specification and the address scheme of docs/random-streams.md, with NO Planspiel import; the hash is
tests/reference/independent_k1.py.

The model: subject i (p01, p02, ...) arrives at minute (i - 1) * 60; high_risk ~ Bernoulli(p_high), drawn once at its
start; the patient's decision at its start sets treated = treat and fires the outcome 30 minutes later; then
adverse = 1[U < risk(high) * (treated_factor if treated else 1)].

Addresses: every random call of an expression draws at
    "planspiel-internal|2|" + J([seed, "model:<mechanism>", "expr", <function>, [subject, mechanism, opportunity],
                                  site, 0])
with the K1 uniform; the opportunity is "baseline" for a baseline and [minute, n] for the n-th triggered update of
that mechanism in a minute; the site is the position of the call in its expression (both expressions here have one
random call: site 0). high_risk is `bernoulli(p_high)`; the disturbance of adverse is `uniform(0, 1)`.

"""
from typing import Dict

import independent_k1 as k

PARAMS = {"p_high": 0.5, "risk_low": 0.20, "risk_high": 0.40, "treated_factor": 0.5, "outcome_after_min": 30}
POLICIES = {"d_treat_all": lambda high: True, "d_treat_none": lambda high: False,
            "d_treat_high": lambda high: high}


def _world(seed: int, patients: int, policy: str, params, high_risk, disturbance) -> Dict[str, Dict]:
    P = {**PARAMS, **(params or {})}
    out = {}
    for i in range(1, patients + 1):
        pid = f"p{i:02d}"
        start = (i - 1) * 60
        high = high_risk(pid) < P["p_high"]
        treated = POLICIES[policy](high)
        minute = start + P["outcome_after_min"]
        risk = (P["risk_high"] if high else P["risk_low"]) * (P["treated_factor"] if treated else 1)
        out[pid] = {"high_risk": high, "treated": treated, "adverse": disturbance(pid, minute) < risk}
    return out


def world(seed: int, patients: int, policy: str, params: Dict = None) -> Dict[str, Dict]:
    """{subject: {"high_risk", "treated", "adverse"}} - every subject's hidden truth at the end."""
    return _world(seed, patients, policy, params,
                  lambda pid: k.internal(seed, "model:high_risk", "expr", "bernoulli", [pid, "high_risk", "baseline"], 0),
                  lambda pid, minute: k.internal(seed, "model:adverse", "expr", "uniform", [pid, "adverse", [minute, 0]], 0))
