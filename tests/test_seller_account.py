"""The company's own Telegram account as a channel of the seller desk ("tga", docs/seller-desk.md → The Telegram
account): services/telegram-account hands its private chats to the desk (the webhook, behind a shared secret) and
sends what the desk says through its door on 127.0.0.1. Its AI switch starts off; staff writing from the account by
hand quiet the seller; the pictures the seller makes go after its words, on the account and on the bot; the pages show
the account, switch it and answer from it. The bridge itself is faked here (its own tests: services/telegram-account)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from agentco.apps.seller import channels as ch
from agentco.apps.seller import webhook
from agentco.apps.seller.desk import Desk
from agentco.apps.seller.models import SellerChannel, SellerCustomer, SellerMessage, SellerSeen
from agentco.runtime import media
from agentco.runtime.llm import ScriptedLLM
from test_auth import site  # noqa: F401 (a fixture)
from test_business_page import signed_in
from test_seller_desk import ENV, NOW, Sent, company, db, tg_message, wait_answered

SECRET = "account-secret-0123456789"
AENV = {**ENV, "TELEGRAM_ACCOUNT_SECRET": SECRET}
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 64


class Account:
    """The bridge's door, faked: what the desk sent through the account."""

    def __init__(self, monkeypatch, fail=None):
        self.out, self.typing, self.fail, self.n = [], [], fail, 0
        monkeypatch.setattr(ch, "tga_send", self.send)
        monkeypatch.setattr(ch, "tga_photo", self.photo)
        monkeypatch.setattr(ch, "tga_typing", lambda env, chat: self.typing.append(chat))
        monkeypatch.setattr(ch, "tga_file", lambda env, ref: (JPEG, "image/jpeg"))

    def send(self, env, chat, text):
        if self.fail:
            raise ch.SendError(self.fail)
        self.n += 1
        self.out.append(("text", chat, text))
        return [f"tga:{chat}:{500 + self.n}"]

    def photo(self, env, chat, data=b"", url="", name="picture.jpg"):
        self.n += 1
        self.out.append(("photo", chat, data or url))
        return [f"tga:{chat}:{500 + self.n}"], f"{chat}:{500 + self.n}"


def texts(acc):
    return acc.out


def test_the_account_starts_silent_and_answers_once_switched_on(tmp_path, monkeypatch):
    api, engine, llm = company(tmp_path, ["Ha, harfli vyveska qilamiz.", "Narxi o'lchamga qarab."])
    acc, bot = Account(monkeypatch), Sent(monkeypatch)
    d = Desk(engine, api, AENV)
    assert d.account({"message": tg_message("Vyveska qilasizlarmi?", chat=77)}) == 200
    c = db(engine.store, SellerCustomer, "touch", "tga", "77", NOW)
    assert c["channel"] == "tga" and c["name"] == "Aziz" and c["username"] == "aziz_t"
    wait_answered(d, c["id"])
    assert not llm.calls and not texts(acc)                                 # off until staff switch it on
    assert db(engine.store, SellerCustomer, "row", c["id"])["missed"] == ["Customer: Vyveska qilasizlarmi?"]
    db(engine.store, SellerChannel, "set_ai", "tga", True, "Begzod", NOW)
    assert d.account({"message": tg_message("Narxi qancha?", chat=77, mid=2)}) == 200
    assert d.account({"message": tg_message("Narxi qancha?", chat=77, mid=2)}) == 200   # handed twice: kept once
    wait_answered(d, c["id"])
    assert texts(acc) == [("text", "77", "Ha, harfli vyveska qilamiz.")] and not bot.out   # the account, not the bot
    assert "Telegram" in json.dumps(llm.calls[-1]["messages"], ensure_ascii=False)
    lines = db(engine.store, SellerMessage, "page", c["id"], 10)["rows"]
    assert [(r["direction"], r["author"]) for r in lines] == [("in", "customer"), ("in", "customer"), ("out", "bot")]
    assert db(engine.store, SellerSeen, "has", "sent:tga:77:501")
    assert d.account({"nothing": 1}) == 400


