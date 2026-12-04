"""Videos of a real person in their own voice (docs/talking-video.md): Ammor's nine playbook topics, the cloned voice
(connector elevenlabs-voice), MAGI-2 through the company's Higgsfield account, the check of a finished clip (Gemini through
OpenRouter), and the two cards on the Connections page (keys; a subscription signed in to). Every outside service is a fake."""

from __future__ import annotations

import array
import base64
import importlib.util
import json
import math
import random
import re
import wave
from pathlib import Path

import httpx
import pytest

from agentco import contracts
from agentco.apps.pages.services import data as data_mod
from agentco.apps.pages.services import signin
from agentco.apps.pages.services.data import Data, DataError
from agentco.catalog import load_catalog
from agentco.envfile import read_env, write_env
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime.connectors import load_python_tools
from agentco.schema import CompanyConfig
from agentco.switch import read_company
from test_higgsfield_mcp import ACCOUNT, JOB_VIDEO, FakeClerk, Reply, _module

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
LIBRARY = MARKET / "packages" / "marketing-playbook" / "library"
TOPICS = ("00-kreator-video", "user-intention", "talking-video", "character-sheet", "voice-clone", "video-prompt",
          "body-language", "film", "higgsfield-mcp", "cost-control", "quality-check")
PHOTO = b"\xff\xd8\xff\xe0" + b"0" * 64


# ------------------------------------------------------------------ the nine topics (the zip's own checks)

def topics():
    return {name: (LIBRARY / f"{name}.md").read_text(encoding="utf-8") for name in TOPICS}


def test_every_topic_is_there_for_ammor_with_one_title_and_a_full_header():
    for name, text in topics().items():
        head = re.match(r"^---\n(.*?)\n---\n", text.replace("\r\n", "\n"), re.S)
        assert head, name
        for key in ("title", "about", "source"):
            assert re.search(rf"^{key}: .{{10,}}", head.group(1), re.M), (name, key)
        assert "for: [montage]" in head.group(1), name
        prose, fenced = [], False
        for line in text.splitlines():
            if line.startswith("```"):
                fenced = not fenced
            elif not fenced:
                prose.append(line)
        assert sum(line.startswith("# ") for line in prose) == 1, name


@pytest.mark.parametrize("marker,owner", [("haarcascade", "character-sheet"), ("[whispers]", "voice-clone"),
                                          ("Se-er-em", "voice-clone"), ("rest position", "body-language"),
                                          ("+0.45", "quality-check"), ("| `magi_2` (1080p, face + voice) |", "cost-control")])
def test_each_fact_has_one_home(marker, owner):
    assert [n for n, text in topics().items() if marker in text] == [owner]


def test_the_entry_point_names_every_topic_and_soul_is_banned_with_the_reason():
    all_topics = topics()
    for name in TOPICS[1:]:
        assert f"`{name}`" in all_topics[TOPICS[0]], name
    assert "keeping a face from a reference" in all_topics["character-sheet"]
    assert not [n for n, t in all_topics.items() if "cinematic lighting" in t and n != "video-prompt"]


def test_the_topics_name_only_tools_this_platform_has_and_no_real_person_or_key():
    cat = load_catalog(MARKET)
    known = {f"{cap}:{t.name}" for cap in ("creative", "voiceover") for t in cat.capabilities[cap].tools}
    known |= {f"talking-film:{t.name}" for t in cat.packages["talking-film"].tools}
    for name, text in topics().items():
        for ref in re.findall(r"\b((?:creative|voiceover|talking-film):[a-z_]+)", text):
            assert ref in known, (name, ref)
        assert not re.search(r"sk_[A-Za-z0-9]{8}|audio_urls|curl -X PUT|systemctl|\bssh\b|cloudfront", text), name


# ------------------------------------------------------------------ the agent

def plan_with(montage: bool, **connectors):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["departments"]["marketing"] = {"enabled": True, "agents": {} if montage else {"montage": False}}
    cfg["connectors"].update({"creative": {"use": "higgsfield-mcp", "mode": "mock"}, **connectors})
    return resolve(cat, CompanyConfig(**cfg))


def test_ammor_has_the_video_tools_beside_the_studio_and_the_voice_is_demo_until_connected():
    without = plan_with(False)
    assert without.ok and "marketing.montage" not in without.agents and "voiceover" not in without.connectors
    plan = plan_with(True)
    assert plan.ok, plan.errors
    ammor = plan.agents["marketing.montage"]
    assert ammor.persona == "Ammor"
    assert {"creative:person_video", "creative:check_talking_video", "creative:lipsync_video", "creative:balance",
            "voiceover:make_recording", "marketing-playbook:read"} <= set(ammor.tools)
    assert {"creative:talking_video", "video:talking_video", "video:cut_clip"} <= set(ammor.tools)      # what was there stays
    assert plan.connectors["voiceover"].connector == "elevenlabs-voice" and plan.connectors["voiceover"].mode == "mock"
    agent = next(a for a in load_catalog(MARKET).departments["marketing"].agents if a.id == "montage")
    for lang in ("en", "uz"):
        for needed in ("creative:person_video", "00-kreator-video", "talking-film:film_estimate", "talking-film:make_film",
                       "talking-film:film_again", "Soul"):
            assert needed in agent.prompt[lang], (lang, needed)
    assert "unlike the other generations it waits for the Approve button" in agent.prompt["en"]


