"""The words of work, one spelling for every script, and the role dictionary the candidate search reads (2026-11-27:
«rezervda dasturchi bormi?» must find the programmers wherever they are in the reserve).

    canon("Программист")        → "programmist"        one spelling: lower case, Cyrillic in Latin, apostrophes out,
                                                        x/h, q/k, dj/j, ye/e folded (бухгалтер = buxgalter = bugalter)
    tokens("Frontend-dasturchi") → ["frontend", "dasturchi"]
    stem("dasturchilarni")      → "dasturchi"           Uzbek and Russian endings off (a query word, never the text)
    group_of("программистов")   → "developer"           which kind of work a word names ("" = none)
    variants("dasturchi")       → [...every stem of the developer group...]

ROLES is a small curated dictionary, edited by hand: one group = one kind of work, its words as people write them in
Uzbek (Latin and Cyrillic), Russian and English. A word of the text matches a stem when it STARTS with it (the stems are
chosen so: «продав» = продавец, продавца, продавцы), so endings need no rules of their own. `ALIASES` are short words
that name a group in a question but are too common to be looked for in a text («IT»).

Used by the candidate index and search (candidate_index.py, candidate_search.py), the agent's tool
(agents/reserve.py) and the outbound matcher (yollash/vacancies.py). Pure Python: no Django import.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

_APOSTROPHES = re.compile(r"['ʻʼ‘’`´′ʹʽ]")
_CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяўқғҳ",
                ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                 "u", "f", "x", "ts", "ch", "sh", "sh", "", "i", "", "e", "yu", "ya", "o", "q", "g", "h"]))


def canon(text: Any) -> str:
    """One spelling for every script and habit: lower case, Cyrillic in Latin, apostrophes out, and the letters people
    swap folded — x/h (buxgalter, бухгалтер), q/k, dj/j (менеджер, menejer), ye/e (етказиб, yetkazib)."""
    out = _APOSTROPHES.sub("", "".join(_CYR.get(ch, ch) for ch in str(text or "").lower()))
    return out.replace("x", "h").replace("q", "k").replace("dj", "j").replace("ye", "e")


def tokens(text: Any) -> List[str]:
    """The words of a text in `canon` spelling: letters a–z and digits only (anything else separates)."""
    return [w for w in re.split(r"[^0-9a-z]+", canon(text)) if w]


# Endings a question's word may carry (in canon spelling): Uzbek plural and cases, Russian cases. Longest first; a stem
# keeps at least 4 letters. Only a query word is cut: the index keeps the text's words whole and is searched by prefix.
_ENDINGS = tuple(sorted({
    "larning", "larini", "larida", "laridan", "lariga", "larga", "larda", "lardan", "larni", "lari", "lar",
    "ning", "dagi", "dan", "ni", "ga", "ka", "ka", "da", "ta", "imiz", "ingiz", "im", "si", "lik", "likka", "ligi",
    "ami", "yami", "ov", "ev", "ei", "am", "yam", "ah", "yah", "om", "em", "oi", "a", "ya", "u", "yu", "i", "e",
}, key=len, reverse=True))


def stem(word: str) -> str:
    """A query word without its ending (dasturchilarni → dasturchi, sotuvchiga → sotuvchi, бухгалтера → buhgalter)."""
    w = canon(word)
    for end in _ENDINGS:
        if w.endswith(end) and len(w) - len(end) >= (5 if len(end) == 1 else 4):
            return w[: -len(end)]
    return w


# one group = one kind of work; the words as people write them (canon makes them one spelling)
ROLES: Dict[str, Tuple[str, ...]] = {
    "developer": ("dasturchi", "dasturlash", "dasturchilik", "programmist", "программист", "programmer", "programming",
                  "разработчик", "razrabotchik", "developer", "development", "backend", "бэкенд", "frontend",
                  "фронтенд", "fullstack", "фулстек", "devops", "python", "javascript", "typescript", "java", "php",
                  "golang", "kotlin", "flutter", "android", "laravel", "django", "react", "1c", "1с"),
    "sales": ("sotuvchi", "sotuv", "savdo", "сотувчи", "савдо", "продавец", "продав", "продаж", "торгов", "seller",
              "sales", "salesman", "konsultant", "консультант", "consultant"),
    "cashier": ("kassir", "кассир", "cashier"),
    "accountant": ("buxgalter", "bugalter", "бухгалтер", "hisobchi", "ҳисобчи", "accountant", "accounting"),
    "economist": ("iqtisodchi", "иқтисодчи", "экономист", "economist", "moliyachi", "финансист", "financier"),
    "designer": ("dizayner", "dizayn", "дизайн", "designer", "design", "figma"),
    "driver": ("haydovchi", "ҳайдовчи", "водител", "driver", "shofyor", "шофер", "шофёр"),
    "manager": ("menejer", "менеджер", "manager", "rahbar", "руководител"),
    "operator": ("operator", "оператор", "call-center", "колл-центр", "callcenter"),
    "warehouse": ("omborchi", "ombor", "кладовщик", "склад", "warehouse", "storekeeper"),
    "loader": ("yukchi", "юкчи", "грузчик", "loader", "porter"),
    "courier": ("kuryer", "курьер", "courier", "yetkazib", "dostavka", "доставщик"),
    "marketing": ("marketolog", "маркетолог", "marketing", "маркетинг", "smm", "targetolog", "таргетолог",
                  "kopirayter", "копирайтер", "copywriter"),
    "recruiter": ("rekruter", "рекрутер", "recruiter", "kadrlar", "кадров", "hr-menejer", "эйчар"),
    "technician": ("usta", "мастер", "texnik", "техник", "ремонт", "tamir", "repair", "technician", "montajchi",
                   "монтажник"),
    "electrician": ("elektrik", "электрик", "electrician", "elektromontyor", "электромонтер"),
    "engineer": ("muhandis", "муҳандис", "инженер", "engineer", "injener"),
    "cleaner": ("farrosh", "фаррош", "уборщ", "cleaner", "tozalovchi"),
    "security": ("qorovul", "қоровул", "охран", "security", "guard"),
    "teacher": ("oqituvchi", "ўқитувчи", "учител", "преподават", "teacher", "ustoz", "repetitor", "репетитор", "tutor"),
    "cook": ("oshpaz", "ошпаз", "повар", "cook", "chef"),
    "waiter": ("ofitsiant", "официант", "waiter", "waitress", "barista", "бариста"),
    "administrator": ("administrator", "администратор", "admin", "resepshn", "ресепшн", "reception"),
    "lawyer": ("yurist", "юрист", "lawyer", "huquqshunos", "ҳуқуқшунос"),
    "medic": ("shifokor", "шифокор", "врач", "doctor", "hamshira", "ҳамшира", "медсестр", "nurse", "farmatsevt",
              "фармацевт", "pharmacist"),
    "seamstress": ("tikuvchi", "тикувчи", "швея", "швей", "seamstress", "tailor", "портн", "bichuvchi", "закройщик"),
    "merchandiser": ("merchandayzer", "мерчендайзер", "merchandiser"),
    "analyst": ("analitik", "аналитик", "analyst", "tahlilchi", "таҳлилчи"),
    "secretary": ("kotiba", "котиба", "секретар", "secretary", "ofis-menejer"),
    "translator": ("tarjimon", "таржимон", "переводчик", "translator"),
    "logistics": ("logist", "логист", "logistics", "логистик"),
    "photographer": ("fotograf", "фотограф", "photographer", "mobilograf", "мобилограф", "videograf", "видеограф",
                     "montajyor", "видеомонтаж"),
}
# a group's narrow words: a search for the kind of work finds them («dasturchi» finds a «Python developer»), but a
# search for one of them stays that word («react» is not every programmer, «figma» not every designer)
NARROW: Dict[str, Tuple[str, ...]] = {
    "developer": ("backend", "бэкенд", "frontend", "фронтенд", "fullstack", "фулстек", "devops", "python", "javascript",
                  "typescript", "java", "php", "golang", "kotlin", "flutter", "android", "laravel", "django", "react",
                  "1c", "1с"),
    "designer": ("figma",),
    "marketing": ("smm", "targetolog", "таргетолог", "kopirayter", "копирайтер", "copywriter"),
    "medic": ("farmatsevt", "фармацевт", "pharmacist"),
}
# short words that name a group in a question only (too common to be looked for in a text)
ALIASES: Dict[str, str] = {"it": "developer", "ит": "developer", "айти": "developer", "aiti": "developer",
                           "kassa": "cashier", "hr": "recruiter", "эйчар": "recruiter"}


def _stems(words: Tuple[str, ...]) -> List[str]:
    out = set()
    for w in words:
        out.update(t for t in tokens(w) if len(t) >= 2)
    return sorted(out)


STEMS: Dict[str, List[str]] = {g: _stems(words) for g, words in ROLES.items()}
_NARROW = frozenset(x for words in NARROW.values() for x in _stems(words))
_ALIASES = {canon(k): v for k, v in ALIASES.items()}


def group_of(word: str) -> str:
    """The kind of work one word names: a stem of a group starts it («программистов», «dasturchilar»), or it starts a
    stem of 5+ letters («програм»), or it is an alias («IT»). "" when it names none."""
    w = canon(word)
    if not w:
        return ""
    if w in _ALIASES:
        return _ALIASES[w]
    for group, stems in STEMS.items():
        for s in stems:
            if (len(s) >= 3 and w.startswith(s)) or w == s or (len(w) >= 5 and s.startswith(w)):
                return group
    return ""


def narrow(word: str) -> bool:
    """Whether a word is one of a group's narrow words (NARROW): looked for as itself, never as its whole group."""
    w = canon(word)
    return bool(w) and any(w == s or (len(s) >= 3 and w.startswith(s)) for s in _NARROW)


def variants(word: str) -> List[str]:
    """What one query word is looked for as (each at the start of a text's word): its group's stems when it names a
    kind of work, else (and for a narrow word) the word itself and its stem."""
    w = canon(word)
    group = "" if narrow(w) else group_of(w)
    out = {w, stem(w)} if w else set()
    if group:
        out.update(STEMS[group])
    return sorted(x for x in out if x)


__all__ = ["ROLES", "NARROW", "ALIASES", "STEMS", "canon", "tokens", "stem", "group_of", "narrow", "variants"]
