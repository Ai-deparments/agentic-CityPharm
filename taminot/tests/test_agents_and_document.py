"""Проверки команды агентов и официального документа.

Числа здесь не проверяются против ТЗ — это делает test_acceptance.py.
Проверяется другое: что отдел собран непротиворечиво, а бумага
содержит всё, без чего её не подпишут.
"""
from __future__ import annotations

import datetime
import os
import sqlite3
import sys
from decimal import Decimal

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.taminot.core.propis import uzs, words          # noqa: E402
from src.taminot.render import document as doc          # noqa: E402


# ───────────────────────── сумма прописью ─────────────────────────

@pytest.mark.parametrize("n,expect", [
    (0, "ноль"),
    (1, "один"),
    (11, "одиннадцать"),
    (21, "двадцать один"),
    (100, "сто"),
    (1000, "одна тысяча"),            # тысяча женского рода
    (2000, "две тысячи"),
    (5000, "пять тысяч"),
    (1_000_000, "один миллион"),
    (2_000_000, "два миллиона"),
    (5_589_042, "пять миллионов пятьсот восемьдесят девять тысяч сорок два"),
])
def test_words(n, expect):
    assert words(n) == expect


def test_uzs_capitalized_and_indeclinable():
    """«сум» не склоняется — так во всех узбекских документах."""
    s = uzs(Decimal("5589042"))
    assert s.startswith("Пять миллионов")
    assert s.endswith("сум 00 тийин")
    assert "сумов" not in s and "сума" not in s


def test_uzs_rounds_to_whole():
    """Тийины в накладной на сумы только путают подписывающего."""
    assert uzs(Decimal("100.49")) == uzs(Decimal("100"))


# ───────────────────────── документ ─────────────────────────

def _rows():
    return [{"id": "p1", "article": "PR0500", "name": "Paratsetamol 500 mg №10",
             "stock": Decimal("18"), "daily": Decimal("5.21"),
             "days_left": Decimal("3.45"), "empty_days": Decimal("17"),
             "order_qty": 89, "cost_total": Decimal("62041900"),
             "lost_profit": Decimal("14000000")}]


def test_document_has_everything_a_signer_needs(tmp_path):
    d = doc.build(_rows(),
                  buyer=doc.Party("City Pharm"),
                  supplier=doc.Party("DELTA"),
                  out_dir=str(tmp_path), lead_days=21)
    html = doc.to_html(d)
    for must in ("ЗАЯВКА НА ЗАКУПКУ", d.number, "City Pharm",
                 "DELTA", "Сумма прописью", "Основание расчёта",
                 "Составил", "Утвердил", "PR0500"):
        assert must in html, must


def test_document_basis_explains_the_quantity(tmp_path):
    """Раздел «Основание» — то, чем эта бумага отличается от накладной."""
    d = doc.build(_rows(), doc.Party("A"), doc.Party("B"),
                  str(tmp_path), lead_days=21)
    basis = d.lines[0].basis
    assert "5,21" in basis            # продаётся столько в день
    assert "21 дн." in basis          # везут столько
    assert "17" in basis              # столько простоим


def test_document_total_is_not_recomputed_in_template(tmp_path):
    """Сумма в документе — ровно та, что пришла из расчёта (закон 9)."""
    d = doc.build(_rows(), doc.Party("A"), doc.Party("B"),
                  str(tmp_path), lead_days=21)
    assert d.total == Decimal("62041900")
    assert "62 041 900" in doc.to_html(d)


def test_numbers_increase_within_one_day(tmp_path):
    a = doc.build(_rows(), doc.Party("A"), doc.Party("B"), str(tmp_path))
    doc.write_html(a, str(tmp_path))
    b = doc.build(_rows(), doc.Party("A"), doc.Party("B"), str(tmp_path))
    assert a.number.endswith("-01") and b.number.endswith("-02")


def test_empty_requisites_are_not_invented(tmp_path):
    """ИНН не придумываем: пустой — значит в бумаге его просто нет."""
    d = doc.build(_rows(), doc.Party("City Pharm", inn=""),
                  doc.Party("DELTA"), str(tmp_path))
    assert "ИНН" not in doc.to_html(d)


def test_supplier_order_hides_our_kitchen(tmp_path):
    """Поставщику — заказ без «Основания»: скорость продаж, остаток и
    упущенная прибыль говорят ему, как сильно нам нужен товар."""
    d = doc.build(_rows(), doc.Party("City Pharm"), doc.Party("DELTA"),
                  str(tmp_path), lead_days=21, note="страховой запас 3 дн.",
                  for_supplier=True)
    html = doc.to_html(d)
    for must in ("ЗАКАЗ ПОСТАВЩИКУ", "PR0500", "62 041 900", "Сумма прописью"):
        assert must in html, must
    for nelzya in ("Основание", "14 000 000", "5,21", "простой", "потеря",
                   "страховой", "ЗАЯВКА", "Taminot"):
        assert nelzya not in html, nelzya
    assert d.number.startswith("ZP-"), "своя серия, не TA-"


