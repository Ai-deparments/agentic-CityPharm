"""YouTube: the company's own channel (`video_channel`) — the demo channel, the checks made before anyone is asked to
approve an upload, Google's official API (a fake of it: the sign-in, the resumable upload and its resume, playlists, a
visibility change that keeps the rest of the status), the secrets never shown, and an upload that waits for a person."""

from __future__ import annotations

import json
import os
import shutil
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import yaml

from agentco import contracts
from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime.api import CompanyAPI, FrontError
from agentco.runtime.connectors import load_python_tools
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
OWNER = 1
LATER = (date.today() + timedelta(days=3)).isoformat() + " 19:00"          # a time ahead on any server clock
SECRETS = {"YOUTUBE_CLIENT_ID": "123-abc.apps.googleusercontent.com", "YOUTUBE_CLIENT_SECRET": "GOCSPX-very-secret",
           "YOUTUBE_REFRESH_TOKEN": "1//refresh-very-secret"}


def tools(mode="mock"):
    return load_python_tools("youtube", "tools.py", mode, MARKET)


@pytest.fixture(autouse=True)
def _company(monkeypatch, tmp_path):
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    monkeypatch.setenv("COMPANY_LANGUAGE", "en")
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    (tmp_path / "videos").mkdir()
    (tmp_path / "videos" / "20261117-101500-ab12cd-video.mp4").write_bytes(b"\x00" * 3000)
    which = shutil.which                                                    # the test file is no real video: not measured
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None if name == "ffprobe" else which(name, *a, **k))


# ------------------------------------------------------------------ demo and the checks before approval

def test_the_demo_channel_answers_its_contract():
    yt = tools()
    for name in ("channel", "videos", "playlists", "check_shorts"):
        spec = contracts.tool("video_channel", name)
        answer = yt[name](**spec.sample)
        assert contracts.problems(spec.returns, answer) == [] and answer["demo"] is True, name
    assert [p["title"] for p in yt["playlists"]()["playlists"]] == ["Sotuv", "Podkast"]


def test_an_upload_is_checked_before_anyone_is_asked_to_approve_it():
    yt = tools()
    check = lambda **kw: yt["upload_video"](**{"kind": "video", "title": "Biznesda 3 xato", "privacy": "public",  # noqa: E731
                                              "file": "20261117-101500-ab12cd-video.mp4", "dry_run": True, **kw})
    assert "video or shorts" in check(kind="reels")["error"]
    assert "public (everyone), unlisted" in check(privacy="")["error"]                 # never chosen for the person
    assert "needs a title" in check(title=" ")["error"]
    assert "YouTube allows 100" in check(title="x" * 101)["error"]
    assert "< and >" in check(description="<b>salom</b>")["error"]
    assert "allows 500 together" in check(tags=["t" * 60] * 9)["error"]
    assert "give the video once" in check(file="", url="")["error"]
    assert "give the video once" in check(url="https://cdn.example.com/a.mp4")["error"]   # two at once
    assert "https://" in check(file="", url="http://cdn.example.com/a.mp4")["error"]
    assert "already on YouTube" in check(file="", url="https://youtu.be/abcdefghijk")["error"]
    assert "YYYY-MM-DD HH:MM" in check(publish_at="tomorrow")["error"]
    assert "too soon or has passed" in check(publish_at="2020-01-01 10:00")["error"]
    assert "give privacy public with it" in check(publish_at=LATER, privacy="unlisted")["error"]
    assert "not both" in check(playlist="Sotuv", new_playlist="Yangi")["error"]
    assert "no playlist «Marketing»" in check(playlist="Marketing")["error"]
    assert "already on the channel" in check(new_playlist="sotuv")["error"]
    shown = check(kind="shorts", playlist="sotuv", tags=["biznes", "sotuv"], ai_made=True)["preview"]
    assert shown.startswith("Upload a Shorts to YouTube — the channel «Demo Academy»: «Biznesda 3 xato». Visibility: Public (everyone).")
    assert "Playlist: «Sotuv»." in shown and "File: 20261117-101500-ab12cd-video.mp4 (0.0 MB)." in shown
    assert "#Shorts" in shown and "Tags: biznes, sotuv." in shown and "Made for children: no." in shown and "with AI" in shown
    later = check(privacy="public", publish_at=LATER, new_playlist="Podkast 2", playlist_privacy="unlisted")["preview"]
    when = LATER[8:10] + "." + LATER[5:7] + "." + LATER[:4] + " 19:00"
    assert f"Visibility: Public (everyone), from {when} (Asia/Tashkent); private until then." in later
    assert "Playlist: a new one, «Podkast 2» (Unlisted (only who has the link))." in later


def test_a_shorts_is_vertical_and_at_most_three_minutes():
    yt = tools()
    fits = yt.module._fits
    fits("shorts", {"seconds": 59, "width": 1080, "height": 1920})
    fits("shorts", {"seconds": 180, "width": 1080, "height": 1080})
    fits("video", {"seconds": 3600, "width": 1920, "height": 1080})
    fits("shorts", None)                                                   # no ffprobe: YouTube decides
    with pytest.raises(yt.module.NotShorts, match="horizontal"):
        fits("shorts", {"seconds": 40, "width": 1920, "height": 1080})
    with pytest.raises(yt.module.NotShorts, match="at most 3 minutes"):
        fits("shorts", {"seconds": 240, "width": 1080, "height": 1920})
    with pytest.raises(yt.module.YouTubeError, match="no picture"):
        fits("video", {"seconds": 40, "width": 0, "height": 0})


FILE = "20261117-101500-ab12cd-video.mp4"


def measured(monkeypatch, yt, seconds, width, height):
    monkeypatch.setattr(yt.module, "_probe", lambda path: {"seconds": float(seconds), "width": width, "height": height})


def test_what_was_asked_as_a_shorts_never_goes_up_as_a_video_on_the_agents_word(monkeypatch, real):
    """The owner, 2026-11-30: «shortsga qo'yaman desam videoga qo'yvordi». The refusal itself said «upload it as kind
    video», and nothing held the agent back from doing it."""
    yt = tools("real")
    up = lambda **kw: yt["upload_video"](**{"title": "Qoida", "privacy": "public", "file": FILE, **kw})      # noqa: E731
    for facts, why in (((40, 1920, 1080), "horizontal (1920×1080)"), ((240, 1080, 1920), "4 min 0 s")):
        measured(monkeypatch, yt, *facts)
        yt.module._NOT_SHORTS.clear()
        for dry in (True, False):
            said = up(kind="shorts", dry_run=dry)["error"]
            assert why in said and "Upload nothing now" in said and "ask once" in said
            again = up(kind="video", dry_run=dry)["error"]                                  # the same turn, as a video
            assert "a Shorts was asked for" in again and "ordinary_video true" in again
        assert not [c for c in real.calls if "upload" in c["path"]]
    shown = up(kind="video", ordinary_video=True, dry_run=True)["preview"]                  # the person agreed
    assert shown.startswith("Upload a video to YouTube") and shown.endswith("It goes up as an ordinary video, NOT a Shorts.")
    out = up(kind="video", ordinary_video=True)
    assert out["ok"] and out["shorts"] is False and out["link"] == "https://youtu.be/NEWvideo001"
    assert up(kind="video", dry_run=True)["ok"]                                             # settled: nothing is held back


