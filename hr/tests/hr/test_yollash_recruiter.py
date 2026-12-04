"""The candidate bot writes like a recruiter, not a form (the owner's complaint, 2026-11-18: «я же говорил что он должен
писать как человек»). The chat he showed: /start mid-interview dumped the bare question; every reply after it ("salom",
"menga ruscha yoz", "nma? chunmadim", "ozbecha yoz", "savolizi chunmadim") was a boilerplate line, the same "text or
voice, no rush" hint, and the SAME question pasted again, a rephrase followed by the original. Here that chat is played
again with a scripted talking model, in Uzbek and in Russian: a greeting on first contact, the hint once, the question
never pasted twice in a row, a rephrase never followed by the original. Every name here is invented."""

from __future__ import annotations

import json
from typing import Any, List

import pytest

from hrapp.apps.hr.recruitment.yollash import dialog, interview, materials
from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot
from hrapp.apps.hr.recruitment.yollash_models import BotChat, InterviewAnswer, InterviewSession
from hrapp.runtime.llm import ScriptedLLM

from test_yollash import UID, FakeTransport, _company_clock, job, say, started  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _old_steps(monkeypatch):
    """These tests pin the step-by-step conversation (consent form, then vacancy, name, phone) with a talking model;
    since 2026-11-19 the model leads everything before the interview (led.py, tests/hr/test_yollash_led.py). They keep
    covering the steps, which still run without a talking model."""
    from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot
    monkeypatch.setattr(CandidateBot, "LED", False)

Q = interview.FALLBACK[0]                       # the first question, Uzbek and Russian


def talk(intent: str, reply: str = "", **extra: Any) -> str:
    return json.dumps({"intent": intent, "reply": reply, **extra}, ensure_ascii=False)


def talker(*replies: str) -> interview.Model:
    return interview.Model(ScriptedLLM(list(replies)), "claude-sonnet-5-5")


def bot_texts(t: FakeTransport) -> List[str]:
    return [m["text"] for m in t.sent]


def has_question(text: str) -> bool:
    return dialog._norm(Q.uz) in dialog._norm(text) or dialog._norm(Q.ru) in dialog._norm(text)


def no_question_twice_in_a_row(texts: List[str]) -> bool:
    return not any(has_question(a) and has_question(b) for a, b in zip(texts, texts[1:]))


def hints(texts: List[str]) -> int:
    return sum(1 for x in texts if dialog.HINT.search(x))


@pytest.fixture
def fixed_questions(started):
    materials.use(lambda agent, job_title: [])                            # interview.FALLBACK: Uzbek and Russian
    yield


def apply_uz(bot: CandidateBot, lang: str = "uz") -> None:
    """/start → yes → yes → name → phone, every step its own bare answer (no model call)."""
    yes = "ha" if lang == "uz" else "да"
    for text in ("/start", yes, yes, "Aziza Karimova" if lang == "uz" else "Азиза Каримова"):
        say(bot, text, lang=lang)
    say(bot, contact={"user_id": UID, "phone_number": "998901234567"}, lang=lang)


def test_the_owners_chat_in_uzbek_with_the_models_old_habits(job, fixed_questions):
    """The model writes exactly what it wrote in his chat (the hint every time, no question of its own): the code
    takes the hint out after the first time and never pastes the question again right after it was shown."""
    model = talker(
        talk("other", "Salom! Savolga matn yoki ovozli xabar orqali qisqacha javob bersangiz boʻladi, shoshilmang."),
        talk("language", "Ок, давайте на русском.", language="ru"),
        talk("repeat", "Имеется в виду: чем вы занимались раньше и что умеете в этой работе."),
        talk("language", "Albatta, oʻzbek tilida davom etamiz. Savolga matn yoki ovozli xabar orqali javob bersangiz "
                         "boʻladi, shoshilmang.", language="uz"),
        talk("repeat", "Oddiyroq aytsam: oldin qayerda ishlagansiz va nimalarni qila olasiz? Masalan, doʻkonda "
                       "sotuvchi boʻlganmisiz?"))
    t = FakeTransport()
    bot = CandidateBot(t, company="Namuna Savdo", talk=model)
    apply_uz(bot)
    first = bot_texts(t)[0]
    assert first.startswith("Salom. Bu Namuna Savdo HR.")   # greeted, said who writes
    say(bot, "/start")                                                      # the question just above: not pasted
    assert t.last.endswith("Savol tepada, javobingizni kutyapman.") and not has_question(t.last)
    chat = BotChat.objects.get()
    BotChat.objects.filter(id=chat.id).update(data={})                      # the next day: the dialog gone (retention)
    start = len(t.sent)
    say(bot, "/start")                                                      # the owner's first line
    resumed = t.last
    assert resumed.startswith("Salom, Namuna Savdo HR, davom etamiz.")
    assert resumed.endswith(Q.uz) and "daqiqa" not in resumed
    for text in ("salom", "menga ruscha yoz", "nma? chunmadim yaxshi savolga", "ozbecha yoz", "savolizi chunmadim"):
        say(bot, text)
    chat = bot_texts(t)[start:]
    assert len(chat) == 6
    salom, ru, explained, uz, simpler = chat[1:]
    assert salom.startswith("Salom!") and not has_question(salom) and "?" in salom      # back to it, not pasted
    assert ru.startswith("Ок, давайте на русском.") and ru.endswith(Q.ru)         # once, in the new language
    assert explained.startswith("Имеется в виду") and not has_question(explained)        # no original after it
    assert uz == f"Oʻzbek tilida davom etamiz. {Q.uz}"                                  # the hint and «Albatta» out
    assert simpler.startswith("Oddiyroq aytsam") and not has_question(simpler)
    everything = bot_texts(t)
    assert no_question_twice_in_a_row(everything)
    assert hints(everything[:start]) == 1 and hints(chat) == 1              # once per conversation (the 2nd: a new day)
    assert InterviewAnswer.objects.count() == 0 and InterviewSession.objects.get().position == 0


