"""The agent watches a video itself (watch_video, connector video-watch; docs/marketing.md → Watching videos): the video
is downloaded here, its frames go to the model as pictures with the answer (never kept: not in the audit, the evidence
or the conversation), with the speech and the deep breakdown measured here; both model backends show the pictures."""

from __future__ import annotations

import base64
import json
import subprocess
from pathlib import Path

import pytest

from agentco import contracts
from agentco.runtime import llm as llm_module
from agentco.runtime.connectors import load_python_tools
from agentco.runtime.engine import MAX_PICTURES, picture_blocks, take_pictures

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"


@pytest.fixture(autouse=True)
def own_temp(monkeypatch, tmp_path):
    """Each test its own temporary folder: the connector keeps downloads 6 h in agentco-video-cache there, and a post
    an earlier run already watched would be served from it instead of downloaded."""
    import tempfile
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))


def connector(monkeypatch, mode="real", **env):
    monkeypatch.setenv("VIDEO_WATCH_MODE", mode)
    for k in ("OPENROUTER_API_KEY", "GROQ_API_KEY", "ELEVENLABS_API_KEY", "META_BRANDS", "META_IG_USER_ID",
              "META_SYSTEM_USER_TOKEN", "VIDEO_YTDLP"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    tools = load_python_tools("video-watch", "tools.py", mode, MARKET)
    return tools["watch_video"], tools["watch_video"].__globals__


def clip(folder: Path, name: str = "clip.mp4") -> Path:
    """Six seconds in three shots (two cuts, at 2 and 4 s: textured patterns, as real footage is; ffmpeg's scene score
    sees no cut between two flat colours), a tone under it all."""
    (folder / "videos").mkdir(exist_ok=True)
    out = folder / "videos" / name
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x240:d=2:r=25",
                    "-f", "lavfi", "-i", "mandelbrot=s=320x240:r=25,trim=duration=2",
                    "-f", "lavfi", "-i", "smptebars=s=320x240:d=2:r=25",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-filter_complex", "[0][1][2]concat=n=3:v=1:a=0[v]",
                    "-map", "[v]", "-map", "3:a", "-shortest", "-pix_fmt", "yuv420p", "-y", str(out)], check=True,
                   capture_output=True, timeout=120)
    return out


def test_a_video_is_watched_here_its_frames_go_as_pictures_with_the_deep_breakdown(monkeypatch, tmp_path):
    clip(tmp_path)
    watch, _ = connector(monkeypatch, COMPANY_DIR=str(tmp_path), COMPANY_LANGUAGE="uz")
    preview = watch(source="clip.mp4", dry_run=True)
    assert preview["ok"] and preview["cost"] == 0.0 and "shu yerda ko'riladi" in preview["preview"]   # no speech key
    out = watch(source="clip.mp4")
    assert contracts.problems(contracts.tool("video", "watch_video").returns, out) == []
    assert (out["source"], out["via"]) == ("file", "file") and out["duration_s"] == pytest.approx(6.0, abs=0.2)
    assert len(out["frames"]) >= 4 and out["frames"][0]["time"] == "0:00.3"           # dense on the hook
    assert "speech service" in out["transcript_note"]                                    # no key: said, not faked
    a = out["analysis"]
    assert a["mode"] == "deep" and a["shots"]["count"] == 3 and a["shots"]["cuts_in_first_3s"] == 1
    assert a["audio"]["music"]["present"] in (True, False) and "legend" in a
    labels = [p["label"] for p in out["_images"]]
    assert labels[0].startswith("frames #1–#") and any("each shot" in x for x in labels)
    assert all(base64.b64decode(p["data"])[:2] == b"\xff\xd8" for p in out["_images"])   # JPEG pictures
    text = json.dumps({k: v for k, v in out.items() if k != "_images"})
    assert "/tmp" not in text and "contact_sheet" not in text                            # no server paths
    assert not list(Path("/tmp").glob("agentco-watch-*"))                                # its work folder is gone


