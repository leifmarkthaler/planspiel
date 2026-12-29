"""The Studio web application (FastAPI + Jinja2 + HTMX 2, all files vendored).

Results are read-only: result folders are found under the given roots and addressed by an opaque
id, never by a path from the URL. Worlds are loaded from Gleitzeit with their runs verified
(planspiel.dataset.load_worlds) and replayed by the kernel only to inspect them, every step checked
against its hash. Drafts are written in Studio's own workspace; anything new runs in Gleitzeit
(execution.py: snapshot -> approval -> start, each an explicit POST) - Studio computes no results."""
import os
import time
from typing import Callable, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markdown_it import MarkdownIt

from . import results

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL_HOSTS = ["127.0.0.1", "localhost", "::1", "[::1]"]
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
                external = "://" in href or href.startswith("//")         # //host/path: another site too
                if not external and not href.startswith(("/", "#", "mailto:")):
                    t.attrSet("href", f"{base.rstrip('/')}/{href}" if base else "#")
                if external or "://" in (t.attrGet("href") or ""):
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
    """The version of the code that runs (as the engine identity records it) - not the installed
    distribution's metadata, which an editable install can leave behind at an older version."""
    from planspiel import __version__
    return __version__


STATES = ("verified", "not checked", "pending", "unavailable", "not found", "mismatch")   # worst last
PENDING_WAIT_S = 20.0          # how long Studio waits for evidence still being sealed
LOAD_LIMIT_S = 60.0            # the bound on the whole load: reading, verifying, waiting, the steps


def _worst(states) -> str:
    return max(states, key=STATES.index) if states else "verified"


def _state_of(rid: str, v: Dict) -> Dict:
    """One run's verification result (branch.history / verify_runs) as a Studio state."""
    from planspiel import branch
    if v.get("verified"):
        state = "verified"
    elif v.get("read_error"):
        state = "unavailable"
    elif not v["graph"]["verified"]:
        state = "mismatch"                     # the history does not verify
    else:
        state = {"mismatch": "mismatch", "pending": "pending"}.get(v["evidence"]["status"], "unavailable")
    return {"state": state, "reason": branch.verification_problem(rid, v),
            "evidence": v["evidence"].get("status"), "depth": v["evidence"].get("depth")}


async def _load(line: Dict, sources: Dict) -> Optional[Dict]:
    import asyncio
    from planspiel import branch, dataset
    runs = dataset.runs_of(line)                       # a checkpoint branch: its original's inherited runs too

    async def first(rid):
        """Read and verified against the seals, once; the result is kept as soon as it is in, so a
        run checked before the load's bound is reached keeps its state when another times out."""
        try:
            answer = await branch.history(rid, False)
        except Exception as exc:                          # noqa: BLE001 - shown per run
            text = f"{type(exc).__name__}: {exc}"
            status = getattr(exc, "status", None)               # aiohttp's ClientResponseError
            sources[rid] = {"state": "not found" if status == 404 else "unavailable",
                            "reason": f"could not be read from the Gleitzeit at {branch.API} - {text}"}
            return
        sources[rid] = _state_of(rid, answer)

    await asyncio.gather(*(first(r) for r in runs))
    pending = [r for r in runs if sources[r]["state"] == "pending"]
    if pending and all(sources[r]["state"] in ("verified", "pending") for r in runs):
        # only evidence still being sealed stands between the world and its display: wait for it
        for rid, v in (await branch.verify_runs(pending, timeout_s=PENDING_WAIT_S)).items():
            sources[rid] = _state_of(rid, v)
    if _worst([v["state"] for v in sources.values()]) != "verified":
        return None
    inherited = line.get("inherited") or {}
    own = [r for r in runs if r not in (inherited.get("runs") or [])]
    results = [(rid, await branch.task_results(rid)) for rid in runs]
    try:
        start, steps = dataset.assemble(results[:len(runs) - len(own)], inherited.get("through_decision"),
                                        results[len(runs) - len(own):])
    except dataset.ExportError as exc:       # a prefix that is not this branch's own: not shown as verified
        for rid in runs:
            sources[rid] = {**sources[rid], "state": "mismatch", "reason": str(exc)}
        return None
    problem = binding_problem(line, start, [r for _, r in steps])
    if problem:
        for rid in runs:
            sources[rid] = {**sources[rid], "state": "mismatch", "reason": problem}
        return None
    return {"start": start, "steps": steps}


RECORD_FIELDS = ("decision", "clock", "decided", "proposed_actions", "applied_actions", "previous_state_hash",
                 "resulting_state_hash")


def record_problem(records: List[Dict]) -> Optional[str]:
    """Why records cannot be shown - a field the world page needs is missing (an older or other
    format) - or None."""
    for i, r in enumerate(records):
        missing = [f for f in RECORD_FIELDS if f not in r] if isinstance(r, dict) else list(RECORD_FIELDS)
        if missing:
            return (f"step {i + 1}'s record lacks {', '.join(missing)} - a record format this Studio does not "
                    "read; nothing of the world is shown")
    return None


