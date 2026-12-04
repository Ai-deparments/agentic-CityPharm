"""The studio's work through Google's Gemini API, for a company whose OpenRouter cannot take it (docs/video.md → On the
Gemini key): VIDEO_AI=gemini always; by itself when OPENROUTER_API_KEY is not set, or for ten minutes after OpenRouter
said its balance is too low, while GEMINI_API_KEY is set. VIDEO_AI=openrouter never.

What goes there, asked the way OpenRouter is asked and answered in OpenRouter's shape, so the studio's parts do not change:
- writing down (gemini-3.5-transcribe, every word with its own start and end, the language named);
- plans, choosing the moments and looking at frames (gemini-3.8-flash, Gemini's OpenAI-compatible chat endpoint);
- pictures and changed pictures (gemini-3.1-flash-lite-image, about $0.034 a picture).
Voices and AI videos are OpenRouter's alone: asked here, they are refused in words, and a clip still comes without them.
Costs are worked out from the tokens Gemini counts, at its prices (ai.google.dev/gemini-api/docs/pricing, read
2026-11-07). No error ever carries the key."""

from __future__ import annotations

import base64
import os
import re
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

GEMINI = "https://generativelanguage.googleapis.com/v1beta"
CHAT_MODEL = "gemini-3.8-flash"
IMAGE_MODEL = "gemini-3.1-flash-lite-image"
STT_MODEL = "gemini-3.5-transcribe"
PRICES = {                                   # USD a million tokens: (input, output with thinking, output as a picture)
    "gemini-3.8-flash": (0.75, 3.75, 0.0),
    "gemini-3.5-flash": (0.75, 3.75, 0.0),
    "gemini-3.5-flash-lite": (0.30, 2.50, 0.0),
    "gemini-3.5-transcribe": (2.00, 12.00, 0.0),
    "gemini-3.1-flash-lite-image": (0.25, 1.50, 30.00),
    "gemini-3.1-flash-image": (0.50, 3.00, 60.00),
}
LANGUAGES = {"uz": "uz-UZ", "ru": "ru-RU", "en": "en-US", "kk": "kk-KZ", "tg": "tg-TJ", "tr": "tr-TR"}
ONLY_OPENROUTER = {"videos": "AI videos are made only through OpenRouter: its key and balance (openrouter.ai/settings/credits)",
                   "audio/speech": "voices are made only through OpenRouter: its key and balance (openrouter.ai/settings/credits)"}
_UNTIL = [0.0]                               # OpenRouter said its balance is too low: Gemini until then
PIECE_SECONDS = 240                          # writing down takes ~25 tokens a second; a Tier 1 key 10,000 a minute (VIDEO_GEMINI_STT_SECONDS)
WAIT = re.compile(r"retry in ([0-9.]+)\s*s|retryDelay\W+([0-9.]+)s", re.I)


def ready() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY"))


def chosen() -> bool:
    """Whether this call goes to Gemini rather than OpenRouter."""
    want = str(os.environ.get("VIDEO_AI") or "").strip().lower()
    if want == "openrouter" or not ready():
        return False
    return want == "gemini" or not os.environ.get("OPENROUTER_API_KEY") or time.time() < _UNTIL[0]


def no_credit_on_openrouter() -> bool:
    """OpenRouter refused for its balance: the next ten minutes go to Gemini, when it may. True when this call may too."""
    if not ready() or str(os.environ.get("VIDEO_AI") or "").strip().lower() == "openrouter":
        return False
    _UNTIL[0] = time.time() + 600
    return True


def hide(text: Any) -> str:
    key = os.environ.get("GEMINI_API_KEY")
    text = str(text or "")
    return text.replace(key, "***") if key else text


def _answer(status: int, payload: Dict[str, Any], method: str, path: str) -> httpx.Response:
    return httpx.Response(status, json=payload, request=httpx.Request(method, f"{GEMINI}/{path}"))


def _refused(status: int, message: str, method: str, path: str) -> httpx.Response:
    return _answer(status, {"error": {"message": hide(message)[:300]}}, method, path)


def _model(asked: Any, kind: str) -> str:
    own = {"chat": os.environ.get("VIDEO_GEMINI_MODEL"), "image": os.environ.get("VIDEO_GEMINI_IMAGE_MODEL"),
           "stt": os.environ.get("VIDEO_GEMINI_STT_MODEL")}[kind]
    if own:
        return own
    name = str(asked or "")
    name = name.split("/", 1)[1] if name.startswith("google/") else ""
    if kind == "image":
        return name if name.startswith("gemini-") and "image" in name else IMAGE_MODEL
    if kind == "stt":
        return STT_MODEL
    return name if name.startswith("gemini-") and "image" not in name and "tts" not in name else CHAT_MODEL


def _price(model: str) -> Tuple[float, float, float]:
    return PRICES.get(model) or PRICES[CHAT_MODEL]


