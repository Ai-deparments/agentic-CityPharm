"""Проверка чисел в готовом тексте.

Требование ТЗ дословно:

    «Рақамни фақат код ҳисоблайди. AI ёзган матндаги ҳар бир рақам
     ҳисоб натижасида борми деб текширилади»

Каждое число в тексте обязано найтись среди посчитанных. Не нашлось —
отправляется шаблон, а не сочинённый текст.

Зачем это всерьёз, а не для галочки. Любая сумма, посчитанная не
кодом, а по тексту, правдоподобна по построению — и потому не ловится
глазами. Проверка сверяет каждое число с результатом расчёта, и либо
они совпадают, либо уходит шаблон.

Оговорка о границах метода. Верификатор доказывает, что в тексте нет
сочинённых чисел. Он НЕ доказывает, что числа стоят на своих местах:
если поменять местами остатки двух товаров, все числа останутся
своими, и проверка пройдёт. Это показал агент 17.10.2026, подставив
перестановки. Для теста 17 ТЗ достаточно, для полного доверия к
утреннему заказу — нет.

Тест 17 ТЗ: если в текст попало «19 кун», которого нет в расчёте,
уходит шаблон.

Денежные единицы сверяются. «81,0 млн» обязано сойтись с расчётом
именно в миллионах: раньше «81,0 млрд» проходило против 81 034 500,
потому что 81,0 есть среди миллионов, — ошибка в тысячу раз не
ловилась. Число без единицы проверяется как раньше, в любом масштабе.
Дни и штуки пока не сверяются — это открытый вопрос теста 17b.

Единица бывает и словом: «12 тысяч», «1,5 миллиона», «5 mlnlik»,
«25 000 soʻmdan». Раньше такие числа читались голыми и сходились в
любом масштабе — та же ошибка в тысячу раз проходила (ревью 24.10).

Сумма с единицей сходится, если это число расчёта, округлённое до
показанных знаков: «1,45 млрд» — это от 1,445 до 1,455 млрд. Раньше
допуск был 0,05 в единицах текста, и «1,45 млрд» проходило против
1,40 млрд — 50 млн разницы.
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Iterable, List, Optional, Sequence, Set, Tuple

from ..core.money import ZERO, money, round_to

# Числа в тексте: 1 234, −1234.5, 1 234,56, 81,0
# Минус обязателен в шаблоне: иначе прибыль −59 000 читается как 59 000
# и не сходится с расчётом. Поймано на живых данных 17.10.2026.
# Пробел внутри числа — только перед группой из трёх цифр, как пишет
# money.fmt: иначе «№5 12 шт» склеивалось в 512.
# После «№» группы не склеиваем: «№5 120 сум» — это номер 5 и 120 сум,
# а не 5120. «#» здесь нельзя: им замазаны даты и названия, и после
# них сумма «1 234» развалилась бы на 1 и 234.
_NUMBER = re.compile(r"(?<!№)(?<!№[ \u00a0\u202f])-?\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?"
                     r"|-?\d+(?:[.,]\d+)?")

# Денежная единица сразу после числа: «81,0 млн», «4,87 mlrd», «450 тыс»,
# «12 тысяч», «1,5 миллиона», «12 000 сум», «5 mlnlik», «25 000 soʻmdan».
# Узбекский падежный хвост — вне группы: масштаб по самому слову.
# Слово целиком — «сумма» и «суммарно» единицей не считаются.
_UNIT = re.compile(
    r"[ \u00a0\u202f]?"
    r"(млрд|миллиард(?:а|ов|ы)?|млн|миллион(?:а|ов|ы)?|тыс(?:яч(?:а|и|у)?)?|минг|сўм|сум(?:а|ов)?"
    r"|mlrd|milliard|mln|million|ming|so[ʻ'‘’`]?m)"
    r"(?:дан|лик|га|да|ни|нинг|гача|dan|lik|ga|da|ni|ning|gacha)?"
    r"(?![^\W\d_])", re.IGNORECASE)
_SCALE = ((("млрд", "миллиард", "mlrd", "milliard"), Decimal(10) ** 9),
          (("млн", "миллион", "mln", "million"), Decimal(10) ** 6),
          (("тыс", "минг", "ming"), Decimal(1000)))

# Что числами не считаем: даты и время. Денежного смысла в них нет,
# и проверять их против расчёта бессмысленно.
_SKIP_PATTERNS = (
    re.compile(r"\d{4}-\d{2}-\d{2}"),          # 2026-10-17
    re.compile(r"\d{1,2}\.\d{1,2}\.\d{2,4}"),  # 17.10.2026
    re.compile(r"\d{1,2}:\d{2}"),              # 08:05
)

# Допуск для чисел без единицы: их масштаб неизвестен, сверяем как
# раньше. Суммы с единицей сверяются по показанным знакам, см. verify().
TOLERANCE = Decimal("0.05")


def _normalize(raw: str) -> Decimal:
    s = raw.replace("\u00a0", "").replace("\u202f", "").replace(" ", "").replace(",", ".")
    return money(s)


def _scale(unit: Optional[str]) -> Optional[Decimal]:
    """Во сколько раз единица больше сума; None — единицы нет."""
    if not unit:
        return None
    u = unit.lower()
    for stems, scale in _SCALE:
        if u.startswith(stems):
            return scale
    return Decimal(1)


def _places(raw: str) -> int:
    """Сколько знаков показано после запятой: «1,45» → 2, «81 034 500» → 0."""
    m = re.search(r"[.,](\d+)$", raw)
    return len(m.group(1)) if m else 0


def extract_amounts(text: str, ignore: Optional[Sequence[str]] = None
                    ) -> List[Tuple[Decimal, Optional[Decimal]]]:
    """Числа текста с денежным масштабом: «81,0 млн» → (81,0; 10⁶).

    Масштаб None — после числа нет денежной единицы (штуки, дни,
    проценты, номера). Маскирование — как в extract_numbers.
    """
    return [(n, scale) for n, scale, _ in _amounts(text, ignore)]


def _amounts(text: str, ignore: Optional[Sequence[str]] = None
             ) -> List[Tuple[Decimal, Optional[Decimal], int]]:
    """То же, что extract_amounts, и сколько знаков показано после запятой."""
    masked = text
    for frag in (ignore or []):
        if frag and len(frag) > 3:
            masked = masked.replace(frag, "#" * len(frag))
    for p in _SKIP_PATTERNS:
        masked = p.sub(lambda m: "#" * len(m.group(0)), masked)
    out = []
    for m in _NUMBER.finditer(masked):
        u = _UNIT.match(masked, m.end())
        out.append((_normalize(m.group(0)), _scale(u.group(1)) if u else None,
                    _places(m.group(0))))
    return out


def amounts_as_values(text: str, ignore: Optional[Sequence[str]] = None
                      ) -> Tuple[List[Decimal], List[Decimal]]:
    """Числа чужого текста (экрана, вывода команды) как значения расчёта.

    «626,9 млн» — это 626 900 000, а не 626,9: иначе ответ «626,9 млн»
    не сошёлся бы с экраном, где написано то же самое. Возвращает
    (суммы с известным масштабом, числа без единицы).
    """
    known, bare = [], []
    for n, scale in extract_amounts(text, ignore):
        if scale is None:
            bare.append(n)
        else:
            known.append(n * scale)
    return known, bare


def extract_numbers(text: str, ignore: Optional[Sequence[str]] = None) -> List[Decimal]:
    """Вытащить из текста все числа, кроме дат, времени и имён товаров.

    ignore — куски текста, которые надо вырезать до разбора. Нужны для
    названий: «Nurofen Case 4 for Nurofen 200 mg» содержит 4 и 16,
    и это не посчитанные величины, а часть имени. Без этого
    верификатор ругается на собственные отчёты — проверено на живых
    данных 17.10.2026.
    """
    masked = text
    for frag in (ignore or []):
        if frag and len(frag) > 3:
            masked = masked.replace(frag, "#" * len(frag))
    for p in _SKIP_PATTERNS:
        masked = p.sub(lambda m: "#" * len(m.group(0)), masked)
    return [_normalize(m.group(0)) for m in _NUMBER.finditer(masked)]


def allowed_set(values: Iterable) -> Set[Decimal]:
    """Собрать множество допустимых чисел из результатов расчёта.

    Для каждого значения добавляются формы, в которых оно может
    появиться в тексте: само число, округлённое, в тысячах и
    миллионах. Иначе «81,0 млн» не сойдётся с 81 034 500.
    """
    out: Set[Decimal] = set()
    for v in values:
        d = money(v)
        if d == ZERO:
            out.add(ZERO)
            continue
        out.add(d)
        out.add(round_to(d, 0))
        out.add(round_to(d, 1))
        out.add(round_to(d, 2))
        # Миллиард нужен: отчёт о мёртвом стоке пишет «1,45 млрд»,
        # и без этого масштаба число считалось чужим.
        for scale in (Decimal(1000), Decimal(1000000), Decimal(1000000000)):
            scaled = d / scale
            out.add(round_to(scaled, 1))
            out.add(round_to(scaled, 2))
    return out


def verify(text: str, computed: Sequence,
           ignore: Optional[Sequence[str]] = None,
           loose: Optional[Sequence] = None) -> Tuple[bool, List[Decimal]]:
    """Проверить текст. Возвращает (всё ли сошлось, список чужих чисел).

    Число без единицы своё, если в допустимом множестве есть значение,
    отличающееся не больше чем на TOLERANCE. Сумма с единицей своя,
    если это число расчёта в той же единице, округлённое до показанных
    знаков: отличие не больше половины последнего знака.

    ignore — названия товаров и прочие куски текста, цифры внутри
    которых проверять не нужно.

    loose — числа без единицы из чужого текста (экран, вывод команды):
    их масштаб неизвестен, и они сходятся с числом текста как есть.
    """
    allowed = allowed_set(computed)
    loose_set = allowed_set(loose or [])
    values = [money(v) for v in computed]
    strangers: List[Decimal] = []
    for n, scale, places in _amounts(text, ignore):
        if scale is None:
            ok = any(abs(n - a) <= TOLERANCE for a in allowed | loose_set)
        else:
            # Сумма с единицей: только в этом масштабе. loose — числа без
            # единицы из чужого текста: их масштаб неизвестен, как раньше.
            half = Decimal(5) / Decimal(10) ** (places + 1)
            ok = any(abs(n - v / scale) <= half for v in values) or \
                any(abs(n - a) <= TOLERANCE for a in loose_set)
        if not ok:
            strangers.append(n)
    return (not strangers), strangers



def safe_text(text: str, computed: Sequence, fallback: str,
              ignore: Optional[Sequence[str]] = None) -> str:
    """Отдать текст, если числа сошлись, иначе шаблон.

    Это поведение из теста 17 ТЗ. Молча подменять нельзя — в шаблон
    добавляется пометка, чтобы расхождение было видно человеку.
    """
    ok, strangers = verify(text, computed, ignore)
    if ok:
        return text
    note = ", ".join(str(s) for s in strangers[:5])
    return (fallback + "\n\n(текст заменён шаблоном: в нём были числа, "
            "которых нет в расчёте — {})".format(note))
