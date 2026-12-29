"""
The offline verifier.

Two steps, kept apart:

- acquisition - getting each run's records: its Gleitzeit manifest (the primary records Gleitzeit's public offline
  check `gleitzeit.decisions.check(manifest)` takes). Gleitzeit serves no manifest through its HTTP API: a live run's
  manifest is built from the deployment's store and an archived one is read from its archive store - deployment
  access, not a client's. Planspiel does not acquire; whoever has that access supplies the manifests (a test harness
  does it in an isolated stack). A run whose manifest is not supplied is "unavailable", never verified.
- verification - `verify(inventory, manifests)`: offline, no model call, no metadata request, no run started, no
  network. Inputs are read, never changed.

The expected inventory (`expected_inventory`) comes from the experiment's plan and the client's submission record -
each run's place noted at submission time, before its id existed - never from the evidence under test: an inventory
rebuilt from the records cannot show that none is missing (`check_inventory` refuses one). It is independent of what
is read back, not of the client: a trust limit stated in every report.
"""

from typing import Any, Dict, List, Optional, Tuple

INDEPENDENT = "plan+submission record"
METHODS = ("original", "checkpoint_branch", "full_rerun", "prefix_parent", "continuation_child")
STARTS = ("original", "prefix_parent")       # a world that starts from its admitted state (its own first run)


class InventoryRefused(ValueError):
    """An inventory that cannot establish completeness."""


def check_inventory(inventory: Any) -> None:
    if not isinstance(inventory, dict):
        raise InventoryRefused(f"the inventory is a {type(inventory).__name__}, not an object")
    if inventory.get("source") != INDEPENDENT:
        raise InventoryRefused(f"the inventory's source is {inventory.get('source')!r}: not independent of the "
                               f"evidence under test (expected {INDEPENDENT!r}) - it cannot show that no run is missing")
    if not isinstance(inventory.get("worlds"), list):
        raise InventoryRefused("the inventory names no worlds")


def _planned_originals(exp) -> Dict[str, Dict]:
    from .experiment import world_id
    axes = exp.axes(exp.engine())
    return {world_id(cfg, agent, axes): {"config": cfg, "agent": agent}
            for cfg in exp.world_configs() for agent in exp.agents_or_none()}     # as the runner runs them


def plan_digest(exp) -> str:
    """SHA-256 of the experiment's plan as validated (canonical JSON) - what the inventory is bound to."""
    import hashlib
    import json
    return "sha256:" + hashlib.sha256(json.dumps(exp.model_dump(mode="json"), sort_keys=True,
                                                 separators=(",", ":"), default=str).encode()).hexdigest()


def planned_pairs(exp, originals: List[Dict]) -> Dict[str, Dict]:
    """{world id: {"method", "k", "alt", "spec", "original"}} of the pairs the plan asks for, placed on the verified
    original trajectories by the product's own job builders (the cut a depth lands on depends on the original's
    length). Originals that are not complete are withheld there, as the runner withholds them."""
    from .experiment import branch_jobs, intervention_jobs
    out: Dict[str, Dict] = {}
    for j in intervention_jobs(originals, exp.interventions, []) + branch_jobs(originals, exp.branching, []):
        o, k, alt = j["original"], j["k"], j["alt"]
        spec = j.get("spec") or f"{o['agent']}>{alt}@{k}"
        job = {"k": k, "alt": alt, "spec": spec}
        out[f"{o['id']}/k{k}-{alt}"] = {"method": "checkpoint_branch", "job": job, "original": o["id"]}
        out[f"{o['id']}/full-k{k}-{alt}"] = {"method": "full_rerun", "job": job, "original": o["id"]}
    return out


def planned_children(exp) -> Dict[str, Dict]:
    """{child world id: {"job", "cast", "parent"}} of every child occurrence the plan's family asks for."""
    out: Dict[str, Dict] = {}
    if getattr(exp, "continuations", None) is None:
        return out
    from .experiment import world_id
    jobs = exp.child_jobs()                    # once per call - the caller keeps the lookup for its pass
    axes = exp.axes(exp.engine())
    for cfg in exp.world_configs():
        pid = world_id(cfg, exp.continuations.prefix.agent, axes)
        for j in jobs:
            out[pid + j["suffix"]] = {"job": j["job"], "cast": j["cast"], "parent": pid}
    return out


def _planned_options(exp, world: Any, children: Optional[Dict] = None) -> Any:
    """The settings the plan gives a world's model requests: a family child's own, else the experiment's.
    `children`: the pass's planned_children lookup (computed here only when not given)."""
    if getattr(exp, "continuations", None) is not None and isinstance(world, str):
        want = (children if children is not None else planned_children(exp)).get(world.split("#", 1)[0])
        if want is not None:
            return (want["job"] or {}).get("options")
    return exp.options


def family_problem(recorded: Any, expected: Optional[Dict]) -> Optional[str]:
    """A run's recorded family occurrence (its first step's `family` input) against the one its place in the
    plan and the submission record gives - None outside a family; compared as recorded values (key order aside)."""
    from . import core
    if expected is None:
        return None if recorded is None else f"a recorded family {recorded!r} on a run outside a continuation family"
    if recorded is None:
        return f"no recorded family in its first step - the plan and the submission record place it as {expected}"
    if not isinstance(recorded, dict):
        return f"its recorded family is a {type(recorded).__name__}, not an occurrence"
    if set(recorded) != set(expected):        # an extra key - null included - is another occurrence
        return (f"its recorded family has keys {sorted(recorded)}, the plan and the submission record give "
                f"{sorted(expected)}")
    differ = sorted(k for k in set(recorded) | set(expected)
                    if core.canonical(recorded.get(k)) != core.canonical(expected.get(k)))
    if differ:
        return (f"its recorded family differs in {differ}: {recorded}, the plan and the submission record place it as "
                f"{expected}")
    return None


def expected_family(exp, world: Dict, children: Dict) -> Optional[Dict]:
    """The family occurrence a world's runs must record: its parent's prefix, or the child the plan places at this
    world id, after its own parent's run (the chain's first submission) - None outside a family."""
    if getattr(exp, "continuations", None) is None:
        return None
    if world.get("method") == "prefix_parent":
        return {"kind": "prefix_parent", "k": exp.continuations.prefix.decisions}
    want = children.get(world.get("world"))
    if world.get("method") != "continuation_child" or want is None:
        return None
    job = want["job"]
    return {"kind": "child", "k": job["k"], "child": job["child"], "repetition": job["repetition"],
            "parent": (world.get("chain") or [{}])[0].get("parent")}


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _same(a: Any, b: Any) -> bool:
    """Equal as recorded values - canonical JSON: a boolean is not an integer, a float not an integer."""
    from . import core
    return core.canonical(a) == core.canonical(b)


def expected_inventory(exp, lines: List[Dict], originals: Optional[List[Dict]] = None,
                       children: Optional[Dict] = None) -> Dict:
    """The expected run inventory from the experiment (`exp`, its plan), the runner's submission record (`lines`, the
    parsed JSON lines, in any order) and - for the pairs, whose placement depends on the original's trajectory - the
    verified original rows (`originals`; without them `pairs_checked` is False and no pair is accepted as planned).

    Each world: its method, its planned job (a pair's k, alternative and spec, which carries the forced action), and
    its chain of runs in submission order with each run's entry, parent, k, checkpoint, cast and submitted K. Bound to
    the plan: its digest; each original's and each full rerun's first K equal to the plan's capacity for that world,
    every K within the plan's moment cap; the pairs the plan asks for present with their job, and none it does not.
    Every receipt that carries a run id accounted for: a submitted id needs its intent, a collected id its
    submission. A missing collection receipt is an interruption (the run's status unknown), not a contradiction; a
    submission without its id an unknown outcome."""
    problems: List[str] = []
    planned = _planned_originals(exp)
    children = planned_children(exp) if children is None else children     # one lookup for the whole pass
    if not isinstance(lines, list):
        problems.append(f"the submission record is a {type(lines).__name__}, not a list of lines")
        lines = []
    intents: Dict[int, Dict] = {}
    ids: Dict[int, Any] = {}
    status: Dict[int, Any] = {}
    statuses: Dict[int, set] = {}              # every collection receipt of a submission, in any order
    unknown = set()
    for x in lines:
        if not isinstance(x, dict) or not _int(x.get("seq")):
            problems.append(f"a submission record line without its number: {str(x)[:120]}")
            continue
        seq, ev = x["seq"], x.get("event")
        if ev == "submitting":
            if seq in intents:
                problems.append(f"submission {seq}: two intents")
            intents[seq] = x
        elif ev == "submitted" and not isinstance(x.get("workflow_id"), str):
            problems.append(f"submission {seq}: a run id that is not text ({type(x.get('workflow_id')).__name__})")
        elif ev == "collected" and x.get("workflow_id") is not None and not isinstance(x.get("workflow_id"), str):
            problems.append(f"submission {seq}: collected under a run id that is not text")
        elif ev == "submitted":
            if seq in ids and ids[seq] != x.get("workflow_id"):
                problems.append(f"submission {seq}: two run ids ({ids[seq]}, {x.get('workflow_id')})")
            ids.setdefault(seq, x.get("workflow_id"))
        elif ev == "collected":
            if seq in status and status[seq][0] != x.get("workflow_id"):
                problems.append(f"submission {seq}: collected as two runs ({status[seq][0]}, {x.get('workflow_id')})")
            status.setdefault(seq, (x.get("workflow_id"), x.get("status")))
            statuses.setdefault(seq, set()).add(x.get("status") if isinstance(x.get("status"), str) else repr(
                x.get("status")))
        elif ev == "outcome_unknown":
            unknown.add(seq)
        elif ev != "failed":
            problems.append(f"submission {seq}: unknown receipt {ev!r}")
    for seq, rid in ids.items():
        if seq not in intents:
            problems.append(f"run {rid} (submission {seq}): a run id with no submission intent - not accounted for")
    for seq, (rid, _st) in status.items():
        if seq not in intents:
            problems.append(f"run {rid} (submission {seq}): collected with no submission intent")
        elif seq in ids and rid != ids[seq]:
            problems.append(f"submission {seq}: submitted as {ids[seq]}, collected as {rid}")
        elif seq not in ids:
            problems.append(f"submission {seq}: collected as {rid}, never submitted with an id")
    worlds: Dict[str, Dict] = {}
    for seq in sorted(intents):
        x = intents[seq]
        place = x.get("place")
        if not isinstance(place, dict) or not isinstance(place.get("world"), str):
            problems.append(f"submission {seq}: no place recorded - it cannot be placed in a world")
            continue
        run = ids.get(seq)
        if run is None:
            problems.append(f"submission {seq} ({place['world']}, {place.get('method')}): sent, no run id came "
                            "back - outcome unknown" + (" (noted so)" if seq in unknown else ""))
            continue
        if place.get("job") is not None and not isinstance(place.get("job"), dict):
            problems.append(f"submission {seq}: its job is a {type(place.get('job')).__name__}, not an object")
            continue
        w = worlds.setdefault(place["world"], {"world": place["world"], "method": place.get("method"),
                                               "job": place.get("job"), "chain": []})
        if w["method"] != place.get("method") or not _same(w["job"], place.get("job")):
            problems.append(f"world {place['world']}: submissions of two methods or jobs")
        noted = sorted(statuses.get(seq) or [])
        if len([x for x in noted if x != "timeout"]) > 1:
            problems.append(f"submission {seq} ({run}): collected with contradictory statuses {noted}")
        w["chain"].append({"run": run, "seq": seq, "status": (status.get(seq) or (None, None))[1], "statuses": noted,
                           **{k: place.get(k) for k in ("entry", "parent", "k", "checkpoint", "cast", "K")}})
    cap = exp.moment_cap()
    for wid, w in worlds.items():
        w["runs"] = [e["run"] for e in w["chain"]]
        base = wid.split("/", 1)[0]
        if w["method"] not in METHODS:
            problems.append(f"world {wid}: method {w['method']!r} unknown")
            continue
        if w["method"] in STARTS and wid not in planned:
            problems.append(f"world {wid}: recorded, not in the plan")
        family = getattr(exp, "continuations", None) is not None
        if (w["method"] in ("prefix_parent", "continuation_child")) != family:
            problems.append(f"world {wid}: recorded as {w['method']}, the plan "
                            f"{'is a continuation family' if family else 'is not a continuation family'}")
        elif w["method"] != "original" and base not in planned:
            problems.append(f"world {wid}: recorded, not in the plan (no planned original {base})")
        first = w["chain"][0]
        want = "branch" if w["method"] in ("checkpoint_branch", "continuation_child") else "initial"
        if first["entry"] != want:
            problems.append(f"world {wid}: its first run {first['run']} entered as {first['entry']!r}, not {want!r}")
        for e in w["chain"]:
            if e["entry"] == "initial":
                for f in ("parent", "k", "checkpoint"):
                    if e[f] is not None:
                        problems.append(f"world {wid}: run {e['run']} entered initial but names a {f} ({e[f]!r})")
        if w["method"] == "prefix_parent":          # one run of exactly k transitions, never continued
            k = exp.continuations.prefix.decisions if getattr(exp, "continuations", None) else None
            if len(w["chain"]) != 1:
                problems.append(f"world {wid}: the parent has {len(w['chain'])} runs - it is one run")
            if first["K"] != k:
                problems.append(f"world {wid}: the parent {first['run']} was submitted with K {first['K']!r}, the "
                                f"prefix is {k!r} decisions")
            if not _same(w["job"], {"k": k}):
                problems.append(f"world {wid}: its job {w['job']} is not the prefix's {{'k': {k!r}}}")
        if w["method"] == "continuation_child":
            parent = worlds.get(base)
            want_child = children.get(wid)
            if want_child is None:
                problems.append(f"world {wid}: recorded, not a child the plan asks for")
            elif not _same(w["job"], want_child["job"]):
                problems.append(f"world {wid}: its job {w['job']} is not the plan's {want_child['job']}")
            if parent is None or parent["method"] != "prefix_parent" or first["parent"] not in \
                    [e["run"] for e in parent["chain"]]:
                problems.append(f"world {wid}: its first run {first['run']} names parent {first['parent']}, not the "
                                f"run of its own parent {base}")
            elif not _int(first["k"]) or not _same(first["k"], (w["job"] or {}).get("k")):
                problems.append(f"world {wid}: continued after decision {first['k']!r}, its job says "
                                f"{(w['job'] or {}).get('k')!r}")
        if w["method"] == "checkpoint_branch":
            parent = worlds.get(base)
            if parent is None or first["parent"] not in [e["run"] for e in parent["chain"]]:
                problems.append(f"world {wid}: its branch run {first['run']} names parent {first['parent']}, not a run "
                                f"of its original {base}")
            elif not _int(first["k"]) or (w["job"] or {}).get("k") != first["k"]:
                problems.append(f"world {wid}: branched after decision {first['k']!r}, its job says "
                                f"{(w['job'] or {}).get('k')!r}")
        if _int(exp.max_runs) and len(w["chain"]) > exp.max_runs:
            problems.append(f"world {wid}: run limit - {len(w['chain'])} runs, the plan allows max_runs "
                            f"{exp.max_runs}")
        for prev, e in zip(w["chain"], w["chain"][1:]):
            if e["entry"] != "continuation" or e["parent"] != prev["run"]:
                problems.append(f"world {wid}: run {e['run']} ({e['entry']}) does not continue {prev['run']} "
                                f"(parent {e['parent']})")
        for e in w["chain"]:
            if not _int(e["K"]) or e["K"] < 1:
                problems.append(f"world {wid}: run {e['run']}: submitted K {e['K']!r} unusable")
            elif cap is not None and e["K"] > cap:
                problems.append(f"world {wid}: run {e['run']}: submitted K {e['K']} above the plan's moment cap {cap}")
        if w["method"] in ("original", "full_rerun") and base in planned and _int(first["K"]):
            cfg = planned[base]["config"]
            try:
                from .experiment import world_of
                want_k = exp.capacity_world(first["cast"], cfg["seed"], world_of(cfg))["K"]
            except Exception as exc:  # noqa: BLE001 - the plan cannot give this world's capacity
                problems.append(f"world {wid}: the plan's capacity for its first run cannot be computed: {exc}")
            else:
                if first["K"] != want_k:
                    problems.append(f"world {wid}: its first run {first['run']} was submitted with K {first['K']}, "
                                    f"the plan gives {want_k}")
        if w["method"] == "prefix_parent" and base in planned and first["cast"] != exp.parent_cast():
            problems.append(f"world {wid}: submitted with cast {first['cast']!r}, the plan gives the parent "
                            f"{exp.parent_cast()!r}")
        if w["method"] in ("original", "full_rerun") and base in planned and w["method"] == "original":
            from .experiment import world_id  # noqa: F401 - the id binds config and agent
            if first["cast"] != exp.cast_of(planned[base]["agent"]):
                problems.append(f"world {wid}: submitted with cast {first['cast']!r}, the plan gives "
                                f"{exp.cast_of(planned[base]['agent'])!r}")
    for wid, w in worlds.items():           # every run of a world under the cast the plan gives that world
        base = wid.split("/", 1)[0]
        if w["method"] == "original" and base in planned:
            want = exp.cast_of(planned[base]["agent"])
        elif w["method"] == "prefix_parent":
            want = exp.parent_cast() if getattr(exp, "continuations", None) is not None else None
        elif w["method"] == "continuation_child":
            want = (children.get(wid) or {}).get("cast")
        elif isinstance(w.get("job"), dict) and isinstance(w["job"].get("spec"), str):
            want = exp.cast_of(w["job"]["spec"])
        else:
            continue
        for e in w["chain"]:
            if e["cast"] != want:
                problems.append(f"world {wid}: run {e['run']} ({e['entry']}) submitted with cast {e['cast']!r}, the "
                                f"plan gives {want!r}")
    for wid in planned:
        if wid not in worlds:
            problems.append(f"world {wid} ({'parent' if getattr(exp, 'continuations', None) else 'original'}): "
                            "planned, not in the submission record")
    ended = set()                         # parents whose verified world ended at or before k: no child expected
    if originals is not None and getattr(exp, "continuations", None) is not None:
        k = exp.continuations.prefix.decisions
        for o in originals:
            steps = o.get("steps") or []
            if steps and steps[-1]["state"].get("done") and len(steps) <= k:
                ended.add(o["id"])
    for wid, want in children.items():
        if want["parent"] in ended:
            if wid in worlds:
                problems.append(f"world {wid}: recorded, but its parent's world ended at or before k - no child "
                                "can start")
        elif wid not in worlds:
            problems.append(f"world {wid} (child of {want['parent']}): planned, not in the submission record")
    pairs_checked = originals is not None
    if pairs_checked:
        expected = planned_pairs(exp, originals)
        for wid, want in expected.items():
            got = worlds.get(wid)
            if got is None:
                problems.append(f"world {wid} ({want['method']} of {want['original']}): planned, not in the "
                                "submission record")
            elif got["method"] != want["method"] or got["job"] != want["job"]:
                problems.append(f"world {wid}: recorded as {got['method']} {got['job']}, the plan gives "
                                f"{want['method']} {want['job']}")
            elif want["method"] == "full_rerun" and got["chain"][0]["cast"] != exp.cast_of(want["job"]["spec"]):
                problems.append(f"world {wid}: submitted with cast {got['chain'][0]['cast']!r}, its job's spec gives "
                                f"{exp.cast_of(want['job']['spec'])!r}")
        for wid, w in worlds.items():
            if w["method"] not in ("original", "prefix_parent", "continuation_child") and wid not in expected:
                problems.append(f"world {wid} ({w['method']} {w['job']}): recorded, not a pair the plan asks for")
        from . import core
        rows = {o["id"]: o for o in originals}
        for wid, w in worlds.items():
            first = w["chain"][0]
            o = rows.get(wid.split("/", 1)[0])
            if w["method"] in ("checkpoint_branch", "continuation_child") and o is not None and _int(first["k"]):
                steps = o.get("steps") or []
                state = steps[first["k"] - 1]["state"] if 0 < first["k"] <= len(steps) else None
                if state is None or core.digest(state) != first["checkpoint"]:
                    problems.append(f"world {wid}: its checkpoint {first['checkpoint']!r} is not the verified state "
                                    f"of {o['id']} after decision {first['k']}")
    else:
        if exp.interventions or exp.branching:
            problems.append("the plan asks for pairs; their placement needs the verified originals - not checked")
        for wid, w in worlds.items():
            if w["method"] not in ("original", "prefix_parent", "continuation_child") and \
                    not (exp.interventions or exp.branching):
                problems.append(f"world {wid} ({w['method']} {w['job']}): recorded, not a pair the plan asks for")
    return {"source": INDEPENDENT, "plan_digest": plan_digest(exp), "plan": exp.model_dump(mode="json"),
            "worlds": sorted(worlds.values(), key=lambda w: w["world"]), "problems": problems,
            "pairs_checked": pairs_checked,
            "trust": "independent of the records read back, not of the client that wrote the submission record or "
                     "of the plan supplied; a plan and records altered alike cannot be detected"}


