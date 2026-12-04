"""olx.uz: people who posted «ish qidiryapman / ищу работу» ads in «Rabota» — public search pages, no login.

What was checked (04.12.2026, docs/hr-rezerv.md):
- olx.uz has no resume section (/rabota/rezyume/ is 404) and no resume API (the partner API is for one's own ads);
  a job seeker either keeps a private «candidate profile» (shown to an employer only with their consent: never read
  here) or posts an ordinary ad in «Rabota» — that ad is what this adapter finds;
- robots.txt: the first page of a search, /rabota/q-<words>/ and /rabota/<city>/q-<words>/, is allowed; the next
  pages (?page=), ?search[…] filters, /i2/ and the contact pages are disallowed — never asked for;
- the site's rules (2.3) forbid "any aggregation … of the data available on the site for passing it to third
  parties": the adapter is built at the owner's word (04.12) and is OFF until he switches it on (registry.py).

So: one request a query (the first page only), a random pause of 5–15 s, at most `per_day` requests a company day,
only in the working hours; the ad's phone is never opened (its contact page is disallowed) — a phone written openly in
the ad's own text is kept. The listing's JSON (window.__PRERENDERED_STATE__) is read, not the markup.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional

from .base import Adapter, Query, Resume, Stop, day_of, months_of, open_phone, squash

# olx's own path names of the cities a company here asks for most (others: the whole country, then the city filter
# of the score)
CITIES = {"toshkent": "tashkent", "tashkent": "tashkent", "ташкент": "tashkent", "samarqand": "samarkand",
          "самарканд": "samarkand", "buxoro": "buhara", "бухара": "buhara", "andijon": "andizhan", "андижан": "andizhan",
          "namangan": "namangan", "наманган": "namangan", "fargʻona": "fergana", "fargona": "fergana",
          "фергана": "fergana", "nukus": "nukus", "нукус": "nukus", "qarshi": "karshi", "карши": "karshi",
          "termiz": "termez", "термез": "termez", "navoiy": "navoi", "навои": "navoi", "jizzax": "dzhizak",
          "джизак": "dzhizak", "guliston": "gulistan", "гулистан": "gulistan", "urganch": "urgench",
          "ургенч": "urgench", "qoʻqon": "kokand", "qoqon": "kokand", "коканд": "kokand"}

STATE = re.compile(r"window\.__PRERENDERED_STATE__\s*=\s*(\"(?:[^\"\\]|\\.)*\")\s*;")
TAGS = re.compile(r"<[^>]+>")


def slug(text: str) -> str:
    words = re.findall(r"[0-9a-zа-яёʻʼ'ўқғҳ]+", str(text or "").lower())
    return "-".join(w.replace("ʻ", "").replace("ʼ", "").replace("'", "") for w in words)[:60].strip("-")


def search_url(q: Query) -> str:
    city = CITIES.get(re.sub(r"[ʻʼ']", "ʻ", str(q.city or "").strip().lower())) or CITIES.get(str(q.city or "").strip().lower())
    words = slug(q.text)
    return f"/rabota/{city}/q-{words}/" if city else f"/rabota/q-{words}/"


def ads_of(html: str) -> List[Dict[str, Any]]:
    m = STATE.search(html or "")
    if not m:
        return []
    try:
        state = json.loads(json.loads(m.group(1)))
    except (TypeError, ValueError):
        return []
    return list(((state.get("listing") or {}).get("listing") or {}).get("ads") or [])


def from_ad(ad: Dict[str, Any]) -> Optional[Resume]:
    """One ad → a Resume, only when it is a person looking for work (not a company, not a vacancy)."""
    from ..matn import seeker
    if not isinstance(ad, dict) or ad.get("isBusiness") or not ad.get("isJob", True):
        return None
    title = squash(ad.get("title"), 200)
    text = squash(TAGS.sub(" ", str(ad.get("description") or "")), 1500)
    if not seeker(f"{title}\n{text}"):
        return None
    url = str(ad.get("url") or "")
    if not url.startswith("https://www.olx.uz/"):
        return None
    loc = ad.get("location") or {}
    pay = ad.get("salary") or {}
    user = ad.get("user") or {}
    role = re.sub(r"(?i)\b(ищу работу|ish qidiryapman|ish izlayapman|ishga kiraman|резюме|rezyume)\b[:\s,.-]*", "",
                  title).strip(" ,.-:") or title
    return Resume(site="olx", ref=str(ad.get("id") or ""), url=url, title=role[:200],
                  name=squash(user.get("name"), 80), city=squash(loc.get("cityName"), 80),
                  district=squash(loc.get("districtName"), 80), experience_months=months_of(text),
                  positions=[role[:120]] if role else [],
                  salary_from=int(pay["from"]) if isinstance(pay.get("from"), (int, float)) else None,
                  salary_to=int(pay["to"]) if isinstance(pay.get("to"), (int, float)) else None,
                  resume_date=day_of(str(ad.get("lastRefreshTime") or ad.get("createdTime") or "")[:10]),
                  phone=open_phone(text), summary=text[:600],
                  language="ru" if re.search(r"[а-яё]", f"{title} {text}", re.I) else "uz")


class OlxAdapter(Adapter):
    key = "olx"
    title = "olx.uz"
    home = "https://www.olx.uz"
    how = "pages"
    per_day = 100                              # the owner: about 100 pages a day
    hard_cap = 200
    pause = (5.0, 15.0)
    pages_per_query = 1                        # robots.txt disallows ?page= on a search
    hours = (9, 19)

    def fetch(self, queries: List[Query], get: Any) -> Iterable[Resume]:
        if not queries:
            raise Stop("no vacancy to look for")
        seen = set()
        for q in queries:
            if not slug(q.text):
                continue
            for ad in ads_of(get.get(search_url(q))):
                r = from_ad(ad)
                if r is not None and r.ref and r.ref not in seen:
                    seen.add(r.ref)
                    yield r
