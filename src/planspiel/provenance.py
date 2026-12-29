"""
Decision provenance (0.5.5) - what a transition record says of each decision it applies, and the checks that
can be made of it without another reader or another model call.

Every decision (record["agents"][actor]) carries:
    actor, role, moment          the decision key, its role, the decision moment
    kind                         "model", "scripted" or "forced"
    observation_sha256           the digest of the observation the actor saw (core.digest)
    applied_action               the action the engine applied (set by the step)
    checked                      what the step verified before it drew (observation, prompt)
A model decision, besides, binds Gleitzeit's record of it - never a copy of the answer:
    decision_id, task            Gleitzeit's decision id (run/task) and the actual decision task
    model                        the producer: provider, endpoint, model, identity, reported model, response id
    prompt_sha256, form_sha256   Gleitzeit's hashes (UTF-8 of the prompt; the schema form)
    proposal, status, rejection, reader, readings, readers_agree   the governing outcome and both readings
    answer                       Gleitzeit's original and derived hashes, original length, transformations,
                                 "transformed" - a decision whose answer a handler transformed is marked
    settings                     the role's resolved settings and where each came from (planspiel.settings)
A scripted decision: its policy. A forced one (an intervention's moment): the supplied action.

    scripted(item, agent, action) / model(item, decision, settings)   built in the decision's own task
    checked_decisions(previous, engine, decisions)                     the step's check, before it draws
    binding_problems(runs, records)    each model decision against its actual task: "verified", "mismatch: ..."
                                       or "unavailable: ..." (the full offline verifier is planspiel.verify)
    transformations_by_model(records)  per model: decisions, transformed, rejected, rejected_transformed
"""
import hashlib
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

FORCED = "do:"                      # planspiel.scenarios.FORCED: an agent that answers with a given action


def _common(item: Dict, kind: str) -> Dict[str, Any]:
    from planspiel import core
    return {"actor": item["actor"], "role": item.get("role"), "moment": item.get("decision"), "kind": kind,
            "observation_sha256": core.digest(item.get("observation"))}


def scripted(item: Dict, agent: str, action: Any) -> Dict[str, Any]:
    """A scripted decision's provenance - or a forced one's, at an intervention's moment ("do:<action>")."""
    if isinstance(agent, str) and agent.startswith(FORCED):
        return {**_common(item, "forced"), "action": action}
    return {**_common(item, "scripted"), "policy": agent}


def model(item: Dict, decision: Dict, settings: Optional[Dict] = None) -> Dict[str, Any]:
    """A model decision's provenance, from Gleitzeit's decision record as the map item's task received it."""
    decision = decision or {}
    did = decision.get("decision_id")
    hashes = decision.get("hashes") or {}
    answer = decision.get("answer") or {}
    out = {**_common(item, "model"), "decision_id": did,
           "task": did.split("/", 1)[1] if isinstance(did, str) and "/" in did else None,
           "model": {k: (decision.get("model") or {}).get(k) for k in
                     ("provider", "endpoint", "model", "identity", "reported_model", "response_id")},
           "prompt_sha256": hashes.get("prompt_sha256"), "form_sha256": hashes.get("schema_sha256"),
           "proposal": decision.get("proposal"), "status": decision.get("status"),
           "rejection": decision.get("rejection"), "reader": decision.get("reader"),
           "readings": decision.get("readings"), "readers_agree": decision.get("readers_agree"),
           "answer": {"original_sha256": answer.get("original_sha256", hashes.get("answer_sha256")),
                      "original_chars": answer.get("original_chars", decision.get("answer_chars")),
                      "derived_sha256": answer.get("derived_sha256", hashes.get("derived_sha256")),
                      "transformations": list(answer.get("transformations") or []),
                      "transformed": bool(answer.get("transformed") or answer.get("transformations")),
                      "state": answer.get("state")}}
    if settings is not None:
        out["settings"] = settings
    return out


def request_text(engine, item: Dict) -> str:
    """The model agent's request for `item` - the scenario's prompt() of the item's observation, and the answer
    format of its declared form (the text the prompt task sends; the step rebuilds it the same way)."""
    situation = (engine.prompt(item["observation"], item["role"]) if hasattr(engine, "ROLES")
                 else engine.prompt(item["observation"]))
    return situation + ("\n\n" + item["answer"]["format"] if item.get("answer") else "")


