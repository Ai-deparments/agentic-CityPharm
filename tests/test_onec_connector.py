"""1C through its standard OData interface, against a fake 1C: $metadata first, Cyrillic names percent-encoded, only
GET, the register's records paged, Turnovers per corresponding account so closing entries are left out, the Uzbek
(NSBU, 4-digit) and the Russian chart, and refusals that never carry the password."""

from __future__ import annotations

import base64
import re
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

import httpx
import pytest

from agentco import contracts
from agentco.runtime.connectors import load_python_tools

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
BASE = "http://1c.shop.uz/buh"
REG = "AccountingRegister_Хозрасчетный"


def _key(n: int) -> str:
    return f"00000000-0000-0000-0000-{n:012d}"


def _metadata(records=True, turnovers=True, with_ext=False, currency=True, register="Хозрасчетный"):
    reg = f"AccountingRegister_{register}"
    row = ("Recorder", "Recorder_Type", "LineNumber", "Period", "Active", "AccountDr_Key", "AccountCr_Key",
           "Организация_Key", "Сумма", "ВалютнаяСуммаDr", "ВалютнаяСуммаCr", "Содержание")
    prop = lambda names: "".join(f'<Property Name="{n}" Type="Edm.String"/>' for n in names)    # noqa: E731
    types = [f'<EntityType Name="ChartOfAccounts_{register}">{prop(("Ref_Key", "Code", "Description", "OffBalance"))}</EntityType>',
             f'<EntityType Name="ChartOfAccounts_{register}_ExtDimensionTypes">{prop(("Ref_Key", "LineNumber", "ExtDimensionType_Key"))}</EntityType>',
             f'<EntityType Name="{reg}">{prop(("Recorder", "Recorder_Type"))}</EntityType>',
             f'<ComplexType Name="{reg}_RowType">{prop(row)}</ComplexType>',
             f'<EntityType Name="{reg}_RecordType">{prop(row)}</EntityType>',
             f'<ComplexType Name="{reg}_Turnover">{prop(("Account_Key", "BalancedAccount_Key", "Организация_Key", "СуммаTurnover", "СуммаTurnoverDr", "СуммаTurnoverCr"))}</ComplexType>',
             f'<ComplexType Name="{reg}_RecordsWithExtDimensions">{prop(row + ("ExtDimensionDr1", "ExtDimensionDr1_Type"))}</ComplexType>',
             '<EntityType Name="AccumulationRegister_ТоварыНаСкладах">' + prop(("Recorder",)) + "</EntityType>",
             '<ComplexType Name="AccumulationRegister_ТоварыНаСкладах_Turnover">' + prop(("Номенклатура_Key", "КоличествоTurnover")) + "</ComplexType>",
             '<EntityType Name="Constant_ВалютаРегламентированногоУчета">' + prop(("Value_Key",)) + "</EntityType>",
             '<EntityType Name="Catalog_Валюты">' + prop(("Ref_Key", "Code", "Description")) + "</EntityType>"]
    sets = [f"ChartOfAccounts_{register}", f"ChartOfAccounts_{register}_ExtDimensionTypes", reg, "AccumulationRegister_ТоварыНаСкладах"]
    sets += [f"{reg}_RecordType"] if records else []
    sets += ["Constant_ВалютаРегламентированногоУчета", "Catalog_Валюты"] if currency else []
    functions = ['<FunctionImport Name="Turnovers" ReturnType="Collection(StandardODATA.AccumulationRegister_ТоварыНаСкладах_Turnover)" '
                 'IsBindable="true"><Parameter Name="bindingParameter" Type="Collection(StandardODATA.AccumulationRegister_ТоварыНаСкладах)"/>'
                 '<Parameter Name="StartPeriod" Type="Edm.DateTime"/></FunctionImport>']
    if turnovers:
        functions.append(f'<FunctionImport Name="Turnovers" ReturnType="Collection(StandardODATA.{reg}_Turnover)" IsBindable="true">'
                         f'<Parameter Name="bindingParameter" Type="Collection(StandardODATA.{reg})"/>'
                         + "".join(f'<Parameter Name="{p}" Type="Edm.String"/>' for p in (
                             "StartPeriod", "EndPeriod", "Condition", "AccountCondition", "BalancedAccountCondition",
                             "Dimensions", "ExtraDimensions", "BalancedExtraDimensions")) + "</FunctionImport>")
    if with_ext:
        functions.append(f'<FunctionImport Name="RecordsWithExtDimensions" ReturnType="Collection(StandardODATA.{reg}_RecordsWithExtDimensions)" '
                         f'IsBindable="true"><Parameter Name="bindingParameter" Type="Collection(StandardODATA.{reg})"/>'
                         + "".join(f'<Parameter Name="{p}" Type="Edm.String"/>' for p in ("Condition", "EndPeriod", "StartPeriod", "Top", "OrderBy"))
                         + "</FunctionImport>")
    return ('<?xml version="1.0" encoding="UTF-8"?><edmx:Edmx xmlns:edmx="http://schemas.microsoft.com/ado/2007/06/edmx" Version="1.0">'
            '<edmx:DataServices xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata" m:DataServiceVersion="3.0">'
            '<Schema xmlns="http://schemas.microsoft.com/ado/2009/11/edm" Namespace="StandardODATA">' + "".join(types)
            + '<EntityContainer Name="EnterpriseV8" m:IsDefaultEntityContainer="true">'
            + "".join(f'<EntitySet Name="{s}" EntityType="StandardODATA.{s}"/>' for s in sets) + "".join(functions)
            + "</EntityContainer></Schema></edmx:DataServices></edmx:Edmx>")


