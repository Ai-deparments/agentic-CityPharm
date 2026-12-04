"""A list on a page as an Excel file (agentco/apps/pages/views/lists.py, POST /api/lists/xlsx): the rows the person's
page shows, written as they are (numbers as numbers, never a formula), for those who may see a page with such a list
(the seller's leads: seller.view), with the session's CSRF value."""

from __future__ import annotations

from test_auth import site  # noqa: F401 (a fixture)
from test_business_page import signed_in


def test_a_list_comes_as_excel_only_for_those_who_see_these_pages(site):  # noqa: F811
    from agentco.files import read_tables
    server, engine, _ = site
    admin = signed_in(server, engine, "admin1", "admin")                    # the admin role holds seller.view
    body = {"name": "лиды", "header": ["Mahsulot", "Dona"], "rows": [["Gel", 170], ["=SUM(A1)", 2.5]]}
    status, raw, _ = admin.call("POST", "/api/lists/xlsx", body)
    assert status == 200
    [table] = read_tables(raw, "x.xlsx")
    assert table.rows == [["Mahsulot", "Dona"], ["Gel", 170], ["'=SUM(A1)", 2.5]]         # numbers stay, never a formula
    assert admin.call("POST", "/api/lists/xlsx", {"name": "x", "header": [], "rows": []})[0] == 400
    assert admin.call("POST", "/api/lists/xlsx", {"name": "x", "header": ["a"], "rows": "no"})[0] == 400
    assert admin.call("POST", "/api/lists/xlsx", body, csrf=False)[0] == 403                 # a change needs the CSRF value
    viewer = signed_in(server, engine, "kuzatuvchi", "viewer")                               # no page with such a list
    assert viewer.call("POST", "/api/lists/xlsx", body)[0] == 403
    engine.store.execute("DELETE FROM web_role_permissions WHERE permission IN ('seller.view', 'seller.*', 'marketing.*')")
    assert admin.call("POST", "/api/lists/xlsx", body)[0] == 403


def test_a_list_cell_never_starts_a_formula():
    from agentco.apps.pages.views.lists import _plain_cell
    assert _plain_cell(12.5) == 12.5 and _plain_cell(None) is None and _plain_cell(True) is None
    assert _plain_cell("Gel") == "Gel" and _plain_cell("=SUM(A1)") == "'=SUM(A1)" and _plain_cell("@x") == "'@x"
