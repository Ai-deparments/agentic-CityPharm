"""The candidate search over the whole reserve (2026-11-27: asked «rezervda dasturchi bormi?», HR's agent read the newest
20 cards of 87 and said it could not tell about the rest — the programmers were the two oldest), the index that keeps
itself current (the owner: «сделай автоиндексирование чанков, чтобы данные попадали всегда в поиск»), and the radar
that kept other companies' adverts as candidates on «Dasturchi (test)». Every name and number here is invented."""

from __future__ import annotations

from typing import Any, Dict, List

import pytest
from django.db import connection

from hrapp.apps.hr.agents import full, reserve
from hrapp.apps.hr.recruitment import candidate_index, candidate_search
from hrapp.apps.hr.recruitment.models import (Candidate, CandidateChunk, CandidateComment, CandidateSearchState, Job,
                                                JobStatus)
from hrapp.apps.hr.recruitment.yollash import cards, outreach, vacancies
from hrapp.apps.hr.recruitment.yollash.understand import employer_ad
from hrapp.apps.hr.recruitment.yollash_models import CandidateCard, InterviewAnswer, InterviewSession

pytestmark = pytest.mark.django_db

DEVS = [("Aziz", "Python developer", "Django, PostgreSQL"), ("Barno", "Программист 1С", ""),
        ("Davron", "Frontend dasturchi", "React, TypeScript"), ("Elyor", "Дастурчи", ""),
        ("Farrux", "Backend razrabotchik", "Go")]
OTHERS = ["Sotuvchi", "Haydovchi", "Buxgalter", "Kassir", "Omborchi", "Kuryer", "Oshpaz", "Qorovul", "Farrosh",
          "Продавец-консультант", "Водитель", "Бухгалтер"]


def _card(i: int, name: str, headline: str, skills: str = "", summary: str = "") -> Candidate:
    return outreach._reserve_card(origin="TELEGRAM", ref=f"tg:test:{i}", url="", first_name=name, headline=headline,
                                  skills=skills, summary=summary, username=f"user_{i:04d}")


@pytest.fixture
def big_reserve():
    from hrapp.apps.hr.recruitment import services as rs
    rs.ensure_system_stages()
    made: Dict[str, Candidate] = {}
    made["Aziz"] = _card(1, *DEVS[0])                     # the two OLDEST cards are programmers (K-1, K-2 in the incident)
    made["Barno"] = _card(2, *DEVS[1])
    for i in range(3, 125):                               # 122 others, three more programmers deep inside
        if i == 40:
            made["Davron"] = _card(i, *DEVS[2])
        elif i == 77:
            made["Elyor"] = _card(i, *DEVS[3])
        elif i == 111:
            made["Farrux"] = _card(i, *DEVS[4])
        else:
            role = OTHERS[i % len(OTHERS)]
            _card(i, f"Ism{i}", role, summary=f"{role} boʻlib {i % 7 + 1} yil ishlaganman")
    return made


def names(out: Dict[str, Any]) -> List[str]:
    return [p["name"] for p in out.get("people") or []]


def find(**kw: Any) -> Dict[str, Any]:
    return reserve.find(None, **kw)


# ------------------------------------------------------------------ the whole reserve, any language
def test_a_programmer_is_found_wherever_they_are_in_the_reserve(big_reserve):
    assert Candidate.objects.filter(job__isnull=True).count() == 124
    out = find(what="rezervda dasturchi bormi?")
    assert out["pool"] == "reserve" and out["searched"] == 124            # everyone was searched, not the newest 20
    assert out["total"] == 5 and set(names(out)) == {n for n, _, _ in DEVS}
    assert "Aziz" in names(out) and "Barno" in names(out)                 # the oldest two, as in the incident
    assert out["complete"] is True and "never say you could not see" in out["note"]
    page = find(what="dasturchi", pool="reserve", limit=2)
    assert page["total"] == 5 and page["shown"] == 2 and page["next_offset"] == 2 and page["complete"] is False
    rest = find(what="dasturchi", pool="reserve", limit=20, offset=2)
    assert len(set(names(page)) | set(names(rest))) == 5 and rest["complete"] is True