class Fake1C:
    """A tiny 1C standard OData interface over a chart of accounts and the register's records."""

    def __init__(self, accounts, records, metadata, user="ai", password="p@ss:word", forbidden=(), no_turnovers=False):
        self.accounts, self.records, self.metadata = accounts, records, metadata
        self.auth = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()
        self.forbidden, self.no_turnovers, self.calls = set(forbidden), no_turnovers, []

    @staticmethod
    def error(status, code, message):
        return httpx.Response(status, json={"odata.error": {"code": code, "message": {"lang": "ru", "value": message}}})

    def request(self, method, url, params=None, json=None, headers=None, timeout=None, follow_redirects=None, **kw):
        self.calls.append({"method": method, "url": url, "headers": dict(headers or {})})
        assert method == "GET", f"1C must only be read: {method} {url}"
        assert url.isascii() and params is None and json is None, url               # names percent-encoded, nothing sent
        parts = urlsplit(url)
        assert parts.path.startswith("/buh/odata/standard.odata/"), url
        resource = unquote(parts.path[len("/buh/odata/standard.odata/"):])
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        if headers.get("Authorization") != self.auth:
            return httpx.Response(401, text="")
        if resource == "$metadata":
            return httpx.Response(200, content=self.metadata.encode(), headers={"Content-Type": "application/xml"})
        assert query.get("$format") == "json", url
        name = resource.split("(", 1)[0].split("/", 1)[0]
        if name in self.forbidden:
            return self.error(401, "20", f"Недостаточно прав для чтения {name}")
        if resource == "ChartOfAccounts_Хозрасчетный" or resource == "ChartOfAccounts_Типовой":
            assert query["allowedOnly"] == "true" and query["$select"] == "Ref_Key,Code,Description"
            rows = [{"Ref_Key": _key(n), "Code": code, "Description": desc} for n, (code, desc) in self.accounts.items()]
            return self.page(rows, query)
        if resource == f"{REG}_RecordType":
            assert query["allowedOnly"] == "true"
            rows = [r for r in self.records if self.match(r, query["$filter"])]
            way = query["$orderby"]
            assert way in ("Period asc,LineNumber asc", "Period desc,LineNumber desc"), way
            rows.sort(key=lambda r: (r["Period"], r["LineNumber"]), reverse="desc" in way)
            fields = query["$select"].split(",")
            return self.page([{k: r[k] for k in fields if k in r} for r in rows], query)
        if resource.startswith(f"{REG}/Turnovers("):
            assert "allowedOnly" not in query                       # only entity sets take it
            if self.no_turnovers:
                return self.error(400, "11", "Метод не найден")
            args = self.args(resource)
            sums = {}
            for r in self.records:
                if not (args["StartPeriod"] <= r["Period"] <= args["EndPeriod"]) or not r["Active"]:
                    continue
                if "Condition" in args and f"guid'{r['Организация_Key']}'" not in args["Condition"]:
                    continue
                for acc, bal, side in ((r["AccountDr_Key"], r["AccountCr_Key"], 0), (r["AccountCr_Key"], r["AccountDr_Key"], 1)):
                    s = sums.setdefault((acc, bal), [0.0, 0.0])
                    s[side] += r["Сумма"]
            assert query["$select"] == "Account_Key,BalancedAccount_Key,СуммаTurnoverDr,СуммаTurnoverCr"
            return httpx.Response(200, json={"value": [{"Account_Key": a, "BalancedAccount_Key": b, "СуммаTurnoverDr": dr, "СуммаTurnoverCr": cr}
                                                       for (a, b), (dr, cr) in sums.items()]})
        if resource.startswith(f"{REG}/RecordsWithExtDimensions("):
            args = self.args(resource)
            assert args["OrderBy"] == "'Period'" and "allowedOnly" not in query
            rows = sorted((r for r in self.records if args["StartPeriod"] <= r["Period"] <= args["EndPeriod"]
                           and self.match(r, args.get("Condition", "''")[1:-1] or None)),
                          key=lambda r: (r["Period"], r["LineNumber"]))
            return httpx.Response(200, json={"value": [dict(r, ExtDimensionDr1=None) for r in rows[:int(args["Top"])]]})
        if resource == "Constant_ВалютаРегламентированногоУчета":
            return httpx.Response(200, json={"value": [{"Value_Key": _key(860)}]})
        if resource == f"Catalog_Валюты(guid'{_key(860)}')":
            return httpx.Response(200, json={"Ref_Key": _key(860), "Code": "860", "Description": "сўм"})
        return self.error(404, "6", f"Неверный адрес: {resource}")

    @staticmethod
    def args(resource):
        inside = resource[resource.index("(") + 1:-1]
        out = dict(re.findall(r"(\w+)=(datetime'[^']*'|'(?:[^']|'(?=[^,]))*'|[^,]*)", inside))
        for k in ("StartPeriod", "EndPeriod"):
            out[k] = out[k][len("datetime'"):-1]
        return out

    @staticmethod
    def match(r, flt):
        if not flt:
            return True
        start = re.search(r"Period ge datetime'([^']+)'", flt)
        end = re.search(r"Period le datetime'([^']+)'", flt)
        debit = re.findall(r"AccountDr_Key eq guid'([^']+)'", flt)
        org = re.search(r"Организация_Key eq guid'([^']+)'", flt)
        return ((not start or r["Period"] >= start.group(1)) and (not end or r["Period"] <= end.group(1))
                and ("Active eq true" not in flt or r["Active"]) and (not debit or r["AccountDr_Key"] in debit)
                and (not org or r["Организация_Key"] == org.group(1)))

    @staticmethod
    def page(rows, query):
        skip, top = int(query.get("$skip", 0)), int(query.get("$top", 10 ** 9))
        return httpx.Response(200, json={"odata.metadata": f"{BASE}/odata/standard.odata/$metadata#x", "value": rows[skip:skip + top]})


