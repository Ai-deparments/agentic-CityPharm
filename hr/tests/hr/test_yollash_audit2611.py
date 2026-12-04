"""The recruiter's audit of 26.11 on a stand (a fake transport, the live model), in Uzbek and in Russian:

1. after the vacancy the bot sent only «faqat HR koʻradi» / «видит только HR» and never asked the name: the step's own
   question is always in the reply — the code adds it when the model's reply does not ask it;
2. it asked again: «да» got the whole list of vacancies once more, a message on something else got the same question a
   second time, and seven replies did not end the interview; what is told before its step (the name, the number, the
   experience — all in the first message) is kept and never asked;
3. the greeting had no full stop: «…Nur Savdo Сейчас ищем:».

The tone stays as the owner set it (18.11): short, human, the one «send my number» button. Every name is invented."""

from __future__ import annotations

import json
from typing import Any, Dict, List

import pytest

from hrapp.apps.hr.recruitment.models import Candidate, Job, JobStatus
from hrapp.apps.hr.recruitment.yollash import dialog, interview, led
from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot
from hrapp.apps.hr.recruitment.yollash.texts import say as text_of
from hrapp.apps.hr.recruitment.yollash_models import BotChat, InterviewAnswer, InterviewSession
from hrapp.runtime.llm import LLMReply

from test_yollash import UID, FakeTransport, say, started  # noqa: F401

pytestmark = pytest.mark.django_db

PHONE = {"user_id": UID, "phone_number": "998901112233"}


def j(**fields: Any) -> str:
    return json.dumps(fields, ensure_ascii=False)


class Fake:
    """The live model's habits, scripted per prompt: the pre-interview turns (led.SYSTEM) and the interview's
    (dialog.SYSTEM) each take the next reply of their own list; a «was NOT sent» retry gets the same one again."""

    def __init__(self, led_: List[str], talk: List[str] = ()) -> None:
        self.queues = {"led": list(led_), "talk": list(talk)}
        self.last: Dict[str, str] = {}
        self.calls: List[str] = []

    def complete(self, model, tier, system, messages, tools, web: bool = False) -> LLMReply:
        kind = "led" if system[0]["text"] == led.SYSTEM else "talk" if system[0]["text"] == dialog.SYSTEM else "other"
        user = messages[0]["content"]
        self.calls.append(kind)
        if kind == "other":
            text = ""                                    # the grader, the questions' draft: none (the script's own)
        elif "was NOT sent:" in user and kind in self.last:
            text = self.last[kind]
        else:
            text = self.queues[kind].pop(0) if self.queues[kind] else "(no more scripted replies)"
            self.last[kind] = text
        return LLMReply([{"type": "text", "text": text}], "end_turn", {}, model)


GREET = j(intent="other", reply="salom")


@pytest.fixture
def jobs() -> List[Job]:
    three_d = Job.objects.create(title="3D dizayner", description="<p>Blender, render</p>", status=JobStatus.ACTIVE)
    ui = Job.objects.create(title="UI/UX dizayner", description="<p>Figma, mobil ilovalar</p>", status=JobStatus.ACTIVE)
    return [ui, three_d]                                 # as offered: the newest first


def bot_with(fake: Fake) -> tuple:
    t = FakeTransport()
    return CandidateBot(t, talk=interview.Model(fake, "m"), company="Nur Savdo"), t


def talk(bot: CandidateBot, t: FakeTransport, lang: str, *said: Any) -> List[List[str]]:
    turns = []
    for x in said:
        before = len(t.sent)
        if isinstance(x, dict):
            say(bot, lang=lang, **x)
        else:
            say(bot, x, lang=lang)
        turns.append([m["text"] for m in t.sent[before:]])
    return turns


