"""
Scripted policies (observation -> action) - the deterministic baselines that
make the machinery testable without a model, and the arms of the first
counterfactual comparison: MRI at once, MRI after 12 hours, no MRI.
"""

from typing import Callable, Dict


def _has(obs: Dict, what: str) -> bool:
    return any(r["what"] == what for r in obs["results"])


def _abscess(obs: Dict) -> bool:
    return any(r["what"] == "mri" and "epidural abscess" in r["report"] for r in obs["results"])


def _treated(obs: Dict, what: str) -> bool:
    return any(t["what"] == what for t in obs["treatments"])


def make(mri_delay_h: float = 0, mri: bool = True) -> Callable[[Dict], Dict]:
    """Labs first; antibiotics once CRP is high; an MRI after `mri_delay_h`
    (none if mri is False); a surgical consult once the MRI shows an abscess;
    otherwise reassess every 4 h."""
    def policy(obs: Dict) -> Dict:
        if not _has(obs, "labs") and "labs" not in obs["orders_pending"]:
            return {"action": "order_labs"}
        labs = next((r for r in obs["results"] if r["what"] == "labs"), None)
        if labs and labs["crp_mg_l"] > 50 and not _treated(obs, "antibiotics"):
            return {"action": "start_antibiotics"}
        if mri and not _has(obs, "mri") and "mri" not in obs["orders_pending"]:
            if obs["time_h"] >= mri_delay_h:
                return {"action": "order_mri"}
            return {"action": "wait", "hours": max(1, min(12, int(mri_delay_h - obs["time_h"] + 0.999)))}
        if _abscess(obs) and not _treated(obs, "surgical consult"):
            return {"action": "consult_surgery"}
        return {"action": "wait", "hours": 4}
    return policy


POLICIES = {
    "mri_now": make(mri_delay_h=0),
    "mri_12h": make(mri_delay_h=12),
    "no_mri": make(mri=False),
}


def resolve(spec: str, decision: int) -> Callable[[Dict], Dict]:
    """A policy by name - or a switching one, "A>B@k": policy A for decision
    moments 1..k, B from k+1 on. A full rerun with "A>B@k" is the counterfactual
    a branch from the checkpoint after decision k computes - the batch runner
    compares the two."""
    if ">" in spec:
        first, rest = spec.split(">", 1)
        then, at = rest.rsplit("@", 1)
        return POLICIES[first] if decision <= int(at) else POLICIES[then]
    return POLICIES[spec]
