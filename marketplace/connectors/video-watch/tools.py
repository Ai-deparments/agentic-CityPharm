"""Watching videos: the `video` capability (marketplace/capabilities/video.yaml, docs/marketing.md → Watching videos),
ported from the owner's marketolog team (video_watch, video_study and the video-deep-analysis skill).

watch_video   the agent watches the video itself: it is downloaded here, frames across it (dense on the first 3
              seconds, the hook) go back with the answer as contact-sheet pictures, the speech as a transcript (the
              company's speech service, when one has a key), and for a video or a part up to 5 minutes the deep
              breakdown measured here, free (watch.py, deep.py, sound.py: cuts, pacing, music sync, loudness, colours,
              the voice). Carousels and photo posts slide by slide. Costs only the transcript.
study_video   Gemini watches it: for a video that cannot be downloaded here (YouTube often blocks servers) or a long
              one to summarise. Priced by Gemini's token counts. With GEMINI_API_KEY through Google's own API (the
              File API takes a long video whole); else with OPENROUTER_API_KEY — the key voice messages already use —
              the same Gemini through OpenRouter: the video goes inline (base64, made smaller here past
              OPENROUTER_VIDEO_MAX_MB, 15), a YouTube link as it is; the cost as OpenRouter reports it.

VIDEO_WATCH_MODE=mock   the contract's demo answers (marked "demo": true): nothing is downloaded or sent.
VIDEO_WATCH_MODE=real   watch_video needs ffmpeg, Pillow and numpy; study_video GEMINI_API_KEY or OPENROUTER_API_KEY
                        (GEMINI_VIDEO_MODEL, default gemini-3.5-flash-lite; OPENROUTER_VIDEO_MODEL, default the same
                        model's OpenRouter name, google/gemini-3.5-flash-lite).

Where a video comes from:
  our Instagram   a post or reel link (instagram.com/reel/…, /p/…) or a media id of the company's own account(s):
                  Meta's Graph API gives its files (META_BRANDS' accounts, else META_IG_USER_ID with
                  META_SYSTEM_USER_TOKEN), a carousel's slides too.
  another account's Instagram post or reel, a YouTube or TikTok video: Meta's API does not give them, so they are
                  refused unless VIDEO_YTDLP=on, then yt-dlp downloads them (Instagram's and YouTube's terms forbid
                  automated downloading: the company's own choice, off by default). Many need a signed-in session:
                  VIDEO_YTDLP_COOKIES names a cookies file (Netscape format) inside the company's folder that the
                  company put there itself; nothing here ever signs in, and the file's content is never shown.
                  study_video gives a YouTube link to Gemini as it is (Gemini watches YouTube itself).
  a file          a name from the company's videos/ folder (COMPANY_DIR/videos), one sent in a chat (the studio's
                  inbox, COMPANY_DIR/video/inbox: a photo or a screenshot someone sent, 2026-11-18) or one the studio
                  finished (video/out), nothing outside them; a picture comes back as it is, one picture.
A download stays in a private cache for CACHE_HOURS (so a close look at a part does not download again), one per user
of the server (_cache_root: never a folder another user made); a file sent to Gemini is deleted there right after its
analysis.

Gemini's price (ai.google.dev/gemini-api/docs/pricing, checked 2026-11-05) for gemini-3.5-flash-lite: $0.30 per
million input tokens (video included) and $2.50 per million output tokens; a second of video is about 263 tokens, so a
minute costs about a cent. GEMINI_VIDEO_PRICE_IN / _OUT (USD per million) for another model. Every cost comes back so
it counts in the company's daily budget; a dry run gives the estimate the engine checks against what is left of it.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

MODE = os.environ.get("VIDEO_WATCH_MODE", "mock")
API = "https://generativelanguage.googleapis.com"
OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_MAX_MB = 15                      # a video goes inline (base64) through OpenRouter: a larger one made smaller
MODEL = "gemini-3.5-flash-lite"
PRICE_IN, PRICE_OUT = 0.30, 2.50            # USD per million tokens (gemini-3.5-flash-lite)
TOKENS_PER_SECOND = 263
ESTIMATE_SECONDS = 180                      # a dry run does not know the length yet: priced as three minutes
MAX_BYTES = 300 * 1024 * 1024
VIDEO_SUFFIXES = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
FILE_FOLDERS = ("videos", "video/inbox")     # the company's videos/, then what people sent in a chat (the studio's inbox)
PICTURE_MAX_BYTES = 3_500_000                # a bigger picture is made smaller before it goes to the model
PICTURE_MAX_SIDE = 2000
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp")
WATCH_MAX_SECONDS = 1800                    # a download for watch_video (VIDEO_MAX_SECONDS)
CACHE_HOURS = 6
MAX_SLIDES = 20
MAX_SLIDE_VIDEOS = 4
TIKTOK = re.compile(r"https?://(?:www\.|vm\.|vt\.)?tiktok\.com/\S+", re.I)
SPEECH = (("OPENROUTER_API_KEY", "openrouter"), ("GROQ_API_KEY", "groq"), ("ELEVENLABS_API_KEY", "elevenlabs"))
YOUTUBE_ID = re.compile(r"(?:v=|youtu\.be/|shorts/|live/|embed/)([\w-]{11})")
INSTAGRAM_CODE = re.compile(r"instagram\.com/(?:[\w.]+/)?(?:reel|reels|p|tv)/([\w-]+)", re.I)
_used: Dict[str, int] = {}                  # videos watched per day (this process)

TEXT = {
    "en": {"preview": "Watches {what} with Gemini ({model}): about ${usd:.2f} (a minute of video is about a cent).",
           "watch": "Watches {what} here: frames, the deep breakdown{speech}.",
           "speech": " and the speech through {service} (about ${usd:.2f})",
           "ig": "the Instagram post {code}", "yt": "the YouTube video {code}", "tt": "the TikTok video {code}",
           "file": "the file videos/{code}", "demo": " Demo: nothing is sent."},
    "uz": {"preview": "{what} Gemini ({model}) bilan ko'riladi: taxminan ${usd:.2f} (video daqiqasi taxminan bir sent).",
           "watch": "{what} shu yerda ko'riladi: kadrlar, chuqur tahlil{speech}.",
           "speech": " va nutq {service} orqali (taxminan ${usd:.2f})",
           "ig": "Instagram'dagi {code} post", "yt": "YouTube video {code}", "tt": "TikTok video {code}",
           "file": "videos/{code} fayli", "demo": " Demo: hech narsa yuborilmaydi."},
}


class VideoError(RuntimeError):
    pass


class NotOurs(VideoError):
    """The post is not one of the company's own (or no account of the company is connected): Meta gives no file."""


def _t(key: str, **kw: Any) -> str:
    lang = os.environ.get("COMPANY_LANGUAGE", "en")
    return TEXT.get(lang if lang in TEXT else "en", TEXT["en"])[key].format(**kw)


def _number(key: str, default: float) -> float:
    try:
        return float(os.environ.get(key) or default)
    except ValueError:
        return default


def _model() -> str:
    return (os.environ.get("GEMINI_VIDEO_MODEL") or MODEL).strip()


