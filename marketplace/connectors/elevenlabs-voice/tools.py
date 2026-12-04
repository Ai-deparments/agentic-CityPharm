"""A person's own cloned voice through ElevenLabs' official API (voiceover contract: marketplace/capabilities/voiceover.yaml).

ELEVENLABS_VOICE_MODE=mock  the contract's demo answers, marked "demo": true: no key, nothing sent.
ELEVENLABS_VOICE_MODE=real  the API with ELEVENLABS_API_KEY (header xi-api-key):
  voices          GET /v2/voices (the account's voices) and GET /v1/user/subscription (the characters left, when the key
                  may read it)
  make_recording  POST /v1/text-to-speech/{voice_id}/with-timestamps → mp3 (44.1 kHz, 128 kbit/s) and each character's
                  time (the plain endpoint when the model gives no times). Its trailing silence is cut. It goes to the
                  company's data/kreator/voice folder with its text, its words with their seconds and its exact length,
                  and to the chat as a file to listen to.
  recordings      that folder, the newest first; `file`: one recording with its words and their seconds
  make_sound      POST /v1/sound-generation → a sound effect (a hall's murmur, applause) in data/kreator/sounds, made once
                  per description
What is said is the line in its Uzbek pronunciation (speech.py): the company's names from ELEVENLABS_VOICE_PRONOUNCE
("Demo Academy = Demo Akademiya; …") and abbreviations letter by letter; the approval shows it and keeps it (`spoken`).
ELEVENLABS_VOICE_ID: the voice used when none is named; empty = the account's only clone. ELEVENLABS_VOICE_OTHER_ID: the
ready-made voice of anyone else in a film. ELEVENLABS_VOICE_MODEL: eleven_v4 (default). Settings as measured on a real clone (2026-11-30): stability 0.4, similarity 0.85, style 0, speaker
boost. A key starts with sk_: the long code in ElevenLabs' list of keys is the key's id and is refused here with words.
Money and words, in code: a recording is a write tool (a person approves the exact text), no text above
ELEVENLABS_VOICE_MAX_CHARS (1000) characters, none that is only delivery tags, Uzbek in Latin letters only.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import math
import os
import re
import secrets
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

MODE = os.environ.get("ELEVENLABS_VOICE_MODE", "mock")
BASE = "https://api.elevenlabs.io"
MODEL = "eleven_v4"
LANGUAGES = ("uz", "ru", "en")
MAX_CHARS = 1000
SETTINGS = {"stability": 0.4, "similarity_boost": 0.85, "style": 0.0, "use_speaker_boost": True}
FORMAT = "mp3_44100_128"
BYTES_PER_SECOND = 16000                 # 128 kbit/s: the length when this server has no ffprobe
VIDEO_MIN, VIDEO_MAX = 4, 30             # what a talking video lasts (the creative contract's person_video)
TAG = re.compile(r"\[[^\[\]]{1,40}\]")
CYRILLIC = re.compile(r"[Ѐ-ӿ]")
VOICE_ID = re.compile(r"^[A-Za-z0-9]{10,40}$")


SOUND_MIN, SOUND_MAX = 1, 22             # seconds of one sound effect (ElevenLabs' own limit is 22)
_loaded: Dict[str, Any] = {}


class VoiceError(RuntimeError):
    """`status`: the HTTP status when ElevenLabs refused, else None."""

    def __init__(self, text: str, status: Optional[int] = None):
        super().__init__(text)
        self.status = status


def _speech():
    """speech.py beside this file: the pronunciation and the words' times."""
    if "module" not in _loaded:
        spec = importlib.util.spec_from_file_location("elevenlabs_voice_speech", Path(__file__).with_name("speech.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        _loaded["module"] = module
    return _loaded["module"]


SAY = {
    "preview": {"uz": "{voice} ovozida shu matn aytiladi ({n} belgi, {model}): «{text}»",
                "ru": "Голосом «{voice}» будет сказан этот текст ({n} симв., {model}): «{text}»",
                "en": "This text is said in {voice}'s voice ({n} characters, {model}): “{text}”"},
    "written": {"uz": " (Yozilgani: «{text}». Nomlar va qisqartmalar o'zbekcha o'qiladi.)",
                "ru": " (Написано: «{text}». Названия и сокращения читаются по-узбекски.)",
                "en": " (Written: “{text}”. Names and abbreviations are read the Uzbek way.)"},
    "sound": {"uz": "Ovoz effekti, {sec:g} soniya: {text}", "ru": "Звуковой эффект, {sec:g} с: {text}",
              "en": "A sound effect, {sec:g} s: {text}"},
    "made": {"uz": "Yozuv tayyor: {sec:.2f} soniya, video {video} soniya bo'ladi. Fayl: {file}",
             "ru": "Запись готова: {sec:.2f} с, видео будет {video} с. Файл: {file}",
             "en": "The recording is ready: {sec:.2f} s, the video will be {video} s. File: {file}"},
    "long": {"uz": " Diqqat: gapiruvchi video eng ko'pi {max} soniya, matnni qisqartiring.",
             "ru": " Внимание: говорящее видео не длиннее {max} с, сократите текст.",
             "en": " Note: a talking video is at most {max} s, shorten the text."},
}


def _say(key: str, **values: Any) -> str:
    """In the reader's language: the approver's while an approved call runs, else the company's."""
    from agentco.runtime import acting
    lang = str(acting.language(os.environ.get("COMPANY_LANGUAGE") or "uz") or "uz")
    return SAY[key].get(lang, SAY[key]["uz"]).format(**values)


# ------------------------------------------------------------------ the API

def _key() -> str:
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not key:
        raise VoiceError("ELEVENLABS_API_KEY is not set")
    if not key.startswith("sk_"):
        raise VoiceError("this is not an ElevenLabs API key (a key starts with sk_): the long code in the list of keys is the "
                         "key's ID. Make a new key in ElevenLabs → API Keys → Create API Key and save that")
    return key


def _reason(r: Any) -> str:
    """Why ElevenLabs refused, in its own words."""
    try:
        detail = r.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    if isinstance(detail, dict):
        return str(detail.get("message") or detail.get("status") or "")[:300]
    if isinstance(detail, list) and detail and isinstance(detail[0], dict):
        return str(detail[0].get("msg") or "")[:300]
    return str(detail or "")[:300]


def _ask(method: str, path: str, **kw: Any) -> Any:
    import httpx
    try:
        r = httpx.request(method, BASE + path, headers={"xi-api-key": _key()}, timeout=120, **kw)
    except httpx.HTTPError as exc:
        raise VoiceError(f"ElevenLabs could not be reached: {type(exc).__name__}") from None
    if r.status_code != 200:
        raise VoiceError(f"ElevenLabs HTTP {r.status_code}: {_reason(r) or 'no reason given'}", r.status_code)
    return r


def _settings() -> Dict[str, Any]:
    try:
        longest = int(os.environ.get("ELEVENLABS_VOICE_MAX_CHARS") or MAX_CHARS)
    except ValueError:
        longest = MAX_CHARS
    return {"model": os.environ.get("ELEVENLABS_VOICE_MODEL") or MODEL, "voice": os.environ.get("ELEVENLABS_VOICE_ID", "").strip(),
            "other": os.environ.get("ELEVENLABS_VOICE_OTHER_ID", "").strip(),
            "names": _speech().wordlist(os.environ.get("ELEVENLABS_VOICE_PRONOUNCE", "")),
            "language": os.environ.get("ELEVENLABS_VOICE_LANGUAGE") or "uz", "max": longest}


def _account_voices() -> List[Dict[str, Any]]:
    rows, token = [], None
    for _ in range(5):                                    # 500 voices: far more than a company keeps
        page = _ask("GET", "/v2/voices", params={"page_size": 100, **({"next_page_token": token} if token else {})}).json()
        rows += [v for v in page.get("voices") or [] if v.get("voice_id")]
        token = page.get("next_page_token")
        if not page.get("has_more") or not token:
            break
    standing = _settings()["voice"]
    out = [{"voice_id": v["voice_id"], "name": str(v.get("name") or v["voice_id"]),
            "kind": "clone" if v.get("category") in ("cloned", "professional") else "ready-made"} for v in rows]
    clones = [v for v in out if v["kind"] == "clone"]
    if not standing and len(clones) == 1:
        standing = clones[0]["voice_id"]
    other = _settings()["other"]
    for v in out:
        v["standing"] = v["voice_id"] == standing
        if other and v["voice_id"] == other:
            v["other"] = True
    return sorted(out, key=lambda v: (not v["standing"], v["kind"] != "clone", v["name"].lower()))


def _voice(asked: Optional[str]) -> Dict[str, str]:
    """The voice to speak with: the one named, else the standing one. Its name is for the person who approves."""
    given = str(asked or "").strip() or _settings()["voice"]
    if given and not VOICE_ID.match(given):
        raise VoiceError(f"{given[:60]} is not a voice ID: take one from voiceover:voices")
    listed = _account_voices()
    found = next((v for v in listed if (v["voice_id"] == given if given else v["standing"])), None)
    if found is None:
        clones = ", ".join(v["name"] for v in listed if v["kind"] == "clone") or "none"
        raise VoiceError(f"the voice {given} is not on this ElevenLabs account" if given else
                         f"which voice? Set the standing one (ELEVENLABS_VOICE_ID, Connections → ElevenLabs); clones here: {clones}")
    return found


def _text(text: str, language: Optional[str], spoken: Optional[str] = None) -> Dict[str, str]:
    """The text as it is written and as it will be said, refused where the recording would be wasted."""
    written, cfg = re.sub(r"[ \t]+", " ", str(text or "")).strip(), _settings()
    lang = str(language or cfg["language"]).strip().lower()
    if lang not in LANGUAGES:
        raise VoiceError(f"language is one of {', '.join(LANGUAGES)}")
    said = re.sub(r"[ \t]+", " ", str(spoken or "")).strip() or \
        (_speech().pronounce(written, cfg["names"]) if lang == "uz" else written)
    for given in (written, said):
        if not TAG.sub("", given).strip():
            raise VoiceError("there is nothing to say: the text is empty or only delivery tags")
        if len(given) > cfg["max"]:
            raise VoiceError(f"the text is {len(given)} characters, above the limit of {cfg['max']} "
                             "(ELEVENLABS_VOICE_MAX_CHARS): shorten it")
        if lang == "uz" and CYRILLIC.search(given):
            raise VoiceError("write the Uzbek text in Latin letters: Cyrillic Uzbek spoils the cloned voice")
    return {"text": written, "spoken": said, "language": lang}


# ------------------------------------------------------------------ the recordings on this server

def _folder(name: str = "voice") -> Path:
    root = os.environ.get("COMPANY_DIR")
    if not root:
        raise VoiceError("COMPANY_DIR is not set, so the recording has nowhere to be kept")
    return Path(root) / "data" / "kreator" / name


def _seconds(path: Path) -> float:
    """A recording's exact length: ffprobe's, else from its size (the bit rate is fixed)."""
    import shutil
    import subprocess
    probe = shutil.which("ffprobe")
    if probe:
        try:
            done = subprocess.run([probe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                                  capture_output=True, text=True, timeout=30)
            return float(done.stdout.strip())
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return path.stat().st_size / BYTES_PER_SECOND


def _video_seconds(length: float) -> int:
    return max(VIDEO_MIN, math.ceil(length))


def _say_it(voice_id: str, body: Dict[str, Any]) -> Tuple[bytes, Dict[str, Any]]:
    """The recording and each character's time. A model or plan without times still gives the recording (nothing was said
    by the refused call); any other failure is the answer, never a second paid try."""
    path = f"/v1/text-to-speech/{voice_id}"
    try:
        answer = _ask("POST", f"{path}/with-timestamps", params={"output_format": FORMAT}, json=body).json()
        sound = base64.b64decode(answer.get("audio_base64") or "")
        return sound, answer.get("alignment") or answer.get("normalized_alignment") or {}
    except VoiceError as exc:
        if exc.status not in (400, 404, 405, 422):
            raise
    except ValueError as exc:
        raise VoiceError(f"ElevenLabs sent no audio: {type(exc).__name__}") from None
    r = _ask("POST", path, params={"output_format": FORMAT}, json=body)
    if "json" in (r.headers.get("content-type") or "").lower():
        raise VoiceError(f"ElevenLabs sent no audio: {_reason(r)}")
    return r.content, {}


def _keep(data: bytes, row: Dict[str, Any], timing: Dict[str, Any]) -> Dict[str, Any]:
    """The mp3 and, beside it, what it says and when: the folder is the only record of what was made."""
    from agentco.audio import ffmpeg
    from agentco.runtime.clock import company_now, company_stamp
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{company_now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
    path = folder / f"{name}.mp3"
    path.write_bytes(data)
    speech = _speech()
    speech.trim_tail(path, ffmpeg())
    length = round(_seconds(path), 2)
    timed = speech.words(timing)
    kept = {"file": f"voice/{path.name}", "at": company_stamp(), "seconds": length, "video_seconds": _video_seconds(length), **row,
            "timeline": speech.timeline(timed, length),
            "words": [[w, round(b, 2), round(e, 2)] for w, b, e in speech.as_written(timed, row["text"], _settings()["names"])]}
    (folder / f"{name}.json").write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    return kept


def _demo(tool: str, dry_run: bool = False) -> Dict[str, Any]:
    from agentco import contracts
    if dry_run:
        return {"ok": True, "preview": f"{tool} in demo mode: nothing is said", "demo": True}
    return contracts.demo("voiceover", tool)


# ------------------------------------------------------------------ the contract

def voices() -> Dict[str, Any]:
    """The account's voices, and the characters left this month when the key may read them."""
    if MODE == "mock":
        return _demo("voices")
    try:
        listed = _account_voices()
        try:
            plan = _ask("GET", "/v1/user/subscription").json()
        except VoiceError:                                # a key without the right to read the account still speaks
            plan = {}
    except VoiceError as exc:
        return {"error": str(exc)}
    return {"voices": listed, "model": _settings()["model"], "plan": plan.get("tier"),
            "characters_used": plan.get("character_count"), "characters_limit": plan.get("character_limit")}


def recordings(limit: int = 10, file: Optional[str] = None) -> Dict[str, Any]:
    """The recordings made here, the newest first; `file`: that one alone, with its words and their seconds."""
    if MODE == "mock":
        return _demo("recordings")
    try:
        folder = _folder()
    except VoiceError as exc:
        return {"error": str(exc)}
    wanted = Path(str(file)).stem if file else None
    shown = ("file", "at", "seconds", "video_seconds", "text", "spoken", "language", "voice", "timeline") + (("words",) if wanted else ())
    rows = []
    for f in sorted(folder.glob("*.json"), reverse=True) if folder.is_dir() else []:
        if wanted and f.stem != wanted:
            continue
        try:
            row = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(row, dict) and row.get("file") and f.with_suffix(".mp3").is_file():
            rows.append({k: row[k] for k in shown if row.get(k) is not None})
        if len(rows) >= max(1, min(int(limit or 10), 50)):
            break
    if wanted and not rows:
        return {"error": f"{str(file)[:80]} is not a recording made here: take one from voiceover:recordings"}
    return {"rows": rows}


def make_recording(text: str, voice_id: Optional[str] = None, language: Optional[str] = None, model: Optional[str] = None,
                   spoken: Optional[str] = None, dry_run: bool = False) -> Dict[str, Any]:
    """One approved text in the cloned voice, said the way the approval showed it."""
    if MODE == "mock":
        return _demo("make_recording", dry_run)
    try:
        given = _text(text, language, spoken)
        written, said = given["text"], given["spoken"]
        speaker = _voice(voice_id)
        used = str(model or _settings()["model"]).strip()
        if not re.match(r"^[a-z0-9_]{3,60}$", used):
            raise VoiceError("the model is an ElevenLabs model id, e.g. eleven_v4")
        if dry_run:
            shown = _say("preview", voice=speaker["name"], n=len(said), model=used, text=said)
            if said != written:                           # the pronunciation is approved, not only the words
                shown += _say("written", text=written)
            return {"ok": True, "preview": shown,
                    "pinned": {"voice_id": speaker["voice_id"], "model": used, "language": given["language"], "spoken": said}}
        data, timing = _say_it(speaker["voice_id"], {"text": said, "model_id": used, "voice_settings": SETTINGS,
                                                     "language_code": given["language"]})
        if len(data) < 1000:
            raise VoiceError("ElevenLabs sent no audio")
        kept = _keep(data, {"text": written, "spoken": said, "language": given["language"], "voice": speaker["name"],
                            "voice_id": speaker["voice_id"], "model": used, "characters": len(said)}, timing)
    except VoiceError as exc:
        return {"error": str(exc)}
    from agentco.runtime.media import keep_file
    message = _say("made", sec=kept["seconds"], video=kept["video_seconds"], file=kept["file"])
    if kept["seconds"] > VIDEO_MAX:
        message += _say("long", max=VIDEO_MAX)
    path = _folder() / Path(kept["file"]).name
    return {"ok": True, "file": kept["file"], "seconds": kept["seconds"], "video_seconds": kept["video_seconds"],
            "characters": kept["characters"], "voice": kept["voice"], "timeline": kept["timeline"], "message": message,
            "document": keep_file(path.name, path.read_bytes())}      # sent to the chat, to listen to


def make_sound(text: str, seconds: float = 10, dry_run: bool = False) -> Dict[str, Any]:
    """A sound effect by its description, made once and kept (data/kreator/sounds)."""
    if MODE == "mock":
        return _demo("make_sound", dry_run)
    try:
        said = " ".join(str(text or "").split())
        if not 5 <= len(said) <= 300:
            raise VoiceError("describe the sound in English, 5 to 300 characters")
        length = float(seconds or 10)
        if not SOUND_MIN <= length <= SOUND_MAX:
            raise VoiceError(f"a sound effect is {SOUND_MIN}–{SOUND_MAX} seconds")
        if dry_run:
            return {"ok": True, "preview": _say("sound", sec=length, text=said)}
        folder = _folder("sounds")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"made-{hashlib.sha256(f'{said}|{length:g}'.encode()).hexdigest()[:12]}.mp3"
        again = path.is_file() and path.stat().st_size > 1000
        if not again:
            r = _ask("POST", "/v1/sound-generation", params={"output_format": FORMAT}, json={"text": said, "duration_seconds": length})
            if len(r.content) < 1000 or "json" in (r.headers.get("content-type") or "").lower():
                raise VoiceError(f"ElevenLabs sent no audio: {_reason(r)}")
            path.write_bytes(r.content)
    except VoiceError as exc:
        return {"error": str(exc)}
    return {"ok": True, "file": f"sounds/{path.name}", "seconds": round(_seconds(path), 2), "again": again}


TOOLS = {f.__name__: f for f in (voices, recordings, make_recording, make_sound)}
