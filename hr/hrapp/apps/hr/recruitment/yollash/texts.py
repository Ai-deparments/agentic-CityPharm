"""Every text the candidate bot and the outreach send to people, in Uzbek (Latin, ʻ U+02BB in oʻ/gʻ) and Russian.

The bot sends plain text (no parse mode), so nothing a person typed can turn into markup. It writes in the owner's own voice
(agents/style.py TO_PEOPLE, the owner's words 2026-11-19: «рекрутер всегда пишет как я»): one language at a time, short,
on «siz» / «вы», no buttons but the phone one (the owner's words,
2026-11-18: "he should answer like a person, not like a bot, and don't make many buttons"). It never says it is a
person and never makes up an employee's name; the consent still says that a model reads the answers first.

These are also what the bot falls back on: the talking model's reply (`dialog.py`) goes first only when the code's
checks pass it; when the model fails, is out of budget or wrote something it may not send, these texts go alone.
"""

from __future__ import annotations

from typing import Dict, Tuple

LANGS = ("uz", "ru")

T: Dict[str, Dict[str, str]] = {
    "team": {"uz": "{company}", "ru": "{company}"},
    "team.plain": {"uz": "Kompaniya", "ru": "компании"},
    # the consent, said ONCE as the owner would (2026-11-19): the greeting and who writes only in the first message of
    # the conversation ("consent"), with a reply before it only who writes ("consent.who"), shown again (another
    # language, "repeat") only the promise itself ("consent.body") — never a second «Привет! Это HR…»
    "consent": {"uz": "Salom. {who}",
        "ru": "Привет. {who}"},
    "consent.who": {"uz": "Bu {team} HR. {body}", "ru": "Это HR {team}. {body}"},
    "consent.body": {"uz": "Ism va nomeringizni faqat HR koʻradi, ishga olish uchun. Boshlaymizmi?",
        "ru": "Имя и номер видит только HR, для найма. Начнём?"},
    "consent.again": {"uz": "Tushunmadim) Boshlaymizmi, ha yoki yoʻq?",
                      "ru": "Не разобрал) Начнём, да или нет?"},
    "consent.ask": {"uz": "Boshlaymizmi?", "ru": "Начнём?"},
    "lang.ok": {"uz": "Ok, oʻzbekchada gaplashamiz.", "ru": "Ок, давайте на русском."},
    "repeat": {"uz": "Yana bir marta:", "ru": "Ещё раз:"},
    # a fact nobody gave: moved to the interview with confidence — never «I will find out and write» (the owner,
    # 2026-11-19: «он не должен говорить у меня нету инфы и уточню»), never «I do not know» either (2026-11-21: «hr
    # выглядит как жертва»)
    "for.hr": {"uz": "Buni suhbatda gaplashamiz", "ru": "Это на собеседовании обсудим"},
    # the model-led conversation (led.py): the promise said once, in passing, the moment they say yes or give their
    # details — never a form to agree to, never «Boshlaymizmi?» again (the owner, 2026-11-19: «10 раз переспрашивает»)
    "promise": {"uz": "Ism va nomerni faqat HR koʻradi",
        "ru": "Имя и номер видит только HR"},
    "got.phone": {"uz": "Ha, nomeringiz bor",
        "ru": "Да, номер есть"},
    "hello": {"uz": "Salom, bu {team} HR", "ru": "Здравствуйте, это HR {team}"},
    "ask.both": {"uz": "Ism familiya va nomer tashlang",
        "ru": "Скиньте имя, фамилию и номер"},
    "ask.name.led": {"uz": "Ism familiyangizni yozing",
        "ru": "Имя и фамилию напишите"},
    "ask.phone.led": {"uz": "Nomeringizni tashlang",
        "ru": "Скиньте номер"},
    "later": {"uz": "Mayli, boʻshasangiz yozing",
        "ru": "Ок, пишите как будет время"},
    "stop.hint": {"uz": "Oʻchirib tashlash kerak boʻlsa, yozing",
        "ru": "Если надо всё удалить, напишите"},
    "declined": {
        "uz": "Mayli. Hech narsa saqlanmadi. Fikringiz oʻzgarsa, yozing",
        "ru": "Ок. Ничего не сохранил. Передумаете — пишите",
    },
    "stopped": {"uz": "Boʻldi, hammasini oʻchirdim",
        "ru": "Ок, всё удалил"},
    "jobs.one": {"uz": "Hozir {job} kerak. Qiziqmi?",
        "ru": "Сейчас ищем: {job}. Интересно?"},
    "jobs.many": {"uz": "Hozir kerak:\n{list}\n\nQaysi biri yoqadi? Raqamini yozing",
        "ru": "Сейчас ищем:\n{list}\n\nЧто ближе? Номер напишите"},
    "jobs.one.again": {"uz": "Shu ishga topshirasizmi, ha yoki yoʻq?",
        "ru": "Откликаетесь, да или нет?"},
    "jobs.many.again": {"uz": "Qaysi birini tanladingiz? Raqamini yozing, masalan 1",
        "ru": "Какую выбрали? Номер из списка, например 1"},
    "jobs.many.ask": {"uz": "Qaysi biriga topshirasiz? Raqami yoki nomini yozing",
        "ru": "На какую откликаетесь? Номер или название"},
    "jobs.later": {"uz": "Mayli. Fikringiz oʻzgarsa shu yerga yozing",
        "ru": "Ок. Передумаете — пишите сюда"},
    "jobs.none": {"uz": "Hozircha ochiq ish yoʻq, keyinroq yozib koʻring",
                  "ru": "Сейчас вакансий нет, напишите чуть позже"},
    "jobs.closed": {"uz": "Bu ish yaqinda yopildi",
        "ru": "Эта вакансия уже закрыта"},
    "ask.name": {"uz": "Ismingiz nima? Familiya bilan yozing",
        "ru": "Как вас зовут? Имя и фамилию"},
    "bad.name": {"uz": "Ism va familiyani harflar bilan yozing",
                 "ru": "Имя и фамилию буквами напишите"},
    "ask.phone": {"uz": "Nomeringizni tashlang, pastdagi tugma yoki yozib",
        "ru": "Скиньте номер, кнопкой внизу или текстом"},
    "ask.phone.again": {"uz": "Nomeringizni yuboring, pastdagi tugma yoki yozib",
        "ru": "Номер скиньте, кнопкой внизу или текстом"},
    "ask.phone.plain": {"uz": "Nomeringizni yozing",
        "ru": "Номер напишите"},
    "ask.phone.again.plain": {"uz": "Nomeringizni yozing, masalan +998 90 123 45 67",
        "ru": "Номер напишите, например +998 90 123 45 67"},
    "phone.button": {"uz": "Nomerni yuborish",
        "ru": "Отправить номер"},
    "bad.phone": {"uz": "Nomer notoʻgʻri shekilli. Masalan: +998 90 123 45 67",
        "ru": "Номер не разобрал. Например: +998 90 123 45 67"},
    "own.phone": {"uz": "Bu boshqa odamning raqamiga oʻxshaydi, oʻzingiznikini tashlang",
                  "ru": "Это вроде чужой контакт, скиньте свой номер"},
    "interview.start": {"uz": "Rahmat, {name}. Endi tajribangiz haqida, yozib yoki golos bilan",
        "ru": "Спасибо, {name}. Теперь про ваш опыт, текстом или голосовым"},
    "resume": {
        "uz": "Salom, {team} HR, davom etamiz.",
        "ru": "Привет, это HR {team}, продолжаем.",
    },
    "hint": {"uz": "Yozib yoki golos bilan javob bersangiz boʻladi.",
             "ru": "Можно текстом или голосовым."},
    "resume.above": {"uz": "Savol tepada, javobingizni kutyapman.",
                     "ru": "Вопрос чуть выше, жду ответ."},
    "resume.first": {"uz": "Birinchi savol:", "ru": "Первый вопрос:"},
    "resume.next": {"uz": "Toʻxtagan joydan:", "ru": "С того же места:"},
    "question.last": {"uz": "Va oxirgi savol: {text}", "ru": "И последний вопрос: {text}"},
    "done": {                       # the owner's words, 2026-11-27: said once, at the end of the conversation
        "uz": "Rahmat! Tez orada siz bilan bogʻlanamiz.",
        "ru": "Спасибо! Скоро с вами свяжемся.",
    },
    "already": {
        "uz": "Bunga arizangiz bor, koʻryapmiz",
        "ru": "На эту вы уже откликнулись, смотрим",
    },
    "already.all": {
        "uz": "Ochiq ishlarning hammasiga arizangiz bor. Keyin oʻzimiz yozamiz",
        "ru": "Вы уже откликнулись на всё открытое. Потом сами напишем",
    },
    "waiting": {"uz": "Rahmat, HR tez orada siz bilan bogʻlanadi",
                "ru": "Спасибо, HR скоро с вами свяжется"},
    "waiting.invited": {"uz": "Suhbat {day}, soat {time}da, {office}. Kutamiz",
                        "ru": "Собеседование {day} в {time}, {office}. Ждём вас"},
    # where they live, office or online (joy.py, the owner 01.12): one line before the closing words
    "place.ask": {"uz": "Yana bitta narsa: qaysi tuman yoki shaharda yashaysiz? Suhbatga ofisga kelasizmi yoki onlayn qulaymi?",
                  "ru": "И ещё: в каком районе или городе вы живёте? На собеседование удобнее прийти в офис или онлайн?"},
    "place.online": {"uz": "{area} uzoqroq ekan. Suhbatni onlayn{via_uz} qilsak qulaymi?",
                     "ru": "{area} далековато. Удобно провести собеседование онлайн{via_ru}?"},
    "waiting.online": {"uz": "Onlayn suhbat {day}, soat {time}da, {via}: {link}",
                       "ru": "Онлайн-собеседование {day} в {time}, {via}: {link}"},
    "dm.hint": {"uz": "Savol boʻlsa, HRga shaxsan yozing: {link}", "ru": "Если что, пишите HR лично: {link}"},
    # another day for the interview (kochirish.py, the owner 01.12: «ой, а никак не получится послезавтра?» — a person's
    # question first, then the day they can; never «передам HR», «вам сообщат» or «vaqtni suhbatda kelishamiz»)
    "move.sure": {"uz": "Voy, {orig} umuman boʻlmaydimi?", "ru": "Ой, а {orig} совсем никак?"},
    "move.sure.day": {"uz": "Voy, {orig} umuman boʻlmaydimi? Boʻlmasa qaysi kun sizga qulay?",
                      "ru": "Ой, а {orig} совсем никак? Тогда какой день вам удобен?"},
    "move.day": {"uz": "Qaysi kun sizga qulay?", "ru": "А какой день вам удобен?"},
    "move.day.again": {"uz": "Qaysi kuni kela olasiz? Masalan ertaga yoki payshanba",
                       "ru": "В какой день сможете? Например, завтра или в четверг"},
    "move.keep": {"uz": "Yaxshi, unda {orig}da kutamiz", "ru": "Хорошо, тогда ждём вас {orig}"},
    "move.asked": {"uz": "Mayli, {day} boʻyicha qarab koʻraman, vaqtini shu yerga yozaman",
                   "ru": "Хорошо, посмотрю на {day}, время напишу сюда"},
    "move.asked.at": {"uz": "Mayli, {day} soat {time} boʻyicha qarab koʻraman, shu yerga yozaman",
                      "ru": "Хорошо, посмотрю на {day} в {time}, напишу сюда"},
    "move.wait.1": {"uz": "Esimda, {day}. Vaqtini qoʻyishim bilan yozaman", "ru": "Помню, {day}. Как поставлю время, напишу"},
    "move.wait.2": {"uz": "Ha, {day} boʻyicha qarayapmiz", "ru": "Да, смотрим на {day}"},
    "move.wait.3": {"uz": "Hali qoʻyilmadi, hozir", "ru": "Ещё не поставили, сейчас"},
    "move.waiting": {"uz": "{day} boʻyicha vaqtni qoʻyyapmiz, shu yerga yozaman",
                     "ru": "Подбираем время на {day}, напишу сюда"},
    "voice.off": {"uz": "Golosni hozir ocholmayapman, yozib yuboring",
                  "ru": "Голосовое сейчас не открывается, напишите текстом"},
    "voice.long": {"uz": "Golos uzun boʻlib ketdi ({s} soniyagacha). Qisqaroq yuboring yoki yozing",
                   "ru": "Голосовое длинное (до {s} секунд). Короче или текстом"},
    "text.only": {"uz": "Yozib yoki golos bilan javob bering",
                  "ru": "Ответьте текстом или голосовым"},
    "slow": {"uz": "Biroz sekinroq, bir daqiqadan keyin davom etamiz",
             "ru": "Чуть помедленнее, через минуту продолжим"},
    "busy": {"uz": "Hozir yozuvchilar koʻp, keyinroq yozing",
             "ru": "Сейчас много пишут, напишите попозже"},
    "hired": {"uz": "Sizni ishga oldik. Shu linkdan kiring: {link}",
        "ru": "Вас берём на работу. Дальше по ссылке: {link}"},
    "hired.bot": {"uz": "Sizni ishga oldik. Shu linkdan botga kiring, Start bosing: {link}\nLink bir hafta ishlaydi",
        "ru": "Вас берём на работу. Дальше по ссылке, нажмите Start: {link}\nСсылка на неделю"},
    "hired.nolink": {"uz": "Sizni ishga oldik. Tez orada yozamiz",
        "ru": "Вас берём на работу. Скоро напишем"},
    "rejected": {"uz": "Gaplashganingiz uchun rahmat. Bu safar boʻlmadi, omad",
        "ru": "Рахмат, что пообщались. В этот раз не вышло, удачи"},
    "too.many": {"uz": "Bugunga yetadi, ertaga davom etamiz",
                 "ru": "На сегодня хватит, продолжим завтра"},
    # who writes (the owner's decision, 2026-11-19): the company's HR, never «an AI assistant»; never «a human» either
    "who": {"uz": "{team} HR, vakansiya boʻyicha", "ru": "Я из HR {team}, пишу по вакансии"},
    # asked again and again whether it is a bot (dialog.HONEST_AFTER): short and honest, no lie
    "who.honest": {"uz": "Rostini aytsam, {team} HR dasturi yozyapti, qarorni HRdagi odamlar qiladi",
        "ru": "Если честно, пишет программа HR {team}, а решают люди"},
    # every question at once, when the person asks for them as a list (answered in one message or one by one)
    "list.intro": {"uz": "Mayli, hammasi birdan:", "ru": "Давайте, вот всё сразу:"},
    "list.outro": {"uz": "Bitta xabarda yoki bittalab, golos ham boʻladi",
        "ru": "Одним сообщением или по очереди, можно голосовым"},
    "list.soon": {"uz": "Boʻladi, yana bir-ikki narsa, keyin hamma savollarni bitta roʻyxatda tashlayman",
        "ru": "Можно, ещё пара мелочей, и скину все вопросы списком"},
    "list.later": {"uz": "Boʻladi, vakansiyani tanlasangiz savollarni bitta roʻyxatda tashlayman",
        "ru": "Можно, выберете вакансию — скину все вопросы списком"},
    # a person from the reserve whose profile fits no open vacancy (the owner's chat, 2026-11-19: a seller was offered
    # UI/UX and 3D): said honestly, the reserve offered, the other openings only if they want them
    "nofit": {"uz": "Hozir {role} boʻyicha ochiq joy yoʻq. Rezervda qoldiramiz, chiqsa yozamiz. Boshqa ochiq ishlarni aytaymi?",
        "ru": "Под {role} сейчас мест нет. Оставим в резерве, появится — напишем. Сказать, что ещё открыто?"},
    "nofit.plain": {"uz": "Hozir sizning yoʻnalishingiz boʻyicha ochiq joy yoʻq. Rezervda qoldiramiz, chiqsa yozamiz. Boshqa ochiq ishlarni aytaymi?",
        "ru": "Под ваш профиль сейчас мест нет. Оставим в резерве, появится — напишем. Сказать, что ещё открыто?"},
    "nofit.ask": {"uz": "Hozir yana nima ochiqligini aytaymi?", "ru": "Сказать, что ещё сейчас открыто?"},
    "jobs.reserve": {"uz": "Mayli, rezervdasiz. Mos joy chiqsa yozamiz",
        "ru": "Ок, вы в резерве. Появится место — напишем"},
    # a person who went quiet mid-way: one soft reminder after a few working hours, a second a day later, then nothing
    "remind.1": {"uz": "{hi}davom etamizmi? Shu yerda toʻxtagandik: {q}",
        "ru": "{hi}продолжим? Остановились тут: {q}"},
    "remind.1.step": {"uz": "{hi}davom etamizmi? Ozgina qoldi",
        "ru": "{hi}продолжим? Совсем немного осталось"},
    "remind.2": {"uz": "Qiziq boʻlsa yozing, toʻxtagan joydan davom etamiz",
        "ru": "Если ещё интересно, напишите, продолжим с того же места"},
    "help": {
        "uz": "Savolingizni yozavering",
        "ru": "Пишите, что интересует",
    },
}