@pytest.mark.parametrize("facts, fits, shape, length", [
    ((21, 1080, 1920), True, True, True),            # vertical, short
    ((180, 1080, 1080), True, True, True),           # square, 3 minutes to the second
    ((181, 1080, 1920), False, True, False),         # vertical, a second too long
    ((40, 1920, 1080), False, False, True),          # short, horizontal
    ((40, 1081, 1080), False, False, True),          # a pixel wider than tall
    ((443, 1280, 720), False, False, False),         # both
])
def test_each_condition_of_a_shorts_is_checked_and_named(monkeypatch, real, facts, fits, shape, length):
    """The owner, 2026-12-01: «agentga shortsga qo'y desa aytsin bu to'g'ri kelmaydi, manashunday shartlar bor, bu
    manashu shartga to'g'ri kelmaydi»."""
    monkeypatch.setenv("COMPANY_LANGUAGE", "uz")
    yt = tools("real")
    measured(monkeypatch, yt, *facts)
    got = yt["check_shorts"](file=FILE)
    assert contracts.problems(contracts.tool("video_channel", "check_shorts").returns, got) == []
    assert got["fits"] is fits and got["video"] == FILE
    assert {c["condition"]: c["ok"] for c in got["conditions"]} == {"shape": shape, "length": length}
    head, first, second, *rest = got["message"].split("\n")
    assert head == ("✅ Bu video Shorts'ga to'g'ri keladi. YouTube shartlari:" if fits else
                    "❌ Bu video Shorts'ga to'g'ri kelmaydi. YouTube shartlari:")
    assert first.startswith(("✅" if shape else "❌") + " Shakli: vertikal (9:16) yoki kvadrat (1:1) bo'lishi kerak. Bu video: ")
    assert f"{facts[1]}×{facts[2]}" in first
    assert second.startswith(("✅" if length else "❌") + " Uzunligi: 3 daqiqagacha bo'lishi kerak. Bu video: ")
    assert rest == {(True, True): [], (False, True): ["To'g'rilash uchun: vertikal (9:16) nusxa qilish kerak."],
                    (True, False): ["To'g'rilash uchun: 3 daqiqagacha qisqartirish kerak."],
                    (False, False): ["To'g'rilash uchun: 3 daqiqagacha vertikal (9:16) nusxa qilish kerak."]}[(shape, length)]
    asked = {"title": "Qoida", "privacy": "public", "file": FILE, "kind": "shorts", "asked": "shorts"}
    for dry in (True, False):                                                # the upload itself says the same
        out = yt["upload_video"](**asked, dry_run=dry)
        assert (("error" not in out) if fits else
                (out["message"] == got["message"] and out["conditions"] == got["conditions"] and "as they are" in out["error"]))
    assert bool([c for c in real.calls if "upload" in c["path"]]) is fits    # nothing of a misfit leaves the server


def test_the_check_says_7_minutes_23_seconds_in_each_language_and_what_it_could_not_measure(monkeypatch, real):
    yt = tools("real")
    measured(monkeypatch, yt, 443, 1280, 720)
    for lang, said in (("uz", ["gorizontal, 1280×720", "7 daqiqa 23 soniya", "to'g'ri kelmaydi"]),
                       ("ru", ["горизонтальное, 1280×720", "7 мин 23 с", "не подходит"]),
                       ("en", ["horizontal, 1280×720", "7 min 23 s", "cannot be a Shorts"])):
        monkeypatch.setenv("COMPANY_LANGUAGE", lang)
        assert all(x in yt["check_shorts"](file=FILE)["message"] for x in said), lang
    measured(monkeypatch, yt, 180, 1080, 1920)
    monkeypatch.setenv("COMPANY_LANGUAGE", "uz")
    assert yt["check_shorts"](file=FILE)["message"].endswith("Bu video: 3 daqiqa.")
    monkeypatch.setenv("COMPANY_LANGUAGE", "en")
    monkeypatch.setattr(yt.module, "_probe", lambda path: None)                              # no ffprobe here
    unknown = yt["check_shorts"](file=FILE)
    assert unknown["fits"] is None and [c["ok"] for c in unknown["conditions"]] == [None, None]
    assert unknown["message"].startswith("❔") and "not known" in unknown["message"]          # never «it fits»
    assert yt["check_shorts"](url="https://cdn.example.com/a.mp4")["fits"] is None
    measured(monkeypatch, yt, 0, 0, 0)
    assert "not a video" in yt["check_shorts"](file=FILE)["error"]
    assert "give the video once" in yt["check_shorts"]()["error"]
    assert "give the video once" in yt["check_shorts"](file=FILE, job_id="job-1")["error"]
    assert "there is no video" in yt["check_shorts"](file="../secret.mp4")["error"]
    assert not [c for c in real.calls if "upload" in c["path"]]                              # it only looks
    assert "sent in a chat" in yt.module.check_sample("check_shorts", {}) and yt.module.check_sample("videos", {"limit": 5}) == {"limit": 5}


def test_a_shorts_that_does_not_fit_is_said_to_the_person_with_its_conditions_and_nobody_is_asked_to_approve(tmp_path, monkeypatch):
    """Asked of the SMM agent: it checks first, its answer names the condition, no approval is made; and the upload it
    tries all the same, as a Shorts or as a video, is refused by the code."""
    up = {"title": "Besh tur", "privacy": "public", "file": FILE, "asked": "shorts"}
    script = [{"tool": "video_channel:check_shorts", "input": {"file": FILE}}, "Bu video Shorts'ga to'g'ri kelmaydi.",
              {"tool": "video_channel:upload_video", "input": {"kind": "shorts", **up}},
              {"tool": "video_channel:upload_video", "input": {"kind": "video", **up}}, "Yuklamadim."]
    api, engine, told, plan = company(tmp_path, script)
    assert "video_channel:check_shorts" in plan.agents["marketing.smm"].tools
    prompt = plan.agents["marketing.smm"].prompt
    assert "check_shorts" in prompt and ("YouTube's conditions" in prompt or "YouTube shartlari" in prompt)
    module = engine.connector_tools["video_channel"].module
    monkeypatch.setattr(module, "_probe", lambda path: {"seconds": 443.0, "width": 1280, "height": 720})
    owner = api.person(telegram_id=OWNER)
    assert api.ask("main", "Shuni shortsga qo'y", person=owner, agent="marketing.smm").text.startswith("Bu video Shorts'ga")
    shown = json.dumps(engine.llm.calls[1]["messages"], ensure_ascii=False, default=str)     # what the agent was given to say
    assert "Shorts'ga to'g'ri kelmaydi" in shown and "gorizontal, 1280×720" in shown and "7 daqiqa 23 soniya" in shown
    assert api.ask("main", "baribir qo'y", person=owner, agent="marketing.smm").text == "Yuklamadim."
    assert engine.store.pending_approvals() == [] and told == []                            # nothing went on


