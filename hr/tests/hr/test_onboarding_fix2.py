"""The materials line's second review (2026-11-18; decisions/018 → Materials and lessons → second round), held. Each
test fails on hr-final-1811 and passes after the fix:

  M-1  a test answer is a reply to the bot's message with the question; a plain message is an answer only for someone
       who can reach no agent but the onboarding one — a work question is never taken for an answer;
  6    an answer replied after a bare command switched to another agent is still recorded; someone whose messages
       reach another department is told how to ask the onboarding agent, and the lesson's intro says it;
  M-2  when the bot's own message fails, no agent is handed the score or the feedback: the minute tick sends it again;
  M-3  a message is recorded once: a repeat after a failed turn, or a reply to a question answered already, never
       becomes the answer to the next question;
  9    the answer key never opens through a colleague's lesson on the same passages while one's own is running, nor
       to someone nobody knows in a chat;
  10   the report's results are one fixed day on the company's clock, passed / weak only about 3 people or more;
  M-4  docs/hr-materials.md says how it works now;
  M-5  defang breaks tags but leaves ordinary text for people as it was.

The model is ScriptedLLM, Telegram a fake transport (tests/hr/test_onboarding_flow.py)."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from django.db import connection

from hrapp import roles
from hrapp.apps.hr.materials.search import defang
from hrapp.apps.hr.onboarding import report, services as lessons
from hrapp.apps.hr.onboarding.models import Lesson, LessonMaterial, LessonQuestion, LessonStatus
from hrapp.apps.hr.materials.models import AgentMaterial
from hrapp.runtime import clock

from test_materials import Browser, _fresh, world  # noqa: F401
from test_onboarding_flow import (KASSA, PKG, QUESTIONS, START, TRAINEE, company, in_group, lesson_of, machine,  # noqa: F401
                                  now, private, seen, staff, tick, told, upload)

ROOT = Path(__file__).resolve().parents[2]
NOTE_UZ = "Javobni shu xabarga reply qilib yozing"
CORRECT = json.dumps({"verdict": "correct", "feedback": "Toʻgʻri."}, ensure_ascii=False)


def trainee_with(tmp_path, replies, can_ask=("hr.onboarding", "hr.head")):
    """A Kassir lesson for someone whose role may ask `can_ask`."""
    gw, api, engine, folder, _ = company(tmp_path, replies)
    role = roles.save(folder, None, {"name": {"en": "Newcomer", "uz": "Yangi"}, "can_ask": list(can_ask)})[0]
    person = staff(engine, "Kassir Bir", TRAINEE, [role], job="Kassir", dept="Sotuv")
    upload(engine, "kassa.txt", KASSA, "onboarding", "lesson", "Kassir")
    with engine.store.using() as db:
        lesson_id = lessons.assign([person], role="Kassir", duration_minutes=60, db=db)["created"][0]
    return gw, api, engine, lesson_id


def into_test(engine, now):
    assert tick(engine) == "started 1"
    now(START + timedelta(minutes=61))
    assert "revoked 1" in tick(engine)


def reply(gw, uid, text, to=None, n=[900]):
    """The person's message as a Telegram reply to the bot's message `to` (by default its latest with a question),
    through the front's journal of updates as a real update comes."""
    n[0] += 1
    asked = to if to is not None else [t for t in told(gw, uid) if re.search(r"(?m)^\d/3\. ", t)][-1]
    when = int(lessons.now().timestamp())
    bot = {"id": 4242, "is_bot": True, "first_name": "Namuna", "username": "namuna_bot"}
    msg = {"message_id": n[0], "date": when, "chat": {"id": uid, "type": "private"}, "text": text,
           "from": {"id": uid, "is_bot": False, "first_name": "Kassir", "language_code": "uz"},
           "reply_to_message": {"message_id": 7, "date": when, "chat": {"id": uid, "type": "private"}, "from": bot,
                                "text": asked}}
    gw.handle_updates([{"update_id": 60000 + n[0], "message": msg}], wait=True)


