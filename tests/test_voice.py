"""Voice messages: a front turns speech into text with the company's `speech` connector, for the agents company.yaml
`voice:` lists (every agent when it says nothing), then asks exactly as with a typed message (docs/voice.md)."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import httpx
import pytest
import yaml

from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.resolver import resolve, voice_systems
from agentco.runtime.api import CompanyAPI
from agentco.runtime.engine import BudgetExceeded, Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.store import Store
from agentco.runtime.telegram import TelegramError, TelegramGateway
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
OWNER, AZIZ, STRANGER = 1, 777, 999
HR_GROUP = "-500"
VOICE = {"agents": ["ceo"], "terms": ["QQS", "Demo Burger"]}


def base_cfg(voice=VOICE, speech=("elevenlabs", "mock"), tts=None):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["people"] = [{"name": "Otabek", "telegram_id": OWNER, "owner": True},
                     {"name": "Aziz", "telegram_id": AZIZ, "role": "HR menejeri", "can_ask": ["hr"]}]
    if voice is not None:                              # None: company.yaml says nothing about voice
        cfg["voice"] = voice
    if speech:
        cfg["connectors"]["speech"] = {"use": speech[0], "mode": speech[1]}
    if tts:
        cfg["connectors"]["tts"] = {"use": tts[0], "mode": tts[1]}
    return cat, cfg


def gateway(tmp_path, voice=VOICE, replies=("Javob",), hr_group=False, tts=None):
    cat, cfg = base_cfg(voice, tts=tts)
    if hr_group:
        cfg["departments"]["hr"] = {"enabled": True, "telegram_chat": HR_GROUP}
    folder = tmp_path / "client-demo"
    folder.mkdir()
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    engine = Engine(org, ScriptedLLM(list(replies) * 10), Store(), packages_path=[])
    api = CompanyAPI(engine, folder, owner_chat=str(OWNER))
    gw = TelegramGateway(engine, "SECRET-BOT-TOKEN", owner_chat=str(OWNER), api=api)
    gw.me = {"username": "demo_bot"}
    gw.calls = []
    gw.call = lambda method, **p: gw.calls.append((method, p)) or ({"file_path": "voice/file_7.oga"} if method == "getFile" else {"message_id": 1})
    gw.fetch_file = lambda path: b"OggS-fake-voice"
    return gw, engine


def dm(gw, uid, text):
    return gw.route({"message_id": 3, "chat": {"id": uid, "type": "private"}, "from": {"id": uid, "first_name": "X"}, "text": text})


def voice(gw, uid, seconds=6, chat=None, **extra):
    chat = chat or {"id": uid, "type": "private"}
    msg = {"message_id": 4, "chat": chat, "from": {"id": uid, "first_name": "X"},
           "voice": {"file_id": "AwAC-7", "duration": seconds, "mime_type": "audio/ogg"}}
    msg.update(extra)
    return gw.route(msg)


def system(engine):
    return engine.llm.calls[-1]["system"][0]["text"]


def question(engine):
    return engine.llm.calls[-1]["messages"][0]["content"]


# ------------------------------------------------------------------ company.yaml

def test_every_company_hears_and_speaks_through_gemini_unless_it_says_otherwise():
    cat, cfg = base_cfg(voice=None, speech=None)
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok and set(plan.voice["agents"]) == {a for a, v in plan.agents.items() if v.kind == "agent"}
    assert plan.voice["answer"] == "voice"
    used = {c: (plan.connectors[c].connector, plan.connectors[c].mode, plan.connectors[c].env) for c in ("speech", "tts")}
    assert used == {"speech": ("openrouter", "real", ["OPENROUTER_API_KEY"]),          # one key both ways, never demo words
                    "tts": ("openrouter-tts", "real", ["OPENROUTER_API_KEY"])}
    assert voice_systems(cfg) == {"speech": {"use": "openrouter", "mode": "real"}, "tts": {"use": "openrouter-tts", "mode": "real"}}
    cat, cfg = base_cfg(voice={"agents": ["ceo", "nobody"], "answer": "text"}, speech=("groq", "off"))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok and plan.voice["agents"] == ["leadership.ceo"] and "speech" not in plan.connectors
    assert "tts" not in plan.connectors and voice_systems(cfg) == {}
    assert any("'nobody'" in w for w in plan.warnings)
    assert any("Speech recognition is switched off" in w for w in plan.warnings)
    cat, cfg = base_cfg(voice={"agents": [], "max_seconds": 3})
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.voice == {} and "speech" not in plan.connectors and "tts" not in plan.connectors
    assert any("max_seconds" in e for e in plan.errors) and voice_systems(cfg) == {}


# ------------------------------------------------------------------ Telegram

def test_a_voice_message_reaches_the_ceo_as_text(tmp_path, monkeypatch):
    gw, engine = gateway(tmp_path, replies=("CEO javobi",))
    seen = {}
    real_transcribe = engine.connector_tools["speech"]["transcribe"]

    def transcribe(path, language=None, terms=None):
        seen.update(path=path, data=Path(path).read_bytes(), mode=oct(os.stat(path).st_mode & 0o777), terms=terms)
        return real_transcribe(path=path, language=language, terms=terms)
    engine.connector_tools["speech"]["transcribe"] = transcribe
    out = voice(gw, OWNER)
    assert out.startswith("🎤 «Bugungi savdo qanday ketyapti?") and out.endswith("CEO javobi")
    assert "leadership.ceo" in system(engine)                      # the main bot's entry (COO) takes no voice: the CEO does
    asked = question(engine)
    assert "automatic transcript" in asked and "Words they often use: QQS, Demo Burger" in asked
    assert asked.rstrip().endswith("Kecha bilan solishtirib bering.")
    assert seen["data"] == b"OggS-fake-voice" and seen["path"].endswith(".ogg") and seen["mode"] == "0o600"
    assert seen["terms"] == ["QQS", "Demo Burger"]
    assert not os.path.exists(seen["path"])                         # the audio is never kept
    assert ("getFile", {"file_id": "AwAC-7"}) in gw.calls
    usage = engine.store.query("SELECT agent, model FROM usage WHERE model LIKE 'speech:%%'")
    assert usage == [{"agent": "leadership.ceo", "model": "speech:elevenlabs"}]
    heard = [json.loads(r["detail"]) for r in engine.store.audit_rows() if r["kind"] == "voice"]
    assert heard and heard[0]["agent"] == "leadership.ceo" and heard[0]["demo"] is True and "text" not in heard[0]


def test_voice_goes_only_to_agents_that_take_it(tmp_path):
    gw, engine = gateway(tmp_path, replies=("Javob",))
    calls = []
    engine.connector_tools["speech"]["transcribe"] = lambda **kw: calls.append(kw) or {"text": "salom", "cost_usd": 0}
    switched = dm(gw, OWNER, "/coo")
    assert switched.startswith("Endi Saffon · ") and switched.endswith("(COO) bilan gaplashyapsiz. Savolingizni yozing.")
    out = voice(gw, OWNER)                                          # this chat now talks to the COO, who takes no voice
    assert out.startswith("🎤 Saffon · ") and "hozircha ovozli xabar qabul qilmaydi" in out and "/ceo" in out and not calls
    switched = dm(gw, OWNER, "/ceo")
    assert switched.startswith("Endi Ali · ") and "ovozli xabar yuboring" in switched
    assert dm(gw, OWNER, "Oylik natijalar?") == "Javob" and "leadership.ceo" in system(engine)   # typed text follows too
    assert voice(gw, OWNER).endswith("Javob") and len(calls) == 1
    dm(gw, OWNER, "/help")                                          # back to the usual entry
    assert dm(gw, OWNER, "Umumiy holat?") == "Javob" and "leadership.coo" in system(engine)
    assert voice(gw, AZIZ).startswith("🎤 Siz uchun ovozli xabarlar hali yoqilmagan")          # he may ask only HR
    assert voice(gw, STRANGER).startswith("Salom! So'rovingiz") and len(calls) == 1            # a stranger: never heard,
    assert voice(gw, STRANGER) is None and len(calls) == 1                                      # told once a day it waits
    assert "🎤 Ovozli xabar: /ceo" in dm(gw, OWNER, "/help") and "🎤" not in dm(gw, AZIZ, "/help")


def test_voice_messages_that_cannot_be_heard_get_a_short_answer(tmp_path, monkeypatch):
    gw, engine = gateway(tmp_path)
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    engine.org["connectors"]["speech"]["mode"] = "real"                                          # its key is not in .env yet
    assert voice(gw, OWNER).startswith("🎤 Ovozli xabarlar hozircha ishlamayapti")
    engine.org["connectors"]["speech"]["mode"] = "mock"
    assert voice(gw, OWNER, seconds=301).startswith("🎤 Ovozli xabar juda uzun (chegara — 5 daqiqa)")
    assert not any(m in ("getFile", "sendMessage") for m, _ in gw.calls)          # both refused before downloading, no ⏳
    engine.connector_tools["speech"]["transcribe"] = lambda **kw: {"error": "ElevenLabs HTTP 401: invalid key"}
    assert voice(gw, OWNER).startswith("🎤 Ovozli xabarni qayta ishlab bo'lmadi")
    engine.connector_tools["speech"]["transcribe"] = lambda **kw: {"text": "  ", "cost_usd": 0.0001}
    assert voice(gw, OWNER).startswith("🎤 Ovozli xabardan so'zlarni ajratib bo'lmadi")
    url = "https://api.telegram.org/file/botSECRET-BOT-TOKEN/voice/file_7.oga"

    def broken(path):
        raise httpx.HTTPStatusError(f"Client error '404' for url '{url}'", request=httpx.Request("GET", url), response=httpx.Response(404))
    gw.fetch_file = broken
    assert voice(gw, OWNER).startswith("🎤 Ovozli xabarni qayta ishlab bo'lmadi")
    gw.call = lambda method, **p: (_ for _ in ()).throw(TelegramError("getFile", "Bad Request: file is too big", 400))
    assert voice(gw, OWNER).startswith("🎤 Ovozli xabarni qayta ishlab bo'lmadi")
    rows = json.dumps(engine.store.audit_rows(500), default=str)
    assert "SECRET-BOT-TOKEN" not in rows and "file is too big" in rows and "invalid key" in rows
    del engine.connector_tools["speech"]
    gw.call = lambda method, **p: {"file_path": "voice/file_7.oga"} if method == "getFile" else {"message_id": 1}
    gw.fetch_file = lambda path: b"OggS"
    assert voice(gw, OWNER).startswith("🎤 Ovozli xabarlar hozircha ishlamayapti")
    engine.budget = 0
    with pytest.raises(BudgetExceeded):                            # the poll loop answers with the budget message
        dm(gw, OWNER, "/ceo") and voice(gw, OWNER)


def test_in_a_group_voice_counts_only_when_it_answers_the_bot(tmp_path):
    gw, engine = gateway(tmp_path, voice={"agents": ["hr"]}, replies=("HR javobi",), hr_group=True)
    group = {"id": int(HR_GROUP), "type": "group"}
    assert voice(gw, STRANGER, chat=group) is None                                              # not for the bot
    out = voice(gw, STRANGER, chat=group, reply_to_message={"from": {"username": "demo_bot"}})
    assert out.endswith("HR javobi") and "hr.head" in system(engine)
    assert voice(gw, STRANGER, chat=group, caption="/coo") is None                              # the group reaches HR only


# ------------------------------------------------------------------ the speech connectors

def _connector(name, mode="real"):
    from agentco.runtime.connectors import load_python_tools
    return load_python_tools(name, "tools.py", mode, MARKET)["transcribe"]


def test_speech_connectors_send_what_each_service_expects(tmp_path, monkeypatch):
    audio = tmp_path / "v.ogg"
    audio.write_bytes(b"OggS")
    sent = []

    def post(url, headers=None, data=None, files=None, timeout=None):
        sent.append({"url": url, "headers": headers, "data": data, "file": files["file"][0]})
        body = {"text": " Salom ", "language_code": "uzb", "audio_duration_secs": 36.0} if "elevenlabs" in url else \
               {"text": "Salom", "language": "uzbek", "duration": 4.0}
        return httpx.Response(200, json=body)
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "el-key")
    monkeypatch.setenv("GROQ_API_KEY", "gq-key")
    out = _connector("elevenlabs")(path=str(audio), language="uz", terms=["QQS", "x" * 60, "Custom ERP"])
    assert out == {"text": "Salom", "language": "uzb", "seconds": 36.0, "cost_usd": round(36 / 3600 * 0.27, 6)}
    assert sent[0]["url"] == "https://api.elevenlabs.io/v1/speech-to-text" and sent[0]["headers"] == {"xi-api-key": "el-key"}
    assert sent[0]["data"]["model_id"] == "scribe_v2" and sent[0]["data"]["keyterms"] == ["QQS", "Custom ERP"]
    assert sent[0]["data"]["language_code"] == "uz" and sent[0]["file"] == "v.ogg"
    out = _connector("groq")(path=str(audio), terms=["QQS"])
    assert out["text"] == "Salom" and out["cost_usd"] == round(10 / 3600 * 0.111, 6)             # billed for 10 s at least
    assert sent[1]["headers"] == {"Authorization": "Bearer gq-key"} and sent[1]["data"]["prompt"] == "QQS"
    assert "language" not in sent[1]["data"] and sent[1]["data"]["model"] == "whisper-large-v3"
    monkeypatch.delenv("GROQ_API_KEY")
    assert _connector("groq")(path=str(audio)) == {"error": "GROQ_API_KEY is not set"}
    assert _connector("elevenlabs", "mock")(path=str(audio), language="ru")["text"].startswith("Как сегодня")
    assert "error" in _connector("elevenlabs", "mock")(path=str(tmp_path / "missing.ogg"))
    local = _connector("whisper-local")(path=str(audio))
    if importlib.util.find_spec("faster_whisper") is None:
        assert "faster-whisper is not installed" in local["error"]


# ------------------------------------------------------------------ voice answers (text to speech)

ANSWERING = {"agents": ["ceo"], "terms": ["QQS"], "answer": "voice"}


def test_voice_answers_are_spoken_through_gemini_unless_the_company_chose_another():
    from agentco.bundle import render_plan_md
    cat, cfg = base_cfg(voice=ANSWERING, speech=("openrouter", "real"))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok and (plan.connectors["tts"].connector, plan.connectors["tts"].mode) == ("openrouter-tts", "real")
    cfg["connectors"]["tts"] = {"use": "gemini-tts", "mode": "real"}
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok and plan.voice["answer"] == "voice" and plan.voice["answer_max_chars"] == 1200
    assert plan.connectors["tts"].env == ["GEMINI_API_KEY"] and plan.connectors["speech"].env == ["OPENROUTER_API_KEY"]
    assert "🔊 Voice answers: **Google Gemini (voice answers)** mode `real`" in render_plan_md(plan, cat)
    cfg["connectors"]["tts"]["mode"] = "off"
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok and "tts" not in plan.connectors and any("Text-to-speech is switched off" in w for w in plan.warnings)
    cat, cfg = base_cfg(voice={**ANSWERING, "answer": "text", "answer_max_chars": 50})
    plan = resolve(cat, CompanyConfig(**cfg))
    assert "tts" not in plan.connectors and any("answer_max_chars is 50" in e for e in plan.errors)


def test_what_a_voice_answer_says():
    from agentco.audio import speech_text
    answer = ("**Bugungi savdo:** 12 500 000 so'm 📈\n- Chilonzor: 7 200 000\n| Filial | Summa |\n|---|---|\n"
              "| Yunusobod | 5 300 000 |\nBatafsil: https://example.uz/r va [hisobot](https://x.uz/r).\n-5% kechagiga nisbatan.\n"
              "```sql\nselect 1\n```\n**Manbalar:**\n1. https://lex.uz/docs/1")
    assert speech_text(answer) == ("Bugungi savdo: 12 500 000 so'm. Chilonzor: 7 200 000. Filial, Summa. Yunusobod, 5 300 000. "
                                   "Batafsil: va hisobot. -5% kechagiga nisbatan.")
    long = "Birinchi gap. " + "Ikkinchi gap uzun. " * 30
    said = speech_text(long, limit=120, lang="ru")
    assert said.endswith("Ikkinchi gap uzun. Продолжение в тексте.") and len(said) < 160
    assert speech_text("🎤 📈") == "" and speech_text("") == ""


def _tool(name, tool, mode="real"):
    from agentco.runtime.connectors import load_python_tools
    return load_python_tools(name, "tools.py", mode, MARKET)[tool]


def test_openrouter_hears_with_gemini_and_asks_for_the_words_only(tmp_path, monkeypatch):
    import agentco.audio
    audio = tmp_path / "v.ogg"
    audio.write_bytes(b"OggS-voice")
    monkeypatch.setattr(agentco.audio, "ffmpeg", lambda: None)                  # no ffmpeg: the recording goes as it is
    sent, replies = [], []

    def post(url, headers=None, json=None, timeout=None):
        sent.append({"url": url, "headers": headers, "body": json})
        return replies.pop(0)
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    hear = _tool("openrouter", "transcribe")
    replies.append(httpx.Response(200, json={"choices": [{"message": {"content": '{"text": " Salom, QQS qancha? ", "language": "UZ"}'}}],
                                             "usage": {"prompt_tokens": 900, "completion_tokens": 20, "cost": 0.000712}}))
    assert hear(path=str(audio), language="uz", terms=["QQS", "Custom ERP"]) == \
        {"text": "Salom, QQS qancha?", "language": "uz", "seconds": None, "cost_usd": 0.000712}
    req = sent[0]
    assert req["url"] == "https://openrouter.ai/api/v1/chat/completions" and req["headers"]["Authorization"] == "Bearer or-key"
    body = req["body"]
    assert body["model"] == "google/gemini-3.8-flash" and body["temperature"] == 0
    assert body["reasoning"] == {"effort": "minimal", "exclude": True} and body["response_format"]["type"] == "json_schema"
    assert "word for word" in body["messages"][0]["content"] and "Do not translate" in body["messages"][0]["content"]
    ask, part = body["messages"][1]["content"]
    assert "QQS, Custom ERP" in ask["text"] and "uz" in ask["text"]
    assert part == {"type": "input_audio", "input_audio": {"data": "T2dnUy12b2ljZQ==", "format": "ogg"}}
    replies.append(httpx.Response(200, json={"choices": [{"message": {"content": "Salom"}}],          # plain text, no cost
                                             "usage": {"prompt_tokens": 1000000, "completion_tokens": 0}}))
    assert hear(path=str(audio)) == {"text": "Salom", "language": None, "seconds": None, "cost_usd": 0.75}
    replies.append(httpx.Response(402, text='{"error": {"message": "Insufficient credits"}}'))
    assert hear(path=str(audio))["error"].startswith("OpenRouter HTTP 402: ")
    replies.append(httpx.Response(200, json={"error": {"message": "No endpoints found"}}))
    assert hear(path=str(audio)) == {"error": "OpenRouter: No endpoints found"}
    odd = tmp_path / "v.amr"
    odd.write_bytes(b"#!AMR")
    assert "needs ffmpeg" in hear(path=str(odd))["error"] and len(sent) == 4                     # nothing sent for it
    monkeypatch.setattr(agentco.audio, "ffmpeg", lambda: "/usr/bin/ffmpeg")                       # with ffmpeg: MP3
    monkeypatch.setattr(agentco.audio, "to_mp3", lambda data: b"ID3-mp3")
    replies.append(httpx.Response(200, json={"choices": [{"message": {"content": '{"text": "Ha", "language": "uz"}'}}]}))
    assert hear(path=str(odd))["text"] == "Ha" and sent[-1]["body"]["messages"][1]["content"][1]["input_audio"]["format"] == "mp3"
    # Instagram's voice (M4A) under the seller desk's .ogg name: Gemini gets it as recorded, never our MP3 (2026-11-12:
    # Gemini refused most of those 32 kbps MP3s); another model still gets an MP3
    import base64
    m4a = tmp_path / "amo-voice.ogg"
    m4a.write_bytes(b"\x00\x00\x00\x1cftypM4A \x00\x00\x00\x00voice")
    replies.append(httpx.Response(200, json={"choices": [{"message": {"content": '{"text": "Bormi", "language": "uz"}'}}]}))
    assert hear(path=str(m4a))["text"] == "Bormi"
    assert sent[-1]["body"]["messages"][1]["content"][1]["input_audio"] == {
        "data": base64.b64encode(m4a.read_bytes()).decode(), "format": "m4a"}
    monkeypatch.setenv("OPENROUTER_STT_MODEL", "openai/gpt-4o-audio-preview")
    replies.append(httpx.Response(200, json={"choices": [{"message": {"content": '{"text": "Bormi", "language": "uz"}'}}]}))
    assert hear(path=str(m4a))["text"] == "Bormi" and sent[-1]["body"]["model"] == "openai/gpt-4o-audio-preview"
    assert sent[-1]["body"]["messages"][1]["content"][1]["input_audio"]["format"] == "mp3"
    monkeypatch.delenv("OPENROUTER_STT_MODEL")
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert hear(path=str(audio)) == {"error": "OPENROUTER_API_KEY is not set"}
    assert _tool("openrouter", "transcribe", "mock")(path=str(audio), language="en")["demo"] is True


def test_a_voice_openrouter_cannot_hear_is_heard_by_gemini_on_its_own_key(tmp_path, monkeypatch):
    """The owner, 2026-11-13: «gemini yoki openrouter bilan ishlasin, qaysi bir ishlasa o'sha bilan»."""
    import agentco.audio
    audio = tmp_path / "v.wav"
    audio.write_bytes(b"RIFF\x00\x00\x00\x00WAVEfmt voice")
    monkeypatch.setattr(agentco.audio, "ffmpeg", lambda: None)
    sent, replies = [], []

    def post(url, headers=None, json=None, timeout=None):
        sent.append(url)
        return replies.pop(0)
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    hear = _tool("openrouter", "transcribe")
    refused = '{"error": {"message": "Provider returned error"}}'
    replies.append(httpx.Response(400, text=refused))
    assert hear(path=str(audio))["error"].startswith("OpenRouter HTTP 400") and len(sent) == 1   # no Gemini key
    monkeypatch.setenv("GEMINI_API_KEY", "gm-key")
    replies += [httpx.Response(400, text=refused),
                httpx.Response(200, json={"choices": [{"message": {"content": '{"text": "Shampun bormi?", "language": "uz"}'}}],
                                          "usage": {"prompt_tokens": 1000, "completion_tokens": 10}})]
    heard = hear(path=str(audio), language="uz")
    assert (heard["text"], heard["via"]) == ("Shampun bormi?", "gemini") and heard["cost_usd"] > 0
    assert sent[-2:] == ["https://openrouter.ai/api/v1/chat/completions",
                         "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"]
    replies += [httpx.Response(402, text="no credits"), httpx.Response(500, text="busy")]          # neither: both said
    both = hear(path=str(audio))["error"]
    assert both.startswith("OpenRouter HTTP 402") and "| Gemini: Gemini HTTP 500" in both and "gm-key" not in both
    monkeypatch.delenv("OPENROUTER_API_KEY")                                     # OpenRouter's key gone: Gemini alone
    replies.append(httpx.Response(200, json={"choices": [{"message": {"content": '{"text": "Ha", "language": "uz"}'}}]}))
    assert hear(path=str(audio))["text"] == "Ha" and sent[-1].startswith("https://generativelanguage")


