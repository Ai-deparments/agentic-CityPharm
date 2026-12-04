"""The candidate bot talks like a person (the owner's words, 2026-11-18: "he should answer like a person, not like a bot,
and don't make many buttons"; docs/hr-recruiting.md → The candidate bot): one language, from Telegram's
`language_code` or the person's first text; the consent answered in words, nothing stored before the "yes"; the
vacancy asked in words (one: yes / no, several: a number or a part of the name); no buttons but the phone one; no
"Savol 1/5"; short "got it"s from a fixed set; the old version's buttons still work. Every name here is invented."""

from __future__ import annotations

import re
from typing import Any, Dict, List

import pytest

from hrapp.apps.hr.recruitment.models import Candidate, Job, JobStatus
from hrapp.apps.hr.recruitment.yollash import materials, understand
from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot
from hrapp.apps.hr.recruitment.yollash import ovoz
from hrapp.apps.hr.recruitment.yollash.texts import ACKS
from hrapp.apps.hr.recruitment.yollash_models import BotChat, CandidateCard, InterviewAnswer, RecruitingEvent

from test_yollash import (OTHER_UID, PHONE_DIGITS, UID, FakeTransport, _company_clock, apply, job, press,  # noqa: F401
                          say, started)

pytestmark = pytest.mark.django_db

FIVE = ("1. Sotuvda qancha tajribangiz bor?\n2. Mijoz eʼtirozi bilan qanday ishlaysiz?\n3. Kassa bilan ishlaganmisiz?\n"
        "4. Haftada necha kun ishlay olasiz?\n5. Qachondan ishga chiqa olasiz?")


def nothing_kept() -> bool:
    return (BotChat.objects.count() == Candidate.objects.count() == CandidateCard.objects.count()
            == RecruitingEvent.objects.count() == 0)


def markups(t: FakeTransport) -> List[Dict[str, Any]]:
    return [m["reply_markup"] for m in t.sent if "reply_markup" in m]


# ------------------------------------------------------------------ the language

@pytest.mark.parametrize("code,lang", [("ru", "ru"), ("ru-RU", "ru"), ("uz", "uz"), ("en", "uz"), (None, "uz")])
def test_the_language_is_telegrams_and_the_consent_is_in_one_language(job, code, lang):
    t = FakeTransport()
    bot = CandidateBot(t, company="Namuna Savdo")
    say(bot, "/start", lang=code)
    if lang == "ru":
        assert "HR Namuna Savdo" in t.last and t.last.endswith("Начнём?") and "Davom" not in t.last
    else:
        assert "Namuna Savdo HR" in t.last and t.last.endswith("Boshlaymizmi?") and "Продолжим" not in t.last
    assert "reply_markup" not in t.sent[-1] and nothing_kept()


def test_the_consent_keeps_every_promise(job):
    t = FakeTransport()
    bot = CandidateBot(t, company="Namuna Savdo")
    say(bot, "/start")
    uz = t.last
    say(bot, "/start", uid=OTHER_UID, lang="ru")
    ru = t.last
    for words in (("ism", "nomer", "faqat HR", "ishga olish uchun"),
                  ("имя", "номер", "только HR", "для найма")):
        text = uz if words[0] == "ism" else ru
        for w in words:
            assert w.lower() in text.lower(), w
        assert "AI" not in text and "бот" not in text.lower()         # the company's HR (the owner, 2026-11-19)


def test_a_first_russian_text_turns_the_bot_russian_and_the_consent_is_shown_again(job):
    t = FakeTransport()
    bot = CandidateBot(t)
    say(bot, "/start")                                                     # Telegram in Uzbek: the consent in Uzbek
    assert t.last.endswith("Boshlaymizmi?")
    say(bot, "Да")                                                         # agreed to a text they may not read: asked again
    assert t.last.endswith("Начнём?") and nothing_kept()
    say(bot, "да")
    assert BotChat.objects.get().language == "ru" and "Сейчас ищем:" in t.last


