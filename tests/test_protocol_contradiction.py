"""A record cannot name another sampling protocol than the one known for its simulation code (S12 G4).

The simulation digest identifies the code that drew a world. For this process's own code the protocol is known
independently of any record: it is the one this code writes. A record whose producer names **this code's
simulation digest** with **another protocol** contradicts what is known - it cannot have been made that way. It
is refused by name wherever recorded producers are used: for new work on a record (`identity.verify_producer`),
for a homogeneous analysis (`identity.homogeneous` - `analysis.producer_intake`, `stats.admitted`) and for an
export (`dataset.export_protocol`). One such record is refused, and so is a whole set of identical ones: being
consistent with each other does not make them consistent with the code. An explicit comparator that carries the
same wrong value does not hide it.

What stays: `identity.protocol_of` reads a record on its own, without the host. A producer of another digest
cannot be dated by that digest - a homogeneous set of an earlier build, or of a verified release, is analysed as
before, and need not be replayable here. Mixed producers are the ordinary refusal. An input that cannot be read
is unreadable, not a contradiction. The host is read once per call, not per record.

HOW THE CONTRADICTION IS REACHED HERE. Production reads and writes protocol 1 only, so today no readable record
can name this code's digest with another protocol: protocol 2 is refused by the reader as unknown (a control
below). The contradiction tests are therefore **SWITCH ONLY**: in the one test, `identity.KNOWN_PROTOCOLS` is
(1, 2) and this process's engine identity is replaced by a copy that writes protocol 2 - test doubles for a
simulated reader and a simulated known producer. There is no public switch and no opt-out. These controls show
what the rule does with such inputs; they cannot establish how a switched Planspiel operates.
"""
import copy

import pytest

import test_recorded_input_admission as adm
from planspiel import analysis, dataset, identity, stats
from spread_reference import Checks

REAL = identity.engine_identity()
OTHER_BUILD = {**REAL, "simulation_digest": "sha256:" + "0b" * 32, "source_digest": "sha256:" + "0c" * 32,
               "sampling_protocol": 1}                    # SYNTHETIC: another build that wrote protocol 1
RELEASE = next({k: r[k] for k in ("version", "simulation_digest", "source_digest")}
               for r in identity.RELEASES if r["version"] == "0.5.4")


def attempt(fn):
    try:
        return fn(), None
    except Exception as e:                               # noqa: BLE001 - the kind of refusal is what is examined
        return None, e


def said(raised):
    return f"{type(raised).__name__}: {raised}" if raised is not None else "nothing raised"


def contradiction(raised, *names):
    """The named refusal of a protocol that contradicts the known code."""
    return (isinstance(raised, identity.ProducerRefused) and "contradict" in str(raised)
            and all(n in str(raised) for n in names))


def switched(monkeypatch):
    """SWITCH ONLY test doubles: the reader knows protocols 1 and 2, and this process's engine writes protocol 2.
    Returns (host, wrong, right): the simulated host identity, a record of the host's simulation digest that names
    protocol 1, and one that names protocol 2. The count of host readings is in `host_reads`."""
    host = {**copy.deepcopy(REAL), "sampling_protocol": 2}
    reads = []

    def engine_identity():
        reads.append(1)
        return copy.deepcopy(host)
    monkeypatch.setattr(identity, "KNOWN_PROTOCOLS", (1, 2))
    monkeypatch.setattr(identity, "SAMPLING_PROTOCOL", 2)
    monkeypatch.setattr(identity, "engine_identity", engine_identity)
    wrong = {**copy.deepcopy(REAL), "sampling_protocol": 1}
    right = {**copy.deepcopy(REAL), "sampling_protocol": 2}
    return host, wrong, right, reads


def identities(producer, n=1):
    return [(f"record {i}", copy.deepcopy(producer)) for i in range(n)]


# ---- today, without doubles: what is and stays ----------------------------------------------------------------------

def test_today_this_code_reads_protocols_1_and_2_and_writes_2():
    ck = Checks("today")
    ck.eq("the constants", (identity.SAMPLING_PROTOCOL, identity.KNOWN_PROTOCOLS), (2, (1, 2)))
    ck.eq("this process's engine writes 2", (type(REAL["sampling_protocol"]), REAL["sampling_protocol"]), (int, 2))
    _, raised = attempt(lambda: identity.protocol_of({**REAL, "sampling_protocol": 3}))
    ck.true("a record of this code's digest naming protocol 3 is unreadable - unknown, not a contradiction",
            isinstance(raised, identity.ProducerRefused) and "is not one this Planspiel knows" in str(raised)
            and "contradict" not in str(raised), said(raised))
    _, raised = attempt(lambda: identity.homogeneous(identities({**REAL, "sampling_protocol": 3}, 3), "analysis intake"))
    ck.true("and so is a whole set of them", isinstance(raised, identity.ProducerRefused)
            and "is not one this Planspiel knows" in str(raised), said(raised))
    ck.done(4)