def test_with_an_image_system_that_makes_no_person_videos_the_plan_still_works():
    plan = plan_with(True, creative={"use": "higgsfield", "mode": "mock"})
    assert plan.ok, plan.errors
    assert "creative:person_video" not in plan.agents["marketing.montage"].tools


def test_a_recording_and_a_person_video_wait_for_a_person_and_a_price_question_does_not():
    cat = load_catalog(MARKET)
    tools = {f"{c}:{t.name}": t for c in ("creative", "voiceover") for t in cat.capabilities[c].tools}
    for name in ("creative:person_video", "creative:lipsync_video", "voiceover:make_recording"):
        assert tools[name].write and tools[name].preview and tools[name].approval is not False, name
    for name in ("creative:balance", "creative:generations", "creative:check_talking_video", "voiceover:voices", "voiceover:recordings"):
        assert not tools[name].write, name


def test_demo_answers_fit_the_contracts(tmp_path):
    for conn, cap, names in (("higgsfield-mcp", "creative", ("balance", "person_video", "lipsync_video", "generations", "check_talking_video")),
                             ("elevenlabs-voice", "voiceover", ("voices", "recordings", "make_recording"))):
        impl = load_python_tools(conn, "tools.py", "mock", MARKET)
        for name in names:
            spec = contracts.tool(cap, name)
            answer = impl[name](**(spec.sample or {k: "x" for k in spec.input_schema.get("required", [])}))
            assert answer["demo"] is True and contracts.check_answer(cap, name, answer) == [], (conn, name)


# ------------------------------------------------------------------ MAGI-2 through the Higgsfield account

def tone(path: Path, seconds: float, seed: int = 1, rate: int = 16000) -> Path:
    """A WAV whose loudness changes ten times a second as `seed` says: a rhythm of its own, like a spoken sentence."""
    pattern = [random.Random(seed * 1000 + i).random() for i in range(400)]
    samples = array.array("h", (int(9000 * pattern[int(i / rate * 10)] * math.sin(i / 7)) for i in range(int(rate * seconds))))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return path


@pytest.fixture
def studio(tmp_path, monkeypatch):
    """A signed-in company with a character sheet and a 5.56-second recording, and Higgsfield's server as a fake."""
    home = tmp_path / "client-demo"
    (home / "data" / "kreator" / "voice").mkdir(parents=True)
    sheet = home / "data" / "kreator" / "characters" / "rahbar"
    sheet.mkdir(parents=True)
    for i in range(6):
        (sheet / f"{i}.jpg").write_bytes(PHOTO)
    tone(home / "data" / "kreator" / "voice" / "line.wav", 5.56)
    write_env(home / ".env", {"HIGGSFIELD_MCP_REFRESH_TOKEN": "ref-1", "HIGGSFIELD_MCP_CLIENT_ID": "client-1"})
    for k in list(__import__("os").environ):
        if k.startswith(("HIGGSFIELD_MCP_", "ELEVENLABS_")):
            monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("COMPANY_DIR", str(home))
    monkeypatch.setenv("COMPANY_LANGUAGE", "uz")
    fake = FakeClerk()
    fake.puts = []
    monkeypatch.setattr(httpx, "get", fake.get)
    monkeypatch.setattr(httpx, "post", fake.post)

    def put(url, content=None, headers=None, timeout=None):
        fake.puts.append((url, headers))
        return Reply(200, {})
    monkeypatch.setattr(httpx, "put", put)
    monkeypatch.setitem(ACCOUNT, "generate_video", lambda f, a: {"cost": {"credits": 2.5 * a["params"].get("duration", 5)}})
    monkeypatch.setitem(ACCOUNT, "generate_video_batch", lambda f, a: {"jobs": [{"index": 0, "job_id": JOB_VIDEO}]})
    monkeypatch.setitem(ACCOUNT, "media_upload", lambda f, a: {"upload_url": f"https://up.example/{a['filename']}", "media_id": f"m-{a['filename']}"})
    monkeypatch.setitem(ACCOUNT, "media_confirm", lambda f, a: {"ok": True})
    monkeypatch.setitem(ACCOUNT, "balance", lambda f, a: {"credits": 982.5, "subscription_plan_type": "plus"})
    hf = _module("tools")
    hf.MODE = "real"
    fake.hf, fake.home = hf, home
    return fake


