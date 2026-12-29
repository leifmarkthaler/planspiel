"""Decision forms are classified by a producer that can be read - never by a missing or unreadable one (S12 G5).

`verify.decision_forms` labels each decision of Gleitzeit's report by its record form. Whether an earlier form
(Gleitzeit's decision contract 1, or the 0.5.4 decision form's task names) is legitimate history or fresh
inference under an old form depends on who produced the run:

  an earlier producer     only a verified release, whose identity has no sampling protocol field
                          (identity.protocol_of reads it as protocol 1 from the release table). What a release
                          produced is the 0.5.4 decision form (the task names agent#.., read_action#..): historical
                          playback, without a problem. A release made no structured Gleitzeit decision, of
                          contract 1 or 2: one attributed to it is a named contradiction, never history;
  a current producer      any readable producer that writes the field - also one of another build that this host
                          cannot replay: an earlier form there is fresh inference under an old form, a problem
                          per decision;
  an unreadable producer  none, an empty one, a version alone, a development build without the field, a protocol
                          that is not an exact known integer: it establishes neither. Its earlier-form decisions
                          are a named problem and are never labelled historical playback.

A contract is an exact integer: True, 1.0, 2.0, text and unknown numbers are unknown contracts. A decision that
was never made is "not made" whatever else is recorded. Gleitzeit's verdict on a decision is passed through as
it is.

THE INPUTS, all built in this file:
  RELEASE IDENTITY    the verified release fingerprints from identity.RELEASES - constructed from the table, not a
                      record.
  SYNTHETIC           the 0.5.4-form task names, and reports with altered contracts or a decision never made.

Not in this file, and not in this suite: the checks on original recordings. Gleitzeit's contract-1 archives and
the runs recorded by earlier or other producers are kept apart from the public tree, and so are the checks that
read them or pair them with a producer (the archives' own decisions, the current, the unreadable and the
release-attributed cases, the same contracts and missing decisions under a recorded producer, and all of it at
the level of a run). The maintainers run them in a separate regression suite, on the recordings as recorded.
"""
import pytest

from planspiel import identity, verify
from spread_reference import Checks

HISTORICAL = "historical playback"
OLD_NAMES = {"agent#1[0]": {}, "read_action#1[0]": {}}                      # SYNTHETIC: 0.5.4-form task names


# ---- an earlier producer: only a verified release -------------------------------------------------------------------

def releases():
    """Both verified releases as producer identities (RELEASE IDENTITY, from the table)."""
    return {r["version"]: {k: r[k] for k in ("version", "simulation_digest", "source_digest")} for r in identity.RELEASES}


@pytest.mark.parametrize("version", ["0.5.3", "0.5.4"])
def test_the_releases_own_decision_form_is_historical_without_a_problem(version):
    """SYNTHETIC task names of the 0.5.4 decision form under a RELEASE IDENTITY: what a release did produce."""
    forms, problems = verify.decision_forms({"decisions": []}, OLD_NAMES, releases()[version])
    ck = Checks(f"release {version}, its own form")
    ck.eq("no problem", problems, [])
    ck.eq("historical playback", ({f["inference"] for f in forms}, len(forms)), ({HISTORICAL}, len(OLD_NAMES)))
    ck.done(2)


# ---- contracts are exact integers -------------------------------------------------------------------------------------

def release():
    return next({k: r[k] for k in ("version", "simulation_digest", "source_digest")}
                for r in identity.RELEASES if r["version"] == "0.5.4")


def one_decision(contract, verdict="verified"):
    return {"decisions": [{"task": "agent-s1-x#1[0]", "contract": contract, "verdict": verdict,
                           "model_execution": "fresh"}]}


CONTRACTS = {"True": True, "False": False, "1.0": 1.0, "2.0": 2.0, "the text 1": "1", "the text 2": "2", "none": None,
             "3": 3, "0": 0, "-1": -1, "a list": [2]}


@pytest.mark.parametrize("name", list(CONTRACTS))
@pytest.mark.parametrize("who", ["release"])
def test_a_contract_that_is_not_exactly_1_or_2_is_unknown(who, name):
    """SYNTHETIC reports under the RELEASE IDENTITY. No coercion: True is not 1, 2.0 is not 2."""
    producer = release()
    forms, problems = verify.decision_forms(one_decision(CONTRACTS[name]), {}, producer)
    ck = Checks(f"contract {name}, {who}")
    ck.true("the form says unknown contract", len(forms) == 1 and forms[0]["form"].startswith("unknown contract"), forms)
    ck.true("one problem naming it", len(problems) == 1 and "unknown" in problems[0], problems)
    ck.eq("not labelled historical playback", [f for f in forms if f["inference"] == HISTORICAL], [])
    ck.done(3)


# ---- a decision that was never made ------------------------------------------------------------------------------------

@pytest.mark.parametrize("contract", [None, 1, 2, True, "1"], ids=repr)
@pytest.mark.parametrize("who", ["release", "no producer", "protocol 0"])
def test_a_decision_never_made_is_not_made_whatever_else_is_recorded(who, contract):
    """SYNTHETIC reports: verdict `missing`. Not an earlier form, not an unknown contract, not history."""
    producer = {"release": release(), "no producer": None, "protocol 0": {"sampling_protocol": 0}}[who]
    forms, problems = verify.decision_forms(one_decision(contract, verdict="missing"), {}, producer)
    ck = Checks(f"not made, {who}, contract {contract!r}")
    ck.eq("form and verdict", [(f["form"], f["verdict"]) for f in forms], [("not made", "missing")])
    ck.eq("no form problem for it", problems, [])
    ck.eq("not labelled historical playback", forms[0]["inference"] == HISTORICAL, False)
    ck.done(3)
