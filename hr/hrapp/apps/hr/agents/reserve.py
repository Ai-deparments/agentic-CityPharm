"""The reserve and the candidates through HR's agent (the owner's words, 2026-11-20: «надо сделать чтобы рекрутер умел
отвечать на такие вопросы как "есть ли у нас в резерве продавец?" и он должен его принести и показать, искать по резюме
и тд, и чтобы через самого агента можно было кого то в кандидаты добавить или в резерв»).

    find              search the reserve and the candidates by the words of a role («продавец» = sotuvchi = seller),
                      skills and the text of the resume, notes and interview answers — any script (Cyrillic or Latin,
                      Uzbek, Russian, English) — and give compact cards: name, wanted position, stage, vacancy,
                      Telegram / phone, a short resume, when added, the cabinet page
    add_to_reserve    a person HR names (name, Telegram and/or phone, position, notes) into the reserve
    add_candidate     the same person straight onto an open vacancy (Applied)
    move_to_vacancy   a reserve person onto an open vacancy (the page's own `cards.assign`)
    update_person     a known person's card corrected (name, position, phone; notes added), e.g. when «add X with
                      @tg» finds @tg already there and HR says it is them

Who may: decided in code by full.access(asker, "recruitment") — the owner, HR's approvers and HR web accounts with the
recruiting page's permission, in a private chat; anybody else, a group, a candidate writing to the bot and a run
nobody asked get the refusal and nothing is read or written. The four writes are the package's `write: true` tools:
the engine runs their dry run first (the checks below, the duplicate check included), keeps the exact call with an
approval and runs it once a person who may decide approves (or at once for someone whose auto_approve covers HR).

Nothing here is invented about a person: what HR typed is kept (cleaned), the rest stays empty. A person's age and sex are
never asked for, kept or searched (docs/hr-recruiting.md).
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import full

LIMIT = 20                      # people per page; `offset` pages through every match (the total is always all of them)

# ------------------------------------------------------------------------------------------------- words
# One spelling, the role dictionary and the question's words live in recruitment/roles.py and candidate_search.py (the
# index the search reads); the names below stay for the callers and tests that use them.
from hrapp.apps.hr.recruitment.candidate_search import STOP, query_terms  # noqa: E402
from hrapp.apps.hr.recruitment.roles import ROLES, canon, group_of, tokens as _tokens, variants  # noqa: E402


def expand(word: str) -> List[str]:
    """What one query word is looked for as (canonical, each at the start of a word): its role group's stems when it
    names a role (продавца → sotuv, savdo, prodav, seller, sales…), else the word and its stem (dizaynerlar → dizayner)."""
    return variants(word)


def role_of(word: str) -> str:
    """The role group a query word names ("" = none)."""
    return group_of(word)


def _starts_word(variant: str, text: str) -> bool:
    return re.search(r"(?<![0-9a-z])" + re.escape(variant), text) is not None


# ------------------------------------------------------------------------------------------------- contacts
_USERNAME = re.compile(r"^[a-z][a-z0-9_]{3,31}$", re.I)


def username_of(value: Any) -> str:
    """«@company_hr», «t.me/company_hr», «https://t.me/company_hr» → «company_hr»; "" when it is not a
    Telegram username."""
    text = str(value or "").strip()
    text = re.sub(r"(?i)^(https?://)?(www\.)?(t\.me|telegram\.me)/", "", text).lstrip("@").strip().strip("/")
    return text if _USERNAME.match(text) else ""


def digits(value: Any) -> str:
    return re.sub(r"\D", "", str(value or ""))


def _same_phone(a: str, b: str) -> bool:
    a, b = digits(a), digits(b)
    return len(a) >= 7 and len(b) >= 7 and a[-9:] == b[-9:]


# ------------------------------------------------------------------------------------------------- the card
def page_of(candidate_id: int, base: str = "") -> str:
    """The candidate's page in HR's cabinet (frontend-hr: /hr/recruitment/card/<id>)."""
    return f"{str(base or '').rstrip('/')}/hr/recruitment/card/{int(candidate_id)}"


def _added(c: Any) -> Optional[str]:
    from hrapp.runtime.clock import local
    card = getattr(c, "card", None) if hasattr(c, "card") else None
    moment = (card.created_at if card is not None and card.created_at else None) or c.created_at
    return local(moment).date().isoformat() if moment else None


def _clean_short(text: Any) -> str:
    """A short field about a person without any clause on age, sex, family, faith, nationality or health (never given:
    docs/hr-recruiting.md)."""
    from hrapp.apps.hr.recruitment.yollash.privacy import without_protected_facts
    return without_protected_facts(str(text or ""), "")


def _clean_long(text: Any) -> str:
    from hrapp.apps.hr.recruitment.yollash.privacy import without_protected_facts
    return without_protected_facts(str(text or ""))


def card_of(c: Any, base: str = "", matched: Iterable[str] = ()) -> Dict[str, Any]:
    """A compact card the agent shows as it is: who, the work they want, where they are, how to reach them, a short
    resume, when they were added and their page."""
    card = getattr(c, "card", None) if hasattr(c, "card") else None
    on_vacancy = c.job_id is not None
    stage = c.stage.name if c.stage_id else None
    if card is not None and card.decision:
        stage = f"{stage} ({card.decision})" if stage else card.decision
    resume = ""
    if card is not None:
        resume = card.summary or ""
    resume = resume or c.cover_letter or (card.skills if card is not None else "")
    username = (card.telegram_username or "") if card is not None else ""
    out = {"ref": f"K-{c.id}", "name": c.full_name or None,
           "wanted_position": (_clean_short(card.headline if card is not None else "")
                               or (c.job.title if on_vacancy else "")) or None,
           "stage": stage if on_vacancy else "reserve", "in_reserve": not on_vacancy,
           "vacancy": c.job.title if on_vacancy else None,
           "found_for_vacancy": (card.vacancy.title if card is not None and card.vacancy_id and not on_vacancy else None),
           "telegram": f"@{username}" if username else None, "phone": c.phone or None,
           "resume_summary": full._cut(_clean_long(resume), 240) or None,
           "skills": full._cut(_clean_short(card.skills), 160) if card is not None and card.skills else None,
           "city": (card.city or None) if card is not None else None,
           "added": _added(c), "page": page_of(c.id, base)}
    if matched:
        out["matched_in"] = sorted(set(matched))
    return out


# ------------------------------------------------------------------------------------------------- search
def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value if value not in (None, "") else default)))
    except (TypeError, ValueError):
        return default


def _pool_ids(pool: str, vacancy: str, stage: str) -> Tuple[Optional[List[int]], Optional[List[int]]]:
    """(the jobs `vacancy` names, the stages `stage` names) — None = no such filter; [] = a filter nothing fits."""
    from hrapp.apps.hr.recruitment.models import Job, RecruitmentStage
    job_ids = stage_ids = None
    if vacancy:
        want = [expand(t) for t in _tokens(vacancy) if t not in STOP][:4]
        job_ids = [j.id for j in Job.objects.only("id", "title")
                   if want and all(any(_starts_word(v, canon(j.title)) for v in vs) for vs in want)]
    if stage:
        stage_ids = list(RecruitmentStage.objects.filter(name__icontains=str(stage)[:40]).values_list("id", flat=True))
    return job_ids, stage_ids


def _in_pool(c: Any, pool: str, job_ids: Optional[List[int]], stage_ids: Optional[List[int]]) -> bool:
    if pool == "reserve" and c.job_id is not None or pool == "vacancy" and c.job_id is None:
        return False
    return (job_ids is None or c.job_id in job_ids) and (stage_ids is None or c.stage_id in stage_ids)


def _positions(pool: str, job_ids: Optional[List[int]], stage_ids: Optional[List[int]]) -> List[Dict[str, Any]]:
    """What the people of the pool want to work as, counted over all of them (the 15 most common)."""
    from django.db.models import Count
    qs = full._cand_qs()
    if pool == "reserve":
        qs = qs.filter(job__isnull=True)
    elif pool == "vacancy":
        qs = qs.filter(job__isnull=False)
    if job_ids is not None:
        qs = qs.filter(job_id__in=job_ids)
    if stage_ids is not None:
        qs = qs.filter(stage_id__in=stage_ids)
    rows = qs.exclude(card__headline="").values("card__headline").annotate(n=Count("id")).order_by("-n")[:15]
    return [{"position": _clean_short(r["card__headline"]) or None, "people": r["n"]} for r in rows]


def find(acc: "full.Access", what: str = "", pool: str = "", vacancy: str = "", stage: str = "", limit: Any = 10,
         base: str = "", offset: Any = 0) -> Dict[str, Any]:
    """The reserve and the candidates matching `what` (a role, skills, words of a resume, a name, @username or phone),
    searched over EVERYONE in the pool through the candidate index (recruitment/candidate_search.py): every word must
    match somewhere — a role word as any of its synonyms — else the best partial matches, marked so. `total` counts
    every match; `limit` (≤ 20) people are shown from `offset`. `pool`: reserve | vacancy | "" (both); «rezerv» in
    `what` means the reserve. `vacancy`: words of its title; `stage`: a stage's name."""
    from hrapp.apps.hr.recruitment import candidate_search as cs
    del acc                                              # read access was checked by the caller; the reserve is HR-wide
    n = _int(limit, 10, 1, LIMIT)
    skip = _int(offset, 0, 0, 100000)
    text = str(what or "").strip()[:200]
    terms, said_reserve = query_terms(text)
    pool = str(pool or "").strip().lower()
    pool = {"rezerv": "reserve", "inbound": "vacancy", "candidates": "vacancy", "all": ""}.get(pool, pool)
    if pool not in ("", "reserve", "vacancy"):
        pool = ""
    if not pool and said_reserve:
        pool = "reserve"
    job_ids, stage_ids = _pool_ids(pool, str(vacancy or "").strip(), str(stage or "").strip())
    where = {"pool": pool or "all", **({"vacancy": vacancy} if vacancy else {}), **({"stage": stage} if stage else {})}
    place = "in the reserve" if pool == "reserve" else "on a vacancy" if pool == "vacancy" else "in the reserve or among the candidates"
    everyone = cs.pool_total(pool, job_ids, stage_ids)
    where["searched"] = everyone

    handle = username_of(text) if text.startswith("@") or "t.me/" in text else ""
    phone = digits(text) if len(digits(text)) >= 7 and not re.search(r"[^\d\s+()\-]", text) else ""
    if handle or phone:                                  # a contact: that person exactly
        hits = [c for c in existing(handle, phone) if _in_pool(c, pool, job_ids, stage_ids)]
        return {**where, "looked_for": text, "total": len(hits),
                "people": [card_of(c, base, ["contact"]) for c in hits[:n]],
                **({} if hits else {"note": f"Nobody with {text} in HR's records{' reserve' if pool == 'reserve' else ''}."})}

    if not terms:                                        # «who is in the reserve?»: how many, what they want, the newest
        qs = full._cand_qs()
        if pool == "reserve":
            qs = qs.filter(job__isnull=True)
        elif pool == "vacancy":
            qs = qs.filter(job__isnull=False)
        if job_ids is not None:
            qs = qs.filter(job_id__in=job_ids)
        if stage_ids is not None:
            qs = qs.filter(stage_id__in=stage_ids)
        rows = list(qs.order_by("-id")[skip:skip + n])
        return {**where, "looked_for": text or None, "total": everyone, "offset": skip, "shown": len(rows),
                "complete": skip + len(rows) >= everyone,
                **({"next_offset": skip + len(rows)} if skip + len(rows) < everyone else {}),
                "by_position": _positions(pool, job_ids, stage_ids),
                "people": [card_of(c, base) for c in rows],
                "note": (f"No words to look for: `total` = all {everyone} people {place}, `by_position` = what all of "
                         "them want to work as (counted over everyone), `people` = the newest. To find a kind of work, "
                         "call again with what=<the role> (it searches everyone); never read the list to judge yourself.")}

    found = cs.search(text, pool=pool, job_ids=job_ids, stage_ids=stage_ids, limit=n, offset=skip)
    words = [t.word for t in found["terms"]]
    by_id = {c.id: c for c in full._cand_qs().filter(id__in=[r["id"] for r in found["rows"] + found["mentions"]])}
    people = []
    for r in found["rows"]:
        c = by_id.get(r["id"])
        if c is not None:
            card = card_of(c, base, r["kinds"])
            if r["why"]:
                card["why"] = {"in": r["why_kind"], "text": full._cut(r["why"], 200)}
            people.append(card)
    total = found["total"]
    out = {**where, "looked_for": text, "words": words,
           "also_as": {t.word: [v for v in t.forms if v != t.word] for t in found["terms"] if len(t.forms) > 1},
           "total": total, "offset": skip, "shown": len(people), "complete": skip + len(people) >= total,
           **({"next_offset": skip + len(people)} if skip + len(people) < total else {}),
           "people": people}
    if found["mentions"]:
        out["also_mentioned"] = {"total": found["mentions_total"], "note": "their resume only mentions the word; another job",
                                 "people": [{"ref": f"K-{c.id}", "name": c.full_name or None,
                                             "wanted_position": _clean_short(getattr(getattr(c, "card", None), "headline", "")) or None,
                                             "matched_in": r["kinds"]}
                                            for r in found["mentions"] for c in [by_id.get(r["id"])] if c is not None]}
    if not total:
        out["note"] = (f"Nobody {place} matches «{text}» (all {everyone} were searched: the wanted position, skills, "
                       "resume, CV, notes, interview answers and their messages, in Uzbek, Russian and English). Say so "
                       "plainly; offer to add someone or to search the job sites (search_links).")
    elif found["tier"] == "partial":
        out["partial"] = True
        out["note"] = (f"All {everyone} {place} were searched; nobody matches every word: these match some of them "
                       "(matched_in). Say that they are close, not exact.")
    else:
        more = (f" {total - skip - len(people)} more: call again with offset={skip + len(people)} to show them."
                if skip + len(people) < total else "")
        out["note"] = (f"All {everyone} {place} were searched: `total` = {total} is every match (never say you could "
                       "not see the others). Name each person shown and show their card (name, position, stage, "
                       f"Telegram/phone, resume, added, page).{more}")
    return out


