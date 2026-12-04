"""OpenRouter images: pictures for the creative contract through OpenRouter (openrouter.ai/docs/features/multimodal/
image-generation), with OpenAI's ChatGPT image models (openai/gpt-5-image-mini by default) on the company's one
OpenRouter key — the one its voice messages already use (the owner, 2026-11-21: «openrouter orqali chatgptga ulanib»).

OPENROUTER_IMAGES_MODE=mock   the contract's demo answers with the platform's placeholder picture, so the whole way of a
                              picture can be tried before anything is paid for.
OPENROUTER_IMAGES_MODE=real   POST https://openrouter.ai/api/v1/chat/completions with modalities [image, text] and
                              OPENROUTER_API_KEY. Reference pictures the platform itself kept (media.keep_file: a
                              customer's photo of their shop) go with the prompt and the picture is made over them; a
                              link is never fetched.

The picture comes back as a data: address (base64): it is kept with agentco.runtime.media.keep_file (two days, the
system's temporary folder) and handed over as `file`; the engine takes it only from there.

Settings in the company's .env: OPENROUTER_IMAGE_MODEL (default openai/gpt-5-image-mini).

Money: generations run without an approval (the contract's `approval: false`), so the limits are here and in the
engine. The price before a generation comes from PRICES (per picture, measured on OpenRouter); a model not in PRICES is
refused unless OPENROUTER_IMAGE_USD gives its price per picture: unknown is never treated as free.
OPENROUTER_IMAGE_MAX_USD (default 0.30) is the most one picture may cost. What is counted afterwards is OpenRouter's own
figure (usage accounting: `usage.cost`), and the estimate when it gives none.
"""

from __future__ import annotations

import base64
import os
from typing import Any, Dict, List, Optional, Tuple

from agentco import contracts

MODE = os.environ.get("OPENROUTER_IMAGES_MODE", "mock")
BASE = os.environ.get("OPENROUTER_URL", "https://openrouter.ai/api/v1")
MODEL = "openai/gpt-5-image-mini"
ASPECTS = {"1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"}

# USD per picture, the most one costs (measured on OpenRouter 2026-11-21: gpt-5-image-mini 0.043 for a square,
# gpt-5.4-image-2 0.225), with room for a reference photo's tokens
PRICES: Dict[str, float] = {
    "openai/gpt-5-image-mini": 0.06,
    "openai/gpt-5-image": 0.20,
    "openai/gpt-5.4-image-2": 0.28,
}

WORDS = {                                # what a person reads, in the company's language
    "preview": {"en": "Make a picture with ChatGPT through OpenRouter ({model}): «{prompt}» · {price}",
                "uz": "OpenRouter orqali ChatGPT'da rasm yasash ({model}): «{prompt}» · {price}",
                "ru": "Сделать изображение в ChatGPT через OpenRouter ({model}): «{prompt}» · {price}"},
    "price": {"en": "about ${usd:.3f}", "uz": "taxminan ${usd:.3f}", "ru": "примерно ${usd:.3f}"},
    "demo": {"en": " (demo)", "uz": " (sinov)", "ru": " (демо)"},
}


def _t(key: str, **kw: Any) -> str:
    lang = os.environ.get("COMPANY_LANGUAGE", "en")
    return WORDS[key][lang if lang in ("uz", "ru", "en") else "en"].format(**kw)


class OpenRouterError(RuntimeError):
    pass


# ------------------------------------------------------------------ settings and prices

def _model(asked: Optional[str] = None) -> str:
    """The company's model; the agent's own choice only when it is one this connector knows the price of."""
    if asked and str(asked).strip() in PRICES:
        return str(asked).strip()
    return (os.environ.get("OPENROUTER_IMAGE_MODEL") or MODEL).strip()


def _estimate(model: str) -> Optional[float]:
    """The price of one picture in US dollars before it is made; None when it is not known."""
    if model in PRICES:
        return PRICES[model]
    try:
        flat = float(os.environ.get("OPENROUTER_IMAGE_USD") or "")
    except ValueError:
        return None
    return flat if flat > 0 else None


