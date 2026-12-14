#!/usr/bin/env bash
# The published package, tested as a user gets it - never the checkout's source.
#
# OPTIONAL, and the only part of Planspiel's checks that needs a package index: the regular
# suite (python -m pytest) runs without any network access. With restricted internet, point
# pip at a mirror (PIP_INDEX_URL, PIP_TRUSTED_HOST - pip reads them) and name the VERSION:
# without one it is looked up on pypi.org. Nothing here is required for local development.
#
#   ci/installed-check.sh pinned|latest [VERSION] [--live]
#
#   pinned   PyPI's planspiel==VERSION with exactly the dependencies it was released and tested
#            with (ci/constraints/VERSION.txt) - reproduces the released environment
#   latest   PyPI's planspiel==VERSION with the newest dependencies, Gleitzeit included -
#            detects upstream regressions between Planspiel releases
#   VERSION  default: the newest planspiel on PyPI
#   --live   also start `gleitzeit serve` from the installed environment (needs Redis at
#            REDIS_URL, default redis://localhost:6379) and run a live experiment with E6
#            evidence verification, a dataset export + download + check, and the tamper test
#
# The tests, experiments and docs come from the release's tag (git archive vVERSION), so the
# installed package is checked against its own tests. Run from a clone with the tags fetched.
set -euo pipefail

MODE="${1:?pinned or latest}"
VERSION="${2:-}"
LIVE=0
for a in "$@"; do [ "$a" = "--live" ] && LIVE=1; done
[ "$VERSION" = "--live" ] && VERSION=""

REPO="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-python3}"
if [ -z "$VERSION" ]; then
  VERSION="$("$PY" -c 'import json, urllib.request; print(json.load(urllib.request.urlopen("https://pypi.org/pypi/planspiel/json", timeout=15))["info"]["version"])' 2>/dev/null)" || {
    echo "pypi.org not reachable - name the version: ci/installed-check.sh $MODE <version> (and a mirror via PIP_INDEX_URL)"; exit 2; }
fi
git -C "$REPO" rev-parse -q --verify "refs/tags/v$VERSION" >/dev/null || {
  echo "no tag v$VERSION in this clone - fetch the tags (git fetch --tags) or name a version that has one"; exit 2; }
WORK="${WORK:-$(mktemp -d)}"
echo "== planspiel $VERSION ($MODE) in $WORK"

# the release's own tests - outside the checkout, so nothing can import the checkout's src/
mkdir -p "$WORK/check"
# pyproject.toml: some tests read the release's own metadata (0.5.4's dependency floor); an older tag without
# such a test simply carries it along
git -C "$REPO" archive "v$VERSION" tests independent docs experiments README.md CHANGELOG.md pyproject.toml \
  | tar -x -C "$WORK/check"
printf '[pytest]\ntestpaths = tests\n' > "$WORK/check/pytest.ini"

"$PY" -m venv "$WORK/venv"
VPY="$WORK/venv/bin/python"
"$VPY" -m pip install -q --upgrade pip
SPEC="planspiel[test,leakage,dataset]==$VERSION"
if [ "$MODE" = "pinned" ]; then
  C="$REPO/ci/constraints/$VERSION.txt"
  [ -f "$C" ] || { echo "no $C - record the release environment for $VERSION (see the file for 0.5.0)"; exit 1; }
  "$VPY" -m pip install -q --no-cache-dir "$SPEC" -c "$C"
elif [ "$MODE" = "latest" ]; then
  "$VPY" -m pip install -q --no-cache-dir --upgrade "$SPEC"
else
  echo "mode: pinned or latest"; exit 2
fi

cd "$WORK/check"
"$VPY" - "$WORK/venv" "$REPO" <<'EOF'
import sys, os, planspiel, gleitzeit
venv, repo = (os.path.realpath(p) for p in sys.argv[1:3])
where = os.path.realpath(planspiel.__file__)
print(f"planspiel {planspiel.__version__} from {where}; gleitzeit {gleitzeit.__version__}")
if not where.startswith(venv) or where.startswith(repo):
    sys.exit(f"planspiel imported from {where} - not the installed package")
EOF
"$VPY" -m pip freeze > "$WORK/environment.txt"

"$VPY" -m pytest -q -p no:cacheprovider

if [ "$LIVE" = 1 ]; then
  export PATH="$WORK/venv/bin:$PATH"
  export HOME="$WORK/home" && mkdir -p "$HOME"           # Gleitzeit's state for this check only
  export REDIS_URL="${REDIS_URL:-redis://localhost:6379}"
  gleitzeit serve --no-ui > "$WORK/serve.log" 2>&1 &
  SERVE=$!
  trap 'kill $SERVE 2>/dev/null || true' EXIT
  for i in $(seq 1 60); do
    "$VPY" -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" 2>/dev/null && break
    sleep 2
  done
  "$VPY" -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || { cat "$WORK/serve.log"; exit 1; }
  # representative: branches, replay vs fresh rerun, the closed-form oracle, E6 on every run
  "$VPY" -m planspiel.experiment experiments/ci-declarative.yaml --out "$WORK/out/declarative"
  "$VPY" -m planspiel.experiment experiments/ci-dataset.yaml --out "$WORK/out/dataset"
  "$VPY" -m planspiel.dataset export "$WORK/out/dataset" --split 0.5,0.25,0.25 > "$WORK/export.json"
  run="$("$VPY" -c "import json, sys; print(json.load(open(sys.argv[1]))['run'])" "$WORK/export.json")"
  "$VPY" -m planspiel.dataset download "$run" --to "$WORK/data"
  "$VPY" tests/live/check_dataset.py "$WORK/data"
  "$VPY" tests/live/check_evidence.py                 # E6 rejects a sealed record changed behind an intact graph
fi
echo "== passed: planspiel $VERSION ($MODE)$([ $LIVE = 1 ] && echo ', live')"