@pytest.mark.parametrize("question", ["программист", "Есть ли в резерве программисты?", "developer", "programmer",
                                      "дастурчи", "IT", "is there a developer in the reserve?"])
def test_any_script_and_language_finds_the_same_people(big_reserve, question):
    out = find(what=question, pool="reserve")
    assert set(names(out)) == {n for n, _, _ in DEVS}, (question, names(out))


@pytest.mark.parametrize("question", ["dasturchilar", "dasturchini", "dasturchilarni topib ber", "программистов",
                                      "разработчика"])
def test_endings_are_understood(big_reserve, question):
    assert set(names(find(what=question, pool="reserve"))) == {n for n, _, _ in DEVS}, question


def test_without_words_the_total_is_the_whole_reserve_and_what_they_want(big_reserve):
    out = find(pool="reserve", limit=20)
    assert out["total"] == 124 and out["shown"] == 20 and out["next_offset"] == 20
    wants = {r["position"]: r["people"] for r in out["by_position"]}
    assert sum(out["people"] for out in out["by_position"]) <= 124 and wants["Sotuvchi"] >= 9
    assert "searches everyone" in out["note"]


def test_the_matched_passage_is_given_and_skills_count(big_reserve):
    out = find(what="react", pool="reserve")
    assert names(out) == ["Davron"] and out["people"][0]["matched_in"] == ["skills"]
    assert "React" in out["people"][0]["why"]["text"]


def test_hr_search_and_the_reserve_page_search_read_the_index_too(big_reserve):
    acc = full.Access(True)
    found = full.search(acc, "программист", sections=["recruitment"])
    assert {c["candidate"] for c in found["candidates"]} == {n for n, _, _ in DEVS} and found["candidates_total"] == 5
    items = cards.reserve({"search": "dasturchi"})["items"]
    assert {big_reserve[n].id for n, _, _ in DEVS} <= {i["id"] for i in items}
    assert len(items) == 5


def test_age_and_sex_are_never_searchable():
    _card(1, "Malika", "Sotuvchi", summary="25 yoshdaman, ayolman, turmush qurganman. 3 yil kiyim doʻkonida sotuvchi")
    assert find(what="sotuvchi")["total"] == 1
    for word in ("ayol", "yosh", "25", "turmush", "женщина"):
        assert find(what=word)["total"] == 0, word
    text = " ".join(CandidateChunk.objects.values_list("search_text", flat=True))
    assert "yosh" not in text and "ayol" not in text and "kiyim" in text


def test_a_name_is_never_found_by_a_roles_synonym():
    _card(1, "Sotvoldi", "Haydovchi")
    assert find(what="Sotvoldi")["total"] == 1
    assert find(what="sotuvchi")["total"] == 0                            # «sotuv…» is a role, never a name's start


def test_access_is_unchanged_nobody_else_reads_the_reserve():
    assert full.access(None, "recruitment")["refused"] is True
    assert full.access({"name": "X", "telegram_id": 5, "owner": True, "in_group": True}, "recruitment")["refused"] is True
    assert full.access({"name": "Begona", "telegram_id": 1003, "can_ask": ["hr"]}, "recruitment")["refused"] is True
    assert isinstance(full.access({"name": "Egasi", "telegram_id": 1001, "owner": True}, "recruitment"), full.Access)


# ------------------------------------------------------------------ the index keeps itself current
def _chunks(c: Candidate) -> Dict[str, str]:
    return {k: t for k, t in CandidateChunk.objects.filter(candidate=c).values_list("kind", "search_text")}


