"""Online interviews through the `meetings` capability (marketplace/capabilities/meetings.yaml; Google Meet's connector
answers it, others later): the HR package asks for a room and for its transcript, never for a vendor.

The hr-desk package hands its engine's tools here (`use`), lazily: `tools()` returns {create_meeting,
meeting_transcript} of whatever system the company connected — in demo mode a made-up link marked demo. Without the
capability at all (the company named no system for it) the built-in demo below answers, so HR is never stuck: the link
is marked demo (`meet_demo`) and HR and the person who conducts it are told so honestly (taklif.py)."""

from __future__ import annotations

import random
import string
from datetime import date, datetime, time
from typing import Any, Callable, Dict, Optional

_getter: Optional[Callable[[], Optional[Dict[str, Callable[..., Dict[str, Any]]]]]] = None


def use(getter: Optional[Callable[[], Optional[Dict[str, Callable[..., Dict[str, Any]]]]]]) -> None:
    """The package's way to the company's `meetings` tools (None: the built-in demo)."""
    global _getter
    _getter = getter


def _demo_create(start: str, title: str = "", minutes: Any = 45, transcription: bool = True,
                 dry_run: bool = False) -> Dict[str, Any]:
    if dry_run:
        return {"preview": f"Demo meeting room for {start}", "pinned": {"start": start}}
    code = "demo-" + "-".join("".join(random.choice(string.ascii_lowercase) for _ in range(n)) for n in (3, 4, 3))
    return {"ok": True, "space": f"spaces/{code}", "link": f"https://meet.example.org/{code}", "code": code,
            "start": start, "transcription": bool(transcription), "demo": True}


def _demo_transcript(space: str) -> Dict[str, Any]:
    return {"space": space, "status": "none", "entries": [], "demo": True}


BUILT_IN = {"create_meeting": _demo_create, "meeting_transcript": _demo_transcript}


def tools() -> Dict[str, Callable[..., Dict[str, Any]]]:
    got = None
    if _getter is not None:
        try:
            got = _getter()
        except Exception:  # noqa: BLE001 — no capability, a connector that failed to load: the built-in demo
            got = None
    if got and any(callable(got.get(k)) for k in BUILT_IN):
        return {**BUILT_IN, **{k: v for k, v in got.items() if k in BUILT_IN}}
    return dict(BUILT_IN)


def start_of(day: date, at: time) -> str:
    return datetime.combine(day, at).strftime("%Y-%m-%d %H:%M")


def preview(day: date, at: time, title: str) -> Dict[str, Any]:
    try:
        return tools()["create_meeting"](start=start_of(day, at), title=title, minutes=45, transcription=True,
                                         dry_run=True)
    except Exception as exc:  # noqa: BLE001
        return {"error": f"meetings: {type(exc).__name__}"}


def create(day: date, at: time, title: str) -> Dict[str, Any]:
    """A room for that day and hour with transcription on: {ok, space, link, demo} or {error}."""
    try:
        out = tools()["create_meeting"](start=start_of(day, at), title=title, minutes=45, transcription=True)
    except Exception as exc:  # noqa: BLE001
        return {"error": f"meetings: {type(exc).__name__}"}
    if not isinstance(out, dict) or out.get("error") or not out.get("link"):
        return {"error": str((out or {}).get("error") or "no link") if isinstance(out, dict) else "no answer"}
    return out


def transcript(space: str) -> Dict[str, Any]:
    try:
        out = tools()["meeting_transcript"](space=space)
    except Exception as exc:  # noqa: BLE001
        return {"error": f"meetings: {type(exc).__name__}"}
    return out if isinstance(out, dict) else {"error": "no answer"}