UZ = {1: ("5010", "Касса в национальной валюте"), 2: ("5110", "Расчетный счет"), 3: ("4010", "Счета к получению от покупателей"),
      4: ("6010", "Счета к оплате поставщикам"), 5: ("2910", "Товары на складе"), 6: ("6710", "Расчеты с персоналом по оплате труда"),
      7: ("9020", "Доходы от реализации товаров"), 8: ("9040", "Возврат проданных товаров"), 9: ("9120", "Себестоимость реализованных товаров"),
      10: ("9410", "Расходы по реализации"), 11: ("9420", "Административные расходы"), 12: ("9430", "Прочие операционные расходы"),
      13: ("9540", "Доходы от валютных курсовых разниц"), 14: ("9910", "Окончательный финансовый результат"), 15: ("9000", "Доходы от основной деятельности")}


def _record(n, day, dr, cr, amount, text, doc, active=True, org=1):
    return {"Recorder": _key(1000 + n), "Recorder_Type": f"StandardODATA.Document_{doc}", "LineNumber": "1",
            "Period": f"{day}T{10 + n % 10:02d}:00:00", "Active": active, "AccountDr_Key": _key(dr), "AccountCr_Key": _key(cr),
            "Организация_Key": _key(500 + org), "Сумма": amount, "ВалютнаяСуммаDr": 0, "ВалютнаяСуммаCr": 0, "Содержание": text}


