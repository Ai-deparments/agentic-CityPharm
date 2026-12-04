"""Заявка на закупку: официальная бумага по кнопке «Тасдиқлаш».

Importers: src/taminot/agents/hujjatchi.py, scripts/document.py,
           src/taminot/web/server.py (кнопка на дашборде)

Почему документ, а не заказ. Пока никто не знает, что кнопка должна
делать по-настоящему — заявку поставщику, приход в учёте или письмо.
Компания скажет, когда увидит бумагу. До тех пор кнопка делает
документ: ничего не ломается, показать можно уже завтра.

Чем эта заявка отличается от обычной. В ней есть раздел «Основание» —
почему заказано именно столько. Обычная накладная этого не содержит,
и именно это нам и продаёт: не «закажите 89 штук», а «продаётся 5,21
в день, остатка на 3,5 дня, везут 21 день, без заказа простой 17 дней
и потеря 12,7 млн».

Все суммы приходят посчитанными из core/ и печатаются через money.fmt.
Здесь не складывают и не делят — закон 9 CLAUDE.md.
"""
from __future__ import annotations

import datetime
import html
import os
import re
import subprocess
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional

from ..core.money import ZERO, fmt, money, qty as q_fmt, round_to, to_som
from ..core.propis import uzs, uzs_uz

MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря")

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def date_ru(d: datetime.date) -> str:
    return "{} {} {} г.".format(d.day, MONTHS[d.month - 1], d.year)


# ─────────────────────── язык бланка ───────────────────────
#
# Словарь, а не второй шаблон: две копии вёрстки разъедутся на первой
# же правке, и расхождение заметят на подписи, когда в узбекском
# бланке не окажется строки, добавленной в русский.

OYLAR = ("yanvar", "fevral", "mart", "aprel", "may", "iyun",
         "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr")


def date_uz(d: datetime.date) -> str:
    return "{}-{} {} y.".format(d.day, OYLAR[d.month - 1], d.year)


SLOVA = {
    "ru": {
        "kind": "ЗАЯВКА НА ЗАКУПКУ",
        "signers": ["Составил", "Проверил", "Утвердил"],
        "kind_po": "ЗАКАЗ ПОСТАВЩИКУ",
        "signers_po": ["Заказал", "Утвердил"],
        "foot_po": ("Просим подтвердить наличие, цену и срок поставки "
                    "ответным сообщением. Заказ вступает в силу после "
                    "подписи уполномоченного лица."),
        "ot": "от",
        "buyer": "Заказчик",
        "supplier": "Поставщик",
        "lead": "Срок поставки",
        "days": "дн.",
        "cnt": "Позиций",
        "basis_meta": "Основание: расчёт агента Taminot",
        "th": ["№", "Артикул", "Наименование", "Ед.", "Кол-во",
               "Цена, сум", "Сумма, сум"],
        "total": "ИТОГО",
        "propis": "Сумма прописью:",
        "basis": "Основание расчёта",
        "sign_hint": "подпись, Ф.И.О., дата",
        "foot": ("Документ подготовлен агентом снабжения Taminot. "
                 "Числа взяты из расчёта, не из оценки. Заказ вступает "
                 "в силу только после подписи уполномоченного лица."),
        "inn": "ИНН",
        "sheet": "Заявка",
        "date_lbl": "дата:",
        "demo": ("ОБРАЗЕЦ. Собран на демонстрационных данных — "
                 "это не заказ."),
        "demo_short": "ОБРАЗЕЦ — собран на демонстрационных данных",
        "date": date_ru,
        "propis_fn": uzs,
    },
    "uz": {
        "kind": "XARID ZAYAVKASI",
        "signers": ["Tuzdi", "Tekshirdi", "Tasdiqladi"],
        "kind_po": "YETKAZIB BERUVCHIGA BUYURTMA",
        "signers_po": ["Buyurtma berdi", "Tasdiqladi"],
        "foot_po": ("Mavjudligi, narxi va yetkazish muddatini javob "
                    "xabarida tasdiqlashingizni so'raymiz. Buyurtma "
                    "vakolatli shaxs imzosidan keyin kuchga kiradi."),
        "ot": "sana",
        "buyer": "Buyurtmachi",
        "supplier": "Yetkazib beruvchi",
        "lead": "Yetkazish muddati",
        "days": "kun",
        "cnt": "Pozitsiyalar",
        "basis_meta": "Asos: Taminot agentining hisobi",
        "th": ["№", "Artikul", "Nomi", "Birlik", "Soni",
               "Narxi, so'm", "Summa, so'm"],
        "total": "JAMI",
        "propis": "So'z bilan:",
        "basis": "Hisob asosi",
        "sign_hint": "imzo, F.I.Sh., sana",
        "foot": ("Hujjat Taminot ta'minot agenti tomonidan tayyorlandi. "
                 "Raqamlar hisobdan olingan, taxmindan emas. Buyurtma "
                 "vakolatli shaxs imzosidan keyin kuchga kiradi."),
        "inn": "STIR",
        "sheet": "Zayavka",
        "date_lbl": "sana:",
        "demo": ("NAMUNA. Namoyish ma'lumotlarida tuzilgan — "
                 "bu buyurtma emas."),
        "demo_short": "NAMUNA — namoyish ma'lumotlarida tuzilgan",
        "date": date_uz,
        "propis_fn": uzs_uz,
    },
}


