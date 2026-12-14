"""Planspiel Studio in a real browser (Python Playwright, headless Chromium) - offline.

Studio runs in a thread on a free local port, on a copy of the 0.5.2 fixture; worlds
come from the kernel (the loader of test_studio.py), so no Gleitzeit is needed - the
live path is tests/live/check_studio.py.

Without Playwright or a Chromium these tests are skipped - unless
PLANSPIEL_REQUIRE_BROWSER=1 (CI), where that is a failure. A Chromium is found as
Playwright installs it, or at PLANSPIEL_CHROMIUM, or in Playwright's cache."""
import glob
import os
import shutil
import socket
import threading
import time

import pytest

REQUIRE = os.environ.get("PLANSPIEL_REQUIRE_BROWSER") == "1"


def _need(module):
    try:
        return __import__(module, fromlist=["x"])
    except ImportError:
        if REQUIRE:
            raise
        pytest.skip(f"{module} not installed (PLANSPIEL_REQUIRE_BROWSER=1 makes this a failure)",
                    allow_module_level=True)


_need("fastapi")
sync_api = _need("playwright.sync_api")

from test_studio import FIXTURE, TOKEN, _kernel_world  # noqa: E402

from planspiel.studio.app import create_app  # noqa: E402


def _chromium(p):
    tried = []
    for path in [os.environ.get("PLANSPIEL_CHROMIUM")] + sorted(glob.glob(os.path.expanduser(
            "~/Library/Caches/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell")) +
            glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/"
                                         "chrome-headless-shell")), reverse=True) + [None]:
        try:
            return p.chromium.launch(executable_path=path) if path else p.chromium.launch()
        except Exception as exc:                  # noqa: BLE001
            tried.append(f"{path or 'default'}: {str(exc).splitlines()[0]}")
    if REQUIRE:
        raise RuntimeError("no Chromium: " + "; ".join(tried))
    pytest.skip("no Chromium for Playwright (" + "; ".join(tried)[:300] + ")")


class Loader:
    """Worlds from the kernel; a world can be made to answer a state first (pending, then verified)."""

    def __init__(self):
        self.first = {}

    def __call__(self, line):
        state = self.first.pop(line["id"], None)
        if state:
            return {"state": state, "world": None, "reason": None,
                    "sources": {"workflow-x": {"state": state, "reason": f"workflow-x: evidence {state}"}}}
        return _kernel_world(line)


@pytest.fixture(scope="module")
def studio(tmp_path_factory):
    import uvicorn
    root = tmp_path_factory.mktemp("studio") / "out"
    shutil.copytree(FIXTURE, root / "ci-dataset")
    loader = Loader()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app([str(root)], world_loader=loader, token=TOKEN,
                                                      workspace=str(tmp_path_factory.mktemp("ws"))),
                                           host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield {"base": f"http://127.0.0.1:{port}", "loader": loader}
    server.should_exit = True
    thread.join(5)


@pytest.fixture(scope="module")
def browser(studio):
    with sync_api.sync_playwright() as p:
        b = _chromium(p)
        yield b
        b.close()


@pytest.fixture
def page(browser, studio):
    pg = browser.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    pg.base = studio["base"]
    pg.goto(pg.base + "/")                                      # a browser logs in once with Gleitzeit's token
    pg.fill("input[name=token]", TOKEN)
    pg.click("button[type=submit]")
    pg.wait_for_selector(".workspace-tabs, table.table, .empty")
    yield pg
    pg.close()
    assert not errors, errors


def _open_experiment(page):
    page.goto(page.base + "/")
    page.get_by_role("link", name="ci-dataset").click()
    page.wait_for_selector(".workspace-tabs")


def test_tabs_navigate_with_history(page):
    _open_experiment(page)
    assert "Design" in page.inner_text("#workspace")
    for tab, mark in (("Results", "Comparisons"), ("Checks", "E1 exact playback"), ("Definition", "Experiment as run"),
                      ("Worlds", "s0-p10-nkeyed-treat_none")):
        page.get_by_role("tab", name=tab).click()
        page.wait_for_function(f"document.querySelector('#workspace').textContent.includes({mark!r})")
        page.wait_for_url(f"**/experiments/*?tab={tab.lower()}")
    page.go_back()
    page.wait_for_url("**/experiments/*?tab=definition")
    page.wait_for_function("document.querySelector('#workspace').textContent.includes('Experiment as run')")
    page.reload()                                             # a pushed address is a real page
    assert "Experiment as run" in page.text_content("#workspace")