def _headers() -> Dict[str, str]:
    return {"x-goog-api-key": os.environ.get("GEMINI_API_KEY") or "", "Content-Type": "application/json"}


def _post(path: str, body: Dict[str, Any], timeout: float, bearer: bool = False) -> httpx.Response:
    """One call; a rate limit (429) is waited out as Gemini says (a key's tokens a minute), up to eight times."""
    headers = {"Authorization": f"Bearer {os.environ.get('GEMINI_API_KEY') or ''}", "Content-Type": "application/json"} if bearer else _headers()
    for attempt in range(8):
        r = httpx.request("POST", f"{GEMINI}/{path}", json=body, headers=headers, timeout=timeout)
        if r.status_code != 429 or attempt == 7:
            return r
        found = WAIT.search(str(getattr(r, "text", "") or ""))
        wait = float(next(g for g in found.groups() if g)) if found else 15.0 * (attempt + 1)
        time.sleep(min(wait + 1, 75))
    return r


def _passed_on(r: httpx.Response, method: str, path: str) -> httpx.Response:
    """Gemini's refusal in OpenRouter's shape ({"error": {"message"}}), the key hidden."""
    try:
        data = r.json()
        data = data[0] if isinstance(data, list) and data else data
        message = str((data.get("error") or {}).get("message") or "")
    except (ValueError, AttributeError):
        message = ""
    return _refused(r.status_code, message or f"Gemini answered {r.status_code}", method, path)


# ------------------------------------------------------------------ writing down

def _seconds(value: Any) -> float:
    try:
        return float(str(value or "0").rstrip("s"))
    except ValueError:
        return 0.0


def piece_seconds() -> float:
    try:
        return max(30.0, float(os.environ.get("VIDEO_GEMINI_STT_SECONDS") or PIECE_SECONDS))
    except ValueError:
        return float(PIECE_SECONDS)


def _pieces(data: str, kind: str) -> List[Tuple[float, str]]:
    """A piece longer than a key may send in a minute, cut into pieces that fit: [(its start, base64)]. Not readable: as it is."""
    from .common import probe, run_ffmpeg
    longest = piece_seconds()
    try:
        with tempfile.TemporaryDirectory(prefix="agentco-gemini-") as folder:
            whole = os.path.join(folder, f"whole.{kind}")
            with open(whole, "wb") as f:
                f.write(base64.b64decode(data))
            seconds = float(probe(whole)["seconds"] or 0)
            if seconds <= longest + 10:
                return [(0.0, data)]
            out, start = [], 0.0
            while start < seconds - 0.5:
                piece = os.path.join(folder, f"p{len(out)}.{kind}")
                run_ffmpeg(["-ss", f"{start:.3f}", "-to", f"{min(seconds, start + longest):.3f}", "-i", whole, "-c", "copy", piece])
                with open(piece, "rb") as f:
                    out.append((start, base64.b64encode(f.read()).decode("ascii")))
                start += longest
            return out
    except Exception:  # noqa: BLE001 — what cannot be measured goes as it came
        return [(0.0, data)]


def _transcribe(body: Dict[str, Any], timeout: float) -> httpx.Response:
    audio = body.get("input_audio") or {}
    kind = str(audio.get("format") or "mp3")
    words: List[Dict[str, Any]] = []
    texts: List[str] = []
    cost = 0.0
    for start, data in _pieces(str(audio.get("data") or ""), kind):
        said = _transcribe_one(body, data, kind, timeout)
        if isinstance(said, httpx.Response):
            return said
        words += [{**w, "start": w["start"] + start, "end": w["end"] + start} for w in said["words"]]
        texts.append(said["text"])
        cost += said["cost"]
    return _answer(200, {"text": " ".join(t for t in texts if t), "words": words, "usage": {"cost": round(cost, 6)}}, "POST", "audio/transcriptions")


def _transcribe_one(body: Dict[str, Any], data_b64: str, kind: str, timeout: float) -> Any:
    """One piece: {words, text, cost}, or Gemini's refusal as a response."""
    model = _model(body.get("model"), "stt")
    config: Dict[str, Any] = {"mode": {"type": "verbatim", "timestamp_granularities": ["word"]}}
    code = LANGUAGES.get(str(body.get("language") or "")[:2].lower())
    if code:
        config["language_codes"] = [code]
    request = {"model": f"models/{model}", "input": [{"type": "audio", "data": data_b64, "mime_type": f"audio/{kind}"}],
               "generation_config": {"transcription_config": config}}
    r = _post("interactions", request, timeout)
    if r.status_code >= 400:
        return _passed_on(r, "POST", "audio/transcriptions")
    data = r.json()
    started = time.time()
    while data.get("status") not in ("completed", "failed", "cancelled") and data.get("id") and time.time() - started < timeout:
        time.sleep(3)                                       # a long piece may be answered later: asked again
        polled = httpx.request("GET", f"{GEMINI}/interactions/{data['id']}", headers=_headers(), timeout=60)
        if polled.status_code < 400:
            data = polled.json()
    if data.get("status") != "completed":
        return _refused(502, f"the writing down did not finish ({data.get('status') or 'no answer'})", "POST", "audio/transcriptions")
    words: List[Dict[str, Any]] = []
    texts: List[str] = []
    for step in data.get("steps") or []:
        for part in step.get("content") or []:
            if part.get("text"):
                texts.append(str(part["text"]))
            for note in part.get("annotations") or []:
                said = str(note.get("text") or "").strip()
                if note.get("type") == "word_info" and said:
                    words.append({"word": said, "start": _seconds(note.get("start_offset")), "end": _seconds(note.get("end_offset"))})
    usage = data.get("usage") or {}
    price = _price(model)
    cost = (float(usage.get("total_input_tokens") or 0) * price[0] + float(usage.get("total_output_tokens") or 0) * price[1]) / 1e6
    return {"words": words, "text": " ".join(texts), "cost": cost}


