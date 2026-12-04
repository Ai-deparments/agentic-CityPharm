"""The outbound recruiter runs the interview itself (the owner's words, 2026-11-18: «он должен проводить опрос и
довести его до онбоардинг бота»; yollash/recruiter.py). The company account wrote first; the person answers with
interest, and the same account — the candidate bot's own code on another door — asks the consent, the vacancy, the
name, the phone (typed) and the questions, grades the answers onto the card the company wrote from, and when a PERSON at
HR hires them, sends the onboarding bot's one-time `/start emp_…` link from the staff list. Never a hire by code;
"yoʻq" before the conversation and /stop stop everything. A fake account, Uzbek and Russian. Every name is invented."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any, Dict, List

import pytest

from hrapp.apps.hr.recruitment.models import Candidate, StageKind
from hrapp.apps.hr.recruitment.yollash import interview, materials, onboarding, outreach, recruiter
from hrapp.apps.hr.recruitment.yollash_models import (BotChat, CandidateCard, InterviewAnswer, InterviewSession,
                                                        OutreachContact, OutreachMessage)
from hrapp.apps.staff.models import Employee
from hrapp.runtime.llm import ScriptedLLM

from test_recruitment import _fresh_throttle, account, browser, get, post  # noqa: F401 (an autouse fixture)
from test_yollash import (MATERIALS, _company_clock, at, grade, job, reserve, started, tg_on)  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _old_steps(monkeypatch):
    """These tests pin the step-by-step conversation (consent form, then vacancy, name, phone) with a talking model;
    since 2026-11-19 the model leads everything before the interview (led.py, tests/hr/test_yollash_led.py). They keep
    covering the steps, which still run without a talking model."""
    from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot
    monkeypatch.setattr(CandidateBot, "LED", False)

PERSON = 4400                                    # the post's author in test_yollash.POSTS (@jasur_sotuv)


def talk(intent: str, reply: str = "", **extra: Any) -> str:
    return json.dumps({"intent": intent, "reply": reply, **extra}, ensure_ascii=False)


class Chat:
    """The person's side of the account's private chat: each line they write reaches replies_tick, the window
    overlapping the last beat (the old lines come again and must not be answered twice)."""

    def __init__(self, acc, rec, start) -> None:
        self.acc, self.rec, self.t = acc, rec, start
        self.acc.inbox = []

    def say(self, text: str) -> List[str]:
        before = len(self.acc.sent)
        self.t += timedelta(minutes=1)
        self.acc.inbox.append({"user_id": PERSON, "username": "jasur_sotuv", "text": text, "date": self.t})
        outreach.replies_tick(self.acc, self.t - timedelta(minutes=10), self.rec)
        return [text for _, text in self.acc.sent[before:]]

    @property
    def last(self) -> str:
        return self.acc.sent[-1][1]


@pytest.fixture
def written(reserve, job):
    """The company account's first message went out to the reserve card (HR approved it)."""
    acc, _, _ = reserve
    outreach.approve([OutreachMessage.objects.get().id], None)
    assert outreach.send_due(acc, at(10)) == "sent"
    return acc


def hire_link_flow(monkeypatch) -> List[str]:
    """Onboarding answers like the materials line (a lesson, no link): the link is the staff list's invite."""
    onboarding.use(lambda ref, title: {"ok": True, "lesson": 7, "role": title})
    calls: List[str] = []

    def telegram(token: str, method: str, **kw: Any) -> Dict[str, Any]:
        calls.append(method)
        assert token == "onb-token"                                   # the onboarding front's bot
        return {"username": "namuna_hr_onboarding_bot"}
    return calls, telegram


