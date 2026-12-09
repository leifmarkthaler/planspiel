#!/usr/bin/env python3
"""
How much an agent's observations reveal of the hidden truth - measured, not
only searched for.

    python -m planspiel.leakage cauda_equina --seeds 300
    python -m planspiel.leakage spondylodiscitis --world '{}' --world '{"patients": 2, "spacing_min": 0}'

`checks.information` looks at one observed field at a time. This looks at all
of them together: the scripted policies drive many worlds (kernel only, no
Gleitzeit); every observation is paired with its patient's hidden values;
two classifiers learn to predict each hidden value from the observation -

  logistic regression          linear combinations of fields
  gradient-boosted trees       interactions (a value that only means something
                               together with another)

- trained on one set of seeds and evaluated on other seeds (no world is in
both). The seed is the independent unit: every world configuration, policy,
patient and moment of one seed shares its random streams, so its
observations are correlated. Everything learnt from data - the classifiers,
the feature encoding, the scaling, a numeric target's threshold - is fitted
on the training seeds only and then frozen for the evaluation seeds. A value
is judged only with enough support in *seeds* as well as observations: per
class at least MIN_SEEDS seeds and MIN_CLASS observations, in training and
in evaluation; the support is reported beside each result. Reported per hidden value, overall and per decision moment (the
patient's 1st, 2nd, ... observation): AUROC with a 95 % bootstrap interval
over the evaluation seeds, calibration (Brier score, expected calibration
error), sensitivity and specificity at 0.5.

Twice: with every field the agent sees ("all"), and without the fields the
scenario declares as revealing that value (REVEALING - "undeclared"). The
second is the leak measure: what the observation gives away beyond what is
meant to. A hidden value the scenario declares revealed by every field ("*")
has no undeclared measure.

A high undeclared AUROC is a prompt to look, not a verdict: clinical signs
are meant to be informative - a fever says something about an infection.
Whether the amount is right is a clinical judgement (the scenario's review);
this makes the amount visible, per moment. An AUROC at or above FLAG is
marked.

What it sees: every scalar of the observation (numbers as they are, text as
one indicator per value, a presence indicator per field, how many entries a
list field has) - times included, because the agent sees them too. Hidden
values: booleans and categories (one class against the rest), numbers split
at their median in the training seeds.

Its own sensitivity is tested: a planted leak - two fields each independent
of the diagnosis, together revealing it (tests/test_leakage.py) - is missed
by the one-field check and by the linear model, and found by the trees.

Needs scikit-learn (pip install "planspiel[leakage]").
"""
import argparse
import json
import random
import sys
from typing import Dict, Iterable, List, Optional

from . import core
from .checks import _leaves
from .scenarios import hidden as hidden_of, load

FLAG = 0.8                  # undeclared AUROC at or above: marked for review
MIN_CLASS = 20              # observations per class, in training and in evaluation, before a value is judged
MIN_SEEDS = 10              # independent seeds per class (a seed with an observation of it), likewise
BOOTSTRAP = 200
SKIP = {"patient"}


# ---------------------------------------------------------------- the observations

def collect(engine, seeds: Iterable[int], worlds: List[Dict], policies: Dict, budget: int = 500) -> List[Dict]:
    """Every observation an agent was given: {seed, moment, hidden, observation}
    - moment: the patient's n-th observation."""
    rows = []
    for seed in seeds:
        for world in worlds:
            for policy in policies.values():
                state = engine.initial_state(seed, **world)
                obs, seen = engine.observations(state), {}
                for _ in range(budget + 1):
                    for key, o in obs.items():
                        seen[key] = seen.get(key, 0) + 1
                        rows.append({"seed": seed, "moment": seen[key], "role": core.who(key, engine)["role"],
                                     "hidden": hidden_of(engine, state, key), "observation": o})
                    if state["done"]:
                        break
                    state, obs, _ = core.step(state, {k: core.policy_for(policy, k, engine)(o)
                                                      for k, o in obs.items()}, engine)
    return rows


def features(observation: Dict, drop: Iterable[str] = ()) -> Dict[str, float]:
    """An observation as numbers: a number as itself (the last one of a list
    field), a text as an indicator per value, a presence indicator and a count
    per field."""
    drop, out = set(drop), {}
    for field, value in _leaves(observation):
        if field in SKIP or field in drop:
            continue
        out[f"{field}?"] = 1.0
        out[f"{field}#"] = out.get(f"{field}#", 0.0) + 1.0
        if isinstance(value, bool):
            out[field] = float(value)
        elif isinstance(value, (int, float)):
            out[field] = float(value)
        else:
            out[f"{field}={value}"] = 1.0
    return out


