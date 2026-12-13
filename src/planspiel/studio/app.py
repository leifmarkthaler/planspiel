"""The Studio web application (FastAPI + Jinja2 + HTMX 2, all files vendored).

Read-only: only GET routes; result folders are found under the given roots and
addressed by an opaque id, never by a path from the URL. Worlds are loaded from
Gleitzeit with their runs verified (planspiel.dataset.load_worlds) and played
back by the kernel - Studio shows what the records say, it computes nothing."""
import os
from importlib import metadata
from typing import Callable, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markdown_it import MarkdownIt

from . import results

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL_HOSTS = ["127.0.0.1", "localhost", "::1", "[::1]", "testserver"]
HTMX = "vendor/htmx-2.0.11.min.js"

_md = MarkdownIt("commonmark", {"html": False}).enable("table")


def render_markdown(text: str, base: Optional[str] = None) -> str:
    """The runner's Markdown as HTML - raw HTML in it is escaped, not passed through.
    Relative links point at `base` (they were written for the repository's docs folder),
    or are dropped to plain text when there is no base."""
    tokens = _md.parse(text)
    for block in tokens:
        for t in block.children or []:
            if t.type == "link_open":
                href = t.attrGet("href") or ""
                if "://" not in href and not href.startswith(("/", "#", "mailto:")):
                    t.attrSet("href", f"{base.rstrip('/')}/{href}" if base else "#")
                if "://" in (t.attrGet("href") or ""):
                    t.attrSet("target", "_blank")
                    t.attrSet("rel", "noopener")
    return _md.renderer.render(tokens, _md.options, {})


def docs_url(path: str) -> str:
    """The repository's docs at this installation's version."""
    return f"https://github.com/leifmarkthaler/planspiel/tree/v{_version()}/{path}"


def gleitzeit_ui() -> str:
    """Gleitzeit's web UI (`gleitzeit serve` starts it on port 8004, the API on 8000)."""
    return (os.environ.get("GLEITZEIT_UI_URL") or "http://localhost:8004").rstrip("/")


def _version() -> str:
    try:
        return metadata.version("planspiel")
    except metadata.PackageNotFoundError:
        return "unknown"


STATES = ("verified", "pending", "unavailable", "not found", "mismatch")   # by severity, worst last
PENDING_WAIT_S = 20.0          # how long Studio waits for evidence still being sealed before saying "pending"


def _worst(states) -> str:
    return max(states, key=STATES.index) if states else "verified"


def load_world_from_gleitzeit(line: Dict) -> Dict:
    """A world's verification and - only when every source run verified - its
    start and steps, from Gleitzeit.

    Returns {"state", "sources": {run: {"state", "reason"}}, "world"}; state is
    one of STATES and the world is None unless state is "verified". Each run is
    read once first: a run this Gleitzeit does not have (a 404 - an experiment
    recorded by another Gleitzeit) is "not found" at once; Gleitzeit not
    answering is "unavailable". Then branch.verify_runs (graph and evidence
    against the seals), waiting at most PENDING_WAIT_S for evidence still being
    sealed ("pending" - try again later); a mismatch is "mismatch"."""
    import asyncio
    from planspiel import branch, dataset
    sources = {}
    for rid in line["runs"]:
        try:
            asyncio.run(branch.history(rid, False))
        except Exception as exc:              # noqa: BLE001 - shown on the page
            text = f"{type(exc).__name__}: {exc}"
            sources[rid] = {"state": "not found" if "404" in text else "unavailable",
                            "reason": f"could not be read from the Gleitzeit at {branch.API} - {text}"}
    if sources:
        for rid in line["runs"]:
            sources.setdefault(rid, {"state": "verified", "reason": None})
        return {"state": _worst([v["state"] for v in sources.values()]), "sources": sources, "world": None}
    checked = asyncio.run(branch.verify_runs(line["runs"], timeout_s=PENDING_WAIT_S))
    for rid, v in checked.items():
        if v.get("verified"):
            state = "verified"
        elif v.get("read_error"):
            state = "unavailable"
        elif not v["graph"]["verified"]:
            state = "mismatch"                # the history does not verify
        else:
            state = {"mismatch": "mismatch", "pending": "pending"}.get(v["evidence"]["status"], "unavailable")
        sources[rid] = {"state": state, "reason": branch.verification_problem(rid, v),
                        "evidence": v["evidence"].get("status"), "depth": v["evidence"].get("depth")}
    state = _worst([v["state"] for v in sources.values()])
    if state != "verified":
        return {"state": state, "sources": sources, "world": None}
    w = {"world_id": line["id"], "seed": line["config"]["seed"], "config": line["config"],
         "method": line["method"], "agent": line["agent"], "spec": line.get("spec"),
         "branch_of": line.get("parent"), "after_decision": line.get("after_decision"),
         "runs": line["runs"], "final_hash": line.get("final_hash")}
    return {"state": "verified", "sources": sources,
            "world": next(iter(dataset.load_worlds([w], verify_sources=True)))}


