"""Telegram folders on the recruiter's account, one per status of the card (the owner, 2026-11-19): HR opens Telegram
and sees who is new, who is talking, who waits for a decision, without the web.

    Yangi      wrote to the account first about a vacancy, no conversation yet (their «ha» not given)
    Suhbat     the conversation is on (the consent given; vacancy, name, phone or the questions under way)
    Rezerv     a reserve person the account wrote to, or whose conversation ended in the reserve
    Nomzodlar  the interview is done, HR's decision is awaited
    Xodimlar   hired (decided by a PERSON at HR)
    Rad        rejected (by HR), or the stage says so

The code decides the folder from the card (`status`); `sync` makes the account's folders say the same:
- only OUR folders change: the ids kept in the database (RecruitingSettings.tg_folders); a folder with our exact
  title is adopted only when no id is kept for it yet. The owner's own folders are never read for more than their id
  and never written;
- idempotent: a folder is written only when its title or its chats differ from what it should be, so a second run
  writes nothing;
- one chat is in one of our folders: moving to another status takes it out of the old folder in the same run;
- Telegram's limits without Premium: at most 10 folders in all (the owner's count too) — a folder of ours that would
  be the 11th is not made (logged «tg_folders.full», tried again on the next run); at most 100 chats in one folder —
  the 100 most recently changed cards are kept, the rest stay in «All chats» (logged «tg_folders.overflow»);
- Telegram refuses an empty folder: ours is deleted when nothing is left in it, and made again when someone comes.

Run on every change of a status (`poke()`: the runner's account loop wakes) and every SYNC_SECONDS whatever happens.
Never a person's name or text: the folders hold chats, the log holds counts."""

from __future__ import annotations

import threading
from typing import Any, Dict, Iterable, List, Optional, Tuple

FOLDERS: Tuple[Tuple[str, str, str], ...] = (
    ("yangi", "Yangi", "🆕"),
    ("suhbat", "Suhbat", "💬"),
    ("rezerv", "Rezerv", "📁"),
    ("nomzod", "Nomzodlar", "⭐"),
    ("xodim", "Xodimlar", "✅"),
    ("rad", "Rad", "⛔"),
)
KEYS = tuple(k for k, _, _ in FOLDERS)
TITLE = {k: t for k, t, _ in FOLDERS}
EMOJI = {k: e for k, _, e in FOLDERS}
MAX_FOLDERS = 10              # Telegram without Premium: folders per account, the owner's own included
MAX_PEERS = 100               # chats included in one folder without Premium
FIRST_ID = 2                  # 0 and 1 are Telegram's own ("All chats", the archive)
SYNC_SECONDS = 600            # the sync runs this often even when nothing poked it

_poked = threading.Event()


def poke() -> None:
    """A status changed: the account loop syncs the folders on its next beat (never waits for SYNC_SECONDS)."""
    _poked.set()


def poked() -> bool:
    """Whether a status changed since the last call (and forgets it)."""
    if _poked.is_set():
        _poked.clear()
        return True
    return False


_watching = threading.Lock()
_watched: List[bool] = []


def watch() -> None:
    """Every write to what decides a folder (a card, a candidate, a bot chat, an interview) pokes the sync. Once per
    process; nothing else is done on the write (the sync itself runs on the account's own thread)."""
    with _watching:
        if _watched:
            return
        from django.db.models.signals import post_delete, post_save

        from ..models import Candidate
        from ..yollash_models import BotChat, CandidateCard, InterviewSession

        def _changed(**_: Any) -> None:
            poke()

        for model in (Candidate, CandidateCard, BotChat, InterviewSession):
            post_save.connect(_changed, sender=model, dispatch_uid=f"hr-folders-save-{model.__name__}", weak=False)
            post_delete.connect(_changed, sender=model, dispatch_uid=f"hr-folders-delete-{model.__name__}", weak=False)
        _watched.append(True)


# ------------------------------------------------------------------ which folder a card belongs in

def status(card: Any) -> Optional[str]:
    """The folder of one card (a CandidateCard with its candidate), or None when it has no chat on the account."""
    from ..models import StageKind
    from ..yollash_models import BotChat, Decision, InterviewSession
    cand = card.candidate
    kind = getattr(getattr(cand, "stage", None), "kind", "")
    if card.decision == Decision.HIRED or kind == StageKind.HIRED:
        return "xodim"
    if card.decision == Decision.REJECTED or kind == StageKind.REJECTED:
        return "rad"
    chat = BotChat.objects.filter(telegram_user_id=card.telegram_user_id).only("state", "candidate_id").first()
    if cand.job_id is not None:
        last = InterviewSession.objects.filter(candidate=cand).order_by("-id").only("status").first()
        if last is not None and last.status == "DONE":
            return "nomzod"
        return "suhbat"
    if chat is not None and chat.state != "DONE":
        return "suhbat"
    if str(card.external_ref or "").startswith("dm:") and chat is None:
        return "yangi"
    return "rezerv"


