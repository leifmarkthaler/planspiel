#!/usr/bin/env python3
"""
One synthetic world (by default Illness X: one or more subjects, one shared scanner) as a Gleitzeit
run - one loop iteration per decision moment.

    python workflow.py --policy scan_now --seed 7
    python workflow.py --policy scan_now --seed 9 --patients 2

Per iteration:
  decide   a map over the patients who decide now - each agent gets ONLY its
           patient's observation (`item`: {patient, observation}), never the
           state, never another patient; here a scripted policy, later a model
  advance  the engine: step(state, {patient: action}) - applies the actions
           (shared resources by the hospital's rule), runs the events up to the
           next decision moment; returns the new state, who decides next with
           their observations, and the transition record. The loop's final
           task: its result is the next iteration's `previous`.
The loop ends with the world (`done == True`) or after 90 decision moments.

At the end the trajectory is checked against the engine itself: the records
chain, and exact playback of the applied actions - without Gleitzeit, without
agents - ends in the same final state hash.
"""
import argparse
import json
import sys
import os

import gleitzeit as gz

from planspiel.scenarios import DEFAULT


def model_input(scenario):
    """A declarative scenario's canonical model (planspiel.model), else None - a
    declared input of the run's first task, so Gleitzeit records and archives the
    model itself, not only its digest (the declared-inputs principle)."""
    from planspiel.scenarios import load
    return getattr(load(scenario), "MODEL", None)


@gz.task(timeout=60)
def admit(seed, scenario, world, model=None, snapshot=None, expected=None, decision=None, family=None):
    """The world's start: state 0 and who decides first. `scenario`: the
    scenario module (scenarios.load); `world`: its initial_state's arguments;
    `model`: a declarative scenario's canonical model (checked against the module).
    `snapshot`: the hash of the Studio snapshot this run was approved for - carried only so the run
    names it in Gleitzeit (one of its recorded inputs); it changes nothing here. `family`: a continuation family's
    occurrence (family_input) - likewise only recorded; it changes nothing here.
    The scenario's name travels next to the state (not in it) to every step."""
    if expected is not None:                   # this worker's own code, before any work (planspiel.identity)
        from planspiel.identity import check_worker
        check_worker(expected)
    from planspiel import core
    from planspiel.model import check_run_model
    from planspiel.scenarios import load, pending_items
    engine = load(scenario)
    check_run_model(engine, model, scenario)
    state = engine.initial_state(seed, **world)
    # a world may end before anyone decides (initial_state already done)
    return {"state": state, "scenario": scenario, "record": None, "done": state["done"],
            "pending": pending_items(engine, {k: engine.observe(state, k) for k in state["pending"]}, state),
            "informants": core.informants(state, engine),
            # who made this start - beside the state, never in it: a continuation or replay from decision 0
            # verifies its source by it (branch.source_from)
            "engine": core.engine_identity()}


@gz.task(timeout=60)
def decide(item, scenario="illness_x", expected=None):
    """A scripted agent - `item["agent"]`, the one deciding at this moment; it
    sees one decider's observation, nothing else. Its input is the item alone,
    so a replay that changes the agent only from decision k on finds decisions
    1..k with the same input - and Gleitzeit reuses them."""
    if expected is not None:                   # this worker's own code, before any work (planspiel.identity)
        from planspiel.identity import check_worker
        check_worker(expected)
    from planspiel import provenance
    from planspiel.agents import scripted_provenance
    from planspiel.scenarios import load, resolve
    action = resolve(load(scenario), item["agent"], item["decision"], item.get("role"),
                     item.get("actor"))(item["observation"])
    # what decided, for which actor, role and moment, from which observation (planspiel.provenance)
    return {"actor": item["actor"], "action": action,
            "provenance": {**({"agent": "forced"} if str(item["agent"]).startswith(provenance.FORCED)
                              else scripted_provenance(item["agent"])),
                           **provenance.scripted(item, item["agent"], action)}}


