"""Decision provenance for records made by core.step in tests, as workflow.advance records it: per decider, a
forced decision (the spec's action at an intervention's moment, with the supplied action) or a scripted one."""
import json

from planspiel.scenarios import FORCED, effective


def annotate(record, spec, actions, engine=None):
    """`engine`: the scenario module (for each key's role); without it the single-role default "patient"."""
    from planspiel import core
    n = record["decision"]
    agents = {}
    for actor in record["decided"]:
        role = core.who(actor, engine)["role"] if engine is not None else "patient"
        role_spec = spec.get(role) if isinstance(spec, dict) else spec          # a cast: the key's role's agent
        resolved = effective(role_spec, n, actor) if isinstance(role_spec, str) else None
        if isinstance(resolved, str) and resolved.startswith(FORCED):
            agents[actor] = {"kind": "forced", "agent": "forced", "action": json.loads(resolved[len(FORCED):])}
        else:
            agents[actor] = {"kind": "scripted", "agent": "scripted", "policy": resolved}
        invalid = record["invalid_actions"].get(actor)
        agents[actor].update(actor=actor, role=role, moment=n, observation_sha256="sha256:not-observed-in-this-fake",
                             applied_action=record["applied_actions"].get(actor),
                             # the four adjudication fields, as advance records them for a script or a forced action
                             proposal=None, adjudication_input=record["proposed_actions"].get(actor),
                             reason={"stage": "domain" if invalid is not None else None, "scenario": invalid,
                                     "rejection": None})
    record["agents"] = agents
    return record


def due_list(record):
    """The moment's due list as the due task records it: each key with its effective agent - the policy, or the forced
    action "do:<action>" (scenarios.effective), as the annotated provenance names it."""
    out = []
    for actor in record["decided"]:
        p = record["agents"][actor]
        agent = (FORCED + json.dumps(p["action"], sort_keys=True)) if p.get("kind") == "forced" else p.get("policy")
        out.append({"actor": actor, "agent": agent})
    return out
