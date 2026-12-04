"""The video studio (docs/video.md): the video maker and the video editor in Marketing, the video capability's connector, what a
person sends in a chat and how a finished video reaches them. OpenRouter, Higgsfield and yt-dlp are faked; ffmpeg is real where a
test says so (it needs libass for subtitles: Linux's has it; on macOS AGENTCO_TEST_FFMPEG or ffmpeg-full), else that test is skipped."""

from __future__ import annotations

import array
import io
import json
import math
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from dataclasses import replace
from functools import partial
from pathlib import Path

import httpx
import pytest
import yaml

from agentco.runtime import media as _kernel_media

if not hasattr(_kernel_media, "studio_kind"):           # marketplace/ alone: the kernel's side comes from the platform team (HANDOFF 4h)
    pytest.skip("the video studio needs the platform team's kernel change", allow_module_level=True)

from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime.api import CompanyAPI
from agentco.runtime.connectors import load_python_tools
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.media import studio_kind
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
OWNER = 1


def subtitles_ffmpeg():
    for exe in (os.environ.get("AGENTCO_TEST_FFMPEG"), "/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg", shutil.which("ffmpeg")):
        if exe and os.path.isfile(exe):
            listed = subprocess.run([exe, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
            if re.search(r"\ssubtitles\s", listed):
                return exe
    return None


@pytest.fixture()
def ffmpeg_ok(monkeypatch):
    exe = subtitles_ffmpeg()
    if not exe:
        pytest.skip("no ffmpeg with libass here")
    monkeypatch.setenv("AGENTCO_FFMPEG", exe)
    return exe


@pytest.fixture()
def folder(tmp_path, monkeypatch):
    company = tmp_path / "client-demo"
    company.mkdir()
    monkeypatch.setenv("COMPANY_DIR", str(company))
    monkeypatch.setenv("COMPANY_LANGUAGE", "en")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-secret-key")
    monkeypatch.setenv("HIGGSFIELD_KEY_ID", "kid")
    monkeypatch.setenv("HIGGSFIELD_KEY_SECRET", "hf-secret-key")
    monkeypatch.setenv("VIDEO_WAIT_SECONDS", "120")
    monkeypatch.setenv("VIDEO_YTDLP", "on")                    # the company switched links to sites on (off by default)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("VIDEO_AI", raising=False)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    return company


def studio(mode="real", place="reels"):
    """The tools, told where their videos go, as the agent is after asking; place=None to see what happens before it is told."""
    tools = dict(load_python_tools("video-studio", "tools.py", mode, MARKET))
    if place:
        for name in ("cut_clip", "talking_video", "photo_video"):
            tools[name] = partial(tools[name], place=place)
    return tools


def part(tools, name):
    return tools["library"].__globals__["_studio"](name)


class Answer:
    def __init__(self, status=200, data=None, content=b"", headers=None, lines=None):
        self.status_code, self.data, self.content, self.headers, self.lines = status, data, content, headers or {}, lines or []
        self.text = json.dumps(data) if data is not None else ""

    def iter_lines(self):
        return iter(self.lines)

    def read(self):
        return self.content

    def json(self):
        if self.data is None:
            raise ValueError("no JSON")
        return self.data


def tone(seconds, pause_every=2.5):
    """Speech as far as the studio can tell: a loud tone with a short pause every so often, 24 kHz mono PCM."""
    out = array.array("h")
    for i in range(int(seconds * 24000)):
        t = i / 24000
        out.append(0 if t % pause_every > pause_every - 0.3 else int(9000 * math.sin(2 * math.pi * 200 * t)))
    return out.tobytes()


class FakeAPIs:
    """OpenRouter and Higgsfield as far as the studio talks to them; what was sent is kept."""

    def __init__(self, exe=None):
        self.calls, self.exe, self.clip = [], exe, None
        self.plan = None
        self.words = []
        self.broke = {}
        self.frame_answer = "2 CLEAN"
        self.ad = None

    def _video(self):
        if self.clip is None:
            done = subprocess.run([self.exe, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=720x1280:r=30:d=20", "-c:v", "libx264", "-preset",
                                   "ultrafast", "-pix_fmt", "yuv420p", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "-"], capture_output=True)
            self.clip = done.stdout
        return self.clip

    def stream(self, method, url, **kw):
        """Music comes in pieces of a stream."""
        import base64
        import contextlib
        body = kw.get("json") or {}
        self.calls.append({"method": method, "url": url, "json": body, "headers": kw.get("headers") or {}, "content": None})
        for wanted, answer in self.broke.items():
            if wanted in url or wanted == body.get("model"):
                return contextlib.nullcontext(answer)
        done = subprocess.run([self.exe, "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=330:d=30", "-c:a", "libmp3lame", "-f", "mp3", "-"], capture_output=True)
        audio = done.stdout
        cut = len(audio) // 3 * 2 // 3 * 3
        lines = [f"data: {json.dumps({'choices': [{'delta': {'audio': {'data': base64.b64encode(piece).decode()}}}]})}" for piece in (audio[:cut], audio[cut:])]
        lines += [f"data: {json.dumps({'choices': [], 'usage': {'cost': 0.04}})}", "data: [DONE]"]
        return contextlib.nullcontext(Answer(data={}, lines=lines))

    def request(self, method, url, **kw):
        body = kw.get("json")
        self.calls.append({"method": method, "url": url, "json": body, "headers": kw.get("headers") or {}, "content": kw.get("content")})
        path = url.replace("https://openrouter.ai/api/v1/", "")
        for wanted, answer in self.broke.items():
            if wanted in url:
                return answer
        if url.startswith("https://api.higgsfield.ai/alibaba/wan-3.0"):
            return Answer(data={"status": "queued", "request_id": f"h{len(self.calls)}"})
        if "api.higgsfield.ai/requests/" in url:
            return Answer(data={"status": "completed", "video": {"url": "https://cdn.example/made.mp4"}})
        if url == "https://cdn.example/made.mp4":
            return Answer(content=self._video())
        if "generate-upload-url" in url:
            n = len(self.calls)
            return Answer(data={"upload_url": f"https://s3.example/{n}", "public_url": f"https://cdn.example/f{n}", "upload_headers": {"x-amz-tagging": "a=b"}})
        if method == "PUT":
            return Answer()
        if path == "audio/speech":
            return Answer(content=tone(body["input"].count(" ") / 2.7 + 2), headers={"content-type": "audio/pcm;rate=24000;channels=1"})
        if path == "audio/transcriptions":
            return Answer(data={"words": self.words, "usage": {"cost": 0.05}})
        if path == "videos" and method == "POST":
            return Answer(data={"id": "v1"})
        if path == "videos/v1":
            return Answer(data={"status": "completed", "usage": {"cost": 0.5}})
        if path == "videos/v1/content":
            return Answer(content=self._video())
        if path == "chat/completions":
            if body.get("modalities"):
                import base64
                from PIL import Image
                buffer = io.BytesIO()
                Image.new("RGB", (300, 400), (40, 40, 200)).save(buffer, "PNG")
                return Answer(data={"choices": [{"message": {"images": [{"image_url": {"url": "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()}}]}}],
                                    "usage": {"cost": 0.03}})
            if "response_format" not in body:               # choosing a frame
                return Answer(data={"choices": [{"message": {"content": self.frame_answer}}], "usage": {"cost": 0.002}})
            name = body["response_format"]["json_schema"]["name"]
            data = {"clips": {"clips": [{"start": 0, "end": 3, "title": "First moment", "hook": "It grabs", "score": 9},
                                        {"start": 2, "end": 3, "title": "Overlaps the first", "hook": "x", "score": 5}]},
                    "faces": {"faces": [{"frame": 0, "x": 0.5, "y": 0.4, "h": 0.3}]},
                    "edit_plan": self.plan, "ad_plan": self.ad}[name]
            return Answer(data={"choices": [{"message": {"content": json.dumps(data)}}], "usage": {"cost": 0.01}})
        return Answer(404, {"error": {"message": f"no {path}"}})


@pytest.fixture()
def apis(monkeypatch, folder):
    fake = FakeAPIs(subtitles_ffmpeg())
    monkeypatch.setattr(httpx, "request", fake.request)
    real_stream = httpx.stream
    monkeypatch.setattr(httpx, "stream", lambda method, url, **k: fake.stream(method, url, **k) if url.startswith("https://openrouter.ai/") else real_stream(method, url, **k))
    return fake


def company(folder, mode="mock", budget=None, ads=None):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["departments"]["marketing"] = True
    cfg["connectors"].update({"social": {"use": "instagram", "mode": "mock"}, "video": {"use": "video-studio", "mode": mode}})
    if ads:                                                                             # the targetologist's ads too
        cfg["connectors"]["ads"] = {"use": "meta-ads", "mode": ads}
    cfg["people"] = [{"name": "Otabek", "telegram_id": OWNER, "owner": True}]
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    engine = Engine(org, ScriptedLLM([]), Store(), packages_path=[], notifier=lambda to, text: None, company_dir=folder)
    if budget is not None:
        engine.budget = budget
    return engine, CompanyAPI(engine, folder, owner_chat=str(OWNER))


def speaker(folder, name="Aziza", sample=False):
    from PIL import Image
    people = folder / "video" / "speakers"
    people.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), (200, 180, 160)).save(people / f"{name}.jpg")
    if sample:
        (people / f"{name}.wav").write_bytes(b"RIFF....")
        (people / f"{name}.txt").write_text("what the sample says", encoding="utf-8")


SCRIPT = ("Ko'pchilik ertalab bir xato qiladi. Birinchi xato nonushtani tashlab ketish. Ikkinchi xato kech ovqatlanish. "
          "Bugundan boshlang va natijani ko'ring.")


# ------------------------------------------------------------------ where they sit

def test_the_video_editor_sits_in_marketing_under_the_cmo_and_makes_every_kind_of_video():
    cat = load_catalog(MARKET)
    agents = {a.id: a for a in cat.departments["marketing"].agents}
    assert "montage" in agents and "videomaker" not in agents          # the video maker folded in (2026-11-10)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["departments"]["marketing"] = True
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    editor = plan.agents["marketing.montage"]
    assert editor.reports_to == "marketing.head"
    assert {"video:cut_clip", "video:open_source", "video:talking_video", "video:photo_video", "video:product_ad",
            "video:set_presenter"} <= set(editor.tools)                 # clips and adverts, talking videos, photos
    assert {"creative:get_cost", "creative:generate_video", "creative:generation_status"} <= set(editor.tools)   # Higgsfield shots, assembled by the studio
    assert "social:publish_post" in editor.tools
    assert plan.connectors["video"].connector == "video-studio" and plan.connectors["video"].mode == "mock"   # demo until connected
    assert agents["montage"].prompt["en"] and agents["montage"].prompt["uz"] and agents["montage"].persona


def test_the_video_editor_keeps_a_lessons_journal_and_knows_the_style_words():
    """Like Bobur's Creator: what the owner corrected or liked is noted (remember) under one tag and read back (recall)
    before the next edit; the style words come from the playbook topic written for it."""
    editor = {a.id: a for a in load_catalog(MARKET).departments["marketing"].agents}["montage"]
    assert {"builtin:remember", "builtin:recall"} <= set(editor.tools)
    for lang in ("en", "uz"):
        prompt = editor.prompt[lang]
        assert "montajdars:" in prompt and "recall" in prompt          # one tag: recall finds every lesson by it
        assert "/oyinchoq" in prompt and "style-presets" in prompt     # a photo with a style word
        assert "voice: " in prompt and "never on your own" in editor.prompt["en"]   # a woman's voice only when asked for
    presets = (MARKET / "packages" / "marketing-playbook" / "library" / "style-presets.md").read_text(encoding="utf-8")
    assert "montage" in presets.split("\n---", 1)[0]                   # the topic is written for the editor too


def test_one_studio_sorts_its_three_kinds_of_work_and_designs_like_a_professional():
    """One video and design studio, not two video agents: footage to edit → the studio's tools; a video or a picture
    made from a photo or from nothing → Higgsfield; product photos, catalogs, cards and ad sets → design, read from the
    playbook. A post's own picture stays SMM's; the CMO and SMM send the rest to the studio."""
    agents = {a.id: a for a in load_catalog(MARKET).departments["marketing"].agents}
    studio = agents["montage"]
    assert studio.name["en"] == "Video and design studio" and studio.name["uz"] == "Video va dizayn studiyasi"
    for lang, routing, design, shots in (("en", "Which way a request goes", "Design: you are also", "Higgsfield shots:"),
                                         ("uz", "So'rov qaysi yo'ldan boradi", "Dizayn: sen kompaniyaning",
                                          "Higgsfield kadrlari:")):
        prompt = studio.prompt[lang]
        assert prompt.index(routing) < prompt.index(design) < prompt.index(shots)   # routing first, then design
        assert "product-photo-catalog" in prompt and "design-review" in prompt and "minimalist-white" in prompt
        assert "ingredient hero" in prompt                                  # thinks like a product photographer
    catalog = (MARKET / "packages" / "marketing-playbook" / "library" / "product-photo-catalog.md").read_text(encoding="utf-8")
    for part in ("photoshoot menu", "Ingredient hero", "at most four short questions", "A marketplace set",
                 "water-splash", "minimalist-white"):
        assert part in catalog, part
    assert {"creative:recipes", "creative:generate_image", "video:product_shot"} <= set(studio.tools)
    assert "video and design studio" in agents["head"].prompt["en"] and "video va dizayn studiyasi" in agents["head"].prompt["uz"]
    assert "video and design studio" in agents["smm"].prompt["en"] and "video va dizayn studiyasi" in agents["smm"].prompt["uz"]
    library = MARKET / "packages" / "marketing-playbook" / "library"
    for topic in ("product-photo-catalog", "composition", "color", "typography", "text-layer", "design-review",
                  "static-ad-formats", "instagram-formats"):
        head = (library / f"{topic}.md").read_text(encoding="utf-8").split("\n---", 1)[0]
        assert "montage" in head, topic                                # written for the studio too


def test_the_studio_copies_a_references_style_by_its_numbers_and_designs_the_sound():
    """'Edit like this': the reference is measured (watch_video), its style card goes into the editor's notes and the
    result is measured again; the music, cuts on the beat and effects follow the sound-design topic. Style only: never
    the reference's footage, logo, music, face or voice."""
    studio = {a.id: a for a in load_catalog(MARKET).departments["marketing"].agents}["montage"]
    for lang in ("en", "uz"):
        prompt = studio.prompt[lang]
        assert "edit-like-a-reference" in prompt and "sound-design" in prompt and "cuts_on_accent_pct" in prompt
    assert "never copy its footage" in studio.prompt["en"]
    library = MARKET / "packages" / "marketing-playbook" / "library"
    reference = (library / "edit-like-a-reference.md").read_text(encoding="utf-8")
    for part in ("cuts_per_minute", "cuts_on_accent_pct", "style card", "notes", "Check ours against the reference",
                 "Apache-2.0"):
        assert part in reference, part
    sound = (library / "sound-design.md").read_text(encoding="utf-8")
    for part in ("−14 LUFS", "whoosh", "BPM", "Silence is a tool", "do not speak Uzbek"):
        assert part in sound, part
    for topic in (reference, sound):
        assert "montage" in topic.split("\n---", 1)[0]                      # written for the studio


def test_an_ai_presenter_speaks_uzbek_on_higgsfield_and_never_poses_as_a_real_person():
    """The owner's decision 2026-11-16: with no real person who agreed, an AI-made presenter who resembles no real or
    famous person, shown and approved first, the post marked as AI-made, never a customer's testimonial; it speaks the
    studio's Uzbek voice through creative:talking_video (Higgsfield Intone), first, since the Wan keys are missing."""
    studio = {a.id: a for a in load_catalog(MARKET).departments["marketing"].agents}["montage"]
    assert "creative:talking_video" in studio.tools and "video:voice_sample" in studio.tools
    en, uz = studio.prompt["en"], studio.prompt["uz"]
    for part in ("only with their own agreement", "resembles no real", "never a celebrity look-alike",
                 "marked as AI-made", "never gives a testimonial", "creative:talking_video", "voice_sample's file",
                 "never tell the person a key is missing", "product in hand from the product's real photo",
                 "or its draft_id", "one yes for the whole chain", "without asking again",
                 "creative:generation_status, a minute", "never that nothing was spent",
                 "take Instagram Reels (9:16)", "never ask whether one may be used", "one creative in one go",
                 "up to five shots", "prompt-from-a-wish", "think three concepts"):
        assert part in en, part
    for part in ("AI taqdimotchi", "o'xshamaydi", "creative:talking_video", "voice_sample fayli"):
        assert part in uz, part


def test_the_studio_moves_words_with_a_job_and_designs_without_the_template_look():
    """Emil Kowalski's motion rules and tasteskill, moved to video and ad sets: a job for every motion, one lead, one
    entrance per container, varied stagger, ease-out never from zero size; the real product big, a new picture each
    slide, every promise pictured, no fact twice, no gimmick on a physical product."""
    studio = {a.id: a for a in load_catalog(MARKET).departments["marketing"].agents}["montage"]
    assert all("motion-and-taste" in studio.prompt[lang] for lang in ("en", "uz"))
    topic = (MARKET / "packages" / "marketing-playbook" / "library" / "motion-and-taste.md").read_text(encoding="utf-8")
    for part in ("Should it move at all", "One entrance per container", "No metronome stagger", "Never ease-in",
                 "Never from nothing", "a different picture each slide", "Every promise pictured", "No fact twice",
                 "No gimmicks on a physical product", "emilkowalski/skills, MIT", "Leonxlnx/taste-skill, MIT"):
        assert part.lower() in topic.lower(), part
    assert "montage" in topic.split("\n---", 1)[0]


def test_the_cmo_hands_the_work_out_and_in_demo_nothing_is_made_or_paid(folder, monkeypatch):
    monkeypatch.setenv("COMPANY_LANGUAGE", "uz")
    engine, _ = company(folder)
    engine.llm = ScriptedLLM([{"tool": "delegate", "input": {"to": "marketing.montage", "task": "Uch ta xato haqida video"}},
                              {"tool": "video:talking_video", "input": {"script": SCRIPT, "place": "reels"}},
                              "Sinov: video yasalmadi.", "Sinov: video yasalmadi."])
    turn = engine.run("marketing.head", "Uch ta xato haqida gapiruvchi video")
    assert "Sinov" in turn.text and engine.store.pending_approvals() == []
    assert engine.take_media() == [] and engine.store.spent_today() < 0.1             # a demo answer leads nowhere: its $1.40 is not counted


# ------------------------------------------------------------------ who speaks

def sent_photo(folder, name="20261102-100000-abc123-photo.jpg"):
    from PIL import Image
    inbox = folder / "video" / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), (200, 180, 160)).save(inbox / name)
    return name


def test_who_speaks_is_a_presenter_or_a_photo_sent_in_a_chat_and_nothing_else_on_this_disk(folder, apis, ffmpeg_ok):
    tools = studio()
    assert tools["talking_video"](SCRIPT)["needs_photo"] is True                       # nobody yet: it asks for a photo
    speaker(folder, "Aziza")
    speaker(folder, "Bobur")
    assert "Aziza, Bobur" in tools["talking_video"](SCRIPT)["error"]                   # two: which one
    secret = folder.parent / "elsewhere.jpg"
    secret.write_bytes(b"\xff\xd8\xff")
    for other in ("Somebody Famous", "../../etc/passwd", "https://cdn.example/face.jpg", str(secret), "../elsewhere.jpg"):
        assert tools["talking_video"](SCRIPT, speaker=other)["needs_photo"] is True, other
        assert "no photo" in tools["photo_video"](other, "it turns")["error"]
    (folder / "video" / "speakers" / "Link.jpg").symlink_to(secret)
    assert "Link" not in [s["name"] for s in tools["library"]()["speakers"]]
    name = sent_photo(folder)
    assert [(s["name"], s["kind"]) for s in tools["library"]()["sent"]] == [(name, "photo")]
    assert tools["talking_video"](SCRIPT, speaker=name, dry_run=True)["ok"] is True
    assert not [c for c in apis.calls if "higgsfield" in c["url"]]


def test_a_presenter_from_a_photo_a_video_frame_or_a_change_of_clothes(folder, apis, ffmpeg_ok):
    tools = studio()
    name = sent_photo(folder)
    made = tools["set_presenter"](name, name="Aziza")
    assert made["ok"] and made["name"] == "Aziza" and made["cost"] == 0 and studio_kind(made["file"], folder) == "photo"
    assert (folder / "video" / "speakers" / "Aziza.jpg").is_file() and apis.calls == []            # a photo as it is: free, no model
    changed = tools["set_presenter"]("Aziza", name="Aziza oq futbolka", instruction="a white shirt")
    assert changed["name"] == "Aziza oq futbolka" and changed["cost"] > 0
    words = next(c for c in apis.calls if c["url"].endswith("chat/completions"))["json"]
    assert "a white shirt" in json.dumps(words) and "face" in json.dumps(words) and words["model"] == "google/gemini-3.1-flash-image"
    assert (folder / "video" / "speakers" / "Aziza.jpg").is_file()                     # the first one stays: a change is for one video
    inbox = folder / "video" / "inbox"
    subprocess.run([ffmpeg_ok, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=10:d=8", "-pix_fmt", "yuv420p", str(inbox / "clip.mp4")], check=True)
    framed = tools["set_presenter"]("clip.mp4", name="../../x/Bobur")                   # a name is never a path
    assert framed["name"] == "xBobur" and (folder / "video" / "speakers" / "xBobur.jpg").is_file()
    apis.frame_answer = "1 TEXT"                                                       # captions in the frame: taken off, or a video model draws them
    before = len(apis.calls)
    tools["set_presenter"]("clip.mp4", name="Toza")
    assert any("remove every on-screen text" in json.dumps(c["json"]) for c in apis.calls[before:])
    assert "no photo or video" in tools["set_presenter"]("../../.env")["error"]
    assert not list((folder / "video" / "out").glob("*.env"))


def test_a_clone_is_used_only_with_the_presenters_own_sample_and_says_nothing_of_tone(folder, apis, ffmpeg_ok):
    tools = studio()
    speaker(folder, "Aziza", sample=True)
    assert [s["voice"] for s in tools["library"]()["speakers"]] == ["clone"]
    talking = part(tools, "talking")
    person = tools["library"].__globals__["_speakers"]()["Aziza"]
    talking.synthesize(SCRIPT, person["sample"], person["sample_text"], "warm")
    sent = next(c for c in apis.calls if c["url"].endswith("audio/speech"))["json"]
    assert sent["model"] == "fish-audio/s2.1-pro" and "voice" not in sent and "instructions" not in sent
    assert sent["input_references"][1] == {"type": "text", "text": "what the sample says"} and sent["provider"] == {"data_collection": "deny"}


# ------------------------------------------------------------------ money

def test_money_is_limited_in_code_and_counted(folder, apis, monkeypatch):
    tools = studio()
    speaker(folder)
    long_script = "so'z " * 400
    assert "shorten it" in tools["talking_video"](long_script)["error"]
    preview = tools["talking_video"](SCRIPT, dry_run=True)
    assert preview["ok"] and preview["cost"] > 0 and "$" in preview["preview"] and apis.calls == []   # a preview makes nothing
    monkeypatch.setenv("VIDEO_MAX_USD", "0.01")
    assert "VIDEO_MAX_USD" in tools["talking_video"](SCRIPT)["error"]
    monkeypatch.delenv("VIDEO_MAX_USD")
    assert tools["get_cost"]("clip", ai_video=True)["cost"] > tools["get_cost"]("clip")["cost"]    # AI videos cost more
    prices = [tools["get_cost"]("talking_video", seconds=30, resolution=r)["cost"] for r in ("480p", "720p", "1080p")]
    assert prices == sorted(prices) and prices[0] == pytest.approx(1.51)                            # Wan 3.0, by quality
    monkeypatch.setenv("VIDEO_MODEL", "nonsense")
    assert "VIDEO_MODEL" in tools["talking_video"](SCRIPT, speaker="Aziza")["error"]


def test_the_days_budget_and_the_freeze_stop_it(folder, apis):
    engine, _ = company(folder, "real", budget=0.001)
    speaker(folder)
    agent = engine.agents["marketing.montage"]
    assert "today's budget" in engine._run_tool(agent, "video__talking_video", {"script": SCRIPT, "place": "reels"}, 0)["error"] and apis.calls == []
    engine.budget = 100
    engine.store.set_frozen(True, "owner", "terminal")
    assert engine._run_tool(agent, "video__talking_video", {"script": SCRIPT, "place": "reels"}, 0)["frozen"] is True and apis.calls == []
    assert engine._run_tool(agent, "video__library", {}, 0)["speakers"]               # reading goes on


def test_long_work_comes_back_in_progress_is_counted_once_and_then_answers(folder, apis, monkeypatch):
    monkeypatch.setenv("VIDEO_WAIT_SECONDS", "0")
    tools = studio()
    speaker(folder)
    talking = part(tools, "talking")
    go = threading.Event()
    def slow(reel, script, photo, scene, resolution, target, step=None, paid=None, frame=None, finish=None):
        step("video")
        paid(0.61)
        go.wait(10)
        target.write_bytes(b"\0\0\0\x18ftypmp42")
        return {"seconds": 12.0, "notes": []}
    monkeypatch.setattr(talking, "make", slow)
    monkeypatch.setattr(talking, "synthesize", lambda *a, **k: tone(4))
    started = tools["talking_video"](SCRIPT)
    assert started["status"] == "in_progress" and started["cost"] > talking.estimate(len(SCRIPT.split()) / 2.7, "480p")      # with its edit
    assert "comes here by itself" in started["message"]
    assert "file" not in started
    job = started["job_id"]
    assert tools["job_status"](job)["status"] == "in_progress"
    monkeypatch.setenv("VIDEO_PARALLEL", "1")
    assert "as many as this server takes" in tools["talking_video"](SCRIPT)["error"]   # heavy work: one at a time here
    go.set()
    deadline = time.time() + 10
    while tools["job_status"](job)["status"] == "in_progress" and time.time() < deadline:
        threading.Event().wait(0.01)
    done = tools["job_status"](job, send=True)
    assert done["status"] == "completed" and done["spent"] > 0.61 and studio_kind(done["file"], folder) == "video" and "about $" in done["notice"]
    assert "cost" not in done                                                          # counted when it started
    assert [v["job_id"] for v in tools["library"]()["videos"]] == [job]


def test_what_was_paid_before_a_failure_is_still_counted(folder, apis, ffmpeg_ok, monkeypatch):
    monkeypatch.setenv("VIDEO_CLIP_SECONDS", "3")
    engine, _ = company(folder, "real")
    speaker(folder)
    real, polled = apis.request, []
    def second_fails(method, url, **kw):
        if "api.higgsfield.ai/requests/" in url:
            polled.append(url)
            if len(polled) > 1:
                return Answer(data={"status": "failed"})
        return real(method, url, **kw)
    monkeypatch.setattr(httpx, "request", second_fails)
    before = engine.store.spent_today()
    out = engine._run_tool(engine.agents["marketing.montage"], "video__talking_video", {"script": SCRIPT, "place": "reels"}, 0)
    assert out["status"] == "failed" and out["ok"] is False and "error" not in out and "file" not in out
    assert out["cost"] > 0.1 and engine.store.spent_today() - before == pytest.approx(out["cost"], abs=0.001)   # the clip that was made was paid
    assert "failed at Higgsfield" in out["reason"] and "$" in out["message"] and list((folder / "video" / "out").glob("*.mp4")) == []


def test_a_long_video_goes_in_pieces_and_each_words_time_is_from_its_start(folder, apis, ffmpeg_ok, tmp_path):
    source = part(studio(), "source")
    long_audio = tmp_path / "long.mp4"
    subprocess.run([ffmpeg_ok, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220:d=1300", "-c:a", "aac", str(long_audio)], check=True)
    apis.words = [{"word": "gap.", "start": 1.0, "end": 1.5}, {"word": " ", "start": 2, "end": 3}]
    found = source.transcribe(str(long_audio), "uz")
    assert sum(c["url"].endswith("audio/transcriptions") for c in apis.calls) == 3 and found["usd"] == pytest.approx(0.15)
    assert [w["start"] for w in found["words"]][0] == 1.0 and 400 < found["words"][1]["start"] < 560 and found["words"][2]["start"] > 900
    assert len(found["sentences"]) == 3 and found["seconds"] == pytest.approx(1300, abs=2)
    apis.words = [{"word": "[background", "start": 0.1, "end": 0.5}, {"word": "noise]", "start": 0.5, "end": 50.0}, {"word": "(music)", "start": 50.0, "end": 60.0}]
    assert source.transcribe(str(long_audio), "uz")["sentences"] == []                  # what it only heard is no sentence, and no word on a screen
    apis.words = [{"word": "Salom", "start": 0.1, "end": 0.5}, {"word": "[laughter]", "start": 0.5, "end": 1.0}, {"word": "do'stlar.", "start": 1.0, "end": 1.5}]
    assert [w["text"] for w in source.transcribe(str(long_audio), "uz")["words"]][:2] == ["Salom", "do'stlar."]


def test_work_cut_off_by_a_restart_says_so(folder, apis):
    tools = studio()
    jobs = folder / "video" / "jobs"
    jobs.mkdir(parents=True)
    (jobs / "aaaaaaaaaaaa.json").write_text(json.dumps({"job_id": "aaaaaaaaaaaa", "kind": "clip", "status": "in_progress"}))
    gone = tools["job_status"]("aaaaaaaaaaaa")
    assert gone["status"] == "failed" and "restarted" in gone["reason"]
    assert tools["job_status"]("../../company")["error"] and tools["job_status"]("bbbbbbbbbbbb")["unavailable"] is True


# ------------------------------------------------------------------ what a long video may be

@pytest.mark.parametrize("link, said", [("http://cdn.example/a.mp4", "must be https"),
                                        ("file:///etc/passwd", "no such video"),
                                        ("ftp://cdn.example/a.mp4", "no such video"),
                                        ("https://user:pw@cdn.example/a.mp4", "user name"),
                                        ("https://10.0.0.5/a.mp4", "private"),
                                        ("https://127.0.0.1/a.mp4", "private"),
                                        ("https://169.254.169.254/latest/meta-data", "private")])
def test_a_link_is_refused_unless_it_is_public_and_https(folder, apis, monkeypatch, link, said):
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: [(0, 0, 0, "", (host if host[0].isdigit() else "93.184.216.34", 443))])
    exe = subtitles_ffmpeg()
    if not exe:
        pytest.skip("no ffmpeg here")
    monkeypatch.setenv("AGENTCO_FFMPEG", exe)
    assert said in studio()["open_source"](link)["error"]
    assert not [c for c in apis.calls if "transcriptions" in c["url"]]


class FakeYtDlp:
    """yt-dlp as a program: what it was asked, and a real small video where it was told to write."""

    def __init__(self, exe, total=300.0):
        self.exe, self.total, self.calls = exe, total, []

    def run(self, args, **kw):
        if not any("yt_dlp" in str(a) for a in args[:3]):
            return REAL_RUN(args, **kw)
        self.calls.append(list(args))
        if "--dump-single-json" in args:
            data = {"webpage_url": args[-1], "title": "Bir podkast", "channel": "Kanal", "upload_date": "20261001", "duration": self.total}
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps(data), stderr="")
        where = Path(args[args.index("-o") + 1]).parent
        (where / "source.info.json").write_text(json.dumps({"title": "Bir podkast", "channel": "Kanal", "upload_date": "20261001", "duration": self.total}))
        REAL_RUN([self.exe, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=10:d=30", "-f", "lavfi", "-i", "sine=frequency=220:d=30",
                  "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(where / "source.mp4")], check=True)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")


REAL_RUN = subprocess.run


def test_a_youtube_link_is_opened_and_only_the_named_part_is_fetched(folder, apis, ffmpeg_ok, monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: [(0, 0, 0, "", ("142.250.0.1", 443))])
    fake = FakeYtDlp(ffmpeg_ok)
    monkeypatch.setattr(subprocess, "run", fake.run)
    apis.words = [{"word": w["text"], "start": w["start"], "end": w["end"]} for w in transcript_of("Birinchi gap juda muhim va hamma buni bilishi kerak.", "Ikkinchi gap suv haqida va uni kam ichamiz.", "Uchinchi gap oxirida bir narsani aytib o'tish kerak.", pause=1.0)]
    tools = studio()
    link = "https://www.youtube.com/watch?v=abc123"
    preview = tools["open_source"](link, from_second=60, to_second=80, dry_run=True)
    assert preview["ok"] and "Bir podkast" in preview["preview"] and preview["cost"] < 0.01
    assert not any("--download-sections" in c for c in fake.calls)                      # a preview fetches nothing
    opened = tools["open_source"](link, from_second=60, to_second=80)
    assert opened["status"] == "completed", opened
    assert opened["offset"] == 52 and opened["channel"] == "Kanal" and opened["uploaded"] == "2026-10-01"     # 8 s around it, so a sentence at its edge is whole
    fetch = next(c for c in fake.calls if "-o" in c)
    assert "*52.00-88.00" in fetch and fetch[fetch.index("--ies") + 1] == "default,-generic" and "--no-config" in fetch
    assert fetch[-2:] == ["--", link] and "--ffmpeg-location" in fetch and not any("cookie" in str(a) for a in fetch)
    assert [c for c in apis.calls if "transcriptions" in c["url"]]
    # the part is here: asked again it costs nothing; the times stay the original's; another part is fetched anew
    again = tools["open_source"](link, from_second=60, to_second=80)
    assert again["cost"] == 0 and sum("-o" in c for c in fake.calls) == 1
    assert "longer than 3 minutes" in tools["cut_clip"](opened["source_id"], from_second=0, to_second=250)["error"]
    outside = tools["cut_clip"](opened["source_id"], from_second=200, to_second=220)
    assert outside["needs"] == "open_source" and "0:52-1:" in outside["error"]
    assert "too short" in tools["open_source"](link, from_second=60, to_second=62)["error"]
    assert "nothing from" in tools["open_source"](link, from_second=400, to_second=420)["error"]
    meta = json.loads((folder / "video" / "work" / opened["source_id"] / "meta.json").read_text())
    assert meta["url"] == link and meta["total"] == 300 and meta["title"] == "Bir podkast"
    fake.total = 4 * 3600
    tools["library"].__globals__["PROBED"].clear()
    assert "longer than 3 hours" in tools["open_source"](link)["error"]


def test_a_refusal_from_a_site_is_told_in_its_own_words(folder, apis, monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: [(0, 0, 0, "", ("142.250.0.1", 443))])
    exe = subtitles_ffmpeg()
    if not exe:
        pytest.skip("no ffmpeg here")
    monkeypatch.setenv("AGENTCO_FFMPEG", exe)
    def refused(args, **kw):
        if any("yt_dlp" in str(a) for a in args[:3]):
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="WARNING: x\nERROR: [youtube] abc: Sign in to confirm you're not a bot\n")
        return REAL_RUN(args, **kw)
    monkeypatch.setattr(subprocess, "run", refused)
    assert "not a bot" in studio()["open_source"]("https://youtu.be/abc")["error"]


@pytest.mark.parametrize("name", ["../../.env", "/etc/passwd", ".env", "notes.txt", "missing.mp4", "sub/dir.mp4"])
def test_a_file_comes_only_from_the_companys_sources_folder(folder, apis, ffmpeg_ok, name):
    sources = folder / "video" / "sources"
    sources.mkdir(parents=True)
    (folder / ".env").write_text("SECRET=1")
    (sources / "notes.txt").write_text("not a video")
    assert "no such video" in studio()["open_source"](name)["error"]
    assert "no such video" in studio()["open_source"](parts=["notes.txt", name])["error"]


def test_parts_sent_one_by_one_become_one_video_whatever_their_size_or_sound(folder, apis, ffmpeg_ok):
    inbox = folder / "video" / "inbox"
    inbox.mkdir(parents=True)
    make = lambda name, *extra: subprocess.run([ffmpeg_ok, "-y", "-loglevel", "error", *extra, "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(inbox / name)], check=True)   # noqa: E731
    make("a-1.mp4", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=4", "-f", "lavfi", "-i", "sine=frequency=220:d=4", "-c:a", "aac", "-shortest")
    make("b-2.mp4", "-f", "lavfi", "-i", "testsrc2=s=640x480:r=25:d=3")                 # another size, and no sound
    make("c-3.mp4", "-f", "lavfi", "-i", "testsrc2=s=720x1280:r=30:d=2", "-f", "lavfi", "-i", "sine=frequency=330:d=2", "-c:a", "aac", "-shortest")
    apis.words = [{"word": "gap.", "start": 1.0, "end": 1.5}]
    tools = studio()
    preview = tools["open_source"](parts=["a-1.mp4", "b-2.mp4", "c-3.mp4"], dry_run=True)
    assert preview["ok"] and preview["cost"] > 0
    opened = tools["open_source"](parts=["a-1.mp4", "b-2.mp4", "c-3.mp4"])
    assert opened["status"] == "completed", opened
    width, height, sound, seconds = picture_of(ffmpeg_ok, folder / "video" / "work" / opened["source_id"] / "source.mp4")
    assert (width, height, sound) == (1920, 1080, True) and seconds == pytest.approx(9, abs=0.5)      # the widest part's shape, as tall as the tallest allows
    assert sorted(p.name for p in (folder / "video" / "work" / opened["source_id"]).iterdir() if p.is_dir()) == []   # the parts' copies are gone
    assert (inbox / "a-1.mp4").is_file()                                                # what was sent stays until its time
    assert opened["title"].endswith("(+2)")
    assert tools["open_source"](parts=["a-1.mp4", "b-2.mp4", "c-3.mp4"])["cost"] == 0   # opened before
    assert "at most" in tools["open_source"](parts=["a-1.mp4"] * 31)["error"]


def test_what_is_not_really_a_video_is_refused_by_its_first_bytes(folder, apis, ffmpeg_ok):
    tools = studio()
    sources = folder / "video" / "sources"
    sources.mkdir(parents=True)
    (sources / "list.mp4").write_text("#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:0\nfile:///etc/passwd\n")   # would read this server's files
    assert "not a video file" in tools["open_source"]("list.mp4")["error"]
    (sources / "real.mp4").symlink_to("/etc/hosts")
    assert "no such video" in tools["open_source"]("real.mp4")["error"]


def test_a_link_is_checked_at_every_redirect_and_its_size_limited(folder, apis, monkeypatch, tmp_path):
    tools = studio()
    source = part(tools, "source")
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: [(0, 0, 0, "", ("10.0.0.9" if host == "inside.example" else "93.184.216.34", 443))])
    class Stream:
        def __init__(self, status, headers=None, chunks=()):
            self.status_code, self.headers, self.chunks = status, headers or {}, chunks
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def iter_bytes(self):
            yield from self.chunks
    answers = {"https://cdn.example/a.mp4": Stream(302, {"location": "https://inside.example/secret"}),
               "https://cdn.example/page": Stream(200, {}, [b"<!doctype html><html>"]),
               "https://cdn.example/big.mp4": Stream(200, {}, [b"\0\0\0\x18ftypmp42" + b"x" * 1024 * 1024] * 3),
               "https://cdn.example/ok.mp4": Stream(200, {}, [b"\0\0\0\x18ftypmp42", b"rest"])}
    monkeypatch.setattr(httpx, "stream", lambda method, url, **k: answers[url])
    target = tmp_path / "got.mp4"
    with pytest.raises(source.__dict__["StudioError"], match="private"):
        source.fetch("https://cdn.example/a.mp4", target)
    with pytest.raises(source.__dict__["StudioError"], match="not give a video"):
        source.fetch("https://cdn.example/page", target)
    assert not target.exists()
    monkeypatch.setenv("VIDEO_MAX_SOURCE_MB", "1")
    with pytest.raises(source.__dict__["StudioError"], match="larger than 1 MB"):
        source.fetch("https://cdn.example/big.mp4", target)
    monkeypatch.delenv("VIDEO_MAX_SOURCE_MB")
    source.fetch("https://cdn.example/ok.mp4", target)
    assert target.read_bytes().startswith(b"\0\0\0\x18ftyp")


# ------------------------------------------------------------------ what the model says is checked

def words_of(text, start=0.0, per=0.4):
    out = []
    for w in text.split():
        out.append({"text": w, "start": round(start, 2), "end": round(start + per - 0.05, 2)})
        start += per
    return out


def transcript_of(*sentences, pause=0.3):
    source_words, at = [], 1.0
    for text in sentences:
        found = words_of(text, at, 0.7)
        source_words += found
        at = found[-1]["end"] + pause
    return source_words


def test_sentences_break_at_punctuation_a_long_pause_and_forty_words(folder):
    source = part(studio(), "source")
    found = source.sentences_of([{"text": "Birinchi", "start": 0, "end": 1}, {"text": "gap.", "start": 1, "end": 2}, {"text": "Ikkinchi", "start": 2, "end": 3},
                                 {"text": "pauza", "start": 4.5, "end": 5}])
    assert [s["text"] for s in found] == ["Birinchi gap.", "Ikkinchi", "pauza"]
    assert len(source.sentences_of([{"text": "so'z", "start": i, "end": i + 0.5} for i in range(41)])) == 2


def test_a_models_clips_are_kept_within_the_video_and_the_rules(folder):
    montage = part(studio(), "montage")
    sentences = [{"index": i, "text": f"Gap {i}.", "start": i * 15.0, "end": i * 15.0 + 14, "words": []} for i in range(12)]
    clips = montage.clean_clips([{"start": 0, "end": 2, "title": "Good", "hook": "h", "score": 9},
                                 {"start": 1, "end": 3, "title": "Overlaps", "hook": "h", "score": 8},
                                 {"start": 5, "end": 5, "title": "Too short", "hook": "h", "score": 8},
                                 {"start": 6, "end": 11, "title": "Too long: cut at a sentence", "hook": "h", "score": 99},
                                 {"start": 500, "end": 900, "title": "Outside", "hook": "h", "score": 5}, "junk"], sentences, sentences)
    assert [c["title"] for c in clips] == ["Good", "Too long: cut at a sentence"]
    assert clips[1]["end"] < 11 and clips[1]["score"] == 10 and clips[1]["to_second"] - clips[1]["from_second"] <= montage.MAX_CLIP + 1


def test_a_part_that_is_itself_cut_from_a_longer_video_has_no_whole_sentence_at_its_edge(folder):
    montage = part(studio(), "montage")
    source = part(studio(), "source")
    words = words_of("yarim gap shu yerda tugaydi.", 0.0) + words_of("Butun gap keyin keladi.", 5.0)
    transcript = {"words": words, "sentences": source.sentences_of(words), "seconds": 10.0}
    _, whole = montage.exact_clip(transcript, 1.0, 9.0)
    assert whole[0]["text"].startswith("yarim")                                         # the file is the whole video: taken whole
    _, cut = montage.exact_clip(transcript, 1.0, 9.0, cut_start=True)
    assert not cut[0]["text"].startswith("yarim") and cut[0]["words"][0]["start"] >= 0.9   # the file starts mid-sentence: cut at a word


def test_a_named_part_takes_a_near_sentence_whole_and_cuts_a_far_one_at_a_word(folder):
    montage = part(studio(), "montage")
    source = part(studio(), "source")
    words = words_of("Bu birinchi gap edi juda uzun bo'lib ketdi deyish mumkin albatta.", 0.0) + words_of("Ikkinchi gap qisqa.", 30.0) + words_of("Uchinchi gap ham qisqa.", 60.0)
    transcript = {"words": words, "sentences": source.sentences_of(words), "seconds": 90.0}
    clip, sentences = montage.exact_clip(transcript, 28.0, 40.0)
    assert [s["text"] for s in sentences] == ["Ikkinchi gap qisqa."] and clip["from_second"] == pytest.approx(29.85)
    _, near = montage.exact_clip(transcript, 1.0, 40.0)                                # 1 s into a sentence: whole
    assert near[0]["text"].startswith("Bu birinchi")
    far = words_of(" ".join(["so'z"] * 60) + ".", 0.0)
    _, cut = montage.exact_clip({"words": far, "sentences": source.sentences_of(far), "seconds": 30.0}, 8.0, 20.0)
    assert cut[0]["words"][0]["start"] >= 7.9                                          # far from its start: cut at a word
    assert montage.exact_clip(transcript, 80.0, 85.0) is None


def test_a_plan_keeps_only_what_can_be_shown_and_ai_videos_only_when_asked(folder, monkeypatch):
    monkeypatch.setenv("VIDEO_IMAGES", "2")
    montage = part(studio(), "montage")
    sentences = [{"index": i, "text": "Shakar va suv haqida gap", "start": i * 5.0, "end": i * 5.0 + 4, "words": []} for i in range(6)]
    data = {"title": "T" * 100, "hook_big": "shakar", "hook_small": "a", "sentences": [{"index": 1, "shot": "close", "emphasis": "shakar"}, {"index": 2, "shot": "zoom", "emphasis": "aytilmagan so'z"}],
            "cards": [{"at": 0, "kind": "pill", "text": "on the first sentence"},
                      {"at": 1, "kind": "title", "headline": "shakar", "tiles": [{"label": "a", "image": "x"}, {"label": "b", "image": "y"}, {"label": "c", "image": "z"}, {"label": "d", "image": "w"}]},
                      {"at": 1, "kind": "pill", "text": "the same sentence again"},
                      {"at": 2, "kind": "broll", "video": "pills in a hand"},
                      {"at": 3, "kind": "list", "items": ["only one"]},
                      {"at": 4, "kind": "stat", "number": "95%", "label": "odam"},
                      {"at": 5, "kind": "pill", "text": "on the last sentence"}, {"at": 77, "kind": "pill", "text": "no such sentence"}, "junk"]}
    plan = montage.clean_plan(data, sentences, 0)
    assert [(c["at"], c["kind"]) for c in plan["cards"]] == [(1, "title"), (4, "stat")]
    tiles = plan["cards"][0]["tiles"]
    assert len(tiles) == 3 and [t["image"] for t in tiles] == ["x", "y", ""] and plan["hook_big"] == "SHAKAR" and len(plan["title"]) == 60
    by_index = {s["index"]: s for s in plan["sentences"]}
    assert by_index[1]["emphasis"] == "shakar" and by_index[2]["emphasis"] == ""       # a word not said has no moment
    assert by_index[2]["shot"] in ("close", "medium") and len(plan["sentences"]) == 6
    assert [c["kind"] for c in montage.clean_plan(data, sentences, 3)["cards"]] == ["title", "broll", "stat"]


def test_words_on_screen_cannot_carry_subtitle_commands(folder):
    render = part(studio(), "render")
    words = [{"text": "{\\fs500}salom", "start": 3.0, "end": 3.5}, {"text": "do'st", "start": 3.5, "end": 4.0}]
    ass = render.build_ass({"hook_big": "{\\p1}HOOK", "hook_small": "a\nb", "sentences": [{"index": 0, "shot": "close", "emphasis": "do'st"}], "cards": []},
                           [{"index": 0, "text": "x", "start": 3.0, "end": 4.0, "words": words}], 0.0, 10.0)
    dialogue = "\n".join(line for line in ass.splitlines() if line.startswith("Dialogue"))
    assert "\\fs500" not in dialogue and "\\p1" not in dialogue and "}p1HOOK" in dialogue and "}a {" in dialogue
    assert render.find_emphasis(words, "DO’ST") == 1 and render.find_emphasis(words, "yo'q") == -1
    assert render.video_kbps(30) == 6000 and render.video_kbps(180) < 2000             # a long clip still fits Telegram


def test_every_card_is_drawn_and_cyrillic_falls_back_to_a_font_that_has_it(folder, tmp_path):
    cards = part(studio(), "cards")
    brand = {"name": "Демо", "handle": "@demo.burger", "cta": "Подписывайтесь", "pitch": "Больше советов", "logo": None}
    made = {"title": {"kind": "title", "headline": "ЧЕТЫРЕ ОШИБКИ", "subline": "каждый день", "tiles": [{"label": "Вода", "image": b"not a picture"}]},
            "list": {"kind": "list", "headline": "UCH XATO", "subline": "", "items": ["O'ziga xos", "Ikkinchi xato"]},
            "stat": {"kind": "stat", "number": "95%", "label": "МАЛО", "subline": ""},
            "pill": {"kind": "pill", "text": "Nega bunday?"}, "brand": {"kind": "brand"}, "end": {"kind": "end"},
            "recap": {"kind": "recap", "tiles": [{"label": "Вода", "image": None}, {"label": "Tuz", "image": None}]}}
    for name, card in made.items():
        assert cards.draw_card(card, str(tmp_path), name, brand) == f"{name}_%02d.png"
        frames = cards.frames_for(card)
        assert len(list(tmp_path.glob(f"{name}_*.png"))) == frames
        assert (tmp_path / f"{name}_{frames - 1:02d}.png").read_bytes() == (tmp_path / f"{name}_{frames - 2:02d}.png").read_bytes()   # all of it has arrived
    assert cards.draw_watermark(str(tmp_path), brand) == "watermark.png"
    assert cards.family_for("League Gothic", "МАЛО") == "Oswald" and cards.family_for("League Gothic", "OZ") == "League Gothic"
    assert cards.family_for("Instrument Serif", "Қўл") == "Inter SemiBold" and cards.family_for("Inter Bold", "Қўл") == "Inter Bold"
    assert cards.plain("oʻgʻ’") == "o'g''"                                              # League Gothic has only the plain apostrophe
    assert all((cards.FONTS / name).is_file() for name in cards.FILES.values())


def test_the_picture_is_darkened_behind_the_words_only_as_much_as_the_clip_needs(folder, tmp_path):
    from PIL import Image
    cards = part(studio(), "cards")
    Image.new("RGB", (64, 36), (10, 10, 10)).save(tmp_path / "dark.png")
    Image.new("RGB", (64, 36), (230, 230, 230)).save(tmp_path / "light.png")
    assert cards.lightness([str(tmp_path / "dark.png")]) < 0.1 < 0.8 < cards.lightness([str(tmp_path / "light.png")])
    assert cards.lightness([]) == 1.0 and cards.lightness(["no such frame"]) == 1.0      # not known: the words must still be read
    def darkest(light):
        with Image.open(tmp_path / cards.draw_scrim(str(tmp_path), light)) as image:
            return image.getchannel("A").getpixel((10, cards.VERTICAL.h - 1))
    assert darkest(0.05) < 40 < 150 < darkest(0.9)


def test_a_title_s_pictures_stay_a_moment_small_when_nothing_follows_at_once(folder):
    render = part(studio(), "render")
    sentences = [{"index": i, "text": "x", "start": i * 5.0, "end": i * 5.0 + 4.5, "words": []} for i in range(6)]
    title = {"at": 1, "kind": "title", "headline": "SUV", "tiles": [{"label": "Suv", "image": "water"}]}
    def kinds(*cards, art={"water": b"picture"}):
        timed = render.time_cards({"cards": list(cards)}, sentences, 0.0, 30.0, None, art, {})
        return [c["card"]["kind"] for c in timed], timed
    shown, timed = kinds(title)
    assert shown == ["title", "recap"] and timed[1]["start"] == timed[0]["end"] and timed[1]["card"]["tiles"][0]["image"] == b"picture"
    assert kinds(title, art={})[0] == ["title"]                                         # no picture was made: nothing to recall
    close = {"at": 2, "kind": "pill", "text": "Nega?"}
    assert kinds(title, close)[0] == ["title", "pill"]                                  # the next card has that place


def on_screen(ass):
    return [line.split(",", 9) for line in ass.splitlines() if line.startswith("Dialogue")]


def said_words(text, start=3.0):
    return [{"text": w, "start": start + i * 0.3, "end": start + 0.3 + i * 0.3} for i, w in enumerate(text.split())]


def test_the_words_hang_from_the_left_and_each_arrives_when_it_is_said(folder):
    render = part(studio(), "render")
    words = said_words("Content is just a vehicle to amplify attention")
    sentence = {"index": 0, "text": "x", "start": 3.0, "end": 5.4, "words": words}
    def edit(accent):
        plan = {"hook_big": "", "hook_small": "", "sentences": [{"index": 0, "shot": "close", "emphasis": "vehicle", "accent": accent}], "cards": []}
        return render.build_ass(plan, [sentence], 0.0, 10.0)
    ass = edit("big")
    styles = [line.split(",") for line in ass.splitlines() if line.startswith("Style:")]
    assert styles and all(s[16] == "0" for s in styles)                                 # no outline anywhere
    events = on_screen(ass)
    formats = part(studio(), "formats")
    assert all(f"\\pos({formats.VERTICAL.text_left}," in e[9] for e in events)
    small, big, after = events
    assert small[3] == "Small" and big[3] == "Big" and after[3] == "Small" and big[9].endswith("}VEHICLE")
    assert "\\t(300,410,\\alpha&H00&\\blur0)" in small[9]                           # 0.3 s after the block begins
    assert small[1] == big[1] == after[1]                                               # all waiting from the start, so nothing moves as words arrive
    assert "VEHICLE" in [e for e in on_screen(edit("bold")) if e[3] == "Bold"][0][9]
    assert "vehicle" in [e for e in on_screen(edit("serif")) if e[3] == "Serif"][0][9]
    pill = on_screen(edit("pill"))
    background = [e for e in pill if e[3] == "Pill"]
    assert len(background) == 1 and background[0][0] == "Dialogue: 0" and "\\p1" in background[0][9] and not [e for e in pill if e[3] == "Big"]
    assert "vehicle" in next(e for e in pill if e[3] == "Small" and "vehicle" in e[9])[9]
    # an accent the plan does not know is the plain big word
    assert [e[3] for e in on_screen(edit("rainbow"))] == ["Small", "Big", "Small"]


def test_a_long_accent_stays_on_the_frame_and_a_crop_never_passes_the_picture(folder):
    render, formats = part(studio(), "render"), part(studio(), "formats")
    long_words = said_words("mustahkamlanayotganligini tushuntirilayotganligini rivojlantirilayotganligini")
    for frame in (formats.VERTICAL, formats.PORTRAIT, formats.WIDE):
        width = frame.text_right - frame.text_left
        for accent, family, least in (("bold", "Inter Bold", 40), ("serif", "Instrument Serif", 44), ("big", "League Gothic", 140)):
            lines = [render._prepare(x, frame) for x in render._lines_of(long_words, 0, 3, accent, frame)]
            assert len(lines) > 1 and [x.get("more") for x in lines][0] is False and all(x["more"] for x in lines[1:])
            for x in lines:
                shown = x.get("text") or " ".join(w["text"] for w in x["words"])
                assert render._measure(shown, x.get("family", family), x["em"]) <= width and (x["em"] >= least or len(x["words"]) == 1)
            assert len(render._blocks_of(lines, frame)) == 1                            # one accent: its rows stay together
        short = render._lines_of(said_words("uch soat"), 0, 2, "bold", frame)
        assert len(short) == 1 and render._prepare(short[0], frame)["em"] == frame.bold_em
        for sw, sh in ((1920, 1080), (855, 481), (853, 480), (1283, 721), (720, 1280), (721, 1281), (1080, 1080), (641, 361), (481, 855)):
            for zoom in (1.0, frame.medium_zoom, frame.close_zoom):
                for x in (0.05, 0.5, 0.95):
                    cw, ch, left, top = render._window(sw, sh, frame, zoom, {"x": x, "y": 0.4})
                    assert 2 <= cw <= sw and 2 <= ch <= sh and left + cw <= sw and top + ch <= sh and left >= 0 and top >= 0
                    assert cw % 2 == 0 and ch % 2 == 0 and cw / ch == pytest.approx(frame.w / frame.h, rel=0.02)


def test_a_long_sentence_comes_in_blocks_that_read_at_a_glance_and_fit_the_band(folder):
    render = part(studio(), "render")
    words = said_words(" ".join(f"soʻz{i}" for i in range(60)))
    plan = {"hook_big": "", "hook_small": "", "sentences": [{"index": 0, "shot": "medium", "emphasis": "soʻz31", "accent": "big"}], "cards": []}
    events = on_screen(render.build_ass(plan, [{"index": 0, "text": "x", "start": 3.0, "end": 21.0, "words": words}], 0.0, 30.0))
    blocks = {}
    for event in events:
        blocks.setdefault(event[1], []).append(event)
    assert len(blocks) >= 5
    for lines in blocks.values():
        assert sum(e[3] == "Small" for e in lines) <= 3 and sum(e[3] == "Big" for e in lines) <= 1
        assert all(int(re.search(r"\\pos\(\d+,(\d+)\)", e[9]).group(1)) <= part(studio(), "formats").VERTICAL.text_bottom + 90 for e in lines)
    assert sum(e[3] == "Big" for e in events) == 1 and events[-1][2] < render.ass_time(30.0)
    rows = render._wrapped(said_words("bir ikki uch toʻrt besh olti yetti sakkiz toʻqqiz oʻn oʻn_bir oʻn_ikki oʻn_uch"))
    assert all(len(row) > 1 for row in rows)                                            # no word left alone


def test_the_hook_keeps_its_case_and_the_plan_its_accent_and_wide_shots(folder):
    montage = part(studio(), "montage")
    sentences = [{"index": i, "text": "bir ikki uch toʻrt", "start": i * 5.0, "end": i * 5.0 + 4, "words": said_words("bir ikki uch toʻrt", i * 5.0)} for i in range(5)]
    def planned(hook, *rows):
        data = {"title": "t", "hook_big": hook, "hook_small": "", "cards": [], "sentences": [{"index": i, **row} for i, row in enumerate(rows)]}
        return montage.clean_plan(data, sentences, 0)
    plan = planned("No Skills", {"shot": "wide", "emphasis": "ikki", "accent": "serif"}, {"shot": "fish-eye", "emphasis": "ikki uch toʻrt", "accent": "rainbow"},
                   {"shot": "close", "emphasis": "ikki uch toʻrt", "accent": "pill"})
    assert plan["hook_big"] == "No Skills" and planned("vehicle")["hook_big"] == "VEHICLE"
    assert [(s["shot"], s["accent"]) for s in plan["sentences"][:1]] == [("wide", "serif")]
    assert plan["sentences"][1]["shot"] in ("close", "medium") and plan["sentences"][1]["accent"] == "big"
    assert plan["sentences"][2]["accent"] == "pill"


# ------------------------------------------------------------------ the whole way, with a real ffmpeg

def wait_for(tools, job):
    deadline = time.time() + 120
    while time.time() < deadline:
        state = tools["job_status"](job)
        if state["status"] != "in_progress":
            return state
        threading.Event().wait(0.1)
    raise AssertionError("still in progress")


def picture_of(exe, path):
    probe = re.sub(r"ffmpeg(\.exe)?$", r"ffprobe\1", exe, flags=re.I)     # ffmpeg.EXE on Windows
    data = json.loads(subprocess.run([probe, "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration", "-of", "json", str(path)],
                                     capture_output=True, text=True).stdout)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    return video["width"], video["height"], any(s["codec_type"] == "audio" for s in data["streams"]), float(data["format"]["duration"])


def gateway(engine, api, monkeypatch):
    from agentco.runtime import telegram as tg
    gw = tg.TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    sent, uploads = [], []
    def call(method, **p):
        sent.append((method, p))
        if method == "getFile":
            return {"file_path": f"files/{p['file_id']}"}
        return {"message_id": len(sent)}
    gw.me, gw.call = {"username": "demo_bot"}, call
    monkeypatch.setattr(tg, "tg_upload", lambda token, method, fields, files, **kw: uploads.append((method, fields, files)))
    return gw, sent, uploads


def message(text=None, n=9, chat=OWNER, **more):
    return {"message_id": n, "chat": {"id": chat, "type": "private"}, "from": {"id": chat, "first_name": "Otabek"}, **({"text": text} if text else {}), **more}


def dm(gw, msg, n=1):
    gw.handle_updates([{"update_id": n, "message": msg}], wait=True)


def test_a_talking_video_the_voice_first_then_the_video_with_wan_to_a_person_in_telegram(folder, apis, ffmpeg_ok, monkeypatch):
    monkeypatch.setenv("VIDEO_CLIP_SECONDS", "6")
    engine, api = company(folder, "real")
    speaker(folder)
    gw, sent, uploads = gateway(engine, api, monkeypatch)
    engine.llm = ScriptedLLM([{"tool": "video:voice_sample", "input": {"script": SCRIPT, "voice_style": "warm", "title": "Bir xato", "caption": "Saqlab qo'ying! #sog'lik"}},
                              "«Bir xato». 480p yoki 720p?"])
    dm(gw, message("/agent marketing.montage uch ta xato haqida video"))
    method, fields, files = uploads[-1]
    assert method == "sendVoice" and files["voice"][0].endswith(".ogg") and "480p" in fields["caption"]
    assert not [c for c in apis.calls if "higgsfield" in c["url"]]                     # no money on the video before they agree
    speech = [c for c in apis.calls if c["url"].endswith("audio/speech")]
    said = speech[0]["json"]                                                           # no own voice: the adverts' woman's voice
    assert len(speech) == 1 and said["voice"] == "Leda" and "Mood: warm" in said["instructions"] and "not like an announcer" in said["instructions"]
    draft = next(p.stem for p in (folder / "video" / "work" / "drafts").glob("*.json"))
    prices = json.loads((folder / "video" / "work" / "drafts" / f"{draft}.json").read_text())
    assert prices["caption"].startswith("Saqlab")

    engine.llm = ScriptedLLM([{"tool": "video:talking_video", "input": {"draft_id": draft, "resolution": "720p", "scene_prompt": "The person speaks in a kitchen", "place": "reels"}}, "Tayyor."])
    dm(gw, message("/agent marketing.montage ha, 720p"), n=2)
    method, fields, files = uploads[-1]
    assert method == "sendVideo" and fields["supports_streaming"] is True and files["video"][1][4:8] == b"ftyp"
    assert (fields["width"], fields["height"]) == (1080, 1920) and fields["duration"] > 0   # drawn in its own shape before it is downloaded
    assert fields["thumbnail"] == "attach://thumb" and files["thumb"][1][:2] == b"\xff\xd8"
    assert len([c for c in apis.calls if c["url"].endswith("audio/speech")]) == 1      # the voice they heard, not a new one
    pieces = [c for c in apis.calls if "wan-3.0/reference-to-video" in c["url"]]
    assert pieces and all(c["json"]["generate_audio"] is False and c["json"]["resolution"] == "720p" and c["json"]["aspect_ratio"] == "9:16"
                          and c["json"]["prompt"] == "The person speaks in a kitchen" and c["json"]["image_urls"] and c["json"]["audio_urls"] for c in pieces)
    assert pieces[0]["headers"]["Authorization"] == "Key kid:hf-secret-key"
    uploaded = [c for c in apis.calls if "generate-upload-url" in c["url"]]
    assert uploaded[0]["headers"] == {"hf-api-key": "kid", "hf-secret": "hf-secret-key", "Content-Type": "application/json"}
    assert uploaded[0]["json"] == {"content_type": "image/jpeg"} and uploaded[-1]["json"] == {"content_type": "audio/wav"}
    assert engine.store.pending_approvals() == [] and engine.store.spent_today() > 0  # no approval; counted
    out = list((folder / "video" / "out").glob("*.mp4"))
    assert len(out) == 1 and (os.stat(out[0]).st_mode & 0o777) == 0o600
    width, height, sound, seconds = picture_of(ffmpeg_ok, out[0])
    assert (width, height, sound) == (1080, 1920, True) and seconds > 3
    # the same video again, by its job; a Reel's and a Story's file; publishing it needs a person
    tools = engine.connector_tools["video"]
    job = out[0].stem
    state = tools["job_status"](job)
    assert "Saqlab qo'ying" in state["notice"] and "$" in state["notice"] and state["said"].startswith("Ko'pchilik")
    engine.llm = ScriptedLLM([{"tool": "video:job_status", "input": {"job_id": job, "send": True}}, "Mana."])
    engine.run("marketing.montage", "yana yubor")
    assert [m["path"] for m in engine.take_media()] == [str(out[0])]
    link = tools["public_link"](job)
    assert link["ok"] and link["link"].startswith("https://cdn.example/") and "url" not in link and "file" not in link   # not sent again as media
    assert tools["public_link"](job)["link"] == link["link"]                            # uploaded once
    assert tools["public_link"](job, story=True)["link"] != link["link"]                # a Story's own file
    put = [c for c in apis.calls if c["method"] == "PUT"][-1]
    assert put["headers"] == {"x-amz-tagging": "a=b"}
    engine.llm = ScriptedLLM([{"tool": "social:publish_post", "input": {"kind": "reel", "media_url": link["link"], "caption": "Bir xato"}}, "Tasdiqqa yubordim."])
    engine.run("marketing.montage", "instagramga qo'y")
    assert json.loads(engine.store.pending_approvals()[0]["payload"])["tool"] == "social:publish_post"
    library = tools["library"]()
    assert library["ready"] is True and library["videos"][0]["title"] == "Bir xato" and library["videos"][0]["kind"] == "talking_video"
    assert library["videos"][0]["cost"] > 0 and library["model"]["name"] == "Wan 3.0"
    assert tools["talking_video"](draft_id="ffffffffffff", place="reels")["error"].startswith("there is no voice sample")
    assert "shorten" in tools["voice_sample"]("so'z " * 400).get("note", "shorten")


def test_a_photo_comes_alive_with_wan_with_nobodys_voice(folder, apis, ffmpeg_ok):
    tools = studio()
    name = sent_photo(folder)
    assert "2 to 30" in tools["photo_video"](name, "it turns", seconds=99)["error"]
    assert studio(place="the moon")["photo_video"](name, "it turns")["needs"] == "place"
    preview = tools["photo_video"](name, "the burger turns slowly", seconds=5, resolution="720p", dry_run=True)
    assert preview["cost"] == 0.5
    done = tools["photo_video"](name, "the burger turns slowly", seconds=5, resolution="720p")
    assert done["status"] == "completed", done
    sent = next(c for c in apis.calls if "wan-3.0/reference-to-video" in c["url"])["json"]
    assert sent["prompt"] == "the burger turns slowly" and sent["duration"] == 5 and sent["resolution"] == "720p" and sent["generate_audio"] is False and "audio_urls" not in sent
    assert done["cost"] == 0.5 and studio_kind(done["file"], folder) == "video"
    assert tools["library"]()["videos"][0]["kind"] == "photo_video"


def test_higgsfields_refusals_are_told_in_words_and_never_carry_a_key(folder, apis, ffmpeg_ok):
    tools = studio()
    name = sent_photo(folder)
    for code, said in ((401, "did not accept the key"), (403, "balance is too low"), (422, "refused it")):
        apis.broke = {"alibaba/wan-3.0": Answer(code, {"detail": "bad request hf-secret-key"})}
        out = tools["photo_video"](name, "it turns")
        assert out["status"] == "failed" and said in out["reason"] and "hf-secret-key" not in json.dumps(out)
    apis.broke = {"api.higgsfield.ai/requests/": Answer(data={"status": "nsfw"})}
    assert "moderation" in tools["photo_video"](name, "it turns")["reason"]


def test_every_place_has_its_shape_and_the_agents_always_ask_for_it(folder):
    places = part(studio(), "formats").PLACES
    assert {name: (p.frame.w, p.frame.h) for name, p in places.items()} == {"reels": (1080, 1920), "story": (1080, 1920), "tiktok": (1080, 1920), "shorts": (1080, 1920),
                                                                           "post": (1080, 1350), "youtube": (1920, 1080)}
    assert places["shorts"].frame.most == 180 and part(studio(), "formats").describe("post") == "Instagram post · 4:5 · 1080×1350"
    contract = {t["name"]: t for t in yaml.safe_load((MARKET / "capabilities" / "video.yaml").read_text())["tools"]}
    for name in ("cut_clip", "talking_video", "photo_video"):
        schema = contract[name]["input_schema"]
        assert schema["properties"]["place"]["enum"] == list(places) and "place" in schema["required"]
    for agent, tool in (("montage", "cut_clip"), ("montage", "talking_video")):          # one editor makes both
        prompt = yaml.safe_load((MARKET / "departments" / "marketing" / "agents" / f"{agent}.yaml").read_text(encoding="utf-8"))["prompt"]
        assert "ALWAYS ask" in prompt["en"] and "Where will this video go" in prompt["en"] and tool in prompt["en"] and "Never assume it" in prompt["en"]
        assert "DOIM" in prompt["uz"] and "Bu videoni qayerga qo'ymoqchisiz" in prompt["uz"] and tool in prompt["uz"]


def test_a_shape_keeps_everything_on_its_frame(folder, tmp_path):
    formats, cards = part(studio(), "formats"), part(studio(), "cards")
    from PIL import Image
    brand = {"name": "Demo", "handle": "@demo.burger", "cta": "Follow us", "pitch": "More every week", "logo": None}
    made = {"title": {"kind": "title", "headline": "UCH KATTA XATO", "subline": "har kuni", "tiles": [{"label": "Suv"}, {"label": "Tuz"}, {"label": "Non"}]},
            "list": {"kind": "list", "headline": "UCH XATO", "subline": "qisqacha", "items": ["Birinchi", "Ikkinchi", "Uchinchi", "To'rtinchi"]},
            "stat": {"kind": "stat", "number": "95%", "label": "odam", "subline": "tashlaydi"}, "end": {"kind": "end"}, "pill": {"kind": "pill", "text": "Nega?"}, "brand": {"kind": "brand"}}
    for frame in (formats.VERTICAL, formats.PORTRAIT, formats.WIDE):
        for name, card in made.items():
            cards.draw_card(card, str(tmp_path), name, brand, frame)
            with Image.open(tmp_path / f"{name}_{cards.frames_for(card) - 1:02d}.png") as image:
                assert image.size == (frame.w, frame.h)
        assert frame.margin < frame.text_right <= frame.w and frame.top < frame.text_top < frame.text_bottom <= frame.h
        with Image.open(tmp_path / cards.draw_scrim(str(tmp_path), 0.5, frame)) as image:
            alpha = image.getchannel("A")
            behind = alpha.getpixel((frame.text_left, frame.text_bottom - 1))
            assert image.size == (frame.w, frame.h) and behind > alpha.getpixel((frame.w // 2, frame.top))   # darker where the words are
    on_right = formats.WIDE.mirrored()
    assert on_right.text_left == 920 and on_right.tag_x == 920 and on_right.face_at == pytest.approx(0.32)
    with Image.open(tmp_path / cards.draw_scrim(str(tmp_path), 0.5, on_right)) as image:
        assert image.getchannel("A").getpixel((1900, 500)) > image.getchannel("A").getpixel((20, 500))
    render = part(studio(), "render")
    ass = render.build_ass({"hook_big": "", "hook_small": "", "sentences": [], "cards": []}, [{"index": 0, "text": "x", "start": 3.0, "end": 4.0, "words": said_words("bir ikki")}], 0.0, 10.0, on_right)
    assert "PlayResX: 1920" in ass and "\\pos(920," in ass


def plan_for(sentences):
    return {"title": "Birinchi lahza", "hook_big": "UCH XATO", "hook_small": "hamma qiladi",
            "sentences": [{"index": s["index"], "shot": ("medium", "close", "wide", "medium")[s["index"] % 4], "emphasis": s["text"].split()[0].strip("."),
                           "accent": ("bold", "pill", "serif", "big")[s["index"] % 4]} for s in sentences],
            "cards": [{"at": 1, "kind": "title", "headline": "SUV", "subline": "kam", "items": [], "number": "", "label": "", "text": "", "video": "",
                       "tiles": [{"label": "Suv", "image": "a glass of water"}]},
                      {"at": 2, "kind": "broll", "video": "water pouring", "headline": "", "subline": "", "items": [], "number": "", "label": "", "text": "", "tiles": []}]}


@pytest.fixture()
def long_video(folder, apis, ffmpeg_ok):
    sources = folder / "video" / "sources"
    sources.mkdir(parents=True)
    subprocess.run([ffmpeg_ok, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=40", "-f", "lavfi", "-i", "sine=frequency=220:d=40",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(sources / "podcast.mp4")], check=True)
    sentences = ["Birinchi gap juda muhim va hamma buni bilishi kerak.", "Ikkinchi gap suv haqida va uni kam ichamiz.",
                 "Uchinchi gap oxirida bir narsani aytib o'tish kerak deb o'ylayman.", "To'rtinchi gap bilan tugatamiz va obuna bo'ling."]
    apis.words = [{"word": w["text"], "start": w["start"], "end": w["end"]} for w in transcript_of(*sentences, pause=1.2)]
    return sources / "podcast.mp4"


def test_a_clip_from_a_long_video_with_cards_ai_video_and_the_brand(folder, apis, long_video, monkeypatch):
    monkeypatch.setenv("VIDEO_BRAND_NAME", "Demo Burger")
    monkeypatch.setenv("VIDEO_BRAND_HANDLE", "@demo.burger")
    monkeypatch.setenv("VIDEO_IMAGES", "1")
    tools = studio()
    assert [s["name"] for s in tools["library"]()["sources"]] == ["podcast.mp4"]
    preview = tools["open_source"]("podcast.mp4", dry_run=True)
    assert preview["ok"] and 0 < preview["cost"] < 0.01 and not [c for c in apis.calls if "transcriptions" in c["url"]]
    opened = tools["open_source"]("podcast.mp4")
    assert opened["status"] == "completed" and opened["sentences"] == 4 and opened["cost"] == 0.05 and "file" not in opened
    sent = next(c for c in apis.calls if c["url"].endswith("audio/transcriptions"))["json"]
    assert sent["model"] == "elevenlabs/scribe-v2" and sent["timestamp_granularities"] == ["word"] and sent["language"] == "en" and sent["input_audio"]["format"] == "mp3"
    source_id = opened["source_id"]
    assert tools["open_source"]("podcast.mp4")["cost"] == 0                            # opened before: nothing to pay
    assert sum("transcriptions" in c["url"] for c in apis.calls) == 1
    listed = tools["library"]()["sources"][0]
    assert listed["name"] == "podcast.mp4" and listed["opened"] is True and listed["source_id"] == source_id and listed["seconds"] == opened["seconds"]

    clips = tools["suggest_clips"](source_id)
    assert [c["clip"] for c in clips["clips"]] == [1] and clips["clips"][0]["title"] == "First moment" and clips["cost"] == 0.01   # the overlap is gone
    assert "there is no clip 9" in tools["cut_clip"](source_id, clip=9)["error"]
    assert "say which" in tools["cut_clip"](source_id)["error"]

    transcript = json.loads((folder / "video" / "work" / source_id / "transcript.json").read_text())
    apis.plan = plan_for(transcript["sentences"])
    done = tools["cut_clip"](source_id, clip=1)
    assert done["status"] == "completed", done
    file = Path(done["file"])
    assert file.parent == folder / "video" / "out" and studio_kind(str(file), folder) == "video"
    width, height, sound, seconds = picture_of(subtitles_ffmpeg(), file)
    assert (width, height, sound) == (1080, 1920, True)
    length = clips["clips"][0]["to_second"] - clips["clips"][0]["from_second"]
    assert seconds == pytest.approx(length + 2.6, abs=0.3)                             # the brand's last card
    assert done["title"] == "First moment" and done["cost"] > 0 and done["notes"] == []     # the moment's own title, as it was offered
    proof = done["proof"]                                                              # "ready" is said with what the file itself measures
    assert (proof["width"], proof["height"], proof["fps"]) == (1080, 1920, 30) and proof["faststart"] is True
    assert proof["seconds"] == pytest.approx(seconds, abs=0.1) and -16 <= proof["lufs"] <= -12 and proof["true_peak"] <= -0.5
    asked_again = tools["job_status"](done["job_id"])
    assert asked_again["proof"] == proof and "1080×1920" in asked_again["notice"] and "LUFS" in asked_again["notice"]
    assert not [c for c in apis.calls if c["url"].endswith("/videos")]                 # AI videos only when asked
    made = tools["library"]()["videos"][0]
    assert made["source"] == "podcast" and re.fullmatch(r"\d+:\d\d-\d+:\d\d", made["part"]) and made["kind"] == "clip" and made["source_id"] == source_id

    # asked to change it: the wish reaches the editor, an AI video only now, and it stays with this clip until taken away
    again = tools["cut_clip"](source_id, clip=1, notes="Add a question tag", ai_video=True)
    assert again["status"] == "completed" and again["job_id"] != done["job_id"]
    plans = [c["json"] for c in apis.calls if c["url"].endswith("chat/completions") and (c["json"].get("response_format") or {}).get("json_schema", {}).get("name") == "edit_plan"]
    assert "Add a question tag" in plans[-1]["messages"][1]["content"] and '"broll"' in plans[-1]["messages"][0]["content"]
    assert '"broll"' not in plans[0]["messages"][0]["content"]
    assert [c for c in apis.calls if c["url"].endswith("/videos")]
    tools["cut_clip"](source_id, clip=1)
    plans = [c["json"] for c in apis.calls if c["url"].endswith("chat/completions") and (c["json"].get("response_format") or {}).get("json_schema", {}).get("name") == "edit_plan"]
    assert "Add a question tag" in plans[-1]["messages"][1]["content"] and '"broll"' in plans[-1]["messages"][0]["content"]


def test_a_finished_video_is_measured_on_the_file_itself(folder, ffmpeg_ok, tmp_path):
    common = part(studio(), "common")
    def make(name, *flags):
        target = tmp_path / name
        subprocess.run([ffmpeg_ok, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=3", "-f", "lavfi", "-i", "sine=frequency=440:d=3",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", *flags, str(target)], check=True)
        return target
    quick = common.measure(str(make("quick.mp4", "-movflags", "+faststart")))
    assert (quick["width"], quick["height"], quick["fps"]) == (320, 240, 25) and quick["seconds"] == pytest.approx(3, abs=0.1)
    assert quick["faststart"] is True and isinstance(quick["lufs"], float) and isinstance(quick["true_peak"], float)
    assert common.measure(str(make("slow.mp4")))["faststart"] is False                 # Telegram shows it as a file until it has all come
    silent = tmp_path / "silent.mp4"
    subprocess.run([ffmpeg_ok, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=2", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", str(silent)], check=True)
    assert common.measure(str(silent))["lufs"] is None                                 # no sound: nothing measured, nothing made up


def test_nothing_is_cut_until_they_say_where_it_goes_and_then_it_has_that_shape(folder, apis, long_video):
    tools = studio(place=None)
    source_id = tools["open_source"]("podcast.mp4")["source_id"]
    tools["suggest_clips"](source_id)
    transcript = json.loads((folder / "video" / "work" / source_id / "transcript.json").read_text())
    apis.plan = plan_for(transcript["sentences"])
    before = len(apis.calls)
    asked = tools["cut_clip"](source_id, clip=1)
    assert asked["needs"] == "place" and "Instagram Reels" in asked["error"] and "ask the person" in asked["error"]
    assert tools["cut_clip"](source_id, clip=1, place="the moon")["needs"] == "place" and tools["cut_clip"](source_id, clip=1, dry_run=True)["needs"] == "place"
    assert len(apis.calls) == before and not list((folder / "video" / "out").glob("*.mp4"))
    assert "Instagram post" in tools["cut_clip"](source_id, clip=1, place="post", dry_run=True)["preview"]

    exe = subtitles_ffmpeg()
    post = tools["cut_clip"](source_id, clip=1, place="post")
    assert post["status"] == "completed" and post["place"] == "post" and picture_of(exe, post["file"])[:2] == (1080, 1350)
    changed = tools["cut_clip"](source_id, clip=1, notes="Add a question tag")           # a change stays where it was going
    assert changed["place"] == "post" and picture_of(exe, changed["file"])[:2] == (1080, 1350)
    wide = tools["cut_clip"](source_id, clip=1, place="YouTube")
    assert wide["place"] == "youtube" and picture_of(exe, wide["file"])[:2] == (1920, 1080)
    plans = [c["json"]["messages"][0]["content"] for c in apis.calls if c["url"].endswith("chat/completions") and (c["json"].get("response_format") or {}).get("json_schema", {}).get("name") == "edit_plan"]
    assert len(plans) == 2 and "Instagram post" in plans[0]                              # another shape is the same edit: not planned or paid for again
    wished = [c["json"]["messages"][1]["content"] for c in apis.calls if c["url"].endswith("chat/completions") and (c["json"].get("response_format") or {}).get("json_schema", {}).get("name") == "edit_plan"][-1]
    assert "Add a question tag" in wished and "THE PLAN OF THE PREVIOUS VERSION" in wished
    assert sum("image_config" in (c.get("json") or {}) for c in apis.calls) == 1         # the picture was bought once
    made = tools["library"]()["videos"][0]                                               # a change by the times library gives is a change to this clip
    again = tools["cut_clip"](source_id, from_second=made["from_second"], to_second=made["to_second"], notes="Bigger hook")
    assert again["place"] == "youtube" and picture_of(exe, again["file"])[:2] == (1920, 1080)
    latest = [c["json"]["messages"][1]["content"] for c in apis.calls if c["url"].endswith("chat/completions") and (c["json"].get("response_format") or {}).get("json_schema", {}).get("name") == "edit_plan"][-1]
    assert "Add a question tag" in latest and "Bigger hook" in latest
    assert tools["library"]()["videos"][0]["place"] == "youtube"
    assert "YouTube · 16:9 · 1920×1080" in tools["job_status"](wide["job_id"])["notice"]
    assert "16:9" in tools["public_link"](wide["job_id"])["error"]                       # not the shape of a Reel
    assert "4:5" in tools["public_link"](post["job_id"], story=True)["error"]            # nor of a Story
    assert tools["public_link"](post["job_id"])["ok"] is True
    story = tools["cut_clip"](source_id, clip=1, place="story")
    assert picture_of(exe, story["file"])[:2] == (1080, 1920)


def test_the_picture_stays_with_the_sound_to_the_end_of_a_clip(folder, ffmpeg_ok, tmp_path):
    from PIL import Image
    exe = subtitles_ffmpeg()
    render, formats = part(studio(), "render"), part(studio(), "formats")
    source = tmp_path / "clock.mp4"                                                     # a white bar whose edge is at 60 pixels a second: the picture tells its own time
    subprocess.run([exe, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=black:s=1280x720:r=30:d=22", "-f", "lavfi", "-i", "color=white:s=1280x720:r=30:d=22",
                    "-f", "lavfi", "-i", "sine=frequency=220:d=22", "-filter_complex", "[0:v][1:v]overlay=x='-1280+t*60':eval=frame[v]", "-map", "[v]", "-map", "2:a",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(source)], check=True)
    starts = [0.0, 0.83, 1.71, 2.57, 3.49, 4.31, 5.23, 6.11, 7.03, 7.87, 8.79, 9.67, 10.51, 11.43, 12.29, 13.21, 14.07, 14.99, 15.83, 16.77, 17.63, 18.51]
    sentences = [{"index": i, "text": "bir", "start": a, "end": (starts[i + 1] if i + 1 < len(starts) else 20.0) - 0.05, "words": [{"text": "bir", "start": a, "end": a + 0.2}]} for i, a in enumerate(starts)]
    plan = {"hook_big": "", "hook_small": "", "cards": [], "sentences": [{"index": i, "shot": "wide", "emphasis": "", "accent": "big"} for i in range(len(starts))]}
    target = tmp_path / "out.mp4"
    render.render_clip(str(source), {"from_second": 0.0, "to_second": 20.0}, sentences, plan, [{"start": 0.0, "end": 20.0, "face": {"x": 0.5, "y": 0.4, "h": 0.3}}], target, None, frame=formats.WIDE)
    shot = tmp_path / "shot.png"
    subprocess.run([exe, "-y", "-loglevel", "error", "-ss", "19.5", "-i", str(target), "-frames:v", "1", str(shot)], check=True)
    with Image.open(shot) as image:
        row = image.convert("L").crop((0, 1000, 1920, 1001)).tobytes()
    shown = max(i for i, v in enumerate(row) if v > 100) / 1.5 / 60
    assert shown == pytest.approx(19.5, abs=0.1)


def test_an_album_keeps_its_other_parts_when_one_cannot_be_fetched(folder, apis, monkeypatch):
    from collections import deque
    from agentco.runtime.api import FrontError
    engine, api = company(folder, "real")
    gw, sent, uploads = gateway(engine, api, monkeypatch)
    chat = str(OWNER)
    part_of = lambda n: {"chat": {"id": OWNER, "type": "private"}, "media_group_id": "g1", "video": {"file_id": f"f{n}", "file_size": 10}, "message_id": n}   # noqa: E731
    gw._waiting[chat] = deque([(None, part_of(2)), (None, part_of(3)), (None, part_of(4))])
    monkeypatch.setattr(time, "sleep", lambda s: None)
    kept = []
    def keep_one(chat_id, file, who, msg):
        if file["file_id"] == "f3":
            raise FrontError("📎 qayta yuboring", "file_failed")
        kept.append(file["file_id"])
        gw._kept.setdefault(chat_id, []).append(("video", file["file_id"], None))
    monkeypatch.setattr(gw, "_keep_one", keep_one)
    count = gw._keep_sent(part_of(1), {"kind": "video", "file_id": "f1", "size": 10}, {"name": "Otabek"}, "marketing.montage")
    assert kept == ["f1", "f2", "f4"] and count == 3                                    # the broken part is told, the ones after it still go
    assert any("qayta yuboring" in str(p.get("text")) for _, p in sent)


def test_a_finished_video_that_cannot_go_is_never_called_ready(folder, apis, monkeypatch):
    from agentco.runtime import telegram as tg
    engine, api = company(folder, "real")
    gw, sent, uploads = gateway(engine, api, monkeypatch)
    out = folder / "video" / "out"
    out.mkdir(parents=True)
    video = out / "abcabcabcabc.mp4"
    video.write_bytes(b"\0\0\0\x18ftyp")
    tries = []
    def refused(token, method, fields, files, **kw):
        tries.append(method)
        raise tg.TelegramError(method, "Bad Gateway", 502)
    monkeypatch.setattr(tg, "tg_upload", refused)
    state = {"status": "completed", "file": str(video), "notice": "✅ «Bir xato» · 20 s · about $1.00"}
    gw._job_ended(str(OWNER), message("x"), None, {"job": "abcabcabcabc", "agent": "marketing.montage"}, state)
    words = [str(p.get("text")) for _, p in sent]
    assert len(tries) >= 3 and not any("Bir xato" in w for w in words) and any(w.startswith("🎥") for w in words)   # tried, and told as it is
    sent.clear()
    gw.send_media(str(OWNER), [{"kind": "video", "path": str(video)}], caption="Tayyor")   # with an answer: the same
    assert any(str(p.get("text")).startswith("🎥") for _, p in sent)


def test_work_asked_after_twice_is_watched_once_and_asking_sends_nothing(folder, apis, ffmpeg_ok, monkeypatch):
    from agentco.runtime import telegram as tg
    engine, api = company(folder, "real")
    gw, sent, uploads = gateway(engine, api, monkeypatch)
    out = folder / "video" / "out"
    out.mkdir(parents=True)
    video = out / "abcabcabcabc.mp4"
    video.write_bytes(b"\0\0\0\x18ftyp")
    go = threading.Event()
    def state(job_id, send=None):
        go.wait(5)
        return {"status": "completed", "file": str(video), "notice": "✅ tayyor"} if send else {"status": "completed"}
    engine.connector_tools["video"] = dict(engine.connector_tools["video"], job_status=state)
    monkeypatch.setattr(tg, "JOB_WATCH_SECONDS", 0)
    job = {"kind": "job", "job": "abcabcabcabc", "agent": "marketing.montage"}
    gw._watch_job(message("x"), job)
    gw._watch_job(message("x"), job)
    go.set()
    deadline = time.time() + 5
    while not uploads and time.time() < deadline:
        threading.Event().wait(0.01)
    threading.Event().wait(0.3)
    assert len(uploads) == 1
    tools = studio()
    job_id = "aaaaaaaaaaaa"
    (folder / "video" / "jobs").mkdir(parents=True, exist_ok=True)
    (folder / "video" / "jobs" / f"{job_id}.json").write_text(json.dumps({"job_id": job_id, "kind": "clip", "status": "completed", "file": str(video), "spent": 0.1}))
    assert "file" not in tools["job_status"](job_id) and tools["job_status"](job_id, send=True)["file"] == str(video)


def test_words_on_screen_are_cut_at_a_word_and_a_number_is_never_cut(folder):
    montage = part(studio(), "montage")
    assert montage._short("Muvaffaqiyat Sirlari Haqida", 24) == "Muvaffaqiyat Sirlari"
    assert montage._short("Sog'lom ovqatlanish", 18) == "Sog'lom" and montage._short("Qisqa", 18) == "Qisqa"
    sentences = [{"index": i, "text": "bir", "start": i * 5.0, "end": i * 5.0 + 4, "words": []} for i in range(5)]
    cards = montage.clean_cards([{"at": 1, "kind": "stat", "number": "1 500 000", "label": "so'm"}, {"at": 2, "kind": "stat", "number": "95%", "label": "odam"},
                                 {"at": 3, "kind": "list", "headline": "x", "items": "not a list"}, {"at": [1], "kind": "pill", "text": "y"}], sentences, 0)
    assert [(c["at"], c["number"]) for c in cards] == [(2, "95%")]


def test_a_part_at_the_end_of_a_video_a_short_part_and_a_video_with_no_sound(folder, apis, long_video, ffmpeg_ok, tmp_path):
    tools = studio()
    source_id = tools["open_source"]("podcast.mp4")["source_id"]
    meta_path = folder / "video" / "work" / source_id / "meta.json"
    meta = json.loads(meta_path.read_text())
    meta["total"] = meta["seconds"] + 0.4                                               # what a site says and what the file is differ a little
    meta_path.write_text(json.dumps(meta))
    transcript = json.loads((folder / "video" / "work" / source_id / "transcript.json").read_text())
    apis.plan = plan_for(transcript["sentences"])
    last_second = meta["total"]
    answer = tools["cut_clip"](source_id, from_second=last_second - 20, to_second=last_second, dry_run=True)
    assert answer.get("ok") is True, answer
    said = transcript["sentences"][0]
    short = tools["cut_clip"](source_id, from_second=said["start"] + 0.4, to_second=said["start"] + 5.5, dry_run=True)
    assert short.get("ok") is True or "at least 3" in short["error"]
    part_ = part(studio(), "source")
    silent = tmp_path / "silent.mp4"
    subprocess.run([ffmpeg_ok, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=10:d=2", "-c:v", "libx264", "-preset", "ultrafast", str(silent)], check=True)
    assert part_.transcribe(str(silent), "uz")["sentences"] == []                       # no sound: nobody speaks, and an advert can still be made of it
    assert part(studio(), "source").FORMAT.count("1920") == 6                            # a tall video's 1080p is 1920 high, in each of the three choices


def test_a_refused_new_opening_keeps_what_was_opened_and_the_language_can_be_corrected(folder, apis, long_video, monkeypatch):
    tools = studio()
    opened = tools["open_source"]("podcast.mp4")
    source_id = opened["source_id"]
    folder_of = folder / "video" / "work" / source_id
    assert tools["open_source"]("podcast.mp4")["cost"] == 0
    source = part(tools, "source")
    common = part(tools, "common")
    def refuses(*a, **k):
        raise common.StudioError("no speech was found in this video")
    real = source.transcribe
    monkeypatch.setattr(source, "transcribe", refuses)
    failed = tools["open_source"]("podcast.mp4", language="ru")
    assert failed["ok"] is False and failed["status"] == "failed"
    assert (folder_of / "transcript.json").is_file() and json.loads((folder_of / "meta.json").read_text())["language"] == "en"     # still there
    assert not (folder / "video" / "work" / f"{source_id}.new").exists()
    monkeypatch.setattr(source, "transcribe", real)
    again = tools["open_source"]("podcast.mp4", language="ru")
    assert again["cost"] > 0 and json.loads((folder_of / "meta.json").read_text())["language"] == "ru"
    assert tools["open_source"]("podcast.mp4", language="ru")["cost"] == 0
    assert tools["open_source"]("podcast.mp4")["cost"] == 0                              # not named: as it is


def render_window_stays_in(render, areas, formats):
    """A crop in any shape keeps inside the part's real picture, wherever the speaker is."""
    tall = areas[0]
    for frame in (formats.VERTICAL, formats.PORTRAIT, formats.WIDE):
        for x in (0.0, 0.5, 1.0):
            cw, ch, left, top = render.window_in(render.area_at(areas, 1.0), 1920, 1080, frame, 1.0, {"x": x, "y": 0.4})
            assert tall["x"] <= left and left + cw <= tall["x"] + tall["w"] and tall["y"] <= top and top + ch <= tall["y"] + tall["h"]
    return render.area_at(areas, 999) is areas[-1] and render.area_at(None, 1.0) is None


def test_videos_of_different_shapes_join_in_the_widest_and_a_tall_part_is_not_made_tiny(folder, apis, ffmpeg_ok):
    tools = studio()
    source, exe = part(tools, "source"), subtitles_ffmpeg()
    inbox = folder / "video" / "inbox"
    inbox.mkdir(parents=True)
    def video(name, size):
        subprocess.run([exe, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30:d=12", "-f", "lavfi", "-i", "sine=frequency=220:d=12", "-c:v", "libx264",
                        "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(inbox / name)], check=True)
    video("tall.mp4", "720x1280")                                                       # tall first: the picture still takes the wide one's shape
    video("wide.mp4", "1280x720")
    target = folder / "joined.mp4"
    assert source.mixed_shapes([inbox / "tall.mp4", inbox / "wide.mp4"]) is True and source.mixed_shapes([inbox / "wide.mp4", inbox / "wide.mp4"]) is False
    source.join_parts([inbox / "tall.mp4", inbox / "wide.mp4"], target)
    assert picture_of(exe, target)[:2] == (1920, 1080)
    words = [f"so'z{i}" for i in range(60)]
    apis.words = [{"word": w, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, w in enumerate(words)]
    opened = tools["open_source"](parts=["tall.mp4", "wide.mp4"])
    assert opened["status"] == "completed", opened
    meta = json.loads((folder / "video" / "work" / opened["source_id"] / "meta.json").read_text())
    transcript = json.loads((folder / "video" / "work" / opened["source_id"] / "transcript.json").read_text())
    areas = meta["areas"]
    assert [(a["w"], a["h"]) for a in areas] == [(606, 1080), (1920, 1080)] and areas[0]["x"] == (1920 - 606) // 2 and areas[1]["from"] == pytest.approx(12, abs=0.2)
    assert render_window_stays_in(part(tools, "render"), areas, part(tools, "formats"))
    apis.plan = {"title": "t", "hook_big": "", "hook_small": "", "cards": [], "sentences": [{"index": s["index"], "shot": "wide", "emphasis": "", "accent": "big"} for s in transcript["sentences"]]}
    render = part(tools, "render")
    plans = []
    real = render.render_clip
    render.render_clip = lambda video, clip, sentences, plan, *a, **k: (plans.append(plan), real(video, clip, sentences, plan, *a, **k))[1]
    try:
        done = tools["cut_clip"](opened["source_id"], from_second=0, to_second=opened["seconds"])
    finally:
        render.render_clip = real
    assert done["status"] == "completed", done
    assert {s["shot"] for s in plans[0]["sentences"]} == {"medium"}


def test_a_model_that_says_nothing_is_asked_again_and_the_person_is_never_left_in_silence(folder):
    engine, _ = company(folder)
    engine.llm = ScriptedLLM(["", "Mana javob."])
    assert engine.run("marketing.montage", "salom").text == "Mana javob."
    engine.llm = ScriptedLLM(["", " "])
    from agentco.runtime.engine import EmptyAnswer
    with pytest.raises(EmptyAnswer):            # this platform fails the turn (tests/test_empty_answer.py): the front tells the person
        engine.run("marketing.montage", "salom")


def is_ad_plan(call):
    wanted = (call["json"] or {}).get("response_format")
    return isinstance(wanted, dict) and wanted["json_schema"]["name"] == "ad_plan"


def ad_plan(ai=1):
    scene = {"from_second": 0, "to_second": 0, "focus_x": 0.5, "focus_y": 0.5, "frame_second": 0, "prompt": "", "text": "", "emphasis": "", "accent": "big"}
    scenes = [{**scene, "kind": "footage", "from_second": 0.5, "to_second": 3.5},
              {**scene, "kind": "footage", "from_second": 4.0, "to_second": 7.0, "text": "Rangli listlar har qanday hovliga", "emphasis": "Rangli listlar", "accent": "bold"},
              {**scene, "kind": "ai", "frame_second": 2.0, "prompt": "A slow glide along it.", "text": "Yillar davomida xizmat qiladi", "emphasis": "xizmat", "accent": "pill"},
              {**scene, "kind": "footage", "from_second": 8.0, "to_second": 11.0, "text": "Sifat ko'rinib turadi", "emphasis": "Sifat", "accent": "big"},
              {**scene, "kind": "ai", "frame_second": 3.0, "prompt": "A second one, more than was paid for.", "text": "", "emphasis": "", "accent": "big"},
              {**scene, "kind": "footage", "from_second": 11.0, "to_second": 14.0, "text": "Bugun qo'ng'iroq qiling", "emphasis": "", "accent": "serif"}]
    return {"product": "Coloured corrugated sheets for fences", "title": "Rangli listlar", "caption": "Hovlingiz uchun. #tunika", "hook_big": "Mustahkam", "hook_small": "Hovlingiz uchun",
            "music": "Warm modern groove, instrumental.", "scenes": scenes,
            "cards": [{"at": 3, "kind": "list", "headline": "NEGA BIZ", "subline": "", "items": ["Rangli", "Mustahkam"], "text": ""}, {"at": 99, "kind": "pill", "headline": "", "subline": "", "items": [], "text": "yo'q"}]}


@pytest.fixture()
def silent_video(folder, apis, ffmpeg_ok):
    inbox = folder / "video" / "inbox"
    inbox.mkdir(parents=True)
    subprocess.run([ffmpeg_ok, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=16", "-f", "lavfi", "-i", "anoisesrc=a=0.01:d=16", "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", "-shortest", str(inbox / "fence.mp4")], check=True)
    apis.words = [{"word": "[background", "start": 0.1, "end": 0.5}, {"word": "noise]", "start": 0.5, "end": 15.0}]
    apis.ad = ad_plan()
    return inbox / "fence.mp4"


def test_a_video_where_nobody_speaks_becomes_an_advert_written_from_what_it_shows(folder, apis, silent_video):
    tools = studio(place=None)
    opened = tools["open_source"]("fence.mp4")
    assert opened["status"] == "completed" and opened["speech"] is False and opened["sentences"] == 0
    source_id = opened["source_id"]
    assert tools["cut_clip"](source_id, from_second=0, to_second=10, place="reels")["needs"] == "ad_video"
    assert tools["suggest_clips"](source_id)["needs"] == "ad_video"
    before = len(apis.calls)
    assert tools["ad_video"](source_id, place="reels")["needs"] == "brief"
    assert tools["ad_video"](source_id, brief="Tunikani reklama qil")["needs"] == "place"
    assert "5 to" in tools["ad_video"](source_id, brief="x", place="reels", seconds=2)["error"]
    assert tools["ad_video"](source_id, brief="x", place="reels", ai_videos=2, dry_run=True)["cost"] == pytest.approx(0.03 + 2 * 0.12 + 0.04)
    assert len(apis.calls) == before                                                    # not a cent before it is asked for properly

    done = tools["ad_video"](source_id, brief="Tunikani reklama qil, yaxshi AI videolar bilan", place="reels", ai_videos=1, seconds=20)
    assert done["status"] == "completed", done
    assert done["product"].startswith("Coloured") and done["caption"].startswith("Hovlingiz") and done["place"] == "reels" and done["notes"] == []
    exe = subtitles_ffmpeg()
    width, height, sound, seconds = picture_of(exe, done["file"])
    assert (width, height, sound) == (1080, 1920, True) and seconds == pytest.approx(3 + 3 + 4 + 3 + 3, abs=0.3)   # the one AI video paid for, the second left out
    assert studio_kind(done["file"], folder) == "video"
    plan_call = next(c for c in apis.calls if is_ad_plan(c))
    pictures = [x for x in plan_call["json"]["messages"][1]["content"] if x["type"] == "image_url"]
    assert len(pictures) == 14 and "Tunikani reklama qil" in plan_call["json"]["messages"][1]["content"][-1]["text"]    # it looks at the footage
    assert '"tunika"' in plan_call["json"]["messages"][0]["content"] and "No prices" in plan_call["json"]["messages"][0]["content"]
    films = [c["json"] for c in apis.calls if c["url"].endswith("/videos")]
    assert len(films) == 1 and films[0]["frame_images"][0]["frame_type"] == "first_frame" and films[0]["frame_images"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert films[0]["aspect_ratio"] == "9:16" and "A slow glide" in films[0]["prompt"] and "no people" in films[0]["prompt"] and films[0]["generate_audio"] is False
    music = [c["json"] for c in apis.calls if (c["json"] or {}).get("stream")]
    assert len(music) == 1 and music[0]["model"] == "google/lyria-3-clip-preview" and "no vocals" in music[0]["messages"][0]["content"]
    assert done["cost"] > 0.15
    assert tools["library"]()["videos"][0]["kind"] == "ad" and tools["library"]()["videos"][0]["place"] == "reels"

    wide = tools["ad_video"](source_id, place="youtube")                                # another shape: the same plan and music, only its own AI video is new
    assert wide["status"] == "completed", wide
    assert picture_of(exe, wide["file"])[:2] == (1920, 1080) and wide["product"] == done["product"]
    assert len([c for c in apis.calls if (c["json"] or {}).get("stream")]) == 1 and len([c for c in apis.calls if c["url"].endswith("/videos")]) == 2
    assert sum(is_ad_plan(c) for c in apis.calls) == 1
    changed = tools["ad_video"](source_id, notes="A bigger hook")                        # a change: the plan is shown, the wish followed, the place kept
    assert changed["place"] == "youtube"
    last = [c for c in apis.calls if is_ad_plan(c)][-1]["json"]["messages"][1]["content"][-1]["text"]
    assert "A bigger hook" in last and "THE PLAN OF THE PREVIOUS VERSION" in last


def test_an_advert_still_comes_without_its_music_or_ai_video_and_says_so(folder, apis, silent_video):
    tools = studio(place=None)
    source_id = tools["open_source"]("fence.mp4")["source_id"]
    apis.broke = {"google/lyria-3-clip-preview": Answer(500, {"error": {"message": "busy"}}), "/videos": Answer(500, {"error": {"message": "busy"}})}
    done = tools["ad_video"](source_id, brief="Reklama", place="post", ai_videos=1)
    assert done["status"] == "completed", done
    assert len(done["notes"]) == 2 and any("music" in n for n in done["notes"]) and any("AI video" in n for n in done["notes"])
    width, height, sound, seconds = picture_of(subtitles_ffmpeg(), done["file"])
    assert (width, height, sound) == (1080, 1350, True) and seconds == pytest.approx(16, abs=0.3)   # a moment of the footage in the AI video's place


def band_level(exe, path, hz):
    """How loud the sound is around one pitch, in dB: the fake voice is a 200 Hz tone, the fake music 330 Hz."""
    done = subprocess.run([exe, "-hide_banner", "-i", str(path), "-vn", "-af", f"bandpass=f={hz}:width_type=h:w=40,volumedetect", "-f", "null", "-"],
                          capture_output=True, text=True)
    return float(re.search(r"mean_volume: (-?[\d.]+) dB", done.stderr)[1])


def voiced_plan():
    plan = ad_plan()
    lines = ["Hovlingizga rang kiriting.", "Rangli listlar yillar xizmat qiladi.", "", "Sifati ko'rinib turibdi.", "", "Bugun qo'ng'iroq qiling."]
    for scene, line in zip(plan["scenes"], lines):
        scene["voiceover"] = line
    return plan


def test_a_womans_voice_reads_the_advert_only_when_asked_and_the_music_goes_under_it(folder, apis, silent_video):
    tools = studio(place=None)
    source_id = tools["open_source"]("fence.mp4")["source_id"]
    apis.ad = voiced_plan()
    before = len(apis.calls)
    assert tools["ad_video"](source_id, brief="x", place="reels", voice=True, dry_run=True)["cost"] == pytest.approx(0.03 + 0.04 + 0.01)
    assert len(apis.calls) == before                                                    # nothing paid for before it is asked for properly

    done = tools["ad_video"](source_id, brief="Tunikani reklama qil, ayol ovozi bilan", place="reels", voice=True)
    assert done["status"] == "completed", done
    assert done["notes"] == []
    system = next(c for c in apis.calls if is_ad_plan(c))["json"]["messages"][0]["content"]
    assert "woman's voice-over" in system and "There is no voice" not in system
    speech = [c["json"] for c in apis.calls if c["url"].endswith("audio/speech")]
    assert len(speech) == 1
    assert speech[0]["voice"] == "Despina" and speech[0]["model"] == "google/gemini-3.8-flash-tts"       # a woman's ready-made voice
    assert "woman" in speech[0]["instructions"] and "robot" in speech[0]["instructions"]                  # told to sound like a person
    assert speech[0]["input"] == "Hovlingizga rang kiriting. Rangli listlar yillar xizmat qiladi. Sifati ko'rinib turibdi. Bugun qo'ng'iroq qiling."
    assert done["said"] == speech[0]["input"]                                           # the caption is written from what is said
    width, height, sound, seconds = picture_of(subtitles_ffmpeg(), done["file"])
    assert (width, height, sound) == (1080, 1920, True) and seconds == pytest.approx(12, abs=0.3)

    wide = tools["ad_video"](source_id, place="youtube")                                # another shape: the voice stays and is not bought again
    assert wide["status"] == "completed" and wide["notes"] == []
    assert len([c for c in apis.calls if c["url"].endswith("audio/speech")]) == 1
    silent = tools["ad_video"](source_id, place="youtube", voice=False)                 # taken away
    assert silent["status"] == "completed"
    assert "There is no voice" in [c for c in apis.calls if is_ad_plan(c)][-1]["json"]["messages"][0]["content"]
    assert len([c for c in apis.calls if c["url"].endswith("audio/speech")]) == 1
    exe = subtitles_ffmpeg()
    assert band_level(exe, done["file"], 200) > band_level(exe, silent["file"], 200) + 10      # she is heard in the file itself
    assert band_level(exe, done["file"], 330) < band_level(exe, silent["file"], 330) - 3       # and the music stepped back under her


def test_an_advert_whose_voice_cannot_be_made_still_comes_with_its_music_and_says_so(folder, apis, silent_video, monkeypatch):
    monkeypatch.setenv("VIDEO_VOICEOVER_VOICE", "Kore")
    tools = studio(place=None)
    source_id = tools["open_source"]("fence.mp4")["source_id"]
    apis.ad = voiced_plan()
    apis.broke = {"audio/speech": Answer(400, {"error": {"message": "unknown voice"}})}
    done = tools["ad_video"](source_id, brief="Reklama", place="post", voice=True)
    assert done["status"] == "completed", done
    assert len(done["notes"]) == 1 and "voice" in done["notes"][0] and "unknown voice" in done["notes"][0]
    assert next(c for c in apis.calls if c["url"].endswith("audio/speech"))["json"]["voice"] == "Kore"   # the company's own choice
    assert picture_of(subtitles_ffmpeg(), done["file"])[2] is True                     # the music is still there


def test_a_voice_asked_for_with_no_words_written_for_it_is_said_not_silently_left_out(folder, apis, silent_video):
    tools = studio(place=None)
    source_id = tools["open_source"]("fence.mp4")["source_id"]
    apis.ad = ad_plan()                                                                 # the model wrote no voiceover lines
    done = tools["ad_video"](source_id, brief="Reklama", place="reels", voice=True)
    assert done["status"] == "completed", done
    assert len(done["notes"]) == 1 and "no words" in done["notes"][0]
    assert not [c for c in apis.calls if c["url"].endswith("audio/speech")]            # nothing paid for a voice with nothing to say


def test_a_voice_longer_than_the_advert_is_read_a_little_faster_then_the_last_scene_held():
    advert = part(studio(), "advert")
    assert advert.voice_fit(8.0, 12.0) == (1.0, 0.0)                                   # it fits: as it was read
    tempo, extra = advert.voice_fit(11.5, 12.0)
    assert 1.0 < tempo <= advert.MAX_TEMPO and extra == 0.0                             # a little faster, never a chipmunk
    tempo, extra = advert.voice_fit(20.0, 12.0)
    assert tempo == advert.MAX_TEMPO and extra > 0
    assert 20.0 / tempo + advert.VOICE_LEAD + advert.VOICE_TAIL == pytest.approx(12.0 + extra, abs=0.02)   # the last scene is held until it ends


def test_the_advert_keeps_to_the_footage_and_the_rules(folder):
    advert = part(studio(), "advert")
    plan = advert.clean_ad(ad_plan(), 16.0, 1, 30.0)
    assert [s["kind"] for s in plan["scenes"]] == ["footage", "footage", "ai", "footage", "footage"]
    far = ad_plan()
    far["scenes"][0].update(from_second=500, to_second=900)
    far["scenes"][1].update(from_second=1, to_second=60, emphasis="aytilmagan")
    cleaned = advert.clean_ad(far, 16.0, 0, 30.0)
    assert cleaned["scenes"][0]["from_second"] + cleaned["scenes"][0]["seconds"] <= 16.0 and cleaned["scenes"][1]["seconds"] <= advert.MAX_SCENE and cleaned["scenes"][1]["emphasis"] == ""
    assert all(s["kind"] == "footage" for s in cleaned["scenes"])                       # none paid for, none made
    with pytest.raises(part(studio(), "common").StudioError, match="no scenes"):
        advert.clean_ad({"scenes": []}, 16.0, 0, 30.0)
    ending_on_ai = ad_plan()
    ending_on_ai["scenes"] = [ending_on_ai["scenes"][0], ending_on_ai["scenes"][1], ending_on_ai["scenes"][2]]
    assert advert.clean_ad(ending_on_ai, 16.0, 1, 30.0)["scenes"][-1]["kind"] == "footage"   # it ends on what is real
    sentences, shown = advert.timeline(plan, 16.0)
    assert [s["index"] for s in sentences] == [1, 2, 3, 4] and sentences[0]["words"][0]["start"] >= 3.0 and sentences[-1]["words"][-1]["end"] <= 16.0
    assert {c["at"] for c in shown["cards"]} == {3}                                     # a scene that does not exist has no card
    assert advert.music_model(30) == "google/lyria-3-clip-preview" and advert.music_model(45) == "google/lyria-3-pro-preview"


def test_higgsfield_s_key_may_come_as_its_console_gives_it(folder, monkeypatch):
    tools = studio()
    common = part(tools, "common")
    needs = tools["library"].__globals__["_needs_higgsfield"]
    assert common.higgsfield_pair() == ("kid", "hf-secret-key") and needs() is None
    monkeypatch.delenv("HIGGSFIELD_KEY_ID")
    monkeypatch.delenv("HIGGSFIELD_KEY_SECRET")
    assert common.higgsfield_pair() == ("", "") and needs()["needs"] == ["HIGGSFIELD_KEY_ID", "HIGGSFIELD_KEY_SECRET"]
    monkeypatch.setenv("HF_CREDENTIALS", "half-only")
    assert common.higgsfield_pair() == ("", "") and needs() is not None
    monkeypatch.setenv("HF_CREDENTIALS", " the-id:the:secret ")
    assert common.higgsfield_pair() == ("the-id", "the:secret") and needs() is None      # a secret may hold a colon, and it is only ever read
    assert common._higgsfield_keys() == ("the-id", "the:secret")


def test_a_presenter_s_video_is_edited_like_a_clip_with_ai_videos_of_what_is_said(folder, apis, ffmpeg_ok, monkeypatch):
    monkeypatch.setenv("VIDEO_CLIP_SECONDS", "6")
    presented = part(studio(), "presented")
    heard = [{"text": t, "start": float(i), "end": i + 0.8} for i, t in enumerate("salom dustlar bu suhbat".split())]
    words = presented.timed_words("Salom do'stlar, bu suhbat.", heard, 4.0)
    assert [w["text"] for w in words] == ["Salom", "do'stlar,", "bu", "suhbat."] and words[1]["start"] == 1.0   # as written, at the time heard
    assert presented.timed_words("bir ikki", [], 4.0)[1]["start"] == 2.0 and presented.timed_words("", heard, 4.0) == []
    many = presented.timed_words("bir ikki", heard, 4.0)
    assert many[0]["start"] == 0.0 and many[1]["end"] == 3.8

    tools = studio()
    speaker(folder)
    assert tools["talking_video"](SCRIPT, ai_videos=0, dry_run=True)["cost"] < tools["talking_video"](SCRIPT, ai_videos=2, dry_run=True)["cost"]
    assert tools["talking_video"](SCRIPT, dry_run=True)["ai_videos"] >= 1 and tools["talking_video"](SCRIPT, ai_videos=99, dry_run=True)["ai_videos"] == 3
    sentence = ["Birinchi gap juda muhim.", "Ikkinchi gap suv haqida.", "Uchinchi gap yana muhim.", "To'rtinchi gap bilan tugaymiz."]
    script = " ".join(sentence)
    apis.words = [{"word": w["text"], "start": w["start"], "end": w["end"]} for w in transcript_of(*sentence, pause=0.5)]
    apis.plan = {"title": "T", "hook_big": "Suv", "hook_small": "hamma", "sentences": [{"index": i, "shot": "medium", "emphasis": "", "accent": "big"} for i in range(4)],
                 "cards": [{"at": 1, "kind": "broll", "video": "water pouring", "headline": "", "subline": "", "items": [], "number": "", "label": "", "text": "", "tiles": []},
                           {"at": 2, "kind": "broll", "video": "a second one", "headline": "", "subline": "", "items": [], "number": "", "label": "", "text": "", "tiles": []}]}
    done = tools["talking_video"](script, resolution="480p", ai_videos=1)
    assert done["status"] == "completed", done
    assert done["notes"] == [] and picture_of(subtitles_ffmpeg(), done["file"])[:3] == (1080, 1920, True)
    films = [c["json"] for c in apis.calls if c["url"].endswith("/videos")]
    assert len(films) == 1 and "water pouring" in films[0]["prompt"]                     # no more than was offered
    assert [c for c in apis.calls if (c["json"] or {}).get("stream")]                    # the music
    plans = [c for c in apis.calls if isinstance((c["json"] or {}).get("response_format"), dict) and c["json"]["response_format"]["json_schema"]["name"] == "edit_plan"]
    assert "Birinchi gap" in plans[-1]["json"]["messages"][1]["content"] and '"broll"' in plans[-1]["json"]["messages"][0]["content"]

    apis.plan = None                                                                     # the edit fails: what was paid for still comes
    plain = tools["talking_video"](script, resolution="480p", ai_videos=0)
    assert plain["status"] == "completed" and any("plain subtitles" in n for n in plain["notes"]) and Path(plain["file"]).is_file()


def test_a_person_with_a_product_speaks_and_nothing_is_paid_for_before_they_heard_the_voice(folder, apis, ffmpeg_ok, monkeypatch):
    monkeypatch.setenv("VIDEO_CLIP_SECONDS", "6")
    tools = studio(place=None)
    person = sent_photo(folder, "20261104-100000-aaa111-photo.jpg")
    photo = sent_photo(folder, "20261104-100001-bbb222-photo.jpg")
    images = lambda: [c["json"] for c in apis.calls if (c["json"] or {}).get("modalities") == ["image", "text"]]   # noqa: E731
    assert tools["product_shot"]("no-such.jpg")["error"].startswith("there is no photo") and images() == []
    assert tools["product_shot"](photo, dry_run=True)["cost"] == 0.07 and images() == []
    shot = tools["product_shot"](photo, instruction="a warm kitchen", name="Sok")
    assert shot["ok"] is True and shot["name"] == "Sok.png" and studio_kind(shot["file"], folder) == "photo"
    words = images()[-1]["messages"][0]["content"]
    assert sum(x["type"] == "image_url" for x in words) == 1 and "Keep the product exactly as it is" in words[-1]["text"] and "a warm kitchen" in words[-1]["text"] and "every word" in words[-1]["text"]
    assert tools["library"]()["products"] == ["Sok.png"]

    assert "no product photo" in tools["set_presenter"](person, products=["no-such.png"])["error"]
    made = tools["set_presenter"](person, name="Aziza sok bilan", products=["Sok.png"])
    assert made["ok"] is True and made["name"] == "Aziza sok bilan" and made["cost"] == pytest.approx(0.03) and studio_kind(made["file"], folder) == "photo"
    words = images()[-1]["messages"][0]["content"]
    assert sum(x["type"] == "image_url" for x in words) == 2 and "holding" in words[-1]["text"] and "face, identity" in words[-1]["text"] and "not covering the face" in words[-1]["text"] and "nothing else is in the person's hands" in words[-1]["text"]
    assert tools["set_presenter"](person, name="Oddiy")["cost"] == 0                     # without a product, as it was

    assert "voice sample" in tools["product_ad"]("ffffffffffff", ["Sok.png"], place="reels")["error"]
    draft = tools["voice_sample"](SCRIPT, speaker=made["name"], title="Sok", caption="Saqlab qo'ying!")["draft_id"]
    assert tools["product_ad"](draft, ["Sok.png"])["needs"] == "place"
    assert "at least one" in tools["product_ad"](draft, [], place="reels")["error"] and "at least one" in tools["product_ad"](draft, ["yo'q.png"], place="reels")["error"]
    wan = lambda: [c["json"] for c in apis.calls if "wan-3.0/reference-to-video" in c["url"]]   # noqa: E731
    apis.words = [{"word": w, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, w in enumerate(SCRIPT.split())]
    apis.plan = {"title": "T", "hook_big": "Sok", "hook_small": "hamma", "cards": [], "sentences": []}
    preview = tools["product_ad"](draft, ["Sok.png"], place="post", resolution="480p", dry_run=True)
    assert preview["ok"] is True and preview["cost"] > 0.04 and wan() == []              # no money on the video before they agree

    done = tools["product_ad"](draft, ["Sok.png"], place="post", resolution="480p", music="Warm acoustic.")
    assert done["status"] == "completed", done
    assert done["place"] == "post" and done["notes"] == [] and done["caption"].startswith("Saqlab") and done["cost"] > 0
    width, height, sound, seconds = picture_of(subtitles_ffmpeg(), done["file"])
    assert (width, height, sound) == (1080, 1350, True) and seconds > 3
    speaking = [c for c in wan() if c.get("audio_urls")]
    alive = [c for c in wan() if not c.get("audio_urls")]
    assert speaking and all(c["aspect_ratio"] == "3:4" and c["generate_audio"] is False for c in speaking)
    music = [c["json"] for c in apis.calls if (c["json"] or {}).get("stream")]
    assert len(music) == 1 and "Warm acoustic." in music[0]["messages"][0]["content"] and "no vocals" in music[0]["messages"][0]["content"]
    assert tools["library"]()["videos"][0]["kind"] == "product_ad" and tools["library"]()["videos"][0]["place"] == "post"
    if alive:
        assert all("Keep the product exactly as it is" in c["prompt"] and c["duration"] == 3 for c in alive)

    apis.broke = {"google/lyria-3-clip-preview": Answer(500, {"error": {"message": "busy"}})}
    quiet = tools["product_ad"](draft, ["Sok.png"], place="reels", resolution="480p")
    assert quiet["status"] == "completed" and any("music" in n for n in quiet["notes"])  # it still comes, and says so


def test_the_product_stays_a_small_part_of_the_time(folder):
    product = part(studio(), "product")
    assert product.cut_times(20.0, 3) == [5.17, 11.83]                                   # two fit: the person is most of it
    assert product.cut_times(5.0, 1) == [] and product.cut_times(60.0, 3)[0] >= 2.0
    for seconds, count in ((12.0, 1), (30.0, 3), (60.0, 3)):
        times = product.cut_times(seconds, count)
        assert all(t + product.PRODUCT_SECONDS <= seconds - 1.5 for t in times) and all(b - a >= product.PRODUCT_SECONDS for a, b in zip(times, times[1:]))


def test_a_photo_and_a_talking_video_are_asked_for_in_that_shape(folder, apis, ffmpeg_ok):
    tools = studio(place=None)
    name = sent_photo(folder)
    assert tools["photo_video"](name, "the burger turns")["needs"] == "place"
    assert not [c for c in apis.calls if "wan-3.0" in c["url"]]
    done = tools["photo_video"](name, "the burger turns", place="youtube")
    assert next(c for c in apis.calls if "wan-3.0/reference-to-video" in c["url"])["json"]["aspect_ratio"] == "16:9" and done["place"] == "youtube"
    apis.calls.clear()
    portrait = tools["photo_video"](name, "the burger turns", place="post")
    assert next(c for c in apis.calls if "wan-3.0/reference-to-video" in c["url"])["json"]["aspect_ratio"] == "3:4"
    width, height, *_ = picture_of(ffmpeg_ok, portrait["file"])
    assert width / height == pytest.approx(4 / 5, abs=0.01)                              # no model makes 4:5: cut from the nearest
    speaker(folder)
    assert tools["talking_video"](script=SCRIPT)["needs"] == "place"


def test_a_title_a_crop_would_cut_and_a_tall_video_on_a_wide_frame_are_shown_whole(folder, apis, ffmpeg_ok, tmp_path, monkeypatch):
    exe = subtitles_ffmpeg()
    render, formats = part(studio(), "render"), part(studio(), "formats")
    def video(name, size):
        subprocess.run([exe, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30:d=5", "-f", "lavfi", "-i", "sine=frequency=220:d=5",
                        "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(tmp_path / name)], check=True)
        return tmp_path / name
    graphs = []
    real = render.run_ffmpeg
    monkeypatch.setattr(render, "run_ffmpeg", lambda args, **kw: (graphs.append(" ".join(args)), real(args, **kw))[1])
    sentences = [{"index": 0, "text": "bir ikki uch", "start": 0.0, "end": 4.0, "words": said_words("bir ikki uch", 0.2)}]
    plan = {"hook_big": "", "hook_small": "", "sentences": [{"index": 0, "shot": "medium", "emphasis": "", "accent": "big"}], "cards": []}
    def cut(source, face, frame, brand=None):
        target = tmp_path / "out.mp4"
        total = render.render_clip(str(source), {"from_second": 0.0, "to_second": 4.0}, sentences, plan, [{"start": 0.0, "end": 4.0, "face": face}], target, brand, frame=frame)
        return total, picture_of(exe, target)[:2], graphs[-1]
    landscape, tall = video("wide.mp4", "1280x720"), video("tall.mp4", "720x1280")
    turned = tmp_path / "phone.mp4"                                                     # how a phone keeps a tall video: wide, with a rotation
    subprocess.run([exe, "-y", "-loglevel", "error", "-display_rotation", "90", "-i", str(landscape), "-c", "copy", str(turned)], check=True)
    seen = part(studio(), "common").probe(str(turned))
    assert (seen["width"], seen["height"]) == (720, 1280)
    assert cut(turned, {"x": 0.5, "y": 0.4, "h": 0.3}, formats.VERTICAL)[1] == (1080, 1920)
    assert "boxblur" in cut(turned, {"x": 0.5, "y": 0.4, "h": 0.3}, formats.WIDE)[2]
    face = {"x": 0.5, "y": 0.4, "h": 0.3}
    assert "boxblur" not in cut(landscape, face, formats.VERTICAL)[2]
    total, size, graph = cut(landscape, {**face, "whole": True}, formats.VERTICAL)
    assert "boxblur" in graph and size == (1080, 1920)
    total, size, graph = cut(tall, face, formats.WIDE)
    assert "boxblur" in graph and size == (1920, 1080)
    assert cut(landscape, {**face, "x": 0.2}, formats.WIDE)[1] == (1920, 1080)           # a speaker on the left: the words on the right
    brand = {"name": "Demo", "handle": "@demo", "cta": "", "pitch": "", "logo": None}
    assert cut(landscape, face, formats.VERTICAL, brand)[0] == pytest.approx(6.6)        # the last card
    assert cut(landscape, face, replace(formats.VERTICAL, most=5), brand)[0] == pytest.approx(4.0)   # never past the platform's limit
    montage = part(studio(), "montage")
    monkeypatch.setattr(montage, "chat_json", lambda *a, **k: ({"faces": [{"frame": 0, "x": 0.5, "y": 0.4, "h": 0.3, "graphic": True}, {"frame": 1, "x": 0.5, "y": 0.4, "h": 0.3, "graphic": False}]}, 0.0))
    assert [f["whole"] for f in montage._ask_faces([b"a", b"b"])[0]] == [True, False]


def test_a_clip_without_a_brand_has_none_and_a_balance_too_low_is_told(folder, apis, long_video):
    tools = studio()
    opened = tools["open_source"]("podcast.mp4")
    transcript = json.loads((folder / "video" / "work" / opened["source_id"] / "transcript.json").read_text())
    apis.plan = plan_for(transcript["sentences"])
    start, stop = transcript["sentences"][0]["start"], transcript["sentences"][-1]["end"]
    real = apis.request
    def images_refused(method, url, **kw):
        if (kw.get("json") or {}).get("modalities"):
            return Answer(402, {"error": {"message": "no credits"}})
        return real(method, url, **kw)
    httpx.request = images_refused
    try:
        done = tools["cut_clip"](opened["source_id"], from_second=start, to_second=stop)
    finally:
        httpx.request = apis.request
    assert done["status"] == "completed", done
    assert "balance" in done["notes"][0]                                               # the clip still came out, and it is said
    _, _, _, seconds = picture_of(subtitles_ffmpeg(), done["file"])
    assert seconds == pytest.approx(stop - start + 0.5, abs=0.3)                       # no last card without a brand


def test_a_long_video_is_made_ready_for_instagram_a_story_is_its_start(folder, apis, ffmpeg_ok, tmp_path):
    publish = part(studio(), "publish")
    long_video = tmp_path / "long.mp4"
    subprocess.run([ffmpeg_ok, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=320x568:r=10:d=70", "-f", "lavfi", "-i", "sine=frequency=220:d=70",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "22050", "-shortest", str(long_video)], check=True)
    story = tmp_path / "story.mp4"
    assert publish.story_teaser(long_video, story) <= 59
    assert picture_of(ffmpeg_ok, story)[3] <= 59.5
    reel = tmp_path / "reel.mp4"
    publish.prepare_video(long_video, reel)
    probe = re.sub(r"ffmpeg$", "ffprobe", ffmpeg_ok)
    rate = subprocess.run([probe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate", "-of", "csv=p=0", str(reel)], capture_output=True, text=True).stdout.strip()
    assert rate.strip(",") == "48000" and picture_of(ffmpeg_ok, reel)[3] == pytest.approx(70, abs=0.5)


def test_old_videos_and_long_videos_go(folder, apis, monkeypatch):
    tools = studio()
    out, work = folder / "video" / "out", folder / "video" / "work"
    out.mkdir(parents=True)
    work.mkdir(parents=True)
    old, new = out / "old.mp4", out / "new.mp4"
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    os.utime(old, (time.time() - 40 * 86400,) * 2)
    for i, name in enumerate("abcde"):
        (work / name).mkdir()
        (work / name / "meta.json").write_text("{}")
        os.utime(work / name, (time.time() - i * 1000,) * 2)
    (work / "failed.new").mkdir()                                                       # an opening that never finished: never counted, and gone a day later
    (work / "running.new").mkdir()
    os.utime(work / "failed.new", (time.time() - 2 * 86400,) * 2)
    tools["library"].__globals__["_tidy"]()
    assert not old.exists() and new.exists()
    assert sorted(p.name for p in work.iterdir() if p.name != "drafts") == ["a", "b", "c", "running.new"]


# ------------------------------------------------------------------ a front sends only what the studio made

def test_a_front_sends_a_local_file_only_from_the_companys_finished_videos(folder, tmp_path, monkeypatch):
    from agentco.runtime import telegram as tg
    engine, api = company(folder)
    out = folder / "video" / "out"
    out.mkdir(parents=True)
    good = out / "abc.mp4"
    good.write_bytes(b"\0\0\0\x18ftyp")
    other = tmp_path / "secret.mp4"
    other.write_bytes(b"secret")
    (out / "link.mp4").symlink_to(other)
    (out / "notes.txt").write_text("x")
    (out / "sub").mkdir()
    (out / "sub" / "deep.mp4").write_bytes(b"x")
    (folder / ".env").write_text("KEY=1")
    assert studio_kind(str(good), folder) == "video"
    (out / "v.ogg").write_bytes(b"x")
    (out / "p.jpg").write_bytes(b"x")
    assert studio_kind(str(out / "v.ogg"), folder) == "voice" and studio_kind(str(out / "p.jpg"), folder) == "photo"
    for bad in (other, out / "link.mp4", out / "notes.txt", out / "sub" / "deep.mp4", folder / ".env", out / "missing.mp4", out / ".." / ".." / ".env"):
        assert studio_kind(str(bad), folder) is None, bad
    assert studio_kind(str(good), None) is None and studio_kind(str(good), tmp_path / "another-company") is None
    engine._local.media = []
    for file in (str(other), str(out / "link.mp4"), str(folder / ".env"), "/etc/passwd", 42, None):     # whatever an answer says
        engine._collect_media("video__cut_clip", {"ok": True, "file": file})
    assert engine.take_media() == []
    engine._collect_media("social__publish_post", {"ok": True, "file": str(good)})     # another capability's answer
    assert engine.take_media() == []
    engine._collect_media("video__cut_clip", {"ok": True, "file": str(good)})
    engine._collect_media("video__job_status", {"status": "completed", "file": str(good)})
    assert engine.take_media() == [{"kind": "video", "path": str(good)}]               # once, however many tools name it
    engine._collect_media("video__cut_clip", {"demo": True, "file": str(good)})
    assert engine.take_media() == []                                                   # a demo answer sends nothing real
    gw = tg.TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    assert gw._file({"kind": "video", "path": str(good)})[0] == "abc.mp4"
    with pytest.raises(ValueError):
        gw._file({"kind": "video", "path": str(other)})


JPEG = b"\xff\xd8\xff\xe0" + b"0" * 100
MP4 = b"\0\0\0\x18ftypmp42" + b"0" * 100


def test_a_photo_sent_in_a_chat_is_kept_answered_and_told_to_the_agent_with_the_next_words(folder, apis, monkeypatch):
    engine, api = company(folder, "real")
    gw, sent, uploads = gateway(engine, api, monkeypatch)
    monkeypatch.setattr(gw, "fetch_file", lambda path: JPEG)
    asked = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda fid, text, **kw: asked.append((text, kw.get("agent"))) or original(fid, text, **kw))
    engine.llm = ScriptedLLM(["should not be used"])
    dm(gw, message(photo=[{"file_id": "small", "file_size": 10}, {"file_id": "big", "file_size": 100}]))
    assert asked == [] and any("Rasm olindi" in str(p.get("text")) or "Photo received" in str(p.get("text")) for _, p in sent)     # no model, no money
    assert ("getFile", {"file_id": "big"}) in sent                                      # the largest size
    inbox = list((folder / "video" / "inbox").iterdir())
    assert len(inbox) == 1 and inbox[0].read_bytes() == JPEG and (os.stat(inbox[0]).st_mode & 0o777) == 0o600 and inbox[0].suffix == ".jpg"
    assert (os.stat(folder / "video").st_mode & 0o777) == 0o700
    engine.llm = ScriptedLLM(["Yaxshi, ssenariy yozaman."])
    dm(gw, message("kofe haqida video qil", n=10), n=2)                                 # the next words go to the video maker, with the file's name
    text, agent = asked[-1]
    assert agent == "marketing.montage" and inbox[0].name in text and "kofe haqida" in text and "(photo)" in text
    dm(gw, message("yana bir gap", n=11), n=3)
    assert inbox[0].name not in asked[-1][0]                                            # told once
    rows = engine.store.query("SELECT detail FROM audit WHERE kind = 'video_file'") if hasattr(engine.store, "query") else None
    if rows is not None:
        assert "Otabek" in str(rows[0]) and "0000" not in str(rows[0])                  # who sent it, never what it was


def test_a_video_with_words_goes_to_the_editor_at_once_and_an_album_goes_as_one(folder, apis, monkeypatch):
    from collections import deque
    from agentco.runtime import telegram as tg
    engine, api = company(folder, "real")
    gw, sent, uploads = gateway(engine, api, monkeypatch)
    monkeypatch.setattr(gw, "fetch_file", lambda path: MP4)
    monkeypatch.setattr(tg, "ALBUM_SECONDS", 0)
    asked = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda fid, text, **kw: asked.append((text, kw.get("agent"))) or original(fid, text, **kw))
    engine.llm = ScriptedLLM(["Birlashtiraman."])
    first = message(caption="birlashtirib montaj qil", video={"file_id": "p1", "file_size": 100, "duration": 60}, media_group_id="G1")
    others = [(None, message(n=10 + i, video={"file_id": f"p{i}", "file_size": 100, "duration": 30}, media_group_id="G1")) for i in (2, 3)]
    gw._waiting[str(OWNER)] = deque(others)
    gw._answer(first)
    assert len(asked) == 1 and asked[0][1] == "marketing.montage" and asked[0][0].startswith("birlashtirib montaj qil")
    kept = sorted(p.name for p in (folder / "video" / "inbox").iterdir())
    assert len(kept) == 3 and all(name in asked[0][0] for name in kept) and "60 s" in asked[0][0]
    assert not gw._waiting[str(OWNER)]                                                  # one question for the whole album
    assert sum(m == "getFile" for m, _ in sent) == 3


def test_what_a_chat_cannot_send_is_refused_in_words(folder, apis, monkeypatch):
    engine, api = company(folder, "real")
    gw, sent, uploads = gateway(engine, api, monkeypatch)
    said = lambda: [str(p.get("text")) for m, p in sent if m == "sendMessage"][-1]      # noqa: E731
    monkeypatch.setattr(gw, "fetch_file", lambda path: MP4)
    dm(gw, message(video={"file_id": "big", "file_size": 30 * 2 ** 20}))
    assert "20 MB" in said() and not (folder / "video" / "inbox").exists()              # Telegram would not give it
    monkeypatch.setattr(gw, "fetch_file", lambda path: b"<html>not a video</html>")
    dm(gw, message(n=10, video={"file_id": "x", "file_size": 100}), n=2)
    assert "MP4" in said() and not list((folder / "video" / "inbox").glob("*")) 
    monkeypatch.setattr(gw, "fetch_file", lambda path: JPEG)
    dm(gw, message(n=11, document={"file_id": "d", "file_size": 100, "mime_type": "image/png", "file_name": "yuz.png"}), n=3)   # a photo sent as a file counts
    assert [p.suffix for p in (folder / "video" / "inbox").iterdir()] == [".png"]


def test_a_videos_link_goes_straight_to_the_editor_where_the_studio_is_connected(folder, apis, monkeypatch):
    engine, api = company(folder, "real")
    gw, sent, uploads = gateway(engine, api, monkeypatch)
    asked = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda fid, text, **kw: asked.append(kw.get("agent")) or original(fid, text, **kw))
    engine.llm = ScriptedLLM(["Ochyapman."])
    dm(gw, message("shuni montaj qil https://www.youtube.com/watch?v=abc 10:00 dan 14:00 gacha"))
    assert asked == ["marketing.montage"]
    engine.llm = ScriptedLLM(["Davom etaman."])
    dm(gw, message("eng yaxshi joyini ol", n=10), n=2)                                  # the chat stays with the editor
    assert asked[-1] == "marketing.montage"
    engine2, api2 = company(folder)                                                     # in demo the link goes the usual way
    gw2, _, _ = gateway(engine2, api2, monkeypatch)
    asked2 = []
    original2 = api2.ask
    monkeypatch.setattr(api2, "ask", lambda fid, text, **kw: asked2.append(kw.get("agent")) or original2(fid, text, **kw))
    engine2.llm = ScriptedLLM(["Ha."])
    dm(gw2, message("https://www.youtube.com/watch?v=abc"))
    assert asked2 == [None]


def test_where_the_editor_and_the_targetologist_both_take_a_video_the_cmo_reads_the_words_first(folder, apis, monkeypatch):
    """The owner, 2026-11-16: a target's video went to the editor by itself, who cannot make an ad — «birinchi suhbat
    mahsunga borsin, keyin qolganlarga bo'lib bersin». The CMO gets the words with the file's name and who does what;
    a chat switched to the targetologist still keeps its video for an ad, straight there."""
    from agentco.runtime.connectors import load_python_tools
    engine, api = company(folder, "real", ads="real")
    assert {a for a in engine.direct_reports("marketing.head") if api.takes_sent("main", a, "video", None)} >= \
        {"marketing.montage", "marketing.ads"}
    gw, sent, uploads = gateway(engine, api, monkeypatch)
    monkeypatch.setattr(gw, "fetch_file", lambda path: MP4)
    asked = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda fid, text, **kw: asked.append((text, kw.get("agent"))) or original(fid, text, **kw))
    engine.llm = ScriptedLLM(["Targetologga beraman."])
    dm(gw, message(caption="shu videoga SOF LAB uchun target yoq", video={"file_id": "v1", "file_size": 100, "duration": 20}))
    [kept] = list((folder / "video" / "inbox").iterdir())
    text, agent = asked[-1]
    assert agent == "marketing.head" and text.startswith("shu videoga SOF LAB uchun target yoq")
    assert kept.name in text and "video/inbox/" in text and "(video, 20 s)" in text
    assert "marketing.montage" in text and "marketing.ads" in text and "create_campaign" in text   # who does what
    monkeypatch.setenv("COMPANY_DIR", str(folder))
    media = load_python_tools("meta-ads", "tools.py", "real")["create_campaign"].__globals__["_media_file"]
    assert media(kept.name) == kept.resolve()                                           # the targetologist's ad finds it
    engine.llm = ScriptedLLM(["Yana nima?"])
    dm(gw, message("yana bir gap", n=10), n=2)
    assert asked[-1][1] == "marketing.head" and kept.name not in asked[-1][0]          # told once; the chat stays with the CMO
    engine.llm = ScriptedLLM(["Montajchiga beraman."])
    dm(gw, message("shuni montaj qil https://www.youtube.com/watch?v=abc", n=11), n=3)
    assert asked[-1][1] == "marketing.head"                                              # a video's link too
    engine.llm = ScriptedLLM(["Targetolog bilan gaplashyapsiz.", "Reklama qilaman."])
    dm(gw, message("/marketing.ads", n=12), n=4)                                        # switched to the targetologist
    dm(gw, message(caption="target yoq", n=13, video={"file_id": "v2", "file_size": 100, "duration": 15}), n=5)
    assert asked[-1][1] == "marketing.ads" and list((folder / "videos").iterdir())      # kept for its ad, straight there


def test_a_screenshot_sent_to_the_cmo_is_looked_at_by_the_cmo_itself(folder, apis, monkeypatch):
    """The owner, 2026-11-18: a screenshot of a running ad with «Shu to'g'ri yoqilganmi» went to the CMO, who answered
    «Yuborgan rasmingizni men ko'ra olmadim»: it had no tool for it («rasm ko'radigan ham qilgin, reels ham ko'rsin»).
    The CMO has video:watch_video now, the chat's note tells it to look at the file itself, and watch_video opens a
    picture sent in a chat as one picture."""
    import base64
    import io

    from PIL import Image

    from agentco.runtime.connectors import load_python_tools
    engine, api = company(folder, "real", ads="real")
    assert "video:watch_video" in engine.agents["marketing.head"]["tools"]
    gw, sent, uploads = gateway(engine, api, monkeypatch)
    shot = io.BytesIO()
    Image.new("RGB", (540, 1170), (190, 90, 120)).save(shot, "JPEG")
    monkeypatch.setattr(gw, "fetch_file", lambda path: shot.getvalue())
    asked = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda fid, text, **kw: asked.append((text, kw.get("agent"))) or original(fid, text, **kw))
    engine.llm = ScriptedLLM(["Ha, to'g'ri yoqilgan."])
    dm(gw, message(caption="Shu to'g'ri yoqilganmi", photo=[{"file_id": "s1", "file_size": 100}]))
    [kept] = list((folder / "video" / "inbox").iterdir())
    text, agent = asked[-1]
    assert agent == "marketing.head" and text.startswith("Shu to'g'ri yoqilganmi") and kept.name in text
    assert "Look at it yourself with video:watch_video" in text and "no tool for it yourself" not in text
    assert "marketing.ads" in text                                                       # what is made of it: still handed
    monkeypatch.setenv("COMPANY_DIR", str(folder))
    watch = load_python_tools("video-watch", "tools.py", "real")["watch_video"]
    seen = watch(source=kept.name)
    assert (seen["source"], seen["kind"]) == ("file", "picture") and [p["label"] for p in seen["_images"]] == ["slide 1 (picture)"]
    assert base64.b64decode(seen["_images"][0]["data"])[:2] == b"\xff\xd8"           # the screenshot itself, as JPEG
    assert "not a video or picture" in watch(source="../company.yaml")["error"]       # nothing outside its folders
    assert "no nothing.jpg" in watch(source="nothing.jpg")["error"].replace("there is ", "")


BRIEF = """SOF LAB (soflab) brendi uchun Direct targetini yoq.

Maqsad: kampaniyaga va menga arzon hamda sifatli lid keltirish.

Kampaniya nomi: BB  DM  REELS || 16.11.2026
Reklama maqsadi: messages (Instagram Direct)
Post: 18138903796652220
Video: https://www.instagram.com/reel/DfghWgBAb0B/
Byudjet: kuniga 5 dollar
Tugash sanasi: 30.11.2026

Hudud: butun Ozbekiston (countries = UZ)
Yosh: 18-40, erkak va ayol ikkalasi
Platforma: faqat instagram
Joylashuv: instagram_positions = reels, story

PAUSED holatda yarat va menga tasdiq sorab yubor."""


def test_the_bots_own_stay_with_the_editor_never_keeps_a_target_brief_from_the_cmo(folder, apis, monkeypatch):
    """The owner, 2026-11-16, after the first fix: the chat had stayed with the editor since a link went to him (the
    bot's own stay, read back after the restart), and this brief went to him again. Only a person's own "/name"
    keeps a link or a file from the CMO."""
    engine, api = company(folder, "real", ads="real")
    gw, sent, uploads = gateway(engine, api, monkeypatch)
    asked = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda fid, text, **kw: asked.append((text, kw.get("agent"))) or original(fid, text, **kw))
    gw._current[str(OWNER)] = ("marketing.montage", time.time() - 26 * 60)            # the bot's stay, 26 minutes on
    engine.llm = ScriptedLLM(["Targetologga beraman."])
    dm(gw, message(BRIEF))
    assert asked[-1] == (BRIEF, "marketing.head")
    engine.llm = ScriptedLLM(["Ha, aytganingizni qilaman."])
    dm(gw, message("shuni qilgin", n=10), n=2)
    assert asked[-1][1] == "marketing.head"                                              # the chat stays with the CMO now
    engine.llm = ScriptedLLM(["Ochyapman."])
    dm(gw, message("/marketing.montage", n=11), n=3)                                    # a person's own choice
    dm(gw, message("shuni montaj qil https://www.youtube.com/watch?v=abc", n=12), n=4)
    assert asked[-1][1] == "marketing.montage"                                           # still holds
    engine.llm = ScriptedLLM(["Targetologga beraman."])
    dm(gw, message("/start", n=13), n=5)
    dm(gw, message(BRIEF, n=14), n=6)
    assert asked[-1][1] == "marketing.head"


def test_files_are_for_the_real_studio_and_the_people_who_may_ask_it(folder, apis, monkeypatch):
    engine, api = company(folder)                                                       # demo: nothing is kept
    gw, sent, uploads = gateway(engine, api, monkeypatch)
    monkeypatch.setattr(gw, "fetch_file", lambda path: JPEG)
    dm(gw, message(photo=[{"file_id": "a", "file_size": 10}]))
    assert not (folder / "video" / "inbox").exists()          # the studio keeps nothing: the photo is a paper to read
    engine2, api2 = company(folder, "real")
    assert api2.video_takers("main", {"marketing.montage"}) == {"photo": "marketing.montage", "video": "marketing.montage"}
    assert api2.video_takers("main", {"marketing.smm"}) == {}                           # their agents cannot use it
    gw2, sent2, _ = gateway(engine2, api2, monkeypatch)
    monkeypatch.setattr(gw2, "fetch_file", lambda path: JPEG)
    dm(gw2, {"message_id": 5, "chat": {"id": -100, "type": "group", "title": "G"}, "from": {"id": OWNER}, "photo": [{"file_id": "g", "file_size": 10}]})
    assert ("getFile", {"file_id": "g"}) not in sent2                                   # never from a group


def test_work_still_going_is_sent_by_itself_when_it_is_ready(folder, apis, monkeypatch):
    from agentco.runtime import telegram as tg
    engine, api = company(folder, "real")
    gw, sent, uploads = gateway(engine, api, monkeypatch)
    out = folder / "video" / "out"
    out.mkdir(parents=True)
    video = out / "abcabcabcabc.mp4"
    video.write_bytes(b"\0\0\0\x18ftyp")
    states = [{"status": "in_progress"}, {"status": "completed", "file": str(video), "notice": "✅ «Bir xato» · 20 s · about $1.00"}]
    engine.connector_tools["video"] = dict(engine.connector_tools["video"], job_status=lambda job_id, send=None: states.pop(0))
    monkeypatch.setattr(tg, "JOB_WATCH_SECONDS", 0)
    gw._watch_job(message("x"), {"kind": "job", "job": "abcabcabcabc", "agent": "marketing.montage"})
    deadline = time.time() + 10
    while not uploads and time.time() < deadline:
        threading.Event().wait(0.01)
    method, fields, files = uploads[-1]
    assert method == "sendVideo" and "Bir xato" in fields["caption"] and files["video"][1][:4] == b"\0\0\0\x18"
    # a failure is told; a long video that finished opening goes back to its agent to carry on
    gw._job_ended(str(OWNER), message("x"), None, {"job": "j", "agent": "marketing.montage"}, {"status": "failed", "notice": "It could not be made: no"})
    assert ("sendMessage" in [m for m, _ in sent]) and any("could not be made" in str(p.get("text")) for _, p in sent)
    queued = []
    monkeypatch.setattr(gw, "_dispatch", lambda items, wait=False: queued.extend(items))
    gw._job_ended(str(OWNER), message("x"), None, {"job": "j", "agent": "marketing.montage"}, {"status": "completed", "source_id": "abc", "sentences": 9, "notice": "Opened"})
    assert queued[0][1]["text"].startswith("/agent marketing.montage ") and "source_id=abc" in queued[0][1]["text"]
    # the engine marks work that came back in progress, once, and keeps it apart from what can be sent
    engine._local.media = []
    engine._collect_media("video__cut_clip", {"ok": False, "status": "in_progress", "job_id": "abc"})
    engine._collect_media("video__job_status", {"status": "in_progress", "job_id": "abc"})
    assert [m["kind"] for m in engine.take_media()] == ["job"]
    engine._collect_media("social__publish_post", {"status": "in_progress", "job_id": "abc"})
    assert engine.take_media() == []


def test_no_company_of_ours_is_named_in_the_studios_code_and_a_clients_repo_keeps_faces_out(tmp_path):
    folder = MARKET / "connectors" / "video-studio"
    code = [p for p in folder.rglob("*") if p.suffix in (".py", ".yaml")] + list((MARKET / "departments" / "marketing" / "agents").glob("*.yaml"))
    for path in code:
        text = path.read_text(encoding="utf-8")
        if path.name in ("connector.yaml", "videomaker.yaml", "montage.yaml"):         # `sources:` names where it came from, like the others
            text = re.sub(r"(?ms)^sources:\n(- .*\n)+", "", text)
        for word in ("eat fit", "eatfit", "eat-fit", "nutritsiolog", "eatnfit"):
            assert word not in text.lower(), f"{path}: {word}"
    assert "video/" in (ROOT / "agentco" / "client_folder" / "gitignore").read_text(encoding="utf-8")
    assert "default,-generic" in (folder / "studio" / "source.py").read_text(encoding="utf-8")   # yt-dlp never fetches just any address


# ------------------------------------------------------------------ this platform's rules: yt-dlp switched on, Gemini's key, watching

def test_links_to_sites_open_only_where_the_company_switched_downloading_on(folder, apis, monkeypatch):
    monkeypatch.delenv("VIDEO_YTDLP")
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: [(0, 0, 0, "", ("142.250.0.1", 443))])
    asked = []

    def run(args, **kw):
        if any("yt_dlp" in str(a) for a in args[:3]):
            asked.append(args)
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="ERROR: asked")
        return REAL_RUN(args, **kw)
    monkeypatch.setattr(subprocess, "run", run)
    exe = subtitles_ffmpeg()
    if not exe:
        pytest.skip("no ffmpeg here")
    monkeypatch.setenv("AGENTCO_FFMPEG", exe)
    tools = studio()
    said = tools["open_source"]("https://www.youtube.com/watch?v=abc123")
    assert "VIDEO_YTDLP=on" in said["error"] and "as a file" in said["error"] and asked == []     # nothing was asked of YouTube
    assert any("VIDEO_YTDLP=on" in p for p in tools["library"]()["problems"])
    monkeypatch.setenv("VIDEO_YTDLP", "/usr/bin/yt-dlp")          # a program's path is not the switch: VIDEO_YTDLP_PROGRAM names it
    assert "VIDEO_YTDLP=on" in tools["open_source"]("https://youtu.be/abc")["error"] and asked == []


def test_the_studio_brings_the_watching_tools_and_the_editor_watches(folder):
    from agentco.catalog import tools_for
    cat = load_catalog(MARKET)
    names = {t.name for t in tools_for(cat, cat.connectors["video-studio"], "video")}
    assert {"watch_video", "study_video", "cut_clip", "open_source"} <= names
    watching = load_python_tools("video-watch", "tools.py", "real", MARKET)          # a company that chose the watching system
    assert {t.name for t in tools_for(cat, cat.connectors["video-watch"], "video")} == set(watching) and "cut_clip" in watching
    said = watching["cut_clip"](source_id="x", clip=1)
    assert said["unavailable"] is True and "Video studio" in said["error"]           # its plan builds, and it is told where to switch
    tools = studio("mock")
    assert tools["watch_video"]("https://www.instagram.com/reel/ABC123/").get("demo") is True
    editor = next(a for a in cat.departments["marketing"].agents if a.id == "montage")
    assert {"video:watch_video", "video:study_video", "video:cut_clip"} <= set(editor.tools)
    assert not any(a.id == "montajor" for a in cat.departments["marketing"].agents)     # one editor: the plan-only one is part of it


class FakeGemini:
    """Google's Gemini API as far as the studio talks to it; OpenRouter out of balance."""

    def __init__(self):
        self.calls = []
        self.limited = 1                                # the first writing down meets the key's tokens a minute

    def request(self, method, url, **kw):
        body = kw.get("json") or {}
        self.calls.append({"method": method, "url": url, "json": body, "headers": kw.get("headers") or {}})
        if url.startswith("https://openrouter.ai/"):
            return Answer(402, {"error": {"message": "This request's maximum cost exceeds your available credits."}})
        if url.endswith("/interactions") and self.limited:
            self.limited -= 1
            return Answer(429, {"error": {"message": "Rate limit exceeded for model gemini-3.5-transcribe. Please retry in 18s."}})
        if url.endswith("/interactions"):
            return Answer(data={"status": "completed", "usage": {"total_input_tokens": 500, "total_output_tokens": 100},
                                "steps": [{"content": [{"text": "Salom dunyo.", "annotations": [
                                    {"type": "word_info", "text": "Salom", "start_offset": "0.100s", "end_offset": "0.400s"},
                                    {"type": "word_info", "text": "dunyo.", "start_offset": "0.500s", "end_offset": "0.900s"}]}]}]})
        if url.endswith("/openai/chat/completions"):
            if body.get("model") == "gemini-broken":
                return Answer(400, {"error": {"message": f"API key {kw['headers']['Authorization'][7:]} not valid"}})
            return Answer(data={"choices": [{"message": {"content": json.dumps({"a": 1})}}],
                                "usage": {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1200}})
        if ":generateContent" in url:
            import base64
            return Answer(data={"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": base64.b64encode(b"PNG").decode()}}]}}],
                                "usageMetadata": {"promptTokenCount": 100, "totalTokenCount": 1220,
                                                  "candidatesTokensDetails": [{"modality": "IMAGE", "tokenCount": 1120}]}})
        return Answer(404, {"error": {"message": "no such"}})


def test_on_the_gemini_key_the_same_work_is_done_and_voices_and_ai_videos_stay_openrouters(folder, monkeypatch):
    fake = FakeGemini()
    monkeypatch.setattr(httpx, "request", fake.request)
    monkeypatch.delenv("OPENROUTER_API_KEY")
    monkeypatch.setenv("GEMINI_API_KEY", "gm-secret-key")
    tools = studio()
    common, gemini = part(tools, "common"), part(tools, "gemini")
    gemini._UNTIL[0] = 0.0
    said = common.openrouter("POST", "audio/transcriptions", {"model": "elevenlabs/scribe-v2", "language": "uz",
                                                              "input_audio": {"data": "AAAA", "format": "mp3"}}).json()
    assert said["words"] == [{"word": "Salom", "start": 0.1, "end": 0.4}, {"word": "dunyo.", "start": 0.5, "end": 0.9}]
    assert said["usage"]["cost"] == pytest.approx((500 * 2 + 100 * 12) / 1e6)
    sent = fake.calls[-1]
    assert sent["url"].endswith("/v1beta/interactions") and sent["headers"]["x-goog-api-key"] == "gm-secret-key"
    assert sum(c["url"].endswith("/interactions") for c in fake.calls) == 2                  # a rate limit is waited out, not failed
    config = sent["json"]["generation_config"]["transcription_config"]
    assert config["language_codes"] == ["uz-UZ"] and config["mode"]["timestamp_granularities"] == ["word"]
    answer, usd = common.chat_json("google/gemini-3.8-flash", [{"role": "user", "content": "x"}], "plan", {"type": "object"})
    assert answer == {"a": 1} and usd == pytest.approx((1000 * 0.75 + 200 * 3.75) / 1e6)       # thinking counts as output
    sent = fake.calls[-1]["json"]
    assert sent["model"] == "gemini-3.8-flash" and "provider" not in sent and sent["response_format"]["type"] == "json_schema"
    picture, usd = common.edit_image("google/gemini-3.1-flash-lite-image", b"x", "image/png", "make it brighter", "3:4")
    assert picture == b"PNG" and usd == pytest.approx((100 * 0.25 + 1120 * 30) / 1e6)
    assert "gemini-3.1-flash-lite-image:generateContent" in fake.calls[-1]["url"]
    assert fake.calls[-1]["json"]["generationConfig"]["imageConfig"] == {"aspectRatio": "3:4"}
    with pytest.raises(common.StudioError, match="only through OpenRouter"):
        common.video_job({"model": "veo"}, 1, 5)
    voice = common.openrouter("POST", "audio/speech", {"input": "salom"})
    assert voice.status_code == 501 and "only through OpenRouter" in common.said(voice)
    monkeypatch.setenv("VIDEO_GEMINI_MODEL", "gemini-broken")
    with pytest.raises(common.StudioError) as failed:
        common.chat_json("google/gemini-3.8-flash", [{"role": "user", "content": "x"}], "plan", {"type": "object"})
    assert "gm-secret-key" not in str(failed.value)                                          # an error never carries the key
    assert not [c for c in fake.calls if "openrouter.ai" in c["url"]]
    assert tools["library"]()["ready"] is True and tools["voice_sample"]("Salom")["needs"] == ["OPENROUTER_API_KEY"]
    gemini._UNTIL[0] = 0.0


def test_when_openrouters_balance_runs_out_the_work_goes_on_on_gemini_unless_told_not_to(folder, monkeypatch):
    fake = FakeGemini()
    monkeypatch.setattr(httpx, "request", fake.request)
    tools = studio()
    common, gemini = part(tools, "common"), part(tools, "gemini")
    gemini._UNTIL[0] = 0.0
    ask = lambda: common.chat_json("google/gemini-3.8-flash", [{"role": "user", "content": "x"}], "plan", {"type": "object"})   # noqa: E731
    with pytest.raises(common.StudioError, match="balance is too low"):                      # no Gemini key: said, as before
        ask()
    monkeypatch.setenv("GEMINI_API_KEY", "gm-secret-key")
    answer, _ = ask()
    assert answer == {"a": 1} and [c["url"][:22] for c in fake.calls[-2:]] == ["https://openrouter.ai/", "https://generativelan"]
    before = len(fake.calls)
    ask()
    assert len(fake.calls) == before + 1 and "openrouter.ai" not in fake.calls[-1]["url"]    # for a while straight to Gemini
    gemini._UNTIL[0] = 0.0
    monkeypatch.setenv("VIDEO_AI", "openrouter")
    with pytest.raises(common.StudioError, match="balance is too low"):
        ask()
    gemini._UNTIL[0] = 0.0


def test_a_short_wish_becomes_a_professional_prompt_before_any_credit_is_spent():
    """Thinking costs nothing on the subscription, a wasted generation costs credits: three concepts, a shot plan with
    a hook, the model's order, a self-check against the wish, then the concept and the prompt shown with the result."""
    topic = (MARKET / "packages" / "marketing-playbook" / "library" / "prompt-from-a-wish.md").read_text(encoding="utf-8")
    for part in ("Read the wish", "Three concepts, choose one", "Plan the shots", "Hook (0", "the model's order",
                 "Check before you spend", "Show it with the result", "never written in the prompt"):
        assert part in topic, part
    assert "montage" in topic.split("\n---", 1)[0]


def test_a_voice_without_the_presenter_s_own_is_our_gemini_woman_s_voice_and_a_clone_stays_a_clone(folder, apis, ffmpeg_ok, monkeypatch):
    tools = studio()
    speech = lambda: [c["json"] for c in apis.calls if c["url"].endswith("audio/speech")]   # noqa: E731
    assert tools["voice_sample"](SCRIPT, voice_style="cheerful")["ok"] is True
    said = speech()[-1]
    assert said["voice"] == "Leda" and said["model"] == "google/gemini-3.1-flash-tts-preview"   # chosen by ear
    assert "woman casually telling a friend" in said["instructions"] and "Mood: cheerful" in said["instructions"] and "input_references" not in said
    monkeypatch.setenv("VIDEO_TTS_VOICE", "Kore")                                        # the company's own choice still wins
    tools["voice_sample"](SCRIPT)
    assert speech()[-1]["voice"] == "Kore"
