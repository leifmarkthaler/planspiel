# Studio fixtures regenerated (0.5.4, Group A)

`tests/data/studio/ci-dataset-054` is the `experiments/ci-dataset.yaml` experiment, run with the corrected
engine through a real Gleitzeit. The Studio tests use it. `tests/data/studio/ci-dataset-052` (Planspiel 0.5.2,
horizon contract 1) stays **unchanged** as the compatibility case (`tests/test_legacy_fixture.py`).

## Provenance

| | |
|---|---|
| Generating commit | `c274a38` (Group A's last code commit). Wheel built from a clean clone of that commit |
| Planspiel wheel | `planspiel-0.5.4-py3-none-any.whl`, sha256 `c5ffa73f4b886501b196e674beda1b89b41d527b11661a5cda5b03416c319b2a` |
| Recorded engine | version 0.5.4, `horizon_contract` 2, `simulation_digest` `sha256:0d31d11fb6acfe31b8d8b12d82a1909b2adf305f22bb5271ce1786618e58eb1a` (equal to the candidate's), `analysis_digest` `sha256:c3538124f9ceb7d974a6574439062fff80f2d8c740a5c590e9ee84ad681ab633` |
| Gleitzeit | 0.5.8 from PyPI (`gleitzeit==0.5.8`) |
| Image | `python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34` (python:3.11-slim); Python 3.11.18 |
| Redis | inside the container: Debian's redis-server 8.0.2 |
| Isolation | a throwaway container (`--rm`) with nothing published to the host. Gleitzeit's API was on 8011 inside it. The owner's Gleitzeit (:8000) and Redis (:6379) were never contacted |
| Result | runner exit 0; 6 worlds, 6 complete, 54 Gleitzeit runs, every check passed; 18 lines in `runs.jsonl` (originals and branches) |

## Procedure

Run on the host:

```sh
git clone --no-local <repo> src && git -C src checkout c274a38
uv build --wheel -o dist src
docker run --rm -v dist:/dist:ro -v src:/work:ro -v out:/out -v inside.sh:/inside.sh:ro \
  python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34 bash /inside.sh
cp out/ci-dataset/{checks.json,experiment.yaml,runs.jsonl,summary.md} tests/data/studio/ci-dataset-054/
```

`inside.sh`:

```sh
set -e
apt-get update -qq >/dev/null && apt-get install -y -qq redis-server >/dev/null
redis-server --daemonize yes --port 6379 >/dev/null
pip install -q /dist/planspiel-0.5.4-py3-none-any.whl gleitzeit==0.5.8 2>&1 | tail -1
gleitzeit serve --api-port 8011 > /out/serve.log 2>&1 &
for i in $(seq 1 60); do python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8011/health')" 2>/dev/null && break; sleep 2; done
cd /work && GLEITZEIT_API_URL=http://127.0.0.1:8011 python -m planspiel.experiment experiments/ci-dataset.yaml --out /out/ci-dataset > /out/runner.log 2>&1
echo "runner exit $?"
python -c "import gleitzeit, planspiel, platform; print('gleitzeit', gleitzeit.__version__, 'planspiel', planspiel.__version__, 'python', platform.python_version())" > /out/versions.txt
redis-server --version >> /out/versions.txt
pip freeze > /out/pip-freeze.txt
```

## Dependency versions in the container (`pip freeze`)

```
aiohappyeyeballs==2.7.1
aiohttp==3.14.5
aiosignal==1.4.0
annotated-doc==0.0.7
annotated-types==0.8.0
anyio==4.16.0
attrs==26.1.0
certifi==2026.11.20
click==8.5.1
fastapi==0.168.0
frozenlist==1.8.0
gleitzeit==0.5.8
h11==0.16.0
httpcore==1.0.9
httptools==0.9.0
httpx==0.29.0
idna==3.22
Jinja2==3.1.6
jsonpath-ng==1.17.0
jsonschema==4.26.0
jsonschema-specifications==2025.9.1
markdown-it-py==4.3.0
MarkupSafe==3.0.4
mdurl==0.1.2
multidict==7.2.1
opentelemetry-api==1.45.3
packaging==26.4
planspiel @ file:///dist/planspiel-0.5.4-py3-none-any.whl#sha256=c5ffa73f4b886501b196e674beda1b89b41d527b11661a5cda5b03416c319b2a
propcache==0.5.4
psutil==7.2.2
pydantic==2.14.4
pydantic_core==2.50.5
Pygments==2.21.0
python-dotenv==1.2.4
python-multipart==0.0.34
PyYAML==6.0.4
redis==8.2.0
referencing==0.37.0
rich==15.0.0
rpds-py==2026.9.1
simpleeval==1.0.8
starlette==1.10.0
typing-inspection==0.4.5
typing_extensions==4.16.0
uvicorn==0.56.0
uvloop==0.24.0
watchfiles==1.3.0
websockets==17.4
yarl==1.25.1
```
