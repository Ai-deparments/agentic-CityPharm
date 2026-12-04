"""Signing in to the web pages (agentco/auth, docs/web-access.md): Argon2id passwords, staff accounts with roles and
permissions, sessions that only the browser can use, and every page and route closed to whoever may not use it."""

from __future__ import annotations

import argparse
import http.client
import io
import json
import threading
import time
from unittest.mock import patch

import pytest

from agentco.apps.accounts.models import WebSession, WebUser
from agentco.apps.accounts.backends import Throttle
from agentco.apps.accounts.rules import AccountError
from agentco.apps.accounts.services import Auth, seed_owner
from agentco.apps.accounts.passwords import (PasswordError, _b64, _argon2, _scrypt, hash_password, needs_rehash, problem,
                                             verify_password)
from agentco.apps.accounts.permissions import Principal
from agentco.apps.accounts.sessions import LIFETIME
from agentco.envfile import write_env
from agentco.runtime.store import Store, scratch_url
from agentco.apps.pages.services.monitor import Monitor
from agentco.config.server import UIServer
from test_permissions import company

GOOD = "plov-va-choy-har-kuni"
KEY = "one-time-key-from-the-terminal"


# ------------------------------------------------------------------ passwords
def test_passwords_are_argon2id_salted_checked_in_constant_time_and_upgraded():
    first, second = hash_password(GOOD), hash_password(GOOD)
    assert first.startswith("argon2$argon2id$v=19$m=65536,t=3,p=4$") and first != second    # a new salt each time
    assert GOOD not in first and verify_password(GOOD, first) and not verify_password(GOOD + "!", first)
    assert verify_password("ﬁle-cabinet-42", hash_password("file-cabinet-42"))              # the same text, any keyboard
    assert not needs_rehash(first)
    salt = b"0123456789abcdef"
    weak = f"$argon2id$v=19$m=19456,t=2,p=1${_b64(salt)}${_b64(_argon2(GOOD.encode(), salt, 19456, 2, 1, 32))}"
    old = f"$scrypt$ln=14,r=8,p=1${_b64(salt)}${_b64(_scrypt(GOOD.encode(), salt, 14, 8, 1, 32))}"
    assert verify_password(GOOD, weak) and needs_rehash(weak)
    assert verify_password(GOOD, old) and needs_rehash(old)
    assert verify_password(GOOD, "argon2" + weak) and verify_password(GOOD, "phc_scrypt" + old)   # Django's format (0010)
    assert not verify_password(GOOD, "phc_scrypt" + weak) and not verify_password(GOOD, "md5" + weak)
    for broken in ("", "plain-text", "$argon2id$v=19$m=999999999,t=3,p=4$" + first.split("$", 5)[-1], "$md5$x$y", None):
        assert not verify_password(GOOD, broken)
    assert problem("short1") == "pw.short" and problem("aaaaaaaaaaaa") == "pw.simple"
    assert problem("qwertyuiop") == "pw.common" and problem("Password123!") == "pw.common"
    assert problem("aziz-rahimov-2026", "aziz") == "pw.personal" and problem("x" * 300) == "pw.long"
    assert problem(GOOD, "aziz", "aziz@example.uz") is None
    # relaxed: a password an admin types for someone else — only a floor of 8, no other rule
    assert problem("kerasys1", relaxed=True) is None and problem("password12", relaxed=True) is None
    assert problem("short", relaxed=True) == "pw.short8" and problem("x" * 300, relaxed=True) == "pw.long"
    assert problem("short", relaxed=False) == "pw.short"                      # the owner's own sign-in is unchanged