def _cost(prompt_tokens: int, output_tokens: int) -> float:
    return round(prompt_tokens * _number("GEMINI_VIDEO_PRICE_IN", PRICE_IN) / 1e6
                 + output_tokens * _number("GEMINI_VIDEO_PRICE_OUT", PRICE_OUT) / 1e6, 4)


def _estimate() -> float:
    seconds = min(ESTIMATE_SECONDS, _number("GEMINI_VIDEO_MAX_SECONDS", 600))
    return max(_cost(int(seconds * TOKENS_PER_SECOND) + 2000, 4000), 0.01)


# ------------------------------------------------------------------ the source

def source_of(source: str) -> Tuple[str, str]:
    """("youtube", its id) | ("instagram", a shortcode or "id:<media id>") | ("tiktok", its link) | ("file", its name).
    VideoError for anything else (another site, a path outside videos/)."""
    s = str(source or "").strip()
    if not s:
        raise VideoError("a source is needed: our Instagram post or reel link, its media id, a YouTube link, a file "
                         "name from videos/ or a picture or video sent in the chat (its file name)")
    if re.search(r"(youtube\.com|youtu\.be)/", s, re.I):
        found = YOUTUBE_ID.search(s)
        if not found:
            raise VideoError("that YouTube link has no video id (a playlist or a channel is not one video)")
        return "youtube", found.group(1)
    found = INSTAGRAM_CODE.search(s)
    if found:
        return "instagram", found.group(1)
    if re.fullmatch(r"\d{8,30}", s):
        return "instagram", f"id:{s}"
    if TIKTOK.match(s):
        return "tiktok", s.split("?")[0]
    if re.match(r"https?://", s, re.I):
        raise VideoError("only Instagram posts and reels, YouTube and TikTok links or files in the company's videos/ "
                         "folder can be watched: other sites are never downloaded")
    s = re.sub(r"^\.?/?(videos|video/inbox|video/out)/", "", s.replace("\\", "/"))     # "videos/x.mp4" is the name x.mp4
    name = Path(s).name
    if name != s or name.startswith(".") or Path(name).suffix.lower() not in VIDEO_SUFFIXES + IMAGE_SUFFIXES:
        raise VideoError(f"«{s}» is not a video or picture file name in videos/ or sent in the chat "
                         f"({', '.join(VIDEO_SUFFIXES + IMAGE_SUFFIXES)})")
    return "file", name


FILE_FOLDERS = ("videos", "video/inbox", "video/out")    # a video sent in a chat (for an ad or a post; for the studio: its
                                                         # inbox, until 2026-11-30 not read here) and a finished one


def _company_file(name: str) -> Path:
    """The file of that name in the company's videos/, else among what people sent in a chat (video/inbox) or the studio
    finished (video/out): never a path outside those folders."""
    base = Path(os.environ.get("COMPANY_DIR") or ".")
    for sub in FILE_FOLDERS:
        folder = (base / sub).resolve()
        path = (folder / name).resolve()
        if path.parent == folder and path.is_file():
            if path.stat().st_size > MAX_BYTES:
                raise VideoError("the file is larger than 300 MB")
            return path
    raise VideoError(f"there is no {name} in the company's videos/ or among the files sent in a chat")


def _accounts() -> List[Dict[str, str]]:
    """The company's own Instagram accounts: META_BRANDS' brands, else META_IG_USER_ID (no id or token: left out)."""
    raw = (os.environ.get("META_BRANDS") or "").strip()
    try:
        brands = json.loads(raw) if raw else {}
    except ValueError:
        brands = {}
    out = []
    if isinstance(brands, dict) and brands:
        for key, b in brands.items():
            if isinstance(b, dict):
                out.append({"brand": str(b.get("name") or key), "id": str(b.get("ig_user_id") or ""),
                            "token": os.environ.get(str(b.get("ig_token") or "META_SYSTEM_USER_TOKEN"), ""),
                            # a brand is named by its key, name or Instagram username, as the instagram connector takes it
                            "names": {_plain(key), _plain(b.get("name")), _plain(b.get("instagram"))} - {""}})
    else:
        out.append({"brand": "", "id": os.environ.get("META_IG_USER_ID", ""),
                    "token": os.environ.get("META_SYSTEM_USER_TOKEN", ""), "names": set()})
    return [a for a in out if a["id"] and a["token"]]


