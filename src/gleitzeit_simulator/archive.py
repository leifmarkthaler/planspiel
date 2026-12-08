"""
Write an experiment archive - the input of verify.py.

    write_archive(path, worlds, scenario_module="gleitzeit_simulator.scenarios.spondylodiscitis")

`worlds`: one dict per world, in any order -
    {"id": str, "label": str, "kind": "original" | "branch" | "continuation",
     "parent": None | {"world": id, "after_decision": n},
     "start_state": the state the world starts in,
     "steps": [(record, resulting_state), ...]}       # the RECORDED states
Snapshots are written once per distinct state (content-addressed: a
checkpoint shared by an original and its branches is one file). The archive
also carries verify.py, so it can be checked with nothing else installed.

Kernel only - no Gleitzeit import (runs are read in export.py).
"""
import json
import os
import shutil
from datetime import datetime, timezone
from typing import Dict, List

from .core import canonical, digest
from .identity import engine_identity
from .verify import FORMAT


def write_archive(path: str, worlds: List[Dict], scenario_module: str, note: str = "") -> Dict:
    os.makedirs(os.path.join(path, "states"), exist_ok=True)
    os.makedirs(os.path.join(path, "records"), exist_ok=True)
    written = set()

    def snapshot(state) -> str:
        h = digest(state)
        if h not in written:
            with open(os.path.join(path, "states", h.split(":", 1)[1] + ".json"), "wb") as f:
                f.write(canonical(state))
            written.add(h)
        return h

    manifest_worlds = []
    for w in worlds:
        start = snapshot(w["start_state"])
        records_file = f"records/{w['id']}.jsonl"
        final = start
        with open(os.path.join(path, records_file), "w") as f:
            for record, state in w["steps"]:
                final = snapshot(state)
                if final != record["resulting_state_hash"]:
                    raise ValueError(f"world {w['id']} decision {record['decision']}: the state given is not "
                                     f"the one the record names")
                f.write(json.dumps(record, sort_keys=True) + "\n")
        manifest_worlds.append({"id": w["id"], "label": w.get("label", w["id"]), "kind": w.get("kind", "original"),
                                "parent": w.get("parent"), "runs": w.get("runs", []),
                                "start_state": start, "final_state": final, "records": records_file,
                                "steps": len(w["steps"])})
    manifest = {"format": FORMAT, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "written_by": engine_identity(), "scenario_module": scenario_module, "note": note,
                "worlds": manifest_worlds, "states": len(written)}
    with open(os.path.join(path, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "verify.py"), os.path.join(path, "verify.py"))
    return manifest
