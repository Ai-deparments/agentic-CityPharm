"""Tests of the Instagram Direct bridge, without Meta or the company: fakes stand in for both.

    pip install -r requirements.txt pytest && python -m pytest -q test_bridge.py
"""
import asyncio
import hashlib
import hmac
import json
import time

import httpx
import pytest
from aiohttp.test_utils import TestClient, TestServer

import bridge

SECRET = "app-secret"
VERIFY = "verify-me"


def settings(**values):
    base = {"IG_ACCESS_TOKEN": "tok", "IG_APP_SECRET": SECRET, "IG_VERIFY_TOKEN": VERIFY, "AGENTCO_API_KEY": "key",
            "IG_GATHER_SEC": "0"}
    base.update(values)
    return bridge.Settings(lambda name, default="": str(base.get(name, default)))


def dm(sender="111", text="Narxi qancha?", mid="mid.1", stamp=None, **extra):
    message = {"mid": mid, **({"text": text} if text is not None else {}), **extra}
    return {"object": "instagram", "entry": [{"id": "999", "time": int(time.time()), "messaging": [{
        "sender": {"id": sender}, "recipient": {"id": "999"},
        "timestamp": stamp if stamp is not None else int(time.time() * 1000), "message": message}]}]}


def echo(chat="111", text="Men javob beraman", mid="echo.1"):
    return {"object": "instagram", "entry": [{"id": "999", "time": int(time.time()), "messaging": [{
        "sender": {"id": "999"}, "recipient": {"id": chat}, "timestamp": int(time.time() * 1000),
        "message": {"mid": mid, "text": text, "is_echo": True}}]}]}


class FakeGraph:
    def __init__(self):
        self.sent, self.media, self.n = [], [], 0
        self.media_fails = False
        self.usernames = {}

    async def send_text(self, to, text):
        self.n += 1
        self.sent.append((to, text))
        return {"recipient_id": to, "message_id": f"m{self.n}"}

    async def send_media(self, to, kind, url):
        if self.media_fails:
            raise bridge.GraphError(400, 100, None, "cannot fetch")
        self.n += 1
        self.media.append((to, kind, url))
        return {"recipient_id": to, "message_id": f"m{self.n}"}

    async def username(self, igsid):
        return self.usernames.get(igsid)


class FakeCompany:
    def __init__(self, answer="## Narx\n- **Un**: `5 000` so'm", media=None):
        self.answer, self.media, self.asked = answer, media or [], []

    async def ask(self, text, conversation, key):
        self.asked.append((text, conversation, key))
        return {"agent": "sales", "answer": self.answer, "media": self.media}


async def settle(b):
    while b.tasks:
        await asyncio.gather(*list(b.tasks))


def make(**values):
    return bridge.Bridge(settings(**values), FakeGraph(), FakeCompany(), account_id="999")


# ---------------------------------------------------------------- text

def test_plain_drops_markdown_keeps_words():
    text = "## Narx\n- **Un**: `5 000` so'm\n* bugun *arzon* @aziz_shop\n[sayt](https://x.uz)\n```\nkod\n```"
    assert bridge.plain(text) == "Narx\n• Un: 5 000 so'm\n• bugun arzon @aziz_shop\nsayt (https://x.uz)\nkod"


def test_chunks_stay_under_1000_bytes_and_keep_every_word():
    text = "\n".join(["Ассалому алайкум, бугунги нархлар рўйхати:"] * 60) + "\n" + "😀" * 400
    pieces = bridge.chunks(text)
    assert len(pieces) > 1
    assert all(len(p.encode("utf-8")) <= 1000 for p in pieces)
    assert "".join(pieces).replace("\n", "").replace(" ", "") == text.replace("\n", "").replace(" ", "")


def test_a_short_answer_is_one_message():
    assert bridge.chunks("Salom!\nRahmat.") == ["Salom!\nRahmat."]


# ---------------------------------------------------------------- the webhook's signature

