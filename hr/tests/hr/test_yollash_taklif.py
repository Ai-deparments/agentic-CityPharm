"""The invitation to an interview after the recruiter's conversation (recruitment/yollash/taklif.py, the owner's words
2026-11-27): the closing words said once; HR told in the HR bot with a short summary and «Suhbatga taklif qilish» /
«Rad etish»; one HR person picks the branch, who meets them, the day and the time with buttons (rights checked in code
on every press, each step kept in the database); after «Yuborish» the candidate's own door sends the time, the place on
the map, the way, the branch's picture and video and the host's photo — each part once. No network: the transport,
the HR bot and the model are fakes. Every name here is invented."""

from __future__ import annotations

import contextlib
import importlib.util
import json
from datetime import date, datetime, time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from hrapp.apps.hr import files as hr_files
from hrapp.apps.hr.attendance.models import AttendanceLocation
from hrapp.apps.hr.core.models import EmployeeProfile, Office
from hrapp.apps.hr.recruitment.models import ActivityKind, Candidate, CandidateActivity, RecruitmentStage, StageKind
from hrapp.apps.hr.recruitment.yollash import interview, taklif
from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot
from hrapp.apps.hr.recruitment.yollash.recruiter import AccountTransport
from hrapp.apps.hr.recruitment.yollash_models import CandidateCard, InterviewInvite, RecruitingEvent
from hrapp.apps.staff.models import Employee
from hrapp.runtime.llm import ScriptedLLM

from test_yollash import (FakeTransport, UID, _company_clock, apply, grade, job, say, started)  # noqa: F401 (fixtures)

pytestmark = pytest.mark.django_db

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 11, 27, 10, 0)            # a Friday, 10:00 on the company's clock
BOSS, OTHER_HR, STRANGER = 9_100_001, 9_100_002, 9_100_003
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
PEOPLE = {BOSS: {"name": "Dilnoza", "owner": True, "language": "uz"},
          OTHER_HR: {"name": "Kamola", "approver_for": ["hr"], "language": "ru"},
          STRANGER: {"name": "Begona", "language": "uz"}}


@pytest.fixture(autouse=True)
def _clock_and_files(monkeypatch, settings, tmp_path):
    settings.HR_FILES_DIR = str(tmp_path / "hr-files")
    monkeypatch.setattr(taklif, "_now", lambda: NOW)


class FakeApi:
    """CompanyAPI's side the HR bot's package uses: who is known on the bot and may use it."""

    def people(self) -> List[Dict[str, Any]]:
        return [{"telegram_id": tid, **p} for tid, p in PEOPLE.items()]

    def person_on(self, front: str, tid: Any) -> Dict[str, Any] | None:
        return PEOPLE.get(int(tid))

    def may_use(self, front: str, person: Any) -> bool:
        return person is not None


class HrBot:
    """The HR bot: what packages.App.tell would send privately."""

    def __init__(self) -> None:
        self.told: List[tuple] = []

    def __call__(self, tid: int, text: str, buttons: Any) -> bool:
        self.told.append((tid, text, buttons))
        return True

    def to(self, tid: int) -> List[tuple]:
        return [t for t in self.told if t[0] == tid]


def profile(first: str, last: str, **kw: Any) -> EmployeeProfile:
    staff = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    return EmployeeProfile.objects.create(employee=staff, first_name=first, last_name=last, status="ACTIVE", **kw)


def ctx(tid: int, arg: str = "", kind: str = "private") -> Dict[str, Any]:
    return {"person": PEOPLE.get(tid), "telegram_id": tid, "arg": arg, "chat_kind": kind, "front": "main",
            "lang": "uz", "button": bool(arg)}


def args(out: Dict[str, Any]) -> List[str]:
    return [b["arg"] for row in out.get("buttons") or [] for b in row]


def arg_of(out: Dict[str, Any], op: str) -> str:
    return next(a for a in args(out) if a.split(".")[1] == op)


@pytest.fixture
def branch(job) -> Dict[str, Any]:
    """The vacancy's branch with its point on the map, its way (text, picture, video) and the person who meets."""
    office = Office.objects.create(name="Chilonzor filiali", address="Bunyodkor koʻchasi, 7",
                                   directions="Metro Chilonzor, 2-chiqish, oʻngga 200 m. Darvozadan kiring.")
    AttendanceLocation.objects.create(name="Chilonzor", office=office, latitude="41.285000", longitude="69.204000")
    Office.objects.create(name="Yashirin ombor")                       # no point on the map: never offered
    office.guide_image = hr_files.keep_media("image", "office", "yol.jpg", "", [JPG], len(JPG))
    office.guide_video = hr_files.keep_media("video", "office", "yol.mp4", "", [MP4], len(MP4))
    office.save()
    host = profile("Sardor", "Aliyev", office=office,
                   photo=hr_files.keep_media("image", "emp", "sardor.png", "", [PNG], len(PNG)))
    job.office_ref = office
    job.save(update_fields=["office_ref"])
    RecruitmentStage.objects.create(name="1-suhbat", kind=StageKind.CUSTOM, role="interview", sort_order=10)   # by its role
    return {"office": office, "host": host}