# ------------------------------------------------------------------------------------------------- writes
def _caller(acc: "full.Access"):
    from hrapp.apps.hr.access import HrCaller
    from hrapp.apps.hr.core.models import Scope
    return HrCaller(user_id=acc.user_id, employee=getattr(acc.caller, "employee", None), scope=Scope.ALL,
                    is_operator=False)


def _lang(lang: Any) -> str:
    return "ru" if str(lang or "") == "ru" else "uz"


def _person(name: Any) -> Tuple[str, str]:
    from hrapp.apps.hr.recruitment.yollash.privacy import clean
    parts = clean(str(name or ""), 120).split()
    if not parts:
        return "", ""
    return parts[0][:80], " ".join(parts[1:])[:80]


def existing(username: str = "", phone: str = "") -> List[Any]:
    """Everyone in HR's records with this Telegram username or phone (the reserve and every vacancy)."""
    from hrapp.apps.hr.recruitment.models import Candidate
    found = []
    if username:
        found += list(full._cand_qs().filter(card__telegram_username__iexact=username))
    if phone and len(digits(phone)) >= 7:
        same = [cid for cid, p in Candidate.objects.exclude(phone="").values_list("id", "phone")[:50000]
                if _same_phone(p, phone)]                 # phones are kept as typed («+998 90 111 22 33»): by digits
        found += [c for c in full._cand_qs().filter(id__in=same) if c not in found]
    return found


