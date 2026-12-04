"""The onboarding bot for any employee (the owner, 2026-11-21: «урок можно отправить любому из сотрудников, без разницы,
откуда пришёл»).

* An active employee on the staff list who bound their Telegram account in the employees' bot (a Telegram front whose
  entry is hr.onboarding) reaches the onboarding agent there without any role (CompanyAPI.person_on) — only that
  agent, only on that bot: never another agent, never the main bot, never a package's feature. A company without
  such a bot keeps the old rule (binding alone is not access).
* With no lesson yet, the agent is told to say HR will send the lesson and materials, and to invent nothing.
* A lesson assigned to someone added on the Employees page (not through the recruiter) waits for their Telegram
  (`no_telegram`, shown on the Darslar page) and starts once they bind it; someone hired through the recruiter goes
  the same way. start_for_new_hire takes any employee reference.
* The Staff page's invite leads to the employees' bot; a binding is answered in the person's language (the language
  they were hired in, else their Telegram's when Uzbek or Russian), never English by default.

The model is ScriptedLLM, Telegram a fake transport."""

from __future__ import annotations

import json
import secrets
from datetime import timedelta

import pytest
import yaml

from hrapp import roles
from hrapp.apps.hr.core.models import EmployeeProfile
from hrapp.apps.hr.onboarding import services as lessons
from hrapp.apps.hr.onboarding import start_for_new_hire
from hrapp.apps.staff.models import Employee
from hrapp.bundle import client_org
from hrapp.catalog import load_catalog
from hrapp.groups import employees_front
from hrapp.onboard import finalize
from hrapp.resolver import resolve
from hrapp.runtime.api import CompanyAPI, FrontError
from hrapp.runtime.engine import Engine
from hrapp.runtime.llm import ScriptedLLM
from hrapp.runtime.packages import search_path
from hrapp.runtime.store import Store
from hrapp.runtime.telegram import TelegramGateway
from hrapp.schema import CompanyConfig
from test_onboarding_flow import COMPANY, KASSA, PKG, SCRIPT, START, lesson_of, seen, staff, upload  # noqa: F401
from test_onboarding_flow import machine, now  # noqa: F401 (fixtures)
from test_permissions import MARKET, OWNER, PEOPLE

NEWBIE, OTHER = 820001, 820002
ASK = "salom, men yangi xodimman, nima qilishim kerak?"
ENV_FILE = "." + "env"                       # the company folder's keys file (written by envfile.write_env)


def company(tmp_path, replies=(), employees_bot=True, with_roles=True):
    """Namuna Savdo (HR installed) with the main bot and — unless `employees_bot` is off — the employees' bot
    `onboarding` whose entry is the onboarding agent; each bot's sends kept apart."""
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Namuna Savdo", "industry_pack": "fast-food"}}, cat)
    cfg["people"] = PEOPLE
    cfg["packages"] = {PKG: {"config": {"test_questions": 2, "test_situations": 1}}}
    cfg["backup"] = {"enabled": False}
    if employees_bot:
        cfg["fronts"] = {"onboarding": {"entry": "hr.onboarding", "label": "Onboarding bot"}}
    folder = tmp_path / "client-age"
    folder.mkdir(exist_ok=True)
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    engine = Engine(org, ScriptedLLM(list(replies)), Store(), packages_path=search_path(), company_dir=folder)
    api = CompanyAPI(engine, folder, owner_chat=str(OWNER))
    bots = {}
    for fid in api.fronts:
        gw = TelegramGateway(engine, f"token-{fid}", owner_chat=str(OWNER), api=api, front=fid)
        gw.me, gw.sent = {"username": f"{fid}_bot"}, []
        gw.call = (lambda g: lambda method, **p: g.sent.append((method, p)) or {"message_id": len(g.sent)})(gw)
        engine.hub.senders[fid] = gw.post
        bots[fid] = gw
    if with_roles:          # the company has roles (as a real install does): HR's own; nobody here holds one
        roles.save(folder, None, {"name": {"en": "HR manager", "uz": "HR menejer"}, "can_ask": ["hr.head"]})
    return bots, api, engine, folder


def private(gw, uid, text, lang="uz", n=[1000]):
    n[0] += 1
    return gw.route({"message_id": n[0], "chat": {"id": uid, "type": "private"}, "text": text,
                     "from": {"id": uid, "is_bot": False, "first_name": "Yangi", "language_code": lang}})


def told(gw, uid):
    return [p["text"] for m, p in gw.sent if m == "sendMessage" and str(p["chat_id"]) == str(uid)]


