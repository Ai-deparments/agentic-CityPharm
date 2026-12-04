"""Live progress in the terminal while the AI company works on a question.

    ⠹ Saffon (COO) is thinking… · 12s                 ← one line, redrawn (only in a real terminal)
      → Saffon (COO) asked Analytics: today's sales…  ← one line per step that happened
        · Analytics used pos: sales_summary
      ✓ Analytics answered in 9 s

Fed by the engine's events (turn_start, llm_start, tool_call, turn_end); written to stderr so the answer on stdout can be
piped. Without a terminal it prints only the step lines.
"""

from __future__ import annotations

import itertools
import os
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from .setup_text import text

FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


def _short(s: str, n: int) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1] + "…"


class Progress:
    def __init__(self, lang: str = "en", out=None, live: Optional[bool] = None):
        self.out = out or sys.stderr
        self.live = (hasattr(self.out, "isatty") and self.out.isatty() and os.environ.get("TERM") != "dumb") if live is None else live
        self.lang = lang
        self.agents: Dict[str, Dict[str, Any]] = {}
        self.stack: List[Tuple[str, float]] = []
        self.steps = 0
        self.t0 = time.time()
        self.status = text("pr.start", lang)
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None

    # ---------------------------------------------------------------- lifecycle
    def __enter__(self) -> "Progress":
        if self.live:
            self._thread = threading.Thread(target=self._spin, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(1)
        if self.live:
            with self._lock:
                self.out.write("\r\x1b[2K")
                self.out.flush()

    def _spin(self) -> None:
        for frame in itertools.cycle(FRAMES):
            if self._stop.wait(0.1):
                return
            with self._lock:
                self.out.write(f"\r\x1b[2K{frame} {self.status} · {int(time.time() - self.t0)}s")
                self.out.flush()

    def _line(self, s: str) -> None:
        with self._lock:
            self.out.write(("\r\x1b[2K" if self.live else "") + s + "\n")
            self.out.flush()

    # ---------------------------------------------------------------- events
    def who(self, agent_id: str) -> str:
        a = self.agents.get(agent_id) or {}
        persona, role = a.get("persona"), a.get("name") or agent_id
        return f"{persona} · {role}" if persona and persona.lower() not in role.lower() else role

    def elapsed(self) -> int:
        return int(time.time() - self.t0)

    def event(self, kind: str, **e: Any) -> None:
        t = lambda key, **kw: text(key, self.lang, **kw)   # noqa: E731
        if kind == "ready":
            self.agents = e["org"]["agents"]
        elif kind == "turn_start":
            if self.stack:
                self._line("  → " + t("pr.asks", a=self.who(self.stack[-1][0]), b=self.who(e["agent"]), task=_short(e.get("task", ""), 70)))
            self.stack.append((e["agent"], time.time()))
            self.status = t("pr.thinking", a=self.who(e["agent"]))
        elif kind == "llm_start":
            self.steps += 1
            self.status = t("pr.thinking", a=self.who(e["agent"]))
        elif kind == "tool_call":
            if e.get("name") in ("delegate", "report"):
                return                                       # a delegation shows up as its own → / ✓ lines
            if e.get("name") in ("web_search", "web_fetch"):
                what = (e.get("input") or {}).get("query") or (e.get("input") or {}).get("url") or ""
                self._line("    · " + t("pr." + e["name"], a=self.who(e["agent"]), q=_short(what, 80)))
                return
            self._line("    · " + t("pr.used", a=self.who(e["agent"]), tool=str(e.get("name", "")).replace("__", ": "))
                       + (" ✗" if e.get("error") else ""))
        elif kind == "turn_end":
            agent, started = self.stack.pop() if self.stack else (e["agent"], self.t0)
            if self.stack:
                self._line("  ✓ " + t("pr.done", a=self.who(agent), secs=int(time.time() - started)))
                self.status = t("pr.thinking", a=self.who(self.stack[-1][0]))
