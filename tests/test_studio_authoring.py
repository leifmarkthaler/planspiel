"""Studio authoring - drafts, the editor, static validation (decisions 0029, 0030).

Studio runs no model: validation, visual edits and saving are static (the model's constructors and
checks); every write is an explicit POST from Studio's own pages with the session's CSRF token."""
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_studio import TestClient, create_app  # noqa: E402

from planspiel import core, scenarios  # noqa: E402


@pytest.fixture
def studio(tmp_path):
    ws = tmp_path / "ws"
    c = TestClient(create_app([str(tmp_path / "results")], workspace=str(ws)))
    c.headers.update({"origin": "http://127.0.0.1", "x-csrf-token": c.csrf})
    return c, ws


def _new(c, start="blank"):
    r = c.post("/drafts", data={"start": start}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r.headers["location"].rsplit("/", 1)[1]


def test_a_new_draft_opens_in_the_editor(studio):
    c, ws = studio
    draft = _new(c)
    page = c.get(f"/drafts/{draft}").text
    assert "M = Model(&#34;new_model&#34;" in page or "M = Model(\"new_model\"" in page
    assert 'name="e:param:p_risk"' in page and "Reads as a model" in page
    assert draft in c.get("/drafts").text
    from planspiel.studio.workspace import Workspace
    assert Workspace(str(ws)).read(draft)["source"]


def test_a_copy_of_a_packaged_model_is_the_same_model(studio):
    c, ws = studio
    draft = _new(c, "declarative_reference")
    from planspiel.studio.workspace import Workspace
    saved = Workspace(str(ws)).read(draft)["model"]
    assert core.digest(saved) == scenarios.load("declarative_reference").MODEL_DIGEST


def test_validate_is_static_and_names_problems_with_their_line(studio, monkeypatch):
    c, _ = studio
    draft = _new(c)
    from planspiel import core as kernel

    def never(*a, **k):
        raise AssertionError("Studio ran a model")
    monkeypatch.setattr(kernel, "step", never)
    monkeypatch.setattr(kernel, "run", never)
    source = c.get(f"/drafts/{draft}?view=source").text
    text = re.search(r'<textarea name="source"[^>]*>(.*?)</textarea>', source, re.S).group(1)
    import html
    text = html.unescape(text)
    ok = c.post(f"/drafts/{draft}/validate", data={"source": text}).text
    assert "Valid - checked statically" in ok and "no world was run" in ok
    bad = c.post(f"/drafts/{draft}/validate", data={"source": text.replace('"bernoulli(p_risk)"', '"bernoulli(nope)"')}).text
    assert "Not valid" in bad and "nope" in bad and "line" in bad
    worse = c.post(f"/drafts/{draft}/validate", data={"source": "import os\nos.system('x')"}).text
    assert "Not valid" in worse and "not supported" in worse


def test_a_visual_edit_rewrites_the_source(studio):
    c, _ = studio
    draft = _new(c)
    from planspiel.studio.authoring import BLANK, text_digest
    of = text_digest(BLANK)                       # the visual fields name the source they were built from
    r = c.post(f"/drafts/{draft}/edit", data={"source": BLANK, "view": "split", "e:param:p_risk": "0.75",
                                             "e:node:end:at": "120", "visual_of": of}).text
    import html
    assert "p_risk&#39;: 0.75" in r or html.escape("'p_risk': 0.75") in r
    assert "at=&#39;120&#39;" in r or html.escape("at='120'") in r
    refused = c.post(f"/drafts/{draft}/edit", data={"source": BLANK, "e:node:at_risk:expr": "bernoulli(missing)",
                                                    "visual_of": of}).text
    assert "edit refused" in refused and "missing" in refused
    unreadable = c.post(f"/drafts/{draft}/edit", data={"source": "x = 1"}).text
    assert "does not read as a model" in unreadable


def test_save_keeps_revisions_and_refuses_a_stale_one(studio):
    c, ws = studio
    draft = _new(c)
    from planspiel.studio.authoring import BLANK
    r = c.post(f"/drafts/{draft}/save", data={"source": BLANK.replace("0.3", "0.4"), "title": "Mine", "revision": "1"}).text
    assert "Saved - revision 2" in r and 'id="revision" value="2" hx-swap-oob="true"' in r
    stale = c.post(f"/drafts/{draft}/save", data={"source": BLANK, "title": "Mine", "revision": "1"}).text
    assert "Not saved" in stale and "revision 2" in stale
    broken = c.post(f"/drafts/{draft}/save", data={"source": "half a model (", "title": "Mine", "revision": "2"}).text
    assert "Saved - revision 3" in broken and "does not read as a model yet" in broken
    from planspiel.studio.workspace import Workspace
    got = Workspace(str(ws)).read(draft)
    assert got["source"] == "half a model ("                                              # the text is kept
    assert got["model"] is None                                                           # no stale model


def test_writes_need_studios_origin_and_csrf(tmp_path):
    c = TestClient(create_app([str(tmp_path)], workspace=str(tmp_path / "ws")))
    assert c.post("/drafts", data={"start": "blank"}).status_code == 403
    assert c.post("/drafts", data={"start": "blank"}, headers={"origin": "http://127.0.0.1"}).status_code == 403
    assert not list((tmp_path / "ws" / "drafts").iterdir())


def test_unknown_drafts_and_starting_points(studio):
    c, _ = studio
    assert c.get("/drafts/" + "0" * 20).status_code == 404
    assert c.get("/drafts/../../etc").status_code == 404
    assert c.post("/drafts", data={"start": "../../x"}).status_code == 400


def test_the_footer_shows_the_running_codes_version(studio):
    """Not the installed distribution's metadata (an editable install keeps an older one)."""
    import planspiel
    c, _ = studio
    assert f"Planspiel {planspiel.__version__} ·" in c.get("/drafts").text


def test_a_visual_edit_built_from_another_source_is_refused_and_nothing_is_lost(studio):
    """The source changed after the visual view was built: applying its fields would silently undo
    those source edits - refused, into the state box only (the page keeps both edits)."""
    c, _ = studio
    draft = _new(c)
    from planspiel.studio.authoring import BLANK, text_digest
    page = c.get(f"/drafts/{draft}?view=split").text
    assert f'name="visual_of" value="{text_digest(BLANK)}"' in page
    edited = BLANK.replace("0.3", "0.5")                                     # a source edit since
    for of in (text_digest(BLANK), None):                                   # stale, or not named at all
        data = {"source": edited, "view": "split", "e:param:p_risk": "0.3"}
        if of:
            data["visual_of"] = of
        r = c.post(f"/drafts/{draft}/edit", data=data)
        assert r.status_code == 200 and r.headers["HX-Retarget"] == "#state" and r.headers["HX-Reswap"] == "innerHTML"
        assert "Not applied" in r.text and "editor" not in r.text           # the editor is not replaced
    # rebuilding the view from the source (no visual fields) is always allowed
    r = c.post(f"/drafts/{draft}/edit", data={"source": edited, "view": "split"})
    import html, re
    assert "HX-Retarget" not in r.headers
    source = html.unescape(re.search(r'<textarea name="source"[^>]*>(.*?)</textarea>', r.text, re.S).group(1))
    assert source == edited                                  # exactly as typed - comments and layout kept
    assert f'name="visual_of" value="{text_digest(edited)}"' in r.text                     # fields of that text
    commented = "# my note\n" + edited
    r = c.post(f"/drafts/{draft}/edit", data={"source": commented, "view": "split"}).text
    assert "# my note" in r


def test_text_digest_matches_what_a_browser_sends():
    from planspiel.studio.authoring import text_digest
    assert text_digest("a\nb\n") == text_digest("a\r\nb\r\n") == text_digest("\na\nb\n")
    assert text_digest("a\nb") != text_digest("a\nb\n")


def test_apply_keeps_the_title_and_experiment_on_the_page_and_says_what_is_unsaved(studio):
    c, _ = studio
    draft = _new(c)
    from planspiel.studio.authoring import BLANK, text_digest
    r = c.post(f"/drafts/{draft}/edit", data={"source": BLANK, "view": "split", "title": "Typed, not saved",
                                             "experiment": "name: mine\n", "e:param:p_risk": "0.6",
                                             "visual_of": text_digest(BLANK)}).text
    assert 'value="Typed, not saved"' in r and "name: mine" in r
    assert 'data-unsaved="source experiment title"' in r
    clean = c.get(f"/drafts/{draft}").text
    assert 'data-unsaved=""' in clean


def test_the_three_checks_and_readiness_of_the_saved_revision(studio):
    """Model, experiment and snapshot readiness are separate; readiness is the saved revision's, by the
    very checks Snapshot makes; Validate / Check experiment / Save replace their own item."""
    c, _ = studio
    draft = _new(c)
    from planspiel.studio.authoring import BLANK
    page = c.get(f"/drafts/{draft}").text
    assert 'id="check-model"' in page and 'id="check-experiment"' in page and 'id="check-ready"' in page
    import re as _re
    flat = lambda html: _re.sub(r"\s+", " ", _re.sub(r"<[^>]+>", " ", html))
    assert "This page: Model not validated" in flat(page)                    # each says what it describes
    assert "Saved revision 1: Model valid Experiment no experiment saved yet" in flat(page)
    assert "Snapshot not ready" in flat(page)
    v = c.post(f"/drafts/{draft}/validate", data={"source": BLANK}).text
    assert 'id="check-model" class="check valid"' in v and 'hx-swap-oob="true"' in v
    bad = c.post(f"/drafts/{draft}/experiment/check", data={"source": BLANK, "experiment": "name: x\nagents: [nobody]\n"}).text
    assert 'id="check-experiment" class="check invalid"' in bad
    import re
    template = re.search(r'<input type="hidden" name="experiment" value="([^"]*)"', page).group(1)
    import html
    saved = c.post(f"/drafts/{draft}/save", data={"source": BLANK, "title": "t", "revision": "1",
                                                  "experiment": html.unescape(template)}).text
    assert 'data-save="ok"' in saved and 'id="check-ready" class="checks-group saved is-ready"' in saved
    assert "Saved revision 2: Model valid Experiment valid Snapshot ready" in flat(saved)
    snap = c.post(f"/drafts/{draft}/snapshot", data={"revision": "2"})
    assert snap.headers.get("HX-Redirect", "").startswith("/snapshots/sha256:")
    failed = c.post(f"/drafts/{draft}/save", data={"source": BLANK, "title": "t", "revision": "1"}).text
    assert 'data-save="failed"' in failed and "check-ready" not in failed     # a refused save changes nothing
