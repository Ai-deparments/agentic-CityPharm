"""Voice messages everywhere (the owner's words, 2026-11-19: «NotebookLM тоже добавь, чтобы он мог читать голосовые,
которые ему присылают люди, когда он проводит опрос, и вообще любое голосовое»): a voice message to the company account
(the outbound recruiter's interview) is heard through the company's speech connector and answered like typed words
(via VOICE), the audio in a private temp file deleted at once; the `notebooklm` speech connector hears with the
notebooklm command (mocked here: it goes to the network) and deletes the source, and falls back to OpenRouter when
NotebookLM fails or is slow. Every name is invented."""

from __future__ import annotations

import json
import os
import subprocess
from datetime import timedelta
from pathlib import Path
from typing import Any, List

import pytest

from hrapp.apps.hr.recruitment.yollash import interview, outreach, recruiter
from hrapp.apps.hr.recruitment.yollash_models import BotChat, InterviewAnswer, OutreachMessage
from hrapp.runtime.connectors import load_python_tools
from hrapp.runtime.llm import ScriptedLLM

from test_recruitment import _fresh_throttle  # noqa: F401 (an autouse fixture)
from test_yollash import _company_clock, at, grade, job, reserve, started, tg_on  # noqa: F401
from test_yollash_outbound_interview import PERSON, talk

ROOT = Path(__file__).resolve().parents[2]

@pytest.fixture(autouse=True)
def _old_steps(monkeypatch):
    """These tests pin the step-by-step conversation (consent form, then vacancy, name, phone) with a talking model;
    since 2026-11-19 the model leads everything before the interview (led.py, tests/hr/test_yollash_led.py). They keep
    covering the steps, which still run without a talking model."""
    from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot
    monkeypatch.setattr(CandidateBot, "LED", False)



# ------------------------------------------------------------------ the company account hears voice messages
class Ears:
    def __init__(self, *texts: str) -> None:
        self.texts, self.paths = list(texts), []

    def __call__(self, path: str, seconds: float) -> str:
        assert Path(path).read_bytes() == b"OggS-audio" and oct(os.stat(path).st_mode)[-3:] == "600"
        self.paths.append(path)
        return self.texts.pop(0)


def voice_to(acc, rec, uid, t, mid=900):
    acc.inbox.append({"user_id": uid, "username": "", "text": "", "date": t,
                      "voice": {"message_id": mid, "duration": 6.0, "file_size": 9000}})
    outreach.replies_tick(acc, t - timedelta(minutes=10), rec)


@pytest.mark.django_db
def test_a_voice_message_to_the_account_is_heard_and_answered_and_the_audio_is_gone(reserve, job):
    acc, _, _ = reserve
    acc.inbox = []
    acc.download = lambda user, message: b"OggS-audio" if (user, message) == (7700, 900) else b""
    ears = Ears("salom ish bormi")
    rec = recruiter.make(acc, talk=interview.Model(ScriptedLLM([]), "m"), company="Namuna Savdo", hear=ears)
    voice_to(acc, rec, 7700, at(11))
    said = [x for peer, x in acc.sent if peer == 7700]
    assert len(said) == 1 and "Namuna Savdo HR" in said[0]             # the consent, as for typed «salom»
    assert ears.paths and not any(os.path.exists(p) for p in ears.paths)  # the audio file deleted at once
    outreach.replies_tick(acc, at(11, 1) - timedelta(minutes=10), rec)  # the same message on the next beat: once
    assert len([x for peer, x in acc.sent if peer == 7700]) == 1