def slova(lang: str) -> Dict:
    """Слова бланка. Неизвестный язык — русский, а не падение: бумага
    нужнее, чем упрёк за опечатку в ключе."""
    return SLOVA.get((lang or "ru").lower(), SLOVA["ru"])


@dataclass
class Party:
    """Сторона документа. Реквизиты — из конфига клиента, не выдуманные."""
    name: str
    inn: str = ""
    address: str = ""
    phone: str = ""

    def lines(self, lang: str = "ru") -> List[str]:
        out = [self.name]
        if self.inn:
            out.append(slova(lang)["inn"] + " " + self.inn)
        if self.address:
            out.append(self.address)
        if self.phone:
            out.append(self.phone)
        return out


@dataclass
class Line:
    """Строка заявки. qty/price/total уже посчитаны вызывающим кодом."""
    article: str
    name: str
    unit: str
    qty: Decimal
    price: Decimal
    total: Decimal
    basis: str = ""          # одна фраза: почему столько


@dataclass
class Document:
    number: str
    date: datetime.date
    buyer: Party
    supplier: Party
    lines: List[Line]
    total: Decimal
    lead_days: int = 0
    note: str = ""
    kind: str = ""
    demo: bool = False
    signers: List[str] = field(default_factory=list)
    lang: str = "ru"
    # Бланк для поставщика, а не для своих. Внутренняя заявка несёт
    # «Основание расчёта»: скорость продаж, остаток, упущенную прибыль.
    # Поставщику это читать нельзя — он узнает, как сильно нам нужен
    # товар, и цена поползёт вверх. Поэтому отдельный вид, а не та же
    # бумага с вычеркнутым абзацем.
    for_supplier: bool = False

    def __post_init__(self) -> None:
        """Шапку и подписи берём из словаря языка, а не из русских
        значений по умолчанию.

        Здесь, а не в build(): документ собирают ещё и напрямую — из
        тестов и из веб-кнопки, — и зашитый русский заголовок пролезал
        в узбекский бланк мимо словаря. Пустая строка значит «возьми
        из языка», непустая — «так велел конфиг клиента», и её мы не
        трогаем.
        """
        sl = slova(self.lang)
        po = "_po" if self.for_supplier else ""
        if not self.kind:
            self.kind = sl["kind" + po]
        if not self.signers:
            self.signers = list(sl["signers" + po])


def _next_number(out_dir: str, day: datetime.date, prefix: str = "TA") -> str:
    """ТА-20261019-01. Номер сквозной внутри дня, по уже созданным файлам.

    У заказа поставщику своя серия ZP-: по номеру TA- поставщик понял
    бы, что есть ещё и внутренняя бумага, и мог бы о ней спросить.

    Считать по файлам, а не по счётчику в базе: удалили каталог —
    нумерация начинается заново, но дубля в пределах дня не будет.
    """
    stem = "{}-{:%Y%m%d}".format(prefix, day)
    n = 1
    if os.path.isdir(out_dir):
        seen = {m.group(1) for f in os.listdir(out_dir)
                for m in [re.match(re.escape(stem) + r"-(\d+)", f)] if m}
        n = max((int(x) for x in seen), default=0) + 1
    return "{}-{:02d}".format(stem, n)


