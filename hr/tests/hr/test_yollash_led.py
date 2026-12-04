"""The model leads the conversation; the code only guards and records (the owner, 2026-11-19, after his live chat with
the recruiter on the company account: «почему он 10 раз переспрашивает начнем?», «все переспрашивает, не ограничивай
его просто кодом, он должен уметь самостоятельно думать», «он не должен говорить у меня нету инфы и уточню»).

That chat, replayed: «ha qiziq» → «Ismim Jasur, 907654321» → «namuna savdo ozi nima kompaniya» → «ha go» → «yozdimu
raqamimni». Never «Boshlaymizmi» again, never a question about the name or the number once given, never a button on an
account, never «aniqlab yozaman / уточню»; the name and the phone on the card. Once with a model that talks well, once
with a model that writes every one of those mistakes (the code's guards stop each), once with no model at all.

Several short messages in a row are ONE turn (the owner: «что будет, если человек напишет маленькими сообщениями
подряд»): the pacer waits for quiet, the turn reads them together and answers once; a message that comes while the
answer is being made or typed means that answer is never sent and the turn is made again. Every name is invented."""

from __future__ import annotations

import json
import threading
import time
from datetime import timedelta
from typing import Any, Dict, List

import pytest

from hrapp.apps.hr.agents import style
from hrapp.apps.hr.recruitment.models import Candidate
from hrapp.apps.hr.recruitment.yollash import dialog, human, interview, materials, outreach, recruiter
from hrapp.apps.hr.recruitment.yollash_models import BotChat, InterviewSession, OutreachMessage, RecruitingEvent
from hrapp.runtime.llm import ScriptedLLM

from test_yollash import SCRIPT, _company_clock, at, job, reserve, started, tg_on  # noqa: F401

pytestmark = pytest.mark.django_db

PERSON = 4400                                    # the post's author in test_yollash.POSTS
ABOUT = "Namuna Savdo — Toshkentdagi kompyuter va texnika do'koni: savdo, ombor, ta'minot, HR, analitika."
LIVE = ("ha qiziq", "Ismim Jasur, 907654321", "namuna savdo ozi nima kompaniya", "ha go", "yozdimu raqamimni")
NEVER = ("boshlaymizmi", "начнём?", "tugma", "кнопк", "aniqlab", "уточн", "soʻrab yozaman", "so'rab yozaman",
         "ayta olmayman")


def j(**fields: Any) -> str:
    return json.dumps(fields, ensure_ascii=False)


@pytest.fixture
def written(reserve, job):
    """The company account wrote first about the vacancy (HR approved it); HR uploaded no company file — the live
    stand had none, only company.yaml's description."""
    acc, _, _ = reserve
    outreach.approve([OutreachMessage.objects.get().id], None)
    assert outreach.send_due(acc, at(10)) == "sent"
    materials.use(lambda agent, title: [{"kind": "script", "title": "Suhbat skripti", "text": SCRIPT}])
    return acc


class Chat:
    def __init__(self, acc, rec) -> None:
        self.acc, self.rec, self.t = acc, rec, at(11)
        self.acc.inbox = []

    def say(self, text: str) -> List[str]:
        before = len(self.acc.sent)
        self.t += timedelta(minutes=1)
        self.acc.inbox.append({"user_id": PERSON, "username": "jasur_sotuv", "text": text, "date": self.t})
        outreach.replies_tick(self.acc, self.t - timedelta(minutes=10), self.rec)
        return [x for peer, x in self.acc.sent[before:] if peer == PERSON]


def clean_of_the_old_mistakes(turns: List[List[str]], given_at: int) -> None:
    """Nothing the owner saw in the live chat: no «shall we start?» again, no button, no «I will find out», and from
    the turn the name and phone were given, no question about them."""
    starts = 0
    for i, said in enumerate(turns):
        assert said, f"turn {i + 1} got no answer"
        for line in said:
            low = line.lower()
            assert not [w for w in NEVER if w in low], line
            assert not style.not_for_people(line), line
            starts += low.count("boshlaymiz")
            if i >= given_at:
                assert not dialog.refused_for(line, buttons=False, have=("name", "phone", "consent")), line
    assert starts == 0


