"""Read the current experiment check table in the live CI scripts."""
from planspiel.experiment import CHECKS, checks_failed, closing_lines


def check_problems(summary):
    checks = summary.get("checks") or []
    ids = {c.get("id") for c in checks}
    if ids != CHECKS.keys() or len(checks) != len(CHECKS):
        return [f"expected each experiment check once, got {[c.get('id') for c in checks]}"]
    print("\n".join(closing_lines(summary)))
    return [f"{c['check']}: {c.get('status')}" for c in checks_failed(checks)]
