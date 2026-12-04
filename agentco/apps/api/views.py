"""The client apps' HTTP API, endpoint by endpoint (docs/fronts.md):

    GET  /v1/health                      no key; {"ok": true, "db": "ok"} (503 while the database is unreachable)
    GET  /v1/front                       this front: its entry agent and who can be asked
    GET  /v1/agents?user=Aziz            the agents this front can reach (for that person: whom they may ask)
    POST /v1/ask                         {"text": "...", "agent": "hr", "user": "Aziz", "conversation": "web-42",
                                          "stream": false}   header Idempotency-Key: a retry gets the same answer
    GET  /v1/conversations/web-42/messages?user=Aziz&agent=hr&limit=50&before=<cursor>   the history, newest first
    POST /v1/conversations/web-42/new    {"user": "Aziz", "agent": "hr"}   a fresh context (history stays)
    DELETE /v1/conversations/web-42?user=Aziz       the conversation's messages deleted, only when company.yaml
                                                    conversations.people_can_delete is on (otherwise 403)
    GET  /v1/approvals?user=Aziz         approvals waiting for this person
    GET  /v1/media/<ref>                 a picture or video the company made, by the `ref` an answer's media gave
    POST /v1/approvals/12                {"decision": "approve" | "reject", "user": "Aziz"}
    GET  /v1/openapi.json                all of this as an OpenAPI document

Every call but /v1/health needs `Authorization: Bearer <key>` (the front's key_env in the company's .env). The key
belongs on your app's server: never in a browser page or inside a mobile app. `user` is the person your app signed
in (a name or Telegram id from company.yaml `people:`); without it the call is the app's own (on `members` fronts).
The company decides whom an app may name: the front's `acts_for` ("*" = everyone who may use it), the owner only with
`as_owner: true`, approvals only with `approvals: true` (CompanyAPI.acting / approvals_here) — a leaked key never
carries the owner's powers unless the company gave the app those. With "stream": true the answer comes as server-sent
events: one per step while the company works, then `done` (or `error`). Access, reach and approvals are decided by
CompanyAPI, the same rules as the Telegram bots. Conversations (docs/conversations.md): each question is kept with its
answer in a conversation of that user (the one `conversation` names, else the user's default one) with the agent, and
the agent sees its recent messages. A conversation id is the app's own and always belongs to one user: two users
never share one. Refusals are {"error": "<code>", "message": "<a sentence>"}.
"""

from __future__ import annotations

import functools
import json
import queue
import re
import secrets
import threading
import time
import uuid
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from django.http import HttpRequest, HttpResponse, StreamingHttpResponse
from ninja import NinjaAPI
from ninja.errors import AuthenticationError, HttpError, ValidationError
from ninja.parser import Parser
from ninja.security import HttpBearer

from agentco.apps.core.http import KEEP_ALIVE, TICK, OnClose
from agentco.runtime.api import FrontError
from agentco.runtime.conversations import ChatRef, Inbox

from . import schemas

MAX_BODY = 64 * 1024
MAX_TEXT = 8000
CONVERSATION = re.compile(r"[A-Za-z0-9_.:@-]{1,100}")
IDEMPOTENCY_KEY = re.compile(r"[\x21-\x7e]{8,200}")      # printable ASCII, like a UUID
LIMITS = {"task": 600, "text": 2000, "result": 800}
NO_KEY = "missing or wrong API key (Authorization: Bearer <key>)"
Problem = Tuple[int, str, str]                           # (status, error code, message)


# ---------------------------------------------------------------------------------------------------- answers
def reply(data: Any, status: int = 200, headers: Optional[Dict[str, str]] = None) -> HttpResponse:
    """JSON as this API has always written it: UTF-8, times as text."""
    return HttpResponse(json.dumps(data, ensure_ascii=False, default=str).encode("utf-8"), status=status,
                        content_type="application/json; charset=utf-8", headers=headers)


def refusal(status: int, error: str, message: str, headers: Optional[Dict[str, str]] = None) -> HttpResponse:
    return reply({"error": error, "message": message}, status, headers)


def media_out(items: Any) -> List[Dict[str, Any]]:
    """An answer's pictures and videos as this API hands them out: a link as it is; a file the platform made only by
    its reference (`ref`, fetched with GET /v1/media/<ref> and this front's key), never by this server's path."""
    from agentco.runtime.media import file_ref
    out: List[Dict[str, Any]] = []
    for m in items or []:
        if not isinstance(m, dict):
            continue
        if m.get("path"):
            ref = file_ref(m["path"])
            if ref:
                out.append({**{k: v for k, v in m.items() if k != "path"}, "ref": ref})
        elif m.get("url"):
            out.append(dict(m))
    return out


