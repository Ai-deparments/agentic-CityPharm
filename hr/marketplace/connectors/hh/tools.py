"""HeadHunter (hh.uz) through its official API: https://api.hh.ru with host=hh.uz, so links point to hh.uz. Read-only.

HH_MODE=mock   fictional demo data (tests and demos; marked "demo": true).
HH_MODE=real   the API, signed in as the company's employer manager: `hrapp hh login` (OAuth with HH_CLIENT_ID,
               HH_CLIENT_SECRET, HH_REDIRECT_URI; tokens in COMPANY_DIR/hh_tokens.json, renewed by themselves — see
               hrapp/hh/). Without a sign-in nothing is asked of hh (no static token). Resume search needs the
               employer's paid access to hh's resume database: without it a call says what is missing and gives a
               search link a person opens — this connector never scrapes pages.

The tools' names are what the HR agents call (marketplace/departments/hr/agents/*.yaml): jobs:vacancy_search,
jobs:resume_search; and for the company's own hiring: jobs:our_vacancies, jobs:vacancy_responses, jobs:resume_summary.
What an agent sees of a candidate is work only (hrapp/hh/views.py): no names, contacts, age, photo or the resume's own
text; HR opens the full resume in the HR cabinet. Nothing is stored; nothing is written to hh. Pacing, 429 and the
daily limit: hrapp/hh/client.py.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

MODE = os.environ.get("HH_MODE", "mock")
SITE = "https://hh.uz"
UZBEKISTAN = "97"
EXPERIENCE = ("noExperience", "between1And3", "between3And6", "moreThan6")
COLLECTIONS = ("response", "consider", "phone_interview", "assessment", "interview", "offer", "hired", "discard_by_employer",
               "discard_by_applicant", "discard_no_interaction", "discard_vacancy_closed", "discard_to_other_vacancy")
# hh names places in Russian; people type them in Uzbek or English
CITIES = {"toshkent": "Ташкент", "tashkent": "Ташкент", "samarqand": "Самарканд", "samarkand": "Самарканд", "buxoro": "Бухара",
          "bukhara": "Бухара", "andijon": "Андижан", "andijan": "Андижан", "namangan": "Наманган", "fargona": "Фергана",
          "fergana": "Фергана", "nukus": "Нукус", "qarshi": "Карши", "karshi": "Карши", "navoiy": "Навои", "navoi": "Навои",
          "jizzax": "Джизак", "jizzakh": "Джизак", "urganch": "Ургенч", "urgench": "Ургенч", "termiz": "Термез", "termez": "Термез",
          "guliston": "Гулистан", "chirchiq": "Чирчик", "olmaliq": "Алмалык", "qoqon": "Коканд", "kokand": "Коканд",
          "margilon": "Маргилан", "xiva": "Хива", "khiva": "Хива"}
_areas: Dict[str, str] = {}
_company_dir: Optional[Path] = None


def bind(store: Any, company_dir: Optional[Path]) -> None:
    """The runtime gives the company's folder: the tokens live there."""
    global _company_dir
    _company_dir = Path(company_dir) if company_dir else None


def _client():
    from hrapp.hh.client import client_for
    return client_for(_company_dir)


def _norm(s: str) -> str:
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


def _link(kind: str, text: str, area: str) -> str:
    return f"{SITE}/search/{'resume' if kind == 'resume' else 'vacancy'}?" + urlencode({"text": text, "area": area})


def _area(client, city: Optional[str]) -> str:
    """hh area id for a city in Uzbekistan (hh's public areas list, read once); unknown or empty → all of Uzbekistan."""
    if not city:
        return UZBEKISTAN
    if not _areas:
        from hrapp.hh.client import HhError
        try:
            tree = client.get(f"/areas/{UZBEKISTAN}", auth=False) or {}
        except HhError:
            return UZBEKISTAN
        stack = list(tree.get("areas") or [])
        while stack:
            a = stack.pop()
            _areas[_norm(a["name"])] = a["id"]
            stack += a.get("areas") or []
    name = CITIES.get(_norm(city), city)
    return _areas.get(_norm(name), UZBEKISTAN)


def _no_access(kind: str, text: str, area: str, err) -> Dict[str, Any]:
    out = err.as_dict()
    out.update(needs_access=out["error"], open_yourself=_link(kind, text, area), source="hh.uz", items=[])
    return out


# ------------------------------------------------------------------ demo data (fictional)

