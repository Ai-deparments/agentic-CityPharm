"""Google Meet (meet.googleapis.com, REST API v2): online meeting rooms with automatic transcription, and the
transcript of a meeting once it has ended. Only the official API: no browser, no bot in the call.

GOOGLE_MEET_MODE=mock   demo: a made-up room link (https://meet.example.org/…) and a short demo transcript; every
                        answer says "demo": true.
GOOGLE_MEET_MODE=real   OAuth 2.0 of the company account that organises the meetings: GOOGLE_MEET_CLIENT_ID,
                        GOOGLE_MEET_CLIENT_SECRET and GOOGLE_MEET_REFRESH_TOKEN (scopes meetings.space.created and
                        meetings.space.settings). GOOGLE_MEET_ACCESS (OPEN / TRUSTED / RESTRICTED) is who joins without
                        knocking; default TRUSTED.

create_meeting: POST /v2/spaces with config.artifactConfig.transcriptionConfig.autoTranscriptionGeneration = ON (the
transcript starts by itself when the meeting starts; the Workspace edition must allow Meet transcripts). A Meet room
has no time of its own: the day and hour are the company's, said in the invitation.
meeting_transcript: GET /v2/conferenceRecords?filter=space.name="spaces/…" → the latest record; its transcripts
(state ENDED or FILE_GENERATED) → their entries (paged) with each participant's display name.

Times are the company's (COMPANY_TIMEZONE). The token never appears in an answer or an error.
Not yet run against a real account: `hrapp check google-meet --real`.
"""

from __future__ import annotations

import os
import random
import re
import string
import time as _time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

MODE = os.environ.get("GOOGLE_MEET_MODE", "mock")
API = "https://meet.googleapis.com/v2"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPES = ("https://www.googleapis.com/auth/meetings.space.created",
          "https://www.googleapis.com/auth/meetings.space.settings")
ACCESS = ("OPEN", "TRUSTED", "RESTRICTED")
SOONEST_MIN = 5
LATEST_DAYS = 120
NO_TRANSCRIPT_AFTER = timedelta(hours=2)     # a meeting that ended this long ago without a transcript has none
WHEN = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")

WORDS = {
    "create": {"en": "Make a Google Meet room for {when} ({tz}), {minutes} min{tr}: «{title}». The link goes to the people "
                     "invited.",
               "uz": "Google Meet xonasini ochish: {when} ({tz}), {minutes} daqiqa{tr}: «{title}». Havola taklif "
                     "qilinganlarga boradi.",
               "ru": "Создать комнату Google Meet на {when} ({tz}), {minutes} мин{tr}: «{title}». Ссылка уйдёт "
                     "приглашённым."},
    "tr": {"en": ", automatic transcription on", "uz": ", avtomatik transkripsiya bilan", "ru": ", с автоматической "
                                                                                              "расшифровкой"},
    "demo": {"en": " Demo: the link is not real.", "uz": " Demo: havola haqiqiy emas.", "ru": " Демо: ссылка ненастоящая."},
}


def _lang() -> str:
    try:
        from hrapp.runtime import acting
        lang = (acting.current() or {}).get("lang")      # the approver's language when there is one
    except Exception:  # noqa: BLE001
        lang = None
    return lang if lang in ("en", "uz", "ru") else "uz"


def _tz() -> str:
    return os.environ.get("COMPANY_TIMEZONE") or "Asia/Tashkent"


def _zone():
    from zoneinfo import ZoneInfo
    try:
        return ZoneInfo(_tz())
    except Exception:  # noqa: BLE001
        return ZoneInfo("Asia/Tashkent")


def _now() -> datetime:
    return datetime.now(_zone())


def _local(stamp: Optional[str]) -> Optional[str]:
    """An RFC 3339 time from Google as the company's «YYYY-MM-DD HH:MM»."""
    if not stamp:
        return None
    try:
        t = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t.astimezone(_zone()).strftime("%Y-%m-%d %H:%M")