def test_gemini_hears_on_its_own_key_and_asks_for_the_words_only(tmp_path, monkeypatch):
    """gemini-speech: the voice message to Gemini's own API (GEMINI_API_KEY, its OpenAI-compatible chat endpoint),
    MP3 when ffmpeg is there, the words only, the cost counted; never the key in an error."""
    import subprocess
    import agentco.audio
    audio = tmp_path / "v.ogg"
    audio.write_bytes(b"OggS-voice")
    monkeypatch.setattr(agentco.audio, "ffmpeg", lambda: "/usr/bin/ffmpeg")
    made = []

    def ffmpeg_run(args, **kw):                                        # ffmpeg, faked: a 64 kbps MP3 of the file
        made.append(args)
        return subprocess.CompletedProcess(args, 0, stdout=b"ID3-mp3", stderr=b"")
    monkeypatch.setattr(subprocess, "run", ffmpeg_run)
    sent, replies = [], []

    def post(url, headers=None, json=None, timeout=None):
        sent.append({"url": url, "headers": headers, "body": json})
        return replies.pop(0)
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv("GEMINI_API_KEY", "gm-key")
    hear = _tool("gemini-speech", "transcribe")
    replies.append(httpx.Response(200, json={"choices": [{"message": {"content": '{"text": " Shampun bormi? ", "language": "UZ"}'}}],
                                             "usage": {"prompt_tokens": 1000000, "completion_tokens": 0, "total_tokens": 1000000}}))
    assert hear(path=str(audio), language="uz", terms=["Bahor"]) == \
        {"text": "Shampun bormi?", "language": "uz", "seconds": None, "cost_usd": 0.75}
    req = sent[0]
    assert req["url"] == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert req["headers"]["Authorization"] == "Bearer gm-key"
    body = req["body"]
    assert body["model"] == "gemini-3.8-flash" and body["temperature"] == 0 and "reasoning" not in body
    assert "word for word" in body["messages"][0]["content"]
    ask, part = body["messages"][1]["content"]
    assert "Bahor" in ask["text"] and part == {"type": "input_audio", "input_audio": {"data": "SUQzLW1wMw==", "format": "mp3"}}
    assert made[0][made[0].index("-b:a") + 1] == "64k" and made[0][made[0].index("-i") + 1] == str(audio)   # not 32 kbps
    replies.append(httpx.Response(400, text='{"error": {"message": "API key gm-key not valid"}}'))
    refused = hear(path=str(audio))["error"]
    assert refused.startswith("Gemini HTTP 400: ") and "gm-key" not in refused
    replies.append(httpx.Response(200, json={"choices": [{"message": {"content": "Salom"}}]}))     # plain text
    assert hear(path=str(audio))["text"] == "Salom"
    monkeypatch.setattr(agentco.audio, "ffmpeg", lambda: None)                  # no ffmpeg: Opus cannot go as it is
    assert "needs ffmpeg" in hear(path=str(audio))["error"] and len(sent) == 3
    monkeypatch.delenv("GEMINI_API_KEY")
    assert hear(path=str(audio)) == {"error": "GEMINI_API_KEY is not set"}
    assert _tool("gemini-speech", "transcribe", "mock")(path=str(audio), language="ru")["demo"] is True
    cat, cfg = base_cfg(voice=None, speech=("gemini-speech", "real"))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok and plan.connectors["speech"].connector == "gemini-speech"
    assert plan.connectors["speech"].env == ["GEMINI_API_KEY"]


