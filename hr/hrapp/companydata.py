"""One server only: the company's folder is the folder on this computer (the platform's "two servers" mode, where a
company's files and keys lived in its database, is not part of the HR app). These answer as for a local folder."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, Optional


class DataError(RuntimeError):
    pass


def remote(folder: Path) -> bool:
    return False


def is_live(folder: Path) -> bool:
    return False


def home(folder: Path) -> Path:
    return Path(folder)


def resolve(folder: Path) -> Path:
    return Path(folder)


def saved(folder: Path) -> None:
    return None


def keep_saving(folder: Path, every: float = 0) -> Optional[threading.Thread]:
    return None


def status(folder: Path) -> Dict[str, Any]:
    return {"live": False}


def adopt(home_folder: Path, url: str, replace: bool = False) -> Path:
    raise DataError("two servers are not supported by the HR app")
