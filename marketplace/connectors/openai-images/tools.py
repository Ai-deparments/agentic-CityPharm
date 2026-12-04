"""OpenAI images: pictures for the creative contract, through OpenAI's Image API (platform.openai.com/docs/guides/image-generation).

OPENAI_IMAGES_MODE=mock   the contract's demo answers with the platform's placeholder picture, so the whole way of a
                          picture (the agent, the answer, the file in the chat) can be tried before a key is paid for.
OPENAI_IMAGES_MODE=real   POST https://api.openai.com/v1/images/generations with OPENAI_API_KEY; with reference
                          pictures the platform itself kept (media.keep_file: a customer's photo of their shop, say)
                          POST /v1/images/edits, the picture made over them. A link is never fetched.

The picture comes back as bytes (b64_json), never as a link: it is kept with agentco.runtime.media.keep_file (two days,
the system's temporary folder) and handed over as `file`; the engine takes it only from there and the front sends it
as a picture (a Telegram bot from the file, an app or the telegram-account bridge through GET /v1/media/<ref>).

Settings in the company's .env: OPENAI_IMAGE_MODEL (default gpt-image-2), OPENAI_IMAGE_QUALITY (low | medium | high,
default medium), OPENAI_IMAGE_FORMAT (jpeg | png | webp, default jpeg: a tenth of a PNG's size in a chat).

Money: generations run without an approval (the contract's `approval: false`), so the limits are here and in the
engine. The price before a generation comes from PRICES (OpenAI's own per-picture figures for the quality and shape);
a model not in PRICES is refused unless OPENAI_IMAGE_USD gives its price per picture: unknown is never treated as
free. OPENAI_IMAGE_MAX_USD (default 0.30) is the most one picture may cost; above it the call is refused. The price
must also fit in what is left of the company's daily budget (Engine._within_budget). What is counted afterwards is
computed from the tokens OpenAI reports (RATES), never less than nothing and, without a report, the estimate.
"""

from __future__ import annotations

import base64
import os
from typing import Any, Dict, List, Optional, Tuple

from agentco import contracts

MODE = os.environ.get("OPENAI_IMAGES_MODE", "mock")
BASE = os.environ.get("OPENAI_IMAGES_URL", "https://api.openai.com/v1")
MODEL = "gpt-image-2"
QUALITIES = ("low", "medium", "high")
FORMATS = {"jpeg": ".jpg", "png": ".png", "webp": ".webp"}
SQUARE, PORTRAIT, LANDSCAPE = "1024x1024", "1024x1536", "1536x1024"
TALL = {"9:16", "4:5", "3:4", "2:3", "1:2"}
WIDE = {"16:9", "5:4", "4:3", "3:2", "2:1", "21:9"}

# USD per picture, by shape and quality (OpenAI's pricing page, gpt-image-2, checked 2026-11-20)
PRICES: Dict[str, Dict[str, Dict[str, float]]] = {
    "gpt-image-2": {SQUARE: {"low": 0.006, "medium": 0.053, "high": 0.211},
                    "other": {"low": 0.005, "medium": 0.041, "high": 0.165}},
}
# USD per million tokens, for the cost counted after a picture (OpenAI's pricing page, gpt-image-2)
RATES: Dict[str, Dict[str, float]] = {
    "gpt-image-2": {"text_in": 5.0, "image_in": 8.0, "out": 30.0},
}

WORDS = {                                # what a person reads, in the company's language
    "preview": {"en": "Make a picture with OpenAI ({model}, {quality}, {size}): «{prompt}» · {price}",
                "uz": "OpenAI'da rasm yasash ({model}, {quality}, {size}): «{prompt}» · {price}",
                "ru": "Сделать изображение в OpenAI ({model}, {quality}, {size}): «{prompt}» · {price}"},
    "price": {"en": "about ${usd:.3f}", "uz": "taxminan ${usd:.3f}", "ru": "примерно ${usd:.3f}"},
    "demo": {"en": " (demo)", "uz": " (sinov)", "ru": " (демо)"},
}


def _t(key: str, **kw: Any) -> str:
    lang = os.environ.get("COMPANY_LANGUAGE", "en")
    return WORDS[key][lang if lang in ("uz", "ru", "en") else "en"].format(**kw)


class OpenAIError(RuntimeError):
    pass


# ------------------------------------------------------------------ settings and prices

def _model(asked: Optional[str] = None) -> str:
    """The company's model; the agent's own choice only when it is one this connector knows the price of."""
    if asked and str(asked).strip() in PRICES:
        return str(asked).strip()
    return (os.environ.get("OPENAI_IMAGE_MODEL") or MODEL).strip()


def _quality() -> str:
    q = (os.environ.get("OPENAI_IMAGE_QUALITY") or "medium").strip().lower()
    return q if q in QUALITIES else "medium"