def _check_person(name: Any, telegram: Any, phone: Any) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """(a refusal, or None; the cleaned fields)."""
    from hrapp.apps.hr.recruitment.yollash.privacy import clean
    first, last = _person(name)
    username = username_of(telegram)
    phone_text = clean(str(phone or ""), 40)
    fields = {"first": first, "last": last, "username": username, "phone": phone_text}
    if len(first) < 2:
        return {"error": "Give the person's name (first name and surname)."}, fields
    if str(telegram or "").strip() and not username:
        return {"error": f"«{full._cut(telegram, 40)}» is not a Telegram username (letters, digits and _, 5–32, like "
                         "@ali_valiyev)."}, fields
    if phone_text and len(digits(phone_text)) < 7:
        return {"error": "That phone number is too short."}, fields
    if not username and not phone_text:
        return {"error": "Give their Telegram username or phone, so the person can be reached and is not added twice."}, fields
    return None, fields


def _duplicate(fields: Dict[str, Any], base: str) -> Optional[Dict[str, Any]]:
    from hrapp.apps.hr.recruitment.yollash import outreach
    found = existing(fields["username"], fields["phone"])
    if found:
        return {"error": "This person is already in HR's records: nothing was added. Show them the card below.",
                "exists": True, "people": [card_of(c, base) for c in found[:5]]}
    if fields["username"] and outreach.declined(outreach._keys(fields["username"], None)):
        return {"error": "This person asked not to be contacted by the company: they are not kept anywhere, so they "
                         "cannot be added.", "declined": True}
    return None