def test_openrouter_says_the_answer_on_the_voice_messages_key(tmp_path, monkeypatch):
    import math
    import agentco.audio
    sent, replies = [], []

    def post(url, headers=None, json=None, timeout=None):
        sent.append({"url": url, "headers": headers, "body": json})
        return replies.pop(0)

    def to_voice(pcm, rate, base):
        Path(base + ".ogg").write_bytes(b"OggS-answer")
        return base + ".ogg", len(pcm) / (2.0 * rate)
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(agentco.audio, "pcm_to_voice", to_voice)
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    speak = _tool("openrouter-tts", "speak")
    said = "Bugun Chilonzorda 5 ta burger sotildi."
    replies.append(httpx.Response(200, content=b"\0\0" * 24000 * 2, headers={"content-type": "audio/pcm"}))  # 2 s
    out = speak(text=said, folder=str(tmp_path))
    assert out == {"file": str(tmp_path / "answer.ogg"), "seconds": 2.0,
                   "cost_usd": round((math.ceil(len(said) / 4) * 0.50 + 50 * 9.00) / 1e6, 6)}  # 25 audio tokens a second
    req = sent[0]
    assert req["url"] == "https://openrouter.ai/api/v1/audio/speech" and req["headers"]["Authorization"] == "Bearer or-key"
    assert req["body"] == {"model": "google/gemini-3.8-flash-tts", "input": said, "voice": "Kore", "response_format": "pcm"}
    replies.append(httpx.Response(200, content=b"\0\0" * 16000, headers={"content-type": "audio/pcm; rate=16000"}))
    assert speak(text="Salom", folder=str(tmp_path))["seconds"] == 1.0                        # the rate it names
    replies.append(httpx.Response(402, text='{"error": {"message": "Insufficient credits"}}'))
    assert speak(text="Salom", folder=str(tmp_path))["error"].startswith("OpenRouter HTTP 402: ")
    replies.append(httpx.Response(200, json={"error": {"message": "No endpoints found"}}))             # JSON, not audio
    assert speak(text="Salom", folder=str(tmp_path))["error"].startswith("OpenRouter sent no audio")
    assert speak(text="  ", folder=str(tmp_path)) == {"error": "nothing to say"} and len(sent) == 4   # nothing sent for it
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert speak(text="Salom", folder=str(tmp_path)) == {"error": "OPENROUTER_API_KEY is not set"}
    demo = _tool("openrouter-tts", "speak", "mock")(text="Salom", folder=str(tmp_path))
    assert demo["demo"] is True and demo["cost_usd"] == 0.0 and len(sent) == 4                       # mock: no request


