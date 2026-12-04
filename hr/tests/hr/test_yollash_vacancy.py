"""The recruiter looks for the company's OWN open vacancies, not random job seekers (the owner, 2026-11-19: «сделай чтобы
рекрутер искал кандидатов по нашим вакансиям а не рандом»; yollash/vacancies.py). No open vacancy → nothing is read,
searched, discovered or drafted; a post or resume is kept only when it fits one open vacancy, and the card keeps which
and why; a closed vacancy stops its search and its waiting messages; the first message names the vacancy; the
discovery keeps only groups of the vacancies' professions and cities; the home page's applicants are people who
applied, not people found. Fakes only: no Telegram, no hh, no model. Every name is invented."""

from __future__ import annotations

import json
from typing import Any, Dict, List

import pytest

from hrapp.apps.hr.recruitment.models import Candidate, Job, JobStatus
from hrapp.apps.hr.recruitment.yollash import discover, interview, outreach, records, runner, vacancies
from hrapp.apps.hr.recruitment.yollash_models import (CandidateCard, OutreachMessage, OutreachStatus, RecruitingEvent,
                                                        SourceKind, SourcingSource)
from hrapp.runtime.llm import ScriptedLLM

from test_recruitment import _fresh_throttle, account, browser, get  # noqa: F401 (an autouse fixture)
from test_yollash import FakeAccount, _company_clock, at, started, tg_search  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _tg_search_on():
    """Every test here is about the Telegram search: HR has switched it on (it is off by default since 30.11)."""
    tg_search(True)

DENTIST = {"id": 11, "text": "#rezyume Стоматолог-терапевт, 5 лет опыта, Ташкент", "author_id": 5101,
           "author_username": "dent_x", "author_name": "", "link": ""}
DESIGNER = {"id": 12, "text": "#rezyume 3D dizayner, Blender, 3 yil tajriba, Toshkent", "author_id": 5102,
            "author_username": "blend_y", "author_name": "", "link": ""}


def vacancy(title: str = "3D dizayner", status: str = JobStatus.ACTIVE, **kw: Any) -> Job:
    return Job.objects.create(title=title, status=status,
                              description=kw.pop("description", "<p>Blender, 3ds Max. Grafik 5/2, 10:00–19:00. "
                                                                "Maosh 8 mln soʻm.</p>"), **kw)


def source(handle: str = "@ish_kanal") -> SourcingSource:
    return SourcingSource.objects.create(kind=SourceKind.TG_CHANNEL, handle=handle)


# ------------------------------------------------------------------ no open vacancy: nothing runs

def test_no_open_vacancy_no_search_no_discovery_no_drafts(started):
    vacancy(status=JobStatus.CLOSED)
    vacancy("Kassir", status=JobStatus.UNACTIVE)
    source()
    acc = FakeAccount({"ish_kanal": [DESIGNER]})
    acc.search_chats = lambda q, limit=20: [{"username": "dizayn_ish", "title": "Dizayn ish Toshkent"}]
    asked: List[Dict[str, Any]] = []
    assert outreach.telegram_tick(acc, None)["paused"] == outreach.NO_VACANCY and acc.joined == []
    assert outreach.hh_tick(lambda **kw: asked.append(kw) or {"items": []})["paused"] == outreach.NO_VACANCY and asked == []
    assert discover.discover_tick(acc)["paused"] == "no open vacancy" and discover.queries() == []
    assert Candidate.objects.count() == 0 and OutreachMessage.objects.count() == 0
    assert outreach.paused() == outreach.NO_VACANCY
    state = runner.vacancy_gate("")                                         # said once, in the log, on a change
    assert state and runner.vacancy_gate(state) == state
    assert RecruitingEvent.objects.filter(kind="sourcing.paused").count() == 1


# ------------------------------------------------------------------ a lead must fit one open vacancy

def test_a_lead_without_a_matching_open_vacancy_is_dropped(started):
    vacancy()
    source()
    acc = FakeAccount({"ish_kanal": [DENTIST, DESIGNER]})
    out = outreach.telegram_tick(acc, None)                                 # no model: the code matches the title
    assert out["read"] == 2 and out["leads"] == 1
    card = CandidateCard.objects.get()
    assert card.telegram_username == "blend_y" and card.vacancy.title == "3D dizayner"
    assert "3d" in card.match_reason and card.candidate.job is None          # found, not an application
    assert not CandidateCard.objects.filter(telegram_username="dent_x").exists()     # fits nothing: not saved


