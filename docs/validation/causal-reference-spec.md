# The causal reference - implementation-neutral specification

The model that `src/planspiel/scenarios/causal_reference.py` (Planspiel) and
`independent/causal_reference_simpy.py` (SimPy, no Planspiel code) both implement.
An implementation follows this text, not the other implementation. Artificial
parameters - a mathematical test, no clinical meaning.

## 1. Population and parameters

A world has a seed `s` (an integer) and `n` patients (1-99), named `p01`, `p02`, ... `pNN`
(two digits). Per patient:

- risk group `X` = 1 (high) if `R(s, "baseline_x", pid) < 0.5`, else 0 (low)
- disturbance `U` = `R(s, "outcome_u", pid)`
- adverse outcome under action `a` (1 treated, 0 untreated): `Y(a) = 1 if U < p(a, X) else 0`

| | low (X = 0) | high (X = 1) |
|---|---|---|
| untreated p(0, X) | 0.20 | 0.40 |
| treated p(1, X) | 0.10 | 0.20 |

True values: risk untreated 0.30, treated 0.15, risk difference -0.15, relative risk 0.5; treating
only the high group against nobody: -0.10.

## 2. The keyed uniform R

`R(s, variable, key)`: let `p` be the first 8 bytes of
`SHA-256( b"keyed|" + J([s, variable, key]) )`, read as a big-endian unsigned integer, and `m` the
integer part of `p / 4096` (`p` without its lowest 12 bits; `0 <= m < 2^52`). Then
`R = (2 m + 1) / 2^53` - the middle of the `m`-th of 2^52 equal bins of (0, 1). Every `R` is a
binary64 number exactly; `R` is never 0 and never 1. (Up to Planspiel 0.5.4, sampling protocol 1, `R` was `p`
divided by 2^64.)
`J` is JSON with sorted keys, separators `","` and `":"`, no ASCII escaping, UTF-8 - for the list
`[s, variable, key]`: e.g. `[7,"outcome_u","p03"]`.

## 3. Events

Times in minutes. Patient `i` arrives at `(i - 1) * 60`. On arrival `X` is set and the patient is
decided at once (decision number `i` - one patient per decision). Treated: a monitoring event at
arrival + 10 that consumes one draw of the world's sequential stream (its value is not used by the
outcome). Every patient: the outcome at arrival + 30, where `U` is set and `Y` = `Y(treated)`.
No two events share a time. The world ends after the last outcome.

## 4. Policies

The decision sees only the risk group (`"high"` / `"low"`):
`treat_none` - never; `treat_all` - always; `treat_high` - the high group.
A switching agent `A>B@k` decides decision numbers 1..k with A and k+1.. with B.

## 5. Coupling

**keyed** (the model): `X` and `U` are the keyed values above - the same under every policy.

**sequential** (a deliberately broken coupling - a negative control): `X` and `U` are drawn instead
from the world's sequential stream at the moments of section 3 (arrival, outcome), the stream the
monitoring events also consume. Each implementation uses its own sequential generator seeded by `s`;
values differ between implementations, but within one implementation `X` and `U` shift between
policies once treated patients' monitoring draws interleave.

## 6. Output

Per patient: `high_risk` (X = 1), `treated`, `adverse` (Y).
