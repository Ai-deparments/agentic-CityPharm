"""HTTP API front: the company for the client's own apps — a website's backend, a mobile app's server, a CRM, a bot
written in aiogram — anything that can send HTTP. Its endpoints, their key and their answers are a Django app
(agentco/apps/api: GET /v1/openapi.json lists them; docs/fronts.md); this module is the front inside the runtime:
its own server (cheroot, agentco/config/wsgi.py) on the front's host and port, how many questions it answers at
once, and the steps of each run it started, routed back to that request.

The front listens on 127.0.0.1; the internet reaches it over HTTPS through `public_url` (agentco/public.py: Caddy
with a free certificate), never in plain HTTP (the plan refuses another host without it).
"""

from __future__ import annotations

import queue
import threading
from typing import Any, Dict, Optional, Tuple

from .api import CompanyAPI
from .conversations import Inbox

QUEUE_SECONDS = 20.0      # a question waits this long for a free slot before "busy, retry" (429 with Retry-After)
EVENTS = ("turn_start", "llm_start", "llm_end", "tool_call", "turn_end")
THREADS = 64              # the server's whole pool: questions waiting for a slot hold a thread, cheaply
TIMEOUT = 120             # an idle or stalled connection gives its thread back
MAX_BODY = 2 ** 20        # cheroot refuses more outright (413); the endpoints take a JSON object of 64 KB
STOP_SECONDS = 10.0       # stop() waits this long for answers still being written, then leaves them to finish


class HttpFront:
    def __init__(self, api: CompanyAPI, fid: str, key: str, concurrency: int = 4):
        front = api.front(fid)
        if front.get("type") != "api":
            raise ValueError(f"front '{fid}' is not an API front")
        if len(key) < 16:
            raise ValueError(f"the key for front '{fid}' is too short (use 16+ random characters)")
        self.api, self.fid, self.key = api, fid, key
        self.host, self.port = front.get("host", "127.0.0.1"), int(front.get("port", 8300))
        self.slots = threading.BoundedSemaphore(concurrency)
        self.queue_seconds = QUEUE_SECONDS          # measured: an instant 429 made 100 apps send 13 640 retries
        self.inbox = Inbox(api.engine.store)
        self.runs: Dict[str, "queue.Queue[Tuple[str, Dict[str, Any]]]"] = {}
        self.stopping = threading.Event()           # the runtime stops: streamed answers end (the work goes on)
        self._server: Any = None
        for kind in EVENTS:          # every step of a run this front started goes to that run's queue (see Engine.trace)
            api.engine.hub.subscribe(kind, lambda _k=kind, **e: self._event(_k, e), owner=f"front:{fid}")

    def _event(self, kind: str, event: Dict[str, Any]) -> None:
        trace = self.api.engine.trace()
        q = self.runs.get(trace) if trace else None
        if q is not None:
            q.put((kind, event))

    def start(self) -> "HttpFront":
        """Listen now (OSError when the port is taken) and answer in threads of this process."""
        from agentco.config.wsgi import app_for, server
        self._server = server((self.host, self.port), app_for(front=self), THREADS, TIMEOUT, MAX_BODY,
                              f"agentco-api-{self.fid}")
        threading.Thread(target=self._server.serve, name=f"api-front-{self.fid}", daemon=True).start()
        return self

    def stop(self) -> None:
        if self._server is None:
            return
        self.stopping.set()
        stopping = threading.Thread(target=self._server.stop, name=f"api-front-{self.fid}-stop", daemon=True)
        stopping.start()
        stopping.join(STOP_SECONDS)                  # the port is free at once; a long answer may still be finishing

    @property
    def url(self) -> str:
        port = self._server.bind_addr[1] if self._server is not None else self.port
        return f"http://{self.host}:{port}"
