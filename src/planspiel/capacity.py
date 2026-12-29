"""Run capacity (0.5.5): how many complete decision moments fit in one Gleitzeit run - one calculation for both
clients (workflow.run_world and the experiment runner), per path and run, from the definition actually built.

A run's graph grows by expansions: version 0 (the definition), one version per loop iteration and one per map's
items; its tasks grow by each iteration's body and each map's items. With Gleitzeit's limits - V graph versions,
I loop iterations, T tasks per run (gleitzeit.limits) - and the definition's shape for the path:

    b       the path's base: its top-level tasks, the loop's collector once (initial 2, restored 3 here)
    f       the loop body's tasks per moment - each map's collector once, even when it will be empty
    M       the potential maps per moment (an empty map adds no version: counting it is conservative)
    H       other expansions of the path outside the loop
    n_max   per map, the declared maximum pending decision keys (keys, not actors: an actor with several subjects
            supplies several); t_item the tasks one item instantiates (a model item is 8)

    K_v = floor((V - 1 - H) / (1 + M))
    t   = f + sum(n_max(map) * t_item(map))
    K_t = floor((T - b) / t)
    K   = min(user cap, MAX_MOMENTS, I, K_v, K_t)

Limits are Gleitzeit's fixed deployment profile, gleitzeit.limits.DEFAULTS: what a server and the workers it starts
apply when launched from an environment without GLEITZEIT_MAX_* overrides. This client cannot certify a
deployment it did not launch - workers started separately, or a server with overrides: there K is not guaranteed and
a run may fail at a limit, which is a failure, never a clean continuation. A user's caps only tighten the limits.

Declared maxima come from the scenario (MAX_PENDING(state) -> {role: n}, for any state of the world) or the caller
(max_pending); a model cast without them is refused. A scripted map without a declaration is bounded by the map's
item limit. Every moment checks its actual keys against the declared maximum and the map's item limit before the map
expands (workflow.due): a named Planspiel capacity refusal. K < 1, a bounded parent needing more than K moments in
one run, a declaration above the maximum map limit are refused before anything is submitted."""
from typing import Any, Dict, List, Optional, Sequence, Tuple

LIMIT_CAPS = ("graph_versions", "loop_iterations", "run_tasks")
SOURCE = ("gleitzeit.limits.DEFAULTS - Gleitzeit's fixed deployment profile: the limits a server and "
          "the workers it starts apply when launched from an environment without GLEITZEIT_MAX_* overrides")
REFUSAL = "Planspiel capacity refusal"

__all__ = ["CapacityRefused", "LIMIT_CAPS", "SOURCE", "REFUSAL", "deployment_limits", "profile", "version_bound",
           "task_bound", "shape", "declared_keys", "map_limit", "plan", "plan_world", "require_moments", "whole",
           "check_inputs", "take_inputs", "check_bound", "check_keys"]


class CapacityRefused(ValueError):
    """A run that cannot be held within the limits: refused before anything is submitted (or, at a moment, before
    the map expands). `record`: the capacity record it was computed from, where there is one."""

    def __init__(self, message: str, record: Optional[Dict] = None):
        super().__init__(message)
        self.record = record


def whole(value: Any, field: str, minimum: int = 1) -> int:
    """A whole number of at least `minimum`, as given - not a boolean, a fraction, an integral float (2.0) or a numeric
    string ("3"): ValueError naming the field, before anything converts it."""
    if type(value) is not int or value < minimum:
        raise ValueError(f"{field}: a whole number of at least {minimum}, not {value!r}")
    return value


