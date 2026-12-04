"""amoCRM / Kommo: answers the crm contract (marketplace/capabilities/crm.yaml): customers, deals and pipelines.

AMOCRM_MODE=mock   the contract's demo answers, so departments work before amoCRM is connected.
AMOCRM_MODE=real   amoCRM's REST API v4 with the company's own key, read only. Built from the official docs on 2026-10-13
                   (https://www.amocrm.ru/developers, https://developers.kommo.com) and tested against a fake API: check it
                   with ./bin/agentco check amocrm --real on the first client before relying on it.
                   - AMOCRM_URL: the account's own address, https://<subdomain>.amocrm.ru (Kommo: <subdomain>.kommo.com);
                     the key is only ever sent to amoCRM's and Kommo's own domains
                   - AMOCRM_TOKEN: a private integration's long-lived token (amoMarket → Create integration → Keys →
                     Generate token), sent as Authorization: Bearer; it lives 1 day to 5 years, as chosen when it was made
                   - deals GET /api/v4/leads: filter[created_at|closed_at][from|to] (Unix time of the company's days),
                     filter[pipeline_id], filter[statuses][0][pipeline_id|status_id], filter[responsible_user_id], query;
                     limit 250, page
                   - pipelines and their stages GET /api/v4/leads/pipelines: in every pipeline status 142 = won
                     ("Успешно реализовано"), 143 = lost ("Закрыто и не реализовано"), type 1 = unsorted
                   - contacts GET /api/v4/contacts?with=leads (query = amoCRM's own search; the phone is the PHONE field)
                   - a lead card's fields and their options GET /api/v4/leads/custom_fields (50 a page)
                   - people's names GET /api/v4/users (an administrator's token; without it, ids) · currency GET /api/v4/account
                   - 7 requests a second per integration: calls are paced under it and a 429 is retried with a growing
                     pause (amoCRM blocks an account that keeps going over it, with 403); 204 = nothing found.

Money is in whole units of the account's currency (amoCRM's amounts are whole numbers); an amount of 0 is "not entered",
so a deal's amount is null then. Nothing is stored.
"""

from __future__ import annotations

import os
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from datetime import time as day_time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
from urllib.parse import urlsplit

from agentco import contracts

MODE = os.environ.get("AMOCRM_MODE", "mock")
HOSTS = (".amocrm.ru", ".amocrm.com", ".kommo.com")     # the only places the key is sent
PAGE = 250                     # amoCRM's largest page
GAP = 0.16                     # seconds between calls: amoCRM allows 7 requests a second per integration
DEAL_PAGES = 20                # at most 5 000 deals read for one question
STAGE_PAGES = 40               # at most 10 000 deals counted in one stage
CONTACT_LEADS = 2500           # at most this many deals looked up for one page of contacts
WON, LOST = 142, 143           # amoCRM's two closing stages, the same ids in every pipeline
KEEP = 600                     # pipelines, people and the currency are read once every 10 minutes


class ApiError(RuntimeError):
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


_pace = {"last": -1.0}
_lock = threading.Lock()
_kept: Dict[str, Tuple[float, Any]] = {}

WHY = {
    401: "amoCRM refused the token (401): check AMOCRM_TOKEN; a long-lived token ends on the date chosen when it was made",
    402: "amoCRM says this account is not paid (402)",
    403: "amoCRM refused (403): the token's user may not read this, or amoCRM blocked the account for too many requests",
    404: "amoCRM answered 404: check AMOCRM_URL (the account's own address, e.g. https://yourcompany.amocrm.ru)",
}


# ------------------------------------------------------------------ the company's clock

def _today() -> date:
    """The company's today (company.yaml `company.timezone`), never the server's or UTC."""
    from agentco.runtime.clock import company_date
    return company_date()


def _stamp() -> str:
    from agentco.runtime.clock import company_stamp
    return company_stamp()


def _unix(day: date, end: bool = False) -> int:
    """The first (or, with end, the last) second of one of the company's days, as the Unix time amoCRM filters by."""
    from agentco.runtime.clock import company_tz
    moment = datetime.combine(day + timedelta(days=1) if end else day, day_time.min)
    zone = company_tz()
    if zone:
        moment = moment.replace(tzinfo=zone)
    return int(moment.timestamp()) - (1 if end else 0)


def _when(ts: Any) -> Optional[str]:
    """An amoCRM time (Unix seconds) as the company's local time, "YYYY-MM-DD HH:MM"."""
    if not _int(ts):
        return None
    from agentco.runtime.clock import local
    try:
        return local(datetime.fromtimestamp(int(ts), timezone.utc)).strftime("%Y-%m-%d %H:%M")
    except (OverflowError, OSError, ValueError):
        return None


def _dates(date_from: Optional[str], date_to: Optional[str]) -> Tuple[date, date]:
    try:
        d_to = date.fromisoformat(str(date_to)) if date_to else _today()
        d_from = date.fromisoformat(str(date_from)) if date_from else d_to
    except ValueError:
        raise ApiError("dates are YYYY-MM-DD") from None
    if d_from > d_to:
        raise ApiError("date_from is after date_to")
    return d_from, d_to


