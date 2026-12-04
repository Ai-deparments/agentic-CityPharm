"""The recruiter sounds sure of itself, never like a victim (the owner, 2026-11-21, after a live chat on the company
account: «почему он оправдывается, hr выглядит как жертва; найди как общаются реальные hr — коротко и не обязательно
правильно, это не реферат и не IELTS»), and Uzbek typed in Cyrillic is Uzbek, never Russian (the same chat: «салам, иш
бор деб эшитдим…» was answered in Russian).

The live chat's own lines are used: what the person wrote, and the recruiter's replies the owner did not like («Telefon
siz bilan bogʻlanish uchun kerak, boshqa maqsadda emas», «aniq bilmayman», «Tushundim, rostini aytdingiz», «Рад,
спасибо», «пожалуйста», «HR iman 🙂»), plus «nomer 90 000 00 00» that was taken as the phone. Every name is invented."""

from __future__ import annotations

import json
import re
from datetime import timedelta
from typing import Any, List

import pytest

from hrapp.apps.hr.agents import style
from hrapp.apps.hr.recruitment.models import Candidate
from hrapp.apps.hr.recruitment.yollash import bot, dialog, interview, led, outreach, recruiter, texts, understand
from hrapp.apps.hr.recruitment.yollash_models import BotChat
from hrapp.runtime.llm import ScriptedLLM

from test_yollash import FakeAccount, _company_clock, at, job, started  # noqa: F401

CYR_1 = "салам, иш бор деб эшитдим, вакансия борми хали?"
CYR_2 = "ха кизик. лекин мен хеч каерда ишламаганман, хеч нарса билмайман 😅 продажа нима ози? телефонда гаплашиш керакми"
WEAK_LIVE = (
    "Telefon siz bilan bogʻlanish uchun kerak, boshqa maqsadda emas. Ism-familiya va raqamingizni yozing",
    "Maosh 6-8 mln soʻm. Birinchi oy alohida farq qilishini aniq bilmayman",
    "Tushundim, rostini aytdingiz. Odamlar bilan gaplashish oʻzingizga yoqadimi?",
    "Ish Toshkentdagi ofisda, uydan ishlash haqida aniq bilmayman",
    "Рад, спасибо. Продажа — это общение с клиентами",
    "Напишите, пожалуйста, имя, фамилию и номер телефона",
    "Извините, напишите ещё раз",
    "Kechirasiz, raqamni qayta yozing",
    "Номер нужен только для связи, ни для чего другого",
    "Понятно, опыта пока нет, но вы честно сказали",
    "Тут точно не знаю",
)
SURE = ("buni suhbatda gaplashamiz", "ism familiya va nomer tashlang", "tajriba shart emas, oʻrgatamiz",
        "на собеседовании обсудим", "скиньте имя и номер, позовём на собеседование", "ofisda tushuntirishadi",
        "ок, давайте", "Пожалуйста! Какой у вас опыт в продажах?", "ok, odamlar bilan gaplashish yoqadimi?", "исм фамилия ва номер ташланг")
# machine stock words are never sure, they are cut (the owner 04.12: «tushundim», «понял», «xop» …; style.AI_FILLER)
STOCK = ("ок, понял", "tushundim, odamlar bilan gaplashish yoqadimi?", "xop, yozing")


def j(**fields: Any) -> str:
    return json.dumps(fields, ensure_ascii=False)


# ------------------------------------------------------------------ never a victim

@pytest.mark.parametrize("line", WEAK_LIVE)
def test_a_reply_that_justifies_apologises_praises_or_does_not_know_never_goes(line):
    assert style.not_for_people(line) == "weak"
    assert dialog.checked(line, lang="ru" if line[0] in "РНИПТ" else "uz", known="6 8") == ""


@pytest.mark.parametrize("line", SURE)
def test_a_sure_short_reply_goes(line):
    assert style.not_for_people(line) == ""


@pytest.mark.parametrize("line", STOCK)
def test_stock_words_never_go_as_they_are(line):
    assert style.not_for_people(line) == "ai" and not style.ai_phrase(style.scrub(line))


def test_no_fixed_text_sounds_like_a_victim():
    fixed = [v for k, row in texts.T.items() if k != "who.honest" for v in row.values()]
    fixed += [a for row in texts.ACKS.values() for a in row] + [n for row in dialog.NUDGES.values() for n in row]
    for text in fixed:
        assert not style.WEAK.search(text.lower()), text
    assert texts.say("for.hr", "uz") == "Buni suhbatda gaplashamiz"           # not «Buni aniq bilmayman»
    assert texts.say("for.hr", "ru") == "Это на собеседовании обсудим"


def test_the_prompts_no_longer_tell_the_model_to_say_it_does_not_know_or_to_praise():
    for system in (dialog.SYSTEM, led.SYSTEM):
        assert "«buni aniq bilmayman» / «точно не знаю»" not in system
        assert "A short human comment is welcome" not in system and "(«понятно, опыта пока нет" not in system
        assert "suhbatda gaplashamiz" in system and style.TO_PEOPLE in system
    assert "never a long justification" in led.SYSTEM
    for words in ("оправдывается", "Never justify yourself", "Never apologise", "Never praise", "Never say you do not know"):
        assert words in style.TO_PEOPLE, words


