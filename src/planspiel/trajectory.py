"""
One trajectory completeness check (0.5.5) - called by workflow.run_world and by the experiment runner alike, so
both clients give the same verdict on the same records.

    check(segments, engine, scenario, first=None, allow_prefix=False) -> {"ok", "problem", "stop", "decisions"}

`segments`: a world's runs in order, each {"run", "status", "results", "tasks", "state"} - the run's id, Gleitzeit's
status, its task results by name, its task list (name -> {"status", ...}) and, where the client has it, Gleitzeit's
result of the run (the loop's final value; None: not given). Checked:

- every run's status is a success: completed, completed_with_warnings (the loop reached its limit) or
  completed_with_skips - the last accepted only when the evidence below is complete;
- the chain (branch.verify_chain): a consistent checkpoint - each continuation's lineage and start the end of the
  run before - and an unbroken chain of records, each starting where the one before ended, with its decision results
  and its transition again from its start and recorded decisions;
- every due key decided: each record decides exactly the keys pending in the state it started from;
- progress: a continuation (any run after the first, wherever it stands) takes an unfinished world on by at least one
  decision;
- every step listed in a run's task list has its result, and Gleitzeit's result of the run (where given) is the
  final step's - a loop that ended without its final advance fails;
- the world ended - or, with `allow_prefix`, an intended prefix stop (a run limit reached, a preview).
`first`: for a world that starts restored (a checkpoint branch), the lineage its first run carries (verify_chain).
"""
import re
from typing import Dict, List, Optional

from planspiel import core

SUCCESS = ("completed", "completed_with_warnings", "completed_with_skips")


def _verdict(ok: bool, problem: Optional[str], stop: Optional[str], decisions: int) -> Dict:
    return {"ok": ok, "problem": problem, "stop": stop, "decisions": decisions}


def _last_step(results: Dict) -> Optional[str]:
    numbers = [int(n.split("#")[1]) for n in results if re.match(r"^advance#\d+$", n)]
    return f"advance#{max(numbers)}" if numbers else None


EVIDENCE = re.compile(r"^(advance#\d+|due(-.+)?#\d+|.+#\d+\[\d+\])$")


def _beyond(s: Dict, last: Optional[str]) -> Optional[str]:
    """A due list, decision instance, bound result or step of an iteration after the run's last step, in its results or
    its task list - a moment attempted beyond what the run records (its final step is missing), or None."""
    from planspiel import names
    n = int(last.split("#")[1]) if last else 0
    tasks = s.get("tasks") or {}
    done = [n for n in (s.get("results") or {})] + [n for n, t in tasks.items() if (t or {}).get("status") == "completed"]
    for name in done:                                    # completed work only: a skipped task attempted nothing
        m = re.match(r"^(advance|due(-.+)?)#(\d+)$", name)
        k = int(m.group(3)) if m else None
        if k is None:
            m = re.match(r"^(.+)#(\d+)\[\d+\]$", name)
            family = names._token_family(m.group(1)) if m else None
            if m and (names.decision_instance(name) or (family and family[0] in
                                                        ("agent", "prompt", "form", "bind", "scripted", "model"))):
                k = int(m.group(2))
        if k is not None and k > n:
            return name
    return None


def _evidence(s: Dict) -> Optional[str]:
    """Why a run's evidence is incomplete, or None: with a task list, every step, due list, decision instance and
    bound result - the world's evidence - has a completed task and a result; a skipped one is missing evidence."""
    from planspiel import names
    tasks, results = s.get("tasks") or {}, s.get("results") or {}
    if not tasks:
        return None
    for name, t in tasks.items():
        if EVIDENCE.match(name) and (names.decision_instance(name) or not re.search(r"\[\d+\]$", name)
                                     or re.match(r"^bind-", name)):
            if (t or {}).get("status") != "completed":
                return f"its task {name} is {(t or {}).get('status')!r} - the world's evidence is incomplete"
            if name not in results:
                return f"no result for its task {name}"
    for name in results:
        evidence = re.match(r"^(advance#\d+|due(-.+)?#\d+)$", name) or (
            re.search(r"#\d+\[\d+\]$", name) and (names.decision_instance(name) or name.startswith("bind-")))
        if evidence and (tasks.get(name) or {}).get("status") != "completed":
            return f"{name} has a result but no completed task in the run's task list"
    return None


