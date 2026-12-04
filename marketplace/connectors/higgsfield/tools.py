"""Higgsfield: images and videos for the creative contract, through Higgsfield's own API (docs.higgsfield.ai).

HIGGSFIELD_MODE=mock   the contract's demo answers, so marketing works before an account is connected.
HIGGSFIELD_MODE=real   https://api.higgsfield.ai with HIGGSFIELD_KEY_ID and HIGGSFIELD_KEY_SECRET (console.higgsfield.ai →
                       API keys; the secret is shown once). Pay as you go in US dollars; only completed generations
                       are charged.

What Higgsfield publishes, and this follows: `Authorization: Key <id>:<secret>`. A generation is POST /<model path>
with that model's JSON; it is answered at once with a request_id, then GET /requests/<id>/status until completed,
failed, nsfw or canceled. The result is images[].url or video.url, kept at least seven days (long enough to publish:
Instagram fetches the link itself). Too many at once is a 400 "Maximum number of concurrent requests". The price
before a generation: /estimate/<model path> → {credits, usd}.

Models: images use Soul 2 (higgsfield-ai/soul/v2/standard, which takes a prompt) unless .env says otherwise. A video
model's path and fields are on its page in the client's own Higgsfield console; put them in .env once:
    HIGGSFIELD_VIDEO_MODEL=<the model's path>
    HIGGSFIELD_VIDEO_BODY={"prompt": "{prompt}", "image_url": "{start_image_url}", "duration": "{seconds}"}
{prompt}, {start_image_url}, {seconds} and {aspect_ratio} are filled in (a value that is only a placeholder keeps its
type; an empty one is left out). HIGGSFIELD_IMAGE_MODEL and HIGGSFIELD_IMAGE_BODY change images the same way.

Money: generations run without an approval (the contract's `approval: false`), so the limits are here and in the
engine. HIGGSFIELD_MAX_USD (default 3) is the most one generation may cost; above it the call is refused. A price
Higgsfield does not give is refused too (HIGGSFIELD_ALLOW_UNPRICED=1 allows it): unknown is never treated as free.
The price must also fit in what is left of the company's daily budget, and is counted in it (Engine._within_budget).
A generation waits up to HIGGSFIELD_WAIT_IMAGE / _VIDEO seconds (90 / 240); a longer one comes back as in_progress
with its request_id, for generation_status.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from typing import Any, Dict, List, Optional

from agentco import contracts

MODE = os.environ.get("HIGGSFIELD_MODE", "mock")
BASE = os.environ.get("HIGGSFIELD_URL", "https://api.higgsfield.ai")
IMAGE_MODEL = "higgsfield-ai/soul/v2/standard"
IMAGE_BODY = '{"prompt": "{prompt}"}'
DONE = ("completed", "failed", "nsfw", "canceled")
POLL_SECONDS = 3.0

WORDS = {                                # what a person reads in the approval, in the company's language
    "image": {"en": "an image", "uz": "rasm", "ru": "изображение"},
    "video": {"en": "a {seconds}-second video", "uz": "{seconds} soniyalik video", "ru": "видео на {seconds} с"},
    "preview": {"en": "Make {what} with Higgsfield ({model}): «{prompt}»{start} · {price}",
                "uz": "Higgsfield'da {what} yasash ({model}): «{prompt}»{start} · {price}",
                "ru": "Сделать {what} в Higgsfield ({model}): «{prompt}»{start} · {price}"},
    "start": {"en": ", starting from {url}", "uz": ", boshlanishi: {url}", "ru": ", начало: {url}"},
    "price": {"en": "about ${usd:.2f}", "uz": "taxminan ${usd:.2f}", "ru": "примерно ${usd:.2f}"},
    "no_price": {"en": "price unknown (Higgsfield did not say)", "uz": "narxi noma'lum (Higgsfield aytmadi)",
                 "ru": "цена неизвестна (Higgsfield не сообщил)"},
    "demo": {"en": " (demo)", "uz": " (sinov)", "ru": " (демо)"},
    "ready_image": {"en": "The image is ready", "uz": "Rasm tayyor", "ru": "Изображение готово"},
    "ready_images": {"en": "{n} images are ready", "uz": "{n} ta rasm tayyor", "ru": "Готово изображений: {n}"},
    "ready_video": {"en": "The video is ready", "uz": "Video tayyor", "ru": "Видео готово"},
    "running": {"en": "Still being made (request {id}): it is checked again in a minute or two",
                "uz": "Hali yasalyapti (so'rov {id}): bir-ikki daqiqadan keyin yana tekshiriladi",
                "ru": "Ещё делается (запрос {id}): проверим снова через минуту-две"},
    "demo_image": {"en": " (demo: a placeholder picture, not one made by Higgsfield)",
                   "uz": " (sinov: bu namuna rasm, Higgsfield yasagan emas)",
                   "ru": " (демо: заглушка, а не изображение от Higgsfield)"},
    "demo_video": {"en": " (demo: no real video is made until Higgsfield is connected)",
                   "uz": " (sinov: Higgsfield ulanmaguncha haqiqiy video yasalmaydi)",
                   "ru": " (демо: настоящее видео появится после подключения Higgsfield)"},
}


def _t(key: str, **kw: Any) -> str:
    lang = os.environ.get("COMPANY_LANGUAGE", "en")
    return WORDS[key][lang if lang in ("uz", "ru", "en") else "en"].format(**kw)


class HiggsfieldError(RuntimeError):
    pass


# ------------------------------------------------------------------ the API

def _missing() -> Optional[Dict[str, Any]]:
    need = [v for v in ("HIGGSFIELD_KEY_ID", "HIGGSFIELD_KEY_SECRET") if not os.environ.get(v)]
    if not need:
        return None
    return {"error": f"Higgsfield is not connected yet: {', '.join(need)} missing in .env (console.higgsfield.ai → API keys)",
            "needs": need}


def _call(method: str, path: str, body: Any = None, idempotent: bool = False) -> Dict[str, Any]:
    """One call with the company's key; errors say what to do and never carry the key or the secret."""
    import httpx
    key_id, secret = os.environ.get("HIGGSFIELD_KEY_ID", ""), os.environ.get("HIGGSFIELD_KEY_SECRET", "")
    headers = {"Authorization": f"Key {key_id}:{secret}", "Accept": "application/json"}
    if idempotent:
        headers["Idempotency-Key"] = str(uuid.uuid4())            # a retried submit is never charged twice
    url = path if path.startswith("https://") else f"{BASE.rstrip('/')}/{path.lstrip('/')}"
    try:
        r = httpx.request(method, url, json=body, headers=headers, timeout=60)
    except httpx.HTTPError as exc:
        raise HiggsfieldError(f"Higgsfield did not answer ({type(exc).__name__})") from None
    if r.status_code < 400:
        try:
            return r.json()
        except ValueError:
            raise HiggsfieldError(f"Higgsfield answered {r.status_code} without JSON") from None
    said = r.text[:300]
    for hidden in (secret, key_id):
        if hidden:
            said = said.replace(hidden, "***")
    if r.status_code in (401, 403):
        raise HiggsfieldError("Higgsfield did not accept the key (HIGGSFIELD_KEY_ID / HIGGSFIELD_KEY_SECRET in .env)")
    if r.status_code == 402 or "balance" in said.lower() or "insufficient" in said.lower():
        raise HiggsfieldError("the Higgsfield balance is too low: top it up at console.higgsfield.ai")
    if "concurrent" in said.lower():
        raise HiggsfieldError("Higgsfield is already making as many generations as this account allows: try again in a minute")
    raise HiggsfieldError(f"Higgsfield answered {r.status_code}: {said}")


