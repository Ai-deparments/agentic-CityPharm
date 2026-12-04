"""The web pages always on and on the internet (decisions/013): an always-on service holds their port; Caddy puts them
at the company's own HTTPS address next to its APIs; on that address only signed-in people get in (the one-time key
and the setup page stay on the server); and the setup page's last step makes the first web accounts without locking
the installer out."""

from __future__ import annotations

import http.client
import json
import plistlib
import socket
import threading

import pytest
import yaml

from agentco import public, service
from agentco.apps.accounts.services import Auth
from agentco.catalog import load_catalog
from agentco.switch import read_company, write_company
from agentco.resolver import resolve
from agentco.schema import CompanyConfig
from agentco.apps.pages.services.data import Data
from agentco.config.server import UIServer, serve
from test_api_public import MARKET, Machine, company as api_company, machine_state, site  # noqa: F401 (an autouse fixture)
from test_auth import GOOD
from test_permissions import company as make_company

KEY = "k" * 20


def plan_of(folder):
    return resolve(load_catalog(MARKET), CompanyConfig(**yaml.safe_load((folder / "company.yaml").read_text(encoding="utf-8"))))


def test_the_web_pages_go_on_the_internet_next_to_the_api_and_come_off_again(tmp_path):
    folder, m = api_company(tmp_path), Machine(tmp_path)
    public.publish(folder, "app", "api.client.uz", m.system())
    said = []
    out = public.publish_web(folder, "https://Admin.client.uz/", m.system(), say=lambda key, **kw: said.append(key))
    assert out == {"url": "https://admin.client.uz", "https": True, "pages": True, "log": ""} and "pub.waiting" in said
    caddy = m.path.read_text(encoding="utf-8")
    assert site("api.client.uz", 8300) in caddy and site("admin.client.uz", 8200, public.WEB_BODY) in caddy
    assert yaml.safe_load((folder / "company.yaml").read_text(encoding="utf-8"))["web"] == {"public_url": "https://admin.client.uz"}
    assert plan_of(folder).errors == []
    public.publish(folder, "app", "api2.client.uz", m.system())                  # the API's own change keeps the web pages
    caddy = m.path.read_text(encoding="utf-8")
    assert "admin.client.uz {" in caddy and "api2.client.uz {" in caddy and "\napi.client.uz {" not in caddy
    with pytest.raises(public.PublicError) as taken:                             # one domain, one site
        public.publish_web(folder, "api2.client.uz", m.system())
    assert taken.value.code == "pub.taken"
    off = public.publish_web(folder, None, m.system())
    assert off["url"] == "" and "admin.client.uz" not in m.path.read_text(encoding="utf-8")
    assert "web" not in yaml.safe_load((folder / "company.yaml").read_text(encoding="utf-8"))


def test_the_plan_refuses_a_web_address_that_is_not_https_and_a_port_an_api_has(tmp_path):
    folder = api_company(tmp_path)
    header, data = read_company(folder / "company.yaml")
    data["web"] = {"public_url": "http://admin.client.uz", "port": 8300}
    write_company(folder / "company.yaml", header, data)
    errors = plan_of(folder).errors
    assert any(e.startswith("web: public_url must be the HTTPS address") for e in errors)
    assert any("Front 'app' and the web pages both use port 8300" in e for e in errors)


@pytest.fixture()
def pages(tmp_path):
    api, engine, _ = make_company(tmp_path)
    folder = tmp_path / "client-demo"
    auth = Auth(engine.store)
    server = UIServer(folder, 0, token=KEY, auth=auth, data=Data(folder, MARKET, restart=lambda f: False))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(method, path, host="127.0.0.1", https=False, headers=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=15)
        sent = {"Host": host, **({"X-Forwarded-Proto": "https"} if https else {}), **(headers or {})}
        raw = json.dumps(body) if body is not None else None
        if raw is not None:
            sent["Content-Type"] = "application/json"
        conn.request(method, path, body=raw, headers=sent)
        res = conn.getresponse()
        data = res.read()
        conn.close()
        try:
            parsed = json.loads(data) if data else None
        except ValueError:
            parsed = None
        return res.status, res, parsed
    yield folder, engine, auth, call
    server.shutdown()
    server.server_close()


