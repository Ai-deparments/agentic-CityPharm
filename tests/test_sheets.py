"""Spreadsheets as a data source (agentco/sheets.py, the spreadsheets package and its `sheets` connector): a company's
own Excel or CSV files answer the agents' sales and stock questions in the contracts' shapes, instead of demo data."""

from __future__ import annotations

import json
import os
import threading
from datetime import date
from pathlib import Path

import pytest

from agentco import contracts, sheets
from agentco.apps.accounts.services import Auth
from agentco.catalog import load_catalog
from agentco.switch import read_company, write_company
from agentco.resolver import resolve
from agentco.runtime.connectors import load_python_tools
from agentco.schema import CompanyConfig
from agentco.apps.pages.services.data import Data, DataError
from agentco.config.server import UIServer
from agentco.apps.pages.services.sheets import Sheets
from test_auth import GOOD, Browser
from test_data import xlsx
from test_permissions import company as make_company

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
PACKAGE = MARKET / "packages" / "spreadsheets"


def serial(d: date) -> int:
    return (d - date(1899, 12, 30)).days


def sales_file() -> bytes:
    """A report as people export it: a title line, an empty line, the header, rows, a "Jami" line at the bottom."""
    rows = [["Sotuv hisoboti — oktabr 2026"], [],
            ["Sana", "Filial", "Mahsulot", "Soni", "Summa", "Chek"],
            [serial(date(2026, 10, 1)), "Chilonzor", "Lavash", 2, "64 000", "C1"],
            [serial(date(2026, 10, 1)), "Chilonzor", "Burger", 1, 30000, "C1"],
            [serial(date(2026, 10, 1)), "Yunusobod", "Lavash", 3, 96000, "C2"],
            [serial(date(2026, 10, 2)), "Chilonzor", "Lavash", 1, 32000, "C3"],
            [serial(date(2026, 10, 2)), "Yunusobod", "Shaurma", 2, "56 000,00", "C4"],
            [],
            ["Jami", None, None, 9, 278000, None]]
    dated = {("Sotuv", r, 0) for r in range(3, 8)}
    return xlsx({"Sotuv": rows, "Izoh": [["Bu varaqda izohlar"]]}, date_cells=dated)


STOCK = "Товар;Остаток;Склад;Артикул\nLavash;120;Chilonzor;LV-1\nBurger;5;Chilonzor;BG-1\nShaurma;40;Yunusobod;SH-1\nSous;46;Chilonzor;SO-1\nИтого;211;;\n"
PURCHASES = ("Buyurtma raqami,Sana,Ta'minotchi,Mahsulot,Buyurtma qilingan,Qabul qilingan\n"
             "PO-1,28.09.2026,Demo Un Savdo,Un,40,40\nPO-1,28.09.2026,Demo Un Savdo,Yog',20,0\n"
             "PO-2,2026-09-30,Go'sht Bozori,Go'sht,10,10\n")


@pytest.fixture()
def company(tmp_path, monkeypatch):
    folder = tmp_path / "client-demo"
    (folder / "sheets").mkdir(parents=True)
    (folder / "sheets" / "savdo.xlsx").write_bytes(sales_file())
    (folder / "sheets" / "qoldiq.csv").write_bytes(STOCK.encode("cp1251"))
    (folder / "sheets" / "xaridlar.csv").write_text(PURCHASES, encoding="utf-8")
    for k, v in {"COMPANY_DIR": str(folder), "COMPANY_TIMEZONE": "Asia/Tashkent", "COMPANY_LANGUAGE": "en", "COMPANY_CURRENCY": "UZS"}.items():
        monkeypatch.setenv(k, v)
    return folder


def mapped(folder, kind, file, sheet=None):
    """The table as the page would save it: the columns the page guessed from the file's own header."""
    seen = sheets.preview(folder, file, sheet)
    return {"file": file, "sheet": seen["sheet"], "columns": sheets.guess(sheets.kinds()[kind], seen["headers"])}