def test_the_account_interviews_in_uzbek_and_hr_hires_with_the_onboarding_link(written, monkeypatch):
    acc = written
    reserve_id = Candidate.objects.get().id
    talker = interview.Model(ScriptedLLM([
        talk("question", "Bu Namuna Savdo doʻkonida sotuvchi-konsultant oʻrni. Qisqa suhbatdan oʻtib, topshirsangiz "
                         "boʻladi — davom etamizmi?")]), "m")
    grader = interview.Model(ScriptedLLM([grade(3), grade(4), grade(3)]), "m")
    calls, telegram = hire_link_flow(monkeypatch)
    rec = recruiter.make(acc, model=grader, talk=talker, company="Namuna Savdo",
                         invite=lambda cand: onboarding.invite_link(cand, front="onboarding", telegram=telegram,
                                                                     tokens={"ONBOARDING_BOT_TOKEN": "onb-token"}))
    chat = Chat(acc, rec, at(11))
    said = chat.say("Assalomu alaykum, qanaqa ish?")                   # interest: the conversation begins
    assert len(said) == 1 and said[0].startswith("Bu Namuna Savdo doʻkonida sotuvchi-konsultant oʻrni.")
    assert "Namuna Savdo HR" in said[0] and "faqat HR" in said[0]          # the same consent, in words
    assert acc.sent[-1][0] == PERSON and BotChat.objects.count() == 0            # nothing kept before the "yes"
    chat.say("ha")                                  # asked about this vacancy already: no second «qiziqasizmi?» (19.11)
    assert chat.last == "Ismingiz nima? Familiya bilan yozing"
    chat.say("Jasur Karimov")
    assert "tugma" not in chat.last and chat.last.startswith("Nomeringizni")   # no button on an account
    chat.say("+998 90 111 22 33")
    assert chat.last == "Sotuvda qancha tajribangiz bor?" and "tajribangiz haqida" in acc.sent[-2][1]
    for answer in ("Uch yil doʻkonda sotuvchi boʻlganman", "Tinglayman va variant taklif qilaman", "Dushanbadan"):
        chat.say(answer)
    assert "Tez orada siz bilan bogʻlanamiz" in chat.last
    replies = [text for peer, text in acc.sent if peer == PERSON]
    assert len(replies) == len(set(replies))                           # every line answered once, never twice

    cand = Candidate.objects.get()                                     # the card the company wrote from, filled
    card = cand.card
    assert cand.id == reserve_id and cand.job is not None and cand.stage.kind == StageKind.APPLIED
    assert (cand.first_name, cand.last_name, cand.phone) == ("Jasur", "Karimov", "+998901112233")
    assert card.origin == "TELEGRAM" and card.consent_at is not None and card.retain_until is None
    assert not cand.tag_links.filter(tag__name="rezerv").exists()
    assert [a.points for a in InterviewAnswer.objects.order_by("position")] == [3, 4, 3]
    assert str(card.score) == "83.3" and card.decision == ""           # graded by code; nobody hired by code
    assert rec.deliver_notices() == 0

    account("hr_boss", "hr.recruitment.view", "hr.recruitment.edit")   # a PERSON decides
    listed = get(browser("hr_boss"), "inbound").json()["items"]          # HR sees them with the bot's applicants
    assert [(r["id"], r["origin"], r["score"]) for r in listed] == [(cand.id, "TELEGRAM", 83.3)]
    r = post(browser("hr_boss"), f"cards/{cand.id}/decide", {"decision": "hire"})
    assert r.status_code == 200, r.content
    assert rec.deliver_notices() == 1
    text = chat.last
    assert acc.sent[-1][0] == PERSON and text.startswith("Sizni ishga oldik")
    assert "https://t.me/namuna_hr_onboarding_bot?start=emp_" in text and calls == ["getMe"]
    code = text.split("start=emp_")[1].split()[0]
    row = Employee.objects.get(hr_profile__legacy_id=f"cand-{cand.id}")
    assert row.invite_token_hash and code not in row.invite_token_hash          # only its hash is kept
    assert Employee.objects.bind(code, 9_000_001, "Jasur")[0] == "bound"        # the Staff page's own binding
    assert rec.deliver_notices() == 0


def test_the_account_interviews_in_russian(written):
    acc = written
    talker = interview.Model(ScriptedLLM([
        talk("question", "Это вакансия продавца-консультанта в Namuna Savdo: короткое собеседование здесь, в чате. "
                         "Продолжим?"),
        talk("language", "Хорошо, давайте по-русски. Какой у вас опыт в продажах?", language="ru")]), "m")
    grader = interview.Model(ScriptedLLM([grade(2)] * 3), "m")
    rec = recruiter.make(acc, model=grader, talk=talker, company="Namuna Savdo")
    chat = Chat(acc, rec, at(11))
    said = chat.say("Здравствуйте, а что за работа?")
    assert said[0].startswith("Это вакансия продавца-консультанта") and "HR Namuna Savdo" in said[0]
    chat.say("да")
    assert chat.last == "Как вас зовут? Имя и фамилию"
    chat.say("Жасур Каримов")
    assert chat.last.startswith("Номер напишите")
    chat.say("901112233")
    assert "про ваш опыт" in acc.sent[-2][1]
    chat.say("Нет")                                                     # mid-interview "нет" is an answer, not a stop
    assert InterviewAnswer.objects.count() == 1 and OutreachContact.objects.filter(declined_at__isnull=False).count() == 0
    chat.say("Давайте на русском")                                     # (already Russian) answered in its words
    assert chat.last == "Хорошо, давайте по-русски. Какой у вас опыт в продажах?" or "?" in chat.last
    chat.say("/stop")                                                   # stops everything
    assert OutreachContact.objects.filter(declined_at__isnull=False).exists()
    assert BotChat.objects.count() == 0 and Candidate.objects.count() == 0 and InterviewSession.objects.count() == 0
    n = len(acc.sent)
    chat.say("салом")                                                   # never written to again
    assert len(acc.sent) == n


