"""Odoo as HR's main source (02.12): what the sync reads (archived rows, the optional models, a key that may not read
one), what it owns on a person and keeps closed in the API (409 odoo.owned) while HR's own fields stay open, the
«added by hand» mark and the source filter, archived / deleted in Odoo marked but never removed, an empty Odoo field
never erasing HR's, the department tree, job titles, offices, leave types and leaves, Settings' guards, and sync()
itself — its state, its errors (nothing in HR changes), one at a time, a backup once a day only when something
changes, Odoo's field lists asked once a day. A fake Odoo "MCP Server" only: no network. Every person is fictional."""

from __future__ import annotations

import json

import pytest

from hrapp.apps.hr.core.models import Department, EmployeeProfile, EmployeeStatus, JobTitle, Office
from hrapp.apps.hr.employees.models import EmployeeCard, PersonalInfo
from hrapp.apps.hr.time_off.models import BalanceEvent, LeaveRequest, LeaveType
from hrapp.apps.hr.tuzilma import manba, odoo
from hrapp.apps.hr.tuzilma.models import ExternalRef, OdooSync
from tests.hr.test_tuzilma import EDIT, VIEW, Browser, _setup, account, person  # noqa: F401 — _setup: grants fixture

pytestmark = pytest.mark.django_db

MCP_ENV = {"ODOO_URL": "https://odoo.example", "ODOO_API_KEY": "sir-kalit-0212", "ODOO_PROTOCOL": "mcp"}
COMPANY = [1, "NAMUNA-SAVDO"]


def world():
    return {
        "hr.department": [
            {"id": 1, "name": "Boshqaruv", "parent_id": False, "manager_id": [10, "Aziz Karimov"], "company_id": COMPANY, "active": True},
            {"id": 2, "name": "Sotuv", "parent_id": [1, "Boshqaruv"], "manager_id": [11, "Dilnoza Rahimova"], "company_id": COMPANY, "active": True},
        ],
        "hr.employee": [
            {"id": 10, "name": "Aziz Karimov", "job_id": [7, "Direktor"], "job_title": "Direktor", "department_id": [1, "Boshqaruv"],
             "parent_id": False, "work_email": "aziz@example.uz", "work_phone": "+998 71 200 00 10", "mobile_phone": "+998 90 000 00 10",
             "birthday": "1980-05-01", "sex": "male", "legal_name": "Aziz Karimov", "registration_number": "T-010",
             "work_location_id": [5, "Bosh ofis"], "company_id": COMPANY, "active": True},
            {"id": 11, "name": "Dilnoza Rahimova", "job_id": [8, "Sotuv boshligʻi"], "job_title": "Sotuv boshligʻi",
             "department_id": [2, "Sotuv"], "parent_id": [10, "Aziz Karimov"], "work_email": False, "work_phone": False,
             "mobile_phone": False, "birthday": False, "sex": False, "legal_name": "Dilnoza Rahimova",
             "work_location_id": [5, "Bosh ofis"], "company_id": COMPANY, "active": True},
            {"id": 12, "name": "Ketgan Xodim", "job_title": "Kassir", "department_id": [2, "Sotuv"], "company_id": COMPANY, "active": False},
        ],
        "hr.job": [
            {"id": 7, "name": "Direktor", "department_id": [1, "Boshqaruv"], "company_id": COMPANY, "active": True},
            {"id": 8, "name": "Sotuv boshligʻi", "department_id": [2, "Sotuv"], "company_id": COMPANY, "active": True},
        ],
        "hr.work.location": [{"id": 5, "name": "Bosh ofis", "company_id": COMPANY, "active": True}],
        "hr.leave.type": [
            {"id": 3, "name": "Yillik taʼtil", "unpaid": False, "request_unit": "day", "company_id": False, "active": True},
            {"id": 4, "name": "Oʻz hisobidan", "unpaid": True, "request_unit": "day", "company_id": False, "active": True},
        ],
        "hr.leave": [
            {"id": 50, "employee_id": [11, "Dilnoza Rahimova"], "holiday_status_id": [3, "Yillik taʼtil"],
             "request_date_from": "2026-12-10", "request_date_to": "2026-12-12", "number_of_days": 3, "state": "validate",
             "company_id": COMPANY},
        ],
    }


