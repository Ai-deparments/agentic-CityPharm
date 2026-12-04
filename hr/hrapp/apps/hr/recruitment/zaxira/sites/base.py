"""What every resume source shares: the resume as the reserve keeps it, the adapter's shape and the polite reader of
public pages (docs/hr-rezerv.md).

`Resume` holds only what matching needs (the owner's rule, 04.12): the name the site shows openly, the city, the work
wanted, the experience, the last positions, the skills, the pay asked, the link and the date; a phone or a Telegram only
when the site shows it to anybody without a login. Never a photo, a passport, an age, a birth date or a family line.

`Polite` is the only way an adapter reads a site's public pages: no login, no cookies kept, robots.txt read first and
obeyed (a disallowed address is never asked), a pause between two requests, a cap a company day (counted in
ReserveSite.requests before the request is made, so a crash never makes it more), a timeout, and it stops at the first
sign of a guard (a captcha, 403/429): never around it.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable, Dict, Iterable, List, Optional
from urllib.parse import urljoin, urlsplit

USER_AGENT = "Mozilla/5.0 (compatible; hrapp-reserve/1.0; public resumes, slow)"


@dataclass
class Resume:
    site: str
    ref: str                                    # the site's own id of the resume
    url: str
    title: str = ""                             # the work wanted
    name: str = ""                              # as the site shows it openly ("" = not shown)
    city: str = ""
    district: str = ""
    experience_months: Optional[int] = None
    positions: List[str] = field(default_factory=list)
    skills: List[str] = field(default_factory=list)
    salary_from: Optional[int] = None           # so'm a month
    salary_to: Optional[int] = None
    resume_date: Optional[date] = None
    phone: str = ""                             # only when shown openly
    telegram: str = ""                          # only when shown openly
    summary: str = ""
    language: str = "uz"


@dataclass
class Query:
    """What to look for: a «Zaxira uchun» vacancy's or an open vacancy's role and city."""
    text: str
    city: str = ""


class Stop(Exception):
    """The source stops for this run: its day's cap, a guard (captcha, 403/429) or the site away. `why` says which."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


class Adapter:
    """One resume source. `how`: api (an official API) | pages (public pages, robots.txt and the terms allow it)."""
    key = ""
    title = ""
    home = ""
    how = "pages"
    per_day = 60                               # requests a company day by default (HR may set less or more …)
    hard_cap = 300                             # … but never above this
    pause: tuple = (5.0, 15.0)                 # seconds between two requests: a random wait in this range
    pages_per_query = 2
    hours: Optional[tuple] = (9, 19)           # read only in the company's working hours (None = any time: an API)

    def fetch(self, queries: List[Query], get: "Polite") -> Iterable[Resume]:     # pragma: no cover — each adapter's
        raise NotImplementedError


# ------------------------------------------------------------------ reading public pages, politely

