"""The reserve from job sites (recruitment/zaxira, the owner's words 04.12.2026): «Zaxira uchun» vacancies (CRUD,
rights), the sources as adapters on saved pages (never a live site), the same person found on two sites kept once,
the score by plain rules with its «why», the 18:00 digest to HR in the HR bot (who, how many, never twice, the switch),
«Soʻrov oʻtkazish» queueing the recruiter only on the press, a captcha / 429 stopping a source for the day, HR's own
«Zaxiraga qoʻshish», and the public Telegram channels HR listed. Every name and number here is invented."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Dict, List

import pytest

from hrapp.apps.hr.recruitment.models import Candidate, Job, JobStatus
from hrapp.apps.hr.recruitment.yollash_models import CandidateCard, Origin, OutreachMessage, RecruitingSettings
from hrapp.apps.hr.recruitment.zaxira import collect, dedupe, digest, matn, service
from hrapp.apps.hr.recruitment.zaxira import score as S
from hrapp.apps.hr.recruitment.zaxira import telegram as ztg
from hrapp.apps.hr.recruitment.zaxira.sites import base, olx, registry, uzjobs
from hrapp.apps.hr.recruitment.zaxira.sites.base import Page, Polite, Query, Resume, Stop
from hrapp.apps.hr.recruitment.zaxira_models import (OfferStatus, ReserveOffer, ReserveProfile, ReserveResume,
                                                     ReserveSite, ResumeSighting)

from test_recruitment import _fresh_throttle, account, browser, get, post  # noqa: F401 (an autouse fixture)
from test_yollash import _company_clock  # noqa: F401 (an autouse fixture)
from test_yollash_taklif import BOSS, OTHER_HR, STRANGER, FakeApi, HrBot, args, ctx

pytestmark = pytest.mark.django_db

FIX = Path(__file__).parent / "zaxira_fixtures"
DAY = date(2026, 12, 4)                                   # a Friday
AT_18 = datetime(2026, 12, 4, 18, 0)
NOON = datetime(2026, 12, 4, 12, 0)


def fixture(name: str) -> str:
    raw = (FIX / name).read_bytes()
    return base.decoded(raw)


class Site:
    """A saved copy of a site: url → page; what was asked is kept."""

    def __init__(self, pages: Dict[str, Any]) -> None:
        self.pages = pages
        self.asked: List[str] = []

    def __call__(self, url: str) -> Page:
        self.asked.append(url)
        for key, value in self.pages.items():
            if url.endswith(key):
                return value if isinstance(value, Page) else Page(200, value)
        return Page(404, "")


def no_sleep(_: float) -> None:
    return None


def polite(adapter, http, cap: int = 100) -> Polite:
    left = [cap]

    def take() -> bool:
        left[0] -= 1
        return left[0] >= 0
    return Polite(adapter, take, http=http, sleep=no_sleep)


@pytest.fixture
def sales_profile() -> ReserveProfile:
    return ReserveProfile.objects.create(title="Sotuvchi-konsultant", city="Toshkent", experience_min=1,
                                         experience_max=5, salary_from=4_000_000, salary_to=6_000_000,
                                         keywords="kassa", enabled=True)


def resume(site: str, ref: str, **kw: Any) -> Resume:
    data = dict(url=f"https://{site}.example/{ref}", title="Sotuvchi-konsultant", city="Toshkent",
                experience_months=36, positions=["Sotuvchi-konsultant"], skills=["kassa"], salary_from=5_000_000)
    data.update(kw)
    return Resume(site=site, ref=ref, **data)


# ------------------------------------------------------------------ «Zaxira uchun» vacancies: CRUD and rights

def test_profiles_crud_and_rights():
    account("z_editor", "hr.recruitment.view", "hr.recruitment.edit")
    account("z_viewer", "hr.recruitment.view")
    account("z_none")
    editor, viewer, none = browser("z_editor"), browser("z_viewer"), browser("z_none")

    body = {"title": "Buxgalter", "city": "Toshkent", "district": "Chilonzor", "experienceMin": 2, "experienceMax": 6,
            "salaryFrom": 6_000_000, "salaryTo": 9_000_000, "keywords": "1C, soliq", "mustHave": "1C"}
    assert post(viewer, "zaxira/profiles/create", body).status_code == 403
    assert get(none, "zaxira/profiles").status_code == 403
    r = post(editor, "zaxira/profiles/create", body)
    assert r.status_code == 201, r.content
    pid = r.json()["id"]
    assert get(viewer, "zaxira/profiles").json()["items"][0]["title"] == "Buxgalter"

    bad = post(editor, f"zaxira/profiles/{pid}", {"experienceMin": 7})
    assert bad.status_code == 400                                      # the least above the most
    assert post(editor, "zaxira/profiles/create", {"title": "x"}).status_code == 400
    assert post(viewer, f"zaxira/profiles/{pid}", {"enabled": False}).status_code == 403
    off = post(editor, f"zaxira/profiles/{pid}", {"enabled": False})
    assert off.status_code == 200 and off.json()["enabled"] is False
    assert get(viewer, f"zaxira/profiles/{pid}").json()["mustHave"] == "1C"
    assert get(viewer, "zaxira/profiles/999999").status_code == 404


def test_settings_switches_and_limits():
    account("z_editor2", "hr.recruitment.view", "hr.recruitment.edit")
    account("z_viewer2", "hr.recruitment.view")
    editor, viewer = browser("z_editor2"), browser("z_viewer2")
    out = get(viewer, "zaxira/settings").json()
    keys = {s["key"]: s for s in out["sites"]}
    assert {"hh", "olx", "uzjobs", "telegram", "manual"} <= set(keys)
    assert not any(s["enabled"] for s in out["sites"])                  # every source starts off
    assert {n["key"] for n in out["notAllowed"]} >= {"hh-pages", "ishbor", "resume-uz"}
    assert out["digestOn"] is True and out["digestAt"] == "18:00" and out["digestSize"] == 5

    assert post(viewer, "zaxira/settings", {"digestOn": False}).status_code == 403
    r = post(editor, "zaxira/settings", {"digestAt": "17:30", "digestSize": 3, "reserveDays": 90,
                                                      "sites": [{"key": "olx", "enabled": True, "dayLimit": 50},
                                                                {"key": "telegram", "channels": "@rezyume_uz\nt.me/+secret"}]})
    assert r.status_code == 200, r.content
    st = RecruitingSettings.objects.get()
    assert (st.digest_at, st.digest_size, st.reserve_days) == (time(17, 30), 3, 90)
    assert ReserveSite.objects.get(key="olx").enabled and ReserveSite.objects.get(key="olx").day_limit == 50
    assert post(editor, "zaxira/settings", {"sites": [{"key": "olx", "dayLimit": 5000}]}).status_code == 400
    assert post(editor, "zaxira/settings", {"sites": [{"key": "ishbor", "enabled": True}]}).status_code == 400
    assert post(editor, "zaxira/settings", {"digestAt": "25:99"}).status_code == 400
    assert ztg.channels(ReserveSite.objects.get(key="telegram")) == ["rezyume_uz"]   # a private invite is never read


# ------------------------------------------------------------------ the text parser and «Zaxiraga qoʻshish»

def test_parse_uz_and_ru():
    uz = matn.parse("#rezyume\nIsm: Aziza Karimova\nLavozim: Sotuvchi-konsultant\nShahar: Toshkent, Yunusobod\n"
                    "Tajriba: 3 yil\nMaosh: 5 mln\nKoʻnikmalar: kassa, 1C\nTel: +998 90 111 22 33\n@aziza_k\n"
                    "Tugʻilgan sana: 01.02.1998", site="manual", ref="x")
    assert uz.title == "Sotuvchi-konsultant" and uz.city == "Toshkent"
    assert uz.experience_months == 36 and uz.salary_from == 5_000_000
    assert "kassa" in uz.skills and uz.telegram == "aziza_k" and uz.phone
    assert "1998" not in uz.summary                                    # a birth date is not kept
    ru = matn.parse("Ищу работу\nДолжность: Бухгалтер\nГород: Самарканд\nОпыт: 5 лет\nЗарплата: 7 000 000",
                    site="manual", ref="y")
    assert ru.title == "Бухгалтер" and ru.city in ("Samarqand", "Самарканд") and ru.experience_months == 60 and ru.language == "ru"


def test_manual_add_read_then_save():
    account("z_editor3", "hr.recruitment.view", "hr.recruitment.edit")
    editor = browser("z_editor3")
    text = "Lavozim: Sotuvchi-konsultant\nShahar: Toshkent\nTajriba: 2 yil\nTel: +998 90 222 33 44"
    read = post(editor, "zaxira/manual/read", {"url": "https://uzjobs.uz/r/resume_view-1.html", "text": text})
    assert read.status_code == 200 and read.json()["parsed"]["title"] == "Sotuvchi-konsultant"
    assert Candidate.objects.count() == 0                               # reading keeps nothing
    saved = post(editor, "zaxira/manual/save",
                 {"url": "https://uzjobs.uz/r/resume_view-1.html", "text": text,
                  "fields": {"title": "Sotuvchi", "name": "Laylo Tursunova", "experienceYears": "2"}})
    assert saved.status_code == 200 and saved.json()["outcome"] == "new"
    c = Candidate.objects.get(id=saved.json()["candidateId"])
    assert c.job_id is None and c.card.origin == Origin.SITE and c.card.headline == "Sotuvchi"
    assert ResumeSighting.objects.filter(candidate=c, site="manual").exists()
    again = post(editor, "zaxira/manual/save", {"url": "https://uzjobs.uz/r/resume_view-1.html", "text": text,
                                                             "fields": {"title": "Sotuvchi"}})
    assert again.json()["outcome"] == "seen" and Candidate.objects.count() == 1
    assert post(editor, "zaxira/manual/read", {"url": "javascript:alert(1)", "text": text}).status_code == 400


# ------------------------------------------------------------------ the same person on two sites: one record

def test_dedupe_by_phone_name_and_city():
    assert collect.keep(resume("olx", "1", name="Jasur Aliyev", phone="+998 90 111 22 33")) == "new"
    assert collect.keep(resume("uzjobs", "9", name="Aliyev Jasur", phone="901112233")) == "known"   # same phone
    assert collect.keep(resume("olx", "1", name="Jasur Aliyev")) == "seen"                          # same resume
    assert Candidate.objects.count() == 1
    person = Candidate.objects.get()
    assert set(person.sightings.values_list("site", flat=True)) == {"olx", "uzjobs"}

    assert collect.keep(resume("olx", "2", name="Dilnoza Rahimova", city="Toshkent")) == "new"
    assert collect.keep(resume("uzjobs", "3", name="Rahimova Dilnoza", city="Toshkent")) == "known"  # name + city + work
    assert collect.keep(resume("uzjobs", "4", name="Rahimova Dilnoza", city="Samarqand")) == "new"   # another city
    assert collect.keep(resume("uzjobs", "5", name="Dilnoza", city="Toshkent")) == "new"             # one word: not enough
    assert Candidate.objects.count() == 4


def test_keep_minimum_and_retention():
    st = RecruitingSettings.objects.get_or_create()[0] if not RecruitingSettings.objects.exists() else RecruitingSettings.objects.get()
    st.reserve_days = 30
    st.save()
    collect.keep(resume("olx", "7", name="Bekzod Nazarov", summary="Tugʻilgan sana 01.01.1990, pasport AA1234567"))
    c = Candidate.objects.get()
    assert c.card.retain_until is not None and c.card.retain_until <= collect.company_date() + timedelta(days=31)
    assert "AA1234567" not in c.card.summary                            # privacy.without_protected_facts
    facts = ReserveResume.objects.get(candidate=c)
    assert facts.experience_months == 36 and facts.salary_from == 5_000_000


# ------------------------------------------------------------------ the score: code, plain rules, a short «why»

def test_score_rules():
    t = S.Target(kind="profile", id=1, title="Sotuvchi-konsultant", city="Toshkent", district="Yunusobod", exp_min=1,
                 exp_max=5, pay_from=4_000_000, pay_to=6_000_000, keywords=["kassa"], must=[])
    good = S.Person(headline="Sotuvchi-konsultant", positions=[], skills="kassa", summary="", city="Toshkent",
                    district="Yunusobod", months=36, pay_from=5_000_000, pay_to=None)
    score, why = S.fit(t, good)
    assert score >= 90
    assert {w["k"] for w in why} >= {"role", "city", "exp_range", "pay"}
    text = S.why_text(why, "uz")
    assert "Toshkent" in text and "3 yil" in text
    assert "Ташкент" in S.why_text(why, "ru") or "Toshkent" in S.why_text(why, "ru")

    other_city = S.Person(**{**good.__dict__, "city": "Samarqand", "district": ""})
    assert S.fit(t, other_city) is None
    other_role = S.Person(**{**good.__dict__, "headline": "Haydovchi", "skills": ""})
    assert S.fit(t, other_role) is None
    musts = S.Target(**{**t.__dict__, "must": ["1C"]})
    assert S.fit(musts, good) is None
    junior = S.Person(**{**good.__dict__, "months": 6})
    assert S.fit(t, junior)[0] < score                                   # less than the least asked: fewer points
    in_text = S.Person(**{**good.__dict__, "headline": "Kassir", "positions": ["Sotuvchi-konsultant"]})
    assert S.fit(t, in_text)[0] < score                                  # the role only in the past work


# ------------------------------------------------------------------ the 18:00 digest

def _reserve(n: int) -> List[Candidate]:
    for i in range(n):
        collect.keep(resume("olx", f"d{i}", name=f"Ism{i} Familiya{i}", telegram=f"user_{i}abc",
                            experience_months=12 + i))
    return list(Candidate.objects.all())


def _settings(**kw: Any) -> RecruitingSettings:
    st = RecruitingSettings.objects.first() or RecruitingSettings.objects.create()
    for k, v in kw.items():
        setattr(st, k, v)
    st.save()
    return st


def test_digest_at_18_to_hr_only_once_and_never_twice(sales_profile):
    _reserve(8)
    _settings()
    bot, api = HrBot(), FakeApi()
    assert digest.tick(bot, api, now=datetime(2026, 12, 4, 17, 59)) == 0 and not bot.told   # not yet
    digest.tick(bot, api, now=AT_18)
    assert {t[0] for t in bot.told} == {BOSS, OTHER_HR}                  # HR who may decide; not the stranger
    boss = bot.to(BOSS)
    assert len(boss) == 1 + 5                                            # the head line and five people
    first = {o.candidate_id for o in ReserveOffer.objects.all()}
    assert len(first) == 5
    person_msg = boss[1]
    assert "olx" in person_msg[1].lower() and "https://" in person_msg[1]
    labels = [b["text"] for row in person_msg[2] for b in row]
    assert any("Soʻrov oʻtkazish" in x for x in labels) and any("Keyingisi" in x for x in labels)
    assert any("Kerak emas" in x for x in labels)
    assert OutreachMessage.objects.count() == 0                          # nobody written to without a press

    bot.told.clear()
    assert digest.tick(bot, api, now=AT_18 + timedelta(minutes=1)) == 0  # once a day
    digest.tick(bot, api, now=AT_18 + timedelta(days=1))
    second = {o.candidate_id for o in ReserveOffer.objects.filter(day=DAY + timedelta(days=1))}
    assert second and not (second & first)                               # never the same people again
    assert len(second) == 3                                              # only three left


def test_digest_switch_and_size(sales_profile):
    _reserve(4)
    _settings(digest_on=False)
    bot = HrBot()
    assert digest.tick(bot, FakeApi(), now=AT_18) == 0 and not bot.told
    _settings(digest_on=True, digest_size=2, digest_at=time(9, 0))
    digest.tick(bot, FakeApi(), now=datetime(2026, 12, 4, 9, 5))
    assert len(bot.to(BOSS)) == 1 + 2


def test_digest_only_people_who_fit(sales_profile):
    collect.keep(resume("olx", "w1", name="Haydar Qodirov", title="Haydovchi", positions=["Haydovchi"], skills=[],
                        telegram="haydar_q"))
    collect.keep(resume("olx", "w2", name="Sitora Ergasheva", telegram="sitora_e"))
    _settings()
    bot = HrBot()
    digest.tick(bot, FakeApi(), now=AT_18)
    assert ReserveOffer.objects.count() == 1
    assert ReserveOffer.objects.get().candidate.first_name == "Sitora"


# ------------------------------------------------------------------ the buttons

def _offered(sales_profile, n: int = 3) -> HrBot:
    _reserve(n)
    _settings()
    bot = HrBot()
    digest.tick(bot, FakeApi(), now=AT_18)
    return bot


def test_ask_queues_the_recruiter_only_on_the_press(sales_profile, monkeypatch):
    monkeypatch.setattr(digest, "company_now", lambda: AT_18)
    bot = _offered(sales_profile)
    offer = ReserveOffer.objects.order_by("-score", "id").first()
    assert OutreachMessage.objects.count() == 0
    out = digest.press(ctx(STRANGER, f"{offer.id}.s"))
    assert OutreachMessage.objects.count() == 0 and "huquq" in out["text"].lower() or out["buttons"] == []
    out = digest.press(ctx(BOSS, f"{offer.id}.s"))
    msg = OutreachMessage.objects.get()
    assert msg.candidate_id == offer.candidate_id and msg.hozir_at is not None
    offer.refresh_from_db()
    assert offer.status == OfferStatus.ASKED and offer.decided_tg == BOSS
    again = digest.press(ctx(OTHER_HR, f"{offer.id}.s"))
    assert OutreachMessage.objects.count() == 1 and offer.decided_by in again["text"]
    assert digest.press(ctx(BOSS, f"{offer.id}.s", kind="group"))["buttons"] == []


def test_next_and_not_needed_show_the_next_one(sales_profile, monkeypatch):
    monkeypatch.setattr(digest, "company_now", lambda: AT_18)
    _reserve(7)
    _settings()
    digest.tick(HrBot(), FakeApi(), now=AT_18)
    offers = list(ReserveOffer.objects.order_by("id"))
    out = digest.press(ctx(BOSS, f"{offers[0].id}.k"))
    assert ReserveOffer.objects.get(id=offers[0].id).status == OfferStatus.NEXT
    assert any(a.endswith(".s") for a in args(out))                     # the sixth person in its place
    out = digest.press(ctx(BOSS, f"{offers[1].id}.n"))
    assert ReserveOffer.objects.get(id=offers[1].id).status == OfferStatus.NO
    assert ReserveOffer.objects.count() == 7
    assert OutreachMessage.objects.count() == 0


def test_ask_by_phone_waits_for_the_lookup_and_job_offer_sets_vacancy(monkeypatch):
    monkeypatch.setattr(digest, "company_now", lambda: AT_18)
    job = Job.objects.create(title="Sotuvchi-konsultant", status=JobStatus.ACTIVE, description="Toshkent")
    collect.keep(resume("uzjobs", "p1", name="Nodira Karimova", phone="+998901234500"))
    _settings()
    digest.tick(HrBot(), FakeApi(), now=AT_18)
    offer = ReserveOffer.objects.get()
    assert offer.job_id == job.id
    calls = []
    from hrapp.apps.hr.recruitment.yollash import topish
    monkeypatch.setattr(topish, "ask", lambda c, by_user=None, why="": calls.append((c.id, why)))
    digest.press(ctx(BOSS, f"{offer.id}.s"))
    offer.refresh_from_db()
    assert offer.status == OfferStatus.WAITING and calls == [(offer.candidate_id, "zaxira")]
    assert CandidateCard.objects.get(candidate_id=offer.candidate_id).vacancy_id == job.id   # the same path as any card


# ------------------------------------------------------------------ the adapters, on saved pages

def test_olx_reads_only_seekers_first_page_and_no_contact_page():
    site = Site({"/robots.txt": fixture("olx_robots.txt"), "/rabota/tashkent/q-sotuvchi-konsultant/": fixture("olx_search.html")})
    a = olx.OlxAdapter()
    got = list(a.fetch([Query("Sotuvchi-konsultant", "Toshkent")], polite(a, site)))
    assert [r.ref for r in got] == ["202"]                               # a company's vacancy and a private one: no
    r = got[0]
    assert r.city == "Ташкент" and r.experience_months == 36 and r.salary_from == 5_000_000 and r.phone
    assert all("contact" not in u and "page=" not in u for u in site.asked)
    robots = base.Robots(fixture("olx_robots.txt"))
    assert robots.allows("https://www.olx.uz/rabota/q-buxgalter/")
    assert not robots.allows("https://www.olx.uz/rabota/q-buxgalter/?page=2")
    assert not robots.allows("https://www.olx.uz/obyavlenie/contact/123")


def test_uzjobs_reads_open_list_and_keeps_only_work_facts():
    site = Site({"/robots.txt": fixture("uzjobs_robots.txt"), "/r/resume-1-1.html": fixture("uzjobs_list.html"),
                 "/r/resume_view-5001-1-1.html": fixture("uzjobs_detail.html")})
    a = uzjobs.UzjobsAdapter()
    got = list(a.fetch([Query("Продавец-консультант", "")], polite(a, site)))
    assert len(got) == 1                                                 # the driver's resume is not even opened
    assert not any("5002" in u for u in site.asked)
    r = got[0]
    assert r.title == "Продавец-консультант" and r.city == "Ташкент" and r.experience_months >= 44
    assert "Кассир" in r.positions and r.salary_from == 5_000_000 and r.phone == "+998901234500"
    kept = " ".join(str(v) for v in r.__dict__.values())
    assert "1995" not in kept and "Chilonzor 5-kvartal" not in kept and "example.uz" not in kept


def test_hh_without_paid_access_keeps_nothing():
    from hrapp.apps.hr.recruitment.zaxira.sites.hh import HhAdapter
    a = HhAdapter(lambda **kw: {"needs_access": True})
    with pytest.raises(Stop):
        list(a.fetch([Query("Buxgalter")], polite(a, Site({}))))


def test_guard_stops_the_source_for_the_day(sales_profile):
    ReserveSite.objects.create(key="olx", enabled=True)
    site = Site({"/robots.txt": fixture("olx_robots.txt"), "/q-sotuvchi-konsultant/": Page(429, "Too many")})
    out = collect.run([olx.OlxAdapter()], http=site, sleep=no_sleep, now=NOON)
    assert out["olx"]["stopped"].startswith("guard")
    row = ReserveSite.objects.get(key="olx")
    assert row.paused_until == collect.company_date() + timedelta(days=1)
    assert "ertaga" in row.last_result and "завтра" in row.last_result
    asked = len(site.asked)
    out = collect.run([olx.OlxAdapter()], http=site, sleep=no_sleep, now=NOON)
    assert out["olx"]["stopped"] and len(site.asked) == asked           # not a single try until tomorrow

    ReserveSite.objects.filter(key="olx").update(paused_until=None)
    captcha = Site({"/robots.txt": fixture("olx_robots.txt"),
                    "/q-sotuvchi-konsultant/": Page(200, '<div class="g-recaptcha"></div>')})
    assert collect.run([olx.OlxAdapter()], http=captcha, sleep=no_sleep, now=NOON)["olx"]["stopped"].startswith("guard")


def test_off_hours_day_limit_and_switch(sales_profile):
    a = olx.OlxAdapter()
    site = Site({"/robots.txt": fixture("olx_robots.txt"), "q-sotuvchi-konsultant/": fixture("olx_search.html")})
    assert collect.run([a], http=site, sleep=no_sleep, now=NOON) == {}   # off: never read
    ReserveSite.objects.create(key="olx", enabled=True, day_limit=1)
    out = collect.run([a], http=site, sleep=no_sleep, now=datetime(2026, 12, 4, 21, 0))
    assert out["olx"]["stopped"] and not site.asked                      # after the working hours
    out = collect.run([a], http=site, sleep=no_sleep, now=NOON)
    assert out["olx"]["stopped"] == "day limit" and len(site.asked) == 1  # robots.txt took the only request


def test_proxy_is_one_fixed_address_of_ours():
    assert base.proxy({"HR_RESERVE_PROXY_URL": "socks5://127.0.0.1:1080"}) == "socks5://127.0.0.1:1080"
    assert base.proxy({"HR_RESERVE_PROXY_URL": "http://user:pw@10.0.0.5:8888"}) == "http://user:pw@10.0.0.5:8888"
    assert base.proxy({"HR_RESERVE_PROXY_URL": "http://a:1,http://b:2"}) == ""     # no list, no rotation
    assert base.proxy({"HR_RESERVE_PROXY_URL": "ftp://x"}) == "" and base.proxy({}) == ""


def test_registry_lists_every_decision():
    keys = {a.key for a in registry.adapters()}
    assert keys == {"hh", "olx", "uzjobs"}
    assert all(registry.info(k)["allowed"] for k in keys)
    assert registry.info("olx")["warn"] is True
    assert registry.title("olx") == "olx.uz" and registry.title("manual") == "HR"


# ------------------------------------------------------------------ public Telegram channels

class Account:
    def __init__(self, posts: Dict[str, List[Dict[str, Any]]]) -> None:
        self.by = posts
        self.asked: List[tuple] = []

    def posts(self, handle: str, after_id: int, limit: int = 50, newest: bool = False) -> List[Dict[str, Any]]:
        self.asked.append((handle, after_id))
        return [p for p in self.by.get(handle, []) if p["id"] > after_id]


def test_telegram_channels_keep_only_seekers_who_fit(sales_profile):
    posts = {"rezyume_uz": [
        {"id": 10, "text": "#rezyume\nLavozim: Sotuvchi-konsultant\nShahar: Toshkent\nTajriba: 2 yil",
         "author_username": "kamol_s", "author_name": "Kamol Saidov", "link": "https://t.me/rezyume_uz/10"},
        {"id": 11, "text": "Vakansiya! Talablar: tajriba. Biz taklif qilamiz: sotuvchi kerak. #vakansiya",
         "link": "https://t.me/rezyume_uz/11"},
        {"id": 12, "text": "#rezyume\nLavozim: Haydovchi\nShahar: Toshkent", "link": "https://t.me/rezyume_uz/12"},
    ]}
    acc = Account(posts)
    assert ztg.tick(acc, force=True) == {"off": "switched off"} and not acc.asked
    ReserveSite.objects.filter(key="telegram").update(enabled=True, channels="@rezyume_uz\nhttps://t.me/joinchat/abc")
    out = ztg.tick(acc, force=True)
    assert out["read"] == 3 and out["new"] == 1
    c = Candidate.objects.get()
    assert c.card.origin == Origin.SITE and c.card.telegram_username == "kamol_s"
    assert ReserveSite.objects.get(key="telegram").state == {"rezyume_uz": 12}
    ztg.tick(acc, force=True)
    assert acc.asked[-1] == ("rezyume_uz", 12) and Candidate.objects.count() == 1
    assert OutreachMessage.objects.count() == 0                          # nobody is written to from a channel