def test_an_emoji_is_taken_out_of_a_reply_not_the_reply_itself():
    assert dialog.checked("Men Namuna Savdo HR man 🙂", lang="uz", known="") == "Men Namuna Savdo HR man"
    assert style.no_emoji("ха, бор 😅👍🏻") == "ха, бор"


# ------------------------------------------------------------------ Uzbek in Cyrillic is Uzbek

@pytest.mark.parametrize("text", (CYR_1, CYR_2, "ассалому алайкум, ишга кирмокчиман", "Ушбу вакансия буйича маълумот "
                                  "берсангиз", "Салом, ҳа қизиқ"))
def test_uzbek_typed_in_cyrillic_reads_as_uzbek(text):
    assert understand.language(text) == "uz"
    assert understand.uzbek_cyrillic(text) and understand.script([text]) == "cyr"
    assert outreach.clear_language(text) == "uz" and outreach.language_of(text) == "uz"


@pytest.mark.parametrize("text", ("Салам, есть работа?", "Здравствуйте, а сколько платят и можно ли из дома?",
                                  "Меня зовут Алишер, опыта нет, но хочу работать", "Да, интересно",
                                  "Я работал в магазине два года, продавцом", "Привет, бор"))
def test_russian_stays_russian(text):
    assert understand.language(text) == "ru" and not understand.uzbek_cyrillic(text)
    assert outreach.clear_language(text) == "ru" and outreach.language_of(text) == "ru"


def test_every_russian_fixed_text_stays_russian():
    for key, row in texts.T.items():
        assert not understand.uzbek_cyrillic(row["ru"]), key


def test_the_script_comes_from_the_newest_message_that_shows_it_and_the_reply_is_told_it():
    assert understand.script(["ок", CYR_1]) == "cyr"                  # «ок» says nothing: the one before decides
    assert understand.script(["telefon nimaga kerak?", CYR_1]) == "lat"
    assert understand.script(["Да, интересно", CYR_1]) == ""         # Russian: no Uzbek script
    assert "Cyrillic" in dialog.language_name("uz", "cyr") and "Latin" in dialog.language_name("uz", "lat")
    assert dialog.language_name("ru", "cyr") == "Russian"
    assert dialog.in_language("салом, ҳа бор, сотув менежери керак. қизиқми?", "uz")
    assert dialog.in_language("ха бор, сотув менежери керак, кизикми?", "uz")
    assert not dialog.in_language("Да, есть вакансия, интересно?", "uz")


def test_a_phone_that_is_no_ones_is_not_taken():
    assert bot.fake_phone("900000000") and bot.fake_phone("+998 90 111 11 11")
    assert not bot.fake_phone("901112233") and not bot.fake_phone("907654321") and not bot.fake_phone("901234567")
    assert bot.CandidateBot._phone_of("Jasur. nomer 90 000 00 00")[0] == ""
    assert bot.CandidateBot._phone_of("Jasur, 90 111 22 33")[0] == "+998901112233"


# ------------------------------------------------------------------ the live chat, on the company account

@pytest.mark.django_db
def test_the_live_chat_in_cyrillic_is_answered_in_uzbek_cyrillic_and_a_fake_number_is_asked_again(started, job):
    acc = FakeAccount({})
    llm = ScriptedLLM([
        j(intent="question", reply="салом, ҳа бор, сотувчи-консультант керак. қизиқми?"),
        j(intent="yes", consent=True, reply="тажриба шарт эмас, ўргатамиз. исм фамилия ва номер ташланг"),
        j(intent="details", reply="nomer toʻliq emas, toʻgʻrisini tashlang"),
    ])
    rec = recruiter.make(acc, talk=interview.Model(llm, "m"), company="Namuna Savdo")
    who, t = 7702, at(11)

    def say(text: str) -> List[str]:
        nonlocal t
        before = len(acc.sent)
        t += timedelta(minutes=1)
        acc.inbox.append({"user_id": who, "username": "yangi_odam", "text": text, "date": t})
        outreach.replies_tick(acc, t - timedelta(minutes=10), rec)
        return [x for peer, x in acc.sent[before:] if peer == who]

    assert say(CYR_1) == ["салом, ҳа бор, сотувчи-консультант керак. қизиқми?"]
    assert "Uzbek in Cyrillic script" in llm.calls[0]["messages"][0]["content"]
    assert say(CYR_2) == ["тажриба шарт эмас, ўргатамиз. исм фамилия ва номер ташланг"]
    assert BotChat.objects.get(telegram_user_id=who).language == "uz"   # never Russian
    assert say("mayli. Aziz Karimov. nomer 90 000 00 00") == ["nomer toʻliq emas, toʻgʻrisini tashlang"]
    prompt = llm.calls[2]["messages"][0]["content"]
    assert "no one's" in prompt and "Uzbek in Latin script" in prompt   # now they write Latin: the reply follows
    assert Candidate.objects.get(card__telegram_user_id=who).phone == ""


# ------------------------------------------------------------------ the voice held every turn (ovoz.py)