def test_an_agent_that_goes_straight_to_a_video_is_stopped_by_what_the_person_said(monkeypatch, real):
    """Seeing a long horizontal video, it may not even try a Shorts: what the person said is given apart from the kind."""
    yt = tools("real")
    measured(monkeypatch, yt, 443, 1280, 720)
    up = lambda **kw: yt["upload_video"](**{"title": "Besh tur", "privacy": "public", "file": FILE, **kw})   # noqa: E731
    for dry in (True, False):
        said = up(kind="video", asked="shorts", dry_run=dry)["error"]
        assert said.startswith("a Shorts was asked for with this video: call it with kind shorts") and "ask once" in said
    assert "a Shorts was asked for" in up(kind="video", asked="video", dry_run=True)["error"]   # nor by changing its word
    assert not [c for c in real.calls if "upload" in c["path"]]
    assert up(kind="video", asked="shorts", ordinary_video=True, dry_run=True)["ok"]            # the person agreed
    other = yt["upload_video"](kind="video", asked="video", title="Dars", privacy="public", url="https://cdn.example.com/a.mp4", dry_run=True)
    assert other["ok"]
    yt.module._NOT_SHORTS.clear()
    shown = up(kind="video", asked="video", dry_run=True)["preview"]
    assert shown.endswith("It goes up as an ordinary video, NOT a Shorts.")                     # said in every approval
    spec = contracts.tool("video_channel", "upload_video").input_schema
    assert "asked" in spec["required"] and spec["properties"]["asked"]["enum"] == ["shorts", "video"]


def test_a_shorts_comes_back_with_the_link_that_opens_in_shorts(monkeypatch, real):
    """youtu.be/<id> opens a Shorts in the ordinary player, as if it had been put among the videos."""
    yt = tools("real")
    measured(monkeypatch, yt, 21, 1080, 1920)
    out = yt["upload_video"](kind="shorts", title="Qoida", privacy="public", file=FILE)
    assert out["shorts"] is True and out["link"] == "https://www.youtube.com/shorts/NEWvideo001"
    assert out["message"] == "Uploaded to YouTube Shorts: https://www.youtube.com/shorts/NEWvideo001"
    later = yt["upload_video"](kind="shorts", title="Qoida", privacy="public", file=FILE, publish_at=LATER)
    assert later["message"].startswith("Uploaded to YouTube Shorts; it goes public on ")
    spec = contracts.tool("video_channel", "upload_video")
    assert contracts.problems(spec.returns, out) == []
    shown = yt["upload_video"](kind="video", title="Qoida", privacy="public", file=FILE, dry_run=True)["preview"]
    assert "YouTube itself shows this one in Shorts" in shown                                # YouTube decides by the shape
    sent = yt["upload_video"](kind="video", title="Qoida", privacy="public", file=FILE)
    assert sent["shorts"] is True and "/shorts/" in sent["link"]
    measured(monkeypatch, yt, 600, 1920, 1080)
    long = yt["upload_video"](kind="video", title="Dars", privacy="public", file=FILE)
    assert long["shorts"] is False and long["message"] == "Uploaded to YouTube: https://youtu.be/NEWvideo001"
    monkeypatch.setattr(yt.module, "_probe", lambda path: None)                              # no ffprobe here
    assert "could not be measured" in yt["upload_video"](kind="shorts", title="Qoida", privacy="public", file=FILE, dry_run=True)["preview"]


def test_the_channels_videos_say_which_are_shorts(real):
    """By the shape YouTube gives (videos.list part=player with maxWidth and maxHeight), never by the title."""
    yt = tools("real")
    row, = yt["videos"](limit=5)["videos"]
    assert row["shorts"] is None and row["link"] == "https://youtu.be/OLDvideo001"           # its shape is not known yet
    asked = next(c for c in real.calls if c["path"] == "/youtube/v3/videos")["query"]
    assert "player" in asked["part"] and asked["maxWidth"] == asked["maxHeight"] == 1000
    real.player = {"embedWidth": "563", "embedHeight": "1000"}
    row, = yt["videos"](limit=5)["videos"]
    assert row["shorts"] is True and row["link"] == "https://www.youtube.com/shorts/OLDvideo001"
    assert contracts.problems(contracts.tool("video_channel", "videos").returns, yt["videos"](limit=5)) == []
    assert yt["set_privacy"]("OLDvideo001", "public")["link"] == "https://www.youtube.com/shorts/OLDvideo001"
    real.player = {"embedWidth": "1000", "embedHeight": "563"}
    row, = yt["videos"](limit=5)["videos"]
    assert row["shorts"] is False and row["link"] == "https://youtu.be/OLDvideo001"


def test_smm_keeps_the_persons_word_about_shorts(tmp_path):
    *_, plan = company(tmp_path, [])
    prompt = plan.agents["marketing.smm"].prompt
    assert "o'zingdan oddiy video qilma" in prompt or "never a video instead on your own" in prompt
    assert "ordinary_video" in prompt and "offer it as a video" not in prompt and "oddiy video qilib taklif qil" not in prompt


def test_only_files_sent_in_a_chat_are_taken(tmp_path):
    yt = tools()
    found = yt.module._sent_file("20261117-101500-ab12cd-video.mp4")
    assert found == (tmp_path / "videos" / "20261117-101500-ab12cd-video.mp4").resolve()
    (tmp_path / "secret.mp4").write_bytes(b"x")
    for name in ("../secret.mp4", str(tmp_path / "secret.mp4"), "../../etc/passwd"):
        with pytest.raises(yt.module.YouTubeError, match="among the files sent in chats"):
            yt.module._sent_file(name)
    (tmp_path / "videos" / "notes.txt").write_text("x")
    with pytest.raises(yt.module.YouTubeError, match="not a video"):
        yt.module._sent_file("notes.txt")
    jobs = tmp_path / "video" / "jobs"
    jobs.mkdir(parents=True)
    (jobs / "job-1.json").write_text(json.dumps({"file": str(found)}))
    assert yt.module._studio_file("job-1") == found
    with pytest.raises(yt.module.YouTubeError, match="not a studio video"):
        yt.module._studio_file("../job-1")


