"""Execution from Studio: snapshot -> approval -> start, everything through Gleitzeit.

Studio runs no model and no world itself. It freezes what is to run, shows what that will cost, and
on an explicit approval starts Planspiel's experiment runner as a separate process - which submits
every world to Gleitzeit at the configured address (GLEITZEIT_API_URL, passed explicitly so that the address
never depends on a default - F12).

- A **snapshot** is a saved draft's model and experiment, frozen with the identities of the code that
  will run them; its hash (core.digest of the whole) names it. Snapshots are immutable: the same content
  is the same snapshot (a duplicate freeze finds the existing one), and a snapshot whose stored content
  no longer has its hash is refused.
- An **approval** names exactly one snapshot by hash, the kind (run or preview) and the plan it was
  shown; it is created by its own POST and used up atomically by the start (a rename - a reload or a
  double click finds it gone). A changed draft is a new snapshot and needs a new approval.
- A **preview** is a real Gleitzeit run of a bounded reduction of the snapshot's experiment (its first
  PREVIEW_SEEDS seeds, at most PREVIEW_MAX_MOMENTS moments, no branching or interventions), approved
  like a run; its supervisor stops it after PREVIEW_TIMEOUT_S and confirms what happened to its runs (F6).
- The run carries the snapshot's hash into Gleitzeit (an input of every world's first run) and into its
  results (experiment.yaml, checks.json).
- Gleitzeit's token never enters a snapshot, an approval, a run record, the runner's arguments or its
  environment beyond what Studio itself was started with: the runner's Gleitzeit client authenticates
  as the CLI does.
"""
import copy
import os
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Tuple

import yaml

from planspiel import core

from planspiel.experiment import PREVIEW_MAX_MOMENTS, PREVIEW_SEEDS  # the runner enforces them (F1)

SNAPSHOT_SCHEMA = 1
PREVIEW_TIMEOUT_S = 600
NOT_FROM_THE_EXPERIMENT = ("scenario",)        # Studio sets these: the scenario is the draft's model

TEMPLATE = """# The experiment for this model - Studio sets its scenario (the draft's model).
name: {name}
seeds: {{start: 0, stop: 10}}
agents: [{agents}]
max_moments: 30
"""


def template(spec: Dict) -> str:
    agents = ", ".join(sorted(spec.get("policies") or {}))
    return TEMPLATE.format(name=spec["name"].replace("_", "-"), agents=agents)


def gleitzeit_address() -> str:
    from planspiel import branch
    return os.environ.get("GLEITZEIT_API_URL") or branch.API


def _with_model(raw: Dict, spec: Dict, folder: str):
    """The experiment validated against the model, the model as a file in `folder` (static: the model
    is compiled in memory and checked - no world is created)."""
    import json
    from planspiel.experiment import Experiment
    path = os.path.join(folder, "model.json")
    with open(path, "w") as f:
        json.dump(spec, f)
    return Experiment.model_validate({**raw, "scenario": "model:" + path})


def check_experiment(text: str, spec: Optional[Dict]) -> Tuple[Optional[Dict], List[str]]:
    """The experiment text as a mapping, validated against the draft's model - or why not."""
    if spec is None:
        return None, ["the draft's source does not read as a model - save a valid model first"]
    from planspiel.settings import read_yaml
    try:
        raw = read_yaml(text or "")               # the experiment files' reader: settings written twice refused
    except yaml.YAMLError as exc:
        return None, [f"not YAML: {exc}"]
    except ValueError as exc:
        return None, [str(exc)]
    if not isinstance(raw, dict):
        return None, ["the experiment is a mapping (name: ..., seeds: ..., agents: [...])"]
    set_here = [k for k in NOT_FROM_THE_EXPERIMENT if k in raw]
    if set_here:
        return None, [f"{', '.join(set_here)}: set by Studio (the draft's model) - leave it out"]
    try:
        with tempfile.TemporaryDirectory() as folder:
            exp = _with_model(raw, spec, folder)
    except Exception as exc:                          # noqa: BLE001 - pydantic and the model's own errors
        return None, [str(exc).replace("\n", " ")[:2000]]
    return {**raw, **exp.decision_policy()}, []       # the decision policy resolved: snapshots and plans carry it


