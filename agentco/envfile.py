"""A company's secrets file (`client-<id>/.env`): API keys and tokens. Readable only by its owner (mode 600),
never committed (the client repo's .gitignore excludes it), never printed."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import Dict, Optional

LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")
HEADER = "# Secrets for this company only: API keys and tokens. Never commit, send or paste this file anywhere."


def read_env(path) -> Dict[str, str]:
    out: Dict[str, str] = {}
    p = Path(path)
    if not p.exists():
        return out
    for raw in p.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        m = LINE.match(raw)
        if not m:
            continue
        value = m.group(2).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].strip()
        out[m.group(1)] = value
    return out


def write_env(path, values: Dict[str, Optional[str]], notes: Optional[Dict[str, str]] = None) -> Path:
    """Merge `values` into the file (other keys are kept; None removes a key). Written atomically with mode 600."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    current = read_env(p)
    for key, value in values.items():
        if value is None:
            current.pop(key, None)
        else:
            current[key] = value
    lines = [HEADER, ""]
    for key, value in current.items():
        if notes and key in notes:
            lines.append(f"# {notes[key]}")
        lines.append(f"{key}={_quote(value)}")
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".env.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    from .companydata import saved
    saved(p.parent)                       # two servers: the company's keys into its database now (agentco/companydata.py)
    return p


def _quote(value: str) -> str:
    if not re.search(r"[\s#'\"]", value):
        return value
    return "'" + value + "'" if '"' in value else '"' + value + '"'


def django_secret_key(company_dir) -> str:
    """The company's DJANGO_SECRET_KEY: made the first time it is needed — the setup makes it with the company's
    database — so a restart of the web pages keeps everyone signed in (a new key signs everyone out). Never printed."""
    import secrets
    env = Path(company_dir) / ".env"
    key = read_env(env).get("DJANGO_SECRET_KEY") or ""
    if not key:
        key = secrets.token_urlsafe(50)
        write_env(env, {"DJANGO_SECRET_KEY": key})
    return key