def _same_names(first: str, last: str, base: str) -> List[Dict[str, Any]]:
    from django.db.models import Q
    if not last:
        return []
    qs = full._cand_qs().filter((Q(first_name__iexact=first) & Q(last_name__iexact=last))
                                | (Q(first_name__iexact=last) & Q(last_name__iexact=first)))
    return [card_of(c, base) for c in qs[:3]]


def _preview_line(lang: str, what: str, fields: Dict[str, Any], position: str, notes: str, job: Any = None) -> str:
    who = " ".join(x for x in (fields["first"], fields["last"]) if x)
    contact = " · ".join(x for x in ((f"@{fields['username']}" if fields["username"] else ""), fields["phone"]) if x)
    if lang == "ru":
        head = {"reserve": "Добавить в резерв", "candidate": f"Добавить кандидатом на вакансию «{getattr(job, 'title', '')}»"}[what]
        parts = [f"{head}: {who}", contact, f"должность: {position}" if position else "", f"заметка: {full._cut(notes, 160)}" if notes else ""]
    else:
        head = {"reserve": "Rezervga qoʻshish", "candidate": f"«{getattr(job, 'title', '')}» vakansiyasiga nomzod qilib qoʻshish"}[what]
        parts = [f"{head}: {who}", contact, f"lavozimi: {position}" if position else "", f"izoh: {full._cut(notes, 160)}" if notes else ""]
    return " · ".join(p for p in parts if p)