def test_a_person_video_is_priced_before_anything_leaves_the_server_and_then_made_in_one_call(studio):
    hf = studio.hf
    preview = hf.person_video("voice/line.wav", "Evening. The man from the reference photos speaks.", dry_run=True)
    assert preview["ok"] and preview["pinned"] == {"seconds": 6} and preview["credits"] == 15
    assert "15 kredit" in preview["preview"] and "line.wav (5.56 s)" in preview["preview"] and "Rasmlar: 6" in preview["preview"]
    assert "Lab tuzatish" in preview["preview"] and "Balans: 982.5 kredit" in preview["preview"]
    assert not studio.puts and {n for n, _ in studio.tools} == {"generate_video", "balance"}   # prices, nothing uploaded
    made = hf.person_video("voice/line.wav", "Evening.", seconds=6)
    assert made["status"] == "in_progress" and made["request_id"] == JOB_VIDEO and JOB_VIDEO in made["message"]
    assert contracts.check_answer("creative", "person_video", made) == []
    sent = next(a for n, a in studio.tools if n == "generate_video_batch")["requests"][0]["params"]
    assert (sent["model"], sent["duration"], sent["resolution"], sent["aspect_ratio"]) == ("magi_2", 6, "1080p", "9:16")
    assert [m["role"] for m in sent["medias"]] == ["image_references"] * 6 + ["audio_references"]
    assert len(studio.puts) == 7 and all(u.startswith("https://up.example/") for u, _ in studio.puts)
    listed = hf.generations()
    assert listed["rows"][0]["request_id"] == JOB_VIDEO and listed["rows"][0]["voice"] == "voice/line.wav"
    assert contracts.check_answer("creative", "generations", listed) == []


def test_the_model_is_told_the_exact_words_of_the_recording(studio):
    (studio.home / "data" / "kreator" / "voice" / "line.json").write_text(json.dumps(
        {"text": "[excited] QQ Academy'da!", "spoken": "[excited] Qa-Qa Akademiyada!", "language": "uz"}), encoding="utf-8")
    studio.hf.person_video("voice/line.wav", "Evening.", seconds=6)
    sent = next(a for n, a in studio.tools if n == "generate_video_batch")["requests"][0]["params"]
    assert sent["prompt"] == 'Evening. The person speaks Uzbek and says exactly these words, nothing more: "Qa-Qa Akademiyada!"'


def test_a_films_shot_is_priced_by_its_length_and_made_with_or_without_a_voice_and_the_person(studio, monkeypatch):
    hf = studio.hf
    monkeypatch.setitem(ACCOUNT, "generate_video", lambda f, a: {"cost": {"credits": (3.3 if a["params"]["model"] == "sync_so" else 2.5)
                                                                          * a["params"].get("duration", 5)}})
    priced = hf.film_shot("Camera A: medium shot from the left wing.", 6, dry_run=True)
    assert priced["credits"] == 15 and priced["credits_lip_fix"] == pytest.approx(19.8) and not studio.puts
    assert priced["credits_left_today"] == 150                                            # the day's own limit, for a whole film
    assert hf.film_shot("Camera A: medium shot.", 18, dry_run=True)["credits_lip_fix"] is None        # 59.4: above the limit of 50
    silent = hf.film_shot("Camera B: wide shot of the hall.", 4, show_person=False, label="film-1-2-try1")
    assert contracts.check_answer("creative", "film_shot", silent) == []
    sent = [a for n, a in studio.tools if n == "generate_video_batch"][-1]["requests"][0]["params"]
    assert "medias" not in sent and sent["model"] == "magi_2" and sent["duration"] == 4
    spoken = hf.film_shot("Camera A: medium shot from the left wing.", 6, voice="voice/line.wav", label="film-1-1-try1")
    sent = [a for n, a in studio.tools if n == "generate_video_batch"][-1]["requests"][0]["params"]
    assert spoken["request_id"] == JOB_VIDEO and [m["role"] for m in sent["medias"]] == ["image_references"] * 6 + ["audio_references"]
    rows = hf.generations()["rows"]
    assert [r["label"] for r in rows] == ["film-1-1-try1", "film-1-2-try1"] and rows[0]["kind"] == "film_shot"
    assert contracts.check_answer("creative", "generations", {"rows": rows}) == []
    for args, why in ((("x" * 20, 3), "4–30"), (("kadr", 5), "prompt is empty"), (("Camera A: medium shot.", 5, "voice/line.wav"), "never sped up")):
        assert why in hf.film_shot(*args, dry_run=True)["error"]


def test_a_busy_account_says_so_and_a_dropped_upload_is_tried_again(studio, monkeypatch):
    hf = studio.hf
    monkeypatch.setitem(ACCOUNT, "generate_video_batch", lambda f, a: {"error": "Rate limit reached: max 6 concurrent job(s)"})
    assert hf.film_shot("Camera B: wide shot of the hall.", 4, show_person=False)["busy"] is True
    monkeypatch.setattr(hf, "UPLOAD_PAUSE", 0)
    answers = [Reply(503, {}), Reply(412, {})]                                            # dropped, then: it is already there
    monkeypatch.setattr(httpx, "put", lambda *a, **k: answers.pop(0))
    assert hf._upload(studio.home / "data" / "kreator" / "voice" / "line.wav", "audio") == "m-line.wav" and not answers
    monkeypatch.setattr(httpx, "put", lambda *a, **k: Reply(403, {}))
    with pytest.raises(hf.SignInError, match="HTTP 403"):
        hf._upload(studio.home / "data" / "kreator" / "characters" / "rahbar" / "0.jpg", "image")


