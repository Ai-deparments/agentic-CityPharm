"""Every query on the seller desk's tables (agentco/apps/seller/models.py). Writes come from the runtime (the channels
and the seller's tools) and from the Seller pages (staff answers, takes a customer, moves an order); reads are the
pages'. A conversation is read by its index (customer, id); today's numbers by time."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

from django.db import models

from agentco.apps.core.db import fetch, fetch_one, run

MISSED_KEEP = 20            # the seller is shown at most the last 20 lines it missed
LIST_LIMIT = 500


def _digits(phone: str) -> str:
    return "".join(ch for ch in phone or "" if ch.isdigit())


# Since when the customer waits: their first message after the company's last delivered one.
WAITING = """(SELECT MIN(m.created_at) FROM seller_messages m WHERE m.customer_id = c.id AND m.direction = 'in'
                AND m.kind <> 'comment'
                AND m.id > COALESCE((SELECT MAX(o.id) FROM seller_messages o WHERE o.customer_id = c.id
                                     AND o.direction = 'out' AND o.error IS NULL), 0))"""


# Where a customer (or what the seller saved for them) came from, by the source kept at the first contact.
ORIGIN = """CASE WHEN starts_with({s}, 'ad:') THEN 'ad' WHEN starts_with({s}, 'post:') THEN 'post'
                 WHEN starts_with({s}, 'story:') THEN 'story'
                 WHEN starts_with({s}, 'link:') OR starts_with({s}, 'tg:') THEN 'link' ELSE 'organic' END"""
ORIGINS = ("ad", "post", "story", "link", "organic")
SAVED = {"lead": "leads", "order": "orders", "handoff": "handoffs"}

# A customer's brand as the pages show it (customers `c`): the brand account they wrote to, else for amoCRM the brand
# whose account their chat came through ("" when not known yet).
BRAND = "CASE WHEN c.brand <> '' THEN c.brand ELSE c.amo_brand END"

# A customer who came from an ad is a lead from their first message (people a Direct ad brought were otherwise kept
# only as hand-overs, missing from the leads): one lead with no phone yet, dated when they came and with their ad as its source, unless they have a lead already; the
# seller's save_lead fills it in (fill_ad_lead). A lead the seller saved is one with a phone (SAVED_LEAD).
LEAD_FOR_AD = """
    INSERT INTO seller_orders (customer_id, kind, summary, items, name, phone, delivery, address, source, link,
                               status, created_at)
    SELECT c.id, 'lead', '', '[]'::jsonb, '', '', '', '', c.source, '', 'new', c.created_at
      FROM seller_customers c
     WHERE {where} AND starts_with(c.source, 'ad:')
       AND NOT EXISTS (SELECT 1 FROM seller_orders o WHERE o.customer_id = c.id AND o.kind = 'lead')"""
SAVED_LEAD = "NOT ({o}.kind = 'lead' AND {o}.phone = '')"


class SellerCustomerManager(models.Manager):
    # ------------------------------------------------------------------ what marketing reads
    def arrivals(self, since: datetime, zone: str, brand: Optional[str] = None, ads: int = 10) -> Dict[str, Any]:
        """Counted since `since`, never a name or a phone: the customers who wrote for the first time, by channel and
        by where they came from (an ad, a post, a story, a link, by themselves), the customers who wrote at all, the
        leads, orders and handoffs the seller saved, the ads that brought most people, and each day on the clock of
        `zone`. `brand`: that brand's Instagram account, the Telegram bot and the Telegram account (one of each for
        every brand)."""
        where, extra = ("", []) if brand is None else (" AND (c.brand = %s OR c.channel IN ('tg', 'tga'))", [brand])
        new = fetch(self.db, f"""
            SELECT (c.created_at AT TIME ZONE %s)::date AS day, c.channel, {ORIGIN.format(s='c.source')} AS origin,
                   COUNT(*) AS n
              FROM seller_customers c WHERE c.created_at >= %s{where} GROUP BY 1, 2, 3""", [zone, since, *extra])
        saved = fetch(self.db, f"""
            SELECT (o.created_at AT TIME ZONE %s)::date AS day, o.kind, {ORIGIN.format(s='o.source')} AS origin,
                   COUNT(*) AS n
              FROM seller_orders o JOIN seller_customers c ON c.id = o.customer_id
             WHERE o.created_at >= %s AND {SAVED_LEAD.format(o='o')}{where} GROUP BY 1, 2, 3""", [zone, since, *extra])
        wrote = fetch(self.db, f"""
            SELECT c.channel, COUNT(DISTINCT m.customer_id) AS n
              FROM seller_messages m JOIN seller_customers c ON c.id = m.customer_id
             WHERE m.created_at >= %s AND m.direction = 'in'{where} GROUP BY c.channel""", [since, *extra])
        top = fetch(self.db, f"""
            SELECT c.source, COUNT(*) AS customers,
                   COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM seller_orders o WHERE o.customer_id = c.id
                                                   AND o.kind = 'lead' AND o.phone <> '')) AS leads,
                   COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM seller_orders o
                                                   WHERE o.customer_id = c.id AND o.kind = 'order')) AS orders
              FROM seller_customers c
             WHERE c.created_at >= %s AND starts_with(c.source, 'ad:'){where}
             GROUP BY c.source ORDER BY customers DESC, c.source LIMIT %s""", [since, *extra, ads])
        days: Dict[Any, Dict[str, Any]] = {}

        def day(d: Any) -> Dict[str, Any]:
            return days.setdefault(d, {"day": d, "customers": 0, "from_ads": 0, "leads": 0, "orders": 0, "handoffs": 0})

        by_channel: Dict[str, int] = {"tg": 0, "ig": 0}
        by_origin = {k: 0 for k in ORIGINS}
        for r in new:
            n = int(r["n"])
            by_channel[r["channel"]] = by_channel.get(r["channel"], 0) + n
            by_origin[r["origin"]] += n
            d = day(r["day"])
            d["customers"] += n
            d["from_ads"] += n if r["origin"] == "ad" else 0
        counts = {k: 0 for k in SAVED.values()}
        from_ads = {"leads": 0, "orders": 0}
        for r in saved:
            n, key = int(r["n"]), SAVED[r["kind"]]
            counts[key] += n
            if r["origin"] == "ad" and key in from_ads:
                from_ads[key] += n
            day(r["day"])[key] += n
        ad_rows = []
        for r in top:
            ad_id, _, title = str(r["source"])[3:].partition(" · ")
            ad_rows.append({"ad_id": ad_id or None, "title": title or None, "customers": int(r["customers"]),
                            "leads": int(r["leads"]), "orders": int(r["orders"])})
        return {"new_customers": sum(by_channel.values()), "by_channel": by_channel, "by_origin": by_origin,
                "wrote": {r["channel"]: int(r["n"]) for r in wrote}, **counts,
                "from_ads": {"customers": by_origin["ad"], **from_ads}, "ads": ad_rows,
                "by_day": [days[k] for k in sorted(days)]}

    # ------------------------------------------------------------------ the channels
    def touch(self, channel: str, ref: str, now: datetime, brand: str = "", name: str = "",
              username: str = "") -> Dict[str, Any]:
        """The customer of this channel account, made the first time; a name or username the channel gives now
        replaces an older one (never with an empty one)."""
        row = fetch_one(self.db, """
            INSERT INTO seller_customers (channel, brand, ref, name, username, source, missed, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, '', '[]'::jsonb, %s, %s)
            ON CONFLICT (channel, brand, ref) DO UPDATE SET
              name = CASE WHEN EXCLUDED.name <> '' THEN EXCLUDED.name ELSE seller_customers.name END,
              username = CASE WHEN EXCLUDED.username <> '' THEN EXCLUDED.username ELSE seller_customers.username END,
              updated_at = EXCLUDED.updated_at
            RETURNING *, (xmax = 0) AS added""", (channel, brand or "", str(ref), (name or "")[:200],
                                                  (username or "")[:100], now, now))
        return row

    def row(self, customer_id: int) -> Optional[Dict[str, Any]]:
        return fetch_one(self.db, "SELECT * FROM seller_customers WHERE id = %s", (customer_id,))

    def set_source_once(self, customer_id: int, source: str) -> None:
        """Where the customer came from, kept from the first contact on; from an ad, they are a lead too (LEAD_FOR_AD)."""
        run(self.db, "UPDATE seller_customers SET source = %s WHERE id = %s AND source = ''",
            ((source or "organic")[:300], customer_id))
        run(self.db, LEAD_FOR_AD.format(where="c.id = %s"), (customer_id,))

    def set_ad_source(self, customer_id: int, source: str) -> None:
        """An amoCRM customer found to have come from an ad (its lead's Meta Ads fields): the ad replaces the channel's
        plain "amo" / "amo:<messenger>" source, never another source; they are a lead too (LEAD_FOR_AD)."""
        run(self.db, """UPDATE seller_customers SET source = %s
                         WHERE id = %s AND (source = '' OR source = 'amo' OR starts_with(source, 'amo:'))""",
            ((source or "")[:300], customer_id))
        run(self.db, LEAD_FOR_AD.format(where="c.id = %s"), (customer_id,))

    def leads_for_ads(self, since: datetime) -> int:
        """Every customer who came from an ad since `since` and has no lead gets one (LEAD_FOR_AD): the ones who came
        before the desk made them itself. How many were made."""
        return run(self.db, LEAD_FOR_AD.format(where="c.created_at >= %s"), (since,))

    def set_profile(self, customer_id: int, name: str = "", username: str = "") -> None:
        run(self.db, """UPDATE seller_customers SET
                          name = CASE WHEN %s <> '' THEN %s ELSE name END,
                          username = CASE WHEN %s <> '' THEN %s ELSE username END WHERE id = %s""",
            (name[:200], name[:200], username[:100], username[:100], customer_id))

    def nameless(self, channel: str, since: datetime, limit: int = 200) -> List[Dict[str, Any]]:
        """Customers of a channel known by neither name nor username, who wrote lately: their profiles to read."""
        return fetch(self.db, """SELECT id, brand, ref FROM seller_customers
                                  WHERE channel = %s AND name = '' AND username = '' AND updated_at > %s
                                  ORDER BY updated_at DESC LIMIT %s""", (channel, since, limit))

    def telegram_id_of(self, username: str) -> Optional[int]:
        """The Telegram id behind a @username someone wrote to the company with (the main bots' contacts, then the
        seller's bot and the company's account; Telegram's ids are one per person across every bot); None if unknown."""
        name = (username or "").strip().lstrip("@").lower()
        if not name:
            return None
        row = fetch_one(self.db, """SELECT telegram_id AS id FROM telegram_contacts WHERE lower(username) = %s
                                     ORDER BY last_seen DESC LIMIT 1""", (name,))
        if not row:
            row = fetch_one(self.db, """SELECT ref AS id FROM seller_customers WHERE channel IN ('tg', 'tga')
                                         AND lower(username) = %s ORDER BY updated_at DESC LIMIT 1""", (name,))
        return int(row["id"]) if row and str(row["id"]).lstrip("-").isdigit() else None

    def pause(self, customer_id: int, until: Optional[datetime], taken_by: Optional[str], now: datetime) -> None:
        run(self.db, "UPDATE seller_customers SET paused_until = %s, taken_by = %s, updated_at = %s WHERE id = %s",
            (until, (taken_by or None) and taken_by[:80], now, customer_id))

    def add_missed(self, customer_id: int, line: str) -> None:
        """A line the seller did not see (staff answered meanwhile): shown with the customer's next message."""
        run(self.db, """UPDATE seller_customers SET missed =
                          (SELECT COALESCE(jsonb_agg(x ORDER BY n), '[]'::jsonb) FROM
                             (SELECT x, n FROM jsonb_array_elements(missed || %s::jsonb) WITH ORDINALITY AS t(x, n)
                              ORDER BY n DESC LIMIT %s) last)
                        WHERE id = %s""", (json.dumps([line[:2000]], ensure_ascii=False), MISSED_KEEP, customer_id))

    def left_waiting(self, now: datetime, limit: int = 50, skip: Sequence[str] = (),
                     quiet: Sequence[str] = ()) -> List[int]:
        """Customers who wrote while the seller was silent (their lines in `missed`), are no longer with staff nor on
        a channel whose AI is off, and still have no answer: the seller answers them now (desk.wake_waiting). A scan of
        seller_customers, which holds one row per customer, filtered first by `missed`, which is empty for nearly all.
        `skip`: channels the seller cannot write to first (amoCRM's: only a waiting Salesbot request); `quiet`: the
        brands whose customers the AI does not answer (META_BRANDS seller_ai: false)."""
        rows = fetch(self.db, f"""
            SELECT c.id FROM seller_customers c
             WHERE c.missed <> '[]'::jsonb AND (c.paused_until IS NULL OR c.paused_until <= %s)
               AND NOT (c.channel = ANY(%s::text[])) AND NOT (c.brand = ANY(%s::text[]))
               AND NOT EXISTS (SELECT 1 FROM seller_channels s WHERE s.channel = c.channel AND s.ai_off)
               AND {WAITING} IS NOT NULL
             ORDER BY c.id LIMIT %s""", (now, list(skip), list(quiet), limit))
        return [int(r["id"]) for r in rows]

    def take_missed(self, customer_id: int) -> List[str]:
        row = fetch_one(self.db, """
            WITH old AS (SELECT id, missed FROM seller_customers WHERE id = %s FOR UPDATE)
            UPDATE seller_customers c SET missed = '[]'::jsonb FROM old
             WHERE c.id = old.id AND old.missed <> '[]'::jsonb RETURNING old.missed AS old""", (customer_id,))
        return [str(x) for x in (row or {}).get("old") or []]

    def set_stage(self, customer_id: int, who: str, now: datetime, stage: Optional[str] = None,
                  heat: Optional[str] = None) -> None:
        """Only the given fields change ("" clears one); the caller checked the values."""
        sets, args = [], []
        if stage is not None:
            sets.append("stage = %s")
            args.append(stage or None)
        if heat is not None:
            sets.append("heat = %s")
            args.append(heat or None)
        if not sets:
            return
        run(self.db, f"UPDATE seller_customers SET {', '.join(sets)}, stage_by = %s, stage_at = %s WHERE id = %s",
            (*args, who[:80], now, customer_id))

    # ------------------------------------------------------------------ the evening question (amoCRM)
    def set_lead(self, customer_id: int, lead: str) -> None:
        """The amoCRM lead this customer's chat is on now (the desk learns it from each line)."""
        lead = str(lead or "").strip()[:40]
        if lead:
            run(self.db, "UPDATE seller_customers SET lead = %s WHERE id = %s AND lead IS DISTINCT FROM %s",
                (lead, customer_id, lead))

    def set_amo_brand(self, customer_id: int, brand: str) -> None:
        """The brand whose account this amoCRM chat came through (the desk finds it from the chat's source)."""
        brand = str(brand or "").strip()[:60]
        if brand:
            run(self.db, "UPDATE seller_customers SET amo_brand = %s WHERE id = %s AND amo_brand IS DISTINCT FROM %s",
                (brand, customer_id, brand))

    def amo_without_brand(self, limit: int = 1000) -> List[Dict[str, Any]]:
        """amoCRM customers whose brand is not known yet but whose lead is (the desk reads the lead's source)."""
        return fetch(self.db, """SELECT id, lead FROM seller_customers WHERE channel = 'amo' AND amo_brand = ''
                                   AND lead IS NOT NULL ORDER BY id DESC LIMIT %s""", (limit,))

    def to_nudge(self, day_start: datetime, now: datetime, quiet: Sequence[str] = (), limit: int = 200) -> List[int]:
        """amoCRM customers who wrote today (since `day_start`, the company's midnight) and went silent after the
        seller's last answer, and who are the seller's (not with staff, AI on, their brand not quiet, not asked this
        evening, their lead not closed since they last wrote): each gets one evening question (desk.evening)."""
        rows = fetch(self.db, """
            SELECT c.id FROM seller_customers c
             WHERE c.channel = 'amo' AND (c.paused_until IS NULL OR c.paused_until <= %s)
               AND NOT (c.amo_brand = ANY(%s::text[]))
               AND NOT EXISTS (SELECT 1 FROM seller_channels s WHERE s.channel = c.channel AND s.ai_off)
               AND (c.nudged_at IS NULL OR c.nudged_at < %s)
               AND EXISTS (SELECT 1 FROM seller_messages i WHERE i.customer_id = c.id AND i.direction = 'in'
                           AND i.kind <> 'comment' AND i.created_at >= %s
                           AND (c.closed_at IS NULL OR i.created_at > c.closed_at))
               AND (SELECT m.direction || ':' || m.author FROM seller_messages m
                     WHERE m.customer_id = c.id AND m.kind <> 'comment' AND (m.direction = 'in' OR m.error IS NULL)
                     ORDER BY m.id DESC LIMIT 1) = 'out:bot'
             ORDER BY c.id LIMIT %s""", (now, list(quiet), day_start, day_start, limit))
        return [int(r["id"]) for r in rows]

    def nudged(self, customer_id: int, at: datetime) -> None:
        run(self.db, "UPDATE seller_customers SET nudged_at = %s WHERE id = %s", (at, customer_id))

    def to_close(self, asked_before: datetime, now: datetime, quiet: Sequence[str] = (), limit: int = 200) -> List[int]:
        """amoCRM customers asked the evening question at or before `asked_before` (the evening before) who have not
        written since, still the seller's: their lead is closed as not sold (desk.evening)."""
        rows = fetch(self.db, """
            SELECT c.id FROM seller_customers c
             WHERE c.channel = 'amo' AND c.nudged_at IS NOT NULL AND c.nudged_at <= %s
               AND (c.closed_at IS NULL OR c.closed_at < c.nudged_at)
               AND (c.paused_until IS NULL OR c.paused_until <= %s)
               AND NOT (c.amo_brand = ANY(%s::text[]))
               AND NOT EXISTS (SELECT 1 FROM seller_channels s WHERE s.channel = c.channel AND s.ai_off)
               AND NOT EXISTS (SELECT 1 FROM seller_messages i WHERE i.customer_id = c.id AND i.direction = 'in'
                               AND i.kind <> 'comment' AND i.created_at > c.nudged_at)
             ORDER BY c.id LIMIT %s""", (asked_before, now, list(quiet), limit))
        return [int(r["id"]) for r in rows]

    def closed(self, customer_id: int, at: datetime) -> None:
        """The customer's lead closed as not sold: their card's stage is "lost" too."""
        run(self.db, """UPDATE seller_customers SET closed_at = %s, stage = 'lost', stage_by = 'seller', stage_at = %s
                         WHERE id = %s""", (at, at, customer_id))

    # ------------------------------------------------------------------ the pages
    def conversations(self, q: str = "", limit: int = LIST_LIMIT) -> List[Dict[str, Any]]:
        """Every customer who wrote, the newest conversation first: their last line, since when they wait, and how
        many orders, leads and open handoffs they have. `q` finds a name, @username, phone or words they wrote."""
        where, args = "", []
        if q:
            like = f"%{q.strip().lstrip('@')}%"
            where = """WHERE (c.name ILIKE %s OR c.username ILIKE %s OR c.ref ILIKE %s
                        OR EXISTS (SELECT 1 FROM seller_orders o WHERE o.customer_id = c.id
                                   AND (o.phone ILIKE %s OR o.name ILIKE %s))
                        OR EXISTS (SELECT 1 FROM seller_messages m WHERE m.customer_id = c.id AND m.text ILIKE %s))"""
            args = [like] * 6
        return fetch(self.db, f"""
            SELECT c.id, c.channel, c.brand, c.ref, c.name, c.username, c.source, c.paused_until, c.taken_by,
                   c.created_at, c.stage, c.heat,
                   l.text AS last_text, l.author AS last_author, l.direction AS last_dir, l.error AS last_error,
                   l.kind AS last_kind, l.created_at AS last_at, {WAITING} AS waiting_since,
                   (SELECT COUNT(*) FROM seller_orders o WHERE o.customer_id = c.id AND o.kind = 'order') AS n_orders,
                   (SELECT COUNT(*) FROM seller_orders o WHERE o.customer_id = c.id AND o.kind = 'lead') AS n_leads,
                   (SELECT COUNT(*) FROM seller_orders o WHERE o.customer_id = c.id AND o.kind = 'handoff'
                      AND o.status IN ('new', 'in_progress')) AS n_handoffs
              FROM seller_customers c
              JOIN LATERAL (SELECT text, author, direction, error, kind, created_at FROM seller_messages m
                             WHERE m.customer_id = c.id ORDER BY m.id DESC LIMIT 1) l ON TRUE
             {where}
             ORDER BY l.created_at DESC LIMIT %s""", (*args, limit))

    def waiting_by_channel(self) -> Dict[str, int]:
        rows = fetch(self.db, f"""SELECT c.channel, COUNT(*) AS n FROM seller_customers c
                                    WHERE {WAITING} IS NOT NULL GROUP BY c.channel""")
        return {r["channel"]: int(r["n"]) for r in rows}


class SellerMessageManager(models.Manager):
    def log(self, customer_id: int, direction: str, author: str, text: str, now: datetime, *, kind: str = "dm",
            mid: Optional[str] = None, staff: Optional[str] = None, error: Optional[str] = None,
            media: Optional[list] = None) -> Optional[int]:
        """One line; the same channel message id is kept once (None then)."""
        row = fetch_one(self.db, """
            INSERT INTO seller_messages (customer_id, direction, author, kind, text, mid, staff, error, media, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (mid) DO NOTHING RETURNING id""",
                        (customer_id, direction, author, kind, (text or "")[:20000], (mid or None) and mid[:200],
                         (staff or None) and staff[:80], (error or None) and error[:500],
                         json.dumps(media, ensure_ascii=False) if media else None, now))
        return int(row["id"]) if row else None

    def sent_like(self, customer_id: int, text: str, since: datetime) -> bool:
        """Whether the seller or staff (the page) sent this customer these words since `since`: Meta's echo of our own
        Instagram message carries another id than the send call gave, so the echo is known by its words (a part of a
        longer answer Instagram split; an empty echo is our picture)."""
        text = (text or "").strip()
        row = fetch_one(self.db, """
            SELECT 1 AS ok FROM seller_messages
             WHERE customer_id = %s AND direction = 'out' AND author IN ('bot', 'staff') AND error IS NULL
               AND created_at >= %s AND (CASE WHEN %s = '' THEN text = '[rasm]' ELSE position(%s IN text) > 0 END)
             LIMIT 1""", (customer_id, since, text, text))
        return bool(row)

    def after(self, last_id: int, limit: int) -> List[Dict[str, Any]]:
        """The lines after `last_id`, oldest first, with their customer: every line once and in order, by the primary
        key (the seller-desk package's copy of every message in the company's Google Sheet)."""
        return fetch(self.db, """
            SELECT m.id, m.direction, m.author, m.kind, m.text, m.staff, m.error, m.created_at,
                   c.id AS customer_id, c.channel, c.brand, c.amo_brand, c.name, c.username
              FROM seller_messages m JOIN seller_customers c ON c.id = m.customer_id
             WHERE m.id > %s ORDER BY m.id LIMIT %s""", (int(last_id), int(limit)))

    def page(self, customer_id: int, limit: int) -> Dict[str, Any]:
        """The newest `limit` lines, oldest first, and how many there are."""
        rows = fetch(self.db, "SELECT * FROM seller_messages WHERE customer_id = %s ORDER BY id DESC LIMIT %s",
                     (customer_id, limit))
        total = fetch_one(self.db, "SELECT COUNT(*) AS n FROM seller_messages WHERE customer_id = %s",
                          (customer_id,))["n"]
        return {"rows": list(reversed(rows)), "total": int(total)}

    def last_in(self, customer_id: int) -> Optional[datetime]:
        row = fetch_one(self.db, """SELECT MAX(created_at) AS t FROM seller_messages WHERE customer_id = %s
                                      AND direction = 'in' AND kind <> 'comment'""", (customer_id,))
        return row["t"] if row else None

    def media_of(self, message_id: int) -> Optional[Dict[str, Any]]:
        return fetch_one(self.db, """SELECT m.id, m.media, c.id AS customer_id, c.channel, c.brand
                                       FROM seller_messages m JOIN seller_customers c ON c.id = m.customer_id
                                      WHERE m.id = %s""", (message_id,))

    def ours(self, mid: str) -> bool:
        """A channel message the company sent from here (an Instagram echo of it is not staff typing by hand)."""
        return fetch_one(self.db, "SELECT 1 AS x FROM seller_messages WHERE mid = %s AND direction = 'out'",
                         (mid,)) is not None

    def today(self, since: datetime) -> List[Dict[str, Any]]:
        """Per channel since `since`: customers' messages, the seller's delivered answers, its failed ones and those
        held (staff had the customer or AI was off)."""
        return fetch(self.db, """
            SELECT c.channel,
                   COUNT(*) FILTER (WHERE m.direction = 'in' AND m.kind <> 'command') AS incoming,
                   COUNT(*) FILTER (WHERE m.author = 'bot' AND m.error IS NULL) AS sent,
                   COUNT(*) FILTER (WHERE m.author = 'bot' AND m.error IS NOT NULL
                                    AND m.error NOT IN ('held', 'ai_off', 'test_mode')) AS failed,
                   COUNT(*) FILTER (WHERE m.author = 'bot' AND m.error IN ('held', 'ai_off')) AS held
              FROM seller_messages m JOIN seller_customers c ON c.id = m.customer_id
             WHERE m.created_at >= %s GROUP BY c.channel""", (since,))

    def activity(self, day_ago: datetime, week_ago: datetime) -> Dict[str, Dict[str, Any]]:
        """Per channel: customers who wrote in the last day and week, the last day's messages from customers, and
        when a customer last wrote at all."""
        out: Dict[str, Dict[str, Any]] = {}
        for r in fetch(self.db, """
                SELECT c.channel,
                       COUNT(DISTINCT m.customer_id) FILTER (WHERE m.created_at > %s) AS customers_day,
                       COUNT(DISTINCT m.customer_id) AS customers_week,
                       COUNT(*) FILTER (WHERE m.created_at > %s AND m.direction = 'in') AS messages_day
                  FROM seller_messages m JOIN seller_customers c ON c.id = m.customer_id
                 WHERE m.created_at > %s GROUP BY c.channel""", (day_ago, day_ago, week_ago)):
            out[r["channel"]] = {k: int(r[k]) for k in ("customers_day", "customers_week", "messages_day")}
        for r in fetch(self.db, """SELECT c.channel, MAX(m.created_at) AS last_in
                                     FROM seller_messages m JOIN seller_customers c ON c.id = m.customer_id
                                    WHERE m.direction = 'in' GROUP BY c.channel"""):
            out.setdefault(r["channel"], {"customers_day": 0, "customers_week": 0, "messages_day": 0})["last_in"] = \
                r["last_in"]
        return out


# A handoff that gave an amoCRM customer to a person (the seller-desk package's save_lead with a phone, hand_over):
# its summary starts with one of these. The pages show it as «added to amoCRM: <the operator>».
HANDED = ("Telefon:", "Narx:", "Ish vaqti:")


class SellerOrderManager(models.Manager):
    def add(self, customer_id: int, kind: str, summary: str, now: datetime, items: Optional[list] = None,
            name: str = "", phone: str = "", delivery: str = "", address: str = "", source: str = "",
            assigned_to: Any = None, link: str = "", asked: str = "", amount: Optional[int] = None) -> int:
        obj = self.create(customer_id=customer_id, kind=kind, summary=(summary or "")[:2000], items=items or [],
                          name=(name or "")[:200], phone=(phone or "")[:40], delivery=delivery or "",
                          address=(address or "")[:500], source=(source or "")[:300],
                          link=(link or "")[:500] if str(link or "").startswith("https://") else "",
                          asked=(asked or "")[:1000], amount=amount if amount is not None and amount >= 0 else None,
                          assigned_to=str(assigned_to)[:40] if assigned_to else None, created_at=now)
        return obj.id

    def fill_ad_lead(self, customer_id: int, summary: str, name: str = "", phone: str = "",
                     address: str = "", asked: str = "", amount: Optional[int] = None) -> Optional[int]:
        """The lead this customer got by coming from an ad (no phone yet, still open), filled in with what the seller
        saved: one lead for one person, never a second beside it. Its id, or None when there is none."""
        row = fetch_one(self.db, """
            UPDATE seller_orders SET summary = %s, name = %s, phone = %s, address = %s, asked = %s, amount = %s
             WHERE id = (SELECT id FROM seller_orders WHERE customer_id = %s AND kind = 'lead' AND phone = ''
                            AND status IN ('new', 'in_progress') ORDER BY id LIMIT 1)
            RETURNING id""", ((summary or "")[:2000], (name or "")[:200], (phone or "")[:40], (address or "")[:500],
                              (asked or "")[:1000], amount if amount is not None and amount >= 0 else None,
                              customer_id))
        return int(row["id"]) if row else None

    def recent_open_lead(self, customer_id: int, since: datetime) -> Optional[int]:
        """This customer's lead still open, left lately (in a chat a lead needs no phone: saved once all the same)."""
        row = fetch_one(self.db, """SELECT id FROM seller_orders WHERE customer_id = %s AND kind = 'lead'
                                       AND status IN ('new', 'in_progress') AND created_at > %s
                                     ORDER BY id DESC LIMIT 1""", (customer_id, since))
        return int(row["id"]) if row else None

    def update_lead(self, order_id: int, phone: str = "", name: str = "", address: str = "", summary: str = "",
                    asked: str = "", amount: Optional[int] = None) -> None:
        """What the customer gave since their lead was saved (a phone, a name, a sum): filled in, never emptied."""
        run(self.db, """UPDATE seller_orders SET phone = CASE WHEN %s <> '' THEN %s ELSE phone END,
                                                 name = CASE WHEN %s <> '' THEN %s ELSE name END,
                                                 address = CASE WHEN %s <> '' THEN %s ELSE address END,
                                                 summary = CASE WHEN %s <> '' THEN %s ELSE summary END,
                                                 asked = CASE WHEN %s <> '' THEN %s ELSE asked END,
                                                 amount = COALESCE(%s, amount)
                          WHERE id = %s""",
            (phone[:40], phone[:40], name[:200], name[:200], address[:500], address[:500], summary[:2000],
             summary[:2000], asked[:1000], asked[:1000], amount if amount is not None and amount >= 0 else None,
             order_id))

    def set_sheet_url(self, order_id: int, url: str) -> None:
        if str(url or "").startswith("https://"):
            run(self.db, "UPDATE seller_orders SET sheet_url = %s WHERE id = %s", (url[:500], order_id))

    def without_sheet(self, since: datetime, before: datetime, limit: int = 20) -> List[int]:
        """Leads saved between `since` and `before` that are not in the Google Sheet yet (no Google key then, or Google
        failed), oldest first: their ids."""
        return [int(r["id"]) for r in fetch(self.db, """SELECT id FROM seller_orders
                                                         WHERE kind = 'lead' AND COALESCE(sheet_url, '') = ''
                                                           AND created_at > %s AND created_at < %s
                                                         ORDER BY id LIMIT %s""", (since, before, limit))]

    def lead_row(self, order_id: int) -> Optional[Dict[str, Any]]:
        """A lead with its customer (the sheet's row and the managers' message are made from it)."""
        return fetch_one(self.db, """SELECT o.*, c.channel, c.ref, c.name AS cname, c.username AS cuser
                                       FROM seller_orders o JOIN seller_customers c ON c.id = o.customer_id
                                      WHERE o.id = %s""", (order_id,))

    def next_assignee(self, users: Sequence[Any], customer_id: Optional[int] = None) -> Any:
        """Who gets the next amoCRM task (AMOCRM_TASK_USERS, in their order). A customer one of these people already
        has keeps them (the owner, 2026-11-14: a child's handoff went to one manager, the same customer's price to the
        next, and the deal and the first task ended with two people). Else whose turn it is: the one after whoever got
        the last new customer of these people, around again after the last; the first when none had one yet. A
        customer's later tasks never move the turn. None: no list."""
        users = [str(u) for u in users if str(u or "").strip()]
        if not users:
            return None
        if customer_id is not None:
            mine = fetch_one(self.db, """SELECT assigned_to FROM seller_orders WHERE customer_id = %s
                                          AND assigned_to = ANY(%s) ORDER BY id DESC LIMIT 1""", (customer_id, users))
            if mine:
                return str(mine["assigned_to"])
        last = fetch_one(self.db, """SELECT o.assigned_to FROM seller_orders o WHERE o.assigned_to = ANY(%s)
                                      AND NOT EXISTS (SELECT 1 FROM seller_orders p WHERE p.customer_id = o.customer_id
                                                      AND p.assigned_to = ANY(%s) AND p.id < o.id)
                                      ORDER BY o.id DESC LIMIT 1""", (users, users))
        if not last:
            return users[0]
        return users[(users.index(str(last["assigned_to"])) + 1) % len(users)]

    def of_customer(self, customer_id: int, limit: int = 50) -> List[Dict[str, Any]]:
        return fetch(self.db, "SELECT * FROM seller_orders WHERE customer_id = %s ORDER BY id DESC LIMIT %s",
                     (customer_id, limit))

    def since(self, customer_id: int, since: Optional[datetime]) -> List[Dict[str, Any]]:
        if since is None:
            return fetch(self.db, "SELECT * FROM seller_orders WHERE customer_id = %s ORDER BY id", (customer_id,))
        return fetch(self.db, "SELECT * FROM seller_orders WHERE customer_id = %s AND created_at >= %s ORDER BY id",
                     (customer_id, since))

    @staticmethod
    def _of_brand(brand: Optional[str], current: Optional[Sequence[str]]) -> Tuple[str, tuple]:
        """The WHERE part for one brand's rows: None = every brand; a name = that brand's; "" = no brand known, and —
        when `current` (the company's brands now) is given — every brand no longer among them, removed or renamed (RB
        Academy, 2026-11-25: one brand left, the Leads still listed five gone ones)."""
        if brand is None:
            return "TRUE", ()
        if brand or not current:
            return f"{BRAND} = %s", (brand,)
        return f"({BRAND} = '' OR NOT ({BRAND} = ANY(%s)))", (list(current),)

    def listing(self, kind: str, statuses: Sequence[str], limit: int = 300,
                brand: Optional[str] = None, current: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
        """This kind's rows in these statuses, newest first, with their customer; `brand`: only that brand's (the
        customer's brand, or for amoCRM the brand its chat came through; "" = none known, with `current` also the
        brands gone), None = every brand."""
        where, args = self._of_brand(brand, current)
        return fetch(self.db, f"""
            SELECT o.*, c.name AS cname, c.username AS cuser, c.channel, c.ref, {BRAND} AS brand
              FROM seller_orders o JOIN seller_customers c ON c.id = o.customer_id
             WHERE o.kind = %s AND o.status = ANY(%s) AND {where}
             ORDER BY o.id DESC LIMIT %s""", (kind, list(statuses), *args, limit))

    def brand_counts(self, kind: str, statuses: Sequence[str]) -> Dict[str, int]:
        """How many of this kind in these statuses each brand has ("" = no brand known): the page's brand picker."""
        rows = fetch(self.db, f"""SELECT {BRAND} AS brand, COUNT(*) AS n FROM seller_orders o
                                    JOIN seller_customers c ON c.id = o.customer_id
                                   WHERE o.kind = %s AND o.status = ANY(%s) GROUP BY 1""", (kind, list(statuses)))
        return {r["brand"]: int(r["n"]) for r in rows}

    def kinds_ever(self, kinds: Sequence[str]) -> List[str]:
        """The kinds of these the desk ever kept (the page shows Orders only to a company that has had one)."""
        return [r["k"] for r in fetch(self.db, """SELECT k FROM unnest(%s::text[]) AS k
                                                    WHERE EXISTS (SELECT 1 FROM seller_orders o WHERE o.kind = k)""",
                                     (list(kinds),))]

    def status_counts(self, kind: str, brand: Optional[str] = None,
                      current: Optional[Sequence[str]] = None) -> Dict[str, int]:
        """How many of this kind are in each status (the page's tabs), of one brand when given (as listing)."""
        if brand is None:
            rows = fetch(self.db, "SELECT status, COUNT(*) AS n FROM seller_orders WHERE kind = %s GROUP BY status",
                         (kind,))
        else:
            where, args = self._of_brand(brand, current)
            rows = fetch(self.db, f"""SELECT o.status, COUNT(*) AS n FROM seller_orders o
                                        JOIN seller_customers c ON c.id = o.customer_id
                                       WHERE o.kind = %s AND {where} GROUP BY o.status""", (kind, *args))
        return {r["status"]: int(r["n"]) for r in rows}

    def open_counts(self, brand: Optional[str] = None, current: Optional[Sequence[str]] = None) -> Dict[str, int]:
        if brand is None:
            rows = fetch(self.db, """SELECT kind, COUNT(*) AS n FROM seller_orders
                                       WHERE status IN ('new', 'in_progress') GROUP BY kind""")
        else:
            where, args = self._of_brand(brand, current)
            rows = fetch(self.db, f"""SELECT o.kind, COUNT(*) AS n FROM seller_orders o
                                        JOIN seller_customers c ON c.id = o.customer_id
                                       WHERE o.status IN ('new', 'in_progress') AND {where} GROUP BY o.kind""", args)
        return {r["kind"]: int(r["n"]) for r in rows}

    def set_status(self, order_id: int, status: str, who: str, now: datetime) -> Optional[Dict[str, Any]]:
        return fetch_one(self.db, """UPDATE seller_orders SET status = %s, handled_by = %s, handled_at = %s
                                      WHERE id = %s RETURNING id, kind, customer_id""",
                         (status, who[:80], now, order_id))

    def cancel_open_leads(self, customer_id: int, who: str, now: datetime) -> List[int]:
        """This customer's leads still new, cancelled (the seller learnt they are a partner, not a buyer): their ids."""
        rows = fetch(self.db, """UPDATE seller_orders SET status = 'cancelled', handled_by = %s, handled_at = %s
                                    WHERE customer_id = %s AND kind = 'lead' AND status = 'new' RETURNING id""",
                     (who[:80], now, customer_id))
        return [int(r["id"]) for r in rows]

    def has_phone(self, customer_id: int) -> bool:
        return fetch_one(self.db, "SELECT 1 AS x FROM seller_orders WHERE customer_id = %s AND phone <> '' LIMIT 1",
                         (customer_id,)) is not None

    def recent_lead(self, customer_id: int, phone: str, since: datetime) -> Optional[int]:
        """A lead this customer already left with this phone lately (the seller saves it once)."""
        want = _digits(phone)[-9:]
        for r in fetch(self.db, """SELECT id, phone FROM seller_orders WHERE customer_id = %s AND kind = 'lead'
                                     AND created_at > %s""", (customer_id, since)):
            if _digits(r["phone"])[-9:] == want:
                return int(r["id"])
        return None

    def open_handoff(self, customer_id: int, since: datetime) -> Optional[Dict[str, Any]]:
        """This customer's latest handoff still waiting for a manager (new or in progress), made since `since`: the
        seller passes a matter once, not again with every message (seen 2026-11-06: a "salom" made a second one)."""
        return fetch_one(self.db, """SELECT id, summary, phone, created_at FROM seller_orders
                                      WHERE customer_id = %s AND kind = 'handoff' AND status IN ('new', 'in_progress')
                                        AND created_at > %s ORDER BY id DESC LIMIT 1""", (customer_id, since))

    def fill_phone(self, order_id: int, phone: str) -> None:
        """A phone the customer gave after the handoff was made, when it has none yet."""
        run(self.db, "UPDATE seller_orders SET phone = %s WHERE id = %s AND phone = ''", ((phone or "")[:40], order_id))


class SellerSearchManager(models.Manager):
    def add(self, customer_id: int, tool: str, query: str, found: Optional[int], now: datetime) -> None:
        if (query or "").strip():
            self.create(customer_id=customer_id, tool=(tool or "")[:80], query=query.strip()[:500],
                        found_count=found, created_at=now)

    def since(self, customer_id: int, since: Optional[datetime]) -> List[Dict[str, Any]]:
        args: tuple = (customer_id,) if since is None else (customer_id, since)
        return fetch(self.db, "SELECT * FROM seller_searches WHERE customer_id = %s"
                              + ("" if since is None else " AND created_at >= %s") + " ORDER BY id", args)

    def not_found(self, since: datetime, limit: int = 100) -> List[Dict[str, Any]]:
        return fetch(self.db, """SELECT lower(query) AS query, COUNT(*) AS times, COUNT(DISTINCT customer_id) AS customers,
                                        MAX(created_at) AS last_at FROM seller_searches
                                  WHERE created_at > %s AND found_count = 0
                                  GROUP BY lower(query) ORDER BY times DESC LIMIT %s""", (since, limit))


class SellerDemandManager(models.Manager):
    def add(self, customer_id: int, query: str, status: str, now: datetime, product: str = "") -> bool:
        """Noted once a day per customer and query; True when noted now."""
        key = " ".join((query or "").lower().split())[:200]
        if not key:
            return False
        return run(self.db, """INSERT INTO seller_demand (customer_id, query, status, product, created_at)
                                 SELECT %s, %s, %s, %s, %s WHERE NOT EXISTS (
                                   SELECT 1 FROM seller_demand WHERE customer_id = %s AND query = %s
                                      AND created_at > %s)""",
                   (customer_id, key, status, (product or "")[:300], now, customer_id, key,
                    now - timedelta(days=1))) == 1

    def of_customer(self, customer_id: int, limit: int = 20) -> List[Dict[str, Any]]:
        return fetch(self.db, """SELECT query, status, created_at FROM seller_demand WHERE customer_id = %s
                                   ORDER BY id DESC LIMIT %s""", (customer_id, limit))

    def since(self, customer_id: int, since: Optional[datetime]) -> List[Dict[str, Any]]:
        args: tuple = (customer_id,) if since is None else (customer_id, since)
        return fetch(self.db, "SELECT * FROM seller_demand WHERE customer_id = %s"
                              + ("" if since is None else " AND created_at >= %s") + " ORDER BY id", args)

    def asked(self, since: datetime, limit: int = 200) -> List[Dict[str, Any]]:
        return fetch(self.db, """SELECT query, status, COUNT(DISTINCT customer_id) AS customers, COUNT(*) AS times,
                                        MAX(created_at) AS last_at, MAX(product) AS product FROM seller_demand
                                  WHERE created_at > %s GROUP BY query, status
                                  ORDER BY customers DESC, last_at DESC LIMIT %s""", (since, limit))


SILENT_UNTIL_ON = ("amo", "tga")   # silent until staff switch it on (amoCRM: the owner, 2026-11-05; the Telegram
                                  # account: it is a person's own account, whose every private chat would be answered)


class SellerChannelManager(models.Manager):
    def state(self, channels: Sequence[str]) -> Dict[str, Dict[str, Any]]:
        """{"tg": {"off": bool, "by": name, "at": datetime}, …}; no row means the seller answers, except on a channel
        of SILENT_UNTIL_ON, where it waits to be switched on."""
        rows = {r["channel"]: r for r in fetch(self.db, "SELECT * FROM seller_channels")}
        return {ch: {"off": bool(rows[ch]["ai_off"]) if ch in rows else ch in SILENT_UNTIL_ON,
                     "by": rows.get(ch, {}).get("off_by"), "at": rows.get(ch, {}).get("off_at")} for ch in channels}

    def ai_off(self, channel: str) -> bool:
        row = fetch_one(self.db, "SELECT ai_off FROM seller_channels WHERE channel = %s", (channel,))
        return bool(row["ai_off"]) if row else channel in SILENT_UNTIL_ON

    def set_ai(self, channel: str, on: bool, who: str, now: datetime) -> None:
        run(self.db, """INSERT INTO seller_channels (channel, ai_off, off_by, off_at) VALUES (%s, %s, %s, %s)
                          ON CONFLICT (channel) DO UPDATE SET ai_off = EXCLUDED.ai_off, off_by = EXCLUDED.off_by,
                                                              off_at = EXCLUDED.off_at""",
            (channel, not on, None if on else who[:80], None if on else now))

    def offset(self, channel: str) -> int:
        row = fetch_one(self.db, "SELECT poll_offset FROM seller_channels WHERE channel = %s", (channel,))
        return int(row["poll_offset"] or 0) if row else 0

    def set_offset(self, channel: str, offset: int) -> None:
        run(self.db, """INSERT INTO seller_channels (channel, ai_off, poll_offset) VALUES (%s, false, %s)
                          ON CONFLICT (channel) DO UPDATE SET poll_offset = EXCLUDED.poll_offset""", (channel, offset))
        # ai_off is NOT NULL with no database default: without it the first offset was refused, so a new company's
        # bot read the same updates again and again, and after 100 of them nothing new came


class SellerDesignManager(models.Manager):
    def add(self, customer_id: int, text: str, details: str, variants: List[Dict[str, Any]], collage: str,
            now: datetime) -> int:
        obj = self.create(customer_id=customer_id, text=(text or "?")[:200], details=(details or "")[:2000],
                          variants=variants, collage=collage, created_at=now)
        return int(obj.id)

    def latest(self, customer_id: int) -> Optional[Dict[str, Any]]:
        """The customer's latest round of designs (seller_designs_customer)."""
        return fetch_one(self.db, "SELECT * FROM seller_designs WHERE customer_id = %s ORDER BY id DESC LIMIT 1",
                         (customer_id,))

    def choose(self, design_id: int, n: int, now: datetime) -> None:
        run(self.db, "UPDATE seller_designs SET chosen = %s, chosen_at = %s WHERE id = %s", (int(n), now, design_id))

    def liked(self, customer_id: int) -> Optional[Dict[str, Any]]:
        """The design the customer liked last: {"text", "n", "style", "picture"}; None when none was chosen."""
        row = fetch_one(self.db, """SELECT * FROM seller_designs WHERE customer_id = %s AND chosen IS NOT NULL
                                     ORDER BY id DESC LIMIT 1""", (customer_id,))
        if not row:
            return None
        variant = next((v for v in row["variants"] or [] if int(v.get("n") or 0) == int(row["chosen"])), {})
        return {"text": row["text"], "n": int(row["chosen"]), "style": str(variant.get("style") or ""),
                "picture": str(variant.get("picture") or "")}


class SellerSettingManager(models.Manager):
    def value(self, name: str) -> Optional[bool]:
        """The switch as staff left it on the page; None when nobody ever flipped it there (then .env decides)."""
        row = fetch_one(self.db, "SELECT active FROM seller_settings WHERE name = %s", (name,))
        return None if row is None else bool(row["active"])

    def state(self, name: str) -> Optional[Dict[str, Any]]:
        return fetch_one(self.db, "SELECT * FROM seller_settings WHERE name = %s", (name,))

    def flip(self, name: str, active: bool, who: str, now: datetime) -> None:
        run(self.db, """INSERT INTO seller_settings (name, active, changed_by, changed_at) VALUES (%s, %s, %s, %s)
                          ON CONFLICT (name) DO UPDATE SET active = EXCLUDED.active, changed_by = EXCLUDED.changed_by,
                                                           changed_at = EXCLUDED.changed_at""",
            (name, bool(active), (who or "?")[:80], now))

    def text(self, name: str) -> str:
        """A setting's value while it is on; "" when it is off or was never set."""
        row = fetch_one(self.db, "SELECT active, value FROM seller_settings WHERE name = %s", (name,))
        return str(row["value"] or "") if row and row["active"] else ""

    def put(self, name: str, value: str, who: str, now: datetime) -> None:
        """A setting's value (on), or "" (off)."""
        value = (value or "").strip()[:500]
        run(self.db, """INSERT INTO seller_settings (name, active, value, changed_by, changed_at)
                          VALUES (%s, %s, %s, %s, %s)
                          ON CONFLICT (name) DO UPDATE SET active = EXCLUDED.active, value = EXCLUDED.value,
                                                           changed_by = EXCLUDED.changed_by,
                                                           changed_at = EXCLUDED.changed_at""",
            (name, bool(value), value, (who or "?")[:80], now))


class SellerTesterManager(models.Manager):
    def listed(self) -> List[Dict[str, Any]]:
        """Every tester added on the page, by scope (telegram, instagram), oldest first."""
        return fetch(self.db, "SELECT * FROM seller_testers ORDER BY scope, added_at, id")

    def add(self, scope: str, who: str, by: str, now: datetime) -> Optional[int]:
        """The new tester's id; None when they are there already."""
        row = fetch_one(self.db, """INSERT INTO seller_testers (scope, who, added_by, added_at) VALUES (%s, %s, %s, %s)
                                      ON CONFLICT (scope, who) DO NOTHING RETURNING id""",
                        (scope, who[:80], (by or "?")[:80], now))
        return int(row["id"]) if row else None

    def remove(self, tester_id: int) -> Optional[Dict[str, Any]]:
        return fetch_one(self.db, "DELETE FROM seller_testers WHERE id = %s RETURNING id, scope", (int(tester_id),))


class SellerSeenManager(models.Manager):
    def first_time(self, key: str, now: datetime) -> bool:
        return run(self.db, "INSERT INTO seller_seen (key, created_at) VALUES (%s, %s) ON CONFLICT (key) DO NOTHING",
                   (key[:200], now)) == 1

    def has(self, key: str) -> bool:
        return fetch_one(self.db, "SELECT 1 AS x FROM seller_seen WHERE key = %s", (key[:200],)) is not None

    def drop_before(self, when: datetime) -> int:
        return run(self.db, "DELETE FROM seller_seen WHERE created_at < %s", (when,))