def freeze(spec: Dict, experiment: Dict, draft: Dict) -> Dict:
    """The snapshot's content: model, experiment, and the identities of the code that will run them."""
    from planspiel.identity import frozen_identity
    return {"schema": SNAPSHOT_SCHEMA, "model": spec, "model_digest": core.digest(spec),
            "experiment": experiment,
            "draft": {"id": draft["id"], "revision": draft["revision"], "title": draft["title"]},
            "planspiel": frozen_identity()}


def identity_problems(snapshot: Dict) -> List[str]:
    """Why this installation may not run the snapshot (F3): its frozen identity is not the running code's,
    or the running compiler reads its model as another one. [] when it may. Checked before an approval, at
    Start, and - by the runner itself (--frozen-identity) - before anything is submitted."""
    from planspiel.identity import frozen_differences
    from planspiel.model import Model, ModelError
    problems = frozen_differences(snapshot.get("planspiel") or {})
    try:
        if core.digest(Model.from_spec(copy.deepcopy(snapshot["model"])).spec()) != snapshot["model_digest"]:
            problems.append("model: this installation's compiler reads the snapshot's model as another model")
    except (ModelError, KeyError, TypeError, ValueError) as exc:
        problems.append(f"model: this installation cannot read the snapshot's model ({exc})")
    return problems


def frozen_for_the_runner(snapshot: Dict) -> Dict:
    """What the runner checks before it submits anything: the frozen identity and the model's digest."""
    return {**(snapshot.get("planspiel") or {}), "model_digest": snapshot["model_digest"]}


def bounded(experiment: Dict) -> Dict:
    """A preview's experiment: the snapshot's, reduced - its first seeds, fewer moments, no branching."""
    from planspiel.experiment import SeedRange
    out = copy.deepcopy(experiment)
    seeds = out.get("seeds")
    if isinstance(seeds, dict):
        r = SeedRange.model_validate(seeds)
        seeds = list(range(r.start, r.stop))
    out["seeds"] = list(seeds)[:PREVIEW_SEEDS]
    out["max_moments"] = min(int(out.get("max_moments", 90)), PREVIEW_MAX_MOMENTS)
    out["max_runs"] = 1                          # exactly one Gleitzeit run per world - whatever was given (F1)
    out["preview"] = True                        # the runner enforces the preview's limits and truncates
    out.pop("branching", None)
    out.pop("interventions", None)
    out["concurrency"] = min(int(out.get("concurrency", 8)), 4)
    out["name"] = f"{out['name']}-preview"
    return out


def gleitzeit_client_version() -> Optional[str]:
    try:
        import gleitzeit
        return getattr(gleitzeit, "__version__", None)
    except Exception:                                 # noqa: BLE001 - shown as unknown
        return None


