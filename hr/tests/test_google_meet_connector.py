"""Google Meet's connector (marketplace/connectors/google-meet) in real mode against a fake of Google's official REST
API v2: the room is made with automatic transcription ON (spaces.create, config.artifactConfig.transcriptionConfig),
the transcript is read through conferenceRecords → transcripts → entries with each speaker's name, the token never
shows in an answer, and the demo answers its contract. No network."""

from __future__ import annotations

import importlib.util
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 11, 27, 10, 0, tzinfo=ZoneInfo("Asia/Tashkent"))


def load(monkeypatch, mode: str):
    monkeypatch.setenv("GOOGLE_MEET_MODE", mode)
    spec = importlib.util.spec_from_file_location("gmeet_test", ROOT / "marketplace/connectors/google-meet/tools.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "_now", lambda: NOW)
    return mod


class Answer:
    def __init__(self, status: int, body: Dict[str, Any]):
        self.status_code, self._body = status, body
        self.headers = {"content-type": "application/json"}
        self.content = b"{}"

    def json(self) -> Dict[str, Any]:
        return self._body


class FakeGoogle:
    """meet.googleapis.com and oauth2.googleapis.com, as their reference pages describe them."""

    def __init__(self, ended: bool = True, transcript: bool = True):
        self.calls: List[tuple] = []
        self.ended, self.transcript = ended, transcript

    def __call__(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def post(self, url, data=None, **kw):
        self.calls.append(("POST", url, data))
        if data.get("refresh_token") != "rt-1":
            return Answer(400, {"error": "invalid_grant"})
        return Answer(200, {"access_token": "ya29.secret-access", "expires_in": 3599})

    def request(self, method, url, headers=None, json=None, params=None):
        self.calls.append((method, url, json or params, headers))
        assert headers["Authorization"] == "Bearer ya29.secret-access"
        path = url.split("/v2/", 1)[1]
        if method == "POST" and path == "spaces":
            return Answer(200, {"name": "spaces/jQCFfuBOdN5z", "meetingUri": "https://meet.google.com/abc-mnop-xyz",
                                "meetingCode": "abc-mnop-xyz", "config": json["config"]})
        if path == "conferenceRecords":
            assert params["filter"] == 'space.name="spaces/jQCFfuBOdN5z"'
            rec = {"name": "conferenceRecords/r1", "startTime": "2026-11-28T06:00:05Z", "space": "spaces/jQCFfuBOdN5z"}
            if self.ended:
                rec["endTime"] = "2026-11-28T06:31:00Z"
            return Answer(200, {"conferenceRecords": [rec]})
        if path == "conferenceRecords/r1/transcripts":
            return Answer(200, {"transcripts": [{"name": "conferenceRecords/r1/transcripts/t1", "state": "FILE_GENERATED",
                                                 "startTime": "2026-11-28T06:00:10Z"}] if self.transcript else []})
        if path == "conferenceRecords/r1/participants":
            return Answer(200, {"participants": [
                {"name": "conferenceRecords/r1/participants/p1", "signedinUser": {"displayName": "Sardor Aliyev"}},
                {"name": "conferenceRecords/r1/participants/p2", "anonymousUser": {"displayName": "Aziza"}}]})
        if path == "conferenceRecords/r1/transcripts/t1/entries":
            if not params.get("pageToken"):
                return Answer(200, {"transcriptEntries": [
                    {"participant": "conferenceRecords/r1/participants/p1", "text": "Oldin qayerda ishlagansiz?",
                     "startTime": "2026-11-28T06:01:00Z"}], "nextPageToken": "n2"})
            return Answer(200, {"transcriptEntries": [
                {"participant": "conferenceRecords/r1/participants/p2", "text": "Ikki yil sotuvchi boʻldim.",
                 "startTime": "2026-11-28T06:01:30Z"}]})
        return Answer(404, {"error": {"status": "NOT_FOUND"}})


@pytest.fixture
def real(monkeypatch):
    for k, v in (("GOOGLE_MEET_CLIENT_ID", "cid"), ("GOOGLE_MEET_CLIENT_SECRET", "cs"),
                 ("GOOGLE_MEET_REFRESH_TOKEN", "rt-1"), ("COMPANY_TIMEZONE", "Asia/Tashkent")):
        monkeypatch.setenv(k, v)
    mod = load(monkeypatch, "real")
    google = FakeGoogle()
    monkeypatch.setattr(mod, "_http", google)
    return mod, google


def test_the_room_is_made_with_automatic_transcription_on(real):
    mod, google = real
    seen = mod.create_meeting(start="2026-11-28 11:00", title="Suhbat: Sotuvchi", dry_run=True)
    assert "Google Meet xonasini ochish: 2026-11-28 11:00" in seen["preview"] and "Demo" not in seen["preview"]
    assert not google.calls                                               # a dry run calls nobody
    out = mod.create_meeting(start="2026-11-28 11:00", title="Suhbat: Sotuvchi")
    assert out == {"ok": True, "space": "spaces/jQCFfuBOdN5z", "link": "https://meet.google.com/abc-mnop-xyz",
                   "code": "abc-mnop-xyz", "start": "2026-11-28 11:00", "transcription": True, "demo": False}
    body = next(c[2] for c in google.calls if c[0] == "POST" and c[1].endswith("/v2/spaces"))
    assert body == {"config": {"accessType": "TRUSTED",
                               "artifactConfig": {"transcriptionConfig": {"autoTranscriptionGeneration": "ON"}}}}
    assert "secret-access" not in str(out)


def test_the_transcript_is_read_with_names_and_pages(real):
    mod, _ = real
    out = mod.meeting_transcript(space="spaces/jQCFfuBOdN5z")
    assert out["status"] == "ready" and out["started"] == "2026-11-28 11:00" and out["ended"] == "2026-11-28 11:31"
    assert out["entries"] == [{"speaker": "Sardor Aliyev", "text": "Oldin qayerda ishlagansiz?", "start": "11:01"},
                              {"speaker": "Aziza", "text": "Ikki yil sotuvchi boʻldim.", "start": "11:01"}]


def test_waiting_while_the_meeting_goes_on_and_none_long_after_without_a_transcript(real, monkeypatch):
    mod, google = real
    google.ended = False
    assert mod.meeting_transcript(space="spaces/jQCFfuBOdN5z")["status"] == "waiting"
    google.ended, google.transcript = True, False
    assert mod.meeting_transcript(space="spaces/jQCFfuBOdN5z")["status"] == "none"   # ended days before «now»


def test_a_refused_sign_in_is_named_without_the_token(real, monkeypatch):
    mod, _ = real
    monkeypatch.setenv("GOOGLE_MEET_REFRESH_TOKEN", "rt-old")
    mod._token.clear()
    out = mod.create_meeting(start="2026-11-28 11:00")
    assert out == {"error": "Google sign-in refused (400, invalid_grant)"} and "rt-old" not in str(out)


def test_the_start_is_checked_before_anything(real):
    mod, google = real
    assert "error" in mod.create_meeting(start="2026-11-27 09:00", dry_run=True)       # past
    assert "error" in mod.create_meeting(start="28.11 11:00", dry_run=True)
    assert "error" in mod.create_meeting(start="2026-11-28 11:00", minutes=500, dry_run=True)
    assert "error" in mod.create_meeting(start="2026-11-28 11:00", title="Suhbat +998 90 123 45 67", dry_run=True)
    assert not google.calls


def test_demo_mode_says_demo(monkeypatch):
    mod = load(monkeypatch, "mock")
    out = mod.create_meeting(start="2026-11-28 11:00")
    assert out["demo"] is True and out["link"].startswith("https://meet.example.org/demo-")
    assert "Demo: havola haqiqiy emas." in mod.create_meeting(start="2026-11-28 11:00", dry_run=True)["preview"]
    assert mod.meeting_transcript(space=out["space"])["demo"] is True
