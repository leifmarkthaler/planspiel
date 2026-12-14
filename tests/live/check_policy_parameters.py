"""CI live check (GA-1, F5): a real run of experiments/ci-policy-parameters.yaml records the
acknowledgement in its checks.json and experiment.yaml, its worlds ran with the varied value, and the
declared policy acted at the model's default (threshold 0.3 > 0.4 is false: it never treats).

    python tests/live/check_policy_parameters.py <the run's output folder>"""
import json
import os
import sys

import yaml


def main(out: str) -> int:
    problems = []
    with open(os.path.join(out, "checks.json")) as f:
        summary = json.load(f)
    with open(os.path.join(out, "experiment.yaml")) as f:
        config = yaml.safe_load(f)
    if summary.get("fixed_policy_parameters") != ["threshold"]:
        problems.append(f"checks.json fixed_policy_parameters: {summary.get('fixed_policy_parameters')!r}")
    if summary.get("parameters") != {"threshold": [0.5]}:
        problems.append(f"checks.json parameters: {summary.get('parameters')!r}")
    if config.get("fixed_policy_parameters") != ["threshold"]:
        problems.append(f"experiment.yaml fixed_policy_parameters: {config.get('fixed_policy_parameters')!r}")
    lines = [json.loads(line) for line in open(os.path.join(out, "runs.jsonl"))]
    originals = [r for r in lines if r["method"] == "original"]
    if not originals or any(r["config"].get("threshold") != 0.5 for r in originals):
        problems.append("a world did not run with threshold 0.5")
    if not all(r["ok"] for r in originals):
        problems.append("a world did not complete")
    for c in summary.get("checks") or []:
        if c.get("status") not in ("passed", None) and c.get("passed") is not True:
            problems.append(f"check {c.get('name')}: {c.get('status')}")
    treated = [o for o in summary.get("outcomes") or [] if o.get("agent") == "d_cut" and o.get("metric") == "treated"]
    if not treated:
        problems.append("no 'treated' outcome for d_cut in checks.json")
    elif any(o.get("true", o.get("mean")) not in (0, 0.0) for o in treated):
        problems.append(f"d_cut treated someone - it acted on the varied value, not the default: {treated}")
    for p in problems:
        print("FAIL ", p)
    if not problems:
        print(f"ok    {len(originals)} worlds; fixed_policy_parameters recorded in checks.json and experiment.yaml; "
              "the policy acted at its default")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