# ---------------------------------------------------------------------------------------------------------------------
# Verification of supplied records against the expected inventory

FAILED_RUN = ("failed", "cancelled", "timeout")
SUCCESS = ("completed", "completed_with_warnings", "completed_with_skips")
# delivery of one transport attempt, from Gleitzeit's structured failure record (core/decision_answer.FAILURE_KINDS):
# a provider answer (an HTTP status, an unusable reply) shows the request was sent; a worker refusal and a refused
# connection show it was not; a timeout or a dropped connection - and an attempt without a structured record - is
# unknown: never counted as not sent
DELIVERY = {"completed": "delivered", "http_error": "delivered", "reply_unusable": "delivered",
            "worker_refused": "not delivered (refused before sending)", "connection_failed": "not delivered",
            "delivery_uncertain": "unknown"}


def _key(t: Dict) -> Any:
    return t.get("key") if isinstance(t, dict) else None


def _loop(definition: Dict) -> Optional[Dict]:
    tasks = definition.get("tasks") if isinstance(definition, dict) else None
    for t in tasks if isinstance(tasks, list) else []:
        if isinstance(t, dict) and t.get("key") == "course" and isinstance(t.get("loop"), dict):
            return t["loop"]
    return None


def recorded_k(manifest: Dict) -> Any:
    """The capacity K in the run's own recorded definition (its loop's max_iterations), or None."""
    loop = _loop(manifest.get("definition") or {})
    return (loop or {}).get("max_iterations")


def segment_of(manifest: Dict, k: Any = None) -> Dict:
    """A supplied manifest as planspiel.trajectory.check reads a collected run: its status, the results of its
    completed tasks by name, its task list by name (id and status), and the capacity K it was submitted with."""
    results, tasks = {}, {}
    for t in manifest.get("tasks") or []:
        name, state = _key(t), (t.get("state") or {}) if isinstance(t, dict) else {}
        tasks[name] = {"task_id": t.get("task_id"), "status": state.get("status")}
        if state.get("status") == "completed":
            results[name] = state.get("result")
    return {"run": manifest.get("workflow_id"), "status": manifest.get("status"), "results": results,
            "tasks": tasks, "state": None, "K": k,
            "resume_inputs": _inputs(manifest, "resume") if isinstance(manifest.get("definition"), dict) else {}}


def expected_tasks(manifest: Dict, results: Dict) -> Dict[str, str]:
    """{task name: family} every task the run's own recorded definition makes, for the moments its loop reached:
    the top-level tasks, each loop task once per moment, each map's collector once per moment and its member tasks
    once per item of the list it maps over. From the stored definition and the run's due lists - never from the
    task list under test."""
    out: Dict[str, str] = {}
    definition = manifest.get("definition") or {}
    for t in definition.get("tasks") or []:
        if isinstance(t, dict) and t.get("key"):
            out[t["key"]] = t["key"]
    loop = _loop(definition)
    if loop is None:
        return out
    reached = 0
    for name in results:
        if isinstance(name, str) and "#" in name and "[" not in name:
            tail = name.rsplit("#", 1)[1]
            if tail.isdigit():
                reached = max(reached, int(tail))
    for i in range(1, reached + 1):
        for t in loop.get("tasks") or []:
            if not isinstance(t, dict) or not t.get("key"):
                continue
            out[f"{t['key']}#{i}"] = t["key"]
            over = t.get("map")
            if isinstance(over, str) and over.startswith("${") and over.endswith("}"):
                items = results.get(f"{over[2:-1]}#{i}")
                n = len(items) if isinstance(items, list) else 0
                members = [m for m in t.get("tasks") or [] if isinstance(m, dict) and m.get("key")] or [t]
                for j in range(n):
                    for m in members:
                        out[f"{m['key']}#{i}[{j}]"] = m["key"]
    return out


def _model_selector(agent: Any) -> bool:
    return isinstance(agent, str) and agent.startswith(("ollama:", "openai:"))


def task_inventory(manifest: Dict, results: Dict) -> List[str]:
    """G-2: the run's task list against what its recorded definition makes - every surplus task (a producer inside a
    recorded moment, an unused prompt or form) and every task recorded twice named; and each due item's agent of
    the kind its map decides with (a model decision relabelled scripted, its tasks left, is a scripted item under a
    model map)."""
    problems: List[str] = []
    want = expected_tasks(manifest, results)
    seen: Dict[Any, int] = {}
    ids: Dict[Any, int] = {}
    for t in manifest.get("tasks") or []:
        seen[_key(t)] = seen.get(_key(t), 0) + 1
        ids[t.get("task_id") if isinstance(t, dict) else None] = ids.get(t.get("task_id") if isinstance(t, dict)
                                                                         else None, 0) + 1
    for name, n in seen.items():
        if n > 1:
            problems.append(f"task {name} recorded {n} times")
        elif name not in want:
            problems.append(f"task {name}: not made by the run's recorded definition at a moment it reached - surplus")
    for tid, n in ids.items():
        if n > 1:
            problems.append(f"task id {tid} recorded {n} times")
    loop = _loop(manifest.get("definition") or {}) or {}
    for t in loop.get("tasks") or []:
        over = t.get("map") if isinstance(t, dict) else None
        if not (isinstance(over, str) and over.startswith("${")):
            continue
        model_map = any(isinstance(m, dict) and str(m.get("method", "")).endswith(("/generate", "/chat"))
                        for m in t.get("tasks") or [])
        for name, items in results.items():
            if not (isinstance(name, str) and name.startswith(over[2:-1] + "#")) or not isinstance(items, list):
                continue
            for j, item in enumerate(items):
                agent = item.get("agent") if isinstance(item, dict) else None
                if model_map != _model_selector(agent):
                    problems.append(f"{name}[{j}]: agent {agent!r} under the {t['key']} map, which decides with "
                                    f"{'a model' if model_map else 'a scripted or forced policy'}")
    return problems


def assignment_problems(results: Dict, cast: Any) -> List[str]:
    """H-2: every due item's agent against the submitted cast - the agent the cast gives its role at that decision
    (scenarios.effective: a switch, an intervention on its named key) - so a due list and its records altered alike
    are found from the submission, not from each other."""
    from .scenarios import effective
    problems: List[str] = []
    if cast is None:
        return ["no submitted cast to check the assignments against"]
    for name, items in sorted(results.items()):
        if not (isinstance(name, str) and name.split("#", 1)[0].startswith("due") and isinstance(items, list)):
            continue
        for j, item in enumerate(items):
            if not isinstance(item, dict):
                problems.append(f"{name}[{j}]: not a due item")
                continue
            role, actor, n = item.get("role"), item.get("actor"), item.get("decision")
            spec = cast.get(role) if isinstance(cast, dict) else cast
            if not isinstance(spec, str) or not _int(n):
                problems.append(f"{name}[{j}]: role {role!r} has no submitted agent, or no decision number")
                continue
            want = effective(spec, n, actor)
            if item.get("agent") != want:
                problems.append(f"{name}[{j}] ({actor}): agent {item.get('agent')!r}, the submitted cast gives "
                                f"{want!r} at decision {n}")
    return problems


def scripted_problems(manifest: Dict, results: Dict, scenario) -> List[str]:
    """Each scripted or forced decision recomputed offline from its due item - the item its recorded map maps it
    over (the stored definition's map template) - and compared with the recorded result: the policy's action from
    the observation, a forced action from the intervention. Model maps are Gleitzeit's check's."""
    from . import core
    from . import workflow as wf
    problems: List[str] = []
    loop = _loop(manifest.get("definition") or {}) or {}
    for t in loop.get("tasks") or []:
        over = t.get("map") if isinstance(t, dict) else None
        if not (isinstance(over, str) and over.startswith("${") and over.endswith("}")) or t.get("tasks"):
            continue                                           # a map with member tasks decides by model
        for name, value in sorted(results.items(), key=lambda kv: str(kv[0])):
            if not (isinstance(name, str) and name.startswith(t["key"] + "#") and "[" in name):
                continue
            i, j = name.split("#", 1)[1].split("[")
            items = results.get(f"{over[2:-1]}#{i}")
            n = int(j[:-1])
            if not isinstance(items, list) or n >= len(items):
                problems.append(f"{name}: no due item {over[2:-1]}#{i}[{n}] to recompute it from")
                continue
            try:
                again = wf.decide.fn(items[n], scenario)
            except Exception as exc:  # noqa: BLE001 - not recomputable: named
                problems.append(f"{name}: not recomputable: {type(exc).__name__}: {exc}")
                continue
            if core.canonical(again) != core.canonical(value):
                problems.append(f"{name}: recorded {str(value)[:160]}, recomputed {str(again)[:160]}")
        for name, value in sorted(results.items(), key=lambda kv: str(kv[0])):
            if isinstance(name, str) and name.startswith(t["key"] + "#") and "[" not in name:
                i = name.split("#", 1)[1]
                members = [results.get(f"{t['key']}#{i}[{j}]") for j in range(len(value) if isinstance(value, list)
                                                                                 else 0)]
                if not isinstance(value, list) or core.canonical(members) != core.canonical(value):
                    problems.append(f"{name}: the map's collector is not its items in order")
    return problems


def producer_of(results: Dict) -> Any:
    first = results.get("admit") or results.get("resume") or {}
    return first.get("engine") if isinstance(first, dict) else None


def is_step_result(name: Any) -> bool:
    """A run's step results by their task names: the loop task `course` and its moments `advance#<number>`."""
    return name == "course" or (isinstance(name, str) and name.startswith("advance#") and name[8:].isdigit())


def step_producers(results: Dict) -> List[Tuple[str, Any]]:
    """[(task name, recorded engine)] of every completed result after the run's first step that names a producer:
    the decision record of `course` and of each `advance#i` (a record without an `engine` yields None), and the
    result's own `engine` - where the world has no agent there is no record and only that. A result that carries
    both has both read."""
    out = []
    for name, result in results.items():
        if name in ("admit", "resume") or not isinstance(result, dict):
            continue
        if isinstance(result.get("record"), dict):
            out.append((name, result["record"].get("engine")))
        if "engine" in result:
            out.append((name, result["engine"]))
    return out


def step_result_problems(results: Dict) -> List[str]:
    """The completed step results (is_step_result) that step_producers cannot read a producer from: a `record`
    that is present and neither a mapping nor null, and a result with no decision record and no `engine` of its
    own. One problem per reason, naming its step results."""
    found: Dict[str, List[str]] = {}
    for name, result in results.items():
        if not is_step_result(name):
            continue
        record = result.get("record") if isinstance(result, dict) else None
        if not isinstance(result, dict):
            why = f"the result is {type(result).__name__}, not a mapping - it names no producer"
        elif record is not None and not isinstance(record, dict):
            why = f"its decision record is {type(record).__name__}, neither a mapping nor absent - no producer is read from it"
        elif record is None and "engine" not in result:
            why = "names no producer - no decision record and no engine of its own"
        else:
            continue
        found.setdefault(why, []).append(name)
    return [f"step result {_named(names)}: {why}" for why, names in found.items()]


def _named(names: List[str]) -> str:
    names = list(dict.fromkeys(names))
    return ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")


def step_producer_problems(results: Dict, first: Dict, known: Optional[Dict]) -> List[str]:
    """Why the producers of a run's step records are not its first step's (`first`: that producer's compatibility
    triple). Each is read by the typed reader: unreadable; readable and in contradiction with the protocol
    `known` for the simulation code it names (None: this host's identity could not be read - not checked); or
    another horizon contract, simulation digest or sampling protocol than the first step's - then the run's
    records name more than one producer. One problem per reason, naming its step records. Step results
    no producer can be read from follow (step_result_problems). This process's identity is not read here."""
    from .identity import ProducerRefused, compatibility, protocol_contradiction
    found: Dict[str, List[str]] = {}
    for name, engine in step_producers(results):
        try:
            c = compatibility(engine)
        except ProducerRefused as exc:
            found.setdefault(str(exc), []).append(name)
            continue
        why = protocol_contradiction(c, known) if known is not None else None
        if why is None and c != first:
            def said(t):
                return (f"simulation {str(t['simulation_digest'])[:26]} (horizon contract {t['horizon_contract']}, "
                        f"sampling protocol {t['sampling_protocol']})")
            why = (f"its producer is {said(c)}, the run's first step names {said(first)} - the run's records name "
                   "more than one producer")
        if why:
            found.setdefault(why, []).append(name)
    return [f"step record {_named(names)}: {why}" for why, names in found.items()] + step_result_problems(results)


def producer_kind(producer: Any) -> Tuple[str, Optional[str]]:
    """How a run's producer can be read for its decisions' record forms - by the typed protocol reader
    (identity.protocol_of), never by a field compared loosely:
      ("release", version)   a verified release: no protocol field, the release table names it. The releases read
                             a model's reply with their own reader (the 0.5.4 decision form's tasks) and made no
                             structured Gleitzeit decision;
      ("current", None)      a readable producer of the sampling protocol this code writes - also one of
                             another build, which this host cannot replay;
      ("interim", None)      a readable producer that writes the field with an EARLIER known protocol (a
                             comparison, not "another than mine"): a 0.5.5 development build before the
                             sampling switch. Another producer - never current,
                             never a release; its decisions were made as a current producer makes them;
      ("unreadable", why)    anything else: it establishes neither history nor current provenance."""
    from .identity import ProducerRefused, protocol_of
    try:
        protocol_of(producer)
    except ProducerRefused as exc:
        return "unreadable", str(exc)
    if "sampling_protocol" in producer:
        from .identity import SAMPLING_PROTOCOL
        stated = producer["sampling_protocol"]
        if stated > SAMPLING_PROTOCOL:               # readable only by a build that knows a later protocol
            return "unreadable", f"sampling protocol {stated} is later than this code's {SAMPLING_PROTOCOL}"
        return ("current" if stated == SAMPLING_PROTOCOL else "interim"), None
    return "release", producer.get("version")