def _uz_books():
    return [
        _record(1, "2026-10-03", 3, 7, 20000000, "Реализация товаров", "РеализацияТоваровУслуг"),
        _record(2, "2026-10-03", 9, 5, 12000000, "Списание себестоимости", "РеализацияТоваровУслуг"),
        _record(3, "2026-10-05", 2, 3, 20000000, "Оплата от покупателя", "ПоступлениеНаРасчетныйСчет"),
        _record(4, "2026-10-06", 11, 1, 1500000, "Аренда офиса, октябрь", "РасходныйКассовыйОрдер"),
        _record(5, "2026-10-07", 10, 4, 800000, "Доставка товаров", "ПоступлениеТоваровУслуг"),
        _record(6, "2026-10-08", 8, 3, 500000, "Возврат от покупателя", "ВозвратТоваровОтПокупателя"),
        _record(7, "2026-10-09", 11, 6, 3000000, "Ish haqi", "НачислениеЗарплаты"),
        _record(8, "2026-10-10", 2, 13, 200000, "Курсовая разница", "ПереоценкаВалютныхСредств"),
        _record(9, "2026-10-12", 12, 1, 999, "Черновая правка", "ОперацияБух", active=False),        # inactive: never counted
        _record(10, "2026-09-30", 12, 1, 777, "Сентябрь", "РасходныйКассовыйОрдер"),                # another month
        _record(11, "2026-10-31", 7, 14, 20000000, "Закрытие месяца", "ЗакрытиеМесяца"),            # closing: left out
        _record(12, "2026-10-31", 14, 9, 12000000, "Закрытие месяца", "ЗакрытиеМесяца"),
        _record(13, "2026-10-31", 14, 11, 4500000, "Закрытие месяца", "ЗакрытиеМесяца"),
        _record(14, "2026-10-31", 14, 10, 800000, "", "ЗакрытиеМесяца")]


@pytest.fixture
def one_c(monkeypatch):
    def connect(fake, **env):
        monkeypatch.setattr(httpx, "request", fake.request)
        for k, v in {"ONEC_ODATA_URL": BASE, "ONEC_USER": "ai", "ONEC_PASSWORD": "p@ss:word", **env}.items():
            monkeypatch.setenv(k, v)
        return load_python_tools("onec", "tools.py", "real", MARKET)
    return connect


def test_uzbek_books_through_odata_records_and_turnovers(one_c):
    fake = Fake1C(UZ, _uz_books(), _metadata())
    onec = one_c(fake)
    _module = next(iter(onec.values())).__globals__
    _module["PAGE"] = 4                                                    # the records come a page at a time

    journal = onec["journal_export"]("2026-10")
    assert contracts.check_answer("accounting", "journal_export", journal) == []
    assert len(journal["entries"]) == 12                                  # not the inactive one, not September's
    assert journal["entries"][0] == {"date": "2026-10-03", "debit": "4010", "credit": "9020", "amount": 20000000, "currency": "UZS",
                                     "description": "Реализация товаров услуг: Реализация товаров"}
    assert journal["entries"][-1]["description"] == "Закрытие месяца"                    # no text: the document's kind
    pages = [c for c in fake.calls if "_RecordType" in unquote(c["url"])]
    assert len(pages) == 4 and [dict(parse_qsl(urlsplit(c["url"]).query))["$skip"] for c in pages] == ["0", "4", "8", "12"]

    pnl = onec["profit_and_loss"]("2026-10")
    assert contracts.check_answer("accounting", "profit_and_loss", pnl) == []
    assert (pnl["revenue"], pnl["cost_of_sales"], pnl["net_profit"], pnl["currency"]) == (19700000, 12000000, 2400000, "UZS")
    assert pnl["expenses"] == [{"category": "Административные расходы", "amount": 4500000},
                               {"category": "Расходы по реализации", "amount": 800000}]           # the closing entries left out
    assert pnl["counted"]["accounts"]["revenue"] == ["9020 Доходы от реализации товаров", "9040 Возврат проданных товаров",
                                                     "9540 Доходы от валютных курсовых разниц"]
    assert pnl["counted"]["groups"]["closing"] == ["99"] and pnl["counted"]["chart"].startswith("Uzbek NSBU")
    assert "Turnovers" in pnl["note"] and any("/Turnovers(" in unquote(c["url"]) for c in fake.calls)

    spent = onec["expenses"]("2026-10")
    assert contracts.check_answer("accounting", "expenses", spent) == []
    assert [(e["date"], e["category"], e["amount"], e["status"], e["description"]) for e in spent["expenses"]] == [
        ("2026-10-09", "Административные расходы", 3000000, "accrued", "Начисление зарплаты: Ish haqi"),
        ("2026-10-07", "Расходы по реализации", 800000, "accrued", "Поступление товаров услуг: Доставка товаров"),
        ("2026-10-06", "Административные расходы", 1500000, "paid", "Расходный кассовый ордер: Аренда офиса, октябрь")]
    assert spent["total"] == 5300000 and spent["expenses"][0]["employee"] is None
    expense_filter = dict(parse_qsl(urlsplit(fake.calls[-1]["url"]).query))["$filter"]
    assert f"AccountDr_Key eq guid'{_key(10)}'" in expense_filter and f"guid'{_key(7)}'" not in expense_filter   # only expense accounts asked for
    assert [e["amount"] for e in onec["expenses"]("2026-10", category="админ")["expenses"]] == [3000000, 1500000]   # an account's name
    assert [e["amount"] for e in onec["expenses"]("2026-10", category="аренда")["expenses"]] == [1500000]           # else the text

    assert {c["method"] for c in fake.calls} == {"GET"}                                     # 1C is only read
    assert sum(1 for c in fake.calls if c["url"].endswith("/$metadata")) == 1               # $metadata once, first
    assert fake.calls[0]["url"] == f"{BASE}/odata/standard.odata/$metadata"
    encoded = "AccountingRegister_%D0%A5%D0%BE%D0%B7%D1%80%D0%B0%D1%81%D1%87%D0%B5%D1%82%D0%BD%D1%8B%D0%B9_RecordType?$format=json"
    assert any(encoded in c["url"] for c in fake.calls)
    turnovers = next(c["url"] for c in fake.calls if "Turnovers(" in c["url"])
    assert "/Turnovers(StartPeriod=datetime'2026-10-01T00:00:00',EndPeriod=datetime'2026-10-31T23:59:59')?$format=json" in turnovers
    assert all(c["headers"]["Authorization"] == fake.auth for c in fake.calls)