# ------------------------------------------------------------------ the API

def _missing() -> Optional[Dict[str, Any]]:
    need = [v for v in ("AMOCRM_URL", "AMOCRM_TOKEN") if not os.environ.get(v, "").strip()]
    if not need:
        return None
    return {"error": f"amoCRM is not connected yet: {' and '.join(need)} missing in .env (the account's address and a "
                     "private integration's long-lived token)", "needs": need}


def _base() -> str:
    """https://<subdomain>.amocrm.ru/api/v4 from AMOCRM_URL, written however a person writes it; any other host is
    refused, so the token never goes anywhere but amoCRM (or Kommo)."""
    raw = os.environ.get("AMOCRM_URL", "").strip()
    try:
        parts = urlsplit(raw if "://" in raw else "https://" + raw)
        host, port = (parts.hostname or "").lower().rstrip("."), parts.port
    except ValueError:
        host, port, parts = "", None, None
    if host and "." not in host:
        host += ".amocrm.ru"                                   # only the subdomain was given
    if parts is None or parts.scheme != "https" or port or parts.username or parts.password \
            or not host.endswith(HOSTS) or host.split(".")[0] in ("", "www"):
        raise ApiError("AMOCRM_URL must be your amoCRM address, e.g. https://yourcompany.amocrm.ru "
                       "(Kommo: https://yourcompany.kommo.com)")
    return f"https://{host}/api/v4"


def _refusal(r: Any, token: str) -> str:
    if r.status_code in WHY:
        return WHY[r.status_code]
    try:
        body = r.json()
    except ValueError:
        body = {}
    said = str(body.get("detail") or body.get("title") or "") if isinstance(body, dict) else ""
    said = (said or f"HTTP {r.status_code}")[:200]
    return f"amoCRM answered {r.status_code}: {said.replace(token, '***') if token else said}"


