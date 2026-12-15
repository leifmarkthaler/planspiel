"""D10 (0.5.5): the canonical specs and digests of Planspiel's own declarative models, recorded with the RELEASED
Planspiel 0.5.4 (run it in an environment where `planspiel` is the 0.5.4 wheel from PyPI): the packaged
declarative scenario, the test reference scenario, and the model files the CI experiments run. Each entry keeps
the spec as 0.5.4 produced it, so a later Planspiel must rebuild it (from_spec) to the same digest.

    PYTHONPATH=tests/reference <0.5.4 python> tests/make_model_digests.py > tests/data/model_digests-0.5.4.json
"""
import importlib
import json
import os
import sys

import planspiel
from planspiel import core

if planspiel.__version__ != "0.5.4":
    sys.exit(f"run with the released 0.5.4, not {planspiel.__version__}")
HERE = os.path.dirname(os.path.abspath(__file__))
out = {"planspiel": planspiel.__version__, "models": {}}
for name in ("planspiel.scenarios.declarative_reference", "exposure_reference"):
    m = importlib.import_module(name)
    out["models"][name] = {"digest": m.MODEL_DIGEST, "spec": m.MODEL}
for f in ("declared-threshold.json", "declared-treatment.json"):
    with open(os.path.join(HERE, "..", "experiments", "models", f)) as fh:
        spec = json.load(fh)
    out["models"][f"experiments/models/{f}"] = {"digest": core.digest(spec), "spec": spec}
json.dump(out, sys.stdout, indent=1, sort_keys=True)
sys.stdout.write("\n")