def decision_forms(report: Dict, results: Dict, producer: Any) -> Tuple[List[Dict], List[str]]:
    """Each decision of Gleitzeit's report classified by its record form - Gleitzeit's contract, an exact integer:
    2 is the current decision definition, 1 the earlier one, anything else (True, 1.0, text) unknown; a decision
    that was never made is "not made". Gleitzeit's task, verdict and reading of each decision are passed through.
    Whether a form is legitimate under the run's producer is this check's question (producer_kind):
      a current producer    (and an interim one) decides under contract 2; a contract-1 decision, or a task of the 0.5.4 decision form,
                            is fresh inference claimed under an earlier form - a problem;
      a verified release    made the 0.5.4 decision form's tasks: historical playback. A structured decision of
                            either contract attributed to it contradicts what the release did - a problem;
      an unreadable one     an earlier form under it is a problem and is never called historical (that the
                            producer cannot be read is the producer check's own finding).
    Nothing but a release's own decision form is labelled historical playback."""
    from .names import DECISION_FORM_0_5_4
    out, problems = [], []
    kind, detail = producer_kind(producer)
    a_kind = "an interim" if kind == "interim" else "a current"
    for d in report.get("decisions") or []:
        c = d.get("contract")
        exact = type(c) is int
        if d.get("verdict") in ("missing",):
            form = "not made"
        elif exact and c in (1, 2):
            form = "current" if c == 2 else "earlier decision definition (contract 1)"
            if kind == "release":
                problems.append(f"decision {d.get('task')}: a structured decision (contract {c}) attributed to the "
                                f"verified release {detail} - the releases made no such decision; the attribution "
                                "contradicts the release")
            elif c == 1 and kind in ("current", "interim"):
                problems.append(f"decision {d.get('task')}: contract 1 under {a_kind} producer - fresh inference "
                                "claimed under an earlier form")
            elif c == 1:
                problems.append(f"decision {d.get('task')}: contract 1 under an unreadable producer - neither "
                                f"history nor current provenance is established ({detail})")
        else:
            form = f"unknown contract {c!r}"
            problems.append(f"decision {d.get('task')}: contract {c!r} unknown")
        out.append({"task": d.get("task"), "verdict": d.get("verdict"), "form": form,
                    "inference": d.get("model_execution")})
    old = sorted(n for n in results if isinstance(n, str) and DECISION_FORM_0_5_4.match(n))
    if old:
        if kind in ("current", "interim"):
            problems.append(f"0.5.4 decision form tasks ({old[0]}, {len(old)}) under {a_kind} producer")
        elif kind == "unreadable":
            problems.append(f"0.5.4 decision form tasks ({old[0]}, {len(old)}) under an unreadable producer - "
                            f"neither history nor current provenance is established ({detail})")
        historical = kind == "release"
        out.extend({"task": n, "verdict": "historical" if historical else "not established",
                    "form": "0.5.4 decision form",
                    "inference": "historical playback" if historical else "not established"} for n in old)
    return out, problems


def _check(manifest: Dict) -> Dict:
    """Gleitzeit's public offline decision check on one manifest (no network: it reads the records only)."""
    import asyncio
    from gleitzeit import decisions
    try:
        return asyncio.run(decisions.check(manifest))
    except Exception as exc:  # noqa: BLE001 - a check that cannot run on these records: named, never verified
        return {"verified": False, "problems": [f"Gleitzeit's check could not run: {type(exc).__name__}: {exc}"],
                "decisions": []}


def _link(src: Any) -> Tuple[Optional[str], Optional[str]]:
    """(run, task) of a reuse link as Gleitzeit's check reports it ({"run", "task"}; "run/task" also read)."""
    if isinstance(src, dict):
        run, task = src.get("run"), src.get("task")
    elif isinstance(src, str) and "/" in src:
        run, _, task = src.partition("/")
    else:
        return None, None
    return (run, task) if isinstance(run, str) and run and isinstance(task, str) and task else (None, None)


def _result(m: Optional[Dict], task_id: Any) -> Tuple[bool, Any]:
    for t in (m or {}).get("tasks") or []:
        if isinstance(t, dict) and t.get("task_id") == task_id:
            st = t.get("state") or {}
            return st.get("status") == "completed", st.get("result")
    return False, None


def _owner(report: Dict, task: Any) -> Optional[Dict]:
    return next((d for d in report.get("decisions") or []
                 if d.get("task") == task or task in (d.get("steps") or {}).values()), None)


def traverse(run: str, task: str, pool: Dict[str, Dict], reports: Dict[str, Dict], path=()) -> Tuple[str, str]:
    """A reused step followed to its source task: (class, reason). "verified through source" only when the source run
    is supplied, holds exactly that task, completed, as a step of a decision Gleitzeit verifies there - directly or,
    reused again, through its own source - with no run-level problem, and the task is not met twice on the path (a
    cycle). Otherwise "source unavailable" (not supplied) or "failed" (a wrong link, a cycle, a failing source)."""
    if (run, task) in path:
        return "failed", f"reuse cycle {' -> '.join(f'{r}/{t}' for r, t in path + ((run, task),))}"
    m = pool.get(run)
    if m is None:
        return "source unavailable", f"source run {run} not supplied"
    if manifest_problems(m):
        return "failed", f"source run {run} is malformed ({manifest_problems(m)[0]})"
    if graph_problems(m):
        return "failed", f"source run {run}: its stored copies disagree ({graph_problems(m)[0]})"
    if embedded_ids(m, run) or m.get("workflow_id") != run:
        return "failed", f"source run {run}: its records name another run ({(embedded_ids(m, run) or ['its id'])[0]})"
    if not any(isinstance(t, dict) and t.get("task_id") == task for t in m.get("tasks") or []):
        return "failed", f"source run {run} has no task {task}"
    if not _result(m, task)[0]:
        return "failed", f"source task {run}/{task} not completed"
    report = reports.setdefault(run, _check(m))
    if report.get("problems"):
        return "failed", f"source run {run}: Gleitzeit's run-level problems {report.get('problems')}"
    own = _owner(report, task)
    if own is None:
        return "failed", f"source task {run}/{task} is not a step of a decision Gleitzeit checked"
    if own.get("verdict") == "verified":
        return "verified through source", f"{run}/{task}"
    if own.get("verdict") == "reused":
        cls, why = _follow(run, own, pool, reports, path + ((run, task),))
        return (cls, why) if cls != "verified through source" else (cls, f"{run}/{task} (through {why})")
    return "failed", f"source decision {run}/{task}: {own.get('verdict')} {own.get('problems')}"


def _follow(rid: str, d: Dict, pool: Dict[str, Dict], reports: Dict[str, Dict], path=()) -> Tuple[str, str]:
    """Every reused step of decision `d` of run `rid`: linked to one source decision, its content in this run equal to
    the source task's result, and the source verified (traverse)."""
    from . import core
    links = d.get("reused_steps") or {}
    if not isinstance(links, dict) or not links:
        return "failed", "reused, no source link"
    mine = pool.get(rid)
    sources, whys = set(), []
    for step, src in sorted(links.items()):
        r2, t2 = _link(src)
        if r2 is None:
            return "failed", f"step {step}: source link {src!r} malformed"
        cls, why = traverse(r2, t2, pool, reports, path)
        if cls != "verified through source":
            return cls, f"step {step}: {why}"
        here = d.get("task") if step == "decision" else (d.get("steps") or {}).get(step)
        ok_here, value_here = _result(mine, here)
        ok_src, value_src = _result(pool.get(r2), t2)
        if mine is not None and (not ok_here or core.canonical(value_here) != core.canonical(value_src)):
            return "failed", f"step {step}: its result here is not the source task's {r2}/{t2}"
        owner = _owner(reports.get(r2) or {}, t2) or {}
        sources.add((r2, owner.get("task")))
        whys.append(f"{step} from {why}")
    if len(sources) != 1:
        return "failed", f"its reused steps link to {len(sources)} source decisions {sorted(map(str, sources))}"
    return "verified through source", "; ".join(whys)


def _reused_preparation(rid: str, d: Dict, pool: Dict[str, Dict], reports: Dict[str, Dict]) -> Optional[str]:
    """Why a fresh decision's reused preparing steps (its request) are not proved, or None: each link resolves to a
    completed task of the same name in a supplied source run that names itself, with exactly this run's result."""
    from . import core
    mine = pool.get(rid)
    names_here = {t.get("task_id"): t.get("key") for t in (mine or {}).get("tasks") or [] if isinstance(t, dict)}
    for step, src in sorted((d.get("reused_steps") or {}).items()):
        r2, t2 = _link(src)
        if r2 is None:
            return f"step {step}: source link {src!r} malformed"
        m2 = pool.get(r2)
        if m2 is None:
            return f"step {step}: source run {r2} not supplied"
        if manifest_problems(m2):
            return f"step {step}: source run {r2} is malformed ({manifest_problems(m2)[0]})"
        if graph_problems(m2):
            return f"step {step}: source run {r2}: its stored copies disagree ({graph_problems(m2)[0]})"
        if embedded_ids(m2, r2):
            return f"step {step}: source run {r2}: {embedded_ids(m2, r2)[0]}"
        origin = next((t for t in m2.get("tasks") or [] if isinstance(t, dict) and t.get("task_id") == t2), None)
        here = (d.get("steps") or {}).get(step)
        ok_here, value_here = _result(mine, here)
        if origin is None or (origin.get("state") or {}).get("status") != "completed":
            return f"step {step}: no completed source task {r2}/{t2}"
        if origin.get("key") != names_here.get(here):
            return f"step {step}: linked to {r2}/{origin.get('key')}, not the same step"
        if not ok_here or core.canonical(value_here) != core.canonical((origin.get("state") or {}).get("result")):
            return f"step {step}: its result here is not the source task's"
    return None


def _decision_classes(rid: str, report: Dict, pool: Dict[str, Dict], reports: Dict[str, Dict]) -> List[Dict]:
    out = []
    for d in report.get("decisions") or []:
        v = d.get("verdict")
        if v == "verified":
            links = d.get("reused_steps") or {}
            if links and ("model" in links or d.get("model_execution") != "fresh"):
                out.append({"task": d.get("task"), "class": "failed",
                            "reason": "verified with a reused model step - a reuse link on a decision Gleitzeit "
                                      "calls fresh"})
            elif links:                     # inference fresh, a preparing step (the request) reused: its link checked
                why = _reused_preparation(rid, d, pool, reports)
                out.append({"task": d.get("task"), "class": "failed" if why else "verified directly",
                            "reason": why or "inference fresh; " + ", ".join(
                                f"{k} reused from {'/'.join(map(str, _link(v)))}" for k, v in sorted(links.items()))})
            elif d.get("model_execution") not in ("fresh", None):
                out.append({"task": d.get("task"), "class": "failed",
                            "reason": f"verified with model_execution {d.get('model_execution')!r}"})
            else:
                out.append({"task": d.get("task"), "class": "verified directly", "reason": None})
        elif v == "reused":
            cls, why = _follow(rid, d, pool, reports, ((rid, d.get("task")),))
            out.append({"task": d.get("task"), "class": cls, "reason": why})
        elif v == "missing":
            out.append({"task": d.get("task"), "class": "not made", "reason": d.get("failure")})
        else:
            out.append({"task": d.get("task"), "class": "failed", "reason": f"{v}: {d.get('problems')}"})
    return out


def _maps(manifest: Dict) -> Dict[str, Tuple[str, str, bool]]:
    """{member task key: (map key, the list it maps over, model map)} from the run's own recorded definition: every
    decision instance belongs to exactly one map, moment and item - never found by scanning due lists."""
    out: Dict[str, Tuple[str, str, bool]] = {}
    for t in (_loop(manifest.get("definition") or {}) or {}).get("tasks") or []:
        over = t.get("map") if isinstance(t, dict) else None
        if not (isinstance(over, str) and over.startswith("${") and over.endswith("}")):
            continue
        members = [m for m in t.get("tasks") or [] if isinstance(m, dict) and isinstance(m.get("key"), str)]
        for m in members or [t]:
            out[m["key"]] = (t["key"], over[2:-1], bool(members))
    return out


def instance_item(manifest: Dict, results: Dict, name: str) -> Tuple[Optional[Dict], Optional[str]]:
    """(the due item, why not) of a decision instance `base#i[j]`: its own map's list at moment i, item j."""
    try:
        base, tail = name.split("#", 1)
        i, j = tail.split("[")
        j = int(j[:-1])
    except (ValueError, AttributeError):
        return None, f"{name!r} is not a map instance"
    mapping = _maps(manifest).get(base)
    if mapping is not None:
        over = mapping[1]
    else:                    # no stored definition: the role's own list by the graph's naming rule (planspiel.names)
        token = base[len("agent-"):] if base.startswith("agent-") else None
        if token and token.endswith(("_request", "_model", "_read", "_check")):
            token = token.rsplit("_", 1)[0]
        lists = sorted(n.split("#")[0] for n in results if isinstance(n, str) and n.endswith(f"#{i}")
                       and n.split("#")[0].startswith("due"))
        if token and f"due-{token}" in lists:
            over = f"due-{token}"
        elif lists == ["due"]:
            over = "due"
        else:
            return None, f"{name}: no recorded definition and no list of its own role at moment {i}"
    items = results.get(f"{over}#{i}")
    if not isinstance(items, list) or j >= len(items) or not isinstance(items[j], dict):
        return None, f"{name}: no item {over}#{i}[{j}]"
    return items[j], None


RECORD_FIELDS = ("action_hash", "agents", "allocations", "applied_actions", "clock", "decided", "decision", "engine",
                 "input_hash", "inputs", "invalid_actions", "invalid_inputs", "observation_hashes", "previous_state_hash",
                 "processed_events", "proposed_actions", "resource_ops", "resulting_state_hash", "scenario_hash",
                 "scenario_version", "schema_version")      # a step record's contract: exactly these
REPLAYED = ("decision", "clock", "decided", "inputs", "input_hash", "processed_events", "allocations",
            "resource_ops", "scenario_hash", "scenario_version", "schema_version", "resulting_state_hash",
            "action_hash", "observation_hashes", "invalid_inputs")


def replay_fields(start: Dict, entries: List[Dict], engine) -> List[str]:
    """Every replayed field of every step record - what the dataset export compares, and the invalid-input
    diagnostics - again from the step's start and its recorded decisions (core.replay_step), and each hash against
    its own content. A field a record lacks is named."""
    problems: List[str] = []
    state = start
    for e in entries:
        record = e["record"]
        n = record.get("decision")
        if sorted(record) != sorted(RECORD_FIELDS):
            extra, missing = sorted(set(record) - set(RECORD_FIELDS)), sorted(set(RECORD_FIELDS) - set(record))
            problems.append(f"decision {n}: its record's fields are not the contract's (extra {extra}, missing "
                            f"{missing})")
        try:
            after, _, again = core_replay(state, record, engine)
        except Exception as exc:  # noqa: BLE001 - a step that cannot be replayed: named
            problems.append(f"decision {n}: not replayable: {type(exc).__name__}: {exc}")
            break
        for field in REPLAYED:
            if field not in record:
                problems.append(f"decision {n}: its record has no {field}")
            elif field in again and again[field] != record[field]:
                problems.append(f"decision {n}: replays to another {field} than recorded")
        from . import core
        if core.digest(record.get("applied_actions")) != record.get("action_hash"):
            problems.append(f"decision {n}: its applied actions do not match their hash")
        if "input_hash" in record and core.digest(record.get("inputs") or {}) != record["input_hash"]:
            problems.append(f"decision {n}: its inputs do not match their hash")
        state = e["state"]
    return problems


def core_replay(state, record, engine):
    from . import core
    return core.replay_step(state, record, engine)


def start_problem(manifest: Dict, results: Dict) -> Optional[str]:
    """Why the run's recorded start is not the one its own recorded inputs give, or None: an initial run's admit
    computed again from its stored inputs (seed, scenario, world - planspiel.workflow.admit, offline), a restored
    run's resume again from its stored checkpoint and origin (planspiel.branch.resume); the states compared."""
    from . import branch, core
    from . import workflow as wf
    restored = "resume" in results or any(isinstance(t, dict) and t.get("key") == "resume"
                                          for t in (manifest.get("definition") or {}).get("tasks") or [])
    key = "resume" if restored else "admit"
    args = _inputs(manifest, key)
    if not args:
        return f"no recorded inputs of its {key}"
    recorded = results.get(key)
    if not isinstance(recorded, dict) or not isinstance(recorded.get("state"), dict):
        return f"no recorded {key} state"
    try:
        if restored:
            lin = _inputs(manifest, "lineage")
            again_lineage = branch.lineage.fn(**lin)
            if core.canonical(again_lineage) != core.canonical(results.get("lineage")):
                return "its recorded lineage is not the one its recorded inputs give"
            args = {k: (again_lineage if v == "${lineage}" else v) for k, v in args.items()}
        again = (branch.resume.fn(**args) if restored else wf.admit.fn(**args))
    except Exception as exc:  # noqa: BLE001 - inputs that do not give a start here: named
        return f"its {key} cannot be computed again from its inputs: {type(exc).__name__}: {exc}"
    if core.digest(again.get("state")) != core.digest(recorded["state"]):
        return f"its recorded {key} state is not the one its recorded inputs give"
    return None


def _prove(rid: str, results: Dict, engine, scenario, first: Optional[Dict], upto: int,
           manifest: Optional[Dict] = None) -> Tuple[Optional[Dict], List[Dict], str]:
    """(start, entries, problem) of the chain of run `rid` cut after step `upto` - the start (computed again from the
    run's recorded inputs, with `manifest`) and every step proved by the one chain check (verify_chain: links,
    records, provenance, each transition again) and its replayed fields."""
    from .branch import BranchWithheld, verify_chain
    if manifest is not None:
        why = start_problem(manifest, results)
        if why:
            return None, [], why
    cut = {n: v for n, v in results.items()
           if not (isinstance(n, str) and n.startswith("advance#") and n[8:].isdigit() and int(n[8:]) > upto)}
    try:
        start, entries = verify_chain([(rid, cut)], engine, scenario, first, current=True)
    except BranchWithheld as exc:
        return None, [], str(exc)
    except Exception as exc:  # noqa: BLE001 - malformed records: named, never proved
        return None, [], f"{type(exc).__name__}: {exc}"
    fields = replay_fields(start, entries, engine)
    return (start, entries, "") if not fields else (None, [], "; ".join(fields[:3]))


def _own_engine(results: Dict, scenario=None):
    """(engine, scenario) from the run's own recorded scenario when the caller gives none - loaded offline; (None,
    scenario) when it cannot be."""
    from .scenarios import load
    first = results.get("admit") or results.get("resume") or {}
    name = scenario if scenario is not None else (first.get("scenario") if isinstance(first, dict) else None)
    try:
        return load(name), name
    except Exception:  # noqa: BLE001 - no engine here: the proof is reported unavailable, never assumed
        return None, name