def test_the_demo_keeps_what_was_uploaded_and_changed():
    yt = tools()
    up = yt["upload_video"](kind="video", title="Podkast #3", privacy="unlisted", file="any.mp4", new_playlist="Podkast 2")
    assert up["demo"] and up["privacy"] == "unlisted" and up["playlist"]["title"] == "Podkast 2"
    assert yt["videos"](limit=1)["videos"][0]["title"] == "Podkast #3"
    assert "Podkast 2" in [p["title"] for p in yt["playlists"]()["playlists"]]
    made = yt["set_privacy"](up["link"], "public")
    assert made["privacy"] == "public" and "is now Public" in made["message"]
    assert yt["add_to_playlist"](up["id"], "Sotuv")["playlist"]["title"] == "Sotuv"
    assert "already on the channel" in yt["create_playlist"]("SOTUV", "public", dry_run=True)["error"]
    assert yt["remove_from_playlist"](up["id"], "Sotuv")["ok"]
    shown = yt["set_playlist_privacy"]("podkast 2", "private", dry_run=True)["preview"]
    assert "the playlist «Podkast 2»" in shown and "Unlisted (only who has the link) → Private (only the channel)" in shown
    listed = lambda: {p["title"]: p["privacy"] for p in yt["playlists"]()["playlists"]}                # noqa: E731
    assert listed()["Podkast 2"] == "unlisted"                                          # a preview changes nothing
    hidden = yt["set_playlist_privacy"]("Podkast 2", "private")
    assert hidden["demo"] and hidden["privacy"] == "private" and listed()["Podkast 2"] == "private"
    assert yt["videos"](limit=1)["videos"][0]["privacy"] == "public"                    # its video keeps its own
    assert "DELETE for good" in yt["delete_video"](up["id"], dry_run=True)["preview"]
    assert yt["delete_video"](up["id"])["ok"] and up["id"] not in [v["id"] for v in yt["videos"](limit=50)["videos"]]
    assert yt["delete_playlist"]("Podkast 2")["ok"] and "Podkast 2" not in [p["title"] for p in yt["playlists"]()["playlists"]]


# ------------------------------------------------------------------ real mode against a fake of Google's API