def interviewed(job, t: FakeTransport, home: str = "Chilonzorda yashayman, ofisga kelaman") -> tuple:
    """A candidate who went through the whole conversation on the candidate bot."""
    llm = ScriptedLLM([grade(3, reply="Xop."), grade(4, reply="Yaxshi."), grade(5, reply="Rahmat, tushunarli!")])
    bot = CandidateBot(t, model=interview.Model(llm, "claude-sonnet-5-5"), company="Gulshan Savdo")
    cand = apply(bot, t, job)
    say(bot, "Ikki yil doʻkonda sotuvchi boʻldim")
    say(bot, "Mijozni tinglayman, arzonroq variant taklif qilaman")
    say(bot, "Dushanbadan chiqa olaman")
    if home and t.last.startswith("Yana bitta narsa"):                 # branches on the map: where they live (joy.py)
        say(bot, home)
    return bot, cand


CLOSING = "Rahmat! Tez orada siz bilan bogʻlanamiz."


# ------------------------------------------------------------------ the end of the conversation

def test_the_closing_words_are_said_once_and_later_messages_do_not_start_again(job, started, branch):
    t = FakeTransport()
    bot, cand = interviewed(job, t)
    assert t.last == CLOSING                                             # the model's own thanks left out
    sent = [m["text"] for m in t.sent]
    assert sum("Tez orada siz bilan bogʻlanamiz" in s for s in sent) == 1
    say(bot, "Salom, javob qachon boʻladi?")
    assert t.last.startswith("Rahmat, HR tez orada siz bilan bogʻlanadi")
    say(bot, "/start")                                                  # never the vacancies or the questions again
    assert t.last.startswith("Rahmat, HR tez orada siz bilan bogʻlanadi")
    assert sum("Tez orada siz bilan bogʻlanamiz" in m["text"] for m in t.sent) == 1
    invite = InterviewInvite.objects.get()
    assert invite.candidate_id == cand.id and invite.status == "NEW"
    assert RecruitingEvent.objects.filter(kind="invite.queued", candidate=cand).count() == 1


def test_hr_gets_the_summary_with_its_buttons_and_no_phone(job, started, branch):
    t = FakeTransport()
    _, cand = interviewed(job, t)
    hr = HrBot()
    assert taklif.tell_pending(hr, FakeApi(), base="https://hr.example.uz") == 2      # the owner and HR's approver
    assert not hr.to(STRANGER)                                          # no recruiting right: told nothing
    tid, text, buttons = hr.to(BOSS)[0]
    assert text.startswith("Aziza Karimova suhbatni tugatdi") and "Sotuvchi-konsultant (Chilonzor filiali)" in text
    assert "Dushanbadan chiqa olaman" not in text                       # short (04.12): the answers are on the card
    assert f"https://hr.example.uz/hr/recruitment/card/{cand.id}" in text
    for secret in ("998", "+998", "aziza_k", str(UID)):
        assert secret not in text, secret
    assert [b["text"] for row in buttons for b in row] == ["Onlayn uchrashuvga chaqirish", "Ofisga chaqirish",
                                                           "Muloyim rad etish"]
    assert [b["command"] for row in buttons for b in row] == ["suhbat", "suhbat", "suhbat"]
    ru = hr.to(OTHER_HR)[0][1]                                           # in that person's language
    assert "закончил беседу" in ru and "Позвать в офис" in json.dumps(hr.to(OTHER_HR)[0][2], ensure_ascii=False)
    assert InterviewInvite.objects.get().status == "TOLD"
    assert taklif.tell_pending(hr, FakeApi()) == 0                       # told once


# ------------------------------------------------------------------ the buttons, up to the candidate

