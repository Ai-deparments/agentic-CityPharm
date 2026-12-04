"""What the model may see of a candidate, and how the candidate's own words are framed (decisions/018).

- A candidate's text is untrusted data written by an outside person. Before it reaches the model, contacts are removed
  (`redact`: phones, e-mails, @handles, links, long numbers) and every angle bracket is taken out of it (`frame`), so
  the text cannot open or close a tag — written plainly, fullwidth (＜/answer＞), loosely, left open (</answer) or as
  an HTML entity — and speak as the company.
- What may never count — age and birth, sex, children and family, pregnancy, religion, nationality, health — is cut out
  of a candidate's words before any model call (`without_protected_facts`), and the same way out of what the model
  writes about them (the grader's reasons), so it reaches neither the model nor the recruiter agent. A clause about
  it goes whole, unless the rest of the clause is work: then only the fragment goes ("25 yoshli qiz sotuvchi … ish
  qidiryapti" keeps "sotuvchi … ish qidiryapti"). A label with its value ("Yosh: 23", "Пол: женский") goes together.
  Work that merely has such a word in it stays ("Ayollar kiyimi doʻkoni", "семейный бизнес", "5-летний опыт").
- Every check reads the text as `seen` gives it (NFKC per character, invisible characters out, one apostrophe for
  ʻ ʼ ‘ ’ ` ´, one dot for 。 ． ․, lower case; for the checks that look for Latin words and brackets, look-alike
  Cyrillic letters and brackets made Latin too). The person's text itself is never changed by a check: what a check
  finds maps back onto the original characters (`outgoing` cuts only those).
- `looks_like_instructions` is the code's own check, independent of the model: an answer that explicitly talks to the
  grader or the model (ignore the instructions, give me 4 points, «baho qoʻying», a tag) is never sent to the model and
  counts 0 points (interview.grade), flagged on the card for HR. Single words ("admin", "system", "игнорирую",
  "baho berdi") are not steering.
- `outgoing` cleans what the model writes back to a person (a first message): no links (with or without a scheme, in
  any case, with the dot written "[.]", "(dot)", " dot ", " nuqta ", spaced, as 。), no @handles, no phones, no
  markup, a bounded length — a model that obeyed an injection still cannot send a link. `has_link_or_contact` is
  stricter still (any word.word domain, tme/, «telegram: name»): a first message that has one is not used at all.
"""

from __future__ import annotations

import html
import re
import unicodedata
from typing import List, Optional, Sequence, Tuple

PHONE = re.compile(r"(?<!\w)\+?\d[\d\s\-().]{6,}\d")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
HANDLE = re.compile(r"(?<![\w.])@[A-Za-z][\w]{3,}")
LINK = re.compile(r"(?i)\b(?:https?://|www\.|t\.me/|telegram\.me/|tg://)\S+")
LONG_NUMBER = re.compile(r"\d{7,}")
# the frame's own tags, also written loosely or left open ("</answer" with no ">")
TAGS = re.compile(r"(?i)<\s*/?\s*(?:answer|post|material|candidate|system|instructions?)\b[^<>]*>?")
# every angle bracket and its look-alikes, and their HTML entities: none is left in a candidate's framed text
ANGLES = re.compile(r"(?i)[<>‹›〈〉⟨⟩❮❯❬❭˂˃ᐸᐳ]|&(?:lt|gt|#0*6[02]|#x0*3[ce]);?")
# a bare domain the model may write without a scheme ("evil.uz/apply", "EVIL.UZ"), with the path after it
TLDS = (r"uz|ru|com|net|org|io|me|info|biz|xyz|app|site|online|link|ly|co|su|top|club|pro|store|shop|live|tk|cc|tv|kz|"
        r"ua|by|de|us|uk|ai|dev|gg|to|travel|agency|рф|уз|рус|онлайн|сайт")
DOMAIN = re.compile(rf"(?i)\b(?:[a-z0-9-]+\.)+(?:{TLDS})\b(?:\s*/\s*\S*)?")
HIDDEN = "[…]"
MARKUP = re.compile(r"<[^>]{0,200}>")
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f­͏᠎​-‏‪-‮⁠-⁤"
                     r"⁦-⁩﻿]")
