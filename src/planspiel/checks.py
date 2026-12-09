#!/usr/bin/env python3
"""
Check a scenario against the kernel's rules - before it runs in Gleitzeit.

    python -m planspiel.checks cauda_equina --seeds 20
    python -m planspiel.checks mylab.scenarios.sepsis --world '{"patients": 2, "spacing_min": 0}'

Kernel only (no Gleitzeit): the scripted policies drive the worlds here, as a
test - experiments run in Gleitzeit (workflow.py, experiment.py). Checks:

  interface      the functions and SCENARIO (with a version) are there
  plain JSON     every state survives canonical JSON unchanged (no tuples, sets, objects)
  determinism    the same seed and policy twice: the same records, the same final state
  playback       the recorded actions alone reproduce every step (core.playback)
  ends           every world ends (done) within the decision budget
  no leak        no observation contains a hidden key (HIDDEN_KEYS) or "hidden"
  invalid        unparseable / unknown / malformed actions are recorded as invalid, not raised
  branching      from a checkpoint, the same policy ends in the original's final state
  information    no observed field reveals hidden truth unless the scenario declares it
                 (REVEALING) - see below

`observe` must not change the state - core.step checks that on every step.

The information check. "no leak" finds hidden *keys* in an observation; this
one looks for hidden *information*. Every observation is paired with the
hidden values of its patient at that moment, over all seeds, worlds and
policies. Then, per hidden value:

  categorical (bool, str, an int with few values): a field that is present
      only under one hidden value proves it by being there (e.g. a symptom
      list that is empty otherwise); an observed value that never
      occurs under another hidden value proves this one - a number outside the
      other values' range, a category the others never show. Reported when it
      proves the truth for >= 10 % of a class's observations (REVEALS), with at
      least 30 observations per class (MIN_SAMPLES).
  continuous: an observed field that equals the hidden value (a copy under
      another name) or follows it perfectly monotonically.

Some revelations are intended - a positive scan, a reported red-flag symptom,
a treatment the agent itself ordered. A scenario declares them:

    REVEALING = {"ces": {"results[mri].report": "the MRI shows the compression"},
                 "on_antibiotics": {"*": "the agent ordered them - known to it"}}

(field paths: dict keys joined by ".", a list of dicts with a "what" as
[what], any other list as [*]; "*" for every field). Declared revelations are
listed with their reason; an undeclared one fails. So a reviewer sees every
one of them. Passing is no proof that the observations keep the diagnosis
uncertain: it finds single fields with disjoint ranges and copies, not
information spread over several fields, nor effects too rare for the samples.
Not analysed: time fields (time_h, *.at, *_at) - when things happen is
the world's structure - and combinations of fields (one field at a time);
leakage.py measures those, with classifiers over all fields.
"""
import argparse
import json
import sys
from typing import Dict, Iterable, List, Optional

from . import core
from .scenarios import REQUIRED, deciding, hidden as hidden_of, load, policies as policies_of

BAD_ACTIONS = [None, {"action": None}, {"action": "teleport"}, {"action": "wait", "hours": 99}, "not a dict"]


def _keys(value) -> Iterable[str]:
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from _keys(v)


def _drive(engine, start: Dict, policy, budget: int, pairs: Optional[List] = None):
    """Like core.run, but keeps the observations and every state - and, into
    `pairs`, (the patient's hidden values, its observation) at every observation."""
    state, obs, steps = start, engine.observations(start), []
    seen = [obs]

    def pair(s, observed):
        if pairs is not None:
            for key, o in observed.items():
                pairs.append((hidden_of(engine, s, key), o, core.who(key, engine)["role"]))
    pair(state, obs)
    for _ in range(budget):
        if state["done"]:
            break
        state, obs, record = core.step(state, {k: core.policy_for(policy, k, engine)(o) for k, o in obs.items()},
                                       engine)
        steps.append((record, state))
        seen.append(obs)
        pair(state, obs)
    return state, steps, seen


