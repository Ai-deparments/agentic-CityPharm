"""A staff bot with `candidates: true` (schema.Front; the owner's decision, 2026-11-18: "if people who are not staff
write to the bot, it should interview them for a job, like HR"): a stranger's private message or button press goes
to HR's interview — the candidate bot's own code, never an agent, never this front's journal — while the company's
people, staff bound on the staff list, a Staff page link (/start emp_…), an invite and groups stay the front's, exactly
as before. Every name and id here is invented."""

from __future__ import annotations

import threading
from contextlib import nullcontext


from hrapp.apps.hr.recruitment.yollash import runner
from hrapp.catalog import load_catalog
from hrapp.onboard import finalize
from hrapp.resolver import resolve
from hrapp.runtime.telegram import TelegramGateway
from hrapp.schema import CompanyConfig
from test_permissions import MARKET, OWNER, PEOPLE, company

STRANGER = {"id": 900_123, "is_bot": False, "first_name": "Kimdir", "username": "kimdir", "language_code": "uz"}


def update(uid, text, sender=STRANGER, kind="private", chat=None):
    return {"update_id": uid, "message": {"message_id": uid, "chat": {"id": chat or sender["id"], "type": kind},
                                          "from": sender, "text": text}}


def press(uid, data, sender=STRANGER):
    return {"update_id": uid, "callback_query": {"id": f"q{uid}", "from": sender, "data": data,
                                                 "message": {"message_id": 1, "chat": {"id": sender["id"], "type": "private"}}}}


class Recorder:
    def __init__(self):
        self.turn, self.got = threading.Lock(), []

    def handle(self, u):
        self.got.append(u["update_id"])


def gateway(tmp_path, bot=None):
    api, engine, _ = company(tmp_path)
    gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api, front="main")
    gw.me, gw.call = {"username": "hr_bot"}, (lambda method, **p: {"message_id": 1})
    if bot is not None:
        gw.take_candidates(bot)
    return gw, engine


def settle(gw):
    gw._candidate_pool.shutdown(wait=True)


def journaled(engine):
    return engine.store.query("SELECT count(*) AS n FROM inbox")[0]["n"]


def test_a_stranger_gets_the_interview_and_nothing_of_it_is_journaled(tmp_path):
    rec = Recorder()
    gw, engine = gateway(tmp_path, rec)
    before = journaled(engine)
    gw.handle_updates([update(10, "/start"), update(11, "Ishga kirmoqchiman"), press(12, "c:ok:uz")], wait=True)
    settle(gw)
    assert rec.got == [10, 11, 12]
    assert gw.offset == 13                                     # Telegram does not send them again
    assert journaled(engine) == before                          # never in the front's journal: /stop there deletes all
    assert not engine.llm.calls                                 # no agent was asked


def test_people_staff_links_invites_and_groups_stay_the_fronts(tmp_path):
    rec = Recorder()
    gw, engine = gateway(tmp_path, rec)
    owner = {"id": OWNER, "is_bot": False, "first_name": "Ega"}
    assert not gw._for_candidates(update(20, "salom", sender=owner))                # a person of the company
    assert not gw._for_candidates(update(21, "/start emp_notarealtoken"))            # a Staff page link
    assert not gw._for_candidates(update(22, "/start inviteCODE123"))                # an invite
    assert not gw._for_candidates(update(23, "salom", kind="supergroup", chat=-100500))   # a group
    assert not gw._for_candidates({"update_id": 24, "edited_message": update(24, "x")["message"]})
    assert gw._for_candidates(update(25, "/start"))
    gw.api._employee = lambda tid: {"id": 7, "status": "active"} if int(tid) == STRANGER["id"] else None
    assert not gw._for_candidates(update(26, "salom"))                               # bound on the staff list
    gw.handle_updates([update(27, "/start emp_notarealtoken")], wait=True)
    settle(gw)
    assert rec.got == []


def test_without_candidates_a_stranger_hears_the_old_notice(tmp_path):
    gw, engine = gateway(tmp_path)
    assert not gw._for_candidates(update(30, "/start"))
    assert gw.route(update(31, "/start")["message"]).startswith("Salom!")


def test_the_plan_takes_candidates_only_on_a_telegram_front_with_hr():
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["people"] = PEOPLE
    cfg["fronts"] = {"main": {"type": "telegram", "candidates": True}}
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    assert plan.fronts["main"]["candidates"] is True
    cfg["fronts"] = {"app": {"type": "api", "candidates": True, "acts_for": "*"}}
    plan = resolve(cat, CompanyConfig(**cfg))
    assert any("candidates is for Telegram fronts only" in e for e in plan.errors)


def test_the_upkeep_delivers_and_regrades_on_its_own_turn():
    calls = []

    class Bot:
        turn = threading.Lock()

        def deliver_notices(self):
            calls.append("notices")

        def regrade(self):
            calls.append("regrade")

    store = type("S", (), {"using": lambda self: nullcontext()})()
    runner.upkeep_loop(type("E", (), {"store": store})(), Bot(), rounds=1)
    assert calls == ["notices", "regrade"]
