"""Leads from Meta's instant forms (lead ads) on the seller desk's Leads (docs/seller-desk.md → Lead forms).

The runtime's marketing thread (agentco/apps/marketing/sync.py) calls `form_tick` every beat; every EVERY it asks the
company's `ads` connector (meta-ads `form_leads`, reading only) for each brand with an ad account what its page's forms
received since the last read (the first time: FIRST_DAYS back, so years of old entries do not arrive as new). Each
entry is kept once (Meta's id is the customer's ref, channel "form"), under the brand whose ad account its ad is in;
an entry without one, on a page several brands share, under no brand (`home_of`; the owner, 2026-11-24, after RB
Academy's five brands on one page had each entry five times): a customer with the name and where it came from
(the form, the campaign or "organic", the ad) and a lead with the phone and the other answers and the ad's link, new
for staff, as the AI seller's leads are. Never from a demo connector; nothing is written to Meta; a brand that fails is
named in the state and asked again at the next beat, the others are kept. A brand read before the ads' links were kept
(2026-11-15) is read once BACK_DAYS back to give its kept leads their link, never to add old entries as new. The
leads of people who opened a chat from an ad (source "ad:<id>", seller/managers.py LEAD_FOR_AD) get their ad's link,
name and campaign too, through `ad_links`, a brand's at most CHAT_LINKS a beat, BACK_DAYS back (2026-11-16: «raqamlarni
ustini bossam ham shunday bo'lsin», «kampaniya yo'q nega»); a lead form's source carries its ad's id as «#<id>», and a
brand read before that is read once BACK_DAYS back to give its kept leads theirs (`mark_id`).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional, Tuple

SOURCE = "lead_forms"               # its row in marketing_sync: when it read, each brand's last entry ("since")
EVERY = timedelta(minutes=5)
FIRST_DAYS = 3
BACK_DAYS = 30                      # once a brand: how far back its kept leads get their ad's link
CHAT_LINKS = 100                    # a beat, a brand: at most this many chats' ads looked up


def _when(text: Any) -> Optional[datetime]:
    """Meta's time ("2026-11-09T18:06:55+0000") as an aware datetime."""
    raw = str(text or "").strip()
    if len(raw) >= 5 and raw[-5] in "+-" and raw[-3] != ":":
        raw = raw[:-2] + ":" + raw[-2:]
    try:
        out = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return out if out.tzinfo else out.replace(tzinfo=timezone.utc)


def source_of(lead: Mapping[str, Any]) -> str:
    """Where the person came from, as the desk shows it: form:<form> · <campaign or organic> · <ad> · #<ad's id> (the
    owner, 2026-11-16: the ad by its id, as a chat's from an ad is, not by a name like «1»)."""
    ad_id = str(lead.get("ad_id") or "").strip()
    parts = [str(lead.get("form") or "").strip(), str(lead.get("campaign") or "").strip()
             or ("organic" if lead.get("organic") else ""), str(lead.get("ad") or "").strip(),
             f"#{ad_id}" if re.fullmatch(r"\d{1,30}", ad_id) else ""]
    return ("form:" + " · ".join(p for p in parts if p))[:300]


def phone_of(raw: Any) -> str:
    """A phone as it can be called: a local Uzbek number (9 digits) or 998… with its +; anything else as written."""
    text = str(raw or "").strip()
    digits = re.sub(r"\D", "", text)
    if len(digits) == 9:
        return "+998" + digits
    if len(digits) == 12 and digits.startswith("998"):
        return "+" + digits
    return text[:40]


def summary_of(lead: Mapping[str, Any], lang: str = "uz") -> str:
    """The form's other answers, a line each ("Question: answer", the question as it was asked, its first letter
    big), then a second name or phone the form also took, and an e-mail."""
    from agentco.setup_text import MESSAGES
    say = lambda key: MESSAGES[key].get(lang) or MESSAGES[key]["en"]                    # noqa: E731
    lines = []
    for a in lead.get("answers") or []:
        if isinstance(a, dict) and str(a.get("answer") or "").strip():
            q = str(a.get("question") or "").strip()
            lines.append(f"{q[:1].upper()}{q[1:]}: {str(a['answer']).strip()}")
    phone = phone_of(lead.get("phone"))
    others = [p for p in (phone_of(x) for x in lead.get("other_phones") or []) if p and p != phone]
    if lead.get("other_names"):
        lines.append(f"{say('form_other_name')}: {', '.join(str(n) for n in lead['other_names'])}")
    if others:
        lines.append(f"{say('form_other_phone')}: {', '.join(others)}")
    if lead.get("email"):
        lines.append(f"E-mail: {lead['email']}")
    return "\n".join(lines)[:2000]