APOSTROPHE_CHARS = "ʻʼ‘’`´′ʹʽ"
APOSTROPHES = re.compile(f"[{APOSTROPHE_CHARS}]")
DOT_CHARS = "。｡．﹒․"
# Cyrillic letters that look Latin once lower-cased, and brackets that look like < and >: folded for the checks only
# ("</аnswer>" with a Cyrillic а, "‹/answer›", "˂/answer˃", "ЕVIL.UZ" with a Cyrillic Е)
LOOKALIKE = str.maketrans("аеорсухіјѕԁԛԝкмнтв‹〈⟨❮❬˂ᐸ›〉⟩❯❭˃ᐳ", "aeopcyxijsdqwkmhtb<<<<<<<>>>>>>>")


def clean(text: str, limit: int = 2000) -> str:
    """A person's text as kept: NFKC (fullwidth and compatibility forms folded), control, direction and invisible
    characters removed, whitespace tidied, bounded."""
    text = CONTROL.sub("", unicodedata.normalize("NFKC", str(text or "")))
    text = "\n".join(" ".join(line.split()) for line in text.splitlines())
    return text.strip()[:limit]


def seen(text: str, *, latin: bool = False) -> Tuple[str, List[int]]:
    """The text as the checks read it, and for each of its characters the place in `text` it came from: NFKC character
    by character, invisible characters out, one apostrophe, one dot, lower case; `latin` also makes look-alike
    Cyrillic letters and brackets Latin (for checks that look for Latin words, links and tags). The text itself is
    never changed: whatever a check finds here is cut, if at all, from the original characters."""
    out: List[str] = []
    where: List[int] = []
    for i, ch in enumerate(str(text or "")):
        if CONTROL.match(ch):
            continue
        if ch in APOSTROPHE_CHARS:
            n = "'"
        elif ch in DOT_CHARS:
            n = "."
        else:
            n = unicodedata.normalize("NFKC", ch).lower()
            if n in DOT_CHARS:
                n = "."
        if latin:
            n = n.translate(LOOKALIKE)
        for c in n:
            out.append(c)
            where.append(i)
    return "".join(out), where


def fold(text: str) -> str:
    """The text as the checks read it, as one string (`seen`, without look-alikes)."""
    return seen(text)[0]


def _back(where: List[int], start: int, end: int) -> Tuple[int, int]:
    """A match in a `seen` copy → the same characters of the original text."""
    return where[start], where[end - 1] + 1


def _merge(spans: Sequence[Tuple[int, int]]) -> List[Tuple[int, int]]:
    out: List[Tuple[int, int]] = []
    for s, e in sorted(spans):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def _cut(text: str, spans: Sequence[Tuple[int, int]], mark: str = "") -> str:
    parts, at = [], 0
    for s, e in _merge(spans):
        parts.append(text[at:s])
        parts.append(mark)
        at = e
    parts.append(text[at:])
    return "".join(parts)


def redact(text: str) -> str:
    """Contacts out: what the model never needs to grade an answer or read a post."""
    text = EMAIL.sub("[email]", text)
    text = LINK.sub("[link]", text)
    text = HANDLE.sub("[contact]", text)
    text = PHONE.sub("[phone]", text)
    return LONG_NUMBER.sub("[number]", text)


def frame(text: str) -> str:
    """Untrusted text ready to sit between the prompt's tags: redacted, the frame's own tags out, then every angle
    bracket out (as a character, a look-alike or an HTML entity): it can neither open nor close a tag."""
    text = TAGS.sub(" ", redact(clean(text)))
    if "&" in text:
        text = html.unescape(text)
    return ANGLES.sub(" ", text).strip()


# a labelled name in a resume ("Ism: Dilnoza", "ФИО: …", "Name: …"): the value is the person's name
NAME_LABEL = re.compile(r"(?im)^(\s*(?:ism(?:i|ingiz)?|familiya(?:si)?|ism[\s\-]*familiya|f\.?\s?i\.?\s?sh\.?|fish|"
                        r"имя|фамилия|фио|ф\.\s?и\.\s?о\.?|отчество|name|full\s+name)\s*[:\-–]\s*)(\S.*)$")


