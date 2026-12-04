"""The setup page (`agentco setup --web`): the terminal wizard's own steps, answered in a browser — plus the company's zip
from the office, the license, documents — local only, behind the one-time key. Runs offline (test_setup's fakes)."""

from __future__ import annotations

import http.client
import io
import json
import threading
import time
import zipfile
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

import pytest
import yaml

from agentco import companyfile

from agentco import service
from agentco.catalog import load_catalog
from agentco.envfile import read_env
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.schema import CompanyConfig
from agentco.setup_wizard import save_company
from agentco.config.server import UIServer
from agentco.apps.pages.services.setup import Setup, SetupError

from test_setup import MARKET, OWNER_MSG, FakeTelegram, deps

TOKEN = "setup-page-key"


@pytest.fixture(autouse=True)
def private_state(tmp_path, monkeypatch):
    """Never touch this checkout's own .agentco/ pointer or a real key."""
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def company(folder: Path) -> Path:
    cfg, notes, qs = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, load_catalog(MARKET))
    return save_company(folder, cfg, notes, qs)


def next_prompt(session, timeout: float = 15):
    """The question the step is waiting on, or None once the step has ended."""
    deadline = time.time() + timeout
    with session.cond:
        while time.time() < deadline:
            if session.pending:
                return session.events[session.pending["n"] - 1]
            if session.state != "running":
                return None
            session.cond.wait(0.2)
    raise AssertionError(f"no question came: {session.events[-3:]}")


def finished(session, timeout: float = 30) -> str:
    deadline = time.time() + timeout
    with session.cond:
        while session.state == "running" and time.time() < deadline:
            session.cond.wait(0.2)
    return session.state


def answer_all(session, answers, limit: int = 80) -> str:
    """Answer every question: from `answers` by its key, else as the person pressing OK would (the default)."""
    for _ in range(limit):
        p = next_prompt(session)
        if p is None:
            break
        value = answers.get(p["key"], "" if p["kind"] == "secret" else p.get("default", ""))
        assert session.answer(p["n"], value), p
    return finished(session)


@pytest.fixture()
def page(tmp_path):
    servers = []

    def make(folder=None):
        setup = Setup(folder, deps_factory=lambda c: deps()[0], marketplace=MARKET, home=tmp_path / "agentco")
        server = UIServer(None, 0, token=TOKEN, setup=setup)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return server

    yield make
    for server in servers:
        if server.setup.session is not None:
            server.setup.session.cancel()
        server.shutdown()
        server.server_close()


def call(server, method, path, body=None, raw=None, token=TOKEN, host="127.0.0.1"):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=30)
    headers = {"Host": host}
    if token:
        headers["X-Agentco-Token"] = token
    payload = None
    if raw is not None:
        payload, headers["Content-Type"] = raw, "application/octet-stream"
    elif body is not None:
        payload, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    conn.request(method, path, body=payload, headers=headers)
    res = conn.getresponse()
    data = res.read()
    conn.close()
    try:
        return res.status, json.loads(data)
    except ValueError:
        return res.status, data


def office_zip(folder: Path, top: str = "client-acme", extra=None) -> bytes:
    """The company folder as the office zips it (`zip -r client-acme.zip client-acme`), with a macOS leftover."""
    src = company(folder)
    (src / "knowledge" / "narxlar.md").write_text("Lavash 32 000", encoding="utf-8")
    (src / "run").mkdir()
    (src / "run" / "agentco.pid").write_text("123")                 # another machine's state: never unpacked
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted(src.rglob("*")):
            arc = f"{top}/{p.relative_to(src).as_posix()}"
            if p.is_dir():
                z.writestr(arc + "/", "")
            else:
                z.write(p, arc)
        z.writestr("__MACOSX/._company.yaml", "x")
        for name, content in (extra or {}).items():
            z.writestr(name, content)
    return buf.getvalue()


# ------------------------------------------------------------------ the wizard, answered on the page

