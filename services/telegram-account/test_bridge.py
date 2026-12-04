"""Tests of the Telegram account bridge, without Telegram, OpenRouter or the company: fakes stand in for all three.

    pip install -r requirements.txt pytest && python -m pytest -q test_bridge.py
"""
import asyncio
import base64
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from telethon.tl.types import User

import bridge


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("TG_API_ID", "1")
    monkeypatch.setenv("TG_API_HASH", "hash")
    monkeypatch.setenv("TG_GATHER_SEC", "0.05")


class FakeCompany:
    def __init__(self):
        self.asked = []

    async def ask(self, text, conversation, key):
        self.asked.append((text, conversation, key))
        return {"agent": "sotuv.head", "answer": "Javob", "media": []}


class FakeClient:
    def __init__(self):
        self.sent, self.read, self.n = [], [], 100

    def action(self, peer, what):
        class Typing:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False
        return Typing()

    async def send_message(self, peer, text, parse_mode=None, link_preview=False):
        self.n += 1
        self.sent.append(text)
        return SimpleNamespace(id=self.n)

    async def send_read_acknowledge(self, peer, max_id=None):
        self.read.append(max_id)

    async def send_file(self, peer, file, **kw):
        self.n += 1
        self.sent.append(("file", getattr(file, "name", file), file.getvalue() if hasattr(file, "getvalue") else None))
        return SimpleNamespace(id=self.n)


class FakeSenses(bridge.Senses):
    def __init__(self, heard="Harflar 40 santimetr bo'lsin", seen="Do'kon fasadi, tepasida 'NON' yozuvi",
                 watched="Vyveska: 'NON' harflarining yarmi yonmayapti, qolgani miltillayapti"):
        super().__init__("")
        self.key, self.heard, self.seen, self.watched, self.calls = "k", heard, seen, watched, []

    @property
    def can_watch(self):
        return True

    async def watch(self, data, suffix, caption=""):
        self.calls.append(("watch", suffix, caption))
        return self.watched

    async def hear(self, data, suffix):
        self.calls.append(("hear", suffix, len(data)))
        return self.heard

    async def see(self, data, mime, caption=""):
        self.calls.append(("see", mime, caption))
        return self.seen


SENDER = User(id=111, first_name="Mijoz", username="mijoz")


def message(mid, text="", kind=None, age_min=0, size=1000, duration=5, ext=".oga", mime="", sender=SENDER):
    flags = {k: None for k in ("sticker", "voice", "audio", "video_note", "photo", "document", "gif", "video", "geo")}
    if kind:
        flags[kind] = object()
    if kind == "document":
        flags["document"] = object()
    file = SimpleNamespace(size=size, duration=duration, ext=ext, mime_type=mime) if kind else None

    async def get_sender():
        return sender

    async def get_input_chat():
        return "peer"

    async def download_media(file=None):
        return b"bytes"

    return SimpleNamespace(id=mid, chat_id=sender.id, raw_text=text, date=datetime.now(timezone.utc) - timedelta(minutes=age_min),
                           file=file, get_sender=get_sender, get_input_chat=get_input_chat,
                           download_media=download_media, **flags)


def make(senses=None):
    return bridge.Bridge(bridge.Settings(), FakeClient(), FakeCompany(), senses)


async def settle(b):
    while b.tasks:
        await asyncio.gather(*list(b.tasks))


def test_messages_sent_one_after_another_are_one_question():
    async def go():
        b = make(FakeSenses())
        await b.incoming(message(1, kind="photo"))
        await b.incoming(message(2, kind="photo", text="Shunaqa qilib bering"))
        await b.incoming(message(3, text="Narxi qancha?"))
        await settle(b)
        assert len(b.company.asked) == 1
        text, conversation, key = b.company.asked[0]
        assert conversation == "tg-111" and key == "tg-111-3"
        lines = text.split("\n")
        assert lines[0].startswith("[Mijoz rasm yubordi. Rasmda (avtomatik tavsif)]: Do'kon fasadi")
        assert "Shunaqa qilib bering" in lines and lines[-1] == "Narxi qancha?"
        assert b.client.sent == ["Javob"] and b.client.read == [3]
        assert [c[0] for c in b.senses.calls] == ["see", "see"]
        assert b.senses.calls[1][2] == "Shunaqa qilib bering"          # the caption goes with its picture
    asyncio.run(go())