def connector(tables, mode="real"):
    return load_python_tools("sheets", "tools.py", mode, MARKET, base=PACKAGE, config={"tables": tables})


def test_numbers_and_dates_are_read_the_way_people_write_them():
    for typed, value in [("12 500,50", 12500.5), ("1,250.5", 1250.5), ("1.250.000", 1250000), ("(300)", -300),
                         ("15 000 so'm", 15000), ("−7", -7), ("12,500", 12500), ("0,5", 0.5), ("3,75", 3.75),
                         ("UZS 4 200", 4200), (42, 42), (2.5, 2.5), ("", None), ("abc", None), ("12-08", None), (True, None)]:
        assert sheets.number(typed) == value, typed
    for typed, value in [("2026-10-06", date(2026, 10, 6)), ("2026-10-06 14:30", date(2026, 10, 6)), ("06.10.2026", date(2026, 10, 6)),
                         ("6/10/26", date(2026, 10, 6)), ("06-10-2026", date(2026, 10, 6)), (46301, date(2026, 10, 6)),
                         ("31.02.2026", None), ("Jami", None), (None, None), (7, None)]:
        assert sheets.day(typed) == value, typed
    assert sheets.key("Do'kon № 2") == "dokon2" and sheets.key("Кол-во") == "колво"


def test_the_header_is_found_under_a_title_and_the_columns_are_guessed_in_three_languages(company):
    seen = sheets.preview(company, "savdo.xlsx")
    assert seen["sheets"] == ["Sotuv", "Izoh"] and seen["sheet"] == "Sotuv" and seen["header_row"] == 3
    assert seen["headers"] == ["Sana", "Filial", "Mahsulot", "Soni", "Summa", "Chek"] and seen["total"] == 6
    assert seen["rows"][0][:3] == ["2026-10-01", "Chilonzor", "Lavash"] and seen["samples"]["Filial"] == ["Chilonzor", "Yunusobod"]
    assert sheets.guess(sheets.kinds()["sales"], seen["headers"]) == {
        "date": "Sana", "branch": "Filial", "product": "Mahsulot", "quantity": "Soni", "revenue": "Summa", "receipt": "Chek"}
    russian = sheets.preview(company, "qoldiq.csv")                                  # Windows-1251, semicolons
    assert russian["headers"] == ["Товар", "Остаток", "Склад", "Артикул"]
    assert sheets.guess(sheets.kinds()["stock"], russian["headers"]) == {"product": "Товар", "quantity": "Остаток", "branch": "Склад", "sku": "Артикул"}
    english = ["Order date", "Store", "Item", "Qty", "Total amount", "Order ID", "Unit price"]
    assert sheets.guess(sheets.kinds()["sales"], english) == {"date": "Order date", "branch": "Store", "product": "Item",
                                                              "quantity": "Qty", "revenue": "Total amount", "receipt": "Order ID"}
    assert sheets.guess(sheets.kinds()["purchases"], sheets.preview(company, "xaridlar.csv")["headers"]) == {
        "document": "Buyurtma raqami", "date": "Sana", "supplier": "Ta'minotchi", "product": "Mahsulot",
        "ordered": "Buyurtma qilingan", "received": "Qabul qilingan"}


