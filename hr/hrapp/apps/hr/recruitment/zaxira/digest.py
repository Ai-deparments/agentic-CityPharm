"""The daily reserve digest in the HR bot (the owner, 04.12: «каждый день в 18:00 HR получает в боте топ-5 из резерва,
которые подходят … под каждым кнопка «Провести опрос» … только по нажатию HR, никогда сам»).

    the hr-desk package's minute job → `tick`: once a company day, at RecruitingSettings.digest_at (18:00) or later,
      while digest_on — the best `digest_size` (5) reserve people, scored against every enabled «Zaxira uchun» vacancy
      and every open vacancy (score.py), each person once with the vacancy they fit best, nobody offered before
      (`ReserveOffer`; «Keyingisi» comes back after NEXT_DAYS) and nobody below digest_min_score → to every HR person
      who may decide on candidates (taklif.recipients), privately: a short head, then one message per person — who,
      experience, from where, why they fit, the link — with «Soʻrov oʻtkazish», «Keyingisi», «Kerak emas»;
    a press is the package's chat command /zaxira <offer>.<s|k|n> → `press`: the rights checked in code (taklif.rights),
      the first HR person decides, the others are told who did:
      s  «Soʻrov oʻtkazish»: the recruiter writes to them from the company's Telegram account and holds the conversation
         — exactly the path of «unga yoz va suhbat oʻtkaz» (outreach.draft + send_now, agents/full.write_to_candidate);
         the summary comes to HR as for anybody (taklif.py). Only a phone: their Telegram is looked up first (topish.py)
         and `follow_up` writes once it is found (the press stays the HR person's), or tells them it was not;
      k  «Keyingisi»: this person later (NEXT_DAYS), the next best in this message's place;
      n  «Kerak emas»: this person is never offered again, the next best in its place.
Nothing here writes to a candidate without a press; no model reads or scores anything here.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

from django.db import transaction
from django.db.models import Q

from hrapp.runtime.clock import company_now

from ..models import Candidate, Job, JobStatus
from ..yollash import outreach, records, taklif, topish
from ..yollash.privacy import clean
from ..yollash_models import CandidateCard, Decision, Origin
from ..zaxira_models import OfferStatus, ReserveOffer, ReserveProfile
from . import score as S
from .sites import registry

COMMAND = "zaxira"
FRONT = taklif.FRONT
NEXT_DAYS = 14                    # «Keyingisi»: the person may be offered again after this
MAX_A_DAY = 30                    # offers a day, the «Keyingisi» / «Kerak emas» replacements included
ARG = re.compile(r"^(\d{1,9})\.([skn])$")
DONE = (OfferStatus.ASKED, OfferStatus.WAITING, OfferStatus.NO_CONTACT, OfferStatus.NO)

T = {
    "head": {"uz": "Bugungi zaxira: {n} ta mos nomzod ({day}). Har birining ostida — «Soʻrov oʻtkazish»: rekruter unga "
                   "Telegramdan yozadi va suhbatni oʻzi oʻtkazadi. Faqat siz bossangiz.",
             "ru": "Резерв на сегодня: {n} подходящих кандидатов ({day}). Под каждым — «Провести опрос»: рекрутер "
                   "напишет ему в Telegram и сам проведёт беседу. Только если вы нажмёте."},
    "for": {"uz": "«{t}» uchun {s} ball", "ru": "для «{t}»: {s} баллов"},
    "reserve_kind": {"uz": "zaxira uchun", "ru": "для резерва"},
    "exp": {"uz": "{v} yil tajriba", "ru": "опыт {v} г."},
    "noexp": {"uz": "tajribasiz", "ru": "без опыта"},
    "b.ask": {"uz": "✅ Soʻrov oʻtkazish", "ru": "✅ Провести опрос"},
    "b.next": {"uz": "➡️ Keyingisi", "ru": "➡️ Следующий"},
    "b.no": {"uz": "✖️ Kerak emas", "ru": "✖️ Не нужен"},
    "asked": {"uz": "✅ {who}: rekruter unga yozadi va suhbat oʻtkazadi. Natija odatdagidek shu botga keladi.",
              "ru": "✅ {who}: рекрутер напишет и проведёт беседу. Итог придёт в этот бот, как обычно."},
    "waiting": {"uz": "⏳ {who}: Telegrami telefon raqami boʻyicha qidirilyapti. Topilsa — rekruter yozadi, "
                      "topilmasa — sizga aytaman.",
                "ru": "⏳ {who}: ищем его Telegram по номеру телефона. Найдём — рекрутер напишет, нет — я скажу."},
    "no_contact": {"uz": "⚠️ {who}: yozish uchun kontakt yoʻq (sayt kontaktni ochiq koʻrsatmaydi). Rezyumeni oching va "
                         "saytning oʻzida bogʻlaning: {url}",
                   "ru": "⚠️ {who}: нет контакта, чтобы написать (сайт не показывает его открыто). Откройте резюме и "
                         "свяжитесь на самом сайте: {url}"},
    "not_found": {"uz": "⚠️ {who}: Telegram raqam boʻyicha topilmadi — rekruter yoza olmaydi. Telefon: kartada. {card}",
                  "ru": "⚠️ {who}: Telegram по номеру не найден — рекрутер не может написать. Телефон — в карточке. {card}"},
    "blocked": {"uz": "⚠️ {who}: bu odam kompaniyadan xabar olishni istamagan — yozilmaydi.",
                "ru": "⚠️ {who}: этот человек отказался от сообщений компании — писать нельзя."},
    "on_job": {"uz": "{who} allaqachon «{job}» vakansiyasida.", "ru": "{who} уже на вакансии «{job}»."},
    "no": {"uz": "✖️ {who} — kerak emas. Boshqa taklif qilinmaydi.", "ru": "✖️ {who} — не нужен. Больше не предложу."},
    "taken": {"uz": "Bu nomzod boʻyicha {by} allaqachon tanlagan.", "ru": "По этому кандидату уже решил(а) {by}."},
    "none_more": {"uz": "Boshqa mos nomzod hozircha yoʻq.", "ru": "Других подходящих кандидатов пока нет."},
    "gone": {"uz": "Bu nomzod endi rezervda yoʻq.", "ru": "Этого кандидата больше нет в резерве."},
    "list.none": {"uz": "Bugun hali zaxiradan taklif yoʻq.", "ru": "Сегодня предложений из резерва ещё нет."},
    "private": {"uz": "Bu faqat shaxsiy chatda.", "ru": "Только в личном чате."},
    "no.rights": {"uz": "Nomzodlar boʻyicha qaror qilish huquqingiz yoʻq.", "ru": "У вас нет права решать по кандидатам."},
    "stale": {"uz": "Bu tugma eskirgan.", "ru": "Эта кнопка устарела."},
    "resume": {"uz": "Rezyume", "ru": "Резюме"},
    "card": {"uz": "Karta", "ru": "Карточка"},
}


def t(key: str, lang: str, **kw: Any) -> str:
    words = T[key]
    return words.get(lang if lang in words else "uz").format(**kw)


def _lang(person: Optional[Dict[str, Any]], default: str = "uz") -> str:
    lang = taklif.lang_of(person, default)
    return "ru" if lang == "ru" else "uz"


# ------------------------------------------------------------------ who fits

def targets() -> List[Tuple[S.Target, Any]]:
    """The enabled «Zaxira uchun» vacancies and the open ones, as the score reads them (with their rows)."""
    out: List[Tuple[S.Target, Any]] = [(S.of_profile(p), p) for p in ReserveProfile.objects.filter(enabled=True)]
    for job in Job.objects.filter(status=JobStatus.ACTIVE).select_related("office_ref"):
        if (job.title or "").strip():
            out.append((S.of_job(job), job))
    return out


def _excluded(today: date) -> set:
    later = today - timedelta(days=NEXT_DAYS)
    rows = ReserveOffer.objects.filter(Q(status__in=[OfferStatus.OFFERED, *DONE])
                                       | Q(status=OfferStatus.NEXT, day__gt=later))
    return set(rows.values_list("candidate_id", flat=True))


def pool():
    """The reserve as the digest reads it: no vacancy yet, no decision, a card."""
    return (Candidate.objects.filter(job__isnull=True, card__isnull=False)
            .filter(Q(card__decision="") | Q(card__decision__isnull=True))
            .select_related("card").prefetch_related("sightings"))


def best(c: Candidate, ts: List[Tuple[S.Target, Any]]) -> Optional[Tuple[int, List[Dict[str, Any]], S.Target, Any]]:
    facts = getattr(c, "resume_facts", None) if hasattr(c, "resume_facts") else None
    person = S.of_card(c.card, facts)
    top = None
    for target, row in ts:
        got = S.fit(target, person)
        if got is None:
            continue
        if top is None or got[0] > top[0] or (got[0] == top[0] and target.kind == "job" and top[2].kind != "job"):
            top = (got[0], got[1], target, row)
    return top


def pick(n: int, today: date, *, skip: Optional[set] = None, min_score: Optional[int] = None) -> List[Tuple[Candidate, int, List[Dict[str, Any]], S.Target, Any]]:
    """The best `n` reserve people nobody was offered (each with the vacancy they fit best), best first; a newer resume
    first when two are as good."""
    ts = targets()
    if not ts:
        return []
    floor = records.settings().digest_min_score if min_score is None else min_score
    gone = _excluded(today) | set(skip or ())
    found = []
    for c in pool().exclude(id__in=gone).select_related("resume_facts"):
        if c.card.telegram_username or c.card.telegram_user_id:
            if outreach.declined(outreach._keys(c.card.telegram_username, c.card.telegram_user_id)):
                continue
        top = best(c, ts)
        if top is None or top[0] < floor:
            continue
        facts = getattr(c, "resume_facts", None)
        fresh = getattr(facts, "resume_date", None) or c.created_at.date()
        found.append((top[0], fresh, c, top))
    found.sort(key=lambda x: (x[0], x[1], x[2].id), reverse=True)
    return [(c, top[0], top[1], top[2], top[3]) for _, _, c, top in found[:n]]


def offer_of(c: Candidate, s: int, why: List[Dict[str, Any]], target: S.Target, today: date) -> ReserveOffer:
    return ReserveOffer.objects.create(candidate=c, profile_id=target.id if target.kind == "profile" else None,
                                       job_id=target.id if target.kind == "job" else None, target=target.title[:200],
                                       score=s, why=why, day=today)


# ------------------------------------------------------------------ the message

def sites_of(c: Candidate) -> str:
    names = []
    for s in c.sightings.all():
        name = registry.title(s.site)
        if name not in names:
            names.append(name)
    if not names:
        names.append({Origin.HH: "hh.uz", Origin.TELEGRAM: "Telegram", Origin.MANUAL: "HR"}.get(c.card.origin, "—"))
    return ", ".join(names)


def resume_url(c: Candidate) -> str:
    s = c.sightings.all().first() if hasattr(c, "sightings") else None
    url = (s.url if s is not None else "") or (c.card.external_url if hasattr(c, "card") else "")
    return url if str(url).startswith("https://") else ""


def text_of(offer: ReserveOffer, lang: str, base: str = "") -> str:
    """Two lines and the links: who and what they want, experience, where, from which site; for which vacancy, the
    score and why."""
    c = offer.candidate
    card = c.card
    facts = getattr(c, "resume_facts", None) if hasattr(c, "resume_facts") else None
    who = clean(c.full_name, 80) if c.first_name and c.first_name != "Nomzod" else ("Nomzod" if lang != "ru" else "Кандидат")
    bits = [clean(card.headline, 80)] if card.headline else []
    months = getattr(facts, "experience_months", None)
    if months is not None:
        bits.append(t("exp", lang, v=S.years(months)) if months > 0 else t("noexp", lang))
    if card.city:
        bits.append(clean(card.city, 40))
    first = f"{who} — " + ", ".join(bits) + f" ({sites_of(c)})"
    kind = f" ({t('reserve_kind', lang)})" if offer.profile_id else ""
    why = S.why_text(offer.why, lang)
    second = t("for", lang, t=clean(offer.target, 80) + kind, s=offer.score) + (f": {why}" if why else "")
    links = []
    url = resume_url(c)
    if url:
        links.append(f"{t('resume', lang)}: {url}")
    links.append(f"{t('card', lang)}: {taklif.link(c.id, base)}")
    return "\n".join([first, second, *links])[:1500]


def buttons(offer: ReserveOffer, lang: str) -> List[List[Dict[str, str]]]:
    def b(key: str, op: str) -> Dict[str, str]:
        return {"text": t(key, lang)[:64], "command": COMMAND, "arg": f"{offer.id}.{op}"}
    return [[b("b.ask", "s")], [b("b.next", "k"), b("b.no", "n")]]


# ------------------------------------------------------------------ the daily send

def due(now: datetime) -> bool:
    st = records.settings()
    if not st.digest_on:
        return False
    return now.time() >= st.digest_at and st.digest_last_day != now.date()


def tick(tell: Callable[..., bool], api: Any, base: str = "", default_lang: str = "uz",
         now: Optional[datetime] = None) -> int:
    """The minute job: the day's digest once, then the lookups HR's presses wait for (`follow_up`). Returns how many
    messages went."""
    now = now or company_now()
    went = follow_up(tell, api, base, default_lang)
    if not due(now):
        return went
    from ..yollash_models import RecruitingSettings
    with transaction.atomic():
        st = RecruitingSettings.objects.select_for_update().filter(id=records.settings().id).first()
        if st is None or st.digest_last_day == now.date() or not st.digest_on:
            return went
        st.digest_last_day = now.date()
        st.save(update_fields=["digest_last_day", "updated_at"])
        size = max(1, min(10, int(st.digest_size or 5)))
        chosen = pick(size, now.date(), min_score=st.digest_min_score)
        offers = [offer_of(c, s, why, target, now.date()) for c, s, why, target, _ in chosen]
    if not offers:
        records.event("rezerv.digest", detail="nobody new fits")
        return went
    people = taklif.recipients(api)
    for tid, person in people:
        lang = _lang(person, default_lang)
        if not tell(tid, t("head", lang, n=len(offers), day=now.strftime("%d.%m")), None):
            continue
        went += 1
        for offer in offers:
            went += bool(tell(tid, text_of(offer, lang, base), buttons(offer, lang)))
    records.event("rezerv.digest", detail=f"{len(offers)} people · {len(people)} HR person(s)")
    return went


# ------------------------------------------------------------------ the presses

def _say(text: str) -> Dict[str, Any]:
    return {"text": text, "buttons": [], "replace": True}


def today_list(lang: str, base: str) -> Dict[str, Any]:
    """/zaxira typed: today's offers still waiting for a press, one message (the buttons under each are in the
    digest's own messages)."""
    day = company_now().date()
    rows = list(ReserveOffer.objects.filter(day=day, status=OfferStatus.OFFERED).select_related("candidate__card")[:10])
    if not rows:
        return {"text": t("list.none", lang), "buttons": []}
    return {"text": "\n\n".join(text_of(o, lang, base) for o in rows)[:3800],
            "buttons": [[{"text": f"{t('b.ask', lang)} — {clean(o.candidate.full_name, 24)}"[:64], "command": COMMAND,
                          "arg": f"{o.id}.s"}] for o in rows]}


