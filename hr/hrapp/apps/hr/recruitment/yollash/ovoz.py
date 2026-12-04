"""The recruiter's voice, held every turn (the owner, 2026-11-21: «рекрутер сейчас не пишет моим стилем; найди русские
разговоры HR где угодно и переведи на узбекский; главное, чтобы он ПОСТОЯННО так общался»).

Two things, both in code:
- `examples`: pairs «candidate → HR» from how live recruiters answer in Russian-language chats (vc.ru, habr, pikabu,
  hh.ru articles, mass-hiring scripts; names and companies taken out), each in Russian and in Tashkent's chat Uzbek in
  Latin and in Cyrillic. Four to six of them reach the talking model every turn: the ones for what the person just
  wrote (salary, from home, «are you a bot», «no experience», «why my number», «later», «no», rudeness, a question
  nobody can answer yet), then the everyday ones, in the chat's language and script.
- `fault`: why a reply does not sound like the owner (an office word, a justification, «please», praise, «I do not
  know», too long, a sentence the recruiter already wrote) — the talking model writes it once more with that said
  (dialog.read, led.read), and a reply that still fails is never sent (the code's own short words go instead).

Facts in square brackets ([вакансия], [зарплата из вакансии]) are placeholders: the model takes them from the vacancy
or says nothing about them, never copies the brackets.
"""

from __future__ import annotations

import re
from typing import Dict, List, Sequence, Tuple

from ...agents import style
from .privacy import fold

LONG = 150                  # characters: a chat message, not a letter (a list of vacancies may be longer)
HARD_LONG = 260             # never sent, even after the second try
REPEAT_MIN = 18             # a sentence this long already written by the recruiter is a repeat