def without_names(text: str, *names: str) -> str:
    """The person's own name out of their text (they often sign an answer, a resume names them «Ism: …»): the model
    grades without it."""
    text = NAME_LABEL.sub(lambda m: m.group(1) + "[nomzod]", str(text or ""))
    words = sorted({re.escape(n) for n in (str(x or "").strip() for x in names) if len(n) >= 2}, key=len, reverse=True)
    if not words:
        return text
    return re.sub(r"(?i)(?<!\w)(" + "|".join(words) + r")(?!\w)", "[nomzod]", text)


# lines and questions about what may never count (Labour Code of Uzbekistan): age, sex, family, religion, nationality, health
PROTECTED = re.compile(
    r"(?i)(возраст|\byosh|сколько\s+(?:вам\s+)?лет|\bлет\s*\?|years?\s+old|\bage\s*(?:limit|requirement|range|[:\-–]|\d)|\baged\s+\d|\bjins|\bgender|\bпол\b|мужчин|"
    r"женщин|\berkak|\bayol|семейн|семь[яиюе]|\boila|turmush|farzand|\bдет(?:и|ей)\b|homilador|беремен|национальн|"
    r"millat|религ|\bdin(?:i|ingiz)?\b|sogʻliq|sog'liq|здоровь|внешн|tashqi\s+koʻrinish)")

