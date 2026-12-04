"""The first message, the owner's notes of 2026-11-27 on «Salom Jasfrid, Namuna dan yozyapman. Jamoaga IT texnik yordam
mutaxassisi izlayapmiz. Sizga qiziq boʻladimi?» to @jasfrid, whose Telegram name is Jasur Pulatov:

- the name: the card's only when it is a real first name; else the one the person shows on Telegram (read by the
  account just before the send); else none («Assalomu alaykum»). Never their @username, never «(test)»;
- where we saw them, only as the card shows it: hh.uz's resume, a named channel's post, a group's message; nothing for a
  card added by hand;
- the vacancy in one line with its own schedule, and the company's name — never a material's title «Namuna haqida».
"""

from __future__ import annotations

from typing import Any

import pytest

from hrapp.apps.hr.recruitment.models import Candidate, Job, JobStatus
from hrapp.apps.hr.recruitment.yollash import outreach, records
from hrapp.apps.hr.recruitment.yollash_models import (CandidateCard, OutreachMessage, OutreachStatus, SourceKind,
                                                        SourcingSource)

from test_recruitment import _fresh_throttle  # noqa: F401 (an autouse fixture)
from test_yollash import FakeAccount, _company_clock, at, started  # noqa: F401

pytestmark = pytest.mark.django_db


class Profiled(FakeAccount):
    """An account that, like Telegram, says the first name a person shows on their profile."""

    def __init__(self, names: dict) -> None:
        super().__init__({})
        self.names = names
        self.asked = []

    def profile_name(self, peer: Any) -> str:
        self.asked.append(peer)
        return self.names.get(peer, "")


def _job(title: str = "IT texnik yordam mutaxassisi") -> Job:
    return Job.objects.create(title=title, status=JobStatus.ACTIVE,
                              description="<p>Kompyuter va printerlarni sozlash.</p><p>Ish grafigi: 5/2, 09:00–18:00</p>")


def _test_card(username: str = "jasfrid", first: str = "Jasfrid", last: str = "(test)", **kw: Any) -> Candidate:
    base = {"origin": "TELEGRAM", "ref": "", "url": "", "first_name": first, "headline": "IT"}
    c = outreach._reserve_card(**{**base, **kw}, username=username)
    Candidate.objects.filter(id=c.id).update(first_name=first, last_name=last)
    c.refresh_from_db()
    return c


@pytest.mark.parametrize("raw,username,name", [
    ("Jasur Pulatov", "jasfrid", "Jasur"), ("Шахзод", "", "Шахзод"), ("jasur", "", "Jasur"),
    ("Jasfrid (test)", "", ""), ("Jasfrid", "jasfrid", ""), ("Jasfrid", "jasfrid_99", ""), ("Behruz", "behruz_k", "Behruz"), ("xX_pro_99", "", ""),
    ("Test", "", ""), ("Nomzod", "", ""), ("", "", ""), ("🔥Ali", "", "")])
def test_a_name_is_a_first_name_never_a_nickname_or_a_test_label(raw, username, name):
    assert outreach.good_name(raw, username) == name


def test_the_greeting_takes_the_telegram_name_and_drops_the_username(started, monkeypatch):
    monkeypatch.setitem(outreach.COMPANY, "name", "Namuna")
    job = _job()
    cand = _test_card()
    CandidateCard.objects.filter(candidate=cand).update(vacancy=job)
    msg = outreach.draft(cand, None)
    assert "Jasfrid" not in msg.text and "test" not in msg.text.lower() and "jasfrid" not in msg.text.lower()
    assert msg.text.startswith("Assalomu alaykum, Namuna")                      # the draft: no name yet
    outreach.approve([msg.id], None)
    acc = Profiled({"@jasfrid": "Jasur"})
    assert outreach.send_due(acc, at(10)) == "sent"
    sent = acc.sent[0][1]
    assert sent.startswith("Assalomu alaykum Jasur, Namuna") or sent.startswith("Assalomu alaykum Jasur ")
    assert "Jasfrid" not in sent and "(test)" not in sent and acc.asked == ["@jasfrid"]
    assert OutreachMessage.objects.get(id=msg.id).text.startswith("Assalomu alaykum Jasur")   # kept as it went


def test_no_real_name_on_the_profile_greets_without_one(started):
    msg = outreach.draft(_test_card(username="cool_boy_99", first="cool_boy_99", last=""), None)
    outreach.approve([msg.id], None)
    acc = Profiled({"@cool_boy_99": "xX_cool_Xx"})
    assert outreach.send_due(acc, at(10)) == "sent"
    assert acc.sent[0][1].startswith("Assalomu alaykum,") and "cool" not in acc.sent[0][1].lower()


