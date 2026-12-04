"""What the HR department's AI agents may read of the HR module (docs/integration/SECURITY_PLAN.md §4, §6 "Privacy:
agent connectors never return personal or salary fields").

The rows are made through the HR module's real models (core, time_off, payroll), with every sensitive column filled
with CANARY values, and read through the real connectors (hr-timeoff, hr-payroll-summary) in real mode.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterator, List, Set

import pytest

from hrapp import contracts
from hrapp.apps.hr.agents import data
from hrapp.runtime.connectors import load_python_tools
from hrapp.runtime.store import Store

MARKET = Path(__file__).resolve().parents[2] / "marketplace"

# No answer an agent gets may carry a key that names one of these (the owner's rule).
FORBIDDEN = ("salary", "base_pay", "bank", "iban", "swift", "account", "card", "passport", "pinfl", "address", "phone",
             "email", "birth", "reason", "note", "comment", "medical", "diagnos", "telegram", "attachment", "payslip")

# department → people; each person's gross is a number found nowhere else, so a leak of one is seen
PEOPLE = {"Sotuv": ["Ali Valiyev", "Bobur Karimov", "Dilnoza Rahimova", "Elyor Tursunov"],
          "Ombor": ["Farhod Nazarov", "Gulnora Saidova"], "Ofis": ["Hasan Yusupov"]}
GROSS = {"Ali Valiyev": 1_100_007, "Bobur Karimov": 1_200_011, "Dilnoza Rahimova": 1_300_013, "Elyor Tursunov": 1_400_017,
         "Farhod Nazarov": 2_100_019, "Gulnora Saidova": 2_200_023, "Hasan Yusupov": 9_900_029}


NAME_PARTS = sorted({part for name in GROSS for part in name.split()})    # every first and last name the fixtures seed


def keys(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for k, v in value.items():
            yield str(k)
            yield from keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from keys(v)


# ... nor a key that names or numbers a person (the owner's decision, 2026-11-10: anonymized aggregates only).
FORBIDDEN_EXACT = {"employee", "name", "full_name", "first_name", "last_name", "employee_id", "legacy_id", "id", "person",
                   "people_names", "names", "handle", "manager", "assignee"}


def forbidden_keys(value: Any) -> List[str]:
    return sorted({k for k in keys(value) if k.lower() in FORBIDDEN_EXACT or any(f in k.lower() for f in FORBIDDEN)})


def names_in(value: Any) -> List[str]:
    """The seeded people's first or last names found anywhere in an answer's JSON."""
    text = json.dumps(value, default=str, ensure_ascii=False)
    return sorted(part for part in NAME_PARTS if part in text)


def beyond_contract(schema: Dict[str, Any], value: Any, at: str = "") -> List[str]:
    """Keys of `value` its contract's shape does not name: an answer is an allow-list, nothing rides along."""
    out: List[str] = []
    if isinstance(value, dict):
        props = schema.get("properties") or {}
        for k, v in value.items():
            if k not in props:
                out.append(f"{at}{k}")
            else:
                out += beyond_contract(props[k], v, f"{at}{k}.")
    elif isinstance(value, list):
        for v in value:
            out += beyond_contract(schema.get("items") or {}, v, at)
    return out


def check(capability: str, tool: str, answer: Dict[str, Any]) -> Dict[str, Any]:
    spec = contracts.tool(capability, tool)
    assert "error" not in answer, answer
    assert contracts.problems(spec.returns, answer) == [], (tool, answer)
    assert beyond_contract(spec.returns, answer) == [], (tool, answer)
    assert forbidden_keys(answer) == [], (tool, answer)
    assert "CANARY" not in json.dumps(answer, default=str), (tool, answer)
    assert names_in(answer) == [], (tool, answer)
    return answer


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setattr(data, "STORE", None)
    return Store()


