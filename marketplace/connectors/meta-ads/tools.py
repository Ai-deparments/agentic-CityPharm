"""Meta ads (Instagram and Facebook) through the official Marketing API: https://developers.facebook.com/docs/marketing-api

META_ADS_MODE=mock   a demo ad account with three campaigns ("demo": true); changes are kept in memory for the demo.
META_ADS_MODE=real   the API with META_SYSTEM_USER_TOKEN (a system user of the company's own Business Manager with
                     ads_management, ads_read and business_management), META_AD_ACCOUNT_ID (act_…), and for promoting
                     Instagram posts META_PAGE_ID and META_IG_USER_ID. META_API_VERSION: default v25.0.

Safety is here in code, whatever an agent asks:
- a new campaign is always created PAUSED, with an end date at most ADS_MAX_DAYS (default 90) ahead;
- no daily budget above ADS_MAX_DAILY_BUDGET (default 50, in the ad account's currency);
- nothing is created or switched on while the ad account cannot pay (unsettled, disabled, in a grace period);
- only campaigns of this ad account can be changed;
- every change takes dry_run=True: the engine shows that preview to a person and runs the change only once they approve.
The calls follow the scripts Imir used live (marketing-agent/meta_agent/meta_ads.py). ads_report and create_campaign's
goals (Direct messages, profile visits, engagement, link clicks, reach, video views, a lead form), its ads from a file
(a "dark" ad, never posted to the profile) and its places (a radius around the shop) are ported from the owner's
marketolog team (plugins/shared/ads: report.py, boost.py, creative.py), kept to these rules.
`explore` (agentco/explore.py) reads the Marketing API's other read endpoints (EXPLORE), on this ad account only.
"""

from __future__ import annotations

import base64
import difflib
import hashlib
import json
import os
import random
import subprocess
import tempfile
import re
import threading
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

MODE = os.environ.get("META_ADS_MODE", "mock")
BASE = f"https://graph.facebook.com/{os.environ.get('META_API_VERSION', 'v25.0')}"
STATUS = {1: "ACTIVE", 2: "DISABLED", 3: "UNSETTLED", 7: "PENDING_RISK_REVIEW", 8: "PENDING_SETTLEMENT", 9: "IN_GRACE_PERIOD",
          100: "PENDING_CLOSURE", 101: "CLOSED", 201: "ANY_ACTIVE", 202: "ANY_CLOSED"}
GOALS = {"OUTCOME_TRAFFIC": "traffic", "OUTCOME_ENGAGEMENT": "engagement", "OUTCOME_LEADS": "leads",
         "OUTCOME_AWARENESS": "awareness", "OUTCOME_SALES": "sales", "OUTCOME_APP_PROMOTION": "app"}
RESULT = {"traffic": "link_click", "engagement": "post_engagement", "leads": "lead", "awareness": "reach"}
# People an ad brought: leads (Meta's "lead" counts every lead; the others are its parts, so the largest is taken, never a
# sum), Direct/Messenger conversations started (Meta counts one within 7 days of the click) and 3-second video views.
LEAD_ACTIONS = ("lead", "onsite_conversion.lead_grouped", "offsite_conversion.fb_pixel_lead")
CONVERSATION_ACTION = "onsite_conversion.messaging_conversation_started_7d"
VIDEO_ACTION = "video_view"
BY_OPTIMIZATION = {"CONVERSATIONS": "conversations", "LEAD_GENERATION": "leads", "QUALITY_LEAD": "leads"}
# create_campaign's goals (the marketolog team's boost.py GOALS): how Meta builds each and what one result is
LAUNCH = {
    "link_clicks": {"objective": "OUTCOME_TRAFFIC", "optimization_goal": "LINK_CLICKS", "destination_type": None,
                    "promote_page": False, "cta": {"type": "LEARN_MORE"}},
    "messages": {"objective": "OUTCOME_ENGAGEMENT", "optimization_goal": "CONVERSATIONS",
                 "destination_type": "INSTAGRAM_DIRECT", "promote_page": True,
                 # INSTAGRAM_MESSAGE, not MESSAGE_PAGE: these ads run on Instagram only, and Meta refuses
                 # MESSAGE_PAGE there ("the selected call to action is not supported", seen live 2026-11-16).
                 # Every Direct ad that works in both accounts (21 checked in two accounts) uses INSTAGRAM_MESSAGE.
                 "cta": {"type": "INSTAGRAM_MESSAGE"}},
    "profile_visits": {"objective": "OUTCOME_TRAFFIC", "optimization_goal": "PROFILE_VISIT",
                       "destination_type": "INSTAGRAM_PROFILE", "promote_page": True,
                       "cta": {"type": "VIEW_INSTAGRAM_PROFILE"}},
    "engagement": {"objective": "OUTCOME_ENGAGEMENT", "optimization_goal": "POST_ENGAGEMENT", "destination_type": None,
                   "promote_page": False, "cta": None},
    "reach": {"objective": "OUTCOME_AWARENESS", "optimization_goal": "REACH", "destination_type": None,
              "promote_page": True, "cta": None},
    "video_views": {"objective": "OUTCOME_AWARENESS", "optimization_goal": "THRUPLAY", "destination_type": None,
                    "promote_page": True, "cta": None},
    "lead_form": {"objective": "OUTCOME_LEADS", "optimization_goal": "LEAD_GENERATION", "destination_type": "ON_AD",
                  "promote_page": True, "cta": {"type": "SIGN_UP"}},
}
MEDIA_FOLDERS = ("ads", "videos", "media", "video/inbox")   # where a file for an ad may be, inside the company's folder;
# video/inbox: a video or photo a person sent in a chat, kept for the video studio, that the CMO hands to the
# targetologist for an ad (telegram _hand_to, the owner 2026-11-16)
AD_VIDEO = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
AD_IMAGE = (".jpg", ".jpeg", ".png", ".webp")
# Meta shows no ad on Instagram whose picture, video or video cover is narrower than this (error 2875006, «Медиафайл
# недостаточно широкий», a client's bot 2026-11-26: a 480×854 video made, switched on, then never shown). A file is never
# enlarged here: the person is asked for the original (the owner: «sof holatda, qanday bo'lsa shundayligicha»).
MIN_AD_WIDTH = 500
NOT_SHOWN = ("WITH_ISSUES", "DISAPPROVED")          # an ad Meta keeps from being shown, with its reason in issues_info
# Placements chosen by hand (Meta's own names), so the feed and Explore can be left out: on both tested accounts a
# result there cost about twice what it cost in Reels and Stories. Given none, Meta places the ad itself, as before.
IG_POSITIONS = ("stream", "story", "reels", "explore", "explore_home", "profile_feed", "profile_reels", "ig_search")
FB_POSITIONS = ("feed", "facebook_reels", "story", "video_feeds", "marketplace", "search", "instream_video",
                "right_hand_column", "profile_feed")
IG_ALIASES = {"stories": "story", "lenta": "stream", "feed": "stream", "reel": "reels", "search": "ig_search"}
FB_ALIASES = {"stories": "story", "lenta": "feed", "reels": "facebook_reels", "reel": "facebook_reels"}
INSTAGRAM_ONLY = ("INSTAGRAM_DIRECT", "INSTAGRAM_PROFILE")   # a goal that ends inside Instagram takes no Facebook place
MAX_ADS = 5                                         # how many ads one ad set may be given in one call
LEAD_PERMISSIONS = ("leads_retrieval", "pages_manage_ads")
VIDEO_READY_WAIT = 480
_uploads: Dict[str, Dict[str, Any]] = {}          # file hash → what the ad account already has (this process)
WHOLE_UNITS = {"CLP", "COP", "CRC", "HUF", "ISK", "IDR", "JPY", "KRW", "PYG", "TWD", "VND"}   # Meta takes these without cents


WORDS = {                                # what a person reads (the approval preview, the result), in the company's language
    "launch": {
        "en": "{how} campaign «{name}» — goal: {goal}. It shows {shows}; {spend}{dest}; where: {where}; "
              "audience: {who}; placements: {places}.{fallback}{tail}",
        "uz": "«{name}» kampaniyasini {how} — maqsad: {goal}. Ko'rsatadi: {shows}; {spend}{dest}; qayerda: {where}; "
              "auditoriya: {who}; joylashuv: {places}.{fallback}{tail}",
        "ru": "Создать кампанию «{name}»{how} — цель: {goal}. Показывает {shows}; {spend}{dest}; где: {where}; "
              "аудитория: {who}; плейсменты: {places}.{fallback}{tail}"},
    "spend_until": {"en": "{budget} a day until {end} (at most {total} in all)",
                    "uz": "kuniga {budget}, {end} gacha (jami ko'pi bilan {total})",
                    "ru": "{budget} в день до {end} (всего не больше {total})"},
    "spend_open": {"en": "{budget} a day with no end date: it runs until someone pauses it",
                   "uz": "kuniga {budget}, tugash sanasi yo'q: kimdir to'xtatmaguncha ishlayveradi",
                   "ru": "{budget} в день без даты окончания: работает, пока её не остановят"},
    "ads_in_set": {"en": " ({n} ads in one ad set, so Meta spends on the one that works)",
                   "uz": " ({n} ta reklama bitta to'plamda, Meta ishlaganiga sarflaydi)",
                   "ru": " ({n} объявления в одной группе: Meta тратит на работающее)"},
    "at_places": {"en": "{platform} ({x})", "uz": "{platform} ({x})", "ru": "{platform} ({x})"},
    "how_paused": {"en": "Create a PAUSED", "uz": "PAUSED holatda yaratish", "ru": " на паузе"},
    "how_on": {"en": "Create and switch ON a", "uz": "yaratish va darhol yoqish", "ru": " и сразу включить"},
    "tail_paused": {"en": " Nothing is spent until it is switched on, which is a separate approval.",
                    "uz": " Yoqilmaguncha hech narsa sarflanmaydi — yoqish alohida tasdiq.",
                    "ru": " Пока её не включат, ничего не тратится — включение одобряется отдельно."},
    "tail_on": {"en": " It is switched on as soon as this is approved: it starts spending at once.",
                "uz": " Tasdiqlangan zahoti yoqiladi: sarf darhol boshlanadi.",
                "ru": " Включается сразу после одобрения: расход начинается сразу."},
    "created_on": {"en": "Created campaign «{name}» ({id}) and switched it on: {budget} a day until {end}.",
                   "uz": "«{name}» kampaniyasi ({id}) yaratildi va yoqildi: kuniga {budget}, {end} gacha.",
                   "ru": "Кампания «{name}» ({id}) создана и включена: {budget} в день до {end}."},
    "not_shown": {"en": " But Meta does not show {n} of its {of} ad(s), so nothing runs and nothing is spent: {why}",
                  "uz": " Lekin Meta uning {of} ta reklamasidan {n} tasini ko'rsatmayapti, ya'ni hech kimga chiqmaydi va "
                        "pul sarflanmaydi: {why}",
                  "ru": " Но Meta не показывает {n} из {of} объявлений, поэтому показов и расхода нет: {why}"},
    "set_end": {"en": " Its end date is set to {end}.", "uz": " Tugash sanasi {end} qilib qo'yiladi.",
                "ru": " Дата окончания — {end}."},
    "goal_link_clicks": {"en": "clicks to a link", "uz": "havolaga o'tish", "ru": "переходы по ссылке"},
    "goal_messages": {"en": "Instagram Direct messages (one result = a conversation started)",
                      "uz": "Direct'ga xabar (bitta natija = boshlangan yozishma)",
                      "ru": "сообщения в Instagram Direct (результат = начатая переписка)"},
    "goal_profile_visits": {"en": "Instagram profile visits", "uz": "Instagram profilga tashrif", "ru": "посещения профиля Instagram"},
    "goal_engagement": {"en": "post engagement (likes, comments, saves, shares)", "uz": "post faolligi (layk, izoh, saqlash, ulashish)",
                        "ru": "вовлечённость (лайки, комментарии, сохранения, репосты)"},
    "goal_reach": {"en": "reach (as many people as possible)", "uz": "qamrov (iloji boricha ko'p odam)", "ru": "охват"},
    "goal_video_views": {"en": "video views (ThruPlay)", "uz": "video ko'rishlar (ThruPlay)", "ru": "просмотры видео (ThruPlay)"},
    "goal_lead_form": {"en": "a lead form (name and phone)", "uz": "lid formasi (ism va telefon)", "ru": "лид-форма (имя и телефон)"},
    "shows_post": {"en": "our Instagram post {x}", "uz": "Instagram'dagi postimiz {x}", "ru": "наш пост Instagram {x}"},
    "shows_file": {"en": "the file {x} (an ad only, never posted to the profile)",
                   "uz": "{x} fayli (faqat reklama, profilga joylanmaydi)", "ru": "файл {x} (только реклама, в профиль не публикуется)"},
    "dest": {"en": ", clicks go to {x}", "uz": ", kliklar {x} ga boradi", "ru": ", клики ведут на {x}"},
    "form_asks": {"en": "; the form asks: name, phone{x}", "uz": "; formada: ism, telefon{x}",
                  "ru": "; в форме: имя, телефон{x}"},
    "form_written": {"en": ", «{q}» (written)", "uz": ", «{q}» (yozib javob)", "ru": ", «{q}» (ответ текстом)"},
    "form_choice": {"en": ", «{q}» (one of: {x})", "uz": ", «{q}» (biri tanlanadi: {x})",
                    "ru": ", «{q}» (выбор одного: {x})"},
    "advantage": {"en": "Advantage+ (Meta finds the buyers)", "uz": "Advantage+ (xaridorlarni Meta o'zi topadi)",
                  "ru": "Advantage+ (Meta сама находит покупателей)"},
    "automatic": {"en": "automatic", "uz": "avtomatik", "ru": "автоматически"},
    "around": {"en": "{r:g} km around {lat:.4f}, {lng:.4f}", "uz": "{lat:.4f}, {lng:.4f} atrofida {r:g} km",
               "ru": "{r:g} км вокруг {lat:.4f}, {lng:.4f}"},
    "fallback": {"en": " A lead form cannot run yet ({x}): it is made with the Direct messages goal instead.",
                 "uz": " Lid formasi hozircha ishlamaydi ({x}): o'rniga Direct'ga xabar maqsadida tayyorlanadi.",
                 "ru": " Лид-форма пока недоступна ({x}): вместо неё — цель «сообщения в Direct»."},
    "age": {"en": "age {a}–{b}", "uz": "yosh {a}–{b}", "ru": "возраст {a}–{b}"},
    "male": {"en": "men", "uz": "erkaklar", "ru": "мужчины"},
    "female": {"en": "women", "uz": "ayollar", "ru": "женщины"},
    "interests": {"en": "interests: {x}", "uz": "qiziqishlar: {x}", "ru": "интересы: {x}"},
    "created": {"en": "Created campaign «{name}» ({id}), PAUSED: nothing is spent until it is switched on.",
                "uz": "«{name}» kampaniyasi ({id}) yaratildi, PAUSED: yoqilmaguncha hech narsa sarflanmaydi.",
                "ru": "Кампания «{name}» ({id}) создана на паузе: пока её не включат, ничего не тратится."},
    "activate": {"en": "Switch ON «{name}» ({id}): {budget} a day until {end}, at most {left} more.",
                 "uz": "«{name}» ({id}) ni yoqish: kuniga {budget}, {end} gacha, yana ko'pi bilan {left}.",
                 "ru": "Включить «{name}» ({id}): {budget} в день до {end}, ещё не больше {left}."},
    "activated": {"en": "«{name}» is on: {budget} a day until {end}.", "uz": "«{name}» yoqildi: kuniga {budget}, {end} gacha.",
                  "ru": "«{name}» включена: {budget} в день до {end}."},
    "pause": {"en": "Pause «{name}» ({id}): it stops spending {budget} a day.",
              "uz": "«{name}» ({id}) ni to'xtatish: kuniga {budget} sarf to'xtaydi.",
              "ru": "Поставить «{name}» ({id}) на паузу: расход {budget} в день прекратится."},
    "paused": {"en": "«{name}» is paused.", "uz": "«{name}» to'xtatildi.", "ru": "«{name}» на паузе."},
    "budget": {"en": "Change the daily budget of «{name}» ({id}) from {old} to {new}{each}.{jump}",
               "uz": "«{name}» ({id}) kunlik byudjetini {old} dan {new} ga o'zgartirish{each}.{jump}",
               "ru": "Изменить дневной бюджет «{name}» ({id}) с {old} на {new}{each}.{jump}"},
    "each": {"en": ", {x} for each of {n} ad sets", "uz": ", {n} ta reklama to'plamining har biriga {x}",
             "ru": ", по {x} на каждую из {n} групп объявлений"},
    "jump": {"en": " A rise over 30% at once restarts Meta's learning; consider smaller steps.",
             "uz": " Bir martada 30% dan ortiq oshirish Meta o'rganishini qaytadan boshlaydi; bosqichma-bosqich oshirgan ma'qul.",
             "ru": " Рост больше чем на 30% за раз перезапускает обучение Meta; лучше повышать шагами."},
    "budgeted": {"en": "«{name}» now spends {new} a day.", "uz": "«{name}» endi kuniga {new} sarflaydi.",
                 "ru": "«{name}» теперь тратит {new} в день."},
    "demo": {"en": " (demo)", "uz": " (sinov)", "ru": " (демо)"},
}



def _today() -> date:
    """The company's today (company.yaml `company.timezone`), never the server's or UTC: campaigns start and end on
    the company's days."""
    from agentco.runtime.clock import company_date
    return company_date()

def _stamp() -> str:
    """Now on the company's clock, as a person reads it."""
    from agentco.runtime.clock import company_now
    return company_now().strftime("%Y-%m-%d %H:%M")


def _t(key: str, **kw: Any) -> str:
    lang = os.environ.get("COMPANY_LANGUAGE", "en")
    return WORDS[key][lang if lang in ("uz", "ru", "en") else "en"].format(**kw)


class MetaError(Exception):
    pass


def _limits() -> Tuple[float, int]:
    try:
        cap = float(os.environ.get("ADS_MAX_DAILY_BUDGET") or 50)
    except ValueError:
        cap = 50.0
    try:
        days = int(os.environ.get("ADS_MAX_DAYS") or 90)
    except ValueError:
        days = 90
    return cap, days


def _money(v: Any, cur: str) -> str:
    return f"{float(v or 0):,.2f} {cur}"


def _minor(amount: float, cur: str) -> int:
    return int(round(float(amount) * (1 if cur in WHOLE_UNITS else 100)))


def _major(value: Any, cur: str) -> float:
    try:
        return float(value) / (1 if cur in WHOLE_UNITS else 100)
    except (TypeError, ValueError):
        return 0.0


def _num(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _people(actions: Any) -> Dict[str, int]:
    """Leads, conversations started and video views in an insights row's `actions`."""
    acts = {a.get("action_type"): _num(a.get("value")) for a in actions or [] if isinstance(a, dict)}
    return {"leads": int(max(acts.get(a, 0) for a in LEAD_ACTIONS)), "conversations": int(acts.get(CONVERSATION_ACTION, 0)),
            "video_views": int(acts.get(VIDEO_ACTION, 0))}


def _per(spend: float, n: Any) -> Optional[float]:
    return round(spend / n, 3) if n else None


def _warnings(c: Dict[str, Any]) -> List[str]:
    out = []
    if c.get("frequency", 0) > 3:
        out.append(f"the audience is tired (each person saw it {c['frequency']} times): new creative or a wider audience")
    if c.get("impressions", 0) >= 1000 and c.get("ctr_pct", 0) < 0.8:
        out.append(f"few clicks (CTR {c['ctr_pct']}%): change the creative or the audience")
    if c.get("status") == "ACTIVE" and not c.get("ends"):
        out.append("no end date")
    if c.get("status") == "ACTIVE" and c.get("ends") and c["ends"] <= (_today() + timedelta(days=2)).isoformat():
        out.append(f"ends on {c['ends']}")
    return out


def _bad_end(end_date: Any) -> Optional[str]:
    """Why an end date cannot be a campaign's, or None: every campaign ends, after today, within ADS_MAX_DAYS."""
    _, max_days = _limits()
    try:
        end = datetime.strptime(str(end_date), "%Y-%m-%d").date()
    except ValueError:
        return "end_date is required, as YYYY-MM-DD: every campaign must end"
    if end <= _today():
        return "end_date must be after today"
    if (end - _today()).days > max_days:
        return f"end_date is more than {max_days} days ahead (ADS_MAX_DAYS)"
    return None


def _check_new(name: str, post_id: Any, media: Any, text: Any, goal: str, link: Optional[str], daily_budget: Any,
               end_date: str, age_min: Any, age_max: Any, gender: str, no_end: bool = False) -> Optional[str]:
    """Why a new campaign is refused, or None."""
    cap, _ = _limits()
    if not str(name or "").strip() or len(str(name)) > 100:
        return "give the campaign a name (at most 100 characters)"
    if bool(str(post_id or "").strip()) == bool(str(media or "").strip()):
        if not str(media or "").strip():
            return "post_id: the Instagram post to promote (an id from social:post_stats), or media: a file for an ad"
        return ("give exactly one: post_id (our Instagram post, from social:post_stats) or media (a video or picture "
                "file in the company's ads/ or videos/ folder: an ad only, never posted to the profile)")
    if str(media or "").strip() and not str(text or "").strip():
        return "an ad from a file needs text: the words shown with it (the copywriter's, with the offer and what to do)"
    if goal == "link_clicks" and not str(link or "").startswith("https://"):
        return "link: where clicks should go, a https:// address (the website, the Telegram bot or the Instagram profile)"
    budget = _num(daily_budget)
    if budget <= 0:
        return "daily_budget must be more than 0"
    if budget > cap:
        return f"daily_budget {budget:g} is above the company's limit of {cap:g} a day (ADS_MAX_DAILY_BUDGET)"
    if no_end:                                   # a campaign meant to run on: still paused, still approved
        if str(end_date or "").strip():
            return "give either end_date or no_end, not both"
    else:
        why = _bad_end(end_date)
        if why:
            return why
    if age_min is not None or age_max is not None:
        try:
            lo, hi = int(age_min or 18), int(age_max or 65)
        except (TypeError, ValueError):
            return "ages must be numbers between 13 and 65"
        if not (13 <= lo <= hi <= 65):
            return "ages must be between 13 and 65, age_min ≤ age_max"
    if gender not in ("all", "male", "female"):
        return "gender: all, male or female"
    return None


# ------------------------------------------------------------------ demo account

_demo_state: Dict[str, Any] = {}


def _demo() -> Dict[str, Any]:
    if not _demo_state:
        today = _today()
        _demo_state.update({
            "account": {"name": "Demo ad account", "id": "act_demo", "currency": "USD", "timezone": "Asia/Tashkent",
                        "status": 1, "spent_total": 412.30, "spend_cap": None, "balance_due": 0.0},
            "campaigns": {
                "demo-c1": {"id": "demo-c1", "name": "Kuzgi aksiya — trafik", "status": "ACTIVE", "goal": "traffic",
                            "daily_budget": 10.0, "ends": (today + timedelta(days=9)).isoformat(), "since": today - timedelta(days=12),
                            "ctr": 1.6, "freq": 1.8, "cpm": 2.4},
                "demo-c2": {"id": "demo-c2", "name": "Yangi menyu — reels", "status": "PAUSED", "goal": "traffic",
                            "daily_budget": 5.0, "ends": (today + timedelta(days=20)).isoformat(), "since": today - timedelta(days=30),
                            "ctr": 1.1, "freq": 1.4, "cpm": 2.1, "stopped": today - timedelta(days=18)},
                "demo-c3": {"id": "demo-c3", "name": "Hafta oxiri — keng auditoriya", "status": "ACTIVE", "goal": "traffic",
                            "daily_budget": 15.0, "ends": (today + timedelta(days=2)).isoformat(), "since": today - timedelta(days=16),
                            "ctr": 0.5, "freq": 3.8, "cpm": 3.1}},
            "created": 0})
    return _demo_state


def _demo_stats(c: Dict[str, Any], days: int, cur: str) -> Dict[str, Any]:
    today = _today()
    start = max(c["since"], today - timedelta(days=days))
    end = min(c.get("stopped") or today, today)
    active_days = max((end - start).days, 0) if c.get("stopped") or c["status"] == "ACTIVE" else 0
    rnd = random.Random(c["id"])
    spend = round(c["daily_budget"] * active_days * rnd.uniform(0.92, 1.0), 2)
    impressions = int(spend / c["cpm"] * 1000) if spend else 0
    clicks = int(impressions * c["ctr"] / 100)
    row = {"id": c["id"], "name": c["name"], "status": c["status"], "goal": c["goal"], "daily_budget": c["daily_budget"],
           "ends": c.get("ends"), "spend": spend, "impressions": impressions,
           "reach": int(impressions / c["freq"]) if impressions else 0, "frequency": c["freq"] if impressions else 0,
           "clicks": clicks, "ctr_pct": c["ctr"] if impressions else 0,
           "cpc": round(spend / clicks, 3) if clicks else None, "cpm": c["cpm"] if impressions else None,
           "results": clicks, "result_type": RESULT.get(c["goal"], "result"),
           "cost_per_result": round(spend / clicks, 3) if clicks else None, "currency": cur}
    conversations = int(clicks * rnd.uniform(0.08, 0.16))
    leads = int(conversations * rnd.uniform(0.25, 0.4))
    row.update(leads=leads, conversations=conversations, video_views=int(impressions * rnd.uniform(0.2, 0.35)),
               cost_per_lead=_per(spend, leads), cost_per_conversation=_per(spend, conversations))
    row["warnings"] = _warnings(row)
    return row


def _demo_days(campaigns: List[Dict[str, Any]], days: int) -> List[Dict[str, Any]]:
    """The demo account day by day: each running campaign's day."""
    today = _today()
    out = []
    for n in range(days, -1, -1):
        day = today - timedelta(days=n)
        row = {"day": day.isoformat(), "spend": 0.0, "impressions": 0, "clicks": 0, "leads": 0, "conversations": 0,
               "video_views": 0}
        for c in campaigns:
            running = c["status"] == "ACTIVE" or c.get("stopped")
            if not running or day < c["since"] or day > min(c.get("stopped") or today, today):
                continue
            rnd = random.Random(f"{c['id']}-{day}")
            spend = round(c["daily_budget"] * rnd.uniform(0.85, 1.0), 2)
            impressions = int(spend / c["cpm"] * 1000)
            clicks = int(impressions * c["ctr"] / 100)
            conversations = int(clicks * rnd.uniform(0.08, 0.16))
            row["spend"] = round(row["spend"] + spend, 2)
            row["impressions"] += impressions
            row["clicks"] += clicks
            row["conversations"] += conversations
            row["leads"] += int(conversations * rnd.uniform(0.25, 0.45))
            row["video_views"] += int(impressions * rnd.uniform(0.2, 0.35))
        out.append(row)
    return out


# ------------------------------------------------------------------ the real API

def _missing(*extra: str) -> Optional[Dict[str, Any]]:
    need = [v for v in ("META_SYSTEM_USER_TOKEN", "META_AD_ACCOUNT_ID") + extra if not _env(v)]
    who = f" ({_env('_brand')})" if _env("_brand") else ""
    return {"error": f"Meta ads{who} are not connected yet: {', '.join(need)} missing in .env", "needs": need} if need else None


def _act() -> str:
    a = _env("META_AD_ACCOUNT_ID")
    return a if a.startswith("act_") else f"act_{a}"


def _call(method: str, path: str, _token: Optional[str] = None, **params: Any) -> Dict[str, Any]:
    """One Graph API call (with the system user's token, or `_token`: a page's). Errors carry Meta's message only,
    never the token or the address. A read Meta's servers fail (502, 503, 504, no answer) is asked again twice, after
    1 and 2 seconds; a write is never sent twice."""
    import httpx
    token = _token or _env("META_SYSTEM_USER_TOKEN")
    params = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in params.items() if v is not None}
    params["access_token"] = token
    tries = 3 if method == "GET" else 1
    for attempt in range(tries):
        try:
            r = (httpx.get(f"{BASE}/{path}", params=params, timeout=60) if method == "GET"
                 else httpx.post(f"{BASE}/{path}", data=params, timeout=60))
        except httpx.HTTPError as exc:
            if attempt + 1 < tries:
                time.sleep(attempt + 1)
                continue
            raise MetaError(f"Meta API did not answer ({type(exc).__name__})") from None
        if r.status_code not in (502, 503, 504) or attempt + 1 == tries:
            break
        time.sleep(attempt + 1)
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code >= 400 or (isinstance(body, dict) and body.get("error")):
        err = body.get("error") if isinstance(body, dict) else None
        msg = (err or {}).get("error_user_msg") or (err or {}).get("message") or f"HTTP {r.status_code}"
        raise MetaError(msg.replace(token, "***") if token else msg)
    return body