def tick(engine):
    return engine.hub.commands[f"{PKG}:tick"]([])


def invite(engine, profile) -> str:
    """The Staff page's one-time link's token for this person (EmployeeManager.invite)."""
    token = secrets.token_urlsafe(24)
    with engine.store.using():
        # the real clock, as the Staff page does (timezone.now()): the redeem check compares with the real clock, so a
        # link dated from the frozen test day (17.11) expired on 24.11 and these tests failed from then on
        from django.utils import timezone
        assert engine.store.manager(Employee).invite(profile.employee_id, token, timezone.now() + timedelta(days=7))
    return token


# ------------------------------------------------------------------ access: the onboarding agent, only there
def test_a_bound_employee_without_a_role_is_answered_by_the_onboarding_agent_in_the_employees_bot(tmp_path, now):
    bots, api, engine, _ = company(tmp_path, ["HR tez orada darsingiz va materiallarni shu yerga yuboradi."])
    staff(engine, "Yangi Xodim", NEWBIE, job="Kassir", dept="Sotuv")              # no role, no people: entry
    upload(engine, "kompaniya.txt", COMPANY, "head", "company_info")
    upload(engine, "skript.txt", SCRIPT, "recruiter", "script")
    assert api.person(telegram_id=NEWBIE) is None                                # binding alone: nobody to the kernel

    said = private(bots["onboarding"], NEWBIE, ASK)
    assert said == "HR tez orada darsingiz va materiallarni shu yerga yuboradi."
    call = engine.llm.calls[0]
    assert "hr-materials__lesson_status" in call["tools"]                         # the onboarding agent answered
    assert "no open lesson yet" in seen(call) and "HR will send them their lesson" in seen(call)
    assert "RECRUITER-CANARY" not in seen(call)                                   # never another agent's material
    assert "hr-materials__daily_summary" not in call["tools"]

    person = api.person_on("onboarding", NEWBIE)
    assert person["staff_access"] == "hr.onboarding" and person["source"] == "staff" and person["fronts"] == ["onboarding"]
    assert api.principal("onboarding", person) == {"hr.onboarding"}
    assert not api.has_feature(person, "attendance")                             # no package feature with it
    with pytest.raises(FrontError) as err:                                       # never another agent
        api.ask("onboarding", "maoshim qancha?", person=person, agent="hr.payroll")
    assert err.value.code in ("forbidden", "reach")
    with pytest.raises(FrontError):
        api.ask("onboarding", "salom", person=person, agent="hr.head")
    before = len(engine.llm.calls)
    assert private(bots["onboarding"], NEWBIE, "/hr salom") is not None          # a department by name: refused
    assert len(engine.llm.calls) == before

    # the main bot: as before — nothing reaches an agent
    assert api.person_on("main", NEWBIE) is None and api.staff_agent("main") is None
    private(bots["main"], NEWBIE, ASK)
    assert len(engine.llm.calls) == before


def test_left_or_unbound_people_and_strangers_get_nothing(tmp_path, now):
    bots, api, engine, _ = company(tmp_path)
    left = staff(engine, "Ketgan Xodim", NEWBIE)
    with engine.store.using():
        engine.store.manager(Employee).filter(id=left.employee_id).update(status="left", telegram_id=None, end_date=START.date())   # leaving lets the account go
    assert api.person_on("onboarding", NEWBIE) is None
    private(bots["onboarding"], NEWBIE, ASK)
    private(bots["onboarding"], OTHER, ASK)                                       # on no list at all
    assert engine.llm.calls == []


def test_a_role_with_check_in_only_gains_the_onboarding_agent_there_and_the_owner_is_unchanged(tmp_path, now):
    bots, api, engine, folder = company(tmp_path, ["Javob"])
    xodim = roles.save(folder, None, {"name": {"en": "Employee", "uz": "Xodim"}, "can_ask": [],
                                      "features": ["attendance"]})[0]
    staff(engine, "Xodim Bir", NEWBIE, [xodim])
    plain = api.person(telegram_id=NEWBIE)
    assert api.principal("onboarding", plain) == set()                           # before: only check-in, no agent
    widened = api.person_on("onboarding", NEWBIE)
    assert api.principal("onboarding", widened) == {"hr.onboarding"} and api.has_feature(widened, "attendance")
    assert api.person_on("main", NEWBIE) == plain
    owner = api.person_on("onboarding", OWNER)
    assert owner is not None and owner.get("owner") and "staff_access" not in owner
    assert private(bots["onboarding"], NEWBIE, ASK) == "Javob"


