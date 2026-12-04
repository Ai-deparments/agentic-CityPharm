"""Speech to text with Google's Gemini through its own API (the key of Google AI Studio), as the fronts and the seller
desk hear voice messages (docs/voice.md): https://ai.google.dev/gemini-api/docs/audio

GEMINI_SPEECH_MODE=mock   a fixed demo sentence (tests and demos; marked "demo": true): no key, nothing is sent.
GEMINI_SPEECH_MODE=real   the API with GEMINI_API_KEY, through Gemini's OpenAI-compatible chat endpoint (an audio part),
                          the same call the video studio makes. GEMINI_STT_MODEL: gemini-3.8-flash (default) or another
                          Gemini model that takes audio. The audio goes to Google for this one request.
The model is told to write down exactly what was said (Uzbek in Latin letters, Russian in Cyrillic, mixed as spoken)
and answers in a fixed JSON shape. Its OpenAI-compatible endpoint takes MP3 and WAV: those go as recorded (found by
the file's first bytes), anything else as a 64 kbps MP3 made by ffmpeg — not the platform's 32 kbps one, which Gemini
refused for most Instagram voice messages (2026-11-12). Without ffmpeg, only MP3 and WAV are heard.
Price (ai.google.dev pricing, as the studio counts it): gemini-3.8-flash $0.75 per million input tokens (audio too) and
$3.75 per million output tokens, about $0.003 per minute of speech; returned so it counts in the daily budget.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

MODE = os.environ.get("GEMINI_SPEECH_MODE", "mock")
URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
MODEL = "gemini-3.8-flash"
PRICE = {"gemini-3.8-flash": (0.75, 3.75), "gemini-3.5-flash": (0.75, 3.75), "gemini-3.5-flash-lite": (0.30, 2.50)}
FORMATS = {".mp3": "mp3", ".wav": "wav"}          # what Gemini's OpenAI-compatible audio part takes as it is
INSTRUCTIONS = ("You transcribe a company's voice messages word for word. Write exactly what is said, in the language it "
                "is said in: Uzbek in the Latin alphabet, Russian in Cyrillic, English as it is; when the speaker mixes "
                "languages, keep the mix. Do not translate, summarize, correct, answer or add anything, and leave out "
                "filler sounds. If nothing can be understood, return an empty text.")
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["text", "language"],
          "properties": {"text": {"type": "string", "description": "what was said, word for word"},
                         "language": {"type": "string", "description": "the main language: uz, ru, en or another ISO 639-1 code"}}}
DEMO = {"uz": "Bugungi savdo qanday ketyapti? Kecha bilan solishtirib bering.",
        "ru": "Как сегодня идут продажи? Сравните со вчерашним днём.",
        "en": "How are sales going today? Compare them with yesterday."}


def _kind(data: bytes) -> str:
    """"wav" or "mp3" by the file's first bytes (what the endpoint takes as it is), else ""."""
    head = data[:12]
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0 and head[1] & 0x06):
        return "mp3"
    return ""


def _mp3(exe: str, path: str) -> Optional[bytes]:
    """The recording as a 16 kHz mono MP3 at 64 kbps (read from the file, so an MP4 with its index at the end is read)."""
    try:
        out = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000",
                              "-c:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", "pipe:1"], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout if out.returncode == 0 and out.stdout else None


def _audio(path: str) -> Tuple[Optional[bytes], str]:
    """(bytes, format) to send: MP3 or WAV as recorded, else an MP3 ffmpeg makes, else nothing."""
    from agentco.audio import ffmpeg
    data = Path(path).read_bytes()
    kind = _kind(data)
    if kind:
        return data, kind
    exe = ffmpeg()
    made = _mp3(exe, path) if exe else None
    if made:
        return made, "mp3"
    fmt = FORMATS.get(Path(path).suffix.lower())
    return (data, fmt) if fmt and not exe else (None, "")


def _cost(body: Dict[str, Any], model: str) -> float:
    usage = body.get("usage") or {}
    price_in, price_out = PRICE.get(model, PRICE[MODEL])
    prompt = float(usage.get("prompt_tokens") or 0)
    output = max(float(usage.get("total_tokens") or 0) - prompt, float(usage.get("completion_tokens") or 0))
    return (prompt * price_in + output * price_out) / 1e6        # thinking counts as output


def transcribe(path: str, language: Optional[str] = None, terms: Optional[List[str]] = None) -> Dict[str, Any]:
    if not os.path.isfile(path):
        return {"error": f"no audio file at {path}"}
    if MODE == "mock":
        return {"text": DEMO.get(language or "uz", DEMO["uz"]), "language": language or "uz", "seconds": None,
                "cost_usd": 0.0, "demo": True}
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return {"error": "GEMINI_API_KEY is not set"}
    data, fmt = _audio(path)
    if data is None:
        from agentco.audio import ffmpeg
        return {"error": "the audio could not be read (ffmpeg could not convert it)" if ffmpeg() else
                f"audio in {Path(path).suffix or 'this'} format needs ffmpeg on the server to be converted"}
    import httpx
    model = os.environ.get("GEMINI_STT_MODEL") or MODEL
    ask = "Transcribe this voice message."
    if language:
        ask += f" It is most likely in {language} (but write what is really said)."
    words = ", ".join(" ".join(str(t).split()) for t in terms or [] if str(t).strip())
    if words:
        ask += f" Names and words this company often uses: {words[:600]}."
    body = {"model": model, "temperature": 0, "max_tokens": 6000,
            "response_format": {"type": "json_schema", "json_schema": {"name": "transcript", "strict": True, "schema": SCHEMA}},
            "messages": [{"role": "system", "content": INSTRUCTIONS},
                         {"role": "user", "content": [
                             {"type": "text", "text": ask},
                             {"type": "input_audio", "input_audio": {"data": base64.b64encode(data).decode(), "format": fmt}}]}]}
    try:
        r = httpx.post(URL, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=120)
    except httpx.HTTPError as exc:
        return {"error": f"Gemini could not be reached ({type(exc).__name__})"}
    if r.status_code != 200:
        return {"error": f"Gemini HTTP {r.status_code}: {r.text[:200].replace(key, '…')}"}
    answer = r.json()
    answer = answer[0] if isinstance(answer, list) and answer else answer
    if not isinstance(answer, dict) or answer.get("error"):
        said = (answer or {}).get("error") if isinstance(answer, dict) else answer
        return {"error": f"Gemini: {str((said or {}).get('message') if isinstance(said, dict) else said)[:200]}"}
    content = ((answer.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    try:
        said = json.loads(content) if isinstance(content, str) else {}
    except ValueError:
        said = {"text": content}                          # a model that answered with plain text: that is the transcript
    if not isinstance(said, dict):
        said = {"text": str(said)}
    lang = str(said.get("language") or "").strip().lower()[:5] or None
    return {"text": str(said.get("text") or "").strip(), "language": lang, "seconds": None,
            "cost_usd": round(_cost(answer, model), 6)}


TOOLS = {"transcribe": transcribe}