def test_the_same_chat_in_russian_reads_like_a_person(job, fixed_questions):
    model = talker(
        talk("other", "Здравствуйте! Хорошо, что вы на связи. Расскажете коротко, чем занимались и какой у вас опыт?"),
        talk("repeat", "Проще говоря: где вы работали раньше и что у вас хорошо получается? Например, продавали "
                       "технику в магазине?"),
        talk("language", "Mayli, oʻzbekchada gaplashamiz. Oldin qayerda ishlagansiz, qanday tajribangiz bor?",
             language="uz"),
        talk("answer", "Rahmat, tushunarli."))
    grader = interview.Model(ScriptedLLM([json.dumps({"points": 3, "why": "ok"})]), "m")
    t = FakeTransport()
    bot = CandidateBot(t, company="Namuna Savdo", model=grader, talk=model)
    apply_uz(bot, "ru")
    assert bot_texts(t)[0].startswith("Привет. Это HR Namuna Savdo.")
    assert "про ваш опыт" in t.sent[-2]["text"] and t.last == Q.ru                # what happens, then the question
    start = len(t.sent)
    for text in ("привет", "не понял вопрос", "давайте на узбекском", "Ikki yil doʻkonda sotuvchi boʻlganman"):
        say(bot, text, lang="ru")
    hello, simpler, uz, ack = bot_texts(t)[start:start + 4]
    assert hello.startswith("Здравствуйте! Хорошо") and not has_question(hello)
    assert simpler.startswith("Проще говоря") and not has_question(simpler)             # "не понял": in its words
    assert uz.startswith("Mayli, oʻzbekchada") and not has_question(uz)                 # asked in its own words
    assert ack.startswith("Rahmat.") and "tushunarli" not in ack.lower()                # «tushunarli» cut (04.12)
    assert InterviewAnswer.objects.count() == 1                                         # the code moved it on
    everything = bot_texts(t)
    assert no_question_twice_in_a_row(everything) and hints(everything) == 1
    assert len(set(everything[start:])) == len(everything[start:])         # no message said twice


def test_reask_rules():
    q = "Qachondan ishga chiqa olasiz?"
    lines = ["Rahmat!", q]
    assert dialog.reask("Yaxshi savol. Qachon boshlay olasiz?", q, lines) == "Yaxshi savol. Qachon boshlay olasiz?"
    assert dialog.reask("Tushunarli.", q, lines).startswith("Tushunarli.") and q not in dialog.reask("Tushunarli.", q,
                                                                                                    lines)
    assert dialog.reask("Tushunarli.", q, ["Rahmat!"]) == f"Tushunarli. {q}"          # never shown: shown once
    assert dialog.reask("", q, lines) == q                                           # the model away: as before
    assert dialog.reask("Хорошо, по-русски.", "Когда сможете выйти?", ["Когда сможете выйти? x", "y"], lang="ru",
                        switched=True) == "Хорошо, по-русски. Когда сможете выйти?"
    assert dialog.without_hint("Salom! Ovozli xabar ham boʻladi, shoshilmang. Qanday?") == "Salom! Qanday?"


def test_a_name_typed_in_lower_case_reaches_hr_capitalised(job, fixed_questions):
    """«тимур расулов» (the owner's e2e, 2026-11-18) is Тимур Расулов on HR's card; a name typed with its own capitals
    is kept as typed."""
    from hrapp.apps.hr.recruitment.models import Candidate
    t = FakeTransport()
    bot = CandidateBot(t, company="Namuna Savdo")
    for text in ("/start", "да", "да", "тимур расулов"):
        say(bot, text, lang="ru")
    say(bot, contact={"user_id": UID, "phone_number": "998900000002"}, lang="ru")
    cand = Candidate.objects.get()
    assert (cand.first_name, cand.last_name) == ("Тимур", "Расулов")
    BotChat.objects.all().delete()
    Candidate.objects.all().delete()
    for text in ("/start", "ha", "ha", "Ali McDonald"):
        say(bot, text)
    say(bot, contact={"user_id": UID, "phone_number": "998900000003"})
    assert Candidate.objects.get().last_name == "McDonald"
