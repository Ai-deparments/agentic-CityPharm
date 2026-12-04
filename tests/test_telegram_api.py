"""A Bot API server of our own (agentco/telegram_api.py, docs/fronts.md → Big files): every Telegram call of the company
goes to the server it names, files of up to 2000 MB are copied from this machine's disk instead of downloaded, and a
photo or video sent in a chat reaches the targetologist through the company's videos/ (kept on our disk, gone after
SENT_DAYS)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest
import yaml

from agentco import companydata, telegram_api
from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime import telegram as tg
from agentco.runtime.api import CompanyAPI
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.scheduler import SENT_DAYS, forget_sent_videos
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
OWNER = 1
MP4 = b"\0\0\0\x18ftypmp42" + b"0" * 100
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 100
OURS = "http://127.0.0.1:8081"


@pytest.fixture()
def folder(tmp_path, monkeypatch):
    company = tmp_path / "client-demo"
    company.mkdir()
    monkeypatch.setenv("COMPANY_DIR", str(company))
    monkeypatch.setenv("COMPANY_LANGUAGE", "en")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-secret-key")
    monkeypatch.delenv(telegram_api.NAME, raising=False)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    return company


def company(folder, studio="mock", video="video-studio"):
    cat = load_catalog(ROOT / "marketplace")
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["departments"]["marketing"] = True
    cfg["connectors"].update({"social": {"use": "instagram", "mode": "mock"}, "ads": {"use": "meta-ads", "mode": "real"},
                              "video": {"use": video, "mode": studio}})
    cfg["people"] = [{"name": "Otabek", "telegram_id": OWNER, "owner": True}]
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    engine = Engine(org, ScriptedLLM([]), Store(), packages_path=[], notifier=lambda to, text: None, company_dir=folder)
    return engine, CompanyAPI(engine, folder, owner_chat=str(OWNER))


def gateway(engine, api, served=None):
    """A front whose Bot API answers getFile with `served` (a server of our own: the file's place on this disk)."""
    gw = tg.TelegramGateway(engine, "123:secret", owner_chat=str(OWNER), api=api)
    sent = []

    def call(method, **p):
        sent.append((method, p))
        if method == "getFile":
            return {"file_path": str(served) if served else f"videos/{p['file_id']}.mp4"}
        return {"message_id": len(sent)}
    gw.me, gw.call = {"username": "demo_bot"}, call
    return gw, sent


def message(text=None, n=9, **more):
    return {"message_id": n, "chat": {"id": OWNER, "type": "private"}, "from": {"id": OWNER, "first_name": "Otabek"},
            **({"text": text} if text else {}), **more}


def dm(gw, msg, n=1):
    gw.handle_updates([{"update_id": n, "message": msg}], wait=True)


def said(sent):
    return [str(p.get("text")) for m, p in sent if m == "sendMessage"][-1]


WHAT_VIDEO = "🎞 Video olindi. Bu video bilan nima qilay?"     # a video alone: asked at once what to do with it


def buttons(sent):
    """The buttons under the last message: [(text, callback_data)]."""
    last = [p for m, p in sent if m == "sendMessage"][-1]
    return [(b["text"], b["callback_data"]) for row in (last.get("reply_markup") or {}).get("inline_keyboard") or [] for b in row]


def served_video(tmp_path, megabytes):
    """A video as a server of our own keeps it: in a folder named after the bot's token."""
    path = tmp_path / "telegram-bot-api" / "123-secret" / "videos" / "file_0.mp4"
    path.parent.mkdir(parents=True)
    with open(path, "wb") as f:
        f.write(MP4)
        f.truncate(megabytes * 2 ** 20)
    return path


# ------------------------------------------------------------------ the setting

def test_only_a_server_on_this_machine_may_be_named():
    assert telegram_api.checked("") == "" and telegram_api.checked(None) == ""
    assert telegram_api.checked(" http://127.0.0.1:8081/ ") == OURS
    assert telegram_api.checked("http://localhost:8081") == "http://localhost:8081"
    for bad in ("http://10.0.0.5:8081", "https://api.telegram.org", "http://127.0.0.1:8081/bot", "ftp://127.0.0.1",
                "http://user:pw@127.0.0.1:8081", "http://127.0.0.1:8081?x=1", "127.0.0.1:8081", "http://127.0.0.1:99999"):
        with pytest.raises(telegram_api.ApiUrlError):
            telegram_api.checked(bad)


def test_the_server_is_read_from_the_environment_else_the_companys_env(tmp_path, monkeypatch):
    monkeypatch.delenv(telegram_api.NAME, raising=False)
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    assert telegram_api.root() == telegram_api.CLOUD and not telegram_api.local()
    assert telegram_api.file_limit() == 20 * 2 ** 20 and telegram_api.upload_limit() == 50 * 2 ** 20
    (tmp_path / ".env").write_text(f"{telegram_api.NAME}={OURS}\n")              # the web pages have it only there
    assert telegram_api.root() == OURS and telegram_api.local()
    assert telegram_api.file_limit() == telegram_api.upload_limit() == 2000 * 2 ** 20
    assert telegram_api.root({telegram_api.NAME: ""}) == telegram_api.CLOUD          # what a caller's env says wins
    monkeypatch.setenv(telegram_api.NAME, "")
    assert telegram_api.root() == telegram_api.CLOUD                                # then this process's environment
    monkeypatch.delenv(telegram_api.NAME)
    os.utime(tmp_path / ".env", (time.time() + 5,) * 2)
    (tmp_path / ".env").write_text("OTHER=1\n")
    os.utime(tmp_path / ".env", (time.time() + 10,) * 2)
    assert telegram_api.root() == telegram_api.CLOUD                                # a changed .env is read again


def test_a_command_takes_its_companys_server(tmp_path, monkeypatch):
    monkeypatch.setenv(telegram_api.NAME, "")                                       # recorded, so what adopt() sets is
    monkeypatch.delenv(telegram_api.NAME)                                           # taken away after: later tests see the cloud
    (tmp_path / ".env").write_text(f"{telegram_api.NAME}={OURS}\n")
    telegram_api.adopt(tmp_path)
    assert os.environ[telegram_api.NAME] == OURS


def test_every_call_and_upload_goes_to_the_named_server(monkeypatch):
    urls = []

    class Answer:
        status_code = 200

        def json(self):
            return {"ok": True, "result": {"id": 7}}
    monkeypatch.setattr(tg.httpx, "post", lambda url, **kw: urls.append(url) or Answer())
    monkeypatch.delenv(telegram_api.NAME, raising=False)
    monkeypatch.delenv("COMPANY_DIR", raising=False)
    tg.tg_call("123:secret", "getMe")
    monkeypatch.setenv(telegram_api.NAME, OURS)
    tg.tg_call("123:secret", "getMe")
    tg.tg_upload("123:secret", "sendVideo", {"chat_id": 1}, {"video": ("v.mp4", b"x", "video/mp4")})
    assert urls == ["https://api.telegram.org/bot123:secret/getMe", f"{OURS}/bot123:secret/getMe",
                    f"{OURS}/bot123:secret/sendVideo"]
    monkeypatch.setenv(telegram_api.NAME, "http://203.0.113.9:8081")                  # never quietly the cloud
    with pytest.raises(telegram_api.ApiUrlError):
        tg.tg_call("123:secret", "getMe")


def test_the_sellers_bot_reads_a_file_from_this_disk(tmp_path, monkeypatch):
    from agentco.apps.seller import channels
    photo = tmp_path / "123-secret" / "photos" / "file_1.jpg"
    photo.parent.mkdir(parents=True)
    photo.write_bytes(b"\xff\xd8\xff" + b"0" * 10)
    monkeypatch.setattr(channels, "tg_call", lambda token, method, **p: {"file_path": str(photo)})
    env = {"SELLER_BOT_TOKEN": "123:secret", telegram_api.NAME: OURS}
    assert channels.tg_file(env, "f1") == (photo.read_bytes(), "image/jpeg")
    photo.write_bytes(b"0" * (channels.MAX_MEDIA + 1))
    with pytest.raises(channels.SendError) as refused:
        channels.tg_file(env, "f1")
    assert refused.value.code == "too_big"


# ------------------------------------------------------------------ files from a server of our own

def test_a_file_is_copied_from_the_servers_disk_never_beyond_the_limit(folder, tmp_path, monkeypatch):
    monkeypatch.setenv(telegram_api.NAME, OURS)
    engine, api = company(folder)
    gw, _ = gateway(engine, api)
    served = served_video(tmp_path, 3)
    dest = tmp_path / "copy.mp4"
    assert gw.save_file(str(served), dest, 5 * 2 ** 20) == 3 * 2 ** 20 and dest.read_bytes() == served.read_bytes()
    assert os.stat(dest).st_ino == os.stat(served).st_ino and served.exists()      # a second name, not a copy
    served.unlink()                                                                 # the server's hours are up: ours stays
    assert dest.stat().st_size == 3 * 2 ** 20
    served = served_video(tmp_path / "again", 3)
    with pytest.raises(telegram_api.TooBig):
        gw.save_file(str(served), tmp_path / "no.mp4", 2 * 2 ** 20)
    assert gw.fetch_file(str(served))[:8] == MP4[:8]
    with pytest.raises(OSError):
        gw.save_file(str(tmp_path / "gone.mp4"), tmp_path / "no.mp4", 5 * 2 ** 20)
    monkeypatch.delenv(telegram_api.NAME)                                           # through the cloud a path is a download
    monkeypatch.setattr(gw, "fetch_file", lambda path: b"downloaded " + path.encode())
    assert gw.save_file("videos/file_0.mp4", dest, 5 * 2 ** 20) == len(b"downloaded videos/file_0.mp4")


def test_a_big_video_reaches_the_targetologist_from_the_servers_disk(folder, tmp_path, monkeypatch):
    monkeypatch.setenv(telegram_api.NAME, OURS)
    engine, api = company(folder)                                                   # ads for real, no video studio
    assert api.video_takers("main", None) == {"video": "marketing.ads"}                # a photo stays a paper to read
    served = served_video(tmp_path, 30)                                             # more than the cloud gives a bot
    gw, sent = gateway(engine, api, served)
    asked = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda fid, text, **kw: asked.append((text, kw.get("agent"))) or original(fid, text, **kw))
    dm(gw, message(video={"file_id": "big", "file_size": 30 * 2 ** 20, "duration": 40}))
    assert ("getFile", {"file_id": "big", "http_timeout": telegram_api.GET_FILE_WAIT}) in sent   # the whole file waited for
    kept = list((folder / "videos").iterdir())
    assert len(kept) == 1 and kept[0].stat().st_size == 30 * 2 ** 20 and CompanyAPI.SENT_PATTERN.fullmatch(kept[0].name)
    assert served.exists() and asked == [] and said(sent).startswith(WHAT_VIDEO)      # asked what to do; no model yet
    assert ("🎯 Reklama (target) qilish", "do:ad:video") in buttons(sent)
    if os.name == "posix":
        assert (os.stat(kept[0]).st_mode & 0o777) == 0o600 and (os.stat(folder / "videos").st_mode & 0o777) == 0o700
    engine.llm = ScriptedLLM(["Reklama tayyorlayman."])
    dm(gw, message("shu videodan reklama qil", n=10), n=2)
    text, agent = asked[-1]
    assert agent == "marketing.ads" and kept[0].name in text and "videos/ folder" in text and "40 s" in text
    assert "only what the person asks" in text
    dm(gw, message("yana", n=11), n=3)
    assert kept[0].name not in asked[-1][0]                                         # told once
    assert "123:secret" not in json.dumps(engine.store.query("SELECT detail FROM audit") if hasattr(engine.store, "query") else [])


