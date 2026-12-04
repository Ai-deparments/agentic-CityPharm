"""Pictures staff send a customer from Marketing → Messages (the owner, 2026-11-21: pasted with Ctrl+V or chosen, shown
in the box before it goes, as in a chatbot). Each is kept in the company's folder, `seller-pictures/` (mode 700, files
600), under 32 random characters, so that:
- the page shows it in the conversation later (a message's media `{"kind": "photo", "stored": <name>}`);
- Instagram fetches it from the seller front's `/made/<name>` (Instagram takes pictures only by a link) for
  desk.PUBLIC_TTL after it was kept: the web pages' process keeps it, the runtime's serves it from the same folder.
A picture is kept KEEP_DAYS, then deleted when another is kept. Only JPEG and PNG, which Telegram and Instagram both
take as a photo (the page turns anything else into a JPEG before it sends it)."""

from __future__ import annotations

import os
import re
import secrets
import time
from pathlib import Path
from typing import Optional, Tuple, Union

FOLDER = "seller-pictures"
KEEP_DAYS = 90
MAX_BYTES = 8 * 2 ** 20                        # Instagram takes a picture up to 8 MB (Telegram 10)
TYPES = {".jpg": "image/jpeg", ".png": "image/png"}
NAME = re.compile(r"[A-Za-z0-9_-]{32}\.(jpg|png)")


class PictureError(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def kind(data: bytes) -> Optional[str]:
    """".jpg" or ".png" by the file's first bytes; None for anything else."""
    head = bytes(data[:8])
    if head[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if head == b"\x89PNG\r\n\x1a\n":
        return ".png"
    return None


def folder(company_dir: Union[str, Path]) -> Path:
    path = Path(company_dir) / FOLDER
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def keep(company_dir: Union[str, Path], data: bytes) -> str:
    """The picture saved; its name. PictureError `picture_empty`, `picture_too_big` or `not_a_picture`."""
    if not data:
        raise PictureError("picture_empty")
    if len(data) > MAX_BYTES:
        raise PictureError("picture_too_big")
    suffix = kind(data)
    if suffix is None:
        raise PictureError("not_a_picture")
    where = folder(company_dir)
    _forget_old(where)
    name = secrets.token_urlsafe(24) + suffix
    fd = os.open(where / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return name


def read(company_dir: Union[str, Path, None], name: str, within: Optional[float] = None) -> Optional[Tuple[bytes, str]]:
    """(bytes, type) of a kept picture; None for another name, one not kept (or gone), or, with `within`, one kept more
    than that many seconds ago."""
    if not company_dir or not NAME.fullmatch(name or ""):
        return None
    path = Path(company_dir) / FOLDER / name
    try:
        if within is not None and time.time() - path.stat().st_mtime > within:
            return None
        return path.read_bytes(), TYPES[path.suffix]
    except OSError:
        return None


def _forget_old(where: Path) -> None:
    edge = time.time() - KEEP_DAYS * 86400
    for path in where.iterdir():
        try:
            if NAME.fullmatch(path.name) and path.stat().st_mtime < edge:
                path.unlink()
        except OSError:
            continue
