# Specification - `queue_mmc` (an analytical queueing reference)

A test scenario: it lives in `tests/reference/queue_mmc.py`, not in the installed package's scenarios.

A mathematical test scenario, not a clinical model: an M/M/c queue on Planspiel's event queue and
resource pool, with known steady-state results. Written before the code; approved with amendments
(review of 2026-12-11). What it checks: that the kernel's clock and event order and the 0.3.0 resource
lifecycle produce first-come-first-served service with the right distribution - something the causal
references (one decision per patient, no waiting) do not exercise. No kernel change.

**Scope.** FCFS M/M/c in steady state on this kernel - not other disciplines, priorities, abandonment,
finite capacity, breakdowns or any clinical environment.

## 1. Units

The scenario's clock counts **seconds** (the kernel's clock is an integer; this scenario reads it as
seconds). Rates are given per minute (`lambda_per_min`, `mu_per_min`) and converted once (per second:
/ 60). Every time the scenario reports is in seconds, and its names say so (`mean_wait_s`). Generic
Planspiel reports that label the clock "minutes" (`clock_h` and the like) do not apply to this scenario's
outcomes; its METRICS carry the unit `s`.

## 2. Model and draws

- Customer n = 1, 2, ... has a continuous interarrival gap G_n = -ln(1 - u) / lambda (seconds) with u the
  keyed value `keyed(state, "gap", n, at=<the previous arrival>)`, and a continuous service time
  S_n = -ln(1 - v) / mu with v = `keyed(state, "service", n, at=<its arrival>)`. Keyed - the same values
  under every staffing policy and every branch.
- **Continuous arrival times** A_n = G_1 + ... + G_n.
- **Discretization (rounding rule).** The absolute arrival times are rounded, not the gaps:
  a_n = floor(A_n + 0.5) (half up), so rounding errors do not accumulate. Service durations are rounded
  the same way: s_n = floor(S_n + 0.5); a duration of 0 seconds is allowed (served instantly). The
  realized mean gap and mean service after rounding are reported per setting.
- c identical servers (the resource pool's units), infinite waiting room, no abandonment.
- **Service rule.** A customer is booked at its arrival: start_n = max(a_n, the earliest moment a server is
  free), on the free server with the lowest number (`resources.allocate`, `earliest_available`); end_n =
  start_n + s_n. A server freed at second t serves a customer arriving at t without wait (start = t).
- **Ties.** Customers arriving in the same second are served in the order of n (their scheduling order).
- Stability: rho = lambda / (c mu) < 1; an unstable setting is refused.

## 3. Analytical targets (continuous time)

Offered load a = lambda / mu, rho = a / c.

    P0 = [ sum_{n=0}^{c-1} a^n / n!  +  a^c / (c! (1 - rho)) ]^(-1)
    C(c, a) = a^c / (c! (1 - rho)) P0                   the probability of waiting (Erlang C)
    E[Wq] = C(c, a) / (c mu - lambda)                   E[W] = E[Wq] + 1 / mu
    Lq = lambda E[Wq]                                   L = Lq + a
    utilization = rho                                   P(Wq > t) = C(c, a) exp(-(c mu - lambda) t)

M/M/1 follows with c = 1 (C = rho, E[Wq] = lambda / (mu (mu - lambda))). Computed by `mmc()`, a plain
function of these formulas, tested against hand values - c = 2, a = 1: C = 1/3 - and against the M/M/1
closed forms; never against a simulation.

## 4. Decisions

One decision per world, at second 0, before the first arrival: the staffing level (action `servers`,
1..3; scripted policies `c1`, `c2`, `c3`). The queue then runs without decisions. For integration only,
a world axis `checkpoint_every_s` (default 0: none) adds non-interventional decisions - every so many
seconds the manager confirms the staffing (`keep`; a change is refused) - so that a world has enough
decision moments to cross Gleitzeit's run limit. The queue's outcomes must be identical with and
without checkpoints.

## 5. Measures, per replication (one world, one seed)

Warm-up W seconds, observation window [W, W + T). Arrivals stop after W + T (the world ends there; every
booked start and end is already known).

- **Arrival cohort:** customers with a_n in [W, W + T). Their waits are known at arrival, nothing is
  censored. Mean wait in queue, share that waited (wait > 0), mean time in system, and the waiting-time
  survival P(Wq > t) at t = 1 / mu and t = 3 / mu (prespecified thresholds, in seconds).
- **Time-weighted over the window:** the queue length - each customer's waiting interval [a_n, start_n)
  clipped to the window, summed, divided by T - and the utilization - each service interval [start_n,
  end_n) clipped to the window, summed, divided by c T.
- **Empty cohort:** a replication with no customer in the cohort has no cohort measures; it is counted
  and reported, and left out of their means (expected never with the windows below).
- **Diagnostics, not targets:** Little's law (time-weighted Lq against the cohort's arrival rate times its
  mean wait), the realized arrival and service rates.
