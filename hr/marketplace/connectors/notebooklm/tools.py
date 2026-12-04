"""Voice messages to text through Google NotebookLM, OpenRouter (Gemini) when it fails (the owner's words, 2026-11-19:
«NotebookLM тоже добавь, чтобы он мог читать голосовые… и вообще любое голосовое»).

NOTEBOOKLM_MODE=mock   a fixed demo sentence (tests and demos; marked "demo": true).
NOTEBOOKLM_MODE=real   the `notebooklm` command (pip notebooklm-py) signed in on this server: the audio goes into one
                       notebook kept for this as a source, NotebookLM's own transcript of it is read (`source
                       fulltext`), and the source is deleted at once, whatever happened. Within DEADLINE seconds, else
                       the fallback: the openrouter connector in real mode (OPENROUTER_API_KEY), unless
                       NOTEBOOKLM_FALLBACK=off. The text is never logged; an error names the step, never the words.

The contract is the speech capability's: transcribe(path, language, terms) → {text, language, seconds, cost_usd}.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

MODE = os.environ.get("NOTEBOOKLM_MODE", "mock")
DEADLINE = 90.0                       # seconds for NotebookLM, then OpenRouter
TITLE = "hrapp speech"
TAKES = {".mp3", ".wav", ".m4a", ".aac"}          # audio NotebookLM takes as it is; anything else becomes mp3 first
DEMO = {"uz": "Assalomu alaykum, men bu ishga qiziqaman, tajribam bor.",
        "ru": "Здравствуйте, мне интересна эта работа, опыт есть.",
        "en": "Hello, I am interested in this job and I have experience."}
_notebook: Dict[str, str] = {}


class Failed(RuntimeError):
    pass


def _bin() -> str:
    exe = os.environ.get("NOTEBOOKLM_BIN") or shutil.which("notebooklm")
    if not exe:
        home = Path.home() / ".local" / "bin" / "notebooklm"     # a service's PATH often lacks ~/.local/bin
        exe = str(home) if home.exists() else ""
    if not exe:
        raise Failed("the notebooklm command is not installed on this server")
    return exe


def _run(args: List[str], until: float) -> Dict[str, Any]:
    """One notebooklm command with --json, within what is left of the deadline."""
    left = until - time.monotonic()
    if left <= 1:
        raise Failed("NotebookLM took longer than %d s" % DEADLINE)
    done = None
    for attempt in range(3):                                # the CLI fails now and then (a token being refreshed): try again
        left = until - time.monotonic()
        if left <= 1:
            break
        try:
            done = subprocess.run([_bin(), *args, "--json"], capture_output=True, text=True, timeout=left,
                                  stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired as exc:
            raise Failed("NotebookLM took longer than %d s" % DEADLINE) from exc
        if done.returncode == 0:
            break
        time.sleep(1 + attempt)
    if done is None:
        raise Failed("NotebookLM took longer than %d s" % DEADLINE)
    if done.returncode != 0:
        raise Failed(f"notebooklm {args[0]} {args[1] if len(args) > 1 else ''}: exit {done.returncode}")
    try:
        out = json.loads(done.stdout or "{}")
    except ValueError as exc:
        raise Failed(f"notebooklm {args[0]}: not JSON") from exc
    return out if isinstance(out, dict) else {"items": out}


def _notebook_id(until: float) -> str:
    named = os.environ.get("NOTEBOOKLM_STT_NOTEBOOK")
    if named:
        return named
    if "id" in _notebook:
        return _notebook["id"]
    listed = _run(["list"], until)
    for nb in listed.get("notebooks") or listed.get("items") or []:
        if isinstance(nb, dict) and nb.get("title") == TITLE and nb.get("id"):
            _notebook["id"] = str(nb["id"])
            return _notebook["id"]
    made = _run(["create", TITLE], until)
    nid = str(((made.get("notebook") or {}).get("id")) or "")
    if not nid:
        raise Failed("notebooklm create: no notebook id")
    _notebook["id"] = nid
    return nid


def _as_mp3(path: str, folder: str) -> str:
    if Path(path).suffix.lower() in TAKES:
        return path
    from hrapp import audio
    out = os.path.join(folder, "voice.mp3")
    with open(path, "rb") as f:
        data = audio.to_mp3(f.read())
    with open(out, "wb") as f:
        f.write(data)
    os.chmod(out, 0o600)
    return out


def _notebooklm(path: str) -> Dict[str, Any]:
    until = time.monotonic() + DEADLINE
    folder = tempfile.mkdtemp(prefix="nlm-")           # private (0700): the converted audio, deleted below
    source, nid = "", ""
    try:
        upload = _as_mp3(path, folder)
        nid = _notebook_id(until)
        added = _run(["source", "add", os.path.realpath(upload), "--notebook", nid], until)   # macOS /var is a symlink: notebooklm refuses links
        source = str(((added.get("source") or {}).get("id")) or "")
        if not source:
            raise Failed("notebooklm source add: no source id")
        left = int(max(1, until - time.monotonic() - 2))
        _run(["source", "wait", source, "-n", nid, "--timeout", str(left)], until)
        full = _run(["source", "fulltext", source, "-n", nid], until)
        text = " ".join(str(full.get("content") or "").split())
        if not text:
            raise Failed("NotebookLM heard no words")
        return {"text": text, "language": None, "seconds": None, "cost_usd": 0.0}
    finally:
        if source and nid:
            try:                                           # the audio never stays in NotebookLM
                subprocess.run([_bin(), "source", "delete", source, "--notebook", nid, "--json"],
                               capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
            except Exception:  # noqa: BLE001 — best effort; the next call does not depend on it
                pass
        shutil.rmtree(folder, ignore_errors=True)


def _fallback(path: str, language: Optional[str], terms: Optional[List[str]]) -> Optional[Dict[str, Any]]:
    if os.environ.get("NOTEBOOKLM_FALLBACK", "openrouter").lower() in ("off", "0", "no", "false", ""):
        return None
    from hrapp.runtime.connectors import load_python_tools
    tools = load_python_tools("openrouter", "tools.py", "real",
                              base=Path(__file__).resolve().parents[2])
    return tools["transcribe"](path=path, language=language, terms=terms)


def transcribe(path: str, language: Optional[str] = None, terms: Optional[List[str]] = None) -> Dict[str, Any]:
    if not os.path.isfile(path):
        return {"error": f"no audio file at {path}"}
    if MODE == "mock":
        return {"text": DEMO.get(language or "uz", DEMO["uz"]), "language": language or "uz", "seconds": None,
                "cost_usd": 0.0, "demo": True}
    try:
        return _notebooklm(path)
    except Exception as exc:  # noqa: BLE001 — NotebookLM failed or was slow: OpenRouter hears it
        why = f"{type(exc).__name__}: {str(exc)[:160]}"
    out = _fallback(path, language, terms)
    if out is None:
        return {"error": f"NotebookLM: {why}"}
    if isinstance(out, dict) and not out.get("error"):
        out = {**out, "fallback": "openrouter"}
    elif isinstance(out, dict):
        out = {**out, "error": f"NotebookLM: {why}; OpenRouter: {out['error']}"}
    return out


TOOLS = {"transcribe": transcribe}