def _format() -> str:
    f = (os.environ.get("OPENAI_IMAGE_FORMAT") or "jpeg").strip().lower()
    return f if f in FORMATS else "jpeg"


def _size(aspect_ratio: Optional[str]) -> str:
    ratio = str(aspect_ratio or "").replace(" ", "").replace("x", ":")
    return PORTRAIT if ratio in TALL else LANDSCAPE if ratio in WIDE else SQUARE


def _estimate(model: str, quality: str, size: str) -> Optional[float]:
    """The price of one picture in US dollars before it is made; None when it is not known."""
    table = PRICES.get(model)
    if table:
        return (table.get(size) or table["other"])[quality]
    try:
        flat = float(os.environ.get("OPENAI_IMAGE_USD") or "")
    except ValueError:
        return None
    return flat if flat > 0 else None


def _counted(model: str, usage: Any, estimate: float) -> float:
    """What the picture cost, from the tokens OpenAI reports; the estimate when it reports none."""
    rates = RATES.get(model)
    if not rates or not isinstance(usage, dict):
        return estimate
    given = usage.get("input_tokens_details") or {}
    try:
        text_in = int(given.get("text_tokens") or 0)
        image_in = int(given.get("image_tokens") or 0)
        out = int(usage.get("output_tokens") or 0)
    except (TypeError, ValueError):
        return estimate
    usd = (text_in * rates["text_in"] + image_in * rates["image_in"] + out * rates["out"]) / 1_000_000
    return round(usd, 6) if usd > 0 else estimate


def _limit() -> float:
    try:
        return float(os.environ.get("OPENAI_IMAGE_MAX_USD") or 0.30)
    except ValueError:
        return 0.30


def _clip(text: Any, n: int = 160) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


# ------------------------------------------------------------------ the API

def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("OPENAI_API_KEY"):
        return None
    return {"error": "OpenAI is not connected yet: OPENAI_API_KEY missing in .env (platform.openai.com → API keys)",
            "needs": ["OPENAI_API_KEY"]}


def _references(given: Optional[List[str]]) -> List[Tuple[str, bytes, str]]:
    """The reference pictures this connector may send: only files the platform itself kept (media.keep_file) whose
    first bytes are a picture, at most 4; never a link or another path on this server."""
    from agentco.runtime.media import MIME, is_made_file, sniff
    out: List[Tuple[str, bytes, str]] = []
    for ref in given or []:
        if len(out) >= 4 or not isinstance(ref, str) or not is_made_file(ref):
            continue
        try:
            with open(ref, "rb") as f:
                data = f.read(25 * 2 ** 20 + 1)
        except OSError:
            continue
        kind = sniff(data)
        if kind and kind[0] == "photo" and len(data) <= 25 * 2 ** 20:
            out.append((f"reference{len(out) + 1}{kind[1]}", data, MIME[kind[1]]))
    return out


def _create(body: Dict[str, Any], images: Optional[List[Tuple[str, bytes, str]]] = None) -> Tuple[Dict[str, Any], Optional[str]]:
    """One generation with the company's key — over `images` (/images/edits) when there are any: (OpenAI's answer,
    its request id). Errors say what to do and never carry the key."""
    import httpx
    key = os.environ.get("OPENAI_API_KEY", "")
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
    try:
        if images:
            r = httpx.post(f"{BASE.rstrip('/')}/images/edits", data={k: str(v) for k, v in body.items()},
                           files=[("image[]", item) for item in images], timeout=httpx.Timeout(240, connect=15),
                           headers=headers)
        else:
            r = httpx.post(f"{BASE.rstrip('/')}/images/generations", json=body, timeout=httpx.Timeout(240, connect=15),
                           headers=headers)
    except httpx.HTTPError as exc:
        raise OpenAIError(f"OpenAI did not answer ({type(exc).__name__}); nothing was made") from None
    request_id = r.headers.get("x-request-id")
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code < 400 and isinstance(data, dict):
        return data, request_id
    err = (data.get("error") if isinstance(data, dict) else None) or {}
    code = str(err.get("code") or err.get("type") or "")
    said = str(err.get("message") or r.text or "")[:300].replace(key, "***") if key else str(err.get("message") or "")[:300]
    if r.status_code == 401:
        raise OpenAIError("OpenAI did not accept the key (OPENAI_API_KEY in .env)")
    if r.status_code == 403 and "verif" in said.lower():
        raise OpenAIError("this OpenAI organization is not verified for image models yet "
                          "(platform.openai.com → Settings → Organization → Verify)")
    if code == "insufficient_quota" or "billing" in said.lower() or "quota" in said.lower():
        raise OpenAIError("the OpenAI balance is too low: top it up at platform.openai.com → Billing")
    if code == "moderation_blocked" or "safety" in said.lower():
        raise OpenAIError("OpenAI refused the content (its safety rules); nothing was made or charged. Change the "
                          "idea, not just the words")
    if r.status_code == 429:
        raise OpenAIError("OpenAI is busy or this account's rate limit is reached: try again in a minute")
    raise OpenAIError(f"OpenAI answered {r.status_code}: {said}")