def test_today_consistent_and_earlier_producers_are_read_as_before():
    ck = Checks("today, valid")
    ck.eq("this code's own records", attempt(lambda: identity.homogeneous(identities(REAL, 3), "analysis intake")), (2, None))
    ck.eq("another build's records, homogeneous", attempt(lambda: identity.homogeneous(identities(OTHER_BUILD, 3), "x")),
          (1, None))
    ck.eq("a verified release's records, homogeneous", attempt(lambda: identity.homogeneous(identities(RELEASE, 3), "x")),
          (1, None))
    _, raised = attempt(lambda: identity.homogeneous(identities(REAL) + identities(OTHER_BUILD), "x"))
    ck.true("this code and another build together: the ordinary mixed refusal", isinstance(raised, identity.ProducerRefused)
            and "mixed producers" in str(raised) and "contradict" not in str(raised), said(raised))
    ck.eq("new work on this code's own record", attempt(lambda: identity.verify_producer(copy.deepcopy(REAL), "w")), (2, None))
    _, raised = attempt(lambda: identity.verify_producer(copy.deepcopy(OTHER_BUILD), "w"))
    ck.true("new work on another build's record: the ordinary refusal", isinstance(raised, identity.ProducerRefused)
            and ("simulation_digest" in str(raised) or "sampling_protocol" in str(raised)) and "contradict" not in str(raised), said(raised))
    ck.eq("another build against itself as the explicit comparator",
          attempt(lambda: identity.verify_producer(copy.deepcopy(OTHER_BUILD), "w", against=copy.deepcopy(OTHER_BUILD))),
          (1, None))
    ck.done(7)


# ---- switch only: the contradiction -----------------------------------------------------------------------------------

@pytest.mark.parametrize("n", [1, 2, 50], ids=["one record", "two identical", "fifty identical"])
def test_switch_only_records_of_this_codes_digest_with_another_protocol_are_refused(n, monkeypatch):
    host, wrong, right, _ = switched(monkeypatch)
    ck = Checks(f"switch only: homogeneous, {n}")
    ck.eq("each record reads as protocol 1 on its own", identity.protocol_of(copy.deepcopy(wrong)), 1)
    got, raised = attempt(lambda: identity.homogeneous(identities(wrong, n), "analysis intake"))
    ck.eq("no protocol is returned", got, None)
    ck.true("refused by name: a contradiction, naming the first record and both protocols",
            contradiction(raised, "analysis intake", "record 0", "1", "2"), said(raised))
    ck.eq("the consistent records are read", attempt(lambda: identity.homogeneous(identities(right, n), "analysis intake")),
          (2, None))
    ck.done(4)


def test_switch_only_another_builds_protocol_1_records_are_not_dated_by_their_digest(monkeypatch):
    """Protocol 1 under another simulation digest is not a contradiction: nothing is known about that code here.
    A homogeneous set is analysed; it is not replayable by this host, which is another matter."""
    switched(monkeypatch)
    ck = Checks("switch only: older builds")
    ck.eq("another build, homogeneous", attempt(lambda: identity.homogeneous(identities(OTHER_BUILD, 4), "x")), (1, None))
    ck.eq("a verified release, homogeneous", attempt(lambda: identity.homogeneous(identities(RELEASE, 4), "x")), (1, None))
    _, raised = attempt(lambda: identity.verify_producer(copy.deepcopy(OTHER_BUILD), "w"))
    ck.true("new work on it: the ordinary refusal, not a contradiction", isinstance(raised, identity.ProducerRefused)
            and "contradict" not in str(raised), said(raised))
    ck.done(3)