def build(rows: List[Dict], buyer: Party, supplier: Party,
          out_dir: str, day: Optional[datetime.date] = None,
          lead_days: int = 0, demo: bool = False,
          note: str = "", lang: str = "ru",
          for_supplier: bool = False) -> Document:
    """Собрать документ из строк расчёта morning_order.

    rows — то, что вернул Report.rows: там уже есть order_qty,
    cost_total, daily, days_left, empty_days, lost_profit.
    """
    day = day or datetime.date.today()
    lines: List[Line] = []
    for r in rows:
        q = money(r["order_qty"])
        # Цена за единицу — из расчёта (целые сумы), сумма строки — цена ×
        # количество. Раньше цену получали делением суммы с округлением,
        # и в бланке «кол-во × цена» не сходилось с «суммой» до 512 сум:
        # бухгалтер на такой бумаге спотыкается первым делом.
        if r.get("price") not in (None, ""):
            price = to_som(r["price"])
        else:
            price = to_som(money(r["cost_total"]) / q) if q else ZERO
        total = to_som(price * q)          # весовой товар: 12,5 кг × цена — тоже до сума
        # Основание — главное, ради чего эту бумагу вообще читают, и
        # переводить его обязательно: бланк на узбекском с русским
        # обоснованием подписывать не станут.
        if (lang or "ru").lower() == "uz":
            basis = ("kuniga {} dona ketadi, qoldiq {} dona — {} kunga "
                     "yetadi, partiya {} kunda keladi.".format(
                         q_fmt(r["daily"]), q_fmt(r["stock"]),
                         q_fmt(r["days_left"]), lead_days))
            if r.get("empty_days") and money(r["empty_days"]) > ZERO:
                basis += (" Olmasak {} kun bo'sh turamiz, {} so'm "
                          "foyda ketadi.".format(
                              q_fmt(r["empty_days"]), fmt(r["lost_profit"]))
                          if r.get("lost_known", True) else
                          " Olmasak {} kun bo'sh turamiz.".format(q_fmt(r["empty_days"])))
            edinica = r.get("unit") or "dona"
        else:
            basis = ("продаётся {} шт/день, остаток {} шт — хватит на {} дн., "
                     "везут {} дн.".format(
                         q_fmt(r["daily"]), q_fmt(r["stock"]),
                         q_fmt(r["days_left"]), lead_days))
            if r.get("empty_days") and money(r["empty_days"]) > ZERO:
                # Цены нет — потерю не знаем, «потеря 0 сум» была бы неправдой.
                basis += (" Без заказа простой {} дн., потеря {} сум.".format(
                    q_fmt(r["empty_days"]), fmt(r["lost_profit"]))
                          if r.get("lost_known", True) else
                          " Без заказа простой {} дн.".format(q_fmt(r["empty_days"])))
            edinica = r.get("unit") or "шт"
        lines.append(Line(
            article=str(r.get("article") or r.get("id") or ""),
            name=r["name"], unit=edinica,
            qty=q, price=price, total=total,
            basis="" if for_supplier else basis))

    total = round_to(sum((l.total for l in lines), ZERO), 0)
    # lang обязателен: без него документ оставался русским, и узбекский
    # бланк выходил с «ЗАЯВКА НА ЗАКУПКУ» над узбекским обоснованием.
    return Document(
        number=_next_number(out_dir, day, "ZP" if for_supplier else "TA"),
        date=day, buyer=buyer, supplier=supplier, lines=lines, total=total,
        lead_days=lead_days, demo=demo,
        # Примечание про покрытие и страховой запас — тоже наша кухня.
        note="" if for_supplier else note, lang=lang,
        for_supplier=for_supplier)


# ───────────────────────────── HTML ─────────────────────────────

