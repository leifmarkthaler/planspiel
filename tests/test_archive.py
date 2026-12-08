"""P0.4: an archived experiment verifies independently - and tampering is caught."""

import copy
import json
import os
import subprocess
import sys

import pytest

from gleitzeit_simulator import core
from gleitzeit_simulator.archive import write_archive
from gleitzeit_simulator.scenarios import spondylodiscitis as engine
from gleitzeit_simulator.scenarios.spondylodiscitis_policies import POLICIES
from gleitzeit_simulator.verify import verify

MODULE = "gleitzeit_simulator.scenarios.spondylodiscitis"


def recorded_run(state, policy, max_steps=200):
    """Run a world keeping every resulting state - what a recorded run holds."""
    observations, steps = engine.observations(state), []
    for _ in range(max_steps):
        if state["done"]:
            break
        state, observations, record = core.step(state, {p: POLICIES[policy](o) for p, o in observations.items()},
                                                engine)
        steps.append((record, state))
    return steps


@pytest.fixture
def archive(tmp_path):
    """An original (two patients arriving together) and two branches after decision 2."""
    start = engine.initial_state(5, patients=2, spacing_min=0)
    original = recorded_run(start, "mri_now")
    checkpoint = original[1][1]
    worlds = [{"id": "original", "kind": "original", "parent": None, "start_state": start, "steps": original}]
    for policy in ("mri_12h", "no_mri"):
        worlds.append({"id": policy, "kind": "branch", "parent": {"world": "original", "after_decision": 2},
                       "start_state": checkpoint, "steps": recorded_run(copy.deepcopy(checkpoint), policy)})
    path = str(tmp_path / "experiment")
    manifest = write_archive(path, worlds, MODULE)
    return path, manifest


def test_an_untouched_archive_verifies_at_both_levels(archive):
    path, manifest = archive
    result = verify(path, replay=True)
    assert result["verified"], result["failures"]
    assert result["checked"]["worlds"] == 3 and result["checked"]["replayed_steps"] == result["checked"]["records"]
    # the checkpoint is one snapshot, shared by the original and both branches
    starts = {w["id"]: w["start_state"] for w in manifest["worlds"]}
    assert starts["mri_12h"] == starts["no_mri"]


def test_level_one_needs_nothing_but_python(archive):
    """The verify.py inside the archive, run by a fresh interpreter that
    cannot import this package (isolated mode, cwd = the archive)."""
    path, _ = archive
    out = subprocess.run([sys.executable, "-I", "-c",
                          "import sys; sys.argv = ['verify.py', '.']; "
                          "import importlib.util as u; s = u.spec_from_file_location('v', 'verify.py'); "
                          "m = u.module_from_spec(s); s.loader.exec_module(m); "
                          "r = m.verify('.'); print(r['verified'], 'gleitzeit_simulator' in sys.modules, "
                          "'gleitzeit' in sys.modules)"],
                         cwd=path, capture_output=True, text=True, check=True)
    assert out.stdout.split() == ["True", "False", "False"]


def _first_state_file(path):
    return os.path.join(path, "states", sorted(os.listdir(os.path.join(path, "states")))[0])


@pytest.mark.parametrize("change", ["format", "value"])
def test_one_changed_byte_in_a_snapshot_is_caught(archive, change):
    """A changed value changes the hash; a byte that changes only the
    formatting does not - the file is then no longer canonical."""
    path, _ = archive
    f = _first_state_file(path)
    raw = open(f, "rb").read()
    if change == "format":
        changed = raw.replace(b'"clock":', b'"clock": ', 1)
    else:
        i = raw.index(b'"seq":') + len(b'"seq":')
        changed = raw[:i] + (b"9" if raw[i:i + 1] != b"9" else b"8") + raw[i + 1:]
    assert changed != raw and len(changed) - len(raw) in (0, 1)
    open(f, "wb").write(changed)
    result = verify(path)
    expected = "not in canonical form" if change == "format" else "hashes to"
    assert not result["verified"] and any(expected in x for x in result["failures"]), result["failures"]


def test_a_changed_action_is_caught(archive):
    path, _ = archive
    f = os.path.join(path, "records", "original.jsonl")
    lines = open(f).read().splitlines()
    record = json.loads(lines[3])
    pid = sorted(record["applied_actions"])[0]
    record["applied_actions"][pid] = {"action": "discharge"}
    lines[3] = json.dumps(record, sort_keys=True)
    open(f, "w").write("\n".join(lines) + "\n")
    result = verify(path)
    assert not result["verified"] and any("action hash" in x for x in result["failures"])


def test_a_changed_action_with_a_matching_hash_is_caught_by_replay(archive):
    """Someone who also fixes the action hash: integrity passes, replay does not."""
    path, _ = archive
    f = os.path.join(path, "records", "original.jsonl")
    lines = open(f).read().splitlines()
    record = json.loads(lines[3])
    pid = sorted(record["applied_actions"])[0]
    record["applied_actions"][pid] = {"action": "wait", "hours": 12}
    record["action_hash"] = core.digest(record["applied_actions"])
    lines[3] = json.dumps(record, sort_keys=True)
    open(f, "w").write("\n".join(lines) + "\n")
    assert verify(path)["verified"]                          # the integrity checks cannot see it
    result = verify(path, replay=True)
    assert not result["verified"] and any("replay gives" in x for x in result["failures"])


def test_a_missing_snapshot_is_caught(archive):
    path, _ = archive
    os.remove(_first_state_file(path))
    assert not verify(path)["verified"]


def test_a_branch_claiming_another_parent_state_is_caught(archive):
    path, _ = archive
    m = json.load(open(os.path.join(path, "manifest.json")))
    for w in m["worlds"]:
        if w["id"] == "no_mri":
            w["parent"]["after_decision"] = 3
    json.dump(m, open(os.path.join(path, "manifest.json"), "w"))
    result = verify(path)
    assert not result["verified"] and any("the parent's state after decision 3" in x for x in result["failures"])