def _account() -> Dict[str, Any]:
    a = _call("GET", _act(), fields="name,currency,timezone_name,account_status,amount_spent,spend_cap,balance,disable_reason")
    cur = a.get("currency") or "USD"
    return {"name": a.get("name"), "id": _act(), "currency": cur, "timezone": a.get("timezone_name"),
            "status": int(a.get("account_status") or 0), "spent_total": _major(a.get("amount_spent"), cur),
            "spend_cap": _major(a.get("spend_cap"), cur) or None, "balance_due": _major(a.get("balance"), cur)}


def _campaign(cid: str, cur: str) -> Dict[str, Any]:
    """One campaign of THIS ad account, with its budget and end date (from the campaign or its ad sets)."""
    if not re.fullmatch(r"\d{5,25}", str(cid or "")):
        raise MetaError("campaign_id must be the campaign's number (from campaign_stats)")
    c = _call("GET", cid, fields="id,name,status,effective_status,objective,daily_budget,stop_time,account_id")
    if str(c.get("account_id") or "") != _act()[4:]:
        raise MetaError("that campaign is not in this company's ad account")
    adsets = _call("GET", f"{cid}/adsets", fields="id,daily_budget,end_time,status", limit=50).get("data", [])
    ends = sorted(str(x)[:10] for x in [c.get("stop_time")] + [s.get("end_time") for s in adsets] if x)
    per = [_major(s.get("daily_budget"), cur) for s in adsets if s.get("daily_budget")]
    campaign_budget = _major(c.get("daily_budget"), cur) if c.get("daily_budget") else None
    return {"id": c["id"], "name": c.get("name"), "status": c.get("status"), "effective": c.get("effective_status"),
            "goal": GOALS.get(c.get("objective"), str(c.get("objective") or "").lower()),
            "campaign_budget": campaign_budget, "adset_budgets": per, "adsets": [s["id"] for s in adsets],
            "daily_budget": campaign_budget if campaign_budget is not None else sum(per), "ends": ends[-1] if ends else None,
            "stop": str(c.get("stop_time") or "")[:10] or None}


def _end_of_day(day: str, tz_name: Optional[str]) -> int:
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(tz_name or "Asia/Tashkent")
    except Exception:  # noqa: BLE001
        tz = timezone(timedelta(hours=5))
    return int(datetime.strptime(day, "%Y-%m-%d").replace(hour=23, minute=59, tzinfo=tz).timestamp())


# ------------------------------------------------------------------ several brands (META_BRANDS)

# A company with several brands has an ad account (and a Page and an Instagram account) per brand. META_BRANDS (JSON,
# in .env; the company's own data, never in a repository) names them — the same setting the instagram connector reads:
#   {"brand1": {"name": "Brand 1", "ad_account_id": "…", "page_id": "…", "ig_user_id": "1784…"}, …}
# "ads_token" (optional) is the NAME of the .env key holding that brand's token; without it META_SYSTEM_USER_TOKEN.
# Every tool then takes `brand` (its key, name or Instagram username). Without it: ad_account and campaign_stats answer
# for every brand, a change to a campaign finds the brand from the campaign's own ad account, and create_campaign asks.
# Without META_BRANDS the connector is the one ad account of META_AD_ACCOUNT_ID, exactly as before.
_here = threading.local()


def _env(name: str) -> str:
    """A setting of the ad account being used: the brand's while a tool runs for one, else .env's."""
    over = getattr(_here, "over", None)
    if over is not None and name in over:
        return over[name]
    return os.environ.get(name, "")


def _brands() -> Dict[str, Dict[str, str]]:
    raw = os.environ.get("META_BRANDS", "").strip()
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k).strip().lower(): {str(kk): str(vv) for kk, vv in v.items() if vv not in (None, "")}
            for k, v in data.items() if isinstance(v, dict)}


def _ad_brands() -> Dict[str, Dict[str, str]]:
    return {k: b for k, b in _brands().items() if b.get("ad_account_id")}


def _plain(text: Any) -> str:
    return re.sub(r"[\s@_.\-]", "", str(text or "").lower())


def _brand(name: Any) -> Optional[Tuple[str, Dict[str, str]]]:
    want = _plain(name)
    for key, b in _brands().items():
        if want and want in {_plain(key), _plain(b.get("name")), _plain(b.get("instagram"))}:
            return key, b
    return None


def _brand_names() -> List[str]:
    return [b.get("name") or k for k, b in _ad_brands().items()]


def _which_brand() -> Dict[str, Any]:
    names = _brand_names()
    return {"error": f"this company has {len(names)} ad accounts: say which brand (brand=…): {', '.join(names)}",
            "brands": names}


def _account_of(key: str, b: Dict[str, str]) -> Dict[str, str]:
    token_key = b.get("ads_token") or "META_SYSTEM_USER_TOKEN"
    return {"META_AD_ACCOUNT_ID": b.get("ad_account_id", ""), "META_PAGE_ID": b.get("page_id", ""),
            "META_IG_USER_ID": b.get("ig_user_id", ""), "META_SYSTEM_USER_TOKEN": os.environ.get(token_key, ""),
            "_brand": b.get("name") or key}


@contextmanager
def _as(account: Dict[str, str]):
    before = getattr(_here, "over", None)
    _here.over = account
    try:
        yield
    finally:
        _here.over = before


def _campaign_brand(campaign_id: Any) -> Optional[Tuple[str, Dict[str, str]]]:
    """The brand whose ad account a campaign is in (asked from Meta once, with the company's token)."""
    if MODE == "mock":
        return next(iter(_ad_brands().items()), None)
    if not re.fullmatch(r"\d{5,25}", str(campaign_id or "")):
        return None
    try:
        acc = str(_call("GET", str(campaign_id), fields="account_id").get("account_id") or "")
    except MetaError:
        return None
    for key, b in _ad_brands().items():
        if b["ad_account_id"].replace("act_", "") == acc:
            return key, b
    return None


def _branded(fn: Callable[..., Any], every: Optional[Callable[..., Any]] = None,
             by_campaign: bool = False) -> Callable[..., Any]:
    """The tool for one brand's ad account: `brand` picks it, one ad account is always that one; with several and none
    named, a campaign's own account (by_campaign), `every` (all of them), or the agent is told which brands there are."""
    def tool(*args: Any, brand: str = "", **kw: Any) -> Any:
        brands = _ad_brands()
        named = str(brand or "").strip()
        if not _brands() or (not brands and not named):     # no brand has an ad account: the company's one (.env)
            return fn(*args, **kw)
        found: Optional[Tuple[str, Dict[str, str]]] = None
        if named:
            found = _brand(named)
            if not found:
                return {"error": f"no brand «{named}» here: the brands with an ad account are {', '.join(_brand_names())}",
                        "brands": _brand_names()}
            if not found[1].get("ad_account_id"):
                return {"error": f"{found[1].get('name') or found[0]} has no ad account in META_BRANDS",
                        "brands": _brand_names()}
        elif len(brands) == 1:
            found = next(iter(brands.items()))
        elif by_campaign:
            found = _campaign_brand(kw.get("campaign_id") or (args[0] if args else ""))
            if not found:
                return {"error": "this campaign is in none of the company's ad accounts (see campaign_stats)",
                        "brands": _brand_names()}
        elif every:
            return every(fn, args, kw)
        else:
            return _which_brand()
        key, b = found
        with _as(_account_of(key, b)):
            out = fn(*args, **kw)
        return dict(out, brand=b.get("name") or key) if isinstance(out, dict) else out
    tool.__name__, tool.__doc__ = fn.__name__, fn.__doc__
    return tool


def _first_brand(fn: Callable[..., Any], args: Any, kw: Dict[str, Any]) -> Any:
    key, b = next(iter(_ad_brands().items()))
    with _as(_account_of(key, b)):
        return fn(*args, **kw)


def _each(fn: Callable[..., Any], args: Any, kw: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    done, errors = [], []
    for key, b in _ad_brands().items():
        name = b.get("name") or key
        with _as(_account_of(key, b)):
            out = fn(*args, **kw)
        if not isinstance(out, dict) or out.get("error"):
            errors.append({"brand": name, "error": out.get("error") if isinstance(out, dict) else str(out)})
        else:
            done.append(dict(out, brand=name))
    return done, errors


def _every_ad_account(fn: Callable[..., Any], args: Any, kw: Dict[str, Any]) -> Dict[str, Any]:
    """ad_account for every brand's ad account."""
    accounts, errors = _each(fn, args, kw)
    cap, max_days = _limits()
    currencies = sorted({a["currency"] for a in accounts})
    out: Dict[str, Any] = {"currency": currencies[0] if len(currencies) == 1 else ", ".join(currencies) or "-",
                           "status": "; ".join(f"{a['brand']}: {a['status']}" for a in accounts) or "-",
                           "can_spend": any(a.get("can_spend") for a in accounts),
                           "limits": {"max_daily_budget": cap, "max_days": max_days, "per": "campaign, in each account's currency"},
                           "accounts": accounts, "note": "each brand's ad account"}
    if errors:
        out["errors"] = errors
    if accounts and all(a.get("demo") for a in accounts):
        out["demo"] = True
    return out


def _every_campaign(fn: Callable[..., Any], args: Any, kw: Dict[str, Any]) -> Dict[str, Any]:
    """campaign_stats for every brand's ad account: each campaign marked with its brand, totals per brand."""
    done, errors = _each(fn, args, kw)
    rows = [dict(c, brand=d["brand"]) for d in done for c in d.get("campaigns") or []]
    currencies = sorted({d["currency"] for d in done})
    days = done[0]["days"] if done else max(1, min(int(kw.get("days") or 7), 90))
    out = _totals(rows, days, currencies[0] if len(currencies) == 1 else ", ".join(currencies) or "-",
                  demo=bool(done) and all(d.get("demo") for d in done))
    out["brands"] = [{"brand": d["brand"], "currency": d["currency"], **d.get("totals", {})} for d in done]
    waiting = [dict(w, brand=d["brand"]) for d in done for w in d.get("waiting") or []]
    if waiting:
        out["waiting"] = waiting
    problems = [dict(d["account_problem"], brand=d["brand"]) for d in done if d.get("account_problem")]
    if problems:
        out["account_problems"] = problems
    if any("by_day" in d for d in done):               # each day added up over the accounts
        merged: Dict[str, Dict[str, Any]] = {}
        for d in done:
            for r in d.get("by_day") or []:
                m = merged.setdefault(r["day"], {"day": r["day"], "spend": 0.0, "impressions": 0, "clicks": 0, "leads": 0,
                                                 "conversations": 0, "video_views": 0})
                for k in ("impressions", "clicks", "leads", "conversations", "video_views"):
                    m[k] += r.get(k) or 0
                m["spend"] = round(m["spend"] + (r.get("spend") or 0), 2)
        out["by_day"] = [merged[k] for k in sorted(merged)]
        if len(currencies) > 1:
            for r in out["by_day"]:
                r.pop("spend", None)
    if len(currencies) > 1:
        for k in ("spend", "cost_per_lead", "cost_per_conversation"):
            out["totals"].pop(k, None)                 # never add up two currencies
    if errors:
        out["errors"] = errors
    return out

# ------------------------------------------------------------------ tools

def ad_account() -> Dict[str, Any]:
    cap, max_days = _limits()
    if MODE == "mock":
        a = dict(_demo()["account"])
        demo = True
    else:
        if _missing():
            return _missing()  # type: ignore[return-value]
        try:
            a, demo = _account(), False
        except MetaError as exc:
            return {"error": str(exc)}
    out = dict(a, status=STATUS.get(a["status"], str(a["status"])), can_spend=a["status"] == 1,
               limits={"max_daily_budget": cap, "max_days": max_days, "currency": a["currency"]})
    return dict(out, demo=True, source="Meta ads (demo data)") if demo else dict(out, source="Meta Marketing API")


# The changes people were asked to approve, from the company's approvals (the engine binds the database): campaign_stats
# shows each campaign's, waiting or done, so an agent never answers «#33 hali tasdiqlanganmi, bilmayman» about a pause
# approved and made 25 minutes before (the owner, 2026-11-18: «o'chirilgan yoki o'chirilmaganini biladigan qilgin»).
STORE: Any = None
CHANGES = {"ads:pause_campaign": "pause", "ads:activate_campaign": "activate", "ads:set_daily_budget": "budget",
           "ads:create_campaign": "create"}
CHANGE_DAYS = 3
# What became of an approval of a change, as an agent says it (approvals.status → here): approved and made (done),
# approved but not made — Meta refused, e.g. the ad account UNSETTLED (failed; seen 2026-11-18)…
CHANGE_STATUS = {"pending": "waiting", "approved": "running", "running": "running", "done": "done", "failed": "failed",
                 "rejected": "rejected", "expired": "expired", "interrupted": "interrupted"}


def bind(store, company_dir=None) -> None:
    """The engine's call (runtime/connectors.py): the company's database, for the approvals of changes."""
    global STORE
    STORE = store


def _changes(names: Dict[str, str]) -> Tuple[Dict[str, List[Dict[str, Any]]], List[Dict[str, Any]]]:
    """This account's changes asked for in the last CHANGE_DAYS days, newest first: by campaign id (a pause, an
    activation, a budget; a new campaign by its name, `names` = name → id) and this brand's new campaigns still
    waiting. Each: the approval's number, the change, what became of it (CHANGE_STATUS: waiting, done, failed —
    approved but Meta did not make it —, rejected…), when (decided, else asked), on the company's clock. Nothing when
    the database is not bound or cannot be read."""
    if STORE is None:
        return {}, []
    from agentco.apps.operations.models import Approval
    from agentco.runtime.clock import local
    since = time.time() - CHANGE_DAYS * 86400
    try:
        with STORE.using():
            rows = [dict(r, status=CHANGE_STATUS.get(str(r.get("status")), str(r.get("status"))),
                         at=r.get("decided_ts") or r.get("ts"))
                    for r in STORE.manager(Approval).calls(list(CHANGES), since)]
    except Exception:  # noqa: BLE001 — Meta's numbers still go out without this note
        return {}, []
    brand = _plain(_env("_brand"))
    by_campaign: Dict[str, List[Dict[str, Any]]] = {}
    waiting: List[Dict[str, Any]] = []
    for r in sorted(rows, key=lambda x: -int(x["id"])):
        try:
            call = json.loads(r.get("payload") or "{}") or {}
        except ValueError:
            continue
        args, change = call.get("args") or {}, CHANGES.get(str(call.get("tool") or ""))
        if not change:
            continue
        at = r.get("at")
        item: Dict[str, Any] = {"approval": int(r["id"]), "change": change, "status": r["status"],
                                "when": local(datetime.fromtimestamp(float(at), timezone.utc)).strftime("%Y-%m-%d %H:%M")
                                if at else None}
        if change == "budget":
            item["daily_budget"] = args.get("daily_budget")
        if r["status"] == "failed":
            item["note"] = "approved, but Meta did not make it: the campaign is as Meta says in `status`"
        cid = str(args.get("campaign_id") or "").strip() or names.get(str(args.get("name") or "").strip(), "")
        if cid:
            by_campaign.setdefault(cid, []).append(item)
        elif change == "create" and r["status"] == "waiting" and (not brand or _plain(args.get("brand")) in ("", brand)):
            waiting.append(dict(item, name=args.get("name")))
    return by_campaign, waiting


def campaign_stats(days: int = 7, by_day: bool = False) -> Dict[str, Any]:
    days = max(1, min(int(days or 7), 90))
    if MODE == "mock":
        d = _demo()
        cur = d["account"]["currency"]
        rows = [_demo_stats(c, days, cur) for c in d["campaigns"].values()]
        out = _totals(rows, days, cur, demo=True)
        return dict(out, by_day=_demo_days(list(d["campaigns"].values()), days)) if by_day else out
    if _missing():
        return _missing()  # type: ignore[return-value]
    try:
        acc = _account()
        cur = acc["currency"]
        act = _act()
        camps = _call("GET", f"{act}/campaigns", fields="id,name,status,objective,daily_budget,stop_time", limit=100).get("data", [])
        adsets = _call("GET", f"{act}/adsets", fields="campaign_id,daily_budget,end_time,optimization_goal",
                       limit=200).get("data", [])
        until = _today()
        span = {"since": (until - timedelta(days=days)).isoformat(), "until": until.isoformat()}
        ins = _call("GET", f"{act}/insights", level="campaign", limit=200,
                    fields="campaign_id,spend,impressions,reach,frequency,clicks,ctr,cpc,cpm,actions",
                    time_range=span).get("data", [])
        daily = _call("GET", f"{act}/insights", level="account", time_increment=1, limit=100,
                      fields="spend,impressions,clicks,actions", time_range=span).get("data", []) if by_day else None
    except MetaError as exc:
        return {"error": str(exc)}
    stopped = _stopped_ads()
    by_id = {i.get("campaign_id"): i for i in ins}
    rows = []
    leading: List[str] = []                           # running lead campaigns: their form is read below
    for c in camps:
        mine = [s for s in adsets if s.get("campaign_id") == c["id"]]
        ends = sorted(str(x)[:10] for x in [c.get("stop_time")] + [s.get("end_time") for s in mine] if x)
        budget = _major(c.get("daily_budget"), cur) if c.get("daily_budget") else sum(_major(s.get("daily_budget"), cur) for s in mine)
        i = by_id.get(c["id"], {})
        goal = GOALS.get(c.get("objective"), str(c.get("objective") or "").lower())
        kind = RESULT.get(goal)
        acts = {a.get("action_type"): _num(a.get("value")) for a in i.get("actions") or []}
        people = _people(i.get("actions"))
        optimized = next((BY_OPTIMIZATION[s["optimization_goal"]] for s in mine
                          if s.get("optimization_goal") in BY_OPTIMIZATION), None)
        if optimized or kind == "lead":                 # a messages or leads campaign is judged by the people it brought
            kind = optimized or "leads"
            results = people[kind]
        else:
            results = int(acts.get(kind, 0)) if kind else 0
        spend = _num(i.get("spend"))
        row = {"id": c["id"], "name": c.get("name"), "status": c.get("status"), "goal": goal, "daily_budget": round(budget, 2),
               "ends": ends[-1] if ends else None, "spend": spend, "impressions": int(_num(i.get("impressions"))),
               "reach": int(_num(i.get("reach"))), "frequency": round(_num(i.get("frequency")), 2),
               "clicks": int(_num(i.get("clicks"))), "ctr_pct": round(_num(i.get("ctr")), 2),
               "cpc": round(_num(i.get("cpc")), 3) or None, "cpm": round(_num(i.get("cpm")), 2) or None, "results": results,
               "result_type": kind or "result", "cost_per_result": round(spend / results, 3) if results else None, "currency": cur,
               **people, "cost_per_lead": _per(spend, people["leads"]),
               "cost_per_conversation": _per(spend, people["conversations"])}
        row["warnings"] = _warnings(row)
        off = [{k: v for k, v in {"ad": a["id"], "name": a.get("name"), "status": a.get("effective_status"),
                                  "why": _issues(a)}.items() if v}
               for a in stopped.values() if a.get("campaign_id") == c["id"]]
        if off:                                   # ACTIVE above, yet Meta shows none of these (2026-11-26)
            row["ads_not_shown"] = off
            row["warnings"].append(f"{len(off)} of its ads not shown by Meta (ads_not_shown says why): ACTIVE is not "
                                   "what runs")
        rows.append(row)
        if any(s.get("optimization_goal") == "LEAD_GENERATION" for s in mine) and (c.get("status") == "ACTIVE" or spend):
            leading.append(str(c["id"]))
    forms = _campaign_forms(leading)
    for row in rows:
        if forms.get(str(row["id"])):
            row["lead_form"] = forms[str(row["id"])]
    changes, waiting = _changes({str(c.get("name") or "").strip(): str(c["id"]) for c in camps})
    for row in rows:
        if changes.get(str(row["id"])):
            row["changes"] = changes[str(row["id"])]
    out = _totals(rows, days, cur, demo=False)
    if waiting:
        out["waiting"] = waiting
    if acc["status"] != 1:                        # UNSETTLED with a balance due (seen 2026-11-18), DISABLED…
        out["account_problem"] = {
            "status": STATUS.get(acc["status"], str(acc["status"])), "balance_due": acc.get("balance_due"),
            "can_spend": False,
            "note": "Meta makes no change in this ad account (a pause or an activation approved fails) and delivers "
                    "none of its ads until its state is settled in Ads Manager (an unpaid balance paid): a campaign "
                    "still says ACTIVE"}
    if daily is not None:
        out["by_day"] = [{"day": str(r.get("date_start"))[:10], "spend": round(_num(r.get("spend")), 2),
                          "impressions": int(_num(r.get("impressions"))), "clicks": int(_num(r.get("clicks"))),
                          **_people(r.get("actions"))} for r in daily if r.get("date_start")]
    return out


def _totals(rows: List[Dict[str, Any]], days: int, cur: str, demo: bool) -> Dict[str, Any]:
    spend = round(sum(r["spend"] for r in rows), 2)
    leads = sum(r.get("leads") or 0 for r in rows)
    conversations = sum(r.get("conversations") or 0 for r in rows)
    out = {"days": days, "currency": cur, "campaigns": rows,
           "totals": {"spend": spend, "impressions": sum(r["impressions"] for r in rows), "clicks": sum(r["clicks"] for r in rows),
                      "results": sum(r["results"] for r in rows), "active": sum(1 for r in rows if r["status"] == "ACTIVE"),
                      "leads": leads, "conversations": conversations,
                      "video_views": sum(r.get("video_views") or 0 for r in rows),
                      "cost_per_lead": _per(spend, leads), "cost_per_conversation": _per(spend, conversations)}}
    return dict(out, demo=True, source="Meta ads (demo data)") if demo else dict(out, source="Meta Marketing API")


def find_targeting(query: str, kind: str = "interest") -> Dict[str, Any]:
    """Interests, cities or regions (viloyat) for create_campaign, with Meta's own names: a city is only a whole city
    (Meta takes no district or village among cities)."""
    query, kind = str(query or "").strip(), str(kind or "interest").lower()
    if not query or kind not in ("interest", "city", "region"):
        return {"error": "give a query, and kind interest, city or region"}
    if MODE == "mock":
        rnd = random.Random(query.lower())
        if kind in ("city", "region"):
            results = [{"key": f"demo-{kind}-{rnd.randint(1000, 9999)}", "name": query.title(), "country": "UZ",
                        **({"region": "Demo region"} if kind == "city" else {})}]
        else:
            results = [{"id": f"demo-{rnd.randint(10**5, 10**6)}", "name": f"{query.title()}{suffix}",
                        "audience": f"{rnd.randint(1, 9)}–{rnd.randint(10, 40)} mln"} for suffix in ("", " (food and drink)", " lovers")]
        return {"kind": kind, "query": query, "results": results, "demo": True}
    if _missing():
        return _missing()  # type: ignore[return-value]
    try:
        if kind in ("city", "region"):
            data = _call("GET", "search", type="adgeolocation", q=query, location_types=[kind], locale="en_US",
                         limit=10).get("data", [])
            results = [{"key": d.get("key"), "name": d.get("name"), "country": d.get("country_code"),
                        **({"region": d.get("region")} if kind == "city" else {})}
                       for d in data if d.get("type", kind) == kind]
        else:
            data = _call("GET", "search", type="adinterest", q=query, limit=10).get("data", [])
            results = [{"id": d.get("id"), "name": d.get("name"),
                        "audience": f"{d.get('audience_size_lower_bound', '?')}–{d.get('audience_size_upper_bound', '?')}"}
                       for d in data]
    except MetaError as exc:
        return {"error": str(exc)}
    return {"kind": kind, "query": query, "results": results}


def _items(value: Any) -> List[str]:
    """One thing, several in a list, or several written in one line: always a list, empty entries dropped. A list that
    arrives as its JSON text ('["reels", "story"]': the model's tool call through the subscription) is read as the list,
    never cut into pieces or letters (2026-11-14: campaign ids went to Meta as «[», «1», «2»…)."""
    if value is None:
        return []
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            parsed = json.loads(value)
        except ValueError:
            parsed = None
        if isinstance(parsed, list):
            value = parsed
    raw = list(value) if isinstance(value, (list, tuple)) else str(value).split(",")
    return [str(x).strip() for x in raw if str(x).strip()]


def _positions(instagram: Any, facebook: Any, destination: Optional[str]) -> Tuple[List[str], List[str], Optional[str]]:
    """The placements asked for by hand (Instagram, Facebook), or why they cannot be: Meta's own names, our aliases
    (stories, lenta, reels) accepted. Nothing asked → both empty, and Meta places the ad as it always did."""
    out = []
    for asked, allowed, aliases, what in ((instagram, IG_POSITIONS, IG_ALIASES, "instagram_positions"),
                                          (facebook, FB_POSITIONS, FB_ALIASES, "facebook_positions")):
        picked: List[str] = []
        for item in _items(asked):
            one = aliases.get(item.lower(), item.lower())
            if one not in allowed:
                return [], [], f"{what}: {item} is not a placement; Meta's are " + ", ".join(allowed)
            if one not in picked:
                picked.append(one)
        out.append(picked)
    if out[1] and destination in INSTAGRAM_ONLY:
        return [], [], "this goal ends inside Instagram, so it takes no facebook_positions"
    return out[0], out[1], None


def _media_id(value: str) -> str:
    """The numeric id of our own post: a number stays, a share code (DfZkVQZAw4c) or an Instagram link is looked up
    among the account's posts. The targetologist is given links, Meta takes ids, and nobody should convert by hand."""
    raw = str(value or "").strip()
    if re.fullmatch(r"\d{5,}", raw):
        return raw
    found = re.search(r"instagram\.com/(?:reels?|p|tv)/([A-Za-z0-9_-]{5,})", raw)
    code = found.group(1) if found else raw.strip("/")
    if not re.fullmatch(r"[A-Za-z0-9_-]{5,30}", code):
        raise MetaError(f"post_id «{raw}»: the post's id (social:post_stats) or its Instagram link")
    after, seen = "", 0
    while seen < 600:
        params: Dict[str, Any] = {"fields": "id,permalink", "limit": 100}
        if after:
            params["after"] = after
        page = _call("GET", f"{_env('META_IG_USER_ID')}/media", **params)
        rows = page.get("data") or []
        for item in rows:
            seen += 1
            if f"/{code}/" in (item.get("permalink") or ""):
                return str(item["id"])
        after = ((page.get("paging") or {}).get("cursors") or {}).get("after") or ""
        if not after or not rows:
            break
    raise MetaError(f"post «{code}» is not among this account's last {seen} posts: it may belong to another brand; "
                    "social:post_stats gives the id")


def _media_file(name: str) -> Path:
    """A file for an ad, by its name, in the company's ads/, videos/, media/ or video/inbox/ folder (nothing outside
    it)."""
    base = Path(os.environ.get("COMPANY_DIR") or ".").resolve()
    clean = Path(str(name or "").strip()).name
    for folder in MEDIA_FOLDERS:
        path = (base / folder / clean).resolve()
        if path.parent == (base / folder).resolve() and path.is_file():
            if path.suffix.lower() not in AD_VIDEO + AD_IMAGE:
                raise MetaError(f"{clean}: an ad needs a video (mp4, mov) or a picture (jpg, png)")
            return path
    raise MetaError(f"there is no {clean} in the company's ads/, videos/, media/ or video/inbox/ folder")


# A place in a person's words, as letters to compare with Meta's name for it: Uzbek Latin, Russian and Meta's English
# spellings of one place agree (Buxoro, Бухара, Bukhara → bukhara; Farg'ona, Fergana → close enough).
REGION_WORD = re.compile(r"(?i)\b(viloyat\w*|vil\.|region\w*|oblast\w*|област\w*|вилоят\w*|respublika\w*|республик\w*)")
CITY_WORD = re.compile(r"(?i)\b(shahr\w*|shahar|city|город\w*|gorod\w*|г\.)")
CYRILLIC = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "zh", "з": "z", "и": "i",
            "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
            "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "",
            "э": "e", "ю": "yu", "я": "ya", "ў": "o", "қ": "q", "ғ": "g", "ҳ": "h"}