def sign(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_signature():
    body = b'{"object":"instagram"}'
    assert bridge.signed(body, sign(body), [SECRET])
    assert bridge.signed(body, sign(body, "other"), ["wrong", "other"])
    assert not bridge.signed(body, sign(body, "wrong"), [SECRET])
    assert not bridge.signed(body, "", [SECRET])
    assert not bridge.signed(body + b" ", sign(body), [SECRET])


# ---------------------------------------------------------------- answering

def test_a_message_is_asked_and_answered_as_plain_text():
    async def go():
        b = make()
        assert b.handle(dm()) == 1
        await settle(b)
        text, conversation, key = b.company.asked[0]
        assert (text, conversation) == ("Narxi qancha?", "ig-111")
        assert key.startswith("ig-") and 8 <= len(key) <= 200
        assert b.graph.sent == [("111", "Narx\n• Un: 5 000 so'm")]
        assert b.handle(dm()) == 0                        # Meta delivered it again: not asked twice
        await settle(b)
        assert len(b.company.asked) == 1
    asyncio.run(go())


def test_a_list_of_deliveries_is_read_too():
    async def go():
        b = make()
        assert b.handle([dm(mid="a"), dm(mid="b")]) == 2
        await settle(b)
        assert len(b.company.asked) == 2
    asyncio.run(go())


def test_left_to_a_person():
    async def go():
        b = make(IG_IGNORE="222")
        old = int((time.time() - 2 * 3600) * 1000)
        b.handle(dm(mid="old", stamp=old))                # older than IG_MAX_AGE_MIN
        b.handle(dm(mid="pic", text=None, attachments=[{"type": "image", "payload": {"url": "https://x"}}]))
        b.handle(dm(mid="del", is_deleted=True))
        b.handle(dm(mid="ign", sender="222"))             # IG_IGNORE
        b.handle(dm(mid="own", sender="999"))             # the account itself
        b.handle(dm(mid="self", is_self=True))
        b.handle({"object": "instagram", "entry": [{"id": "999", "messaging": [
            {"sender": {"id": "111"}, "recipient": {"id": "999"}, "reaction": {"mid": "x", "action": "react"}}]}]})
        b.handle({"object": "page", "entry": [{"messaging": [dm()["entry"][0]["messaging"][0]]}]})
        await settle(b)
        assert b.company.asked == [] and b.graph.sent == []
    asyncio.run(go())


def test_seconds_timestamps_are_read_as_seconds():
    async def go():
        b = make()
        b.handle(dm(stamp=int(time.time())))
        await settle(b)
        assert len(b.company.asked) == 1
    asyncio.run(go())


def test_only_by_id_or_username():
    async def go():
        b = make(IG_ONLY="333, @Aziz_Shop")
        b.graph.usernames = {"444": "aziz_shop", "555": "begona"}
        for mid, sender in (("1", "333"), ("2", "444"), ("3", "555"), ("4", "666")):
            b.handle(dm(mid=mid, sender=sender))
        await settle(b)
        assert sorted(c for _, c, _ in b.company.asked) == ["ig-333", "ig-444"]
    asyncio.run(go())


def test_only_ids_never_looks_a_name_up():
    async def go():
        b = make(IG_ONLY="333")

        async def no(_):
            raise AssertionError("looked up")
        b.graph.username = no
        b.handle(dm(sender="444"))
        await settle(b)
        assert b.company.asked == []
    asyncio.run(go())


def test_our_own_echo_is_not_a_person(monkeypatch):
    async def go():
        monkeypatch.setattr(bridge, "OWN_ECHO_WINDOW", 0)
        b = make()
        b.handle(dm(mid="q1"))
        await settle(b)
        b.handle(echo(mid="m1", text="anything"))         # the id the Send API gave
        b.handle(echo(mid="other-id", text="Narx\n• Un: 5 000 so'm"))   # an id we did not see, but our text
        b.handle(dm(mid="q2"))
        await settle(b)
        assert len(b.company.asked) == 2
    asyncio.run(go())


def test_a_person_writing_from_the_account_quiets_the_agents(monkeypatch):
    async def go():
        monkeypatch.setattr(bridge, "OWN_ECHO_WINDOW", 0)
        b = make()
        b.handle(echo(chat="111"))
        b.handle(dm(sender="111", mid="q1"))
        b.handle(dm(sender="222", mid="q2"))              # another chat is still answered
        await settle(b)
        assert [c for _, c, _ in b.company.asked] == ["ig-222"]
    asyncio.run(go())


def test_an_echo_right_after_our_answer_is_ours():
    async def go():
        b = make()
        b.handle(dm(mid="q1"))
        await settle(b)
        b.handle(echo(mid="unknown", text="a picture caption"))   # within OWN_ECHO_WINDOW
        b.handle(dm(mid="q2"))
        await settle(b)
        assert len(b.company.asked) == 2
    asyncio.run(go())


def test_pictures_go_as_attachments_or_as_links():
    async def go():
        media = [{"kind": "photo", "url": "https://cdn/x.png"}, {"kind": "video", "url": "https://cdn/v.mp4"},
                 {"kind": "photo", "url": "http://plain/x.png"}]
        b = bridge.Bridge(settings(), FakeGraph(), FakeCompany(answer="Mana", media=media), account_id="999")
        b.handle(dm())
        await settle(b)
        assert b.graph.media == [("111", "image", "https://cdn/x.png"), ("111", "video", "https://cdn/v.mp4")]
        b2 = bridge.Bridge(settings(), FakeGraph(), FakeCompany(answer="Mana", media=media[:1]), account_id="999")
        b2.graph.media_fails = True
        b2.handle(dm())
        await settle(b2)
        assert b2.graph.sent == [("111", "Mana"), ("111", "https://cdn/x.png")]
    asyncio.run(go())


JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 60
REF = "Zz3dEf6hIj9kLm2nOp5qRs8t/picture.jpg"


class MakingCompany(FakeCompany):
    """A company whose answer carries pictures it made ({kind, ref}), fetched by their ref."""
    def __init__(self, files, **kw):
        super().__init__(**kw)
        self.files, self.fetched = files, []

    async def made(self, ref):
        self.fetched.append(ref)
        return self.files.get(ref)


def test_made_pictures_go_to_instagram_by_a_short_lived_public_link():
    async def go():
        other = "Aa1Bb2Cc3Dd4Ee5Ff6Gg7Hh8/list.txt"
        media = [{"kind": "photo", "ref": REF}, {"kind": "photo", "ref": other}, {"kind": "photo", "ref": "gone/x.jpg"}]
        company = MakingCompany({REF: JPEG, other: b"not a picture"}, answer="Mana", media=media)
        b = bridge.Bridge(settings(IG_PUBLIC_URL="https://ig.example.uz/"), FakeGraph(), company, account_id="999")
        b.handle(dm())
        await settle(b)
        assert b.graph.sent == [("111", "Mana")]                     # the link is never sent as text
        assert len(b.graph.media) == 1                               # not a picture, gone: left out
        to, kind, url = b.graph.media[0]
        assert (to, kind) == ("111", "image")
        assert url.startswith("https://ig.example.uz/media/") and url.endswith(".jpg")
        name = url.rsplit("/", 1)[1]
        assert bridge.MADE_NAME.fullmatch(name) and REF not in url
        assert b.made_file(name) == (JPEG, "image/jpeg")
        assert b.made_file("../../etc/passwd") is None and b.made_file(name[:-4] + ".png") is None
        b.made_files[name] = (JPEG, "image/jpeg", time.monotonic() - 1)   # MADE_TTL later
        assert b.made_file(name) is None and not b.made_files
    asyncio.run(go())


def test_made_pictures_need_the_public_address_and_are_never_sent_as_links():
    async def go():
        company = MakingCompany({REF: JPEG}, answer="Mana", media=[{"kind": "photo", "ref": REF}])
        b = bridge.Bridge(settings(), FakeGraph(), company, account_id="999")
        b.handle(dm())
        await settle(b)
        assert b.graph.sent == [("111", "Mana")] and b.graph.media == [] and company.fetched == []
        company2 = MakingCompany({REF: JPEG}, answer="Mana", media=[{"kind": "photo", "ref": REF}])
        b2 = bridge.Bridge(settings(IG_PUBLIC_URL="https://ig.example.uz"), FakeGraph(), company2, account_id="999")
        b2.graph.media_fails = True                                   # Instagram could not take it
        b2.handle(dm())
        await settle(b2)
        assert b2.graph.sent == [("111", "Mana")]                    # its link (minutes long) is not sent instead
    asyncio.run(go())


def test_made_kinds_are_read_from_the_first_bytes():
    assert bridge.made_kind(JPEG) == ("image", ".jpg")
    assert bridge.made_kind(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8) == ("image", ".png")
    assert bridge.made_kind(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == ("image", ".webp")
    assert bridge.made_kind(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 4) == ("video", ".mp4")
    assert bridge.made_kind(b"GIF89a" + b"\x00" * 10) is None and bridge.made_kind(b"<svg") is None


def test_made_pictures_are_served_only_by_their_name():
    async def go():
        s = settings(IG_PUBLIC_URL="https://ig.example.uz")
        b = bridge.Bridge(s, FakeGraph(), MakingCompany({REF: JPEG}), account_id="999")
        kind, url = await b._made_url({"kind": "photo", "ref": REF})
        name = url.rsplit("/", 1)[1]
        async with TestClient(TestServer(bridge.make_app(s, b))) as client:
            r = await client.get(f"/media/{name}")
            assert r.status == 200 and await r.read() == JPEG and r.headers["Content-Type"] == "image/jpeg"
            assert r.headers["Cache-Control"] == "no-store"
            for wrong in ("x.jpg", name[:-4] + ".png", "..%2F..%2Fetc%2Fpasswd", REF.replace("/", "%2F")):
                assert (await client.get(f"/media/{wrong}")).status == 404
            assert (await client.post(f"/media/{name}")).status == 405
    asyncio.run(go())


def test_company_fetches_a_made_file_by_its_ref_only():
    seen = []

    def handler(request):
        seen.append((request.url.path, request.headers["Authorization"]))
        if request.url.path == f"/v1/media/{REF}":
            return httpx.Response(200, content=JPEG)
        return httpx.Response(404, json={"error": "gone"})

    async def go():
        c = bridge.Company(settings())
        c.http = httpx.AsyncClient(base_url="http://api", headers={"Authorization": "Bearer key"},
                                   transport=httpx.MockTransport(handler))
        assert await c.made(REF) == JPEG
        assert await c.made("../../etc/passwd") is None              # never asked for
        assert await c.made("Aa1Bb2Cc3Dd4Ee5Ff6Gg7Hh8/gone.jpg") is None
    asyncio.run(go())
    assert seen == [(f"/v1/media/{REF}", "Bearer key"), ("/v1/media/Aa1Bb2Cc3Dd4Ee5Ff6Gg7Hh8/gone.jpg", "Bearer key")]


def test_a_long_answer_goes_in_pieces():
    async def go():
        b = bridge.Bridge(settings(), FakeGraph(), FakeCompany(answer="So'z " * 600), account_id="999")
        b.handle(dm())
        await settle(b)
        assert len(b.graph.sent) == 3
        assert all(len(t.encode()) <= 1000 for _, t in b.graph.sent)
    asyncio.run(go())


# ---------------------------------------------------------------- the HTTP side

def test_webhook_http():
    async def go():
        s = settings()
        b = bridge.Bridge(s, FakeGraph(), FakeCompany(answer="Salom"), account_id="999")
        async with TestClient(TestServer(bridge.make_app(s, b))) as client:
            q = {"hub.mode": "subscribe", "hub.verify_token": VERIFY, "hub.challenge": "1158201444"}
            r = await client.get("/webhook", params=q)
            assert r.status == 200 and await r.text() == "1158201444"
            r = await client.get("/webhook", params={**q, "hub.verify_token": "wrong"})
            assert r.status == 403
            r = await client.get("/webhook", params={**q, "hub.challenge": "<script>"})
            assert r.status == 403
            body = json.dumps(dm()).encode()
            r = await client.post("/webhook", data=body)
            assert r.status == 403                        # unsigned
            r = await client.post("/webhook", data=body, headers={"X-Hub-Signature-256": sign(body, "wrong")})
            assert r.status == 403
            r = await client.post("/webhook", data=b"{", headers={"X-Hub-Signature-256": sign(b"{")})
            assert r.status == 400
            r = await client.post("/webhook", data=body, headers={"X-Hub-Signature-256": sign(body)})
            assert r.status == 200
            await settle(b)
            assert b.graph.sent == [("111", "Salom")]
            r = await client.get("/")
            assert r.status == 404
            big = b"x" * (bridge.MAX_BODY + 1)
            r = await client.post("/webhook", data=big, headers={"X-Hub-Signature-256": sign(big)})
            assert r.status == 413
    asyncio.run(go())


def test_listens_only_on_loopback():
    assert settings(IG_LISTEN="127.0.0.1:8350").address() == ("127.0.0.1", 8350)
    with pytest.raises(SystemExit):
        settings(IG_LISTEN="0.0.0.0:8350").address()


def test_missing_settings_stop_with_a_message():
    with pytest.raises(SystemExit, match="IG_APP_SECRET"):
        settings(IG_APP_SECRET="").need("IG_ACCESS_TOKEN", "IG_APP_SECRET")


# ---------------------------------------------------------------- the token

def test_token_store(tmp_path):
    path = tmp_path / "token.json"
    store = bridge.TokenStore(path, "first")
    assert store.token == "first" and store.due()
    store.update("refreshed")
    again = bridge.TokenStore(path, "first")              # restarted with the same settings: the refreshed one
    assert again.token == "refreshed" and not again.due()
    new = bridge.TokenStore(path, "second")               # a new token in the settings wins
    assert new.token == "second" and new.due()


def graph_with(handler, tmp_path):
    s = settings(IG_STATE=str(tmp_path))
    g = bridge.Graph(s, bridge.TokenStore(tmp_path / "token.json", s.token))
    g.http = httpx.AsyncClient(base_url=f"{bridge.GRAPH}/{s.version}", transport=httpx.MockTransport(handler))
    return g


def test_graph_errors(tmp_path, monkeypatch):
    async def no_wait(_):
        return None
    monkeypatch.setattr(bridge.asyncio, "sleep", no_wait)
    calls = []

    def handler(request):
        calls.append(request)
        assert request.headers["Authorization"] == "Bearer tok"
        if len(calls) == 1:
            return httpx.Response(400, json={"error": {"code": 613, "message": "rate"}})
        if request.url.path.endswith("/messages"):
            return httpx.Response(200, json={"recipient_id": "111", "message_id": "m1"})
        return httpx.Response(400, json={"error": {"code": 190, "message": "expired"}})

    async def go():
        g = graph_with(handler, tmp_path)
        assert (await g.send_text("111", "hi"))["message_id"] == "m1"          # a rate limit is waited out
        assert json.loads(calls[-1].content) == {"recipient": {"id": "111"}, "message": {"text": "hi"}}
        with pytest.raises(bridge.GraphError) as err:
            await g.me()
        assert err.value.token_bad
    asyncio.run(go())


def test_refresh(tmp_path):
    def handler(request):
        assert request.url.path == "/refresh_access_token"
        assert request.url.params["grant_type"] == "ig_refresh_token"
        return httpx.Response(200, json={"access_token": "new", "token_type": "bearer", "expires_in": 5183944})

    async def go():
        g = graph_with(handler, tmp_path)
        assert (await g.refresh())["access_token"] == "new"
    asyncio.run(go())


def test_facebook_login_reaches_the_account_by_its_id(tmp_path):
    s = settings(IG_ACCESS_TOKEN="EAAsystemuser", IG_USER_ID="17841400000000000")
    assert s.api == "facebook" and s.version == "v25.0"
    assert settings().api == "instagram"                  # an Instagram Login token: the account is /me
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path, dict(request.url.params)))
        assert request.url.host == "graph.facebook.com"
        if request.url.path.endswith("/messages"):
            return httpx.Response(200, json={"recipient_id": "111", "message_id": "m1"})
        if request.url.path.endswith("/subscribed_apps"):
            return httpx.Response(200, json={"success": True})
        return httpx.Response(200, json={"id": "17841400000000000", "username": "shop.uz"})

    async def go():
        g = bridge.Graph(s, bridge.TokenStore(tmp_path / "token.json", s.token))
        g.http = httpx.AsyncClient(base_url=f"{bridge.GRAPH_FACEBOOK}/{s.version}", transport=httpx.MockTransport(handler))
        assert (await g.me())["username"] == "shop.uz"
        await g.subscribe()
        await g.send_text("111", "hi")
    asyncio.run(go())
    assert calls == [("GET", "/v25.0/17841400000000000", {"fields": "id,username"}),
                     ("POST", "/v25.0/17841400000000000/subscribed_apps", {"subscribed_fields": "messages"}),
                     ("POST", "/v25.0/17841400000000000/messages", {})]


