"""The runtime's recruiting threads (started by hrapp/runtime/__main__.py; nothing happens unless configured).

- The candidate bot (`make_bot`): only when `HR_CANDIDATE_BOT_TOKEN` is set, and refused when that token is also a staff front's
  token (one bot cannot be both the open door and a closed one). Long polling, then the decisions HR made (notices),
  and every REGRADE_SECONDS the answers left without a grade (no budget, a model error) graded again (bot.regrade).
- Outbound (only in a company that has HR's recruiter): every OUTBOUND_SECONDS — hh searches (the `jobs` capability's resume_search), the company Telegram
  account's sources and replies (when telethon and its three keys are there), one approved message if the limits allow,
  and on the replies' beat one Telegram looked up by phone that HR asked for (topish.py, its own limits).
  The Telegram search (discovery, joining, reading the sources' posts) runs only while HR's switch is on
  (RecruitingSettings.tg_search_on, off by default since 30.11: the reserve from hh only); the replies and the approved
  messages run either way (discover_tick and telegram_tick check it themselves).
- The recruiter account's Telegram folders by the card's status (papkalar.py): on every change of a status (a write
  pokes it) and every papkalar.SYNC_SECONDS, on the account loop's beat; the account's @username read once at its start
  (recruiter.remember_username: the link candidates are given).
- Retention (always, on its own clock — with or without Telegram, the recruiter, the bot or the account): once a company
  day, the purge of rejected and reserve candidates past their retention and of idle bot chats (records.purge_expired).
  Personal data is never kept longer because the outbound side is switched off or broken.
Each beat borrows the company's database through the Store (`store.using()`), like the runtime's other loops.
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import timedelta
from typing import Any, Dict, List, Optional

from hrapp.runtime.clock import company_now

from . import darslar, discover, interview, onboarding, outreach, papkalar, recruiter, records, topish
from .bot import TOKEN_ENV, CandidateBot, TelegramTransport
from .tg_account import SerialAccount, TelethonAccount

OUTBOUND_SECONDS = 300
REPLY_SECONDS = 30           # the account's replies: a conversation answered while the person is there
NOTICE_SECONDS = 30
REMIND_SECONDS = 300          # a person quiet mid-way: reminders checked this often (bot.remind_due)
REGRADE_SECONDS = 600         # answers left without a grade are graded again (bot.regrade), bounded tries each
RETENTION_SECONDS = 3600
INDEX_SECONDS = 120          # the candidate search index's safety net (candidate_index.reconcile)
TALK_TIER = "T1"              # the replies to what people write: the fastest tier (low effort), the same model


def make_hear(engine: Any):
    """The text of a candidate's voice message through the company's `speech` connector, paid like the fronts' own."""
    transcribe = (engine.connector_tools.get("speech") or {}).get("transcribe")
    if transcribe is None:
        return None
    conn = ((engine.org.get("connectors") or {}).get("speech") or {}).get("connector", "?")

    def hear(path: str, seconds: float) -> str:
        if isinstance(engine.budget, (int, float)) and engine.store.spent_today() >= engine.budget:
            return ""
        out: Any = transcribe(path=str(path), language=None, terms=[])
        if isinstance(out, str):
            try:
                out = json.loads(out)
            except ValueError:
                out = {"text": out}
        if not isinstance(out, dict) or out.get("error"):
            return ""
        engine.store.record_usage(interview.AGENT, f"speech:{conn}", {}, float(out.get("cost_usd") or 0))
        return str(out.get("text") or "")
    return hear


def staff_tokens(fronts: Dict[str, Dict[str, Any]]) -> set:
    return {os.environ.get(f.get("token_env") or "") for f in (fronts or {}).values() if f.get("type") == "telegram"} - {None, ""}


def make_bot(engine: Any, token: str) -> CandidateBot:
    """The candidate bot of this company: the recruiter's model grades (its tier), the same model on the fast tier
    talks (dialog.py: one short reply to what the person wrote, while "typing…" shows)."""
    company = ((engine.org.get("company") or {}).get("name")) or ""
    return CandidateBot(TelegramTransport(token), model=interview.Model.of_engine(engine), hear=make_hear(engine),
                        company=company, talk=interview.Model.of_engine(engine, tier=TALK_TIER), about=about(engine))


def about(engine: Any) -> str:
    """What the company is, as company.yaml says it (`company.description`): what the recruiter answers «what is this company?»
    from when HR uploaded no company file (the owner's live chat, 2026-11-19: «aniqlab yozaman» instead)."""
    return str(((engine.org.get("company") or {}).get("description")) or "")