WORDS = {
    "uz": {"yes": "ha, boshlaymiz", "pick": "UI/UX", "name": "Dilnoza Rahimova", "hr": "faqat HR koʻradi",
           "hello": "Salom, bu Nur Savdo HR. Hozir kerak:", "asks_name": "Ism familiya",
           "all": "Salom, men Jasur Karimov, 3D dizayner vakansiyasiga yozyapman. Blender da 4 yil ishlaganman, "
                  "sotuvda ham ishlaganman. Raqamim 90 123 45 67",
           "name_all": ("Jasur", "Karimov"), "phone_all": "+998901234567"},
    "ru": {"yes": "да", "pick": "UI/UX", "name": "Тимур Ахмедов", "hr": "видит только HR",
           "hello": "Здравствуйте, это HR Nur Savdo. Сейчас ищем:", "asks_name": "имя",
           "all": "Здравствуйте, меня зовут Анна Ким, хочу на UI/UX дизайнера. 2 года в Figma, работала в агентстве, "
                  "продажами тоже занималась. Мой номер +998 97 765 43 21",
           "name_all": ("Анна", "Ким"), "phone_all": "+998977654321"},
}


@pytest.mark.parametrize("lang", ["uz", "ru"])
def test_the_greeting_ends_its_sentence_and_yes_never_gets_the_list_again(started, jobs, lang):
    """The model answered in a bare chat line, no JSON (the stand, every second turn): the code's greeting has its full
    stop, and the «yes» to the list gets a short «which one?» — never the list again."""
    w = WORDS[lang]
    fake = Fake(["salom", "salom", "ok", "ok"])            # not JSON, and not JSON once more: twice
    bot, t = bot_with(fake)
    first, yes = talk(bot, t, lang, "/start", w["yes"])
    assert first[0].startswith(w["hello"]), first
    assert "1. UI/UX dizayner" in first[0]
    assert len(yes) == 1 and "1. UI/UX dizayner" not in yes[0], yes             # the list once, not again
    assert yes[0] == text_of("jobs.many.again", lang) and "?" in yes[0]
    assert BotChat.objects.get().state == "ASK_JOB"


@pytest.mark.parametrize("lang", ["uz", "ru"])
def test_the_name_is_asked_after_the_vacancy_even_when_the_model_only_says_who_sees_it(started, jobs, lang):
    w = WORDS[lang]
    fake = Fake([GREET, j(intent="yes", consent=True, reply="ok"),
                 j(intent="pick", consent=True, vacancy=1, reply=w["hr"]),          # the audit's reply, word for word
                 j(intent="details", name=w["name"], reply="ok"),
                 ])
    bot, t = bot_with(fake)
    turns = talk(bot, t, lang, "/start", w["yes"], w["pick"], w["name"])
    picked = turns[2]
    assert len(picked) == 1 and picked[0].startswith(w["hr"])
    assert w["asks_name"].lower() in picked[0].lower(), picked              # the step's question, always
    named = turns[3]
    assert text_of("ask.phone.led", lang) in named[-1]                         # then the number, with the button
    assert t.sent[-1].get("reply_markup", {}).get("keyboard")
    chat = BotChat.objects.get()
    assert chat.state == "ASK_PHONE" and chat.job_id == jobs[0].id


def interview_ready(lang: str, talk_: List[str]) -> tuple:
    w = WORDS[lang]
    fake = Fake([GREET, j(intent="yes", consent=True, reply="ok"), j(intent="pick", vacancy=1, reply="ok"),
                 j(intent="details", name=w["name"], reply="ok")], talk_)
    bot, t = bot_with(fake)
    talk(bot, t, lang, "/start", w["yes"], w["pick"], w["name"], {"contact": PHONE})
    session = InterviewSession.objects.get()
    assert session.position == 0 and BotChat.objects.get().state == "INTERVIEW"
    return bot, t, session


def topic(session: InterviewSession, i: int, lang: str) -> str:
    q = session.questions[i]
    return (q.get("ru") if lang == "ru" else q.get("uz")) or q.get("uz")