def check_inputs(required: Tuple[str, ...] = (), **fields: Any) -> None:
    """The one rule for the capacity inputs, wherever a field applies (the planner, run_world, experiments - Python
    and YAML): max_moments, gleitzeit_max_moments and max_runs positive whole numbers (None: not given); limits a
    mapping {graph_versions | loop_iterations | run_tasks: positive whole number}; max_pending a mapping {role: whole
    number of at least 0} - also when empty. `required`: the counts that are not optional where they are given (the
    direct client's max_runs and max_moments) - None there is refused too. ValueError naming the field."""
    for name in ("max_moments", "gleitzeit_max_moments", "max_runs"):
        if name in fields and (fields[name] is not None or name in required):
            whole(fields[name], name, 1)
    for name, keys, minimum in (("limits", LIMIT_CAPS, 1), ("max_pending", None, 0)):
        value = fields.get(name)
        if value is None:
            continue
        if not isinstance(value, dict):
            raise ValueError(f"{name}: a mapping " + ("{" + " | ".join(keys) + ": whole number}" if keys else
                                                      "{role: whole number}") + f", not {value!r}")
        if keys is None:
            role_names(value, name)            # before anything sorts or compares them
        for key, v in value.items():
            if keys is not None and key not in keys:
                raise ValueError(f"{name}.{key}: a cap is one of {', '.join(keys)} (map_items and the others are "
                                 "fixed by Gleitzeit)")
            whole(v, f"{name}.{key}", minimum)


def take_inputs(required: Tuple[str, ...] = (), **fields: Any) -> Dict[str, Any]:
    """The capacity inputs as plain data, read once: limits and max_pending - a dict, or an ordinary subclass read as
    the dict itself (dict.items), as for casts - copied before any truth test, validation or use; then
    check_inputs. Callers validate, plan, record and build from what this returns, never from the originals."""
    out = dict(fields)
    for name in ("limits", "max_pending"):
        if isinstance(out.get(name), dict):
            out[name] = dict(dict.items(out[name]))
    check_inputs(required, **out)
    return out


def deployment_limits(caps: Optional[Dict[str, int]] = None) -> Dict[str, int]:
    """Gleitzeit's fixed-profile limits, each tightened by a user's cap (graph_versions, loop_iterations, run_tasks);
    a cap above the profile, or for another limit, is refused - caps only tighten."""
    from gleitzeit import limits as gl
    out = dict(gl.DEFAULTS)
    for name, value in (caps or {}).items():
        if name not in LIMIT_CAPS:
            raise ValueError(f"limits.{name}: a cap is one of {', '.join(LIMIT_CAPS)} (map_items and the others are "
                             "fixed by Gleitzeit)")
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"limits.{name}: a whole number of at least 1, not {value!r}")
        if value > out[name]:
            raise ValueError(f"limits.{name} {value}: above the deployment's {out[name]} - a cap can only tighten a "
                             "limit")
        out[name] = value
    return out


def profile() -> Dict[str, Any]:
    """What the limits rest on, for the record."""
    from gleitzeit import limits as gl
    return {"source": SOURCE, "defaults": dict(gl.DEFAULTS),
            "this_client_environment": gl.fixed_profile_problems(),
            "certifies": "only a deployment launched from an environment without overrides (fixed_profile_problems() "
                         "empty there); not separately started workers or another host"}


def version_bound(versions: int, other_expansions: int, maps: int) -> int:
    return (versions - 1 - other_expansions) // (1 + maps)


def task_bound(tasks: int, base: int, fixed: int, maps: Sequence[Tuple[int, int]]) -> int:
    """maps: (n_max, t_item) per map."""
    return (tasks - base) // (fixed + sum(n * t for n, t in maps))


def _is_expansion(task: Dict) -> bool:
    return isinstance(task.get("loop"), dict) or "map" in task


def shape(definition: Dict) -> Dict[str, Any]:
    """The path's shape, counted from a built definition: base, loop body, each map's tasks per item."""
    tasks = definition["tasks"]
    loops = [t for t in tasks if isinstance(t.get("loop"), dict)]
    if len(loops) != 1:
        raise ValueError(f"a world's definition has one loop, not {len(loops)}")
    body = loops[0]["loop"]["tasks"]
    # a map with a body of tasks instantiates them per item; a single-task map (no `tasks`: the map node itself is
    # the item's template, e.g. a scripted `decide`) instantiates one
    maps = [{"name": t["name"], "item_tasks": len(t["tasks"]) if isinstance(t.get("tasks"), list) else 1,
             "max_items": t.get("max_items")} for t in body if "map" in t]
    return {"loop": loops[0]["name"], "base": len(tasks), "fixed": len(body), "maps": maps,
            "other_expansions": sum(1 for t in tasks if _is_expansion(t) and t is not loops[0])}