def _people(store) -> Dict[str, int]:
    """The core's people (real models), each with a phone on the staff list that no answer may show."""
    from hrapp.apps.hr.core.models import Department, EmployeeProfile
    from hrapp.apps.staff.models import Employee
    ids: Dict[str, int] = {}
    with store.using():
        for dept, names in PEOPLE.items():
            d = store.manager(Department).create(key=dept.lower(), name=dept)
            for name in names:
                first, last = name.split()
                row = store.manager(Employee).create(full_name=name, position="", status="active", phone="+998900000000")
                ids[name] = store.manager(EmployeeProfile).create(
                    employee=row, first_name=first, last_name=last, department=d, work_email="CANARY@example.com").id
    return ids


@pytest.fixture
def hr(store):
    """A company with the HR module: people, leave, balances, a holiday and two payroll periods, as the modules' own
    models write them."""
    from datetime import date as D
    from hrapp.apps.hr.payroll.models import PayrollPeriod, PayrollProfile, PayrollRecord
    from hrapp.apps.hr.time_off.models import Holiday, LeaveBalance, LeaveRequest, LeaveType
    ids = _people(store)
    with store.using():
        m = store.manager
        annual, sick = m(LeaveType).create(name="Annual leave"), m(LeaveType).create(name="Sick leave")
        leave = [("Ali Valiyev", sick, D(2026, 10, 5), D(2026, 10, 7), "APPROVED", "CANARY migraine, doctor's letter"),
                 ("Farhod Nazarov", annual, D(2026, 10, 1), D(2026, 10, 10), "APPROVED", "CANARY family trip"),
                 ("Hasan Yusupov", annual, D(2026, 11, 1), D(2026, 11, 3), "APPROVED", ""),
                 ("Bobur Karimov", sick, D(2026, 10, 6), D(2026, 10, 6), "PENDING", "CANARY surgery"),
                 ("Gulnora Saidova", annual, D(2026, 10, 20), D(2026, 10, 22), "PENDING", ""),
                 ("Elyor Tursunov", annual, D(2026, 10, 6), D(2026, 10, 8), "REJECTED", "CANARY"),
                 ("Dilnoza Rahimova", annual, D(2026, 10, 6), D(2026, 10, 8), "CANCELLED", "CANARY"),
                 # 1–3 December: four of Sotuv away, two of Ombor, the one of Ofis
                 ("Ali Valiyev", annual, D(2026, 11, 28), D(2026, 12, 3), "APPROVED", "CANARY"),
                 ("Bobur Karimov", annual, D(2026, 12, 1), D(2026, 12, 3), "APPROVED", ""),
                 ("Dilnoza Rahimova", sick, D(2026, 12, 1), D(2026, 12, 9), "APPROVED", "CANARY flu"),
                 ("Elyor Tursunov", annual, D(2026, 12, 2), D(2026, 12, 2), "APPROVED", ""),
                 ("Farhod Nazarov", annual, D(2026, 12, 1), D(2026, 12, 2), "APPROVED", ""),
                 ("Gulnora Saidova", sick, D(2026, 12, 3), D(2026, 12, 3), "APPROVED", "CANARY"),
                 ("Hasan Yusupov", annual, D(2026, 12, 1), D(2026, 12, 1), "APPROVED", ""),
                 ("Hasan Yusupov", annual, D(2026, 12, 20), D(2026, 12, 21), "APPROVED", "")]
        for name, kind, first, last, status, note in leave:
            m(LeaveRequest).create(employee_id=ids[name], leave_type=kind, date_from=first, date_to=last,
                                   total_days=(last - first).days + 1, status=status, note=note,
                                   attachment_name="CANARY-scan.pdf", decision_comment="CANARY",
                                   assignee_id=ids["Hasan Yusupov"])
        for i, name in enumerate(ids):                     # everyone holds annual leave; only two hold sick leave
            m(LeaveBalance).create(employee_id=ids[name], leave_type=annual, period_year=2026, days=10 + i,
                                   pending_days=1, description="CANARY")
        for name, days in (("Ali Valiyev", "3.5"), ("Bobur Karimov", "7")):
            m(LeaveBalance).create(employee_id=ids[name], leave_type=sick, period_year=2026, days=days)
        m(Holiday).create(name="Navro'z", date_from=D(2026, 3, 21), date_to=D(2026, 3, 21))
        # made open, filled, then closed: a FROZEN or PAID month takes no new records (payroll v2, decisions/018)
        september = m(PayrollPeriod).create(period_start=D(2026, 9, 1), period_end=D(2026, 9, 30), status="CALCULATED")
        august = m(PayrollPeriod).create(period_start=D(2026, 8, 1), period_end=D(2026, 8, 31), status="CALCULATED")
        for name, gross in GROSS.items():
            m(PayrollRecord).create(period=september, employee_id=ids[name], base_salary=gross, actual=gross, gross=gross,
                                    total_deductions=100_000, net=gross - 100_000)
            m(PayrollProfile).create(employee_id=ids[name], base_salary=gross, bank_name="CANARY Bank",
                                     account_name="CANARY", account_number="CANARY-8600", iban="CANARY-UZ00",
                                     dependents=[{"name": "CANARY", "relationship": "child"}])
        for name in ("Ali Valiyev", "Hasan Yusupov"):      # a period only two people were paid in
            m(PayrollRecord).create(period=august, employee_id=ids[name], base_salary=GROSS[name], actual=GROSS[name],
                                    gross=GROSS[name], total_deductions=0, net=GROSS[name])
        m(PayrollPeriod).filter(id=september.id).update(status="FROZEN")
        m(PayrollPeriod).filter(id=august.id).update(status="PAID")
    return store