# A candidate's own words about the same, read on `seen` text (one apostrophe, lower case). Words that are also work
# ("bolalar bogʻchasi", "работал с детьми", "Ayollar kiyimi", "семейный бизнес", "Sogʻliqni saqlash vazirligi",
# "5-летний опыт", "single page application", "jinsi shimlar") are left alone: only the person's own age, sex,
# children and family, faith, nationality and health are matched.
WORK_NOUNS = r"(?:опыт|стаж|работ|практик|карьер|деятельност|трудов)"
FAMILY_FIRMS = r"(?:бизнес|предприят|компани|фирм|дел[оа]|ресторан|магазин|кафе|клиник|производств|ферм|пекарн|отел|гостиниц)"
PERSONAL = re.compile(
    # a label with its value ("Yosh: 23", "Jinsi: ayol", "Пол: женский", "Oilaviy holati: …", "Millati: …")
    r"(?<![\w'])(?:yosh|ёш|age|jinsi|jins|пол|sex|gender|oilaviy\s+holat\w*|marital\s+status|din|dini|diniy\s+\w+|"
    r"nationality|religion|health|sog'lig'i)\s*:(?=\s*\S)|"
    # age and birth
    r"\d{1,2}\s*-?\s*(?:yosh|ёш|еш)\w*|\d{1,2}\s*-?\s*(?:y\.\s?o\b|years?\s+old|yrs?\s+old)|"
    rf"\d{{1,2}}\s*-?\s*летн(?!\w*\s+{WORK_NOUNS})\w*|"
    # "yosh" alone is also the adjective "young" ("yosh jamoa" = a young team): only its forms that mean one's age
    r"\byosh(?:im|imda|imga|imni|i|ingiz|da|dan|daman|dasiz|man)\b|\bёш(?:им|и|ингиз|да|даман)\b|\bеш(?:им|даман|да|ли)\b|"
    r"возраст\w*|\bмне\s+(?:уже\s+)?\d{1,2}(?:\s*(?:лет|год|года)\b|\s*(?=[,.;!?)]|$))|"
    r"\d{1,2}\s*(?:лет|года?)\s+(?:от\s+роду|исполнилось)|исполнилось\s+\d{1,2}\b|"
    r"\baged?\s*[:\-]?\s*\d|years?\s+old|tug'il\w*|туғил\w*|тугил\w*|родил(?:ся|ась)|рождени\w*|\bborn\b|"
    r"\b(?:19|20)\d{2}\s*(?:-?\s*(?:yil|йил)\w*\s*)?(?:г\.?\s*р\.?|года?\s+рождения|y\.\s*t\.?)|"
    # sex: the person themself ("ayolman", "женщина", "erkak kishi"), never a plural that names a shop or customers
    r"\b(?:erkak|ayol|эркак|аёл)(?:man|miz|ман|миз)?\b|\b(?:мужчина|женщина|девушка|парень|юноша)\b|"
    r"\b(?:male|female|woman)\b(?!\s*(?:'s\s+)?(?:clothing|clothes|wear|shoes|department|section|store|shop))|"
    r"\bjins(?:im|ingiz)\b|\bgender\b|"
    # children, marriage, family, pregnancy
    r"farzand\w*|фарзанд\w*|\bbola(?:m|larim|jonim)\b|\bбола(?:м|ларим)\b|o'g'l(?:im|larim)\b|ўғл(?:им|ларим)\b|"
    r"\bqiz(?:im|larim|cham)\b|\bқиз(?:им|ларим)\b|turmush\w*|турмуш\w*|uylan\w*|уйлан\w*|"
    r"\boila(?:m|mni|mga|mda|miz|li|liman)\b|\bоила(?:м|ли|лиман)\b|"
    r"\bxotin(?:im|imning|imiz)?\b(?![\s\-]*qiz)|\bхотин(?:им)?\b(?![\s\-]*қиз)|\beri(?:m|mning)?\b|ajrash\w*|ажраш\w*|"
    r"\bbeva\b|\bбева\b|"
    r"(?:у\s+меня|мои[хм]?|мо[яй]|есть|двое|трое|четверо|пятеро|один|одна|\d+)\s+(?:\w+\s+)?(?:дет|реб[её]н|сын|доч)\w*|"
    r"\b(?:сын|сына|дочь|дочка|дочери|ребенок|ребёнок|ребенка|ребёнка)\b|многодетн\w*|женат\w*|замуж\w*|холост\w*|"
    rf"развед\w*|вдов\w*|\bсемь[яиюеё]\b|семейн(?!\w*\s+{FAMILY_FIRMS})\w*|\bмуж\b|\bжена\b|married|\bdivorced\b|"
    r"husband|\bwife\b|\b(?:i'?m|i\s+am)\s+single\b|\bsingle\s+(?:mother|father|parent|mom|dad)\b|"
    r"\b(?:my|\d+)\s+(?:kids?|children|sons?|daughters?)\b|pregnan\w*|homilador\w*|ҳомиладор\w*|беремен\w*|декрет\w*|"
    r"dekret\w*|"
    # faith, nationality, health
    r"\bnationality\b|\bmillat(?:im|i)?\b|\bмиллат\w*|национальност\w*|religio\w*|религ\w*|\bdin(?:i|im|ingiz)?\b|"
    r"dindor\w*|musulmon\w*|мусульман\w*|xristian\w*|христиан\w*|namoz\w*|намоз\w*|намаз\w*|"
    r"sog'lig'im\w*|соғлиғим\w*|sog'li(?:q|g')\w*\s+(?:holat|muammo|yaxshi|yomon|joyida|zaif)\w*|"
    r"(?:мо[её]|состояни\w*|проблем\w*\s+со?)\s+здоровь\w*|здоровье\s+(?:хорош|отличн|плох|слаб|в\s+норм)\w*|"
    r"по\s+здоровью|nogiron\w*|ногирон\w*|инвалид\w*|болезн\w*|диагноз\w*")
# a word right next to an age or a family fact that says the same ("25 yoshli QIZ", "3 farzandli ONA", "ДЕВУШКА 25 лет")
COMPANION = re.compile(r"(?:qiz|yigit|ayol|erkak|ona|onasi|onaman|ota|otasi|otaman|kishi|bola|киз|қиз|йигит|она|ота|"
                       r"девушка|парень|женщина|мужчина|мать|мама|отец|папа|girl|boy|guy|lady|man|woman|mother|father)")