def test_a_new_company_is_set_up_entirely_from_the_page(tmp_path):
    d, calls = deps()
    setup = Setup(tmp_path / "client-shifo", deps_factory=lambda c: d, marketplace=MARKET)
    assert setup.current() is None
    s = setup.start("new", "en")
    state = answer_all(s, {"co.name": "Shifo", "co.desc": "12 pharmacies in Tashkent", "co.branches": "Chilonzor, Yunusobod",
                           "key.ask": "sk-ant-test", "tg.want": False, "tg.owner_name": "Aziz"})
    assert state == "done", s.events[-4:]
    folder = setup.current()
    assert folder == (tmp_path / "client-shifo").resolve()
    assert read_env(folder / ".env")["ANTHROPIC_API_KEY"] == "sk-ant-test"
    assert calls["suggest"] == 1 and calls["smoke"] == 1 and calls["start"] == 1 and calls["service"] == 1
    kinds = [e["kind"] for e in s.events]
    assert kinds.count("step") == 8 and kinds[-1] == "end"
    asked = {e.get("key") for e in s.events if e["kind"] in ("ask", "secret", "yes", "choose")}
    assert not asked & {"org.edit", "con.ask_real", "con.env", "kn.copy"}          # the web pages do these later
    lines = [e.get("text", "") for e in s.events]
    assert any(t.startswith("Departments (✓ = included)") for t in lines)             # shown on the page, not switched
    assert any("on the web pages (Connections)" in t for t in lines) and any("(Knowledge)" in t for t in lines)
    said = json.dumps(s.events, ensure_ascii=False)
    assert "sk-ant-test" not in said                                   # a key never goes back to the page
    assert "what did it spend today" not in said                       # the terminal's command list stays in the terminal


def test_a_wrong_key_then_a_good_one_and_the_page_never_sees_either(tmp_path):
    folder = company(tmp_path / "client-demo-burger")
    setup = Setup(folder, deps_factory=lambda c: deps()[0], marketplace=MARKET)
    s = setup.start("key", "en")
    p = next_prompt(s)
    assert p["kind"] == "secret" and p["key"] == "key.ask" and "leave it empty" in p["label"]   # the page's own wording
    assert s.answer(p["n"], "sk-ant-wrong")
    p = next_prompt(s)
    assert p["kind"] == "yes" and p["key"] == "key.retry"
    assert s.answer(p["n"], True)
    p = next_prompt(s)
    assert s.answer(p["n"], "sk-ant-test")
    p = next_prompt(s)
    assert p["kind"] == "ask" and p["key"] == "budget.ask"
    assert s.answer(p["n"], "15")
    assert finished(s) == "done"
    assert read_env(folder / ".env")["ANTHROPIC_API_KEY"] == "sk-ant-test"
    assert companyfile.load(folder / "company.yaml")["llm"]["daily_budget_usd"] == 15
    said = json.dumps(s.events)
    assert "sk-ant-test" not in said and "sk-ant-wrong" not in said
    hidden = [e for e in s.events if e["kind"] == "answer" and e["secret"]]
    assert len(hidden) == 2 and all(e["value"] is None for e in hidden)


def test_departments_are_switched_with_the_page_switches(tmp_path):
    folder = company(tmp_path / "client-demo-burger")
    setup = Setup(folder, deps_factory=lambda c: deps()[0], marketplace=MARKET)
    s = setup.start("org", "en")
    p = next_prompt(s)
    assert p["key"] == "org.edit"
    rows = [e for e in s.events if e["kind"] == "departments"][-1]["rows"]
    off = next(r for r in rows if not r["on"])
    assert s.answer(p["n"], f"+{off['n']}")
    p = next_prompt(s)
    assert next(r for r in [e for e in s.events if e["kind"] == "departments"][-1]["rows"] if r["id"] == off["id"])["on"]
    assert s.answer(p["n"], "")                                         # Done
    assert finished(s) == "done"
    data = companyfile.load(folder / "company.yaml")
    assert off["id"] in resolve(load_catalog(MARKET), CompanyConfig(**data)).departments


