"""YouTube (youtube.com): the company's own channel, through Google's official YouTube Data API v3
(https://developers.google.com/youtube/v3/docs).

YOUTUBE_MODE=mock   a demo channel with two videos and two playlists. Every answer says "demo": true; what is uploaded
                    or made in the demo is kept in memory until the company restarts.
YOUTUBE_MODE=real   the API as the channel's owner (OAuth 2.0): YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET (the company's
                    Google Cloud project → Google Auth Platform → Clients) and YOUTUBE_REFRESH_TOKEN (given once by the
                    channel's owner, with the scope https://www.googleapis.com/auth/youtube: docs/youtube.md).
                    YOUTUBE_CATEGORY is the category of every upload (default 22, People & Blogs).

The capability `video_channel`: the channel, its latest videos and playlists (reads); uploading a video or a Shorts, a
new playlist, a video added to a playlist or taken out of it, a video or a playlist made public, unlisted or private, a
video or a playlist deleted (writes; a delete only of the channel's own, and only when a person asked). Every write
checks itself with dry_run and the engine has a person approve the exact change first. A video comes from the company's own folder
(a file a person sent in a chat: videos/ or video/inbox/; a finished studio video: video/jobs/<job_id>.json) or from a
public https link, and goes to YouTube by Google's resumable upload (one request, resumed where it broke off). Nothing is
kept. Times are the company's (COMPANY_TIMEZONE). The tokens and the secret never appear in an answer or an error.

Facts from Google's pages, read 2026-11-17: an upload costs 1 unit of its own bucket, 100 a day; videos.update,
playlists.insert and playlistItems.insert cost 50 units of the 10,000 a day and need the scope .../auth/youtube (not
youtube.upload); videos.update deletes a property of the part it is sent that the request leaves out; publishAt only with
privacyStatus private, on a video never made public; uploads from unverified projects are no longer kept private
(2026-11-02); paidProductPlacementDetails.hasPaidProductPlacement no longer defaults to false (2026-11-16): sent false.
The API has no flag for a Shorts: YouTube makes one of every vertical or square video of up to 3 minutes, and of nothing
else. So the file's own shape decides here too, what was asked for and cannot be is never changed on the agent's word, and
a Shorts' link is youtube.com/shorts/<id>: youtu.be/<id> opens it in the ordinary player (seen 2026-11-30).
Read 2026-11-30: playlists.update (50 units, the same scope) needs the title and deletes what it leaves out of a part,
the description included; it refuses the channel's own lists (playlistOperationUnsupported: its uploads).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

MODE = os.environ.get("YOUTUBE_MODE", "mock")
API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
TOKEN_URL = "https://oauth2.googleapis.com/token"
FULL_SCOPE = "https://www.googleapis.com/auth/youtube"
UPLOAD_SCOPES = {FULL_SCOPE, "https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.force-ssl",
                 "https://www.googleapis.com/auth/youtubepartner"}
WRITE_SCOPES = {FULL_SCOPE, "https://www.googleapis.com/auth/youtube.force-ssl", "https://www.googleapis.com/auth/youtubepartner"}
KEYS = ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")
PRIVACY = ("public", "unlisted", "private")
FOLDERS = ("videos", "video/inbox")          # a video a person sent in a chat (agentco CompanyAPI.sent_dir)
VIDEO_SUFFIXES = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".mpeg", ".mpg", ".3gp", ".wmv", ".flv")
JOB_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
SHORTS_SECONDS = 180                         # YouTube's Shorts: vertical or square, up to 3 minutes
NOT_SHORTS_HOURS = 24                        # a video refused as a Shorts is not uploaded as an ordinary one by itself
MAX_BYTES = 4 * 1024 ** 3                    # a link is fetched up to this size (a chat's file is at most 2 GB)
SOONEST_MIN = 10                             # a time is set at least this far ahead: someone has to approve it first
TIMEOUT = 60

WORDS = {                                    # what a person reads (the approval preview, the result), in their language
    "public": {"en": "Public (everyone)", "uz": "Public (hamma ko'radi)", "ru": "Открытое (все)"},
    "unlisted": {"en": "Unlisted (only who has the link)", "uz": "Unlisted (faqat havolasi borlar)", "ru": "По ссылке"},
    "private": {"en": "Private (only the channel)", "uz": "Private (faqat kanal)", "ru": "Закрытое (только канал)"},
    "video": {"en": "a video", "uz": "video", "ru": "видео"},
    "shorts": {"en": "a Shorts", "uz": "Shorts", "ru": "Shorts"},
    "upload": {"en": "Upload {what} to YouTube — the channel «{channel}»: «{title}». Visibility: {privacy}{when}. {playlist}{source}{about}",
               "uz": "YouTube'ga yuklash ({what}) — «{channel}» kanali: «{title}». Ko'rinishi: {privacy}{when}. {playlist}{source}{about}",
               "ru": "Загрузить на YouTube ({what}) — канал «{channel}»: «{title}». Доступ: {privacy}{when}. {playlist}{source}{about}"},
    "at": {"en": ", from {when} ({tz}); private until then", "uz": ", {when} dan ({tz}); ungacha private",
           "ru": ", с {when} ({tz}); до этого закрыто"},
    "into": {"en": "Playlist: «{title}». ", "uz": "Pleylist: «{title}». ", "ru": "Плейлист: «{title}». "},
    "into_new": {"en": "Playlist: a new one, «{title}» ({privacy}). ", "uz": "Pleylist: yangi, «{title}» ({privacy}). ",
                 "ru": "Плейлист: новый, «{title}» ({privacy}). "},
    "file": {"en": "File: {name}{facts}. ", "uz": "Fayl: {name}{facts}. ", "ru": "Файл: {name}{facts}. "},
    "link": {"en": "From the link: {url}. ", "uz": "Havoladan: {url}. ", "ru": "По ссылке: {url}. "},
    "described": {"en": "Description: «{text}» ({n} characters). ", "uz": "Tavsif: «{text}» ({n} belgi). ",
                  "ru": "Описание: «{text}» ({n} символов). "},
    "no_description": {"en": "No description. ", "uz": "Tavsifsiz. ", "ru": "Без описания. "},
    "tags": {"en": "Tags: {tags}. ", "uz": "Teglar: {tags}. ", "ru": "Теги: {tags}. "},
    "kids": {"en": "Made for children: {yes}. ", "uz": "Bolalar uchun: {yes}. ", "ru": "Для детей: {yes}. "},
    "yes": {"en": "yes", "uz": "ha", "ru": "да"},
    "no": {"en": "no", "uz": "yo'q", "ru": "нет"},
    "ai": {"en": "Labelled as altered or made with AI. ", "uz": "AI bilan yasalgan yoki o'zgartirilgan deb belgilanadi. ",
           "ru": "С пометкой «изменено или создано ИИ». "},
    "uploaded": {"en": "Uploaded to YouTube: {link}", "uz": "YouTube'ga yuklandi: {link}", "ru": "Загружено на YouTube: {link}"},
    "uploaded_at": {"en": "Uploaded to YouTube; it goes public on {when}: {link}", "uz": "YouTube'ga yuklandi; {when} da public bo'ladi: {link}",
                    "ru": "Загружено на YouTube; станет открытым {when}: {link}"},
    "uploaded_shorts": {"en": "Uploaded to YouTube Shorts: {link}", "uz": "YouTube Shorts'ga yuklandi: {link}",
                        "ru": "Загружено в YouTube Shorts: {link}"},
    "uploaded_shorts_at": {"en": "Uploaded to YouTube Shorts; it goes public on {when}: {link}",
                           "uz": "YouTube Shorts'ga yuklandi; {when} da public bo'ladi: {link}",
                           "ru": "Загружено в YouTube Shorts; станет открытым {when}: {link}"},
    "becomes_shorts": {"en": "YouTube itself shows this one in Shorts: it is vertical or square and up to 3 minutes. ",
                       "uz": "Buni YouTube o'zi Shorts'da ko'rsatadi: video vertikal yoki kvadrat va 3 daqiqagacha. ",
                       "ru": "YouTube сам покажет это в Shorts: видео вертикальное или квадратное и до 3 минут. "},
    "not_shorts": {"en": "It goes up as an ordinary video, NOT a Shorts. ", "uz": "Oddiy video bo'lib chiqadi, Shorts EMAS. ",
                   "ru": "Выйдет обычным видео, НЕ Shorts. "},
    "unmeasured": {"en": "Its shape could not be measured here: YouTube makes it a Shorts only if it is vertical or square and up to 3 minutes. ",
                   "uz": "O'lchamini bu yerda o'lchab bo'lmadi: YouTube uni faqat vertikal yoki kvadrat va 3 daqiqagacha bo'lsa Shorts qiladi. ",
                   "ru": "Размер здесь измерить не удалось: YouTube сделает Shorts, только если видео вертикальное или квадратное и до 3 минут. "},
    "shorts_fits": {"en": "✅ This video can be a Shorts. YouTube's conditions:", "uz": "✅ Bu video Shorts'ga to'g'ri keladi. YouTube shartlari:",
                    "ru": "✅ Это видео подходит для Shorts. Условия YouTube:"},
    "shorts_misfit": {"en": "❌ This video cannot be a Shorts. YouTube's conditions:",
                      "uz": "❌ Bu video Shorts'ga to'g'ri kelmaydi. YouTube shartlari:",
                      "ru": "❌ Это видео не подходит для Shorts. Условия YouTube:"},
    "shorts_unknown": {"en": "❔ This video could not be measured here. YouTube's conditions for a Shorts:",
                       "uz": "❔ Bu videoni bu yerda o'lchab bo'lmadi. Shorts uchun YouTube shartlari:",
                       "ru": "❔ Измерить это видео здесь не удалось. Условия YouTube для Shorts:"},
    "cond_shape": {"en": "{mark} Shape: vertical (9:16) or square (1:1). This video: {has}.",
                   "uz": "{mark} Shakli: vertikal (9:16) yoki kvadrat (1:1) bo'lishi kerak. Bu video: {has}.",
                   "ru": "{mark} Форма: вертикальное (9:16) или квадратное (1:1). Это видео: {has}."},
    "cond_length": {"en": "{mark} Length: up to 3 minutes. This video: {has}.",
                    "uz": "{mark} Uzunligi: 3 daqiqagacha bo'lishi kerak. Bu video: {has}.",
                    "ru": "{mark} Длина: до 3 минут. Это видео: {has}."},
    "vertical": {"en": "vertical, {size}", "uz": "vertikal, {size}", "ru": "вертикальное, {size}"},
    "square": {"en": "square, {size}", "uz": "kvadrat, {size}", "ru": "квадратное, {size}"},
    "horizontal": {"en": "horizontal, {size}", "uz": "gorizontal, {size}", "ru": "горизонтальное, {size}"},
    "unknown": {"en": "not known", "uz": "noma'lum", "ru": "неизвестно"},
    "minutes": {"en": "{m} min {s} s", "uz": "{m} daqiqa {s} soniya", "ru": "{m} мин {s} с"},
    "minutes_only": {"en": "{m} min", "uz": "{m} daqiqa", "ru": "{m} мин"},
    "seconds": {"en": "{s} s", "uz": "{s} soniya", "ru": "{s} с"},
    "fix_shape": {"en": "To fix it: a vertical (9:16) version.", "uz": "To'g'rilash uchun: vertikal (9:16) nusxa qilish kerak.",
                  "ru": "Чтобы исправить: нужна вертикальная (9:16) версия."},
    "fix_length": {"en": "To fix it: cut it to 3 minutes or less.", "uz": "To'g'rilash uchun: 3 daqiqagacha qisqartirish kerak.",
                   "ru": "Чтобы исправить: сократить до 3 минут."},
    "fix_both": {"en": "To fix it: a vertical (9:16) version of 3 minutes or less.",
                 "uz": "To'g'rilash uchun: 3 daqiqagacha vertikal (9:16) nusxa qilish kerak.",
                 "ru": "Чтобы исправить: нужна вертикальная (9:16) версия до 3 минут."},
    "in_playlist": {"en": " It is in the playlist «{title}».", "uz": " «{title}» pleylistiga qo'shildi.", "ru": " Добавлено в плейлист «{title}»."},
    "playlist_failed": {"en": " The video is up, but it was not put into the playlist: {why}", "uz": " Video yuklandi, lekin pleylistga qo'shilmadi: {why}",
                        "ru": " Видео загружено, но в плейлист не добавлено: {why}"},
    "create": {"en": "Make a new playlist on «{channel}»: «{title}». Visibility: {privacy}. {about}",
               "uz": "«{channel}» kanalida yangi pleylist: «{title}». Ko'rinishi: {privacy}. {about}",
               "ru": "Новый плейлист на канале «{channel}»: «{title}». Доступ: {privacy}. {about}"},
    "created": {"en": "Playlist made: «{title}» — {link}", "uz": "Pleylist ochildi: «{title}» — {link}", "ru": "Плейлист создан: «{title}» — {link}"},
    "add": {"en": "Put the video «{video}» into the playlist «{playlist}».", "uz": "«{video}» videosini «{playlist}» pleylistiga qo'shish.",
            "ru": "Добавить видео «{video}» в плейлист «{playlist}»."},
    "added": {"en": "Added to the playlist «{playlist}».", "uz": "«{playlist}» pleylistiga qo'shildi.", "ru": "Добавлено в плейлист «{playlist}»."},
    "privacy": {"en": "Change the visibility of «{video}»: {before} → {after}{when}.", "uz": "«{video}» ko'rinishini o'zgartirish: {before} → {after}{when}.",
                "ru": "Изменить доступ к «{video}»: {before} → {after}{when}."},
    "playlist_privacy": {"en": "Change the visibility of the playlist «{playlist}» ({n} videos) on «{channel}»: {before} → {after}. "
                               "Its videos keep their own visibility.",
                         "uz": "«{channel}» kanalidagi «{playlist}» pleylisti ({n} ta video) ko'rinishini o'zgartirish: "
                               "{before} → {after}. Ichidagi videolarning o'z ko'rinishi o'zgarmaydi.",
                         "ru": "Изменить доступ к плейлисту «{playlist}» ({n} видео) на канале «{channel}»: {before} → {after}. "
                               "Доступ к самим видео не меняется."},
    "playlist_changed": {"en": "The playlist «{playlist}» is now {after}: {link}", "uz": "«{playlist}» pleylisti endi {after}: {link}",
                         "ru": "Плейлист «{playlist}» теперь {after}: {link}"},
    "changed": {"en": "«{video}» is now {after}{when}: {link}", "uz": "«{video}» endi {after}{when}: {link}", "ru": "«{video}» теперь {after}{when}: {link}"},
    "delete_video": {"en": "DELETE for good from the channel «{channel}» the video «{video}» ({privacy}, {link}). YouTube cannot bring it back.",
                     "uz": "«{channel}» kanalidan «{video}» videosini BUTUNLAY O'CHIRISH ({privacy}, {link}). YouTube uni qaytarib bera olmaydi.",
                     "ru": "УДАЛИТЬ навсегда с канала «{channel}» видео «{video}» ({privacy}, {link}). YouTube не сможет его вернуть."},
    "deleted_video": {"en": "Deleted from YouTube: «{video}»", "uz": "YouTube'dan o'chirildi: «{video}»", "ru": "Удалено с YouTube: «{video}»"},
    "delete_playlist": {"en": "Delete the playlist «{playlist}» ({n} videos) from the channel «{channel}». Its videos stay on the channel.",
                        "uz": "«{channel}» kanalidan «{playlist}» pleylistini o'chirish ({n} ta video). Ichidagi videolar kanalda qoladi.",
                        "ru": "Удалить плейлист «{playlist}» ({n} видео) с канала «{channel}». Видео остаются на канале."},
    "deleted_playlist": {"en": "Playlist deleted: «{playlist}»; its videos stay on the channel",
                         "uz": "Pleylist o'chirildi: «{playlist}»; videolari kanalda qoldi",
                         "ru": "Плейлист удалён: «{playlist}»; видео остались на канале"},
    "remove": {"en": "Take the video «{video}» out of the playlist «{playlist}». The video stays on the channel.",
               "uz": "«{video}» videosini «{playlist}» pleylistidan chiqarish. Video kanalda qoladi.",
               "ru": "Убрать видео «{video}» из плейлиста «{playlist}». Видео останется на канале."},
    "removed": {"en": "Taken out of the playlist «{playlist}»; the video stays on the channel",
                "uz": "«{playlist}» pleylistidan chiqarildi; video kanalda qoldi",
                "ru": "Убрано из плейлиста «{playlist}»; видео осталось на канале"},
    "demo": {"en": " (demo)", "uz": " (sinov)", "ru": " (демо)"},
}


class YouTubeError(Exception):
    pass


class NotShorts(YouTubeError):
    """Asked for as a Shorts, and YouTube would not make one of it: which condition it fails (_shorts_check)."""

    def __init__(self, check: Dict[str, Any]):
        why = " and ".join({"shape": f"it is {c['has']}, and a Shorts is vertical or square",
                            "length": f"it is {c['has']}, and a Shorts is at most 3 minutes"}[c["condition"]]
                           for c in check["conditions"] if c["ok"] is False)
        super().__init__(f"this video cannot be a Shorts: {why}. {ASK_FIRST}")
        self.check = check

    def answer(self) -> Dict[str, Any]:
        return {"error": str(self), "conditions": self.check["conditions"], "message": self.check["message"]}


ASK_FIRST = ("Upload nothing now and do not change it to an ordinary video yourself: give the person the message's lines as they "
             "are (YouTube's conditions and which one this video fails), and ask once which they want — a vertical 9:16 version "
             "of up to 3 minutes made by the video studio, or an ordinary video (then kind video with ordinary_video true), or "
             "nothing")


_NOT_SHORTS: Dict[str, float] = {}           # the videos refused as a Shorts lately: when (a person decides what next)


# ------------------------------------------------------------------ helpers

def _lang() -> str:
    """The reader's language: the approver's while an approved call runs (agentco.runtime.acting), else the company's."""
    lang = None
    try:
        from agentco.runtime import acting
        lang = acting.language()
    except Exception:  # noqa: BLE001 — outside the platform (a script): the company's language
        lang = None
    lang = lang or os.environ.get("COMPANY_LANGUAGE", "en")
    return lang if lang in ("uz", "ru", "en") else "en"


