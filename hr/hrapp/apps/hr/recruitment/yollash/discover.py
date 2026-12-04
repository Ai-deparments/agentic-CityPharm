"""The recruiter finds its own sources (the owner, 18.11: «он должен сам искать каналы и группы и вакансии везде») — for
the company's OWN open vacancies only (19.11: «по нашим вакансиям, а не рандом»).

Every DISCOVER_SECONDS the company account asks Telegram's own public search (contacts.Search, the official API: no
site is scraped) with words made from the OPEN vacancies (vacancies.search_terms: «<title> vakansiya», «<title> ish»,
«<title> <city>», «ish <city>»…). A public channel or group is kept only when its title or username reads as jobs/resumes
AND names one of those vacancies' professions or cities; it becomes an HR source (SourcingSource, note `auto: <query>`),
enabled — and so joined by telegram_tick (MAX_JOINS_PER_TICK) — only while RecruitingSettings.auto_join_found is on;
off, it waits for HR's switch. Bounded: at most MAX_NEW_PER_RUN new sources a run, never a private chat, never one HR
switched off (an existing row is never touched). No open vacancy: nothing is searched. The Telegram search switched off
(RecruitingSettings.tg_search_on, the owner 30.11: the reserve comes from hh only): nothing is searched either.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

from django.db import IntegrityError

from ..yollash_models import SourceKind, SourcingSource
from . import records, vacancies
from .tg_account import public_handle

DISCOVER_SECONDS = 6 * 3600
TG_OFF = "telegram search off"
MAX_NEW_PER_RUN = 5
JOBLIKE = re.compile(r"(ish|vakans|rezyum|rezum|kadr|xodim|работ|ваканс|резюм|кадр|job|hr\b|career|karyera)", re.I)


def queries() -> List[str]:
    """The search words: only from the open vacancies (none open → none)."""
    return vacancies.search_terms(vacancies.open_vacancies())[0]


def discover_tick(account: Any) -> Dict[str, Any]:
    if not records.tg_search_on():                          # HR's switch: off, Telegram is never searched
        return {"asked": 0, "added": 0, "off": TG_OFF}
    search = getattr(account, "search_chats", None)
    if search is None:
        return {"asked": 0, "added": 0}
    open_vacs = vacancies.open_vacancies()
    if not open_vacs:
        return {"asked": 0, "added": 0, "paused": "no open vacancy"}
    words, needles = vacancies.search_terms(open_vacs)
    enabled = bool(records.settings().auto_join_found)
    known = {h.lower().lstrip("@") for h in SourcingSource.objects.values_list("handle", flat=True)}
    asked = added = 0
    for q in words:
        if added >= MAX_NEW_PER_RUN:
            break
        try:
            found = search(q, limit=20)
        except Exception as exc:  # noqa: BLE001 — a flood wait: stop this run, the next one tries again
            records.event("sourcing.search_failed", detail=f"{q}: {type(exc).__name__}")
            break
        asked += 1
        for chat in found:
            name = public_handle(str(chat.get("username") or ""))
            if name is None or name.lower() in known:
                continue
            title = str(chat.get("title") or "")
            if not (JOBLIKE.search(title) or JOBLIKE.search(name)):
                continue
            why = vacancies.relevant(title, name, needles)
            if not why:                                     # a jobs group for other professions and cities: not ours
                continue
            kind = SourceKind.TG_CHANNEL if chat.get("broadcast") else SourceKind.TG_GROUP
            try:
                src = SourcingSource.objects.create(kind=kind, handle=f"@{name}", title=title[:200], enabled=enabled,
                                                    note=f"auto: {q} · {', '.join(why[:3])}"[:200])
            except IntegrityError:
                continue
            known.add(name.lower())
            records.event("sourcing.found", source=src,
                          detail=f"{q} · {chat.get('members') or '?'} members{'' if enabled else ' · waits for HR'}")
            added += 1
            if added >= MAX_NEW_PER_RUN:
                break
    return {"asked": asked, "added": added}