from hrapp.apps.hr.recruitment.yollash import ovoz  # noqa: E402

ASKED = ["салом, ҳа бор, сотув менежери керак. тажриба шарт эмас, ўргатамиз. қизиқми?",
         "хоп, тушундим. исм фамилия ва номер ташланг"]


def test_every_example_is_short_sure_and_in_its_own_script():
    for name, rows in ovoz.BANK.items():
        for ru, lat, cyr in rows:
            for who, hr in (ru, lat, cyr):
                assert not style.not_for_people(hr) and not ovoz.long(hr, 100), (name, hr)
            assert understand.language(ru[1]) in ("ru", None) and understand.script([lat[1]]) == "lat", (name, lat)
            assert understand.script([cyr[1]]) in ("cyr", ""), (name, cyr)


def test_the_examples_follow_what_the_person_wrote_and_the_chat_s_script():
    shots = ovoz.examples("oylik qancha? uydan ishlasa boʻladimi", lang="uz", script="lat")
    assert "oylik qancha?" in shots and "uydan ishlasa" in shots and "суҳбат" not in shots
    assert "сиз ботмисиз" in ovoz.examples("сиз ботмисиз ози?", lang="uz", script="cyr")
    assert "вы бот" in ovoz.examples("вы бот?", lang="ru")
    assert len(ovoz.picked("salom", lang="uz")) == 5
    assert ovoz.situations("telefon nimaga kerak? hali bilmayman ishlaymanmi") == ["phone_why"]


def test_asking_for_the_number_again_too_soon_or_after_a_dodge_is_a_fault():
    again = "maosh 6–8 mln, aniq summasi suhbatda kelishiladi. ism familiya va nomer tashlang"
    assert "too soon" in ovoz.fault(again, ASKED, said="oylik qancha?")
    assert ovoz.trim(again, ASKED, "oylik qancha?") == "maosh 6–8 mln, aniq summasi suhbatda kelishiladi."
    dodge = ["салом, ҳа бор. қизиқми?", "ок, тушундим, одамлар билан гаплашиш ёқадими?"]
    assert "too soon" in ovoz.fault("nomer tashlang", dodge, said="nomer nimaga kerak?")
    assert ovoz.fault("nomer tashlang", dodge, said="ha qiziq") == ""                 # once is fine
    assert ovoz.fault("familiyangizni ham yozing", ASKED, said="Aziz", gave=True) == ""   # the rest of what they gave


def test_saying_again_what_was_said_even_in_other_words_or_the_other_script_is_a_fault():
    assert ovoz.fault("kompyuterni oʻrgatamiz, tajriba shart emas", ASKED)        # said again (and «oʻrgatamiz» unasked)
    assert ovoz.fault("тажриба шарт эмас, ҳаммасини ўргатамиз", ASKED)
    assert ovoz.fault("ish doʻkonda, uydan emas", ASKED) == ""
    assert "too long" in ovoz.fault("salom " * 40)
    assert "emoji" in ovoz.fault("ok 🙂")


def test_a_reply_that_fails_is_written_once_more_with_the_reason_and_the_better_one_goes():
    llm = ScriptedLLM([j(intent="question", reply="Telefon siz bilan bogʻlanish uchun kerak, boshqa maqsadda emas"),
                       j(intent="question", reply="suhbatga chaqirishga. ish haqida yana nima qiziq?")])
    model = interview.Model(llm, "m")
    out = dialog.answer_twice(model, "S", "U", passes=lambda raw: True, lines=ASKED, said="nomer nimaga kerak?")
    assert out["reply"].startswith("suhbatga chaqirishga") and len(llm.calls) == 2
    assert "was NOT sent" in llm.calls[1]["messages"][0]["content"] and "victim" in llm.calls[1]["messages"][0]["content"]
    good = ScriptedLLM([j(intent="other", reply="mayli, yozing")])
    assert dialog.answer_twice(interview.Model(good, "m"), "S", "U", passes=lambda raw: True, lines=ASKED,
                               said="keyin yozaman")["reply"] == "mayli, yozing" and len(good.calls) == 1


@pytest.mark.django_db
def test_after_a_dodge_neither_the_model_nor_the_code_asks_for_the_number_again(started, job):
    acc = FakeAccount({})
    llm = ScriptedLLM([
        j(intent="question", reply="salom, ha bor, sotuvchi-konsultant kerak. qiziqmi?"),
        j(intent="yes", consent=True, reply="xop, ism familiya va nomer tashlang"),
        j(intent="question", reply="suhbatga chaqirishga. ish haqida yana nima qiziq?"),
    ])
    rec = recruiter.make(acc, talk=interview.Model(llm, "m"), company="Namuna Savdo")
    who, t = 7703, at(11)

    def say(text: str) -> List[str]:
        nonlocal t
        before = len(acc.sent)
        t += timedelta(minutes=1)
        acc.inbox.append({"user_id": who, "username": "yangi_odam", "text": text, "date": t})
        outreach.replies_tick(acc, t - timedelta(minutes=10), rec)
        return [x for peer, x in acc.sent[before:] if peer == who]

    say("salom ish bormi")
    say("ha qiziq")
    said = say("nomer nimaga kerak?")
    assert said == ["suhbatga chaqirishga. ish haqida yana nima qiziq?"]       # no «Nomeringizni tashlang» after it
    assert "How a sure recruiter answers" in llm.calls[-1]["messages"][0]["content"]