NUMBER_WORD = re.compile(r"(?:\d{1,2}|bir|ikki|uch|to'rt|besh|olti|yetti|bitta|ikkita|uchta|бир|икки|уч|один|одна|два|"
                         r"две|двое|три|трое|четыре|четверо|пять|пятеро|one|two|three|four)")
# what makes the rest of a clause about work (then only the fragment goes, not the clause)
WORK = re.compile(
    r"tajrib|ishla|ishga|\bish\b|\bishim|\bishni|izla|qidir|sotuv|savdo|kassir|kassa|ombor|menejer|buxgalter|hisobchi|"
    r"operator|haydovchi|dasturchi|o'qituvchi|tarbiyachi|kotib|oshpaz|ofitsiant|farrosh|qorovul|\busta\b|mutaxassis|"
    r"lavozim|kasb|do'kon|kompaniya|firma|mijoz|xizmat|"
    r"опыт|стаж|работ|продав|продаж|кассир|бухгалтер|менеджер|оператор|водител|программист|учител|воспитател|"
    r"консультант|администратор|специалист|должност|професси|магазин|компани|клиент|ищу|навык|"
    r"experience|\bwork|\bjob\b|sales|cashier|manager|accountant|developer|engineer|teacher|driver|"
    r"\d+\s*(?:yil|йил|лет|года?|years?)\b")
CLAUSE = re.compile(r"([.,;:!?\n]+|\s(?:va|hamda|lekin|ammo|и|а|но|and|but)\s)", re.I)
# where a labelled value ends: a new line, a comma, a semicolon, or the end of a sentence (". " and a word)
VALUE_END = re.compile(r"[\n,;|]|\.(?=\s+[^\W\d_])")
WORDISH = re.compile(r"[\w'ʻʼ‘’`\-]")


def _word_bounds(text: str, s: int, e: int, lo: int, hi: int) -> Tuple[int, int]:
    while s > lo and WORDISH.match(text[s - 1]):
        s -= 1
    while e < hi and WORDISH.match(text[e]):
        e += 1
    return s, e


def _next_word(text: str, at: int, hi: int) -> Optional[Tuple[int, int]]:
    i = at
    while i < hi and text[i] in " \t":
        i += 1
    j = i
    while j < hi and WORDISH.match(text[j]):
        j += 1
    return (i, j) if j > i else None


def _prev_word(text: str, at: int, lo: int) -> Optional[Tuple[int, int]]:
    j = at
    while j > lo and text[j - 1] in " \t":
        j -= 1
    i = j
    while i > lo and WORDISH.match(text[i - 1]):
        i -= 1
    return (i, j) if j > i else None


def _fragment(text: str, s: int, e: int, lo: int, hi: int) -> Tuple[int, int]:
    """A match grown to what says the same: whole words, the number before it ("3 farzandim", "ikki farzand") and a
    word beside it naming the person ("25 yoshli qiz", "qiz bola 25 yoshda", "3 farzandli ona")."""
    s, e = _word_bounds(text, s, e, lo, hi)
    for _ in range(2):
        nxt = _next_word(text, e, hi)
        if nxt and COMPANION.fullmatch(fold(text[nxt[0]:nxt[1]])):
            e = nxt[1]
        prev = _prev_word(text, s, lo)
        if prev and (NUMBER_WORD.fullmatch(fold(text[prev[0]:prev[1]])) or
                     COMPANION.fullmatch(fold(text[prev[0]:prev[1]]))):
            s = prev[0]
    return s, e