# situation: (Russian, Uzbek Latin, Uzbek Cyrillic), each (the candidate, the recruiter)
Pair = Tuple[str, str]
BANK: Dict[str, List[Tuple[Pair, Pair, Pair]]] = {
    "open": [
        (("здравствуйте, у вас набор?", "да, набираем прямо сейчас. вы на какую работу смотрите?"),
         ("salom, ishga olyapsizlarmi?", "ha, hozir olyapmiz. qaysi ishga qarayapsiz?"),
         ("салом, ишга оляпсизларми?", "ҳа, ҳозир оляпмиз. қайси ишга қараяпсиз?")),
        (("здравствуйте, вакансия ещё актуальна?", "да, актуальна. нужен [вакансия], интересно?"),
         ("salom, ish bormi hali?", "salom, ha bor. [vakansiya] kerak, qiziqmi?"),
         ("салом, иш борми хали?", "салом, ҳа бор. [вакансия] керак, қизиқми?")),
        (("привет, слышал у вас работа есть", "привет, да. ищем [вакансия], расскажу коротко. интересно?"),
         ("ish bor deb eshitdim", "ha, [vakansiya] qidiryapmiz. qiziqmi?"),
         ("иш бор деб эшитдим", "ҳа, [вакансия] қидиряпмиз. қизиқми?")),
    ],
    "yes": [
        (("да, интересно", "ок, скиньте имя, фамилию и номер"),
         ("ha qiziq", "zoʻr, unda ism familiya va nomer tashlang"),
         ("ха кизик", "зўр, унда исм фамилия ва номер ташланг")),
        (("ну давайте", "как к вам обращаться? и номер скиньте"),
         ("mayli", "ismingiz nima? nomer ham tashlang"),
         ("майли", "исмингиз нима? номер ҳам ташланг")),
    ],
    "phone_why": [
        # a dodge is answered and left: the number is asked again later, never right away (the coordinator, 21.11)
        (("а номер зачем?", "на собеседование позвать. можно и позже, что ещё по работе интересно?"),
         ("nomer nimaga kerak?", "suhbatga chaqirishga. keyinroq ham boʻladi, ish haqida yana nima qiziq?"),
         ("номер нимага керак?", "суҳбатга чақиришга. кейинроқ ҳам бўлади, иш ҳақида яна нима қизиқ?")),
        (("пока не знаю, буду работать или нет", "ок, это нормально. что смущает: график, деньги, дорога?"),
         ("hali bilmayman ishlaymanmi yoʻqmi", "ok, normalno. nimasi toʻxtatyapti: grafikmi, oylikmi, yoʻlmi?"),
         ("хали билмайман ишлайманми йукми", "ок, нормално. нимаси тўхтатяпти: графикми, ойликми, йўлми?")),
    ],
    "salary": [
        (("сколько платят?", "[зарплата из вакансии], точную сумму обсудим на собеседовании"),
         ("oylik qancha?", "[vakansiyadagi oylik], aniq summasi suhbatda kelishiladi"),
         ("ойлик канча?", "[вакансиядаги ойлик], аниқ суммаси суҳбатда келишилади")),
    ],
    "first_month": [
        (("а первый месяц тоже платят?", "это на собеседовании обсудим"),
         ("birinchi oy ham beriladimi?", "buni suhbatda gaplashamiz"),
         ("биринчи ой ҳам бериладими?", "буни суҳбатда гаплашамиз")),
    ],
    "home": [
        (("а из дома можно?", "по формату на собеседовании расскажут. скиньте номер"),
         ("uydan ishlasa boʻladimi?", "formati boʻyicha suhbatda gaplashamiz. nomer tashlang"),
         ("уйдан ишласа буладими?", "формати бўйича суҳбатда гаплашамиз. номер ташланг")),
    ],
    "no_exp": [
        (("без опыта берёте?", "главное — желание. с людьми общаться нравится?"),
         ("tajribasiz olasizlarmi?", "asosiysi xohish. odamlar bilan gaplashish yoqadimi?"),
         ("тажрибасиз оласизларми?", "асосийси хоҳиш. одамлар билан гаплашиш ёқадими?")),
        (("опыта вообще нет, ничего не знаю", "ок. а с людьми общаться нравится?"),
         ("tajribam yoʻq, hech narsa bilmayman", "ok. odamlar bilan gaplashish yoqadimi?"),
         ("тажрибам йук, хеч нарса билмайман", "ок. одамлар билан гаплашиш ёқадими?")),
    ],
    "no_computer": [
        (("в компьютерах вообще не разбираюсь", "на собеседовании всё покажут. как вас зовут?"),
         ("kompyuterni umuman tushunmayman", "suhbatda hammasini koʻrsatishadi. ismingiz?"),
         ("компьютерни умуман тушунмайман", "суҳбатда ҳаммасини кўрсатишади. исмингиз?")),
    ],
    "bot": [
        (("вы бот что ли?", "HR [компании], пишу по вакансии. номер скинете?"),
         ("siz botmisiz ozi?", "[kompaniya] HR, vakansiya boʻyicha. nomer tashlaysizmi?"),
         ("сиз ботмисиз ози?", "[компания] HR, вакансия бўйича. номер ташлайсизми?")),
    ],
    "later": [
        (("потом напишу, сейчас занят", "ок, пишите как освободитесь"),
         ("keyin yozaman, hozir bandman", "mayli, boʻshasangiz yozing"),
         ("кейин ёзаман, хозир бандман", "майли, бўшасангиз ёзинг")),
        (("я подумаю", "давайте. а что смущает: график, деньги, дорога?"),
         ("oʻylab koʻraman", "mayli. nimasi toʻxtatyapti: grafikmi, oylikmi, yoʻlmi?"),
         ("ўйлаб кўраман", "майли. нимаси тўхтатяпти: графикми, ойликми, йўлми?")),
    ],
    "refuse": [
        (("нет, не интересно", "ок, удачи"),
         ("yoʻq, kerakmas", "mayli, omad"),
         ("йук, керакмас", "майли, омад")),
        (("не, уже нашёл работу", "ок, без проблем. передумаете — пишите сюда"),
         ("yoʻq, ish topib boʻldim", "gap yoʻq. fikringiz oʻzgarsa shu yerga yozing"),
         ("йук, иш топиб булдим", "гап йўқ. фикрингиз ўзгарса шу ерга ёзинг")),
    ],
    "rude": [
        (("это развод опять?", "нет, обычная вакансия. интересно — скиньте имя и номер"),
         ("aldov emasmi bu?", "yoʻq, oddiy vakansiya. qiziq boʻlsa ism va nomer tashlang"),
         ("алдов эмасми бу?", "йўқ, оддий вакансия. қизиқ бўлса исм ва номер ташланг")),
        (("че пишете вообще, достали", "давайте по делу: вакансия интересна или закрываем?"),
         ("nima yozaverasiz, jonga tegdi", "keling qisqa: vakansiya qiziqmi yoki yopamizmi?"),
         ("нима ёзаверасиз, жонга тегди", "келинг қисқа: вакансия қизиқми ёки ёпамизми?")),
    ],
    "unknown": [
        (("а оформление официальное? соцпакет есть?", "это на собеседовании обсудим"),
         ("rasmiy ishga olasizlarmi?", "buni suhbatda gaplashamiz"),
         ("расмий ишга оласизларми?", "буни суҳбатда гаплашамиз")),
        (("а обед во сколько?", "это на собеседовании спросите, там расскажут"),
         ("tushlik nechida?", "buni suhbatda soʻrang, oʻsha yerda aytishadi"),
         ("тушлик нечида?", "буни суҳбатда сўранг, ўша ерда айтишади")),
    ],
    "answer": [
        (("честно, деньги нужны", "а с людьми общаться нравится?"),
         ("rostini aytsam pul kerak", "odamlar bilan gaplashish yoqadimi?"),
         ("ростини айтсам пул керак", "одамлар билан гаплашиш ёқадими?")),
    ],
}
BANK["interview"] = [
    # between interview questions: straight to the next one, never their answer said back (the owner 21.11:
    # «Tushundim, magazinda kassada ishlagan ekansiz. Mijoz nimadan…» is wrong)
    (("работала в магазине на кассе", "а с недовольным клиентом как разговариваете?"),
     ("magazinda kassada ishlaganman", "norozi mijoz bilan qanday gaplashasiz?"),
     ("магазинда кассада ишлаганман", "норози мижоз билан қандай гаплашасиз?")),
    (("телеграм есть, эксель немного", "ок. с какого числа можете выйти?"),
     ("telegram bor, excel ozgina", "ok. qachondan chiqa olasiz?"),
     ("телеграм бор, ексел озгина", "ок. қачондан чиқа оласиз?")),
]
COLUMN = {"ru": 0, "lat": 1, "cyr": 2}

