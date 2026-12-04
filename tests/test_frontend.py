"""The web pages built from frontend/ (decisions/015, phase 4; frontend/README.md), where the platform runs (./install.sh,
make pages; never committed): what a server serves is what the sources make, nothing in it is something a strict CSP ('self') would block, and the pages' server serves it."""

from __future__ import annotations

import json
import os
import re
from hashlib import sha256
from pathlib import Path

import pytest
from django.test import Client

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
BUILT = ROOT / "agentco" / "apps" / "pages" / "static" / "app"


def is_source(rel: str) -> bool:
    """As frontend/tools/stamp.ts: tests, documentation and hidden files are not sources of the pages."""
    name = rel.rsplit("/", 1)[-1]
    return not (name.startswith(".") or name == "README.md" or re.search(r"\.test\.tsx?$", name) or rel.startswith("src/test/"))


def fingerprint(root: Path) -> str:
    """As frontend/tools/stamp.ts: sha256 over each source, sorted by path: its path, NUL, its bytes (CRLF read as LF),
    NUL."""
    found = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != "node_modules" and not d.startswith(".")]
        for name in files:
            path = Path(folder) / name
            rel = path.relative_to(root).as_posix()
            if is_source(rel):
                found.append((rel, path))
    digest = sha256()
    for rel, path in sorted(found):
        digest.update(rel.encode("utf-8") + b"\0" + path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


@pytest.mark.skipif(not FRONTEND.is_dir(), reason="an installer's copy: the pages come built, without their sources")
def test_the_built_pages_are_what_the_sources_make():
    built = json.loads((BUILT / "build.json").read_text(encoding="utf-8"))
    assert built["sources"] == fingerprint(FRONTEND), \
        "frontend/ changed since the pages were built: run `make pages` (the build is never committed)"


def test_every_built_page_loads_only_its_own_files_and_nothing_inline():
    pages = sorted(BUILT.glob("*.html"))
    assert [p.name for p in pages] and (BUILT / "login.html") in pages
    for page in pages:
        html = page.read_text(encoding="utf-8")
        refs = re.findall(r'\b(?:src|href)="([^"]+)"', html)
        assert refs, page.name
        for ref in refs:                                        # this site's files only: no CDN, nothing elsewhere
            assert ref.startswith("/static/app/assets/") and (BUILT / ref[len("/static/app/"):]).is_file(), ref
        assert all(re.search(r"\bsrc=", tag) for tag in re.findall(r"<script\b[^>]*>", html)), page.name
        assert "<style" not in html and not re.search(r"\sstyle=", html)               # no inline styles
        assert not re.search(r"\son[a-z]+\s*=", html, re.I)                            # no inline event handlers
    for script in BUILT.glob("assets/*.js"):                    # no eval: the CSP has no 'unsafe-eval'
        code = script.read_text(encoding="utf-8")
        assert "eval(" not in code and "new Function(" not in code, script.name


def test_each_page_loads_its_own_styles_last_and_no_other_page_s():
    """A page's own stylesheet comes after the shared one, so its rules win as written; and a page gets no rule that
    only other pages share — the sign-in page once got the working pages' header and cards (styles/chrome.css)."""
    for page in sorted(BUILT.glob("*.html")):
        sheets = re.findall(r'href="/static/app/(assets/[^"]+\.css)"', page.read_text(encoding="utf-8"))
        assert sheets and sheets[-1].startswith(f"assets/{page.stem}-"), (page.name, sheets)
        if page.stem == "login":
            assert all("header.top" not in (BUILT / sheet).read_text(encoding="utf-8") for sheet in sheets), sheets


def test_the_sign_in_page_is_the_built_one_and_only_its_hashed_files_are_kept_by_browsers():
    browser = Client(HTTP_HOST="127.0.0.1")
    page = browser.get("/login")
    assert page.status_code == 200 and page["Content-Type"].startswith("text/html")
    assert page["Cache-Control"] == "no-store" and "script-src 'self'" in page["Content-Security-Policy"]
    script = re.search(rb'src="(/static/app/assets/[^"]+\.js)"', page.content).group(1).decode()
    style = re.search(rb'href="(/static/app/assets/[^"]+\.css)"', page.content).group(1).decode()
    js, css = browser.get(script), browser.get(style)
    assert js.status_code == 200 and js["Content-Type"].startswith("text/javascript")
    assert css.status_code == 200 and css["Content-Type"].startswith("text/css")
    assert js["Cache-Control"] == "public, max-age=31536000, immutable"
    assert browser.get("/static/app/build.json")["Cache-Control"] == "no-store"
    assert browser.get("/static/app/../../server.py").status_code == 404


def test_no_page_is_translated_by_the_browser():
    """The pages have their own English and Uzbek; a browser's translation rewrites the page's text behind React's back
    and breaks it ("removeChild: the node to be removed is not a child of this node"), so every page says no."""
    for page in sorted(BUILT.glob("*.html")):
        html = page.read_text(encoding="utf-8")
        assert 'translate="no"' in html and '<meta name="google" content="notranslate">' in html, page.name