@pytest.mark.django_db
def test_a_voice_answer_in_the_account_interview_is_kept_as_a_voice_answer(reserve, job):
    acc, _, _ = reserve
    outreach.approve([OutreachMessage.objects.get().id], None)
    assert outreach.send_due(acc, at(10)) == "sent"
    acc.download = lambda user, message: b"OggS-audio"
    talker = interview.Model(ScriptedLLM([talk("question", "Это вакансия продавца-консультанта. Продолжим?")]), "m")
    ears = Ears("Три года работал продавцом в магазине техники")
    rec = recruiter.make(acc, model=interview.Model(ScriptedLLM([grade(3)] * 3), "m"), talk=talker,
                         company="Namuna Savdo", hear=ears)
    t = at(11)
    acc.inbox = []
    for line in ("Здравствуйте, а что за работа?", "да", "да", "Жасур Каримов", "901112233"):
        t += timedelta(minutes=1)
        acc.inbox.append({"user_id": PERSON, "username": "jasur_sotuv", "text": line, "date": t})
        outreach.replies_tick(acc, t - timedelta(minutes=10), rec)
    assert InterviewAnswer.objects.count() == 0
    voice_to(acc, rec, PERSON, t + timedelta(minutes=1), mid=901)
    a = InterviewAnswer.objects.get()
    assert a.via == "VOICE" and a.answer == "Три года работал продавцом в магазине техники"
    talk_kept = json.dumps(BotChat.objects.get(telegram_user_id=PERSON).data, ensure_ascii=False)
    assert "[voice] Три года" in talk_kept


@pytest.mark.django_db
def test_a_voice_message_nobody_can_hear_gets_please_type(reserve, job):
    acc, _, _ = reserve
    acc.inbox = []
    acc.download = lambda user, message: b"OggS-audio"
    rec = recruiter.make(acc, talk=interview.Model(ScriptedLLM([]), "m"), hear=lambda path, s: "")
    voice_to(acc, rec, 7700, at(11))
    assert [x for peer, x in acc.sent if peer == 7700] == ["Golosni hozir ocholmayapman, yozib yuboring"]


# ------------------------------------------------------------------ the notebooklm speech connector
@pytest.fixture
def audio(tmp_path):
    p = tmp_path / "voice.mp3"
    p.write_bytes(b"ID3-audio")
    return str(p)


class CLI:
    """The notebooklm command, faked: what each step answers, and every call kept."""

    def __init__(self, fail_at: str = "", slow: bool = False) -> None:
        self.calls: List[List[str]] = []
        self.fail_at, self.slow = fail_at, slow

    def __call__(self, args, **kw: Any):
        argv = args[1:]
        self.calls.append(argv)
        step = argv[0] if argv[0] in ("list", "create") else " ".join(argv[:2])
        if self.slow and step == "source wait":
            raise subprocess.TimeoutExpired(args, kw.get("timeout") or 0)
        if self.fail_at and step == self.fail_at:
            return subprocess.CompletedProcess(args, 1, "", "error")
        out = {"list": {"notebooks": [{"id": "nb-1", "title": "hrapp speech"}], "count": 1},
               "source add": {"source": {"id": "src-9"}},
               "source wait": {"status": "ready"},
               "source fulltext": {"content": "Salom,  men   sotuvchi boʻlib ishlaganman."},
               "source delete": {"deleted": True}}.get(step, {})
        return subprocess.CompletedProcess(args, 0, json.dumps(out), "")


def connector(monkeypatch, cli):
    monkeypatch.setenv("NOTEBOOKLM_BIN", "/usr/bin/true")
    monkeypatch.delenv("NOTEBOOKLM_STT_NOTEBOOK", raising=False)
    tools = load_python_tools("notebooklm", "tools.py", "real", marketplace=ROOT / "marketplace")
    module = tools["transcribe"].__globals__
    monkeypatch.setattr(module["subprocess"], "run", cli)
    return tools["transcribe"], module


def test_notebooklm_hears_the_voice_and_deletes_the_source(monkeypatch, audio):
    cli = CLI()
    transcribe, _ = connector(monkeypatch, cli)
    out = transcribe(path=audio, language="uz", terms=[])
    assert out["text"] == "Salom, men sotuvchi boʻlib ishlaganman." and "fallback" not in out
    steps = [" ".join(c[:2]) for c in cli.calls]
    assert steps[:1] == ["list --json"] and "source add" in steps and steps[-1] == "source delete"
    assert ["source", "delete", "src-9", "--notebook", "nb-1", "--json"] == cli.calls[-1]
    assert os.path.exists(audio)                                       # the caller's file: the front deletes it