def test_a_facebook_token_needs_the_account_id():
    with pytest.raises(SystemExit) as stop:
        settings(IG_ACCESS_TOKEN="EAAsystemuser").need("IG_ACCESS_TOKEN")
    assert "IG_USER_ID" in str(stop.value)


def fb_graph(handler, tmp_path, **values):
    s = settings(IG_ACCESS_TOKEN="EAAsystemuser", IG_USER_ID="17841400000000000", **values)
    g = bridge.Graph(s, bridge.TokenStore(tmp_path / "token.json", s.token))
    g.http = httpx.AsyncClient(base_url=f"{bridge.GRAPH_FACEBOOK}/{s.version}", transport=httpx.MockTransport(handler))
    return g


def test_facebook_usernames_are_read_with_the_pages_token(tmp_path):
    calls = []

    def handler(request):
        calls.append((request.url.path, request.headers["Authorization"]))
        if request.url.path == "/v25.0/1506":
            assert request.url.params["fields"] == "access_token"
            return httpx.Response(200, json={"access_token": "PAGETOK", "id": "1506"})
        if request.headers["Authorization"] != "Bearer PAGETOK":       # what Meta answers the system user's token
            return httpx.Response(400, json={"error": {"code": 100, "message": "The page is not linked to an "
                                                                                "Instagram account"}})
        return httpx.Response(200, json={"username": "ali"})

    async def go():
        g = fb_graph(handler, tmp_path, IG_PAGE_ID="1506")
        assert await g.username("111") == "ali"
        assert await g.username("222") == "ali"                     # the Page's token is looked for once
    asyncio.run(go())
    assert calls == [("/v25.0/1506", "Bearer EAAsystemuser"), ("/v25.0/111", "Bearer PAGETOK"),
                     ("/v25.0/222", "Bearer PAGETOK")]


