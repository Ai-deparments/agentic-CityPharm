# Extending the platform

Start with [framework.md](framework.md). Every piece below has a generator: `agentco make package|department|agent|connector`.

## Add a package (a feature that snaps into every install)

1. `agentco make package <id>` (for every client) or `agentco make package <id> --into ../clients/client-x/packages` (one client only).
2. Declare its tools, grants and config in `package.yaml`; implement them in `provider.py` with the hooks in `agentco/runtime/packages.py`.
3. Add it to the industry templates that should bring it (`packs/*.yaml` → `packages:`), or let companies `agentco add <id>`.
4. Tests like `tests/test_framework.py::test_runtime_knowledge_rag_snaps_in`; `make test web-catalog docs`.

## Add an agent to a department

1. Create `marketplace/departments/<dept>/agents/<id>.yaml` (copy a sibling). Set `reports_to` if its manager is not the head.
2. Give it only the tools it needs. Capabilities it uses must have a connector.
3. `make test` (the catalog check fails on broken references), `make web-catalog docs`.

A client switches it on with `departments: {<dept>: {agents: {<id>: on}}}` if `default: false`.

## Add a department

1. `marketplace/departments/<id>/department.yaml` + an `agents/head.yaml` + workers.
2. Suggest it in the packs where it fits (`departments: {<id>: true}`).
3. `make test web-catalog docs`.

## Add a connector (a new outside system)

1. `marketplace/connectors/<id>/connector.yaml` with the capability, tool list and data policy.
2. Implement `tools.py` with a `TOOLS = {name: function}` dict. Functions take keyword arguments, return JSON-able data, and raise on bad input. Start with `mock` data (copy real responses with personal data removed), then `real`.
3. Optional `server.py` exposes the same tools as an MCP server (see `connectors/billz/server.py`), so Open Executive and other MCP clients can use it.
4. If it replaces another system for the same capability, keep the same tool names and shapes.
5. Add tests like `tests/test_billz_connector.py`.

For a connector that is already an MCP server elsewhere, set `transport: mcp_http` (URL) or `mcp_stdio` (command) and list its tools; no `tools.py` needed.

## Add a front (a new kind of door: WhatsApp, Slack, a web chat)

Usually not needed: anything that can call HTTP can use an API front. When a kind belongs in the platform, it is a
thin adapter over `runtime/api.py` (`CompanyAPI`): find the person, check `may_use`, `resolve` who answers, `ask`, send
the answer back. See [fronts.md](fronts.md#adding-a-new-kind-of-front-whatsapp-slack-a-web-chat-).

## Add an industry pack

`marketplace/packs/<id>.yaml`: which departments to suggest, the default connector for every capability, copies (per category, per branch), vocabulary and KPIs. Nothing else changes.

## Move a module from an old repository

Follow [roadmap.md](roadmap.md). The pattern is always the same: the old project's engine becomes connector tools (or an MCP server) that the department's agents call; its prompts and rules become the agents' role prompts; its client-specific facts go into `company.yaml` (`prompt_extra`, vocabulary, people).