def test_a_company_without_the_employees_bot_keeps_the_old_rule(tmp_path, now):
    bots, api, engine, _ = company(tmp_path, employees_bot=False)
    staff(engine, "Yangi Xodim", NEWBIE)
    assert set(api.fronts) == {"main"} and api.staff_agent("main") is None
    assert api.person_on("main", NEWBIE) is None
    private(bots["main"], NEWBIE, ASK)
    assert engine.llm.calls == []


def test_a_company_without_roles_reaches_the_staff_list_through_the_employees_bot_too(tmp_path, now):
    bots, api, engine, _ = company(tmp_path, ["Javob"], with_roles=False)
    staff(engine, "Yangi Xodim", NEWBIE)
    assert api.person(telegram_id=NEWBIE) is None
    assert private(bots["onboarding"], NEWBIE, ASK) == "Javob"


# ------------------------------------------------------------------ a lesson for anyone on the staff list
def test_a_lesson_for_someone_added_on_the_employees_page_waits_for_telegram_and_starts_after_binding(tmp_path, now):
    bots, api, engine, _ = company(tmp_path, ["Kassani kalit bilan ochasiz."])
    upload(engine, "kassa.txt", KASSA, "onboarding", "lesson", "Kassir")
    upload(engine, "kompaniya.txt", COMPANY, "head", "company_info")
    dilnoza = staff(engine, "Dilnoza Yangi", None, job="Kassir", dept="Sotuv")     # no Telegram yet, no role
    with engine.store.using() as db:
        made = start_for_new_hire(dilnoza.id, db=db)                             # her HR id, as the page has it
    assert made["ok"] and made["status"] == "waiting" and made["role"] == "Kassir"
    lesson_id = made["lesson"]

    assert tick(engine) == "no_telegram 1"
    held = lesson_of(engine, lesson_id)
    assert held.status == "waiting" and held.waiting_reason == "no_telegram"
    with engine.store.using() as db:                                             # what the Darslar page shows
        row = lessons.row(type(held).objects.db_manager(db).select_related(
            "employee", "employee__employee", "employee__department", "employee__job_title").get(id=lesson_id))
    assert row["status"] == "waiting" and row["waitingReason"] == "no_telegram" and row["employee"]["telegram"] is False

    bound = private(bots["onboarding"], NEWBIE, f"/start emp_{invite(engine, dilnoza)}")
    assert bound.startswith("✅ Siz Namuna Savdo xodimi sifatida ro'yxatdan o'tdingiz: Dilnoza Yangi")
    assert "onboarding yordamchisi javob beradi" in bound
    assert tick(engine) == "started 1"
    intro = told(bots["onboarding"], NEWBIE)[-1]
    assert "«Kassir»" in intro and "/onboarding" not in intro                     # she reaches only the teacher
    assert told(bots["main"], NEWBIE) == []
    assert lesson_of(engine, lesson_id).status == "active"

    assert private(bots["onboarding"], NEWBIE, "Kassani qanday ochaman?") == "Kassani kalit bilan ochasiz."
    assert "LESSON-CANARY-KASSA" in seen(engine.llm.calls[-1])


def test_start_for_new_hire_takes_any_employee_reference(tmp_path, now):
    _bots, _api, engine, _ = company(tmp_path)
    upload(engine, "kassa.txt", KASSA, "onboarding", "lesson", "Kassir")
    a = staff(engine, "Aziz Bir", None, job="Kassir")
    b = staff(engine, "Bobur Ikki", None, job="Kassir")
    c = staff(engine, "Sardor Uch", None, job="Kassir")
    with engine.store.using() as db:
        EmployeeProfile.objects.db_manager(db).filter(id=c.id).update(legacy_id="cand-77")
        staff_row = Employee.objects.db_manager(db).get(id=b.employee_id)
        assert start_for_new_hire(str(a.id), db=db)["ok"]                        # HR id as text
        assert start_for_new_hire(staff_row, db=db)["ok"]                        # the staff list's row itself
        assert start_for_new_hire("cand-77", db=db)["ok"]                        # hired through the recruiter
        assert start_for_new_hire(f"staff:{a.employee_id}", db=db) == {"ok": False, "reason": "open_lesson",
                                                                      "lesson": lessons.open_lesson(a.employee_id, db).id}
        assert start_for_new_hire("staff:999999", db=db) == {"ok": False, "reason": "not_found"}