def _by(acting_call: Optional[Dict[str, Any]], acc: "full.Access") -> str:
    call = acting_call or {}
    bits = [f"agent:{call['agent']}" if call.get("agent") else "agent"]
    if call.get("approval"):
        bits.append(f"approval #{call['approval']}")
    if call.get("decided_by"):
        bits.append(f"by {str(call['decided_by'])[:40]}")
    elif acc.name:
        bits.append(f"asked by {acc.name[:40]}")
    return "; ".join(bits)


def add_to_reserve(acc: "full.Access", name: Any, telegram: Any = "", phone: Any = "", position: Any = "",
                   notes: Any = "", dry_run: bool = False, lang: Any = "uz", base: str = "",
                   acting_call: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """A person HR names into the reserve (the reserve page's list, the recruiter can write to them when they have a
    Telegram username). The reserve's own code (outreach._reserve_card) keeps them, with the reserve's retention."""
    from django.db import transaction

    from hrapp.apps.hr.recruitment.models import Candidate
    from hrapp.apps.hr.recruitment.yollash import outreach, records
    from hrapp.apps.hr.recruitment.yollash.privacy import clean
    from hrapp.apps.hr.recruitment.yollash_models import Origin
    refusal, fields = _check_person(name, telegram, phone)
    if refusal:
        return refusal
    dup = _duplicate(fields, base)
    if dup:
        return dup
    position_text, notes_text = clean(str(position or ""), 200), clean(str(notes or ""), 2000)
    same = _same_names(fields["first"], fields["last"], base)
    if dry_run:
        out = {"preview": _preview_line(_lang(lang), "reserve", fields, position_text, notes_text)}
        if same:
            out["note"] = "Someone with the same name is in HR's records with other contacts (shown): another person?"
            out["same_name"] = same
        return out
    with transaction.atomic():
        cand = outreach._reserve_card(origin=Origin.TELEGRAM if fields["username"] else Origin.MANUAL, ref="", url="",
                                      first_name=fields["first"], headline=position_text, summary=notes_text,
                                      username=fields["username"], phone=fields["phone"],
                                      language="ru" if _lang(lang) == "ru" else "uz")
        if cand is None:                                  # someone else added them in between, or they said no
            return _duplicate(fields, base) or {"error": "Not added: this person cannot be kept."}
        Candidate.objects.filter(id=cand.id).update(last_name=fields["last"], created_by_id=acc.user_id)
        records.event("reserve.added_by_hr", candidate=cand, detail=_by(acting_call, acc))
    cand = full._cand_qs().get(id=cand.id)
    return {"done": True, "added": card_of(cand, base),
            "message": "Added to the reserve. Show the card; the recruiter can write to them (write_to_candidate)."
                       if fields["username"] else "Added to the reserve. Show the card."}


def vacancy_of(text: Any) -> Tuple[Optional[Any], Optional[Dict[str, Any]]]:
    """(the open vacancy `text` names — its id or words of its title, any script —, or a refusal listing the open ones)."""
    from hrapp.apps.hr.recruitment.models import Job, JobStatus
    open_jobs = list(Job.objects.filter(status=JobStatus.ACTIVE).order_by("title"))
    listed = [{"id": j.id, "title": j.title} for j in open_jobs[:20]]
    raw = str(text or "").strip()
    if not raw:
        return None, {"error": "Say which open vacancy.", "open_vacancies": listed}
    if raw.isdigit():
        job = next((j for j in open_jobs if j.id == int(raw)), None)
        return (job, None) if job else (None, {"error": f"No open vacancy #{raw}.", "open_vacancies": listed})
    want = [expand(t) for t in _tokens(raw) if t not in STOP][:4]
    hits = [j for j in open_jobs if want and all(any(_starts_word(v, canon(j.title)) for v in vs) for vs in want)]
    exact = [j for j in hits if canon(j.title).strip() == canon(raw).strip()]
    hits = exact or hits
    if len(hits) == 1:
        return hits[0], None
    if not hits:
        return None, {"error": f"No open vacancy matches «{full._cut(raw, 60)}».", "open_vacancies": listed}
    return None, {"error": "Several open vacancies match: say which one.", "open_vacancies": [
        {"id": j.id, "title": j.title} for j in hits]}


def add_candidate(acc: "full.Access", name: Any, vacancy: Any, telegram: Any = "", phone: Any = "",
                  position: Any = "", notes: Any = "", dry_run: bool = False, lang: Any = "uz", base: str = "",
                  acting_call: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """A person HR names straight onto an open vacancy (Applied), through the recruitment module's own
    `create_candidate`, with a recruiting card (so the search and the recruiter know them)."""
    from django.db import transaction

    from hrapp.apps.hr.recruitment import services as rs
    from hrapp.apps.hr.recruitment.yollash import records
    from hrapp.apps.hr.recruitment.yollash.privacy import clean
    from hrapp.apps.hr.recruitment.yollash_models import CandidateCard, Origin
    refusal, fields = _check_person(name, telegram, phone)
    if refusal:
        return refusal
    job, why = vacancy_of(vacancy)
    if why:
        return why
    dup = _duplicate(fields, base)
    if dup:
        return dup
    position_text, notes_text = clean(str(position or ""), 200), clean(str(notes or ""), 2000)
    if dry_run:
        out = {"preview": _preview_line(_lang(lang), "candidate", fields, position_text, notes_text, job),
               "pinned": {"vacancy": str(job.id)}}
        same = _same_names(fields["first"], fields["last"], base)
        if same:
            out["note"] = "Someone with the same name is in HR's records with other contacts (shown): another person?"
            out["same_name"] = same
        return out
    with transaction.atomic():
        made = rs.create_candidate(_caller(acc), {"jobId": job.id, "firstName": fields["first"], "lastName": fields["last"],
                                                  "email": "", "phone": fields["phone"], "coverLetter": "",
                                                  "sourceId": None}, detail="HR (agent)")
        cid = int(made["id"]) if str(made.get("id") or "").isdigit() else None
        cand = full._cand_qs().filter(id=cid).first() if cid else None
        if cand is None:                                    # the serializer's id is a key: find the row just made
            cand = full._cand_qs().filter(job=job, first_name=fields["first"], last_name=fields["last"]).order_by("-id").first()
        CandidateCard.objects.create(candidate=cand, origin=Origin.TELEGRAM if fields["username"] else Origin.MANUAL,
                                     language="ru" if _lang(lang) == "ru" else "uz", telegram_username=fields["username"],
                                     headline=position_text or job.title[:200], summary=notes_text)
        records.event("candidate.added_by_hr", candidate=cand, detail=f"job {job.id}; " + _by(acting_call, acc))
    cand = full._cand_qs().get(id=cand.id)
    return {"done": True, "added": card_of(cand, base), "message": f"Added as a candidate on «{job.title}» (Applied). Show the card."}


def move_to_vacancy(acc: "full.Access", who: Any, vacancy: Any, dry_run: bool = False, lang: Any = "uz",
                    base: str = "", acting_call: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """A reserve person onto an open vacancy (Applied): the reserve page's own `cards.assign`."""
    from hrapp.apps.hr.access import HrError
    from hrapp.apps.hr.recruitment.yollash import cards, records
    found = list(full.find_candidates(str(who or ""))[:5]) if str(who or "").strip() else []
    if not found:
        return {"error": f"Nobody in HR's records matches «{full._cut(who, 60)}». Find them first (hr_find_candidates)."}
    if len(found) > 1:
        return {"error": "Several people match: say which one (K-number).", "people": [card_of(c, base) for c in found]}
    c = found[0]
    if c.job_id is not None:
        return {"error": f"{c.full_name} is already on the vacancy «{c.job.title}».", "people": [card_of(c, base)]}
    if getattr(c, "card", None) is None:
        return {"error": "This reserve entry has no recruiting card; put them on a vacancy on the HR page."}
    job, why = vacancy_of(vacancy)
    if why:
        return why
    if dry_run:
        line = (f"Перевести из резерва на вакансию «{job.title}»: {c.full_name} (K-{c.id})" if _lang(lang) == "ru"
                else f"Rezervdan «{job.title}» vakansiyasiga oʻtkazish: {c.full_name} (K-{c.id})")
        return {"preview": line, "pinned": {"who": f"K-{c.id}", "vacancy": str(job.id)}}
    try:
        cards.assign(_caller(acc), c.id, {"jobId": job.id})
    except HrError as exc:
        return {"error": str(exc)}
    records.event("reserve.moved_by_hr", candidate=c, detail=f"job {job.id}; " + _by(acting_call, acc))
    return {"done": True, "moved": card_of(full._cand_qs().get(id=c.id), base),
            "message": f"Moved onto «{job.title}» (Applied). Show the card."}


def update_person(acc: "full.Access", who: Any, name: Any = "", position: Any = "", phone: Any = "", notes: Any = "",
                  dry_run: bool = False, lang: Any = "uz", base: str = "",
                  acting_call: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Correct a known person's card (in the reserve or on a vacancy): their name, wanted position or phone as HR now
    says them, and notes added under what is there (never removed). The Telegram username stays: it is who they are
    (a different one is a different person: hr_add_to_reserve)."""
    from django.db import transaction

    from hrapp.apps.hr.recruitment.models import Candidate
    from hrapp.apps.hr.recruitment.yollash import records
    from hrapp.apps.hr.recruitment.yollash.privacy import clean
    from hrapp.apps.hr.recruitment.yollash_models import CandidateCard
    found = list(full.find_candidates(str(who or ""))[:5]) if str(who or "").strip() else []
    if not found:
        return {"error": f"Nobody in HR's records matches «{full._cut(who, 60)}». Find them first (hr_find_candidates)."}
    if len(found) > 1:
        return {"error": "Several people match: say which one (K-number).", "people": [card_of(c, base) for c in found]}
    c = found[0]
    first, last = _person(name) if str(name or "").strip() else ("", "")
    position_text, notes_text = clean(str(position or ""), 200), clean(str(notes or ""), 1000)
    phone_text = clean(str(phone or ""), 40)
    if str(name or "").strip() and len(first) < 2:
        return {"error": "Give the person's name (first name and surname)."}
    if phone_text and len(digits(phone_text)) < 7:
        return {"error": "That phone number is too short."}
    if phone_text:
        others = [x for x in existing(phone=phone_text) if x.id != c.id]
        if others:
            return {"error": "That phone belongs to someone else in HR's records: nothing was changed.", "exists": True,
                    "people": [card_of(x, base) for x in others[:3]]}
    card = getattr(c, "card", None) if hasattr(c, "card") else None
    changes = []
    if first and (first, last) != (c.first_name, c.last_name):
        changes.append(("name", c.full_name, " ".join(x for x in (first, last) if x)))
    if position_text and position_text != ((card.headline if card is not None else "") or ""):
        changes.append(("position", (card.headline if card is not None else "") or "—", position_text))
    if phone_text and not _same_phone(phone_text, c.phone):
        changes.append(("phone", c.phone or "—", phone_text))
    if notes_text:
        changes.append(("notes", "", notes_text))
    if not changes:
        return {"error": "Nothing to change: give a new name, position, phone or notes.", "people": [card_of(c, base)]}
    if dry_run:
        ru = _lang(lang) == "ru"
        labels = ({"name": "имя", "position": "должность", "phone": "телефон", "notes": "заметка"} if ru
                  else {"name": "ism", "position": "lavozim", "phone": "telefon", "notes": "izoh"})
        parts = [f"{labels[k]}: {old} → {new}" if k != "notes" else f"{labels[k]}: + {full._cut(new, 160)}"
                 for k, old, new in changes]
        head = f"Изменить карточку K-{c.id} ({c.full_name})" if ru else f"K-{c.id} ({c.full_name}) kartasini oʻzgartirish"
        return {"preview": f"{head}: " + " · ".join(parts), "pinned": {"who": f"K-{c.id}"}}
    with transaction.atomic():
        row = Candidate.objects.select_for_update().get(id=c.id)
        fields = []
        if first:
            row.first_name, row.last_name = first, last
            fields += ["first_name", "last_name"]
        if phone_text:
            row.phone = phone_text
            fields.append("phone")
        if fields:
            row.save(update_fields=fields + ["updated_at"])
        if card is not None and (position_text or notes_text):
            summary = card.summary or ""
            if notes_text:
                summary = (summary + "\n" if summary else "") + notes_text
            CandidateCard.objects.filter(id=card.id).update(headline=position_text or card.headline, summary=summary[:2000])
        elif card is None and notes_text:
            Candidate.objects.filter(id=c.id).update(cover_letter=((row.cover_letter + "\n") if row.cover_letter else "")
                                                     + notes_text)
        records.event("candidate.updated_by_hr", candidate=row,
                      detail=", ".join(k for k, _, _ in changes) + "; " + _by(acting_call, acc))
    return {"done": True, "person": card_of(full._cand_qs().get(id=c.id), base), "message": "Changed. Show the card."}