def _on_account(cards: Iterable[Any]) -> List[Any]:
    """The cards whose person has a chat with the account: the account wrote to them, they wrote first, or they talk."""
    from ..yollash_models import BotChat, OutreachContact
    cards = list(cards)
    sent = set(OutreachContact.objects.filter(candidate_id__in=[c.candidate_id for c in cards],
                                              first_sent_at__isnull=False).values_list("candidate_id", flat=True))
    talking = set(BotChat.objects.filter(telegram_user_id__in=[c.telegram_user_id for c in cards])
                  .values_list("telegram_user_id", flat=True))
    return [c for c in cards if c.candidate_id in sent or c.telegram_user_id in talking
            or str(c.external_ref or "").startswith("dm:")]


def wanted() -> Tuple[Dict[str, List[int]], Dict[str, int]]:
    """({folder: [Telegram user ids, most recently changed first, at most MAX_PEERS]}, {folder: chats left out}).
    One person, one folder: their most recently changed card decides it."""
    from ..yollash_models import CandidateCard, Origin
    cards = (CandidateCard.objects.filter(telegram_user_id__isnull=False,
                                          origin__in=(Origin.TELEGRAM, Origin.HH, Origin.MANUAL))
             .select_related("candidate", "candidate__stage").order_by("-updated_at", "-id"))
    out: Dict[str, List[int]] = {k: [] for k in KEYS}
    over: Dict[str, int] = {}
    seen = set()
    for card in _on_account(cards):
        uid = int(card.telegram_user_id)
        if uid in seen:
            continue
        seen.add(uid)
        key = status(card)
        if key is None:
            continue
        if len(out[key]) < MAX_PEERS:
            out[key].append(uid)
        else:
            over[key] = over.get(key, 0) + 1
    return out, over


# ------------------------------------------------------------------ the account's folders made to say the same

def _kept() -> Dict[str, int]:
    from . import records
    row = records.settings()
    return {k: int(v) for k, v in (row.tg_folders or {}).items() if k in KEYS and str(v).isdigit()}


def _keep(ids: Dict[str, int]) -> None:
    from ..yollash_models import RecruitingSettings
    from . import records
    row = records.settings()
    RecruitingSettings.objects.filter(id=row.id).update(tg_folders={k: int(v) for k, v in ids.items()})


def sync(account: Any) -> Dict[str, Any]:
    """The account's folders of ours made to match the cards. Returns what changed:
    {"written": [keys], "deleted": [keys], "full": [keys], "overflow": {key: n}}."""
    from . import records
    report: Dict[str, Any] = {"written": [], "deleted": [], "full": [], "overflow": {}}
    if account is None or not hasattr(account, "folders"):
        return report
    want, over = wanted()
    report["overflow"] = over
    existing = {int(f["id"]): f for f in account.folders()}
    ids = _kept()
    for key, fid in list(ids.items()):                   # deleted by hand in Telegram: made again when needed
        if fid not in existing:
            ids.pop(key)
    for key in KEYS:                                     # a folder with our exact title, nothing kept: adopted
        if key not in ids:
            same = [fid for fid, f in existing.items() if f.get("title") == TITLE[key] and fid not in ids.values()]
            if len(same) == 1:
                ids[key] = same[0]
    for key in KEYS:
        peers = want[key]
        fid = ids.get(key)
        if fid is None:
            if not peers:
                continue
            if len(existing) >= MAX_FOLDERS:
                report["full"].append(key)
                continue
            fid = next(i for i in range(FIRST_ID, FIRST_ID + 256) if i not in existing)
            existing[fid] = {"id": fid, "title": TITLE[key], "peers": []}
            ids[key] = fid
        current = existing[fid]
        if not peers:
            account.drop_folder(fid)
            existing.pop(fid, None)
            ids.pop(key)
            report["deleted"].append(key)
            continue
        if current.get("title") == TITLE[key] and list(current.get("peers") or []) == peers:
            continue                                     # already right: nothing written
        account.save_folder(fid, TITLE[key], peers, EMOJI[key])
        existing[fid] = {"id": fid, "title": TITLE[key], "peers": list(peers)}
        report["written"].append(key)
    _keep(ids)
    if report["full"]:
        records.event("tg_folders.full", detail=f"10 folders already: {', '.join(report['full'])} not made")
    if over:
        records.event("tg_folders.overflow",
                      detail="; ".join(f"{TITLE[k]}: {n} beyond {MAX_PEERS}" for k, n in sorted(over.items())))
    if report["written"] or report["deleted"]:
        records.event("tg_folders.synced", detail=f"written {report['written']}, deleted {report['deleted']}")
    return report


__all__ = ["FOLDERS", "MAX_FOLDERS", "MAX_PEERS", "SYNC_SECONDS", "poke", "poked", "watch", "status", "wanted", "sync"]