def test_staff_writing_from_the_account_quiet_the_seller_and_its_own_words_do_not(tmp_path, monkeypatch):
    api, engine, llm = company(tmp_path, ["Javob"])
    Account(monkeypatch)
    db(engine.store, SellerChannel, "set_ai", "tga", True, "Begzod", NOW)
    d = Desk(engine, api, AENV)
    d.account({"message": tg_message("Salom", chat=77)})
    c = db(engine.store, SellerCustomer, "touch", "tga", "77", NOW)
    wait_answered(d, c["id"])
    sent_mid = db(engine.store, SellerMessage, "page", c["id"], 5)["rows"][-1]["mid"]
    d.account({"outgoing": {"chat": 77, "message_id": int(sent_mid.rsplit(":", 1)[1]), "text": "Javob"}})
    assert not d.paused(db(engine.store, SellerCustomer, "row", c["id"]))   # the desk's own answer coming back
    assert d.account({"outgoing": {"chat": 77, "message_id": 900, "text": "Ertaga o'lchashga boramiz"}}) == 200
    c = db(engine.store, SellerCustomer, "row", c["id"])
    assert d.paused(c) and c["missed"] == ["Shop staff: Ertaga o'lchashga boramiz"]
    assert db(engine.store, SellerMessage, "page", c["id"], 10)["rows"][-1]["author"] == "staff_app"
    voice = {"voice": {"file_id": "77:901", "duration": 3, "mime_type": "audio/ogg"}}
    assert d.account({"outgoing": {"chat": 77, "message_id": 901, "text": "", "media": voice}}) == 200
    line = db(engine.store, SellerMessage, "page", c["id"], 10)["rows"][-1]                # a voice message by hand:
    assert (line["author"], line["text"], line["media"][0]["kind"], line["media"][0]["file_id"]) == (   # played on the page
        "staff_app", "[ovozli xabar]", "voice", "77:901")


def test_the_pictures_the_seller_makes_follow_its_words_on_the_account_and_the_bot(tmp_path, monkeypatch):
    monkeypatch.setattr(media, "FILES_DIR", tmp_path / "made")
    api, engine, llm = company(tmp_path, [])
    acc, bot = Account(monkeypatch), Sent(monkeypatch)
    photos = []
    monkeypatch.setattr(ch, "tg_photo", lambda env, chat, data=b"", url="", name="": (
        photos.append((chat, data or url)) or ([f"tg:{chat}:9"], "PHOTO-FILE-ID")))
    made = media.keep_file("picture.jpg", JPEG)
    engine.connector_tools["creative"] = {
        "generate_image": lambda **kw: {"ok": True, "preview": "x", "cost": 0.01} if kw.get("dry_run") else
        {"ok": True, "status": "completed", "url": None, "urls": [], "file": made, "cost": 0.01}}
    db(engine.store, SellerChannel, "set_ai", "tga", True, "Begzod", NOW)
    d = Desk(engine, api, AENV)
    engine.llm = ScriptedLLM([{"tool": "creative:generate_image", "input": {"prompt": "Shop facade, letters NON"}},
                              "Mana, taxminiy ko'rinishi."])
    d.account({"message": tg_message("Qanday ko'rinadi?", chat=77)})
    c = db(engine.store, SellerCustomer, "touch", "tga", "77", NOW)
    wait_answered(d, c["id"])
    assert texts(acc) == [("text", "77", "Mana, taxminiy ko'rinishi."), ("photo", "77", JPEG)]   # words, then it
    last = db(engine.store, SellerMessage, "page", c["id"], 5)["rows"][-1]
    assert last["text"] == "[rasm]" and last["media"] == [{"kind": "photo", "file_id": "77:502"}]
    engine.llm = ScriptedLLM([{"tool": "creative:generate_image", "input": {"prompt": "x"}}, "Mana."])
    d.telegram(tg_message("Bot orqali ham ko'rsating", chat=42))            # the seller's bot: a photo there too
    b = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)
    wait_answered(d, b["id"])
    assert bot.out[-1][2] == "Mana." and photos == [("42", JPEG)]