def test_every_write_path_indexes_on_commit_without_a_search(django_capture_on_commit_callbacks):
    from hrapp.apps.hr.recruitment import services as rs
    rs.ensure_system_stages()
    with django_capture_on_commit_callbacks(execute=True):
        c = _card(1, "Gulnora", "Kassir")                               # a new card
    assert "kassir" in _chunks(c)["position"] and CandidateSearchState.objects.filter(candidate=c).exists()
    with django_capture_on_commit_callbacks(execute=True):              # a bulk update: no signal, the queryset marks it
        CandidateCard.objects.filter(candidate=c).update(headline="Python dasturchi")
    assert _chunks(c)["position"] == "python dasturchi"
    with django_capture_on_commit_callbacks(execute=True):              # a note
        CandidateComment.objects.create(candidate=c, body="Telefonda gaplashdik, Figma biladi", at=c.created_at)
    assert "figma" in _chunks(c)["note"]
    job = Job.objects.create(title="Sotuvchi-konsultant", status=JobStatus.ACTIVE)
    with django_capture_on_commit_callbacks(execute=True):              # put on a vacancy (the page's own assign)
        cards.assign(_caller(), c.id, {"jobId": job.id})
    assert "sotuvchi" in _chunks(c)["vacancy"]
    session = InterviewSession.objects.create(candidate=c, job=job, started_at=c.created_at)
    with django_capture_on_commit_callbacks(execute=True):              # answers made in bulk
        InterviewAnswer.objects.bulk_create([InterviewAnswer(session=session, position=0, question="Tajriba?",
                                                             answer="Korzinkada 2 yil merchandayzer")])
    assert "korzinkada" in _chunks(c)["answer"] and "tajriba" not in _chunks(c)["answer"]    # never the question
    found = candidate_search.search("merchandayzer", fresh=False)       # straight from the index: nothing flushed here
    assert [r["id"] for r in found["rows"]] == [c.id]
    with django_capture_on_commit_callbacks(execute=True):              # a delete removes what it fed
        CandidateComment.objects.filter(candidate=c).delete()
    assert "note" not in _chunks(c)
    with django_capture_on_commit_callbacks(execute=True):
        Candidate.objects.filter(id=c.id).delete()
    assert not CandidateChunk.objects.filter(candidate_id=c.id).exists()
    assert not CandidateSearchState.objects.filter(candidate_id=c.id).exists()