def plan(snapshot: Dict, kind: str) -> Dict:
    """What an approval approves: the experiment that will run and an upper bound of what it may do
    (experiment.execution_bound - F2): Gleitzeit runs (continuations, branches, interventions included),
    logical decisions, model decisions and - conditional on Gleitzeit's default retry policy - model-call attempts;
    provider requests are "unknown" with the reason unless there is no model at all."""
    from planspiel.experiment import declared_names, deterministic, execution_bound
    raw = bounded(snapshot["experiment"]) if kind == "preview" else snapshot["experiment"]
    with tempfile.TemporaryDirectory() as folder:
        exp = _with_model(raw, snapshot["model"], folder)
        configs = exp.world_configs()
        agents = exp.agents_or_none()
        worlds = len(configs) * len(agents)
        model_agents = [a for a in agents if not deterministic(exp.cast_of(a), declared_names(exp))]
        if exp.continuations is not None:      # a family: the parent is scripted; the children's model assignments
            model_agents = list(dict.fromkeys(
                (j["cast"] if isinstance(j["cast"], str) else ", ".join(f"{r}={a}" for r, a in sorted(j["cast"].items())))
                for j in exp.child_jobs() if not deterministic(j["cast"], declared_names(exp))))
        bound = execution_bound(exp)
        default_subjects = int(snapshot["model"].get("subjects", 1))
        subjects = sorted({int(c.get("patients", default_subjects)) for c in configs})
        combos = [dict(zip(exp.parameters, v)) for v in __import__("itertools").product(*exp.parameters.values())] \
            if exp.parameters else []
        jobs = bound["jobs"]
        fam = exp.continuations
        notices = exp.notices()                 # what the file's reader should know before it runs (not errors)
        return {"kind": kind, "experiment": raw, "worlds": worlds,
                **({"notices": notices} if notices else {}),
                "branch_jobs": jobs.get("branch_checkpoints", 0) + jobs.get("branch_reruns", 0),
                "branch_method": bound.get("branch_method"),
                "intervention_jobs": jobs.get("intervention_checkpoints", 0) + jobs.get("intervention_reruns", 0),
                # a continuation family: its parents and every child occurrence the approval covers
                **({"family": {"parents": jobs["prefix_parents"], "children": jobs["continuation_children"],
                               "prefix": {"agent": fam.prefix.agent, "decisions": fam.prefix.decisions}}}
                   if fam is not None else {}),
                "agents": agents, "seeds": exp.seed_list(), "subjects_per_world": subjects,
                "parameter_combinations": combos, "max_runs": exp.max_runs, "max_moments": exp.max_moments,
                "runs_at_most": bound["submitted_workflows_at_most"],
                "decisions_at_most": bound["logical_decisions_at_most"],
                "model_agents": model_agents,
                "model_decisions_at_most": bound["model_decisions_at_most"],
                "model_attempts_at_most": bound["model_attempts_at_most"],
                "attempts_assumption": bound["attempts_assumption"],
                "provider_requests_at_most": bound["provider_requests_at_most"],
                "provider_requests_reason": bound["provider_requests_reason"],
                "metadata_requests": bound["metadata_requests"],
                "bound": bound,
                "timeout_s": PREVIEW_TIMEOUT_S if kind == "preview" else None,
                "gleitzeit": gleitzeit_address(), "gleitzeit_client": gleitzeit_client_version()}


def command(experiment_file: str, out: str, snapshot_hash: str, frozen_file: Optional[str] = None,
            submissions_file: Optional[str] = None) -> List[str]:
    """The runner's command line - the snapshot's hash, the frozen identity's file and the submission record,
    never the token."""
    return [sys.executable, "-m", "planspiel.experiment", experiment_file, "--out", out,
            *(["--frozen-identity", frozen_file] if frozen_file else []),
            *(["--submissions", submissions_file] if submissions_file else []), "--snapshot", snapshot_hash]


def environment() -> Dict[str, str]:
    """The runner's environment: Studio's own, with the Gleitzeit address explicit (F12)."""
    return {**os.environ, "GLEITZEIT_API_URL": gleitzeit_address()}


def launch_supervisor(folder: str) -> int:
    """Start the execution's supervisor (studio/supervise.py) in its own session - it outlives Studio, starts
    the runner, keeps the status and enforces the time limit itself (F7). Studio's environment with the
    Gleitzeit address explicit (F12); the token is never written. Returns the supervisor's pid."""
    log = open(os.path.join(folder, "supervisor.log"), "ab")
    try:
        proc = subprocess.Popen([sys.executable, "-m", "planspiel.studio.supervise", folder], env=environment(),
                                stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    finally:
        log.close()
    return proc.pid