def _bound(s: Dict, own: List[Dict]) -> Optional[str]:
    """Why a run's model decisions are not bound to their own tasks, or None: each model decision of the run's
    records, bound by provenance.binding_problems to the exact decision task its id names in this run's task list (the
    ids the client collected) - a mismatch, or missing evidence other than an answer without text, stops the world.
    Equal prompts and answers are told apart here by their task ids."""
    from planspiel import provenance
    tasks = s.get("tasks") or {}
    records = [e["record"] for e in own if any((p or {}).get("kind") == "model"
                                              for p in (e["record"].get("agents") or {}).values())]
    if not records:
        return None
    ids = {n: (t or {}).get("task_id") for n, t in tasks.items() if (t or {}).get("task_id")}
    for (actor, moment), verdict in provenance.binding_problems({s["run"]: (s["results"], ids)}, records).items():
        if verdict.startswith("mismatch") or (verdict.startswith("unavailable") and "no answer text" not in verdict):
            return f"decision {actor} at {moment}: {verdict}"
    return None


def check(segments: List[Dict], engine, scenario, first: Optional[Dict] = None, allow_prefix: bool = False) -> Dict:
    from planspiel.branch import BranchWithheld, verify_chain
    if not segments:
        return _verdict(False, "trajectory: no run", None, 0)
    for s in segments:
        if s.get("status") not in SUCCESS:
            return _verdict(False, f"trajectory: run {s['run']}: {s.get('status')}", None, 0)
    for s in segments:
        problem = _evidence(s)
        if problem:
            return _verdict(False, f"trajectory: run {s['run']}: {problem}", None, 0)
    try:
        start, entries = verify_chain([(s["run"], s["results"]) for s in segments], engine, scenario, first,
                                      current=True)        # a current run: its evidence complete, never "historical"
    except BranchWithheld as exc:
        return _verdict(False, f"trajectory: {exc}", None, 0)
    state = start
    by_run: Dict[str, List[Dict]] = {}
    for e in entries:
        if sorted(e["record"].get("decided") or []) != sorted(state["pending"]):
            return _verdict(False, f"trajectory: run {e['run']}, decision {e['record'].get('decision')}: decided "
                                   f"{sorted(e['record'].get('decided') or [])}, due were {sorted(state['pending'])}",
                            None, len(entries))
        state = e["state"]
        by_run.setdefault(e["run"], []).append(e)
    at = start
    for i, s in enumerate(segments):
        own = by_run.get(s["run"], [])
        end = own[-1]["state"] if own else ((s["results"].get("resume") or s["results"].get("admit") or {})
                                            .get("state") or at)
        if not own and not at.get("done"):           # any run of an unfinished world - the first, the only one too
            return _verdict(False, f"trajectory: run {s['run']} took the world on by no decision (from decision "
                                   f"{at['decisions']})", None, len(entries))
        if s.get("state") is not None and core.digest(s["state"]) != core.digest(end):
            return _verdict(False, f"trajectory: run {s['run']}: Gleitzeit's result of the run is not its final "
                                   "step's state - a step is missing", None, len(entries))
        last = _last_step(s["results"])
        beyond = _beyond(s, last)
        if beyond:
            return _verdict(False, f"trajectory: run {s['run']}: evidence of a moment beyond its last step ({beyond}) - "
                                   "a step is missing", None, len(entries))
        if "course" in s["results"] and (last is None or core.canonical(s["results"]["course"])
                                         != core.canonical(s["results"][last])):
            return _verdict(False, f"trajectory: run {s['run']}: its loop's result (course) is not its final step's",
                            None, len(entries))
        k = s.get("K")
        steps = len([n for n in s["results"] if re.match(r"^advance#\d+$", n)])
        if isinstance(k, int) and not isinstance(k, bool) and not end.get("done") and steps != k:
            return _verdict(False, f"trajectory: run {s['run']}: {steps} step(s) of its submitted capacity K = {k}, "
                                   "and the world did not end - a moment is missing", None, len(entries))
        problem = _bound(s, own)
        if problem:
            return _verdict(False, f"trajectory: run {s['run']}: {problem}", None, len(entries))
        at = end
    if not state.get("done"):
        if allow_prefix:
            return _verdict(True, None, "prefix", len(entries))
        return _verdict(False, f"trajectory: the world did not end ({len(entries)} decisions)", None, len(entries))
    return _verdict(True, None, "done", len(entries))