# ------------------------------------------------------------------ never «Tushundim, <their words>» (the owner 21.11)

@pytest.mark.parametrize("said,reply,left", [
    ("magazinda kassada ishlaganman 1 yil", "Tushundim, magazinda kassada ishlagan ekansiz. Mijoz nimadan norozi "
     "boʻlsa nima qilasiz?", "mijoz nimadan norozi boʻlsa nima qilasiz?"),
    ("janjal boʻlgan, hammasi tinch hal boʻldi", "Tushundim, hammasi tinch hal boʻlibdi. Kompyuterda ishlay olasizmi?",
     "kompyuterda ishlay olasizmi?"),
    ("Telegram bor, Excel ozgina bilaman", "Tushundim, Telegram bor, Excel ozgina. CRMni oʻrgatamiz. Maosh 6–8 mln, "
     "qachondan chiqa olasiz?", "qachondan chiqa olasiz?"),
    ("2 года работала в Корзинке", "Корзинка, понятно. А кем вы там были?", "а кем вы там были?"),
])
def test_tushundim_their_words_back_and_unasked_salary_or_training_are_faults_and_cut(said, reply, left):
    lines = ["Sotuvda qancha tajribangiz bor?"]
    assert ovoz.fault(reply, lines, said=said, interview=True)
    assert ovoz.trim(reply, lines, said, interview=True) == left


def test_what_a_sure_recruiter_writes_is_no_fault():
    lines = ["salom, ha bor. sotuv menejeri kerak, maosh 6–8 mln. qiziqmi?"]
    for said, reply in [("magazinda kassada ishlaganman", "norozi mijoz bilan qanday gaplashasiz?"),
                        ("oylik qancha?", "6–8 mln, aniq summasi suhbatda kelishiladi"),
                        ("uydan ishlasa boʻladimi?", "ish doʻkonda, uydan emas"),
                        ("ish vaqti qanday?", "ish vaqti 9:00 dan 18:00 gacha"),
                        ("kompyuterni umuman tushunmayman", "oʻrgatamiz. qachondan chiqa olasiz?"),
                        ("telegram bor", "ok. qachondan chiqa olasiz?")]:
        assert ovoz.fault(reply, lines, said=said, interview=True) == "", (said, reply)


def test_the_interview_s_own_got_it_never_tushunarli_and_not_every_time():
    for row in texts.ACKS.values():
        assert "" in row and not any(ovoz.ECHO_START.search(a.lower()) for a in row if a)


# ------------------------------------------------------------------ the fixed texts in the owner's voice too (21.11)

LEGAL = {"consent.who", "consent.body", "promise"}         # what is kept and for how long: said once, in full
SAMPLE = dict(company="Namuna Savdo", team="Namuna Savdo", job="Sotuv menejeri", role="Sotuvchi-konsultant",
              link="https://t.me/namuna_hr_bot?start=abc123", days=90, name="Aziz", q="Qachondan chiqa olasiz?",
              list="1. Sotuv menejeri\n2. Kassir", s=120, who="Bu Namuna Savdo HR.", body="", hi="", text="Savol?",
              day="28-noyabr, shanba", time="11:00", office="Chilonzor filiali", orig="indinga soat 11:00", area="Chirchiq",
              via="Google Meet", via_uz=", Google Meet orqali", via_ru=", в Google Meet")
SHOUTS = re.compile(r"(?i)(tabrik|поздравля|zo[ʻ'’]r\b|отлично|пожалуйста|iltimos|havola\s+bir\s+martalik|"
                    r"hammasi\s+bor|одноразов)")


@pytest.mark.parametrize("key", sorted(texts.T))
def test_every_fixed_text_is_short_plain_and_sure(key):
    for lang in texts.LANGS:
        raw = texts.T[key].get(lang) or ""
        line = raw.format(**SAMPLE)
        # «Rahmat! Tez orada siz bilan bogʻlanamiz.» is the owner's own closing (2026-11-27), word for word
        assert ("!" not in raw or key == "done") and not style.EMOJI.search(raw), (key, lang, raw)
        assert not SHOUTS.search(raw) and "({job})" not in raw and "({role})" not in raw, (key, lang, raw)
        assert not style.not_for_people(line, honest=key == "who.honest"), (key, lang, raw)
        assert not ovoz.ECHO_START.search(raw.lower()), (key, lang, raw)
        assert key in LEGAL or len(line) <= 140, (key, lang, len(line), line)


def test_the_hire_reads_like_the_owner_wrote_it():
    hired = texts.say("hired.bot", "uz", job="Sotuv menejeri", link="https://t.me/x?start=1")
    assert hired.startswith("Sizni ishga oldik. Shu linkdan botga kiring") and "Sotuv menejeri" not in hired
    assert texts.say("hired.nolink", "ru", job="Кассир") == "Вас берём на работу. Скоро напишем"


