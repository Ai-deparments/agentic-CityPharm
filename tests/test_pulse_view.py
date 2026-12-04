"""Assembling the owner's page (agentco/pulse/view.py): three big numbers (the first available of sales, money, people),
"needs attention" only when something is wrong, a second row; comparisons only with a real point in the kept history;
amounts never converted; a failed block keeps its last value as stale; a layout hides, orders and adds."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from agentco.pulse.view import assemble
from agentco.schema import PulseBlock

TZ = timezone(timedelta(hours=5))
NOW = datetime(2026, 10, 17, 14, 5, tzinfo=TZ)


def block(id, slot, rank=0, compare="none", good="up", attention_when=None, unit="money", args=None, every=15):
    return PulseBlock(id=id, name={"en": id, "uz": id + " uz"}, tool="t", value="v", unit=unit, slot=slot, rank=rank,
                      compare=compare, good=good, attention_when=attention_when, args=args or {}, every=every)


def reading(value, at=NOW, error=None, last_good=None):
    row = {"value": value, "at": at, "error": error, "breakdown": None}
    if error:
        row["value"], row["last_good"] = None, last_good
    return row


def page(blocks, latest, history=None, closes=None, layout=None, currency="UZS", lang="en"):
    return assemble([(b.id.split(".")[0], b) for b in blocks], latest, history or (lambda b, at: None),
                    closes or (lambda b: None), layout, currency, NOW, lang)


SALES = block("pos.sales_today", "sales", compare="same_time_last_week", args={"date_from": "{today}"}, every=5)
WON = block("crm.won_today", "sales", rank=1)
CASH = block("bank.cash", "money", compare="yesterday_close")
AT_WORK = block("attendance.at_work", "people", unit="count")
LATE = block("attendance.late", "attention", good="down", attention_when="> 0", unit="count")
DEFECTS = block("inspection.open_defects", "attention", good="down", attention_when="> 0", unit="count")
ADS = block("ads.spend_today", "second", good="none")


def test_the_top_row_takes_the_first_available_of_each_slot():
    got = page([SALES, WON, CASH, AT_WORK], {"crm.won_today": reading({"UZS": 5.0}), "bank.cash": reading({"UZS": 9.0}),
                                             "attendance.at_work": reading(7.0)})
    assert [c["id"] for c in got["top"]] == ["crm.won_today", "bank.cash", "attendance.at_work"]   # no sales yet: CRM
    got = page([SALES, WON], {"pos.sales_today": reading({"UZS": 1.0}), "crm.won_today": reading({"UZS": 5.0})})
    assert [c["id"] for c in got["top"]] == ["pos.sales_today"] and got["top"][0]["name"] == "pos.sales_today"
    assert page([SALES], {"pos.sales_today": reading({"UZS": 1.0})}, lang="uz")["top"][0]["name"] == "pos.sales_today uz"


def test_two_currencies_show_the_main_one_big_and_the_others_small():
    week_ago = {"value": {"UZS": 100.0, "USD": 50.0}, "at": NOW - timedelta(days=7)}
    card = page([SALES], {"pos.sales_today": reading({"UZS": 150.0, "USD": 1240.0})},
                history=lambda b, at: week_ago)["top"][0]
    assert (card["main"], card["currency"], card["others"]) == (150.0, "UZS", {"USD": 1240.0})
    assert card["compare"] == {"state": "up", "good": True, "pct": 50.0, "against": "same_time_last_week"}
    only_usd = page([SALES], {"pos.sales_today": reading({"USD": 10.0, "EUR": 2.0})})["top"][0]
    assert (only_usd["main"], only_usd["currency"], only_usd["others"]) == (10.0, "USD", {"EUR": 2.0})


def test_no_reading_near_a_week_ago_means_no_comparison():
    asked = []
    card = page([SALES], {"pos.sales_today": reading({"UZS": 150.0})},
                history=lambda b, at: asked.append((b, at)))["top"][0]
    assert asked == [("pos.sales_today", NOW - timedelta(days=7))]
    assert card["compare"] == {"state": "none", "good": None, "pct": None, "against": "same_time_last_week"}
    cash = page([CASH], {"bank.cash": reading({"UZS": 90.0})}, closes=lambda b: {"value": {"UZS": 100.0}})["top"][0]
    assert cash["compare"]["state"] == "down" and cash["compare"]["good"] is False and cash["compare"]["pct"] == -10.0
    zero = page([CASH], {"bank.cash": reading({"UZS": 90.0})}, closes=lambda b: {"value": {"UZS": 0.0}})["top"][0]
    assert zero["compare"]["state"] == "up" and zero["compare"]["pct"] is None              # from nothing: no percent


def test_attention_shows_only_what_is_wrong():
    got = page([LATE, DEFECTS], {"attendance.late": reading(2.0), "inspection.open_defects": reading(0.0)})
    assert [c["id"] for c in got["attention"]] == ["attendance.late"]
    assert page([LATE], {"attendance.late": reading(0.0)})["attention"] == []


def test_a_stale_block_keeps_its_last_value_and_says_since_when():
    then = NOW - timedelta(hours=2)
    card = page([SALES], {"pos.sales_today": reading(None, error="unavailable",
                                                     last_good={"value": {"UZS": 80.0}, "at": then})})["top"][0]
    assert card["main"] == 80.0 and card["stale_since"] == then.isoformat()
    assert page([SALES], {"pos.sales_today": reading(None, error="unavailable", last_good=None)})["top"] == []


def test_nothing_real_connected_is_the_empty_state():
    platform = PulseBlock(id="platform.ai_cost_today", name="AI", tool="platform", slot="second", unit="money")
    got = assemble([("platform", platform)], {"platform.ai_cost_today": reading({"USD": 0.0})},
                   lambda b, at: None, lambda b: None, None, "UZS", NOW, "en")
    assert got["empty"] is True
    assert page([SALES], {})["empty"] is False                     # connected, nothing collected yet: not "connect"


def test_a_layout_hides_reorders_and_adds():
    latest = {"pos.sales_today": reading({"UZS": 1.0}), "crm.won_today": reading({"UZS": 5.0}),
              "ads.spend_today": reading({"USD": 3.0}), "bank.cash": reading({"UZS": 9.0})}
    got = page([SALES, WON, CASH, ADS], latest, layout=[{"id": "pos.sales_today", "hidden": True},
                                                        {"id": "crm.won_today", "hidden": False},
                                                        {"id": "bank.cash", "hidden": True}])
    assert [c["id"] for c in got["top"]] == ["crm.won_today"]                  # sales hidden: the next of its slot
    assert [c["id"] for c in got["second"]] == ["ads.spend_today"]
    assert got["hidden"] == ["bank.cash", "pos.sales_today"]                      # for the Customize dialog
    got = page([SALES, WON, ADS], latest, layout=[{"id": "ads.spend_today", "hidden": False},
                                                  {"id": "crm.won_today", "hidden": False, "added": True}])
    assert [c["id"] for c in got["second"]] == ["ads.spend_today", "crm.won_today"]   # added below, in its order
    assert {a["id"] for a in got["available"]} == {"pos.sales_today", "crm.won_today", "ads.spend_today"}


def test_an_old_reading_is_stale_and_compared_with_its_own_moment():
    asked = []
    then = NOW - timedelta(hours=2)
    card = page([SALES], {"pos.sales_today": reading({"UZS": 80.0}, at=then)},
                history=lambda b, at: asked.append(at))["top"][0]
    assert card["stale_since"] == then.isoformat() and asked == [then - timedelta(days=7)]
    fresh = page([SALES], {"pos.sales_today": reading({"UZS": 80.0}, at=NOW - timedelta(minutes=10))})["top"][0]
    assert fresh["stale_since"] is None                                       # within 3 × every (and 30 minutes)


def test_a_days_number_from_an_earlier_day_is_not_todays():
    last_night = datetime(2026, 10, 16, 23, 55, tzinfo=TZ)
    got = page([SALES, WON], {"pos.sales_today": reading({"UZS": 9e6}, at=last_night), "crm.won_today": reading({"UZS": 5.0})})
    assert [c["id"] for c in got["top"]] == ["crm.won_today"]                  # yesterday's total is not "Sales today"
    assert [w["id"] for w in got["waiting"]] == ["pos.sales_today"]


def test_a_block_that_never_answered_is_listed_as_waiting_not_dropped():
    got = page([SALES, CASH], {"bank.cash": reading({"UZS": 9.0}),
                               "pos.sales_today": reading(None, error="unavailable", last_good=None)})
    assert [w["id"] for w in got["waiting"]] == ["pos.sales_today"]
    assert page([SALES], {})["waiting"] == [{"id": "pos.sales_today", "name": "pos.sales_today"}]


def test_saving_the_layout_unchanged_moves_nothing_and_only_added_blocks_join_the_second_row():
    latest = {"pos.sales_today": reading({"UZS": 1.0}), "crm.won_today": reading({"UZS": 5.0}),
              "attendance.late": reading(0.0), "ads.spend_today": reading({"USD": 3.0})}
    blocks = [SALES, WON, LATE, ADS]
    plain = page(blocks, latest)
    same = page(blocks, latest, layout=[{"id": a["id"], "hidden": False} for a in plain["available"]])
    assert [c["id"] for c in same["second"]] == [c["id"] for c in plain["second"]] == ["ads.spend_today"]
    added = page(blocks, latest, layout=[{"id": "crm.won_today", "hidden": False, "added": True}])
    assert [c["id"] for c in added["second"]] == ["ads.spend_today", "crm.won_today"] and added["added"] == ["crm.won_today"]
