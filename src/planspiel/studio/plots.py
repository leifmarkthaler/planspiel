"""Figures of saved results - geometry only.

Every number drawn is a saved one from checks.json; nothing is estimated here.
The rules that decide what a figure may show are the runner's:

- an interval is drawn only where the runner reported one (`ci`), which is where the
  comparison's state shows one; an interval the state does not show is in no field of
  the result (a result saved by an earlier version may hold one: it is never read
  here); a sensitivity interval is named in text, not drawn;
- an exploratory interval (`exploratory`) is drawn dashed and labelled;
- every annotation the report gives a comparison is given to its row (the
  tested-conditions state and reason, CAUTION, few seeds, the spread between
  seeds, degenerate or zero-width intervals, favours / direction only, missing
  data); the test checks them against planspiel.report's rendering of the same
  summary. A result saved before the spread was recorded is shown as it was.
"""
from typing import Dict, List, Optional, Tuple

WIDTH, LABEL_W, ROW_H, PAD = 720, 230, 30, 14
FEW = "fewer than two contributing seeds"
DEGENERATE = "degenerate interval (every resample equal) - not demonstrated certainty"
ZERO_WIDTH = "zero-width interval (resamples differ, the quantiles coincide) - not demonstrated certainty"
ZERO_SPREAD = ("no variation between seeds: between-seed uncertainty cannot be estimated from seeds with identical "
               "contrasts - interval width and sizing indeterminate, not demonstrated certainty")


def _r4(x: float) -> float:
    return round(x, 4) + 0.0


def interval_text(c: Dict) -> str:
    """What the report says in its interval column: the report's own function."""
    from ..stats import interval_cell
    return interval_cell(c)


def unavailable_notes(c: Dict) -> List[str]:
    """What could not be computed, and why - the report's wording, from the saved fields: the estimate, and the
    percentile interval or range when its bootstrap distribution is not valid."""
    out = []
    if c.get("difference") is None and c.get("difference_reason"):
        out.append(f"estimate unavailable: {c['difference_reason']}")
    primary = "sensitivity_ci" not in c
    reason = c.get("interval_reason") if primary else c.get("sensitivity_reason")
    if reason and reason not in (FEW, c.get("difference_reason")) and not (
            c.get("ci") if primary else c.get("sensitivity_ci")) and (not primary or "bootstrap" in c):
        boot = c.get("bootstrap") or {}
        count = f" ({boot['failed']} of {boot['requested']} resamples)" if boot.get("failed") else ""
        what = "percentile interval" if primary else "sensitivity (percentile)"
        out.append(f"{what} unavailable: {reason}{count}")
    return out


