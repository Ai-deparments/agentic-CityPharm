"""Uploading, listing and removing an HR agent's materials (the views stay thin; docs/hr-materials.md).

Where the bytes live: `<company>/data/hr-materials/<agent>/<random>.<ext>` (mode 600, folders 700) — the company's own
folder, never a repository (`data/` is in the client folder's .gitignore and in companydata.DATA, so the two-server mode
keeps it in the company's database). Settings may move it (`HR_MATERIALS_DIR`, the tests do); without a company folder
an upload is refused rather than written next to the code.

What is kept in the database: the file's text, cut into passages (`MaterialChunk`), read once at upload with
hrapp/files.py (PDF text layer, Word, Excel row by row, .txt/.md/.csv). A file whose text cannot be read is kept with
its reason (`status=failed`, `problem`) so the page can say why; it is never searchable. A damaged file the reader
breaks on (a Word file with cut-off XML) is refused with 400 before anything is written: no file, no row.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional

from django.conf import settings
from django.db import transaction

from hrapp.apps.hr.access import HrError
from hrapp.files import FileError, read_text

from .models import AgentMaterial, MaterialAgent, MaterialChunk, MaterialKind, MaterialStatus

AGENTS = ("head", "recruiter", "onboarding", "payroll", "analyst")       # marketplace/departments/hr/agents
ENGINE_IDS = {a: f"hr.{a}" for a in AGENTS}                             # the agent ids in a running company
EXTENSIONS = (".pdf", ".docx", ".xlsx", ".txt", ".md", ".csv")
MAX_BYTES = 10 * 1024 * 1024
UPLOAD_LIMIT = MAX_BYTES + 64 * 1024                                    # the multipart envelope around a 10 MB file
CHUNK_CHARS = 1000
MAX_CHUNKS = 600                                                        # ~600k characters of one file are read
TITLE_MAX, ROLE_MAX = 200, 80
APOSTROPHES = "ʻʼ'‘’`´"


# ------------------------------------------------------------------ helpers
def manager(model, db: Optional[str] = None):
    """A model's manager on `db` (the runtime's store alias), or the default one (the web pages' company)."""
    return model.objects.db_manager(db) if db else model.objects


def alias(db: Optional[str] = None) -> str:
    return db or AgentMaterial.objects.db


def role_key(text: Any) -> str:
    """A job title as it is matched: lower case, apostrophes as one sign, single spaces ("Sotuvchi " = "sotuvchi")."""
    value = str(text or "").strip().lower()
    value = re.sub(f"[{APOSTROPHES}]", "'", value)
    return " ".join(value.split())[:ROLE_MAX]


def searchable(text: str) -> str:
    """A passage as the search reads it: lower case, the apostrophes left out (oʻqish = o'qish = oqish)."""
    return " ".join(re.sub(f"[{APOSTROPHES}]", "", text.lower()).split())


def materials_dir() -> Path:
    """The folder the files live in (made on demand, mode 700). HrError `state` without a company folder."""
    configured = getattr(settings, "HR_MATERIALS_DIR", None)
    if configured:
        root = Path(configured)
    else:
        company = getattr(settings, "COMPANY_DIR", None) or os.environ.get("COMPANY_DIR")
        if not company:
            raise HrError("no company folder on this server: materials cannot be kept", "state", 409)
        root = Path(company) / "data" / "hr-materials"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return root


def chunks(text: str, size: int = CHUNK_CHARS) -> Iterator[str]:
    """Paragraphs (blank lines, headings) packed into passages of about `size` characters; a longer paragraph is cut."""
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n(?=#)", text or "") if p.strip()]
    buf = ""
    for p in paras:
        if buf and len(buf) + len(p) + 2 > size:
            yield buf
            buf = ""
        while len(p) > size:
            yield p[:size]
            p = p[size:]
        buf = f"{buf}\n\n{p}" if buf else p
    if buf:
        yield buf


def _choice(value: Any, allowed, field: str) -> str:
    value = str(value or "").strip()
    if value not in allowed:
        raise HrError(f"{field}: one of {', '.join(allowed)}", "validation", 400, {field: "choice"})
    return value


def check(agent: Any, kind: Any, role: Any) -> Dict[str, str]:
    """The agent, kind and role of an upload as the rules allow them: company info is every agent's (`all`) and only it
    is; a lesson is the onboarding agent's; a role only on the onboarding agent's materials."""
    kind = _choice(kind, MaterialKind.values, "kind")
    agent = "all" if kind == MaterialKind.COMPANY_INFO else _choice(agent, AGENTS, "agent")
    if kind == MaterialKind.LESSON and agent != MaterialAgent.ONBOARDING:
        raise HrError("a lesson is the onboarding agent's material", "validation", 400, {"kind": "lesson_onboarding"})
    role_text = " ".join(str(role or "").split())[:ROLE_MAX]
    if role_text and agent != MaterialAgent.ONBOARDING:
        raise HrError("a role is chosen only for the onboarding agent's materials", "validation", 400, {"role": "onboarding_only"})
    return {"agent": agent, "kind": kind, "role": role_text}


# ------------------------------------------------------------------ upload
def store_upload(uploaded, agent: Any, kind: Any, role: Any = "", title: Any = "", user_id: Optional[int] = None,
                 db: Optional[str] = None) -> AgentMaterial:
    """Checks, keeps and reads one uploaded file (a Django UploadedFile, or anything with name/size/chunks())."""
    rules = check(agent, kind, role)
    name = Path(str(getattr(uploaded, "name", "") or "file")).name[:TITLE_MAX]
    ext = Path(name).suffix.lower()
    if ext not in EXTENSIONS:
        raise HrError(f"only {', '.join(EXTENSIONS)} files", "validation", 400, {"file": "type"})
    data = bytearray()
    for part in uploaded.chunks():
        data += part
        if len(data) > MAX_BYTES:
            raise HrError("the file is bigger than 10 MB", "validation", 413, {"file": "too_big"})
    if not data:
        raise HrError("the file is empty", "validation", 400, {"file": "empty"})
    shown = " ".join(str(title or "").split())[:TITLE_MAX] or Path(name).stem[:TITLE_MAX]
    # Read first, keep after: a file the reader breaks on (an Office file whose XML is cut off, a table it cannot
    # parse) is refused with 400 and leaves nothing behind — no file on disk, no row. A file the reader recognises as
    # unreadable (hrapp/files.py FileError: a scanned PDF, a broken PDF) is kept with its reason, as before.
    try:
        text, problem = _read(bytes(data), ext), ""
    except FileError as exc:
        text, problem = "", exc.code or "file.bad"
    except Exception:  # noqa: BLE001 — whatever a damaged file makes the parser raise: the person's error, not ours
        raise HrError("the file is damaged and cannot be read; save it again and upload it", "validation", 400,
                      {"file": "bad"}) from None
    if not problem and not text.strip():
        problem = "file.empty_text"                     # e.g. a scanned PDF: no text layer
    parts = list(chunks(text))[:MAX_CHUNKS] if not problem else []
    folder = materials_dir() / rules["agent"]
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    stored = f"{rules['agent']}/{secrets.token_hex(16)}{ext}"
    target = materials_dir() / stored
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(bytes(data))
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    try:
        with transaction.atomic(using=alias(db)):
            material = manager(AgentMaterial, db).create(
                agent=rules["agent"], kind=rules["kind"], role=rules["role"], role_key=role_key(rules["role"]),
                title=shown, file_name=name, stored_name=stored, ext=ext.lstrip("."), size_bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(), chars=sum(len(p) for p in parts),
                status=MaterialStatus.FAILED if problem else MaterialStatus.READY, problem=problem,
                uploaded_by_id=user_id)
            manager(MaterialChunk, db).bulk_create([MaterialChunk(material=material, seq=i, body=p, search_text=searchable(p))
                                                    for i, p in enumerate(parts)])
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return material


def _read(data: bytes, ext: str) -> str:
    """The text of the bytes, through hrapp/files.py (which reads by the file's suffix): a private temporary copy."""
    with tempfile.TemporaryDirectory(prefix="hr-material-") as tmp:
        path = Path(tmp) / f"material{ext}"
        path.write_bytes(data)
        return read_text(path)


# ------------------------------------------------------------------ reading and removing
def payload(m: AgentMaterial, preview: Optional[str] = None) -> Dict[str, Any]:
    return {"id": m.id, "agent": m.agent, "kind": m.kind, "role": m.role, "title": m.title, "fileName": m.file_name,
            "ext": m.ext, "sizeBytes": m.size_bytes, "chars": m.chars, "status": m.status, "problem": m.problem,
            "active": m.active, "createdAt": m.created_at.isoformat() if m.created_at else None,
            **({"preview": preview} if preview is not None else {})}


def listing(agent: Any = None, kind: Any = None, role: Any = None, db: Optional[str] = None,
            closed: Iterable[int] = ()) -> List[Dict[str, Any]]:
    """The active materials (filtered), each with the first 300 characters of its text — except `closed` ones: the
    materials of the viewer's own open lesson (`onboarding.services.studying`), whose text is their test's key."""
    qs = manager(AgentMaterial, db).filter(active=True)
    if agent:
        qs = qs.filter(agent=_choice(agent, MaterialAgent.values, "agent"))
    if kind:
        qs = qs.filter(kind=_choice(kind, MaterialKind.values, "kind"))
    if role is not None and str(role).strip():
        qs = qs.filter(role_key=role_key(role))
    rows = list(qs[:500])
    first = {c.material_id: c.body for c in manager(MaterialChunk, db).filter(material_id__in=[m.id for m in rows], seq=0)}
    shut = set(closed)
    return [payload(m, None if m.id in shut else (first.get(m.id) or "")[:300]) for m in rows]


def remove(material_id: int, db: Optional[str] = None) -> AgentMaterial:
    """A material taken away: no agent finds it from now on (its passages go), its file is deleted; the row stays so
    the lessons made of it still say what they were."""
    with transaction.atomic(using=alias(db)):
        material = manager(AgentMaterial, db).select_for_update().filter(id=material_id, active=True).first()
        if material is None:
            raise HrError("no such material", "not_found", 404)
        manager(MaterialChunk, db).filter(material=material).delete()
        stored = material.stored_name
        material.active, material.stored_name = False, ""
        material.save(update_fields=["active", "stored_name", "updated_at"])
    if stored:
        root = materials_dir().resolve()
        target = (root / stored).resolve()
        if root in target.parents:
            target.unlink(missing_ok=True)
    return material


def roles(db: Optional[str] = None) -> List[Dict[str, Any]]:
    """The roles a lesson can be made for: every role the onboarding agent has materials for (with how many), and the
    company's job titles (hr_job_title) so HR can type one that has none yet."""
    from hrapp.apps.hr.core.models import JobTitle
    out: Dict[str, Dict[str, Any]] = {}
    for m in manager(AgentMaterial, db).filter(active=True, status=MaterialStatus.READY, agent=MaterialAgent.ONBOARDING):
        if m.role_key:
            row = out.setdefault(m.role_key, {"role": m.role, "materials": 0})
            row["materials"] += 1
    for name in manager(JobTitle, db).values_list("name", flat=True):
        out.setdefault(role_key(name), {"role": name, "materials": 0})
    return sorted(out.values(), key=lambda r: (-r["materials"], r["role"].lower()))