def unbound(line: Dict) -> List[str]:
    """The hashes runs.jsonl lacks for this world - the records could not be bound to them."""
    return [k for k in ("start_hash", "final_hash") if not line.get(k)]


def binding_problem(line: Dict, start: Dict, records: List[Dict]) -> Optional[str]:
    """The records read after verification bound to the experiment's own record (runs.jsonl,
    written when the experiment ran): the start state has the recorded start hash, every step
    continues the one before, the last ends in the recorded final hash. Closes the window between
    Gleitzeit's verification and the separate reading of the results; kernel playback (play)
    then reproduces every step's hash where the engine code is the same."""
    from planspiel import core
    if line.get("start_hash") and core.digest(start) != line["start_hash"]:
        return "the start state read from Gleitzeit is not the one the experiment recorded"
    previous = core.digest(start)
    for record in records:
        if record.get("previous_state_hash") != previous:
            return f"decision {record.get('decision')} does not continue the step before it"
        previous = record.get("resulting_state_hash")
    if line.get("final_hash") and previous != line["final_hash"]:
        return "the steps read from Gleitzeit do not end in the final state the experiment recorded"
    return None


def load_world_from_gleitzeit(line: Dict) -> Dict:
    """A world's verification and - only when every source run verified - its
    start and steps, from Gleitzeit.

    Returns {"state", "sources": {run: {"state", "reason"}}, "world", "reason"};
    state is one of STATES, the world is None unless every run is verified.
    Every run is read once and verified against its seals (branch.history - what
    load_worlds does, done once here): a run this Gleitzeit does not have (404)
    is "not found", one it cannot be asked about "unavailable", a history or
    evidence that does not match its seal "mismatch". Evidence still being
    sealed is waited for up to PENDING_WAIT_S ("pending" after that - retry
    later), and only when nothing else stands in the way. The whole load is
    bounded by LOAD_LIMIT_S; a run not answered by then is "not checked". The
    steps are then read with the same functions load_worlds uses
    (branch.task_results, dataset.steps_from_results)."""
    import asyncio
    from planspiel import dataset
    sources = {rid: {"state": "not checked", "reason": None} for rid in dataset.runs_of(line)}
    reason = None
    try:
        world = asyncio.run(asyncio.wait_for(_load(line, sources), LOAD_LIMIT_S))
    except (asyncio.TimeoutError, TimeoutError):
        world, reason = None, f"Gleitzeit did not answer completely within {LOAD_LIMIT_S:g} s"
    states = [v["state"] for v in sources.values()]
    state = _worst(states)
    if world is None and state == "verified":
        state = "unavailable"                  # every run verified, but the steps were not read in time
    if world is None and state == "not checked":
        state = "unavailable"
    return {"state": state, "sources": sources, "world": world, "reason": reason, "unbound": unbound(line)}


PACKAGED = "planspiel.scenarios."


def allowed_module(module: str, allowed: Optional[List[str]] = None) -> bool:
    """Playback runs scenario code: only Planspiel's packaged scenarios, unless the person who
    started Studio named the module (--scenario-module) - a result folder never chooses what is
    imported."""
    return module.startswith(PACKAGED) or module in (allowed or [])


def play(module, start: Dict, steps: List[Dict], allowed: Optional[List[str]] = None) -> Dict:
    """The kernel's playback, step by step, keeping each step's observations;
    the final hidden truth. Refused (with the reason) when the records were made
    by other engine code - a playback under other code is another experiment -
    and when the scenario module is not allowed (allowed_module): it is not imported."""
    from planspiel import core, dataset, scenarios
    if isinstance(module, dict):            # a carried declarative model: compiled from data, no code runs
        engine = scenarios.load(module)
        module = engine.__name__
    elif not allowed_module(module, allowed):
        return {"played": False, "reason": f"scenario module {module} not allowed - Studio replays Planspiel's "
                "packaged scenarios; start it with --scenario-module " + module + " to replay this one"}
    else:
        engine = scenarios.load(module)
    here = core.engine_identity()
    from planspiel.identity import horizon_contract
    for record in steps:
        if horizon_contract(record.get("engine")) != horizon_contract(here):
            return {"played": False, "reason": f"decision {record.get('decision')} was recorded under the legacy "
                    "horizon semantics (contract 1, Planspiel 0.5.3 and earlier) - not replayed under contract "
                    f"{horizon_contract(here)}; observations and hidden truth are not shown (CHANGELOG 0.5.4)"}
        if not core.same_engine(record.get("engine"), here):
            return {"played": False, "reason": f"decision {record.get('decision')} was recorded by other "
                    "engine code than this installation - observations and hidden truth are not replayed"}
    # replay, not rerun: the recorded actions again, every step checked -
    # its resulting state hash and its observations' hashes against the record; any divergence refuses
    # the whole replay. Nothing is written; no branch, no intervention.
    state, after = start, []
    for record in steps:
        state, observations, again = core.replay_step(state, record, engine)
        if again["resulting_state_hash"] != record["resulting_state_hash"]:
            return {"played": False, "reason": f"replay diverged at decision {record.get('decision')} "
                    "(its resulting state hash) - nothing of the replay is shown"}
        recorded = record.get("observation_hashes")
        if recorded is None or {k: core.digest(o) for k, o in observations.items()} != recorded:
            return {"played": False, "reason": f"replay diverged at decision {record.get('decision')} "
                    "(its observations' hashes) - nothing of the replay is shown"}
        after.append(observations)
    # what each decision was made on: decision 1 on the start state's observations (the start state is
    # bound to runs.jsonl's start_hash), decision n on those after step n - 1 (checked against its record)
    before = [{k: engine.observe(start, k) for k in start["pending"]}] + after[:-1]
    return {"played": True, "observations": before, "verified_by": ["start"] + [r.get("decision") for r in steps[:-1]],
            "truth": dataset.truth_of(engine, state)}


