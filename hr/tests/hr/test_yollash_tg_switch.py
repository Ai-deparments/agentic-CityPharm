"""The recruiter's Telegram search behind one HR switch (the owner, 2026-11-30: «пусть рекрутер не будет искать с тг групп
кандидатов на резерв, только с headhunter, но поиск с тг групп тоже оставь только вкл/выкл» — Telegram groups gave junk
cards that reached 1C). Off by default and after the migration: no group is found (discover_tick), joined, read or turned
into a reserve card (telegram_tick), on any road — the functions themselves and the runtime's beat; hh searches in
both states; people who write to the recruiter themselves and the messages to people already found go on. The switch
is in the settings API with who switched it and when. Every name is invented."""

from __future__ import annotations

import contextlib
from datetime import timedelta
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from hrapp.apps.hr.recruitment.yollash import discover, interview, outreach, papkalar, records, recruiter, runner
from hrapp.apps.hr.recruitment.yollash_models import (BotChat, CandidateCard, Origin, OutreachMessage, OutreachStatus,
                                                        RecruitingEvent, RecruitingSettings, SourceKind, SourcingSource)
from hrapp.apps.operations.models import AuditEntry
from hrapp.runtime.llm import ScriptedLLM

from test_recruitment import _fresh_throttle, account, browser, get, post  # noqa: F401 (an autouse fixture)
from test_yollash import POSTS, READ, FakeAccount, _company_clock, at, open_vacancy, started, tg_search  # noqa: F401

pytestmark = pytest.mark.django_db

RESUMES = {"items": [{"title": "Sotuvchi-kassir", "url": "https://hh.uz/resume/71", "city": "Toshkent"}]}


class SpyAccount(FakeAccount):
    """The company account, counting every Telegram search road: searching chats, joining, reading posts."""

    def __init__(self) -> None:
        super().__init__(POSTS)
        self.searched: List[str] = []
        self.read: List[str] = []

    def search_chats(self, query: str, limit: int = 20) -> List[Dict[str, Any]]:
        self.searched.append(query)
        return [{"username": "sotuvchi_ishlari", "title": "Sotuvchi-kassir ishlari Toshkent", "members": 900}]

    def posts(self, handle: str, after_id: int, limit: int = 50) -> List[Dict[str, Any]]:
        self.read.append(handle)
        return super().posts(handle, after_id, limit)


def _source() -> SourcingSource:
    return SourcingSource.objects.create(kind=SourceKind.TG_CHANNEL, handle="@ish_bor_uz")


# ------------------------------------------------------------------ off by default

def test_the_telegram_search_is_off_for_a_new_company():
    assert RecruitingSettings._meta.get_field("tg_search_on").default is False
    s = records.settings()
    assert s.tg_search_on is False and records.tg_search_on() is False
    assert s.tg_search_changed_by_id is None and s.tg_search_changed_at is None


# ------------------------------------------------------------------ off: no road searches Telegram

def test_off_discovery_never_searches_telegram(started):
    open_vacancy()
    acc = SpyAccount()
    out = discover.discover_tick(acc)
    assert out == {"asked": 0, "added": 0, "off": discover.TG_OFF}
    assert acc.searched == [] and SourcingSource.objects.count() == 0


def test_off_no_group_is_joined_or_read_and_no_card_is_made(started):
    open_vacancy()
    src = _source()
    acc = SpyAccount()
    llm = ScriptedLLM([READ])
    out = outreach.telegram_tick(acc, interview.Model(llm, "m"))
    assert out == {"read": 0, "leads": 0, "joined": 0, "off": outreach.TG_OFF}
    assert acc.joined == [] and acc.read == [] and llm.calls == []
    assert CandidateCard.objects.count() == 0 and OutreachMessage.objects.count() == 0
    src.refresh_from_db()
    assert src.joined_at is None and src.last_seen_id == 0 and src.last_checked_at is None