def timeoff(store=None, mode="real"):
    return load_python_tools("hr-timeoff", "tools.py", mode, MARKET, store=store)


def payroll(store=None, mode="real"):
    return load_python_tools("hr-payroll-summary", "tools.py", mode, MARKET, store=store)


# ------------------------------------------------------------------------------------------------- time off
def test_who_is_off_is_counts_per_department_and_day_never_a_person(hr):
    out = check("timeoff", "who_is_off", timeoff(hr)["who_is_off"](date_from="2026-12-01", date_to="2026-12-03"))
    assert out == {"date_from": "2026-12-01", "date_to": "2026-12-03", "total": 7,
                   "by_department": [{"department": "Sotuv", "people": 4, "days": 10},        # days inside the range only
                                     {"department": data.OTHER, "people": 3, "days": 4}],   # Ombor (2) and Ofis (1) together
                   "by_day": [{"date": "2026-12-01", "people": 5}, {"date": "2026-12-02", "people": 5},
                              {"date": "2026-12-03", "people": 4}]}
    assert all(row["people"] >= data.MIN_GROUP for row in out["by_department"])
    text = json.dumps(out)
    assert "Sick" not in text and "leave_type" not in text and "people\": [" not in text
    one = check("timeoff", "who_is_off", timeoff(hr)["who_is_off"](date_from="2026-12-01", date_to="2026-12-03",
                                                                 department="sotuv"))
    assert one["total"] == 4 and one["by_department"] == [{"department": "Sotuv", "people": 4, "days": 10}]


def test_who_is_off_withholds_what_would_point_at_one_person(hr):
    tools = timeoff(hr)
    few = check("timeoff", "who_is_off", tools["who_is_off"](date_from="2026-10-05", date_to="2026-10-09"))
    assert few == {"date_from": "2026-10-05", "date_to": "2026-10-09", "total": 2, "by_department": None, "by_day": None}
    nobody = check("timeoff", "who_is_off", tools["who_is_off"](date_from="2026-07-01"))
    assert nobody["total"] == 0 and nobody["by_department"] is None and nobody["by_day"] is None
    # three away, one in each of three departments: no department row can be shown, only all of them together
    spread = check("timeoff", "who_is_off", tools["who_is_off"](date_from="2026-12-01", date_to="2026-12-01", department=""))
    assert spread["total"] == 5
    for small in ("Ofis", "Ombor", "No such department"):                        # one or two people work there
        out = tools["who_is_off"](date_from="2026-12-01", date_to="2026-12-03", department=small)
        assert out.get("withheld") is True and set(out) == {"error", "withheld"} and names_in(out) == []
    in_big = check("timeoff", "who_is_off", tools["who_is_off"](date_from="2026-10-05", department="Sotuv"))
    assert in_big == {"date_from": "2026-10-05", "date_to": "2026-10-05", "total": 1, "by_department": None, "by_day": None}
    assert "92" in tools["who_is_off"](date_from="2026-01-01", date_to="2026-12-31")["error"]