# Uzbek names of regions Meta's search does not find as written (Qoraqalpog'iston: nothing; Karakalpakstan: found).
REGION_EN = {"qoraqalpogiston": "Karakalpakstan", "xorazm": "Khorezm", "qashqadaryo": "Kashkadarya",
             "surxondaryo": "Surkhandarya", "jizzax": "Jizzakh", "navoiy": "Navoi", "samarqand": "Samarkand",
             "toshkent": "Tashkent", "fargona": "Fergana", "buxoro": "Bukhara", "andijon": "Andijan"}
_GEO: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}


def _plain(name: str) -> str:
    text = "".join(CYRILLIC.get(ch, ch) for ch in str(name or "").lower())
    text = CITY_WORD.sub(" ", REGION_WORD.sub(" ", text))
    return re.sub(r"[^a-z]", "", text).replace("x", "kh").replace("q", "k").replace("o", "a")


def _same_place(asked: str, found: str) -> bool:
    a, b = _plain(asked), _plain(str(found or "").split(",")[0])   # «Gulistan, Sirdaryo, Uzbekistan»: its own name
    return bool(a and b) and (a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.75)


def _geo_hits(query: str, kind: str, countries: List[str]) -> List[Dict[str, Any]]:
    """Meta's places of one kind (city or region) found for a name, in the countries, with their English names; kept for
    the process, so the run after an approval targets the very places its preview named. A `subcity` (a district, a
    village inside a city) is never one: Meta refuses it among cities («City targeting isn't supported in the country
    you selected», seen 2026-11-16)."""
    key = (kind, query.strip().lower())
    if key not in _GEO:
        if len(_GEO) > 500:
            _GEO.clear()
        _GEO[key] = _call("GET", "search", type="adgeolocation", q=query, location_types=[kind], locale="en_US",
                          limit=10).get("data", [])
    return [h for h in _GEO[key] if h.get("country_code") in countries and h.get("type", kind) == kind]


def _region_names(region: str) -> List[str]:
    """What to ask Meta's search for a region: as written, without «viloyati», then its English name."""
    bare = REGION_WORD.sub(" ", region).strip(" ,.-")
    out: List[str] = []
    for query in (region, bare, REGION_EN.get(re.sub(r"[^a-z]", "", bare.lower()), "")):
        if query and query not in out:
            out.append(query)
    return out


def _named(asked: str, hit: Dict[str, Any]) -> str:
    """A place as the approver reads it: the name given, and Meta's place it became (with its region, for a city)."""
    meta = ", ".join(x for x in (hit.get("name"), hit.get("region") if hit.get("type", "city") == "city" else "") if x)
    return f"{asked} (Meta: {meta})" if meta and meta.lower() != asked.lower() else asked


def _place(latitude: Any, longitude: Any, radius_km: Any, cities: List[str], countries: List[str],
           resolve: bool, regions: Optional[List[str]] = None) -> Tuple[Dict[str, Any], str]:
    """Where the ad is shown — a point (the shop) with a 1–80 km radius, cities (+ 17–80 km), regions (viloyat) or
    countries — and the words for it. Names are looked up on Meta (resolve) in the countries: a city only as a city of
    that name (Meta's nearest other city is never taken for it: «Toshkent viloyati» once became Angren, «Sirdaryo»
    Gulistan), a region as a region; each is said with Meta's own name, so the approver reads the real place."""
    regions = regions or []
    if latitude is not None or longitude is not None:
        try:
            lat, lng, r = float(latitude), float(longitude), float(radius_km or 5)
        except (TypeError, ValueError):
            raise MetaError("latitude and longitude must both be numbers (the shop's point), radius_km 1–80") from None
        if not (-90 <= lat <= 90 and -180 <= lng <= 180 and 1 <= r <= 80):
            raise MetaError("latitude -90..90, longitude -180..180, radius_km 1–80 (Meta's limits around a point)")
        return ({"custom_locations": [{"latitude": lat, "longitude": lng, "radius": r, "distance_unit": "kilometer"}]},
                _t("around", lat=lat, lng=lng, r=r))
    radius = None
    if radius_km:
        try:
            radius = int(float(radius_km))
        except (TypeError, ValueError):
            radius = 0
        if not 17 <= radius <= 80:
            raise MetaError("radius_km around a city is 17–80 (Meta's limits); for a smaller circle give the shop's "
                            "latitude and longitude")
    if not cities and not regions:
        return {"countries": countries}, ", ".join(countries)
    for city in cities:
        if REGION_WORD.search(city):
            raise MetaError(f"«{city}» is a region (viloyat), not a city: give it in regions")
    km = f" +{radius} km" if radius and cities else ""
    geo: Dict[str, Any] = {}
    if not resolve:
        if cities:
            geo["cities"] = [{"key": f"demo-{c}"} for c in cities]
        if regions:
            geo["regions"] = [{"key": f"demo-{r}"} for r in regions]
        return geo, ", ".join(cities + regions) + km
    said: List[str] = []
    chosen: List[Dict[str, Any]] = []                     # Meta's city for each name, to check against the regions
    for city in cities:
        hits = _geo_hits(city, "city", countries)
        same = [h for h in hits if _same_place(city, h.get("name", ""))]
        if not same:
            seen = ", ".join(dict.fromkeys(str(h.get("name")) for h in hits[:4]))
            raise MetaError(f"Meta has no city called «{city}» in {', '.join(countries)}"
                            + (f" (it found only {seen})" if seen else "") + ": a region (viloyat) goes in regions, "
                            "a smaller place is a point (latitude, longitude, radius_km); find_targeting gives Meta's names")
        key: Dict[str, Any] = {"key": same[0]["key"]}
        if radius:
            key.update(radius=radius, distance_unit="kilometer")
        geo.setdefault("cities", []).append(key)
        said.append(_named(city, same[0]))
        chosen.append(same[0])
    for region in regions:
        hits = []
        for query in _region_names(region):
            hits = _geo_hits(query, "region", countries)
            if hits:
                break
        if not hits:
            raise MetaError(f"Meta has no region called «{region}» in {', '.join(countries)}: find_targeting "
                            "kind=region gives Meta's names (e.g. Karakalpakstan)")
        hit = next((h for h in hits if _same_place(region, h.get("name", ""))), hits[0])
        geo.setdefault("regions", []).append({"key": hit["key"]})
        said.append(_named(region, hit))
        for city, one in zip(cities, chosen):           # Meta: «Remove a conflicting location to continue»
            if (str(one.get("region_id") or "") == str(hit["key"])
                    or _same_place(str(one.get("region") or ""), hit.get("name", ""))):
                raise MetaError(f"«{city}» is inside «{region}» (both given): Meta takes one of them, the city or "
                                "the whole region")
    return geo, ", ".join(said) + km


def _upload_image(act: str, data: bytes) -> str:
    res = _call("POST", f"{act}/adimages", bytes=base64.b64encode(data).decode())
    first = next(iter((res.get("images") or {}).values()), {})
    if not first.get("hash"):
        raise MetaError("Meta gave no image hash for the picture")
    return first["hash"]


def _media_size(path: Path) -> Optional[Tuple[int, int]]:
    """(width, height) a picture or video is shown at (a phone video's rotation turns it), read here with ffprobe;
    None when it cannot be told (no ffprobe, an unreadable file): then nothing is refused for it."""
    import shutil
    probe = shutil.which("ffprobe")
    if not probe:
        return None
    try:
        done = subprocess.run([probe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                               "stream=width,height:stream_tags=rotate:stream_side_data=rotation", "-of", "json",
                               str(path)], capture_output=True, text=True, timeout=60)
        stream = (json.loads(done.stdout or "{}").get("streams") or [{}])[0]
        width, height = int(stream.get("width") or 0), int(stream.get("height") or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if not width or not height:
        return None
    turns = [str((stream.get("tags") or {}).get("rotate") or "")]
    turns += [str(s.get("rotation") or "") for s in stream.get("side_data_list") or [] if isinstance(s, dict)]
    if any(t.lstrip("-") in ("90", "270") for t in turns):
        width, height = height, width
    return width, height


def _too_narrow(paths: List[Path]) -> Optional[Dict[str, Any]]:
    """The first file Meta would not show on Instagram for its width, said before anything is made or approved."""
    for path in paths:
        size = _media_size(path)
        if size and size[0] < MIN_AD_WIDTH:
            return {"error": f"{path.name} is {size[0]}×{size[1]} px: Meta shows no ad on Instagram whose picture or "
                             f"video is narrower than {MIN_AD_WIDTH} px (it makes the ad, then never shows it). Ask the "
                             f"person for the original file, in Telegram sent as a file (📎 → File) so Telegram does not "
                             f"make it smaller; the file is never enlarged here.",
                    "too_narrow": {"file": path.name, "width": size[0], "height": size[1], "min_width": MIN_AD_WIDTH}}
    return None


def _issues(obj: Dict[str, Any]) -> List[str]:
    """Meta's own reasons an object is not shown (issues_info), in Meta's words."""
    out = []
    for i in obj.get("issues_info") or []:
        if isinstance(i, dict):
            said = str(i.get("error_message") or i.get("error_summary") or "").strip()
            if said:
                out.append(said[:400])
    return out


def _not_shown(ad_ids: List[str]) -> List[Dict[str, Any]]:
    """The ads just switched on that Meta keeps from being shown, with its reasons: read once, right after."""
    found = []
    for ad in ad_ids:
        try:
            got = _call("GET", ad, fields="effective_status,issues_info")
        except MetaError:
            continue
        why = _issues(got)
        if got.get("effective_status") in NOT_SHOWN or why:
            found.append({"ad": ad, "status": got.get("effective_status"), "why": why})
    return found


def _frame(video: Path) -> bytes:
    """A frame from the first second of a video, as JPEG: its cover in the ad."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "cover.jpg"
        for at in ("1", "0"):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", at, "-i", str(video), "-frames:v", "1",
                            "-q:v", "2", str(out)], capture_output=True, timeout=120)
            if out.is_file() and out.stat().st_size:
                return out.read_bytes()
    raise MetaError(f"no frame could be taken from {video.name}: is it a real video?")


def _picture_bytes(path: Path) -> bytes:
    if path.suffix.lower() in (".jpg", ".jpeg", ".png"):
        return path.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:                 # webp and others: one JPEG frame
        out = Path(tmp) / "image.jpg"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-frames:v", "1", "-q:v", "2", str(out)],
                       capture_output=True, timeout=120)
        if not out.is_file():
            raise MetaError(f"{path.name} could not be read as a picture")
        return out.read_bytes()


def _upload_video(act: str, path: Path) -> str:
    """Meta's resumable upload to graph-video (start, the chunks it asks for, finish): the video's id."""
    import httpx
    url = f"https://graph-video.facebook.com/{os.environ.get('META_API_VERSION', 'v25.0')}/{act}/advideos"
    token = _env("META_SYSTEM_USER_TOKEN")

    def post(fields: Dict[str, Any], chunk: Optional[bytes] = None) -> Dict[str, Any]:
        try:
            r = httpx.post(url, data={**fields, "access_token": token},
                           files={"video_file_chunk": ("chunk", chunk, "application/octet-stream")} if chunk is not None else None,
                           timeout=300)
            body = r.json() if r.content else {}
        except (httpx.HTTPError, ValueError) as exc:
            raise MetaError(f"the video upload failed ({type(exc).__name__})") from None
        if r.status_code >= 400 or body.get("error"):
            raise MetaError(str((body.get("error") or {}).get("message") or f"HTTP {r.status_code}").replace(token, "***"))
        return body
    size = path.stat().st_size
    start = post({"upload_phase": "start", "file_size": size})
    session, video_id = start["upload_session_id"], start["video_id"]
    lo, hi = int(start["start_offset"]), int(start["end_offset"])
    with path.open("rb") as f:
        while lo < hi:
            f.seek(lo)
            got = post({"upload_phase": "transfer", "upload_session_id": session, "start_offset": lo}, f.read(hi - lo))
            lo, hi = int(got["start_offset"]), int(got["end_offset"])
    post({"upload_phase": "finish", "upload_session_id": session, "title": path.stem[:60]})
    return str(video_id)


def _ad_media(act: str, path: Path) -> Dict[str, Any]:
    """A file uploaded to the ad account (once per content, this process): {"kind", "video_id"?, "image_hash"}."""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    key = f"{act}:{digest}"
    known = _uploads.get(key)
    if path.suffix.lower() in AD_IMAGE:
        if not known:
            known = _uploads[key] = {"kind": "image", "image_hash": _upload_image(act, _picture_bytes(path))}
        return known
    if not known:
        known = _uploads[key] = {"kind": "video", "video_id": _upload_video(act, path),
                                 "image_hash": _upload_image(act, _frame(path))}
    deadline = time.time() + VIDEO_READY_WAIT
    while True:                                                  # Meta processes a video before an ad can use it
        state = (_call("GET", known["video_id"], fields="status").get("status") or {}).get("video_status")
        if state == "ready":
            return known
        if state == "error":
            raise MetaError("Meta could not process the video")
        if time.time() > deadline:
            raise MetaError("Meta is still processing the video: ask for the same campaign again in a few minutes "
                            "(the upload is kept)")
        time.sleep(10)


def _page_token(page: str) -> str:
    token = _call("GET", page, fields="access_token").get("access_token")
    if not token:
        raise MetaError("the Facebook page gave no access token: the system user needs the page assigned")
    return token


LIMITED = re.compile(r"\(#(4|17|32|613|80001|80002|80004)\)|request limit|rate limit|too many calls", re.I)


def _limited(said: Any) -> bool:
    """Meta refused only for its call limit (an app, a user or an ad account over its calls of the hour): not known."""
    return bool(LIMITED.search(str(said or "")))


def _validated(path: str, fields: Callable[[], Dict[str, Any]]) -> Dict[str, Any]:
    """Meta's own check of one new object (execution_options validate_only: Meta checks it and creates nothing; an id
    it should ever hand back is deleted at once): ok true, false with Meta's words, or null with `limited` when only
    Meta's call limit of the hour stopped it."""
    try:
        said = _call("POST", path, **fields(), execution_options=["validate_only"])
    except MetaError as exc:
        limited = _limited(exc)
        return {"ok": None if limited else False, "error": str(exc)[:300], **({"limited": True} if limited else {})}
    if said.get("id"):
        try:
            _call("POST", str(said["id"]), status="DELETED")
        except MetaError:
            pass
    return {"ok": bool(said.get("success", True))}


