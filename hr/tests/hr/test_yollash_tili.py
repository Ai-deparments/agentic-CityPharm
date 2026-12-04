"""The recruiter talks like a person, and HR gets a short summary with three buttons (the owner, 2026-12-04).

- Stock machine words («tushundim», «yetkazaman», «albatta», «понял», «передам», «xop boʻladi» …) never reach a
  candidate: the code cuts them out of what the model wrote (agents/style.scrub) and the last door (CandidateBot.send)
  drops what is left — however stubborn the model.
- The everyday words («mayli», «xoʻsh», «hozi», «ага», «слушайте» …, and «aka» / «opa» only when the name says it) are
  HR's setting; at most one in a message and not right after a message that had one (yollash/sozlar.py).
- Every interview also asks where they worked, the official and the informal experience; after it the code reads the
  years and checks the places against HR's competitors (yollash/tajriba.py), and HR's summary says it, short.
- Under the summary: «Onlayn uchrashuvga chaqirish» / «Ofisga chaqirish» / «Muloyim rad etish»; each press in the log;
  a press that comes again sends nothing twice; the polite no goes only after HR pressed.
No network, no real Telegram: the transport, the HR bot and the model are fakes. Every name is invented."""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List

import pytest

from hrapp.apps.hr.agents import style
from hrapp.apps.hr.recruitment.models import Candidate
from hrapp.apps.hr.recruitment.yollash import interview, materials, records, recruiter, sozlar, tajriba, taklif, texts
from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot, FloodGuard
from hrapp.apps.hr.recruitment.yollash_models import CandidateCard, InterviewInvite, RecruitingEvent
from hrapp.runtime.llm import LLMReply, ScriptedLLM

from test_yollash import FakeTransport, _company_clock, at, grade, job, reserve, started, tg_on  # noqa: F401
from test_yollash_led import ABOUT, Chat, j, written  # noqa: F401
from test_yollash_taklif import (BOSS, NOW, OTHER_HR, FakeApi, HrBot, args, branch, ctx)  # noqa: F401

pytestmark = pytest.mark.django_db
UID = 7_700_001


@pytest.fixture(autouse=True)
def _on(monkeypatch, settings, tmp_path):
    settings.HR_FILES_DIR = str(tmp_path / "hr-files")
    monkeypatch.setattr(taklif, "_now", lambda: NOW)
    monkeypatch.setattr(FloodGuard, "PER_MINUTE", 100)
    monkeypatch.setenv("HR_EXPERIENCE_QUESTIONS", "on")


# ------------------------------------------------------------------ machine words

@pytest.mark.parametrize("model_wrote, sent", [
    ("Tushundim, yetkazaman. Qachondan ishga chiqa olasiz?", "Qachondan ishga chiqa olasiz?"),
    ("Albatta, oylik 6-8 mln", "Oylik 6-8 mln"),
    ("Xop boʻladi", ""),
    ("Hop bo'ladi, rahmat javobingiz uchun!", ""),
    ("Ajoyib! Tushunarli. Kassa bilan ishlaganmisiz?", "Kassa bilan ishlaganmisiz?"),
    ("Qabul qildim, HRga yetkazaman", ""),
    ("Понял, передам HR. Когда сможете выйти?", "Когда сможете выйти?"),
    ("Отлично, спасибо за ответ! Где работали раньше?", "Где работали раньше?"),
    ("Конечно, принято", ""),
    ("Salom, Nur HR dan yozyapman. Qiziqmi?", "Salom. Qiziqmi?"),
    ("Маълумот учун раҳмат. Қачон чиқа оласиз?", "Қачон чиқа оласиз?"),
])
def test_the_code_cuts_the_machine_words(model_wrote, sent):
    assert style.scrub(model_wrote) == sent
    assert style.ai_phrase(sent) == ""


@pytest.mark.parametrize("plain", ["Не понял) Начнём?", "Ha, ertaga 10:00 da kelasizmi?", "Mayli, yozing",
                                   "Sotuvda qancha ishlagansiz?", "Ok. Kassa bilan ishlaganmisiz?"])
def test_a_persons_words_stay_as_they_are(plain):
    assert style.scrub(plain) == plain and style.ai_phrase(plain) == ""


