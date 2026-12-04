"""The test board (/board): ask any agent a question and watch it being answered — who asked whom, the tools, the cost.
One question at a time (a clear picture, no double spend), for agents.ask: it spends the company's budget.

    POST /api/ask       {"question", "agent"} → {"run"}
    GET  /api/events    ?run=… server-sent events of that question, from its first event
"""

from __future__ import annotations

from typing import Tuple

from django.http import HttpRequest, HttpResponse

from agentco.apps.accounts.access import requires
from agentco.apps.core.http import BodyError, answer, event_stream, json_body, live_stream, methods, sse
from agentco.apps.core.middleware import body_limit
from agentco.apps.core.site import current


@methods("POST")
@requires("agents.ask")
@body_limit(20000)
def ask(request: HttpRequest) -> HttpResponse:
    try:
        body = json_body(request)
    except BodyError:
        return answer({"error": "bad json"}, 400)
    question = str(body.get("question") or "").strip()[:4000]
    if not question:
        return answer({"error": "empty question"}, 400)
    run = current().start_run(body.get("agent") or None, question)
    if run is None:
        return answer({"error": "busy"}, 409)
    return answer({"run": run.id})


@methods("GET")
@requires("agents.ask")
def events(request: HttpRequest) -> HttpResponse:
    site = current()
    run = site.runs.get(request.GET.get("run", ""))
    if run is None:
        return answer({"error": "no such run"}, 404)
    sent = 0

    def poll(seconds: float) -> Tuple[bytes, bool]:
        nonlocal sent
        with run.cond:
            if sent >= len(run.events) and not run.done and seconds:
                run.cond.wait(seconds)
            new, finished = run.events[sent:], run.done
        sent += len(new)
        return b"".join(sse(e) for e in new), finished
    return event_stream(request, site, live_stream(site.stopping, poll))