def _plain(text: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _graph(token: str, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    host = "graph.instagram.com" if token.startswith("IG") else "graph.facebook.com"
    version = os.environ.get("META_API_VERSION", "v25.0")
    try:
        with httpx.Client(timeout=30) as c:
            resp = c.get(f"https://{host}/{version}/{path}", params={**(params or {}), "access_token": token})
        data = resp.json() if resp.content else {}
    except (httpx.HTTPError, ValueError) as exc:
        raise VideoError(f"Instagram could not be reached ({type(exc).__name__})") from None
    if resp.status_code >= 400 or (isinstance(data, dict) and data.get("error")):
        message = str(((data or {}).get("error") or {}).get("message") or f"HTTP {resp.status_code}")
        raise VideoError(f"Instagram refused: {message.replace(token, '…')[:200]}")
    return data


MEDIA_FIELDS = "id,media_type,media_product_type,media_url,permalink,caption,timestamp"


def _our_media(code: str, brand: str = "") -> Dict[str, Any]:
    """Our own post by its shortcode or media id, with a video's media_url (a carousel: its first video)."""
    every = _accounts()
    accounts = [a for a in every if not brand or not a["names"] or _plain(brand) in a["names"]]
    if every and not accounts:
        raise NotOurs(f"no brand «{brand}» here: the brands are {', '.join(a['brand'] for a in every)}")
    if not accounts:
        raise NotOurs("no Instagram account of the company is connected (META_BRANDS or META_IG_USER_ID with "
                      "META_SYSTEM_USER_TOKEN)")
    for account in accounts:
        if code.startswith("id:"):
            try:
                return {**_graph(account["token"], code[3:], {"fields": MEDIA_FIELDS}), "_token": account["token"]}
            except VideoError:
                continue
        after, pages = None, 0
        while pages < 6:                                  # the last 300 posts of each account
            page = _graph(account["token"], f"{account['id']}/media",
                          {"fields": MEDIA_FIELDS, "limit": 50, **({"after": after} if after else {})})
            pages += 1
            for item in page.get("data") or []:
                if f"/{code}/" in str(item.get("permalink") or "") + "/":
                    return {**item, "_token": account["token"]}
            after = ((page.get("paging") or {}).get("cursors") or {}).get("after")
            if not after or not (page.get("paging") or {}).get("next"):
                break
    raise NotOurs("this post is not one of the company's own Instagram posts (or is older than its last 300): "
                  "another account's video is not given by Meta's API, so it cannot be watched (the company may "
                  "switch on VIDEO_YTDLP to download public videos with yt-dlp)")


def _video_url(item: Dict[str, Any]) -> str:
    kind = str(item.get("media_type") or "")
    if kind == "CAROUSEL_ALBUM":
        children = _graph(item["_token"], f"{item['id']}/children", {"fields": "id,media_type,media_url"})
        item = next((c for c in children.get("data") or [] if c.get("media_type") == "VIDEO"), {})
        kind = "VIDEO" if item else "IMAGE"
    if kind != "VIDEO":
        raise VideoError("this post is a picture, not a video")
    if not item.get("media_url"):
        raise VideoError("Meta gives no file for this video (it may hold licensed music): it cannot be watched")
    return str(item["media_url"])


def _download(url: str, folder: str) -> Path:
    path = Path(folder) / "video.mp4"
    size = 0
    try:
        with httpx.Client(timeout=120, follow_redirects=True) as c, c.stream("GET", url) as resp:
            if resp.status_code >= 400:
                raise VideoError(f"the video file could not be fetched (HTTP {resp.status_code})")
            with open(path, "wb") as out:
                for chunk in resp.iter_bytes():
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise VideoError("the video is larger than 300 MB")
                    out.write(chunk)
    except httpx.HTTPError as exc:
        raise VideoError(f"the video file could not be fetched ({type(exc).__name__})") from None
    return path


def ytdlp_on() -> bool:
    return str(os.environ.get("VIDEO_YTDLP") or "").strip().lower() in ("1", "on", "true", "yes")


def _cookies() -> Optional[Path]:
    """The company's own cookies file for yt-dlp (VIDEO_YTDLP_COOKIES, a name inside the company's folder), or None."""
    name = str(os.environ.get("VIDEO_YTDLP_COOKIES") or "").strip()
    if not name:
        return None
    folder = Path(os.environ.get("COMPANY_DIR") or ".").resolve()
    path = (folder / name).resolve()
    if folder not in path.parents or not path.is_file():
        raise VideoError("VIDEO_YTDLP_COOKIES must name a cookies file inside the company's folder")
    return path


def _ytdlp_error(message: str) -> VideoError:
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(message or ""))
    low = text.lower()
    if "no video formats" in low:
        return VideoError("this post has no video (pictures only)")
    if any(w in low for w in ("login", "log in", "cookies", "rate-limit", "rate limit", "not available", "private")):
        return VideoError("Instagram did not give this video without a signed-in session (or it is private): the "
                          "company may put its own cookies file in its folder and name it in VIDEO_YTDLP_COOKIES")
    if "file is larger" in low or "max_filesize" in low:
        return VideoError("the video is larger than 300 MB")
    return VideoError(f"yt-dlp could not download the video: {text.strip()[:200]}")


def ytdlp_fetch(url: str, folder: str) -> Tuple[Path, Dict[str, Any]]:
    """One public video downloaded with yt-dlp into `folder` (the Python module, else the yt-dlp command): its path and
    what yt-dlp said of it (title, duration, uploader)."""
    max_s = _number("GEMINI_VIDEO_MAX_SECONDS", 600)
    cookies = _cookies()
    target = str(Path(folder) / "clip.%(ext)s")
    try:
        import yt_dlp  # type: ignore[import-not-found]
    except ImportError:
        yt_dlp = None
    if yt_dlp is not None:
        opts: Dict[str, Any] = {
            "outtmpl": target, "format": "best[ext=mp4]/best", "noplaylist": True, "quiet": True, "no_warnings": True,
            "noprogress": True, "socket_timeout": 30, "retries": 2, "max_filesize": MAX_BYTES, "cachedir": False,
            "match_filter": yt_dlp.utils.match_filter_func(f"duration <=? {int(max_s)}")}
        if cookies:
            opts["cookiefile"] = str(cookies)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True) or {}
        except Exception as exc:  # noqa: BLE001 — yt-dlp's own errors, told as a sentence
            raise _ytdlp_error(str(exc)) from None
    else:
        command = shutil.which("yt-dlp")
        if not command:
            raise VideoError("yt-dlp is not installed on the server (pip install yt-dlp)")
        args = [command, "--no-playlist", "--quiet", "--no-warnings", "--no-progress", "--no-cache-dir",
                "--socket-timeout", "30", "--retries", "2", "--max-filesize", str(MAX_BYTES), "-f", "best[ext=mp4]/best",
                "--match-filter", f"duration <=? {int(max_s)}", "--print-json", "-o", target]
        if cookies:
            args += ["--cookies", str(cookies)]
        try:
            proc = subprocess.run(args + ["--", url], capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.SubprocessError) as exc:
            raise VideoError(f"yt-dlp could not run ({type(exc).__name__})") from None
        if proc.returncode != 0:
            raise _ytdlp_error(proc.stderr or proc.stdout)
        try:
            info = json.loads((proc.stdout or "{}").strip().splitlines()[-1])
        except (ValueError, IndexError):
            info = {}
    files = sorted(p for p in Path(folder).glob("clip.*") if p.suffix.lower() in VIDEO_SUFFIXES)
    if not files:
        if info.get("duration") and float(info["duration"]) > max_s:
            raise VideoError(f"the video is {float(info['duration']):.0f} s long, above the limit of {max_s:.0f} s "
                             "(GEMINI_VIDEO_MAX_SECONDS)")
        raise VideoError("yt-dlp gave no video file (the post may hold only pictures)")
    return files[0], {"title": info.get("title") or info.get("description"), "duration": info.get("duration"),
                      "uploader": info.get("uploader") or info.get("channel")}


def _seconds(path: Path) -> Optional[float]:
    try:
        proc = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                              capture_output=True, text=True, timeout=60)
        return round(float(json.loads(proc.stdout or "{}").get("format", {}).get("duration") or 0), 1) or None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


# ------------------------------------------------------------------ Gemini

def _request(method: str, url: str, **kw: Any) -> httpx.Response:
    key = os.environ.get("GEMINI_API_KEY", "")
    headers = {"x-goog-api-key": key, **kw.pop("headers", {})}
    try:
        with httpx.Client(timeout=kw.pop("timeout", 600)) as c:
            resp = c.request(method, url, headers=headers, **kw)
    except httpx.HTTPError as exc:
        raise VideoError(f"Gemini could not be reached ({type(exc).__name__})") from None
    if resp.status_code in (401, 403):
        raise VideoError("the Gemini API key was refused (GEMINI_API_KEY)")
    if resp.status_code == 429:
        raise VideoError("Gemini's rate limit is reached: try again a little later")
    if resp.status_code >= 400:
        try:
            message = resp.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            message = resp.text[:200]
        raise VideoError(f"Gemini refused ({resp.status_code}): {str(message).replace(key, '…')[:200]}")
    return resp


def _upload(path: Path, wait: float = 300) -> Dict[str, Any]:
    """The File API: a resumable upload, then waiting until the file is ACTIVE."""
    size = path.stat().st_size
    start = _request("POST", f"{API}/upload/v1beta/files", json={"file": {"display_name": "video"}}, headers={
        "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
        "X-Goog-Upload-Header-Content-Length": str(size), "X-Goog-Upload-Header-Content-Type": "video/mp4"})
    upload_url = start.headers.get("X-Goog-Upload-URL") or start.headers.get("x-goog-upload-url")
    if not upload_url:
        raise VideoError("Gemini gave no upload address")
    file = _request("POST", upload_url, content=path.read_bytes(), timeout=900, headers={
        "Content-Length": str(size), "X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize"}).json()["file"]
    deadline = time.time() + wait
    while file.get("state") == "PROCESSING" and time.time() < deadline:
        time.sleep(3)
        file = _request("GET", f"{API}/v1beta/{file['name']}").json()
    if file.get("state") != "ACTIVE":
        _delete(file.get("name"))
        raise VideoError(f"Gemini could not take the video (state: {file.get('state')})")
    return file