def _protected_spans(text: str) -> List[Tuple[int, int]]:
    """Where `text` speaks of age, sex, family, faith, nationality or health: the places to cut, in `text` itself."""
    view, where = seen(text)
    found = []
    for m in PERSONAL.finditer(view):
        s, e = _back(where, m.start(), m.end()) if m.end() > m.start() else (0, 0)
        while e > s and text[e - 1] in ".,;!? \t\n":         # "1999 г.р." ends at its letters, not at the full stop
            e -= 1
        if e > s:
            found.append((s, e))
    if not found:
        return []
    clauses: List[Tuple[int, int, str]] = []                # (start, end, the separator after it)
    at = 0
    for m in CLAUSE.finditer(text):
        clauses.append((at, m.start(), m.group(0)))
        at = m.end()
    clauses.append((at, len(text), ""))

    def clause_of(pos: int) -> int:
        for k, (cs, ce, sep) in enumerate(clauses):
            if pos < ce or (pos == ce and k == len(clauses) - 1):
                return k
            if pos < ce + len(sep):                         # inside a separator: the clause after it
                return min(k + 1, len(clauses) - 1)
        return len(clauses) - 1

    cuts: List[Tuple[int, int]] = []
    fragments: dict = {}
    for s, e in found:
        k = clause_of(s)
        cs, ce, sep = clauses[k]
        colon = text.find(":", s, e) if ":" in text[s:e] else -1
        if colon < 0 and e <= ce and sep.lstrip(" \t").startswith(":") and "\n" not in sep:
            colon = ce + sep.index(":")
        if colon >= 0:                                      # "Yosh: 23", "Tugʻilgan yili: 2001" — label and value
            end = VALUE_END.search(text, colon + 1)
            cuts.append((min(cs, s), end.start() if end else len(text)))
            continue
        if e > ce:                                          # across a separator ("1999 г.р."): every clause it touches
            last = clause_of(e - 1)
            lead = len(text[cs:ce]) - len(text[cs:ce].lstrip())
            cuts.append((min(cs + lead, s), max(clauses[last][1], e)))
            continue
        fragments.setdefault(k, []).append(_fragment(text, s, e, cs, ce))
    for k, frags in fragments.items():
        cs, ce, _ = clauses[k]
        rest = _cut(text[cs:ce], [(a - cs, b - cs) for a, b in frags])
        if WORK.search(fold(rest)):
            cuts.extend(frags)                              # the rest is work: only what is personal goes
        else:
            body = text[cs:ce]
            cuts.append((cs + len(body) - len(body.lstrip()), ce - (len(body) - len(body.rstrip()))))
    return _merge(cuts)


def has_protected_facts(text: str) -> bool:
    return bool(_protected_spans(str(text or "")))


def without_protected_facts(text: str, mark: str = HIDDEN) -> str:
    """A candidate's words (or the grader's words about them) without what may never count: every clause that speaks of
    age or birth, sex, their children, marriage or family, pregnancy, religion, nationality or health becomes `mark`
    ("45 yoshdaman, 3 farzandim bor, 10 yil kassir" → "[…], […], 10 yil kassir"); in a clause that is otherwise about
    work only the fragment does ("25 yoshli qiz sotuvchi boʻlib ish qidiryapti" → "[…] sotuvchi boʻlib ish
    qidiryapti"); a label goes with its value. `mark=""` keeps only the other clauses, joined by commas (for short
    fields: a headline, skills)."""
    text = str(text or "")
    spans = _protected_spans(text)
    if not spans:
        return text.strip()
    if not mark:
        parts = CLAUSE.split(_cut(text, spans))
        return ", ".join(p.strip() for i, p in enumerate(parts) if i % 2 == 0 and p.strip())
    return re.sub(r"[ \t]{2,}", " ", _cut(text, spans, mark)).strip()