TRIGGERS: Dict[str, re.Pattern] = {
    "salary": re.compile(r"(oyli[kg]|maosh|ойли[кг]|маош|oklad|оклад|зарплат|\bзп\b|сколько\s+плат|оплат|qancha\s+(?:to|ber)|канча\s+бер)"),
    "first_month": re.compile(r"(birinchi\s+oy|биринчи\s+ой|первый\s+месяц|испытательн|stajirovka|стажировк)"),
    "home": re.compile(r"(uydan|уйдан|из\s+дома|удал[её]нн?|онлайн|onlayn|masofa)"),
    "phone_why": re.compile(r"((?:nomer|raqam|telefon|номер|телефон)\w*\s*(?:nimaga|nega|нимага|нега|зачем|для\s+чего|"
                            r"shart|шарт|обязательн|нужен|kerakmi|керакми)|telegramda\s+yoz|телеграмда\s+ёз|"
                            r"в\s+телеграм\w*\s+(?:можно|пиш|напиш)|"
                            r"зачем\w*\s+(?:вам\s+)?(?:мой\s+)?(?:номер|телефон)|bilmayman\s+ishlaymanmi|"
                            r"билмайман\s+ишлайманми|не\s+знаю,?\s+буду\s+ли)"),
    "bot": re.compile(r"(\bbot|бот\w*|robot|робот|odammisiz|одаммисиз|живой\s+человек|нейросет)"),
    "no_exp": re.compile(r"(tajriba\w*\s+yo|ishlamaganman|ишламаганман|тажриба\w*\s+й|опыта\s+нет|без\s+опыта|"
                         r"не\s+работал|hech\s+narsa\s+bilmayman|хеч\s+нарса\s+билмайман|ничего\s+не\s+(?:знаю|умею))"),
    "no_computer": re.compile(r"(kompyuter\w*.{0,20}(?:tushunmay|bilmay)|компьютер\w*.{0,20}(?:тушунмай|билмай|не\s+понима|"
                              r"не\s+разбира)|в\s+компьютерах\s+не)"),
    "later": re.compile(r"(keyin\s+yoz|кейин\s+ёз|кейин\s+ез|потом\s+напиш|подумаю|o'ylab|ўйлаб|уйлаб|позже|band\w*man|"
                        r"бандман|занят)"),
    "refuse": re.compile(r"^\W*(yo'?q|йук|йўқ|йок|нет|не\s+интересно|kerakmas|керакмас|kerak\s+emas|не\s+надо)\b"),
    "rude": re.compile(r"(развод|лохотрон|aldov|алдов|мошен|\bбред|че\s+за|чё\s+за|nima\s+bu|нима\s+бу|отстань)"),
    "unknown": re.compile(r"(rasmiy|расмий|официальн|оформлен|соцпакет|tushlik|тушлик|обед|униформ|forma\b|страховк)"),
}
DEFAULTS = ("open", "yes", "phone_why", "unknown", "answer")
INTERVIEW_DEFAULTS = ("interview", "unknown", "salary")


