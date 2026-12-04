"""hh.uz through hh's employer OAuth from the HR cabinet (hrapp/hh/web.py, client.py), against a fake hh (no network):
the application's keys saved and never shown back; «hh.uz ulash» gives hh's authorize address with a one-time state and
PKCE; the callback bounces once for the Strict cookie, refuses a wrong, replayed, stale or foreign state and exchanges the
right one's code; GET /me names the employer (a job seeker's account refused and forgotten); a renewal hh refuses leaves
«reconnect» on the page; our own sign-in is used over the other system's (HH_TOKEN_SOURCE=rauf); no token, code or secret
reaches an answer, a page or the audit table. Every key, token and employer here is made up."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import stat
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from django.test import Client

from test_employees import (_fresh_throttle, _section_grants, _wildcards_are_askable, account,  # noqa: F401 — fixtures
                            Browser)

from hrapp.envfile import read_env
from hrapp.hh import web
from hrapp.hh.client import TOKENS_FILE, HhClient, Settings, client_for, read_json
from hrapp.apps.operations.models import AuditEntry

pytestmark = pytest.mark.django_db

HR_VIEW = ["hr.pages", "hr.settings.view", "hr.job_information.view"]
HR_EDIT = HR_VIEW + ["hr.settings.edit"]
CLIENT_ID, SECRET = "demo-client-id-7Q", "demo-client-secret-9ZK4"
CODE = "kod-bir-martalik"
SECRETS = (SECRET, CODE, "acc-one-aaaa", "ref-one-bbbb", "acc-two-cccc", "ref-two-dddd")


class FakeHH:
    """hh's /token, /me and /oauth/token as its OpenAPI describes them; a code works once, refresh tokens rotate."""

    def __init__(self):
        self.requests = []
        self.codes = {CODE: ("acc-one-aaaa", "ref-one-bbbb")}
        self.refresh = {"ref-one-bbbb": ("acc-two-cccc", "ref-two-dddd")}
        self.refuse_refresh = ""
        self.employer = True

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        assert request.headers.get("HH-User-Agent")
        if request.method == "POST" and request.url.path == "/token":
            data = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            if data.get("grant_type") == "authorization_code":
                pair = self.codes.pop(data.get("code"), None)
                if pair is None:
                    return httpx.Response(400, json={"error": "invalid_grant", "error_description": "code has already been used"})
                return httpx.Response(200, json={"access_token": pair[0], "refresh_token": pair[1], "expires_in": 1209600})
            if data.get("grant_type") == "refresh_token":
                if self.refuse_refresh:
                    return httpx.Response(400, json={"error": "invalid_grant", "error_description": self.refuse_refresh})
                pair = self.refresh.pop(data.get("refresh_token"), None)
                if pair is None:
                    return httpx.Response(400, json={"error": "invalid_grant", "error_description": "token has already been refreshed"})
                return httpx.Response(200, json={"access_token": pair[0], "refresh_token": pair[1], "expires_in": 1209600})
        if request.method == "DELETE" and request.url.path == "/oauth/token":
            return httpx.Response(204)
        if request.method == "GET" and request.url.path == "/me":
            if not self.employer:
                return httpx.Response(200, json={"is_employer": False, "is_applicant": True})
            return httpx.Response(200, json={"is_employer": True, "employer": {"id": "4242", "name": "Demo Ish Beruvchi MChJ"},
                                             "manager": {"id": "77"}})
        return httpx.Response(404, json={"errors": [{"type": "not_found"}]})


@pytest.fixture
def hh(monkeypatch, settings, tmp_path):
    folder = tmp_path / "company"
    folder.mkdir()
    settings.COMPANY_DIR = folder
    monkeypatch.setenv("COMPANY_DIR", str(folder))
    for name in ("HH_CLIENT_ID", "HH_CLIENT_SECRET", "HH_TOKEN_SOURCE", "HH_REDIRECT_URI", "HH_RAUF_DB"):
        monkeypatch.delenv(name, raising=False)
    fake = FakeHH()
    monkeypatch.setattr(web, "_http", lambda: httpx.Client(transport=httpx.MockTransport(fake.handler)))
    fake.folder = folder
    return fake


@pytest.fixture
def editor(hh):
    account("hhedit", HR_EDIT, "ALL")
    return Browser("hhedit")


def _keys(browser):
    r = browser.post("hh/keys", {"HH_CLIENT_ID": CLIENT_ID, "HH_CLIENT_SECRET": SECRET})
    assert r.status_code == 200, r.content
    return r


def _start(browser) -> str:
    r = browser.post("hh/start")
    assert r.status_code == 200, r.content
    return r.json()["url"]


def _callback(browser, **query):
    return browser.client.get(web.CALLBACK_PATH, dict(query, b="1"))


