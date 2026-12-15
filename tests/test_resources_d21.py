"""0.5.5 D21: every new option (D17-D31 and the no-lookahead flags) is backward compatible and canonical - its default
is not written into the spec (a model without the options keeps its spec and digest: D10's fixture, the worked
example), and a model using all of them round-trips through JSON (spec, digest, from_spec) and is checked."""
import json
import os

from planspiel import core, geo
from planspiel.model import Model

HERE = os.path.dirname(os.path.abspath(__file__))
TOY = geo.region_ref(geo.load_region("toy"))["digest"]
NEW_KEYS = {"base", "returns", "calendar", "observable", "announced", "interrupts", "choose", "unavailable",
            "retry_every", "retries", "priority", "hold", "offset", "sequence", "divert", "return", "demand",
            "calendars", "local_weather"}


def keys(x):
    if isinstance(x, dict):
        return set(x) | set().union(*[keys(v) for v in x.values()])
    if isinstance(x, list):
        return set().union(*[keys(v) for v in x]) if x else set()
    return set()


def everything():
    M = Model("everything", "0.1", horizon_min=3000, subjects=2, params={"route": 1})
    M.region(name="toy", digest=TOY, clock0=600)
    M.weather(every=60, wind_ms="5", visibility_km="30")
    M.weather(every=60, wind_ms="uniform(0, 10)", visibility_km="30", area="coast", places=["kleinfeld"])
    M.baseline("severity", "index")
    M.event("discharge", at="300")
    M.calendar("days", open=[{"days": [0, 1, 2, 3, 4], "from": 420, "until": 1260}], weekday0=2)
    M.facility("klinikum", place="altstadt", capabilities=["surgery", "anaesthesia", "bed"], calendar="days")
    M.facility("kreisklinik", place="kleinfeld", capabilities=["bed"])
    M.pool("ambulance", units=2, base="kleinfeld", returns="base")
    M.pool("or_room", units=[{"min_age": 0}, {"min_age": 6}], at="klinikum", provides=["surgery"],
           blocks=[{"start": "500", "until": "560", "when": None, "announced": False, "interrupts": True}],
           observable="release")
    M.pool("anaesthetist", units=1, at="klinikum", provides=["anaesthesia"], observable="status")
    M.pool("ward", units=2, at="klinikum", provides=["bed"])
    M.pool("ward_k", units=1, at="kreisklinik", provides=["bed"])
    M.requirement("operate", choose="earliest", unavailable="wait", retry_every="15", retries=3, latest="120",
                  priority="severity", alternatives=[[{"capability": "surgery", "at": "klinikum", "minutes": "60"},
                                                      {"pool": "anaesthetist", "minutes": "75", "offset": "-15"}]])
    M.requirement("admit", alternatives=[[{"capability": "bed", "at": "klinikum", "hold": "discharge"}]], latest="0",
                  unavailable="abort")
    M.requirement("admit_k", alternatives=[[{"pool": "ward_k", "minutes": "240"}]])
    M.demand("others", needs=[{"capability": "bed", "at": "klinikum", "minutes": "180"}],
             interarrival="exponential(120)", start="30", until="1000", latest="60")
    M.pathway("go", origin="kleinfeld", on=["start"], legs=[
        {"to": "klinikum", "mode": "ambulance", "vehicle": "ambulance", "return": "base",
         "sequence": [{"requirement": "operate"}, {"requirement": "admit", "after": "end", "minutes": "10"}]}])
    M.pathway("bed_only", origin="kleinfeld", legs=[
        {"to": "klinikum", "mode": "ambulance", "requirement": "admit",
         "divert": [{"to": "kreisklinik", "mode": "ambulance", "requirement": "admit_k"}]}])
    M.outcome("ready", "realized('go', 'ready')", kind="time")
    return M


def test_d21_a_model_using_every_option_is_canonical_and_valid():
    M = everything()
    assert M.problems() == []
    spec = json.loads(json.dumps(M.spec()))
    assert NEW_KEYS <= keys(spec)                                    # every option is in the spec
    again = Model.from_spec(spec)
    assert again.spec() == M.spec() and again.digest() == M.digest()
    assert core.digest(spec) == M.digest()


def test_d21_defaults_are_not_written_into_the_spec():
    """The worked example of the first 0.5.5 candidate uses none of the options: no new key anywhere, and its JSON model
    (unchanged since then) is still the model the example builds; D10's fixture stays as recorded with 0.5.4."""
    with open(os.path.join(HERE, "..", "experiments", "models", "declared-resources.json")) as f:
        example = json.load(f)
    assert not (NEW_KEYS & keys(example))
    assert Model.from_spec(example).digest() == core.digest(example)
    with open(os.path.join(HERE, "data", "model_digests-0.5.4.json")) as f:
        for name, m in json.load(f)["models"].items():
            assert Model.from_spec(m["spec"]).digest() == m["digest"], name


def test_d21_the_combined_model_runs_and_keeps_the_kernels_invariants():
    import sys
    import types
    from planspiel import resources
    from planspiel.model import compile_into
    mod = types.ModuleType("_test_d21_everything")
    sys.modules["_test_d21_everything"] = mod
    compile_into(mod.__dict__, everything())
    for seed in range(6):
        final, records = core.run(mod.initial_state(seed), {"dispatcher": lambda o: {}}, mod)
        assert final["done"]
        for name, pool in final["resources"].items():
            assert resources.problems(pool) == [], (seed, name)
        assert resources.history_problems(mod.initial_state(seed), records) == [], seed


def test_d21_the_ci_model_file_is_this_combined_model():
    """experiments/models/declared-resources-all.json - CI's scenario checks (temporal integrity, no leak, ...) run on
    it; regenerate it when everything() changes."""
    with open(os.path.join(HERE, "..", "experiments", "models", "declared-resources-all.json")) as f:
        assert json.load(f) == json.loads(json.dumps(everything().spec()))