def test_a_department_limited_account_keeps_only_its_departments_pages():
    """within(): an account limited to some departments keeps monitor.view and the permissions of its departments'
    own pages — including a permission shared by several departments (DEPARTMENT_PAGES maps one to many)."""
    import agentco.apps.accounts.permissions as perms
    grants = frozenset({"*"})                                                  # an admin: holds everything
    pages = {"staff.view": ("hr",), "business.view": ("bi", "savdo")}         # business.view shared by two departments
    with patch.object(perms, "DEPARTMENT_PAGES", pages):
        assert perms.within(grants, None) == grants                           # not limited: unchanged
        assert perms.within(grants, frozenset({"bi"})) == frozenset({"monitor.view", "business.view"})
        assert perms.within(grants, frozenset({"savdo"})) == frozenset({"monitor.view", "business.view"})
        assert perms.within(grants, frozenset({"hr"})) == frozenset({"monitor.view", "staff.view"})
        assert perms.within(grants, frozenset({"bi", "hr"})) == frozenset({"monitor.view", "business.view", "staff.view"})
        assert perms.within(frozenset({"monitor.view"}), frozenset({"bi"})) == frozenset({"monitor.view"})  # lacks it: not kept


# ------------------------------------------------------------------ accounts
def test_accounts_sign_in_by_name_or_email_lock_after_wrong_passwords_and_leave_an_audit():
    store = Store()
    auth = Auth(store)
    owner = auth.accounts.create("Aziz.K", GOOD, "Aziz Karimov", "Aziz@Example.uz", ["owner"])
    assert owner["username"] == "aziz.k" and owner["roles"] == ["owner"]
    stored = store.query("SELECT password_hash FROM web_users")[0]["password_hash"]
    assert stored.startswith("argon2$argon2id$") and GOOD not in stored
    with pytest.raises(AccountError) as taken:
        auth.accounts.create("AZIZ.K", GOOD, roles=["viewer"])
    assert taken.value.code == "user.taken"
    with pytest.raises(AccountError) as mail:
        auth.accounts.create("aziz2", GOOD, email="aziz@example.UZ", roles=["viewer"])
    assert mail.value.code == "user.email_taken"
    for bad in ("a", "Aziz Karimov", "aziz@x", "-aziz"):
        with pytest.raises(AccountError):
            auth.accounts.create(bad, GOOD, roles=["viewer"])
    with pytest.raises(PasswordError):
        auth.accounts.create("weak", "1234567890", roles=["viewer"])
    assert auth.accounts.authenticate("aziz.k", GOOD)[1] == "ok"
    assert auth.accounts.authenticate("  AZIZ@example.uz ", GOOD)[1] == "ok"
    assert auth.accounts.authenticate("nobody", GOOD) == (None, "bad")                  # the same answer for both
    assert auth.accounts.authenticate("aziz.k", "wrong-password") == (None, "bad")
    for _ in range(3):
        auth.accounts.authenticate("aziz.k", "wrong-password")
    assert auth.accounts.authenticate("aziz.k", "wrong-password") == (None, "locked")   # the 5th in a row
    assert auth.accounts.authenticate("aziz.k", GOOD) == (None, "locked")               # even the right one waits
    store.execute("UPDATE web_users SET locked_until = now() - interval '1 minute'")
    user, why = auth.accounts.authenticate("aziz.k", GOOD)
    assert why == "ok" and user["failed_logins"] == 0 and user["last_login_at"] is not None
    salt = b"0123456789abcdef"
    store.execute("UPDATE web_users SET password_hash = %s",
                  (f"argon2$argon2id$v=19$m=19456,t=2,p=1${_b64(salt)}${_b64(_argon2(GOOD.encode(), salt, 19456, 2, 1, 32))}",))
    assert auth.accounts.authenticate("aziz.k", GOOD)[1] == "ok"                         # an old hash is renewed
    assert store.query("SELECT password_hash FROM web_users")[0]["password_hash"].startswith("argon2$argon2id$v=19$m=65536,t=3,p=4$")
    kinds = [r["kind"] for r in store.query("SELECT kind FROM audit WHERE agent = 'web' ORDER BY id")]
    assert {"auth.user_created", "auth.login", "auth.login_failed"} <= set(kinds)
    assert not any(GOOD in r["detail"] or "wrong-password" in r["detail"] for r in store.query("SELECT detail FROM audit"))