def test_facebook_finds_the_page_linked_to_the_account(tmp_path):
    def handler(request):
        if request.url.path == "/v25.0/me/accounts":
            return httpx.Response(200, json={"data": [
                {"id": "1", "access_token": "OTHER", "instagram_business_account": {"id": "17841499999999999"}},
                {"id": "2", "access_token": "OURS", "instagram_business_account": {"id": "17841400000000000"}}]})
        assert request.headers["Authorization"] == "Bearer OURS"
        return httpx.Response(200, json={"username": "vali"})

    async def go():
        g = fb_graph(handler, tmp_path)
        assert await g.username("111") == "vali"
    asyncio.run(go())


def test_without_the_page_the_accounts_token_is_tried_and_the_page_looked_for_later(tmp_path):
    looked, pages = [], {"data": []}

    def handler(request):
        if request.url.path == "/v25.0/me/accounts":
            looked.append(1)
            return httpx.Response(200, json=pages)
        token = request.headers["Authorization"].split()[1]
        if token == "EXPIRED":
            return httpx.Response(400, json={"error": {"code": 190, "message": "expired"}})
        return httpx.Response(200, json={"username": "via-" + token})

    async def go():
        g = fb_graph(handler, tmp_path)
        assert await g.username("111") == "via-EAAsystemuser"       # no Page: the account's token, as before
        assert await g.username("111") == "via-EAAsystemuser"
        assert len(looked) == 1                                      # not looked for on every message
        pages["data"] = [{"id": "2", "access_token": "EXPIRED",
                          "instagram_business_account": {"id": "17841400000000000"}}]
        g._page_looked -= bridge.PAGE_RETRY                          # PAGE_RETRY seconds later
        with pytest.raises(bridge.GraphError):
            await g.username("111")                                  # the Page's token no longer works
        pages["data"][0]["access_token"] = "FRESH"
        assert await g.username("111") == "via-FRESH"               # looked for again at once
        assert len(looked) == 3
    asyncio.run(go())


