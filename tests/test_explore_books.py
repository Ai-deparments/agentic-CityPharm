"""Explore in the books (agentco/explore.py): Odoo through its read methods only (search_read, read_group,
fields_get, search_count) on business models only, never a secret or an employee's private field; 1C through its
standard OData with GET only, the catalogs, documents, charts of accounts, registers and constants its $metadata
lists. Against the fake Odoo and the fake 1C of the connectors' own tests."""

from __future__ import annotations

from urllib.parse import parse_qsl, quote, unquote, urlsplit

import httpx
import pytest

from agentco.runtime.connectors import load_python_tools
from test_contracts import MARKET, FakeOdoo, _odoo_books
from test_onec_connector import REG, UZ, Fake1C, _key, _metadata, _uz_books, one_c  # noqa: F401  (one_c: a fixture)

READS = {"fields_get", "search_read", "read_group", "search_count", "formatted_read_group"}


# ------------------------------------------------------------------ Odoo

class BooksOdoo(FakeOdoo):
    """The fake Odoo, with every ORM method it is asked for kept, search_count and Odoo 19's formatted_read_group."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.methods = []

    def orm(self, model, method, kw):
        self.methods.append((model, method))
        if model in self.records and model not in self.forbidden:
            rows = [r for r in self.records[model] if self._match(r, kw.get("domain") or [])]
            if method == "search_count":
                return "ok", len(rows)
            if method == "formatted_read_group":
                by, groups = kw["groupby"][0], {}
                for r in rows:
                    g = groups.setdefault(self._value(r, by), {by: r[by], "__count": 0})
                    g["__count"] += 1
                    for a in kw["aggregates"]:
                        if a != "__count":
                            g[a] = g.get(a, 0) + (r.get(a.split(":")[0]) or 0)
                return "ok", list(groups.values())
        return super().orm(model, method, kw)


def _books():
    books = _odoo_books()
    books["hr.employee"] = [
        {"id": 5, "name": "Kamila", "job_title": "Kassir", "department_id": [2, "Savdo"], "work_email": "kamila@shop.uz",
         "private_email": "kamila@mail.uz", "private_phone": "+998901112233", "ssnid": "AB1234567", "pin": "4321",
         "birthday": "1995-03-04", "bank_account_id": [9, "8600 1234 5678 9012"]}]
    books["res.partner"] = [
        {"id": 40, "name": "Payme", "type": "contact", "vat": "305000000", "signup_token": "tok-abc"},
        {"id": 41, "name": "Kamila (uy)", "type": "private", "vat": False, "signup_token": False}]
    books["account.move"] = [
        {"id": 100, "name": "INV/2026/0001", "move_type": "out_invoice", "state": "posted", "invoice_date": "2026-10-05",
         "partner_id": [40, "Payme"], "amount_total": 1500000, "partner_bank_id": [5, "2020 8000 1234 5678 1234"],
         "access_token": "portal-secret-1"},
        {"id": 101, "name": "INV/2026/0002", "move_type": "out_invoice", "state": "posted", "invoice_date": "2026-10-06",
         "partner_id": [40, "Payme"], "amount_total": 500000, "partner_bank_id": False, "access_token": "portal-secret-2"},
        {"id": 102, "name": "BILL/2026/0001", "move_type": "in_invoice", "state": "posted", "invoice_date": "2026-10-06",
         "partner_id": [41, "Demo Ijara MChJ"], "amount_total": 6000000, "partner_bank_id": False, "access_token": False}]
    return books


@pytest.fixture
def odoo(monkeypatch):
    def connect(version=17, read_group=True):
        fake = BooksOdoo(version, _books(), read_group=read_group)
        monkeypatch.setattr(httpx, "request", fake.request)
        for k in ("ODOO_DB", "ODOO_LOGIN"):
            monkeypatch.delenv(k, raising=False)
        monkeypatch.setenv("ODOO_URL", fake.base)
        monkeypatch.setenv("ODOO_API_KEY", "odoo-key")
        if version < 19:
            monkeypatch.setenv("ODOO_LOGIN", "ai@shop.uz")                 # JSON-RPC signs in with a login as well
        return fake, load_python_tools("odoo", "tools.py", "real", MARKET)["explore"]
    return connect


def test_odoo_explore_reads_business_models_with_read_methods_only(odoo):
    fake, explore = odoo(17)
    listed = explore()
    assert [e["id"] for e in listed["endpoints"]] == ["fields", "search_read", "read_group", "search_count"]
    models = listed["endpoints"][1]["choices"]["model"]
    assert {"account.move", "account.move.line", "hr.expense", "res.partner", "sale.order", "stock.quant"} <= set(models)
    assert not any(m.startswith(("ir.", "res.users", "res.groups", "res.config", "mail.", "payment.", "auth")) or m == "res.partner.bank"
                   for m in models)
    assert fake.calls == []                                                # the list asks Odoo nothing

    lines = explore("search_read", {"model": "account.move.line", "domain": [["account_id", "=", 12], ["parent_state", "=", "posted"]],
                                    "fields": ["date", "debit", "name"], "order": "date desc", "limit": 500})
    assert lines["data"]["records"] == [{"id": 5, "date": "2026-10-06", "debit": 6000000, "name": "Do'kon ijarasi, oktyabr"}]
    assert lines["data"]["limit"] == 100                                   # at most 100 rows a call
    db, uid, _, model, method, positional, kw = fake.calls[-1]["json"]["params"]["args"]   # JSON-RPC's execute_kw
    assert (model, method, positional, kw["limit"], kw["order"]) == ("account.move.line", "search_read", [], 100, "date desc")

    grouped = explore("read_group", {"model": "account.move.line", "domain": [["parent_state", "=", "posted"]],
                                     "fields": ["debit:sum"], "groupby": ["account_id"]})
    assert {g["account_id"][0]: g["debit"] for g in grouped["data"]["groups"]}[20] == 1800000     # Kassa: 300000 + 1500000
    assert fake.calls[-1]["json"]["params"]["args"][6]["lazy"] is False
    assert explore("search_count", {"model": "account.move.line", "domain": [["parent_state", "=", "draft"]]})["data"]["count"] == 2

    described = explore("fields", {"model": "hr.employee"})["data"]["fields"]
    assert any(f.startswith("job_title: ") for f in described)
    assert not any(f.startswith(("private_", "ssnid", "pin:", "birthday", "bank_account_id")) for f in described)
    assert {m for _, m in fake.methods} <= READS                           # only Odoo's read methods were called


def test_odoo_explore_never_reads_secrets_or_employees_private_fields(odoo):
    fake, explore = odoo(19)                                               # Odoo 19: JSON-2
    staff = explore("search_read", {"model": "hr.employee"})["data"]["records"]
    assert staff == [{"id": 5, "name": "Kamila", "job_title": "Kassir", "department_id": [2, "Savdo"], "work_email": "k***@shop.uz"}]   # masked
    asked = fake.calls[-1]["json"]["fields"]
    assert fake.calls[-1]["path"] == "/json/2/hr.employee/search_read"
    assert not {"private_email", "private_phone", "ssnid", "pin", "birthday", "bank_account_id"} & set(asked)   # not even asked for
    invoices = explore("search_read", {"model": "account.move", "domain": [["move_type", "=", "out_invoice"]], "order": "invoice_date asc"})
    first, second = invoices["data"]["records"]
    assert first["partner_bank_id"] == [5, "2020 8000 **** 1234"] and second["partner_bank_id"] is False   # the number masked
    assert "access_token" not in first and "portal-secret" not in str(invoices)                          # the portal link's token
    partners = explore("search_read", {"model": "res.partner"})["data"]["records"]
    assert [p["name"] for p in partners] == ["Payme"] and "signup_token" not in partners[0]                # no private address
    assert fake.calls[-1]["json"]["domain"] == [["type", "!=", "private"]]

    sent = len(fake.calls)
    for params, said in (({"model": "hr.employee", "fields": ["name", "private_email"]}, "private_email is private"),
                         ({"model": "hr.employee", "domain": [["ssnid", "=", "AB1234567"]]}, "ssnid is private"),
                         ({"model": "account.move", "domain": [["partner_id.signup_token", "!=", False]]}, "is private or secret"),
                         ({"model": "hr.expense", "domain": [["employee_id.private_email", "ilike", "@"]]}, "is private or secret"),
                         ({"model": "account.move", "domain": [["partner_bank_id", "ilike", "2020"]]}, "not searched here"),
                         ({"model": "account.move", "order": "access_token desc"}, "not sorted on here")):
        assert said in explore("search_read", params)["error"], params
    assert "not grouped on" in explore("read_group", {"model": "hr.employee", "groupby": ["gender"]})["error"]
    assert "not added up" in explore("read_group", {"model": "account.journal", "fields": ["x:max(bank_acc_number)"],
                                                    "groupby": ["type"]})["error"]
    assert len(fake.calls) == sent                                         # nothing refused reached Odoo


def test_odoo_explore_refuses_other_models_and_any_write(odoo):
    fake, explore = odoo(17)
    for model in ("res.users", "ir.config_parameter", "ir.attachment", "res.config.settings", "res.partner.bank", "payment.token"):
        assert "must be one of" in explore("search_read", {"model": model})["error"]
    for endpoint in ("write", "create", "unlink", "execute_kw", "action_post"):
        assert "no endpoint" in explore(endpoint, {"model": "account.move"})["error"]
    assert "operator" in explore("search_count", {"model": "account.move", "domain": [["id", "drop", 1]]})["error"]
    assert "value of state" in explore("search_read", {"model": "account.move", "domain": [["state", "=", {"$ne": 1}]]})["error"]
    assert "unknown parameter context" in explore("search_read", {"model": "account.move", "context": {"active_test": False}})["error"]
    assert "is not a field name" in explore("search_read", {"model": "account.move", "fields": ["name; drop"]})["error"]
    assert fake.calls == []                                                # nothing reached Odoo, not even the version
    fetch = explore.__globals__["_explore_fetch"]                          # even past explore's own list
    for method, path in (("POST", "/account.move/unlink"), ("POST", "/account.move/write"), ("POST", "/account.move/create"),
                         ("POST", "/res.users/search_read"), ("POST", "/ir.model/fields_get"), ("GET", "/account.move/search_read")):
        with pytest.raises(ValueError):
            fetch(method, path, {})
    assert fake.calls == []


def test_odoo_19_groups_with_formatted_read_group_when_read_group_is_gone(odoo):
    fake, explore = odoo(19, read_group=False)
    grouped = explore("read_group", {"model": "account.move.line", "domain": [["parent_state", "=", "posted"]],
                                     "fields": ["debit:sum"], "groupby": ["account_id"], "orderby": "debit desc"})
    assert {g["account_id"][0]: g["debit:sum"] for g in grouped["data"]["groups"]}[20] == 1800000
    assert [m for _, m in fake.methods][-2:] == ["read_group", "formatted_read_group"]
    body = fake.calls[-1]["json"]
    assert (body["aggregates"], body["groupby"], body["order"]) == (["debit:sum", "__count"], ["account_id"], "debit desc")
    assert {m for _, m in fake.methods} <= READS


def test_odoo_explore_in_demo_mode_without_keys_and_errors_without_the_key(odoo, monkeypatch):
    demo = load_python_tools("odoo", "tools.py", "mock", MARKET)["explore"]
    assert "demo mode" in demo("search_read", {"model": "account.move"})["error"]
    fake, explore = odoo(17)
    fake.forbidden.add("hr.employee")                                      # its error carries the key on a second line
    refused = explore("search_read", {"model": "hr.employee", "fields": ["name"]})
    assert "may not read this" in refused["needs_access"] and "odoo-key" not in str(refused)
    missing = explore("search_count", {"model": "crm.lead"})               # no CRM app
    assert missing["unavailable"] is True and "odoo-key" not in str(missing)
    monkeypatch.setenv("ODOO_API_KEY", "wrong-key")
    wrong = load_python_tools("odoo", "tools.py", "real", MARKET)["explore"]("search_count", {"model": "account.move"})
    assert "refused the login" in wrong["error"] and "wrong-key" not in str(wrong)
    monkeypatch.delenv("ODOO_API_KEY")
    assert load_python_tools("odoo", "tools.py", "real", MARKET)["explore"]()["needs"] == ["ODOO_API_KEY"]


# ------------------------------------------------------------------ 1C

def _books_metadata():
    prop = lambda names: "".join(f'<Property Name="{n}" Type="Edm.String"/>' for n in names)    # noqa: E731
    more = {"Catalog_Контрагенты": ("Ref_Key", "Code", "Description", "ИНН", "ПарольЛичногоКабинета"),
            "Catalog_БанковскиеСчета": ("Ref_Key", "Description", "НомерСчета", "Владелец"),
            "Document_РеализацияТоваровУслуг": ("Ref_Key", "Number", "Date", "Posted", "Контрагент_Key", "СуммаДокумента"),
            "InformationRegister_БезопасноеХранилищеДанных": ("Владелец", "Данные"),
            "InformationRegister_ДокументыФизическихЛиц": ("Физлицо_Key", "Серия", "Номер"),
            "ExchangePlan_Полный": ("Ref_Key", "Code"),
            "Constant_ОсновнаяОрганизация": ("Value_Key",)}
    meta = _metadata().replace("<EntityContainer", "".join(f'<EntityType Name="{n}">{prop(p)}</EntityType>' for n, p in more.items())
                               + "<EntityContainer", 1)
    return meta.replace("</EntityContainer>", "".join(f'<EntitySet Name="{n}" EntityType="StandardODATA.{n}"/>' for n in more)
                        + "</EntityContainer>")


class Books1C(Fake1C):
    """The fake 1C, with a few more catalogs, a document, a register's Balance and a constant."""

    MINE = ("Catalog_Контрагенты", "Catalog_БанковскиеСчета", "Document_", "AccumulationRegister_ТоварыНаСкладах/", "Constant_ОсновнаяОрганизация")

    def request(self, method, url, params=None, json=None, headers=None, timeout=None, follow_redirects=None, **kw):
        parts = urlsplit(url)
        resource = unquote(parts.path[len("/buh/odata/standard.odata/"):])
        if not resource.startswith(self.MINE):
            return super().request(method, url, params=params, json=json, headers=headers, timeout=timeout,
                                   follow_redirects=follow_redirects, **kw)
        self.calls.append({"method": method, "url": url, "headers": dict(headers or {})})
        assert method == "GET", f"1C must only be read: {method} {url}"
        assert url.isascii() and params is None and json is None, url
        if headers.get("Authorization") != self.auth:
            return httpx.Response(401, text="")
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        assert query["$format"] == "json", url
        name = resource.split("(", 1)[0].split("/", 1)[0]
        if name in self.forbidden:
            return self.error(401, "20", f"Недостаточно прав для чтения {name} (p@ss:word)")
        if resource == "Catalog_Контрагенты":
            assert query["allowedOnly"] == "true"
            rows = [{"Ref_Key": _key(41), "Code": "001", "Description": "Demo MChJ", "ИНН": "305000001",
                     "ПарольЛичногоКабинета": "hunter2", "Владелец@navigationLinkUrl": "Catalog_Контрагенты(guid'…')/Владелец"}]
            return httpx.Response(200, json={"odata.metadata": "…$metadata#Catalog_Контрагенты", "value": rows[:int(query["$top"])]})
        if resource == f"Catalog_БанковскиеСчета(guid'{_key(61)}')":
            return httpx.Response(200, json={"Ref_Key": _key(61), "Description": "Kapitalbank", "НомерСчета": "20208000123456781234"})
        if resource.startswith("AccumulationRegister_ТоварыНаСкладах/Balance("):
            assert "allowedOnly" not in query                              # only entity sets take it
            return httpx.Response(200, json={"value": [{"Номенклатура_Key": _key(71), "КоличествоBalance": 12}]})
        if resource == "Constant_ОсновнаяОрганизация":
            assert "$top" not in query
            return httpx.Response(200, json={"value": [{"Value_Key": _key(501)}]})
        return self.error(404, "6", f"Неверный адрес: {resource}")


