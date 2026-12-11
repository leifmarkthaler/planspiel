"""queue_mmc - the analytical queueing reference (docs/validation/queueing-reference-spec.md),
section 8: the formulas, hand-computed traces, pathwise agreement with the
independent SimPy model, checkpoints that change nothing, the kernel's checks."""
import math
import os
import sys

import pytest

from planspiel import core
from planspiel.checks import check_scenario

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "reference"))            # test scenarios: not part of the package
sys.path.insert(0, os.path.join(HERE, "..", "independent"))
import queue_mmc as q  # noqa: E402
import queue_simpy  # noqa: E402 - the independent model, from its specification alone


def test_erlang_c_against_hand_values_and_mm1():
    assert math.isclose(q.mmc(1.0, 1.0, 2)["p_wait"], 1 / 3)               # c = 2, a = 1
    lam, mu = 0.4, 0.5
    m = q.mmc(lam, mu, 1)
    assert math.isclose(m["p_wait"], lam / mu) and math.isclose(m["wq"], lam / (mu * (mu - lam)))
    assert math.isclose(m["w"], 1 / (mu - lam)) and math.isclose(m["lq"], (lam / mu) ** 2 / (1 - lam / mu))
    assert math.isclose(m["l"], (lam / mu) / (1 - lam / mu))
    assert math.isclose(q.p_wait_gt(lam, mu, 1, 5.0), 0.8 * math.exp(-0.1 * 5))
    with pytest.raises(ValueError, match="unstable"):
        q.mmc(1.0, 0.5, 2)


def trace_run(c, arrivals, services, warmup=0, window=1000):
    start = q.initial_state(0, warmup_s=warmup, window_s=window, trace={"arrivals": arrivals, "services": services})
    final, records = core.run(start, q.POLICIES["manager"][f"c{c}"], q)
    allocs = {a["patient"]: (a["start"], a["until"], a["unit"]) for r in records for a in r["allocations"]}
    return final, [allocs[f"c{i + 1}"] for i in range(len(arrivals))]


@pytest.mark.parametrize("c,arrivals,services,want", [
    # one server: a waiting customer, two arriving in one second (in order), a 0-second service
    (1, [0, 10, 10, 30], [20, 5, 0, 10], [(0, 20, 0), (20, 25, 0), (25, 25, 0), (30, 40, 0)]),
    # two servers, a waiting line of three - all behind the first server to free
    (2, [0, 0, 5, 5, 5], [10, 20, 3, 3, 3], [(0, 10, 0), (0, 20, 1), (10, 13, 0), (13, 16, 0), (16, 19, 0)]),
    # an arrival in the second a server frees: no wait
    (1, [0, 10], [10, 5], [(0, 10, 0), (10, 15, 0)]),
    # two servers free at once: the lowest number
    (2, [0, 0, 20], [10, 10, 5], [(0, 10, 0), (0, 10, 1), (20, 25, 0)]),
])
def test_hand_computed_traces(c, arrivals, services, want):
    assert trace_run(c, arrivals, services)[1] == want


def test_the_window_clips_waiting_and_service():
    """Warm-up 5, window [5, 15): customer 1 (arrives 0, served 0-10) is not in the cohort but busy
    5 s of the window; customer 2 (arrives 10, served 10-15) is in it, no wait, busy 5 s."""
    final, _ = trace_run(1, [0, 10], [10, 5], warmup=5, window=10)
    o = q.outcome(final, "system")
    assert (o["cohort"], o["mean_wait_s"], o["share_waited"], o["utilization"], o["lq_time_avg"]) == (1, 0, 0, 1.0, 0)
    final, _ = trace_run(1, [0, 2, 12], [10, 6, 1], warmup=5, window=10)
    o = q.outcome(final, "system")
    # customer 2 waits [2, 10): 5 s of it in the window; customer 3 arrives 12, served 16-17 - waits [12, 15) in it
    assert o["lq_time_avg"] == round((5 + 3) / 10, 6) and o["cohort"] == 1 and o["mean_wait_s"] == 4


@pytest.mark.parametrize("c,lam", [(1, 0.4), (2, 0.8), (3, 1.2)])
def test_pathwise_against_the_independent_simpy_model(c, lam):
    """The same draws, rounded as specified: every customer's start and end agree exactly."""
    mu, warmup, window = 0.5, 0, 36_000
    for seed in range(3):
        start = q.initial_state(seed, lambda_per_min=lam, mu_per_min=mu, warmup_s=warmup, window_s=window)
        final, records = core.run(start, q.POLICIES["manager"][f"c{c}"], q)
        planspiel = [(a["start"], a["until"]) for r in records for a in r["allocations"]]
        arrivals, services = q.customer_draws(seed, len(planspiel) + 5, lam / 60, mu / 60)
        a, s = queue_simpy.rounded(arrivals), queue_simpy.rounded(services)
        n = sum(1 for x in a if x < warmup + window)
        assert n == len(planspiel) > 100
        assert queue_simpy.serve(a[:n], s[:n], c) == planspiel


def test_checkpoints_change_nothing():
    for seed in range(3):
        plain, _ = core.run(q.initial_state(seed, window_s=20_000), q.POLICIES["manager"]["c2"], q)
        checked, records = core.run(q.initial_state(seed, window_s=20_000, checkpoint_every_s=600),
                                    q.POLICIES["manager"]["c2"], q, max_decisions=500)
        assert len(records) > 30 and q.outcome(plain, "system") == q.outcome(checked, "system")


def test_a_checkpoint_refuses_a_change_of_staffing():
    s = q.initial_state(0, window_s=5000, checkpoint_every_s=600)
    s, _, _ = core.step(s, {"manager": {"servers": 2}}, q)
    _, _, rec = core.step(s, {"manager": {"servers": 3}}, q)
    assert "a change is not supported" in str(rec["invalid_actions"]["manager"])


def test_the_scenario_passes_every_kernel_check():
    assert not any(check_scenario(q, range(4), [{}, {"checkpoint_every_s": 900}]).values())
