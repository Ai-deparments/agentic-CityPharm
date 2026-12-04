"""hh OAuth: the sign-in link, the code exchange, refresh, logout — and that no token ever reaches the screen or a log."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import stat
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from hrapp.hh import auth, cli
from hrapp.hh.client import HhError, TOKEN_URL

SECRET = "SECRET-client-secret-9f8e7d"
CLIENT_ID = "CLIENTID-abc123"
REDIRECT = "https://other-system.example.uz/hh/callback"
ME = {"id": "5001", "is_employer": True, "first_name": "Ism", "last_name": "Familiya", "email": "boss@example.uz",
      "employer": {"id": "777", "name": "Demo Kompaniya"}, "manager": {"id": "9001"}}


def _link_query(url: str) -> dict:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def test_login_link_has_state_and_pkce_but_no_secret(make_client, clock):
    client = make_client()
    url = auth.start(client.settings, clock())
    q = _link_query(url)
    assert url.startswith("https://hh.ru/oauth/authorize?")
    assert q["response_type"] == "code" and q["client_id"] == CLIENT_ID and q["redirect_uri"] == REDIRECT
    assert len(q["state"]) >= 20 and q["code_challenge_method"] == "S256"
    assert SECRET not in url
    pending = client.settings.company_dir / auth.PENDING_FILE
    assert stat.S_IMODE(pending.stat().st_mode) == 0o600


def test_code_exchange_saves_tokens_600_and_employer(make_client, fake, clock):
    client = make_client()
    url = auth.start(client.settings, clock())
    q = _link_query(url)
    fake.on("POST", "/token", lambda r: fake.token_answer(1209600))
    fake.on("GET", "/me", ME)
    st = auth.finish(client, f"{REDIRECT}?code=CODE-one-time-123&state={q['state']}")
    token_req = [r for r in fake.requests if r.method == "POST"][0]
    assert str(token_req.url) == TOKEN_URL
    form = fake.form(token_req)
    assert form["grant_type"] == "authorization_code" and form["code"] == "CODE-one-time-123"
    assert form["client_id"] == CLIENT_ID and form["client_secret"] == SECRET and form["redirect_uri"] == REDIRECT
    challenge = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
    assert challenge == q["code_challenge"]
    me_req = [r for r in fake.requests if r.url.path == "/me"][0]
    assert me_req.headers["Authorization"] == "Bearer ACCESS-1-zz"
    assert me_req.headers["HH-User-Agent"] == "HrApp/1.0 (it@example.uz)"
    assert me_req.url.params["host"] == "hh.uz"
    f = client.tokens.path
    assert stat.S_IMODE(f.stat().st_mode) == 0o600
    saved = json.loads(f.read_text())
    assert saved["employer"] == {"id": "777", "name": "Demo Kompaniya"} and saved["refresh_token"] == "REFRESH-1-yy"
    assert "Familiya" not in f.read_text() and "boss@example.uz" not in f.read_text()   # the manager's person is not kept
    assert st["connected"] and st["employer"]["id"] == "777"
    assert "ACCESS" not in json.dumps(st) and "REFRESH" not in json.dumps(st)
    assert not (client.settings.company_dir / auth.PENDING_FILE).exists()


def test_bare_code_is_accepted_and_state_mismatch_is_refused(make_client, fake, clock):
    client = make_client()
    auth.start(client.settings, clock())
    with pytest.raises(HhError) as e:
        auth.finish(client, f"{REDIRECT}?code=X1&state=someone-elses")
    assert e.value.kind == "oauth" and not fake.requests
    auth.start(client.settings, clock())
    fake.on("POST", "/token", lambda r: fake.token_answer())
    fake.on("GET", "/me", ME)
    assert auth.finish(client, "  CODEbare42  ")["connected"]


def test_denied_and_expired_pending(make_client, clock):
    client = make_client()
    auth.start(client.settings, clock())
    with pytest.raises(HhError, match="access_denied"):
        auth.finish(client, f"{REDIRECT}?error=access_denied&state=x")
    auth.start(client.settings, clock())
    clock.t += auth.PENDING_TTL + 1
    with pytest.raises(HhError, match="15 minutes"):
        auth.finish(client, "CODE")


def test_code_used_by_another_system_is_explained_without_secrets(make_client, fake, clock):
    client = make_client()
    q = _link_query(auth.start(client.settings, clock()))
    # hh echoing what it got must not leak it
    fake.on("POST", "/token", httpx.Response(400, json={"error": "invalid_grant",
                                                        "error_description": f"code has already been used {SECRET}"}))
    with pytest.raises(HhError) as e:
        auth.finish(client, f"{REDIRECT}?code=USED-CODE-77&state={q['state']}")
    assert "invalid_grant" in str(e.value) and SECRET not in str(e.value)
    assert "once" in str(e.value)


def test_refresh_after_expiry_then_read(make_client, fake, clock, connect):
    client = make_client()
    connect(client, expires_in=60)
    clock.t += 61
    fake.on("POST", "/token", lambda r: fake.token_answer())
    fake.on("GET", "/me", ME)
    client.me()
    post = [r for r in fake.requests if r.method == "POST"][0]
    assert fake.form(post) == {"grant_type": "refresh_token", "refresh_token": "REFRESH-0-yy"}
    get = [r for r in fake.requests if r.method == "GET"][0]
    assert get.headers["Authorization"] == "Bearer ACCESS-1-zz"
    saved = client.tokens.load()
    assert saved["refresh_token"] == "REFRESH-1-yy" and saved["employer"]["id"] == "777"   # employer kept


def test_no_refresh_before_expiry(make_client, fake, clock, connect):
    client = make_client()
    connect(client, expires_in=3600)
    fake.on("GET", "/me", ME)
    client.me()
    assert [r.method for r in fake.requests] == ["GET"]


def test_token_expired_answer_refreshes_once(make_client, fake, clock, connect):
    client = make_client()
    connect(client)
    fake.on("GET", "/me", httpx.Response(403, json={"errors": [{"type": "oauth", "value": "token_expired"}]}), ME)
    fake.on("POST", "/token", lambda r: fake.token_answer())
    assert client.me()["employer"]["id"] == "777"
    assert [r.method for r in fake.requests] == ["GET", "POST", "GET"]


def test_revoked_sign_in_says_login_again(make_client, fake, connect):
    client = make_client()
    connect(client)
    fake.on("GET", "/me", httpx.Response(403, json={"errors": [{"type": "oauth", "value": "token_revoked"}]}))
    with pytest.raises(HhError) as e:
        client.me()
    assert e.value.kind == "not_connected" and "hrapp hh login" in str(e.value)


def test_cli_login_status_logout_never_print_tokens(make_client, fake, clock, capsys, caplog):
    caplog.set_level(logging.DEBUG)
    client = make_client()
    fake.on("POST", "/token", lambda r: fake.token_answer())
    fake.on("GET", "/me", ME)
    fake.on("DELETE", "/oauth/token", httpx.Response(204))
    # the interactive paste: the link is made in the same call, so the state is read back first
    q = {}
    original = auth.start

    def start(*a, **kw):
        url = original(*a, **kw)
        q.update(_link_query(url))
        return url
    auth.start, saved = start, auth.start
    try:
        import builtins
        real_input = builtins.input
        builtins.input = lambda prompt="": f"{REDIRECT}?code=CODE-cli-5&state={q['state']}"
        try:
            assert cli.main(["login"], client=client) == 0
        finally:
            builtins.input = real_input
    finally:
        auth.start = saved
    assert cli.main(["status"], client=client) == 0
    assert cli.main(["status", "--json", "--live"], client=client) == 0
    assert cli.main(["logout", "--revoke"], client=client) == 0
    assert cli.main(["status"], client=client) == 2
    out = capsys.readouterr().out + "\n".join(r.getMessage() for r in caplog.records)
    assert "Demo Kompaniya" in out
    verifier = fake.form([r for r in fake.requests if r.method == "POST"][0])["code_verifier"]
    for secret in ("ACCESS-1", "REFRESH-1", SECRET, "CODE-cli-5", verifier):
        assert secret not in out
    assert not client.tokens.path.exists()
    revoke = [r for r in fake.requests if r.method == "DELETE"][0]
    assert str(revoke.url) == "https://api.hh.ru/oauth/token"


def test_cli_without_settings_names_what_is_missing(tmp_path, capsys, fake, clock):
    from hrapp.hh.client import HhClient, Settings
    d = tmp_path / "c"
    d.mkdir()
    client = HhClient(Settings.load(d, env={}), http=fake.http(), clock=clock, sleep=clock.sleep)
    assert cli.main(["login"], client=client) == 2
    out = capsys.readouterr().out
    assert "HH_CLIENT_ID" in out and "HH_CLIENT_SECRET" in out and "HH_REDIRECT_URI" in out
    assert not fake.requests


def test_cli_login_davom_keeps_the_first_link_and_reads_the_code_from_stdin(make_client, fake, clock, monkeypatch):
    """`login --davom` must not make a new link (that would replace the state and verifier the code belongs to), and
    the code never comes through argv."""
    import io
    client = make_client()
    fake.on("POST", "/token", lambda r: fake.token_answer())
    fake.on("GET", "/me", ME)
    q = _link_query(auth.start(client.settings, clock()))
    monkeypatch.setattr(auth, "start", lambda *a, **kw: pytest.fail("--davom made a new link"))
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{REDIRECT}?code=CODE-davom-1&state={q['state']}\n"))
    assert cli.main(["login", "--davom"], client=client) == 0
    sent = fake.form(next(r for r in fake.requests if r.url.path == "/token"))
    assert sent["code"] == "CODE-davom-1" and sent.get("code_verifier")
    with pytest.raises(SystemExit):
        cli.main(["login", "--code", "CODE-x"], client=client)          # no code in argv any more