def test_a_save_of_unsearched_fields_rewrites_nothing(django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        c = _card(1, "Jasur", "Kassir")
    before = CandidateSearchState.objects.get(candidate=c)
    with django_capture_on_commit_callbacks(execute=True) as hooks:
        CandidateCard.objects.filter(candidate=c).update(notice="HIRED")
    assert hooks == [] and CandidateSearchState.objects.get(candidate=c).indexed_at == before.indexed_at


def test_the_reconciler_repairs_a_stale_or_missing_index():
    a = _card(1, "Lola", "Dizayner")
    b = _card(2, "Rustam", "Kassir")
    candidate_index.flush(connection.alias)
    with connection.cursor() as cur:                                     # behind the code's back: a stale chunk …
        cur.execute("UPDATE hr_candidate_chunk SET search_text = 'eskirgan' WHERE candidate_id = %s", [a.id])
        cur.execute("UPDATE hr_candidate_search_state SET indexed_at = indexed_at - interval '1 hour' "
                    "WHERE candidate_id = %s", [a.id])                   # … built before the card's last change …
        cur.execute("DELETE FROM hr_candidate_search_state WHERE candidate_id = %s", [b.id])      # … and a lost one
        cur.execute("DELETE FROM hr_candidate_chunk WHERE candidate_id = %s", [b.id])
    assert set(candidate_index.changed(connection.alias)) == {a.id, b.id}
    done = candidate_index.reconcile(connection.alias)
    assert done == {"checked": 2, "rewritten": 2}
    assert "dizayner" in _chunks(a)["position"] and "kassir" in _chunks(b)["position"]
    assert candidate_index.changed(connection.alias) == []
    with connection.cursor() as cur:                                     # what no timestamp shows: the daily digest check
        cur.execute("UPDATE hr_candidate_search_state SET digest = 'x' WHERE candidate_id = %s", [a.id])
        cur.execute("UPDATE hr_candidate_chunk SET search_text = 'eskirgan' WHERE candidate_id = %s", [a.id])
    assert candidate_index.reconcile(connection.alias)["rewritten"] == 0
    assert candidate_index.sweep(connection.alias)["rewritten"] == 1 and "dizayner" in _chunks(a)["position"]


def test_a_database_from_before_the_index_is_searched_whole():
    a = _card(1, "Nodir", "Haydovchi")
    candidate_index.flush(connection.alias)
    CandidateChunk.objects.all().delete()
    CandidateSearchState.objects.all().delete()
    assert names(find(what="водитель")) == ["Nodir"]                    # the search fills what was never chunked
    assert CandidateSearchState.objects.filter(candidate=a).exists()


def _caller():
    from hrapp.apps.hr.access import HrCaller
    return HrCaller(user_id=None, employee=None, scope="ALL", is_operator=True)


# ------------------------------------------------------------------ the radar: adverts are not candidates
ADVERTS = [
    "⛔️ E'lon muddati tugagan\nHaydovchi kerak! Ish haqi 6 mln. Rezyumeni yuboring @hr_firma",
    "Tashkilot: «Orzu Savdo» MChJ\nLavozim: Buxgalter\nTalablar: 1C, 3 yil tajriba\nRezyume: @orzu_hr",
    "#vakansiya Dasturchi kerak (Python). Biz taklif qilamiz: rasmiy ish, oylik 10 mln. Rezyume yuboring",
    "Требуется водитель кат. B. Требования: стаж от 3 лет. Резюме отправлять @logist_uz",
    "Ish qidiryapsizmi? Ishga taklif qilamiz: test topshirish orqali. Rezyume: @kadrlar_bot",
    "ТАЛАБЛАР: тажриба 2 йил. Ташкилот: Нур Савдо. Резюме юборинг",
]


@pytest.mark.parametrize("text", ADVERTS)
def test_a_vacancy_advert_never_becomes_a_lead(text):
    job = Job.objects.create(title="Dasturchi (test)", status=JobStatus.ACTIVE)
    open_vacs = [vacancies.profile(job)]

    class Says:                                     # a model that calls it a job seeker fitting the vacancy
        def json(self, system: str, user: str) -> Dict[str, Any]:
            return {"job_seeker": True, "headline": "Dasturchi", "vacancy_id": job.id, "reason": "mos"}
    assert employer_ad(text)
    assert outreach.read_post({"id": 1, "text": text}, None, open_vacs) is None
    assert outreach.read_post({"id": 1, "text": text}, Says(), open_vacs) is None


def test_a_job_seekers_own_post_is_still_a_lead():
    job = Job.objects.create(title="Dasturchi (test)", status=JobStatus.ACTIVE)
    for text in ("#rezyume Ish qidiryapman. Python dasturchi, 2 yil tajriba, Django. Toshkent",
                 "Ищу работу: программист 1С, опыт 3 года",
                 "#rezyume\nKasbim: frontend dasturchi\nTalablar: masofaviy ish"):     # one borrowed word, still a seeker
        assert not employer_ad(text), text
        lead = outreach.read_post({"id": 2, "text": text, "author_id": 55}, None, [vacancies.profile(job)])
        assert lead is not None and lead["vacancy_id"] == job.id, text
        assert "test" not in lead["reason"] and "dasturchi" in lead["reason"].lower() or "Dasturchi" in lead["reason"]


def test_a_note_in_the_vacancys_title_never_matches():
    v = vacancies.profile(Job(id=7, title="Dasturchi (test)", status=JobStatus.ACTIVE))
    assert v.tokens == ["dasturchi"]
    assert vacancies.match("ish qidiryapman, test sinovidan oʻtganman, sotuvchi", [v]) is None
    assert vacancies.match("ish qidiryapman, dasturxon tikaman", [v]) is None           # starts alike, another word
    assert vacancies.match("ish qidiryapman, dasturchilar jamoasida ishlaganman", [v]) is not None
    assert vacancies.match("ищу работу программистом", [v]) is not None                 # the same work, Russian
    k = vacancies.profile(Job(id=8, title="Kassir", status=JobStatus.ACTIVE))
    assert vacancies.match("ish qidiryapman, kassirlik tajribam bor", [k]) is not None
    assert vacancies.match("ish qidiryapman, kassa apparatini taʼmirlayman", [k]) is None
    queries, _ = vacancies.search_terms([v])
    assert all("test" not in q for q in queries)
