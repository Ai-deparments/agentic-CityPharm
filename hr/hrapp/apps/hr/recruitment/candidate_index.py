"""The candidate search index kept up to date by itself (the owner, 2026-11-27: «сделай автоиндексирование чанков, чтобы
данные попадали всегда в поиск»). Nobody runs a command: every write path re-chunks the candidate it touched.

What a candidate is searched by (one chunk row per passage, `search_models.CandidateChunk`): their name and Telegram
username, the wanted position (card headline), the vacancy they are on, skills, city, the resume text (card summary,
cover letter), an attached CV's text, HR's comments and evaluation notes, their interview answers (never the questions:
those are the company's words) and their own messages to the recruiter (never the recruiter's). Each is cleaned first:
no clause about age, sex, family, faith, nationality or health ever enters the index (privacy.without_protected_facts),
and the card's age and gender fields are never read. What the outbound radar wrote about the vacancy a lead was found
for (card.vacancy, card.match_reason) describes the vacancy, not the person: not indexed.

How it stays current:
1. Saves and deletes — `post_save` / `post_delete` on every model that feeds the text (`connect()`, from the HR app's
   ready()): the candidate is marked and re-chunked when the transaction commits (`transaction.on_commit`; at once
   outside a transaction). A save whose `update_fields` touch nothing searchable marks nothing.
2. Bulk writes — `QuerySet.update()`, `bulk_create()` and `bulk_update()` send no signals, so these models' managers are
   `IndexedQuerySet`: the rows' candidates are read before the update and marked after it (related managers inherit
   it: `session.answers.update(…)` too). Deletes always send signals (they are connected, so Django never fast-deletes).
3. A search first re-chunks what this thread marked and has not committed yet (its own writes, in its own transaction),
   and every candidate that has no chunks at all (a database from before this index): so a search is never behind.
4. The reconciler (`reconcile()`), on the HR runtime's own thread (`runner.index_loop`): at start and every
   `RECONCILE_SECONDS` the candidates whose rows changed after their chunks were built (updated_at / created_at /
   uploaded_at newer than `indexed_at`, or no state row), and once a company day every candidate by its digest
   (`sweep()`: what a timestamp cannot show, e.g. a deleted comment). A rebuild whose sources hash to the same digest
   writes nothing. `./manage.py hr_search_index [--full]` does the same by hand.

A failure while indexing never fails the write that caused it: it is printed (a type name, never text) and the
reconciler picks the candidate up on its next beat.
"""

from __future__ import annotations

import hashlib
import json
import threading
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from django.db import models, transaction

BATCH = 300                          # candidates gathered per round of queries
RECONCILE_SECONDS = 120
MAX_CHUNKS = 60                      # per candidate: a very long dialog or CV never floods the index
SOURCE_CHARS = 20000                 # per source text
FILE_BYTES = 5 * 1024 * 1024         # a CV larger than this is not read
CHUNK_CHARS = 1000
BODY_CHARS = 400                     # the passage kept to show why someone matched

# The fields of each model whose change changes the index (a save or an update touching only others marks nothing).
WATCHED: Dict[str, Set[str]] = {
    "Candidate": {"first_name", "last_name", "cover_letter", "job", "job_id"},
    "CandidateCard": {"candidate", "candidate_id", "telegram_username", "telegram_user_id", "headline", "skills", "city",
                      "summary"},
    "CandidateComment": {"candidate", "candidate_id", "body"},
    "CandidateEvaluation": {"candidate", "candidate_id", "note"},
    "CandidateFile": {"candidate", "candidate_id", "kind", "name", "stored_name", "sha256", "size"},
    "InterviewAnswer": {"session", "session_id", "answer"},
    "BotChat": {"candidate", "candidate_id", "telegram_user_id", "data"},
    "Job": {"title"},
}


# ------------------------------------------------------------------ which candidates a write touched
def _ids(values: Iterable[Any]) -> Set[int]:
    return {int(v) for v in values if v}