def _delete(name: Optional[str]) -> None:
    if name:
        try:
            _request("DELETE", f"{API}/v1beta/{name}", timeout=30)
        except VideoError:
            pass


S = {"type": "STRING"}
SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "title": S, "summary": S, "duration_s": {"type": "NUMBER"},
        "hook": {"type": "OBJECT", "properties": {"shown": S, "on_screen_text": S, "said": S, "why_stop": S},
                 "required": ["shown", "on_screen_text", "said", "why_stop"]},
        "scenes": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "start": S, "end": S, "shown": S, "on_screen_text": S, "said": S}, "required": ["start", "end", "shown"]}},
        "sound": {"type": "OBJECT", "properties": {"music": S, "voice": S, "mood": S}},
        "offer": S, "cta": S,
        "rhythm": {"type": "OBJECT", "properties": {"scenes": {"type": "INTEGER"}, "avg_scene_s": {"type": "NUMBER"},
                                                     "cuts_in_first_3s": {"type": "INTEGER"}}},
        "strengths": {"type": "ARRAY", "items": S}, "weaknesses": {"type": "ARRAY", "items": S},
        "borrow": {"type": "ARRAY", "items": S}, "answer": S,
    },
    "required": ["summary", "hook", "scenes", "strengths", "weaknesses", "borrow"],
}
LANGUAGES = {"uz": "Uzbek (Latin script)", "ru": "Russian", "en": "English"}


def _prompt(question: str) -> Tuple[str, str]:
    lang = LANGUAGES.get(os.environ.get("COMPANY_LANGUAGE", "uz"), "Uzbek (Latin script)")
    system = (f"You are a short-video analyst for a marketing team. Answer in {lang}, whatever language the video is "
              "in; keep on-screen text and quotes as they are. Describe only what is really seen and heard: never guess a "
              "price, a product name or a word you cannot read or hear — write that it is unreadable.")
    task = ("Watch the whole video. Give: a two-sentence summary; the hook — the first 3 seconds: what is shown, the "
            "on-screen text, what is said, and why a scroller would stop (or would not); every scene in order with "
            "start and end (M:SS), what is shown, the on-screen text and what is said; the sound (music, voice, mood); "
            "the offer shown (price, gift, delivery…) with its second; the call to action with its second; the editing "
            "rhythm (number of scenes, average scene length in seconds, cuts in the first 3 seconds); the strengths, the "
            "weaknesses, and 2-3 techniques (not the content) another brand could borrow; the video's length in seconds.")
    if question:
        task += f" Then answer this question about it in `answer`: {question}"
    return system, task


# ------------------------------------------------------------------ Gemini through OpenRouter

def _backend() -> Optional[str]:
    """Who watches for study_video: Gemini itself with GEMINI_API_KEY (its File API takes long videos), else the same
    Gemini through OpenRouter with the company's OPENROUTER_API_KEY (the key voice messages already use), else nobody."""
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    if os.environ.get("OPENROUTER_API_KEY"):
        return "openrouter"
    return None


def _router_model() -> str:
    """OPENROUTER_VIDEO_MODEL, else GEMINI_VIDEO_MODEL under OpenRouter's name for it (google/…): one that takes video."""
    named = (os.environ.get("OPENROUTER_VIDEO_MODEL") or "").strip()
    if named:
        return named
    model = _model()
    return model if "/" in model else f"google/{model}"


def _json_schema(schema: Any) -> Any:
    """Gemini's response schema (types in capitals) as the JSON Schema OpenRouter takes."""
    if isinstance(schema, dict):
        return {k: (v.lower() if k == "type" and isinstance(v, str) else _json_schema(v)) for k, v in schema.items()}
    if isinstance(schema, list):
        return [_json_schema(x) for x in schema]
    return schema


def _inline(path: Path, folder: str) -> Path:
    """The video as it goes inline to OpenRouter (base64 in the request): as it is within OPENROUTER_VIDEO_MAX_MB, else
    made smaller here with ffmpeg — at most 480 lines, 10 frames a second (Gemini looks at one), the bitrate the size
    allows, the sound in mono — so nothing it would see or hear is lost."""
    limit = _number("OPENROUTER_VIDEO_MAX_MB", OPENROUTER_MAX_MB) * 1024 * 1024
    if path.stat().st_size <= limit and path.suffix.lower() in (".mp4", ".m4v"):
        return path                                   # another container (.mov, .webm, .mkv) is made an mp4 below
    seconds = _seconds(path) or float(ESTIMATE_SECONDS)
    kbps = min(int(limit * 8 * 0.85 / seconds / 1000) - 48, 2500)
    if kbps < 80:
        raise VideoError(f"the video is too long to send through OpenRouter ({seconds:.0f} s): watch_video watches it "
                         "here (or a part of it), or GEMINI_API_KEY lets Gemini take it whole")
    out = Path(folder) / "inline.mp4"
    try:
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vf", "scale=-2:'trunc(min(480,ih)/2)*2'", "-r", "10",
             "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{kbps}k", "-maxrate", f"{kbps}k",
             "-bufsize", f"{2 * kbps}k", "-c:a", "aac", "-ac", "1", "-b:a", "48k", "-movflags", "+faststart", str(out)],
            capture_output=True, timeout=600)
    except (OSError, subprocess.SubprocessError):
        raise VideoError("the video could not be made smaller to send (ffmpeg)") from None
    if proc.returncode or not out.is_file() or out.stat().st_size > limit:
        raise VideoError("the video could not be made small enough to send through OpenRouter: watch_video watches it "
                         "here")
    return out


def _router(url: str, question: str, model: str) -> Tuple[Dict[str, Any], float]:
    """Gemini through OpenRouter's chat completions: the video as a `video_url` part (a base64 data URL, or a YouTube
    link as it is), the answer in the same JSON shape as Gemini's own; the cost as OpenRouter reports it."""
    key = os.environ.get("OPENROUTER_API_KEY", "")
    system, task = _prompt(question)
    body = {"model": model, "max_tokens": 8000, "usage": {"include": True},
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "video_study", "strict": False, "schema": _json_schema(SCHEMA)}},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": [{"type": "video_url", "video_url": {"url": url}},
                                                      {"type": "text", "text": task}]}]}
    try:
        with httpx.Client(timeout=600) as c:
            resp = c.post(OPENROUTER, headers={"Authorization": f"Bearer {key}", "X-Title": "Agent Company"}, json=body)
    except httpx.HTTPError as exc:
        raise VideoError(f"OpenRouter could not be reached ({type(exc).__name__})") from None
    if resp.status_code in (401, 403):
        raise VideoError("the OpenRouter key was refused (OPENROUTER_API_KEY)")
    if resp.status_code == 402:
        raise VideoError("OpenRouter's balance has run out: the company tops it up at openrouter.ai → Credits")
    if resp.status_code == 413:
        raise VideoError("the video is too large for OpenRouter: watch_video watches it here")
    if resp.status_code == 429:
        raise VideoError("OpenRouter's rate limit is reached: try again a little later")
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code >= 400 or data.get("error"):
        error = data.get("error")
        message = (error.get("message") if isinstance(error, dict) else error) or resp.text[:200]
        raise VideoError(f"OpenRouter refused ({resp.status_code}): {str(message).replace(key, '…')[:200]}")
    choice = (data.get("choices") or [{}])[0]
    text = str((choice.get("message") or {}).get("content") or "").strip()
    if not text:
        raise VideoError(f"Gemini gave no analysis ({choice.get('finish_reason') or 'an empty answer'})")
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        found = json.loads(text)
    except ValueError:
        raise VideoError("Gemini's analysis could not be read") from None
    if not isinstance(found, dict):
        raise VideoError("Gemini's analysis could not be read")
    usage = data.get("usage") or {}
    if usage.get("cost") is not None:
        cost = float(usage["cost"])
    else:
        cost = _cost(int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0))
    return found, round(cost, 4)