def keep(store: Any, brand: str, lead: Mapping[str, Any], now: datetime, lang: str = "uz") -> bool:
    """One entry kept once: its customer (made only now) and its lead. False when it was already kept."""
    from .models import FORM, SellerCustomer, SellerOrder
    ref = str(lead.get("id") or "").strip()[:40]
    if not ref:
        return False
    with store.using():
        row = store.manager(SellerCustomer).touch(FORM, ref, now, brand=(brand or "")[:60], name=str(lead.get("name") or ""))
        if not row.get("added"):
            return False
        source = source_of(lead)
        store.manager(SellerCustomer).set_source_once(row["id"], source)
        store.manager(SellerOrder).add(row["id"], "lead", summary_of(lead, lang), _when(lead.get("created_time")) or now,
                                       name=str(lead.get("name") or ""), phone=phone_of(lead.get("phone")),
                                       source=source, link=str(lead.get("ad_link") or ""))
    return True


def link(store: Any, brand: str, lead: Mapping[str, Any]) -> bool:
    """A kept lead without its ad's link gets it (never another one over it, never a customer made). False when there
    was nothing to give it."""
    from .models import FORM
    from agentco.apps.core.db import run
    url, ref = str(lead.get("ad_link") or "")[:500], str(lead.get("id") or "").strip()[:40]
    if not url.startswith("https://") or not ref:
        return False
    with store.using():
        return bool(run(store.alias, """UPDATE seller_orders o SET link = %s FROM seller_customers c
                                         WHERE c.id = o.customer_id AND c.channel = %s AND c.brand = %s AND c.ref = %s
                                           AND o.kind = 'lead' AND o.link = ''""",
                        (url, FORM, (brand or "")[:60], ref)))


def link_chats(store: Any, tool: Any, brand: str, now: datetime) -> int:
    """This brand's leads from a chat opened from an ad (source "ad:<id>[ · …]") still without their ad's link or its
    campaign, of the last BACK_DAYS, given them from `ad_links`: the link (never over another), and the source made
    "ad:<id> · <ad's name> · <campaign>" (never a demo's). How many leads got something."""
    from agentco.apps.core.db import fetch, run
    from .managers import BRAND
    with store.using():
        rows = fetch(store.alias, f"""
            SELECT o.id, o.source FROM seller_orders o JOIN seller_customers c ON c.id = o.customer_id
             WHERE o.kind = 'lead' AND starts_with(o.source, 'ad:') AND {BRAND} = %s AND o.created_at >= %s
               AND (o.link = '' OR array_length(string_to_array(o.source, ' · '), 1) < 3)
             ORDER BY o.id DESC LIMIT %s""",
                     ((brand or "")[:60], now - timedelta(days=BACK_DAYS), CHAT_LINKS))
    ads: Dict[str, List[int]] = {}
    for r in rows:
        ad = str(r["source"])[3:].split(" · ")[0].strip()
        if re.fullmatch(r"\d{1,30}", ad):
            ads.setdefault(ad, []).append(int(r["id"]))
    if not ads:
        return 0
    got = _call(tool, ad_ids=list(ads), **({"brand": brand} if brand else {}))
    if got.get("demo") or got.get("error"):
        return 0
    done = 0
    with store.using():
        for ad, info in (got.get("ads") or {}).items():
            if str(ad) not in ads or not isinstance(info, dict):
                continue
            url = str(info.get("link") or "")[:500]
            url = url if url.startswith("https://") else ""
            name = " ".join(str(info.get("name") or "").replace(" · ", " ").split())[:120]
            campaign = " ".join(str(info.get("campaign") or "").replace(" · ", " ").split())[:120]
            source = f"ad:{ad} · {name or '-'} · {campaign}"[:300] if campaign else ""
            done += run(store.alias, """
                UPDATE seller_orders SET link = CASE WHEN link = '' THEN %s ELSE link END,
                                         source = CASE WHEN %s <> '' THEN %s ELSE source END
                 WHERE id = ANY(%s) AND ((link = '' AND %s <> '') OR (%s <> '' AND source <> %s))""",
                        (url, source, source, ads[str(ad)], url, source, source))
    return done