def test_a_first_message_without_start_sets_the_language(job):
    t = FakeTransport()
    bot = CandidateBot(t)
    say(bot, "Здравствуйте, у вас есть работа?")
    assert t.last.endswith("Начнём?") and nothing_kept()
    say(bot, "Ҳа, бор", uid=OTHER_UID, lang="ru")                         # Uzbek Cyrillic (ҳ): Uzbek
    assert t.last.endswith("Boshlaymizmi?")


def test_a_yes_in_uzbek_to_a_russian_consent_goes_on_in_uzbek(job):
    t = FakeTransport()
    bot = CandidateBot(t)
    say(bot, "/start", lang="ru")                                          # Telegram in Russian: they read Russian
    assert t.last.endswith("Начнём?")
    say(bot, "Xoʻp", lang="ru")
    assert BotChat.objects.get().language == "uz" and t.last.endswith("Qiziqmi?")


# ------------------------------------------------------------------ the consent, in words

@pytest.mark.parametrize("text,lang", [("ha", "uz"), ("Xoʻp", "uz"), ("mayli", "uz"), ("Roziman", "uz"),
                                       ("Rahmat, ha", "uz"), ("ok", "uz"), ("👍", "uz"), ("Да, давайте", "ru"),
                                       ("Согласна", "ru"), ("конечно", "ru"), ("не против", "ru")])
def test_a_yes_in_words_starts(job, text, lang):
    t = FakeTransport()
    bot = CandidateBot(t)
    say(bot, "/start", lang=lang)
    assert nothing_kept()
    say(bot, text, lang=lang)
    chat = BotChat.objects.get()
    assert chat.language == lang and chat.state == "ASK_JOB" and chat.data["offer"] == [job.id]
    talk = [(t["by"], t["text"]) for t in chat.data["talk"]]
    # the person's words from the "yes" on; before it only the bot's own lines (so it never says them again)
    assert talk[-2:] == [("person", text), ("bot", t.last)] and all(by == "bot" for by, _ in talk[:-2])
    assert RecruitingEvent.objects.filter(kind="bot.consent").count() == 1


@pytest.mark.parametrize("text,lang", [("Yoʻq", "uz"), ("yoq rahmat", "uz"), ("Kerak emas", "uz"),
                                       ("rozi emasman", "uz"), ("Нет", "ru"), ("Нет, спасибо", "ru"),
                                       ("Не согласен", "ru")])
def test_a_no_in_words_stores_nothing(job, text, lang):
    t = FakeTransport()
    bot = CandidateBot(t)
    say(bot, "/start", lang=lang)
    say(bot, text, lang=lang)
    assert t.last == ("Mayli. Hech narsa saqlanmadi. Fikringiz oʻzgarsa, yozing" if lang == "uz"
                      else "Ок. Ничего не сохранил. Передумаете — пишите")
    assert nothing_kept() and not bot._pending


def test_an_unclear_word_is_asked_again_and_nothing_is_kept_until_the_yes(job):
    t = FakeTransport()
    bot = CandidateBot(t)
    say(bot, "/start")
    for text in ("Ish haqi qancha?", "Hamma narsani tushuntiring", "Yaxshi emas", "Да нет"):
        say(bot, text)
        assert t.last in ("Tushunmadim) Boshlaymizmi, ha yoki yoʻq?",
                          "Не разобрал) Начнём, да или нет?"), text
        assert nothing_kept(), text
    say(bot, sticker={"file_id": "s1"})                                    # not a word at all
    assert "ha yoki yoʻq" in t.last or "да или нет" in t.last
    assert nothing_kept()


def test_before_the_yes_only_memory_and_a_restart_shows_the_consent_again(job):
    t = FakeTransport()
    bot = CandidateBot(t)
    say(bot, "/start")
    assert set(bot._pending) == {UID} and nothing_kept()
    again = CandidateBot(t)                                                # a restart: memory is gone
    say(again, "ha")
    assert t.last.endswith("Boshlaymizmi?") and nothing_kept()        # not a yes to a consent it did not show
    say(again, "/stop")
    assert not again._pending and BotChat.objects.count() == Candidate.objects.count() == 0