def test_a_demo_picture_or_a_held_answer_sends_no_picture(tmp_path, monkeypatch):
    api, engine, llm = company(tmp_path, [])
    acc = Account(monkeypatch)
    engine.connector_tools["creative"] = {
        "generate_image": lambda **kw: {"ok": True, "preview": "x"} if kw.get("dry_run") else
        {"ok": True, "status": "completed", "demo": True, "file": media.demo_image(), "urls": []}}
    db(engine.store, SellerChannel, "set_ai", "tga", True, "Begzod", NOW)
    d = Desk(engine, api, AENV)
    engine.llm = ScriptedLLM([{"tool": "creative:generate_image", "input": {"prompt": "x"}}, "Mana."])
    d.account({"message": tg_message("Rasm?", chat=77)})
    c = db(engine.store, SellerCustomer, "touch", "tga", "77", NOW)
    wait_answered(d, c["id"])
    assert texts(acc) == [("text", "77", "Mana.")] and d._media == {}       # a customer never gets DEMO


def test_the_webhook_takes_only_the_bridge_on_the_sellers_front(tmp_path, monkeypatch):
    from django.test import RequestFactory
    api, engine, _ = company(tmp_path, [])
    monkeypatch.setenv("TELEGRAM_ACCOUNT_SECRET", SECRET)
    d = Desk(engine, api, AENV)
    monkeypatch.setattr("agentco.apps.seller.desk.DESK", d)
    body = json.dumps({"message": tg_message("Salom", chat=77)})

    def post(secret, front="seller", data=body):
        r = RequestFactory().post("/webhook/telegram-account", data=data, content_type="application/json",
                                  HTTP_AUTHORIZATION=f"Bearer {secret}")
        r.agentco_front = type("F", (), {"fid": front})()
        return webhook.telegram_account(r).status_code
    assert post("wrong") == 401 and post("") == 401
    assert post(SECRET, front="panel") == 404                               # only the seller's own front
    assert post(SECRET, data="not json") == 400
    assert post(SECRET) == 200
    assert db(engine.store, SellerCustomer, "touch", "tga", "77", NOW)["added"] is False   # kept: the customer is known
    monkeypatch.delenv("TELEGRAM_ACCOUNT_SECRET")
    assert post(SECRET) == 401                                              # no secret set: nothing is taken


def test_the_bridges_door_is_only_on_this_machine_and_its_refusals_are_named(monkeypatch):
    assert ch.account_url({"TELEGRAM_ACCOUNT_URL": "http://127.0.0.1:9000/"}) == "http://127.0.0.1:9000"
    assert ch.account_url({"TELEGRAM_ACCOUNT_URL": "https://evil.example"}) == ch.ACCOUNT_URL
    with pytest.raises(ch.SendError) as off:
        ch.tga_send({}, "77", "x")
    assert off.value.code == "tga_off"
    seen = []

    def fake(method, url, headers=None, **kw):
        seen.append((method, url, headers, kw))
        if url.endswith("/send"):
            chat = kw["json"]["chat"]
            if chat == "666":
                return httpx.Response(400, json={"error": "blocked"})
            return httpx.Response(200, json={"ids": [len(seen)]})
        if url.endswith("/health"):
            return httpx.Response(200, json={"signed_in": True, "username": "demo_shop_uz", "only": True})
        return httpx.Response(401)

    class Client:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def request(self, method, url, headers=None, **kw):
            return fake(method, url, headers, **kw)
    monkeypatch.setattr(ch.httpx, "Client", Client)
    env = {"TELEGRAM_ACCOUNT_SECRET": SECRET}
    assert ch.tga_send(env, "77", "a" * 5000) == ["tga:77:1", "tga:77:2"]      # split like the bot's
    assert seen[0][2] == {"Authorization": f"Bearer {SECRET}"} and seen[0][1] == "http://127.0.0.1:8395/send"
    with pytest.raises(ch.SendError) as blocked:
        ch.tga_send(env, "666", "x")
    assert blocked.value.code == "tg_blocked"
    ch._cache.clear()
    assert ch.account_health(env) == {"state": "ok", "code": "tga_ok", "account": "demo_shop_uz", "only": True}
    with pytest.raises(ch.SendError) as secret:
        ch.tga_typing(env, "77")
    assert secret.value.code == "tga_secret"