@gz.task(timeout=60)
def advance(previous, decisions, expected=None, roles=None):
    """The engine: one decision moment's consequences (pure - running it twice
    gives the same result, so a redelivered task changes nothing). `decisions`: the moment's decision records, one
    list per map; `roles`: each map's role (None: a map shared by every role) - the course passes them. Before
    anything is reduced to actions the records are joined to the pre-step state's keys (provenance.join): exactly one
    correctly bound record per key, or the step is refused and nothing is committed."""
    if expected is not None:                   # this worker's own code, before any work (planspiel.identity)
        from planspiel.identity import check_worker
        check_worker(expected)
    from planspiel import core, provenance
    from planspiel.scenarios import EARLIEST, load, pending_items
    scenario = previous.get("scenario", EARLIEST)   # runs from before scenarios were selectable
    if previous["state"]["done"]:
        # a loop checks `until` after an iteration: a world that was over at its
        # start still gets one - it changes nothing and records no step
        return {**previous, "record": None, "done": True, "pending": [], "informants": {}}
    engine = load(scenario)
    # one list per map (a cast: one per role), or one list: the decisions of this moment - joined before reduction
    decisions = provenance.join(previous, engine, decisions, roles)
    actions = {d["actor"]: d["action"] for d in decisions}
    # what came from outside at this moment (a conversation's transcript), next to the action
    inputs = {d["actor"]: d["input"] for d in decisions if "input" in d}
    # before the step draws: each decision's observation and each model prompt, from the pre-step state
    bound = provenance.checked_decisions(previous, engine, decisions)
    state, observations, record = core.step(previous["state"], actions, engine, inputs)
    # who decided, per decider (planspiel.provenance), and the four adjudication fields, recorded apart (0.5.5):
    # the original proposal (Gleitzeit's, or none), the adjudication input (what the engine received: the proposal,
    # null for a rejection, a script's or a forced action), the applied action (the scenario's, with its defaults
    # and normalisation) and the reason (the scenario's, and the rejection's stage and reason - both kept)
    by_actor = {d["actor"]: d for d in decisions}
    for actor, p in bound.items():
        if p:
            model = p.get("kind") == "model"
            gz_decision = (by_actor[actor].get("decision") or {}) if model else {}
            p["proposal"] = gz_decision.get("proposal") if model else None
            p["adjudication_input"] = actions.get(actor)
            p["applied_action"] = record["applied_actions"].get(actor)
            rejection = gz_decision.get("rejection") if model else None
            scenario_reason = record["invalid_actions"].get(actor)
            # the stage: the rejection's, or domain where the world refused an accepted proposal or a script
            p["reason"] = {"stage": (rejection or {}).get("stage") if rejection else
                           ("domain" if scenario_reason is not None else None),
                           "scenario": scenario_reason, "rejection": rejection}
    record["agents"] = {actor: (p or None) for actor, p in bound.items()}
    # the informants' views travel beside `pending`, not in it: an agent's task gets
    # its `pending` item and must never see what only the informant knows
    return {"state": state, "scenario": scenario, "record": record, "done": state["done"],
            "pending": pending_items(engine, observations, state),
            "informants": core.informants(state, engine)}


@gz.task(timeout=60)
def due(previous, role=None, agent=None, limit=None, expected=None):
    """Who decides at this moment (each pending item - of `role`, if given)
    with the number of this decision moment (a counter, not hidden state) and
    `agent`: the agent that decides now - a switching spec "A>B@k" resolved to
    A or B (scenarios.effective). A task of its own: a map's items are a task's
    result, so the run records who decided, and by whom. `limit` (planspiel.capacity): the declared maximum
    of pending keys and the map's item limit, checked before the map expands - a named refusal."""
    if expected is not None:                   # this worker's own code, before any work (planspiel.identity)
        from planspiel.identity import check_worker
        check_worker(expected)
    from planspiel.scenarios import effective
    n = previous["state"]["decisions"] + 1
    items = [{**item, "decision": n, **({"agent": effective(agent, n, item.get("actor"))} if agent is not None else {})}
             for item in previous["pending"] if role is None or item.get("role") == role]
    if limit:                                  # before the map expands: each role, the declared total, the item limit
        count, declared, cap = len(items), limit.get("declared"), limit.get("map_items")
        for r, most in sorted((limit.get("roles") or {}).items()):
            mine = sum(1 for item in items if item.get("role") == r)
            if most is not None and mine > most:
                raise ValueError(f"Planspiel capacity refusal: role {r!r} has {mine} pending decision keys at moment "
                                 f"{n} - more than its declared maximum {most}; the map was not expanded")
        whose, has = (f"role {role!r}", "has") if role is not None else ("the roles of this map", "have")
        if declared is not None and count > declared:
            raise ValueError(f"Planspiel capacity refusal: {whose} {has} {count} pending decision keys at moment {n} - "
                             f"more than {'its' if role is not None else 'their'} declared maximum {declared}; the map "
                             "was not expanded")
        if cap is not None and count > cap:
            raise ValueError(f"Planspiel capacity refusal: {whose} {has} {count} pending decision keys at moment {n} - "
                             f"more than the map's item limit {cap}; the map was not expanded")
    return items


@gz.task(timeout=60)
def prompt(item, scenario="illness_x", expected=None):
    """The model agent's request - the scenario's prompt(), from one decider's
    observation only (with ROLES: prompt(observation, role))."""
    if expected is not None:                   # this worker's own code, before any work (planspiel.identity)
        from planspiel.identity import check_worker
        check_worker(expected)
    from planspiel import provenance
    from planspiel.scenarios import load
    engine = load(scenario)
    if not hasattr(engine, "prompt"):
        raise TypeError(f"scenario {scenario} has no prompt(observation) - it has no model agents yet")
    # with ACTIONS the answer format comes from the declaration the kernel checks against; the step rebuilds
    # exactly this text from the pre-step state (planspiel.provenance)
    return provenance.request_text(engine, item)