# ------------------------------------------------------------------ chat and pictures

def _chat(body: Dict[str, Any], timeout: float) -> httpx.Response:
    model = _model(body.get("model"), "chat")
    request = {k: v for k, v in body.items() if k not in ("provider", "modalities", "image_config", "transforms", "usage")}
    request["model"] = model
    r = _post("openai/chat/completions", request, timeout, bearer=True)
    if r.status_code >= 400:
        return _passed_on(r, "POST", "chat/completions")
    data = r.json()
    usage = data.get("usage") or {}
    prompt = float(usage.get("prompt_tokens") or 0)
    total = float(usage.get("total_tokens") or 0)
    output = max(total - prompt, float(usage.get("completion_tokens") or 0))      # thinking counts as output
    price = _price(model)
    data["usage"] = {**usage, "cost": round((prompt * price[0] + output * price[1]) / 1e6, 6)}
    return _answer(200, data, "POST", "chat/completions")


def _parts(content: Any) -> List[Dict[str, Any]]:
    if isinstance(content, str):
        return [{"text": content}]
    parts: List[Dict[str, Any]] = []
    for item in content or []:
        if item.get("type") == "text":
            parts.append({"text": str(item.get("text") or "")})
        elif item.get("type") == "image_url":
            url = str((item.get("image_url") or {}).get("url") or "")
            if url.startswith("data:") and "," in url:
                kind, data = url[5:].split(",", 1)
                parts.append({"inlineData": {"mimeType": kind.split(";")[0], "data": data}})
    return parts


def _picture(body: Dict[str, Any], timeout: float) -> httpx.Response:
    model = _model(body.get("model"), "image")
    parts = [p for m in body.get("messages") or [] if m.get("role") != "system" for p in _parts(m.get("content"))]
    config: Dict[str, Any] = {"responseModalities": ["TEXT", "IMAGE"]}
    ratio = (body.get("image_config") or {}).get("aspect_ratio")
    if ratio:
        config["imageConfig"] = {"aspectRatio": ratio}
    r = _post(f"models/{model}:generateContent", {"contents": [{"role": "user", "parts": parts}], "generationConfig": config}, timeout)
    if r.status_code >= 400:
        return _passed_on(r, "POST", "chat/completions")
    data = r.json()
    images, words = [], []
    for part in ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []:
        inline = part.get("inlineData") or {}
        if inline.get("data"):
            images.append({"type": "image_url", "image_url": {"url": f"data:{inline.get('mimeType') or 'image/png'};base64,{inline['data']}"}})
        elif part.get("text"):
            words.append(str(part["text"]))
    usage = data.get("usageMetadata") or {}
    price = _price(model)
    pictured = sum(float(d.get("tokenCount") or 0) for d in usage.get("candidatesTokensDetails") or [] if d.get("modality") == "IMAGE")
    rest = max(0.0, float(usage.get("totalTokenCount") or 0) - float(usage.get("promptTokenCount") or 0) - pictured)
    cost = (float(usage.get("promptTokenCount") or 0) * price[0] + rest * price[1] + pictured * price[2]) / 1e6
    return _answer(200, {"choices": [{"message": {"role": "assistant", "content": " ".join(words), "images": images}}],
                         "usage": {"cost": round(cost, 6)}}, "POST", "chat/completions")


def call(method: str, path: str, body: Any = None, timeout: float = 180) -> httpx.Response:
    """One of the studio's OpenRouter calls, made on Gemini; an answer in OpenRouter's shape."""
    for prefix, why in ONLY_OPENROUTER.items():
        if path == prefix or path.startswith(prefix + "/"):
            return _refused(501, why, method, path)
    body = body if isinstance(body, dict) else {}
    if method == "POST" and path == "audio/transcriptions":
        return _transcribe(body, timeout)
    if method == "POST" and path == "chat/completions":
        if "image" in (body.get("modalities") or []):
            return _picture(body, timeout)
        return _chat(body, timeout)
    return _refused(501, f"{path} is not made through Gemini", method, path)