DEMO_VACANCIES = [
    {"title": "Oshpaz (lavash, shaurma)", "employer": "Demo Fastfood A", "city": "Ташкент", "salary": "6000000–8000000 UZS"},
    {"title": "Kassir", "employer": "Demo Fastfood B", "city": "Ташкент", "salary": "4500000–5500000 UZS"},
    {"title": "Python dasturchi", "employer": "Demo IT", "city": "Ташкент", "salary": "1200–2000 USD"},
]
DEMO_RESUMES = [
    {"title": "Oshpaz, 5 yil fastfud tajribasi", "city": "Ташкент", "experience_years": 5.2, "last_job": "Demo Burger, bosh oshpaz"},
    {"title": "Python backend dasturchi (Django, PostgreSQL)", "city": "Ташкент", "experience_years": 3.5, "last_job": "Demo IT, backend"},
    {"title": "Kassir-operator", "city": "Самарканд", "experience_years": 1.0, "last_job": "Demo Market, kassir"},
]
DEMO_OURS = [
    {"vacancy_id": "demo-1", "title": "Sotuv menejeri", "city": "Ташкент", "salary": "7000000 UZS", "responses": 12, "new_responses": 3},
    {"vacancy_id": "demo-2", "title": "Omborchi", "city": "Ташкент", "salary": "5000000 UZS", "responses": 4, "new_responses": 1},
]


def _demo(rows: List[Dict[str, Any]], text: str, kind: str) -> Dict[str, Any]:
    words = [w for w in _norm(text).split() if w] or [_norm(text)]
    hits = [dict(r, url=f"https://example.org/demo/{kind}/{i}", source="demo data", demo=True)
            for i, r in enumerate(rows, 1) if any(w in _norm(r["title"]) for w in words)] or \
           [dict(r, url=f"https://example.org/demo/{kind}/{i}", source="demo data", demo=True) for i, r in enumerate(rows, 1)]
    return {"found": len(hits), "items": hits, "search_link": _link(kind, text, UZBEKISTAN), "source": "demo data (HH_MODE=mock)",
            "demo": True}


# ------------------------------------------------------------------ tools (the jobs contract)

def vacancy_search(text: str, city: Optional[str] = None, per_page: int = 10) -> Dict[str, Any]:
    """Open vacancies on hh.uz for a role: who is hiring and what they pay."""
    if MODE == "mock":
        return _demo(DEMO_VACANCIES, text, "vacancy")
    from hrapp.hh.client import HhError
    from hrapp.hh.views import vacancy_row
    client = _client()
    area = _area(client, city)
    try:
        data = client.search_vacancies(text=text, area=area, per_page=per_page)
    except HhError as err:
        return _no_access("vacancy", text, area, err)
    items = [{k: v for k, v in vacancy_row(it).items() if k not in ("responses", "new_responses")}
             for it in data.get("items") or []]
    return {"found": data.get("found"), "items": items, "search_link": _link("vacancy", text, area),
            "source": "hh.uz (official API)"}


def resume_search(text: str, city: Optional[str] = None, experience: Optional[str] = None, per_page: int = 10) -> Dict[str, Any]:
    """Candidates on hh.uz for a role, work only (the employer's paid access to hh's resume database)."""
    if MODE == "mock":
        return _demo(DEMO_RESUMES, text, "resume")
    from hrapp.hh.client import HhError
    from hrapp.hh.views import resume_card
    client = _client()
    area = _area(client, city)
    try:
        data = client.search_resumes(text=text, area=area, per_page=per_page,
                                     experience=experience if experience in EXPERIENCE else None)
    except HhError as err:
        return _no_access("resume", text, area, err)
    return {"found": data.get("found"), "items": [resume_card(it) for it in data.get("items") or []],
            "search_link": _link("resume", text, area), "source": "hh.uz (official API)"}


# ------------------------------------------------------------------ tools (the company's own hiring on hh)

def our_vacancies(text: Optional[str] = None, per_page: int = 20, page: int = 0) -> Dict[str, Any]:
    """The company's published vacancies on hh.uz with their response counts."""
    if MODE == "mock":
        return {"found": len(DEMO_OURS), "items": [dict(r, source="demo data", demo=True) for r in DEMO_OURS], "demo": True}
    from hrapp.hh.client import HhError
    from hrapp.hh.views import vacancy_row
    try:
        data = _client().active_vacancies(text=text, per_page=per_page, page=page)
    except HhError as err:
        return err.as_dict()
    return {"found": data.get("found"), "page": data.get("page"), "pages": data.get("pages"),
            "items": [vacancy_row(it) for it in data.get("items") or []], "source": "hh.uz (official API)"}