def candidates_of_rows(model: Any, qs: Any) -> Set[int]:
    """The candidates the rows of `qs` (a queryset of one of the WATCHED models) belong to."""
    name = model.__name__
    if name == "Candidate":
        return _ids(qs.values_list("id", flat=True))
    if name in ("CandidateCard", "CandidateComment", "CandidateEvaluation", "CandidateFile"):
        return _ids(qs.values_list("candidate_id", flat=True))
    if name == "InterviewAnswer":
        return _ids(qs.values_list("session__candidate_id", flat=True))
    if name == "Job":
        from .models import Candidate
        return _ids(Candidate.objects.using(qs.db).filter(job__in=qs.values("id")).values_list("id", flat=True))
    if name == "BotChat":
        rows = list(qs.values_list("candidate_id", "telegram_user_id"))
        return _ids(c for c, _ in rows) | _by_telegram([t for _, t in rows], qs.db)
    return set()


def _by_telegram(user_ids: Iterable[Any], using: str) -> Set[int]:
    from .yollash_models import CandidateCard
    ids = [int(t) for t in user_ids if t]
    if not ids:
        return set()
    return _ids(CandidateCard.objects.using(using).filter(telegram_user_id__in=ids).values_list("candidate_id", flat=True))


def candidates_of_objects(model: Any, objs: Iterable[Any], using: str) -> Set[int]:
    name = model.__name__
    objs = list(objs)
    if name == "Candidate":
        return _ids(o.pk for o in objs)
    if name in ("CandidateCard", "CandidateComment", "CandidateEvaluation", "CandidateFile"):
        return _ids(o.candidate_id for o in objs)
    if name == "InterviewAnswer":
        from .yollash_models import InterviewSession
        sessions = _ids(o.session_id for o in objs)
        return _ids(InterviewSession.objects.using(using).filter(id__in=sessions).values_list("candidate_id", flat=True))
    if name == "Job":
        from .models import Candidate
        return _ids(Candidate.objects.using(using).filter(job_id__in=[o.pk for o in objs if o.pk])
                    .values_list("id", flat=True))
    if name == "BotChat":
        return _ids(o.candidate_id for o in objs) | _by_telegram([o.telegram_user_id for o in objs], using)
    return set()


def _watched(model: Any, fields: Optional[Iterable[str]]) -> bool:
    if fields is None:
        return True
    return bool(WATCHED.get(model.__name__, set()) & set(fields))


class IndexedQuerySet(models.QuerySet):
    """The managers of the models the index reads from: bulk writes mark the candidates they touched (point 2)."""

    def update(self, **kwargs: Any) -> int:
        if not _watched(self.model, kwargs):
            return super().update(**kwargs)
        try:
            ids = candidates_of_rows(self.model, self)
        except Exception as exc:  # noqa: BLE001 — never fail the write: the reconciler catches up
            _log("mark", exc)
            ids = set()
        n = super().update(**kwargs)
        touch(ids, self.db)
        return n

    def bulk_create(self, objs: Any, *args: Any, **kwargs: Any) -> Any:
        made = super().bulk_create(objs, *args, **kwargs)
        self._mark_objects(made)
        return made

    def bulk_update(self, objs: Any, fields: Any, *args: Any, **kwargs: Any) -> Any:
        objs = list(objs)
        n = super().bulk_update(objs, fields, *args, **kwargs)
        if _watched(self.model, fields):
            self._mark_objects(objs)
        return n

    def _mark_objects(self, objs: Iterable[Any]) -> None:
        try:
            touch(candidates_of_objects(self.model, objs, self.db), self.db)
        except Exception as exc:  # noqa: BLE001
            _log("mark", exc)


# ------------------------------------------------------------------ marked → re-chunked on commit
_local = threading.local()


def _pending() -> Dict[str, Set[int]]:
    if not hasattr(_local, "pending"):
        _local.pending = {}
    return _local.pending


def touch(ids: Iterable[Any], using: str = "default") -> None:
    """Mark candidates whose searchable text may have changed: re-chunked when this transaction commits."""
    ids = _ids(ids)
    if not ids:
        return
    _pending().setdefault(using, set()).update(ids)
    transaction.on_commit(lambda: flush(using), using=using)


def flush(using: str = "default") -> int:
    """Re-chunk what this thread marked on `using` (the on_commit hook, and every search first)."""
    ids = _pending().pop(using, set())
    if not ids:
        return 0
    try:
        return reindex(ids, using)
    except Exception as exc:  # noqa: BLE001 — the reconciler picks them up
        _log("flush", exc)
        return 0