def test_the_worlds_filter_narrows_and_updates_the_address(page):
    _open_experiment(page)
    page.get_by_role("tab", name="Worlds").click()
    page.wait_for_selector("#worlds-table")
    # the swapped-in form is live once htmx has processed it (its listeners attached)
    page.wait_for_function("(document.querySelector('form.filters') || {})['htmx-internal-data'] !== undefined")
    total = int(page.text_content("#worlds-results .count").split()[0])
    page.fill("input[name=q]", "full-k3")
    page.wait_for_function("location.search.includes('q=full-k3')")
    page.wait_for_function(f"!document.querySelector('#worlds-results .count').textContent.startsWith('{total} ')")
    shown = page.locator("#worlds-table a[href*='/worlds/']").all_inner_texts()
    assert shown and all("full-k3" in w for w in shown) and len(shown) < total
    assert page.evaluate("document.activeElement.name") == "q"            # the search box keeps the focus
    page.reload()                                                         # the pushed address is a real page
    assert page.input_value("input[name=q]") == "full-k3" and len(
        page.locator("#worlds-table a[href*='/worlds/']").all_inner_texts()) == len(shown)


def test_results_show_warnings_and_no_suppressed_interval(page):
    page.goto(page.base + "/")
    page.get_by_role("link", name="ci-dataset").click()
    page.get_by_role("tab", name="Results").click()
    page.wait_for_selector("svg.forest")
    rows = page.locator("svg.forest g.row")
    states = [rows.nth(i).get_attribute("data-interval") for i in range(rows.count())]
    comparisons = page.locator("section.figure svg.forest g.row")
    assert comparisons.count() and all(comparisons.nth(i).get_attribute("data-interval") == "not-reported"
                                       for i in range(comparisons.count()))
    assert page.locator("section.figure line.ci").count() == 0                  # estimate only: no interval
    text = page.inner_text("#workspace")
    assert "CAUTION: observed event rate" in text and "- (estimate only)" in text and "outside the tested conditions" in text
    assert "reported" in states                                                  # outcomes' saved intervals


def _open_world(page, world="s0-p10-nkeyed-treat_none"):
    page.goto(page.base + "/")
    page.get_by_role("link", name="ci-dataset").click()
    page.get_by_role("tab", name="Worlds").click()
    page.get_by_role("link", name=world, exact=True).click()


def test_a_world_loads_through_htmx_and_the_timeline_selects_steps(page):
    _open_world(page)
    page.wait_for_selector("svg.timeline")
    sections = page.locator(".inspector section.step")
    assert sections.count() > 3 and page.locator(".inspector section.step:not([hidden])").count() == 1
    page.locator(".step-btn[data-step='3']").click()
    visible = page.locator(".inspector section.step:not([hidden])")
    assert visible.count() == 1 and visible.get_attribute("data-step") == "3"
    assert "Decision 3" in visible.text_content() and "what the deciders saw" in visible.text_content()
    page.locator("svg.timeline g.mark.decisions[data-step='5']").click()
    assert page.locator(".inspector section.step:not([hidden])").get_attribute("data-step") == "5"
    assert "Hidden truth at the end" in page.inner_text("#details")


def test_pending_then_retry_then_verified(page, studio):
    studio["loader"].first["s0-p10-nkeyed-treat_all"] = "pending"
    _open_world(page, "s0-p10-nkeyed-treat_all")
    page.wait_for_selector(".state-box.pending")
    assert "Timeline" not in page.inner_text("#details") and "Try again" in page.inner_text("#details")
    page.get_by_role("button", name="Try again").click()
    page.wait_for_selector("svg.timeline")
    assert page.locator(".badge.state-verified").count() >= 1


def test_a_verification_failure_shows_nothing_of_the_world(page, studio):
    studio["loader"].first["s1-p10-nkeyed-treat_none"] = "mismatch"
    _open_world(page, "s1-p10-nkeyed-treat_none")
    page.wait_for_selector(".state-box.mismatch")
    text = page.inner_text("#details")
    assert "Verification failed" in text and "Timeline" not in text and "Hidden truth" not in text
    assert "Try again" not in text


def test_the_counterfactual_family_and_a_comparison(page):
    original = "s0-p10-nkeyed-treat_none"
    page.goto(page.base + f"/")
    page.get_by_role("link", name="ci-dataset").click()
    page.get_by_role("tab", name="Worlds").click()
    page.locator(f"#worlds-table tr:has(a:text-is('{original}')) a:text('family')").click()
    page.wait_for_selector("svg.family")
    kinds = page.locator("svg.family g.world").evaluate_all("gs => gs.map(g => g.getAttribute('class'))")
    assert kinds[0] == "world original" and "world branch" in kinds and "world full-rerun" in kinds
    page.get_by_role("link", name="compare with the original").first.click()
    page.wait_for_selector("table.align")
    assert "First difference" in page.text_content("#details")


def test_a_browser_without_the_token_sees_only_the_login(browser, studio):
    pg = browser.new_page()
    pg.goto(studio["base"] + "/scenarios")
    assert "/login" in pg.url and pg.locator("input[name=token]").count() == 1
    pg.fill("input[name=token]", "wrong")
    pg.click("button[type=submit]")
    assert "That is not the token" in pg.text_content("body")
    pg.close()


