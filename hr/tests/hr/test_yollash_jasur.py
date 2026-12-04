"""The live chat of 28.11 (13:04–13:24) replayed: the company account wrote first about «IT texnik yordam
mutaxassisi» (night shift 19:00–04:00, Russian and Uzbek, networks, printers, Windows) to a card HR had put on that
vacancy, and the person answered in Uzbek Cyrillic. What went wrong, one test each:

1. the chat talked about the sellers' vacancies («сотувчи керак, иккита жой бор: 1. Чирчиқ 2. Сергели») — the card on
   a vacancy was not «the card the company wrote from», so the first message was never seen and a second card was made;
2. the replies went Cyrillic → Latin → Russian («10:00–19:00\\nСергели» read as Russian, the questions pasted in Latin);
3. «qaysi doʻkon yaqin?» right after «сергели» chose the shop;
4. «996999222220» was taken as the phone without a word;
5. the vacancy's own requirements were never asked before «синов куни», and the answers were graded against the
   sellers' file;
6. a numbered list and «хоп.» / «ок.» in front of every reply.

A fake account and a scripted model; every name is invented."""

from __future__ import annotations

import json
import re
from datetime import timedelta
from typing import Any, List

import pytest

from hrapp.apps.hr.recruitment.models import Candidate, Job, JobStatus
from hrapp.apps.hr.recruitment.yollash import interview, materials, outreach, recruiter, understand
from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot, uz_phone
from hrapp.apps.hr.recruitment.yollash_models import BotChat, InterviewSession, OutreachMessage
from hrapp.runtime.llm import ScriptedLLM

from test_yollash import _company_clock, at, job, reserve, started, tg_on  # noqa: F401

pytestmark = pytest.mark.django_db

PERSON = 4400                                    # the post's author in test_yollash.POSTS
IT_TEXT = ("<p><b>Обязанности:</b></p><ul><li>Техническая консультация клиентов, решение проблем с кассовым и сетевым "
           "оборудованием.</li></ul><p><b>Требования:</b></p><ul><li>Опыт работы в IT-сфере.</li><li>Возраст от 17 до "
           "25 лет.</li><li>Языки: русский и узбекский.</li><li>Полная занятость, совмещать с учёбой не получится."
           "</li><li>Готовность к ночной смене 19:00–04:00.</li></ul><p><b>Технические навыки:</b></p><ol><li>Сетевое "
           "оборудование: роутеры и маршрутизация.</li><li>Windows, принтеры.</li></ol>")
SELLERS = [{"kind": "script", "title": "Suhbat skripti",
            "text": "1. Qaysi doʻkon yaqin? Qaysi smena qulay?\n2. Avval qayerda ishlagansiz?\n"
                    "3. Sinov kuni: qachon kela olasiz?"},
           {"kind": "requirements", "title": "Sotuvchiga talablar", "text": "Doʻkonda sotuv tajribasi, kassa"},
           {"kind": "company", "title": "Kompaniya", "text": "Gulshan Savdo — kompyuter doʻkoni, Toshkent"}]
LATIN_OK = {"HR", "IT", "Windows", "router"}


def j(**fields: Any) -> str:
    return json.dumps(fields, ensure_ascii=False)


def latin_words(text: str) -> List[str]:
    return [w for w in re.findall(r"[A-Za-z]{2,}", text) if w not in LATIN_OK]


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


@pytest.fixture
def it_job(job) -> Job:
    """The vacancy the company wrote about, the sellers' ones open beside it (`job`, Sergeli, Chirchiq)."""
    Job.objects.create(title="Sotuvchi — Sergeli", description="", status=JobStatus.ACTIVE)
    Job.objects.create(title="Sotuvchi — Chirchiq", description="<p>Chirchiqda yashovchilar.</p>",
                       status=JobStatus.ACTIVE)
    return Job.objects.create(title="IT texnik yordam mutaxassisi", description=IT_TEXT, status=JobStatus.ACTIVE)


@pytest.fixture
def written_it(reserve, it_job):
    """HR put the reserve card on the IT vacancy (reserve.assigned), then the first message about it went."""
    acc, _, _ = reserve
    cand = Candidate.objects.get()
    cand.job = it_job
    cand.save(update_fields=["job"])
    cand.card.vacancy = it_job
    cand.card.save(update_fields=["vacancy"])
    msg = OutreachMessage.objects.get()
    OutreachMessage.objects.filter(id=msg.id).update(
        text="Salom Jasur, Gulshan Savdo dan yozyapman. Jamoaga IT texnik yordam mutaxassisi izlayapmiz. "
             "Sizga qiziq boʻladimi?")
    outreach.approve([msg.id], None)
    assert outreach.send_due(acc, at(10)) == "sent"
    materials.use(lambda agent, title: SELLERS)
    return acc, cand, it_job