def test_the_model_names_the_vacancy_and_an_id_it_made_up_fits_nothing(started):
    job = vacancy()
    source()
    llm = ScriptedLLM([json.dumps({"job_seeker": True, "headline": "Stomatolog", "skills": "", "city": "Toshkent",
                                   "vacancy_id": None, "reason": ""}),
                       json.dumps({"job_seeker": True, "headline": "3D dizayner", "skills": "Blender", "city": "Toshkent",
                                   "vacancy_id": 999999, "reason": "made up"})])
    acc = FakeAccount({"ish_kanal": [DENTIST, DESIGNER]})
    assert outreach.telegram_tick(acc, interview.Model(llm, "m"))["leads"] == 0
    seen = json.dumps([c["messages"] for c in llm.calls], ensure_ascii=False)
    assert "<vacancies>" in seen and f"id: {job.id}" in seen and "3D dizayner" in seen      # the reader saw the vacancy
    assert Candidate.objects.count() == 0

    source("@ikkinchi")
    llm2 = ScriptedLLM([json.dumps({"job_seeker": True, "headline": "3D dizayner", "skills": "Blender", "city": "Toshkent",
                                    "vacancy_id": job.id, "reason": "Blender va 3 yil 3D tajriba"}),
                        json.dumps({"text": "Salom!"})])
    acc2 = FakeAccount({"ikkinchi": [dict(DESIGNER, id=13, author_id=5103, author_username="blend_z")]})
    assert outreach.telegram_tick(acc2, interview.Model(llm2, "m"))["leads"] == 1
    card = CandidateCard.objects.get()
    assert card.vacancy_id == job.id and card.match_reason == "Blender va 3 yil 3D tajriba"


def test_hh_searches_each_open_vacancy_and_keeps_only_fitting_resumes(started):
    job = vacancy()
    asked: List[Dict[str, Any]] = []

    def search(**kw):
        asked.append(kw)
        return {"items": [{"title": "3D dizayner (Blender)", "url": "https://hh.uz/resume/31", "city": "Toshkent"},
                          {"title": "Buxgalter", "url": "https://hh.uz/resume/32", "city": "Toshkent"}]}
    assert outreach.hh_tick(search, moment=1000.0) == {"leads": 1}
    assert asked == [{"text": "3D dizayner", "city": None, "per_page": 20}]
    card = CandidateCard.objects.get()
    assert card.vacancy_id == job.id and card.match_reason.startswith("hh:") and card.origin == "HH"
    assert outreach.hh_tick(search, moment=1500.0) == {"leads": 0} and len(asked) == 1      # once an hour per vacancy


# ------------------------------------------------------------------ a closed vacancy stops everything for it

def test_a_closed_vacancy_stops_its_search_and_its_waiting_messages(started):
    job = vacancy()
    source()
    acc = FakeAccount({"ish_kanal": [DESIGNER]})
    outreach.telegram_tick(acc, None)
    msg = OutreachMessage.objects.get()
    assert msg.status == OutreachStatus.DRAFT
    Job.objects.filter(id=job.id).update(status=JobStatus.CLOSED)
    assert outreach.approve([msg.id], None) == 0
    assert OutreachMessage.objects.get(id=msg.id).error == outreach.VACANCY_CLOSED
    acc.posts_by = {"ish_kanal": [dict(DESIGNER, id=20, author_id=5110, author_username="blend_new")]}
    assert outreach.telegram_tick(acc, None)["paused"] == outreach.NO_VACANCY           # its search stopped
    with pytest.raises(outreach.Refused) as refused:
        outreach.draft(msg.candidate, None)
    assert refused.value.code in ("vacancy_closed", "waiting", "blocked")


def test_stop_closed_blocks_what_waits_and_send_due_never_sends_it(started):
    job = vacancy()
    other = vacancy("UI/UX dizayner", description="<p>Figma</p>")
    source()
    outreach.telegram_tick(FakeAccount({"ish_kanal": [DESIGNER]}), None)
    msg = OutreachMessage.objects.get()
    outreach.approve([msg.id], None)
    Job.objects.filter(id=job.id).update(status=JobStatus.CLOSED)
    acc = FakeAccount({})
    assert outreach.send_due(acc, at(10)) == f"blocked: {outreach.VACANCY_CLOSED}" and acc.sent == []
    assert outreach.paused() is None and other.status == JobStatus.ACTIVE                # the other one still searches
    c = outreach._reserve_card(origin="TELEGRAM", ref="tg:q:1", url="", first_name="", headline="3D", username="w8",
                               vacancy_id=job.id, reason="x")
    Job.objects.filter(id=job.id).update(status=JobStatus.ACTIVE)
    m2 = outreach.draft(c, None)
    Job.objects.filter(id=job.id).update(status=JobStatus.CLOSED)
    assert outreach.stop_closed() == 1
    assert OutreachMessage.objects.get(id=m2.id).status == OutreachStatus.BLOCKED


# ------------------------------------------------------------------ the first message names the vacancy

def test_the_draft_names_the_vacancy(started):
    vacancy()
    source()
    llm = ScriptedLLM([json.dumps({"job_seeker": True, "headline": "3D dizayner", "skills": "Blender", "city": "Toshkent"}),
                       json.dumps({"text": "Salom! Sizga bir ish taklifimiz bor, qiziqmi?"})])   # vague: not used
    outreach.telegram_tick(FakeAccount({"ish_kanal": [DESIGNER]}), interview.Model(llm, "m"))
    text = OutreachMessage.objects.get().text
    assert "3D dizayner" in text and "5/2" in text and "8 mln" in text and "bezovta" not in text
    system = llm.calls[1]["system"] if "system" in llm.calls[1] else json.dumps(llm.calls[1], ensure_ascii=False)
    assert "<vacancy>" in json.dumps(llm.calls[1], ensure_ascii=False) and "name it concretely" in str(system)