def test_a_real_name_on_the_card_is_kept_and_the_profile_not_asked(started):
    msg = outreach.draft(_test_card(username="behruz_k", first="Behruz", last="Karimov"), None)
    assert msg.text.split(",")[0].endswith("Behruz") or msg.text.startswith("Salom Behruz")
    outreach.approve([msg.id], None)
    acc = Profiled({"@behruz_k": "Boshqa"})
    assert outreach.send_due(acc, at(10)) == "sent" and "Behruz" in acc.sent[0][1] and acc.asked == []


def test_with_name_fixes_only_the_greeting():
    assert outreach.with_name("Salom Jasfrid, Namunadan yozyapman.", "Jasur", drop=["jasfrid"]) == \
        "Salom Jasur, Namunadan yozyapman."
    assert outreach.with_name("Salom Jasfrid, Namunadan yozyapman.", "", drop=["jasfrid"]) == \
        "Assalomu alaykum, Namunadan yozyapman."
    assert outreach.with_name("Здравствуйте, это Namuna.", "Жасур") == "Здравствуйте, Жасур, это Namuna."
    assert outreach.with_name("Salom Behruz, qalesiz?", "Jasur") == "Salom Behruz, qalesiz?"
    assert outreach.with_name("Bizda ish bor.", "Jasur") == "Bizda ish bor."
    assert outreach.with_name("Salom! Bizda ish bor.", "") == "Salom! Bizda ish bor."     # nothing to fix: as written
    assert outreach.with_name("Salom! Bizda ish bor.", "Jasur") == "Salom Jasur! Bizda ish bor."


def test_where_we_saw_them_hh_a_named_channel_a_group_and_nothing_for_a_manual_card(started, monkeypatch):
    monkeypatch.setitem(outreach.COMPANY, "name", "Namuna")
    hh = _test_card(username="hh_person", first="Dilnoza", last="", origin="HH", ref="hh:https://hh.uz/resume/1")
    assert outreach.seen_where(hh.card, "uz") == "hh.uz'dagi rezyumengizni koʻrdik"
    assert "hh.uz'dagi rezyumengizni koʻrdik" in outreach._fixed_first(hh.card, None, "uz", "Namuna")
    assert outreach.seen_where(hh.card, "ru") == "увидели ваше резюме на hh.uz"

    SourcingSource.objects.create(kind=SourceKind.TG_CHANNEL, handle="@ish_bor_tosh", title="Ish bor Toshkent")
    ch = _test_card(username="ch_person", first="Aziz", last="", ref="tg:ish_bor_tosh:5")
    assert outreach.seen_where(ch.card, "uz") == "«Ish bor Toshkent»dagi eʼloningizni koʻrdik"
    grp_src = SourcingSource.objects.create(kind=SourceKind.TG_GROUP, handle="@it_jobs_uz", title="IT Jobs UZ")
    grp = _test_card(username="grp_person", first="Kamola", last="", ref="tg:it_jobs_uz:9")
    records.event("sourcing.lead", candidate=grp, source=grp_src)
    assert outreach.seen_where(grp.card, "uz") == "«IT Jobs UZ» guruhidagi xabaringizni koʻrdik"
    assert outreach.seen_where(grp.card, "ru") == "увидели ваше сообщение в группе «IT Jobs UZ»"

    job = _job()
    manual = _test_card(username="m_person", first="Sardor", last="", origin="MANUAL")
    CandidateCard.objects.filter(candidate=manual).update(vacancy=job)
    manual.card.refresh_from_db()
    assert outreach.seen_where(manual.card, "uz") == ""
    for _ in range(10):
        text = outreach._fixed_first(manual.card, outreach.vacancies.profile(job), "uz", "Namuna")
        low = text.lower()
        assert "koʻrdik" not in low and "eʼlon" not in low and "rezyume" not in low and "koʻrgan" not in low
        assert "IT texnik yordam mutaxassisi" in text and "— grafik 5/2, 09:00–18:00." in text, text
        assert text.startswith("Salom Sardor") or text.startswith("Assalomu alaykum Sardor")
    dm = _test_card(username="dm_person", first="Ali", last="", ref="dm:4455")
    assert outreach.seen_where(dm.card, "uz") == ""                        # they wrote first: nothing invented


def test_the_company_is_its_name_never_a_materials_title(started, monkeypatch):
    for raw in ("Namuna haqida", "Namuna kompaniyasi haqida", "О компании Namuna", "Namuna — о компании", "Namuna"):
        assert outreach._company_word(raw) == "Namuna", raw
    monkeypatch.setitem(outreach.COMPANY, "name", "")
    monkeypatch.setattr(outreach, "company_name", lambda: "")
    monkeypatch.setattr(outreach.materials, "text_of", lambda *a, **k: "Namuna haqida\nKiyim doʻkonlari tarmogʻi")
    msg = outreach.draft(_test_card(username="co_person", first="Ali", last=""), None)
    assert "Namunadan" in msg.text or "Namuna jamoasidan" in msg.text
    assert "haqida" not in msg.text and OutreachMessage.objects.get(id=msg.id).status == OutreachStatus.DRAFT