def notes(c: Dict) -> List[Tuple[str, str]]:
    """[(kind, text)] for one comparison - the report's annotations, from the saved fields."""
    from ..stats import sensitivity_note, state_note, tested_note
    out = []
    tested = c.get("tested") or {}
    shown = c.get("difference") is not None or bool(c.get("difference_reason"))
    if shown and state_note(c):                         # the state first: what the rest of the row may show
        out.append((f"state-{c['state'].get('state')}", state_note(c)))
        if sensitivity_note(c):
            out.append(("info", sensitivity_note(c)))
    if shown and tested_note(c):                        # None where the state line already says it
        out.append((f"tested-{tested.get('state')}", tested_note(c)))
    out += [("warn", text) for text in unavailable_notes(c)]
    recorded = "between_seed_spread" in c               # the spread between seeds is part of the saved result
    if c.get("sensitivity_ci"):
        from ..stats import sensitivity_label
        out.append(("info", f"{sensitivity_label(c)}: [{_r4(c['sensitivity_ci'][0])}, {_r4(c['sensitivity_ci'][1])}]"
                            + (" - a degenerate interval (every resample equal)"
                               if recorded and c.get("degenerate") else "")))
    rr = c.get("rarity") or {}
    if rr.get("state") == "caution":
        out.append(("caution", "CAUTION: " + "; ".join(rr.get("reasons") or [])))
    elif rr.get("state") == "unavailable":
        out.append(("info", "event rate unavailable: no complete pair"))
    if c.get("few_seeds") and shown:
        out.append(("warn", f"few seeds ({c.get('seeds')}) - weak evidence"))
    state, reason = c.get("between_seed_spread"), c.get("spread_reason")
    if state == "zero":
        out.append(("warn", ZERO_SPREAD))
    elif state == "positive-unrepresentable":
        out.append(("warn", f"positive spread beyond binary64's range ({reason}) - not a constant pilot, no interval"))
    elif state == "undetermined" and reason != FEW:
        out.append(("warn", f"spread undetermined: {reason} - no interval, no seed count, no conclusion"))
    if not recorded or "sensitivity_ci" not in c:       # the reported interval is the bootstrap's own
        if c.get("degenerate"):
            out.append(("warn", DEGENERATE))
        elif c.get("zero_width"):
            out.append(("warn", ZERO_WIDTH))
    elif state == "positive" and c.get("zero_width"):
        out.append(("warn", "positive spread; the bounds coincide in binary64 - not demonstrated certainty"))
    if c.get("favours"):
        out.append(("favours", f"favours {c['favours']}"))
    elif c.get("direction") and c.get("difference") is not None:
        out.append(("info", f"direction only: {c['direction']} (descriptive - no inferential conclusion)"))
    from ..stats import occurrence_note
    if occurrence_note(c):
        out.append(("info", occurrence_note(c)))
    if c.get("only_agent") or c.get("only_reference"):
        out.append(("info", f"reached under one only: {c['agent']} {c.get('only_agent')}, "
                            f"{c['reference']} {c.get('only_reference')}"))
    if c.get("incomplete_worlds"):
        out.append(("warn", f"{c['incomplete_worlds']} incomplete worlds left out"))
    if c.get("bounds"):
        b = c["bounds"]
        out.append(("info", f"worst/best case over {b.get('missing_values')} missing: "
                            f"[{_r4(b['lower'])}, {_r4(b['upper'])}]" if b.get("subjects") else "no patient to bound"))
    return out


MAX_LABEL = 46                       # characters; a longer label is shortened, the full one in its tooltip


def label_width(labels: List[str]) -> int:
    """Room for the longest label (about 6.6 px a character at 12 px), between 150 and 330 px."""
    longest = max((min(len(t), MAX_LABEL) for t in labels), default=10)
    return max(150, min(330, int(longest * 6.6) + 24))


def short(text: str) -> str:
    return text if len(text) <= MAX_LABEL else text[:MAX_LABEL - 1] + "…"


LARGEST = 1.7976931348623157e308


def _padded(lo: float, hi: float) -> Tuple[float, float]:
    """A drawable range around finite lo <= hi: the usual 8 % on each side (a single value: 1 on each side
    first). Where that is not a finite range with a width - a value so large that 1 does not move it, two
    values further apart than binary64 holds, a span too small to pad - the range is padded on half-values and
    kept inside the finite numbers. Ordinary ranges come out exactly as they always did."""
    import math
    a, b = (lo - 1, hi + 1) if lo == hi else (lo, hi)
    pad = (b - a) * 0.08
    if math.isfinite(pad) and pad > 0 and math.isfinite(a - pad) and math.isfinite(b + pad) and a - pad < b + pad:
        return a - pad, b + pad
    half = hi / 2 - lo / 2                               # half the span: the span itself may not exist
    pad = half * 0.16 if half > 0 else max(1.0, abs(lo) * 0.08, abs(hi) * 0.08)
    return max(lo - pad, -LARGEST), min(hi + pad, LARGEST)


def _share(v: float, lo: float, hi: float) -> float:
    """Where v lies between lo and hi, 0 to 1 - on half-values, so that hi - lo need not be representable."""
    return (v / 2 - lo / 2) / (hi / 2 - lo / 2)


def _scale(values: List[float]) -> Tuple[float, float]:
    return _padded(min(values + [0.0]), max(values + [0.0]))