def test_staff_and_candidates_are_two_voices():
    staff = json.dumps(style.TO_STAFF, ensure_ascii=False).lower()
    assert "tushundim" in staff or "hop" in staff                                       # HR colleagues: as before
    assert style.not_for_people("Tushundim, HRga yetkazaman") == "ai"                 # a candidate: never


def test_every_fixed_line_to_a_candidate_is_free_of_machine_words():
    for key, row in texts.T.items():
        for lang in ("uz", "ru"):
            line = row.get(lang) or ""
            assert not style.ai_phrase(line), (key, lang, line)
    for lang, rows in texts.REJECTS.items():
        for row in rows:
            assert not style.ai_phrase(row) and not style.not_for_people(row.format(hi="")), row


class Stubborn:
    """A model that writes «tushundim, yetkazaman» into every reply, however often it is asked again."""

    def __init__(self, reply: str) -> None:
        self.reply, self.calls = reply, []

    def complete(self, model, tier, system, messages, tools, web: bool = False) -> LLMReply:
        self.calls.append(messages)
        return LLMReply([{"type": "text", "text": self.reply}], "end_turn", {"input_tokens": 1, "output_tokens": 1},
                        model)


@pytest.mark.parametrize("reply", [
    j(intent="details", consent=True, reply="Tushundim, yetkazaman. Sotuvda qancha ishlagansiz?",
      ack="Tushunarli, albatta"),
    j(intent="question", consent=True, reply="Tushundim, yetkazaman.", ack="Xop boʻladi"),
    j(intent="other", consent=True, reply="Понял, передам. Отлично, конечно!", ack="Принято"),
])
def test_a_stubborn_model_never_reaches_the_candidate(written, reply):
    llm = Stubborn(reply)
    rec = recruiter.make(written, talk=interview.Model(llm, "m"), company="Namuna Savdo", about=ABOUT)
    chat = Chat(written, rec)
    said = [line for text in ("ha qiziq", "Ismim Jasur, 907654321", "kompaniya nima qiladi?", "ha", "2 yil")
            for line in chat.say(text)]
    assert llm.calls and said                                             # it was asked, and the person was answered
    for line in said:
        low = line.lower()
        assert not style.ai_phrase(line), line
        for word in ("tushundim", "yetkazaman", "tushunarli", "albatta", "понял", "передам", "отлично", "конечно",
                     "принято", "xop"):
            assert word not in low, line


def test_the_last_door_drops_what_only_had_machine_words():
    t = FakeTransport()
    bot = CandidateBot(t)
    bot.send(UID, "Albatta, yetkazaman")
    assert t.sent == [] and RecruitingEvent.objects.filter(kind="bot.ai_words_cut", detail="all of it").exists()
    bot.send(UID, "Tushundim. Qachon kela olasiz?")
    assert t.last == "Qachon kela olasiz?"


# ------------------------------------------------------------------ everyday words

def test_at_most_one_everyday_word_and_not_twice_in_a_row():
    assert sozlar.limit("Mayli aka, xoʻsh, qachondan chiqa olasiz?", lang="uz", addr="aka") == \
        "Mayli, qachondan chiqa olasiz?"
    assert sozlar.limit("Ага, слушайте, давайте завтра", lang="ru") == "Ага, завтра"
    after = sozlar.limit("Mayli, boʻshasangiz yozing", ["Xoʻsh, qayerda yashaysiz?"], lang="uz")
    assert after == "Boʻshasangiz yozing" and sozlar.count(after) == 0
    for text in ("Hozi, mayli, xoʻsh, qalay, gap yoʻq", "Ha, mayli, yoʻq, xoʻsh"):
        assert sozlar.count(sozlar.limit(text, lang="uz"), "uz") <= 1
    assert sozlar.limit("Ha, yoʻq, mayli", lang="uz") == "Ha, yoʻq, mayli"             # plain yes / no: never counted