def test_what_is_too_big_for_the_server_in_use_is_refused_in_words(folder, tmp_path, monkeypatch):
    engine, api = company(folder)
    gw, sent = gateway(engine, api)
    dm(gw, message(video={"file_id": "a", "file_size": 30 * 2 ** 20}))
    assert "30 MB" in said(sent) and "20 MB" in said(sent) and not ("getFile", {"file_id": "a"}) in sent
    monkeypatch.setenv(telegram_api.NAME, OURS)
    dm(gw, message(n=10, video={"file_id": "b", "file_size": 2100 * 2 ** 20}), n=2)
    assert "2000 MB" in said(sent) and not list((folder / "videos").glob("*"))
    served = served_video(tmp_path, 1)
    gw2, sent2 = gateway(engine, api, served)
    monkeypatch.setattr(telegram_api, "LOCAL_LIMIT", 2 ** 19)                       # the size Telegram told was wrong
    dm(gw2, message(n=11, video={"file_id": "c", "file_size": 100}), n=3)
    assert "MB" in said(sent2) and not list((folder / "videos").glob("*"))             # no piece left behind


def test_a_chat_switched_to_the_targetologist_keeps_its_video_for_an_ad(folder, tmp_path, monkeypatch):
    engine, api = company(folder, studio="real")
    assert api.video_takers("main", None)["video"] == "marketing.montage"           # the studio first
    gw, sent = gateway(engine, api)
    monkeypatch.setattr(gw, "fetch_file", lambda path: MP4)
    dm(gw, message(video={"file_id": "v1", "file_size": 100}))
    assert len(list((folder / "video" / "inbox").iterdir())) == 1 and not (folder / "videos").exists()
    gw._kept.clear()
    gw._current[str(OWNER)] = ("marketing.ads", time.time())                        # "/ads": the chat is the targetologist's,
    gw._chosen.add(str(OWNER))                                                      # by the person's own choice
    dm(gw, message(n=10, video={"file_id": "v2", "file_size": 100}), n=2)
    assert len(list((folder / "videos").iterdir())) == 1
    assert gw._studio_agent(str(OWNER), "", None, {"name": "Otabek"}) == "marketing.ads"
    assert "videos/ folder" in gw._kept_note(str(OWNER), "marketing.ads", None, {"name": "Otabek"})
    assert api.sent_folder("marketing.smm", "video") is None