def _check(start: str, minutes: Any, title: str) -> Dict[str, Any]:
    if not WHEN.match(str(start or "")):
        return {"error": "start must be YYYY-MM-DD HH:MM in the company's time"}
    try:
        when = datetime.strptime(start, "%Y-%m-%d %H:%M").replace(tzinfo=_zone())
    except ValueError:
        return {"error": "start is not a real day and time"}
    now = _now()
    if when < now + timedelta(minutes=SOONEST_MIN):
        return {"error": f"start must be at least {SOONEST_MIN} minutes ahead"}
    if when > now + timedelta(days=LATEST_DAYS):
        return {"error": f"start must be within {LATEST_DAYS} days"}
    try:
        mins = int(minutes if minutes not in (None, "") else 45)
    except (TypeError, ValueError):
        return {"error": "minutes must be a whole number"}
    if not 15 <= mins <= 180:
        return {"error": "minutes must be 15–180"}
    if re.search(r"\+?\d[\d\s()-]{8,}\d", str(title or "")):
        return {"error": "the title must not carry a phone number"}
    return {"when": when, "minutes": mins}


def _preview(start: str, minutes: int, title: str, transcription: bool, demo: bool) -> str:
    lang = _lang()
    text = WORDS["create"][lang].format(when=start, tz=_tz(), minutes=minutes, title=(title or "")[:80],
                                        tr=WORDS["tr"][lang] if transcription else "")
    return text + (WORDS["demo"][lang] if demo else "")


# ------------------------------------------------------------------ demo

def _code() -> str:
    letters = string.ascii_lowercase
    part = lambda n: "".join(random.choice(letters) for _ in range(n))   # noqa: E731
    return f"{part(3)}-{part(4)}-{part(3)}"


def _demo_create(start: str, transcription: bool) -> Dict[str, Any]:
    code = "demo-" + _code()
    return {"ok": True, "space": f"spaces/{code}", "link": f"https://meet.example.org/{code}", "code": code,
            "start": start, "transcription": bool(transcription), "demo": True}


DEMO_ENTRIES = [
    {"speaker": "Interviewer", "text": "Assalomu alaykum! Oldin qayerda ishlagansiz?", "start": "11:01"},
    {"speaker": "Candidate", "text": "Ikki yil doʻkonda sotuvchi boʻldim, kassada ham turganman.", "start": "11:02"},
    {"speaker": "Interviewer", "text": "Mijoz qimmat desa nima qilasiz?", "start": "11:04"},
    {"speaker": "Candidate", "text": "Tinglayman, arzonroq variantni koʻrsataman, chegirma boʻlsa aytaman.",
     "start": "11:05"},
]


# ------------------------------------------------------------------ real

_token: Dict[str, Any] = {}


class MeetError(Exception):
    pass


def _http():
    import httpx
    return httpx.Client(timeout=20)


def _access_token() -> str:
    if _token.get("value") and _token.get("until", 0) > _time.time() + 60:
        return _token["value"]
    need = ("GOOGLE_MEET_CLIENT_ID", "GOOGLE_MEET_CLIENT_SECRET", "GOOGLE_MEET_REFRESH_TOKEN")
    missing = [n for n in need if not os.environ.get(n)]
    if missing:
        raise MeetError("not connected: " + ", ".join(missing) + " missing")
    with _http() as http:
        r = http.post(TOKEN_URL, data={"client_id": os.environ["GOOGLE_MEET_CLIENT_ID"],
                                       "client_secret": os.environ["GOOGLE_MEET_CLIENT_SECRET"],
                                       "refresh_token": os.environ["GOOGLE_MEET_REFRESH_TOKEN"],
                                       "grant_type": "refresh_token"})
    if r.status_code != 200:
        kind = (r.json() if r.headers.get("content-type", "").startswith("application/json") else {}).get("error")
        raise MeetError(f"Google sign-in refused ({r.status_code}{', ' + str(kind) if kind else ''})")
    body = r.json()
    _token.update(value=body.get("access_token") or "", until=_time.time() + int(body.get("expires_in") or 3000))
    return _token["value"]


def _call(method: str, path: str, **kw: Any) -> Dict[str, Any]:
    headers = {"Authorization": f"Bearer {_access_token()}"}
    with _http() as http:
        r = http.request(method, f"{API}/{path.lstrip('/')}", headers=headers, **kw)
    if r.status_code >= 400:
        try:
            msg = str(((r.json() or {}).get("error") or {}).get("status") or "")
        except Exception:  # noqa: BLE001
            msg = ""
        raise MeetError(f"Google Meet answered {r.status_code}{' ' + msg if msg else ''}")
    return r.json() if r.content else {}