def _who(offer: ReserveOffer) -> str:
    c = offer.candidate
    return clean(c.full_name, 80) if c.first_name and c.first_name != "Nomzod" else f"K-{c.id}"


def press(ctx: Dict[str, Any], base: str = "", default_lang: str = "uz", model: Any = None) -> Dict[str, Any]:
    person, tid = ctx.get("person"), ctx.get("telegram_id")
    lang = _lang(person, ctx.get("lang") or default_lang)
    if ctx.get("chat_kind") != "private":
        return {"text": t("private", lang), "buttons": []}
    acc = taklif.rights(person, tid)
    if acc is None:
        return {"text": t("no.rights", lang), "buttons": []}
    arg = str(ctx.get("arg") or "").strip()
    if not arg:
        return today_list(lang, base)
    m = ARG.match(arg)
    if not m:
        return _say(t("stale", lang))
    offer_id, op = int(m.group(1)), m.group(2)
    name = clean(str((person or {}).get("name") or ctx.get("name") or ""), 60)
    with transaction.atomic():
        offer = (ReserveOffer.objects.select_for_update(of=("self",)).select_related("candidate__card")
                 .filter(id=offer_id).first())
        if offer is None:
            return _say(t("gone", lang))
        if offer.status != OfferStatus.OFFERED:
            return _say(t("taken", lang, by=offer.decided_by or "HR"))
        offer.decided_by, offer.decided_tg, offer.decided_at = name, int(tid), records.now()
        if op == "s":
            offer.status, text = ask(offer, acc, model, lang, base)
            offer.save(update_fields=["status", "decided_by", "decided_tg", "decided_at"])
            records.event("rezerv.asked", candidate=offer.candidate, detail=f"{offer.status} · by {name}"[:200])
            return _say(text)
        offer.status = OfferStatus.NEXT if op == "k" else OfferStatus.NO
        offer.save(update_fields=["status", "decided_by", "decided_tg", "decided_at"])
        records.event("rezerv.next" if op == "k" else "rezerv.not_needed", candidate=offer.candidate, detail=f"by {name}"[:200])
        gone = t("no", lang, who=_who(offer)) if op == "n" else ""
    return _replacement(lang, base, gone)