def test_a_draft_is_created_edited_validated_and_saved_in_the_browser(page):
    """Authoring through the page - every write an HTMX POST carrying the session's CSRF token."""
    page.goto(page.base + "/drafts")
    page.get_by_role("button", name="Create").click()
    page.wait_for_url("**/drafts/*")
    page.wait_for_selector("textarea[name=source]", state="attached")       # behind the code editor
    page.fill("input[name='e:param:p_risk']", "0.6")
    page.get_by_role("button", name="Apply to source").click()
    page.wait_for_function("document.querySelector('textarea[name=source]').value.includes(\"'p_risk': 0.6\")")
    page.get_by_role("button", name="Validate").click()
    page.wait_for_selector("text=Valid - checked statically")
    page.get_by_role("button", name="Save").click()
    page.wait_for_selector("text=Saved - revision 2")
    page.get_by_role("button", name="Save").click()                       # the revision moved on with it
    page.wait_for_selector("text=Saved - revision 3")
    page.goto(page.base + "/drafts")
    assert "New model" in page.text_content("table")


def test_json_shows_as_a_tree_or_as_text_and_the_choice_is_kept(page):
    """The JSON of a step (actions, events, observations ...) is a tree with + / - (jsontree.js); the
    bar switches to the text in colours (CodeMirror), and the page remembers that choice."""
    _open_world(page)
    page.wait_for_selector("svg.timeline")
    page.locator(".step-btn[data-step='3']").click()
    step = page.locator(".inspector section.step:not([hidden])")
    trees = step.locator(".sj-tree.jt:not([hidden])")
    assert trees.count() >= 3
    assert page.locator(".truth-box .sj-tree.jt").count() == 1                         # the hidden truth too
    toggle = step.locator(".jt-openable:visible > .jt-toggle").first
    before = toggle.get_attribute("aria-expanded")
    toggle.click()
    assert toggle.get_attribute("aria-expanded") != before                     # opens or closes
    step.locator(".sj-bar button[data-view=text]").first.click()
    page.wait_for_selector(".inspector section.step:not([hidden]) .sj-text:not([hidden]) .CodeMirror")
    assert step.locator(".sj-tree:not([hidden])").count() == 0
    key = step.locator(".sj-text .cm-string.cm-property").first                # keys and values in
    assert key.evaluate("e => getComputedStyle(e).color") == "rgb(30, 64, 175)"  # Gleitzeit's colours
    value = step.locator(".sj-text .cm-string:not(.cm-property)").first
    assert value.evaluate("e => getComputedStyle(e).color") == "rgb(4, 120, 87)"
    _open_world(page)                                                          # the choice is kept
    page.wait_for_selector("svg.timeline")
    page.wait_for_selector(".inspector section.step:not([hidden]) .sj-text .CodeMirror")
    assert page.locator(".inspector section.step:not([hidden]) .sj-tree:not([hidden])").count() == 0


def test_the_experiment_as_run_shows_in_colours(page):
    _open_experiment(page)
    page.get_by_role("tab", name="Definition").click()
    page.wait_for_selector(".sc .CodeMirror")
    assert page.locator(".sc .cm-atom, .sc .cm-meta, .sc .cm-number").count() > 0
    assert page.locator("pre[data-code]").count() == 0


def test_the_draft_source_and_experiment_are_code_editors(page):
    """The textareas become CodeMirror editors (Python, YAML); what is typed there is what the form
    sends - saved, and there after a reload."""
    page.goto(page.base + "/drafts")
    page.get_by_role("button", name="Create").click()
    page.wait_for_url("**/drafts/*")
    page.goto(page.url.split("?")[0] + "?view=source")
    page.wait_for_selector(".source-pane .CodeMirror")
    assert not page.locator("textarea[name=source]").is_visible()
    assert page.locator(".source-pane .cm-keyword, .source-pane .cm-variable").count() > 0
    page.evaluate("document.querySelector('.source-pane .CodeMirror').CodeMirror.execCommand('goDocEnd')")
    page.locator(".source-pane .CodeMirror textarea").focus()
    page.keyboard.type("\n# typed in the browser")
    assert "# typed in the browser" in page.input_value("textarea[name=source]")
    page.get_by_role("button", name="Save").click()
    page.wait_for_selector("text=Saved - revision 2")
    page.reload()
    page.wait_for_selector(".source-pane .CodeMirror")
    assert "# typed in the browser" in page.input_value("textarea[name=source]")
    page.goto(page.url.split("?")[0] + "?view=experiment")
    page.wait_for_selector(".source-pane .CodeMirror")
    page.get_by_role("button", name="Check experiment").click()
    page.wait_for_selector("#state .state-box")