def join(previous: Dict, engine, parts: List, roles: Optional[List] = None) -> List[Dict]:
    """The moment's decision records joined to the pre-step state, before anything is reduced to actions (0.5.5):
    the expected keys are the pre-step state's pending keys - not the lists checked; exactly one record per key, each
    with provenance whose actor is the record's, whose role is the key's role and its map's (`roles`: each list's
    role, None for a map shared by every role) and whose moment is the step's (the observation digest is then
    recomputed from the pre-step state by checked_decisions, before the step). A missing, duplicate, extra, swapped, stale or unbound record: ValueError ("Planspiel
    adjudication refusal: ...") - the step is not taken, the pre-step state stays the last verified boundary. A
    role with nobody due contributes an empty list. Returns the records in the pre-step state's key order."""
    from planspiel import core
    state = previous["state"]
    moment = state["decisions"] + 1
    expected = list(state["pending"])
    lists = parts if (roles is not None or any(isinstance(x, list) for x in parts)) else [parts]
    lists = [x if isinstance(x, list) else [x] for x in lists]
    if roles is not None and len(roles) != len(lists):
        raise ValueError(f"Planspiel adjudication refusal: {len(lists)} decision lists for {len(roles)} maps")
    seen: Dict[str, Dict] = {}

    def refuse(why):
        raise ValueError(f"Planspiel adjudication refusal at decision {moment}: {why} - the step is not taken")
    for i, records in enumerate(lists):
        map_role = roles[i] if roles is not None else None
        for d in records:
            if not isinstance(d, dict) or not isinstance(d.get("provenance"), dict) or "actor" not in d:
                refuse(f"a record without its actor and provenance in map {map_role!r}")
            actor, p = d["actor"], d["provenance"]
            if actor not in expected:
                refuse(f"{actor} is not due (the pre-step state's keys: {sorted(expected)}) - an extra record")
            if actor in seen:
                refuse(f"{actor} has more than one record")
            if p.get("actor") != actor:
                refuse(f"the record for {actor} is bound to {p.get('actor')!r} - swapped")
            role = core.who(actor, engine)["role"]
            if p.get("role") != role or (map_role is not None and map_role != role):
                refuse(f"{actor}: role {p.get('role')!r} in the map of {map_role!r}, the key's role is {role!r}")
            if type(p.get("moment")) is not int or p["moment"] != moment:
                refuse(f"{actor}: the record is of decision {p.get('moment')!r}, this step is {moment} - stale")
            seen[actor] = d                    # its observation: checked_decisions, before the step
    missing = [k for k in expected if k not in seen]
    if missing:
        refuse(f"no record for {missing} (every routed list checked)")
    joined = [seen[k] for k in expected]
    integrity(state, engine, joined, refuse)
    return joined


STAGES = ("completion", "syntax", "schema")               # Gleitzeit's rejection stages


