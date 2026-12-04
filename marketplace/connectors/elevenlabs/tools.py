"""ElevenLabs speech to text (Scribe) through its official API: https://elevenlabs.io/docs/api-reference/speech-to-text

ELEVENLABS_MODE=mock   a fixed demo sentence (tests and demos; marked "demo": true).
ELEVENLABS_MODE=real   the API with ELEVENLABS_API_KEY. The audio goes to ElevenLabs for this one request and nothing is
                       kept here (the front deletes its temporary file). ELEVENLABS_STT_MODEL: default scribe_v2.
Price (elevenlabs.io/pricing/api, checked 30.09.2026): Scribe v2 $0.22 per hour of audio, key terms +$0.05 per hour. The
cost is returned so it counts in the company's daily budget.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

MODE = os.environ.get("ELEVENLABS_MODE", "mock")
URL = "https://api.elevenlabs.io/v1/speech-to-text"
PER_HOUR_USD = 0.22
TERMS_PER_HOUR_USD = 0.05
DEMO = {"uz": "Bugungi savdo qanday ketyapti? Kecha bilan solishtirib bering.",
        "ru": "Как сегодня идут продажи? Сравните со вчерашним днём.",
        "en": "How are sales going today? Compare them with yesterday."}


def _terms(terms: Optional[List[str]]) -> List[str]:
    """Key terms as ElevenLabs takes them: at most 1000, each up to 50 characters and 5 words."""
    out: List[str] = []
    for t in terms or []:
        t = " ".join(str(t).split())
        if t and len(t) <= 50 and len(t.split()) <= 5 and t not in out:
            out.append(t)
    return out[:1000]


def transcribe(path: str, language: Optional[str] = None, terms: Optional[List[str]] = None) -> Dict[str, Any]:
    if not os.path.isfile(path):
        return {"error": f"no audio file at {path}"}
    if MODE == "mock":
        return {"text": DEMO.get(language or "uz", DEMO["uz"]), "language": language or "uz", "seconds": None,
                "cost_usd": 0.0, "demo": True}
    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        return {"error": "ELEVENLABS_API_KEY is not set"}
    import httpx
    words = _terms(terms)
    form: Dict[str, Any] = {"model_id": os.environ.get("ELEVENLABS_STT_MODEL", "scribe_v2"),
                            "tag_audio_events": "false", "diarize": "false"}
    if language:
        form["language_code"] = language
    if words:
        form["keyterms"] = words
    with open(path, "rb") as f:
        r = httpx.post(URL, headers={"xi-api-key": key}, data=form, files={"file": (os.path.basename(path), f)}, timeout=120)
    if r.status_code != 200:
        return {"error": f"ElevenLabs HTTP {r.status_code}: {r.text[:200]}"}
    body = r.json()
    seconds = float(body.get("audio_duration_secs") or 0)
    cost = seconds / 3600 * (PER_HOUR_USD + (TERMS_PER_HOUR_USD if words else 0))
    return {"text": str(body.get("text") or "").strip(), "language": body.get("language_code"),
            "seconds": seconds or None, "cost_usd": round(cost, 6)}


TOOLS = {"transcribe": transcribe}