def _lead_access() -> Tuple[bool, str]:
    """Whether a lead form can be made: a privacy page for it, the token's lead permissions, and the page's one-time
    acceptance of Meta's Lead Ads terms."""
    if not os.environ.get("META_LEADFORM_PRIVACY_URL", "").strip():
        return False, "META_LEADFORM_PRIVACY_URL is not set (Meta requires a privacy policy link on the form)"
    try:
        granted = {x.get("permission") for x in _call("GET", "me/permissions").get("data") or [] if x.get("status") == "granted"}
    except MetaError as exc:
        return False, f"the token's permissions could not be read ({exc})"
    missing = [x for x in LEAD_PERMISSIONS if x not in granted]
    if missing:
        return False, "the Meta token lacks " + ", ".join(missing)
    page = _env("META_PAGE_ID")
    try:
        accepted = _call("GET", page, _token=_page_token(page), fields="leadgen_tos_accepted").get("leadgen_tos_accepted")
    except MetaError as exc:
        return False, f"the page's Lead Ads terms could not be checked ({exc})"
    if not accepted:
        return False, (f"the Facebook page has not accepted Meta's Lead Ads terms: a page admin opens "
                       f"https://www.facebook.com/ads/leadgen/tos?page_id={page} once and taps Accept")
    return True, ""


FORM_QUESTIONS = 5                  # a form's own questions after the name and phone, at most
FORM_OPTIONS = 10                   # answers to choose from in one question, at most
FORM_TEXT = 80                      # characters of a question or of an answer to choose, at most


def _form_questions(one: Any, many: Any) -> Tuple[List[Dict[str, Any]], str]:
    """A lead form's own questions after the name and phone, or why they cannot be: `form_question` (one written
    answer, as before), then each of `form_questions` — {question, options}: with options a choice of one answer from
    the list (Meta's multiple choice, shown as a list to pick from), without them a short written answer. The
    Marketing API's leadgen_forms documents `options` on a CUSTOM question and nothing for several answers ticked or a
    placeholder (2026-11-18: «combobox, checkbox, placeholder» asked; Ads Manager's «Allow multiple responses» is set
    there by hand). The questions may be a lead card's own fields (crm:lead_fields), their options copied. A list that
    arrives as its JSON text is read as the list."""
    many = [] if many is None else many
    if isinstance(many, str):
        text = many.strip()
        try:
            many = json.loads(text) if text else []
        except ValueError:
            return [], "form_questions must be a list of {question, options}"
    if isinstance(many, dict):
        many = [many]
    if not isinstance(many, (list, tuple)):
        return [], "form_questions must be a list of {question, options}"
    out: List[Dict[str, Any]] = []
    for item in ([one] if str(one or "").strip() else []) + list(many):
        item = {"question": item} if isinstance(item, str) else item
        if not isinstance(item, dict):
            return [], "form_questions must be a list of {question, options}"
        question = str(item.get("question") or item.get("label") or "").strip()
        if not question:
            return [], "every form question needs its words (question)"
        options: List[str] = []
        for o in _items(item.get("options")):
            if o.lower() not in [x.lower() for x in options]:
                options.append(o)
        if len(question) > FORM_TEXT or any(len(o) > FORM_TEXT for o in options):
            return [], f"a form question and each of its answers are at most {FORM_TEXT} characters"
        if len(options) == 1:
            return [], f"«{question}»: a choice needs at least 2 answers (none = a written answer)"
        if len(options) > FORM_OPTIONS:
            return [], f"«{question}»: at most {FORM_OPTIONS} answers to choose from"
        if question.lower() in [q["question"].lower() for q in out]:
            return [], f"«{question}» is asked twice"
        out.append({"question": question, "options": options})
    if len(out) > FORM_QUESTIONS:
        return [], f"at most {FORM_QUESTIONS} questions of the form's own after the name and phone"
    return out, ""


def _form_key(text: str, taken: List[str], fallback: str) -> str:
    """A question's or an answer's key on Meta: its words in plain letters ("yuz_turi"), never one already taken."""
    key = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40] or fallback
    return key if key not in taken else f"{key}_{len(taken) + 1}"


def _lead_form(page: str, name: str, asked: List[Dict[str, Any]], profile_url: str) -> str:
    """A new instant form on the page: full name, phone, then the form's own questions (`_form_questions`): a choice
    of one answer from a list, or a short written answer."""
    questions: List[Dict[str, Any]] = [{"type": "FULL_NAME"}, {"type": "PHONE"}]
    keys: List[str] = []
    for i, q in enumerate(asked, 1):
        key = _form_key(q["question"], keys, f"q{i}")
        keys.append(key)
        question: Dict[str, Any] = {"type": "CUSTOM", "key": key, "label": q["question"]}
        if q["options"]:
            taken: List[str] = []
            for j, o in enumerate(q["options"], 1):
                taken.append(_form_key(o, taken, f"{key}_{j}"))
            question["options"] = [{"key": k, "value": o} for k, o in zip(taken, q["options"])]
        questions.append(question)
    privacy = os.environ["META_LEADFORM_PRIVACY_URL"].strip()
    return _call("POST", f"{page}/leadgen_forms", _token=_page_token(page), name=name[:100], questions=questions,
                 privacy_policy={"url": privacy, "link_text": "Privacy policy"},
                 follow_up_action_url=profile_url or privacy)["id"]


# The people who filled the page's instant forms (lead ads): the seller desk's Leads take them (agentco/apps/seller/forms.py).
FORM_PAGES = 20                     # pages of 100 entries read per form in one go at most
FORM_FIELDS = "id,created_time,form_id,ad_id,ad_name,campaign_name,is_organic,platform,field_data"
FORM_LIST = "id,name,questions"         # each form with its own words for its keys (`_form_words`)
AD_LINK_FIELDS = ("account_id,name,campaign{name},preview_shareable_link,"
                  "creative{instagram_permalink_url,body,title,effective_instagram_media_id}")
AD_LOOKUPS = 100                    # ads whose link one read looks up at most (the rest have none this time)
_AD_LINKS: Dict[str, Dict[str, str]] = {}   # an ad's link, name and campaign once found: read once a process
PHONE_FIELD = re.compile(r"phone|telefon|телефон|номер", re.I)          # a form's own names: Meta's, or as typed
EMAIL_FIELD = re.compile(r"e-?mail|почт", re.I)
NAME_FIELD = re.compile(r"full_?name|^name$|ism|имя|фио|fio", re.I)


def _form_text(text: Any) -> str:
    """A form's question or chosen option as people read it: Meta writes options with "_" for spaces
    ("soch_to'kilishi_va_tirnoq_mo'rtligi___")."""
    return re.sub(r"\s+", " ", re.sub(r"_+", " ", str(text or ""))).strip(" ?")


def _form_words(form: Dict[str, Any]) -> Dict[str, Any]:
    """A form's own words for its keys, read from its questions: {key: question, (key, answer's key): answer} — so an
    entry reads «Yuz turi: Yog'li», not its keys. A question is read as `_form_text` reads a key (no « ?» at its end), so
    the Leads sheet's column for a question stays the one its earlier entries made (2026-11-18: «Yuzingiz turi qanaqa
    ?» is still «Yuzingiz turi qanaqa»). A question Meta gives without them keeps its key."""
    words: Dict[Any, str] = {}
    for q in form.get("questions") or []:
        key = str(q.get("key") or "")
        if key and _form_text(q.get("label")):
            words[key] = _form_text(q.get("label"))
        for o in q.get("options") or []:
            if key and o.get("key") and str(o.get("value") or "").strip():
                words[(key, str(o["key"]))] = str(o["value"]).strip()
    return words


def _form_lead(row: Dict[str, Any], form: str, words: Optional[Dict[Any, str]] = None) -> Dict[str, Any]:
    """One entry as the desk keeps it: the name and phone from whichever fields hold them (a question typed in Uzbek
    or Russian, or Meta's own prefilled ones), a second name or phone the form also asked kept apart, every other
    answer with its question (in the form's own words when `words` has them: `_form_words`)."""
    words = words or {}
    names: List[str] = []
    phones: List[str] = []
    email = first = last = ""
    answers: List[Dict[str, str]] = []
    for field in row.get("field_data") or []:
        key = str(field.get("name") or "")
        values = [str(v).strip() for v in field.get("values") or [] if str(v or "").strip()]
        if not values:
            continue
        if PHONE_FIELD.search(key):
            phones += [v[:40] for v in values if v[:40] not in phones]
        elif EMAIL_FIELD.search(key) and not email:
            email = values[0][:200]
        elif re.search(r"first_?name", key, re.I):
            first = values[0]
        elif re.search(r"last_?name", key, re.I):
            last = values[0]
        elif NAME_FIELD.search(key):
            names += [v[:200] for v in values if v[:200] not in names]
        else:
            answers.append({"question": (words.get(key) or _form_text(key) or key)[:120],
                            "answer": ", ".join(words.get((key, v)) or _form_text(v) for v in values)[:300]})
    if first or last:
        names.append(" ".join(x for x in (first, last) if x)[:200])
    return {"id": str(row.get("id") or ""), "created_time": str(row.get("created_time") or ""),
            "form_id": str(row.get("form_id") or ""), "form": form, "campaign": str(row.get("campaign_name") or ""),
            "ad": str(row.get("ad_name") or ""), "ad_id": str(row.get("ad_id") or ""), "organic": bool(row.get("is_organic")),
            "name": names[0] if names else "", "phone": phones[0] if phones else "", "email": email,
            "other_names": names[1:3], "other_phones": phones[1:3], "answers": answers}


def _ad_link(row: Dict[str, Any]) -> str:
    """An ad as people saw it: its Instagram post when it was made from one, else Meta's shareable preview of the ad
    (no Ads Manager needed to open it). Only an https address."""
    link = str((row.get("creative") or {}).get("instagram_permalink_url") or "") or str(row.get("preview_shareable_link") or "")
    return link[:500] if link.startswith("https://") else ""


def _ad_links(ids: List[str]) -> Dict[str, str]:
    """Each ad's link (`_ad_link`): `_ad_infos`' link alone."""
    return {i: v.get("link", "") for i, v in _ad_infos(ids).items()}


def _ad_infos(ids: List[str], most: int = AD_LOOKUPS) -> Dict[str, Dict[str, str]]:
    """Each ad's link (`_ad_link`), name, campaign's name and ad account, with the system user's token, 50 ads a call
    and at most `most` new ones; when Meta refuses a call (an ad this token cannot read), its ads one by one. An ad
    found is kept for the process; one not found is asked again next time. A convenience: nothing here ever stops the
    leads."""
    todo = [i for i in dict.fromkeys(ids) if i and "account" not in _AD_LINKS.get(i, {})][:most]
    for at in range(0, len(todo), 50):
        part = todo[at:at + 50]
        try:
            got = _call("GET", "", ids=",".join(part), fields=AD_LINK_FIELDS)
        except MetaError:
            got = {}
            for one in part:
                try:
                    got[one] = _call("GET", one, fields=AD_LINK_FIELDS)
                except MetaError:
                    continue
        for ad, row in (got or {}).items():
            if not isinstance(row, dict):
                continue
            creative = row.get("creative") or {}
            info = {"account": str(row.get("account_id") or "").replace("act_", "").strip()[:30],
                    "link": _ad_link(row), "name": str(row.get("name") or "")[:120],
                    "campaign": str((row.get("campaign") or {}).get("name") or "")[:120],
                    "text": " ".join(str(creative.get("body") or creative.get("title") or "").split())[:1000],
                    "media": str(creative.get("effective_instagram_media_id") or "")[:40]}
            if any(info.values()):
                _AD_LINKS[str(ad)] = info
    return {i: dict(_AD_LINKS.get(i) or {"link": "", "name": "", "campaign": "", "text": "", "media": ""}) for i in ids if i}


def ad_links(ad_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Each ad's link to open (its Instagram post, else Meta's preview), its name, its campaign's, its own text (a
    dark post's words) and the Instagram media it runs as (an ad-only post is in no list of the account's posts), by its id (`_ad_infos`), for the people who opened a chat from an ad on the seller desk's Leads
    → Ads (the owner, 2026-11-16: «raqamlarni ustini bossam ham shunday bo'lsin», «kampaniya yo'q nega») and for the
    seller, who sees the ad's post such a chat starts with (2026-11-17). Reads only; an ad not found is left out."""
    if MODE == "mock":
        from agentco import contracts
        return contracts.demo("ads", "ad_links")
    if _missing():
        return _missing()  # type: ignore[return-value]
    ids = [i for i in _items(ad_ids) if re.fullmatch(r"\d{1,30}", i)][:AD_LOOKUPS]
    shown = {k: {f: x for f, x in v.items() if f != "account"} for k, v in _ad_infos(ids).items()}   # its answer as before
    return {"ads": {k: v for k, v in shown.items() if any(v.values())}, "as_of": _stamp()}


def form_leads(since: str = "", days: int = 3) -> Dict[str, Any]:
    """The people who filled the brand's page's instant forms (lead ads) after `since` (ISO time; else the last `days`
    days): name, phone, the other answers, the form, the campaign and the ad with its link and its ad account
    (`_ad_infos`: brands sharing one page keep only their own ads' entries, agentco/apps/seller/forms.py). Reads only
    (the token's leads_retrieval, through the page's token; the ads with the system user's)."""
    if MODE == "mock":
        from agentco import contracts
        return contracts.demo("ads", "form_leads")
    missing = _missing("META_PAGE_ID")
    if missing:
        return missing
    try:
        start = datetime.fromisoformat(str(since).replace("Z", "+00:00")) if since else None
    except ValueError:
        return {"error": f"since must be an ISO time, not «{since}»"}
    if start is None:
        start = datetime.now(timezone.utc) - timedelta(days=max(1, min(int(days or 3), 90)))
    elif start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    page = _env("META_PAGE_ID")
    leads: List[Dict[str, Any]] = []
    complete = True
    try:
        token = _page_token(page)
        try:
            got_forms = _call("GET", f"{page}/leadgen_forms", _token=token, fields=FORM_LIST, limit=100)
        except MetaError:                       # the questions are a convenience: never what stops the leads
            got_forms = _call("GET", f"{page}/leadgen_forms", _token=token, fields="id,name", limit=100)
        listed = [f for f in got_forms.get("data") or [] if f.get("id")]
        forms = {str(f["id"]): str(f.get("name") or "") for f in listed}
        words = {str(f["id"]): _form_words(f) for f in listed}
        when = [{"field": "time_created", "operator": "GREATER_THAN", "value": int(start.timestamp())}]
        for form_id, form in forms.items():
            after: Optional[str] = None
            for _ in range(FORM_PAGES):
                got = _call("GET", f"{form_id}/leads", _token=token, fields=FORM_FIELDS, limit=100, filtering=when,
                            **({"after": after} if after else {}))
                leads += [_form_lead(r, form, words[form_id]) for r in got.get("data") or []]
                paging = got.get("paging") or {}
                after = (paging.get("cursors") or {}).get("after") if paging.get("next") else None
                if not after:
                    break
            else:
                complete = False
    except MetaError as exc:
        return {"error": str(exc)}
    ads = list(dict.fromkeys(r["ad_id"] for r in leads if r.get("ad_id")))
    infos = _ad_infos(ads, most=len(ads))      # every ad: its account says whose entry it is (brands sharing a page)
    for r in leads:
        info = infos.get(r.get("ad_id") or "") or {}
        r["ad_link"] = info.get("link", "")
        r["ad_account"] = info.get("account", "")
    leads.sort(key=lambda r: r["created_time"])
    return {"since": start.isoformat(), "forms": len(forms), "leads": leads, "complete": complete, "as_of": _stamp()}


def _launch_creative(goal: str, spec: Dict[str, Any], post_id: str, media: Optional[Dict[str, Any]], link: str,
                     text: str, headline: str, profile_url: str, form_id: str) -> Dict[str, Any]:
    """The creative: our Instagram post itself, or a dark ad from the uploaded video or picture."""
    page, ig = _env("META_PAGE_ID"), _env("META_IG_USER_ID")
    target = {"link_clicks": link, "lead_form": "http://fb.me/"}.get(goal, profile_url)
    cta = dict(spec["cta"]) if spec["cta"] else None
    if cta:                                    # Meta wants a link on every button (Direct, profile, form too)
        cta["value"] = {**(cta.get("value") or {}), "link": target}
        if goal == "lead_form":
            cta["value"]["lead_gen_form_id"] = form_id
    if media is None:
        creative: Dict[str, Any] = {"object_id": page, "instagram_user_id": ig, "source_instagram_media_id": str(post_id)}
        if cta:
            creative["call_to_action"] = cta
        return creative
    story: Dict[str, Any] = {"page_id": page, "instagram_user_id": ig}
    title = str(headline or "").strip()[:40]
    if media["kind"] == "video":
        data: Dict[str, Any] = {"video_id": media["video_id"], "image_hash": media["image_hash"], "message": text}
        if title:
            data["title"] = title
        if cta:
            data["call_to_action"] = cta
        story["video_data"] = data
    elif cta:
        data = {"image_hash": media["image_hash"], "message": text, "link": target, "call_to_action": cta}
        if title:
            data["name"] = title
        story["link_data"] = data
    else:
        story["photo_data"] = {"image_hash": media["image_hash"], "caption": text}
    return {"object_story_spec": story}