# ------------------------------------------------------------------ Gemini's own API: the analysis

def _analyse(part: Dict[str, Any], question: str) -> Tuple[Dict[str, Any], float]:
    system, task = _prompt(question)
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [part, {"text": task}]}],
            "generationConfig": {"responseMimeType": "application/json", "responseSchema": SCHEMA}}
    data = _request("POST", f"{API}/v1beta/models/{_model()}:generateContent", json=body).json()
    candidates = data.get("candidates") or []
    text = "".join(p.get("text", "") for c in candidates[:1] for p in (c.get("content") or {}).get("parts") or [])
    if not text:
        reason = (candidates[0].get("finishReason") if candidates else None) or \
                 (data.get("promptFeedback") or {}).get("blockReason") or "an empty answer"
        raise VideoError(f"Gemini gave no analysis ({reason})")
    try:
        found = json.loads(text)
    except ValueError:
        raise VideoError("Gemini's analysis could not be read") from None
    usage = data.get("usageMetadata") or {}
    out_tokens = int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
    return found, _cost(int(usage.get("promptTokenCount") or 0), out_tokens)


def _shape(found: Dict[str, Any], kind: str, link: Optional[str], seconds: Optional[float], cost: float,
           model: Optional[str] = None) -> Dict[str, Any]:
    def text(v: Any) -> str:
        return str(v or "").strip()
    hook = found.get("hook") or {}
    rhythm = found.get("rhythm") or {}
    return {
        "ok": True, "source": kind, "title": text(found.get("title")) or None, "link": link,
        "duration_s": seconds or (float(found["duration_s"]) if found.get("duration_s") else None),
        "summary": text(found.get("summary")),
        "hook": {k: text(hook.get(k)) for k in ("shown", "on_screen_text", "said", "why_stop")},
        "scenes": [{"start": text(s.get("start")), "end": text(s.get("end")), "shown": text(s.get("shown")),
                    "on_screen_text": text(s.get("on_screen_text")), "said": text(s.get("said"))}
                   for s in found.get("scenes") or [] if isinstance(s, dict)][:60],
        "sound": {k: text((found.get("sound") or {}).get(k)) for k in ("music", "voice", "mood")} if found.get("sound") else None,
        "offer": text(found.get("offer")) or None, "cta": text(found.get("cta")) or None,
        "rhythm": {"scenes": rhythm.get("scenes"), "avg_scene_s": rhythm.get("avg_scene_s"),
                   "cuts_in_first_3s": rhythm.get("cuts_in_first_3s")} if rhythm else None,
        "strengths": [text(x) for x in found.get("strengths") or [] if text(x)][:8],
        "weaknesses": [text(x) for x in found.get("weaknesses") or [] if text(x)][:8],
        "borrow": [text(x) for x in found.get("borrow") or [] if text(x)][:6],
        "answer": text(found.get("answer")) or None,
        "model": model or _model(), "cost": cost, "unit": "USD",
    }


# ------------------------------------------------------------------ the tool

def study_video(source: str, question: Optional[str] = None, brand: Optional[str] = None,
                dry_run: bool = False) -> Dict[str, Any]:
    """Gemini watches it. With dry_run it only checks the source and gives the estimate (what the engine checks
    against the budget)."""
    try:
        kind, code = source_of(source)
    except VideoError as exc:
        return {"error": str(exc)}
    if kind == "tiktok":
        return {"error": "Gemini does not open TikTok links: watch_video downloads it here (where the company switched "
                         "downloads on)"}
    what = _t({"instagram": "ig", "youtube": "yt", "file": "file"}[kind], code=code.removeprefix("id:"))
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("preview", what=what, model="demo", usd=0.0) + _t("demo"), "cost": 0.0,
                    "unit": "USD"}
        from agentco import contracts
        out = contracts.demo("video", "study_video")          # the link asked for, so the demo is read as that video's
        out.update(source=kind, link=str(source) if re.match(r"https?://", str(source)) else None,
                   summary=f"(demo, not this video's real content) {out['summary']}",
                   answer=f"(demo) {question}" if question else None)
        return out
    backend = _backend()
    if not backend:
        return {"error": "Gemini is not connected: neither GEMINI_API_KEY nor OPENROUTER_API_KEY is in .env "
                         "(Connections page); watch_video watches it here without either"}
    model = _model() if backend == "gemini" else _router_model()
    named = model if backend == "gemini" else f"{model}, OpenRouter"
    from agentco.runtime.clock import company_date
    today = company_date().isoformat()            # the company's day, not the server's
    limit = int(_number("GEMINI_VIDEO_DAILY_LIMIT", 50))
    if _used.get(today, 0) >= limit:
        return {"error": f"today's limit of {limit} videos is reached (GEMINI_VIDEO_DAILY_LIMIT): try tomorrow"}
    usd = _estimate()
    if dry_run:
        return {"ok": True, "preview": _t("preview", what=what, model=named, usd=usd), "cost": usd, "unit": "USD"}
    uploaded = None
    try:
        with tempfile.TemporaryDirectory(prefix="agentco-video-") as folder:
            link, seconds, via, account, url = None, None, None, None, ""
            if kind == "youtube":
                link = f"https://www.youtube.com/watch?v={code}"
                part = {"fileData": {"fileUri": link, "mimeType": "video/*"}}
                url = link                                    # OpenRouter gives it to a Gemini that opens YouTube
            else:
                if kind == "instagram":
                    try:
                        item = _our_media(code, brand or "")
                        link = item.get("permalink")
                        path = _download(_video_url(item), folder)
                    except NotOurs:
                        if not ytdlp_on() or code.startswith("id:"):
                            raise
                        link = f"https://www.instagram.com/p/{code}/"
                        path, meta = ytdlp_fetch(link, folder)
                        via, account = "yt-dlp", meta.get("uploader")
                else:
                    path = _company_file(code)
                seconds = _seconds(path)
                if seconds and seconds > _number("GEMINI_VIDEO_MAX_SECONDS", 600):
                    return {"error": f"the video is {seconds:.0f} s long, above the limit of "
                                     f"{_number('GEMINI_VIDEO_MAX_SECONDS', 600):.0f} s (GEMINI_VIDEO_MAX_SECONDS)"}
                if backend == "gemini":
                    uploaded = _upload(path)
                    part = {"fileData": {"fileUri": uploaded["uri"], "mimeType": uploaded.get("mimeType") or "video/mp4"}}
                else:
                    url = "data:video/mp4;base64," + base64.b64encode(_inline(path, folder).read_bytes()).decode("ascii")
            if backend == "gemini":
                found, cost = _analyse(part, str(question or "").strip())
            else:
                found, cost = _router(url, str(question or "").strip(), model)
                url = ""
    except VideoError as exc:
        return {"error": str(exc)}
    finally:
        if uploaded:
            _delete(uploaded.get("name"))
    _used[today] = _used.get(today, 0) + 1
    out = _shape(found, kind, link, seconds, cost, named)
    if via:                                      # another account's public video, downloaded with yt-dlp
        out.update(via=via, account=str(account)[:100] if account else None)
    return out