def test_a_photo_reaches_the_targetologist_only_in_a_chat_switched_to_it(folder, monkeypatch):
    engine, api = company(folder)
    gw, sent = gateway(engine, api)
    monkeypatch.setattr(gw, "fetch_file", lambda path: JPEG)
    dm(gw, message(photo=[{"file_id": "receipt", "file_size": 100}]))
    assert not (folder / "videos").exists()                                         # not kept for an ad
    gw._current[str(OWNER)] = ("marketing.ads", time.time())                        # the person's own "/ads"
    gw._chosen.add(str(OWNER))
    dm(gw, message(n=10, photo=[{"file_id": "banner", "file_size": 100}]), n=2)
    assert len(list((folder / "videos").iterdir())) == 1
    assert said(sent).startswith("🖼 Rasm olindi. Bu rasm bilan nima qilay?") and ("🎯 Reklama (target) qilish",
                                                                                 "do:ad:photo") in buttons(sent)


def test_video_watching_alone_is_no_studio_a_video_still_goes_to_the_targetologist(folder):
    engine, api = company(folder, studio="real", video="video-watch")              # it answers the studio's tools "not here"
    assert "open_source" in engine.connector_tools["video"]
    assert api.video_takers("main", None) == {"video": "marketing.ads"}
    assert api.sent_folder("marketing.montage", "video") is None