@pytest.mark.parametrize("cli", [CLI(fail_at="source fulltext"), CLI(slow=True)], ids=["fails", "too slow"])
def test_notebooklm_falls_back_to_openrouter_and_still_deletes_the_source(monkeypatch, audio, cli):
    transcribe, module = connector(monkeypatch, cli)
    heard = []

    def openrouter(**kw):
        heard.append(kw)
        return {"text": "Salom, men sotuvchiman", "language": "uz", "seconds": None, "cost_usd": 0.001}
    import hrapp.runtime.connectors as conn
    monkeypatch.setattr(conn, "load_python_tools", lambda cid, *a, **k: {"transcribe": openrouter}
                        if cid == "openrouter" else pytest.fail(cid))
    out = transcribe(path=audio, language="uz", terms=["Namuna"])
    assert out["text"] == "Salom, men sotuvchiman" and out["fallback"] == "openrouter"
    assert heard[0]["path"] == audio and heard[0]["terms"] == ["Namuna"]
    assert cli.calls[-1][:3] == ["source", "delete", "src-9"]          # never left in NotebookLM


def test_notebooklm_without_fallback_says_what_failed_never_the_words(monkeypatch, audio):
    monkeypatch.setenv("NOTEBOOKLM_FALLBACK", "off")
    transcribe, _ = connector(monkeypatch, CLI(fail_at="source add"))
    out = transcribe(path=audio)
    assert out["error"].startswith("NotebookLM:") and "source add" in out["error"]


def test_notebooklm_demo_mode():
    tools = load_python_tools("notebooklm", "tools.py", "mock", marketplace=ROOT / "marketplace")
    assert tools["transcribe"](path=__file__)["demo"] is True


# ------------------------------------------------------------------ the owner's live chat, 2026-11-19
@pytest.mark.django_db
def test_a_voice_message_in_a_russian_conversation_is_answered_in_russian(reserve, job):
    """She wrote in Russian, said «Да конечно», then a voice message nobody could hear got «Ovozli xabarni…» in
    Uzbek: the conversation's language holds for the service phrases too."""
    acc, _, _ = reserve
    acc.inbox = []
    acc.download = lambda user, message: b"OggS-audio"
    rec = recruiter.make(acc, talk=interview.Model(ScriptedLLM([]), "m"), company="Namuna Savdo", hear=lambda p, s: "")
    acc.inbox.append({"user_id": 7702, "username": "", "text": "Здравствуйте, по вакансии", "date": at(11)})
    outreach.replies_tick(acc, at(11) - timedelta(minutes=10), rec)
    assert [x for peer, x in acc.sent if peer == 7702][-1].endswith("Начнём?")
    voice_to(acc, rec, 7702, at(11, 2))
    assert [x for peer, x in acc.sent if peer == 7702][-1] == "Голосовое сейчас не открывается, напишите текстом"


@pytest.mark.django_db
def test_a_first_voice_asking_about_the_vacancy_is_answered_then_the_consent_once(reserve, job):
    """Her first message was a voice «Привет. Здравствуйте. Как вы? Хотела узнать насчёт вакансии»: answered on
    the point first, then who writes and the consent in one short paragraph — no second greeting."""
    acc, _, _ = reserve
    acc.inbox = []
    acc.download = lambda user, message: b"OggS-audio"
    llm = ScriptedLLM([talk("question", "Привет, норм) У нас нужен продавец-консультант в магазин")])
    rec = recruiter.make(acc, talk=interview.Model(llm, "m"), company="Namuna Savdo",
                         hear=Ears("Привет. Здравствуйте. Как вы? Хотела узнать насчёт вакансии"))
    voice_to(acc, rec, 7703, at(11))
    said = [x for peer, x in acc.sent if peer == 7703]
    assert len(said) == 1
    assert said[0].startswith("Привет, норм) У нас нужен продавец-консультант")
    assert "Это HR Namuna Savdo." in said[0] and said[0].endswith("Начнём?")
    assert said[0].count("Привет") == 1 and "Bu " not in said[0]
