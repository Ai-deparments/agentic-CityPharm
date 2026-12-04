"""Groq: Whisper speech to text through Groq's official API (OpenAI-compatible): https://console.groq.com/docs/speech-to-text

GROQ_MODE=mock   a fixed demo sentence (tests and demos; marked "demo": true).
GROQ_MODE=real   the API with GROQ_API_KEY. GROQ_STT_MODEL: whisper-large-v3 (default, better for Uzbek) or
                 whisper-large-v3-turbo (cheaper and faster). The audio goes to Groq for this one request only.
Price (console.groq.com, checked 30.09.2026): whisper-large-v3 $0.111 per hour, turbo $0.04 per hour, billed for at least
10 seconds per request. The cost is returned so it counts in the company's daily budget.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

MODE = os.environ.get("GROQ_MODE", "mock")
URL = "https://api.groq.com/openai/v1/audio/transcriptions"
PER_HOUR_USD = {"whisper-large-v3": 0.111, "whisper-large-v3-turbo": 0.04}
MIN_SECONDS = 10
DEMO = {"uz": "Bugungi savdo qanday ketyapti? Kecha bilan solishtirib bering.",
        "ru": "Как сегодня идут продажи? Сравните со вчерашним днём.",
        "en": "How are sales going today? Compare them with yesterday."}


def transcribe(path: str, language: Optional[str] = None, terms: Optional[List[str]] = None) -> Dict[str, Any]:
    if not os.path.isfile(path):
        return {"error": f"no audio file at {path}"}
    if MODE == "mock":
        return {"text": DEMO.get(language or "uz", DEMO["uz"]), "language": language or "uz", "seconds": None,
                "cost_usd": 0.0, "demo": True}
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        return {"error": "GROQ_API_KEY is not set"}
    import httpx
    model = os.environ.get("GROQ_STT_MODEL", "whisper-large-v3")
    form: Dict[str, Any] = {"model": model, "response_format": "verbose_json", "temperature": "0"}
    if language:
        form["language"] = language
    prompt = ", ".join(" ".join(str(t).split()) for t in terms or [] if str(t).strip())
    if prompt:
        form["prompt"] = prompt[:600]              # Whisper reads a short prompt: the names it should expect to hear
    with open(path, "rb") as f:
        r = httpx.post(URL, headers={"Authorization": f"Bearer {key}"}, data=form,
                       files={"file": (os.path.basename(path), f)}, timeout=120)
    if r.status_code != 200:
        return {"error": f"Groq HTTP {r.status_code}: {r.text[:200]}"}
    body = r.json()
    seconds = float(body.get("duration") or 0)
    cost = max(seconds, MIN_SECONDS) / 3600 * PER_HOUR_USD.get(model, PER_HOUR_USD["whisper-large-v3"])
    return {"text": str(body.get("text") or "").strip(), "language": body.get("language"),
            "seconds": seconds or None, "cost_usd": round(cost, 6)}


TOOLS = {"transcribe": transcribe}