# ------------------------------------------------------------------ the vacancy, in words

def test_one_vacancy_is_asked_yes_or_no(job, started):
    t = FakeTransport()
    bot = CandidateBot(t)
    say(bot, "/start")
    say(bot, "ha")
    assert t.last == "Hozir Sotuvchi-konsultant kerak. Qiziqmi?"
    say(bot, "Maosh qancha?")
    assert t.last == "Shu ishga topshirasizmi, ha yoki yoʻq?"
    say(bot, "Yoʻq")
    assert t.last == "Mayli. Fikringiz oʻzgarsa shu yerga yozing" and BotChat.objects.get().state == "MENU"
    say(bot, "Salom, yana men")                                            # their next word: the vacancy again
    assert t.last.endswith("Qiziqmi?")
    say(bot, "ha")
    chat = BotChat.objects.get()
    assert (chat.state, chat.job_id) == ("ASK_NAME", job.id)
    assert t.last == "Ismingiz nima? Familiya bilan yozing"


def test_several_vacancies_are_a_list_picked_by_number_or_name(job, started):
    kassir = Job.objects.create(title="Kassir", status=JobStatus.ACTIVE)
    ombor = Job.objects.create(title="Omborchi", status=JobStatus.ACTIVE)
    Job.objects.create(title="Yopiq", status=JobStatus.CLOSED)
    t = FakeTransport()
    bot = CandidateBot(t)
    say(bot, "/start")
    say(bot, "ha")
    assert t.last == ("Hozir kerak:\n1. Omborchi\n2. Kassir\n3. Sotuvchi-konsultant\n\n"
                      "Qaysi biri yoqadi? Raqamini yozing")
    say(bot, "7")
    assert t.last == "Qaysi birini tanladingiz? Raqamini yozing, masalan 1"
    say(bot, "ha")
    assert "Raqamini yozing" in t.last and BotChat.objects.get().state == "ASK_JOB"
    say(bot, "2")
    assert BotChat.objects.get().job_id == kassir.id and "Ismingiz nima?" in t.last

    for uid, text, picked in ((OTHER_UID, "OMBORCHI", ombor), (OTHER_UID + 1, "sotuvchi", job),
                              (OTHER_UID + 2, "Kassirga topshiraman", kassir), (OTHER_UID + 3, "№1", ombor)):
        say(bot, "/start", uid=uid)
        say(bot, "ha", uid=uid)
        say(bot, text, uid=uid)
        assert BotChat.objects.get(telegram_user_id=uid).job_id == picked.id, text


def test_no_open_vacancy_and_a_vacancy_already_applied_to(job, started):
    t = FakeTransport()
    bot = CandidateBot(t)
    apply(bot, t, job)
    for _ in range(3):
        say(bot, "Javob")
    assert t.last == "Rahmat! Tez orada siz bilan bogʻlanamiz."
    say(bot, "Rahmat")
    assert t.last.startswith("Rahmat, HR tez orada siz bilan bogʻlanadi")
    say(bot, "/start")                       # after the conversation, while HR decides: never asked again (27.11)
    assert t.last.startswith("Rahmat, HR tez orada siz bilan bogʻlanadi")
    job.status = JobStatus.CLOSED
    job.save()
    say(bot, "/start", uid=OTHER_UID)
    say(bot, "ha", uid=OTHER_UID)
    assert t.last == "Hozircha ochiq ish yoʻq, keyinroq yozib koʻring"


# ------------------------------------------------------------------ buttons: the phone one only