def targets(rows: List[Dict]) -> List[Dict]:
    """The hidden values to predict: {key, label, of(hidden) -> 0/1} - from
    `rows`, which are the training rows (measure): a threshold or the classes
    are fixed there, never with the evaluation data."""
    out = []
    for key in sorted({k for r in rows for k in r["hidden"]}):
        values = [r["hidden"][key] for r in rows if key in r["hidden"]]
        if all(isinstance(v, bool) for v in values):
            out.append({"key": key, "label": f"{key} = True", "of": lambda h, k=key: int(bool(h.get(k)))})
        elif all(isinstance(v, str) for v in values) or (all(isinstance(v, int) for v in values)
                                                        and len(set(values)) <= 6):
            for c in sorted(set(values), key=lambda v: (type(v).__name__, v)):
                out.append({"key": key, "label": f"{key} = {c!r}", "of": lambda h, k=key, c=c: int(h.get(k) == c)})
        elif all(isinstance(v, (int, float)) for v in values):
            median = sorted(values)[len(values) // 2]
            out.append({"key": key, "label": f"{key} > {median}",
                        "of": lambda h, k=key, m=median: int(h.get(k, m) > m)})
    return out


# ---------------------------------------------------------------- the measure

def _ece(y, p, bins: int = 10) -> float:
    total, err = len(y), 0.0
    for b in range(bins):
        idx = [i for i, x in enumerate(p) if (b / bins <= x < (b + 1) / bins) or (b == bins - 1 and x == 1.0)]
        if idx:
            err += len(idx) / total * abs(sum(y[i] for i in idx) / len(idx) - sum(p[i] for i in idx) / len(idx))
    return err


def support(y, seeds) -> Dict:
    """How much there is of each class: observations and independent seeds."""
    pos = {s for v, s in zip(y, seeds) if v}
    neg = {s for v, s in zip(y, seeds) if not v}
    return {"observations": len(y), "positives": sum(y), "seeds": len(set(seeds)),
            "positive_seeds": len(pos), "negative_seeds": len(neg)}


def enough(sup: Dict) -> bool:
    return (min(sup["positives"], sup["observations"] - sup["positives"]) >= MIN_CLASS
            and min(sup["positive_seeds"], sup["negative_seeds"]) >= MIN_SEEDS)


def _scores(y, p, seeds) -> Dict:
    from sklearn.metrics import brier_score_loss, roc_auc_score
    auc = roc_auc_score(y, p)
    rng, by_seed, boots = random.Random(0), {}, []
    for i, s in enumerate(seeds):
        by_seed.setdefault(s, []).append(i)
    groups = list(by_seed.values())
    for _ in range(BOOTSTRAP):                        # resample whole seeds: their observations are correlated
        idx = [i for g in (rng.choice(groups) for _ in groups) for i in g]
        ys = [y[i] for i in idx]
        if 0 < sum(ys) < len(ys):
            boots.append(roc_auc_score(ys, [p[i] for i in idx]))
    boots.sort()
    ci = [round(boots[int(0.025 * len(boots))], 3), round(boots[int(0.975 * len(boots)) - 1], 3)] if boots else None
    pos, neg = sum(y), len(y) - sum(y)
    return {"auroc": round(auc, 3), "auroc95": ci, "brier": round(brier_score_loss(y, p), 4),
            "ece": round(_ece(y, p), 4),
            "sensitivity": round(sum(1 for a, b in zip(y, p) if a and b >= 0.5) / pos, 3),
            "specificity": round(sum(1 for a, b in zip(y, p) if not a and b < 0.5) / neg, 3),
            "n": len(y), "positives": pos}


def _models():
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    return {"logistic": make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000)),
            "trees": HistGradientBoostingClassifier(random_state=0)}


def _drivers(model, x, y, names, top: int = 4) -> List[Dict]:
    """What the model relies on - permutation importance on the evaluation
    seeds (the drop in AUROC when a feature is shuffled)."""
    from sklearn.inspection import permutation_importance
    imp = permutation_importance(model, x, y, scoring="roc_auc", n_repeats=3, random_state=0)
    order = sorted(range(len(names)), key=lambda i: -imp.importances_mean[i])[:top]
    return [{"feature": str(names[i]), "auroc_drop": round(float(imp.importances_mean[i]), 3)}
            for i in order if imp.importances_mean[i] > 0.005]