def test_roles_give_permissions_and_the_company_always_keeps_an_owner():
    store = Store()
    auth = Auth(store)
    owner = auth.accounts.create("owner", GOOD, roles=["owner"])
    admin = auth.accounts.create("admin", GOOD + "1", roles=["admin"])
    viewer = auth.accounts.create("viewer", GOOD + "2", roles=["viewer"])
    with store.using():
        who = {u["username"]: store.manager(WebUser).get(id=u["id"]).principal(1) for u in (owner, admin, viewer)}
    assert who["owner"].can("users.manage") and who["owner"].can("settings.manage")
    assert who["admin"].can("settings.manage") and who["admin"].can("agents.ask") and not who["admin"].can("users.manage")
    assert who["viewer"].allowed() == ("monitor.view", "business.view")
    with pytest.raises(KeyError):
        who["owner"].can("monitor.veiw")                                                  # a typo fails loudly
    area = Principal("staff", 9, "x", permissions=frozenset({"settings.*"}))
    assert area.can("settings.view") and area.can("settings.manage") and not area.can("monitor.view")
    with pytest.raises(AccountError) as last:
        auth.accounts.set_roles(owner["id"], ["admin"])
    assert last.value.code == "owner.last"
    with pytest.raises(AccountError):
        auth.accounts.set_status(owner["id"], "disabled")
    with pytest.raises(AccountError) as unknown:
        auth.accounts.set_roles(viewer["id"], ["boss"])
    assert unknown.value.code == "role.unknown"
    auth.accounts.set_roles(admin["id"], ["owner"])                                       # two owners now: one may go
    auth.accounts.set_roles(owner["id"], ["viewer"])
    assert auth.accounts.get(owner["id"])["roles"] == ["viewer"]
    store.execute("INSERT INTO web_roles (key, name) VALUES ('support', 'Support')")      # a new role is rows, not code
    store.execute("INSERT INTO web_role_permissions (role_id, permission) SELECT id, 'monitor.view' FROM web_roles "
                  "WHERE key = 'support'")
    auth.accounts.set_roles(viewer["id"], ["support"])
    assert [r["key"] for r in auth.accounts.roles()] == ["owner", "admin", "viewer", "installer", "support"]


def test_switching_departments_and_agents_is_our_installers_alone():
    """The owner's decision (2026-10-23): which departments and agents a company runs is what it bought from us, so
    agents.manage is installer-only: '*' (the owner) and 'agents.*' never give it, only a grant of the key itself
    (the built-in role `installer`, our team's accounts)."""
    from agentco.apps.accounts.permissions import BUILTIN_ROLES, INSTALLER_ONLY, allows
    assert INSTALLER_ONLY == {"agents.manage"}
    assert not allows(frozenset({"*"}), "agents.manage") and not allows(frozenset({"agents.*"}), "agents.manage")
    assert allows(frozenset({"agents.manage"}), "agents.manage") and allows(frozenset({"agents.*"}), "agents.ask")
    with pytest.raises(KeyError):
        allows(frozenset({"*"}), "agents.manaj")                                          # still loud on a typo
    store = Store()
    auth = Auth(store)
    made = {key: auth.accounts.create(name, GOOD + key[0], roles=roles) for key, name, roles in (
        ("owner", "egasi", ["owner"]), ("admin", "boshqaruvchi", ["admin"]), ("ours", "ornatuvchi", ["owner", "installer"]))}
    with store.using():
        who = {k: store.manager(WebUser).get(id=u["id"]).principal(1) for k, u in made.items()}
    assert not who["owner"].can("agents.manage") and who["owner"].can("users.manage")
    assert not who["admin"].can("agents.manage") and who["admin"].can("settings.manage")
    assert who["ours"].can("agents.manage") and who["ours"].can("users.manage") and who["ours"].roles == ("installer", "owner")
    assert "agents.manage" not in who["owner"].allowed() and "agents.manage" in who["ours"].allowed()
    roles = {r["key"]: sorted(r["permissions"]) for r in auth.accounts.roles()}
    assert roles == {k: sorted(v) for k, v in BUILTIN_ROLES.items()}                    # the docs say what the rows hold
    assert roles["installer"] == ["*", "agents.manage"]