def mark_id(store: Any, brand: str, lead: Mapping[str, Any]) -> bool:
    """A lead form's entry kept before its source carried its ad's id, given it (source_of, on the customer and its
    lead; the lead's only while it still reads as it was kept). False when there was nothing to give."""
    from .models import FORM
    from agentco.apps.core.db import fetch_one, run
    ad, ref = str(lead.get("ad_id") or "").strip(), str(lead.get("id") or "").strip()[:40]
    if not re.fullmatch(r"\d{1,30}", ad) or not ref:
        return False
    source = source_of(lead)
    with store.using():
        found = fetch_one(store.alias, "SELECT id, source FROM seller_customers WHERE channel = %s AND brand = %s "
                                       "AND ref = %s", (FORM, (brand or "")[:60], ref))
        if not found or f"#{ad}" in str(found["source"]):
            return False
        run(store.alias, "UPDATE seller_customers SET source = %s WHERE id = %s", (source, found["id"]))
        run(store.alias, "UPDATE seller_orders SET source = %s WHERE customer_id = %s AND kind = 'lead' AND source = %s",
            (source, found["id"], found["source"]))
    return True


def rewrite(store: Any, brand: str, lead: Mapping[str, Any], lang: str = "uz") -> bool:
    """An entry already kept, written again as `keep` writes it now (its text, name, phone and source; never its
    status or who handled it): for entries kept before a change of how they are written. False when it is not here."""
    from .models import FORM
    from agentco.apps.core.db import fetch_one, run
    ref = str(lead.get("id") or "").strip()[:40]
    with store.using():
        found = fetch_one(store.alias, "SELECT id FROM seller_customers WHERE channel = %s AND brand = %s AND ref = %s",
                          (FORM, (brand or "")[:60], ref))
        if not found:
            return False
        source = source_of(lead)
        run(store.alias, "UPDATE seller_customers SET name = %s, source = %s WHERE id = %s",
            (str(lead.get("name") or "")[:200], source, found["id"]))
        run(store.alias, """UPDATE seller_orders SET summary = %s, name = %s, phone = %s, source = %s
                             WHERE customer_id = %s AND kind = 'lead'""",
            (summary_of(lead, lang), str(lead.get("name") or "")[:200], phone_of(lead.get("phone")), source, found["id"]))
    return True


def brand_map(env: Mapping[str, str]) -> Tuple[Dict[str, str], Dict[str, str]]:
    """META_BRANDS: each ad account's brand (its id without act_ → the brand's name as the desk keeps it) and each
    brand's page (name → page id)."""
    raw = str(env.get("META_BRANDS") or "").strip()
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return {}, {}
    accounts: Dict[str, str] = {}
    pages: Dict[str, str] = {}
    for key, b in (data.items() if isinstance(data, dict) else []):
        if not isinstance(b, dict):
            continue
        name = str(b.get("name") or key)[:60]
        act = str(b.get("ad_account_id") or "").replace("act_", "").strip()
        if act:
            accounts.setdefault(act, name)
        if str(b.get("page_id") or "").strip():
            pages[name] = str(b["page_id"]).strip()
    return accounts, pages


def home_of(lead: Mapping[str, Any], brand: str, accounts: Mapping[str, str], pages: Mapping[str, str]) -> str:
    """The brand an entry read through `brand`'s page is kept under: the brand whose ad account its ad is in; without
    one (no ad, or an ad in no brand's account, or not known) the page's own brand, or no brand ("") when several
    brands share that page — never one copy under each of them (the owner, 2026-11-24: a client's five brands on one
    page had every entry five times; «brandsiz qolaversin»)."""
    act = str(lead.get("ad_account") or "").replace("act_", "").strip()
    if act and act in accounts:
        return accounts[act]
    page = pages.get(brand, "")
    shared = bool(page) and sum(1 for p in pages.values() if p == page) > 1
    return "" if shared else brand