class Polite:
    """A reader of one site's public pages. `take()` is asked before each request (the day's cap, counted first);
    `http` is the transport (httpx in the runtime, a fixture in tests)."""

    def __init__(self, adapter: Adapter, take: Callable[[], bool], http: Optional[Callable[[str], "Page"]] = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.adapter = adapter
        self.take = take
        self.http = http or _httpx_get(proxy())
        self.sleep = sleep
        self.robots: Optional[Robots] = None
        self.last = 0.0
        self.asked = 0

    def _wait(self) -> None:
        import random
        low, high = self.adapter.pause if isinstance(self.adapter.pause, tuple) else (self.adapter.pause,) * 2
        gap = random.SystemRandom().uniform(low, high) - (time.monotonic() - self.last)
        if self.last and gap > 0:
            self.sleep(gap)
        self.last = time.monotonic()

    def _robots(self) -> "Robots":
        if self.robots is None:
            parts = urlsplit(self.adapter.home)
            url = f"{parts.scheme}://{parts.netloc}/robots.txt"
            if not self.take():
                raise Stop("day limit")
            self._wait()
            self.asked += 1
            page = self.http(url)
            if page.status >= 500 or page.status in (401, 403, 429):
                raise Stop(f"robots.txt {page.status}")          # unknown rules: nothing is read
            self.robots = Robots(page.text if page.status == 200 else "")
        return self.robots

    def allowed(self, url: str) -> bool:
        return self._robots().allows(url)

    def get(self, url: str) -> str:
        url = urljoin(self.adapter.home, url)
        if urlsplit(url).netloc != urlsplit(self.adapter.home).netloc:
            raise Stop("another site")
        if not self.allowed(url):
            raise Stop("robots.txt disallows it")
        if not self.take():
            raise Stop("day limit")
        self._wait()
        self.asked += 1
        page = self.http(url)
        if page.status in (403, 429) or guarded(page.text):
            raise Stop(f"guard {page.status}")                   # a captcha or a refusal: never around it
        if page.status >= 400:
            raise Stop(f"http {page.status}")
        return page.text


class Robots:
    """robots.txt as search engines read it (RFC 9309): the group for our agent, else `*`; `*` and `$` in a rule; the
    longest matching rule wins, Allow over Disallow when they are as long. (urllib's robotparser reads `*` in a path
    literally: «Disallow: /*?*search[» would never match.)"""

    AGENT = "hrapp-reserve"

    def __init__(self, text: str) -> None:
        groups: List[tuple] = []                # ([agents], [(allow, pattern)])
        agents: List[str] = []
        rules: List[tuple] = []
        last_was_agent = False
        for raw in str(text or "").splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            name, value = (x.strip() for x in line.split(":", 1))
            name = name.lower()
            if name == "user-agent":
                if not last_was_agent and (agents or rules):
                    groups.append((agents, rules))
                    agents, rules = [], []
                agents.append(value.lower())
                last_was_agent = True
            elif name in ("allow", "disallow"):
                last_was_agent = False
                if value or name == "allow":
                    rules.append((name == "allow", value))
            else:
                last_was_agent = False if name not in ("crawl-delay",) else last_was_agent
        if agents or rules:
            groups.append((agents, rules))
        mine = [r for a, r in groups if any(x != "*" and x in self.AGENT for x in a)]
        anyone = [r for a, r in groups if "*" in a]
        self.rules: List[tuple] = [x for r in (mine or anyone) for x in r]

    @staticmethod
    def _regex(pattern: str) -> "re.Pattern[str]":
        end = pattern.endswith("$")
        body = re.escape(pattern[:-1] if end else pattern).replace(r"\*", ".*")
        return re.compile("^" + body + ("$" if end else ""))

    def allows(self, url: str) -> bool:
        parts = urlsplit(url)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        best: Optional[tuple] = None
        for allow, pattern in self.rules:
            if not pattern:
                continue
            if self._regex(pattern).match(path):
                key = (len(pattern), allow)
                if best is None or key > best:
                    best = key
        return True if best is None else best[1]


@dataclass
class Page:
    status: int
    text: str


PROXY_ENV = "HR_RESERVE_PROXY_URL"


def proxy(env: Optional[Dict[str, str]] = None) -> str:
    """The company's OWN proxy for reading public pages (the owner, 04.12): one fixed address in the company's env file
    (HR_RESERVE_PROXY_URL=http://… or socks5://…, e.g. `ssh -D` or tinyproxy on our server). Never a public free
    proxy, never a rotation of addresses: "" = straight from this server."""
    import os
    raw = str((env if env is not None else os.environ).get(PROXY_ENV, "") or "").strip()
    return raw if re.match(r"^(https?|socks5h?)://[^\s/@]+(@[^\s/]+)?(:\d+)?/?$", raw) else ""


def _httpx_get(proxy_url: str = "") -> Callable[[str], Page]:
    def get(url: str) -> Page:
        import httpx
        kw: Dict[str, Any] = {"proxy": proxy_url} if proxy_url else {}
        try:
            client = httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": USER_AGENT,
                                                                             "Accept-Language": "uz,ru;q=0.8"}, **kw)
        except ImportError:
            raise Stop("proxy: socks5 needs httpx[socks]") from None
        with client:
            try:
                r = client.get(url)
            except httpx.HTTPError as exc:
                raise Stop(f"away {type(exc).__name__}") from None
            return Page(r.status_code, decoded(r.content, r.headers.get("content-type", "")))
    return get


CHARSET = re.compile(rb"""(?i)<meta[^>]+charset=["']?([a-z0-9_-]+)""")