def the_card_is_filled() -> Candidate:
    cand = Candidate.objects.get()
    assert (cand.first_name, cand.phone) == ("Jasur", "+998907654321")
    assert cand.card.consent_at is not None and cand.job is not None
    assert InterviewSession.objects.filter(candidate=cand).exists()
    return cand


def test_the_live_chat_with_a_model_that_talks_well(written):
    llm = ScriptedLLM([
        j(intent="yes", consent=True, reply="Zoʻr. Ism-familiya va raqamingizni yozib yuboring"),
        j(intent="details", reply="Rahmat. Sotuvda qancha ishlagansiz?"),
        j(intent="question", reply="Namuna Savdo — Toshkentdagi kompyuter va texnika doʻkoni. Xoʻsh, sotuvda qancha "
                                   "tajribangiz bor?"),
        j(intent="other", reply="Hop. Sotuvda qancha vaqt ishlagansiz?"),
        j(intent="question", reply="Ha, nomeringiz bor, hammasi joyida. Sotuvdagi tajribangiz qancha?"),
    ])
    rec = recruiter.make(written, talk=interview.Model(llm, "m"), company="Namuna Savdo", about=ABOUT)
    chat = Chat(written, rec)
    turns = [chat.say(text) for text in LIVE]
    assert [len(t) for t in turns] == [1, 1, 1, 1, 1]                   # one answer to each message
    assert turns[0][0].startswith("Zoʻr. Ism-familiya va raqamingizni")
    assert not any("/stop" in line or "faqat HR koʻradi" in line for t in turns for line in t)   # no data-promise line at all (owner 19.11)
    assert turns[1] == ["Rahmat. Sotuvda qancha ishlagansiz?"]          # the first topic, in the model's words
    assert turns[2][0].startswith("Namuna Savdo — Toshkentdagi")
    assert "Toshkentdagi kompyuter va texnika" in llm.calls[2]["messages"][0]["content"]   # the facts reached it
    assert turns[4][0].startswith("Ha, nomeringiz bor")
    clean_of_the_old_mistakes(turns, given_at=1)
    assert "907654321" not in "".join(c["messages"][0]["content"] for c in llm.calls)     # a phone never reaches it
    the_card_is_filled()


def test_the_live_chat_with_a_model_that_makes_every_old_mistake(written):
    """Each reply is one the owner saw (or worse): the code's guards stop it and its own short words go instead."""
    bad = [
        j(intent="yes", consent=True, reply="Bu Namuna Savdo HR. Ismingiz, raqamingiz va javoblaringizni faqat HR "
                                            "koʻradi. Boshlaymizmi?"),
        j(intent="details", reply="Rahmat! Ismingiz nima? Familiya bilan yozing"),
        j(intent="question", reply="Kompaniya haqida batafsil hozir aniq ayta olmayman, aniqlab yozaman"),
        j(intent="question", reply="Boshlaymizmi? Nomeringizni tashlang"),
        j(intent="question", reply="Menda hali raqam koʻrinmayapti. Pastdagi tugmani bosing"),
    ]
    llm = ScriptedLLM(bad)
    rec = recruiter.make(written, talk=interview.Model(llm, "m"), company="Namuna Savdo", about=ABOUT)
    chat = Chat(written, rec)
    turns = [chat.say(text) for text in LIVE]
    clean_of_the_old_mistakes(turns, given_at=1)
    assert "Ism familiya va nomer" in turns[0][0] and "/stop" not in turns[0][0]
    assert "Sotuvda qancha tajribangiz bor?" in turns[1][-1]          # straight on to the first question
    assert "Toshkentdagi kompyuter" in turns[2][0]                    # what the company is, from company.yaml
    assert turns[4][0].startswith("Ha, nomeringiz bor")
    the_card_is_filled()


def test_the_live_chat_with_no_model_at_all(written):
    """The model cannot be asked (no budget, an error): the code's own short words, still no loop."""
    rec = recruiter.make(written, talk=interview.Model(ScriptedLLM([]), "m"), company="Namuna Savdo", about=ABOUT)
    chat = Chat(written, rec)
    turns = [chat.say(text) for text in LIVE]
    clean_of_the_old_mistakes(turns, given_at=1)
    assert "Toshkentdagi kompyuter" in turns[2][0]
    the_card_is_filled()


