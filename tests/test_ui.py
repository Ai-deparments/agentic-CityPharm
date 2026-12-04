"""The live view (`agentco ui`): local-only, key-protected, and it streams what the engine does as it happens."""

from __future__ import annotations

import http.client
import json
import socket
import threading
import time
from pathlib import Path

import pytest

from agentco import service
from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.setup_wizard import save_company
from agentco.config import server as server_module
from agentco.config.server import UIServer

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def ui(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")
    cfg, notes, qs = finalize({"company": {"name": "Demo Burger", "industry_pack": "retail-clothing"}}, load_catalog(ROOT / "marketplace"))
    folder = save_company(tmp_path / "client-demo-burger", cfg, notes, qs)
    gate = threading.Event()
    gate.set()

    def fake_ask(company_dir, question, agent=None, context="", progress=None):
        gate.wait(10)
        progress("ready", org={"agents": "x" * 10000})
        progress("turn_start", agent="leadership.coo", task=question, depth=0)
        progress("llm_start", agent="leadership.coo", step=0, depth=0)
        progress("turn_start", agent="bi.bi", task="Today's sales " * 100, depth=1)
        progress("tool_call", agent="bi.bi", name="pos__sales_summary", input={"date": "2026-09-28"}, result="{...}" * 400, error=False, depth=1)
        progress("turn_end", agent="bi.bi", text="5 sales", tools=["pos__sales_summary"], depth=1)
        progress("turn_end", agent="leadership.coo", text="Bugun 5 ta savdo", tools=["delegate"], depth=0)
        return "Bugun 5 ta savdo", 0.0, "leadership.coo"

    server = UIServer(folder, 0, token="secret-key", ask=fake_ask)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server, gate
    server.shutdown()
    server.server_close()


def request(server, method, path, token=None, host="127.0.0.1", body=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    headers = {"Host": host, "Content-Type": "application/json"}
    if token:
        headers["X-Agentco-Token"] = token
    conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
    res = conn.getresponse()
    data = res.read()
    conn.close()
    return res.status, res.getheader("Content-Security-Policy"), data


def test_a_stalled_connection_gives_its_thread_back(ui):
    """A client that connects and stops sending (here: headers never finished) is dropped after the server's timeout,
    so slow clients cannot pile up its threads. Live events are not cut: they write every 15 s."""
    server, _ = ui
    assert server_module.TIMEOUT == 120
    server._server.timeout = 0.5
    with socket.create_connection(("127.0.0.1", server.server_address[1]), timeout=10) as s:
        s.sendall(b"GET /api/org HTTP/1.1\r\nHost: 127.0.0.1\r\n")
        started, got = time.monotonic(), b""
        try:
            while True:
                chunk = s.recv(1024)
                if not chunk:
                    break
                got += chunk
        except ConnectionResetError:
            pass
        assert time.monotonic() - started < 5 and (not got or got.startswith(b"HTTP/1.1 408"))


def test_page_and_api_are_local_and_key_protected(ui):
    server, _ = ui
    status, csp, html = request(server, "GET", "/")
    assert status == 200 and b"agentco" not in html.lower() or b"Agent Company" in html
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert request(server, "GET", "/api/org")[0] == 401                                    # no key: sign in first
    assert request(server, "GET", "/api/org", token="wrong")[0] == 401
    assert request(server, "GET", "/api/org", token="secret-key", host="evil.example")[0] == 403   # DNS rebinding
    status, _, data = request(server, "GET", "/api/org", token="secret-key")
    org = json.loads(data)
    assert status == 200 and org["company"] == "Demo Burger" and org["entry"] == "leadership.coo"
    assert "leadership.coo" in org["agents"] and org["departments"][0]["id"] == "leadership"
    assert request(server, "POST", "/api/ask", body={"question": "hi"})[0] == 401          # a website cannot start work
    assert request(server, "GET", "/static/../server.py")[0] == 404


def test_question_streams_every_step_then_the_answer(ui):
    server, _ = ui
    status, _, data = request(server, "POST", "/api/ask", token="secret-key", body={"question": "Bugun qancha sotdik?", "agent": None})
    run_id = json.loads(data)["run"]
    status, _, stream = request(server, "GET", f"/api/events?run={run_id}&t=secret-key")
    events = [json.loads(line[6:]) for line in stream.decode().splitlines() if line.startswith("data: ")]
    kinds = [e["kind"] for e in events]
    assert kinds == ["ready", "turn_start", "llm_start", "turn_start", "tool_call", "turn_end", "turn_end", "done"]
    assert "org" not in events[0] and len(events[3]["task"]) <= 600 and len(events[4]["result"]) <= 800
    assert events[4]["input"] == '{"date": "2026-09-28"}' and events[-1]["answer"] == "Bugun 5 ta savdo"


def test_one_question_at_a_time(ui):
    server, gate = ui
    gate.clear()                                                  # the first question is still being answered
    assert request(server, "POST", "/api/ask", token="secret-key", body={"question": "one"})[0] == 200
    assert request(server, "POST", "/api/ask", token="secret-key", body={"question": "two"})[0] == 409
    assert request(server, "POST", "/api/ask", token="secret-key", body={"question": "  "})[0] == 400
    gate.set()