class FakeMcp:
    """The module's tools: fields_get (names), search_read (≤ 100 rows, walked by id; `active` in the domain = archived
    too, as Odoo does). `denied` models answer out of scope; `fail` makes every call a quota refusal."""

    def __init__(self, data, denied=(), fail=None):
        self.data, self.denied, self.fail, self.calls = data, set(denied), fail, []

    def __call__(self, url, headers, body):
        self.calls.append(body)
        if self.fail:
            return {"jsonrpc": "2.0", "id": 1, "error": {"message": self.fail}}
        tool, args = body["params"]["name"], body["params"]["arguments"]
        model = args["model"]
        if model in self.denied:
            return {"jsonrpc": "2.0", "id": 1, "error": {"message": f"Model {model} out of scope"}}
        rows = self.data.get(model, [])
        if tool == "odoo_fields_get":
            names = {"id"} | {k for r in rows for k in r} | ({"active"} if model != "hr.leave" else set())
            return {"result": {"structuredContent": {"fields": {n: {} for n in names}}}}
        assert tool == "odoo_search_read" and set(args) <= {"model", "domain", "fields", "limit", "order"}
        last = args["domain"][0][2]
        with_archived = ["active", "in", [True, False]] in args["domain"]
        page = [r for r in rows if r["id"] > last and (with_archived or r.get("active", True) is not False)]
        return {"result": {"structuredContent": {"records": page[: args["limit"]]}}}


@pytest.fixture
def mcp(monkeypatch):
    for k, v in MCP_ENV.items():
        monkeypatch.setenv(k, v)
    fake = FakeMcp(world())
    monkeypatch.setattr(odoo, "_http", fake)
    monkeypatch.setattr(odoo, "MCP_PAUSE", 0)
    monkeypatch.setattr(odoo, "company_backup", lambda: "hr-test.tar.gz")
    return fake


def run_sync(**kw):
    kw.setdefault("backup", None)
    kw.setdefault("sleep", lambda s: None)
    return odoo.sync(**kw)


def prof(first: str) -> EmployeeProfile:
    return EmployeeProfile.objects.get(first_name=first)


# ------------------------------------------------------------------ reading
def test_snapshot_reads_archived_and_optional_models_and_a_denied_one_is_skipped(mcp):
    mcp.denied = {"hr.leave"}
    cfg = odoo.OdooConfig.from_env(MCP_ENV)
    snap = odoo.OdooReader(cfg, mcp, sleep=lambda s: None).snapshot()
    assert [e["id"] for e in snap["employees"]] == [10, 11, 12] and snap["with_archived"] is True
    assert len(snap["jobs"]) == 2 and len(snap["locations"]) == 1 and len(snap["leave_types"]) == 2
    assert "leaves" not in snap and snap["skipped"] == ["hr.leave"]
    tools = {b["params"]["name"] for b in mcp.calls}
    assert tools == {"odoo_fields_get", "odoo_search_read"}            # only reads, ever


def test_a_key_that_may_not_read_employees_fails_the_read():
    cfg = odoo.OdooConfig.from_env(MCP_ENV)
    with pytest.raises(odoo.OdooError) as e:
        odoo.OdooReader(cfg, FakeMcp(world(), denied={"hr.employee"}), sleep=lambda s: None).snapshot()
    assert e.value.code == "odoo.denied"


def test_quota_refusal_has_its_own_code():
    cfg = odoo.OdooConfig.from_env(MCP_ENV)
    with pytest.raises(odoo.OdooError) as e:
        odoo.OdooReader(cfg, FakeMcp(world(), fail="Daily quota exceeded for this key"), sleep=lambda s: None).snapshot()
    assert e.value.code == "odoo.quota"