def check_bound(value: Any, where: str) -> int:
    """A declared maximum of pending decision keys: a whole number from 0 to Gleitzeit's maximum map limit (1,000),
    as given - checked before it is summed, compared or used (CapacityRefused naming where it came from)."""
    from gleitzeit import limits as gl
    if type(value) is not int or value < 0:
        raise CapacityRefused(f"{where}: a whole number of at least 0, not {value!r}")
    if value > gl.DEFAULTS["map_items"]:
        raise CapacityRefused(f"{where}: {value} pending decision keys - more than Gleitzeit's maximum map limit "
                              f"{gl.DEFAULTS['map_items']}")
    return value


def role_names(given: Dict, where: str) -> None:
    """Role names are strings - checked before they are sorted or compared (ValueError naming the field)."""
    for name in given:
        if type(name) is not str:
            raise ValueError(f"{where}: role names are strings, not {name!r}")


def graph_keys(engine, state: Optional[Dict], keys: Any, where: str = "keys") -> Optional[Dict[str, Optional[int]]]:
    """The declarations a direct graph (workflow.encounter, branch.encounter_from) applies: per deciding role, the
    scenario's MAX_PENDING(state), each overridden by a whole number given in `keys` for that role. An omitted
    entry, an empty mapping or None inherits the scenario's value - it never erases it; every effective value is
    validated (check_bound). `keys`: None, or a dict (an ordinary subclass read as the dict itself) {deciding
    role: whole number or None}; anything else, a non-string name, an informant or another unknown role is refused
    naming the field. `state` None - a world the scenario's initial_state refuses: None (admit refuses the world at
    runtime; nothing infers). Keys from capacity.plan - complete, None for a genuinely undeclared role - give the
    same declarations back."""
    from planspiel.scenarios import deciding, roles
    given: Dict[str, Optional[int]] = {}
    if keys is not None:
        if not isinstance(keys, dict):
            raise ValueError(f"{where}: a mapping {{role: whole number or None}}, not {keys!r}")
        given = dict(dict.items(keys))
        role_names(given, where)
        decides, every = deciding(engine), roles(engine)
        name = engine.__name__.rsplit(".", 1)[-1]         # the scenario as a caller names it
        for role in sorted(given):
            if role in every and role not in decides:
                raise ValueError(f"{where}: {role!r} is an informant of {name} - it answers, it does not decide; "
                                 f"only deciding roles ({decides}) have pending decision keys")
        stray = sorted(set(given) - set(decides))
        if stray:
            raise ValueError(f"{where}: {stray} - not deciding roles ({decides})")
        for role, value in given.items():
            if value is not None:
                check_bound(value, f"{where}: role {role!r}")
    if state is None:
        return None
    return declared_keys(engine, state, {r: v for r, v in given.items() if v is not None})


def check_keys(keys: Optional[Dict], where: str = "keys") -> Optional[Dict[str, Optional[int]]]:
    """Declared keys given to a graph (encounter/encounter_from `keys`): None, or {role: a valid bound or None}."""
    if keys is None:
        return None
    if not isinstance(keys, dict):
        raise ValueError(f"{where}: a mapping {{role: whole number or None}}, not {keys!r}")
    keys = dict(dict.items(keys))
    for role, value in keys.items():
        if value is not None:
            check_bound(value, f"{where}: role {role!r}")
    return keys


