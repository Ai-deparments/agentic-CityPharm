"""The monitor's data (agentco/apps/pages/services/monitor.py, docs/decisions/010): read-only, for monitor.view.

    GET /api/monitor/meta · feed · item · context · live · stats · people · insights · costs · stream (server-sent events)
    GET /api/org · /api/status        the company's agents and departments; whether it runs, today's spending

An account limited to some departments (docs/web-access.md → Departments) gets their work alone: the labels, the
feed, a question (another department's answers 404, as if there were none), the work in progress and the numbers
of those departments, on the stream too; what only shows the whole company (people, insights, costs, the board's
org and status) answers 403 `auth.departments`.
"""

from __future__ import annotations

import functools
import queue
from typing import Any, Callable, Dict, Iterator, Optional, Tuple

from django.http import HttpRequest, HttpResponse

from agentco import service
from agentco.apps.accounts.access import guard, requires
from agentco.apps.core.http import answer, event_stream, first_line, live_stream, methods, refuse, sse
from agentco.apps.core.site import current
from agentco.apps.pages.services.monitor import MonitorError


def _int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def whole_company(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
    """A read of the whole company: refused to an account limited to some departments (after the permission's check,
    which put who is asking in request.person)."""
    @functools.wraps(view)
    def whole(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if request.person.departments is not None:
            return refuse(request, 403, "auth.departments")
        return view(request, *args, **kwargs)
    return whole


@methods("GET")
@requires("monitor.view")
@whole_company
def org(request: HttpRequest) -> HttpResponse:
    try:
        return answer(current().org_summary())
    except service.ServiceError as exc:
        return answer({"error": str(exc)}, 500)


@methods("GET")
@requires("monitor.view")
@whole_company
def status(request: HttpRequest) -> HttpResponse:
    try:
        return answer(current().status())
    except service.ServiceError as exc:
        return answer({"error": str(exc)}, 500)


def reads(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
    """A monitor read: GET, monitor.view; while its database cannot be read, 503 with the reason (the page shows it)."""
    @methods("GET")
    @requires("monitor.view")
    @functools.wraps(view)
    def read(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        try:
            return view(request, *args, **kwargs)
        except (MonitorError, service.ServiceError) as exc:
            return answer({"error": str(exc), "code": exc.code}, 503)
        except Exception as exc:  # noqa: BLE001 — a sentence for the page, not a dropped connection
            return answer({"error": first_line(exc)}, 500)
    return read


@methods("GET")
def meta(request: HttpRequest) -> HttpResponse:
    """The page's labels (names, colours, settings): for the conversations (monitor.view), the owner's business page
    (business.view) and the Marketing pages (marketing.view, seller.view), whose frame needs them too. Never a
    conversation."""
    person, refusal = guard(request, None)
    if refusal is not None:
        return refusal
    if person.must_change_password:                     # as for every page's data: a new password first
        return refuse(request, 403, "auth.password_change")
    if not any(person.can(p) for p in ("monitor.view", "business.view", "marketing.view", "seller.view")):
        return refuse(request, 403, "auth.forbidden", extra={"permission": "business.view"})
    try:
        return answer(current().monitor.meta(person.departments))
    except (MonitorError, service.ServiceError) as exc:
        return answer({"error": str(exc), "code": exc.code}, 503)


@reads
def feed(request: HttpRequest) -> HttpResponse:
    q = request.GET
    return answer(current().monitor.feed(status=q.get("status", ""), person=_int(q.get("person")), front=q.get("front", ""),
                                         dept=q.get("dept", ""), agent=q.get("agent", ""), words=q.get("q", "")[:200],
                                         rng=q.get("range", ""), before=_int(q.get("before")),
                                         limit=_int(q.get("limit")) or 30, depts=request.person.departments))


def _theirs(request: HttpRequest, mid: int) -> bool:
    """Whether the person asking may see this question: anyone who sees every department, else only a question asked
    of one of theirs (one that does not exist is no one's)."""
    if request.person.departments is None:
        return True
    agent = current().monitor.agent_of(mid)
    return agent is not None and request.person.sees(agent)


@reads
def item(request: HttpRequest) -> HttpResponse:
    mid = _int(request.GET.get("id")) or 0
    found = current().monitor.item(mid) if _theirs(request, mid) else None
    return answer(found) if found else answer({"error": "no such question"}, 404)


@reads
def context(request: HttpRequest) -> HttpResponse:
    mid = _int(request.GET.get("id")) or 0
    return answer(current().monitor.context(mid) if _theirs(request, mid) else {"messages": []})


@reads
def live(request: HttpRequest) -> HttpResponse:
    return answer({"live": current().monitor.live(request.person.departments)})


@reads
def stats(request: HttpRequest) -> HttpResponse:
    return answer(current().monitor.stats(request.GET.get("range", "today"), request.person.departments))


@reads
@whole_company
def people(request: HttpRequest) -> HttpResponse:
    return answer(current().monitor.people(request.GET.get("range", "7d")))


@reads
@whole_company
def insights(request: HttpRequest) -> HttpResponse:
    return answer(current().monitor.insights(request.GET.get("range", "7d")))


@reads
@whole_company
def costs(request: HttpRequest) -> HttpResponse:
    return answer(current().monitor.costs(request.GET.get("range", "7d")))


def _visible(person: Any, event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """A stream's event as this person may see it: a question card of one of their departments, the work in progress
    of theirs alone; None when there is nothing of theirs in it."""
    if person.departments is None:
        return event
    if event.get("type") == "item":
        return event if person.sees((event.get("item") or {}).get("agent")) else None
    if event.get("type") == "live":
        return {**event, "live": [w for w in event.get("live") or [] if person.sees(w.get("agent"))]}
    return event


@reads
def stream(request: HttpRequest) -> HttpResponse:
    """What changes, as server-sent events: question cards (`item`), the work in progress (`live`), and a `problem`
    while the database cannot be read. The work in progress comes first, so a new page is up to date."""
    site, person = current(), request.person

    def events() -> Iterator[bytes]:
        try:
            first: Optional[dict] = {"type": "live", "live": site.monitor.live(person.departments)}
        except Exception as exc:  # noqa: BLE001
            first = {"type": "problem", "message": first_line(exc)}
        changes = site.watcher.subscribe()

        def poll(seconds: float) -> Tuple[bytes, bool]:
            nonlocal first
            if first is not None:
                chunk, first = sse(first), None
                return chunk, False
            try:
                batch = [changes.get(timeout=seconds)] if seconds else [changes.get_nowait()]
            except queue.Empty:
                return b"", False
            while len(batch) < 100:
                try:
                    batch.append(changes.get_nowait())
                except queue.Empty:
                    break
            shown = (_visible(person, e) for e in batch)
            return b"".join(sse(e) for e in shown if e is not None), False
        try:
            yield from live_stream(site.stopping, poll)
        finally:
            site.watcher.unsubscribe(changes)
    return event_stream(request, site, events())