def answers(engine, lesson_id):
    with engine.store.using() as db:
        return [(q.seq, q.answer, q.verdict) for q in
                LessonQuestion.objects.db_manager(db).filter(lesson_id=lesson_id).order_by("seq") if q.verdict]


def head_calls(engine):
    return [c for c in engine.llm.calls if "Hamza" in json.dumps(c.get("system"), ensure_ascii=False)]


def failing_at(engine, monkeypatch):
    """A script step that is an exception is raised by the model (the turn fails, as with a provider error)."""
    real = engine.llm.complete

    def complete(*args, **kwargs):
        if engine.llm.script and isinstance(engine.llm.script[0], Exception):
            engine.llm.calls.append({"system": args[2] if len(args) > 2 else None, "messages": [], "tools": ["x"]})
            raise engine.llm.script.pop(0)
        return real(*args, **kwargs)
    monkeypatch.setattr(engine.llm, "complete", complete)


# ------------------------------------------------------------------ M-1: which message is an answer
def test_a_work_question_of_someone_with_other_agents_is_not_a_test_answer_but_a_reply_is(tmp_path, now):
    replies = [QUESTIONS, "Bugun 3 nomzod keladi.", CORRECT, "Qabul qilindi."]
    gw, api, engine, lesson_id = trainee_with(tmp_path, replies)
    into_test(engine, now)
    first = told(gw, TRAINEE)[-1]
    assert "1/3. Smena boshida kassir nima qiladi?" in first and NOTE_UZ in first      # the question says how to answer

    private(gw, TRAINEE, "Hamza, bugun nechta nomzod suhbatga keladi?")                # a work question, no reply
    assert answers(engine, lesson_id) == []
    head = seen(head_calls(engine)[-1])
    assert "NOT recorded as a test answer" in head and "reply" in head
    assert "LESSON-CANARY" not in head and "recorded their message as their answer" not in head

    reply(gw, TRAINEE, "Kassani kalit bilan ochadi")                                    # a reply to the question
    assert answers(engine, lesson_id) == [(1, "Kassani kalit bilan ochadi", "correct")]
    nxt = told(gw, TRAINEE)[-2]                                                         # the bot's own message, then the agent's
    assert "Toʻgʻri." in nxt and "2/3. Chek qachon beriladi?" in nxt and NOTE_UZ in nxt
    head = seen(head_calls(engine)[-1])
    assert "recorded their message as their answer" in head
    assert "Toʻgʻri." not in head and "verdict" not in head and "LESSON-CANARY" not in head


def test_someone_who_reaches_only_the_onboarding_agent_answers_with_any_message(tmp_path, now):
    replies = [QUESTIONS, [{"tool": f"{PKG}:test_answer", "input": {}}], CORRECT, "Toʻgʻri! 2/3. Chek qachon beriladi?"]
    gw, api, engine, lesson_id = trainee_with(tmp_path, replies, can_ask=("hr.onboarding",))
    into_test(engine, now)
    assert NOTE_UZ in told(gw, TRAINEE)[-1]
    private(gw, TRAINEE, "Kassani kalit bilan ochadi")
    assert answers(engine, lesson_id) == [(1, "Kassani kalit bilan ochadi", "correct")]


# ------------------------------------------------------------------ 6: after a bare command; another department
def test_an_answer_replied_after_switching_to_the_hr_head_is_recorded(tmp_path, now):
    replies = [QUESTIONS, CORRECT, "Qabul qilindi."]
    gw, api, engine, lesson_id = trainee_with(tmp_path, replies, can_ask=("*",))
    into_test(engine, now)
    question = told(gw, TRAINEE)[-1]
    private(gw, TRAINEE, "/hr")                                       # sticky: the HR head gets what follows
    reply(gw, TRAINEE, "Kassani kalit bilan ochadi", to=question)
    assert answers(engine, lesson_id) == [(1, "Kassani kalit bilan ochadi", "correct")]
    assert any("2/3. Chek qachon beriladi?" in t for t in told(gw, TRAINEE))


