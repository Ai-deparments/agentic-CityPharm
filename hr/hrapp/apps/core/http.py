"""How the pages' API answers, in the shape the pages have always read (before Django too): data as JSON (`answer`;
times as ISO text), a refusal as {"error": "<a sentence in the page's language>", "code": "<setup_text key>"}
(`refuse`), 404 for an address or a method a view does not have (`methods`).
And the live pages: server-sent events (`live_stream`, `event_stream`) that end when the page goes or the server
stops, each holding one of the site's places (`OnClose` gives it back whatever happens)."""

from __future__ import annotations

import functools
import json
import threading
import time
from datetime import date, datetime
from typing import Any, Callable, Dict, Iterable, Iterator, Optional, Tuple

from django.http import HttpRequest, HttpResponse, JsonResponse, StreamingHttpResponse

from hrapp import service
from hrapp.setup_text import text

JSON_LIMIT = 16 * 1024            # a change sent as JSON, unless its view allows more (core.middleware.body_limit)
KEEP_ALIVE = 15.0                 # seconds: a quiet live page hears this often that it is still connected
TICK = 1.0                        # seconds: how often a waiting stream looks whether its server is stopping
QUIET = b": keep-alive\n\n"


class PlainEncoder(json.JSONEncoder):
    """What json cannot write by itself: times as ISO text, bytes as nothing, everything else as text."""

    def default(self, value: Any) -> Any:
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        if isinstance(value, (bytes, bytearray, memoryview)):
            return None
        return str(value)


def answer(data: Any, status: int = 200) -> JsonResponse:
    return JsonResponse(data, status=status, encoder=PlainEncoder, safe=False, json_dumps_params={"ensure_ascii": False})


def first_line(exc: BaseException) -> str:
    """An unexpected error as one short line for the page."""
    return (str(exc).splitlines() or [type(exc).__name__])[0][:300]


def not_found(request: HttpRequest, *args: Any, **kwargs: Any) -> JsonResponse:
    """An address (or a method on it) the pages' API does not have: 404, as JSON like every other answer."""
    return answer({"error": "not found"}, 404)


def server_error(request: HttpRequest, *args: Any, **kwargs: Any) -> JsonResponse:
    return answer({"error": "the server could not answer"}, 500)


def methods(*allowed: str) -> Callable[[Callable[..., HttpResponse]], Callable[..., HttpResponse]]:
    """A view for these HTTP methods only (`@methods("GET")`); any other answers 404, as the pages' API always has.
    Put it above `requires`: a wrong method is refused before anyone is asked to sign in."""
    def wrap(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
        @functools.wraps(view)
        def only(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
            if request.method not in allowed:
                return not_found(request)
            return view(request, *args, **kwargs)
        return only
    return wrap


def lang_of(request: HttpRequest) -> str:
    """The language of the sentences the server writes for a page (?lang=en|uz|ru), else the one chosen on this server.
    Those sentences (setup_text.TEXT) are in English and Uzbek: a Russian page gets the Uzbek ones, as its texts not yet
    translated do (frontend/src/lib/i18n.ts)."""
    lang = request.GET.get("lang", "")
    if lang == "ru":
        return "uz"
    return lang if lang in ("en", "uz") else service.ui_lang()


def refuse(request: HttpRequest, status: int, code: str, extra: Optional[Dict[str, Any]] = None, **detail: Any) -> JsonResponse:
    """A refusal: the sentence for `code` in the page's language (setup_text.TEXT), the code, and `extra` fields."""
    return answer({"error": text(code, lang_of(request), **detail), "code": code, **(extra or {})}, status)


class BodyError(ValueError):
    pass


def json_body(request: HttpRequest) -> Dict[str, Any]:
    """The JSON object sent (core.middleware.JsonOnlyMiddleware already checked its type and size); BodyError when
    it is not an object."""
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        raise BodyError("bad json") from None
    if not isinstance(data, dict):
        raise BodyError("bad json")
    return data


def sse(event: Dict[str, Any]) -> bytes:
    """One server-sent event."""
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n".encode("utf-8")


def live_stream(stopping: threading.Event, poll: Callable[[float], Tuple[bytes, bool]]) -> Iterator[bytes]:
    """A live page's stream: `poll(seconds)` waits up to that long for news and gives (the bytes to send, whether the
    stream has ended). The first answer goes at once, so the page knows it is connected; a quiet stream says so every
    KEEP_ALIVE seconds (a closed page is noticed when that write fails); a stopping server ends it within TICK."""
    chunk, ended = poll(0)
    said = time.monotonic()
    yield chunk or QUIET
    while not ended and not stopping.is_set():
        chunk, ended = poll(TICK)
        if chunk:
            said = time.monotonic()
            yield chunk
        elif time.monotonic() - said >= KEEP_ALIVE:
            said = time.monotonic()
            yield QUIET


def event_stream(request: HttpRequest, site: Any, events: Iterable[bytes]) -> HttpResponse:
    """A live page: server-sent events, written as they come, while the site has room for one more (LIVE_PAGES; else
    503 and the page says so). The request's database connections go back to the pool before the first event: a page
    left open for hours holds a thread, never a connection."""
    from .site import LIVE_PAGES
    if not site.live_pages.acquire(blocking=False):
        return refuse(request, 503, "web.live_full", n=LIVE_PAGES)

    def run() -> Iterator[bytes]:
        from django.db import connections
        for connection in connections.all(initialized_only=True):
            if not connection.in_atomic_block:
                connection.close()
        yield from events
    return StreamingHttpResponse(OnClose(run(), lambda completed: site.live_pages.release()),
                                 content_type="text/event-stream; charset=utf-8")


class OnClose:
    """A response's chunks, and `finish(completed)` run once when they end (completed: every chunk was handed to the
    connection) or when the response is closed before (the client went away, the server stopped) — also when that
    happens before the first chunk, where a generator's own `finally` would never run."""

    def __init__(self, chunks: Iterator[bytes], finish: Callable[[bool], None]):
        self._chunks, self._finish, self._open = chunks, finish, True
        self._lock = threading.Lock()

    def __iter__(self) -> "OnClose":
        return self

    def __next__(self) -> bytes:
        try:
            return next(self._chunks)
        except StopIteration:
            self._end(True)
            raise
        except BaseException:
            self._end(False)
            raise

    def close(self) -> None:
        self._end(False)

    def _end(self, completed: bool) -> None:
        with self._lock:
            was_open, self._open = self._open, False
        if was_open:
            try:
                close = getattr(self._chunks, "close", None)
                if close is not None:
                    close()
            finally:
                self._finish(completed)