# ------------------------------------------------------------------ what it writes
def test_sync_takes_the_person_fields_odoo_has_and_marks_what_it_owns(mcp):
    result = run_sync()
    assert result["ok"] and result["created"] > 0 and result["employees"] == 2
    aziz, dilnoza = prof("Aziz"), prof("Dilnoza")
    assert aziz.work_email == "aziz@example.uz" and aziz.work_phone == "+998 71 200 00 10"
    info = PersonalInfo.objects.get(profile=aziz)
    assert info.phone == "+998 90 000 00 10" and str(info.birth_date) == "1980-05-01" and info.gender == "Male"
    assert EmployeeCard.objects.get(profile=aziz).employee_no == "T-010"
    assert dilnoza.manager_id == aziz.id and dilnoza.office.name == "Bosh ofis" and dilnoza.job_title.name == "Sotuv boshligʻi"
    assert not EmployeeProfile.objects.filter(first_name="Ketgan").exists()          # archived in Odoo: never made
    owned_aziz = set(manba.owned("employee", aziz.id))
    assert {"firstName", "email", "workPhone", "phone", "birthDate", "gender", "employeeNo", "office", "jobTitle"} <= owned_aziz
    assert "managerId" not in owned_aziz                                              # no manager in Odoo: HR's to set
    owned_dilnoza = set(manba.owned("employee", dilnoza.id))
    assert "managerId" in owned_dilnoza and not {"email", "phone", "birthDate", "gender"} & owned_dilnoza
    assert "joinDate" not in owned_aziz and "status" not in owned_aziz                # the hire date and status stay HR's


def test_an_empty_field_in_odoo_never_erases_hrs_value(mcp):
    run_sync()
    dilnoza = prof("Dilnoza")
    PersonalInfo.objects.filter(profile=dilnoza).update(phone="+998 93 111 11 11")
    EmployeeProfile.objects.filter(id=dilnoza.id).update(work_email="dilnoza@hr.uz")
    run_sync()
    dilnoza.refresh_from_db()
    assert dilnoza.work_email == "dilnoza@hr.uz" and PersonalInfo.objects.get(profile=dilnoza).phone == "+998 93 111 11 11"
    mcp.data["hr.employee"][1]["work_email"] = "dilnoza@example.uz"                   # Odoo got one: Odoo's now
    run_sync()
    dilnoza.refresh_from_db()
    assert dilnoza.work_email == "dilnoza@example.uz" and "email" in manba.owned("employee", dilnoza.id)


def test_second_sync_changes_nothing_and_asks_the_field_lists_only_once_a_day(mcp):
    run_sync()
    first_calls = len(mcp.calls)
    before = (EmployeeProfile.objects.count(), Department.objects.count(), Office.objects.count(), JobTitle.objects.count(),
              LeaveType.objects.count(), LeaveRequest.objects.count(), BalanceEvent.objects.count())
    again = run_sync()
    assert again["created"] == 0 and again["updated"] == 0
    assert (EmployeeProfile.objects.count(), Department.objects.count(), Office.objects.count(), JobTitle.objects.count(),
            LeaveType.objects.count(), LeaveRequest.objects.count(), BalanceEvent.objects.count()) == before
    second_calls = len(mcp.calls) - first_calls
    assert not any(b["params"]["name"] == "odoo_fields_get" for b in mcp.calls[first_calls:])
    assert second_calls == 6 and first_calls == 12                     # 6 models: one page each; fields only the first time


def test_tree_titles_offices_leave_types_and_an_approved_leave(mcp):
    run_sync()
    sotuv, boshqaruv = Department.objects.get(name="Sotuv"), Department.objects.get(name="Boshqaruv")
    assert sotuv.parent_id == boshqaruv.id and sotuv.head_id == prof("Dilnoza").id and boshqaruv.head_id == prof("Aziz").id
    assert manba.mark("department", sotuv.id)["source"] == "odoo"
    assert JobTitle.objects.get(name="Direktor").department_id == boshqaruv.id
    assert manba.mark("job_title", JobTitle.objects.get(name="Direktor").id)["source"] == "odoo"
    assert manba.mark("office", Office.objects.get(name="Bosh ofis").id)["source"] == "odoo"
    yillik, oz = LeaveType.objects.get(name="Yillik taʼtil"), LeaveType.objects.get(name="Oʻz hisobidan")
    assert yillik.paid is True and oz.paid is False
    leave = LeaveRequest.objects.get(employee=prof("Dilnoza"))
    assert leave.status == "APPROVED" and leave.total_days == 3 and leave.leave_type_id == yillik.id
    assert BalanceEvent.objects.filter(request=leave, event="TAKE_TIME_OFF", change_days=-3).count() == 1
    mcp.data["hr.leave"][0]["state"] = "cancel"                          # cancelled in Odoo: the days come back, once
    run_sync()
    run_sync()
    leave.refresh_from_db()
    assert leave.status == "CANCELLED" and BalanceEvent.objects.filter(request=leave, event="ADJUSTMENT", change_days=3).count() == 1


