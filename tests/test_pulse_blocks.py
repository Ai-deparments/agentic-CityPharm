"""Pulse blocks (docs/business-home.md): a capability contract's `pulse:` names the question to call and where its
headline number is in the answer; agentco/pulse/blocks.py reads it — the source's numbers, only summed or counted."""

from __future__ import annotations

from datetime import date

from agentco.pulse.blocks import block_value, read_breakdown, read_value, resolve_args
from agentco.schema import PulseBlock, PulseBreakdown


def test_a_path_sums_a_list_and_each_currency_apart():
    answer = {"branches": [{"revenue": {"UZS": 100, "USD": 2}}, {"revenue": {"UZS": 50}}]}
    assert read_value(answer, "branches[].revenue") == {"UZS": 150.0, "USD": 2.0}


def test_a_path_reads_a_field_and_counts_a_filter():
    assert read_value({"summary": {"present": 7}}, "summary.present") == 7.0
    people = {"people": [{"status": "late"}, {"status": "present"}, {"status": "late"}]}
    assert read_value(people, "count(people[status=late])") == 2.0
    assert read_value(people, "count(people[status!=late])") == 1.0
    assert read_value(people, "count(people[])") == 3.0
    assert read_value(people, "count(people[status=present|late])") == 3.0


def test_a_path_groups_amounts_by_a_field():
    accounts = {"accounts": [{"currency": "UZS", "balance": 10}, {"currency": "USD", "balance": 3},
                             {"currency": "UZS", "balance": 5}]}
    assert read_value(accounts, "accounts[].balance@currency") == {"UZS": 15.0, "USD": 3.0}


def test_a_null_or_missing_number_is_none_not_zero():
    assert read_value({"rows": [{"sellable": None}]}, "rows[].sellable") is None
    assert read_value({"rows": [{"sellable": 4}, {"sellable": None}]}, "rows[].sellable") is None   # partly unknown
    assert read_value({}, "summary.present") is None
    assert read_value({"error": "down"}, "summary.present") is None


def test_args_are_dates_on_the_companys_clock():
    assert resolve_args({"date_from": "{today}", "date_to": "{days_ago:7}", "y": "{yesterday}", "n": 3},
                        date(2026, 10, 17)) == {"date_from": "2026-10-17", "date_to": "2026-10-10",
                                                "y": "2026-10-16", "n": 3}
    assert resolve_args({"period": "{month}"}, date(2026, 10, 17)) == {"period": "2026-10"}


def test_a_breakdown_is_labelled_rows_largest_first_at_most_50():
    answer = {"branches": [{"branch": f"B{i}", "revenue": {"UZS": i}} for i in range(60)]}
    rows = read_breakdown(answer, PulseBreakdown(rows="branches[]", label="branch", value="revenue"))
    assert len(rows) == 50 and rows[0] == {"label": "B59", "value": {"UZS": 59.0}}
    people = {"people": [{"employee": "Lola", "status": "late"}, {"employee": "Aziz", "status": "present"}]}
    assert read_breakdown(people, PulseBreakdown(rows="people[]", label="employee", value="status")) == \
        [{"label": "Lola", "value": "late"}, {"label": "Aziz", "value": "present"}]       # texts keep their order


def test_an_answer_with_one_currency_field_gives_its_amount_in_that_currency():
    block = PulseBlock(id="crm.won", name="Won", tool="deals", value="won.amount", unit="money", slot="sales",
                       currency="currency")
    assert block_value({"currency": "UZS", "won": {"count": 1, "amount": 18000000}}, block) == {"UZS": 18000000.0}
    counted = PulseBlock(id="crm.n", name="N", tool="deals", value="won.count", slot="second")
    assert block_value({"currency": "UZS", "won": {"count": 1}}, counted) == 1.0
    assert block_value({"won": {"amount": None}}, block) is None


def test_a_count_takes_several_conditions_and_null_and_booleans_as_written():
    people = {"people": [{"status": "late", "check_out": None}, {"status": "present", "check_out": "17:00"},
                         {"status": "present", "check_out": None}, {"status": "absent", "check_out": None}]}
    assert read_value(people, "count(people[status=present|late,check_out=null])") == 2.0
    cams = {"cameras": [{"name": "A", "online": True}, {"name": "B", "online": False}]}
    assert read_value(cams, "count(cameras[online=false])") == 1.0


def test_a_breakdown_lists_only_the_rows_its_filter_names():
    cams = {"cameras": [{"name": "Kassa", "online": True, "branch": "X"}, {"name": "Ombor", "online": False, "branch": "X"}]}
    assert read_breakdown(cams, PulseBreakdown(rows="cameras[online=false]", label="name", value="branch")) == \
        [{"label": "Ombor", "value": "X"}]
