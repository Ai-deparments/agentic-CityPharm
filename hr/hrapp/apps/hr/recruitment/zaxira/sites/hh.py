"""hh.uz through its official API (the `jobs` capability's resume_search: marketplace/connectors/hh, hrapp/hh).

hh's resume search (GET /resumes) is the employer's paid access to hh's resume database: without it hh answers
`needs_access` and nothing is kept (the run says so). A search item carries work only — no name, no contact (hh opens
contacts per resume, paid: never done here). The resume's own page on hh is the link HR opens.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, List, Optional

from .base import Adapter, Query, Resume, Stop, money


class HhAdapter(Adapter):
    key = "hh"
    title = "hh.uz"
    home = "https://hh.uz"
    how = "api"
    per_day = 40                               # searches a company day (hh's shared counter still caps every process)
    pause = 2.0
    hours = None                               # an API: any time

    def __init__(self, resume_search: Optional[Callable[..., Dict[str, Any]]] = None) -> None:
        self.resume_search = resume_search

    def fetch(self, queries: List[Query], get: Any) -> Iterable[Resume]:
        if self.resume_search is None:
            raise Stop("hh not connected")
        for q in queries:
            if not get.take():
                raise Stop("day limit")
            try:
                out = self.resume_search(text=q.text, city=q.city or None, per_page=20) or {}
            except Exception as exc:  # noqa: BLE001 — hh away: the next run tries again
                raise Stop(f"hh {type(exc).__name__}") from None
            if out.get("needs_access") or out.get("error"):
                raise Stop("hh: no paid access to the resume database")
            for item in out.get("items") or []:
                r = from_item(item)
                if r is not None:
                    yield r


def from_item(item: Dict[str, Any]) -> Optional[Resume]:
    """One hh search item (hrapp/hh/views.resume_card) → a Resume; demo data and items without an id are dropped."""
    if not isinstance(item, dict) or item.get("demo"):
        return None
    rid = str(item.get("resume_id") or "").strip()
    url = str(item.get("url") or "")
    if not rid or not url.startswith("https://"):
        return None
    years = item.get("experience_years")
    months = int(round(float(years) * 12)) if isinstance(years, (int, float)) and years >= 0 else None
    salary = money(item.get("salary"))
    last = str(item.get("last_job") or "").strip()
    return Resume(site="hh", ref=rid, url=url, title=str(item.get("title") or "")[:200], city=str(item.get("city") or ""),
                  experience_months=months, positions=[last[:120]] if last else [], salary_from=salary)