def _log(where: str, exc: BaseException) -> None:
    print(f"hr search index ({where}): {type(exc).__name__}", flush=True)      # never the text: it may name people


_connected: List[bool] = []
_connecting = threading.Lock()


def connect() -> None:
    """Every save and delete of a model the index reads re-chunks its candidate (point 1). Once per process."""
    with _connecting:
        if _connected:
            return
        from django.db.models.signals import post_delete, post_save

        from .models import Candidate, CandidateComment, CandidateEvaluation, CandidateFile, Job
        from .yollash_models import BotChat, CandidateCard, InterviewAnswer

        def saved(sender: Any, instance: Any, raw: bool = False, using: str = "default", update_fields: Any = None,
                  **_: Any) -> None:
            if raw or not _watched(sender, update_fields):
                return
            _mark_one(sender, instance, using)

        def deleted(sender: Any, instance: Any, using: str = "default", **_: Any) -> None:
            _mark_one(sender, instance, using)

        for model in (Candidate, CandidateCard, CandidateComment, CandidateEvaluation, CandidateFile, InterviewAnswer,
                      BotChat, Job):
            post_save.connect(saved, sender=model, dispatch_uid=f"hr-search-save-{model.__name__}", weak=False)
            post_delete.connect(deleted, sender=model, dispatch_uid=f"hr-search-delete-{model.__name__}", weak=False)
        _connected.append(True)


def _mark_one(model: Any, instance: Any, using: str) -> None:
    try:
        touch(candidates_of_objects(model, [instance], using), using)
    except Exception as exc:  # noqa: BLE001 — never fail the write
        _log("mark", exc)


# ------------------------------------------------------------------ the chunks of one candidate
def _clean_long(text: Any) -> str:
    from .yollash.privacy import without_protected_facts
    return without_protected_facts(str(text or "")[:SOURCE_CHARS])


def _clean_short(text: Any) -> str:
    from .yollash.privacy import without_protected_facts
    return without_protected_facts(str(text or "")[:SOURCE_CHARS], "")


def _pieces(text: str) -> List[str]:
    from hrapp.apps.hr.materials.services import chunks
    return [p for p in chunks(text, CHUNK_CHARS) if p.strip()]


def _file_text(name: str, stored_name: str) -> str:
    """An attached CV's text (PDF, Word, plain text), "" when its bytes are not here or cannot be read."""
    from pathlib import Path

    from hrapp import files as docs

    from ..files import path_of
    path = path_of(stored_name)
    if path.stat().st_size > FILE_BYTES:
        return ""
    suffix = Path(str(name or "")).suffix.lower() or path.suffix.lower()
    data = path.read_bytes()
    if suffix == ".pdf":
        return docs._pdf_text(data)
    if suffix == ".docx":
        return docs._docx_text(data)
    if suffix in docs.TEXT_TYPES:
        return docs.decode(data)
    return ""


