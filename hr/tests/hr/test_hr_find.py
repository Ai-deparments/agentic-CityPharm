"""H.B.B, stage 1 (2026-12-01): one search (hr_find) that forgives how people write a name, and the conversation's
focus («Hozirgi suhbat: K-196 …») so «unga eslatib qoʻy» means the person just discussed.

The prod case of 01.12 (runs 108–110): «jasur polatov bilan suhbat nima boldi?» → hr_candidate("jasur polatov")
found nothing because the card says «Pulatov»; then «bitta eslatib qoʻychi» was answered with «Nimani eslatay?».
Here hr_find finds K-… for «jasur polatov» in one call and the focus carries it to the next message. Every name and
number here is invented."""

from __future__ import annotations

import contextlib
import importlib.util
import json
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "marketplace/packages/hr-desk"
OWNER = {"name": "Egasi", "telegram_id": 1001, "owner": True}
HR_APPROVER = {"name": "Kadrlar", "telegram_id": 1002, "approver_for": ["hr"], "can_ask": ["hr"]}
STRANGER = {"name": "Begona", "telegram_id": 1003, "can_ask": ["hr"]}


def _load(name):
    spec = importlib.util.spec_from_file_location(f"test_hr_find_{name}", PKG / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


find = _load("find")
fokus = _load("fokus")


# ------------------------------------------------------------------ spelling, no database
@pytest.mark.parametrize("a,b", [
    ("Polatov", "Pulatov"), ("Poʻlatov", "Pulatov"), ("Po'latov", "Pulatov"), ("Полатов", "Pulatov"),
    ("Пулатов", "Pulatov"), ("Жасур", "Jasur"), ("Djasur", "Jasur"), ("Xusniddin", "Husniddin"),
    ("Хусниддин", "Husniddin"), ("Gʻulomov", "Gulomov"), ("Ғуломов", "Gulomov"), ("Qodirov", "Kodirov"),
    ("Қодиров", "Qodirov"), ("Shoxrux", "Шохрух"), ("Choriyev", "Чориев"), ("Oʻktam", "Ўктам"),
])
def test_the_same_name_in_another_script_or_spelling_is_the_same(a, b):
    assert find.similarity(a, b) == 1.0, (a, b, find.skeleton(a), find.skeleton(b))


@pytest.mark.parametrize("typo,name", [("jasr", "Jasur"), ("pulatof", "Pulatov"), ("Dilshot", "Dilshod"),
                                       ("Nilufr", "Nilufar"), ("Pula", "Pulatov")])
def test_a_typo_or_the_start_of_a_name_still_matches(typo, name):
    assert find.similarity(typo, name) >= find.GOOD, (typo, name, find.similarity(typo, name))


def test_different_names_do_not_match():
    for a, b in (("Jasur", "Bobur"), ("Pulatov", "Aliyev"), ("Nilufar", "Dilshod")):
        assert find.similarity(a, b) < find.GOOD, (a, b)


def test_the_request_words_are_not_looked_for():
    assert find.query_words("jasur polatov bilan suhbat nima boldi?") == ["jasur", "polatov"]
    assert find.query_words("Jasurni rad et") == ["jasurni"]
    assert find.refs("K-196 va к196, V-3") == [("candidate", 196), ("candidate", 196), ("vacancy", 3)]
    assert find.handles("@jasur_pul t.me/Bobur_dev") == ["jasur_pul", "bobur_dev"]
    assert find.phone_digits("+998 93 777-88-99") == "937778899" and find.phone_digits("Jasur 2") == ""
    assert find.phone_digits("+998 93 777 88 99 bu kim") == "937778899" and find.phone_digits("K-196, 2025 yil") == ""


def test_rank_puts_every_word_matches_first_and_keeps_guesses_out_then():
    recs = [(1, ["Jasur", "Pulatov"]), (2, ["Jasur", "Aliyev"]), (3, ["Bobur", "Pulatov"])]
    got = find.rank(["jasur", "polatov"], recs)
    assert [r["key"] for r in got] == [1] and got[0]["match"] == "full"
    guess = find.rank(["jasur", "karimov"], recs)
    assert {r["key"] for r in guess} == {1, 2} and all(r["match"] == "partial" for r in guess)
    assert find.rank(["umid"], recs) == []


# ------------------------------------------------------------------ the focus, no database
def test_the_focus_keeps_the_last_three_per_person_and_forgets_after_two_hours():
    f = fokus.Focus()
    me = fokus.person_key(OWNER)
    f.add(me, "candidate", 196, now=1000)
    f.add(me, "candidate", 12, now=1001)
    f.add(me, "candidate", 196, now=1002)                  # mentioned again: first again, never twice
    f.add(me, "vacancy", 3, now=1003)
    f.add(me, "office", 1, now=1004)
    assert f.get(me, now=1005) == [("office", 1), ("vacancy", 3), ("candidate", 196)]
    assert f.get(fokus.person_key(HR_APPROVER), now=1005) == []          # another person's chat knows nothing
    assert f.get(me, now=1004 + fokus.TTL + 1) == []
    assert fokus.person_key(dict(OWNER, in_group=True)) is None          # a group keeps no focus
    assert fokus.k_numbers("K-196 haqida, К-12") == [196, 12]


def test_the_line_says_who_a_short_message_is_about():
    text = fokus.line([("K-196", "Jasur Pulatov", "nomzod, bosqich Ariza"), ("V-3", "Sotuvchi", "vakansiya")])
    assert text.startswith("Hozirgi suhbat: K-196 Jasur Pulatov — nomzod, bosqich Ariza.")
    assert "eslatib qoʻy" in text and "V-3" in text and "K-196 haqida" in text
    assert fokus.line([]) is None


# ------------------------------------------------------------------ the package wired to a fake engine
class FakeMasker:
    def __init__(self) -> None:
        self.known: List[str] = []

    def know(self, value, kind="PERSON"):
        self.known.append(value)


class FakeEngine:
    lang = "uz"

    def __init__(self, asker: Optional[Dict[str, Any]]) -> None:
        self._asker = asker
        self._masker = FakeMasker()

    def asker(self):
        return self._asker

    def masker(self):
        return self._masker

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
        self.contexts: List[Any] = []
        self.events: Dict[str, List[Any]] = {}
        self.company_dir = ROOT
        spec = importlib.util.spec_from_file_location("hr_desk_provider_find", PKG / "provider.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.register(self)

    def tool(self, name):
        def deco(fn):
            self.tools[name] = fn
            return fn
        return deco

    def context(self, fn):
        self.contexts.append(fn)
        return fn

    def on(self, event):
        def deco(fn):
            self.events.setdefault(event, []).append(fn)
            return fn
        return deco

    def emit(self, event, **payload):
        for fn in self.events.get(event, []):
            fn(**payload)

    def migrate(self, sql):
        return None

    def chat_command(self, *a, **k):
        return lambda fn: fn

    def schedule(self, *a, **k):
        return lambda fn: fn

    def focus_line(self, agent="hr.head"):
        said = [c({"id": agent, "department": "hr"}, "x") for c in self.contexts]
        return next((s for s in said if s and s.startswith("Hozirgi suhbat")), None)


@pytest.fixture
def world(db):
    from hrapp.apps.hr.core.models import EmployeeProfile, Office
    from hrapp.apps.hr.recruitment import services as rs
    from hrapp.apps.hr.recruitment.models import Candidate, Job, JobStatus
    from hrapp.apps.hr.recruitment.yollash import outreach
    from hrapp.apps.hr.recruitment.yollash_models import OutreachContact, OutreachMessage, OutreachStatus
    from hrapp.apps.staff.models import Employee
    from django.utils import timezone
    rs.ensure_system_stages()
    office = Office.objects.create(name="Chilonzor filiali", city="Toshkent")
    job = Job.objects.create(title="IT texnik yordam mutaxassisi", status=JobStatus.ACTIVE, office="Chilonzor filiali")
    jasur = outreach._reserve_card(origin="TELEGRAM", ref="tg:it:196", url="", first_name="Jasur",
                                   headline="IT texnik yordam", username="jasur_pul", phone="+998 93 777 88 99")
    Candidate.objects.filter(id=jasur.id).update(last_name="Pulatov", job=job)
    jasur.refresh_from_db()
    other = outreach._reserve_card(origin="TELEGRAM", ref="tg:it:197", url="", first_name="Jasur",
                                   headline="Sotuvchi", username="jasur_ali")
    Candidate.objects.filter(id=other.id).update(last_name="Aliyev")
    contact = OutreachContact.objects.create(key="k-jasur_pul", candidate=jasur, first_sent_at=timezone.now())
    OutreachMessage.objects.create(candidate=jasur, contact=contact, text="Salom, Jasur! IT texnik yordam ishi bor.",
                                   status=OutreachStatus.SENT, sent_at=timezone.now())
    staff = Employee.objects.create(full_name="Dilshod Testov", position="Kassir", status="active", phone="+998901112233")
    profile = EmployeeProfile.objects.create(employee=staff, first_name="Dilshod", last_name="Testov",
                                             hired_at=date(2025, 3, 1))
    return {"jasur": jasur, "other": other, "job": job, "office": office, "profile": profile}


def test_jasur_polatov_is_found_in_one_call_with_what_hr_asks_about(world):
    app = FakeApp(OWNER)
    out = app.tools["hr_find"](what="jasur polatov bilan suhbat nima boldi?")
    assert out["found"] == 1, out
    card = out["cards"][0]
    assert card["ref"] == f"K-{world['jasur'].id}" and card["candidate"] == "Jasur Pulatov"
    assert card["vacancy"] == "IT texnik yordam mutaxassisi" and card["stage"]
    rec = card["recruiter"]
    assert rec["first_message"]["status"] == "SENT" and "IT texnik" in rec["first_message"]["text"]
    assert rec["messages_sent"] == 1 and rec["answered"] is False
    text = json.dumps(out, ensure_ascii=False)
    for never in ("gender", "age", "passport", "pinfl", "address"):
        assert f'"{never}"' not in text


@pytest.mark.parametrize("what", ["Жасур Пулатов", "jasr pulatof", "Pulatov", "Poʻlatov Jasur", "@jasur_pul",
                                  "t.me/jasur_pul", "+998 93 777 88 99"])
def test_any_spelling_a_typo_a_username_or_a_phone_finds_the_same_person(world, what):
    out = FakeApp(OWNER).tools["hr_find"](what=what)
    assert [c["ref"] for c in out["cards"]] == [f"K-{world['jasur'].id}"], (what, out)


def test_a_k_number_opens_that_card_and_only_jasur_is_ambiguous(world):
    app = FakeApp(OWNER)
    out = app.tools["hr_find"](what=f"K-{world['jasur'].id}")
    assert out["by"] == "reference" and out["cards"][0]["candidate"] == "Jasur Pulatov"
    both = app.tools["hr_find"](what="Jasur")
    assert {c["candidate"] for c in both["cards"]} == {"Jasur Pulatov", "Jasur Aliyev"} and both["found"] == 2


def test_employees_vacancies_and_offices_are_found_too(world):
    app = FakeApp(OWNER)
    emp = app.tools["hr_find"](what="Dilshot Testov")
    assert emp["cards"][0]["type"] == "employee" and emp["cards"][0]["employee"] == "Dilshod Testov"
    vac = app.tools["hr_find"](what="texnik yordam", kind="vacancy")
    assert vac["cards"][0]["ref"] == f"V-{world['job'].id}"
    off = app.tools["hr_find"](what="Чилонзор", kind="ofis")
    assert off["cards"][0]["ref"] == f"O-{world['office'].id}" and off["cards"][0]["office"] == "Chilonzor filiali"
    none = app.tools["hr_find"](what="Umid Karimov")
    assert none["found"] == 0 and none["note"]


def test_a_stranger_and_a_group_are_refused_and_read_nothing(world):
    for asker in (STRANGER, dict(OWNER, in_group=True), None):
        out = FakeApp(asker).tools["hr_find"](what="jasur polatov")
        assert out.get("refused") is True, asker
        assert "Pulatov" not in json.dumps(out, ensure_ascii=False)


def test_one_match_becomes_the_focus_and_the_next_question_carries_it(world):
    app = FakeApp(OWNER)
    assert app.focus_line() is None
    app.tools["hr_find"](what="jasur polatov")
    line = app.focus_line()
    ref = f"K-{world['jasur'].id}"
    assert line.startswith(f"Hozirgi suhbat: {ref} Jasur Pulatov — nomzod"), line
    assert "xabar yuborilgan" in line and "javob yoʻq" in line
    assert "Jasur Pulatov" in app.engine.masker().known                 # masked like the tools' answers
    assert app.focus_line("hr.onboarding") is None                       # never in a trainee's lesson
    two = app.tools["hr_find"](what="Jasur")                              # two matches: the focus stays
    assert two["found"] == 2 and app.focus_line().startswith(f"Hozirgi suhbat: {ref} ")


def test_the_focus_is_per_person_and_never_shown_to_someone_who_may_not_read(world):
    owner = FakeApp(OWNER)
    owner.tools["hr_find"](what="jasur polatov")
    stranger = FakeApp(STRANGER)
    stranger.focus.add(fokus.person_key(STRANGER), "candidate", world["jasur"].id)
    assert stranger.focus_line() is None
    assert FakeApp(HR_APPROVER).focus_line() is None                     # another person, another memory


def test_a_card_the_agent_opened_or_named_becomes_the_focus(world):
    app = FakeApp(OWNER)
    ref = f"K-{world['other'].id}"
    app.emit("tool_call", agent="hr.head", name="hr-desk__hr_candidate", input={"who": "Jasur Aliyev"}, error=False,
             depth=0, result=json.dumps({"ref": ref, "candidate": "Jasur Aliyev"}))
    assert app.focus_line().startswith(f"Hozirgi suhbat: {ref} Jasur Aliyev")
    app.emit("tool_call", agent="hr.head", name="hr-desk__hr_staff", input={}, error=False, depth=0,
             result=json.dumps({"ref": f"K-{world['jasur'].id}"}))           # not a card tool: nothing changes
    assert app.focus_line().startswith(f"Hozirgi suhbat: {ref} ")
    jref = f"K-{world['jasur'].id}"
    app.emit("turn_end", agent="hr.head", task="u kim edi", text=f"Bu {jref}, Jasur Pulatov.", tools=[], depth=0)
    assert app.focus_line().startswith(f"Hozirgi suhbat: {jref} ")
    app.emit("turn_end", agent="hr.head", task="ro'yxat", text=f"{ref} va {jref}", tools=[], depth=0)
    assert app.focus_line().startswith(f"Hozirgi suhbat: {jref} ")       # two named: no change


# ------------------------------------------------------------------ the HR department as installed
def _agents():
    import yaml
    out = {}
    for p in (ROOT / "marketplace/departments/hr/agents").glob("*.yaml"):
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        out[d["id"]] = d
    return out


def _grants(package):
    import yaml
    return yaml.safe_load((ROOT / f"marketplace/packages/{package}/package.yaml").read_text(encoding="utf-8"))["grants"]


def test_hbb_can_do_everything_its_team_can():
    agents = _agents()
    head = set(agents["head"]["tools"])
    for sub in ("recruiter", "payroll", "analyst"):
        assert set(agents[sub]["tools"]) <= head, (sub, set(agents[sub]["tools"]) - head)
    assert "builtin:schedule_followup" in head and "builtin:delegate" in head
    for package in ("hr-desk", "hr-payroll-desk"):
        g = _grants(package)
        for sub in ("hr.recruiter", "hr.payroll", "hr.analyst"):
            assert set(g.get(sub, [])) <= set(g.get("hr.head", [])) | set(g.get("hr", [])), (package, sub)
    assert "hr_find" in _grants("hr-desk")["hr.head"]
    prompt = agents["head"]["prompt"]["uz"]
    assert "hr_find" in prompt and "Hozirgi suhbat" in prompt and "schedule_followup" in prompt


def test_the_router_reads_that_the_team_works_only_through_hbb():
    """The router (runtime/routing.py) is shown each agent's role: HR's team says it is reached through H.B.B."""
    agents = _agents()
    for sub in ("recruiter", "payroll", "analyst"):
        assert "H.B.B (hr.head)" in agents[sub]["role"]["en"] and "never answers people directly" in agents[sub]["role"]["en"]
    assert "ONLY HR agent" in agents["head"]["role"]["en"]


def test_the_router_never_offers_hrs_team_as_a_choice():
    """HR's team is `routed: false` (schema.AgentDef): the router offers only H.B.B; tests/test_routing.py checks it live."""
    agents = _agents()
    for sub in ("recruiter", "payroll", "analyst", "onboarding"):
        assert agents[sub].get("routed") is False
    assert agents["head"].get("routed", True) is True


# ------------------------------------------------------------------ «yarat … va suhbat qil» in one approved call
# The prod case of 01.12 18:06 (approval #11): «… degan yangi nomzod yarat uni telegrami @… va uni it mutaxassis boyicha
# suhbat qil» → hr_add_to_reserve (no vacancy, though «IT texnik yordam mutaxassisi» was open); after «Tasdiqlash» the
# chat read «✅ Bajarildi: Added to the reserve. Show the card; the recruiter can write to them (write_to_candidate).»
# and nobody wrote to the person.
def test_the_reserve_preview_says_an_open_vacancy_fits(world):
    out = FakeApp(OWNER).tools["hr_add_to_reserve"](name="Sardor Karimov", telegram="@sardor_k_test",
                                                    position="it mutaxassis", dry_run=True)
    assert out["vacancy_fits"] == "IT texnik yordam mutaxassisi" and "hr_add_candidate" in out["note"]


def test_add_and_interview_is_one_approved_call_with_a_human_line_and_the_focus(world):
    from hrapp.apps.hr.recruitment.models import Candidate
    from hrapp.apps.hr.recruitment.yollash_models import OutreachMessage
    from hrapp.apps.operations.models import Approval
    from hrapp.runtime import acting
    app = FakeApp(OWNER)
    check = app.tools["hr_add_candidate"](name="Sardor Karimov", vacancy="it mutaxassis", telegram="@sardor_k_test",
                                          interview=True, dry_run=True)
    assert "IT texnik yordam mutaxassisi" in check["preview"] and "suhbat boshlanadi" in check["preview"]
    row = Approval.objects.create(agent="hr.head", action="hr-desk:hr_add_candidate", asked_by="telegram:1001",
                                  status="running")
    app.engine._asker = None                                        # the engine runs an approved call: nobody asks
    with acting.calling("hr.head", row.id, "Egasi"):
        done = app.tools["hr_add_candidate"](name="Sardor Karimov", vacancy="it mutaxassis", telegram="@sardor_k_test",
                                             interview=True)
    ref = done["added"]["ref"]
    c = Candidate.objects.get(id=int(ref[2:]))
    assert c.job.title == "IT texnik yordam mutaxassisi" and c.card.telegram_username == "sardor_k_test"
    assert OutreachMessage.objects.filter(candidate=c).exists()     # written to in the same call
    assert done["interview"].get("done") or done["interview"].get("draft_id"), done["interview"]
    msg = done["message"]
    assert msg.startswith("Sardor Karimov «IT texnik yordam mutaxassisi» vakansiyasiga nomzod") and ref in msg
    for never in ("write_to_candidate", "Show the card", "Added"):
        assert never not in msg
    app.engine._asker = OWNER                                       # the next message of the one who asked
    assert app.focus_line().startswith(f"Hozirgi suhbat: {ref} Sardor Karimov")


def test_without_interview_nobody_is_written_to_and_the_line_is_in_russian_for_a_russian_reader(world):
    from hrapp.apps.hr.recruitment.yollash_models import OutreachMessage
    from hrapp.runtime import acting
    app = FakeApp(OWNER)
    app.engine.lang = "ru"
    with acting.calling("hr.head", 77, "Egasi", lang="ru"):
        done = app.tools["hr_add_to_reserve"](name="Ольга Петрова", telegram="@olga_p_test", position="Бухгалтер")
    assert done["message"].startswith("Ольга Петрова добавлен(а) в резерв") and "без вакансии" in done["message"]
    assert "interview" not in done
    assert not OutreachMessage.objects.filter(candidate_id=int(done["added"]["ref"][2:])).exists()
