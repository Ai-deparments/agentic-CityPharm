"""Signing in from the company's platform and showing the pages inside it (hrapp/apps/accounts/sso.py, views.sso;
core.middleware: frame-ancestors from HR_EMBED_FROM): a signed one-time link opens the same session as a password
sign-in, and every link that is not genuine, fresh, unused and from this site lands on the sign-in page."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import urlencode

import pytest
from django.test import Client

from hrapp.apps.accounts import sso
from hrapp.apps.accounts.models import WebUser
from hrapp.apps.operations.models import AuditEntry

GOOD = "plov-va-choy-har-kuni"
KEY = "k" * 16 + "-sso-key-for-tests-" + "z" * 16       # 51 characters
REFUSED = "/login?sso=0"


@pytest.fixture(autouse=True)
def sso_key(settings):
    settings.HR_SSO_KEY = KEY
    settings.HR_EMBED_FROM = ""
    sso.USED.clear()
    yield settings
    sso.USED.clear()


def browser(**extra):
    return Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1", **extra)


def account(username, *roles, **fields):
    user = WebUser.objects.create_user(username, GOOD, username.title(), f"{username}@example.uz", list(roles) or ["owner"])
    if fields:
        WebUser.objects.filter(id=user.id).update(**fields)
    return user


def link(u, e=None, n=None, key=KEY, next="/hr/employees", s=None):
    e = str(int(time.time()) + 60 if e is None else e)
    n = n or secrets.token_hex(16)
    s = s or hmac.new(key.encode(), f"{u}\n{e}\n{n}".encode("utf-8"), hashlib.sha256).hexdigest()
    query = {"u": u, "e": e, "n": n, "s": s}
    if next is not None:
        query["next"] = next
    return "/api/auth/sso?" + urlencode(query)


def go(client, url, **headers):
    r = client.get(url, **headers)
    assert r.status_code == 302, r.content
    return r["Location"]


def signed_in_as(client):
    r = client.get("/api/auth/me")
    return r.json().get("username") if r.status_code == 200 else None


def kinds():
    return list(AuditEntry.objects.filter(agent="web").order_by("id").values_list("kind", flat=True))


# ------------------------------------------------------------------ signing in
@pytest.mark.django_db
def test_a_signed_link_opens_the_same_session_as_a_password_and_is_audited():
    account("dilnoza")
    b = browser()
    r = b.get(link("Dilnoza"), HTTP_SEC_FETCH_SITE="same-site")       # the name in any case, as the password sign-in
    assert (r.status_code, r["Location"]) == (302, "/hr/employees")
    cookie = r.cookies["hrapp_session"]
    assert cookie["httponly"] and cookie["samesite"] == "Strict" and cookie["path"] == "/"
    assert signed_in_as(b) == "dilnoza"
    assert b.get("/api/auth/me").json()["must_change_password"] is False
    assert "auth.sso" in kinds()
    detail = json.loads(AuditEntry.objects.filter(kind="auth.sso").get().detail)
    assert detail["user"] == "dilnoza" and KEY not in json.dumps(detail)
    by_mail = browser()
    assert go(by_mail, link("dilnoza@example.uz", next="/hr")) == "/hr"                 # the e-mail, like the password
    assert signed_in_as(by_mail) == "dilnoza"


@pytest.mark.django_db
def test_a_temporary_password_is_replaced_first_as_after_a_password_sign_in():
    account("malika", must_change_password=True)
    b = browser()
    assert go(b, link("malika", next="/hr/time-off")) == "/login?next=/hr/time-off"
    me = b.get("/api/auth/me").json()
    assert me["username"] == "malika" and me["must_change_password"] is True


# ------------------------------------------------------------------ refused
@pytest.mark.django_db
def test_a_wrong_signature_or_key_signs_nobody_in():
    account("dilnoza")
    b = browser()
    assert go(b, link("dilnoza", s="0" * 64)) == REFUSED
    assert go(b, link("dilnoza", key="another-key-of-the-same-length-" + "y" * 20)) == REFUSED
    signed = link("dilnoza")
    assert go(b, signed.replace("u=dilnoza", "u=egasi")) == REFUSED                 # another name, the same signature
    assert go(b, "/api/auth/sso?u=dilnoza") == REFUSED                               # nothing signed at all
    assert signed_in_as(b) is None and "hrapp_session" not in b.cookies


@pytest.mark.django_db
def test_no_key_or_a_short_one_signs_nobody_in(sso_key):
    account("dilnoza")
    b = browser()
    sso_key.HR_SSO_KEY = ""
    assert go(b, link("dilnoza", key="")) == REFUSED
    sso_key.HR_SSO_KEY = "x" * 31
    assert len(sso_key.HR_SSO_KEY) == 31
    assert go(b, link("dilnoza", key=sso_key.HR_SSO_KEY)) == REFUSED
    assert signed_in_as(b) is None


@pytest.mark.django_db
def test_an_expired_link_or_one_living_too_long_is_refused():
    account("dilnoza")
    b = browser()
    now = int(time.time())
    assert go(b, link("dilnoza", e=now - 5)) == REFUSED
    assert go(b, link("dilnoza", e=now + sso.MAX_AHEAD + 60)) == REFUSED
    assert go(b, link("dilnoza", e="soon")) == REFUSED
    assert signed_in_as(b) is None


@pytest.mark.django_db
def test_a_link_opens_once():
    account("dilnoza")
    once = link("dilnoza")
    first, second = browser(), browser()
    assert go(first, once) == "/hr/employees" and signed_in_as(first) == "dilnoza"
    assert go(second, once) == REFUSED and signed_in_as(second) is None
    nonce = secrets.token_hex(8)
    assert go(browser(), link("dilnoza", n=nonce)) == "/hr/employees"
    assert go(browser(), link("dilnoza", n=nonce.upper())) == REFUSED                 # the same nonce in capitals
    assert go(browser(), link("dilnoza", n="abc")) == REFUSED                         # too short
    assert go(browser(), link("dilnoza", n="g" * 32)) == REFUSED                      # not hex


@pytest.mark.django_db
def test_a_link_from_another_site_is_refused():
    """Login CSRF: another site's page could open a genuine link of its own author, signing the victim in as them."""
    account("dilnoza")
    b = browser()
    assert go(b, link("dilnoza"), HTTP_SEC_FETCH_SITE="cross-site") == REFUSED
    assert signed_in_as(b) is None
    for allowed in ("same-origin", "same-site", "none"):
        assert go(browser(), link("dilnoza"), HTTP_SEC_FETCH_SITE=allowed) == "/hr/employees", allowed


