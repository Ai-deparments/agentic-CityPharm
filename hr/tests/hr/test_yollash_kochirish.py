"""Another day for the interview, asked by the candidate (recruitment/yollash/kochirish.py, the owner's words 01.12):
the day and the time read by code on the company's clock (Latin and Cyrillic Uzbek, Russian); the assistant asks like a
person whether the day really does not work and which one does, never «передам HR» / «suhbatda kelishamiz»; once the
day is known, the HR person who sent the invitation gets it in the HR bot with «Nomzod aytgan vaqtga qoʻyish»,
«Boshqa kun tanlash», «Onlayn oʻtkazish»; HR's choice reaches the candidate marked «the time changed». The phrases are
the live chat's of 01.12. No network; every name is invented."""

from __future__ import annotations

from datetime import date, time

import pytest

from hrapp.apps.hr.recruitment.yollash import kochirish, taklif, understand
from hrapp.apps.hr.recruitment.yollash.bot import FloodGuard
from hrapp.apps.hr.recruitment.yollash_models import BotChat, InterviewInvite

from test_yollash import FakeTransport, _company_clock, job, say, started  # noqa: F401 (fixtures)
from test_yollash_taklif import (BOSS, NOW, OTHER_HR, FakeApi, HrBot, arg_of, args, branch, ctx,  # noqa: F401
                                 interviewed)

pytestmark = pytest.mark.django_db
TODAY = NOW.date()                                   # Friday 27.11.2026


@pytest.fixture(autouse=True)
def _clock(monkeypatch, settings, tmp_path):
    settings.HR_FILES_DIR = str(tmp_path / "hr-files")
    monkeypatch.setattr(taklif, "_now", lambda: NOW)
    monkeypatch.setattr(FloodGuard, "PER_MINUTE", 100)                  # a whole talk in one test second


def invited(job, branch, t: FakeTransport, day: str = "20261129", at: str = "1100"):
    """A candidate invited (by the owner, through the HR bot) to the branch on `day` at `at`: the invitation SENT."""
    bot, cand = interviewed(job, t)
    hr = HrBot()
    taklif.tell_pending(hr, FakeApi())
    invite = InterviewInvite.objects.get()
    taklif.press(ctx(BOSS, f"{invite.id}.i"))
    taklif.press(ctx(BOSS, f"{invite.id}.o.{branch['office'].id}"))
    taklif.press(ctx(BOSS, f"{invite.id}.h.{branch['host'].id}"))
    taklif.press(ctx(BOSS, f"{invite.id}.d.{day}"))
    taklif.press(ctx(BOSS, f"{invite.id}.t.{at}"))
    taklif.press(ctx(BOSS, f"{invite.id}.ok"))
    assert bot.deliver_notices() == 1
    taklif.tell_pending(hr, FakeApi())                                  # «yetib bordi» to the owner
    return bot, cand, hr


# ------------------------------------------------------------------ the day and the time, read by code

@pytest.mark.parametrize("text, wanted, refused, at", [
    ("ertaga borsam bo'ladimi indinga vaqtim yo'qdi", [date(2026, 11, 28)], [date(2026, 11, 29)], None),
    ("эртага борсам бўладими индинга вақтим йўқди", [date(2026, 11, 28)], [date(2026, 11, 29)], None),
    ("Ertaga qulay", [date(2026, 11, 28)], [], None),
    ("Не смогу послезавтра, можно завтра в 15:00?", [date(2026, 11, 28)], [date(2026, 11, 29)], time(15, 0)),
    ("можно в четверг?", [date(2026, 12, 3)], [], None),
    ("payshanba soat 14:30 boʻshman", [date(2026, 12, 3)], [], time(14, 30)),
    ("3-dekabr qulay emas, 4-dekabr soat 11 da kelaman", [date(2026, 12, 4)], [date(2026, 12, 3)], time(11, 0)),
    ("03.12 band man", [], [date(2026, 12, 3)], None),
    ("Завтра удобно, часов в 4", [date(2026, 11, 28)], [], time(16, 0)),
])
def test_the_day_and_the_time_are_read_by_code_on_the_company_clock(text, wanted, refused, at):
    w = understand.when(text, TODAY)
    assert w.wanted == wanted and w.refused == refused and w.at == at
    assert understand.moving(text, TODAY)