def test_sales_come_from_the_spreadsheet_in_the_contracts_shape(company):
    tables = {"sales": mapped(company, "sales", "savdo.xlsx")}
    tools = connector(tables)
    answer = tools["sales_summary"]("2026-10-01", "2026-10-02")
    assert contracts.check_answer("pos", "sales_summary", answer) == [] and "demo" not in answer
    chil, yun = answer["branches"]
    assert (chil["branch"], chil["revenue"], chil["units"], chil["receipts"], chil["average_receipt"]) == ("Chilonzor", {"UZS": 126000}, 4, 2, 63000)
    assert chil["top_products"][0] == {"product": "Lavash", "units": 3, "revenue": 96000}
    assert (yun["revenue"], yun["units"], [p["product"] for p in yun["top_products"]]) == ({"UZS": 152000}, 5, ["Lavash", "Shaurma"])
    assert answer["data_from"] == "2026-10-01" and answer["data_until"] == "2026-10-02" and answer["source"]["file"] == "savdo.xlsx"
    one = tools["sales_summary"]("2026-10-02", "2026-10-02", "yunusobod")               # a branch however it is typed
    assert [b["branch"] for b in one["branches"]] == ["Yunusobod"] and one["branches"][0]["revenue"] == {"UZS": 56000}
    before = tools["sales_summary"]("2026-09-01", "2026-09-30")                          # a period the sheet does not cover
    assert before["branches"] == [] and "from 2026-10-01 to 2026-10-02" in before["note"]
    assert "Unknown branch 'Sergeli'" in tools["sales_summary"](branch_id="Sergeli")["error"]
    assert tools["list_branches"]() == {"branches": [{"id": "Chilonzor", "name": "Chilonzor", "address": None},
                                                     {"id": "Yunusobod", "name": "Yunusobod", "address": None}]}
    found = tools["product_search"]("lav")
    assert contracts.check_answer("pos", "product_search", found) == []
    assert found["products"] == [{"id": "Lavash", "name": "Lavash", "sku": None, "price": 32000, "currency": "UZS", "stock": None}]
    assert "price_note" in found
    loaded = sheets.load(company, tables["sales"], "sales")
    assert len(loaded.rows) == 5 and loaded.skipped == 1 and loaded.bad == {"date": 1} and loaded.first_bad == {"date": 10}


def test_stock_slow_movers_and_purchase_orders_come_from_the_spreadsheets(company):
    tables = {"sales": mapped(company, "sales", "savdo.xlsx"), "stock": mapped(company, "stock", "qoldiq.csv"),
              "purchases": mapped(company, "purchases", "xaridlar.csv")}
    tools = connector(tables)
    stock = tools["stock_levels"](query="shaurma")
    assert contracts.check_answer("stock", "stock_levels", stock) == []
    assert stock["rows"] == [{"branch_id": "Yunusobod", "branch": "Yunusobod", "product": "Shaurma", "product_id": "SH-1",
                              "sellable": 40, "reserved": None, "in_transit": None}]
    assert len(tools["stock_levels"]()["rows"]) == 4                                     # the "Итого" line is not a product
    assert len(tools["stock_levels"](branch_id="Chilonzor")["rows"]) == 3
    slow = tools["slow_movers"](days=30)
    assert contracts.check_answer("stock", "slow_movers", slow) == []
    assert slow["period"] == {"from": "2026-09-03", "to": "2026-10-02"}                  # the last 30 days the sheet has
    assert slow["slow_movers"][0] == {"branch_id": "Chilonzor", "branch": "Chilonzor", "product": "Sous", "on_hand": 46, "sold": 0,
                                      "days_of_stock": None}
    lavash = next(s for s in slow["slow_movers"] if s["product"] == "Lavash")
    assert (lavash["sold"], lavash["days_of_stock"]) == (3, 1200)
    assert [s["product"] for s in tools["slow_movers"](days=30, min_on_hand=40, max_sold=0)["slow_movers"]] == ["Sous"]
    priced = tools["product_search"]("burger")                                           # stock joins in by code or name
    assert priced["products"][0]["stock"] == 5
    docs = tools["purchase_documents"]()
    assert contracts.check_answer("stock", "purchase_documents", docs) == []
    po1 = next(d for d in docs["documents"] if d["id"] == "PO-1")
    assert (po1["status"], po1["created"], po1["supplier"], po1["ordered"], po1["received"], len(po1["lines"])) == (
        "partially_received", "2026-09-28", "Demo Un Savdo", 60, 40, 2)
    assert [d["id"] for d in tools["purchase_documents"]("received")["documents"]] == ["PO-2"]