def failure_accounting(manifest: Dict, report: Dict, segment: Dict, start: Optional[Dict] = None, engine=None,
                       scenario=None, first: Optional[Dict] = None) -> Dict:
    """A failed run's account, from its records alone. The last verified boundary is proved, never assumed: the
    run's start and its committed steps are checked by the one chain check (with `engine`: every transition again,
    its replayed fields too) - the longest proved prefix gives the boundary (the initial or restored state when no
    step is proved, "unavailable" when not even the start is); a step that does not verify, and every step after it,
    gets no credit. Every decision by its logical identity - its own map, moment and item (role and actor from that
    item) - attempted, completed, applied (in a proved step only), unapplied (an orphan, with Gleitzeit's verdict) -
    apart from its transport attempts, each with its delivery (delivered; not delivered - a refusal before sending
    kept apart; unknown). `start` is not used: the start is the proved one."""
    from . import names
    seg = segment
    rid = seg["run"]
    if engine is None:
        engine, scenario = _own_engine(seg["results"], scenario)
    results, tasks = seg["results"], {_key(t): t for t in manifest.get("tasks") or [] if isinstance(t, dict)}
    numbers = sorted(int(n[8:]) for n in results if isinstance(n, str) and n.startswith("advance#") and
                     n[8:].isdigit() and isinstance(results[n], dict) and results[n].get("record") is not None)
    problems: List[str] = []
    proved, entries, proved_start = -1, [], None
    if engine is None:
        problems.append("no engine: the prefix is not proved")
    else:
        for upto in range(len(numbers), -1, -1):
            if upto and numbers[:upto] != list(range(1, upto + 1)):
                continue
            st, es, why = _prove(rid, results, engine, scenario, first, upto, manifest)
            if st is not None:
                proved, entries, proved_start = upto, es, st
                break
            problems.append(f"advance#{upto}: not proved: {why}" if upto else f"the run's start: not proved: {why}")
    if proved < 0:
        boundary = {"kind": "unavailable", "run": rid, "decision": None}
        last = None
    elif proved == 0:
        boundary = {"kind": "initial" if first is None else "restored", "run": rid,
                    "decision": proved_start.get("decisions")}
        last = proved_start
    else:
        last = entries[-1]["state"]
        boundary = {"kind": "step", "run": rid, "decision": last.get("decisions")}
    prefix = "verified" if proved == len(numbers) and proved >= 0 else (
        f"not proved beyond step {proved}" if proved >= 0 else "not proved")
    applied = {(idx + 1, k) for idx, e in enumerate(entries) for k in (e["record"].get("decided") or [])}  # moment
    by_task = {d.get("task"): d for d in report.get("decisions") or []}
    decisions, transport = [], {"attempts": 0, "delivered": 0, "not delivered": 0,
                                "not delivered (refused before sending)": 0, "unknown": 0}
    for name, t in sorted(tasks.items(), key=lambda kv: str(kv[0])):
        if not (isinstance(name, str) and names.decision_instance(name)):
            continue
        st = (t.get("state") or {}).get("status") if isinstance(t.get("state"), dict) else None
        base, tail = name.split("#", 1)
        model = tasks.get(f"{base}_model#{tail}") if name.startswith("agent-") else None
        attempts = [a for a in (model or {}).get("attempts") or [] if isinstance(a, dict)]
        deliveries = []
        for a in attempts:
            kind = "completed" if a.get("status") == "completed" else ((a.get("failure") or {}).get("kind")
                                                                         if isinstance(a.get("failure"), dict) else None)
            dv = DELIVERY.get(kind, "unknown")                    # unclassified: unknown, never "not sent"
            deliveries.append({"attempt": a.get("attempt"), "status": a.get("status"), "kind": kind or "unclassified",
                               "delivery": dv})
            transport["attempts"] += 1
            transport[dv] += 1
        item, why = instance_item(manifest, results, name)
        if why:
            problems.append(why)
        key = (item or {}).get("actor")
        res = (t.get("state") or {}).get("result") if st == "completed" else None
        if isinstance(res, dict) and res.get("actor") is not None and res.get("actor") != key:
            problems.append(f"{name}: its result names actor {res.get('actor')!r}, its item is {key!r}")
        gz = by_task.get(t.get("task_id")) or {}
        moment = int(tail.split("[")[0])
        decisions.append({"decision": name, "key": key, "role": (item or {}).get("role"), "moment": moment,
                          "attempted": bool(attempts) or st in ("completed", "failed"),
                          "completed": st == "completed",
                          "applied": st == "completed" and key is not None and (moment, key) in applied,
                          "gleitzeit": gz.get("verdict"), "failure": gz.get("failure"), "transport": deliveries})
    orphans = [d for d in decisions if d["completed"] and not d["applied"]]
    counts = {"attempted": sum(d["attempted"] for d in decisions), "completed": sum(d["completed"] for d in decisions),
              "applied": sum(d["applied"] for d in decisions), "unapplied": len(orphans),
              "orphans_verified": sum(d["gleitzeit"] == "verified" for d in orphans)}
    return {"run": rid, "status": seg["status"], "last_verified": boundary, "last_state": last, "prefix": prefix,
            "committed_steps": max(proved, 0), "recorded_steps": len(numbers), "decisions": decisions,
            "orphans": [d["decision"] for d in orphans], "counts": counts, "transport": transport,
            "problems": problems}


def _seals(manifest: Dict) -> List[Dict]:
    return [s for s in manifest.get("seals") or [] if isinstance(s, dict)]


def _ts(value):
    """A recorded time as a datetime, or None when it is missing or not a time."""
    from datetime import datetime
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def seal_chain_problems(manifest: Dict) -> List[str]:
    """Why the run's finishes are not this run's own chain, or []: every seal names this run; versions 1..n; the
    first names no predecessor and each later one names the digest of the one before; finish generations are whole
    numbers rising from 1; the finish times are usable and rising; the run state's last seal, version and finish
    generation are the chain's last. A consistent chain shows this run finished in that order - not that a rewritten
    store did not rewrite it alike (Gleitzeit's seals are the integrity layer for that)."""
    rid = manifest.get("workflow_id")
    chain = _seals(manifest)
    problems: List[str] = []
    if any(not isinstance(x, dict) for x in manifest.get("seals") or []):
        problems.append("a finish that is not a record")
    if not chain:
        return problems + ["no seals"]
    times, gens = [], []
    for n, s in enumerate(chain, 1):
        e = s.get("envelope") if isinstance(s.get("envelope"), dict) else {}
        if e.get("run") != rid:
            problems.append(f"seal {n} names run {e.get('run')!r}")
        if e.get("version") != n or not _int(e.get("version")):
            problems.append(f"seal {n} has version {e.get('version')!r}")
        want = None if n == 1 else chain[n - 2].get("seal")
        if e.get("previous") != want or (n > 1 and not (isinstance(want, str) and want)):
            problems.append(f"seal {n} names predecessor {str(e.get('previous'))[:24]!r}, not the seal before it")
        g = e.get("finish_generation")
        if not _int(g):
            problems.append(f"seal {n}: finish generation {g!r} is not a whole number")
        gens.append(g if _int(g) else None)
        t = _ts(e.get("sealed_at"))
        if t is None:
            problems.append(f"seal {n}: no usable finish time")
        times.append(t)
        if not (isinstance(s.get("seal"), str) and s["seal"]):
            problems.append(f"seal {n} has no digest")
    if gens and gens[0] != 1:
        problems.append(f"the first finish has generation {gens[0]!r}, not 1")
    if len({t.tzinfo is None for t in times if t is not None}) > 1:
        problems.append("finish times with and without an offset")
        times = [None]
    if all(g is not None for g in gens) and any(b <= a for a, b in zip(gens, gens[1:])):
        problems.append(f"finish generations {gens} do not rise")
    if all(t is not None for t in times) and any(b <= a for a, b in zip(times, times[1:])):
        problems.append("finish times do not rise")
    st = manifest.get("state") or {}
    last = chain[-1]
    if st.get("evidence_seal") != last.get("seal") or str(st.get("evidence_version")) != str(len(chain)) or \
            str(st.get("finish_generation")) != str(gens[-1]):
        problems.append("the run's state does not name the chain's last seal, version and finish generation")
    return problems


def recovery_evidence(manifest: Dict) -> Dict:
    """Whether the run's own records establish an in-place recovery of a failed run (Gleitzeit's retry): its finishes
    a consistent chain of this run's own (seal_chain_problems) with more than one finish, and a step whose failed
    attempts all ended - at usable recorded times - before the first finish and whose completed attempt started after
    it and ended by the last. An ordinary transport retry (failed attempts, then success, all within one first finish
    of generation 1) is not a recovery (kind None). Missing, malformed, inconsistent or contradictory facts - a lone
    later finish naming a predecessor, unusable times, a success outside the finishes - give "not established",
    never a recovery."""
    retried = []
    for t in manifest.get("tasks") or []:
        if not isinstance(t, dict):
            continue
        at = [a for a in t.get("attempts") or [] if isinstance(a, dict)]
        st = [a.get("status") for a in at]
        if "failed" in st and st and st[-1] == "completed":
            retried.append((t.get("key"), at))
    if not retried:
        return {"kind": None, "detail": "no step failed and then completed"}
    chain = _seals(manifest)
    problems = seal_chain_problems(manifest)
    if problems:
        return {"kind": "not established", "detail": "; ".join(problems[:3])}
    forms = {_ts(s["envelope"].get("sealed_at")).tzinfo is None for s in chain}
    for key, at in retried:                    # each attempt in its own order, at usable times of one form
        prev_end = None
        for a in at:
            start, end = _ts(a.get("started_at")), _ts(a.get("finished_at"))
            if start is None or end is None:
                return {"kind": "not established", "detail": f"{key}: attempt {a.get('attempt')}: times missing or "
                        "unusable"}
            forms |= {start.tzinfo is None, end.tzinfo is None}
            if len(forms) > 1:
                return {"kind": "not established", "detail": f"{key}: times with and without an offset"}
            if end < start or (prev_end is not None and start < prev_end):
                return {"kind": "not established", "detail": f"{key}: attempt {a.get('attempt')} out of its own "
                        "order"}
            prev_end = end
    first = _ts(chain[0]["envelope"].get("sealed_at"))
    last = _ts(chain[-1]["envelope"].get("sealed_at"))
    placed = []
    for key, at in retried:
        ends = [_ts(a.get("finished_at")) for a in at if a.get("status") == "failed"]
        start, end = _ts(at[-1].get("started_at")), _ts(at[-1].get("finished_at"))
        if any(e is None for e in ends) or start is None or end is None:
            return {"kind": "not established", "detail": f"{key}: attempt times missing or unusable"}
        if len(chain) == 1:
            if max(ends) <= start and end <= first:
                placed.append("within")
            else:
                return {"kind": "not established", "detail": f"{key}: attempts outside the run's one finish"}
        elif max(ends) <= first < start and end <= last:
            placed.append("across")
        elif end <= first:
            placed.append("within")
        else:
            return {"kind": "not established", "detail": f"{key}: its attempts are not placed by the finishes"}
    if "across" in placed:
        gens = [s["envelope"]["finish_generation"] for s in chain]
        return {"kind": "in-place retry", "detail": f"failed before the first finish, completed after it; finish "
                f"generations {gens}"}
    if len(chain) == 1:
        return {"kind": None, "detail": "one finish: the failed attempts and their success lie within it"}
    return {"kind": "not established", "detail": "more than one finish, but no step recovered across them"}


def _account_problem(supplied: Any, own: Dict) -> Optional[str]:
    """Why a supplied account of the failed run is not the one its records prove, or None."""
    from . import core
    if not isinstance(supplied, dict) or not isinstance(supplied.get("last_verified"), dict):
        return f"the supplied account is not an account ({type(supplied).__name__})"
    for f in ("run", "status", "prefix", "committed_steps", "recorded_steps"):      # its own claims, when present
        if f in supplied and core.canonical(supplied.get(f)) != core.canonical(own.get(f)):
            return f"the supplied account names {f} {supplied.get(f)!r}, the failed run proves {own.get(f)!r}"
    a, b = supplied["last_verified"], own["last_verified"]
    for f in ("run", "kind", "decision"):
        if core.canonical(a.get(f)) != core.canonical(b.get(f)):
            return f"the supplied account names {f} {a.get(f)!r}, the failed run proves {b.get(f)!r}"
    if core.digest(supplied.get("last_state")) != core.digest(own.get("last_state")):
        return "the supplied account's last state is not the one the failed run proves"
    return None


def _scripted_problem(manifest: Dict, results: Dict, name: str, scenario) -> Optional[str]:
    """Why a scripted decision instance is not its own policy's action on its own item, or None."""
    from . import core
    from . import workflow as wf
    item, why = instance_item(manifest, results, name)
    if why:
        return why
    try:
        again = wf.decide.fn(item, scenario)
    except Exception as exc:  # noqa: BLE001 - not recomputable: named
        return f"{name}: not recomputable: {type(exc).__name__}: {exc}"
    if core.canonical(again) != core.canonical(results.get(name)):
        return f"{name}: its result is not its policy's action on its item"
    return None


def _link_problem(name: str, t: Dict, failed: Dict) -> Optional[str]:
    """Why a reused task's link is not to the completed task of the same name in the failed run with the same result,
    in a failed run that names itself, or None."""
    from . import core
    fid = failed.get("workflow_id")
    r2, t2 = _link((t.get("state") or {}).get("reused_from"))
    if r2 is None:
        return f"{name}: its reuse link is malformed"
    if r2 != fid:
        return f"{name}: reused from run {r2}, not the failed run {fid}"
    if embedded_ids(failed, fid):
        return f"{name}: its source run names another run"
    origin = next((x for x in failed.get("tasks") or [] if isinstance(x, dict) and x.get("task_id") == t2), None)
    if origin is None:
        return f"{name}: reused from {fid}/{t2}, no such task"
    st = origin.get("state") or {}
    if origin.get("key") != name or st.get("status") != "completed" or \
            core.canonical(st.get("result")) != core.canonical((t.get("state") or {}).get("result")):
        return f"{name}: reused from {fid}/{origin.get('key')}, another task or another result"
    return None