def test_on_its_public_address_only_signed_in_people_get_in_and_the_key_never_works(pages):
    folder, engine, auth, call = pages
    header, data = read_company(folder / "company.yaml")
    data["web"] = {"public_url": "https://admin.client.uz"}
    write_company(folder / "company.yaml", header, data)
    key = {"X-Agentco-Token": KEY}
    assert call("GET", "/api/auth/me", headers=key)[0] == 200                       # on the server: the key, before accounts
    assert call("GET", "/api/auth/me", host="admin.client.uz", https=True, headers=key)[0] == 401   # never on the internet
    assert call("GET", "/login", host="admin.client.uz")[0] == 403                  # the public name without HTTPS
    status, res, _ = call("GET", "/login", host="admin.client.uz", https=True)
    assert status == 200 and res.getheader("Strict-Transport-Security") == "max-age=31536000"
    status, res, _ = call("GET", "/", host="admin.client.uz", https=True)            # no open pages there, even before accounts
    assert status == 302 and res.getheader("Location").startswith("/login")
    status, res, _ = call("GET", "/setup", host="admin.client.uz", https=True)
    assert status == 302 and res.getheader("Location") == "/"
    assert call("GET", "/api/setup/overview", host="admin.client.uz", https=True)[2]["code"] == "web.local_only"
    assert call("POST", "/api/setup/accounts", host="admin.client.uz", https=True, body={})[2]["code"] == "web.local_only"
    auth.accounts.create("egasi", GOOD, roles=["owner"])
    status, res, _ = call("POST", "/api/auth/login", host="admin.client.uz", https=True, body={"login": "egasi", "password": GOOD},
                          headers={"X-Forwarded-For": "198.51.100.7, 203.0.113.9"})
    cookie = res.getheader("Set-Cookie")
    assert status == 200 and cookie.startswith("__Host-agentco_session=") and "Secure" in cookie and "HttpOnly" in cookie
    detail = json.loads(engine.store.query("SELECT detail FROM audit WHERE kind='auth.login' ORDER BY id DESC LIMIT 1")[0]["detail"])
    assert detail["ip"] == "203.0.113.9"                                              # the hop Caddy saw, not what was claimed
    me = call("GET", "/api/auth/me", host="admin.client.uz", https=True, headers={"Cookie": cookie.split(";")[0]})[2]
    assert me["username"] == "egasi" and me["local"] is False


def test_the_setup_pages_last_step_makes_the_first_accounts_without_locking_the_installer_out(pages):
    folder, engine, auth, call = pages
    key = {"X-Agentco-Token": KEY}
    for body, code in (({"username": "installer", "password": "short"}, "pw.short"),
                       ({"username": "otabek", "password": GOOD}, "web.name_owner"),
                       ({"username": "a b", "password": GOOD}, "user.name_bad")):
        status, _, answer = call("POST", "/api/setup/accounts", headers=key, body=body)
        assert (status, answer["code"]) == (400, code) and auth.accounts.count() == 0      # nothing made, the key still works
    status, res, answer = call("POST", "/api/setup/accounts", headers=key,
                               body={"username": "installer", "name": "Installer", "password": GOOD})
    assert status == 200 and answer["you"] == "installer" and answer["owner"]["username"] == "otabek"
    assert len(answer["owner"]["password"]) >= 10
    cookie = res.getheader("Set-Cookie").split(";")[0]
    assert cookie.startswith("agentco_session=")                                      # on the server: plain HTTP through the tunnel
    assert call("GET", "/api/auth/me", headers=key)[0] == 401                        # the key is closed now
    me = call("GET", "/api/auth/me", headers={"Cookie": cookie})[2]
    assert me["username"] == "installer" and me["roles"] == ["installer", "owner"] and me["local"] is True
    assert "agents.manage" in me["permissions"] and "users.manage" in me["permissions"]   # ours: departments too
    owner = auth.accounts.get(auth.accounts.find("otabek")["id"])
    assert owner["roles"] == ["owner"] and owner["must_change_password"]                 # theirs: everything but that
    assert call("POST", "/api/setup/accounts", headers={"Cookie": cookie}, body={})[0] == 409
    kinds = [r["kind"] for r in engine.store.query("SELECT kind FROM audit WHERE agent='web' ORDER BY id")]
    assert "auth.seeded" in kinds and "auth.user_created" in kinds


def test_only_the_owners_account_when_the_installer_wants_none(pages):
    folder, engine, auth, call = pages
    status, res, answer = call("POST", "/api/setup/accounts", headers={"X-Agentco-Token": KEY}, body={})
    assert status == 200 and answer["you"] is None and answer["owner"]["username"] == "otabek" and res.getheader("Set-Cookie") is None
    assert auth.accounts.count() == 1