def test_gemini_says_the_answer_and_keeps_nothing(tmp_path, monkeypatch):
    import base64
    from datetime import date
    import agentco.audio
    made = []

    def pcm_to_voice(pcm, rate, out_base):
        made.append((pcm, rate))
        Path(out_base + ".ogg").write_bytes(b"OggS-answer")
        return out_base + ".ogg", len(pcm) / (2.0 * rate)
    monkeypatch.setattr(agentco.audio, "pcm_to_voice", pcm_to_voice)
    sent, replies = [], []

    def post(url, headers=None, json=None, timeout=None):
        sent.append({"url": url, "headers": headers, "body": json})
        return replies.pop(0)
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    monkeypatch.delenv("GEMINI_TTS_VOICE", raising=False)
    speak = _tool("gemini-tts", "speak")
    pcm = b"\x01\x00" * 24000 * 4                                                                 # 4 seconds
    replies.append(httpx.Response(200, json={"status": "completed", "steps": [{"content": [
        {"type": "text", "text": "ignored"},
        {"type": "audio", "data": base64.b64encode(pcm).decode(), "mime_type": "audio/l16", "sample_rate": 24000}]}],
        "usage": {"total_input_tokens": 40, "total_output_tokens": 110,
                  "output_tokens_by_modality": [{"modality": "AUDIO", "tokens": 100}]}}))
    out = speak(text=" Bugun savdo yaxshi. ", folder=str(tmp_path))
    assert out == {"file": str(tmp_path / "answer.ogg"), "seconds": 4.0, "cost_usd": round((40 * 0.5 + 100 * 9.0) / 1e6, 6)}
    assert made == [(pcm, 24000)]
    req = sent[0]
    assert req["url"] == "https://generativelanguage.googleapis.com/v1beta/interactions"
    assert req["headers"]["x-goog-api-key"] == "g-key" and "g-key" not in req["url"]               # the key never in a URL
    body = req["body"]
    assert body["model"] == "gemini-3.8-flash-tts" and body["store"] is False
    said = body["input"][0]["content"][0]
    assert said["text"] == "Bugun savdo yaxshi." and said["annotations"][0]["type"] == "speech_metadata"
    assert body["response_format"] == {"type": "audio", "mime_type": "audio/l16", "sample_rate": 24000}
    assert body["generation_config"] == {"speech_config": [{"voice": "Kore"}]}
    prices = speak.__globals__["_prices"]
    assert prices(date(2026, 12, 31)) == (0.50, 9.00) and prices(date(2027, 1, 1)) == (1.00, 18.00)
    replies.append(httpx.Response(200, json={"status": "failed", "errors": [{"code": "x", "message": "voice not found"}]}))
    assert speak(text="Salom", folder=str(tmp_path), voice="Nobody") == {"error": "Gemini: voice not found"}
    assert sent[-1]["body"]["generation_config"]["speech_config"] == [{"voice": "Nobody"}]
    replies.append(httpx.Response(200, json={"status": "completed", "steps": [{"content": [{"type": "text", "text": "no"}]}]}))
    assert speak(text="Salom", folder=str(tmp_path))["error"].startswith("Gemini sent no audio")
    replies.append(httpx.Response(429, text="quota"))
    assert speak(text="Salom", folder=str(tmp_path)) == {"error": "Gemini HTTP 429: quota"}
    assert speak(text="  ", folder=str(tmp_path)) == {"error": "nothing to say"} and len(sent) == 4
    monkeypatch.delenv("GEMINI_API_KEY")
    assert speak(text="Salom", folder=str(tmp_path)) == {"error": "GEMINI_API_KEY is not set"}


