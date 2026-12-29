#!/usr/bin/env python3
"""
Check a scenario against the kernel's rules - before it runs in Gleitzeit.

    python -m planspiel.checks illness_y --seeds 20
    python -m planspiel.checks mylab.scenarios.queue --world '{"patients": 2, "spacing_min": 0}'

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
  resources      the pools' runtime invariants in every recorded state (resources.problems) and
                 their historical invariants over the world's records (resources.history_problems):
                 no unit booked twice at once or during a block, ever - finished bookings leave
                 the state, so only the records show the whole timeline
  budget         no state larger than STATE_BUDGET bytes: Gleitzeit stores the whole state at
                 every decision moment (a history needs no place in the state - exact playback
                 rebuilds every state). Reported beside it (details["run_stats"]): the largest
                 state, its growth per decision, decision moments per world (more than
                 MOMENTS_PER_RUN: the world needs continuation runs, and a branch can start only
                 within the first), and how often a decider repeated its previous action
                 (information only - "wait" is a real choice)

Before an experiment, the calibration report (`--calibrate`, calibration()):
every outcome measure per scripted policy, with flags where a comparison
cannot say anything - a safety outcome at ~0 or ~1 under every policy, one
policy preventing nearly everything another suffers (an intervention without
cost or harm?), a hidden condition (nearly) always or never present,
policies that do not differ at all.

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

    REVEALING = {"condition_present": {"results[scan_2].report": "Scan 2 shows Factor B"},
                 "on_treatment_a": {"*": "the agent started it - known to it"}}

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

from . import core, resources
from .scenarios import REQUIRED, checked_outcome, deciding, hidden as hidden_of, load, outcome_problem
from .scenarios import policies as policies_of
from .scenarios import subjects as subjects_of

STATE_BUDGET = 50_000       # bytes of canonical JSON - the existing scenarios stay under 10 kB
MOMENTS_PER_RUN = 90        # decision moments a Gleitzeit run holds by default (workflow.MAX_MOMENTS)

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
                   details: Optional[Dict] = None, state_budget: int = STATE_BUDGET) -> Dict[str, List[str]]:
    """{check: [failures]} - every list empty means the scenario passes.
    `details` (a dict), if given, gets the information findings - declared ones too."""
    failures: Dict[str, List[str]] = {k: [] for k in
                                      ("interface", "plain JSON", "determinism", "playback", "ends", "no leak",
                                       "invalid", "branching", "information", "budget", "resources", "outcomes")}
    run_stats: List[Dict] = []
    pairs: List = []
    missing = [f for f in REQUIRED if not hasattr(engine, f)]
    if missing or "version" not in getattr(engine, "SCENARIO", {}):
        failures["interface"].append(f"missing: {missing or ['SCENARIO version']}")
        return failures
    from .actions import problems as action_problems
    failures["interface"] += action_problems(engine)
    policies = policies or casts(engine)
    hidden = set(getattr(engine, "HIDDEN_KEYS", ())) | {"hidden"}
    seeds = list(seeds)                        # iterated once per world - a generator would be used up
    for world in worlds or [{}]:
        for seed in seeds:
            for name, policy in policies.items():
                where = f"seed {seed} world {world} policy {name}"
                start = engine.initial_state(seed, **world)
                final, steps, seen = _drive(engine, start, policy, budget, pairs)
                sizes = [len(core.canonical(x)) for x in [start] + [st for _, st in steps]]
                last, repeated, decisions = {}, 0, 0
                for record, _ in steps:
                    for k in record["decided"]:
                        a = core.canonical(record["applied_actions"].get(k))
                        decisions += 1
                        repeated += last.get(k) == a
                        last[k] = a
                run_stats.append({"where": where, "max_state_bytes": max(sizes),
                                  "growth_bytes_per_decision": (sizes[-1] - sizes[0]) / max(1, len(steps)),
                                  "max_growth_bytes_per_step": max((b - a for a, b in zip(sizes, sizes[1:])),
                                                                   default=0),
                                  "decision_moments": len(steps), "decisions": decisions,
                                  "repeated_share": repeated / decisions if decisions else 0.0})
                if max(sizes) > state_budget:
                    failures["budget"].append(f"{where}: a state of {max(sizes):,} bytes (budget {state_budget:,}) "
                                              "- keep only what the next steps need; playback rebuilds history")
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
                else:                              # every outcome within the domain of its metric's kind
                    for sid in subjects_of(engine, final):
                        reported = engine.outcome(final, sid)
                        for metric, m in engine.METRICS.items():
                            problem = outcome_problem(m.get("kind"), reported.get(metric), m)
                            if problem:
                                failures["outcomes"].append(f"{where}: metric {metric} of subject {sid}: {problem}")
                if start.get("resources"):
                    failures["resources"] += [f"{where}: {x}" for x in
                                              resources.history_problems(start, [r for r, _ in steps])]
                    for r, st in steps:
                        for name, pl in st["resources"].items():
                            failures["resources"] += [f"{where} after decision {r['decision']}: {name}: {x}"
                                                      for x in resources.problems(pl)]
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
            for bad in (BAD_ACTIONS if not start["done"] else []):     # a world without decisions: nothing to probe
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
        details["run_stats"] = run_stats
    return failures


# ---------------------------------------------------------------- calibration, before an experiment

def _summary(outs: List[Dict], engine) -> Dict[str, Dict]:
    row = {}
    for metric, m in engine.METRICS.items():
        if m["kind"] == "label":
            continue
        values = [o.get(metric) for o in outs]
        have = [v for v in values if v is not None]
        if have and (m["kind"] == "flag" or all(isinstance(v, bool) for v in have)):     # a flag: 0 / 1 in any spelling
            row[metric] = {"rate": sum(1 for v in have if v) / len(have), "n": len(have)}
        elif have and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in have):
            row[metric] = {"mean": sum(have) / len(have), "reached": len(have) / len(values), "n": len(values)}
        else:                                       # categories (or a mixture): frequencies
            counts: Dict[str, int] = {}
            for v in have:
                counts[str(v)] = counts.get(str(v), 0) + 1
            row[metric] = {"counts": counts, "reached": len(have) / len(values) if values else 0.0,
                           "n": len(values)}
    return row


def _flags(table: Dict[str, Dict], engine) -> List[str]:
    flags, names = [], list(table)
    for metric, m in engine.METRICS.items():
        rates = {p: table[p][metric]["rate"] for p in names if "rate" in table[p].get(metric, {})}
        if len(rates) == len(names) and rates:
            lo_p, hi_p = min(rates, key=rates.get), max(rates, key=rates.get)
            if m["kind"] == "truth":
                if all(r >= 0.90 for r in rates.values()) or all(r <= 0.10 for r in rates.values()):
                    flags.append(f"{metric}: the hidden condition is present in {rates[lo_p]:.0%}-{rates[hi_p]:.0%} "
                                 "under every policy - (nearly) everyone or no one")
                continue
            if m.get("safety") and (all(r <= 0.02 for r in rates.values()) or all(r >= 0.98 for r in rates.values())):
                flags.append(f"{metric}: {rates[lo_p]:.0%}-{rates[hi_p]:.0%} under every policy - no contrast possible")
            elif m.get("safety") and len(rates) > 1 and rates[lo_p] <= 0.02 and rates[hi_p] >= 0.5:
                if m.get("better") == "higher":     # a good outcome one policy (nearly) never reaches
                    flags.append(f"{metric}: {lo_p} (nearly) never reaches it ({rates[lo_p]:.0%}) while {hi_p} "
                                 f"reaches {rates[hi_p]:.0%} - is the comparison only against a policy that does "
                                 "nothing?")
                else:                               # a harm one policy (nearly) eliminates
                    flags.append(f"{metric}: {lo_p} nearly eliminates it ({rates[lo_p]:.0%}) while {hi_p} reaches "
                                 f"{rates[hi_p]:.0%} - does the intervention have a cost or a harm?")
        means = {p: table[p][metric]["mean"] for p in names if "mean" in table[p].get(metric, {})}
        if m.get("safety") and len(means) == len(names) and len(set(means.values())) == 1:
            flags.append(f"{metric}: {next(iter(means.values())):.3g} under every policy - no contrast possible")
    if len(names) > 1 and all(table[p] == table[names[0]] for p in names[1:]):
        flags.append("the policies do not differ in any measure")
    return flags


# ---------------------------------------------------------------- temporal integrity

CUTS = (0.25, 0.5, 0.75)            # cut times as shares of the unperturbed world's end


def _course(engine, start_fn, policy, budget: int) -> List[Dict]:
    """Every decision moment: its minute, each decider's observation and action - and a last entry at the minute
    the course stopped, marked `end`: "done" (the world ended) or "budget" (the step budget ran out first)."""
    state = start_fn()
    observations = engine.observations(state)
    out = []
    for _ in range(budget):
        if state.get("done"):
            break
        actions = {k: core.policy_for(policy, k, engine)(o) for k, o in observations.items()}
        out.append({"clock": state["clock"], "observations": json.loads(core.canonical(observations)),
                    "actions": json.loads(core.canonical(actions))})
        state, observations, _ = core.step(state, actions, engine)
    out.append({"clock": state["clock"], "observations": json.loads(core.canonical(observations)), "actions": {},
                "end": "done" if state.get("done") else "budget"})
    return out


def prefix_differences(base: List[Dict], other: List[Dict], t) -> List[str]:
    """How two prefixes of a course differ - the unperturbed one and the perturbed one, each cut at minute t: their
    lengths first (a decision inserted or removed before the cut), then, position by position, the minute, the
    deciders, the observations and the actions. [] when they are the same."""
    if len(base) != len(other):
        return [f"the number of decision moments up to {t} changed: {len(base)} before the cut in the unperturbed "
                f"course, {len(other)} in the perturbed"]
    for i, (a, b) in enumerate(zip(base, other), 1):
        if a["clock"] != b["clock"]:
            return [f"decision {i} moved: minute {a['clock']} in the unperturbed course, minute {b['clock']} in the "
                    f"perturbed"]
        who_a, who_b = sorted(set(a["observations"]) | set(a["actions"])), sorted(set(b["observations"]) | set(b["actions"]))
        if who_a != who_b:
            return [f"decision {i} at minute {a['clock']}: the deciders changed, {who_a} in the unperturbed course, "
                    f"{who_b} in the perturbed"]
        if a.get("end") != b.get("end"):
            return [f"decision {i} at minute {a['clock']}: the course ends there in one and not in the other"]
        diff = _differences(a, b)
        if diff:
            return diff
    return []


def _differences(a: Dict, b: Dict) -> List[str]:
    out = []
    for kind in ("observations", "actions"):
        for who in sorted(set(a[kind]) | set(b[kind])):
            x, y = a[kind].get(who), b[kind].get(who)
            if x != y:
                fields = sorted(k for k in set(x or {}) | set(y or {}) if (x or {}).get(k) != (y or {}).get(k)) \
                    if isinstance(x, dict) and isinstance(y, dict) else ["(whole)"]
                out.append(f"{kind[:-1]} of {who} at minute {a['clock']}: {', '.join(fields)}")
    return out


def temporal_integrity(engine, seeds: Iterable[int] = range(5), worlds: Optional[List[Dict]] = None,
                       policies: Optional[Dict] = None, cuts=CUTS, budget: int = 500,
                       strict: bool = False) -> Dict:
    """Temporal integrity verification - evidence of non-anticipativity: a
    decision at minute t depends only on what is known at t. Per world and cut
    t: the world again with every draw effective after t replaced
    (core.perturb_future - declared `at` later than t, or undeclared and drawn
    after t); both courses are cut at t and the two prefixes compared
    (prefix_differences): the same number of decision moments, and at each the
    same minute, deciders, observations and actions. A decision that appears,
    disappears or moves before the cut fails, also when the unperturbed prefix
    is empty. A course ended by the step budget is not a finished world: its
    cuts are "not tested" (listed under "not_tested"), never "passed".
    Returns {"status": "passed" | "failed" | "not tested", "failures": [...],
    "not_tested": [...], "coverage": {stream: counts}, "undeclared_setup":
    [stream], "cuts": [...]}. Nothing perturbed at any cut, or any cut not
    tested: "not tested", never "passed". The check relies on honest `at`
    declarations; it does not establish non-anticipation for arbitrary code. `strict`: a
    stream drawn at setup without `at` fails (it may decide the future
    unseen - declare `at`, or accept it as an initial condition)."""
    policies = policies or casts(engine)
    failures: List[str] = []
    not_tested: List[str] = []
    coverage: Dict[str, Dict[str, int]] = {}
    tested_cuts = []
    seeds = list(seeds)
    for world in worlds or [{}]:
        for seed in seeds:
            for name, policy in policies.items():
                where = f"seed {seed} world {world} policy {name}"
                base = _course(engine, lambda: engine.initial_state(seed, **world), policy, budget)
                end = base[-1]["clock"]
                for share in cuts:
                    t = int(end * share)
                    tested_cuts.append(t)
                    with core.perturb_future(t) as cov:
                        other = _course(engine, lambda: engine.initial_state(seed, **world), policy, budget)
                    for stream, c in cov.items():
                        mine = coverage.setdefault(stream, {k: 0 for k in c})
                        for k, v in c.items():
                            mine[k] += v
                    ended = [name_ for name_, course in (("unperturbed", base), ("perturbed", other))
                             if course[-1]["end"] == "budget"]
                    if ended:                 # not a finished world: no evidence at this cut
                        not_tested.append(f"{where}, cut {t}: the {' and the '.join(ended)} course ended by the "
                                          f"budget of {budget} decisions")
                        continue
                    failures += [f"{where}, cut {t}: {d}" for d in prefix_differences(
                        [m for m in base if m["clock"] <= t], [m for m in other if m["clock"] <= t], t)]
    undeclared = sorted(s for s, c in coverage.items() if c["undeclared_setup"])
    if strict:
        failures += [f"stream {s}: drawn at setup without `at` (declare when it takes effect)" for s in undeclared]
    perturbed = sum(c["perturbed"] for c in coverage.values())
    status = "failed" if failures else ("not tested" if perturbed == 0 or not_tested else "passed")
    return {"status": status, "failures": failures, "not_tested": not_tested, "coverage": coverage,
            "undeclared_setup": undeclared,
            "undeclared_later": sorted(s for s, c in coverage.items() if c["undeclared_later"]),
            "cuts": sorted(set(tested_cuts))}


def temporal_report(res: Dict) -> str:
    lines = [f"temporal integrity: {res['status']}  (cut minutes tested: {len(res['cuts'])})"]
    for stream, c in sorted(res["coverage"].items()):
        lines.append(f"  {stream}: perturbed {c['perturbed']}, kept {c['kept']}, without `at` at setup "
                     f"{c['undeclared_setup']}, without `at` later {c['undeclared_later']}")
    if res["undeclared_setup"]:
        lines.append("  drawn at setup without `at` (initial conditions - or future effects not declared): "
                     + ", ".join(res["undeclared_setup"]))
    lines += [f"  FAIL {f}" for f in res["failures"][:12]]
    lines += [f"  not tested: {why}" for why in (res.get("not_tested") or [])[:12]]
    if res["status"] == "not tested" and not res.get("not_tested"):
        lines.append("  nothing was perturbed - no evidence either way")
    return "\n".join(lines)


def calibration(engine, seeds: Iterable[int] = range(30), worlds: Optional[List[Dict]] = None,
                policies: Optional[Dict] = None, budget: int = 2000) -> Dict:
    """Every METRICS measure per scripted policy - per world configuration
    (pooling configurations could hide one that says nothing) and pooled - a
    flag as its rate, a number as its mean (a time also as the share that
    reached it), a category as its frequencies; and `flags` where a comparison
    could not say anything. A world that does not end within `budget`
    decisions is counted and flagged, not summarised. Kernel only: a test of
    the scenario while it is written, not a result (experiments run in
    Gleitzeit)."""
    from .scenarios import subjects
    policies = policies or casts(engine)
    seeds = list(seeds)
    worlds = worlds or [{}]
    per_world, pooled = [], {name: [] for name in policies}
    incomplete: Dict[str, int] = {}
    for world in worlds:
        outs = {name: [] for name in policies}
        for name, policy in policies.items():
            for seed in seeds:
                final, _ = core.run(engine.initial_state(seed, **world), policy, engine, budget)
                if not final["done"]:
                    incomplete[name] = incomplete.get(name, 0) + 1
                    continue
                # read through the domain rule, as the analysis reads them: a value outside its kind is an error
                outs[name] += [checked_outcome(engine, final, pid, f" of seed {seed} {world} under {name}")
                               for pid in subjects(engine, final)]
            pooled[name] += outs[name]
        table = {name: _summary(o, engine) for name, o in outs.items()}
        per_world.append({"world": world, "policies": table, "flags": _flags(table, engine)})
    table = {name: _summary(o, engine) for name, o in pooled.items()}
    flags = [f"world {w['world']}: {f}" for w in per_world for f in w["flags"]] if len(worlds) > 1 else \
        list(per_world[0]["flags"])
    if len(worlds) > 1:
        flags += [f"all worlds: {f}" for f in _flags(table, engine)]
    flags += [f"{name}: {n} world(s) did not end within {budget} decisions - not summarised"
              for name, n in sorted(incomplete.items())]
    return {"policies": table, "per_world": per_world, "incomplete": incomplete, "flags": flags}


def calibration_report(res: Dict) -> str:
    lines = ["calibration - every measure per scripted policy, pooled over the worlds (flags per world below; "
             "kernel only, a test of the scenario):"]
    for name, row in res["policies"].items():
        parts = []
        for metric, v in row.items():
            if "rate" in v:
                parts.append(f"{metric} {v['rate']:.0%}")
            elif "mean" in v:
                parts.append(f"{metric} {v['mean']:.3g}" + (f" (reached {v['reached']:.0%})" if v["reached"] < 1 else ""))
            elif v.get("counts"):
                total = sum(v["counts"].values())
                parts.append(f"{metric} " + "/".join(f"{k} {c / total:.0%}" for k, c in sorted(v["counts"].items())))
        lines.append(f"  {name}: " + ", ".join(parts))
    lines += [f"  FLAG {f}" for f in res["flags"]] or ["  no flags"]
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check a scenario against the kernel's rules.")
    parser.add_argument("scenario", help="a scenario module (e.g. illness_y, mylab.scenarios.queue)")
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--world", action="append", default=None,
                        help="initial_state's arguments as JSON - repeat for several worlds")
    parser.add_argument("--state-budget", type=int, default=STATE_BUDGET,
                        help=f"bytes a state may have (default {STATE_BUDGET:,})")
    parser.add_argument("--calibrate", action="store_true",
                        help="also the calibration report: every measure per scripted policy, with flags")
    parser.add_argument("--temporal", action="store_true",
                        help="also temporal integrity verification (future perturbation, 5 seeds)")
    parser.add_argument("--strict", action="store_true",
                        help="with --temporal: a stream drawn at setup without `at` fails")
    args = parser.parse_args()
    worlds = [json.loads(w) for w in args.world] if args.world else None
    details: Dict = {}
    result = check_scenario(load(args.scenario), range(args.seeds), worlds, details=details,
                            state_budget=args.state_budget)
    for check, problems in result.items():
        print(f"{'ok  ' if not problems else 'FAIL'} {check}" + (f" ({len(problems)})" if problems else ""))
        for p in problems[:8]:
            print(f"       {p}")
    declared = [f for f in details.get("information", []) if f["declared"]]
    if declared:
        print("\ndeclared revelations (intended - REVEALING):")
        for f in declared:
            print(f"       {describe(f)}")
    stats = details.get("run_stats") or []
    if stats:
        big = max(stats, key=lambda r: r["max_state_bytes"])
        long_ = max(stats, key=lambda r: r["decision_moments"])
        print(f"\nrun statistics: largest state {big['max_state_bytes']:,} bytes "
              f"(+{max(r['growth_bytes_per_decision'] for r in stats):,.0f} per decision on average at most, "
              f"+{max(r['max_growth_bytes_per_step'] for r in stats):,} in one step), "
              f"up to {long_['decision_moments']} decision moments per world, "
              f"repeated actions {sum(r['repeated_share'] for r in stats) / len(stats):.0%} on average")
        if long_["decision_moments"] > MOMENTS_PER_RUN:
            print(f"   WARNING {long_['where']}: {long_['decision_moments']} decision moments - more than a Gleitzeit "
                  f"run holds ({MOMENTS_PER_RUN}): continuation runs; a branch can start only within the first. "
                  "Ask an agent only when its choice can still change something.")
    if args.calibrate:
        print("\n" + calibration_report(calibration(load(args.scenario), range(args.seeds), worlds)))
    temporal = None
    if args.temporal:
        temporal = temporal_integrity(load(args.scenario), range(min(args.seeds, 5)), worlds, strict=args.strict)
        print("\n" + temporal_report(temporal))
    if details.get("unjudged"):
        print(f"\nnot judged - fewer than {MIN_SAMPLES} observations (run more seeds or worlds):")
        for key, c, n in details["unjudged"]:
            print(f"       {key} = {c!r}: {n}")
    sys.exit(0 if not any(result.values()) and (temporal is None or temporal["status"] != "failed") else 1)