def test_a_sent_video_and_whom_the_chat_talks_to_outlive_a_restart(folder, monkeypatch):
    engine, api = company(folder)
    gw, sent = gateway(engine, api)
    monkeypatch.setattr(gw, "fetch_file", lambda path: MP4)
    dm(gw, message(video={"file_id": "v", "file_size": 100, "duration": 55}))         # a front made for one message:
    assert not (folder / "run").exists()                                            # nothing written
    gw.remember_chats()
    dm(gw, message(n=10, video={"file_id": "w", "file_size": 100, "duration": 55}), n=2)
    saved = folder / "run" / "telegram-main-chats.json"
    assert saved.exists() and "Otabek" not in saved.read_text() and "-video.mp4" in saved.read_text()
    if os.name == "posix":
        assert (os.stat(saved).st_mode & 0o777) == 0o600
    gw2, _ = gateway(engine, api)                                                   # the runtime restarted
    gw2.remember_chats()
    assert gw2._studio_agent(str(OWNER), "endi ko'r", None, {"name": "Otabek"}) == "marketing.ads"
    note = gw2._kept_note(str(OWNER), "marketing.ads", None, {"name": "Otabek"})
    assert note.count("-video.mp4") == 2 and "videos/ folder" in note
    os.utime(saved, (time.time() - 25 * 3600,) * 2)                                 # a day later: forgotten
    gw3, _ = gateway(engine, api)
    gw3.remember_chats()
    assert gw3._kept == {} and gw3._current == {}


