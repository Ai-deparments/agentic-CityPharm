"""Кого зовёт фраза в группе (scripts/inbox.py addressees).

24.10 в тесте пути клиента «Ma'lumot bering: … qancha qoldi?»
(«дайте справку») ушло Сторожу данных, а «Поставщики … — у кого
дешевле?» — Контролёру цен: адресат определялся по первому слову
узбекского имени и по словам-темам. Тему разбирает главный, звать
специалиста можно только именем, собачкой или ответом на его реплику.
"""
import sys

import pytest

sys.path.insert(0, "scripts")
import inbox  # noqa: E402


@pytest.fixture(autouse=True)
def _boty(monkeypatch):
    # юзернеймы ботов — как на машине отдела, без файла с токенами
    monkeypatch.setattr(inbox.tg, "bots", lambda: {"tahlilchi": {"username": "citypharm_tahlilchi_bot"}})


@pytest.mark.parametrize("text", [
    "Ma'lumot bering: Nurofen qancha qoldi?",
    "Narxi qancha bo'ldi paratsetamolning?",
    "Narx oshdimi?",
    "Поставщики ибупрофен — у кого мы берём и у кого дешевле?",
    "Цены на ибупрофен выросли?",
    "Качество данных сегодня нормальное?",
    "Yetkazib berish qachon bo'ladi?",
    "Поставки на этой неделе будут?",
    "Заказ на ибупрофен где?",
    "Склад полный?",
])
def test_topic_words_do_not_call_a_specialist(text):
    assert inbox.addressees({"text": text}) == []


@pytest.mark.parametrize("text,kto", [
    ("Tahlilchi, kim ko'proq foyda beradi?", "tahlilchi"),
    ("аналитик что там с прибылью", "tahlilchi"),
    ("Сторож: цифрам верить можно?", "qorovul"),
    ("Сторож данных, проверь выгрузку", "qorovul"),
    ("qorovul", "qorovul"),
    ("Narx nazoratchisi, paratsetamolni kim arzon beradi?", "narxchi"),
    ("Контролёр, у кого брать ибупрофен?", "narxchi"),
    ("Диспетчер, где заказ №3?", "kuzatuvchi"),
    ("@narxchi глянь ибупрофен", "narxchi"),
    ("@citypharm_tahlilchi_bot посчитай", "tahlilchi"),
    ("Boshliq, zayavka tayyorla", "boshliq"),
])
def test_names_still_call(text, kto):
    assert inbox.addressees({"text": text}) == [kto]


def test_no_alias_belongs_to_two_agents():
    vse = {}
    for a in inbox.ALL_AGENTS:
        for nm in inbox._names(a):
            vse.setdefault(nm.lower(), set()).add(a.key)
    assert {k: v for k, v in vse.items() if len(v) > 1} == {}
