"""Мёртвый сток по группам — для графиков на странице «Мёртвый груз»."""
import pathlib
import sys
from decimal import Decimal

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))

from taminot.core.abc import dead_groups  # noqa: E402

ROWS = [
    {"money": "600", "cat": "Ибупрофен"},
    {"money": "300", "cat": "Бинти"},
    {"money": "50", "cat": "Vitaminlar"},
    {"money": "30", "cat": "Gigiyena"},
    {"money": "20", "cat": "Gigiyena"},
]


def test_top_and_rest_sum_to_total():
    g = dead_groups(ROWS, lambda r: r["cat"], top=2)
    assert [x["key"] for x in g] == ["Ибупрофен", "Бинти", None]
    assert g[2]["money"] == Decimal("100") and g[2]["n"] == 3
    assert sum(x["money"] for x in g) == Decimal("1000")
    assert [x["share"] for x in g] == [Decimal("60.0"), Decimal("30.0"), Decimal("10.0")]


def test_no_rest_when_groups_fit():
    g = dead_groups(ROWS, lambda r: r["cat"], top=10)
    assert None not in [x["key"] for x in g]
    assert g[-1]["key"] == "Vitaminlar" or g[-1]["key"] == "Gigiyena"


def test_fixed_order_keeps_empty_groups():
    g = dead_groups(ROWS, lambda r: "old" if r["cat"] == "Ибупрофен" else "new", order=["new", "mid", "old"])
    assert [x["key"] for x in g] == ["new", "mid", "old"]
    assert g[1]["money"] == Decimal("0") and g[1]["n"] == 0 and g[1]["share"] == Decimal("0")
    assert g[2]["share"] == Decimal("60.0")


def test_empty():
    assert dead_groups([], lambda r: r["cat"]) == []