def test_the_lip_fix_finds_the_face_that_speaks(studio, monkeypatch):
    monkeypatch.setattr(studio.hf, "_status", lambda job, wait: {"status": "completed", "url": "https://x/v.mp4"})
    assert studio.hf.lipsync_video(JOB_VIDEO, "voice/line.wav", label="film-1-1-lips2")["ok"]
    sent = [a for n, a in studio.tools if n == "generate_video_batch"][-1]["requests"][0]["params"]
    assert sent["active_speaker_detection"] == {"auto_detect": True} and sent["sync_mode"] == "silence"


def test_the_voice_is_never_sped_up_and_the_limits_hold(studio):
    hf, voice = studio.hf, studio.home / "data" / "kreator" / "voice"
    assert "never sped up" in hf.person_video("voice/line.wav", "x", seconds=5, dry_run=True)["error"]
    tone(voice / "short.wav", 1.2)
    assert "2–30" in hf.person_video("voice/short.wav", "x", dry_run=True)["error"]
    tone(voice / "long.wav", 21)                                                       # 22 s = 55 credits, above 50
    assert "above the limit of 50" in hf.person_video("voice/long.wav", "x", dry_run=True)["error"]
    assert "prompt is empty" in hf.person_video("voice/line.wav", " ", dry_run=True)["error"]
    assert "seconds is needed" in hf.person_video("https://cdn.example/a.mp3", "x", dry_run=True)["error"]


def test_only_the_companys_own_studio_folder_is_read_and_never_another_persons_face(studio, monkeypatch):
    hf = studio.hf
    for bad in ("../../.env", str(studio.home / ".env"), "voice/../../../.env", "", "nothing.mp3"):
        assert "data/kreator or video folder" in hf.person_video(bad, "x", dry_run=True)["error"], bad
    assert "no character sheet named boshqa" in hf.person_video("line.wav", "x", character="boshqa", dry_run=True)["error"]
    assert "data/kreator or video folder" in hf.person_video("line.wav", "x", character_images=["../../.env"], dry_run=True)["error"]
    second = studio.home / "data" / "kreator" / "characters" / "hamkor"
    second.mkdir()
    (second / "1.png").write_bytes(PHOTO)
    assert "whose video is it" in hf.person_video("line.wav", "x", dry_run=True)["error"]
    assert hf.person_video("line.wav", "x", character="Hamkor", dry_run=True)["ok"]
    (studio.home / "video" / "inbox").mkdir(parents=True)                              # a photo the person sent in a chat
    (studio.home / "video" / "inbox" / "sent.jpg").write_bytes(PHOTO)
    assert "Rasmlar: 1" in hf.person_video("line.wav", "x", character_images=["sent.jpg"], dry_run=True)["preview"]
    monkeypatch.setenv("HIGGSFIELD_MCP_CHARACTER_URLS", "https://cdn.example/1.jpg, https://cdn.example/2.jpg")
    assert "Rasmlar: 2" in hf.person_video("line.wav", "x", dry_run=True)["preview"]     # the card's links: the standing sheet


def test_the_sign_in_renewed_by_another_process_is_used_and_kept(studio):
    """The trap that ended the sign-in: the runtime kept the refresh token it started with."""
    write_env(studio.home / ".env", {"HIGGSFIELD_MCP_REFRESH_TOKEN": "ref-newer"})
    assert studio.hf.balance() == {"credits": 982.5, "plan": "plus", "max_per_generation": 50}
    assert [d["refresh_token"] for name, d in studio.calls if name == "token"] == ["ref-newer"]
    assert read_env(studio.home / ".env")["HIGGSFIELD_MCP_REFRESH_TOKEN"] == "ref-2"


def test_the_days_credit_limit_holds_for_a_person_video_too(studio, monkeypatch):
    monkeypatch.setenv("HIGGSFIELD_MCP_DAY_CREDITS", "20")
    assert studio.hf.person_video("line.wav", "Evening.")["request_id"] == JOB_VIDEO                  # 15 of today's 20
    assert "of today's 20" in studio.hf.person_video("line.wav", "Evening.", dry_run=True)["error"]


def test_asking_for_a_job_that_is_not_ours_is_not_a_failed_system(studio):
    assert studio.hf.generation_status("demo-req-2")["unavailable"] is True
    assert studio.hf.check_talking_video("demo-req-3", "voice/demo.mp3")["unavailable"] is True


# ------------------------------------------------------------------ the check of a finished clip