def _fill(template: str, values: Dict[str, Any]) -> Dict[str, Any]:
    """The model's JSON from its .env template: "{seconds}" alone becomes the number; empty values are left out."""
    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            out = {k: walk(v) for k, v in node.items()}
            return {k: v for k, v in out.items() if v not in (None, "", [], {})}
        if isinstance(node, list):
            return [x for x in (walk(v) for v in node) if x not in (None, "", [], {})]
        if isinstance(node, str):
            whole = node.strip()
            if whole.startswith("{") and whole.endswith("}") and whole[1:-1] in values:
                return values[whole[1:-1]]
            for name, value in values.items():
                node = node.replace("{" + name + "}", "" if value is None else str(value))
            return node
        return node
    try:
        parsed = json.loads(template)
    except ValueError as exc:
        raise HiggsfieldError(f"the model's JSON in .env is not valid JSON: {exc}") from None
    return walk(parsed)


def _model(kind: str) -> Dict[str, str]:
    if kind == "image":
        return {"path": os.environ.get("HIGGSFIELD_IMAGE_MODEL") or IMAGE_MODEL,
                "body": os.environ.get("HIGGSFIELD_IMAGE_BODY") or IMAGE_BODY}
    path, body = os.environ.get("HIGGSFIELD_VIDEO_MODEL"), os.environ.get("HIGGSFIELD_VIDEO_BODY")
    if not path or not body:
        raise HiggsfieldError("no video model is set up yet: copy the model's path and its example request from "
                              "console.higgsfield.ai into .env as HIGGSFIELD_VIDEO_MODEL and HIGGSFIELD_VIDEO_BODY")
    return {"path": path, "body": body}


