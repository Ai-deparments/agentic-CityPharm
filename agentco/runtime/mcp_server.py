"""Expose the company's departments as MCP tools, so Open Executive (the CEO layer) or any MCP client can use them.

Tools: ask_department, org_status, pending_approvals, decide_approval, cost_report.
Served over streamable HTTP at /mcp (the `mcp` package 2.x, MCPServer). Each tool runs in a worker thread, never on
the server's event loop: a question takes minutes, and Django refuses a database call made on the loop's own thread.
"""

from __future__ import annotations

import json
import logging
import os


def _owner(engine):
    """The owner as a person (CompanyAPI.person by the owner's chat): MCP speaks for the owner, so approvals its
    questions make are the owner's to confirm, like a question the owner asks in the bot. None when it is not known."""
    api = getattr(getattr(engine, "hub", None), "api", None)
    chat = str(getattr(api, "owner_chat", None) or "").strip()
    if api is None or not chat.isdigit():
        return None
    try:
        return api.person(telegram_id=int(chat))
    except Exception:  # noqa: BLE001 — without it the department's approvers are told, as for anyone
        return None


def build_server(engine):
    from mcp.server.mcpserver import MCPServer

    mcp = MCPServer("company", log_level="WARNING")    # its default, INFO for every logger, made the HTTP client log
    for name in ("httpx", "httpcore"):                  # each request's address, and Telegram's has the bot token in it
        logging.getLogger(name).setLevel(logging.WARNING)

    @mcp.tool()
    def ask_department(department: str, question: str) -> str:
        """Ask a department (its head agent answers, delegating to its team). department = id like 'taminot', or 'coo'."""
        agent = "leadership.coo" if department in ("coo", "leadership") else engine.head_of(department)
        if not agent:
            return f"Department '{department}' is not installed. Installed: {', '.join(engine.org['departments'])}"
        with engine.asking(_owner(engine)):            # an approval it makes comes back to the owner to confirm
            return engine.run(agent, question, context="Question from the CEO").text

    @mcp.tool()
    def org_status() -> str:
        """Installed departments and agents with their managers."""
        return json.dumps({d: v["agents"] for d, v in engine.org["departments"].items()}, ensure_ascii=False)

    @mcp.tool()
    def pending_approvals() -> str:
        """Approvals waiting for a decision."""
        return json.dumps(engine.store.pending_approvals(), ensure_ascii=False, default=str)

    @mcp.tool()
    def decide_approval(approval_id: int, approved: bool, decided_by: str) -> str:
        """Approve or reject a pending request (only on the owner's explicit instruction)."""
        # A model behind MCP deciding spending is what a prompt injection would aim for, and this endpoint has no login
        # of its own: decisions belong to the owner and the approvers in their bot, unless the company switches it on.
        if os.environ.get("AGENTCO_MCP_APPROVALS") != "on":
            return json.dumps({"error": "approvals are decided by the owner or the approver in their bot (/approve N); "
                                        "AGENTCO_MCP_APPROVALS=on in .env lets MCP decide them"})
        if approved and engine.store.frozen():          # frozen: approvals wait (docs/permissions.md → Freeze)
            engine.store.audit("mcp", "frozen_refused", {"what": "approve", "id": approval_id})
            return json.dumps({"error": "the company is frozen: approvals wait until the owner unfreezes it"})
        row = engine.store.decide_approval(approval_id, approved, f"{decided_by} (MCP)")
        if row is None:
            return json.dumps({"error": f"approval #{approval_id} is not pending"})
        engine.store.audit("mcp", "approval_decided", {"id": approval_id, "approved": approved, "by": decided_by})
        done = engine.run_approved(approval_id) if approved else None        # the change runs now, like from a bot
        return json.dumps({"id": approval_id, "status": "approved" if approved else "rejected", "result": done},
                          ensure_ascii=False, default=str)

    @mcp.tool()
    def cost_report(days: int = 30) -> str:
        """Model cost per agent for the last N days, and today's spend against the daily budget."""
        return json.dumps({"by_agent": engine.store.cost_by_agent(days), "today_usd": round(engine.store.spent_today(), 4),
                           "daily_budget_usd": engine.budget}, ensure_ascii=False)

    return mcp