def test_instagram_login_reads_usernames_with_its_own_token(tmp_path):
    calls = []

    def handler(request):
        calls.append((request.url.path, request.headers["Authorization"]))
        return httpx.Response(200, json={"username": "ali"})

    async def go():
        g = graph_with(handler, tmp_path)
        assert await g.page_token() is None
        assert await g.username("111") == "ali"
    asyncio.run(go())
    assert calls == [("/v27.0/111", "Bearer tok")]


def test_company_retries_with_the_same_key_then_a_new_one(monkeypatch):
    async def no_wait(_):
        return None
    monkeypatch.setattr(bridge.asyncio, "sleep", no_wait)
    keys = []

    def handler(request):
        keys.append(request.headers["Idempotency-Key"])
        if len(keys) == 1:
            return httpx.Response(409, json={"error": "in_progress"})
        if len(keys) == 2:
            return httpx.Response(502, json={"error": "llm"})
        return httpx.Response(200, json={"agent": "sales", "answer": "ok"})

    async def go():
        c = bridge.Company(settings())
        c.http = httpx.AsyncClient(base_url="http://api", transport=httpx.MockTransport(handler))
        assert (await c.ask("q", "ig-1", "ig-abcdefgh"))["answer"] == "ok"
        assert keys == ["ig-abcdefgh", "ig-abcdefgh", "ig-abcdefgh:again"]
    asyncio.run(go())