def test_off_hh_still_fills_the_reserve(started):
    open_vacancy()
    asked: List[Dict[str, Any]] = []
    out = outreach.hh_tick(lambda **kw: asked.append(kw) or RESUMES, moment=1000.0)
    assert out == {"leads": 1} and asked
    assert list(CandidateCard.objects.values_list("origin", flat=True)) == [Origin.HH]


def _one_beat(monkeypatch, acc: SpyAccount, asked: List[Dict[str, Any]]) -> None:
    """One turn of the runtime's outbound loop with a logged-in account, the real searches (discover, telegram, hh)."""
    talker = SimpleNamespace(turn=contextlib.nullcontext(), deliver_notices=lambda: None, remind_due=lambda: None,
                             regrade=lambda: None)

    class Stop(Exception):
        pass

    class Store:
        @contextlib.contextmanager
        def using(self):
            yield "default"

    monkeypatch.setattr(runner.SerialAccount, "open", classmethod(lambda cls, factory: acc))
    monkeypatch.setattr(runner, "make_recruiter", lambda eng, a: talker)
    monkeypatch.setattr(interview.Model, "of_engine", classmethod(lambda cls, eng, **kw: None))
    monkeypatch.setattr(recruiter, "remember_username", lambda a: None)
    monkeypatch.setattr(outreach, "replies_tick", lambda *a, **k: {})
    monkeypatch.setattr(outreach, "send_due", lambda *a, **k: None)
    monkeypatch.setattr(papkalar, "watch", lambda: None)
    monkeypatch.setattr(papkalar, "poked", lambda: False)
    monkeypatch.setattr(papkalar, "sync", lambda a: None)
    monkeypatch.setattr(runner.time, "sleep", lambda s: (_ for _ in ()).throw(Stop()))
    search = lambda **kw: asked.append(kw) or RESUMES                       # noqa: E731
    engine = SimpleNamespace(org={"company": {"name": "Gulshan Savdo"}}, store=Store(), agents={interview.AGENT: {}},
                             connector_tools={"jobs": {"resume_search": search}}, company_dir=None)
    with pytest.raises(Stop):
        runner.outbound_loop(engine)


def test_off_the_runtime_beat_searches_hh_and_never_telegram(started, monkeypatch):
    open_vacancy()
    _source()
    acc, asked = SpyAccount(), []
    _one_beat(monkeypatch, acc, asked)
    assert asked                                                           # hh: searched for the open vacancy
    assert acc.searched == [] and acc.joined == [] and acc.read == []      # Telegram: not one road
    assert set(CandidateCard.objects.values_list("origin", flat=True)) == {Origin.HH}


def test_on_the_runtime_beat_searches_telegram_as_before_and_hh_too(started, monkeypatch):
    open_vacancy()
    _source()
    tg_search(True)
    acc, asked = SpyAccount(), []
    _one_beat(monkeypatch, acc, asked)
    assert asked and acc.searched and acc.joined and acc.read             # every road runs again
    assert SourcingSource.objects.filter(handle="@sotuvchi_ishlari").exists()
    assert set(CandidateCard.objects.values_list("origin", flat=True)) == {Origin.HH, Origin.TELEGRAM}


# ------------------------------------------------------------------ off: what is not the search goes on

def test_off_a_person_who_writes_first_still_gets_the_conversation(started):
    """Inbound is not the search: someone who writes to the recruiter's account is answered with the switch off."""
    open_vacancy("Sotuvchi-konsultant")
    acc = FakeAccount({})
    rec = recruiter.make(acc, talk=interview.Model(ScriptedLLM([]), "m"), company="Gulshan Savdo")
    t = at(11)
    acc.inbox = [{"user_id": 7701, "username": "yangi_odam", "text": "salom ish bormi", "date": t}]
    outreach.replies_tick(acc, t - timedelta(minutes=10), rec)
    said = [x for peer, x in acc.sent if peer == 7701]
    assert len(said) == 1 and "Gulshan Savdo HR" in said[0]
    acc.inbox = [{"user_id": 7701, "username": "yangi_odam", "text": "ha", "date": t + timedelta(minutes=1)}]
    outreach.replies_tick(acc, t - timedelta(minutes=10), rec)
    assert BotChat.objects.filter(telegram_user_id=7701).exists()


