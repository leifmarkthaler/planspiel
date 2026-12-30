"""One build: the 700 reference worlds against the reference file, and the analysis payload of a fixed regression
set - two analyses on worlds made here by the kernel alone:
  A  illness_x, no_scan against scan_now, 40 seeds x 2 world configurations, primary grade_1 (the cluster t
     interval, the percentile range, a flag and counts among the other metrics);
  B  the exposure reference (tests/reference), low_exposure against none by world axis, 100 seeds x 50 subjects,
     primary revision (a flag: the percentile bootstrap).
Both with the checks of an experiment in which every check passed and with intervals requested, so that every
number is in the result. Written: the payload (analysis.comparison_payload, the outcome table without library
versions), the same without each comparison's state and tested entry ("numbers"), this build's tuple and its
status. No network, nothing of Gleitzeit. usage: build_check.py <export of the repository> <out folder> <label>

Which planspiel it imports. In an export of a checkout, the export's src/planspiel. In an installed check
(PLANSPIEL_INSTALLED_CHECK=1, ci/installed-check.sh), the installed distribution: no src is put on the path, a
source tree in the export is refused, and the package imported must be the distribution's. Either way the origin is
confirmed in this interpreter before anything is computed (exit 3 otherwise), independently of the test process's
own guard. `build_check.py --origin <export> <out folder>` writes out/origin.json and stops there."""
import hashlib, importlib.metadata, json, os, sys, time

ORIGIN = len(sys.argv) > 1 and sys.argv[1] == "--origin"
args = sys.argv[2:] if ORIGIN else sys.argv[1:]
root, out = args[0], args[1]
label = "origin" if ORIGIN else args[2]
INSTALLED = os.environ.get("PLANSPIEL_INSTALLED_CHECK") == "1"
copy = os.path.realpath(os.path.join(root, "src", "planspiel"))


def refuse(why):
    print(f"build_check: {why}", file=sys.stderr)
    sys.exit(3)


if INSTALLED:
    if os.path.exists(os.path.join(root, "src", "planspiel")):
        refuse(f"a second importable source tree at {copy}: an installed check imports the installed distribution only")
elif not os.path.isdir(copy):
    refuse(f"no source tree at {copy}: an export of a checkout holds src/planspiel "
           "(an installed check sets PLANSPIEL_INSTALLED_CHECK=1)")
else:
    sys.path.insert(0, os.path.join(root, "src"))
import planspiel                                                       # noqa: E402
where = os.path.realpath(os.path.dirname(planspiel.__file__))
if INSTALLED:
    dist = importlib.metadata.distribution("planspiel")
    expected = os.path.realpath(os.path.dirname(str(dist.locate_file("planspiel/__init__.py"))))
    inside = where == os.path.realpath(root) or where.startswith(os.path.realpath(root) + os.sep)
    if where != expected or inside:
        refuse(f"planspiel imported from {where}, not the installed distribution at {expected}")
elif where != copy:
    refuse(f"planspiel imported from {where}, not the export's source tree {copy}")
os.makedirs(out, exist_ok=True)
if ORIGIN:
    with open(os.path.join(out, "origin.json"), "w", encoding="utf-8") as f:
        json.dump({"mode": "installed" if INSTALLED else "source", "planspiel": where}, f, sort_keys=True)
    print(json.dumps({"mode": "installed" if INSTALLED else "source", "planspiel": where}, sort_keys=True))
    sys.exit(0)
sys.path.insert(0, os.path.join(root, "tests"))                        # only after the package is confirmed
sys.path.insert(0, os.path.join(root, "tests", "reference"))
from planspiel import analysis, core, identity, stats                  # noqa: E402
from planspiel.checks import casts                                     # noqa: E402
from planspiel.scenarios import load                                   # noqa: E402
import make_reference_hashes as m                                      # noqa: E402
import exposure_reference as ex                                        # noqa: E402

t0 = time.time()
recorded = json.load(open(os.path.join(root, "tests", "data", "reference_hashes.json")))["hashes"]
got = {}
for name in m.SCENARIOS:
    sc = load(name)
    for w, world in enumerate(m.WORLDS[name]):
        for policy_name, policy in sorted(casts(sc).items()):
            for seed in m.SEEDS:
                final, _ = core.run(sc.initial_state(seed, **world), policy, sc, max_decisions=500)
                got[f"{name}|w{w}|{policy_name}|{seed}"] = core.digest(final)
assert sorted(got) == sorted(recorded)
worlds_equal = sum(1 for k in recorded if got[k] == recorded[k])

producer = identity.engine_identity()
from planspiel.experiment import CHECKS  # noqa: E402