@pytest.mark.skipif(not __import__("agentco.audio", fromlist=["ffmpeg"]).ffmpeg(), reason="no ffmpeg on this machine")
def test_the_voice_message_file_is_what_telegram_plays(tmp_path):
    from agentco.audio import to_mp3
    out = _tool("gemini-tts", "speak", "mock")(text="Salom", folder=str(tmp_path))
    data = Path(out["file"]).read_bytes()
    assert out["demo"] and data[:4] == b"OggS" and b"OpusHead" in data[:200] and 1.0 <= out["seconds"] <= 1.5
    assert to_mp3(data)[:3] in (b"ID3", b"\xff\xfb", b"\xff\xf3")
    assert to_mp3(data, loud=True)[:3] in (b"ID3", b"\xff\xfb", b"\xff\xf3")    # brought to one loudness for the page


def _answering(tmp_path, monkeypatch, replies=("CEO javobi: **12 500 000** so'm. Batafsil: https://x.uz/r",)):
    import agentco.runtime.telegram as tg
    gw, engine = gateway(tmp_path, voice=ANSWERING, replies=replies, tts=("gemini-tts", "mock"))
    spoken, uploads = [], []

    def speak(text, folder, language=None, voice=None):
        spoken.append({"text": text, "folder": folder, "language": language, "voice": voice})
        Path(folder, "answer.ogg").write_bytes(b"OggS-answer")
        return {"file": str(Path(folder, "answer.ogg")), "seconds": 3.4, "cost_usd": 0.0012}
    engine.connector_tools["tts"]["speak"] = speak

    def upload(token, method, fields, files):
        uploads.append({"method": method, "fields": fields, "name": files["voice"][0], "data": files["voice"][1],
                        "type": files["voice"][2], "after": len(gw.calls)})       # Telegram calls made before it
        return {"message_id": 9}
    monkeypatch.setattr(tg, "tg_upload", upload)
    return gw, engine, spoken, uploads