def recovery(failed: Dict, recovered: Dict, kind: str, boundary: Optional[Dict] = None, engine=None,
             scenario=None, first: Optional[Dict] = None) -> Dict:
    """A recovery of a failed run, classified and proved from records.

    Runs: the input failed (its manifest and its state say so) and the recovery completed (both say so).
    Identity: a retry ("retry", Gleitzeit's in-place retry) is the same run, every task keeps its id and the exact
    ordered history of the failed run's attempts (each attempt record unchanged, none dropped, repeated or reordered;
    new attempts only after them), every step completed before is retained (same execution, same result), and the
    run shows an evidenced in-place recovery (recovery_evidence); a replay ("replay") is another run whose lineage
    names the failed run, and every reused task links to the completed task of the same name in the failed run with
    the same result.

    Decisions, each on its own evidence: a model decision is credited only on Gleitzeit's verdict for its exact task
    in the recovered run (a retry's retained or fresh decision verified; a replay's reused - verified through the
    failed run - or fresh); a scripted decision only when its result is its policy's action on its own item and, if
    reused, its link holds. Collectors are not decisions. The full inventory - none of the failed run's missing, none
    to credit is no recovery. Disputed credit is denied and named, whatever the transition replays to.

    Boundary: computed from the failed run (failure_accounting); a supplied `boundary` is a claim compared with it.
    The recovered run is proved by the one chain check, reaches exactly the proved last state, and its first new
    transition is present (unless the world ended there) and proved. The same assignments at every moment both runs
    reached."""
    from . import core, names
    problems: List[str] = []
    out: List[Dict] = []
    empty = {"kind": kind, "decisions": out, "problems": problems, "boundary": None, "first_transition": "not checked",
             "counts": {"retained": 0, "reused": 0, "fresh": 0}}
    twice: set = set()
    for what, m in (("failed run", failed), ("recovered run", recovered)):
        broken = manifest_problems(m)
        dup = [p for p in broken if "recorded twice" in p]
        if broken:
            problems += [f"the {what} is malformed: {p}" for p in broken]
        if broken and len(dup) == len(broken):     # only duplicates: those tasks get no credit, the others keep theirs
            ts = [t for t in m["tasks"] if isinstance(t, dict)]
            for t in ts:
                if [x.get("key") for x in ts].count(t.get("key")) > 1 or \
                        [x.get("task_id") for x in ts].count(t.get("task_id")) > 1:
                    twice.add(t.get("key"))
            continue
        if broken:
            return empty
        problems += [f"the {what}'s stored copies disagree: {p}" for p in graph_problems(m)]
    fid, rid = failed.get("workflow_id"), recovered.get("workflow_id")
    if failed.get("status") not in FAILED_RUN or (failed.get("state") or {}).get("status") != failed.get("status"):
        problems.append(f"the run offered as failed is {failed.get('status')!r} (its state "
                        f"{(failed.get('state') or {}).get('status')!r})")
    if recovered.get("status") not in SUCCESS or \
            (recovered.get("state") or {}).get("status") != recovered.get("status"):
        problems.append(f"the recovery is {recovered.get('status')!r} (its state "
                        f"{(recovered.get('state') or {}).get('status')!r}), not completed")
    before = {_key(t): t for t in failed.get("tasks") or [] if _key(t) not in twice}
    after = {_key(t): t for t in recovered.get("tasks") or [] if _key(t) not in twice}
    rof = replay_of(recovered)
    disputed: set = set(twice)                 # tasks whose kept history is disputed: no credit through them
    if kind == "retry":
        if rid != fid:
            problems.append(f"the retry is run {rid}, not the failed run {fid}")
        problems += [f"the retry's records: {p}" for p in embedded_ids(recovered, fid)]
        if rof:
            problems.append(f"the retry is a replay of {rof}")
        ev = recovery_evidence(recovered)
        if ev["kind"] != "in-place retry":
            problems.append(f"no evidenced in-place recovery: {ev['detail']}")
        for name, t in before.items():
            a_before = list(t.get("attempts") or [])
            t_after = after.get(name)
            if t_after is None:
                problems.append(f"{name}: missing from the retry")
                disputed.add(name)
                continue
            if t_after.get("task_id") != t.get("task_id"):
                problems.append(f"{name}: task id {t_after.get('task_id')!r}, the failed run's {t.get('task_id')!r}")
                disputed.add(name)
            a_after = list(t_after.get("attempts") or [])
            if core.canonical(a_after[:len(a_before)]) != core.canonical(a_before):
                problems.append(f"{name}: the failed run's attempt history ({len(a_before)}, failed attempts "
                                "included) is not kept unchanged and in order by the retry")
                disputed.add(name)
            ids = [a.get("execution_id") if isinstance(a, dict) else None for a in a_after]
            if not all(isinstance(x, str) and x for x in ids):
                problems.append(f"{name}: an attempt without a text execution id")
                disputed.add(name)
            elif len(set(ids)) != len(ids):
                problems.append(f"{name}: an attempt recorded twice")
                disputed.add(name)
            was, now = t.get("state") or {}, t_after.get("state") or {}
            if was.get("status") == "completed" and (
                    now.get("status") != "completed" or now.get("execution_id") != was.get("execution_id") or
                    core.canonical(now.get("result")) != core.canonical(was.get("result"))):
                problems.append(f"{name}: completed in the failed run, not retained by the retry (execution or "
                                "result changed)")
                disputed.add(name)
        seals_before, seals_after = list(failed.get("seals") or []), list(recovered.get("seals") or [])
        own = failed.get("state") or {}
        if not seals_before or not isinstance(seals_before[-1], dict) or \
                own.get("evidence_seal") != seals_before[-1].get("seal"):
            problems.append("the failed run's records lack the seal of its finish - the retry's earlier finish "
                            "cannot be compared with it")
        if core.canonical(seals_after[:len(seals_before)]) != core.canonical(seals_before):
            problems.append("the retry does not keep the failed run's finishes unchanged")
    elif kind == "replay":
        origin, oproblem = replay_origin(recovered)
        if oproblem:
            problems.append(oproblem)
        if rid == fid:
            problems.append(f"run {rid} is offered as a replay of itself")
        elif origin != fid:
            problems.append(f"run {rid} is not a replay of {fid} (its records name {origin!r})")
        if recovery_evidence(recovered)["kind"] == "in-place retry":
            problems.append(f"run {rid} shows an in-place retry, not a replay")
    else:
        problems.append(f"recovery kind {kind!r} unknown")
    if engine is None:
        engine, scenario = _own_engine(segment_of(failed)["results"], scenario)
    own = failure_accounting(failed, _check(failed), segment_of(failed), None, engine=engine, scenario=scenario,
                             first=first)
    if boundary is not None:
        why = _account_problem(boundary, own)
        if why:
            problems.append(why)
    boundary = own
    for name, whys in execution_problems(recovered).items():
        problems.append(f"{name}: {whys[0]}")
        disputed.add(name)
    seg_f, seg_r = segment_of(failed), segment_of(recovered)
    report = _check(recovered)
    links_pool = {fid: failed, rid: recovered} if rid != fid else {rid: recovered}
    verdicts = {d.get("task"): d for d in report.get("decisions") or []}
    pool = {fid: failed, rid: recovered} if rid != fid else {rid: recovered}
    classes = {d.get("task"): d for d in _decision_classes(rid, report, pool, {})}
    sc_name = scenario if isinstance(scenario, str) or scenario is None else None
    if sc_name is None:
        sc_name = (seg_f["results"].get("admit") or seg_f["results"].get("resume") or {}).get("scenario")
    for name, t in sorted(after.items(), key=lambda kv: str(kv[0])):
        dkind = names.decision_instance(name) if isinstance(name, str) else None
        if not dkind:
            continue
        st = t.get("state") or {}
        was = (before.get(name) or {}).get("state") or {}
        cls, why = None, None
        if dkind == "model":
            base, tail = name.split("#", 1)
            mst = (after.get(f"{base}_model#{tail}") or {}).get("state") or {}
            mwas = (before.get(f"{base}_model#{tail}") or {}).get("state") or {}
            if kind == "retry":
                v = (verdicts.get(t.get("task_id")) or {}).get("verdict")
                if v != "verified":
                    why = f"{name}: Gleitzeit's verdict on it is {v!r}"
                elif mwas.get("status") == "completed":
                    same = mst.get("execution_id") == mwas.get("execution_id") and \
                        core.canonical(mst.get("result")) == core.canonical(mwas.get("result"))
                    cls, why = ("retained", None) if same else (None, f"{name}: completed before, not retained")
                else:
                    cls = "fresh"
            else:
                d = classes.get(t.get("task_id")) or {}
                cls = {"verified through source": "reused", "verified directly": "fresh"}.get(d.get("class"))
                if cls is None:
                    why = f"{name}: {d.get('class') or 'not checked'}: {d.get('reason')}"
        else:
            why = _scripted_problem(recovered, seg_r["results"], name, sc_name) if st.get("status") == "completed" \
                else f"{name}: not completed"
            if why is None:
                if kind == "retry":
                    if was.get("status") == "completed":
                        same = st.get("execution_id") == was.get("execution_id") and \
                            core.canonical(st.get("result")) == core.canonical(was.get("result"))
                        cls, why = ("retained", None) if same else (None, f"{name}: completed before, not retained")
                    else:
                        cls = "fresh"
                elif st.get("reused_from"):
                    why, _ = link_problem(name, t, replay_origin(recovered)[0], links_pool)
                    cls = None if why else "reused"
                else:
                    cls = "fresh"
        if why is None and dkind == "model":
            base, tail = name.split("#", 1)
            steps = {name} | {f"{base}{x}#{tail}" for x in ("_request", "_model", "_read", "_check")}
            if steps & disputed:
                why = f"{name}: its steps' kept history is disputed ({sorted(steps & disputed)[0]})"
        elif why is None and name in disputed:
            why = f"{name}: its kept history is disputed"
        if why is None:
            moment = name.rsplit("#", 1)[1].split("[")[0]
            dues = sorted(d for d in disputed if isinstance(d, str) and d.split("#")[0].startswith("due")
                          and d.endswith(f"#{moment}"))
            if dues:
                why = f"{name}: its due list {dues[0]} has no execution of its own"
        if why:
            problems.append(why)
            cls = "not credited"
        out.append({"decision": name, "kind": dkind, "class": cls})
    if kind == "replay":
        for name, t in after.items():
            if (t.get("state") or {}).get("reused_from") and not (isinstance(name, str) and
                                                                   names.decision_instance(name)):
                why, _ = link_problem(name, t, replay_origin(recovered)[0], links_pool)
                if why:
                    problems.append(why)
    want = sorted(n for n in before if isinstance(n, str) and names.decision_instance(n))
    have = sorted(d["decision"] for d in out)
    if not have:
        problems.append("the recovered run has no decision to credit")
    missing = sorted(set(want) - set(have))
    if missing:
        problems.append(f"decisions of the failed run missing from the recovery: {missing[:4]}")
    for name, items in sorted(seg_r["results"].items(), key=lambda kv: str(kv[0])):
        if isinstance(name, str) and name.split("#")[0].startswith("due") and isinstance(items, list):
            theirs = seg_f["results"].get(name)
            if isinstance(theirs, list):
                a = [i.get("agent") if isinstance(i, dict) else None for i in theirs]
                b = [i.get("agent") if isinstance(i, dict) else None for i in items]
                if a != b:
                    problems.append(f"{name}: the recovery's assignment {b} differs from the failed run's {a}")
    reached, transition = None, "not checked"
    last = boundary.get("last_state")
    if boundary["last_verified"].get("kind") == "unavailable" or last is None:
        problems.append("the failed run's boundary is not proved - the recovery cannot be tied to it")
    elif engine is None:
        problems.append("no engine: the recovered run is not proved")
    else:
        res = seg_r["results"]
        numbers = sorted(int(n[8:]) for n in res if isinstance(n, str) and n.startswith("advance#") and n[8:].isdigit())
        st0, entries, why = _prove(rid, res, engine, scenario, first, numbers[-1] if numbers else 0, recovered)
        if st0 is None:
            problems.append(f"the recovered run is not proved: {why}")
        else:
            n = last.get("decisions")
            states = [st0] + [e["state"] for e in entries]
            at = [x for x in states if x.get("decisions") == n]
            if not at:
                problems.append(f"the recovered run never reaches the last verified state (decision {n})")
            elif core.digest(at[0]) != core.digest(last):
                problems.append(f"the recovered run's state at decision {n} is not the last verified state")
            else:
                reached = "the recovered run reaches the last verified state"
                if last.get("done"):
                    transition = "none - the world ended at the boundary"
                elif any(e["record"].get("decision", 0) > n for e in entries):
                    transition = "verified"
                else:
                    transition = "missing"
                    problems.append(f"the first recovered transition after decision {n} is missing")
    return {"kind": kind, "decisions": out, "problems": problems, "boundary": reached, "first_transition": transition,
            "counts": {c: sum(d["class"] == c for d in out) for c in ("retained", "reused", "fresh")}}


def _inputs(manifest: Dict, key: str) -> Dict:
    for t in (manifest.get("definition") or {}).get("tasks") or []:
        if isinstance(t, dict) and t.get("key") == key:
            args = ((t.get("params") or {}).get("inputs") or {}).get("__args__")
            return args if isinstance(args, dict) else {}
    return {}


def planned_inputs(manifest: Dict, exp, entry: Dict, cfg: Optional[Dict], replayable: bool = True,
                   children: Optional[Dict] = None) -> List[str]:
    """The plan against what ran, from the run's own records (`replayable`: the caller's statement that this host's
    simulation made the run - run_verdict passes its producer check's result; it is not derived from the record
    here): an initial run's admitted state is the one the plan's
    seed, world and scenario give (planspiel.workflow.admit computed again offline from the planned inputs) and its
    stored inputs are those; a restored run's scenario the plan's; every executed model request (the request step's
    result - what was sent) is the one the plan's settings give for its role and selector (planspiel.settings.resolve,
    then Gleitzeit's public decisions.preflight on the request's own form), and its stored template the plan's
    selector and settings (no settings: None and {} alike)."""
    from . import core
    from . import workflow as wf
    from .experiment import world_of
    from .scenarios import deciding
    from .settings import resolve
    problems: List[str] = []
    scenario = exp.scenario_arg()
    results = segment_of(manifest)["results"]
    if entry.get("entry") == "initial":
        got = _inputs(manifest, "admit")
        if cfg is None:
            problems.append("no planned world to bind its inputs to")
        else:
            for field, want in (("seed", cfg.get("seed")), ("world", world_of(cfg)), ("scenario", scenario)):
                if core.canonical(got.get(field)) != core.canonical(want):
                    problems.append(f"its recorded {field} {str(got.get(field))[:80]!r}, the planned world's "
                                    f"{str(want)[:80]!r}")
            admitted = (results.get("admit") or {}).get("state") if isinstance(results.get("admit"), dict) else None
            try:
                if not replayable:
                    raise LookupError("not on this host")
                planned_start = wf.admit.fn(**{**got, "seed": cfg.get("seed"), "world": world_of(cfg),
                                               "scenario": scenario})["state"]
                if core.digest(planned_start) != core.digest(admitted):
                    problems.append("its admitted state is not the one the planned seed, world and scenario give")
            except LookupError:
                pass                     # another producer's simulation: reported unavailable by the run verdict
            except Exception as exc:  # noqa: BLE001 - the planned world gives no start here: named
                problems.append(f"the planned world's start cannot be computed: {type(exc).__name__}: {exc}")
    else:
        got = _inputs(manifest, "resume")
        if core.canonical(got.get("scenario")) != core.canonical(scenario):
            problems.append(f"its recorded scenario {str(got.get('scenario'))[:80]!r}, the plan's {str(scenario)[:80]!r}")
    # the decision policy: a recorded input of the run's first step since it became one, `family` beside it.
    # A recorded policy is compared. A missing one is absent evidence: named, and never attributed to a policy or to
    # a producer - neither a version nor replayability establishes which rule a run without the record was made
    # with, and the released versions had no such policy. `replayable` is the caller's statement about the producer
    # (run_verdict derives it from the producer check); it is not checked against the record here.
    policy = exp.decision_policy()
    if "decision" in got:
        if core.canonical(got.get("decision")) != core.canonical(policy):
            problems.append(f"its recorded decision policy {str(got.get('decision'))[:80]!r}, the plan's {policy!r}")
    elif replayable:                           # this host's simulation records it, always
        problems.append("no recorded decision policy in its first step - a run of this code records it")
    elif "family" in got:                      # no producer writes `family` without `decision`, a null family included
        problems.append("its first step records `family` and no decision policy - no producer writes that; the "
                        "record is inconsistent")
    elif policy != {"reader": "strict-v1", "constraints": "require"}:
        problems.append(f"no recorded decision policy in its first step - nothing in the record shows that the "
                        f"plan's {policy!r} applied")
    problem = family_problem(got.get("family"), entry.get("family"))     # the family occurrence
    if problem:
        problems.append(problem)
    engine = exp.engine()
    cast = entry.get("cast")
    problems += policy_problems(manifest, exp.decision_policy(),
                                [_tok(role) for role in deciding(engine)
                                 if isinstance(spec := (cast.get(role) if isinstance(cast, dict) else cast), str)
                                 and any(_model_selector(x) for x in spec.replace(">", "@").split("@"))])
    loop = _loop(manifest.get("definition") or {}) or {}
    templates = {t.get("key"): t for t in loop.get("tasks") or [] if isinstance(t, dict)}
    for role in deciding(engine):
        spec = cast.get(role) if isinstance(cast, dict) else cast
        if not isinstance(spec, str):
            continue
        selectors = sorted({x for x in spec.replace(">", "@").split("@") if _model_selector(x)} |
                           ({spec} if _model_selector(spec) else set()))
        mkey = f"model-{_tok(role)}"
        rkey = f"agent-{_tok(role)}_request"
        if not selectors:
            if mkey in templates:
                problems.append(f"role {role}: a model map {mkey} for a cast without a model agent")
            continue
        mmap = templates.get(mkey)
        members = {m.get("key"): m for m in (mmap or {}).get("tasks") or [] if isinstance(m, dict)}
        req = members.get(rkey)
        if mmap is None or req is None:
            problems.append(f"role {role}: the cast gives a model agent, the recorded definition has no "
                            f"{mkey}/{rkey}")
            continue
        if req.get("method") != "json/model_request" or req.get("protocol") != "json/v1":
            problems.append(f"{rkey}: method {req.get('method')!r} and protocol {req.get('protocol')!r}, not a "
                            "model request (json/model_request, json/v1)")
        params = req.get("params") if isinstance(req.get("params"), dict) else {}
        selector = params.get("model")
        if selector not in selectors:
            problems.append(f"{rkey}: selector {selector!r}, the cast gives {spec!r}")
            continue
        want = resolve(_planned_options(exp, entry.get("world"), children), role, selector)["sent"]
        stored = params.get("options")
        if not (stored is None or isinstance(stored, dict)):
            problems.append(f"{rkey}: settings {stored!r} - not settings (an object, or none)")
        elif core.canonical(stored or {}) != core.canonical(want or {}):
            problems.append(f"model request {rkey}: settings {stored!r}, the plan resolves {want!r}")
        for name, sent in sorted(results.items(), key=lambda kv: str(kv[0])):
            if not (isinstance(name, str) and name.startswith(rkey + "#")):
                continue
            if not isinstance(sent, dict):
                problems.append(f"{name}: no request record")
                continue
            try:
                from gleitzeit import decisions
                again = decisions.preflight(selector, sent.get("schema"), want, exp.decision_policy()["constraints"])
            except Exception as exc:  # noqa: BLE001 - the plan's settings are not sendable: named
                problems.append(f"{name}: the plan's settings give no request: {type(exc).__name__}: {exc}")
                continue
            differ = sorted(k for k in set(again) | set(sent) if core.canonical(again.get(k)) !=
                            core.canonical(sent.get(k)))
            if differ:
                problems.append(f"{name}: the request sent differs from the plan's in {differ}")
    return problems


POLICY_STEPS = (("_request", "json/model_request", "constraints"), ("_read", "json/read", "reader"),
                ("", "json/decision", "reader"))


def _base(key: Any) -> Optional[str]:
    return key.split("#")[0] if isinstance(key, str) else None