def _json(value) -> str:
    """Canonical JSON with its types: 1, 1.0 and true are three different values."""
    import json
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def integrity(state: Dict, engine, records: List[Dict], refuse) -> None:
    """Each joined record agrees with itself before the kernel (0.5.5): the action the engine is to receive is
    there; the kind is model, scripted or forced; the observation digest is there. A model record carries
    Gleitzeit's typed decision, and decision and provenance agree - status accepted or rejected, the decision id and
    its task, the proposal, the rejection, the prompt hash; an accepted decision's action is exactly its proposal
    (JSON-typed), a rejected one's is null with a stage Gleitzeit uses and a reason; one decision id per record. A
    scripted record's action is its policy's again, from the pre-step observation; a forced one's its recorded
    action. Which mapped task produced a record of equal content is not knowable here - the collected task list
    decides it (provenance.binding_problems, trajectory.check)."""
    from planspiel.scenarios import pending_items, resolve
    observed = {i["actor"]: i["observation"] for i in
                pending_items(engine, {k: engine.observe(state, k) for k in state["pending"]}, state)}
    ids = set()
    for d in records:
        actor, p = d["actor"], d["provenance"]
        if "action" not in d:
            refuse(f"{actor}: the record carries no action for the engine")
        kind = p.get("kind")
        if kind not in ("model", "scripted", "forced"):
            refuse(f"{actor}: kind {kind!r} - model, scripted or forced")
        if not isinstance(p.get("observation_sha256"), str):
            refuse(f"{actor}: no observation digest - the observation cannot be bound")
        if kind != "model":
            if "decision" in d:
                refuse(f"{actor}: a {kind} record with a model decision - relabelled")
            if kind == "forced" and _json(d["action"]) != _json(p.get("action")):
                refuse(f"{actor}: the forced action is not the one its provenance records")
            if kind == "scripted":
                try:
                    again = resolve(engine, p.get("policy"), p["moment"], p.get("role"), actor)(observed[actor])
                except (KeyError, ValueError, TypeError) as exc:
                    refuse(f"{actor}: policy {p.get('policy')!r} cannot be resolved ({exc})")
                if _json(d["action"]) != _json(again):
                    refuse(f"{actor}: the action is not what policy {p.get('policy')!r} gives for this observation")
            continue
        g = d.get("decision")
        if not isinstance(g, dict):
            refuse(f"{actor}: a model record without Gleitzeit's decision")
        status = g.get("status")
        if status not in ("accepted", "rejected") or p.get("status") != status:
            refuse(f"{actor}: decision status {status!r}, provenance {p.get('status')!r}")
        did = g.get("decision_id")
        if not isinstance(did, str) or "/" not in did or p.get("decision_id") != did \
                or p.get("task") != did.split("/", 1)[1]:
            refuse(f"{actor}: the decision id {did!r} is not the one its provenance names ({p.get('decision_id')!r}, "
                   f"task {p.get('task')!r})")
        if did in ids:
            refuse(f"{actor}: decision {did} is bound to more than one key")
        ids.add(did)
        prompt = (g.get("hashes") or {}).get("prompt_sha256")
        if not isinstance(prompt, str) or p.get("prompt_sha256") != prompt:
            refuse(f"{actor}: the prompt hash is missing or the decision's and the provenance's differ")
        if _json(g.get("proposal")) != _json(p.get("proposal")) or _json(g.get("rejection")) != _json(p.get("rejection")):
            refuse(f"{actor}: the decision's proposal or rejection is not the provenance's")
        if status == "accepted":
            if g.get("proposal") is None or g.get("rejection") is not None:
                refuse(f"{actor}: an accepted decision without its proposal, or with a rejection")
            if _json(d["action"]) != _json(g["proposal"]):
                refuse(f"{actor}: the action is not exactly the accepted proposal")
        else:
            r = g.get("rejection")
            if g.get("proposal") is not None or not isinstance(r, dict) or r.get("stage") not in STAGES \
                    or not isinstance(r.get("reason"), str) or not r["reason"]:
                refuse(f"{actor}: a rejection needs no proposal, a stage of {STAGES} and a reason ({r!r})")
            if d["action"] is not None:
                refuse(f"{actor}: a rejected decision must reach the engine as null - its text is never read")


def checked_decisions(previous: Dict, engine, decisions: Iterable[Dict]) -> Dict[str, Dict]:
    """{actor: provenance with "checked"} - before the step draws: each decision's observation digest recomputed
    from the pre-step state; a model decision's prompt rebuilt from it and compared with Gleitzeit's prompt hash.
    ValueError ("Planspiel provenance refusal: ...") on a difference. A decision without the fields (a record from
    before them, or an unavailable hash) is marked unavailable, never verified."""
    from planspiel import core
    from planspiel.scenarios import pending_items
    state = previous["state"]
    items = {i["actor"]: i for i in pending_items(engine, {k: engine.observe(state, k) for k in state["pending"]},
                                                     state)}
    out = {}
    for d in decisions:
        p = dict(d.get("provenance") or {})
        actor = d["actor"]
        if actor not in items:                 # eligibility first, before any observation or prompt lookup
            raise ValueError(f"Planspiel provenance refusal: {actor} is not due at this moment")
        checked = {}
        if "observation_sha256" in p:
            if p["observation_sha256"] != core.digest(items[actor]["observation"]):
                raise ValueError(f"Planspiel provenance refusal: {actor}: the observation it records "
                                 f"({str(p['observation_sha256'])[:19]}) is not the one the pre-step state gives")
            checked["observation"] = "recomputed from the pre-step state"
        else:
            checked["observation"] = "unavailable: the decision records no observation digest"
        if p.get("kind") == "model":
            if not p.get("prompt_sha256"):
                checked["prompt"] = "unavailable: no prompt hash in Gleitzeit's record"
            elif hashlib.sha256(request_text(engine, items[actor]).encode("utf-8")).hexdigest() != p["prompt_sha256"]:
                raise ValueError(f"Planspiel provenance refusal: {actor}: the prompt Gleitzeit recorded "
                                 f"({p['prompt_sha256'][:12]}) is not the one the pre-step state rebuilds")
            else:
                checked["prompt"] = "rebuilt from the pre-step state: equal to Gleitzeit's prompt hash"
        if p:
            p["checked"] = checked
        out[actor] = p
    return out