def _connect(browser) -> dict:
    _keys(browser)
    url = _start(browser)
    q = parse_qs(urlsplit(url).query)
    r = _callback(browser, code=CODE, state=q["state"][0])
    assert r.status_code == 302 and r["Location"].endswith("?hh=ok"), (r.status_code, r.get("Location"))
    return q


def _no_secret(text: str) -> None:
    for s in SECRETS:
        assert s not in text, s


# ------------------------------------------------------------------ keys

def test_keys_are_saved_600_never_shown_back_and_audited_by_name(editor, hh):
    r = _keys(editor)
    _no_secret(r.content.decode())
    env_file = hh.folder / ".env"
    assert read_env(env_file)["HH_CLIENT_SECRET"] == SECRET
    assert stat.S_IMODE(os.stat(env_file).st_mode) == 0o600
    page = editor.get("hh").json()
    assert page["keys"] == {"HH_CLIENT_ID": True, "HH_CLIENT_SECRET": True}
    assert page["connected"] is False and page["canEdit"] is True and page["rauf"] is None
    assert page["redirectUri"].endswith("/oauth/hh/callback")
    _no_secret(json.dumps(page))
    _no_secret(" ".join(json.dumps(a.detail, default=str) for a in AuditEntry.objects.all()))
    assert editor.post("hh/keys", {"HH_TOKEN": "x"}).status_code == 400
    assert editor.post("hh/keys", {"HH_CLIENT_ID": "two words"}).status_code == 400


def test_a_viewer_reads_the_page_but_changes_nothing(hh):
    account("hhview", HR_VIEW, "ALL")
    viewer = Browser("hhview")
    assert viewer.get("hh").json()["canEdit"] is False
    for p in ("hh/keys", "hh/start", "hh/disconnect"):
        assert viewer.post(p, {"HH_CLIENT_ID": CLIENT_ID}).status_code == 403
    assert Client(HTTP_HOST="127.0.0.1").get("/api/hr/hh").status_code == 401


# ------------------------------------------------------------------ start and callback

def test_start_needs_the_keys_then_gives_state_and_pkce_without_the_secret(editor, hh):
    assert editor.post("hh/start").status_code == 409
    _keys(editor)
    url = _start(editor)
    q = parse_qs(urlsplit(url).query)
    assert url.startswith("https://hh.ru/oauth/authorize?") and q["client_id"] == [CLIENT_ID]
    assert q["code_challenge_method"] == ["S256"] and len(q["state"][0]) >= 32
    assert q["redirect_uri"][0].endswith("/oauth/hh/callback")
    _no_secret(url)


def test_callback_from_hh_bounces_once_for_the_strict_cookie(editor, hh):
    r = Client(HTTP_HOST="127.0.0.1").get(web.CALLBACK_PATH, {"code": CODE, "state": "abc"})
    assert r.status_code == 200 and b'http-equiv="refresh"' in r.content and b"b=1" in r.content
    assert r["Referrer-Policy"] == "no-referrer" and r["Cache-Control"] == "no-store"
    r = Client(HTTP_HOST="127.0.0.1").get(web.CALLBACK_PATH, {"code": CODE, "state": "abc", "b": "1"})
    assert r.status_code == 200 and b"refresh" not in r.content
    assert hh.codes                                                   # nobody signed in: the code was not spent


def test_the_right_state_connects_the_employer_with_pkce(editor, hh):
    _connect(editor)
    exchange = next(r for r in hh.requests if r.url.path == "/token")
    form = {k: v[0] for k, v in parse_qs(exchange.content.decode()).items()}
    assert form["grant_type"] == "authorization_code" and form["client_secret"] == SECRET
    start_url = [r for r in hh.requests]                               # the challenge is the verifier's SHA-256
    tok = read_json(hh.folder / TOKENS_FILE)
    assert stat.S_IMODE(os.stat(hh.folder / TOKENS_FILE).st_mode) == 0o600
    assert tok["employer"] == {"id": "4242", "name": "Demo Ish Beruvchi MChJ"} and tok["connected_by"]
    page = editor.get("hh").json()
    assert page["connected"] is True and page["status"] == "connected" and page["employerName"] == "Demo Ish Beruvchi MChJ"
    _no_secret(json.dumps(page))
    _no_secret(" ".join(json.dumps(a.detail, default=str) for a in AuditEntry.objects.all()))
    assert AuditEntry.objects.filter(kind="hr.hh.connected").exists()
    assert start_url


def test_the_verifier_matches_the_challenge(editor, hh):
    _keys(editor)
    q = parse_qs(urlsplit(_start(editor)).query)
    _callback(editor, code=CODE, state=q["state"][0])
    exchange = next(r for r in hh.requests if r.url.path == "/token")
    verifier = parse_qs(exchange.content.decode())["code_verifier"][0]
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert digest == q["code_challenge"][0]