def test_a_part_frame_by_frame_and_a_source_it_may_not_download(monkeypatch, tmp_path):
    clip(tmp_path)
    watch, _ = connector(monkeypatch, COMPANY_DIR=str(tmp_path))
    out = watch(source="clip.mp4", start="0", end="3", fps=2, analysis="basic")
    assert out["span"] == "0:00:00–0:00:03" and out["frames_note"].startswith("2 frames a second")
    assert len(out["frames"]) == 6 and "analysis" not in out
    refused = watch(source="https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert "VIDEO_YTDLP" in refused["error"] and "study_video" in refused["error"]       # downloads off by default
    assert "VIDEO_YTDLP" in watch(source="https://www.tiktok.com/@x/video/123")["error"]
    assert "not a video or picture file" in watch(source="notes.txt")["error"]


def fake_ytdlp(monkeypatch, g, entries, video: Path):
    """yt-dlp, faked as Instagram answers it: the post's information first (a carousel's slides; a picture has no
    formats), then each video slide downloaded on its own; pictures fetched from their thumbnails (made here)."""
    import sys
    import types
    from PIL import Image
    seen = []

    class YDL:
        def __init__(self, opts):
            self.opts = opts
            seen.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=True):
            assert download is False and self.opts["ignore_no_formats_error"]
            if len(entries) == 1:
                return {**entries[0], "uploader": "rival_one", "like_count": 340, "comment_count": 9}
            return {"_type": "playlist", "entries": entries, "uploader": "rival_one", "like_count": 340,
                    "comment_count": 9, "description": "Atirni qayerga sepish kerak", "playlist_count": len(entries)}

        def process_ie_result(self, entry, download=True):
            Path(self.opts["outtmpl"].replace("%(ext)s", "mp4")).write_bytes(video.read_bytes())

    def fetch(url, path, limit=0):
        Image.new("RGB", (1080, 1350), (200, 30 * int(url[-1]), 90)).save(path, quality=80)
        return path
    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=YDL))
    g["_fetch"] = fetch
    return seen


def picture(n):
    return {"id": f"p{n}", "thumbnail": f"https://cdn.example/slide{n % 10}", "formats": []}


def test_a_competitors_carousel_comes_slide_by_slide_with_its_video_slides_watched(monkeypatch, tmp_path):
    video = clip(tmp_path)
    watch, g = connector(monkeypatch, COMPANY_DIR=str(tmp_path), VIDEO_YTDLP="on")
    entries = [picture(1), {"id": "v2", "formats": [{"format_id": "1"}], "duration": 6}, picture(3)]
    seen = fake_ytdlp(monkeypatch, g, entries, video)
    out = watch(source="https://www.instagram.com/p/RIVAL01/")
    assert (out["via"], out["kind"], out["metadata"]["likes"], out["metadata"]["account"]) == ("yt-dlp", "carousel", 340, "rival_one")
    assert [s["type"] for s in out["slides"]] == ["image", "video", "image"]
    assert out["slides"][1]["analysis"]["shots"]["count"] == 3 and len(out["slides"][1]["frames"]) >= 7
    labels = [p["label"] for p in out["_images"]]
    assert labels[:2] == ["slide 1 (picture)", "slide 3 (picture)"] and labels[2].startswith("slide 2 (video): frames #1–#")
    assert "colours by slide" in labels and labels.index("colours by slide") > 2      # extras after the essentials
    assert seen[1]["outtmpl"].endswith("slide_02.%(ext)s") and seen[1]["format_sort"] == ["res:720"]