def test_address_words_only_when_the_name_says_it():
    assert sozlar.address(["Jasur", "Pulatov"]) == "aka" and sozlar.address(["Madina"]) == "opa"
    assert sozlar.address(["Nilufar"]) == "" and sozlar.address(["Sardor", "Karimova"]) == ""   # unclear: none
    assert sozlar.address(["Jasur"], "ru") == ""
    assert sozlar.limit("Opa, ertaga kelasizmi?", lang="uz", addr="aka") == "Ertaga kelasizmi?"
    assert sozlar.limit("Singlim, ertaga kelasizmi?", lang="uz", addr="") == "Ertaga kelasizmi?"
    assert "never «aka»" in sozlar.block("uz", "") and "«aka»" in sozlar.block("uz", "aka")


def test_the_words_are_hrs_setting(started):
    s = records.settings()
    s.recruiter_words = sozlar.clean_setting({"uz": "bemalol, mayli", "address": ["aka"]})
    s.save()
    assert sozlar.configured()["uz"] == ["bemalol", "mayli"] and sozlar.configured()["ru"] == sozlar.DEFAULT["ru"]
    assert sozlar.limit("Bemalol, mayli, yozing", lang="uz") == "Bemalol, yozing"
    assert "«bemalol»" in sozlar.block("uz") and "«xoʻsh»" not in sozlar.block("uz")
    assert sozlar.address(["Madina"]) == ""                                       # HR left «opa» out


# ------------------------------------------------------------------ the interview, read by code

@pytest.mark.parametrize("said, value", [("2 yil", 2.0), ("bir yarim yil", 1.5), ("полтора года", 1.5),
                                          ("6 oy", 0.5), ("2 yil 6 oy", 2.5), ("yoʻq", 0.0), ("нет", 0.0),
                                          ("полгода", 0.5), ("тўрт йил", 4.0), ("rasmiy emas", 0.0),
                                          ("koʻp ishlaganman", None)])
def test_the_years_are_read_by_code(said, value):
    assert tajriba.years(said) == value


def test_competitors_are_found_in_any_spelling():
    rows = tajriba.clean_competitors(["Korzinka | Корзинка", "Makro", {"name": "Texnomart", "variants": ["Техномарт"]}])
    assert tajriba.found_in(["Korzinkada 2 yil kassir boʻldim"], rows) == ["Korzinka"]
    assert tajriba.found_in(["работал в Корзинке и в Макро"], rows) == ["Korzinka", "Makro"]
    assert tajriba.found_in(["Техномартда ишладим"], rows) == ["Texnomart"]
    assert tajriba.found_in(["Makromarketda emas, oilaviy doʻkonda"], rows) == []


def test_the_three_questions_join_the_interview_once():
    qs = interview.build_questions("Sotuvchi", "Doʻkonda sotuv", [], None, always=True)
    crit = [q.criterion for q in qs]
    assert crit.count(interview.PLACES) == crit.count(interview.OFFICIAL) == crit.count(interview.INFORMAL) == 1
    assert len(qs) <= interview.MAX_WITH_ALWAYS
    own = [interview.Question("Rasmiy stajingiz qancha?", "Официальный стаж?", "own", 1)]
    joined = interview.with_checks(own, list(interview.ALWAYS), most=interview.MAX_WITH_ALWAYS)
    assert [q.criterion for q in joined].count(interview.OFFICIAL) == 0               # asked already: not twice
    plain = interview.build_questions("Sotuvchi", "Doʻkonda sotuv", [], None)
    assert interview.PLACES not in [q.criterion for q in plain]                       # only the candidate bot adds them


ANSWERS_UZ = {"qayerlarda": "Korzinkada kassir, keyin oilaviy doʻkonda", "rasmiy staj": "1 yil trudovoy bilan",
              "norasmiy": "bir yarim yil", "qachondan": "Dushanbadan chiqa olaman",
              "sotuvda qancha": "2 yarim yil sotuvda", "eʼtiroz": "Tinglayman, arzonroq variant taklif qilaman"}
ANSWERS_RU = {"где раньше": "В Корзинке кассиром, потом на рынке", "официальный": "полтора года по трудовой",
              "неофициально": "нет", "когда": "С понедельника, график 2/2 удобен",
              "о себе": "Дмитрий, 24 года, полтора года кассиром", "почему": "Люблю работать с людьми",
              "навыки": "Касса, общение с покупателями"}


