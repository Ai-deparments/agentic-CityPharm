"""The instagram-planner package (docs/superpowers/specs/2026-11-06-instagram-planner-design.md): ready videos sent to
the content bot are kept under a code, scheduled on one brand's Instagram account through the planner contract, and
published at that time by uploading the file to Meta directly. Nothing here reaches Meta or Telegram."""

from __future__ import annotations

import importlib.util
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from agentco import companydata

ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "marketplace" / "packages" / "instagram-planner"


def _module(name: str):
    """A module of the package, loaded from its file (packages are not importable by name)."""
    spec = importlib.util.spec_from_file_location(f"igplanner_{name}", PKG_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# ------------------------------------------------------------------ the media inbox

def test_inbox_keeps_files_under_sequential_codes_only_the_owner_reads(tmp_path):
    inbox = _module("inbox").Inbox(tmp_path)
    first = inbox.keep(b"video-1", ".mp4", 12.0)
    second = inbox.keep(b"video-two", ".mov", None)
    assert (first["code"], second["code"]) == ("V-0001", "V-0002")
    assert first["bytes"] == 7 and first["seconds"] == 12.0
    folder = tmp_path / "media" / "inbox"
    assert Path(first["path"]).parent == folder and Path(first["path"]).read_bytes() == b"video-1"
    assert oct(os.stat(folder).st_mode & 0o777) == "0o700"
    assert oct(os.stat(first["path"]).st_mode & 0o777) == "0o600"


def test_inbox_finds_only_its_own_codes(tmp_path):
    inbox = _module("inbox").Inbox(tmp_path)
    kept = inbox.keep(b"x", ".mp4", None)
    assert inbox.find("V-0001") == Path(kept["path"])
    for wrong in ("../x", "V-9999", "v-0001", "V-0001/../../etc", "", None):
        assert inbox.find(wrong) is None
    inbox.remove("V-0001")
    assert inbox.find("V-0001") is None


def test_inbox_purges_old_files_but_keeps_scheduled_ones(tmp_path):
    inbox = _module("inbox").Inbox(tmp_path)
    old, scheduled, fresh = (inbox.keep(b"x", ".mp4", None) for _ in range(3))
    long_ago = time.time() - 15 * 86400
    for item in (old, scheduled):
        os.utime(item["path"], (long_ago, long_ago))
    removed = inbox.purge(datetime.now(), keep_days=14, keep={scheduled["code"]})
    assert removed == 1
    assert inbox.find(old["code"]) is None
    assert inbox.find(scheduled["code"]) and inbox.find(fresh["code"])


def test_media_is_never_company_data():
    assert not any(name == "media" or name.startswith("media/") for name in companydata.DATA)


# ------------------------------------------------------------------ the queue and the planner contract

from zoneinfo import ZoneInfo  # noqa: E402

from agentco import contracts  # noqa: E402
from agentco.runtime import clock  # noqa: E402
from agentco.runtime.connectors import load_python_tools  # noqa: E402
from agentco.runtime.store import Store  # noqa: E402

MARKET = ROOT / "marketplace"
TZ = ZoneInfo("Asia/Tashkent")
BRANDS = ('{"sadaf": {"name": "Sadaf", "instagram": "sadaf_uz", "ig_user_id": "1784001", "page_id": "11"},'
          ' "bahor": {"name": "Bahor", "instagram": "bahor_official_uzb", "ig_user_id": "1784002", "page_id": "12"}}')


def planner(tmp_path, monkeypatch, mode="real", brands=BRANDS):
    """The package's connector bound to a fresh store, as the engine binds it; its table made as the provider makes it."""
    monkeypatch.setenv("META_BRANDS", brands)
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAA-test-token")
    store = Store()
    store.execute(_module("queue").TABLES)
    tools = load_python_tools("ig-planner", "tools.py", mode, MARKET, base=PKG_DIR, store=store, company_dir=tmp_path,
                              config={"late_minutes": 15, "keep_days": 14})
    return tools, store, _module("inbox").Inbox(tmp_path)


def tomorrow_at(hhmm: str) -> str:
    return (clock.company_now("Asia/Tashkent") + timedelta(days=1)).strftime("%Y-%m-%d") + f" {hhmm}"


def test_the_planner_contract_holds_for_ig_planner(tmp_path, monkeypatch):
    tools, _, _ = planner(tmp_path, monkeypatch, mode="mock")
    for spec in contracts.load("planner").tools:
        if spec.write:                                          # as tests/test_contracts.py: writes are checked below
            continue
        answer = tools[spec.name](**(spec.sample or {}))
        assert contracts.check_answer("planner", spec.name, answer) == [], spec.name
        assert answer.get("demo") is True, spec.name


def test_schedule_post_previews_then_queues_one_row(tmp_path, monkeypatch):
    tools, store, inbox = planner(tmp_path, monkeypatch)
    inbox.keep(b"video", ".mp4", 12.0)
    when = tomorrow_at("19:00")
    ask = dict(networks=["instagram"], date=when, media_urls=["V-0001"], kind="story", brand="sadaf")
    preview = tools["schedule_post"](**ask, dry_run=True)
    assert preview["ok"] and all(w in preview["preview"] for w in ("@sadaf_uz", "story", when, "V-0001"))
    assert store.query("SELECT id FROM planner_posts") == []
    done = tools["schedule_post"](**ask)
    assert done["ok"] and done["date"] == when and done["networks"] == ["instagram"]
    rows = store.query("SELECT brand, kind, media, status, publish_at FROM planner_posts")
    assert len(rows) == 1 and rows[0]["brand"] == "sadaf" and rows[0]["kind"] == "story"
    assert rows[0]["media"] == "V-0001" and rows[0]["status"] == "scheduled"
    assert rows[0]["publish_at"] == datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    listed = tools["scheduled_posts"](days=3, brand="sadaf")
    assert listed["count"] == 1 and listed["posts"][0]["date"] == when and listed["posts"][0]["kind"] == "story"


def test_a_video_sent_in_the_chat_is_posted_and_its_link_listed_for_the_ad(tmp_path, monkeypatch):
    """The owner, 2026-11-14: «video tashlansa instagramga qo'yib turib urlni olib target yoqa olsin». The targetologist
    queues the chat's video by its file name, the planner posts it from the company's videos/ folder, and the published
    post comes back with its link, for the ad."""
    tools, store, inbox = planner(tmp_path, monkeypatch)
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    name = "20261114-101500-a1b2c3-video.mp4"
    (tmp_path / "videos").mkdir()
    (tmp_path / "videos" / name).write_bytes(b"video")
    ask = dict(networks=["instagram"], date=tomorrow_at("10:00"), media_urls=[name], kind="reel", brand="bahor",
               text="Yangi Gold to'plam")
    assert tools["schedule_post"](**ask, dry_run=True)["ok"]
    as_text = {**ask, "networks": '["instagram"]', "media_urls": f'["{name}"]'}  # the subscription's tool call: JSON text
    assert tools["schedule_post"](**as_text, dry_run=True)["ok"]
    assert tools["schedule_post"](**ask)["ok"]
    row = store.query("SELECT id, media FROM planner_posts")[0]
    assert row["media"] == f"file:{name}"
    for wrong in ("../secret.mp4", "photo.jpg", "nothing.mp4"):                 # only a video in the company's folders
        assert tools["schedule_post"](**{**ask, "media_urls": [wrong]}).get("error")
    uploads = []
    queue = _module("queue").Queue(store)
    pub = _module("publisher").Publisher(
        queue, inbox, lambda brand, kind, path, caption="": uploads.append((kind, Path(path).name, caption)) or
        {"ok": True, "link": "https://www.instagram.com/reel/NEW1/"}, publish_link=None,
        tell=lambda *a, **k: None, frozen=lambda: False, late_minutes=15, lang="uz",
        company_file=lambda f: (tmp_path / "videos" / f) if (tmp_path / "videos" / f).is_file() else None)
    pub.publish(queue.get(row["id"]))
    assert uploads == [("reel", name, "Yangi Gold to'plam")]
    listed = tools["scheduled_posts"](days=3, brand="bahor")
    assert contracts.check_answer("planner", "scheduled_posts", listed) == []
    assert [(p["status"], p["link"]) for p in listed["posts"]] == [("published", "https://www.instagram.com/reel/NEW1/")]


def test_a_brand_is_found_by_key_name_or_username_and_never_guessed(tmp_path, monkeypatch):
    tools, _, inbox = planner(tmp_path, monkeypatch)
    inbox.keep(b"video", ".mp4", 12.0)
    ask = dict(networks=["instagram"], date=tomorrow_at("10:00"), media_urls=["V-0001"], kind="reel", dry_run=True)
    for name in ("sadaf", "Sadaf", "@sadaf_uz"):
        assert tools["schedule_post"](**ask, brand=name)["ok"], name
    wrong = tools["schedule_post"](**ask, brand="nope")
    assert "error" in wrong and "Sadaf" in wrong["error"] and "Bahor" in wrong["error"]
    unnamed = tools["schedule_post"](**ask)                     # two brands: never the first by default
    assert "error" in unnamed and "Sadaf" in unnamed["error"]


def test_schedule_post_refuses_the_past_unknown_codes_photos_and_other_networks(tmp_path, monkeypatch):
    tools, store, inbox = planner(tmp_path, monkeypatch)
    inbox.keep(b"video", ".mp4", 12.0)
    ok = dict(networks=["instagram"], date=tomorrow_at("10:00"), media_urls=["V-0001"], kind="reel", brand="sadaf")
    yesterday = (clock.company_now("Asia/Tashkent") - timedelta(days=1)).strftime("%Y-%m-%d 10:00")
    for change in ({"date": yesterday}, {"date": "ertaga"}, {"media_urls": ["V-0999"]}, {"media_urls": ["../x.mp4"]},
                   {"media_urls": ["https://example.org/a.jpg"]}, {"media_urls": []}, {"networks": ["tiktok"]},
                   {"kind": "carousel"}):
        answer = tools["schedule_post"](**{**ok, **change})
        assert "error" in answer, change
    assert store.query("SELECT id FROM planner_posts") == []


def test_cancel_post_takes_a_scheduled_post_off_the_queue(tmp_path, monkeypatch):
    tools, store, inbox = planner(tmp_path, monkeypatch)
    inbox.keep(b"video", ".mp4", 12.0)
    done = tools["schedule_post"](networks=["instagram"], date=tomorrow_at("19:00"), media_urls=["V-0001"], kind="story",
                                  brand="sadaf")
    assert tools["cancel_post"](id=done["id"], dry_run=True)["ok"]
    assert tools["cancel_post"](id=done["id"])["ok"]
    assert store.query("SELECT status FROM planner_posts") == [{"status": "cancelled"}]
    assert "error" in tools["cancel_post"](id=done["id"])         # once only
    assert tools["scheduled_posts"](days=3)["count"] == 0


def test_metricool_still_answers_with_a_brand():
    metricool = load_python_tools("metricool", "tools.py", "mock", MARKET)
    assert metricool["scheduled_posts"](days=14, brand="x")["count"] >= 0
    assert metricool["channels"](brand="x")["channels"]


# ------------------------------------------------------------------ the upload to Meta

class _Answer:
    def __init__(self, body, status=200):
        self._body, self.status_code = body, status

    def json(self):
        return self._body


def uploader(tmp_path, monkeypatch, replies=None, token="EAA-secret-token"):
    """The connector module in real mode with Meta replaced: every request recorded, answered from `replies`."""
    import httpx
    monkeypatch.setenv("META_BRANDS", BRANDS)
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", token)
    monkeypatch.setenv("META_API_VERSION", "v25.0")
    monkeypatch.setenv("IG_PLANNER_MODE", "real")
    spec = importlib.util.spec_from_file_location("igplanner_tools_real", PKG_DIR / "connectors" / "ig-planner" / "tools.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod._sleep = lambda seconds: None
    mod._duration = lambda path: 12.0
    calls = []
    answers = {"media": {"id": "C1", "uri": "https://rupload.facebook.com/ig-api-upload/v25.0/C1"},
               "rupload": {"success": True, "message": "Upload successful"}, "status": {"status_code": "FINISHED"},
               "publish": {"id": "M1"}, "permalink": {"permalink": "https://www.instagram.com/p/ABC/"}, **(replies or {})}

    def which(url, params):
        if "rupload.facebook.com" in url:
            return "rupload"
        if url.endswith("/media_publish"):
            return "publish"
        if url.endswith("/media"):
            return "media"
        return "status" if (params or {}).get("fields") == "status_code" else "permalink"

    def post(url, params=None, headers=None, content=None, data=None, timeout=None):
        calls.append(("POST", url, dict(params or data or {}), dict(headers or {}), content))
        return _Answer(answers[which(url, params or data)])

    def get(url, params=None, headers=None, timeout=None):
        calls.append(("GET", url, dict(params or {}), dict(headers or {}), None))
        return _Answer(answers[which(url, params)])
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(httpx, "get", get)
    video = tmp_path / "V-0001.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypmp42-video-bytes")
    return mod, calls, video


def test_a_story_video_is_uploaded_to_meta_directly(tmp_path, monkeypatch):
    mod, calls, video = uploader(tmp_path, monkeypatch)
    out = mod.publish_file("sadaf", "story", video, caption="ignored on a story")
    assert out == {"ok": True, "id": "M1", "link": "https://www.instagram.com/p/ABC/"}
    method, url, params, headers, body = calls[0]
    assert (method, url) == ("POST", "https://graph.facebook.com/v25.0/1784001/media")
    assert params["media_type"] == "STORIES" and params["upload_type"] == "resumable"
    assert "video_url" not in params and "caption" not in params
    method, url, params, headers, body = calls[1]
    assert (method, url) == ("POST", "https://rupload.facebook.com/ig-api-upload/v25.0/C1")
    assert headers == {"Authorization": "OAuth EAA-secret-token", "offset": "0", "file_size": str(video.stat().st_size)}
    assert body == video.read_bytes()
    assert calls[2][0] == "GET" and calls[2][1].endswith("/C1") and calls[2][2]["fields"] == "status_code"
    assert calls[3][:2] == ("POST", "https://graph.facebook.com/v25.0/1784001/media_publish")
    assert calls[3][2]["creation_id"] == "C1"


def test_a_reel_carries_its_caption_and_goes_to_the_feed(tmp_path, monkeypatch):
    mod, calls, video = uploader(tmp_path, monkeypatch)
    assert mod.publish_file("bahor", "reel", video, caption="Yangi tonal krem")["ok"]
    params = calls[0][2]
    assert calls[0][1].endswith("/1784002/media")
    assert params["media_type"] == "REELS" and params["share_to_feed"] == "true" and params["caption"] == "Yangi tonal krem"


def test_upload_limits_are_checked_before_meta(tmp_path, monkeypatch):
    mod, calls, video = uploader(tmp_path, monkeypatch)
    mod._duration = lambda path: 61.0
    assert mod.publish_file("sadaf", "story", video)["code"] == "too_long"
    mod._duration = lambda path: 12.0
    mod.LIMITS = {"story": (60, 100), "reel": (900, 0)}          # 0 MB: any file is too big
    assert mod.publish_file("sadaf", "reel", video)["code"] == "too_big"
    assert mod.publish_file("nope", "reel", video)["error"] and calls == []


def test_without_the_publish_permission_it_says_meta_must_approve(tmp_path, monkeypatch):
    refusal = {"error": {"message": "(#10) Requires instagram_content_publish permission to manage the object", "code": 10}}
    mod, calls, video = uploader(tmp_path, monkeypatch, replies={"media": refusal})
    out = mod.publish_file("sadaf", "story", video)
    assert out["code"] == "needs_review" and "App Review" in out["error"]
    assert "EAA-secret-token" not in repr(out) and len(calls) == 1


def test_an_instagram_login_token_cannot_upload_a_file(tmp_path, monkeypatch):
    mod, calls, video = uploader(tmp_path, monkeypatch, token="IGAA-brand-token")
    out = mod.publish_file("sadaf", "story", video)
    assert out["code"] == "needs_review" and calls == [] and "IGAA-brand-token" not in repr(out)


# ------------------------------------------------------------------ publishing at the time

class _Owner:
    def __init__(self):
        self.told = []

    def __call__(self, text, buttons=None):
        self.told.append((text, buttons or []))
        return True


def publisher(tmp_path, upload=None, frozen=False):
    store = Store()
    store.execute(_module("queue").TABLES)
    queue, inbox, owner, uploads = _module("queue").Queue(store), _module("inbox").Inbox(tmp_path), _Owner(), []

    def fake_upload(brand, kind, path, caption=""):
        uploads.append((brand, kind, Path(path).name, caption))
        return upload(brand, kind, path, caption) if upload else {"ok": True, "id": "M1", "link": "https://www.instagram.com/p/OK1/"}
    p = _module("publisher").Publisher(queue, inbox, fake_upload, publish_link=None, tell=owner,
                                       frozen=lambda: frozen, late_minutes=15, lang="uz")
    return p, queue, inbox, owner, uploads, store


def queued(queue, inbox, minutes_from_now, kind="story"):
    item = inbox.keep(b"video", ".mp4", 12.0)
    at = datetime.now(TZ) + timedelta(minutes=minutes_from_now)
    return queue.add("sadaf", kind, item["code"], "", at), item


def commands(buttons):
    return [(b["command"], b.get("arg")) for row in buttons for b in row]


def test_a_due_post_is_published_once(tmp_path, monkeypatch):
    monkeypatch.setenv("META_BRANDS", BRANDS)
    p, queue, inbox, owner, uploads, store = publisher(tmp_path)
    pid, item = queued(queue, inbox, -1)
    now = datetime.now(TZ)
    claimed = p.tick(now)
    assert [r["id"] for r in claimed] == [pid] and p.tick(now) == []          # claimed once, even asked twice
    p.publish(claimed[0])
    row = queue.get(pid)
    assert row["status"] == "published" and row["link"] == "https://www.instagram.com/p/OK1/"
    assert uploads == [("sadaf", "story", f"{item['code']}.mp4", "")]
    assert "https://www.instagram.com/p/OK1/" in owner.told[-1][0]
    assert p.daily(now + timedelta(hours=2), keep_days=14) == 0 and inbox.find(item["code"])   # kept a day after
    assert p.daily(now + timedelta(hours=25), keep_days=14) == 1 and inbox.find(item["code"]) is None


def test_a_post_more_than_15_minutes_late_is_missed_and_the_owner_is_told(tmp_path):
    p, queue, inbox, owner, uploads, _ = publisher(tmp_path)
    pid, _ = queued(queue, inbox, -16)
    assert p.tick(datetime.now(TZ)) == [] and uploads == []
    assert queue.get(pid)["status"] == "missed"
    text, buttons = owner.told[-1]
    shown = queue.get(pid)["publish_at"].astimezone(TZ).strftime("%d.%m %H:%M")      # the company's hour, not UTC
    assert "sadaf" in text and shown in text and commands(buttons) == [("planner_now", str(pid)), ("planner_move", str(pid))]


def test_nothing_is_published_while_frozen(tmp_path):
    p, queue, inbox, owner, uploads, _ = publisher(tmp_path, frozen=True)
    pid, _ = queued(queue, inbox, -1)
    now = datetime.now(TZ)
    assert p.tick(now) == [] and queue.get(pid)["status"] == "scheduled"
    assert p.tick(now + timedelta(minutes=16)) == [] and queue.get(pid)["status"] == "missed" and uploads == []


def test_a_stuck_publishing_row_fails_and_is_never_retried(tmp_path):
    p, queue, inbox, owner, uploads, store = publisher(tmp_path)
    pid, _ = queued(queue, inbox, -1)
    store.execute("UPDATE planner_posts SET status = 'publishing', changed_at = now() - interval '31 minutes' WHERE id = %s",
                  (pid,))
    assert p.tick(datetime.now(TZ)) == []
    row = queue.get(pid)
    assert row["status"] == "failed" and row["error"] and uploads == []


def test_a_refused_upload_fails_with_its_reason_and_can_be_published_again(tmp_path):
    refusal = {"error": "Meta refused: … App Review …", "code": "needs_review"}
    p, queue, inbox, owner, uploads, _ = publisher(tmp_path, upload=lambda *a: refusal)
    pid, _ = queued(queue, inbox, -1)
    now = datetime.now(TZ)
    p.publish(p.tick(now)[0])
    row = queue.get(pid)
    assert row["status"] == "failed" and "App Review" in row["error"]
    text, buttons = owner.told[-1]
    assert "App Review" in text and ("planner_now", str(pid)) in commands(buttons)
    assert p.again(pid, now)                                                  # "Publish now": due at once
    assert [r["id"] for r in p.tick(now)] == [pid]
    assert not p.again(pid, now)                                              # only a missed or failed post


def test_purge_keeps_files_of_scheduled_posts(tmp_path):
    p, queue, inbox, owner, uploads, _ = publisher(tmp_path)
    pid, item = queued(queue, inbox, 13 * 24 * 60)                            # 13 days ahead
    old = time.time() - 15 * 86400
    os.utime(inbox.find(item["code"]), (old, old))
    assert p.daily(datetime.now(TZ), keep_days=14) == 0 and inbox.find(item["code"])


class _App:
    """Enough of the package hub's `app` for the provider: what it registers, and what it posts to the owner."""
    def __init__(self, tmp_path, store):
        from types import SimpleNamespace
        self.id, self.config, self.company_dir = "instagram-planner", {"late_minutes": 15, "keep_days": 14, "bot_token_env": ""}, tmp_path
        self.store, self.jobs, self.commands, self.posts = store, {}, {}, []
        self.engine = SimpleNamespace(lang="uz", connector_tools={}, store=store)
        store.frozen = lambda: None

    def migrate(self, sql):
        self.store.execute(sql)

    def schedule(self, cron):
        return lambda fn: self.jobs.setdefault(cron, fn)

    def chat_command(self, name, feature=None, private=False, aliases=(), help=None):
        return lambda fn: self.commands.setdefault(name, fn)

    def post(self, chat, text, front="main", buttons=None):
        self.posts.append((chat, text, buttons))
        return True

    def log(self, kind, detail):
        pass


def test_the_provider_publishes_due_posts_in_its_own_worker_and_answers_the_owner_buttons(tmp_path, monkeypatch):
    monkeypatch.setenv("META_BRANDS", BRANDS)
    monkeypatch.setenv("IG_PLANNER_MODE", "mock")                 # the upload answers its demo: nothing reaches Meta
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")      # as the engine sets it on a server
    store = Store()
    app = _App(tmp_path, store)
    provider = _module("provider")
    provider.register(app)
    assert {"* * * * *", "daily@04:50"} <= set(app.jobs) and {"planner_now", "planner_move"} <= set(app.commands)
    queue, inbox = _module("queue").Queue(store), _module("inbox").Inbox(tmp_path)
    pid, _ = queued(queue, inbox, -1)
    app.jobs["* * * * *"]()
    provider.drain(timeout=10)                                    # the worker thread has done its post
    assert queue.get(pid)["status"] == "published" and app.posts[-1][0] == "owner"
    store.execute("UPDATE planner_posts SET status = 'failed' WHERE id = %s", (pid,))
    stranger = {"person": {"name": "Aziz"}, "arg": str(pid), "lang": "uz"}
    assert queue.get(pid)["status"] == "failed" and app.commands["planner_now"](stranger) and queue.get(pid)["status"] == "failed"
    owner = {"person": {"name": "Otabek", "owner": True}, "arg": str(pid), "lang": "uz"}
    app.commands["planner_now"](owner)
    assert queue.get(pid)["status"] == "scheduled"
    assert "#" + str(pid) in app.commands["planner_move"](owner)


def test_a_brand_with_its_own_facebook_token_uploads_with_it(tmp_path, monkeypatch):
    own = BRANDS.replace('"ig_user_id": "1784002"', '"ig_user_id": "1784002", "ig_token": "META_SYSTEM_TOKEN"')
    mod, calls, video = uploader(tmp_path, monkeypatch)
    monkeypatch.setenv("META_BRANDS", own)
    monkeypatch.setenv("META_SYSTEM_TOKEN", "EAA-bahor-system-user")
    assert mod.publish_file("bahor", "story", video)["ok"]
    assert calls[0][2]["access_token"] == "EAA-bahor-system-user"
    assert calls[1][3]["Authorization"] == "OAuth EAA-bahor-system-user"
    monkeypatch.setenv("META_BRANDS", own.replace('"ig_token": "META_SYSTEM_TOKEN"', '"ig_token": "IG_TOKEN_X"'))
    monkeypatch.setenv("IG_TOKEN_X", "IGAA-instagram-login")     # an Instagram-login token cannot upload: the company's is used
    calls.clear()
    assert mod.publish_file("bahor", "story", video)["ok"] and calls[0][2]["access_token"] == "EAA-secret-token"


def test_best_times_offers_only_future_hours_and_several_of_them(tmp_path, monkeypatch):
    """Meta's online_followers (lifetime, by Pacific hour) is the same every day: the list must not be one hour seven
    times, and never an hour of today that has passed (schedule_post would refuse it)."""
    from types import SimpleNamespace

    import httpx
    tools, _, _ = planner(tmp_path, monkeypatch)
    g = tools["best_times"].__globals__
    now = datetime(2026, 11, 7, 12, 30, tzinfo=TZ)                 # PST (UTC-8) then: Tashkent = Pacific + 13 h
    monkeypatch.setitem(g, "_now", lambda: now)
    online = {"8": 100, "20": 80, "7": 60}                         # Tashkent 21:00, 09:00, 20:00
    answer = SimpleNamespace(json=lambda: {"data": [{"values": [{"value": online}]}]})
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: answer)
    out = tools["best_times"](network="instagram", brand="bahor")
    slots = [datetime.strptime(f"{b['day']} {b['hour']}", "%Y-%m-%d %H:%M").replace(tzinfo=TZ) for b in out["best"]]
    assert slots and all(s > now for s in slots)
    hours = [b["hour"] for b in out["best"]]
    assert {"21:00", "20:00", "09:00"} <= set(hours) and max(hours.count(h) for h in hours) <= 2
    assert out["best"][0] == {"day": "2026-11-07", "weekday": "Saturday", "hour": "21:00", "score": 100.0}