def decoded(body: bytes, content_type: str = "") -> str:
    """The page's text by its header's charset, else its own <meta charset> (uzjobs.uz is windows-1251), else UTF-8."""
    m = re.search(r"(?i)charset=([a-z0-9_-]+)", content_type or "")
    name = m.group(1) if m else ""
    if not name:
        found = CHARSET.search(body[:4096] or b"")
        name = found.group(1).decode("ascii", "ignore") if found else "utf-8"
    try:
        return body.decode(name, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


GUARD = re.compile(r"(?i)(g-recaptcha|hcaptcha|cf-challenge|challenge-platform|captcha-delivery|"
                   r"<title>\s*(just a moment|attention required|доступ ограничен))")


def guarded(text: str) -> bool:
    return bool(GUARD.search(text[:20000] if text else ""))


# ------------------------------------------------------------------ small readers shared by the adapters

def squash(text: Any, limit: int = 300) -> str:
    import html
    plain = html.unescape(re.sub(r"<[^>]+>", " ", str(text or "")))
    return " ".join(plain.split())[:limit]


MLN = re.compile(r"(?i)(\d+(?:[.,]\d+)?)\s*(mln|млн|million)")
NUM = re.compile(r"\d[\d\s  .,]*\d|\d")
USD = re.compile(r"(?i)(\$|usd|у\.е\.|долл)")
USD_RATE = 12_800                               # so'm for one dollar: only to compare a pay asked in dollars, roughly


def money(text: Any) -> Optional[int]:
    """«5 000 000 so'm», «5 mln», «от 4.5 млн сум», «500 $» → so'm a month (None when it names no sum)."""
    raw = str(text or "")
    m = MLN.search(raw)
    if m:
        value = float(m.group(1).replace(",", ".")) * 1_000_000
    else:
        n = NUM.search(raw)
        if not n:
            return None
        digits = re.sub(r"[^\d]", "", n.group(0))
        if not digits:
            return None
        value = float(digits)
    if USD.search(raw):
        value *= USD_RATE
    return int(value) if 100_000 <= value <= 1_000_000_000 else None


YEARS = re.compile(r"(?i)(\d+(?:[.,]\d)?)\s*(yil|год|лет|year)")
MONTHS = re.compile(r"(?i)(\d+)\s*(oy|мес|month)")


def months_of(text: Any) -> Optional[int]:
    """«3 yil 2 oy», «2 года», «5 лет», «6 месяцев», «1-3 года» (the lower end) → months; «tajribasiz» / «без опыта» → 0."""
    raw = str(text or "")
    if re.search(r"(?i)(tajribasiz|без опыта|no experience|tajriba yo)", raw):
        return 0
    total = 0
    found = False
    y = YEARS.search(raw)
    if y:
        total += int(float(y.group(1).replace(",", ".")) * 12)
        found = True
    else:
        r = re.search(r"(?i)(\d+)\s*[-–]\s*\d+\s*(yil|год|лет)", raw)
        if r:
            total += int(r.group(1)) * 12
            found = True
    mo = MONTHS.search(raw)
    if mo:
        total += int(mo.group(1))
        found = True
    return total if found else None


def day_of(text: Any, today: Optional[date] = None) -> Optional[date]:
    """An ISO date or datetime, «04.12.2026», «bugun» / «сегодня», «kecha» / «вчера» → a date."""
    raw = str(text or "").strip()
    if not raw:
        return None
    from datetime import timedelta
    base = today or date.today()
    low = raw.lower()
    if low.startswith(("bugun", "сегодня", "today")):
        return base
    if low.startswith(("kecha", "вчера", "yesterday")):
        return base - timedelta(days=1)
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", raw)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        return None


PHONE = re.compile(r"(?:\+?998[\s\-()]*)?\d{2}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}")


def open_phone(text: Any) -> str:
    """A phone written openly in a public resume's text (+998 90 123 45 67), else ""."""
    m = PHONE.search(str(text or ""))
    return " ".join(m.group(0).split()) if m else ""


def ints(values: Iterable[Any]) -> List[int]:
    out = []
    for v in values:
        try:
            out.append(int(v))
        except (TypeError, ValueError):
            continue
    return out


def as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}