def _t(key: str, **kw: Any) -> str:
    return WORDS[key][_lang()].format(**kw)


def _num(v: Any) -> Optional[int]:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _clip(text: Any, n: int = 160) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " …"


def _tzname() -> str:
    return os.environ.get("COMPANY_TIMEZONE") or "Asia/Tashkent"


def _now() -> datetime:
    """Now on the company's clock (naive), never the server's."""
    from agentco.runtime.clock import company_now
    return company_now().replace(second=0, microsecond=0)


def _stamp() -> str:
    from agentco.runtime.clock import company_stamp
    return company_stamp()


def _when(text: Any) -> Optional[datetime]:
    """'YYYY-MM-DD HH:MM' (or with T, or seconds) on the company's clock."""
    text = str(text or "").strip().replace("T", " ")
    for fmt, n in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16)):
        try:
            return datetime.strptime(text[:n], fmt)
        except ValueError:
            continue
    return None


def _utc(moment: datetime) -> str:
    """A time on the company's clock as YouTube takes it (ISO 8601, UTC)."""
    from agentco.runtime.clock import company_tz
    zone = company_tz(_tzname())
    aware = moment.replace(tzinfo=zone) if zone else moment.astimezone()
    return aware.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _local(stamp: Any) -> Optional[str]:
    """A time YouTube gives (ISO 8601) on the company's clock, as people read it."""
    text = str(stamp or "").strip()
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is not None:
        from agentco.runtime.clock import local
        moment = local(moment, _tzname())
    return moment.strftime("%Y-%m-%d %H:%M")