def test_a_name_alone_never_switches_the_language_and_the_end_is_said_once():
    assert understand.language("Дилноза Каримова") is None and outreach.clear_language("Дилноза Каримова") is None
    assert understand.script(["Дилноза Каримова", "салом иш борми"]) == "cyr"
    assert outreach.clear_language("Работал продавцом два года") == "ru"
    from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot   # the model's own goodbye is left out (27.11)
    lead = CandidateBot._no_goodbye(CandidateBot, "Ҳаммаси, раҳмат, кейин боғланамиз")
    assert dialog.join(lead, texts.say("done", "uz")) == "Rahmat! Tez orada siz bilan bogʻlanamiz."
    assert CandidateBot._no_goodbye(CandidateBot, "Zoʻr. Rahmat, keyin bogʻlanamiz") == "Zoʻr."
    assert "mixes" in ovoz.fault("мижозларга компьютер танлашda ёрдам берасиз")


def test_a_word_in_both_alphabets_is_written_in_one():
    assert ovoz.one_alphabet("компьютер ва butловчи қисмлар") == "компьютер ва бутловчи қисмлар"
    assert ovoz.one_alphabet("Namuna Savdo дўкони") == "Namuna Savdo дўкони"


@pytest.mark.django_db
def test_the_surname_said_later_reaches_the_card_and_a_number_of_zeros_never_does(started, job):
    acc = FakeAccount({})
    llm = ScriptedLLM([j(intent="question", reply="salom, ha bor, sotuvchi-konsultant kerak. qiziqmi?"),
                       j(intent="yes", consent=True, reply="xop, ism familiya va nomer tashlang"),
                       j(intent="question", reply="toʻgʻri nomeringizni tashlang"),
                       j(intent="details", reply="oldin sotuvda ishlaganmisiz?")]
                      + [j(intent="answer", reply="xop")] * 6)
    rec = recruiter.make(acc, talk=interview.Model(llm, "m"), company="Namuna Savdo")
    who, t = 7704, at(11)

    def say(text: str) -> List[str]:
        nonlocal t
        before = len(acc.sent)
        t += timedelta(minutes=1)
        acc.inbox.append({"user_id": who, "username": "yangi_odam2", "text": text, "date": t})
        outreach.replies_tick(acc, t - timedelta(minutes=10), rec)
        return [x for peer, x in acc.sent[before:] if peer == who]

    say("salom ish bormi")
    say("ha qiziq")
    say("mayli. ismim Jasur. nomer 90 000 00 00")
    assert not Candidate.objects.filter(phone__contains="900000000").exists()     # zeros: not taken
    chat = BotChat.objects.get(telegram_user_id=who)
    assert "phone" not in (chat.data or {}) and chat.data.get("name") == "Jasur"
    assert bot.fake_phone("+998 90 000 00 01") and not bot.fake_phone("+998 93 512 44 87")
    say("familiya Testov, nomer +998 93 512 44 87")
    cand = Candidate.objects.get(phone="+998935124487")
    assert (cand.first_name, cand.last_name) == ("Jasur", "Testov")


@pytest.mark.django_db
def test_a_surname_after_the_card_is_made_fills_its_empty_last_name(started, job):
    acc = FakeAccount({})
    llm = ScriptedLLM([j(intent="question", reply="salom, ha bor. qiziqmi?"),
                       j(intent="yes", consent=True, reply="xop, ism familiya va nomer tashlang")]
                      + [j(intent="answer", reply="xop")] * 6)
    rec = recruiter.make(acc, talk=interview.Model(llm, "m"), company="Namuna Savdo")
    who, t = 7705, at(11)
    for text in ("salom ish bormi", "ha qiziq", "ismim Jasur, +998 90 555 12 34", "familiya Testov. kassada ishlaganman"):
        t += timedelta(minutes=1)
        acc.inbox.append({"user_id": who, "username": "yangi_odam3", "text": text, "date": t})
        outreach.replies_tick(acc, t - timedelta(minutes=10), rec)
    assert Candidate.objects.get(phone="+998905551234").last_name == "Testov"


# ------------------------------------------------------------------ the live run of 21.11 evening

FACTS = "Vacancies:\n1. Sotuv menejeri — Toshkent, doʻkonda. Maosh: 6-8 mln som. Tajriba shart emas."


def test_a_salary_question_gets_the_vacancy_s_range():
    dodge = "Namuna Savdo, katta kompyuter doʻkoni. aniq oylik suhbatda kelishiladi. qiziqmi?"
    assert ovoz.salary_range(FACTS) == "6-8 mln som"
    assert "6-8 mln som" in ovoz.fault(dodge, [], said="qanaqa ish ozi? oyligi qancha", facts=FACTS)
    assert ovoz.fault("6-8 mln, aniq summasi suhbatda", [], said="oyligi qancha", facts=FACTS) == ""
    sent = dialog.polish("aniq oylik suhbatda kelishiladi", [], said="oyligi qancha", facts=FACTS)
    assert sent.startswith("oylik 6-8 mln som. ") and "suhbatda" in sent
    assert dialog.polish("точную сумму обсудим на собеседовании", [], said="сколько платят?", facts=FACTS,
                         lang="ru").startswith("зарплата 6-8 mln som")
    assert ovoz.dodges_salary("ok", "uydan boʻladimi", FACTS) == ""          # not asked: nothing added