def bot_loop(engine: Any, token: str) -> None:
    bot = make_bot(engine, token)
    bot.pace(engine.store.using)                                          # a recruiter's pace (human.py), unless off
    try:
        me = bot.transport.call("getMe")
        print(f"Candidate bot @{(me or {}).get('username', '?')} (hr recruiting) started", flush=True)
        try:                                    # a plain chat: no «/» menu (the owner 21.11: «убери нахуй тут команды»)
            bot.transport.call("setMyCommands", commands=[])
        except Exception:  # noqa: BLE001 — a menu never stops the bot
            pass
    except Exception as exc:  # noqa: BLE001
        print(f"Candidate bot disabled: {type(exc).__name__}", flush=True)
        return
    offset, wait, last_notice, last_regrade, last_remind = 0, 2, 0.0, 0.0, 0.0
    while True:
        try:
            updates = bot.fetch(offset)                                   # waits without a database connection
            with engine.store.using():
                offset = bot.handle_all(updates, offset)
            with bot.turn, engine.store.using():                         # the paced answers run on their own threads
                if time.monotonic() - last_notice >= NOTICE_SECONDS:
                    bot.deliver_notices()
                    last_notice = time.monotonic()
                if time.monotonic() - last_regrade >= REGRADE_SECONDS:
                    last_regrade = time.monotonic()
                    bot.regrade()
                if time.monotonic() - last_remind >= REMIND_SECONDS:
                    last_remind = time.monotonic()
                    bot.remind_due()                                    # decided here, sent on its own thread
            wait = 2
        except Exception as exc:  # noqa: BLE001 — Telegram or the database away: back off and try again
            print(f"candidate bot: {type(exc).__name__}", flush=True)
            time.sleep(wait)
            wait = min(wait * 2, 60)


def shared_bot(engine: Any, token: str) -> CandidateBot:
    """The interview on a staff bot whose front says `candidates: true` (schema.Front): that front polls Telegram and
    hands this bot the strangers' updates (TelegramGateway._for_candidates); this side only sends, so its upkeep —
    decisions delivered, answers left without a grade graded again — runs on its own thread, without a getUpdates of
    its own (one poller per token)."""
    bot = make_bot(engine, token)
    bot.pace(engine.store.using)                  # the front hands updates through bot.take first (telegram._candidate)
    threading.Thread(target=upkeep_loop, args=(engine, bot), daemon=True, name="hr-candidate-upkeep").start()
    return bot


def upkeep_loop(engine: Any, bot: CandidateBot, rounds: Optional[int] = None) -> None:
    last_notice, last_regrade, last_remind, wait, done = 0.0, 0.0, 0.0, 2, 0
    while rounds is None or done < rounds:
        done += 1
        try:
            with bot.turn, engine.store.using():
                if time.monotonic() - last_notice >= NOTICE_SECONDS:
                    bot.deliver_notices()
                    last_notice = time.monotonic()
                if time.monotonic() - last_regrade >= REGRADE_SECONDS:
                    last_regrade = time.monotonic()
                    bot.regrade()
                if time.monotonic() - last_remind >= REMIND_SECONDS:
                    last_remind = time.monotonic()
                    bot.remind_due()                                    # decided here, sent on its own thread
            wait = 2
        except Exception as exc:  # noqa: BLE001 — the database away: back off and try again
            print(f"candidate upkeep: {type(exc).__name__}", flush=True)
            wait = min(wait * 2, 60)
        if rounds is None or done < rounds:
            time.sleep(wait if wait > 2 else 5)


def retention_tick(engine: Any, last: Optional[Any]) -> Optional[Any]:
    """The purge, once per company day: returns the day it last ran (the caller keeps it)."""
    today = company_now().date()
    if last == today:
        return last
    with engine.store.using():
        records.purge_expired(today)
    return today


def lessons_tick(engine: Any) -> Optional[int]:
    """The recruiter's review of its own finished dialogs (darslar.py): once a night, in the company's quiet hours."""
    if interview.AGENT not in (getattr(engine, "agents", None) or {}):
        return None
    with engine.store.using():
        return darslar.nightly(interview.Model.of_engine(engine), company_now())


def retention_loop(engine: Any) -> None:
    last = None
    while True:
        try:
            last = retention_tick(engine, last)
        except Exception as exc:  # noqa: BLE001 — the database away: the next beat tries again
            print(f"hr retention: {type(exc).__name__}", flush=True)
        try:
            lessons_tick(engine)
        except Exception as exc:  # noqa: BLE001 — the next beat tries again
            print(f"hr lessons: {type(exc).__name__}", flush=True)
        time.sleep(RETENTION_SECONDS)


