"""The Seller pages (docs/seller-desk.md → Pages): the seller desk's conversations, orders, demand and channels, under
the Marketing department. Read on the monitor's read-only store; changed (a staff answer, taking a customer, a stage,
an order's status, the AI switch) on the store that writes. A staff answer goes to the customer from here, through the
seller's own bot (Telegram) or the brand's account (Instagram), with the company's keys (.env), which never reach the
page. Times go out as milliseconds (the page's clock is set from `now`).

    overview                          the frame: the company, its clock, the channels' state, the AI switches, counts
    conversations?q=                  every customer who wrote, newest first
    conversation(id, pages)           one conversation: its lines, the seller's actions between them, the customer card
    orders?kind=order|lead|handoff&status=new|in_progress|done|cancelled|open|closed|all
    demand?days=7|30|90               asked for but out of stock or not sold here; what the seller found nothing for
    status                            each channel checked, today's numbers, the settings, what is missing
    media(message, n)                 a customer's photo, voice or file, fetched through the channel
    send / take / release / stage / order_status / set_ai          the changes (seller.answer; set_ai: seller.manage)
    bot / set_bot_token / remove_bot_token      the seller's Telegram bot on Marketing → Connections (seller.manage)
"""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from agentco.apps.seller import channels as ch
from agentco.apps.seller.managers import HANDED
from agentco.apps.seller.models import (CHANNELS, HEATS, ORDER_KINDS, ORDER_STATUSES, STAGES, TEST_SCOPES,
                                        SellerChannel, SellerCustomer, SellerDemand, SellerMessage, SellerOrder,
                                        SellerSearch, SellerSeen, SellerSetting, SellerTester)

# a tester as typed on the page: an id (digits) or a username (without @, lower case) of that channel
TESTER = {"telegram": re.compile(r"\d{5,15}|[a-z][a-z0-9_]{4,31}"), "instagram": re.compile(r"\d{5,20}|[a-z0-9._]{1,30}")}
from agentco.envfile import read_env, write_env
from agentco.runtime import clock

PAGE = 300                                   # a conversation's lines per page
MAX_TEXT = 4000
TAKE_DAYS = 30                               # "I'll take it": until given back, at most 30 days
OPEN, DONE = ("new", "in_progress"), ("done", "cancelled")
BOT_TOKEN = re.compile(r"\d{5,15}:[A-Za-z0-9_-]{30,60}")   # what @BotFather gives


class SellerError(ValueError):
    def __init__(self, message: str, status: int = 400, code: str = ""):
        super().__init__(message)
        self.status, self.code = status, code or message


def ms(t: Optional[datetime]) -> Optional[int]:
    return int(t.timestamp() * 1000) if t else None


def now() -> datetime:
    return datetime.now(timezone.utc)


def display_name(c: Mapping[str, Any]) -> str:
    if c.get("name"):
        return str(c["name"])
    if c.get("username"):
        return f"@{c['username']}"
    return ""                                                  # the page says "Telegram customer" in its language