def talk(name: str, lang: str, answers: Dict[str, str], home: str, log: List[str] | None = None) -> tuple:
    """A whole conversation on the candidate bot: /start, yes, the vacancy, the name, the phone, every question
    (Russian: the fixed questions, which have their Russian words; the test script is Uzbek only)."""
    if lang == "ru":
        materials.use(lambda agent, job_title: [])
    t = FakeTransport()
    llm = ScriptedLLM([grade(4, reply="Tushundim, yetkazaman!") for _ in range(12)])
    bot = CandidateBot(t, model=interview.Model(llm, "claude-sonnet-5-5"), company="Gulshan Savdo")

    def say(text: str = "", **extra: Any) -> None:
        before = len(t.sent)
        msg = {"message_id": 1, "chat": {"id": UID, "type": "private"},
               "from": {"id": UID, "is_bot": False, "first_name": name.split()[0], "username": "cand_x",
                        "language_code": lang}, **extra}
        if text:
            msg["text"] = text
        if log is not None:
            log.append("Nomzod: " + (text or "[kontakt]") if lang == "uz" else "Кандидат: " + (text or "[контакт]"))
        bot.handle({"update_id": 1, "message": msg})
        if log is not None:
            log.extend(("Rekruter: " if lang == "uz" else "Рекрутер: ") + m["text"] for m in t.sent[before:])

    say("/start")
    say("ha" if lang == "uz" else "да")
    if "?" in t.last and ("Shunga" in t.last or "Эта" in t.last or "интересует" in t.last.lower()):
        say("ha" if lang == "uz" else "да")
    else:
        say("Sotuvchi-konsultant")
    say(name)
    say(contact={"user_id": UID, "phone_number": "998901234567"})
    for _ in range(14):
        low = t.last.lower()
        if "bogʻlanamiz" in low or "свяжемся" in low or "свяжется" in low:
            break
        if "yashaysiz" in low or "живёте" in low or "живете" in low:
            say(home)
            continue
        said = next((a for k, a in answers.items() if k in low), "Ha" if lang == "uz" else "Да")
        say(said)
    cand = Candidate.objects.get(card__telegram_user_id=UID)
    return bot, t, cand


def summary_for(cand) -> Dict[str, str]:
    hr = HrBot()
    assert taklif.tell_pending(hr, FakeApi(), base="https://hr.example.uz") == 2
    return {"uz": hr.to(BOSS)[0][1], "ru": hr.to(OTHER_HR)[0][1], "buttons": hr.to(BOSS)[0][2],
            "buttons_ru": hr.to(OTHER_HR)[0][2]}


def set_competitors(*names: Any) -> None:
    s = records.settings()
    s.competitors = tajriba.clean_competitors(list(names))
    s.save()


def test_the_summary_says_both_experiences_and_the_competitor_found(job, started, branch):
    set_competitors("Korzinka | Корзинка", "Makro")
    bot, t, cand = talk("Jasur Pulatov", "uz", ANSWERS_UZ, "Chilonzorda yashayman")
    asked = [m["text"] for m in t.sent]
    assert any("Oldin qayerlarda ishlagansiz" in a for a in asked)
    assert any("Rasmiy staj qancha" in a for a in asked) and any("Norasmiy-chi" in a for a in asked)
    f = tajriba.of(cand)
    assert (f.official_years, f.informal_years, f.total_years, f.competitors) == (1.0, 1.5, 2.5, ["Korzinka"])
    out = summary_for(cand)
    uz, ru = out["uz"], out["ru"]
    assert uz.startswith("Jasur Pulatov suhbatni tugatdi") and "Vakansiya: Sotuvchi-konsultant" in uz
    assert "Staj: jami 2,5 yil (rasmiy 1 yil, norasmiy 1,5 yil)" in uz
    assert "Ishlagan joylari: Korzinkada kassir, keyin oilaviy doʻkonda" in uz
    assert "Raqobatchida ishlagan: Korzinka" in uz and "AI baho" in uz
    assert "Стаж: всего 2,5 года (официально 1 год, неофициально 1,5 года)" in ru
    assert "Работал у конкурентов: Korzinka" in ru
    for secret in ("998", "cand_x", str(UID)):
        assert secret not in uz and secret not in ru
    assert len(uz.splitlines()) <= 12                                                    # short
    assert RecruitingEvent.objects.filter(kind="bot.competitors", candidate=cand, detail="Korzinka").exists()