def _seconds(duration: Any) -> Optional[int]:
    """ISO 8601 duration (PT1H2M3S) → seconds."""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", str(duration or ""))
    if not m or not any(m.groups()):
        return None
    d, h, mi, s = (int(g or 0) for g in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def _link(video_id: str, shorts: bool = False) -> str:
    """A Shorts' own address opens in the Shorts player; youtu.be shows it as an ordinary video."""
    return f"https://www.youtube.com/shorts/{video_id}" if shorts else f"https://youtu.be/{video_id}"


def _playlist_link(playlist_id: str) -> str:
    return f"https://www.youtube.com/playlist?list={playlist_id}"


def _video_id(text: Any) -> Optional[str]:
    """A video's id from the id itself or any YouTube link (youtu.be/…, watch?v=…, shorts/…, live/…, embed/…)."""
    text = str(text or "").strip()
    if VIDEO_ID.fullmatch(text):
        return text
    m = re.search(r"(?:youtu\.be/|[?&]v=|/shorts/|/live/|/embed/)([A-Za-z0-9_-]{11})", text)
    return m.group(1) if m else None


def _secrets() -> List[str]:
    return [v for v in (os.environ.get(k, "") for k in KEYS) if v] + ([_TOKEN["value"]] if _TOKEN.get("value") else [])


def _hide(text: str) -> str:
    for secret in _secrets():
        text = text.replace(secret, "…")
    return text


def _missing() -> Optional[Dict[str, Any]]:
    need = [k for k in KEYS if not os.environ.get(k)]
    return {"error": f"YouTube is not connected yet: {', '.join(need)} missing in .env (docs/youtube.md)", "needs": need} if need else None


def _privacy(value: Any) -> Optional[str]:
    v = str(value or "").strip().lower()
    return {"ochiq": "public", "hammaga": "public", "yopiq": "private", "shaxsiy": "private", "havola": "unlisted"}.get(v, v) \
        if v else None


def _bad_text(text: str) -> bool:
    return "<" in text or ">" in text


# ------------------------------------------------------------------ the API (real mode)

_TOKEN: Dict[str, Any] = {}


def _token() -> Tuple[str, set]:
    """An access token for the channel's owner (kept until a minute before it ends) and the scopes it carries."""
    import httpx
    if _TOKEN.get("value") and _TOKEN.get("until", 0) > time.time() + 60:
        return _TOKEN["value"], _TOKEN["scopes"]
    body = {"client_id": os.environ.get("YOUTUBE_CLIENT_ID", ""), "client_secret": os.environ.get("YOUTUBE_CLIENT_SECRET", ""),
            "refresh_token": os.environ.get("YOUTUBE_REFRESH_TOKEN", ""), "grant_type": "refresh_token"}
    try:
        r = httpx.request("POST", TOKEN_URL, data=body, timeout=TIMEOUT)
    except httpx.HTTPError as exc:
        raise YouTubeError(f"Google's sign-in did not answer ({type(exc).__name__})") from None
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code != 200 or not data.get("access_token"):
        said = str(data.get("error") or r.status_code)
        if said == "invalid_grant":
            raise YouTubeError("Google no longer accepts YOUTUBE_REFRESH_TOKEN: it was taken back, it was made for another "
                               "client, or the Google project is still in Testing (its tokens stop after 7 days); make a "
                               "new one as docs/youtube.md says")
        if said in ("invalid_client", "unauthorized_client", "deleted_client"):
            raise YouTubeError("Google refused the OAuth client (YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET): it was deleted "
                               "or its secret was changed")
        raise YouTubeError(_hide(f"Google's sign-in refused: {said}"))
    scopes = set(str(data.get("scope") or "").split())
    _TOKEN.update(value=data["access_token"], until=time.time() + int(data.get("expires_in") or 3600), scopes=scopes)
    return _TOKEN["value"], scopes


def _why(r: Any) -> str:
    """What YouTube said when it refused, as a person can act on it; never a token."""
    try:
        data = r.json()
    except ValueError:
        data = {}
    err = data.get("error") if isinstance(data, dict) else None
    reason, message = "", ""
    if isinstance(err, dict):
        message = str(err.get("message") or "")
        reasons = [e.get("reason") for e in err.get("errors") or [] if isinstance(e, dict)]
        reason = next((x for x in reasons if x), "") or ""
    elif isinstance(err, str):
        message = err
    if reason in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"):
        return "YouTube's daily allowance for this project is used up: try again tomorrow (it starts again at midnight, Pacific time)"
    if reason == "uploadLimitExceeded":
        return "the channel has reached YouTube's upload limit for now: try again later"
    if reason in ("insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT") or "insufficient authentication scopes" in message.lower():
        return (f"the refresh token was given without the scope {FULL_SCOPE}, which this needs: make it again with that "
                "scope (docs/youtube.md)")
    if reason in ("youtubeSignupRequired", "channelNotFound"):
        return "this Google account has no YouTube channel: sign in as the channel's owner when the refresh token is made"
    if reason == "playlistNotFound":
        return "there is no such playlist on the channel (playlists lists them)"
    if reason == "playlistOperationUnsupported":
        return "YouTube does not let this playlist be changed (it is one of the channel's own lists, such as its uploads)"
    if reason in ("videoNotFound", "notFound"):
        return "there is no such video on the channel (videos lists them)"
    if reason in ("invalidPublishAt", "invalidPrivacyStatus") or "publishAt" in message:
        return "YouTube refused the time: a set time works only for a private video that has never been public, and in the future"
    return _hide(f"YouTube: {message[:300] or 'HTTP ' + str(r.status_code)}")


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
    """One API call as the channel's owner: a pause and a retry on 5xx and 429."""
    import httpx
    token, _ = _token()
    query = {k: v for k, v in (params or {}).items() if v not in (None, "")}
    r = None
    for attempt in range(3):
        try:
            r = httpx.request(method, API + path, params=query, json=body, timeout=TIMEOUT,
                              headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
        except httpx.HTTPError as exc:
            if attempt == 2:
                raise YouTubeError(f"YouTube did not answer ({type(exc).__name__})") from None
            time.sleep(2 ** attempt)
            continue
        if r.status_code not in (429, 500, 502, 503, 504) or attempt == 2:
            break
        time.sleep(min(float(r.headers.get("Retry-After") or 2 ** attempt), 20))
    if r.status_code >= 400:
        raise YouTubeError(_why(r))
    try:
        return r.json() if r.content else {}
    except ValueError:
        return {}


def _need_full_scope() -> None:
    """Playlists and privacy changes need .../auth/youtube: refused before anyone is asked to approve them."""
    _, scopes = _token()
    if scopes and not scopes & WRITE_SCOPES:
        raise YouTubeError(f"the refresh token was given without the scope {FULL_SCOPE}, which playlists and visibility "
                           "changes need (uploads work): make it again with that scope (docs/youtube.md)")


_CHANNEL: Dict[str, Any] = {}


def _channel() -> Dict[str, Any]:
    """The owner's channel (kept for ten minutes)."""
    if _CHANNEL.get("row") and _CHANNEL.get("at", 0) > time.time() - 600:
        return _CHANNEL["row"]
    data = _call("GET", "/channels", {"part": "snippet,statistics,contentDetails", "mine": "true"})
    items = data.get("items") or []
    if not items:
        raise YouTubeError("this Google account has no YouTube channel: sign in as the channel's owner when the refresh "
                           "token is made (a brand channel: choose the channel itself)")
    c = items[0]
    snippet, stats = c.get("snippet") or {}, c.get("statistics") or {}
    handle = snippet.get("customUrl") or None
    row = {"id": c.get("id", ""), "title": snippet.get("title") or "", "handle": handle,
           "link": f"https://www.youtube.com/{handle}" if handle and str(handle).startswith("@") else f"https://www.youtube.com/channel/{c.get('id', '')}",
           "subscribers": None if stats.get("hiddenSubscriberCount") else _num(stats.get("subscriberCount")),
           "videos": _num(stats.get("videoCount")), "views": _num(stats.get("viewCount")),
           "uploads": ((c.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")}
    _CHANNEL.update(row=row, at=time.time())
    return row


def _playlist_rows() -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    page = None
    for _ in range(4):                                     # up to 200 playlists
        data = _call("GET", "/playlists", {"part": "snippet,status,contentDetails", "mine": "true", "maxResults": 50, "pageToken": page})
        for p in data.get("items") or []:
            rows.append({"id": p.get("id", ""), "title": (p.get("snippet") or {}).get("title") or "",
                         "privacy": (p.get("status") or {}).get("privacyStatus") or "private",
                         "videos": _num((p.get("contentDetails") or {}).get("itemCount")), "link": _playlist_link(p.get("id", ""))})
        page = data.get("nextPageToken")
        if not page:
            break
    return rows


SIZED = {"maxWidth": 1000, "maxHeight": 1000}   # with it the `player` part says the video's shape (embedWidth, embedHeight)


def _is_shorts(v: Dict[str, Any]) -> Optional[bool]:
    """Whether a video on YouTube is a Shorts, by its shape and length there; None while YouTube does not know its shape
    (still being processed)."""
    player = v.get("player") or {}
    return _shorts_shape({"width": _num(player.get("embedWidth")) or 0, "height": _num(player.get("embedHeight")) or 0,
                          "seconds": _seconds((v.get("contentDetails") or {}).get("duration")) or 0})


def _video_rows(ids: List[str]) -> List[Dict[str, Any]]:
    if not ids:
        return []
    data = _call("GET", "/videos", {"part": "snippet,contentDetails,statistics,status,player", "id": ",".join(ids),
                                    "maxResults": 50, **SIZED})
    found = {v.get("id"): v for v in data.get("items") or []}
    rows = []
    for vid in ids:
        v = found.get(vid)
        if not v:
            continue
        snippet, status, stats = v.get("snippet") or {}, v.get("status") or {}, v.get("statistics") or {}
        shorts = _is_shorts(v)
        rows.append({"id": vid, "title": snippet.get("title") or "", "date": _local(snippet.get("publishedAt")),
                     "publish_at": _local(status.get("publishAt")), "privacy": status.get("privacyStatus") or "private",
                     "seconds": _seconds((v.get("contentDetails") or {}).get("duration")), "views": _num(stats.get("viewCount")),
                     "likes": _num(stats.get("likeCount")), "comments": _num(stats.get("commentCount")), "shorts": shorts,
                     "link": _link(vid, bool(shorts))})
    return rows


def _find_playlist(name: str, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """A playlist by its id or its exact title (letter case aside); refused when none or several match."""
    name = str(name or "").strip()
    by_id = [p for p in rows if p["id"] == name]
    if by_id:
        return by_id[0]
    same = [p for p in rows if p["title"].strip().lower() == name.lower()]
    if len(same) == 1:
        return same[0]
    if len(same) > 1:
        raise YouTubeError(f"{len(same)} playlists are called «{name}»: name it by its id ({', '.join(p['id'] for p in same)})")
    have = ", ".join(f"«{p['title']}»" for p in rows[:20]) or "none yet"
    raise YouTubeError(f"there is no playlist «{name}» on the channel (it has: {have}); give new_playlist to make it")


# ------------------------------------------------------------------ the demo channel (mock mode)

_DEMO: Dict[str, Any] = {}


def _demo_state() -> Dict[str, Any]:
    if not _DEMO:
        from agentco import contracts
        _DEMO["channel"] = contracts.demo("video_channel", "channel")["channel"]
        _DEMO["videos"] = list(contracts.demo("video_channel", "videos")["videos"])
        _DEMO["playlists"] = list(contracts.demo("video_channel", "playlists")["playlists"])
        _DEMO["n"] = 17
    return _DEMO


# ------------------------------------------------------------------ the video to upload

def _folder() -> Path:
    return Path(os.environ.get("COMPANY_DIR") or ".").resolve()


def _sent_file(name: str) -> Path:
    """A video a person sent in a chat, by its name, in the company's videos/ or video/inbox/ (nothing outside them)."""
    base = _folder()
    clean = Path(str(name or "").strip()).name
    for folder in FOLDERS:
        path = (base / folder / clean).resolve()
        if path.parent == (base / folder).resolve() and path.is_file():
            if path.suffix.lower() not in VIDEO_SUFFIXES:
                raise YouTubeError(f"{clean} is not a video (mp4, mov, webm…)")
            return path
    raise YouTubeError(f"there is no video {clean} among the files sent in chats (videos/, video/inbox/): give its name exactly as you got it")


def _studio_file(job_id: str) -> Path:
    """A finished video of the video studio (video/jobs/<job_id>.json)."""
    if not JOB_ID.fullmatch(str(job_id or "")):
        raise YouTubeError(f"{job_id!r} is not a studio video's id")
    job_path = _folder() / "video" / "jobs" / f"{job_id}.json"
    try:
        job = json.loads(job_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise YouTubeError(f"there is no studio video {job_id} here (finished videos are kept for a while, then removed)") from None
    path = Path(str(job.get("file") or ""))
    if not job.get("file") or not path.is_file():
        raise YouTubeError(f"the studio video {job_id} is not finished yet (or was removed): ask job_status")
    return path


def _probe(path: Path) -> Optional[Dict[str, Any]]:
    """{seconds, width, height} as the picture is shown (a phone's tall video stored wide with a rotation counts as
    tall); None when ffprobe is not on this server or cannot read it."""
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    try:
        done = subprocess.run([exe, "-v", "error", "-show_entries",
                               "format=duration:stream=codec_type,width,height:stream_side_data=rotation:stream_tags=rotate",
                               "-of", "json", str(path)], capture_output=True, text=True, timeout=120)
        data = json.loads(done.stdout or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    video = next((s for s in data.get("streams") or [] if s.get("codec_type") == "video"), None)
    if not video:
        return {"seconds": 0.0, "width": 0, "height": 0}
    try:
        seconds = float((data.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        seconds = 0.0
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    turned = next((d.get("rotation") for d in video.get("side_data_list") or [] if d.get("rotation") is not None),
                  (video.get("tags") or {}).get("rotate"))
    try:
        if round(float(turned or 0)) % 180 == 90:
            width, height = height, width
    except (TypeError, ValueError):
        pass
    return {"seconds": seconds, "width": width, "height": height}


def _shorts_shape(facts: Optional[Dict[str, Any]]) -> Optional[bool]:
    """Whether YouTube makes a Shorts of it, whatever it was sent as; None when its shape is not known here."""
    if not facts or not facts["width"] or not facts["height"]:
        return None
    return facts["width"] <= facts["height"] and facts["seconds"] <= SHORTS_SECONDS + 0.5


def _long(seconds: float) -> str:
    whole = int(seconds + 0.5)
    return _t("seconds" if whole < 60 else "minutes" if whole % 60 else "minutes_only", m=whole // 60, s=whole % 60)


def _shorts_check(facts: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """YouTube's two conditions for a Shorts against this video: {fits (None = not measured here), conditions, message: the
    lines a person reads, in the company's language}. `has` is in plain English, for the agent."""
    facts = facts or {"width": 0, "height": 0, "seconds": 0.0}
    w, h, seconds = facts["width"], facts["height"], facts["seconds"]
    form = None if not w or not h else "square" if w == h else "vertical" if w < h else "horizontal"
    whole = int(seconds + 0.5)
    conditions = [
        {"condition": "shape", "need": "vertical (9:16) or square (1:1)",
         "has": f"{form} ({w}×{h})" if form else "not known", "ok": form != "horizontal" if form else None},
        {"condition": "length", "need": "up to 3 minutes",
         "has": (f"{whole // 60} min {whole % 60} s" if whole >= 60 else f"{whole} s") if seconds else "not known",
         "ok": seconds <= SHORTS_SECONDS + 0.5 if seconds else None}]
    shape, length = (c["ok"] for c in conditions)
    fits = False if False in (shape, length) else None if None in (shape, length) else True
    mark = {True: "✅", False: "❌", None: "❔"}
    lines = [_t("shorts_fits" if fits else "shorts_unknown" if fits is None else "shorts_misfit"),
             _t("cond_shape", mark=mark[shape], has=_t(form, size=f"{w}×{h}") if form else _t("unknown")),
             _t("cond_length", mark=mark[length], has=_long(seconds) if seconds else _t("unknown"))]
    if fits is False:
        lines.append(_t("fix_both" if shape is False and length is False else "fix_shape" if shape is False else "fix_length"))
    return {"fits": fits, "conditions": conditions, "message": "\n".join(lines)}


def _fits(kind: str, facts: Optional[Dict[str, Any]]) -> None:
    """A Shorts is vertical or square and at most 3 minutes; any video has a picture."""
    if facts is None:
        return
    if not facts["width"] or not facts["height"]:
        raise YouTubeError("this file has no picture: it is not a video")
    if kind == "shorts":
        check = _shorts_check(facts)
        if check["fits"] is False:
            raise NotShorts(check)


def _refused_as_shorts(key: str) -> bool:
    now = time.time()
    for old in [k for k, at in _NOT_SHORTS.items() if now - at > NOT_SHORTS_HOURS * 3600]:
        _NOT_SHORTS.pop(old, None)
    return key in _NOT_SHORTS


def _facts_text(path: Path, facts: Optional[Dict[str, Any]]) -> str:
    size = path.stat().st_size
    bits = [f"{size / 1024 / 1024:.1f} MB"]
    if facts and facts.get("width"):
        bits.insert(0, f"{facts['width']}×{facts['height']}")
        bits.insert(0, f"{int(round(facts['seconds']))} s")
    return " (" + ", ".join(bits) + ")"


def _download(url: str, folder: Path) -> Path:
    """A video file from a public https link, into a private temporary folder, at most MAX_BYTES."""
    import httpx
    target = folder / "video"
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(60, read=300)) as r:
            if r.status_code >= 400:
                raise YouTubeError(f"the link answered HTTP {r.status_code}: it must be a public link to the video file itself")
            kind = str(r.headers.get("content-type") or "").split(";")[0].strip().lower()
            if kind.startswith(("text/", "application/json")):
                raise YouTubeError("the link opens a page, not a video file: give a link to the file itself (.mp4, .mov)")
            got = 0
            with open(target, "wb") as f:
                for chunk in r.iter_bytes(1024 * 1024):
                    got += len(chunk)
                    if got > MAX_BYTES:
                        raise YouTubeError(f"the video at the link is bigger than {MAX_BYTES // 1024 ** 3} GB")
                    f.write(chunk)
    except httpx.HTTPError as exc:
        raise YouTubeError(f"the video could not be fetched from the link ({type(exc).__name__})") from None
    return target


def _chunks(path: Path, start: int) -> Iterator[bytes]:
    with open(path, "rb") as f:
        f.seek(start)
        while True:
            block = f.read(8 * 1024 * 1024)
            if not block:
                return
            yield block


def _send_file(path: Path, meta: Dict[str, Any], parts: str) -> Dict[str, Any]:
    """Google's resumable upload: one session, the whole file in one request, resumed where it broke off (a status
    query: Content-Range bytes */size → 308 with Range), at most six times; 404 = the session ended."""
    import httpx
    token, _ = _token()
    size = path.stat().st_size
    mime = "video/*"
    try:
        r = httpx.request("POST", UPLOAD, params={"uploadType": "resumable", "part": parts, "notifySubscribers": "true"},
                          json=meta, timeout=TIMEOUT,
                          headers={"Authorization": f"Bearer {token}", "X-Upload-Content-Length": str(size),
                                   "X-Upload-Content-Type": mime})
    except httpx.HTTPError as exc:
        raise YouTubeError(f"YouTube did not answer ({type(exc).__name__})") from None
    if r.status_code >= 400:
        raise YouTubeError(_why(r))
    location = r.headers.get("Location") or r.headers.get("location")
    if not location:
        raise YouTubeError("YouTube did not open an upload (no Location)")
    sent = 0
    for attempt in range(6):
        headers = {"Authorization": f"Bearer {token}", "Content-Length": str(size - sent), "Content-Type": mime}
        if sent:
            headers["Content-Range"] = f"bytes {sent}-{size - 1}/{size}"
        try:
            r = httpx.request("PUT", location, content=_chunks(path, sent), headers=headers,
                              timeout=httpx.Timeout(TIMEOUT, read=900, write=900))
        except httpx.HTTPError:
            r = None
        if r is not None and r.status_code in (200, 201):
            return r.json()
        if r is not None and r.status_code == 404:
            raise YouTubeError("YouTube closed the upload before it ended: upload it again")
        if r is not None and r.status_code not in (308, 500, 502, 503, 504):
            raise YouTubeError(_why(r))
        time.sleep(min(2 ** attempt, 30))
        try:
            q = httpx.request("PUT", location, timeout=TIMEOUT,
                              headers={"Authorization": f"Bearer {token}", "Content-Length": "0", "Content-Range": f"bytes */{size}"})
        except httpx.HTTPError:
            continue
        if q.status_code in (200, 201):
            return q.json()
        if q.status_code == 404:
            raise YouTubeError("YouTube closed the upload before it ended: upload it again")
        if q.status_code == 308:
            have = re.search(r"bytes=0-(\d+)", str(q.headers.get("Range") or ""))
            sent = int(have.group(1)) + 1 if have else 0
    raise YouTubeError("the upload kept breaking off: try again later")


# ------------------------------------------------------------------ the contract: reads

def channel() -> Dict[str, Any]:
    """The connected channel and whether it is ready to publish."""
    if MODE == "mock":
        return {"ready": True, "missing": [], "channel": dict(_demo_state()["channel"]), "note": "demo channel",
                "as_of": _stamp(), "demo": True}
    if _missing():
        return _missing()  # type: ignore[return-value]
    try:
        row = _channel()
        _, scopes = _token()
    except YouTubeError as exc:
        return {"error": str(exc)}
    missing, notes = [], []
    if scopes and not scopes & UPLOAD_SCOPES:
        missing.append("scope:upload")
        notes.append(f"the refresh token cannot upload: make it again with the scope {FULL_SCOPE}")
    if scopes and not scopes & WRITE_SCOPES:
        missing.append("scope:youtube")
        notes.append(f"playlists and visibility changes need the scope {FULL_SCOPE}: make the refresh token again with it")
    out = {"ready": "scope:upload" not in missing, "missing": missing,
           "channel": {k: v for k, v in row.items() if k != "uploads"}, "as_of": _stamp()}
    if notes:
        out["note"] = "; ".join(notes)
    return out


def videos(limit: int = 10) -> Dict[str, Any]:
    """The channel's latest uploads, newest first."""
    limit = max(1, min(int(limit or 10), 50))
    if MODE == "mock":
        rows = _demo_state()["videos"][:limit]
        return {"count": len(rows), "videos": rows, "as_of": _stamp(), "demo": True}
    if _missing():
        return _missing()  # type: ignore[return-value]
    try:
        uploads = _channel().get("uploads")
        if not uploads:
            return {"count": 0, "videos": [], "as_of": _stamp()}
        data = _call("GET", "/playlistItems", {"part": "contentDetails", "playlistId": uploads, "maxResults": limit})
        ids = [(i.get("contentDetails") or {}).get("videoId") for i in data.get("items") or []]
        rows = _video_rows([i for i in ids if i])
    except YouTubeError as exc:
        return {"error": str(exc)}
    return {"count": len(rows), "videos": rows, "as_of": _stamp()}


def playlists() -> Dict[str, Any]:
    """The channel's playlists."""
    if MODE == "mock":
        rows = list(_demo_state()["playlists"])
        return {"count": len(rows), "playlists": rows, "as_of": _stamp(), "demo": True}
    if _missing():
        return _missing()  # type: ignore[return-value]
    try:
        rows = _playlist_rows()
    except YouTubeError as exc:
        return {"error": str(exc)}
    return {"count": len(rows), "playlists": rows, "as_of": _stamp()}


# ------------------------------------------------------------------ the contract: writes

def _check_texts(title: str, description: str, tags: List[str]) -> Optional[str]:
    if not title:
        return "a video needs a title: ask the person for it, or propose one and let them approve it"
    if len(title) > 100:
        return f"the title is {len(title)} characters: YouTube allows 100"
    if _bad_text(title) or _bad_text(description):
        return "YouTube refuses the signs < and > in a title or a description: take them out"
    if len(description.encode("utf-8")) > 5000:
        return f"the description is {len(description.encode('utf-8'))} bytes: YouTube allows 5000"
    total = sum(len(t) + (2 if " " in t else 0) for t in tags) + max(len(tags) - 1, 0)
    if total > 500:
        return f"the tags come to {total} characters: YouTube allows 500 together"
    return None


def _time_ahead(text: Any) -> Tuple[Optional[datetime], Optional[str]]:
    """A time a person gave: (it, None), or (None, why it cannot be used)."""
    if not str(text or "").strip():
        return None, None
    when = _when(text)
    if when is None:
        return None, "publish_at must be 'YYYY-MM-DD HH:MM' on the company's clock, e.g. '2026-11-20 19:00'"
    now = _now()
    if when < now + timedelta(minutes=SOONEST_MIN):
        return None, (f"{when:%d.%m.%Y %H:%M} is too soon or has passed (it is {now:%d.%m.%Y %H:%M} now, {_tzname()}): "
                      f"choose a time at least {SOONEST_MIN} minutes ahead, a person approves it first")
    return when, None


def _list(value: Any) -> List[str]:
    if isinstance(value, str):
        value = [v for v in re.split(r"[,\n]", value)]
    return [str(v).strip().lstrip("#") for v in (value or []) if str(v or "").strip().lstrip("#")]


DEMO_FACTS = {"seconds": 48.0, "width": 1080, "height": 1920}


def check_shorts(file: str = "", job_id: str = "", url: str = "") -> Dict[str, Any]:
    """Whether a video can be a Shorts, by YouTube's own conditions, before anything else is asked about it. It only
    looks: nothing is uploaded, and no one has to approve it."""
    given = [x for x in (str(file or "").strip(), str(job_id or "").strip(), str(url or "").strip()) if x]
    if len(given) != 1:
        return {"error": "give the video once: file (a video sent in this chat, its name as you got it), job_id (a "
                         "finished studio video) or url (measured only when it is uploaded)"}
    facts = None
    if not str(url or "").strip():
        try:
            path = _sent_file(file) if str(file or "").strip() else _studio_file(job_id)
            facts = _probe(path)
        except YouTubeError as exc:
            if MODE != "mock":
                return {"error": str(exc)}
            facts = DEMO_FACTS                                     # the demo takes any name
        if facts is not None and (not facts["width"] or not facts["height"]):
            return {"error": "this file has no picture: it is not a video"}
    out = {"video": given[0] if not file else Path(given[0]).name, **_shorts_check(facts)}
    return {**out, "demo": True} if MODE == "mock" else out


def probe() -> List[Dict[str, Any]]:
    """What the keys let the agents do, a row each, for the card's Check on the Connections page: the channel they belong
    to, uploading, and what needs the whole scope (a refresh token made for uploads alone passes every question, and then
    each playlist and visibility change fails). Only looks; nothing is uploaded."""
    if MODE == "mock" or _missing():
        return []
    try:
        row = _channel()
        _, scopes = _token()
    except YouTubeError:
        return []                                             # the question `channel` has said why
    again = f"make the refresh token again with the scope {FULL_SCOPE} (docs/youtube.md, step 6)"
    upload, full = (not scopes or bool(scopes & s) for s in (UPLOAD_SCOPES, WRITE_SCOPES))
    return [{"key": "channel", "ok": True, "detail": f"«{row['title']}»" + (f" {row['handle']}" if row.get("handle") else "")},
            {"key": "uploads and Shorts", "ok": upload, "detail": "allowed" if upload else f"not allowed: {again}"},
            {"key": "playlists, visibility, deleting", "ok": full, "detail": "allowed" if full else f"not allowed: {again}"},
            {"key": "Shorts measured before uploading", "ok": True if shutil.which("ffprobe") else None,
             "detail": "ffprobe is here" if shutil.which("ffprobe") else
             "ffprobe is not on this server (it comes with ffmpeg): a video's shape and length are not checked first"}]


def check_sample(tool: str, args: Dict[str, Any]) -> Any:
    """What `agentco check` asks for real: a video is measured only when a person sent one."""
    return "measures a video sent in a chat: asked when there is one" if tool == "check_shorts" and MODE != "mock" else args


def _uploaded(vid: str, shorts: bool, when: Optional[datetime]) -> str:
    key = "uploaded_shorts" if shorts else "uploaded"
    link = _link(vid, shorts)
    return _t(f"{key}_at", when=f"{when:%d.%m.%Y %H:%M}", link=link) if when else _t(key, link=link)


def upload_video(kind: str, title: str, privacy: str, file: str = "", job_id: str = "", url: str = "", description: str = "",
                 tags: Any = None, publish_at: str = "", playlist: str = "", new_playlist: str = "", playlist_privacy: str = "",
                 made_for_kids: bool = False, ai_made: bool = False, ordinary_video: bool = False, asked: str = "",
                 dry_run: bool = False) -> Dict[str, Any]:
    """Upload one video or Shorts to the channel. With dry_run it checks everything it can and says exactly what would be
    uploaded, where and how; it uploads nothing. `ordinary_video`: the person agreed to an ordinary video after this one
    was refused as a Shorts (a person's word changes what they asked for, never the agent's). `asked`: what the person
    said, shorts or video, apart from what is being uploaded: an agent that saw a horizontal video went straight to kind
    video, without a refusal to stop it."""
    kind = str(kind or "").strip().lower()
    if kind in ("short", "shorts", "youtube shorts"):
        kind = "shorts"
    if kind not in ("video", "shorts"):
        return {"error": "kind must be video or shorts: ask the person where it goes, YouTube or YouTube Shorts"}
    privacy = _privacy(privacy) or ""
    if privacy not in PRIVACY:
        return {"error": "ask the person who may see it: public (everyone), unlisted (only who has the link) or private (only the channel)"}
    title, description = " ".join(str(title or "").split()), str(description or "").strip()
    tags = _list(tags)
    if kind == "shorts" and "#shorts" not in (title + " " + description).lower():
        description = (description + "\n\n#Shorts").strip()
    problem = _check_texts(title, description, tags)
    if problem:
        return {"error": problem}
    when, problem = _time_ahead(publish_at)
    if problem:
        return {"error": problem}
    if when and privacy != "public":
        return {"error": "publish_at makes the video public at that time: give privacy public with it, or leave publish_at "
                         "empty and upload it unlisted or private now"}
    playlist, new_playlist = str(playlist or "").strip(), " ".join(str(new_playlist or "").split())
    if playlist and new_playlist:
        return {"error": "give either playlist (one already there) or new_playlist (a new one), not both"}
    if new_playlist and (len(new_playlist) > 150 or _bad_text(new_playlist)):
        return {"error": "a playlist's title is at most 150 characters, without < or >"}
    list_privacy = _privacy(playlist_privacy) or privacy
    if list_privacy not in PRIVACY:
        return {"error": "playlist_privacy must be public, unlisted or private"}
    given = [x for x in (str(file or "").strip(), str(job_id or "").strip(), str(url or "").strip()) if x]
    if len(given) != 1:
        return {"error": "give the video once: file (a video sent in this chat, its name as you got it), job_id (a "
                         "finished studio video) or url (a public https:// link to the video file)"}
    url = str(url or "").strip()
    if url and not url.startswith("https://"):
        return {"error": "url must be a public https:// link to the video file itself"}
    if url and re.search(r"(youtube\.com|youtu\.be)/", url):
        return {"error": "that is a YouTube link: the video is already on YouTube"}
    key = url or str(job_id or "").strip() or Path(str(file)).name          # this video, for what was refused as a Shorts
    if kind == "video" and not ordinary_video and (_refused_as_shorts(key) or "short" in str(asked or "").lower()):
        _NOT_SHORTS[key] = time.time()
        return {"error": "a Shorts was asked for with this video: call it with kind shorts. When it cannot be one: "
                         f"{ASK_FIRST[0].lower()}{ASK_FIRST[1:]}"}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    path: Optional[Path] = None
    try:
        facts = None
        if file or job_id:
            try:
                path = _sent_file(file) if file else _studio_file(job_id)
            except YouTubeError:
                if MODE != "mock":
                    raise
                path = None                                        # the demo takes any name
            if path is not None:
                facts = _probe(path)
                _fits(kind, facts)
        if MODE == "mock":
            state = _demo_state()
            name = state["channel"]["title"]
            rows = state["playlists"]
        else:
            name = _channel()["title"]
            rows = _playlist_rows() if (playlist or new_playlist) else []
            if playlist or new_playlist:
                _need_full_scope()
        target = _find_playlist(playlist, rows) if playlist else None
        if new_playlist and any(p["title"].strip().lower() == new_playlist.lower() for p in rows):
            return {"error": f"a playlist «{new_playlist}» is already on the channel: give it as playlist instead"}
    except YouTubeError as exc:
        if isinstance(exc, NotShorts):
            _NOT_SHORTS[key] = time.time()
            return exc.answer()
        return {"error": str(exc)}
    shape = _shorts_shape(facts)
    shorts = kind == "shorts" if shape is None else shape     # what YouTube makes of it
    if dry_run:
        source =(_t("file", name=path.name, facts=_facts_text(path, facts)) if path else
                  _t("link", url=_clip(url, 120)) if url else _t("file", name=Path(str(file or job_id)).name, facts=""))
        about = (_t("described", text=_clip(description), n=len(description)) if description else _t("no_description"))
        about += _t("tags", tags=", ".join(tags)) if tags else ""
        about += _t("kids", yes=_t("yes") if made_for_kids else _t("no"))
        about += _t("ai") if ai_made else ""
        where = (_t("into", title=target["title"]) if target else
                 _t("into_new", title=new_playlist, privacy=_t(list_privacy)) if new_playlist else "")
        preview = _t("upload", what=_t(kind), channel=name, title=title, privacy=_t(privacy),
                     when=_t("at", when=f"{when:%d.%m.%Y %H:%M}", tz=_tzname()) if when else "", playlist=where,
                     source=source, about=about).strip()
        note = (_t("becomes_shorts") if kind == "video" and shorts else
                _t("not_shorts") if kind == "video" and (shape is False or ordinary_video) else
                _t("unmeasured") if kind == "shorts" and shape is None and path is not None and MODE != "mock" else "")
        preview = f"{preview} {note}".strip()
        return {"ok": True, "preview": preview + (_t("demo") if MODE == "mock" else "")}
    meta = {"snippet": {"title": title, "description": description, "tags": tags,
                        "categoryId": str(os.environ.get("YOUTUBE_CATEGORY") or "22").strip()},
            "status": {"privacyStatus": "private" if when else privacy, "selfDeclaredMadeForKids": bool(made_for_kids),
                       "containsSyntheticMedia": bool(ai_made)},
            "paidProductPlacementDetails": {"hasPaidProductPlacement": False}}
    if when:
        meta["status"]["publishAt"] = _utc(when)
    if MODE == "mock":
        state = _demo_state()
        state["n"] += 1
        vid = f"dQw4demo{state['n']:03d}"
        state["videos"].insert(0, {"id": vid, "title": title, "date": _now().strftime("%Y-%m-%d %H:%M"),
                                   "publish_at": when.strftime("%Y-%m-%d %H:%M") if when else None,
                                   "privacy": meta["status"]["privacyStatus"], "seconds": None, "views": 0, "likes": 0,
                                   "comments": 0, "shorts": shorts, "link": _link(vid, shorts)})
        placed = target
        if new_playlist:
            placed = {"id": f"PLdemo_{state['n']}", "title": new_playlist, "privacy": list_privacy, "videos": 0,
                      "link": _playlist_link(f"PLdemo_{state['n']}")}
            state["playlists"].append(placed)
        message = _uploaded(vid, shorts, when)
        if placed:
            message += _t("in_playlist", title=placed["title"])
        return {"ok": True, "id": vid, "link": _link(vid, shorts), "shorts": shorts, "privacy": meta["status"]["privacyStatus"],
                "publish_at": when.strftime("%Y-%m-%d %H:%M") if when else None,
                "playlist": {"id": placed["id"], "title": placed["title"]} if placed else None,
                "message": message + _t("demo"), "demo": True}
    try:
        with tempfile.TemporaryDirectory(prefix="agentco-youtube-") as folder:
            os.chmod(folder, 0o700)
            if url:
                path = _download(url, Path(folder))
                facts = _probe(path)
                _fits(kind, facts)
                shape = _shorts_shape(facts)
                shorts = shorts if shape is None else shape
            assert path is not None
            made = _send_file(path, meta, "snippet,status,paidProductPlacementDetails")
    except YouTubeError as exc:
        if isinstance(exc, NotShorts):
            _NOT_SHORTS[key] = time.time()
            return exc.answer()
        return {"error": str(exc)}
    vid = str(made.get("id") or "")
    if not vid:
        return {"error": "YouTube took the file but gave no video id: look on the channel before uploading it again"}
    _NOT_SHORTS.pop(key, None)
    message = _uploaded(vid, shorts, when)
    placed = None
    if target or new_playlist:
        try:
            if new_playlist:
                made_list = _call("POST", "/playlists", {"part": "snippet,status"},
                                  {"snippet": {"title": new_playlist}, "status": {"privacyStatus": list_privacy}})
                target = {"id": made_list.get("id", ""), "title": new_playlist}
            _call("POST", "/playlistItems", {"part": "snippet"},
                  {"snippet": {"playlistId": target["id"], "resourceId": {"kind": "youtube#video", "videoId": vid}}})
            placed = {"id": target["id"], "title": target["title"]}
            message += _t("in_playlist", title=target["title"])
        except YouTubeError as exc:
            message += _t("playlist_failed", why=str(exc))
    return {"ok": True, "id": vid, "link": _link(vid, shorts), "shorts": shorts, "privacy": meta["status"]["privacyStatus"],
            "publish_at": when.strftime("%Y-%m-%d %H:%M") if when else None, "playlist": placed, "message": message}


def create_playlist(title: str, privacy: str, description: str = "", dry_run: bool = False) -> Dict[str, Any]:
    """Make a new playlist on the channel. With dry_run it only checks and says what would be made."""
    title, description = " ".join(str(title or "").split()), str(description or "").strip()
    privacy = _privacy(privacy) or ""
    if not title:
        return {"error": "a playlist needs a title"}
    if privacy not in PRIVACY:
        return {"error": "ask the person who may see the playlist: public, unlisted or private"}
    if len(title) > 150 or _bad_text(title) or _bad_text(description) or len(description) > 5000:
        return {"error": "a playlist's title is at most 150 characters and its description 5000, without < or >"}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        if MODE == "mock":
            state = _demo_state()
            name, rows = state["channel"]["title"], state["playlists"]
        else:
            _need_full_scope()
            name, rows = _channel()["title"], _playlist_rows()
        if any(p["title"].strip().lower() == title.lower() for p in rows):
            return {"error": f"a playlist «{title}» is already on the channel: use it"}
        if dry_run:
            about = _t("described", text=_clip(description), n=len(description)) if description else ""
            return {"ok": True, "preview": _t("create", channel=name, title=title, privacy=_t(privacy), about=about).strip()
                    + (_t("demo") if MODE == "mock" else "")}
        if MODE == "mock":
            state["n"] += 1
            pid = f"PLdemo_{state['n']}"
            state["playlists"].append({"id": pid, "title": title, "privacy": privacy, "videos": 0, "link": _playlist_link(pid)})
            return {"ok": True, "id": pid, "title": title, "privacy": privacy, "link": _playlist_link(pid),
                    "message": _t("created", title=title, link=_playlist_link(pid)) + _t("demo"), "demo": True}
        made = _call("POST", "/playlists", {"part": "snippet,status"},
                     {"snippet": {"title": title, "description": description}, "status": {"privacyStatus": privacy}})
    except YouTubeError as exc:
        return {"error": str(exc)}
    pid = str(made.get("id") or "")
    return {"ok": True, "id": pid, "title": title, "privacy": privacy, "link": _playlist_link(pid),
            "message": _t("created", title=title, link=_playlist_link(pid))}


def add_to_playlist(video: str, playlist: str, dry_run: bool = False) -> Dict[str, Any]:
    """Put a video of the channel into one of its playlists. With dry_run it only checks and says what would be done."""
    vid = _video_id(video)
    if not vid:
        return {"error": "give the video's id or its YouTube link (videos lists them)"}
    if not str(playlist or "").strip():
        return {"error": "say which playlist: its id or its exact title (playlists lists them)"}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        if MODE == "mock":
            state = _demo_state()
            target = _find_playlist(playlist, state["playlists"])
            shown = next((v for v in state["videos"] if v["id"] == vid), None)
            if shown is None:
                return {"error": "there is no such video on the channel (videos lists them)"}
        else:
            _need_full_scope()
            target = _find_playlist(playlist, _playlist_rows())
            found = _video_rows([vid])
            if not found:
                return {"error": "there is no such video on the channel (videos lists them)"}
            shown = found[0]
            there = _call("GET", "/playlistItems", {"part": "id", "playlistId": target["id"], "videoId": vid, "maxResults": 1})
            if there.get("items"):
                return {"error": f"«{shown['title']}» is already in the playlist «{target['title']}»"}
        if dry_run:
            return {"ok": True, "preview": _t("add", video=shown["title"], playlist=target["title"]) + (_t("demo") if MODE == "mock" else "")}
        if MODE != "mock":
            _call("POST", "/playlistItems", {"part": "snippet"},
                  {"snippet": {"playlistId": target["id"], "resourceId": {"kind": "youtube#video", "videoId": vid}}})
    except YouTubeError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "video": vid, "playlist": {"id": target["id"], "title": target["title"]},
           "link": f"https://www.youtube.com/watch?v={vid}&list={target['id']}", "message": _t("added", playlist=target["title"])}
    if MODE == "mock":
        out.update(demo=True, message=out["message"] + _t("demo"))
    return out


STATUS_KEPT = ("privacyStatus", "publishAt", "license", "embeddable", "publicStatsViewable")   # sent back as they are


def set_privacy(video: str, privacy: str, publish_at: str = "", dry_run: bool = False) -> Dict[str, Any]:
    """Make a video public, unlisted or private, or have a private one go public at a time. With dry_run it only reads
    the video and says what would change."""
    vid = _video_id(video)
    if not vid:
        return {"error": "give the video's id or its YouTube link (videos lists them)"}
    privacy = _privacy(privacy) or ""
    if privacy not in PRIVACY:
        return {"error": "ask the person: public (everyone), unlisted (only who has the link) or private (only the channel)"}
    when, problem = _time_ahead(publish_at)
    if problem:
        return {"error": problem}
    if when and privacy != "public":
        return {"error": "publish_at makes the video public at that time: give privacy public with it"}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        if MODE == "mock":
            row = next((v for v in _demo_state()["videos"] if v["id"] == vid), None)
            if row is None:
                return {"error": "there is no such video on the channel (videos lists them)"}
            title, before, link = row["title"], row["privacy"], row["link"]
            status: Dict[str, Any] = {}
        else:
            _need_full_scope()
            data = _call("GET", "/videos", {"part": "status,snippet,contentDetails,player", "id": vid, **SIZED})
            items = data.get("items") or []
            if not items:
                return {"error": "there is no such video on the channel (videos lists them)"}
            title = (items[0].get("snippet") or {}).get("title") or vid
            status = items[0].get("status") or {}
            before, link = status.get("privacyStatus") or "private", _link(vid, bool(_is_shorts(items[0])))
        if when and before != "private":
            return {"error": f"«{title}» is {before} now: a set time works only for a private video that has never been public"}
        after_text = _t(privacy)
        when_text = _t("at", when=f"{when:%d.%m.%Y %H:%M}", tz=_tzname()) if when else ""
        if dry_run:
            return {"ok": True, "preview": _t("privacy", video=title, before=_t(before), after=after_text, when=when_text)
                    + (_t("demo") if MODE == "mock" else "")}
        new = {k: status[k] for k in STATUS_KEPT if k in status}
        new.pop("publishAt", None)
        new["privacyStatus"] = "private" if when else privacy
        if when:
            new["publishAt"] = _utc(when)
        if MODE == "mock":
            row.update(privacy=new["privacyStatus"], publish_at=when.strftime("%Y-%m-%d %H:%M") if when else None)
        else:
            _call("PUT", "/videos", {"part": "status"}, {"id": vid, "status": new})
    except YouTubeError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "id": vid, "privacy": new["privacyStatus"], "publish_at": when.strftime("%Y-%m-%d %H:%M") if when else None,
           "link": link, "message": _t("changed", video=title, after=after_text, when=when_text, link=link)}
    if MODE == "mock":
        out.update(demo=True, message=out["message"] + _t("demo"))
    return out


PLAYLIST_KEPT = ("title", "description", "defaultLanguage")                                    # an update deletes what it leaves out


def set_playlist_privacy(playlist: str, privacy: str, dry_run: bool = False) -> Dict[str, Any]:
    """Make one of the channel's playlists public, unlisted or private (its videos keep their own visibility). With
    dry_run it only reads the playlist and says what would change."""
    if not str(playlist or "").strip():
        return {"error": "say which playlist: its id or its exact title (playlists lists them)"}
    privacy = _privacy(privacy) or ""
    if privacy not in PRIVACY:
        return {"error": "ask the person who may see the playlist: public (everyone), unlisted (only who has the link) or "
                         "private (only the channel)"}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        if MODE == "mock":
            state = _demo_state()
            name, rows = state["channel"]["title"], state["playlists"]
        else:
            _need_full_scope()
            name, rows = _channel()["title"], _playlist_rows()       # only the channel's own (mine=true)
        target = _find_playlist(playlist, rows)
        pid, title, before = target["id"], target["title"], target["privacy"]
        if before == privacy:
            return {"error": f"the playlist «{title}» is already {privacy}: there is nothing to change"}
        if dry_run:
            return {"ok": True, "preview": _t("playlist_privacy", playlist=title, n=target.get("videos") or 0, channel=name,
                                              before=_t(before), after=_t(privacy)) + (_t("demo") if MODE == "mock" else "")}
        if MODE == "mock":
            target["privacy"] = privacy
        else:
            items = _call("GET", "/playlists", {"part": "snippet,status", "id": pid}).get("items") or []
            if not items:
                return {"error": "there is no such playlist on the channel (playlists lists them)"}
            snippet, status = items[0].get("snippet") or {}, items[0].get("status") or {}
            kept = {"title": title, **{k: snippet[k] for k in PLAYLIST_KEPT if snippet.get(k)}}
            new = {"privacyStatus": privacy}
            if status.get("podcastStatus") in ("enabled", "disabled"):
                new["podcastStatus"] = status["podcastStatus"]
            _call("PUT", "/playlists", {"part": "snippet,status"}, {"id": pid, "snippet": kept, "status": new})
    except YouTubeError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "id": pid, "title": title, "privacy": privacy, "link": _playlist_link(pid),
           "message": _t("playlist_changed", playlist=title, after=_t(privacy), link=_playlist_link(pid))}
    if MODE == "mock":
        out.update(demo=True, message=out["message"] + _t("demo"))
    return out


def _own_video(vid: str) -> Dict[str, Any]:
    """One of the channel's own videos (videos.list answers any public video by its id: another channel's is refused)."""
    data = _call("GET", "/videos", {"part": "snippet,status", "id": vid})
    items = data.get("items") or []
    if not items:
        raise YouTubeError("there is no such video on the channel (videos lists them)")
    snippet, status = items[0].get("snippet") or {}, items[0].get("status") or {}
    if snippet.get("channelId") != _channel()["id"]:
        raise YouTubeError("that video belongs to another channel: only the company's own videos can be changed")
    return {"id": vid, "title": snippet.get("title") or vid, "privacy": status.get("privacyStatus") or "private"}


def delete_video(video: str, dry_run: bool = False) -> Dict[str, Any]:
    """Delete one of the channel's videos for good. With dry_run it only reads it and says what would be deleted."""
    vid = _video_id(video)
    if not vid:
        return {"error": "give the video's id or its YouTube link (videos lists them)"}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        if MODE == "mock":
            state = _demo_state()
            row = next((v for v in state["videos"] if v["id"] == vid), None)
            if row is None:
                return {"error": "there is no such video on the channel (videos lists them)"}
            name = state["channel"]["title"]
        else:
            _need_full_scope()
            row, name = _own_video(vid), _channel()["title"]
        if dry_run:
            return {"ok": True, "preview": _t("delete_video", channel=name, video=row["title"], privacy=_t(row["privacy"]),
                                              link=_link(vid)) + (_t("demo") if MODE == "mock" else "")}
        if MODE == "mock":
            state["videos"].remove(row)
        else:
            _call("DELETE", "/videos", {"id": vid})
    except YouTubeError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "id": vid, "title": row["title"], "message": _t("deleted_video", video=row["title"])}
    if MODE == "mock":
        out.update(demo=True, message=out["message"] + _t("demo"))
    return out


def delete_playlist(playlist: str, dry_run: bool = False) -> Dict[str, Any]:
    """Delete one of the channel's playlists (its videos stay). With dry_run it only says what would be deleted."""
    if not str(playlist or "").strip():
        return {"error": "say which playlist: its id or its exact title (playlists lists them)"}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        if MODE == "mock":
            state = _demo_state()
            name, rows = state["channel"]["title"], state["playlists"]
        else:
            _need_full_scope()
            name, rows = _channel()["title"], _playlist_rows()       # only the channel's own (mine=true)
        target = _find_playlist(playlist, rows)
        if dry_run:
            return {"ok": True, "preview": _t("delete_playlist", channel=name, playlist=target["title"], n=target.get("videos") or 0)
                    + (_t("demo") if MODE == "mock" else "")}
        if MODE == "mock":
            state["playlists"] = [p for p in rows if p["id"] != target["id"]]
        else:
            _call("DELETE", "/playlists", {"id": target["id"]})
    except YouTubeError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "id": target["id"], "title": target["title"], "message": _t("deleted_playlist", playlist=target["title"])}
    if MODE == "mock":
        out.update(demo=True, message=out["message"] + _t("demo"))
    return out


def remove_from_playlist(video: str, playlist: str, dry_run: bool = False) -> Dict[str, Any]:
    """Take a video out of one of the channel's playlists (the video stays). With dry_run it only checks and says so."""
    vid = _video_id(video)
    if not vid:
        return {"error": "give the video's id or its YouTube link (videos lists them)"}
    if not str(playlist or "").strip():
        return {"error": "say which playlist: its id or its exact title (playlists lists them)"}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        if MODE == "mock":
            state = _demo_state()
            target = _find_playlist(playlist, state["playlists"])
            row = next((v for v in state["videos"] if v["id"] == vid), None)
            if row is None:
                return {"error": "there is no such video on the channel (videos lists them)"}
            title, item = row["title"], None
        else:
            _need_full_scope()
            target = _find_playlist(playlist, _playlist_rows())
            there = _call("GET", "/playlistItems", {"part": "id,snippet", "playlistId": target["id"], "videoId": vid, "maxResults": 1})
            items = there.get("items") or []
            if not items:
                return {"error": f"that video is not in the playlist «{target['title']}»"}
            item = items[0].get("id")
            title = ((items[0].get("snippet") or {}).get("title")) or vid
        if dry_run:
            return {"ok": True, "preview": _t("remove", video=title, playlist=target["title"]) + (_t("demo") if MODE == "mock" else "")}
        if MODE != "mock":
            _call("DELETE", "/playlistItems", {"id": item})
    except YouTubeError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "video": vid, "playlist": {"id": target["id"], "title": target["title"]},
           "message": _t("removed", playlist=target["title"])}
    if MODE == "mock":
        out.update(demo=True, message=out["message"] + _t("demo"))
    return out


# ------------------------------------------------------------------ explore

# What an agent may read when the questions above do not reach it (agentco/explore.py): the channel's own videos and
# playlists, GET only. Comments are left out: they carry who wrote them.
EXPLORE = [
    {"id": "video", "method": "GET", "path": "/videos",
     "about": "one or more of the channel's videos with every field (title, description, tags, status, numbers, length)",
     "params": {"id": "video ids, comma-separated (videos lists them)", "part": "snippet,statistics,status,contentDetails"}},
    {"id": "playlist_items", "method": "GET", "path": "/playlistItems", "about": "the videos in one of the channel's playlists",
     "params": {"playlistId": "a playlist's id (playlists lists them)", "part": "snippet,contentDetails", "maxResults": "≤ 50",
                "pageToken": "the next page"}},
]
ALLOWED_PARAMS = {"id", "part", "playlistId", "maxResults", "pageToken"}


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Any:
    for name in params:
        if name not in ALLOWED_PARAMS:
            raise YouTubeError(f"'{name}' cannot be used here: explore reads only the channel's own videos and playlists")
    query = dict(params)
    query.setdefault("part", "snippet")
    if path == "/videos":
        query["id"] = ",".join(v for v in (_video_id(x) for x in str(query.get("id") or "").split(",")) if v)
        if not query["id"]:
            raise YouTubeError("give video ids (videos lists them)")
    data = _call(method, path, query)
    if path == "/videos":                                    # only this channel's own
        mine = _channel()["id"]
        data["items"] = [v for v in data.get("items") or [] if (v.get("snippet") or {}).get("channelId") == mine]
    return data


def explore(endpoint=None, params=None):
    """Read what the questions above do not give, from EXPLORE only (agentco/explore.py), on the company's own channel."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    try:
        return ex.run("YouTube", EXPLORE, _explore_fetch, endpoint, params, MODE)
    except YouTubeError as exc:
        return {"error": str(exc)}


TOOLS = {"channel": channel, "videos": videos, "playlists": playlists, "check_shorts": check_shorts, "upload_video": upload_video,
         "create_playlist": create_playlist, "add_to_playlist": add_to_playlist, "set_privacy": set_privacy,
         "set_playlist_privacy": set_playlist_privacy, "delete_video": delete_video, "delete_playlist": delete_playlist,
         "remove_from_playlist": remove_from_playlist, "explore": explore}
