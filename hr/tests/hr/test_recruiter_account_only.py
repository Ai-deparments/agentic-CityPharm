"""Candidates only through the recruiter's own Telegram account (the owner, 2026-11-20): no bot interviews strangers —
no `candidates: true` front and no HR_CANDIDATE_BOT_TOKEN means no candidate bot starts — while the account
(HR_TG_SESSION, `manage.py hr_tg_login`) both writes first and ANSWERS people who write to it first: the runtime's
outreach loop hands every private message to the account to the recruiter (outreach.replies_tick with the recruiter),
tests/hr/test_yollash_outbound_interview.py holds what the recruiter then says. Every name is invented."""

from __future__ import annotations

import contextlib
from types import SimpleNamespace

import pytest

from hrapp.apps.hr.recruitment.yollash import interview, outreach, papkalar, recruiter, runner

pytestmark = pytest.mark.django_db


class Stop(Exception):
    pass


class Store:
    @contextlib.contextmanager
    def using(self):
        yield "default"


def engine():
    return SimpleNamespace(org={"company": {"name": "Namuna Savdo"}}, store=Store(), connector_tools={},
                           agents={interview.AGENT: {}}, company_dir=None)


def test_without_the_candidate_bot_token_no_bot_interviews_anyone_but_the_account_loop_runs(monkeypatch):
    monkeypatch.delenv(runner.TOKEN_ENV, raising=False)
    started = []

    class Thread:
        def __init__(self, target=None, args=(), daemon=None, name=""):
            self.name = name

        def start(self):
            started.append(self.name)
    monkeypatch.setattr(runner.threading, "Thread", Thread)
    runner.start(engine(), {"main": {"type": "telegram", "token_env": "TELEGRAM_BOT_TOKEN"}})
    assert "hr-candidate-bot" not in started and "hr-outreach" in started


def test_the_account_loop_gives_incoming_private_messages_to_the_recruiter(monkeypatch):
    """One turn of runner.outbound_loop with a logged-in account: replies_tick gets the account AND the recruiter (with
    None, a person who wrote first would be ignored)."""
    account = SimpleNamespace(username=lambda: "namuna_hr_rekruter")
    talker = SimpleNamespace(turn=contextlib.nullcontext(), deliver_notices=lambda: None, remind_due=lambda: None,
                             regrade=lambda: None)
    seen = []
    monkeypatch.setattr(runner.SerialAccount, "open", classmethod(lambda cls, factory: account))
    monkeypatch.setattr(runner, "make_recruiter", lambda eng, acc: talker)
    monkeypatch.setattr(interview.Model, "of_engine", classmethod(lambda cls, eng, **kw: None))
    monkeypatch.setattr(outreach, "replies_tick", lambda acc, since, rec=None: seen.append((acc, rec)) or {})
    for name in ("stop_closed", "hh_tick", "telegram_tick", "send_due"):
        monkeypatch.setattr(outreach, name, lambda *a, **k: None)
    monkeypatch.setattr(runner.discover, "discover_tick", lambda *a, **k: None)
    monkeypatch.setattr(runner, "vacancy_gate", lambda before: "")
    monkeypatch.setattr(papkalar, "watch", lambda: None)
    monkeypatch.setattr(papkalar, "poked", lambda: False)
    monkeypatch.setattr(papkalar, "sync", lambda acc: None)
    monkeypatch.setattr(runner.time, "sleep", lambda s: (_ for _ in ()).throw(Stop()))
    with pytest.raises(Stop):
        runner.outbound_loop(engine())
    assert seen and all(acc is account and rec is talker for acc, rec in seen)
    assert recruiter.link() == "https://t.me/namuna_hr_rekruter"           # where candidates write: the account itself
