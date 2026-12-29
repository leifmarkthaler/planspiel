"""Methodology references and the optional educational section of reports.

Presentation only: nothing here computes, changes or re-decides a result. Every
report keeps its numbers, warnings and decisions in both modes; the educational
mode adds a section "How to interpret this report" built from the fixed,
reviewed blocks below - chosen by what the result actually contains.

Links point to the documentation at the revision the result was calculated
with (its recorded commit), so a historical result is never explained with
newer methodology. Whether a document existed at that revision is checked with
git where a repository is at hand; otherwise the report says it was not
checked, and a document that did not exist then is named as later.
"""

import os
import re
import subprocess
from typing import Dict, Iterable, List, Optional

REPO = "https://github.com/leifmarkthaler/planspiel"
FOUNDATIONS = "docs/statistical-foundations.md"
VALIDATION = "docs/validation/README.md"
ADEMP = "docs/validation/ademp.md"
ADEMP2 = "docs/validation/ademp2.md"
STREAMS = "docs/random-streams.md"
STATS_CODE = "src/planspiel/stats.py"
VALIDATION_CODE = "src/planspiel/validation.py"


def slug(heading: str) -> str:
    """GitHub's anchor for a markdown heading."""
    s = heading.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s)
    return s.replace(" ", "-")


def _root() -> Optional[str]:
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(os.path.dirname(here))
    return root if os.path.isdir(os.path.join(root, ".git")) or os.path.isfile(os.path.join(root, ".git")) else None


_CACHE: Dict[tuple, Optional[str]] = {}


def _show(commit: str, path: str) -> Optional[str]:
    """The file at the commit; "" when it did not exist; None when it cannot be checked."""
    key = (commit, path)
    if key not in _CACHE:
        root = _root()
        out: Optional[str] = None
        if root:
            try:
                r = subprocess.run(["git", "-C", root, "show", f"{commit}:{path}"], capture_output=True, timeout=10)
                if r.returncode == 0:
                    out = r.stdout.decode("utf-8", "replace")
                else:
                    known = subprocess.run(["git", "-C", root, "cat-file", "-e", f"{commit}^{{commit}}"],
                                           capture_output=True, timeout=10)
                    out = "" if known.returncode == 0 else None
            except (OSError, subprocess.SubprocessError):
                out = None
        _CACHE[key] = out
    return _CACHE[key]


def headings(text: str) -> set:
    return {slug(m.group(1)) for m in re.finditer(r"^#{1,6}\s+(.+?)\s*$", text, re.M)}


def existed(commit: Optional[str], path: str) -> Optional[bool]:
    """Did `path` exist at `commit`? None when it cannot be checked (no commit, no repository)."""
    if not commit:
        return None
    text = _show(commit, path)
    return None if text is None else text != ""


def link(path: str, heading: Optional[str], identity: Optional[Dict], label: Optional[str] = None) -> str:
    """A markdown link to `path` (and `heading`) at the result's revision - or a statement why not."""
    commit = (identity or {}).get("commit")
    anchor = f"#{slug(heading)}" if heading else ""
    text = label or (f"{path} - {heading}" if heading else path)
    if not commit:
        version = (identity or {}).get("version")
        if version and not (identity or {}).get("dirty"):        # an installed release: no checkout, its tag
            return (f"[{text}]({REPO}/blob/v{version}/{path}{anchor}) (release {version}'s tag - the calculation "
                    "ran an installed package, identified by its source digest)")
        return f"{text} (revision of the calculation unknown - no link; current version: {REPO}/blob/main/{path}{anchor})"
    state = existed(commit, path)
    if state is False:
        return (f"{text} - did not exist at the calculation's revision {commit[:7]} (written later: "
                f"[current version]({REPO}/blob/main/{path}{anchor}))")
    if state and heading and slug(heading) not in headings(_show(commit, path) or ""):
        return (f"[{text}]({REPO}/blob/{commit}/{path}) - the section '{heading}' did not exist at the "
                f"calculation's revision {commit[:7]}")
    note = " (not checked against the repository)" if state is None else ""
    dirty = " - the calculation ran with uncommitted changes on top of this revision" if (identity or {}).get("dirty") else ""
    return f"[{text}]({REPO}/blob/{commit}/{path}{anchor}){note}{dirty}"