def test_a_hand_typed_person_is_linked_by_name_and_loses_the_manual_mark(mcp):
    hand = person("Aziz", "Karimov")
    other = person("Qoʻlda", "Kiritilgan")
    assert manba.mark("employee", hand.id)["source"] == "manual"
    run_sync()
    assert manba.mark("employee", hand.id)["source"] == "odoo" and EmployeeProfile.objects.filter(first_name="Aziz").count() == 1
    assert manba.mark("employee", other.id) == {"source": "manual", "locked": [], "odooArchived": False}


def test_archived_or_deleted_in_odoo_is_marked_never_removed_and_may_come_back(mcp):
    run_sync()
    dilnoza = prof("Dilnoza")
    mcp.data["hr.employee"][1]["active"] = False
    run_sync()
    dilnoza.refresh_from_db()
    m = manba.mark("employee", dilnoza.id)
    assert m["odooArchived"] is True and m["locked"] == [] and dilnoza.status == EmployeeStatus.ACTIVE
    mcp.data["hr.employee"][1]["active"] = True                          # back in Odoo: the mark goes
    run_sync()
    assert manba.mark("employee", dilnoza.id)["odooArchived"] is False
    mcp.data["hr.employee"] = [e for e in mcp.data["hr.employee"] if e["id"] != 11]   # deleted in Odoo
    mcp.data["hr.leave"] = []
    run_sync()
    assert EmployeeProfile.objects.filter(id=dilnoza.id).exists()
    ref = ExternalRef.objects.get(model="hr.employee", external_id="11")
    assert ref.data["archived"] is True and ref.data["gone"] is True


def test_an_empty_answer_from_odoo_is_not_believed(mcp):
    run_sync()
    mcp.data["hr.employee"] = []
    with pytest.raises(odoo.OdooError) as e:
        run_sync()
    assert e.value.code == "odoo.answer"
    assert not any((r.data or {}).get("archived") for r in ExternalRef.objects.filter(model="hr.employee"))


# ------------------------------------------------------------------ the API: closed fields, marks, filter
def test_api_refuses_odoo_fields_and_keeps_hrs_own_open(mcp):
    run_sync()
    account("hr", EDIT + ["hr.personal_info.view", "hr.personal_info.edit", "hr.offboarding.edit"])
    br = Browser("hr")
    aziz, dilnoza = prof("Aziz"), prof("Dilnoza")
    r = br.post(f"employees/{aziz.id}/update", {"email": "boshqa@example.uz"})
    assert r.status_code == 409 and r.json()["code"] == "odoo.owned" and r.json()["fields"] == {"email": "odoo"}
    assert br.post(f"employees/{aziz.id}/update", {"birthDate": "1990-01-01"}).json()["code"] == "odoo.owned"
    assert br.post(f"employees/{aziz.id}/update", {"department": "Boshqa"}).status_code == 409
    same = br.post(f"employees/{aziz.id}/update", {"email": "aziz@example.uz", "firstName": "Aziz"})   # unchanged: fine
    assert same.status_code == 200
    ok = br.post(f"employees/{dilnoza.id}/update", {"email": "dilnoza@hr.uz", "phone": "+998 93 000", "joinDate": "2024-01-02"})
    assert ok.status_code == 200, ok.content                             # Odoo has none of these for her: HR's
    body = ok.json()
    assert body["source"] == "odoo" and "managerId" in body["locked"] and "email" not in body["locked"]
    assert br.post(f"employees/{aziz.id}/delete").json()["code"] == "odoo.owned"
    hand = person("Qoʻlda", "Kiritilgan")
    assert br.post(f"employees/{hand.id}/update", {"email": "q@hr.uz", "department": "Ombor"}).status_code == 200
    rows = br.get("employees").json()["items"]
    marks = {row["name"]: (row["source"], row["odooArchived"]) for row in rows}
    assert marks["Qoʻlda Kiritilgan"] == ("manual", False) and marks["Aziz Karimov"] == ("odoo", False)
    assert [row["name"] for row in br.get("employees", source="manual").json()["items"]] == ["Qoʻlda Kiritilgan"]
    assert {row["name"] for row in br.get("employees", source="odoo").json()["items"]} == {"Aziz Karimov", "Dilnoza Rahimova"}
    assert br.get("employees", source="boshqa").status_code == 400