def test_the_summary_says_no_competitor_and_no_line_without_a_list(job, started, branch):
    set_competitors("Makro", "Havas | Хавас")
    _, _, cand = talk("Jasur Pulatov", "uz", ANSWERS_UZ, "Chilonzorda yashayman")
    out = summary_for(cand)
    assert "Raqobatchilarda ishlamagan" in out["uz"] and "У конкурентов не работал" in out["ru"]
    set_competitors()
    assert "aqobatchi" not in "\n".join(tajriba.lines(tajriba.of(cand), "uz"))         # HR has no list: not a word


def test_a_russian_candidate_with_no_informal_experience(job, started, branch):
    set_competitors("Korzinka | Корзинка")
    _, _, cand = talk("Дмитрий Соколов", "ru", ANSWERS_RU, "Юнусабад")
    f = tajriba.of(cand)
    assert (f.official_years, f.informal_years, f.competitors) == (1.5, 0.0, ["Korzinka"])
    ru = summary_for(cand)["ru"]
    assert "Стаж: всего 1,5 года (официально 1,5 года, неофициально нет)" in ru


# ------------------------------------------------------------------ the three buttons

def press(op: str, invite: InterviewInvite, who: int = BOSS) -> Dict[str, Any]:
    return taklif.press(ctx(who, f"{invite.id}.{op}"))


def test_the_three_buttons_and_the_polite_no_only_after_the_press(job, started, branch):
    bot, t, cand = talk("Jasur Pulatov", "uz", ANSWERS_UZ, "Chilonzorda yashayman")
    out = summary_for(cand)
    assert [b["text"] for row in out["buttons"] for b in row] == ["Onlayn uchrashuvga chaqirish", "Ofisga chaqirish",
                                                                  "Muloyim rad etish"]
    assert [b["text"] for row in out["buttons_ru"] for b in row] == ["Позвать на онлайн-встречу", "Позвать в офис",
                                                                     "Вежливо отказать"]
    sent_before = len(t.sent)
    assert bot.deliver_notices() == 0 and len(t.sent) == sent_before                # nothing before HR pressed
    invite = InterviewInvite.objects.get()
    press("r", invite)
    done = press("rr.0", invite)
    assert "rad etildi" in done["text"]
    assert bot.deliver_notices() == 1
    no = t.last
    assert no.startswith("Jasur aka, ") and "bu safar" in no.lower() and not style.ai_phrase(no)
    assert not style.not_for_people(no) and "Tajriba" not in no                    # never the reason
    press("rr.0", invite)                                                             # pressed again
    press("r", invite, OTHER_HR)
    assert bot.deliver_notices() == 0 and t.last == no                                # said once
    assert CandidateCard.objects.get(candidate=cand).decision == "REJECTED"
    presses = list(RecruitingEvent.objects.filter(kind="invite.press", candidate=cand).values_list("detail", flat=True))
    assert len(presses) == 4 and presses[0].startswith("r by tg") and presses[-1].startswith("r by tg")


def test_online_with_the_companys_own_link_goes_once(job, started, branch):
    s = records.settings()
    s.meet_link = "https://zoom.us/j/123456789"
    s.save()
    bot, t, cand = talk("Jasur Pulatov", "uz", ANSWERS_UZ, "Chilonzorda yashayman")
    summary_for(cand)
    invite = InterviewInvite.objects.get()
    host = branch["host"]
    out = press("n", invite)
    assert "onlayn suhbat (Zoom): kim oʻtkazadi?" in out["text"]
    press(f"h.{host.id}", invite)
    press("d.20261128", invite)
    out = press("t.1100", invite)
    assert "Onlayn: Zoom" in out["text"] and "https://zoom.us/j/123456789" in out["text"]
    press("ok", invite)
    invite.refresh_from_db()
    assert invite.status == "SENDING" and invite.meet_link == "https://zoom.us/j/123456789"
    assert not invite.meet_demo and invite.meet_state == ""                          # nothing made, nothing to fetch
    assert bot.deliver_notices() == 1
    intro = [m["text"] for m in t.sent if "onlayn suhbatga taklif" in m["text"]]
    assert len(intro) == 1 and "(Zoom)" in intro[0] and "https://zoom.us/j/123456789" in intro[0]
    press("ok", invite)                                                               # again: nothing new
    assert bot.deliver_notices() == 0
    assert len([m for m in t.sent if "onlayn suhbatga taklif" in m["text"]]) == 1
    assert RecruitingEvent.objects.filter(kind="invite.press", candidate=cand).count() == 6