def _estimate(path: str, body: Dict[str, Any]) -> Optional[float]:
    """The price in US dollars before generating; None when Higgsfield does not say (the approval then says so)."""
    try:
        res = _call("POST", f"estimate/{path.lstrip('/')}", body)
    except HiggsfieldError:
        return None
    try:
        return float(res["usd"])
    except (KeyError, TypeError, ValueError):
        return None


def _limit() -> float:
    try:
        return float(os.environ.get("HIGGSFIELD_MAX_USD") or 3)
    except ValueError:
        return 3.0


def _outputs(res: Dict[str, Any]) -> List[str]:
    urls = [str(i.get("url")) for i in res.get("images") or [] if isinstance(i, dict) and i.get("url")]
    video = res.get("video")
    if isinstance(video, dict) and video.get("url"):
        urls.append(str(video["url"]))
    return urls


def _wait(request_id: str, seconds: float) -> Dict[str, Any]:
    deadline = time.time() + seconds
    while True:
        res = _call("GET", f"requests/{request_id}/status")
        if res.get("status") in DONE or time.time() >= deadline:
            return res
        time.sleep(POLL_SECONDS)


def _generate(kind: str, values: Dict[str, Any], dry_run: bool, what: str) -> Dict[str, Any]:
    if _missing():
        return _missing()  # type: ignore[return-value]
    try:
        model = _model(kind)
        body = _fill(model["body"], values)
        usd = _estimate(model["path"], body)
    except HiggsfieldError as exc:
        return {"error": str(exc)}
    if usd is None and os.environ.get("HIGGSFIELD_ALLOW_UNPRICED") != "1":   # an unknown price is never "free": a generation
        return {"error": "Higgsfield did not give a price for this, so it was not made (it runs without approval, so its "  # runs
                         "price must be known first). Try again shortly, or another model"}                                  # unseen
    if usd is not None and usd > _limit():
        return {"error": f"this generation costs about ${usd:.2f}, above the limit of ${_limit():.2f} per generation "
                         "(HIGGSFIELD_MAX_USD in .env): choose a cheaper model, shorter or smaller, or raise the limit"}
    start = _t("start", url=values["start_image_url"]) if values.get("start_image_url") else ""
    preview = _t("preview", what=what, model=model["path"], prompt=_clip(values["prompt"]), start=start,
                 price=_t("price", usd=usd) if usd is not None else _t("no_price"))
    if dry_run:
        return {"ok": True, "preview": preview, "cost": usd, "unit": "USD"}
    try:
        submitted = _call("POST", model["path"], body, idempotent=True)
        request_id = str(submitted.get("request_id") or "")
        if not request_id:
            return {"error": "Higgsfield accepted the request but gave no request_id"}
        wait = float(os.environ.get(f"HIGGSFIELD_WAIT_{kind.upper()}") or (90 if kind == "image" else 240))
        res = _wait(request_id, wait)
    except HiggsfieldError as exc:
        return {"error": str(exc)}
    status = res.get("status")
    if status == "nsfw":
        return {"error": "Higgsfield refused the content (its safety filter); nothing was charged. Change the idea, "
                         "not just the words", "request_id": request_id}
    if status in ("failed", "canceled"):
        return {"error": f"the generation {status}: {res.get('error') or 'no reason given'}; nothing was charged",
                "request_id": request_id}
    if status != "completed":
        return {"ok": False, "status": "in_progress", "request_id": request_id, "url": None, "cost": usd, "unit": "USD",
                "message": _t("running", id=request_id)}
    urls = _outputs(res)
    ready = _t("ready_video") if kind == "video" else _t("ready_images", n=len(urls)) if len(urls) > 1 else _t("ready_image")
    return {"ok": True, "status": "completed", "url": urls[0] if urls else None, "urls": urls, "request_id": request_id,
            "cost": usd, "unit": "USD", "message": f"{ready}: {urls[0]}" if urls else ready}