def _replacement(lang: str, base: str, before: str = "") -> Dict[str, Any]:
    """The next best person in the pressed message's place (today's cap holds)."""
    day = company_now().date()
    if ReserveOffer.objects.filter(day=day).count() >= MAX_A_DAY:
        return _say("\n\n".join(x for x in (before, t("none_more", lang)) if x))
    chosen = pick(1, day)
    if not chosen:
        return _say("\n\n".join(x for x in (before, t("none_more", lang)) if x))
    c, s, why, target, _ = chosen[0]
    offer = offer_of(c, s, why, target, day)
    offer = ReserveOffer.objects.select_related("candidate__card").get(id=offer.id)
    text = text_of(offer, lang, base)
    return {"text": f"{before}\n\n{text}" if before else text, "buttons": buttons(offer, lang), "replace": True}


def ask(offer: ReserveOffer, acc: Any, model: Any, lang: str, base: str = "") -> Tuple[str, str]:
    """«Soʻrov oʻtkazish»: the recruiter's queue, the way «unga yoz va suhbat oʻtkaz» goes (outreach.draft + send_now):
    (the offer's new status, what the HR person reads)."""
    c = Candidate.objects.select_related("card", "job").get(id=offer.candidate_id)
    card = c.card
    who = _who(offer)
    if c.job_id is not None:
        return OfferStatus.ASKED, t("on_job", lang, who=who, job=clean(c.job.title, 80))
    if offer.job_id and not card.vacancy_id and Job.objects.filter(id=offer.job_id, status=JobStatus.ACTIVE).exists():
        CandidateCard.objects.filter(id=card.id).update(vacancy_id=offer.job_id,
                                                        match_reason=clean(S.why_text(offer.why, "uz"), 200))
    if card.telegram_username or card.telegram_user_id:
        return write(offer, acc.user_id, model, lang)
    if topish.telegram_phone(c.phone):
        topish.ask(c, by_user=acc.user_id, why="zaxira")
        return OfferStatus.WAITING, t("waiting", lang, who=who)
    return OfferStatus.NO_CONTACT, t("no_contact", lang, who=who, url=resume_url(c) or taklif.link(c.id, base))