def test_no_contract_answer_carries_a_seeded_persons_name_or_an_identifier(hr):
    """Every question of both contracts, with and without its filters: anonymized aggregates only."""
    t, p = timeoff(hr), payroll(hr)
    answers = [t["who_is_off"](date_from="2026-12-01", date_to="2026-12-03"), t["who_is_off"](date_from="2026-10-05"),
               t["who_is_off"](date_from="2026-11-28", date_to="2026-12-31", department="Sotuv"),
               t["who_is_off"](date_from="2026-12-01", department="Ofis"), t["pending_leave_requests_count"](),
               t["leave_balance_summary"](year=2026), t["leave_balance_summary"](year=2026, department="Ofis"),
               t["leave_balance_summary"](year=2026, department="Sotuv"), t["holidays"](year=2026),
               p["payroll_period_totals"](), p["payroll_period_totals"](period="2026-08"),
               p["headcount_cost_by_department"](period="2026-09-15"), p["headcount_cost_by_department"](period="2026-08")]
    assert len(answers) == 13 and sum("error" not in a for a in answers) == 10
    ids = _all_ids(hr)
    for out in answers:
        assert names_in(out) == [] and forbidden_keys(out) == [], out
        assert "CANARY" not in json.dumps(out, default=str), out
        for value in _lists(out):                          # every list is of totals: no row could be one person's
            for item in value:
                assert not ({"employee", "name", "id"} & set(item)), item
    assert len(ids) == 7


def _all_ids(store) -> List[int]:
    from hrapp.apps.hr.core.models import EmployeeProfile
    with store.using():
        return list(store.manager(EmployeeProfile).values_list("id", flat=True))


def _lists(value: Any) -> Iterator[List[Dict[str, Any]]]:
    if isinstance(value, dict):
        for v in value.values():
            yield from _lists(v)
    elif isinstance(value, list):
        yield value


def test_pending_requests_are_counts_without_names(hr):
    out = check("timeoff", "pending_leave_requests_count", timeoff(hr)["pending_leave_requests_count"]())
    assert out == {"pending": 2, "oldest_since": "2026-10-06",
                   "by_type": [{"leave_type": "Annual leave", "pending": 1}, {"leave_type": "Sick leave", "pending": 1}]}
    assert names_in(out) == []


def test_leave_balances_are_totals_and_a_small_group_shows_no_days(hr):
    out = check("timeoff", "leave_balance_summary", timeoff(hr)["leave_balance_summary"](year=2026))
    annual, sick = out["types"]
    assert annual == {"leave_type": "Annual leave", "employees": 7, "days_available": 91.0, "days_pending": 7.0,
                      "days_average": 13.0}
    assert sick == {"leave_type": "Sick leave", "employees": 2, "days_available": None, "days_pending": None,
                    "days_average": None}                   # two people: a total would be one person's balance
    small = check("timeoff", "leave_balance_summary", timeoff(hr)["leave_balance_summary"](year=2026, department="Ofis"))
    assert small["types"] == [{"leave_type": "Annual leave", "employees": 1, "days_available": None, "days_pending": None,
                               "days_average": None}]


def test_holidays(hr):
    out = check("timeoff", "holidays", timeoff(hr)["holidays"](year=2026))
    assert out["holidays"] == [{"title": "Navro'z", "date_from": "2026-03-21", "date_to": "2026-03-21", "office": None}]