def _gather(ids: Sequence[int], using: str) -> Dict[int, Dict[str, Any]]:
    """{candidate id: {"sources": [(kind, text)], "files": [(id, name, stored_name, sha256, size)]}} for the
    candidates that exist; a few queries for the whole batch."""
    from django.db.models import Q

    from .models import Candidate, CandidateComment, CandidateEvaluation, CandidateFile, FileKind
    from .yollash import dialog
    from .yollash_models import BotChat, InterviewAnswer
    out: Dict[int, Dict[str, Any]] = {}
    tg: Dict[int, int] = {}
    for c in Candidate.objects.using(using).filter(id__in=list(ids)).select_related("job", "card"):
        card = getattr(c, "card", None) if hasattr(c, "card") else None
        username = (card.telegram_username or "") if card is not None else ""
        src: List[Tuple[str, str]] = [("name", " ".join(x for x in (c.first_name, c.last_name, username) if x))]
        if card is not None:
            src += [("position", _clean_short(card.headline)), ("skills", _clean_short(card.skills)),
                    ("city", _clean_short(card.city)), ("resume", _clean_long(card.summary))]
            if card.telegram_user_id:
                tg[int(card.telegram_user_id)] = c.id
        if c.job_id:
            src.append(("vacancy", _clean_short(c.job.title)))
        src.append(("resume", _clean_long(c.cover_letter)))
        out[c.id] = {"sources": src, "files": []}
    if not out:
        return out
    found = list(out)
    for cid, body in (CandidateComment.objects.using(using).filter(candidate_id__in=found).order_by("at", "id")
                      .values_list("candidate_id", "body")):
        out[cid]["sources"].append(("note", _clean_long(body)))
    for cid, note in (CandidateEvaluation.objects.using(using).filter(candidate_id__in=found).exclude(note="")
                      .order_by("at", "id").values_list("candidate_id", "note")):
        out[cid]["sources"].append(("note", _clean_long(note)))
    for cid, answer in (InterviewAnswer.objects.using(using).filter(session__candidate_id__in=found)
                        .order_by("session_id", "position", "id").values_list("session__candidate_id", "answer")):
        out[cid]["sources"].append(("answer", _clean_long(answer)))
    for cid, tid, data in (BotChat.objects.using(using).filter(Q(candidate_id__in=found) | Q(telegram_user_id__in=list(tg)))
                           .order_by("id").values_list("candidate_id", "telegram_user_id", "data")):
        owner = cid if cid in out else tg.get(int(tid or 0))
        if owner is None:
            continue
        said = " ".join(str(t.get("text") or "") for t in dialog.of_chat(data) if t.get("by") == "person")
        out[owner]["sources"].append(("dialog", _clean_long(said)))
    for row in (CandidateFile.objects.using(using).filter(candidate_id__in=found, kind=FileKind.CV).exclude(stored_name="")
                .order_by("id").values_list("candidate_id", "id", "name", "stored_name", "sha256", "size")):
        out[row[0]]["files"].append(row[1:])
    return out


def _digest(entry: Dict[str, Any]) -> str:
    sources = [[k, t] for k, t in entry["sources"] if str(t or "").strip()]
    files = [[i, s, z] for i, _, _, s, z in entry["files"]]
    return hashlib.sha256(json.dumps([sources, files], ensure_ascii=False).encode("utf-8")).hexdigest()


def _chunk_rows(cid: int, entry: Dict[str, Any]) -> List[Dict[str, Any]]:
    from .roles import tokens
    sources = list(entry["sources"])
    for _, name, stored, _, _ in entry["files"]:
        try:
            sources.append(("file", _clean_long(_file_text(name, stored))))
        except Exception:  # noqa: BLE001 — bytes gone or unreadable: the rest is still indexed
            continue
    rows: List[Dict[str, Any]] = []
    seq: Dict[str, int] = {}
    for kind, text in sources:
        for piece in (_pieces(text) if kind in ("resume", "file", "note", "answer", "dialog") else [text]):
            words = tokens(piece)
            if not words:
                continue
            n = seq.get(kind, 0)
            seq[kind] = n + 1
            rows.append({"candidate_id": cid, "kind": kind, "seq": n, "body": " ".join(piece.split())[:BODY_CHARS],
                         "search_text": " ".join(words)})
            if len(rows) >= MAX_CHUNKS:
                return rows
    return rows


def reindex(ids: Iterable[Any], using: str = "default", *, force: bool = False) -> int:
    """Re-chunk these candidates (those that no longer exist lose their chunks with them). Only a candidate whose sources
    changed (another digest) is rewritten, unless `force`. Returns how many were rewritten."""
    from django.utils import timezone

    from .search_models import CandidateChunk, CandidateSearchState
    wanted = sorted(_ids(ids))
    done = 0
    for start in range(0, len(wanted), BATCH):
        batch = wanted[start:start + BATCH]
        moment = timezone.now()                       # before the sources are read: a later write is newer than this
        entries = _gather(batch, using)
        known = dict(CandidateSearchState.objects.using(using).filter(candidate_id__in=batch)
                     .values_list("candidate_id", "digest"))
        with transaction.atomic(using=using):
            gone = [i for i in batch if i not in entries]
            if gone:
                CandidateChunk.objects.using(using).filter(candidate_id__in=gone).delete()
                CandidateSearchState.objects.using(using).filter(candidate_id__in=gone).delete()
            for cid, entry in entries.items():
                digest = _digest(entry)
                if not force and known.get(cid) == digest:
                    CandidateSearchState.objects.using(using).filter(candidate_id=cid).update(indexed_at=moment)
                    continue
                rows = _chunk_rows(cid, entry)
                CandidateChunk.objects.using(using).filter(candidate_id=cid).delete()
                CandidateChunk.objects.using(using).bulk_create([CandidateChunk(**r) for r in rows])
                CandidateSearchState.objects.using(using).update_or_create(
                    candidate_id=cid, defaults={"digest": digest, "chunks": len(rows), "indexed_at": moment})
                done += 1
    return done