def column(lang: str, script: str = "") -> int:
    return COLUMN["ru"] if lang == "ru" else COLUMN["cyr"] if script == "cyr" else COLUMN["lat"]


def situations(said: str) -> List[str]:
    """What the person's message is about, in the order of TRIGGERS."""
    low = fold(str(said or "")[:500])
    return [name for name, rule in TRIGGERS.items() if rule.search(low)]


def picked(said: str, *, lang: str, script: str = "", n: int = 5, interview: bool = False) -> List[Pair]:
    """The examples for this turn: the person's situations first, then the everyday ones (the interview's own during
    the interview); at most `n`."""
    col = column(lang, script)
    names = situations(said)
    names += [d for d in (INTERVIEW_DEFAULTS if interview else DEFAULTS) if d not in names]
    out: List[Pair] = []
    for name in names:
        for row in BANK.get(name, []):
            if len(out) < n and row[col] not in out:
                out.append(row[col])
    return out[:n]


def examples(said: str, *, lang: str, script: str = "", n: int = 5, interview: bool = False) -> str:
    """The examples, as the prompt shows them."""
    rows = picked(said, lang=lang, script=script, n=n, interview=interview)
    if not rows:
        return ""
    lines = "\n".join(f"- «{who}» → «{hr}»" for who, hr in rows)
    return ("How a sure recruiter answers in this chat's language (the voice to write in; never copy them word for "
            "word, take any fact in [brackets] from the vacancy or leave it out):\n" + lines)


def _sentences(text: str) -> List[str]:
    return [" ".join(re.sub(r"[^\w\s]", " ", s.lower()).split()) for s in re.split(r"[.!?\n]+", str(text or ""))]


def repeats(reply: str, lines: Sequence[str]) -> str:
    """A sentence of the reply the recruiter already wrote in this chat (word for word), or ""."""
    before = " | ".join(" ".join(re.sub(r"[^\w\s]", " ", str(x).lower()).split()) for x in lines)
    for s in _sentences(reply):
        if len(s) >= REPEAT_MIN and s in before:
            return s
    return ""


def long(reply: str, limit: int = LONG) -> bool:
    """Longer than a chat message (a list of vacancies — lines that begin with a number — is not counted)."""
    text = "\n".join(x for x in str(reply or "").split("\n") if not re.match(r"\s*\d+[.)]", x))
    return len(text.strip()) > limit


# An ask for the name or the number: never in two bot messages in a row, never right after they dodged it (the
# coordinator 21.11, from the replay: «nomer tashlang» in almost every reply «давит»)
CONTACT_ASK = re.compile(
    r"((?:nomer|raqam|telefon|номер|телефон|familiya|фамили|исм|ismingiz|исмингиз|имя|обращаться)\w*[^.?!\n]{0,25}?"
    r"(?:tashla|yoz|yubor|qoldir|скин|напиш|пришл|остав|ташла|ёз|юбор|қолдир|\?)|"
    r"(?:скиньте|напишите|пришлите|оставьте|tashlang|ташланг|yozing|ёзинг)[^.?!\n]{0,25}?"
    r"(?:номер|телефон|имя|фамили|nomer|raqam|ism|исм|номер))")
NAG_WINDOW = 2              # the last bot messages an ask must not be in