def test_switch_only_mixed_and_unreadable_stay_what_they_are(monkeypatch):
    host, wrong, right, _ = switched(monkeypatch)
    ck = Checks("switch only: other refusals")
    _, raised = attempt(lambda: identity.homogeneous(identities(right) + identities(OTHER_BUILD), "x"))
    ck.true("consistent and another build together: mixed", isinstance(raised, identity.ProducerRefused)
            and "mixed producers" in str(raised), said(raised))
    for label, bad in (("a boolean protocol", {**right, "sampling_protocol": True}),
                       ("an unknown protocol 3", {**right, "sampling_protocol": 3}),
                       ("no producer", None)):
        _, raised = attempt(lambda: identity.homogeneous(identities(bad), "x"))
        ck.true(f"{label}: unreadable, not a contradiction", isinstance(raised, identity.ProducerRefused)
                and "contradict" not in str(raised), said(raised))
    ck.done(4)


def test_switch_only_new_work_names_the_contradiction_and_a_comparator_does_not_hide_it(monkeypatch):
    host, wrong, right, _ = switched(monkeypatch)
    ck = Checks("switch only: new work")
    ck.eq("a consistent record", attempt(lambda: identity.verify_producer(copy.deepcopy(right), "the checkpoint")), (2, None))
    _, raised = attempt(lambda: identity.verify_producer(copy.deepcopy(wrong), "the checkpoint"))
    ck.true("this code's digest with protocol 1: a contradiction by name, not only a mismatch",
            contradiction(raised, "the checkpoint"), said(raised))
    got, raised = attempt(lambda: identity.verify_producer(copy.deepcopy(wrong), "the checkpoint", against=copy.deepcopy(wrong)))
    ck.true("the same wrong value as the explicit comparator does not hide it", got is None
            and contradiction(raised, "the checkpoint"), said(raised) if raised else got)
    got, raised = attempt(lambda: identity.verify_producer(copy.deepcopy(right), "the checkpoint", against=copy.deepcopy(wrong)))
    ck.true("a wrong comparator beside a consistent record is refused too", got is None
            and isinstance(raised, identity.ProducerRefused), said(raised) if raised else got)
    ck.done(4)


def test_switch_only_the_uses_of_homogeneous_refuse_it(monkeypatch):
    """Analysis intake, the admission of rows, and the export - each with one row and with identical rows."""
    host, wrong, right, _ = switched(monkeypatch)
    ck = Checks("switch only: uses")
    for n in (1, 3):
        rows = [{"id": f"w{i}", "ok": True, "steps": [{"record": {"decision": 1, "engine": copy.deepcopy(wrong)}}]}
                for i in range(n)]
        _, raised = attempt(lambda: analysis.producer_intake(rows))
        ck.true(f"analysis.producer_intake, {n}", contradiction(raised, "w0"), said(raised))
        full = [adm.world("A", s, [1.0, 2.0], producer=wrong) for s in range(n)]
        _, raised = attempt(lambda: stats.admitted(full))
        ck.true(f"stats.admitted, {n}", contradiction(raised, "A-0"), said(raised))
        worlds = [{"world_id": f"w{i}", "steps": [("run", {"decision": 1, "engine": copy.deepcopy(wrong)})]}
                  for i in range(n)]
        _, raised = attempt(lambda: dataset.export_protocol(worlds))
        ck.true(f"dataset.export_protocol, {n}", contradiction(raised, "w0"), said(raised))
    good = [adm.world("A", s, [1.0, 2.0], producer=right) for s in range(3)]
    ck.eq("consistent rows are admitted", attempt(lambda: len(stats.admitted(good))), (3, None))
    ck.done(7)


def test_switch_only_a_start_producer_is_checked_like_a_step(monkeypatch):
    host, wrong, right, _ = switched(monkeypatch)
    rows = [adm.world("A", 0, [1.0, 2.0], steps=False)]
    ck = Checks("switch only: starts")
    _, raised = attempt(lambda: stats.admitted(rows, {"A-0": copy.deepcopy(wrong)}))
    ck.true("a contradicting start producer", contradiction(raised, "A-0"), said(raised))
    ck.eq("a consistent one", attempt(lambda: len(stats.admitted(rows, {"A-0": copy.deepcopy(right)}))), (1, None))
    ck.done(2)


# ---- the reader stays on its own; the host is read once -----------------------------------------------------------------

def test_switch_only_the_reader_does_not_consult_the_host(monkeypatch):
    host, wrong, right, reads = switched(monkeypatch)
    ck = Checks("reader")
    ck.eq("the contradicting record reads as 1", identity.protocol_of(copy.deepcopy(wrong)), 1)
    ck.eq("the consistent one as 2", identity.protocol_of(copy.deepcopy(right)), 2)
    ck.eq("the compatibility triple of a given record is the record's",
          identity.compatibility(copy.deepcopy(wrong))["sampling_protocol"], 1)
    ck.eq("the host was not read for any of it", len(reads), 0)
    ck.done(4)