def _voice_msg(uid=OWNER, chat=None, typed=None):
    msg = {"message_id": 4, "chat": chat or {"id": uid, "type": "private"}, "from": {"id": uid, "first_name": "X"}}
    if typed:
        msg["text"] = typed
    else:
        msg["voice"] = {"file_id": "AwAC-7", "duration": 6, "mime_type": "audio/ogg"}
    return msg


def test_a_voice_message_is_answered_with_a_voice_message(tmp_path, monkeypatch):
    gw, engine, spoken, uploads = _answering(tmp_path, monkeypatch)
    gw._answer(_voice_msg())
    assert spoken[0]["text"] == "CEO javobi: 12 500 000 so'm. Batafsil." and spoken[0]["language"] == "uz"
    texts = [(i, p["text"]) for i, (m, p) in enumerate(gw.calls) if m == "sendMessage" and p.get("text") != "⏳"]
    assert len(texts) == 1 and texts[0][1].startswith("🎤 «Bugungi savdo") and "CEO javobi" in texts[0][1]
    up = uploads[0]
    assert up["method"] == "sendVoice" and up["data"] == b"OggS-answer" and up["type"] == "audio/ogg"
    assert up["fields"]["chat_id"] == str(OWNER) and up["fields"]["duration"] == 3 and "caption" not in up["fields"]
    assert texts[0][0] < up["after"]                                                            # the text first, then its voice
    assert not Path(spoken[0]["folder"]).exists()                                               # the voice message is never kept
    usage = engine.store.query("SELECT agent, model, cost_usd FROM usage WHERE model LIKE 'tts:%%'")
    assert usage == [{"agent": "leadership.ceo", "model": "tts:gemini-tts", "cost_usd": 0.0012}]
    said = [json.loads(r["detail"]) for r in engine.store.audit_rows() if r["kind"] == "voice_answer"]
    assert said[0]["seconds"] == 3.4 and said[0]["chars"] == len(spoken[0]["text"]) and "text" not in said[0]
    gw._answer(_voice_msg(typed="Oylik natijalar?"))                                             # typed: answered in text
    assert len(spoken) == 1 and len(uploads) == 1


