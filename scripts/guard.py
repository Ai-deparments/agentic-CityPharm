"""Guards that keep the platform's own files the platform team's, and catch the usual mistakes (docs/mistakes.md).

  python3 scripts/guard.py claude    Claude Code hook (PreToolUse, .claude/settings.json): refuses an edit of a platform file
  python3 scripts/guard.py commit    git pre-commit hook (scripts/hooks/pre-commit): refuses a commit that changes one
  python3 scripts/guard.py pr        `make pr-check`: what this branch changes, checked before a pull request

Only the platform team's own machines set AGENTCO_PLATFORM=1. Standard library only except `pr` (run by the
platform's Python: yaml, agentco), so the hooks work with any python3.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent

# Changed only by the platform team (docs/teams.md → Who changes what).
PLATFORM_ONLY = ("agentco/", "frontend/", ".github/", ".claude/", "scripts/", "bin/", "install.sh", "Makefile",
                 "pyproject.toml", "manage.py", "CLAUDE.md")

REFUSAL = ("{path} belongs to the platform team: nobody else changes it (docs/mistakes.md). Do not change it and do "
           "not work around this. Find the layer this work belongs to (docs/recipes.md). If the client's need really "
           "requires the core, stop and write the text of an issue for the platform team: what the client needs, and "
           "why a package, a connector or the marketplace cannot do it.")

# Values that are a secret whatever the context. A test's placeholder ("sk-ant-test") is too short to match.
SECRETS = (
    ("an Anthropic key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("a Telegram bot token", re.compile(r"\b\d{8,10}:[A-Za-z0-9_\-]{35}\b")),
    ("a GitHub token", re.compile(r"\b(ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{40,})")),
    ("an AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("a private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)
MAYBE_SECRET = re.compile(r"(?i)\b(api[_-]?key|secret|password|token)\b\s*[:=]\s*['\"][^'\"\s]{16,}['\"]")


def platform_team() -> bool:
    return os.environ.get("AGENTCO_PLATFORM") == "1"


def is_platform_file(path: str) -> bool:
    p = path.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return any(p == x.rstrip("/") or (x.endswith("/") and p.startswith(x)) for x in PLATFORM_ONLY)


def claude_refusal(event: dict, root: Path = ROOT) -> Optional[str]:
    """Why this Claude Code tool call may not run, or None."""
    inp = event.get("tool_input") or {}
    path = inp.get("file_path") or inp.get("notebook_path")
    if not path or platform_team():
        return None
    try:
        rel = Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None                       # outside this repository (a client's folder): its own guard decides
    return REFUSAL.format(path=rel) if is_platform_file(rel) else None


def commit_refusal(paths: Iterable[str]) -> Optional[str]:
    if platform_team():
        return None
    ours = sorted(p for p in paths if is_platform_file(p))
    if not ours:
        return None
    return ("This commit changes the platform team's files:\n  " + "\n  ".join(ours) + "\n"
            "Take them out (git restore --staged <file>; git restore <file>), and see docs/recipes.md for where the "
            "work belongs. A change the core really needs is an issue for the platform team.")


def secrets_in(added_lines: Iterable[Tuple[str, str]]) -> Tuple[List[str], List[str]]:
    """(certain, possible) secrets among (file, added line) pairs."""
    certain, possible = [], []
    for file, line in added_lines:
        for what, pattern in SECRETS:
            if pattern.search(line):
                certain.append(f"{file}: {what}")
        if MAYBE_SECRET.search(line) and not file.startswith("tests/"):
            possible.append(f"{file}: {line.strip()[:80]}")
    return certain, possible


def missing_uz(data, where: str = "") -> List[str]:
    """Every {en: …} text without its uz twin, as a path into the YAML."""
    out = []
    if isinstance(data, dict):
        if "en" in data and "uz" not in data:
            out.append(where or "/")
        for k, v in data.items():
            out += missing_uz(v, f"{where}/{k}")
    elif isinstance(data, list):
        for i, v in enumerate(data):
            out += missing_uz(v, f"{where}[{i}]")
    return out


# ------------------------------------------------------------------ git

def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def _base() -> str:
    for ref in ("upstream/main", "origin/main", "main"):
        try:
            return _git("merge-base", "HEAD", ref).strip()
        except subprocess.CalledProcessError:
            continue
    raise SystemExit("No main branch to compare with: git fetch, then run it again.")


def _added_lines(base: str) -> List[Tuple[str, str]]:
    out, file = [], ""
    for line in _git("diff", "--no-renames", "-U0", f"{base}...HEAD").splitlines():
        if line.startswith("+++ "):
            file = line[6:] if line.startswith("+++ b/") else ""
        elif line.startswith("+") and file:
            out.append((file, line[1:]))
    return out


# ------------------------------------------------------------------ the three commands

def run_claude() -> int:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    why = claude_refusal(event)
    if why:
        print(why, file=sys.stderr)
        return 2                          # Claude Code: block the call, show the reason to the model
    return 0


def run_commit() -> int:
    why = commit_refusal(_git("diff", "--cached", "--name-only", "--no-renames").split())
    if why:
        print(why, file=sys.stderr)
        return 1
    return 0


def run_pr() -> int:
    base = _base()
    changed = _git("diff", "--name-only", "--no-renames", f"{base}...HEAD").split()
    fails, warns = [], []
    if _git("status", "--porcelain").strip():
        warns.append("There are uncommitted changes: commit them, or they are not in the pull request.")
    if not changed:
        print("Nothing changed on this branch compared with main.")
        return 0

    ours = [p for p in changed if is_platform_file(p)]
    if ours and not platform_team():
        fails.append("Changes the platform team's files (docs/mistakes.md): " + ", ".join(ours))
    for p in changed:
        name = Path(p).name
        if name == ".env" or name.startswith(".env."):
            fails.append(f"{p}: a .env file never goes into git (keys live only on the server).")
        parts = p.split("/")
        if parts[0] == "clients" and len(parts) > 1 and parts[1] not in ("_template", "examples"):
            fails.append(f"{p}: a real company never lives in this repository: it has its own client-<id> repository.")

    certain, possible = secrets_in(_added_lines(base))
    fails += [f"A secret in the change: {s}" for s in certain]
    warns += [f"Looks like a secret, check it: {s}" for s in possible]

    import yaml                           # the platform's Python (make pr-check)
    for p in changed:
        if p.startswith("marketplace/") and p.endswith((".yaml", ".yml")) and (ROOT / p).exists():
            try:
                gaps = missing_uz(yaml.safe_load((ROOT / p).read_text(encoding="utf-8")))
            except yaml.YAMLError as e:
                fails.append(f"{p}: not valid YAML ({e.__class__.__name__})")
                continue
            warns += [f"{p}{g}: English text without its Uzbek (uz)" for g in gaps]

    if any(p.startswith("marketplace/") for p in changed):
        with tempfile.TemporaryDirectory() as tmp:
            fresh = Path(tmp) / "catalog-data.js"
            subprocess.run([sys.executable, "-m", "agentco", "export-web", str(fresh)], cwd=ROOT, check=True,
                           capture_output=True)
            prov = subprocess.run([sys.executable, "-m", "agentco", "provenance"], cwd=ROOT, check=True,
                                  capture_output=True, text=True).stdout
            stale = fresh.read_bytes() != (ROOT / "web/js/catalog-data.js").read_bytes() or \
                prov != (ROOT / "docs/provenance.md").read_text(encoding="utf-8")
        if stale:
            fails.append("The catalog is out of date: run `make web-catalog docs` and commit what it changes.")
        code = [p for p in changed if p.startswith("marketplace/") and not p.endswith(".md")]
        if code and not any(p.endswith(".md") for p in changed):
            warns.append("Marketplace changed but no page did: does the doc for it say what it does now? "
                         "(docs/README.md says which page)")

    for w in warns:
        print("!  " + w)
    for f in fails:
        print("✗  " + f)
    if fails:
        print(f"\n{len(fails)} problem(s): fix them before the pull request (docs/mistakes.md says how).")
        return 1
    print(f"✓  {len(changed)} changed file(s) checked" + (f", {len(warns)} warning(s) to read" if warns else "") + ".")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    run = {"claude": run_claude, "commit": run_commit, "pr": run_pr}.get(cmd)
    if not run:
        raise SystemExit(__doc__)
    sys.exit(run())
