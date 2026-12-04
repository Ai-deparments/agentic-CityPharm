"""Voice answers with Google's Gemini text to speech, through the Gemini API's official interactions endpoint:
https://ai.google.dev/gemini-api/docs/speech-generation

GEMINI_TTS_MODE=mock   a short chime instead of speech (tests and demos; marked "demo": true): no key, nothing is sent.
GEMINI_TTS_MODE=real   the API with GEMINI_API_KEY (Google AI Studio). GEMINI_TTS_MODEL: gemini-3.8-flash-tts (default).
                       GEMINI_TTS_VOICE: Kore (default) or another of Gemini's 30 voices. The text goes to Google for
                       this one request with store=false, so the interaction is not kept there for later retrieval.
Gemini speaks the language of the text (130+ languages, Uzbek among them); how to speak goes in a speech_metadata
annotation, which is never read aloud. It sends 24 kHz 16-bit PCM; ffmpeg on the server makes the voice message.
Price (ai.google.dev/gemini-api/docs/pricing, checked 06.10.2026): $0.50 per million text tokens in and $9.00 per million
audio tokens out until 31.12.2026, then $1.00 and $18.00; 25 audio tokens a second, so a minute of speech is about $0.014
now. The cost is returned so it counts in the company's daily budget.
"""

from __future__ import annotations

import base64
import math
import os
import struct
from datetime import date
from typing import Any, Dict, Optional, Tuple

MODE = os.environ.get("GEMINI_TTS_MODE", "mock")
URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
MODEL = "gemini-3.8-flash-tts"
VOICE = "Kore"
RATE = 24000
STYLE = "calm, clear and friendly, at a natural pace, like a helpful colleague"
PRICES = ((date(2027, 1, 1), 1.00, 18.00), (date.min, 0.50, 9.00))   # from that day: $ per million text in, audio out
AUDIO_TOKENS_PER_SECOND = 25


def _prices(today: Optional[date] = None) -> Tuple[float, float]:
    today = today or date.today()
    return next((p_in, p_out) for since, p_in, p_out in PRICES if today >= since)


def _chime(seconds: float = 1.2) -> bytes:
    """The demo answer: two soft notes, as 16-bit mono PCM."""
    n = int(RATE * seconds)
    out = bytearray()
    for i in range(n):
        f = 660.0 if i < n // 2 else 880.0
        fade = min(1.0, i / 800, (n - i) / 800)
        out += struct.pack("<h", int(6000 * fade * math.sin(2 * math.pi * f * i / RATE)))
    return bytes(out)


def _voice_file(pcm: bytes, rate: int, folder: str) -> Tuple[str, float]:
    from agentco.audio import pcm_to_voice
    return pcm_to_voice(pcm, rate, os.path.join(folder, "answer"))


def speak(text: str, folder: str, language: Optional[str] = None, voice: Optional[str] = None) -> Dict[str, Any]:
    from agentco.audio import AudioError, wav_pcm
    if not (text or "").strip():
        return {"error": "nothing to say"}
    if not os.path.isdir(folder):
        return {"error": f"no folder at {folder}"}
    if MODE == "mock":
        try:
            path, seconds = _voice_file(_chime(), RATE, folder)
        except AudioError as exc:
            return {"error": str(exc)}
        return {"file": path, "seconds": round(seconds, 1), "cost_usd": 0.0, "demo": True}
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return {"error": "GEMINI_API_KEY is not set"}
    import httpx
    body = {"model": os.environ.get("GEMINI_TTS_MODEL", MODEL),
            "input": [{"type": "user_input", "content": [{"type": "text", "text": text.strip(),
                                                          "annotations": [{"type": "speech_metadata", "style": STYLE}]}]}],
            "response_format": {"type": "audio", "mime_type": "audio/l16", "sample_rate": RATE},
            "generation_config": {"speech_config": [{"voice": voice or os.environ.get("GEMINI_TTS_VOICE") or VOICE}]},
            "store": False}
    r = httpx.post(URL, headers={"x-goog-api-key": key, "Content-Type": "application/json"}, json=body, timeout=120)
    if r.status_code != 200:
        return {"error": f"Gemini HTTP {r.status_code}: {r.text[:200]}"}
    answer = r.json()
    if answer.get("errors"):
        first = answer["errors"][0] if isinstance(answer["errors"], list) and answer["errors"] else answer["errors"]
        return {"error": f"Gemini: {str(first.get('message') if isinstance(first, dict) else first)[:200]}"}
    parts = [c for step in answer.get("steps") or [] for c in (step.get("content") or [])
             if isinstance(c, dict) and c.get("type") == "audio" and c.get("data")]
    if not parts:
        return {"error": f"Gemini sent no audio (status {answer.get('status') or '?'})"}
    audio = parts[-1]
    raw = base64.b64decode(audio["data"])
    try:
        if "wav" in str(audio.get("mime_type") or "").lower() or raw[:4] == b"RIFF":
            pcm, rate = wav_pcm(raw)
        else:
            pcm, rate = raw, int(audio.get("sample_rate") or RATE)
        path, seconds = _voice_file(pcm, rate, folder)
    except AudioError as exc:
        return {"error": str(exc)}
    usage = answer.get("usage") or {}
    text_in = int(usage.get("total_input_tokens") or 0)
    audio_out = sum(int(m.get("tokens") or 0) for m in usage.get("output_tokens_by_modality") or []
                    if isinstance(m, dict) and str(m.get("modality") or "").lower() == "audio")
    audio_out = audio_out or int(usage.get("total_output_tokens") or 0) or round(seconds * AUDIO_TOKENS_PER_SECOND)
    price_in, price_out = _prices()
    return {"file": path, "seconds": round(seconds, 1),
            "cost_usd": round((text_in * price_in + audio_out * price_out) / 1e6, 6)}


TOOLS = {"speak": speak}
