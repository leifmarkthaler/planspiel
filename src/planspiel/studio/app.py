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


def load_world_from_gleitzeit(line: Dict) -> Dict:
    """A world's start and steps from Gleitzeit, every source run verified.

    Each run is read once first: a run this Gleitzeit does not have (a 404, an
    experiment recorded by another Gleitzeit) fails at once - load_worlds would
    keep asking for up to SOURCE_EVIDENCE_TIMEOUT_S, as it does for evidence
    still pending."""
    import asyncio
    from planspiel import branch, dataset
    for rid in line["runs"]:
        try:
            asyncio.run(branch.history(rid, False))
        except Exception as exc:              # noqa: BLE001 - shown on the page
            raise LookupError(f"run {rid} could not be read from the Gleitzeit at {branch.API} - "
                              f"{type(exc).__name__}: {exc}") from None
    w = {"world_id": line["id"], "seed": line["config"]["seed"], "config": line["config"],
         "method": line["method"], "agent": line["agent"], "spec": line.get("spec"),
         "branch_of": line.get("parent"), "after_decision": line.get("after_decision"),
         "runs": line["runs"], "final_hash": line.get("final_hash")}
    return next(iter(dataset.load_worlds([w], verify_sources=True)))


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
        rows = [results.overview(k, f) for k, f in results.discover(roots).items()]
        rows.sort(key=lambda r: r["modified"], reverse=True)
        return page(request, "experiments.html", rows=rows, nav="experiments")

    @app.get("/experiments/{key}", response_class=HTMLResponse)
    def experiment(request: Request, key: str):
        return page(request, "experiment.html", e=results.experiment(key, folder_of(key)), nav="experiments")

    @app.get("/experiments/{key}/report/{mode}", response_class=HTMLResponse)
    def report(request: Request, key: str, mode: str):
        e = results.experiment(key, folder_of(key))
        if mode not in e["reports"]:
            raise HTTPException(404, "no such report")
        return page(request, "_report.html", e=e, mode=mode)

    @app.get("/experiments/{key}/worlds/{world_id:path}", response_class=HTMLResponse)
    def world(request: Request, key: str, world_id: str):
        folder = folder_of(key)
        e = results.overview(key, folder)
        line = results.world(folder, world_id)
        if line is None:
            raise HTTPException(404, "no such world in this experiment")
        loaded, problem, played = None, None, None
        if not line.get("ok"):
            problem = f"this world is incomplete: {line.get('incomplete')}"
        else:
            try:
                loaded = load_world(line)
            except Exception as exc:          # Gleitzeit unreachable, a run that does not verify, ...
                problem = f"{type(exc).__name__}: {exc}"
        if loaded is not None:
            steps = [record for _, record in loaded["steps"]]
            loaded = {**loaded, "records": steps}
            module = (e["scenario"] or {}).get("module")
            try:
                played = play(module, loaded["start"], steps) if module else \
                    {"played": False, "reason": "the scenario module is not recorded"}
            except Exception as exc:
                played = {"played": False, "reason": f"{type(exc).__name__}: {exc}"}
        return page(request, "world.html", e=e, line=line, w=loaded, problem=problem, played=played,
                    nav="experiments")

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


def packaged_scenarios() -> List[Dict]:
    """The scenarios shipped with Planspiel - what each declares about itself."""
    import pkgutil
    from planspiel import scenarios
    rows = []
    for info in pkgutil.iter_modules(scenarios.__path__):
        try:
            engine = scenarios.load(info.name)
        except Exception:
            continue
        meta = getattr(engine, "SCENARIO", {}) or {}
        rows.append({"module": info.name, "name": meta.get("name"), "version": meta.get("version"),
                     "doc": (engine.__doc__ or "").strip(), "decides": getattr(engine, "DECIDES", True),
                     "policies": sorted(getattr(engine, "POLICIES", {}) or {}),
                     "roles": sorted(getattr(engine, "ROLES", {}) or {})})
    return rows