def test_a_voice_message_is_heard():
    async def go():
        b = make(FakeSenses())
        await b.incoming(message(5, kind="voice"))
        await settle(b)
        assert b.company.asked[0][0] == "[Ovozli xabar, matnga aylantirildi]: Harflar 40 santimetr bo'lsin"
        assert b.senses.calls == [("hear", ".oga", 5)]
    asyncio.run(go())


def test_what_cannot_be_heard_or_seen_is_named():
    async def go():
        b = make(FakeSenses(heard=None, seen=None))
        await b.incoming(message(6, kind="voice"))
        await b.incoming(message(7, kind="photo"))
        await settle(b)
        assert b.company.asked[0][0] == "[Ovozli xabar: matnga aylantirib bo'lmadi]\n[Rasm: ko'rib bo'lmadi]"
    asyncio.run(go())


def test_a_too_long_voice_message_is_not_sent_to_be_heard():
    async def go():
        b = make(FakeSenses())
        await b.incoming(message(8, kind="voice", duration=3600))
        await settle(b)
        assert b.senses.calls == []
        assert b.company.asked[0][0] == "[Ovozli xabar: matnga aylantirib bo'lmadi]"
    asyncio.run(go())


def test_without_the_key_voice_and_pictures_are_left_to_a_person():
    async def go():
        b = make()                                        # no OPENROUTER_API_KEY
        await b.incoming(message(9, kind="voice"))
        await b.incoming(message(10, kind="photo"))
        await b.incoming(message(11, kind="sticker"))
        await settle(b)
        assert b.company.asked == [] and b.client.sent == []
        await b.incoming(message(12, kind="photo", text="Narxi?"))   # a caption is still a question
        await settle(b)
        assert b.company.asked[0][0] == "[Mijoz rasm yubordi: uni menejer ko'radi]\nNarxi?"
    asyncio.run(go())


def test_videos_files_and_old_messages():
    async def go():
        b = make()                                        # no key: a video alone is a person's
        await b.incoming(message(13, kind="video"))
        await settle(b)
        assert b.company.asked == []
        await b.incoming(message(14, text="Eski savol", age_min=600))
        await settle(b)
        assert b.company.asked == []                      # older than TG_MAX_AGE_MIN
        await b.incoming(message(15, kind="document", mime="application/pdf", text="Logotip"))
        await settle(b)
        assert b.company.asked[0][0] == "[Mijoz fayl yubordi: uni menejer ko'radi]\nLogotip"
    asyncio.run(go())


def test_a_picture_sent_as_a_file_is_seen():
    async def go():
        b = make(FakeSenses())
        await b.incoming(message(16, kind="document", mime="image/png"))
        await settle(b)
        assert b.senses.calls == [("see", "image/png", "")]
    asyncio.run(go())


def test_one_at_a_time_without_gathering(monkeypatch):
    monkeypatch.setenv("TG_GATHER_SEC", "0")

    async def go():
        b = make()
        await b.incoming(message(17, text="Salom"))
        await b.incoming(message(18, text="Narxi?"))
        await settle(b)
        assert [a[0] for a in b.company.asked] == ["Salom", "Narxi?"]
    asyncio.run(go())


def test_a_person_answering_quiets_the_agents():
    async def go():
        b = make()
        b.quiet_until[111] = bridge._now() + timedelta(minutes=5)
        await b.incoming(message(19, text="Narxi?"))
        await settle(b)
        assert b.company.asked == []
    asyncio.run(go())


def test_audio_without_ffmpeg_goes_as_recorded(monkeypatch):
    monkeypatch.setattr(bridge.shutil, "which", lambda name: None)
    assert asyncio.run(bridge.as_mp3(b"x", ".oga")) == (b"x", "ogg")
    assert asyncio.run(bridge.as_mp3(b"x", ".xyz")) == (b"x", "")