def test_the_answers_name_the_company_month_and_the_settings_change_the_groups(one_c, monkeypatch):
    import agentco.runtime.clock as clock
    monkeypatch.setattr(clock, "company_date", lambda tz=None: date(2026, 10, 13))       # Tashkent's day, not the server's
    fake = Fake1C(UZ, _uz_books(), _metadata())
    onec = one_c(fake, ONEC_ACCOUNTS='{"expenses": ["9420"], "currency": "uzs"}')
    pnl = onec["profit_and_loss"]("")
    assert pnl["period"] == "2026-10" and pnl["currency"] == "UZS"
    assert pnl["expenses"] == [{"category": "Административные расходы", "amount": 4500000}] and pnl["net_profit"] == 3200000
    assert pnl["counted"]["set_in_ONEC_ACCOUNTS"] == ["expenses"] and pnl["counted"]["groups"]["expenses"] == ["9420"]
    assert not any("Constant_" in unquote(c["url"]) for c in fake.calls)                    # the currency was given
    assert onec["journal_export"]("2026-10-31")["entries"][0]["debit"] == "9020"
    assert "period must be" in onec["journal_export"]("October")["error"]
    monkeypatch.setenv("ONEC_ACCOUNTS", "{expenses: 94")
    assert "ONEC_ACCOUNTS is not valid JSON" in load_python_tools("onec", "tools.py", "real", MARKET)["expenses"]("2026-10")["error"]


RU = {1: ("41", "Товары"), 2: ("44", "Расходы на продажу"), 3: ("51", "Расчетные счета"), 4: ("60", "Расчеты с поставщиками"),
      5: ("62", "Расчеты с покупателями"), 6: ("68.02", "Налог на добавленную стоимость"), 7: ("90.01.1", "Выручка по деятельности с основной системой налогообложения"),
      8: ("90.02.1", "Себестоимость продаж по деятельности с основной системой налогообложения"), 9: ("90.03", "Налог на добавленную стоимость"),
      10: ("90.07", "Расходы на продажу"), 11: ("90.09", "Прибыль / убыток от продаж"), 12: ("99.01.1", "Прибыли и убытки по деятельности с основной системой налогообложения")}


