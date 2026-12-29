#!/usr/bin/env bash
# The live checks from a clean wheel of an exact commit (GB-5, 0.5.4):
#   ci/live-from-wheel.sh <commit> <work folder>
# Builds a wheel from a clean clone of <commit> (never a working tree), then in a throwaway container -
# python:3.11-slim pinned by digest, Gleitzeit 0.6.0 from PyPI (0.5.8 for 0.5.4), Redis and the API inside it, nothing published
# to the host - runs every live check of CI's live job that concerns 0.5.4's execution and records:
# the commit, the wheel's sha256, the image digest, the versions, and each check's output.
set -euo pipefail
commit=$1; work=$2
image=python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
repo=$(cd "$(dirname "$0")/.." && pwd)
rm -rf "$work"; mkdir -p "$work/dist" "$work/out"
git clone -q --no-local "$repo" "$work/src"
git -C "$work/src" checkout -q "$commit"
full=$(git -C "$work/src" rev-parse HEAD)
uv build --wheel -o "$work/dist" "$work/src" >/dev/null 2>&1
wheel=$(ls "$work/dist"/*.whl)
cat > "$work/inside.sh" <<'INSIDE'
set -u
apt-get update -qq >/dev/null && apt-get install -y -qq redis-server >/dev/null 2>&1
redis-server --daemonize yes --port 6379 >/dev/null
pip install -q "/dist/$(ls /dist)[studio]" gleitzeit==0.6.0 >/dev/null 2>&1
gleitzeit serve --api-port 8011 > /out/serve.log 2>&1 &
for i in $(seq 1 60); do python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8011/health')" 2>/dev/null && break; sleep 2; done
export GLEITZEIT_API_URL=http://127.0.0.1:8011
cp -r /work /tmp/work && cd /tmp/work
python -c "import gleitzeit, planspiel, platform; print('versions: gleitzeit', gleitzeit.__version__, '| planspiel', planspiel.__version__, '| python', platform.python_version())"
redis-server --version | cut -d' ' -f1-3
echo "== 1. Studio: a preview from snapshot through approval and Start, run in Gleitzeit"
python tests/live/check_studio_execution.py /out/studio-runs; echo "exit $?"
echo "== 2. The time limit: a real execution stopped while its runs are in Gleitzeit"
python tests/live/check_supervisor_timeout.py /out/supervisor-runs; echo "exit $?"
echo "== 3. fixed_policy_parameters in a real run's checks.json"
python -m planspiel.experiment experiments/ci-policy-parameters.yaml --out /out/ci-policy-parameters > /out/ga1.log 2>&1; echo "runner exit $?"
python tests/live/check_policy_parameters.py /out/ci-policy-parameters; echo "exit $?"
INSIDE
{
  echo "commit: $full"
  echo "wheel: $(basename "$wheel") sha256 $(shasum -a 256 "$wheel" | cut -d' ' -f1)"
  echo "image: $image"
  docker run --rm --name "planspiel-live-$(echo "$full" | cut -c1-8)" -v "$work/dist:/dist:ro" -v "$work/src:/work:ro" \
    -v "$work/out:/out" -v "$work/inside.sh:/inside.sh:ro" "$image" bash /inside.sh 2>&1 \
    | grep -v "debconf\|StarletteDeprecationWarning\|from starlette.testclient\|^\[notice\]"
} | tee "$work/live.txt"