def _call(fn: Any, **kwargs: Any) -> Dict[str, Any]:
    try:
        out = fn(**kwargs)
    except Exception as exc:  # noqa: BLE001 — one brand's failure is named, the others are kept
        return {"error": f"{type(exc).__name__}: {str(exc)[:120]}"}
    return out if isinstance(out, dict) else {"error": "no answer"}


def form_tick(engine: Any, now: datetime, env: Mapping[str, str]) -> Optional[str]:
    """One beat: when due, each brand's new form entries kept as leads; a line for the log, or None."""
    tool = engine._impl("ads").get("form_leads")
    if tool is None:
        return None
    from agentco.apps.marketing.models import MarketingSync
    from agentco.apps.marketing.sync import ad_brands
    names = ad_brands(env) or ([""] if env.get("META_PAGE_ID") and env.get("META_AD_ACCOUNT_ID") else [])
    if not names:                                       # a company with one account reads it as brand ""
        return None
    store = engine.store
    lang = engine.reader_lang() if hasattr(engine, "reader_lang") else "uz"
    with store.using():
        syncs = store.manager(MarketingSync)
        state = syncs.state(SOURCE) or {}
        last = state.get("last_run_at")
        if last is not None and now - last < EVERY:
            return None
        syncs.started(SOURCE, now)
    since: Dict[str, str] = dict((state.get("counts") or {}).get("since") or {})
    linked = set((state.get("counts") or {}).get("linked") or [])
    ided = set((state.get("counts") or {}).get("ided") or [])
    first = (now - timedelta(days=FIRST_DAYS)).astimezone(timezone.utc).isoformat()
    back_to = (now - timedelta(days=BACK_DAYS)).astimezone(timezone.utc).isoformat()
    added, read, failed = 0, 0, []
    accounts, pages = brand_map(env)
    for name in names:
        key = name or "-"
        start = since.get(key) or first
        back = key in since and not (key in linked and key in ided)     # kept before their ad's link or id: once
        got = _call(tool, since=back_to if back else start, **({"brand": name} if name else {}))
        if got.get("demo"):                             # a demo connector: nothing kept
            with store.using():
                store.manager(MarketingSync).failed(SOURCE, "demo", {"since": since})
            return None
        if got.get("error"):
            failed.append({"brand": key, "error": str(got["error"])[:120]})
            continue
        read += 1
        newest = fresh = _when(start)
        for lead in got.get("leads") or []:
            when = _when(lead.get("created_time"))
            old = back and when is not None and fresh is not None and when <= fresh     # read before: only its link
            home = home_of(lead, name, accounts, pages)
            if not old and keep(store, home, lead, now, lang):
                added += 1
            else:
                if lead.get("ad_link"):
                    link(store, home, lead)
                if back:
                    mark_id(store, home, lead)
            if when and (newest is None or when > newest):
                newest = when
        if newest is not None:
            since[key] = (newest - timedelta(minutes=1)).astimezone(timezone.utc).isoformat()   # the same second again: kept once
        linked.add(key)
        ided.add(key)
    chats = 0
    links = engine._impl("ads").get("ad_links")
    for name in names if links is not None else []:
        chats += link_chats(store, links, name, now)
    counts = {"brands": len(names), "read": read, "added": added, "failed": [f["brand"] for f in failed], "since": since,
              "linked": sorted(linked), "ided": sorted(ided)}
    with store.using():
        syncs = store.manager(MarketingSync)
        if read:
            syncs.succeeded(SOURCE, now, counts)
        else:
            syncs.failed(SOURCE, "; ".join(f"{f['brand']}: {f['error']}" for f in failed) or "nothing read", counts)
    if not added and not failed and not chats:
        return None
    line = f"lead forms: {added} new lead(s)" + (f"; {chats} chat lead(s) got their ad's link" if chats else "")
    return line + (f"; not read: {', '.join(counts['failed'])}" if failed else "")
