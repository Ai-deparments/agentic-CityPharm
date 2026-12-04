"""The recruiter's everyday chat words (the owner, 2026-12-04: «добавь живой словарь: aka, opa, uka, singlim … hozi,
mayli, ha, yoʻq, xoʻsh, qalay, gap yoʻq; ага, слушайте, давайте, щас — без перебора»).

- The words are HR's setting (RecruitingSettings.recruiter_words, the cabinet's recruiting settings), never text baked
  into a prompt: {"uz": [...], "ru": [...], "address": [...]}; a key HR did not set keeps DEFAULT.
- `block` tells the talking model (dialog.prompt, led.prompt) which words it may use and how to address the person.
- `limit` holds it in code after the model wrote (dialog.read, led.read): at most ONE such word in a message and none
  right after a message that had one (so not in every message); an address word the code did not allow is taken out.
- How to address someone (`address`) is the code's reading of their name: a surname in -ova / -eva or a typically
  female first name → «opa»; -ov / -ev or a typically male first name → «aka» (or «oka», when HR lists it instead);
  anything unclear → no address word at all. «uka» / «singlim» need the person's age, which is never used: the code
  never picks them. Russian chats get no Uzbek address words.
- «ha» / «yoʻq» / «да» / «нет» are plain answers, not colour: suggested, never counted or cut.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Sequence

DEFAULT: Dict[str, List[str]] = {
    "uz": ["hozi", "mayli", "ha", "yoʻq", "xoʻsh", "qalay", "gap yoʻq"],
    "ru": ["ага", "слушайте", "давайте", "щас"],
    "address": ["aka", "oka", "opa", "uka", "singlim"],
}
PLAIN = {"ha", "yoʻq", "yo'q", "yoq", "да", "нет", "ҳа", "йўқ"}
MALE_WORDS, FEMALE_WORDS = ("aka", "oka"), ("opa",)
MAX_WORD = 40
MAX_WORDS = 20
AP = "[ʻʼ'’`‘]?"


# ------------------------------------------------------------------ the setting

def _list(value: Any) -> List[str]:
    out: List[str] = []
    for w in value if isinstance(value, (list, tuple)) else []:
        w = " ".join(str(w or "").split())[:MAX_WORD]
        if w and w.lower() not in (x.lower() for x in out):
            out.append(w)
    return out[:MAX_WORDS]


def clean_setting(raw: Any) -> Dict[str, List[str]]:
    """What HR typed, as kept: only the three keys, each a short list of short words (commas split a string)."""
    out: Dict[str, List[str]] = {}
    if not isinstance(raw, dict):
        return out
    for key in DEFAULT:
        if key not in raw:
            continue
        value = raw[key]
        if isinstance(value, str):
            value = value.split(",")
        out[key] = _list(value)
    return out


def configured() -> Dict[str, List[str]]:
    """The words in use: HR's setting over DEFAULT (no database or no row: DEFAULT)."""
    try:
        from . import records
        mine = clean_setting(records.settings().recruiter_words)
    except Exception:  # noqa: BLE001 — no database here (a unit test, a script): the defaults
        mine = {}
    return {key: mine.get(key, list(DEFAULT[key])) for key in DEFAULT}


# ------------------------------------------------------------------ how to address the person

FEMALE_END = re.compile(r"(?:ova|eva|yeva|ovna|evna|qizi|kizi|oy|gul|niso|nisa|bonu|noza|xonim|a)$")
MALE_END = re.compile(r"(?:ov|ev|yev|ovich|evich|o'?g'?li|ogli|ugli|bek|jon|ulla|ullo|ulloh|illo|iddin|uddin|murod|"
                      r"zod|shod|boy|qul|xo'?ja)$")
MALE_A = {"musa", "mustafa", "isa", "ota", "yahyo", "yahya", "abdulla", "nikita", "ilya", "sasha", "misha", "kolya",
          "vanya", "danila", "foma", "zakariya", "mirza", "luqma"}
MALE_NAMES = {"jasur", "sardor", "bobur", "temur", "timur", "rustam", "aziz", "anvar", "sanjar", "sherzod", "dilshod",
              "javohir", "jahongir", "otabek", "bekzod", "shohruh", "shoxrux", "akmal", "akbar", "alisher", "farrux",
              "farhod", "jamshid", "ulugbek", "ravshan", "sunnat", "said", "abdulaziz", "nodir", "botir", "bahodir",
              "umid", "behruz", "doniyor", "islom", "ibrohim", "muhammad", "hasan", "husan", "kamron", "samariddin"}


def _latin(text: str) -> str:
    from .ovoz import CYR_LAT
    low = str(text or "").strip().lower()
    return re.sub(r"[ʻʼ’`‘]", "'", "".join(CYR_LAT.get(c, c) for c in low))


def _sex_of(word: str) -> str:
    w = _latin(word)
    if not re.fullmatch(r"[a-z']{2,30}", w):
        return ""                                   # a @username, digits, two words: nothing read from it
    plain = w.replace("'", "")
    if plain in MALE_NAMES or plain in MALE_A:
        return "m"
    if MALE_END.search(w) or MALE_END.search(plain):
        return "m"
    if FEMALE_END.search(plain):
        return "f"
    return ""


