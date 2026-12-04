"""Capability contracts: every connector of a capability answers the same questions in the same shape, so departments
work with any system; a new system is one generated connector plus its API calls (docs/integrations.md)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from agentco import contracts
from agentco.catalog import CatalogError, load_catalog, tools_for
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime.connectors import load_python_tools
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"


def test_every_contract_demo_fits_its_own_shape():
    cat = load_catalog(MARKET)
    assert {"pos", "stock"} <= set(cat.capabilities)
    for cap in cat.capabilities.values():
        for t in cap.tools:
            assert t.returns and t.demo is not None, f"{cap.id}:{t.name}"
            assert contracts.problems(t.returns, t.demo) == [], f"{cap.id}:{t.name}"


def test_every_pulse_block_reads_its_own_tools_demo():
    """The owner's page (docs/business-home.md): each block names a question of its own capability, and its headline
    number (and breakdown) can be read from that question's demo answer; block ids are unique."""
    from agentco.pulse.blocks import read_breakdown, read_value
    cat = load_catalog(MARKET)
    seen = set()
    for cap in cat.capabilities.values():
        tools = {t.name: t for t in cap.tools}
        for block in cap.pulse:
            assert block.id not in seen, block.id
            seen.add(block.id)
            assert block.tool in tools, f"{cap.id}: {block.id} asks {block.tool}"
            if block.kind != "read":
                continue
            demo = tools[block.tool].demo
            assert read_value(demo, block.value) is not None, f"{cap.id}: {block.id} reads nothing from the demo"
            if block.breakdown:
                assert read_breakdown(demo, block.breakdown), f"{cap.id}: {block.id} has no breakdown rows"
    assert {"pos.sales_today", "bank.cash", "attendance.at_work"} <= seen


def test_every_connector_answers_its_contracts_in_demo_mode():
    cat = load_catalog(MARKET)
    checked = []
    for conn in cat.connectors.values():
        if "mock" not in conn.modes or conn.transport != "python":
            continue
        for cap in (c for c in conn.capabilities if c in cat.capabilities):
            impl = load_python_tools(conn.id, conn.entry, "mock", MARKET, base=MARKET / "packages" / conn.package if conn.package else None)
            for tool in tools_for(cat, conn, cap):
                if tool.write:
                    continue
                spec = contracts.tool(cap, tool.name)
                answer = impl[tool.name](**spec.sample)
                assert contracts.problems(spec.returns, answer) == [], f"{conn.id} {cap}:{tool.name}"
                assert answer.get("demo") is True, f"{conn.id} {cap}:{tool.name}: demo answers are marked, so agents say so"
                checked.append(f"{conn.id}:{tool.name}")
    assert {"billz:sales_summary", "billz:stock_levels", "moysklad:sales_summary", "moysklad:stock_levels",
            "sheets:sales_summary", "sheets:stock_levels"} <= set(checked)


def test_a_shape_mistake_is_named_exactly():
    shape = contracts.tool("pos", "sales_summary").returns
    wrong = {"date_from": "2026-10-01", "date_to": "2026-10-01", "branches": [{"branch_id": 7, "branch": "A"}]}
    assert contracts.problems(shape, wrong) == ["answer.branches[0]: 'revenue' is missing",
                                                "answer.branches[0].branch_id: expected string, got int"]
    assert contracts.problems(shape, {"error": "BILLZ answered 401"}) == []           # a refusal is always allowed


def test_each_capability_gets_only_its_own_tools_and_names_must_exist(tmp_path):
    cat = load_catalog(MARKET)
    billz = cat.connectors["billz"]
    assert {t.name for t in tools_for(cat, billz, "pos")} == {"list_branches", "sales_summary", "product_search", "product_sales",
                                                              "customer_purchases"}
    assert {t.name for t in tools_for(cat, billz, "stock")} == {"stock_levels", "slow_movers", "purchase_documents", "create_intake_draft"}
    market = tmp_path / "marketplace"
    subprocess.run(["cp", "-R", str(MARKET), str(market)], check=True)
    (market / "connectors" / "billz" / "connector.yaml").write_text(
        (market / "connectors" / "billz" / "connector.yaml").read_text().replace("- slow_movers", "- slow_moverz"))
    with pytest.raises(CatalogError, match="tool 'slow_moverz' is in no contract of pos, stock"):
        load_catalog(market)


def test_sales_from_billz_and_stock_from_moysklad_in_one_company():
    """The pitch: a company that sells through BILLZ and keeps its warehouse in MoySklad."""
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Market", "industry_pack": "retail-clothing"}}, cat)
    cfg["connectors"]["pos"] = {"use": "billz", "mode": "mock"}
    cfg["connectors"]["stock"] = {"use": "moysklad", "mode": "mock"}
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    assert plan.connectors["pos"].connector == "billz" and plan.connectors["stock"].connector == "moysklad"
    assert {t["name"] for t in plan.connectors["stock"].tools} == {"stock_levels", "slow_movers", "purchase_documents"}
    assert "stock:create_intake_draft" not in plan.agents["data.intake"].tools                 # optional: MoySklad has no intakes
    assert any("data.intake: stock:create_intake_draft is not available with MoySklad" in w for w in plan.warnings)
    org = json.loads(json.dumps(plan.to_dict(), default=str))
    engine = Engine(org, ScriptedLLM([[{"tool": "pos:sales_summary", "input": {}}, {"tool": "stock:stock_levels", "input": {}}],
                                      "done"]), Store(), packages_path=[])
    agent = next(a for a, v in engine.agents.items() if {"pos:sales_summary", "stock:stock_levels"} <= set(v["tools"]))
    engine.run(agent, "Bugungi savdo va qoldiq")
    results = [json.loads(r["content"]) for r in engine.llm.calls[-1]["messages"][-1]["content"]]
    assert results[0]["branches"][0]["branch"] == "Branch 1"                     # BILLZ's demo camera store
    assert results[1]["rows"][0]["product"] == "Lavash klassik (xamir)" and results[1]["demo"]   # MoySklad's contract demo