def test_1c_explore_lists_what_the_base_publishes_and_reads_with_get_only(one_c):  # noqa: F811
    fake = Books1C(UZ, _uz_books(), _books_metadata())
    explore = one_c(fake)["explore"]
    assert [e["id"] for e in explore()["endpoints"]] == ["entities", "read", "one"]
    assert fake.calls == []                                                # the list asks 1C nothing

    names = explore("entities")["data"]
    assert {"Catalog_Контрагенты", "Document_РеализацияТоваровУслуг", f"{REG}_RecordType", "Constant_ОсновнаяОрганизация",
            "AccumulationRegister_ТоварыНаСкладах", f"ChartOfAccounts_Хозрасчетный"} <= set(names["entities"])
    assert not any(n.startswith("ExchangePlan_") or "БезопасноеХранилище" in n or "ДокументыФизическихЛиц" in n for n in names["entities"])
    assert names["tables"] == {"AccumulationRegister_ТоварыНаСкладах": ["Turnovers"], REG: ["Turnovers"]}   # as $metadata lists them
    assert explore("entities", {"kind": "Catalog", "search": "контр"})["data"]["entities"] == ["Catalog_Контрагенты"]
    assert explore("entities", {"name": "Catalog_Контрагенты"})["data"]["fields"] == ["Ref_Key", "Code", "Description", "ИНН"]

    found = explore("read", {"entity": "Catalog_Контрагенты", "$filter": "Description eq 'Demo MChJ'",
                             "$select": "Ref_Key,Description,ИНН", "top": 500})["data"]
    assert found["rows"] == [{"Ref_Key": _key(41), "Code": "001", "Description": "Demo MChJ", "ИНН": "305000001"}]   # no password
    assert found["top"] == 100                                             # at most 100 rows a call
    url = fake.calls[-1]["url"]
    assert f"/{quote('Catalog_Контрагенты')}?" in url and url.isascii()
    assert dict(parse_qsl(urlsplit(url).query)) == {"$format": "json", "$top": "100", "$filter": "Description eq 'Demo MChJ'",
                                                     "$select": "Ref_Key,Description,ИНН", "allowedOnly": "true"}

    stock = explore("read", {"entity": "AccumulationRegister_ТоварыНаСкладах", "table": "Balance", "Period": "2026-10-01",
                             "Condition": f"Склад_Key eq guid'{_key(81)}'"})["data"]
    assert stock["entity"] == "AccumulationRegister_ТоварыНаСкладах/Balance" and stock["rows"][0]["КоличествоBalance"] == 12
    assert unquote(urlsplit(fake.calls[-1]["url"]).path).endswith(
        f"/AccumulationRegister_ТоварыНаСкладах/Balance(Period=datetime'2026-10-01T00:00:00',Condition='Склад_Key eq guid'{_key(81)}'')")

    account = explore("one", {"entity": "Catalog_БанковскиеСчета", "key": _key(61)})["data"]["object"]
    assert account == {"Ref_Key": _key(61), "Description": "Kapitalbank", "НомерСчета": "2020 8000 **** 1234"}   # masked
    assert explore("read", {"entity": "Constant_ОсновнаяОрганизация"})["data"]["rows"] == [{"Value_Key": _key(501)}]
    assert {c["method"] for c in fake.calls} == {"GET"}                   # 1C is only read
    assert sum(1 for c in fake.calls if c["url"].endswith("/$metadata")) == 1


