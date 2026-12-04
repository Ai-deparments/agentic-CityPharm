"""The MCP endpoint (Open Executive, or any MCP client): its tools reach the company through the same engine and store.
Each runs in a worker thread, so a question that takes minutes does not stop the endpoint, and its database calls are
allowed (Django refuses them on an event loop's own thread)."""

from __future__ import annotations

import json

import anyio

from agentco.runtime.mcp_server import build_server
from test_permissions import company


def text_of(result):
    return "".join(getattr(block, "text", "") for block in result.content)


def test_the_mcp_tools_answer_from_the_company_in_a_worker_thread(tmp_path, monkeypatch):
    api, engine, _ = company(tmp_path)
    engine.store.create_approval("hr.head", "Aziz", "pay supplier", 1000, "monthly")
    server = build_server(engine)
    names = {t.name for t in anyio.run(server.list_tools)}
    assert {"ask_department", "org_status", "pending_approvals", "decide_approval", "cost_report"} <= names

    async def call(name, args):                       # on the event loop, as the HTTP endpoint calls them
        return await server.call_tool(name, args)

    pending = json.loads(text_of(anyio.run(call, "pending_approvals", {})))
    assert pending[0]["action"] == "pay supplier" and pending[0]["status"] == "pending"
    report = json.loads(text_of(anyio.run(call, "cost_report", {"days": 7})))
    assert report["today_usd"] == 0 and "by_agent" in report
    refused = json.loads(text_of(anyio.run(call, "decide_approval", {"approval_id": pending[0]["id"], "approved": True,
                                                                      "decided_by": "CEO"})))
    assert "error" in refused and engine.store.pending_approvals()                  # off unless the company switches it on


def test_the_mcp_server_never_turns_on_logs_with_secrets_in_them(tmp_path):
    """MCPServer's default log level (INFO for every logger) once made httpx log each request's address into the
    runtime log, and Telegram's addresses carry the bot token. Logs never hold secrets."""
    import logging
    api, engine, _ = company(tmp_path)
    build_server(engine)
    for name in ("httpx", "httpcore"):
        assert not logging.getLogger(name).isEnabledFor(logging.INFO)


def test_questions_through_mcp_are_the_owners_so_their_approvals_come_back_to_the_owner(tmp_path):
    from agentco.runtime.mcp_server import _owner
    api, engine, _ = company(tmp_path)
    owner = _owner(engine)
    assert owner and owner.get("owner") and str(owner["telegram_id"]) == str(api.owner_chat)
    api.owner_chat = None
    assert _owner(engine) is None                      # not known: the department's approvers are told, as for anyone