def address(names: Iterable[Any], lang: str = "uz") -> str:
    """«aka» / «opa» (as HR lists them) when the person's own names say it clearly, else "" — never a guess."""
    if lang == "ru":
        return ""
    seen = {_sex_of(part) for n in names for part in str(n or "").split()} - {""}
    if len(seen) != 1:
        return ""
    allowed = [w.lower() for w in configured()["address"]]
    pool = MALE_WORDS if seen == {"m"} else FEMALE_WORDS
    return next((w for w in allowed if w in pool), "")


# ------------------------------------------------------------------ what the model is told

def block(lang: str, addr: str = "") -> str:
    """One line for the talking model: the everyday words it may use (at most one a message, not every message) and
    how to address the person."""
    words = configured()
    own = [w for w in words["ru" if lang == "ru" else "uz"]]
    line = ("Everyday chat words you may use, as people text in Tashkent (HR's list): " +
            ", ".join(f"«{w}»" for w in own) +
            ". At most ONE of them in a message and not in every message; never two in a row.") if own else ""
    if lang == "ru":
        addr_line = "Never use Uzbek address words («aka», «opa», «uka», «singlim») in Russian."
    elif addr:
        addr_line = (f"You may address the person as «{addr}» («ha {addr}, bor»), sometimes, never in every message; "
                     "never any other address word.")
    else:
        addr_line = ("You do not know who writes: never «aka», «oka», «opa», «uka», «singlim» — no address word at "
                     "all.")
    return " ".join(x for x in (line, addr_line) if x)


# ------------------------------------------------------------------ what the code holds

def _pattern(word: str) -> str:
    from .understand import to_cyrillic
    forms = {word.lower(), to_cyrillic(word).lower()}
    alts = []
    for f in forms:
        alts.append(r"\s+".join(AP.join(re.escape(ch) for ch in part.replace("ʻ", "").replace("'", ""))
                                for part in f.split()))
    return "|".join(sorted(alts, key=len, reverse=True))


def _rx(words: Sequence[str]) -> "re.Pattern[str] | None":
    words = [w for w in words if w and w.lower() not in PLAIN]
    if not words:
        return None
    return re.compile(r"(?i)(?<![\w'ʻʼ’])(?:" + "|".join(_pattern(w) for w in words) + r")(?![\w'ʻʼ’])")


def _colour(lang: str) -> "re.Pattern[str] | None":
    words = configured()
    return _rx(words["ru" if lang == "ru" else "uz"] + words["address"])


def count(text: str, lang: str = "uz") -> int:
    rx = _colour(lang)
    return len(rx.findall(str(text or ""))) if rx is not None else 0


def _cut(text: str, spans: List[tuple]) -> str:
    out = str(text)
    for a, b in sorted(spans, reverse=True):
        left, right = out[:a], out[b:]
        opening = not left.strip() or re.search(r"[.!?…\n]\s*$", left)
        if opening:                                       # «Mayli, …» → «…»
            right = re.sub(r"^\s*[,!]\s*", "", right, count=1)
        elif re.search(r",\s*$", left) and re.match(r"^\s*(?:[.!?…]|$)", right):
            left = re.sub(r",\s*$", "", left)             # «…, aka.» → «….»
        out = left.rstrip() + (" " if left.strip() and right.strip() and right.lstrip()[:1] not in ".,!?…" else "") \
            + right.lstrip()
        if opening and left.strip() == "" and out[:1].islower():
            out = out[:1].upper() + out[1:] if text[:1].isupper() else out
    out = re.sub(r",\s*,", ",", out)
    out = re.sub(r"\s{2,}", " ", out).strip(" ,")
    return out


def limit(reply: str, lines: Sequence[str] = (), *, lang: str = "uz", addr: str = "") -> str:
    """The model's reply with HR's everyday words held: an address word the code did not allow taken out; at most one
    everyday word (address words included), none when the bot's last message already had one. «ha» / «yoʻq» are never
    counted or cut."""
    text = str(reply or "")
    if not text.strip():
        return text
    first = next((c for c in text if c.isalpha()), "")
    words = configured()
    wrong = [w for w in words["address"] if w.lower() != addr.lower() or lang == "ru"]
    rx_wrong = _rx(wrong)
    if rx_wrong is not None:
        text = _cut(text, [m.span() for m in rx_wrong.finditer(text)])
    rx = _colour(lang)
    if rx is None:
        return text
    last = [x for x in lines if str(x or "").strip()][-1:] if lines else []
    room = 0 if last and rx.search(str(last[0])) else 1
    found = list(rx.finditer(text))
    if len(found) > room:
        text = _cut(text, [m.span() for m in found[room:]])
    if text and first.isupper():
        text = text[:1].upper() + text[1:]
    return text


__all__ = ["DEFAULT", "configured", "clean_setting", "address", "block", "limit", "count"]
