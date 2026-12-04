"""Run one company's installed org.

    python -m agentco.runtime --org build/acme/org.json                 Telegram + scheduler + MCP server
    python -m agentco.runtime --org build/acme/org.json --ask "Bugun qancha sotdik?"   one question from the console
    python -m agentco.runtime --org build/acme/org.json --ask "..." --agent data.head
    python -m agentco.runtime --org build/acme/org.json --run knowledge:ingest       a command of an installed package

Environment: DATABASE_URL (the company's PostgreSQL database), ANTHROPIC_API_KEY (or the name in org.llm.api_key_env),
TELEGRAM_BOT_TOKEN and each front's token or key (org.fronts: more bots, HTTP APIs),
COMPANY_DIR (the client repository with knowledge/ …; default: client-x for client-x/build/x/org.json), AGENTCO_PACKAGES (client package folders),
AGENTCO_MCP_HOST (default 127.0.0.1: the MCP endpoint can approve spending, so it is local unless a container needs 0.0.0.0).
The company's own .env (COMPANY_DIR/.env) is loaded for anything not already set. Normally started by `agentco start`.
"""

from __future__ import annotations

import argparse
import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

from ..envfile import read_env
from ..service import READY
from ..setup_text import MESSAGES
from .clock import company_now
from .engine import Engine
from .llm import LiveLLM
from .packages import search_path
from .scheduler import run_due
from .store import Store