def test_a_table_that_is_not_set_is_unavailable_and_a_broken_one_says_what_to_do(company):
    only_sales = connector({"sales": mapped(company, "sales", "savdo.xlsx")})
    for name, args in (("stock_levels", {}), ("purchase_documents", {})):
        answer = only_sales[name](**args)
        assert answer["unavailable"] is True and "Spreadsheets" in answer["error"]
    no_quantity = connector({"sales": dict(mapped(company, "sales", "savdo.xlsx"), columns={"date": "Sana", "product": "Mahsulot", "revenue": "Summa"}),
                             "stock": mapped(company, "stock", "qoldiq.csv")})
    assert no_quantity["slow_movers"]()["unavailable"] is True
    renamed = connector({"sales": dict(mapped(company, "sales", "savdo.xlsx"), columns={"date": "Sana", "product": "Mahsulot", "revenue": "Tushum"})})
    broken = renamed["sales_summary"]()
    assert "unavailable" not in broken and "no column 'Tushum' (it held Amount)" in broken["error"]
    gone = connector({"sales": dict(mapped(company, "sales", "savdo.xlsx"), file="eski.xlsx")})
    assert "eski.xlsx is not in the company's sheets folder" in gone["list_branches"]()["error"]
    sneaky = connector({"sales": dict(mapped(company, "sales", "savdo.xlsx"), file="../.env")})
    assert "cannot be a spreadsheet's name" in sneaky["sales_summary"]()["error"]
    demo = connector({}, mode="mock")["sales_summary"]()                                  # demo mode: the contract's demo
    assert demo["demo"] is True and contracts.check_answer("pos", "sales_summary", demo) == []


def test_a_newer_file_is_read_from_the_next_question(company):
    tables = {"sales": mapped(company, "sales", "savdo.xlsx")}
    tools = connector(tables)
    assert tools["sales_summary"]("2026-10-03", "2026-10-03")["branches"] == []
    newer = [["Sana", "Filial", "Mahsulot", "Soni", "Summa", "Chek"], ["03.10.2026", "Chilonzor", "Lavash", 4, 128000, "C9"]]
    path = company / "sheets" / "savdo.xlsx"
    path.write_bytes(xlsx({"Sotuv": newer}))
    os.utime(path, (path.stat().st_atime, path.stat().st_mtime + 5))
    assert tools["sales_summary"]("2026-10-03", "2026-10-03")["branches"][0]["revenue"] == {"UZS": 128000}