def asks_contact(text: str) -> bool:
    return bool(CONTACT_ASK.search(fold(str(text or ""))))


def nags(reply: str, lines: Sequence[str], said: str = "") -> bool:
    """The reply asks for the name or number again too soon: one of the last NAG_WINDOW bot messages asked, or the
    person just dodged it («nomer nimaga kerak?», «hali bilmayman ishlaymanmi»)."""
    if not asks_contact(reply):
        return False
    asked = situations(said)
    # they asked why the number, or asked the salary first («avval oylikni ayting»): their question goes, not the ask
    return any(asks_contact(x) for x in list(lines)[-NAG_WINDOW:]) or "phone_why" in asked or "salary" in asked


CYR_LAT = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z", "и": "i",
           "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
           "у": "u", "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "", "ы": "i", "ь": "",
           "э": "e", "ю": "yu", "я": "ya", "ў": "o", "қ": "q", "ғ": "g", "ҳ": "h"}


def _words(sentence: str) -> set:
    """The sentence's longer words, one spelling for both scripts («тажриба шарт эмас» = «tajriba shart emas»)."""
    low = "".join(CYR_LAT.get(c, c) for c in fold(sentence)).replace("'", "")
    return {w for w in re.findall(r"\w+", low) if len(w) >= 4}


def said_already(reply: str, lines: Sequence[str]) -> str:
    """A sentence of the reply whose meaning the recruiter already said (most of its words, in any order: «tajriba
    shart emas, oʻrgatamiz» after «kompyuterni oʻrgatamiz, tajriba shart emas»), or ""."""
    before = [_words(s) for line in lines for s in re.split(r"[.!?\n]+", str(line or ""))]
    before = [b for b in before if b]
    for s in re.findall(r"[^.!?\n]+[.!?]*", str(reply or "")):
        mine = _words(s)
        # a question (the interview's own, said more simply) is never this: dialog.said_before looks after those
        if len(mine) < 3 or asks_contact(s) or s.strip().endswith("?"):
            continue
        for b in before:
            if len(mine & b) >= 3 and len(mine & b) >= 0.6 * len(mine):
                return s.strip()
    return ""


def trim(reply: str, lines: Sequence[str], said: str = "", gave: bool = False, interview: bool = False) -> str:
    """The reply without its sentences that ask for the contact too soon or say again what was said: what is left, or
    "" when nothing is. Two messages (a blank line between) stay two."""
    blocks = [b for b in re.split(r"\n\s*\n", str(reply or "")) if b.strip()]
    if len(blocks) > 1:
        out_blocks = []
        for i, b in enumerate(blocks):
            t = _trim_one(b, lines, said if i == 0 else "", gave, interview)
            if t:
                out_blocks.append(t)
                lines = list(lines) + [t]                # the second never says what the first just said
        return "\n\n".join(out_blocks)
    return _trim_one(str(reply or ""), lines, said, gave, interview)


def _trim_one(reply: str, lines: Sequence[str], said: str = "", gave: bool = False, interview: bool = False) -> str:
    text = str(reply or "")
    head = ECHO_START.search(fold(text))
    if head:
        text = text[head.end():].lstrip(" ,.;:!—-")
    parts = [p for p in re.split(r"(?<=[.!?])\s+|\n+", text) if p.strip()]
    kept: List[str] = []
    for p in parts:
        if (not gave and nags(p, lines, said)) or said_already(p, lines) or repeats(p, lines):
            continue
        # their words said back, the salary or «oʻrgatamiz» unasked: those parts out, the rest of the sentence stays
        p = "".join(c for c in CLAUSE.findall(p) if not (echoes(c, said) or unasked(c, lines, said, interview)
                                                         or orders(c)))
        p = p.strip().lstrip(",.;:—- ")
        if not p.strip(" ,.;:—"):
            continue
        kept.append(p)
    out = " ".join(kept).strip()
    if same_tail(out, lines):
        out = re.sub(r"(?:,\s*|\s+)?[^.!?,\n]*\?\s*$", "", out).strip(" ,")
    return out[:1].lower() + out[1:] if out and head else out