def test_the_owner_gets_a_qr_code_of_the_bot_to_scan(tmp_path):
    from agentco import qr
    folder = company(tmp_path / "client-demo-burger")
    tg = FakeTelegram([OWNER_MSG])
    setup = Setup(folder, deps_factory=lambda c: deps(tg=tg)[0], marketplace=MARKET)
    s = setup.start("telegram", "en")
    state = answer_all(s, {"tg.want": True, "tg.token": "123:ABC", "tg.owner_found": True, "tg.groups_want": False})
    assert state == "done", s.events[-3:]
    shown = [e for e in s.events if e["kind"] == "qr"]
    assert len(shown) == 1 and shown[0]["url"] == "https://t.me/shifo_ai_bot" and "camera" in shown[0]["label"]
    assert shown[0]["rows"] == qr.rows("https://t.me/shifo_ai_bot")             # rows of 0/1 only: the page draws it
    kinds = [e["kind"] for e in s.events]
    assert kinds.index("qr") < next(i for i, e in enumerate(s.events) if e.get("key") == "tg.owner_found")
    owner = companyfile.load(folder / "company.yaml")["people"][0]
    assert owner["telegram_id"] == 555 and owner["owner"] is True
    assert "123:ABC" not in json.dumps(s.events)                                 # the bot token never goes back either


def test_a_step_is_stopped_from_the_page_and_one_runs_at_a_time(tmp_path):
    folder = company(tmp_path / "client-demo-burger")
    setup = Setup(folder, deps_factory=lambda c: deps()[0], marketplace=MARKET)
    s = setup.start("telegram", "en")
    p = next_prompt(s)
    assert p["key"] == "tg.want"
    with pytest.raises(SetupError) as busy:
        setup.start("key", "en")
    assert busy.value.status == 409
    with pytest.raises(SetupError):
        setup.service_action("start", "en")                             # the dashboard waits while a step is open
    assert not s.answer(p["n"] + 1, True)                               # not the question being asked
    s.cancel()
    assert finished(s) == "stopped" and s.events[-1] == {"n": len(s.events), "kind": "end", "state": "stopped", "error": ""}
    assert not s.answer(p["n"], True)
    again = setup.start("key", "en")                                    # the next step may start now
    assert next_prompt(again)["key"] == "key.ask"
    again.cancel()
    assert finished(again) == "stopped"


# ------------------------------------------------------------------ the page's server

def test_the_setup_page_is_local_and_key_protected(page, tmp_path):
    server = page(company(tmp_path / "client-demo-burger"))
    status, html = call(server, "GET", "/setup", token=None)
    assert status == 200 and b"/static/app/assets/setup-" in html                       # the setup page (React)
    assert call(server, "GET", "/api/setup/overview", token=None)[0] == 401
    assert call(server, "GET", "/api/setup/overview", token="wrong")[0] == 401
    assert call(server, "GET", "/api/setup/overview", host="evil.example")[0] == 403        # DNS rebinding
    assert call(server, "POST", "/api/setup/step", body={"action": "key"}, token=None)[0] == 401
    assert call(server, "POST", "/api/setup/company", raw=b"x" * 10, token=None)[0] == 401
    status, data = call(server, "GET", "/api/setup/overview?lang=en")
    c = data["company"]
    assert status == 200 and c["name"] == "Demo Burger" and c["key"] is False and c["telegram"] is False
    assert c["running"] is False and c["db"]["ok"] is False and {"id", "name"} <= set(c["teams"][0])
    status, data = call(server, "GET", "/api/setup/doctor?lang=en")
    fixes = " ".join(i["fix"] for i in data["items"] if not i["ok"])
    assert status == 200 and "on this page" in fixes and "./bin/agentco start" not in fixes


