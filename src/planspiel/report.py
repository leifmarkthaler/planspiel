"""Render a saved result again - standard or educational - without running
anything: no simulation, no Gleitzeit.

    python -m planspiel.report experiments/out/<name>/checks.json --educational
    python -m planspiel.report docs/validation/ademp2a-pilot-7033050.json --out pilot.md

Reads an experiment summary (checks.json) or a validation result (the
benchmark, ADEMP, ADEMP 2 modules A-D). The numbers, warnings and decisions are
the saved ones; a later Planspiel rendering them says so, and links refer to
the revision the result was calculated with.
"""

import argparse
import json
import sys
from typing import Dict, Optional


def kind(result: Dict) -> str:
    if "experiment" in result and "checks" in result:
        return "experiment"
    if result.get("module") in ("2c", "2d"):
        return "ademp" + result["module"]
    rows = result.get("rows")
    if rows and "mechanism" in rows[0]:
        return "ademp2a"
    if rows and "outcome_kind" in rows[0]:
        return "ademp2b"
    if rows and "threshold" in result:
        return "ademp"
    if "results" in result:
        return "benchmark"
    raise ValueError("not a saved Planspiel result (experiment checks.json or a validation JSON)")


def render(result: Dict, educational: bool = False, renderer: Optional[Dict] = None) -> str:
    """The report of a saved result. Does not change `result`."""
    from . import experiment, validation
    k = kind(result)
    if k == "experiment":
        return experiment.markdown(result, educational=educational, renderer=renderer)
    if k == "ademp2c":
        return validation.ademp2c_report(result, educational=educational, renderer=renderer)
    if k == "ademp2d":
        return validation.ademp2d_report(result, educational=educational, renderer=renderer)
    if k == "ademp2b":
        return validation.ademp2b_report(result, educational=educational, renderer=renderer)
    if k == "ademp2a":
        return validation.ademp2a_report(result, educational=educational, renderer=renderer)
    if k == "ademp":
        return validation.ademp_report(result, educational=educational, renderer=renderer)
    return validation.report(result["results"], educational=educational, identity=result.get("engine"),
                             renderer=renderer)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Render a saved Planspiel result (no new runs).")
    parser.add_argument("result", help="checks.json of an experiment, or a validation result JSON")
    parser.add_argument("--educational", action="store_true",
                        help="add 'How to interpret this report' (same numbers, warnings and decisions)")
    parser.add_argument("--out", default=None, help="write the report here instead of printing it")
    args = parser.parse_args(argv)
    from .identity import engine_identity
    with open(args.result) as f:
        result = json.load(f)
    try:
        text = render(result, args.educational, engine_identity())
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    if args.out:
        with open(args.out, "w") as f:
            f.write(text if text.endswith("\n") else text + "\n")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
