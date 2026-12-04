"""Incoming candidates go to the recruiter's own chat, not the bot, and the recruiter's Telegram folders follow the card
(the owner, 2026-11-19).

1. A stranger who writes «vakansiya bo'yicha» to the recruiter's account gets a card at once (origin TELEGRAM, in
   «Yangi») and the same conversation (the consent first); a «yoʻq» to the consent takes the card away; adverts, links,
   the owner's contacts and Telegram's scam marks are never answered and never kept. The link candidates are given is
   t.me/<the account's own username>, read from the account; the bot (the spare door) points there at its end.
2. The account's folders Yangi / Suhbat / Rezerv / Nomzodlar / Xodimlar / Rad: a chat is moved when its card's status
   changes; a second run writes nothing; the owner's own folders are never touched; at most 10 folders and 100 chats a
   folder (the newest kept). A fake account, never a live Telegram. Every name is invented."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, List

import pytest

from hrapp.apps.hr.recruitment.models import Candidate, StageKind
from hrapp.apps.hr.recruitment.yollash import interview, outreach, papkalar, recruiter, records
from hrapp.apps.hr.recruitment.yollash_models import (BotChat, CandidateCard, Decision, InterviewSession, Origin,
                                                        RecruitingEvent)
from hrapp.runtime.llm import ScriptedLLM

from test_yollash import FakeAccount, at, job, started  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _old_steps(monkeypatch):
    """These tests pin the step-by-step conversation (consent form, then vacancy, name, phone) with a talking model;
    since 2026-11-19 the model leads everything before the interview (led.py, tests/hr/test_yollash_led.py). They keep
    covering the steps, which still run without a talking model."""
    from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot
    monkeypatch.setattr(CandidateBot, "LED", False)

STRANGER = 8800


class FolderAccount(FakeAccount):
    """The fake account with Telegram's folders: the owner's own «Ish» (id 2) is there from the start."""

    def __init__(self) -> None:
        super().__init__({})
        self.filters: Dict[int, Dict[str, Any]] = {2: {"id": 2, "title": "Ish", "peers": [1, 2, 3]}}
        self.writes: List[tuple] = []
        self.name = "namuna_hr_rekruter"

    def username(self) -> str:
        return self.name

    def folders(self) -> List[Dict[str, Any]]:
        return [dict(f, peers=list(f["peers"])) for f in self.filters.values()]

    def save_folder(self, folder_id: int, title: str, user_ids: List[int], emoticon: str = "") -> None:
        assert len(user_ids) <= papkalar.MAX_PEERS and user_ids
        self.filters[folder_id] = {"id": folder_id, "title": title, "peers": list(user_ids)}
        self.writes.append(("save", folder_id, title))

    def drop_folder(self, folder_id: int) -> None:
        self.filters.pop(folder_id, None)
        self.writes.append(("drop", folder_id))

    def ours(self) -> Dict[str, List[int]]:
        return {f["title"]: f["peers"] for f in self.filters.values() if f["id"] != 2}


def chat_with(acc: FolderAccount, rec: Any, uid: int = STRANGER, **who: Any):
    t = [at(11)]

    def say(text: str) -> List[str]:
        before = len(acc.sent)
        t[0] += timedelta(minutes=1)
        acc.inbox = [{"user_id": uid, "username": "yangi_nomzod", "name": "Dilnoza", "text": text, "date": t[0], **who}]
        outreach.replies_tick(acc, t[0] - timedelta(minutes=10), rec)
        return [x for peer, x in acc.sent[before:] if peer == uid]
    return say


def make_rec(acc: FolderAccount) -> Any:
    return recruiter.make(acc, talk=interview.Model(ScriptedLLM([]), "m"), company="Namuna Savdo")


# ------------------------------------------------------------------ 1. incoming: the recruiter's own chat

def test_a_stranger_writing_about_a_vacancy_gets_a_card_and_an_answer(started, job):
    acc = FolderAccount()
    say = chat_with(acc, make_rec(acc))
    said = say("Assalomu alaykum, vakansiya bo'yicha yozyapman")
    assert len(said) == 1 and "Namuna Savdo HR" in said[0]                   # the consent, in words
    card = CandidateCard.objects.get(telegram_user_id=STRANGER)
    assert card.origin == Origin.TELEGRAM and card.external_ref == f"dm:{STRANGER}" and card.consent_at is None
    assert card.candidate.job_id is None and card.candidate.first_name == "Dilnoza"
    assert card.summary == "Lichkaga oʻzi yozdi (vakansiya boʻyicha)"                   # never their words
    assert papkalar.status(card) == "yangi"
    assert RecruitingEvent.objects.filter(kind="inbound.dm").count() == 1
    said = say("ha")
    assert said == ["Hozir Sotuvchi-konsultant kerak. Qiziqmi?"]
    card.refresh_from_db()
    assert papkalar.status(card) == "suhbat"
    for word in ("ha", "Dilnoza Karimova"):
        say(word)
    assert CandidateCard.objects.filter(telegram_user_id=STRANGER).count() == 1          # the same card, never a second


def test_a_no_to_the_consent_takes_the_card_away(started, job):
    acc = FolderAccount()
    say = chat_with(acc, make_rec(acc))
    say("ishga olasizlarmi? vakansiya bormi")
    assert CandidateCard.objects.filter(telegram_user_id=STRANGER).exists()
    said = say("yoʻq")
    assert said and not CandidateCard.objects.filter(telegram_user_id=STRANGER).exists()
    assert BotChat.objects.count() == 0


@pytest.mark.parametrize("text, who", [
    ("Kanalimizga obuna boʻling! https://t.me/super_kanal", {}),
    ("Реклама в вашем канале, сотрудничество?", {}),
    ("vakansiya bo'yicha", {"contact": True}),                   # the owner's own contact: theirs, not a candidate
    ("vakansiya bo'yicha", {"spam": True}),                      # Telegram's scam / fake mark
])
def test_adverts_links_and_the_owners_contacts_are_left_alone(started, job, text, who):
    acc = FolderAccount()
    say = chat_with(acc, make_rec(acc), **who)
    assert say(text) == []
    assert not CandidateCard.objects.exists() and BotChat.objects.count() == 0


def test_a_plain_greeting_gets_the_consent_but_no_card(started, job):
    acc = FolderAccount()
    say = chat_with(acc, make_rec(acc))
    said = say("salom")
    assert len(said) == 1 and not CandidateCard.objects.exists()           # nothing kept before a word about work


def test_the_link_is_the_recruiters_own_chat_read_from_the_account(started, job):
    from test_yollash import UID, FakeTransport, say as bot_say
    from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot
    assert recruiter.link() == ""                                      # not read yet: no link is ever made up
    acc = FolderAccount()
    assert recruiter.remember_username(acc) == "namuna_hr_rekruter"
    assert recruiter.link() == "https://t.me/namuna_hr_rekruter"
    acc.name = "bad name!"
    assert recruiter.remember_username(acc) == ""
    assert recruiter.link() == "https://t.me/namuna_hr_rekruter"          # a bad read never replaces a good one
    from hrapp.apps.hr.recruitment.yollash import cards
    assert cards.settings_out()["recruiterLink"] == "https://t.me/namuna_hr_rekruter"
    # the bot is the spare door: its "we will write" points to the recruiter's chat; the account's own does not
    bot = CandidateBot(FakeTransport())
    assert "https://t.me/namuna_hr_rekruter" in bot._waiting("uz") and "namuna_hr_bot" not in bot._waiting("uz")
    assert "t.me" not in make_rec(acc)._waiting("ru")


# ------------------------------------------------------------------ 2. folders by status

def card_for(uid: int, *, ref: str = "", job_=None, decision: str = "", stage_kind: str = "") -> CandidateCard:
    from hrapp.apps.hr.recruitment.services import today
    from hrapp.apps.hr.recruitment.models import RecruitmentStage
    stage = records.applied_stage()
    if stage_kind:
        stage = RecruitmentStage.objects.filter(kind=stage_kind).first() or stage
    cand = Candidate.objects.create(first_name="Nomzod", last_name="", applied_at=today(), stage=stage, job=job_)
    return CandidateCard.objects.create(candidate=cand, origin=Origin.TELEGRAM, telegram_user_id=uid,
                                        external_ref=ref or f"dm:{uid}", decision=decision)


def test_each_status_has_its_folder_and_a_move_takes_the_chat_out_of_the_old_one(started, job):
    acc = FolderAccount()
    new = card_for(101)
    talking = card_for(102)
    BotChat.objects.create(telegram_user_id=102, chat_id=102, consent_at=records.now(), state="ASK_JOB")
    done = card_for(103, job_=job)
    InterviewSession.objects.create(candidate=done.candidate, job=job, status="DONE", started_at=records.now())
    card_for(104, job_=job, decision=Decision.HIRED)
    card_for(105, job_=job, decision=Decision.REJECTED)
    reserve = card_for(106)
    BotChat.objects.create(telegram_user_id=106, chat_id=106, consent_at=records.now(), state="DONE")
    card_for(107, ref="tg:ish_bor_uz:9")                     # found in a channel, never written to: no chat, no folder
    papkalar.sync(acc)
    assert acc.ours() == {"Yangi": [101], "Suhbat": [102], "Rezerv": [106], "Nomzodlar": [103], "Xodimlar": [104],
                          "Rad": [105]}
    assert acc.filters[2] == {"id": 2, "title": "Ish", "peers": [1, 2, 3]}          # the owner's folder untouched
    assert 2 not in records.settings().tg_folders.values()

    writes = len(acc.writes)
    assert papkalar.sync(acc) == {"written": [], "deleted": [], "full": [], "overflow": {}}   # idempotent
    assert len(acc.writes) == writes

    CandidateCard.objects.filter(id=new.id).update(decision=Decision.REJECTED)       # HR: no
    papkalar.sync(acc)
    ours = acc.ours()
    assert "Yangi" not in ours and sorted(ours["Rad"]) == [101, 105]                        # out of the old, into the new
    assert sorted(sum(ours.values(), [])) == [101, 102, 103, 104, 105, 106]          # one chat, one folder
    assert reserve and talking


def test_a_status_change_pokes_the_sync(started, job):
    papkalar.watch()
    papkalar.poked()
    card = card_for(201)
    assert papkalar.poked() and not papkalar.poked()
    CandidateCard.objects.filter(id=card.id)                                         # a read pokes nothing
    assert not papkalar.poked()
    card.decision = Decision.HIRED
    card.save()
    assert papkalar.poked()


def test_ten_folders_at_most_and_a_hundred_chats_a_folder(started, job):
    acc = FolderAccount()
    for i in range(3, 11):                                    # the owner has 9 folders: room for one more only
        acc.filters[i] = {"id": i, "title": f"Mine {i}", "peers": [i]}
    for uid in range(1000, 1105):
        card_for(uid)
    card_for(2000, job_=job, decision=Decision.HIRED)
    out = papkalar.sync(acc)
    assert out["written"] == ["yangi"] and out["full"] == ["xodim"] and out["overflow"] == {"yangi": 5}
    assert len(acc.ours()["Yangi"]) == 100 and 1104 in acc.ours()["Yangi"] and 1000 not in acc.ours()["Yangi"]
    assert len(acc.filters) == 10
    assert {e.kind for e in RecruitingEvent.objects.all()} >= {"tg_folders.full", "tg_folders.overflow"}
    for i in range(3, 11):
        assert acc.filters[i]["title"] == f"Mine {i}"                               # never touched


def test_an_empty_folder_of_ours_goes_and_a_folder_with_our_title_is_adopted(started, job):
    acc = FolderAccount()
    acc.filters[7] = {"id": 7, "title": "Xodimlar", "peers": [5]}                  # made earlier, its id lost
    card_for(301, job_=job, decision=Decision.HIRED)
    papkalar.sync(acc)
    assert acc.filters[7]["peers"] == [301] and records.settings().tg_folders["xodim"] == 7
    CandidateCard.objects.filter(telegram_user_id=301).delete()
    papkalar.sync(acc)
    assert 7 not in acc.filters and "xodim" not in records.settings().tg_folders
    assert acc.filters[2]["peers"] == [1, 2, 3]


def test_a_hire_on_the_stage_counts_like_the_decision(started, job):
    acc = FolderAccount()
    card_for(401, job_=job, stage_kind=StageKind.HIRED)
    papkalar.sync(acc)
    assert acc.ours() == {"Xodimlar": [401]}