def the_it_chat(acc) -> tuple:
    llm = ScriptedLLM([
        j(intent="yes", consent=True, reply="ваалайкум ассалом, исм фамилия ва номерни ташланг"),
        j(intent="details", name="Jasur Pulatov", reply="раҳмат, Жасур"),
        j(intent="details", reply="раҳмат"),
        j(intent="answer", reply="", ack="яхши"),
    ])
    rec = recruiter.make(acc, talk=interview.Model(llm, "m"), company="Gulshan Savdo", about="")
    return Chat(acc, rec), llm


# ------------------------------------------------------------------ 1. the vacancy of the first message

def test_the_chat_is_about_the_vacancy_the_first_message_named_and_fills_that_card(written_it):
    acc, cand, it_job = written_it
    chat, llm = the_it_chat(acc)
    chat.say("ассалому алайкум, ха кизик")
    told = llm.calls[0]["messages"][0]["content"]
    assert "IT texnik yordam mutaxassisi" in told and "Jamoaga IT texnik yordam" in told     # the first message seen
    assert "Sergeli" not in told and "Chirchiq" not in told and "Sotuvchi-konsultant" not in told
    row = BotChat.objects.get(telegram_user_id=PERSON)
    assert row.job_id == it_job.id and row.state == "ASK_NAME"
    chat.say("Jasur Pulatov\n+998 90 123 45 67")
    assert Candidate.objects.count() == 1                               # the same card, never a second one
    cand.refresh_from_db()
    assert cand.job_id == it_job.id and cand.phone == "+998901234567" and cand.first_name == "Jasur"
    assert InterviewSession.objects.get().job_id == it_job.id


def test_the_card_on_a_vacancy_is_the_one_written_from_and_never_already_applied(written_it):
    acc, cand, it_job = written_it
    rec = recruiter.make(acc)
    probe = BotChat(telegram_user_id=PERSON)
    assert rec._reserve_of(probe) == cand
    assert rec._written_job(probe) == it_job
    assert not rec._mine_on(probe, it_job).exists()                    # its own card is not «applied already»
    assert CandidateBot(transport=None)._reserve_of(probe) is None     # the bot (no outreach) has none


# ------------------------------------------------------------------ 2. their language and alphabet, to the end

def test_uzbek_cyrillic_stays_cyrillic_and_a_time_and_a_place_never_turn_it_russian(written_it):
    acc, _, _ = written_it
    chat, _ = the_it_chat(acc)
    turns = [chat.say("ассалому алайкум, ха кизик"), chat.say("Jasur Pulatov\n+998 90 123 45 67"),
             chat.say("19:00–04:00\nСергели"), chat.say("19:00–04:00 тугри келади")]
    for said in turns:
        assert said, turns
        for line in said:
            assert not latin_words(line), line                         # every line in Cyrillic, the code's own too
    assert BotChat.objects.get(telegram_user_id=PERSON).language == "uz"
    assert BotChat.objects.get(telegram_user_id=PERSON).data.get("script") == "cyr"
    assert not any(re.search(r"(?i)\b(где|когда|работали|хорошо)\b", line) for t in turns for line in t)


def test_what_decides_the_language_and_the_alphabet():
    assert outreach.clear_language("10:00–19:00\nСергели") is None
    assert outreach.clear_language("зор, кассир болиб ишлаганман") == "uz"
    assert outreach.clear_language("Я работал в магазине два года") == "ru"
    assert outreach.clear_language("19:00–04:00 тугри келади", "cyr") is None         # Uzbek, without ў қ ғ ҳ
    assert outreach.clear_language("Я работал в магазине два года", "cyr") == "ru"   # plainly Russian: followed
    assert understand.script(["Jasur Pulatov\n996999222220", "сергели"]) == ""      # nothing said: the kept one holds
    assert understand.script(["Jasur Pulatov\n996999222220", "хоп, ҳозир ёзаман"]) == "cyr"
    assert understand.script(["telefon nimaga kerak?"]) == "lat"
    assert understand.to_cyrillic("Sinov kuni: qachon kela olasiz?") == "Синов куни: қачон кела оласиз?"
    assert understand.to_cyrillic("yoʻq, eʼlon, Windows, HR, +998 90 123 45 67, /stop") == \
        "йўқ, эълон, Windows, HR, +998 90 123 45 67, /stop"


# ------------------------------------------------------------------ 3. never asked again

def test_the_shop_chosen_with_the_vacancy_is_never_asked_again(reserve, it_job):
    acc, _, _ = reserve
    outreach.approve([OutreachMessage.objects.get().id], None)
    assert outreach.send_due(acc, at(10)) == "sent"
    materials.use(lambda agent, title: SELLERS)
    sergeli = Job.objects.get(title="Sotuvchi — Sergeli")
    rec = recruiter.make(acc)
    questions, _ = rec._questions_for(BotChat(telegram_user_id=PERSON, data={}), sergeli)
    texts = [q.uz for q in questions]
    assert texts[0] == "Qaysi smena qulay?"                             # the shop part gone, the shift part kept
    assert not any("doʻkon" in t for t in texts) and any("Sinov kuni" in t for t in texts)
    assert "at Sergeli" in " ".join(rec._known(InterviewSession(job=sergeli)))   # the model is told it too


# ------------------------------------------------------------------ 4. the phone