# ------------------------------------------------------------------ the contract's tools

def get_cost(kind: str, model: Optional[str] = None, seconds: Optional[int] = None) -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("creative", "get_cost")
    if kind == "video":
        return {"error": "this connector makes pictures only, not videos"}
    name = _model(model)
    usd = _estimate(name, _quality(), SQUARE)
    if usd is None:
        return {"error": f"the price of {name} is not known here: set OPENAI_IMAGE_USD in .env, or use gpt-image-2"}
    return {"kind": "image", "model": name, "cost": usd, "unit": "USD"}


def generate_image(prompt: str, model: Optional[str] = None, aspect_ratio: Optional[str] = None,
                   reference_urls: Optional[List[str]] = None, dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks the request and says what it would make and what it costs."""
    if not str(prompt or "").strip():
        return {"error": "a prompt is needed"}
    name, quality, size, fmt = _model(model), _quality(), _size(aspect_ratio), _format()
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("preview", model="demo", quality=quality, size=size, prompt=_clip(prompt),
                                              price=_t("price", usd=0.04)) + _t("demo")}
        from agentco.runtime.media import demo_image
        out = contracts.demo("creative", "generate_image")
        out.update(file=demo_image(), message="A placeholder picture (demo: OpenAI is not connected); it goes with "
                                              "your answer as a picture, so write no link and no path")
        return out
    if _missing():
        return _missing()  # type: ignore[return-value]
    usd = _estimate(name, quality, size)
    if usd is None:
        return {"error": f"the price of {name} is not known here, so nothing was made (it runs without approval, so "
                         "its price must be known first): set OPENAI_IMAGE_USD in .env, or use gpt-image-2"}
    if usd > _limit():
        return {"error": f"this picture costs about ${usd:.3f}, above the limit of ${_limit():.2f} per picture "
                         "(OPENAI_IMAGE_MAX_USD in .env): a lower quality, or raise the limit"}
    if dry_run:
        return {"ok": True, "preview": _t("preview", model=name, quality=quality, size=size, prompt=_clip(prompt),
                                          price=_t("price", usd=usd)), "cost": usd, "unit": "USD"}
    body: Dict[str, Any] = {"model": name, "prompt": str(prompt)[:32000], "n": 1, "size": size, "quality": quality,
                            "output_format": fmt}
    if fmt != "png":
        body["output_compression"] = 90
    images = _references(reference_urls)
    try:
        res, request_id = _create(body, images)
        item = (res.get("data") or [{}])[0]
        data = base64.b64decode(item.get("b64_json") or "", validate=True)
    except OpenAIError as exc:
        return {"error": str(exc)}
    except (ValueError, TypeError):
        return {"error": "OpenAI answered without a picture; nothing was counted"}
    from agentco.runtime.media import keep_file, sniff
    kind = sniff(data)
    if not data or kind is None or kind[0] != "photo":
        return {"error": "OpenAI answered without a picture; nothing was counted"}
    path = keep_file(f"picture{kind[1]}", data)
    out: Dict[str, Any] = {
        "ok": True, "status": "completed", "url": None, "urls": [], "file": path, "request_id": request_id,
        "cost": _counted(name, res.get("usage"), usd), "unit": "USD", "model": name, "size": size, "quality": quality,
        "message": "The picture is ready and goes with your answer as a picture: write no link and no path, only a "
                   "short sentence about it"}
    if item.get("revised_prompt"):
        out["revised_prompt"] = _clip(item["revised_prompt"], 600)
    if images:
        out["references"] = len(images)
    elif reference_urls:
        out["note"] = "these reference pictures are not used here (only pictures the platform kept): the picture was " \
                      "made from the words alone"
    return out


def generate_video(prompt: str, seconds: Optional[int] = None, model: Optional[str] = None,
                   start_image_url: Optional[str] = None, dry_run: bool = False) -> Dict[str, Any]:
    """Listed so the contract is whole (an agent that makes videos still installs); OpenAI's images make no videos, in
    demo mode too (a demo video from it would promise what it cannot do)."""
    return {"error": "this company's image system (OpenAI) makes pictures only, not videos: say so, and offer a picture"}


def generation_status(request_id: str) -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("creative", "generation_status")
    return {"error": "OpenAI's pictures are made at once: there is nothing still being made to ask about"}


TOOLS = {"get_cost": get_cost, "generate_image": generate_image, "generate_video": generate_video,
         "generation_status": generation_status}