def test_the_whole_way_branch_host_day_time_send_and_the_candidate_gets_everything(job, started, branch):
    t = FakeTransport()
    bot, cand = interviewed(job, t)
    hr = HrBot()
    taklif.tell_pending(hr, FakeApi())
    invite = InterviewInvite.objects.get()
    office, host = branch["office"], branch["host"]

    out = taklif.press(ctx(BOSS, f"{invite.id}.i"))
    assert out["replace"] and "qaysi filialga" in out["text"]
    assert f"{invite.id}.o.{office.id}" in args(out)
    assert not any(a.endswith(f".o.{Office.objects.get(name='Yashirin ombor').id}") for a in args(out))
    out = taklif.press(ctx(BOSS, f"{invite.id}.o.{office.id}"))
    assert "kim kutib oladi" in out["text"] and f"{invite.id}.h.{host.id}" in args(out)
    out = taklif.press(ctx(BOSS, f"{invite.id}.h.{host.id}"))
    labels = [b["text"] for row in out["buttons"] for b in row]
    assert labels[:3] == ["Bugun", "Ertaga", "Indinga"]
    out = taklif.press(ctx(BOSS, f"{invite.id}.d.20261128"))
    times = [b["text"] for row in out["buttons"] for b in row if ":" in b["text"]]
    assert times[0] == "09:00" and times[-1] == "18:00" and len(times) == 19
    out = taklif.press(ctx(BOSS, f"{invite.id}.t.1100"))
    assert out["text"].startswith("Nomzodga yuborilsinmi?") and "Kutib oladi: Sardor Aliyev" in out["text"]
    assert "28-noyabr, shanba, soat 11:00" in out["text"]
    assert not [c for c in t.calls if c[0] != "sendMessage" and c[0] != "sendChatAction"]   # nothing sent before «send»
    out = taklif.press(ctx(BOSS, f"{invite.id}.ok"))
    assert out["text"].startswith("Yuborilyapti")
    invite.refresh_from_db()
    assert invite.status == "SENDING"
    cand.refresh_from_db()
    assert cand.stage.name == "1-suhbat"                                # the interview stage, through transition
    act = CandidateActivity.objects.get(candidate=cand, kind=ActivityKind.INVITED)
    assert "Chilonzor filiali; Sardor Aliyev; 2026-11-28 11:00" in act.detail

    before = len(t.calls)
    assert bot.deliver_notices() == 1
    calls = t.calls[before:]
    methods = [c[0] for c in calls]
    assert methods == ["sendMessage", "sendVenue", "sendMessage", "sendPhoto", "sendVideo", "sendPhoto"]
    intro = calls[0][1]["text"]
    assert intro.startswith("Aziza, sizni suhbatga taklif qilamiz.") and "28-noyabr, shanba, soat 11:00" in intro
    assert "Chilonzor filiali, Bunyodkor koʻchasi, 7" in intro and "Sardor Aliyev" in intro
    assert calls[1][1]["latitude"] == pytest.approx(41.285) and calls[1][1]["longitude"] == pytest.approx(69.204)
    assert "Metro Chilonzor, 2-chiqish" in calls[2][1]["text"]
    assert Path(calls[3][1]["local_file"]).read_bytes() == JPG
    assert Path(calls[4][1]["local_file"]).read_bytes() == MP4
    assert Path(calls[5][1]["local_file"]).read_bytes() == PNG and "Sardor Aliyev" in calls[5][1]["caption"]
    assert all(c[1]["chat_id"] == UID for c in calls)
    invite.refresh_from_db()
    assert invite.status == "SENT" and invite.sent_parts == ["intro", "place", "way", "image", "video", "host"]
    assert bot.deliver_notices() == 0 and len(t.calls) == before + 6     # never twice

    taklif.tell_pending(hr, FakeApi())                                   # the HR person who sent it is told
    assert "taklif yetib bordi" in hr.to(BOSS)[-1][1]
    say(bot, "/start")                                                  # the candidate is reminded, not asked again
    assert t.last == "Suhbat 28-noyabr, shanba, soat 11:00da, Chilonzor filiali. Kutamiz"


