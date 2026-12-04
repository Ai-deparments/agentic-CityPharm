"""uzjobs.uz: the open resume list and each resume's own page — public pages, no login (checked 04.12.2026).

- no API; robots.txt disallows only /print-*; the site's terms say nothing of reading pages by a program (they forbid
  requests meant to bring the server down — so: slowly);
- the open list /r/resume-1-<page>.html (resumes the seeker paid to show openly: name and link) is read page by page;
  a row whose positions fit no query is skipped without opening it; a fitting one is opened (/r/resume_view-<id>…);
- the closed list (/r/resume-2-…: an id, a position, a region; no name, no link) is not read: nothing to reach;
- kept: the name, region, positions, the experience (the work table's years), the skills, the wished pay, the update
  day, and the phone only as the resume shows it openly. Never the birth date, sex, family, address, photo or e-mail.

Pages are windows-1251: base._httpx_get decodes by the page's own <meta charset>.
"""

from __future__ import annotations

import html as H
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .base import Adapter, Query, Resume, Stop, day_of, money, months_of, open_phone, squash

ROW = re.compile(r'<td class="td_sfera"><a href="(?P<href>/r/resume_view-(?P<id>\d+)[^"]*)" class="link_blue_smena">'
                 r'(?P<name>[^<]{2,120})</a></td>\s*<td>(?P<work>.*?)</td>\s*<td class="td_region"[^>]*>(?P<region>[^<]*)'
                 r'</td>\s*<td class="td_kol_vak">(?P<seen>[^<]*)</td>', re.S)
FIELD = re.compile(r'<td class="td_grey_10[^"]*"[^>]*>(?P<label>.*?)</td>\s*<td[^>]*class="td_sfera"[^>]*>(?P<value>.*?)</td>',
                   re.S)
WORK_BLOCK = re.compile(r'Опыт работы:</td>\s*<td colspan="2">(?P<table>.*?)</table>', re.S)
JOB_ROW = re.compile(r'<tr>\s*<td class="td_sfera">(?P<start>[^<]*)</td>\s*<td class="td_sfera">(?P<end>[^<]*)</td>\s*'
                     r'<td class="td_sfera">[^<]*</td>\s*<td class="td_sfera">(?P<role>[^<]*)</td>', re.S)
MONTHS = {"январ": 1, "феврал": 2, "март": 3, "апрел": 4, "ма": 5, "июн": 6, "июл": 7, "август": 8, "сентябр": 9,
          "октябр": 10, "ноябр": 11, "декабр": 12}
TAG = re.compile(r"<[^>]+>")


def text_of(fragment: str) -> str:
    return squash(TAG.sub(" ", re.sub(r"(?i)<br\s*/?>", "\n", fragment or "")), 3000)


def lines_of(fragment: str) -> List[str]:
    return [squash(TAG.sub(" ", x), 160) for x in re.split(r"(?i)<br\s*/?>", fragment or "") if TAG.sub("", x).strip()]


def roles_of(work: str) -> List[str]:
    """«Финансы, учет / Бухгалтер<br>…» → ["Бухгалтер", …] (the position after the sphere); «Другое» is dropped."""
    out = []
    for line in lines_of(work):
        role = line.split("/", 1)[-1].strip()
        if role and role.lower() not in ("другое", "boshqa") and role not in out:
            out.append(role)
    return out[:8]


def rows_of(page: str) -> List[Dict[str, Any]]:
    return [{"href": m["href"], "id": m["id"], "name": squash(H.unescape(m["name"]), 80), "roles": roles_of(m["work"]),
             "region": squash(H.unescape(m["region"]), 80), "seen": day_of(m["seen"])} for m in ROW.finditer(page or "")]


def _month(text: str, today: Any) -> Optional[int]:
    """«январь 2025» → a month number since year 0; «наст.вр.» → this month."""
    low = str(text or "").strip().lower()
    if not low or low.startswith(("наст", "по н", "н.в", "hozir")):
        return today.year * 12 + today.month
    m = re.search(r"([а-яё]+)\s+(\d{4})", low)
    if not m:
        return None
    month = next((n for stem, n in sorted(MONTHS.items(), key=lambda x: -len(x[0])) if m.group(1).startswith(stem)), None)
    return int(m.group(2)) * 12 + month if month else None