VERIFIED_SCOPE = {
    "is": ["the decision id names the recorded task, and that task is, in the supplied run, exactly the record "
           "role's decision task under the name Planspiel emits (not a sub-task, another role's or an alias)",
           "its local iteration (offset by the run's start decision) is the record's global moment, and its map index "
           "gives the due item - whose actor, role and global decision are the record's",
           "the observation digest is the one the due item's observation gives",
           "every fact compared is present on both sides with its exact JSON type (a legitimate null only where "
           "Gleitzeit gives one) and agrees with the task's own decision result: the decision id, all six producer "
           "fields, the status, proposal, rejection, reader, both readings and their agreement, the prompt, form and "
           "answer hashes, the answer's length, transformations and mark - and both copies of one fact in "
           "Gleitzeit's record are there and equal, null included",
           "the contract's fields per case: the answer's state is one of Gleitzeit's and never null; a text answer "
           "(present, empty) carries its hashes and length; the endpoint follows the route (a hosted producer names "
           "it, a local one has none)",
           "the applied action is the one its enclosing record applied",
           "each (actor, moment) is one decision: recorded more than once with different evidence - an explicit null "
           "applied action and an absent one being different evidence - it is a mismatch"],
    "not": ["which run supplied the decision to another consumer - the check binds against the source it is given "
            "(lineage, reused_from: a later stage)",
            "settings derivation - an independent plan establishes it (a later stage)",
            "a full semantic re-verification or a re-reading of the answer (a later stage)",
            "a decision without an answer text (Gleitzeit's state null, missing or not_text): unavailable here, "
            "never verified - and never given an original hash or length; its derived hash is the handler's (none "
            "on the local route, the empty display's on the hosted one)",
            "inputs beyond the records and sources Planspiel and Gleitzeit emit and the tested alterations of them "
            "(generated-input coverage belongs to the later verifier)",
            "the expected inventory: an omitted actor, or a model decision relabelled as scripted with its model "
            "fields removed, cannot be ruled out from the entries present - the plan or the run's task list is needed "
            "(a later stage)"]}

MODEL_FIELDS = ("decision_id", "task", "model", "prompt_sha256", "form_sha256", "answer", "readings")
STR, INT, BOOL, LIST, DICT, ANY = "str", "int", "bool", "list", "dict", "any"
PRODUCER = (("provider", STR, False), ("endpoint", STR, True), ("model", STR, False), ("identity", STR, False),
            ("reported_model", STR, True), ("response_id", STR, True))
# the answer's hashes and length are nullable in the shape; which must be there depends on the state (_answer_rules)
ANSWER = (("original_sha256", STR, True), ("original_chars", INT, True), ("derived_sha256", STR, True),
          ("transformations", LIST, False), ("transformed", BOOL, False), ("state", STR, False))