def write(offer: ReserveOffer, user_id: Optional[int], model: Any, lang: str) -> Tuple[str, str]:
    c = Candidate.objects.get(id=offer.candidate_id)
    who = _who(offer)
    try:
        msg = outreach.draft(c, model, by_user=user_id, auto_ok=False)
    except outreach.Refused as exc:
        if exc.code == "waiting":                       # a message to them is already waiting: it goes now
            from ..yollash_models import OutreachMessage, OutreachStatus
            waiting = list(OutreachMessage.objects.filter(candidate=c, status__in=[OutreachStatus.DRAFT,
                                                                                   OutreachStatus.APPROVED])
                           .values_list("id", flat=True))
            outreach.send_now(waiting, user_id, by="zaxira")
            return OfferStatus.ASKED, t("asked", lang, who=who)
        if exc.code == "blocked":
            return OfferStatus.NO_CONTACT, t("blocked", lang, who=who)
        return OfferStatus.NO_CONTACT, t("no_contact", lang, who=who, url=resume_url(c) or "—")
    outreach.send_now([msg.id], user_id, by="zaxira: HR pressed «Soʻrov oʻtkazish»")
    return OfferStatus.ASKED, t("asked", lang, who=who)


def follow_up(tell: Callable[..., bool], api: Any, base: str = "", default_lang: str = "uz") -> int:
    """The presses waiting for a Telegram looked up by the phone: found → the recruiter writes (the press was the HR
    person's); not found → that HR person is told. Returns how many messages went."""
    went = 0
    for offer in ReserveOffer.objects.filter(status=OfferStatus.WAITING).select_related("candidate__card")[:20]:
        c = offer.candidate
        card = c.card
        state = topish.state(c.id)["state"]
        person = api.person_on(FRONT, offer.decided_tg) if offer.decided_tg else None
        lang = _lang(person, default_lang)
        if card.telegram_username or card.telegram_user_id:
            status, text = write(offer, None, None, lang)
        elif state in ("not_found", "skipped", "closed"):
            status, text = OfferStatus.NO_CONTACT, t("not_found", lang, who=_who(offer), card=taklif.link(c.id, base))
        else:
            continue
        if ReserveOffer.objects.filter(id=offer.id, status=OfferStatus.WAITING).update(status=status):
            records.event("rezerv.asked", candidate=c, detail=f"{status} · after the lookup")
            if offer.decided_tg and tell(offer.decided_tg, text, None):
                went += 1
    return went


__all__ = ["COMMAND", "tick", "press", "pick", "due", "text_of", "buttons", "ask", "follow_up", "targets"]