# ---------------------------------------------------------------- voice messages, pictures, gathering

class FakeSenses(bridge.Senses):
    def __init__(self, heard="Harflar 40 santimetr", seen="Do'kon fasadi, 'NON' yozuvi",
                 watched="Yonib turgan 'COFFEE' harflari"):
        super().__init__("")
        self.key, self.heard, self.seen, self.watched, self.calls = "k", heard, seen, watched, []

    @property
    def can_watch(self):
        return True

    async def watch(self, data, suffix, caption=""):
        self.calls.append(("watch", suffix, caption))
        return self.watched

    async def hear(self, data, suffix):
        self.calls.append(("hear", suffix))
        return self.heard

    async def see(self, data, mime, caption=""):
        self.calls.append(("see", mime, caption))
        return self.seen


def media(kind, url="https://lookaside.fbsbx.com/ig_messaging_cdn/?asset_id=1"):
    return [{"type": kind, "payload": {"url": url}}]


async def fake_fetch(url):
    return (b"bytes", "audio/mp4" if "audio" in url else "image/jpeg")


def make_seeing(**values):
    return bridge.Bridge(settings(**values), FakeGraph(), FakeCompany(), account_id="999", senses=FakeSenses(),
                         fetch=fake_fetch)


def test_messages_sent_one_after_another_are_one_question():
    async def go():
        b = make_seeing(IG_GATHER_SEC="0.05")
        b.handle(dm(mid="p1", text=None, attachments=media("image")))
        b.handle(dm(mid="a1", text=None, attachments=media("audio", "https://cdn.fbsbx.com/audio/1.mp4")))
        b.handle(dm(mid="t1", text="Narxi qancha?"))
        await settle(b)
        assert len(b.company.asked) == 1
        text, conversation, key = b.company.asked[0]
        assert conversation == "ig-111" and key == f"ig-{bridge._digest('t1')}"
        assert text.split("\n") == ["[Mijoz rasm yubordi. Rasmda (avtomatik tavsif)]: Do'kon fasadi, 'NON' yozuvi",
                                    "[Ovozli xabar, matnga aylantirildi]: Harflar 40 santimetr", "Narxi qancha?"]
        assert b.senses.calls == [("see", "image/jpeg", ""), ("hear", ".m4a")]
        assert len(b.graph.sent) == 1
    asyncio.run(go())