def test_the_same_tail_question_twice_running_is_a_fault_and_cut():
    lines = ["salom, ha bor. tajriba shart emas, oʻrgatamiz. qiziqmi?", "doʻkonda sotuv menejeri, 6-8 mln. qiziqmi?"]
    reply = "ha, shu yerdaman. doʻkonda kompyuter va ehtiyot qismlar sotasiz, qiziqmi?"
    assert "qiziqmi" in ovoz.fault(reply, lines, said="alo?")
    assert ovoz.trim(reply, lines, "alo?") == "ha, shu yerdaman. doʻkonda kompyuter va ehtiyot qismlar sotasiz"
    assert "same question" in ovoz.fault("магазин техники. интересно?", ["есть работа, интересно?"], said="а что за работа")
    assert ovoz.fault("qachondan chiqa olasiz?", lines, said="ha") == ""


@pytest.mark.django_db
def test_the_salary_asked_twice_is_answered_with_the_range_both_times(started, job):
    job.description = "<p>Toshkent, doʻkonda. Maosh: 6-8 mln som. Tajriba shart emas.</p>"
    job.save(update_fields=["description"])
    acc = FakeAccount({})
    dodge = j(intent="question", reply="Namuna Savdo, katta kompyuter doʻkoni: savdo, yigʻish, taʼmirlash. aniq oylik "
                                       "suhbatda kelishiladi. qiziqmi?")
    llm = ScriptedLLM([j(intent="question", reply="salom, ha bor. qiziqmi?"), dodge, dodge, dodge, dodge])
    rec = recruiter.make(acc, talk=interview.Model(llm, "m"), company="Namuna Savdo")
    who, t = 7706, at(11)
    said = []
    for text in ("salom, ish bormi?", "qanaqa ish ozi? oyligi qancha", "qanaqa ish ozi? oyligi qancha"):
        before = len(acc.sent)
        t += timedelta(minutes=1)
        acc.inbox.append({"user_id": who, "username": "yangi_odam4", "text": text, "date": t})
        outreach.replies_tick(acc, t - timedelta(minutes=10), rec)
        said.append(" ".join(x for peer, x in acc.sent[before:] if peer == who))
    assert "6-8 mln" in said[1] and "6-8 mln" in said[2], said
    # the code puts the range itself: no second model call for it (the owner 21.11: replies took 1–2 minutes)
    assert not any("was NOT sent" in str(c) for c in llm.calls)
    assert not any(w in " ".join(said[1:]) for w in ("nomer", "raqam", "familiya")), said   # salary first, not the ask
    assert not said[2].rstrip().endswith("qiziqmi?"), said


def test_asked_again_the_range_is_said_again_even_when_the_repeat_is_cut():
    lines = ["salom, ha bor. qiziqmi?", "doʻkonda ishlaysiz. oylik 6-8 mln som, aniq summasi suhbatda.",
             "ha, shu yerdaman. ariza qoldiramizmi?"]
    sent = dialog.polish("oylik 6-8 mln som, aniq summasi suhbatda. qiziqmi?", lines, said="oyligi qancha",
                         facts=FACTS)
    assert sent.startswith("oylik 6-8 mln som") and not sent.endswith("qiziqmi?"), sent


def test_salary_first_then_no_ask_for_the_contact():
    reply = "xop, aniq summani suhbatda aytishadi. ism familiya va nomer tashlang"
    said = "avval oklad qancha ayting, keyin gaplashamiz"
    assert ovoz.nags(reply, [], said)
    sent = dialog.polish(reply, [], said=said, facts=FACTS)
    assert sent.startswith("oylik 6-8 mln som") and "nomer" not in sent and "familiya" not in sent, sent


def test_a_question_about_the_number_is_answered_first():
    said = "Sardor Aliyev. nomer shart mi? telegramda yozishaveramiz"
    assert "about the number" in ovoz.fault("ok, Sardor. doʻkonda savdo boʻyicha qarayapsizmi?", [], said=said)
    assert not ovoz.dodges_phone("telegramda ham boʻladi, nomer suhbatga chaqirish uchun kerak", said)
    assert ovoz.dodges_phone("ок, Сардор. в продажах искали?", "номер обязательно? можно в телеграм писать")


def test_what_the_code_mends_costs_no_second_call():
    llm = ScriptedLLM([j(reply="tushundim. ertaga 10:00 da kela olasizmi?"), j(reply="second")])
    out = dialog.answer_twice(interview.Model(llm, "m"), "s", "u", passes=lambda r: True, lines=[], said="ha")
    assert out["reply"].startswith("ertaga 10:00") and len(llm.calls) == 1        # «tushundim» cut by code, no call
    llm = ScriptedLLM([j(reply="ok, Sardor. savdoda ishlaganmisiz?"), j(reply="telegramda ham boʻladi")])
    out = dialog.answer_twice(interview.Model(llm, "m"), "s", "u", passes=lambda r: True, lines=[],
                              said="nomer shart mi? telegramda yozishaveramiz")
    assert out["reply"] == "telegramda ham boʻladi" and len(llm.calls) == 2       # a dodge the code cannot mend: asked again