def test_1c_explore_refuses_other_entities_secrets_and_other_paths(one_c):  # noqa: F811
    fake = Books1C(UZ, _uz_books(), _books_metadata())
    explore = one_c(fake)["explore"]
    for entity, said in (("ExchangePlan_Полный", "not read here"), ("InformationRegister_БезопасноеХранилищеДанных", "not read here"),
                         ("InformationRegister_ДокументыФизическихЛиц", "not read here"), ("$metadata", "not read here"),
                         ("Catalog_Пользователи", "not in this base's OData"),
                         ("Catalog_Контрагенты(guid'x')/../InformationRegister_БезопасноеХранилищеДанных", "not in this base's OData")):
        assert said in explore("read", {"entity": entity})["error"], entity
    for params, said in (({"entity": "Catalog_Контрагенты", "$select": "ПарольЛичногоКабинета"}, "$select names what is not read"),
                         ({"entity": "Catalog_БанковскиеСчета", "$filter": "startswith(НомерСчета, '2020') eq true"}, "not searched"),
                         ({"entity": "AccumulationRegister_ТоварыНаСкладах", "table": "Balance", "Condition": "x')/../../Catalog_X"}, "without '/'"),
                         ({"entity": "AccumulationRegister_ТоварыНаСкладах", "table": "Balance", "Period": "yesterday"}, "Period: a date"),
                         ({"entity": "AccumulationRegister_ТоварыНаСкладах", "table": "DELETE"}, "one of Balance, Turnovers"),
                         ({"entity": "Catalog_Контрагенты", "table": "Balance"}, "only registers"),
                         ({"entity": "Catalog_Контрагенты", "Period": "2026-10-01"}, "only for a register's virtual table"),
                         ({"entity": "Catalog_Контрагенты", "$batch": "x"}, "unknown parameter $batch")):
        assert said in explore("read", params)["error"], params
    assert "key:" in explore("one", {"entity": "Catalog_Контрагенты", "key": "1') or true"})["error"]
    assert "one reads a catalog item" in explore("one", {"entity": f"{REG}_RecordType", "key": _key(1)})["error"]
    assert all(c["url"].endswith("/$metadata") for c in fake.calls)       # nothing refused reached 1C
    fetch = explore.__globals__["_explore_fetch"]                          # even past explore's own list
    for method in ("POST", "PATCH", "PUT", "DELETE", "MERGE"):
        with pytest.raises(ValueError):
            fetch(method, "/read", {"entity": "Catalog_Контрагенты"})
    with pytest.raises(ValueError):
        fetch("GET", "/Catalog_Контрагенты", {})
    assert {c["method"] for c in fake.calls} == {"GET"}


def test_1c_explore_in_demo_mode_without_keys_and_errors_without_the_password(one_c, monkeypatch):  # noqa: F811
    demo = load_python_tools("onec", "tools.py", "mock", MARKET)["explore"]
    assert "demo mode" in demo("read", {"entity": "Catalog_Контрагенты"})["error"]
    fake = Books1C(UZ, _uz_books(), _books_metadata())
    wrong = one_c(fake, ONEC_PASSWORD="wrong-secret")["explore"]("entities")
    assert "ONEC_USER and ONEC_PASSWORD" in wrong["error"] and "wrong-secret" not in str(wrong)
    fake.forbidden.add("Catalog_Контрагенты")                             # 1C's refusal names the password: scrubbed
    refused = one_c(fake)["explore"]("read", {"entity": "Catalog_Контрагенты"})
    assert "may not read this" in refused["needs_access"] and "p@ss:word" not in str(refused)
    monkeypatch.delenv("ONEC_PASSWORD")
    assert load_python_tools("onec", "tools.py", "real", MARKET)["explore"]("entities")["needs"] == ["ONEC_PASSWORD"]
