"""The instagram-planner package (docs/superpowers/specs/2026-11-06-instagram-planner-design.md): the queue's table,
the minute job that claims due posts, the worker thread that publishes them (a video waits minutes at Meta, so never
in the scheduler's own thread, which attendance reminders and follow-ups share), the nightly clean-up of the media
inbox, the owner's "Publish now" / "Move" buttons, and the content bot."""

from __future__ import annotations

import importlib.util
import os
import queue as jobs
import threading
from pathlib import Path
from typing import Any, Dict, Optional

HERE = Path(__file__).resolve().parent
_work: "jobs.Queue[Dict[str, Any]]" = jobs.Queue()
_worker: Optional[threading.Thread] = None
_publisher = None


def _load(name: str, path: Optional[Path] = None):
    spec = importlib.util.spec_from_file_location(f"agentco_pkg_instagram_planner_{name}", path or HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def _run() -> None:
    while True:
        row = _work.get()
        try:
            _publisher.publish(row)
        except Exception:  # noqa: BLE001 — one post's failure never stops the worker; its row stays publishing → failed
            pass
        finally:
            _work.task_done()


def drain(timeout: float = 600) -> None:
    """Wait until the worker has done every claimed post (tests; a clean stop)."""
    done = threading.Event()
    threading.Thread(target=lambda: (_work.join(), done.set()), daemon=True).start()
    done.wait(timeout)


def register(app):
    global _worker, _publisher
    from agentco import companydata
    from agentco.runtime import clock
    from datetime import datetime, timezone

    queue_mod, inbox_mod = _load("queue"), _load("inbox")
    app.migrate(queue_mod.TABLES)
    settings = app.config or {}
    late, keep = int(settings.get("late_minutes") or 15), int(settings.get("keep_days") or 14)
    queue = queue_mod.Queue(app.store)
    inbox = inbox_mod.Inbox(companydata.home(Path(app.company_dir or ".")))
    connector = {}

    def upload(brand, kind, path, caption=""):
        if "mod" not in connector:                       # loaded at first use: the runtime has set IG_PLANNER_MODE by then
            connector["mod"] = _load("ig_planner_tools", HERE / "connectors" / "ig-planner" / "tools.py")
        return connector["mod"].publish_file(brand, kind, path, caption)

    def publish_link(brand, kind, url, caption=""):
        post = (app.engine.connector_tools.get("social") or {}).get("publish_post")
        if post is None:
            return {"error": "the company's social connector cannot publish a link"}
        return post(kind=kind, media_url=url, caption=caption, brand=brand)

    def company_file(name):                              # a video sent in a chat, where create_campaign reads it too
        if "mod" not in connector:
            connector["mod"] = _load("ig_planner_tools", HERE / "connectors" / "ig-planner" / "tools.py")
        return connector["mod"]._company_video(name)

    _publisher = _load("publisher").Publisher(
        queue, inbox, upload, publish_link, tell=lambda text, buttons=None: app.post("owner", text, buttons=buttons),
        frozen=lambda: app.store.frozen(), late_minutes=late, lang=getattr(app.engine, "lang", "uz"),
        tz=clock.company_tz(), company_file=company_file)
    if _worker is None or not _worker.is_alive():
        _worker = threading.Thread(target=_run, name="instagram-planner", daemon=True)
        _worker.start()

    @app.schedule("* * * * *")
    def due():
        """Every minute: missed posts told, due ones handed to the worker (published there, one at a time)."""
        claimed = _publisher.tick(datetime.now(timezone.utc))
        for row in claimed:
            _work.put(row)
        return f"instagram-planner: {len(claimed)} post(s) to publish" if claimed else None

    @app.schedule("daily@04:50")
    def clean():
        gone = _publisher.daily(datetime.now(timezone.utc), keep)
        return f"instagram-planner: {gone} old video(s) deleted" if gone else None

    def _owner(ctx) -> bool:
        return bool((ctx.get("person") or {}).get("owner"))

    @app.chat_command("planner_now", private=True)
    def now(ctx):
        """The owner's "Publish now" on a missed or failed post: due at once (the minute job takes it)."""
        if not _owner(ctx):
            return "⛔"
        ok = _publisher.again(ctx.get("arg"), datetime.now(timezone.utc))
        return ("⏳ #{} — bir daqiqa ichida joylanadi" if ok else "#{} endi kutilmayapti").format(ctx.get("arg"))

    @app.chat_command("planner_move", private=True)
    def move(ctx):
        """The owner's "Move": the new time is the agents' to set (cancel_post + schedule_post), so say how."""
        if not _owner(ctx):
            return "⛔"
        return (f"#{ctx.get('arg')}: asosiy botda targetologga yangi vaqtni yozing, masalan "
                f"«#{ctx.get('arg')} postni ertaga 20:00 ga ko'chir»")
