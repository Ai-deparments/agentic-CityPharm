"""Gemini watching videos (study_video of the `video` capability, connector video-watch; docs/marketing.md → Watching videos): only
official sources — our own Instagram media through Meta's API, YouTube links through Gemini itself, files in the
company's videos/ folder; another account's video or another site is refused; an uploaded file is deleted after the
analysis; the cost comes from Gemini's token counts and counts in the day's budget; a daily limit holds; the marketing
agents who make and judge videos have the tool."""

from __future__ import annotations

import base64
import json
import types
from pathlib import Path

import httpx
import pytest

from agentco import contracts
from agentco.catalog import load_catalog
from agentco.runtime.connectors import load_python_tools

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"


@pytest.fixture(autouse=True)
def own_temp(monkeypatch, tmp_path):
    """Each test its own temporary folder: video-watch keeps downloads 6 h in agentco-video-cache there."""
    import tempfile
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
ANALYSIS = {"title": "Kuzgi aksiya", "summary": "Do'kon ichidan reels.", "duration_s": 24,
            "hook": {"shown": "Qo'l mahsulotni oladi", "on_screen_text": "Faqat 3 kun!", "said": "Ko'rdingizmi?",
                     "why_stop": "Savol va qizil yozuv"},
            "scenes": [{"start": "0:00", "end": "0:03", "shown": "Qo'l", "on_screen_text": "Faqat 3 kun!", "said": "Ko'rdingizmi?"}],
            "sound": {"music": "pop", "voice": "jonli", "mood": "quvnoq"}, "offer": "3 kun (0:16)", "cta": "Direct (0:20)",
            "rhythm": {"scenes": 1, "avg_scene_s": 3, "cuts_in_first_3s": 1}, "strengths": ["Savol bilan ochiladi"],
            "weaknesses": ["Narx yo'q"], "borrow": ["Birinchi soniyada savol"], "answer": "Ilgak — savol."}


def connector(monkeypatch, mode="real", **env):
    monkeypatch.setenv("VIDEO_WATCH_MODE", mode)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    tools = load_python_tools("video-watch", "tools.py", mode, MARKET)
    return tools["study_video"], tools["study_video"].__globals__


class FakeWeb:
    """Meta's Graph API, Meta's CDN and Gemini, answering from memory; every request kept."""

    def __init__(self, posts=None):
        self.requests, self.posts = [], posts if posts is not None else [
            {"id": "111", "media_type": "VIDEO", "permalink": "https://www.instagram.com/reel/OURS123/",
             "media_url": "https://scontent.cdninstagram.com/v/ours.mp4"}]
        self.router = 200                                   # what OpenRouter answers

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        if url == "https://openrouter.ai/api/v1/chat/completions":
            if self.router != 200:
                return httpx.Response(self.router, json={"error": {"message": "Insufficient credits", "code": self.router}})
            return httpx.Response(200, json={"choices": [{"message": {"content": "```json\n" + json.dumps(ANALYSIS) + "\n```"},
                                                          "finish_reason": "stop"}],
                                             "usage": {"prompt_tokens": 9122, "completion_tokens": 900, "cost": 0.0031}})
        if "graph.facebook.com" in url and url.split("?")[0].endswith("/media"):
            return httpx.Response(200, json={"data": self.posts, "paging": {}})
        if url.startswith("https://scontent.cdninstagram.com/"):
            return httpx.Response(200, content=b"\x00" * 1024)
        if "/upload/v1beta/files" in url:
            return httpx.Response(200, headers={"X-Goog-Upload-URL": "https://generativelanguage.googleapis.com/up/1"})
        if url.endswith("/up/1"):
            return httpx.Response(200, json={"file": {"name": "files/f1", "uri": "https://g/files/f1", "state": "ACTIVE",
                                                      "mimeType": "video/mp4"}})
        if ":generateContent" in url:
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(ANALYSIS)}]}}],
                                             "usageMetadata": {"promptTokenCount": 15800, "candidatesTokenCount": 1000}})
        if request.method == "DELETE":
            return httpx.Response(200, json={})
        return httpx.Response(404, json={"error": {"message": "not here"}})

    def install(self, g):
        real = httpx.Client
        g["httpx"] = types.SimpleNamespace(Client=lambda **kw: real(transport=httpx.MockTransport(self.handler), **kw),
                                           HTTPError=httpx.HTTPError, Response=httpx.Response)