def create_app(roots: List[str], world_loader: Optional[Callable[[Dict], Dict]] = None,
               host: Optional[str] = None, scenario_modules: Optional[List[str]] = None,
               token: Optional[str] = None, workspace: Optional[str] = None, results_dir: Optional[str] = None,
               launcher: Optional[Callable] = None) -> FastAPI:
    """`host`: the loopback address Studio listens on, if not one of LOCAL_HOSTS (e.g. 127.0.0.2);
    requests naming any other host are refused (protection against DNS rebinding).
    `scenario_modules`: modules besides the packaged scenarios that playback may import.
    `token`: the access token - by default Gleitzeit's own (studio/access.py); without one Studio does
    not start."""
    app = FastAPI(title="Planspiel Studio", docs_url=None, redoc_url=None, openapi_url=None)
    from urllib.parse import quote
    from .access import CSRF_HEADER, SAFE_METHODS, SESSION_COOKIE, Access, NoToken, gleitzeit_token, same_origin
    if token is None:
        token, where = gleitzeit_token()
        if not token:
            raise NoToken(f"no Gleitzeit token ({where}, or GLEITZEIT_API_TOKEN): Studio uses Gleitzeit's single "
                          "token - start `gleitzeit serve` once, or set GLEITZEIT_API_TOKEN")
    access = Access(token)
    public = ("/login", "/static/")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        """A session for every page; for anything that changes something, Studio's own origin and the
        session's CSRF token (the Gleitzeit UI's model, plus the token)."""
        path = request.url.path
        sid = access.session(request.cookies.get(SESSION_COOKIE))
        unsafe = request.method not in SAFE_METHODS
        if unsafe and not same_origin(request.headers):
            return JSONResponse(status_code=403, content={"detail": "cross-site request refused"})
        if not path.startswith(public):
            if sid is None:
                if request.method == "GET" and not request.headers.get("hx-request"):
                    return RedirectResponse(url=f"/login?next={quote(str(request.url.path))}", status_code=303)
                return JSONResponse(status_code=401, content={"detail": "not logged in"})
            if unsafe and not access.csrf_ok(sid, request.headers.get(CSRF_HEADER)):
                return JSONResponse(status_code=403, content={"detail": "missing or wrong CSRF token"})
        request.state.csrf = access.csrf(sid) if sid else ""
        return await call_next(request)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_HOSTS + ([host] if host else []))
    allowed = list(scenario_modules or [])
    from .workspace import Workspace, default_workspace
    ws = Workspace(workspace or default_workspace())
    app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")
    templates = Jinja2Templates(directory=os.path.join(HERE, "templates"))
    templates.env.filters["markdown"] = render_markdown
    from planspiel.stats import FEW_SEEDS
    from . import plots, timeline
    templates.env.globals.update(version=_version(), htmx=HTMX, gleitzeit=gleitzeit_ui, docs_url=docs_url,
                                 scenario_label=scenario_label, badge_class=results.badge_class,
                                 comparison_sets=plots.comparison_sets, outcomes=plots.outcomes, few_seeds=FEW_SEEDS,
                                 timeline=timeline.build)
    load_world = world_loader or load_world_from_gleitzeit
    roots = [os.path.realpath(r) for r in roots]

    def page(request: Request, name: str, **context) -> HTMLResponse:
        return templates.TemplateResponse(request, name, {"roots": roots,
                                                          "csrf": getattr(request.state, "csrf", ""), **context})

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request, next: str = "/", error: str = ""):
        return page(request, "login.html", next=next, error=error)

    @app.post("/login")
    async def login(request: Request):
        form = await request.form()
        target = str(form.get("next") or "/")
        if not target.startswith("/") or target.startswith("//"):
            target = "/"                                        # only local redirects
        if not access.token_ok(str(form.get("token", ""))):
            return RedirectResponse(url=f"/login?next={quote(target)}&error=1", status_code=303)
        response = RedirectResponse(url=target, status_code=303)
        response.set_cookie(SESSION_COOKIE, access.new_session(), httponly=True, samesite="strict",
                            secure=request.url.scheme == "https", max_age=30 * 24 * 3600)
        return response

    @app.post("/logout")
    def logout():
        response = RedirectResponse(url="/login", status_code=303)
        response.delete_cookie(SESSION_COOKIE)
        return response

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
        """(experiment, None) or (None, overview line with the problem) for a folder that cannot
        be read - the problem is the experiment's own error (runs.jsonl included), not the
        overview's."""
        folder = folder_of(key)
        try:
            e = results.experiment(key, folder)
        except Exception as exc:              # noqa: BLE001 - the diagnostic page says why
            return None, {**results.safe_overview(key, folder), "problem": f"{type(exc).__name__}: {exc}"}
        e["reports"] = reports_of(e)
        return e, None

    def tab_context(e: Dict, tab: str, request: Request) -> Dict:
        if tab not in TABS:
            raise HTTPException(404, "no such tab")
        ctx = {"e": e, "tab": tab}
        if tab == "worlds":
            p = request.query_params
            try:
                number = int(p.get("page", "1"))
            except ValueError:
                number = 1
            ctx["w"] = results.worlds_page(e["folder"], p.get("q", ""), p.get("method", ""), p.get("agent", ""),
                                           number)
        if tab == "results":
            ctx["mode"] = (e["reports"] and list(e["reports"])[0]) or None
        if tab == "overview":
            from planspiel.identity import engine_identity, horizon_contract, same_analysis, same_engine
            here, recorded = engine_identity(), (e["summary"] or {}).get("engine") or {}
            ctx["code"] = {"simulation": same_engine(recorded, here), "analysis": same_analysis(recorded, here),
                           "schema": recorded.get("fingerprint_schema") or 1,
                           "horizon": horizon_contract(recorded), "horizon_here": horizon_contract(here)}
        return ctx

    @app.get("/experiments/{key}", response_class=HTMLResponse)
    def experiment(request: Request, key: str, tab: str = "overview"):
        """The experiment workspace; ?tab= opens a tab directly (links, reload, browser history)."""
        e, broken = read(key)
        if e is None:
            return page(request, "experiment_problem.html", r=broken, nav="experiments")
        return page(request, "experiment.html", nav="experiments", tabs=TABS, **tab_context(e, tab, request))

    @app.get("/experiments/{key}/tab/{tab}", response_class=HTMLResponse)
    def experiment_tab(request: Request, key: str, tab: str):
        """One tab's content (HTMX swaps it in and pushes ?tab= to the address bar)."""
        from urllib.parse import urlencode
        params = {k: v for k, v in request.query_params.items() if k != "tab" and v}
        address = f"/experiments/{key}?" + urlencode({"tab": tab, **params})
        if not request.headers.get("HX-Request"):
            return RedirectResponse(address, status_code=303)    # a reload of a pushed address: the full page
        e, broken = read(key)
        if e is None:
            raise HTTPException(404, "this result folder cannot be read")
        response = page(request, f"_tab_{tab}.html" if tab in TABS else "_missing.html", **tab_context(e, tab, request))
        response.headers["HX-Push-Url"] = address               # the address bar names the full page
        return response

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
        got = loaded_world(e, line)
        return page(request, "_world_details.html", e=e, **got)

    @app.get("/experiments/{key}/worlds/{world_id:path}", response_class=HTMLResponse)
    def world(request: Request, key: str, world_id: str):
        e, line = world_line(key, world_id)
        return page(request, "world.html", e=e, line=line, nav="experiments", pending_wait=PENDING_WAIT_S,
                    original=results.original_of(line) or (line["id"] if (results.family(folder_of(key), line["id"])
                                                                              or {}).get("members") else None),
                    load_limit=LOAD_LIMIT_S)

    def loaded_world(e: Dict, line: Dict) -> Dict:
        """A world for display: its verification, records and kernel playback - or why not."""
        out = {"line": line, "got": None, "problem": None, "w": None, "played": None}
        if not line.get("ok"):
            out["problem"] = f"this world is incomplete: {line.get('incomplete')}"
            return out
        try:
            out["got"] = got = load_world(line)
        except Exception as exc:              # noqa: BLE001 - shown on the page
            out["problem"] = f"{type(exc).__name__}: {exc}"
            return out
        if got["state"] == "verified" and got["world"] is not None:
            steps = [record for _, record in got["world"]["steps"]]
            lacking = record_problem(steps)
            if lacking:                       # an older or other format: say so, show nothing of it
                out["problem"] = lacking
                return out
            out["w"] = {**got["world"], "records": steps}
            module = e.get("scenario_model") or (e["scenario"] or {}).get("module")
            try:
                out["played"] = play(module, out["w"]["start"], steps, allowed) if module else \
                    {"played": False, "reason": "the scenario module is not recorded"}
            except Exception as exc:          # noqa: BLE001
                out["played"] = {"played": False, "reason": f"{type(exc).__name__}: {exc}"}
        return out

    @app.get("/experiments/{key}/family/{original_id:path}", response_class=HTMLResponse)
    def family(request: Request, key: str, original_id: str):
        """An original world and every recorded world derived from it - from runs.jsonl only."""
        folder = folder_of(key)
        e = results.overview(key, folder)
        fam = results.family(folder, original_id)
        if fam is None:
            raise HTTPException(404, "no such original world in this experiment")
        from . import timeline as tl
        return page(request, "family.html", e=e, fam=fam, layout=tl.family_layout(fam), nav="experiments")

    @app.get("/experiments/{key}/compare", response_class=HTMLResponse)
    def compare(request: Request, key: str, a: str, b: str):
        folder = folder_of(key)
        e = results.overview(key, folder)
        la, lb = results.world(folder, a), results.world(folder, b)
        if la is None or lb is None:
            raise HTTPException(404, "no such world in this experiment")
        return page(request, "compare.html", e=e, la=la, lb=lb, nav="experiments", pending_wait=PENDING_WAIT_S,
                    load_limit=LOAD_LIMIT_S, original=results.original_of(lb) or results.original_of(la) or a)

    @app.get("/experiments/{key}/compare-details", response_class=HTMLResponse)
    def compare_details(request: Request, key: str, a: str, b: str):
        """Both worlds verified and played back, side by side by decision; nothing compared statistically."""
        folder = folder_of(key)
        e = results.overview(key, folder)
        la, lb = results.world(folder, a), results.world(folder, b)
        if la is None or lb is None:
            raise HTTPException(404, "no such world in this experiment")
        from . import timeline as tl
        A, B = loaded_world(e, la), loaded_world(e, lb)
        rows = tl.align(A["w"]["records"], B["w"]["records"]) if A["w"] and B["w"] else None
        truth = None
        if A["played"] and B["played"] and A["played"].get("played") and B["played"].get("played"):
            ta, tb = A["played"]["truth"], B["played"]["truth"]
            truth = [{"subject": k, "a": ta.get(k), "b": tb.get(k), "same": ta.get(k) == tb.get(k)}
                     for k in sorted(set(ta) | set(tb))]
        diverge = next((r["decision"] for r in rows or [] if not (r["same_action"] and r["same_state"])), None)
        return page(request, "_compare_details.html", e=e, A=A, B=B, rows=rows, truth=truth, diverge=diverge,
                    final_same=la.get("final_hash") == lb.get("final_hash"))

    # ------------------------------------------------------------ drafts (authoring; decisions 0029, 0030)

    from . import authoring

    def form_of(request_form) -> Dict[str, str]:
        return {k: str(v) for k, v in request_form.items()}

    @app.get("/drafts", response_class=HTMLResponse)
    def drafts(request: Request):
        return page(request, "drafts.html", rows=ws.list(), templates_=authoring.starting_points(), nav="drafts")

    @app.post("/drafts")
    async def new_draft(request: Request):
        f = form_of(await request.form())
        try:
            source, title = authoring.starting_source(f.get("start", "blank"))
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        model, _ = authoring.read(source)
        draft_id = ws.create(source, title, model=model.spec() if model else None)
        if request.headers.get("hx-request"):          # an XHR follows a 303 unseen: HTMX navigates itself
            from fastapi.responses import Response
            return Response(status_code=200, headers={"HX-Redirect": f"/drafts/{draft_id}"})
        return RedirectResponse(f"/drafts/{draft_id}", status_code=303)

    def draft_or_404(draft_id: str) -> Dict:
        from .workspace import WorkspaceError
        try:
            return ws.read(draft_id)
        except WorkspaceError as exc:
            raise HTTPException(404, str(exc))

    def experiment_template(d: Dict) -> str:
        from .execution import template
        return template(d["model"]) if d.get("model") else "name: my-experiment\nseeds: {start: 0, stop: 10}\n"

    def readiness(d: Dict) -> Dict:
        """Can the draft *as saved* be snapshot - exactly the checks Snapshot makes, for that revision."""
        from planspiel.model import Model, ModelError
        from .execution import check_experiment as check
        model_problems, experiment_problems, raw = [], [], None
        spec = d.get("model")
        if spec is None:
            model_problems.append("the saved source does not read as a model")
        else:
            try:
                model_problems += Model.from_spec(spec).problems()
            except ModelError as exc:
                model_problems.append(str(exc))
            # F4: the saved canonical model is the model the saved source describes - one revision's inputs
            from planspiel import core
            read_back, _ = authoring.read(d.get("source") or "")
            if read_back is None or core.digest(read_back.spec()) != core.digest(spec):
                model_problems.append("the saved model does not correspond to the saved source - save the draft again")
        if d.get("experiment") is None:
            experiment_problems.append("no experiment saved yet - Save stores the one in the Experiment view")
        elif not model_problems:
            raw, experiment_problems = check(d["experiment"], spec)
        return {"revision": d["revision"], "model_problems": model_problems, "experiment_problems": experiment_problems,
                "raw": raw, "ready": not model_problems and not experiment_problems}

    def norm(text) -> str:
        return (text or "").replace("\r\n", "\n").replace("\r", "\n").lstrip("\n")

    def unsaved(d: Dict, source: str, experiment: Optional[str], title: str) -> List[str]:
        """What the editor holds that the saved revision does not (the browser tracks changes after that)."""
        out = []
        if norm(source) != norm(d["source"]):
            out.append("source")
        saved_experiment = d.get("experiment") if d.get("experiment") is not None else experiment_template(d)
        if experiment is not None and norm(experiment) != norm(saved_experiment):
            out.append("experiment")
        if title != d["title"]:
            out.append("title")
        return out

    def editor(request: Request, name: str, d: Dict, view: str, source: str, experiment: Optional[str],
               title: str, state: Dict, **more) -> HTMLResponse:
        return page(request, name, d={**d, "source": source, "experiment": experiment, "title": title},
                    view=view if view in ("source", "visual", "split", "experiment") else "split",
                    state=state, experiment_template=experiment_template(d), visual_of=authoring.text_digest(source),
                    unsaved=unsaved(d, source, experiment, title), ready=readiness(d), **more)

    @app.get("/drafts/{draft_id}", response_class=HTMLResponse)
    def draft(request: Request, draft_id: str, view: str = "split"):
        d = draft_or_404(draft_id)
        return editor(request, "draft.html", d, view, d["source"], d.get("experiment"), d["title"],
                      authoring.state(d["source"]), nav="drafts")

    @app.post("/drafts/{draft_id}/validate", response_class=HTMLResponse)
    async def validate(request: Request, draft_id: str):
        """Static only: the model's constructors and checks - no world is created."""
        draft_or_404(draft_id)
        f = form_of(await request.form())
        return page(request, "_validated.html", state=authoring.state(f.get("source", ""), validated=True))

    @app.post("/drafts/{draft_id}/edit", response_class=HTMLResponse)
    async def visual_edit(request: Request, draft_id: str):
        """A visual edit: the changed values applied to the model the current source describes; the
        source regenerated from it (unsaved until Save)."""
        d = draft_or_404(draft_id)
        f = form_of(await request.form())
        source = f.get("source", "")
        edits = any(k.startswith("e:") for k in f)
        if edits and f.get("visual_of") != authoring.text_digest(source):
            # the fields were built from another source text: applying them would silently undo the
            # source edits made since - refused; the page (source and visual edits) stays as it is
            r = page(request, "_visual_refused.html")
            r.headers["HX-Retarget"], r.headers["HX-Reswap"] = "#state", "innerHTML"
            return r
        # Update view from source (no visual fields): the source exactly as typed - comments and layout kept
        source, problems = authoring.apply_edits(source, f) if edits else (source, [])
        return editor(request, "_draft_editor.html", d, f.get("view", "split"), source,
                      f.get("experiment", d.get("experiment")), (f.get("title") or d["title"])[:200],
                      authoring.state(source, extra=problems))

    @app.post("/drafts/{draft_id}/save", response_class=HTMLResponse)
    async def save(request: Request, draft_id: str):
        from .workspace import Conflict
        d = draft_or_404(draft_id)
        f = form_of(await request.form())
        experiment_text = f.get("experiment")
        source = f.get("source", "")
        model, _ = authoring.read(source)
        try:
            based_on = int(f.get("revision", ""))
        except ValueError:
            raise HTTPException(400, "revision")
        try:
            revision = ws.save(draft_id, source, (f.get("title") or d["title"])[:200], based_on=based_on,
                               model=model.spec() if model else None, experiment=experiment_text)
        except Conflict as exc:
            return page(request, "_draft_saved.html", conflict=str(exc), revision=based_on)
        return page(request, "_draft_saved.html", conflict=None, revision=revision, valid=model is not None,
                    ready=readiness(ws.read(draft_id)))

    # ------------------------------------------------------------ execution

    from . import execution
    from .workspace import WorkspaceError
    run_into = os.path.realpath(results_dir or roots[0]) if (results_dir or roots) else None
    start_supervisor = launcher or execution.launch_supervisor

    @app.post("/drafts/{draft_id}/experiment/check", response_class=HTMLResponse)
    async def check_experiment(request: Request, draft_id: str):
        """Static: the experiment's schema against the draft's model as the source now reads."""
        draft_or_404(draft_id)
        f = form_of(await request.form())
        model, _ = authoring.read(f.get("source", ""))
        raw, problems = execution.check_experiment(f.get("experiment", ""), model.spec() if model else None)
        return page(request, "_experiment_checked.html", raw=raw, problems=problems)

    @app.post("/drafts/{draft_id}/snapshot")
    async def snapshot(request: Request, draft_id: str):
        """Freeze the draft as saved (not the editor's unsaved text) - its model and experiment."""
        d = draft_or_404(draft_id)
        f = form_of(await request.form())
        if str(d["revision"]) != f.get("revision"):
            return page(request, "_snapshot_refused.html", problems=[
                f"the draft is at revision {d['revision']}, the editor at {f.get('revision')} - reload it"])
        r = readiness(d)                      # the same checks the editor shows as "ready"
        if not r["ready"]:
            return page(request, "_snapshot_refused.html", problems=r["model_problems"] or r["experiment_problems"])
        h, _new = ws.freeze(execution.freeze(d["model"], r["raw"], d))
        from fastapi.responses import Response
        return Response(status_code=200, headers={"HX-Redirect": f"/snapshots/{h}"})

    def snapshot_or_404(h: str) -> Dict:
        try:
            return ws.snapshot(h)
        except WorkspaceError as exc:
            raise HTTPException(404, str(exc))

    @app.get("/snapshots/{h}", response_class=HTMLResponse)
    def snapshot_page(request: Request, h: str):
        snap = snapshot_or_404(h)
        plans, problems = {}, []
        stale = execution.identity_problems(snap)          # F3: this installation may not run it
        if stale:
            return page(request, "snapshot.html", h=h, snap=snap, plans={}, problems=[], stale=stale,
                        digests={}, run_into=run_into, nav="drafts")
        for kind in ("preview", "run"):
            try:
                plans[kind] = execution.plan(snap, kind)
            except Exception as exc:                          # noqa: BLE001 - shown, nothing approvable
                problems.append(f"{kind}: {exc}")
        from planspiel import core
        return page(request, "snapshot.html", h=h, snap=snap, plans=plans, problems=problems,
                    digests={k: core.digest(p) for k, p in plans.items()}, run_into=run_into, nav="drafts")

    @app.post("/snapshots/{h}/approve", response_class=HTMLResponse)
    async def approve(request: Request, h: str):
        """The approval: exactly this snapshot (by hash), this kind, and the plan the page showed - its
        digest comes with the form (R4); a plan that is no longer that one is refused, not approved."""
        from planspiel import core
        snap = snapshot_or_404(h)
        f = form_of(await request.form())
        kind = f.get("kind")
        if kind not in ("preview", "run"):
            raise HTTPException(400, "kind: preview or run")
        if run_into is None:
            raise HTTPException(409, "Studio has no results folder to run into")
        stale = execution.identity_problems(snap)
        if stale:
            return page(request, "_start_refused.html", problem="a new snapshot is needed - the code that would run "
                        "it is not the code it froze: " + "; ".join(stale))
        plan = execution.plan(snap, kind)
        if f.get("plan_digest") != core.digest(plan):
            return page(request, "_start_refused.html",
                        problem="the plan is no longer the one this page showed (the Gleitzeit address, the code or "
                                "the installation changed) - reload the page and approve what it shows now")
        approval_id = ws.approve(h, kind, plan)
        return page(request, "_approval.html", a=ws.approval(approval_id), h=h)

    @app.post("/approvals/{approval_id}/start", response_class=HTMLResponse)
    async def start(request: Request, approval_id: str):
        """Start what was approved (F7): checked first - the snapshot's hash, its frozen identity (F3), the plan
        approved - then prepared (its own execution id and folder, the runner's inputs, its results folder);
        only then is the approval used up (atomically: a second click or a reload finds it gone), and the
        supervisor started. Every step's failure is recorded and shown, never retried: a failure before the
        approval is used leaves it usable; after it, a new approval is needed."""
        from planspiel import core
        import json as _json
        import uuid
        import yaml as _yaml
        from . import lifecycle
        try:
            pending = ws.approval(approval_id)
            snap = ws.snapshot(pending["snapshot"])
        except WorkspaceError as exc:
            return page(request, "_start_refused.html", problem=str(exc))
        if pending.get("used"):
            return page(request, "_start_refused.html", problem="this approval is used up - approve again to start")
        stale = execution.identity_problems(snap)         # F3: before anything is prepared or used up
        if stale:
            return page(request, "_start_refused.html", problem="a new snapshot is needed - the code that would run "
                        "it is not the code it froze: " + "; ".join(stale))
        plan = execution.plan(snap, pending["kind"])
        if core.digest(plan) != pending["plan_digest"]:
            return page(request, "_start_refused.html",
                        problem="what would run is no longer what was approved (the Gleitzeit address or the "
                                "code changed) - approve again")
        execution_id = uuid.uuid4().hex                   # one per Start - never a time stamp
        name = plan["experiment"]["name"]
        record = {"execution_id": execution_id, "approval": approval_id, "snapshot": pending["snapshot"],
                  "kind": pending["kind"], "experiment": name, "gleitzeit": plan["gleitzeit"],
                  "draft": snap["draft"], "launched_at": time.time(), "started": time.strftime("%Y-%m-%d %H:%M:%S")}
        try:
            folder = ws.new_execution(execution_id, {})
            lifecycle.write(folder, **record, state="preparing")
        except Exception as exc:                          # noqa: BLE001 - nothing to record it in
            return page(request, "_start_refused.html",
                        problem=f"not started - no execution folder ({type(exc).__name__}: {exc}); the approval is "
                                "still unused")
        try:                                              # preparation - the approval is still unused
            ws.add_to_execution(execution_id, {
                "model.json": _json.dumps(snap["model"]),
                "experiment.yaml": _yaml.safe_dump({**plan["experiment"], "scenario": "model:model.json"},
                                                   sort_keys=False),
                "identity.json": _json.dumps(execution.frozen_for_the_runner(snap))})
            out = os.path.join(run_into, f"{name}-{pending['snapshot'][7:19]}-{execution_id[:12]}")
            os.makedirs(out)
            record["out"] = out
            lifecycle.write(folder, out=out)
            with open(os.path.join(folder, "launch.json"), "w") as f:
                _json.dump({"execution_id": execution_id, "out": out, "gleitzeit": plan["gleitzeit"],
                            "kind": pending["kind"],
                            "timeout_s": execution.PREVIEW_TIMEOUT_S if pending["kind"] == "preview" else None,
                            "cmd": execution.command(os.path.join(folder, "experiment.yaml"), out, pending["snapshot"],
                                                     os.path.join(folder, "identity.json"),
                                                     os.path.join(folder, "submissions.jsonl"))}, f)
        except Exception as exc:                          # noqa: BLE001 - recorded, shown; the approval unused
            lifecycle.write(folder, state="not_started", ended=time.time(),
                            detail=f"preparing failed: {type(exc).__name__}: {exc}"[:500])
            return page(request, "_start_refused.html",
                        problem=f"not started - preparing failed ({type(exc).__name__}: {exc}); the approval is "
                                "still unused")
        try:
            ws.consume(approval_id)
        except WorkspaceError as exc:
            lifecycle.write(folder, state="not_started", ended=time.time(), detail=str(exc))
            return page(request, "_start_refused.html", problem=str(exc))
        lifecycle.write(folder, state="launching")
        try:
            pid = start_supervisor(folder)
        except Exception as exc:                          # noqa: BLE001 - recorded; never retried
            lifecycle.write(folder, state="failed", ended=time.time(),
                            detail=f"the supervisor could not be started: {type(exc).__name__}: {exc}"[:500])
            return page(request, "_start_refused.html",
                        problem=f"not started - the supervisor could not be started ({type(exc).__name__}: {exc}); "
                                "the approval is used up and is not retried - approve again to start anew")
        lifecycle.write(folder, supervisor_spawned={"pid": pid})
        return page(request, "_started.html", r={**record, "pid": pid})

    def run_view(r: Dict) -> Dict:
        """An execution as Runs shows it (lifecycle.view: a supervisor that stopped reporting -> unknown)."""
        from . import lifecycle

        def approval_used(approval_id: str):
            try:
                return ws.approval(approval_id)["used"]
            except WorkspaceError:
                return None
        r = lifecycle.view(r, approval_used=approval_used)
        out = r.get("out")
        key = results._key(os.path.realpath(out)) if out and os.path.isfile(os.path.join(out, "checks.json")) else None
        return {**r, "key": key}

    def legacy_view(r: Dict) -> Dict:
        """A run recorded before 0.5.4's executions: shown as recorded, with what is not known said."""
        status = r.get("status")
        if status == "running":
            status = "unknown - recorded by an earlier Studio, which could not follow it after it exited"
        out = r.get("out")
        key = results._key(os.path.realpath(out)) if out and os.path.isfile(os.path.join(out, "checks.json")) else None
        return {**r, "state": "legacy", "detail": status, "key": key}

    @app.get("/runs", response_class=HTMLResponse)
    def runs(request: Request):
        return page(request, "runs.html", rows=[run_view(r) for r in ws.executions()],
                    legacy=[legacy_view(r) for r in ws.runs()], nav="runs")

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
TABS = ("overview", "results", "worlds", "checks", "definition")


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


def scenario_label(scenario: Optional[Dict]) -> str:
    """An experiment's scenario as a reader sees it: a packaged scenario's display label (DISPLAY, outside the state
    and the records), else the name the summary recorded, else its module. The recorded name is never rewritten."""
    from planspiel.scenarios import display_label
    scenario = scenario or {}
    module = str(scenario.get("module") or "")
    return display_label(module) or scenario.get("name") or module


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
        display = getattr(engine, "DISPLAY", None) or {}       # a reader's label, outside the state
        rows.append({"module": info.name, "name": meta.get("name"), "version": meta.get("version"),
                     "label": display.get("label") or meta.get("name"),
                     "description": display.get("summary") or (engine.__doc__ or "").strip(),
                     "doc": (engine.__doc__ or "").strip(), "decides": getattr(engine, "DECIDES", True),
                     "policies": sorted(getattr(engine, "POLICIES", {}) or {}),
                     "roles": sorted(getattr(engine, "ROLES", {}) or {})})
    return rows