def passed(rows, engine=None):
    """Synthetic all-pass evidence covering these worlds and their configurations."""
    from planspiel.experiment import check
    from planspiel.temporal import complete
    worlds = []
    for row in rows:
        world = complete(engine, row.get("config"))
        if world not in worlds:
            worlds.append(world)
    records = []
    for name, spec in CHECKS.items():
        if spec["scope"] != "world":
            continue
        if name == "temporal_integrity":
            records.append(dict(check(name, [None] * len(worlds)),
                                by_configuration=[{"world": w, "status": "passed"} for w in worlds]))
        else:
            records.append(check(name, [None] * len(rows), rows))
    return records


def row(agent, config, final):
    return {"id": f"{agent}|{json.dumps(config, sort_keys=True)}", "method": "original", "ok": True, "agent": agent,
            "config": config, "start": None, "steps": [{"state": final, "record": {"decision": 1, "engine": producer}}]}


x = load("illness_x")
from planspiel.scenarios.illness_x_policies import POLICIES            # noqa: E402
rows_a = []
for agent in ("scan_now", "no_scan"):
    for seed in range(40):
        for world in ({"patients": 1, "spacing_min": 30, "scan_2_units": 1}, {"patients": 2, "spacing_min": 0, "scan_2_units": 1}):
            final, _ = core.run(x.initial_state(seed, **world), POLICIES[agent], x)
            rows_a.append(row(agent, {"seed": seed, **world}, final))
a = stats.compare(rows_a, x, {"primary": "grade_1", "exploratory_intervals": True, "bootstrap": 2000},
                  ["scan_now", "no_scan"], checks=passed(rows_a, x))
table_a = analysis.outcomes(rows_a, x)

rows_b, starts = [], {}
for seed in range(100):
    for iv in ("none", "low_exposure"):
        config = {"seed": seed, "patients": 50, "intervention": iv}
        r = {"id": f"s{seed}-{iv}", "agent": "none", "method": "original", "ok": True, "config": config, "steps": [],
             "start": ex.initial_state(seed, patients=50, intervention=iv)}
        rows_b.append(r)
        starts[r["id"]] = producer
b = stats.compare_axis(rows_b, ex, {"primary": "revision", "compare": {"axis": "intervention", "reference": "none"},
                                    "exploratory_intervals": True, "bootstrap": 2000}, starts=starts, checks=passed(rows_b, ex))


def comparisons(result):
    return [analysis.comparison_payload(c) for key in ("primary", "exploratory", "primary_by_world") for c in result[key]]


def numbers(c):
    return {k: v for k, v in c.items() if k not in ("state", "tested", "favours", "exploratory")}


payload = {"A": {"comparisons": comparisons(a), "outcomes": table_a},
           "B": {"comparisons": [c for st in b["strata"] for c in comparisons(st)]}}
only_numbers = {k: {**v, "comparisons": [numbers(c) for c in v["comparisons"]]} for k, v in payload.items()}


def digest(value):
    return "sha256:" + hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


here = identity.environment()
tuple_ = identity.numerical_tuple(here)
status = stats.environment_state([here], here)["status"]
primary_a, primary_b = a["primary"][0], b["strata"][0]["primary"][0]
summary = {"label": label, "tuple": tuple_, "status": status, "worlds": len(recorded), "worlds_equal": worlds_equal,
           "payload_digest": digest(payload), "numbers_digest": digest(only_numbers),
           "comparisons": len(payload["A"]["comparisons"]) + len(payload["B"]["comparisons"]),
           "states": sorted({c["state"]["state"] for v in payload.values() for c in v["comparisons"]}),
           "primary_A": {"state": primary_a["state"]["state"], "difference": primary_a["difference"], "ci": primary_a["ci"],
                         "sensitivity_ci": primary_a.get("sensitivity_ci")},
           "primary_B": {"state": primary_b["state"]["state"], "difference": primary_b["difference"], "ci": primary_b["ci"]},
           "simulation_digest": identity.fingerprints()["simulation_digest"],
           "analysis_digest": identity.fingerprints()["analysis_digest"], "seconds": round(time.time() - t0, 1)}
json.dump(payload, open(os.path.join(out, "payload.json"), "w"), sort_keys=True, indent=1, allow_nan=False)
json.dump(only_numbers, open(os.path.join(out, "numbers.json"), "w"), sort_keys=True, indent=1, allow_nan=False)
json.dump(summary, open(os.path.join(out, "summary.json"), "w"), sort_keys=True, indent=1)
print(json.dumps(summary, sort_keys=True))
sys.exit(0 if worlds_equal == len(recorded) else 1)