AGE_LINE = ("<p>Lavozim: Sotuv menejeri</p><p>Talablar: 18–30 yosh, erkak/ayol</p><p>Maosh: 6-8 mln som</p>"
            "<p>Ish vaqti 9:00–18:00</p>")


def test_an_age_line_never_takes_the_salary_out_of_the_vacancy():
    class Job:
        title, department, office, employment_type, closing_date = "TEST — Sotuv menejeri", "", "", "", None
        description = AGE_LINE
    line = dialog._job_line(1, Job)
    assert "salary: 6-8 mln som" in line and "Ish vaqti" in line and "yosh" not in line, line


def test_several_vacancies_give_the_range_over_all():
    assert ovoz.salary_range("1. a; salary: 6-8 mln som\n2. b; salary: 5-7 mln som") == "5-8 mln som"


@pytest.mark.django_db
def test_wrote_first_no_vacancy_chosen_the_salary_comes_from_the_open_vacancy(started, job):
    """The live run 21.11 17:55: wrote first to the account, no yes, no vacancy picked, the vacancy's text has an age
    line → «Aniq oylik suhbatda kelishiladi.» with 6-8 mln open."""
    job.title, job.description = "TEST — Sotuv menejeri", AGE_LINE
    job.save(update_fields=["title", "description"])
    acc = FakeAccount({})
    dodge = j(intent="question", reply="Namuna Savdo katta kompyuter doʻkoni, kompyuter yigʻish, ehtiyot qismlar va "
                                       "savdo bilan shugʻullanamiz. Aniq oylik suhbatda kelishiladi.")
    llm = ScriptedLLM([j(intent="question", reply="salom, ha bor. tajriba shart emas. qiziqmi?"), dodge, dodge])
    rec = recruiter.make(acc, talk=interview.Model(llm, "m"), company="Namuna Savdo")
    t = at(11)
    for text in ("salom, ish bormi? man oldin hech qayerda ishlamaganman", "qanaqa ish ozi? oyligi qancha"):
        t += timedelta(minutes=1)
        acc.inbox.append({"user_id": 7802, "username": "yangi6", "text": text, "date": t})
        outreach.replies_tick(acc, t - timedelta(minutes=10), rec)
    assert "salary: 6-8 mln som" in str(llm.calls[1])                 # the model is told the range
    assert "6-8 mln som" in acc.sent[-1][1], acc.sent


LIVE_DESC = ("TEST vakansiya (Claude sinovi, 21.11). Maosh: 6-8 mln soʻm. Ish vaqti: 9:00-18:00, dushanba-shanba. "
             "Talablar: odamlar bilan muloqot, kompyuterda ishlay olish. Tajriba shart emas, oʻrgatamiz.")


@pytest.mark.django_db
def test_after_stop_with_a_hired_card_the_salary_still_comes_from_the_vacancy(started, job):
    """The live run 21.11 17:55 exactly: the owner's own Telegram, hired to job 4 in an earlier test (/stop keeps a
    hired card), so «the vacancies not applied to» were none and the model had no vacancy, no salary: «Aniq oylik
    suhbatda kelishiladi.»"""
    from hrapp.apps.hr.models import Candidate, CandidateCard, Origin
    from hrapp.apps.hr.recruitment.yollash import records
    job.title, job.description = "TEST — Sotuv menejeri", LIVE_DESC
    job.save(update_fields=["title", "description"])
    uid = 7805
    cand = Candidate.objects.create(job=job, stage=records.applied_stage(), first_name="Jasur", last_name="Testov",
                                    phone="90 111-22-33", applied_at=records.now().date())
    CandidateCard.objects.create(candidate=cand, origin=Origin.TELEGRAM, language="uz", telegram_user_id=uid)
    acc = FakeAccount({})
    dodge = j(intent="question", reply="Namuna Savdo katta kompyuter doʻkoni, kompyuter yigʻish, ehtiyot qismlar va "
                                       "savdo bilan shugʻullanamiz. Aniq oylik suhbatda kelishiladi.")
    llm = ScriptedLLM([j(intent="question", reply="salom, ha bor. tajriba shart emas, oʻrgatamiz. qiziqmi?"), dodge])
    rec = recruiter.make(acc, talk=interview.Model(llm, "m"), company="Namuna Savdo")
    t = at(11)
    for text in ("salom, ish bormi? man oldin hech qayerda ishlamaganman", "qanaqa ish ozi? oyligi qancha"):
        t += timedelta(minutes=1)
        acc.inbox.append({"user_id": uid, "username": "egasi", "text": text, "date": t})
        outreach.replies_tick(acc, t - timedelta(minutes=10), rec)
    assert "salary: 6-8 mln soʻm" in str(llm.calls[1])                   # the model knows the vacancy
    assert acc.sent[-1][1].startswith("oylik 6-8 mln soʻm"), acc.sent     # the dodge gets the range put in