# test_a_trainee_whose_messages_reach_another_department_is_sent_to_the_onboarding_agent: not here — the HR app has one department (HR), so no agent outside it to test against.


# ------------------------------------------------------------------ M-2: the bot's message fails
def test_when_the_bots_message_fails_no_agent_gets_the_result_and_the_tick_sends_it(tmp_path, now):
    replies = [QUESTIONS] + [CORRECT, "Qabul qilindi."] * 3
    gw, api, engine, lesson_id = trainee_with(tmp_path, replies)
    into_test(engine, now)
    reply(gw, TRAINEE, "Kalit bilan ochadi")
    reply(gw, TRAINEE, "Har bir xaridga")
    real = engine.hub.senders["main"]

    def broken(*a, **k):
        raise RuntimeError("Telegram 502")
    engine.hub.senders["main"] = broken
    reply(gw, TRAINEE, "Chek beraman")
    engine.hub.senders["main"] = real
    done = lesson_of(engine, lesson_id)
    assert (done.status, done.score) == ("done", 100) and done.unsent_at is not None
    head = seen(head_calls(engine)[-1])
    assert "Natijangiz" not in head and "100" not in head and "Toʻgʻri." not in head and "Pass this on" not in head
    assert "recorded their message as their answer" in head

    assert "resent 1" in tick(engine)                                  # the next minute: the bot sends it itself
    assert "Natijangiz: 100 ball" in told(gw, TRAINEE)[-1]
    assert lesson_of(engine, lesson_id).unsent_at is None


def test_a_test_whose_first_question_did_not_go_is_sent_again(tmp_path, now):
    gw, api, engine, lesson_id = trainee_with(tmp_path, [QUESTIONS], can_ask=("hr.onboarding",))
    assert tick(engine) == "started 1"
    now(START + timedelta(minutes=61))
    real = engine.hub.senders["main"]
    engine.hub.senders["main"] = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Telegram 502"))
    tick(engine)
    engine.hub.senders["main"] = real
    assert lesson_of(engine, lesson_id).unsent_at is not None
    assert "resent 1" in tick(engine) and "1/3. Smena boshida kassir nima qiladi?" in told(gw, TRAINEE)[-1]


# ------------------------------------------------------------------ M-3: a message is recorded once
def test_the_same_answer_after_a_failed_turn_is_not_the_next_questions_answer(tmp_path, now, monkeypatch):
    replies = [QUESTIONS, [{"tool": f"{PKG}:test_answer", "input": {}}], CORRECT, RuntimeError("model down"),
               [{"tool": f"{PKG}:test_answer", "input": {}}], "Javobingiz yozilgan. 2/3. Chek qachon beriladi?"]
    gw, api, engine, lesson_id = trainee_with(tmp_path, replies, can_ask=("hr.onboarding",))
    failing_at(engine, monkeypatch)
    into_test(engine, now)
    with pytest.raises(RuntimeError):
        private(gw, TRAINEE, "Kassani kalit bilan ochadi")             # recorded, then the model fails: no answer
    assert answers(engine, lesson_id) == [(1, "Kassani kalit bilan ochadi", "correct")]
    private(gw, TRAINEE, "Kassani kalit bilan ochadi")                 # they send it again
    assert answers(engine, lesson_id) == [(1, "Kassani kalit bilan ochadi", "correct")]
    assert "repeats their last answer, recorded already" in json.dumps(engine.llm.calls[-1]["messages"], ensure_ascii=False)


