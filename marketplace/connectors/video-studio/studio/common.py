"""What the studio's parts share: its error, ffmpeg and OpenRouter's official API. No shell anywhere, and no error ever
carries a key."""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple

from agentco.audio import ffmpeg as ffmpeg_program

import httpx

OPENROUTER = "https://openrouter.ai/api/v1"
HIGGSFIELD = "https://api.higgsfield.ai"
TITLE = "Agent Company video studio"
TRANSIENT = (429, 500, 502, 503, 504)
NO_CREDIT = "the OpenRouter balance is too low: top it up at openrouter.ai/settings/credits"
NO_FFMPEG = ("ffmpeg is not installed on this server (sudo apt-get install -y ffmpeg; macOS: brew install ffmpeg-full, "
             "then AGENTCO_FFMPEG=/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg in .env)")
NO_LIBASS = ("this ffmpeg cannot draw subtitles (no libass; Linux's has it. macOS: brew install ffmpeg-full, then "
             "AGENTCO_FFMPEG=/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg in .env)")

_filters: Dict[str, str] = {}                    # ffmpeg path → its list of filters (asked once)


class StudioError(RuntimeError):
    """A failure the agent can tell a person: what happened and what to do."""


def env_number(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return default


# ------------------------------------------------------------------ ffmpeg

def has_ffmpeg() -> bool:
    return ffmpeg_program() is not None


def has_libass() -> bool:
    """Whether this ffmpeg has the `subtitles` filter (Linux's does; Homebrew's plain one does not)."""
    exe = ffmpeg_program()
    if exe is None:
        return False
    if exe not in _filters:
        try:
            _filters[exe] = subprocess.run([exe, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.SubprocessError):
            _filters[exe] = ""
    return bool(re.search(r"\ssubtitles\s", _filters[exe]))


def run_ffmpeg(args: List[str], cwd: Optional[str] = None, timeout: float = 1800) -> None:
    exe = ffmpeg_program()
    if exe is None:
        raise StudioError(NO_FFMPEG)
    try:
        done = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", *args], cwd=cwd, capture_output=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        raise StudioError(f"ffmpeg took longer than {int(timeout // 60)} minutes") from None
    if done.returncode != 0:
        lines = done.stderr.decode("utf-8", "replace").strip().splitlines() or ["failed"]
        raise StudioError(f"ffmpeg: {lines[-1][:300]}")


def filter_log(args: List[str], timeout: float = 900) -> str:
    """What a filter that only looks (silencedetect, showinfo) wrote, for reading its findings."""
    exe = ffmpeg_program()
    if exe is None:
        raise StudioError(NO_FFMPEG)
    try:
        return subprocess.run([exe, "-hide_banner", *args, "-f", "null", "-"], capture_output=True, text=True,
                              errors="replace", timeout=timeout).stderr
    except subprocess.TimeoutExpired:
        raise StudioError(f"ffmpeg took longer than {int(timeout // 60)} minutes") from None


def _ffprobe() -> str:
    exe = ffmpeg_program()
    if exe is None:
        raise StudioError(NO_FFMPEG)
    beside = re.sub(r"ffmpeg$", "ffprobe", exe)
    found = beside if beside != exe and os.path.isfile(beside) else shutil.which("ffprobe")
    if not found:
        raise StudioError("ffprobe is not installed on this server: it comes with ffmpeg")
    return found


def probe(path: str) -> Dict[str, Any]:
    """{seconds, width, height}, as the picture is shown: a phone's tall video is stored wide with a rotation, and ffmpeg turns it upright.
    Width and height are 0 when the file has no video."""
    try:
        done = subprocess.run([_ffprobe(), "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height:stream_side_data=rotation:stream_tags=rotate",
                               "-of", "json", path], capture_output=True, text=True, timeout=120)
        data = json.loads(done.stdout or "{}")
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise StudioError(f"this file could not be read as a video ({type(exc).__name__})") from None
    video = next((s for s in data.get("streams") or [] if s.get("codec_type") == "video"), {})
    try:
        seconds = float((data.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        seconds = 0.0
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    turned = next((d.get("rotation") for d in video.get("side_data_list") or [] if d.get("rotation") is not None), (video.get("tags") or {}).get("rotate"))
    try:
        if round(float(turned or 0)) % 180 == 90:
            width, height = height, width
    except (TypeError, ValueError):
        pass
    return {"seconds": seconds, "width": width, "height": height}


def _starts_playing_at_once(path: str) -> bool:
    """True when the MP4's index (moov) comes before its media (mdat): it plays while it downloads, and Telegram shows it as a video."""
    with open(path, "rb") as f:
        while True:
            head = f.read(8)
            if len(head) < 8:
                return False
            size, kind = int.from_bytes(head[:4], "big"), head[4:]
            if kind == b"moov":
                return True
            if kind == b"mdat":
                return False
            if size == 1:                                   # a 64-bit size follows
                size = int.from_bytes(f.read(8), "big") - 8
            elif size < 8:                                  # 0 = to the end of the file: no index after it
                return False
            f.seek(size - 8, os.SEEK_CUR)


def measure(path: str) -> Dict[str, Any]:
    """The proof a finished video is what it should be, measured on the file itself and never taken from what was asked:
    {seconds, width, height, fps, lufs, true_peak, faststart}. lufs (integrated, EBU R128) and true_peak (dBTP) are None
    without sound."""
    seen = probe(path)
    try:
        done = subprocess.run([_ffprobe(), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate", "-of", "csv=p=0", path],
                              capture_output=True, text=True, timeout=120)
        top, _, bottom = (done.stdout.strip().splitlines() or ["0/1"])[0].partition("/")
        fps = round(float(top) / float(bottom or 1), 2)
    except (OSError, subprocess.SubprocessError, ValueError, ZeroDivisionError):
        fps = 0.0
    lufs = peak = None
    if "audio" in streams_of(path):
        summary = filter_log(["-i", path, "-vn", "-af", "ebur128=peak=true"]).rpartition("Summary:")[2]
        found = re.search(r"\bI:\s+(-?[\d.]+|-inf)\s+LUFS", summary)
        top_peak = re.search(r"Peak:\s+(-?[\d.]+|-inf)\s+dBFS", summary)
        lufs = float(found.group(1)) if found and found.group(1) != "-inf" else None
        peak = float(top_peak.group(1)) if top_peak and top_peak.group(1) != "-inf" else None
    return {"seconds": round(seen["seconds"], 2), "width": seen["width"], "height": seen["height"], "fps": int(fps) if fps == int(fps) else fps,
            "lufs": lufs, "true_peak": peak, "faststart": _starts_playing_at_once(path)}


def streams_of(path: str) -> List[str]:
    """What is in a file: "video", "audio"."""
    try:
        done = subprocess.run([_ffprobe(), "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", path], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return []
    return [line.strip().strip(",") for line in done.stdout.splitlines() if line.strip()]


def silences(path: str, noise_db: int = -35, min_seconds: float = 0.3) -> List[Tuple[float, float]]:
    log = filter_log(["-i", path, "-af", f"silencedetect=noise={noise_db}dB:d={min_seconds}"])
    out: List[Tuple[float, float]] = []
    start: Optional[float] = None
    for line in log.splitlines():
        s, e = re.search(r"silence_start: ([\d.]+)", line), re.search(r"silence_end: ([\d.]+)", line)
        if s:
            start = float(s.group(1))
        if e and start is not None:
            out.append((start, float(e.group(1))))
            start = None
    return out


def ass_time(seconds: float) -> str:
    cs = max(0, round(seconds * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def ass_clean(text: str) -> str:
    """{, } and \\ are subtitle commands; a transcript's or a person's words never carry any."""
    return re.sub(r"[{}\\\n\r]", "", str(text or ""))


# ------------------------------------------------------------------ OpenRouter

def _key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise StudioError("OPENROUTER_API_KEY is missing in .env")
    return key


def _headers() -> Dict[str, str]:
    return {"Authorization": f"Bearer {_key()}", "Content-Type": "application/json", "X-Title": TITLE}


def said(response: Any) -> str:
    """What a refused call said, short, without a key."""
    try:
        text = str((response.json().get("error") or {}).get("message") or "")
    except (ValueError, AttributeError):
        text = ""
    for name in ("OPENROUTER_API_KEY", "GEMINI_API_KEY"):
        key = os.environ.get(name)
        text = text.replace(key, "***") if key else text
    return text[:200]


def has_ai() -> bool:
    """A key the studio's models can be asked with: OpenRouter's, or Gemini's for all but voices and AI videos."""
    return bool(os.environ.get("OPENROUTER_API_KEY") or os.environ.get("GEMINI_API_KEY"))


def openrouter(method: str, path: str, body: Any = None, timeout: float = 180) -> Any:
    """One call. A balance too low is said at once, unless Gemini's key may take the call instead (studio/gemini.py);
    other refusals are the caller's to read."""
    from . import gemini
    if gemini.chosen():
        return gemini.call(method, path, body, timeout)
    r = httpx.request(method, f"{OPENROUTER}/{path}", json=body, headers=_headers(), timeout=timeout)
    if r.status_code == 402:
        if gemini.no_credit_on_openrouter():
            return gemini.call(method, path, body, timeout)
        raise StudioError(NO_CREDIT)
    return r


def cost_of(answer: Dict[str, Any]) -> float:
    try:
        return float((answer.get("usage") or {}).get("cost") or 0)
    except (TypeError, ValueError):
        return 0.0


def chat_json(model: str, messages: List[Dict[str, Any]], name: str, schema: Dict[str, Any], temperature: float = 0.3,
              timeout: float = 180) -> Tuple[Dict[str, Any], float]:
    """A chat completion answered in a fixed JSON shape: (the answer, what it cost). Three tries. The values are still
    checked by whoever reads them: the words it read come from a long video, never trusted."""
    body = {"model": model, "messages": messages, "temperature": temperature,
            "response_format": {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}},
            "provider": {"data_collection": "deny", "require_parameters": True}}
    last = ""
    for attempt in range(1, 4):
        try:
            r = openrouter("POST", "chat/completions", body, timeout)
            if r.status_code < 400:
                answer = r.json()
                return json.loads(answer["choices"][0]["message"]["content"]), cost_of(answer)
            last = f"{r.status_code} {said(r)}"
        except StudioError:
            raise
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            last = type(exc).__name__
        if attempt < 3:
            time.sleep(3 * attempt)
    raise StudioError(f"the editing model did not answer ({last})")


def video_job(body: Dict[str, Any], every: float, patience: float, step: Any = None) -> Tuple[bytes, float]:
    """OpenRouter's video API: sent, its state asked until done, the file fetched. (the video, its cost; 0 when not said)."""
    r = openrouter("POST", "videos", body, 120)
    try:
        job = r.json()
    except ValueError:
        job = {}
    if r.status_code >= 400 or not job.get("id"):
        raise StudioError(f"the video model did not take it ({r.status_code}: {said(r)})")
    started = time.time()
    while time.time() - started < patience:
        time.sleep(every)
        try:
            polled = openrouter("GET", f"videos/{job['id']}", None, 30)
            if polled.status_code >= 400:
                continue                                # a passing error: the next time
            state = polled.json()
        except (httpx.HTTPError, ValueError):
            continue
        if state.get("status") == "completed":
            try:
                got = openrouter("GET", f"videos/{job['id']}/content", None, 180)
            except httpx.HTTPError as exc:
                raise StudioError(f"the finished video could not be fetched ({type(exc).__name__})") from None
            if got.status_code >= 400:
                raise StudioError(f"the finished video could not be fetched ({got.status_code})")
            return got.content, cost_of(state)
        if state.get("status") in ("failed", "cancelled", "expired"):
            raise StudioError(f"the video model said {state['status']}: {json.dumps(state.get('error') or '')[:160]}")
    raise StudioError(f"the video model did not finish in {int(patience // 60)} minutes")


def chat_text(model: str, messages: List[Dict[str, Any]], timeout: float = 180) -> Tuple[str, float]:
    """A plain chat completion: (its words, what it cost)."""
    r = openrouter("POST", "chat/completions", {"model": model, "messages": messages, "temperature": 0,
                                                "provider": {"data_collection": "deny"}}, timeout)
    if r.status_code >= 400:
        raise StudioError(f"the model did not answer ({r.status_code}: {said(r)})")
    answer = r.json()
    return str((answer.get("choices") or [{}])[0].get("message", {}).get("content") or ""), cost_of(answer)


def edit_image(model: str, image: bytes, content_type: str, instruction: str, ratio: str = "9:16", more: Optional[List[Tuple[bytes, str]]] = None) -> Tuple[bytes, float]:
    """An image model's edit of a picture, with `more` pictures to use in it: (the new picture, what it cost)."""
    pictures = [{"type": "image_url", "image_url": {"url": f"data:{kind};base64,{base64.b64encode(data).decode('ascii')}"}} for data, kind in [(image, content_type), *(more or [])]]
    r = openrouter("POST", "chat/completions", {
        "model": model, "modalities": ["image", "text"], "image_config": {"aspect_ratio": ratio}, "provider": {"data_collection": "deny"},
        "messages": [{"role": "user", "content": [*pictures, {"type": "text", "text": instruction}]}]}, 180)
    if r.status_code >= 400:
        raise StudioError(f"the picture could not be changed ({r.status_code}: {said(r)})")
    answer = r.json()
    try:
        url = answer["choices"][0]["message"]["images"][0]["image_url"]["url"]
        return base64.b64decode(url.split(",", 1)[1]), cost_of(answer)
    except (KeyError, IndexError, TypeError, ValueError):
        raise StudioError("the picture could not be changed: the model gave none back") from None


# ------------------------------------------------------------------ Higgsfield

def higgsfield_pair() -> Tuple[str, str]:
    """The key's two halves, as two names or as Higgsfield's own console gives them: HF_CREDENTIALS=id:secret. Empty when not set."""
    key_id, secret = os.environ.get("HIGGSFIELD_KEY_ID") or "", os.environ.get("HIGGSFIELD_KEY_SECRET") or ""
    if key_id and secret:
        return key_id, secret
    joined, _, rest = (os.environ.get("HF_CREDENTIALS") or "").strip().partition(":")
    return (joined, rest) if joined and rest else ("", "")


def _higgsfield_keys() -> Tuple[str, str]:
    key_id, secret = higgsfield_pair()
    if not key_id or not secret:
        raise StudioError("HIGGSFIELD_KEY_ID and HIGGSFIELD_KEY_SECRET are missing in .env (console.higgsfield.ai → API keys)")
    return key_id, secret


def higgsfield_video(model: str, body: Dict[str, Any], patience: float = 20 * 60, every: float = 5) -> Tuple[bytes, str]:
    """One generation on Higgsfield's own API: sent, its state asked until done, the file fetched. (the video, its
    request id). Only a generation that was taken and then failed says "failed" in its error: it may be sent again."""
    key_id, secret = _higgsfield_keys()
    headers = {"Authorization": f"Key {key_id}:{secret}", "Content-Type": "application/json"}
    def hide(text: Any) -> str:
        return str(text or "").replace(secret, "***").replace(key_id, "***")[:300]
    try:
        r = httpx.request("POST", f"{HIGGSFIELD}/{model}", json=body, headers=headers, timeout=120)
    except httpx.HTTPError as exc:
        raise StudioError(f"Higgsfield did not answer ({type(exc).__name__})") from None
    if r.status_code == 401:
        raise StudioError("Higgsfield did not accept the key (HIGGSFIELD_KEY_ID / HIGGSFIELD_KEY_SECRET in .env)")
    if r.status_code == 403:
        raise StudioError("the Higgsfield balance is too low: top it up at console.higgsfield.ai")
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail")
        except (ValueError, AttributeError):
            detail = ""
        raise StudioError(f"Higgsfield refused it ({r.status_code}: {hide(detail)})")
    state = r.json()
    request = str(state.get("request_id") or "")
    started = time.time()
    while state.get("status") not in ("completed", "failed", "nsfw", "canceled"):
        if time.time() - started > patience:
            raise StudioError(f"the video did not come in {int(patience // 60)} minutes (request {request})")
        time.sleep(every)
        try:
            polled = httpx.request("GET", f"{HIGGSFIELD}/requests/{request}/status", headers=headers, timeout=30)
        except httpx.HTTPError:
            continue
        if polled.status_code >= 400:
            continue                                    # a passing error: the next time
        state = polled.json()
    if state.get("status") == "nsfw":
        raise StudioError(f"this did not pass Higgsfield's moderation, so no video was made (request {request})")
    url = (state.get("video") or {}).get("url") if isinstance(state.get("video"), dict) else None
    if state.get("status") != "completed" or not url:
        raise StudioError(f"the generation failed at Higgsfield ({state.get('status')}, request {request})")
    try:
        got = httpx.request("GET", url, timeout=180)
    except httpx.HTTPError as exc:
        raise StudioError(f"the finished video could not be fetched ({type(exc).__name__})") from None
    if got.status_code >= 400:
        raise StudioError(f"the finished video could not be fetched ({got.status_code})")
    return got.content, request


def upload_public(data: bytes, content_type: str) -> str:
    """A file on Higgsfield's CDN, for what fetches from a public link (the video model, Instagram). The company's own
    Higgsfield keys; free. Anyone with the link can read the file."""
    key_id, secret = _higgsfield_keys()
    try:
        link = httpx.request("POST", f"{HIGGSFIELD}/files/generate-upload-url", json={"content_type": content_type},
                             headers={"hf-api-key": key_id, "hf-secret": secret, "Content-Type": "application/json"}, timeout=60)
        if link.status_code >= 400:
            raise StudioError(f"Higgsfield gave no upload address ({link.status_code})")
        target = link.json()
        put = httpx.request("PUT", target["upload_url"], content=data,
                            headers=target.get("upload_headers") or {"Content-Type": content_type}, timeout=300)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise StudioError(f"the file could not be uploaded ({type(exc).__name__})") from None
    if put.status_code >= 400:
        raise StudioError(f"the file could not be uploaded ({put.status_code})")
    return str(target["public_url"])