# «Tushundim, …» / «Понятно, …» at the start, and their own words said back to them (the owner 21.11, from a live
# chat: «Tushundim, magazinda kassada ishlagan ekansiz», «Tushundim, Telegram bor, Excel ozgina»)
ECHO_START = re.compile(r"^\W*(?:[^.!?\n]{0,30}?[\s,]+)?(?<!не\s)(?<!ne\s)(tushundim|tushunarli|тушундим|тушунарли|понятно|ясно|"
                        r"понял|понимаю|tushunaman)\b(?![-\w])")   # «Tushundim, …», «ok, понял», «Корзинка, понятно»
CLAUSE = re.compile(r".+?(?:[.,;:!?—]+(?=\s|$)|$)", re.S)     # «9:00», «6,5» stay whole
ASKING = re.compile(r"(\?|\b\w{2,}(?:mi|mu|ми)\b|\b(?:qanday|qanaqa|qancha|nima|nega|qachon|qayer\w*|kim|сколько|как\w*|"
                    r"где|когда|можно|зачем|почему|что|кто)\b)")


def _stems(text: str) -> set:
    return {w[:5] for w in _words_any(text)}


def _words_any(text: str) -> set:
    low = "".join(CYR_LAT.get(c, c) for c in fold(str(text or ""))).replace("'", "")
    return {w for w in re.findall(r"\w+", low) if len(w) >= 3 and not w.isdigit()}


def echoes(reply: str, said: str) -> str:
    """A part of the reply that says their own message back to them (most of its words are theirs), or ""."""
    theirs = _stems(said)
    if not theirs or ASKING.search(fold(str(said or ""))):
        return ""                                   # an answer to their question may use its words
    for part in CLAUSE.findall(str(reply or "")):
        if part.strip().endswith("?"):
            continue
        mine = _stems(part)
        same = mine & theirs
        if len(same) >= 2 and len(same) >= 0.6 * len(mine):
            return part.strip(" ,.;:—")
    return ""


SALARY = re.compile(r"(maosh|oylik|\bmln\b|маош|ойлик|\bмлн\b|зарплат|\bзп\b|оклад)")
TRAINING = re.compile(r"(o'rgat|ўргат|урган|научим|обучим|обучени|подскажем\s+всё)")


def unasked(reply: str, lines: Sequence[str], said: str, interview: bool = False) -> str:
    """The salary or «we will teach you» brought up when they did not ask about it: during the interview always, before
    it once it was already said (the first message that says what the job is may have it)."""
    if not lines:
        return ""
    low, topics = fold(str(reply or "")), situations(said)
    before = fold(" ".join(str(x) for x in lines))
    if SALARY.search(low) and "salary" not in topics and "first_month" not in topics and (
            interview or SALARY.search(before)):
        return "the salary"
    if TRAINING.search(low) and not ({"no_exp", "no_computer"} & set(topics)) and (
            interview or TRAINING.search(before)):
        return "that you will teach them"
    return ""


WHY = {
    "office": "it uses office words",
    "weak": "it sounds like a victim: it justifies why you ask, apologises, says please, praises or grades what they "
            "said, or says you do not know",
    "machine": "it calls you an AI, a bot or a program",
    "human": "it claims you are a human",
    "personal": "it has private words",
    "ai": "it uses a machine's stock words («tushundim», «hop boʻladi», «yetkazaman», «albatta», «понял», «принято», "
          "«передам», «конечно», «спасибо за ответ»): say it the way a person texts, or just ask the next thing",
}


MIXED = re.compile(r"(?i)[а-яёўқғҳ][a-z]|[a-z][а-яёўқғҳ]")
LAT_CYR = [("sh", "ш"), ("ch", "ч"), ("o'", "ў"), ("oʻ", "ў"), ("g'", "ғ"), ("gʻ", "ғ"), ("yo", "ё"), ("yu", "ю"),
           ("ya", "я")] + [(a, b) for a, b in zip("abdefghijklmnopqrstuvxyz", "абдэфгҳижклмнопқрстувхйз")]