def test_a_no_to_the_first_message_stops_and_the_account_says_nothing_more(written):
    acc = written
    rec = recruiter.make(acc, talk=interview.Model(ScriptedLLM([]), "m"))
    chat = Chat(acc, rec, at(11))
    n = len(acc.sent)
    chat.say("Yoʻq, rahmat")
    assert len(acc.sent) == n and Candidate.objects.count() == 0 and CandidateCard.objects.count() == 0
    assert OutreachContact.objects.get().declined_at is not None and BotChat.objects.count() == 0


def test_a_person_who_writes_to_the_account_first_gets_the_conversation(reserve, job):
    """The company account is spam-limited and may not write first (the owner's e2e, 2026-11-18): a person who writes
    «salom» to it themselves gets the same consent, vacancy and questions; a bare "no" from them is not answered and
    not kept; without the recruiter nothing is answered either."""
    acc, _, _ = reserve
    stranger, t = 7700, at(11)

    def say(text: str, rec: Any) -> List[str]:
        nonlocal t
        before = len(acc.sent)
        t += timedelta(minutes=1)
        acc.inbox.append({"user_id": stranger, "username": "yangi_odam", "text": text, "date": t})
        outreach.replies_tick(acc, t - timedelta(minutes=10), rec)
        return [x for peer, x in acc.sent[before:] if peer == stranger]

    acc.inbox = []
    assert say("salom", None) == [] and BotChat.objects.count() == 0     # no recruiter: ignored as before
    acc.inbox = []
    rec = recruiter.make(acc, talk=interview.Model(ScriptedLLM([]), "m"), company="Namuna Savdo")
    assert say("yoʻq", rec) == [] and BotChat.objects.count() == 0       # a bare "no" first: nothing said, nothing kept
    said = say("salom ish bormi", rec)
    assert len(said) == 1 and "Namuna Savdo HR" in said[0] and "faqat HR" in said[0]       # the consent, in words
    assert BotChat.objects.count() == 0 and OutreachContact.objects.filter(first_sent_at__isnull=False).count() == 0
    said = say("ha", rec)
    assert said == ["Hozir Sotuvchi-konsultant kerak. Qiziqmi?"]
    assert BotChat.objects.filter(telegram_user_id=stranger).exists()
    replies = [x for peer, x in acc.sent if peer == stranger]
    assert len(replies) == len(set(replies))                           # every line answered once


def test_the_sourcing_beat_lets_the_conversation_be_answered_between_posts(started, tg_on):
    """A sourcing beat reads every post with the model (8 minutes on the stand, e2e 2026-11-18): the runner's replies
    run between the posts, so a person in the conversation never waits for the whole beat."""
    from hrapp.apps.hr.recruitment.yollash_models import SourceKind, SourcingSource
    from test_yollash import POSTS, FakeAccount, open_vacancy
    open_vacancy()
    SourcingSource.objects.create(kind=SourceKind.TG_CHANNEL, handle="@ish_bor_uz")
    calls: List[int] = []
    out = outreach.telegram_tick(FakeAccount(POSTS), None, between=lambda: calls.append(1))
    assert out["read"] == 2 and len(calls) == 2


def test_a_greeting_alone_gets_the_consent_once_without_the_model(reserve, job):
    """«salom» first: the consent (it begins with its own «Salom!»), not the model's retelling of it before it."""
    acc, _, _ = reserve
    acc.inbox = []
    llm = ScriptedLLM([talk("other", "Salom! Maʼlumotlaringiz saqlanadi. Davom etamizmi?")])  # its old retelling
    rec = recruiter.make(acc, talk=interview.Model(llm, "m"), company="Namuna Savdo")
    acc.inbox.append({"user_id": 7701, "username": "", "text": "salom", "date": at(11, 1)})
    outreach.replies_tick(acc, at(11), rec)
    said = [x for peer, x in acc.sent if peer == 7701]
    assert len(said) == 1 and said[0].startswith("Salom. Bu Namuna Savdo HR") and said[0].count("Salom") == 1
    assert llm.calls == []                                                  # the model was not asked at all
