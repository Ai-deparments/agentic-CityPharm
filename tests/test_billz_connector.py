"""The BILLZ connector (mock mode, ported from retail-taminot) keeps its edge cases."""

from pathlib import Path

import pytest

from agentco.runtime.connectors import load_python_tools

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def billz():
    return load_python_tools("billz", "tools.py", "mock", ROOT / "marketplace")


def test_branches_and_sales(billz):
    assert [b["id"] for b in billz["list_branches"]()["branches"]] == ["br-chl", "br-yun"]
    today = billz["sales_summary"]()
    assert len(today["branches"]) == 2 and all("revenue" in b for b in today["branches"])


def test_unknown_stock_bucket_is_null_not_zero(billz):
    rows = billz["stock_levels"](branch_id="br-chl", query="manfrotto")["rows"]
    assert rows and rows[0]["sellable"] is None


def test_transfer_is_not_a_purchase(billz):
    docs = billz["purchase_documents"]()["documents"]
    assert any(d["type"] == "transfer" for d in docs) and any(d["status"] == "partially_received" for d in docs)


def test_intake_draft_writes_nothing(billz):
    assert billz["create_intake_draft"]("DOC-PO-0931", [])["written"] is False
    assert "Unknown document" in billz["create_intake_draft"]("NOPE", [])["error"]     # a refusal the agent reads
    assert billz["create_intake_draft"]("DOC-PO-0931", [], dry_run=True)["preview"].startswith("Prepare an intake draft")


def test_bad_input(billz):
    with pytest.raises(ValueError):
        billz["sales_summary"](branch_id="br-xxx")
    with pytest.raises(ValueError):
        billz["sales_summary"](date_from="2026-09-10", date_to="2026-09-01")


def test_today_is_the_companys_day_never_utc(monkeypatch):
    """At 01:30 in Tashkent it is still the day before in UTC. "Today", "yesterday" and the dates a connector sends are
    the company's (company.yaml `company.timezone`), and so are the times it reports."""
    import importlib.util
    from datetime import date, datetime, timezone
    from pathlib import Path
    import agentco.runtime.clock as clock

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            moment = datetime(2026, 10, 11, 20, 30, tzinfo=timezone.utc)          # 01:30 on the 12th in Tashkent
            return moment.astimezone(tz) if tz else moment.replace(tzinfo=None)
    monkeypatch.setattr(clock, "datetime", Frozen)
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    assert clock.company_date() == date(2026, 10, 12) and clock.company_stamp() == "2026-10-12T01:30:00+05:00"
    market = Path(__file__).resolve().parents[1] / "marketplace" / "connectors"
    for name in ("billz", "moysklad", "meta-ads", "odoo"):
        spec = importlib.util.spec_from_file_location(f"tz_check_{name.replace('-', '_')}", market / name / "tools.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        assert module._today() == date(2026, 10, 12), name