def declared_keys(engine, state: Dict, max_pending: Optional[Dict[str, int]] = None) -> Dict[str, Optional[int]]:
    """{deciding role: the declared maximum pending decision keys at any moment of this world, or None}: the
    scenario's MAX_PENDING(state), each role overridden by the caller's max_pending. Every known value - the
    scenario's as well as the caller's - is validated (check_bound) before anything uses it."""
    from planspiel.scenarios import deciding
    roles = deciding(engine)
    source = f"MAX_PENDING of scenario {getattr(engine, 'SCENARIO', {}).get('name') or engine.__name__}"
    declared: Dict[str, Optional[int]] = {}
    given = dict(dict.items(max_pending)) if isinstance(max_pending, dict) else (max_pending or {})
    stray = sorted(set(given) - set(roles))
    if stray:
        raise ValueError(f"max_pending: {stray} - not deciding roles ({roles})")
    if hasattr(engine, "MAX_PENDING"):
        raw = engine.MAX_PENDING(state)
        if not isinstance(raw, dict):
            raise CapacityRefused(f"{source}: a mapping {{role: whole number}}, not {raw!r}")
        raw = dict(dict.items(raw))
        for r in roles:
            if r in raw and r not in given:  # the effective value: the scenario's, unless the caller overrides it
                declared[r] = check_bound(raw[r], f"{source}: role {r!r}")
    for role, n in given.items():
        declared[role] = check_bound(n, f"max_pending: role {role!r}")
    return {r: declared.get(r) for r in roles}


def map_limit(declared: Optional[int], known: int = 0) -> Tuple[Dict[str, Optional[int]], Optional[int]]:
    """(the bound a map's due task checks, the map's max_items): the declared maximum, and the map's item limit -
    the default (100) unless a larger declaration (or, where some role of a shared map is undeclared, the sum of
    the known ones) raises it (at most the maximum, 1,000)."""
    from gleitzeit import limits as gl
    default = gl.DEFAULTS["map_items_default"]
    needed = declared if declared is not None else known
    max_items = needed if needed > default else None
    return {"declared": declared, "map_items": max_items or default}, max_items


def _map_roles(engine, name: str) -> Tuple[List[str], bool]:
    """(the roles a map of the world's graph serves, whether it is a model map)."""
    from planspiel import names
    from planspiel.scenarios import deciding
    roles = deciding(engine)
    for r in roles:
        if name == names.model_map(r):
            return [r], True
        if name in (names.scripted_map(r, True), names.scripted_map(r, False)) and name != "decide":
            return [r], False
    if name == "decide":
        return sorted(roles), False
    raise ValueError(f"map {name!r}: not a map of this world's roles {roles}")