@pytest.mark.parametrize("n", [1, 200])
def test_the_host_is_read_at_most_once_per_call(n, monkeypatch):
    """Today's code, no switch: comparing many records does not form this process's identity for each of them."""
    real, reads = identity.engine_identity, []

    def engine_identity():
        reads.append(1)
        return real()
    monkeypatch.setattr(identity, "engine_identity", engine_identity)
    ck = Checks(f"host reads, {n} records")
    ck.eq("read", attempt(lambda: identity.homogeneous(identities(REAL, n), "analysis intake")), (2, None))
    ck.true("at most one reading of the host", len(reads) <= 1, len(reads))
    ck.done(2)


# ---- REFINEMENT: the release table, and the evidence a refusal must carry ---------------------------
#
# Besides this host's own code, the release table establishes protocol 1 independently for the two listed
# simulation digests. A record that names one of those digests with another stated protocol contradicts the table
# also when its version or source digest differ, so that it is not the complete release tuple. A digest alone still
# establishes no release: it does not supply an absent protocol and it dates nothing.
#
# SUPERSEDED: `contradiction()` above accepts any ProducerRefused that contains the word "contradict" and the given
# names. A refusal has to carry the evidence of the actual contradiction; `evidenced()` below requires the
# simulation digest (its first twelve hexadecimal digits), the protocol the record states and the protocol known
# for that code. The tests above keep their weaker helper as written; the tests below repeat the central cases
# with the stronger one.

RELEASE_DIGESTS = {r["version"]: r["simulation_digest"] for r in identity.RELEASES}


def evidenced(raised, digest, stated, known, *names):
    """The named refusal with its evidence: the code, what the record states, what is known for that code."""
    text = str(raised)
    return (isinstance(raised, identity.ProducerRefused) and "contradict" in text and digest[7:19] in text
            and f"protocol {stated}" in text and f"protocol {known}" in text and all(n in text for n in names))


def beside_a_release(version, **change):
    """SYNTHETIC: a producer that names a release's simulation digest but is not the complete release tuple
    (another version and source digest), and writes the field."""
    return {"version": "0.5.5.dev0", "fingerprint_schema": 2, "horizon_contract": 2,
            "simulation_digest": RELEASE_DIGESTS[version], "source_digest": "sha256:" + "0d" * 32,
            "sampling_protocol": 1, **change}


@pytest.mark.parametrize("n", [1, 3])
def test_switch_only_the_hosts_contradiction_carries_its_evidence(n, monkeypatch):
    host, wrong, right, _ = switched(monkeypatch)
    digest = host["simulation_digest"]
    ck = Checks(f"switch only: evidence, host, {n}")
    _, raised = attempt(lambda: identity.homogeneous(identities(wrong, n), "analysis intake"))
    ck.true("homogeneous: the digest, the stated protocol 1, the known protocol 2, the location",
            evidenced(raised, digest, 1, 2, "analysis intake", "record 0"), said(raised))
    _, raised = attempt(lambda: identity.verify_producer(copy.deepcopy(wrong), "the checkpoint"))
    ck.true("new work: the same evidence", evidenced(raised, digest, 1, 2, "the checkpoint"), said(raised))
    _, raised = attempt(lambda: identity.verify_producer(copy.deepcopy(wrong), "the checkpoint", against=copy.deepcopy(wrong)))
    ck.true("new work with the wrong value as comparator: the same evidence",
            evidenced(raised, digest, 1, 2, "the checkpoint"), said(raised))
    ck.done(3)


@pytest.mark.parametrize("version", list(RELEASE_DIGESTS))
def test_switch_only_another_protocol_on_a_releases_simulation_digest_is_a_contradiction(version, monkeypatch):
    """SWITCH ONLY: protocol 2 is readable in this test alone. The table says protocol 1 for this digest."""
    switched(monkeypatch)
    wrong = beside_a_release(version, sampling_protocol=2)
    digest = RELEASE_DIGESTS[version]
    ck = Checks(f"switch only: release digest {version}")
    ck.eq("the record is not the release tuple and reads as protocol 2 on its own", identity.protocol_of(copy.deepcopy(wrong)), 2)
    for n in (1, 3):
        got, raised = attempt(lambda: identity.homogeneous(identities(wrong, n), "analysis intake"))
        ck.true(f"homogeneous, {n}: refused with the digest, the stated protocol 2 and the known protocol 1",
                got is None and evidenced(raised, digest, 2, 1, "analysis intake", "record 0"), said(raised) if raised else got)
    got, raised = attempt(lambda: identity.verify_producer(copy.deepcopy(wrong), "the checkpoint", against=copy.deepcopy(wrong)))
    ck.true("new work, the record as its own comparator: refused with the same evidence",
            got is None and evidenced(raised, digest, 2, 1, "the checkpoint"), said(raised) if raised else got)
    ck.done(4)


