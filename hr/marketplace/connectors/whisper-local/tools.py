"""Speech to text on this server with faster-whisper (OpenAI's Whisper, run locally): no audio leaves the machine, no key
and no per-minute price; the server's processor does the work.

WHISPER_LOCAL_MODE=mock   a fixed demo sentence (tests and demos; marked "demo": true).
WHISPER_LOCAL_MODE=real   needs `pip install faster-whisper`; the model downloads once, on first use.
WHISPER_MODEL             small (default: about 0.5 GB, quick, weaker on Uzbek) · medium · large-v3 (best for Uzbek,
                          about 3 GB and ~4 GB of free memory, slow without a GPU). One transcription runs at a time.
"""

from __future__ import annotations

import os
import threading
from typing import Any, Dict, List, Optional

MODE = os.environ.get("WHISPER_LOCAL_MODE", "mock")
DEMO = {"uz": "Bugungi savdo qanday ketyapti? Kecha bilan solishtirib bering.",
        "ru": "Как сегодня идут продажи? Сравните со вчерашним днём.",
        "en": "How are sales going today? Compare them with yesterday."}
_lock = threading.Lock()                 # one at a time: each run takes gigabytes of memory
_models: Dict[str, Any] = {}


def transcribe(path: str, language: Optional[str] = None, terms: Optional[List[str]] = None) -> Dict[str, Any]:
    if not os.path.isfile(path):
        return {"error": f"no audio file at {path}"}
    if MODE == "mock":
        return {"text": DEMO.get(language or "uz", DEMO["uz"]), "language": language or "uz", "seconds": None,
                "cost_usd": 0.0, "demo": True}
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return {"error": "faster-whisper is not installed on this server (pip install faster-whisper)"}
    name = os.environ.get("WHISPER_MODEL", "small")
    prompt = ", ".join(" ".join(str(t).split()) for t in terms or [] if str(t).strip()) or None
    with _lock:
        if name not in _models:
            _models[name] = WhisperModel(name, device="cpu", compute_type="int8")
        try:
            segments, info = _models[name].transcribe(path, language=language or None, beam_size=5, vad_filter=True,
                                                      initial_prompt=prompt)
            text = " ".join(s.text.strip() for s in segments).strip()
            if not text and prompt:
                # a fine-tuned model (OvozifyLabs/whisper-small-uz-v1, 2026-11-04) heard nothing with the terms as
                # its prompt and every word without them: heard again without them
                segments, info = _models[name].transcribe(path, language=language or None, beam_size=5,
                                                          vad_filter=True)
                text = " ".join(s.text.strip() for s in segments).strip()
        except Exception as exc:  # noqa: BLE001 - a broken or empty audio file is an answer, not a crash
            return {"error": f"the audio could not be read ({type(exc).__name__})"}
    return {"text": text, "language": getattr(info, "language", None), "seconds": getattr(info, "duration", None),
            "cost_usd": 0.0}


TOOLS = {"transcribe": transcribe}