def one_alphabet(text: str) -> str:
    """A word that mixes the alphabets («butловчи») written all in the alphabet most of it is in."""
    def fix(m: "re.Match[str]") -> str:
        w = m.group(0)
        if not MIXED.search(w):
            return w
        cyr = sum(1 for c in w if "\u0400" <= c <= "\u04ff")
        if cyr * 2 < len(w):
            return w                                # mostly Latin: left as it is (rare, a name)
        out = w.lower()
        for a, b in LAT_CYR:
            out = out.replace(a, b)
        return out
    return re.sub(r"[\w'ʻ]+", fix, str(text or ""))


def wrong_script(reply: str, script: str) -> bool:
    """The reply is in the other alphabet than the one they write Uzbek in ("lat" / "cyr"; "" = not known)."""
    letters = [c for c in str(reply or "") if c.isalpha()]
    if script not in ("lat", "cyr") or len(letters) < 8:
        return False
    cyr = sum(1 for c in letters if "\u0400" <= c <= "\u04ff")
    return cyr * 2 > len(letters) if script == "lat" else cyr * 2 < len(letters)


RANGE = re.compile(r"(?i)(\d+(?:[.,]\d+)?\s*[-–—]\s*\d+(?:[.,]\d+)?\s*(?:mln|млн|million|миллион)\w*"
                   r"(?:\s*(?:so[ʻ'’`]?m|сўм|сум)\b)?|\d{1,3}(?:[ .]\d{3}){1,3}\s*(?:so[ʻ'’`]?m|сўм|сум)\b)")


def salary_range(facts: str) -> str:
    """The salary the vacancy states («6-8 mln som»); several vacancies with different ones: from the lowest to the
    highest («5-8 mln som»); none: ""."""
    found = list(dict.fromkeys(" ".join(m.group(1).split()) for m in RANGE.finditer(str(facts or ""))))
    if len(found) <= 1:
        return found[0] if found else ""
    nums = [re.findall(r"\d+(?:[.,]\d+)?", f) for f in found]
    if all(re.search(r"(?i)mln|млн|million|миллион", f) and len(n) == 2 for f, n in zip(found, nums)):
        lo = min(float(n[0].replace(",", ".")) for n in nums)
        hi = max(float(n[1].replace(",", ".")) for n in nums)
        first = [float(x.replace(",", ".")) for x in nums[0]]
        if first == [lo, hi]:
            return found[0]                         # one range written twice («salary:» and the text): as written
        unit = "млн сум" if re.search(r"[а-я]", found[0]) else "mln som"
        return f"{lo:g}-{hi:g} {unit}"
    return found[0]


def dodges_salary(reply: str, said: str, facts: str) -> str:
    """They asked the salary, the vacancy states it, and the reply has no number: the range it should say."""
    rng = salary_range(facts)
    first = re.match(r"\d+", rng) if rng else None
    if rng and "salary" in situations(said) and not (first and re.search(rf"(?<!\d){first.group(0)}(?!\d)", str(reply or ""))):
        return rng                                  # «9–18, du–sha» has digits but no salary (21.11, rec4 run)
    return ""


PHONE_WORD = re.compile(r"(?i)(nomer|raqam|telefon|номер|рақам|телефон|telegram|телеграм|qo[ʻ'’`]?ng[ʻ'’`]?iroq|"
                        r"қўнғироқ|звон|chaqir|чақир|yoz|ёз|пиш|shu\s+yer|шу\s+ер|тут|здесь|bu\s+yer|shart\s+emas|"
                        r"шарт\s+эмас|не\s+обязательн)")


def dodges_phone(reply: str, said: str) -> bool:
    """They asked about the number («nomer shart mi? telegramda yozishaveramiz») and the reply says nothing about it
    (the owner's chat 21.11: «xop, Sardor. doʻkonda savdo boʻyicha qarayapsizmi?»)."""
    return "phone_why" in situations(said) and bool(str(reply or "").strip()) and not PHONE_WORD.search(reply)


def _flat(text: str) -> str:
    low = "".join(CYR_LAT.get(c, c) for c in fold(str(text or ""))).replace("'", "")
    return " ".join(re.findall(r"\w+", low))


def tail_question(text: str) -> str:
    """The short question a message ends with («qiziqmi?», «интересно?»), as one spelling for both scripts, or ""."""
    parts = [p for p in re.findall(r"[^.!?\n]+[.!?]*", str(text or "")) if p.strip()]
    if not parts or not parts[-1].strip().endswith("?"):
        return ""
    last = re.split(r"[,:—]", parts[-1])[-1]
    flat = _flat(last)
    return flat if 0 < len(flat.split()) <= 4 else ""


