"""What a candidate's free text means to the bot, read by code (never by a model): yes or no, which vacancy, and which
language they write in. The bot asks in plain words, without buttons (the owner's decision, 2026-11-18), so the
person answers as they would answer a person: "ha", "xoʻp", "mayli", "да, давайте", "2", "sotuvchi", "yoʻq, rahmat".

Every check reads the text as the privacy checks read it (`privacy.fold`: NFKC, one apostrophe, lower case). A "no" is
outreach's own (`outreach.is_decline`, the same list that stops the company account from writing), plus a few that
only make sense here ("не согласен", "hech biri"). Anything unclear is neither: the bot asks again.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from typing import List, Optional, Sequence, Tuple

from .outreach import MAYBE_NO, is_decline
from .privacy import fold

UZ_LETTERS = set("ўқғҳ")
WORD = re.compile(r"[\w']+")
NUMBER = re.compile(r"^\s*(?:#|no\.?\s*|n\s*)?(\d{1,2})(?!\d)")          # "2", "2.", "#2", "№2" (folded: "no2")


def _squash(text: str) -> str:
    """Spaces, punctuation and apostrophes out, a letter held down once: "Xo'p!!" → "xop", "Дааа" → "да"."""
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[\W_]+", "", text))


def _set(words: Sequence[str]) -> frozenset:
    return frozenset(_squash(fold(w)) for w in words)


YES = _set((
    # Uzbek, Latin
    "ha", "xa", "ha albatta", "albatta", "albatta ha", "xo'p", "xop", "xup", "ha xo'p", "xo'p bo'ladi", "mayli",
    "maili", "ha mayli", "roziman", "men roziman", "ha roziman", "rozi", "bo'pti", "bopti", "bo'ldi",
    "davom etamiz", "davom eting", "davom etaylik", "boshladik", "boshlaymiz", "yaxshi", "topshiraman", "ha topshiraman",
    "xohlayman", "istayman", "kerak", "ha kerak", "qarshi emasman",
    # Uzbek, Cyrillic
    "ҳа", "ха", "ҳа албатта", "албатта", "хўп", "хоп", "хуп", "майли", "ҳа майли", "розиман", "рози", "бўпти",
    "бопти", "давом этамиз", "яхши", "топшираман", "хоҳлайман", "хохлайман", "қарши эмасман",
    # Russian, and Russian typed in Latin
    "да", "да конечно", "конечно", "конечно да", "давай", "давайте", "да давайте", "согласен", "согласна",
    "я согласен", "я согласна", "да согласен", "да согласна", "ага", "угу", "хорошо", "ладно", "ок", "окей",
    "продолжим", "продолжаем", "поехали", "го", "да хочу", "подходит", "да подходит", "откликаюсь", "не против",
    "я не против", "da", "davay", "davayte", "soglasen", "soglasna", "konechno", "ne protiv",
    # English
    "ok", "okay", "okey", "yes", "yep", "yeah", "sure", "go",
))
YES_MARKS = set("👍✅👌✔☑+")
FILLER = re.compile("[\\s!.)\ufe0f\U0001F3FB-\U0001F3FF]")                 # around a thumbs-up: "👍🏻!", "✔️"
# A word that turns a yes around ("Yaxshi emas", "Davom etmaymiz" is no yes either: it is not in YES); "не против"
# and "qarshi emasman" are yeses that carry one, listed whole in YES.
NOT = _set(("emas", "emasman", "эмас", "эмасман", "не", "ne"))
YES_DESPITE_NOT = _set(("не против", "я не против", "ne protiv", "qarshi emasman", "қарши эмасман"))
# Short refusals outreach does not need, and politeness a "yes" may come after ("Rahmat, ha", "Здравствуйте, да").
NO_HERE = _set(("не согласен", "не согласна", "несогласен", "rozi emasman", "rozi emas", "рози эмасман",
                "рози эмас", "hech biri", "hech qaysi", "hech qaysisi", "ҳеч бири", "хеч бири", "ни одна", "ни одну",
                "никакую", "никакая"))
POLITE = _set(("rahmat", "raxmat", "salom", "assalomu", "alaykum", "assalom", "aka", "opa", "рахмат", "раҳмат",
               "салом", "ассалому", "алайкум", "ака", "опа", "спасибо", "здравствуйте", "привет", "hi", "hello",
               # a filler people put before the word ("ну да давайте", "nu ha"): skipped like a greeting (e2e 18.11)
               "ну", "nu", "э", "ээ", "хм", "eh", "hmm"))
# Uzbek in Latin letters, for the language: words a Russian speaker does not write
UZ_WORDS = _set(("ha", "xo'p", "xop", "mayli", "roziman", "rozi", "yo'q", "yoq", "albatta", "bo'pti", "bopti",
                 "kerak", "emas", "yaxshi", "davom", "topshiraman", "xohlayman", "istayman", "men", "siz", "bilan",
                 "uchun", "qanday", "nima", "bor", "ishga", "ish"))


def _words(text: str) -> List[str]:
    return WORD.findall(fold(str(text or "")[:300]))


def _lead(words: List[str], phrases: frozenset) -> bool:
    """Whether the text begins (after a greeting or a thanks) with one of the phrases: "Ha, lekin…" begins with "ha";
    "Hamma narsani…" does not."""
    i = 0
    while i < len(words) and _squash(words[i]) in POLITE:
        i += 1
    return any(_squash("".join(words[i:i + k])) in phrases for k in (3, 2, 1) if i + k <= len(words))


def greeting(text: str) -> bool:
    """Only a greeting or a thanks ("salom", "Assalomu alaykum!", "Привет"): nothing to answer but the step itself —
    the consent already begins with a greeting (the model's own "Salom!" before it said it twice, e2e 18.11)."""
    raw = str(text or "").strip()
    words = _words(raw)
    return bool(words) and len(raw) <= 40 and "?" not in raw and all(_squash(w) in POLITE for w in words)


def no(text: str) -> bool:
    """A refusal: a whole short "no" ("Yoʻq", "Нет, спасибо", "Kerak emas") or one that begins with a refusal of this
    bot's question ("Не согласен", "Hech biri")."""
    return is_decline(text) or _lead(_words(text), NO_HERE)


def yes(text: str) -> bool:
    """An agreement: a thumbs-up alone, or a text that begins with a yes and has no "no" anywhere ("Да нет" is not one)."""
    raw = str(text or "").strip()
    marks = FILLER.sub("", raw)
    if marks and set(marks) <= YES_MARKS:
        return True
    if no(raw) or MAYBE_NO.search(fold(raw[:300])):
        return False
    words = _words(raw)
    if _lead(words, YES_DESPITE_NOT):
        return True
    return _lead(words, YES) and not any(_squash(w) in NOT for w in words)


# Uzbek typed in Cyrillic, mostly without ў қ ғ ҳ (people type к, х, у, г on a Russian keyboard: «ха кизик», «иш
# борми хали?», «хеч каерда ишламаганман»): the live chat of 2026-11-21 was answered in Russian because Cyrillic without
# those four letters read as Russian. Words a Russian speaker does not write, and verb and question endings Russian has
# no word with; weighed against Russian's own small words, so «Салам, есть работа?» stays Russian.
UZ_CYR_WORDS = frozenset((
    "иш", "ишга", "ишда", "ишлаш", "ишлайман", "бор", "борми", "йук", "йўқ", "йок", "ха", "ҳа", "хоп", "хўп", "майли",
    "керак", "керакми", "мен", "менга", "сиз", "сизга", "сизни", "биз", "бизга", "нима", "нимага", "нега", "канча",
    "қанча", "качон", "қачон", "каерда", "қаерда", "каерга", "лекин", "аммо", "хеч", "ҳеч", "нарса", "ози", "ўзи",
    "узи", "деб", "хали", "ҳали", "яхши", "рахмат", "раҳмат", "салом", "ассалому", "алайкум", "алейкум", "булади",
    "бўлади", "болади", "бомайди", "булмайди", "бўлмайди", "ойлик", "маош", "тажриба", "тажрибам", "уйдан", "менда",
    "сизда", "билан", "учун", "шу", "бу", "энди", "хозир", "ҳозир", "кизик", "қизиқ", "кизикми", "қизиқми", "ака",
    "опа", "акажон", "ассалом", "таниш", "тушундим", "тушунмадим", "билмайман", "биламан", "борман", "йукман", "ушбу",
    "буйича", "бўйича", "бойича", "маълумот", "малумот", "ҳам", "хам", "бизда", "ишламоқчиман", "ишламокчиман"))
UZ_CYR_END = re.compile(r"(?:ганман|ганмиз|гансиз|япман|япсиз|япти|ябди|япмиз|майман|майсиз|аяпман|айман|айсиз|"
                        r"дингиз|нгиз|имиз|ларни|ларга|ларда|дими|сизми|манми|ашми|ишми|ниш|моқчиман|мокчиман)$")
RU_SMALL = frozenset(("и", "в", "не", "на", "я", "что", "с", "как", "а", "по", "это", "вы", "мы", "но", "есть", "нет",
                      "для", "от", "за", "из", "к", "о", "же", "ли", "бы", "так", "все", "всё", "уже", "только", "мне",
                      "меня", "вас", "вам", "можно", "работа", "работу", "работы", "когда", "сколько", "где", "если",
                      "или", "тоже", "ещё", "еще", "очень", "здравствуйте", "привет", "спасибо", "хочу", "интересно",
                      "да", "какая", "какой", "зарплата", "опыт", "опыта", "нужно", "надо", "будет", "был", "была"))


def uzbek_cyrillic(text: str) -> bool:
    """Whether a mostly Cyrillic text is Uzbek: one of ў қ ғ ҳ, or more Uzbek words and endings than Russian small
    words (and at least one)."""
    f = fold(str(text or "")[:500])
    letters = [c for c in f if c.isalpha()]
    cyrillic = sum(1 for c in letters if "Ѐ" <= c <= "ӿ")
    if not letters or cyrillic * 2 <= len(letters):
        return False
    if UZ_LETTERS & set(letters):
        return True
    words = re.findall(r"[а-яёўқғҳ]+", f)
    uz = sum(1 for w in words if w in UZ_CYR_WORDS or (len(w) >= 5 and UZ_CYR_END.search(w)))
    ru = sum(1 for w in words if w in RU_SMALL)
    return uz >= 1 and uz > ru


def plainly_russian(text: str) -> bool:
    """Cyrillic that can only be Russian: a Russian small word («что», «где», «не»…), or ы / щ (Uzbek has neither)."""
    f = fold(str(text or "")[:500])
    return bool(set(f) & {"ы", "щ"}) or any(w in RU_SMALL for w in re.findall(r"[а-яё]+", f))


NAME_ONLY = re.compile(r"^\s*[A-ZА-ЯЁЎҚҒҲ][a-zа-яёўқғҳʻ'’-]+(?:\s+[A-ZА-ЯЁЎҚҒҲ][a-zа-яёўқғҳʻ'’-]+){1,2}\s*[.,]?\s*$")


def name_only(text: str) -> bool:
    """A message that is nothing but a name («Дилноза Каримова»): it says nothing about the language (eval 21.11: a
    Cyrillic name turned an Uzbek chat Russian for two messages)."""
    return bool(NAME_ONLY.match(str(text or "")))


def script(texts: Sequence[str]) -> str:
    """How the person writes Uzbek, from their newest message that says it: "cyr" (Uzbek in Cyrillic), "lat" (Latin), or
    "" (nothing clear yet)."""
    for text in texts:
        # a name and a number, a place, a time say nothing about the script (Jasur 28.11: «Jasur Pulatov\n9969…» in a
        # Cyrillic chat was answered in Latin; «сергели» alone is no Russian): the lines that are not a name, and two
        # words at least, or one with a letter only one alphabet of Uzbek has
        lines = [x for x in re.split(r"[\n;]+", str(text or "")[:500])
                 if re.search(r"[^\W\d_]", x) and not name_only(x)]
        said = " ".join(lines)
        f = fold(said)
        letters = [c for c in f if c.isalpha()]
        words = re.findall(r"[^\W\d_]{2,}", f)
        if len(letters) < 3:
            continue
        cyrillic = sum(1 for c in letters if "Ѐ" <= c <= "ӿ")
        if cyrillic * 2 > len(letters):
            if uzbek_cyrillic(said):
                return "cyr"
            if len(words) >= 2:
                return ""                                   # Russian now: no Uzbek script
            continue
        if len(words) >= 2 or "o'" in f or "g'" in f:
            return "lat"
    return ""


def language(text: str) -> Optional[str]:
    """The language a text is clearly in, or None: Cyrillic is Uzbek with the Uzbek letters ў қ ғ ҳ or Uzbek words
    (`uzbek_cyrillic`), else Russian; Latin is Uzbek only with oʻ/gʻ or a word only Uzbek speakers write ("ha", "xoʻp",
    "mayli", "yoʻq", …)."""
    f = fold(str(text or "")[:500])
    letters = [c for c in f if c.isalpha()]
    cyrillic = sum(1 for c in letters if "Ѐ" <= c <= "ӿ")
    latin = sum(1 for c in letters if "a" <= c <= "z")
    if cyrillic > latin:
        if uzbek_cyrillic(text):
            return "uz"
        return None if name_only(text) else "ru"
    if latin > cyrillic and ("o'" in f or "g'" in f or any(_squash(w) in UZ_WORDS for w in WORD.findall(f))):
        return "uz"
    return None


def bare(text: str) -> bool:
    """Whether a message is nothing but the step's own short answer — a yes, a no or a number ("ha", "Да!", "👍",
    "Нет, спасибо", "2") — so code alone understood all of it and there is nothing else to answer (the bot then goes on
    without asking the model). "Да, а сколько платят?" is not bare: it asks something too."""
    raw = str(text or "").strip()
    if not raw or len(raw) > 40:
        return False
    marks = FILLER.sub("", raw)
    if marks and set(marks) <= YES_MARKS:
        return True
    if "?" in raw:
        return False
    words = [w for w in _words(raw) if _squash(w) not in POLITE]
    if not words:
        return False                                            # "Спасибо", "Salom": small talk, answered by the model
    joined = _squash("".join(words))
    return (joined in YES or joined in YES_DESPITE_NOT or is_decline(raw) or joined in NO_HERE
            or bool(re.fullmatch(r"(?:no)?\d{1,2}", joined)))


# Asking for another language: a short message with one language in it and nothing but asking around it ("Давайте на
# русском", "можно по-русски?", "rus tilida gaplashaylik", "oʻzbekcha yozing"). "Русский" alone (an answer to "which
# languages do you speak?") or "русский и узбекский" is no request: the model reads those. Words are compared with
# their apostrophes out ("oʻzbekcha" → "ozbekcha").
LANGUAGE_STEMS = {"ru": ("русск", "руск", "русча", "ruscha", "rusch", "rustil", "russian"),
                  "uz": ("узбек", "ўзбек", "узбеч", "ozbek", "uzbek", "ўзбекча", "узбекча")}
LANGUAGE_WORDS = {"ru": ("rus", "рус"), "uz": ()}
ASKING = ("давай", "можн", "пожалуйст", "язык", "говор", "пиш", "общ", "перейд", "перейт", "лучш", "удобн", "хоч",
          "буд", "продолж", "pleas", "speak", "writ", "let", "talk", "continu", "kelin", "iltimos", "til", "gaplash",
          "yoz", "mumkin", "boladi", "qulay", "otami", "otayl", "davom", "тил", "гаплаш", "илтимос", "мумкин", "ёз",
          "келинг", "давом", "қулай")
ASKING_WORDS = ("на", "по", "а", "мне", "в", "in", "we", "can", "men", "menga", "bilan", "biz", "менга", "мен")


def wants_language(text: str) -> Optional[str]:
    """The language a short message asks the bot to switch to ("uz" / "ru"), or None."""
    words = [w.replace("'", "") for w in _words(text) if _squash(w) not in POLITE]
    if not words or len(words) > 7:
        return None
    found, other = set(), []
    for w in words:
        hit = {lang for lang, stems in LANGUAGE_STEMS.items() if any(w.startswith(x) for x in stems)}
        hit |= {lang for lang, exact in LANGUAGE_WORDS.items() if w in exact}
        if hit:
            found |= hit
        else:
            other.append(w)
    if len(found) != 1 or not other:
        return None
    if all(w in ASKING_WORDS or any(w.startswith(a) for a in ASKING) for w in other):
        return found.pop()
    return None


# Asking the bot to say its question again: the whole message is one of these (with "please" and politeness around)
REPEAT = _set((
    "повтори", "повторите", "повторить", "повторите вопрос", "повтори вопрос", "можно повторить", "ещё раз", "еще раз",
    "можно ещё раз", "можно еще раз", "ещё раз вопрос", "не понял", "не поняла", "не понял вопрос", "не поняла вопрос",
    "я не понял", "я не поняла", "я не понял вопрос", "я не поняла вопрос", "непонятно", "не понятно", "какой вопрос",
    "что за вопрос", "какой был вопрос", "qaytaring", "qaytarib yuboring", "savolni qaytaring", "qaytadan",
    "takrorlang", "takrorlab yuboring", "savolni takrorlang", "yana bir marta", "yana bir bor", "tushunmadim",
    "savolni tushunmadim", "tushunarsiz", "qanaqa savol", "қайтаринг", "такрорланг", "тушунмадим",
    "саволни тушунмадим", "repeat", "repeat please", "repeat the question", "again", "sorry what"))
SOFTENERS = _set(("пожалуйста", "please", "iltimos", "илтимос", "ну", "а", "извините", "простите", "kechirasiz",
                  "uzr", "sorry"))


def wants_repeat(text: str) -> bool:
    """Whether the whole message asks to hear the question again ("Повторите вопрос, пожалуйста", "Tushunmadim")."""
    words = [w for w in _words(text) if _squash(w) not in POLITE and _squash(w) not in SOFTENERS]
    return 0 < len(words) <= 6 and _squash("".join(words)) in REPEAT


# Asking for every question at once (the owner's chat, 2026-11-19: «отправь все свои вопросы в один лист, чтобы я могла
# сразу отвечать»): the questions are then sent as one list and an answer may cover several of them.
LIST = re.compile(r"(?i)((все|всё)\s+(?:свои\s+|ваши\s+)?вопрос\w*|вопрос\w*\s+(?:одним\s+)?списк\w*|"
                  r"(?:одним|в\s+один)\s+(?:список|списком|лист\w*|сообщени\w*)|сразу\s+все\s+вопрос\w*|"
                  r"hamma\s+savol\w*|barcha\s+savol\w*|savol\w*ni\s+(?:bir(?:dan|\s+yo['ʻʼ’]?la)|ro['ʻʼ’]?yxat)|"
                  r"bitta\s+(?:ro['ʻʼ’]?yxat|xabar)\w*|all\s+(?:the\s+|your\s+)?questions)")


def wants_list(text: str) -> bool:
    """Whether the message asks for every question at once, as one list."""
    return bool(LIST.search(str(text or "")))


# Asking who writes, or whether it is a bot (dialog: the company's HR answers; asked again and again — honestly).
WHO = re.compile(r"(?i)(\bты\s+бот|\bвы\s+бот|это\s+бот|\bбот\s*\?|\bробот\s*\?|\bты\s+робот|\bии\s*\?|"
                 r"нейросет|искусствен\w*\s+интеллект|chat\s*gpt|живой\s+человек|ты\s+человек|вы\s+человек|"
                 r"кто\s+(?:это\s+)?(?:пишет|мне\s+пишет|со\s+мной)|кто\s+вы|кто\s+ты|"
                 r"\bbotmisiz|\bbotmisan|\bbot\s*\?|\bbot\s+emasmi|odammisiz|odammisan|tirik\s+odam|"
                 r"kim\s+yozyap|siz\s+kimsiz|sen\s+kimsan|are\s+you\s+(?:a\s+)?(?:bot|human|real))")


def asks_who(text: str) -> bool:
    """Whether the message asks who writes, or whether it is a bot / a person."""
    return bool(WHO.search(str(text or "")))


BOT_ASK = re.compile(r"(?i)(бот|робот|\bии\b|нейросет|интеллект|gpt|человек|\bbot|odam|robot|human)")


def asks_bot(text: str) -> bool:
    """Whether the message asks, in so many words, whether it is a bot or a human (not only "who writes")."""
    return asks_who(text) and bool(BOT_ASK.search(str(text or "")))


# A stranger writing to the recruiter's account first (the owner, 2026-11-19: incoming goes to the recruiter's own
# chat): about a vacancy → a card and the conversation; an advert, a link or an offer → not a candidate, left alone.
JOB = re.compile(r"(?i)(vakansi|вакан|ish\s*(?:bor|kerak|izlay|qidir|joy)|ishga|ishla(?:moqchi|sh)|bo['ʻʼ’]?sh\s+ish|"
                 r"работ|трудоустр|rezyume|резюме|ariza|откли|\bhr\b|kadr|кадр|stajyor|стаж[её]р|intern|"
                 r"sotuvchi|продав|dizayner|дизайнер|dasturchi|программист|buxgalter|бухгалтер|menejer|менеджер|"
                 r"operator|оператор|kuryer|курьер)")
NOT_A_CANDIDATE = re.compile(r"(?i)(https?://|www\.|t\.me/|telegram\.me/|reklama|реклам|hamkorlik|сотрудничеств|"
                             r"крипт|crypto|bitcoin|ставк|казино|casino|kredit|кредит|займ|zaym|продам|sotaman|"
                             r"sotiladi|skidka|скидк|aksiya|акци|obuna\s+bo|подпиш|investitsiya|инвестиц|заработок\s+в)")


def about_job(text: str) -> bool:
    """Whether a first message reads as someone looking for work with us ("vakansiya bo'yicha", "ishga olasizlarmi")."""
    said = str(text or "")
    return bool(JOB.search(said) or JOB.search(fold(said)))


# A vacancy post — an employer's advert — is never a person looking for work (2026-11-27: the radar kept other companies'
# adverts for a driver, an accountant, «⛔️ E'lon muddati tugagan», «Tashkilot: …» as candidates on a vacancy). Read on
# the text and on its Latin spelling (Uzbek Cyrillic adverts: «Талаблар:», «Ташкилот:»).
EMPLOYER = re.compile(
    r"(?im)(^[^\w\n]*(?:tashkilot|kompaniya|korxona|ish\s*beruvchi|organizatsiya|организация|компания|работодатель|"
    r"employer|company)\s*(?:nomi\s*)?[:\-–]|"
    r"#\s*vakans|#\s*ваканс|#\s*ishbor\b|#\s*ish_bor|#\s*hiring|^[^\w\n]*(?:vakansiya|вакансия|vacancy)\s*[:\-–]|"
    r"e['ʻʼ’`]?lon\s+muddati|срок\s+(?:действия\s+)?(?:объявлени|ваканси)|"
    r"\btalablar\s*[:\-–]|\bmajburiyatlar\s*[:\-–]|\bvazifalar\s*[:\-–]|biz\s+taklif\s+(?:qilamiz|etamiz)|"
    r"\bsharoitlar\s*[:\-–]|\bish\s+sharoitlari|требовани[яе]\s*[:\-–]|обязанности\s*[:\-–]|\bусловия\s*[:\-–]|"
    r"мы\s+предлагаем|\bтребу[её]тся|\bтребуются|приглашаем\s+на\s+работу|ishga\s+taklif\s+(?:qilamiz|etamiz|etiladi)|"
    r"ishga\s+olamiz|ishga\s+qabul\s+qilamiz|ishga\s+(?:olinadi|qabul\s+qilinadi)|"
    r"xodim(?:lar)?\s+(?:kerak|talab\s+qilinadi|izlayapmiz|qidiryapmiz)|\btalab\s+qilinadi|"
    r"we\s+are\s+hiring|we['’]re\s+hiring|\bresponsibilities\s*:|\brequirements\s*:)")
SEEKER_OWN = re.compile(
    r"(?i)(ish\s+qidiryapman|ish\s+izlayapman|ish\s+qidirmoqdaman|ish\s+izlamoqdaman|ищу\s+работу|#\s*ishqidiraman|"
    r"#\s*ищуработу|#\s*rezyume\b|#\s*резюме\b|#\s*resume\b|\bkasbim\s*[:\-–]|o['ʻʼ’`]?zim\s+haqimda|"
    r"men\s+haqimda|о\s+себе\s*[:\-–]|looking\s+for\s+a\s+job)")


def employer_ad(text: str) -> bool:
    """Whether a post is a company's vacancy advert, not a job seeker: one of the advert's own marks («Tashkilot:»,
    «Talablar:», «Biz taklif qilamiz», «Требуется», «E'lon muddati…», #vakansiya), or two when the post also speaks as a
    job seeker (a seeker's resume may borrow one word)."""
    from .vacancies import latin
    said = str(text or "")
    marks = {" ".join(latin(m.group(0)).split()).strip(" :-–#") for body in (said, latin(said))
             for m in EMPLOYER.finditer(body)}
    if not marks:
        return False
    return len(marks) >= 2 or not (SEEKER_OWN.search(said) or SEEKER_OWN.search(latin(said)))


def not_a_candidate(text: str) -> bool:
    """An advert, a link, an offer or a sale: never answered, never kept (the owner: spam is not touched)."""
    said = str(text or "")
    return bool(NOT_A_CANDIDATE.search(said) or NOT_A_CANDIDATE.search(fold(said)))


# A name as people give it: "Aziza Karimova", "Меня зовут Азиза Каримова", "Mening ismim Aziza", "Men Aziza boʻlaman"
NAME_LEAD = re.compile(r"(?i)^(?:(?:меня|мени)\s+зовут|мо[её]\s+имя|имя\s*[:\-–]|я\s*[-—–:]?\s+(?=\S)|это\s+|"
                       r"mening\s+ismim|ismim|ism\s*[:\-–]|men\s+(?=\S)|my\s+name\s+is|i\s*'?\s*a?m\s+(?=\S)|"
                       r"мени(?:нг)?\s+исмим|исмим|мен\s+(?=\S))\s*[:,\-–—]?\s*")
NAME_TAIL = re.compile(r"(?i)\s+(?:bo['ʻʼ’]?laman|буламан|бўламан)\s*$")
NOT_NAME = _set((
    "зачем", "почему", "для", "чего", "что", "как", "какой", "какая", "какие", "сколько", "где", "когда", "кто", "нет",
    "да", "не", "хочу", "можно", "давайте", "повторите", "вопрос", "работа", "работу", "вакансия", "зарплата", "имя",
    "фамилия", "вас", "вам", "мне", "мы", "вы", "это", "хорошо", "ладно", "спасибо", "привет", "здравствуйте",
    "nega", "nima", "nimaga", "qanday", "qancha", "qayerda", "qachon", "kim", "ha", "yo'q", "yoq", "ish", "ishga",
    "maosh", "savol", "mumkinmi", "kerak", "ism", "familiya", "siz", "sizga", "menga", "biz", "uchun", "rahmat",
    "salom", "yaxshi", "mayli", "xo'p", "нима", "нега", "қанча", "ҳа", "йўқ", "иш", "hello", "ok", "okay", "what",
    "why", "how", "yes", "no", "job"))


def without_polite(text: str) -> str:
    """The message without the greetings and fillers in front («Salom, men …», «Здравствуйте, меня зовут …»)."""
    rest = " ".join(str(text or "").split())[:200]
    while True:
        m = re.match(r"^([^\W\d_]+)[\s,!.]*", rest)
        if not m or _squash(fold(m.group(1))) not in POLITE or m.end() >= len(rest):
            return rest
        rest = rest[m.end():]


def name(text: str) -> Tuple[str, str]:
    """(the name, the rest of the message) when the message gives a name — the lead-in ("меня зовут", "ismim") and
    a closing "boʻlaman" taken off, up to the first comma, "!", "?" or ";" — else ("", the whole text). Code only, so a
    person's name never has to reach the model; a question ("Зачем вам моё имя?") or a word that is no name is no
    name."""
    raw = " ".join(str(text or "").split())[:200]
    rest = without_polite(raw)                                  # "Здравствуйте! Меня зовут …", "Salom, men …"
    lead = NAME_LEAD.match(rest)
    if lead:
        rest = rest[lead.end():]
    parts = re.split(r"\s*(?:[,!?;\n]|\.\s)\s*", rest, maxsplit=1)
    who = NAME_TAIL.sub("", parts[0]).strip(" .-–—")
    after = parts[1].strip() if len(parts) > 1 else ""
    words = who.split()
    if not 1 <= len(words) <= 4 or any(_squash(fold(w)) in NOT_NAME for w in words) or yes(who) or no(who):
        return "", raw
    return who, after


def _norm(text: str) -> List[str]:
    return [w.replace("'", "") for w in WORD.findall(fold(str(text or "")[:300]))]


def which(text: str, titles: Sequence[str]) -> Optional[int]:
    """Which of the listed vacancies a reply names, by its number in the list ("2", "№2") or by its name or a part of it,
    in any case ("sotuvchi", "Kassir-konsultant", "sotuvchiga"); None when it names none or more than one."""
    m = NUMBER.match(fold(str(text or "")))
    if m and 1 <= int(m.group(1)) <= len(titles):
        return int(m.group(1)) - 1
    said = _norm(text)
    names = [_norm(t) for t in titles]
    if not said:
        return None
    phrase = " ".join(said)
    for hits in ([i for i, n in enumerate(names) if n and len(phrase) >= 3 and phrase in " ".join(n)],
                 [i for i, n in enumerate(names) if n and " ".join(n) in phrase]):
        if len(hits) == 1:
            return hits[0]

    def close(w: str, t: str) -> bool:
        return w == t or (len(t) >= 4 and w.startswith(t)) or (len(w) >= 4 and t.startswith(w))
    hits = {i for i, n in enumerate(names) for w in said if len(w) >= 3 for t in n if len(t) >= 3 and close(w, t)}
    return hits.pop() if len(hits) == 1 else None


# ------------------------------------------------------------------ another day for the interview (01.12)
# The live chat of 01.12: «ertaga borsam boʻladimi indinga vaqtim yoʻqdi» (invited for the day after tomorrow) was
# answered «vaqtni suhbatda kelishamiz», and «Ertaga qulay» with «xop,» — HR never knew. What day and time a person asks
# for is read here, by code, on the company's clock (never by a model): «ertaga», «indinga», «payshanba», «3-dekabr»,
# «03.12», «soat 11», «11:30», and the same in Cyrillic Uzbek and in Russian. Every text is read in Latin letters
# (Cyrillic transliterated), so one list holds both alphabets of Uzbek; Russian words are listed as they transliterate.

_DAYS = ((r"bugun\w*|segodnya", 0), (r"indin\w*|poslezavtra\w*", 2), (r"ertag\w*|zavtra\w*", 1))
_WEEKDAYS = ((r"dushanba\w*|ponedelnik\w*", 0), (r"seshanba\w*|vtornik\w*", 1), (r"chorshanba\w*|sred[auy]\b", 2),
             (r"payshanba\w*|chetverg\w*", 3), (r"juma\w*|pyatnits\w*", 4), (r"shanba\w*|subbot\w*", 5),
             (r"yakshanba\w*|voskresen\w*", 6))
_MONTHS = r"yanvar|fevral|mart|aprel|maya?|iyun|iyul|avgust|senty?abr|okty?abr|noyabr|dekabr"
_MONTH_NO = (("yan", 1), ("fev", 2), ("mar", 3), ("apr", 4), ("may", 5), ("iyun", 6), ("iyul", 7), ("avg", 8),
             ("sen", 9), ("okt", 10), ("noy", 11), ("dek", 12))
_DATE = re.compile(r"(?<!\d)(\d{1,2})\s*[-–]?\s*(?:inchi\s+|chi\s+)?(" + _MONTHS + r")\w*")
_DATE_NUM = re.compile(r"(?<![\d:])(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?(?![\d:])")
_CLOCK = re.compile(r"(?<![\d./])(\d{1,2}):(\d{2})(?!\d)")
_HOUR = re.compile(r"(?:\bsoat\s*|\bv\s+|\bk\s+)(\d{1,2})(?![\d./:-])|(?<![\d.:/-])(\d{1,2})\s*-?\s*(?:da|larda|chas\w*)\b")
_CLAUSE = re.compile(r"[,;!?\n]+|(?<!\d)\.+|\.+(?!\d)|\s(?:lekin|ammo|biroq|no|a|faqat|chunki)\s")
_NEG = re.compile(r"\byo'?[qk](?!i\b)\w*|\byo\b|\bemas\w*|qulaymas\w*|qulaymad\w*|bo'?lmay\w*|bo'?lmas\w*|\w+olmay\w*|"
                  r"\w+olmas\w*|\bband\b|\bbandman\w*|\bzanyat\w*|\bne\b|\bnet\b|\bnikak\w*|neudob\w*")
_COME = re.compile(r"\b(?:kel|bor|chiq)\w*|\bpri(?:du|dti|yti|eh|ed|hod)\w*|\bpodoyd\w*|\bpodyed\w*|\bsmog\w*|"
                   r"\bmog\w*|\bva[qk]tim\s+bor|\bbo'?shman|\bsvoboden\w*|\bsvobodna|\bqulay\b|\bqulay(?:dir|roq)\b|"
                   r"\budobn\w*|\bpodhod\w*|\bmumkin\w*|\bmojno")
_MOVE = re.compile(r"boshqa\s+(?:kun|vaqt|payt)|drug(?:oy|oe|ogo)\s+(?:den|dn|vrem)|peren[eo]s\w*|ko'?chir\w*|"
                   r"qulay\s+emas|qulaymas|qulaymad|neudob\w*|ne\s+udob\w*|ne\s+smog\w*|ne\s+poluchit\w*|"
                   r"va[qk]tim\s+yo'?[qk]|vremeni\s+net|ne\s+mogu\s+pri\w*|"
                   r"(?:kel|bor)(?:sam|sak)\s+(?:bo'?ladimi|mumkinmi|bo'?lar)|mojno\s+(?:li\s+)?(?:pri|pod|v\s+drug|zavtra|"
                   r"poslezavtra|perenes)\w*")
_CAN = re.compile(r"^(?:ha\s+|xo'?p\s+|mayli\s+|da\s+|ok\s+|ladno\s+|xorosho\s+)?(?:bo'?ladi|kelaman|boraman|chiqaman|"
                  r"kela\s+olaman|bora\s+olaman|pridu|smogu|poluchitsya|podoydu|podyedu|budu)\b")


def _latin(text: str) -> str:
    from .ovoz import CYR_LAT
    return "".join(CYR_LAT.get(c, c) for c in fold(str(text or "")[:500]))


@dataclass
class When:
    """What a message says about the interview's day: the days asked for (in order), the days refused, a time."""
    wanted: List[date] = field(default_factory=list)
    refused: List[date] = field(default_factory=list)
    at: Optional[time] = None
    negative: bool = False                      # a «no / not convenient» anywhere in it


def _next_weekday(today: date, wd: int) -> date:
    gap = (wd - today.weekday()) % 7
    return today + timedelta(days=gap or 7)


def _on(today: date, month: int, day_no: int) -> Optional[date]:
    try:
        d = date(today.year, month, day_no)
        return date(today.year + 1, month, day_no) if d < today - timedelta(days=31) else d
    except ValueError:
        return None


def _mentions(text: str, today: date) -> List[Tuple[int, date]]:
    """(position, day) of every day the text names, in order."""
    found: List[Tuple[int, date]] = []
    taken: List[Tuple[int, int]] = []

    def free(s: int, e: int) -> bool:
        return not any(s < te and ts < e for ts, te in taken)
    for m in _DATE.finditer(text):
        month = next((n for k, n in _MONTH_NO if m.group(2).startswith(k)), 0)
        d = _on(today, month, int(m.group(1))) if month else None
        if d is not None:
            found.append((m.start(), d))
            taken.append(m.span())
    for m in _DATE_NUM.finditer(text):
        if free(*m.span()) and 1 <= int(m.group(2)) <= 12:
            d = _on(today, int(m.group(2)), int(m.group(1)))
            if d is not None:
                found.append((m.start(), d))
                taken.append(m.span())
    for words, gap in _DAYS:
        for m in re.finditer(r"(?<!\w)(?:" + words + r")", text):
            if free(*m.span()):
                found.append((m.start(), today + timedelta(days=gap)))
                taken.append(m.span())
    for words, wd in _WEEKDAYS:
        for m in re.finditer(r"(?<!\w)(?:" + words + r")", text):
            if free(*m.span()):
                found.append((m.start(), _next_weekday(today, wd)))
                taken.append(m.span())
    return sorted(found)


def _time_of(text: str) -> Optional[time]:
    """A time of day said in the message: «11:30», «soat 11», «в 15», «11da» (an hour under 7 is the afternoon: nobody
    is interviewed at 3 at night). «3.12» is a date, never a time."""
    for m in _CLOCK.finditer(text):
        h, mi = int(m.group(1)), int(m.group(2))
        if h <= 23 and mi <= 59:
            return time(h + 12 if h < 7 else h, mi)
    for m in _HOUR.finditer(text):
        h = int(m.group(1) or m.group(2))
        if re.match(r"\s*[-–]?\s*(?:inchi\s+|chi\s+)?(?:" + _MONTHS + r")", text[m.end():m.end() + 14]):
            continue                                        # «3 dekabrda» is a date
        if 1 <= h <= 23:
            return time(h + 12 if h < 7 else h, 0)
    return None


def when(text: str, today: date) -> When:
    """The days a message asks for and the days it refuses, read clause by clause: «ertaga borsam boʻladimi indinga
    vaqtim yoʻqdi» wants tomorrow and refuses the day after; «не могу послезавтра, можно завтра» the same. A day in a
    clause with a «no» («yoʻq», «emas», «qulaymas», «band», «не», «нет», «никак») is refused, any other is asked for."""
    lat = _latin(text)
    out = When(at=_time_of(lat), negative=bool(_NEG.search(lat)))
    for part in _CLAUSE.split(lat):
        days = _mentions(part, today)
        for i, (pos, d) in enumerate(days):
            start = 0 if i == 0 else pos
            end = days[i + 1][0] if i + 1 < len(days) else len(part)
            (out.refused if _NEG.search(part[start:end]) else out.wanted).append(d)
    out.wanted = [d for d in dict.fromkeys(out.wanted) if d >= today and d not in out.refused]
    return out


# Before any invitation, «Dushanbadan chiqa olaman» is when they can START WORK, not an interview day: only coming or
# being free counts then (never «chiqaman»).
_FREE = re.compile(r"\b(?:kel|bor)(?:aman|sam|sak|ib|a\s+olaman)\w*|\bva[qk]tim\s+bor|\bbo'?shman|\bsvoboden\w*|\bsvobodna|"
                   r"\bqulay\b|\bqulay(?:dir|roq)\b|\budobn\w*|\bpri(?:du|dti|yti|eh|ed)\w*|\bpodoyd\w*|\bsmogu\b|"
                   r"\bsuhbat\w*|\bsobesedov\w*|\bintervyu\w*")


def moving(text: str, today: date, strict: bool = False) -> bool:
    """Whether a message asks for another day or time of the interview: «boshqa kun», «qulay emas», «перенести»,
    «ertaga borsam boʻladimi», «можно завтра?», «indinga vaqtim yoʻq», «не смогу прийти» — or a day named with a «no»,
    or with coming («kelsam», «приду», «qulay»). «Ertaga suhbat boʻladimi?» (is it tomorrow?) is no move. `strict`
    (nobody was invited yet): coming or being free only, never «chiqa olaman» (the day they can start work)."""
    lat = _latin(text)
    if _MOVE.search(lat):
        return True
    return bool(_mentions(lat, today)) and bool(_NEG.search(lat) or (_FREE if strict else _COME).search(lat))


def can_come(text: str) -> bool:
    """«Boʻladi, kelaman», «ладно, приду»: they can come at the time they were invited after all."""
    lat = " ".join(re.sub(r"[^\w' ]", " ", _latin(text)).split())
    return bool(_CAN.search(lat)) and not _NEG.search(lat)


def refusing(text: str) -> bool:
    """A «no / it does not suit me» about the time: «yoʻq», «qulaymas», «yo qulaymad», «никак», «нет, не смогу»."""
    return bool(_NEG.search(_latin(text)))


# ------------------------------------------------------------------ Uzbek Latin → Cyrillic (the person's alphabet)

_TICKS = "ʻʼ'‘’`"
_LAT2CYR_PAIRS = (("sh", "ш"), ("ch", "ч"), ("yo", "ё"), ("yu", "ю"), ("ya", "я"), ("ye", "е"))
_LAT2CYR = dict(zip("abdfghijklmnopqrstuvxyz", "абдфгҳижклмнопқрстувхйз"))
_KEEP_WORD = re.compile(r"(?:https?://|www\.|@|/|#)|\d|c(?!h)|w")
_WORD_LAT = re.compile(r"(?:https?://\S+|www\.\S+|[@/#]\S+|[A-Za-z0-9][A-Za-z0-9" + _TICKS + r"]*)")


def _word_to_cyrillic(word: str) -> str:
    if _KEEP_WORD.search(word if word.isupper() else word.lower()) or (word.isupper() and len(word) > 1):
        return word                                          # HR, IT, Windows, a link, @name, /stop, a number
    low = word.lower()
    out, i = [], 0
    while i < len(low):
        two = low[i:i + 2]
        if low[i] in "og" and i + 1 < len(low) and low[i + 1] in _TICKS:
            out.append("ў" if low[i] == "o" else "ғ")
            i += 2
            continue
        if two == "yo" and i + 2 < len(low) and low[i + 2] in _TICKS:
            out.append("й")                                  # yoʻq → йўқ: the «oʻ» is its own letter
            i += 1
            continue
        pair = next((c for p, c in _LAT2CYR_PAIRS if two == p), None)
        if pair is not None:
            out.append(pair)
            i += 2
            continue
        ch = low[i]
        if ch == "e":
            out.append("э" if i == 0 else "е")
        elif ch in _TICKS:
            out.append("ъ")
        else:
            out.append(_LAT2CYR.get(ch, ch))
        i += 1
    text = "".join(out)
    return text[:1].upper() + text[1:] if word[:1].isupper() else text


def to_cyrillic(text: str) -> str:
    """Uzbek written in Latin letters, in Cyrillic (a person who writes «ўзбекча» reads every line so, the program's own
    words too: Jasur 28.11 got the interview's questions in Latin). Links, @names, commands, numbers, words in capitals
    (HR, IT) and words with c or w (Windows) stay as they are."""
    return _WORD_LAT.sub(lambda m: _word_to_cyrillic(m.group(0)), str(text or ""))