def test_the_pages_show_the_account_switch_it_and_answer_from_it(site, tmp_path, monkeypatch):  # noqa: F811
    server, engine, _ = site
    folder = tmp_path / "client-demo"
    (folder / ".env").write_text(f"SELLER_BOT_TOKEN=123:abc\nTELEGRAM_ACCOUNT_SECRET={SECRET}\n", encoding="utf-8")
    acc = Account(monkeypatch)
    Sent(monkeypatch)
    monkeypatch.setattr(ch, "telegram_health", lambda env: {"state": "ok", "code": "tg_ok", "bot": "test_bot"})
    monkeypatch.setattr(ch, "account_health", lambda env: {"state": "ok", "code": "tga_ok", "account": "faza_uz"})
    c = db(engine.store, SellerCustomer, "touch", "tga", "77", NOW, name="Aziz", username="aziz_t")
    db(engine.store, SellerMessage, "log", c["id"], "in", "customer", "[rasm] shu fasad", NOW, mid="tga:77:5",
       media=[{"kind": "photo", "file_id": "77:5"}])
    owner = signed_in(server, engine, "boss", "owner")
    st, ov, _ = owner.call("GET", "/api/seller/overview")
    assert st == 200 and ov["health"]["telegram_account"]["account"] == "faza_uz" and ov["ai"]["tga"]["off"]
    assert SECRET not in json.dumps(ov)
    st, page, _ = owner.call("GET", "/api/seller/conversations")
    assert [a["key"] for a in page["accounts"]] == ["tg", "tga"] and page["items"][0]["channel"] == "tga"
    st, ai, _ = owner.call("POST", "/api/seller/ai", {"channel": "tga", "on": True})
    assert st == 200 and not ai["ai"]["tga"]["off"] and not ai["ai"]["tg"]["off"]
    st, done, _ = owner.call("POST", f"/api/seller/conversations/{c['id']}/send", {"text": "Ertaga o'lchaymiz"})
    assert st == 200 and done["ok"] and acc.out[-1] == ("text", "77", "Ertaga o'lchaymiz")
    msg = db(engine.store, SellerMessage, "page", c["id"], 5)["rows"][0]
    st, picture, _ = owner.call("GET", f"/api/seller/media/{msg['id']}/0")
    assert st == 200
    from agentco import audio                                                   # a voice message: as MP3, every
    db(engine.store, SellerMessage, "log", c["id"], "in", "customer", "[ovozli xabar: «Salom»]", NOW,   # browser plays it
       mid="tga:77:6", media=[{"kind": "voice", "file_id": "77:6"}])
    voice = next(r for r in db(engine.store, SellerMessage, "page", c["id"], 10)["rows"] if r["mid"] == "tga:77:6")
    asked = []
    monkeypatch.setattr(audio, "to_mp3", lambda data, loud=False: asked.append(loud) or b"ID3 the voice as mp3")
    st, sound, _ = owner.call("GET", f"/api/seller/media/{voice['id']}/0")
    assert st == 200 and sound == b"ID3 the voice as mp3" and asked == [True]  # at one loudness: a quiet one is heard

    def no_ffmpeg(data, loud=False):
        raise audio.AudioError("ffmpeg is not installed on this server")
    monkeypatch.setattr(audio, "to_mp3", no_ffmpeg)
    st, sound, _ = owner.call("GET", f"/api/seller/media/{voice['id']}/0")
    assert st == 200 and sound == JPEG                                          # no ffmpeg: as it came
    from agentco.apps.seller.models import SellerOrder
    oid = db(engine.store, SellerOrder, "add", c["id"], "lead", "Harfli vyveska", NOW, asked="narxi", amount=1040000)
    db(engine.store, SellerOrder, "set_sheet_url", oid, "https://docs.google.com/spreadsheets/d/x/edit#gid=1&range=A2")
    st, leads, _ = owner.call("GET", "/api/seller/orders?kind=lead")
    lead = leads["items"][0]
    assert (lead["username"], lead["asked"], lead["amount"], lead["chat_url"]) == ("aziz_t", "narxi", 1040000,
                                                                                 "https://t.me/aziz_t")
    assert lead["sheet_url"].endswith("range=A2") and lead["channel"] == "tga"