def test_no_buttons_but_the_phone_one(job, started):
    t = FakeTransport()
    bot = CandidateBot(t)
    apply(bot, t, job)
    for answer in ("Ikki yil", "Xotirjam gaplashaman", "Ertaga"):
        say(bot, answer)
    assert not any("inline_keyboard" in m for m in markups(t))
    phone = [m for m in markups(t) if "keyboard" in m]
    assert phone == [{"keyboard": [[{"text": "Nomerni yuborish", "request_contact": True}]],
                      "resize_keyboard": True, "one_time_keyboard": True}]
    assert {"remove_keyboard": True} in markups(t)
    assert all(set(m) <= {"keyboard", "resize_keyboard", "one_time_keyboard", "remove_keyboard"} for m in markups(t))


def test_the_old_buttons_still_work(job, started):
    t = FakeTransport()
    bot = CandidateBot(t)
    press(bot, "c:no")                                                     # a stranger's "no": nothing stored
    assert "Hech narsa saqlanmadi" in t.last and nothing_kept()
    press(bot, "m:apply")                                                  # anything else before a yes: the consent
    assert t.last.endswith("Boshlaymizmi?") and nothing_kept()
    press(bot, "c:ok:ru")
    assert BotChat.objects.get().language == "ru" and "Сейчас ищем:" in t.last
    press(bot, "m:apply")
    assert "Сейчас ищем:" in t.last
    press(bot, f"j:{job.id}")
    assert BotChat.objects.get().state == "ASK_NAME" and "Имя и фамилию" in t.last
    press(bot, "c:ok:uz")                                                  # the language button again: changed
    assert BotChat.objects.get().language == "uz"
    press(bot, "c:no")                                                     # "no" after a yes: forgotten
    assert BotChat.objects.count() == 0 and t.last == "Boʻldi, hammasini oʻchirdim"


def test_an_old_button_mid_interview_goes_back_to_the_question(job, started):
    t = FakeTransport()
    bot = CandidateBot(t)
    apply(bot, t, job)
    say(bot, "Ikki yil")
    for data in ("c:ok:uz", "m:apply", f"j:{job.id}"):
        press(bot, data)
        assert t.last == "Mijoz eʼtirozi bilan qanday ishlaysiz?", data
        assert BotChat.objects.get().state == "INTERVIEW"
    say(bot, "Muloyim gaplashaman")
    assert t.last.endswith("Va oxirgi savol: Qachondan ishga chiqa olasiz?")


# ------------------------------------------------------------------ the interview

def test_questions_come_plain_with_a_short_got_it_and_the_last_is_said(job, started):
    materials.use(lambda agent, job_title: [{"kind": "script", "title": "Skript", "text": FIVE}])
    t = FakeTransport()
    bot = CandidateBot(t)
    apply(bot, t, job)
    start = len(t.sent) - 2
    assert t.sent[start]["text"] == "Rahmat, Aziza. Endi tajribangiz haqida, yozib yoki golos bilan"
    assert t.last == "Sotuvda qancha tajribangiz bor?"
    for answer in ("Ikki yil", "Tinglayman", "Ha", "Besh kun"):
        say(bot, answer)
    asked = [m["text"] for m in t.sent[start + 2:]]
    # one word between the questions and not every time, never «Tushunarli» (the owner 21.11)
    assert asked == ["Ok. Mijoz eʼtirozi bilan qanday ishlaysiz?",
                     "Kassa bilan ishlaganmisiz?",
                     "Yaxshi. Haftada necha kun ishlay olasiz?",
                     "Va oxirgi savol: Qachondan ishga chiqa olasiz?"]
    for text in asked:
        assert not ovoz.ECHO_START.search(text.lower()), text
    say(bot, "Ertaga")
    assert t.last.startswith("Rahmat! Tez orada") and InterviewAnswer.objects.count() == 5
    assert not any(re.search(r"\d+\s*/\s*\d+", m["text"]) for m in t.sent), "no 1/5 counters"
    say(bot, "/start", uid=OTHER_UID, lang="ru")
    say(bot, "да", uid=OTHER_UID, lang="ru")
    say(bot, "да", uid=OTHER_UID, lang="ru")
    say(bot, "Бобур Алиев", uid=OTHER_UID, lang="ru")
    say(bot, "90 765 43 21", uid=OTHER_UID, lang="ru")
    assert t.sent[-2]["text"].startswith("Спасибо, Бобур. Теперь про ваш опыт")