RUNTIME_LOCK = 0x6167656E74636F + 2       # pg advisory lock: one runtime per company database (next to migrate.LOCK_KEY)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--org", required=True)
    p.add_argument("--ask")
    p.add_argument("--agent")
    p.add_argument("--run", nargs="+", metavar=("PACKAGE:COMMAND", "ARG"), help="run a package command, e.g. knowledge:ingest")
    p.add_argument("--no-telegram", action="store_true")
    p.add_argument("--port", type=int, default=8100)
    args = p.parse_args()

    org = json.loads(Path(args.org).read_text(encoding="utf-8"))
    org_path = Path(args.org).resolve()
    company_dir = Path(os.environ.get("COMPANY_DIR") or org_path.parent.parent.parent)   # client-x/build/x/org.json → client-x
    from .. import companydata
    company_dir = companydata.resolve(company_dir)       # two servers: the copy in memory of the company's data
    for key, value in read_env(company_dir / ".env").items():
        os.environ.setdefault(key, value)
    from .store import StoreError, safe_url
    if not os.environ.get("DATABASE_URL"):
        raise SystemExit("No database: put DATABASE_URL in the company's .env (./bin/agentco db create makes one).")
    try:
        store = Store(os.environ["DATABASE_URL"])
    except StoreError as exc:
        raise SystemExit(f"Cannot reach the company's database ({safe_url(os.environ['DATABASE_URL'])}): {exc}") from None
    if args.run:
        from .llm import ScriptedLLM
        engine = Engine(org, ScriptedLLM([]), store, packages_path=search_path(org_path), company_dir=company_dir)
        print(engine.hub.run_command(args.run[0], args.run[1:]))
        return
    llm = LiveLLM(org, company_dir / ".env")             # a key added on the business page works with no restart
    engine = Engine(org, llm, store, packages_path=search_path(org_path), company_dir=company_dir)
    companydata.keep_saving(company_dir)                 # what changes in it goes back to the company's database
    if engine.license.on and engine.license.license is None:      # `agentco start` says so first; this is the backstop
        raise SystemExit(f"No usable license ({engine.license.error}): the company does not start. docs/licenses.md")

    if args.ask:
        from ..licensing import STOP_CODES, LicenseStop, message
        try:
            turn = engine.run(args.agent or engine.entry_agent(), args.ask, context="Console")
        except LicenseStop as exc:
            raise SystemExit(message(STOP_CODES[exc.code], org.get("language", "uz"), exc.values)) from None
        print(turn.text)
        print(f"\n[{turn.agent} · tools: {', '.join(turn.tool_calls) or 'none'} · today ${store.spent_today():.4f}]")
        return

    # ---- one runtime per company: a second one would poll the same bots and run every schedule twice. The lock
    # lives as long as this process's own connection (a direct one: a transaction-mode pooler cannot hold it).
    from .store import _connect
    holder = _connect(os.environ.get("DATABASE_DIRECT_URL") or os.environ["DATABASE_URL"])
    if not holder.execute("SELECT pg_try_advisory_lock(%s) AS ok", (RUNTIME_LOCK,)).fetchone()["ok"]:
        raise SystemExit("Another runtime of this company is already running (it holds the company's database lock). "
                         "Stop it first: ./bin/agentco stop")

    # ---- work a stopped runtime left: questions it was answering are closed now, before any front takes a new one
    # (each Telegram front tells its chats to send them again); approved changes it was running are not run again
    # (nobody knows whether they happened): the owner is told. docs/conversations.md
    try:
        interrupted = engine.conversations.close_interrupted()
        cut_off_approvals = store.interrupt_running_approvals()
    except Exception as exc:  # noqa: BLE001 — never a reason not to start
        print(f"could not close interrupted work: {type(exc).__name__}", flush=True)
        interrupted, cut_off_approvals = [], []

    # ---- fronts: every Telegram bot and HTTP API the company has, all through one CompanyAPI (runtime/api.py)
    from .api import CompanyAPI
    api = CompanyAPI(engine, company_dir, org["channels"].get("owner_chat"))
    bots = {}
    for fid, front in api.fronts.items():
        if front["type"] != "telegram" or args.no_telegram:
            continue
        token = os.environ.get(front["token_env"])
        if not token:
            if fid != "main":
                print(f"Front '{fid}': no bot token yet ({front['token_env']} in .env)", flush=True)
            continue
        from .telegram import TelegramGateway
        gw = TelegramGateway(engine, token, org["channels"].get("owner_chat"), company_dir=company_dir, front=fid, api=api)
        try:
            gw.me = gw.call("getMe")                  # fail early and clearly on a wrong token
        except Exception as exc:  # noqa: BLE001
            print(f"Telegram front '{fid}' disabled: {exc}", flush=True)
            continue
        try:
            gw.register_commands()                    # the "/" menu lists what this bot can reach
        except Exception as exc:  # noqa: BLE001 — a missing menu never stops the company
            print(f"Telegram command menu not set for '{fid}': {exc}", flush=True)
        try:
            resumed = gw.recover(interrupted)        # answer what was journaled but never started
            if resumed:
                print(f"Telegram front '{fid}': {resumed} message(s) from before the restart answered now", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"Telegram front '{fid}': journal not read ({type(exc).__name__})", flush=True)
        threading.Thread(target=gw.poll_forever, daemon=True).start()
        bots[fid] = gw
        engine.hub.senders[fid] = gw.post            # a package's message to a group goes through the bot in it
        engine.hub.videos[fid] = gw.send_video       # and a video it made (App.send_video)
    gw = bots.get("main") or next(iter(bots.values()), None)
    if gw:
        engine.notifier = gw.notify                   # approvals and alerts go out through the main bot
        engine.approval_notifier = gw.notify_approval  # approvals with Approve / Reject buttons
    lang = org.get("language", "uz")
    for row in cut_off_approvals:
        store.audit("system", "approval_interrupted", {"id": row["id"], "agent": row["agent"], "action": row["action"]})
        try:
            engine.notifier("owner", MESSAGES["approval_interrupted"].get(lang, MESSAGES["approval_interrupted"]["en"])
                            .format(id=row["id"], action=row["action"]))
        except Exception:  # noqa: BLE001
            pass
    telegram = ", ".join("@" + b.me.get("username", "") + ("" if fid == "main" else f" ({fid})") for fid, b in bots.items()) or "off"
    try:                                                # the seller desk (docs/seller-desk.md): customers' Telegram (its
        from agentco.apps.seller.desk import start as seller_desk   # own bot, SELLER_BOT_TOKEN) and Instagram Direct
        seller_desk(engine, api)                        # (the webhook, through the seller's API front below)
    except Exception as exc:  # noqa: BLE001 — the company runs without it
        print(f"seller: {type(exc).__name__}: {str(exc)[:200]}", flush=True)
    apis = []
    for fid, front in api.fronts.items():
        if front["type"] != "api":
            continue
        key = os.environ.get(front["key_env"])
        if not key:
            print(f"Front '{fid}': no API key yet ({front['key_env']} in .env)", flush=True)
            continue
        from .http_api import HttpFront
        try:
            apis.append(f"{HttpFront(api, fid, key, concurrency=api.concurrency(fid)).start().url} ({fid})")
        except (OSError, ValueError) as exc:
            print(f"API front '{fid}' not started: {exc}", flush=True)

    content = os.environ.get("AGENTCO_LOG_CONTENT") == "1"     # people's words stay in the database, not in the log

    def log_step(kind: str, **e) -> None:
        now = company_now().strftime("%H:%M:%S")             # the company's time, as people read it
        if kind == "turn_start":
            task = str(e.get("task", ""))
            said = ' '.join(task.split())[:100] if content else f"{len(task)} characters"
            print(f"[{now}] {'  ' * e.get('depth', 0)}▶ {e['agent']}: {said}", flush=True)
        elif kind == "tool_call" and e.get("name") not in ("delegate", "report"):
            what = (e.get("input") or {}).get("query") or (e.get("input") or {}).get("url") if e["name"] in ("web_search", "web_fetch") else ""
            print(f"[{now}] {'  ' * e.get('depth', 0)}  · {e['agent']} → {e['name']}{f' {what!r}'[:100] if what else ''}"
                  f"{' ✗' if e.get('error') else ''}", flush=True)
        elif kind == "turn_end":
            print(f"[{now}] {'  ' * e.get('depth', 0)}✓ {e['agent']}", flush=True)

    for kind in ("turn_start", "tool_call", "turn_end"):
        engine.hub.subscribe(kind, lambda _k=kind, **e: log_step(_k, **e), owner="log")

    run_dir = company_dir / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    heartbeat = run_dir / "heartbeat"
    # agent schedules run on the API and the subscription alike (the owner's decision, 2026-10-20); AGENTCO_SCHEDULES=off pauses them
    schedules_on = os.environ.get("AGENTCO_SCHEDULES", "on") != "off"      # on, as with an API key; off pauses agent schedules

    def scheduler_loop():
        while True:
            try:
                heartbeat.write_text(datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
                for line in run_due(engine, company_now(), agents=schedules_on):    # the company's clock, not the server's
                    print("schedule:", line, flush=True)
            except Exception as exc:  # noqa: BLE001 — a database away or a bad job: the schedules go on
                print(f"scheduler: {type(exc).__name__}: {str(exc)[:200]}", flush=True)
            time.sleep(30)

    threading.Thread(target=scheduler_loop, daemon=True).start()

    def pulse_loop():                                   # the owner's business page (docs/business-home.md): its own
        from ..pulse.collect import pulse_tick          # thread, so a slow system never holds up the schedules
        while True:
            try:
                pulse_tick(engine, company_now())
            except Exception as exc:  # noqa: BLE001 — a database away: the next beat tries again
                print(f"pulse: {type(exc).__name__}: {str(exc)[:200]}", flush=True)
            time.sleep(30)

    threading.Thread(target=pulse_loop, daemon=True).start()

    def marketing_loop():                               # the Marketing pages' copy of Instagram (docs/marketing.md):
        from agentco.apps.marketing.sync import marketing_tick     # its own thread; nothing from a demo connector
        while True:
            try:
                line = marketing_tick(engine, company_now())
                if line:
                    print(f"[{company_now():%H:%M:%S}] {line}", flush=True)
            except Exception as exc:  # noqa: BLE001 — a database or Meta away: the next beat tries again
                print(f"marketing: {type(exc).__name__}: {str(exc)[:200]}", flush=True)
            time.sleep(60)

    threading.Thread(target=marketing_loop, daemon=True).start()

    host = os.environ.get("AGENTCO_MCP_HOST", "127.0.0.1")
    try:
        from .mcp_server import build_server
        server = build_server(engine)
        mcp = f"{host}:{args.port}/mcp"
    except ImportError:
        server, mcp = None, "off (needs the `mcp` package)"
    if server is not None and not _port_free(host, args.port):    # e.g. another company's runtime on this computer:
        server, mcp = None, f"off (port {args.port} is in use)"    # the company runs, only the optional MCP door is shut
    print(f"{READY}: {org['company']['name']} · {len(org['agents'])} AI staff · Telegram {telegram}"
          + (f" · API {', '.join(apis)}" if apis else "") + f" · MCP {mcp}"
          + ("" if schedules_on else " · schedules paused (AGENTCO_SCHEDULES=off in .env)"), flush=True)
    if gw and os.environ.get("AGENTCO_ANNOUNCE") == "1" and org["channels"].get("owner_chat"):
        lang = org.get("language", "uz")
        gw.send(org["channels"]["owner_chat"], MESSAGES["started"].get(lang, MESSAGES["started"]["en"])
                .format(company=org["company"]["name"], n=len(org["agents"])))
    if server is not None:
        try:
            server.run(transport="streamable-http", host=host, port=args.port)
        except SystemExit as exc:                          # the port was taken after all (uvicorn exits with 3)
            if exc.code != 3:
                raise
            print(f"MCP off (port {args.port} is in use)", flush=True)
    while True:
        time.sleep(3600)


def _port_free(host: str, port: int) -> bool:
    """Whether this computer can listen on host:port now."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind((host, port))
            return True
        except OSError:
            return False


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:          # Ctrl+C in `agentco run`: stop quietly, like any bot script
        print("\nstopped", flush=True)