# ---------------------------------------------------------------- the information check

MIN_SAMPLES = 30          # observations per class before a field is judged
REVEALS = 0.10            # share of a class's observations a field must prove to be reported
                          # (below it: edge effects of finite samples - a value just outside
                          # the other class's sampled range)
SKIP_FIELDS = {"patient"}
TIME_FIELDS = {"time_h", "at"}       # when something happened: structure, not hidden information


def _skipped(field: str) -> bool:
    last = field.rsplit(".", 1)[-1]
    return field in SKIP_FIELDS or last in TIME_FIELDS or last.endswith("_at")


def _leaves(value, path=""):
    """(field path, value) for every scalar in an observation."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _leaves(v, f"{path}.{k}" if path else str(k))
    elif isinstance(value, list):
        for v in value:
            seg = f"[{v['what']}]" if isinstance(v, dict) and isinstance(v.get("what"), str) else "[*]"
            yield from _leaves(v, path + seg)
    elif value is not None:
        yield path, value


def _numeric(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _categorical(values) -> bool:
    if all(isinstance(v, (bool, str)) for v in values):
        return True
    return all(isinstance(v, int) for v in values) and len(set(values)) <= 6


def _ranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2
        i = j + 1
    return r


def _spearman(a, b) -> float:
    ra, rb = _ranks(a), _ranks(b)
    n = len(a)
    ma, mb = sum(ra) / n, sum(rb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra) ** 0.5
    vb = sum((y - mb) ** 2 for y in rb) ** 0.5
    return cov / (va * vb) if va and vb else 0.0


def information(pairs: List, revealing: Optional[Dict] = None, unjudged: Optional[List] = None) -> List[Dict]:
    """What observed fields reveal about the hidden values (see the module's
    docstring): [{hidden, field, kind, class, share, n, declared}]. Hidden
    values seen too rarely to judge go into `unjudged` as (key, class, n) -
    no finding about them is no evidence of no leak: run more seeds or worlds."""
    revealing = revealing or {}

    def declared(key, field):
        d = revealing.get(key, {})
        return d.get(field) or d.get("*")
    findings = []
    pairs = [p[:2] for p in pairs]                 # (hidden, observation[, role]) - one role's pairs
    keys = sorted({k for h, _ in pairs for k in h})
    for key in keys:
        rows = [(h[key], [(f, v) for f, v in _leaves(o) if not _skipped(f)]) for h, o in pairs if key in h]
        values = [hv for hv, _ in rows]
        fields = sorted({f for _, leaves in rows for f, _ in leaves})
        if _categorical(values):
            classes = sorted(set(values), key=lambda v: (type(v).__name__, v))
            if unjudged is not None:
                unjudged += [(key, c, values.count(c)) for c in classes if values.count(c) < MIN_SAMPLES]
            for field in fields:
                per = {c: [] for c in classes}            # per class: the field's values, per observation
                for hv, leaves in rows:
                    got = [v for f, v in leaves if f == field]
                    if got:
                        per[hv].append(got)
                for c in classes:
                    others = [v for d in classes if d != c for vs in per[d] for v in vs]
                    rest = sum(values.count(d) for d in classes if d != c)
                    if (len(per[c]) >= MIN_SAMPLES and rest >= MIN_SAMPLES
                            and not any(per[d] for d in classes if d != c)):
                        # the field is there only under this value: its presence proves it
                        share = len(per[c]) / values.count(c)
                        if share >= REVEALS:
                            findings.append({"hidden": key, "field": field, "kind": "present", "class": c,
                                             "share": round(share, 3), "n": values.count(c),
                                             "declared": declared(key, field)})
                        continue
                    if len(per[c]) < MIN_SAMPLES or sum(len(per[d]) for d in classes if d != c) < MIN_SAMPLES:
                        continue
                    nums = [v for v in others if _numeric(v)]
                    lo, hi = (min(nums), max(nums)) if nums else (None, None)
                    cats = {v for v in others if not _numeric(v)}

                    def proves(v):
                        if _numeric(v):
                            return lo is not None and (v < lo or v > hi)
                        return v not in cats
                    share = sum(1 for vs in per[c] if any(proves(v) for v in vs)) / len(per[c])
                    if share >= REVEALS:
                        findings.append({"hidden": key, "field": field, "kind": "proves", "class": c,
                                         "share": round(share, 3), "n": len(per[c]),
                                         "declared": declared(key, field)})
        elif all(_numeric(v) for v in values):
            for field in fields:
                xs, ys = [], []
                for hv, leaves in rows:
                    got = [v for f, v in leaves if f == field and _numeric(v)]
                    if len(got) == 1:
                        xs.append(hv)
                        ys.append(got[0])
                if len(xs) < MIN_SAMPLES or len(set(xs)) < 3:
                    continue
                copies = sum(1 for x, y in zip(xs, ys) if abs(x - y) < 1e-9) / len(xs)
                rho = _spearman(xs, ys)
                kind = "copies" if copies >= 0.95 else "monotone" if abs(rho) >= 0.999 else None
                if kind:
                    findings.append({"hidden": key, "field": field, "kind": kind, "class": None,
                                     "share": round(copies if kind == "copies" else abs(rho), 3), "n": len(xs),
                                     "declared": declared(key, field)})
    return findings


def casts(engine) -> Dict[str, object]:
    """Every combination of the roles' scripted policies, by name ("a" or
    "dispatcher=a,hospital=b") - what the checks drive the worlds with."""
    import itertools
    need = deciding(engine)
    per_role = [sorted(policies_of(engine, r).items()) for r in need]
    if len(need) == 1:
        return dict(per_role[0])
    return {",".join(f"{r}={n}" for r, (n, _) in zip(need, combo)): {r: p for r, (_, p) in zip(need, combo)}
            for combo in itertools.product(*per_role)}


def describe(f: Dict) -> str:
    if f["kind"] == "present":
        what = (f"{f['field']} is present only when {f['hidden']} = {f['class']!r} "
                f"({f['share']:.0%} of {f['n']} observations)")
    elif f["kind"] == "proves":
        what = f"{f['field']} proves {f['hidden']} = {f['class']!r} in {f['share']:.0%} of {f['n']} observations"
    elif f["kind"] == "copies":
        what = f"{f['field']} copies {f['hidden']} ({f['share']:.0%} of {f['n']})"
    else:
        what = f"{f['field']} follows {f['hidden']} perfectly (rank correlation {f['share']})"
    role = f" [{f['role']}]" if f.get("role") and f["role"] != core.DEFAULT_ROLE else ""
    return what + role + (f" - declared: {f['declared']}" if f["declared"] else "")


def check_scenario(engine, seeds: Iterable[int] = range(10), worlds: Optional[List[Dict]] = None,
                   policies: Optional[Dict] = None, budget: int = 500,
                   details: Optional[Dict] = None) -> Dict[str, List[str]]:
    """{check: [failures]} - every list empty means the scenario passes.
    `details` (a dict), if given, gets the information findings - declared ones too."""
    failures: Dict[str, List[str]] = {k: [] for k in
                                      ("interface", "plain JSON", "determinism", "playback", "ends", "no leak",
                                       "invalid", "branching", "information")}
    pairs: List = []
    missing = [f for f in REQUIRED if not hasattr(engine, f)]
    if missing or "version" not in getattr(engine, "SCENARIO", {}):
        failures["interface"].append(f"missing: {missing or ['SCENARIO version']}")
        return failures
    from .actions import problems as action_problems
    failures["interface"] += action_problems(engine)
    policies = policies or casts(engine)
    hidden = set(getattr(engine, "HIDDEN_KEYS", ())) | {"hidden"}
    for world in worlds or [{}]:
        for seed in seeds:
            for name, policy in policies.items():
                where = f"seed {seed} world {world} policy {name}"
                start = engine.initial_state(seed, **world)
                final, steps, seen = _drive(engine, start, policy, budget, pairs)
                for state in [start] + [s for _, s in steps]:
                    if json.loads(core.canonical(state)) != state:
                        failures["plain JSON"].append(f"{where}: decision {state['decisions']}")
                        break
                again, steps2, _ = _drive(engine, engine.initial_state(seed, **world), policy, budget)
                if core.digest(again) != core.digest(final) or [r["resulting_state_hash"] for r, _ in steps] != \
                        [r["resulting_state_hash"] for r, _ in steps2]:
                    failures["determinism"].append(where)
                try:
                    if core.digest(core.playback(start, [r for r, _ in steps], engine)) != core.digest(final):
                        failures["playback"].append(where)
                except AssertionError as e:
                    failures["playback"].append(f"{where}: {e}")
                if not final["done"]:
                    failures["ends"].append(f"{where}: still running after {budget} decisions")
                leaked = sorted({k for obs in seen for k in _keys(obs) if k in hidden})
                if leaked:
                    failures["no leak"].append(f"{where}: observation has {leaked}")
                if len(steps) >= 2:
                    k = len(steps) // 2
                    checkpoint = steps[k - 1][1]
                    branched, _ = core.run(checkpoint, policy, engine, max_decisions=budget)  # policy or cast
                    if core.digest(branched) != core.digest(final):
                        failures["branching"].append(f"{where}: branch after decision {k} differs")
            # malformed actions at the first moment: recorded, never raised
            start = engine.initial_state(seed, **world)
            for bad in BAD_ACTIONS:
                try:
                    _, _, record = core.step(start, {k: bad for k in start["pending"]}, engine)
                except Exception as e:          # noqa: BLE001 - the point is that nothing raises
                    failures["invalid"].append(f"seed {seed} action {bad!r}: raised {type(e).__name__}: {e}")
                    continue
                if start["pending"] and not record["invalid_actions"]:
                    failures["invalid"].append(f"seed {seed} action {bad!r}: accepted as valid")
    unjudged: List = []
    findings = []
    for role in sorted({p[2] for p in pairs}):         # each role's view on its own
        revealing = getattr(engine, "REVEALING", None)
        if revealing and hasattr(engine, "ROLES"):
            revealing = revealing.get(role)            # with ROLES: REVEALING per role
        for f in information([p for p in pairs if p[2] == role], revealing, unjudged):
            findings.append({**f, "role": role})
    failures["information"] = [describe(f) for f in findings if not f["declared"]]
    if details is not None:
        details["information"] = findings
        details["unjudged"] = unjudged
    return failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check a scenario against the kernel's rules.")
    parser.add_argument("scenario", help="a scenario module (e.g. cauda_equina, mylab.scenarios.sepsis)")
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--world", action="append", default=None,
                        help="initial_state's arguments as JSON - repeat for several worlds")
    args = parser.parse_args()
    worlds = [json.loads(w) for w in args.world] if args.world else None
    details: Dict = {}
    result = check_scenario(load(args.scenario), range(args.seeds), worlds, details=details)
    for check, problems in result.items():
        print(f"{'ok  ' if not problems else 'FAIL'} {check}" + (f" ({len(problems)})" if problems else ""))
        for p in problems[:8]:
            print(f"       {p}")
    declared = [f for f in details.get("information", []) if f["declared"]]
    if declared:
        print("\ndeclared revelations (intended - REVEALING):")
        for f in declared:
            print(f"       {describe(f)}")
    if details.get("unjudged"):
        print(f"\nnot judged - fewer than {MIN_SAMPLES} observations (run more seeds or worlds):")
        for key, c, n in details["unjudged"]:
            print(f"       {key} = {c!r}: {n}")
    sys.exit(0 if not any(result.values()) else 1)