def test_wrong_arguments_are_refused_with_words(hr):
    tools = timeoff(hr)
    assert "YYYY-MM-DD" in tools["who_is_off"](date_from="yesterday")["error"]
    assert "before" in tools["who_is_off"](date_from="2026-10-09", date_to="2026-10-01")["error"]
    assert "year" in tools["holidays"](year="soon")["error"]
    assert "YYYY-MM" in payroll(hr)["payroll_period_totals"](period="September")["error"]


# ------------------------------------------------------------------------------------------------- payroll
def test_payroll_totals_never_show_one_persons_pay(hr):
    out = check("payroll_summary", "payroll_period_totals", payroll(hr)["payroll_period_totals"](period="2026-09"))
    assert (out["period_start"], out["period_end"], out["status"], out["currency"]) == ("2026-09-01", "2026-09-30", "frozen", "UZS")
    assert out["employees"] == 7 and out["gross_minor"] == sum(GROSS.values())
    assert out["net_minor"] == sum(GROSS.values()) - 7 * 100_000
    rows = {r["department"]: r for r in out["by_department"]}
    assert set(rows) == {"Sotuv", data.OTHER}               # Ombor (2) and Ofis (1) only together
    assert rows[data.OTHER] == {"department": data.OTHER, "employees": 3,
                                "gross_minor": GROSS["Farhod Nazarov"] + GROSS["Gulnora Saidova"] + GROSS["Hasan Yusupov"],
                                "net_minor": GROSS["Farhod Nazarov"] + GROSS["Gulnora Saidova"] + GROSS["Hasan Yusupov"] - 300_000}
    assert all(r["employees"] >= data.MIN_GROUP for r in out["by_department"])
    numbers = _numbers(out)
    assert not numbers & set(GROSS.values()) and not numbers & {g - 100_000 for g in GROSS.values()}
    assert names_in(out) == []


def test_headcount_cost_by_department_is_about_three_people_or_more(hr):
    out = check("payroll_summary", "headcount_cost_by_department", payroll(hr)["headcount_cost_by_department"]())
    assert out["total_minor"] == sum(GROSS.values()) and out["period_start"] == "2026-09-01"     # the latest period
    assert [d["department"] for d in out["departments"]] == [data.OTHER, "Sotuv"]
    for d in out["departments"]:
        assert d["employees"] >= data.MIN_GROUP and d["average_minor"] == d["gross_minor"] // d["employees"]
    assert round(sum(d["share"] for d in out["departments"]), 2) == 1.0
    assert not _numbers(out) & set(GROSS.values())


def test_a_period_with_fewer_than_three_people_paid_is_withheld(hr):
    for tool in ("payroll_period_totals", "headcount_cost_by_department"):
        out = payroll(hr)[tool](period="2026-08")
        assert out.get("withheld") is True and set(out) == {"error", "withheld"}
        assert not _numbers(out) & set(GROSS.values()) and forbidden_keys(out) == []
    assert "No payroll period" in payroll(hr)["payroll_period_totals"](period="2020-01")["error"]


def _numbers(value: Any) -> Set[int]:
    if isinstance(value, dict):
        return set().union(*[_numbers(v) for v in value.values()]) if value else set()
    if isinstance(value, list):
        return set().union(*[_numbers(v) for v in value]) if value else set()
    return {int(value)} if isinstance(value, (int, float)) and not isinstance(value, bool) else set()


def row(department, employees, gross):
    return {"department": department, "employees": employees, "gross": gross, "net": gross}


