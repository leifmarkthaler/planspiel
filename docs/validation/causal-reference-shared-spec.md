# Specification - `causal_reference_shared` (interference through a shared resource)

A mathematical test scenario, not a clinical model: artificial parameters, written down before the
code. It extends [`causal_reference`](causal-reference-spec.md) by one property: **interference** - one
patient's treatment changes another patient's outcome, through a shared treatment slot.

## Structure

Patients come in pairs. Pair j (j = 1 .. P) arrives at minute 60 (j - 1): its first patient
(`p<2j-1>`) at the pair's arrival, its second (`p<2j>`) 10 minutes later. Each pair has its own
treatment resource of S slots (world axis `slots`, default 1). Pairs share nothing - no interference
between pairs.

Decision moments: the first patient of pair j decides at moment 2j - 1, the second at moment 2j.

## Structural equations (per patient i)

    X_i ~ Bernoulli(0.5)                  risk group (1: high), observed by the agent
    U_i ~ Uniform(0, 1)                   outcome disturbance, never observed
    p(t, X): untreated 0.20 / 0.40, treated 0.10 / 0.20   (low / high)
    Y_i(t) = 1[U_i < p(t, X_i)]           the adverse outcome under treatment t

X_i and U_i are keyed values of (seed, variable, patient) - the same under every policy and every
intervention (`core.keyed(state, "baseline_x", pid)`, `core.keyed(state, "outcome_u", pid)`).

## Allocation (the interference)

A_i: patient i's request (the agent's action `treat`). T_i: whether patient i is actually treated.

    T_first  = A_first
    T_second = A_second             if S >= 2
             = A_second (1 - T_first) if S = 1

A treated first patient holds the pair's slot for 60 minutes - through the second patient's decision. A
request with no free slot is not an invalid action: the patient is simply not treated (`refused_slot`).
The outcome of each patient follows 30 minutes after its decision: Y_i = Y_i(T_i).

## Effects of an intervention on the first patient (closed form, per pair)

Replace the first patient's decision, do(A_first = 1) against do(A_first = 0), with the second patient's
request fixed at A_second = a2:

    direct effect     D = Y_first(1) - Y_first(0)
    spillover effect  Z = Y_second(T_second | A_first = 1) - Y_second(T_second | A_first = 0)
                        = a2 [Y_second(0) - Y_second(1)]   if S = 1
                        = 0                                 if S >= 2
    total effect      D + Z

Expected values with X_first low and X_second high and a2 = 1 (S = 1): D = 0.10 - 0.20 = -0.10,
Z = 0.40 - 0.20 = +0.20, total +0.10 per pair (+0.05 per patient) - the intervention helps its recipient
and harms the system. With S = 2, Z = 0: the negative control - interference disappears.

## What the oracle checks

`oracle(final, agent, world)`: every patient's X, request, treatment and outcome against the equations
above, computed from the keyed X and U and the agent spec (a policy, a switch `A>B@k`, or an
intervention `A!k=<action>`) - without the event queue or the resource pool. It shares the keyed random
numbers, the risk function and the policy resolution with the scenario, so it is an independent check of
allocation and outcome, not a fully independent implementation. The independent oracle written from this
specification alone is `tests/reference/independent_oracles.py` (`shared`), checked world by world in
`tests/test_independent_oracles.py`.