def policy_problems(manifest: Dict, policy: Dict[str, str], tokens: List[str]) -> List[str]:
    """The plan's decision policy against every place a run records it, found by structure and by the named steps
    of each model role (`tokens`, planspiel.names): each role's request (json/model_request, its constraint), reading
    (json/read) and decision (json/decision, their reader) - in the stored definition, in every committed expansion
    (graph.added, nested tasks included) and stored graph object, each with its own method - and, in the task
    records, the request's, decision's, binding's and model map's results and each world record's actor provenance.
    Other data - a scenario's state, an action, a prompt - is never searched; a reading's own entries (both readers)
    are Gleitzeit's evidence, checked by decisions.check."""
    problems: List[str] = []
    steps = {f"agent-{t}{suffix}": (method, field) for t in tokens for suffix, method, field in POLICY_STEPS}

    def template(node, where):                 # task definitions only: through tasks, loop and task, nothing else
        if isinstance(node, list):
            for v in node:
                template(v, where)
            return
        if not isinstance(node, dict):
            return
        name = _base(node.get("key") or node.get("name"))
        if name in model_maps:                 # a role's model map: its named steps, every one, by name
            have = {_base(c.get("key") or c.get("name")) for c in node.get("tasks") or [] if isinstance(c, dict)}
            tok = name[len("model-"):]
            for suffix, _, _ in POLICY_STEPS:
                if f"agent-{tok}{suffix}" not in have:
                    problems.append(f"{where} {node.get('key') or name}: no step agent-{tok}{suffix}")
        if name in steps:
            method, field = steps[name]
            params = node.get("params") if isinstance(node.get("params"), dict) else {}
            if node.get("method") != method:
                problems.append(f"{where} {name}: method {node.get('method')!r}, not {method}")
            if params.get(field) != policy[field]:
                problems.append(f"{where} {name}: {field} {params.get(field)!r}, the plan's {policy[field]!r}")
        for k in ("tasks", "loop", "task"):
            if k in node:
                template(node[k], where)

    def same(where, field, got):
        if got != policy[field]:
            problems.append(f"{where}: {field} {got!r}, the plan's {policy[field]!r}")

    def decision(where, d):
        if isinstance(d, dict):
            same(where + " decision", "reader", d.get("reader"))
            request = d.get("request")
            same(where + " decision's request", "constraints",
                 request.get("constraints") if isinstance(request, dict) else None)

    def bound(where, r):                       # a binding's result: the decision and the provenance it records
        if isinstance(r, dict):
            decision(where, r.get("decision"))
            if isinstance(r.get("provenance"), dict):
                same(where + " provenance", "reader", r["provenance"].get("reader"))

    model_maps = {f"model-{t}" for t in tokens}
    graph = manifest.get("graph") if isinstance(manifest.get("graph"), dict) else {}
    template(manifest.get("definition"), "definition")
    added = {a["task"].get("key") for a in graph.get("added") or []
             if isinstance(a, dict) and isinstance(a.get("task"), dict)}
    results = segment_of(manifest).get("results") or {}
    for name, value in results.items():        # every executed item of a model map: its named steps committed
        base = _base(name)
        if base in model_maps and isinstance(value, list) and "#" in name:
            tok = base[len("model-"):]
            moment = name.split("#", 1)[1]
            for j in range(len(value)):
                for suffix, _, _ in POLICY_STEPS:
                    if f"agent-{tok}{suffix}#{moment}[{j}]" not in added:
                        problems.append(f"graph.added: no step agent-{tok}{suffix}#{moment}[{j}] for item {j} of "
                                        f"{name}")
    template([a.get("task") for a in graph.get("added") or [] if isinstance(a, dict)], "graph.added")
    objects = graph.get("objects")
    template(list(objects.values()) if isinstance(objects, dict) else [], "graph object")
    binds = {f"bind-{t}" for t in tokens}
    for t in manifest.get("tasks") or []:
        if not isinstance(t, dict):
            continue
        name, st = _base(t.get("key")), t.get("state") if isinstance(t.get("state"), dict) else {}
        result = st.get("result")
        if name in steps and steps[name][0] == "json/model_request" and isinstance(result, dict):
            same(f"{t['key']} result", "constraints", result.get("constraints"))
        elif name in steps and steps[name][0] == "json/decision":
            decision(t["key"], result)
        elif name in binds:
            bound(t["key"], result)
        elif name in model_maps and isinstance(result, list):
            for r in result:
                bound(t["key"], r)
        elif name == "advance" and isinstance(result, dict) and isinstance(result.get("record"), dict):
            for actor, prov in (result["record"].get("agents") or {}).items():
                if isinstance(prov, dict) and prov.get("kind") == "model":
                    same(f"{t['key']} record {actor}", "reader", prov.get("reader"))
    return list(dict.fromkeys(problems))


def _tok(role: str) -> str:
    from .names import tok
    return tok(role)


def collected_status_problem(collected: Any, manifest: Dict) -> Optional[str]:
    """The status the runner noted when its wait for the run ended, against the run's final status: no note (the
    runner stopped) or a timeout (it gave up waiting; the run went on) is an interruption, not a contradiction; a
    failure noted for a run that completed later is explained only by an in-place recovery its records show (a
    step whose failed attempts are followed by a completed one); any other difference is a contradiction."""
    final = manifest.get("status")
    if collected is None or collected == "timeout" or collected == final:
        return None
    if collected in SUCCESS and final in SUCCESS:
        return None
    if collected in FAILED_RUN and final in SUCCESS:
        ev = recovery_evidence(manifest)
        if ev["kind"] == "in-place retry":
            return None                           # recovered in place after the runner's wait ended - evidenced
        return (f"collected status {collected!r}, the run's final status {final!r}, and no evidenced in-place "
                f"recovery ({ev['detail']})")
    return f"collected status {collected!r} contradicts the run's final status {final!r}"


def embedded_ids(manifest: Dict, rid: str) -> List[str]:
    """The run id as the run's own records name it - its state and every task's state - against `rid`: two runs of
    equal content filed under each other's ids are told apart by id, not by content."""
    problems = []
    own = (manifest.get("state") or {}).get("workflow_id")
    if own != rid:
        problems.append(f"the run's state names run {own!r}")
    other = set()
    for t in manifest.get("tasks") or []:
        st = (t.get("state") or {}) if isinstance(t, dict) else {}
        named = st.get("workflow_id")
        if (st.get("status") == "completed" or named is not None) and named != rid:
            other.add(str(named))                      # a completed task names its run; any named one, this one
    other = sorted(other)
    if other:
        problems.append(f"task records name run(s) {other[:3]}")
    return problems


def manifest_problems(manifest: Any) -> List[str]:
    """Why a supplied manifest is not readable as one run's records (a type or a field missing) - each named; the
    run is then failed and nothing else is concluded from it."""
    if not isinstance(manifest, dict):
        return [f"the manifest is a {type(manifest).__name__}"]
    problems = []
    if not isinstance(manifest.get("workflow_id"), str):
        problems.append("its run id is not text")
    for field, kind in (("definition", dict), ("state", dict), ("tasks", list)):
        if not isinstance(manifest.get(field), kind):
            problems.append(f"its {field} is not a{'n object' if kind is dict else ' list'}")
    if "lineage" in manifest and not isinstance(manifest.get("lineage"), dict):
        problems.append("its lineage is not an object")
    if "seals" in manifest and not (isinstance(manifest.get("seals"), list) and
                                    all(isinstance(x, dict) for x in manifest["seals"])):
        problems.append("its seals are not a list of objects")
    dtasks = (manifest.get("definition") or {}).get("tasks") if isinstance(manifest.get("definition"), dict) else []
    if dtasks is not None and not isinstance(dtasks, list):
        problems.append(f"its definition's tasks are a {type(dtasks).__name__}, not a list")
        dtasks = []
    for n, t in enumerate(dtasks or []):
        if not isinstance(t, dict) or not isinstance(t.get("key"), str):
            problems.append(f"definition task {n} has no name")
    keys = []
    for n, t in enumerate(manifest.get("tasks") if isinstance(manifest.get("tasks"), list) else []):
        if not isinstance(t, dict):
            problems.append(f"task {n} is not an object")
            continue
        if not isinstance(t.get("key"), str):
            problems.append(f"task {n} has no name")
        if not isinstance(t.get("task_id"), str):
            problems.append(f"task {t.get('key')!r} has no id")
        if not isinstance(t.get("state"), dict):
            problems.append(f"task {t.get('key')!r} has no state")
        if not isinstance(t.get("attempts", []), list) or not all(isinstance(a, dict) for a in t.get("attempts") or []):
            problems.append(f"task {t.get('key')!r}: its attempts are not a list of records")
        keys.append(t.get("key"))
    listed = manifest.get("tasks") if isinstance(manifest.get("tasks"), list) else []
    names = [t.get("key") for t in listed if isinstance(t, dict)]
    ids = [t.get("task_id") for t in listed if isinstance(t, dict)]
    for what, xs in (("name", names), ("id", ids)):
        twice = sorted({str(x) for x in xs if xs.count(x) > 1})
        if twice:
            problems.append(f"task {what}(s) recorded twice: {twice[:3]}")
    return problems


def replay_origin(manifest: Dict) -> Tuple[Optional[str], Optional[str]]:
    """(origin, problem) of a run: the run its lineage and its state name as the one it replays. Both copies must
    agree when both are recorded; one copy alone (an older record) is the origin; none: not a replay. Never
    invented."""
    lineage = manifest.get("lineage") if isinstance(manifest.get("lineage"), dict) else {}
    a = lineage.get("replay_of")
    b = (manifest.get("state") or {}).get("replay_of") if isinstance(manifest.get("state"), dict) else None
    for where, v in (("lineage", a), ("state", b)):
        if v is not None and not (isinstance(v, str) and v):
            return None, f"its {where} names an origin that is not a run id ({str(v)[:30]!r})"
    if a and b and a != b:
        return None, f"its lineage replays {a!r}, its state {b!r} - conflicting origins"
    return (a or b or None), None


def replay_of(manifest: Dict) -> Optional[str]:
    origin, problem = replay_origin(manifest)
    return origin or ("<conflicting origins>" if problem else None)


def _loop_and_collectors(manifest: Dict) -> set:
    loop = _loop(manifest.get("definition") or {}) or {}
    return {"course"} | {t.get("key") for t in loop.get("tasks") or [] if isinstance(t, dict) and
                         isinstance(t.get("map"), str)}


def execution_problems(manifest: Dict) -> Dict[str, List[str]]:
    """{task name: why its record is not one consistent execution} - the one evidence rule for the full verifier, the
    run verdict and the recovery helper, on what the engine records:
    - a completed task that ran: attempts numbered 1..n, each a record with a non-empty text execution id, its worker
      and usable start and end times (start <= end, each attempt after the one before), every attempt but the last
      ended without success, the last completed; the task's own execution and worker are the last attempt's;
    - a reused task: its link, and no local execution (no attempts, no execution id);
    - a loop or a map's collector: no execution of its own;
    - an execution id names one attempt of one task in the run.
    Two absent values, invented or repeated ids, repeated or copied attempts do not make an execution. An internally
    consistent rewrite of both sides is beyond this check."""
    out: Dict[str, List[str]] = {}
    own = _loop_and_collectors(manifest)
    seen: Dict[str, str] = {}

    def bad(name, why):
        out.setdefault(name, []).append(why)
    for t in manifest.get("tasks") or []:
        if not isinstance(t, dict):
            continue
        name, st = t.get("key"), t.get("state") if isinstance(t.get("state"), dict) else {}
        attempts = t.get("attempts") or []
        for a in attempts:
            x = a.get("execution_id") if isinstance(a, dict) else None
            if isinstance(x, str) and x:
                if x in seen and seen[x] != name:
                    bad(name, f"execution {x} also recorded for {seen[x]}")
                    bad(seen[x], f"execution {x} also recorded for {name}")
                seen.setdefault(x, name)
        if st.get("status") != "completed":
            continue
        base, _, tail = (name or "").partition("#")
        if st.get("reused_from"):
            if attempts or st.get("execution_id") is not None:
                bad(name, "reused, yet with an execution of its own")
            continue
        if base in own and "[" not in tail:
            if attempts or st.get("execution_id") is not None:
                bad(name, "a loop or collector naming an execution or attempts of its own")
            continue
        if not attempts or not all(isinstance(a, dict) for a in attempts):
            bad(name, "completed with no attempt record")
            continue
        numbers = [a.get("attempt") for a in attempts]
        if not all(_int(x) for x in numbers) or numbers != list(range(1, len(attempts) + 1)):
            bad(name, f"attempts numbered {numbers}")
        if not all(isinstance(a.get("status"), str) and a["status"] for a in attempts):
            bad(name, "an attempt without its status")
        counter = st.get("attempts")
        if counter is not None:
            if isinstance(counter, int) and not isinstance(counter, bool):
                stated = counter
            elif isinstance(counter, str):
                stated = len(attempts) if counter == str(len(attempts)) else None   # the engine's decimal text
            else:
                stated = None                              # a float, a boolean or anything else: not a count
            if stated != len(attempts):
                bad(name, f"its state counts {counter!r} attempts, {len(attempts)} are recorded")
        ids = [a.get("execution_id") for a in attempts]
        if not all(isinstance(x, str) and x for x in ids):
            bad(name, "an attempt without a text execution id")
        elif len(set(ids)) != len(ids):
            bad(name, "an attempt recorded twice")
        prev = None
        for a in attempts:
            start, end = _ts(a.get("started_at")), _ts(a.get("finished_at"))
            if not (isinstance(a.get("worker_id"), str) and a["worker_id"]) or start is None or end is None:
                bad(name, f"attempt {a.get('attempt')}: no worker or usable times")
                break
            if (start.tzinfo is None) != (end.tzinfo is None):            # compatible forms before any ordering
                bad(name, f"attempt {a.get('attempt')}: its start and end times with and without an offset")
                break
            if prev is not None and (prev.tzinfo is None) != (start.tzinfo is None):
                bad(name, f"attempt {a.get('attempt')}: times with and without an offset beside the attempt before")
                break
            if end < start or (prev is not None and start < prev):
                bad(name, f"attempt {a.get('attempt')} out of its own order")
                break
            prev = end
        if any(a.get("status") == "completed" for a in attempts[:-1]) or attempts[-1].get("status") != "completed":
            bad(name, "its attempts do not end in one completed attempt")
        last = attempts[-1]
        if st.get("execution_id") != last.get("execution_id") or (
                "worker_id" in st and st.get("worker_id") != last.get("worker_id")):
            bad(name, f"its execution {st.get('execution_id')!r} is not its last completed attempt's")
    return out


def task_record_problems(manifest: Dict) -> List[str]:
    """Each task's record against its run: reuse markers only in replays and only as links; one consistent execution
    for every completed task (execution_problems)."""
    problems: List[str] = []
    replay = replay_of(manifest)
    for t in manifest.get("tasks") or []:
        if not isinstance(t, dict):
            continue
        st, name = t.get("state") or {}, t.get("key")
        if st.get("reused_from") is not None and not (isinstance(st.get("reused_from"), str) and
                                                       _link(st.get("reused_from"))[0]):
            problems.append(f"task {name}: a reuse marker that is no link ({str(st.get('reused_from'))[:40]!r})")
        if st.get("reused_from") and not replay:
            problems.append(f"task {name}: a reuse marker ({str(st.get('reused_from'))[:60]}) in a run that is no "
                            "replay")
    for name, whys in sorted(execution_problems(manifest).items(), key=lambda kv: str(kv[0])):
        problems += [f"task {name}: {w}" for w in whys]
    return problems


def chain_of(origin: Optional[str], pool: Dict[str, Dict], limit: int = 16) -> Tuple[List[str], Optional[str]]:
    """(the runs reached from `origin` through each supplied run's own origin, the first run on that path not
    supplied)."""
    chain, run = [], origin
    while run and len(chain) < limit:
        chain.append(run)
        m = pool.get(run)
        if m is None:
            return chain, run
        nxt, _ = replay_origin(m)
        run = nxt
    return chain, None


def link_problem(name: str, t: Dict, origin: Optional[str], pool: Dict[str, Dict],
                 depth: int = 0) -> Tuple[Optional[str], bool]:
    """(why a reused task's links are not proved, whether that is only unavailable evidence). `reused_from` names the
    ultimate supplier, `reused_via` the immediate parent (Gleitzeit's provenance): the parent must be the run's origin
    and its task of the same name with the same result; the supplier must be the origin or a run reached from it
    through the supplied runs' own origins, holding the completed task of the same name with the same result and
    its own execution evidence. A run on the path not supplied: unavailable, never verified."""
    from . import core
    st = t.get("state") or {}
    result = st.get("result")
    via = st.get("reused_via")
    if not origin:
        return f"{name}: reused, but its run names no origin", False
    if via is not None:
        vr, vt = _link(via)
        if vr is None:
            return f"{name}: its immediate parent link {via!r} is malformed", False
        if vr != origin:
            return f"{name}: its immediate parent {vr} is not its run's origin {origin}", False
        vm = pool.get(vr)
        if vm is None:
            return f"{name}: its immediate parent run {vr} - source unavailable", True
        if manifest_problems(vm):
            return f"{name}: its immediate parent run {vr} is malformed ({manifest_problems(vm)[0]})", False
        if graph_problems(vm):
            return f"{name}: its immediate parent run {vr}: its stored copies disagree ({graph_problems(vm)[0]})", False
        vtask = next((x for x in vm.get("tasks") or [] if isinstance(x, dict) and x.get("task_id") == vt), None)
        if vtask is None or vtask.get("key") != name or (vtask.get("state") or {}).get("status") != "completed" or \
                core.canonical((vtask.get("state") or {}).get("result")) != core.canonical(result):
            return f"{name}: its immediate parent task {vr}/{vt} is not this task completed with this result", False
        vst = vtask.get("state") or {}
        if vst.get("reused_from"):          # the parent reused it too: the chain agrees and is proved at that hop
            if vst.get("reused_from") != st.get("reused_from"):
                return (f"{name}: its parent {vr} reused it from {vst.get('reused_from')}, this run names "
                        f"{st.get('reused_from')} - the chain does not agree"), False
            if depth >= 16:
                return f"{name}: the reuse chain is too long", False
            why, only = link_problem(name, vtask, replay_origin(vm)[0], pool, depth + 1)
            if why:
                return f"{name}: at its parent {vr}: {why}", only
        elif st.get("reused_from") != f"{vr}/{vt}":
            return f"{name}: its parent {vr} ran it, but this run names supplier {st.get('reused_from')}", False
    r2, t2 = _link(st.get("reused_from"))
    if r2 is None:
        return f"{name}: its reuse link is malformed", False
    chain, missing = chain_of(origin, pool)
    if r2 not in chain:
        if missing is not None:
            return f"{name}: reused from {r2}, past {missing} - source unavailable", True
        return f"{name}: reused from {r2}, not its origin {origin} or a run reached from it", False
    if via is None and r2 != origin:
        return f"{name}: reused from {r2} beyond its origin {origin}, with no immediate parent named", False
    sm = pool.get(r2)
    if sm is None:
        return f"{name}: its source run {r2} - source unavailable", True
    if manifest_problems(sm):
        return f"{name}: its source run {r2} is malformed ({manifest_problems(sm)[0]})", False
    if graph_problems(sm):
        return f"{name}: its source run {r2}: its stored copies disagree ({graph_problems(sm)[0]})", False
    if embedded_ids(sm, r2):
        return f"{name}: its source run {r2} names another run", False
    src = next((x for x in sm.get("tasks") or [] if isinstance(x, dict) and x.get("task_id") == t2), None)
    if src is None:
        return f"{name}: reused from {r2}/{t2}, no such task", False
    sst = src.get("state") or {}
    if src.get("key") != name or sst.get("status") != "completed" or \
            core.canonical(sst.get("result")) != core.canonical(result):
        return f"{name}: reused from {r2}/{src.get('key')}, another task or another result", False
    if sst.get("reused_from"):
        return f"{name}: its supplier {r2}/{name} claims reuse itself - not the run that produced it", False
    why = execution_problems(sm).get(name)
    if why:
        return f"{name}: its source {r2}/{name} has no execution of its own ({why[0]})", False
    return None, False