def create_campaign(name: str, post_id: str = "", daily_budget: float = 0, end_date: str = "", link: str = "",
                    cities: Optional[List[str]] = None, countries: Optional[List[str]] = None,
                    age_min: Optional[int] = None, age_max: Optional[int] = None, gender: str = "all",
                    interests: Optional[List[str]] = None, goal: str = "link_clicks", media: str = "", text: str = "",
                    headline: str = "", form_question: str = "", form_questions: Any = None,
                    latitude: Optional[float] = None, longitude: Optional[float] = None,
                    radius_km: Optional[float] = None, placements: str = "",
                    instagram_positions: Optional[List[str]] = None, facebook_positions: Optional[List[str]] = None,
                    no_end: bool = False, start: bool = False, regions: Optional[List[str]] = None,
                    dry_run: bool = False, _validate_under: str = "") -> Dict[str, Any]:
    """A campaign for one goal, showing our Instagram post or a file (a dark ad), with an end date, within the limit:
    made PAUSED, and switching it on is a separate approval — unless `start` (the person asked to run it): then the
    one approval of this preview, which says it starts spending at once, also switches it on (the owner, 2026-11-14:
    «shunga target yoqib ber» runs the ad; each object is made paused first, so a refusal leaves nothing running).
    Several posts or files become several ads in the one ad set, so Meta spends on the one that works instead of the
    budget being split between campaigns; `instagram_positions` / `facebook_positions` choose the placements by hand
    (reels, story, stream …), leaving out the feed, where a result cost about twice as much on both accounts tested;
    `no_end` makes a campaign with no end date, for one meant to run on (still paused, still approved). The places are
    looked up on Meta in the dry run too, so the preview names Meta's real places and a name Meta cannot target stops
    before anyone approves it; `_validate_under` (launch_check's: a campaign of the same goal already in the account)
    has Meta check the very ad set under it (validate_only: nothing made), `adset_check` in the dry run's answer."""
    start = start is True or str(start).strip().lower() in ("true", "1", "yes")
    no_end = no_end is True or str(no_end).strip().lower() in ("true", "1", "yes")
    goal = str(goal or "link_clicks").strip().lower()
    spec = LAUNCH.get(goal)
    if spec is None:
        return {"error": "goal must be one of: " + ", ".join(LAUNCH)}
    posts, files = _items(post_id), _items(media)
    texts = ([str(x) for x in text] if isinstance(text, (list, tuple))     # a caption has commas: never split one by them
             else [str(text)] if str(text or "").strip() else [])
    why = _check_new(name, ", ".join(posts), ", ".join(files), " ".join(texts), goal, link, daily_budget, end_date,
                     age_min, age_max, gender, no_end)
    if why:
        return {"error": why}
    asked, why = _form_questions(form_question, form_questions)
    if why:
        return {"error": why}
    if asked and goal != "lead_form":
        return {"error": "form_question and form_questions are for goal lead_form only"}
    if max(len(posts), len(files)) > MAX_ADS:
        return {"error": f"at most {MAX_ADS} ads in one ad set: the rest go in a second campaign"}
    if len(texts) > 1 and len(texts) != len(files):
        return {"error": "text: one for all the files, or one for each of them"}
    if MODE != "mock" and _missing("META_PAGE_ID", "META_IG_USER_ID"):
        return _missing("META_PAGE_ID", "META_IG_USER_ID")  # type: ignore[return-value]
    try:
        acc = dict(_demo()["account"]) if MODE == "mock" else _account()
        paths = [_media_file(f) for f in files]
    except MetaError as exc:
        return {"error": str(exc)}
    if acc["status"] != 1:
        return {"error": f"the ad account is {STATUS.get(acc['status'], acc['status'])}: settle it in Ads Manager before new campaigns"}
    if goal == "video_views" and any(p.suffix.lower() not in AD_VIDEO for p in paths):
        return {"error": "video_views needs a video: a reel or a video file"}
    narrow = _too_narrow(paths)
    if narrow:
        return narrow
    cur, budget = acc["currency"], float(daily_budget)
    days = 0 if no_end else (datetime.strptime(end_date, "%Y-%m-%d").date() - _today()).days + 1
    cities, countries, interests = _items(cities), [c.upper() for c in (_items(countries) or ["UZ"])], _items(interests)
    regions = _items(regions)
    ig_places, fb_places, why = _positions(instagram_positions, facebook_positions, spec["destination_type"])
    if why:
        return {"error": why}
    places = (["instagram", "facebook"] if placements == "instagram_and_facebook" else
              ["instagram"] if placements == "instagram" or goal != "link_clicks" else None)
    if ig_places or fb_places:                 # placements chosen by hand say themselves which platforms they are on
        places = [p for p, picked in (("instagram", ig_places), ("facebook", fb_places)) if picked]
    fallback = ""
    if goal == "lead_form" and MODE != "mock":
        ok, reason = _lead_access()
        if not ok:
            fallback, goal, spec = reason, "messages", LAUNCH["messages"]
    audience = age_min is not None or age_max is not None or gender != "all"
    lo, hi = int(age_min or 18), int(age_max or 65)
    who = ", ".join(([_t("age", a=lo, b=hi)] + ([_t(gender)] if gender != "all" else [])) if audience else [_t("advantage")])
    if interests:
        who += ", " + _t("interests", x=", ".join(map(str, interests)))
    try:
        geo, where = _place(latitude, longitude, radius_km, cities, countries, resolve=MODE != "mock", regions=regions)
    except MetaError as exc:
        return {"error": str(exc)}

    def targeting() -> Dict[str, Any]:
        """The ad set's audience: the place, the people, the placements and the interests found on Meta."""
        out: Dict[str, Any] = {"geo_locations": geo}
        if audience:
            out.update(age_min=lo, age_max=hi, targeting_automation={"advantage_audience": 0})
            if gender != "all":
                out["genders"] = [1 if gender == "male" else 2]
        else:
            out.update(age_min=18, targeting_automation={"advantage_audience": 1})
        if places:
            out["publisher_platforms"] = places
        if ig_places:
            out["instagram_positions"] = ig_places
        if fb_places:
            out["facebook_positions"] = fb_places
        found = []
        for item in interests:
            if re.fullmatch(r"\d{6,20}", str(item)):
                found.append({"id": str(item)})
            else:
                hits = _call("GET", "search", type="adinterest", q=item, limit=1).get("data", [])
                if hits:
                    found.append({"id": hits[0]["id"], "name": hits[0].get("name")})
        if found:
            out["flexible_spec"] = [{"interests": found}]
        return out

    def adset_fields(camp: str) -> Dict[str, Any]:
        fields: Dict[str, Any] = {
            "name": f"{name} — ad set", "campaign_id": camp, "status": "PAUSED", "daily_budget": _minor(budget, cur),
            "billing_event": "IMPRESSIONS", "optimization_goal": spec["optimization_goal"],
            "bid_strategy": "LOWEST_COST_WITHOUT_CAP", "targeting": targeting()}
        if not no_end:                               # a campaign asked to run on has no end time, and is still paused
            fields["end_time"] = _end_of_day(end_date, acc.get("timezone"))
        if spec["destination_type"]:
            fields["destination_type"] = spec["destination_type"]
        if spec["promote_page"]:
            fields["promoted_object"] = {"page_id": _env("META_PAGE_ID")}
        return fields
    shows = (_t("shows_post", x=", ".join(posts)) if posts else
             _t("shows_file", x=", ".join(p.name for p in paths) or str(media)))
    how_many = max(len(posts), len(paths))
    if how_many > 1:
        shows += _t("ads_in_set", n=how_many)
    spend = (_t("spend_open", budget=_money(budget, cur)) if no_end else
             _t("spend_until", budget=_money(budget, cur), end=end_date, total=_money(budget * days, cur)))
    named = {"instagram": ig_places, "facebook": fb_places}
    preview = _t("launch", how=_t("how_on" if start else "how_paused"), name=name, goal=_t(f"goal_{goal}"), shows=shows,
                 spend=spend, where=where, who=who,
                 dest=(_t("dest", x=link) if goal == "link_clicks" else
                       _t("form_asks", x="".join(_t("form_choice" if q["options"] else "form_written", q=q["question"],
                                                    x=" / ".join(q["options"])) for q in asked))
                       if goal == "lead_form" else ""),
                 places=" + ".join(_t("at_places", platform=x.capitalize(), x=", ".join(named[x])) if named.get(x)
                                   else x.capitalize() for x in places) if places else _t("automatic"),
                 fallback=_t("fallback", x=fallback) if fallback else "", tail=_t("tail_on" if start else "tail_paused"))
    if dry_run:
        out = {"ok": True, "preview": preview, **({"fallback": fallback} if fallback else {})}
        if _validate_under and MODE == "real" and not fallback:     # a goal changed on the way fits no campaign chosen
            out["adset_check"] = _validated(f"{_act()}/adsets", lambda: adset_fields(str(_validate_under)))
        return out
    if MODE == "mock":
        d = _demo()
        d["created"] += 1
        cid = f"demo-c{3 + d['created']}"
        d["campaigns"][cid] = {"id": cid, "name": name, "status": "ACTIVE" if start else "PAUSED",
                               "goal": {"link_clicks": "traffic"}.get(goal, goal),
                               "daily_budget": budget, "ends": end_date or None, "since": _today(), "ctr": 1.2,
                               "freq": 1.0, "cpm": 2.5}
        said = (_t("created_on", name=name, id=cid, budget=_money(budget, cur), end=end_date or "—") if start else
                _t("created", name=name, id=cid))
        return {"ok": True, "campaign_id": cid, "status": "ACTIVE" if start else "PAUSED", "goal": goal, "demo": True,
                "message": said + _t("demo")}
    act, camp, form_id = _act(), None, None
    creatives: List[str] = []
    try:
        posts = [_media_id(p) for p in posts]          # a share code or an Instagram link becomes the post's own id
        for one in posts:
            if goal == "video_views":
                item = _call("GET", one, fields="media_type,media_product_type")
                if item.get("media_type") != "VIDEO" and item.get("media_product_type") != "REELS":
                    return {"error": f"video_views needs a video: post {one} is a picture"}
            try:
                info = _call("GET", one, fields="boost_eligibility_info").get("boost_eligibility_info") or {}
            except MetaError:
                info = {}
            if info.get("eligible_to_boost") is False:
                return {"error": f"Meta says post {one} cannot be promoted (copyrighted music, interactive stickers or "
                                 "a shopping tag usually cause it): pick another post"}
        uploads = [_ad_media(act, p) for p in paths]
        if goal == "video_views" and any(u["kind"] != "video" for u in uploads):
            return {"error": "video_views needs a video: a reel or a video file"}
        username = ""
        if goal != "link_clicks":
            try:
                username = _call("GET", _env("META_IG_USER_ID"), fields="username").get("username") or ""
            except MetaError:
                username = ""
        profile = f"https://www.instagram.com/{username}/" if username else "https://www.instagram.com/"
        camp = _call("POST", f"{act}/campaigns", name=name, objective=spec["objective"], status="PAUSED",
                     special_ad_categories=[], is_adset_budget_sharing_enabled="false")["id"]
        adset = _call("POST", f"{act}/adsets", **adset_fields(camp))["id"]
        if goal == "lead_form":
            form_id = _lead_form(_env("META_PAGE_ID"), name, asked, profile)
        ads = []
        for n, shown in enumerate(posts or uploads or [None], 1):
            tail = f" {n}" if how_many > 1 else ""
            said = (texts[n - 1] if len(texts) > 1 else texts[0] if texts else "").strip()
            creatives.append(_call("POST", f"{act}/adcreatives", name=f"{name} — creative{tail}",
                                   **_launch_creative(goal, spec, shown if posts else "", None if posts else shown,
                                                      link, said, headline, profile, form_id or ""))["id"])
            ads.append(_call("POST", f"{act}/ads", name=f"{name} — ad{tail}", adset_id=adset,
                             creative={"creative_id": creatives[-1]}, status="PAUSED")["id"])
    except MetaError as exc:
        for leftover in [camp] + creatives:                      # do not leave half a campaign behind
            if leftover:
                try:
                    _call("POST", leftover, status="DELETED")
                except MetaError:
                    pass
        if form_id:
            try:
                _call("POST", form_id, _token=_page_token(_env("META_PAGE_ID")), status="ARCHIVED")
            except MetaError:
                pass
        return {"error": f"Meta refused the campaign: {exc}"
                         + (f" — {POLICY_FIX}" if UNCERTIFIED.search(str(exc)) else "")}
    out = {"ok": True, "campaign_id": camp, "status": "PAUSED", "goal": goal, "message": _t("created", name=name, id=camp)}
    if how_many > 1:
        out["ads"] = how_many
    if start:                                    # made whole and paused; now on, top down (an ad on under a paused set waits)
        try:
            for obj in [camp, adset] + ads:
                _call("POST", obj, status="ACTIVE")
            out.update(status="ACTIVE", message=_t("created_on", name=name, id=camp, budget=_money(budget, cur),
                                                   end=end_date or "—"))
            stopped = _not_shown(ads)            # on is not shown: Meta may keep an ad off at once (2026-11-26)
            if stopped:
                why = "; ".join(dict.fromkeys(w for s in stopped for w in s["why"])) or ", ".join(
                    sorted({str(s["status"]) for s in stopped}))
                out.update(status="NOT_SHOWN", not_shown=stopped,
                           message=out["message"] + _t("not_shown", n=len(stopped), of=len(ads), why=why))
        except MetaError as exc:
            for obj in [camp, adset] + ads:      # never half on: whatever was switched on goes back to paused
                try:
                    _call("POST", obj, status="PAUSED")
                except MetaError:
                    pass
            out["start_error"] = f"created, but Meta refused switching it on: {exc}; it stays paused (activate_campaign)"
    if fallback:
        out["fallback"] = _t("fallback", x=fallback).strip()
    if form_id:
        out["lead_form_id"] = form_id
    return out