@pytest.mark.parametrize("text", ["ertaga suhbat boʻladimi?", "Salom, javob qachon boʻladi?", "Rahmat", "Ha",
                                  "Ikki yil sotuvchi boʻldim"])
def test_what_is_no_move_is_not_read_as_one(text):
    assert not understand.moving(text, TODAY)


def test_before_any_invitation_the_day_they_start_work_is_no_move():
    assert understand.moving("Dushanbadan ishga chiqa olaman", TODAY)                 # after an invitation: read
    assert not understand.moving("Dushanbadan ishga chiqa olaman", TODAY, strict=True)
    assert understand.moving("Men faqat payshanba kela olaman", TODAY, strict=True)
    assert understand.moving("Можно в четверг на собеседование?", TODAY, strict=True)


def test_can_come_after_all_and_no():
    assert understand.can_come("Boʻladi, kelaman") and understand.can_come("Ладно, приду")
    assert not understand.can_come("Yo qulaymad") and understand.refusing("Yo qulaymad")
    assert understand.refusing("Qulaymas") and understand.refusing("нет, никак")


# ------------------------------------------------------------------ the conversation, then HR

def test_after_the_invitation_the_live_chat_of_01_12_reaches_hr_with_its_buttons(job, started, branch):
    t = FakeTransport()
    bot, cand, hr = invited(job, branch, t)                               # invited for 29-noyabr (indinga), 11:00
    say(bot, "ertaga borsam bo'ladimi indinga vaqtim yo'qdi")
    assert t.last == "Voy, indinga soat 11:00 umuman boʻlmaydimi?"     # a person's question, not «HRga aytaman»
    assert not InterviewInvite.objects.filter(status="MOVE").exists()   # nothing to HR yet
    say(bot, "Yo qulaymad")
    assert t.last == "Mayli, ertaga boʻyicha qarab koʻraman, vaqtini shu yerga yozaman"
    moved = InterviewInvite.objects.get(status="MOVE")
    assert moved.wish_day == date(2026, 11, 28) and moved.wish_at is None
    assert "indinga vaqtim" in moved.wish_note and moved.by_telegram_id == BOSS
    say(bot, "Ertaga qulay")                                            # the live chat's third line: no repeat
    first = t.last
    say(bot, "Xoʻp")
    assert t.last != first and "sekinroq" not in t.last + first
    for line in [m["text"] for m in t.sent[-4:]]:
        assert not kochirish.HANDS_OFF.search(line), line

    told = len(hr.told)
    assert taklif.tell_pending(hr, FakeApi()) == 1                      # only the HR person who sent it
    tid, text, buttons = hr.told[told]
    assert tid == BOSS and len(hr.told) == told + 1
    assert "Aziza Karimova suhbat kunini oʻzgartirishni soʻrayapti." in text
    assert "29-noyabr" in text and "11:00" in text and "Chilonzor filiali" in text
    assert "Soʻragan kuni: 28-noyabr, shanba (vaqtini aytmadi)" in text
    assert [b["text"] for row in buttons for b in row] == ["Nomzod aytgan vaqtga qoʻyish", "Boshqa kun tanlash",
                                                           "Onlayn oʻtkazish"]
    for secret in ("998", "aziza_k"):
        assert secret not in text
    assert taklif.tell_pending(hr, FakeApi()) == 0                       # told once

    # «Nomzod aytgan vaqtga qoʻyish»: no time was said → straight to the times of that day
    out = taklif.press(ctx(BOSS, arg_of({"buttons": buttons}, "m")))
    assert "28-noyabr" in out["text"] and "Nomzod soʻragan: 28-noyabr, shanba" in out["text"]
    assert any(a.endswith(".t.1400") for a in args(out))
    out = taklif.press(ctx(BOSS, f"{moved.id}.t.1400"))
    assert out["text"].startswith("Nomzodga yuborilsinmi?") and "28-noyabr, shanba, soat 14:00" in out["text"]
    taklif.press(ctx(BOSS, f"{moved.id}.ok"))
    assert bot.deliver_notices() == 1
    intro = next(m["text"] for m in reversed(t.sent) if "suhbatga taklif" in m["text"])
    assert intro.startswith("Suhbat vaqti oʻzgardi.") and "28-noyabr, shanba, soat 14:00" in intro
    moved.refresh_from_db()
    assert moved.status == "SENT"
    assert "move" not in (BotChat.objects.get(candidate=cand).data or {})   # the talk about the move is over
    say(bot, "Rahmat")
    assert t.last == "Suhbat 28-noyabr, shanba, soat 14:00da, Chilonzor filiali. Kutamiz"