def test_a_blank_line_starts_a_new_message():
    async def go():
        b = make()
        b.company.ask = lambda *a: _reply("Hop.\n\nRazmeri qancha?")
        await b.incoming(message(20, text="Salom"))
        await settle(b)
        assert b.client.sent == ["Hop.", "Razmeri qancha?"]
    asyncio.run(go())


async def _reply(answer):
    return {"agent": "sotuv.head", "answer": answer, "media": []}


def test_a_video_is_watched():
    async def go():
        b = make(FakeSenses())
        await b.incoming(message(21, kind="video", ext=".mp4", text="shu ishlamayapti"))
        await b.incoming(message(22, kind="video_note", ext=".mp4"))
        await b.incoming(message(23, kind="video", ext=".mp4", duration=3600))     # longer than TG_VIDEO_MAX_SEC
        await settle(b)
        lines = b.company.asked[0][0].split("\n")
        assert lines[0] == "[Mijoz video yubordi. Videoda (avtomatik tavsif)]: Vyveska: 'NON' harflarining yarmi " \
                           "yonmayapti, qolgani miltillayapti"
        assert lines[1] == "shu ishlamayapti"
        assert lines[-1] == "[Video: ko'rib bo'lmadi]"
        assert b.senses.calls == [("watch", ".mp4", "shu ishlamayapti"), ("watch", ".mp4", "")]
    asyncio.run(go())


@pytest.mark.skipif(not (bridge.shutil.which("ffmpeg") and bridge.shutil.which("ffprobe")), reason="needs ffmpeg")
def test_frames_and_sound_are_taken_from_a_real_video(tmp_path):
    import subprocess
    clip = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=3:size=320x240:rate=10",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-shortest", "-pix_fmt", "yuv420p", str(clip)],
                   check=True)
    pictures, sound = asyncio.run(bridge.video_parts(clip.read_bytes(), ".mp4"))
    assert len(pictures) == bridge.FRAMES and all(p[:2] == b"\xff\xd8" for p in pictures)   # JPEG
    assert sound and len(sound) > 1000
    silent = tmp_path / "silent.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=2:size=160x120:rate=5",
                    "-pix_fmt", "yuv420p", str(silent)], check=True)
    pictures, sound = asyncio.run(bridge.video_parts(silent.read_bytes(), ".mp4"))
    assert pictures and sound is None
    assert asyncio.run(bridge.video_parts(b"not a video", ".mp4")) == ([], None)


JPEG = b"\xff\xd8\xff\xe0" + b"0" * 64
REF = "Ab3dEf6hIj9kLm2nOp5qRs8tUv1w/picture.jpg"


def test_a_picture_the_company_made_is_fetched_and_sent_as_a_picture():
    async def go():
        b = make()
        fetched = []

        async def media(ref):
            fetched.append(ref)
            return {REF: JPEG, "Zz3dEf6hIj9kLm2nOp5qRs8tUv1w/list.jpg": b"name,phone"}.get(ref)

        async def answer(*a):
            return {"agent": "marketing.seller", "answer": "Mana, taxminiy ko'rinishi.", "media": [
                {"kind": "photo", "ref": REF},
                {"kind": "photo", "ref": "Zz3dEf6hIj9kLm2nOp5qRs8tUv1w/list.jpg"},   # not a picture: not sent
                {"kind": "photo", "ref": "../../etc/passwd"},                         # never asked for
                {"kind": "photo", "path": "/tmp/agentco-files/x/picture.jpg"}]}     # a path is never sent
        b.company.media, b.company.ask = media, answer
        await b.incoming(message(30, text="Vyveska qanday ko'rinadi?"))
        await settle(b)
        assert b.client.sent == ["Mana, taxminiy ko'rinishi.", ("file", "picture.jpg", JPEG)]   # the text, then it
        assert fetched == [REF, "Zz3dEf6hIj9kLm2nOp5qRs8tUv1w/list.jpg"]
    asyncio.run(go())