def test_a_stranger_who_wrote_first_is_answered_and_never_asked_to_agree_to_a_form(started, job):
    from test_yollash_lichka import FolderAccount, STRANGER, chat_with
    acc = FolderAccount()
    llm = ScriptedLLM([j(intent="question", reply="Salom. Hozir sotuvchi-konsultant kerak, doʻkonda. Qiziqmi?")])
    say = chat_with(acc, recruiter.make(acc, talk=interview.Model(llm, "m"), company="Namuna Savdo", about=ABOUT))
    said = say("Assalomu alaykum, vakansiya bo'yicha yozyapman")
    assert said == ["Salom. Hozir sotuvchi-konsultant kerak, doʻkonda. Qiziqmi?"] and BotChat.objects.count() == 0
    said = say("ha, men Dilnoza Karimova, 90 111 22 33")                 # yes, the name and the number at once
    chat = BotChat.objects.get()
    assert chat.state == "INTERVIEW" and "/stop" not in said[0] and "Sotuvda qancha tajribangiz bor?" in said[0]
    cand = Candidate.objects.get(card__telegram_user_id=STRANGER)
    assert (cand.first_name, cand.last_name, cand.phone) == ("Dilnoza", "Karimova", "+998901112233")


# ------------------------------------------------------------------ several short messages are one turn

def test_the_pacer_waits_for_quiet_and_answers_a_burst_once(monkeypatch):
    monkeypatch.setattr(human, "HUMAN_DELAY_MIN", 0.05)
    monkeypatch.setattr(human, "HUMAN_DELAY_MAX", 0.05)
    monkeypatch.setattr(human, "READ_MIN", 0.01)
    monkeypatch.setattr(human, "READ_MAX", 0.01)
    monkeypatch.setattr(human, "QUIET_SECONDS", 0.3)
    got: List[tuple] = []
    done = threading.Event()

    def answer(chat: int, items: List[Dict[str, Any]]) -> None:
        got.append((chat, [i["t"] for i in items], time.monotonic()))
        done.set()
    p = human.Pacer(answer)
    for text in ("salom", "ha", "qiziq", "ismim Jasur", "907654321"):
        p.add(1, {"t": text})
        time.sleep(0.12)                                   # each well after the pause began, never 0.3 s apart
    last = time.monotonic()
    assert done.wait(3)
    time.sleep(0.2)
    assert len(got) == 1 and got[0][1] == ["salom", "ha", "qiziq", "ismim Jasur", "907654321"]
    assert got[0][2] - last >= 0.17                        # quiet after the last one first


def test_five_short_messages_are_one_turn_with_one_answer(written, monkeypatch):
    monkeypatch.setattr(human, "SLEEP", lambda s: None)
    llm = ScriptedLLM([j(intent="details", consent=True, reply="Rahmat Jasur. Sotuvda qancha ishlagansiz?")])
    rec = recruiter.make(written, talk=interview.Model(llm, "m"), company="Namuna Savdo", about=ABOUT)
    t = at(11)
    items = [{"reply": {"user_id": PERSON, "username": "jasur_sotuv", "text": text, "date": t + timedelta(seconds=i)},
              "language": "uz"} for i, text in enumerate(("salom", "ha", "qiziq", "ismim Jasur", "907654321"))]
    before = len(written.sent)
    rec._paced(PERSON, items)
    said = [x for peer, x in written.sent[before:] if peer == PERSON]
    assert len(llm.calls) == 1 and len(said) == 1                           # one model turn, one answer
    assert said[0].startswith("Rahmat Jasur. Sotuvda qancha ishlagansiz?") and "/stop" not in said[0]
    assert not dialog.refused_for(said[0], buttons=False, have=("name", "phone", "consent"))
    the_card_is_filled()


class Burst:
    """A pacer stand-in: the person writes again while the model is thinking."""

    def __init__(self) -> None:
        self.more = False

    def pending(self, chat: int) -> bool:
        return self.more


