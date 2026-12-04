"""OpenRouter's chat completions API (https://openrouter.ai/docs/api-reference/chat-completion): the one client the
platform uses to ask a model outside the agents' own loop, on the company's one OPENROUTER_API_KEY. Voice messages are
turned into text through it (the `openrouter` speech connector), and sales calls are transcribed and checked through it
(the sales-calls package); a new use asks through `complete` too, rather than with a second key and a second client.

The key goes in a header, never in an address, an answer or a log. Models are OpenRouter's ids
("google/gemini-2.5-flash"); a bare Gemini name ("gemini-2.5-flash") is read as Google's (`model_id`). Several models
are tried in order: one that is rate-limited, overloaded or out of credits is passed over (all of them: `Busy`, try
later), one that gives an unusable answer too (all of them: `Error`), and a refused key stops at once (`Refused`).
"""

from __future__ import annotations

import base64
import json
import os
from typing import Any, Callable, Dict, List, Optional, Sequence

URL = "https://openrouter.ai/api/v1/chat/completions"
KEY = "OPENROUTER_API_KEY"
BUSY = (402, 408, 429, 500, 502, 503, 504)     # out of credits, slow, rate-limited or overloaded: later, or another model
FORMATS = {"audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/wav": "wav", "audio/x-wav": "wav", "audio/ogg": "ogg",
           "audio/opus": "ogg", "audio/mp4": "m4a", "audio/m4a": "m4a", "audio/aac": "aac", "audio/flac": "flac",
           "audio/aiff": "aiff"}       # a MIME type → the `format` OpenRouter names for an audio part


class Error(RuntimeError):
    """No model gave a usable answer."""


class Busy(Error):
    """Every model was rate-limited, overloaded or out of credits: the same question may be asked later."""


class Refused(Error):
    """The key was refused (401/403): nothing asked again will help until it is changed."""


def api_key() -> str:
    return os.environ.get(KEY, "").strip()


def model_id(name: str) -> str:
    """OpenRouter's id for a model: "gemini-2.5-flash" → "google/gemini-2.5-flash"; an id with a "/" is kept."""
    name = str(name).strip()
    return name if "/" in name else f"google/{name}"


def audio(data: bytes, fmt: str) -> Dict[str, Any]:
    """An audio part of a message: the bytes as they are, in `fmt` (mp3, wav, ogg, m4a, aac, flac, aiff)."""
    return {"type": "input_audio", "input_audio": {"data": base64.b64encode(data).decode("ascii"), "format": fmt}}


_TYPES = {"OBJECT": "object", "ARRAY": "array", "STRING": "string", "NUMBER": "number", "INTEGER": "integer",
          "BOOLEAN": "boolean"}


def json_schema(schema: Any) -> Any:
    """A Gemini response schema (OpenAPI's subset: "OBJECT", "nullable", "propertyOrdering") as JSON Schema. `nullable`
    is left out: such a field is never required, so a model may leave it out instead."""
    if isinstance(schema, list):
        return [json_schema(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out: Dict[str, Any] = {}
    for k, v in schema.items():
        if k in ("nullable", "propertyOrdering"):
            continue
        if k == "type" and isinstance(v, str):
            out[k] = _TYPES.get(v.upper(), v.lower())
        elif k == "properties" and isinstance(v, dict):
            out[k] = {name: json_schema(s) for name, s in v.items()}
        elif k == "items":
            out[k] = json_schema(v)
        else:
            out[k] = v
    return out


def _quiet(text: str, key: str) -> str:
    return text.replace(key, "***") if key else text


def complete(content: Sequence[Dict[str, Any]], *, models: Sequence[str], key: Optional[str] = None,
             system: Optional[str] = None, schema: Optional[Dict[str, Any]] = None, name: str = "answer",
             strict: bool = False, parse: Callable[[str], Any] = json.loads, reasoning: Optional[Dict[str, Any]] = None,
             max_tokens: Optional[int] = None, timeout: float = 120) -> Dict[str, Any]:
    """One answer from the first of `models` that gives a usable one.

    `content`: the user message's parts ({"type": "text", "text": …}, `audio(…)`). `schema`: a JSON Schema the answer
    follows (`json_schema` turns a Gemini one into it). `parse` reads the answer's text (JSON by default; a check that
    raises ValueError, KeyError or TypeError makes it unusable, and the next model is asked).
    Returns {"model", "content" (the text as it came), "answer" (parsed), "usage", "cost_usd"} — cost_usd is what
    OpenRouter reported, None when it reported none."""
    import httpx
    key = (key if key is not None else api_key()).strip()
    if not key:
        raise Error(f"{KEY} is not set")
    messages: List[Dict[str, Any]] = ([{"role": "system", "content": system}] if system else [])
    messages.append({"role": "user", "content": list(content)})
    busy, last = 0, ""
    for model in models:
        body: Dict[str, Any] = {"model": model, "temperature": 0, "usage": {"include": True}, "messages": messages}
        if reasoning is not None:
            body["reasoning"] = reasoning
        if max_tokens:
            body["max_tokens"] = int(max_tokens)
        if schema is not None:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": name, "strict": bool(strict), "schema": schema}}
        try:
            r = httpx.post(URL, headers={"Authorization": f"Bearer {key}", "X-Title": "Agent Company"}, json=body,
                           timeout=timeout)
        except httpx.HTTPError as exc:
            busy += 1
            last = f"OpenRouter: {type(exc).__name__}"
            continue
        if r.status_code in (401, 403):
            raise Refused(f"OpenRouter refused the key (HTTP {r.status_code}): check {KEY}")
        if r.status_code != 200:
            last = f"OpenRouter HTTP {r.status_code}: {_quiet(r.text[:200], key)}"
            if r.status_code in BUSY:
                busy += 1
            continue
        try:
            answer = r.json()
        except ValueError:
            last = "OpenRouter: an answer that is not JSON"
            continue
        if answer.get("error"):
            err = answer["error"]
            last = f"OpenRouter: {_quiet(str((err or {}).get('message') if isinstance(err, dict) else err)[:200], key)}"
            if isinstance(err, dict) and err.get("code") in BUSY:
                busy += 1
            continue
        text = ((answer.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        if not isinstance(text, str):
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
        try:
            parsed = parse(text)
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            last = f"{model}: unusable answer ({type(exc).__name__}: {str(exc)[:80]})"
            continue
        usage = answer.get("usage") or {}
        return {"model": model, "content": text, "answer": parsed, "usage": usage,
                "cost_usd": float(usage["cost"]) if usage.get("cost") is not None else None}
    if busy and busy == len(models):
        raise Busy(last)
    raise Error(last or "no model was asked")