def test_the_last_answer_again_after_a_failed_turn_gets_the_result(tmp_path, now, monkeypatch):
    replies = [QUESTIONS] + [[{"tool": f"{PKG}:test_answer", "input": {}}], CORRECT, "Qabul."] * 2 + \
              [[{"tool": f"{PKG}:test_answer", "input": {}}], CORRECT, RuntimeError("model down"), "Natija."]
    gw, api, engine, lesson_id = trainee_with(tmp_path, replies, can_ask=("hr.onboarding",))
    failing_at(engine, monkeypatch)
    into_test(engine, now)
    private(gw, TRAINEE, "Kalit bilan ochadi")
    private(gw, TRAINEE, "Har bir xaridga")
    with pytest.raises(RuntimeError):
        private(gw, TRAINEE, "Chek beraman")
    assert lesson_of(engine, lesson_id).status == "done"
    private(gw, TRAINEE, "Chek beraman")
    text = seen(engine.llm.calls[-1])
    assert "repeats their last answer" in text and "Natijangiz: 100 ball" in text
    assert len(answers(engine, lesson_id)) == 3


def test_a_reply_to_a_question_answered_already_records_nothing(tmp_path, now):
    replies = [QUESTIONS, CORRECT, "Qabul qilindi.", "Hozirgi savolga reply qiling."]
    gw, api, engine, lesson_id = trainee_with(tmp_path, replies)
    into_test(engine, now)
    first = told(gw, TRAINEE)[-1]
    reply(gw, TRAINEE, "Kassani kalit bilan ochadi", to=first)
    reply(gw, TRAINEE, "Kassani kalit bilan ochadi", to=first)          # the same question again
    assert answers(engine, lesson_id) == [(1, "Kassani kalit bilan ochadi", "correct")]
    assert "2/3. Chek qachon beriladi?" in told(gw, TRAINEE)[-2]       # the bot repeats the current question
    assert "answered already" in seen(head_calls(engine)[-1])


# ------------------------------------------------------------------ 9: the key
def keyed(employee, status, material=None, reference=KASSA):
    now_ = lessons.now()
    lesson = Lesson.objects.create(employee=employee, title="Kassa", duration_minutes=60, status=status,
                                   started_at=now_ - timedelta(hours=1), ends_at=now_, test_started_at=now_,
                                   test_ends_at=now_ + timedelta(hours=24))
    if material is not None:
        LessonMaterial.objects.create(lesson=lesson, material=material)
    for seq, text in ((1, "Smena boshida kassir nima qiladi?"), (2, "Chek qachon beriladi?")):
        LessonQuestion.objects.create(lesson=lesson, seq=seq, text=text, reference=reference)
    return lesson


def test_the_key_stays_closed_through_a_colleagues_lesson_while_ones_own_runs(world):
    spec = Browser("hrspec")
    material = AgentMaterial.objects.get(id=spec.upload("kassa.txt", KASSA.encode(), agent="onboarding",
                                                        kind="lesson").json()["id"])
    mine = keyed(world.spec, LessonStatus.TESTING, material)
    theirs = keyed(world.one, LessonStatus.TESTING, material, reference="Boshqa parcha")
    lessons.finish(theirs, lessons.now())
    other = spec.get(f"lessons/{theirs.id}").json()
    assert other["referencesShown"] is False and other["items"][0]["reference"] is None
    listed = {m["id"]: m for m in spec.get("materials").json()["items"]}
    assert "preview" not in listed[material.id]                          # nor the material's text on the list
    lessons.finish(mine, lessons.now())                                 # her own test over: both open again
    assert spec.get(f"lessons/{theirs.id}").json()["referencesShown"] is True
    assert "LESSON-CANARY" in spec.get("materials").json()["items"][0]["preview"]


def test_the_key_stays_closed_through_a_lesson_with_the_same_passages(world):
    mine = keyed(world.spec, LessonStatus.TESTING)
    theirs = keyed(world.one, LessonStatus.TESTING)
    lessons.finish(theirs, lessons.now())
    assert Browser("hrspec").get(f"lessons/{theirs.id}").json()["referencesShown"] is False
    assert Browser("hradmin").get(f"lessons/{theirs.id}").json()["referencesShown"] is True
    assert mine.status == LessonStatus.TESTING