def test_sources_are_ours_youtube_or_a_file_and_nothing_else(monkeypatch):
    _, g = connector(monkeypatch, "mock")
    source_of, VideoError = g["source_of"], g["VideoError"]
    assert source_of("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10") == ("youtube", "dQw4w9WgXcQ")
    assert source_of("https://youtu.be/dQw4w9WgXcQ") == ("youtube", "dQw4w9WgXcQ")
    assert source_of("https://www.youtube.com/shorts/dQw4w9WgXcQ") == ("youtube", "dQw4w9WgXcQ")
    assert source_of("https://www.instagram.com/reel/OURS123/?igsh=x") == ("instagram", "OURS123")
    assert source_of("https://www.instagram.com/p/ABC_-1/") == ("instagram", "ABC_-1")
    assert source_of("17895695668004550") == ("instagram", "id:17895695668004550")
    assert source_of("reklama.mp4") == ("file", "reklama.mp4")
    assert source_of("videos/reklama.mp4") == source_of("./videos/reklama.mp4") == ("file", "reklama.mp4")   # as people write it
    assert source_of("https://www.tiktok.com/@x/video/1?lang=uz") == ("tiktok", "https://www.tiktok.com/@x/video/1")
    for bad in ("https://example.com/v.mp4", "https://www.youtube.com/playlist?list=PL1", "../.env",
                "videos/../x.mp4", "videos/sub/x.mp4", "/etc/x.mp4", "notes.txt", ""):
        with pytest.raises(VideoError):
            source_of(bad)


def test_demo_mode_answers_the_contract_marked_demo_and_previews(monkeypatch):
    watch, _ = connector(monkeypatch, "mock")
    out = watch(source="https://www.instagram.com/reel/OURS123/", question="Ilgak qanday?")
    assert contracts.problems(contracts.tool("video", "study_video").returns, out) == []
    assert out["demo"] is True and out["answer"] == "(demo) Ilgak qanday?"
    assert watch(source="https://www.instagram.com/reel/OURS123/", dry_run=True)["preview"]
    assert "error" in watch(source="https://example.com/v.mp4")


def test_our_reel_is_fetched_from_metas_api_watched_once_and_its_upload_deleted(monkeypatch):
    watch, g = connector(monkeypatch, GEMINI_API_KEY="gkey-123", META_SYSTEM_USER_TOKEN="EAAB-meta",
                         META_IG_USER_ID="1789", COMPANY_LANGUAGE="uz")
    web = FakeWeb()
    web.install(g)
    preview = watch(source="https://www.instagram.com/reel/OURS123/", dry_run=True)
    assert preview["ok"] and preview["cost"] > 0 and not web.requests             # a dry run sends nothing
    out = watch(source="https://www.instagram.com/reel/OURS123/", question="Nega ulashishdi?")
    assert contracts.problems(contracts.tool("video", "study_video").returns, out) == []
    assert out["source"] == "instagram" and out["link"] == "https://www.instagram.com/reel/OURS123/"
    assert out["hook"]["on_screen_text"] == "Faqat 3 kun!" and out["answer"] == "Ilgak — savol."
    assert out["cost"] == round(15800 * 0.30 / 1e6 + 1000 * 2.50 / 1e6, 4) and "demo" not in out
    methods = [(r.method, str(r.url).split("?")[0]) for r in web.requests]
    assert ("DELETE", "https://generativelanguage.googleapis.com/v1beta/files/f1") in methods
    sent = json.loads(next(r for r in web.requests if ":generateContent" in str(r.url)).content)
    assert sent["contents"][0]["parts"][0]["fileData"]["fileUri"] == "https://g/files/f1"
    assert "Uzbek" in sent["systemInstruction"]["parts"][0]["text"] and "Nega ulashishdi?" in json.dumps(sent)


