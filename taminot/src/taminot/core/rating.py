"""Рейтинг поставщиков. 1-е число месяца.

Правило ТЗ: 100 баллов = 40 за соблюдение сроков
                       + 40 за цену
                       + 20 за отсутствие брака
"""

W_ON_TIME = 40
W_PRICE = 40
W_QUALITY = 20


def supplier_rating(on_time_ratio: float, price_ratio: float,
                    defect_free_ratio: float) -> int:
    raise NotImplementedError