def test_off_a_person_found_before_is_still_written_to(started):
    """A card the search made while it was on keeps its message: switching off stops the search, not the writing."""
    open_vacancy()
    _source()
    tg_search(True)
    acc = FakeAccount(POSTS)
    llm = ScriptedLLM([READ, '{"text": "Assalomu alaykum! Gulshan Savdo sotuvchi izlayapti. Qiziqmi?"}'])
    assert outreach.telegram_tick(acc, interview.Model(llm, "m"))["leads"] == 1
    tg_search(False)
    OutreachMessage.objects.filter(status=OutreachStatus.DRAFT).update(status=OutreachStatus.APPROVED,
                                                                        approved_at=records.now())
    assert outreach.send_due(acc, at(11)) == "sent"
    assert len(acc.sent) == 1


# ------------------------------------------------------------------ the settings API: the switch, who and when

def test_hr_switches_it_in_the_settings_and_who_and_when_are_kept():
    account("hr_tg", "hr.recruitment.view", "hr.recruitment.edit")
    web = browser("hr_tg")
    first = get(web, "bot/settings").json()
    assert first["tgSearchOn"] is False and first["tgSearchChangedBy"] == "" and first["tgSearchChangedAt"] is None
    assert post(web, "bot/settings", {"tgSearchOn": "yes"}).status_code == 400
    out = post(web, "bot/settings", {"tgSearchOn": True}).json()
    assert out["tgSearchOn"] is True and out["tgSearchChangedBy"] == "Hr_Tg" and out["tgSearchChangedAt"]
    assert records.tg_search_on() is True
    assert RecruitingEvent.objects.filter(kind="sourcing.tg_on").count() == 1
    assert AuditEntry.objects.filter(kind="hr.recruitment.settings_saved", detail__contains="tg_search_on").exists()
    when = out["tgSearchChangedAt"]
    again = post(web, "bot/settings", {"perHour": 3, "tgSearchOn": True}).json()            # no change: who/when stay
    assert again["tgSearchChangedAt"] == when and RecruitingEvent.objects.filter(kind__startswith="sourcing.tg_").count() == 1
    off = post(web, "bot/settings", {"tgSearchOn": False}).json()
    assert off["tgSearchOn"] is False and off["tgSearchChangedBy"] == "Hr_Tg"
    assert RecruitingEvent.objects.filter(kind="sourcing.tg_off").count() == 1


def test_a_viewer_cannot_switch_it():
    account("hr_look", "hr.recruitment.view")
    web = browser("hr_look")
    assert post(web, "bot/settings", {"tgSearchOn": True}).status_code == 403
    assert records.tg_search_on() is False


# ------------------------------------------------------------------ the migration: off after it, the old row too

MIGRATION = ("hr", "0037_recruiting_tg_search_switch")


@pytest.mark.django_db(transaction=True)
def test_after_the_migration_an_existing_company_is_off():
    """A company whose settings row is older than the switch (prod) gets it off: the column comes with false."""
    records.settings()                                                    # the row a running company already has
    ex = MigrationExecutor(connection)
    graph, applied = ex.loader.graph, ex.loader.applied_migrations
    plan = [(graph.nodes[n], True) for n in graph.backwards_plan(MIGRATION) if n in applied]
    try:
        ex.migrate([], plan=plan)                                         # the database before the switch
        with connection.cursor() as c:
            c.execute("SELECT count(*) FROM hr_recruiting_settings")
            assert c.fetchone()[0] == 1
    finally:
        ex = MigrationExecutor(connection)
        ex.migrate(ex.loader.graph.leaf_nodes())
    with connection.cursor() as c:
        c.execute("SELECT tg_search_on, tg_search_changed_by_id, tg_search_changed_at FROM hr_recruiting_settings")
        assert c.fetchall() == [(False, None, None)]
