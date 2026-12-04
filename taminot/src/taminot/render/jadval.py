"""Оформление Excel-таблиц, которые отдел отправляет в группу.

Importers: scripts/excel.py (ask.sh excel), scripts/fayl.py (ask.sh fayl ajrat/csv).

Зачем. Просьба ответственного: «стиль excel файлов … более понятными и
структурированнее, а то там все размазано и не понятно и что то не влезает
в строки». Было так: заголовки — имена колонок SQL (`kerak_dona`,
`sotildi_30kun`), числа без разделителей (1509600), шапка без фона и
сетки, название отчёта в A1 уходило за край, длинное имя товара резалось
соседней ячейкой.

Стало:
- заголовок отчёта на всю ширину, под ним строка «когда и сколько строк»;
- шапка тёмная, текст белый, слова переносятся, ширина по самому длинному слову;
- заголовки человеческие: `kerak_dona` → «Kerak, dona», прочие — `a_b` → «A b»;
- сетка, полоса через строку, текст переносится внутри ячейки, а не уходит вбок;
- числа — числами, с разделителем тысяч; суммы и цены без копеек;
- строка «Jami» внизу для колонок-количеств и сумм — формулой SUBTOTAL,
  то есть считает сам Excel и с фильтром считает видимое (закон 9: мы
  ничего не складываем руками);
- шапка закреплена, есть фильтр, печать — в ширину одной страницы.

Ничего в значениях не меняется: только вид.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Dict, List, Optional, Sequence

# Известные колонки → (ru, uz). Остальные очеловечиваются по правилу.
ZAGOLOVKI: Dict[str, tuple] = {
    "id": ("Артикул", "Artikul"), "article": ("Артикул", "Artikul"),
    "artikul": ("Артикул", "Artikul"), "sku": ("Артикул", "Artikul"),
    "name": ("Товар", "Tovar"), "name_raw": ("Товар", "Tovar"), "tovar": ("Товар", "Tovar"),
    "brand": ("Бренд", "Brend"), "brend": ("Бренд", "Brend"),
    "qty": ("Кол-во", "Soni"), "soni": ("Кол-во", "Soni"), "dona": ("Штук", "Dona"),
    "money": ("Сумма по себестоимости", "Tannarx bo'yicha summa"),
    "class": ("Класс", "Sinf"), "profit": ("Прибыль", "Foyda"), "foyda": ("Прибыль", "Foyda"),
    "cover_days": ("На сколько дней хватит", "Necha kunga yetadi"),
    "order_qty": ("Заказать, шт", "Buyurtma, dona"),
    "dokon": ("Магазин", "Do'kon"), "store": ("Магазин", "Do'kon"), "shop": ("Магазин", "Do'kon"),
    "qoldiq": ("Остаток", "Qoldiq"), "stock": ("Остаток", "Qoldiq"),
    "summa": ("Сумма", "Summa"), "narx": ("Цена", "Narx"), "price": ("Цена", "Narx"),
    "xarid_narx": ("Закупочная цена", "Xarid narxi"), "sotuv_narx": ("Цена продажи", "Sotuv narxi"),
    "kerak_dona": ("Нужно, шт", "Kerak, dona"), "kerak": ("Нужно", "Kerak"),
    "zakaz_kerak": ("Заказать, шт", "Zakaz kerak, dona"),
    "kochirish_mumkin": ("Можно перевезти, шт", "Ko'chirish mumkin, dona"),
    "kunlik_sotuv": ("Продаж в день", "Kunlik sotuv"),
    "supplier": ("Поставщик", "Yetkazib beruvchi"), "postavshik": ("Поставщик", "Yetkazib beruvchi"),
}

# Колонки, которые имеет смысл сложить: штуки и деньги. Цена, доля,
# «в день», «дней хватит» — не складываются.
SLOZHIT = re.compile(r"(summa|sum$|money|foyda|profit|pul|dona|soni|qty|qoldiq|kerak|"
                     r"zakaz|kochir|sotildi|sotilgan|tushum|qarz|debt|stock)", re.I)
NE_SLOZHIT = re.compile(r"(narx|price|kunlik|daily|yetadi|cover|days|foiz|pct|"
                        r"ulush|marja|nacenka|ustama|class|sinf|id$|artikul|article)", re.I)
DENGI = re.compile(r"(summa|sum$|money|foyda|profit|pul|narx|price|tannarx|tushum|qarz|"
                   r"debt|uzs)", re.I)

TEMNYI = "1F3A5F"
POLOSA = "F3F6FA"
SETKA = "C9D2DD"
SERYI = "6B7785"


def zagolovok(k, lang: str = "uz") -> str:
    z = ZAGOLOVKI.get(str(k).lower())
    if z:
        return z[1] if lang == "uz" else z[0]
    s = str(k)
    s = re.sub(r"(\d)([a-zA-Z])", r"\1 \2", s)
    s = re.sub(r"([a-z])(\d)", r"\1 \2", s)
    s = re.sub(r"_+", " ", s).strip()
    return s[:1].upper() + s[1:]


def yacheyka(v):
    """Значение для Excel: Decimal → число, прочее непривычное → текст."""
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, bool):
        return "ha" if v else "yo'q"
    if isinstance(v, str):
        # Управляющие символы из выгрузок учёта openpyxl не пишет вовсе
        # (IllegalCharacterError) — убираем, иначе падает весь файл.
        from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
        return ILLEGAL_CHARACTERS_RE.sub("", v)
    if isinstance(v, (int, float, date, datetime)) or v is None:
        return v                     # дата остаётся датой: по ней сортирует фильтр
    return str(v)


def _chislo(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _dlina(v, celoe: bool) -> int:
    if v is None:
        return 0
    if _chislo(v):
        return len("{:,.0f}".format(v)) if celoe else len("{:,.2f}".format(v))
    if isinstance(v, (date, datetime)):
        return 16 if isinstance(v, datetime) else 10
    return max((len(s) for s in str(v).split("\n")), default=0)


def oformit(ws, kolonki: Sequence, stroki: Sequence[Sequence], *,
            sarlavha: str = "", podpis: str = "", lang: str = "uz",
            shapka: Optional[List[Sequence]] = None, itog: bool = True) -> None:
    """Записать таблицу в пустой лист ws и оформить её.

    kolonki — ключи колонок (по ним выбираются заголовок, формат и «Jami»);
    stroki — значения по порядку колонок. shapka — свои строки шапки вместо
    заголовков из kolonki (как в присланном файле): тогда они берутся как
    есть и не переводятся.
    """
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    n = max([len(kolonki), 1] + [len(r) for r in stroki] + [len(r) for r in (shapka or [])])
    tonko = Side(style="thin", color=SETKA)
    setka = Border(left=tonko, right=tonko, top=tonko, bottom=tonko)
    r = 1
    if sarlavha:
        c = ws.cell(row=r, column=1, value=sarlavha)
        c.font = Font(bold=True, size=14, color=TEMNYI)
        c.alignment = Alignment(vertical="center")
        if n > 1:
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=n)
        ws.row_dimensions[r].height = 24
        r += 1
        c = ws.cell(row=r, column=1, value=podpis or None)
        c.font = Font(size=9, italic=True, color=SERYI)
        if n > 1:
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=n)
        r += 1

    zag_stroki = ([list(s) for s in shapka] if shapka is not None
                  else [[zagolovok(k, lang) for k in kolonki]])
    perv_zag = r
    for zs in zag_stroki:
        for j in range(1, n + 1):
            v = zs[j - 1] if j - 1 < len(zs) else None
            c = ws.cell(row=r, column=j, value=None if v is None else str(yacheyka(v)))
            if v is not None:
                c.data_type = "s"          # «=…» в шапке — текст, не формула
            c.font = Font(bold=True, color="FFFFFF", size=10)
            c.fill = PatternFill("solid", fgColor=TEMNYI)
            c.border = setka
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.row_dimensions[r].height = 32
        r += 1
    posl_zag = r - 1

    # Какая колонка числовая и целая — по самим значениям.
    chislovaya, celaya = [], []
    for j in range(n):
        vals = [yacheyka(s[j]) for s in stroki if j < len(s) and s[j] not in (None, "")]
        ch = bool(vals) and all(_chislo(v) for v in vals)
        k = str(kolonki[j]) if j < len(kolonki) else ""
        chislovaya.append(ch)
        celaya.append(ch and (all(float(v).is_integer() for v in vals) or bool(DENGI.search(k))))

    perv = r
    for i, s in enumerate(stroki):
        fon = PatternFill("solid", fgColor=POLOSA) if i % 2 else None
        for j in range(1, n + 1):
            v = yacheyka(s[j - 1]) if j - 1 < len(s) else None
            c = ws.cell(row=r, column=j, value=v)
            if isinstance(v, str):
                c.data_type = "s"      # «=…» из учёта или из файла — текст, не формула
            c.border = setka
            if fon:
                c.fill = fon
            if isinstance(v, (date, datetime)):
                c.number_format = "dd.mm.yyyy" if not isinstance(v, datetime) or not (
                    v.hour or v.minute) else "dd.mm.yyyy hh:mm"
                c.alignment = Alignment(horizontal="center", vertical="center")
            elif chislovaya[j - 1] and _chislo(v):
                c.number_format = "#,##0" if celaya[j - 1] else "#,##0.00"
                c.alignment = Alignment(horizontal="right", vertical="center")
            else:
                c.alignment = Alignment(vertical="center", wrap_text=True)
        r += 1
    posl = r - 1

    # «Jami»: только колонки-количества и суммы, и только если есть что складывать.
    slagaem = [j + 1 for j in range(n)
               if chislovaya[j] and j < len(kolonki)
               and SLOZHIT.search(str(kolonki[j])) and not NE_SLOZHIT.search(str(kolonki[j]))]
    if itog and slagaem and len(stroki) > 1 and slagaem[0] > 1:
        ws.cell(row=r, column=1, value="Jami" if lang == "uz" else "Итого")
        for j in range(1, n + 1):
            c = ws.cell(row=r, column=j)
            c.font = Font(bold=True)
            c.border = Border(top=Side(style="medium", color=TEMNYI), bottom=tonko,
                              left=tonko, right=tonko)
            c.fill = PatternFill("solid", fgColor="E3E9F1")
            if j in slagaem:
                b = get_column_letter(j)
                c.value = "=SUBTOTAL(9,{0}{1}:{0}{2})".format(b, perv, posl)
                c.number_format = "#,##0" if celaya[j - 1] else "#,##0.00"
                c.alignment = Alignment(horizontal="right")
        r += 1

    # Ширина: текст — по длинной строке, но не шире 48 (дальше переносится);
    # шапка — не уже самого длинного слова, чтобы слово не рвалось посередине.
    for j in range(1, n + 1):
        zag = [str(zs[j - 1]) for zs in zag_stroki if j - 1 < len(zs) and zs[j - 1] is not None]
        slovo = max([len(w) for z in zag for w in z.split()] + [0])
        dl = max([_dlina(yacheyka(s[j - 1]), celaya[j - 1])
                  for s in stroki[:1000] if j - 1 < len(s)] + [0])
        if chislovaya[j - 1]:
            w = min(max(dl + 3, slovo + 2, 9), 22)
        else:
            w = min(max(dl + 2, slovo + 2, 8), 48)
        ws.column_dimensions[get_column_letter(j)].width = w

    ws.freeze_panes = ws.cell(row=posl_zag + 1, column=1)
    if stroki:
        ws.auto_filter.ref = "A{}:{}{}".format(posl_zag, get_column_letter(n), posl)
    ws.print_title_rows = "{}:{}".format(perv_zag, posl_zag)
    ws.page_setup.orientation = "landscape" if n > 6 else "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins.left = ws.page_margins.right = 0.4