def test_staff_send_a_picture_from_the_page_which_shows_it_and_instagram_fetches_it(site, tmp_path, monkeypatch):  # noqa: F811
    from django.test import RequestFactory
    from agentco.apps.seller import desk as desk_mod
    from agentco.apps.seller import pictures
    server, engine, _ = site
    folder = tmp_path / "client-demo"
    (folder / ".env").write_text(f"SELLER_BOT_TOKEN=123:abc{chr(10)}TELEGRAM_ACCOUNT_SECRET={SECRET}{chr(10)}",
                                 encoding="utf-8")
    acc = Account(monkeypatch)
    c = db(engine.store, SellerCustomer, "touch", "tga", "77", NOW, name="Aziz", username="aziz_t")
    owner = signed_in(server, engine, "boss", "owner")
    path =f"/api/seller/conversations/{c['id']}/picture"
    st, done, _ = owner.call("POST", path, raw=JPEG, ctype="application/octet-stream")
    assert st == 200 and done["ok"] and acc.out[-1] == ("photo", "77", JPEG)
    line = db(engine.store, SellerMessage, "page", c["id"], 5)["rows"][-1]
    assert (line["author"], line["text"], line["media"][0]["kind"]) == ("staff", "[rasm]", "photo")
    name = line["media"][0]["stored"]
    kept = folder / "seller-pictures" / name
    assert kept.read_bytes() == JPEG and oct(kept.stat().st_mode & 0o777) in ("0o600", "0o666")   # (Windows: no modes)
    st, shown, _ = owner.call("GET", f"/api/seller/media/{line['id']}/0")
    assert st == 200 and shown == JPEG                                          # the conversation shows what was sent
    assert db(engine.store, SellerCustomer, "row", c["id"])["paused_until"]     # the seller stops, as for words
    st, refused, _ = owner.call("POST", path, raw=b"<svg onload=alert(1)>", ctype="application/octet-stream")
    assert st == 400 and refused["code"] == "not_a_picture"
    from agentco.apps.pages.views import seller as seller_views                # a bigger one is refused before it is
    assert seller_views.picture.body_limit == pictures.MAX_BYTES and seller_views.picture.accepts_upload   # read (413)
    with pytest.raises(pictures.PictureError) as big:
        pictures.keep(folder, JPEG + b"0" * pictures.MAX_BYTES)
    assert big.value.code == "picture_too_big"
    viewer = signed_in(server, engine, "kuzatuvchi", "viewer")
    assert viewer.call("POST", path, raw=JPEG, ctype="application/octet-stream")[0] == 403

    d = Desk(engine, type("Api", (), {"fronts": {}})(), ENV)                    # Instagram fetches it from /made/
    monkeypatch.setattr(desk_mod, "DESK", d)
    monkeypatch.setattr(engine, "company_dir", folder, raising=False)
    r = RequestFactory().get(f"/made/{name}")
    r.agentco_front = type("F", (), {"fid": "seller"})()
    got = webhook.made(r, name)
    assert got.status_code == 200 and got.content == JPEG and got["Content-Type"] == "image/jpeg"
    import os
    old = kept.stat().st_mtime - desk_mod.PUBLIC_TTL - 5
    os.utime(kept, (old, old))
    assert webhook.made(r, name).status_code == 404                             # only for a while after it was sent
    assert pictures.read(folder, "../" + name) is None and pictures.read(folder, name)   # the page still shows it