def test_odoo_archived_filter_and_a_person_may_delete_one_archived_there(mcp):
    run_sync()
    mcp.data["hr.employee"][1]["active"] = False
    mcp.data["hr.leave"] = []
    run_sync()
    account("hr", EDIT)
    br = Browser("hr")
    rows = br.get("employees", source="odooArchived").json()["items"]
    assert [r["name"] for r in rows] == ["Dilnoza Rahimova"] and rows[0]["odooArchived"] is True
    assert br.post(f"employees/{prof('Dilnoza').id}/update", {"department": "Ombor"}).status_code == 200   # nothing locked


def test_settings_keep_odoo_names_closed_and_hrs_own_fields_open(mcp):
    run_sync()
    account("admin", ["hr.pages", "hr.settings.view", "hr.settings.edit", "hr.time_off_admin.view", "hr.time_off_admin.edit"])
    br = Browser("admin")
    sotuv = Department.objects.get(name="Sotuv")
    items = {d["name"]: d for d in br.get("departments").json()["items"]}
    assert items["Sotuv"]["source"] == "odoo" and set(items["Sotuv"]["locked"]) == {"name", "parentId", "headId"}
    assert br.post("departments/change", {"id": sotuv.id, "name": "Savdo"}).json()["code"] == "odoo.owned"
    assert br.post("departments/change", {"id": sotuv.id, "name": "Sotuv", "description": "Doʻkonlar"}).status_code == 200
    assert br.post("departments/remove", {"id": sotuv.id}).json()["code"] == "odoo.owned"
    hand = br.post("departments/create", {"name": "Qoʻlda boʻlim"}).json()
    assert hand["source"] == "manual" and br.post("departments/change", {"id": hand["id"], "name": "Yangi nom"}).status_code == 200
    ofis = Office.objects.get(name="Bosh ofis")
    assert br.post("offices/change", {"id": ofis.id, "name": "Markaz"}).json()["code"] == "odoo.owned"
    assert br.post("offices/change", {"id": ofis.id, "name": "Bosh ofis", "address": "Toshkent, Amir Temur 1"}).status_code == 200
    title = JobTitle.objects.get(name="Direktor")
    assert br.post("job-titles/remove", {"id": title.id}).json()["code"] == "odoo.owned"
    assert {t["title"]: t["source"] for t in br.get("job-titles").json()["items"]}["Direktor"] == "odoo"
    lt = LeaveType.objects.get(name="Yillik taʼtil")
    assert br.post(f"time-off/types/{lt.id}/update", {"name": "Boshqa"}).json()["code"] == "odoo.owned"
    assert br.post(f"time-off/types/{lt.id}/update", {"name": "Yillik taʼtil", "color": "#336699"}).status_code == 200
    assert br.post(f"time-off/types/{lt.id}/delete").json()["code"] == "odoo.owned"


def test_a_leave_from_odoo_is_decided_in_odoo(mcp):
    mcp.data["hr.leave"][0]["state"] = "confirm"
    run_sync()
    leave = LeaveRequest.objects.get()
    assert leave.status == "PENDING"
    account("hr", ["hr.pages", "hr.time_off.view", "hr.time_off.edit"])
    br = Browser("hr")
    items = br.get("time-off/requests", scope="all").json()["items"]
    assert items and items[0]["source"] == "odoo"
    r = br.post(f"time-off/requests/{leave.id}/approve", {})
    assert r.status_code == 409 and r.json()["code"] == "odoo.owned"
    assert br.post(f"time-off/requests/{leave.id}/delete").json()["code"] == "odoo.owned"