def test_a_generated_connector_works_in_demo_mode_at_once(tmp_path):
    from agentco.scaffold import make_connector
    made = make_connector("demo-pos", "pos,stock", tmp_path, base_url="https://api.demo.test/v1", auth="header")
    assert [Path(m).name for m in made] == ["connector.yaml", "tools.py"]
    text = (tmp_path / "connectors" / "demo-pos" / "tools.py").read_text()
    assert "def _real_sales_summary(date_from=None, date_to=None, branch_id=None):" in text and 'AUTH = "header"' in text
    impl = load_python_tools("demo-pos", "tools.py", "mock", tmp_path, base=tmp_path)
    for cap, name in (("pos", "sales_summary"), ("stock", "stock_levels"), ("pos", "product_search")):
        answer = impl[name](**contracts.tool(cap, name).sample)
        assert answer["demo"] and contracts.check_answer(cap, name, answer) == []
    real = load_python_tools("demo-pos", "tools.py", "real", tmp_path, base=tmp_path)
    assert real["list_branches"]()["needs"] == ["DEMO_POS_TOKEN"]
    plain = make_connector("amo", "crm", tmp_path)                               # no contract for crm yet: a skeleton
    assert "ping" in Path(plain[1]).read_text()


def test_the_check_command_passes_for_a_demo_connector():
    out = subprocess.run([sys.executable, "-m", "agentco", "check", "billz"], cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "✓ pos:sales_summary" in out.stdout and "create_intake_draft" in out.stdout and "✗" not in out.stdout


# ------------------------------------------------------------------ real mode against fake APIs

class FakeApi:
    """A tiny stand-in for a vendor API: answers by (method, path); a list of answers is used in order."""

    def __init__(self, base, routes):
        self.base, self.routes, self.calls = base, routes, []

    def request(self, method, url, params=None, json=None, headers=None, timeout=None):
        path = url[len(self.base):]
        self.calls.append({"method": method, "path": path, "params": dict(params or {}), "json": json, "headers": dict(headers or {})})
        answer = self.routes[(method, path)]
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        code, body = answer if isinstance(answer, tuple) else (200, answer)
        return httpx.Response(code, json=body)


def _module(tools):
    return next(iter(tools.values())).__globals__


def test_billz_real_mode_logs_in_paces_retries_and_maps_the_answers(monkeypatch):
    base = "https://api-admin.billz.ai"
    fake = FakeApi(base, {
        ("POST", "/v1/auth/login"): {"access_token": "tok-1", "refresh_token": "ref-1", "expires_in": 1296000},
        ("GET", "/v1/shop"): [(429, {"message": "slow down"}), {"count": 2, "shops": [
            {"id": "s1", "name": "Chilonzor", "address": "Chilonzor 9"}, {"id": "s0", "name": "Old", "deleted_at": "2026-01-01"}]}],
        ("GET", "/v1/general-report-table"): {"count": 2, "shop_stats_by_date": [
            {"date": "2026-09-30", "shop_id": "s1", "shop_name": "Chilonzor", "gross_sales": 1000000, "net_gross_sales": 950000,
             "gross_profit": 300000, "orders_count": 10, "returns_count": 1, "products_sold": 25, "average_cheque": 100000},
            {"date": "2026-10-01", "shop_id": "s1", "shop_name": "Chilonzor", "gross_sales": 500000, "net_gross_sales": 500000,
             "gross_profit": 150000, "orders_count": 5, "returns_count": 0, "products_sold": 12, "average_cheque": 100000}]},
        ("GET", "/v1/report-product-performance-table"): {"count": 2, "table_data": [
            {"shop_id": "s1", "shop_name": "Chilonzor", "name": "Lavash", "sold_amount": 12, "sold_sales_sum": 400000,
             "stock_amount_end": 3},                                       # this report's fields (OpenAPI), not product-general-table's
            {"shop_id": "s1", "shop_name": "Chilonzor", "product_id": "p2", "name": "Sous", "sku": "S1", "sold_amount": 1,
             "returned_amount": 1, "sold_sales_sum": 0, "stock_amount_begin": 38, "stock_amount_end": 40, "stock_supply_sum_end": 200000,
             "stock_retail_sum_end": 400000, "supply_price": 0, "retail_price": 0},          # BILLZ leaves the prices 0 here
            {"shop_id": "s1", "shop_name": "Chilonzor", "product_id": "p2b", "name": "Sous", "sku": "S1", "stock_amount_end": 5,
             "import_amount": 5, "stock_supply_sum_end": 25000, "stock_retail_sum_end": 50000}]},   # another size: one line
        ("GET", "/v1/stock-report-table"): {"count": 2, "rows": [
            {"shop_id": "s1", "product_id": "p2", "supplier_name": "Un Savdo", "last_import": "2026-03-01T10:00:00Z"},
            {"shop_id": "s1", "product_id": "p2b", "supplier_name": "Sous Market", "last_import": "2026-04-02"}]},
        ("GET", "/v1/product-general-table"): {"count": 2, "products_stats_by_date": [
            {"product_name": "Lavash", "product_sku": "L1", "product_suppliers": "Un Savdo", "product_categories": [{"name": "Non"}],
             "sold_measurement_value": 12, "returned_measurement_value": 1, "net_sales": 380000, "net_profit": 120000, "left_end_date": 3},
            {"product_name": "Sous", "product_sku": "S1", "product_suppliers": "Un Savdo", "level_1": ["Souslar"],
             "sold_measurement_value": 2, "returned_measurement_value": 0, "net_sales": 30000, "net_profit": 10000, "left_end_date": 40}]},
        ("GET", "/v1/customer-purchases-table"): {"count": 2, "purchases": [
            {"created_at": "2026-10-01T09:30:00Z", "shop_name": "Chilonzor", "order_number": "1042", "customer_name": "Aziz Karimov",
             "phone_numbers": ["+998901234567"], "product_name": "Lavash", "product_sku": "L1", "sold_measurement_value": 2,
             "returned_measurement_value": 0, "net_sales": 64000, "seller_name": "Dilnoza"},
            {"created_at": "2026-10-01T06:00:00Z", "shop_name": "Chilonzor", "order_number": "1040", "customer_name": "Bobur",
             "phone_numbers": None, "product_name": "Sous", "product_sku": "S1", "sold_measurement_value": 1, "net_sales": 15000}]},
        ("GET", "/v2/products"): {"count": 1, "products": [{"id": "p1", "name": "Lavash", "sku": "L1", "brand_name": None,
            "shop_measurement_values": [{"shop_id": "s1", "shop_name": "Chilonzor", "active_measurement_value": 7}],
            "shop_prices": [{"shop_id": "s1", "retail_price": 32000, "retail_currency": "UZS"}]}]},
        ("GET", "/v2/supplier-order"): {"count": 1, "supplier_orders": [{"id": "o1", "name": "PO-1", "created_at": "2026-09-28T10:00:00Z",
            "supplier": {"name": "Un Savdo"}, "shop_id": "s1", "total_measurement_value": 60, "total_accepted_measurement_value": 40}]},
    })
    monkeypatch.setattr(httpx, "request", fake.request)
    monkeypatch.setenv("BILLZ_SECRET_TOKEN", "secret-key")
    billz = load_python_tools("billz", "tools.py", "real", MARKET)
    monkeypatch.setattr(_module(billz)["time"], "sleep", lambda s: None)
    assert billz["list_branches"]() == {"branches": [{"id": "s1", "name": "Chilonzor", "address": "Chilonzor 9"}]}
    login = fake.calls[0]
    assert login["path"] == "/v1/auth/login" and login["json"] == {"secret_token": "secret-key"}
    assert [c["path"] for c in fake.calls[1:]] == ["/v1/shop", "/v1/shop"]                          # 429, then retried
    assert fake.calls[1]["headers"]["Authorization"] == "Bearer tok-1" and fake.calls[1]["headers"]["platform-id"]
    sales = billz["sales_summary"]("2026-09-30", "2026-10-01")
    s1, = sales["branches"]
    assert s1["revenue"] == {"UZS": 1500000} and s1["net_revenue"] == {"UZS": 1450000} and s1["receipts"] == 15
    assert s1["units"] == 37 and s1["average_receipt"] == 100000 and s1["top_products"] == [{"product": "Lavash", "units": 12}]   # BILLZ's own
    assert contracts.check_answer("pos", "sales_summary", sales) == []
    stock = billz["stock_levels"](query="lav")
    assert stock["rows"] == [{"branch_id": "s1", "branch": "Chilonzor", "product_id": "p1", "product": "Lavash", "sku": "L1",
                              "sellable": 7, "reserved": None, "in_transit": None}]
    slow = billz["slow_movers"](30)
    assert [x["product"] for x in slow["slow_movers"]] == ["Sous"] and slow["slow_movers"][0]["days_of_stock"] is None   # sold 1, returned 1
    sous = slow["slow_movers"][0]
    assert (sous["variants"], sous["on_hand"], sous["on_hand_at_start"], sous["arrived"]) == (2, 45, 38, 5) and slow["never_sold"] == 1
    assert (sous["supplier"], sous["last_arrival"]) == ("Sous Market, Un Savdo", "2026-04-02")       # from the stock report
    assert (sous["supply_price"], sous["retail_price"], slow["stock_supply_sum_total"]) == (5000, 10000, 225000)
    assert fake.calls[-1]["params"]["shop_ids"] == "s1"            # every report names its shops: all = those the key sees
    assert billz["slow_movers"](180, min_on_hand=20, max_sold=0)["total"] == 1                     # Sous: 45 on hand, none sold
    assert billz["slow_movers"](180, min_on_hand=46)["total"] == 0 and billz["slow_movers"](180, max_sold=0)["never_sold"] == 1
    assert contracts.check_answer("stock", "slow_movers", slow) == []
    by_product = billz["product_sales"]("2026-09-30", "2026-10-01")
    assert [(r["name"], r["units"], r["returned"], r["net_sales"]) for r in by_product["rows"]] == [
        ("Lavash", 12, 1, {"UZS": 380000}), ("Sous", 2, 0, {"UZS": 30000})]
    assert by_product["rows"][0]["category"] == "Non" and by_product["rows"][1]["category"] == "Souslar"
    assert fake.calls[-1]["params"]["group_without_shops"] == "true"                             # all branches: one row a product
    by_supplier, = billz["product_sales"]("2026-09-30", group_by="supplier")["rows"]
    assert by_supplier["name"] == "Un Savdo" and by_supplier["net_sales"] == {"UZS": 410000} and by_supplier["stock_left"] is None
    assert contracts.check_answer("pos", "product_sales", by_product) == [] and billz["product_sales"](group_by="color")["error"]
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    bought = billz["customer_purchases"]("2026-10-01")
    assert [(p["time"], p["customer"], p["phone"], p["amount"]) for p in bought["purchases"]] == [
        ("2026-10-01 14:30", "Aziz Karimov", "+998901234567", {"UZS": 64000}), ("2026-10-01 11:00", "Bobur", None, {"UZS": 15000})]
    assert fake.calls[-1]["params"]["with_customers"] == "true" and contracts.check_answer("pos", "customer_purchases", bought) == []
    assert [(c["customer"], c["receipts"], c["lines"], c["amount"]) for c in bought["customers"]] == [
        ("Aziz Karimov", 1, 1, {"UZS": 64000}), ("Bobur", 1, 1, {"UZS": 15000})]                    # totals: never summed by the AI
    assert [(s["seller"], s["amount"]) for s in bought["sellers"]] == [("Dilnoza", {"UZS": 64000}), ("?", {"UZS": 15000})]
    assert bought["total_amount"] == {"UZS": 79000}
    assert [p["customer"] for p in billz["customer_purchases"]("2026-10-01", customer="aziz")["purchases"]] == ["Aziz Karimov"]
    assert [p["product"] for p in billz["customer_purchases"]("2026-10-01", product="s1")["purchases"]] == ["Sous"]
    doc, = billz["purchase_documents"]()["documents"]
    assert doc["status"] == "partially_received" and doc["supplier"] == "Un Savdo" and doc["received"] == 40
    assert billz["product_search"]("lav")["products"][0]["price"] == 32000
    assert "not prepared in real BILLZ" in billz["create_intake_draft"]("o1", [], dry_run=True)["error"]   # no approval asked
    monkeypatch.delenv("BILLZ_SECRET_TOKEN")
    assert billz["list_branches"]()["needs"] == ["BILLZ_SECRET_TOKEN"]


def test_moysklad_real_mode_reads_stores_sales_and_stock_in_whole_units(monkeypatch):
    base = "https://api.moysklad.ru/api/remap/1.2"
    product = {"href": f"{base}/entity/product/pr1"}
    fake = FakeApi(base, {
        ("GET", "/entity/store"): {"rows": [{"id": "st1", "name": "Asosiy ombor", "address": "Toshkent"}]},
        ("GET", "/entity/currency"): {"rows": [{"isoCode": "UZS", "default": True}]},
        ("GET", "/report/sales/plotseries"): {"series": [{"date": "2026-10-01 00:00:00", "quantity": 10, "sum": 150000000}]},
        ("GET", "/report/profit/byproduct"): {"rows": [{"assortment": {"name": "Lavash", "meta": product}, "sellQuantity": 30,
                                                        "sellSum": 90000000, "profit": 30000000, "returnQuantity": 1}]},
        ("GET", "/report/stock/all"): {"rows": [{"name": "Lavash", "code": "001", "article": "L-1", "stock": 50, "reserve": 5,
                                                 "quantity": 45, "inTransit": 10, "meta": {"href": product["href"] + "?expand=supplier"}},
                                                {"name": "Sous", "stock": 12, "quantity": 12, "meta": {"href": f"{base}/entity/product/pr2"}}]},
        ("GET", "/entity/assortment"): {"rows": [{"id": "pr1", "name": "Lavash", "article": "L-1", "salePrices": [{"value": 3200000}],
                                                  "stock": 50}]},
        ("GET", "/entity/purchaseorder"): {"rows": [{"id": "po1", "name": "00012", "moment": "2026-09-28 10:00:00.000",
                                                     "sum": 500000000, "shippedSum": 250000000, "agent": {"name": "Un Savdo"},
                                                     "store": {"id": "st1"}}]},
    })
    monkeypatch.setattr(httpx, "request", fake.request)
    monkeypatch.setenv("MOYSKLAD_TOKEN", "ms-token")
    ms = load_python_tools("moysklad", "tools.py", "real", MARKET)
    sales = ms["sales_summary"]("2026-10-01", "2026-10-01")
    b, = sales["branches"]
    assert b["revenue"] == {"UZS": 1500000.0} and b["receipts"] == 10 and b["units"] == 30 and b["gross_profit"] == 300000.0
    assert contracts.check_answer("pos", "sales_summary", sales) == []
    plot = next(c for c in fake.calls if c["path"] == "/report/sales/plotseries")
    assert plot["headers"]["Authorization"] == "Bearer ms-token" and plot["params"]["filter"] == f"store={base}/entity/store/st1"
    assert plot["params"]["momentFrom"] == "2026-10-01 00:00:00" and plot["params"]["interval"] == "day"
    rows = ms["stock_levels"](query="lav")["rows"]
    assert rows[0] == {"branch_id": "st1", "branch": "Asosiy ombor", "product_id": "pr1", "product": "Lavash", "sku": "L-1",
                       "sellable": 45, "on_hand": 50, "reserved": 5, "in_transit": 10}
    assert next(c for c in fake.calls if c["path"] == "/report/stock/all")["params"]["filter"].endswith(";search=lav")
    slow = ms["slow_movers"](30)["slow_movers"]                                      # Lavash: 30 sold in 30 days, 50 days of stock
    assert [x["product"] for x in slow] == ["Sous"]                                  # Sous never sold
    assert ms["slow_movers"](30, max_sold=0)["total"] == 1 and ms["slow_movers"](30, min_on_hand=10 ** 6)["total"] == 0
    assert ms["product_search"]("lav")["products"][0]["price"] == 32000.0
    doc, = ms["purchase_documents"]()["documents"]
    assert doc["status"] == "partially_received" and doc["ordered_sum"] == 5000000.0 and doc["received_sum"] == 2500000.0
    fake.routes[("GET", "/entity/store")] = (401, {"errors": [{"error": "Ошибка аутентификации ms-token"}]})
    wrong = ms["list_branches"]()
    assert "401" in wrong["error"] and "ms-token" not in wrong["error"]              # the key never shows in an error


class FakeOdoo:
    """A tiny Odoo: JSON-RPC (/jsonrpc) and, from version 19, JSON-2 (/json/2/<model>/<method>), over a few records
    with just enough of the ORM (search_read with domains and order, read_group, fields_get)."""

    def __init__(self, version, records, fields=None, read_group=True, forbidden=(), base="https://shop.odoo.com", dbs=("shop",)):
        self.version, self.records, self.read_group, self.forbidden, self.calls = version, records, read_group, set(forbidden), []
        self.base, self.dbs = base, list(dbs)
        self.fields = {m: set(fields.get(m) if fields and m in fields else {k for r in rows for k in r}) for m, rows in records.items()}

    @staticmethod
    def _value(rec, field):
        v = rec.get(field)
        return v[0] if isinstance(v, list) and len(v) == 2 and isinstance(v[0], int) and isinstance(v[1], str) else v

    def _match(self, rec, domain):
        ops = {"=": lambda a, b: a == b, "!=": lambda a, b: a != b, "in": lambda a, b: a in b, ">": lambda a, b: a > b,
               ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, "ilike": lambda a, b: str(b).lower() in str(a).lower()}
        return all(ops[op](self._value(rec, f), v) for f, op, v in domain)

    def orm(self, model, method, kw):
        if model in self.forbidden:
            return "access", f"You are not allowed to access '{model}' records."
        if model not in self.records:
            return "missing", f"'{model}'"
        if method == "fields_get":
            return "ok", {f: {"type": "char"} for f in self.fields[model]}
        if (model, method) == ("res.users", "context_get"):
            return "ok", {"uid": 7, "lang": "uz_UZ", "tz": "Asia/Tashkent"}
        for f, _, _ in kw.get("domain") or []:
            assert f in self.fields[model], f"{model}: invalid field '{f}'"
        rows = [r for r in self.records[model] if self._match(r, kw.get("domain") or [])]
        if method == "read_group":
            if not self.read_group:
                return "error", "read_group is deprecated: use formatted_read_group"
            by, total = kw["groupby"][0], kw["fields"][0].split(":")[0]
            groups = {}
            for r in rows:
                g = groups.setdefault(self._value(r, by), {by: r[by], "__count": 0, **({total: 0.0} if total != by else {})})
                g["__count"] += 1
                if total != by:
                    g[total] += r.get(total) or 0
            return "ok", list(groups.values())
        assert method == "search_read", method
        for f in reversed([p.split()[0] for p in (kw.get("order") or "id").split(",")]):
            empty = lambda v: v is None or v is False                                           # noqa: E731
            rows.sort(key=lambda r: (empty(self._value(r, f)), "" if empty(self._value(r, f)) else self._value(r, f)),
                      reverse=f" {f} desc" in f" {kw.get('order') or ''}")
        for f in kw.get("fields") or []:
            assert f in self.fields[model], f"{model}: invalid field '{f}'"
        start = kw.get("offset") or 0
        rows = rows[start:start + kw["limit"]] if kw.get("limit") else rows[start:]
        return "ok", [{"id": r["id"], **{f: r.get(f, False) for f in kw.get("fields") or []}} for r in rows]

    def request(self, method, url, params=None, json=None, headers=None, timeout=None):
        path = url[len(self.base):]
        self.calls.append({"path": path, "json": json, "headers": dict(headers or {})})
        if path == "/jsonrpc":
            service, call, args = json["params"]["service"], json["params"]["method"], json["params"]["args"]
            if (service, call) == ("db", "list"):
                result = self.dbs
            elif (service, call) == ("common", "version"):
                result = {"server_version": f"{self.version}.0", "server_version_info": [self.version, 0, 0, "final", 0, ""]}
            elif (service, call) == ("common", "authenticate"):
                result = 7 if args[1:3] == ["ai@shop.uz", "odoo-key"] and args[0] == "shop" else False
            else:
                db, uid, key, model, orm_method, positional, kw = args
                assert (db, uid, key, positional) == ("shop", 7, "odoo-key", [])
                status, result = self.orm(model, orm_method, kw)
                if status != "ok":
                    name = {"access": "odoo.exceptions.AccessError", "missing": "builtins.KeyError"}.get(status, "builtins.ValueError")
                    return httpx.Response(200, json={"jsonrpc": "2.0", "id": json["id"], "error": {
                        "code": 200, "message": "Odoo Server Error", "data": {"name": name, "message": f"{result}\nodoo-key"}}})
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": json["id"], "result": result})
        assert path.startswith("/json/2/") and self.version >= 19, path
        if headers.get("Authorization") != "bearer odoo-key" or headers.get("X-Odoo-Database") not in (None, "shop"):
            return httpx.Response(401, json={"name": "werkzeug.exceptions.Unauthorized", "message": "Invalid apikey"})
        _, _, _, model, orm_method = path.split("/")
        status, result = self.orm(model, orm_method, json)
        code = {"ok": 200, "access": 403, "missing": 404}.get(status, 422)
        return httpx.Response(code, json=result if status == "ok" else {"name": "odoo.exceptions.UserError", "message": result})


def _odoo_books():
    def line(id, move, day, account, debit=0, credit=0, partner=False, name=False, state="posted", currency=None):
        return {"id": id, "move_id": [move, f"MOVE/{move}"], "date": day, "account_id": [account, f"acc {account}"],
                "debit": debit, "credit": credit, "balance": debit - credit, "amount_currency": currency if currency is not None else debit - credit,
                "partner_id": partner, "name": name, "ref": False, "parent_state": state}
    return {
        "res.users": [{"id": 7, "login": "ai@shop.uz", "company_id": [1, "Turkish Baby"]}],
        "res.company": [{"id": 1, "currency_id": [30, "UZS"]}],
        "account.account": [
            {"id": 10, "code": "400000", "name": "Savdo tushumi", "account_type": "income"},
            {"id": 11, "code": "500000", "name": "Tannarx", "account_type": "expense_direct_cost"},
            {"id": 12, "code": "620000", "name": "Ijara", "account_type": "expense"},
            {"id": 13, "code": "630000", "name": "Transport", "account_type": "expense"},
            {"id": 14, "code": "130000", "name": "Tovarlar", "account_type": "asset_current"},
            {"id": 20, "code": "101100", "name": "Kassa", "account_type": "asset_cash"},
            {"id": 21, "code": "101200", "name": "Bank UZS", "account_type": "asset_cash"},
            {"id": 22, "code": "101300", "name": "Bank USD", "account_type": "asset_cash"}],
        "account.journal": [
            {"id": 1, "name": "Kassa", "type": "cash", "sequence": 1, "currency_id": False, "default_account_id": [20, "101100 Kassa"],
             "bank_account_id": False, "bank_id": False},
            {"id": 2, "name": "Bank", "type": "bank", "sequence": 2, "currency_id": False, "default_account_id": [21, "101200 Bank UZS"],
             "bank_account_id": [5, "2020 8000 1234 5678 1234"], "bank_id": [3, "Kapitalbank"]},
            {"id": 3, "name": "Bank USD", "type": "bank", "sequence": 3, "currency_id": [2, "USD"], "default_account_id": [22, "101300 Bank USD"],
             "bank_account_id": [6, "20208840000000000917"], "bank_id": [3, "Kapitalbank"]},
            {"id": 4, "name": "Savdo", "type": "sale", "sequence": 4, "currency_id": False, "default_account_id": [10, "400000"],
             "bank_account_id": False, "bank_id": False}],
        "account.move.line": [
            line(1, 99, "2026-09-20", 20, debit=300000, name="Boshlang'ich qoldiq"),
            line(2, 99, "2026-09-20", 14, credit=300000),
            line(3, 100, "2026-10-05", 20, debit=1500000, partner=[40, "Payme"], name="Savdo tushumi 05.10"),
            line(4, 100, "2026-10-05", 10, credit=1500000),
            line(5, 101, "2026-10-06", 12, debit=6000000, name="Do'kon ijarasi, oktyabr"),
            line(6, 101, "2026-10-06", 21, credit=6000000, partner=[41, "Demo Ijara MChJ"], name="Do'kon ijarasi, oktyabr"),
            line(7, 102, "2026-10-07", 11, debit=800000),
            line(8, 102, "2026-10-07", 13, debit=200000, name="Taksi"),
            line(9, 102, "2026-10-07", 14, credit=800000),
            line(10, 102, "2026-10-07", 20, credit=200000, name="Taksi"),
            line(11, 103, "2026-10-08", 12, debit=999, state="draft"),
            line(12, 103, "2026-10-08", 20, credit=999, state="draft"),
            line(13, 104, "2026-10-08", 22, debit=12850000, currency=1000, partner=[42, "Demo Export"], name="Eksport to'lovi"),
            line(14, 104, "2026-10-08", 10, credit=12850000)],
    }


def test_odoo_17_books_cash_and_bank_over_json_rpc(monkeypatch):
    fake = FakeOdoo(17, _odoo_books())
    monkeypatch.setattr(httpx, "request", fake.request)
    for k, v in {"ODOO_URL": fake.base + "/", "ODOO_LOGIN": "ai@shop.uz", "ODOO_API_KEY": "odoo-key"}.items():
        monkeypatch.setenv(k, v)                                          # no ODOO_DB: shop.odoo.com is the database "shop"
    odoo = load_python_tools("odoo", "tools.py", "real", MARKET)
    pnl = odoo["profit_and_loss"]("2026-10")
    assert (pnl["revenue"], pnl["cost_of_sales"], pnl["net_profit"], pnl["currency"]) == (14350000, 800000, 7350000, "UZS")
    assert pnl["expenses"] == [{"category": "Ijara", "amount": 6000000}, {"category": "Transport", "amount": 200000}]   # the draft is left out
    assert contracts.check_answer("accounting", "profit_and_loss", pnl) == []
    assert [c["json"]["params"]["method"] for c in fake.calls[:2]] == ["version", "authenticate"]          # Odoo 17: JSON-RPC
    journal = odoo["journal_export"]("2026-10-07")
    assert journal["entries"] == [
        {"date": "2026-10-07", "debit": "500000", "credit": "130000, 101100", "amount": 800000, "currency": "UZS", "description": "MOVE/102"},
        {"date": "2026-10-07", "debit": "630000", "credit": "130000, 101100", "amount": 200000, "currency": "UZS", "description": "MOVE/102: Taksi"}]
    assert contracts.check_answer("accounting", "journal_export", odoo["journal_export"]("2026-10")) == []
    bal = odoo["balances"]()
    assert [(a["account"], a["bank"], a["currency"], a["balance"], a["kind"]) for a in bal["accounts"]] == [
        ("Kassa", None, "UZS", 1600000, "cash"), ("2020 8000 **** 1234", "Kapitalbank", "UZS", -6000000, "bank"),
        ("2020 8840 **** 0917", "Kapitalbank", "USD", 1000, "bank")]                                    # the USD journal in dollars
    assert contracts.check_answer("bank", "balances", bal) == []
    moves = odoo["transactions"]("2026-10-01", "2026-10-31")
    assert [(t["date"], t["amount"], t["currency"], t["direction"], t["counterparty"], t["purpose"], t["account"]) for t in moves["transactions"]] == [
        ("2026-10-08", 1000, "USD", "in", "Demo Export", "Eksport to'lovi", "Bank USD"),
        ("2026-10-07", 200000, "UZS", "out", None, "Taksi", "Kassa"),
        ("2026-10-06", 6000000, "UZS", "out", "Demo Ijara MChJ", "Do'kon ijarasi, oktyabr", "Bank"),
        ("2026-10-05", 1500000, "UZS", "in", "Payme", "Savdo tushumi 05.10", "Kassa")]
    assert contracts.check_answer("bank", "transactions", moves) == []
    assert [t["amount"] for t in odoo["transactions"]("2026-10-01", "2026-10-31", "out")["transactions"]] == [200000, 6000000]
    no_app = odoo["expenses"]("2026-10")                                                    # no Expenses app installed
    assert no_app["unavailable"] is True and "Expenses" in no_app["error"]
    assert odoo["list_objects"]()["unavailable"] is True                                    # no Project app either
    assert "period must be" in odoo["profit_and_loss"]("October")["error"]
    fake.forbidden.add("account.journal")
    refused = odoo["balances"]()
    assert "ai@shop.uz may not read this" in refused["needs_access"] and "odoo-key" not in refused["needs_access"]
    monkeypatch.setenv("ODOO_API_KEY", "wrong")
    wrong = load_python_tools("odoo", "tools.py", "real", MARKET)["balances"]()
    assert "refused the login" in wrong["error"] and "wrong" not in wrong["error"]
    monkeypatch.setenv("ODOO_API_KEY", "odoo-key")
    monkeypatch.delenv("ODOO_LOGIN")                                      # Odoo 17 signs in with a login as well as the key
    assert "fill in ODOO_LOGIN" in load_python_tools("odoo", "tools.py", "real", MARKET)["balances"]()["error"]
    monkeypatch.delenv("ODOO_API_KEY")
    assert load_python_tools("odoo", "tools.py", "real", MARKET)["balances"]()["needs"] == ["ODOO_API_KEY"]


def test_odoo_15_has_no_cost_of_sales_of_its_own(monkeypatch):
    books = _odoo_books()
    group = {"income": "income", "expense_direct_cost": "expense", "expense": "expense"}
    for a in books["account.account"]:
        a["internal_group"] = group.get(a.pop("account_type"), "asset")
    fake = FakeOdoo(15, books, base="https://erp.shop.uz")                 # its own server: the database it lists is used
    monkeypatch.setattr(httpx, "request", fake.request)
    for k, v in {"ODOO_URL": fake.base, "ODOO_LOGIN": "ai@shop.uz", "ODOO_API_KEY": "odoo-key"}.items():
        monkeypatch.setenv(k, v)
    pnl = load_python_tools("odoo", "tools.py", "real", MARKET)["profit_and_loss"]("2026-10")
    assert pnl["cost_of_sales"] is None and pnl["net_profit"] == 7350000
    assert pnl["expenses"][0] == {"category": "Ijara", "amount": 6000000} and len(pnl["expenses"]) == 3   # Tannarx is an expense here
    fake.dbs.append("shop_test")                                          # two databases: which one is not guessed
    assert "fill in ODOO_DB" in load_python_tools("odoo", "tools.py", "real", MARKET)["profit_and_loss"]("2026-10")["error"]
    monkeypatch.setenv("ODOO_DB", "shop")
    assert load_python_tools("odoo", "tools.py", "real", MARKET)["profit_and_loss"]("2026-10")["net_profit"] == 7350000


def test_odoo_19_expenses_and_projects_over_json2_without_read_group(monkeypatch):
    books = _odoo_books()
    books["hr.expense"] = [
        {"id": 1, "date": "2026-10-03", "name": "Taksi, tovar olib kelish", "product_id": [9, "Transport"], "employee_id": [5, "Kamila"],
         "state": "approved", "total_amount": 85000, "total_amount_currency": 85000},
        {"id": 2, "date": "2026-10-04", "name": "Shaxsiy", "product_id": [9, "Transport"], "employee_id": [5, "Kamila"],
         "state": "refused", "total_amount": 50000, "total_amount_currency": 50000},
        {"id": 3, "date": "2026-10-09", "name": "Tozalash vositalari", "product_id": [8, "Xo'jalik"], "employee_id": False,
         "state": "posted", "total_amount": 120000, "total_amount_currency": 120000}]
    books["project.project"] = [
        {"id": 1, "name": "Yangi filial ta'miri", "partner_id": False, "date": "2020-01-31", "stage_id": [2, "Ta'mirlash"], "last_update_status": "at_risk"},
        {"id": 2, "name": "Eski ombor", "partner_id": False, "date": False, "stage_id": False, "last_update_status": "done"}]
    books["project.task"] = [
        {"id": 1, "project_id": [1, "Yangi filial ta'miri"], "name": "Elektr", "stage_id": [5, "Done"], "state": "1_done", "date_deadline": "2026-10-01", "user_ids": [7]},
        {"id": 2, "project_id": [1, "Yangi filial ta'miri"], "name": "Vitrina", "stage_id": [4, "In progress"], "state": "01_in_progress", "date_deadline": False, "user_ids": []},
        {"id": 3, "project_id": [2, "Eski ombor"], "name": "Ko'chirish", "stage_id": [5, "Done"], "state": "1_done", "date_deadline": False, "user_ids": []}]
    books["res.users"][0]["name"] = "AI xodim"
    fake = FakeOdoo(19, books, read_group=False)
    monkeypatch.setattr(httpx, "request", fake.request)
    monkeypatch.setenv("ODOO_URL", fake.base)
    monkeypatch.setenv("ODOO_API_KEY", "odoo-key")                         # Odoo 19: the address and the key are enough
    odoo = load_python_tools("odoo", "tools.py", "real", MARKET)
    spent = odoo["expenses"]("2026-10")
    assert [(e["date"], e["category"], e["amount"], e["employee"], e["status"]) for e in spent["expenses"]] == [
        ("2026-10-09", "Xo'jalik", 120000, None, "posted"), ("2026-10-03", "Transport", 85000, "Kamila", "approved")]   # not the refused one
    assert spent["total"] == 205000 and contracts.check_answer("accounting", "expenses", spent) == []
    assert [e["amount"] for e in odoo["expenses"]("2026-10", category="transport")["expenses"]] == [85000]
    assert all(c["path"] != "/jsonrpc" for c in fake.calls[1:])                              # Odoo 19: JSON-2 after the version
    assert fake.calls[1]["headers"]["Authorization"] == "bearer odoo-key" and fake.calls[1]["headers"]["X-Odoo-Database"] == "shop"
    assert spent["currency"] == "UZS"                                     # the key's user's company, found without a login
    assert odoo["profit_and_loss"]("2026-10")["net_profit"] == 7350000                       # added up here: no read_group
    assert odoo["balances"]()["accounts"][0]["balance"] == 1600000
    projects = odoo["list_objects"]()["objects"]
    assert projects == [{"id": "1", "name": "Yangi filial ta'miri", "stage": "Ta'mirlash", "customer": None, "due": "2020-01-31",
                         "progress_pct": 50, "overdue": True}]                                  # the done project is not open
    assert contracts.check_answer("erp", "list_objects", odoo["list_objects"]()) == []
    one = odoo["get_object"]("1")
    assert one["tasks"] == [{"name": "Elektr", "status": "Done", "due": "2026-10-01", "owner": "AI xodim"},
                            {"name": "Vitrina", "status": "In progress", "due": None, "owner": None}]
    assert contracts.check_answer("erp", "get_object", one) == []
    assert odoo["get_object"]("demo-obj-7")["unavailable"] is True                           # check's sample id is not in Odoo
    own = FakeOdoo(19, books, base="https://erp.shop.uz")                  # its own server with one database: no header
    monkeypatch.setattr(httpx, "request", own.request)
    monkeypatch.setenv("ODOO_URL", own.base)
    assert load_python_tools("odoo", "tools.py", "real", MARKET)["balances"]()["accounts"][0]["balance"] == 1600000
    assert all("X-Odoo-Database" not in c["headers"] for c in own.calls if c["path"].startswith("/json/2/"))
    monkeypatch.setenv("ODOO_API_KEY", "wrong")
    wrong = load_python_tools("odoo", "tools.py", "real", MARKET)["expenses"]("2026-10")
    assert "refused the API key" in wrong["error"]


def test_every_change_can_be_previewed_before_anyone_approves_it():
    """The engine never runs a write tool on an agent's word: it asks for a dry run first, so each one must take it."""
    cat = load_catalog(MARKET)
    previewed = []
    for conn in cat.connectors.values():
        if "mock" not in conn.modes or conn.transport != "python":
            continue
        impl = load_python_tools(conn.id, conn.entry, "mock", MARKET, base=MARKET / "packages" / conn.package if conn.package else None)
        for tool in conn.tools:
            if not tool.write:
                continue
            assert tool.preview, f"{conn.id}:{tool.name} changes data but has no preview"
            spec = contracts.tool(next(c for c in conn.capabilities if contracts.tool(c, tool.name)), tool.name)
            args = {k: (v if not isinstance(v, dict) else v) for k, v in (spec.demo or {}).items() if k in (tool.input_schema.get("properties") or {})}
            for k in tool.input_schema.get("required", []):
                args.setdefault(k, {"string": "demo", "number": 5, "integer": 5, "array": []}.get(tool.input_schema["properties"][k].get("type"), "demo"))
            answer = impl[tool.name](**args, dry_run=True)
            assert answer.get("preview") or answer.get("error"), f"{conn.id}:{tool.name} → {answer}"
            previewed.append(f"{conn.id}:{tool.name}")
    assert {"higgsfield:generate_video", "inspections:record_defect", "instagram:publish_post", "meta-ads:create_campaign"} <= set(previewed)


def test_every_agent_plans_with_every_system_on_demo():
    """A switched-off capability hides a tool name no system offers: turn every department, agent and system on (demo)."""
    cat = load_catalog(MARKET)
    departments = {d.id: {"enabled": True, "agents": {a.id: True for a in d.agents}} for d in cat.departments.values()}
    connectors = {cap: {"use": next(c for c in cat.connectors_for(cap) if "mock" in c.modes).id, "mode": "mock"}
                  for cap in cat.capabilities}
    for pack in sorted(cat.packs):
        plan = resolve(cat, CompanyConfig(company={"id": "all-demo", "name": "All on demo", "industry_pack": pack,
                                                   "locations": ["A"], "categories": ["B"]},
                                          departments=departments, connectors=connectors))
        assert plan.errors == [], (pack, plan.errors)
        assert set(plan.connectors) >= set(cat.capabilities) and len(plan.agents) >= 90
        asked = {t for ra in plan.agents.values() for t in ra.tools}
        assert {"bank:transactions", "legal:search_law", "inspection:record_defect", "erp:get_object"} <= asked