def test_the_page_chooses_who_is_told_of_new_leads_greeting_them_first(site, tmp_path, monkeypatch):  # noqa: F811
    server, engine, _ = site
    folder = tmp_path / "client-demo"
    (folder / ".env").write_text("TELEGRAM_BOT_TOKEN=42:main" + chr(10), encoding="utf-8")
    calls, refuse = [], set()

    def tg_call(token, method, http_timeout=30, **params):
        calls.append((token, method, params.get("chat_id"), params.get("text", "")))
        if method == "getMe":
            return {"username": "coo_test_bot"}
        if params.get("chat_id") in refuse:
            raise ch.SendError("tg_refused", "Forbidden: bot can't initiate conversation with a user")
        return {"message_id": 1}
    monkeypatch.setattr(ch, "tg_call", tg_call)
    db(engine.store, SellerCustomer, "touch", "tg", "7708456933", NOW, name="Begzod", username="BegzodTurdibekov")
    owner = signed_in(server, engine, "boss", "owner")
    st, n, _ = owner.call("GET", "/api/seller/lead-notify")
    assert st == 200 and n["set"] is False and n["bot"] == "coo_test_bot"
    st, bad, _ = owner.call("POST", "/api/seller/lead-notify/set", {"who": "@nobody_here"})
    assert st == 400 and bad["code"] == "notify_unknown"                       # never wrote to the company
    refuse.add("7708456933")
    st, kept, _ = owner.call("POST", "/api/seller/lead-notify/set", {"who": "@begzodturdibekov"})
    assert st == 200 and kept["reached"] is False and kept["notify"]["chat"] == "7708456933"   # kept: never opened the
    st, bad, _ = owner.call("POST", "/api/seller/lead-notify/test", {})                         # main bot, so the page
    assert st == 400 and bad["code"] == "notify_not_started"                                    # says to press Start
    refuse.clear()
    st, done, _ = owner.call("POST", "/api/seller/lead-notify/set", {"who": "@begzodturdibekov"})
    assert st == 200 and done["notify"]["set"] and done["notify"]["chat"] == "7708456933" and done["reached"]
    assert done["notify"]["label"] == "@begzodturdibekov" and done["notify"]["by"] == "boss"
    greeted = [c for c in calls if c[1] == "sendMessage"][-1]
    assert greeted[0] == "42:main" and greeted[2] == "7708456933" and "yangi lid" in greeted[3]
    st, _, _ = owner.call("POST", "/api/seller/lead-notify/test", {})
    assert st == 200 and calls[-1][1:3] == ("sendMessage", "7708456933")
    st, done, _ = owner.call("POST", "/api/seller/lead-notify/set", {"who": "123456789"})   # an id as it is
    assert st == 200 and done["notify"]["chat"] == "123456789"
    st, done, _ = owner.call("POST", "/api/seller/lead-notify/set", {"who": ""})            # the owner again
    assert st == 200 and done["notify"]["set"] is False
    assert any(r["kind"] == "seller.lead_notify" for r in engine.store.audit_rows(30))
    viewer = signed_in(server, engine, "kuzatuvchi", "viewer")
    assert viewer.call("POST", "/api/seller/lead-notify/set", {"who": "123456789"})[0] == 403


def test_instagram_gets_the_pictures_by_a_short_lived_link_on_the_sellers_front(tmp_path, monkeypatch):
    from django.test import RequestFactory
    from agentco.apps.seller import desk as desk_mod
    from test_seller_desk import ENV, Sent, signed
    monkeypatch.setattr(media, "FILES_DIR", tmp_path / "made")
    api, engine, llm = company(tmp_path, [])
    Sent(monkeypatch)
    photos = []
    monkeypatch.setattr(ch, "ig_photo", lambda env, brand, igsid, url: photos.append((igsid, url)) or [f"m_p{len(photos)}"])
    made = media.keep_file("picture.jpg", JPEG)
    engine.connector_tools["creative"] = {
        "generate_image": lambda **kw: {"ok": True, "preview": "x", "cost": 0.01} if kw.get("dry_run") else
        {"ok": True, "status": "completed", "url": None, "urls": [], "file": made, "cost": 0.01}}
    d = Desk(engine, api, ENV)
    monkeypatch.setattr(desk_mod, "DESK", d)

    def ask(text, mid):
        engine.llm = ScriptedLLM([{"tool": "creative:generate_image", "input": {"prompt": "Facade, letters NON"}},
                                  "Mana, taxminiy ko'rinishi."])
        event = {"object": "instagram", "entry": [{"id": "17841", "messaging": [
            {"sender": {"id": "9001"}, "recipient": {"id": "17841"}, "timestamp": int(NOW.timestamp() * 1000),
             "message": {"mid": mid, "text": text}}]}]}
        body = json.dumps(event).encode()
        assert d.instagram(body, signed(body)) == 200
        c = db(engine.store, SellerCustomer, "touch", "ig", "9001", NOW)
        wait_answered(d, c["id"])
        return db(engine.store, SellerMessage, "page", c["id"], 10)["rows"][-1]

    last = ask("Qanday ko'rinadi?", "mid.1")                                  # the seller's front not on the internet
    assert not photos and last["text"] == "[rasm]" and "not on the internet" in last["error"]
    api.fronts["seller"]["public_url"] = "https://seller.example.uz"
    last = ask("Yana ko'rsating", "mid.2")
    assert len(photos) == 1 and photos[0][0] == "9001" and last["text"] == "[rasm]" and not last["error"]
    url = photos[0][1]
    assert url.startswith("https://seller.example.uz/made/") and url.endswith(".jpg") and "made/" + made not in url
    name = url.rsplit("/", 1)[1]
    assert db(engine.store, SellerSeen, "has", "sent:m_p1")                    # its echo is never staff typing

    def get(path, front="seller", method="get"):
        r = getattr(RequestFactory(), method)(path)
        r.agentco_front = type("F", (), {"fid": front})()
        return webhook.made(r, path.rsplit("/", 1)[1])

    r = get(f"/made/{name}")
    assert r.status_code == 200 and r.content == JPEG and r["Content-Type"] == "image/jpeg"
    assert r["Cache-Control"] == "no-store"
    assert get(f"/made/{name}", front="panel").status_code == 404                # only on the seller's front
    assert get(f"/made/{name}", method="post").status_code == 405
    for wrong in ("x.jpg", name[:-4] + ".png", "..%2F..%2Fetc%2Fpasswd"):
        assert get(f"/made/{wrong}").status_code == 404
    d._public[name] = (JPEG, "image/jpeg", 0.0)                                 # PUBLIC_TTL later
    assert get(f"/made/{name}").status_code == 404 and not d._public