def _clip(text: Any, n: int = 160) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


# ------------------------------------------------------------------ the contract's tools

def get_cost(kind: str, model: Optional[str] = None, seconds: Optional[int] = None) -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("creative", "get_cost")
    if _missing():
        return _missing()  # type: ignore[return-value]
    try:
        m = _model("video" if kind == "video" else "image")
        body = _fill(m["body"], {"prompt": "price check", "seconds": int(seconds or 5), "start_image_url": None,
                                 "aspect_ratio": None})
    except HiggsfieldError as exc:
        return {"error": str(exc)}
    usd = _estimate(m["path"], body)
    if usd is None:
        return {"error": "Higgsfield did not give a price for this model"}
    return {"kind": kind, "model": m["path"], "cost": usd, "unit": "USD"}


def generate_image(prompt: str, model: Optional[str] = None, aspect_ratio: Optional[str] = None,
                   reference_urls: Optional[List[str]] = None, dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks the request and says what it would make and what it costs."""
    if not str(prompt or "").strip():
        return {"error": "a prompt is needed"}
    if MODE == "mock":
        if dry_run:
            return {"ok": True, "preview": _t("preview", what=_t("image"), model="demo", prompt=_clip(prompt), start="",
                                              price=_t("price", usd=0.04)) + _t("demo")}
        from agentco.runtime.media import demo_image
        out = contracts.demo("creative", "generate_image")          # with a real placeholder picture, so the way a
        out.update(file=demo_image(), message=_t("ready_image") + _t("demo_image"))   # picture travels can be tried
        return out
    return _generate("image", {"prompt": prompt, "aspect_ratio": aspect_ratio,
                               "reference_url": (reference_urls or [None])[0], "start_image_url": None, "seconds": None},
                     dry_run, _t("image"))


def generate_video(prompt: str, seconds: Optional[int] = None, model: Optional[str] = None,
                   start_image_url: Optional[str] = None, dry_run: bool = False) -> Dict[str, Any]:
    """With dry_run it only checks the request and says what it would make and what it costs."""
    seconds = int(seconds or 5)
    if not str(prompt or "").strip():
        return {"error": "a prompt is needed"}
    if not 1 <= seconds <= 60:
        return {"error": "a clip is 1 to 60 seconds; longer videos are made of several clips"}
    if start_image_url and not str(start_image_url).startswith("https://"):
        return {"error": "start_image_url must be a public https:// link"}
    what = _t("video", seconds=seconds)
    if MODE == "mock":
        if dry_run:
            start = _t("start", url=start_image_url) if start_image_url else ""
            return {"ok": True, "preview": _t("preview", what=what, model="demo", prompt=_clip(prompt), start=start,
                                              price=_t("price", usd=0.42)) + _t("demo")}
        out = contracts.demo("creative", "generate_video")
        out["message"] = _t("ready_video") + _t("demo_video")
        return out
    out = _generate("video", {"prompt": prompt, "seconds": seconds, "start_image_url": start_image_url,
                              "aspect_ratio": None}, dry_run, what)
    if out.get("ok") and not dry_run:
        out["seconds"] = seconds
    return out


def generation_status(request_id: str) -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("creative", "generation_status")
    if _missing():
        return _missing()  # type: ignore[return-value]
    try:
        res = _call("GET", f"requests/{request_id}/status")
    except HiggsfieldError as exc:
        return {"error": str(exc)}
    urls = _outputs(res)
    return {"request_id": request_id, "status": res.get("status") or "queued", "url": urls[0] if urls else None,
            "urls": urls, "error": res.get("error")}


TOOLS = {"get_cost": get_cost, "generate_image": generate_image, "generate_video": generate_video,
         "generation_status": generation_status}
