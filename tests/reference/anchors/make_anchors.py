"""Normal-inverse anchors for the grid G (F2 r2 section 5.6). usage: make_anchors.py <mpmath folder> <out.json>
mpmath only; working precision 80 digits, 60 significant digits written; from the exact rational value of each u."""
import hashlib, json, sys
sys.path.insert(0, sys.argv[1])
import mpmath
from mpmath import mp, mpf

mp.dps = 80
FIXED = [2.0 ** -53, 2.0 ** -52, 1e-15, 1e-12, 1e-9, 1e-6, 1e-4, 1e-3, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 0.75, 0.9,
         0.95, 0.975, 0.99, 0.999, 1 - 1e-4, 1 - 1e-6, 1 - 1e-9, 1 - 2.0 ** -52, 1 - 2.0 ** -53]


def k1(i):
    h = hashlib.sha256(("f2-grid|" + str(i)).encode()).digest()
    return (2 * (int.from_bytes(h[:8], "big") >> 12) + 1) / 2 ** 53


def exact(u):
    n, d = u.as_integer_ratio()
    return mpf(n) / mpf(d)                         # exact: d is a power of two and n has at most 53 bits


def anchor(u):
    x = exact(u)
    half = mpf(1) / 2
    if x >= half:
        return mp.sqrt(2) * mp.erfinv(2 * x - 1)
    return -mp.sqrt(2) * mp.erfinv(1 - 2 * x)


def residual(u, z):
    x = exact(u)
    back = mp.erfc(-z / mp.sqrt(2)) / 2 if x < mpf(1) / 2 else 1 - mp.erfc(z / mp.sqrt(2)) / 2
    small = x if x < mpf(1) / 2 else 1 - x          # relative to the tail probability
    back_small = back if x < mpf(1) / 2 else mp.erfc(z / mp.sqrt(2)) / 2
    return abs(back_small - small) / small


points = [("fixed", i, u) for i, u in enumerate(FIXED)] + [("hashed", i, k1(i)) for i in range(10000)]
assert len(FIXED) == 25 and all(0.0 < u < 1.0 for _, _, u in points)
rows, worst = [], mpf(0)
for kind, i, u in points:
    z = anchor(u)
    worst = max(worst, residual(u, z))
    rows.append({"kind": kind, "i": i, "u": u.hex(), "ref": mp.nstr(z, 60, strip_zeros=False)})
assert anchor(0.5) == 0
out = {"what": "normal inverse anchors, F2 r2 section 5.6, grid G", "mpmath": mpmath.__version__, "working_dps": 80,
       "digits_written": 60, "points": len(rows), "largest_relative_residual_of_the_tail_probability": mp.nstr(worst, 5),
       "script_sha256": hashlib.sha256(open(__file__, "rb").read()).hexdigest(), "anchors": rows}
with open(sys.argv[2], "w") as f:
    json.dump(out, f, indent=0)
print(len(rows), mpmath.__version__, out["largest_relative_residual_of_the_tail_probability"])