@gz.task(timeout=60)
def form(item, scenario="illness_x", expected=None):
    """The answer form of this item, as the model decision receives it - checked by Gleitzeit before the
    item's inference: the form the item carries (declared, from the state the item was due in), else the
    role's contract (legacy-actions/1 for the two built-ins; a static declared form). A role without a contract
    is refused here, before any model call for the item."""
    if expected is not None:                   # this worker's own code, before any work (planspiel.identity)
        from planspiel.identity import check_worker
        check_worker(expected)
    from planspiel.contracts import contract
    from planspiel.scenarios import load
    carried = (item.get("answer") or {}).get("schema")
    if carried is not None:
        return carried
    return contract(load(scenario), item["role"])["schema"]


@gz.task(timeout=60)
def bind(item, decision, settings=None, expected=None):
    """The decision as the engine receives it - Gleitzeit's governing status decides, nothing else: an
    accepted decision gives its proposal, a rejected one gives null (never its text, never a reading), with
    the whole decision kept beside it as evidence. No reader, no reparse, no repair here."""
    if expected is not None:                   # this worker's own code, before any work (planspiel.identity)
        from planspiel.identity import check_worker
        check_worker(expected)
    status = (decision or {}).get("status")
    if status == "accepted":
        action = decision.get("proposal")
    elif status == "rejected":
        action = None
    else:
        raise ValueError(f"decision status {status!r}: Gleitzeit's 'accepted' or 'rejected' only - nothing is "
                         "inferred from anything else")
    from planspiel import provenance as record_of
    provenance = {"kind": "model", "identity": (decision.get("model") or {}).get("identity"),
                  "decision_id": decision.get("decision_id"), "status": status,
                  "rejection": decision.get("rejection"), "reader": decision.get("reader"),
                  # the actual task and producer, Gleitzeit's hashes and marks - no copy of the answer
                  **record_of.model(item, decision, settings)}
    return {"actor": item["actor"], "action": action, "decision": decision, "provenance": provenance}


# the experiment's decision policy: each field's values, the default first - Gleitzeit's own choices
DECISION_POLICY = {"reader": ("strict-v1", "compat-v0"), "constraints": ("require", "omit")}


FAMILY_KINDS = {"prefix_parent": ("k",), "child": ("k", "child", "repetition", "parent")}


def family_input(family):
    """A continuation family's occurrence as a run's recorded input - None outside a family, or exactly
    {"kind": "prefix_parent", "k"} or {"kind": "child", "k", "child", "repetition", "parent"}: whole numbers of at
    least 1 as given, the parent a run id. Compact: the run's own place, not the family's inventory. ValueError
    otherwise, before anything is built."""
    if family is None:
        return None
    if not isinstance(family, dict) or family.get("kind") not in FAMILY_KINDS:
        raise ValueError(f"family: {family!r} - None, or an occurrence of kind {sorted(FAMILY_KINDS)}")
    want = {"kind", *FAMILY_KINDS[family["kind"]]}
    if set(family) != want:
        raise ValueError(f"family: a {family['kind']} occurrence has exactly {sorted(want)}, not {sorted(family)}")
    for field in ("k", "child", "repetition"):
        if field in want and (type(family[field]) is not int or family[field] < 1):
            raise ValueError(f"family: {field} {family[field]!r} - a whole number of at least 1")
    if "parent" in want and (type(family["parent"]) is not str or not family["parent"]):
        raise ValueError(f"family: parent {family['parent']!r} - the parent's run id")
    return {k: family[k] for k in sorted(want)}


def prefix_scripted_problem(engine, policy):
    """Why a cast cannot play a prefix parent, by the experiment's own prefix rule: each deciding role's agent is a
    declared scripted policy of that role, by name (a shared assignment must be one in every role) - not a model, a
    switch, a forced action or another role's script - or None."""
    from planspiel.scenarios import deciding, policies
    for role in deciding(engine):
        agent = policy.get(role) if isinstance(policy, dict) else policy
        known = policies(engine, role)
        if not isinstance(agent, str) or agent not in known:
            return (f"role {role!r}: {agent!r} is not a declared scripted policy of the role ({sorted(known)}) - a "
                    "prefix parent makes no inference")
    return None


def decision_policy(decision):
    """The policy a definition is built with: None - the default (strict-v1, require), which is then written into
    the run's first step like any other - or exactly {"reader", "constraints"} with legal values; ValueError
    otherwise, before anything is built. A run that records no policy was not thereby made with the default: the
    released versions (0.5.3, 0.5.4) had no such policy and read a model's reply with their own reader."""
    if decision is None:
        return {k: v[0] for k, v in DECISION_POLICY.items()}
    if not isinstance(decision, dict) or set(decision) != set(DECISION_POLICY):
        raise ValueError(f"decision policy {decision!r}: exactly reader and constraints")
    for k, legal in DECISION_POLICY.items():
        if type(decision[k]) is not str or decision[k] not in legal:
            raise ValueError(f"decision policy {k}: {decision[k]!r} - one of {', '.join(legal)}")
    return dict(decision)