def play(module: str, start: Dict, steps: List[Dict]) -> Dict:
    """The kernel's playback, step by step, keeping each step's observations;
    the final hidden truth. Refused (with the reason) when the records were made
    by other engine code - a playback under other code is another experiment."""
    from planspiel import core, dataset, scenarios
    engine = scenarios.load(module)
    here = core.engine_identity()
    for record in steps:
        if not core.same_engine(record.get("engine"), here):
            return {"played": False, "reason": f"decision {record.get('decision')} was recorded by other "
                    "engine code than this installation - observations and hidden truth are not replayed"}
    state, seen = start, []
    for record in steps:
        state, observations, again = core.replay_step(state, record, engine)
        if again["resulting_state_hash"] != record["resulting_state_hash"]:
            return {"played": False, "reason": f"playback diverged at decision {record.get('decision')}"}

        seen.append(observations)
    return {"played": True, "observations": seen, "truth": dataset.truth_of(engine, state)}


def create_app(roots: List[str], world_loader: Optional[Callable[[Dict], Dict]] = None,
               host: Optional[str] = None) -> FastAPI:
    """`host`: the loopback address Studio listens on, if not one of LOCAL_HOSTS (e.g. 127.0.0.2);
    requests naming any other host are refused (protection against DNS rebinding)."""
    app = FastAPI(title="Planspiel Studio", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_HOSTS + ([host] if host else []))
    app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")
    templates = Jinja2Templates(directory=os.path.join(HERE, "templates"))
    templates.env.filters["markdown"] = render_markdown
    templates.env.globals.update(version=_version(), htmx=HTMX, gleitzeit=gleitzeit_ui, docs_url=docs_url)
    load_world = world_loader or load_world_from_gleitzeit
    roots = [os.path.realpath(r) for r in roots]

    def page(request: Request, name: str, **context) -> HTMLResponse:
        return templates.TemplateResponse(request, name, {"roots": roots, **context})

    def folder_of(key: str) -> str:
        folder = results.discover(roots).get(key)
        if folder is None:
            raise HTTPException(404, "no such experiment under the given folders")
        return folder

    @app.get("/", response_class=HTMLResponse)
    def experiments(request: Request):
        rows = [results.safe_overview(k, f) for k, f in results.discover(roots).items()]
        rows.sort(key=lambda r: r["modified"], reverse=True)
        return page(request, "experiments.html", rows=rows, nav="experiments")

    def read(key: str):
        """(experiment, None) or (overview line, problem) for a folder that cannot be read."""
        folder = folder_of(key)
        try:
            e = results.experiment(key, folder)
        except Exception:                      # noqa: BLE001 - the diagnostic page says why
            return None, results.safe_overview(key, folder)
        e["reports"] = reports_of(e)
        return e, None

    @app.get("/experiments/{key}", response_class=HTMLResponse)
    def experiment(request: Request, key: str):
        e, broken = read(key)
        if e is None:
            return page(request, "experiment_problem.html", r=broken, nav="experiments")
        return page(request, "experiment.html", e=e, nav="experiments")

    @app.get("/experiments/{key}/report/{mode}", response_class=HTMLResponse)
    def report(request: Request, key: str, mode: str):
        e, _ = read(key)
        if e is None or mode not in e["reports"]:
            raise HTTPException(404, "no such report")
        return page(request, "_report.html", e=e, mode=mode)

    def world_line(key: str, world_id: str):
        folder = folder_of(key)
        e = results.overview(key, folder)
        line = results.world(folder, world_id)
        if line is None:
            raise HTTPException(404, "no such world in this experiment")
        return e, line

    @app.get("/experiments/{key}/details/{world_id:path}", response_class=HTMLResponse)
    def world_details(request: Request, key: str, world_id: str):
        """The world's verification and steps - requested by the world page after it has loaded
        (HTMX), so the page shows a loading state while Gleitzeit is asked."""
        e, line = world_line(key, world_id)
        got, problem, played = None, None, None
        if not line.get("ok"):
            problem = f"this world is incomplete: {line.get('incomplete')}"
        else:
            try:
                got = load_world(line)
            except Exception as exc:          # noqa: BLE001 - shown on the page
                problem = f"{type(exc).__name__}: {exc}"
        w = None
        if got and got["state"] == "verified" and got["world"] is not None:
            steps = [record for _, record in got["world"]["steps"]]
            w = {**got["world"], "records": steps}
            module = (e["scenario"] or {}).get("module")
            try:
                played = play(module, w["start"], steps) if module else \
                    {"played": False, "reason": "the scenario module is not recorded"}
            except Exception as exc:          # noqa: BLE001
                played = {"played": False, "reason": f"{type(exc).__name__}: {exc}"}
        return page(request, "_world_details.html", e=e, line=line, got=got, w=w, problem=problem,
                    played=played)

    @app.get("/experiments/{key}/worlds/{world_id:path}", response_class=HTMLResponse)
    def world(request: Request, key: str, world_id: str):
        e, line = world_line(key, world_id)
        return page(request, "world.html", e=e, line=line, nav="experiments", pending_wait=PENDING_WAIT_S)

    @app.get("/scenarios", response_class=HTMLResponse)
    def scenario_list(request: Request):
        return page(request, "scenarios.html", rows=packaged_scenarios(), nav="scenarios")

    @app.get("/validation", response_class=HTMLResponse)
    def validation(request: Request):
        from planspiel import conditions
        table = conditions.load_table()
        return page(request, "validation.html", conditions=conditions.markdown(table),
                    sources=table.get("sources"), nav="validation")

    return app