def test_supplier_order_in_uzbek(tmp_path):
    d = doc.build(_rows(), doc.Party("A"), doc.Party("B"), str(tmp_path),
                  lang="uz", for_supplier=True)
    html = doc.to_html(d)
    assert "YETKAZIB BERUVCHIGA BUYURTMA" in html
    assert "Hisob asosi" not in html and "foyda" not in html


# ───────────────────────── отдел ─────────────────────────

def test_roster_is_consistent():
    from src.taminot.agents import BOSHLIQ, BY_KEY, ROSTER, waiting, working

    keys = [a.key for a in ROSTER]
    assert len(keys) == len(set(keys)), "ключи агентов повторяются"
    assert BOSHLIQ.key not in BY_KEY, "главный не должен быть в реестре дважды"
    for a in ROSTER:
        assert a.emoji and a.name_uz and a.name_ru and a.role and a.when
        # Либо агент считает, либо честно сказано, почему не может.
        assert a.run is not None or a.blocked
        if a.blocked:
            assert not a.works, "заблокированный агент не может считаться рабочим"
    all_keys = {a.key for a in ROSTER}
    assert {a.key for a in working()} <= all_keys
    assert {a.key for a in waiting()} <= all_keys


def test_blocked_agents_say_why():
    """«Не могу» без причины — это не отчёт, а отговорка."""
    from src.taminot.agents import waiting
    for a in waiting():
        assert len(a.blocked) > 20, a.key
        assert not a.blocked.endswith("."), "причина склеивается в фразу"


def _db(tmp_path):
    """Маленькая база: один продающийся товар и его вторая карточка (дубль).

    Дубль — тот же товар под тем же артикулом и с тем же именем. Разные
    товары с общим артикулом дублем не считаются (test_shared_article_*).
    """
    p = str(tmp_path / "t.db")
    con = sqlite3.connect(p)
    con.executescript(open(os.path.join(ROOT, "src", "taminot", "db",
                                        "schema.sql"), encoding="utf-8").read())
    today = datetime.date.today()
    con.execute("INSERT INTO stores(id,name) VALUES('s','Склад')")
    for pid, name, art in (("a", "Товар", "ART1"), ("b", "Товар", "ART1")):
        con.execute("INSERT INTO items(id,article,barcode,name_raw,name_key,unit)"
                    " VALUES(?,?,'',?,?,'шт')", (pid, art, name, name.lower()))
        con.execute("INSERT INTO stock_snapshots(snapshot_date,store_id,item_id,"
                    "qty,cost_price,sell_price) VALUES(?,?,?,?,?,?)",
                    (today.isoformat(), "s", pid, 5, 1000, 2000))
    for i in range(30):
        d = (today - datetime.timedelta(days=i)).isoformat()
        con.execute("INSERT INTO sales(id,sale_date,store_id,item_id,qty,price,"
                    "total,cost,profit,check_no) VALUES(?,?,?,?,?,?,?,?,?,'t')",
                    (i + 1, d, "s", "a", 2, 2000, 4000, 2000, 2000))
    con.commit()
    return p, con


def test_duplicate_count_has_one_source(tmp_path):
    """Два агента не должны называть разные числа об одном и том же.

    Ровно это и случилось 19.10: Сторож сказал «25 дублей», Снабженец —
    «27», потому что считали разными запросами.
    """
    from src.taminot.agents.majlis import _duplicates_summary
    from src.taminot.db import queries as q

    p, con = _db(tmp_path)
    direct = q.extra_cards(con)["extra"]
    con.close()
    assert direct == 1
    assert _duplicates_summary(p)["extra_cards"] == direct


def test_majlis_order_and_cross_talk(tmp_path):
    """Сторож говорит первым, главный — последним, ссылки не выдуманы."""
    from src.taminot.agents import majlis as M

    p, con = _db(tmp_path)
    con.close()
    mj = M.build(p, {"lead_days": 21, "safety_days": 3, "cover_after_days": 14})

    assert mj.turns[0].agent.key == "qorovul", "первым говорит Сторож данных"
    assert mj.turns[-1].agent.key == "boshliq", "последним — главный"

    # Дубль в базе есть, значит главный обязан сказать про него в
    # расчёте заказа — первой своей репликой, а не в решении.
    tam = next(t for t in mj.turns if t.agent.key == "boshliq")
    assert "Qorovul" in tam.text