def model_decision(item, selector, options=None, scenario=DEFAULT, role="patient", expected=None, decision=None):
    """One model decision for one due item: the request text, the item's form, gz.model_decision (strict-v1
    governs, the form required as the provider's constraint; Ollama's think: false explicit unless the
    settings say otherwise), and the binding - each task named for its role (planspiel.names)."""
    from planspiel import names
    from planspiel.settings import resolve
    resolution = resolve(options, role, selector)      # per role and setting - recorded with the decision
    request = prompt(item, scenario, expected, name=names.prompt(role))
    schema = form(item, scenario, expected, name=names.form(role))
    policy = decision_policy(decision)
    made = gz.model_decision(selector, request, schema, options=resolution["sent"],
                             reader=policy["reader"], constraints=policy["constraints"], name=names.decision(role))
    return bind(item, made, resolution, expected, name=names.bind(role))


def model_problem(selector, scenario, role=None, options=None):
    """Why a model agent with this selector cannot answer (contracts.admission_problem), or None: for `role`, or -
    no role, the agent decides for every deciding role (informants do not decide) - for each of them."""
    from planspiel import contracts
    from planspiel.scenarios import deciding, load
    engine = load(scenario)
    problems = [p for r in ([role] if role else deciding(engine))
                for p in [contracts.admission_problem(engine, r, selector, options)] if p]
    return "; ".join(dict.fromkeys(problems)) or None


def declared(scenario):
    """The scenario's declared scripted policy names per deciding role (selectors: a name stays a script in the
    role that declares it)."""
    from planspiel.scenarios import load, scripted_names
    return scripted_names(load(scenario))


def plain_agent(agent):
    """The accepted forms of an agent: a shared agent name (a string), or an explicit dict {role: agent} - an
    ordinary dict subclass (OrderedDict) included, copied to a plain dict from the dict itself (dict.items), so the
    entries checked are the entries expanded. Any other representation is refused before anything is expanded or
    submitted; there is no general mapping support."""
    if isinstance(agent, str):
        return agent
    if isinstance(agent, dict):
        return dict(dict.items(agent))
    raise ValueError(f"an agent is a shared agent name (a string) or a dict {{role: agent}}, not "
                     f"{type(agent).__name__} - pass dict(...) of it")


def agent_problem(agent, scenario):
    """The graph boundary's check, once per agent, before a cast is expanded into maps: the deciding-role limit
    (planspiel.names) - also for an empty mapping, which builds no map - and, for an explicit mapping {role: agent},
    exactly the scenario's deciding roles (a missing role, an extra role or a role that does not decide - an
    informant - is refused). The shared form, one agent for every deciding role, stays as it is."""
    from planspiel.names import deciding_roles_problem
    from planspiel.scenarios import deciding, load
    engine = load(scenario)
    problem = deciding_roles_problem(engine)
    if problem:
        return problem
    if isinstance(agent, dict):
        need = deciding(engine)
        missing = [r for r in need if r not in agent]
        extra = [r for r in agent if r not in need]
        if missing or extra:
            return (f"the cast must name an agent for each deciding role {need}"
                    + (f" - missing {missing}" if missing else "")
                    + (f" - not deciding roles: {extra}" if extra else ""))
    return None


def planned_casts(planned):
    """planned= as the casts it holds, read once: a list's or tuple's own contents (not what a subclass's iteration
    yields). The one collection is what is validated, checked for the call's own models and used for eligibility.
    Anything else - a generator, an iterator, a set, a mapping - is refused: a one-shot iterator cannot be read once
    to check and again to use. None stays None (the call's own cast is the plan)."""
    if planned is None:
        return None
    if isinstance(planned, list):
        return list.copy(planned)
    if isinstance(planned, tuple):
        return list(tuple.__iter__(planned))
    raise ValueError(f"planned: a list or tuple of casts, not {type(planned).__name__} - it is read once to check "
                     "and to use, so an iterator or another container is not accepted")


def plan_problem(agent, options, scenario, planned=None):
    """Settings that would reach no model (planspiel.settings.eligibility_problem), checked against the planned
    assignments: `planned` - the wider plan the caller declares (an experiment passes its own), every cast of it
    valid by the same checks as the call's own cast, and including this call's own models - or, for a direct call,
    the call's own cast. Before the first submission, never against one world of a larger plan."""
    from planspiel import settings as role_settings
    own = role_settings.model_assignments([agent], scenario)
    if planned is None:
        return role_settings.eligibility_problem(options, own, scenario)
    from planspiel.selectors import cast_problems
    try:
        collected = planned_casts(planned)       # read once: validated, checked and used as this one collection
    except ValueError as e:
        return str(e)
    casts = []
    for i, cast in enumerate(collected):         # each declared cast must be one this call could run
        try:
            cast = plain_agent(cast)
        except ValueError as e:
            return f"planned[{i}]: {e}"
        found = (agent_problem(cast, scenario) or "; ".join(cast_problems(cast, declared(scenario)))
                 or "; ".join(model_problems(cast, scenario, options)))
        if found:
            return f"planned[{i}]: {found} - a cast in planned must be valid before it can make settings eligible"
        casts.append(cast)
    whole = role_settings.model_assignments(casts, scenario)
    missing = sorted(own - whole, key=str)
    if missing:
        return (f"planned: the assignments given do not include this call's own models "
                f"{[f'{r}: {s}' for r, s in missing]}")
    return role_settings.eligibility_problem(options, whole, scenario)