TEXT_STATES = ("present", "empty")                       # Gleitzeit's visible-content states with a text
# an answer without a text: the derived hash each handler stores - the local (Ollama) handler no response, the hosted
# (OpenAI-compatible) one the display of an empty text
NO_TEXT_DERIVED = {"ollama": None,
                   "openai": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"}   # SHA-256 of ""
NO_TEXT_STATES = ("null", "missing", "not_text")         # ... and without one (no hash, no length)
COPIES = ((("hashes", "answer_sha256"), ("answer", "original_sha256")),
          (("hashes", "derived_sha256"), ("answer", "derived_sha256")),
          ((None, "answer_chars"), ("answer", "original_chars")))


def _answer_rules(side: str, obj: Dict, missing: List[str], wrong: List[str]) -> Optional[str]:
    """Contract 2 per answer state: a text (present, empty) carries its original hash, length and derived hash; no
    text (null, missing, not_text) carries none - an empty text's hash is never put in for it. Returns the state."""
    answer = obj.get("answer") if isinstance(obj.get("answer"), dict) else {}
    state = answer.get("state")
    if state is None:
        return None
    if state not in TEXT_STATES + NO_TEXT_STATES:
        wrong.append(f"{side}.answer.state {state!r} is none of Gleitzeit's {TEXT_STATES + NO_TEXT_STATES}")
        return None
    for key in ("original_sha256", "original_chars", "derived_sha256"):
        if state in TEXT_STATES and answer.get(key) is None:
            missing.append(f"{side}.answer.{key}")
    if state in NO_TEXT_STATES:
        for key in ("original_sha256", "original_chars"):     # no original text: no hash, no length, either route
            if answer.get(key) is not None:
                wrong.append(f"{side}.answer.{key} is {answer[key]!r} for an answer without a text ({state})")
        # the derived text follows the handler: the local (Ollama) one stores none; the hosted (OpenAI-compatible)
        # one the display of "" - so its derived hash is the empty text's (Gleitzeit core/decision_check.py)
        provider = (obj.get("model") or {}).get("provider") if isinstance(obj.get("model"), dict) else None
        expected = NO_TEXT_DERIVED.get(provider, "unknown")
        if expected == "unknown":
            wrong.append(f"{side}.answer: no derived-text rule for an answer without a text on provider {provider!r}")
        elif answer.get("derived_sha256") != expected:
            wrong.append(f"{side}.answer.derived_sha256 is {answer.get('derived_sha256')!r} for an answer without a "
                         f"text on the {provider} route - expected {expected!r}")
    return state


def _endpoint_rule(side: str, model: Any, wrong: List[str]) -> None:
    """The route decides the endpoint: an OpenAI-compatible (hosted) producer names its endpoint alias, a local
    Ollama one has none."""
    if not isinstance(model, dict):
        return
    if model.get("provider") == "openai" and model.get("endpoint") is None:
        wrong.append(f"{side}.model.endpoint is null for a hosted (OpenAI-compatible) producer")
    if model.get("provider") == "ollama" and model.get("endpoint") is not None:
        wrong.append(f"{side}.model.endpoint is {model['endpoint']!r} for a local (Ollama) producer")
OUTCOME = (("status", STR, False), ("proposal", ANY, True), ("rejection", DICT, True), ("reader", STR, False),
           ("readings", DICT, False), ("readers_agree", BOOL, False))


def _typed(value: Any, kind: str) -> bool:
    if kind == ANY:
        return True
    return type(value) is {STR: str, INT: int, BOOL: bool, LIST: list, DICT: dict}[kind] and \
        (kind != STR or value != "")


def _shape(obj: Any, spec, where: str, missing: List[str], wrong: List[str]) -> None:
    """Each (key, kind, nullable) of `spec` present in `obj` with its exact type - a null only where nullable."""
    if not isinstance(obj, dict):
        missing.append(f"{where} (not given)")
        return
    for key, kind, nullable in spec:
        if key not in obj or (obj[key] is None and not nullable):
            missing.append(f"{where}.{key}")
        elif obj[key] is not None and not _typed(obj[key], kind):
            wrong.append(f"{where}.{key} is {obj[key]!r}, not an exact {kind}")


def _canonical(value: Any) -> str:
    import json
    try:
        return json.dumps(value, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError):
        return "<unreadable>" + repr(value)


def _same(a: Any, b: Any) -> bool:
    """JSON equality by type: true is never 1, 1.0 never 1, and key order does not matter."""
    return not _canonical(a).startswith("<unreadable>") and _canonical(a) == _canonical(b)


def _evidence(p: Dict, decision: Dict) -> Tuple[List[str], List[str], Dict]:
    """(missing, contradictions, the source's facts): both sides' evidence checked for presence and exact types
    before anything is compared, and the copies of one fact within Gleitzeit's record against each other."""
    missing: List[str] = []
    wrong: List[str] = []
    for where, obj in (("record", p), ("source", decision)):
        _shape(obj, OUTCOME, where, missing, wrong)
        _shape(obj.get("model"), PRODUCER, f"{where}.model", missing, wrong)
        _shape(obj.get("answer"), ANSWER, f"{where}.answer", missing, wrong)
        for key in ("decision_id",):
            if type(obj.get(key)) is not str:
                missing.append(f"{where}.{key}")
    states = {side: _answer_rules(side, obj, missing, wrong) for side, obj in (("record", p), ("source", decision))}
    for side, obj in (("record", p), ("source", decision)):
        _endpoint_rule(side, obj.get("model"), wrong)
    for key, kind in (("prompt_sha256", STR), ("form_sha256", STR)):
        if p.get(key) is None:
            missing.append(f"record.{key}")
        elif not _typed(p[key], kind):
            wrong.append(f"record.{key} is not an exact {kind}")
    hashes = decision.get("hashes")
    _shape(hashes, (("prompt_sha256", STR, False), ("schema_sha256", STR, False), ("answer_sha256", STR, True),
                    ("derived_sha256", STR, True)), "source.hashes", missing, wrong)
    if decision.get("answer_chars") is not None and type(decision["answer_chars"]) is not int:
        wrong.append(f"source.answer_chars is {decision.get('answer_chars')!r}, not an exact int")
    for side, obj in (("record", p), ("source", decision)):
        answer = obj.get("answer") if isinstance(obj.get("answer"), dict) else {}
        if isinstance(answer.get("transformations"), list) and isinstance(answer.get("transformed"), bool) and \
                answer["transformed"] != bool(answer["transformations"]):
            wrong.append(f"{side}.answer: transformed {answer['transformed']} with transformations "
                         f"{answer['transformations']}")
        status, rejection = obj.get("status"), obj.get("rejection")
        if status == "accepted" and rejection is not None or status == "rejected" and not isinstance(rejection, dict):
            wrong.append(f"{side}: status {status!r} with rejection {rejection!r}")
        if status not in (None, "accepted", "rejected"):
            wrong.append(f"{side}: status {status!r} is neither accepted nor rejected")
    # both copies of one fact in Gleitzeit's record are there and equal - exact JSON equality, null included
    copies = []
    for (wa, ka), (wb, kb) in COPIES:
        ca = decision.get(wa) if wa else decision
        cb = decision.get(wb)
        if not isinstance(ca, dict) or ka not in ca:
            missing.append(f"source.{wa + '.' if wa else ''}{ka} (a copy)")
        elif not isinstance(cb, dict) or kb not in cb:
            missing.append(f"source.{wb}.{kb} (a copy)")
        elif not _same(ca[ka], cb[kb]):
            copies.append(f"{wa + '.' if wa else ''}{ka} ({str(ca[ka])[:12]}) and {wb}.{kb} ({str(cb[kb])[:12]})")
    if copies:
        wrong.append("the copies of one fact in Gleitzeit's record disagree: " + ", ".join(copies))
    answer = decision.get("answer") if isinstance(decision.get("answer"), dict) else {}
    facts = {} if missing or wrong else {
        "decision_id": decision["decision_id"], "model": {k: decision["model"][k] for k, _, _ in PRODUCER},
        "prompt_sha256": hashes["prompt_sha256"], "form_sha256": hashes["schema_sha256"],
        **{k: decision[k] for k, _, _ in OUTCOME},
        "answer": {k: answer[k] for k, _, _ in ANSWER}}
    return missing, wrong, facts, states


def _verdict(record: Dict, actor: str, p: Any, runs: Dict) -> str:
    from planspiel import core, names
    moment = record.get("decision")
    if not isinstance(p, dict):
        return "unavailable: no provenance for this decision" if p is None else \
            f"mismatch: the provenance is not a mapping ({type(p).__name__})"
    kind = p.get("kind")
    if kind != "model" and any(f in p for f in MODEL_FIELDS):
        return f"mismatch: a model decision's fields under kind {kind!r} - relabelled"
    if kind == "forced" or (kind is None and p.get("agent") == "forced"):
        return "forced: no model task"
    if kind == "scripted" or (kind is None and p.get("agent") == "scripted"):
        return "scripted: no model task"
    if kind is None and p.get("agent") == "model":
        return "unavailable: a decision recorded before the provenance fields (the 0.5.4 decision form)"
    if kind != "model":
        return f"mismatch: unknown kind {kind!r}"
    if not all(f in p for f in ("task", "observation_sha256", "answer", "model")):
        return "unavailable: a model decision recorded before the provenance fields - no task, observation or answer"
    problems: List[str] = []
    if p.get("actor") != actor or type(p.get("actor")) is not str:
        problems.append(f"the recorded actor {p.get('actor')!r} is not its key {actor!r}")
    if type(p.get("moment")) is not int or p["moment"] != moment:
        problems.append(f"the recorded moment {p.get('moment')!r} is not its record's {moment!r}")
    role, did = p.get("role"), p.get("decision_id")
    if type(role) is not str or not role:
        return "mismatch: " + "; ".join(problems + [f"the role {role!r} is not a role name"])
    if type(did) is not str or did.count("/") < 1:
        return "mismatch: " + "; ".join(problems + [f"the decision id {did!r} names no run and task"])
    run, task = did.split("/", 1)
    if type(p.get("task")) is not str or p["task"] != task:
        problems.append(f"the recorded task {p.get('task')!r} is not the decision id's {task!r}")
    if problems:
        return "mismatch: " + "; ".join(problems)
    source = runs.get(run)
    if not (isinstance(source, (tuple, list)) and len(source) == 2 and all(isinstance(x, dict) for x in source)):
        return f"unavailable: run {run} is not among the supplied sources"
    results, ids = source
    found = [n for n, i in ids.items() if i == task]
    if not found:
        return f"unavailable: task {task} is not among run {run}'s tasks"
    if len(found) > 1:
        return f"mismatch: task {task} names several tasks of run {run}"
    name = found[0]
    prefix = names.decision(role)
    m = re.fullmatch(re.escape(prefix) + r"#([0-9]+)\[([0-9]+)\]", name) if isinstance(name, str) else None
    if not m:
        return f"mismatch: task {name!r} is not role {role}'s decision task"
    iteration, index = int(m.group(1)), int(m.group(2))
    if iteration < 1 or f"{prefix}#{iteration}[{index}]" != name:
        return f"mismatch: task {name!r} is not the name Planspiel emits for that task (an alias)"
    first = results.get("resume") or results.get("admit")
    start_decision = ((first or {}).get("state") or {}).get("decisions") if isinstance(first, dict) else None
    if type(start_decision) is not int:
        return f"unavailable: run {run}'s start record (admit or resume) is not available"
    if start_decision + iteration != moment:
        problems.append(f"task {name} is the run's iteration {iteration} from decision {start_decision}: moment "
                        f"{start_decision + iteration}, the record says {moment}")
    due = next((results[f"{d}#{iteration}"] for d in (names.due(role, True), names.due(role, False))
                if f"{d}#{iteration}" in results), None)
    if due is None:
        return f"unavailable: no due result of role {role} for the run's iteration {iteration}"
    if not isinstance(due, list) or index >= len(due) or not isinstance(due[index], dict):
        return "mismatch: " + "; ".join(problems + [f"no item {index} in the due result of iteration {iteration}"])
    item = due[index]
    if item.get("actor") != actor:
        problems.append(f"task {name} decided for {item.get('actor')!r}, not {actor!r}")
    if item.get("role") != role:
        problems.append(f"the due item's role is {item.get('role')!r}, the record's {role!r}")
    if type(item.get("decision")) is not int or item["decision"] != moment:
        problems.append(f"the due item is of moment {item.get('decision')!r}, the record's {moment!r}")
    if "observation" not in item:
        return "unavailable: the due item carries no observation"
    if core.digest(item["observation"]) != p.get("observation_sha256"):
        problems.append("the observation digest is not the due item's observation")
    decision = results.get(name)
    if not isinstance(decision, dict):
        return f"unavailable: task {name}'s decision result is not available"
    missing, wrong, facts, states = _evidence(p, decision)
    if wrong:
        problems += wrong
    if not problems and states.get("source") in NO_TEXT_STATES:
        return (f"unavailable: no answer text (Gleitzeit's state {states['source']}) - this check does not verify a "
                "decision without an original text")
    if missing and not problems:
        return "unavailable: evidence absent on " + ", ".join(sorted(set(missing))) + " - a fact neither side " \
               "establishes is not verified"
    for field, value in facts.items():
        if not _same(p.get(field), value):
            problems.append(f"{field} differs from the task's decision")
    if facts and "identity" in p and not _same(p["identity"], facts["model"]["identity"]):
        problems.append("identity differs from the task's decision")
    applied = record.get("applied_actions")
    if not isinstance(applied, dict) or actor not in applied:
        return "unavailable: the record's applied actions are not available"
    if "applied_action" not in p:
        return "unavailable: the decision records no applied action"
    if not _same(p["applied_action"], applied[actor]):
        problems.append("the applied action is not the one its record applied")
    if problems:
        return "mismatch: " + "; ".join(problems)
    return "unavailable: evidence absent on " + ", ".join(sorted(set(missing))) if missing else "verified"


def _applied_evidence(record: Dict, actor: str) -> Any:
    """The record's applied action for `actor` as evidence: an explicit null is a value of its own, distinct from an
    actor the mapping omits and from a missing or malformed mapping."""
    applied = record.get("applied_actions")
    if not isinstance(applied, dict):
        return {"no applied-actions mapping": type(applied).__name__}
    return {"value": applied[actor]} if actor in applied else {"actor omitted": True}


def binding_problems(runs: Dict[str, Tuple[Dict, Dict]], records: List[Dict]) -> Dict[Tuple[str, Any], str]:
    """{(actor, moment): verdict} for every decision of `records`, keyed by the record's own actor key and moment.
    A model decision is bound to the exact decision task its id names in the supplied source (`runs`: {run_id:
    (task results by name, task ids by name)}, as branch.task_results(run, with_ids=True) gives them) and compared
    field by field: "verified" (what that covers: VERIFIED_SCOPE), "mismatch: <what>" for a contradiction,
    "unavailable: <why>" for missing evidence - never a verified default, never an exception. A moment that is not an
    exact int or an actor key that is not text gets a verdict under a key of its own ("record <n>", ...), its
    siblings keep theirs. One (actor, moment) recorded more than once with different evidence is a mismatch,
    whatever the order; identical duplicates are one decision."""
    out: Dict[Tuple[str, Any], str] = {}
    runs = runs if isinstance(runs, dict) else {}
    groups: Dict[Tuple[str, int], List[Tuple[Dict, Any]]] = {}
    for n, record in enumerate(records if isinstance(records, list) else []):
        if not isinstance(record, dict) or not isinstance(record.get("agents"), dict):
            out[(f"record {n}", None)] = "unavailable: no decisions recorded"
            continue
        moment = record.get("decision")
        for i, (actor, p) in enumerate(record["agents"].items()):
            if type(actor) is not str or type(moment) is not int:
                out[(f"record {n}", f"entry {i}")] = (
                    f"mismatch: a malformed key - actor {str(actor)[:40]!r} ({type(actor).__name__}), moment "
                    f"{str(moment)[:40]!r} ({type(moment).__name__}); a decision is keyed by a text actor and an "
                    "exact int moment")
                continue
            groups.setdefault((actor, moment), []).append((record, p))
    for key, entries in groups.items():
        actor = key[0]
        evidence = {_canonical({"p": p, "applied": _applied_evidence(r, actor)}) for r, p in entries}
        if len(evidence) > 1:
            out[key] = (f"mismatch: decision {actor} at moment {key[1]} is recorded more than once ({len(entries)} "
                        "times) with different evidence")
            continue
        record, p = entries[0]                    # identical duplicates: one decision
        try:
            out[key] = _verdict(record, actor, p, runs)
        except Exception as e:  # noqa: BLE001 - a last resort: a verdict, never an exception
            out[key] = f"unavailable: the evidence could not be read ({type(e).__name__})"
    return out


def transformations_by_model(records: Iterable[Dict]) -> Dict[str, Dict[str, int]]:
    """Per model identity: its decisions, how many answers a handler transformed, how many were rejected, and how
    many rejected answers were transformed - from the records' provenance (Gleitzeit's marks)."""
    out: Dict[str, Dict[str, int]] = {}
    for record in records:
        for p in (record.get("agents") or {}).values():
            if not p or p.get("kind") != "model":
                continue
            ident = (p.get("model") or {}).get("identity") or p.get("identity")
            c = out.setdefault(ident, {"decisions": 0, "transformed": 0, "rejected": 0, "rejected_transformed": 0})
            transformed = bool((p.get("answer") or {}).get("transformed"))
            rejected = p.get("status") == "rejected"
            c["decisions"] += 1
            c["transformed"] += transformed
            c["rejected"] += rejected
            c["rejected_transformed"] += transformed and rejected
    return out