def test_a_step_runs_over_http_and_streams_its_events(page, tmp_path):
    server = page(company(tmp_path / "client-demo-burger"))
    status, data = call(server, "POST", "/api/setup/step?lang=en", body={"action": "telegram"})
    assert status == 200
    sid = data["session"]
    s = server.setup.find(sid)
    p = next_prompt(s)
    assert call(server, "POST", "/api/setup/step?lang=en", body={"action": "key"})[0] == 409
    assert call(server, "POST", "/api/setup/answer", body={"session": sid, "n": p["n"] + 5, "value": True})[0] == 409
    assert call(server, "POST", "/api/setup/answer", body={"session": "nope", "n": p["n"], "value": True})[0] == 409
    assert call(server, "POST", "/api/setup/answer", body={"session": sid, "n": p["n"], "value": False})[0] == 200
    p = next_prompt(s)
    assert p["key"] == "tg.owner_name"
    assert call(server, "POST", "/api/setup/answer", body={"session": sid, "n": p["n"], "value": "Aziz"})[0] == 200
    assert finished(s) == "done"
    owner = companyfile.load(server.setup.current() / "company.yaml")["people"][0]
    assert owner == {"name": "Aziz", "telegram_id": None, "owner": True}
    status, stream = call(server, "GET", f"/api/setup/events?session={sid}&from=0&t={TOKEN}", token=None)
    events = [json.loads(line[6:]) for line in stream.decode().splitlines() if line.startswith("data: ")]
    assert [e["n"] for e in events] == list(range(1, len(events) + 1)) and events[-1]["kind"] == "end"
    status, stream = call(server, "GET", f"/api/setup/events?session={sid}&from={len(events) - 1}&t={TOKEN}", token=None)
    assert [json.loads(line[6:])["kind"] for line in stream.decode().splitlines() if line.startswith("data: ")] == ["end"]
    assert call(server, "GET", f"/api/setup/events?session={sid}&from=0", token=None)[0] == 401


def test_the_company_from_the_office_is_unpacked_once_and_safely(page, tmp_path):
    server = page(None)
    status, data = call(server, "GET", "/api/setup/overview")
    assert status == 200 and data["company"] is None and data["home"] == str(tmp_path / "agentco")
    assert call(server, "POST", "/api/setup/step", body={"action": "key"})[0] == 409          # nothing to change yet
    assert call(server, "POST", "/api/setup/company", raw=b"not a zip")[0] == 400
    status, data = call(server, "POST", "/api/setup/company?lang=en", raw=office_zip(tmp_path / "e", extra={"../escape.txt": "x"}))
    assert status == 400 and "leaves its folder" in data["error"]
    assert not (tmp_path / "escape.txt").exists() and not (tmp_path / "agentco").exists()
    empty = io.BytesIO()
    with zipfile.ZipFile(empty, "w") as z:
        z.writestr("notes.txt", "hello")
    status, data = call(server, "POST", "/api/setup/company?lang=en", raw=empty.getvalue())
    assert status == 400 and "no company.yaml" in data["error"]
    status, data = call(server, "POST", "/api/setup/company?lang=en", raw=office_zip(tmp_path / "ok"))
    assert status == 200, data
    target = tmp_path / "agentco" / "client-acme"
    assert (target / "company.yaml").exists() and (target / "knowledge" / "narxlar.md").exists()
    assert (target / "packages").is_dir()                                 # empty folders come along
    assert not (target / "run").exists() and not (tmp_path / "agentco" / "__MACOSX").exists()
    assert not list((tmp_path / "agentco").glob(".upload-*"))            # nothing half unpacked is left behind
    status, data = call(server, "GET", "/api/setup/overview")
    assert data["company"]["name"] == "Demo Burger" and data["company"]["documents"] == [{"path": "narxlar.md", "size": 13}]
    status, data = call(server, "POST", "/api/setup/company?lang=en", raw=office_zip(tmp_path / "again"))
    assert status == 409 and "One company per server" in data["error"]


def test_the_license_is_checked_before_it_is_installed(page, tmp_path):
    from agentco import licensing as L
    L.keygen("test")                                                      # conftest points it at this test's folders
    folder = company(tmp_path / "client-demo-burger")
    server = page(folder)
    cat = load_catalog(MARKET)
    cfg = companyfile.load(folder / "company.yaml")
    doc = L.issue(resolve(cat, CompanyConfig(**cfg)), cat, date.today() + timedelta(days=30), customer="Demo Burger")
    tampered = json.loads(json.dumps(doc))
    tampered["payload"]["valid_until"] = "2099-12-31"
    status, data = call(server, "POST", "/api/setup/license?lang=en", raw=json.dumps(tampered).encode())
    assert status == 400 and "changed after it was signed" in data["error"]
    other = dict(cfg, company=dict(cfg["company"], id="someone-else"))
    status, data = call(server, "POST", "/api/setup/license?lang=en",
                        raw=json.dumps(L.issue(resolve(cat, CompanyConfig(**other)), cat, date.today() + timedelta(days=30))).encode())
    assert status == 400 and "another company" in data["error"]
    assert not (folder / "license.json").exists() and not (folder / ".license-upload.json").exists()
    status, data = call(server, "POST", "/api/setup/license?lang=en", raw=json.dumps(doc).encode())
    assert status == 200 and "installed" in data["message"] and data["restart"] is False
    assert call(server, "GET", "/api/setup/overview")[1]["company"]["license"]["state"] == "valid"


