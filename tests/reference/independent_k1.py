"""The hash of the sampling kernel in its own code - for the independent oracles. NO Planspiel import.

Written from the rules in docs/random-streams.md, not from the product:

    K1          m = the first eight bytes of a SHA-256 digest, big-endian, without their lowest 12 bits;
                u = (2m + 1) / 2**53 - the middle of one of 2**52 equal bins, never 0 and never 1
    counter     the digest of  "{seed}|{stream}|{n}"
    user keyed  the digest of  "keyed|" + J([seed, variable, key])
    internal    the digest of  "planspiel-internal|2|" + J([seed, stream, origin, family, key, site, slot])
                origin: "dist", "expr" or "arrival"; site: the static site of an expression draw, 0 otherwise;
                slot: always 0 (the product's address has no other)

J is canonical JSON: sorted keys, no spaces, UTF-8, no ASCII escaping.

The independent oracles that use this file are compared with the product in tests/test_kernel_references_on_product.py.
"""
import hashlib
import json

ORIGINS = ("dist", "expr", "arrival")


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def k1(digest: bytes) -> float:
    m = int.from_bytes(digest[:8], "big") >> 12
    return (2 * m + 1) / 2 ** 53


def counter(seed: int, stream: str, n: int) -> float:
    return k1(hashlib.sha256(f"{seed}|{stream}|{n}".encode("utf-8")).digest())


def keyed(seed: int, variable: str, key) -> float:
    return k1(hashlib.sha256(b"keyed|" + canonical([seed, variable, key])).digest())


def internal_address(seed: int, stream: str, origin: str, family: str, key, site: int = 0, slot: int = 0) -> bytes:
    if origin not in ORIGINS:
        raise ValueError(f"origin {origin!r}: one of {ORIGINS}")
    return b"planspiel-internal|2|" + canonical([seed, stream, origin, family, key, site, slot])


def internal(seed: int, stream: str, origin: str, family: str, key, site: int = 0) -> float:
    return k1(hashlib.sha256(internal_address(seed, stream, origin, family, key, site, 0)).digest())
