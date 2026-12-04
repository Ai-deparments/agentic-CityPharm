"""The media inbox: ready videos sent to the content bot, each kept under a code (V-0001, V-0002…) until it is
published or forgotten. It lives in the company's home folder on disk (companydata.home), never in the company's
database (media/ is not in companydata.DATA) and never where a person names the path: the code is ours."""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

CODE = re.compile(r"^V-\d{4,}$")
SUFFIXES = (".mp4", ".mov")


class Inbox:
    def __init__(self, home: Path):
        self.folder = Path(home) / "media" / "inbox"

    def _ready(self) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        os.chmod(self.folder, 0o700)                    # only the platform's own user reads the company's videos
        return self.folder

    def _files(self) -> Iterable[Path]:
        if not self.folder.is_dir():
            return []
        return [p for p in self.folder.iterdir() if p.is_file() and CODE.match(p.stem) and p.suffix in SUFFIXES]

    def keep(self, data: bytes, suffix: str, seconds: Optional[float]) -> Dict[str, Any]:
        """Save `data` under the next free code; two savers never get the same one (O_EXCL)."""
        suffix = suffix.lower() if suffix.lower() in SUFFIXES else ".mp4"
        folder = self._ready()
        number = max((int(p.stem[2:]) for p in self._files()), default=0)
        while True:
            number += 1
            code = f"V-{number:04d}"
            if any((folder / f"{code}{s}").exists() for s in SUFFIXES):
                continue
            path = folder / f"{code}{suffix}"
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                continue
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.chmod(path, 0o600)
            return {"code": code, "path": str(path), "bytes": len(data), "seconds": seconds}

    def find(self, code: Any) -> Optional[Path]:
        """The file of a code, or None: only codes of this inbox, never a path."""
        if not isinstance(code, str) or not CODE.match(code):
            return None
        for suffix in SUFFIXES:
            path = self.folder / f"{code}{suffix}"
            if path.is_file():
                return path
        return None

    def remove(self, code: str) -> None:
        path = self.find(code)
        if path is not None:
            try:
                path.unlink()
            except OSError:
                pass

    def purge(self, now: datetime, keep_days: int, keep: Iterable[str] = ()) -> int:
        """Delete files older than `keep_days` that no scheduled post still needs; how many went."""
        cutoff = now.timestamp() - max(1, int(keep_days)) * 86400
        wanted = set(keep or ())
        removed = 0
        for path in self._files():
            if path.stem in wanted:
                continue
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
                    removed += 1
            except OSError:
                pass
        return removed