def test_the_api_client_fetches_a_made_file_only_by_a_reference():
    import httpx

    async def go():
        seen = []

        def handler(request):
            seen.append((request.url.path, request.headers.get("authorization")))
            return httpx.Response(200, content=JPEG) if request.url.path == f"/v1/media/{REF}" else httpx.Response(404)
        company = bridge.Company(bridge.Settings())
        company.http = httpx.AsyncClient(base_url="http://127.0.0.1:8300", transport=httpx.MockTransport(handler),
                                         headers={"Authorization": "Bearer k"})
        assert await company.media(REF) == JPEG
        assert await company.media("../../etc/passwd") is None and await company.media("") is None
        assert seen == [(f"/v1/media/{REF}", "Bearer k")]
    asyncio.run(go())


# ---------------------------------------------------------------- the seller desk (TG_DESK_URL)

class DeskClient(FakeClient):
    """Telethon as far as the desk's door uses it."""

    def __init__(self):
        super().__init__()
        self.typing, self.files = [], {}

    async def get_input_entity(self, chat):
        if chat == 404:
            raise ValueError("Could not find the input entity")
        return f"peer{chat}"

    async def send_message(self, peer, text, parse_mode=None, link_preview=False):
        if peer == "peer666":
            raise bridge.errors.UserIsBlockedError(request=None)
        return await super().send_message(peer, text, parse_mode, link_preview)

    async def __call__(self, request):
        self.typing.append(request)

    async def get_messages(self, peer, ids=None):
        data = self.files.get((peer, ids))
        if data is None:
            return None
        async def download_media(file=None):
            return data
        return SimpleNamespace(media=True, file=SimpleNamespace(size=len(data), mime_type="image/jpeg"),
                               download_media=download_media)


def desk_settings(monkeypatch, **env):
    monkeypatch.setenv("TG_DESK_URL", "http://127.0.0.1:8300/webhook/telegram-account")
    monkeypatch.setenv("TELEGRAM_ACCOUNT_SECRET", "s3cret-s3cret-s3cret")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return bridge.Settings()


class FakeDesk:
    def __init__(self, answers=(200,)):
        self.got, self.answers = [], list(answers)

    def __call__(self, request):
        import json as _json
        import httpx
        self.got.append((request.headers.get("authorization"), _json.loads(request.content)))
        return httpx.Response(self.answers.pop(0) if len(self.answers) > 1 else self.answers[0])


def link_with(s, desk):
    import httpx
    http = httpx.AsyncClient(transport=httpx.MockTransport(desk), headers={"Authorization": f"Bearer {s.secret}"})
    return bridge.DeskLink(s, DeskClient(), http)


def test_a_message_reaches_the_desk_in_the_bot_apis_shape(monkeypatch):
    async def go():
        s, desk = desk_settings(monkeypatch), FakeDesk()
        link = link_with(s, desk)
        await link.incoming(message(50, text="Salom, vyveska kerak"))
        photo = message(51, text="shu fasadga", kind="photo", size=2000)
        await link.incoming(photo)
        voice = message(52, kind="voice", duration=7, mime="audio/ogg")
        await link.incoming(voice)
        await link.incoming(message(53, text="bot", sender=User(id=9, first_name="Bot", bot=True)))   # never a bot
        auth, first = desk.got[0]
        assert auth == "Bearer s3cret-s3cret-s3cret" and len(desk.got) == 3
        m = first["message"]
        assert m["message_id"] == 50 and m["chat"] == {"id": 111, "type": "private"} and m["text"] == "Salom, vyveska kerak"
        assert m["from"]["username"] == "mijoz" and m["from"]["first_name"] == "Mijoz" and not m["from"]["is_bot"]
        p = desk.got[1][1]["message"]
        assert p["photo"] == [{"file_id": "111:51", "file_size": 2000}] and p["caption"] == "shu fasadga" and "text" not in p
        assert desk.got[2][1]["message"]["voice"] == {"file_id": "111:52", "duration": 7, "mime_type": "audio/ogg"}
        assert link.last_in[111] == 52
    asyncio.run(go())


