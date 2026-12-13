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
    assert (ws / "drafts" / draft / "source.py").exists()


def test_a_copy_of_a_packaged_model_is_the_same_model(studio):
    c, ws = studio
    draft = _new(c, "declarative_reference")
    saved = json.loads((ws / "drafts" / draft / "model.json").read_text())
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
    from planspiel.studio.authoring import BLANK
    r = c.post(f"/drafts/{draft}/edit", data={"source": BLANK, "view": "split", "e:param:p_risk": "0.75",
                                             "e:node:end:at": "120"}).text
    import html
    assert "p_risk&#39;: 0.75" in r or html.escape("'p_risk': 0.75") in r
    assert "at=&#39;120&#39;" in r or html.escape("at='120'") in r
    refused = c.post(f"/drafts/{draft}/edit", data={"source": BLANK, "e:node:at_risk:expr": "bernoulli(missing)"}).text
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
    assert (ws / "drafts" / draft / "source.py").read_text() == "half a model ("        # the text is kept
    assert not (ws / "drafts" / draft / "model.json").exists()                          # no stale model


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
