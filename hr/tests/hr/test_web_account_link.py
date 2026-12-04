"""The web account ↔ employee link (03.12, hrapp/apps/hr/employees/account_link.py): HR binds an account to its employee
on the person's page (hr.settings.edit only, one account = one person), and the terminal binds the owner only from what
the person said (an id, emp-…, e-mail, or exactly one employee of that full name) — never a guess."""

from __future__ import annotations

import pytest

from hrapp.apps.hr.core.models import EmployeeProfile
from hrapp.apps.hr.employees.account_link import by_name, cli_link
from hrapp.apps.hr.access import HrError

from test_auth_rbac import account, employee, fresh_login_throttle, hr_roles, post, sign_in, three_segment_keys  # noqa: F401


@pytest.mark.django_db
def test_hr_admin_binds_and_unbinds_an_account_and_one_account_is_one_person(hr_roles):
    admin = account("hr.admin", "hr_admin")
    lola = employee("emp-lola", "Lola", "Karimova")
    odil = employee("emp-odil", "Odil", "Rasulov")
    client, csrf = sign_in("hr.admin")

    got = client.get(f"/api/hr/employees/{lola.id}/web-account").json()
    assert got["linked"] is None and admin.id in [a["id"] for a in got["options"]]

    r = post(client, f"/api/hr/employees/{lola.id}/web-account", {"userId": admin.id}, csrf)
    assert r.status_code == 200 and r.json()["linked"]["id"] == admin.id
    assert EmployeeProfile.objects.get(id=lola.id).web_user_id == admin.id
    assert admin.id not in [a["id"] for a in r.json()["options"]]          # bound: no longer offered

    r = post(client, f"/api/hr/employees/{odil.id}/web-account", {"userId": admin.id}, csrf)
    assert r.status_code == 409                                             # one account, one person
    assert EmployeeProfile.objects.get(id=odil.id).web_user_id is None

    r = post(client, f"/api/hr/employees/{lola.id}/web-account", {"userId": None}, csrf)
    assert r.status_code == 200 and r.json()["linked"] is None
    assert EmployeeProfile.objects.get(id=lola.id).web_user_id is None


@pytest.mark.django_db
def test_only_settings_edit_may_bind(hr_roles):
    account("hr.rahbar", "hr_manager")
    target = account("boshqa", "viewer")
    lola = employee("emp-lola", "Lola", "Karimova")
    client, csrf = sign_in("hr.rahbar")
    assert client.get(f"/api/hr/employees/{lola.id}/web-account").status_code == 403
    assert post(client, f"/api/hr/employees/{lola.id}/web-account", {"userId": target.id}, csrf).status_code == 403
    assert EmployeeProfile.objects.get(id=lola.id).web_user_id is None


@pytest.mark.django_db
def test_terminal_binds_only_what_was_named(hr_roles):
    from django.db import DEFAULT_DB_ALIAS as alias
    owner = account("egasi", "owner")
    lola = employee("emp-lola", "Lola", "Karimova")
    employee("emp-lola2", "Lola", "Karimova")                  # two of that name: the name alone binds nobody
    employee("emp-odil", "Odil", "Rasulov")
    assert len(by_name(alias, "lola  karimova")) == 2
    assert [p.legacy_id for p in by_name(alias, "Odil Rasulov")] == ["emp-odil"]
    assert by_name(alias, "Odil") == []                          # a part of a name is never enough

    with pytest.raises(HrError):
        cli_link(alias, "egasi", "Lola Karimova")
    assert "Lola Karimova" in cli_link(alias, "egasi", "emp-lola")
    assert EmployeeProfile.objects.get(id=lola.id).web_user_id == owner.id
    with pytest.raises(HrError):
        cli_link(alias, "egasi", "Odil Rasulov")                # bound already: unbind first
    cli_link(alias, "egasi", "")
    assert EmployeeProfile.objects.get(id=lola.id).web_user_id is None
