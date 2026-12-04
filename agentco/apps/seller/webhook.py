"""The seller desk's webhooks, served by the seller's API front (agentco/apps/api/urls.py), the one door of this server
the internet reaches (over Caddy's HTTPS, `agentco front public seller`). No front key: Meta and amoCRM cannot send one.
Only on the seller's front: on any other API front the addresses do not exist.

  /webhook/instagram — Meta's Instagram webhook (docs/seller-desk.md → Instagram). GET is Meta's subscription check
                       (SELLER_IG_VERIFY_TOKEN); every POST is checked against Meta's signature (META_APP_SECRET)
                       before anything is read.
  /webhook/amocrm    — amoCRM's account webhook (docs/seller-desk.md → amoCRM): incoming chat messages, POSTed as a
                       form; read only when the address carries the company's key (?key=AMOCRM_HOOK_KEY: amoCRM signs
                       nothing) and the account is AMOCRM_URL's.
  /webhook/telegram-account — services/telegram-account, beside the runtime: the company's own Telegram account's
                       private chats (docs/seller-desk.md → The Telegram account), JSON, read only with the shared
                       secret (`Authorization: Bearer <TELEGRAM_ACCOUNT_SECRET>`).
  /made/<name>       — a picture the seller made, for Instagram to fetch while it is sent to a customer (Instagram
                       takes pictures only by a link): only the names the desk gave (32 random characters), for 15
                       minutes, GET only; anything else 404."""

from __future__ import annotations

import hmac
import json
import os

from django.http import HttpRequest, HttpResponse
from django.views.decorators.csrf import csrf_exempt

from . import channels as ch

MAX_BODY = 1024 * 1024


def _ours(request: HttpRequest) -> bool:
    front = getattr(request, "agentco_front", None)
    return front is not None and front.fid == ch.front_id(os.environ)


@csrf_exempt                           # Meta's server, not a signed-in browser: the signature is the check
def instagram(request: HttpRequest) -> HttpResponse:
    if not _ours(request):
        return HttpResponse(status=404)
    if request.method == "GET":
        q, token = request.GET, str(os.environ.get("SELLER_IG_VERIFY_TOKEN") or "")
        if q.get("hub.mode") == "subscribe" and token and hmac.compare_digest(q.get("hub.verify_token", ""), token):
            return HttpResponse(q.get("hub.challenge", ""), content_type="text/plain")
        return HttpResponse(status=403)
    if request.method != "POST":
        return HttpResponse(status=405)
    if int(request.META.get("CONTENT_LENGTH") or 0) > MAX_BODY:
        return HttpResponse(status=413)
    from .desk import DESK
    if DESK is None:
        return HttpResponse(status=503)                       # Meta tries again
    status = DESK.instagram(request.body, request.headers.get("X-Hub-Signature-256", ""))
    return HttpResponse("ok" if status == 200 else "", status=status, content_type="text/plain")


@csrf_exempt                           # amoCRM's server, not a signed-in browser: the key in the address is the check
def amocrm(request: HttpRequest) -> HttpResponse:
    if not _ours(request):
        return HttpResponse(status=404)
    if request.method != "POST":
        return HttpResponse(status=405)
    if int(request.META.get("CONTENT_LENGTH") or 0) > MAX_BODY:
        return HttpResponse(status=413)
    from .desk import DESK
    if DESK is None:
        return HttpResponse(status=503)                       # amoCRM tries again
    status = DESK.amocrm(request.POST, request.GET.get("key", ""))
    return HttpResponse("ok" if status == 200 else "", status=status, content_type="text/plain")


@csrf_exempt                           # the bridge beside the runtime, not a signed-in browser: the shared secret is the check
def telegram_account(request: HttpRequest) -> HttpResponse:
    if not _ours(request):
        return HttpResponse(status=404)
    if request.method != "POST":
        return HttpResponse(status=405)
    secret = ch.account_secret(os.environ)
    given = request.headers.get("Authorization", "")
    if not secret or not hmac.compare_digest(given.encode("utf-8"), f"Bearer {secret}".encode("utf-8")):
        return HttpResponse(status=401)
    if int(request.META.get("CONTENT_LENGTH") or 0) > MAX_BODY:
        return HttpResponse(status=413)
    try:
        body = json.loads(request.body)
    except ValueError:
        return HttpResponse(status=400)
    if not isinstance(body, dict):
        return HttpResponse(status=400)
    from .desk import DESK
    if DESK is None:
        return HttpResponse(status=503)                       # the bridge sends it again
    try:
        status = DESK.account(body)
    except Exception:                                         # the database: not kept, so the bridge sends it again
        return HttpResponse(status=503)
    return HttpResponse("ok" if status == 200 else "", status=status, content_type="text/plain")


def made(request: HttpRequest, name: str) -> HttpResponse:
    """A picture the seller made, while the desk keeps it for Instagram (Desk.public_picture); 404 for any other name,
    on any other front, or later."""
    if not _ours(request):
        return HttpResponse(status=404)
    if request.method != "GET":
        return HttpResponse(status=405)
    from .desk import DESK
    kept = DESK.made_picture(name) if DESK is not None else None
    if kept is None:
        return HttpResponse(status=404)
    resp = HttpResponse(kept[0], content_type=kept[1])
    resp["Cache-Control"] = "no-store"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp
