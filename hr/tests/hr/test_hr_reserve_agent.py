"""The reserve through HR's agent (the owner, 2026-11-20: «надо сделать чтобы рекрутер умел отвечать на такие вопросы как
"есть ли у нас в резерве продавец?" и он должен его принести и показать, искать по резюме и тд, и чтобы через самого
агента можно было кого то в кандидаты добавить или в резерв»): hr_find_candidates finds people by the words of a role
in any language and script (продавец = sotuvchi = seller), by skills and by the text of a resume or an interview answer,
and gives compact cards; hr_add_to_reserve, hr_add_candidate and hr_move_to_vacancy are write tools — previewed, run on
an approval, never twice for the same Telegram or phone. Nobody without HR's rights reaches any of it, a candidate
writing to the bot included: refused in code (hrapp/apps/hr/agents/full.py, reserve.py). Every name and number here
is invented."""

from __future__ import annotations

import contextlib
import importlib.util
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

from hrapp.apps.hr.agents import reserve
from hrapp.apps.hr.recruitment.models import Candidate, Job, JobStatus
from hrapp.apps.hr.recruitment.yollash import cards, outreach
from hrapp.apps.hr.recruitment.yollash_models import CandidateCard, InterviewAnswer, InterviewSession, Origin
from hrapp.runtime import acting

pytestmark = pytest.mark.django_db

ROOT = Path(__file__).resolve().parents[2]
OWNER = {"name": "Egasi", "telegram_id": 1001, "owner": True}
HR_APPROVER = {"name": "Kadrlar", "telegram_id": 1002, "approver_for": ["hr"], "can_ask": ["hr"]}
STRANGER = {"name": "Begona", "telegram_id": 1003, "can_ask": ["hr"]}
CANDIDATE = {"name": "Nomzod", "telegram_id": 7101}           # a reserve person writing to the bot themselves
WRITE_TOOLS = ("hr_add_to_reserve", "hr_add_candidate", "hr_move_to_vacancy", "hr_update_candidate")


@pytest.fixture
def world():
    from hrapp.apps.hr.recruitment import services as rs
    rs.ensure_system_stages()
    job = Job.objects.create(title="Sotuvchi-konsultant", status=JobStatus.ACTIVE)
    Job.objects.create(title="UI/UX dizayner", status=JobStatus.ACTIVE)
    Job.objects.create(title="3D dizayner", status=JobStatus.ACTIVE)
    Job.objects.create(title="Kassir", status=JobStatus.CLOSED)
    seller = outreach._reserve_card(origin="TELEGRAM", ref="tg:ishchilar:1", url="", first_name="Anvar", headline="Sotuvchi-kassir",
                                    skills="kassa, mijozlar bilan ishlash", summary="Oziq-ovqat doʻkonida 2 yil ishlaganman",
                                    username="anvar_sotuv", user_id=7101, phone="+998 90 111 22 33")
    ru_seller = outreach._reserve_card(origin="TELEGRAM", ref="tg:vakansii:2", url="", first_name="Ольга",
                                       headline="Продавец-консультант", summary="Магазин бытовой техники, 3 года",
                                       username="olga_prodaj")
    cyr_seller = outreach._reserve_card(origin="TELEGRAM", ref="tg:ish:3", url="", first_name="Жасур",
                                        headline="Савдо вакили", summary="Ноутбук ва планшетлар билан ишлаганман")
    designer = outreach._reserve_card(origin="TELEGRAM", ref="tg:ish:4", url="", first_name="Dilnoza", headline="UI/UX dizayner",
                                      skills="Figma, Photoshop", username="dilnoza_design")
    applicant = outreach._reserve_card(origin="TELEGRAM", ref="tg:ish:5", url="", first_name="Sardor", headline="",
                                       username="sardor_ish")
    cards.assign(_caller(), applicant.id, {"jobId": job.id})
    session = InterviewSession.objects.create(candidate=applicant, job=job, started_at=applicant.created_at)
    InterviewAnswer.objects.create(session=session, position=0, question="Tajribangiz?",
                                   answer="Bozorda 5 yil telefon savdosi bilan shugʻullanganman")
    return {"job": job, "seller": seller, "ru_seller": ru_seller, "cyr_seller": cyr_seller, "designer": designer,
            "applicant": applicant}


def _caller():
    from hrapp.apps.hr.access import HrCaller
    return HrCaller(user_id=None, employee=None, scope="ALL", is_operator=True)


def names(out: Dict[str, Any]) -> List[str]:
    return [p["name"] for p in out.get("people") or []]


# ------------------------------------------------------------------ search
def test_is_there_a_seller_in_the_reserve_in_russian_uzbek_and_english(world):
    app = FakeApp(OWNER)
    expected = {"Anvar", "Ольга", "Жасур"}
    for question in ("есть ли у нас в резерве продавец?", "Rezervda sotuvchi bormi?", "Резервда сотувчи борми",
                     "is there a seller in the reserve?"):
        out = app.tools["hr_find_candidates"](what=question)
        assert out["pool"] == "reserve", question                         # «резерв» in the words = the reserve
        assert set(names(out)) == expected, (question, names(out))        # not the designer, not the applicant
        assert "partial" not in out
    out = app.tools["hr_find_candidates"](what="продавец", pool="reserve")
    assert set(names(out)) == expected and "sotuvchi" in out["also_as"]["prodavets"]


def test_the_card_names_everything_hr_needs(world):
    out = FakeApp(OWNER).tools["hr_find_candidates"](what="sotuvchi", pool="reserve")
    card = next(p for p in out["people"] if p["name"] == "Anvar")
    sid = world["seller"].id
    assert card["ref"] == f"K-{sid}" and card["page"] == f"/hr/recruitment/card/{sid}"
    assert card["wanted_position"] == "Sotuvchi-kassir" and card["stage"] == "reserve" and card["in_reserve"] is True
    assert card["telegram"] == "@anvar_sotuv" and card["phone"] == "+998 90 111 22 33"
    assert "Oziq-ovqat" in card["resume_summary"] and card["vacancy"] is None
    assert card["added"] == world["seller"].card.created_at.date().isoformat() or card["added"]
    assert "position" in card["matched_in"]
    assert "age" not in card and "gender" not in card


def test_resume_text_answers_and_the_stage_filter(world):
    app = FakeApp(OWNER)
    out = app.tools["hr_find_candidates"](what="planshet")                # Uzbek Latin finds Cyrillic resume text
    assert names(out) == ["Жасур"] and out["people"][0]["matched_in"] == ["resume"]
    out = app.tools["hr_find_candidates"](what="savdo", pool="vacancy")  # an interview answer, on a vacancy only
    assert names(out) == ["Sardor"]
    assert out["people"][0]["vacancy"] == "Sotuvchi-konsultant" and out["people"][0]["in_reserve"] is False
    assert "vacancy" in out["people"][0]["matched_in"] or "interview_answers" in out["people"][0]["matched_in"]
    out = app.tools["hr_find_candidates"](what="dizaynerlar")
    assert names(out) == ["Dilnoza"]
    out = app.tools["hr_find_candidates"](what="@olga_prodaj")
    assert names(out) == ["Ольга"]


def test_a_resume_that_only_mentions_the_role_comes_after_and_age_is_never_given(world):
    outreach._reserve_card(origin="TELEGRAM", ref="tg:ish:6", url="", first_name="Gulnora", headline="Buxgalter",
                           summary="1C da sotuv hisobini yuritganman", username="gulnora_hisob")
    outreach._reserve_card(origin="TELEGRAM", ref="tg:ish:7", url="", first_name="Bekzod", headline="Sotuvchi",
                           summary="25 yoshdaman, uylanganman. 3 yil telefon doʻkonida sotuvchi", username="bekzod_s")
    out = FakeApp(OWNER).tools["hr_find_candidates"](what="rezervda sotuvchi bormi?")
    assert "Gulnora" not in names(out) and "Bekzod" in names(out)
    assert [p["name"] for p in out["also_mentioned"]["people"]] == ["Gulnora"]
    card = next(p for p in out["people"] if p["name"] == "Bekzod")
    assert "25" not in card["resume_summary"] and "uylan" not in card["resume_summary"]
    assert "telefon doʻkonida" in card["resume_summary"]


def test_nobody_found_is_said_honestly(world):
    out = FakeApp(OWNER).tools["hr_find_candidates"](what="есть ли в резерве бухгалтер?")
    assert out["total"] == 0 and out["people"] == [] and "Nobody in the reserve" in out["note"]


def test_role_words_never_match_inside_a_name():
    assert reserve._starts_word("usta", reserve.canon("Ustaxona ishchisi"))
    assert not reserve._starts_word("usta", reserve.canon("Rustam"))
    assert reserve.canon("Менеджер") == reserve.canon("menejer") == reserve.canon("menedjer")
    assert reserve.canon("бухгалтер") == reserve.canon("buxgalter")
    assert reserve.canon("ўқитувчи") == reserve.canon("oʻqituvchi")


# ------------------------------------------------------------------ add to the reserve
def test_add_to_reserve_previews_then_adds_through_the_reserves_own_code(world):
    app = FakeApp(OWNER)
    before = Candidate.objects.count()
    check = app.tools["hr_add_to_reserve"](name="Bobur Aliyev", telegram="@bobur_test", position="Sotuvchi",
                                            notes="Doʻkonda ishlagan", dry_run=True)
    assert "Bobur Aliyev" in check["preview"] and "@bobur_test" in check["preview"] and "Sotuvchi" in check["preview"]
    assert Candidate.objects.count() == before                            # the dry run adds nothing
    with acting.calling("hr.head", 31, "Egasi"):                           # the engine runs the approved call
        done = app.tools["hr_add_to_reserve"](name="Bobur Aliyev", telegram="@bobur_test", position="Sotuvchi",
                                               notes="Doʻkonda ishlagan")
    assert done["done"] is True and done["added"]["stage"] == "reserve" and done["added"]["telegram"] == "@bobur_test"
    c = Candidate.objects.get(id=int(done["added"]["ref"][2:]))
    assert (c.first_name, c.last_name, c.job_id) == ("Bobur", "Aliyev", None)
    assert c.card.origin == Origin.TELEGRAM and c.card.headline == "Sotuvchi" and c.card.external_ref == ""
    assert c.card.retain_until is not None                                # the reserve's own retention
    assert c.id in [r["id"] for r in cards.reserve({})["items"]]          # on the reserve page
    assert "Bobur Aliyev" in names(app.tools["hr_find_candidates"](what="rezervda sotuvchi bormi"))


def test_a_phone_only_person_is_on_the_reserve_page_too(world):
    with acting.calling("hr.head", 32, "Egasi"):
        done = FakeApp(OWNER).tools["hr_add_to_reserve"](name="Malika Karimova", phone="+998 93 555 66 77", position="Kassir")
    c = Candidate.objects.get(id=int(done["added"]["ref"][2:]))
    assert c.card.origin == Origin.MANUAL and c.phone == "+998 93 555 66 77"
    assert c.id in [r["id"] for r in cards.reserve({})["items"]]


def test_the_same_telegram_or_phone_is_never_added_twice(world):
    app = FakeApp(OWNER)
    before = Candidate.objects.count()
    for kw in ({"telegram": "@ANVAR_SOTUV"}, {"telegram": "https://t.me/anvar_sotuv"}, {"phone": "90 111-22-33"},
               {"telegram": "@sardor_ish"}):
        out = app.tools["hr_add_to_reserve"](name="Kimdir Boshqa", position="Sotuvchi", dry_run=True, **kw)
        assert out.get("exists") is True and out["people"], kw
        assert out["people"][0]["name"] in ("Anvar", "Sardor")
    with acting.calling("hr.head", 33, "Egasi"):
        out = app.tools["hr_add_to_reserve"](name="Kimdir Boshqa", telegram="anvar_sotuv")
    assert out.get("exists") is True and Candidate.objects.count() == before


def test_bad_or_missing_contacts_are_refused(world):
    app = FakeApp(OWNER)
    assert "Telegram username or phone" in app.tools["hr_add_to_reserve"](name="Ali Valiyev", dry_run=True)["error"]
    assert "not a Telegram username" in app.tools["hr_add_to_reserve"](name="Ali Valiyev", telegram="@a b", dry_run=True)["error"]
    assert "name" in app.tools["hr_add_to_reserve"](name="", telegram="@ali_v1", dry_run=True)["error"]


def test_someone_who_said_no_is_not_kept(world):
    outreach.block("never_again")
    out = FakeApp(OWNER).tools["hr_add_to_reserve"](name="Yoq Odam", telegram="@never_again", dry_run=True)
    assert out.get("declined") is True


# ------------------------------------------------------------------ a candidate on a vacancy, and from the reserve
def test_add_candidate_on_an_open_vacancy(world):
    app = FakeApp(OWNER)
    check = app.tools["hr_add_candidate"](name="Nodir Qodirov", vacancy="sotuvchi", telegram="@nodir_q", dry_run=True)
    assert "Sotuvchi-konsultant" in check["preview"] and check["pinned"] == {"vacancy": str(world["job"].id)}
    assert "Several" in app.tools["hr_add_candidate"](name="Nodir Qodirov", vacancy="dizayner", telegram="@nodir_q",
                                                      dry_run=True)["error"]
    assert "No open vacancy" in app.tools["hr_add_candidate"](name="Nodir Qodirov", vacancy="Kassir", telegram="@nodir_q",
                                                              dry_run=True)["error"]       # closed: not offered
    with acting.calling("hr.head", 41, "Egasi"):
        done = app.tools["hr_add_candidate"](name="Nodir Qodirov", vacancy=str(world["job"].id), telegram="@nodir_q",
                                              notes="Tavsiya bilan keldi")
    c = Candidate.objects.get(id=int(done["added"]["ref"][2:]))
    assert c.job_id == world["job"].id and c.stage.kind == "APPLIED" and c.card.telegram_username == "nodir_q"
    assert done["added"]["vacancy"] == "Sotuvchi-konsultant" and done["added"]["in_reserve"] is False


def test_move_a_reserve_person_onto_a_vacancy(world):
    app = FakeApp(OWNER)
    sid = world["seller"].id
    check = app.tools["hr_move_to_vacancy"](who="@anvar_sotuv", vacancy="Sotuvchi-konsultant", dry_run=True)
    assert f"K-{sid}" in check["preview"] and Candidate.objects.get(id=sid).job_id is None
    with acting.calling("hr.head", 51, "Egasi"):
        done = app.tools["hr_move_to_vacancy"](who=f"K-{sid}", vacancy="Sotuvchi-konsultant")
    assert done["done"] is True and Candidate.objects.get(id=sid).job_id == world["job"].id
    again = app.tools["hr_move_to_vacancy"](who=f"K-{sid}", vacancy="Sotuvchi-konsultant", dry_run=True)
    assert "already on the vacancy" in again["error"]


def test_an_existing_card_is_corrected_when_hr_confirms_it_is_them(world):
    """The duplicate case: «add X with @tg» finds @tg already there under another name; HR says it is them → the card
    is corrected (name, position, notes added), the Telegram username stays."""
    app = FakeApp(OWNER)
    sid = world["designer"].id
    dup = app.tools["hr_add_to_reserve"](name="Behruz Testov", telegram="@dilnoza_design", position="Sotuvchi", dry_run=True)
    assert dup["exists"] is True and dup["people"][0]["ref"] == f"K-{sid}"
    check = app.tools["hr_update_candidate"](who="@dilnoza_design", name="Behruz Testov", position="Sotuvchi", dry_run=True)
    assert "Dilnoza → Behruz Testov" in check["preview"] and "UI/UX dizayner → Sotuvchi" in check["preview"]
    assert check["pinned"] == {"who": f"K-{sid}"} and Candidate.objects.get(id=sid).first_name == "Dilnoza"
    with acting.calling("hr.head", 61, "Egasi"):
        done = app.tools["hr_update_candidate"](who=f"K-{sid}", name="Behruz Testov", position="Sotuvchi",
                                                 notes="Egasi aytdi: sotuvchi boʻlib ishlamoqchi")
    c = Candidate.objects.get(id=sid)
    assert done["done"] is True and (c.first_name, c.last_name) == ("Behruz", "Testov")
    assert c.card.headline == "Sotuvchi" and c.card.telegram_username == "dilnoza_design"
    assert "sotuvchi boʻlib" in c.card.summary
    assert "Behruz Testov" in names(app.tools["hr_find_candidates"](what="rezervda sotuvchi bormi"))
    taken = app.tools["hr_update_candidate"](who=f"K-{sid}", phone="+998 90 111 22 33", dry_run=True)
    assert taken.get("exists") is True                                    # Anvar's phone: not given to another card
    assert "Nothing to change" in app.tools["hr_update_candidate"](who=f"K-{sid}", dry_run=True)["error"]


# ------------------------------------------------------------------ who may
def test_nobody_without_hr_rights_reaches_the_reserve_or_changes_it(world):
    before = (Candidate.objects.count(), CandidateCard.objects.count())
    calls = {"hr_find_candidates": {"what": "есть ли у нас в резерве продавец?"},
             "hr_add_to_reserve": {"name": "Yangi Odam", "telegram": "@yangi_odam", "position": "Sotuvchi"},
             "hr_add_candidate": {"name": "Yangi Odam", "telegram": "@yangi_odam", "vacancy": "sotuvchi"},
             "hr_move_to_vacancy": {"who": "@anvar_sotuv", "vacancy": "sotuvchi"},
             "hr_update_candidate": {"who": "@anvar_sotuv", "name": "Boshqa Ism", "position": "Direktor"}}
    for asker in (STRANGER, CANDIDATE, dict(OWNER, in_group=True), None):
        app = FakeApp(asker)
        for name, kw in calls.items():
            for dry in ((False, True) if name in WRITE_TOOLS else (None,)):
                out = app.tools[name](**kw, **({} if dry is None else {"dry_run": dry}))
                assert out.get("refused") is True, (asker, name, dry)
                said = json.dumps(out, ensure_ascii=False)
                assert "Anvar" not in said and "anvar_sotuv" not in said and "111 22 33" not in said
    assert (Candidate.objects.count(), CandidateCard.objects.count()) == before
    seller = Candidate.objects.get(id=world["seller"].id)
    assert seller.job_id is None and seller.first_name == "Anvar" and seller.card.headline == "Sotuvchi-kassir"
    assert isinstance(FakeApp(HR_APPROVER).tools["hr_find_candidates"](what="sotuvchi"), dict)
    assert names(FakeApp(HR_APPROVER).tools["hr_find_candidates"](what="sotuvchi", pool="reserve"))


def test_the_new_tools_go_to_hr_head_and_the_recruiter_only_and_writes_are_previewed():
    import yaml
    pkg = yaml.safe_load((ROOT / "marketplace/packages/hr-desk/package.yaml").read_text(encoding="utf-8"))
    tools = {t["name"]: t for t in pkg["tools"]}
    for name in WRITE_TOOLS:
        assert tools[name]["write"] is True and tools[name]["preview"] is True, name
        assert "dry_run" in tools[name]["input_schema"]["properties"]
    assert not tools["hr_find_candidates"].get("write")
    new = {"hr_find_candidates", *WRITE_TOOLS}
    # 01.12: hr_find (one fuzzy search over HR) joins them; H.B.B has every tool its team has
    # 2026-11-30 (like Ritm): the recruiter also has the whole HR database — read, the guarded write, a file
    # 2026-12-02: and hr_api — the dashboard's own actions, as the person who asked
    db = {"hr_db_schema", "hr_db_query", "hr_db_write", "hr_api", "hr_make_file"}
    assert new <= set(pkg["grants"]["hr.head"]) and set(pkg["grants"]["hr.recruiter"]) == new | db | {"hr_find"}
    # 2026-11-20: hr.head also reads the whole cabinet (read-only tools); the reserve writes stay with hr.head and the
    # recruiter; the one other write is hr_db_write (owner / approvers only, previewed)
    assert not (set(WRITE_TOOLS) & set(pkg["grants"].get("hr.payroll", [])))
    assert {t for t in set(pkg["grants"]["hr.head"]) - new if tools[t].get("write")} == {"hr_db_write"}
    assert tools["hr_db_write"]["preview"] is True
    assert not (new & set(pkg["grants"]["hr"]))                           # not hr.onboarding (new hires' bot)


# ------------------------------------------------------------------ helpers
class FakeEngine:
    lang = "uz"

    def __init__(self, asker: Optional[Dict[str, Any]]) -> None:
        self._asker = asker

    def asker(self):
        return self._asker

    def propose(self, ref, args):
        return {"status": "needs_approval", "approval_id": 12}


class FakeStore:
    @contextlib.contextmanager
    def using(self):
        yield "default"


class FakeApp:
    def __init__(self, asker: Optional[Dict[str, Any]]) -> None:
        self.engine, self.store = FakeEngine(asker), FakeStore()
        self.tools: Dict[str, Any] = {}
        spec = importlib.util.spec_from_file_location("hr_desk_provider_r", ROOT / "marketplace/packages/hr-desk/provider.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.register(self)

    def tool(self, name):
        def deco(fn):
            self.tools[name] = fn
            return fn
        return deco

    def context(self, fn):
        return fn
