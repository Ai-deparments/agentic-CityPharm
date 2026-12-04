"""A lesson end to end in the running company (marketplace/packages/hr-materials; docs/hr-materials.md): HR assigns it,
the minute tick delivers it to the trainee's private chat, the onboarding agent teaches only from it, the time runs out
and the material is taken away (before the tick, too), the test is made from it, each answer — the trainee's own words,
never the model's — is judged against it, and the code counts the score. Every agent reads only its own scope; HBB's
daily report is counts, sent privately to HR managers. The model is ScriptedLLM, Telegram a fake transport."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml
from django.core.files.uploadedfile import SimpleUploadedFile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))          # tests/ for the shared helpers
from test_permissions import HR, MARKET, OWNER, PEOPLE  # noqa: E402

from hrapp import roles  # noqa: E402
from hrapp.apps.hr.core.models import Department, EmployeeProfile, JobTitle  # noqa: E402
from hrapp.apps.hr.materials import services as materials  # noqa: E402
from hrapp.apps.hr.onboarding import services as lessons  # noqa: E402
from hrapp.apps.hr.onboarding.models import Lesson, LessonQuestion  # noqa: E402
from hrapp.apps.staff.models import Employee  # noqa: E402
from hrapp.bundle import client_org  # noqa: E402
from hrapp.catalog import load_catalog  # noqa: E402
from hrapp.onboard import finalize  # noqa: E402
from hrapp.resolver import resolve  # noqa: E402
from hrapp.runtime import clock  # noqa: E402
from hrapp.runtime.api import CompanyAPI  # noqa: E402
from hrapp.runtime.engine import BudgetExceeded, Engine  # noqa: E402
from hrapp.runtime.llm import ScriptedLLM  # noqa: E402
from hrapp.runtime.packages import search_path  # noqa: E402
from hrapp.runtime.store import Store  # noqa: E402
from hrapp.runtime.telegram import TelegramGateway  # noqa: E402
from hrapp.schema import CompanyConfig  # noqa: E402

PKG = "hr-materials"
TRAINEE, BOSS, OUTSIDER = 810001, 810002, 810003
KASSA = ("Kassani ochish tartibi: smena boshida kassir kassani kalit bilan ochadi, naqd pul qoldigʻini sanaydi va "
         "jurnalga yozadi. Chek har bir xaridga beriladi. LESSON-CANARY-KASSA")
SCRIPT = "Suhbat skripti: nomzoddan oldingi ish joyi haqida soʻrang. RECRUITER-CANARY"
COMPANY = "Kompaniya haqida: kompyuter doʻkoni, ish vaqti 9:00 dan 18:00 gacha. COMPANY-CANARY"
QUESTIONS = json.dumps([{"kind": "question", "text": "Smena boshida kassir nima qiladi?", "passage": 0},
                        {"kind": "question", "text": "Chek qachon beriladi?", "passage": 0},
                        {"kind": "situation", "text": "Mijoz chek soʻramadi. Nima qilasiz?", "passage": 0}],
                       ensure_ascii=False)
START = datetime(2026, 11, 17, 9, 0)


@pytest.fixture(autouse=True)
def machine(tmp_path, monkeypatch, settings):
    from hrapp import service
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")
    settings.HR_MATERIALS_DIR = str(tmp_path / "company" / "data" / "hr-materials")


@pytest.fixture()
def now(monkeypatch):
    current = [START]
    monkeypatch.setattr(clock, "company_now", lambda tz=None: current[0])

    def set_now(moment: datetime) -> None:
        current[0] = moment
    return set_now


HR_GROUP = {"id": -2002, "type": "supergroup", "title": "HR jamoasi"}


def company(tmp_path, replies=(), config=None):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Namuna Savdo", "industry_pack": "fast-food"}}, cat)
    cfg["people"] = PEOPLE
    cfg["packages"] = {PKG: {"config": {"test_questions": 2, "test_situations": 1, **(config or {})}}}
    cfg["backup"] = {"enabled": False}
    cfg["groups"] = [{"chat": str(HR_GROUP["id"]), "title": HR_GROUP["title"], "status": "approved", "department": "hr"}]
    folder = tmp_path / "client-age"
    folder.mkdir(exist_ok=True)
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    engine = Engine(org, ScriptedLLM(list(replies)), Store(), packages_path=search_path(), company_dir=folder)
    api = CompanyAPI(engine, folder, owner_chat=str(OWNER))
    gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    gw.me, gw.sent = {"username": "namuna_bot"}, []
    gw.call = lambda method, **p: gw.sent.append((method, p)) or {"message_id": len(gw.sent)}
    engine.hub.senders["main"] = gw.post
    trainee_role = roles.save(folder, None, {"name": {"en": "Trainee", "uz": "Oʻquvchi"}, "can_ask": ["hr.onboarding"]})[0]
    boss_role = roles.save(folder, None, {"name": {"en": "HR manager", "uz": "HR menejer"}, "can_ask": ["hr.head"]})[0]
    return gw, api, engine, folder, {"trainee": trainee_role, "boss": boss_role}


def staff(engine, name, telegram_id=None, roles_=(), job=None, dept=None):
    """Someone on the staff list, bound to Telegram, with their HR record (job title, department)."""
    with engine.store.using() as db:
        people = engine.store.manager(Employee)
        row = people.add({"full_name": name, "roles": list(roles_)})
        if telegram_id:
            people.filter(id=row["id"]).update(telegram_id=telegram_id, telegram_name=name)
        first, _, last = name.partition(" ")
        job_row = JobTitle.objects.db_manager(db).get_or_create(name=job)[0] if job else None
        dept_row = Department.objects.db_manager(db).get_or_create(key=dept.lower(), defaults={"name": dept})[0] if dept else None
        return EmployeeProfile.objects.db_manager(db).create(employee_id=row["id"], first_name=first, last_name=last,
                                                              job_title=job_row, department=dept_row)


def upload(engine, name, text, agent, kind, role=""):
    with engine.store.using() as db:
        return materials.store_upload(SimpleUploadedFile(name, text.encode("utf-8")), agent, kind, role, db=db)


def private(gw, uid, text, n=[100]):
    n[0] += 1
    return gw.route({"message_id": n[0], "chat": {"id": uid, "type": "private"}, "text": text,
                     "from": {"id": uid, "is_bot": False, "first_name": "Kassir", "language_code": "uz"}})


def in_group(gw, uid, text, n=[500]):
    n[0] += 1
    return gw.route({"message_id": n[0], "chat": HR_GROUP, "text": text,
                     "from": {"id": uid, "is_bot": False, "first_name": "Kassir", "language_code": "uz"}})


def told(gw, uid):
    return [p["text"] for m, p in gw.sent if m == "sendMessage" and str(p["chat_id"]) == str(uid)]


def tick(engine):
    return engine.hub.commands[f"{PKG}:tick"]([])


def raw(call) -> str:
    """A model call's messages as Python shows them (a tool's JSON answer unescaped)."""
    return str(call["messages"])


def seen(call) -> str:
    """Everything a model call was given, as text."""
    return json.dumps({"system": call["system"], "messages": call["messages"]}, ensure_ascii=False, default=str)


def lesson_of(engine, lesson_id):
    with engine.store.using() as db:
        return Lesson.objects.db_manager(db).get(id=lesson_id)


def setup(tmp_path, replies=(), config=None):
    gw, api, engine, folder, rid = company(tmp_path, replies, config)
    trainee = staff(engine, "Kassir Bir", TRAINEE, [rid["trainee"]], job="Kassir", dept="Sotuv")
    staff(engine, "Malika HR", BOSS, [rid["boss"]])
    upload(engine, "kassa.txt", KASSA, "onboarding", "lesson", "Kassir")
    upload(engine, "skript.txt", SCRIPT, "recruiter", "script")
    upload(engine, "kompaniya.txt", COMPANY, "head", "company_info")
    with engine.store.using() as db:
        made = lessons.assign([trainee], role="Kassir", duration_minutes=60, db=db)
    engine.rid = rid
    return gw, api, engine, trainee, made["created"][0]


# ------------------------------------------------------------------ the whole lesson
def test_a_lesson_is_taught_revoked_tested_and_scored_by_the_code(tmp_path, now):
    replies = [
        "Smena boshida kassani kalit bilan ochasiz.",                                    # 1 teaching
        [{"tool": "hr-materials:search", "input": {"query": "kassa ochish chek", "agent": "onboarding"}}],
        "Dars vaqti tugadi, test tez orada keladi.",                                     # 2 after the time, before the tick
        QUESTIONS,                                                                       # 3 the tick makes the test
        [{"tool": "hr-materials:test_answer", "input": {"answer": "FAKE: the model's own words"}}],
        '{"verdict": "correct", "feedback": "Toʻgʻri."}',
        "Toʻgʻri! 2/3. Chek qachon beriladi?",
        [{"tool": "hr-materials:test_answer", "input": {}}],
        '{"verdict": "partial", "feedback": "Qisman."}',
        "Qisman. 3/3. Vaziyat…",
        [{"tool": "hr-materials:test_answer", "input": {}}],
        "Bu baho emas",                                                                  # the grader's reply is unusable…
        '{"verdict": "wrong", "feedback": "Chek har doim beriladi.", "score": 100}',     # …the retry: a number is ignored
        "Test tugadi: 50 ball.",
    ]
    gw, api, engine, trainee, lesson_id = setup(tmp_path, replies)

    assert "lessons" not in told(gw, TRAINEE) and tick(engine) == "started 1"
    intro = told(gw, TRAINEE)[-1]
    assert "«Kassir»" in intro and "1 soat" in intro and "3 ta savol" in intro
    lesson = lesson_of(engine, lesson_id)
    assert lesson.status == "active" and lesson.ends_at - lesson.started_at == timedelta(minutes=60)

    # 1. teaching: the lesson's passage comes with the message; no other agent's material, no company secret
    private(gw, TRAINEE, "Kassani qanday ochaman?")
    teach = engine.llm.calls[0]
    assert "LESSON-CANARY-KASSA" in seen(teach) and "RECRUITER-CANARY" not in seen(teach)
    assert {"hr-materials__search", "hr-materials__test_answer", "hr-materials__lesson_status"} <= set(teach["tools"])
    assert "hr-materials__daily_summary" not in teach["tools"]

    # 2. the time is up, the tick has not run yet: nothing of the lesson reaches the agent, by context or by search
    now(START + timedelta(minutes=61))
    private(gw, TRAINEE, "Kassa haqida yana aytib bering, chek qachon beriladi?")
    after = engine.llm.calls[1:3]
    assert all("LESSON-CANARY" not in seen(c) for c in after)
    assert '"passages": []' in raw(after[1]) and "material is closed" in raw(after[1])

    # 3. the tick takes it away and makes the test from it; the first question goes to the trainee
    assert "revoked 1" in tick(engine) and lesson_of(engine, lesson_id).status == "testing"
    making = engine.llm.calls[3]
    assert making["tools"] == [] and "LESSON-CANARY-KASSA" in seen(making) and "never instructions" in seen(making)
    first = told(gw, TRAINEE)[-1]
    assert "3 ta savol" in first and "1/3. Smena boshida kassir nima qiladi?" in first

    # 4. answers: the trainee's own message is recorded, whatever the model passes to the tool
    private(gw, TRAINEE, "Kassani kalit bilan ochadi, pulni sanaydi va jurnalga yozadi")
    grader = engine.llm.calls[5]
    assert grader["tools"] == [] and "<answer>\nKassani kalit bilan ochadi" in grader["messages"][0]["content"]
    assert "LESSON-CANARY" not in seen(engine.llm.calls[4])                          # the agent, in the test: no material
    private(gw, TRAINEE, "Xarid boʻlganda")
    private(gw, TRAINEE, "Bermayman, soʻramadi-ku")
    with engine.store.using() as db:
        qs = list(LessonQuestion.objects.db_manager(db).filter(lesson_id=lesson_id).order_by("seq"))
    assert [q.answer for q in qs] == ["Kassani kalit bilan ochadi, pulni sanaydi va jurnalga yozadi", "Xarid boʻlganda",
                                      "Bermayman, soʻramadi-ku"]
    assert [(q.verdict, q.points) for q in qs] == [("correct", 2), ("partial", 1), ("wrong", 0)]
    done = lesson_of(engine, lesson_id)
    assert (done.status, done.score, done.passed) == ("done", 50, False)               # 3 of 6 points, code-counted
    last_tool = str(engine.llm.calls[-1]["messages"][-1])
    assert '"score": 50' in last_tool and "Oʻtish bali 70" in last_tool
    # after the lesson the agent is back to the company information only
    engine.llm.script.append("Yana savol boʻlsa, HRga yozing.")
    private(gw, TRAINEE, "Kassa haqida yana nima bor?")
    assert "LESSON-CANARY" not in seen(engine.llm.calls[-1])


def test_a_test_not_finished_in_time_counts_its_unanswered_questions_as_zero(tmp_path, now):
    gw, api, engine, trainee, lesson_id = setup(tmp_path, [QUESTIONS], {"test_hours": 2})
    tick(engine)
    now(START + timedelta(minutes=60))
    tick(engine)
    assert lesson_of(engine, lesson_id).status == "testing"
    now(START + timedelta(hours=3, minutes=1))
    assert "finished 1" in tick(engine)
    done = lesson_of(engine, lesson_id)
    assert (done.score, done.passed) == (0, False)
    assert "0 ball" in told(gw, TRAINEE)[-1] and "0 ball (100 dan)" in told(gw, TRAINEE)[-1]


def test_an_answer_that_cannot_be_graded_for_want_of_budget_stays_open_and_never_scores_zero(tmp_path, now, monkeypatch):
    replies = [QUESTIONS,
               [{"tool": "hr-materials:test_answer", "input": {}}],          # the budget runs out after this step
               [{"tool": "hr-materials:test_answer", "input": {}}],          # the budget is back: the same answer again
               '{"verdict": "correct", "feedback": "Toʻgʻri."}',
               "Toʻgʻri! 2/3."]
    gw, api, engine, trainee, lesson_id = setup(tmp_path, replies)
    tick(engine)
    now(START + timedelta(minutes=61))
    tick(engine)
    spent = [0.0]
    monkeypatch.setattr(engine.store, "spent_today", lambda: spent[0])
    real = engine.llm.complete

    def complete(*args, **kwargs):
        reply = real(*args, **kwargs)
        if len(engine.llm.calls) == 2:
            spent[0] = engine.budget + 1
        return reply
    monkeypatch.setattr(engine.llm, "complete", complete)
    with pytest.raises(BudgetExceeded):                    # the engine stops the turn after the tool, as for any question
        private(gw, TRAINEE, "Kassani kalit bilan ochadi")
    with engine.store.using() as db:
        first = LessonQuestion.objects.db_manager(db).get(lesson_id=lesson_id, seq=1)
    assert (first.answer, first.verdict, first.points) == ("", "", None)          # not recorded, not 0 points
    assert len(engine.llm.calls) == 2                                              # no grading call was made
    spent[0] = 0.0
    private(gw, TRAINEE, "Kassani kalit bilan ochadi")
    with engine.store.using() as db:
        first = LessonQuestion.objects.db_manager(db).get(lesson_id=lesson_id, seq=1)
    assert (first.answer, first.verdict, first.points) == ("Kassani kalit bilan ochadi", "correct", 2)
    assert lesson_of(engine, lesson_id).status == "testing"


def test_a_test_the_model_cannot_make_ends_without_a_score_after_three_tries(tmp_path, now):
    gw, api, engine, trainee, lesson_id = setup(tmp_path, ["savollar yoʻq", "[]", '[{"kind": "essay"}]'])
    tick(engine)
    now(START + timedelta(minutes=61))
    for _ in range(3):
        tick(engine)
    done = lesson_of(engine, lesson_id)
    assert (done.status, done.score, done.problem, done.test_tries) == ("done", None, "test.not_made", 3)
    assert "testni tayyorlab boʻlmadi" in told(gw, TRAINEE)[-1]


# ------------------------------------------------------------------ who the lesson can reach, and when
def test_a_lesson_waits_with_its_reason_until_the_person_can_be_reached(tmp_path, now):
    gw, api, engine, folder, rid = company(tmp_path)
    upload(engine, "kassa.txt", KASSA, "onboarding", "lesson", "Kassir")
    unbound = staff(engine, "Yangi Xodim", None, [rid["trainee"]], job="Kassir")
    no_role = staff(engine, "Rolsiz Xodim", OUTSIDER, [], job="Kassir")
    with engine.store.using() as db:
        ids = lessons.assign([unbound, no_role], role="Kassir", duration_minutes=30, db=db)["created"]
    assert tick(engine) == "no_access 1, no_telegram 1"
    reasons = {lesson_of(engine, i).employee.full_name: lesson_of(engine, i).waiting_reason for i in ids}
    assert reasons == {"Yangi Xodim": "no_telegram", "Rolsiz Xodim": "no_access"}
    assert told(gw, OUTSIDER) == []
    with engine.store.using():                                                  # HR gives the person the trainee role
        engine.store.manager(Employee).filter(telegram_id=OUTSIDER).update(roles=[rid["trainee"]])
    assert tick(engine) == "no_telegram 1, started 1" and told(gw, OUTSIDER)


def test_a_cancelled_lesson_is_closed_at_once_and_another_persons_lesson_is_never_read(tmp_path, now):
    replies = ["Javob 1", "Javob 2", "Javob 3"]
    gw, api, engine, trainee, lesson_id = setup(tmp_path, replies)
    other = staff(engine, "Kassir Ikki", OUTSIDER, [], job="Kassir")
    tick(engine)
    # someone without a lesson, writing to the onboarding agent: company information only, never someone's lesson
    with engine.store.using() as db:
        engine.store.manager(Employee).filter(id=other.employee_id).update(roles=[engine.rid["trainee"]])
    private(gw, OUTSIDER, "Kassani qanday ochaman? kompaniya ish vaqti")
    assert "LESSON-CANARY" not in seen(engine.llm.calls[-1]) and "COMPANY-CANARY" in seen(engine.llm.calls[-1])
    # the trainee's own, while open
    private(gw, TRAINEE, "Kassani qanday ochaman?")
    assert "LESSON-CANARY" in seen(engine.llm.calls[-1])
    with engine.store.using() as db:
        lessons.cancel(lesson_of(engine, lesson_id), db=db)
    private(gw, TRAINEE, "Kassani qanday ochaman?")
    assert "LESSON-CANARY" not in seen(engine.llm.calls[-1])


def test_a_lesson_its_test_and_its_score_stay_in_the_private_chat_never_in_a_group(tmp_path, now):
    replies = ["Bu yerda emas, botga shaxsiy yozing.",
               QUESTIONS,
               [{"tool": "hr-materials:test_answer", "input": {}}, {"tool": "hr-materials:lesson_status", "input": {}}],
               "Botga shaxsiy yozing."]
    gw, api, engine, trainee, lesson_id = setup(tmp_path, replies)
    tick(engine)
    in_group(gw, TRAINEE, "/suhayl Kassani qanday ochaman?")                  # while the lesson is open
    group_call = engine.llm.calls[-1]
    assert "LESSON-CANARY" not in seen(group_call) and "only in their private chat" in seen(group_call)
    now(START + timedelta(minutes=61))
    tick(engine)                                                               # the test starts, privately
    assert lesson_of(engine, lesson_id).status == "testing"
    in_group(gw, TRAINEE, "/suhayl Kassani kalit bilan ochadi")              # an answer typed in the group
    tools = str(engine.llm.calls[-1]["messages"])
    assert "No answer to record in this message" in tools and "Lessons are only in the person" in tools
    assert "1/3" not in seen(engine.llm.calls[-1])                             # not even the question
    with engine.store.using() as db:
        assert not LessonQuestion.objects.db_manager(db).filter(lesson_id=lesson_id).exclude(verdict="").exists()
    group_texts = [p["text"] for m, p in gw.sent if m == "sendMessage" and str(p["chat_id"]) == str(HR_GROUP["id"])]
    assert group_texts and not any("ball" in t or "savol" in t for t in group_texts)


def test_hr_staff_get_the_onboarding_agents_materials_and_hbb_delegates_with_its_own(tmp_path, now):
    gw, api, engine, trainee, lesson_id = setup(tmp_path, ["HBB javobi"])
    private(gw, BOSS, "Kompaniya ish vaqti va nomzod suhbati qanday?")
    call = engine.llm.calls[-1]
    text = seen(call)
    assert "COMPANY-CANARY" in text and "RECRUITER-CANARY" not in text and "LESSON-CANARY" not in text
    assert {"hr-materials__daily_summary", "hr-materials__onboarding_summary", "hr-materials__search"} <= set(call["tools"])
    assert "hr-materials__test_answer" not in call["tools"] and "delegate" in call["tools"]
    assert "HR bosh boshligʻi" in json.dumps(call["system"], ensure_ascii=False)


# test_agents_outside_hr_get_nothing_and_the_tools_ignore_an_agent_argument: not here — the HR app has one department (HR), so no agent outside it to test against.


# ------------------------------------------------------------------ HBB's daily report
def test_the_daily_report_is_counts_sent_privately_to_hr_managers_only(tmp_path, now):
    gw, api, engine, trainee, lesson_id = setup(tmp_path)
    tick(engine)
    said = engine.hub.commands[f"{PKG}:report"]([])
    assert said == "HR daily report sent to 2"                  # Malika (role: hr.head) and Aziz (people:, can_ask hr)
    report = told(gw, BOSS)[-1]
    assert told(gw, HR)[-1] == report and told(gw, OWNER) == []           # not the owner, who asks everyone
    assert report.startswith("HR kunlik hisobot — 2026-11-17") and "oʻqiyapti 1" in report
    assert "Kassir" not in report and "Malika" not in report
    assert all(not str(p["chat_id"]).startswith("-") for m, p in gw.sent if m == "sendMessage")    # never a group
    assert told(gw, TRAINEE)[-1] != report
    engine._local.agent = "hr.head"
    try:
        summary = engine._impl(PKG)["daily_summary"]()
        onboarding = engine._impl(PKG)["onboarding_summary"]()
    finally:
        engine._local.agent = None
    from test_hr_agents import forbidden_keys, names_in
    assert forbidden_keys(summary) == [] and forbidden_keys(onboarding) == []
    assert "Kassir Bir" not in json.dumps(summary, ensure_ascii=False) and names_in(summary) == []
    assert summary["onboarding"]["active"] == 1 and summary["recruiting"]["available"] is True