def test_safe_groups_never_leaves_a_row_one_could_subtract_to_a_person():
    big = [row("A", 5, 500), row("B", 3, 300)]
    assert data.safe_groups(big) == big                                         # nothing small: as it is
    merged = data.safe_groups([row("A", 5, 500), row("B", 2, 30), row(None, 1, 7)])
    assert merged == [row("A", 5, 500), row(data.OTHER, 3, 37)]
    folded = data.safe_groups([row("A", 5, 500), row("B", 3, 300), row("C", 1, 9)])   # one small: the next smallest joins it
    assert folded == [row("A", 5, 500), row(data.OTHER, 4, 309)]
    assert data.safe_groups([row("A", 1, 5), row("B", 1, 6)]) is None           # the whole company is too few
    assert data.safe_groups([]) == []
    for rows in (merged, folded):
        assert all(r["employees"] >= data.MIN_GROUP for r in rows)
    away = [{"department": "A", "people": 1, "days": 5}, {"department": "B", "people": 1, "days": 1},
            {"department": "C", "people": 1, "days": 2}]
    assert data.safe_groups(away, "people", ("days",)) == [{"department": data.OTHER, "people": 3, "days": 8}]
    assert data.safe_groups(away[:2], "people", ("days",)) is None


# ------------------------------------------------------------------------------------------------- the guard
def test_clean_drops_every_personal_key_at_any_depth():
    dirty = {"employee": "Ali", "phone": "+998", "employees": 4, "people": 2, "id": 7, "department": "Sotuv",
             "by_department": [{"department": "Sotuv", "full_name": "Ali V", "first_name": "Ali", "employee_id": 3,
                                "legacy_id": "emp-001", "name": "Ali", "base_salary": 1, "bank_name": "X",
                                "passport_no": "AA", "home_address": "Y", "note": "sick", "reason": "flu", "days": 2,
                                "inner": {"iban": "UZ", "pending": 1, "inn": "3", "title": "Navro'z"}}],
             "days_pending": 3, "gross_minor": 10, "leave_type": "Annual"}
    assert data.clean(dirty) == {"employees": 4, "people": 2, "department": "Sotuv",
                                 "by_department": [{"department": "Sotuv", "days": 2,
                                                    "inner": {"pending": 1, "title": "Navro'z"}}],
                                 "days_pending": 3, "gross_minor": 10, "leave_type": "Annual"}


def test_every_reader_is_guarded_and_a_personal_key_cannot_ride_along(hr, monkeypatch):
    for name in ("who_is_off", "pending_leave_requests", "leave_balance_summary", "holidays", "payroll_period_totals",
                 "headcount_cost_by_department"):
        assert getattr(data, name).__wrapped__ is not None, name                # @guarded
    monkeypatch.setattr(data, "iso", lambda value: {"phone": "+998", "value": str(value)})   # a reader gone wrong
    out = timeoff(hr)["holidays"](year=2026)
    assert out["holidays"][0]["date_from"] == {"value": "2026-03-21"}


def test_the_demo_answers_are_marked_and_carry_nothing_personal():
    for tools, capability in ((timeoff(mode="mock"), "timeoff"), (payroll(mode="mock"), "payroll_summary")):
        for name, tool in tools.items():
            out = tool()
            assert out["demo"] is True and forbidden_keys(out) == [], name
            spec = contracts.tool(capability, name)
            assert beyond_contract(spec.returns, {k: v for k, v in out.items() if k != "demo"}) == [], name


# ------------------------------------------------------------------------------------------------- the modules absent
def _without(monkeypatch, *gone: str) -> None:
    """The database as if these were not in it: a table ("hr_holiday") or one column ("hr_payroll_record.gross")."""
    real = data.columns

    def columns(table: str) -> set:
        if table in gone:
            return set()
        return real(table) - {g.split(".")[1] for g in gone if g.startswith(table + ".")}
    monkeypatch.setattr(data, "columns", columns)


def test_without_the_modules_tables_every_tool_says_what_is_missing(hr, monkeypatch):
    """A company whose database has only the core's tables (migrated before the modules were there)."""
    _without(monkeypatch, "hr_time_off_request", "hr_leave_type", "hr_leave_balance", "hr_holiday", "hr_payroll_period",
             "hr_payroll_record")
    asked = {**timeoff(hr), **payroll(hr)}
    assert len(asked) == 6
    for name, tool in asked.items():
        out = tool()
        assert out.get("unavailable") is True and "demo" not in out and set(out) == {"error", "unavailable"}, name
    assert "table hr_time_off_request" in asked["who_is_off"]()["error"]
    assert "table hr_leave_balance" in asked["leave_balance_summary"]()["error"]
    assert "table hr_holiday" in asked["holidays"]()["error"]
    assert "table hr_payroll_period" in asked["payroll_period_totals"]()["error"]