def test_a_sent_video_is_remembered_for_days_and_a_reply_to_it_brings_it_back(folder, monkeypatch):
    engine, api = company(folder)
    gw, _ = gateway(engine, api)
    monkeypatch.setattr(gw, "fetch_file", lambda path: MP4)
    gw.remember_chats()
    dm(gw, message(n=9, video={"file_id": "v", "file_size": 100, "duration": 40}))
    name = next(iter((folder / "videos").iterdir())).name
    saved = folder / "run" / "telegram-main-chats.json"
    os.utime(saved, (time.time() - 30 * 3600,) * 2)                                 # the next day, after a restart
    gw2, sent2 = gateway(engine, api)
    gw2.remember_chats()
    assert gw2._kept == {} and gw2._current == {}                                    # those were a day's
    assert [(f["name"], f["mid"]) for f in gw2._files[str(OWNER)]] == [(name, 9)]    # the file is remembered
    asked = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda fid, text, **kw: asked.append((text, kw.get("agent"))) or original(fid, text, **kw))
    engine.llm = ScriptedLLM(["Ha, tayyorlayman."])
    reply = {"message_id": 9, "from": {"id": OWNER}, "video": {"file_id": "v", "file_size": 100}}
    dm(gw2, message("shundan target qil", n=20, reply_to_message=reply), n=2)
    text, agent = asked[-1]
    assert agent == "marketing.ads" and name in text and "shundan target qil" in text  # the words come with that file
    stale = dict(gw2._files[str(OWNER)][0], at=time.time() - 8 * 86400)
    gw2._files[str(OWNER)] = [stale]
    gw2._save_chats()
    gw3, _ = gateway(engine, api)
    gw3.remember_chats()
    assert gw3._files == {}                                                          # a week later: forgotten


def test_a_reply_to_a_file_never_kept_keeps_it_when_the_words_are_about_it(folder, monkeypatch):
    engine, api = company(folder)
    gw, _ = gateway(engine, api)
    monkeypatch.setattr(gw, "fetch_file", lambda path: MP4)
    asked = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda fid, text, **kw: asked.append((text, kw.get("agent"))) or original(fid, text, **kw))
    engine.llm = ScriptedLLM(["Ko'raman."])
    old = {"message_id": 3, "from": {"id": OWNER}, "video": {"file_id": "old", "file_size": 100}}
    dm(gw, message("rahmat", n=20, reply_to_message=old))
    assert not (folder / "videos").exists()                                          # words about something else
    engine.llm = ScriptedLLM(["Ko'raman."])
    dm(gw, message("shu videodan reklama qil", n=21, reply_to_message=old), n=2)
    kept = list((folder / "videos").iterdir())
    assert len(kept) == 1 and asked[-1][1] == "marketing.ads" and kept[0].name in asked[-1][0]


def test_words_about_a_video_bring_the_recent_ones_and_the_answer_shows_the_one_it_names(folder, monkeypatch):
    engine, api = company(folder)
    gw, sent = gateway(engine, api)
    monkeypatch.setattr(gw, "fetch_file", lambda path: MP4)
    dm(gw, message(n=9, video={"file_id": "v", "file_size": 100, "duration": 40}))
    name = next(iter((folder / "videos").iterdir())).name
    gw._kept.clear()
    gw._current.clear()                                                              # told already; the usual agent again
    asked = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda fid, text, **kw: asked.append(text) or original(fid, text, **kw))
    engine.llm = ScriptedLLM(["Salom!"])
    dm(gw, message("salom", n=10), n=2)
    assert name not in asked[-1]                                                     # nothing about a video: no list
    engine.llm = ScriptedLLM([f"Shu videomi: {name}? Ha desangiz, post tayyorlayman."])
    dm(gw, message("kechagi videodan post qil", n=11), n=3)
    assert name in asked[-1] and "Photos and videos this chat sent" in asked[-1] and "40 s" in asked[-1]
    answer = [p for m, p in sent if m == "sendMessage"][-1]
    assert answer["reply_parameters"]["message_id"] == 9                            # "this one?" shows the video itself
    assert name not in answer["text"] and ("this video" in answer["text"] or "shu video" in answer["text"])