def _get(path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """One GET with the company's token, paced under amoCRM's 7 requests a second; a 429 waits 1, 2, 4, 8 seconds and
    tries again. 204 (nothing found) is an empty answer. Errors never carry the token."""
    import httpx
    url = _base() + path
    token = os.environ.get("AMOCRM_TOKEN", "").strip()
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    params = {k: v for k, v in (params or {}).items() if v not in (None, "")}
    r = None
    with _lock:                                                # one call at a time: the pace holds across threads
        for attempt in range(5):
            pause = GAP - (time.monotonic() - _pace["last"])
            if pause > 0:
                time.sleep(pause)
            _pace["last"] = time.monotonic()
            try:
                r = httpx.request("GET", url, params=params, headers=headers, timeout=60)
            except httpx.HTTPError as exc:
                raise ApiError(f"amoCRM did not answer ({type(exc).__name__})") from None
            if r.status_code != 429 or attempt == 4:
                break
            time.sleep(2 ** attempt)
    if r.status_code == 204:
        return {}
    if r.status_code >= 400:
        raise ApiError(_refusal(r, token), r.status_code)
    try:
        data = r.json()
    except ValueError:
        raise ApiError("amoCRM answered something that is not JSON: check AMOCRM_URL") from None
    return data if isinstance(data, dict) else {}


def _pages(path: str, params: Dict[str, Any], key: str, pages: int, size: int = PAGE) -> Tuple[List[Dict[str, Any]], bool]:
    """Every page of a list (at most `pages` of `size`), and whether that was all of it."""
    out: List[Dict[str, Any]] = []
    for page in range(1, pages + 1):
        rows = (_get(path, dict(params, limit=size, page=page)).get("_embedded") or {}).get(key) or []
        out += [r for r in rows if isinstance(r, dict)]
        if len(rows) < size:
            return out, True
    return out, False


def _kept_or(name: str, read: Callable[[], Any]) -> Any:
    key = f"{_base()} {name}"
    hit = _kept.get(key)
    if hit and time.monotonic() < hit[0]:
        return hit[1]
    value = read()
    _kept[key] = (time.monotonic() + KEEP, value)
    return value


def _int(v: Any) -> Optional[int]:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _whole(n: float) -> Any:
    return int(n) if float(n).is_integer() else round(n, 2)


def _money(v: Any) -> Any:
    """A deal's amount in whole units; 0 or none = not entered in amoCRM (null: unknown, not zero)."""
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return _whole(n) if n else None


def _limit(value: Any, default: int, top: int) -> int:
    n = _int(value) if value not in (None, "") else default
    return max(1, min(n if n is not None else default, top))


def _kind(stage: Dict[str, Any]) -> str:
    sid = _int(stage.get("id"))
    return "won" if sid == WON else "lost" if sid == LOST else "unsorted" if _int(stage.get("type")) == 1 else "open"


def _pipelines() -> List[Dict[str, Any]]:
    def read() -> List[Dict[str, Any]]:
        out = []
        for p in (_get("/leads/pipelines").get("_embedded") or {}).get("pipelines") or []:
            stages = sorted((p.get("_embedded") or {}).get("statuses") or [], key=lambda s: _int(s.get("sort")) or 0)
            out.append({"id": _int(p.get("id")), "name": p.get("name") or f"#{p.get('id')}", "is_main": p.get("is_main"),
                        "archived": bool(p.get("is_archive")), "sort": _int(p.get("sort")) or 0,
                        "stages": [{"id": _int(s.get("id")), "name": s.get("name") or f"#{s.get('id')}", "kind": _kind(s)}
                                   for s in stages]})
        return sorted(out, key=lambda p: p["sort"])
    return _kept_or("pipelines", read)


def _users() -> Dict[int, str]:
    def read() -> Dict[int, str]:
        try:
            rows, _ = _pages("/users", {}, "users", pages=4)
        except ApiError as exc:
            if exc.status == 403:                              # only an administrator's token may list the people
                return {}
            raise
        return {_int(u.get("id")): u.get("name") or f"user {u.get('id')}" for u in rows if _int(u.get("id")) is not None}
    return _kept_or("users", read)


def _currency() -> Optional[str]:
    def read() -> Optional[str]:
        try:
            return _get("/account").get("currency") or None
        except ApiError as exc:
            if exc.status == 403:
                return None
            raise
    return _kept_or("currency", read)


def _named(rows: List[Dict[str, Any]], wanted: Any) -> List[Dict[str, Any]]:
    """The rows whose id is `wanted`; else whose name is it (any case); else whose name contains it."""
    w = str(wanted).strip().casefold()
    for fits in (lambda r: str(r["id"]) == w, lambda r: r["name"].casefold() == w, lambda r: w in r["name"].casefold()):
        found = [r for r in rows if fits(r)]
        if found:
            return found
    return []


def _listed(names: List[str]) -> str:
    return ", ".join(names[:30]) + (" …" if len(names) > 30 else "")


def _people(wanted: Any) -> Set[int]:
    if _int(wanted) is not None:
        return {int(wanted)}
    users = _users()
    if not users:
        raise ApiError("amoCRM did not give this token the list of people (an administrator's token can read it): "
                       "ask with the person's id")
    found = _named([{"id": k, "name": v} for k, v in users.items()], wanted)
    if not found:
        raise ApiError(f"amoCRM has nobody called '{wanted}'; people: {_listed(sorted(users.values()))}")
    return {r["id"] for r in found}


# ------------------------------------------------------------------ the questions

def _status(lead: Dict[str, Any]) -> str:
    sid = _int(lead.get("status_id"))
    return "won" if sid == WON else "lost" if sid == LOST else "open"


def _real_deals(date_from, date_to, date_field, status, pipeline, stage, responsible, query, limit) -> Dict[str, Any]:
    status = str(status or "all").lower()
    if status not in ("all", "open", "won", "lost"):
        raise ApiError("status must be one of: all, open, won, lost")
    date_field = str(date_field or ("closed" if status in ("won", "lost") else "created")).lower()
    if date_field not in ("created", "closed"):
        raise ApiError("date_field must be created or closed")
    if date_field == "closed" and status == "open":
        raise ApiError("open deals are not closed yet: ask with date_field created")
    d_from, d_to = _dates(date_from, date_to)
    start, end = _unix(d_from), _unix(d_to, end=True)
    pipes = _pipelines()
    chosen = _named(pipes, pipeline) if pipeline else pipes
    if not chosen:
        raise ApiError(f"amoCRM has no pipeline '{pipeline}'; pipelines: {_listed([p['name'] for p in pipes])}")
    stages: Optional[Set[Tuple[int, int]]] = None
    if stage:
        stages = {(p["id"], s["id"]) for p in chosen for s in _named(p["stages"], stage)}
        if not stages:
            names = sorted({s["name"] for p in chosen for s in p["stages"]})
            raise ApiError(f"amoCRM has no stage '{stage}' there; stages: {_listed(names)}")
    people = _people(responsible) if responsible else None

    field = f"{date_field}_at"
    params: Dict[str, Any] = {f"filter[{field}][from]": start, f"filter[{field}][to]": end, "query": query, "order[id]": "desc"}
    if stages and len(stages) == 1:                            # amoCRM filters one stage of one pipeline at a time
        (pid, sid), = stages
        params.update({"filter[statuses][0][pipeline_id]": pid, "filter[statuses][0][status_id]": sid})
    elif pipeline and len(chosen) == 1 and not stages and status in ("won", "lost"):
        params.update({"filter[statuses][0][pipeline_id]": chosen[0]["id"],
                       "filter[statuses][0][status_id]": WON if status == "won" else LOST})
    elif pipeline and len(chosen) == 1:
        params["filter[pipeline_id][0]"] = chosen[0]["id"]
    for i, uid in enumerate(sorted(people or ())):
        params[f"filter[responsible_user_id][{i}]"] = uid
    raw, complete = _pages("/leads", params, "leads", DEAL_PAGES)

    in_pipes = {p["id"] for p in chosen}
    rows = [d for d in raw if not d.get("is_deleted")              # every filter checked here too: the answer holds even
            and (not pipeline or _int(d.get("pipeline_id")) in in_pipes)       # where amoCRM ignores one
            and (stages is None or (_int(d.get("pipeline_id")), _int(d.get("status_id"))) in stages)
            and (status == "all" or _status(d) == status)
            and (people is None or _int(d.get("responsible_user_id")) in people)
            and start <= (_int(d.get(field)) or -1) <= end]

    users = _users() if rows else {}
    pipe_names = {p["id"]: p["name"] for p in pipes}
    stage_names = {(p["id"], s["id"]): s["name"] for p in pipes for s in p["stages"]}
    order = {(p["id"], s["id"]): (i, j) for i, p in enumerate(pipes) for j, s in enumerate(p["stages"])}

    def who(d: Dict[str, Any]) -> Optional[str]:
        uid = _int(d.get("responsible_user_id"))
        return None if uid is None else users.get(uid) or f"user {uid}"

    totals = {k: {"count": 0, "amount": 0.0} for k in ("won", "lost", "open")}
    by_stage: Dict[Tuple[Any, Any], Dict[str, Any]] = {}
    by_person: Dict[str, Dict[str, Any]] = {}
    for d in rows:
        money, state, key = _money(d.get("price")) or 0, _status(d), (_int(d.get("pipeline_id")), _int(d.get("status_id")))
        totals[state]["count"] += 1
        totals[state]["amount"] += money
        s = by_stage.setdefault(key, {"pipeline": pipe_names.get(key[0]), "stage": stage_names.get(key) or f"#{key[1]}",
                                      "status": state, "count": 0, "amount": 0.0})
        s["count"] += 1
        s["amount"] += money
        p = by_person.setdefault(who(d) or "nobody", {"responsible": who(d) or "nobody", "count": 0, "amount": 0.0,
                                                      "won": 0, "won_amount": 0.0})
        p["count"] += 1
        p["amount"] += money
        if state == "won":
            p["won"] += 1
            p["won_amount"] += money
    listed = sorted(rows, key=lambda d: _int(d.get(field)) or 0, reverse=True)[:_limit(limit, 50, 500)]
    answer = {
        "date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "date_field": date_field, "currency": _currency(),
        "total": len(rows), "amount": _whole(sum(t["amount"] for t in totals.values())),
        "without_amount": sum(1 for d in rows if _money(d.get("price")) is None),
        **{k: {"count": t["count"], "amount": _whole(t["amount"])} for k, t in totals.items()},
        "by_stage": [dict(s, amount=_whole(s["amount"])) for _, s in sorted(by_stage.items(), key=lambda kv: order.get(kv[0], (99, 99)))],
        "by_responsible": [dict(p, amount=_whole(p["amount"]), won_amount=_whole(p["won_amount"]))
                           for p in sorted(by_person.values(), key=lambda p: (-p["amount"], -p["count"]))],
        "deals": [{"id": str(d.get("id")), "name": d.get("name") or f"#{d.get('id')}", "amount": _money(d.get("price")),
                   "pipeline": pipe_names.get(_int(d.get("pipeline_id"))),
                   "stage": stage_names.get((_int(d.get("pipeline_id")), _int(d.get("status_id")))),
                   "status": _status(d), "responsible": who(d), "created": _when(d.get("created_at")),
                   "closed": _when(d.get("closed_at"))} for d in listed],
        "note": "amounts in whole units of the account's currency; a deal with no amount entered has amount null and counts "
                "as 0 in the sums (without_amount says how many); the totals are of every deal found, not only those "
                "listed; won = the stage 'Успешно реализовано' (142), lost = 'Закрыто и не реализовано' (143) (amoCRM)",
    }
    if not complete:
        answer["partial"] = (f"amoCRM has more deals than were read ({DEAL_PAGES * PAGE}): the totals are of those; ask for a "
                             "shorter period, one pipeline or one person")
    return answer


def _real_pipelines(pipeline) -> Dict[str, Any]:
    pipes = _pipelines()
    chosen = _named(pipes, pipeline) if pipeline else [p for p in pipes if not p["archived"]]
    if not chosen:
        raise ApiError(f"amoCRM has no pipeline '{pipeline}'; pipelines: {_listed([p['name'] for p in pipes])}")
    out, uncounted = [], []
    for p in chosen:
        stages: List[Dict[str, Any]] = []
        open_deals: Optional[int] = 0
        open_amount: Optional[float] = 0.0
        for s in p["stages"]:
            deals, amount = None, None
            if s["kind"] in ("unsorted", "open"):                 # won and lost hold every deal ever closed: not counted
                raw, complete = _pages("/leads", {"filter[statuses][0][pipeline_id]": p["id"],
                                                  "filter[statuses][0][status_id]": s["id"]}, "leads", STAGE_PAGES)
                rows = [d for d in raw if not d.get("is_deleted") and _int(d.get("pipeline_id")) == p["id"]
                        and _int(d.get("status_id")) == s["id"]]
                if complete:
                    deals, amount = len(rows), _whole(sum(_money(d.get("price")) or 0 for d in rows))
                else:
                    uncounted.append(f"{p['name']} → {s['name']}")
                open_deals = None if open_deals is None or deals is None else open_deals + deals
                open_amount = None if open_amount is None or amount is None else open_amount + amount
            stages.append({"id": str(s["id"]), "name": s["name"], "kind": s["kind"], "deals": deals, "amount": amount})
        out.append({"id": str(p["id"]), "name": p["name"], "is_main": p["is_main"], "open_deals": open_deals,
                    "open_amount": None if open_amount is None else _whole(open_amount), "stages": stages})
    answer = {"as_of": _stamp(), "currency": _currency(), "pipelines": out,
              "note": "deals and amount = the deals in each stage now; open_deals = its unsorted and open stages together; "
                      "won and lost stages hold every deal ever closed, so they are not counted here: ask deals with status "
                      "won or lost for a period (amoCRM)"}
    if uncounted:
        answer["partial"] = f"more than {STAGE_PAGES * PAGE} deals, not counted: {', '.join(uncounted)}"
    return answer


FIELD_KINDS = {"select": "choice", "radiobutton": "choice", "multiselect": "choices", "text": "text", "textarea": "text",
               "numeric": "number", "price": "number", "date": "date", "date_time": "date", "birthday": "date",
               "checkbox": "yes_no"}
FIELD_PAGES = 10               # 500 fields at most: amoCRM gives 50 a page


def _real_lead_fields(name) -> Dict[str, Any]:
    """The deals' own fields (a lead card's: Yuz turi, Viloyati…) with the answers to pick from in each, in amoCRM's
    order: the fields' definitions only, never a deal's value. amoCRM's own tracking fields (utm_*, Meta Ads ids) are
    not a card's questions and are left out (2026-11-18: a lead form's questions taken from the card)."""
    rows, complete = _pages("/leads/custom_fields", {}, "custom_fields", FIELD_PAGES, size=50)
    wanted = str(name or "").strip().casefold()
    fields = []
    for f in sorted(rows, key=lambda r: (_int(r.get("sort")) or 0, _int(r.get("id")) or 0)):
        kind = FIELD_KINDS.get(str(f.get("type") or ""), "other")
        title = str(f.get("name") or "").strip()
        if f.get("type") == "tracking_data" or f.get("is_deleted") or not title or (wanted and wanted not in title.casefold()):
            continue
        row: Dict[str, Any] = {"id": str(f.get("id")), "name": title, "kind": kind}
        options = [str(e.get("value") or "").strip() for e in sorted(f.get("enums") or [], key=lambda e: _int(e.get("sort")) or 0)]
        if kind in ("choice", "choices"):
            row["options"] = [o for o in options if o]
        fields.append(row)
    if wanted and not fields:
        raise ApiError(f"amoCRM has no deal field '{name}'")
    answer: Dict[str, Any] = {"as_of": _stamp(), "fields": fields,
                              "note": "a lead card's fields with the answers to pick from: for a lead form, copy a field's "
                                      "name and its options exactly, so amoCRM's form matching puts each answer into it"}
    if not complete:
        answer["partial"] = f"more than {FIELD_PAGES * 50} fields: the first {FIELD_PAGES * 50} only"
    return answer

def _phone(contact: Dict[str, Any]) -> Optional[str]:
    for f in contact.get("custom_fields_values") or []:
        if isinstance(f, dict) and f.get("field_code") == "PHONE":
            for v in f.get("values") or []:
                if isinstance(v, dict) and v.get("value"):
                    return str(v["value"])
    return None


def _mask(phone: Optional[str]) -> Optional[str]:
    """+998 90 *** ** 12: enough to tell numbers apart, never enough to call (agents plan, people call)."""
    if not phone:
        return None
    d = re.sub(r"\D", "", phone)
    if len(d) < 7:
        return "***"
    if d.startswith("998") and len(d) == 12:
        head = f"+998 {d[3:5]} "
    elif len(d) == 11 and d[0] in "78":                       # Russia and Kazakhstan; 8 is their domestic prefix
        head = f"+7 {d[1:4]} "
    elif len(d) == 9:                                          # an Uzbek number written without +998
        head = f"{d[:2]} "
    else:
        head = f"+{d[:-7]} " if len(d) > 9 else ""
    return f"{head}*** ** {d[-2:]}"


def _won(ids: List[int]) -> Dict[int, Tuple[float, Optional[int]]]:
    """Of these deals, the won ones: their amount and when they were closed."""
    out: Dict[int, Tuple[float, Optional[int]]] = {}
    for i in range(0, len(ids), 100):                          # 100 ids a request keeps the address short
        params = {f"filter[id][{k}]": lid for k, lid in enumerate(ids[i:i + 100])}
        for d in _pages("/leads", params, "leads", pages=1)[0]:
            if _int(d.get("status_id")) == WON and not d.get("is_deleted") and _int(d.get("id")) is not None:
                out[_int(d.get("id"))] = (_money(d.get("price")) or 0, _int(d.get("closed_at")))
    return out


def _real_list_contacts(query=None, limit=None) -> Dict[str, Any]:
    size = _limit(limit, 50, PAGE)
    raw, complete = _pages("/contacts", {"query": query, "with": "leads", "order[updated_at]": "desc"}, "contacts", 1, size)
    deals_of = {id(c): [i for i in (_int(x.get("id")) for x in (c.get("_embedded") or {}).get("leads") or []
                                    if isinstance(x, dict)) if i is not None] for c in raw}
    ids = sorted({i for found in deals_of.values() for i in found})
    looked = set(ids[:CONTACT_LEADS])
    won = _won(ids[:CONTACT_LEADS])
    contacts = []
    for c in raw:
        mine = deals_of[id(c)]
        sales = [won[i] for i in mine if i in won]
        known = all(i in looked for i in mine)
        closed = [when for _, when in sales if when]
        tags = [t.get("name") for t in (c.get("_embedded") or {}).get("tags") or [] if isinstance(t, dict) and t.get("name")]
        name = c.get("name") or " ".join(x for x in (c.get("first_name"), c.get("last_name")) if x) or f"#{c.get('id')}"
        contacts.append({"id": str(c.get("id")), "name": name, "phone": _mask(_phone(c)), "segment": ", ".join(tags) or None,
                         "last_purchase": (_when(max(closed)) or "")[:10] or None if known and closed else None,
                         "total_spent": _whole(sum(money for money, _ in sales)) if known else None,
                         "deals": len(mine), "won_deals": len(sales) if known else None})
    return {"total": len(raw) if complete else None, "contacts": contacts,
            "note": "phones masked; segment = the contact's tags; total_spent and last_purchase = its won deals (amount "
                    "entered, closing day); query = amoCRM's own search over names, phones and other fields (amoCRM)"}


def _answer(capability: str, tool: str, real: Callable[..., Dict[str, Any]], *args: Any) -> Any:
    if MODE == "mock":
        return contracts.demo(capability, tool)
    missing = _missing()
    if missing:
        return missing
    try:
        return real(*args)
    except ApiError as exc:
        return {"error": str(exc)}


# ------------------------------------------------------------------ tools

def list_contacts(query=None, limit=None):
    """Customers matching a name or a segment, with their last purchase and total spent; phones masked."""
    return _answer("crm", "list_contacts", _real_list_contacts, query, limit)


def deals(date_from=None, date_to=None, date_field=None, status=None, pipeline=None, stage=None, responsible=None,
          query=None, limit=None):
    """Deals created or closed in a date range (default today), with totals overall, won, lost, open, per stage and per
    responsible person."""
    return _answer("crm", "deals", _real_deals, date_from, date_to, date_field, status, pipeline, stage, responsible,
                   query, limit)


def pipelines(pipeline=None):
    """Pipelines and their stages, with the open deals and money in each stage now."""
    return _answer("crm", "pipelines", _real_pipelines, pipeline)


def lead_fields(name=None):
    """The deals' own fields with the answers to pick from in each (names and options only)."""
    return _answer("crm", "lead_fields", _real_lead_fields, name)


# What an agent may read when the questions above do not reach it (agentco/explore.py): amoCRM API v4's read
# endpoints (amocrm.ru/developers), GET only. Deals' stage history is in events; notes and calls in notes and events.
EXPLORE = [
    {"id": "leads", "method": "GET", "path": "/api/v4/leads", "about": "deals: amount (price), stage, pipeline, responsible, dates",
     "params": {"filter[pipeline_id]": "pipeline id", "filter[statuses][0][pipeline_id]": "with filter[statuses][0][status_id]: one stage",
                "filter[created_at][from]": "unix time", "filter[closed_at][from]": "unix time", "filter[responsible_user_id]": "user id",
                "query": "search text", "with": "contacts,loss_reason,source_id", "limit": "≤ 250", "page": "1, 2 …", "order[updated_at]": "asc|desc"}},
    {"id": "lead", "method": "GET", "path": "/api/v4/leads/{id}", "about": "one deal, all its fields",
     "params": {"id": "deal id", "with": "contacts,catalog_elements,loss_reason,source_id"}},
    {"id": "events", "method": "GET", "path": "/api/v4/events",
     "about": "history: stage changes, calls, messages, field changes (who, when, from what to what)",
     "params": {"filter[type]": "lead_status_changed, incoming_call, outgoing_call, incoming_chat_message …",
                "filter[entity]": "lead|contact|company", "filter[entity_id]": "id", "filter[created_at][from]": "unix time",
                "filter[created_by]": "user id", "limit": "≤ 100", "page": "1, 2 …"}},
    {"id": "lead_notes", "method": "GET", "path": "/api/v4/leads/notes", "about": "notes on deals (comments, calls, messages)",
     "params": {"filter[entity_id]": "deal id", "filter[note_type]": "common, call_in, call_out …", "limit": "≤ 250", "page": "1 …"}},
    {"id": "contacts", "method": "GET", "path": "/api/v4/contacts", "about": "contacts",
     "params": {"query": "name or phone", "with": "leads", "limit": "≤ 250", "page": "1 …"}},
    {"id": "contact", "method": "GET", "path": "/api/v4/contacts/{id}", "about": "one contact", "params": {"id": "contact id", "with": "leads"}},
    {"id": "companies", "method": "GET", "path": "/api/v4/companies", "about": "companies (counterparties)",
     "params": {"query": "search text", "with": "leads,contacts", "limit": "≤ 250", "page": "1 …"}},
    {"id": "tasks", "method": "GET", "path": "/api/v4/tasks", "about": "tasks: who, what, by when, done or not",
     "params": {"filter[responsible_user_id]": "user id", "filter[is_completed]": "0|1", "filter[complete_till][from]": "unix time",
                "filter[entity_type]": "leads|contacts|companies", "limit": "≤ 250", "page": "1 …"}},
    {"id": "pipelines", "method": "GET", "path": "/api/v4/leads/pipelines", "about": "pipelines and their stages (ids, names, order)"},
    {"id": "users", "method": "GET", "path": "/api/v4/users", "about": "the account's users (an admin key is needed)",
     "params": {"limit": "≤ 250", "page": "1 …"}},
    {"id": "loss_reasons", "method": "GET", "path": "/api/v4/leads/loss_reasons", "about": "why deals were lost (the reasons list)"},
    {"id": "lead_fields", "method": "GET", "path": "/api/v4/leads/custom_fields", "about": "the deals' own extra fields (names, ids, options)"},
    {"id": "unsorted", "method": "GET", "path": "/api/v4/leads/unsorted", "about": "incoming requests not yet sorted into deals",
     "params": {"limit": "≤ 250", "page": "1 …"}},
    {"id": "catalogs", "method": "GET", "path": "/api/v4/catalogs", "about": "product catalogs (lists)"},
    {"id": "catalog_elements", "method": "GET", "path": "/api/v4/catalogs/{catalog_id}/elements", "about": "the items of one catalog",
     "params": {"catalog_id": "catalog id", "query": "search", "limit": "≤ 250", "page": "1 …"}},
]


def _own(path: str) -> str:
    """An EXPLORE path (the API's own, "/api/v4/leads") under `_base()`, which already ends in /api/v4: until
    2026-11-18 every amoCRM explore asked /api/v4/api/v4/… and got 404."""
    return path[len("/api/v4"):] if path.startswith("/api/v4/") else path


def explore(endpoint=None, params=None):
    """Read what the questions above do not give, from EXPLORE only (agentco/explore.py)."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    try:
        return ex.run("amoCRM", EXPLORE, lambda method, path, query: _get(_own(path), query), endpoint, params, MODE)
    except ApiError as exc:
        return {"error": str(exc)}


TOOLS = {"list_contacts": list_contacts, "deals": deals, "pipelines": pipelines, "lead_fields": lead_fields,
         "explore": explore}


# ------------------------------------------------------------------ the check of the keys no question uses

SELLER_STAGES = ("accepted", "informed", "need", "offer", "thinking")    # agentco/apps/seller/channels.py AMO_STAGES


def probe() -> List[Dict[str, Any]]:
    """`agentco check amocrm --real`: what the crm questions do not prove — the account the token opens, and the AI
    seller's keys for amoCRM's chats (docs/seller-desk.md → amoCRM): the webhook carrying AMOCRM_HOOK_KEY, the contact
    field the answer is written to, the stages it may move a lead to, who gets its tasks. Only reads; never shows a key,
    nor the webhook's address (it carries the key)."""
    if MODE != "real":
        return []
    import hmac
    from urllib.parse import parse_qs
    rows: List[Dict[str, Any]] = []

    def row(key: str, ok: Optional[bool], detail: str) -> None:
        rows.append({"key": key, "ok": ok, "detail": detail})
    try:
        account = _get("/account")
    except ApiError as exc:
        return [{"key": "AMOCRM_TOKEN", "ok": False, "detail": str(exc)}]
    row("AMOCRM_TOKEN", True, f"opens the account «{account.get('name') or account.get('subdomain') or '?'}»")

    hook = os.environ.get("AMOCRM_HOOK_KEY", "").strip()
    if not hook:
        row("AMOCRM_HOOK_KEY", None, "not set: the AI seller does not take amoCRM's chats (needed only for that)")
    elif len(hook) < 16:
        row("AMOCRM_HOOK_KEY", False, "shorter than 16 characters: the webhook refuses every call (make a longer one)")
    else:
        try:
            hooks = (_get("/webhooks").get("_embedded") or {}).get("webhooks") or []
        except ApiError as exc:
            hooks = None
            row("AMOCRM_HOOK_KEY", None, f"the webhooks could not be read ({exc})")
        if hooks is not None:
            ours = []
            for h in hooks:
                parts = urlsplit(str(h.get("destination") or ""))
                if parts.path.rstrip("/").endswith("/webhook/amocrm"):
                    keys = parse_qs(parts.query).get("key") or [""]
                    ours.append((h, parts.hostname or "?", hmac.compare_digest(keys[0], hook)))
            right = [x for x in ours if x[2]]
            if right and not right[0][0].get("disabled"):
                h, host, _ = right[0]
                row("AMOCRM_HOOK_KEY", True, f"amoCRM's webhook to {host}/webhook/amocrm carries it"
                    + (f" ({', '.join(str(s) for s in h.get('settings') or [])})" if h.get("settings") else ""))
            elif right:
                row("AMOCRM_HOOK_KEY", False, f"amoCRM's webhook to {right[0][1]}/webhook/amocrm is switched off")
            elif ours:
                row("AMOCRM_HOOK_KEY", False, f"amoCRM's webhook to {ours[0][1]}/webhook/amocrm carries another key: "
                                             "set its address again with this one")
            else:
                row("AMOCRM_HOOK_KEY", False, "no webhook in amoCRM calls /webhook/amocrm: add it in amoCRM → Settings → "
                                             "Webhooks (the seller's address + /webhook/amocrm?key=…)")

    field = os.environ.get("AMOCRM_ANSWER_FIELD", "").strip()
    if not field:
        row("AMOCRM_ANSWER_FIELD", None, "not set (needed only for the AI seller)")
    elif not field.isdigit():
        row("AMOCRM_ANSWER_FIELD", False, "is not a field's number (its ID)")
    else:
        try:
            f = _get(f"/contacts/custom_fields/{field}")
            kind = str(f.get("type") or "")
            row("AMOCRM_ANSWER_FIELD", kind in ("textarea", "text"),
                f"the contact field «{f.get('name') or field}» ({kind})" + ("" if kind in ("textarea", "text")
                                                                          else ": it must be a text area"))
        except ApiError as exc:
            if exc.status != 404:
                row("AMOCRM_ANSWER_FIELD", False, str(exc))
            else:
                try:
                    _get(f"/leads/custom_fields/{field}")
                    row("AMOCRM_ANSWER_FIELD", False, "it is a lead's field: the answer goes into a contact's field "
                                                      "(writing to a lead in Unsorted accepts the lead)")
                except ApiError:
                    row("AMOCRM_ANSWER_FIELD", False, "no contact field has this ID")

    bot = os.environ.get("AMOCRM_ANSWER_BOT", "").strip()
    if not bot:
        row("AMOCRM_ANSWER_BOT", None, "not set (needed only for the AI seller)")
    elif not bot.isdigit():
        row("AMOCRM_ANSWER_BOT", False, "is not a Salesbot's number (its ID)")
    else:
        row("AMOCRM_ANSWER_BOT", None, "amoCRM's API does not list Salesbots: the first answer the seller sends proves it")

    stages = {s["id"]: (s, p) for p in _pipelines() for s in p["stages"]}
    for name in SELLER_STAGES:
        var = f"AMOCRM_STAGE_{name.upper()}"
        value = os.environ.get(var, "").strip()
        if not value:
            continue
        found = stages.get(_int(value)) if value.isdigit() else None
        if not found:
            row(var, False, "no stage of any pipeline has this ID")
        elif found[0]["kind"] in ("won", "lost"):
            row(var, False, f"«{found[0]['name']}» closes the deal: those stages are staff's")
        else:
            row(var, True, f"«{found[0]['name']}» in «{found[1]['name']}»")

    ids = [x for x in re.split(r"[\s,;]+", os.environ.get("AMOCRM_TASK_USERS", "")) if x]
    if ids:                                                       # the managers who get the seller's tasks in turn
        people = _users()
        wrong = [x for x in ids if not x.isdigit()]
        unknown = [x for x in ids if x.isdigit() and int(x) not in people]
        if wrong:
            row("AMOCRM_TASK_USERS", False, f"«{wrong[0]}» is not a user's number (their ID)")
        elif not people:
            row("AMOCRM_TASK_USERS", None, "only an administrator's token lists the people")
        elif unknown:
            row("AMOCRM_TASK_USERS", False, "no user of this account has the ID " + ", ".join(unknown))
        else:
            row("AMOCRM_TASK_USERS", True, " → ".join(f"«{people[int(x)]}»" for x in ids))
    return rows