@pytest.mark.parametrize("typed, phone", [("996999222220", ""), ("+998 90 123 45 67", "+998901234567"),
                                         ("901234567", "+998901234567"), ("998 33 555 66 77", "+998335556677"),
                                         ("+7 916 123 45 67", ""), ("90 000 00 00", ""), ("998012345678", "")])
def test_only_an_uzbek_mobile_is_a_phone(typed, phone):
    assert uz_phone(typed) == phone


def test_a_number_that_is_not_uzbek_is_not_taken_and_asked_again_politely(written_it):
    acc, cand, _ = written_it
    chat, llm = the_it_chat(acc)
    chat.say("ассалому алайкум, ха кизик")
    said = chat.say("Jasur Pulatov\n996999222220")
    text = " ".join(said)
    assert "+998 90 123 45 67" in text, said                           # how to write it
    assert "not an Uzbek mobile" in llm.calls[1]["messages"][0]["content"]
    cand.refresh_from_db()
    assert cand.phone in ("", None) or "996" not in cand.phone
    assert not InterviewSession.objects.exists()
    chat.say("+998 90 123 45 67")
    cand.refresh_from_db()
    assert cand.phone == "+998901234567" and InterviewSession.objects.exists()


# ------------------------------------------------------------------ 5. the vacancy's requirements before the trial day

def test_the_it_interview_asks_the_shift_the_languages_and_the_skills_never_the_sellers_script(written_it):
    acc, _, it_job = written_it
    rec = recruiter.make(acc)
    questions, found = rec._questions_for(BotChat(telegram_user_id=PERSON, data={}), it_job)
    texts = [q.uz for q in questions]
    assert not any("doʻkon" in t for t in texts)                        # the sellers' script is not this vacancy's
    assert [m.kind for m in found] == ["company"]
    joined = "\n".join(texts)
    assert "19:00–04:00" in joined and "tungi smena" in joined
    assert "Rus va oʻzbek" in joined and "Windows" in joined and "IT" in joined and "oʻqish" in joined
    assert not any(re.search(r"(?i)yosh|возраст|лет", t) for t in texts)   # the age is never asked (privacy)
    last = max(i for i, t in enumerate(texts) if re.search(r"(?i)sinov|qachon", t))
    assert all(texts.index(t) < last for t in texts if "19:00" in t or "Windows" in t)
    skill = next(q for q in questions if "Windows" in q.uz)
    assert "kassir" in skill.criterion and "HR" in skill.criterion     # a cashier's work: noted for HR


def test_an_answer_is_graded_against_the_vacancy_s_own_requirements(written_it, monkeypatch):
    acc, cand, it_job = written_it
    seen = {}
    monkeypatch.setattr(interview, "grade", lambda model, **kw: seen.update(kw) or interview.Grade(1, "", False))
    rec = recruiter.make(acc)
    session = InterviewSession.objects.create(candidate=cand, job=it_job, language="uz", questions=[],
                                             started_at=at(11))
    rec._grade(session, "Oldin IT tomonda ishlaganmisiz?", "IT", "kassir boʻlib ishlaganman")
    assert "Опыт работы в IT-сфере" in seen["requirements"] and "Sotuvchiga" not in seen["requirements"]
    assert "Возраст" not in seen["requirements"]


# ------------------------------------------------------------------ 6. like a person: no lists, no «хоп.» each time

def test_a_list_is_said_in_one_line_and_ok_is_not_in_front_of_every_reply(written_it):
    acc, _, _ = written_it
    rec = recruiter.make(acc)
    one = rec._one_line_lists("сотувчи керак, иккита жой бор:\n\n1. Чирчиқ\n2. Сергели\n\nқайси бири тўғри келади?", "uz")
    assert one == "сотувчи керак, иккита жой бор: Чирчиқ yoki Сергели\nқайси бири тўғри келади?"
    assert rec._one_line_lists("1. Один\n2. Два", "ru") == "Один или Два"
    assert rec._one_line_lists("faqat 1. qadam", "uz") == "faqat 1. qadam"
    assert rec.FILLER.match("хоп. синов куни қачон?") and rec.FILLER.match("ок. а кем там были?")
    assert not rec.FILLER.match("хоп, Сергели — яхши")


def test_the_fixed_texts_of_the_account_follow_the_chat_s_alphabet(written_it):
    acc, _, _ = written_it
    chat, _ = the_it_chat(acc)
    chat.say("ассалому алайкум, ха кизик")
    chat.say("Jasur Pulatov\n+998 90 123 45 67")
    rec = chat.rec
    row = BotChat.objects.get(telegram_user_id=PERSON)
    with rec._update(PERSON, row.chat_id, {"id": PERSON}, "") as now:
        assert rec._as_they_write(row.chat_id, "Xop. Sinov kuni: qachon kela olasiz?") == \
            "Хоп. Синов куни: қачон кела оласиз?"
        now.sent.append("хоп. яхши")
        assert rec._as_they_write(row.chat_id, "Xop. Sinov kuni: qachon kela olasiz?") == \
            "Синов куни: қачон кела оласиз?"                             # «хоп.» right after one: left out