def same_tail(reply: str, lines: Sequence[str]) -> str:
    """The reply ends with the same short question as one of the bot's last three messages (live chat 21.11: «qiziqmi?»
    three times running), or ""."""
    mine = tail_question(reply)
    if mine and any(tail_question(x) == mine for x in list(lines)[-3:]):
        return mine
    return ""


# an order, as on a form: «oldingi savolga javob bering», «ответьте на вопрос» (the owner's chat 21.11: after his
# «salom» mid-interview — «приказной тон, как анкета. Человек так не пишет»)
ORDER = re.compile(r"(?i)(javob\s+bering|javob\s+yozing|oldingi\s+savol|savolga\s+javob|жавоб\s+беринг|олдинги\s+савол|"
                   r"ответьте|предыдущий\s+вопрос|на\s+вопрос\s+выше)")


def orders(text: str) -> bool:
    return bool(ORDER.search(str(text or "")))


def fault(reply: str, lines: Sequence[str] = (), *, honest: bool = False, said: str = "", gave: bool = False,
          script: str = "", interview: bool = False, facts: str = "") -> str:
    """Why a reply does not sound like the owner, in words for the model's second try ("" = it does). `gave`: the
    person's message gave a name or a number (asking for the rest then is no nagging)."""
    raw = str(reply or "").strip()
    if not raw:
        return ""
    reason = style.not_for_people(raw, honest=honest)
    if reason:
        return WHY.get(reason, reason)
    if style.EMOJI.search(raw):
        return "it has emoji"
    if MIXED.search(raw):
        return "a word mixes Latin and Cyrillic letters («танлашda»): write every word in one alphabet"
    if wrong_script(raw, script):
        return ("it is in the wrong alphabet: they write Uzbek in " +
                ("Latin letters, write in Latin" if script == "lat" else "Cyrillic letters, write in Cyrillic"))
    if long(raw):
        return f"it is too long ({len(raw)} characters): one or two short phrases, under {LONG}"
    if orders(raw):
        return ("it orders them like a form («javob bering», «ответьте»): greet back or react like a person, then ask "
                "softly in your own words")
    if dodges_phone(raw, said):
        return ("they asked about the number and you did not answer: answer that first, in the first words (what it "
                "is for: the interview call; or that Telegram is fine for now), then nothing else")
    rng = dodges_salary(raw, said, facts)
    if rng:
        return (f"they asked the salary and you did not say it: say the range from the vacancy («{rng}»); the exact "
                "sum may go to the interview")
    tail = same_tail(raw, lines)
    if tail:
        return f"it ends again with the same question as before («{tail}?»): ask something else or nothing"
    if ECHO_START.search(fold(raw)):
        return ("it starts with «tushundim» / «понятно»: go straight to your next question, or one word («ok», "
                "«yaxshi») and not every time")
    said_back = echoes(raw, said)
    if said_back:
        return f"it says their own words back to them («{said_back[:60]}»): never restate what they wrote"
    extra = unasked(raw, lines, said, interview)
    if extra:
        return f"it brings up {extra} though they did not ask: answer only what they wrote"
    if not gave and nags(raw, lines, said):
        return ("it asks for their name or number again too soon (you asked in your last messages, or they just "
                "dodged it): answer what they wrote and ask something else, the number can wait")
    again = repeats(raw, lines) or said_already(raw, lines)
    if again:
        return f"it says again what you already said («{again[:60]}»): never repeat it, not even in other words"
    return ""


def hard(reply: str, *, honest: bool = False) -> bool:
    """Never sent, even after the second try: not for people, or far too long (the softer faults are trimmed)."""
    return bool(style.not_for_people(reply, honest=honest)) or long(reply, HARD_LONG)


def retry_note(reply: str, why: str) -> str:
    """What the model is told when its reply was not sent."""
    return (f"\n\nYour reply «{str(reply)[:300]}» was NOT sent: {why}. Write the JSON again, the same meaning, as a sure "
            "recruiter in Tashkent texts: one or two short phrases, no justification, no please, no praise, no «I do "
            "not know».")
