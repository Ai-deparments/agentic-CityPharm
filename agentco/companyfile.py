"""A company's settings in two files: what the teams build, and what belongs to the company alone.

Neither goes into git (the client folder's .gitignore and commit hook refuse both, since 2026-10-30): `company.yaml`
is the teams' draft until the install, then lives on the company's server. `company.private.yaml`, beside it, holds
its people, Telegram groups, roles and branches, everything the web pages edit
(docs/clients-and-privacy.md). Everything reads and writes them through this module, so for the rest of the platform
they are still one company.yaml: a section in the private file wins, and one still in company.yaml (a company from
before the split) is read until the next write moves it.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import yaml

PRIVATE = ("people", "groups", "roles", "branches")
PRIVATE_NAME = "company.private.yaml"
PRIVATE_HEADER = [
    "# This company's own data: its people, Telegram groups, roles and branches, as the web pages edit them.",
    "# It never goes into git (the client folder's .gitignore and commit hook refuse it); the nightly backup keeps it.",
]

PathLike = Union[str, Path]


def private_path(company_yaml: PathLike) -> Path:
    return Path(company_yaml).with_name(PRIVATE_NAME)


def _parse(text: str) -> Tuple[List[str], Dict[str, Any]]:
    header = []
    for line in text.splitlines():
        if line.startswith("#") or not line.strip():
            header.append(line)
        else:
            break
    data = yaml.safe_load(text) or {}
    return header, data if isinstance(data, dict) else {}


def merged(company_yaml: PathLike, data: Dict[str, Any]) -> Dict[str, Any]:
    """company.yaml's data with the private file's sections over it."""
    priv = private_path(company_yaml)
    if not priv.exists():
        return data
    _, extra = _parse(priv.read_text(encoding="utf-8"))
    out = dict(data)
    out.update({k: extra[k] for k in PRIVATE if k in extra})
    return out


def read(company_yaml: PathLike) -> Tuple[List[str], Dict[str, Any]]:
    """company.yaml's comment header, and the whole company (both files)."""
    header, data = _parse(Path(company_yaml).read_text(encoding="utf-8"))
    return header, merged(company_yaml, data)


def load(company_yaml: PathLike) -> Dict[str, Any]:
    return read(company_yaml)[1]


def mtime(company_yaml: PathLike) -> Optional[Tuple[float, float]]:
    """Changes when either file does (the runtime reads people and groups again then); None without company.yaml."""
    try:
        own = Path(company_yaml).stat().st_mtime
    except OSError:
        return None
    try:
        priv = private_path(company_yaml).stat().st_mtime
    except OSError:
        priv = 0.0
    return own, priv


def write(company_yaml: PathLike, header: List[str], data: Dict[str, Any]) -> None:
    """The private sections into the private file, the rest into company.yaml, each whole or not at all. The private
    file first, so a reader in between sees each section once moved. A folder with nothing private (a team's copy)
    never gets an empty private file."""
    path = Path(company_yaml)
    private = {k: data[k] for k in PRIVATE if k in data}
    priv = private_path(path)
    if priv.exists() or any(private.values()):
        _replace(priv, PRIVATE_HEADER, private, private_file=True)
    _replace(path, header, {k: v for k, v in data.items() if k not in PRIVATE})
    from .companydata import saved
    saved(path.parent)                    # two servers: into the company's database now (agentco/companydata.py)


def _replace(path: Path, header: List[str], data: Dict[str, Any], private_file: bool = False) -> None:
    head = "\n".join(header).rstrip("\n")
    body = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120) if data else ""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if private_file else 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write((head + "\n\n" if head else "") + body)
    os.replace(tmp, path)