def test_russian_chart_from_records_when_1c_offers_no_turnovers_or_record_set(one_c):
    books = [_record(1, "2026-09-10", 5, 7, 1200000, "Реализация", "РеализацияТоваровУслуг"),
             _record(2, "2026-09-10", 9, 6, 200000, "НДС", "РеализацияТоваровУслуг"),
             _record(3, "2026-09-10", 8, 1, 600000, "Себестоимость", "РеализацияТоваровУслуг"),
             _record(4, "2026-09-15", 2, 4, 100000, "Доставка", "ПоступлениеТоваровУслуг"),
             _record(5, "2026-09-30", 10, 2, 100000, "Закрытие счета 44", "ЗакрытиеМесяца"),     # 44 → 90.07: adds up to nothing
             _record(6, "2026-09-30", 11, 12, 300000, "Финансовый результат", "ЗакрытиеМесяца"),
             _record(7, "2026-09-20", 2, 4, 55555, "Другая организация", "ПоступлениеТоваровУслуг", org=2)]
    fake = Fake1C(RU, books, _metadata(records=False, turnovers=False, with_ext=True, currency=False))
    onec = one_c(fake, ONEC_ACCOUNTS=f'{{"organization": "{_key(501)}"}}')
    pnl = onec["profit_and_loss"]("2026-09")
    assert (pnl["revenue"], pnl["cost_of_sales"], pnl["net_profit"], pnl["currency"]) == (1000000, 600000, 300000, "RUB")
    assert pnl["expenses"] == [{"category": "Расходы на продажу", "amount": 100000}]       # 1C's own result on 99.01.1: 300000
    assert pnl["counted"]["chart"] == "Russian chart of accounts" and "added up here" in pnl["note"]
    spent = onec["expenses"]("2026-09")
    assert [(e["date"], e["account"], e["amount"]) for e in spent["expenses"]] == [("2026-09-15", "44", 100000)]   # not the move to 90.07
    journal = onec["journal_export"]("2026-09")
    assert [(e["debit"], e["credit"]) for e in journal["entries"]][:3] == [("62", "90.01.1"), ("90.03", "68.02"), ("90.02.1", "41")]
    assert contracts.check_answer("accounting", "journal_export", journal) == []
    assert all(e["amount"] != 55555 for e in journal["entries"])                              # only the organization asked for
    with_ext = [unquote(c["url"]) for c in fake.calls if "RecordsWithExtDimensions(" in c["url"]]
    assert with_ext and all("Top=" in u and "OrderBy='Period'" in u and f"Condition='Организация_Key eq guid'{_key(501)}'" in u for u in with_ext)
    assert {c["method"] for c in fake.calls} == {"GET"}


def test_turnovers_refused_falls_back_to_the_records(one_c):
    fake = Fake1C(UZ, _uz_books(), _metadata(), no_turnovers=True)
    pnl = one_c(fake)["profit_and_loss"]("2026-10")
    assert pnl["net_profit"] == 2400000 and "added up here" in pnl["note"]


def test_refusals_say_what_to_fix_and_never_the_password(one_c, monkeypatch):
    fake = Fake1C(UZ, _uz_books(), _metadata())
    wrong = one_c(fake, ONEC_PASSWORD="wrong-secret")["journal_export"]("2026-10")
    assert "ONEC_USER and ONEC_PASSWORD" in wrong["error"] and "wrong-secret" not in str(wrong)
    fake.forbidden.add(f"{REG}_RecordType")
    refused = one_c(fake)["journal_export"]("2026-10")
    assert "the 1C user ai may not read this" in refused["needs_access"] and "p@ss:word" not in str(refused)
    assert contracts.check_answer("accounting", "journal_export", refused) == []
    bare = Fake1C(UZ, [], _metadata(register="Типовой").replace("AccountingRegister_Типовой", "AccumulationRegister_Продажи"))
    assert "no accounting register" in one_c(bare)["profit_and_loss"]("2026-10")["error"]
    gone = Fake1C(UZ, [], "<html><body>Not found</body>")                   # a web page, not 1C's $metadata
    assert "is not XML" in one_c(gone)["expenses"]("2026-10")["error"]
    monkeypatch.delenv("ONEC_PASSWORD")
    assert load_python_tools("onec", "tools.py", "real", MARKET)["expenses"]("2026-10")["needs"] == ["ONEC_PASSWORD"]


def test_demo_mode_still_answers_the_contract():
    onec = load_python_tools("onec", "tools.py", "mock", MARKET)
    for name in ("journal_export", "profit_and_loss", "expenses"):
        answer = onec[name]("2026-09")
        assert answer["demo"] is True and contracts.check_answer("accounting", name, answer) == []