def test_resume_by_start_repeats_where_the_person_is(job, started):
    t = FakeTransport()
    bot = CandidateBot(t)
    say(bot, "/start")
    say(bot, "ha")
    say(bot, "ha")
    say(bot, "Aziza Karimova")
    say(bot, "/start")                                                      # waiting for the phone: asked again, with the button
    assert t.last.startswith("Nomeringizni yuboring") and "keyboard" in t.sent[-1]["reply_markup"]
    say(bot, contact={"user_id": UID, "phone_number": PHONE_DIGITS})
    say(bot, "Ikki yil")
    say(bot, "Muloyim gaplashaman")
    say(bot, "/start")                                                      # mid-interview, the question just above
    assert t.last.startswith("Salom, Kompaniya HR, davom etamiz.")
    assert t.last.endswith("Savol tepada, javobingizni kutyapman.")    # not pasted again
    assert "golos" not in t.last                                           # the hint was given at the start: once
    BotChat.objects.update(data={})                                         # a later day: the dialog gone
    say(bot, "/start")
    assert t.last.endswith("\n\nVa oxirgi savol: Qachondan ishga chiqa olasiz?") and "golos" in t.last


# ------------------------------------------------------------------ reading the words (understand.py)

def test_reading_yes_no_and_the_language():
    for text in ("ha", "Ha!", "xo'p", "Хўп", "mayli", "ok", "👍🏻", "✅", "Да", "Ага", "Хорошо", "Ha, lekin maosh?",
                 "ну да давайте", "Ну да", "nu ha"):                 # a filler before the yes (e2e 18.11)
        assert understand.yes(text) and not understand.no(text), text
    for text in ("yoʻq", "Йўқ", "нет", "не надо", "Hech biri", "Не согласна", "/stop"):
        assert understand.no(text) and not understand.yes(text), text
    for text in ("Ish haqi qancha?", "Hamma narsani ayting", "Да нет", "Davom etmaymiz", "Можно вопрос?", "!", "", "ну нет"):
        assert not understand.yes(text), text
    assert [understand.language(x) for x in ("Здравствуйте", "Ҳа", "Assalomu alaykum, ishga kirmoqchiman", "xoʻp",
                                             "ok", "da", "", "123")] == ["ru", "uz", "uz", "uz", None, None, None, None]


def test_reading_which_vacancy():
    titles = ["Sotuvchi-konsultant", "Kassir", "Katta kassir", "Omborchi"]
    assert [understand.which(x, titles) for x in ("1", "4.", "#2", "№3", "5", "0")] == [0, 3, 1, 2, None, None]
    assert understand.which("sotuvchi konsultant", titles) == 0
    assert understand.which("SOTUV", titles) == 0
    assert understand.which("kassir", titles) == 1                       # the whole name wins over a part of another
    assert understand.which("katta", titles) == 2
    assert understand.which("omborchi boʻlib ishlamoqchiman", titles) == 3
    assert understand.which("ha", titles) is None and understand.which("ishlamoqchiman", titles) is None


def test_asked_for_russian_the_bot_says_ok_and_the_consent_once_without_greeting_again(job):
    """The owner's live chat, 2026-11-19: «А ты умеешь говорить на русском?» got a retelling of the consent by the
    model and then «Привет! Это HR Namuna Savdo…» + the consent again. Now: «Ок, давайте на русском» and the
    promise once, no second greeting."""
    t = FakeTransport()
    bot = CandidateBot(t, company="Namuna Savdo")
    say(bot, "/start")
    assert t.last.startswith("Salom. Bu Namuna Savdo HR.")
    n = len(t.sent)
    say(bot, "А ты умеешь говорить на русском?")
    assert len(t.sent) == n + 1
    assert t.last.startswith("Ок, давайте на русском") and t.last.endswith("Начнём?")
    assert "Привет" not in t.last and "Это HR" not in t.last and t.last.count("только HR") == 1