def _ticks(lo: float, hi: float) -> List[float]:
    import math
    half = hi / 2 - lo / 2                               # span / 2; the span itself can exceed binary64
    if not (half > 0 and math.isfinite(half)):
        return []
    try:                                                 # at the bottom of the range no tick step exists:
        step = 10 ** math.floor(math.log10(half / 2))     # the points are drawn without ticks
        for m in (1, 2, 5, 10):
            if half / (step * m) <= 3:
                step *= m
                break
        first = math.ceil(lo / step) * step
        ticks = [round(first + i * step, 10) for i in range(int((hi / 2 - first / 2) / (step / 2)) + 1)]
    except (ValueError, ZeroDivisionError, OverflowError):
        return []
    return [t for t in ticks if math.isfinite(t) and lo <= t <= hi]


def forest(rows: List[Dict], label=lambda c: f"{c['agent']} - {c['reference']}") -> Optional[Dict]:
    """A forest plot of comparisons of one measure: the estimate as a point, the reported
    interval as a line (dashed when exploratory), zero as a reference line. None if no row
    has an estimate."""
    every = rows
    rows = [c for c in rows if c.get("difference") is not None]          # drawn: those with an estimate
    if not rows:
        return None
    values = [c["difference"] for c in rows] + [x for c in rows if c.get("ci") for x in c["ci"]]
    lo, hi = _scale(values)
    lw = label_width([label(c) for c in rows])
    plot_w = WIDTH - lw - PAD
    x = lambda v: lw + _share(v, lo, hi) * plot_w        # noqa: E731
    height = PAD + ROW_H * len(rows) + 28
    items = []
    for i, c in enumerate(rows):
        y = PAD + ROW_H * i + ROW_H / 2
        ci = c.get("ci")
        items.append({
            "label": label(c), "short": short(label(c)), "y": y, "cx": x(c["difference"]), "value": f"{_r4(c['difference']):+}",
            "line": (x(ci[0]), x(ci[1])) if ci else None, "exploratory": bool(ci and c.get("exploratory")),
            "interval": interval_text(c), "caution": bool(c.get("interval_caution")
                                                         or (c.get("rarity") or {}).get("state") == "caution"),
            "favours": c.get("favours"), "notes": notes(c), "n": c.get("n"), "patients": c.get("patients"),
            "seeds": c.get("seeds"), "estimand": c.get("estimand"),
        })
    return {"width": WIDTH, "height": height, "zero": x(0.0), "top": PAD - 4, "bottom": PAD + ROW_H * len(rows),
            "table": table_rows(every, label),
            "ticks": [{"x": x(t), "label": f"{t:g}"} for t in _ticks(lo, hi)], "rows": items,
            "label_w": lw}


def table_rows(rows: List[Dict], label=lambda c: f"{c['agent']} - {c['reference']}") -> List[Dict]:
    """Every comparison of a measure for the table beside its figure - those without an estimate
    included, with why (no complete pair; the report shows them as '-')."""
    out = []
    for c in rows:
        missing = c.get("difference") is None
        unavailable = missing and bool(c.get("difference_reason"))     # computed for, and not computable
        why = "the estimate is unavailable - not drawn" if unavailable else \
            "no estimate: no complete pair of worlds - not drawn"
        out.append({"label": label(c), "value": "unavailable" if unavailable else "-" if missing else f"{_r4(c['difference']):+}",
                    "interval": interval_text(c), "exploratory": bool(c.get("ci") and c.get("exploratory")),
                    "n": c.get("n"), "patients": c.get("patients"), "seeds": c.get("seeds"),
                    "notes": ([("warn", why)] if missing else [])
                    + notes(c), "drawn": not missing})
    return out


def by_metric(rows: List[Dict]) -> List[Tuple[str, Dict, Optional[Dict], List[Dict]]]:
    """[(metric, its first row - unit, better, kind - , forest or None, table rows)] in the order
    of the rows; the table lists every comparison, the figure those with an estimate."""
    groups: Dict[str, List[Dict]] = {}
    for c in rows:
        groups.setdefault(c["metric"], []).append(c)
    return [(m, cs[0], forest(cs), table_rows(cs)) for m, cs in groups.items()]


