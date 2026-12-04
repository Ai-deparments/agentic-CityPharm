"""Old figures are said out loud (docs/integrations.md → Contracts): a system's answer whose `as_of` is older than its
capability's freshness (the contract's `fresh_hours`, else 24 hours) reaches the model with a note to say how old it
is. The numbers never change; a demo answer or a refusal gets no note. The spreadsheets connector dates its answers by
the file's last save."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime

from agentco import contracts
from agentco.catalog import load_catalog
from agentco.runtime.engine import as_of_moment
from agentco.runtime.llm import ScriptedLLM
from test_attendance_checkin import now  # noqa: F401 (a fixture)
from test_permissions import MARKET
from test_permissions import company as make_company
from test_sheets import company as sheets_company  # noqa: F401 (a fixture)
from test_sheets import connector, mapped

ROWS = [{"branch_id": "chilonzor", "product": "Lavash", "product_id": "LV-1", "sellable": 120, "reserved": 0,
         "in_transit": None}]


def read(engine, as_of, cap="stock", tool="stock_levels", **extra):
    """What the model reads when its tool answers with this `as_of`."""
    answer = {"as_of": as_of, "rows": ROWS, **extra} if as_of is not None else {"rows": ROWS, **extra}
    engine.connector_tools[cap][tool] = lambda **kw: answer
    engine.llm = ScriptedLLM([{"tool": f"{cap}:{tool}", "input": {}}, "Javob."])
    engine.run("taminot.head", "Qoldiq qancha?")
    results = [b["content"] for m in engine.llm.calls[-1]["messages"] if m["role"] == "user"
               and isinstance(m["content"], list) for b in m["content"] if b.get("type") == "tool_result"]
    return json.loads(results[0])


def test_the_contracts_say_how_fresh_their_figures_must_be():
    cat = load_catalog(MARKET)
    assert cat.capabilities["stock"].fresh_hours == 4 and cat.capabilities["bank"].fresh_hours == 4
    assert cat.capabilities["pos"].fresh_hours is None                         # the default: a day


def test_old_figures_come_with_a_note_to_say_so_and_the_numbers_stay(tmp_path, now):
    now(datetime(2026, 10, 15, 11, 0))
    api, engine, plan = make_company(tmp_path)
    assert plan.connectors["stock"].fresh_hours == 4 and engine.org["connectors"]["stock"]["fresh_hours"] == 4
    old = read(engine, "2026-10-13T09:00:00+05:00")
    assert old["rows"] == ROWS and old["as_of"] == "2026-10-13T09:00:00+05:00"     # the figures as the system gave them
    assert old["stale"] == ("These figures are from 13.10.2026 09:00 (the company's time), 2 days old: "
                            "say so in your answer.")
    assert "stale" not in read(engine, "2026-10-15T09:30:00+05:00")                 # 1.5 hours: fresh enough for stock
    utc = read(engine, "2026-10-15T00:00:00Z")                                      # 05:00 in Tashkent: 6 hours
    assert "from 15.10.2026 05:00 (the company's time), 6 hours old" in utc["stale"]
    assert "from 14.10.2026 (the company's time)" in read(engine, "2026-10-14")["stale"]   # a day: its end
    assert "stale" not in read(engine, "2026-10-15")                                 # today's
    assert "stale" not in read(engine, "2026-10-01T09:00:00+05:00", demo=True)      # demo data: never
    assert "stale" not in read(engine, None)                                         # nothing to judge by
    assert "stale" not in read(engine, "kecha")                                      # not a date: left alone
    assert "stale" not in read(engine, "2026-10-14T12:00:00+05:00", cap="pos", tool="sales_summary")   # 23 h of 24
    assert "stale" in read(engine, "2026-10-14T10:00:00+05:00", cap="pos", tool="sales_summary")


def test_as_of_is_read_in_every_way_systems_write_it(now):
    now(datetime(2026, 10, 15, 11, 0))
    os.environ.setdefault("COMPANY_TIMEZONE", "Asia/Tashkent")
    assert as_of_moment("2026-10-15 10:00") == (datetime(2026, 10, 15, 10, 0), False)   # the company's own time
    assert as_of_moment("2026-10-15T05:00:00.123+00:00")[0] == datetime(2026, 10, 15, 10, 0, 0, 123000)
    assert as_of_moment("2026-10-14") == (datetime(2026, 10, 14, 23, 59, 59), True)
    assert as_of_moment("31.02.2026") is None and as_of_moment("") is None and as_of_moment(None) is None


def test_the_spreadsheets_date_their_answers_by_the_files_last_save(sheets_company):
    tables = {"sales": mapped(sheets_company, "sales", "savdo.xlsx"), "stock": mapped(sheets_company, "stock", "qoldiq.csv"),
              "purchases": mapped(sheets_company, "purchases", "xaridlar.csv")}
    saved = time.mktime((2026, 10, 12, 18, 30, 0, 0, 0, -1))
    for name in ("savdo.xlsx", "qoldiq.csv", "xaridlar.csv"):
        os.utime(sheets_company / "sheets" / name, (saved, saved))
    tools = connector(tables)
    stock = tools["stock_levels"]()
    assert contracts.check_answer("stock", "stock_levels", stock) == []
    expected = stock["source"]["updated"]
    assert stock["as_of"] == expected and expected.startswith("2026-10-1")
    for name, args in (("sales_summary", ("2026-10-01", "2026-10-02")), ("slow_movers", ()), ("purchase_documents", ()),
                       ("product_search", ("lav",))):
        answer = tools[name](*args)
        assert answer["as_of"] == answer["source"]["updated"], name
    assert "as_of" not in tools["list_branches"]()                                  # no figures in it
