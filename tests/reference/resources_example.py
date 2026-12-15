"""
The worked example of declarative resources (0.5.5; docs/api.md, docs/tutorial-scenarios.md) - invented,
non-clinical values. A heavy part must be repaired at a works, where a crane and a certified welder have to be
free AT THE SAME TIME (a joint requirement); trucks are shared; the part goes either directly to the works or via
an inspection yard with a stop. Which route is taken is a world parameter (`route`: 1 direct, 2 via the yard), so
both routes meet the same drawn world (occupancy, maintenance) - common random numbers.

    model() -> Model           the example, built with the Model API
    write(path)                its canonical spec as JSON - experiments/models/declared-resources.json,
                               which an experiment runs with no Python at all (scenario: model:...)
"""
import json
import sys

from planspiel.model import Model


def model() -> Model:
    M = Model("declared_resources", version="0.1.0", horizon_min=1440, subjects=5, arrival="(index - 1) * 20",
              params={"route": 1}, doc="invented example: repairs needing a crane and a certified welder together")
    M.baseline("weight_kg", "uniform(100, 1500)")
    M.facility("yard", place="yard", capabilities=["inspection"])
    M.facility("works", place="works", capabilities=["lifting", "welding"])
    M.pool("truck", units=2, occupied_until="uniform(0, 40)")
    M.pool("inspector", units=1, at="yard", provides=["inspection"], occupied_until="uniform(0, 30)")
    M.pool("crane", units=1, at="works", provides=["lifting"], occupied_until="uniform(0, 90)",
           blocks=[{"start": "120", "until": "180", "when": "bernoulli(0.3)"}])                # maintenance
    M.pool("welder", units=[{"certified_kg": 500}, {"certified_kg": 2000}], at="works", provides=["welding"],
           occupied_until="uniform(0, 60)")
    M.requirement("inspect", alternatives=[[{"capability": "inspection", "at": "yard", "minutes": "20"}]])
    M.requirement("repair", latest="240", alternatives=[[
        {"capability": "lifting", "at": "works", "minutes": "45"},
        {"capability": "welding", "at": "works", "minutes": "45", "where": "certified_kg >= weight_kg"}]])
    M.pathway("direct", origin="depot", on=["start"], when="route == 1",
              legs=[{"to": "works", "minutes": "70", "vehicle": "truck", "requirement": "repair"}])
    M.pathway("via_yard", origin="depot", on=["start"], when="route == 2",
              legs=[{"to": "yard", "minutes": "25", "vehicle": "truck", "stop": "30", "requirement": "inspect"},
                    {"to": "works", "minutes": "50", "requirement": "repair"}])
    M.outcome("ready", "realized('direct', 'ready') if route == 1 else realized('via_yard', 'ready')",
              kind="time", unit="min", better="lower")
    M.outcome("not_repaired", "realized('direct', 'failed') if route == 1 else realized('via_yard', 'failed')",
              kind="flag", better="lower")
    M.outcome("welding_from", "realized('direct', 'access@welding') if route == 1 else "
                              "realized('via_yard', 'access@welding')", kind="time", unit="min")
    return M


def write(path: str) -> None:
    with open(path, "w") as f:
        json.dump(model().spec(), f, indent=1, sort_keys=True)
        f.write("\n")


if __name__ == "__main__":
    write(sys.argv[1])