@pytest.mark.django_db
def test_an_unknown_disabled_or_locked_account_is_refused_and_audited():
    from datetime import timedelta

    from django.utils import timezone
    account("egasi")
    account("ketgan", status="disabled")
    account("qulf", locked_until=timezone.now() + timedelta(minutes=10))
    for name in ("nobody", "ketgan", "qulf"):
        b = browser()
        assert go(b, link(name)) == REFUSED, name
        assert signed_in_as(b) is None
    whys = [json.loads(d)["why"] for d in AuditEntry.objects.filter(kind="auth.sso_failed").order_by("id")
            .values_list("detail", flat=True)]
    assert whys == ["unknown", "disabled", "locked"] and "auth.sso" not in kinds()
    assert go(browser(), link("egasi\nx")) == REFUSED                                 # no line break in the name


@pytest.mark.django_db
def test_next_stays_on_the_hr_pages():
    account("dilnoza")
    for bad in ("//evil.example/hr/", "https://evil.example/hr/", "/hr//evil.example", "/hr/\\evil.example", "/admin/",
                "/hrx", "/login", "", "/hr/ x", None):
        assert go(browser(), link("dilnoza", next=bad)) == "/hr/", bad
    for good in ("/hr", "/hr/", "/hr/employees?tab=list", "/hr/payroll/employee"):
        assert go(browser(), link("dilnoza", next=good)) == good


# ------------------------------------------------------------------ in a frame of the platform
@pytest.mark.django_db
def test_the_pages_are_framed_by_nobody_unless_hr_embed_from_names_the_platform(sso_key):
    b = browser()
    r = b.get("/api/auth/state")
    assert "frame-ancestors 'none'" in r["Content-Security-Policy"] and r["X-Frame-Options"] == "DENY"
    sso_key.HR_EMBED_FROM = ("http://127.0.0.1:8270  https://App.Example.uz https://x.example.uz/path 'self' * "
                             "https://*.example.uz \"https://q.example.uz\" ftp://f.example.uz http://p.example.uz:99999")
    r = b.get("/api/auth/state")
    assert "frame-ancestors http://127.0.0.1:8270 https://app.example.uz; " in r["Content-Security-Policy"]
    assert "X-Frame-Options" not in r and "'none'" not in r["Content-Security-Policy"].split("frame-ancestors")[1].split(";")[0]
    assert b.get("/api/auth/me")["Content-Security-Policy"] == r["Content-Security-Policy"]       # a refusal too
    sso_key.HR_EMBED_FROM = "javascript:alert(1) https://x.example.uz/"                  # nothing valid: as without it
    r = b.get("/api/auth/state")
    assert "frame-ancestors 'none'" in r["Content-Security-Policy"] and r["X-Frame-Options"] == "DENY"