def plan(path: str, agent: Any, scenario: str, *, seed: Optional[int] = None, world: Optional[Dict] = None,
         state: Optional[Dict] = None, options: Optional[Dict] = None, planned: Optional[List] = None,
         max_moments: Optional[int] = None, limits: Optional[Dict[str, int]] = None,
         max_pending: Optional[Dict[str, int]] = None, source: Optional[Dict] = None) -> Dict[str, Any]:
    """K for one run of a world - path "initial" (seed and world: initial_state's arguments) or "restored" (the
    checkpoint state) - and everything it rests on. CapacityRefused when no complete moment fits, a model map has
    no declared bound or a declaration exceeds the maximum map limit."""
    from gleitzeit import limits as gl
    from planspiel import branch, core, workflow
    from planspiel.scenarios import load
    taken = take_inputs(max_moments=max_moments, limits=limits, max_pending=max_pending)   # read once, checked
    limits, max_pending = taken["limits"], taken["max_pending"]
    engine = load(scenario)
    agent = workflow.plain_agent(agent)
    lim = deployment_limits(limits)
    if path == "initial":
        try:
            start = engine.initial_state(seed, **(world or {}))
        except TypeError as e:                 # the world admit would be given - refused before submission
            raise ValueError(f"world {world}: the scenario's initial_state refuses it ({e})") from None
    elif path == "restored":
        branch.check_source(source, state, lineage=False)   # first: nothing is planned with an unverified one
        start = state
    else:
        raise ValueError(f"path {path!r}: initial or restored")
    keys = declared_keys(engine, start, max_pending)
    if path == "initial":
        definition = workflow.encounter.to_dict(seed, agent, None, None, None, options, 1, scenario, world,
                                                planned=planned, keys=keys)
    else:
        # the lineage's parent and cut come from the same source
        definition = branch.encounter_from.to_dict(state, agent, source.get("run"), source["decision"],
                                                   source["state_hash"],
                                                   "continuation", options, 1, scenario, planned=planned, keys=keys,
                                                   source=source)
    s = shape(definition)
    maps = []
    for m in s["maps"]:
        roles, model = _map_roles(engine, m["name"])
        declared = {r: keys.get(r) for r in roles}
        for r, v in declared.items():                 # each role's own maximum, before any sum or fallback
            if v is not None and v > gl.DEFAULTS["map_items"]:
                raise CapacityRefused(f"capacity: role {r!r} may have {v} pending decision keys - more than "
                                      f"Gleitzeit's maximum map limit {gl.DEFAULTS['map_items']}")
        known = sum(v for v in declared.values() if v is not None)
        if all(v is not None for v in declared.values()):
            n, source = known, "declared"
        elif model:
            raise CapacityRefused(f"capacity: role {roles[0]!r} has a model agent but no declared maximum of pending "
                                  "decision keys - declare MAX_PENDING in the scenario, or max_pending for the run")
        else:                                         # the map's item limit: the default, or the known roles' sum
            n, source = max(gl.DEFAULTS["map_items_default"], known), "map_items_default"
        if n > gl.DEFAULTS["map_items"]:
            raise CapacityRefused(f"capacity: map {m['name']!r} may have {n} pending decision keys - more than "
                                  f"Gleitzeit's maximum map limit {gl.DEFAULTS['map_items']}")
        maps.append({**m, "roles": roles, "model": model, "n_max": n, "n_max_source": source,
                     "roles_declared": declared})
    M, H = len(maps), s["other_expansions"]
    t_moment = s["fixed"] + sum(m["n_max"] * m["item_tasks"] for m in maps)
    k_v = version_bound(lim["graph_versions"], H, M)
    k_t = task_bound(lim["run_tasks"], s["base"], s["fixed"], [(m["n_max"], m["item_tasks"]) for m in maps])
    bounds = {"MAX_MOMENTS": workflow.MAX_MOMENTS, "loop_iterations": lim["loop_iterations"], "graph_versions": k_v,
              "run_tasks": k_t, "max_moments": max_moments}
    k = min(v for v in bounds.values() if v is not None)
    limiting = next(name for name, v in bounds.items() if v == k)
    record = {"path": path, "K": k, "K_v": k_v, "K_t": k_t, "limiting": limiting, "bounds": bounds,
              "base": s["base"], "fixed": s["fixed"], "maps": maps, "M": M, "other_expansions": H,
              "t_moment": t_moment, "keys": keys, "limits": lim, "limits_source": SOURCE,
              "tightened": {n: v for n, v in (limits or {}).items()}, "profile": profile(),
              "tasks_at_K": s["base"] + k * t_moment, "tasks_at_K_plus_1": s["base"] + (k + 1) * t_moment,
              "versions_at_most_at_K": 1 + H + k * (1 + M)}
    if k < 1:
        raise CapacityRefused(f"capacity: no complete moment fits one run - K = {k} ({limiting}: {bounds}); "
                              f"one moment needs {t_moment} tasks above a base of {s['base']} and {1 + M} versions",
                              record)
    return record


