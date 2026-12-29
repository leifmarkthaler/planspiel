"""K1, the 52-bit midpoint uniform of the sampling kernel (core.midpoint_uniform; docs/random-streams.md).

THE DEFINITION:

    m = int.from_bytes(h[:8], "big") >> 12        h: the SHA-256 digest of a draw's address
    u = (2m + 1) / 2**53

2**52 equal bins; every u is exact in binary64, and so is 1 - u; u lies in [2**-53, 1 - 2**-53], strictly inside
(0, 1). The same function serves the counter, the user-keyed and the internal draws.

WHAT THIS FILE STATES: the mapping from the 64-bit integer, the range and both ends, the extreme integers, the
adjacent bins, the `u < p` convention at a midpoint, fixed numerical cases, and a grid of 10,000 hashed midpoints.
Every expected value is computed here in exact rational arithmetic or written as a literal; nothing is taken from
the product. The literals are the same on every interpreter, so two interpreters that pass agree bit for bit.

Fewer than eight bytes, or something that is not bytes, is refused instead of read as a smaller integer.

Sources of the literals: forced hash prefixes and their values, and one constructed threshold (seed 2, stream "s",
key 0: the 0.5.4 value 0.7061303847919198, the K1 value 0.7061303847919197); the grid digest from the exact
reference alone, on Python 3.11.10 and 3.12.7, before this file was committed.
"""
import hashlib
import math
import os
import re
from fractions import Fraction

import pytest

from planspiel import core, identity

TOP = 2 ** 64 - 1
LOW_END = "0x1.0000000000000p-53"            # 2**-53
HIGH_END = "0x1.fffffffffffffp-1"            # 1 - 2**-53

# T-U1: the forced prefixes and the value each must give
FORCED = [
    (0, LOW_END),
    (2 ** 12 - 1, LOW_END),
    (2 ** 12, "0x1.8000000000000p-52"),
    (2 ** 64 - 2 ** 12 - 1, "0x1.ffffffffffffdp-1"),
    (2 ** 64 - 1025, HIGH_END),
    (2 ** 64 - 1024, HIGH_END),
    (2 ** 64 - 1, HIGH_END),
]

GRID_DIGEST = "51aa04fb3951e808c2e2920faebc07ff743a9c01e90471e1ec9f148d071d71bf"

# the constructed threshold: the address of core.keyed for seed 2, stream "s", key 0
CONSTRUCTED = hashlib.sha256(b'keyed|[2,"s",0]').digest()
OLD_U = "0x1.6989ebfac9506p-1"               # 0.7061303847919198, the 0.5.4 value
NEW_U = "0x1.6989ebfac9505p-1"               # 0.7061303847919197, the K1 value


def exact(prefix: int) -> Fraction:
    """The definition in exact arithmetic - the reference of this file."""
    return Fraction(2 * (prefix >> 12) + 1, 2 ** 53)


def as_digest(prefix: int, tail: bytes = bytes(24)) -> bytes:
    """A 32-byte digest whose first eight bytes are `prefix`, big-endian."""
    return prefix.to_bytes(8, "big") + tail


def k1(h):
    return core.midpoint_uniform(h)


def grid_prefixes():
    return [int.from_bytes(hashlib.sha256(("f2-grid|" + str(i)).encode()).digest()[:8], "big")
            for i in range(10000)]


# ---------------------------------------------------------------- the reference itself (passes without the product)


def test_reference_gives_the_designs_values_at_the_forced_prefixes():
    for prefix, hexed in FORCED:
        f = exact(prefix)
        assert Fraction(float.fromhex(hexed)) == f, prefix
        assert 0 < f < 1


def test_reference_reproduces_the_constructed_case_of_the_design():
    prefix = int.from_bytes(CONSTRUCTED[:8], "big")
    old = prefix / 2 ** 64
    assert old.hex() == OLD_U and repr(old) == "0.7061303847919198"
    new = exact(prefix)
    assert new == Fraction(6360257075647749, 2 ** 53)
    assert Fraction(float.fromhex(NEW_U)) == new and repr(float.fromhex(NEW_U)) == "0.7061303847919197"


def test_reference_grid_has_the_recorded_digest():
    lines = []
    for prefix in grid_prefixes():
        f = exact(prefix)
        x = f.numerator / f.denominator
        assert Fraction(x) == f
        lines.append(x.hex())
    assert hashlib.sha256("\n".join(lines).encode()).hexdigest() == GRID_DIGEST


# ---------------------------------------------------------------- the function


@pytest.mark.parametrize("prefix,hexed", FORCED, ids=[str(p) for p, _ in FORCED])
def test_forced_prefix_gives_the_exact_midpoint(prefix, hexed):
    u = k1(as_digest(prefix))
    assert type(u) is float
    assert u.hex() == hexed
    assert Fraction(u) == exact(prefix)
    assert Fraction(1.0 - u) == 1 - exact(prefix)          # 1 - u is exact too
    assert 0.0 < u < 1.0