# ------------------------------------------------------------------ watch_video: the agent's own eyes

def _sibling(name: str) -> Any:
    """One of this connector's modules (connectors are loaded by path, not as packages)."""
    spec = importlib.util.spec_from_file_location(f"{__name__}_{name}", Path(__file__).with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


watch = _sibling("watch")
deep = _sibling("deep")
sound = _sibling("sound")
deep.sound, watch.deep = sound, deep


_own_cache: Optional[Path] = None           # this process's own cache, when the user's could not be used


def _usable(root: Path) -> bool:
    """A folder this process made for itself: ours, private, and one we may write in."""
    try:
        info = root.lstat()
    except OSError:
        return False
    if not root.is_dir() or root.is_symlink():
        return False
    if hasattr(os, "getuid") and (info.st_uid != os.getuid() or info.st_mode & 0o077):
        return False
    return os.access(root, os.W_OK | os.X_OK)


def _cache_root() -> Path:
    """A private folder for downloads, emptied of anything older than CACHE_HOURS. One per user of this server
    (agentco-video-cache-<uid>): a folder another user made in the shared temp folder (`agentco read` or `ask` run as
    root, an older runtime under another user) is never written into, so the runtime never meets "permission denied"
    there. When even ours cannot be made or is not ours, a folder of this process's own (mkdtemp) is used instead: a
    video is still watched with the permissions the server already gives, no setting asked of anyone."""
    global _own_cache
    base = Path(tempfile.gettempdir())
    root = base / (f"agentco-video-cache-{os.getuid()}" if hasattr(os, "getuid") else "agentco-video-cache")
    try:
        root.mkdir(mode=0o700, exist_ok=True)
    except OSError:
        pass
    if not _usable(root):
        if _own_cache is None or not _usable(_own_cache):
            _own_cache = Path(tempfile.mkdtemp(prefix="agentco-video-cache-"))
        root = _own_cache
    try:
        for old in root.iterdir():
            if old.is_dir() and time.time() - old.stat().st_mtime > CACHE_HOURS * 3600:
                shutil.rmtree(old, ignore_errors=True)
    except OSError:
        pass
    return root


def _fetch(url: str, path: Path, limit: int = MAX_BYTES) -> Path:
    """A direct file (Meta's CDN, a picture yt-dlp names) saved to `path`."""
    size = 0
    try:
        with httpx.Client(timeout=120, follow_redirects=True) as c, c.stream("GET", url) as resp:
            if resp.status_code >= 400:
                raise VideoError(f"the file could not be fetched (HTTP {resp.status_code})")
            with open(path, "wb") as out:
                for chunk in resp.iter_bytes():
                    size += len(chunk)
                    if size > limit:
                        raise VideoError("the file is larger than 300 MB")
                    out.write(chunk)
    except httpx.HTTPError as exc:
        raise VideoError(f"the file could not be fetched ({type(exc).__name__})") from None
    return path


def _our_slides(item: Dict[str, Any], folder: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Our own post through Meta's API: a video, a picture, or a carousel slide by slide."""
    kind = str(item.get("media_type") or "")
    parts = [item]
    if kind == "CAROUSEL_ALBUM":
        parts = (_graph(item["_token"], f"{item['id']}/children", {"fields": "id,media_type,media_url"}).get("data")
                 or [])[:MAX_SLIDES]
    slides, videos = [], 0
    for n, part in enumerate(parts, 1):
        url = part.get("media_url")
        if part.get("media_type") == "VIDEO":
            if not url:
                slides.append({"type": "video", "path": None, "note": "Meta gives no file for it (licensed music?)"})
            elif videos >= MAX_SLIDE_VIDEOS:
                slides.append({"type": "video", "path": None, "note": "not watched: too many videos in the carousel"})
            else:
                videos += 1
                slides.append({"type": "video", "path": _fetch(url, folder / f"slide_{n:02d}.mp4")})
        elif url:
            slides.append({"type": "image", "path": _fetch(url, folder / f"slide_{n:02d}.jpg", 20 * 1024 * 1024)})
    product = str(item.get("media_product_type") or "")
    meta = {"kind": "carousel" if kind == "CAROUSEL_ALBUM" else "reel" if product == "REELS" else
            "video" if kind == "VIDEO" else "photo",
            "caption": str(item.get("caption") or "")[:1500] or None, "posted": item.get("timestamp"),
            "url": item.get("permalink")}
    return slides, {k: v for k, v in meta.items() if v}


def ytdlp_slides(url: str, folder: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Another account's post (or a YouTube / TikTok video) through yt-dlp, the way the marketolog team's sources did:
    the post's information first (a carousel's slides, a photo post's picture: no video is not an error), then each
    video slide downloaded on its own (up to 720p, MAX_SLIDE_VIDEOS of them), each picture fetched."""
    try:
        import yt_dlp  # type: ignore[import-not-found]
    except ImportError:
        raise VideoError("yt-dlp is not installed on the server (pip install yt-dlp)") from None
    max_s = _number("VIDEO_MAX_SECONDS", WATCH_MAX_SECONDS)
    base: Dict[str, Any] = {"quiet": True, "no_warnings": True, "noprogress": True, "socket_timeout": 30, "retries": 2,
                            "cachedir": False, "ignore_no_formats_error": True}
    cookies = _cookies()
    if cookies:
        base["cookiefile"] = str(cookies)
    try:
        with yt_dlp.YoutubeDL({**base, "noplaylist": False, "playlistend": MAX_SLIDES}) as ydl:
            info = ydl.extract_info(url, download=False) or {}
    except Exception as exc:  # noqa: BLE001 — yt-dlp's own errors, told as a sentence
        raise _ytdlp_error(str(exc)) from None
    entries = [e for e in info.get("entries") or [] if isinstance(e, dict)] or [info]
    slides: List[Dict[str, Any]] = []
    videos = 0
    for n, entry in enumerate(entries[:MAX_SLIDES], 1):
        picture = entry.get("thumbnail") or ((entry.get("thumbnails") or [{}])[-1] or {}).get("url")
        if entry.get("formats"):
            if entry.get("duration") and float(entry["duration"]) > max_s:
                slides.append({"type": "video", "path": None, "note": f"longer than {max_s:.0f} s (VIDEO_MAX_SECONDS)"})
                continue
            if videos >= MAX_SLIDE_VIDEOS:
                slides.append({"type": "video", "path": None, "note": "not watched: too many videos in the carousel"})
                continue
            videos += 1
            opts = {**base, "outtmpl": str(folder / f"slide_{n:02d}.%(ext)s"), "format": "bv*+ba/b",
                    "format_sort": ["res:720"], "merge_output_format": "mp4", "max_filesize": MAX_BYTES}
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ydl.process_ie_result(dict(entry), download=True)
            except Exception as exc:  # noqa: BLE001
                raise _ytdlp_error(str(exc)) from None
            found = sorted(f for f in folder.glob(f"slide_{n:02d}.*") if f.suffix.lower() in VIDEO_SUFFIXES)
            slides.append({"type": "video", "path": found[0]} if found else
                          {"type": "video", "path": None, "note": "not downloaded (larger than 300 MB?)"})
        elif picture:
            slides.append({"type": "image", "path": _fetch(picture, folder / f"slide_{n:02d}.jpg", 20 * 1024 * 1024)})
    if not slides or all(s["path"] is None for s in slides):
        note = next((s.get("note") for s in slides if s.get("note")), None)
        raise VideoError(f"nothing could be watched in this post ({note})" if note else
                         "yt-dlp found neither a video nor a picture in this post")
    kind = "carousel" if len(entries) > 1 else "reel" if "/reel" in url else \
        "video" if any(s["type"] == "video" for s in slides) else "photo"
    meta = {"kind": kind, "account": info.get("uploader") or info.get("channel"), "title": info.get("title"),
            "caption": str(info.get("description") or "")[:1500] or None, "views": info.get("view_count"),
            "likes": info.get("like_count"), "comments": info.get("comment_count"), "posted": info.get("upload_date"),
            "slides_total": info.get("playlist_count") or len(entries), "url": info.get("webpage_url") or url}
    return slides, {k: v for k, v in meta.items() if v not in (None, "")}


def _slides(kind: str, code: str, brand: str) -> Tuple[List[Dict[str, Any]], Dict[str, Any], str, Optional[str]]:
    """(slides, metadata, via, link): a file as it is; a download from the cache or fetched now."""
    if kind == "file":
        path = _company_file(code)
        if path.suffix.lower() in IMAGE_SUFFIXES:          # a picture or a screenshot someone sent: as it is
            return [{"type": "image", "path": path}], {"kind": "picture"}, "file", None
        return [{"type": "video", "path": path}], {"kind": "file"}, "file", None
    key = hashlib.sha1(f"{kind}:{code}:{brand}".encode()).hexdigest()[:16]
    entry = _cache_root() / key
    saved = entry / "media.json"
    if saved.is_file():
        data = json.loads(saved.read_text(encoding="utf-8"))
        slides = [{**s, "path": entry / s["path"] if s.get("path") else None} for s in data["slides"]]
        if all(s["path"] is None or s["path"].is_file() for s in slides):
            return slides, data["meta"], data["via"], data.get("link")
    shutil.rmtree(entry, ignore_errors=True)
    entry.mkdir(mode=0o700)
    try:
        if kind == "instagram":
            try:
                item = _our_media(code, brand)
                slides, meta = _our_slides(item, entry)
                via, link = "meta-api", item.get("permalink")
            except NotOurs:
                if not ytdlp_on() or code.startswith("id:"):
                    raise
                link = f"https://www.instagram.com/p/{code}/"
                slides, meta = ytdlp_slides(link, entry)
                via = "yt-dlp"
        else:                                             # YouTube, TikTok: downloads only where switched on
            link = f"https://www.youtube.com/watch?v={code}" if kind == "youtube" else code
            if not ytdlp_on():
                raise VideoError("downloading YouTube and TikTok videos is off for this company (VIDEO_YTDLP)"
                                 + (": study_video lets Gemini watch a YouTube link instead" if kind == "youtube" else ""))
            try:
                slides, meta = ytdlp_slides(link, entry)
            except VideoError as exc:
                raise VideoError(f"{exc}" + ("; study_video lets Gemini watch the YouTube link instead"
                                             if kind == "youtube" else "")) from None
            via = "yt-dlp"
    except Exception:
        shutil.rmtree(entry, ignore_errors=True)
        raise
    saved.write_text(json.dumps({"slides": [{**s, "path": s["path"].name if s.get("path") else None} for s in slides],
                                 "meta": meta, "via": via, "link": link}, ensure_ascii=False, default=str),
                     encoding="utf-8")
    return slides, meta, via, link


def _load_speech(connector_id: str) -> Optional[Callable[..., Dict[str, Any]]]:
    """The `transcribe` of one of the platform's speech connectors, in real mode (its key is in the environment)."""
    path = Path(__file__).resolve().parent.parent / connector_id / "tools.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(f"{__name__}_speech_{connector_id}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    module.MODE = "real"
    return getattr(module, "transcribe", None)


def _transcriber() -> Tuple[Optional[Callable[..., Dict[str, Any]]], Optional[str]]:
    for key, connector_id in SPEECH:
        if os.environ.get(key):
            found = _load_speech(connector_id)
            if found:
                return found, connector_id
    return None, None


def _picture(path: Any, label: str) -> Dict[str, str]:
    data = Path(path).read_bytes()
    kind = "image/png" if str(path).lower().endswith(".png") else "image/webp" if str(path).lower().endswith(".webp") \
        else "image/jpeg"
    if len(data) > PICTURE_MAX_BYTES:                # a big photo someone sent: a smaller JPEG of it (the model's limit)
        data, kind = _smaller(data), "image/jpeg"
    return {"label": label, "media_type": kind, "data": base64.b64encode(data).decode("ascii")}


def _smaller(data: bytes) -> bytes:
    """A picture made smaller: at most PICTURE_MAX_SIDE on its longer side, JPEG."""
    import io

    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        im = im.convert("RGB")
        im.thumbnail((PICTURE_MAX_SIDE, PICTURE_MAX_SIDE))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=85)
    return out.getvalue()


def _sheet_labels(seen: Dict[str, Any], what: str) -> List[Tuple[str, str]]:
    """(path, label) of a watched video's pictures, the frames first: each sheet says which frames it holds."""
    out: List[Tuple[str, str]] = []
    frames = seen.get("frames") or []
    per = int(seen.get("_per_sheet") or 12)
    for i, path in enumerate(seen.get("contact_sheets") or []):
        chunk = frames[i * per:(i + 1) * per]
        span = f"#{chunk[0]['n']}–#{chunk[-1]['n']} ({chunk[0]['time']}–{chunk[-1]['time']})" if chunk else ""
        out.append((path, f"{what}frames {span}".strip()))
    analysis = seen.get("analysis") or {}
    for i, path in enumerate(analysis.get("shot_sheets") or []):
        out.append((path, f"{what}one frame of each shot, sheet {i + 1}"))
    if analysis.get("palette_strip"):
        out.append((analysis["palette_strip"], f"{what}colours by shot"))
    return out


def _clean(seen: Dict[str, Any]) -> Dict[str, Any]:
    """A watched video's answer without its files' paths (the pictures go apart) or its running cost."""
    out = {k: v for k, v in seen.items() if k != "contact_sheets" and not k.startswith("_")}
    if isinstance(out.get("analysis"), dict):
        out["analysis"] = {k: v for k, v in out["analysis"].items() if k not in ("shot_sheets", "palette_strip")}
    return out


NEXT_VIDEO = ("The pictures after this answer are the video: each contact sheet is a grid read left to right, top to "
              "bottom, every frame labelled '#n time'; in a whole video frames #1–4 are the first 3 seconds (the hook). "
              "With a deep breakdown there is also one frame of each shot (in order) and the colours by shot: read "
              "analysis.legend first, then shots, music_sync, loudness_hits and audio beside the pictures and the "
              "transcript. A long video comes as a map: find the parts that answer the task in its timeline and watch "
              "them again with start/end (up to 5 minutes) for the deep look; the download is kept for a few hours. "
              "Describe only what the pictures and the numbers show.")
NEXT_SLIDES = ("The pictures after this answer are the post's slides in order (slide 1 is the hook), and for a video "
               "slide its frames; read the video slides' transcripts and analysis beside them.")


def watch_video(source: str, start: Optional[str] = None, end: Optional[str] = None, frames: Optional[int] = None,
                fps: Optional[float] = None, analysis: Optional[str] = None, bucket_seconds: Optional[int] = None,
                transcribe: bool = True, brand: Optional[str] = None, dry_run: bool = False) -> Dict[str, Any]:
    """The agent watches the video itself. With dry_run it only checks the source and gives the estimate."""
    try:
        kind, code = source_of(source)
    except VideoError as exc:
        return {"error": str(exc)}
    what = _t({"instagram": "ig", "youtube": "yt", "tiktok": "tt", "file": "file"}[kind],
              code=code.removeprefix("id:") if kind != "tiktok" else code.rsplit("/", 1)[-1])
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("watch", what=what, speech="") + _t("demo"), "cost": 0.0, "unit": "USD"}
        from agentco import contracts
        out = contracts.demo("video", "watch_video")
        out.update(source=kind, link=str(source) if re.match(r"https?://", str(source)) else None)
        out["metadata"] = {**(out.get("metadata") or {}), "caption": "(demo, not this video's real content)"}
        return out
    transcriber, service = _transcriber() if transcribe is not False else (None, None)
    usd = 0.02 if transcriber else 0.0               # about two cents of speech for a reel
    if dry_run:
        speech = _t("speech", service=service, usd=usd) if transcriber else ""
        return {"ok": True, "preview": _t("watch", what=what, speech=speech), "cost": usd, "unit": "USD"}
    args = {"start": start, "end": end, "frames": frames, "fps": fps, "analysis": analysis,
            "bucket_seconds": bucket_seconds}
    language = os.environ.get("COMPANY_LANGUAGE") or None
    work = Path(tempfile.mkdtemp(prefix="agentco-watch-"))
    try:
        slides, meta, via, link = _slides(kind, code, str(brand or ""))
        result: Dict[str, Any] = {"ok": True, "source": kind, "via": via, "link": link, "kind": meta.get("kind"),
                                  "metadata": meta}
        pictures: List[Tuple[str, str]] = []
        cost = 0.0
        if len(slides) == 1 and slides[0]["type"] == "video":
            seen = watch.watch(slides[0]["path"], work, args, transcriber, language,
                               do_transcribe=transcribe is not False)
            pictures = _sheet_labels(seen, "")
            cost += float(seen.get("_cost") or 0)
            result.update(_clean(seen))
            result["next_step"] = NEXT_VIDEO
        else:                    # a carousel or a photo post: the slides first, then each video's frames, extras last
            out, extras = [], []
            images = [{"n": n, "path": str(s["path"])} for n, s in enumerate(slides, 1) if s["type"] == "image"]
            if len(images) > 6:                          # many pictures: six to a sheet, so the 8 pictures hold them
                for path, ns in watch.slide_sheets(images, work):
                    pictures.append((path, f"slides {ns[0]}–{ns[-1]} (pictures)" if len(ns) > 1 else f"slide {ns[0]}"))
            else:
                pictures += [(i["path"], f"slide {i['n']} (picture)") for i in images]
            for n, slide in enumerate(slides, 1):
                if slide["type"] == "image":
                    out.append({"n": n, "type": "image"})
                elif slide["path"] is None:
                    out.append({"n": n, "type": "video", "note": slide.get("note") or "not watched"})
                else:
                    seen = watch.watch(slide["path"], work, {k: args.get(k) for k in ("frames", "analysis", "bucket_seconds")},
                                       transcriber, language, prefix=f"slide_{n:02d}_",
                                       frames_default=watch.SLIDE_VIDEO_FRAMES, do_transcribe=transcribe is not False)
                    cost += float(seen.get("_cost") or 0)
                    labelled = _sheet_labels(seen, f"slide {n} (video): ")
                    pictures += [p for p in labelled if " frames " in f" {p[1]} "]
                    extras += [p for p in labelled if " frames " not in f" {p[1]} "]
                    out.append({"n": n, "type": "video", **_clean(seen)})
            result["slides"] = out
            if str(analysis or "auto").lower() != "basic" and images and meta.get("kind") != "picture":   # a sent picture: itself
                colors = deep.image_colors(images, work)
                if colors:
                    extras.append((colors.pop("palette_strip"), "colours by slide"))
                    result["image_colors"] = colors.get("per_slide")
            pictures += extras
            result["next_step"] = NEXT_SLIDES
        result["_images"] = [_picture(path, label) for path, label in pictures]
        result.update(cost=round(cost, 4), unit="USD")
        return result
    except (VideoError, ValueError) as exc:
        return {"error": str(exc)}
    except subprocess.TimeoutExpired:
        return {"error": "it took too long (the video is too large, or the network is slow)"}
    except OSError as exc:                       # the disk: full, or a folder this process may not write in
        return {"error": f"the video could not be saved on the server to watch it ({exc.strerror or type(exc).__name__}): "
                         "a problem of the server, not of the video — say so, never guess what is in it"}
    finally:
        shutil.rmtree(work, ignore_errors=True)


TOOLS = {"watch_video": watch_video, "study_video": study_video}


# The studio's questions in the same contract (docs/video.md) are the video-studio connector's work: this one only
# watches. A company that chose it keeps a plan that builds with the video editor and maker on, and they are told
# where to switch; in demo mode they get the contract's demo, like every system.
STUDIO_TOOLS = ("library", "get_cost", "set_presenter", "voice_sample", "talking_video", "photo_video", "product_shot",
                "product_ad", "open_source", "suggest_clips", "cut_clip", "ad_video", "job_status", "public_link")
STUDIO_ONLY = ("this company's video system only watches videos (video-watch): making them is the video studio's "
               "work. On the web pages: Marketing → Connections (or Connections) → this system → Another system → "
               "Video studio")


def _studio_only(name: str) -> Callable[..., Dict[str, Any]]:
    def answer(dry_run: bool = False, **_: Any) -> Dict[str, Any]:
        if MODE == "mock":
            if dry_run:
                return {"ok": True, "preview": f"{name}: demo data (this system only watches videos)", "cost": 0}
            from agentco import contracts
            return contracts.demo("video", name)
        return {"error": STUDIO_ONLY, "unavailable": True}
    answer.__name__ = name
    answer.unavailable = True        # another system's work: never counted as this company having a studio
    return answer


TOOLS.update({name: _studio_only(name) for name in STUDIO_TOOLS})