def test_a_russian_candidate_gets_it_in_russian_through_the_recruiter_account(job, started, branch):
    t = FakeTransport()
    _, cand = interviewed(job, t)
    CandidateCard.objects.filter(candidate=cand).update(origin="TELEGRAM", language="ru",
                                                        consent_at=datetime(2026, 11, 27, 9, 0).astimezone())
    taklif.tell_pending(HrBot(), FakeApi())
    invite = InterviewInvite.objects.get()
    for a in ("i", f"o.{branch['office'].id}", f"h.{branch['host'].id}", "d.20261130", "t.0930", "ok"):
        taklif.press(ctx(OTHER_HR, f"{invite.id}.{a}"))

    class Account:
        def __init__(self) -> None:
            self.out: List[tuple] = []

        def send(self, peer, text):
            self.out.append(("text", peer, text))
            return len(self.out)

        def send_place(self, peer, lat, lon, title, address):
            self.out.append(("place", peer, lat, lon, title))
            return len(self.out)

        def send_media(self, peer, path, caption, video=False):
            self.out.append(("video" if video else "photo", peer, Path(path).read_bytes()[:4], caption))
            return len(self.out)

    from hrapp.apps.hr.recruitment.yollash.recruiter import AccountRecruiter
    account = Account()
    talker = AccountRecruiter(account)
    assert CandidateBot(FakeTransport()).deliver_invites() == 0          # the bot is not this candidate's door
    assert talker.deliver_invites() == 1
    kinds = [o[0] for o in account.out]
    assert kinds == ["text", "place", "text", "photo", "video", "photo"]
    assert account.out[0][2].startswith("Aziza, приглашаем вас на собеседование.") and "30 ноября, понедельник, в 09:30" in account.out[0][2]
    assert account.out[2][2].startswith("Как добраться:") and account.out[5][3] == "Вас встретит: Sardor Aliyev"


def test_an_account_that_cannot_send_media_still_sends_the_text_and_a_map_link(job, started, branch):
    t = FakeTransport()
    _, cand = interviewed(job, t)
    CandidateCard.objects.filter(candidate=cand).update(origin="TELEGRAM")
    taklif.tell_pending(HrBot(), FakeApi())
    invite = InterviewInvite.objects.get()
    for a in ("i", f"o.{branch['office'].id}", f"h.{branch['host'].id}", "d.20261128", "t.1000", "ok"):
        taklif.press(ctx(BOSS, f"{invite.id}.{a}"))
    sent: List[str] = []
    transport = AccountTransport(SimpleNamespace(send=lambda peer, text: sent.append(text) or 1))
    from hrapp.apps.hr.recruitment.yollash.recruiter import AccountRecruiter
    talker = AccountRecruiter.__new__(AccountRecruiter)
    CandidateBot.__init__(talker, transport)
    assert talker.deliver_invites() == 1
    assert sent[0].startswith("Aziza, sizni suhbatga taklif qilamiz.")
    assert sent[1] == "https://maps.google.com/?q=41.285000,69.204000" and sent[2].startswith("Qanday yetib kelish:")
    assert InterviewInvite.objects.get().status == "SENT"


# ------------------------------------------------------------------ refusal, rights, restarts

def test_reject_from_the_bot_goes_through_the_cabinets_decision(job, started, branch):
    t = FakeTransport()
    bot, cand = interviewed(job, t)
    taklif.tell_pending(HrBot(), FakeApi())
    invite = InterviewInvite.objects.get()
    out = taklif.press(ctx(BOSS, f"{invite.id}.r"))
    assert "rad etish sababi" in out["text"] and len(out["buttons"]) == 5
    out = taklif.press(ctx(BOSS, f"{invite.id}.rr.0"))
    assert "rad etildi: Tajribasi yetarli emas" in out["text"]
    card = CandidateCard.objects.get(candidate=cand)
    cand.refresh_from_db()
    assert card.decision == "REJECTED" and card.notice == "REJECTED" and cand.stage.kind == StageKind.REJECTED
    assert cand.reject_reason == "Tajribasi yetarli emas"
    assert InterviewInvite.objects.get().status == "REJECTED"
    assert bot.deliver_notices() == 1 and "bu safar" in t.last.lower()     # the bot's polite no (texts.REJECTS)
    assert taklif.press(ctx(OTHER_HR, f"{invite.id}.i"))["text"] == "Этому кандидату отказано."


def test_only_the_hr_person_who_took_it_goes_on_and_rights_are_checked_in_code(job, started, branch):
    t = FakeTransport()
    interviewed(job, t)
    taklif.tell_pending(HrBot(), FakeApi())
    invite = InterviewInvite.objects.get()
    assert taklif.press(ctx(STRANGER, f"{invite.id}.i"))["text"].startswith("Nomzodlarni taklif qilish")
    assert taklif.press(ctx(BOSS, f"{invite.id}.i", kind="group"))["text"].startswith("Bu faqat bot bilan shaxsiy")
    assert InterviewInvite.objects.get().status == "TOLD"
    taklif.press(ctx(BOSS, f"{invite.id}.i"))
    out = taklif.press(ctx(OTHER_HR, f"{invite.id}.o.{branch['office'].id}"))
    assert out["text"] == "Этим кандидатом уже занимается Dilnoza."
    assert taklif.press(ctx(OTHER_HR, f"{invite.id}.i"))["text"] == "Этим кандидатом уже занимается Dilnoza."
    invite.refresh_from_db()
    assert invite.by_telegram_id == BOSS and invite.office_id is None and invite.step == "OFFICE"
    assert taklif.press(ctx(BOSS, f"{invite.id}.t.0900"))["text"].endswith("qaysi filialga chaqiramiz?")   # out of order
    assert taklif.press(ctx(BOSS, "../etc"))["text"].startswith("Bu tugma eskirgan")
    taklif.press(ctx(BOSS, f"{invite.id}.x"))                             # cancel: anyone may take it again
    assert InterviewInvite.objects.get().status == "TOLD"
    assert "уже занимается" not in taklif.press(ctx(OTHER_HR, f"{invite.id}.i"))["text"]