@pytest.mark.skipif(not hasattr(__import__("os"), "getuid"), reason="owners of folders are a POSIX thing")
def test_a_download_folder_another_user_made_never_stops_a_video(monkeypatch, tmp_path):
    """a client's server, 2026-11-21 to 25: every watch_video failed with «permission denied» (279 of 279 on the
    25th) — the one shared agentco-video-cache in /tmp had been made by another user. Each user has its own now; one
    that is not ours (open to others, or another owner's under our name) is passed by for a folder of this process's
    own, so a video is watched with the permissions the server already gives."""
    import os
    import tempfile
    video = clip(tmp_path)
    watch, g = connector(monkeypatch, COMPANY_DIR=str(tmp_path), VIDEO_YTDLP="on")
    reel = [{"id": "v1", "formats": [{"format_id": "1"}], "duration": 6}]
    fake_ytdlp(monkeypatch, g, reel, video)
    temp = Path(tempfile.gettempdir())
    old = temp / "agentco-video-cache"
    old.mkdir(mode=0o500)                                    # the old shared folder, not ours to write: never used
    out = watch(source="https://www.instagram.com/reel/RIVALR1/", analysis="basic")
    assert out.get("ok"), out
    mine = temp / f"agentco-video-cache-{os.getuid()}"
    assert len(list(mine.iterdir())) == 1 and not list(old.iterdir()) and (mine.stat().st_mode & 0o777) == 0o700
    os.chmod(mine, 0o777)                                    # opened to everyone: no longer trusted
    out = watch(source="https://www.instagram.com/reel/RIVALR2/", analysis="basic")
    assert out.get("ok"), out
    own = g["_own_cache"]
    assert own is not None and own != mine and len(list(mine.iterdir())) == 1 and len(list(own.iterdir())) == 1
    monkeypatch.setattr(os, "getuid", lambda: 4242)          # a folder under our name that another user made
    (temp / "agentco-video-cache-4242").mkdir(mode=0o700)
    g["_own_cache"] = None
    fake_ytdlp(monkeypatch, g, reel, video)
    out = watch(source="https://www.instagram.com/reel/RIVALR3/", analysis="basic")
    assert out.get("ok") and not list((temp / "agentco-video-cache-4242").iterdir()), out
    g["_cache_root"] = lambda: (_ for _ in ()).throw(PermissionError(13, "Permission denied"))
    out = watch(source="https://www.instagram.com/reel/RIVALR4/")
    assert "could not be saved on the server" in out["error"] and "Permission denied" in out["error"]   # said, not raised


def test_a_video_for_openrouter_goes_inline_as_an_mp4_within_the_size(monkeypatch, tmp_path):
    """study_video through OpenRouter sends the video inside the request: an mp4 within the size goes as it is,
    another container or a larger one is made an mp4 within OPENROUTER_VIDEO_MAX_MB (at most 480 lines), and one too
    long to fit is refused in words that say what to do instead."""
    video = clip(tmp_path)
    _, g = connector(monkeypatch, COMPANY_DIR=str(tmp_path))
    inline, VideoError = g["_inline"], g["VideoError"]
    work = tmp_path / "work"
    work.mkdir()
    assert inline(video, str(work)) == video                                          # an mp4 within 15 MB: as it is
    mov = tmp_path / "videos" / "clip.mov"
    mov.write_bytes(video.read_bytes())
    made = inline(mov, str(work))
    assert made.suffix == ".mp4" and made != mov
    monkeypatch.setenv("OPENROUTER_VIDEO_MAX_MB", "0.3")
    big = tmp_path / "videos" / "big.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:d=6:r=30", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=6", "-c:v", "libx264", "-b:v", "4000k", "-pix_fmt", "yuv420p",
                    "-shortest", "-y", str(big)], check=True, capture_output=True, timeout=120)
    assert big.stat().st_size > 0.3 * 1024 * 1024
    small = inline(big, str(work))
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                       "stream=height", "-of", "json", str(small)], capture_output=True, text=True).stdout)
    assert small.stat().st_size <= 0.3 * 1024 * 1024 and probe["streams"][0]["height"] <= 480
    g["_seconds"] = lambda path: 4000.0                                                # far too long for the size
    with pytest.raises(VideoError, match="too long to send through OpenRouter"):
        inline(big, str(work))


def test_a_long_carousel_is_six_slides_to_a_picture_and_a_photo_post_is_its_picture(monkeypatch, tmp_path):
    video = clip(tmp_path)
    watch, g = connector(monkeypatch, COMPANY_DIR=str(tmp_path), VIDEO_YTDLP="on")
    fake_ytdlp(monkeypatch, g, [picture(n) for n in range(1, 11)], video)
    out = watch(source="https://www.instagram.com/p/RIVAL10/", analysis="basic")
    assert [p["label"] for p in out["_images"]] == ["slides 1–6 (pictures)", "slides 7–10 (pictures)"]
    fake_ytdlp(monkeypatch, g, [picture(4)], video)
    photo = watch(source="https://www.instagram.com/p/RIVALPH/")
    assert photo["kind"] == "photo" and [p["label"] for p in photo["_images"]][0] == "slide 1 (picture)"