def _work(table: str, today: Optional[Any] = None) -> Tuple[Optional[int], List[str]]:
    """The work table → (months worked in all, the positions held)."""
    from datetime import date
    now = today or date.today()
    total, roles = 0, []
    for m in JOB_ROW.finditer(table or ""):
        start, end = _month(m["start"], now), _month(m["end"], now)
        if start is not None and end is not None and 0 <= end - start < 600:
            total += end - start
        role = squash(H.unescape(m["role"]), 120)
        if role and role not in roles:
            roles.append(role)
    return (total or None), roles[:6]


def fields_of(page: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for m in FIELD.finditer(page or ""):
        label = text_of(m["label"]).replace("\n", " ").rstrip(":").strip().lower()
        out.setdefault(label, m["value"])
    return out


def city_of(region: str) -> Tuple[str, str]:
    """«Навоийская область, Навои» → ("Навои", "") ; «Ташкент» → ("Ташкент", "")."""
    parts = [p.strip() for p in str(region or "").split(",") if p.strip()]
    return (parts[-1] if parts else "", "")


def from_page(row: Dict[str, Any], page: str, url: str) -> Resume:
    f = fields_of(page)
    work_block = WORK_BLOCK.search(page or "")
    months, held = _work(work_block.group("table")) if work_block else (None, [])
    if months is None:
        months = months_of(text_of(f.get("опыт работы", "")))
    skills = [s.strip(" —-;.") for s in text_of(f.get("дополнительные навыки", "")).splitlines() if s.strip(" —-;.")]
    wanted = roles_of(f.get("сфера деятельности / категория должности", "")) or row.get("roles") or []
    roles = wanted + [r for r in held if r not in wanted]
    city, district = city_of(text_of(f.get("регион", "")) or row.get("region", ""))
    pay_raw = next((text_of(v) for k, v in f.items() if "зарплат" in k or "оплат" in k), "")
    updated = next((day_of(text_of(v)) for k, v in f.items() if k.startswith("дата обновления")), None)
    return Resume(site="uzjobs", ref=str(row["id"]), url=url, title=(wanted[0] if wanted else "")[:200],
                  name=squash(text_of(f.get("ф.и.о.", "")) or row.get("name", ""), 80), city=city, district=district,
                  experience_months=months, positions=roles, skills=[squash(s, 60) for s in skills][:12],
                  salary_from=money(pay_raw) if pay_raw else None, resume_date=updated or row.get("seen"),
                  phone=open_phone(text_of(f.get("телефон", ""))), summary=" ".join(skills)[:600], language="ru")


def fits_query(roles: List[str], queries: List[Query]) -> bool:
    from ..score import role_hit
    return any(role_hit(q.text, " ".join(roles)) for q in queries)


class UzjobsAdapter(Adapter):
    key = "uzjobs"
    title = "uzjobs.uz"
    home = "https://uzjobs.uz"
    how = "pages"
    per_day = 60
    hard_cap = 200
    pause = (5.0, 15.0)
    pages_per_query = 3                        # list pages a run (the open list is short: the newest first)
    hours = (9, 19)

    def fetch(self, queries: List[Query], get: Any) -> Iterable[Resume]:
        if not queries:
            raise Stop("no vacancy to look for")
        for n in range(1, self.pages_per_query + 1):
            try:
                rows = rows_of(get.get(f"/r/resume-1-{n}.html"))
            except Stop as stop:
                if n > 1 and stop.why == "http 404":            # past the list's last page
                    return
                raise
            if not rows:
                return
            for row in rows:
                if not fits_query(row["roles"], queries):
                    continue
                url = f"{self.home}{row['href']}"
                yield from_page(row, get.get(row["href"]), url)
