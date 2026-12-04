"""Video studio (docs/video.md): finished videos for marketing, the video capability's contract. Each is made for one place, which the
person names: `place` sets its shape (studio/formats.py), and nothing is made without it.

    voice_sample, talking_video
                    the voice first, cheap, for the person to hear; then the presenter's photo speaks it, edited like any clip: words, cards, AI videos of what is said, music
    photo_video     a photo set moving as asked, nobody's voice on it (Wan 3.0)
    product_shot, product_ad
                    a product advert: a product's photo made a clean advertising picture, and a person with it in hand speaking (Wan 3.0), the product
                    coming alive between, with subtitles and quiet music
    set_presenter   who speaks: a photo, the best frame of a video, their clothes or background changed with the face untouched
    open_source, suggest_clips, cut_clip
                    a long video (a link, a file, or parts joined into one) written down word by word, its best moments, and
                    clips cut from it: on the speaker's face, word-by-word subtitles, big key words, cards, the brand
    ad_video        an advert from videos where nobody speaks: the model looks at them and writes it, with AI videos started from their real frames, and music
    public_link     the link Instagram fetches from, the file made ready for a Reel or a Story

VIDEO_STUDIO_MODE=mock   the contract's demo answers, so marketing works before anything is connected.
VIDEO_STUDIO_MODE=real   OpenRouter (OPENROUTER_API_KEY: writing down, planning, voices, pictures, AI videos) and ffmpeg with libass on
                         this server. Talking and photo videos and public links also need the company's Higgsfield keys: Wan 3.0
                         runs there, and models fetch a photo and a voice from a public link it makes.

Where things live: <company>/video/ (mode 700, not in the nightly backup)
    inbox/                photos and videos people sent in a chat (the Telegram front keeps them there)
    speakers/<name>.jpg   presenters: set_presenter, or put there by a person
    speakers/<name>.wav   (or .mp3) their voice sample for a clone, with <name>.txt the words said in it; without it, a ready-made voice
    sources/*.mp4         long videos the company put on the server
    logo.png              the logo on the brand's cards (else the name's first letter)
    work/<source>/        an opened video and its words: the last VIDEO_KEEP_SOURCES (3); opening it again is free
    work/drafts/          a script's voice, kept so the video uses the one the person heard
    out/                  finished videos, voice samples and pictures to show: VIDEO_KEEP_DAYS (30). A front sends a local file
                          only from this folder
    jobs/<job>.json, journal.json   what is being made, and what was made with its source and cost

Money: making runs without an approval (the contract's `approval: false`), so the limits are here and in the engine.
VIDEO_MAX_USD (default 5) is the most one piece of work may cost, VIDEO_TALKING_SECONDS (60) the longest talking video. The price must
also fit in what is left of the company's daily budget, and is counted in it (Engine._within_budget). Work runs in its own
thread and is waited for up to VIDEO_WAIT_SECONDS (30); longer comes back as in_progress with its job id, counted at the estimate.
The front that asked is told (kind "job" in the answer's media) and sends the video by itself when it is ready. VIDEO_PARALLEL (2)
pieces at a time: this is heavy work for one server.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from agentco import contracts
from agentco.runtime import clock

MODE = os.environ.get("VIDEO_STUDIO_MODE", "mock")
USD = "USD"
PHOTOS = (".jpg", ".jpeg", ".png", ".webp")
VIDEOS = (".mp4", ".mov", ".webm", ".mkv", ".m4v")
PHOTO_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
PLAN_USD = 0.03                         # the editing plan and the faces of one clip
IMAGE_USD = 0.034
BROLL_USD = 0.12
VOICE_USD = 0.01                        # an advert's voice-over: under a minute of a ready-made voice
MAX_PARTS = 30
DEFAULT_EXACT = 60                      # only one end of a part named: this many seconds
JOB_ID = re.compile(r"[a-f0-9]{12}")
MIN_SECONDS = 3                         # Instagram takes nothing shorter
WHY = {"ffmpeg": "why_tool", "the video could not be fetched": "why_fetch"}    # what a failure says to a person
NOBODY_SPEAKS = "nobody speaks in this video, so there are no words to edit by: use ad_video with what the person asked for"

WORDS = {                               # what a person may read, in the company's language
    "ready": {"en": "The video is ready", "uz": "Video tayyor", "ru": "Видео готово"},
    "ready_full": {"en": "✅ «{title}» · {seconds} s · about ${usd}", "uz": "✅ «{title}» · {seconds} s · taxminan ${usd}", "ru": "✅ «{title}» · {seconds} с · примерно ${usd}"},
    "opened": {"en": "The long video is opened", "uz": "Uzun video ochildi", "ru": "Длинное видео открыто"},
    "running": {"en": "Being made (job {id}): it comes here by itself when it is ready", "uz": "Tayyorlanyapti ({id}): tayyor bo'lgach shu yerga o'zi keladi",
                "ru": "Делается ({id}): придёт сюда само, когда будет готово"},
    "failed": {"en": "It could not be made: {why}", "uz": "Yasab bo'lmadi: {why}", "ru": "Не удалось сделать: {why}"},
    "paid": {"en": " What was already made cost about ${usd}.", "uz": " Tayyor bo'lgan qismi taxminan ${usd} turdi.", "ru": " Уже сделанное стоило примерно ${usd}."},
    "preview": {"en": "{what}: about ${usd:.2f}", "uz": "{what}: taxminan ${usd:.2f}", "ru": "{what}: примерно ${usd:.2f}"},
    "demo": {"en": " (demo: no real video is made until the studio is connected)", "uz": " (sinov: studiya ulanmaguncha haqiqiy video yasalmaydi)",
             "ru": " (демо: настоящее видео появится после подключения студии)"},
    "what_voice": {"en": "A voice sample", "uz": "Ovoz namunasi", "ru": "Образец голоса"},
    "what_talking": {"en": "A talking video of {name}, about {seconds} seconds, {quality}", "uz": "{name} gapiradigan video, taxminan {seconds} soniya, {quality}",
                     "ru": "Видео, где говорит {name}, примерно {seconds} с, {quality}"},
    "what_photo": {"en": "A {seconds}-second video from a photo, {quality}", "uz": "Rasmdan {seconds} soniyalik video, {quality}", "ru": "Видео из фото на {seconds} с, {quality}"},
    "what_presenter": {"en": "The presenter {name}", "uz": "{name} boshlovchi", "ru": "Ведущий {name}"},
    "what_source": {"en": "Open the long video «{name}»", "uz": "«{name}» uzun videosini ochish", "ru": "Открыть длинное видео «{name}»"},
    "what_clips": {"en": "Find the best moments", "uz": "Eng yaxshi lahzalarni topish", "ru": "Найти лучшие моменты"},
    "what_clip": {"en": "Cut «{name}» for {place}", "uz": "«{name}» klipini {place} uchun kesish", "ru": "Смонтировать «{name}» для {place}"},
    "what_link": {"en": "A public link to the video {name} (free)", "uz": "{name} videosiga ochiq havola (tekin)", "ru": "Открытая ссылка на видео {name} (бесплатно)"},
    "cta": {"en": "Follow us", "uz": "Obuna bo'ling", "ru": "Подписывайтесь"},
    "left_out": {"en": "pictures or AI videos were left out: {why}", "uz": "rasmlar yoki AI videolar qo'shilmadi: {why}", "ru": "картинки или ИИ-видео не добавлены: {why}"},
    "story_long": {"en": "this clip is {seconds} seconds and an Instagram Story at most {most}: only its start is published as a Story",
                   "uz": "bu klip {seconds} soniya, Instagram Story esa ko'pi bilan {most}: Story sifatida faqat boshi joylanadi",
                   "ru": "этот клип длится {seconds} с, а Instagram Story не больше {most}: в Story уйдёт только начало"},
    "why_tool": {"en": "the video could not be put together; try again, and if it happens again, send the video as a file or another link",
                 "uz": "videoni yig'ib bo'lmadi; qayta urining, yana takrorlansa, videoni fayl yoki boshqa havola bilan yuboring",
                 "ru": "не удалось собрать видео; попробуйте ещё раз, а если повторится, пришлите видео файлом или другой ссылкой"},
    "what_product": {"en": "An advertising picture of a product", "uz": "Mahsulotning reklama rasmi", "ru": "Рекламное фото товара"},
    "what_product_ad": {"en": "A product advert for {place}, about {seconds} seconds, {quality}", "uz": "{place} uchun mahsulot reklamasi, taxminan {seconds} soniya, {quality}",
                        "ru": "Реклама товара для {place}, примерно {seconds} с, {quality}"},
    "no_product_clip": {"en": "a product's moving picture could not be made, so that moment stays on the person: {why}", "uz": "mahsulotning harakatli kadrini yasab bo'lmadi, o'sha lahzada odam ko'rinadi: {why}",
                        "ru": "движущийся кадр товара сделать не удалось, в этот момент виден человек: {why}"},
    "no_music_under": {"en": "the music could not be made, so only the voice is heard: {why}", "uz": "musiqani yasab bo'lmadi, faqat ovoz eshitiladi: {why}", "ru": "музыку сделать не удалось, слышен только голос: {why}"},
    "no_ai_videos": {"en": "AI videos or pictures were left out: {why}", "uz": "AI videolar yoki rasmlar qo'shilmadi: {why}", "ru": "ИИ-видео или картинки не добавлены: {why}"},
    "what_ad": {"en": "An advert for {place}", "uz": "{place} uchun reklama", "ru": "Реклама для {place}"},
    "no_music": {"en": "the music could not be made, so it has no sound: {why}", "uz": "musiqani yasab bo'lmadi, shuning uchun ovozsiz: {why}", "ru": "музыку сделать не удалось, поэтому видео без звука: {why}"},
    "no_voice": {"en": "the woman's voice could not be made, so it has the music only: {why}", "uz": "ayol ovozini yasab bo'lmadi, shuning uchun faqat musiqa bilan: {why}",
                 "ru": "женский голос сделать не удалось, поэтому только музыка: {why}"},
    "no_ai": {"en": "an AI video could not be made, so a moment of the footage takes its place: {why}", "uz": "AI videoni yasab bo'lmadi, o'rniga videodan bir lahza qo'yildi: {why}",
              "ru": "ИИ-видео сделать не удалось, вместо него момент из съёмки: {why}"},
    "why_fetch": {"en": "the video could not be fetched from this link; a link from Instagram or Drive, or the file itself, may work",
                  "uz": "videoni bu havoladan olib bo'lmadi; Instagram yoki Drive havolasi yoki faylning o'zi ishlashi mumkin",
                  "ru": "не удалось получить видео по этой ссылке; может сработать ссылка из Instagram или Drive либо сам файл"},
}

JOBS: Dict[str, Dict[str, Any]] = {}    # what this process is making
LOCK = threading.Lock()
PROBED: Dict[str, Tuple[float, Dict[str, Any]]] = {}   # a link's name and length: asked once for its check and its work


def _t(key: str, **kw: Any) -> str:
    return WORDS[key][_lang()].format(**kw)


def _why(reason: Any) -> str:
    """Why it failed, as a person reads it: the agent has the exact words."""
    text = str(reason or "")
    return next((_t(key) for start, key in WHY.items() if text.startswith(start)), text)


def _lang() -> str:
    lang = os.environ.get("COMPANY_LANGUAGE", "en")
    return lang if lang in ("uz", "ru", "en") else "en"


def _studio(part: str) -> Any:
    """One of the studio's own modules (a connector is loaded from its file, not as a Python package)."""
    name = "agentco_connector_video_studio"
    if name not in sys.modules:
        folder = Path(__file__).resolve().with_name("studio")
        spec = importlib.util.spec_from_file_location(name, folder / "__init__.py", submodule_search_locations=[str(folder)])
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)  # type: ignore[union-attr]
    return importlib.import_module(f"{name}.{part}")


