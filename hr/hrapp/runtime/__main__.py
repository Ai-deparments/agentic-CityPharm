"""Run the HR app's agents: `hrapp bots` (the Telegram bots and the recruiter's account) and `hrapp scheduler` (the
schedules), as two services; `hrapp ask` asks one question from the console.

    run(org_path, mode="bots")        every Telegram front polls; strangers in the HR bot get the job interview; the
                                      candidates' bot and the outbound recruiting loop (docs/hr-recruiting.md)
    run(org_path, mode="scheduler")   the schedules every 30 s: lessons' minute tick, HBB's morning report, the
                                      agents' follow-ups, the day's upkeep. Messages go out through the same bots
                                      (sending only: polling belongs to the bots' service)
    run(org_path, mode="all")         both in one process (a developer's stand)

Environment: DATABASE_URL (the company's PostgreSQL database), ANTHROPIC_API_KEY (or the name in org.llm.api_key_env),
TELEGRAM_BOT_TOKEN and each front's token or key (org.fronts: more bots, HTTP APIs),
COMPANY_DIR (the client repository with knowledge/ …; default: client-x for client-x/build/x/org.json), HRAPP_PACKAGES (client package folders),
HRAPP_MCP_HOST (default 127.0.0.1: the MCP endpoint can approve spending, so it is local unless a container needs 0.0.0.0).
The company's own .env (COMPANY_DIR/.env) is loaded for anything not already set. Normally started by `hrapp start`.
"""

from __future__ import annotations

import argparse
import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from ..envfile import read_env
from ..service import READY
from ..setup_text import MESSAGES
from .clock import company_now
from .engine import Engine
from .llm import make_llm
from .packages import search_path
from .scheduler import run_due
from .store import Store


RUNTIME_LOCK = 0x6167656E74636F + 2       # pg advisory lock: one runtime per company database (next to migrate.LOCK_KEY)


RUNTIME_LOCKS = {"bots": RUNTIME_LOCK, "scheduler": RUNTIME_LOCK + 1, "all": RUNTIME_LOCK}


def _engine(org_path: Path):
    org = json.loads(Path(org_path).read_text(encoding="utf-8"))
    org_path = Path(org_path).resolve()
    company_dir = Path(os.environ.get("COMPANY_DIR") or org_path.parent.parent.parent)   # company/build/x/org.json
    for key, value in read_env(company_dir / ".env").items():
        os.environ.setdefault(key, value)
    from .store import StoreError, safe_url
    if not os.environ.get("DATABASE_URL"):
        raise SystemExit("No database: put DATABASE_URL in the company's .env.")
    try:
        store = Store(os.environ["DATABASE_URL"])
    except StoreError as exc:
        raise SystemExit(f"Cannot reach the company's database ({safe_url(os.environ['DATABASE_URL'])}): {exc}") from None
    engine = Engine(org, make_llm(org), store, packages_path=search_path(org_path), company_dir=company_dir)
    return org, engine, store, company_dir


def ask(org_path: Path, question: str, agent: Optional[str] = None) -> str:
    org, engine, store, _ = _engine(org_path)
    turn = engine.run(agent or engine.entry_agent(), question, context="Console")
    return f"{turn.text}\n\n[{turn.agent} · tools: {', '.join(turn.tool_calls) or 'none'} · today ${store.spent_today():.4f}]"