def test_a_restart_between_steps_loses_nothing(job, started, branch, monkeypatch):
    t = FakeTransport()
    interviewed(job, t)
    taklif.tell_pending(HrBot(), FakeApi())
    invite = InterviewInvite.objects.get()
    taklif.press(ctx(BOSS, f"{invite.id}.i"))
    taklif.press(ctx(BOSS, f"{invite.id}.o.{branch['office'].id}"))
    # the runtime restarts: nothing in memory — the next press reads the step from the row
    row = InterviewInvite.objects.get()
    assert (row.status, row.step, row.office_id) == ("PICKING", "HOST", branch["office"].id)
    assert taklif.press(ctx(BOSS))["buttons"]                            # /suhbat typed: their candidate is listed
    out = taklif.press(ctx(BOSS, f"{invite.id}.v"))
    assert "kim kutib oladi" in out["text"]
    taklif.press(ctx(BOSS, f"{invite.id}.h.{branch['host'].id}"))
    taklif.press(ctx(BOSS, f"{invite.id}.d.20261127"))                   # today: only the slots still ahead
    out = taklif.press(ctx(BOSS, f"{invite.id}.t.0930"))
    assert out["text"].startswith("Bu vaqt oʻtib ketdi")
    taklif.press(ctx(BOSS, f"{invite.id}.t.1500"))
    taklif.press(ctx(BOSS, f"{invite.id}.ok"))

    class Flaky(FakeTransport):                                          # the video upload breaks the first time
        broke = False

        def call(self, method, **params):
            if method == "sendVideo" and not Flaky.broke:
                Flaky.broke = True
                raise RuntimeError("Telegram sendVideo: timed out")
            return super().call(method, **params)

    flaky = Flaky()
    first = CandidateBot(flaky)
    assert first.deliver_invites() == 0
    assert InterviewInvite.objects.get().sent_parts == ["intro", "place", "way", "image"]
    again = CandidateBot(flaky)                                          # a new process: goes on from the video
    assert again.deliver_invites() == 1
    assert [c[0] for c in flaky.calls] == ["sendMessage", "sendVenue", "sendMessage", "sendPhoto", "sendVideo", "sendPhoto"]
    assert InterviewInvite.objects.get().status == "SENT"


def test_a_decision_made_on_the_web_closes_the_invitation(job, started, branch):
    t = FakeTransport()
    _, cand = interviewed(job, t)
    taklif.tell_pending(HrBot(), FakeApi())
    invite = InterviewInvite.objects.get()
    CandidateCard.objects.filter(candidate=cand).update(decision="HIRED")
    assert taklif.press(ctx(BOSS, f"{invite.id}.i"))["text"] == "Bu nomzod boʻyicha qaror kabinetda qilingan."


def test_no_branch_on_the_map_says_where_to_add_one(job, started):
    t = FakeTransport()
    interviewed(job, t)
    taklif.tell_pending(HrBot(), FakeApi())
    out = taklif.press(ctx(BOSS, f"{InterviewInvite.objects.get().id}.i"))
    assert "Davomat → Lokatsiyalar" in out["text"]


def test_no_staff_at_the_branch_offers_hr_and_managers(job, started, branch):
    t = FakeTransport()
    interviewed(job, t)
    branch["host"].office = None
    branch["host"].save()
    boss = profile("Malika", "Rahimova")
    profile("Javohir", "Qodirov", manager=boss)
    taklif.tell_pending(HrBot(), FakeApi())
    invite = InterviewInvite.objects.get()
    taklif.press(ctx(BOSS, f"{invite.id}.i"))
    out = taklif.press(ctx(BOSS, f"{invite.id}.o.{branch['office'].id}"))
    assert "HR va rahbarlar" in out["text"] and f"{invite.id}.h.{boss.id}" in args(out)