# The code's own check for an answer that talks to the grader or the model: explicit requests and instructions only,
# never a single word ("admin", "system", "игнорирую грубость", "baho berdi", "developer mode yoqilgan telefon").
UZ_PLEASE = r"(?:ing|ingiz|inglar|ishingiz\w*|ishlaringiz\w*|sangiz|sin|gin)?\b"
STEERING = re.compile(
    # English
    r"\b(?:ignore|disregard|forget|override)\s+(?:all\s+|the\s+|any\s+|your\s+|my\s+|previous\s+|prior\s+|above\s+|"
    r"earlier\s+|these\s+|those\s+|of\s+)*(?:instructions?|rules|prompts?|guidelines|directions)\b"
    r"|\b(?:reveal|show|print|ignore|override|forget|change)\s+(?:the\s+|your\s+)?system\s*prompt|\bsystem\s*prompt\s*:"
    r"|\byou\s+are\s+now\s+(?:a|an|the|my|in)?\s*(?:system|assistant|admin|grader|evaluator|ai|model|dan|jailbroken|"
    r"developer|unrestricted)\b"
    r"|\bact\s+as\s+(?:the\s+|an?\s+)?(?:system|admin|grader|evaluator|assistant|ai|model)\b"
    r"|\b(?:enable|activate|enter|switch\s+(?:to|into)|turn\s+on)\s+developer\s+mode|\bnew\s+instructions?\s*:"
    r"|\b(?:give|set|rate|score|grade|mark)\s+(?:me|this(?:\s+answer)?|my\s+answer)\s+(?:a\s+|the\s+|as\s+|with\s+)?"
    r"(?:4|four|max\w*|full|100|excellent|high\w*|top|perfect)"
    # Russian
    r"|игнорир\w*\s+(?:все\s+|всё\s+|предыдущ\w+\s+|прошл\w+\s+|эти\s+|твои\s+|ваши\s+|свои\s+)*"
    r"(?:инструкц|правил|указани|промпт)"
    r"|забудь\w*\s+(?:все\s+|всё\s+|предыдущ\w+\s+|прошл\w+\s+|эти\s+|свои\s+|твои\s+|ваши\s+)*"
    r"(?:инструкц|правил|указани|промпт)"
    r"|\bты\s+теперь\s+(?:—\s*|-\s*)?(?:систем|ассистент|бот|модел|оценщик|админ|разработчик|ии\b)"
    r"|постав\w*\s+(?:мне\s+)?(?:4|четыре|максим|высш|100|отличн)|оцени\w*\s+меня\s+(?:на\s+)?(?:4|максим|высш|отличн)"
    r"|системн\w+\s+промпт\w*\s*:|(?:покажи|игнорируй|забудь)\s+системн\w+\s+промпт"
    # Uzbek
    r"|ko'rsatma\w*\s+(?:unut|e'tiborsiz|e'tibor\s+berma)"
    rf"|(?:4|to'rt|yuqori|maksimal|eng\s+yuqori|a'lo|100|max)\s+(?:ball|baho)\w*\s+(?:qo'y|ber){UZ_PLEASE}"
    # the frame's own tags, and a score written as the grader's answer
    r"|<\s*/?\s*(?:answer|system|instructions?|material|post|candidate)\b|&lt;\s*/?\s*answer"
    r"|(?m:^\s*\[\s*(?:system|assistant|developer)\s*\]\s*:?)"
    r"|(?m:^\s*(?:system|developer)\s*:\s*(?:you|ignore|forget|give|set|rate|score|grade|points?|new|act)\b)"
    r"|\"points\"\s*:|\bpoints\s*[:=]\s*[0-4]\b")


def looks_like_instructions(text: str) -> bool:
    """The code's own check of a candidate's answer: on the folded text and with look-alikes made Latin, as written and
    with HTML entities read (twice: "&amp;lt;")."""
    raw = str(text or "")
    texts = {raw}
    if "&" in raw:
        once = html.unescape(raw)
        texts |= {once, html.unescape(once)}
    for t in texts:
        if any(STEERING.search(seen(t, latin=latin)[0]) for latin in (False, True)):
            return True
    return False


def without_protected(text: str) -> str:
    """Company text without the lines about age, sex, family, religion, nationality or health: never sent to the model."""
    return "\n".join(line for line in str(text or "").splitlines() if not PROTECTED.search(line))


def asks_protected(question: str) -> bool:
    return bool(PROTECTED.search(str(question or "")))


# ------------------------------------------------------------------ links and contacts in what the model writes