def test_ertaga_qulay_in_cyrillic_after_the_day_question_and_another_hr_person_when_the_sender_lost_rights(
        job, started, branch, monkeypatch):
    t = FakeTransport()
    bot, cand, hr = invited(job, branch, t)
    say(bot, "Индинга вақтим йўқ")
    assert t.last == "Voy, indinga soat 11:00 umuman boʻlmaydimi? Boʻlmasa qaysi kun sizga qulay?"
    say(bot, "Эртага қулай")
    assert InterviewInvite.objects.get(status="MOVE").wish_day == date(2026, 11, 28)
    from test_yollash_taklif import PEOPLE
    monkeypatch.setitem(PEOPLE, BOSS, {"name": "Dilnoza", "language": "uz"})    # no longer may decide
    assert taklif.tell_pending(hr, FakeApi()) == 1
    tid, text, buttons = hr.told[-1]
    assert tid == OTHER_HR and text.startswith("Aziza Karimova просит перенести собеседование.")
    assert "Просит: 28 ноября, суббота (время не назвал)" in text


def test_they_can_come_after_all_and_nothing_goes_to_hr(job, started, branch):
    t = FakeTransport()
    bot, _, hr = invited(job, branch, t)
    say(bot, "indinga vaqtim yoʻq, ertaga boʻladimi?")
    say(bot, "Boʻladi, kelaman")
    assert t.last == "Yaxshi, unda indinga soat 11:00da kutamiz"
    assert not InterviewInvite.objects.filter(status="MOVE").exists()
    assert taklif.tell_pending(hr, FakeApi()) == 0


def test_a_day_and_time_said_at_once_before_any_invitation(job, started, branch):
    t = FakeTransport()
    bot, cand = interviewed(job, t)
    say(bot, "Men faqat payshanba soat 15:00 da kela olaman, boshqa kuni ishdaman")
    assert t.last == "Mayli, 3-dekabr soat 15:00 boʻyicha qarab koʻraman, shu yerga yozaman"
    row = InterviewInvite.objects.get()
    assert row.status == "MOVE" and row.wish_day == date(2026, 12, 3) and row.wish_at == time(15, 0)
    hr = HrBot()
    assert taklif.tell_pending(hr, FakeApi()) == 2                       # nobody sent one yet: everyone who may
    text, buttons = hr.to(BOSS)[0][1], hr.to(BOSS)[0][2]
    assert "Soʻragan vaqti: 3-dekabr, payshanba, soat 15:00" in text
    assert [b["text"] for row in buttons for b in row][-1] == "Muloyim rad etish"
    out = taklif.press(ctx(BOSS, f"{row.id}.m"))                         # where and who first, then its time is set
    assert "qaysi filialga" in out["text"]
    taklif.press(ctx(BOSS, f"{row.id}.o.{branch['office'].id}"))
    out = taklif.press(ctx(BOSS, f"{row.id}.h.{branch['host'].id}"))
    assert out["text"].startswith("Nomzodga yuborilsinmi?") and "3-dekabr, payshanba, soat 15:00" in out["text"]
    say(bot, "Qachon boʻladi?")
    assert "3-dekabr" in t.last or "payshanba" in t.last


def test_the_model_reply_that_hands_it_over_is_never_sent(job, started, branch):
    assert kochirish.HANDS_OFF.search("Xoʻp, vaqtni suhbatda kelishamiz")
    assert kochirish.HANDS_OFF.search("Хорошо, передам HR")
    assert kochirish.HANDS_OFF.search("Вам сообщат")
    assert not kochirish.HANDS_OFF.search("Xoʻp, ertaga boʻyicha qarab koʻraman, vaqtini shu yerga yozaman")