def provenance(identity: Optional[Dict], **facts) -> List[str]:
    """The calculation's identity and settings, as recorded in the result."""
    identity = identity or {}
    out = ["Calculation: Planspiel " + (identity.get("commit") or (f"{identity['version']} (installed, no commit)"
                                                                   if identity.get("version") else "commit unknown"))[:40]
           + (" (uncommitted changes)" if identity.get("dirty") else "")
           + (f", source {identity['source_digest'].split(':')[-1][:12]}" if identity.get("source_digest") else "")
           + "."]
    shown = {k: v for k, v in facts.items() if v is not None}
    if shown:
        out.append("Settings: " + "; ".join(f"{k.replace('_', ' ')} {v}" for k, v in shown.items()) + ".")
    return out


def renderer_note(calculation: Optional[Dict], renderer: Optional[Dict]) -> List[str]:
    """When a saved result is rendered later by a different Planspiel - and whether its analysis and
    reporting code is the calculation's (schema 2 analysis digests): the numbers and
    decisions are always the saved ones; with other analysis code the report's wording and layout are
    the renderer's, and the rendering is not a reproduction of the original analysis."""
    from .identity import same_analysis
    if not renderer or not calculation:
        return []
    same = (renderer.get("source_digest") and renderer.get("source_digest") == calculation.get("source_digest")) or \
           (renderer.get("commit") and renderer.get("commit") == calculation.get("commit")
            and not renderer.get("dirty") and not calculation.get("dirty"))
    if same:
        return []
    who = (f"Rendered from the saved result by Planspiel {(renderer.get('commit') or 'commit unknown')[:12]}"
           + (" (uncommitted changes)" if renderer.get("dirty") else ""))
    analysis = same_analysis(calculation, renderer)
    if analysis:
        return [who + " - with the calculation's own analysis and reporting code (the same analysis "
                      "fingerprint): the numbers, warnings and decisions are the calculation's own, unchanged; "
                      "links refer to the calculation's revision."]
    why = ("different analysis and reporting code (analysis fingerprint "
           f"{(renderer.get('analysis_digest') or '?')[7:19]}, the calculation's "
           f"{(calculation.get('analysis_digest') or '?')[7:19]})" if analysis is False
           else "analysis and reporting code that cannot be compared (the calculation predates the analysis "
                "fingerprint)")
    return [who + f" - {why}: the numbers and decisions are the saved ones, the report's wording and layout "
                  "are this Planspiel's; a rendering, not a reproduction of the original analysis. Links refer to "
                  "the calculation's revision."]


def references(identity: Optional[Dict], items: Iterable[tuple]) -> List[str]:
    """'Methodology references' - in both modes."""
    return ["", "Methodology references:", ""] + [f"- {link(p, h, identity, label)}" for p, h, label in items]


# ---------------------------------------------------------------- reviewed explanation blocks
# (title, text, [(path, heading)]) - deterministic text; mathematics stays in the documentation.

