"""Свои отчёты, собранные в группе: из каких разделов, во сколько, в какие
дни, текстом или Excel, от какого агента.

Importers: scripts/hisobot.py (команды главного агента), scripts/raspisanie.py
(отправка по времени).

Просьба клиента 27.10: «отправь в 13:00 отчёт только по ABC и всё», «надо
чтобы можно было менять формат отчёта полностью через группу». Поэтому
отчёт — не шесть зашитых пунктов, а запись в файле настроек клиента,
которую агент создаёт и правит по просьбе человека.

Числа по-прежнему считает код (закон 9): отчёт — это только выбор готовых
разделов (тот же analyze.*, что у ask.sh order/abc/dead и в дашборде) и их
порядок. Сам агент в текст отчёта ничего не дописывает; подпись (sarlavha)
задаёт человек, и цифр в ней быть не должно.

Файл: config/clients/<client>.hisobotlar.json, рядом с .override.json
дашборда; каждая правка — строка в logs/settings_changes.jsonl с именем
того, кто попросил.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from typing import Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# раздел: (по-русски, по-узбекски, можно ли Excel-файлом)
BLOKLAR: Dict[str, Tuple[str, str, bool]] = {
    "order":     ("Что кончается и сколько заказать", "Nima tugayapti va qancha buyurtma berish kerak", True),
    "abc":       ("ABC: кто приносит деньги", "ABC: kim pul keltiradi", True),
    "dead":      ("Мёртвый сток: где заморожены деньги", "Harakatsiz tovar: pul qayerda muzlagan", True),
    "filialy":   ("Филиалы: выручка, прибыль, остаток", "Filiallar: tushum, foyda, qoldiq", True),
    "zakazy":    ("Где заказы: что едет, что опаздывает", "Buyurtmalar qayerda: nima kelyapti, nima kechikyapti", False),
    "itog":      ("Итог дня по заказам", "Buyurtmalar boʻyicha kun yakuni", False),
    "debts":     ("Долги: мы поставщикам и они нам", "Qarzlar: biz yetkazib beruvchilarga va ular bizga", False),
    "prices":    ("Цены: что подорожало", "Narxlar: nima qimmatladi", False),
    "suppliers": ("Поставщики: сколько и как часто берём", "Yetkazib beruvchilar: qancha va qanchalik tez-tez olamiz", False),
    "quality":   ("Можно ли доверять данным", "Maʼlumotlarga ishonsa boʻladimi", False),
}
SINONIMY = {
    "buyurtma": "order", "zakaz": "order", "tugayapti": "order", "заказ": "order",
    "harakatsiz": "dead", "muzlagan": "dead", "мёртвый": "dead", "mertvyy": "dead",
    "filial": "filialy", "filiallar": "filialy", "филиалы": "filialy",
    "yetkazish": "zakazy", "buyurtmalar": "zakazy", "заказы": "zakazy",
    "yakun": "itog", "итог": "itog",
    "qarz": "debts", "qarzlar": "debts", "долги": "debts",
    "narx": "prices", "narxlar": "prices", "цены": "prices",
    "taminotchi": "suppliers", "поставщики": "suppliers",
    "sifat": "quality", "качество": "quality",
}
FORMATY = ("matn", "excel", "ikkalasi")          # текст, файл, оба
AGENTY = ("boshliq", "tahlilchi", "kuzatuvchi", "narxchi")
KUNLAR = ("du", "se", "chor", "pay", "ju", "sha", "yak")      # пн … вс, как datetime.weekday()
_KUN_RU = {"пн": 0, "вт": 1, "ср": 2, "чт": 3, "пт": 4, "сб": 5, "вс": 6}
_VREMYA = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
MAX_OTCHETOV = 20
MAX_TG = 3500            # одно сообщение; длиннее — режем по абзацам


class Otkaz(Exception):
    """Не принято — почему, по-русски и по-узбекски."""

    def __init__(self, ru: str, uz: str):
        super().__init__(ru)
        self.ru, self.uz = ru, uz


# ─────────────────────────── файл ───────────────────────────

def put(client: str, root: Optional[str] = None) -> str:
    return os.path.join(root or ROOT, "config", "clients", client + ".hisobotlar.json")


def chitat(client: str, root: Optional[str] = None) -> List[Dict]:
    try:
        with open(put(client, root), encoding="utf-8") as fh:
            d = json.load(fh)
    except FileNotFoundError:
        return []
    return list(d.get("reports") or [])


def _pisat(client: str, rows: List[Dict], root: Optional[str]) -> None:
    p = put(client, root)
    tmp = p + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"reports": rows}, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _zhurnal(e: Dict, root: Optional[str]) -> None:
    from src.taminot.web import nastroyki as N
    N._v_zhurnal(e, root)


def _pod_zamkom(client: str, root: Optional[str], fn):
    """Прочитать, поменять, записать — под замком: две правки подряд из
    группы не должны затереть друг друга."""
    p = put(client, root)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    lk = os.open(p + ".lock", os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lk, fcntl.LOCK_EX)
        rows = chitat(client, root)
        out = fn(rows)
        _pisat(client, rows, root)
        return out
    finally:
        fcntl.flock(lk, fcntl.LOCK_UN)
        os.close(lk)


# ─────────────────────────── проверка ───────────────────────────

def bloki(spisok) -> List[str]:
    """«abc, dead» / ["abc","filial"] → ["abc", "dead"]; неизвестное — Otkaz."""
    if isinstance(spisok, str):
        spisok = re.split(r"[,\s]+", spisok)
    out = []
    for b in spisok:
        b = str(b).strip().lower()
        if not b:
            continue
        k = b if b in BLOKLAR else SINONIMY.get(b)
        if not k:
            raise Otkaz("нет такого раздела: «{}». Есть: {}".format(b, ", ".join(BLOKLAR)),
                        "bunday boʻlim yoʻq: «{}». Bor: {}".format(b, ", ".join(BLOKLAR)))
        if k not in out:
            out.append(k)
    if not out:
        raise Otkaz("нужен хотя бы один раздел", "kamida bitta boʻlim kerak")
    return out


def kunlar(v) -> List[int]:
    """«har kuni» / «ish kunlari» / «du,chor,ju» / «пн,ср» → номера дней недели."""
    s = (",".join(v) if isinstance(v, list) else str(v or "")).strip().lower()
    if s in ("", "har-kuni", "har kuni", "harkuni", "каждый день", "ежедневно", "all"):
        return list(range(7))
    if s in ("ish-kunlari", "ish kunlari", "будни", "рабочие"):
        return list(range(6))                  # пн–сб: магазины работают и в субботу
    out = []
    for x in re.split(r"[,\s]+", s):
        if not x:
            continue
        if x in KUNLAR:
            n = KUNLAR.index(x)
        elif x in _KUN_RU:
            n = _KUN_RU[x]
        elif x.isdigit() and 1 <= int(x) <= 7:
            n = int(x) - 1
        else:
            raise Otkaz("не понял день: «{}» (du se chor pay ju sha yak или пн…вс)".format(x),
                        "kunni tushunmadim: «{}» (du se chor pay ju sha yak)".format(x))
        if n not in out:
            out.append(n)
    return sorted(out)


def _vremya(v) -> str:
    m = _VREMYA.match(str(v or "").strip())
    if not m:
        raise Otkaz("нужно время, например 13:00", "vaqt kerak, masalan 13:00")
    return "{:02d}:{}".format(int(m.group(1)), m.group(2))


def _id(nom: str, rows: List[Dict]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", nom.lower()).strip("-")[:24] or "hisobot"
    est = {r["id"] for r in rows}
    i, cand = 1, base
    while cand in est:
        i += 1
        cand = "{}-{}".format(base, i)
    return cand


def _pole(r: Dict, k: str, v) -> None:
    """Одно поле отчёта с проверкой."""
    if k == "vaqt":
        r[k] = _vremya(v)
    elif k == "bloklar":
        r[k] = bloki(v)
    elif k == "kunlar":
        r[k] = kunlar(v)
    elif k == "format":
        v = str(v).strip().lower()
        v = {"text": "matn", "текст": "matn", "файл": "excel", "fayl": "excel", "xlsx": "excel",
             "both": "ikkalasi", "оба": "ikkalasi"}.get(v, v)
        if v not in FORMATY:
            raise Otkaz("формат: matn (текст), excel (файл) или ikkalasi (оба)",
                        "format: matn, excel yoki ikkalasi")
        r[k] = v
    elif k == "top":
        try:
            n = int(v)
        except (TypeError, ValueError):
            raise Otkaz("сколько строк — целое число", "nechta qator — butun son")
        if not 1 <= n <= 50:
            raise Otkaz("строк в тексте от 1 до 50 (целиком — Excel)", "matnda 1 dan 50 gacha qator (toʻliq — Excel)")
        r[k] = n
    elif k == "til":
        v = str(v).strip().lower()
        if v not in ("uz", "ru"):
            raise Otkaz("язык: uz или ru", "til: uz yoki ru")
        r[k] = v
    elif k == "kim":
        v = str(v).strip().lower()
        if v not in AGENTY:
            raise Otkaz("кто пишет: " + ", ".join(AGENTY), "kim yozadi: " + ", ".join(AGENTY))
        r[k] = v
    elif k == "nom":
        v = str(v).strip()
        if not v:
            raise Otkaz("нужно название отчёта", "hisobot nomi kerak")
        r[k] = v[:60]
    elif k == "sarlavha":
        v = str(v or "").strip()[:200]
        if re.search(r"\d", v):
            # подпись пишет человек; цифра в ней читалась бы как посчитанная (закон 9)
            raise Otkaz("в подписи без цифр: числа в отчёте — только из расчёта",
                        "sarlavhada raqam boʻlmasin: raqamlar faqat hisobdan")
        r[k] = v
    elif k == "yoqilgan":
        r[k] = bool(v)
    else:
        raise Otkaz("такого поля нет: " + k, "bunday maydon yoʻq: " + k)


# ─────────────────────────── правки ───────────────────────────

def yangi(client: str, polya: Dict, kto: str, root: Optional[str] = None) -> Dict:
    r = {"nom": "", "vaqt": "", "bloklar": [], "kunlar": list(range(7)), "format": "matn",
         "top": 10, "til": "uz", "kim": "boshliq", "sarlavha": "", "yoqilgan": True}
    for k in ("nom", "vaqt", "bloklar"):
        if not polya.get(k):
            raise Otkaz("нужно: название, время и разделы", "kerak: nom, vaqt va boʻlimlar")
    for k, v in polya.items():
        if v is not None:
            _pole(r, k, v)

    def fn(rows):
        if len(rows) >= MAX_OTCHETOV:
            raise Otkaz("своих отчётов уже {} — удалите лишний".format(MAX_OTCHETOV),
                        "oʻz hisobotlari {} ta — ortiqchasini oʻchiring".format(MAX_OTCHETOV))
        r["id"] = _id(r["nom"], rows)
        r["by"], r["at"] = kto, datetime.now().strftime("%d.%m.%Y %H:%M")
        rows.append(r)
        return dict(r)
    out = _pod_zamkom(client, root, fn)
    _zhurnal({"ts": datetime.now().isoformat(timespec="seconds"), "who": kto, "client": client,
              "key": "hisobot:" + out["id"], "old": None, "new": out}, root)
    return out


def _nayti(rows: List[Dict], rid: str) -> Dict:
    rid = str(rid or "").strip().lower()
    for r in rows:
        if r["id"] == rid or r["nom"].strip().lower() == rid:
            return r
    raise Otkaz("нет такого своего отчёта: «{}»".format(rid), "bunday oʻz hisoboti yoʻq: «{}»".format(rid))


def nayti(client: str, rid: str, root: Optional[str] = None) -> Dict:
    return dict(_nayti(chitat(client, root), rid))


def ozgartir(client: str, rid: str, polya: Dict, kto: str, root: Optional[str] = None) -> Dict:
    def fn(rows):
        r = _nayti(rows, rid)
        bylo = dict(r)
        novyy = dict(r)
        for k, v in polya.items():
            if v is not None:
                _pole(novyy, k, v)
        novyy["by"], novyy["at"] = kto, datetime.now().strftime("%d.%m.%Y %H:%M")
        r.clear()
        r.update(novyy)
        return bylo, dict(r)
    bylo, stalo = _pod_zamkom(client, root, fn)
    _zhurnal({"ts": datetime.now().isoformat(timespec="seconds"), "who": kto, "client": client,
              "key": "hisobot:" + stalo["id"], "old": bylo, "new": stalo}, root)
    return stalo


def ochir(client: str, rid: str, kto: str, root: Optional[str] = None) -> Dict:
    def fn(rows):
        r = _nayti(rows, rid)
        rows.remove(r)
        return r
    r = _pod_zamkom(client, root, fn)
    _zhurnal({"ts": datetime.now().isoformat(timespec="seconds"), "who": kto, "client": client,
              "key": "hisobot:" + r["id"], "old": r, "new": None}, root)
    return r


def opisanie(r: Dict) -> str:
    """Одна строка для списка: «abc  ABC  13:00 har kuni · abc · excel · boshliq»."""
    dni = "har kuni" if len(r["kunlar"]) == 7 else ",".join(KUNLAR[i] for i in r["kunlar"])
    return "{:<14} {:<22} {} {} · {} · {} · top {} · {} · {}{}".format(
        r["id"], r["nom"][:22], r["vaqt"], dni, "+".join(r["bloklar"]), r["format"], r["top"],
        r["til"], r["kim"], "" if r.get("yoqilgan", True) else "  [O'CHIQ / ВЫКЛ.]")


# ─────────────────────────── сборка ───────────────────────────

def _filialy(db: str, lang: str):
    """Строки раздела «Филиалы» дашборда (web/pages.py _filialy) — те же числа."""
    from src.taminot.db import queries as q
    from src.taminot.web import pages
    from src.taminot.web.state import _date_ru, _m, _n
    t = (lambda ru, uz: uz) if lang == "uz" else (lambda ru, uz: ru)
    con = q.connect(db)
    try:
        return pages._filialy(con, t, _m, _n, lambda iso, short=False: _date_ru(iso, short, lang))
    finally:
        con.close()


def _tekst_filialy(f: Dict, lang: str) -> str:
    uz = lang == "uz"
    if not f.get("rows"):
        return ""
    st = ["{} ({} — {})".format("Filiallar" if uz else "Филиалы", f["s"], f["po"]),
          ("Barcha nuqtalar tushumi: " if uz else "Выручка всех точек: ") + f["vsego"]["fmt"]]
    for r in f["rows"]:
        if r["sklad"]:
            st.append("• {} — {}: {}".format(r["name"], "ombor, savdo yoʻq" if uz else "склад, продаж нет",
                                            r["ostatok_sum"]["fmt"]))
            continue
        st.append("• {}: {} {}, {} {}, {} {}, {} {}".format(
            r["name"], "tushum" if uz else "выручка", r["vyruchka"]["fmt"],
            "foyda" if uz else "прибыль", r["pribyl"]["fmt"],
            "qoldiq" if uz else "остаток", r["ostatok_sum"]["fmt"],
            "tugagan" if uz else "кончилось", r["tugagan"]))
    return "\n".join(st)


def _postavshiki(db: str, what: str, top: int = 10) -> str:
    """Раздел из ask.sh debts | prices | suppliers — коротко, для людей.

    Тот вывод пишется для агента: длинный, с пояснениями ему самому («долгом
    поставщика это не называй»). В группу по расписанию уходит выжимка из тех
    же строк — итог и верхние top позиций; числа не пересчитываются, строки
    берутся как есть. Пока только по-русски, как и сам вывод.
    """
    py = os.path.join(ROOT, ".venv", "bin", "python")
    r = subprocess.run([py if os.path.exists(py) else sys.executable, "scripts/postavshiki.py", what, db],
                       cwd=ROOT, capture_output=True, text=True, timeout=180)
    stroki = [x.rstrip() for x in (r.stdout or "").splitlines() if x.strip()]
    if not stroki:
        return ""
    if what == "debts":
        out = ["Долги поставщикам"]
        v_post = False
        for x in stroki:
            if x.startswith("Итог после зачёта"):
                out.append(x)
            elif x.startswith("Под вопросом"):
                out.append(x.split(" Долгом поставщика")[0])
            elif not x.startswith("  ") and x.endswith(":"):
                # «По поставщикам:» (Billz) или «Мы должны — по поставщикам:» (OX); дальше — по заказам
                v_post = "поставщикам" in x
            elif v_post and x.startswith("  ") and sum(y.startswith("• ") for y in out) < top:
                out.append("• " + x.strip())
        return "\n".join(out)
    if what == "prices":
        out = ["Цены: " + stroki[0]]
        for x in stroki[1:]:
            if not x.startswith("  "):
                break                              # дальше — референтные цены, это другой разговор
            if len(out) <= top:
                out.append("• " + x.strip())
        return "\n".join(out)
    # suppliers: строка поставщика до «сам поднимал …» — кто, сколько, когда последний раз
    out = ["Поставщики: " + stroki[0].split(". ")[0] + "."]
    for x in stroki[1:]:
        if x.startswith("  ") and len(out) <= top:
            out.append("• " + re.sub(r"\s{2,}", " ", x.strip().split(", сам поднимал")[0]))
    return "\n".join(out)


def _otchet(blok: str, db: str, cfg: Dict, top: int, lang: str, ves: bool = False):
    """Report раздела (с .rows для Excel) или None для текстовых."""
    from src.taminot.jobs import analyze
    n = 10 ** 6 if ves else top
    if blok == "order":
        from src.taminot.core.order import terms
        return analyze.morning_order(db, *terms(cfg), limit=n, lang=lang)
    if blok == "abc":
        return analyze.abc_report(db, top=n, lang=lang, cfg=cfg)
    if blok == "dead":
        return analyze.dead_stock(db, top=n, lang=lang)
    return None


def tekst_bloka(blok: str, db: str, cfg: Dict, top: int, lang: str) -> str:
    rep = _otchet(blok, db, cfg, top, lang)
    if rep is not None:
        return rep.text
    if blok == "filialy":
        return _tekst_filialy(_filialy(db, lang), lang)
    if blok == "quality":
        from src.taminot.jobs import analyze
        return analyze.data_quality(db, lang=lang).text
    from src.taminot.jobs import zakazy
    if blok == "zakazy":
        # Черновики — только в утреннем мажлисе (24.11), не в каждом отчёте.
        return zakazy.report(db, cfg, drafts="none").text
    if blok == "itog":
        return zakazy.itog(db).text
    return _postavshiki(db, blok, top)     # debts | prices | suppliers


def fayl_bloka(blok: str, db: str, cfg: Dict, lang: str, nom: str) -> Optional[str]:
    """Excel раздела целиком (data/documents/) или None, если раздел файлом не бывает / пуст."""
    import excel
    if not BLOKLAR[blok][2]:
        return None
    if blok == "filialy":
        f = _filialy(db, lang)
        if not f.get("rows"):
            return None
        uz = lang == "uz"
        kol = ["nuqta" if uz else "точка", "tushum" if uz else "выручка", "foyda" if uz else "прибыль",
               "ulush_%" if uz else "доля_%", "sotildi_dona" if uz else "продано_шт",
               "qoldiq_sum" if uz else "остаток_сум", "tugagan" if uz else "кончилось"]
        rows = [dict(zip(kol, [r["name"], r["vyruchka"]["raw"], r["pribyl"]["raw"], r["dolya"]["raw"],
                               r["prodano_dona"]["raw"], r["ostatok_sum"]["raw"], r["tugagan"]]))
                for r in f["rows"]]
        return excel.zapisat(nom, "{} — {}".format(BLOKLAR[blok][1 if uz else 0],
                                                   datetime.now().strftime("%d.%m.%Y %H:%M")), kol, rows, lang)
    rep = _otchet(blok, db, cfg, 0, lang, ves=True)
    if rep is None or not rep.rows:
        return None
    return excel._iz_otcheta(rep, nom, lang)


def sobrat(r: Dict, db: str, cfg: Dict) -> Tuple[str, List[Tuple[str, str]]]:
    """(текст, [(файл, подпись)]) отчёта r. Пустой текст и нет файлов — сказать нечего."""
    lang = r.get("til", "uz")
    uz = lang == "uz"
    chasti, fayly = [], []
    for b in r["bloklar"]:
        fayl = r["format"] in ("excel", "ikkalasi") and BLOKLAR[b][2]
        # текстом — если просили текст, или раздел файлом не бывает: иначе молча пропал бы
        if r["format"] in ("matn", "ikkalasi") or not fayl:
            txt = (tekst_bloka(b, db, cfg, r["top"], lang) or "").strip()
            if txt:
                chasti.append(txt)
        if fayl:
            try:
                p = fayl_bloka(b, db, cfg, lang, "{}-{}".format(r["id"], b))
            except SystemExit:                       # пустой список — excel.py говорит так
                p = None
            if p:
                fayly.append((p, BLOKLAR[b][1 if uz else 0]))
    if not chasti and not fayly:
        return "", []
    shapka = "📋 " + (r.get("sarlavha") or r["nom"])
    return "\n\n".join([shapka] + chasti), fayly


def kuski(text: str, n: int = MAX_TG) -> List[str]:
    """Длинный текст — на сообщения по абзацам; Telegram режет на 4096."""
    out, cur = [], ""
    for p in text.split("\n\n"):
        while len(p) > n:
            if cur:
                out.append(cur)
                cur = ""
            out.append(p[:n])
            p = p[n:]
        if cur and len(cur) + 2 + len(p) > n:
            out.append(cur)
            cur = p
        else:
            cur = cur + "\n\n" + p if cur else p
    if cur:
        out.append(cur)
    return out


def otpravit(r: Dict, db: str, cfg: Dict, chat) -> str:
    """Собрать и отправить в группу от агента r["kim"]. Возвращает, что ушло."""
    from src.taminot.agents import BOSHLIQ, BY_KEY, tg
    agent = BY_KEY.get(r.get("kim", "boshliq"), BOSHLIQ)
    tekst, fayly = sobrat(r, db, cfg)
    if not tekst:
        return "нечего сказать"
    soobsh = kuski(tekst)
    for k in soobsh:
        tg.say(chat, agent, k)
    for p, podp in fayly:
        tg.say_document(chat, agent, p, podp)
    return "отправлен: {} сообщ., {} файл.".format(len(soobsh), len(fayly))