def test_the_page_switches_test_mode_and_adds_and_removes_testers_with_the_right(site, tmp_path, monkeypatch):  # noqa: F811
    server, engine, _ = site
    folder = tmp_path / "client-demo"
    (folder / ".env").write_text("SELLER_BOT_TOKEN=123:abc" + chr(10) + "SELLER_TESTERS=7" + chr(10), encoding="utf-8")
    monkeypatch.setattr(ch, "telegram_health", lambda env: {"state": "ok", "code": "tg_ok", "bot": "test_bot"})
    owner = signed_in(server, engine, "boss", "owner")
    st, ov, _ = owner.call("GET", "/api/seller/overview")
    assert st == 200 and ov["live"] and ov["testing"] == {"on": False, "from": "env", "by": None, "at": None,
                                                          "testers": [], "env_testers": 1,
                                                          "wait": {"seconds": 3, "from": "env"}}
    st, done, _ = owner.call("POST", "/api/seller/testing", {"on": True})
    assert st == 200 and done["testing"]["on"] and done["testing"]["from"] == "page"
    assert all(state["off"] for state in done["ai"].values())                # every channel off while testing
    st, waited, _ = owner.call("POST", "/api/seller/reply-delay", {"seconds": 15})
    assert st == 200 and waited["testing"]["wait"] == {"seconds": 15, "from": "page"}
    assert owner.call("POST", "/api/seller/reply-delay", {"seconds": 500})[0] == 400
    st, done, _ = owner.call("POST", "/api/seller/testers", {"scope": "instagram", "who": "@BegzodAsiDev"})
    assert st == 200 and done["added"] and [t["who"] for t in done["testing"]["testers"]] == ["@begzodasidev"]
    st, again, _ = owner.call("POST", "/api/seller/testers", {"scope": "instagram", "who": "begzodasidev"})
    assert st == 200 and not again["added"] and len(again["testing"]["testers"]) == 1     # once
    st, tg, _ = owner.call("POST", "/api/seller/testers", {"scope": "telegram", "who": "1051685104"})
    assert st == 200 and tg["added"]
    for bad in ({"scope": "instagram", "who": "bir ikki"}, {"scope": "whatsapp", "who": "@x_y_z"},
                {"scope": "telegram", "who": "@ab"}):
        assert owner.call("POST", "/api/seller/testers", bad)[0] == 400
    st, ov, _ = owner.call("GET", "/api/seller/overview")
    assert not ov["live"] and [t["scope"] for t in ov["testing"]["testers"]] == ["instagram", "telegram"]
    st, gone, _ = owner.call("POST", f"/api/seller/testers/{done['id']}/remove", {})
    assert st == 200 and [t["who"] for t in gone["testing"]["testers"]] == ["1051685104"]
    assert owner.call("POST", f"/api/seller/testers/{done['id']}/remove", {})[0] == 404
    kinds = [r["kind"] for r in engine.store.audit_rows(30)]
    assert {"seller.test_on", "seller.tester_added", "seller.tester_removed"} <= set(kinds)
    viewer = signed_in(server, engine, "seer", "viewer")
    assert viewer.call("POST", "/api/seller/testing", {"on": False})[0] == 403
    assert viewer.call("POST", "/api/seller/testers", {"scope": "telegram", "who": "@someone_x"})[0] == 403