def model_problems(agent, scenario, options=None):
    """model_problem for every model role of an agent spec or a cast {role: spec}."""
    from planspiel.selectors import model_of, served
    out = []
    for role, spec, names in served(agent, declared(scenario)):
        model = model_of(spec, names)
        if model is not None:
            problem = model_problem(model["identity"], scenario, role, options)
            if problem:
                out.append(problem)
    return out


def decisions_of(previous, agent, options, scenario, role=None, cast=False, keys=None, expected=None, decision=None):
    """A map over the deciders due now (of `role`, if given), each decided by the agent of this moment
    (`agent`, a switching spec resolved per moment by due) - scripted (`decide`) or a model (the model
    body), named by planspiel.names. Every static refusal is raised here, before the graph exists."""
    from planspiel import names as task_names
    from planspiel.selectors import cast_problems, model_of
    per_role = declared(scenario)
    names = per_role.get(role, ()) if role else per_role       # this map's role, or every role it serves
    problems = cast_problems({role: agent} if role else agent, names if role is None else {role: names})
    if problems:                               # before the graph exists: a refusal submits nothing
        raise ValueError("; ".join(problems))
    model = model_of(agent, names if role else set.intersection(*map(set, per_role.values())) if per_role else ())
    from planspiel.capacity import map_limit
    from planspiel.scenarios import deciding, load
    served = [role] if role is not None else deciding(load(scenario))
    values = {r: (keys or {}).get(r) for r in served}
    known = sum(v for v in values.values() if v is not None)
    if keys is not None:                       # the declarations apply (capacity.graph_keys) - before the graph
        from gleitzeit import limits as gl
        from planspiel.capacity import CapacityRefused
        if model is not None and values[served[0]] is None:
            raise CapacityRefused(f"capacity: role {served[0]!r} has a model agent but no declared maximum of pending "
                                  "decision keys - declare MAX_PENDING in the scenario, or max_pending for the run "
                                  "(keys for a direct graph)")
        if known > gl.DEFAULTS["map_items"]:
            name = (task_names.model_map(role) if model is not None else
                    "decide" if role is None else task_names.scripted_map(role, cast))
            raise CapacityRefused(f"capacity: map {name!r} may have {known} pending decision keys - more than "
                                  f"Gleitzeit's maximum map limit {gl.DEFAULTS['map_items']}")
    limit, max_items = map_limit(known if served and all(v is not None for v in values.values()) else None, known)
    if role is None and keys is not None:
        limit["roles"] = values                # a shared map: each role's own maximum, checked before the total
    if model is not None:
        problem = model_problem(model["identity"], scenario, role, options)
        if problem:                            # the answer contract and settings, before the graph exists
            raise ValueError(problem)
        return gz.map(lambda item: model_decision(item, model["identity"], options, scenario, role, expected,
                                                  decision),
                      due(previous, role, agent, limit, expected, name=task_names.due(role, cast)),
                      max_items=max_items, name=task_names.model_map(role))
    if role is None:                           # one scripted agent for every role: the 0.5.4 graph
        return gz.map(lambda item: decide(item, scenario, expected),
                      due(previous, None, agent, limit, expected, name="due"),
                      max_items=max_items, name="decide")
    return gz.map(lambda item: decide(item, scenario, expected),
                  due(previous, role, agent, limit, expected, name=task_names.due(role, cast)),
                  max_items=max_items, name=task_names.scripted_map(role, cast))