def asking(api, monkeypatch):
    asked = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda fid, text, **kw: asked.append((text, kw.get("agent"))) or original(fid, text, **kw))
    return asked


def test_words_then_the_video_they_speak_of_are_one_question(folder, monkeypatch):
    """The owner, 2026-11-25: «birinchi text jo'natib keyin video jo'natganimda birdaniga birinchi textga javob berdi,
    keyin videoni oldim endi nima qilay dedi». Words that say a video is coming wait for it; the video that comes
    while they wait goes with them, once, to the agent whose tools take it."""
    import threading
    from collections import deque
    engine, api = company(folder)
    gw, sent = gateway(engine, api)
    monkeypatch.setattr(gw, "fetch_file", lambda path: MP4)
    monkeypatch.setattr(tg, "FILE_WAIT", 2.0)
    asked = asking(api, monkeypatch)
    engine.llm = ScriptedLLM(["Reklama tayyorlayman."])
    video = message(n=10, video={"file_id": "v", "file_size": 100, "duration": 30})
    gw._waiting[str(OWNER)] = deque([(None, video)])                             # already here when the words are read
    gw._answer(message("Men yuborgan videoni dark post qilib reklama qil, kuniga 1 USD", n=9))
    [kept] = list((folder / "videos").iterdir())
    assert len(asked) == 1 and asked[0][1] == "marketing.ads"
    assert asked[0][0].startswith("Men yuborgan videoni dark post") and kept.name in asked[0][0] and "30 s" in asked[0][0]
    assert not gw._waiting[str(OWNER)] and "Video olindi" not in json.dumps([p for _, p in sent], ensure_ascii=False)
    engine.llm = ScriptedLLM(["Tahlil qilaman."])                                    # the video uploads while they wait
    later = message(n=12, video={"file_id": "w", "file_size": 100, "duration": 20})
    gw._files.clear()
    threading.Timer(0.3, lambda: gw._dispatch([(None, later)])).start()
    gw._answering.add(str(OWNER))                                                   # this chat's worker is the one waiting
    gw._answer(message("shu videoni tahlil qil", n=11))
    gw._answering.discard(str(OWNER))
    assert len(asked) == 2 and "shu videoni tahlil qil" in asked[1][0] and len(list((folder / "videos").iterdir())) == 2
    engine.llm = ScriptedLLM(["Salom!"])
    monkeypatch.setattr(tg, "FILE_WAIT", 0.2)
    gw._files.clear()
    start = time.monotonic()
    gw._answer(message("shu videoni ko'r", n=13))                                   # none came: the words alone, soon
    assert len(asked) == 3 and time.monotonic() - start < 5


def test_a_video_sent_right_after_words_goes_with_those_words(folder, monkeypatch):
    """Words answered first (no «coming» in them, or the upload was slow), then the video alone: it goes to the agent
    with those words, not «received, what should I do with it?». Long after, or after other words, as before."""
    engine, api = company(folder)
    gw, sent = gateway(engine, api)
    monkeypatch.setattr(gw, "fetch_file", lambda path: MP4)
    asked = asking(api, monkeypatch)
    engine.llm = ScriptedLLM(["Videoni yuboring."])
    dm(gw, message("Toshkentga dark post reklama qil, lid forma, kuniga 1 USD", n=9))
    engine.llm = ScriptedLLM(["Reklama tayyorlayman."])
    dm(gw, message(n=10, video={"file_id": "v", "file_size": 100, "duration": 30}), n=2)
    [kept] = list((folder / "videos").iterdir())
    text, agent = asked[-1]
    assert len(asked) == 2 and agent == "marketing.ads" and text.startswith("Toshkentga dark post reklama qil")
    assert kept.name in text and "sent right after these words" in text and "Reklama tayyorlayman." in said(sent)
    dm(gw, message(n=11, video={"file_id": "w", "file_size": 100}), n=3)              # once: the next one alone is kept
    assert len(asked) == 2 and said(sent).startswith(WHAT_VIDEO)
    gw._kept.clear()
    engine.llm = ScriptedLLM(["Ha."])
    dm(gw, message("reklama haqida gaplashamiz", n=12), n=4)
    gw._last_words[str(OWNER)] = (gw._last_words[str(OWNER)][0], time.time() - tg.FILE_FOLLOW_SECONDS - 1)
    dm(gw, message(n=13, video={"file_id": "x", "file_size": 100}), n=5)              # long after: as before
    assert len(asked) == 3 and said(sent).startswith(WHAT_VIDEO)
    gw._kept.clear()
    engine.llm = ScriptedLLM(["Ha.", "Yana."])
    dm(gw, message("reklama qil", n=14), n=6)
    dm(gw, message("/agents", n=15), n=7)                                             # something else came between
    dm(gw, message(n=16, video={"file_id": "y", "file_size": 100}), n=8)
    assert len(asked) == 4 and said(sent).startswith(WHAT_VIDEO)