def test_an_account_is_signed_out_everywhere_and_ended_sessions_are_purged():
    """What runs outside a request (`agentco users signout`, the nightly upkeep). Signing in, idle, lifetime, CSRF and
    the other ways a session ends are Django's sessions: tests/test_django_security.py."""
    store = Store()
    auth = Auth(store)
    user = auth.accounts.create("aziz", GOOD + "x", roles=["viewer"])
    with store.using():
        for n in range(3):
            store.manager(WebSession).open("staff", user["id"], bytes([n + 1]) * 32, LIFETIME)
    assert auth.sessions.end_user(user["id"]) == 3 and auth.sessions.end_user(user["id"]) == 0
    assert auth.sessions.purge() == 0                                                     # ended today: kept for the record
    store.execute("UPDATE web_sessions SET revoked_at = now() - interval '40 days', created_at = now() - interval '41 days', "
                  "last_seen_at = now() - interval '41 days'")
    assert auth.sessions.purge() == 3 and not store.query("SELECT id FROM web_sessions")


def test_throttle_counts_attempts_per_address():
    gate = Throttle(limit=3, window=60)
    assert [gate.allow("1.2.3.4") for _ in range(4)] == [True, True, True, False]
    assert gate.allow("5.6.7.8") and gate.retry_after("1.2.3.4") > 0


