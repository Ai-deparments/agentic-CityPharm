"""An online interview in Google Meet (recruitment/yollash/joy.py, meet.py, taklif.py; the owner 01.12): the recruiter
asks where the candidate lives and whether the office or online suits them; someone from Tashkent region or another
viloyat is offered online; HR's summary says «Yashaydi: …, afzal koʻradi: …» and has «Onlayn suhbat» next to
«Suhbatga taklif qilish»; the online way is who conducts → day → time → confirm, the room made through the `meetings`
capability (Google Meet's connector, here in its demo mode: a made-up link, said to HR as a demo), the link going to the
candidate and, privately, to the person who conducts it. No network; every name is invented."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hrapp.apps.hr.recruitment.yollash import joy, meet, taklif
from hrapp.apps.hr.recruitment.yollash.bot import FloodGuard
from hrapp.apps.hr.recruitment.yollash_models import CandidateCard, InterviewInvite
from hrapp.runtime.connectors import load_python_tools

from test_yollash import FakeTransport, _company_clock, job, say, started  # noqa: F401 (fixtures)
from test_yollash_taklif import (BOSS, NOW, PNG, FakeApi, HrBot, args, branch, ctx, interviewed)  # noqa: F401

pytestmark = pytest.mark.django_db
ROOT = Path(__file__).resolve().parents[2]
HOST_TG = 9_100_050


@pytest.fixture(autouse=True)
def _clock(monkeypatch, settings, tmp_path):
    settings.HR_FILES_DIR = str(tmp_path / "hr-files")
    monkeypatch.setattr(taklif, "_now", lambda: NOW)
    monkeypatch.setattr(FloodGuard, "PER_MINUTE", 100)
    yield
    meet.use(None)


@pytest.fixture
def meet_demo(monkeypatch):
    """The company's `meetings` capability: Google Meet's own connector, in its demo mode (no keys)."""
    monkeypatch.setenv("GOOGLE_MEET_MODE", "mock")
    from zoneinfo import ZoneInfo
    tools = load_python_tools("google-meet", "tools.py", "mock", ROOT / "marketplace")
    monkeypatch.setitem(tools["create_meeting"].__globals__, "_now",
                        lambda: NOW.replace(tzinfo=ZoneInfo("Asia/Tashkent")))      # the test's company clock
    meet.use(lambda: tools)
    return tools


# ------------------------------------------------------------------ where they live, office or online

@pytest.mark.parametrize("text, kind, far", [
    ("Chirchiqda yashayman", "region", True),
    ("Чирчиқда тураман", "region", True),
    ("Живу в Чирчике", "region", True),
    ("Samarqanddanman, onlayn boʻlsa yaxshi", "other", True),
    ("Chilonzorda yashayman, ofisga kelaman", "city", False),
    ("Юнусободда", "city", False),
])
def test_the_place_is_read_by_code(text, kind, far, job, branch):
    name, got = joy.area(text)
    assert got == kind and joy.far(name, got) is far


def test_the_preference_is_read_by_code():
    assert joy.prefers("onlayn qulay") == "ONLINE" and joy.prefers("Онлайн удобнее") == "ONLINE"
    assert joy.prefers("ofisga kelaman") == "OFFICE" and joy.prefers("приду в офис") == "OFFICE"
    assert joy.prefers("onlayn emas, kelaman") == "OFFICE" and joy.prefers("Chilonzorda") == ""


def test_a_candidate_from_the_region_is_offered_online_and_hr_sees_it(job, started, branch):
    t = FakeTransport()
    bot, cand = interviewed(job, t, home="Chirchiqda yashayman")
    assert t.last == "Chirchiq uzoqroq ekan. Suhbatni onlayn, Google Meet orqali qilsak qulaymi?"
    say(bot, "Ha, qulay")
    assert t.last == "Rahmat! Tez orada siz bilan bogʻlanamiz."              # the closing words, once
    card = CandidateCard.objects.get(candidate=cand)
    assert card.home_area == "Chirchiqda yashayman" and card.prefers == "ONLINE"
    hr = HrBot()
    taklif.tell_pending(hr, FakeApi())
    text, buttons = hr.to(BOSS)[0][1], hr.to(BOSS)[0][2]
    assert "Yashaydi: Chirchiqda yashayman, afzal koʻradi: onlayn" in text
    assert [b["text"] for row in buttons for b in row] == ["Onlayn uchrashuvga chaqirish", "Ofisga chaqirish",
                                                           "Muloyim rad etish"]


def test_a_candidate_from_the_city_is_not_offered_online_and_the_summary_waits_for_the_answer(job, started, branch):
    t = FakeTransport()
    bot, cand = interviewed(job, t, home="")                               # the question stays open
    assert t.last.startswith("Yana bitta narsa: qaysi tuman yoki shaharda yashaysiz?")
    hr = HrBot()
    assert taklif.tell_pending(hr, FakeApi()) == 0                         # a few minutes for the answer
    say(bot, "Юнусободда, офисга бораман")
    assert t.last == "Rahmat! Tez orada siz bilan bogʻlanamiz."
    assert CandidateCard.objects.get(candidate=cand).prefers == "OFFICE"
    assert taklif.tell_pending(hr, FakeApi()) == 2
    assert "Yashaydi: Юнусободда, офисга бораман, afzal koʻradi: ofisga kelish" in hr.to(BOSS)[0][1]


# ------------------------------------------------------------------ the online way, in demo

def test_online_in_demo_makes_a_link_and_sends_it_to_the_candidate_and_the_host(job, started, branch, meet_demo):
    branch["host"].employee.telegram_id = HOST_TG
    branch["host"].employee.save(update_fields=["telegram_id"])
    t = FakeTransport()
    bot, cand = interviewed(job, t)
    hr = HrBot()
    taklif.tell_pending(hr, FakeApi())
    invite = InterviewInvite.objects.get()
    host = branch["host"]

    out = taklif.press(ctx(BOSS, f"{invite.id}.n"))
    assert "onlayn suhbat (Google Meet): kim oʻtkazadi?" in out["text"] and f"{invite.id}.h.{host.id}" in args(out)
    out = taklif.press(ctx(BOSS, f"{invite.id}.h.{host.id}"))
    assert [b["text"] for row in out["buttons"] for b in row][:3] == ["Bugun", "Ertaga", "Indinga"]
    taklif.press(ctx(BOSS, f"{invite.id}.d.20261128"))
    out = taklif.press(ctx(BOSS, f"{invite.id}.t.1100"))
    assert "Onlayn: Google Meet" in out["text"] and "Oʻtkazadi: Sardor Aliyev" in out["text"]
    assert "28-noyabr, shanba, soat 11:00" in out["text"]
    assert "Google Meet xonasini ochish: 2026-11-28 11:00" in out["text"] and "Demo: havola haqiqiy emas." in out["text"]
    out = taklif.press(ctx(BOSS, f"{invite.id}.ok"))
    invite.refresh_from_db()
    assert invite.mode == "ONLINE" and invite.office is None and invite.meet_demo and invite.meet_state == "WAIT"
    assert invite.meet_link.startswith("https://meet.example.org/demo-") and invite.meet_space.startswith("spaces/demo-")
    assert invite.meet_link in out["text"] and "havola DEMO" in out["text"]           # HR is told it is a demo

    before = len(t.calls)
    assert bot.deliver_notices() == 1
    calls = t.calls[before:]
    assert [c[0] for c in calls] == ["sendMessage", "sendPhoto"]                    # no place, no way, no office video
    intro = calls[0][1]["text"]
    assert intro.startswith("Aziza, sizni onlayn suhbatga taklif qilamiz (Google Meet).")
    assert "28-noyabr, shanba, soat 11:00" in intro and invite.meet_link in intro and "Sardor Aliyev" in intro
    assert Path(calls[1][1]["local_file"]).read_bytes() == PNG

    taklif.tell_pending(hr, FakeApi())
    to_hr = hr.to(BOSS)[-1][1]
    assert "taklif yetib bordi" in to_hr and invite.meet_link in to_hr and "havola DEMO" in to_hr
    to_host = hr.to(HOST_TG)[-1][1]
    assert to_host.startswith("Siz onlayn suhbat oʻtkazasiz: Aziza Karimova (Sotuvchi-konsultant)")
    assert invite.meet_link in to_host and "havola DEMO" in to_host
    for secret in ("998", "aziza_k"):
        assert secret not in to_host
    say(bot, "Qachon edi?")
    assert t.last == f"Onlayn suhbat 28-noyabr, shanba, soat 11:00da, Google Meet: {invite.meet_link}"
    from hrapp.apps.hr.recruitment.yollash.cards import card_detail
    card = card_detail(cand.id)                                              # the card's API gives the new fields
    assert card["homeArea"] == "Chilonzorda yashayman, ofisga kelaman" and card["prefers"] == "OFFICE"
    assert card["invite"]["mode"] == "ONLINE" and card["invite"]["meetLink"] == invite.meet_link
    assert card["invite"]["meetDemo"] is True and card["opinion"] is None and card["meetOpinion"] is None


def test_without_the_capability_the_built_in_demo_still_works_and_says_so(job, started, branch):
    t = FakeTransport()
    bot, _ = interviewed(job, t)
    taklif.tell_pending(HrBot(), FakeApi())
    invite = InterviewInvite.objects.get()
    for arg in ("n", f"h.{branch['host'].id}", "d.20261130", "t.1500"):
        taklif.press(ctx(BOSS, f"{invite.id}.{arg}"))
    out = taklif.press(ctx(BOSS, f"{invite.id}.ok"))
    invite.refresh_from_db()
    assert invite.meet_demo and "havola DEMO" in out["text"] and bot.deliver_notices() == 1


def test_a_meeting_system_error_keeps_the_invitation_and_says_why(job, started, branch):
    t = FakeTransport()
    interviewed(job, t)
    taklif.tell_pending(HrBot(), FakeApi())
    invite = InterviewInvite.objects.get()
    meet.use(lambda: {"create_meeting": lambda **kw: {"error": "Google sign-in refused (400, invalid_grant)"}
                      if not kw.get("dry_run") else {"preview": "ok"}})
    for arg in ("n", f"h.{branch['host'].id}", "d.20261130", "t.1500"):
        taklif.press(ctx(BOSS, f"{invite.id}.{arg}"))
    out = taklif.press(ctx(BOSS, f"{invite.id}.ok"))
    assert "Google Meet xonasi ochilmadi (Google sign-in refused (400, invalid_grant))" in out["text"]
    invite.refresh_from_db()
    assert invite.status == "PICKING" and invite.step == "CONFIRM" and not invite.meet_link


def test_the_moved_interview_goes_online_on_the_candidates_day(job, started, branch, meet_demo):
    from test_yollash_kochirish import invited
    t = FakeTransport()
    bot, cand, hr = invited(job, branch, t)                                 # at the branch, 29-noyabr 11:00
    say(bot, "indinga vaqtim yoʻq, ertaga soat 15:00 da boʻladimi?")
    say(bot, "yoʻq, qulaymas")
    taklif.tell_pending(hr, FakeApi())
    moved = InterviewInvite.objects.get(status="MOVE")
    out = taklif.press(ctx(BOSS, f"{moved.id}.n"))
    assert "kim oʻtkazadi?" in out["text"] and "Nomzod soʻragan: 28-noyabr, shanba, 15:00" in out["text"]
    out = taklif.press(ctx(BOSS, f"{moved.id}.h.{branch['host'].id}"))
    assert out["text"].startswith("Nomzodga yuborilsinmi?") and "Onlayn: Google Meet" in out["text"]
    taklif.press(ctx(BOSS, f"{moved.id}.ok"))
    assert bot.deliver_notices() == 1
    intro = next(m["text"] for m in reversed(t.sent) if "onlayn suhbatga" in m["text"])
    assert intro.startswith("Suhbat vaqti oʻzgardi.") and "28-noyabr, shanba, soat 15:00" in intro


def test_the_connector_files_name_only_variable_names():
    """connector.yaml and env_help carry names only; no value is read or kept anywhere in the repository."""
    text = (ROOT / "marketplace/connectors/google-meet/connector.yaml").read_text()
    for name in ("GOOGLE_MEET_CLIENT_ID", "GOOGLE_MEET_CLIENT_SECRET", "GOOGLE_MEET_REFRESH_TOKEN"):
        assert name in text
    assert "ya29." not in text and "1//" not in text and json.dumps("GOCSPX") not in text