def course(previous, agent, options=None, scenario=DEFAULT, planned=None, keys=None, expected=None, decision=None):
    """agent: who decides - a scripted policy of the scenario (illness_x: scan_now, scan_12h, no_scan) or
    a model agent (ollama:<model>, openai:<endpoint>/<model>); or a cast {role: agent} - every role its own
    agent, one map per role (a role with nobody due at a moment: an empty map). A model agent given without
    roles decides for every deciding role, with a model map per role. options: the model's sampling settings
    (temperature, seed, ...) - given explicitly for experiments, else the model's own defaults apply
    (recorded). The same course for initial and restored worlds (encounter, encounter_from)."""
    agent = plain_agent(agent)
    from planspiel import settings as role_settings
    problem = (agent_problem(agent, scenario)  # the graph boundary: before the cast is expanded into maps
               or role_settings.problem(options, scenario)
               or plan_problem(agent, options, scenario, planned))
    if problem:
        raise ValueError(problem)
    if isinstance(agent, str):
        from planspiel.scenarios import deciding, load
        from planspiel.selectors import model_of
        per_role = declared(scenario)
        everywhere = set.intersection(*map(set, per_role.values())) if per_role else set()
        roles = deciding(load(scenario))
        try:
            is_model = model_of(agent, everywhere) is not None
        except ValueError:
            is_model = False                   # refused with its reason by decisions_of
        if not is_model:
            return advance(previous, [decisions_of(previous, agent, options, scenario, keys=keys, expected=expected,
                                                   decision=decision)],
                           expected, [None])
        if len(roles) == 1:
            return advance(previous, [decisions_of(previous, agent, options, scenario, roles[0], keys=keys,
                                                   expected=expected, decision=decision)], expected, [roles[0]])
        agent = {role: agent for role in roles}
    parts = [decisions_of(previous, spec, options, scenario, role, cast=True, keys=keys, expected=expected,
                          decision=decision)
             for role, spec in sorted(agent.items())]
    return advance(previous, parts, expected, [role for role, _ in sorted(agent.items())])


MAX_MOMENTS = 90     # per run: Gleitzeit's defaults allow 100 loop iterations, 200 graph versions
                     # (two per moment) - raise with GLEITZEIT_MAX_LOOP_ITERATIONS and
                     # GLEITZEIT_MAX_COMMITS_PER_RUN on the server, then pass max_moments


def world_args(patients=1, spacing_min=30, scan_2_units=None, world=None):
    """initial_state's arguments: `world` if given, else the illness_x
    shorthand (patients, spacing, scanners)."""
    if world is not None:
        return dict(world)
    return {k: v for k, v in {"patients": patients, "spacing_min": spacing_min, "scan_2_units": scan_2_units}.items()
            if v is not None}


@gz.workflow
def encounter(seed, policy, patients=1, spacing_min=30, scan_2_units=None, options=None, max_moments=MAX_MOMENTS,
              scenario=DEFAULT, world=None, snapshot=None, planned=None, keys=None, decision=None, family=None):
    """One world. scenario: a module name (scenarios.load); world: its
    initial_state's arguments (default: patients / spacing_min / scan_2_units); snapshot: a Studio
    snapshot's hash - an input of the first task, so Gleitzeit shows which snapshot a run belongs to; planned: the
    whole plan the options are checked against (an experiment passes its own - plan_problem), else this cast."""
    policy = plain_agent(policy)              # before anything is built: a string or a dict
    planned = planned_casts(planned)          # read once, before anything is built
    decision = decision_policy(decision)      # the decision policy: checked before anything is built
    family = family_input(family)             # a family's occurrence: checked before anything is built
    if family is not None and (family["kind"] != "prefix_parent" or type(max_moments) is not int
                               or family["k"] != max_moments):
        raise ValueError(f"family: {family} on an initial run limited to {max_moments!r} moments - an initial run "
                         "carries only a prefix parent, whose k is its run's limit (a whole number)")
    from planspiel.capacity import graph_keys
    from planspiel.scenarios import load
    engine = load(scenario)
    if family is not None:                    # a prefix parent is scripted in every role: it makes no inference
        scripted_problem = prefix_scripted_problem(engine, policy)
        if scripted_problem:
            raise ValueError(f"family: {family} - {scripted_problem}")
    try:                                      # the world: one the scenario refuses falls back (admit refuses it)
        state = engine.initial_state(seed, **world_args(patients, spacing_min, scan_2_units, world))
    except (TypeError, ValueError, KeyError):
        state = None                          # nothing infers: the maps keep their item limit only
    keys = graph_keys(engine, state, keys)    # per role: the scenario's maximum, unless keys overrides it
    from planspiel.identity import compatibility
    expected = compatibility()                # the client's code: every task checks its worker against it
    start = admit(seed, scenario, world_args(patients, spacing_min, scan_2_units, world), model_input(scenario),
                  snapshot, expected, decision, family)   # policy and family occurrence: recorded inputs
    return gz.loop(lambda previous: course(previous, policy, options, scenario, planned, keys, expected, decision),
                   start=start, until="done == True", max_iterations=max_moments, name="course")


def records_of(results):
    """The transition records in decision order, from {task name: result}."""
    out, i = [], 1
    while f"advance#{i}" in results:
        if results[f"advance#{i}"]["record"] is not None:      # None: the world was over already
            out.append(results[f"advance#{i}"]["record"])
        i += 1
    return out


