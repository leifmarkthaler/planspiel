"""A world run offline through the workflow's own task functions, as Gleitzeit would record it (tests only): per
Gleitzeit run its task results by name and the task ids by name - admit or lineage and resume, each moment's due
tasks and items, each model decision (assembled by Gleitzeit's own decision record, contract 2) under the decision
task's real name, the bindings and the steps. A world split into several runs continues from its last state."""
import hashlib

from gleitzeit.core import decision_record

from planspiel import branch, core, identity, names, workflow
from planspiel.scenarios import deciding, load

EXP = identity.compatibility()
PROVIDERS = {"ollama": lambda m: {"provider": "ollama", "endpoint": None, "model": m, "identity": f"ollama:{m}"},
             "openai": lambda m: {"provider": "openai", "endpoint": m.split("/")[0], "model": m.split("/", 1)[1],
                                  "identity": f"openai:{m}"}}


def target(selector):
    provider, rest = selector.split(":", 1)
    return PROVIDERS[provider](rest)


def decide_model(run, task, item, scenario, selector, answer, rejected=False, metadata=True, no_text=None):
    prompt = workflow.prompt.fn(item, scenario, expected=EXP)
    t = target(selector)
    if no_text:
        # what each handler stores as the response when the delivered content is no text: the local (Ollama) handler
        # None; the hosted (OpenAI-compatible) one the display of "" (handlers/openai_compatible.py)
        from gleitzeit.core.decision_answer import display
        answer = display("")[0] if t["provider"] == "openai" else None
    return decision_record.assemble_v2(
        run, task, {"target": t, "options": {}, "schema": workflow.form.fn(item, scenario, expected=EXP)},
        {"response": answer, "completion": {"reported_model": (t["model"] + "-reported") if metadata else None,
                                            "response_id": None if t["provider"] == "ollama" or not metadata
                                            else f"r-{task}", "transformations": []},
         "visible": ({"state": no_text, "sha256": None, "chars": None} if no_text else
                     {"state": "present" if answer else "empty", "sha256": hashlib.sha256(answer.encode()).hexdigest(),
                      "chars": len(answer)})},
        ({"accepted": True, "value": __import__("json").loads(answer), "readings": {"strict-v1": "ok"}, "agree": True}
         if not rejected and not no_text else {"accepted": False, "value": None, "stage": "syntax", "reason": "not JSON",
                               "readings": {"strict-v1": "rejected"}, "agree": True}),
        {"valid": True}, prompt, "strict-v1")


def simulate(scenario, cast, answers, seed=1, world=None, moments_per_run=90, max_runs=10, rejected=(),
             metadata=True, no_text=None):
    """[(run_id, results, ids)] and the records, for a cast {role: selector} (every role a model). `rejected`:
    roles whose answers Gleitzeit rejects; `metadata` False: replies without a reported model or response id;
    `no_text`: {role: state} - replies without an answer text (Gleitzeit's null, missing or not_text), rejected."""
    engine = load(scenario)
    roles = deciding(engine)
    shared = len(roles) == 1                     # one role: the 0.5.4 graph's single map ("due")
    runs, records = [], []
    start = workflow.admit.fn(seed, scenario, world or {}, None, None, expected=EXP)
    previous, first = start, ("admit", start)
    for r in range(max_runs):
        run = f"run-{r + 1}"
        results, ids = {first[0]: first[1]}, {first[0]: f"{run}-{first[0]}"}
        if first[0] == "resume":
            results["lineage"] = {}
        k = 0
        while not previous["state"]["done"] and k < moments_per_run:
            k += 1
            parts = []
            for role in roles:
                due_name = f"{names.due(role, not shared)}#{k}"
                items = workflow.due.fn(previous, role, cast[role], None, expected=EXP)
                results[due_name], ids[due_name] = items, f"{run}-{due_name}"
                bound = []
                for i, item in enumerate(items):
                    name = f"{names.decision(role)}#{k}[{i}]"
                    task = f"{run}-{name}"
                    results[name] = decide_model(run, task, item, scenario, cast[role],
                                                 None if (no_text or {}).get(role) else answers[role],
                                                 role in rejected, metadata, (no_text or {}).get(role))
                    ids[name] = task
                    bound.append(workflow.bind.fn(item, results[name], None, expected=EXP))
                parts.append(bound)
            previous = workflow.advance.fn(previous, parts, expected=EXP)
            results[f"advance#{k}"], ids[f"advance#{k}"] = previous, f"{run}-advance#{k}"
            if previous["record"] is not None:
                records.append(previous["record"])
        runs.append((run, results, ids))
        if previous["state"]["done"]:
            break
        cp = previous["state"]
        origin = branch.lineage.fn(run, cp["decisions"], core.digest(cp), "x", expected=EXP)
        first = ("resume", branch.resume.fn(cp, origin, scenario, None, expected=EXP))
        previous = first[1]
    return runs, records


def as_sources(runs):
    return {run: (results, ids) for run, results, ids in runs}
