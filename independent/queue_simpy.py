#!/usr/bin/env python3
"""
An independent M/M/c model in SimPy - written from
docs/validation/queueing-reference-spec.md alone. It imports nothing from
Planspiel: not its event queue, its resource pool or its keyed random numbers.

    serve(arrivals, services, c) -> [(start, end)]     given times (pathwise comparisons)
    replication(lam, mu, c, warmup, window, rng, discretize) -> measures (its own draws)

FCFS with c identical servers (simpy.Resource grants requests in their order);
a customer arriving in the instant a server frees starts without waiting.
"""
import math
import random
from typing import Dict, List, Optional, Tuple

import simpy


def serve(arrivals: List[float], services: List[float], c: int) -> List[Tuple[float, float]]:
    """Every customer's start and end, FCFS on c servers, for given arrival and
    service times (customers in the order given; equal arrival times in that order)."""
    env = simpy.Environment()
    servers = simpy.Resource(env, capacity=c)
    out: List[Optional[Tuple[float, float]]] = [None] * len(arrivals)

    def customer(i):
        yield env.timeout(arrivals[i] - env.now)
        with servers.request() as req:
            yield req
            start = env.now
            yield env.timeout(services[i])
            out[i] = (start, env.now)

    def source():
        for i in range(len(arrivals)):
            env.process(customer(i))
            yield env.timeout(0)                  # start the processes in order

    env.process(source())
    env.run()
    return out


def measures(arrivals: List[float], services: List[float], times: List[Tuple[float, float]], c: int,
             mu: float, warmup: float, window: float) -> Dict:
    """The specification's measures (section 5) from arrivals, services and (start, end)."""
    lo, hi = warmup, warmup + window
    cohort = waited = gt1 = gt3 = 0
    sum_wait = sum_system = area_q = busy = 0.0
    for a, (start, end) in zip(arrivals, times):
        area_q += max(0.0, min(start, hi) - max(a, lo))
        busy += max(0.0, min(end, hi) - max(start, lo))
        if lo <= a < hi:
            w = start - a
            cohort += 1
            sum_wait += w
            sum_system += end - a
            waited += w > 0
            gt1 += w > 1 / mu
            gt3 += w > 3 / mu
    share = (lambda x: x / cohort) if cohort else (lambda x: None)
    return {"cohort": cohort, "share_waited": share(waited), "mean_wait_s": share(sum_wait),
            "mean_system_s": share(sum_system), "p_wait_gt_t1": share(gt1), "p_wait_gt_t3": share(gt3),
            "lq_time_avg": area_q / window, "utilization": busy / (c * window)}


def draws(lam: float, mu: float, horizon: float, rng: random.Random) -> Tuple[List[float], List[float]]:
    """Its own Poisson arrivals (continuous) up to `horizon` and exponential services."""
    arrivals, services, t = [], [], 0.0
    while True:
        t += rng.expovariate(lam)
        if t >= horizon:
            return arrivals, services
        arrivals.append(t)
        services.append(rng.expovariate(mu))


def rounded(xs: List[float]) -> List[int]:
    return [int(math.floor(x + 0.5)) for x in xs]


def replication(lam: float, mu: float, c: int, warmup: float, window: float, rng: random.Random,
                discretize: bool = False) -> Dict:
    a, s = draws(lam, mu, warmup + window, rng)
    if discretize:
        a, s = rounded(a), rounded(s)
        keep = [i for i, x in enumerate(a) if x < warmup + window]
        a, s = [a[i] for i in keep], [s[i] for i in keep]
    return measures(a, s, serve(a, s, c), c, mu, warmup, window)