def test_range_is_closed_at_two_to_minus_53_and_its_complement():
    low, high = k1(as_digest(0)), k1(as_digest(TOP))
    assert low == 2.0 ** -53 and low.hex() == LOW_END
    assert high == 1.0 - 2.0 ** -53 and high.hex() == HIGH_END
    assert math.nextafter(high, 2.0) == 1.0                 # the largest binary64 below 1
    assert 1.0 - high == low
    for prefix in grid_prefixes()[:1000]:
        assert low <= k1(as_digest(prefix)) <= high


@pytest.mark.parametrize("j", [1, 2 ** 20, 2 ** 52 - 1])
def test_adjacent_bins_differ_by_two_to_minus_52(j):
    below, above = k1(as_digest(j * 2 ** 12 - 1)), k1(as_digest(j * 2 ** 12))
    assert Fraction(above) - Fraction(below) == Fraction(1, 2 ** 52)


@pytest.mark.parametrize("j", [0, 1, 2 ** 20, 2 ** 52 - 1])
def test_all_4096_prefixes_of_a_bin_end_points_give_one_value(j):
    first, last = j * 2 ** 12, j * 2 ** 12 + 2 ** 12 - 1
    assert k1(as_digest(first)) == k1(as_digest(last)) == k1(as_digest(first + 1))
    assert Fraction(k1(as_digest(first))) == Fraction(2 * j + 1, 2 ** 53)


def test_only_the_first_eight_bytes_count_and_they_are_big_endian():
    prefix = 0x0123456789ABCDEF
    assert k1(as_digest(prefix)) == k1(as_digest(prefix, bytes(range(1, 25)))) == k1(prefix.to_bytes(8, "big"))
    assert Fraction(k1(bytes([1]) + bytes(31))) == exact(1 << 56)
    assert Fraction(k1(bytes(7) + bytes([1]) + bytes(24))) == exact(1)
    assert k1(bytearray(as_digest(prefix))) == k1(as_digest(prefix))


def test_the_mapping_is_monotone_in_the_integer():
    prefixes = sorted(grid_prefixes())
    values = [k1(as_digest(p)) for p in prefixes]
    assert values == sorted(values)
    assert all(b > a for (p, a), (q, b) in zip(zip(prefixes, values), zip(prefixes[1:], values[1:]))
               if (q >> 12) > (p >> 12))


def test_grid_of_ten_thousand_hashed_midpoints_is_exact():
    lines = []
    for i, prefix in enumerate(grid_prefixes()):
        h = hashlib.sha256(("f2-grid|" + str(i)).encode()).digest()
        u = k1(h)
        assert Fraction(u) == exact(prefix), i
        assert Fraction(1.0 - u) == 1 - exact(prefix), i
        lines.append(u.hex())
    assert hashlib.sha256("\n".join(lines).encode()).hexdigest() == GRID_DIGEST


# ---------------------------------------------------------------- T-U3: the u < p boundary


@pytest.mark.parametrize("prefix", [p for p, _ in FORCED], ids=[str(p) for p, _ in FORCED])
def test_threshold_at_a_midpoint_is_false_and_true_one_step_above(prefix):
    u = k1(as_digest(prefix))
    assert not (u < u)
    assert u < math.nextafter(u, 1.0)
    assert not (u < math.nextafter(u, 0.0))


def test_probability_zero_never_and_one_always():
    for prefix in [p for p, _ in FORCED] + grid_prefixes()[:1000]:
        u = k1(as_digest(prefix))
        assert not (u < 0.0)
        assert u < 1.0


def test_constructed_threshold_flips_from_false_to_true():
    p = float.fromhex(OLD_U)
    old = int.from_bytes(CONSTRUCTED[:8], "big") / 2 ** 64
    new = k1(CONSTRUCTED)
    assert new.hex() == NEW_U and repr(new) == "0.7061303847919197"
    assert (old < p) is False
    assert (new < p) is True


# ---------------------------------------------------------------- T-U4, the two statements that need K1 alone


def test_affine_map_onto_one_two_reaches_the_closed_end_at_the_top():
    top = k1(as_digest(TOP))
    assert 1.0 + (2.0 - 1.0) * top == 2.0
    assert 1.0 + (2.0 - 1.0) * k1(as_digest(0)) == 1.0


def test_one_minus_u_is_never_zero_so_the_logarithm_is_finite():
    top = k1(as_digest(TOP))
    assert 1.0 - top == 2.0 ** -53
    value = -math.log(1.0 - top)
    assert math.isfinite(value)
    assert abs(value - 53 * math.log(2.0)) <= 1e-12 and 36.73 < value < 36.74


# ---------------------------------------------------------------- inputs


@pytest.mark.parametrize("short", [b"", bytes(1), bytes(7)], ids=["empty", "one", "seven"])
def test_fewer_than_eight_bytes_are_refused(short):
    with pytest.raises(ValueError, match="eight"):
        k1(short)


@pytest.mark.parametrize("other", [0, 2 ** 63, "0" * 64, None, 0.5, [0] * 8],
                         ids=["int", "big-int", "text", "none", "float", "list"])
def test_something_that_is_not_bytes_is_refused(other):
    with pytest.raises(TypeError, match="bytes"):
        k1(other)

