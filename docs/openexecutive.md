# Open Executive in this platform

[Open Executive](https://github.com/SenteLabsAI/OpenExecutive) (Apache 2.0, v0.4.1) is used **unmodified** as the optional CEO layer (`executive.provider: openexecutive`).

## How it is wired

```
Owner ── Telegram DM / OE web ──> Open Executive (CEO)
                                     │ MCP (mcp-proxy → http://org-runtime:8100/mcp)
                                     ▼
                              org-runtime: ask_department · org_status · pending_approvals · decide_approval · cost_report
                                     │
                              department heads → workers → connectors
```

`agentco build` writes `build/<company>/openexecutive/mcp_servers.json` (mounted as `/data/company/mcp_servers.json`) and `persona.md` (the CEO role prompt with Fahim's operating model). Load `persona.md` as a custom voice persona in Open Executive's settings.

Open Executive needs its own env: `ANTHROPIC_API_KEY`, `BACKEND_SHARED_SECRET`, `AUTH_SECRET`, and a separate Telegram bot (`OE_TELEGRAM_BOT_TOKEN`) for the owner's chat. The department bot stays with the runtime.

**Not yet verified end to end:** the image ships `uv`; the `uvx mcp-proxy` bridge from its stdio MCP client to our HTTP MCP server must be tested on the first install.

## What we take from it and what we add

| Open Executive gives | We add around it |
|---|---|
| CEO chat, memory of past decisions, briefs, weekly review | Department tree that does operational work (tool loops per agent, delegation) |
| Authority gate, approval cards, wait-for-human | Amount limits in UZS checked in code |
| Scheduler (daily/weekly), audit, usage log | Hourly and cron schedules, a price table and a daily budget |
| MCP client and server | Connectors for local systems (BILLZ, 1C, Didox, banks, lex.uz …) |
| Slack/Discord/Telegram DM/email | Telegram groups with per-sender identity, Uzbek and Russian |

## Known limits of Open Executive (v0.4.1)

- English UI and prompts; English-only embedding model for its knowledge search.
- Telegram: webhook only, a group acts as one person, no voice, no buttons.
- One company per deployment, single instance (fits our one-server-per-client model).
- Spend "thresholds" are labels that pick an approver, not amounts.
- One maintainer; depends on `SenteLabsAI/extensible-mcp` pinned to a commit.

## If we fork it later

Apache 2.0 allows it, including closed changes. Keep its `LICENSE` and `NOTICE`, mark changed files, and do not call our product "Open Executive". First patches worth making: Uzbek persona and UI strings, a multilingual embedding model (`knowledge/store.py`), and amount-based approvals.