def run(org_path: Path, mode: str = "all") -> int:
    if mode not in RUNTIME_LOCKS:
        raise SystemExit(f"unknown mode {mode}")
    org, engine, store, company_dir = _engine(org_path)
    polling = mode in ("bots", "all")
    scheduling = mode in ("scheduler", "all")

    # ---- one process of each kind per company: a second bots' process would poll the same bots, a second scheduler
    # would run every schedule twice. The lock lives as long as this process's own connection.
    from .store import _connect
    holder = _connect(os.environ.get("DATABASE_DIRECT_URL") or os.environ["DATABASE_URL"])
    if not holder.execute("SELECT pg_try_advisory_lock(%s) AS ok", (RUNTIME_LOCKS[mode],)).fetchone()["ok"]:
        raise SystemExit(f"Another '{mode}' process of this company is already running (it holds the database lock).")

    interrupted, cut_off_approvals = [], []
    if polling:
        # work a stopped process left: questions it was answering are closed now, before any front takes a new one;
        # approved changes it was running are not run again (nobody knows whether they happened): the owner is told
        try:
            interrupted = engine.conversations.close_interrupted()
            cut_off_approvals = store.interrupt_running_approvals()
        except Exception as exc:  # noqa: BLE001 — never a reason not to start
            print(f"could not close interrupted work: {type(exc).__name__}", flush=True)

    # ---- fronts: every Telegram bot, all through one CompanyAPI (runtime/api.py). The scheduler makes them too, to
    # send through (a lesson's test, HBB's report), but never polls.
    from .api import CompanyAPI
    api = CompanyAPI(engine, company_dir, org["channels"].get("owner_chat"))
    bots = {}
    for fid, front in api.fronts.items():
        if front["type"] != "telegram":
            continue
        token = os.environ.get(front["token_env"])
        if not token:
            print(f"Front '{fid}': no bot token yet ({front['token_env']} in .env)", flush=True)
            continue
        from .telegram import TelegramGateway
        gw = TelegramGateway(engine, token, org["channels"].get("owner_chat"), company_dir=company_dir, front=fid, api=api)
        try:
            gw.me = gw.call("getMe")                  # fail early and clearly on a wrong token
        except Exception as exc:  # noqa: BLE001
            print(f"Telegram front '{fid}' disabled: {exc}", flush=True)
            continue
        if polling:
            if front.get("candidates"):               # strangers here get HR's job interview (schema.Front)
                try:
                    from hrapp.apps.hr.recruitment.yollash.runner import shared_bot
                    gw.take_candidates(shared_bot(engine, token))
                    print(f"Telegram front '{fid}': strangers get HR's job interview", flush=True)
                except Exception as exc:  # noqa: BLE001 — the front still serves its people
                    print(f"Telegram front '{fid}': job interview not started ({type(exc).__name__})", flush=True)
            try:
                gw.register_commands()                # the "/" menu lists what this bot can reach
            except Exception as exc:  # noqa: BLE001 — a missing menu never stops the company
                print(f"Telegram command menu not set for '{fid}': {exc}", flush=True)
            try:
                resumed = gw.recover(interrupted)    # answer what was journaled but never started
                if resumed:
                    print(f"Telegram front '{fid}': {resumed} message(s) from before the restart answered now", flush=True)
            except Exception as exc:  # noqa: BLE001
                print(f"Telegram front '{fid}': journal not read ({type(exc).__name__})", flush=True)
            threading.Thread(target=gw.poll_forever, daemon=True).start()
        bots[fid] = gw
        engine.hub.senders[fid] = gw.post            # a package's message to a group goes through the bot in it
        engine.hub.menu_setters[fid] = gw.menu_button  # a package's Mini App menu button for one private chat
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

    content = os.environ.get("HRAPP_LOG_CONTENT") == "1"     # people's words stay in the database, not in the log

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

    schedules_on = os.environ.get("HRAPP_SCHEDULES", "on") != "off"      # off pauses the agents' own schedules
    if scheduling:
        run_dir = company_dir / "run"
        run_dir.mkdir(parents=True, exist_ok=True)
        heartbeat = run_dir / "heartbeat"

        def scheduler_loop():
            while True:
                try:
                    heartbeat.write_text(datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
                    for line in run_due(engine, company_now(), agents=schedules_on):    # the company's clock
                        print("schedule:", line, flush=True)
                except Exception as exc:  # noqa: BLE001 — a database away or a bad job: the schedules go on
                    print(f"scheduler: {type(exc).__name__}: {str(exc)[:200]}", flush=True)
                time.sleep(30)

        threading.Thread(target=scheduler_loop, daemon=True).start()

    if polling:
        # HR recruiting (docs/hr-recruiting.md): the candidate bot (only with HR_CANDIDATE_BOT_TOKEN, its own bot,
        # never a staff front's) and the outbound loop; neither goes through CompanyAPI, neither reaches an agent's
        # tool loop.
        try:
            from hrapp.apps.hr.recruitment.yollash.runner import start as hr_recruiting
            hr_recruiting(engine, api.fronts, telegram=True)
        except Exception as exc:  # noqa: BLE001 — recruiting never stops the company from starting
            print(f"hr recruiting not started: {type(exc).__name__}", flush=True)

    print(f"{READY} ({mode}): {org['company']['name']} · {len(org['agents'])} AI staff · Telegram {telegram}"
          + ("" if schedules_on or not scheduling else " · agents' schedules paused (HRAPP_SCHEDULES=off)"), flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\nstopped", flush=True)
    return 0


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--org", required=True)
    p.add_argument("--mode", choices=sorted(RUNTIME_LOCKS), default="all")
    p.add_argument("--ask")
    p.add_argument("--agent")
    args = p.parse_args()
    if args.ask:
        print(ask(Path(args.org), args.ask, args.agent))
        return
    run(Path(args.org), args.mode)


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
    except KeyboardInterrupt:          # Ctrl+C in `hrapp run`: stop quietly, like any bot script
        print("\nstopped", flush=True)
