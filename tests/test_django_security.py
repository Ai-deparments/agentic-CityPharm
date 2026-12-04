"""The security of the web pages under Django (decisions/015): every protection the standard-library server had
(docs/web-access.md, decisions/011 and 013), kept — including the ones Django does not give by itself: hashed
session tokens, the lock after wrong passwords, the sign-in throttle, `__Host-` and SameSite=Strict cookies, the
platform's Content-Security-Policy, JSON-only changes, the public address only over Caddy's HTTPS, and the setup page
on the server only. The back office (Django's admin) only reads."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import timedelta

import pytest
from django.test import Client, RequestFactory
from django.utils import timezone

from agentco.apps.accounts.backends import LOGIN_THROTTLE
from agentco.apps.accounts.models import Role, RolePermission, WebSession, WebUser
from agentco.apps.accounts.views import requires
from agentco.apps.core.http import answer
from agentco.apps.core.middleware import CSP
from agentco.apps.operations.models import AuditEntry, Invite

GOOD = "plov-va-choy-har-kuni"
WEEK = 7 * 24 * 3600


@pytest.fixture(autouse=True)
def _fresh_throttle():
    LOGIN_THROTTLE.hits.clear()


@pytest.fixture
def owner(db):
    return WebUser.objects.create_user("egasi", GOOD, "Egasi", "egasi@example.uz", ["owner"])


def browser(**extra):
    return Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1", **extra)        # CSRF checked as in production


def post(client, path, data=None, csrf=None, **extra):
    if csrf:
        extra["HTTP_X_CSRF_TOKEN"] = csrf
    return client.post(path, data=json.dumps({} if data is None else data), content_type="application/json", **extra)


def sign_in(login="egasi", password=GOOD, **extra):
    client = browser(**extra)
    r = post(client, "/api/auth/login", {"login": login, "password": password})
    assert r.status_code == 200, r.content
    return client, r.json()["csrf"]


def cookie(response, name):
    return response.cookies.get(name)


# ------------------------------------------------------------------ who may reach the pages
@pytest.mark.django_db
def test_only_this_computer_and_its_own_names_reach_the_pages():
    assert Client(REMOTE_ADDR="203.0.113.7", HTTP_HOST="127.0.0.1").get("/api/auth/state").status_code == 403
    r = Client(HTTP_HOST="evil.example").get("/api/auth/state")                    # DNS rebinding
    assert r.status_code == 403 and r.json() == {"error": "host"}
    for host in ("127.0.0.1", "localhost:8200", "[::1]:8200", "LOCALHOST"):
        assert Client(HTTP_HOST=host).get("/api/auth/state").status_code == 200, host


@pytest.mark.django_db
def test_the_public_address_only_over_caddys_https_and_never_the_setup_page(settings, tmp_path):
    (tmp_path / "company.yaml").write_text("company: {name: Test}\nweb:\n  public_url: https://admin.client.uz\n",
                                           encoding="utf-8")
    settings.COMPANY_DIR = tmp_path
    public = Client(HTTP_HOST="admin.client.uz")
    assert public.get("/api/auth/state").status_code == 403                        # plain HTTP: not through Caddy
    caddy = Client(HTTP_HOST="admin.client.uz", HTTP_X_FORWARDED_PROTO="https")
    state = caddy.get("/api/auth/state")
    assert state.status_code == 200 and state.json()["local"] is False
    assert caddy.get("/setup")["Location"] == "/"
    refused = caddy.post("/api/setup/start", "{}", content_type="application/json")
    assert refused.status_code == 404 and refused.json()["code"] == "web.local_only"
    assert browser().get("/api/auth/state").json()["local"] is True
    assert browser().post("/api/setup/start", "{}", content_type="application/json").status_code == 404   # no such route yet
    assert "web.local_only" not in browser().post("/api/setup/start", "{}", content_type="application/json").content.decode()


@pytest.mark.django_db
def test_every_answer_carries_the_security_headers():
    plain = browser().get("/api/auth/state")
    assert plain["Content-Security-Policy"] == CSP and "script-src 'self'" in CSP and "frame-ancestors 'none'" in CSP
    assert plain["Cache-Control"] == "no-store" and plain["X-Content-Type-Options"] == "nosniff"
    assert plain["Referrer-Policy"] == "same-origin" and plain["X-Frame-Options"] == "DENY"
    assert "Strict-Transport-Security" not in plain
    secure = browser(HTTP_X_FORWARDED_PROTO="https").get("/api/auth/state")
    assert secure["Strict-Transport-Security"] == "max-age=31536000"
    refused = Client(HTTP_HOST="evil.example").get("/api/auth/state")
    assert refused["Content-Security-Policy"] == CSP and refused["Cache-Control"] == "no-store"


# ------------------------------------------------------------------ signing in
@pytest.mark.django_db
def test_signing_in_takes_json_from_this_site_only_within_a_size_and_a_rate(owner):
    c = browser()
    r = post(c, "/api/auth/login", {"login": "egasi", "password": GOOD}, HTTP_ORIGIN="https://evil.example")
    assert r.status_code == 403 and r.json()["code"] == "auth.csrf"
    assert c.post("/api/auth/login", {"login": "egasi", "password": GOOD}).status_code == 415      # a form: refused
    big = post(c, "/api/auth/login", {"login": "egasi", "password": "x" * 20000})
    assert big.status_code == 413 and big.json()["code"] == "web.too_big"
    guesser = browser(HTTP_X_FORWARDED_FOR="10.0.0.9, 198.51.100.7")
    for _ in range(10):
        assert post(guesser, "/api/auth/login", {"login": "nobody", "password": "guess-guess-guess"}).status_code == 401
    slowed = post(guesser, "/api/auth/login", {"login": "egasi", "password": GOOD})
    assert slowed.status_code == 429 and slowed.json()["code"] == "auth.throttled"
    other = browser(HTTP_X_FORWARDED_FOR="10.0.0.9, 198.51.100.8")                   # another address is not slowed
    assert post(other, "/api/auth/login", {"login": "egasi", "password": GOOD}).status_code == 200


@pytest.mark.django_db
def test_wrong_passwords_lock_the_account_unknown_names_answer_the_same_and_everything_is_audited(owner):
    c = browser(HTTP_X_FORWARDED_FOR="203.0.113.50")
    assert post(c, "/api/auth/login", {"login": "nobody", "password": GOOD}).json()["code"] == "auth.bad"
    assert post(c, "/api/auth/login", {"login": "egasi", "password": "wrong-password-1"}).json()["code"] == "auth.bad"
    for _ in range(3):
        post(c, "/api/auth/login", {"login": "egasi", "password": "wrong-password-1"})
    assert post(c, "/api/auth/login", {"login": "egasi", "password": "wrong-password-1"}).json()["code"] == "auth.locked"
    assert post(c, "/api/auth/login", {"login": "EGASI@example.uz", "password": GOOD}).json()["code"] == "auth.locked"
    WebUser.objects.filter(pk=owner.pk).update(locked_until=timezone.now() - timedelta(minutes=1))
    assert post(c, "/api/auth/login", {"login": "EGASI@example.uz", "password": GOOD}).status_code == 200
    WebUser.objects.create_user("bosh", GOOD + "2", roles=["viewer"])
    WebUser.objects.filter(username="bosh").update(status="disabled")
    assert post(browser(), "/api/auth/login", {"login": "bosh", "password": GOOD + "2"}).json()["code"] == "auth.disabled"
    details = list(AuditEntry.objects.filter(agent="web").values_list("kind", "detail"))
    kinds = {k for k, _ in details}
    assert {"auth.user_created", "auth.login_failed", "auth.login"} <= kinds
    assert not any(GOOD in d or "wrong-password-1" in d for _, d in details)               # never a password
    assert any(k == "auth.login" and json.loads(d)["ip"] == "203.0.113.50" for k, d in details)   # what Caddy saw
    WebUser.objects.update(status="disabled")
    assert post(browser(), "/api/auth/login", {"login": "egasi", "password": GOOD}).json()["code"] == "auth.no_accounts"


# ------------------------------------------------------------------ sessions
@pytest.mark.django_db
def test_the_cookie_is_httponly_strict_and_the_database_keeps_only_its_hash(owner):
    anonymous = browser()
    for path in ("/api/auth/state", "/api/auth/me"):
        r = anonymous.get(path)
        assert not r.cookies, path                                                 # nobody signed in: no cookie
    assert WebSession.objects.count() == 0
    c = browser()
    r = post(c, "/api/auth/login", {"login": "egasi", "password": GOOD})
    jar = cookie(r, "agentco_session")
    assert jar is not None and cookie(r, "__Host-agentco_session") is None
    assert jar["httponly"] and jar["samesite"] == "Strict" and not jar["secure"]
    assert WEEK - 5 <= int(jar["max-age"]) <= WEEK                                 # the week from the sign-in
    row = WebSession.objects.get()
    assert bytes(row.token_hash) == hashlib.sha256(jar.value.encode()).digest() and row.realm == "staff"
    stored = json.dumps(row.data) + (row.ip or "") + (row.user_agent or "")
    assert jar.value not in stored and len(jar.value) >= 43                         # 256 random bits, never stored
    secure = browser(HTTP_X_FORWARDED_PROTO="https")
    jar = cookie(post(secure, "/api/auth/login", {"login": "egasi", "password": GOOD}), "__Host-agentco_session")
    assert jar is not None and jar["secure"] and jar["path"] == "/" and not jar["domain"] and jar["samesite"] == "Strict"
    assert secure.get("/api/auth/me").status_code == 200


@pytest.mark.django_db
def test_a_session_ends_when_idle_after_its_lifetime_at_sign_out_and_when_the_account_is_disabled(owner):
    c, _ = sign_in()
    assert c.get("/api/auth/me").status_code == 200
    WebSession.objects.update(last_seen_at=timezone.now() - timedelta(hours=13))
    gone = c.get("/api/auth/me")
    assert gone.status_code == 401 and gone.cookies["agentco_session"].value == ""        # the browser forgets it
    c, _ = sign_in()
    WebSession.objects.filter(revoked_at__isnull=True).update(created_at=timezone.now() - timedelta(days=8),
                                                              expires_at=timezone.now() - timedelta(seconds=1))
    assert c.get("/api/auth/me").status_code == 401
    c, csrf = sign_in()
    out = post(c, "/api/auth/logout", csrf=csrf)
    assert out.status_code == 200 and out.cookies["agentco_session"].value == ""
    assert c.get("/api/auth/me").status_code == 401
    assert WebSession.objects.filter(revoked_at__isnull=False).count() == 1               # kept for the record
    c, _ = sign_in()
    WebUser.objects.filter(pk=owner.pk).update(status="disabled")
    assert c.get("/api/auth/me").status_code == 401


@pytest.mark.django_db
def test_a_change_needs_this_sessions_csrf_value(owner):
    a, csrf_a = sign_in()
    b, csrf_b = sign_in()
    no_token = post(a, "/api/auth/logout")
    assert no_token.status_code == 403 and no_token.json()["code"] == "auth.csrf"
    assert post(a, "/api/auth/logout", csrf=csrf_b).status_code == 403                    # another session's value
    me = a.get("/api/auth/me").json()
    assert post(a, "/api/auth/logout", csrf=me["csrf"]).status_code == 200
    nobody = post(browser(), "/api/auth/logout", csrf=csrf_a)
    assert nobody.status_code == 401 and nobody.json()["code"] == "auth.required"


@pytest.mark.django_db
def test_a_password_change_ends_the_other_sessions_and_keeps_this_one(owner):
    a, csrf = sign_in()
    b, _ = sign_in()
    wrong = post(a, "/api/auth/password", {"current": "not-it-at-all", "new": "yangi-parol-2026-kuz"}, csrf=csrf)
    assert wrong.status_code == 400 and wrong.json()["code"] == "auth.current_wrong"
    weak = post(a, "/api/auth/password", {"current": GOOD, "new": "short"}, csrf=csrf)
    assert weak.status_code == 400 and weak.json()["code"] == "pw.short"
    key = a.cookies["agentco_session"].value
    done = post(a, "/api/auth/password", {"current": GOOD, "new": "yangi-parol-2026-kuz"}, csrf=csrf)
    assert done.status_code == 200 and a.cookies["agentco_session"].value != key          # this one goes on, new key
    assert a.get("/api/auth/me").status_code == 200 and b.get("/api/auth/me").status_code == 401
    assert post(browser(), "/api/auth/login", {"login": "egasi", "password": "yangi-parol-2026-kuz"}).status_code == 200
    assert AuditEntry.objects.filter(kind="auth.password_changed").exists()


@pytest.mark.django_db
def test_someone_who_must_choose_a_password_can_do_only_that(owner):
    WebUser.objects.create_user("yangi", "bir-martalik-parol-1", roles=["admin"], temporary=True)
    c, csrf = sign_in("yangi", "bir-martalik-parol-1")
    me = c.get("/api/auth/me").json()
    assert me["must_change_password"] is True and me["roles"] == ["admin"]
    view = requires("monitor.view")(lambda request: answer({"ok": True}))
    request = RequestFactory().get("/api/monitor/feed")
    request.user = WebUser.objects.get(username="yangi")
    assert json.loads(view(request).content)["code"] == "auth.password_change"
    assert post(c, "/api/auth/password", {"current": "bir-martalik-parol-1", "new": "endi-ozimniki-2026"}, csrf=csrf).status_code == 200
    request.user = WebUser.objects.get(username="yangi")
    assert json.loads(view(request).content) == {"ok": True}


# ------------------------------------------------------------------ what each account may do
@pytest.mark.django_db
def test_code_checks_permission_keys_never_roles(owner):
    admin = WebUser.objects.create_user("admin", GOOD + "1", roles=["admin"])
    viewer = WebUser.objects.create_user("viewer", GOOD + "2", roles=["viewer"])
    assert all(owner.has_perm(p) for p in ("monitor.view", "users.manage", "backoffice.view", "people.manage"))
    assert admin.has_perm("people.manage") and not admin.has_perm("users.manage") and not admin.has_perm("backoffice.view")
    assert not owner.has_perm("agents.manage") and not admin.has_perm("agents.manage")    # installer-only
    assert viewer.has_perm("monitor.view") and not viewer.has_perm("agents.ask")
    role = Role.objects.create(key="setup-team", name="Setup team")
    RolePermission.objects.create(role=role, permission="settings.*")
    WebUser.objects.create_user("sozlovchi", GOOD + "3", roles=["setup-team"])
    setup = WebUser.objects.get(username="sozlovchi")
    assert setup.has_perm("settings.view") and setup.has_perm("settings.manage") and not setup.has_perm("monitor.view")
    with pytest.raises(KeyError):
        viewer.has_perm("monitor.veiw")                                                   # a misspelt check fails loudly
    assert owner.has_perm("conversations.view_message") and not owner.has_perm("conversations.delete_message")
    assert not viewer.has_perm("conversations.view_message")
    WebUser.objects.filter(pk=owner.pk).update(status="disabled")
    assert not WebUser.objects.get(pk=owner.pk).has_perm("monitor.view")


@pytest.mark.django_db
def test_the_old_pages_contract_is_kept(owner):
    c = browser()
    assert set(c.get("/api/auth/state").json()) == {"company", "lang", "local", "accounts", "database", "signed_in",
                                                    "must_change_password"}
    shape = {"realm", "id", "name", "username", "roles", "permissions", "departments", "must_change_password", "csrf"}
    signed = post(c, "/api/auth/login", {"login": "egasi", "password": GOOD}).json()
    assert set(signed) == shape and signed["realm"] == "staff" and signed["roles"] == ["owner"]
    assert signed["departments"] is None                                   # every department: as before
    assert set(c.get("/api/auth/me").json()) == shape | {"local"}
    sessions = c.get("/api/auth/sessions").json()["sessions"]
    assert len(sessions) == 1 and sessions[0]["current"] is True


# ------------------------------------------------------------------ the back office
INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)(?![^>]*type=\"application/json\")[^>]*>", re.I)
INLINE_HANDLER = re.compile(r"<[a-z][^>]*\son[a-z]+\s*=", re.I)


@pytest.mark.django_db
def test_the_back_office_reads_only_for_backoffice_view_and_never_shows_a_secret(owner):
    from agentco.apps.conversations.models import Chat, Conversation, Message
    from agentco.apps.people.models import Participant
    who = Participant.objects.create(kind="member", member_name="Aziz", display_name="Aziz")
    chat = Chat.objects.create(front="main", external_id="7", kind="private")
    talk = Conversation.objects.create(chat=chat, agent="hr.head")
    msg = Message.objects.create(conversation=talk, participant=who, direction="in", status="answered", body="Ta'til qachon?")
    Invite.objects.create(code="SIRLI-KOD-12345", name="Malika", role="member")
    c, _ = sign_in()
    for path in ("/admin/", "/admin/conversations/message/", f"/admin/conversations/message/{msg.id}/change/",
                 "/admin/operations/invite/", "/admin/accounts/websession/", "/admin/monitor/questionanswer/",
                 "/admin/conversations/message/?q=ta%27til", "/admin/operations/auditentry/"):
        page = c.get(path)
        html = page.content.decode()
        assert page.status_code == 200, path
        assert not INLINE_SCRIPT.search(html) and not INLINE_HANDLER.search(html), path      # the CSP holds
        assert "SIRLI-KOD-12345" not in html and "_csrftoken" not in html, path
    assert c.post(f"/admin/conversations/message/{msg.id}/delete/").status_code == 403    # nobody deletes messages
    assert c.get("/admin/conversations/message/add/").status_code == 403
    assert Message.objects.filter(pk=msg.pk).exists()
    viewer = WebUser.objects.create_user("viewer", GOOD + "2", roles=["viewer"])
    v, _ = sign_in("viewer", GOOD + "2")
    first = v.get("/admin/")
    assert first.status_code == 302 and first["Location"].startswith("/admin/login/")
    assert v.get(first["Location"])["Location"] == "/login?next=/admin/"                  # the platform's sign-in page
    assert browser().get("/admin/login/?next=//evil.example")["Location"] == "/login?next=/admin/"
    assert viewer.is_staff is False


@pytest.mark.django_db
def test_the_back_office_never_reads_a_whole_big_table(owner):
    """Messages, runs, audit and usage grow without bound: their pages are counted up to a cap, searched through the
    full-text index and filtered without a DISTINCT over every row."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from agentco.apps.conversations.models import Chat, Conversation, Message
    from agentco.apps.people.models import Participant
    who = Participant.objects.create(kind="member", member_name="Aziz", display_name="Aziz")
    talk = Conversation.objects.create(chat=Chat.objects.create(front="main", external_id="7", kind="private"), agent="hr.head")
    Message.objects.create(conversation=talk, participant=who, direction="in", status="answered", body="Ta'til qachon?")
    c, _ = sign_in()
    with CaptureQueriesContext(connection) as seen:
        for path in ("/admin/conversations/message/", "/admin/conversations/run/", "/admin/operations/auditentry/",
                     "/admin/operations/usagerecord/", "/admin/monitor/questionanswer/",
                     "/admin/conversations/message/?created_at__gte=2026-01-01+00%3A00%3A00%2B00%3A00"):
            assert c.get(path).status_code == 200, path
        found = c.get("/admin/conversations/message/?q=ta%27til")
    assert "Ta&#x27;til qachon?" in found.content.decode()                         # the words were found
    big = ('"messages"', '"runs"', '"audit"', '"usage"', '"question_answers"')
    for sql in (q["sql"].lower() for q in seen.captured_queries):
        if any(t in sql for t in big):
            assert " like " not in sql and "distinct" not in sql, sql
            assert "count(*)" not in sql or "limit" in sql, sql