def test_a_message_during_the_thinking_drops_that_answer_and_the_turn_is_made_again(written, monkeypatch):
    monkeypatch.setattr(human, "SLEEP", lambda s: None)
    burst = Burst()
    calls: List[str] = []

    class Thinking(ScriptedLLM):
        def complete(self, *a, **kw):
            calls.append(kw.get("messages", a[3] if len(a) > 3 else [])[0]["content"])
            if len(calls) == 1:
                burst.more = True                           # «907654321» comes while it thinks
            return super().complete(*a, **kw)
    llm = Thinking([j(intent="yes", consent=True, reply="Zoʻr. Ism-familiya va raqamingizni yozib yuboring"),
                    j(intent="details", reply="Rahmat. Sotuvda qancha ishlagansiz?")])
    rec = recruiter.make(written, talk=interview.Model(llm, "m"), company="Namuna Savdo", about=ABOUT)
    rec.pacer = burst
    t = at(11)

    def item(text: str, s: int) -> Dict[str, Any]:
        return {"reply": {"user_id": PERSON, "username": "jasur_sotuv", "text": text, "date": t + timedelta(seconds=s)},
                "language": "uz"}
    before = len(written.sent)
    rec._paced(PERSON, [item("ha qiziq", 0), item("ismim Jasur", 1)])
    assert len(written.sent) == before                                     # never sent: they wrote again meanwhile
    assert RecruitingEvent.objects.filter(kind="bot.answer_dropped").exists()
    talk = BotChat.objects.get().data["talk"]
    assert talk[-1]["by"] == dialog.PERSON                                 # the unsent words left the dialog
    burst.more = False
    rec._paced(PERSON, [item("907654321", 5)])
    said = [x for peer, x in written.sent[before:] if peer == PERSON]
    assert len(said) == 1 and said[0].startswith("Rahmat. Sotuvda qancha ishlagansiz?")
    assert "ha qiziq" in calls[1] and "Zoʻr. Ism-familiya" not in calls[1]   # it saw the earlier words, not the unsent
    the_card_is_filled()


def test_what_they_said_before_the_interview_is_never_asked(written):
    """The owner's chat 21.11 19:31: «man oldin hech qayerda ishlamaganman» in the first message, then after the name
    and number the code put «Oldin sotuvda ishlaganmisiz? …» (a fixed form question, capital and full stop)."""
    llm = ScriptedLLM([
        j(intent="question", reply="salom, ha bor. doʻkonda sotuv menejeri kerak, tajriba shart emas"),
        j(intent="yes", consent=True, reply="xop, ism familiya va nomer tashlang, faqat HR koʻradi"),
        j(intent="details", reply="nomer suhbatga chaqirish uchun kerak, hozircha shu yerda yozishsak boʻladi."),
    ])
    rec = recruiter.make(written, talk=interview.Model(llm, "m"), company="Namuna Savdo", about=ABOUT)
    chat = Chat(written, rec)
    chat.say("salom, ish bormi? man oldin hech qayerda ishlamaganman")
    chat.say("ha qiziq")
    said = chat.say("Ismim Sardor Aliyev, 907654321")
    text = " ".join(said)
    assert "tajribangiz" not in text and "Sotuvda" not in text, said        # experience is known: not asked
    assert "eʼtirozi" in text, said                                          # the next open topic instead
    session = InterviewSession.objects.get()
    assert session.position == 1
    from hrapp.apps.hr.recruitment.yollash_models import InterviewAnswer
    assert "ishlamaganman" in InterviewAnswer.objects.get(position=0).answer


def test_an_order_like_a_form_is_a_fault_and_cut():
    from hrapp.apps.hr.recruitment.yollash import ovoz
    reply = "salom, oldingi savolga javob bering: oldin sotuvda ishlaganmisiz?"
    assert "orders" in ovoz.fault(reply, [], said="salom", interview=True) or ovoz.fault(reply, [], said="salom",
                                                                                         interview=True)
    assert ovoz.trim(reply, [], "salom", interview=True) == "salom, oldin sotuvda ishlaganmisiz?"
