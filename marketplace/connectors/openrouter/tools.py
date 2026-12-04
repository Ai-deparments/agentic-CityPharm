"""Speech to text with Google's Gemini through OpenRouter's official API (a chat completion with an audio part):
https://openrouter.ai/docs/guides/overview/multimodal/audio

OPENROUTER_MODE=mock   a fixed demo sentence (tests and demos; marked "demo": true).
OPENROUTER_MODE=real   the API with OPENROUTER_API_KEY. OPENROUTER_STT_MODEL: google/gemini-3.8-flash (default) or another
                       OpenRouter model that takes audio. The audio goes through OpenRouter to the model's provider for
                       this one request; the company's OpenRouter privacy settings decide which providers may take it.
The model is told to write down exactly what was said (Uzbek in Latin letters, Russian in Cyrillic, mixed as spoken)
and answers in a fixed JSON shape, with as little thinking as the model allows. A Gemini model gets the recording as it
is when it reads its format (OGG, M4A/AAC, MP3, WAV, FLAC, AIFF), found by the file's first bytes, not its name (the
seller desk saves every voice message as .ogg); anything else, or another model, gets an MP3 made by ffmpeg. Why not
always MP3: on 2026-11-12 Gemini refused 27 of 37 Instagram voice messages (M4A) the seller got that week once ffmpeg
had made them 16 kHz 32 kbps MP3s («Request contains an invalid argument»); the same M4A as recorded it read.
When OpenRouter cannot hear it (an error, its key missing, its balance spent) and the company has GEMINI_API_KEY,
the same message goes to Gemini on its own key (the gemini-speech connector's call, the owner's wish 2026-11-13:
whichever works answers); the answer then says "via": "gemini".
Price (openrouter.ai/api/v1/models, checked 06.10.2026): google/gemini-3.8-flash $0.75 per million input tokens (audio
too) and $3.75 per million output tokens, about $0.003 per minute of speech. The cost OpenRouter reports is returned so
it counts in the company's daily budget.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

MODE = os.environ.get("OPENROUTER_MODE", "mock")
URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "google/gemini-3.8-flash"
PRICE = {"google/gemini-3.8-flash": (0.75, 3.75)}       # $ per million tokens in, out: when OpenRouter reports no cost
FORMATS = {".ogg": "ogg", ".oga": "ogg", ".opus": "ogg", ".mp3": "mp3", ".wav": "wav", ".m4a": "m4a", ".aac": "aac",
           ".flac": "flac", ".aiff": "aiff", ".aif": "aiff"}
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


AS_RECORDED = {"ogg", "m4a", "aac", "mp3", "wav", "flac", "aiff"}     # what Gemini reads as a phone recorded it


def _kind(data: bytes) -> str:
    """The audio's format by its first bytes; "" for one Gemini is not given as it is (AMR, a video's MP4, unknown)."""
    head = data[:12]
    if head[:4] == b"OggS":
        return "ogg"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[:4] == b"fLaC":
        return "flac"
    if head[:4] == b"FORM" and head[8:12] in (b"AIFF", b"AIFC"):
        return "aiff"
    if head[4:8] == b"ftyp":
        return "m4a" if head[8:11] in (b"M4A", b"M4B") else ""   # an audio MP4 (Instagram's voice), not a video
    if head[:3] == b"ID3":
        return "mp3"
    if len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0:
        return "aac" if head[1] & 0x06 == 0 else "mp3"          # ADTS (layer 00), else an MPEG audio frame
    return ""


def _audio(path: str, model: str = MODEL) -> Tuple[Optional[bytes], str]:
    """(bytes, format OpenRouter names) to send: the recording as it is when a Gemini model reads its format, else an
    MP3 made by ffmpeg when the server has it, else the file as recorded when its format is known."""
    from agentco.audio import AudioError, ffmpeg, to_mp3
    data = Path(path).read_bytes()
    kind = _kind(data)
    if kind in AS_RECORDED and model.startswith("google/"):
        return data, kind
    if ffmpeg():
        try:
            return to_mp3(data), "mp3"
        except AudioError:
            pass                                          # the original may still be readable by the model
    fmt = kind or FORMATS.get(Path(path).suffix.lower())
    return (data, fmt) if fmt else (None, "")


def _cost(body: Dict[str, Any], model: str) -> float:
    usage = body.get("usage") or {}
    if usage.get("cost") is not None:
        return float(usage["cost"])
    price_in, price_out = PRICE.get(model, (0.0, 0.0))
    return (float(usage.get("prompt_tokens") or 0) * price_in + float(usage.get("completion_tokens") or 0) * price_out) / 1e6


_gemini: List[Any] = []


def _gemini_speech() -> Any:
    """The gemini-speech connector's module, its own call made for real (loaded once, beside this one)."""
    if not _gemini:
        path = Path(__file__).resolve().parent.parent / "gemini-speech" / "tools.py"
        spec = importlib.util.spec_from_file_location("connector_gemini_speech_fallback", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        module.MODE = "real"
        _gemini.append(module)
    return _gemini[0]


def transcribe(path: str, language: Optional[str] = None, terms: Optional[List[str]] = None) -> Dict[str, Any]:
    if not os.path.isfile(path):
        return {"error": f"no audio file at {path}"}
    if MODE == "mock":
        return {"text": DEMO.get(language or "uz", DEMO["uz"]), "language": language or "uz", "seconds": None,
                "cost_usd": 0.0, "demo": True}
    heard = _openrouter(path, language, terms)
    if not heard.get("error") or not os.environ.get("GEMINI_API_KEY"):
        return heard
    try:
        second = _gemini_speech().transcribe(path, language, terms)
    except Exception as exc:  # noqa: BLE001 — the first error is the answer then
        second = {"error": f"{type(exc).__name__}"}
    if second.get("error"):
        return {"error": f"{heard['error']} | Gemini: {second['error']}"[:600]}
    return {**second, "via": "gemini"}


def _openrouter(path: str, language: Optional[str], terms: Optional[List[str]]) -> Dict[str, Any]:
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        return {"error": "OPENROUTER_API_KEY is not set"}
    model = os.environ.get("OPENROUTER_STT_MODEL") or MODEL
    data, fmt = _audio(path, model)
    if data is None:
        return {"error": f"audio in {Path(path).suffix or 'this'} format needs ffmpeg on the server to be converted"}
    import httpx
    ask = "Transcribe this voice message."
    if language:
        ask += f" It is most likely in {language} (but write what is really said)."
    words = ", ".join(" ".join(str(t).split()) for t in terms or [] if str(t).strip())
    if words:
        ask += f" Names and words this company often uses: {words[:600]}."
    body = {"model": model, "temperature": 0, "max_tokens": 6000,
            "reasoning": {"effort": "minimal", "exclude": True},
            "response_format": {"type": "json_schema", "json_schema": {"name": "transcript", "strict": True, "schema": SCHEMA}},
            "usage": {"include": True},
            "messages": [{"role": "system", "content": INSTRUCTIONS},
                         {"role": "user", "content": [
                             {"type": "text", "text": ask},
                             {"type": "input_audio", "input_audio": {"data": base64.b64encode(data).decode(), "format": fmt}}]}]}
    try:
        r = httpx.post(URL, headers={"Authorization": f"Bearer {key}", "X-Title": "Agent Company"}, json=body, timeout=120)
    except httpx.HTTPError as exc:
        return {"error": f"OpenRouter could not be reached ({type(exc).__name__})"}
    if r.status_code != 200:
        return {"error": f"OpenRouter HTTP {r.status_code}: {r.text[:200]}"}
    answer = r.json()
    if answer.get("error"):
        return {"error": f"OpenRouter: {str((answer['error'] or {}).get('message') or answer['error'])[:200]}"}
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