# Said between an answer and the next question, in turn (`ack`): a person's short "got it", never a judgement of the
# answer. One that leads into the question (ends with ":") is never used before the last one, which has its own words.
# The owner 21.11: never «Tushundim» / «Понятно», one word and not every time (an empty one: the question alone).
ACKS: Dict[str, Tuple[str, ...]] = {
    "uz": ("Ok.", "", "Yaxshi.", ""),
    "ru": ("Ок.", "", "Хорошо.", ""),
}


# The polite no, written by the recruiter only after HR pressed «Muloyim rad etish» (or decided on the card): short, in
# the person's language, by their first name (and «aka» / «opa» when their name says it, yollash/sozlar.py) — one of a
# few, so two people never get the same words in a row; never a reason, never «sizga mos emassiz», never «we chose someone
# else» (the owner, 04.12).
REJECTS: Dict[str, Tuple[str, ...]] = {
    "uz": ("{hi}bu safar boʻlmadi. Vaqt ajratganingiz uchun rahmat, omad",
           "{hi}afsuski bu safar toʻgʻri kelmadi. Gaplashganimiz uchun rahmat, ishlaringizga omad",
           "{hi}bu safar boʻlmadi. Keyin mos joy chiqsa, bemalol yozing. Omad"),
    "ru": ("{hi}в этот раз не получилось. Спасибо, что нашли время, удачи",
           "{hi}к сожалению, в этот раз не сложилось. Спасибо за время, удачи вам",
           "{hi}в этот раз не получилось. Появится что-то подходящее, пишите. Удачи"),
}