def test_a_competitors_reel_is_refused_and_a_youtube_link_goes_to_gemini_as_it_is(monkeypatch):
    watch, g = connector(monkeypatch, GEMINI_API_KEY="gkey-123", META_SYSTEM_USER_TOKEN="EAAB-meta", META_IG_USER_ID="1789")
    web = FakeWeb()
    web.install(g)
    refused = watch(source="https://www.instagram.com/reel/THEIRS9/")
    assert "not one of the company's own" in refused["error"] and "EAAB-meta" not in json.dumps(refused)
    assert not any(":generateContent" in str(r.url) for r in web.requests)
    web.requests.clear()
    out = watch(source="https://youtu.be/dQw4w9WgXcQ?si=abc")
    assert out["source"] == "youtube" and out["link"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert not any("upload" in str(r.url) or "graph." in str(r.url) for r in web.requests)
    sent = json.loads(next(r for r in web.requests if ":generateContent" in str(r.url)).content)
    assert sent["contents"][0]["parts"][0]["fileData"]["fileUri"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


class FakeYDL:
    """yt_dlp.YoutubeDL, faked: writes a small clip where it is told; a URL with LOGIN fails as Instagram does."""
    seen = []

    def __init__(self, opts):
        self.opts = opts
        FakeYDL.seen.append(opts)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=True):
        if "LOGIN" in url:
            raise RuntimeError("ERROR: [Instagram] LOGIN: Requested content is not available, rate-limit reached or "
                               "login required. Use --cookies, --cookies-from-browser")
        Path(self.opts["outtmpl"].replace("%(ext)s", "mp4")).write_bytes(b"\x00" * 512)
        return {"title": "Rival reel", "duration": 21, "uploader": "rival_one", "webpage_url": url}


def fake_ytdlp(monkeypatch):
    import sys
    FakeYDL.seen.clear()
    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(
        YoutubeDL=FakeYDL, utils=types.SimpleNamespace(match_filter_func=lambda text: text)))


def test_a_competitors_reel_is_downloaded_with_yt_dlp_only_where_the_company_switched_it_on(monkeypatch, tmp_path):
    watch, g = connector(monkeypatch, GEMINI_API_KEY="gkey-123", META_SYSTEM_USER_TOKEN="EAAB-meta",
                         META_IG_USER_ID="1789", COMPANY_DIR=str(tmp_path))
    web = FakeWeb()
    web.install(g)
    fake_ytdlp(monkeypatch)
    monkeypatch.delenv("VIDEO_YTDLP", raising=False)
    assert "VIDEO_YTDLP" in watch(source="https://www.instagram.com/reel/THEIRS9/")["error"]   # off by default
    assert FakeYDL.seen == []
    monkeypatch.setenv("VIDEO_YTDLP", "on")
    out = watch(source="https://www.instagram.com/reel/THEIRS9/?igsh=x", question="Ilgak qanday?")
    assert contracts.problems(contracts.tool("video", "study_video").returns, out) == []
    assert (out["source"], out["via"], out["account"]) == ("instagram", "yt-dlp", "rival_one")
    assert out["link"] == "https://www.instagram.com/p/THEIRS9/" and out["hook"]["on_screen_text"] == "Faqat 3 kun!"
    opts = FakeYDL.seen[-1]
    assert opts["noplaylist"] and opts["max_filesize"] == 300 * 1024 * 1024 and "cookiefile" not in opts
    temp = Path(opts["outtmpl"]).parent
    assert not temp.exists()                                                   # the download is gone
    methods = [(r.method, str(r.url).split("?")[0]) for r in web.requests]
    assert ("DELETE", "https://generativelanguage.googleapis.com/v1beta/files/f1") in methods   # and Gemini's copy
    ours = watch(source="https://www.instagram.com/reel/OURS123/")             # ours still through Meta's API
    assert "via" not in ours and len(FakeYDL.seen) == 1