def reserve_loop(engine: Any) -> None:
    """The reserve from job sites (zaxira/collect.py): every collect.RUN_SECONDS the sources HR switched on, each with
    its own limits; hh through the `jobs` capability's resume_search. Its own thread: a slow site never holds the
    recruiter's conversations or the scheduler."""
    from ..zaxira import collect
    from ..zaxira.sites import registry
    while True:
        try:
            search = ((getattr(engine, "connector_tools", None) or {}).get("jobs") or {}).get("resume_search")
            with engine.store.using():
                collect.run(registry.adapters(resume_search=search))
        except Exception as exc:  # noqa: BLE001 — the database away, a site away: the next beat tries again
            print(f"hr reserve: {type(exc).__name__}", flush=True)
        time.sleep(collect.RUN_SECONDS)


def index_tick(engine: Any, last_sweep: Optional[Any]) -> Optional[Any]:
    """The candidate search index's safety net (candidate_index.py point 4): the candidates changed since their chunks
    were built (and those never chunked) re-chunked; once a company day every candidate checked by its digest. Returns
    the day of the last full check (the caller keeps it)."""
    from ..candidate_index import reconcile, sweep
    today = company_now().date()
    with engine.store.using() as alias:
        if last_sweep != today:
            sweep(alias)
            return today
        reconcile(alias)
    return last_sweep


def index_loop(engine: Any, rounds: Optional[int] = None) -> None:
    """At the start (the first beat checks everyone: a database from before the index is filled), then every
    INDEX_SECONDS."""
    last, done = None, 0
    while rounds is None or done < rounds:
        done += 1
        try:
            last = index_tick(engine, last)
        except Exception as exc:  # noqa: BLE001 — the database away: the next beat tries again
            print(f"hr search index: {type(exc).__name__}", flush=True)
        if rounds is None or done < rounds:
            time.sleep(INDEX_SECONDS)


def make_recruiter(engine: Any, account: Any) -> recruiter.AccountRecruiter:
    """The candidate bot on the company account (recruiter.py): the same models, the same company name, and on a hire
    the onboarding bot's one-time link from the staff list (onboarding.invite_link)."""
    company = ((engine.org.get("company") or {}).get("name")) or ""
    company_dir = getattr(engine, "company_dir", None)
    talker = recruiter.make(account, model=interview.Model.of_engine(engine), company=company, hear=make_hear(engine),
                            talk=interview.Model.of_engine(engine, tier=TALK_TIER),
                            invite=lambda cand: onboarding.invite_link(cand, company_dir), about=about(engine))
    talker.pace(engine.store.using)                                       # a recruiter's pace (human.py), unless off
    return talker


def vacancy_gate(before: str) -> str:
    """Whether the search runs (the open vacancies drive it: outreach.paused); a change is said once, in the runtime
    log and HR's recruiting log («sourcing.paused» / «sourcing.resumed»). Returns the state to keep ("" = running)."""
    now = outreach.paused() or ""
    if now != before:
        if now:
            print("hr outreach: no open vacancy — search, discovery and drafts stopped", flush=True)
            records.event("sourcing.paused", detail="no open vacancy: nothing is searched or drafted")
        elif before:
            print("hr outreach: open vacancies again — search resumed", flush=True)
            records.event("sourcing.resumed", detail="open vacancies: the search runs for them")
    return now


