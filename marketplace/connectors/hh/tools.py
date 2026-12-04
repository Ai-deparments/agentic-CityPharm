"""HeadHunter (hh.uz) through its official API: https://api.hh.ru with host=hh.uz, so links point to hh.uz.

HH_MODE=mock   fictional demo data (for tests and demos; marked "demo": true).
HH_MODE=real   the API. Needs HH_TOKEN: an application token from dev.hh.ru for vacancies (required since 2025); resume
               search also needs the employer's paid access to hh's resume database. Without it, a call returns what is
               missing plus a ready search link for a person to open — this connector never scrapes pages.
Results carry their source link; nothing is stored.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

MODE = os.environ.get("HH_MODE", "mock")
API = "https://api.hh.ru"
SITE = "https://hh.uz"
UZBEKISTAN = "97"
USER_AGENT = os.environ.get("HH_USER_AGENT", "AgentCompany/0.2 (agent-company)")
EXPERIENCE = ("noExperience", "between1And3", "between3And6", "moreThan6")
# hh names places in Russian; people type them in Uzbek or English
CITIES = {"toshkent": "Ташкент", "tashkent": "Ташкент", "samarqand": "Самарканд", "samarkand": "Самарканд", "buxoro": "Бухара",
          "bukhara": "Бухара", "andijon": "Андижан", "andijan": "Андижан", "namangan": "Наманган", "fargona": "Фергана",
          "fergana": "Фергана", "nukus": "Нукус", "qarshi": "Карши", "karshi": "Карши", "navoiy": "Навои", "navoi": "Навои",
          "jizzax": "Джизак", "jizzakh": "Джизак", "urganch": "Ургенч", "urgench": "Ургенч", "termiz": "Термез", "termez": "Термез",
          "guliston": "Гулистан", "chirchiq": "Чирчик", "olmaliq": "Алмалык", "qoqon": "Коканд", "kokand": "Коканд",
          "margilon": "Маргилан", "xiva": "Хива", "khiva": "Хива"}
_areas: Dict[str, str] = {}


def _norm(s: str) -> str:
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


def _link(kind: str, text: str, area: str) -> str:
    return f"{SITE}/search/{'resume' if kind == 'resume' else 'vacancy'}?" + urlencode({"text": text, "area": area})


def _headers() -> Dict[str, str]:
    h = {"HH-User-Agent": USER_AGENT, "User-Agent": USER_AGENT}
    if os.environ.get("HH_TOKEN"):
        h["Authorization"] = f"Bearer {os.environ['HH_TOKEN']}"
    return h


def _area(city: Optional[str]) -> str:
    """hh area id for a city in Uzbekistan (the areas list is public); unknown or empty → all of Uzbekistan."""
    if not city:
        return UZBEKISTAN
    import httpx
    if not _areas:
        tree = httpx.get(f"{API}/areas/{UZBEKISTAN}", headers=_headers(), timeout=20).json()
        stack = list(tree.get("areas") or [])
        while stack:
            a = stack.pop()
            _areas[_norm(a["name"])] = a["id"]
            stack += a.get("areas") or []
    name = CITIES.get(_norm(city), city)
    return _areas.get(_norm(name), UZBEKISTAN)


def _salary(s: Optional[Dict[str, Any]]) -> Optional[str]:
    if not s:
        return None
    lo, hi, cur = s.get("from"), s.get("to"), s.get("currency") or ""
    if lo and hi:
        return f"{lo}–{hi} {cur}".strip()
    if lo:
        return f"from {lo} {cur}".strip()
    return f"up to {hi} {cur}".strip() if hi else None


def _no_access(kind: str, text: str, area: str, why: str, status: Optional[int] = None) -> Dict[str, Any]:
    return {"needs_access": why, "status": status, "open_yourself": _link(kind, text, area), "source": "hh.uz"}


# ------------------------------------------------------------------ demo data (fictional)

DEMO_VACANCIES = [
    {"title": "Oshpaz (lavash, shaurma)", "employer": "Demo Fastfood A", "city": "Ташкент", "salary": "6000000–8000000 UZS"},
    {"title": "Kassir", "employer": "Demo Fastfood B", "city": "Ташкент", "salary": "4500000–5500000 UZS"},
    {"title": "Python dasturchi", "employer": "Demo IT", "city": "Ташкент", "salary": "1200–2000 USD"},
]
DEMO_RESUMES = [
    {"title": "Oshpaz, 5 yil fastfud tajribasi", "city": "Ташкент", "age": 29, "experience_years": 5.2, "last_job": "Demo Burger, bosh oshpaz"},
    {"title": "Python backend dasturchi (Django, PostgreSQL)", "city": "Ташкент", "age": 26, "experience_years": 3.5, "last_job": "Demo IT, backend"},
    {"title": "Kassir-operator", "city": "Самарканд", "age": 22, "experience_years": 1.0, "last_job": "Demo Market, kassir"},
]


def _demo(rows: List[Dict[str, Any]], text: str, kind: str) -> Dict[str, Any]:
    words = [w for w in _norm(text).split() if w] or [_norm(text)]
    hits = [dict(r, url=f"https://example.org/demo/{kind}/{i}", source="demo data", demo=True)
            for i, r in enumerate(rows, 1) if any(w in _norm(r["title"]) for w in words)] or \
           [dict(r, url=f"https://example.org/demo/{kind}/{i}", source="demo data", demo=True) for i, r in enumerate(rows, 1)]
    return {"found": len(hits), "items": hits, "search_link": _link(kind, text, UZBEKISTAN), "source": "demo data (HH_MODE=mock)",
            "demo": True}


# ------------------------------------------------------------------ tools

def vacancy_search(text: str, city: Optional[str] = None, per_page: int = 10) -> Dict[str, Any]:
    if MODE == "mock":
        return _demo(DEMO_VACANCIES, text, "vacancy")
    import httpx
    area = _area(city)
    if not os.environ.get("HH_TOKEN"):
        return _no_access("vacancy", text, area, "an hh API token (register an application at dev.hh.ru, then set HH_TOKEN)")
    r = httpx.get(f"{API}/vacancies", params={"text": text, "area": area, "per_page": min(int(per_page or 10), 50), "host": "hh.uz"},
                  headers=_headers(), timeout=20)
    if r.status_code in (401, 403):
        return _no_access("vacancy", text, area, "hh refused the token", r.status_code)
    r.raise_for_status()
    data = r.json()
    items = [{"title": it.get("name"), "employer": (it.get("employer") or {}).get("name"), "city": (it.get("area") or {}).get("name"),
              "salary": _salary(it.get("salary")), "published": (it.get("published_at") or "")[:10], "url": it.get("alternate_url"),
              "source": "hh.uz"} for it in data.get("items") or []]
    return {"found": data.get("found"), "items": items, "search_link": _link("vacancy", text, area), "source": "hh.uz (official API)"}


def resume_search(text: str, city: Optional[str] = None, experience: Optional[str] = None, per_page: int = 10) -> Dict[str, Any]:
    if MODE == "mock":
        return _demo(DEMO_RESUMES, text, "resume")
    import httpx
    area = _area(city)
    if not os.environ.get("HH_TOKEN"):
        return _no_access("resume", text, area, "the company's paid hh employer access (an employer token in HH_TOKEN)")
    params: Dict[str, Any] = {"text": text, "area": area, "per_page": min(int(per_page or 10), 50), "host": "hh.uz"}
    if experience in EXPERIENCE:
        params["experience"] = experience
    r = httpx.get(f"{API}/resumes", params=params, headers=_headers(), timeout=20)
    if r.status_code in (401, 403):
        return _no_access("resume", text, area, "hh employer access to the resume database (a paid hh service)", r.status_code)
    r.raise_for_status()
    data = r.json()
    items = []
    for it in data.get("items") or []:
        jobs = it.get("experience") or []
        months = (it.get("total_experience") or {}).get("months")
        items.append({"title": it.get("title"), "city": (it.get("area") or {}).get("name"), "age": it.get("age"),
                      "experience_years": round(months / 12, 1) if months else None, "salary": _salary(it.get("salary")),
                      "last_job": ", ".join(x for x in ((jobs[0].get("company") or ""), (jobs[0].get("position") or "")) if x) if jobs else None,
                      "url": it.get("alternate_url"), "source": "hh.uz"})
    return {"found": data.get("found"), "items": items, "search_link": _link("resume", text, area), "source": "hh.uz (official API)"}


# ------------------------------------------------------------------ explore

# What an agent may read when the questions above do not reach it (agentco/explore.py): hh's official API
# (https://api.hh.ru/openapi/redoc, github.com/hhru/api; read 14.10.2026), GET only, always with host=hh.uz. What HH_TOKEN
# may read is hh's to decide: the company's own vacancies, responses and statistics need an employer's token, resumes the
# employer's paid access. Nothing that publishes, invites, contacts, writes or spends is listed: a resume is never opened
# with its contacts (that spends one of the company's paid contacts), and a response is never marked as read. The salary
# bank (/salary_statistics/paid/…) is a paid report, so it is not listed.
EXPLORE = [
    {"id": "vacancies", "method": "GET", "path": "/vacancies", "about": "vacancies on hh: title, employer, salary, area, published, url",
     "params": {"text": "search text", "area": f"area id ({UZBEKISTAN} Uzbekistan, 2759 Tashkent; areas)", "professional_role": "role id",
                "experience": "noExperience|between1And3|between3And6|moreThan6", "employment": "full|part|project|probation",
                "schedule": "fullDay|shift|flexible|remote", "salary": "amount", "currency": "UZS|USD", "only_with_salary": "true",
                "employer_id": "employer id", "period": "days back", "order_by": "publication_time|salary_desc|salary_asc|relevance",
                "per_page": "≤ 100", "page": "0, 1 …"}},
    {"id": "vacancy", "method": "GET", "path": "/vacancies/{vacancy_id}",
     "about": "one vacancy in full: duties, requirements, conditions, key skills, salary", "params": {"vacancy_id": "its id"}},
    {"id": "employers", "method": "GET", "path": "/employers", "about": "employers on hh: name, open vacancies",
     "params": {"text": "name", "area": "area id", "only_with_vacancies": "true", "sort_by": "by_name|by_vacancies_open",
                "per_page": "≤ 100", "page": "0 …"}},
    {"id": "employer", "method": "GET", "path": "/employers/{employer_id}", "about": "one employer: description, site, industries, open vacancies",
     "params": {"employer_id": "its id"}},
    {"id": "me", "method": "GET", "path": "/me", "about": "whose token HH_TOKEN is: the employer's id (employer.id) and the manager"},
    {"id": "our_vacancies", "method": "GET", "path": "/employers/{employer_id}/vacancies/active",
     "about": "the company's own published vacancies (an employer token)",
     "params": {"employer_id": "the company's employer id (me)", "text": "title", "area": "area id", "all_accessible": "true: every manager's",
                "per_page": "≤ 100", "page": "0 …"}},
    {"id": "our_archived_vacancies", "method": "GET", "path": "/employers/{employer_id}/vacancies/archived",
     "about": "the company's archived vacancies", "params": {"employer_id": "the company's employer id (me)", "per_page": "≤ 100", "page": "0 …"}},
    {"id": "vacancy_stats", "method": "GET", "path": "/vacancies/{vacancy_id}/stats",
     "about": "one of the company's vacancies: views and responses, day by day (last days)", "params": {"vacancy_id": "its id"}},
    {"id": "response_stats", "method": "GET", "path": "/employers/{employer_id}/negotiations_statistics",
     "about": "how the company handled responses in the last 30 days (and hh's politeness index)",
     "params": {"employer_id": "the company's employer id (me)"}},
    {"id": "response_collections", "method": "GET", "path": "/negotiations",
     "about": "one vacancy's responses and invitations by collection (new, consider, interview, offer, hired, discarded …): counts and ids",
     "params": {"vacancy_id": "the company's vacancy id", "status": "active|all …", "has_updates": "true: with unread messages"}},
    {"id": "responses", "method": "GET", "path": "/negotiations/{collection}",
     "about": "the responses in one collection of a vacancy: candidate, resume summary, state, dates",
     "params": {"collection": "a collection id from response_collections (response = new ones)", "vacancy_id": "the vacancy id",
                "search_text": "text", "age_from": "years", "age_to": "years", "experience": "as in vacancies",
                "salary_to": "amount", "order_by": "an order from response_collections", "per_page": "≤ 50", "page": "0 …"}},
    {"id": "resumes", "method": "GET", "path": "/resumes", "about": "resume search (the employer's paid access): title, age, area, experience",
     "params": {"text": "search text", "area": "area id", "experience": "as in vacancies", "age_from": "years", "age_to": "years",
                "salary_from": "amount", "salary_to": "amount", "currency": "UZS|USD", "education_level": "dictionaries' education_level",
                "job_search_status": "active_search|looking_for_offers …", "period": "days back", "order_by": "relevance|publication_time",
                "per_page": "≤ 50", "page": "0 …"}},
    {"id": "resume", "method": "GET", "path": "/resumes/{resume_id}",
     "about": "one resume without its contacts: experience, skills, education (the employer's paid access)",
     "params": {"resume_id": "its id"}},
    {"id": "areas", "method": "GET", "path": "/areas/{area_id}", "about": "areas and their ids (97 is Uzbekistan, with its regions and cities)",
     "params": {"area_id": f"an area id ({UZBEKISTAN}: Uzbekistan)"}},
    {"id": "dictionaries", "method": "GET", "path": "/dictionaries", "about": "hh's values: experience, employment, schedule, currency, "
                                                                            "education_level …"},
    {"id": "professional_roles", "method": "GET", "path": "/professional_roles", "about": "professional roles and their ids"},
]
REFUSED = {"with_contact": "it opens a resume's contacts and spends one of the company's paid contacts",
           "topic_id": "it would mark a response as read"}


def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("HH_TOKEN", "").strip():
        return None
    return {"error": "hh.uz is not connected yet: HH_TOKEN missing in .env (register an application at dev.hh.ru)", "needs": ["HH_TOKEN"]}


def _why(r) -> str:
    """hh's reason, never the token."""
    try:
        data = r.json()
    except ValueError:
        data = {}
    errors = data.get("errors") if isinstance(data, dict) else None
    said = "; ".join(":".join(str(e.get(k)) for k in ("type", "value") if e.get(k)) for e in errors if isinstance(e, dict)) \
        if isinstance(errors, list) else ""
    said = said or (data.get("description") if isinstance(data, dict) else "") or str(getattr(r, "text", "") or "")[:200] \
        or f"HTTP {r.status_code}"
    token = os.environ.get("HH_TOKEN", "")
    return str(said).replace(token, "***")[:200] if len(token) >= 3 else str(said)[:200]


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Any:
    import httpx
    refused = next((k for k in params if k in REFUSED), None)
    if refused:
        return {"error": f"hh: '{refused}' is not used here: {REFUSED[refused]}"}
    r = httpx.get(f"{API}{path}", params=dict(params, host="hh.uz"), headers=_headers(), timeout=20)
    if r.status_code in (401, 403):
        return {"error": f"hh refused this read ({r.status_code}: {_why(r)}): it needs an employer's token or hh's paid access",
                "needs_access": True}
    if r.status_code >= 400:
        return {"error": f"hh answered {r.status_code}: {_why(r)}"}
    try:
        return r.json()
    except ValueError:
        return {"error": "hh answered with something that is not JSON"}


def explore(endpoint=None, params=None):
    """Read what vacancy_search and resume_search do not give, from EXPLORE only (agentco/explore.py)."""
    from agentco import explore as ex
    if MODE == "mock":                                   # demo data has nothing to explore: explore.run says so
        return ex.run("hh.uz", EXPLORE, _explore_fetch, endpoint, params, MODE)
    if _missing():
        return _missing()
    import httpx
    try:
        return ex.run("hh.uz", EXPLORE, _explore_fetch, endpoint, params, MODE)
    except httpx.HTTPError as exc:
        return {"error": f"hh did not answer ({type(exc).__name__})"}


TOOLS = {"vacancy_search": vacancy_search, "resume_search": resume_search, "explore": explore}