def test_the_auto_start_keeps_the_web_pages_running_too(tmp_path):
    folder = api_company(tmp_path)
    unit = service.systemd_unit(folder, "agentco-demo-burger-web", "root", python="/venv/bin/python", web=True)
    assert f"ExecStart=/venv/bin/python -m agentco ui --serve --company {folder}" in unit
    assert "RestartSec=10" in unit and "Description=Agent Company web pages (agentco-demo-burger-web)" in unit
    plist = plistlib.loads(service.launchd_plist(folder, "uz.agentco.demo.web", python="/venv/bin/python", web=True))
    assert plist["ProgramArguments"][-4:] == ["ui", "--serve", "--company", str(folder)] and plist["KeepAlive"]
    assert plist["StandardOutPath"].endswith("logs/web.log")
    dry = service.install_service(folder, dry_run=True)
    if dry["kind"] != "unsupported":                                                  # a machine with systemd or launchd
        assert "--serve" in dry["web_text"] and dry["web_path"].endswith((".web.plist", "-web.service"))


def test_the_service_holds_its_own_port_and_by_hand_the_running_pages_are_named(tmp_path, monkeypatch, capsys):
    folder = api_company(tmp_path)
    monkeypatch.setenv("AGENTCO_LANG", "en")
    busy = socket.socket()
    busy.bind(("127.0.0.1", 0))
    busy.listen(1)
    try:
        assert serve(folder, port=busy.getsockname()[1], strict=True) == 1          # systemd tries again later
        assert "is taken by another program" in capsys.readouterr().out
    finally:
        busy.close()
    monkeypatch.setattr(service, "service_info", lambda d: {"kind": "systemd", "web": {"name": "agentco-x-web"}})
    monkeypatch.setattr(service, "web_up", lambda port, timeout=2.0: True)
    assert serve(folder, open_browser=False) == 0
    assert "The web pages run already (always on): open http://127.0.0.1:8200/" in capsys.readouterr().out


def test_a_company_set_up_before_gets_its_web_secret_from_the_full_check(tmp_path):
    from agentco.envfile import read_env, write_env
    folder = api_company(tmp_path)
    write_env(folder / ".env", {"DATABASE_URL": "postgresql://127.0.0.1:9/nowhere"})          # no DJANGO_SECRET_KEY yet
    assert "dr.web_secret_made" in [code for code, *_ in service.web_health(folder, lambda url: 200)]
    key = read_env(folder / ".env")["DJANGO_SECRET_KEY"]
    assert len(key) >= 50 and read_env(folder / ".env")["DATABASE_URL"].endswith("/nowhere")
    assert "dr.web_secret_made" not in [code for code, *_ in service.web_health(folder, lambda url: 200)]   # once
    assert read_env(folder / ".env")["DJANGO_SECRET_KEY"] == key


def test_the_full_check_says_whether_the_web_pages_run_and_answer_at_their_address(tmp_path, monkeypatch):
    folder = api_company(tmp_path)
    header, data = read_company(folder / "company.yaml")
    data["web"] = {"public_url": "https://admin.client.uz"}
    write_company(folder / "company.yaml", header, data)
    monkeypatch.setattr(service, "service_info", lambda d: {"kind": "systemd", "name": "agentco-x"})   # from before the web unit
    found = {code: ok for code, ok, _, _ in service.web_health(folder, lambda url: 200)}
    assert found == {"dr.web_not_always": False, "dr.web_public_ok": True}
    monkeypatch.setattr(service, "service_info", lambda d: {"kind": "systemd", "web": {"name": "agentco-x-web"}})
    monkeypatch.setattr(service, "web_up", lambda port, timeout=2.0: False)

    def no_https(url):
        raise OSError("certificate verify failed")
    found = {code: ok for code, ok, _, _ in service.web_health(folder, no_https)}
    assert found == {"dr.web_down": False, "dr.web_public_bad": False}


def test_the_terminal_seeds_the_owners_login_after_the_start_and_the_setup_page_leaves_it_to_its_own_step(tmp_path):
    from agentco import setup_wizard
    from test_setup import Script, _installed, deps
    cat = load_catalog(MARKET)
    for web in (False, True):
        (tmp_path / str(web)).mkdir()
        folder = _installed(tmp_path / str(web))
        seeded = []
        d, calls = deps(seed_owner=lambda f: seeded.append(f) or ("otabek", "x" * 12))
        script = Script(["", "", "n"], [])                       # test; start; no auto-start
        console = script.console("en")
        console.web = web
        setup_wizard.menu_action(folder, console, d, cat, 6)     # check and start
        assert calls["start"] == 1 and seeded == ([] if web else [folder])
        assert ("one-time password" in script.text) is not web
