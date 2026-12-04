"""Voice answers with Google's Gemini text to speech through OpenRouter's speech endpoint, on the same OpenRouter key
as voice messages (the `openrouter` speech connector): https://openrouter.ai/docs/api-reference/audio/create-speech

OPENROUTER_TTS_MODE=mock   a short chime instead of speech (tests and demos; marked "demo": true): no key, nothing sent.
OPENROUTER_TTS_MODE=real   the API with OPENROUTER_API_KEY. OPENROUTER_TTS_MODEL: google/gemini-3.8-flash-tts (default).
                           OPENROUTER_TTS_VOICE: Kore (default) or another of Gemini's 30 voices. The text goes through
                           OpenRouter to Google for this one request; the company's OpenRouter privacy settings decide
                           which providers may take it.
Gemini speaks the language of the text (Uzbek, Russian and English among 130+). OpenRouter answers with the audio itself,
for Gemini TTS only as raw 16-bit mono PCM (its sample rate in the Content-Type when given, else Gemini's 24 kHz; MP3 is
refused with 400); ffmpeg on the server makes the voice message.
Price (openrouter.ai/api/v1/models/google/gemini-3.8-flash-tts/endpoints, checked 09.10.2026): $0.50 per million text
tokens in, $9.00 per million audio tokens out; 25 audio tokens a second, so a minute of speech is about $0.014. The
answer carries no usage, so the cost is counted from the text and the seconds made, for the company's daily budget.
"""

from __future__ import annotations

import math
import os
import struct
from typing import Any, Dict, Optional, Tuple

MODE = os.environ.get("OPENROUTER_TTS_MODE", "mock")
URL = "https://openrouter.ai/api/v1/audio/speech"
MODEL = "google/gemini-3.8-flash-tts"
VOICE = "Kore"
RATE = 24000
PRICE_IN, PRICE_OUT = 0.50, 9.00         # $ per million text tokens in, audio tokens out
AUDIO_TOKENS_PER_SECOND = 25
CHARS_PER_TOKEN = 4


def _chime(seconds: float = 1.2) -> bytes:
    """The demo answer: two soft notes, as 16-bit mono PCM."""
    n = int(RATE * seconds)
    out = bytearray()
    for i in range(n):
        f = 660.0 if i < n // 2 else 880.0
        fade = min(1.0, i / 800, (n - i) / 800)
        out += struct.pack("<h", int(6000 * fade * math.sin(2 * math.pi * f * i / RATE)))
    return bytes(out)


def _voice_file(pcm: bytes, folder: str, rate: int = RATE) -> Tuple[str, float]:
    from agentco.audio import pcm_to_voice
    return pcm_to_voice(pcm, rate, os.path.join(folder, "answer"))


def _rate(content_type: str) -> int:
    """The sample rate a Content-Type such as "audio/pcm;rate=24000" names, else Gemini's own."""
    for part in content_type.replace(" ", "").split(";")[1:]:
        name, _, value = part.partition("=")
        if name.lower() in ("rate", "sample_rate", "samplerate") and value.isdigit():
            return int(value)
    return RATE


def speak(text: str, folder: str, language: Optional[str] = None, voice: Optional[str] = None) -> Dict[str, Any]:
    from agentco.audio import AudioError
    said = (text or "").strip()
    if not said:
        return {"error": "nothing to say"}
    if not os.path.isdir(folder):
        return {"error": f"no folder at {folder}"}
    if MODE == "mock":
        try:
            path, seconds = _voice_file(_chime(), folder)
        except AudioError as exc:
            return {"error": str(exc)}
        return {"file": path, "seconds": round(seconds, 1), "cost_usd": 0.0, "demo": True}
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        return {"error": "OPENROUTER_API_KEY is not set"}
    import httpx
    body = {"model": os.environ.get("OPENROUTER_TTS_MODEL", MODEL), "input": said,
            "voice": voice or os.environ.get("OPENROUTER_TTS_VOICE") or VOICE, "response_format": "pcm"}
    r = httpx.post(URL, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, json=body,
                   timeout=120)
    if r.status_code != 200:
        return {"error": f"OpenRouter HTTP {r.status_code}: {r.text[:200]}"}
    kind = (r.headers.get("content-type") or "").lower()
    if not r.content or "json" in kind:
        return {"error": f"OpenRouter sent no audio: {r.text[:200]}"}
    try:
        path, seconds = _voice_file(r.content, folder, _rate(kind))
    except AudioError as exc:
        return {"error": str(exc)}
    tokens_in = math.ceil(len(said) / CHARS_PER_TOKEN)
    audio_out = round(seconds * AUDIO_TOKENS_PER_SECOND)
    return {"file": path, "seconds": round(seconds, 1),
            "cost_usd": round((tokens_in * PRICE_IN + audio_out * PRICE_OUT) / 1e6, 6)}


TOOLS = {"speak": speak}
