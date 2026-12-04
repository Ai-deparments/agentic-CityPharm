"""Check that a template zip (from `make template`) holds nothing that belongs to a company.

    python scripts/check_template.py ../agent-company-v0.2.0.zip

Each client gets its own server with a clean copy of the platform. This fails (exit 1) when the zip contains a
company's folder, a .env, a database, local state (.agentco, .venv), or anything that looks like a real Claude key or
Telegram bot token.
"""

from __future__ import annotations

import re
import sys
import zipfile
from typing import List

ALLOWED_CLIENTS = ("_template", "examples")
BAD_PARTS = {".agentco", ".venv", "venv", "__pycache__", ".pytest_cache", "data", "logs", "run"}
BAD_NAMES = re.compile(r"(^|/)(\.env|.*\.db|.*\.sqlite3?|.*\.pid|.*\.dump|backups/.*|license\.json|company\.private\.yaml)$")
SECRETS = [(re.compile(rb"sk-ant-[A-Za-z0-9_-]{24,}"), "a Claude API key"),
           (re.compile(rb"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"), "a Telegram bot token"),
           (re.compile(rb"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----"), "a private key (a license signing key?)")]


def problems(path: str) -> List[str]:
    out = []
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            parts = name.rstrip("/").split("/")[1:]              # without the agent-company/ prefix
            if not parts:
                continue
            if parts[0] == "clients" and len(parts) > 1 and parts[1] not in ALLOWED_CLIENTS:
                out.append(f"{name}: a company folder (only clients/_template and clients/examples belong in the template)")
            elif BAD_PARTS & set(parts[:-1] if not name.endswith("/") else parts) and not name.startswith("agent-company/marketplace/"):
                out.append(f"{name}: local state or runtime data")
            elif BAD_NAMES.search(name):
                out.append(f"{name}: a secrets file or a database")
            elif not name.endswith("/"):
                data = z.read(name)
                for pattern, what in SECRETS:
                    if pattern.search(data):
                        out.append(f"{name}: contains what looks like {what}")
    return out


def main(argv: List[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    found = problems(argv[0])
    if found:
        print(f"✗ {argv[0]} is not a clean template:")
        for p in found:
            print("  - " + p)
        return 1
    print(f"✓ {argv[0]}: clean (no company folders, secrets, databases or local state)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
