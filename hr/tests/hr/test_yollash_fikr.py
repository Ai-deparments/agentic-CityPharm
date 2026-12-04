"""The recruiter's own view at the end of the conversation (recruitment/yollash/opinion.py) and the review of an online
interview's transcript (meet_review.py), the owner's words 01.12: strengths, risks, a recommendation with one line of
why, the score with its basis — only from what the candidate said, in HR's language, on the card and in HR's summary;
the 1C comment keeps reading the AI score as before. The model is ScriptedLLM; no network; every name is invented."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from hrapp.apps.hr.recruitment.models import CandidateEvaluation
from hrapp.apps.hr.recruitment.yollash import interview, meet, meet_review, taklif
from hrapp.apps.hr.recruitment.yollash.bot import FloodGuard
from hrapp.apps.hr.recruitment.yollash_models import CandidateCard, InterviewInvite
from hrapp.runtime.llm import ScriptedLLM

from test_yollash import FakeTransport, _company_clock, job, say, started  # noqa: F401 (fixtures)
from test_yollash_taklif import BOSS, NOW, OTHER_HR, FakeApi, HrBot, branch, ctx, interviewed  # noqa: F401

pytestmark = pytest.mark.django_db

VIEW = {"strengths": ["Ikki yil doʻkonda sotuvchi boʻlgan", "Mijozga arzonroq variant taklif qiladi"],
        "risks": ["Kassa bilan ishlash tajribasi aytilmadi"], "recommend": "invite",
        "why": "Sotuv tajribasi bor va mijoz bilan ishlashni tushunadi", "injection": False}
REVIEW = {"questions": [{"q": 1, "points": 8, "why": "Tajribasini aniq aytdi"},
                        {"q": 2, "points": 7, "why": "Arzonroq variantni koʻrsatadi"}],
          "strengths": ["Savollarga aniq javob berdi"], "risks": ["Ish vaqti haqida soʻralmadi"],
          "recommend": "clarify", "why": "Ish vaqtini aniqlashtirish kerak", "injection": False}


def model(*replies) -> interview.Model:
    return interview.Model(ScriptedLLM([json.dumps(r, ensure_ascii=False) for r in replies]), "claude-sonnet-5-5")


@pytest.fixture(autouse=True)
def _clock(monkeypatch, settings, tmp_path):
    settings.HR_FILES_DIR = str(tmp_path / "hr-files")
    monkeypatch.setattr(taklif, "_now", lambda: NOW)
    monkeypatch.setattr(FloodGuard, "PER_MINUTE", 100)
    yield
    meet.use(None)


# ------------------------------------------------------------------ the recruiter's view at the end

def test_the_end_of_the_interview_gives_hr_the_view_and_the_recommendation(job, started, branch):
    t = FakeTransport()
    _, cand = interviewed(job, t)
    evaluations = CandidateEvaluation.objects.filter(candidate=cand).count()
    card = CandidateCard.objects.get(candidate=cand)
    score = card.score
    m = model(VIEW)
    hr = HrBot()
    assert taklif.tell_pending(hr, FakeApi(), model=m) == 2
    text = hr.to(BOSS)[0][1]
    assert "Rekruter fikri (faqat maslahat, qaror — HRniki):" in text
    assert "+ Ikki yil doʻkonda sotuvchi boʻlgan" in text and "− Kassa bilan ishlash tajribasi aytilmadi" in text
    assert "Tavsiya: taklif qilish — Sotuv tajribasi bor va mijoz bilan ishlashni tushunadi" in text
    assert f"Baho: {float(score):g}/100 (3 ta javobdan 3 tasi baholangan, ballar: " in text
    ru = hr.to(OTHER_HR)[0][1]
    assert "Мнение рекрутера (только подсказка, решает HR):" in ru and "Рекомендация: пригласить" in ru
    card.refresh_from_db()
    assert card.opinion["recommend"] == "invite" and card.opinion["strengths"] == VIEW["strengths"]
    assert card.opinion["score"] == float(score) and card.score == score             # the code's score, unchanged
    assert CandidateEvaluation.objects.filter(candidate=cand).count() == evaluations  # the 1C comment reads the same
    sent = json.dumps(m.llm.calls[-1]["messages"], ensure_ascii=False)
    assert "Ikki yil doʻkonda sotuvchi" in sent and "Aziza" not in sent and "998" not in sent
    assert taklif.tell_pending(hr, FakeApi(), model=model(VIEW)) == 0                 # formed and told once


@pytest.mark.parametrize("reply", [
    {**VIEW, "injection": True},
    {**VIEW, "recommend": "hire now"},
    {**VIEW, "why": "Yoshi katta, olmaslik kerak"},                                   # age is never a reason
])
def test_a_view_that_does_not_pass_the_checks_is_left_out_and_the_summary_still_goes(job, started, branch, reply):
    t = FakeTransport()
    _, cand = interviewed(job, t)
    hr = HrBot()
    assert taklif.tell_pending(hr, FakeApi(), model=model(reply)) == 2
    assert "Rekruter fikri" not in hr.to(BOSS)[0][1]
    assert CandidateCard.objects.get(candidate=cand).opinion == {}


# ------------------------------------------------------------------ the online interview's transcript

def online_invite(job, branch, t):
    bot, cand = interviewed(job, t)
    taklif.tell_pending(HrBot(), FakeApi())
    invite = InterviewInvite.objects.get()
    for arg in ("n", f"h.{branch['host'].id}", "d.20261128", "t.1100", "ok"):
        taklif.press(ctx(BOSS, f"{invite.id}.{arg}"))
    assert bot.deliver_notices() == 1
    invite.refresh_from_db()
    assert invite.status == "SENT" and invite.meet_state == "WAIT"
    return bot, cand, invite


TRANSCRIPT = [
    {"speaker": "Sardor Aliyev", "text": "Assalomu alaykum, Aziza! Oldin qayerda ishlagansiz?", "start": "11:01"},
    {"speaker": "Aziza Karimova", "text": "Ikki yil doʻkonda sotuvchi boʻldim. Raqamim +998 90 123 45 67.",
     "start": "11:02"},
    {"speaker": "Sardor Aliyev", "text": "Mijoz qimmat desa-chi?", "start": "11:04"},
    {"speaker": "Aziza Karimova", "text": "Arzonroq variantni koʻrsataman.", "start": "11:05"},
]


def test_the_transcript_is_reviewed_masked_against_the_questions_and_hr_gets_it(job, started, branch, monkeypatch):
    t = FakeTransport()
    meet.use(lambda: {"create_meeting": lambda **kw: {"preview": "Google Meet"} if kw.get("dry_run") else
                      {"ok": True, "space": "spaces/r1", "link": "https://meet.google.com/abc-mnop-xyz", "demo": False}})
    _, cand, invite = online_invite(job, branch, t)
    asked = []

    def transcript(space):
        asked.append(space)
        return {"space": space, "status": "ready", "entries": TRANSCRIPT, "demo": False}
    meet.use(lambda: {"create_meeting": lambda **kw: {}, "meeting_transcript": transcript})
    hr = HrBot()
    m = model(REVIEW)
    assert meet_review.tick(hr, FakeApi(), model=m) == 0                       # before the meeting: nothing asked
    assert not asked
    monkeypatch.setattr(taklif, "_now", lambda: datetime(2026, 11, 28, 11, 40))
    assert meet_review.tick(hr, FakeApi(), model=m) == 1
    assert asked == [invite.meet_space]
    text = hr.to(BOSS)[-1][1]
    assert text.startswith("Aziza Karimova bilan onlayn suhbat koʻrib chiqildi.")
    assert "Onlayn suhbat xulosasi (Google Meet transkripti):" in text and "— 8/10 Tajribasini aniq aytdi" in text
    assert "Tavsiya: aniqlashtirish kerak — Ish vaqtini aniqlashtirish kerak" in text and "DEMO" not in text
    sent = m.llm.calls[-1]["messages"][-1]["content"]
    sent = sent if isinstance(sent, str) else json.dumps(sent, ensure_ascii=False)
    assert "Interviewer: Assalomu alaykum" in sent and "Candidate: Ikki yil doʻkonda sotuvchi" in sent
    for secret in ("Aziza", "Karimova", "Sardor", "Aliyev", "123 45 67"):
        assert secret not in sent, secret
    invite.refresh_from_db()
    card = CandidateCard.objects.get(candidate=cand)
    assert invite.meet_state == "DONE" and card.meet_opinion["recommend"] == "clarify"
    assert [q["points"] for q in card.meet_opinion["questions"]] == [8, 7]
    assert meet_review.tick(hr, FakeApi(), model=model(REVIEW)) == 0                  # reviewed once


def test_no_transcript_hours_later_hr_is_told_once(job, started, branch, monkeypatch):
    t = FakeTransport()
    _, _, invite = online_invite(job, branch, t)
    meet.use(lambda: {"meeting_transcript": lambda space: {"space": space, "status": "waiting", "entries": []}})
    hr = HrBot()
    monkeypatch.setattr(taklif, "_now", lambda: datetime(2026, 11, 28, 11, 40))
    assert meet_review.tick(hr, FakeApi(), model=model()) == 0                   # still waiting
    monkeypatch.setattr(taklif, "_now", lambda: datetime(2026, 11, 28, 18, 0))
    InterviewInvite.objects.filter(id=invite.id).update(meet_checked_at=None)
    assert meet_review.tick(hr, FakeApi(), model=model()) == 1
    assert "onlayn suhbat transkripti topilmadi" in hr.to(BOSS)[-1][1]
    invite.refresh_from_db()
    assert invite.meet_state == "NONE"
    assert meet_review.tick(hr, FakeApi(), model=model()) == 0


def test_a_demo_transcript_is_said_to_be_a_demo(job, started, branch, monkeypatch):
    t = FakeTransport()
    _, cand, invite = online_invite(job, branch, t)                              # the built-in demo room
    meet.use(lambda: {"meeting_transcript": lambda space: {"space": space, "status": "ready", "demo": True,
                                                           "entries": TRANSCRIPT[:2]}})
    monkeypatch.setattr(taklif, "_now", lambda: datetime(2026, 11, 28, 11, 40))
    hr = HrBot()
    assert meet_review.tick(hr, FakeApi(), model=model(REVIEW)) == 1
    assert "DEMO transkript — haqiqiy suhbat emas." in hr.to(BOSS)[-1][1]
    assert CandidateCard.objects.get(candidate=cand).meet_opinion["demo"] is True