def to_html(doc: Document) -> str:
    e = html.escape
    sl = slova(doc.lang)
    rows = "".join(
        "<tr><td class=n>{}</td><td>{}</td><td>{}</td><td class=c>{}</td>"
        "<td class=r>{}</td><td class=r>{}</td><td class=r b>{}</td></tr>".format(
            i + 1, e(l.article), e(l.name), e(l.unit),
            q_fmt(l.qty), fmt(l.price), fmt(l.total))
        for i, l in enumerate(doc.lines))

    basis = "".join(
        "<li><b>{}</b> — {}</li>".format(e(l.name), e(l.basis))
        for l in doc.lines if l.basis)

    sign = "".join(
        "<div class=sg><div class=sl>{}</div><div class=sline></div>"
        "<div class=sh>{}</div></div>".format(e(x), e(sl["sign_hint"]))
        for x in doc.signers)

    demo = ("<div class=demo>{}</div>".format(e(sl["demo"]))
            if doc.demo else "")

    # Пояснения к вёрстке держим здесь, а не комментариями внутри CSS:
    # шаблон целиком уезжает заказчику, и русская фраза в стилях — это
    # русский текст в узбекском бланке, пусть и невидимый на печати.
    # @media screen показывает лист, а не ленту во всю ширину: человек
    # должен видеть ровно то, что выйдет из принтера.
    return """<!doctype html><html lang={lang}><head><meta charset=utf-8>
<title>{num}</title><style>
@page{{size:A4;margin:16mm 14mm}}
*{{box-sizing:border-box}}
body{{font:11pt/1.45 "Times New Roman",Georgia,serif;color:#000;margin:0}}
@media screen{{body{{background:#9a9a94;padding:24px 12px}}
  .sheet{{width:210mm;min-height:297mm;margin:0 auto;background:#fff;
    padding:16mm 14mm;box-shadow:0 2px 14px rgb(0 0 0 / 28%)}}}}
@media print{{body{{background:#fff}} .sheet{{padding:0}}}}
.demo{{border:2px solid #b4453a;color:#b4453a;padding:6px 10px;margin-bottom:10px;
  font:bold 10pt sans-serif;text-align:center;letter-spacing:.04em}}
h1{{font-size:15pt;text-align:center;margin:0 0 2px;letter-spacing:.02em}}
.sub{{text-align:center;font-size:10.5pt;margin-bottom:14px}}
.parties{{display:flex;gap:24px;margin-bottom:12px;font-size:10pt}}
.parties div{{flex:1}}
.parties .lbl{{font-weight:bold;margin-bottom:2px}}
.meta{{font-size:10pt;margin-bottom:10px;border-top:1px solid #000;
  border-bottom:1px solid #000;padding:5px 0}}
table{{width:100%;border-collapse:collapse;font-size:10pt}}
th,td{{border:1px solid #000;padding:4px 6px;vertical-align:top;overflow-wrap:anywhere}}
thead{{display:table-header-group}} tr{{page-break-inside:avoid}}
th{{background:#eee;font-weight:bold;font-size:9.5pt;text-align:left}}
td.n{{width:26px;text-align:center}} td.c{{text-align:center;width:40px}}
td.r{{text-align:right;white-space:nowrap}} td.b{{font-weight:bold}}
tfoot td{{font-weight:bold;background:#f6f6f6}}
.propis{{font-size:10pt;margin:8px 0 0;padding:6px 8px;border:1px solid #000}}
h2{{font-size:11pt;margin:16px 0 6px}}
ul{{margin:0;padding-left:18px;font-size:9.5pt}} li{{margin-bottom:3px}}
.note{{font-size:9.5pt;margin-top:10px;font-style:italic}}
.signs{{display:flex;gap:30px;margin-top:26px}}
.sg{{flex:1}} .sl{{font-size:10pt;margin-bottom:18px}}
.sline{{border-bottom:1px solid #000;height:1px}}
.sh{{font-size:8pt;color:#444;margin-top:2px}}
.foot{{margin-top:18px;font-size:8.5pt;color:#444;border-top:1px solid #ccc;
  padding-top:5px}}
</style></head><body><div class=sheet>
{demo}
<h1>{kind} № {num}</h1>
<div class=sub>{ot} {date}</div>
<div class=parties>
  <div><div class=lbl>{l_buyer}</div>{buyer}</div>
  <div><div class=lbl>{l_supplier}</div>{supplier}</div>
</div>
<div class=meta>{l_lead}: <b>{lead}</b> {l_days} &nbsp;·&nbsp;
  {l_cnt}: <b>{cnt}</b>{basis_meta}</div>
<table><thead><tr>{thead}</tr></thead>
<tbody>{rows}</tbody>
<tfoot><tr><td colspan=6 style="text-align:right">{l_total}</td>
<td class=r>{total}</td></tr></tfoot></table>
<div class=propis><b>{l_propis}</b> {propis}</div>
{basis}
{note}
<div class=signs>{sign}</div>
<div class=foot>{l_foot}</div>
</div></body></html>""".format(
        lang=e(doc.lang or "ru"),
        num=e(doc.number), kind=e(doc.kind),
        date=e(sl["date"](doc.date)), ot=e(sl["ot"]),
        l_buyer=e(sl["buyer"]), l_supplier=e(sl["supplier"]),
        l_lead=e(sl["lead"]), l_days=e(sl["days"]), l_cnt=e(sl["cnt"]),
        l_total=e(sl["total"]), l_propis=e(sl["propis"]),
        basis_meta=("" if doc.for_supplier else
                    " &nbsp;·&nbsp; {} {} {}".format(
                        e(sl["basis_meta"]), e(sl["ot"]),
                        e(sl["date"](doc.date)))),
        l_foot=e(sl["foot_po" if doc.for_supplier else "foot"]),
        thead="".join("<th>{}</th>".format(e(x)) for x in sl["th"]),
        buyer="<br>".join(e(x) for x in doc.buyer.lines(doc.lang)),
        supplier="<br>".join(e(x) for x in doc.supplier.lines(doc.lang)),
        lead=doc.lead_days, cnt=len(doc.lines), rows=rows,
        total=fmt(doc.total), propis=e(sl["propis_fn"](doc.total)),
        basis=("<h2>{}</h2><ul>{}</ul>".format(e(sl["basis"]), basis)
               if basis else ""),
        sign=sign, demo=demo,
        note=("<p class=note>{}</p>".format(e(doc.note)) if doc.note else ""))


