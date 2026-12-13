"""Figures of saved results - geometry only.

Every number drawn is a saved one from checks.json; nothing is estimated here.
The rules that decide what a figure may show are the runner's:

- an interval is drawn only where the runner reported one (`ci`); an interval it
  suppressed - outside or known inadequate for the tested operating conditions -
  is not drawn, although the computed one is stored (`interval_computed`, never
  read here); a sensitivity interval is named in text, not drawn;
- an exploratory interval (`exploratory`) is drawn dashed and labelled;
- every annotation the report gives a comparison is given to its row (the
  tested-conditions state and reason, CAUTION, few seeds, degenerate or
  zero-width intervals, favours / direction only, missing data); the test
  checks them against planspiel.report's rendering of the same summary.
"""
from typing import Dict, List, Optional, Tuple

WIDTH, LABEL_W, ROW_H, PAD = 720, 230, 30, 14
TESTED = {"within": "within empirically tested conditions", "inadequate": "known inadequate here",
          "outside": "outside the tested conditions"}


def _r4(x: float) -> float:
    return round(x, 4) + 0.0


def interval_text(c: Dict) -> str:
    """What the report says in its interval column - from the same fields, by the same rule."""
    if c.get("difference") is None:
        return "-"
    if c.get("ci"):
        return f"[{_r4(c['ci'][0])}, {_r4(c['ci'][1])}]" + (" (exploratory)" if c.get("exploratory") else "")
    if c.get("interval_computed") is None:
        return "(one seed)"
    return "- (estimate only)"


def notes(c: Dict) -> List[Tuple[str, str]]:
    """[(kind, text)] for one comparison - the report's annotations, from the saved fields."""
    out = []
    tested = c.get("tested") or {}
    if tested and c.get("difference") is not None:
        out.append((f"tested-{tested.get('state')}",
                    f"{TESTED.get(tested.get('state'), tested.get('state'))}: {tested.get('reason')}"))
    if c.get("sensitivity_ci"):
        out.append(("info", f"sensitivity (percentile): [{_r4(c['sensitivity_ci'][0])}, {_r4(c['sensitivity_ci'][1])}]"))
    rr = c.get("rarity") or {}
    if rr.get("state") == "caution":
        out.append(("caution", "CAUTION: " + "; ".join(rr.get("reasons") or [])))
    elif rr.get("state") == "unavailable":
        out.append(("info", "event rate unavailable: no complete pair"))
    if c.get("few_seeds") and c.get("difference") is not None:
        out.append(("warn", f"few seeds ({c.get('seeds')}) - weak evidence"))
    if c.get("degenerate"):
        out.append(("warn", "degenerate interval (every resample equal) - not demonstrated certainty"))
    elif c.get("zero_width"):
        out.append(("warn", "zero-width interval (resamples differ, the quantiles coincide) - not demonstrated certainty"))
    if c.get("favours"):
        out.append(("favours", f"favours {c['favours']}"))
    elif c.get("direction") and c.get("difference") is not None:
        out.append(("info", f"direction only: {c['direction']} (descriptive - no inferential conclusion)"))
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


def _scale(values: List[float]) -> Tuple[float, float]:
    lo, hi = min(values + [0.0]), max(values + [0.0])
    if lo == hi:
        lo, hi = lo - 1, hi + 1
    pad = (hi - lo) * 0.08
    return lo - pad, hi + pad


def _ticks(lo: float, hi: float) -> List[float]:
    import math
    span = hi - lo
    step = 10 ** math.floor(math.log10(span / 4)) if span > 0 else 1
    for m in (1, 2, 5, 10):
        if span / (step * m) <= 6:
            step *= m
            break
    first = math.ceil(lo / step) * step
    return [round(first + i * step, 10) for i in range(int((hi - first) / step) + 1)]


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
    x = lambda v: lw + (v - lo) / (hi - lo) * plot_w        # noqa: E731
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
        out.append({"label": label(c), "value": "-" if missing else f"{_r4(c['difference']):+}",
                    "interval": interval_text(c), "exploratory": bool(c.get("ci") and c.get("exploratory")),
                    "n": c.get("n"), "patients": c.get("patients"), "seeds": c.get("seeds"),
                    "notes": ([("warn", "no estimate: no complete pair of worlds - not drawn")] if missing else [])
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
    """Outcomes per agent, per measure: the saved value and its saved interval over seeds."""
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
        elif lo == hi:
            lo, hi = lo - 1, hi + 1
        else:
            pad = (hi - lo) * 0.08
            lo, hi = lo - pad, hi + pad
        lw = label_width([t["agent"] + (" (few seeds)" if (t.get("seeds") or 0) < FEW_SEEDS else "") for t in rows])
        plot_w = WIDTH - lw - PAD
        x = lambda v: lw + (v - lo) / (hi - lo) * plot_w    # noqa: E731,B023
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
    return out