def test_majlis_does_not_invent_cross_references(tmp_path):
    """Нет факта — нет реплики. Без дублей главный про них молчит."""
    from src.taminot.agents import majlis as M

    p, con = _db(tmp_path)
    # У карточки есть снимки остатков, внешний ключ их держит.
    con.execute("DELETE FROM stock_snapshots WHERE item_id='b'")
    con.execute("DELETE FROM items WHERE id='b'")
    con.commit()
    con.close()
    mj = M.build(p, {"lead_days": 21, "safety_days": 3, "cover_after_days": 14})
    tam = next(t for t in mj.turns if t.agent.key == "boshliq")
    assert "Qorovul" not in tam.text


# ───────────────────── личные боты агентов ─────────────────────

def _with_registry(monkeypatch, data):
    """Подменить реестр ботов, не трогая настоящий .telegram-state."""
    from src.taminot.agents import tg
    monkeypatch.setattr(tg, "_cache", data, raising=False)
    return tg


def test_agent_with_own_bot_uses_own_token(monkeypatch):
    from src.taminot.agents import BY_KEY
    tg = _with_registry(monkeypatch, {
        "tahlilchi": {"username": "citypharm_tahlilchi_bot",
                       "name": "x", "token": "111:AAA"}})
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "999:SHARED")
    assert tg.token_for(BY_KEY["tahlilchi"]) == "111:AAA"


def test_agent_without_bot_falls_back_to_shared(monkeypatch):
    """Полмесяца отдел жил на одном боте — он должен продолжать работать."""
    from src.taminot.agents import BY_KEY
    tg = _with_registry(monkeypatch, {})
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "999:SHARED")
    assert tg.token_for(BY_KEY["narxchi"]) == "999:SHARED"
    assert tg.bot_of(BY_KEY["narxchi"]) is None


def test_say_drops_signature_when_agent_has_a_face(monkeypatch):
    """Имя бота уже стоит над репликой — подписывать второй раз нельзя."""
    from src.taminot.agents import BY_KEY
    tg = _with_registry(monkeypatch, {
        "tahlilchi": {"username": "citypharm_tahlilchi_bot",
                      "name": "x", "token": "222:BBB"}})
    seen = {}

    def fake_send(chat_id, text, silent=False, _token=None, **kw):
        seen.update(chat_id=chat_id, text=text, token=_token)
        return {"message_id": 1}

    monkeypatch.setattr(tg, "send", fake_send)
    tg.say(-100, BY_KEY["tahlilchi"], "Класс A — 50 товаров.")
    assert seen["token"] == "222:BBB"
    assert "Tahlilchi" not in seen["text"], "агент подписался, хотя у него своё имя"
    assert "Класс A" in seen["text"]


def test_say_keeps_signature_without_a_face(monkeypatch):
    from src.taminot.agents import BY_KEY
    tg = _with_registry(monkeypatch, {})
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "999:SHARED")
    seen = {}

    def fake_send(chat_id, text, silent=False, _token=None, **kw):
        seen.update(text=text, token=_token)
        return {"message_id": 1}

    monkeypatch.setattr(tg, "send", fake_send)
    tg.say(-100, BY_KEY["narxchi"], "Без движения 581,2 млн.")
    assert seen["token"] is None, "общий бот берётся внутри send, не здесь"
    assert "Narx" in seen["text"], "без своего бота подпись обязательна"


def test_registry_covers_every_agent_or_says_who_is_missing():
    """Живой реестр: либо бот у всех, либо видно, у кого его нет.

    Тест не падает на неполном реестре — боты заводятся порциями,
    BotFather режет очередь. Падает он на другом: на записи без токена.
    """
    from src.taminot.agents import BOSHLIQ, RETIRED, ROSTER, tg

    reg = tg.bots(refresh=True)
    # Боты ушедших агентов остаются в реестре и в группе, пока их не
    # убрал человек, — это не ошибка, а хвост, о котором знаем.
    keys = {a.key for a in list(ROSTER) + [BOSHLIQ]} | set(RETIRED)
    assert set(reg) <= keys, "в реестре есть бот неизвестного агента: %s" % (
        set(reg) - keys)
    for key, rec in reg.items():
        assert rec.get("token"), "у %s запись без токена" % key
        assert rec["username"].endswith("bot"), rec["username"]


def test_markup_for_telegram():
    """Разметка агента → HTML Telegram. Подчёркивания в артикулах и
    юзернеймах не должны превращаться в курсив, а `<` — в тег."""
    from src.taminot.agents import tg
    out = tg._esc("**Кончится через 3 дня.** *если продажи не вырастут*\n"
                  "`MGS_2403` @citypharm_qorovul_bot 2*3=6 <18> &\n"
                  "> сколько осталось?")
    assert "<b>Кончится через 3 дня.</b>" in out
    assert "<i>если продажи не вырастут</i>" in out
    assert "<code>MGS_2403</code>" in out
    assert "@citypharm_qorovul_bot 2*3=6 &lt;18&gt; &amp;" in out
    assert "<blockquote>сколько осталось?</blockquote>" in out