def _place(place: Any) -> Any:
    return _studio("formats").place_of(place)


def _ask_place() -> Dict[str, Any]:
    names = ", ".join(f"{name} ({known.label})" for name, known in _studio("formats").PLACES.items())
    return {"error": f"ask the person where this video will go, and pass their answer as place: {names}", "needs": "place"}


def _number(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return default


def _limit() -> float:
    return _number("VIDEO_MAX_USD", 5)


def _over_limit(cost: float) -> Optional[Dict[str, Any]]:
    if cost > _limit():
        return {"error": f"this costs about ${cost:.2f}, above the limit of ${_limit():.2f} for one piece of work (VIDEO_MAX_USD "
                         "in .env): make it shorter or a lower quality, or raise the limit"}
    return None


def _clock(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


# ------------------------------------------------------------------ the company's folder

def _root() -> Path:
    company = os.environ.get("COMPANY_DIR")
    if not company:
        raise RuntimeError("COMPANY_DIR is not set")
    root = Path(company) / "video"
    root.mkdir(parents=True, exist_ok=True)
    os.chmod(root, 0o700)                               # faces and voices
    return root


def _folder(name: str) -> Path:
    folder = _root() / name
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _write_json(path: Path, data: Any) -> None:
    part = path.with_name(f".{path.name}.{uuid.uuid4().hex[:6]}.tmp")
    part.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.chmod(part, 0o600)
    part.replace(path)


def _read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _inside(folder: Path, name: str, suffixes: Tuple[str, ...]) -> Optional[Path]:
    """A file of this folder by its bare name, not a link to somewhere else: nothing else on this disk."""
    if not name or Path(name).name != name or name.startswith("."):
        return None
    path = folder / name
    good = path.is_file() and not path.is_symlink() and path.suffix.lower() in suffixes and path.resolve().parent == folder.resolve()
    return path if good else None


def _speakers() -> Dict[str, Dict[str, Any]]:
    """The presenters: set_presenter's, or a photo a person put in video/speakers, with a voice sample when there is one."""
    out: Dict[str, Dict[str, Any]] = {}
    folder = _folder("speakers")
    for photo in sorted(folder.iterdir()):
        if _inside(folder, photo.name, PHOTOS):
            sample = next((photo.with_suffix(s) for s in (".wav", ".mp3") if photo.with_suffix(s).is_file()), None)
            words = photo.with_suffix(".txt")
            out[photo.stem] = {"name": photo.stem, "photo": photo, "sample": sample, "sample_text": words if sample and words.is_file() else None}
    return out


def _source_file(name: str) -> Optional[Path]:
    """A long video by its bare name: one the company put on the server, or one sent in a chat."""
    return _inside(_folder("sources"), name, VIDEOS) or _inside(_folder("inbox"), name, VIDEOS)


def _inbox(suffixes: Tuple[str, ...]) -> List[Path]:
    folder = _folder("inbox")
    return [p for p in sorted(folder.iterdir()) if _inside(folder, p.name, suffixes)]


def _photo_of(name: Optional[str]) -> Optional[Dict[str, Any]]:
    """Who a video shows: a presenter by name, or a photo someone sent in a chat by its file name. No link and no path: a
    photo gets here only from a person who may use this agent, and the front audits who."""
    wanted = str(name or "")
    people = _speakers()
    if wanted in people:
        return people[wanted]
    found = _inside(_folder("inbox"), wanted, PHOTOS) or _inside(_folder("products"), wanted, PHOTOS)
    return {"name": found.stem, "photo": found, "sample": None, "sample_text": None} if found else None


def _opened(source_id: str) -> Optional[Dict[str, Any]]:
    if not re.fullmatch(r"[a-f0-9]{16}", str(source_id or "")):
        return None
    folder = _folder("work") / source_id
    meta, transcript = _read_json(folder / "meta.json"), _read_json(folder / "transcript.json")
    if not meta or not transcript or not Path(str(meta.get("video"))).is_file():
        return None
    return {"folder": folder, "meta": meta, "transcript": transcript}


def _brand() -> Optional[Dict[str, Any]]:
    name, handle = os.environ.get("VIDEO_BRAND_NAME") or "", os.environ.get("VIDEO_BRAND_HANDLE") or ""
    if not name and not handle:
        return None
    logo = _root() / "logo.png"
    return {"name": name, "handle": handle, "cta": os.environ.get("VIDEO_BRAND_CTA") or _t("cta"), "pitch": os.environ.get("VIDEO_BRAND_PITCH") or "",
            "logo": str(logo) if logo.is_file() else None}


def _tidy(keep: Optional[str] = None) -> None:
    """Old finished videos, what people sent and long videos go: one hour of 1080p is about 400 MB."""
    edge = time.time() - _number("VIDEO_KEEP_DAYS", 30) * 86400
    for folder in (_folder("out"), _folder("inbox")):
        for old in folder.iterdir():
            if old.is_file() and old.stat().st_mtime < edge:
                old.unlink(missing_ok=True)
    folders = [p for p in _folder("work").iterdir() if p.is_dir() and p.name != "drafts"]
    for failed in folders:                                  # an opening that never finished, once nothing can still be writing to it
        if not (failed / "meta.json").is_file() and failed.stat().st_mtime < time.time() - 86400:
            shutil.rmtree(failed, ignore_errors=True)
    work = sorted((p for p in folders if (p / "meta.json").is_file()), key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in work[max(1, int(_number("VIDEO_KEEP_SOURCES", 3))):]:
        if stale.name != keep:
            shutil.rmtree(stale, ignore_errors=True)
    drafts = sorted(_folder("work/drafts").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in drafts[20:]:
        stale.unlink(missing_ok=True)
        stale.with_suffix(".pcm").unlink(missing_ok=True)


def _proof(path: Path) -> Optional[Dict[str, Any]]:
    """What the finished file itself measures (length, size, frame rate, loudness, faststart): a video is called ready with these
    numbers, never with what was asked. None when it could not be measured: the video still comes."""
    try:
        return _studio("common").measure(str(path))
    except Exception:  # noqa: BLE001 — a measurement never stops a finished video
        return None


def _proof_line(proof: Optional[Dict[str, Any]]) -> str:
    if not proof or not proof.get("width"):
        return ""
    loud = f" · {proof['lufs']:.1f} LUFS" if proof.get("lufs") is not None else ""
    return f"{proof['width']}×{proof['height']} · {proof['fps']} fps{loud}"


def _note(job: Dict[str, Any]) -> None:
    """The record of what was made: where it came from and what it cost. What is not here has no record."""
    with LOCK:
        path = _root() / "journal.json"
        rows = _read_json(path, []) or []
        rows.append({"job_id": job["job_id"], "kind": job["kind"], "title": job.get("title") or "", "source": job.get("source"), "url": job.get("url"),
                     "channel": job.get("channel"), "uploaded": job.get("uploaded"), "part": job.get("part"), "source_id": job.get("source_id"),
                     "from_second": job.get("from_second"), "to_second": job.get("to_second"), "speaker": job.get("speaker"), "seconds": job.get("seconds"),
                     "place": job.get("place"), "edit_notes": job.get("edit_notes") or [], "cost": round(float(job.get("spent") or 0), 4), "made_at": clock.company_stamp()})
        _write_json(path, rows[-200:])


# ------------------------------------------------------------------ work in its own thread

def _save(job: Dict[str, Any]) -> None:
    _write_json(_folder("jobs") / f"{job['job_id']}.json", {k: v for k, v in job.items() if not k.startswith("_")})


def _notice(job: Dict[str, Any]) -> str:
    """What the person reads when it ends, with the video or alone."""
    spent = float(job.get("spent") or 0)
    if job["status"] == "failed":
        return _t("failed", why=_why(job.get("reason"))) + (_t("paid", usd=f"{spent:.2f}") if spent else "")
    if job["kind"] == "source":
        return _t("opened")
    text = _t("ready_full", title=job.get("title") or "", seconds=round(float(job.get("seconds") or 0)), usd=f"{spent:.2f}")
    if _place(job.get("place")):
        text += "\n" + _studio("formats").describe(job["place"])
    if _proof_line(job.get("proof")):
        text += "\n" + _proof_line(job.get("proof"))
    if job.get("notes"):
        text += "\n⚠️ " + "; ".join(job["notes"])
    if job.get("caption"):
        text += f"\n\n{job['caption']}"
    return text


def _job_answer(job: Dict[str, Any], estimate: float) -> Dict[str, Any]:
    out: Dict[str, Any] = {"job_id": job["job_id"], "status": job["status"], "title": job.get("title"), "unit": USD}
    for key in ("source_id", "sentences", "seconds", "offset", "part", "channel", "uploaded", "said", "caption", "place", "speech", "product", "proof"):
        if job.get(key) is not None:
            out[key] = job[key]
    if job["kind"] != "source":
        out["notes"] = job.get("notes") or []
    if job["status"] == "completed":
        out.update(ok=True, cost=round(float(job.get("spent") or 0), 4), message=_t("opened" if job["kind"] == "source" else "ready"))
        if job.get("file"):
            out["file"] = job["file"]
    elif job["status"] == "failed":
        out.update(ok=False, cost=round(float(job.get("spent") or 0), 4), reason=job.get("reason"), message=_notice(job))
    else:
        out.update(ok=False, cost=estimate, step=job.get("step"), message=_t("running", id=job["job_id"]))
    return out


def _run(kind: str, title: str, estimate: float, work: Callable[[Dict[str, Any]], Dict[str, Any]], **about: Any) -> Dict[str, Any]:
    StudioError = _studio("common").StudioError
    with LOCK:
        running = sum(1 for j in JOBS.values() if j["status"] == "in_progress")
        if running >= int(_number("VIDEO_PARALLEL", 2)):
            return {"error": f"{running} videos are being made now and that is as many as this server takes: try again in a few minutes"}
        job: Dict[str, Any] = {"job_id": uuid.uuid4().hex[:12], "kind": kind, "title": title, "status": "in_progress", "spent": 0.0, "step": None, **about}
        JOBS[job["job_id"]] = job
    _save(job)
    def run() -> None:
        try:
            result = work(job) or {}
            with LOCK:
                job.update(result)
                job["status"] = "completed"
            if kind != "source":
                _note(job)
        except StudioError as exc:
            job.update(status="failed", reason=str(exc))
        except Exception as exc:  # noqa: BLE001 — told to the person who waits for it, never a silent stop
            job.update(status="failed", reason=f"{type(exc).__name__}: {str(exc)[:200]}")
        job["step"] = None
        _save(job)
    thread = threading.Thread(target=run, name=f"video-{job['job_id']}", daemon=True)
    thread.start()
    thread.join(_number("VIDEO_WAIT_SECONDS", 30))
    return _job_answer(job, estimate)


def _find_job(job_id: str) -> Optional[Dict[str, Any]]:
    if not JOB_ID.fullmatch(str(job_id or "")):
        return None
    if job_id in JOBS:
        return JOBS[job_id]
    saved = _read_json(_folder("jobs") / f"{job_id}.json")
    if saved and saved.get("status") == "in_progress":          # this process does not have it: the server restarted
        saved.update(status="failed", reason="the server restarted while it was being made: make it again")
    return saved


def _needs_openrouter() -> Optional[Dict[str, Any]]:
    """Voices and talking videos: OpenRouter's key alone."""
    if os.environ.get("OPENROUTER_API_KEY"):
        return None
    return {"error": "the video studio is not connected yet: OPENROUTER_API_KEY is missing in .env (openrouter.ai/keys)", "needs": ["OPENROUTER_API_KEY"]}


def _needs_ai() -> Optional[Dict[str, Any]]:
    """Clips, adverts and pictures: OpenRouter's key, or Gemini's (studio/gemini.py)."""
    if _studio("common").has_ai():
        return None
    return {"error": "the video studio is not connected yet: OPENROUTER_API_KEY is missing in .env (openrouter.ai/keys; or GEMINI_API_KEY "
                     "from aistudio.google.com for all but voices and AI videos)", "needs": ["OPENROUTER_API_KEY"]}


def _needs_tools(subtitles: bool = False) -> Optional[Dict[str, Any]]:
    common = _studio("common")
    if not common.has_ffmpeg():
        return {"error": common.NO_FFMPEG}
    if subtitles and not common.has_libass():
        return {"error": common.NO_LIBASS}
    return None


def _needs_higgsfield() -> Optional[Dict[str, Any]]:
    if all(_studio("common").higgsfield_pair()):
        return None
    need = [v for v in ("HIGGSFIELD_KEY_ID", "HIGGSFIELD_KEY_SECRET") if not os.environ.get(v)]
    return {"error": f"{', '.join(need)} missing in .env: Wan 3.0 runs on Higgsfield, and a video model or Instagram fetches a file from a "
                     "public link these keys make (console.higgsfield.ai → API keys)", "needs": need}


# ------------------------------------------------------------------ what there is, and what it costs

def library() -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("video", "library")
    common = _studio("common")
    problems = []
    if not os.environ.get("OPENROUTER_API_KEY"):
        problems.append("OPENROUTER_API_KEY is not set: voices and AI videos need it; clips, adverts and pictures run on GEMINI_API_KEY"
                        if os.environ.get("GEMINI_API_KEY") else "OPENROUTER_API_KEY is missing in .env (or GEMINI_API_KEY, for all but voices and AI videos)")
    if not common.has_ffmpeg():
        problems.append(common.NO_FFMPEG)
    elif not common.has_libass():
        problems.append(common.NO_LIBASS)
    if _needs_higgsfield():
        problems.append("HIGGSFIELD_KEY_ID and HIGGSFIELD_KEY_SECRET are missing in .env: no talking or photo videos or public links until they are set")
    try:
        import PIL  # noqa: F401
    except ImportError:
        problems.append("Pillow is not installed: ./install.sh --no-setup puts it in")
    if not _studio("source").ytdlp_on():
        problems.append("links to YouTube, Instagram and TikTok are off (VIDEO_YTDLP=on in .env switches them on: those sites' terms "
                        "forbid automated downloading, the company's own choice); files and links to a file work")
    elif importlib.util.find_spec("yt_dlp") is None and not shutil.which("yt-dlp") and not os.environ.get("VIDEO_YTDLP_PROGRAM"):
        problems.append("yt-dlp is not installed, so links to YouTube and Instagram do not open: ./install.sh --no-setup puts it in")
    if not any(shutil.which(program) for program in ("deno", "node", "bun")):
        problems.append("no deno or node on this server: YouTube may refuse links (sudo apt-get install -y nodejs)")
    people = _speakers()
    opened = {}
    for folder in _folder("work").iterdir():
        meta = _read_json(folder / "meta.json") if folder.is_dir() else None
        if meta and (folder / "transcript.json").is_file():
            opened[meta.get("name")] = {"source_id": folder.name, "seconds": meta.get("seconds"), "title": meta.get("title"), "channel": meta.get("channel"),
                                        "uploaded": meta.get("uploaded"), "url": meta.get("url"), "offset": meta.get("offset"), "total": meta.get("total")}
    names = [p.name for p in sorted(_folder("sources").iterdir()) if _source_file(p.name)]
    sources = [{"name": n, "opened": n in opened, **(opened.get(n) or {"source_id": None, "seconds": None})} for n in names]
    sources += [{"name": n, "opened": True, **o} for n, o in opened.items() if n not in names]
    rows = _read_json(_root() / "journal.json", []) or []
    talking = _studio("talking")
    try:
        model = talking.model()
    except common.StudioError as exc:
        problems.append(str(exc))
        model = talking.MODELS["wan"]
    sent = [{"name": p.name, "kind": "photo"} for p in _inbox(PHOTOS)] + [{"name": p.name, "kind": "video"} for p in _inbox(VIDEOS)]
    out = {"ready": not any("missing" in p and "OPENROUTER" in p or p in (common.NO_FFMPEG, common.NO_LIBASS) for p in problems),
           "problems": problems, "model": {"name": model["name"], "usd_per_second": model["usd"]},
           "speakers": [{"name": s["name"], "voice": "clone" if s["sample"] else "ready-made"} for s in people.values()],
           "sent": sorted(sent, key=lambda x: x["name"])[-20:], "products": [p.name for p in sorted(_folder("products").iterdir()) if _inside(_folder("products"), p.name, PHOTOS)],
           "sources": sources, "videos": list(reversed(rows))[:30]}
    if problems:                                            # `agentco check` shows a note: what is left to set up
        out["note"] = "; ".join(problems)
    return out


def _clip_cost(ai_video: bool) -> float:
    montage = _studio("montage")
    return round(PLAN_USD + montage.max_images() * IMAGE_USD + (montage.max_brolls() * BROLL_USD if ai_video else 0), 2)


def _photo_price(seconds: float, resolution: str) -> float:
    talking = _studio("talking")
    model = talking.MODELS["wan"] if talking.model()["key"] == "heygen" else talking.model()   # HeyGen only speaks
    return round(seconds * model["usd"][resolution], 2)


def _photo_quality(wanted: Optional[str]) -> str:
    talking = _studio("talking")
    quality = str(wanted or os.environ.get("VIDEO_RESOLUTION") or "480p").lower()
    return quality if quality in talking.RESOLUTIONS else "480p"


def get_cost(kind: str, seconds: Optional[int] = None, ai_video: Optional[bool] = None, resolution: Optional[str] = None) -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("video", "get_cost")
    length = float(seconds) if seconds else None
    talking = _studio("talking")
    if kind == "talking_video":
        length = length or 30.0
        return {"kind": kind, "seconds": length, "cost": talking.estimate(length, resolution), "unit": USD}
    if kind == "photo_video":
        length = length or 5.0
        return {"kind": kind, "seconds": length, "cost": _photo_price(length, _photo_quality(resolution)), "unit": USD}
    if kind == "source":
        length = length or 3600.0
        return {"kind": kind, "seconds": length, "cost": round(length / 3600 * _studio("source").USD_PER_HOUR, 4), "unit": USD}
    if kind == "clip":
        return {"kind": kind, "seconds": length, "cost": _clip_cost(bool(ai_video)), "unit": USD}
    return {"error": "kind is talking_video, photo_video, clip or source"}


# ------------------------------------------------------------------ who speaks

def set_presenter(file: str, name: Optional[str] = None, instruction: Optional[str] = None, products: Optional[List[str]] = None, place: Optional[str] = None,
                  dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks the request and says what it costs."""
    given = str(file or "").strip()
    if not given:
        return {"error": "file is a photo or video someone sent (library: sent), or a presenter's name"}
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("what_presenter", name=name or given) + _t("demo")}
        return {**contracts.demo("video", "set_presenter"), "message": _t("what_presenter", name=name or given) + _t("demo")}
    video = _inside(_folder("inbox"), given, VIDEOS) or _inside(_folder("sources"), given, VIDEOS)
    photo = _photo_of(given)
    if video is None and photo is None:
        return {"error": f"no photo or video called {given!r} here: library lists what people sent and the presenters"}
    in_hand = [str(x).strip() for x in (products or []) if str(x).strip()][:3]
    goods = [_photo_of(x) for x in in_hand]
    if None in goods:
        return {"error": f"no product photo called {in_hand[goods.index(None)]!r} here: library lists them"}
    missing = (_needs_ai() if (video is not None or instruction or in_hand) else None) or (_needs_tools() if video is not None else None)
    if missing:
        return missing
    presenter = _studio("presenter")
    title = presenter.tidy_name(name) or (photo["name"] if photo else video.stem)     # type: ignore[union-attr]
    if not title:
        return {"error": "the presenter needs a name"}
    cost = (0.01 if video is not None else 0) + (presenter.USD_EDIT if (video is not None or instruction) else 0) + (_studio("product").USD_SHOT if in_hand else 0)
    if dry_run:
        return {"ok": True, "preview": _t("preview", what=_t("what_presenter", name=title), usd=cost), "cost": cost}
    where = _place(place)
    common = _studio("common")
    spent = 0.0
    try:
        if video is not None:
            image, has_text, usd = presenter.frame_from_video(video)
            spent += usd
            kind = "image/jpeg"
            if has_text:                                    # a video model would draw a caption left in the frame
                image, usd = presenter.clean(image, kind)
                spent += usd
                kind = "image/png"
        else:
            image, kind = photo["photo"].read_bytes(), PHOTO_TYPES[photo["photo"].suffix.lower()]
        if in_hand:
            image, usd = _studio("product").with_products(image, kind, [(g["photo"].read_bytes(), PHOTO_TYPES[g["photo"].suffix.lower()]) for g in goods], str(instruction or "").strip(),
                                                          "16:9" if where and where.frame.landscape else "9:16")
            spent += usd
            kind = "image/png"
        elif instruction and str(instruction).strip():
            image, usd = presenter.change(image, kind, str(instruction).strip())
            spent += usd
            kind = "image/png"
    except common.StudioError as exc:
        return {"error": str(exc)}
    suffix = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[kind]
    folder = _folder("speakers")
    for old in PHOTOS:
        (folder / f"{title}{old}").unlink(missing_ok=True)
    (folder / f"{title}{suffix}").write_bytes(image)
    os.chmod(folder / f"{title}{suffix}", 0o600)
    out: Dict[str, Any] = {"ok": True, "name": title, "cost": round(spent, 4), "unit": USD}
    if suffix != ".webp":                                   # shown to the person, from the only folder a front sends from
        shown = _folder("out") / f"{uuid.uuid4().hex[:12]}{suffix}"
        shown.write_bytes(image)
        os.chmod(shown, 0o600)
        out["file"] = str(shown)
    return out


# ------------------------------------------------------------------ a product advert

def _ai_for(asked: Any, seconds: float) -> int:
    """How many AI videos of what is said: as many as asked, up to the studio's limit; not asked, one for every 8 seconds or so, because a presenter alone is not an edit."""
    most = _studio("montage").max_brolls()
    try:
        return max(0, min(most, int(asked))) if asked is not None else min(most, max(1, round(seconds / 8)))
    except (TypeError, ValueError):
        return min(most, 1)


def _edit_cost(ai: int, seconds: float) -> float:
    montage, advert = _studio("montage"), _studio("advert")
    return PLAN_USD + montage.max_images() * IMAGE_USD + ai * BROLL_USD + advert.MUSIC_USD[advert.music_model(seconds)]


def _edit_notes(problems: Dict[str, Any]) -> List[str]:
    said = [_t("no_ai_videos", why=p) for p in dict.fromkeys(x for x in (problems.get("pictures"), problems.get("videos")) if x)]
    return [*said, _t("no_music_under", why=problems["music"])] if problems.get("music") else said


def product_shot(photo: str, instruction: Optional[str] = None, name: Optional[str] = None, place: Optional[str] = None, dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks the request and says what it costs."""
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("what_product") + _t("demo")}
        return {**contracts.demo("video", "product_shot"), "message": _t("what_product") + _t("demo")}
    chosen = _photo_of(photo)
    if chosen is None:
        return {"error": f"there is no photo {photo!r} here: library lists the photos sent. Ask the person to send the product's photo in this chat"}
    missing = _needs_ai()
    if missing:
        return missing
    product = _studio("product")
    title = _studio("presenter").tidy_name(name) or chosen["name"]
    cost = product.USD_SHOT
    if dry_run:
        return {"ok": True, "preview": _t("preview", what=_t("what_product"), usd=cost), "cost": cost}
    where = _place(place)
    common = _studio("common")
    try:
        image, usd = product.product_shot(chosen["photo"].read_bytes(), PHOTO_TYPES[chosen["photo"].suffix.lower()], str(instruction or "").strip(), "16:9" if where and where.frame.landscape else "9:16")
    except common.StudioError as exc:
        return {"error": str(exc)}
    kept = _folder("products") / f"{title}.png"
    kept.write_bytes(image)
    os.chmod(kept, 0o600)
    shown = _folder("out") / f"{uuid.uuid4().hex[:12]}.png"            # shown to the person, from the only folder a front sends from
    shown.write_bytes(image)
    os.chmod(shown, 0o600)
    return {"ok": True, "name": kept.name, "file": str(shown), "cost": round(usd or cost, 4), "unit": USD}


def product_ad(draft_id: str, products: List[str], place: Optional[str] = None, speaker: Optional[str] = None, resolution: Optional[str] = None, scene_prompt: Optional[str] = None,
               music: Optional[str] = None, title: Optional[str] = None, caption: Optional[str] = None, ai_videos: Optional[int] = None, dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks the request and says what it would make and what it costs."""
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("what_product_ad", place=(_place(place) or _place("reels")).label, seconds=30, quality="demo") + _t("demo")}
        return {**contracts.demo("video", "product_ad"), "message": _t("ready") + _t("demo")}
    missing = _needs_openrouter() or _needs_higgsfield() or _needs_tools(subtitles=True)
    if missing:
        return missing
    where = _place(place)
    if where is None:
        return _ask_place()
    talking, common, product = _studio("talking"), _studio("common"), _studio("product")
    try:
        quality = talking.resolution_of(resolution)
    except common.StudioError as exc:
        return {"error": str(exc)}
    drafts = _folder("work/drafts")
    draft = _read_json(drafts / f"{draft_id}.json") if JOB_ID.fullmatch(str(draft_id or "")) else None
    if draft is None or not (drafts / f"{draft_id}.pcm").is_file():
        return {"error": f"there is no voice sample {draft_id!r} here: make it with voice_sample first, so the person hears it before anything is paid for"}
    wanted = [str(x).strip() for x in (products or []) if str(x).strip()][:3]
    goods = [_photo_of(x) for x in wanted]
    if not wanted or None in goods:
        return {"error": "products are the product photos' names (product_shot's, or from library): at least one"}
    chosen = _photo_of(speaker or draft.get("speaker")) if (speaker or draft.get("speaker")) else None
    if chosen is None:
        return {"error": "who speaks? Make the presenter with set_presenter (the person's photo and the products) and give its name as speaker", "needs_photo": True}
    seconds = float(draft["seconds"])
    shots = product.cut_times(seconds, len(goods))
    usd_second = talking.MODELS["wan"]["usd"][quality if quality in talking.MODELS["wan"]["usd"] else "720p"]
    ai = _ai_for(ai_videos if ai_videos is not None else 1, seconds)
    cost = round(sum(talking.price(talking.clip_seconds(a, b), quality) for a, b in draft["clips"]) + len(shots) * product.PRODUCT_SECONDS * usd_second + _edit_cost(ai, seconds), 2)
    refused = _over_limit(cost)
    if refused:
        return refused
    if dry_run:
        return {"ok": True, "preview": _t("preview", what=_t("what_product_ad", place=where.label, seconds=round(seconds), quality=quality), usd=cost), "cost": cost}
    def work(job: Dict[str, Any]) -> Dict[str, Any]:
        _tidy()
        def step(words: str) -> None:
            job["step"] = words
        def paid(usd: float) -> None:
            with LOCK:
                job["spent"] += usd
        reel = {"pcm": (drafts / f"{draft_id}.pcm").read_bytes(), "seconds": seconds, "clips": [tuple(c) for c in draft["clips"]]}
        target = _folder("out") / f"{job['job_id']}.mp4"
        made = product.make(reel, draft["script"], chosen["photo"], scene_prompt, quality, target, where.frame, [g["photo"] for g in goods], str(music or "").strip(), usd_second, step, paid,
                            _lang(), "", ai, where.what, _brand())
        os.chmod(target, 0o600)
        said = [_t("no_product_clip", why=p) for p in made["no_clip"]] + ([_t("no_music_under", why=made["no_music"])] if made["no_music"] else []) + [_t("no_ai_videos", why=p) for p in made.get("problems") or []]
        return {"file": str(target), "seconds": made["seconds"], "notes": said}
    words_of_caption = caption or draft.get("caption")
    return _run("product_ad", str(title or draft.get("title") or " ".join(draft["script"].split()[:6]))[:80], cost, work, speaker=chosen["name"], said=draft["script"][:1500],
                caption=str(words_of_caption or "")[:2200] or None, resolution=quality, place=str(place).strip().lower())


# ------------------------------------------------------------------ a talking video

TALK_VOICE = "Leda"             # the woman's voice of talking videos, the owner's choice (2026-11-17); VIDEO_TTS_VOICE in .env for another
TALK_MODEL = "google/gemini-3.1-flash-tts-preview"   # chosen by ear over 3.8 Flash ("robot") and ElevenLabs v3 (2026-11-17)
TALK_HOW = "Speak like a real young {language} woman casually telling a friend, relaxed and natural, not like an announcer."
TALK_LANGUAGES = {"uz": "Uzbek", "ru": "Russian", "en": "English"}


def _speak(script: str, chosen: Optional[Dict[str, Any]], voice_style: Optional[str]) -> bytes:
    """The voice of a talking video: the presenter's own clone, else our woman's voice (TALK_VOICE on TALK_MODEL), told
    to talk like a person to a friend: the short instruction the owner heard and chose, never an announcer's."""
    talking = _studio("talking")
    if (chosen or {}).get("sample"):
        return talking.synthesize(script, chosen["sample"], chosen.get("sample_text"), voice_style)
    language = str(os.environ.get("VIDEO_LANGUAGE") or _lang())[:2].lower()
    how = TALK_HOW.format(language=TALK_LANGUAGES.get(language, "Uzbek"))
    if voice_style:
        how += f" Mood: {str(voice_style)[:80]}."
    return talking.synthesize(script, None, None, None, voice=os.environ.get("VIDEO_TTS_VOICE") or TALK_VOICE,
                              instructions=how, model=os.environ.get("VIDEO_TTS_MODEL") or TALK_MODEL)

def voice_sample(script: str, speaker: Optional[str] = None, voice_style: Optional[str] = None, title: Optional[str] = None, caption: Optional[str] = None,
                 dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks the request and says what it costs."""
    script = " ".join(str(script or "").split())
    if not script:
        return {"error": "a script is needed"}
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("what_voice") + _t("demo")}
        return {**contracts.demo("video", "voice_sample"), "message": _t("what_voice") + _t("demo")}
    missing = _needs_openrouter() or _needs_tools()
    if missing:
        return missing
    talking = _studio("talking")
    common = _studio("common")
    chosen = _photo_of(speaker) if speaker else None
    if speaker and chosen is None:
        return {"error": f"there is no presenter or photo {speaker!r} here: library lists them"}
    words = len(script.split()) / talking.WORDS_PER_SECOND
    cost = round(words / 60 * talking.USD_PER_VOICE_MINUTE, 4)
    if dry_run:
        return {"ok": True, "preview": _t("preview", what=_t("what_voice"), usd=cost), "cost": cost}
    try:
        speech = _speak(script, chosen, voice_style)
        reel = talking.plan(speech)
        model = talking.model()
    except common.StudioError as exc:
        return {"error": str(exc)}
    draft = uuid.uuid4().hex[:12]
    drafts = _folder("work/drafts")
    (drafts / f"{draft}.pcm").write_bytes(reel["pcm"])
    _write_json(drafts / f"{draft}.json", {"script": script, "title": str(title or " ".join(script.split()[:6]))[:80], "caption": str(caption or "")[:2200],
                                           "seconds": reel["seconds"], "clips": reel["clips"], "speaker": speaker})
    _tidy()
    voice = talking.voice_message(reel["pcm"], _folder("out") / f"{draft}.ogg")
    os.chmod(voice, 0o600)
    prices = {res: talking.plan_price(reel, res) for res in (("1080p",) if model["key"] == "heygen" else talking.RESOLUTIONS)}
    longest = _number("VIDEO_TALKING_SECONDS", 60)
    out = {"ok": True, "draft_id": draft, "seconds": round(reel["seconds"], 1), "clips": len(reel["clips"]), "model": model["name"], "prices": prices, "file": str(voice),
           "too_long": reel["seconds"] > longest * 1.15, "cost": cost, "unit": USD}
    if out["too_long"]:
        out["note"] = f"this voice is {round(reel['seconds'])} seconds and a talking video is at most {int(longest)}: shorten the script"
    return out


def talking_video(script: Optional[str] = None, draft_id: Optional[str] = None, speaker: Optional[str] = None, resolution: Optional[str] = None,
                  scene_prompt: Optional[str] = None, voice_style: Optional[str] = None, title: Optional[str] = None, caption: Optional[str] = None,
                  place: Optional[str] = None, ai_videos: Optional[int] = None, music: Optional[str] = None, dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks the request and says what it would make and what it costs."""
    text = " ".join(str(script or "").split())
    if not text and not draft_id:
        return {"error": "a script or the draft_id of its voice_sample is needed"}
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("what_talking", name=speaker or "demo", seconds=30, quality="demo") + _t("demo")}
        return {**contracts.demo("video", "talking_video"), "message": _t("ready") + _t("demo")}
    missing = _needs_openrouter() or _needs_higgsfield() or _needs_tools()
    if missing:
        return missing
    where = _place(place)
    if where is None:
        return _ask_place()
    talking = _studio("talking")
    common = _studio("common")
    try:
        quality = talking.resolution_of(resolution)
    except common.StudioError as exc:
        return {"error": str(exc)}
    draft = None
    if draft_id:
        drafts = _folder("work/drafts")
        draft = _read_json(drafts / f"{draft_id}.json") if JOB_ID.fullmatch(str(draft_id)) else None
        if draft is None or not (drafts / f"{draft_id}.pcm").is_file():
            return {"error": f"there is no voice sample {draft_id!r} here: make it again with voice_sample"}
        text = draft["script"]
        speaker = speaker or draft.get("speaker")
    chosen = _photo_of(speaker) if speaker else None
    if chosen is None:
        people = _speakers()
        if not speaker and len(people) == 1:
            chosen = next(iter(people.values()))
        else:
            sent = [p.name for p in _inbox(PHOTOS)][-5:]
            return {"error": f"who speaks? Presenters here: {', '.join(people) or 'none'}. Photos sent: {', '.join(sent) or 'none'}. Ask the person for a photo: "
                             "it is enough to send it in this chat", "needs_photo": True}
    seconds = float(draft["seconds"]) if draft else len(text.split()) / talking.WORDS_PER_SECOND
    longest = _number("VIDEO_TALKING_SECONDS", 60)
    if seconds > longest * 1.15:
        return {"error": f"this script is about {round(seconds)} seconds and a talking video is at most {int(longest)}: shorten it (about "
                         f"{int(longest * talking.WORDS_PER_SECOND)} words)"}
    if draft:
        cost = round(sum(talking.price(talking.clip_seconds(a, b), quality) for a, b in draft["clips"]), 2)
    else:
        cost = talking.estimate(seconds, quality)
    ai = _ai_for(ai_videos, seconds)
    cost = round(cost + _edit_cost(ai, seconds), 2)
    refused = _over_limit(cost)
    if refused:
        return refused
    if dry_run:
        return {"ok": True, "preview": _t("preview", what=_t("what_talking", name=chosen["name"], seconds=round(seconds), quality=quality), usd=cost), "cost": cost, "ai_videos": ai}
    def work(job: Dict[str, Any]) -> Dict[str, Any]:
        _tidy()
        def step(words: str) -> None:
            job["step"] = words
        def paid(usd: float) -> None:
            with LOCK:
                job["spent"] += usd
        if draft:
            pcm = (_folder("work/drafts") / f"{draft_id}.pcm").read_bytes()
            reel = {"pcm": pcm, "seconds": float(draft["seconds"]), "clips": [tuple(c) for c in draft["clips"]]}
        else:
            step("voice")
            reel = talking.plan(_speak(text, chosen, voice_style))
            paid(reel["seconds"] / 60 * talking.USD_PER_VOICE_MINUTE)
        target = _folder("out") / f"{job['job_id']}.mp4"
        def edited(base: Path, out: Path) -> List[str]:
            problems = _studio("presented").finish(base, text, _lang(), "", ai, where.what, where.frame, _brand(), str(music or "").strip(), out, step, paid)
            return _edit_notes(problems)
        done = talking.make(reel, text, chosen["photo"], scene_prompt, quality, target, step, paid, where.frame, edited)
        os.chmod(target, 0o600)
        return {**done, "file": str(target)}
    name = (draft or {}).get("title") or title or " ".join(text.split()[:6])
    words_of_caption = (draft or {}).get("caption") or caption
    return _run("talking_video", str(name)[:80], cost, work, speaker=chosen["name"], said=text[:1500], caption=str(words_of_caption or "")[:2200] or None, resolution=quality, place=str(place).strip().lower())


def photo_video(photo: str, prompt: str, seconds: Optional[int] = None, resolution: Optional[str] = None, place: Optional[str] = None,
                sound: Optional[bool] = None, title: Optional[str] = None, dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks the request and says what it would make and what it costs."""
    wanted = " ".join(str(prompt or "").split())
    if not wanted:
        return {"error": "a prompt is needed: what happens in the video"}
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("what_photo", seconds=seconds or 5, quality="demo") + _t("demo")}
        return {**contracts.demo("video", "photo_video"), "message": _t("ready") + _t("demo")}
    missing = _needs_higgsfield() or _needs_tools()
    if missing:
        return missing
    talking = _studio("talking")
    common = _studio("common")
    chosen = _photo_of(photo)
    if chosen is None:
        return {"error": f"there is no photo {photo!r} here: library lists the photos sent and the presenters. Ask the person to send one in this chat"}
    length = int(seconds or 5)
    if not 2 <= length <= 30:
        return {"error": "one video from a photo is 2 to 30 seconds"}
    where = _place(place)
    if where is None:
        return _ask_place()
    try:
        quality = _photo_quality(resolution)
        cost = _photo_price(length, quality)
    except common.StudioError as exc:
        return {"error": str(exc)}
    refused = _over_limit(cost)
    if refused:
        return refused
    if dry_run:
        return {"ok": True, "preview": _t("preview", what=_t("what_photo", seconds=length, quality=quality), usd=cost), "cost": cost}
    def work(job: Dict[str, Any]) -> Dict[str, Any]:
        _tidy()
        job["step"] = "video"
        target = _folder("out") / f"{job['job_id']}.mp4"
        made = talking.photo_clip(chosen["photo"], wanted, length, quality, where.frame, target, bool(sound))
        os.chmod(target, 0o600)
        return {"file": str(target), "seconds": made, "spent": cost, "notes": []}
    return _run("photo_video", str(title or " ".join(wanted.split()[:6]))[:80], cost, work, speaker=chosen["name"], said=wanted[:1500], resolution=quality, place=str(place).strip().lower())


# ------------------------------------------------------------------ a long video

def _named_part(start: Optional[float], stop: Optional[float], total: float) -> Tuple[Optional[float], Optional[float], Optional[str]]:
    """The part of the original video a person named: both ends, or one and a minute. (from, to, a refusal)"""
    if start is None and stop is None:
        return None, None, None
    try:
        first = float(start) if start is not None else max(0.0, float(stop) - DEFAULT_EXACT)   # type: ignore[arg-type]
        last = float(stop) if stop is not None else first + DEFAULT_EXACT
    except (TypeError, ValueError):
        return None, None, "from_second and to_second are seconds from the start of the video"
    if total:
        if first >= total:
            return None, None, f"the video is {_clock(total)} long: there is nothing from {_clock(first)}"
        last = min(last, total)
    if last - first < 5:
        return None, None, "that part is too short: say its start and end more exactly"
    return first, last, None


def _probed(url: str) -> Dict[str, Any]:
    known = PROBED.get(url)
    if known and known[0] > time.time() - 600:
        return known[1]
    about = _studio("source").probe_link(url)
    PROBED[url] = (time.time(), about)
    return about


def open_source(source: Optional[str] = None, parts: Optional[List[str]] = None, language: Optional[str] = None, from_second: Optional[float] = None,
                to_second: Optional[float] = None, dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks the request and says what it would do and what it costs."""
    items = [str(x).strip() for x in (parts or []) if str(x).strip()] or ([str(source).strip()] if str(source or "").strip() else [])
    if not items:
        return {"error": "source is a link or a file name from library; parts is several of them, in order, to join into one"}
    if len(items) > MAX_PARTS:
        return {"error": f"at most {MAX_PARTS} parts"}
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("what_source", name=items[0][:60]) + _t("demo")}
        return {**contracts.demo("video", "open_source"), "message": _t("opened") + _t("demo")}
    missing = _needs_ai() or _needs_tools()
    if missing:
        return missing
    src = _studio("source")
    StudioError = _studio("common").StudioError
    files: Dict[str, Path] = {}
    seconds = 0.0
    about: Dict[str, Any] = {}
    try:
        for item in items:
            if item.startswith(("http://", "https://")):
                src.check_link(item)
                if src.is_site(item):
                    about = _probed(item)
                    if about["total"] > src.MAX_SECONDS:
                        return {"error": f"this video is {_clock(about['total'])} long: longer than 3 hours is not taken"}
                    seconds += about["total"] or src.MAX_SECONDS
                else:
                    seconds += src.MAX_SECONDS                   # a file's length is known only once it is here
            else:
                found = _source_file(item)
                if found is None:
                    names = [p.name for p in sorted(_folder("sources").iterdir()) if _source_file(p.name)] + [p.name for p in _inbox(VIDEOS)]
                    return {"error": f"no such video: {item!r}. Here: {', '.join(names[-10:]) or 'nothing'}. A link must be https://"}
                seconds += src.check_video(found)["seconds"]
                files[item] = found
    except StudioError as exc:
        return {"error": str(exc)}
    single_link = items[0] if len(items) == 1 and items[0].startswith("https://") else None
    one_file = seconds if files and len(items) == 1 else 0.0
    first, last, wrong = _named_part(from_second, to_second, float(about.get("total") or 0) if single_link else one_file)
    if wrong:
        return {"error": wrong}
    if first is not None and files and len(items) == 1 and first >= seconds:
        return {"error": f"the video is {_clock(seconds)} long: there is nothing from {_clock(first)}"}
    source_id = hashlib.sha256("\n".join(items).encode("utf-8")).hexdigest()[:16]
    name = (about.get("title") or Path(items[0].split("?")[0].rstrip("/")).name or "video")[:80] + (f" (+{len(items) - 1})" if len(items) > 1 else "")
    known = _opened(source_id)
    if known:
        meta = known["meta"]
        begin, end = float(meta.get("offset") or 0), float(meta.get("offset") or 0) + float(meta.get("seconds") or 0)
        whole = float(meta.get("total") or 0)
        same_speech = not language or str(language)[:5] == meta.get("language")    # written down in the wrong language: asked for again, it is done again
        covered = (first is not None and begin <= first + 1 and end >= (last or 0) - 1) or (first is None and begin <= 0.01 and end >= whole - 1)
        if covered and same_speech:                                         # opened before: nothing to pay, a clip from it costs its own
            if dry_run:
                return {"ok": True, "preview": _t("what_source", name=name), "cost": 0}
            os.utime(known["folder"])
            return {"ok": True, "status": "completed", "job_id": source_id[:12], "source_id": source_id, "title": meta.get("title"), "seconds": meta.get("seconds"),
                    "offset": meta.get("offset"), "total": whole, "channel": meta.get("channel"), "uploaded": meta.get("uploaded"),
                    "sentences": len(known["transcript"]["sentences"]), "speech": bool(known["transcript"]["sentences"]), "cost": 0, "unit": USD, "message": _t("opened")}
    fetched = (last - first + 2 * src.SECTION_PAD) if (first is not None and single_link and src.is_site(single_link)) else seconds
    cost = round(min(fetched, src.MAX_SECONDS * len(items)) / 3600 * src.USD_PER_HOUR, 4)
    refused = _over_limit(cost)
    if refused:
        return refused
    if dry_run:
        return {"ok": True, "preview": _t("preview", what=_t("what_source", name=name), usd=cost), "cost": cost}
    speech = str(language or os.environ.get("VIDEO_LANGUAGE") or _lang())[:5]
    def bring(item: str, folder: Path, section: Optional[Tuple[float, float]] = None) -> Dict[str, Any]:
        """One item here as a file: {path, seconds, offset, url, title, channel, uploaded, total}"""
        if item in files:
            seen = src.check_video(files[item])
            return {"path": str(files[item]), "seconds": seen["seconds"], "offset": 0.0, "url": "a file sent or put on the server", "title": Path(item).stem, "channel": "",
                    "uploaded": "", "total": seen["seconds"]}
        if src.is_site(item):
            return src.download_link(item, folder, section)
        target = folder / "source.mp4"
        try:
            src.fetch(item, target)
        except StudioError as exc:
            if "does not give a video" not in str(exc):
                raise
            return src.download_link(item, folder, section)         # a page yt-dlp may know
        seen = src.check_video(target)
        return {"path": str(target), "seconds": seen["seconds"], "offset": 0.0, "url": item, "title": Path(item.split("?")[0].rstrip("/")).stem or "video",
                "channel": "", "uploaded": "", "total": seen["seconds"]}
    def work(job: Dict[str, Any]) -> Dict[str, Any]:
        final = _folder("work") / source_id
        folder = _folder("work") / f"{source_id}.new"        # what is here stays until the new one is: a refused link costs nothing that was opened
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        job["step"] = "downloading"
        if len(items) == 1:
            section = None
            if first is not None and single_link and src.is_site(single_link):
                total = float(about.get("total") or 0)
                section = (max(0.0, first - src.SECTION_PAD), min(total or float("inf"), (last or 0) + src.SECTION_PAD))
            got = bring(items[0], folder, section)
        else:
            paths: List[Path] = []
            names: List[str] = []
            for i, item in enumerate(items):
                piece = folder / f"part{i}"
                piece.mkdir()
                got = bring(item, piece)
                paths.append(Path(got["path"]))
                names.append(got["title"])
            job["step"] = "joining"
            joined = folder / "source.mp4"
            areas = src.part_areas(paths) if src.mixed_shapes(paths) else None
            length = src.join_parts(paths, joined)
            for i in range(len(items)):
                shutil.rmtree(folder / f"part{i}", ignore_errors=True)
            got = {"path": str(joined), "seconds": length, "offset": 0.0, "url": "joined from: " + ", ".join(items)[:400], "title": f"{names[0]} (+{len(names) - 1})",
                   "channel": "", "uploaded": "", "total": length, "areas": areas}
        inside = str(got["path"]).startswith(str(folder))
        if inside:
            os.chmod(got["path"], 0o600)
        job["step"] = "writing down"
        words = src.transcribe(got["path"], speech)
        _write_json(folder / "transcript.json", {"words": words["words"], "sentences": words["sentences"], "seconds": got["seconds"]})
        shutil.rmtree(final, ignore_errors=True)
        folder.rename(final)
        folder = final
        if inside:
            got["path"] = str(final / Path(got["path"]).name)
        meta = {"name": items[0] if len(items) == 1 else name, "title": got["title"], "channel": got["channel"], "uploaded": got["uploaded"], "url": got["url"],
                "seconds": round(got["seconds"], 1), "total": round(float(got["total"]), 1), "offset": round(float(got["offset"]), 2), "video": got["path"], "language": speech, "areas": got.get("areas")}
        _write_json(folder / "meta.json", meta)
        _tidy(source_id)
        return {"source_id": source_id, "title": got["title"], "seconds": meta["seconds"], "offset": meta["offset"], "channel": got["channel"], "uploaded": got["uploaded"],
                "sentences": len(words["sentences"]), "speech": bool(words["sentences"]), "spent": words["usd"]}
    def safely(job: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return work(job)
        finally:
            shutil.rmtree(_folder("work") / f"{source_id}.new", ignore_errors=True)
    return _run("source", name, cost, safely)


def suggest_clips(source_id: str, from_second: Optional[float] = None, to_second: Optional[float] = None, dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks the request and says what it costs."""
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("what_clips") + _t("demo")}
        return contracts.demo("video", "suggest_clips")
    missing = _needs_ai()
    if missing:
        return missing
    known = _opened(source_id)
    if known is None:
        return {"error": f"no opened video with the id {source_id!r}: open_source first"}
    if not known["transcript"]["sentences"]:
        return {"error": NOBODY_SPEAKS, "needs": "ad_video"}
    offset = float(known["meta"].get("offset") or 0)
    within = None
    if from_second is not None or to_second is not None:
        within = (float(from_second if from_second is not None else offset) - offset,
                  (float(to_second) - offset) if to_second is not None else float(known["transcript"]["seconds"]))
    letters = sum(len(s["text"]) for s in known["transcript"]["sentences"])
    cost = round(0.01 + letters / 4 / 1_000_000 * 0.75, 3)        # the transcript in tokens, at the model's price
    if dry_run:
        return {"ok": True, "preview": _t("preview", what=_t("what_clips"), usd=cost), "cost": cost}
    StudioError = _studio("common").StudioError
    try:
        clips, usd = _studio("montage").suggest_clips(known["transcript"], known["meta"].get("title") or "", known["meta"].get("language") or _lang(), within)
    except StudioError as exc:
        return {"error": str(exc)}
    numbered = [{**c, "clip": i + 1} for i, c in enumerate(clips)]
    _write_json(known["folder"] / "clips.json", numbered)
    return {"source_id": source_id, "clips": [{"clip": c["clip"], "title": c["title"], "hook": c["hook"], "from_second": round(c["from_second"] + offset, 2),
                                               "to_second": round(c["to_second"] + offset, 2), "score": c["score"]} for c in numbered],
            "cost": round(usd, 4), "unit": USD,
            **({} if numbered else {"note": "no moment long enough stood out in it: name a part with from_second and to_second, and cut_clip cuts it"})}


def _kept(opened: Path, wanted: List[str], make: Callable[[List[str]], Tuple[Dict[str, Optional[bytes]], float, Optional[str]]], suffix: str) -> Tuple[Dict[str, Optional[bytes]], float, Optional[str]]:
    """What was paid for once stays with the opened video: a change or another shape of this video does not buy it again."""
    folder = opened / "made"
    folder.mkdir(exist_ok=True)
    path = lambda text: folder / (hashlib.sha256(text.encode("utf-8")).hexdigest()[:16] + suffix)   # noqa: E731
    have: Dict[str, Optional[bytes]] = {text: path(text).read_bytes() for text in wanted if path(text).is_file()}
    new, usd, problem = make([text for text in wanted if text not in have])
    for text, data in new.items():
        if data:
            path(text).write_bytes(data)
    return {**have, **new}, usd, problem


def cut_clip(source_id: str, clip: Optional[int] = None, from_second: Optional[float] = None, to_second: Optional[float] = None,
             notes: Optional[str] = None, ai_video: Optional[bool] = None, place: Optional[str] = None, dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks the request and says what it would make and what it costs."""
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("what_clip", name=clip or "demo", place=(_place(place) or _place("reels")).label) + _t("demo")}
        return {**contracts.demo("video", "cut_clip"), "message": _t("ready") + _t("demo")}
    missing = _needs_ai() or _needs_tools(subtitles=True)
    if missing:
        return missing
    try:
        import PIL  # noqa: F401
    except ImportError:
        return {"error": "Pillow is not installed on this server: ./install.sh --no-setup puts it in"}
    known = _opened(source_id)
    if known is None:
        return {"error": f"no opened video with the id {source_id!r}: open_source first"}
    montage = _studio("montage")
    transcript, meta = known["transcript"], known["meta"]
    if not transcript["sentences"]:
        return {"error": NOBODY_SPEAKS, "needs": "ad_video"}
    offset, length, whole = float(meta.get("offset") or 0), float(meta.get("seconds") or 0), float(meta.get("total") or 0)
    edits_path = known["folder"] / "edits.json"
    edits = _read_json(edits_path, {}) or {}
    made_before = None
    if clip is None and from_second is not None and to_second is not None:    # library gives a made clip's own times: a change to it, not a new part
        try:
            made_before = next((k for k, e in edits.items() if e.get("made") and abs(e["made"][0] - float(from_second)) < 1 and abs(e["made"][1] - float(to_second)) < 1), None)
        except (TypeError, ValueError):
            return {"error": "from_second and to_second are seconds from the start of the video"}
    asked = None
    if made_before and made_before.startswith("clip-"):
        chosen = edits[made_before]["chosen"]
        sentences = [s for s in transcript["sentences"] if chosen["start"] <= s["index"] <= chosen["end"]]
        key = made_before
    elif clip is not None:
        listed = _read_json(known["folder"] / "clips.json", []) or []
        found_clip = next((c for c in listed if str(c.get("clip")) == str(clip)), None)
        if found_clip is None:
            return {"error": f"there is no clip {clip}: suggest_clips gave {len(listed)}"}
        chosen = found_clip
        sentences = [s for s in transcript["sentences"] if chosen["start"] <= s["index"] <= chosen["end"]]
        key = f"clip-{chosen['start']}-{chosen['end']}"
    elif made_before or from_second is not None or to_second is not None:
        if made_before:
            first, last = edits[made_before]["asked"]
            key = made_before
        else:
            first, last, wrong = _named_part(from_second, to_second, whole)
            if wrong or first is None or last is None:
                return {"error": wrong or "from_second and to_second are seconds from the start of the video"}
            if last - first > montage.MAX_EXACT:
                return {"error": f"this part is longer than {montage.MAX_EXACT // 60} minutes: use suggest_clips with from_second and to_second to find the best moments in it"}
            if offset > first + 1 or offset + length < last - 1:
                return {"error": f"only {_clock(offset)}-{_clock(offset + length)} of this video is here: open_source it again with this from_second and to_second", "needs": "open_source"}
            key = f"part-{int(first)}-{int(last)}"
        found = montage.exact_clip(transcript, first - offset, last - offset, offset > 0, offset + length < whole - 0.5)
        if found is None:
            return {"error": f"nothing is said between {_clock(first)} and {_clock(last)}"}
        chosen, sentences = found
        asked = [first, last]
    else:
        return {"error": "say which: a clip number from suggest_clips, or from_second and to_second"}
    speaking = chosen["to_second"] - chosen["from_second"]
    if speaking < MIN_SECONDS:
        return {"error": f"only {speaking:.1f} seconds are said there and a video is at least {MIN_SECONDS}: name a longer part"}
    edit = dict(edits.get(key) or {"notes": [], "ai_video": False})
    wants_ai = edit["ai_video"] if ai_video is None else bool(ai_video)      # once asked for, it stays with this clip until taken away
    place = str(place or edit.get("place") or "").strip().lower()            # a change to a clip stays where it was going
    where = _place(place)
    if where is None:
        return _ask_place()
    cost = _clip_cost(wants_ai)
    refused = _over_limit(cost)
    if refused:
        return refused
    if dry_run:
        return {"ok": True, "preview": _t("preview", what=_t("what_clip", name=chosen.get("title") or key, place=where.label), usd=cost), "cost": cost}
    wish = str(notes or "").strip()[:600]
    if wish:
        edit["notes"] = [*edit["notes"], wish][-5:]
    edit["ai_video"] = wants_ai
    edit["place"] = place
    begin, end = chosen["from_second"] + offset, chosen["to_second"] + offset
    edits[key] = edit
    _write_json(edits_path, edits)
    def work(job: Dict[str, Any]) -> Dict[str, Any]:
        _tidy(source_id)
        job["step"] = "planning"
        if edit.get("plan") and not wish and edit.get("plan_ai") == wants_ai:    # the same clip in another shape: the same edit, nothing to pay
            plan, usd = edit["plan"], 0.0
        else:
            plan, usd = montage.edit_plan(sentences, meta.get("language") or _lang(), "\n".join(edit["notes"]), wants_ai, where.what, edit.get("plan"))
        job["spent"] = usd
        job["title"] = chosen.get("title") or plan["title"] or job["title"]
        job["step"] = "finding the speaker and drawing"
        shots, faces_usd = (edit["shots"], 0.0) if edit.get("shots") else montage.locate_shots(meta["video"], chosen["from_second"], chosen["to_second"])
        job["spent"] += faces_usd
        art, art_usd, art_problem = _kept(known["folder"], [t["image"] for c in plan["cards"] if c["kind"] == "title" for t in c["tiles"] if t.get("image")], montage.illustrate, ".img")
        job["spent"] += art_usd
        ratio = "16:9" if where.frame.landscape else "9:16"
        videos, video_usd, video_problem = _kept(known["folder"], [c["video"] for c in plan["cards"] if c["kind"] == "broll"], lambda wanted: montage.broll_videos(wanted, ratio), f"-{ratio.replace(':', 'x')}.mp4")
        job["spent"] += video_usd
        job["step"] = "rendering"
        target = _folder("out") / f"{job['job_id']}.mp4"
        shown = plan
        if meta.get("areas") and not where.frame.landscape:  # parts of different shapes: a tall part would be tiny in the whole of a wide picture
            shown = {**plan, "sentences": [{**x, "shot": "medium" if x["shot"] == "wide" else x["shot"]} for x in plan["sentences"]]}
        seconds = _studio("render").render_clip(meta["video"], chosen, sentences, shown, shots, target, _brand(), art, videos, where.frame, meta.get("areas"))
        os.chmod(target, 0o600)
        with LOCK:
            latest = _read_json(edits_path, {}) or {}
            latest[key] = {**edit, "plan": plan, "plan_ai": wants_ai, "shots": shots, "chosen": dict(chosen), "asked": asked, "made": [round(begin, 2), round(end, 2)]}
            _write_json(edits_path, latest)
        said = [_t("left_out", why=p) for p in dict.fromkeys(x for x in (art_problem, video_problem) if x)]
        most = _studio("publish").STORY_MAX_SECONDS
        if place == "story" and seconds > most:
            said.append(_t("story_long", seconds=round(seconds), most=most))
        return {"file": str(target), "seconds": round(seconds, 1), "notes": said, "proof": _proof(target)}
    return _run("clip", str(chosen.get("title") or meta.get("title") or key)[:80], cost, work, source=meta.get("title"), url=meta.get("url"), channel=meta.get("channel") or None,
                uploaded=meta.get("uploaded") or None, part=f"{_clock(begin)}-{_clock(end)}", source_id=source_id, from_second=round(begin, 2), to_second=round(end, 2),
                place=place, edit_notes=edit["notes"], said=" ".join(s["text"] for s in sentences)[:1500])


def ad_video(source_id: str, brief: Optional[str] = None, place: Optional[str] = None, seconds: Optional[float] = None, ai_videos: Optional[int] = None,
             notes: Optional[str] = None, voice: Optional[bool] = None, dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks the request and says what it would make and what it costs."""
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("what_ad", place=(_place(place) or _place("reels")).label) + _t("demo")}
        return {**contracts.demo("video", "ad_video"), "message": _t("ready") + _t("demo")}
    missing = _needs_ai() or _needs_tools(subtitles=True)
    if missing:
        return missing
    try:
        import PIL  # noqa: F401
    except ImportError:
        return {"error": "Pillow is not installed on this server: ./install.sh --no-setup puts it in"}
    known = _opened(source_id)
    if known is None:
        return {"error": f"no opened video with the id {source_id!r}: open_source first"}
    advert = _studio("advert")
    meta = known["meta"]
    footage = float(meta.get("seconds") or 0)
    edits_path = known["folder"] / "edits.json"
    edits = _read_json(edits_path, {}) or {}
    edit = dict(edits.get("advert") or {"notes": []})
    wanted = " ".join(str(brief or edit.get("brief") or "").split())[:1500]
    if not wanted:
        return {"error": "say what the advert is for: brief is what the person asked for, in their own words", "needs": "brief"}
    place = str(place or edit.get("place") or "").strip().lower()
    where = _place(place)
    if where is None:
        return _ask_place()
    try:
        ai = max(0, min(_studio("montage").max_brolls(), int(ai_videos if ai_videos is not None else edit.get("ai") or 0)))
        longest = _number("VIDEO_TALKING_SECONDS", 60)
        total = float(seconds or edit.get("seconds") or min(30.0, max(12.0, footage + ai * advert.BROLL_SECONDS)))
    except (TypeError, ValueError):
        return {"error": "seconds and ai_videos are numbers"}
    if total < 5 or total > longest:
        return {"error": f"an advert is 5 to {int(longest)} seconds"}
    if place == "story":
        total = min(total, _studio("publish").STORY_MAX_SECONDS)
    spoken = bool(voice) if voice is not None else bool(edit.get("voice"))      # once asked for, it stays with this advert until taken away
    cost = round(PLAN_USD + ai * BROLL_USD + advert.MUSIC_USD[advert.music_model(total)] + (VOICE_USD if spoken else 0.0), 3)
    refused = _over_limit(cost)
    if refused:
        return refused
    if dry_run:
        return {"ok": True, "preview": _t("preview", what=_t("what_ad", place=where.label), usd=cost), "cost": cost}
    wish = str(notes or "").strip()[:600]
    if wish:
        edit["notes"] = [*edit["notes"], wish][-5:]
    edit.update(brief=wanted, place=place, ai=ai, seconds=total, voice=spoken)
    planned = [wanted, ai, total] + ([True] if spoken else [])                      # an advert from before voices keeps its plan
    edits["advert"] = edit
    _write_json(edits_path, edits)
    def work(job: Dict[str, Any]) -> Dict[str, Any]:
        _tidy(source_id)
        job["step"] = "looking at the footage and writing"
        previous = edit.get("plan")
        if previous and not wish and edit.get("planned") == planned:          # the same advert in another shape: what was planned and paid for stays
            plan, usd = previous, 0.0
        else:
            plan, usd = advert.plan_ad(meta["video"], footage, wanted, meta.get("language") or _lang(), where.what, total, ai, "\n".join(edit["notes"]), previous, meta.get("areas"),
                                       spoken)
        job.update(spent=usd, title=plan["title"] or job["title"])
        said: List[str] = []
        job["step"] = "music"
        def compose(prompts: List[str]) -> Tuple[Dict[str, Optional[bytes]], float, Optional[str]]:
            try:
                made = [advert.make_music(prompt, total) for prompt in prompts]
            except _studio("common").StudioError as exc:
                return {}, 0.0, str(exc)
            return {prompt: data[0] for prompt, data in zip(prompts, made)}, sum(data[1] for data in made), None
        music, music_usd, music_problem = _kept(known["folder"], [plan["music"]], compose, ".mp3")
        job["spent"] += music_usd
        if music_problem:
            said.append(_t("no_music", why=music_problem))
        script = advert.voice_script(plan) if spoken else ""
        pcm: Optional[bytes] = None
        if script:
            job["step"] = "voice"
            language = meta.get("language") or _lang()
            chosen = (os.environ.get("VIDEO_VOICEOVER_VOICE") or advert.VOICEOVER_VOICE) + "|" + (os.environ.get("VIDEO_VOICEOVER_MODEL") or "")
            def speak(keys: List[str]) -> Tuple[Dict[str, Optional[bytes]], float, Optional[str]]:
                if not keys:
                    return {}, 0.0, None
                try:
                    data, usd_voice = advert.make_voice(script, language)
                except _studio("common").StudioError as exc:
                    return {}, 0.0, str(exc)
                return {keys[0]: data}, usd_voice, None
            key = f"{chosen}|{language}|{script}"                                   # another shape or a change of the picture: the same voice, not bought again
            voices, voice_usd, voice_problem = _kept(known["folder"], [key], speak, ".pcm")
            job["spent"] += voice_usd
            pcm = voices.get(key)
            if voice_problem:
                said.append(_t("no_voice", why=voice_problem))
        elif spoken:
            said.append(_t("no_voice", why="the editing model wrote no words for her"))
        job["step"] = "AI videos"
        ratio = "16x9" if where.frame.landscape else "9x16"
        tasks = {f"{scene['prompt']}|{scene['frame_second']}|{ratio}": i for i, scene in enumerate(plan["scenes"]) if scene["kind"] == "ai"}
        def film(keys: List[str]) -> Tuple[Dict[str, Optional[bytes]], float, Optional[str]]:
            def one(key: str) -> Tuple[str, Optional[bytes], float, Optional[str]]:
                try:
                    data, usd_one = advert.make_ai_video(meta["video"], plan["scenes"][tasks[key]], where.frame, meta.get("areas"))
                    return key, data, usd_one, None
                except _studio("common").StudioError as exc:
                    return key, None, 0.0, str(exc)
            with ThreadPoolExecutor(3) as pool:
                results = list(pool.map(one, keys))
            return {r[0]: r[1] for r in results}, sum(r[2] for r in results), next((r[3] for r in results if r[3]), None)
        videos, video_usd, video_problem = _kept(known["folder"], list(tasks), film, ".mp4")
        job["spent"] += video_usd
        if video_problem:
            said.append(_t("no_ai", why=video_problem))
        job["step"] = "rendering"
        clips = {tasks[key]: data for key, data in videos.items() if data}
        target = _folder("out") / f"{job['job_id']}.mp4"
        with tempfile.TemporaryDirectory(prefix="agentco-video-") as folder:
            joined = Path(folder) / "ad.mp4"
            scenes, tempo = plan["scenes"], 1.0
            if pcm:                                                                 # her last words are never cut: a little faster, then the last scene held
                tempo, extra = advert.voice_fit(len(pcm) / 2 / _studio("talking").RATE, sum(scene["seconds"] for scene in scenes))
                most = min(longest, _studio("publish").STORY_MAX_SECONDS) if place == "story" else longest
                extra = min(extra, max(0.0, most - sum(scene["seconds"] for scene in scenes)))
                if extra:
                    scenes = [*scenes[:-1], {**scenes[-1], "seconds": round(scenes[-1]["seconds"] + extra, 2)}]
            length = advert.assemble(meta["video"], scenes, clips, music.get(plan["music"]), where.frame, joined, meta.get("areas"), pcm, tempo)
            sentences, shown = advert.timeline({**plan, "scenes": scenes}, length)
            made_seconds = advert.finish(joined, sentences, shown, length, where.frame, target, _brand())
        os.chmod(target, 0o600)
        with LOCK:
            latest = _read_json(edits_path, {}) or {}
            latest["advert"] = {**edit, "plan": plan, "planned": planned}
            _write_json(edits_path, latest)
        return {"file": str(target), "seconds": round(made_seconds, 1), "notes": said, "caption": plan["caption"] or None, "product": plan["product"], "proof": _proof(target),
                "said": script if pcm else " ".join(scene["text"] for scene in plan["scenes"] if scene["text"])[:1500]}
    return _run("ad", " ".join(wanted.split()[:6])[:80], cost, work, source=meta.get("title"), url=meta.get("url"), source_id=source_id, place=place, edit_notes=edit["notes"])


def job_status(job_id: str, send: Optional[bool] = None) -> Dict[str, Any]:
    """`send`: a finished video goes with the answer. Without it this only tells: asking how it went never sends a video twice."""
    if MODE == "mock":
        return contracts.demo("video", "job_status")
    job = _find_job(job_id)
    if job is None:
        return {"error": f"no work with the id {job_id!r} is known here", "unavailable": True}
    out = {"job_id": job["job_id"], "status": job["status"], "kind": job.get("kind"), "title": job.get("title"), "step": job.get("step"), "seconds": job.get("seconds"),
           "source_id": job.get("source_id"), "sentences": job.get("sentences"), "offset": job.get("offset"), "notes": job.get("notes") or [], "reason": job.get("reason"),
           "said": job.get("said"), "caption": job.get("caption"), "place": job.get("place"), "proof": job.get("proof"), "spent": round(float(job.get("spent") or 0), 4)}
    if send and job.get("file") and Path(job["file"]).is_file():
        out["file"] = job["file"]
    if job["status"] != "in_progress":
        out["notice"] = _notice(job)
    return out


def public_link(job_id: str, story: Optional[bool] = None, dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks that the video is there."""
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("what_link", name=job_id) + _t("demo")}
        return contracts.demo("video", "public_link")
    missing = _needs_higgsfield() or _needs_tools()
    if missing:
        return missing
    job = _find_job(job_id)
    if job is None or not job.get("file") or not Path(job["file"]).is_file():
        return {"error": f"there is no finished video {job_id!r} here (finished videos are kept {int(_number('VIDEO_KEEP_DAYS', 30))} days)"}
    made_for = _place(job.get("place"))
    if made_for and (made_for.frame.landscape or (story and made_for.frame.shape != "9:16")):
        return {"error": f"this video was made for {made_for.label} ({made_for.frame.shape}), which is not the shape of an Instagram {'Story' if story else 'Reel'}: "
                         "cut it again with the place it is going to", "needs": "place"}
    place = "story" if story else "reel"
    links = dict(job.get("links") or {})
    if place in links:
        answer = {"ok": True, "job_id": job_id, "link": links[place]["link"], "seconds": links[place]["seconds"]}
        return {**answer, "preview": _t("what_link", name=job_id)} if dry_run else answer
    if dry_run:
        return {"ok": True, "preview": _t("what_link", name=job_id)}
    common, publish = _studio("common"), _studio("publish")
    try:
        with tempfile.TemporaryDirectory(prefix="agentco-video-") as folder:
            ready = Path(folder) / "ready.mp4"
            if story:
                seconds = publish.story_teaser(Path(job["file"]), ready)
            else:
                publish.prepare_video(Path(job["file"]), ready)
                seconds = float(job.get("seconds") or 0)
            link = common.upload_public(ready.read_bytes(), "video/mp4")
    except common.StudioError as exc:
        return {"error": str(exc)}
    links[place] = {"link": link, "seconds": round(seconds, 1)}
    job["links"] = links
    _save(job)
    return {"ok": True, "job_id": job_id, "link": link, "seconds": round(seconds, 1)}


def _watching() -> Dict[str, Callable[..., Any]]:
    """watch_video and study_video are the video-watch connector's, in this studio's mode: a company has one connector
    for the capability `video`, and with the studio it still watches videos."""
    path = Path(__file__).resolve().parent.parent / "video-watch" / "tools.py"
    if not path.is_file():
        return {}
    before = os.environ.get("VIDEO_WATCH_MODE")
    os.environ["VIDEO_WATCH_MODE"] = MODE
    try:
        spec = importlib.util.spec_from_file_location("connector_video_watch_in_studio", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)  # type: ignore[union-attr]
    finally:
        if before is None:
            os.environ.pop("VIDEO_WATCH_MODE", None)
        else:
            os.environ["VIDEO_WATCH_MODE"] = before
    return {name: getattr(module, "TOOLS")[name] for name in ("watch_video", "study_video")}


TOOLS = {"library": library, "get_cost": get_cost, "set_presenter": set_presenter, "voice_sample": voice_sample, "talking_video": talking_video, "photo_video": photo_video, "product_shot": product_shot, "product_ad": product_ad,
         "open_source": open_source, "suggest_clips": suggest_clips, "cut_clip": cut_clip, "ad_video": ad_video, "job_status": job_status, "public_link": public_link}
TOOLS.update(_watching())


def _told(key: str, r: Any) -> str:
    """What a service said when it refused, never the key."""
    try:
        data = r.json()
        said = (data.get("error") or {}).get("message") if isinstance(data.get("error"), dict) else data.get("error")
    except (ValueError, AttributeError):
        said = ""
    told = f"HTTP {r.status_code}" + (f": {str(said)[:160]}" if said else "")
    return told.replace(key, "…") if key else told



def check_sample(tool: str, args: Dict[str, Any]) -> Any:
    """`agentco check video-studio --real`: how the latest work here went (the contract's job is made up), or why not."""
    if tool != "job_status":
        return args
    try:                                                      # only looks: makes no folder
        jobs = Path(os.environ.get("COMPANY_DIR") or "/nonexistent") / "video" / "jobs"
        made = sorted(jobs.glob("*.json"), key=lambda f: f.stat().st_mtime) if jobs.is_dir() else []
    except OSError:
        made = []
    made = [f.stem for f in made if JOB_ID.fullmatch(f.stem)]
    return {**args, "job_id": made[-1]} if made else "no work has been made here yet"

def probe() -> List[Dict[str, Any]]:
    """`agentco check video-studio --real`: what library() only says is set — Google takes the Gemini key, what is left
    on OpenRouter's balance, and the programs the studio runs here (ffmpeg; yt-dlp when VIDEO_YTDLP is on). Only reads;
    no key is shown."""
    if MODE != "real":
        return []
    import httpx
    rows: List[Dict[str, Any]] = []

    def row(key: str, ok: Optional[bool], detail: str) -> None:
        rows.append({"key": key, "ok": ok, "detail": detail})
    gemini = os.environ.get("GEMINI_API_KEY", "").strip()
    if not gemini:
        row("GEMINI_API_KEY", None, "not set: everything goes through OpenRouter")
    else:
        try:
            r = httpx.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 1},
                          headers={"x-goog-api-key": gemini}, timeout=20)
            row("GEMINI_API_KEY", r.status_code == 200, "Google takes it" if r.status_code == 200 else _told(gemini, r))
        except httpx.HTTPError as exc:
            row("GEMINI_API_KEY", False, f"Google did not answer ({type(exc).__name__})")
    router = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not router:
        row("OPENROUTER_API_KEY", None, "not set: voices and AI videos cannot be made")
    else:
        head = {"Authorization": f"Bearer {router}"}
        try:
            r = httpx.get("https://openrouter.ai/api/v1/credits", headers=head, timeout=20)
            if r.status_code == 200:
                data = r.json().get("data") or {}
                left = float(data.get("total_credits") or 0) - float(data.get("total_usage") or 0)
                row("OPENROUTER_API_KEY", left > 0.05, f"${left:.2f} left on the balance" + (
                    "" if left > 0.05 else ": add credits at openrouter.ai/settings/credits (Gemini does what it can)"))
            else:
                k = httpx.get("https://openrouter.ai/api/v1/key", headers=head, timeout=20)
                row("OPENROUTER_API_KEY", k.status_code == 200,
                    "OpenRouter takes it (its balance is not shown to this key)" if k.status_code == 200 else _told(router, k))
        except (httpx.HTTPError, ValueError) as exc:
            row("OPENROUTER_API_KEY", False, f"OpenRouter did not answer ({type(exc).__name__})")
    row("ffmpeg", bool(shutil.which("ffmpeg")), "installed" if shutil.which("ffmpeg")
        else "not installed here: the studio cannot cut or render a video")
    if (os.environ.get("VIDEO_YTDLP") or "").strip().lower() in ("on", "1", "true", "yes"):
        program = (os.environ.get("VIDEO_YTDLP_PROGRAM") or "yt-dlp").strip()
        found = shutil.which(program) or (Path(program).is_file() and program)
        row("VIDEO_YTDLP", bool(found), f"on, {Path(program).name} found" if found
            else f"on, but {Path(program).name} is not installed here")
    else:
        row("VIDEO_YTDLP", None, "off: links to YouTube, Instagram and TikTok are not downloaded")
    return rows