def test_a_table_shaped_differently_is_named_not_crashed_on(hr, monkeypatch):
    _without(monkeypatch, "hr_payroll_record.gross", "hr_time_off_request.date_from")
    out = payroll(hr)["payroll_period_totals"]()
    assert out["unavailable"] is True and "hr_payroll_record.gross" in out["error"]
    out = timeoff(hr)["who_is_off"]()
    assert out["unavailable"] is True and "hr_time_off_request.date_from" in out["error"]
    assert "error" not in timeoff(hr)["holidays"](year=2026)                     # what is whole still answers
    _without(monkeypatch, "hr_employee_profile.department_id")
    assert "hr_employee_profile.department_id" in timeoff(hr)["who_is_off"]()["error"]


def test_the_readers_name_the_real_tables_and_columns(store):
    """Every table and column data.py asks for is one the HR module's models make (a rename there fails here)."""
    data.bind(store)
    assert data.ready("leave", "balance", "holiday", "payroll") is None
    from hrapp.apps.hr.payroll.models import PayrollPeriod, PayrollRecord
    from hrapp.apps.hr.time_off.models import Holiday, LeaveBalance, LeaveRequest, LeaveType
    tables = {t for need in data.NEEDS.values() for names, _ in need for t in names}
    assert tables == {m._meta.db_table for m in (LeaveRequest, LeaveType, LeaveBalance, Holiday, PayrollPeriod,
                                                 PayrollRecord)} | {"hr_employee_profile", "hr_department"}


def test_outside_the_running_company_there_is_nothing_to_read(monkeypatch):
    monkeypatch.setattr(data, "STORE", None)
    for tool in {**timeoff(), **payroll()}.values():
        out = tool()
        assert out["unavailable"] is True and "running company" in out["error"]


def test_a_failing_database_is_an_answer_without_its_words(hr, monkeypatch):
    def broken(sql, args=()):
        raise RuntimeError("SELECT account_number FROM hr_payroll_profile -- CANARY")
    monkeypatch.setattr(data, "_fetch", broken)
    out = payroll(hr)["payroll_period_totals"]()
    assert out == {"error": "The HR module's data cannot be read now (RuntimeError)", "unavailable": True}


def test_the_data_module_imports_no_module_models():
    source = Path(data.__file__).read_text(encoding="utf-8")
    assert "import models" not in source and ".models import" not in source and ".objects" not in source
    assert "__dict__" not in source.replace("or its `__dict__`", "") and "SELECT *" not in source


# ------------------------------------------------------------------------------------------------- real mode: today
def test_real_mode_who_is_off_uses_the_company_clock_today_not_the_fixed_demo_window(store):
    """Gap 4: real mode reads the running company's TODAY (the company clock), not the connector's fixed demo window
    (2026-10-05..07). An approved leave covering today shows as today's window — while the demo answer stays the old
    fixed dates and is marked demo. (The engine binds every python connector to the company store, engine.py ~204, so a
    deployed company turned to real reads its own tables; the default stays mock like every department connector.)"""
    from datetime import date as D, timedelta

    from hrapp.apps.hr.core.models import Department, EmployeeProfile
    from hrapp.apps.hr.time_off.models import LeaveRequest, LeaveType
    from hrapp.apps.staff.models import Employee
    from hrapp.runtime.clock import company_date

    today = company_date()
    with store.using():
        dept = store.manager(Department).create(key="sotuv", name="Sotuv")
        annual = store.manager(LeaveType).create(name="Annual leave")
        for i in range(3):                                   # three in one department: a department row may be shown
            emp = store.manager(Employee).create(full_name=f"Node {i}", position="", status="active")
            prof = store.manager(EmployeeProfile).create(employee=emp, first_name=f"Node{i}", last_name="X", department=dept)
            store.manager(LeaveRequest).create(employee_id=prof.id, leave_type=annual, date_from=today - timedelta(days=1),
                                               date_to=today + timedelta(days=1), total_days=3, status="APPROVED")

    live = check("timeoff", "who_is_off", timeoff(store)["who_is_off"]())
    assert live["date_from"] == today.isoformat() and live["date_to"] == today.isoformat()
    assert live["total"] == 3 and "demo" not in live
    assert live["date_from"] != "2026-10-05"                 # not the fixed demo window

    demo = timeoff(mode="mock")["who_is_off"]()              # the connector's demo answer is the old fixed window, marked demo
    assert demo.get("demo") is True and demo["date_from"] == "2026-10-05" and demo["date_to"] == "2026-10-07"
    assert demo["date_from"] != today.isoformat() or today == D(2026, 10, 5)