def test_a_videos_link_never_goes_to_the_targetologist(folder, monkeypatch):
    engine, api = company(folder)                                                   # no studio: links go the usual way
    gw, _ = gateway(engine, api)
    assert gw._studio_agent(str(OWNER), "https://www.youtube.com/watch?v=abc", None, {"name": "Otabek"}) is None


# ------------------------------------------------------------------ videos/ on our disk, and tidied

def test_files_a_chat_sent_for_an_ad_go_after_their_days_and_nothing_else(tmp_path):
    ads = tmp_path / "videos"
    ads.mkdir()
    old, new = ads / "20261101-101010-a1b2c3-video.mp4", ads / "20261109-101010-d4e5f6-video.mp4"
    mine, piece, fresh_piece = ads / "aksiya.mp4", ads / ".sent-x1.part", ads / ".sent-x2.part"
    for p in (old, new, mine, piece, fresh_piece):
        p.write_bytes(b"x")
    now = time.time()
    for p, days in ((old, SENT_DAYS + 1), (mine, 90), (piece, 2)):
        os.utime(p, (now - days * 86400,) * 2)
    assert forget_sent_videos(tmp_path, now) == 2
    assert sorted(p.name for p in ads.iterdir()) == sorted([new.name, mine.name, fresh_piece.name])
    assert forget_sent_videos(None, now) == 0 and forget_sent_videos(tmp_path / "nowhere", now) == 0


def test_videos_is_on_our_disk_linked_into_the_copy_in_memory(tmp_path):
    home, live = tmp_path / "home", tmp_path / "live"
    home.mkdir()
    live.mkdir()
    try:
        companydata._link_disk(live, home)
    except OSError:
        pytest.skip("links need privileges on this system")
    if not (live / "videos").is_symlink():
        pytest.skip("links need privileges on this system")
    assert (home / "videos").is_dir() and (live / "videos").resolve() == (home / "videos").resolve()
    (live / "videos" / "v.mp4").write_bytes(b"x")
    assert (home / "videos" / "v.mp4").exists()
    assert not any(rel.startswith("videos") for rel, _ in companydata._scan(live))     # never saved into the database
    other = tmp_path / "live2"
    (other / "videos").mkdir(parents=True)
    companydata._link_disk(other, home)
    assert not (other / "videos").is_symlink()                                         # files already there stay where they are


# ------------------------------------------------------------------ a file or link alone: «what should I do with it?»

def press(gw, data, shown_text="", n=50):
    """A press on a button under the bot's message `n` (whose text was `shown_text`)."""
    gw.handle_updates([{"update_id": n, "callback_query": {
        "id": f"cb{n}", "from": {"id": OWNER, "first_name": "Otabek"}, "data": data,
        "message": {"message_id": n, "chat": {"id": OWNER, "type": "private"}, "text": shown_text}}}], wait=True)