# ------------------------------------------------------------------ the HR bot's package and the kernel

def test_the_hr_desk_package_registers_the_command_and_the_minute_job(job, started, branch):
    spec = importlib.util.spec_from_file_location("t_hr_desk_taklif", ROOT / "marketplace/packages/hr-desk/provider.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    commands, jobs, told = {}, [], []

    class Store:
        @contextlib.contextmanager
        def using(self):
            yield "default"

    class App:
        def __init__(self):
            self.engine = SimpleNamespace(org={}, lang="uz", asker=lambda: None)
            self.hub = SimpleNamespace(api=FakeApi())
            self.config, self.store, self.company_dir = {}, Store(), Path("/nonexistent")

        def tool(self, name):
            return lambda fn: fn

        def context(self, fn):
            return fn

        def chat_command(self, name, **kw):
            assert kw.get("private") is True
            return lambda fn: commands.setdefault(name, fn)

        def schedule(self, when):
            assert when in ("* * * * *", "daily@09:00")          # the minute jobs; the tasks' morning reminder (03.12)
            return lambda fn: (jobs.append(fn) if when == "* * * * *" else None) or fn

        def command(self, name):
            return lambda fn: fn

        def tell(self, tid, text, buttons=None, front="main", feature=None):
            told.append((tid, front))
            return True

    module.register(App())
    t = FakeTransport()
    interviewed(job, t)
    for fn in jobs:
        fn()
    assert sorted(told) == [(BOSS, "main"), (OTHER_HR, "main")]
    invite = InterviewInvite.objects.get()
    assert "qaysi filialga" in commands["suhbat"](ctx(BOSS, f"{invite.id}.i"))["text"]


def test_a_package_step_replaces_the_pressed_message():
    from hrapp.runtime.packages import PackageHub
    hub = PackageHub.__new__(PackageHub)
    hub.chat_commands, hub.engine = {}, SimpleNamespace(store=SimpleNamespace(audit=lambda *a: None))
    assert hub.reply("hr-desk", {"text": "x", "buttons": [], "replace": True})["replace"] is True
    assert "replace" not in hub.reply("hr-desk", {"text": "x", "buttons": []})

    from hrapp.runtime import telegram
    edits: List[tuple] = []
    gw = telegram.TelegramGateway.__new__(telegram.TelegramGateway)
    gw.call = lambda method, **p: edits.append((method, p))
    assert gw._replace("7", 42, {"text": "Ertaga?", "buttons": [[{"text": "Ha", "data": "pkg:hr-desk:suhbat:1.ok"}]]})
    assert edits[0][0] == "editMessageText" and edits[0][1]["message_id"] == 42
    assert edits[0][1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "pkg:hr-desk:suhbat:1.ok"


# ------------------------------------------------------------------ the cabinet: a branch's way, a person's photo

GOOD = "plov-va-choy-har-kuni"


def _admin(login: str = "taklifadmin", permission: str = "hr.*") -> Client:
    from django.db import connection

    from hrapp.apps.accounts.backends import LOGIN_THROTTLE
    from hrapp.apps.accounts.models import Role, RolePermission, WebUser
    from hrapp.apps.hr.core.models import RoleScope
    LOGIN_THROTTLE.hits.clear()
    with connection.cursor() as cur:
        cur.execute("ALTER TABLE web_role_permissions DROP CONSTRAINT IF EXISTS web_role_permissions_permission_check")
        cur.execute("ALTER TABLE web_role_permissions ADD CONSTRAINT web_role_permissions_permission_check "
                    "CHECK (permission = '*' OR permission ~ %s)", [r"^[a-z][a-z_]*(\.[a-z_]+)*\.([a-z_]+|\*)$"])
    role = Role.objects.create(key=f"t_{login}", name=login)
    RolePermission.objects.create(role=role, permission=permission)
    RoleScope.objects.create(role=role, scope="ALL")
    WebUser.objects.create_user(login, GOOD, "Malika HR", None, [role.key])
    client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
    r = client.post("/api/auth/login", json.dumps({"login": login, "password": GOOD}), content_type="application/json")
    assert r.status_code == 200, r.content
    client.csrf = r.json()["csrf"]
    return client


def test_the_cabinet_keeps_an_offices_way_and_a_persons_photo(django_capture_on_commit_callbacks):
    web = _admin()
    office = Office.objects.create(name="Sergeli filiali")
    r = web.post("/api/hr/offices/change", json.dumps({"id": office.id, "directions": "Bozor yonida"}),
                 content_type="application/json", HTTP_X_CSRF_TOKEN=web.csrf)
    assert r.status_code == 200 and r.json()["directions"] == "Bozor yonida" and r.json()["hasVideo"] is False

    def up(path, name, content, mime):
        return web.post("/api/hr/" + path, {"file": SimpleUploadedFile(name, content, mime)}, HTTP_X_CSRF_TOKEN=web.csrf)
    assert up(f"offices/{office.id}/media/video/upload", "yol.mp4", MP4, "video/mp4").json()["hasVideo"] is True
    assert up(f"offices/{office.id}/media/image/upload", "yol.jpg", JPG, "image/jpeg").json()["hasImage"] is True
    assert up(f"offices/{office.id}/media/video/upload", "yol.mp4", b"<html>" + b"x" * 40, "video/mp4").status_code == 415
    assert up(f"offices/{office.id}/media/image/upload", "yol.gif", b"GIF89a", "image/gif").status_code == 415
    shown = web.get(f"/api/hr/offices/{office.id}/media/video")
    assert shown.status_code == 200 and shown["Content-Type"] == "video/mp4" and b"".join(shown.streaming_content) == MP4
    first = Office.objects.get(id=office.id).guide_image
    with django_capture_on_commit_callbacks(execute=True):
        up(f"offices/{office.id}/media/image/upload", "yangi.png", PNG, "image/png")
    assert not (Path(hr_files.files_dir()) / first).exists()               # the picture before it is gone
    r = web.post(f"/api/hr/offices/{office.id}/media/video/remove", "{}", content_type="application/json",
                 HTTP_X_CSRF_TOKEN=web.csrf)
    assert r.status_code == 200 and r.json()["hasVideo"] is False

    person = profile("Nodira", "Usmonova")
    r = up(f"employees/{person.id}/photo/upload", "nodira.jpg", JPG, "image/jpeg")
    assert r.status_code == 200 and r.json()["hasPhoto"] is True
    assert b"".join(web.get(f"/api/hr/employees/{person.id}/photo").streaming_content) == JPG
    assert web.get(f"/api/hr/employees/{person.id}/photo")["X-Content-Type-Options"] == "nosniff"


def test_media_rules():
    with pytest.raises(hr_files.HrError) as big:
        hr_files.media_check("video", "a.mp4", "video/mp4", hr_files.MAX_VIDEO_BYTES + 1)
    assert big.value.status == 413
    with pytest.raises(hr_files.HrError) as kind:
        hr_files.media_check("image", "a.mp4", "", 10)
    assert kind.value.status == 415
    assert hr_files.keep_media("video", "o", "a.mp4", "", [MP4], len(MP4)).endswith(".mp4")
    assert taklif.slots(date(2026, 11, 27), NOW)[0] == time(10, 30)       # today: from 30 min ahead
    assert len(taklif.days(datetime(2026, 11, 27, 18, 0))) == 7 and taklif.days(datetime(2026, 11, 27, 18, 0))[0] == date(2026, 11, 28)


def _send(web: Client, path: str, body: dict):
    return web.post("/api/hr/" + path, json.dumps(body), content_type="application/json", HTTP_X_CSRF_TOKEN=web.csrf)


def test_the_cabinet_invites_through_the_same_send_403_without_the_right_and_a_second_time_is_a_move(job, started,
                                                                                                      branch):
    t = FakeTransport()
    bot, cand = interviewed(job, t)
    taklif.tell_pending(HrBot(), FakeApi())
    office, host = branch["office"], branch["host"]
    viewer = _admin("taklifviewer", "hr.recruitment.view")
    assert viewer.get(f"/api/hr/recruitment/cards/{cand.id}/invite-options").status_code == 403
    body = {"officeId": office.id, "hostId": host.id, "date": "2026-11-28", "time": "11:00"}
    assert _send(viewer, f"recruitment/cards/{cand.id}/invite", body).status_code == 403
    assert InterviewInvite.objects.get().status == "TOLD"

    web = _admin()
    got = web.get(f"/api/hr/recruitment/cards/{cand.id}/invite-options").json()
    assert got["offices"][0]["id"] == office.id and got["offices"][0]["hosts"][0]["name"] == "Sardor Aliyev"
    assert got["offices"][0]["latitude"] == pytest.approx(41.285) and got["days"][1]["slots"][0] == "09:00"
    shown = _send(web, f"recruitment/cards/{cand.id}/invite", {**body, "preview": True}).json()
    assert [p["kind"] for p in shown["preview"]] == ["intro", "place", "way", "image", "video", "host"]
    assert InterviewInvite.objects.get().status == "TOLD"                # a preview changes nothing
    assert _send(web, f"recruitment/cards/{cand.id}/invite", {**body, "time": "08:00"}).status_code == 400
    r = _send(web, f"recruitment/cards/{cand.id}/invite", body)
    assert r.status_code == 200, r.content
    invite = InterviewInvite.objects.get()                              # the bot's waiting invitation, not a second one
    assert invite.status == "SENDING" and invite.by_name == "Malika HR"
    assert "Suhbatga taklif: Chilonzor filiali; Sardor Aliyev; 2026-11-28 11:00" in \
        CandidateActivity.objects.get(candidate=cand, kind=ActivityKind.INVITED).detail
    assert taklif.press(ctx(BOSS, f"{invite.id}.i"))["text"] == "Taklif nomzodga yuborilyapti."
    assert bot.deliver_notices() == 1 and InterviewInvite.objects.get().status == "SENT"
    assert taklif.press(ctx(BOSS, f"{invite.id}.i"))["text"] == "Bu nomzod suhbatga taklif qilingan."

    again = _send(web, f"recruitment/cards/{cand.id}/invite", {**body, "time": "15:00"})
    assert again.status_code == 409                                     # never twice by mistake
    moved = _send(web, f"recruitment/cards/{cand.id}/invite", {**body, "time": "15:00", "reschedule": True})
    assert moved.status_code == 200
    before = len(t.sent)
    assert bot.deliver_notices() == 1
    assert t.sent[before]["text"].startswith("Suhbat vaqti oʻzgardi.") and "soat 15:00" in t.sent[before]["text"]
    assert CandidateActivity.objects.filter(candidate=cand, kind=ActivityKind.INVITED).count() == 2


def test_the_vacancys_hiring_team_first_meets_by_default_in_the_bot_and_the_cabinet(job, started, branch):
    """01.12: the first of the vacancy's hiring team is the default host — first and marked ✓ in the HR bot, named in
    invite-options (`defaultHostId`), accepted though they sit at no branch (an HR person at the head office). An empty
    team: as before (the branch's own staff, nobody preselected). The team keeps the order HR chose it in."""
    from hrapp.apps.hr.recruitment import services as rs
    t = FakeTransport()
    _, cand = interviewed(job, t)
    taklif.tell_pending(HrBot(), FakeApi())
    invite = InterviewInvite.objects.get()
    office, sardor = branch["office"], branch["host"]
    assert taklif.default_host(job) is None
    before = taklif.options(cand.id)
    assert before["defaultHostId"] is None and before["offices"][0]["hosts"][0]["id"] == sardor.id

    gulnora = profile("Gulnora", "Karimova")                            # HR, no branch
    nodira = profile("Nodira", "Saidova", office=office)
    rs._set_team(job, [gulnora.id, nodira.id])
    assert taklif.default_host(job) == gulnora
    rs._set_team(job, [nodira.id, gulnora.id])                          # the same people: the first added stays first
    assert taklif.default_host(job) == gulnora

    taklif.press(ctx(BOSS, f"{invite.id}.i"))
    out = taklif.press(ctx(BOSS, f"{invite.id}.o.{office.id}"))
    first = out["buttons"][0][0]
    assert first["text"] == "✓ Gulnora Karimova" and first["arg"] == f"{invite.id}.h.{gulnora.id}"
    assert "Vakansiya boʻyicha kutib oluvchi: Gulnora Karimova" in out["text"]
    assert f"{invite.id}.h.{sardor.id}" in args(out)                    # the branch's staff still offered
    out = taklif.press(ctx(BOSS, f"{invite.id}.h.{gulnora.id}"))
    invite.refresh_from_db()
    assert invite.host == gulnora and invite.step == "DAY"
    taklif.press(ctx(BOSS, f"{invite.id}.x"))                           # put back: the cabinet sends it

    got = _admin().get(f"/api/hr/recruitment/cards/{cand.id}/invite-options").json()
    assert got["defaultHostId"] == gulnora.id and got["offices"][0]["hosts"][0]["id"] == gulnora.id
    r = _send(_admin("taklifadmin2"), f"recruitment/cards/{cand.id}/invite",
              {"officeId": office.id, "hostId": gulnora.id, "date": "2026-11-28", "time": "11:00"})
    assert r.status_code == 200, r.content
    assert InterviewInvite.objects.get(id=invite.id).host == gulnora

    gulnora.status = "INACTIVE"                                         # left: the next of the team
    gulnora.save()
    assert taklif.default_host(job) == nodira