def test_documents_go_to_everyone_or_one_department_as_utf8(page, tmp_path):
    folder = company(tmp_path / "client-demo-burger")
    server = page(folder)
    dept = next(d for d in json.loads(service.ensure_build(folder).read_text(encoding="utf-8"))["departments"] if d != "leadership")
    status, data = call(server, "POST", f"/api/setup/documents?name=narxlar.csv&dept={dept}&lang=en",
                        raw="Лаваш;32000\n".encode("cp1251"))                 # an Excel export in Windows-1251
    assert status == 200 and data["documents"] == [{"path": f"{dept}/narxlar.csv", "size": len("Лаваш;32000\n".encode("utf-8"))}]
    assert (folder / "knowledge" / dept / "narxlar.csv").read_text(encoding="utf-8") == "Лаваш;32000\n"
    for name in ("../x.md", "evil.sh", ".hidden.md", "a/b.md"):
        assert call(server, "POST", f"/api/setup/documents?name={quote(name)}", raw=b"x")[0] == 400, name
    assert call(server, "POST", "/api/setup/documents?name=x.md&dept=nope", raw=b"x")[0] == 400
    assert call(server, "POST", "/api/setup/documents/delete", body={"path": "../company.yaml"})[0] == 404
    assert (folder / "company.yaml").exists()
    status, data = call(server, "POST", "/api/setup/documents/delete", body={"path": f"{dept}/narxlar.csv"})
    assert status == 200 and data["documents"] == [] and not (folder / "knowledge" / dept / "narxlar.csv").exists()


def test_the_terminal_says_how_to_open_the_page_from_another_computer(tmp_path, monkeypatch, capsys):
    from agentco.config import server as ui
    monkeypatch.setenv("SSH_CONNECTION", "203.0.113.9 50000 198.51.100.7 22")
    monkeypatch.setenv("AGENTCO_LANG", "en")
    monkeypatch.setattr(ui.UIServer, "serve_forever", lambda self, poll_interval=0.5: (_ for _ in ()).throw(KeyboardInterrupt()))
    opened = []
    monkeypatch.setattr(ui.webbrowser, "open", opened.append)
    assert ui.serve_setup(str(tmp_path / "client-new"), port=0) == 0
    out = capsys.readouterr().out
    assert "/setup#t=" in out and "ssh -L" in out and "@198.51.100.7" in out and not opened   # no browser on a server


def test_a_company_can_start_with_just_a_name_and_be_described_later(tmp_path):
    from agentco.checks import Check
    d, calls = deps()
    setup = Setup(tmp_path / "client-shifo", deps_factory=lambda c: d, marketplace=MARKET)
    s = setup.start("new", "en")
    state = answer_all(s, {"co.name": "Shifo", "co.desc": "", "key.ask": "sk-ant-test", "tg.want": False,
                           "tg.owner_name": "Aziz"})
    assert state == "done", s.events[-4:]
    folder = setup.current()
    assert companyfile.load(folder / "company.yaml")["company"]["description"] == ""
    asked = [e.get("key") for e in s.events]
    assert "org.suggest" not in asked and "org.template" in asked and calls["suggest"] == 0   # a template instead
    assert setup.overview("en")["company"]["described"] is False
    ok = lambda key, models: Check(True, "claude.ok")                                         # noqa: E731
    assert "dr.not_described" in [c for c, *_ in service.doctor(folder, check_claude=ok)]
    later = setup.start("company", "en")                                    # "Company details" on the page, any time
    assert answer_all(later, {"co.desc": "12 pharmacies in Tashkent; stock runs out"}) == "done"
    assert setup.overview("en")["company"]["described"] is True
    assert "dr.described" in [c for c, *_ in service.doctor(folder, check_claude=ok)]