def test_wrong_replayed_stale_and_foreign_states_are_refused(editor, hh, monkeypatch):
    _keys(editor)
    _start(editor)
    r = _callback(editor, code=CODE, state="not-the-one")
    assert r["Location"].endswith("?hh=state") and not any(x.url.path == "/token" for x in hh.requests)
    q = parse_qs(urlsplit(_start(editor)).query)
    assert _callback(editor, code=CODE, state=q["state"][0])["Location"].endswith("?hh=ok")
    assert _callback(editor, code=CODE, state=q["state"][0])["Location"].endswith("?hh=state")   # one use
    q = parse_qs(urlsplit(_start(editor)).query)
    real = time.time
    monkeypatch.setattr(web.time, "time", lambda: real() + web.STATE_SECONDS + 5)
    assert _callback(editor, code=CODE, state=q["state"][0])["Location"].endswith("?hh=state")   # stale
    monkeypatch.setattr(web.time, "time", real)
    q = parse_qs(urlsplit(_start(editor)).query)                       # another account, another session
    account("hhother", HR_EDIT, "ALL")
    other = Browser("hhother")
    assert _callback(other, code=CODE, state=q["state"][0])["Location"].endswith("?hh=state")


def test_hh_refusal_and_a_job_seekers_account(editor, hh):
    _keys(editor)
    q = parse_qs(urlsplit(_start(editor)).query)
    assert _callback(editor, error="access_denied", state=q["state"][0])["Location"].endswith("?hh=denied")
    hh.codes.clear()
    q = parse_qs(urlsplit(_start(editor)).query)
    r = _callback(editor, code=CODE, state=q["state"][0])
    assert r["Location"].endswith("?hh=hh_refused")
    _no_secret(" ".join(json.dumps(a.detail, default=str) for a in AuditEntry.objects.all()))
    hh.codes[CODE] = ("acc-one-aaaa", "ref-one-bbbb")
    hh.employer = False
    q = parse_qs(urlsplit(_start(editor)).query)
    assert _callback(editor, code=CODE, state=q["state"][0])["Location"].endswith("?hh=not_employer")
    assert not (hh.folder / TOKENS_FILE).exists()


# ------------------------------------------------------------------ after: renewal, rauf, disconnect

def test_a_refused_renewal_says_reconnect_on_the_page(editor, hh):
    _connect(editor)
    tok = read_json(hh.folder / TOKENS_FILE)
    tok["expires_at"] = time.time() - 10
    (hh.folder / TOKENS_FILE).write_text(json.dumps(tok))
    hh.refuse_refresh = "token was revoked"
    client = HhClient(Settings.load(hh.folder), http=httpx.Client(transport=httpx.MockTransport(hh.handler)))
    with pytest.raises(Exception):
        client.me()
    page = editor.get("hh").json()
    assert page["connected"] is False and page["status"] == "reconnect" and "invalid_grant" in page["problem"]
    _no_secret(json.dumps(page))


def test_renewal_rotates_the_refresh_token(editor, hh):
    _connect(editor)
    tok = read_json(hh.folder / TOKENS_FILE)
    tok["expires_at"] = time.time() - 10
    (hh.folder / TOKENS_FILE).write_text(json.dumps(tok))
    client = HhClient(Settings.load(hh.folder), http=httpx.Client(transport=httpx.MockTransport(hh.handler)))
    assert client.me()["employer"]["id"] == "4242"
    tok = read_json(hh.folder / TOKENS_FILE)
    assert tok["access_token"] == "acc-two-cccc" and tok["refresh_token"] == "ref-two-dddd"
    assert tok["employer"]["name"] == "Demo Ish Beruvchi MChJ"                     # kept across the renewal


def test_our_own_sign_in_is_used_over_rauf_and_rauf_is_shown_until_then(editor, hh, tmp_path):
    from hrapp.envfile import write_env
    write_env(hh.folder / ".env", {"HH_TOKEN_SOURCE": "rauf", "HH_RAUF_DB": str(tmp_path / "missing.db")})
    page = editor.get("hh").json()
    assert page["rauf"] == {"connected": False}
    assert type(client_for(hh.folder).tokens).__name__ == "RaufTokenStore"
    _connect(editor)
    c = client_for(hh.folder)
    assert type(c.tokens).__name__ == "TokenStore" and c.settings.token_source == "own"
    assert editor.get("hh").json()["connected"] is True


def test_disconnect_revokes_and_forgets(editor, hh):
    _connect(editor)
    r = editor.post("hh/disconnect")
    assert r.status_code == 200 and r.json() == {"connected": False}
    assert any(x.method == "DELETE" for x in hh.requests)
    assert not (hh.folder / TOKENS_FILE).exists()
    assert editor.get("hh").json()["connected"] is False