def test_yt_dlp_uses_only_the_companys_own_cookies_file_and_says_plainly_when_instagram_wants_a_login(monkeypatch, tmp_path):
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets" / "ig-cookies.txt").write_text("# Netscape HTTP Cookie File\n")
    (tmp_path.parent / "elsewhere.txt").write_text("x")
    watch, g = connector(monkeypatch, GEMINI_API_KEY="gkey-123", COMPANY_DIR=str(tmp_path), VIDEO_YTDLP="on")
    for k in ("META_BRANDS", "META_IG_USER_ID", "META_SYSTEM_USER_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    web = FakeWeb()
    web.install(g)
    fake_ytdlp(monkeypatch)
    monkeypatch.setenv("VIDEO_YTDLP_COOKIES", "../elsewhere.txt")
    assert "inside the company's folder" in watch(source="https://www.instagram.com/p/ABC1/")["error"]
    monkeypatch.setenv("VIDEO_YTDLP_COOKIES", "secrets/ig-cookies.txt")
    out = watch(source="https://www.instagram.com/p/ABC1/")                    # no account connected: yt-dlp too
    assert out["via"] == "yt-dlp" and FakeYDL.seen[-1]["cookiefile"] == str((tmp_path / "secrets" / "ig-cookies.txt").resolve())
    refused = watch(source="https://www.instagram.com/reel/LOGIN1/")
    assert "signed-in session" in refused["error"] and "VIDEO_YTDLP_COOKIES" in refused["error"]
    assert "Netscape" not in json.dumps(refused)
    assert "connected" in watch(source="17895695668004550")["error"]          # a bare media id: Meta's API only


def test_a_file_only_from_videos_the_key_is_needed_and_the_daily_limit_holds(monkeypatch, tmp_path):
    (tmp_path / "videos").mkdir()
    (tmp_path / "videos" / "reklama.mp4").write_bytes(b"\x00" * 2048)
    (tmp_path / "secret.mp4").write_bytes(b"\x00")
    watch, g = connector(monkeypatch, COMPANY_DIR=str(tmp_path), GEMINI_VIDEO_DAILY_LIMIT="1")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    missing = watch(source="reklama.mp4")["error"]
    assert "GEMINI_API_KEY" in missing and "OPENROUTER_API_KEY" in missing and "watch_video" in missing
    monkeypatch.setenv("GEMINI_API_KEY", "gkey-123")
    web = FakeWeb()
    web.install(g)
    assert "no secret.mp4 in the company's videos/" in watch(source="secret.mp4")["error"]   # never the folder itself
    assert watch(source="reklama.mp4")["source"] == "file"
    assert "limit of 1 videos" in watch(source="reklama.mp4")["error"]


def test_without_a_gemini_key_gemini_watches_through_the_companys_openrouter_key(monkeypatch):
    """The owner, 2026-11-26: «study_videoga openrouter bor o'shani ishlatib ko'rgin» — a client has no Gemini key,
    but the OpenRouter key its voice messages use. The same Gemini model through OpenRouter: the video inline, a YouTube
    link as it is, the same analysis, the cost OpenRouter reports; Gemini's own key, where there is one, still first."""
    watch, g = connector(monkeypatch, OPENROUTER_API_KEY="or-key-123", META_SYSTEM_USER_TOKEN="EAAB-meta",
                         META_IG_USER_ID="1789", COMPANY_LANGUAGE="uz")
    for k in ("GEMINI_API_KEY", "GEMINI_VIDEO_MODEL", "OPENROUTER_VIDEO_MODEL", "META_BRANDS"):
        monkeypatch.delenv(k, raising=False)
    web = FakeWeb()
    web.install(g)
    preview = watch(source="https://www.instagram.com/reel/OURS123/", dry_run=True)
    assert "google/gemini-3.5-flash-lite, OpenRouter" in preview["preview"] and not web.requests
    out = watch(source="https://www.instagram.com/reel/OURS123/", question="Nega ulashishdi?")
    assert contracts.problems(contracts.tool("video", "study_video").returns, out) == []
    assert out["hook"]["on_screen_text"] == "Faqat 3 kun!" and out["answer"] == "Ilgak — savol."   # a fenced JSON read
    assert out["model"] == "google/gemini-3.5-flash-lite, OpenRouter" and out["cost"] == 0.0031
    call = next(r for r in web.requests if "openrouter.ai" in str(r.url))
    sent = json.loads(call.content)
    video = sent["messages"][1]["content"][0]
    assert call.headers["Authorization"] == "Bearer or-key-123" and sent["model"] == "google/gemini-3.5-flash-lite"
    assert video == {"type": "video_url", "video_url": {"url": "data:video/mp4;base64," + base64.b64encode(b"\x00" * 1024).decode()}}
    assert sent["response_format"]["json_schema"]["schema"]["properties"]["hook"]["type"] == "object"
    assert "Uzbek" in sent["messages"][0]["content"] and "Nega ulashishdi?" in json.dumps(sent)
    assert not any("googleapis.com" in str(r.url) for r in web.requests)                # nothing to Google's own API
    assert "or-key-123" not in json.dumps(out)
    web.requests.clear()
    youtube = watch(source="https://youtu.be/dQw4w9WgXcQ")
    sent = json.loads(next(r for r in web.requests if "openrouter.ai" in str(r.url)).content)
    assert youtube["ok"] and sent["messages"][1]["content"][0]["video_url"]["url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    web.router = 402
    assert "balance has run out" in watch(source="https://youtu.be/dQw4w9WgXcQ")["error"]
    web.router = 401
    refused = watch(source="https://youtu.be/dQw4w9WgXcQ")["error"]
    assert "OPENROUTER_API_KEY" in refused and "or-key-123" not in refused
    web.router = 200
    monkeypatch.setenv("GEMINI_API_KEY", "gkey-123")                                    # Gemini's own key first
    web.requests.clear()
    assert watch(source="https://youtu.be/dQw4w9WgXcQ")["model"] == "gemini-3.5-flash-lite"
    assert not any("openrouter.ai" in str(r.url) for r in web.requests)


def test_the_agents_who_make_and_judge_videos_have_the_tool_and_it_runs_within_the_budget(tmp_path):
    from test_seller_desk import company
    cat = load_catalog(MARKET)
    holders = {f"{d.id}.{a.id}" for d in cat.departments.values() for a in d.agents if "video:watch_video" in a.tools}
    assert holders == {"marketing.analytics", "marketing.smm", "marketing.montage", "marketing.ads",
                       "marketing.seller",                                 # the seller: a post or reel a customer sends
                       "marketing.head"}                                   # the CMO: what it is shown (2026-11-18)
    _, engine, llm = company(tmp_path, [{"tool": "video:watch_video", "input": {"source": "https://www.instagram.com/reel/OURS123/"}},
                                        "Ilgak: birinchi soniyada savol."])
    turn = engine.run("marketing.smm", "Eng yaxshi reelsimiz nega ishladi?")
    assert "video__watch_video" in llm.calls[0]["tools"] and turn.text.startswith("Ilgak")
    row = next(r for r in engine.store.audit_rows(30) if r["kind"] == "tool")
    detail = json.loads(row["detail"]) if isinstance(row["detail"], str) else row["detail"]
    assert detail["name"] == "video__watch_video" and detail.get("demo") is True