BLOCKS: Dict[str, tuple] = {
    "estimand_patient": (
        "Patient-weighted effect",
        "The difference between two agents averaged over all subjects - each subject counts once. It answers: "
        "what changes for the average simulated subject? Worlds with more subjects weigh more.",
        [(FOUNDATIONS, "Patient-weighted effect")]),
    "estimand_seed": (
        "Seed-weighted effect",
        "Each world's own mean difference, then the average over worlds - each world counts once. It equals the "
        "patient-weighted effect when all worlds have the same number of subjects, and can differ when they do "
        "not. Which one is meant is fixed before the experiment.",
        [(FOUNDATIONS, "Seed-weighted effect")]),
    "paired_seeds": (
        "Paired worlds, the seed as the unit",
        "Every agent meets the same worlds (the same seeds), so differences are taken subject by subject. Subjects "
        "of one world share resources and random events - they are not independent. The independent unit is the "
        "seed, and every interval resamples whole seeds.",
        [(FOUNDATIONS, "3. Paired experimental comparisons"), (FOUNDATIONS, "5. Statistical units and clustered observations")]),
    "bootstrap_interval": (
        "The interval",
        "The 95 % interval is the range of the estimate over resamples of whole seeds. It describes the "
        "uncertainty from which worlds happened to be simulated, under this model - not uncertainty about the "
        "model's assumptions or parameters. It is not the probability that the true effect lies in this "
        "particular interval.",
        [(FOUNDATIONS, "6. Estimation of statistical uncertainty")]),
    "single_experiment": (
        "What one experiment cannot show",
        "In one experiment the true effect is unknown, so it cannot show how often its own intervals are right. "
        "That was measured separately, in benchmarks with known truths (ADEMP); the report's warnings say when "
        "this analysis lies outside the conditions validated there.",
        [(VALIDATION, None)]),
    "favours_rule": (
        "'Favours' versus 'excludes zero'",
        "Every comparison has one state. Confirmatory: a primary contrast fixed before the run, within the tested "
        "conditions, every check in scope passed, nothing missing - its interval is shown. Exploratory: an interval "
        "shown on request, marked, never a direction. Descriptive: the estimate only. 'Favours' is given only in "
        "the confirmatory state, and is stricter than an interval excluding zero: at least 10 seeds, a positive "
        "spread between seeds, an interval that is not zero-width, and zero outside it. Otherwise only a direction "
        "is shown - descriptive, no conclusion.",
        [(STATS_CODE, None)]),
    "degenerate": (
        "Degenerate and zero-width intervals, and no variation between seeds",
        "Three different things: every resample gives the same value (degenerate) - a property of the bootstrap; "
        "the reported interval's two computed ends coincide (zero-width); the same contrast in every seed, exactly "
        "(no variation between seeds) - then the uncertainty between seeds cannot be estimated - no seed count and no "
        "preference follow, and a t interval's ends are the estimate. That is not certainty in any of the three - "
        "typically too few seeds or a rare outcome. A contrast that differs between seeds at all, even by one floating-point "
        "step, is real variation and is used as computed.",
        [(FOUNDATIONS, "6. Estimation of statistical uncertainty")]),
    "few_seeds": (
        "Few seeds",
        "With fewer than 10 contributing seeds the interval is unreliable - the bootstrap needs enough independent "
        "worlds. What the validation studies found for a number of seeds is stated with each comparison, from the table of tested "
        "conditions.",
        [(VALIDATION, None)]),
    "missing": (
        "Missing values and lost worlds",
        "Comparisons use complete pairs only (complete case): subjects with a value under both agents, in worlds "
        "complete under both. If what goes missing depends on the outcome, this selects - the estimate can be "
        "biased in either direction. More seeds do not remove that bias; they only make the biased estimate more "
        "precise.",
        [(ADEMP2, "Module A - informative missingness")]),
    "bounds": (
        "Worst/best-case bounds",
        "The difference if every missing yes/no outcome were the worst, and then the best, possible. They contain "
        "the true difference of the subjects seen - a logical property, not a probability. They are not a "
        "confidence interval and say nothing about sampling uncertainty. They are unavailable when a world was "
        "lost under both agents: its number of subjects is unknown.",
        [(ADEMP2, "Estimands")]),
    "multiplicity": (
        "Several primary comparisons",
        "With more than one primary contrast each interval is widened (Bonferroni: at 1 - alpha/m) so that all of "
        "them hold together with at least the stated probability. Exploratory comparisons are not corrected - read "
        "them as leads, not findings.",
        [(FOUNDATIONS, "9. Prespecified statistical analysis")]),
    "causal": (
        "Reproducible is not the same as causal or real-world",
        "Exact replay and paired worlds show the computation is reproducible. Differences are effects of the policy "
        "within this simulation model; how far random events stay coupled across agents is scenario-specific; and "
        "nothing here is evidence about any real system without external validation.",
        [(FOUNDATIONS, "11. Statistical and causal validity"), (STREAMS, None)]),
    "ademp_measures": (
        "Bias, coverage, Monte Carlo error",
        "Each setting is simulated many times with a known truth. Bias: the mean estimate minus the truth. "
        "Coverage: the share of repetitions whose interval contains the truth - 95 % intended. MCSE (Monte Carlo "
        "standard error): how precisely the benchmark itself measured a quantity with this many repetitions. "
        "'Adequate' and every other verdict follow rules fixed before the run.",
        [(ADEMP, None)]),
    "pilot_final": (
        "Pilot and final",
        "A pilot is method development: it may change the protocol, and every change is recorded as an amendment "
        "before the final run. The final run is what the prespecified decisions are made on; it never shares data "
        "with the pilot (separate random namespaces).",
        [(ADEMP, None), (ADEMP2, "Amendments")]),
    "mechanisms": (
        "Missingness mechanisms",
        "MCAR: missing completely at random - unrelated to anything. MAR: depends on something observed (here the "
        "risk group). MNAR: depends on the missing outcome itself. Differential: only one agent's outcomes go "
        "missing. Whole-world loss: a world fails as a whole, under one agent or both. In the differential "
        "mechanisms q is the rate in the affected agent's arm - about q/2 over both arms.",
        [(ADEMP2, "Data-generating mechanisms")]),
    "containment": (
        "Sample versus population containment",
        "Sample containment: the bounds contain the difference this very repetition's full data would have shown - "
        "a logical requirement; a failure is a defect. Population containment: the bounds contain the model's "
        "population truth - not guaranteed, only measured.",
        [(ADEMP2, "Decisions fixed now")]),
    "outcome_shapes": (
        "Continuous and count outcomes",
        "The intervals resample whole seeds; how well they work depends on the outcome's shape. Skewed or "
        "heavy-tailed differences, strong clustering within worlds (high intracluster correlation), unequal "
        "world sizes and rare counts make the resampled distribution a poorer guide with few seeds - the benchmark "
        "measures at which number of seeds coverage is adequate for each.",
        [(ADEMP2, "Module B - continuous and count outcomes")]),
    "alternative_intervals": (
        "Studentized and wild cluster bootstrap",
        "Two alternatives to the percentile interval. The studentized (bootstrap-t) interval resamples seeds and "
        "divides each resample's deviation by its own standard error, which corrects some skewness. The wild "
        "cluster bootstrap keeps every seed and flips the sign (or scales) each seed's contribution at random under "
        "the hypothesis being tested; the interval is every value that test does not reject. Both are investigated "
        "here - the percentile interval stays the default unless a rule fixed in advance says otherwise.",
        [(ADEMP2, "Module C - studentized and wild cluster bootstrap")]),
    "seeds_vs_bias": (
        "Why more seeds do not help against selection",
        "More seeds narrow the interval around the complete-case estimate but do not move the estimate towards the "
        "truth. Under informative missingness coverage therefore falls, and false superiority rises, as the number "
        "of seeds grows.",
        [(ADEMP2, "Performance measures")]),
}


def interpretation(keys: Iterable[str], identity: Optional[Dict], extra: Optional[List[str]] = None) -> List[str]:
    """The educational section: the chosen blocks, each with its documentation link."""
    out = ["", "## How to interpret this report", "",
           "Educational notes (opt-in) - general explanations, not results. The numbers above are unchanged.", ""]
    for k in dict.fromkeys(keys):
        title, text, refs = BLOCKS[k]
        out += [f"**{title}.** {text}", ""]
        out += [f"See: " + "; ".join(link(p, h, identity) for p, h in refs), ""]
    return out + (extra or [])