# ------------------------------------------------------------------ a plain chat, as with a person (owner 21.11 18:25)

def _account_chat(llm, texts, uid=7810):
    acc = FakeAccount({})
    rec = recruiter.make(acc, talk=interview.Model(llm, "m"), company="Namuna Savdo")
    t = at(11)
    out = []
    for text in texts:
        before = len(acc.sent)
        t += timedelta(minutes=1)
        acc.inbox.append({"user_id": uid, "username": "egasi2", "text": text, "date": t})
        outreach.replies_tick(acc, t - timedelta(minutes=10), rec)
        out.append([x for peer, x in acc.sent[before:] if peer == uid])
    return acc, out


@pytest.mark.django_db
def test_no_command_gets_a_fixed_text_start_is_a_hello_stop_is_silent(started, job):
    llm = ScriptedLLM([j(intent="question", reply="salom, ha bor. doʻkonga sotuv menejeri kerak"),
                       j(intent="question", reply="salom")])
    acc, out = _account_chat(llm, ["/start", "/stop"])
    assert out[0] == ["salom, ha bor. doʻkonga sotuv menejeri kerak"], out
    assert out[1] == [], out                                            # «Xop, hammasini oʻchirdim» never
    assert not any("/start" in x or "/stop" in x for _, x in acc.sent)


@pytest.mark.django_db
def test_start_with_a_hired_card_on_the_only_job_talks_about_that_job(started, job):
    """21.11 18:24: /start → three fixed messages, the last «Hozircha ochiq ish yoʻq» with job 4 open."""
    from hrapp.apps.hr.models import Candidate, CandidateCard, Origin
    from hrapp.apps.hr.recruitment.yollash import records
    job.title, job.description = "TEST — Sotuv menejeri", LIVE_DESC
    job.save(update_fields=["title", "description"])
    cand = Candidate.objects.create(job=job, stage=records.applied_stage(), first_name="Jasur", last_name="Testov",
                                    phone="90 111-22-33", applied_at=records.now().date())
    CandidateCard.objects.create(candidate=cand, origin=Origin.TELEGRAM, language="uz", telegram_user_id=7811)
    llm = ScriptedLLM([j(intent="question", reply="salom, ha bor. doʻkonga sotuv menejeri kerak")])
    acc, out = _account_chat(llm, ["/start"], uid=7811)
    assert out[0] == ["salom, ha bor. doʻkonga sotuv menejeri kerak"], out
    assert "TEST — Sotuv menejeri" in str(llm.calls[0])


@pytest.mark.django_db
def test_the_model_s_reply_gets_no_form_line_from_the_code(started, job):
    llm = ScriptedLLM([j(intent="question", reply="salom, ha bor. doʻkonga sotuv menejeri kerak"),
                       j(intent="yes", consent=True, reply="zoʻr, suhbatga kelasizmi ertaga?")])
    acc, out = _account_chat(llm, ["salom, ish bormi?", "ha qiziq"])
    # no «Nomer tashlang, suhbatga chaqiramiz» under it (21.11) — but the step's own short question is always there
    # (the audit 26.11: «faqat HR koʻradi» alone, no ask for the name), and the model's question off the step goes
    assert out[1] == ["Ism familiya va nomer tashlang"], out


def test_after_a_restart_what_came_before_the_account_s_last_message_is_not_read_again():
    """21.11 18:18 / 18:22: after a reset and a restart the same greeting went again with no new message."""
    from types import SimpleNamespace as NS
    from hrapp.apps.hr.recruitment.yollash.tg_account import TelethonAccount
    now = at(11)
    person = NS(id=7812, username="egasi3", first_name="S", bot=False, contact=False, scam=False, fake=False,
                support=False, verified=False)
    msgs = [NS(id=3, out=True, date=now, message="salom, ha bor"),                       # newest first
            NS(id=2, out=False, date=now - timedelta(seconds=30), message="salom, ish bormi?")]

    class Client:
        def iter_dialogs(self, limit=100):
            return [NS(is_user=True, date=now, entity=person)]

        def iter_messages(self, entity, limit=10):
            return list(msgs)

    acc = TelethonAccount.__new__(TelethonAccount)
    acc.client = Client()
    assert acc.replies(now - timedelta(hours=1)) == []
    msgs.insert(0, NS(id=4, out=False, date=now + timedelta(seconds=5), message="qanaqa ish?"))
    assert [r["text"] for r in acc.replies(now - timedelta(hours=1))] == ["qanaqa ish?"]


def test_no_fixed_text_names_a_command():
    from hrapp.apps.hr.recruitment.yollash import texts
    for key, by_lang in texts.T.items():
        for lang, value in by_lang.items():
            assert "/start" not in value and "/stop" not in value, (key, lang)


def test_refusing_to_say_a_number_is_weak():
    assert ovoz.fault("oylik 6–8 mln soʻm, bu yerda raqam bermayman", [], said="oylik aniq ayting")


def test_the_candidate_bot_clears_its_menu_at_start():
    import inspect
    from hrapp.apps.hr.recruitment.yollash import runner
    assert 'call("setMyCommands", commands=[])' in inspect.getsource(runner.bot_loop)
