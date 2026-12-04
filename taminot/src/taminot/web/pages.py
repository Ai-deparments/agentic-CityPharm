"""Разделы дашборда про поставщиков, цены, товары, план и правила.

Importers: taminot.web.state.collect.

Всё считается из таблиц purchases и billz_supplier_orders, которые
наполняет адаптер учёта (сейчас ingest/demo.py) при каждой выгрузке. Таблица ox_supplier_debts
бывает только в базе из учёта OX — тогда долги берутся из неё. Список поставщиков не
заведён руками: кто появился в приходах Billz — тот и в таблице, так что
страница меняется вместе с данными. Чего в данных нет — не выдумываем,
а пишем словами, почему не посчитано (закон 9).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from statistics import median
from typing import Callable, Dict, List

from ..core import coverage as cov
from ..core import demand as dem
from ..core import dolg as DL
from ..core.order import terms
from ..core.money import ZERO, money, plural, round_to
from ..db import queries as q
from ..db import sroki as SR
from ..db import yetkazish as YK
from ..db.orders import unknown_supplier

T = Callable[[str, str], str]
NONE = {"raw": None, "fmt": "—"}


def _has(con, table: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                       (table,)).fetchone() is not None


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days


def _batches(con) -> Dict[str, List[Dict]]:
    """Приходы по товару (ключ склейки дублей) и дню: средневзвешенная цена партии."""
    rows = con.execute("""
        SELECT {key} AS id, MAX(i.name_raw) AS name, p.purchase_date AS d,
               s.name AS supplier, SUM(p.qty) AS qty, SUM(p.qty * p.price_uzs) AS total
        FROM purchases p JOIN items i ON i.id = p.item_id
        JOIN suppliers s ON s.id = p.supplier_id
        GROUP BY {key}, p.purchase_date, s.name
        ORDER BY p.purchase_date, s.name""".format(key=q.MERGE_KEY)).fetchall()
    out: Dict[str, List[Dict]] = defaultdict(list)
    for r in rows:
        qty = money(r["qty"])
        if qty <= ZERO:
            continue
        out[r["id"]].append({"name": r["name"] or "", "d": r["d"], "supplier": r["supplier"],
                             "qty": qty, "total": money(r["total"]),
                             "price": money(r["total"]) / qty})
    return out


def _by_day(bs: List[Dict], several: str) -> List[Dict]:
    """Партии товара по дням: в один день от разных поставщиков — одна точка.

    Цена дня — средневзвешенная (Σ сумма / Σ кол-во). Раньше «последняя
    партия» и «предыдущая» брались из списка, где партии одного дня от
    двух поставщиков шли в случайном порядке: товар «дорожал» или
    «дешевел» от того, какую строку SQLite отдал последней.
    several — подпись поставщика, когда их в этот день несколько.
    """
    days: Dict[str, Dict] = {}
    for b in bs:
        d = days.setdefault(b["d"], {"d": b["d"], "name": b["name"], "qty": ZERO,
                                     "total": ZERO, "sups": []})
        d["qty"] += b["qty"]
        d["total"] += b["total"]
        if b["supplier"] not in d["sups"]:
            d["sups"].append(b["supplier"])
    out = []
    for k in sorted(days):
        x = days[k]
        x["price"] = x["total"] / x["qty"]
        x["supplier"] = x["sups"][0] if len(x["sups"]) == 1 else several
        x["one"] = len(x["sups"]) == 1
        out.append(x)
    return out


def _suspect(base: Decimal, last: Decimal) -> bool:
    """Цена-опечатка в учёте: база почти ноль или ниже последней в 10+ раз.
    Такой «рост» на тысячи процентов — не подорожание, а ошибка в приходе
    (или смена единицы: пачка против штуки). Строку не прячем, только
    помечаем — пусть человек проверит приход в учёте."""
    return bool(base <= Decimal("1") or last > base * 10)


def _merge_by_name(rows: List[Dict], sums) -> List[Dict]:
    out: Dict[str, Dict] = {}
    for r in rows:
        k = r.get("name")
        if k not in out:
            out[k] = dict(r)
            continue
        o = out[k]
        for f in sums:
            o[f] = (o.get(f) or 0) + (r.get(f) or 0)
        if r.get("oldest") and (not o.get("oldest") or r["oldest"] < o["oldest"]):
            o["oldest"] = r["oldest"]
        if r.get("nearest_due") and (not o.get("nearest_due") or r["nearest_due"] < o["nearest_due"]):
            o["nearest_due"] = r["nearest_due"]
        if r.get("phone"):
            o["phone"] = ",".join(p for p in (o.get("phone") or "", r["phone"]) if p)
    return list(out.values())


def _sroki(t: T, m, D, today: str, srz: Dict, nakl: Dict, opl: Dict, opl_s, za_dney: int, ox: bool) -> Dict:
    """Сроки оплаты, накладные с долгом и история оплат — для «Долгов» и карточки.

    Всё по имени поставщика. Срок назначает человек (db/sroki.py), счёт —
    core/dolg.py. Даты оплат — дни выгрузок, которые их заметили: сами
    даты платежей OX не отдаёт, так и пишем.
    """
    st_t = {DL.PROSROCHEN: t("срок прошёл", "muddati oʻtgan"), DL.SEGODNYA: t("срок сегодня", "muddat bugun"),
            DL.SKORO: t("срок близко", "muddat yaqin"), DL.POZZHE: t("срок назначен", "muddat belgilangan"),
            DL.OPLACHEN: t("к сроку оплачено", "muddatgacha toʻlangan")}
    kak_t = {DL.OPLATA: t("оплата", "toʻlov"), DL.OTMENA: t("оплату отменили", "toʻlov bekor qilingan"),
             DL.ZAKRYTA: t("накладная закрыта: оплатили до конца или вернули товар",
                           "yukxat yopilgan: toʻliq toʻlangan yoki tovar qaytarilgan")}
    sroki = {}
    for name, v in srz.items():
        s = v["srok"]
        sroki[name] = {"id": s.id, "date": D(s.srok), "iso": s.srok[:10], "summa": m(s.summa),
                       "ostalos": m(v["ostalos"]), "oplacheno": m(v["oplacheno"]), "dolg": m(v["dolg"]),
                       "stadiya": v["stadiya"], "stadiya_t": st_t[v["stadiya"]], "dney": v["dney"],
                       "primechanie": s.primechanie, "sozdano": D(s.sozdano[:10]) if s.sozdano else "—",
                       "napomnili": s.napomnili or ""}
    docs = {name: [{"doc": x.get("import_id") or "", "date": D(str(x["import_time"])[:10]) if x.get("import_time") else "—",
                    "days": _days(str(x["import_time"])[:10], today) if x.get("import_time") else 0,
                    "debt": m(x.get("debt")), "paid": m(x.get("paid")), "left": m(x.get("outstanding"))}
                   for x in xs] for name, xs in nakl.items()}
    hist = {name: [{"date": D(str(x["zamecheno"])[:10]), "iso": str(x["zamecheno"]), "doc": x.get("import_id") or "",
                    "doc_date": D(str(x["import_time"])[:10]) if x.get("import_time") else "",
                    "summa": m(x.get("summa")), "kak": x.get("kak"), "kak_t": kak_t.get(x.get("kak"), x.get("kak"))}
                   for x in xs] for name, xs in opl.items()}
    since = D(str(opl_s)[:10]) if opl_s else ""
    return {
        "sroki": sroki, "za_dney": za_dney, "nakladnye": docs, "oplaty": hist,
        "srok_n": sum(1 for v in srz.values() if v["stadiya"] in DL.BLIZKO),
        # прошедшие сроки, которые назначили люди: OX своих сроков не знает,
        # и плитка «Просрочено» без этой строки показывала бы ноль
        "srok_prosr": m(sum((v["ostalos"] for v in srz.values() if v["stadiya"] == DL.PROSROCHEN), ZERO)),
        "srok_prosr_n": sum(1 for v in srz.values() if v["stadiya"] == DL.PROSROCHEN),
        "oplaty_note": (t("Историю оплат OX не отдаёт: видно только, сколько оплачено по накладной сейчас. "
                          "Поэтому сравниваем выгрузки — дата у оплаты тот день, когда выгрузка её заметила, "
                          "а не день платежа. Копим с {}.",
                          "OX toʻlovlar tarixini bermaydi: faqat yukxat boʻyicha hozir qancha toʻlangani koʻrinadi. "
                          "Shuning uchun yuklamalarni solishtiramiz — toʻlov sanasi uni yuklama sezgan kun, "
                          "toʻlov kuni emas. {} dan yigʻamiz.").format(since) if since else
                        t("Историю оплат OX не отдаёт: видно только, сколько оплачено по накладной сейчас. "
                          "Она начнёт копиться со следующей выгрузки из OX.",
                          "OX toʻlovlar tarixini bermaydi: faqat yukxat boʻyicha hozir qancha toʻlangani koʻrinadi. "
                          "Tarix OXdan keyingi yuklamadan yigʻila boshlaydi.")) if ox else
                       t("Истории оплат у учёта нет — только отметка «оплачено» у заказа.",
                         "Hisob tizimida toʻlovlar tarixi yoʻq — faqat buyurtmadagi «toʻlangan» belgisi."),
    }


def build(db_path: str, lang: str, m, n, D, order, abc, dead, cfg: Dict) -> Dict:
    """m — сумма {raw, fmt}, n — количество, D — дата словами."""
    t: T = (lambda ru, uz: uz) if lang == "uz" else (lambda ru, uz: ru)
    con = q.connect(db_path)
    try:
        ox = _has(con, "ox_supplier_debts")
        if not _has(con, "billz_supplier_orders") and not ox:
            return {}
        batches = _batches(con)
        orders = [dict(r) for r in con.execute("SELECT * FROM billz_supplier_orders")] \
            if _has(con, "billz_supplier_orders") else []
        ox_debts = [dict(r) for r in con.execute(
            "SELECT d.*, s.name FROM ox_supplier_debts d LEFT JOIN suppliers s ON s.id = d.supplier_id "
            "WHERE d.total != 0")] if ox else []
        sup_rows = [dict(r) for r in con.execute("SELECT id, name, debt_uzs, phone FROM suppliers")]
        stock = q.stock_by_item(con)
        s30 = q.sold_qty(con, 30)
        s14 = q.sold_qty(con, 14)
        stock_date = q.latest_stock_date(con)
        za_dney = SR.za_dney(cfg)
        srz = SR.srez(con, date.today(), za_dney)
        nakl = SR.nakladnye(con)
        opl = SR.oplaty(con)
        opl_s = SR.istoriya_s(con)
    finally:
        con.close()
    # Одно имя — одна строка. Приходы и долги собираются по имени, и два
    # поставщика с одинаковым именем (так бывает с карточками «без
    # поставщика») иначе показали бы одни и те же закупки дважды.
    sup_rows = _merge_by_name(sup_rows, ("debt_uzs",))
    # Минус в долге — наш аванс поставщику. Строкой долга он не идёт,
    # но и молча пропадать не должен. Склейка по имени и округление — в
    # DL.ox_kartochki, те же, что в календаре платежей: две карточки
    # одного поставщика (+5 млн долга, −1 млн аванса) — это «долг 4 млн»,
    # а не «долг 5 млн и аванс 1 млн» (ревью 24.10).
    ox_debts, adv = DL.ox_kartochki(ox_debts)
    advance = {"n": len(adv), "sum": sum((-d["total"] for d in adv), ZERO)}
    # Приходы без поставщика в учёте: показываем словами, а не прочерком.
    nobody = t("Не указан в учёте", "Hisob tizimida koʻrsatilmagan")
    for bs in batches.values():
        for b in bs:
            if b["supplier"] in ("—", "", None):
                b["supplier"] = nobody
    for srow in sup_rows:
        if srow["name"] in ("—", ""):
            srow["name"] = nobody
    sup_of_item = {pid: bs[-1]["supplier"] for pid, bs in batches.items()}
    today = date.today().isoformat()
    out: Dict = {}

    # ── подорожало: последний день закупки дороже предыдущего ──
    several = t("несколько поставщиков", "bir nechta yetkazib beruvchi")
    series = {pid: _by_day(bs, several) for pid, bs in batches.items()}
    up = []
    for pid, bs in series.items():
        if len(bs) < 2:
            continue
        prev, last = bs[-2], bs[-1]
        if prev["price"] <= ZERO or last["price"] <= prev["price"] * Decimal("1.005"):
            continue
        diff = last["price"] - prev["price"]
        up.append({"name": last["name"], "supplier": last["supplier"],
                   "prev_date": D(prev["d"]), "prev": m(prev["price"]),
                   "last_date": D(last["d"]), "last": m(last["price"]),
                   "diff": m(diff), "pct": n(diff / prev["price"] * 100, 1),
                   "suspect": _suspect(prev["price"], last["price"]),
                   "extra": m(diff * last["qty"]), "_extra": diff * last["qty"],
                   "_one": last["one"]})
    # По деньгам, а не по проценту: +900% на мелочи за 3 тысячи важно
    # меньше, чем +4% на ходовом товаре партиями. Ошибки прихода — в конец.
    up.sort(key=lambda r: (r["suspect"], -r["_extra"]))
    # Опечатки в сумму «сверху» не входят: рост с 1 сума до 40 000 — не
    # переплата, а ошибка прихода (найдено 24.10.2026).
    extra = sum((r["_extra"] for r in up if not r["suspect"]), ZERO)
    up_bad = sum(1 for r in up if r["suspect"])
    out["qimmat"] = {
        "text": (t("Последняя закупка дороже предыдущей у {} {}. На последних партиях это {} сверху.",
                   "{} ta{} tovarning oxirgi xaridi oldingisidan qimmat. Oxirgi partiyalarda bu {} ortiqcha.")
                 .format(len(up) - up_bad, t(plural(len(up) - up_bad, "товара", "товаров", "товаров"), ""),
                         m(extra)["fmt"]) if len(up) > up_bad else
                 t("Ни один товар в последней закупке не подорожал.",
                   "Oxirgi xaridda birorta tovar qimmatlamagan."))
        + (t("\nЕщё у {} {} прошлая цена в учёте похожа на ошибку (почти ноль или в 10+ раз ниже) — "
             "их рост не настоящий и в сумму не входит, проверьте приход в учёте.",
             "\nYana {} ta{} tovarda hisob tizimidagi oldingi narx xatoga oʻxshaydi (deyarli nol yoki 10+ marta past) — "
             "bu oʻsish haqiqiy emas va summaga kirmaydi, hisob tizimidagi kirimni tekshiring.").format(
               up_bad, t(plural(up_bad, "товара", "товаров", "товаров"), ""))
           if up_bad else ""),
        "rows": [{k: v for k, v in r.items() if not k.startswith("_")} for r in up],
    }
    up_by_sup: Dict[str, int] = defaultdict(int)
    for r in up:
        if r["_one"] and not r["suspect"]:   # «несколько поставщиков» — не поставщик
            up_by_sup[r["supplier"]] += 1
    # Поднимал ли поставщик цену за год сам: партии одного товара у
    # одного поставщика подряд. «Последняя партия против прошлой»
    # этого не говорит — 24.10 агент прочитал там 0 и сказал «товар за
    # год не дорожал», хотя у поставщика он рос от партии к партии.
    up_year_by_sup: Dict[str, int] = defaultdict(int)
    for pid, bs in batches.items():
        po_post: Dict[str, List] = defaultdict(list)
        for b in bs:
            po_post[b["supplier"]].append(b["price"])
        for sup, ceny in po_post.items():
            if any(a > ZERO and b > a * Decimal("1.005") and not _suspect(a, b)
                   for a, b in zip(ceny, ceny[1:])):
                up_year_by_sup[sup] += 1

    # ── референтные цены: минимум за год против последней ──
    ref = []
    for pid, bs in batches.items():
        lo = min(bs, key=lambda b: (b["price"], b["d"]))
        qty = sum((b["qty"] for b in bs), ZERO)
        last = series[pid][-1]["price"]
        ref.append({"name": bs[-1]["name"], "supplier_min": lo["supplier"],
                    "min": m(lo["price"]), "max": m(max(b["price"] for b in bs)), "last": m(last),
                    "avg": m(sum((b["total"] for b in bs), ZERO) / qty), "n": len(bs),
                    "over": n((last - lo["price"]) / lo["price"] * 100 if lo["price"] > ZERO else ZERO, 1),
                    "suspect": _suspect(lo["price"], last)})
    ref.sort(key=lambda r: (-r["over"]["raw"], r["name"]))
    over_n = sum(1 for r in ref if r["over"]["raw"] > 0)
    out["ref"] = {
        "text": t("Референтная цена — самая низкая закупка за год. У {} товаров из {} последняя закупка выше неё.",
                  "Referent narx — yil davomidagi eng past xarid narxi. {1} ta tovardan {0} tasida oxirgi xarid undan yuqori.")
        .format(over_n, len(ref)),
        "rows": ref,
    }

    # ── долги в обе стороны: кто кому должен (core/dolg.py) ──
    # До 26.10.2026 считали только «мы должны», а переплату и возврат
    # товара после оплаты молча отбрасывали. Теперь каждый заказ даёт
    # остаток в одну из сторон, а по поставщику они зачитываются.
    why_t = {DL.UNPAID: t("оплачено меньше суммы", "summadan kam toʻlangan"),
             DL.OVERPAID: t("переплатили", "ortiqcha toʻlangan"),
             DL.RETURNED: t("вернули товар после оплаты", "toʻlovdan keyin tovar qaytarilgan"),
             DL.ADVANCE: t("оплатили, а товар в учёте не принят — либо едет, либо приняли другим заказом: проверить",
                           "toʻlangan, lekin tovar hisob tizimida qabul qilinmagan — yoʻlda yoki boshqa buyurtma bilan "
                           "qabul qilingan: tekshiring")}
    # Вернули весь заказ после оплаты — частое исправление ошибки в учёте.
    ves_t = t("вернули весь заказ после оплаты — проверить, не исправление ли в учёте",
              "toʻlovdan keyin butun buyurtma qaytarilgan — hisob tizimidagi tuzatish emasligini tekshiring")
    zk = DL.iz_billz(orders)
    ost = DL.ostatki(zk)
    sv = DL.svod(ost)
    # «Квиты» — только у того, по чьим заказам есть отметки. Приход без
    # заказа поставщику в учёте оплат не несёт вовсе.
    n_zak: Dict[str, int] = defaultdict(int)
    for z in zk:
        if z.kind != DL.VOZVRAT:
            n_zak[z.supplier] += 1
    it = DL.itogi(sv)
    # Под вопросом — аванс без приёмки и весь заказ, возвращённый после
    # оплаты: строки показываем, но в итоги и в зачёт они не входят.
    vop = [o for o in ost if o.vopros]
    s_vop = sum((o.amount for o in vop), ZERO)
    n_adv = sum(1 for o in vop if o.why == DL.ADVANCE)
    n_ves = sum(1 for o in vop if o.ves)
    debt_rows = []
    for o in ost:
        z = o.zakaz
        # sum — сумма заказа целиком, returned — сколько из неё вернули
        # товаром: «сумма 0» у заказа, возвращённого после оплаты, читалась
        # как пустой заказ.
        debt_rows.append({
            "supplier": z.supplier, "date": D(o.since), "order": z.doc,
            "sum": m(z.total), "returned": m(z.returned),
            "paid": m(money(z.paid) - money(z.refunded)), "left": m(o.amount),
            "days": _days(o.since, today) if o.since else 0,
            "side": o.side, "why": o.why, "why_t": ves_t if o.ves else why_t[o.why], "ves": o.ves,
            "vopros": o.vopros})
    # check — под вопросом у поставщика: в we/they и в итог не входит.
    by_sup = [{"supplier": x.name, "we": m(x.my), "they": m(x.on), "net": m(x.left), "side": x.side,
               "check": m(x.vopros)}
              for x in sv]
    unpaid_by = {x.name: x.net for x in sv if x.net > ZERO}
    owed_by = {x.name: -x.net for x in sv if x.net < ZERO}
    vop_by = {x.name: x.vopros for x in sv if x.vopros > ZERO}
    billz_debt = sum((money(s["debt_uzs"]) for s in sup_rows), ZERO)
    unpaid, owed = it["my"], it["on"]
    if ox:
        # OX сам ведёт долг перед поставщиком по накладным: сумма, просрочка
        # и давность. Поля строки те же, что у учёта, смысл другой (kind=ox):
        # order — число накладных, paid — просрочено, left — старше 90 дней.
        # Шапка — сумма тех же строк, что в таблице; каждая карточка уже до
        # сума (DL.ox_kartochki). Раньше шапка шла из справочника
        # поставщиков (а он не округлён и мог включать авансы), и итог не
        # сходился со строками на пару сум.
        debt_total = sum((d["total"] for d in ox_debts), ZERO)
        overdue = sum((d["overdue"] for d in ox_debts), ZERO)
        old90 = sum((d["b90_plus"] for d in ox_debts), ZERO)
        rows = [{"supplier": d["name"], "date": D(d["oldest"]) if d["oldest"] else "—",
                 "order": str(d.get("docs") or ""), "sum": m(d["total"]), "paid": m(d["overdue"]),
                 "left": m(d["b90_plus"]), "days": _days(d["oldest"], today) if d["oldest"] else 0,
                 "side": DL.MY}
                for d in ox_debts]
        rows.sort(key=lambda r: -r["sum"]["raw"])
        # Аванс OX — тот же «поставщик должен нам», что у учёта: в общую
        # сторону «нам должны», по поставщику — уже после склейки по имени.
        owed = advance["sum"]
        owed_by = {d["name"]: -d["total"] for d in adv}
        by_sup = [{"supplier": r["supplier"], "we": r["sum"], "they": m(ZERO), "net": r["sum"], "side": DL.MY}
                  for r in rows] + \
                 [{"supplier": k, "we": m(ZERO), "they": m(v), "net": m(v), "side": DL.ON}
                  for k, v in sorted(owed_by.items(), key=lambda kv: -kv[1])]
        out["dolgi"] = {
            "kind": "ox", "billz_total": m(debt_total), "unpaid_total": m(overdue),
            "owed_total": m(owed), "we_n": len(rows), "owed_n": advance["n"],
            "note": t("Долг перед поставщиками по OX — {} у {} {}, из него просрочено {}. "
                      "OX считает его по накладным прихода и оплатам в финансах; мы только читаем.",
                      "OX boʻyicha yetkazib beruvchilarga qarz — {} ({} ta{} yetkazib beruvchi), shundan muddati "
                      "oʻtgani {}. OX uni kirim yukxatlari va moliyadagi toʻlovlar boʻyicha hisoblaydi; biz faqat oʻqiymiz.")
            .format(m(debt_total)["fmt"], len(rows),
                    t(plural(len(rows), "поставщика", "поставщиков", "поставщиков"), ""), m(overdue)["fmt"])
            + ("" if any(d["nearest_due"] for d in ox_debts) else t(
                " Сроков оплаты у поставщиков в OX не задано, поэтому просрочки OX не видит. Смотрите на "
                "давность: старше 90 дней — {}.",
                " OXda yetkazib beruvchilar uchun toʻlov muddati belgilanmagan, shuning uchun OX muddati "
                "oʻtganini koʻrmaydi. Eskirganiga qarang: 90 kundan eski — {}.").format(
                m(old90)["fmt"]))
            + (t(" Ещё у {} {} наш аванс {} — это они должны нам, в долг он не входит.",
                 " Yana {} ta{} yetkazib beruvchida bizning avansimiz {} — bu ular bizga qarzdor, qarzga kirmaydi.").format(
                advance["n"], t(plural(advance["n"], "поставщика", "поставщиков", "поставщиков"), ""),
                m(owed)["fmt"]) if advance["n"] else ""),
            "rows": rows, "by_supplier": by_sup,
        }
    else:
        n_my, n_on = it["n_my"], it["n_on"]
        # Пустая база — не «никто никому не должен»: считать не из чего
        # (ревью 26.10). Сюда же попадает клиент на OX до первой выгрузки
        # долгов: таблицы ox_supplier_debts у него ещё нет.
        empty = "" if n_zak else (
            t("Долги из OX ещё не выгружены — после выгрузки здесь будет, кому и сколько мы должны.",
              "Qarzlar OXdan hali yuklanmagan — yuklangandan keyin bu yerda kimga qancha qarzdorligimiz "
              "chiqadi.") if cfg.get("source") == "ox" else
            t("Заказов поставщикам в учёте нет — считать долги не из чего.",
              "Hisob tizimida yetkazib beruvchilarga buyurtmalar yoʻq — qarzlarni hisoblashga asos yoʻq."))
        parts = []
        if n_my:
            parts.append(t("Мы должны {} {} {}.", "{} ta{} yetkazib beruvchiga {} qarzdormiz.").format(
                n_my, t(plural(n_my, "поставщику", "поставщикам", "поставщикам"), ""), m(unpaid)["fmt"]))
        if n_on:
            parts.append(t("{} {} {} нам {}.", "{} ta{} yetkazib beruvchi{} bizga {} qarzdor.").format(
                n_on, t(plural(n_on, "поставщик", "поставщика", "поставщиков"), ""),
                t(plural(n_on, "должен", "должны", "должны"), ""), m(owed)["fmt"]))
        if parts:
            parts.append(t("Это по отметкам оплаты в учёте и уже с зачётом: если у поставщика долги в обе "
                           "стороны, они сложены в одну сумму.",
                           "Bu hisob tizimidagi toʻlov belgilari boʻyicha va oʻzaro hisob bilan: yetkazib beruvchida "
                           "qarz ikki tomonlama boʻlsa, bitta summaga qoʻshilgan."))
        elif empty:
            parts.append(empty)
        elif vop and len(vop) == len(ost):
            parts.append(t("Точных долгов по отметкам учёта нет ни у нас, ни у поставщиков.",
                           "hisob tizimi belgilari boʻyicha aniq qarz yoʻq — na bizda, na yetkazib beruvchilarda."))
        elif debt_rows:
            parts.append(t("С зачётом никто никому не должен: долги в обе стороны у одних и тех же поставщиков "
                           "гасят друг друга.",
                           "Oʻzaro hisob bilan hech kim hech kimga qarzdor emas: bir xil yetkazib beruvchilarda "
                           "ikki tomonlama qarzlar bir-birini yopadi."))
        else:
            parts.append(t("По отметкам оплаты в учёте все принятые заказы оплачены ровно — никто никому "
                           "не должен.",
                           "Hisob tizimidagi toʻlov belgilari boʻyicha barcha qabul qilingan buyurtmalar aniq "
                           "toʻlangan — hech kim hech kimga qarzdor emas."))
        if any(o.side == DL.ON and not o.vopros for o in ost):
            parts.append(t("Поставщик должен нам, когда заплатили больше суммы заказа или вернули товар после "
                           "оплаты, а возврат денег в учёте не отмечен.",
                           "Yetkazib beruvchi bizga qarzdor boʻladi, agar buyurtma summasidan koʻp toʻlangan "
                           "boʻlsa yoki toʻlovdan keyin tovar qaytarilib, pul qaytgani hisob tizimida belgilanmagan boʻlsa."))
        if vop:
            parts.append(t("Под вопросом {} {} на {} — в итоги и зачёт не {}: по отметкам учёта не понять, кто "
                           "кому должен.",
                           "{} ta{} buyurtma ({}) shubhali — natijaga va oʻzaro hisobga kirmaydi{}: hisob tizimi "
                           "belgilaridan kim kimga qarzdorligi tushunarsiz.")
                         .format(len(vop), t(plural(len(vop), "заказ", "заказа", "заказов"), ""), m(s_vop)["fmt"],
                                 t(plural(len(vop), "входит", "входят", "входят"), "")))
        if n_adv:
            parts.append(t("{} {} оплатили, а товар не принят: либо он ещё едет, либо его приняли другим заказом — "
                           "тогда эта оплата закрывает тот заказ.",
                           "{} ta{} buyurtma toʻlangan, lekin tovar qabul qilinmagan: yo hali yoʻlda, yo boshqa "
                           "buyurtma bilan qabul qilingan — unda bu toʻlov oʻsha buyurtmani yopadi.")
                         .format(n_adv, t(plural(n_adv, "заказ", "заказа", "заказов"), "")))
        if n_ves:
            parts.append(t("{} {} вернули целиком после оплаты. Часто так в учёте исправляют ошибку и заводят заказ "
                           "заново — если оплату отметили и на новом заказе, этого долга на самом деле нет. Их "
                           "проверить первыми.",
                           "{} ta{} buyurtma toʻlovdan keyin toʻliq qaytarilgan. hisob tizimida koʻpincha xatoni shunday "
                           "tuzatib, buyurtmani qaytadan kiritishadi — toʻlov yangi buyurtmada ham belgilangan "
                           "boʻlsa, bu qarz aslida yoʻq. Avval shularni tekshiring.")
                         .format(n_ves, t(plural(n_ves, "заказ", "заказа", "заказов"), "")))
        if n_my or n_on or vop:
            parts.append(t("Оплату за границу могут проводить банком мимо учёта — сверить с бухгалтерией.",
                           "Chet elga toʻlov bank orqali hisob tizimidan tashqari oʻtishi mumkin — buxgalteriya bilan "
                           "solishtirish kerak."))
        if cfg.get("source") != "ox":
            parts.append(t("Сам учёт в карточке поставщика долг не ведёт — там ноль, поэтому считаем по заказам.",
                           "Hisob tizimi yetkazib beruvchi kartochkasida qarzni oʻzi yuritmaydi — u yerda nol, shuning "
                           "uchun buyurtmalar boʻyicha hisoblaymiz.") if billz_debt == ZERO else
                         t("В карточках поставщиков в учёте долг — {}: учёт считает его по-своему, сверьте с суммами "
                           "выше.",
                           "Hisob tizimi yetkazib beruvchi kartochkalarida qarz — {}: hisob tizimi uni oʻzicha hisoblaydi, "
                           "yuqoridagi summalar bilan solishtiring.").format(m(billz_debt)["fmt"]))
        # empty — почему считать не из чего; тогда и плитки «—», а не ноль.
        out["dolgi"] = {
            "kind": "billz", "billz_total": m(billz_debt),
            "unpaid_total": NONE if empty else m(unpaid), "owed_total": NONE if empty else m(owed),
            "we_n": n_my, "owed_n": n_on, "check_total": m(s_vop), "check_n": len(vop),
            "note": " ".join(parts), "rows": debt_rows, "by_supplier": by_sup,
            **({"empty": empty} if empty else {}),
        }
    out["dolgi"].update(_sroki(t, m, D, today, srz, nakl, opl, opl_s, za_dney, ox))

    # ── поставщики: кто есть в справочнике Billz или в приходах ──
    agg: Dict[str, Dict] = defaultdict(lambda: {"dates": set(), "bought": ZERO, "units": ZERO, "items": set()})
    for pid, bs in batches.items():
        for b in bs:
            a = agg[b["supplier"]]
            a["dates"].add(b["d"])
            a["bought"] += b["total"]
            a["units"] += b["qty"]
            a["items"].add(pid)
    total_bought = sum((a["bought"] for a in agg.values()), ZERO)
    srows = []
    for s in sup_rows:
        a = agg.get(s["name"]) or {"dates": set(), "bought": ZERO, "units": ZERO, "items": set()}
        ds = sorted(a["dates"])
        gaps = [_days(x, y) for x, y in zip(ds, ds[1:])]
        srows.append({
            "name": s["name"], "deliveries": len(ds),
            "last_date": D(ds[-1]) if ds else "—",
            "days_since": _days(ds[-1], today) if ds else None,
            "avg_gap": n(Decimal(sum(gaps)) / len(gaps), 0) if gaps else NONE,
            "bought": m(a["bought"]), "units": n(a["units"], 0), "items": len(a["items"]),
            "share": n(a["bought"] / total_bought * 100 if total_bought > ZERO else ZERO, 1),
            "unpaid": m(unpaid_by.get(s["name"], ZERO)), "owes_us": m(owed_by.get(s["name"], ZERO)),
            "check": m(vop_by.get(s["name"], ZERO)), "orders": n_zak.get(s["name"], 0),
            "billz_debt": m(s["debt_uzs"]),
            "phones": len([p for p in (s["phone"] or "").split(",") if p.strip()]),
            "price_up": up_by_sup.get(s["name"], 0),
            "price_up_year": up_year_by_sup.get(s["name"], 0),
            "none": s["name"] == nobody or unknown_supplier(s["name"], s["id"]),
        })
    srows.sort(key=lambda r: -(r["bought"]["raw"] or 0))
    lags = []
    for o in orders:
        if o["created_at"] and o["accepted_at"] and (o["accepted_qty"] or 0) > 0:
            try:
                lags.append((datetime.fromisoformat(o["accepted_at"]) -
                             datetime.fromisoformat(o["created_at"])).total_seconds() / 60)
            except ValueError:
                pass
    out["postavshiki"] = {
        "note": t("Закупки за год по приходам учёта: {} поставщиков, всего {}. Новый поставщик появится здесь "
                  "сам после первой выгрузки, где он есть.",
                  "hisob tizimi kirimlari boʻyicha yillik xaridlar: {} ta yetkazib beruvchi, jami {}. Yangi yetkazib "
                  "beruvchi u bor birinchi yuklamadan keyin shu yerda oʻzi paydo boʻladi.")
        .format(len([r for r in srows if r["deliveries"] and not r["none"]]), m(total_bought)["fmt"])
        + "".join(t(" Из них {} ({}%) в учёте записаны без поставщика — по этим приходам не видно, у кого "
                    "брали, и цены поставщиков по ним не сравнить.",
                    " Shundan {} ({}%) hisob tizimida yetkazib beruvchisiz yozilgan — bu kirimlarda kimdan olingani "
                    "koʻrinmaydi va narxlarni solishtirib boʻlmaydi.").format(r["bought"]["fmt"], r["share"]["fmt"])
                  for r in srows if r["none"] and r["deliveries"]),
        "speed": {
            "computable": False,
            "reason": (t("Кто быстрее доставляет — посчитать не из чего. В учёте заказ поставщику заводят в момент "
                         "приёмки: между созданием и приёмкой в среднем {} мин. ({} заказов). Нужна дата, когда "
                         "заказ ушёл поставщику, — например, из инвойсов PI.",
                         "Kim tezroq yetkazishini hisoblashga asos yoʻq. hisob tizimida buyurtma qabul paytida kiritiladi: "
                         "yaratish va qabul orasida oʻrtacha {} daqiqa ({} ta buyurtma). Buyurtma yetkazib "
                         "beruvchiga yuborilgan sana kerak — masalan, PI invoyslardan.")
                       .format(round_to(money(median(lags)), 0), len(lags)) if lags else
                       t("Заказов поставщикам в учёте нет — срок доставки не посчитать.",
                         "Hisob tizimida yetkazib beruvchiga buyurtmalar yoʻq — muddatni hisoblab boʻlmaydi.")),
        },
        "rows": srows,
        "total_bought": m(total_bought), "total_unpaid": m(unpaid), "total_owes_us": m(owed),
    }

    # ── товары ──
    cls = {r["name"]: r["class"] for r in abc.rows}
    lead, safety, _ = terms(cfg)
    trows = []
    for pid, st in stock.items():
        q30 = s30.get(pid, {}).get("qty", ZERO)
        q14 = s14.get(pid, {}).get("qty", ZERO)
        daily = dem.daily_sales(q30, q14).value if (q30 > ZERO or q14 > ZERO) else ZERO
        c = cov.coverage(st["qty"], daily, lead, safety) if daily > ZERO else None
        trows.append({"name": st["name"] or pid, "article": str(pid) if pid != st["name"] else "",
                      "cls": cls.get(st["name"], "—"), "stock": n(st["qty"], 0),
                      "stock_money": m(st["qty"] * st["cost"]), "sold30": n(q30, 0), "daily": n(daily, 2),
                      "days_left": n(c.days_left, 1) if c else NONE,
                      "cost": m(st["cost"]), "price": m(st["price"]),
                      "supplier": sup_of_item.get(pid, "—"),
                      # себестоимость в 10+ раз выше цены продажи — почти наверняка
                      # опечатка в приходе; остаток в деньгах по ней не настоящий
                      "suspect": bool(st["price"] > ZERO and st["cost"] > st["price"] * 10)})
    trows.sort(key=lambda r: -(r["stock_money"]["raw"] or 0))
    out["tovary"] = {"rows": trows}

    # ── план действий: каждый пункт — из расчёта выше ──
    plan = []
    if order.rows:
        # Весь заказ — как в заголовке «заказать N товаров» рядом.
        s_all = sum((money(r["cost_total"]) for r in order.rows), ZERO)
        lost = sum((money(r["lost_profit"]) for r in order.rows), ZERO)
        plan.append({"kind": "order", "urgency": "high",
                     "title": t("Заказать то, что кончается: {} {}",
                                "Tugayotgan {} ta{} tovarni buyurtma qilish").format(
                         len(order.rows), t(plural(len(order.rows), "товар", "товара", "товаров"), "")),
                     "detail": t("Иначе потеряем около {} прибыли. Список — в «Что закупить».",
                                 "Aks holda taxminan {} foyda yoʻqotamiz. Roʻyxat — «Nima xarid qilish»da.")
                     .format(m(lost)["fmt"]),
                     "sum": m(s_all)})
    # В план — только настоящий рост: опечатка цены в учёте не повод звонить
    # поставщику. Число товаров — то же, из которого сложена сумма extra.
    top_up = next((r for r in up if not r["suspect"]), None)
    if top_up:
        plan.append({"kind": "price", "urgency": "mid",
                     "title": t("Поговорить о цене: {} {} дороже прошлой закупки",
                                "Narx haqida gaplashish: {} ta{} tovar qimmatlagan").format(
                         len(up) - up_bad, t(plural(len(up) - up_bad, "товар", "товара", "товаров"), "")),
                     "detail": t("Сильнее всего — {} (+{}%). Показать поставщику референтную цену.",
                                 "Eng koʻp — {} (+{}%). Yetkazib beruvchiga referent narxni koʻrsatish.")
                     .format(top_up["name"], top_up["pct"]["fmt"]),
                     "sum": m(extra)})
    if dead.rows:
        plan.append({"kind": "dead", "urgency": "mid",
                     "title": t("Распродать мёртвый сток: {} {}",
                                "Oʻlik zaxirani sotish: {} ta{} pozitsiya").format(
                         len(dead.rows), t(plural(len(dead.rows), "позиция", "позиции", "позиций"), "")),
                     "detail": t("Сделать скидку или вернуть поставщику — деньги лежат без продаж 60 дней.",
                                 "Chegirma qilish yoki qaytarish — pul 60 kundan beri sotuvsiz yotibdi."),
                     "sum": m(sum((money(r["money"]) for r in dead.rows), ZERO))})
    # Стороны — после зачёта по поставщику, как плитки «Долгов»: одно
    # «мы должны» на весь дашборд. Число заказов — до зачёта, из строк.
    n_unpaid = sum(1 for o in ost if o.side == DL.MY)
    if unpaid > ZERO:
        n_s = len(unpaid_by)
        plan.append({"kind": "debt", "urgency": "low",
                     "title": t("Рассчитаться с поставщиками: мы должны {} {}",
                                "Hisob-kitob: {} ta{} yetkazib beruvchiga qarzdormiz").format(
                         n_s, t(plural(n_s, "поставщику", "поставщикам", "поставщикам"), "")),
                     "detail": t("Сначала сверить с бухгалтерией: в учёте {} {} оплачены не полностью, а за "
                                 "границу платят мимо учёта.",
                                 "Avval buxgalteriya bilan solishtirish: hisob tizimida {} ta{} buyurtma toʻliq "
                                 "toʻlanmagan, chet elga esa hisob tizimidan tashqari toʻlanadi.").format(
                         n_unpaid, t(plural(n_unpaid, "заказ", "заказа", "заказов"), "")),
                     "sum": m(unpaid)})
    if owed > ZERO:
        n_s = len(owed_by)
        plan.append({"kind": "owed", "urgency": "mid",
                     "title": t("Вернуть деньги: {} {} {} нам",
                                "Pulni qaytarish: {} ta{} yetkazib beruvchi{} bizga qarzdor").format(
                         n_s, t(plural(n_s, "поставщик", "поставщика", "поставщиков"), ""),
                         t(plural(n_s, "должен", "должны", "должны"), "")),
                     "detail": (t("В OX у них наш аванс: заплатили больше, чем получили товара. Сверить с "
                                  "бухгалтерией, потом забрать товаром или деньгами либо зачесть в следующий заказ.",
                                  "OXda ularda bizning avansimiz: olingan tovardan koʻp toʻlangan. Buxgalteriya bilan "
                                  "solishtirib, tovar yoki pul bilan olish yoxud keyingi buyurtmaga hisoblash.")
                                if ox else
                                t("Переплатили или вернули товар после оплаты, а возврат денег не отмечен. "
                                  "Сверить с бухгалтерией, потом попросить вернуть деньги или зачесть в "
                                  "следующий заказ.",
                                  "Ortiqcha toʻlangan yoki toʻlovdan keyin tovar qaytarilgan, pul qaytgani "
                                  "belgilanmagan. Buxgalteriya bilan solishtirib, pulni qaytarishni yoki "
                                  "keyingi buyurtmaga hisoblashni soʻrash.")),
                     "sum": m(owed)})
    if vop:
        # Под вопросом — отдельным пунктом и без зелёной суммы: пока не
        # проверили, это не «поставщик должен нам» (core/dolg.py).
        n_v = len(vop)
        plan.append({"kind": "check", "urgency": "mid",
                     "title": t("Проверить {} {} под вопросом", "Shubhali {} ta{} buyurtmani tekshirish").format(
                         n_v, t(plural(n_v, "заказ", "заказа", "заказов"), "")),
                     "detail": " ".join(x for x in (
                         t("{} {} оплатили, а товар не принят: если едет — дождаться приёмки, если его приняли "
                           "другим заказом — оплата закрывает тот заказ.",
                           "{} ta{} buyurtma toʻlangan, tovar qabul qilinmagan: yoʻlda boʻlsa — qabulni kutish, "
                           "boshqa buyurtma bilan qabul qilingan boʻlsa — toʻlov oʻsha buyurtmani yopadi.").format(
                             n_adv, t(plural(n_adv, "заказ", "заказа", "заказов"), "")) if n_adv else "",
                         t("{} {} вернули целиком после оплаты: если заказ завели заново и оплату отметили на "
                           "новом, долга нет.",
                           "{} ta{} buyurtma toʻlovdan keyin toʻliq qaytarilgan: buyurtma qaytadan kiritilib, "
                           "toʻlov yangisida belgilangan boʻlsa, qarz yoʻq.").format(
                             n_ves, t(plural(n_ves, "заказ", "заказа", "заказов"), "")) if n_ves else "",
                         t("Сверить с бухгалтерией — пока не проверили, в расчёты они не входят.",
                           "Buxgalteriya bilan solishtirish — tekshirilmaguncha hisob-kitobga kirmaydi."),
                     ) if x),
                     "sum": m(s_vop)})
    stale = _days(stock_date, today) if stock_date else None
    if stale is not None and stale > 1:
        plan.append({"kind": "data", "urgency": "high" if stale > 3 else "mid",
                     "title": t("Обновить выгрузку учёта", "hisob tizimi yuklamasini yangilash"),
                     "detail": t("Остаткам {} дн. — расчёты выше могут отставать.",
                                 "Qoldiqlar {} kunlik — yuqoridagi hisoblar orqada qolishi mumkin.").format(stale),
                     "sum": None})
    out["plan"] = {"rows": plan}

    # ── филиалы и сроки поставщиков (просьба клиента 27.10) ──
    con = q.connect(db_path)
    try:
        try:
            out["filialy"] = _filialy(con, t, m, n, D)
        except Exception as exc:                  # раздел не валит страницу
            out["filialy"] = {"rows": [], "error": str(exc)[:200]}
        obshiy = terms(cfg)[0]
        out["yetkazish"] = {
            "obshiy": obshiy,
            "rows": [{"id": r["id"], "name": r["name"], "days": r["days"], "prihodov": r["prihodov"],
                      "tovarov": r["tovarov"], "last": D(r["last"]) if r["last"] else "—",
                      "deystvuet": r["days"] or obshiy}
                     for r in YK.spisok(con) if not str(r["id"]).startswith("name:")],
            "min": YK.MIN_DNEY, "max": YK.MAX_DNEY,
        }
    finally:
        con.close()

    # ── правила ──
    # Что можно менять из дашборда, в каких границах и что показывать —
    # решает web/nastroyki.py, здесь только раскладываем.
    from . import nastroyki
    out["qoidalar"] = {
        "settings": nastroyki.stranica(cfg.get("client") or "citypharm", lang),
        "laws": [
            t("Числа считает код, ИИ только пишет текст. Числа нет в расчёте — уходит шаблон.",
              "Raqamlarni kod hisoblaydi, sunʼiy intellekt faqat matn yozadi. Hisobda yoʻq raqam — shablon ketadi."),
            t("Учётную систему только читаем, ничего в ней не меняем.",
              "Hisob tizimini faqat oʻqiymiz, unda hech narsani oʻzgartirmaymiz."),
            t("Ни одного заказа без подтверждения человека. Крупный — только директор.",
              "Inson tasdigʻisiz birorta buyurtma yoʻq. Kattasi — faqat direktor."),
            t("Агент сам поставщику не пишет — письмо отдаёт снабженцу.",
              "Agent yetkazib beruvchiga oʻzi yozmaydi — xatni taʼminotchiga beradi."),
            t("Нет данных — говорим «не посчитано», а не подставляем.",
              "Maʼlumot yoʻq — «hisoblanmagan» deymiz, oʻylab topmaymiz."),
        ],
    }
    return out


FILIAL_DNEY = 30
FILIAL_MERTVO_DNEY = 60


def _filialy(con, t: T, m, n, D) -> Dict:
    """Статистика по филиалам: остаток, продажи и прибыль за 30 дней, что
    кончилось при спросе, что лежит без движения 60 дней. По точкам Billz
    (stores), те же снимки остатков и продажи, что в остальных разделах."""
    start, end = q.window(con, FILIAL_DNEY)
    start60, _ = q.window(con, FILIAL_MERTVO_DNEY)
    stores = [dict(r) for r in con.execute("SELECT id, name FROM stores ORDER BY name")]
    prod = {}
    for r in con.execute("""
            SELECT s.store_id AS st, {key} AS id, MAX(i.name_raw) AS name, SUM(s.qty) AS qty,
                   SUM(s.total) AS rev, SUM(s.cost) AS cost, COUNT(s.cost) AS n_cost, COUNT(*) AS n
            FROM sales s LEFT JOIN items i ON i.id = s.item_id
            WHERE s.sale_date >= ? AND s.sale_date < ?
            GROUP BY s.store_id, {key}""".format(key=q.MERGE_KEY), (start, end)):
        prod.setdefault(r["st"], {})[r["id"]] = dict(r)
    sold60 = {}
    for r in con.execute("""
            SELECT DISTINCT s.store_id AS st, {key} AS id FROM sales s LEFT JOIN items i ON i.id = s.item_id
            WHERE s.sale_date >= ? AND s.sale_date < ? AND s.qty > 0""".format(key=q.MERGE_KEY), (start60, end)):
        sold60.setdefault(r["st"], set()).add(r["id"])
    rows, vsego_rev = [], ZERO
    for st in stores:
        ost = q.stock_by_item(con, store_id=st["id"])
        sp = prod.get(st["id"], {})
        qty = sum((money(v["qty"]) for v in ost.values() if money(v["qty"]) > ZERO), ZERO)
        summa = sum((money(v["qty"]) * money(v["cost"] or 0) for v in ost.values()
                     if money(v["qty"]) > ZERO), ZERO)
        rev = sum((money(v["rev"] or 0) for v in sp.values()), ZERO)
        sotildi = sum((money(v["qty"] or 0) for v in sp.values()), ZERO)
        cost_ok = all(v["n_cost"] == v["n"] for v in sp.values())
        cost = sum((money(v["cost"] or 0) for v in sp.values()), ZERO)
        tugagan = [k for k, v in sp.items() if money(v["qty"] or 0) > ZERO
                   and money((ost.get(k) or {}).get("qty") or 0) <= ZERO]
        mertvo = [(k, v) for k, v in ost.items() if money(v["qty"]) > ZERO
                  and k not in sold60.get(st["id"], set())]
        mertvo_sum = sum((money(v["qty"]) * money(v["cost"] or 0) for _, v in mertvo), ZERO)
        top = sorted(sp.values(), key=lambda v: -money(v["rev"] or 0))[:5]
        if not ost and not sp:
            continue
        # Точка без продаж за 60 дней — склад, а не магазин: «лежит без
        # движения» там — весь остаток, и мёртвым стоком его не зовём.
        sklad = not sold60.get(st["id"])
        vsego_rev += rev
        rows.append({
            "id": st["id"], "name": st["name"],
            "pozitsiy": sum(1 for v in ost.values() if money(v["qty"]) > ZERO),
            "ostatok_dona": n(qty), "ostatok_sum": m(round_to(summa, 0)),
            "prodano_dona": n(sotildi), "vyruchka": m(round_to(rev, 0)),
            "pribyl": m(round_to(rev - cost, 0)) if sp and cost_ok else {"raw": None, "fmt": "—"},
            "v_den": m(round_to(rev / FILIAL_DNEY, 0)),
            "tugagan": len(tugagan),
            "sklad": sklad,
            "mertvo_pozitsiy": None if sklad else len(mertvo),
            "mertvo_sum": {"raw": None, "fmt": "—"} if sklad else m(round_to(mertvo_sum, 0)),
            "top": [{"name": v["name"] or v["id"], "qty": n(money(v["qty"] or 0)),
                     "vyruchka": m(round_to(money(v["rev"] or 0), 0))} for v in top],
            "_rev": rev,
        })
    for r in rows:
        r["dolya"] = n(round_to(r.pop("_rev") / vsego_rev * 100, 1)) if vsego_rev > ZERO else n(ZERO)
    rows.sort(key=lambda r: -(r["vyruchka"]["raw"] or 0))
    return {"rows": rows, "dney": FILIAL_DNEY, "mertvo_dney": FILIAL_MERTVO_DNEY,
            "s": D(start), "po": D(end), "vsego": m(round_to(vsego_rev, 0))}