def test_the_largest_quality_telegram_has_is_fetched_never_a_smaller_one(monkeypatch):
    """Bot API 9.4 `qualities`: of the file and its other qualities, the most pixels a bot may fetch (h264 first among
    equals), so nothing is made smaller here (the owner, 2026-11-26: «sof holatda, qanday bo'lsa shundayligicha»)."""
    monkeypatch.delenv(telegram_api.NAME, raising=False)                            # the cloud: 20 MB a file
    video = {"file_id": "main", "width": 480, "height": 854, "file_size": 2_000_000, "qualities": [
        {"file_id": "hd", "width": 720, "height": 1280, "codec": "h265", "file_size": 5_000_000},
        {"file_id": "hd264", "width": 720, "height": 1280, "codec": "h264", "file_size": 6_000_000},
        {"file_id": "4k", "width": 2160, "height": 3840, "codec": "h264", "file_size": 90_000_000}]}   # beyond 20 MB
    found = tg.TelegramGateway._sent_file({"message_id": 1, "video": video})
    assert (found["file_id"], found["width"], found["height"], found["size"]) == ("hd264", 720, 1280, 6_000_000)
    monkeypatch.setenv(telegram_api.NAME, OURS)                                     # our own server: 2000 MB
    assert tg.TelegramGateway._sent_file({"message_id": 1, "video": video})["file_id"] == "4k"
    plain = {"file_id": "only", "width": 1080, "height": 1920, "file_size": 9}       # no qualities: the file itself
    assert tg.TelegramGateway._sent_file({"message_id": 1, "video": plain})["file_id"] == "only"


def test_a_video_alone_is_asked_about_at_once_and_a_button_is_those_words(folder, monkeypatch):
    engine, api = company(folder)                                                   # ads for real, no video studio
    gw, sent = gateway(engine, api)
    monkeypatch.setattr(gw, "fetch_file", lambda path: MP4)
    asked = asking(api, monkeypatch)
    dm(gw, message(video={"file_id": "v", "file_size": 100, "duration": 17, "width": 480, "height": 854}))
    question = said(sent)
    assert question.startswith("🎞 Video olindi (480×854, 17 s). Bu video bilan nima qilay?") and asked == []
    assert "Eni 480 px" in question and "500 px" in question and "fayl qilib" in question     # too narrow for an ad
    assert ("🎯 Reklama (target) qilish", "do:ad:video") in buttons(sent)
    [kept] = list((folder / "videos").iterdir())
    engine.llm = ScriptedLLM(["Reklama sozlamalarini aytaman."])
    press(gw, "do:ad:video", question)
    text, agent = asked[-1]
    assert agent == "marketing.ads" and text.startswith("Shu videodan reklama (target) qil.") and kept.name in text
    assert ("editMessageReplyMarkup", {"chat_id": str(OWNER), "message_id": 50,       # the buttons go away
                                       "reply_markup": {"inline_keyboard": []}}) in sent
    assert "Reklama sozlamalarini aytaman." in said(sent)
    dm(gw, message(n=20, video={"file_id": "w", "file_size": 100, "width": 720, "height": 1280}), n=3)
    assert said(sent).startswith("🎞 Video olindi (720×1280). Bu video bilan nima qilay?")
    assert "Eni" not in said(sent)                                                  # wide enough: no warning


def test_a_videos_link_alone_is_asked_about_with_the_link_in_the_question(folder, monkeypatch):
    engine, api = company(folder, "real")                                           # the studio for real: it edits links
    gw, sent = gateway(engine, api)
    asked = asking(api, monkeypatch)
    reel = "https://www.instagram.com/reel/DgHNUmFill0/?utm_source=ig_web_copy_link"
    dm(gw, message(reel))
    question = said(sent)
    assert asked == [] and "Bu video bilan nima qilay?" in question and reel in question
    data = [d for _, d in buttons(sent)]
    assert {"do:ad:link", "do:edit:link"} <= set(data)                              # our own post can be an ad
    engine.llm = ScriptedLLM(["Ko'rib chiqaman."] * 3)
    press(gw, data[-1], question.replace("`", ""), n=51)
    text, _ = asked[-1]
    assert reel in text and text.split("\n")[0] in (api.say("do_look_link"), api.say("do_edit_link"))
    dm(gw, message("https://www.youtube.com/shorts/abc123", n=21), n=4)              # not ours: no ad from it
    assert "do:ad:link" not in [d for _, d in buttons(sent)]
    dm(gw, message(f"shu reelsni tahlil qil {reel}", n=22), n=5)                     # words with it: no question
    assert len(asked) == 2 and "shu reelsni tahlil qil" in asked[-1][0]