def not_found(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    return refusal(404, "not_found", "no such endpoint")


def server_error(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    return refusal(500, "server", "the company could not answer this request")


# ---------------------------------------------------------------------------------------------------- the key, the body
class FrontKey(HttpBearer):
    """`Authorization: Bearer <key>`: the key of the front the request came through (its key_env in the .env)."""

    def authenticate(self, request: HttpRequest, token: str) -> Any:
        front = request.agentco_front                            # type: ignore[attr-defined]
        given = token.strip().encode("utf-8")
        return front if given and secrets.compare_digest(given, front.key.encode("utf-8")) else None


class JsonObject(Parser):
    """A request's body: a JSON object of at most MAX_BODY bytes (read only after the key was checked)."""

    def parse_body(self, request: HttpRequest) -> Dict[str, Any]:
        if len(request.body) > MAX_BODY:
            raise ValueError("too big")
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError("not an object")
        return data


def key_required(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
    """For the OpenAPI document, which is not an endpoint: the front's key, like every call but /v1/health."""
    @functools.wraps(view)
    def checked(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if not FrontKey()(request):
            return refusal(401, "key", NO_KEY)
        return view(request, *args, **kwargs)
    return checked


api = NinjaAPI(title="Agent Company: the client apps' API", version="1", description=__doc__,
               urls_namespace="client_api", auth=FrontKey(), parser=JsonObject(),
               openapi_url="/v1/openapi.json", docs_url=None, docs_decorator=key_required)
BAD_BODY = f"send a JSON object of at most {MAX_BODY // 1024} KB"


@api.exception_handler(AuthenticationError)
def _no_key(request: HttpRequest, exc: Exception) -> HttpResponse:
    return refusal(401, "key", NO_KEY)


@api.exception_handler(HttpError)
def _http_error(request: HttpRequest, exc: HttpError) -> HttpResponse:
    if exc.status_code == 400:                                   # the body is not JSON, too big, or not an object
        return refusal(400, "body", BAD_BODY)
    return refusal(exc.status_code, "error", str(exc))


@api.exception_handler(ValidationError)
def _invalid(request: HttpRequest, exc: ValidationError) -> HttpResponse:
    first = exc.errors[0] if exc.errors else {}
    loc = list(first.get("loc", ()))
    where = ".".join(str(p) for p in (loc[2:] if loc[:1] == ["body"] else loc[1:]))   # ("body", "data", "text") → text
    return refusal(400, "body", f"{where}: {first.get('msg')}" if where else BAD_BODY)


# ---------------------------------------------------------------------------------------------------- who is asking
def _person(front: Any, user: Any) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[str, str]]]:
    """The person the app acts for, or why it may not: (person, None) / (None, (error code, message))."""
    if user in (None, ""):
        return None, None
    person = front.api.person(name=str(user))
    if person is None:
        return None, ("user", f"unknown user '{user}': not in company.yaml people")
    try:
        front.api.acting(front.fid, person)
    except FrontError as exc:
        return None, (exc.code, str(exc))
    return person, None


def _approvals_here(front: Any) -> Optional[HttpResponse]:
    if front.api.approvals_here(front.fid):
        return None
    return refusal(403, "approvals", f"approvals are not decided through this app (company.yaml fronts: "
                                     f"{front.fid}: approvals: true switches it on)")


def _chat(front: Any, conversation: Optional[str], user: Any) -> Tuple[Optional[ChatRef], Optional[Problem]]:
    """The chat behind an app's conversation id: always inside one user (or the app's own calls)."""
    person, err = _person(front, user)
    if err:
        return None, (403, *err)
    if person is not None and not front.api.may_use(front.fid, person):
        return None, (403, "access", front.api.say("no_access"))
    if person is None and front.api.front(front.fid).get("access") != "members":
        return None, (403, "access", "this front is for the owner: send \"user\"")
    if conversation is not None and not CONVERSATION.fullmatch(conversation):
        return None, (400, "conversation", "a conversation id is 1-100 letters, digits or _.:@-")
    owner = f"user:{person['name']}" if person else "app"
    return ChatRef(front.fid, f"{owner}/{conversation or 'default'}", "api", person["name"] if person else None), None


def _front_error(exc: FrontError) -> HttpResponse:
    return refusal(404 if exc.code == "who" else 403, exc.code, str(exc))


# ---------------------------------------------------------------------------------------------------- the front
@api.get("/v1/health", auth=None, response={200: schemas.Health, 503: schemas.Health},
         summary="Is this front able to answer?", description="For a load balancer or a monitor; no key.")
def health(request: HttpRequest) -> HttpResponse:
    db = request.agentco_front.api.engine.store.ping()          # type: ignore[attr-defined]
    return reply({"ok": db, "db": "ok" if db else "down"}, 200 if db else 503)


@api.get("/v1/front", response={200: schemas.FrontInfo, 401: schemas.Refusal}, summary="This front")
def front_info(request: HttpRequest) -> HttpResponse:
    front = request.auth                                          # type: ignore[attr-defined]
    api_, fid = front.api, front.fid
    info = api_.front(fid)
    return reply({"id": fid, "label": info.get("label"), "company": api_.org["company"]["name"], "entry": api_.entry(fid),
                  "access": info.get("access"), "departments": api_.departments(fid)})


@api.get("/v1/agents", response={200: schemas.Agents, 401: schemas.Refusal, 403: schemas.Refusal},
         summary="Whom this front, or this person, may ask")
def agents(request: HttpRequest, user: str = "") -> HttpResponse:
    front = request.auth                                          # type: ignore[attr-defined]
    api_, fid = front.api, front.fid
    person, err = _person(front, user)
    if err:
        return refusal(403, *err)
    if person is not None and not api_.may_use(fid, person):
        return refusal(403, "access", api_.say("no_access"))
    scope = api_.principal(fid, person, app=person is None)
    found = [{"id": aid, "name": a["name"], "persona": a.get("persona"), "role": a.get("role", ""),
              "department": a["department"]}
             for aid, a in api_.engine.agents.items()
             if api_.can_reach(fid, aid) and (scope is None or aid in scope) and a.get("kind") != "job"]
    try:
        entry = api_.entry_for(fid, scope)
    except FrontError:
        entry = None
    return reply({"entry": entry, "agents": found})


# ---------------------------------------------------------------------------------------------------- conversations
@api.get("/v1/conversations/{conversation}/messages",
         response={200: schemas.History, 400: schemas.Refusal, 401: schemas.Refusal, 403: schemas.Refusal,
                   404: schemas.Refusal}, by_alias=True, summary="A conversation's messages, newest first")
def history(request: HttpRequest, conversation: str, user: str = "", agent: str = "", limit: str = "50",
            before: str = "") -> HttpResponse:
    front = request.auth                                          # type: ignore[attr-defined]
    api_, fid = front.api, front.fid
    chat, err = _chat(front, conversation, user)
    if err:
        return refusal(*err)
    person = api_.person(name=user) if user else None
    try:
        agent_id = api_.resolve(fid, agent or None, api_.principal(fid, person, app=person is None))
    except FrontError as exc:
        return _front_error(exc)
    vid = api_.engine.conversations.find_conversation(chat, agent_id)
    if vid is None:
        return reply({"conversation": conversation, "agent": agent_id, "messages": [], "next": None})
    if not (limit or "50").isdigit():
        return refusal(400, "limit", "limit is a number of messages (1-200)")
    try:
        rows, cursor = api_.engine.conversations.page(vid, before or None, int(limit or 50))
    except ValueError:
        return refusal(400, "before", "before must be the `next` value of the previous page")
    return reply({"conversation": conversation, "agent": agent_id, "next": cursor, "messages": [
        {"id": r["id"], "at": r["created_at"].isoformat(), "from": "agent" if r["direction"] == "out" else "user",
         "sender": r.get("sender"), "status": r["status"], "text": r["body"],
         "media": None if r.get("media") is None else media_out(r["media"])} for r in rows]})


@api.post("/v1/conversations/{conversation}/new",
          response={200: schemas.NewConversation, 400: schemas.Refusal, 401: schemas.Refusal, 403: schemas.Refusal,
                    404: schemas.Refusal}, summary="A fresh context with an agent (the history stays)")
def new_conversation(request: HttpRequest, conversation: str,
                     data: Optional[schemas.NewConversationIn] = None) -> HttpResponse:
    front, data = request.auth, data or schemas.NewConversationIn()     # type: ignore[attr-defined]
    api_, fid = front.api, front.fid
    chat, err = _chat(front, conversation, data.user)
    if err:
        return refusal(*err)
    person = api_.person(name=str(data.user)) if data.user else None
    try:
        agent = api_.resolve(fid, data.agent or None, api_.principal(fid, person, app=person is None))
    except FrontError as exc:
        return _front_error(exc)
    return reply({"conversation": conversation, "agent": agent, "reset": api_.new_conversation(chat, agent)})


@api.delete("/v1/conversations/{conversation}",
            response={200: schemas.Deleted, 400: schemas.Refusal, 401: schemas.Refusal, 403: schemas.Refusal},
            summary="Delete a conversation's messages",
            description="Only when company.yaml `conversations.people_can_delete` is on: the company keeps its "
                        "people's messages (decisions/009).")
def delete_conversation(request: HttpRequest, conversation: str, user: str = "") -> HttpResponse:
    front = request.auth                                          # type: ignore[attr-defined]
    chat, err = _chat(front, conversation, user)
    if err:
        return refusal(*err)
    if not front.api.may_delete(front.api.person(name=user) if user else None):
        return refusal(403, "keep", "conversations are kept by the company; only it can delete them "
                                    "(company.yaml conversations.people_can_delete)")
    return reply({"conversation": conversation, "deleted": front.api.forget_chat(chat)})


# ---------------------------------------------------------------------------------------------------- approvals
@api.get("/v1/approvals", response={200: schemas.Approvals, 401: schemas.Refusal, 403: schemas.Refusal},
         summary="Approvals waiting for this person", description="Only with the front's `approvals: true`.")
def approvals(request: HttpRequest, user: str = "") -> HttpResponse:
    front = request.auth                                          # type: ignore[attr-defined]
    off = _approvals_here(front)
    if off is not None:
        return off
    person, err = _person(front, user)
    if person is None:
        return refusal(403, *(err or ("user", "user is required: approvals belong to a person")))
    keep = ("id", "ts", "agent", "approver", "action", "amount_uzs", "reason")
    return reply({"approvals": [{k: a.get(k) for k in keep} for a in front.api.pending(front.fid, person)]})


@api.post("/v1/approvals/{int:approval_id}",
          response={200: schemas.Decided, 400: schemas.Refusal, 401: schemas.Refusal, 403: schemas.Refusal,
                    404: schemas.Refusal}, summary="Approve or reject", description="Only with `approvals: true`.")
def decide(request: HttpRequest, approval_id: int, data: Optional[schemas.DecisionIn] = None) -> HttpResponse:
    front, data = request.auth, data or schemas.DecisionIn()           # type: ignore[attr-defined]
    off = _approvals_here(front)
    if off is not None:
        return off
    person, err = _person(front, data.user)
    if person is None:
        return refusal(403, *(err or ("user", "user is required: approvals are decided by a person")))
    if data.decision not in ("approve", "reject"):
        return refusal(400, "decision", 'decision must be "approve" or "reject"')
    try:
        message = front.api.decide(front.fid, person, approval_id, data.decision == "approve")
    except FrontError as exc:
        return refusal(404 if exc.code == "approval_missing" else 403, exc.code, str(exc))
    return reply({"id": approval_id, "decision": data.decision, "message": message,
                  "media": media_out(front.api.engine.take_media())})


@api.get("/v1/media/{folder}/{name}", response={401: schemas.Refusal, 404: schemas.Refusal},
         summary="A picture or video the company made")
def media_file(request: HttpRequest, folder: str, name: str) -> HttpResponse:
    """The bytes of a file an answer's media named by `ref` (made files are kept two days). Only files the platform
    made itself, only pictures and videos (read from their first bytes), only with this front's key."""
    from agentco.runtime.media import MIME, made_file, sniff
    path = made_file(f"{folder}/{name}")
    data = path.read_bytes() if path is not None else b""
    kind = sniff(data)
    if kind is None:
        return refusal(404, "not_found", "no such file: a made file is kept two days")
    return HttpResponse(data, content_type=MIME[kind[1]],
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
                                 "Content-Disposition": f"inline; filename=\"file{kind[1]}\""})


# ---------------------------------------------------------------------------------------------------- asking
@api.post("/v1/ask", response={200: schemas.Answer, 400: schemas.Refusal, 401: schemas.Refusal, 403: schemas.Refusal,
                               404: schemas.Refusal, 409: schemas.Refusal, 413: schemas.Refusal, 422: schemas.Refusal,
                               429: schemas.Refusal, 502: schemas.Refusal},
          summary="Ask the company",
          description="The answer as JSON, or with `stream: true` as server-sent events (`start`, each step, then "
                      "`done` or `error`). Header `Idempotency-Key` (8-200 printable characters, a UUID is ideal): a "
                      "retry gets the same answer, never a second run. 429 with Retry-After: too many questions at once "
                      "on this front.")
def ask(request: HttpRequest, data: Optional[schemas.AskIn] = None) -> HttpResponse:
    front, data = request.auth, data or schemas.AskIn()                # type: ignore[attr-defined]
    api_, fid = front.api, front.fid
    text = (data.text or "").strip()
    if not text:
        return refusal(400, "text", "text is required")
    if len(text) > MAX_TEXT:
        return refusal(413, "text", f"text is longer than {MAX_TEXT} characters")
    person, err = _person(front, data.user)
    if err:
        return refusal(403, *err)
    chat, err2 = _chat(front, None if data.conversation in (None, "") else str(data.conversation), data.user)
    if err2:
        return refusal(*err2)
    try:                                  # refusals before any work starts
        if person is not None and not api_.may_use(fid, person):
            raise FrontError(api_.say("no_access"), "access")
        if person is None and api_.front(fid).get("access") != "members":
            raise FrontError("this front is for the owner: send \"user\"", "access")
        agent = api_.resolve(fid, data.agent or None, api_.principal(fid, person, app=person is None))
    except FrontError as exc:
        if exc.code in ("forbidden", "reach"):          # kept for the company: someone asked whom they may not
            api_.refused(fid, chat, person, exc.agent, text, exc.code)
        return _front_error(exc)
    idem = request.headers.get("Idempotency-Key")
    if idem is not None and not IDEMPOTENCY_KEY.fullmatch(idem):
        return refusal(400, "idempotency_key", "Idempotency-Key: 8-200 printable characters (a UUID is ideal)")
    if not front.slots.acquire(timeout=front.queue_seconds):   # before the key is claimed: "busy" never spends it
        return refusal(429, "busy", "too many questions at once on this front; try again shortly", {"Retry-After": "5"})
    try:
        claimed = None
        if idem is not None:                  # a retry of a question already asked gets that answer, never a second run
            claimed = f"{chat.external_id}#{idem}"
            state, row = front.inbox.claim(fid, claimed, Inbox.fingerprint(text, agent, chat.external_id))
            if state != "new":
                front.slots.release()
                return _replayed(front, state, row)
        work = _Work(front, text, person, agent, chat, claimed)
    except BaseException:
        front.slots.release()
        raise
    if data.stream:
        return work.streamed()
    return work.answered(data.conversation or None)


def _replayed(front: Any, state: str, row: Dict[str, Any]) -> HttpResponse:
    """An Idempotency-Key seen before: the same answer again, or why there is none."""
    if state == "mismatch":
        return refusal(422, "idempotency_key", "this Idempotency-Key was used for a different request")
    if state == "busy":
        return refusal(409, "in_progress", "this question is still being answered; retry in a moment")
    if state == "failed":
        return refusal(409, "failed_before", "this question failed before; send it with a new Idempotency-Key")
    answer = front.inbox.answer(row["reply_id"]) if row.get("reply_id") else None
    if answer is None:
        return refusal(409, "no_answer", "this question was answered, but its answer is no longer kept")
    return reply({"agent": answer["agent"], "answer": answer["body"], "media": media_out(answer.get("media")),
                  "message_id": answer["id"], "replayed": True}, headers={"Idempotent-Replayed": "true"})


def _trim(event: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in event.items():
        if k in ("usage",):
            continue
        if k == "input":
            v = json.dumps(v, ensure_ascii=False, default=str)[:600]
        elif isinstance(v, str) and k in LIMITS:
            v = v[: LIMITS[k]]
        elif not isinstance(v, (str, int, float, bool, type(None), list, dict)):
            v = str(v)
        out[k] = v
    return out


def _describe(exc: Exception) -> Problem:
    from agentco.checks import claude_error
    from agentco.runtime.engine import BudgetExceeded
    from agentco.setup_text import text
    if isinstance(exc, FrontError):
        return (404 if exc.code == "who" else 403), exc.code, str(exc)
    if isinstance(exc, BudgetExceeded):
        return 429, "budget", str(exc)
    res = claude_error(exc)
    return 502, res.code, text(res.code, "en", detail=res.detail)


class _Work:
    """One question being answered for an app: the run's steps come to this front (HttpFront._event, by the run's
    trace), the answer goes back as JSON or as server-sent events. The front's slot is held until the work is really
    done — also when the app went away meanwhile (the company still finishes it, and marks the answer undelivered)."""

    def __init__(self, front: Any, text: str, person: Optional[Dict[str, Any]], agent: str, chat: ChatRef,
                 claimed: Optional[str]):
        self.front, self.text, self.person, self.agent, self.chat, self.claimed = front, text, person, agent, chat, claimed
        self.trace = uuid.uuid4().hex[:12]
        self.events: "queue.Queue[Tuple[str, Dict[str, Any]]]" = queue.Queue()
        self.result: Dict[str, Any] = {}
        self.cost = 0.0
        front.runs[self.trace] = self.events

    def run(self) -> None:
        api_ = self.front.api
        try:
            self.result["turn"] = api_.ask(self.front.fid, self.text, person=self.person, agent=self.agent,
                                           anonymous=self.person is None, trace=self.trace, chat=self.chat)
            self.result["media"] = media_out(api_.engine.take_media())   # pictures and videos made while answering
            self.result["answer"] = api_.take_answer()
        except Exception as exc:  # noqa: BLE001 — reported to the caller as an error object
            self.result["error"] = exc
        finally:
            if self.claimed:
                try:
                    self.front.inbox.finish(self.front.fid, self.claimed, "failed" if "error" in self.result else "done",
                                            type(self.result["error"]).__name__ if "error" in self.result else None,
                                            getattr(self.result.get("turn"), "message_id", None))
                except Exception:  # noqa: BLE001
                    pass
            self.events.put(("__end__", {}))

    def _done(self, delivered: bool) -> None:
        """The work is over and the answer was sent, or not: the run's queue and the front's slot go back."""
        if not delivered:
            self.front.api.undelivered(self.result.get("answer"), "http: the caller went away")
        self.front.runs.pop(self.trace, None)
        self.front.slots.release()

    def _summary(self) -> Dict[str, Any]:
        turn = self.result["turn"]
        return {"run": self.trace, "agent": turn.agent, "answer": turn.text, "steps": turn.steps, "tools": turn.tool_calls,
                "cost_usd": round(self.cost, 6), "media": self.result.get("media", [])}

    def answered(self, conversation: Any) -> HttpResponse:
        """The answer as JSON, once the work is done (in this request's thread)."""
        try:
            self.run()
            while True:
                kind, event = self.events.get()
                if kind == "__end__":
                    break
                if kind == "llm_end":
                    self.cost += float(event.get("cost") or 0)
        except BaseException:
            self._done(True)
            raise
        if "error" in self.result:
            self._done(True)
            return refusal(*_describe(self.result["error"]))
        body = json.dumps({**self._summary(), "conversation": conversation, "message_id": self.result["turn"].message_id},
                          ensure_ascii=False, default=str).encode("utf-8")
        response = StreamingHttpResponse(OnClose(iter([body]), self._done),       # completed = handed over in full
                                         content_type="application/json; charset=utf-8")
        response["Content-Length"] = str(len(body))            # one piece, not chunked: whether it was sent is known
        return response

    def streamed(self) -> HttpResponse:
        """The steps as server-sent events while the company works (in a thread of its own), then `done` or `error`."""
        worker = threading.Thread(target=self.run, name=f"api-{self.trace}", daemon=True)
        worker.start()

        def events() -> Iterator[bytes]:
            yield self._event("start", {"run": self.trace})
            said = time.monotonic()
            while True:
                try:
                    kind, event = self.events.get(timeout=TICK)
                except queue.Empty:
                    if self.front.stopping.is_set():
                        return                                   # the runtime stops: the answer stays undelivered
                    if time.monotonic() - said >= KEEP_ALIVE:
                        said = time.monotonic()
                        yield b": keep-alive\n\n"
                    continue
                if kind == "__end__":
                    break
                if kind == "llm_end":
                    self.cost += float(event.get("cost") or 0)
                said = time.monotonic()
                yield self._event(kind, _trim(event))
            if "error" in self.result:
                status, error, message = _describe(self.result["error"])
                yield self._event("error", {"status": status, "error": error, "message": message})
            else:
                yield self._event("done", {**self._summary(), "message_id": self.result["turn"].message_id})
            delivered.append(True)                                # asked for more: the last event was written

        def finished(completed: bool) -> None:
            worker.join()                                         # the slot stays taken until the work is really done
            self._done(bool(delivered))
        delivered: list = []
        return StreamingHttpResponse(OnClose(events(), finished), content_type="text/event-stream; charset=utf-8")

    @staticmethod
    def _event(kind: str, data: Dict[str, Any]) -> bytes:
        return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n".encode("utf-8")