def quality():
    spec = importlib.util.spec_from_file_location("t_quality", MARKET / "connectors" / "higgsfield-mcp" / "quality.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_same_recording_is_ours_a_little_later_too_and_another_one_is_not(tmp_path):
    q = quality()
    a = q.envelope(tone(tmp_path / "a.wav", 4))
    score, shift = q.best_match(a, a)
    assert score > 0.99 and shift == 0 and q.verdict(score) == "ours"
    late = [0.0] * 10 + a                                                               # 200 ms later
    score, shift = q.best_match(late, a)
    assert score > 0.95 and shift == 200
    other = q.envelope(tone(tmp_path / "b.wav", 4, seed=2))
    assert q.verdict(q.best_match(other, a)[0]) != "ours"
    assert (q.verdict(0.801), q.verdict(0.46), q.verdict(0.3)) == ("ours", "unclear", "another_voice")


def test_the_check_sums_up_the_voice_and_the_face(monkeypatch, tmp_path):
    q = quality()
    monkeypatch.setattr(q, "fetch", lambda url, target: target.write_bytes(b"v"))
    monkeypatch.setattr(q, "facts", lambda v: {"seconds": 6.16, "width": 1080, "height": 1920, "mean_volume_db": -19.0})
    monkeypatch.setattr(q, "frames", lambda v, s, f: [PHOTO] * 3)

    def deliver(verdict, face):
        monkeypatch.setattr(q, "voice", lambda v, r, f: {"sound": True, "match": 0.8, "shift_ms": 0, "verdict": verdict})
        monkeypatch.setattr(q, "face", lambda shots, photos, f: face)
        answer = dict(q.check("https://x/v.mp4", tmp_path / "r.mp3", []), request_id="r")
        assert contracts.check_answer("creative", "check_talking_video", answer) == []
        return answer["deliver"]
    good = {"checked": True, "same_person_in_frames": True, "matches_photos": "yes", "face_height_percent": [27.0], "big_enough": True, "problems": []}
    assert deliver("ours", good) == "yes"
    assert deliver("unclear", good) == "ask"
    assert deliver("another_voice", good) == "no"
    assert deliver("ours", {**good, "big_enough": False}) == "no"
    assert deliver("ours", {**good, "matches_photos": "no"}) == "no"
    assert deliver("ours", {"checked": False, "why": "no key"}) == "ask"
    monkeypatch.setattr(q, "face", lambda *a: pytest.fail("only the voice was asked for"))
    monkeypatch.setattr(q, "voice", lambda v, r, f: {"sound": True, "match": 0.9, "shift_ms": 0, "verdict": "ours"})
    assert q.check("https://x/v.mp4", tmp_path / "r.mp3", [], look=False)["deliver"] == "yes"


def test_the_face_is_looked_at_by_gemini_through_openrouter_on_the_companys_key(monkeypatch, tmp_path):
    q = quality()
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert q.face([PHOTO], [], tmp_path)["checked"] is False                          # said, never pretended
    asked = {}

    def post(url, headers=None, json=None, timeout=None):
        asked.update(url=url, auth=headers["Authorization"], body=json)
        content = '{"same_person_in_frames": true, "matches_photos": "yes", "face_height_percent": [27, 18], "problems": []}'
        return Reply(200, {"choices": [{"message": {"content": content}}], "usage": {"cost": 0.004}})
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-test")
    out = q.face([PHOTO, PHOTO], ["https://cdn.example/1.jpg"], tmp_path)
    assert asked["url"] == "https://openrouter.ai/api/v1/chat/completions" and asked["auth"] == "Bearer or-test"
    assert asked["body"]["model"] == "google/gemini-3.8-flash"
    assert sum(p["type"] == "image_url" for p in asked["body"]["messages"][-1]["content"]) == 3
    assert out["checked"] and out["big_enough"] is False and out["cost_usd"] == 0.004 and out["photos"] == 1


# ------------------------------------------------------------------ the cloned voice (ElevenLabs)

class FakeEleven:
    """ElevenLabs' API as its documentation describes it."""

    def __init__(self):
        self.calls, self.audio = [], b"\xff\xfb" + b"0" * 88958                        # 88 960 bytes = 5.56 s at 128 kbit/s
        self.no_times = False

    def request(self, method, url, headers=None, timeout=None, params=None, json=None):
        self.calls.append((method, url, params, json))
        assert headers["xi-api-key"].startswith("sk_")
        if url.endswith("/v2/voices"):
            return Reply(200, {"voices": [{"voice_id": "premade0000001", "name": "Aria", "category": "premade"},
                                          {"voice_id": "clone000000001", "name": "Rahbar", "category": "cloned"}], "has_more": False})
        if url.endswith("/v1/user/subscription"):
            return Reply(200, {"tier": "starter", "character_count": 13536, "character_limit": 38573})
        if url.endswith("/with-timestamps"):
            if self.no_times:
                return Reply(422, {"detail": {"message": "this model gives no timestamps"}})
            chars = [c for c in json["text"]]
            return Reply(200, {"audio_base64": base64.b64encode(self.audio).decode(), "alignment": {
                "characters": chars, "character_start_times_seconds": [i * 0.1 for i in range(len(chars))],
                "character_end_times_seconds": [i * 0.1 + 0.1 for i in range(len(chars))]}})
        if "/v1/text-to-speech/" in url or url.endswith("/v1/sound-generation"):
            reply = Reply(200, {}, {"content-type": "audio/mpeg"})
            reply.content = self.audio
            return reply
        raise AssertionError(url)


@pytest.fixture
def eleven(tmp_path, monkeypatch):
    home = tmp_path / "client-demo"
    home.mkdir()
    monkeypatch.setenv("COMPANY_DIR", str(home))
    monkeypatch.setenv("COMPANY_LANGUAGE", "uz")
    for k in ("ELEVENLABS_VOICE_ID", "ELEVENLABS_VOICE_MODEL", "ELEVENLABS_VOICE_LANGUAGE", "ELEVENLABS_VOICE_MAX_CHARS",
              "ELEVENLABS_VOICE_PRONOUNCE", "ELEVENLABS_VOICE_OTHER_ID", "AGENTCO_FFMPEG"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "sk_test")
    fake = FakeEleven()
    monkeypatch.setattr(httpx, "request", fake.request)
    monkeypatch.setattr("shutil.which", lambda name: None)                             # no ffprobe: the length from the size
    fake.impl = load_python_tools("elevenlabs-voice", "tools.py", "real", MARKET)
    fake.home = home
    return fake


def test_the_voices_show_the_standing_clone_first_and_the_characters_left(eleven):
    out = eleven.impl["voices"]()
    assert contracts.check_answer("voiceover", "voices", out) == []
    assert out["voices"][0] == {"voice_id": "clone000000001", "name": "Rahbar", "kind": "clone", "standing": True}
    assert (out["plan"], out["characters_used"], out["characters_limit"]) == ("starter", 13536, 38573)


def test_a_recording_is_previewed_word_for_word_then_kept_with_its_exact_length(eleven):
    text = "[excited] Biznesdagi eng katta xato! [pause] Hozir aytaman."
    preview = eleven.impl["make_recording"](text, dry_run=True)
    assert f"«{text}»" in preview["preview"] and "Rahbar" in preview["preview"]
    assert preview["pinned"] == {"voice_id": "clone000000001", "model": "eleven_v4", "language": "uz", "spoken": text}
    assert not any("text-to-speech" in url for _, url, _, _ in eleven.calls)             # nothing said yet
    out = eleven.impl["make_recording"](text, **preview["pinned"])
    assert contracts.check_answer("voiceover", "make_recording", out) == []
    assert out["seconds"] == 5.56 and out["video_seconds"] == 6 and Path(out["document"]).read_bytes() == eleven.audio
    method, url, params, body = eleven.calls[-1]
    assert url.endswith("/v1/text-to-speech/clone000000001/with-timestamps") and params == {"output_format": "mp3_44100_128"}
    assert body["text"] == text and body["model_id"] == "eleven_v4" and body["voice_settings"]["stability"] == 0.4
    assert (eleven.home / "data" / "kreator" / out["file"]).is_file()
    listed = eleven.impl["recordings"]()
    assert listed["rows"][0]["file"] == out["file"] and listed["rows"][0]["text"] == text
    assert contracts.check_answer("voiceover", "recordings", listed) == []


def test_the_recording_goes_to_the_chat_as_a_voice_message_and_no_other_path_does(eleven, tmp_path):
    from agentco.runtime.engine import Engine
    engine = Engine.__new__(Engine)
    engine._local, engine.company_dir = type("L", (), {})(), tmp_path
    made = eleven.impl["make_recording"]("Salom.", voice_id="clone000000001")["document"]
    secret = tmp_path / "x.mp3"
    secret.write_bytes(b"x")
    for doc in (str(secret), made, made):
        engine._collect_media("voiceover:make_recording", {"document": doc, "ok": True})
    assert engine.media() == [{"kind": "voice", "path": made}]


def test_names_are_approved_as_they_will_be_said_and_every_word_keeps_its_second(eleven, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_VOICE_PRONOUNCE", "QQ Academy = Qa-Qa Akademiya")
    preview = eleven.impl["make_recording"]("QQ Academy'da CRM o'rgatamiz.", dry_run=True)
    assert "«Qa-Qa Akademiyada Se-er-em o'rgatamiz.»" in preview["preview"] and "Yozilgani: «QQ Academy'da CRM o'rgatamiz.»" in preview["preview"]
    monkeypatch.setenv("ELEVENLABS_VOICE_PRONOUNCE", "QQ Academy = Boshqacha")               # changed after the approval: what was approved is said
    out = eleven.impl["make_recording"]("QQ Academy'da CRM o'rgatamiz.", **preview["pinned"])
    assert eleven.calls[-1][3]["text"] == "Qa-Qa Akademiyada Se-er-em o'rgatamiz." and out["timeline"][0]["say"].startswith("Qa-Qa")
    monkeypatch.setenv("ELEVENLABS_VOICE_PRONOUNCE", "QQ Academy = Qa-Qa Akademiya")
    one = eleven.impl["recordings"](file=out["file"])
    assert contracts.check_answer("voiceover", "recordings", one) == []
    assert [w[0] for w in one["rows"][0]["words"]] == ["QQ", "Academy'da", "CRM", "o'rgatamiz."] and one["rows"][0]["words"][0][1] == 0.0
    assert "words" not in eleven.impl["recordings"]()["rows"][0] and "not a recording" in eleven.impl["recordings"](file="../x")["error"]


def test_a_model_without_times_still_speaks_and_is_paid_once(eleven):
    eleven.no_times = True
    out = eleven.impl["make_recording"]("Salom, dunyo.")
    assert out["ok"] and out["timeline"] == [] and [u.rsplit("/", 1)[-1] for _, u, _, _ in eleven.calls[-2:]] == ["with-timestamps", "clone000000001"]


def test_a_sound_effect_is_made_once_and_the_other_persons_voice_is_marked(eleven, monkeypatch):
    preview = eleven.impl["make_sound"]("an audience applauding, indoor hall", 6, dry_run=True)
    assert preview["ok"] and not eleven.calls
    first, second = (eleven.impl["make_sound"]("an audience applauding, indoor hall", 6) for _ in range(2))
    assert contracts.check_answer("voiceover", "make_sound", first) == [] and first["file"] == second["file"] and second["again"] is True
    assert sum(u.endswith("/v1/sound-generation") for _, u, _, _ in eleven.calls) == 1
    assert (eleven.home / "data" / "kreator" / first["file"]).is_file()
    assert "1–22" in eleven.impl["make_sound"]("an audience applauding", 40)["error"]
    monkeypatch.setenv("ELEVENLABS_VOICE_OTHER_ID", "premade0000001")
    assert [v.get("other") for v in eleven.impl["voices"]()["voices"]] == [None, True]


@pytest.mark.parametrize("text,why", [("Салом, бизнесмен!", "Latin"), ("[excited] [pause]", "nothing to say"), ("", "nothing to say"),
                                      ("a" * 1001, "above the limit of 1000")])
def test_a_wasted_recording_is_refused_before_it_is_paid(eleven, text, why):
    assert why in eleven.impl["make_recording"](text, dry_run=True)["error"]
    assert not any("text-to-speech" in url for _, url, _, _ in eleven.calls)


def test_the_keys_id_is_not_the_key_and_is_said_so(eleven, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "3d4101ceba533f")
    assert "starts with sk_" in eleven.impl["voices"]()["error"] and not eleven.calls


# ------------------------------------------------------------------ the two cards on the Connections page

class Cards(Data):
    """The Connections page of a company whose agents make pictures and recordings, without a database."""

    def __init__(self, home, tools=("creative:generate_image", "voiceover:voices")):
        super().__init__(home, MARKET, restart=lambda d: self.restarts.append(d) or True)
        self.restarts, self._tools = [], list(tools)

    def _org(self):
        caps = {t.split(":")[0] for t in self._tools}
        named = read_company(self.company_dir / "company.yaml")[1].get("connectors") or {}
        plan = {"creative": {"connector": "higgsfield", "mode": "real"}, "voiceover": {"connector": "elevenlabs-voice", "mode": "mock"}}
        return {"agents": {"marketing.montage": {"tools": self._tools, "department": "marketing"}},
                "departments": {"marketing": {"name": "Marketing"}},
                "connectors": {c: {"connector": named[c]["use"], "mode": named[c]["mode"]} if c in named else v
                               for c, v in plan.items() if c in caps}}


@pytest.fixture
def company(tmp_path, monkeypatch):
    home = tmp_path / "client-cards"
    home.mkdir()
    (home / "company.yaml").write_text("company: {id: demo, name: Demo Burger, industry_pack: general}\n"
                                       "connectors:\n  creative: {use: higgsfield, mode: real}\n", encoding="utf-8")
    monkeypatch.setattr(data_mod.service, "is_running", lambda d: (False, None))
    signin._tries.clear()
    return home


def card(page, cid):
    return next((s for s in page["systems"] if s["id"] == cid), None)


def test_both_cards_are_there_for_a_company_whose_agents_ask_them_and_for_nobody_else(company):
    page = Cards(company).connections("uz")
    higgs, voice = card(page, "higgsfield-mcp"), card(page, "elevenlabs-voice")
    assert higgs["state"] == "unused" and higgs["offer"] and voice["state"] == "demo"
    assert higgs["signin"] == {"signed_in": False} and "signin" not in voice
    assert higgs["replaces"] and voice["replaces"] == []                              # pictures are made by another system now
    assert {k["var"] for k in higgs["keys"] if not k["typed"]} == {"HIGGSFIELD_MCP_REFRESH_TOKEN", "HIGGSFIELD_MCP_CLIENT_ID"}
    assert {"HIGGSFIELD_MCP_MAX_CREDITS", "HIGGSFIELD_MCP_DAY_CREDITS", "HIGGSFIELD_MCP_CHARACTER_URLS",
            "HIGGSFIELD_MCP_TALK_MODEL"} <= {k["var"] for k in higgs["keys"]}
    assert [k["var"] for k in voice["keys"]][:2] == ["ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID"] and voice["keys"][0]["label"]
    nobody = Cards(company, ("pos:sales_summary",))
    (company / "company.yaml").write_text("company: {id: demo, name: Demo Burger, industry_pack: general}\n", encoding="utf-8")
    page = nobody.connections("uz")
    assert card(page, "higgsfield-mcp") is None and card(page, "elevenlabs-voice") is None
    with pytest.raises(DataError):
        nobody.connect("elevenlabs-voice", {"ELEVENLABS_API_KEY": "sk_x"}, "uz")


def test_elevenlabs_is_connected_from_its_card_and_the_keys_id_is_refused(company):
    cards = Cards(company)
    with pytest.raises(DataError) as bad:
        cards.connect("elevenlabs-voice", {"ELEVENLABS_API_KEY": "3d4101ceba533f"}, "uz")
    assert bad.value.code == "data.value_starts" and "3d4101" not in str(bad.value) and not (company / ".env").exists()
    done = cards.connect("elevenlabs-voice", {"ELEVENLABS_API_KEY": "sk_secret", "ELEVENLABS_VOICE_ID": "clone000000001"}, "uz")
    assert done["restarted"] and "sk_secret" not in json.dumps(done)
    named = read_company(company / "company.yaml")[1]["connectors"]
    assert named["voiceover"] == {"use": "elevenlabs-voice", "mode": "real"}
    assert named["creative"] == {"use": "higgsfield", "mode": "real"}               # nothing else moved
    shown = card(cards.connections("uz"), "elevenlabs-voice")
    assert shown["state"] == "real" and not shown["offer"] and "sk_secret" not in json.dumps(shown)


def test_the_higgsfield_subscription_is_signed_in_to_from_its_card(company, studio, monkeypatch):
    cards = Cards(company)
    with pytest.raises(DataError) as early:                                            # fields alone do not connect it
        cards.connect("higgsfield-mcp", {"HIGGSFIELD_MCP_MAX_CREDITS": "200"}, "uz")
    assert early.value.code == "signin.first"
    with pytest.raises(DataError) as late:
        signin.finish(cards, "higgsfield-mcp", "http://127.0.0.1/callback?code=code-1&state=x", "uz")
    assert late.value.code == "signin.late"
    begun = signin.start(cards, "higgsfield-mcp", "uz")
    assert begun["url"].startswith("https://clerk.higgsfield.ai/oauth/authorize?")
    query = dict(p.split("=", 1) for p in begun["url"].split("?", 1)[1].split("&"))
    studio.challenge = query["code_challenge"]
    with pytest.raises(DataError) as wrong:                                            # another try's address: refused, may be pasted again
        signin.finish(cards, "higgsfield-mcp", "http://127.0.0.1/callback?code=code-1&state=other", "uz")
    assert wrong.value.code == "signin.bad_paste"
    real = studio.mcp
    monkeypatch.setattr(studio, "mcp", lambda message, headers: real(message, {**headers, "Authorization": "Bearer acc-2"}))
    done = signin.finish(cards, "higgsfield-mcp", f"http://127.0.0.1/callback?code=code-1&state={query['state']}", "uz")
    assert "plus" in done["message"] and "982.5" in done["message"] and done["restarted"]
    assert "ref-1" not in json.dumps(done) and "code-1" not in json.dumps(done)
    env = read_env(company / ".env")
    assert env["HIGGSFIELD_MCP_REFRESH_TOKEN"] == "ref-1" and env["HIGGSFIELD_MCP_CLIENT_ID"] == "client-1"
    assert "HIGGSFIELD_MCP_REFRESH_TOKEN" not in __import__("os").environ               # the page's process keeps none of it
    assert read_company(company / "company.yaml")[1]["connectors"]["creative"] == {"use": "higgsfield-mcp", "mode": "real"}
    cards.connect("higgsfield-mcp", {"HIGGSFIELD_MCP_MAX_CREDITS": "200"}, "uz")
    shown = card(cards.connections("uz"), "higgsfield-mcp")
    assert shown["signin"] == {"signed_in": True} and "ref-1" not in json.dumps(shown)
    gone = signin.forget(cards, "higgsfield-mcp", "uz")
    assert gone["restarted"] and "HIGGSFIELD_MCP_REFRESH_TOKEN" not in read_env(company / ".env")
    assert ("revoke", "ref-1") in [(n, d.get("token")) for n, d in studio.calls]


def test_a_system_with_keys_has_no_sign_in(company):
    with pytest.raises(DataError) as no:
        signin.start(Cards(company), "elevenlabs-voice", "uz")
    assert no.value.code == "signin.none"