- Running sums in the state only; finished bookings pruned. **Not bounded:** the number of outstanding
  bookings - the queue - is reported (its peak), with the serialized state size, the transition-record
  size and the runtime.

## 6. Comparisons

With common underlying draws (the same u_n, v_n) unless stated:

1. **Continuous SimPy against the analytical targets** (independently seeded replications).
2. **Discretized SimPy against continuous SimPy** - the same draws, rounded and not: the discretization
   bias per measure, with its paired Monte Carlo standard error.
3. **Discretized Planspiel against discretized SimPy** - customer by customer: every start and end must
   agree exactly under the rules of section 2 (pathwise).

The SimPy model (`independent/queue_simpy.py`) is written from this specification alone: it imports
nothing from Planspiel - not its queue, its pool or its keyed draws. Pathwise, it gets the arrival and
service times as plain lists; distributionally, it draws its own (Python's `random.Random`).

## 7. Benchmark (on the kernel directly, not through Gleitzeit)

- Settings: c in {1, 2, 3} x rho in {0.5, 0.8, 0.9}; mu = 0.5 per minute (mean service 120 s),
  lambda = rho c mu. W = 50 / (c mu - lambda) minutes (many relaxation times), T = 20 W. R = 200
  replications per setting, independent seeds; the replication is the unit (customers within one are
  correlated and never treated as independent).
- **Primary targets** (a fixed family of 9 settings x 4 = 36): P(wait), E[Wq], time-weighted Lq,
  utilization. **Acceptance (comparison 1):** every primary deviation |mean - target| within the
  simultaneous Bonferroni interval z_(1 - 0.05 / (2 x 36)) x MCSE (z = 3.20) plus a practical tolerance of
  2 % of the target. **Comparison 2:** the discretization bias reported with its paired MCSE; Planspiel's
  means are compared with target + bias, the bias's MCSE added in quadrature - an observed discrepancy is
  never used as an open tolerance. **Comparison 3:** exact agreement in every replication.
- Secondary (reported, not acceptance): E[W], P(Wq > t) at the two thresholds, Little's law.
- **Warm-up sensitivity** (prespecified): the rho = 0.9 settings again with W doubled; the change in each
  primary mean, with its MCSE, reported.
- A deviation outside the rule is investigated - warm-up, sampling, rounding, implementation, the rule
  itself - and reported; it is not taken as proof that the formulas, or Planspiel, are wrong.

## 8. Tests in CI (small, deterministic)

- `mmc()` against hand values and the M/M/1 forms.
- Hand-computed traces with given arrival and service times (a scenario parameter replaces the draws):
  FCFS order, an arrival in the second a server frees, two servers free at once (the lowest unit), a
  waiting line of three, simultaneous arrivals, a 0-second service, the window clipping.
- Pathwise against the SimPy model for a few hundred customers per c.
- The same queue with and without checkpoints: identical outcomes.
- Through Gleitzeit (`experiments/ci-queue.yaml`): a few worlds, one with checkpoints crossing the run
  limit (a continuation), E1, E2/E3 with a policy switch at a checkpoint, E5, E6.
