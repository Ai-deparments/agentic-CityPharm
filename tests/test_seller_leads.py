"""A customer who wants to buy is a lead at once in a chat (the owner, 2026-11-20): saved without a phone (the chat is
how to reach them), filled in when they give one, with what they asked and the sum worked out with them; the lead goes
on the Leads sheet, as a row of the company's Google Sheet (seller-desk/gsheet.py, Google's API with the company's
service account, faked here) and to the managers through the company's bot, with the row's and the chat's links."""

from __future__ import annotations

import base64
import importlib.util
import json
import threading
import time
from pathlib import Path

import httpx
import pytest

from agentco.apps.seller.desk import Desk, serving
from agentco.apps.seller.models import SellerChannel, SellerCustomer, SellerOrder
from agentco.runtime.llm import ScriptedLLM
from test_seller_desk import ENV, NOW, Sent, company, db, tg_message, wait_answered

ROOT = Path(__file__).resolve().parent.parent
AENV = {**ENV, "TELEGRAM_ACCOUNT_SECRET": "account-secret-0123456789"}
ROW_URL = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit#gid=77&range=A5"


def gsheet_module():
    spec = importlib.util.spec_from_file_location("gsheet_under_test", ROOT / "marketplace/packages/seller-desk/gsheet.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeSheet:
    """The provider's GSHEET, faked: the rows it was given."""

    class SheetError(RuntimeError):
        pass

    def __init__(self):
        self.rows = []

    def has_key(self, env):
        return bool(env.get("GOOGLE_SHEETS_KEY") or env.get("GOOGLE_SERVICE_ACCOUNT_JSON"))

    def append(self, env, spreadsheet, tab, row):
        self.rows.append((spreadsheet, tab, row))
        return ROW_URL


def settled():
    """The lead's announcement runs in its own thread: wait for it."""
    for _ in range(200):
        if not [t for t in threading.enumerate() if t.name == "seller-lead"]:
            return
        time.sleep(0.02)
    raise AssertionError("the lead was never announced")


def with_desk(tmp_path, monkeypatch, replies):
    api, engine, llm = company(tmp_path, replies)
    Sent(monkeypatch)
    sent = []
    monkeypatch.setattr("agentco.apps.seller.channels.tga_send",
                        lambda env, chat, text: sent.append(text) or [f"tga:{chat}:{len(sent)}"])
    monkeypatch.setattr("agentco.apps.seller.channels.tga_typing", lambda env, chat: None)
    db(engine.store, SellerChannel, "set_ai", "tga", True, "Begzod", NOW)
    app = engine.hub.apps["seller-desk"]
    app.config["sheet"] = {"spreadsheet": "demo_lidlar", "tab": "lidlar"}
    sheet = FakeSheet()
    engine.hub.tools["seller-desk"]["save_lead"].__globals__["GSHEET"] = sheet
    posted = []
    engine.hub.senders["main"] = lambda chat, text, rows: posted.append((chat, text))
    monkeypatch.setenv("GOOGLE_SHEETS_KEY", "{}")
    return api, engine, llm, Desk(engine, api, AENV), sheet, posted, sent


def test_a_buyer_in_the_account_chat_is_a_lead_at_once_then_filled_in_with_the_phone(tmp_path, monkeypatch):
    api, engine, llm, d, sheet, posted, sent = with_desk(tmp_path, monkeypatch, [
        {"tool": "seller-desk:save_lead", "input": {"interest": "Harfli vyveska «NON», 40 sm", "asked": "narxi, muddati",
                                                    "amount": "1 040 000 so'm"}},
        "Taxminan narxi mana shu bo'ladi: 1 040 000 so'm. Aniq narxni menejerning o'zi aytadi. Raqamingizni qoldirasizmi?",
        {"tool": "seller-desk:save_lead", "input": {"phone": "+998 90 123 45 67", "customer_name": "Aziz Karimov"}},
        "Rahmat! Menejer qo'ng'iroq qiladi."])
    d.account({"message": tg_message("40 sm li NON harflari olmoqchiman, qancha bo'ladi?", chat=77)})
    c = db(engine.store, SellerCustomer, "touch", "tga", "77", NOW)
    wait_answered(d, c["id"])
    settled()
    leads = db(engine.store, SellerOrder, "of_customer", c["id"])
    assert len(leads) == 1 and leads[0]["phone"] == "" and leads[0]["amount"] == 1040000
    assert leads[0]["asked"] == "narxi, muddati" and leads[0]["sheet_url"] == ROW_URL
    spreadsheet, tab, row = sheet.rows[0]
    assert (spreadsheet, tab) == ("demo_lidlar", "lidlar")
    assert row[1:9] == ["Telegram akkaunt", "@aziz_t", "Aziz", "", "Harfli vyveska «NON», 40 sm", "narxi, muddati",
                        1040000, "https://t.me/aziz_t"] and row[9] == leads[0]["id"]
    chat, text = posted[0]
    assert chat == "owner" and f"Yangi lid #{leads[0]['id']}" in text and "Aziz @aziz_t" in text
    assert "💰 Hisob-kitob: 1 040 000 so'm" in text and "Nima so'radi: narxi, muddati" in text
    assert f"[Jadvalda ko'rish]({ROW_URL})" in text and "[Suhbatga o'tish](https://t.me/aziz_t)" in text
    assert sent[-1].startswith("Taxminan narxi")
    d.account({"message": tg_message("+998 90 123 45 67, Aziz Karimov", chat=77, mid=2)})
    wait_answered(d, c["id"])
    settled()
    leads = db(engine.store, SellerOrder, "of_customer", c["id"])
    assert len(leads) == 1 and leads[0]["phone"] == "+998 90 123 45 67" and leads[0]["name"] == "Aziz Karimov"
    assert leads[0]["amount"] == 1040000 and len(posted) == 1 and len(sheet.rows) == 1     # the same lead, told once


def test_a_lead_is_kept_and_told_even_when_the_sheet_fails(tmp_path, monkeypatch):
    api, engine, llm, d, sheet, posted, _ = with_desk(tmp_path, monkeypatch, [
        {"tool": "seller-desk:save_lead", "input": {"interest": "Lightbox"}}, "Yaxshi!"])

    def broken(*a, **k):
        raise FakeSheet.SheetError("the spreadsheet is not shared with the service account")
    sheet.append = broken
    d.account({"message": tg_message("Lightbox kerak", chat=78)})
    c = db(engine.store, SellerCustomer, "touch", "tga", "78", NOW)
    wait_answered(d, c["id"])
    settled()
    lead = db(engine.store, SellerOrder, "of_customer", c["id"])[0]
    assert lead["sheet_url"] == "" and "[Jadvalda ko'rish]" not in posted[0][1] and "Lightbox" in posted[0][1]
    assert any(r["kind"] == "lead_sheet_failed" for r in engine.store.audit_rows(20))


def test_a_lead_the_sheet_missed_reaches_it_once_the_google_key_is_there(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    api, engine, _ = company(tmp_path, [])
    store = engine.store
    app = engine.hub.apps["seller-desk"]
    app.config["sheet"] = {"spreadsheet": "faza_marketing", "tab": "lidlar"}
    copy = next(fn for pid, _, fn in engine.hub.schedules if pid == "seller-desk" and fn.__name__ == "leads_to_sheet")
    sheet = FakeSheet()
    monkeypatch.setitem(copy.__globals__, "GSHEET", sheet)
    monkeypatch.delenv("GOOGLE_SHEETS_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_SERVICE_ACCOUNT_JSON", raising=False)
    c = db(store, SellerCustomer, "touch", "tg", "42", NOW, name="Aziz", username="aziz_t")
    real_now = datetime.now(timezone.utc)
    old = db(store, SellerOrder, "add", c["id"], "lead", "Harfli vyveska", real_now - timedelta(minutes=30), asked="narxi")
    fresh = db(store, SellerOrder, "add", c["id"], "lead", "Lightbox", real_now)             # its own announcement's
    long_ago = db(store, SellerOrder, "add", c["id"], "lead", "Eski", real_now - timedelta(days=40))
    assert copy() == 0 and not sheet.rows                                       # no Google key yet: nothing asked
    monkeypatch.setenv("GOOGLE_SHEETS_KEY", "{}")
    assert copy() == 1 and sheet.rows[0][:2] == ("faza_marketing", "lidlar") and sheet.rows[0][2][9] == old
    assert db(store, SellerOrder, "lead_row", old)["sheet_url"] == ROW_URL
    assert db(store, SellerOrder, "lead_row", fresh)["sheet_url"] == "" and long_ago not in [r[2][9] for r in sheet.rows]
    assert copy() == 0 and len(sheet.rows) == 1                                 # once
    monkeypatch.delenv("GOOGLE_SHEETS_KEY")                                      # a key saved on Connections after the
    (app.company_dir / ".env").write_text('GOOGLE_SERVICE_ACCOUNT_JSON={}' + chr(10), encoding="utf-8")   # start: read
    with store.using():                                                         # from the .env, no restart
        store.manager(SellerOrder).filter(id=old).update(sheet_url="")
    assert copy() == 1 and len(sheet.rows) == 2


def test_a_phone_the_customer_writes_is_always_on_a_lead_even_when_the_seller_forgets(tmp_path, monkeypatch):
    api, engine, llm, d, sheet, posted, sent = with_desk(tmp_path, monkeypatch, [
        "Lightbox bor, narxi 1 500 000 so'm.",                                 # a sum is never taken for a phone
        "Rahmat! Menejer qo'ng'iroq qiladi.",                                   # the seller forgets save_lead
        {"tool": "seller-desk:save_lead", "input": {"interest": "Harfli vyveska", "asked": "narxi"}},
        "Raqamingizni qoldirasizmi?",
        "Rahmat!"])
    d.account({"message": tg_message("Lightbox narxi qancha? 1 500 000 so'mmi?", chat=81)})
    c = db(engine.store, SellerCustomer, "touch", "tga", "81", NOW)
    wait_answered(d, c["id"])
    assert db(engine.store, SellerOrder, "of_customer", c["id"]) == []
    d.account({"message": tg_message("Mayli olaman, raqamim +998 90 123 45 67", chat=81, mid=2)})
    wait_answered(d, c["id"])
    settled()
    leads = db(engine.store, SellerOrder, "of_customer", c["id"])
    assert len(leads) == 1 and leads[0]["phone"] == "+998 90 123 45 67"
    assert "Mayli olaman, raqamim" in leads[0]["summary"] and "+998" not in leads[0]["summary"]
    assert len(sheet.rows) == 1 and "Yangi lid" in posted[0][1]                # a lead like any other: sheet, message
    d.account({"message": tg_message("Harfli vyveska olmoqchiman", chat=82)})   # wanting to buy: a lead at once
    c2 = db(engine.store, SellerCustomer, "touch", "tga", "82", NOW)
    wait_answered(d, c2["id"])
    settled()
    d.account({"message": tg_message("93 555 44 33", chat=82, mid=2)})          # the phone fills the same lead
    wait_answered(d, c2["id"])
    settled()
    leads = db(engine.store, SellerOrder, "of_customer", c2["id"])
    assert len(leads) == 1 and leads[0]["summary"] == "Harfli vyveska" and leads[0]["phone"] == "93 555 44 33"
    db(engine.store, SellerChannel, "set_ai", "tga", False, "Begzod", NOW)       # the AI off: a phone is a lead all the same
    d.account({"message": tg_message("Raqamim (91) 222-33-44", chat=83)})
    c3 = db(engine.store, SellerCustomer, "touch", "tga", "83", NOW)
    wait_answered(d, c3["id"])
    settled()
    assert db(engine.store, SellerOrder, "of_customer", c3["id"])[0]["phone"] == "(91) 222-33-44"
    d.account({"message": tg_message("[rasm: «Do'kon peshtaxtasi, +998 71 200 00 00»]", chat=84)})
    c4 = db(engine.store, SellerCustomer, "touch", "tga", "84", NOW)
    wait_answered(d, c4["id"])
    assert db(engine.store, SellerOrder, "of_customer", c4["id"]) == []         # what a picture shows is not their phone


def test_new_leads_go_to_the_account_chosen_on_the_page(tmp_path, monkeypatch):
    from agentco.apps.seller import desk as desk_mod
    from agentco.apps.seller.models import SellerSetting
    api, engine, llm, d, sheet, posted, _ = with_desk(tmp_path, monkeypatch, [
        {"tool": "seller-desk:save_lead", "input": {"interest": "Lightbox"}}, "Yaxshi!",
        {"tool": "seller-desk:save_lead", "input": {"interest": "Vyveska"}}, "Yaxshi!"])
    monkeypatch.setattr(desk_mod, "DESK", d)
    db(engine.store, SellerSetting, "put", "lead_notify", "7708456933 @begzod", "Begzod", NOW)
    d.account({"message": tg_message("Lightbox olaman", chat=85)})
    c = db(engine.store, SellerCustomer, "touch", "tga", "85", NOW)
    wait_answered(d, c["id"])
    settled()
    assert [chat for chat, _ in posted] == ["7708456933"] and "Lightbox" in posted[0][1]   # not the owner
    db(engine.store, SellerSetting, "put", "lead_notify", "", "Begzod", NOW)             # none chosen: the owner again
    d.account({"message": tg_message("Vyveska olaman", chat=86)})
    c2 = db(engine.store, SellerCustomer, "touch", "tga", "86", NOW)
    wait_answered(d, c2["id"])
    settled()
    assert [chat for chat, _ in posted] == ["7708456933", "owner"]


def test_an_amocrm_lead_still_needs_the_phone(tmp_path):
    api, engine, _ = company(tmp_path, [])
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    with serving(c):
        out = engine.hub.tools["seller-desk"]["save_lead"](interest="X")
    assert "phone" in out["error"] and db(engine.store, SellerOrder, "of_customer", c["id"]) == []


def test_the_google_sheet_gets_the_columns_once_then_each_lead_as_a_row_with_its_address(monkeypatch):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    g = gsheet_module()
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    key = {"type": "service_account", "client_email": "leads@demo-project.iam.gserviceaccount.com", "private_key": private,
           "token_uri": "https://oauth2.googleapis.com/token"}
    env = {"GOOGLE_SHEETS_KEY": base64.b64encode(json.dumps(key).encode()).decode()}
    sid = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
    seen, rows = [], []

    def post(url, data=None, timeout=None):
        seen.append(("token", data["grant_type"], data["assertion"].count(".")))
        return httpx.Response(200, json={"access_token": "ya29.token", "expires_in": 3600}, request=httpx.Request("POST", url))

    def request(method, url, headers=None, timeout=None, params=None, json=None):
        seen.append((method, url.split("?")[0], headers["Authorization"]))
        req = httpx.Request(method, url)
        if "drive/v3/files" in url:
            assert "name = 'demo_lidlar'" in params["q"]
            return httpx.Response(200, json={"files": [{"id": sid, "name": "demo_lidlar"}]}, request=req)
        if url.endswith(sid):
            return httpx.Response(200, json={"sheets": [{"properties": {"sheetId": 0, "title": "Sheet1"}},
                                                        {"properties": {"sheetId": 77, "title": "lidlar"}}]}, request=req)
        if method == "GET" and "/values/" in url:
            return httpx.Response(200, json={"values": [r for r in rows[:1]]}, request=req)
        if method == "PUT":
            rows.insert(0, json["values"][0])
            return httpx.Response(200, json={}, request=req)
        if method == "POST" and url.endswith(":append"):
            rows.append(json["values"][0])
            return httpx.Response(200, json={"updates": {"updatedRange": f"lidlar!A{len(rows)}:J{len(rows)}"}}, request=req)
        if method == "POST" and url.endswith(":batchUpdate"):                   # a tab added
            added.append(json["requests"][0]["addSheet"]["properties"]["title"])
            return httpx.Response(200, json={"replies": [{"addSheet": {"properties": {"sheetId": 88}}}]}, request=req)
        return httpx.Response(404, request=req)
    added = []
    monkeypatch.setattr(g.httpx, "post", post)
    monkeypatch.setattr(g.httpx, "request", request)
    first = g.append(env, "demo_lidlar", "lidlar", ["20.11.2026 15:00", "Telegram akkaunt", "@aziz_t", "Aziz",
                                                        "+998901234567", "Vyveska", "narxi", 1040000, "https://t.me/aziz_t", 1])
    second = g.append(env, "demo_lidlar", "lidlar", ["20.11.2026 15:05", "Telegram bot", "", "", "", "Lightbox", "", "",
                                                         "", 2])
    assert rows[0] == g.COLUMNS and len(rows) == 3                          # the columns' names once, then each lead
    assert rows[1][4] == "'+998901234567" and rows[1][7] == 1040000         # a phone stays text, a sum a number
    assert first == f"https://docs.google.com/spreadsheets/d/{sid}/edit#gid=77&range=A2"
    assert second.endswith("&range=A3")
    assert [s for s in seen if s[0] == "token"] == [("token", "urn:ietf:params:oauth:grant-type:jwt-bearer", 2)]   # once
    assert all(s[2] == "Bearer ya29.token" for s in seen if s[0] != "token")
    with pytest.raises(g.SheetError):
        g.append({"GOOGLE_SHEETS_KEY": "not a key"}, "x", "lidlar", [])
    g._found.clear()                                                            # a tab it does not have yet: added
    third = g.append(env, f"https://docs.google.com/spreadsheets/d/{sid}/edit#gid=0", "xabarlar", ["21.11.2026 10:00"])
    assert added == ["xabarlar"] and "#gid=88" in third

    def disabled(method, url, **kw):                                            # the API off in the key's project
        return httpx.Response(403, json={"error": {"message": "Google Sheets API has not been used in project 1 before "
                                                              "or it is disabled."}}, request=httpx.Request(method, url))
    monkeypatch.setattr(g.httpx, "request", disabled)
    g._found.clear()
    with pytest.raises(g.SheetError) as off:
        g.append(env, sid, "lidlar", [])
    assert "Google Sheets API is off" in str(off.value) and private[30:60] not in str(off.value)


class FakeMessages:
    """The provider's GSHEET for the messages tab, faked: each call's rows."""

    class SheetError(RuntimeError):
        pass

    MESSAGE_COLUMNS = ["Sana", "Kanal"]

    def __init__(self):
        self.calls, self.fail = [], None

    def has_key(self, env):
        return True

    def append_rows(self, env, spreadsheet, tab, rows, columns):
        if self.fail:
            raise self.SheetError(self.fail)
        self.calls.append((spreadsheet, tab, rows, columns))
        return ROW_URL


def test_every_message_of_every_channel_goes_to_the_sheets_messages_tab_once_in_order(tmp_path, monkeypatch):
    from datetime import timedelta
    from agentco.apps.seller.models import SellerMessage
    api, engine, _ = company(tmp_path, [])
    store = engine.store
    app = engine.hub.apps["seller-desk"]
    app.config["sheet"] = {"spreadsheet": "faza_marketing", "tab": "lidlar", "messages_tab": "xabarlar"}
    copy = next(fn for pid, _, fn in engine.hub.schedules if pid == "seller-desk" and fn.__name__ == "messages_to_sheet")
    fake = FakeMessages()
    monkeypatch.setitem(copy.__globals__, "GSHEET", fake)
    ig = db(store, SellerCustomer, "touch", "ig", "9001", NOW, name="Dilnoza", username="dilnoza_x")
    tg = db(store, SellerCustomer, "touch", "tg", "42", NOW, name="Aziz", username="aziz_t")
    at = lambda s: NOW + timedelta(seconds=s)  # noqa: E731
    db(store, SellerMessage, "log", ig["id"], "in", "customer", "Shampun bormi?", at(0), mid="ig:1")
    db(store, SellerMessage, "log", ig["id"], "out", "bot", "Ha, bor!", at(1), mid="ig:2")
    db(store, SellerMessage, "log", ig["id"], "out", "staff", "Ertaga olib keling", at(2), staff="Begzod")
    db(store, SellerMessage, "log", ig["id"], "out", "bot", "Javob", at(3), error="held")
    db(store, SellerMessage, "log", ig["id"], "in", "customer", "Zo'r post", at(4), kind="comment")
    db(store, SellerMessage, "log", tg["id"], "in", "customer", "Salom", at(5), mid="tg:42:1")
    assert copy() == 6
    spreadsheet, tab, rows, columns = fake.calls[0]
    assert (spreadsheet, tab, columns) == ("faza_marketing", "xabarlar", fake.MESSAGE_COLUMNS)
    assert [r[1] for r in rows] == ["Instagram"] * 5 + ["Telegram bot"]
    assert [r[5] for r in rows] == ["Mijoz", "AI sotuvchi", "Xodim (Begzod)", "AI sotuvchi", "Mijoz", "Mijoz"]
    assert [r[7] for r in rows] == ["keldi", "yuborildi", "yuborildi", "yuborilmadi: xodim olgan", "keldi", "keldi"]
    assert rows[0][3:7] == ["Dilnoza", "@dilnoza_x", "Mijoz", "Shampun bormi?"] and rows[4][6] == "[komment] Zo'r post"
    assert rows[5][8] == "https://t.me/aziz_t" and rows[5][9] == tg["id"]
    assert [r[10] for r in rows] == sorted(r[10] for r in rows)                # in the order they were written
    assert copy() == 0 and len(fake.calls) == 1                                 # nothing new: Google is not asked
    db(store, SellerMessage, "log", tg["id"], "out", "bot", "Assalomu alaykum", at(6))
    fake.fail = "the spreadsheet is not shared with the service account"
    assert copy() == 0 and copy() == 0
    failed = [r for r in store.audit_rows(20) if r["kind"] == "messages_sheet_failed"]
    assert len(failed) == 1                                                     # told once, not every minute
    fake.fail = None
    assert copy() == 1 and fake.calls[-1][2][0][6] == "Assalomu alaykum"       # the same line, tried again
    app.config["sheet"]["messages_tab"] = ""
    db(store, SellerMessage, "log", tg["id"], "in", "customer", "Rahmat", at(7))
    assert copy() == 0 and len(fake.calls) == 2                                 # no tab: nothing copied