def test_a_picture_sent_in_a_chat_is_looked_at_as_it_is_and_a_big_one_made_smaller(monkeypatch, tmp_path):
    """The owner, 2026-11-18 («rasm screenshotlarni ham ko'rsin agent»): a photo or a screenshot someone sent is kept in
    the studio's inbox; watch_video opens it there (and in videos/) as one picture, a big one as a smaller JPEG."""
    from PIL import Image
    inbox = tmp_path / "video" / "inbox"
    inbox.mkdir(parents=True)
    Image.new("RGB", (400, 800), (20, 120, 200)).save(inbox / "20261118-040909-50f565-photo.jpg")
    Image.effect_noise((2600, 2600), 90).convert("RGB").save(inbox / "big.png")
    watch, g = connector(monkeypatch, COMPANY_DIR=str(tmp_path))
    out = watch(source="20261118-040909-50f565-photo.jpg", analysis="basic")
    assert contracts.problems(contracts.tool("video", "watch_video").returns, out) == []
    assert (out["via"], out["kind"]) == ("file", "picture") and [p["label"] for p in out["_images"]] == ["slide 1 (picture)"]
    assert out["_images"][0]["media_type"] == "image/jpeg"
    assert watch(source="video/inbox/20261118-040909-50f565-photo.jpg", analysis="basic")["kind"] == "picture"
    assert (inbox / "big.png").stat().st_size > g["PICTURE_MAX_BYTES"]
    big = watch(source="big.png", analysis="basic")["_images"][0]
    small = base64.b64decode(big["data"])
    assert big["media_type"] == "image/jpeg" and small[:2] == b"\xff\xd8" and len(small) < g["PICTURE_MAX_BYTES"]
    import io
    assert max(Image.open(io.BytesIO(small)).size) <= g["PICTURE_MAX_SIDE"]
    assert "not a video or picture" in watch(source="../company.yaml")["error"]
    assert "not a video or picture" in watch(source="video/inbox/../x.jpg")["error"]
    assert "no x.jpg" in watch(source="x.jpg")["error"].replace("there is ", "")


def test_demo_mode_answers_the_contract_without_pictures(monkeypatch):
    watch, _ = connector(monkeypatch, "mock")
    out = watch(source="https://www.instagram.com/reel/OURS123/")
    assert out["demo"] is True and "_images" not in out
    assert contracts.problems(contracts.tool("video", "watch_video").returns, out) == []


def test_a_tools_pictures_are_taken_out_of_its_answer_within_limits():
    one = {"label": "frames #1–#12", "media_type": "image/jpeg", "data": "AAAA"}
    out = {"ok": True, "_images": [one] * (MAX_PICTURES + 2) + [{"media_type": "text/html", "data": "x"}]}
    pictures = take_pictures(out)
    assert len(pictures) == MAX_PICTURES and "_images" not in out
    assert "3 picture(s) not shown" in out["pictures_left_out"] and out["pictures_shown"][0] == "frames #1–#12"
    blocks = picture_blocks("{}", pictures[:1])
    assert [b["type"] for b in blocks] == ["text", "text", "image"] and blocks[2]["source"]["data"] == "AAAA"
    assert take_pictures({"ok": True}) == [] and take_pictures("text") == []


def test_the_engine_shows_the_pictures_to_the_model_and_keeps_none_of_them(tmp_path):
    from test_seller_desk import company
    _, engine, llm = company(tmp_path, [{"tool": "video:watch_video", "input": {"source": "clip.mp4"}},
                                        "Ilgak: qizil fon, 1-soniyada kesim."])
    data = base64.b64encode(b"\xff\xd8 a sheet").decode()

    def fake(source, dry_run=False, **kw):
        if dry_run:
            return {"ok": True, "preview": "Watches the file here.", "cost": 0.0}
        return {"ok": True, "source": "file", "frames": [{"n": 1, "time": "0:00.3"}], "cost": 0.0,
                "_images": [{"label": "frames #1–#1 (0:00.3–0:00.3)", "media_type": "image/jpeg", "data": data}]}
    engine.connector_tools["video"]["watch_video"] = fake
    turn = engine.run("marketing.smm", "Bu reelsning ilgagi qanday?")
    assert turn.text.startswith("Ilgak")
    result = next(b for b in llm.calls[1]["messages"][-1]["content"] if b.get("type") == "tool_result")
    assert [b["type"] for b in result["content"]] == ["text", "text", "image"]
    assert result["content"][2]["source"]["data"] == data and "pictures_shown" in result["content"][0]["text"]
    row = next(r for r in engine.store.audit_rows(30) if r["kind"] == "tool")
    detail = json.loads(row["detail"]) if isinstance(row["detail"], str) else row["detail"]
    assert detail["pictures"] == 1
    assert data not in json.dumps([dict(r) for r in engine.store.audit_rows(50)], default=str)


