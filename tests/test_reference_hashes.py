"""Every packaged scenario's worlds end exactly as recorded - a refactoring
must not change a course. An intended change regenerates the file
(tests/make_reference_hashes.py) in its own, explained commit."""
import json
import os

from make_reference_hashes import compute


def test_the_worlds_end_as_recorded():
    with open(os.path.join(os.path.dirname(__file__), "data", "reference_hashes.json")) as f:
        recorded = json.load(f)["hashes"]
    now = compute()
    assert set(now) == set(recorded)
    changed = sorted(k for k in now if now[k] != recorded[k])
    assert not changed, f"{len(changed)} worlds end differently, e.g. {changed[:5]}"