# ------------------------------------------------------------------ sync(): state, errors, one at a time, backups
def test_sync_keeps_its_outcome_and_an_error_changes_nothing(mcp):
    run_sync(trigger="timer")
    st = odoo.status()
    assert st["configured"] and st["lastOk"] is True and st["lastTrigger"] == "timer" and st["result"]["employees"] == 2
    count = EmployeeProfile.objects.count()
    mcp.fail = "Daily quota exceeded"
    with pytest.raises(odoo.OdooError):
        run_sync(trigger="button")
    st = odoo.status()
    assert st["lastOk"] is False and st["errorCode"] == "odoo.quota" and "quota" in st["error"]
    assert st["lastOkAt"] is not None and st["result"]["employees"] == 2          # the last good one is still shown
    assert EmployeeProfile.objects.count() == count and [h["ok"] for h in st["history"]] == [False, True]
    assert st["running"] is False


def test_one_sync_at_a_time(mcp):
    from django.utils import timezone
    OdooSync.objects.create(key="odoo", running_since=timezone.now())
    with pytest.raises(odoo.OdooError) as e:
        run_sync()
    assert e.value.code == "odoo.busy"
    OdooSync.objects.filter(key="odoo").update(running_since=timezone.now() - timezone.timedelta(hours=1))   # crashed one
    assert run_sync()["ok"]


def test_backup_once_a_day_and_only_when_something_changes(mcp):
    made = []
    backup = lambda: made.append(1) or f"hr-{len(made)}.tar.gz"  # noqa: E731
    first = run_sync(backup=backup)
    assert made == [1] and first["backup"] == "hr-1.tar.gz"
    run_sync(backup=backup)                                              # nothing changed
    mcp.data["hr.employee"][0]["work_email"] = "aziz2@example.uz"
    again = run_sync(backup=backup)                                      # a change, but the day has its backup
    assert made == [1] and again["updated"] == 1 and again["backup"] == ""


def test_a_failed_backup_writes_nothing(mcp):
    def broken():
        raise RuntimeError("disk full")
    with pytest.raises(odoo.OdooError) as e:
        run_sync(backup=broken)
    assert e.value.code == "odoo.backup" and EmployeeProfile.objects.count() == 0
    assert odoo.status()["errorCode"] == "odoo.backup"


def test_not_connected_is_said_and_not_recorded(monkeypatch):
    for k in ("ODOO_URL", "ODOO_DB", "ODOO_API_KEY", "ODOO_PROTOCOL"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(odoo.OdooError) as e:
        odoo.sync()
    assert e.value.code == "odoo.not_configured" and not OdooSync.objects.exists()
    from django.core.management import call_command
    call_command("hr_odoo_sync")                                         # the hourly timer: exit 0, nothing failed


def test_sync_endpoint_rights_and_answer(mcp):
    account("viewer", VIEW)
    assert Browser("viewer").get("tuzilma/sync").status_code == 403
    assert Browser("viewer").post("tuzilma/sync").status_code == 403
    account("settings", ["hr.pages", "hr.settings.view"])
    seen = Browser("settings").get("tuzilma/sync").json()
    assert seen["configured"] is True and seen["canSync"] is False and seen["lastAt"] is None
    assert Browser("settings").post("tuzilma/sync").status_code == 403
    account("hr", EDIT)
    done = Browser("hr").post("tuzilma/sync")
    assert done.status_code == 200, done.content
    assert done.json()["lastOk"] is True and done.json()["lastTrigger"] == "button"
    assert done.json()["result"]["created"] > 0 and EmployeeProfile.objects.count() == 2
    mcp.fail = "Model hr.employee out of scope"
    bad = Browser("hr").post("tuzilma/sync")
    assert bad.status_code == 502 and bad.json()["code"] == "odoo.denied" and bad.json()["lastOk"] is False
    assert "sir-kalit-0212" not in json.dumps(bad.json())                    # the key never goes back to the page


def test_a_job_history_line_may_repeat_the_odoo_job_but_not_change_it(mcp):
    run_sync()
    account("hr", EDIT)
    br = Browser("hr")
    aziz = prof("Aziz")
    same = br.post(f"employees/{aziz.id}/job-timeline", {"effectiveDate": "2026-01-01", "jobTitle": "Direktor", "employmentType": "FULLTIME"})
    assert same.status_code == 200, same.content
    moved = br.post(f"employees/{aziz.id}/job-timeline", {"effectiveDate": "2026-02-01", "jobTitle": "Kassir", "employmentType": "FULLTIME"})
    assert moved.status_code == 409 and moved.json()["code"] == "odoo.owned"