def test_the_subscription_bridge_sends_the_pictures_as_one_stream_json_message(monkeypatch):
    sent = {}

    class Proc:
        def __init__(self, cmd, **kw):
            sent["cmd"] = cmd
            self.stdin = self
            self.stdout = iter([json.dumps({"type": "result", "structured_output": {"answer": "Qizil fon."},
                                            "usage": {"input_tokens": 10, "output_tokens": 5}}) + "\n"])
            self.buffer = []

        def write(self, text):
            sent["stdin"] = text

        def close(self):
            pass

        def wait(self):
            return 0

        def kill(self):
            pass
    monkeypatch.setattr(llm_module, "find_claude", lambda binary=None: "claude")
    monkeypatch.setattr(llm_module.subprocess, "Popen", Proc)
    pictures = picture_blocks('{"ok": true}', [{"label": "frames #1–#4", "media_type": "image/jpeg", "data": "QUJD"}])
    messages = [{"role": "user", "content": "Ilgak qanday?"},
                {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "video__watch_video",
                                                   "input": {"source": "clip.mp4"}}]},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": pictures}]}]
    reply = llm_module.ClaudeCodeLLM().complete("m", "T2", [{"type": "text", "text": "sys"}], messages, [])
    assert reply.text == "Qizil fon."
    assert sent["cmd"][sent["cmd"].index("--input-format") + 1] == "stream-json"
    message = json.loads(sent["stdin"])
    content = message["message"]["content"]
    assert message["type"] == "user" and content[0]["type"] == "text" and "QUJD" not in content[0]["text"]
    assert "[picture 1: frames #1–#4]" in content[0]["text"]                       # the transcript names it
    assert content[-1] == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}}
    sent.clear()
    llm_module.ClaudeCodeLLM().complete("m", "T2", [{"type": "text", "text": "sys"}], messages[:1], [])
    assert "--input-format" not in sent["cmd"] and not sent["stdin"].startswith("{")   # no pictures: plain text, as before


@pytest.mark.parametrize("name", ["deep.py", "sound.py", "watch.py"])
def test_the_ported_modules_name_no_paid_service_or_the_old_team_paths(name):
    text = (MARKET / "connectors" / "video-watch" / name).read_text(encoding="utf-8")
    assert "apify" not in text.lower() and "/opt/data" not in text and "hermes" not in text.lower()


@pytest.mark.parametrize("named", ["soflab", "SOF LAB", "@soflab.uz", "Bahor"])
def test_our_own_post_is_found_by_the_brands_key_name_or_username(monkeypatch, named):
    """META_BRANDS names a brand three ways (key, name, Instagram username), as the instagram connector takes it: the
    agent's brand="soflab" for a brand named "SOF LAB" was refused as "no Instagram account connected"."""
    brands = {"soflab": {"name": "SOF LAB", "instagram": "soflab.uz", "ig_user_id": "111", "ig_token": "TOK_BB"},
              "bahor": {"name": "Bahor", "instagram": "bahor_official_uzb", "ig_user_id": "222",
                           "ig_token": "TOK_LK"}}
    _, g = connector(monkeypatch, META_BRANDS=json.dumps(brands), TOK_BB="EAA-bb", TOK_LK="EAA-lk")
    asked = []
    monkeypatch.setitem(g, "_graph", lambda token, path, params=None: asked.append(token) or {"id": path})
    found = g["_our_media"]("id:999", brand=named)
    assert found["id"] == "999"
    assert asked == ["EAA-lk" if named == "Bahor" else "EAA-bb"]


def test_an_unknown_brand_is_named_with_the_brands_there_are(monkeypatch):
    brands = {"soflab": {"name": "SOF LAB", "ig_user_id": "111", "ig_token": "TOK_BB"}}
    _, g = connector(monkeypatch, META_BRANDS=json.dumps(brands), TOK_BB="EAA-bb")
    with pytest.raises(g["NotOurs"], match="SOF LAB"):
        g["_our_media"]("id:999", brand="zarin")