# ------------------------------------------------------------------ the Spreadsheets page
def test_the_page_maps_a_file_checks_it_and_then_the_agents_use_it(tmp_path):
    make_company(tmp_path)
    folder = tmp_path / "client-demo"
    restarts = []
    page = Sheets(folder, MARKET, restart=lambda f: restarts.append(f) or True)
    up = page.upload("savdo.xlsx", sales_file(), "sales", "en")
    assert up["message"] == "savdo.xlsx is uploaded." and up["header_row"] == 3 and up["sheets"] == ["Sotuv", "Izoh"]
    assert up["guess"] == {"date": "Sana", "branch": "Filial", "product": "Mahsulot", "quantity": "Soni", "revenue": "Summa", "receipt": "Chek"}
    table = {"file": "savdo.xlsx", "sheet": up["sheet"], "columns": up["guess"]}
    checked = page.check("sales", table, "en")                       # the agents' questions, in a separate process
    assert (checked["summary"]["rows"], checked["summary"]["skipped"], checked["summary"]["branches"]) == (5, 1, 2)
    tools = {t["tool"]: t for t in checked["report"]["tools"]}
    assert checked["report"]["ok"] is True and tools["list_branches"]["rows"] == 2 and tools["product_search"]["ok"]
    assert read_company(folder / "company.yaml")[1]["connectors"]["pos"]["use"] != "sheets"     # a check saves nothing
    done = page.save("sales", table, "en")
    assert done == {"message": "Sales now come from savdo.xlsx: the agents use it from their next question.", "restarted": True}
    data = read_company(folder / "company.yaml")[1]
    assert data["connectors"]["pos"] == {"use": "sheets", "mode": "real"} and restarts == [folder]
    assert data["packages"]["spreadsheets"]["config"]["tables"]["sales"] == {"file": "savdo.xlsx", "sheet": "Sotuv", "columns": up["guess"]}
    assert resolve(load_catalog(MARKET, company_dir=folder), CompanyConfig(**data)).errors == []
    kinds = {k["id"]: k for k in page.overview("en")["kinds"]}
    assert kinds["sales"]["active"] and kinds["sales"]["summary"]["until"] == "2026-10-02" and kinds["sales"]["system"]["id"] == "sheets"
    assert kinds["products"]["main_kind"] == "sales" and kinds["stock"]["active"] is False
    with pytest.raises(DataError) as first:                           # an extra table needs its main one
        page.save("purchases", {"file": "savdo.xlsx", "columns": {"document": "Chek"}}, "en")
    assert first.value.code == "sheet.main_first"

    newer = xlsx({"Sotuv": [["Sana", "Filial", "Mahsulot", "Soni", "Summa", "Chek"], ["03.10.2026", "Chilonzor", "Lavash", 4, 128000, "C9"]]})
    assert page.replace("sales", "savdo-oktabr.xlsx", newer, "en")["message"].startswith("savdo.xlsx was replaced")
    with pytest.raises(DataError) as misses:                          # a newer file that lost a column the table uses
        page.replace("sales", "x.xlsx", xlsx({"Sotuv": [["Sana", "Mahsulot", "Tushum"], ["03.10.2026", "Lavash", 1]]}), "en")
    assert misses.value.code == "sheet.misses" and "'Summa'" in str(misses.value)
    with pytest.raises(DataError) as other_kind:
        page.replace("sales", "x.csv", b"a,b\n1,2\n", "en")
    assert other_kind.value.code == "sheet.same_type"
    with pytest.raises(DataError) as used:
        page.delete_file("savdo.xlsx", "en")
    assert used.value.code == "sheet.in_use"

    assert page.remove("sales", "en")["message"].startswith("Sales no longer come from a spreadsheet")
    data = read_company(folder / "company.yaml")[1]
    assert data["connectors"]["pos"] == {"use": "sheets", "mode": "mock"} and "sales" not in data["packages"]["spreadsheets"]["config"]["tables"]
    assert page.delete_file("savdo.xlsx", "en") == {"message": "savdo.xlsx was deleted."} and not (folder / "sheets" / "savdo.xlsx").exists()


def test_connections_show_the_spreadsheet_system_and_send_its_choice_to_its_page(tmp_path):
    make_company(tmp_path)
    folder = tmp_path / "client-demo"
    data = Data(folder, MARKET, restart=lambda f: False)
    with pytest.raises(DataError) as pick:                            # no table yet: chosen on the Spreadsheets page
        data.switch("pos", "sheets", "en")
    assert pick.value.code == "sheet.pick" and "Spreadsheets page" in str(pick.value)
    page = Sheets(folder, MARKET, restart=lambda f: False)
    up = page.upload("savdo.xlsx", sales_file(), "sales", "en")
    page.save("sales", {"file": "savdo.xlsx", "sheet": up["sheet"], "columns": up["guess"]}, "en")
    systems = {s["id"]: s for s in data.connections("en")["systems"]}
    assert systems["sheets"]["state"] == "real" and systems["sheets"]["sheets"] is True and systems["sheets"]["missing"] == []
    [google] = systems["sheets"]["keys"]                              # files need no key; a Google sheet needs this one
    assert (google["var"], google["set"], google["optional"], google["file"], google["secret"]) == (
        "GOOGLE_SERVICE_ACCOUNT_JSON", False, True, ".json", True)
    assert "Service accounts" in google["where"] and "Viewer" in google["where"] and "account" not in google
    header, cfg = read_company(folder / "company.yaml")
    cfg["connectors"]["stock"] = {"use": "sheets", "mode": "real"}   # stock switched by hand, its table not chosen
    write_company(folder / "company.yaml", header, cfg)
    systems = {s["id"]: s for s in data.connections("en")["systems"]}
    assert systems["sheets"]["state"] == "sheet" and systems["sheets"]["unmapped"] == ["stock and warehouse"]
    with pytest.raises(DataError) as mode:
        data.set_mode("sheets", "real", "en")
    assert mode.value.code == "sheet.pick"