def plan_world(agent: Any, scenario: str, *, seed: int, world: Optional[Dict] = None, continues: bool = True,
               **kw) -> Dict[str, Any]:
    """The initial run's capacity record - and, for a world allowed to continue (more than one run; not finished at
    its start), the check that a restored moment fits as well: the restored path's own constructed shape with the
    world's conservative declarations, at a stand-in checkpoint (the initial state; each real continuation is
    recalculated for its own checkpoint). Refused before anything is submitted when either path has no room
    (`restored_check` in the record says what was checked, or why not)."""
    from planspiel.scenarios import load
    kw.update(take_inputs(**{n: kw[n] for n in ("max_moments", "limits", "max_pending") if n in kw}))
    first = plan("initial", agent, scenario, seed=seed, world=world, **kw)
    start = load(scenario).initial_state(seed, **(world or {}))
    if not continues:
        first["restored_check"] = {"reason": "single run - the world does not continue (max_runs 1, or a preview)"}
    elif start.get("done"):
        first["restored_check"] = {"reason": "finished at its start - no continuation"}
    else:
        try:                                   # a stand-in, never submitted: this code's own initial state
            rest = plan("restored", agent, scenario, state=start, source=_stand_in(start), **kw)
        except CapacityRefused as e:
            r = e.record
            if r is None:
                raise
            raise CapacityRefused(
                f"capacity: the world may continue past its first run, but no complete moment fits a restored run - "
                f"restored path: K = {r['K']} ({r['limiting']}); one restored moment needs {r['base'] + r['t_moment']} "
                f"tasks ({r['t_moment']} above a base of {r['base']}) and {1 + r['M']} versions, within the limits "
                f"{ {n: r['limits'][n] for n in LIMIT_CAPS} } - raise a cap, or run a single run (max_runs 1)",
                r) from None
        first["restored_check"] = {"K": rest["K"], "limiting": rest["limiting"], "base": rest["base"],
                                   "t_moment": rest["t_moment"], "tasks_at_K": rest["tasks_at_K"],
                                   "checkpoint": "the world's initial state, a stand-in: each continuation is "
                                                 "recalculated for its real checkpoint"}
    return first


def plan_restored(agent: Any, scenario: str, *, seed: int, world: Optional[Dict] = None, **kw) -> Dict[str, Any]:
    """A run whose first run is restored - a continuation family's child: its capacity on the restored path at
    the same stand-in checkpoint plan_world uses (the world's initial state, never submitted; each real child is
    recalculated for its actual checkpoint), whatever max_runs is. CapacityRefused naming the restored path."""
    from planspiel.scenarios import load
    kw.update(take_inputs(**{n: kw[n] for n in ("max_moments", "limits", "max_pending") if n in kw}))
    start = load(scenario).initial_state(seed, **(world or {}))
    if start.get("done"):
        return {"reason": "finished at its start - no child can start"}
    try:
        return plan("restored", agent, scenario, state=start, source=_stand_in(start), **kw)
    except CapacityRefused as e:
        r = e.record
        if r is None:
            raise
        raise CapacityRefused(
            f"capacity: a child's first run is restored, and no complete moment fits a restored run - restored path: "
            f"K = {r['K']} ({r['limiting']}); one restored moment needs {r['base'] + r['t_moment']} tasks "
            f"({r['t_moment']} above a base of {r['base']}) and {1 + r['M']} versions, within the limits "
            f"{ {n: r['limits'][n] for n in LIMIT_CAPS} } - raise a cap", r) from None


STAND_IN_RUN = "<planning stand-in: this code's initial state, never submitted>"


def _stand_in(state: Dict) -> Dict:
    """The source of plan_world's stand-in checkpoint - the initial state this process computed itself, only to
    shape a restored graph that is never submitted: its producer is this code."""
    from planspiel import core
    from planspiel.identity import engine_identity
    from planspiel import branch
    # an ordinary declared source (read_back False) of a recorded start - the same checks as any other source
    return branch.source_from({"admit": {"state": state, "engine": engine_identity()}}, state, STAND_IN_RUN)


def require_moments(record: Dict, moments: int) -> None:
    """A bounded parent - a run that must hold `moments` decision moments complete in one run - fits, or is
    refused before anything is submitted (the guard; the parent/child feature itself comes later)."""
    if moments > record["K"]:
        raise CapacityRefused(f"capacity: a bounded parent of {moments} moments does not fit one run - at most "
                              f"K = {record['K']} ({record['limiting']}) on the {record['path']} path")
