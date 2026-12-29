"""
Scripted policies (observation -> action) - the deterministic baselines that
make the machinery testable without a model, and the arms of the first
counterfactual comparison: Scan 2 at once, Scan 2 after 12 hours, no Scan 2.
"""

from typing import Callable, Dict


def _has(obs: Dict, what: str) -> bool:
    return any(r["what"] == what for r in obs["results"])


def _factor_b_shown(obs: Dict) -> bool:
    return any(r["what"] == "scan_2" and "with Factor B" in r["report"] for r in obs["results"])


def _treated(obs: Dict, what: str) -> bool:
    return any(t["what"] == what for t in obs["treatments"])


def make(scan_delay_h: float = 0, scan: bool = True) -> Callable[[Dict], Dict]:
    """Test 1 first; treatment A once marker 1 is high; Scan 2 after `scan_delay_h`
    (none if scan is False); procedure B requested once Scan 2 shows Factor B;
    otherwise reassess every 4 h."""
    def policy(obs: Dict) -> Dict:
        if not _has(obs, "test_1") and "test_1" not in obs["orders_pending"]:
            return {"action": "order_test_1"}
        test_1 = next((r for r in obs["results"] if r["what"] == "test_1"), None)
        if test_1 and test_1["marker_1"] > 50 and not _treated(obs, "treatment A"):
            return {"action": "start_treatment_a"}
        if scan and not _has(obs, "scan_2") and "scan_2" not in obs["orders_pending"]:
            if obs["time_h"] >= scan_delay_h:
                return {"action": "order_scan_2"}
            return {"action": "wait", "hours": max(1, min(12, int(scan_delay_h - obs["time_h"] + 0.999)))}
        if _factor_b_shown(obs) and not _treated(obs, "procedure B requested"):
            return {"action": "request_procedure_b"}
        return {"action": "wait", "hours": 4}
    return policy


POLICIES = {
    "scan_now": make(scan_delay_h=0),
    "scan_12h": make(scan_delay_h=12),
    "no_scan": make(scan=False),
}


def resolve(spec: str, decision: int) -> Callable[[Dict], Dict]:
    """A policy by name - or a switching one, "A>B@k": policy A for decision
    moments 1..k, B from k+1 on. A full rerun with "A>B@k" is the counterfactual
    a branch from the checkpoint after decision k computes - the batch runner
    compares the two. (scenarios.resolve for any scenario.)"""
    from . import load, resolve as resolve_any
    return resolve_any(load("illness_x"), spec, decision)