def outbound_loop(engine: Any) -> None:
    """Every REPLY_SECONDS the replies to the account (a conversation is answered while the person is there) and the
    decisions to tell; every OUTBOUND_SECONDS the rest (sources, discovery, one approved first message).

    The replies come first in every turn and also between the posts a sourcing beat reads (`telegram_tick(between=)`):
    that beat asks the model about every post of every source and took 8 minutes on the stand (the owner's e2e,
    2026-11-18), so a person in the conversation waited for it — longer than OUTBOUND_SECONDS, i.e. every turn."""
    model = interview.Model.of_engine(engine)
    outreach.COMPANY["name"] = ((engine.org.get("company") or {}).get("name")) or ""    # who the first messages are from
    account: Optional[Any] = None
    talker: Optional[recruiter.AccountRecruiter] = None
    state = {"since": records.now() - timedelta(hours=1), "last": -float(REPLY_SECONDS)}   # an instant: Telegram's dates are aware
    last_discover = -float(discover.DISCOVER_SECONDS)                     # the first beat searches at once
    last_beat = -float(OUTBOUND_SECONDS)

    def answer(force: bool = False) -> None:
        """The replies and the decisions to tell, at most once a REPLY_SECONDS unless forced (the turn's own call)."""
        if account is None or talker is None:
            return
        if not force and time.monotonic() - state["last"] < REPLY_SECONDS:
            return
        state["last"] = time.monotonic()
        try:
            now = records.now()
            outreach.replies_tick(account, state["since"], talker)          # paced replies: queued, not waited for
            state["since"] = now - timedelta(minutes=1)
            if outreach.hozir_waiting():                # «Hozir yubor»: within REPLY_SECONDS, not the next 5-minute
                outreach.send_due(account)              # beat (this runs between a long sourcing beat's posts too)
            topish.tick(account)                        # a Telegram asked for by phone: one, within its own limits
            with talker.turn:
                talker.deliver_notices()
                if time.monotonic() - state.get("remind", -float(REMIND_SECONDS)) >= REMIND_SECONDS:
                    state["remind"] = time.monotonic()
                    talker.remind_due()                                 # decided here, sent on its own thread
        except Exception as exc:  # noqa: BLE001 — never stops the beat that called it
            print(f"hr outreach: {type(exc).__name__}", flush=True)       # never the text: it may name people
        folders()

    def folders() -> None:
        """The account's folders by status (papkalar.py): on a change of a status, and every SYNC_SECONDS anyway."""
        if account is None:
            return
        due = time.monotonic() - state.get("folders", -float(papkalar.SYNC_SECONDS)) >= papkalar.SYNC_SECONDS
        if not (papkalar.poked() or due):
            return
        state["folders"] = time.monotonic()
        try:
            papkalar.sync(account)
        except Exception as exc:  # noqa: BLE001 — Telegram refused or is away: the next change or beat tries again
            print(f"hr folders: {type(exc).__name__}", flush=True)

    while True:
        try:
            if account is None and time.monotonic() - last_beat >= OUTBOUND_SECONDS:
                try:
                    # one thread of its own: the paced answers send from theirs (tg_account.SerialAccount)
                    account = SerialAccount.open(TelethonAccount.from_env)
                except Exception as exc:  # noqa: BLE001 — not logged in: say so once a beat, never crash
                    print(f"hr outreach: Telegram account not ready ({type(exc).__name__})", flush=True)
            if account is not None and talker is None:
                talker = make_recruiter(engine, account)
                papkalar.watch()                                          # a status change pokes the folders' sync
                try:
                    with engine.store.using():
                        recruiter.remember_username(account)              # t.me/<it>: where candidates write
                except Exception as exc:  # noqa: BLE001 — the link waits for the next start, nothing else does
                    print(f"hr outreach: account name not read ({type(exc).__name__})", flush=True)
            with engine.store.using():
                answer(force=True)
                if time.monotonic() - last_beat >= OUTBOUND_SECONDS:
                    last_beat = time.monotonic()
                    state["paused"] = vacancy_gate(state.get("paused", ""))
                    outreach.stop_closed()
                    search =(engine.connector_tools.get("jobs") or {}).get("resume_search")
                    outreach.hh_tick(search)
                    if account is not None:
                        if time.monotonic() - last_discover >= discover.DISCOVER_SECONDS:
                            last_discover = time.monotonic()
                            discover.discover_tick(account)
                        outreach.telegram_tick(account, model, between=answer)
                        try:                                # HR's listed resume channels (own beat, own switch):
                            from ..zaxira import telegram as zaxira_telegram
                            zaxira_telegram.tick(account)   # never in the recruiter's way
                        except Exception as exc:  # noqa: BLE001
                            print(f"hr reserve telegram: {type(exc).__name__}", flush=True)
                        outreach.send_due(account)
                        with talker.turn:
                            talker.regrade()
                        answer(force=True)
        except Exception as exc:  # noqa: BLE001
            print(f"hr outreach: {type(exc).__name__}", flush=True)                # never the text: it may name people
        time.sleep(REPLY_SECONDS)


def start(engine: Any, fronts: Dict[str, Dict[str, Any]], *, telegram: bool = True) -> List[threading.Thread]:
    threads: List[threading.Thread] = []
    token = os.environ.get(TOKEN_ENV, "").strip()
    if token and telegram:
        if token in staff_tokens(fronts):
            print(f"Candidate bot NOT started: {TOKEN_ENV} is a staff bot's token too — give it its own bot", flush=True)
        else:
            threads.append(threading.Thread(target=bot_loop, args=(engine, token), daemon=True, name="hr-candidate-bot"))
    if telegram and interview.AGENT in (getattr(engine, "agents", None) or {}):     # a company with HR's recruiter
        threads.append(threading.Thread(target=outbound_loop, args=(engine,), daemon=True, name="hr-outreach"))
    if getattr(engine, "store", None) is not None:          # a company database: its retention, whatever else runs
        threads.append(threading.Thread(target=retention_loop, args=(engine,), daemon=True, name="hr-retention"))
        threads.append(threading.Thread(target=index_loop, args=(engine,), daemon=True, name="hr-search-index"))
        threads.append(threading.Thread(target=reserve_loop, args=(engine,), daemon=True, name="hr-reserve"))
    for t in threads:
        t.start()
    return threads