def comparison_sets(summary: Dict) -> List[Dict]:
    """The comparison families of a summary, as the report presents them."""
    out = []
    comp = summary.get("comparisons") or {}
    if comp:
        mult = comp.get("multiplicity") or {}
        sets = [("Primary outcome, fixed before the run", comp.get("primary"), mult),
                ("Primary outcome per world configuration (exploratory, unadjusted)", comp.get("primary_by_world"), None),
                ("Exploratory comparisons (not fixed in advance, no correction for multiple comparisons)",
                 comp.get("exploratory"), None)]
        for title, rows, m in sets:
            if rows:
                out.append({"title": title, "reference": comp.get("reference"), "alpha": comp.get("alpha"),
                            "estimand": comp.get("estimand"), "multiplicity": m, "metrics": by_metric(rows)})
    cond = summary.get("conditions") or {}
    for st in cond.get("strata") or []:
        where = ", ".join(f"{k}={v}" for k, v in (st.get("stratum") or {}).items()) or "all worlds"
        for title, rows, m in (("primary", st.get("primary"), st.get("multiplicity")),
                               ("per world configuration (exploratory, unadjusted)", st.get("primary_by_world"), None),
                               ("exploratory", st.get("exploratory"), None)):
            if rows:
                out.append({"title": f"Conditions by {cond.get('axis')} ({where}) - {title}",
                            "reference": st.get("reference"), "alpha": st.get("alpha"),
                            "estimand": st.get("estimand"), "multiplicity": m, "metrics": by_metric(rows),
                            "operating_conditions": st.get("operating_conditions")})
    return out


def outcomes(summary: Dict) -> List[Dict]:
    """Outcomes per agent, per measure: the saved value and its saved interval over seeds. A group whose saved
    rows record a value that is not finite carries the report's line for it (`non_finite`): shown as recorded, not
    a valid analysis of this version."""
    from planspiel.stats import FEW_SEEDS
    groups: Dict[str, List[Dict]] = {}
    for t in summary.get("outcomes") or []:
        groups.setdefault(t["metric"], []).append(t)
    out = []
    for metric, ts in groups.items():
        first = ts[0]
        if "counts" in first:                                   # a category: no axis to draw on
            out.append({"metric": metric, "first": first, "rows": ts, "plot": None})
            continue
        value = (lambda t: t.get("rate")) if "rate" in first else (lambda t: t.get("mean"))
        rows = [t for t in ts if value(t) is not None]
        if not rows:
            out.append({"metric": metric, "first": first, "rows": ts, "plot": None})
            continue
        vals = [value(t) for t in rows] + [x for t in rows if t.get("ci95_seeds") for x in t["ci95_seeds"]]
        lo, hi = min(vals), max(vals)
        if "rate" in first:
            lo, hi = 0.0, 1.0
        elif lo == hi and lo - 1 < lo < lo + 1:             # one value: 1 on each side, as ever
            lo, hi = lo - 1, hi + 1
        else:
            lo, hi = _padded(lo, hi)
        lw = label_width([t["agent"] + (" (few seeds)" if (t.get("seeds") or 0) < FEW_SEEDS else "") for t in rows])
        plot_w = WIDTH - lw - PAD
        x = lambda v: lw + _share(v, lo, hi) * plot_w    # noqa: E731,B023
        items = []
        for i, t in enumerate(rows):
            ci = t.get("ci95_seeds")
            items.append({"label": t["agent"], "short": short(t["agent"]), "y": PAD + ROW_H * i + ROW_H / 2, "cx": x(value(t)),
                          "value": value(t), "line": (x(ci[0]), x(ci[1])) if ci else None,
                          "few": t.get("seeds") is not None and t["seeds"] < FEW_SEEDS, "seeds": t.get("seeds"),
                          "n": t.get("n"), "patients": t.get("patients"), "true": t.get("true"),
                          "min": t.get("min"), "max": t.get("max"), "ci": ci})
        out.append({"metric": metric, "first": first, "rows": ts,
                    "plot": {"width": WIDTH, "height": PAD + ROW_H * len(rows) + 28, "rows": items,
                             "top": PAD - 4, "bottom": PAD + ROW_H * len(rows), "label_w": lw,
                             "ticks": [{"x": x(v), "label": f"{v:g}"} for v in _ticks(lo, hi)],
                             "rate": "rate" in first}})
    from planspiel.analysis import NON_FINITE_RECORDED, _recorded_non_finite
    for group in out:
        if any(_recorded_non_finite(t) for t in group["rows"]):
            group["non_finite"] = NON_FINITE_RECORDED
    return out
