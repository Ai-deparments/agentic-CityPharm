"""Posting on Instagram what a person sent in the chat (social:publish_post, connector instagram/files.py): a reel, a story, a
photo and a carousel from the files' names — a video straight to Meta (the resumable upload), a picture as a JPEG on the
company's own Higgsfield storage — and who takes the file, the buttons and the agents' words. Meta and Higgsfield are fakes."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest

from agentco.catalog import load_catalog
from agentco.runtime.connectors import load_python_tools

MARKET = Path(__file__).resolve().parent.parent / "marketplace"
TOKEN = "EAAsecret123"
VIDEO, PHOTO = "20261130-170401-a1b2c3-video.mp4", "20261130-170402-a1b2c4-photo.jpg"
MP4 = b"\0\0\0\x18ftypmp42" + b"v" * 5000
needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg is not installed")


class Reply:
    def __init__(self, body, status=200):
        self.status_code, self._body = status, body
        self.content = json.dumps(body).encode()
        self.text = self.content.decode()
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._body


class Meta:
    """The Graph API's publishing calls and the resumable upload's address."""

    def __init__(self):
        self.calls, self.sent, self.refuse, self.ready, self.n = [], [], None, "FINISHED", 0
        self.uri = "https://rupload.facebook.com/ig-api-upload/v25.0/"

    def get(self, url, params=None, timeout=None, **kw):
        path = url.split("/v25.0/", 1)[1]
        self.calls.append(("GET", path, dict(params or {})))
        if path == "1789":
            return Reply({"username": "demo_academy"})
        return Reply({"status_code": self.ready} if (params or {}).get("fields") == "status_code"
                     else {"permalink": "https://instagram.com/reel/NEW/"})

    def post(self, url, data=None, headers=None, content=None, timeout=None, **kw):
        if url.startswith("https://rupload"):
            body = b"".join(content)
            self.sent.append((url, headers, body))
            return Reply({"debug_info": {"message": f"too short {TOKEN}"}}, 400) if self.refuse else Reply({"success": True})
        path = url.split("/v25.0/", 1)[1]
        self.calls.append(("POST", path, dict(data or {})))
        self.n += 1
        out = {"id": f"c{self.n}"}
        if (data or {}).get("upload_type") == "resumable":
            out["uri"] = self.uri + f"c{self.n}"
        return Reply(out)

    def made(self):
        return [p for m, path, p in self.calls if (m, path) == ("POST", "1789/media")]


@pytest.fixture
def chat(tmp_path, monkeypatch):
    """The company's folder with what was sent in the chat (the studio's inbox), and the real connector."""
    meta = Meta()
    monkeypatch.setattr(httpx, "get", meta.get)
    monkeypatch.setattr(httpx, "post", meta.post)
    for k in ("META_BRANDS", "META_API_VERSION", "HIGGSFIELD_MCP_REFRESH_TOKEN", "HIGGSFIELD_KEY_ID", "HIGGSFIELD_KEY_SECRET",
              "HF_CREDENTIALS"):
        monkeypatch.delenv(k, raising=False)
    for k, v in {"META_SYSTEM_USER_TOKEN": TOKEN, "META_IG_USER_ID": "1789", "COMPANY_LANGUAGE": "uz", "COMPANY_DIR": str(tmp_path)}.items():
        monkeypatch.setenv(k, v)
    inbox = tmp_path / "video" / "inbox"
    inbox.mkdir(parents=True)
    (inbox / VIDEO).write_bytes(MP4)
    picture(inbox / PHOTO, (1200, 1200))
    ig = load_python_tools("instagram", "tools.py", "real", MARKET)
    files = ig.module.files
    links = []
    monkeypatch.setattr(files, "public_link", lambda path, kind: links.append((path.name, kind, path.read_bytes()))
                        or f"https://cdn.example/{len(links)}.jpg")
    monkeypatch.setattr(files, "can_link", lambda: True)
    monkeypatch.setattr(files, "_probe", lambda path: {"duration": 23.4, "width": 1080.0, "height": 1920.0})
    meta.ig, meta.files, meta.links, meta.inbox = ig, files, links, inbox
    return meta


def picture(path, size, colour=(200, 30, 30), mode="RGB", fmt="JPEG"):
    from PIL import Image
    Image.new(mode, size, colour).save(path, fmt)
    return path


def test_a_video_sent_in_the_chat_goes_to_reels_straight_from_the_file_once_approved(chat):
    dry = chat.ig["publish_post"]("reel", VIDEO, "Salom #biznes", dry_run=True)
    assert dry["ok"] and VIDEO in dry["preview"] and "1080×1920, 23 s" in dry["preview"] and "@demo_academy ga reels" in dry["preview"]
    assert chat.made() == [] and chat.sent == [] and chat.links == []                       # nothing leaves before the approval
    done = chat.ig["publish_post"]("reel", VIDEO, "Salom #biznes")
    assert done["ok"] and done["link"] == "https://instagram.com/reel/NEW/"
    [container] = chat.made()
    assert (container["media_type"], container["upload_type"], container["caption"]) == ("REELS", "resumable", "Salom #biznes")
    assert "video_url" not in container and chat.links == []                                # no public link of a video is made
    [(url, headers, body)] = chat.sent
    assert url == "https://rupload.facebook.com/ig-api-upload/v25.0/c1" and body == MP4
    assert headers["Authorization"] == f"OAuth {TOKEN}" and headers["file_size"] == str(len(MP4)) == headers["Content-Length"]
    assert [p for m, p, _ in chat.calls if m == "POST"][-1] == "1789/media_publish"


def test_a_story_has_no_caption_and_is_at_most_a_minute(chat, monkeypatch):
    done = chat.ig["publish_post"]("story", f"video/inbox/{VIDEO}", "matn")                   # the folder before the name is forgiven
    assert done["ok"]
    [container] = chat.made()
    assert container["media_type"] == "STORIES" and container["upload_type"] == "resumable" and "caption" not in container
    monkeypatch.setattr(chat.files, "_probe", lambda path: {"duration": 95.0})
    refused = chat.ig["publish_post"]("story", VIDEO, dry_run=True)["error"]
    assert "95 s" in refused and "3 to 60 s" in refused and "reel" in refused
    assert chat.ig["publish_post"]("reel", VIDEO, dry_run=True)["ok"]                        # as a reel it goes


def test_a_photo_is_made_a_jpeg_of_its_frame_and_put_behind_a_link_only_once_approved(chat):
    from io import BytesIO

    from PIL import Image
    picture(chat.inbox / "tik.png", (900, 1600), (0, 0, 255, 128), "RGBA", "PNG")              # taller than 4:5, transparent
    dry = chat.ig["publish_post"]("photo", "tik.png", "Yangi", dry_run=True)
    assert "chetlari to'ldiriladi" in dry["preview"] and chat.links == []
    assert chat.ig["publish_post"]("photo", "tik.png", "Yangi")["ok"]
    [(name, kind, data)] = chat.links
    made = Image.open(BytesIO(data))
    assert (name, kind, made.format, made.mode) == ("tik.jpg", "image/jpeg", "JPEG", "RGB")
    assert abs(made.width / made.height - 0.8) < 0.01 and made.height >= 1590                  # nothing cut: filled at the sides
    [container] = chat.made()
    assert container["image_url"] == "https://cdn.example/1.jpg" and container["caption"] == "Yangi" and "media_type" not in container
    assert "chetlari" not in chat.ig["publish_post"]("photo", PHOTO, "x", dry_run=True)["preview"]   # 1:1 goes as it is
    chat.ig["publish_post"]("story", PHOTO)
    story = Image.open(BytesIO(chat.links[-1][2]))
    assert abs(story.width / story.height - 9 / 16) < 0.01 and chat.made()[-1]["media_type"] == "STORIES"


def test_photos_and_a_video_become_one_carousel_in_their_order(chat):
    from io import BytesIO

    from PIL import Image
    picture(chat.inbox / "2.jpg", (1080, 1080))
    picture(chat.inbox / "1.jpg", (1080, 1350))
    done = chat.ig["publish_post"]("carousel", media_urls=["1.jpg", VIDEO, "2.jpg", "https://cdn.example/9.jpg"], caption="Uchta qadam")
    assert done["ok"], done
    slides, carousel = chat.made()[:4], chat.made()[4]
    assert [s["is_carousel_item"] for s in slides] == ["true"] * 4 and "caption" not in slides[0]
    assert slides[0]["image_url"] == "https://cdn.example/1.jpg" and slides[3]["image_url"] == "https://cdn.example/9.jpg"
    assert (slides[1]["media_type"], slides[1]["upload_type"]) == ("VIDEO", "resumable") and len(chat.sent) == 1
    third = Image.open(BytesIO(chat.links[1][2]))
    assert abs(third.width / third.height - 0.8) < 0.01                                      # the first slide's frame
    assert carousel["media_type"] == "CAROUSEL" and carousel["children"] == "c1,c2,c3,c4" and carousel["caption"] == "Uchta qadam"
    as_text = chat.ig["publish_post"]("carousel", media_urls='["1.jpg", "2.jpg"]', dry_run=True)
    assert as_text["ok"] and "1.jpg" in as_text["preview"]                                  # a list that came as its JSON text


def test_a_single_video_on_the_profile_is_a_reel_and_a_picture_is_never_one(chat):
    assert "reels joylash" in chat.ig["publish_post"]("photo", VIDEO, dry_run=True)["preview"]
    assert "a reel is a video" in chat.ig["publish_post"]("reel", PHOTO, dry_run=True)["error"]
    assert "carousel" in chat.ig["publish_post"]("reel", media_urls=[VIDEO, PHOTO], dry_run=True)["error"]


def test_only_the_companys_own_media_are_read_and_each_refusal_says_what_fixes_it(chat, tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("K=v")
    (tmp_path / "secret.mp4").write_bytes(MP4)
    (chat.inbox / "list.mp4").write_text("#EXTM3U\nfile:///etc/passwd\n")
    post = chat.ig["publish_post"]
    for bad, why in (("../../secret.mp4", "there is no secret.mp4"), (".env", "neither a public https link"), ("", "got 0"),
                     ("list.mp4", "not an MP4 or MOV"), ("a.webm", "neither a public https link"), ("http://x/a.mp4", "https://")):
        assert why in post("reel", bad, dry_run=True)["error"], bad
    link = chat.inbox / "link.mp4"
    try:
        os.symlink(tmp_path / "secret.mp4", link)
        assert "there is no link.mp4" in post("reel", "link.mp4", dry_run=True)["error"]
    except OSError:                                                                          # Windows without the right to
        pass
    monkeypatch.setattr(chat.files, "can_link", lambda: False)
    refused = post("photo", PHOTO, dry_run=True)["error"]
    assert "Higgsfield account" in refused and post("reel", VIDEO, dry_run=True)["ok"]        # a video needs no link
    assert chat.sent == [] and chat.links == []


def test_metas_refusals_come_back_without_the_token_and_nothing_is_published(chat):
    chat.refuse = True
    out = chat.ig["publish_post"]("reel", VIDEO)
    assert "Meta did not take the video" in out["error"] and TOKEN not in json.dumps(out)
    assert not any(p == "1789/media_publish" for m, p, _ in chat.calls)
    chat.refuse, chat.uri = None, "https://evil.example/"
    assert "not its own" in chat.ig["publish_post"]("reel", VIDEO)["error"] and len(chat.sent) == 1
    chat.uri, chat.ready = "https://rupload.facebook.com/ig-api-upload/v25.0/", "ERROR"
    assert "could not process" in chat.ig["publish_post"]("reel", VIDEO)["error"]


def test_an_instagram_login_brand_sends_its_video_by_a_link(chat, monkeypatch):
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "IGAAtoken")
    assert chat.ig["publish_post"]("reel", VIDEO)["ok"]
    [container] = chat.made()
    assert container["video_url"] == "https://cdn.example/1.jpg" and "upload_type" not in container and chat.sent == []
    assert chat.links[0][:2] == (VIDEO, "video/mp4")


def test_a_pictures_link_is_made_on_the_companys_higgsfield_storage(tmp_path, monkeypatch):
    from test_higgsfield_mcp import FakeClerk
    fake, puts = FakeClerk(), []
    import test_higgsfield_mcp as hf
    monkeypatch.setitem(hf.ACCOUNT, "media_upload", lambda f, a: {"uploads": [{
        "upload_url": "https://upload.higgsfield.ai/u/x?sig=s", "media_id": "m-9", "url": "https://cdn.higgsfield.example/keep/x.jpg"}]})
    monkeypatch.setitem(hf.ACCOUNT, "media_confirm", lambda f, a: {"ok": True})
    monkeypatch.setattr(httpx, "get", fake.get)
    monkeypatch.setattr(httpx, "post", fake.post)
    monkeypatch.setattr(httpx, "put", lambda url, content=None, headers=None, timeout=None: puts.append((url, content, headers)) or Reply({}))
    for k, v in {"HIGGSFIELD_MCP_REFRESH_TOKEN": "ref-1", "HIGGSFIELD_MCP_CLIENT_ID": "client-1"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("COMPANY_DIR", raising=False)
    files = load_python_tools("instagram", "tools.py", "real", MARKET).module.files
    path = tmp_path / "a.jpg"
    path.write_bytes(b"\xff\xd8\xffjpeg")
    assert files.can_link() and files.public_link(path, "image/jpeg") == "https://cdn.higgsfield.example/keep/x.jpg"
    assert puts[0][1] == b"\xff\xd8\xffjpeg" and puts[0][2]["Content-Type"] == "image/jpeg" and puts[0][2]["If-None-Match"] == "*"
    assert [a for n, a in fake.tools if n == "media_confirm"] == [{"type": "image", "media_id": "m-9"}]
    monkeypatch.delenv("HIGGSFIELD_MCP_REFRESH_TOKEN")
    monkeypatch.delenv("HIGGSFIELD_KEY_ID", raising=False)
    assert not files.can_link()
    with pytest.raises(files.FileError, match="Higgsfield account"):
        files.public_link(path, "image/jpeg")


@needs_ffmpeg
def test_a_real_video_is_measured_before_anyone_is_asked(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    (tmp_path / "videos").mkdir()
    path = tmp_path / "videos" / "real.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=270x480:rate=10:duration=4", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(path)], check=True)
    files = load_python_tools("instagram", "tools.py", "real", MARKET).module.files
    assert files.check(files.find("real.mp4"), "reel").startswith("270×480, 4 s")


# ------------------------------------------------------------------ the other tools that read what was sent

def test_watching_and_the_planner_find_a_video_in_the_studios_inbox_too(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    watch = load_python_tools("video-watch", "tools.py", "real", MARKET).module
    planner = load_python_tools("ig-planner", "tools.py", "real", MARKET, base=MARKET / "packages" / "instagram-planner").module
    for place in ("videos", "video/inbox", "video/out"):
        path = tmp_path / place / VIDEO
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(MP4)
        assert watch._company_file(VIDEO) == path and planner._company_video(VIDEO) == path
        assert watch.source_of(f"{place}/{VIDEO}") == ("file", VIDEO)
        path.unlink()
    (tmp_path / VIDEO).write_bytes(MP4)
    with pytest.raises(watch.VideoError, match="there is no"):
        watch._company_file(f"../{VIDEO}")
    assert planner._company_video(VIDEO) is None


# ------------------------------------------------------------------ the agents

def test_the_targetologist_posts_a_sent_file_itself_and_never_asks_for_a_link():
    agents = {a.id: a for a in load_catalog(MARKET).departments["marketing"].agents}
    ads = agents["ads"]
    assert {"social:publish_post", "social:publish_readiness", "planner:schedule_post"} <= set(ads.tools)
    for lang, words in (("en", ("social:publish_post at once", "Never ask for a link or a code", "never refuse a file by its folder", "ask once")),
                        ("uz", ("darhol social:publish_post", "havola yoki kod so'rama", "papkasi sababli rad etma", "shu matn bilan joylaymi?"))):
        for needed in words:
            assert needed in ads.prompt[lang], (lang, needed)
    assert "the targetologist, who puts the sent files there itself" in agents["head"].prompt["en"]
    assert "u yuborilgan fayllarni nomidan o'zi joylaydi" in agents["head"].prompt["uz"]
    for lang in ("en", "uz"):
        assert "do nothing with it yourself" not in agents["smm"].prompt[lang] and "hech narsa qilma" not in agents["smm"].prompt[lang]
        assert "publish_post" in agents["montage"].prompt[lang]
    tool = next(t for t in load_catalog(MARKET).capabilities["social"].tools if t.name == "publish_post")
    assert tool.write and tool.preview and tool.approval is not False                       # a person approves every post


# ------------------------------------------------------------------ Telegram: who takes the file, and the buttons

def _bot(tmp_path, studio="real", social="real", ads="real"):
    from test_telegram_api import company, gateway
    engine, api = company(tmp_path, studio=studio)
    for org in (engine.org, api.org):
        org["connectors"]["social"]["mode"], org["connectors"]["ads"]["mode"] = social, ads
    return (engine, api, *gateway(engine, api))


def test_a_video_or_photo_alone_gets_buttons_to_post_it_and_several_a_carousel(tmp_path):
    engine, api, gw, sent = _bot(tmp_path)
    assert api.sent_choices("main", None, "video") == ["ad", "reel", "story", "edit", "look"]
    assert api.sent_choices("main", None, "photo") == ["ad", "post", "story", "edit"]
    assert api.sent_choices("main", None, "photo", 3) == ["ad", "carousel", "edit"]
    assert api.sent_choices("main", None, "photo", 11) == ["ad", "edit"]                     # a carousel holds ten
    assert "reel" not in api.sent_choices("main", None, "link") and "post" not in api.sent_choices("main", None, "link")
    api.org["connectors"]["social"]["mode"] = "mock"
    assert "reel" not in api.sent_choices("main", None, "video")                             # Instagram in demo posts nothing


def test_the_button_is_those_words_with_the_files_name_and_the_head_knows_who_posts(tmp_path, monkeypatch):
    from test_telegram_api import MP4 as SENT, asking, buttons, dm, message, press, said
    from agentco.runtime.llm import ScriptedLLM
    engine, api, gw, sent = _bot(tmp_path)
    monkeypatch.setattr(gw, "fetch_file", lambda path: SENT)
    asked = asking(api, monkeypatch)
    dm(gw, message(video={"file_id": "v", "file_size": 100, "duration": 17, "width": 1080, "height": 1920}))
    assert ("📲 Reels qilib joylash", "do:reel:video") in buttons(sent) and ("⭕ Story'ga joylash", "do:story:video") in buttons(sent)
    [kept] = list((tmp_path / "video" / "inbox").iterdir())                                  # the studio's inbox, as before
    engine.llm = ScriptedLLM(["Targetologga berdim."])
    press(gw, "do:reel:video", said(sent))
    text, agent = asked[-1]
    assert agent == "marketing.head" and text.startswith("Shu videoni Instagram'ga Reels qilib joyla.") and kept.name in text
    assert "marketing.ads" in text and "publish_post takes the file's name" in text          # … and who puts it there


def test_without_ads_whoever_posts_on_instagram_takes_the_file(tmp_path):
    engine, api, gw, sent = _bot(tmp_path, studio="mock", ads="mock")
    assert api.sent_folder("marketing.smm", "video") == "videos" and api.sent_folder("marketing.ads", "video") == "videos"
    engine, api, gw, sent = _bot(tmp_path, studio="mock")
    assert api.sent_folder("marketing.smm", "video") is None                                 # with ads: the targetologist, as before