def rejection(lang: str, first_name: str = "", addr: str = "", seed: int = 0) -> str:
    """The polite no (REJECTS), «Jasur aka, …» / «Jasur, …» / without a name when there is no real one."""
    lang = lang if lang in REJECTS else "uz"
    name = str(first_name or "").strip()
    hi = (f"{name} {addr}, " if name and addr and lang != "ru" else f"{name}, ") if name else ""
    text = REJECTS[lang][int(seed or 0) % len(REJECTS[lang])].format(hi=hi)
    return text[:1].upper() + text[1:]


def say(key: str, lang: str, **kw) -> str:
    row = T[key]
    text = row.get(lang if lang in LANGS else "uz") or row["uz"]
    return text.format(**kw) if kw else text


def both(key: str, **kw) -> str:
    """Uzbek, then Russian (the bot itself now always writes in one language; kept for callers that need both)."""
    return f"{say(key, 'uz', **kw)}\n\n{say(key, 'ru', **kw)}"


def ack(lang: str, i: int, last: bool = False) -> str:
    """The i-th "got it" (they take turns); before the last question only one that is a whole sentence."""
    row = ACKS.get(lang if lang in LANGS else "uz") or ACKS["uz"]
    pool = [a for a in row if not a.endswith(":")] if last else list(row)
    return pool[i % len(pool)]


def minutes(n: int, lang: str) -> str:
    """About how long n questions take (a minute each, never less than 3): "5 daqiqa" / "5 минут", "3 минуты"."""
    m = max(3, int(n))
    if lang != "ru":
        return f"{m} daqiqa"
    tens, ones = m % 100, m % 10
    word = ("минут" if 11 <= tens <= 14 else "минута" if ones == 1 else "минуты" if 2 <= ones <= 4 else "минут")
    return f"{m} {word}"


def questions(n: int, lang: str) -> str:
    """"5 ta savol" / "5 вопросов" (Russian counts its nouns: 1 вопрос, 2–4 вопроса, 5–20 вопросов, 21 вопрос …)."""
    if lang != "ru":
        return f"{n} ta savol"
    tens, ones = n % 100, n % 10
    word = ("вопросов" if 11 <= tens <= 14 else "вопрос" if ones == 1 else "вопроса" if 2 <= ones <= 4
            else "вопросов")
    return f"{n} {word}"