def test_the_desk_is_tried_again_and_a_message_it_refuses_is_dropped(monkeypatch):
    async def go():
        monkeypatch.setattr(bridge.asyncio, "sleep", _no_wait)
        s = desk_settings(monkeypatch)
        desk = FakeDesk([503, 503, 200])
        link = link_with(s, desk)
        assert await link.hand_over({"message": {}}, "x") is True and len(desk.got) == 3
        assert await link_with(s, FakeDesk([400])).hand_over({"message": {}}, "x") is False
        with pytest.raises(SystemExit):
            await link_with(s, FakeDesk([401])).hand_over({"message": {}}, "x")
    asyncio.run(go())


async def _no_wait(*a, **k):
    return None


def test_what_staff_write_by_hand_is_told_and_the_desks_own_words_are_not(monkeypatch):
    async def go():
        s, desk = desk_settings(monkeypatch), FakeDesk()
        link = link_with(s, desk)
        link.ours.add(70)
        await link.outgoing(SimpleNamespace(id=70, chat_id=111, raw_text="the desk's own answer"))
        await link.outgoing(SimpleNamespace(id=71, chat_id=111, raw_text="Men o'zim javob beraman"))

        voice = message(73, kind="voice", duration=3, mime="audio/ogg")
        await link.outgoing(voice)                                                          # a voice message by hand
        assert desk.got[-1][1]["outgoing"]["media"] == {"voice": {"file_id": "111:73", "duration": 3, "mime_type": "audio/ogg"}}

        async def a_bot():
            return User(id=222, first_name="Coo", bot=True)
        await link.outgoing(SimpleNamespace(id=72, chat_id=222, raw_text="/start", get_chat=a_bot))   # never a bot's chat
        assert desk.got[0][1] == {"outgoing": {"chat": 111, "message_id": 71, "text": "Men o'zim javob beraman"}}
        assert len(desk.got) == 2                                                           # nothing of the bot's chat
    asyncio.run(go())


def test_the_desks_door_sends_texts_pictures_typing_and_files_only_with_the_secret(monkeypatch):
    async def go():
        s = desk_settings(monkeypatch)
        link = link_with(s, FakeDesk())
        ok = "Bearer s3cret-s3cret-s3cret"
        assert (await link.answer("POST", "/send", {}, {"chat": "111", "text": "x"}, "Bearer wrong"))[0] == 401
        link.last_in[111] = 52
        status, out, _ = await link.answer("POST", "/send", {}, {"chat": "111", "text": "Taxminan narxi mana shu."}, ok)
        assert status == 200 and out["ids"] == [101] and link.client.sent == ["Taxminan narxi mana shu."]
        assert 101 in link.ours and link.client.read == [52]                 # read once answered
        status, out, _ = await link.answer("POST", "/photo", {}, {"chat": "111", "data": base64.b64encode(JPEG).decode()}, ok)
        assert status == 200 and link.client.sent[-1] == ("file", "picture.jpg", JPEG) and out["ids"][0] in link.ours
        assert (await link.answer("POST", "/photo", {}, {"chat": "111", "data": base64.b64encode(b"<html>").decode()}, ok))[0] == 404
        assert (await link.answer("POST", "/typing", {}, {"chat": "111"}, ok))[0] == 200 and len(link.client.typing) == 1
        link.client.files[("peer111", 51)] = JPEG
        status, data, mime = await link.answer("GET", "/file", {"ref": "111:51"}, {}, ok)
        assert status == 200 and data == JPEG and mime == "image/jpeg"
        assert (await link.answer("GET", "/file", {"ref": "111:99"}, {}, ok))[1] == {"error": "expired"}
        assert (await link.answer("POST", "/send", {}, {"chat": "666", "text": "x"}, ok))[1]["error"] == "blocked"
        assert (await link.answer("POST", "/send", {}, {"chat": "404", "text": "x"}, ok))[0] == 404
        assert (await link.answer("GET", "/nothing", {}, {}, ok))[0] == 404
    asyncio.run(go())