def test_the_spreadsheets_page_is_for_settings_and_every_change_is_audited(tmp_path):
    api, engine, _ = make_company(tmp_path)
    folder = tmp_path / "client-demo"
    auth = Auth(engine.store)
    auth.accounts.create("egasi", GOOD, roles=["owner"])
    auth.accounts.create("korish", GOOD + "v", roles=["viewer"])
    server = UIServer(folder, 0, token="k" * 20, auth=auth, data=Data(folder, MARKET, restart=lambda f: False))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        viewer, owner = Browser(server), Browser(server)
        viewer.call("POST", "/api/auth/login", {"login": "korish", "password": GOOD + "v"})
        owner.call("POST", "/api/auth/login", {"login": "egasi", "password": GOOD})
        assert viewer.call("GET", "/api/data/sheets")[1]["code"] == "auth.forbidden"
        assert viewer.call("POST", "/api/data/sheets/remove", {"kind": "sales"})[1]["code"] == "auth.forbidden"
        status, up, _ = owner.call("POST", "/api/data/sheets/upload?name=savdo.xlsx&kind=sales", raw=sales_file(),
                                   ctype="application/octet-stream")
        assert status == 200 and up["guess"]["revenue"] == "Summa"
        assert owner.call("POST", "/api/data/sheets/upload?name=../x.xlsx", raw=sales_file(), ctype="application/octet-stream")[0] == 400
        table = {"file": "savdo.xlsx", "sheet": up["sheet"], "columns": up["guess"]}
        status, saved, _ = owner.call("POST", "/api/data/sheets/save", {"kind": "sales", "table": table})
        assert status == 200 and saved["message"].startswith("Sales now come from savdo.xlsx")
        status, page, _ = owner.call("GET", "/api/data/sheets")
        assert status == 200 and next(k for k in page["kinds"] if k["id"] == "sales")["active"]
        assert owner.call("POST", "/api/data/sheets/nope", {})[0] == 404
        rows = engine.store.query("SELECT kind, detail FROM audit WHERE agent='web' AND kind LIKE 'data.sheet%%' ORDER BY id")
        assert [(r["kind"], json.loads(r["detail"]).get("file"), json.loads(r["detail"])["user"]) for r in rows] == [
            ("data.sheet_uploaded", "savdo.xlsx", "egasi"), ("data.sheet_saved", "savdo.xlsx", "egasi")]
    finally:
        server.shutdown()
        server.server_close()


def test_the_engine_gives_the_connector_its_package_settings_and_the_company_folder(company, monkeypatch):
    """What the runtime does: company.yaml → plan → org.json → Engine; the agents' pos tools read the spreadsheet."""
    import yaml
    from agentco.bundle import client_org
    from agentco.onboard import finalize
    from agentco.runtime.engine import Engine
    from agentco.runtime.llm import ScriptedLLM
    from agentco.runtime.store import Store
    monkeypatch.delenv("COMPANY_DIR")                                 # the engine says where the company is
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg.setdefault("packages", {})["spreadsheets"] = {"config": {"tables": {"sales": mapped(company, "sales", "savdo.xlsx")}}}
    cfg["connectors"]["pos"] = {"use": "sheets", "mode": "real"}
    (company / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.errors == [] and plan.connectors["pos"].connector == "sheets"
    org = json.loads(json.dumps(client_org(plan), default=str))
    engine = Engine(org, ScriptedLLM(["OK"]), Store(), packages_path=[MARKET / "packages"], company_dir=company)
    answer = engine.connector_tools["pos"]["sales_summary"]("2026-10-01", "2026-10-01")
    assert [b["revenue"] for b in answer["branches"]] == [{"UZS": 94000}, {"UZS": 96000}] and answer["source"]["file"] == "savdo.xlsx"
    assert "sales_summary" in {t["name"] for t in engine._declared("pos").values()}