def run_world(seed, agent, patients=1, max_runs=10, spacing_min=30, scan_2_units=None, options=None,
              max_moments=MAX_MOMENTS, statuses=None, scenario=DEFAULT, world=None, limits=None, max_pending=None,
              capacity_log=None):
    """A whole world - in one run, or several. Each run holds K complete decision moments (planspiel.capacity:
    computed for this cast and world from the definition of its path - the initial run, then each restored
    continuation - and Gleitzeit's fixed-profile limits; `max_moments` and `limits` only tighten it). When a
    run's loop ends at K before the world, the next run continues from its last state (lineage kind
    "continuation": the run before, the decision moment, the state's hash). `max_pending`: declared maximum
    pending keys per role, over the scenario's MAX_PENDING. `capacity_log`: a list - each run's capacity record is
    appended. Returns (the runs' ids, all records in order, the final state)."""
    import asyncio
    from planspiel import capacity, core
    from planspiel.branch import encounter_from, task_results
    taken = capacity.take_inputs(("max_runs", "max_moments"), max_moments=max_moments, max_runs=max_runs,
                                 limits=limits, max_pending=max_pending)
    limits, max_pending = taken["limits"], taken["max_pending"]     # the one copy every run below is planned with
    agent = plain_agent(agent)                # before anything is checked or submitted: a string or a dict

    from planspiel import branch
    from planspiel.selectors import cast_problems
    from planspiel import settings as role_settings
    problems = ([p for p in [agent_problem(agent, scenario), role_settings.problem(options, scenario)
                             or plan_problem(agent, options, scenario)] if p]
                or cast_problems(agent, declared(scenario))      # before anything is submitted
                or model_problems(agent, scenario, options))
    if problems:
        raise ValueError("; ".join(problems))
    from planspiel import capacity

    def planned_run(path, **at):               # before each submission: K for this path, or a refusal
        record = capacity.plan(path, agent, scenario, options=options, max_moments=max_moments, limits=limits,
                               max_pending=max_pending, **at)
        if capacity_log is not None:
            capacity_log.append(record)
        return record

    def finished(run):                         # a named capacity refusal at a moment is not a run that ended
        found = [e for e in (getattr(run, "errors", None) or {}).values() if capacity.REFUSAL in e] if run.status not in (
            "completed", "completed_with_warnings") else []
        if found:
            raise capacity.CapacityRefused(f"run {run.workflow_id}: {found[0]}")
        return run

    # the initial run - and, for a world allowed to continue, a restored moment too - before any submission
    first = capacity.plan_world(agent, scenario, seed=seed, world=world_args(patients, spacing_min, scan_2_units, world),
                                continues=max_runs > 1, options=options, max_moments=max_moments, limits=limits,
                                max_pending=max_pending)
    if capacity_log is not None:
        capacity_log.append(first)
    # the configured Gleitzeit (GLEITZEIT_API_URL) explicitly: the address never depends on a default (F12)
    run = finished(encounter.run(seed, agent, patients, spacing_min, scan_2_units, options, first["K"], scenario, world,
                                 keys=first["keys"], timeout=1800, api_url=branch.API))
    submitted_k = first["K"]                   # each run's submitted capacity: an unfinished run holds exactly K
    runs, records, segments = [run.workflow_id], [], []
    from planspiel import trajectory
    from planspiel.scenarios import load as load_scenario
    engine = load_scenario(scenario)
    while True:
        # completed_with_warnings: the loop reached K before the world ended
        # (Gleitzeit says so since 0.5.1) - the next run continues it
        if statuses is not None:
            statuses.append(run.status)
        if run.status not in trajectory.SUCCESS:
            raise RuntimeError(f"run {run.workflow_id}: {run.status}")
        results = asyncio.run(task_results(run.workflow_id))
        part = records_of(results)
        records += part
        state = run.result["state"]
        # the one completeness check, as the experiment runner makes it (planspiel.trajectory): before continuing,
        # and at the end - a run limit reached is an intended prefix stop
        segments.append({"run": run.workflow_id, "status": run.status, "results": results,
                         "tasks": getattr(run, "tasks", None) or {}, "state": state, "K": submitted_k})
        verdict = trajectory.check(segments, engine, scenario, allow_prefix=True)
        if not verdict["ok"]:
            raise RuntimeError(verdict["problem"])
        if state["done"] or len(runs) >= max_runs:
            return runs, records, state
        # the checkpoint's verified source - its step record, or the recorded start - before planning with it
        source = branch.source_from(results, state, run.workflow_id, read_back=True)   # read from Gleitzeit
        nxt = planned_run("restored", state=state, source=source)
        run = finished(encounter_from.run(state, agent, run.workflow_id, state["decisions"], core.digest(state),
                                          "continuation", options, nxt["K"], scenario, keys=nxt["keys"],
                                          source=source, timeout=1800, api_url=branch.API))
        submitted_k = nxt["K"]
        runs.append(run.workflow_id)