def collector_problems(manifest: Dict, results: Dict) -> List[str]:
    """Every map's collector at every moment reached against its own items: exactly as many as its list holds, each
    the result of that item's last task, in order - an empty map an empty collector; and, in a run that completed,
    every task its recorded definition makes for the moments reached completed with a result."""
    from . import core
    problems: List[str] = []
    loop = _loop(manifest.get("definition") or {}) or {}
    reached = sorted({int(n.split("#", 1)[1]) for n in results if isinstance(n, str) and "#" in n and "[" not in n
                      and n.split("#", 1)[1].isdigit()})
    for t in loop.get("tasks") or []:
        over = t.get("map") if isinstance(t, dict) else None
        if not (isinstance(over, str) and over.startswith("${") and over.endswith("}")):
            continue
        members = [m for m in t.get("tasks") or [] if isinstance(m, dict) and isinstance(m.get("key"), str)]
        last = members[-1]["key"] if members else t["key"]
        for i in reached:
            if f"{over[2:-1]}#{i}" not in results or f"{t['key']}#{i}" not in results:
                continue
            items = results.get(f"{over[2:-1]}#{i}")
            n = len(items) if isinstance(items, list) else -1
            want = [results.get(f"{last}#{i}[{j}]") for j in range(max(n, 0))]
            got = results.get(f"{t['key']}#{i}")
            if not isinstance(got, list) or core.canonical(got) != core.canonical(want):
                problems.append(f"{t['key']}#{i}: the map's collector is not its {max(n, 0)} item(s) in order")
    if manifest.get("status") in ("completed", "completed_with_warnings"):
        tasks = {_key(t): t for t in manifest.get("tasks") or [] if isinstance(t, dict)}
        for name in expected_tasks(manifest, results):
            st = (tasks.get(name) or {}).get("state")
            if not isinstance(st, dict) or st.get("status") != "completed" or "result" not in st:
                problems.append(f"task {name}: expected completed with a result in a completed run")
    return problems


CHECKS = ("manifest", "gleitzeit", "capacity K", "producer", "record forms", "decisions and reuse",
          "task inventory (G-2)", "assignments (H-2)", "scripted recomputation", "collected records", "planned inputs",
          "collected status", "collectors and tasks", "start", "task records", "graph copies")


def collected_problems(m: Dict, collected: Any) -> List[str]:
    """The results and task ids a client read for this run (through Gleitzeit's API: task list, task results),
    supplied apart from the manifest, against the manifest's own: the same completed task names, each result equal
    (canonical JSON), each task id equal - one source of records, two readings agreeing."""
    from . import core
    if not isinstance(collected, dict) or not isinstance(collected.get("results"), dict) \
            or not isinstance(collected.get("ids"), dict):
        return ["the collected results and task ids are not supplied as two objects"]
    seg = segment_of(m)
    problems = []
    mine, theirs = seg["results"], collected["results"]
    for name in sorted(set(mine) | set(theirs), key=str):
        if name not in theirs:
            problems.append(f"task {name}: completed in the manifest, not in the collected results")
        elif name not in mine:
            problems.append(f"task {name}: in the collected results, not completed in the manifest")
        elif core.canonical(mine[name]) != core.canonical(theirs[name]):
            problems.append(f"task {name}: the collected result differs from the manifest's")
    ids = {n: t["task_id"] for n, t in seg["tasks"].items() if t.get("status") == "completed"}
    for name in sorted(set(ids) | set(collected["ids"]), key=str):
        if ids.get(name) != collected["ids"].get(name):
            problems.append(f"task {name}: id {collected['ids'].get(name)!r} collected, {ids.get(name)!r} in the "
                            "manifest")
    return problems


def _address(value: Any) -> str:
    """Gleitzeit's content address of a stored graph object (its gleitzeit.core.objects, fixed once): 'sha256:' and
    the SHA-256 of the value's canonical JSON - sorted keys, no whitespace, UTF-8 with non-ASCII kept, no NaN."""
    import hashlib
    import json
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


START_STEPS = ("admit", "resume")


def _start_differences(copy_: Dict, run_start: Dict) -> List[str]:
    """How a stored copy of the start step differs from the run's own definition's: the decision policy named first,
    then the other recorded inputs by name, then the rest of the step's parameters."""
    from . import core
    params, own = copy_.get("params"), run_start.get("params")
    if core.canonical(params) == core.canonical(own):
        return []
    if not isinstance(params, dict):
        return [f"its parameters are a {type(params).__name__}"]
    out = []
    got = (params.get("inputs") or {}).get("__args__") if isinstance(params.get("inputs"), dict) else None
    want = ((own or {}).get("inputs") or {}).get("__args__") if isinstance((own or {}).get("inputs"), dict) else None
    if not isinstance(got, dict):
        out.append("its recorded inputs are missing" if got is None else "its recorded inputs are not an object")
    elif isinstance(want, dict):
        if core.canonical(got.get("decision")) != core.canonical(want.get("decision")):
            out.append(f"its decision policy {str(got.get('decision', 'absent'))[:80]}, the run's definition "
                       f"{str(want.get('decision', 'absent'))[:80]}")
        other = sorted(str(k) for k in set(got) | set(want)
                       if k != "decision" and core.canonical(got.get(k)) != core.canonical(want.get(k)))
        if other:
            out.append(f"its recorded inputs differ in {other[:5]}")
    rest = sorted(str(k) for k in set(params) | set(own or {})
                  if k != "inputs" and core.canonical(params.get(k)) != core.canonical((own or {}).get(k)))
    if rest:
        out.append(f"its parameters differ in {rest[:5]}")
    return out or ["its parameters differ"]


def graph_problems(manifest: Any) -> List[str]:
    """The run's stored graph against itself and the run's definition: every stored graph object is
    filed under its content address (internal consistency of what is present - not authenticity: a store rewritten
    consistently is beyond this, see the trust notes); every commit and its definition, nodes and parent resolve; and
    the start step (admit, or resume after lineage) is stored three times - in the run's definition, in the
    definition the first commit submitted (tasks by name) and as the start's own node among that commit's nodes, the
    start task's id - and the three agree, the decision policy included. Each problem named; never raises. A run with
    no start step (not a Planspiel world, e.g. Gleitzeit's own workflows) has only the object and reference rules.
    Every record of every producer at hand carries a graph (this code's, the earlier producer's, the recovered copies
    and Gleitzeit's contract-1 archives); a manifest without one is reported, not passed."""
    if not isinstance(manifest, dict):
        return []
    g = manifest.get("graph")
    if g is None:
        return ["no run graph recorded - the submitted definition and the start's node cannot be compared"]
    if not isinstance(g, dict) or not isinstance(g.get("objects"), dict) or not isinstance(g.get("commits"), list):
        return ["its graph is not an object with stored objects and a list of commits"]
    objects, commits = g["objects"], g["commits"]
    problems: List[str] = []
    wrong = []
    for addr, value in objects.items():
        try:
            if _address(value) != addr:
                wrong.append(f"graph object {str(addr)[:24]}...: its content is not the content of its address")
        except (TypeError, ValueError) as exc:
            wrong.append(f"graph object {str(addr)[:24]}...: not canonical JSON ({type(exc).__name__})")
    problems += wrong[:5] + ([f"... and {len(wrong) - 5} more graph objects"] if len(wrong) > 5 else [])

    def resolved(ref, what):
        if not isinstance(ref, str):
            problems.append(f"{what} is a {type(ref).__name__}, not an address")
            return None
        if not isinstance(objects.get(ref), dict):
            problems.append(f"{what} {ref[:24]}... is not a stored graph object")
            return None
        return objects[ref]

    def node_list(commit, n):
        nodes = commit.get("nodes", [])
        if not isinstance(nodes, list):
            problems.append(f"commit {n}'s nodes are a {type(nodes).__name__}, not a list")
            return []
        return nodes

    for n, c in enumerate(commits):
        commit = resolved(c, f"commit {n}")
        if commit is None:
            continue
        if commit.get("definition") is not None:
            resolved(commit["definition"], f"commit {n}'s definition")
        for node in node_list(commit, n):
            resolved(node, f"commit {n}'s node")
        if commit.get("parent") is not None:
            resolved(commit["parent"], f"commit {n}'s parent")
    tasks = (manifest.get("definition") or {}).get("tasks") if isinstance(manifest.get("definition"), dict) else None
    tasks = [t for t in tasks or [] if isinstance(t, dict)]
    starts = [t for t in tasks if t.get("key") in START_STEPS]
    if not starts:
        return problems
    if len(starts) > 1:
        return problems + [f"the run's definition has {len(starts)} start steps {[t.get('key') for t in starts]}"]
    run_start = starts[0]
    key = run_start["key"]
    order = [t.get("key") for t in tasks]
    at = 0 if key == "admit" else 1
    if order[:at + 1] != (["admit"] if key == "admit" else ["lineage", "resume"]):
        problems.append(f"the run's start {key!r} is not where a world starts (its steps begin {order[:2]})")
    if not commits:
        return problems + ["no first commit - the submitted definition cannot be compared"]
    first = objects.get(commits[0]) if isinstance(commits[0], str) else None
    if not isinstance(first, dict):
        return problems                          # named above
    submitted = objects.get(first.get("definition")) if isinstance(first.get("definition"), str) else None
    if not isinstance(submitted, dict) or not isinstance(submitted.get("tasks"), list):
        problems.append("the first commit's submitted definition is not a stored definition with tasks")
    else:
        names = [t.get("name") if isinstance(t, dict) else None for t in submitted["tasks"]]
        found = [t for t in submitted["tasks"] if isinstance(t, dict) and t.get("name") == key]
        if not found:
            problems.append(f"the submitted definition has no start step {key!r} (its steps {names[:4]})")
        elif len(found) > 1:
            problems.append(f"the submitted definition has {len(found)} start steps {key!r} - ambiguous")
        else:
            if names[:at + 1] != order[:at + 1]:
                problems.append(f"the submitted definition's start {key!r} is not where the run's is "
                                f"(its steps begin {names[:2]})")
            problems += [f"the submitted definition's start {key!r}: {d}"
                         for d in _start_differences(found[0], run_start)]
    nodes = [objects.get(n) for n in (first.get("nodes") if isinstance(first.get("nodes"), list) else [])
             if isinstance(n, str)]
    found = [n for n in nodes if isinstance(n, dict) and n.get("key") == key]
    if not found:
        problems.append(f"the first commit has no start node {key!r}")
    elif len(found) > 1:
        problems.append(f"the first commit has {len(found)} start nodes {key!r} - ambiguous")
    else:
        node = found[0]
        task_id = next((t.get("task_id") for t in manifest.get("tasks") or []
                        if isinstance(t, dict) and t.get("key") == key), None)
        if task_id is not None and node.get("id") != task_id:
            problems.append(f"the start node {key!r} is task {node.get('id')!r}, the run's start is {task_id!r}")
        problems += [f"the start node {key!r}: {d}" for d in _start_differences(node, run_start)]
    return problems


def run_verdict(manifest: Optional[Dict], entry: Dict, cast, scenario, pool: Dict[str, Dict], reports: Dict[str, Dict],
                host: Optional[Dict] = None, collected: Any = None, exp=None,
                planned: Optional[Dict] = None, children: Optional[Dict] = None) -> Tuple[Dict, Optional[Dict]]:
    """One run's verdict from its supplied `manifest` (None: unavailable) and its inventory entry (run id, submitted
    K), by integrity check (CHECKS): the manifest's own run id; Gleitzeit's check (its run-level verdict as well as
    each decision's); the recorded K against the submitted one; the producer apart from the verifying host; the
    decisions' record forms and classes (directly, through source); the task inventory (G-2); the assignments
    against the submitted cast (H-2); the scripted decisions recomputed; and - when supplied - the results and task
    ids a client collected for the run against the manifest. Returns (record, segment for the chain check or None)."""
    from .identity import (ProducerRefused, compatibility, engine_identity, known_protocols, protocol_contradiction,
                           protocol_of, verify_producer)
    m = manifest
    host = host or engine_identity()
    rid = entry["run"]
    checks: Dict[str, List[str]] = {c: [] for c in CHECKS}
    rec: Dict[str, Any] = {"run": rid, "checks": checks}
    if m is None:
        rec.update(problems=[], **{"class": "unavailable"})
        return rec, None
    broken = manifest_problems(m)
    if broken:
        checks["manifest"] += [f"malformed: {p}" for p in broken]
        rec["problems"] = [f"manifest: malformed: {p}" for p in broken]
        rec["class"] = "failed"
        return rec, None
    if m.get("workflow_id") != rid:
        checks["manifest"].append(f"the manifest names run {m.get('workflow_id')}")
    checks["manifest"] += embedded_ids(m, rid)
    checks["graph copies"] += graph_problems(m)
    report = reports.setdefault(rid, _check(m))
    rec["gleitzeit"] = {"verified": report.get("verified"), "problems": report.get("problems"),
                        "counts": report.get("counts")}
    seg = segment_of(m, entry.get("K"))
    k = recorded_k(m)
    rec["K"] = {"submitted": entry.get("K"), "recorded": k}
    if not _int(k) or k < 1:
        checks["capacity K"].append(f"recorded K {k!r} unusable - cannot prove a prefix complete")
        seg["K"] = None
    elif not _int(entry.get("K")):
        checks["capacity K"].append(f"submitted K {entry.get('K')!r} unusable - cannot prove a prefix complete")
        seg["K"] = None
    elif k != entry.get("K"):
        checks["capacity K"].append(f"submitted K {entry.get('K')!r}, the run's recorded definition has {k}")
        seg["K"] = None
    producer = producer_of(seg["results"])
    rec["producer"] = producer
    # What is known for a simulation digest needs this process's own identity: read once per run, before and
    # apart from the record's producer - where it cannot be read, that is this host's fault and never the record's.
    known, host_unread = None, None
    try:
        known = known_protocols()
    except ProducerRefused as exc:
        host_unread = f"this host's own identity is not readable ({exc})"
    try:
        protocol_of(producer)                       # readable, typed - the producer's own record
        first = compatibility(producer)
        # readable, and yet impossible: another protocol than the one known for the simulation code it names
        # (identity.protocol_contradiction). A problem of the producer, not merely a run this host cannot replay.
        contradiction = protocol_contradiction(first, known) if known is not None else None
        if contradiction:
            checks["producer"].append(contradiction)
        # every later record of the run names its producer too: each is read and held to the first step's
        checks["producer"] += step_producer_problems(seg["results"], first, known)
        rec["host"] = {"differs": sorted(f for f in ("python", "platform", "commit", "simulation_digest",
                                                     "horizon_contract", "sampling_protocol")
                                         if (producer or {}).get(f) != host.get(f))}
        if host_unread:
            rec["playback"] = f"unavailable on this host: {host_unread}"
        else:
            try:                                    # playback here needs the producer's simulation (same_engine)
                verify_producer(producer, f"run {rid}", against=host)
                rec["playback"] = "available on this host"
            except ProducerRefused as exc:
                rec["playback"] = f"unavailable on this host: {exc}"
    except ProducerRefused as exc:
        checks["producer"].append(str(exc))
        rec["playback"] = "unavailable: the producer's record is not readable"
    forms, fp = decision_forms(report, seg["results"], producer)
    rec["forms"], rec["decisions"] = forms, _decision_classes(rid, report, pool, reports)
    checks["record forms"] += fp
    checks["decisions and reuse"] += [f"decision {d['task']}: {d['class']}: {d['reason']}" for d in rec["decisions"]
                                      if d["class"] in ("failed", "source unavailable")]
    through = any(d["class"] == "verified through source" for d in rec["decisions"])
    if not report.get("verified") and m.get("status") in SUCCESS and (report.get("problems") or not through):
        checks["gleitzeit"].append(f"Gleitzeit does not verify the run: {report.get('problems')}")
    checks["task inventory (G-2)"] += task_inventory(m, seg["results"])
    checks["assignments (H-2)"] += assignment_problems(seg["results"], cast)
    replayable = str(rec.get("playback", "")).startswith("available")
    unavailable: List[str] = []
    if replayable:                  # this host can run the producer's simulation: recomputation is possible
        checks["scripted recomputation"] += scripted_problems(m, seg["results"], scenario)
    else:
        unavailable.append("scripted recomputation")
    if collected is not None:
        checks["collected records"] += collected_problems(m, collected)
    if exp is not None:                             # the plan bound to the run's recorded inputs
        checks["planned inputs"] += planned_inputs(m, exp, entry, planned, replayable=replayable, children=children)
        if not replayable:
            unavailable.append("planned inputs: the admitted state computed again")
            first = _inputs(m, "admit" if entry.get("entry") == "initial" else "resume")
            if "decision" not in first and "family" not in first:     # not recorded: it could not be compared
                unavailable.append("planned inputs: the decision policy - not recorded in the run's first step")
        if replay_of(m):
            checks["task records"].append(f"the run is a replay of {replay_of(m)} - an experiment's runs are never "
                                          "replays")
    for status in entry.get("statuses") or ([entry.get("status")] if "status" in entry else []):
        why = collected_status_problem(status, m)
        if why:
            checks["collected status"].append(why)
    if (m.get("state") or {}).get("status") != m.get("status"):
        checks["collected status"].append(f"the run's state says {(m.get('state') or {}).get('status')!r}, its "
                                          f"manifest {m.get('status')!r}")
    checks["collectors and tasks"] += collector_problems(m, seg["results"])
    checks["task records"] += task_record_problems(m)
    origin, oproblem = replay_origin(m)
    if oproblem:
        checks["decisions and reuse"].append(oproblem)
    if origin or oproblem:                 # a replay: every reused task's links, scripted decisions included
        for t in m.get("tasks") or []:
            if not (isinstance(t, dict) and (t.get("state") or {}).get("reused_from")):
                continue
            why, _ = link_problem(t.get("key"), t, origin, pool)
            if why:
                checks["decisions and reuse"].append(why)
    if replayable:
        why = start_problem(m, seg["results"])
        if why:
            checks["start"].append(why)
    else:
        unavailable.append("start")
    if host_unread:
        unavailable.append(f"producer: the protocol known for its simulation code - {host_unread}")
    rec["unavailable"] = unavailable
    ev = recovery_evidence(m)
    if ev["kind"]:
        rec["recovery"] = ev
    rec["problems"] = [f"{c}: {p}" for c in CHECKS for p in checks[c]]
    if m.get("status") not in SUCCESS:
        rec["class"] = "failed run" + ("" if rec["problems"] else " (records consistent)")
    elif rec["problems"]:
        rec["class"] = "failed"
    elif unavailable:               # another producer's simulation: what needs it cannot be checked here
        rec["class"] = "unavailable on this host"
    else:
        rec["class"] = "verified through source" if through else "verified directly"
    return rec, seg