# ------------------------------------------------------------------ the web server
class Browser:
    """A minimal browser: keeps the session cookie, sends JSON, can pretend to be another site."""

    def __init__(self, server):
        self.port, self.cookie, self.csrf = server.server_address[1], None, None

    def call(self, method, path, body=None, key=None, csrf=True, origin=None, ctype="application/json", raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        headers = {"Host": f"127.0.0.1:{self.port}"}
        if body is not None or raw is not None:
            headers["Content-Type"] = ctype
        if self.cookie:
            headers["Cookie"] = self.cookie
        if key:
            headers["X-Agentco-Token"] = key
        if csrf and self.csrf and method == "POST":
            headers["X-CSRF-Token"] = self.csrf
        if origin:
            headers["Origin"] = origin
        conn.request(method, path, body=raw if raw is not None else (json.dumps(body) if body is not None else None), headers=headers)
        res = conn.getresponse()
        data = res.read()
        conn.close()
        for cookie in res.headers.get_all("Set-Cookie") or []:
            name, value = cookie.split(";")[0].split("=", 1)
            gone = not value.strip('"') or "max-age=0" in cookie.lower()          # deleted, as a browser reads it
            self.cookie = None if gone else f"{name}={value}"
            self.last_cookie = cookie
        try:
            parsed = json.loads(data) if data else None
        except ValueError:
            parsed = data
        if isinstance(parsed, dict) and parsed.get("csrf"):
            self.csrf = parsed["csrf"]
        return res.status, parsed, res.getheader("Location")


@pytest.fixture()
def site(tmp_path):
    api, engine, _ = company(tmp_path)
    folder = tmp_path / "client-demo"
    asked = []

    def fake_ask(company_dir, question, agent=None, context="", progress=None):
        asked.append(question)
        return "javob", 0.0, "leadership.coo"
    server = UIServer(folder, 0, token=KEY, ask=fake_ask, auth=Auth(engine.store),
                      monitor=Monitor(folder, store=engine.store, org=engine.org))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server, engine, asked
    server.shutdown()
    server.server_close()


def test_no_sign_up_the_owner_is_seeded_and_then_the_terminal_key_opens_nothing(site):
    server, engine, _ = site
    b = Browser(server)
    assert b.call("GET", "/")[0] == 200                                                   # nobody can sign in yet
    assert b.call("GET", "/api/monitor/feed")[0] == 401
    assert b.call("GET", "/api/monitor/feed", key=KEY)[0] == 200                          # the operator at the terminal
    assert b.call("GET", "/api/auth/state")[1]["accounts"] is False
    assert b.call("POST", "/api/auth/bootstrap", {"username": "x", "password": GOOD}, key=KEY)[0] == 404   # no sign-up
    assert b.call("GET", "/api/auth/users", key=KEY)[0] == 403                            # nor accounts from the key
    assert b.call("POST", "/api/auth/users", {"username": "x", "roles": ["owner"]}, key=KEY)[0] == 403
    folder = server.company_dir
    user, password = seed_owner(folder, auth=Auth(engine.store))
    assert user["username"] == "otabek" and user["roles"] == ["owner"] and user["must_change_password"] is True
    assert seed_owner(folder, auth=Auth(engine.store)) is None                            # once only
    assert b.call("GET", "/api/monitor/feed", key=KEY)[0] == 401                          # the key opens nothing now
    assert b.call("GET", "/")[0:3:2] == (302, "/login?next=/")
    assert b.call("GET", "/setup")[0:3:2] == (302, "/login?next=/setup")
    status, me, _ = b.call("POST", "/api/auth/login", {"login": "otabek", "password": password})
    assert status == 200 and me["must_change_password"] is True and "users.manage" in me["permissions"]
    assert "HttpOnly" in b.last_cookie and "SameSite=Strict" in b.last_cookie and "Path=/" in b.last_cookie
    assert "Secure" not in b.last_cookie                                                  # plain HTTP on this computer
    assert b.call("GET", "/api/monitor/feed")[1]["code"] == "auth.password_change"
    assert b.call("POST", "/api/auth/password", {"current": password, "new": GOOD})[0] == 200
    assert b.call("GET", "/")[0] == 200 and b.call("GET", "/api/monitor/feed")[0] == 200
    assert b.call("GET", "/api/auth/me")[1]["username"] == "otabek"
    kinds = [r["kind"] for r in engine.store.query("SELECT kind FROM audit WHERE agent = 'web' ORDER BY id")]
    assert kinds[:3] == ["auth.user_created", "auth.seeded", "auth.login"] and password not in json.dumps(
        engine.store.query("SELECT detail FROM audit"))


def test_seeded_names_come_from_the_owner_in_any_script():
    from agentco.apps.accounts.services import login_name
    assert login_name("Otabek") == "otabek" and login_name("Bekzod Nazarov") == "bekzod"
    assert login_name("Отабек Каримов") == "otabek" and login_name("O'tkir") == "otkir" and login_name("A") == ""


def test_signing_in_changing_things_and_signing_out(site):
    server, engine, asked = site
    Auth(engine.store).accounts.create("egasi", GOOD, "Bekzod", roles=["owner"])
    b = Browser(server)
    assert b.call("POST", "/api/auth/login", {"login": "egasi", "password": "nope-nope-nope"})[1]["code"] == "auth.bad"
    assert b.call("POST", "/api/auth/login", {"login": "nobody", "password": GOOD})[1]["code"] == "auth.bad"
    assert b.call("POST", "/api/auth/login", raw='{"login": "egasi", "password": "' + GOOD + '"}', ctype="text/plain")[0] == 415
    assert b.call("POST", "/api/auth/login", {"login": "egasi", "password": GOOD}, origin="https://evil.example")[0] == 403
    status, me, _ = b.call("POST", "/api/auth/login", {"login": "egasi", "password": GOOD})
    assert status == 200 and me["name"] == "Bekzod" and b.cookie
    assert b.call("POST", "/api/ask", {"question": "salom"}, csrf=False)[1]["code"] == "auth.csrf"
    assert b.call("POST", "/api/ask", {"question": "salom"}, origin="https://evil.example")[1]["code"] == "auth.csrf"
    assert b.call("POST", "/api/ask", {"question": "salom"})[0] == 200 and asked == ["salom"]
    old = b.cookie
    assert b.call("POST", "/api/auth/logout", {})[0] == 200 and b.cookie is None
    b.cookie = old
    assert b.call("GET", "/api/monitor/feed")[0] == 401                                   # that session is over


def test_each_role_opens_only_its_pages_and_a_temporary_password_must_be_replaced(site):
    server, engine, asked = site
    Auth(engine.store).accounts.create("egasi", GOOD, roles=["owner"])
    owner = Browser(server)
    owner.call("POST", "/api/auth/login", {"login": "egasi", "password": GOOD})
    status, made, _ = owner.call("POST", "/api/auth/users", {"username": "malika", "display_name": "Malika", "roles": ["viewer"]})
    temp = made["temporary_password"]
    assert status == 200 and made["user"]["must_change_password"] is True and len(temp) == 19
    users = owner.call("GET", "/api/auth/users")[1]["users"]
    assert {u["username"] for u in users} == {"egasi", "malika"} and not any("password_hash" in u for u in users)
    viewer = Browser(server)
    assert viewer.call("POST", "/api/auth/login", {"login": "malika", "password": temp})[1]["must_change_password"] is True
    assert viewer.call("GET", "/api/monitor/feed")[1]["code"] == "auth.password_change"
    assert viewer.call("GET", "/")[0:3:2] == (302, "/login?next=/")
    assert viewer.call("POST", "/api/auth/password", {"current": "not-it-at-all", "new": GOOD + "m"})[1]["code"] == "auth.current_wrong"
    assert viewer.call("POST", "/api/auth/password", {"current": temp, "new": "short"})[1]["code"] == "pw.short"
    assert viewer.call("POST", "/api/auth/password", {"current": temp, "new": GOOD + "m"})[0] == 200
    assert viewer.call("GET", "/api/monitor/feed")[0] == 200 and viewer.call("GET", "/")[0] == 200
    assert viewer.call("POST", "/api/ask", {"question": "x"})[1]["code"] == "auth.forbidden"
    assert viewer.call("GET", "/setup")[0:3:2] == (302, "/login?denied=/setup")
    assert viewer.call("GET", "/api/setup/overview")[0] == 403
    assert viewer.call("POST", "/api/setup/step", {"action": "company"})[1]["code"] == "auth.forbidden"
    assert viewer.call("GET", "/api/auth/users")[0] == 403 and asked == []
    uid = next(u["id"] for u in users if u["username"] == "malika")
    assert owner.call("POST", f"/api/auth/users/{uid}", {"roles": ["admin"]})[1]["user"]["roles"] == ["admin"]
    assert viewer.call("GET", "/api/setup/overview")[0] == 200                            # a role applies at once
    assert owner.call("POST", f"/api/auth/users/{uid}", {"status": "disabled"})[0] == 200
    assert viewer.call("GET", "/api/monitor/feed")[0] == 401                              # disabled: signed out
    egasi = next(u["id"] for u in users if u["username"] == "egasi")
    assert owner.call("POST", f"/api/auth/users/{egasi}", {"roles": ["viewer"]})[1]["code"] == "owner.last"


def test_the_owner_can_neither_give_the_installer_role_nor_change_an_installers_account(site):
    """Else agents.manage would be one role change away: an owner (users.manage) gives no role that grants what
    they do not hold, and does not change, reset, sign out or switch off an account that holds it."""
    server, engine, _ = site
    auth = Auth(engine.store)
    auth.accounts.create("egasi", GOOD, roles=["owner"])
    ours = auth.accounts.create("ornatuvchi", GOOD + "i", roles=["owner", "installer"])
    owner, installer = Browser(server), Browser(server)
    owner.call("POST", "/api/auth/login", {"login": "egasi", "password": GOOD})
    installer.call("POST", "/api/auth/login", {"login": "ornatuvchi", "password": GOOD + "i"})
    me = owner.call("GET", "/api/auth/me")[1]
    assert "agents.manage" not in me["permissions"]
    assert owner.call("POST", "/api/auth/users", {"username": "jasur", "roles": ["installer"]})[1]["code"] == "user.installer_only"
    assert auth.accounts.find("jasur") is None
    assert owner.call("POST", f"/api/auth/users/{me['id']}", {"roles": ["owner", "installer"]})[1]["code"] == "user.installer_only"
    for body, action in (({"roles": ["owner"]}, ""), ({"status": "disabled"}, ""), ({"display_name": "X"}, ""),
                         ({}, "/password"), ({}, "/signout")):
        status, answer, _ = owner.call("POST", f"/api/auth/users/{ours['id']}{action}", body)
        assert (status, answer["code"]) == (403, "user.installer_only"), (body, action)
    assert auth.accounts.get(ours["id"])["roles"] == ["installer", "owner"]
    assert installer.call("GET", "/api/auth/me")[0] == 200                              # still signed in, unchanged
    status, made, _ = owner.call("POST", "/api/auth/users", {"username": "malika", "roles": ["admin"]})
    assert status == 200 and made["user"]["roles"] == ["admin"]                         # every other account as before
    status, made, _ = installer.call("POST", "/api/auth/users", {"username": "jasur", "roles": ["owner", "installer"]})
    assert status == 200 and made["user"]["roles"] == ["installer", "owner"]            # ours give it
    assert installer.call("POST", f"/api/auth/users/{made['user']['id']}", {"roles": ["viewer"]})[0] == 200


def test_a_refused_or_bodiless_answer_never_leaves_a_body_for_the_next_request(site):
    """A browser sends the next request on the same connection: a POST body the server did not read (a refused
    request, a sign-out) must not be read as the start of that next request."""
    server, engine, _ = site
    Auth(engine.store).accounts.create("egasi", GOOD, roles=["owner"])
    b = Browser(server)
    b.call("POST", "/api/auth/login", {"login": "egasi", "password": GOOD})
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    head = {"Host": "127.0.0.1", "Content-Type": "application/json"}
    conn.request("POST", "/api/ask", body=json.dumps({"question": "x" * 50}), headers=head)       # no session: refused
    res = conn.getresponse()
    res.read()
    assert res.status == 401 and res.getheader("Connection") == "close"
    conn.request("GET", "/api/auth/state", headers={"Host": "127.0.0.1"})                    # a new connection
    res = conn.getresponse()
    assert res.status == 200 and json.loads(res.read())["accounts"] is True
    conn.request("POST", "/api/auth/logout", body="{}",
                 headers={**head, "Cookie": b.cookie, "X-CSRF-Token": b.csrf})               # its body is read
    res = conn.getresponse()
    res.read()
    assert res.status == 200 and res.getheader("Connection") != "close"
    conn.request("GET", "/login", headers={"Host": "127.0.0.1"})                             # the same connection
    res = conn.getresponse()
    assert res.status == 200 and b"/static/app/assets/login-" in res.read()               # the sign-in page (React)
    conn.close()


def test_sign_in_attempts_from_one_address_are_slowed_down(site):
    server, engine, _ = site
    Auth(engine.store).accounts.create("egasi", GOOD, roles=["owner"])
    b = Browser(server)
    codes = [b.call("POST", "/api/auth/login", {"login": "egasi", "password": "guess-" + str(i)})[0] for i in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429


def test_the_live_stream_needs_a_session_too(site):
    server, engine, _ = site
    Auth(engine.store).accounts.create("egasi", GOOD, roles=["owner"])
    b = Browser(server)
    b.call("POST", "/api/auth/login", {"login": "egasi", "password": GOOD})
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    conn.request("GET", f"/api/monitor/stream?t={KEY}", headers={"Host": "127.0.0.1"})
    assert conn.getresponse().status == 401                                               # the key no longer opens it
    conn.close()
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    conn.request("GET", "/api/monitor/stream", headers={"Host": "127.0.0.1", "Cookie": b.cookie})
    res = conn.getresponse()
    assert res.status == 200 and res.readline().startswith(b"data: ")
    res.close()
    conn.close()


def test_live_pages_have_a_limit_and_end_when_the_server_stops(site):
    """Each open live page holds one of the server's threads: past LIVE_PAGES the next is refused (the rest of the
    pages keep answering), and stopping the server ends them instead of waiting for their browsers."""
    from agentco.apps.core.site import LIVE_PAGES
    server, engine, _ = site
    Auth(engine.store).accounts.create("egasi", GOOD, roles=["owner"])
    b = Browser(server)
    b.call("POST", "/api/auth/login", {"login": "egasi", "password": GOOD})
    taken = [server.live_pages.acquire(blocking=False) for _ in range(LIVE_PAGES - 1)]
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    conn.request("GET", "/api/monitor/stream", headers={"Host": "127.0.0.1", "Cookie": b.cookie})
    res = conn.getresponse()
    assert all(taken) and res.status == 200 and res.readline().startswith(b"data: ")    # the last place
    status, answer, _ = b.call("GET", "/api/monitor/stream")
    assert status == 503 and answer["code"] == "web.live_full"
    assert b.call("GET", "/api/monitor/feed")[0] == 200
    for _ in taken:
        server.live_pages.release()
    started = time.monotonic()
    server.shutdown()
    server.server_close()
    assert time.monotonic() - started < 5                                                # not held by the open page
    res.read()                                                                          # its stream has ended
    conn.close()
    assert server.live_pages.acquire(blocking=False)                                     # and its place came back


def test_users_command_adds_lists_and_changes_accounts_without_a_password_on_the_command_line(tmp_path, monkeypatch, capsys):
    from agentco.cli import cmd_users
    company(tmp_path)
    folder = tmp_path / "client-demo"
    write_env(folder / ".env", {"DATABASE_URL": scratch_url()})
    args = lambda action, username=None, **kw: argparse.Namespace(                       # noqa: E731
        action=action, username=username, name=kw.get("name"), email=kw.get("email"), role=kw.get("role"),
        temporary=kw.get("temporary", False), password_stdin=kw.get("stdin", False), company=str(folder))
    assert cmd_users(args("list")) == 0 and "users seed" in capsys.readouterr().out
    assert cmd_users(args("seed")) == 0                                                    # the owner, from company.yaml
    out = capsys.readouterr().out
    assert "otabek" in out and len(out.split(":")[-1].split()[0]) == 19                    # and its one-time password
    assert cmd_users(args("seed")) == 0 and "already" in capsys.readouterr().out            # once only
    monkeypatch.setattr("sys.stdin", io.StringIO(GOOD + "\n"))
    assert cmd_users(args("add", "Bekzod", name="Bekzod Nazarov", stdin=True)) == 0          # later ones: viewers
    assert "bekzod (viewer)" in capsys.readouterr().out
    assert cmd_users(args("add", "aziz", temporary=True)) == 0
    out = capsys.readouterr().out
    assert "aziz (viewer)" in out and len(out.rsplit(" ", 1)[-1].strip()) == 19
    assert cmd_users(args("role", "aziz", role="admin")) == 0
    assert cmd_users(args("role", "otabek", role="viewer")) == 1 and "owner" in capsys.readouterr().out
    assert cmd_users(args("role", "bekzod", role="owner,installer")) == 0                # our account, on the server
    assert "bekzod now has: installer, owner" in capsys.readouterr().out
    monkeypatch.setattr("sys.stdin", io.StringIO(GOOD + "j\n"))
    assert cmd_users(args("add", "jasur", stdin=True, role="installer")) == 0
    assert "jasur (installer)" in capsys.readouterr().out
    assert cmd_users(args("disable", "aziz")) == 0
    cmd_users(args("list"))
    listing = capsys.readouterr().out
    assert "otabek" in listing and "bekzod" in listing and "disabled" in listing and "admin" in listing
    assert cmd_users(args("roles")) == 0
    roles = capsys.readouterr().out
    assert "users.manage" in roles and "installer" in roles and "agents.manage" in roles
