"""Turn a resolved plan into a deployment bundle for one company.

build/<company>/
  org.json                     the resolved org: every installed agent, its manager, tools, limits, schedules
  prompts/<agent>.md           the final role prompt of every agent (for review before install)
  plan.md                      human-readable install plan (what is on/off, connectors, cost, warnings)
  docker-compose.yml           services for this company
  .env.example                 every environment variable this install needs (names only)
  openexecutive/               Open Executive config when executive.provider = openexecutive
  packages/<id>/               the company's OWN packages (from client-<id>/packages); platform packages are in the image
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import List

from .resolver import Plan

import os

from . import __version__

RUNTIME_IMAGE = os.environ.get("AGENTCO_RUNTIME_IMAGE", f"ghcr.io/ai-deparments/agentco-runtime:{__version__}")   # built from services/org-runtime/Dockerfile
OE_API_IMAGE = "ghcr.io/sentelabsai/openexecutive-api:0.4.1"   # pinned upstream release; see docs/openexecutive.md


INTERNAL_AGENT_FIELDS = ("sources", "status")   # our provenance: where a role comes from. Never shipped to a client.


def client_org(plan: Plan) -> dict:
    """org.json as it goes to the client's server: only this company's org, without our internal provenance."""
    org = plan.to_dict()
    for a in org["agents"].values():
        for k in INTERNAL_AGENT_FIELDS:
            a.pop(k, None)
    for c in org["connectors"].values():
        c.pop("status", None)
    org.pop("disabled", None)
    return org


def render_plan_md(plan: Plan, catalog) -> str:
    c = plan.company
    lines: List[str] = [f"# Install plan: {c['name']}", "",
                        f"- Industry pack: `{plan.pack}`  ·  language: `{plan.language}`  ·  CEO layer: `{plan.executive}`",
                        f"- Installed: **{len(plan.departments)} departments, {len(plan.agents)} agents**",
                        f"- Estimated model cost: **${plan.monthly_cost_usd:,.0f} / month** (list prices, before any usage data)"]
    lic = plan.license
    if lic.get("id"):                                 # docs/licenses.md
        lines.append(f"- License: `{lic['id']}` for {lic['customer']}, {lic['state']} until {lic['valid_until']}"
                     + (f" (the company stops on {lic['stops_on']})" if lic["state"] != "valid" else ""))
    elif lic:
        lines.append(f"- License: **{lic['state']}** (the company does not start without one: docs/licenses.md)")
    lines.append("")
    if plan.errors:
        lines += ["## Must fix before installing", ""] + [f"- ❌ {e}" for e in plan.errors] + [""]
    lines += ["## Departments", ""]
    for dept in sorted(catalog.departments.values(), key=lambda d: d.number):
        from .schema import text_of
        name = text_of(dept.name, plan.language)
        if dept.id not in plan.departments:
            lines.append(f"- ⬜ **{name}** (`{dept.id}`): off")
            continue
        rd = plan.departments[dept.id]
        cost = sum(plan.agents[a].monthly_cost_usd for a in rd.agents)
        lines.append(f"- ✅ **{name}** (`{dept.id}`, {dept.readiness}): {len(rd.agents)} agents, ${cost:,.0f}/mo")
        for aid in rd.agents:
            a = plan.agents[aid]
            who = f" — {a.persona}" if a.persona else ""
            lines.append(f"    - {a.name}{who} `{aid}` · {a.tier} {a.model or 'code'} · reports to `{a.reports_to or '—'}` · status {a.status}")
        for off in plan.disabled.get(dept.id, []):
            lines.append(f"    - ⬜ `{dept.id}.{off}` off")
    lines += ["", "## Packages", ""]
    if not plan.packages:
        lines.append("- none (add one with `agentco add <package>`)")
    for pid, rp in plan.packages.items():
        pkg = catalog.packages[pid]
        from .schema import text_of as _tp
        users = sorted({a.id for a in plan.agents.values() if any(t.startswith(pid + ":") for t in a.tools)})
        lines.append(f"- 📦 **{_tp(pkg.name, plan.language)}** (`{pid}` {rp.version}, {rp.origin}): tools {', '.join(t['name'] for t in rp.tools) or '—'}"
                     f" · used by {len(users)} agents")
    lines += ["", "## Connectors", ""]
    if not plan.connectors:
        lines.append("- none")
    for cap, rc in plan.connectors.items():
        from .schema import text_of as _t
        lines.append(f"- `{cap}` → **{rc.name}** (`{rc.connector}`) mode `{rc.mode}`, status {rc.status}; copies into our database: {_t(rc.data_policy.get('copies'), plan.language)}")
    lines += ["", "## Fronts (the doors people use: docs/fronts.md)", ""]
    for fr in plan.fronts.values():
        reach = "everyone" if "*" in fr["reach"] else ", ".join(dict.fromkeys(plan.agents[a].department for a in fr["reach"] if a in plan.agents))
        where = f"Telegram, token in `{fr['token_env']}`" if fr["type"] == "telegram" else f"HTTP API on {fr['host']}:{fr['port']}, key in `{fr['key_env']}`"
        lines.append(f"- **{fr['label']}** (`{fr['id']}`): {where} → `{fr['entry']}`; reaches {reach}"
                     + ("; owner only" if fr["access"] == "owner" else ""))
    if plan.voice:
        speech = plan.connectors.get("speech")
        lines.append(f"- 🎤 Voice messages (docs/voice.md): {', '.join(f'`{a}`' for a in plan.voice['agents'])} · "
                     + (f"speech recognition **{speech.name}** mode `{speech.mode}`" if speech else "speech recognition not connected"))
        if plan.voice.get("answer") == "voice":
            tts = plan.connectors.get("tts")
            lines.append("- 🔊 Voice answers: " + (f"**{tts.name}** mode `{tts.mode}`" if tts else "text-to-speech not connected (answers in text)"))
    if plan.warnings:
        lines += ["", "## Warnings", ""] + [f"- ⚠️ {w}" for w in plan.warnings]
    return "\n".join(lines) + "\n"


def build_bundle(plan: Plan, catalog, out_dir: Path, company_dir: Path = None) -> Path:
    out = Path(out_dir) / plan.company["id"]
    (out / "prompts").mkdir(parents=True, exist_ok=True)
    (out / "org.json").write_text(json.dumps(client_org(plan), ensure_ascii=False, indent=2), encoding="utf-8")
    for aid, a in plan.agents.items():
        if a.prompt:
            (out / "prompts" / f"{aid.replace('#', '__')}.md").write_text(a.prompt + "\n", encoding="utf-8")
    (out / "plan.md").write_text(render_plan_md(plan, catalog), encoding="utf-8")
    client_pkgs = [pid for pid, rp in plan.packages.items() if rp.origin == "client"]
    if (out / "packages").exists():
        shutil.rmtree(out / "packages")
    for pid in client_pkgs:     # the company's own code travels with its bundle, never with the platform image
        shutil.copytree(catalog.packages[pid].path, out / "packages" / pid, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    env = {plan.llm["api_key_env"]: "Claude API key for this company (console.anthropic.com), billed to this client",
           plan.channels["telegram_bot_env"]: "Telegram bot token for department groups (@BotFather)",
           "POSTGRES_PASSWORD": "a long random password for this company's PostgreSQL database (the db service)"}
    for fr in plan.fronts.values():
        if fr["type"] == "telegram":
            env.setdefault(fr["token_env"], f"Telegram bot token for the '{fr['id']}' front (@BotFather)")
        else:
            env.setdefault(fr["key_env"], f"API key for the '{fr['id']}' front: a long random string, kept on your app's server")
    for rc in plan.connectors.values():
        if rc.mode == "real":
            for var in rc.env:
                env.setdefault(var, f"{rc.name}")
        if rc.connector == "billz":
            env.setdefault("BILLZ_MODE", rc.mode)
    for rp in plan.packages.values():
        for var in rp.env:
            env.setdefault(var, f"package {rp.id}")
    if plan.executive == "openexecutive":
        env.update({"BACKEND_SHARED_SECRET": "long random string shared by the runtime and Open Executive",
                    "AUTH_SECRET": "Open Executive web sign-in secret", "OE_TELEGRAM_BOT_TOKEN": "separate bot for the owner's CEO chat"})
    (out / ".env.example").write_text("".join(f"# {why}\n{k}=\n" for k, why in env.items()), encoding="utf-8")

    services = [
        "  db:\n    image: postgres:16-alpine\n    environment: [POSTGRES_USER=agentco, POSTGRES_DB=agentco, \"POSTGRES_PASSWORD=${POSTGRES_PASSWORD}\"]\n"
        "    volumes: [db:/var/lib/postgresql/data]\n    restart: unless-stopped\n",
        f"  org-runtime:\n    image: {RUNTIME_IMAGE}\n    env_file: .env\n"
        "    environment: [AGENTCO_PACKAGES=/app/client-packages, COMPANY_DIR=/company, AGENTCO_MCP_HOST=0.0.0.0,"
        " \"DATABASE_URL=postgresql://agentco:${POSTGRES_PASSWORD}@db:5432/agentco\"]\n"
        "    volumes: [./org.json:/app/org.json:ro, ./packages:/app/client-packages:ro, ../../knowledge:/company/knowledge:ro]\n    depends_on: [db]\n    ports: [\"127.0.0.1:8100:8100\"]\n    restart: unless-stopped\n",
    ]
    if plan.executive == "openexecutive":
        services.append(f"  executive:\n    image: {OE_API_IMAGE}\n    env_file: .env\n"
                        "    environment: [\"TELEGRAM_BOT_TOKEN=${OE_TELEGRAM_BOT_TOKEN}\", OE_PUBLIC_DEPLOYMENT=true, VECTOR_STORE_PATH=/data/chroma_db,"
                        " COMPANY_PROFILE_PATH=/data/company/profile.yaml, EPISODIC_DB_PATH=/data/episodic_memory.db, MCP_SERVERS_CONFIG_PATH=/data/company/mcp_servers.json]\n"
                        "    volumes: [executive:/data, ./openexecutive/mcp_servers.json:/data/company/mcp_servers.json:ro]\n"
                        "    ports: [\"127.0.0.1:8000:8000\"]\n    restart: unless-stopped\n")
        oe = out / "openexecutive"
        oe.mkdir(exist_ok=True)
        (oe / "mcp_servers.json").write_text(json.dumps({"mcpServers": {"company": {
            "command": "uvx", "args": ["mcp-proxy", "--transport", "streamablehttp", "http://org-runtime:8100/mcp"]}},
            "filters": {"access_control": {"deny_patterns": ["*__delete_*", "*__drop_*"], "deny": [], "allow_servers": []}}}, indent=2), encoding="utf-8")
        ceo = plan.agents.get("leadership.ceo")
        if ceo:
            (oe / "persona.md").write_text(ceo.prompt + "\n", encoding="utf-8")
    volumes = "volumes:\n  db:\n" + ("  executive:\n" if plan.executive == "openexecutive" else "")
    (out / "docker-compose.yml").write_text(f"# {plan.company['name']} — generated by `agentco build`. Edit company.yaml, not this file.\nservices:\n"
                                            + "".join(services) + volumes, encoding="utf-8")
    return out