def action_summary(records):
    """The closing summary's actions - a human-readable summary, not an encoding to read values back from (the
    records hold the applied values). Per moment, each actor's applied value, in key order. The legacy form stays
    compact - an ordinary action token alone (`p1:order_scan_2`) or with numeric hours (`p1:wait(2h)`), as the two
    older built-ins use it; every other value is shown whole as its JSON (a declared action's fields, an action that
    is not a plain token or hours that are not a number, a list, null for a rejected or missing answer), so two
    different applied values of one form are not shown alike. Rejections are listed apart (invalid_actions). A
    moment at which nothing was applied is an empty line."""
    def compact(applied):
        if not isinstance(applied, dict) or set(applied) not in ({"action"}, {"action", "hours"}):
            return False
        action, hours = applied["action"], applied.get("hours", 0)
        return (isinstance(action, str) and action.isidentifier() and action.isascii()
                and isinstance(hours, (int, float)) and not isinstance(hours, bool))

    def shown(actor, applied):
        if compact(applied):
            return f"{actor}:{applied['action']}" + (f"({applied['hours']}h)" if "hours" in applied else "")
        return f"{actor}:{json.dumps(applied, sort_keys=True, separators=(',', ':'), ensure_ascii=False)}"
    return [" ".join(shown(k, v) for k, v in sorted(r["applied_actions"].items())) for r in records]


def main(argv=None):
    """The command line: one world from a scenario, a seed and an agent."""
    from planspiel import core
    from planspiel.scenarios import load, subjects

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--scenario", default=DEFAULT, help="a scenario module (default: illness_x, displayed as Illness X)")
    parser.add_argument("--world", default=None,
                        help="initial_state's arguments as JSON (instead of --patients/--together/--scan-2-units)")
    parser.add_argument("--policy", "--agent", dest="policy", default="scan_now",
                        help="a scripted policy (the default scenario's scan_now, scan_12h, no_scan) or a model agent: ollama:<model> or "
                        "openai:<endpoint>/<model> (an endpoint alias configured on the Gleitzeit workers)")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--patients", type=int, default=1)
    parser.add_argument("--together", action="store_true", help="the subjects arrive at the same time")
    parser.add_argument("--scan-2-units", type=int, default=None,
                        help="shared scanners - the default scenario's scan_2_units (default: its 1)")
    parser.add_argument("--max-moments", type=int, default=MAX_MOMENTS,
                        help="a cap on decision moments per run, a whole number of at least 1 - a run holds the "
                             "capacity computed for the cast and world, at most this (docs/api.md, Run capacity)")
    parser.add_argument("--options", action="append", default=None,
                        help='a model agent\'s sampling settings as JSON, e.g. \'{"temperature": 0, "seed": 1}\'')
    args = parser.parse_args(argv)
    spacing = 0 if args.together else 30

    from planspiel import settings as role_settings
    try:                                        # every copy - argparse would keep only the last
        copies = [role_settings.loads_json(text) for text in (args.options or [])]
    except ValueError as e:                     # malformed, or two values for one setting at one place
        sys.exit(f"--options: {e}")
    for i, later in enumerate(copies[1:], 2):
        if not role_settings.same(copies[0], later):
            sys.exit(f"--options given {len(copies)} times with different values (copy 1 and copy {i}) - "
                     + role_settings.copies_difference(copies[0], later))
    options = copies[0] if copies else None
    engine = load(args.scenario)
    world = world_args(args.patients, spacing, args.scan_2_units, json.loads(args.world) if args.world else None)
    from planspiel.selectors import cast_problems
    problems = ([p for p in [agent_problem(args.policy, args.scenario),          # a static refusal: nothing is submitted
                             role_settings.problem(options, args.scenario)
                             or plan_problem(args.policy, options, args.scenario)] if p]
                or cast_problems(args.policy, declared(args.scenario))
                or model_problems(args.policy, args.scenario, options))
    if problems:
        sys.exit("; ".join(problems))
    statuses = []
    try:
        runs, records, final = run_world(args.seed, args.policy, options=options, max_moments=args.max_moments,
                                         statuses=statuses, scenario=args.scenario, world=world)
    except ValueError as e:                     # a static refusal (capacity included): nothing more was submitted
        sys.exit(str(e))
    chain = all(b["previous_state_hash"] == a["resulting_state_hash"] for a, b in zip(records, records[1:]))
    replayed = core.playback(engine.initial_state(args.seed, **world), records, engine)
    print(json.dumps({
        "runs": runs, "run_statuses": statuses,
        "world_ended": final["done"], "end": final["end"], "clock_h": round(final["clock"] / 60, 2),
        "decision_moments": len(records),
        "outcomes": {s: engine.outcome(final, s) for s in subjects(engine, final)},
        "allocations": [a for r in records for a in r["allocations"]],
        "actions": action_summary(records),
        "invalid_actions": [{"decision": r["decision"], **r["invalid_actions"]} for r in records if r["invalid_actions"]],
        "records_chain": chain,
        "final_hash": core.digest(final),
        "playback_hash_matches": core.digest(replayed) == core.digest(final),
    }, indent=1))
    if not final["done"]:
        sys.exit(f"the world did not end within {len(runs)} runs - stopped at {final['clock'] / 60:.1f} h")


if __name__ == "__main__":
    main()
