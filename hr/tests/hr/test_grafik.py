"""/api/hr/grafik/<block> (hrapp/apps/hr/grafik.py): the numbers behind the web cabinet's charts. Each block opens
only with its section's permission, keeps the caller's scope, answers 404 for an unknown block and 400 for an unknown
period; the staff block counts joined / left / on staff by month, and the payroll block is the payroll sheet's own
«Qoʻlga» total — the same number the sheet page shows.
"""

from __future__ import annotations

import sys
from datetime import datetime, time, timedelta
from datetime import timezone as dt_timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))                  # tests/hr for test_core's helpers
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))           # tests/ for the shared fixtures
from test_auth import GOOD, Browser, site  # noqa: E402,F401 (a fixture)
from test_core import _employee, _owner_sees_all, _signed_in  # noqa: E402

from hrapp.apps.accounts.services import Auth  # noqa: E402
from hrapp.apps.hr import core_views  # noqa: E402
from hrapp.apps.hr.core import seed as core_seed  # noqa: E402
from hrapp.apps.hr.core.models import Department, EmployeeProfile, EmployeeStatus, RoleScope, Scope  # noqa: E402


def _setup(engine):
    from hrapp.apps.accounts.models import Role, RolePermission, WebUser
    auth = Auth(engine.store)
    auth.accounts.create("egasi", GOOD, roles=["owner"])
    with engine.store.using():
        role, _ = Role.objects.get_or_create(key="hr_self", defaults={"name": "HR self"})
        RolePermission.objects.get_or_create(role=role, permission="hr.pages")
        RoleScope.objects.get_or_create(role=role, defaults={"scope": Scope.SELF})
    auth.accounts.create("xodim", GOOD, roles=["hr_self"])
    _owner_sees_all(engine.store)
    with engine.store.using():
        core_seed.seed()
        today = core_views._today()
        design = Department.objects.get(legacy_id="dep-design")
        _employee("emp-g1", "Aziza", "Karimova", department=design, hired_at=today - timedelta(days=800))
        _employee("emp-g2", "Bobur", "Aliyev", department=design, hired_at=today.replace(day=1),
                  web_user=WebUser.objects.get(username="xodim"))
        gone = _employee("emp-g3", "Eldor", "Rahimov", status=EmployeeStatus.INACTIVE, hired_at=today - timedelta(days=900))
        left = datetime.combine(today.replace(day=1), time(12), tzinfo=dt_timezone.utc)
        EmployeeProfile.objects.filter(pk=gone.pk).update(updated_at=left)
    return today


def test_blocks_need_their_permission_and_reject_unknown_input(site):
    server, engine, _ = site
    _setup(engine)
    assert Browser(server).call("GET", "/api/hr/grafik/xodimlar")[0] == 401
    owner, member = _signed_in(server, "egasi"), _signed_in(server, "xodim")

    for block in ("xodimlar", "davomat", "yollash", "darslar", "ishhaqi"):
        assert owner.call("GET", f"/api/hr/grafik/{block}")[0] == 200, block
    assert member.call("GET", "/api/hr/grafik/xodimlar")[0] == 200                       # hr.pages opens the staff chart
    for block in ("davomat", "yollash", "darslar", "ishhaqi"):
        assert member.call("GET", f"/api/hr/grafik/{block}")[0] == 403, block           # nothing else without its right
    assert owner.call("GET", "/api/hr/grafik/nimadir")[0] == 404
    assert owner.call("GET", "/api/hr/grafik/xodimlar?months=7")[0] == 400
    assert owner.call("GET", "/api/hr/grafik/davomat?months=abc")[0] == 400
    assert owner.call("POST", "/api/hr/grafik/xodimlar", {})[0] in (403, 404, 405)        # read only


def test_staff_counts_by_month_and_keep_the_callers_scope(site):
    server, engine, _ = site
    today = _setup(engine)
    owner, member = _signed_in(server, "egasi"), _signed_in(server, "xodim")

    body = owner.call("GET", "/api/hr/grafik/xodimlar?months=6")[1]
    assert len(body["months"]) == 6 and body["months"][-1]["monthStart"] == today.replace(day=1).isoformat()
    last, before = body["months"][-1], body["months"][-2]
    assert (last["joined"], last["left"]) == (1, 1)                                     # Bobur came, Eldor went
    assert before["headcount"] == 2 and last["headcount"] == 2                            # Aziza+Eldor → Aziza+Bobur
    assert body["total"] == 2 and sum(r["count"] for r in body["byDepartment"]) == 2
    assert all("name" not in s for s in body["byStatus"])                                 # counts only, no people
    assert "Aziza" not in str(body) and "Bobur" not in str(body)

    mine = member.call("GET", "/api/hr/grafik/xodimlar")[1]                               # SELF: only their own row
    assert mine["total"] == 1 and len(mine["months"]) == 12


def test_payroll_block_is_the_sheets_own_total(site):
    server, engine, _ = site
    today = _setup(engine)
    owner = _signed_in(server, "egasi")
    chart = owner.call("GET", "/api/hr/grafik/ishhaqi")[1]
    status, sheet, _ = owner.call("GET", f"/api/hr/payroll/sheet?month={today.strftime('%Y-%m')}")
    assert status == 200
    assert chart["months"][-1]["total"] == int(sheet["totals"].get("qolga") or 0)
    assert chart["months"][-1]["count"] == sheet["countAll"]
    assert sum(f["total"] for f in chart["byFilial"]) == chart["months"][-1]["total"]