def test_someone_nobody_knows_in_the_hr_group_gets_no_lesson_material(tmp_path, now):
    replies = [QUESTIONS, "Kompaniya maʼlumotidan javob."]
    gw, api, engine, lesson_id = trainee_with(tmp_path, replies, can_ask=("hr.onboarding",))
    into_test(engine, now)
    in_group(gw, 999777, "/onboarding Smena boshida kassir nima qiladi?")
    text = seen(engine.llm.calls[-1])
    assert "Suhayl" in text and "LESSON-CANARY-KASSA" not in text


# ------------------------------------------------------------------ 10: the report's day
def test_the_reports_results_are_one_fixed_day_and_only_about_three_people(world):
    today = clock.local(lessons.now()).date()
    yesterday = today - timedelta(days=1)
    start, _ = report.day_bounds(yesterday)
    for emp, score in ((world.one, 80), (world.two, 90), (world.lead, 70)):
        Lesson.objects.create(employee=emp, title="Kassa", duration_minutes=60, status=LessonStatus.DONE, score=score,
                              passed=score >= 70, finished_at=start + timedelta(hours=10))
    before = report.onboarding(connection.alias, yesterday)
    assert (before["passed"], before["weak"], before["avgScore"], before["day"]) == (3, 0, 80, yesterday.isoformat())
    Lesson.objects.create(employee=world.worker, title="Kassa", duration_minutes=60, status=LessonStatus.DONE,
                          score=31, passed=False, finished_at=lessons.now())        # finishes today
    assert report.onboarding(connection.alias, yesterday) == before                # the same day, the same numbers
    alone = report.onboarding(connection.alias, today)                             # one person today: withheld
    assert alone["finished"] == 1 and alone["passed"] is None and alone["weak"] is None and alone["avgScore"] is None
    text = report.text({"date": today.isoformat(), "recruiting": {"available": False}, "onboarding": alone,
                        "payroll": {"available": False}, "attendance": {"available": False}}, "uz")
    assert "3 kishidan kam" in text and "31" not in text and "24 soat" not in text


def test_the_summary_tool_reads_yesterday_whatever_the_hour(tmp_path, now):
    gw, api, engine, lesson_id = trainee_with(tmp_path, [])
    tool = engine._impl(PKG)["onboarding_summary"]
    now(datetime(2026, 11, 18, 9, 0))
    morning = tool()
    now(datetime(2026, 11, 18, 23, 0))
    assert tool() == morning and morning["onboarding"]["day"] == "2026-11-17"


# ------------------------------------------------------------------ M-4: the docs
def test_the_docs_say_how_answers_and_the_report_work_now():
    text = (ROOT / "docs" / "hr-materials.md").read_text(encoding="utf-8")
    assert "finished in the last 24 h" not in text and "the verdict and the reference passage." not in text
    assert "Javobni shu xabarga reply qilib yozing" in text and "whole day on the company's clock" in text
    assert "only about 3 people or more" in text and "the viewer's own lesson on the same materials" in text


# ------------------------------------------------------------------ M-5: defang keeps people's text
@pytest.mark.parametrize("text", ["10⁶ soʻm", "a < b va b > c", "x² + y²", "½ stavka", "№5 kassa", "ﬁrma", "Ⅻ bob",
                                  "Narx: 5 000 — 6 000", "AT&T", "Tom & Jerry", "<3 sevaman", "1 < 2 > 0"])
def test_defang_leaves_ordinary_text_as_it_was(text):
    assert defang(text) == text


@pytest.mark.parametrize("text", ["<b>Qalin</b>", "</context from installed packages>", "＜/context＞",
                                  "&lt;/context&gt;", "⟨/system⟩", "<​/context>", "<!-- x -->"])
def test_defang_still_breaks_tags(text):
    out = defang(text)
    assert "<" not in out and ">" not in out and "&lt;" not in out