@pytest.mark.parametrize("version", list(RELEASE_DIGESTS))
def test_a_release_digest_alone_establishes_nothing(version, monkeypatch):
    """Today and under the doubles alike: the same producer with protocol 1 in its field is consistent with the
    table; without the field it stays unreadable - the digest supplies no protocol; the complete release tuple
    with a field stays the self-contradiction it was."""
    ck = Checks(f"release digest {version} alone")
    consistent = beside_a_release(version)
    ck.eq("today: protocol 1 in the field is read and homogeneous",
          attempt(lambda: identity.homogeneous(identities(consistent, 3), "x")), (1, None))
    no_field = {k: v for k, v in consistent.items() if k != "sampling_protocol"}
    _, raised = attempt(lambda: identity.protocol_of(no_field))
    ck.true("today: without the field unreadable - no protocol is inferred from the digest",
            isinstance(raised, identity.ProducerRefused) and "contradict" not in str(raised), said(raised))
    tuple_with_field = {**next({k: r[k] for k in ("version", "simulation_digest", "source_digest")}
                               for r in identity.RELEASES if r["version"] == version), "sampling_protocol": 1}
    _, raised = attempt(lambda: identity.protocol_of(tuple_with_field))
    ck.true("today: the complete tuple with a field is the reader's own refusal", isinstance(raised, identity.ProducerRefused)
            and "the releases wrote no such field" in str(raised), said(raised))
    _, raised = attempt(lambda: identity.protocol_of(beside_a_release(version, sampling_protocol=3)))
    ck.true("today: protocol 3 on it is unknown, not a contradiction", isinstance(raised, identity.ProducerRefused)
            and "is not one this Planspiel knows" in str(raised), said(raised))
    switched(monkeypatch)
    ck.eq("switch only: protocol 1 in the field is still consistent",
          attempt(lambda: identity.homogeneous(identities(consistent, 3), "x")), (1, None))
    _, raised = attempt(lambda: identity.homogeneous(identities(no_field), "x"))
    ck.true("switch only: without the field still unreadable", isinstance(raised, identity.ProducerRefused)
            and "contradict" not in str(raised), said(raised))
    ck.done(6)


def test_the_worker_check_still_refuses_a_wrong_triple(monkeypatch):
    """The existing check of a worker against the triple its graph carries: unchanged, today and under the doubles."""
    ck = Checks("worker check")
    mine = identity.compatibility()
    ck.eq("today: this code's own triple is accepted", attempt(lambda: identity.check_worker(dict(mine))), (None, None))
    for label, bad in (("another protocol", {**mine, "sampling_protocol": 3}),
                       ("a boolean protocol", {**mine, "sampling_protocol": True}),
                       ("another simulation", {**mine, "simulation_digest": "sha256:" + "0b" * 32}),
                       ("another horizon contract", {**mine, "horizon_contract": 1}),
                       ("no protocol", {k: v for k, v in mine.items() if k != "sampling_protocol"})):
        _, raised = attempt(lambda: identity.check_worker(bad))
        ck.true(f"today: {label} is refused before anything is drawn", isinstance(raised, identity.ProducerRefused)
                and "Planspiel compatibility refusal" in str(raised), said(raised))
    host, wrong, right, _ = switched(monkeypatch)
    now = identity.compatibility()
    ck.eq("switch only: the worker's triple names protocol 2", now["sampling_protocol"], 2)
    ck.eq("switch only: its own triple is accepted", attempt(lambda: identity.check_worker(dict(now))), (None, None))
    _, raised = attempt(lambda: identity.check_worker({**now, "sampling_protocol": 1}))
    ck.true("switch only: a graph that carries protocol 1 for this code is refused", isinstance(raised, identity.ProducerRefused)
            and "sampling_protocol" in str(raised), said(raised))
    ck.done(9)