def measure(rows: List[Dict], revealing: Optional[Dict] = None, train_share: float = 0.6,
            moments: int = 6, keys: Optional[Iterable[str]] = None) -> List[Dict]:
    """[{target, fields ("all" | "undeclared"), model, overall, by_moment, flag}]
    - see the module's docstring."""
    from sklearn.feature_extraction import DictVectorizer
    revealing = revealing or {}
    seeds = sorted({r["seed"] for r in rows})
    train_seeds = set(seeds[:max(1, int(len(seeds) * train_share))])
    train = [r for r in rows if r["seed"] in train_seeds]
    test = [r for r in rows if r["seed"] not in train_seeds]
    out = []
    keys = set(keys) if keys is not None else None
    tr_seeds, te_seeds = [r["seed"] for r in train], [r["seed"] for r in test]
    for t in targets(train):
        if keys is not None and t["key"] not in keys:
            continue
        declared = revealing.get(t["key"], {})
        for fields in ("all", "undeclared"):
            if fields == "undeclared" and "*" in declared:
                continue
            drop = set(declared) if fields == "undeclared" else set()
            y_tr = [t["of"](r["hidden"]) for r in train]
            y_te = [t["of"](r["hidden"]) for r in test]
            sup = {"train": support(y_tr, tr_seeds), "evaluation": support(y_te, te_seeds)}
            if not (enough(sup["train"]) and enough(sup["evaluation"])):
                out.append({"target": t["label"], "key": t["key"], "fields": fields, "model": None,
                            "support": sup,
                            "unjudged": f"fewer than {MIN_CLASS} observations or {MIN_SEEDS} seeds of a class "
                                        "in training or evaluation - more seeds"})
                continue
            vec = DictVectorizer(sparse=False)
            x_tr = vec.fit_transform([features(r["observation"], drop) for r in train])
            x_te = vec.transform([features(r["observation"], drop) for r in test])
            for name, model in _models().items():
                model.fit(x_tr, y_tr)
                p = [float(v) for v in model.predict_proba(x_te)[:, 1]]
                by_moment = {}
                for m in range(1, moments + 1):
                    idx = [i for i, r in enumerate(test) if r["moment"] == m]
                    ys = [y_te[i] for i in idx]
                    if enough(support(ys, [te_seeds[i] for i in idx])):
                        by_moment[m] = _scores(ys, [p[i] for i in idx], [te_seeds[i] for i in idx])["auroc"]
                overall = _scores(y_te, p, te_seeds)
                flag = fields == "undeclared" and overall["auroc"] >= FLAG
                out.append({"target": t["label"], "key": t["key"], "fields": fields, "model": name,
                            "support": sup, "overall": overall, "by_moment": by_moment, "flag": flag,
                            "drivers": _drivers(model, x_te, y_te, vec.get_feature_names_out()) if flag else []})
    return out


def leakage(engine, seeds: Iterable[int] = range(200), worlds: Optional[List[Dict]] = None,
            policies: Optional[Dict] = None, budget: int = 500, keys: Optional[Iterable[str]] = None) -> Dict:
    """keys: only these hidden values (default: all)."""
    from .checks import casts
    rows = collect(engine, seeds, worlds or [{}], policies or casts(engine), budget)
    results = []
    for role in sorted({r["role"] for r in rows}):             # each role's view on its own
        revealing = getattr(engine, "REVEALING", None)
        if revealing and hasattr(engine, "ROLES"):
            revealing = revealing.get(role)
        results += [{**r, "role": role}
                    for r in measure([x for x in rows if x["role"] == role], revealing, keys=keys)]
    return {"scenario": getattr(engine, "SCENARIO", {}).get("name"), "observations": len(rows),
            "seeds": len({r["seed"] for r in rows}), "results": results}


def report(result: Dict) -> str:
    lines = [f"Information in the observations - {result['scenario']}: {result['observations']} observations, "
             f"{result['seeds']} seeds (trained on 60 %, evaluated on the others; the seed is the independent unit -",
             f"a value is judged with at least {MIN_SEEDS} seeds and {MIN_CLASS} observations per class).",
             "AUROC 0.5: the observation says nothing about it; 1.0: it gives it away. 'undeclared': without",
             f"the fields the scenario declares as revealing it. Marked (!): undeclared AUROC >= {FLAG} - look at it.",
             "", f"{'hidden value':<34} {'fields':<11} {'model':<9} {'AUROC':>6} {'95 %':>14} {'Brier':>7} "
             f"{'ECE':>6}  by moment 1..6"]
    for r in result["results"]:
        if r["model"] is None:
            lines.append(f"{r['target']:<34} {r['fields']:<11} {'-':<9} {r['unjudged']}")
            continue
        o = r["overall"]
        moments = " ".join(f"{v:.2f}" for v in r["by_moment"].values())
        lines.append(f"{r['target']:<34} {r['fields']:<11} {r['model']:<9} {o['auroc']:>6.3f} "
                     f"{str(o['auroc95']):>14} {o['brier']:>7.4f} {o['ece']:>6.3f}  {moments}"
                     + ("  (!)" if r["flag"] else ""))
        if r["drivers"]:
            lines.append(" " * 36 + "relies on: " + ", ".join(f"{d['feature']} (-{d['auroc_drop']})"
                                                             for d in r["drivers"]))
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Measure what a scenario's observations reveal of its hidden state.")
    parser.add_argument("scenario")
    parser.add_argument("--seeds", type=int, default=200)
    parser.add_argument("--world", action="append", type=json.loads, default=None,
                        help="initial_state's arguments as JSON (repeatable; default: {})")
    parser.add_argument("--hidden", action="append", default=None, help="only this hidden value (repeatable)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    res = leakage(load(args.scenario), range(args.seeds), args.world, keys=args.hidden)
    print(json.dumps(res, indent=1) if args.json else report(res))
    sys.exit(0)