# ───────────────────────────── файлы ─────────────────────────────

def write_html(doc: Document, out_dir: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, doc.number + ".html")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(to_html(doc))
    return path


def write_pdf(doc: Document, out_dir: str, html_path: Optional[str] = None) -> Optional[str]:
    """PDF печатает Chrome. Отдельной библиотеки ради одного документа
    в зависимости тянуть не стали — Chrome на машине всё равно есть."""
    if not os.path.exists(CHROME):
        return None
    html_path = html_path or write_html(doc, out_dir)
    pdf = os.path.join(out_dir, doc.number + ".pdf")
    try:
        subprocess.run(
            [CHROME, "--headless", "--disable-gpu", "--no-pdf-header-footer",
             "--print-to-pdf=" + pdf, "file://" + os.path.abspath(html_path)],
            check=True, capture_output=True, timeout=60)
    except Exception:
        return None
    return pdf if os.path.exists(pdf) else None


def write_xlsx(doc: Document, out_dir: str) -> Optional[str]:
    """Excel — чтобы снабженец мог поправить количество перед подписью."""
    sl = slova(doc.lang)
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    except ImportError:
        return None

    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, doc.number + ".xlsx")
    wb = Workbook()
    ws = wb.active
    ws.title = sl["sheet"]

    thin = Side(style="thin", color="000000")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    head = Font(bold=True, size=10)
    big = Font(bold=True, size=13)
    grey = PatternFill("solid", fgColor="EEEEEE")
    right = Alignment(horizontal="right")
    center = Alignment(horizontal="center", vertical="center")
    wrap = Alignment(wrap_text=True, vertical="top")

    ws.merge_cells("A1:G1")
    ws["A1"] = "{} № {}".format(doc.kind, doc.number)
    ws["A1"].font = big
    ws["A1"].alignment = center
    ws.merge_cells("A2:G2")
    ws["A2"] = sl["ot"] + " " + sl["date"](doc.date)
    ws["A2"].alignment = center

    r = 4
    if doc.demo:
        ws.merge_cells("A{0}:G{0}".format(r))
        ws["A{}".format(r)] = sl["demo_short"]
        ws["A{}".format(r)].font = Font(bold=True, color="B4453A")
        r += 2

    for lbl, party in ((sl["buyer"], doc.buyer),
                       (sl["supplier"], doc.supplier)):
        ws["A{}".format(r)] = lbl + ":"
        ws["A{}".format(r)].font = head
        ws["B{}".format(r)] = "; ".join(party.lines(doc.lang))
        r += 1
    ws["A{}".format(r)] = sl["lead"] + ":"
    ws["A{}".format(r)].font = head
    ws["B{}".format(r)] = "{} {}".format(doc.lead_days, sl["days"])
    r += 2

    hdr = r
    for col, title in enumerate(sl["th"], start=1):
        c = ws.cell(row=hdr, column=col, value=title)
        c.font = head
        c.fill = grey
        c.border = box
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[hdr].height = 30
    ws.print_title_rows = "{0}:{0}".format(hdr)
    r += 1

    for i, l in enumerate(doc.lines, start=1):
        # Числа кладём числами: Excel должен уметь их сложить, а не
        # показывать текст. Формат печати задаём отдельно.
        vals = (i, l.article, l.name, l.unit,
                float(l.qty), float(l.price), float(l.total))
        for col, v in enumerate(vals, start=1):
            c = ws.cell(row=r, column=col, value=v)
            c.border = box
            if col >= 5:
                # Весовой товар: 12,5 кг формат «# ##0» печатал как 13, и
                # строка 13 × цена не сходилась с суммой. Дробное
                # количество — с двумя знаками.
                frac = col == 5 and l.qty != l.qty.to_integral_value()
                c.number_format = "# ##0.00" if frac else "# ##0"
                c.alignment = right
            elif col in (1, 4):
                c.alignment = center
            else:
                # Длинное имя товара переносится внутри ячейки, а не режется
                # соседней колонкой (2.11: «что-то не влезает в строки»).
                c.alignment = wrap
        r += 1

    ws.merge_cells("A{0}:F{0}".format(r))
    ws["A{}".format(r)] = sl["total"]
    ws["A{}".format(r)].font = head
    ws["A{}".format(r)].alignment = right
    tc = ws.cell(row=r, column=7, value=float(doc.total))
    tc.font = head
    tc.number_format = "# ##0"
    tc.border = box
    tc.alignment = right
    r += 2

    ws.merge_cells("A{0}:G{0}".format(r))
    ws["A{}".format(r)] = sl["propis"] + " " + sl["propis_fn"](doc.total)
    ws["A{}".format(r)].font = Font(italic=True)
    r += 2

    if any(l.basis for l in doc.lines):
        ws["A{}".format(r)] = sl["basis"].upper()
        ws["A{}".format(r)].font = head
        r += 1
    for l in doc.lines:
        if not l.basis:
            continue
        ws.merge_cells("A{0}:G{0}".format(r))
        cell = ws["A{}".format(r)]
        cell.value = "{} — {}".format(l.name, l.basis)
        cell.alignment = wrap
        ws.row_dimensions[r].height = 26
        r += 1

    r += 2
    for s in doc.signers:
        ws["A{}".format(r)] = s + ":"
        ws["A{}".format(r)].font = head
        ws.merge_cells("B{0}:D{0}".format(r))
        ws["B{}".format(r)].border = Border(bottom=thin)
        ws["E{}".format(r)] = sl["date_lbl"]
        ws.merge_cells("F{0}:G{0}".format(r))
        ws["F{}".format(r)].border = Border(bottom=thin)
        r += 2

    for col, w in zip("ABCDEFG", (5, 14, 46, 6, 10, 14, 16)):
        ws.column_dimensions[col].width = w
    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth = 1

    wb.save(path)
    return path


def render_all(doc: Document, out_dir: str) -> Dict[str, Optional[str]]:
    """Все три формата. PDF и Excel могут вернуть None — это не ошибка,
    а отсутствие Chrome или openpyxl, и вызывающий должен так и сказать."""
    h = write_html(doc, out_dir)
    return {"html": h,
            "pdf": write_pdf(doc, out_dir, h),
            "xlsx": write_xlsx(doc, out_dir)}