def _load(campaign_id: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(the account, the campaign) — demo or real; raises MetaError for anything not found or not ours."""
    if MODE == "mock":
        d = _demo()
        c = d["campaigns"].get(str(campaign_id))
        if not c:
            raise MetaError(f"no campaign {campaign_id} (see campaign_stats)")
        return dict(d["account"]), dict(c, adset_budgets=[c["daily_budget"]], campaign_budget=None)
    acc = _account()
    return acc, _campaign(str(campaign_id), acc["currency"])


def activate_campaign(campaign_id: str, end_date: str = "", dry_run: bool = False) -> Dict[str, Any]:
    """Switch a campaign on: it starts spending. Every campaign ends: one made in Ads Manager without an end date, or
    past its end, is switched on only with `end_date` — the day the person gave, set on it with the switch-on (the
    owner, 2026-11-14: a paused campaign can be continued)."""
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    cap, _ = _limits()
    try:
        acc, c = _load(campaign_id)
    except MetaError as exc:
        return {"error": str(exc)}
    cur = acc["currency"]
    if acc["status"] != 1:
        return {"error": f"the ad account is {STATUS.get(acc['status'], acc['status'])}: it cannot pay, so nothing is switched on"}
    if c["status"] == "ACTIVE":
        return {"error": f"«{c['name']}» is already on"}
    new_end = str(end_date or "").strip()
    if new_end:
        why = _bad_end(new_end)
        if why:
            return {"error": why}
    elif not c.get("ends"):
        return {"error": f"«{c['name']}» has no end date: ask the person until when it should run, then call "
                         f"activate_campaign again with end_date (YYYY-MM-DD); it is set with the switch-on"}
    elif c["ends"] <= _today().isoformat():
        return {"error": f"«{c['name']}» ended on {c['ends']}: ask the person until when it should run now, then call "
                         f"activate_campaign again with end_date (YYYY-MM-DD)"}
    end = new_end or c["ends"]
    if c["daily_budget"] > cap:
        return {"error": f"«{c['name']}» spends {_money(c['daily_budget'], cur)} a day, above the company's limit of {_money(cap, cur)}"}
    left = (datetime.strptime(end, "%Y-%m-%d").date() - _today()).days + 1
    preview = _t("activate", name=c["name"], id=c["id"], budget=_money(c["daily_budget"], cur), end=end,
                 left=_money(c["daily_budget"] * left, cur)) + (_t("set_end", end=end) if new_end else "")
    if dry_run:
        return {"ok": True, "preview": preview}
    if MODE == "mock":
        _demo()["campaigns"][c["id"]].update(status="ACTIVE", stopped=None, since=_today(), ends=end)
        return {"ok": True, "status": "ACTIVE", "demo": True,
                "message": _t("activated", name=c["name"], budget=_money(c["daily_budget"], cur), end=end) + _t("demo")}
    try:
        if new_end:                              # the end first: nothing runs a moment without one
            stamp = _end_of_day(new_end, acc.get("timezone"))
            if c.get("stop"):
                _call("POST", c["id"], stop_time=stamp)
            for adset in c["adsets"]:
                _call("POST", adset, end_time=stamp)
        _call("POST", c["id"], status="ACTIVE")
        for adset in c["adsets"]:
            _call("POST", adset, status="ACTIVE")
        for ad in _call("GET", f"{c['id']}/ads", fields="id", limit=100).get("data", []):
            _call("POST", ad["id"], status="ACTIVE")
    except MetaError as exc:
        return {"error": f"Meta refused: {exc}"}
    return {"ok": True, "status": "ACTIVE", "message": _t("activated", name=c["name"], budget=_money(c["daily_budget"], cur), end=end)}


def pause_campaign(campaign_id: str, dry_run: bool = False) -> Dict[str, Any]:
    """Pause a campaign: it stops spending."""
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        acc, c = _load(campaign_id)
    except MetaError as exc:
        return {"error": str(exc)}
    if c["status"] != "ACTIVE":
        return {"error": f"«{c['name']}» is not running ({c['status']})"}
    preview = _t("pause", name=c["name"], id=c["id"], budget=_money(c["daily_budget"], acc["currency"]))
    if dry_run:
        return {"ok": True, "preview": preview}
    if MODE == "mock":
        _demo()["campaigns"][c["id"]].update(status="PAUSED", stopped=_today())
        return {"ok": True, "status": "PAUSED", "demo": True, "message": _t("paused", name=c["name"]) + _t("demo")}
    try:
        _call("POST", c["id"], status="PAUSED")
    except MetaError as exc:
        return {"error": f"Meta refused: {exc}"}
    return {"ok": True, "status": "PAUSED", "message": _t("paused", name=c["name"])}


def set_daily_budget(campaign_id: str, daily_budget: float, dry_run: bool = False) -> Dict[str, Any]:
    """Change a campaign's daily budget, within the company's limit."""
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    cap, _ = _limits()
    new = _num(daily_budget)
    if new <= 0:
        return {"error": "daily_budget must be more than 0"}
    try:
        acc, c = _load(campaign_id)
    except MetaError as exc:
        return {"error": str(exc)}
    cur = acc["currency"]
    sets = 1 if c.get("campaign_budget") is not None else max(len(c.get("adset_budgets") or []), 1)
    if new * sets > cap:
        each = f" ({sets} ad sets × {_money(new, cur)})" if sets > 1 else ""
        return {"error": f"{_money(new * sets, cur)} a day{each} is above the company's limit of {_money(cap, cur)} (ADS_MAX_DAILY_BUDGET)"}
    old = c["daily_budget"]
    if abs(new * sets - old) < 0.005:
        return {"error": f"«{c['name']}» already spends {_money(old, cur)} a day"}
    jump = _t("jump") if old and new * sets > old * 1.3 else ""
    each = _t("each", x=_money(new, cur), n=sets) if sets > 1 else ""
    preview = _t("budget", name=c["name"], id=c["id"], old=_money(old, cur), new=_money(new * sets, cur), each=each, jump=jump)
    if dry_run:
        return {"ok": True, "preview": preview}
    if MODE == "mock":
        _demo()["campaigns"][c["id"]]["daily_budget"] = new
        return {"ok": True, "daily_budget": new, "demo": True, "message": _t("budgeted", name=c["name"], new=_money(new, cur)) + _t("demo")}
    try:
        if c.get("campaign_budget") is not None:
            _call("POST", c["id"], daily_budget=_minor(new, cur))
        else:
            for adset in c["adsets"]:
                _call("POST", adset, daily_budget=_minor(new, cur))
    except MetaError as exc:
        return {"error": f"Meta refused: {exc}"}
    return {"ok": True, "daily_budget": new * sets, "message": _t("budgeted", name=c["name"], new=_money(new * sets, cur))}


# ------------------------------------------------------------------ ads_report (the marketolog team's ads/report.py)

RESULTS = {    # optimization goal → (exact action types, in order of preference; a part of a renamed type; the result)
    "CONVERSATIONS": (["onsite_conversion.messaging_conversation_started_7d"], "messaging_conversation_started",
                      "Direct/Messenger conversations started"),
    "POST_ENGAGEMENT": (["post_engagement"], None, "post engagements"),
    "PROFILE_VISIT": ([], "profile_visit", "Instagram profile visits"),
    "VISIT_INSTAGRAM_PROFILE": ([], "profile_visit", "Instagram profile visits"),
    "LINK_CLICKS": (["link_click"], None, "link clicks"),
    "LANDING_PAGE_VIEWS": (["landing_page_view"], None, "landing page views"),
    "LEAD_GENERATION": (["lead", "onsite_conversion.lead_grouped", "leadgen_grouped"], None, "leads"),
    "QUALITY_LEAD": (["lead", "onsite_conversion.lead_grouped", "leadgen_grouped"], None, "leads"),
    "OFFSITE_CONVERSIONS": (["offsite_conversion.fb_pixel_purchase", "purchase", "offsite_conversion.fb_pixel_lead",
                             "lead"], None, "website conversions"),
    "PAGE_LIKES": (["like"], None, "page likes"),
    "THRUPLAY": ([], None, "ThruPlays (15 s or the whole video)"),
}
BASE_REPORT_FIELDS = ("campaign_id,campaign_name,adset_id,adset_name,ad_id,ad_name,objective,spend,impressions,reach,clicks,"
                      "inline_link_clicks,actions,video_thruplay_watched_actions")
WATCHED = ("video_p25_watched_actions", "video_p50_watched_actions", "video_p75_watched_actions",
           "video_p100_watched_actions")
REPORT_FIELDS = BASE_REPORT_FIELDS + ",video_avg_time_watched_actions," + ",".join(WATCHED)
ENGAGEMENT = (("reactions", "post_reaction"), ("comments", "comment"), ("shares", "post"),
              ("saves", "onsite_conversion.post_save"), ("page_likes", "like"))
OBJECT_FIELDS = {
    "campaigns": ("id,name,status,effective_status,objective,daily_budget,lifetime_budget,start_time,stop_time,issues_info",
                  "id,name,status,effective_status,objective"),
    "adsets": ("id,name,campaign_id,status,effective_status,optimization_goal,destination_type,daily_budget,"
               "lifetime_budget,start_time,end_time,learning_stage_info,targeting,issues_info",
               "id,name,campaign_id,status,effective_status,optimization_goal"),
    "ads": ("id,name,adset_id,campaign_id,status,effective_status,ad_review_feedback,issues_info,"
            "creative{id,title,body,thumbnail_url,instagram_permalink_url,effective_instagram_media_id,call_to_action,"
            "object_story_spec}",
            "id,name,adset_id,campaign_id,status,effective_status"),
}
BREAKDOWNS = {"age_gender": "age,gender", "placement": "publisher_platform,platform_position", "region": "region",
              "country": "country", "hour": "hourly_stats_aggregated_by_advertiser_time_zone"}
HOURLY = BREAKDOWNS["hour"]     # Meta gives no reach by the hour: it is left out of that request
SOLID_RESULTS = 3               # an hour ranks by its cost per result only with at least this many results
LIVE = {"ACTIVE", "IN_PROCESS", "WITH_ISSUES", "PENDING_REVIEW", "PENDING_BILLING_INFO", "PREAPPROVED"}
PROBLEM = {"DISAPPROVED": "disapproved by Meta's review", "WITH_ISSUES": "delivery issues",
           "PENDING_BILLING_INFO": "a billing problem: the payment method", "PENDING_REVIEW": "in Meta's review"}
MIN_IMPRESSIONS = 1000          # below this a CTR or CPM change is noise


AD_SOURCES = 10                 # ads whose own post one report looks up at most
STAND_IN_POST = "1000001"       # launch_check's post when none was given, only so the rest is tested: never shown
_SOURCES: Dict[str, Dict[str, str]] = {}      # a creative's source post once found: it never changes


FORM_LOOKUPS = 10               # lead forms one report reads at most (a published form never changes)
_FORMS: Dict[str, Dict[str, Any]] = {}        # a lead form as read once: its questions are fixed once published


def _form_of(creative: Dict[str, Any]) -> str:
    """The lead form a lead ad opens: its id on the creative's button (`call_to_action`, a post's ad; a dark ad's in its
    object_story_spec), "" for any other ad."""
    spec = creative.get("object_story_spec") or {}
    for cta in (creative.get("call_to_action"), (spec.get("video_data") or {}).get("call_to_action"),
                (spec.get("link_data") or {}).get("call_to_action")):
        fid = str(((cta or {}).get("value") or {}).get("lead_gen_form_id") or "") if isinstance(cta, dict) else ""
        if re.fullmatch(r"\d{5,30}", fid):
            return fid
    return ""


def _lead_form_info(form_id: str, looked: Dict[str, int]) -> Dict[str, Any]:
    """A lead form as people see it, read from Meta now — its name, status and questions, each choice with its answers
    — once a form a process and at most FORM_LOOKUPS new ones a report. What a running form asks is this (2026-11-18: a
    launch_check preview of a new campaign was told as the live form's questions, «yuz turi savoli chiqmadi», while
    Meta had it). {} when it cannot be read: nothing here stops a report."""
    if form_id in _FORMS:
        return _FORMS[form_id]
    if looked.get("forms", 0) >= FORM_LOOKUPS:
        return {}
    looked["forms"] = looked.get("forms", 0) + 1
    try:
        form = _call("GET", form_id, _token=_page_token(_env("META_PAGE_ID")), fields="id,name,status,questions")
    except MetaError:
        return {}
    questions = []
    for q in form.get("questions") or []:
        options = [str(o.get("value") or "").strip() for o in q.get("options") or [] if str(o.get("value") or "").strip()]
        kind = str(q.get("type") or "").upper()
        item: Dict[str, Any] = {"question": str(q.get("label") or q.get("key") or "").strip(),
                                "answer": "one of the options" if options else "written" if kind == "CUSTOM" else kind.lower()}
        if options:
            item["options"] = options
        questions.append(item)
    info = {"id": form_id, "name": str(form.get("name") or ""), "status": form.get("status"), "questions": questions}
    _FORMS[form_id] = info
    return info


def _campaign_forms(ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """Each running lead campaign's form as people see it (`_lead_form_info`), found on its ads' buttons in one read:
    campaign_stats is what the CMO reads, and it repeated a wrong «no face-type question» from the conversation for two
    hours while Meta had it (2026-11-18). {} for any that cannot be read: never what stops the stats."""
    if not ids:
        return {}
    try:
        ads = _call("GET", f"{_act()}/ads", fields="campaign_id,creative{call_to_action,object_story_spec}", limit=200,
                    filtering=[{"field": "campaign.id", "operator": "IN", "value": ids[:50]}]).get("data", [])
    except MetaError:
        return {}
    looked: Dict[str, int] = {}
    out: Dict[str, Dict[str, Any]] = {}
    for ad in ads:
        cid, fid = str(ad.get("campaign_id") or ""), _form_of(ad.get("creative") or {})
        if fid and cid in ids and cid not in out:
            info = _lead_form_info(fid, looked)
            if info:
                out[cid] = info
    return out


def _ad_source(creative: Dict[str, Any], looked: Dict[str, int]) -> Dict[str, str]:
    """The Instagram post an ad was made from — {id, permalink} — read from its creative (source_instagram_media_id,
    else effective_instagram_media_id), once a creative a process and at most AD_SOURCES new ones a report (`looked`
    counts them). Meta shows an ad made of our reel as a copy of its own (another /p/ address, the same video and
    text): the owner, 2026-11-16, the agent took that copy for another post. Nothing here stops a report: {} when it
    cannot be read."""
    cid = str(creative.get("id") or "")
    if not cid:
        return {}
    if cid in _SOURCES:
        return _SOURCES[cid]
    if looked.get("n", 0) >= AD_SOURCES:
        return {}
    looked["n"] = looked.get("n", 0) + 1
    if len(_SOURCES) >= 500:
        _SOURCES.clear()
    try:
        got = _call("GET", cid, fields="source_instagram_media_id,effective_instagram_media_id")
        media = str(got.get("source_instagram_media_id") or got.get("effective_instagram_media_id") or "")
        link = str(_call("GET", media, fields="permalink").get("permalink") or "") if media else ""
    except MetaError:
        return {}
    _SOURCES[cid] = {k: v for k, v in {"id": media, "permalink": link}.items() if v}
    return _SOURCES[cid]


def _get_all(path: str, pages: int = 3, **params: Any) -> List[Dict[str, Any]]:
    out, after = [], None
    for _ in range(pages):
        page = _call("GET", path, **params, **({"after": after} if after else {}))
        out += page.get("data") or []
        paging = page.get("paging") or {}
        after = (paging.get("cursors") or {}).get("after")
        if not after or not paging.get("next"):
            break
    return out


def _stopped_ads() -> Dict[str, Dict[str, Any]]:
    """The account's ads Meta keeps from being shown (WITH_ISSUES, DISAPPROVED), with its reasons: a campaign and its ad
    set can say ACTIVE while their only ad is off (a client's bot, 2026-11-26). Never stops a report: {} if refused."""
    try:
        rows = _get_all(f"{_act()}/ads", fields="id,name,adset_id,campaign_id,effective_status,issues_info",
                        effective_status=list(NOT_SHOWN), limit=200)
    except MetaError:
        return {}
    return {r["id"]: r for r in rows if r.get("id") and r.get("effective_status") in NOT_SHOWN}


def _objects(edge: str) -> Dict[str, Dict[str, Any]]:
    """The ad account's campaigns, ad sets or ads; with fewer fields when Meta refuses one of them."""
    full, minimal = OBJECT_FIELDS[edge]
    try:
        rows = _get_all(f"{_act()}/{edge}", fields=full, limit=200)
    except MetaError as exc:
        if "field" not in str(exc).lower():
            raise
        rows = _get_all(f"{_act()}/{edge}", fields=minimal, limit=200)
    return {r["id"]: r for r in rows if r.get("id")}


def _change(cur: Any, prev: Any) -> Optional[float]:
    if cur is None or not prev:
        return None
    return round((cur - prev) / prev * 100, 1)


def _result(goal: Optional[str], row: Dict[str, Any], impressions: float, reach: float) -> Tuple[Optional[float], Optional[str]]:
    """(count, name) of the result the goal optimizes for, or (None, None) when it cannot be told."""
    if goal == "REACH":
        return reach, "people reached"
    if goal == "IMPRESSIONS":
        return impressions, "impressions"
    if goal == "THRUPLAY":
        return sum(_num(a.get("value")) for a in row.get("video_thruplay_watched_actions") or []), RESULTS["THRUPLAY"][2]
    exact, part, name = RESULTS.get(goal or "", ([], None, None))
    if not name:
        return None, None
    acts = {a.get("action_type"): _num(a.get("value")) for a in row.get("actions") or [] if a.get("action_type")}
    for key in exact:
        if key in acts:
            return acts[key], name
    if part:
        values = [v for k, v in acts.items() if part in k]
        if values:
            return max(values), name
    return 0.0, name


def _engagement(row: Dict[str, Any]) -> Dict[str, int]:
    """What people did with the ad itself: reactions (likes), comments, shares, saves, page likes; the ones that happened."""
    acts = {a.get("action_type"): _num(a.get("value")) for a in row.get("actions") or [] if isinstance(a, dict)}
    out = {name: int(acts.get(kind, 0)) for name, kind in ENGAGEMENT}
    return {k: v for k, v in out.items() if v}


def _watching(row: Dict[str, Any]) -> Dict[str, Any]:
    """How far a video ad was watched: 3-second plays, ThruPlays, the average watch time and how many people reached a
    quarter, half, three quarters and the end; {} for an ad that is not a video."""
    def total(field: str) -> int:
        return int(sum(_num(a.get("value")) for a in row.get(field) or [] if isinstance(a, dict)))
    acts = {a.get("action_type"): _num(a.get("value")) for a in row.get("actions") or [] if isinstance(a, dict)}
    out: Dict[str, Any] = {"plays_3s": int(acts.get(VIDEO_ACTION, 0)), "thruplays": total("video_thruplay_watched_actions")}
    avg = [_num(a.get("value")) for a in row.get("video_avg_time_watched_actions") or [] if isinstance(a, dict)]
    out["avg_watch_s"] = round(max(avg), 1) if avg and max(avg) else None
    for field in WATCHED:
        out["watched_" + field.split("_")[1][1:] + "pct"] = total(field)   # plays that reached 25 %, 50 %, 75 %, the end
    return {k: v for k, v in out.items() if v} if any(out.values()) else {}


def _metrics(row: Dict[str, Any], goal: Optional[str]) -> Dict[str, Any]:
    spend, imp = _num(row.get("spend")), _num(row.get("impressions"))
    reach, clicks = _num(row.get("reach")), _num(row.get("inline_link_clicks"))
    out: Dict[str, Any] = {"spend": round(spend, 2), "impressions": int(imp), "reach": int(reach),
                           "frequency": round(imp / reach, 2) if reach else None, "link_clicks": int(clicks),
                           "ctr_link_pct": round(clicks / imp * 100, 2) if imp else None,
                           "cpm": round(spend / imp * 1000, 2) if imp else None,
                           "cpc_link": round(spend / clicks, 2) if clicks else None, **_people(row.get("actions"))}
    engagement, watched = _engagement(row), _watching(row)
    if engagement:
        out["engagement"] = engagement
    if watched:
        out["video"] = watched
    count, name = _result(goal, row, imp, reach)
    if name:
        out["result"] = {"name": name, "count": int(count or 0),
                         "cost_per_result": round(spend / count, 2) if count else None}
    return out


def _compare(cur: Dict[str, Any], prev: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not prev or not prev.get("impressions"):
        return {}
    keep = {k: prev[k] for k in ("spend", "ctr_link_pct", "cpm", "frequency")}
    change = {k: _change(cur.get(k), prev.get(k)) for k in ("spend", "ctr_link_pct", "cpm", "frequency")}
    if cur.get("result") and prev.get("result"):
        keep["results"] = prev["result"]["count"]
        keep["cost_per_result"] = prev["result"]["cost_per_result"]
        change["results"] = _change(cur["result"]["count"], prev["result"]["count"])
        change["cost_per_result"] = _change(cur["result"]["cost_per_result"], prev["result"]["cost_per_result"])
    return {"previous": keep, "change_pct": {k: v for k, v in change.items() if v is not None}}


def _flags(m: Dict[str, Any], cmp: Dict[str, Any], status: Any, learning: Any, cur: str) -> List[str]:
    """Facts for the ads-analysis rules, never verdicts."""
    flags = []
    if status in PROBLEM:
        flags.append(f"status {status}: {PROBLEM[status]}")
    if learning == "LEARNING":
        flags.append("the ad set is still in Meta's learning phase: don't judge it or edit it yet")
    elif learning == "FAIL":
        flags.append("learning limited: too few results a week to leave learning (the budget is too small for the "
                     "goal, or the audience too narrow)")
    freq, imp = m.get("frequency"), m.get("impressions", 0)
    if freq and imp >= MIN_IMPRESSIONS:
        if freq > 4:
            flags.append(f"frequency {freq}: above 4, the critical fatigue band for a cold audience")
        elif freq >= 2.5:
            flags.append(f"frequency {freq}: 2.5–4, the warning fatigue band for a cold audience")
    prev, change = cmp.get("previous") or {}, cmp.get("change_pct") or {}
    if imp >= MIN_IMPRESSIONS and prev:
        if (change.get("ctr_link_pct") or 0) <= -20:
            flags.append(f"link CTR {change['ctr_link_pct']}% against the previous period")
        if (change.get("cpm") or 0) >= 30:
            flags.append(f"CPM +{change['cpm']}% against the previous period")
        if (change.get("cost_per_result") or 0) >= 50 and (m.get("result") or {}).get("count", 0) >= 5:
            flags.append(f"cost per result +{change['cost_per_result']}% against the previous period")
    result = m.get("result")
    if result and m.get("spend", 0) > 0 and not result["count"]:
        flags.append(f"{_money(m['spend'], cur)} spent, 0 {result['name']} in the period")
    return flags


def _budget_words(obj: Dict[str, Any], cur: str) -> Optional[str]:
    if str(obj.get("daily_budget") or "0") != "0":
        return f"{_money(_major(obj['daily_budget'], cur), cur)} / day"
    if str(obj.get("lifetime_budget") or "0") != "0":
        return f"{_money(_major(obj['lifetime_budget'], cur), cur)} total"
    return None


SPEC_NAMES = 8                  # the interests an ad set's audience names one by one; the rest are counted


def _interest_names(t: Dict[str, Any], key: str = "flexible_spec") -> List[str]:
    """The interests (and behaviours, life events…) an ad set ran with, by Meta's own names: the owner, 2026-11-19
    («avvalgilarni tahlil qilgin yoqilgan qiziqishlarda») — a count alone could not tell which ones brought leads."""
    specs = t.get(key) or []
    specs = [specs] if isinstance(specs, dict) else specs
    names: List[str] = []
    for spec in specs:
        for items in (spec or {}).values():
            for item in items if isinstance(items, list) else []:
                name = str((item or {}).get("name") or (item or {}).get("id") or "") if isinstance(item, dict) else ""
                if name and name not in names:
                    names.append(name)
    return names


def _audience_words(t: Dict[str, Any]) -> Optional[str]:
    if not t:
        return None
    geo = t.get("geo_locations") or {}
    places = [c.get("name") or c.get("key") for c in geo.get("cities") or []]
    places += [r.get("name") or r.get("key") for r in geo.get("regions") or []]
    places += geo.get("countries") or []
    places += [f"{c.get('radius')} km around a point" for c in geo.get("custom_locations") or []]
    parts = [", ".join(str(x) for x in places if x) or None, f"{t.get('age_min', 18)}-{t.get('age_max', 65)}",
             {1: "men", 2: "women"}.get((t.get("genders") or [0])[0], "all genders")]
    if t.get("custom_audiences"):
        parts.append(f"{len(t['custom_audiences'])} custom audience(s)")
    interests, excluded = _interest_names(t), _interest_names(t, "exclusions")
    if interests:
        more = f" (+{len(interests) - SPEC_NAMES} more)" if len(interests) > SPEC_NAMES else ""
        parts.append("interests: " + ", ".join(interests[:SPEC_NAMES]) + more)
    if excluded:
        parts.append("excluded: " + ", ".join(excluded[:SPEC_NAMES]))
    if (t.get("targeting_automation") or {}).get("advantage_audience") == 1:
        parts.append("Advantage+ audience on" + (" (the interests only a suggestion: Meta may go past them)"
                                                 if interests else ""))
    if t.get("publisher_platforms"):                  # each platform with the places chosen on it (the owner, 2026-11-16:
        named = []                                    # «faqat instagram» hid that only reels and story were chosen)
        for platform in t["publisher_platforms"]:
            places = t.get(f"{platform}_positions") or []
            named.append(f"{platform} ({', '.join(places)})" if places else f"{platform} (all its places)")
        parts.append("placements: " + "; ".join(named))
    else:
        parts.append("placements: automatic (Meta chooses)")
    return " · ".join(x for x in parts if x)


def _window(days: Any, since: Any, until: Any, include_today: bool) -> Tuple[Tuple[date, date], Tuple[date, date]]:
    """The period on the company's clock (today's partial day out unless asked) and the one before it."""
    today = _today()
    if since:
        a = date.fromisoformat(str(since))
        b = date.fromisoformat(str(until)) if until else today
    else:
        try:
            n = max(1, min(int(days or 7), 90))
        except (TypeError, ValueError):
            n = 7
        b = today if include_today else today - timedelta(days=1)
        a = b - timedelta(days=n - 1)
    if b < a:
        raise ValueError("until is before since")
    length = (b - a).days + 1
    prev_b = a - timedelta(days=1)
    return (a, b), (prev_b - timedelta(days=length - 1), prev_b)


def _report_rows(level: str, span: Tuple[date, date], ids: List[str], breakdowns: Optional[str] = None) -> List[Dict[str, Any]]:
    params: Dict[str, Any] = {"level": level, "limit": 500, "time_range": {"since": span[0].isoformat(), "until": span[1].isoformat()},
                              "fields": REPORT_FIELDS if not breakdowns else
                              "spend,impressions,inline_link_clicks,actions" if breakdowns == HOURLY else
                              "spend,impressions,reach,inline_link_clicks,actions,video_thruplay_watched_actions"}
    if ids:
        params["filtering"] = [{"field": "campaign.id", "operator": "IN", "value": ids}]
    if breakdowns:
        params["breakdowns"] = breakdowns
    try:
        return _get_all(f"{_act()}/insights", pages=4, **params)
    except MetaError as exc:
        if breakdowns or "field" not in str(exc).lower():
            raise
        params["fields"] = BASE_REPORT_FIELDS          # an account whose API version refuses the video depth: without it
        return _get_all(f"{_act()}/insights", pages=4, **params)


def _breakdown(name: str, brows: List[Dict[str, Any]], total_goal: Optional[str]) -> Dict[str, Any]:
    """The report's segments by age and gender, placement, region, country or the hour of the day; by the hour also
    the cheapest hours and the best clicked."""
    dims = BREAKDOWNS[name].split(",")
    spend_all = sum(_num(r.get("spend")) for r in brows) or 0
    segments = []
    hourly = name == "hour"
    ordered = sorted(brows, key=lambda r: str(r.get(dims[0]))) if hourly else         sorted(brows, key=lambda r: -_num(r.get("spend")))[:15]
    for r in ordered:
        m = _metrics(r, total_goal)
        m["segment"] = str(r.get(dims[0]) or "")[:5] if hourly else " · ".join(str(r.get(d)) for d in dims if r.get(d))
        m["spend_share_pct"] = round(_num(r.get("spend")) / spend_all * 100, 1) if spend_all else None
        segments.append({k: v for k, v in m.items() if v is not None})
    out: Dict[str, Any] = {"by": name, "segments": segments}
    if hourly:                                          # the hours that brought results cheapest, or clicked best
        paid = [s for s in segments if (s.get("result") or {}).get("count", 0) >= SOLID_RESULTS
                and s["result"].get("cost_per_result")]
        seen = [s for s in segments if s.get("impressions", 0) >= MIN_IMPRESSIONS and s.get("ctr_link_pct") is not None]
        out["cheapest_hours"] = [{"hour": s["segment"], "results": s["result"]["count"],
                                  "cost_per_result": s["result"]["cost_per_result"]}
                                 for s in sorted(paid, key=lambda s: s["result"]["cost_per_result"])[:3]]
        out["best_ctr_hours"] = [{"hour": s["segment"], "ctr_link_pct": s["ctr_link_pct"], "impressions": s["impressions"]}
                                 for s in sorted(seen, key=lambda s: -s["ctr_link_pct"])[:3]]
        out["note"] = (f"the hours in the ad account's own time zone; an hour ranks by cost only with {SOLID_RESULTS}+ "
                       f"results, by CTR only with {MIN_IMPRESSIONS}+ impressions. Meta spreads a daily budget over the "
                       "day by itself: hours are set only on a lifetime budget (ad scheduling, in Ads Manager).")
        return out
    paid = [s for s in segments if (s.get("result") or {}).get("count", 0) >= SOLID_RESULTS
            and s["result"].get("cost_per_result")]                # where one result came cheapest, with enough of them
    out["cheapest"] = [{"segment": s["segment"], "results": s["result"]["count"],
                        "cost_per_result": s["result"]["cost_per_result"], "spend_share_pct": s.get("spend_share_pct")}
                       for s in sorted(paid, key=lambda s: s["result"]["cost_per_result"])[:3]]
    out["note"] = f"a segment ranks by cost only with {SOLID_RESULTS}+ results; the 15 that spent most are listed."
    if name in ("region", "country"):        # the owner, 2026-11-19: «Toshkentni o'ziga… boshqa viloyatlar ko'proq lid…?»
        out["note"] += (" A place is here only where the ads were shown: one no campaign aimed at is missing and says "
                        "nothing about its people; Meta's region is where the person was.")
    return out


def _demo_hours() -> List[Dict[str, Any]]:
    """The demo account's day by the hour, as Meta answers it: quiet at night, the evening cheapest."""
    rows = []
    for h in range(8, 24):
        evening = max(0.0, 1 - abs(h - 20) / 6)
        impressions = int(1500 + 2500 * evening)
        chats = int(2 + 9 * evening) if h >= 10 else 1
        rows.append({HOURLY: f"{h:02d}:00:00 - {h:02d}:59:59", "spend": str(round(5.5 + 2.5 * evening, 2)),
                     "impressions": str(impressions), "inline_link_clicks": str(int(impressions * (0.006 + 0.01 * evening))),
                     "actions": [{"action_type": CONVERSATION_ACTION, "value": str(chats)}]})
    return rows


def _goal_campaigns(goal: str, adsets: Dict[str, Dict[str, Any]]) -> List[str]:
    """The campaigns whose ad sets optimize for one of create_campaign's goals (a lead form: leads, quality leads too)."""
    wanted = {LAUNCH[goal]["optimization_goal"]} | {"lead_form": {"QUALITY_LEAD"},
                                                     "profile_visits": {"VISIT_INSTAGRAM_PROFILE"}}.get(goal, set())
    return sorted({str(a.get("campaign_id")) for a in adsets.values()
                   if a.get("campaign_id") and a.get("optimization_goal") in wanted})


def ads_report(level: str = "campaign", days: int = 7, since: Optional[str] = None, until: Optional[str] = None,
               include_today: bool = False, compare: bool = True, breakdown: Optional[str] = None,
               campaign_ids: Optional[List[str]] = None, include_paused: bool = False, limit: int = 20,
               goal: Optional[str] = None) -> Dict[str, Any]:
    """The ad account's results, computed here so the agent only interprets them (the marketolog's ads_report)."""
    if MODE == "mock":                          # the contract's demo report, dated to the period asked
        from agentco import contracts
        out = contracts.demo("ads", "ads_report")
        try:
            span, prev_span = _window(days, since, until, include_today)
        except ValueError as exc:
            return {"error": f"bad date: {exc} (use YYYY-MM-DD)"}
        out["period"] = {"since": span[0].isoformat(), "until": span[1].isoformat(), "days": (span[1] - span[0]).days + 1,
                         "previous": {"since": prev_span[0].isoformat(), "until": prev_span[1].isoformat()}}
        out["as_of"] = _stamp()
        if breakdown == "hour":                     # the demo day by the hour, through the same arithmetic
            out["breakdown"] = _breakdown("hour", _demo_hours(), "CONVERSATIONS")
        return out
    if _missing():
        return _missing()  # type: ignore[return-value]
    level = level if level in ("campaign", "adset", "ad") else "campaign"
    ids = _items(campaign_ids)
    only_goal = str(goal or "").strip().lower() or None       # `goal` is each row's own further down
    if only_goal and only_goal not in LAUNCH:
        return {"error": f"unknown goal {only_goal!r}: one of {', '.join(LAUNCH)}"}
    try:
        limit = max(1, min(int(limit or 20), 50))
    except (TypeError, ValueError):
        limit = 20
    try:
        acct = _account()
        cur = acct["currency"]
        span, prev_span = _window(days, since, until, include_today)
        campaigns, adsets = _objects("campaigns"), _objects("adsets")
        if only_goal:                             # one goal's campaigns, so a region's or an age's cost is that goal's
            mine = _goal_campaigns(only_goal, adsets)
            ids = [i for i in ids if i in mine] if ids else mine
            if not ids:
                return {"error": f"no campaign of this ad account optimizes for {only_goal}", "unavailable": True}
        ads = _objects("ads") if level == "ad" else {}
        stopped = _stopped_ads() if level != "ad" else {}
        now_rows = _report_rows(level, span, ids)
        prev_rows = _report_rows(level, prev_span, ids) if compare else []
        totals_now = _report_rows("account", span, ids)
        totals_prev = _report_rows("account", prev_span, ids) if compare else []
        split = (breakdown, _report_rows("account", span, ids, BREAKDOWNS[breakdown])) if breakdown in BREAKDOWNS else None
    except ValueError as exc:
        return {"error": f"bad date: {exc} (use YYYY-MM-DD)"}
    except MetaError as exc:
        return {"error": str(exc)}
    goals: Dict[str, set] = {}
    for a in adsets.values():
        goals.setdefault(a.get("campaign_id"), set()).add(a.get("optimization_goal"))

    def goal_of(oid: str) -> Optional[str]:
        if level == "campaign":
            g = goals.get(oid) or set()
            return next(iter(g)) if len(g) == 1 else None
        adset = adsets.get(oid) if level == "adset" else adsets.get((ads.get(oid) or {}).get("adset_id"))
        return (adset or {}).get("optimization_goal")
    key = {"campaign": "campaign_id", "adset": "adset_id", "ad": "ad_id"}[level]
    objects = {"campaign": campaigns, "adset": adsets, "ad": ads}[level]
    now_by, prev_by = {r.get(key): r for r in now_rows}, {r.get(key): r for r in prev_rows}
    wanted = set(now_by)
    for oid, obj in objects.items():
        if (not ids or obj.get("campaign_id", oid) in ids) and (obj.get("effective_status") in LIVE or include_paused):
            wanted.add(oid)
    rows = []
    looked: Dict[str, int] = {}                       # the ads' own posts and lead forms looked up in this report
    forms_by: Dict[str, str] = {}                     # a lead campaign's or ad set's form: its first ad's
    leading = {oid for oid in wanted if goal_of(oid) == "LEAD_GENERATION"} if level != "ad" else set()
    if leading:
        try:
            lead_ads = _objects("ads")
        except MetaError:
            lead_ads = {}
        for ad in lead_ads.values():
            owner, fid = ad.get("campaign_id" if level == "campaign" else "adset_id"), _form_of(ad.get("creative") or {})
            if fid and owner in leading:
                forms_by.setdefault(owner, fid)
    for oid in wanted:
        obj, ins = objects.get(oid) or {}, now_by.get(oid) or {}
        goal = goal_of(oid)
        m = _metrics(ins, goal)
        cmp = _compare(m, _metrics(prev_by[oid], goal) if oid in prev_by else None)
        adset = adsets.get(oid) if level == "adset" else adsets.get(obj.get("adset_id")) if level == "ad" else None
        learning = ((adset or {}).get("learning_stage_info") or {}).get("status")
        status = obj.get("effective_status")
        row: Dict[str, Any] = {"id": oid, "name": obj.get("name") or ins.get(f"{level}_name"), "status": status,
                               "goal": goal or (", ".join(sorted(g for g in goals.get(oid, []) if g)) or None),
                               "objective": (campaigns.get(obj.get("campaign_id", oid)) or {}).get("objective") or ins.get("objective"),
                               **m, **cmp}
        if level == "campaign":
            row["budget"] = _budget_words(obj, cur) or "ad set budgets"
            row["dates"] = f"{str(obj.get('start_time') or '?')[:10]} → {str(obj.get('stop_time') or 'ongoing')[:10]}"
        else:
            row["campaign"] = (campaigns.get(obj.get("campaign_id")) or {}).get("name") or ins.get("campaign_name")
        if level == "adset":
            row.update(budget=_budget_words(obj, cur), audience=_audience_words(obj.get("targeting") or {}), learning=learning,
                       interests=_interest_names(obj.get("targeting") or {}),
                       dates=f"{str(obj.get('start_time') or '?')[:10]} → {str(obj.get('end_time') or 'ongoing')[:10]}")
        if level == "ad":
            creative = obj.get("creative") or {}
            row["adset"] = (adsets.get(obj.get("adset_id")) or {}).get("name") or ins.get("adset_name")
            source = _ad_source(creative, looked)
            shown = creative.get("instagram_permalink_url")
            row["creative"] = {k: v for k, v in {
                "title": str(creative.get("title") or "")[:100], "text": str(creative.get("body") or "")[:250],
                "made_from_post": source.get("permalink"), "made_from_post_id": source.get("id"),
                "instagram_post": shown,
                "note": ("instagram_post is the ad's own copy Meta made of made_from_post: the same video and text, "
                         "not another post") if shown and source.get("permalink") and source["permalink"] != shown else None,
            }.items() if v}
            if obj.get("ad_review_feedback"):
                row["review_feedback"] = obj["ad_review_feedback"]
        form_id = _form_of(obj.get("creative") or {}) if level == "ad" else forms_by.get(oid, "")
        if form_id:
            row["lead_form"] = _lead_form_info(form_id, looked)
        row["issues"] = _issues(obj)
        if level != "ad":                        # a campaign or ad set says ACTIVE while Meta keeps its ads off
            row["ads_not_shown"] = [{k: v for k, v in {"ad": a["id"], "name": a.get("name"), "status": a.get("effective_status"),
                                                       "why": _issues(a)}.items() if v}
                                    for a in stopped.values() if a.get(f"{level}_id") == oid]
        row["flags"] = _flags(m, cmp, status, learning, cur)
        if row.get("ads_not_shown") and status not in PROBLEM:
            row["flags"].append(f"{len(row['ads_not_shown'])} of its ads not shown by Meta (ads_not_shown says why): "
                                "the status above is not what runs")
        rows.append({k: v for k, v in row.items() if v not in (None, "", [], {})})
    rows.sort(key=lambda r: (-r.get("spend", 0), r.get("name") or ""))
    spent = {r.get("goal") for r in rows if r.get("spend", 0) > 0}       # one result for the totals only when all
    total_goal = next(iter(spent)) if len(spent) == 1 else None          # that spent optimize for the same goal
    if total_goal not in RESULTS and total_goal not in ("REACH", "IMPRESSIONS"):
        total_goal = None
    totals = _metrics(totals_now[0] if totals_now else {}, total_goal)
    totals.update(_compare(totals, _metrics(totals_prev[0], total_goal) if totals_prev else None))
    out: Dict[str, Any] = {
        "account": {k: acct.get(k) for k in ("name", "id", "currency", "status", "spent_total", "balance_due")},
        "currency": cur, "level": level,
        "period": {"since": span[0].isoformat(), "until": span[1].isoformat(), "days": (span[1] - span[0]).days + 1,
                   "previous": {"since": prev_span[0].isoformat(), "until": prev_span[1].isoformat()}},
        "totals": totals, "rows_total": len(rows), "rows": rows[:limit], "source": "Meta Marketing API",
        "as_of": _stamp()}
    out["account"]["status"] = STATUS.get(acct.get("status"), acct.get("status"))
    if ids:
        out["campaign_ids"] = ids
    if only_goal:
        out["goal"] = only_goal
    if split:
        out["breakdown"] = _breakdown(split[0], split[1], total_goal)
        segs, had = out["breakdown"]["segments"], (totals.get("result") or {}).get("count") or 0
        if had and segs and not any((s.get("result") or {}).get("count") for s in segs):
            # Meta answers some results without this split (Direct conversations by region, seen live 2026-11-19:
            # 863 in the totals, 0 in every region): unknown there, never 0
            for s in segs:
                s.pop("result", None)
                s.pop(BY_OPTIMIZATION.get(total_goal or "", ""), None)
            out["breakdown"]["cheapest"] = []
            out["breakdown"]["note_results"] = (f"Meta gives no {totals['result']['name']} by {split[0]} ({had} in the "
                                                "totals, none in any segment): each segment's result is unknown, not 0; "
                                                "only spend, reach and clicks compare here")
        if not total_goal and len(spent) > 1:
            out["breakdown"]["note_goals"] = ("the campaigns optimize for different goals, so no segment has a cost per "
                                              "result: ask again with goal (e.g. goal: lead_form) for that goal's own")
    out["notes"] = ["Results use Meta's own attribution (by default 7-day click / 1-day view); today's partial day is "
                    "out unless include_today.", "flags are facts for the ads-analysis rules, not verdicts."]
    if not total_goal and len(spent) > 1:
        out["notes"].append("The campaigns optimize for different goals, so the totals have no one result: read each row's.")
    return out


# ------------------------------------------------------------------ ad_comments

AD_COMMENTS_NOTE = "Authors are left out on purpose. Group the comments by theme, count them, quote short examples."
AD_MEDIA = 15                   # the ads' Instagram posts read in one answer, the ones that spent most first


def ad_comments(days: int = 7, campaign_ids: Optional[List[str]] = None, limit: int = 100) -> Dict[str, Any]:
    """The comments under the ads that ran in the last N days: each ad's Instagram post (made from our post, or only for
    the ad), its comments of those days without who wrote them, and whether the company answered."""
    try:
        days, limit = max(1, min(int(days or 7), 30)), max(1, min(int(limit or 100), 200))
    except (TypeError, ValueError):
        days, limit = 7, 100
    if MODE == "mock":
        from agentco import contracts
        from agentco.runtime.clock import company_now
        out = contracts.demo("ads", "ad_comments")
        now = company_now()
        for n, c in enumerate(out.get("comments") or []):          # within the days asked, newest first
            c["date"] = (now - timedelta(hours=3 + 7 * n)).strftime("%Y-%m-%d %H:%M")
        out["days"], out["as_of"] = days, _stamp()
        return out
    if _missing():
        return _missing()  # type: ignore[return-value]
    ids = _items(campaign_ids)
    span = (_today() - timedelta(days=days - 1), _today())
    try:
        ran = _report_rows("ad", span, ids)
        ads, campaigns = _objects("ads"), _objects("campaigns")
    except MetaError as exc:
        return {"error": str(exc)}
    spent = sorted((r for r in ran if r.get("ad_id") in ads), key=lambda r: -_num(r.get("spend")))
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    seen, read, rows, errors = set(), [], [], []
    for r in spent:
        ad = ads[r["ad_id"]]
        creative = ad.get("creative") or {}
        media = str(creative.get("effective_instagram_media_id") or "")
        if not media or media in seen:
            continue
        seen.add(media)
        if len(seen) > AD_MEDIA:
            break
        name, campaign = ad.get("name"), (campaigns.get(ad.get("campaign_id")) or {}).get("name")
        try:
            info = _call("GET", media, fields="username,permalink,comments_count")
            got = _call("GET", f"{media}/comments", fields="text,timestamp,like_count,username,replies.limit(1){id}",
                        limit=50)
        except MetaError as exc:
            errors.append({"ad": name, "error": str(exc)[:200]})
            continue
        me = str(info.get("username") or "")
        read.append({"ad": name, "campaign": campaign,
                     "link": info.get("permalink") or creative.get("instagram_permalink_url"),
                     "comments_total": info.get("comments_count")})
        for c in got.get("data") or []:
            try:
                stamp = datetime.strptime(str(c.get("timestamp"))[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if stamp < cutoff or (me and c.get("username") == me):
                continue                                        # too old, or the company's own reply
            from agentco.runtime.clock import local
            rows.append({"text": c.get("text"), "date": local(stamp).strftime("%Y-%m-%d %H:%M"),
                         "likes": c.get("like_count", 0), "answered": bool((c.get("replies") or {}).get("data")),
                         "ad": name, "campaign": campaign})
    if not read and errors:
        return {"error": "the ads' Instagram posts could not be read: the ads token needs instagram_basic and "
                         "instagram_manage_comments on the brand's Instagram account (" + errors[0]["error"] + ")",
                "errors": errors}
    rows.sort(key=lambda c: c["date"], reverse=True)
    rows = rows[:limit]
    out: Dict[str, Any] = {"days": days, "count": len(rows), "unanswered": sum(1 for c in rows if not c["answered"]),
                           "ads": read, "comments": rows, "note": AD_COMMENTS_NOTE, "source": "Meta Graph API",
                           "as_of": _stamp()}
    if not spent:
        out["note"] = "no ad ran in these days. " + AD_COMMENTS_NOTE
    elif not read and not errors:
        out["note"] = "the ads that ran show no Instagram post (Facebook only, or Meta did not say which). " + AD_COMMENTS_NOTE
    if errors:
        out["errors"] = errors
    return out


# ------------------------------------------------------------------ explore

# What an agent may read when the questions above do not reach it (agentco/explore.py): the Marketing API's read
# endpoints (developers.facebook.com/docs/marketing-api/reference), GET only, and only this company's ad account:
# {ad_account} is META_AD_ACCOUNT_ID, filled here and never by the agent; an {object_id} must be a campaign, ad set, ad
# or creative whose account_id is this account's (checked first). Nothing here creates, changes or deletes: the
# changes are the tools above, each approved by a person.

INSIGHT_FIELDS = "spend,impressions,reach,frequency,clicks,ctr,cpc,cpm,actions,cost_per_action_type"
INSIGHT_PARAMS = {
    "fields": INSIGHT_FIELDS + ",campaign_name,adset_name,ad_name,inline_link_clicks,video_play_actions",
    "level": "account | campaign | adset | ad (rows per campaign, ad set or ad)",
    "date_preset": "today, yesterday, last_7d, last_14d, last_30d, last_90d, this_month, last_month, maximum (default last_30d)",
    "time_range": '{"since": "YYYY-MM-DD", "until": "YYYY-MM-DD"} (instead of date_preset)',
    "time_increment": "1 (a row a day) | 7 | monthly | all_days", "breakdowns": "age, gender, country, region, "
    "publisher_platform, platform_position, device_platform", "action_breakdowns": "action_type (with actions in fields)",
    "filtering": '[{"field": "campaign.id", "operator": "IN", "value": ["…"]}]', "sort": "spend_descending", "limit": "≤ 100"}
MONEY = "budgets and account money in cents (÷ 100; JPY, KRW, IDR … in whole units)"
EXPLORE = [
    {"id": "account", "method": "GET", "path": "{ad_account}",
     "about": f"the ad account: status, why disabled, currency, time zone, spent in all, balance due, spending cap ({MONEY})",
     "fields": "name,account_status,disable_reason,currency,timezone_name,amount_spent,balance,spend_cap,min_daily_budget,created_time",
     "params": {"fields": "name,account_status,disable_reason,currency,timezone_name,amount_spent,balance,spend_cap,"
                          "min_daily_budget,is_prepay_account,business_name"}},
    {"id": "campaigns", "method": "GET", "path": "{ad_account}/campaigns", "about": f"the account's campaigns ({MONEY})",
     "fields": "id,name,status,effective_status,objective,daily_budget,lifetime_budget,budget_remaining,start_time,stop_time,created_time",
     "params": {"fields": "id,name,status,effective_status,objective,daily_budget,lifetime_budget,budget_remaining,start_time,"
                          "stop_time,bid_strategy,issues_info", "effective_status": '["ACTIVE","PAUSED"]', "limit": "≤ 100",
                "after": "the cursor from the last answer's paging"}},
    {"id": "adsets", "method": "GET", "path": "{ad_account}/adsets", "about": f"the account's ad sets: budget, dates, audience ({MONEY})",
     "fields": "id,name,campaign_id,status,effective_status,daily_budget,lifetime_budget,start_time,end_time,optimization_goal,billing_event",
     "params": {"fields": "id,name,campaign_id,status,effective_status,daily_budget,end_time,optimization_goal,targeting",
                "effective_status": '["ACTIVE"]', "limit": "≤ 100", "after": "cursor"}},
    {"id": "ads", "method": "GET", "path": "{ad_account}/ads", "about": "the account's ads and the creative of each",
     "fields": "id,name,campaign_id,adset_id,status,effective_status,created_time,creative{id,name}",
     "params": {"fields": "id,name,adset_id,status,effective_status,creative{id,name},issues_info", "effective_status": '["ACTIVE"]',
                "limit": "≤ 100", "after": "cursor"}},
    {"id": "creatives", "method": "GET", "path": "{ad_account}/adcreatives", "about": "the account's creatives: text, button, Instagram post",
     "fields": "id,name,status,title,body,call_to_action_type,effective_instagram_media_id,instagram_permalink_url,thumbnail_url",
     "params": {"fields": "id,name,title,body,call_to_action_type,object_story_spec,instagram_permalink_url", "limit": "≤ 100"}},
    {"id": "insights", "method": "GET", "path": "{ad_account}/insights",
     "about": "numbers for the whole account, or a row per campaign, ad set or ad (level): spend, reach, clicks, results; "
              "spend in the account's currency", "params": INSIGHT_PARAMS},
    {"id": "item", "method": "GET", "path": "{object_id}", "about": f"one campaign, ad set, ad or creative of this account ({MONEY})",
     "fields": "id,name,status", "params": {"object_id": "its id (from campaigns, adsets, ads, creatives)",
                                           "fields": "e.g. id,name,status,effective_status,daily_budget,targeting,issues_info"}},
    {"id": "item_insights", "method": "GET", "path": "{object_id}/insights", "about": "numbers for one campaign, ad set or ad of this account",
     "params": dict({"object_id": "the campaign's, ad set's or ad's id"}, **INSIGHT_PARAMS)},
    {"id": "item_children", "method": "GET", "path": "{object_id}/{edge}",
     "about": "the ad sets or ads of one campaign, the ads of one ad set, the creatives of an ad set or ad",
     "choices": {"edge": ["adsets", "ads", "adcreatives"]}, "fields": "id,name,status",
     "params": {"object_id": "the campaign's, ad set's or ad's id", "edge": "adsets | ads | adcreatives", "fields": "id,name,status,…"}},
    {"id": "custom_audiences", "method": "GET", "path": "{ad_account}/customaudiences",
     "about": "the account's custom and lookalike audiences: kind, size, whether they can be used",
     "fields": "id,name,subtype,approximate_count_lower_bound,approximate_count_upper_bound,delivery_status,operation_status,time_updated",
     "params": {"limit": "≤ 100"}},
    {"id": "saved_audiences", "method": "GET", "path": "{ad_account}/saved_audiences", "about": "the account's saved audiences: targeting, size",
     "fields": "id,name,description,targeting,approximate_count_lower_bound,approximate_count_upper_bound,time_updated",
     "params": {"limit": "≤ 100"}},
    {"id": "activity", "method": "GET", "path": "{ad_account}/activities",
     "about": "the account's history of changes: what was switched on or off, budgets changed, by whom, when",
     "fields": "event_time,date_time_in_timezone,event_type,translated_event_type,object_type,object_name,object_id,actor_name,extra_data",
     "params": {"since": "unix time or YYYY-MM-DD", "until": "unix time or YYYY-MM-DD", "limit": "≤ 100"}},
    {"id": "delivery_estimate", "method": "GET", "path": "{ad_account}/delivery_estimate",
     "about": "how many people an audience could reach per day (an estimate: nothing is created)",
     "params": {"optimization_goal": "LINK_CLICKS, REACH, POST_ENGAGEMENT …",
                "targeting_spec": '{"geo_locations": {"countries": ["UZ"]}, "age_min": 18, "age_max": 45}'}},
]
REFUSED_PARAMS = {"method", "path", "batch", "access_token", "appsecret_proof", "callback", "suppress_http_code", "debug",
                  "transport", "include_headers"}
SECRET_WORDS = re.compile(r"token|secret|password|permission|\.as\(|\baccounts\b", re.I)
PARAM_NAME = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
MAX_LIMIT = 100


def _explore_params(params: Dict[str, Any]) -> Dict[str, Any]:
    """The agent's parameters, checked: plain names; no method override or batch (a GET stays a read); nothing that
    reaches a token, a permission or the Pages behind the account (promote_pages{access_token}); no renamed fields."""
    out = {}
    for name, value in params.items():
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
        if not PARAM_NAME.match(str(name)) or name in REFUSED_PARAMS or SECRET_WORDS.search(str(name)) or SECRET_WORDS.search(text):
            raise MetaError(f"'{name}' cannot be used here: explore reads only the ad account's own data, never keys or permissions")
        if name == "fields" and isinstance(value, list):
            value = ",".join(map(str, value))
        if name == "limit":
            try:
                value = max(1, min(int(value), MAX_LIMIT))
            except (TypeError, ValueError):
                raise MetaError("limit must be a number") from None
        out[name] = value
    return out


def _own_object(object_id: str, act: str) -> None:
    """Raises unless object_id is a campaign, ad set, ad or creative of this ad account (their account_id)."""
    if not re.fullmatch(r"\d{1,25}", object_id):
        raise MetaError("object_id must be the number of a campaign, ad set, ad or creative of this ad account")
    try:
        got = _call("GET", object_id, fields="account_id")
    except MetaError as exc:
        raise MetaError(f"{object_id} is not a campaign, ad set, ad or creative of this company's ad account ({exc})") from None
    if str(got.get("account_id") or "") != act[4:]:
        raise MetaError(f"{object_id} is not in this company's ad account: only its own campaigns, ad sets and ads can be explored")


def _clean(data: Any, token: str) -> Any:
    """An answer without paging links (they carry the token; the cursors stay) and anything named or holding a token."""
    if isinstance(data, dict):
        out = {}
        for k, v in data.items():
            if "token" in str(k).lower():
                continue
            if k == "paging" and isinstance(v, dict):
                v = {pk: pv for pk, pv in v.items() if pk not in ("next", "previous")}
            out[k] = _clean(v, token)
        return out
    if isinstance(data, list):
        return [_clean(v, token) for v in data]
    if isinstance(data, str) and token and token in data:
        return data.replace(token, "***")
    return data


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Any:
    act = _act()
    query = _explore_params(params)
    head = path.split("/", 1)[0]
    if head != act:
        _own_object(head, act)
    return _clean(_call(method, path, **query), _env("META_SYSTEM_USER_TOKEN"))


def _explore_one(endpoint=None, params=None):
    """Read what the questions above do not give, from EXPLORE only (agentco/explore.py), on this ad account only."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    act = _act() if MODE != "mock" else "act_demo"
    if MODE != "mock" and not re.fullmatch(r"act_\d{1,25}", act):
        return {"error": "META_AD_ACCOUNT_ID must be the ad account's number, act_… (Meta Business settings → Ad accounts)"}
    if isinstance(params, dict):
        params = dict(params)
        given = str(params.pop("ad_account", act) or act)
        if (given if given.startswith("act_") else f"act_{given}") != act:
            return {"error": "explore reads only the company's own ad account"}
        entry = next((e for e in EXPLORE if e["id"] == endpoint), None)
        if entry and "fields" not in params:
            if entry["id"] in ("insights", "item_insights"):
                level = str(params.get("level") or "")
                params["fields"] = INSIGHT_FIELDS + (f",{level}_id,{level}_name" if level in ("campaign", "adset", "ad") else "")
            elif entry.get("fields"):
                params["fields"] = entry["fields"]
    endpoints = [dict(e, path=e["path"].replace("{ad_account}", act)) for e in EXPLORE]
    try:
        return ex.run("Meta ads", endpoints, _explore_fetch, endpoint, params, MODE)
    except MetaError as exc:
        return {"error": str(exc)}


def explore(endpoint=None, params=None):
    """explore on one brand's ad account: params may carry `brand` (META_BRANDS); without brands, the one account."""
    brand = ""
    if isinstance(params, dict) and "brand" in params:
        params = dict(params)
        brand = str(params.pop("brand") or "")
    brands = _ad_brands()
    if not _brands():
        return _explore_one(endpoint, params)
    if not brand and len(brands) > 1 and endpoint:
        return _which_brand()
    found = _brand(brand) if brand else next(iter(brands.items()), None)
    if not found or not found[1].get("ad_account_id"):
        return {"error": f"no ad account for «{brand}»: the brands with one are {', '.join(_brand_names())}"}
    with _as(_account_of(*found)):
        return _explore_one(endpoint, params)


# ------------------------------------------------------------------ readiness: what each brand lacks to launch ads

ADS_PERMISSIONS = ("ads_management", "ads_read", "instagram_basic")   # without instagram_basic Meta hides the
                                                                         # Instagram accounts: no ad can show as one
LEAST_DAILY = {"UZS": 10000.0}          # a daily limit under this (in that currency) refuses every campaign
BLOCKING = ("connector_real", "ad_account_id", "account_own", "page_id", "page_own", "ig_user_id", "token", "token_kind",
            "permissions",
            "account",
            "account_active", "payment", "daily_limit", "account_role", "app_live", "policy", "page", "page_role",
            "page_ig",
            "ad_account_ig")
CAN_ADVERTISE = ("ADVERTISE", "MANAGE")  # the ad account's tasks that make ads: Advertiser, or Admin
MUST_KNOW = ("connector_real", "permissions", "account", "account_active", "page", "page_ig")


DEV_MODE = re.compile(r"development mode|in development|режиме разработки|общедоступн|must be public", re.I)
APP_LIVE_FIX = ("the Meta app whose token runs the ads is in development mode, and Meta makes no ad from a post with it: "
                "make the app Live (developers.facebook.com → the app → Publish; Meta asks for the business portfolio's "
                "verification first), or run the ads with the token of a system user of an app that is Live")


def _creative_check(media_id: str) -> Dict[str, Any]:
    """Meta's own check of an ad creative made from one of our Instagram posts (validate_only: nothing made). a client,
    2026-11-25: the campaign and its ad set passed, the owner approved, then Meta refused the ad itself — «Публикация
    оформления рекламы была создана приложением в режиме разработки. Приложение должно быть общедоступно» — the token's
    app was not Live. {ok, error, fix?, app_live?}: app_live False when that is the reason."""
    said = _validated(f"{_act()}/adcreatives", lambda: dict(
        name="check", **_launch_creative("engagement", LAUNCH["engagement"], str(media_id), None, "", "", "",
                                         "https://www.instagram.com/", "")))
    out: Dict[str, Any] = {"ok": said["ok"], "error": said.get("error"), "limited": said.get("limited")}
    if not said["ok"] and DEV_MODE.search(str(said.get("error") or "")):
        out.update(app_live=False, fix=APP_LIVE_FIX)
    return out


UNCERTIFIED = re.compile(r"certification required|non-discrimination|недискриминац", re.I)
POLICY_FIX = ("Meta makes no ad for this business until one of its admins has accepted Meta's non-discrimination policy. "
              "Only a person with full control of the business portfolio can do it, once, in their own Facebook login: "
              "business.facebook.com → Settings → Users → System users → the notice at the top of the page → review and "
              "accept (Meta's help page about it only explains: nothing is accepted there). Trying again before it is "
              "accepted is refused the same way")
POLICY_GOALS = ("video_views", "reach", "engagement", "link_clicks", "messages", "profile_visits", "lead_form")


def _policy_check(media_id: str, currency: str) -> Optional[Dict[str, Any]]:
    """Whether a Business admin has accepted Meta's non-discrimination policy. A client's account, 2026-11-28: the account was
    «ready», the campaign, the ad set and the creative were made, and Meta refused the ad itself — «Certification
    Required — A business admin must review and accept our non-discrimination policy before you can run ads»
    (subcode 2859024). Meta says it only for an ad that has an ad set, so: an ad from our newest post with its ad set
    (adset_spec), validate_only (nothing made), under a campaign already in the account — three tries at most.
    {ok, error?, fix?, limited?} for a plain answer (accepted, not accepted, the call limit); None when there was no
    campaign to ask under or Meta refused the test for another reason: not known, never a no."""
    try:
        listed = _call("GET", f"{_act()}/campaigns", fields="id,objective,daily_budget,lifetime_budget",
                       effective_status=["ACTIVE", "PAUSED"], limit=100).get("data", [])
    except MetaError:
        return None
    under = [(g, str(c["id"])) for g in POLICY_GOALS
             for c in [next((c for c in listed if c.get("objective") == LAUNCH[g]["objective"]
                             and not c.get("daily_budget") and not c.get("lifetime_budget")), None)] if c][:3]
    for goal, camp in under:
        spec = LAUNCH[goal]

        def fields() -> Dict[str, Any]:
            adset: Dict[str, Any] = {
                "name": "check", "campaign_id": camp, "status": "PAUSED", "billing_event": "IMPRESSIONS",
                "daily_budget": _minor(max(1.0, LEAST_DAILY.get(currency, 1.0) * 2), currency),
                "optimization_goal": spec["optimization_goal"], "bid_strategy": "LOWEST_COST_WITHOUT_CAP",
                "end_time": int(time.time()) + 5 * 86400,
                "targeting": {"geo_locations": {"countries": ["UZ"]}, "age_min": 18,
                              "publisher_platforms": ["instagram"], "instagram_positions": ["stream"]}}
            if spec["destination_type"]:
                adset["destination_type"] = spec["destination_type"]
            if spec["promote_page"]:
                adset["promoted_object"] = {"page_id": _env("META_PAGE_ID")}
            return dict(name="check", status="PAUSED", adset_spec=adset,
                        creative=_launch_creative("engagement", LAUNCH["engagement"], str(media_id), None, "", "", "",
                                                  "https://www.instagram.com/", ""))
        said = _validated(f"{_act()}/ads", fields)
        if said["ok"]:
            return {"ok": True}
        if UNCERTIFIED.search(str(said.get("error") or "")):
            return {"ok": False, "error": said.get("error"), "fix": POLICY_FIX}
        if said.get("limited"):
            return {"ok": None, "error": said.get("error"), "limited": True}
    return None


def _role() -> Tuple[Optional[bool], Dict[str, Any]]:
    """Whether the token's own user may make ads in this ad account: among the account's assigned users with
    ADVERTISE or MANAGE (Advertiser or Admin). Reading needs no role — a business's system user reads its every ad
    account — so a client's new account was «ready» while Meta refused every new ad («обратитесь к администратору и
    получите разрешение с ролью "Рекламодатель"», 2026-11-24; the owner: «manashu huquqni ham tekshiradigan test»).
    Unknown (None) for an ad account of no business: Meta lists its assigned users only within one."""
    me = str(_call("GET", "me", fields="id").get("id") or "")
    business = str((_call("GET", _act(), fields="business{id}").get("business") or {}).get("id") or "")
    if not me or not business:
        return None, {}
    users: List[Dict[str, Any]] = []
    after: Optional[str] = None
    for _ in range(5):                                  # 100 a page: an ad account has a handful
        got = _call("GET", f"{_act()}/assigned_users", business=business, fields="tasks", limit=100,
                    **({"after": after} if after else {}))
        users += got.get("data") or []
        paging = got.get("paging") or {}
        after = (paging.get("cursors") or {}).get("after") if paging.get("next") else None
        if not after:
            break
    tasks = next((list(u.get("tasks") or []) for u in users if str(u.get("id") or "") == me), None)
    return any(t in CAN_ADVERTISE for t in tasks or []), {"tasks": tasks or []}


PAGE_CAN_ADVERTISE = ("ADVERTISE", "MANAGE")  # the page's tasks that make ads in its name: Advertiser, or Admin


def _page_tasks(page: str) -> Optional[List[str]]:
    """The token's own tasks on the brand's Facebook page: an ad made in the page's name needs its user to have a role
    there too, as in the ad account (`_role`; the owner: «yetarli role berilmagan»ni ham tekshirsin, 2026-12-03).
    Meta's list of the pages the user has a role on (me/accounts) first, then the page's assigned users within its
    business. []: no role there; None: Meta did not say."""
    listed = False                                        # Meta answered its list of the user's pages
    try:
        after: Optional[str] = None
        for _ in range(5):
            got = _call("GET", "me/accounts", fields="id,tasks", limit=100, **({"after": after} if after else {}))
            for p in got.get("data") or []:
                if str(p.get("id") or "") == page:
                    return [str(t) for t in p.get("tasks") or []]
            paging = got.get("paging") or {}
            after = (paging.get("cursors") or {}).get("after") if paging.get("next") else None
            if not after:
                break
        listed = True
    except MetaError:
        pass                                            # pages_show_list not given: ask the page itself
    try:
        me = str(_call("GET", "me", fields="id").get("id") or "")
        business = str((_call("GET", page, fields="business{id}").get("business") or {}).get("id") or "")
        if me and business:
            users = _call("GET", f"{page}/assigned_users", business=business, fields="tasks", limit=100).get("data") or []
            tasks = next((list(u.get("tasks") or []) for u in users if str(u.get("id") or "") == me), None)
            return [str(t) for t in tasks or []]
    except MetaError:
        pass
    return [] if listed else None


def _accounts_to_check(brand: str) -> List[Tuple[str, Dict[str, str]]]:
    """(brand name, its settings) for every brand of META_BRANDS — those without an ad account too, to say so — or
    the company's one account of .env."""
    brands = _brands()
    if not brands:
        one = {"ad_account_id": os.environ.get("META_AD_ACCOUNT_ID", ""), "page_id": os.environ.get("META_PAGE_ID", ""),
               "ig_user_id": os.environ.get("META_IG_USER_ID", ""), "instagram": ""}
        return [("", one)]
    want = _plain(brand)
    return [(b.get("name") or key, b) for key, b in brands.items()
            if not want or want in {_plain(key), _plain(b.get("name")), _plain(b.get("instagram"))}]


def _ready_one(name: str, b: Dict[str, str], shares_page: Optional[List[str]] = None,
               shares_account: Optional[List[str]] = None) -> Dict[str, Any]:
    """One brand's checks: what its settings hold (always), then what Meta says (real mode, keys present): ok true,
    false, or null when it could not be told. Ids, never words: the page says them in the person's language."""
    token_var = b.get("ads_token") or "META_SYSTEM_USER_TOKEN"
    acc = {"META_AD_ACCOUNT_ID": b.get("ad_account_id", ""), "META_PAGE_ID": b.get("page_id", ""),
           "META_IG_USER_ID": b.get("ig_user_id", ""), "META_SYSTEM_USER_TOKEN": os.environ.get(token_var, ""),
           "_brand": name}
    checks: List[Dict[str, Any]] = []

    def add(cid: str, ok: Optional[bool], **detail: Any) -> None:
        checks.append({"id": cid, "ok": ok, **{k: v for k, v in detail.items() if v not in (None, "", [])}})
    add("connector_real", MODE == "real")
    add("ad_account_id", bool(acc["META_AD_ACCOUNT_ID"]))
    if acc["META_AD_ACCOUNT_ID"]:                             # one ad account per brand: its spend and results its own
        add("account_own", not shares_account, also=", ".join(shares_account or []))
    add("page_id", bool(acc["META_PAGE_ID"]))
    if acc["META_PAGE_ID"]:                                   # one Facebook page can stand for one Instagram account
        add("page_own", not shares_page, also=", ".join(shares_page or []))
    add("ig_user_id", bool(acc["META_IG_USER_ID"]))
    token = acc["META_SYSTEM_USER_TOKEN"]
    add("token", bool(token), var=token_var)
    if token:
        add("token_kind", not token.startswith("IG"))           # an Instagram-login token cannot run ads
    out: Dict[str, Any] = {"brand": name, "instagram": b.get("instagram", "").lstrip("@"), "ad_account": None}
    live = MODE == "real" and token and not token.startswith("IG") and acc["META_AD_ACCOUNT_ID"]
    if live:
        with _as(acc):
            granted: set = set()
            try:
                granted = {p.get("permission") for p in _call("GET", "me/permissions").get("data") or []
                           if p.get("status") == "granted"}
                add("permissions", all(p in granted for p in ADS_PERMISSIONS),
                    missing=[p for p in ADS_PERMISSIONS if p not in granted])
            except MetaError as exc:
                add("permissions", None, error=str(exc)[:200], limited=_limited(exc) or None)
            a: Dict[str, Any] = {}
            try:
                try:
                    a = _call("GET", _act(), fields="name,account_status,disable_reason,currency,funding_source_details")
                    paid: Optional[bool] = bool(a.get("funding_source_details"))
                except MetaError as exc:
                    if "field" not in str(exc).lower() and "permission" not in str(exc).lower():
                        raise
                    a, paid = _call("GET", _act(), fields="name,account_status,disable_reason,currency"), None
                status = STATUS.get(a.get("account_status"), a.get("account_status"))
                out["ad_account"] = {"id": _act(), "name": a.get("name"), "currency": a.get("currency"), "status": status}
                add("account", True, name=a.get("name"), currency=a.get("currency"))
                add("account_active", a.get("account_status") == 1, status=status)
                add("payment", paid)
                cap, _ = _limits()
                cur = str(a.get("currency") or "")
                add("daily_limit", cap >= LEAST_DAILY.get(cur, 1.0), cap=cap, currency=cur)
            except MetaError as exc:
                add("account", None if _limited(exc) else False, error=str(exc)[:200], limited=_limited(exc) or None)
            try:                                       # the token's own role in this ad account: reading needs none
                role, detail = _role()
                add("account_role", role, **detail)
            except MetaError as exc:
                add("account_role", None, error=str(exc)[:200], limited=_limited(exc) or None)
            try:                                       # an ad from our newest post, checked by Meta (nothing made): is
                newest = (_call("GET", f"{acc['META_IG_USER_ID']}/media", fields="id", limit=1)  # the token's app Live
                          .get("data") or [{}])[0].get("id") if acc["META_IG_USER_ID"] else None
                if newest:
                    made = _creative_check(newest)
                    add("app_live", True if made["ok"] else False if made.get("app_live") is False else None,
                        error=None if made["ok"] else made.get("error"), fix=made.get("fix"),
                        limited=made.get("limited"))
                    said = _policy_check(newest, str(a.get("currency") or "")) if made["ok"] else None
                    if said:                           # the non-discrimination policy, accepted by a Business admin
                        add("policy", said["ok"], error=said.get("error"), fix=said.get("fix"),
                            limited=said.get("limited"))
            except MetaError as exc:
                add("app_live", None, error=str(exc)[:200], limited=_limited(exc) or None)
            if acc["META_PAGE_ID"]:
                try:
                    page = _call("GET", acc["META_PAGE_ID"], fields="name,instagram_business_account{id,username}")
                    linked = page.get("instagram_business_account") or {}
                    add("page", True, name=page.get("name"))
                    if linked:
                        add("page_ig", str(linked.get("id") or "") == acc["META_IG_USER_ID"], linked=linked.get("username"))
                    elif "instagram_basic" not in granted:             # Meta hides it without that permission
                        add("page_ig", None, needs="instagram_basic")
                    else:
                        add("page_ig", False)
                except MetaError as exc:
                    add("page", None if _limited(exc) else False, error=str(exc)[:200], limited=_limited(exc) or None)
                try:                                   # the token's own role on the page: an ad in its name needs one
                    tasks = _page_tasks(acc["META_PAGE_ID"])
                    if tasks is None:
                        add("page_role", None, needs="pages_show_list")
                    else:
                        add("page_role", any(t in PAGE_CAN_ADVERTISE for t in tasks), tasks=tasks or ["—"],
                            need=" / ".join(PAGE_CAN_ADVERTISE))
                except MetaError as exc:
                    add("page_role", None, error=str(exc)[:200], limited=_limited(exc) or None)
            try:
                ours = {str(x.get("id")) for x in _call("GET", f"{_act()}/instagram_accounts", fields="id,username",
                                                       limit=100).get("data") or []}
                by_page = any(c.get("id") == "page_ig" and c.get("ok") is True for c in checks)
                if acc["META_IG_USER_ID"] in ours or by_page:   # added to the ad account, or linked to the ads' page:
                    add("ad_account_ig", True, via="ad_account" if acc["META_IG_USER_ID"] in ours else "page")  # either runs
                elif not ours and "instagram_basic" not in granted:
                    add("ad_account_ig", None, needs="instagram_basic")
                else:
                    add("ad_account_ig", False)                  # neither: Meta cannot show the ads on its Instagram
            except MetaError:
                add("ad_account_ig", None)
            ok, why = _lead_access() if acc["META_PAGE_ID"] else (False, "page_id")
            limited = _limited(why)
            add("lead_form", None if limited else ok, why=why, limited=limited or None)
    own_page = next((c for c in checks if c["id"] == "page_own"), None)
    linked = next((c for c in checks if c["id"] == "page_ig"), None)
    if own_page and own_page["ok"] is False and linked and linked["ok"] is True:
        own_page["ok"] = True                             # the page is linked to THIS brand's Instagram: it is its own;
        own_page["typed_also_for"] = own_page.pop("also", "")   # the other brand that typed it is the one to fix
    blocking = [c for c in checks if c["id"] in BLOCKING]
    known = all(c["ok"] is True for c in blocking if c["id"] in MUST_KNOW)      # an unknown payment may still be fine
    missing = [c["id"] for c in blocking if c["ok"] is False]
    ready = bool(live) and known and not missing
    lead = next((c for c in checks if c["id"] == "lead_form"), None)
    goals: Dict[str, Dict[str, Any]] = {}                 # which kinds of campaign it can launch, and what stops each
    for goal in LAUNCH:
        why = list(missing) + (["lead_form"] if goal == "lead_form" and not (lead and lead["ok"]) else [])
        goals[goal] = {"ok": False, "why": why} if why else {"ok": True if ready else None, "why": []}
    out.update(checks=checks, ready=ready, missing=missing, goals=goals)
    return out


def readiness(brand: str = "") -> Dict[str, Any]:
    """What each brand lacks to launch ads: its settings (ad account, page, Instagram, the token and its kind), then,
    with the real system, what Meta says — the token's permissions, the ad account's state and payment method, the daily
    limit in its currency, the page linked to the Instagram account and that account added to the ad account, and
    whether a lead form can run. Reads only; nothing is changed."""
    cap, days = _limits()
    pages: Dict[str, List[str]] = {}
    for name, b in _accounts_to_check(""):
        if b.get("page_id"):
            pages.setdefault(b["page_id"], []).append(name)
    shared = {name: [o for o in pages[b["page_id"]] if o != name] for name, b in _accounts_to_check("") if b.get("page_id")}
    acts: Dict[str, List[str]] = {}
    for name, b in _accounts_to_check(""):
        if b.get("ad_account_id"):
            acts.setdefault(str(b["ad_account_id"]).replace("act_", "").strip(), []).append(name)
    same_act = {name: [o for o in acts[str(b["ad_account_id"]).replace("act_", "").strip()] if o != name]
                for name, b in _accounts_to_check("") if b.get("ad_account_id")}
    out: Dict[str, Any] = {"mode": MODE, "brands": [_ready_one(name, b, shared.get(name), same_act.get(name))
                                                    for name, b in _accounts_to_check(brand)],
                           "limits": {"max_daily_budget": cap, "max_days": days}, "as_of": _stamp()}
    if MODE == "mock":
        out["demo"] = True
        out["note"] = "the ads system is in demo mode: only the settings were checked; Meta itself was not asked"
    return out


def launch_check(name: str = "", post_id: str = "", daily_budget: float = 0, end_date: str = "", link: str = "",
                 cities: Optional[List[str]] = None, countries: Optional[List[str]] = None,
                 age_min: Optional[int] = None, age_max: Optional[int] = None, gender: str = "all",
                 interests: Optional[List[str]] = None, goal: str = "messages", media: str = "", text: str = "",
                 headline: str = "", form_question: str = "", form_questions: Any = None,
                 latitude: Optional[float] = None, longitude: Optional[float] = None,
                 radius_km: Optional[float] = None, placements: str = "",
                 instagram_positions: Optional[List[str]] = None, facebook_positions: Optional[List[str]] = None,
                 no_end: bool = False, start: bool = False, regions: Optional[List[str]] = None) -> Dict[str, Any]:
    """Whether this exact campaign can be launched on this brand's ad account now, tested for real and nothing made
    (the owner, 2026-11-14: «qila olasanmi?» is answered by a test, never from what was written down): the brand's
    readiness (settings, the token's permissions, the account, payment, the page and its Instagram, a lead form), the
    campaign as create_campaign checks it (goal, limits, placements, files), the post found and promotable, the
    interests, cities and regions found on Meta (each with Meta's own name for it), and Meta's own validation
    (validate_only: Meta checks it and creates nothing) of the campaign and of its ad set — the place, the people, the
    placements, the budget — under a campaign of the same goal and optimisation already in the account (none there:
    the ad set is not tested, and nothing says it was). Before it, an ad (2026-11-16) passed every check and Meta refused its ad
    set only after the approval («City targeting isn't supported in the country you selected»: a district among its
    cities). A budget or end date not given is assumed for the test and said so."""
    brand = _env("_brand")
    checks: List[Dict[str, Any]] = []
    assumed: Dict[str, Any] = {}
    no_end = no_end is True or str(no_end).strip().lower() in ("true", "1", "yes")     # "false" in words is not a yes

    def add(cid: str, ok: Optional[bool], **detail: Any) -> None:
        checks.append({"id": cid, "ok": ok, **{k: v for k, v in detail.items() if v not in (None, "", [])}})
    goal = str(goal or "messages").strip().lower()
    spec = LAUNCH.get(goal)
    if spec is None:
        return {"error": "goal must be one of: " + ", ".join(LAUNCH)}
    for one in (readiness(brand).get("brands") or [])[:1]:         # 1. the brand's account, page, Instagram, token
        for c in one.get("checks") or []:
            if c["id"] in BLOCKING or (c["id"] == "lead_form" and goal == "lead_form"):
                checks.append(c)
    cap, max_days = _limits()
    if not _num(daily_budget):
        daily_budget = assumed["daily_budget"] = min(cap, 5.0)
    if not no_end and not str(end_date or "").strip():
        end_date = assumed["end_date"] = (_today() + timedelta(days=min(7, max_days))).isoformat()
    posts, files = _items(post_id), _items(media)
    if not posts and not files:                       # what it shows is not known yet: the rest is still tested
        add("creative", None, needs="post_id or media")
    under = ""                                        # a campaign of this goal to have Meta check the ad set under
    if MODE == "real" and not _missing():
        try:
            listed = _call("GET", f"{_act()}/campaigns",
                           fields="id,objective,daily_budget,lifetime_budget,adsets.limit(100){optimization_goal}",
                           effective_status=["ACTIVE", "PAUSED"], limit=100).get("data", [])

            def same_goal(c: Dict[str, Any]) -> bool:
                """Meta keeps one optimisation in a lowest-cost campaign: a set of another one is refused there (a
                link_clicks set under a profile-visit traffic campaign, 2026-11-18), not in a new campaign."""
                goals = {a.get("optimization_goal") for a in ((c.get("adsets") or {}).get("data") or [])}
                return goals <= {spec["optimization_goal"]}
            under = next((str(c["id"]) for c in listed if c.get("objective") == spec["objective"]   # its own budget
                          and not c.get("daily_budget") and not c.get("lifetime_budget")              # takes none per
                          and same_goal(c)), "")                                                       # set
        except MetaError as exc:
            if _limited(exc):
                add("meta_adset", None, error=str(exc)[:200], limited=True)
    trial = create_campaign(name=str(name or "check").strip()[:100], post_id=post_id or ("" if files else STAND_IN_POST),
                            daily_budget=daily_budget, end_date="" if no_end else end_date, link=link, cities=cities,
                            countries=countries, age_min=age_min, age_max=age_max, gender=gender, interests=interests,
                            goal=goal, media=media, text=text or ("check" if files else ""), headline=headline,
                            form_question=form_question, form_questions=form_questions,
                            latitude=latitude, longitude=longitude, radius_km=radius_km,
                            placements=placements, instagram_positions=instagram_positions,
                            facebook_positions=facebook_positions, no_end=no_end, start=False, regions=regions,
                            dry_run=True, _validate_under=under)
    add("campaign", not trial.get("error"), error=trial.get("error"), fallback=trial.get("fallback"))
    if trial.get("adset_check"):
        add("meta_adset", **trial["adset_check"])
    if MODE == "real" and not _missing():
        for one in posts:                                           # 2. what the real run reads first, read now
            try:
                pid = _media_id(one)
                item = _call("GET", pid, fields="media_type,media_product_type,permalink")
                try:                                                # as create_campaign asks it: unknown is not a no
                    eligible = (_call("GET", pid, fields="boost_eligibility_info").get("boost_eligibility_info")
                                or {}).get("eligible_to_boost")
                except MetaError:
                    eligible = None
                video = item.get("media_type") == "VIDEO" or item.get("media_product_type") == "REELS"
                add("post", eligible is not False and (goal != "video_views" or video), post=one, post_id=pid,
                    link=item.get("permalink"), why=("Meta will not promote it (music, stickers or a shopping tag)"
                                                     if eligible is False else
                                                     "video_views needs a video" if goal == "video_views" and not video
                                                     else None))
            except MetaError as exc:
                add("post", None if _limited(exc) else False, post=one, error=str(exc)[:200],
                    limited=_limited(exc) or None)
        shown = next((c for c in checks if c["id"] == "post" and c["ok"] is not False and c.get("post_id")), None)
        if shown:                                                   # the ad itself, as Meta would make it from it
            made = _creative_check(shown["post_id"])
            add("creative_check", made["ok"], error=made.get("error"), fix=made.get("fix"), limited=made.get("limited"))
        for one in _items(interests):
            if re.fullmatch(r"\d{6,20}", one):
                continue
            try:
                hits = _call("GET", "search", type="adinterest", q=one, limit=1).get("data", [])
                add("interest", bool(hits), interest=one, found=hits[0].get("name") if hits else None)
            except MetaError as exc:
                add("interest", None, interest=one, error=str(exc)[:200], limited=_limited(exc) or None)
        if _items(cities) or _items(regions):
            try:
                _, where = _place(latitude, longitude, radius_km, _items(cities),
                                  [c.upper() for c in (_items(countries) or ["UZ"])], True, regions=_items(regions))
                add("place", True, found=where)
            except MetaError as exc:
                add("place", None if _limited(exc) else False, error=str(exc)[:200], limited=_limited(exc) or None)
        said = _validated(f"{_act()}/campaigns", lambda: {  # 3. Meta's own check of the campaign: nothing made
            "name": str(name or "check")[:100], "objective": spec["objective"], "status": "PAUSED",
            "special_ad_categories": [], "is_adset_budget_sharing_enabled": "false"})
        add("meta_validate", said["ok"], error=said.get("error"), limited=said.get("limited"))
    tested = next((c for c in checks if c["id"] == "meta_validate"), None)
    role = next((c for c in checks if c["id"] == "account_role"), None)
    if role and role["ok"] is None and tested and tested["ok"] is True:
        role.update(ok=True, by="meta_validate")      # Meta itself took a new campaign here: the role is enough
    page_role = next((c for c in checks if c["id"] == "page_role"), None)
    made = next((c for c in checks if c["id"] == "creative_check" and c["ok"] is True), None) or (
        tested if tested and tested["ok"] is True else None)
    if page_role and page_role["ok"] is None and made:                # Meta took an ad in the page's name: role enough
        page_role.update(ok=True, by=made["id"])
    stops = [c["id"] for c in checks if c["ok"] is False]
    unknown = [c["id"] for c in checks if c["ok"] is None]
    out: Dict[str, Any] = {"brand": brand, "goal": goal, "can": False if stops else None if unknown else True,
                           "missing": stops, "unknown": unknown, "checks": checks,
                           "note": "a test: nothing was created, changed or spent", "as_of": _stamp()}
    if trial.get("preview"):
        out["preview"] = trial["preview"]
        if not posts and not files:                   # the stand-in that let the rest be tested is no post of ours
            out["preview"] = json.loads(json.dumps(trial["preview"], ensure_ascii=False)
                                        .replace(STAND_IN_POST, "(no post given yet)"))
    if any(c.get("limited") for c in checks):                      # not a no: Meta stopped answering for the hour
        out["limited"] = True
        out["say"] = ("Meta's request limit for this ad account is used up for now (its calls of the hour): the test "
                      "could not finish; it resets within the hour, test again then")
    if assumed:
        out["assumed"] = assumed
    if MODE == "mock":
        out["demo"] = True
    return out


TOOLS = {"ad_account": _branded(ad_account, every=_every_ad_account),
         "campaign_stats": _branded(campaign_stats, every=_every_campaign),
         "ads_report": _branded(ads_report), "ad_comments": _branded(ad_comments),
         "find_targeting": _branded(find_targeting, every=_first_brand),
         "create_campaign": _branded(create_campaign),
         "activate_campaign": _branded(activate_campaign, by_campaign=True),
         "pause_campaign": _branded(pause_campaign, by_campaign=True),
         "set_daily_budget": _branded(set_daily_budget, by_campaign=True), "readiness": readiness, "explore": explore,
         "launch_check": _branded(launch_check),
         "form_leads": _branded(form_leads), "ad_links": _branded(ad_links)}


def probe() -> List[Dict[str, Any]]:
    """`agentco check meta-ads --real`: every Meta token the ads are read with — the main one, the company's second ads
    token, each brand's own — asked of Meta once (GET /me, only reading): works and whose, or Meta's own words (a token
    pasted short answers "could not be decrypted"), with the brands that use it. Never a value."""
    if MODE != "real":
        return []
    used: Dict[str, List[str]] = {}
    for key, b in _brands().items():
        var = b.get("ads_token") or "META_SYSTEM_USER_TOKEN"
        if b.get("ad_account_id"):
            used.setdefault(var, []).append(b.get("name") or key)
    for var in ("META_SYSTEM_USER_TOKEN", "META_ADS_TOKEN"):
        if os.environ.get(var, "").strip():
            used.setdefault(var, [])
    rows: List[Dict[str, Any]] = []
    for var, names in used.items():
        who = f" · used by {', '.join(names)}" if names else ""
        value = os.environ.get(var, "").strip()
        if not value:
            rows.append({"key": var, "ok": False, "detail": "not saved" + who})
            continue
        try:
            me = _call("GET", "me", _token=value, fields="id,name")
            rows.append({"key": var, "ok": True, "detail": f"works: {me.get('name') or me.get('id')}{who}"})
        except MetaError as exc:
            rows.append({"key": var, "ok": False, "detail": f"Meta: {str(exc)[:160]}{who}"})
    return rows
