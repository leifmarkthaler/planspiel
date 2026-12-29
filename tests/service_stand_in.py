"""A stand-in for Gleitzeit for the runner's checkpoint path: the packaged task functions (admit, due, decide,
advance; lineage and resume) run in process for scripted casts, so every record is what a real run records -
decision provenance included. Simulated: only the transport, the run's task list, its seals and the service's
answers to reads. `mutate(kind, run)` changes what the service returns for a run after it ran (a test's injected
claim - it says nothing about a real sealed store); `block` names runs whose seals do not verify."""
import asyncio
import copy
from types import SimpleNamespace

from planspiel import branch, names
from planspiel import workflow as wf
from planspiel.experiment import Experiment, Runner


def _sealed():
    return {"verified": True, "graph": {"verified": True}, "evidence": {"status": "verified"}, "versions": 1}


class ServiceRunner(Runner):
    def __init__(self, exp):
        super().__init__(exp)
        self.store, self.tasks, self.sent, self.block = {}, {}, [], set()
        self.mutate = None
        self.reads = 0

    async def _submit(self, fn, *args, keys=None, source=None):
        fn.to_dict(*args, keys=keys, planned=self.exp.planned_casts(),
                   **({"source": source} if source is not None else {}))      # the real graph is built and checked
        if fn is self.encounter:
            seed, cast, *_, cap, scenario, world = args
            first = wf.admit.fn(seed, scenario, world, snapshot=self.snapshot)
            results, kind = {"admit": first}, "initial"
        else:
            state, cast, parent, k, h, kind, _options, cap, scenario = args[:9]
            origin = branch.lineage.fn(parent, k, h, cast, kind, source)
            first = branch.resume.fn(state, origin, scenario)
            results = {"lineage": origin, "resume": first}
        wid = f"w{len(self.sent) + 1:02d}"
        self.sent.append((wid, kind, first["state"]["decisions"]))
        previous = first
        for i in range(1, cap + 1):
            values = []
            roles = sorted(cast.items()) if isinstance(cast, dict) else [(None, cast)]
            for role, agent in roles:
                cast_map = role is not None             # the task names the graph builds (planspiel.names)
                items = wf.due.fn(previous, role, agent)
                results[f"{names.due(role, True) if cast_map else 'due'}#{i}"] = items
                for j, item in enumerate(items):
                    value = wf.decide.fn(item, scenario)
                    results[f"{names.scripted_map(role, True) if cast_map else 'decide'}#{i}[{j}]"] = value
                    values.append(value)
            previous = wf.advance.fn(previous, values)
            results[f"advance#{i}"] = previous
            if previous["done"]:
                break
        run = SimpleNamespace(workflow_id=wid, results=results,
                              status="completed" if previous["done"] else "completed_with_warnings",
                              tasks={n: {"task_id": f"{wid}-{n}", "status": "completed"} for n in results})
        run.ok = True
        if self.mutate:
            self.mutate(kind, run)
        self.store[wid] = copy.deepcopy(run.results)
        self.tasks[wid] = copy.deepcopy(run.tasks)
        return run, 0.01

    async def _sources(self, run_ids):
        self.reads += 1
        return [(rid, copy.deepcopy(self.store[rid])) for rid in run_ids]

    async def _run_tasks(self, run_ids):
        return {rid: copy.deepcopy(self.tasks.get(rid) or {}) for rid in run_ids}

    async def _seals(self, run_ids):
        return {rid: (_sealed() if rid not in self.block else {"verified": False}) for rid in run_ids}


def experiment(**spec) -> Experiment:
    return Experiment.model_validate({"name": "t", **spec})


def causal(cap=1, action=None, **change):
    spec = dict(scenario="causal_reference", agents=["treat_none"], seeds=[0], max_runs=16, max_moments=cap,
                worlds={"patients": [4]},
                interventions={"of_agents": ["treat_none"], "depths": [0.5],
                               "actions": [action if action is not None else {"treat": True}], "decider": "first"})
    spec.update(change)
    return experiment(**spec)


def triage(cap=8, **change):
    spec = dict(scenario="triage_desk", agents=["all_urgent"], role="triage", cast={"doctor": "by_exam"},
                seeds=[0], worlds={"patients": [3], "spacing_min": [10]}, max_runs=16, max_moments=cap)
    spec.update(change)
    return experiment(**spec)


def original(exp, agent=None):
    r = ServiceRunner(exp)
    (cfg,) = exp.world_configs()
    o = asyncio.run(r.world(cfg, agent or exp.agents[0]))
    assert o["ok"], o["incomplete"]
    return r, o