# ------------------------------------------------------------------ the safety net
_CHANGED = """
SELECT c.id FROM hr_candidate c
LEFT JOIN hr_candidate_search_state s ON s.candidate_id = c.id
LEFT JOIN hr_candidate_card k ON k.candidate_id = c.id
LEFT JOIN hr_job j ON j.id = c.job_id
WHERE s.candidate_id IS NULL
   OR c.updated_at > s.indexed_at OR k.updated_at > s.indexed_at OR j.updated_at > s.indexed_at
   OR EXISTS (SELECT 1 FROM hr_interview_session se JOIN hr_interview_answer a ON a.session_id = se.id
              WHERE se.candidate_id = c.id AND a.created_at > s.indexed_at)
   OR EXISTS (SELECT 1 FROM hr_candidate_comment m WHERE m.candidate_id = c.id AND m.at > s.indexed_at)
   OR EXISTS (SELECT 1 FROM hr_candidate_evaluation e WHERE e.candidate_id = c.id AND e.at > s.indexed_at)
   OR EXISTS (SELECT 1 FROM hr_candidate_file f WHERE f.candidate_id = c.id AND f.uploaded_at > s.indexed_at)
   OR EXISTS (SELECT 1 FROM hr_bot_chat b WHERE (b.candidate_id = c.id OR b.telegram_user_id = k.telegram_user_id)
              AND b.updated_at > s.indexed_at)
ORDER BY c.id LIMIT %s"""
_MISSING = """
SELECT c.id FROM hr_candidate c LEFT JOIN hr_candidate_search_state s ON s.candidate_id = c.id
WHERE s.candidate_id IS NULL ORDER BY c.id LIMIT %s"""


def missing(using: str = "default", limit: int = 5000) -> List[int]:
    """Candidates that were never chunked (one anti-join: cheap enough to ask before every search)."""
    from hrapp.apps.core.db import fetch
    return [r["id"] for r in fetch(using, _MISSING, [int(limit)])]


def changed(using: str = "default", limit: int = 5000) -> List[int]:
    from hrapp.apps.core.db import fetch
    return [r["id"] for r in fetch(using, _CHANGED, [int(limit)])]


def reconcile(using: str = "default", limit: int = 5000) -> Dict[str, int]:
    """The candidates changed since their chunks were built, and those never chunked, re-chunked (point 4): rewritten
    even when their digest still agrees, since a row newer than its chunks means the chunks were not built from it."""
    ids = changed(using, limit)
    return {"checked": len(ids), "rewritten": reindex(ids, using, force=True) if ids else 0}


def sweep(using: str = "default") -> Dict[str, int]:
    """Every candidate by its digest (once a day): what no timestamp shows (a deleted comment, a vanished file)."""
    from .models import Candidate
    ids = list(Candidate.objects.using(using).order_by("id").values_list("id", flat=True))
    return {"checked": len(ids), "rewritten": reindex(ids, using) if ids else 0}


def ready_for_search(using: str = "default") -> None:
    """Before a search (point 3): this thread's uncommitted marks, and every candidate never chunked."""
    flush(using)
    try:
        gap = missing(using)
        if gap:
            reindex(gap, using)
    except Exception as exc:  # noqa: BLE001 — the search still answers from what is indexed
        _log("search", exc)


__all__ = ["IndexedQuerySet", "touch", "flush", "connect", "reindex", "reconcile", "sweep", "missing", "changed",
           "ready_for_search"]