def test_someone_hired_through_the_recruiter_goes_the_same_way_in_the_language_they_were_hired_in(tmp_path, now):
    from hrapp.apps.hr.recruitment.models import Candidate, RecruitmentStage
    from hrapp.apps.hr.recruitment.yollash_models import CandidateCard
    bots, api, engine, _ = company(tmp_path, ["Javob"])
    upload(engine, "kassa.txt", KASSA, "onboarding", "lesson", "Kassir")
    hired = staff(engine, "Nodira Yangi", None, job="Kassir")
    with engine.store.using() as db:
        stage = RecruitmentStage.objects.db_manager(db).create(name="Hired", kind="HIRED")
        cand = Candidate.objects.db_manager(db).create(first_name="Nodira", last_name="", stage=stage,
                                                       applied_at=START.date())
        CandidateCard.objects.db_manager(db).create(candidate=cand, language="ru")
        EmployeeProfile.objects.db_manager(db).filter(id=hired.id).update(legacy_id=f"cand-{cand.id}")
        assert start_for_new_hire(f"cand-{cand.id}", "Kassir", db=db)["ok"]
    bound = private(bots["onboarding"], NEWBIE, f"/start emp_{invite(engine, hired)}", lang="en")
    assert bound.startswith("✅ Вы зарегистрированы как сотрудник Namuna Savdo: Nodira Yangi")
    assert "помощник по онбордингу" in bound
    with engine.store.using():
        assert engine.store.manager(Employee).one(hired.employee_id)["language"] == "ru"   # the bot keeps speaking it
    assert tick(engine) == "started 1"
    assert told(bots["onboarding"], NEWBIE)[-1].startswith("📚 Вам назначен урок «Kassir»")


def test_a_binding_is_answered_in_the_persons_language_never_english_by_default(tmp_path, now):
    bots, api, engine, _ = company(tmp_path)
    assert api.binding_language(None, None, {"language_code": "en"}) == "uz"         # the company's (here: uz)
    assert api.binding_language(None, None, {"language_code": "ru"}) == "ru"
    assert api.binding_language(None, "uz", {"language_code": "en"}) == "uz"
    assert api.binding_language("en", "uz", {"language_code": "ru"}) == "en"         # their own choice wins
    one = staff(engine, "Jasur Test", None)
    bound = private(bots["onboarding"], NEWBIE, f"/start emp_{invite(engine, one)}", lang="en")
    assert bound.startswith("✅ Siz Namuna Savdo xodimi sifatida")


# ------------------------------------------------------------------ the invite leads to the employees' bot
def test_the_employees_bot_is_the_onboarding_one_when_the_company_has_it():
    tg = {"type": "telegram"}
    assert employees_front({}) == "main"
    assert employees_front({"fronts": {"main": tg}}) == "main"
    assert employees_front({"fronts": {"main": tg, "onboarding": tg}}) == "onboarding"
    assert employees_front({"fronts": {"main": tg, "onboarding": {"type": "api"}}}) == "main"
    both = {"fronts": {"main": tg, "onboarding": tg, "hr": tg}}
    assert employees_front({**both, "packages": {PKG: {"config": {"front": "hr"}}}}) == "hr"
    assert employees_front({**both, "packages": {PKG: {"config": {"front": "gone"}}}}) == "onboarding"


def test_the_staff_pages_invite_leads_to_the_employees_bot_and_binds_there(tmp_path, now):
    from hrapp.apps.pages.services.staff import Staff
    from hrapp.envfile import write_env
    bots, api, engine, folder = company(tmp_path, ["Javob"])
    write_env(folder / ENV_FILE, {"TELEGRAM_BOT_TOKEN": "main-token", "ONBOARDING_BOT_TOKEN": "onb-token"})
    names = {"main-token": "namuna_main_bot", "onb-token": "namuna_onboarding_bot"}
    asked = []

    def telegram(token, method, **params):
        asked.append(token)
        return {"id": 1, "is_bot": True, "username": names[token]} if method == "getMe" else True
    page = Staff(folder, lambda: engine.store, MARKET, telegram=telegram)
    aziz = page.add({"full_name": "Aziz Karimov"}, "uz")["employee"]
    link = page.invite({"id": aziz["id"]}, "uz")["link"]
    assert link.startswith("https://t.me/namuna_onboarding_bot?start=emp_") and asked == ["onb-token"]
    said = private(bots["onboarding"], NEWBIE, f"/start {link.split('start=')[1]}", lang="en")
    assert said.startswith("✅ Siz Namuna Savdo xodimi sifatida ro'yxatdan o'tdingiz: Aziz Karimov")
    assert private(bots["onboarding"], NEWBIE, ASK) == "Javob"