def test_a_model_draft_that_names_the_vacancy_is_kept(started):
    vacancy()
    source()
    llm = ScriptedLLM([json.dumps({"job_seeker": True, "headline": "3D dizayner", "skills": "Blender", "city": "Toshkent"}),
                       json.dumps({"text": "Salom! Toshkentdagi ofisimizga 3D dizayner kerak, 5/2. Qiziqsa aytib beraymi?"})])
    outreach.telegram_tick(FakeAccount({"ish_kanal": [DESIGNER]}), interview.Model(llm, "m"))
    assert OutreachMessage.objects.get().text.startswith("Salom! Toshkentdagi ofisimizga 3D dizayner kerak")


# ------------------------------------------------------------------ discovery: only the vacancies' groups

def test_discovery_keeps_only_groups_of_the_vacancies_and_respects_the_join_switch(started):
    vacancy()
    asked: List[str] = []

    def search_chats(q, limit=20):
        asked.append(q)
        return [{"username": "dizayner_ishlari", "title": "Dizayner ishlari", "members": 900},
                {"username": "stomatolog_vakansiya", "title": "Stomatolog vakansiyalari", "members": 500},
                {"username": "dizayn_mem", "title": "Dizayn memlar", "members": 50}]        # not a jobs group
    acc = FakeAccount({})
    acc.search_chats = search_chats
    s = records.settings()
    s.auto_join_found = False
    s.save()
    out = discover.discover_tick(acc)
    assert out["added"] == 1 and asked and all("3D dizayner" in q or "ish " in q or "vakansiya " in q for q in asked)
    found = SourcingSource.objects.get()
    assert found.handle == "@dizayner_ishlari" and found.enabled is False                  # waits for HR's switch
    assert not any(w in " ".join(asked) for w in ("ish bor", "ищу работу"))                # no random job words


# ------------------------------------------------------------------ the cabinet: found people under their vacancy

def test_the_reserve_shows_people_under_their_vacancy_and_applicants_are_not_found_people(started):
    job = vacancy()
    source()
    outreach.telegram_tick(FakeAccount({"ish_kanal": [DESIGNER]}), None)
    account("hr_res", "hr.recruitment.view")
    body = get(browser("hr_res"), "reserve").json()
    row = body["items"][0]
    assert (row["vacancyId"], row["vacancyTitle"], row["vacancyOpen"]) == (job.id, "3D dizayner", True)
    assert row["matchReason"] and body["vacancies"] == [{"id": job.id, "title": "3D dizayner", "open": True, "count": 1}]
    assert body["openVacancies"][0]["title"] == "3D dizayner" and body["searchPaused"] == ""
    assert get(browser("hr_res"), "reserve", vacancyId="none").json()["items"] == []
    from hrapp.apps.hr.core_views import _applicants
    assert Candidate.objects.count() == 1 and _applicants() == 0           # found ≠ applied


def test_old_drafts_are_counted_in_a_dry_run_and_left_as_they_are(started):
    vacancy()
    a = outreach._reserve_card(origin="TELEGRAM", ref="tg:o:1", url="", first_name="", headline="Grafik dizayner",
                               username="old_one")
    b = outreach._reserve_card(origin="TELEGRAM", ref="tg:o:2", url="", first_name="", headline="Stomatolog",
                               username="old_two")
    outreach.draft(a, None)
    outreach.draft(b, None)
    out = outreach.rematch_waiting()
    assert (out["waiting"], out["matched"], out["unmatched"]) == (2, 1, 1) and out["byVacancy"] == {"3D dizayner": 1}
    assert set(OutreachMessage.objects.values_list("status", flat=True)) == {"DRAFT"}       # a dry run changes nothing
    assert CandidateCard.objects.filter(vacancy__isnull=False).count() == 0
    applied = outreach.rematch_waiting(apply=True)
    assert applied["matched"] == 1
    assert OutreachMessage.objects.get(candidate=a).text.count("3D dizayner") == 1
    assert OutreachMessage.objects.get(candidate=b).status == OutreachStatus.CANCELLED
    assert Candidate.objects.count() == 2                                   # nothing deleted


def test_vacancy_words_read_latin_and_cyrillic_alike():
    v = vacancies.Vacancy(id=1, title="UI/UX dizayner", city="Tashkent", tokens=["dizayner"])
    assert vacancies.match("Ищу работу дизайнером", [v])[0] is v
    assert vacancies.match("Дизайнер, Самарканд", [v], city="Самарканд") is None           # another city
    assert vacancies.match("dizayner", [v], city="Toshkent") is not None