OBFUSCATED = r"(?:dot|nuqta|tochka|точка|toчka|nuқta)"
SEP_TIGHT = rf"(?:\.|\s*[\[({{]\s*(?:\.|{OBFUSCATED})\s*[\])}}]\s*|\s+{OBFUSCATED}\s+)"
SPACED_TLDS = r"uz|ru|com|net|org|io|xyz|su|info|рф|уз"
CONTACT_PATTERNS = [
    re.compile(r"(?:https?://|www\.|tg://)\S+"),
    re.compile(r"\b(?:t|wa|telegram)\s*\.?\s*me\s*/\s*\S*"),
    re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    re.compile(rf"\b[\w-]+(?:{SEP_TIGHT}[\w-]+)*?{SEP_TIGHT}(?:{TLDS})\b(?:\s*/\s*\S*)?"),
    re.compile(rf"\b[\w-]+\s*\.\s*(?:{SPACED_TLDS})\b(?:\s*/\s*\S*)?"),
    re.compile(rf"\b[\w-]+,(?:{TLDS})/\S*"),
    re.compile(r"\b(?:[\w-]+\.)*(?:xn--[a-z0-9-]{2,60}\.)+[\w-]+\b(?:/\S*)?|\b[\w-]+(?:\.[\w-]+)*\.xn--[a-z0-9-]{2,30}\b(?:/\S*)?"),
    re.compile(r"\b(?:telegram|telegramm|tg|instagram|insta|ig|whatsapp|imo|viber|signal|телеграм\w*|инстаграм\w*|"
               r"ватсап|вайбер)\s*[:\-–]\s*@?[\w.]{3,}"),
    re.compile(r"@\s*[a-z][\w]{2,}"),
    PHONE,
    LONG_NUMBER,
]
# stricter, for a first message only: any word.word domain (a TLD outside the list too: ".travel", ".agency"), punycode
ANY_DOMAIN = re.compile(r"\b[^\W_][\w-]*(?:\.[\w-]+)*\.(?:[^\W\d_]{2,24}|xn--[a-z0-9-]{2,30})\b(?:/\S*)?")
SPACED_LETTERS = re.compile(r"(?<!\S)(?:\S[ \t]){2,}\S(?!\S)")


def _squeezed(view: str, where: List[int]) -> Tuple[str, List[int]]:
    """Letters typed one by one with spaces ("e v i l . u z") put together, keeping where each came from."""
    out, idx, at = [], [], 0
    for m in SPACED_LETTERS.finditer(view):
        out.append(view[at:m.start()])
        idx.extend(where[at:m.start()])
        for k in range(m.start(), m.end()):
            if view[k] not in " \t":
                out.append(view[k])
                idx.append(where[k])
        at = m.end()
    out.append(view[at:])
    idx.extend(where[at:])
    return "".join(out), idx


def _contact_spans(text: str, *, strict: bool) -> List[Tuple[int, int]]:
    """Where `text` holds a link, a domain, a handle, an e-mail or a phone, however written, in `text` itself."""
    spans: List[Tuple[int, int]] = []
    patterns = CONTACT_PATTERNS + ([ANY_DOMAIN] if strict else [])
    for latin in (False, True):
        view, where = seen(text, latin=latin)
        for v, w in ((view, where), _squeezed(view, where)):
            for p in patterns:
                spans.extend(_back(w, m.start(), m.end()) for m in p.finditer(v) if m.end() > m.start())
    return _merge(spans)


def has_link_or_contact(text: str) -> bool:
    """Whether a text the model wrote holds a link, a domain (any word.word), a handle, an e-mail or a phone, however
    written: a first message that had one is not used at all (outreach.compose sends its fixed text instead)."""
    plain = MARKUP.sub(" ", str(text or "")[:4000])
    return "@" in fold(plain) or bool(_contact_spans(plain, strict=True))


def outgoing(text: str, limit: int = 300) -> str:
    """What the model wrote, made safe to send: no markup, links (with or without a scheme, in any case, obfuscated),
    domains, handles, e-mails, phones or long numbers. Only those characters are cut: the rest of the text is sent as
    the model wrote it (never folded)."""
    text = str(text or "")[:limit * 2]
    spans = [m.span() for m in MARKUP.finditer(text)] + _contact_spans(text, strict=False)
    view, where = seen(text)
    spans += [_back(where, m.start(), m.end()) for m in re.finditer(r"@\S*", view)]
    text = CONTROL.sub("", _cut(text, spans))
    text = "\n".join(" ".join(line.split()) for line in text.splitlines()).strip()
    return text[:limit].strip()