def _index(manifests: Any, problems: List[str]) -> Dict[str, Dict]:
    """The supplied manifests by run id: one listed twice with equal content is kept once and said so; with
    different content neither is used."""
    from . import core
    pool: Dict[str, Dict] = {}
    bad = set()
    for m in manifests if isinstance(manifests, list) else []:
        rid = m.get("workflow_id") if isinstance(m, dict) else None
        if not isinstance(rid, str):
            problems.append(f"a supplied manifest without its run id ({type(m).__name__})")
            continue
        if rid in pool:
            if core.canonical(pool[rid]) == core.canonical(m):
                problems.append(f"run {rid}: supplied twice (equal content)")
            else:
                problems.append(f"run {rid}: supplied twice with different content - neither used")
                bad.add(rid)
            continue
        pool[rid] = m
    if not isinstance(manifests, list):
        problems.append(f"the supplied records are a {type(manifests).__name__}, not a list of manifests")
    for rid in bad:
        pool.pop(rid, None)
    return pool


def restored_problems(w: Dict, segs: List[Dict], entries: List[Dict], start: Dict, first: Optional[Dict]) -> List[str]:
    """Every restored run of a verified chain against what it should continue: its stored resume checkpoint and its
    recorded resume state are the verified state it follows (the state after the run before it, or the original's
    state after k for a branch), its lineage names the policy it was submitted with, and its submission record's cut
    and checkpoint are that state's."""
    from . import core
    problems: List[str] = []
    by_run: Dict[str, List[Dict]] = {}
    for e in entries:
        by_run.setdefault(e["run"], []).append(e)
    state = start
    for n, (seg, e) in enumerate(zip(segs, w["chain"])):
        expected = None
        if n == 0 and first is not None:
            expected = first["state"]
        elif n > 0:
            expected = state
        if expected is not None:
            want = core.digest(expected)
            res = seg["results"]
            got_input = (_inputs_of_results(seg) or {}).get("checkpoint")
            if core.digest(got_input) != want:
                problems.append(f"run {seg['run']}: its stored resume checkpoint is not the verified state it follows")
            if core.digest((res.get("resume") or {}).get("state")) != want:
                problems.append(f"run {seg['run']}: its resume state is not the verified state it follows")
            if e.get("checkpoint") != want or e.get("k") != expected.get("decisions"):
                problems.append(f"run {seg['run']}: its submission record names cut {e.get('k')!r} and checkpoint "
                                f"{str(e.get('checkpoint'))[:20]}, the verified state is decision "
                                f"{expected.get('decisions')} {want[:20]}")
            lineage = res.get("lineage") if isinstance(res.get("lineage"), dict) else {}
            policy = e.get("cast")
            if core.canonical(lineage.get("policy")) != core.canonical(policy):
                problems.append(f"run {seg['run']}: its lineage names policy {lineage.get('policy')!r}, it was "
                                f"submitted with {policy!r}")
        own = by_run.get(seg["run"]) or []
        if own:
            state = own[-1]["state"]
    return problems


def _inputs_of_results(seg: Dict) -> Dict:
    return seg.get("resume_inputs") or {}


def _row(exp, world: Dict, cfg: Dict, agent: str, entries: List[Dict], start: Dict, runs: List[str]) -> Dict:
    """An original's row as the runner's job builders read it (Runner._record: role, moments, decided roles, steps),
    rebuilt from its verified chain - the placement of its pairs depends on its length and its deciders."""
    from . import core
    engine = exp.engine()
    return {"id": world["world"], "config": cfg, "agent": agent, "runs": runs, "ok": True, "role": exp.role,
            "moments": len(entries), "start": start,
            "steps": [{"record": e["record"], "state": e["state"]} for e in entries],
            "decided_roles": [[core.who(key, engine)["role"] for key in e["record"]["decided"]] for e in entries]}


def verify(exp, lines: List[Dict], manifests: List[Dict], sources: Optional[List[Dict]] = None,
           collected: Optional[Dict[str, Dict]] = None) -> Dict:
    """Verify an experiment's runs offline: `exp` its plan, `lines` its submission record (planspiel.experiment's
    --submissions file, parsed), `manifests` the supplied Gleitzeit manifests of its runs, `sources` further
    manifests a reuse link may lead to, `collected` ({run id: {"results", "ids"}}) what a client read for each run
    through Gleitzeit's API, checked against the manifest. Every run of the inventory: supplied (else unavailable), Gleitzeit's check
    on it (the run-level verdict - a task recorded twice fails the run whatever its decisions say), each decision's
    record form and class (directly, through source, unavailable, failed, not made), its task inventory (G-2), its
    assignments against the submitted cast (H-2), its scripted decisions recomputed, its K against the recorded
    definition; every world's chain by the one trajectory check from its start (a branch from its original's
    verified state after k), and the pairs the plan asks for placed on the verified originals. A failed run is
    accounted for (last verified state, decisions by identity, transport). Nothing is requested or changed."""
    from . import trajectory
    from .identity import engine_identity
    problems: List[str] = []
    out: Dict[str, Any] = {"verified": False, "problems": problems, "runs": {}, "worlds": {}, "failures": {},
                           "acquisition": {"supplied": 0, "unavailable": []}, "traffic": "none (offline)"}
    if not isinstance(manifests, list):
        problems.append(f"the supplied records are a {type(manifests).__name__}, not a list of manifests")
        manifests = []
    # main manifests and sources indexed together: two different copies of one run anywhere, in any order - neither
    if sources is not None and not isinstance(sources, list):
        problems.append(f"the sources are a {type(sources).__name__}, not a list of manifests")
    pool = _index(list(manifests) + list(sources if isinstance(sources, list) else []), problems)
    source_ids = {m.get("workflow_id") for m in (sources if isinstance(sources, list) else []) if isinstance(m, dict)}
    out["acquisition"]["supplied"] = len(pool)
    engine, scenario = exp.engine(), exp.scenario_arg()
    host = engine_identity()
    reports: Dict[str, Dict] = {}
    children = planned_children(exp)                     # one expected child lookup for the whole pass
    first_pass = expected_inventory(exp, lines, children=children)   # the chains; pairs placed after originals verify
    planned = _planned_originals(exp)
    listed = [e["run"] for w in first_pass["worlds"] for e in w["chain"]]
    for rid in sorted({r for r in listed if listed.count(r) > 1}):
        problems.append(f"run {rid}: listed in two places of the inventory")
    for rid in sorted(set(pool) - set(listed) - source_ids, key=str):
        problems.append(f"run {rid}: supplied, not in the inventory - surplus")
    if collected is not None:                 # readings supplied: one complete reading per run, none other
        if not isinstance(collected, dict):
            problems.append(f"the collected readings are a {type(collected).__name__}, not an object")
            collected = {}
        for rid in sorted(set(collected) - set(listed), key=str):
            problems.append(f"run {rid}: a collected reading for a run not in the inventory")

    def run_part(entry: Dict, cast) -> Optional[Dict]:
        try:
            rec, seg = run_verdict(pool.get(entry["run"]), entry, cast, scenario, pool, reports, host,
                                   None if collected is None else (collected.get(entry["run"], {}) if
                                                                   collected.get(entry["run"]) is not None else
                                                                   {"reading": None}), exp=exp,
                                   planned=(planned.get(entry["world"].split("/", 1)[0]) or {}).get("config"),
                                   children=children)
        except Exception as exc:  # noqa: BLE001 - a record no check expected: this run failed, its neighbours kept
            rec, seg = {"run": entry["run"], "class": "failed", "checks": {},
                        "problems": [f"manifest: not readable as a run: {type(exc).__name__}: {exc}"]}, None
        out["runs"][entry["run"]] = rec
        if seg is None:
            out["acquisition"]["unavailable"].append(entry["run"])
        return seg

    worlds = {w["world"]: w for w in first_pass["worlds"]}
    states: Dict[str, List[Dict]] = {}
    originals: List[Dict] = []
    for wid in sorted(worlds, key=lambda w: (worlds[w]["method"] not in STARTS, w)):
        w = worlds[wid]
        wout: Dict[str, Any] = {"method": w["method"], "runs": w["runs"], "problems": []}
        out["worlds"][wid] = wout
        def world_part():
            fam = expected_family(exp, w, children)
            segs = [run_part({**e, "world": wid, "family": fam}, e.get("cast")) for e in w["chain"]]
            if any(s is None for s in segs):
                wout["problems"].append("a run unavailable - the world is not verified")
                return
            failed = [s for s in segs if s["status"] not in SUCCESS]
            first = None
            if w["method"] in ("checkpoint_branch", "continuation_child"):
                e0 = w["chain"][0]
                base = wid.split("/", 1)[0]
                ostates = states.get(base)
                if (out["worlds"].get(base) or {}).get("playback"):
                    wout["playback"] = out["worlds"][base]["playback"]
                    wout["problems"].append(f"chain not checked - its original's playback {wout['playback']}")
                    return
                if not ostates or not _int(e0["k"]) or not 0 < e0["k"] <= len(ostates):
                    wout["problems"].append(f"its original {base} is not verified to decision {e0['k']!r}")
                    return
                first = {"kind": "branch", "branch_of": e0["parent"], "after_decision": e0["k"],
                         "state": ostates[e0["k"] - 1]}
            if failed:
                f = failed[0]
                at = segs.index(f)
                ffirst = first
                if at:                               # a continuation failed: proved from its proved predecessors
                    from .branch import verify_chain
                    try:
                        pst, pent = verify_chain([(x["run"], x["results"]) for x in segs[:at]], engine, scenario, first,
                                                 current=True)
                        last = pent[-1]["state"] if pent else pst
                        ffirst = {"kind": "continuation", "branch_of": segs[at - 1]["run"],
                                  "after_decision": last["decisions"], "state": last}
                    except Exception as exc:  # noqa: BLE001 - the world's earlier runs are not proved: named
                        wout["problems"].append(f"its runs before the failure are not proved: {exc}")
                        ffirst = None
                acc = failure_accounting(pool[f["run"]], reports.get(f["run"]) or _check(pool[f["run"]]), f, None,
                                         engine=engine if ffirst is not None or at == 0 else None, scenario=scenario,
                                         first=ffirst)
                out["failures"][f["run"]] = acc
                wout["problems"].append(f"run {f['run']}: {f['status']} - last verified boundary "
                                        f"{acc['last_verified']['kind']} (prefix {acc['prefix']})")
                return
            away = [out["runs"][s["run"]].get("playback") for s in segs
                    if not str(out["runs"][s["run"]].get("playback", "")).startswith("available")]
            if away:                       # not a mismatch: this host cannot play the producer's simulation back
                wout["playback"] = away[0]
                wout["problems"].append(f"chain not checked - playback {away[0]}")
                return
            # an intended prefix - a preview's one run, or a world stopped at the plan's max_runs - is checked as one
            # (each run to its submitted K, the world unfinished) and named; any other unfinished world fails
            intended = bool(exp.preview) or len(segs) >= exp.max_runs or w["method"] == "prefix_parent"
            verdict = trajectory.check(segs, engine, scenario, first, allow_prefix=intended)
            if not verdict["ok"]:
                wout["problems"].append(verdict["problem"])
                return
            if verdict.get("stop"):
                wout["prefix"] = verdict["stop"]
            from .branch import verify_chain
            start, entries = verify_chain([(s["run"], s["results"]) for s in segs], engine, scenario, first, current=True)
            from . import core
            wout["problems"] += replay_fields(start, entries, engine)
            wout["problems"] += restored_problems(w, segs, entries, start, first)
            wout["final_hash"] = core.digest(entries[-1]["state"] if entries else start)
            wout["steps"] = len(entries)
            if w["method"] in STARTS:
                states[wid] = [e["state"] for e in entries]
                p = planned.get(wid)
                if p is not None:
                    originals.append(_row(exp, w, p["config"], p["agent"], entries, start, w["runs"]))

        try:
            world_part()
        except Exception as exc:  # noqa: BLE001 - a record no check expected: this world fails, the others are kept
            wout["problems"].append(f"not checkable: {type(exc).__name__}: {exc}")
    unplayed = sorted(w for w, o in out["worlds"].items() if o.get("method") in STARTS and o.get("playback"))
    inv = expected_inventory(exp, lines, originals=None if unplayed else originals, children=children)
    if unplayed and (exp.interventions or exp.branching):    # the placement needs the originals played back
        inv["problems"] = [p for p in inv["problems"] if "not checked" not in p] + [
            f"pairs not checked - the originals {unplayed[:3]} could not be played back on this host"]
    out["inventory"] = {"plan_digest": inv["plan_digest"], "problems": inv["problems"], "worlds": len(inv["worlds"]),
                        "pairs_checked": inv["pairs_checked"], "trust": inv["trust"]}
    problems += inv["problems"]
    for rid, rec in out["runs"].items():
        problems += [f"run {rid}: {p}" for p in rec["problems"]]
    for wid, wout in out["worlds"].items():
        problems += [f"world {wid}: {p}" for p in wout["problems"]]
    out["verified"] = not problems
    # integrity: what was checked and what failed, by check - apart from the trust limits below, which no check here
    # can close
    out["integrity"] = {c: {"runs": sum(1 for r in out["runs"].values() if "checks" in r),
                            "failed": sum(1 for r in out["runs"].values() if (r.get("checks") or {}).get(c)),
                            "unavailable": sum(1 for r in out["runs"].values()
                                               if any(u.split(":")[0] == c for u in r.get("unavailable") or []))}
                        for c in CHECKS if c != "collected records" or collected is not None}
    out["integrity"]["chains"] = {"worlds": len(out["worlds"]),
                                  "failed": sum(1 for w in out["worlds"].values() if w["problems"])}
    out["integrity"]["inventory"] = {"failed": len(inv["problems"])}
    out["trust"] = [inv["trust"], "the records' consistency, not their authenticity: a store whose records and seals "
                    "are rewritten consistently is beyond this check (Gleitzeit's stated limit)",
                    "provider-side requests are not in the records: transport attempts are what Gleitzeit observed"]
    return out


def _read_manifests(path: str) -> List[Any]:
    import json
    import os
    if os.path.isdir(path):
        out = []
        for name in sorted(os.listdir(path)):
            if name.endswith(".json"):
                with open(os.path.join(path, name)) as f:
                    out.append(json.load(f))
        return out
    with open(path) as f:
        data = json.load(f)
    return data if isinstance(data, list) else [data]


def main(argv: Optional[List[str]] = None) -> int:
    """python -m planspiel.verify <experiment.yaml> --submissions FILE --manifests DIR|FILE: verify offline, write the
    machine-readable result (--out, else standard output); exit 0 verified, 1 not verified, 2 an input unreadable."""
    import argparse
    import json
    import sys
    from .experiment import Experiment, read_file
    parser = argparse.ArgumentParser(prog="python -m planspiel.verify", description=main.__doc__)
    parser.add_argument("experiment", help="the experiment file (the plan)")
    parser.add_argument("--submissions", required=True, help="the runner's submission record (JSON lines)")
    parser.add_argument("--manifests", required=True, help="the runs' Gleitzeit manifests: a folder of .json files "
                                                           "or one JSON file with a list")
    parser.add_argument("--sources", default=None, help="further manifests a reuse link may lead to (folder or file)")
    parser.add_argument("--collected", default=None, help="a JSON file {run id: {results, ids}} - what a client read "
                                                          "for each run through Gleitzeit's API")
    parser.add_argument("--out", default=None, help="where to write the result (JSON); standard output otherwise")
    args = parser.parse_args(argv)
    try:
        exp = Experiment.model_validate(read_file(args.experiment))
        with open(args.submissions) as f:
            lines = [json.loads(x) for x in f if x.strip()]
        manifests = _read_manifests(args.manifests)
        sources = _read_manifests(args.sources) if args.sources else None
        collected = None
        if args.collected:
            with open(args.collected) as f:
                collected = json.load(f)
    except Exception as exc:  # noqa: BLE001 - an input that cannot be read: exit 2, nothing claimed
        print(f"planspiel.verify: an input could not be read: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    out = verify(exp, lines, manifests, sources=sources, collected=collected)
    text = json.dumps(out, sort_keys=True, default=str, indent=1)
    if args.out:
        with open(args.out, "w") as f:
            f.write(text)
    else:
        print(text)
    return 0 if out["verified"] else 1


if __name__ == "__main__":
    import sys as _sys
    _sys.exit(main())