def test_a_long_answer_is_spoken_then_written_and_the_text_always_arrives(tmp_path, monkeypatch):
    import agentco.runtime.telegram as tg
    long = "Hisobot. " + "Har bir filial bo'yicha batafsil raqamlar. " * 40
    gw, engine, spoken, uploads = _answering(tmp_path, monkeypatch, replies=(long,))
    gw._answer(_voice_msg())
    assert "caption" not in uploads[0]["fields"] and spoken[0]["text"].endswith("Davomi matnda.")
    texts = [p["text"] for m, p in gw.calls if m == "sendMessage" and p.get("text") != "⏳"]
    assert texts and texts[0].startswith("🎤 «") and "Hisobot." in texts[0]                    # the whole text, before the voice

    def refused(token, method, fields, files):
        raise tg.TelegramError("sendVoice", "Bad Request: VOICE_MESSAGES_FORBIDDEN", 400)
    monkeypatch.setattr(tg, "tg_upload", refused)                                                # a person's privacy setting
    gw.calls.clear()
    gw._answer(_voice_msg())
    assert [p["text"] for m, p in gw.calls if m == "sendMessage" and p.get("text") != "⏳"][0].startswith("🎤 «")
    kinds = [r["kind"] for r in engine.store.audit_rows()]
    assert kinds.count("voice_answer_unsent") == 1                                               # not tried again without caption