# ------------------------------------------------------------------------------------------------- candidates (018)
def test_the_candidates_contract_shows_references_never_the_person(store, monkeypatch):
    """decisions/018: the recruiter reads candidates as references (K-12) with code-computed scores — the same guard as
    above (no forbidden key, nothing beyond the contract, no CANARY), and never a candidate's name, contact, age or words."""
    from datetime import date as D, datetime as DT, timezone as TZ
    from hrapp.apps.hr.recruitment.models import Candidate, Job, RecruitmentStage
    from hrapp.apps.hr.recruitment.yollash import agent_view
    from hrapp.apps.hr.recruitment.yollash_models import CandidateCard, InterviewAnswer, InterviewSession
    monkeypatch.setattr(agent_view, "STORE", None)
    at = DT(2026, 11, 17, 9, tzinfo=TZ.utc)
    with store.using():
        stage = store.manager(RecruitmentStage).create(name="Applied", kind="APPLIED", sort_order=1)
        job = store.manager(Job).create(title="Sotuvchi", status="ACTIVE")
        for i, (pool_job, origin) in enumerate(((job, "BOT"), (None, "TELEGRAM"))):
            c = store.manager(Candidate).create(job=pool_job, stage=stage, first_name="Zulfiya", last_name="Maxfiyeva",
                                                phone="+998CANARY", email="CANARY@example.uz", applied_at=D(2026, 11, 17))
            store.manager(CandidateCard).create(candidate=c, origin=origin, telegram_user_id=990000 + i,
                                                telegram_username="CANARY_user", age=33, gender="F", score=75,
                                                summary="CANARY summary", external_url="https://t.me/CANARY/1")
            s = store.manager(InterviewSession).create(candidate=c, job=pool_job, questions=[{"uz": "Q?"}], started_at=at)
            store.manager(InterviewAnswer).create(session=s, position=0, question="Tajribangiz?", answer="CANARY words",
                                                  points=3, rationale="Zulfiya yaxshi javob berdi.")
    tools = load_python_tools("hr-candidates", "tools.py", "real", MARKET, store=store)
    asked = {"pipeline_summary": tools["pipeline_summary"](), "candidate_list": tools["candidate_list"](limit=20),
             "candidate_detail": tools["candidate_detail"](ref=f"K-{c.id}")}
    for name, answer in asked.items():
        check("candidates", name, answer)
        text = json.dumps(answer, ensure_ascii=False, default=str)
        assert [w for w in ("Zulfiya", "Maxfiyeva", "990000", "990001", "CANARY", "t.me") if w in text] == [], text
    assert asked["candidate_detail"]["ref"] == f"K-{c.id}" and "[nomzod]" in asked["candidate_detail"]["answers"][0]["rationale"]
    assert {r["pool"] for r in asked["candidate_list"]["candidates"]} == {"inbound", "reserve"}
    for name, tool in load_python_tools("hr-candidates", "tools.py", "mock", MARKET).items():
        out = tool()
        assert out["demo"] is True and forbidden_keys(out) == [], name
        assert beyond_contract(contracts.tool("candidates", name).returns, {k: v for k, v in out.items() if k != "demo"}) == []
