# Anchors of the normal inverse

`anchors-v1.json` holds the standard normal quantile at 10,025 probabilities (25 fixed points and
10,000 hashed midpoints), computed with mpmath 1.4.1 at 80 digits and written with 60. `make_anchors.py` generated
it; the file records that script's SHA-256, and a test checks both. The generator needs mpmath, which the tests do
not: it is kept here for the record and is not run by them.

`s1-measurement.json` records what the selection measurement of 26 December 2026 found on six builds (macOS arm64,
Linux arm64, and Linux x86-64 under emulation; Python 3.11 and 3.12). These are recorded facts of that measurement.
They are not assertions about another build: a library's last digits differ between platforms, and the kernel's
claim across builds is about state hashes, not about these digits.