class Seller:
    def __init__(self, monitor: Any, writer: Callable[[], Any]):
        self.monitor = monitor                  # the plan (org), the company folder and the read-only store
        self.writer = writer                    # the store that writes (asked for only when something changes)

    # ------------------------------------------------------------------ plumbing
    def env(self) -> Dict[str, str]:
        return read_env(Path(self.monitor.company_dir) / ".env")

    def _tz(self) -> Optional[str]:
        return (self.monitor.org().get("company") or {}).get("timezone") or None

    def _read(self, call: Callable[..., Any]) -> Any:
        from agentco.apps.core.db import has_table
        store = self.monitor.store
        with store.using():
            if not has_table(store.alias, "seller_customers"):
                raise SellerError("the seller tables are not there yet: restart the company", 503, "not_ready")
            return call(store)

    def _write(self, call: Callable[..., Any]) -> Any:
        store = self.writer()
        with store.using():
            return call(store)

    def _day_start(self) -> datetime:
        zone = clock.company_tz(self._tz())
        start = datetime.combine(clock.company_date(self._tz()), time.min)
        return start.replace(tzinfo=zone) if zone else start.astimezone()

    def _webhook_url(self, name: str = "instagram") -> str:
        """The seller's webhook on the internet (its front's public_url): instagram for Meta, amocrm for the Salesbot."""
        url = self._front_url(self.env())
        return f"{url}/webhook/{name}" if url else ""

    def _front_url(self, env: Mapping[str, str]) -> str:
        """The seller front's address on the internet (its public_url), or ""."""
        front = (self.monitor.org().get("fronts") or {}).get(ch.front_id(env)) or {}
        return str(front.get("public_url") or "").rstrip("/")

    def setup(self) -> Dict[str, Any]:
        """What the desk needs and whether the company has it (names only, never a value)."""
        env, org = self.env(), self.monitor.org()
        fid = ch.front_id(env)
        front = (org.get("fronts") or {}).get(fid) or {}
        agents = set((org.get("agents") or {}).keys())
        package_on = "seller-desk" in (org.get("packages") or {})
        accounts = ch.ig_accounts(env)
        return {"front": fid, "front_ok": front.get("type") == "api", "front_key": bool(env.get(front.get("key_env") or "")),
                "agent": "marketing.seller", "agent_ok": "marketing.seller" in agents,
                "package": package_on, "bot_token": bool(ch.bot_token(env)),
                "telegram_account": bool(ch.account_secret(env)),
                "app_secret": bool(env.get("META_APP_SECRET")), "verify_token": bool(env.get("SELLER_IG_VERIFY_TOKEN")),
                "instagram": [{"brand": a["brand"], "username": a["username"]} for a in accounts],
                "webhook_url": self._webhook_url(),
                "amocrm": {"on": bool(env.get("AMOCRM_HOOK_KEY")), "missing": ch.amo_missing(env),
                           "webhook_url": self._webhook_url("amocrm")}}

    # ------------------------------------------------------------------ the seller's Telegram bot (Marketing → Connections)
    def bot(self) -> Dict[str, Any]:
        """The seller's own Telegram bot: whether its token is saved, the bot's @name and how it is — never the token."""
        env = self.env()
        if not ch.bot_token(env):
            return {"set": False, "state": "off", "code": "tg_no_token"}
        return {"set": True, **ch.telegram_health(env)}

    def _front_tokens(self, env: Mapping[str, str]) -> set:
        """The tokens of the company's own bots (its Telegram fronts): never the seller's, which talks to customers."""
        fronts = (self.monitor.org().get("fronts") or {}).values()
        return {str(env.get(f.get("token_env") or "") or "").strip() for f in fronts
                if f.get("type") == "telegram" and f.get("token_env")} - {""}

    def set_bot_token(self, token: str) -> Dict[str, Any]:
        """Check a new token with Telegram (getMe; no webhook set on it) and save it as SELLER_BOT_TOKEN in the
        company's .env (mode 600). The token is never sent back, logged or kept anywhere else."""
        token = str(token or "").strip()
        if not BOT_TOKEN.fullmatch(token):
            raise SellerError("not a Telegram bot token", 400, "tg_token_format")
        env = self.env()
        if token in self._front_tokens(env):
            raise SellerError("this is one of the company's own bots", 400, "tg_token_front")
        try:
            me = ch.tg_call(token, "getMe", http_timeout=15)
            hook = ch.tg_call(token, "getWebhookInfo", http_timeout=15)
        except ch.SendError as exc:
            code = "tg_token_bad" if exc.code == "tg_refused" else exc.code
            raise SellerError(code, 400, code) from None
        if not me.get("is_bot", True):
            raise SellerError("not a bot", 400, "tg_token_bad")
        if hook.get("url"):
            raise SellerError("the bot has a webhook", 409, "tg_webhook_set")
        same = ch.bot_token(env) == token
        write_env(Path(self.monitor.company_dir) / ".env", {"SELLER_BOT_TOKEN": token})
        return {"ok": True, "bot": str(me.get("username") or ""), "same": same}

    def remove_bot_token(self) -> Dict[str, Any]:
        """Take the seller's bot away: customers who write to it are not read any more (the conversations stay)."""
        had = bool(ch.bot_token(self.env()))
        if had:
            write_env(Path(self.monitor.company_dir) / ".env", {"SELLER_BOT_TOKEN": None})
        return {"ok": True, "removed": had}

    # ------------------------------------------------------------------ reads
    def overview(self, params: Mapping[str, Any]) -> Dict[str, Any]:
        env = self.env()
        company = self.monitor.org().get("company") or {}

        def read(store):
            return (store.manager(SellerChannel).state(CHANNELS), store.manager(SellerOrder).open_counts(),
                    store.manager(SellerCustomer).waiting_by_channel(), store.manager(SellerOrder).kinds_ever(ORDER_KINDS))
        ai, counts, waiting, kinds = self._read(read)
        testing = self.testing()
        return {"now": ms(now()), "tz": company.get("timezone") or "", "company": company.get("name") or "",
                "live": not testing["on"], "testing": testing, "pause_minutes": ch.number(env, "SELLER_PAUSE_MINUTES"),
                "health": self._health(env, full=False), "ai": self._ai(ai), "orders_open": counts,
                "waiting": waiting, "kinds": kinds}

    @staticmethod
    def _ai(state: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        return {k: {"off": v["off"], "by": v["by"], "at": ms(v["at"])} for k, v in state.items()}

    def _health(self, env: Mapping[str, str], full: bool) -> Dict[str, Any]:
        tg = ch.telegram_health(env)
        accounts = ch.ig_accounts(env)
        if not accounts:
            ig: Dict[str, Any] = {"state": "off", "code": "ig_no_account"}
        else:
            hook = ch.webhook_health(env, self._webhook_url())
            parts = [hook]
            missing = [k for k in ("META_APP_SECRET", "SELLER_IG_VERIFY_TOKEN") if not env.get(k)]
            if missing:
                parts.append({"state": "bad", "code": "ig_keys_missing", "keys": missing})
            subs = [dict(ch.subscription_health(env, a), brand=a["brand"]) for a in accounts] if full else []
            parts += subs
            worst = ("bad" if any(p["state"] == "bad" for p in parts) else
                     "warn" if any(p["state"] in ("warn", "off") for p in parts) else "ok")
            ig = {"state": worst, "webhook": hook, "subscriptions": subs, "missing": missing}
        return {"telegram": tg, "telegram_account": ch.account_health(env), "instagram": ig,
                "amocrm": ch.amocrm_health(env)}

    def conversations(self, params: Mapping[str, Any]) -> Dict[str, Any]:
        q = str(params.get("q") or "").strip()[:100]
        rows, ai = self._read(lambda s: (s.manager(SellerCustomer).conversations(q if len(q) >= 2 else ""),
                                         s.manager(SellerChannel).state(CHANNELS)))
        t = now()
        items = []
        for r in rows:
            paused = bool(r["paused_until"] and r["paused_until"] > t)
            items.append({"id": r["id"], "channel": r["channel"], "brand": r["brand"], "name": display_name(r),
                          "handle": f"@{r['username']}" if r["username"] else "", "source": r["source"] or "",
                          "last_text": (r["last_text"] or "")[:200], "last_author": r["last_author"],
                          "last_dir": r["last_dir"], "last_error": r["last_error"], "last_kind": r["last_kind"],
                          "last_at": ms(r["last_at"]), "waiting_since": ms(r["waiting_since"]),
                          "paused": paused, "paused_until": ms(r["paused_until"]) if paused else None,
                          "taken_by": r["taken_by"] if paused else None, "orders": int(r["n_orders"]),
                          "leads": int(r["n_leads"]), "handoffs": int(r["n_handoffs"]), "stage": r["stage"],
                          "heat": r["heat"]})
        return {"items": items, "ai": self._ai(ai), "now": ms(t), "accounts": self.accounts(items)}

    def accounts(self, items: List[Dict[str, Any]]) -> List[Dict[str, str]]:
        """Every account customers write to, for the page's account picker: the seller's Telegram bot and each
        Instagram account the company answers on (META_BRANDS, else its one account), then any other a conversation
        names (an account since taken away), then amoCRM's chats; the company's own Telegram account ("tga") after the
        bot. A conversation belongs to "tg", "tga", "ig:<its brand>" or "amo"."""
        env = self.env()
        out: List[Dict[str, str]] = []
        if ch.bot_token(env) or any(i["channel"] == "tg" for i in items):
            out.append({"key": "tg", "channel": "tg", "brand": "", "username": ""})
        if ch.account_secret(env) or any(i["channel"] == "tga" for i in items):
            out.append({"key": "tga", "channel": "tga", "brand": "", "username": ""})
        seen = set()
        for a in ch.ig_accounts(env):
            if a["brand"] in seen:
                continue
            seen.add(a["brand"])
            out.append({"key": f"ig:{a['brand']}", "channel": "ig", "brand": a["brand"], "username": a["username"]})
        for brand in sorted({str(i["brand"] or "") for i in items if i["channel"] == "ig"} - seen):
            out.append({"key": f"ig:{brand}", "channel": "ig", "brand": brand, "username": ""})
        if env.get("AMOCRM_HOOK_KEY") or any(i["channel"] == "amo" for i in items):
            out.append({"key": "amo", "channel": "amo", "brand": "", "username": ""})
        return out

    def conversation(self, cid: int, params: Mapping[str, Any]) -> Dict[str, Any]:
        try:
            pages = max(1, min(int(params.get("pages") or 1), 20))
        except ValueError:
            pages = 1

        def read(s):
            c = s.manager(SellerCustomer).row(cid)
            if not c:
                raise SellerError("not found", 404, "not_found")
            page = s.manager(SellerMessage).page(cid, PAGE * pages)
            rows = page["rows"]
            since = rows[0]["created_at"] if rows and page["total"] > len(rows) else None
            return (c, page, s.manager(SellerOrder).since(cid, since), s.manager(SellerDemand).since(cid, since),
                    s.manager(SellerSearch).since(cid, since), s.manager(SellerOrder).of_customer(cid),
                    s.manager(SellerDemand).of_customer(cid), s.manager(SellerMessage).last_in(cid))
        c, page, orders, demand, searches, all_orders, all_demand, last_in = self._read(read)
        messages = [{"id": r["id"], "dir": r["direction"], "author": r["author"], "kind": r["kind"],
                     "text": r["text"] or "", "staff": r["staff"], "error": r["error"], "at": ms(r["created_at"]),
                     "media": [{"kind": m.get("kind", ""), "name": m.get("name", "")} for m in r["media"] or []
                               if m.get("kind") != "comment"]} for r in page["rows"]]
        taken = str(c.get("taken_by") or "")
        operator = taken.split(":", 1)[1].strip() if taken.startswith("amoCRM:") else ""

        def handed(o: Dict[str, Any]) -> bool:          # given to an operator in amoCRM (the owner, 2026-11-17: «amocrmga
            return (c["channel"] == "amo" and o["kind"] == "handoff"     # qo'shganingni yozgin habarlar orasida»)
                    and str(o["summary"] or "").startswith(HANDED))
        events = [{"type": "amo", "id": o["id"], "at": ms(o["created_at"]), "summary": o["summary"] or "",
                   "operator": operator} if handed(o) else
                  {"type": o["kind"], "id": o["id"], "at": ms(o["created_at"]), "summary": o["summary"] or "",
                   "status": o["status"], "phone": o["phone"], "name": o["name"]} for o in orders]
        events += [{"type": "demand", "at": ms(d["created_at"]), "summary": d["query"], "status": d["status"]}
                   for d in demand]
        events += [{"type": "search", "at": ms(x["created_at"]), "summary": x["query"], "found": x["found_count"]}
                   for x in searches]
        return {"customer": self._card(c, all_orders, all_demand, last_in), "messages": messages, "events": events,
                "total": page["total"], "more": page["total"] > len(page["rows"]), "now": ms(now())}

    def _card(self, c: Dict[str, Any], orders: List[Dict[str, Any]], demand: List[Dict[str, Any]],
              last_in: Optional[datetime]) -> Dict[str, Any]:
        t = now()
        paused = bool(c["paused_until"] and c["paused_until"] > t)
        window_open = c["channel"] != "ig" or bool(last_in and t - last_in < timedelta(hours=24))
        return {"id": c["id"], "channel": c["channel"], "brand": c["brand"], "ref": c["ref"],
                "name": display_name(c), "username": c["username"] or "",
                "handle": f"@{c['username']}" if c["username"] else "", "source": c["source"] or "",
                "created_at": ms(c["created_at"]), "phone": next((o["phone"] for o in orders if o["phone"]), ""),
                "paused": paused, "paused_until": ms(c["paused_until"]) if paused else None,
                "taken_by": c["taken_by"] if paused else None, "missed": len(c["missed"] or []),
                "last_in": ms(last_in), "window_open": window_open, "stage": c["stage"], "heat": c["heat"],
                "stage_by": c["stage_by"], "stage_at": ms(c["stage_at"]),
                "orders": [{"id": o["id"], "kind": o["kind"], "summary": o["summary"], "status": o["status"],
                            "name": o["name"], "phone": o["phone"], "delivery": o["delivery"], "address": o["address"],
                            "items": o["items"] or [], "at": ms(o["created_at"])} for o in orders],
                "demand": [{"query": d["query"], "status": d["status"], "at": ms(d["created_at"])} for d in demand]}

    def orders(self, params: Mapping[str, Any]) -> Dict[str, Any]:
        kind = str(params.get("kind") or "order")
        kind = kind if kind in ORDER_KINDS else "order"
        status = str(params.get("status") or "open")
        statuses = ((status,) if status in ORDER_STATUSES else OPEN if status == "open" else DONE if status == "closed"
                    else ORDER_STATUSES)                 # one status (the page's tabs), the open ones, the closed ones, all
        picked = str(params.get("brand") or "").strip()[:60]   # one brand's (the owner, 2026-11-14); "-": no brand known
        brand = None if not picked else "" if picked == "-" else picked
        names = list(ch.brand_rules(self.env()))      # the company's brands now (Marketing → Connections → Brands)
        current = names or None                       # "-" then also holds the brands removed or renamed since
        rows, counts, by_status, per_brand = self._read(lambda s: (
            s.manager(SellerOrder).listing(kind, statuses, brand=brand, current=current),
            s.manager(SellerOrder).open_counts(brand, current), s.manager(SellerOrder).status_counts(kind, brand, current),
            s.manager(SellerOrder).brand_counts(kind, statuses)))
        if not names:                                  # no brands set: the ones the rows name, as before
            names = sorted(b for b in per_brand if b)
        gone = sum(n for b, n in per_brand.items() if b and current and b not in current)
        brands = [{"brand": b, "n": per_brand.get(b, 0)} for b in names]
        if per_brand.get("") or gone or current:       # with brands, "no brand" is always one to pick (the owner,
            brands.append({"brand": "-", "n": per_brand.get("", 0) + gone})   # 2026-11-24/25: an entry no brand's ad
            # brought, and the rows of a brand removed or renamed — one brand left, the Leads listed five gone ones)
        return {"kind": kind, "status": status, "counts": counts, "by_status": by_status, "brand": picked,
                "brands": brands, "items": [{
            "id": r["id"], "kind": r["kind"], "customer_id": r["customer_id"], "channel": r["channel"], "brand": r["brand"],
            "customer": display_name({"name": r["cname"], "username": r["cuser"]}), "summary": r["summary"],
            "items": r["items"] or [], "name": r["name"], "phone": r["phone"], "delivery": r["delivery"],
            "address": r["address"], "source": r["source"], "link": r.get("link") or "", "status": r["status"],
            "username": r["cuser"] or "", "asked": r.get("asked") or "", "amount": r.get("amount"),
            "sheet_url": r.get("sheet_url") or "", "chat_url": ch.chat_url(r["channel"], r["cuser"] or ""),
            "handled_by": r["handled_by"],
            "handled_at": ms(r["handled_at"]), "at": ms(r["created_at"])} for r in rows]}

    def demand(self, params: Mapping[str, Any]) -> Dict[str, Any]:
        try:
            days = int(params.get("days") or 30)
        except ValueError:
            days = 30
        days = days if days in (7, 30, 90) else 30
        since = now() - timedelta(days=days)
        asked, missing = self._read(lambda s: (s.manager(SellerDemand).asked(since),
                                               s.manager(SellerSearch).not_found(since)))
        return {"days": days,
                "asked": [{"query": r["query"], "status": r["status"], "customers": int(r["customers"]),
                           "times": int(r["times"]), "product": r["product"] or "", "last_at": ms(r["last_at"])}
                          for r in asked],
                "not_found": [{"query": r["query"], "times": int(r["times"]), "customers": int(r["customers"]),
                               "last_at": ms(r["last_at"])} for r in missing]}

    def status(self, params: Mapping[str, Any]) -> Dict[str, Any]:
        env = self.env()
        t = now()

        def read(s):
            return (s.manager(SellerMessage).activity(t - timedelta(days=1), t - timedelta(days=7)),
                    s.manager(SellerMessage).today(self._day_start()), s.manager(SellerCustomer).waiting_by_channel(),
                    s.manager(SellerChannel).state(CHANNELS))
        activity, today, waiting, ai = self._read(read)
        stats = {c: {"incoming": 0, "sent": 0, "failed": 0, "held": 0, "waiting": waiting.get(c, 0)} for c in CHANNELS}
        for r in today:
            if r["channel"] in stats:
                stats[r["channel"]].update({k: int(r[k]) for k in ("incoming", "sent", "failed", "held")})
        return {"health": self._health(env, full=True), "setup": self.setup(), "ai": self._ai(ai), "today": stats,
                "activity": {k: {**v, "last_in": ms(v.get("last_in"))} for k, v in activity.items()},
                "settings": {"live": not self.testing()["on"], "testers": len(self.testing()["testers"]) + len(ch.testers(env)),
                             "pause_minutes": ch.number(env, "SELLER_PAUSE_MINUTES"),
                             "reply_delay": ch.number(env, "SELLER_REPLY_DELAY")}}

    def media(self, message_id: int, n: int) -> Tuple[bytes, str]:
        row = self._read(lambda s: s.manager(SellerMessage).media_of(message_id))
        items = (row or {}).get("media") or []
        if not row or n < 0 or n >= len(items):
            raise SellerError("not found", 404, "not_found")
        item, env = items[n], self.env()
        if item.get("stored"):                      # a picture staff sent from this page (seller/pictures.py)
            from agentco.apps.seller import pictures
            kept = pictures.read(self.monitor.company_dir, str(item["stored"]))
            if kept is None:
                raise SellerError("gone", 410, "gone")
            return kept
        try:
            if row["channel"] == "tg" and item.get("file_id"):
                content, ctype = ch.tg_file(env, str(item["file_id"]))
            elif row["channel"] == "tga" and item.get("file_id"):
                content, ctype = ch.tga_file(env, str(item["file_id"]))
            elif row["channel"] == "ig" and item.get("url"):
                content, ctype = ch.ig_file(str(item["url"]))
            else:
                raise SellerError("not found", 404, "not_found")
        except ch.SendError as exc:
            raise SellerError(exc.code, 410, exc.code) from None
        if str(item.get("kind") or "") in ("voice", "audio") and content:
            from agentco import audio
            try:                                    # every browser plays MP3: Telegram's Opus in OGG (.oga, often typed
                return audio.to_mp3(content, loud=True), "audio/mpeg"   # as nothing) and Instagram's AAC typed
            except audio.AudioError:                # video/mp4 do not; at one loudness, so a quiet one is heard
                pass                                # no ffmpeg here: the original, as it came
        return content, (item.get("mime") or ctype or "application/octet-stream").split(";")[0]

    # ------------------------------------------------------------------ changes
    def _customer(self, cid: int) -> Dict[str, Any]:
        c = self._write(lambda s: s.manager(SellerCustomer).row(cid))
        if not c:
            raise SellerError("not found", 404, "not_found")
        return c

    def send(self, cid: int, text: str, who: str) -> Dict[str, Any]:
        """A staff answer: the seller stops for this customer first (an answer it is just writing is then held, not
        sent), the message goes out, and the seller is told of it when it is back. Nothing sent: the seller goes on as
        before and the page says why."""
        text = (text or "").strip()
        if not text:
            raise SellerError("empty", 400, "empty")
        if len(text) > MAX_TEXT:
            raise SellerError("too long", 400, "too_long")
        c = self._customer(cid)
        refused = self._no_chat(c)
        if refused:
            return refused

        def out(env: Dict[str, str]) -> List[str]:
            if c["channel"] == "tg":
                return ch.tg_send(env, c["ref"], text)
            if c["channel"] == "tga":
                return ch.tga_send(env, c["ref"], text)
            return ch.ig_send(env, c["brand"], c["ref"], text)
        return self._staff_says(c, who, text, out)

    def send_picture(self, cid: int, data: bytes, who: str) -> Dict[str, Any]:
        """A picture staff send from the page (pasted or chosen, the owner, 2026-11-21): kept in the company's folder
        (seller/pictures.py), sent as a photo on Telegram (the bot or the account), and in Instagram Direct by the
        seller front's /made/<name> link, which the runtime serves from that folder for a while. The seller stops for
        this customer as for a staff answer; the conversation shows the picture."""
        from agentco.apps.seller import pictures
        c = self._customer(cid)
        refused = self._no_chat(c)
        if refused:
            return refused
        try:
            name = pictures.keep(self.monitor.company_dir, data)
        except pictures.PictureError as exc:
            raise SellerError(exc.code, 400, exc.code) from None
        upload = "picture" + Path(name).suffix

        def out(env: Dict[str, str]) -> List[str]:
            if c["channel"] == "tg":
                return ch.tg_photo(env, str(c["ref"]), data, name=upload)[0]
            if c["channel"] == "tga":
                return ch.tga_photo(env, str(c["ref"]), data, name=upload)[0]
            base = self._front_url(env)
            if not base.startswith("https://"):
                raise ch.SendError("ig_no_link", "the seller front is not on the internet (agentco front public seller)")
            return ch.ig_photo(env, str(c.get("brand") or ""), str(c["ref"]), f"{base}/made/{name}")
        return self._staff_says(c, who, "[rasm]", out, media=[{"kind": "photo", "stored": name}])

    @staticmethod
    def _no_chat(c: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
        if c["channel"] == "amo":                       # amoCRM's chats: staff answer in amoCRM itself
            return {"ok": False, "code": "amo_in_crm", "detail": ""}
        if c["channel"] == "form":                      # a lead form's entry: no chat to write in, a phone to call
            return {"ok": False, "code": "form_lead", "detail": ""}
        return None

    def _staff_says(self, c: Mapping[str, Any], who: str, line: str, out: Callable[[Dict[str, str]], List[str]],
                    media: Optional[list] = None) -> Dict[str, Any]:
        """A staff line sent by `out`: the seller stops for this customer first (an answer it is just writing is then
        held, not sent), the line goes out, and the seller is told of it when it is back. Nothing sent: the seller
        goes on as before, the line is kept with why, and the page says it."""
        cid, env, t = int(c["id"]), self.env(), now()
        before = (c["paused_until"], c["taken_by"])
        held = bool(before[0] and before[0] > t)
        until = max(before[0] or t, t + timedelta(minutes=ch.number(env, "SELLER_PAUSE_MINUTES")))
        self._write(lambda s: s.manager(SellerCustomer).pause(cid, until, before[1] if held and before[1] else who, t))
        try:
            mids = out(env)
        except ch.SendError as exc:
            reason = exc.code + (f": {exc.detail}" if exc.detail else "")

            def undo(s):
                s.manager(SellerCustomer).pause(cid, before[0], before[1], now())
                s.manager(SellerMessage).log(cid, "out", "staff", line, now(), staff=who, error=reason, media=media)
            self._write(undo)
            return {"ok": False, "code": exc.code, "detail": exc.detail}

        def kept(s):
            for m in mids:
                s.manager(SellerSeen).first_time(f"sent:{m}", now())
            s.manager(SellerMessage).log(cid, "out", "staff", line, now(), staff=who, mid=mids[-1] if mids else None,
                                         media=media)
            s.manager(SellerCustomer).add_missed(cid, f"Shop staff: {line}")
        self._write(kept)
        return {"ok": True, "paused_until": ms(until)}

    def take(self, cid: int, who: str) -> Dict[str, Any]:
        self._customer(cid)
        t = now()
        self._write(lambda s: s.manager(SellerCustomer).pause(cid, t + timedelta(days=TAKE_DAYS), who, t))
        return {"ok": True}

    def release(self, cid: int) -> Dict[str, Any]:
        self._customer(cid)
        self._write(lambda s: s.manager(SellerCustomer).pause(cid, None, None, now()))
        return {"ok": True}

    def stage(self, cid: int, body: Mapping[str, Any], who: str) -> Dict[str, Any]:
        self._customer(cid)
        stage = str(body["stage"]) if "stage" in body and body["stage"] is not None else None
        heat = str(body["heat"]) if "heat" in body and body["heat"] is not None else None
        if (stage is None and heat is None) or (stage and stage not in STAGES) or (heat and heat not in HEATS):
            raise SellerError("bad stage", 400, "bad_stage")
        self._write(lambda s: s.manager(SellerCustomer).set_stage(cid, who, now(), stage, heat))
        return {"ok": True, "stage": stage, "heat": heat}

    def order_status(self, oid: int, status: str, who: str) -> Dict[str, Any]:
        if status not in ORDER_STATUSES:
            raise SellerError("bad status", 400, "bad_status")
        row = self._write(lambda s: s.manager(SellerOrder).set_status(oid, status, who, now()))
        if not row:
            raise SellerError("not found", 404, "not_found")
        return {"ok": True, "kind": row["kind"], "customer": row["customer_id"]}

    # ------------------------------------------------------------------ who is told of new leads (the owner, 2026-11-21)
    def lead_notify(self) -> Dict[str, Any]:
        """The Telegram account the company's main bot tells of each new lead (seller_settings `lead_notify`), as the
        Leads tab shows it; none chosen: the package's own `notify` (the owner by default)."""
        row = self._read(lambda s: s.manager(SellerSetting).state("lead_notify")) or {}
        chat, _, label = (str(row.get("value") or "") if row.get("active") else "").partition(" ")
        return {"set": bool(chat), "chat": chat, "label": label or chat, "by": row.get("changed_by") if chat else None,
                "at": ms(row["changed_at"]) if chat else None, "bot": self._main_bot()}

    def set_lead_notify(self, typed: Any, who: str) -> Dict[str, Any]:
        """The account for new leads: a Telegram id, or a @username someone wrote to the company with (its id found in
        the bots' contacts and the seller's chats); the main bot greets it. One the bot cannot reach yet (it never
        opened the bot: the company's own Telegram account, say) is kept all the same, `reached` false, so the page
        says to press Start in the bot; until then each lead goes to the owner. "" goes back to the owner."""
        bare = str(typed or "").strip().lstrip("@")
        if not bare:
            self._write(lambda s: s.manager(SellerSetting).put("lead_notify", "", who, now()))
            return {"ok": True, "notify": self.lead_notify()}
        if re.fullmatch(r"\d{5,15}", bare):
            chat, label = bare, bare
        elif re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", bare):
            found = self._read(lambda s: s.manager(SellerCustomer).telegram_id_of(bare))
            if found is None:
                raise SellerError("unknown", 400, "notify_unknown")
            chat, label = str(found), "@" + bare
        else:
            raise SellerError("bad", 400, "notify_bad")
        reached = True
        try:
            self._tell(chat, "seller_notify_hello")
        except SellerError as exc:
            if exc.code != "notify_not_started":
                raise
            reached = False                               # kept: it gets the leads once it presses Start
        self._write(lambda s: s.manager(SellerSetting).put("lead_notify", f"{chat} {label}", who, now()))
        return {"ok": True, "notify": self.lead_notify(), "reached": reached}

    def test_lead_notify(self) -> Dict[str, Any]:
        chosen = self.lead_notify()
        if not chosen["set"]:
            raise SellerError("none", 400, "notify_none")
        self._tell(chosen["chat"], "seller_notify_test")
        return {"ok": True}

    def _tell(self, chat: str, key: str) -> None:
        """A message of the main bot (TELEGRAM_BOT_TOKEN) to `chat`, in the company's language."""
        from agentco.setup_text import MESSAGES
        org = self.monitor.org()
        lang = str(org.get("language") or "uz")
        text = MESSAGES[key].get(lang, MESSAGES[key]["uz"]).format(company=(org.get("company") or {}).get("name", ""))
        try:
            ch.tg_call(str(self.env().get("TELEGRAM_BOT_TOKEN") or "").strip(), "sendMessage", chat_id=chat, text=text)
        except ch.SendError as exc:
            if exc.code in ("tg_blocked", "tg_not_found", "tg_refused"):
                raise SellerError("not reached", 400, "notify_not_started") from None
            raise SellerError(exc.code, 502, "notify_no_bot" if exc.code == "tg_no_token" else exc.code) from None

    _bot_names: Dict[str, Tuple[float, str]] = {}

    def _main_bot(self) -> str:
        """The main bot's @username (for "open @… and press Start"), read once an hour; "" when not known."""
        import hashlib
        import time as clock_time
        token = str(self.env().get("TELEGRAM_BOT_TOKEN") or "").strip()
        if not token:
            return ""
        key = hashlib.sha256(token.encode()).hexdigest()[:12]
        hit = self._bot_names.get(key)
        if hit and clock_time.monotonic() - hit[0] < 3600:
            return hit[1]
        try:
            name = str((ch.tg_call(token, "getMe", http_timeout=10) or {}).get("username") or "")
        except ch.SendError:
            return hit[1] if hit else ""
        self._bot_names[key] = (clock_time.monotonic(), name)
        return name

    # ------------------------------------------------------------------ test mode (the owner, 2026-11-21)
    def testing(self) -> Dict[str, Any]:
        """Test mode as the page shows it: on or off, from the page (seller_settings) or .env (SELLER_LIVE), who
        switched it and when, and the page's testers by channel (.env's SELLER_TESTERS counted, never listed)."""
        env = self.env()

        def read(s):
            return s.manager(SellerSetting).state("test_mode"), s.manager(SellerTester).listed()
        flag, rows = self._read(read)
        typed = str(self._read(lambda s: s.manager(SellerSetting).text("reply_delay")) or "").strip()
        wait = {"seconds": int(float(typed)) if typed.replace(".", "", 1).isdigit() else int(ch.number(env, "SELLER_REPLY_DELAY")),
                "from": "page" if typed else "env"}
        return {"on": bool(flag["active"]) if flag else not ch.live(env), "from": "page" if flag else "env", "wait": wait,
                "by": (flag or {}).get("changed_by"), "at": ms(flag["changed_at"]) if flag else None,
                "testers": [{"id": int(r["id"]), "scope": r["scope"],
                             "who": r["who"] if str(r["who"]).isdigit() else "@" + str(r["who"]),
                             "by": r["added_by"], "at": ms(r["added_at"])} for r in rows],
                "env_testers": len(ch.testers(env))}

    def set_testing(self, on: Any, who: str) -> Dict[str, Any]:
        """Test mode on (only the testers get answers) or off (everyone does, where a channel's AI is on); the desk holds
        it within seconds. On also switches every channel's AI off (the owner, 2026-11-21: «sinov yoqilganda, qolgan
        hammasi o'chadi»): the page locks the switches while testing, and staff switch on what they want after it."""
        if not isinstance(on, bool):
            raise SellerError("bad value", 400, "bad_value")

        def change(s):
            s.manager(SellerSetting).flip("test_mode", on, who, now())
            if on:
                for c in CHANNELS:
                    s.manager(SellerChannel).set_ai(c, False, who, now())
            return s.manager(SellerChannel).state(CHANNELS)
        ai = self._ai(self._write(change))                  # written first: what follows reads it
        return {"ok": True, "testing": self.testing(), "ai": ai}

    def set_reply_delay(self, seconds: Any, who: str) -> Dict[str, Any]:
        """How long the desk waits for a customer's next message before answering them all at once (3–120 s; the
        owner, 2026-11-21: «odatda 15 sekund»); the desk holds it within seconds."""
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 3 <= seconds <= 120:
            raise SellerError("bad value", 400, "bad_value")
        self._write(lambda s: s.manager(SellerSetting).put("reply_delay", str(int(seconds)), who, now()))
        return {"ok": True, "testing": self.testing()}

    def add_tester(self, scope: Any, typed: Any, who: str) -> Dict[str, Any]:
        """A tester on Telegram (the bot and the account) or Instagram: an id, or a @username."""
        scope, name = str(scope or ""), str(typed or "").strip().lstrip("@").lower()
        if scope not in TEST_SCOPES or not TESTER[scope].fullmatch(name):
            raise SellerError("bad tester", 400, "bad_tester")
        tid = self._write(lambda s: s.manager(SellerTester).add(scope, name, who, now()))
        return {"ok": True, "added": tid is not None, "id": tid, "testing": self.testing()}

    def remove_tester(self, tester_id: int) -> Dict[str, Any]:
        gone = self._write(lambda s: s.manager(SellerTester).remove(int(tester_id)))
        if not gone:
            raise SellerError("not found", 404, "not_found")
        return {"ok": True, "scope": gone["scope"], "testing": self.testing()}

    def set_ai(self, channel: str, on: Any, who: str) -> Dict[str, Any]:
        targets = list(CHANNELS) if channel == "all" else [channel] if channel in CHANNELS else []
        if not targets or not isinstance(on, bool):
            raise SellerError("bad channel", 400, "bad_channel")

        def change(s):
            for c in targets:
                s.manager(SellerChannel).set_ai(c, on, who, now())
            return s.manager(SellerChannel).state(CHANNELS)
        return {"ok": True, "channels": targets, "ai": self._ai(self._write(change))}

