"""Independent oracles for the two causal references - written from their frozen specifications
(docs/validation/causal-reference-spec.md, causal-reference-shared-spec.md), importing nothing from
Planspiel: not the keyed draws (core.keyed), not the risk function, not the policies, not the agent-spec
parser (scenarios.effective / intervention). Shared with the production code are only the immutable
inputs named by the specifications: variable names ("baseline_x", "outcome_u"), patient ids ("p01"),
the policy names and the agent-spec syntax.

    keyed(seed, variable, key)              spec section 2: SHA-256(b"keyed|" + J([s, variable, key])) -> K1: (2m + 1) / 2^53, m = the first 8 bytes >> 12
    causal(seed, patients, agent)           {pid: {high_risk, treated, adverse}}
    shared(seed, pairs, slots, agent)       {pid: {high_risk, requested, treated, adverse}}
"""
import hashlib
import json
from typing import Dict, Optional

P_HIGH = 0.5
# p(t, X) of both specifications: (treated, high) -> risk
RISK = {(False, False): 0.20, (False, True): 0.40, (True, False): 0.10, (True, True): 0.20}
RULES = {"treat_none": lambda high: False, "treat_all": lambda high: True, "treat_high": lambda high: high}


def keyed(seed: int, variable: str, key) -> float:
    j = json.dumps([seed, variable, key], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    m = int.from_bytes(hashlib.sha256(b"keyed|" + j.encode("utf-8")).digest()[:8], "big") >> 12
    return (2 * m + 1) / 2 ** 53          # K1: the middle of the bin, in this file's own code


def decide(agent: str, moment: int, pid: str, high: bool) -> bool:
    """The agent spec's request at decision `moment` for the decider `pid`, from its documented
    semantics: a policy name; a switch "A>B@k" (A for moments 1..k, B after); an intervention
    "A!k=<json>" or "A!k|<decider>=<json>" (the given action at moment k + 1 - for that decider only,
    if named - and A everywhere else)."""
    if "!" in agent:
        base, rest = agent.split("!", 1)
        head, action = rest.split("=", 1)
        k, _, decider = head.partition("|")
        if moment == int(k) + 1 and (not decider or decider == pid):
            return bool(json.loads(action).get("treat"))
        return decide(base, moment, pid, high)
    if ">" in agent:
        first, rest = agent.split(">", 1)
        then, k = rest.rsplit("@", 1)
        return decide(first if moment <= int(k) else then, moment, pid, high)
    return RULES[agent](high)


def _pid(i: int) -> str:
    return f"p{i:02d}"


def causal(seed: int, patients: int, agent: str) -> Dict[str, Dict]:
    out = {}
    for i in range(1, patients + 1):                        # patient i decides at moment i
        pid = _pid(i)
        high = keyed(seed, "baseline_x", pid) < P_HIGH
        t = decide(agent, i, pid, high)
        out[pid] = {"high_risk": high, "treated": t, "adverse": keyed(seed, "outcome_u", pid) < RISK[(t, high)]}
    return out


def shared(seed: int, pairs: int, slots: int, agent: str) -> Dict[str, Dict]:
    out = {}
    for j in range(1, pairs + 1):
        taken: Optional[bool] = None
        for position, i in ((0, 2 * j - 1), (1, 2 * j)):    # moments 2j - 1 and 2j
            pid = _pid(i)
            high = keyed(seed, "baseline_x", pid) < P_HIGH
            a = decide(agent, i, pid, high)
            t = a if (position == 0 or slots >= 2) else a and not taken
            if position == 0:
                taken = t
            out[pid] = {"high_risk": high, "requested": a, "treated": t,
                        "adverse": keyed(seed, "outcome_u", pid) < RISK[(t, high)]}
    return out