def test_without_its_voice_the_answer_still_goes_as_text(tmp_path, monkeypatch):
    gw, engine, spoken, uploads = _answering(tmp_path, monkeypatch)
    engine.connector_tools["tts"]["speak"] = lambda **kw: {"error": "Gemini HTTP 429: quota"}
    gw._answer(_voice_msg())
    assert not uploads and [p for m, p in gw.calls if m == "sendMessage" and "CEO javobi" in p.get("text", "")]
    failed = [json.loads(r["detail"]) for r in engine.store.audit_rows() if r["kind"] == "voice_answer_failed"]
    assert failed[0]["error"] == "Gemini HTTP 429: quota" and failed[0]["connector"] == "gemini-tts"
    leftovers = [p for p in Path(tempfile_dir()).glob("agentco-answer-*")]
    assert not leftovers
    engine.connector_tools["tts"]["speak"] = lambda text, folder, **kw: {"file": "/etc/passwd", "seconds": 1}
    gw._answer(_voice_msg())                                                                     # a file outside its folder
    assert not uploads and "no voice message file" in json.dumps(engine.store.audit_rows(5), default=str)
    engine.org["connectors"]["tts"]["mode"] = "real"                                             # its key is not in .env yet
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    gw._answer(_voice_msg())
    skipped = [json.loads(r["detail"]) for r in engine.store.audit_rows() if r["kind"] == "voice_answer_skipped"]
    assert skipped[-1]["missing"] == ["GEMINI_API_KEY"] and not uploads
    engine.org["voice"]["answer"] = "text"                                                       # switched back to text answers
    engine.org["connectors"]["tts"]["mode"] = "mock"
    gw._answer(_voice_msg())
    assert not uploads


def tempfile_dir():
    import tempfile
    return tempfile.gettempdir()


def test_the_full_check_says_whether_voice_answers_can_work(tmp_path, monkeypatch):
    import agentco.audio
    from agentco import service
    from agentco.checks import Check
    from test_setup import _installed
    folder = _installed(tmp_path)
    data = yaml.safe_load((folder / "company.yaml").read_text())
    data["voice"] = ANSWERING
    data["connectors"]["speech"] = {"use": "openrouter", "mode": "real"}
    data["connectors"]["tts"] = {"use": "gemini-tts", "mode": "mock"}
    (folder / "company.yaml").write_text(yaml.safe_dump(data))
    ok = {"check_claude": lambda key, models: Check(True, "claude.ok"), "check_telegram": lambda token: Check(True, "tg.ok")}
    monkeypatch.setattr(agentco.audio, "ffmpeg", lambda: None)
    found = {(code, params.get("env")): good for code, good, _, params in service.doctor(folder, **ok)}
    assert found[("dr.voice_answer_demo", None)] is False and found[("dr.ffmpeg_missing", None)] is False
    assert found[("dr.conn_env", "OPENROUTER_API_KEY")] is False                    # its key is not in .env yet
    data["connectors"]["tts"]["mode"] = "real"
    (folder / "company.yaml").write_text(yaml.safe_dump(data))
    monkeypatch.setattr(agentco.audio, "ffmpeg", lambda: "/usr/bin/ffmpeg")
    found = {(code, params.get("env")): good for code, good, _, params in service.doctor(folder, **ok)}
    assert found[("dr.voice_answer_ok", None)] is True and ("dr.ffmpeg_missing", None) not in found
    assert found[("dr.conn_env", "GEMINI_API_KEY")] is False


def test_the_connections_check_tries_voice_connectors_with_real_samples(tmp_path):
    import subprocess
    import sys
    env = {**os.environ, "AGENTCO_FFMPEG": str(tmp_path / "no-ffmpeg"), "PATH": "/usr/bin:/bin"}

    def check(cid):
        out = subprocess.run([sys.executable, "-m", "agentco", "check", cid, "--json"], cwd=ROOT, env=env,
                             capture_output=True, text=True, timeout=120)
        return json.loads(out.stdout)
    heard = check("openrouter")                                  # a second of quiet goes in: the tool really runs
    assert heard["ok"] and heard["tools"][0]["tool"] == "transcribe" and heard["tools"][0]["demo"]
    said = check("gemini-tts")                                   # a word to say: without ffmpeg it says what is missing
    assert not said["ok"] and "ffmpeg is not installed" in said["tools"][0]["error"]


def test_a_voice_download_survives_a_broken_connection(monkeypatch):
    """A connection that drops on the way (RemoteProtocolError, a timeout) is tried again for what changes nothing at
    Telegram — the voice file's address and the file itself — never for a message, which could arrive twice."""
    from agentco.runtime import telegram
    monkeypatch.setattr(telegram.time, "sleep", lambda s: None)
    posts, gets = [], []

    class Ok:
        status_code = 200
        content = b"OggS-voice"

        @staticmethod
        def json():
            return {"ok": True, "result": {"file_path": "voice/file_9.oga"}}

        @staticmethod
        def raise_for_status():
            return None

    def post(url, json, timeout):
        posts.append(url.rsplit("/", 1)[-1])
        if len(posts) <= 2:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return Ok()
    monkeypatch.setattr(telegram.httpx, "post", post)
    assert telegram.tg_call("123:abc", "getFile", file_id="f") == {"file_path": "voice/file_9.oga"}
    assert posts == ["getFile"] * 3

    def get(url, timeout):
        gets.append(url)
        if len(gets) == 1:
            raise httpx.ReadTimeout("timed out")
        return Ok()
    monkeypatch.setattr(telegram.httpx, "get", get)
    gw = TelegramGateway.__new__(TelegramGateway)
    gw.token = "123:abc"
    assert gw.fetch_file("voice/file_9.oga") == b"OggS-voice" and len(gets) == 2

    posts.clear()
    monkeypatch.setattr(telegram.httpx, "post", lambda url, json, timeout: posts.append(url) or (_ for _ in ()).throw(
        httpx.ReadTimeout("timed out")))
    with pytest.raises(httpx.ReadTimeout):
        telegram.tg_call("123:abc", "sendMessage", chat_id=1, text="salom")
    assert len(posts) == 1                                          # a message is never sent twice