def _limit() -> float:
    try:
        return float(os.environ.get("OPENROUTER_IMAGE_MAX_USD") or 0.30)
    except ValueError:
        return 0.30


def _clip(text: Any, n: int = 160) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("OPENROUTER_API_KEY"):
        return None
    return {"error": "OpenRouter is not connected yet: OPENROUTER_API_KEY missing in .env (openrouter.ai → Keys)",
            "needs": ["OPENROUTER_API_KEY"]}


def _references(given: Optional[List[str]]) -> List[str]:
    """The reference pictures this connector may send, as data: addresses: only files the platform itself kept
    (media.keep_file) whose first bytes are a picture, at most 4; never a link or another path on this server."""
    from agentco.runtime.media import MIME, is_made_file, sniff
    out: List[str] = []
    for ref in given or []:
        if len(out) >= 4 or not isinstance(ref, str) or not is_made_file(ref):
            continue
        try:
            with open(ref, "rb") as f:
                data = f.read(20 * 2 ** 20 + 1)
        except OSError:
            continue
        kind = sniff(data)
        if kind and kind[0] == "photo" and len(data) <= 20 * 2 ** 20:
            out.append(f"data:{MIME[kind[1]]};base64,{base64.b64encode(data).decode()}")
    return out


def _create(body: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[str]]:
    """One generation with the company's key: (OpenRouter's answer, its id). Errors say what to do and never carry
    the key."""
    import httpx
    key = os.environ.get("OPENROUTER_API_KEY", "")
    try:
        r = httpx.post(f"{BASE.rstrip('/')}/chat/completions", json=body, timeout=httpx.Timeout(300, connect=15),
                       headers={"Authorization": f"Bearer {key}", "Accept": "application/json"})
    except httpx.HTTPError as exc:
        raise OpenRouterError(f"OpenRouter did not answer ({type(exc).__name__}); nothing was made") from None
    try:
        data = r.json()
    except ValueError:
        data = {}
    err = (data.get("error") if isinstance(data, dict) else None) or {}
    if r.status_code < 400 and isinstance(data, dict) and not err:
        return data, str(data.get("id") or "") or None
    said = str((err.get("message") if isinstance(err, dict) else err) or r.text or "")[:300]
    if key:
        said = said.replace(key, "***")
    code = r.status_code if r.status_code >= 400 else int((err.get("code") if isinstance(err, dict) else 0) or 0)
    if code == 401:
        raise OpenRouterError("OpenRouter did not accept the key (OPENROUTER_API_KEY in .env)")
    if code == 402:
        raise OpenRouterError("the OpenRouter balance is too low: top it up at openrouter.ai → Credits")
    if code == 429:
        raise OpenRouterError("OpenRouter is busy or this key's rate limit is reached: try again in a minute")
    if code == 403 and ("moderat" in said.lower() or "safety" in said.lower()):
        raise OpenRouterError("the model refused the content (its safety rules); nothing was made. Change the idea, "
                              "not just the words")
    raise OpenRouterError(f"OpenRouter answered {code or r.status_code}: {said}")


def _picture(res: Dict[str, Any]) -> bytes:
    """The first picture of the answer, as bytes; b"" when there is none."""
    message = ((res.get("choices") or [{}])[0] or {}).get("message") or {}
    for item in message.get("images") or []:
        url = str(((item or {}).get("image_url") or {}).get("url") or "")
        if url.startswith("data:") and ";base64," in url:
            try:
                return base64.b64decode(url.split(";base64,", 1)[1], validate=True)
            except (ValueError, TypeError):
                continue
    return b""


# ------------------------------------------------------------------ the contract's tools

def get_cost(kind: str, model: Optional[str] = None, seconds: Optional[int] = None) -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("creative", "get_cost")
    if kind == "video":
        return {"error": "this connector makes pictures only, not videos"}
    name = _model(model)
    usd = _estimate(name)
    if usd is None:
        return {"error": f"the price of {name} is not known here: set OPENROUTER_IMAGE_USD in .env, or use {MODEL}"}
    return {"kind": "image", "model": name, "cost": usd, "unit": "USD"}