def _real_create(start: str, transcription: bool) -> Dict[str, Any]:
    access = (os.environ.get("GOOGLE_MEET_ACCESS") or "TRUSTED").upper()
    config: Dict[str, Any] = {"accessType": access if access in ACCESS else "TRUSTED"}
    if transcription:
        config["artifactConfig"] = {"transcriptionConfig": {"autoTranscriptionGeneration": "ON"}}
    space = _call("POST", "spaces", json={"config": config})
    on = (((space.get("config") or {}).get("artifactConfig") or {}).get("transcriptionConfig") or {}) \
        .get("autoTranscriptionGeneration") == "ON"
    return {"ok": True, "space": space.get("name") or "", "link": space.get("meetingUri") or "",
            "code": space.get("meetingCode"), "start": start, "transcription": bool(on), "demo": False}


def _pages(path: str, key: str, params: Optional[Dict[str, Any]] = None, limit: int = 20) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    token = None
    for _ in range(limit):
        q = dict(params or {})
        if token:
            q["pageToken"] = token
        body = _call("GET", path, params=q)
        out += body.get(key) or []
        token = body.get("nextPageToken")
        if not token:
            break
    return out


def _real_transcript(space: str) -> Dict[str, Any]:
    name = space if space.startswith("spaces/") else f"spaces/{space}"
    records = _pages("conferenceRecords", "conferenceRecords", {"filter": f'space.name="{name}"'}, limit=3)
    base = {"space": name, "status": "waiting", "started": None, "ended": None, "entries": [], "demo": False}
    if not records:
        return base
    rec = max(records, key=lambda r: r.get("startTime") or "")
    base.update(started=_local(rec.get("startTime")), ended=_local(rec.get("endTime")))
    if not rec.get("endTime"):
        return base                                     # still going on
    transcripts = [t for t in _pages(f"{rec['name']}/transcripts", "transcripts", limit=3)
                   if t.get("state") in ("ENDED", "FILE_GENERATED")]
    if not transcripts:
        ended = datetime.fromisoformat(rec["endTime"].replace("Z", "+00:00"))
        if datetime.now(timezone.utc) - ended > NO_TRANSCRIPT_AFTER:
            base["status"] = "none"
        return base
    people = {p.get("name"): ((p.get("signedinUser") or p.get("anonymousUser") or p.get("phoneUser") or {})
                              .get("displayName") or "") for p in _pages(f"{rec['name']}/participants", "participants")}
    entries = []
    for tr in sorted(transcripts, key=lambda t: t.get("startTime") or ""):
        for e in _pages(f"{tr['name']}/entries", "transcriptEntries", {"pageSize": 100}):
            text = str(e.get("text") or "").strip()
            if text:
                at = _local(e.get("startTime"))
                entries.append({"speaker": people.get(e.get("participant")) or "Participant", "text": text[:2000],
                                "start": at[-5:] if at else None})
    base.update(status="ready", entries=entries)
    return base


# ------------------------------------------------------------------ the contract's tools

def create_meeting(start: str, title: str = "", minutes: Any = 45, transcription: bool = True,
                   dry_run: bool = False) -> Dict[str, Any]:
    """A meeting room for a day and hour with automatic transcription on; dry_run only checks it and says what it is."""
    checked = _check(start, minutes, title)
    if "error" in checked:
        return checked
    demo = MODE != "real"
    if dry_run:
        return {"preview": _preview(start, checked["minutes"], title, bool(transcription), demo),
                "pinned": {"start": start, "minutes": checked["minutes"]}}
    if demo:
        return _demo_create(start, bool(transcription))
    try:
        return _real_create(start, bool(transcription))
    except MeetError as exc:
        return {"error": str(exc)}
    except Exception as exc:  # noqa: BLE001 — the network: named, never a traceback, never the token
        return {"error": f"Google Meet could not be reached ({type(exc).__name__})"}


def meeting_transcript(space: str) -> Dict[str, Any]:
    """The transcript of the room's last meeting: waiting / ready (who said what) / none."""
    if not str(space or "").strip():
        return {"error": "space is required"}
    if MODE != "real":
        return {"space": space, "status": "ready", "started": None, "ended": None, "entries": list(DEMO_ENTRIES),
                "demo": True}
    try:
        return _real_transcript(str(space).strip())
    except MeetError as exc:
        return {"error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        return {"error": f"Google Meet could not be reached ({type(exc).__name__})"}


TOOLS = {"create_meeting": create_meeting, "meeting_transcript": meeting_transcript}