def test_shared_posts_alone_are_left_to_a_person_videos_and_reels_are_watched():
    async def go():
        b = make_seeing()
        b.handle(dm(mid="s1", text=None, attachments=media("share")))
        b.handle(dm(mid="s3", text=None, attachments=media("story_mention")))
        await settle(b)
        assert b.company.asked == []
        b.handle(dm(mid="v1", text=None, attachments=media("video")))
        b.handle(dm(mid="r1", text="Shundan 1 dona", attachments=media("ig_reel")))
        await settle(b)
        assert [a[0] for a in b.company.asked] == [
            "[Mijoz video yubordi. Videoda (avtomatik tavsif)]: Yonib turgan 'COFFEE' harflari",
            "[Mijoz video yubordi. Videoda (avtomatik tavsif)]: Yonib turgan 'COFFEE' harflari\nShundan 1 dona"]
        b.company.asked.clear()
        b.handle(dm(mid="s2", text="Shundan 2 dona", attachments=media("share")))
        await settle(b)
        assert b.company.asked[0][0] == "[Mijoz post yoki reel yubordi: uni menejer ko'radi]\nShundan 2 dona"
    asyncio.run(go())


def test_what_cannot_be_fetched_or_seen_is_named():
    async def nothing(url):
        return None

    async def go():
        b = bridge.Bridge(settings(), FakeGraph(), FakeCompany(), account_id="999", senses=FakeSenses(), fetch=nothing)
        b.handle(dm(mid="p1", text=None, attachments=media("image")))
        await settle(b)
        assert b.company.asked[0][0] == "[Rasm: ko'rib bo'lmadi]"
    asyncio.run(go())


def test_attachments_come_only_from_meta():
    b = make()

    async def go():
        assert await b._fetch("http://lookaside.fbsbx.com/x") is None          # not HTTPS
        assert await b._fetch("https://example.com/x.jpg") is None            # not Meta's
        assert await b._fetch("https://fbsbx.com.example.com/x") is None
    asyncio.run(go())


def test_voice_file_endings():
    assert bridge._suffix("https://x/a", "audio/mp4") == ".m4a"
    assert bridge._suffix("https://x/a.aac?x=1", "") == ".aac"
    assert bridge._suffix("https://x/a", "") == ".mp4"


def test_a_blank_line_starts_a_new_message():
    async def go():
        b = bridge.Bridge(settings(), FakeGraph(), FakeCompany(answer="Hop.\n\nRazmeri qancha?"), account_id="999")
        b.handle(dm())
        await settle(b)
        assert [t for _, t in b.graph.sent] == ["Hop.", "Razmeri qancha?"]
    asyncio.run(go())
