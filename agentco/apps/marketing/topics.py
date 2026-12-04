"""What a post is about, from its words (Uzbek in Latin and Cyrillic, and Russian): the Marketing pages compare the
topics of a brand's posts with its competitors' ("Mavzular: biz va ular", "Ular qilgan, biz qilmagan"). Topics of
several trades are listed; a page shows only those some post has. A caption may hit several; none is "Boshqa"."""

from __future__ import annotations

import re
from typing import List, Tuple

OTHER = "Boshqa"
APOS = "['ʻ’`]?"

TOPICS: List[Tuple[str, str]] = [
    # every trade
    ("Aksiya va chegirma", r"aksiya|акци|chegirma|скидк|sovg" + APOS + r"a|подар|bonus|бонус|arzon|дешев|\d+\s?%|promo"),
    ("Yetkazib berish", r"yetkazib|етказиб|dostavka|доставк|yetkazish"),
    ("Maslahat va usul", r"qanday|қандай|maslahat|маслаҳат|совет|как выбрат|xato|хато|ошибк|sir\b|sirlar|секрет|bilasizmi|билас"),
    ("Mijoz fikri", r"mijoz|мижоз|отзыв|fikr|rahmat|спасибо|клиент"),
    ("Yangi mahsulot", r"yangi|янги|новинк|новый|keldi|келди|поступлен"),
    ("Konkurs va o'yin", r"konkurs|конкурс|g" + APOS + r"olib|розыгрыш|giveaway|o" + APOS + r"yin"),
    # beauty
    ("Lab va pomada", r"pomada|помад|\blab\b|лаб|губ|lip"),
    ("Kiprik va tush", r"kiprik|киприк|tush\b|туш|mascara|ресниц"),
    ("Tonal va BB krem", r"tonal|тонал|\bbb\b|cushion|кушон|foundation|пудр|pudra"),
    ("Teri parvarishi", r"\bteri|тери|кож|krem|крем|serum|сыворот|niqob|маск|essence|эссенц|toner|тоник"),
    ("Soch parvarishi", r"\bsoch|соч|волос|shampun|шампун|balzam|бальзам|hair"),
    ("Atir va hid", r"\batir|атир|парфюм|духи|parfum|hid\b|ҳид|аромат"),
    ("Sovun va gigiyena", r"sovun|совун|мыл|soap|gel\b|гель"),
    # food
    ("Taom va menyu", r"taom|таом|menyu|меню|блюд|burger|бургер|pitsa|пицц|lavash|лаваш|osh\b|ош\b"),
    ("Ichimliklar", r"ichimlik|ичимлик|напит|qahva|қаҳва|кофе|choy|чой|чай|sharbat|сок"),
    # building materials (as the Instagram analytics page has them)
    ("Sement va qorishmalar", r"sement|цемент|семент|qorishma|смес|shpaklyov|шпакл|gips|гипс|styajka|стяжк|shtukatur|штукатур"),
    ("Kafel va plitka", r"kafel|кафел|plitka|плитк|keramogranit|керамогранит"),
    ("Bo'yoq va lak", r"bo" + APOS + r"yoq|буёқ|бўёқ|краск|emal|эмал|\blak\b|gruntovka|грунт"),
    ("Santexnika", r"santex|сантех|unitaz|унитаз|smesitel|смесител|\bkran\b|vanna|ванн|quvur|труб|rakovina|раковин"),
    ("Elektr", r"kabel|кабел|rozetka|розетк|vyklyuch|выключ|lampa|ламп|svetil|светил|elektr|электр"),
    ("Remont va obyekt", r"remont|ремонт|obyekt|объект|ob" + APOS + r"ekt|qurilish|қурилиш|строител"),
]
_COMPILED = [(name, re.compile(pattern)) for name, pattern in TOPICS]


def topics_of(caption: str) -> List[str]:
    text = (caption or "").lower()
    found = [name for name, pattern in _COMPILED if pattern.search(text)]
    return found or [OTHER]


def names() -> List[str]:
    return [n for n, _ in TOPICS] + [OTHER]