def test_the_settings_api_keeps_the_words_the_competitors_and_the_link(started):
    from hrapp.apps.hr.access import HrError
    from hrapp.apps.hr.recruitment.yollash import cards
    out = cards.save_settings({"recruiterWords": {"uz": ["mayli", "xoʻsh"], "address": "aka, opa"},
                               "competitors": "Korzinka | Корзинка\nMakro", "meetLink": "https://meet.google.com/abc-defg-hij"},
                              None)
    assert out["recruiterWords"]["uz"] == ["mayli", "xoʻsh"] and out["recruiterWords"]["address"] == ["aka", "opa"]
    assert out["competitors"] == [{"name": "Korzinka", "variants": ["Корзинка"]}, {"name": "Makro", "variants": []}]
    assert out["meetLink"] == "https://meet.google.com/abc-defg-hij"
    for bad in ("http://zoom.us/j/1", "javascript:alert(1)", "https://x y"):
        with pytest.raises(HrError):
            cards.save_settings({"meetLink": bad}, None)


# ------------------------------------------------------------------ two whole conversations, for the report

def test_two_whole_conversations(job, started, branch):
    """uz and ru, start to the polite no / the online invitation; written to $HR_TILI_TRANSCRIPT when set."""
    set_competitors("Korzinka | Корзинка", "Makro")
    s = records.settings()
    s.meet_link = "https://meet.google.com/abc-defg-hij"
    s.save()
    out: List[str] = []
    for name, lang, answers, home, op in (("Jasur Pulatov", "uz", ANSWERS_UZ, "Chilonzorda yashayman", "r"),
                                          ("Дмитрий Соколов", "ru", ANSWERS_RU, "Юнусабад", "n")):
        log: List[str] = [f"===== {lang} ====="]
        bot, t, cand = talk(name, lang, answers, home, log)
        for line in log:
            if line.startswith(("Rekruter: ", "Рекрутер: ")):
                assert not style.ai_phrase(line.split(": ", 1)[1]), line
                assert sozlar.count(line.split(": ", 1)[1], lang) <= 1, line
        hr = HrBot()
        taklif.tell_pending(hr, FakeApi(), base="https://hr.example.uz")
        tid = BOSS if lang == "uz" else OTHER_HR
        _, text, buttons = hr.to(tid)[0]
        log += ["", "--- HR (" + lang + ") ---", text,
                "[" + "] [".join(b["text"] for row in buttons for b in row) + "]"]
        invite = InterviewInvite.objects.get(candidate=cand)
        before = len(t.sent)
        if op == "r":
            press("r", invite, tid)
            log.append("HR: " + press("rr.0", invite, tid)["text"])
        else:
            press("n", invite, tid)
            press(f"h.{branch['host'].id}", invite, tid)
            press("d.20261128", invite, tid)
            press("t.1100", invite, tid)
            log.append("HR: " + press("ok", invite, tid)["text"])
        bot.deliver_notices()
        log += [("Rekruter: " if lang == "uz" else "Рекрутер: ") + m.get("text", "[foto]") for m in t.sent[before:]]
        out += log + [""]
        CandidateCard.objects.filter(candidate=cand).update(telegram_user_id=None)
        Candidate.objects.filter(id=cand.id).update(phone="")
        from hrapp.apps.hr.recruitment.yollash_models import BotChat
        BotChat.objects.all().delete()
    path = os.environ.get("HR_TILI_TRANSCRIPT")
    if path:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(out))
    assert any("Рекрутер: " in line and "meet.google.com/abc-defg-hij" in line for line in out)