class FakeYouTube:
    """Google's sign-in and the YouTube Data API v3 as their reference pages describe them."""

    def __init__(self, scope="https://www.googleapis.com/auth/youtube"):
        self.calls, self.scope, self.sent, self.fail_put = [], scope, b"", 0
        self.items, self.deleted = {}, []                                 # (playlist, video) → playlist item id
        self.player = {}                                                  # embedWidth/embedHeight, once the shape is known
        self.playlists = [{"id": "PLsales", "snippet": {"title": "Sotuv"}, "status": {"privacyStatus": "public"},
                           "contentDetails": {"itemCount": 12}}]
        self.refuse_update = ""                                           # the reason playlists.update refuses with
        self.status = {"privacyStatus": "private", "publishAt": "2026-12-01T14:00:00Z", "embeddable": False, "license": "youtube",
                       "publicStatsViewable": True, "uploadStatus": "processed", "madeForKids": False}

    def request(self, method, url, params=None, json=None, data=None, headers=None, content=None, timeout=None, **_):
        u = urlparse(url)
        query = dict(params or {}, **{k: v[0] for k, v in parse_qs(u.query).items()})
        body = b"".join(content) if content is not None and not isinstance(content, (bytes, str)) else content
        self.calls.append({"method": method, "host": u.netloc, "path": u.path, "query": query, "json": json, "data": data,
                           "headers": dict(headers or {}), "bytes": len(body or b"")})
        req = httpx.Request(method, url)
        if u.netloc == "oauth2.googleapis.com":
            if data.get("refresh_token") != SECRETS["YOUTUBE_REFRESH_TOKEN"]:
                return httpx.Response(400, json={"error": "invalid_grant"}, request=req)
            return httpx.Response(200, json={"access_token": "ya29.access-very-secret", "expires_in": 3599, "scope": self.scope,
                                             "token_type": "Bearer"}, request=req)
        assert headers["Authorization"] == "Bearer ya29.access-very-secret"
        if u.path == "/upload/youtube/v3/videos" and method == "POST":
            return httpx.Response(200, headers={"Location": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=U1"}, request=req)
        if u.path == "/upload/youtube/v3/videos" and method == "PUT":
            if headers.get("Content-Range", "").startswith("bytes */"):
                return httpx.Response(308, headers={"Range": f"bytes=0-{len(self.sent) - 1}"} if self.sent else {}, request=req)
            if self.fail_put:
                self.fail_put -= 1
                self.sent += (body or b"")[:1000]                          # broke off after 1000 bytes
                return httpx.Response(503, request=req)
            self.sent += body or b""
            return httpx.Response(200, json={"id": "NEWvideo001", "status": {"privacyStatus": "public"}}, request=req)
        if u.netloc != "www.googleapis.com" or not u.path.startswith("/youtube/v3"):
            raise AssertionError(url)
        path = u.path[len("/youtube/v3"):]
        if (method, path) == ("GET", "/channels"):
            return httpx.Response(200, json={"items": [{"id": "UCacademy", "snippet": {"title": "RB Demo", "customUrl": "@rbdemo"},
                                                        "statistics": {"subscriberCount": "1840", "videoCount": "37", "viewCount": "152300"},
                                                        "contentDetails": {"relatedPlaylists": {"uploads": "UUacademy"}}}]}, request=req)
        if (method, path) == ("GET", "/playlists"):
            asked = [p for p in self.playlists if p["id"] == query["id"]] if query.get("id") else self.playlists
            return httpx.Response(200, json={"items": asked}, request=req)
        if (method, path) == ("PUT", "/playlists"):                       # what a part leaves out is deleted; the title is required
            if self.refuse_update or not (json.get("snippet") or {}).get("title"):
                return httpx.Response(400, json={"error": {"code": 400, "message": "The API does not support the operation.", "errors": [
                    {"reason": self.refuse_update or "playlistTitleRequired"}]}}, request=req)
            p = next(p for p in self.playlists if p["id"] == json["id"])
            p.update({part: json[part] for part in query["part"].split(",")})
            return httpx.Response(200, json=p, request=req)
        if (method, path) == ("GET", "/playlistItems"):
            if query.get("videoId"):
                item = self.items.get((query["playlistId"], query["videoId"]))
                return httpx.Response(200, json={"items": [{"id": item, "snippet": {"title": "Eski video"}}] if item else []}, request=req)
            return httpx.Response(200, json={"items": [{"contentDetails": {"videoId": "OLDvideo001"}}]}, request=req)
        if (method, path) == ("GET", "/videos"):
            known = {"OLDvideo001": {"id": "OLDvideo001", "snippet": {"title": "Eski video", "channelId": "UCacademy",
                                                                        "publishedAt": "2026-11-15T14:00:00Z"},
                                     "contentDetails": {"duration": "PT1M5S"}, "status": self.status, "player": self.player,
                                     "statistics": {"viewCount": "96", "likeCount": "7", "commentCount": "1"}},
                     "OTHERvideo1": {"id": "OTHERvideo1", "snippet": {"title": "Begona video", "channelId": "UCother"},
                                     "status": {"privacyStatus": "public"}}}
            return httpx.Response(200, json={"items": [known[i] for i in str(query.get("id")).split(",") if i in known]}, request=req)
        if method == "DELETE" and path in ("/videos", "/playlists", "/playlistItems"):
            self.deleted.append((path, query["id"]))
            return httpx.Response(204, request=req)
        if (method, path) == ("POST", "/playlists"):
            if "youtube.upload" in self.scope and "auth/youtube " not in self.scope + " ":
                return httpx.Response(403, json={"error": {"code": 403, "message": "Request had insufficient authentication scopes.",
                                                           "errors": [{"reason": "insufficientPermissions"}]}}, request=req)
            return httpx.Response(200, json={"id": "PLnew", "snippet": json["snippet"]}, request=req)
        if (method, path) == ("POST", "/playlistItems"):
            return httpx.Response(200, json={"id": "PI1", "snippet": json["snippet"]}, request=req)
        if (method, path) == ("PUT", "/videos"):
            self.status = json["status"]
            return httpx.Response(200, json={"id": json["id"], "status": json["status"]}, request=req)
        raise AssertionError((method, path))


@pytest.fixture()
def real(monkeypatch):
    fake = FakeYouTube()
    monkeypatch.setattr(httpx, "request", fake.request)
    for k, v in SECRETS.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("YOUTUBE_CATEGORY", raising=False)
    return fake


def test_real_mode_reads_the_channel_its_videos_and_playlists(real):
    yt = tools("real")
    have = yt["channel"]()
    assert have["ready"] and have["missing"] == [] and "demo" not in have
    assert have["channel"] == {"id": "UCacademy", "title": "RB Demo", "handle": "@rbdemo", "link": "https://www.youtube.com/@rbdemo",
                               "subscribers": 1840, "videos": 37, "views": 152300}
    seen = yt["videos"](limit=5)["videos"]
    assert seen == [{"id": "OLDvideo001", "title": "Eski video", "date": "2026-11-15 19:00", "publish_at": "2026-12-01 19:00",
                     "privacy": "private", "seconds": 65, "views": 96, "likes": 7, "comments": 1, "shorts": None, "link": "https://youtu.be/OLDvideo001"}]
    assert yt["playlists"]()["playlists"] == [{"id": "PLsales", "title": "Sotuv", "privacy": "public", "videos": 12,
                                              "link": "https://www.youtube.com/playlist?list=PLsales"}]
    signed = [c for c in real.calls if c["host"] == "oauth2.googleapis.com"]
    assert len(signed) == 1 and signed[0]["data"]["grant_type"] == "refresh_token"            # the token is kept


def test_real_mode_uploads_the_exact_video_into_a_playlist(real, tmp_path):
    yt = tools("real")
    file = "20261117-101500-ab12cd-video.mp4"
    args = {"kind": "video", "title": "Sotuv bo'limi", "privacy": "public", "file": file, "description": "Darsdan parcha",
            "tags": "sotuv, #biznes", "publish_at": LATER, "playlist": "Sotuv", "ai_made": True}
    assert yt["upload_video"](**args, dry_run=True)["preview"].startswith("Upload a video to YouTube — the channel «RB Demo»")
    assert not [c for c in real.calls if "upload" in c["path"]]                               # a preview uploads nothing
    out = yt["upload_video"](**args)
    assert out["ok"] and out["id"] == "NEWvideo001" and out["link"] == "https://youtu.be/NEWvideo001"
    assert out["privacy"] == "private" and out["publish_at"] == LATER and out["playlist"] == {"id": "PLsales", "title": "Sotuv"}
    assert "It is in the playlist «Sotuv»." in out["message"]
    opened = next(c for c in real.calls if c["path"] == "/upload/youtube/v3/videos" and c["method"] == "POST")
    assert opened["query"]["uploadType"] == "resumable" and opened["query"]["part"] == "snippet,status,paidProductPlacementDetails"
    assert opened["headers"]["X-Upload-Content-Length"] == "3000"
    meta = opened["json"]
    assert meta["snippet"] == {"title": "Sotuv bo'limi", "description": "Darsdan parcha", "tags": ["sotuv", "biznes"], "categoryId": "22"}
    hour = int(LATER[11:13]) - 5                                                              # Tashkent is UTC+5
    assert meta["status"] == {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True,
                              "publishAt": f"{LATER[:10]}T{hour:02d}:00:00.000Z"}
    assert meta["paidProductPlacementDetails"] == {"hasPaidProductPlacement": False}
    assert real.sent == b"\x00" * 3000
    added = next(c for c in real.calls if c["path"] == "/youtube/v3/playlistItems" and c["method"] == "POST")
    assert added["json"]["snippet"] == {"playlistId": "PLsales", "resourceId": {"kind": "youtube#video", "videoId": "NEWvideo001"}}


def test_a_broken_off_upload_goes_on_from_where_youtube_has_it(real, monkeypatch):
    yt = tools("real")
    monkeypatch.setattr(yt.module.time, "sleep", lambda s: None)
    real.fail_put = 1
    out = yt["upload_video"](kind="video", title="Uzun dars", privacy="unlisted", file="20261117-101500-ab12cd-video.mp4")
    assert out["ok"] and real.sent == b"\x00" * 3000
    puts = [c for c in real.calls if c["path"] == "/upload/youtube/v3/videos" and c["method"] == "PUT"]
    assert [c["headers"].get("Content-Range") for c in puts] == [None, "bytes */3000", "bytes 1000-2999/3000"]
    assert puts[-1]["bytes"] == 2000


def test_a_new_playlist_and_a_visibility_change_keep_the_rest(real):
    yt = tools("real")
    made = yt["create_playlist"]("Marketing", "unlisted", description="Darslar")
    assert made["id"] == "PLnew" and "Playlist made: «Marketing»" in made["message"]
    sent = next(c for c in real.calls if c["path"] == "/youtube/v3/playlists" and c["method"] == "POST")
    assert sent["json"] == {"snippet": {"title": "Marketing", "description": "Darslar"}, "status": {"privacyStatus": "unlisted"}}
    shown = yt["set_privacy"]("https://www.youtube.com/watch?v=OLDvideo001", "public", dry_run=True)["preview"]
    assert shown == "Change the visibility of «Eski video»: Private (only the channel) → Public (everyone)."
    out = yt["set_privacy"]("OLDvideo001", "public")
    assert out["privacy"] == "public" and out["publish_at"] is None
    assert real.status == {"privacyStatus": "public", "embeddable": False, "license": "youtube", "publicStatsViewable": True}
    assert "already in" not in str(yt["add_to_playlist"]("OLDvideo001", "PLsales", dry_run=True))


def test_a_playlists_visibility_changes_and_the_rest_of_it_stays(real):
    real.playlists[0]["snippet"].update(description="Sotuv darslari", defaultLanguage="uz", channelTitle="RB Demo")
    real.playlists[0]["status"]["podcastStatus"] = "enabled"
    yt = tools("real")
    puts = lambda: [c for c in real.calls if c["method"] == "PUT" and c["path"] == "/youtube/v3/playlists"]   # noqa: E731
    assert "say which playlist" in yt["set_playlist_privacy"](" ", "private", dry_run=True)["error"]
    assert "ask the person" in yt["set_playlist_privacy"]("Sotuv", "", dry_run=True)["error"]          # never chosen for them
    assert "no playlist «Podkast»" in yt["set_playlist_privacy"]("Podkast", "private", dry_run=True)["error"]
    assert "already public" in yt["set_playlist_privacy"]("Sotuv", "public", dry_run=True)["error"]
    shown = yt["set_playlist_privacy"]("sotuv", "private", dry_run=True)["preview"]
    assert shown == ("Change the visibility of the playlist «Sotuv» (12 videos) on «RB Demo»: Public (everyone) → Private (only "
                     "the channel). Its videos keep their own visibility.")
    assert puts() == []                                                                 # a preview changes nothing
    out = yt["set_playlist_privacy"]("sotuv", "private")
    assert out == {"ok": True, "id": "PLsales", "title": "Sotuv", "privacy": "private",
                   "link": "https://www.youtube.com/playlist?list=PLsales",
                   "message": "The playlist «Sotuv» is now Private (only the channel): https://www.youtube.com/playlist?list=PLsales"}
    sent, = puts()
    assert sent["query"]["part"] == "snippet,status"
    assert sent["json"] == {"id": "PLsales", "snippet": {"title": "Sotuv", "description": "Sotuv darslari", "defaultLanguage": "uz"},
                            "status": {"privacyStatus": "private", "podcastStatus": "enabled"}}
    assert yt["playlists"]()["playlists"][0]["privacy"] == "private"
    assert yt["set_playlist_privacy"]("PLsales", "ochiq")["privacy"] == "public"        # by its id, back again
    assert not [c for c in real.calls if c["method"] == "PUT" and c["path"] == "/youtube/v3/videos"]    # no video is touched
    real.refuse_update = "playlistOperationUnsupported"
    assert "does not let this playlist be changed" in yt["set_playlist_privacy"]("Sotuv", "unlisted")["error"]


def test_deleting_takes_only_the_channels_own_and_names_it_first(real):
    yt = tools("real")
    shown = yt["delete_video"]("https://youtu.be/OLDvideo001", dry_run=True)["preview"]
    assert shown == ("DELETE for good from the channel «RB Demo» the video «Eski video» (Private (only the channel), "
                     "https://youtu.be/OLDvideo001). YouTube cannot bring it back.")
    assert real.deleted == []                                                          # a preview deletes nothing
    for refused in (yt["delete_video"]("OTHERvideo1", dry_run=True), yt["delete_video"]("OTHERvideo1")):
        assert "another channel" in refused["error"]
    assert "id or its YouTube link" in yt["delete_video"]("eski video")["error"]
    assert yt["delete_video"]("OLDvideo001")["message"] == "Deleted from YouTube: «Eski video»"
    shown = yt["delete_playlist"]("sotuv", dry_run=True)["preview"]
    assert shown == "Delete the playlist «Sotuv» (12 videos) from the channel «RB Demo». Its videos stay on the channel."
    assert "no playlist «Podkast»" in yt["delete_playlist"]("Podkast", dry_run=True)["error"]
    assert yt["delete_playlist"]("PLsales")["message"] == "Playlist deleted: «Sotuv»; its videos stay on the channel"
    assert "not in the playlist «Sotuv»" in yt["remove_from_playlist"]("OLDvideo001", "Sotuv", dry_run=True)["error"]
    real.items[("PLsales", "OLDvideo001")] = "PI9"
    shown = yt["remove_from_playlist"]("OLDvideo001", "Sotuv", dry_run=True)["preview"]
    assert shown == "Take the video «Eski video» out of the playlist «Sotuv». The video stays on the channel."
    assert yt["remove_from_playlist"]("https://youtu.be/OLDvideo001", "Sotuv")["ok"]
    assert real.deleted == [("/videos", "OLDvideo001"), ("/playlists", "PLsales"), ("/playlistItems", "PI9")]


def test_without_the_full_scope_playlists_are_refused_before_approval(real):
    real.scope = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
    yt = tools("real")
    have = yt["channel"]()
    assert have["ready"] and have["missing"] == ["scope:youtube"] and "auth/youtube" in have["note"]
    for refused in (yt["create_playlist"]("Marketing", "public", dry_run=True),
                    yt["set_privacy"]("OLDvideo001", "public", dry_run=True),
                    yt["set_playlist_privacy"]("Sotuv", "private", dry_run=True),
                    yt["delete_video"]("OLDvideo001", dry_run=True),
                    yt["delete_playlist"]("Sotuv", dry_run=True),
                    yt["upload_video"](kind="video", title="X", privacy="public", file="20261117-101500-ab12cd-video.mp4",
                                       playlist="Sotuv", dry_run=True)):
        assert "without the scope https://www.googleapis.com/auth/youtube" in refused["error"]
    assert yt["upload_video"](kind="video", title="X", privacy="public", file="20261117-101500-ab12cd-video.mp4",
                              dry_run=True)["ok"]                                             # an upload alone works


def test_the_secrets_never_show(real, monkeypatch):
    yt = tools("real")
    monkeypatch.setenv("YOUTUBE_REFRESH_TOKEN", "1//revoked-very-secret")
    said = yt["channel"]()["error"]
    assert "no longer accepts YOUTUBE_REFRESH_TOKEN" in said and "Testing" in said
    everything = json.dumps([said, yt["videos"](), yt["playlists"]()])
    assert "very-secret" not in everything
    monkeypatch.delenv("YOUTUBE_CLIENT_SECRET")
    assert tools("real")["channel"]()["needs"] == ["YOUTUBE_CLIENT_SECRET"]


def test_explore_reads_only_the_channels_own_videos(real):
    yt = tools("real")
    assert yt["explore"]("video", {"id": "OLDvideo001"})["data"]["items"][0]["id"] == "OLDvideo001"
    assert "cannot be used here" in yt["explore"]("video", {"id": "OLDvideo001", "key": "x"})["error"]


# ------------------------------------------------------------------ the card on the Connections page

class Page:
    """The Connections page of a company, its restarts counted, its Check run here (a fake of Google answers)."""

    def __init__(self, home, capsys):
        import agentco.cli as cli
        from agentco.apps.pages.services.data import Data
        self.restarts, self.commands = [], []

        def run(cmd, input="", **_):                          # what Data.check starts as a process of its own
            from types import SimpleNamespace
            self.commands.append((cmd, input))
            monkey, before = pytest.MonkeyPatch(), dict(os.environ)
            try:
                monkey.setattr("sys.stdin", __import__("io").StringIO(input))
                capsys.readouterr()
                code = cli.main(cmd[3:])
            except SystemExit as exc:
                code = int(exc.code or 0)
            finally:
                monkey.undo()
                os.environ.clear()                            # a process of its own leaves nothing behind
                os.environ.update(before)
            return SimpleNamespace(stdout=capsys.readouterr().out, stderr="", returncode=code)
        self.data = Data(home, MARKET, run=run, restart=lambda d: self.restarts.append(d) or True)

    def card(self):
        return next((s for s in self.data.connections("uz")["systems"] if s["id"] == "youtube"), None)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    """A company from before YouTube: its company.yaml names no video_channel, its .env no key."""
    from agentco.apps.pages.services import data as data_mod
    for k in (*SECRETS, "YOUTUBE_MODE", "YOUTUBE_CATEGORY"):
        monkeypatch.delenv(k, raising=False)
    folder = tmp_path / "client-demo"
    folder.mkdir()
    (folder / "company.yaml").write_text("company: {id: demo, name: Demo Academy, industry_pack: general, language: uz}\n"
                                         "departments: {marketing: true}\n"
                                         "connectors:\n  social: {use: instagram, mode: mock}\n", encoding="utf-8")
    monkeypatch.setattr(data_mod.service, "is_running", lambda d: (False, None))
    return folder


def test_the_card_is_there_before_anything_is_connected_and_asks_for_the_three_keys(home, capsys):
    card = Page(home, capsys).card()
    assert card and card["can_real"] and card["state"] == "demo" and card["capabilities"][0]["id"] == "video_channel"
    assert [k["var"] for k in card["keys"] if not k["optional"]] == list(SECRETS) and not any(k["set"] for k in card["keys"])
    assert all(k["label"] and k["where"] for k in card["keys"]) and card["keys"][1]["secret"] and card["agents"] == 1
    assert (MARKET / "connectors" / "youtube" / "connector.yaml").read_text(encoding="utf-8").count("docs/youtube.md") >= 1


def test_the_keys_typed_are_checked_then_saved_and_the_agents_have_the_channel(home, capsys, monkeypatch):
    """What the owner does: three keys on the card → Check → Save; nothing else, and SMM publishes on the real channel."""
    from agentco.switch import read_company
    from agentco.envfile import read_env
    fake = FakeYouTube()
    monkeypatch.setattr(httpx, "request", fake.request)
    page = Page(home, capsys)
    report = page.data.check("youtube", dict(SECRETS), "uz")
    rows = {r["tool"]: r for r in report["tools"]}
    assert report["tried"] and not [r for r in report["tools"] if r["ok"] is False], report["tools"]
    assert rows["channel"]["ok"] and {"videos", "playlists", "uploads and Shorts", "playlists, visibility, deleting"} <= set(rows)
    assert "very-secret" not in json.dumps(report)                                                 # no key comes back,
    assert not any("very-secret" in part for cmd, _ in page.commands for part in cmd)              # nor is on a command line,
    assert not (home / ".env").exists() and not page.restarts                                 # nor saved by a check
    done = page.data.connect("youtube", dict(SECRETS), "uz")
    assert done["restarted"] and page.restarts == [home] and "very-secret" not in json.dumps(done)
    assert {k: read_env(home / ".env")[k] for k in SECRETS} == SECRETS
    named = read_company(home / "company.yaml")[1]["connectors"]
    assert named["video_channel"] == {"use": "youtube", "mode": "real"} and named["social"] == {"use": "instagram", "mode": "mock"}
    card = page.card()
    assert card["state"] == "real" and all(k["set"] for k in card["keys"] if not k["optional"]) and "very-secret" not in json.dumps(card)
    plan = resolve(load_catalog(MARKET), CompanyConfig(**read_company(home / "company.yaml")[1]))   # what the restart runs
    assert plan.ok and plan.connectors["video_channel"].mode == "real" and "video_channel:upload_video" in plan.agents["marketing.smm"].tools
    for k, v in SECRETS.items():
        monkeypatch.setenv(k, v)
    yt = tools("real")
    assert yt["channel"]()["channel"]["title"] == "RB Demo" and yt["channel"]()["ready"]
    sent = yt["upload_video"](kind="video", asked="video", title="Birinchi", privacy="private", file=FILE)
    assert sent["ok"] and fake.sent == b"\x00" * 3000


def test_wrong_keys_are_said_at_the_check_and_never_connect_by_mistake(home, capsys, monkeypatch):
    from agentco.apps.pages.services.data import DataError
    fake = FakeYouTube()
    monkeypatch.setattr(httpx, "request", fake.request)
    page = Page(home, capsys)
    with pytest.raises(DataError) as few:                                                     # two of the three
        page.data.connect("youtube", {k: v for k, v in list(SECRETS.items())[:2]}, "uz")
    assert few.value.code == "data.keys_missing" and "YOUTUBE_REFRESH_TOKEN" in str(few.value)
    for wrong in ("4/0AanRRrv-auth-code", "ya29.a0-access-token"):                            # the usual wrong paste
        with pytest.raises(DataError) as bad:
            page.data.connect("youtube", {**SECRETS, "YOUTUBE_REFRESH_TOKEN": wrong}, "uz")
        assert bad.value.code == "data.value_starts" and wrong not in str(bad.value)
    assert not (home / ".env").exists() and not page.restarts
    failed = lambda report: [r for r in report["tools"] if r["ok"] is False]                 # noqa: E731
    report = page.data.check("youtube", {**SECRETS, "YOUTUBE_REFRESH_TOKEN": "1//revoked"}, "uz")
    assert "no longer accepts" in json.dumps(failed(report)) and "revoked" not in json.dumps(report)
    fake.scope = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
    report = page.data.check("youtube", dict(SECRETS), "uz")                                  # made for uploads alone
    only, = failed(report)
    assert only["tool"] == "playlists, visibility, deleting" and "auth/youtube" in only["error"] and "step 6" in only["error"]
    assert {r["tool"]: r["ok"] for r in report["tools"]}["uploads and Shorts"] is True


def test_the_probe_is_quiet_without_keys_and_says_what_this_server_cannot_measure(real, monkeypatch):
    yt = tools("real")
    rows = {r["key"]: r for r in yt.module.probe()}
    assert rows["channel"]["detail"] == "«RB Demo» @rbdemo" and rows["uploads and Shorts"]["ok"]
    assert rows["Shorts measured before uploading"]["ok"] is None and "ffprobe" in rows["Shorts measured before uploading"]["detail"]
    monkeypatch.delenv("YOUTUBE_REFRESH_TOKEN")
    assert tools("real").module.probe() == [] and tools().module.probe() == []
    monkeypatch.setenv("YOUTUBE_REFRESH_TOKEN", "1//revoked-very-secret")
    assert tools("real").module.probe() == []                                                 # the question `channel` says why


# ------------------------------------------------------------------ the plan and the approval

def company(tmp_path, script):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Academy", "industry_pack": "general", "language": "uz"}}, cat)
    cfg["departments"]["marketing"] = True
    cfg["people"] = [{"name": "Otabek", "telegram_id": OWNER, "owner": True}]
    folder = tmp_path / "client-demo"
    folder.mkdir()
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    told = []
    engine = Engine(org, ScriptedLLM(script), Store(), notifier=lambda to, text: told.append((to, text)), packages_path=[])
    return CompanyAPI(engine, folder, owner_chat=str(OWNER)), engine, told, plan


def test_youtube_is_smms_and_the_channel_comes_from_youtube(tmp_path):
    *_, plan = company(tmp_path, [])
    assert plan.connectors["video_channel"].connector == "youtube" and plan.connectors["video_channel"].mode == "mock"
    smm = set(plan.agents["marketing.smm"].tools)
    assert {"video_channel:upload_video", "video_channel:playlists", "video_channel:create_playlist",
            "video_channel:add_to_playlist", "video_channel:set_privacy", "video_channel:set_playlist_privacy", "video_channel:videos",
            "video_channel:delete_video", "video_channel:delete_playlist", "video_channel:remove_from_playlist"} <= smm
    others = {t for a, ra in plan.agents.items() if a != "marketing.smm" for t in ra.tools}
    assert not {t for t in others if t.startswith("video_channel:")}                      # only Zubayr publishes there


def test_an_upload_waits_for_a_person_and_runs_once_approved(tmp_path):
    upload = {"kind": "shorts", "title": "Biznesda 3 xato", "privacy": "public", "file": "20261117-101500-ab12cd-video.mp4",
              "playlist": "Sotuv"}
    api, engine, told, _ = company(tmp_path, [{"tool": "video_channel:upload_video", "input": upload}, "Tasdiqqa yubordim."])
    owner = api.person(telegram_id=OWNER)
    turn = api.ask("main", "Buni YouTube Shorts'ga public qilib, Sotuv pleylistiga qo'y", person=owner, agent="marketing.smm")
    assert turn.text == "Tasdiqqa yubordim."
    (to, text), = told
    assert to == str(OWNER) and "YouTube'ga yuklash (Shorts) — «Demo Academy» kanali: «Biznesda 3 xato»." in text
    assert "Ko'rinishi: Public (hamma ko'radi)." in text and "Pleylist: «Sotuv»." in text
    channel = engine.connector_tools["video_channel"]
    assert channel["videos"](limit=1)["videos"][0]["title"] != "Biznesda 3 xato"                # nothing yet
    waiting, = engine.store.pending_approvals()
    assert waiting["action"] == "video_channel:upload_video"
    out = api.decide("main", owner, waiting["id"], True)
    assert out.startswith(f"#{waiting['id']} tasdiqlandi.") and "YouTube Shorts'ga yuklandi: https://www.youtube.com/shorts/" in out and "«Sotuv» pleylistiga" in out
    assert channel["videos"](limit=1)["videos"][0]["title"] == "Biznesda 3 xato"
    with pytest.raises(FrontError):                                                       # it runs once
        api.decide("main", owner, waiting["id"], True)


def test_smm_does_each_channel_task_only_once_a_person_approves_it(tmp_path):
    """Every task of the channel asked of the SMM agent in turn: reading needs no one; a playlist made, a video and a
    Shorts uploaded, put into and taken out of a playlist, a video's and a playlist's visibility changed, the videos and
    the playlist deleted — each waits for a person, changes nothing until then, and runs once approved."""
    api, engine, told, _ = company(tmp_path, [])
    owner = api.person(telegram_id=OWNER)
    channel = engine.connector_tools["video_channel"]
    sent = "20261117-101500-ab12cd-video.mp4"

    def ask(tool, given, question):
        engine.llm.script += [{"tool": tool, "input": given}, "Tayyor."]
        assert api.ask("main", question, person=owner, agent="marketing.smm").text == "Tayyor."
        return engine.store.pending_approvals()

    def approve(tool, given, question, unchanged):
        waiting, = ask(tool, given, question)
        assert waiting["action"] == tool and unchanged()                                   # nothing on the agent's word
        out = api.decide("main", owner, waiting["id"], True)
        assert out.startswith(f"#{waiting['id']} tasdiqlandi."), out
        with pytest.raises(FrontError):                                                   # and it runs once
            api.decide("main", owner, waiting["id"], True)
        return out

    def titles():
        return [v["title"] for v in channel["videos"](limit=50)["videos"]]

    def privacy(vid):
        return next(v for v in channel["videos"](limit=50)["videos"] if v["id"] == vid)["privacy"]

    def playlists():
        return {p["title"]: p for p in channel["playlists"]()["playlists"]}

    assert not ask("video_channel:channel", {}, "YouTube kanal ulanganmi?")                 # reading: nobody is asked
    assert not ask("video_channel:playlists", {}, "Kanalda qaysi pleylistlar bor?")
    assert not ask("video_channel:videos", {"limit": 5}, "Oxirgi videolar qaysi?")
    approve("video_channel:create_playlist", {"title": "Sinov", "privacy": "private"},
            "Yangi private pleylist och: Sinov", lambda: "Sinov" not in playlists())
    assert playlists()["Sinov"]["privacy"] == "private"
    approve("video_channel:upload_video", {"kind": "video", "title": "Sinov video", "privacy": "private", "file": sent,
                                           "playlist": "Sinov"},
            "Buni oddiy video qilib, private, Sinov pleylistiga hozir yukla", lambda: "Sinov video" not in titles())
    video = next(v for v in channel["videos"](limit=50)["videos"] if v["title"] == "Sinov video")
    assert video["privacy"] == "private"
    approve("video_channel:upload_video", {"kind": "shorts", "title": "Sinov shorts", "privacy": "private", "file": sent},
            "Buni Shorts qilib, private, pleylistsiz hozir yukla", lambda: "Sinov shorts" not in titles())
    shorts = next(v for v in channel["videos"](limit=50)["videos"] if v["title"] == "Sinov shorts")
    approve("video_channel:add_to_playlist", {"video": shorts["link"], "playlist": "Sinov"},
            "Shorts'ni ham Sinov pleylistiga qo'sh", lambda: True)
    approve("video_channel:set_privacy", {"video": video["id"], "privacy": "unlisted"},
            "Sinov videoni unlisted qil", lambda: privacy(video["id"]) == "private")
    assert privacy(video["id"]) == "unlisted"
    approve("video_channel:set_playlist_privacy", {"playlist": "Sinov", "privacy": "public"},
            "Sinov pleylistini public qil", lambda: playlists()["Sinov"]["privacy"] == "private")
    assert playlists()["Sinov"]["privacy"] == "public" and privacy(video["id"]) == "unlisted"   # the video keeps its own
    approve("video_channel:remove_from_playlist", {"video": shorts["id"], "playlist": "Sinov"},
            "Shorts'ni Sinov pleylistidan olib tashla", lambda: True)
    assert "Sinov shorts" in titles()                                                      # it stays on the channel
    for v in (video, shorts):
        approve("video_channel:delete_video", {"video": v["id"]}, f"{v['title']} ni o'chir", lambda: v["title"] in titles())
    assert not {"Sinov video", "Sinov shorts"} & set(titles())
    approve("video_channel:delete_playlist", {"playlist": "Sinov"}, "Sinov pleylistini o'chir", lambda: "Sinov" in playlists())
    assert "Sinov" not in playlists()
    assert len(told) == 10                                                                # the owner was asked ten times
