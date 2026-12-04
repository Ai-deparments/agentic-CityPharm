"""The bytes of HR files (coordinator-owned): shared folders and employee files (documents), an employee's documents
tab (employees), candidates' CVs, photos and attachments (recruitment). One rule for all of them:

- Where: `HR_FILES_DIR` if set (the tests do), else <company folder>/data/hr-files (mode 700), beside the training
  materials (data/hr-materials). `data/` is the company's data: on two servers (decisions/016) companydata saves it
  to the company's database and puts it back in the copy in memory after a reboot, so the runtime and the web pages
  see the same files and none is lost; on one server it is the company's folder (kept by its backup, never in git).
  Until 21.11 it was var/hr-files, which a copy in memory (/dev/shm) lost at every reboot: files found there are
  copied over once per process (never moved, never over a file already there). Never the repository: a server
  without a company folder refuses to keep a file (409) instead of writing next to the code.
- What: pdf, docx, xlsx, png, jpg — by extension, by the declared type and by the first bytes (a `.pdf` that is HTML is
  refused); at most 10 MB.
- Names: the stored file is named by the server (`<prefix>-<sha256[:16]>`, no `/`, no leading dot); the person's file
  name is only shown and sent back in Content-Disposition, cleaned (`safe_name`). A `../` in a name is cut off.
- Downloads: `attachment(...)` — an attachment, `nosniff`, `no-store`; the views check scope first and answer 404.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import threading
from pathlib import Path
from typing import Iterable, Optional, Tuple

from django.conf import settings
from django.db import router, transaction
from django.http import FileResponse

from hrapp.apps.hr.access import HrError

MAX_FILE_BYTES = 10 * 1024 * 1024
UPLOAD_LIMIT = MAX_FILE_BYTES + 64 * 1024               # the multipart envelope around a 10 MB file
# extension → the MIME type stored; a declared type must be one of these (or octet-stream) for that extension.
ALLOWED = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
}
KIND_OF = {"pdf": "pdf", "docx": "doc", "xlsx": "sheet", "png": "image", "jpg": "image", "jpeg": "image"}
# the first bytes each type starts with (docx/xlsx are zip archives)
MAGIC = {"pdf": (b"%PDF-",), "docx": (b"PK\x03\x04",), "xlsx": (b"PK\x03\x04",), "png": (b"\x89PNG\r\n\x1a\n",),
         "jpg": (b"\xff\xd8\xff",), "jpeg": (b"\xff\xd8\xff",)}
_UNSAFE = re.compile(r'[\x00-\x1f\x7f"\\/:*?<>|]')


PLACE = ("data", "hr-files")             # the company's data: saved with it (companydata), back after a reboot
OLD_PLACE = ("var", "hr-files")          # before 21.11: lost with the copy in memory at a reboot
_carried: set = set()
_carry_lock = threading.Lock()


def files_dir() -> Path:
    """Where file bytes live: `HR_FILES_DIR` if set, else <company folder>/data/hr-files, made on demand (mode 700)."""
    configured = getattr(settings, "HR_FILES_DIR", None)
    if configured:
        root = Path(configured)
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        return root
    company = getattr(settings, "COMPANY_DIR", None) or os.environ.get("COMPANY_DIR")
    if not company:
        raise HrError("no company folder on this server: files cannot be kept", "state", 409)
    root = Path(company).joinpath(*PLACE)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    carry_over(Path(company).joinpath(*OLD_PLACE), root)
    return root


def carry_over(old: Path, root: Path) -> int:
    """Files kept in the old place (var/hr-files) copied into `root`, once per process: a copy (the old file stays),
    never over a file already in `root`, never a link or a name the server would not have made. Returns how many."""
    key = (str(old), str(root))
    with _carry_lock:
        if key in _carried:
            return 0
        _carried.add(key)
        if not old.is_dir() or old.is_symlink():
            return 0
        copied = 0
        for path in sorted(old.iterdir()):
            name = path.name
            if (path.is_symlink() or not path.is_file() or name.startswith(".") or "/" in name or "\\" in name
                    or name.endswith(".part")):
                continue
            target = root / name
            if target.exists():
                continue
            part = root / f"{name}.{os.getpid()}.part"
            try:
                shutil.copyfile(path, part)
                os.chmod(part, 0o600)
                if target.exists():                     # another process copied it meanwhile
                    part.unlink(missing_ok=True)
                    continue
                os.replace(part, target)
                copied += 1
            except OSError:
                part.unlink(missing_ok=True)
        return copied


def extension(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def safe_name(name: str, limit: int = 200) -> str:
    """A person's file name as it may be shown and sent back: the last path part only (`../../x.pdf` → `x.pdf`), no
    control characters, quotes or separators, no leading dots, at most `limit` characters (the extension kept)."""
    text = str(name or "").replace("\\", "/").split("/")[-1]
    text = _UNSAFE.sub("_", text).strip().lstrip(".").strip()
    if len(text) > limit:
        ext = extension(text)
        keep = limit - len(ext) - 1 if ext and len(ext) < 10 else limit
        text = text[:keep] + ("." + ext if ext and len(ext) < 10 else "")
    return text


def check_upload(name: str, declared_mime: str, size: int) -> str:
    """The MIME type to store, or HrError: the allowlist (pdf/docx/xlsx/png/jpg) and the 10 MB cap."""
    clean = safe_name(name, 255)
    if not clean:
        raise HrError("file name is required", "validation", 400, {"file": "name"})
    ext = extension(clean)
    mime = ALLOWED.get(ext)
    declared = (declared_mime or "").split(";")[0].strip().lower()
    if mime is None or (declared and declared not in {mime, "application/octet-stream"}):
        raise HrError("only pdf, docx, xlsx, png and jpg files", "validation", 415, {"file": "type"})
    if size <= 0:
        raise HrError("the file is empty", "validation", 400, {"file": "empty"})
    if size > MAX_FILE_BYTES:
        raise HrError("the file is bigger than 10 MB", "validation", 413, {"file": "too_big"})
    return mime


def read_upload(uploaded) -> Tuple[str, str, list, int, str]:
    """Checks one django UploadedFile: (clean name, MIME, chunks, size, sha256). The bytes stay in memory (≤ 10 MB)
    until `keep` writes them, so nothing is on disk for a refused file."""
    mime = check_upload(uploaded.name, getattr(uploaded, "content_type", ""), uploaded.size)
    name = safe_name(uploaded.name, 255)
    digest, size, chunks = hashlib.sha256(), 0, []
    for chunk in uploaded.chunks():
        size += len(chunk)
        if size > MAX_FILE_BYTES:
            raise HrError("the file is bigger than 10 MB", "validation", 413, {"file": "too_big"})
        digest.update(chunk)
        chunks.append(chunk)
    head = b"".join(chunks)[:16] if chunks else b""
    if not any(head.startswith(m) for m in MAGIC.get(extension(name), ())):
        raise HrError("the file's content is not what its name says", "validation", 415, {"file": "type"})
    return name, mime, chunks, size, digest.hexdigest()


def keep(stored_name: str, chunks: Iterable[bytes]) -> Path:
    """Writes the bytes under `files_dir()` as `stored_name` (made by the server, never a person's name), mode 600."""
    if not stored_name or "/" in stored_name or "\\" in stored_name or stored_name.startswith("."):
        raise HrError("bad stored name", "state", 409)
    path = files_dir() / stored_name
    part = path.with_name(f"{stored_name}.{os.getpid()}.{threading.get_ident()}.part")   # never saved half-written
    try:
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "wb") as out:
            for chunk in chunks:
                out.write(chunk)
        os.chmod(part, 0o600)
        os.replace(part, path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return path


def path_of(stored_name: str) -> Path:
    """The file behind a stored name, or 404 (an empty name — a seed or a metadata-only row — or bytes gone)."""
    if not stored_name or "/" in stored_name or "\\" in stored_name or stored_name.startswith("."):
        raise HrError("the file's bytes are not on this server", "not_found", 404)
    root = files_dir()
    path = root / stored_name
    if path.resolve().parent != root.resolve() or not path.is_file():
        raise HrError("the file's bytes are not on this server", "not_found", 404)
    return path


def forget(stored_name: Optional[str]) -> None:
    """Removes the bytes behind a stored name, quietly (a missing file or folder is fine)."""
    if not stored_name or "/" in stored_name or "\\" in stored_name or stored_name.startswith("."):
        return
    try:
        (files_dir() / stored_name).unlink(missing_ok=True)
    except (OSError, HrError):
        pass


def db_of(model) -> str:
    """The database a model's rows are written to in this request (the pages' server routes each company's queries to
    its own alias, not `default`): the one `transaction.atomic(using=…)` and `on_commit(using=…)` must name."""
    return router.db_for_write(model) or "default"


def forget_later(stored_name: Optional[str], model) -> None:
    """Removes the bytes once the row that named them is gone for good (after the commit; at once outside one)."""
    if stored_name:
        transaction.on_commit(lambda: forget(stored_name), using=db_of(model))


def mime_of(name: str) -> str:
    return ALLOWED.get(extension(name), "application/octet-stream")


INLINE = {"pdf", "png", "jpg", "jpeg"}            # what the page may show in its own window (`?inline=1`)


def attachment(path: Path, name: str, mime: Optional[str] = None, inline: bool = False) -> FileResponse:
    """The download answer: an attachment under the cleaned name, never sniffed, never cached. `inline` (a PDF or a
    picture shown in the page's preview window) opens it in place instead, framed by this site only, with a policy
    that lets nothing in it run or load from anywhere; any other type stays an attachment."""
    shown = safe_name(name) or "fayl"
    ext = extension(shown)
    in_place = inline and ext in INLINE
    response = FileResponse(open(path, "rb"), content_type=ALLOWED.get(ext) if in_place else (mime or mime_of(shown)),
                            as_attachment=not in_place, filename=shown)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "no-store"
    if in_place:
        response["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'self'"
        response["X-Frame-Options"] = "SAMEORIGIN"
    return response


# ------------------------------------------------------------------ pictures and videos (2026-11-27)
# A branch's "how to get there" picture and video, and a person's photo, sent to a candidate invited to an interview
# (recruitment/yollash/taklif.py): the same folder and the same rules, with mp4 allowed for a video, up to 50 MB.
MAX_VIDEO_BYTES = 50 * 1024 * 1024
VIDEO_UPLOAD_LIMIT = MAX_VIDEO_BYTES + 64 * 1024
MEDIA = {"image": {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg"},
         "video": {"mp4": "video/mp4"}}
MEDIA_LIMIT = {"image": MAX_FILE_BYTES, "video": MAX_VIDEO_BYTES}


def _media_head_ok(ext: str, head: bytes) -> bool:
    if ext == "mp4":
        return len(head) >= 12 and head[4:8] == b"ftyp"
    return any(head.startswith(m) for m in MAGIC.get(ext, ()))


def media_check(kind: str, name: str, declared_mime: str, size: int) -> Tuple[str, str]:
    """(extension, MIME) of a picture (png/jpg ≤ 10 MB) or a video (mp4 ≤ 50 MB), or HrError."""
    allowed = MEDIA.get(kind)
    if allowed is None:
        raise HrError("bad kind", "validation", 400, {"kind": "image | video"})
    ext = extension(safe_name(name, 255))
    mime = allowed.get(ext)
    declared = (declared_mime or "").split(";")[0].strip().lower()
    if mime is None or (declared and declared not in {mime, "application/octet-stream"}):
        raise HrError("only png and jpg pictures" if kind == "image" else "only mp4 videos", "validation", 415,
                      {"file": "type"})
    if size <= 0:
        raise HrError("the file is empty", "validation", 400, {"file": "empty"})
    if size > MEDIA_LIMIT[kind]:
        raise HrError(f"the file is bigger than {MEDIA_LIMIT[kind] // (1024 * 1024)} MB", "validation", 413,
                      {"file": "too_big"})
    return ext, mime


def keep_media(kind: str, prefix: str, name: str, declared_mime: str, chunks: Iterable[bytes], size: int) -> str:
    """Checks and writes one picture or video; returns its stored name (`<prefix>-<sha256[:16]>.<ext>`: the extension
    stays so Telegram shows a video as a video). Nothing is on disk for a refused file."""
    ext, _ = media_check(kind, name, declared_mime, size)
    digest, total, kept = hashlib.sha256(), 0, []
    for chunk in chunks:
        total += len(chunk)
        if total > MEDIA_LIMIT[kind]:
            raise HrError(f"the file is bigger than {MEDIA_LIMIT[kind] // (1024 * 1024)} MB", "validation", 413,
                          {"file": "too_big"})
        digest.update(chunk)
        kept.append(chunk)
    if not _media_head_ok(ext, b"".join(kept)[:16] if kept else b""):
        raise HrError("the file's content is not what its name says", "validation", 415, {"file": "type"})
    stored = f"{re.sub(r'[^a-z0-9]', '', prefix.lower())[:20] or 'media'}-{digest.hexdigest()[:16]}.{ext}"
    keep(stored, kept)
    return stored


def keep_uploaded_media(kind: str, prefix: str, uploaded) -> str:
    """keep_media for a django UploadedFile (the cabinet's upload)."""
    media_check(kind, uploaded.name, getattr(uploaded, "content_type", ""), uploaded.size)
    return keep_media(kind, prefix, uploaded.name, getattr(uploaded, "content_type", ""), uploaded.chunks(),
                      uploaded.size)


def keep_local_media(kind: str, prefix: str, source: Path) -> str:
    """keep_media for a file on this server (filling a branch from the company's own folder)."""
    source = Path(source)
    size = source.stat().st_size
    media_check(kind, source.name, "", size)

    def chunks():
        with open(source, "rb") as fh:
            while True:
                block = fh.read(1024 * 1024)
                if not block:
                    return
                yield block
    return keep_media(kind, prefix, source.name, "", chunks(), size)


def media_mime(stored_name: str) -> str:
    ext = extension(stored_name)
    for allowed in MEDIA.values():
        if ext in allowed:
            return allowed[ext]
    return "application/octet-stream"


def media_response(stored_name: str) -> FileResponse:
    """A picture or video shown in the cabinet (inline, never sniffed, never cached, nothing in it runs)."""
    path = path_of(stored_name)
    response = FileResponse(open(path, "rb"), content_type=media_mime(stored_name))
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "no-store"
    response["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; media-src 'self'; frame-ancestors 'self'"
    return response