def vacancy_responses(vacancy_id: str, collection: str = "response", per_page: int = 20, page: int = 0,
                      search_text: Optional[str] = None) -> Dict[str, Any]:
    """Responses to one of the company's vacancies, work only (no names or contacts). collection: response = new
    ones, consider, interview, offer, hired, discard_by_employer …; without vacancy_id … — first call our_vacancies."""
    if MODE == "mock":
        return {"found": 1, "items": [{"response_id": "demo-r1", "state": "Не просмотрен", "created": "2026-11-20",
                                       "has_updates": True, "resume": dict(DEMO_RESUMES[0], resume_id="demo-cv1",
                                                                           url="https://example.org/demo/resume/1")}],
                "demo": True}
    from hrapp.hh.client import HhError
    from hrapp.hh.views import response_row
    if collection not in COLLECTIONS:
        return {"error": f"collection is one of: {', '.join(COLLECTIONS)}"}
    client = _client()
    try:
        data = client.negotiations(vacancy_id, collection, per_page=per_page, page=page, search_text=search_text)
    except HhError as err:
        return err.as_dict()
    return {"found": data.get("found"), "page": data.get("page"), "pages": data.get("pages"),
            "items": [response_row(it) for it in data.get("items") or []],
            "note": "work only; HR opens the full resume in the HR cabinet", "source": "hh.uz (official API)"}


def resume_summary(resume_id: str) -> Dict[str, Any]:
    """One resume, work only: title, city, years, last positions, skills, education level. A resume found by searching
    hh's database counts toward hh's daily view limit; one from a response does not."""
    if MODE == "mock":
        return dict(DEMO_RESUMES[0], resume_id="demo-cv1", positions=[{"company": "Demo Burger", "position": "bosh oshpaz"}],
                    skills=["fastfud", "gigiyena"], demo=True)
    from hrapp.hh.client import HhError
    from hrapp.hh.views import resume_summary as summary
    try:
        return summary(_client().resume(resume_id))
    except HhError as err:
        return err.as_dict()


# ------------------------------------------------------------------ explore

# What an agent may read when the tools above do not reach it (hrapp/explore.py), GET only, always host=hh.uz, from
# hh's official API (https://api.hh.ru/openapi/redoc, read 23.11.2026). Anything about a candidate (responses, resumes)
# is NOT here: it goes only through the tools above, which keep work and drop the person. Nothing that publishes,
# invites, contacts, writes or spends is listed; the paid salary bank is not listed either.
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
    {"id": "our_archived_vacancies", "method": "GET", "path": "/employers/{employer_id}/vacancies/archived",
     "about": "the company's archived vacancies", "params": {"employer_id": "the company's employer id", "per_page": "≤ 100", "page": "0 …"}},
    {"id": "vacancy_stats", "method": "GET", "path": "/vacancies/{vacancy_id}/stats",
     "about": "one of the company's vacancies: views and responses, day by day (last days)", "params": {"vacancy_id": "its id"}},
    {"id": "response_stats", "method": "GET", "path": "/employers/{employer_id}/negotiations_statistics",
     "about": "how the company handled responses in the last 30 days", "params": {"employer_id": "the company's employer id"}},
    {"id": "response_collections", "method": "GET", "path": "/negotiations",
     "about": "one vacancy's responses by collection (response, consider, interview, offer, hired, discard …): counts",
     "params": {"vacancy_id": "the company's vacancy id"}},
    {"id": "areas", "method": "GET", "path": "/areas/{area_id}", "about": "areas and their ids (97 is Uzbekistan, with its regions and cities)",
     "params": {"area_id": f"an area id ({UZBEKISTAN}: Uzbekistan)"}},
    {"id": "dictionaries", "method": "GET", "path": "/dictionaries", "about": "hh's values: experience, employment, schedule, currency, "
                                                                            "education_level …"},
    {"id": "professional_roles", "method": "GET", "path": "/professional_roles", "about": "professional roles and their ids"},
]


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Any:
    from hrapp.hh.client import HhError
    try:
        return _client().get(path, params)
    except HhError as err:
        return {"error": str(err), "kind": err.kind}


def explore(endpoint=None, params=None):
    """Read what the tools above do not give, from EXPLORE only (hrapp/explore.py)."""
    from hrapp import explore as ex
    return ex.run("hh.uz", EXPLORE, _explore_fetch, endpoint, params, MODE)


TOOLS = {"vacancy_search": vacancy_search, "resume_search": resume_search, "our_vacancies": our_vacancies,
         "vacancy_responses": vacancy_responses, "resume_summary": resume_summary, "explore": explore}
