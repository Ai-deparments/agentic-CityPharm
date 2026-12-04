"""Where the candidate lives and how they would rather be interviewed (the owner, 01.12): at the end of the
conversation the recruiter asks in one line which district or city they live in and whether the office or online
suits them; someone living outside the cities of the company's branches (Tashkent region, another viloyat) is offered
an online interview in Google Meet. The answer is read by code, never guessed by a model; the card keeps it
(`home_area`, `prefers`) and HR's summary shows «Yashaydi: …, afzal: …».

Asked only where the company has branches on the map (taklif.offices): otherwise there is nowhere to come to."""

from __future__ import annotations

import re
from typing import Any, Optional, Tuple

from .privacy import clean
from .understand import fold

# Tashkent city's districts; Tashkent region's towns and districts; the other regions and their main cities. Each
# spelled as people write it in Latin (Cyrillic is transliterated before matching).
CITY = ("toshkent", "tashkent", "chilonzor", "yunusobod", "yunusabad", "mirzo ulug'bek", "mirzo-ulug'bek", "yakkasaroy",
        "shayxontohur", "olmazor", "uchtepa", "sergeli", "yashnobod", "mirobod", "bektemir", "yangihayot", "chilanzar",
        "almazar", "yashnabad", "mirabad", "sergel", "yakkasaray", "shayhantahur", "qoraqamish", "karakamysh",
        "beruniy", "olmazor", "chorsu", "minor", "tinchlik")
REGION = ("toshkent viloyati", "tashkentskaya oblast", "toshkent vil", "chirchiq", "chirchik", "angren", "olmaliq",
          "almalyk", "bekobod", "bekabad", "nurafshon", "yangiyo'l", "yangiyul", "zangiota", "qibray", "kibray",
          "parkent", "ohangaron", "akhangaran", "bo'ka", "piskent", "oqqo'rg'on", "yuqori chirchiq", "keles",
          "g'azalkent", "gazalkent", "chinoz", "chinaz", "o'rta chirchiq", "quyi chirchiq", "bo'stonliq", "bostanlyk",
          "yangiobod", "eshonguzar", "ko'kcha")
OTHER = ("samarqand", "samarkand", "buxoro", "bukhara", "buhara", "andijon", "andijan", "farg'ona", "fergana", "fargona",
         "namangan", "qarshi", "karshi", "qashqadaryo", "kashkadarya", "surxondaryo", "surkhandarya", "termiz", "termez",
         "navoiy", "navoi", "jizzax", "jizzakh", "dzhizak", "sirdaryo", "syrdarya", "guliston", "gulistan", "xorazm",
         "khorezm", "urganch", "urgench", "nukus", "qoraqalpog'iston", "karakalpakstan", "qo'qon", "kokand",
         "marg'ilon", "margilan", "shahrisabz", "kattaqo'rg'on", "denov", "xiva", "khiva", "chimkent", "shymkent")
ONLINE = re.compile(r"onla[yi]n|online|masofa|uydan|zoom|google\s*meet|\bmeet\b|videoqo'?ng'?iroq|video\s*zvonok|"
                    r"distants|udal[eo]n")
OFFICE = re.compile(r"\bofis\w*|\boffice|\bfilial\w*|kel(?:aman|ib|sam)\w*|bor(?:aman|ib)\w*|\bpridu|\bpriedu|"
                    r"\bpriyd\w*|\bpriekh\w*|\bvzhivuyu|\bjonli\b|\bochno")


def _latin(text: str) -> str:
    from .ovoz import CYR_LAT
    s = "".join(CYR_LAT.get(c, c) for c in fold(str(text or "")[:300]))
    return re.sub(r"[ʻʼ’`‘]", "'", s)


def area(text: str) -> Tuple[str, str]:
    """(the place named, its kind: "city" Tashkent, "region" Tashkent region, "other" another region, "" unknown)."""
    lat = _latin(text)
    for kind, names in (("region", REGION), ("other", OTHER), ("city", CITY)):
        for name in names:
            if re.search(r"(?<![a-z'])" + re.escape(name), lat):
                return name, kind
    return "", ""


def prefers(text: str) -> str:
    """ONLINE / OFFICE when the answer says it, else ""."""
    lat = _latin(text)
    online, office = bool(ONLINE.search(lat)), bool(OFFICE.search(lat))
    if online and not re.search(r"(?:onla[yi]n|online)\w*\s+(?:emas|kerak\s+emas|yo'?q|ne\s+nado|net)|"
                                r"\bne\s+(?:onla[yi]n|online)", lat):
        return "ONLINE"
    return "OFFICE" if office else ""


def branch_cities() -> str:
    """What the company's branches say about where they are (names and addresses), in Latin letters."""
    from . import taklif
    return " ".join(_latin(f"{o.name} {o.address or ''}") for o in taklif.offices())


def far(name: str, kind: str) -> bool:
    """Lives outside the cities of the branches: Tashkent region or another region, unless a branch is there."""
    if kind not in ("region", "other") or not name:
        return False
    return name.split()[0][:5] not in branch_cities()


def shown(name: str, raw: str) -> str:
    """The place as the card keeps it: the person's own words (short), never a phone or a link."""
    words = clean(raw, 120)
    words = re.sub(r"\+?\d[\d\s()-]{6,}\d|https?://\S+|@\w+", "", words).strip(" ,.;")
    return words[:80] or name


def asks() -> bool:
    from . import taklif
    try:
        return bool(taklif.offices())
    except Exception:  # noqa: BLE001
        return False


def read(text: str) -> Tuple[str, str, bool, Optional[str]]:
    """(home area to keep, preference, lives far, the place's name) from the answer."""
    name, kind = area(text)
    pref = prefers(text)
    raw = shown(name, text) if (name or len(str(text or "")) <= 60) else (name or "")
    return raw, pref, far(name, kind), name or None


def keep(card: Any, home: str, pref: str) -> None:
    fields = []
    if home and card.home_area != home:
        card.home_area = home
        fields.append("home_area")
    if pref in ("ONLINE", "OFFICE") and card.prefers != pref:
        card.prefers = pref
        fields.append("prefers")
    if fields:
        card.save(update_fields=fields + ["updated_at"])
