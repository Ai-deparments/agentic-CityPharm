"""Public Telegram channels with resumes («ish qidiryapman», #rezyume) → the reserve (the owner, 04.12).

Only the channels HR listed on the page (ReserveSite «telegram»: `channels`, one @name or t.me/name a line; a private
invite is never read) and only while HR's switch is on. Read through the company's recruiter account (Telegram's
official client API), in the account's own thread (runner.outbound_loop: one connection per session), at most
MAX_POSTS a channel a beat, never joining a group and never writing to anybody.

A post is kept only when the code reads it as a job seeker's (outreach.JOB_SEEKER, not an employer's advert), its text
names the work (matn.parse) and the person fits a «Zaxira uchun» vacancy or an open one (score.fit) — so no «Nomzod»
cards out of adverts and emoji (the owner, 30.11). The same text rules as HR's own «Zaxiraga qoʻshish»; no model.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List

from ..yollash import records
from ..yollash.tg_account import public_handle
from ..zaxira_models import ReserveSite
from . import collect, digest, matn
from . import score as S

KEY = "telegram"
BEAT_SECONDS = 1800
MAX_POSTS = 30
MAX_CHANNELS = 20
_last = {"at": 0.0}


def channels(row: ReserveSite) -> List[str]:
    out = []
    for line in str(row.channels or "").replace(",", "\n").splitlines():
        name = public_handle(line.strip())
        if name and name.lower() not in [x.lower() for x in out]:
            out.append(name)
    return out[:MAX_CHANNELS]


def fits_someone(r: Any, targets: List[Any]) -> bool:
    person = S.Person(headline=r.title, positions=r.positions, skills=", ".join(r.skills), summary=r.summary,
                      city=r.city, district=r.district, months=r.experience_months, pay_from=r.salary_from)
    return any(S.fit(t, person) is not None for t, _ in targets)


def read_post(handle: str, post: Dict[str, Any], targets: List[Any]):
    text = str(post.get("text") or "")
    if not text or not matn.seeker(text):
        return None
    r = matn.parse(text, site=KEY, ref=f"{handle.lower()}:{post.get('id')}", url=str(post.get("link") or ""),
                   name=str(post.get("author_name") or ""))
    if post.get("author_username") and not r.telegram:
        r.telegram = str(post["author_username"])
    if post.get("date") is not None and hasattr(post["date"], "date"):
        r.resume_date = post["date"].date()
    if not r.title or not fits_someone(r, targets):
        return None
    return r


def tick(account: Any, *, force: bool = False) -> Dict[str, Any]:
    """One beat (every BEAT_SECONDS): each listed channel's new posts. Returns counts (no person)."""
    if account is None or not hasattr(account, "posts"):
        return {"off": "no account"}
    if not force and time.monotonic() - _last["at"] < BEAT_SECONDS:
        return {"wait": True}
    _last["at"] = time.monotonic()
    row = collect.site_row(KEY)
    if not row.enabled:
        return {"off": "switched off"}
    targets = digest.targets()
    if not targets:
        return {"paused": "no vacancy"}
    state = dict(row.state or {})
    counts = {"read": 0, "new": 0, "known": 0, "seen": 0, "skipped": 0}
    for handle in channels(row):
        try:
            posts = account.posts(handle, int(state.get(handle.lower()) or 0), limit=MAX_POSTS, newest=True)
        except Exception as exc:  # noqa: BLE001 — a closed channel, a flood wait: the next beat tries again
            records.event("rezerv.telegram_failed", detail=f"{handle}: {type(exc).__name__}")
            continue
        last = int(state.get(handle.lower()) or 0)
        for post in posts:
            counts["read"] += 1
            last = max(last, int(post.get("id") or 0))
            r = read_post(handle, post, targets)
            if r is not None:
                counts[collect.keep(r)] += 1
        state[handle.lower()] = last
    text = f"read {counts['read']}, new {counts['new']}, known {counts['known']}"
    ReserveSite.objects.filter(id=row.id).update(state=state, last_run_at=records.now(), last_result=text)
    records.event("rezerv.collected", detail=f"telegram: {text}")
    return counts