def generate_image(prompt: str, model: Optional[str] = None, aspect_ratio: Optional[str] = None,
                   reference_urls: Optional[List[str]] = None, dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks the request and says what it would make and what it costs."""
    if not str(prompt or "").strip():
        return {"error": "a prompt is needed"}
    name = _model(model)
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("preview", model="demo", prompt=_clip(prompt),
                                              price=_t("price", usd=0.04)) + _t("demo")}
        from agentco.runtime.media import demo_image
        out = contracts.demo("creative", "generate_image")
        out.update(file=demo_image(), message="A placeholder picture (demo: OpenRouter's pictures are not connected); "
                                              "it goes with your answer as a picture, so write no link and no path")
        return out
    if _missing():
        return _missing()  # type: ignore[return-value]
    usd = _estimate(name)
    if usd is None:
        return {"error": f"the price of {name} is not known here, so nothing was made (it runs without approval, so "
                         f"its price must be known first): set OPENROUTER_IMAGE_USD in .env, or use {MODEL}"}
    if usd > _limit():
        return {"error": f"this picture costs about ${usd:.3f}, above the limit of ${_limit():.2f} per picture "
                         "(OPENROUTER_IMAGE_MAX_USD in .env): a cheaper model, or raise the limit"}
    if dry_run:
        return {"ok": True, "preview": _t("preview", model=name, prompt=_clip(prompt), price=_t("price", usd=usd)),
                "cost": usd, "unit": "USD"}
    images = _references(reference_urls)
    content: List[Dict[str, Any]] = [{"type": "text", "text": str(prompt)[:32000]}]
    content += [{"type": "image_url", "image_url": {"url": url}} for url in images]
    body: Dict[str, Any] = {"model": name, "modalities": ["image", "text"], "usage": {"include": True},
                            "messages": [{"role": "user", "content": content}]}
    ratio = str(aspect_ratio or "").replace(" ", "").replace("x", ":")
    if ratio in ASPECTS:
        body["image_config"] = {"aspect_ratio": ratio}
    try:
        res, request_id = _create(body)
    except OpenRouterError as exc:
        return {"error": str(exc)}
    data = _picture(res)
    from agentco.runtime.media import keep_file, sniff
    kind = sniff(data) if data else None
    if not data or kind is None or kind[0] != "photo":
        said = _clip((((res.get("choices") or [{}])[0] or {}).get("message") or {}).get("content") or "", 200)
        return {"error": "OpenRouter answered without a picture" + (f" (the model said: {said})" if said else "")
                         + "; try other words"}
    path = keep_file(f"picture{kind[1]}", data)
    try:
        cost = float((res.get("usage") or {}).get("cost"))
    except (TypeError, ValueError):
        cost = usd
    out: Dict[str, Any] = {
        "ok": True, "status": "completed", "url": None, "urls": [], "file": path, "request_id": request_id,
        "cost": round(cost, 6) if cost > 0 else usd, "unit": "USD", "model": name,
        "message": "The picture is ready and goes with your answer as a picture: write no link and no path, only a "
                   "short sentence about it"}
    if images:
        out["references"] = len(images)
    elif reference_urls:
        out["note"] = "these reference pictures are not used here (only pictures the platform kept): the picture was " \
                      "made from the words alone"
    return out


def generate_video(prompt: str, seconds: Optional[int] = None, model: Optional[str] = None,
                   start_image_url: Optional[str] = None, dry_run: bool = False) -> Dict[str, Any]:
    """Listed so the contract is whole; ChatGPT's pictures through OpenRouter make no videos, in demo mode too."""
    return {"error": "this company's image system (ChatGPT through OpenRouter) makes pictures only, not videos: say so, "
                     "and offer a picture"}


def generation_status(request_id: str) -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("creative", "generation_status")
    return {"error": "these pictures are made at once: there is nothing still being made to ask about"}


TOOLS = {"get_cost": get_cost, "generate_image": generate_image, "generate_video": generate_video,
         "generation_status": generation_status}