REPORT_MODES = (("standard", False), ("educational", True))


def reports_of(e: Dict) -> Dict[str, Dict]:
    """{mode: {"text", "source"} or {"problem"}}: the saved report where the runner wrote one,
    else rendered from the saved checks.json by planspiel.report - the same numbers, warnings
    and classifications (the renderer says it is a later rendering); nothing recomputed."""
    out = {}
    for mode, educational in REPORT_MODES:
        if mode in e["reports"]:
            out[mode] = {"text": e["reports"][mode], "source": "saved by the experiment runner"}
            continue
        try:
            from planspiel import report
            from planspiel.identity import engine_identity
            out[mode] = {"text": report.render(e["summary"], educational=educational, renderer=engine_identity()),
                         "source": f"rendered from the saved checks.json by planspiel.report {_version()}"}
        except Exception as exc:              # noqa: BLE001 - an older summary the renderer cannot read
            out[mode] = {"problem": f"{type(exc).__name__}: {exc}"}
    return out


def packaged_scenarios() -> List[Dict]:
    """The scenarios shipped with Planspiel - what each declares about itself."""
    import importlib
    import pkgutil
    from planspiel import scenarios
    rows = []
    for info in pkgutil.iter_modules(scenarios.__path__):
        try:
            module = importlib.import_module(f"{scenarios.__name__}.{info.name}")
            if not hasattr(module, "SCENARIO") and not hasattr(module, "initial_state"):
                continue                       # a helper module (policies, shared code), not a scenario
            engine = scenarios.load(info.name)
        except Exception as exc:              # noqa: BLE001 - listed as unavailable, with the reason
            rows.append({"module": info.name, "error": f"{type(exc).__name__}: {exc}"})
            continue
        meta = getattr(engine, "SCENARIO", {}) or {}
        rows.append({"module": info.name, "name": meta.get("name"), "version": meta.get("version"),
                     "doc": (engine.__doc__ or "").strip(), "decides": getattr(engine, "DECIDES", True),
                     "policies": sorted(getattr(engine, "POLICIES", {}) or {}),
                     "roles": sorted(getattr(engine, "ROLES", {}) or {})})
    return rows