@pytest.mark.parametrize("lang", ["uz", "ru"])
def test_a_message_on_something_else_never_gets_the_same_question_twice(started, jobs, lang):
    """The audit's interview: a follow-up dodged with a question («а удалёнка возможна?») and an answer to something
    else («зарплатные ожидания 10 млн») each got the same question again. Now: answered, and the next topic goes."""
    follow = "qayerda, kompaniyadami?" if lang == "uz" else "а где работали, в компании?"
    remote = "buni suhbatda gaplashamiz" if lang == "uz" else "по удалёнке обсудим на собеседовании"
    bot, t, session = interview_ready(lang, [
        j(intent="answer", covers=[{"topic": 1, "points": 6, "why": "2 yil"}], follow_up=True, asks=1, ack="",
          reply=follow),
        j(intent="question", covers=[], follow_up=False, asks=1, ack="", reply=f"{remote}. {follow}"),
        j(intent="other", covers=[], follow_up=False, asks=2, ack="ok", reply="ok, keyingisi qanday?"),
    ])
    session = InterviewSession.objects.get()
    first, dodged, other = talk(bot, t, lang, "2 yil Figma, mobil ilovalar" if lang == "uz" else "3 года Figma",
                                "masofadan ishlasa boʻladimi?" if lang == "uz" else "а удалёнка возможна?",
                                "dushanbadan chiqsam boladi" if lang == "uz" else "зарплатные ожидания 10 млн")
    assert first == [follow]
    assert len(dodged) == 1 and follow not in dodged[0] and remote in dodged[0]     # never the follow-up again
    assert topic(session, 1, lang).lower()[:12] in dodged[0].lower()               # the next topic instead
    assert len(other) == 1 and topic(session, 1, lang).lower()[:12] not in other[0].lower()
    assert topic(session, 2, lang).lower()[:12] in other[0].lower()                # and on again
    answers = list(InterviewAnswer.objects.order_by("position").values_list("position", "answer"))
    assert [p for p, _ in answers] == [0, 1]
    assert "удалёнка" not in answers[0][1] and "masofadan" not in answers[0][1]   # a question back is no answer


@pytest.mark.parametrize("lang", ["uz", "ru"])
def test_everything_in_the_first_message_is_kept_and_never_asked(started, jobs, lang):
    """Name, number, vacancy and experience in one first message: the card is made from it, the experience topic is
    answered from it, nothing of it is asked."""
    w = WORDS[lang]
    pick = 2 if lang == "uz" else 1
    fake = Fake([GREET, j(intent="details", consent=True, vacancy=pick, name=" ".join(w["name_all"]), reply="ok")],
                [j(intent="answer", covers=[{"topic": 1, "points": 7, "why": "tajriba"}], follow_up=False, asks=2,
                   ack="", reply="ok")])
    bot, t = bot_with(fake)
    _, first = talk(bot, t, lang, "/start", w["all"])
    cand = Candidate.objects.get()
    assert (cand.first_name, cand.last_name, cand.phone) == (*w["name_all"], w["phone_all"])
    assert cand.job_id == jobs[pick - 1].id
    session = InterviewSession.objects.get()
    assert session.position == 1                                        # the experience topic: told already
    said = " ".join(first).lower()
    assert topic(session, 0, lang).lower()[:12] not in said
    assert topic(session, 1, lang).lower()[:12] in said
    assert text_of("ask.name.led", lang).lower() not in said and text_of("ask.phone.led", lang).lower() not in said


@pytest.mark.parametrize("lang", ["uz", "ru"])
def test_a_sentence_to_the_name_question_is_no_name(started, jobs, lang):
    """No model to read it: «keyingi haftadan chiqa olaman» to «what is your name» became the card's name (the stand)."""
    w = WORDS[lang]
    fake = Fake([GREET, j(intent="yes", consent=True, reply="ok"), j(intent="pick", vacancy=1, reply="ok")])
    bot, t = bot_with(fake)
    talk(bot, t, lang, "/start", w["yes"], w["pick"])
    talk(bot, t, lang, "keyingi haftadan chiqa olaman" if lang == "uz" else "могу выйти через неделю")
    assert "name" not in (BotChat.objects.get().data or {})
