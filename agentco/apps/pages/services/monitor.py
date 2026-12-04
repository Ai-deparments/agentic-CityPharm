"""The monitor, the home page of `agentco ui`: who asks what, through which bot or app, how each question was answered
(which agents worked on it, which systems, documents and web pages they used, what it cost) and what looks wrong —
live, as it happens.

It only reads. The fronts and the engine already write everything it shows to the company's database while they work:
the messages, the runs (one per agent turn, delegations as child runs), the audit log (every tool call, with a demo
mark when the data was a system's sample data; the documents a package found) and the usage ledger. The monitor reads
those rows and the company's plan (org.json) for names and colours. It never changes the schema (`migrate=False`) or
a row, and it is open only where the rest of `agentco ui` is: on this computer, with the one-time key
(docs/decisions/010-a-monitoring-page.md).

Live updates come from one `Watcher` thread for all open pages: once a second it asks the database what changed (new
messages, questions answered or failed, work in progress) and hands the changes to each page's event stream.
"""

from __future__ import annotations

import json
import queue
import re
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, Iterable, Iterator, List, Optional, Sequence, Set, Tuple

from agentco import service
from agentco.runtime.clock import company_today, company_tz

PAGE = 30                                  # cards per page of the feed
QUESTION_CHARS, ANSWER_CHARS = 700, 420    # what a card shows; the detail shows everything
TASK_CHARS, INPUT_CHARS = 1500, 1200       # a delegation's task and a tool's input in the detail
TASK_CHARS_SHORT = 160                     # a question or a scheduled task in the Costs view's lists
RANGES = ("today", "7d", "30d")
STALE_MINUTES = 60                         # a run "running" for longer was cut off (conversations.STALE_RUN_MINUTES)
ISSUES = ("delegate_denied", "notify_denied", "budget_stop", "cut_off", "connector_error", "context_error")
URL = re.compile(r"https?://[^\s<>()\"'\]]+")


class MonitorError(RuntimeError):
    """The page cannot show anything yet: no company, no database, or a database the runtime has never prepared."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


def iso(value: Any) -> Optional[str]:
    return value.isoformat() if isinstance(value, datetime) else None


def num(value: Any) -> float:
    return float(value) if isinstance(value, (int, float, Decimal)) else 0.0


def detail_of(raw: Any) -> Dict[str, Any]:
    """An audit row's detail. Long details were cut when they were written, so some are not valid JSON any more: the
    marks that come first (name, error, demo) are still read from the text."""
    if not raw:
        return {}
    try:
        out = json.loads(raw)
        return out if isinstance(out, dict) else {"value": out}
    except (TypeError, ValueError):
        text = str(raw)
        name = re.search(r'"name": "([^"]+)"', text)
        return {"name": name.group(1) if name else "", "error": '"error": true' in text, "demo": '"demo": true' in text,
                "cut": True}


def tsquery(words: str) -> Optional[str]:
    """Words typed in the search box as a prefix query for the messages' full-text index (`simple` config)."""
    found = [w for w in re.findall(r"\w+", words.lower()) if w.strip("_")][:8]
    return " & ".join(f"{w}:*" for w in found) if found else None


class Monitor:
    """What the monitor page shows, from the company's database (read-only: its queries are
    agentco/apps/monitor/managers.py, on a store PostgreSQL keeps from writing) and its plan."""

    def __init__(self, company_dir: Path, store: Any = None, org: Optional[Dict[str, Any]] = None):
        self.company_dir = Path(company_dir)
        self._store, self._fixed_org = store, org
        self._org: Optional[Dict[str, Any]] = None
        self._org_checked = 0.0
        self._org_mtime = 0.0
        self._lock = threading.Lock()

    # ---------------------------------------------------------------- sources
    @property
    def store(self) -> Any:
        with self._lock:
            if self._store is None:
                try:
                    self._store = service.company_store(self.company_dir, migrate=False, pool_max=4, read_only=True)
                except service.ServiceError as exc:
                    raise MonitorError(str(exc), exc.code) from None
            return self._store

    @contextmanager
    def reads(self) -> Iterator[Any]:
        """The monitor's queries (MonitorQueries) for one piece of work: one pooled connection, given back at its end.
        A database the runtime never prepared says what to do."""
        from agentco.apps.monitor.models import QuestionAnswer
        store = self.store
        try:
            with store.using():
                yield store.manager(QuestionAnswer)
        except Exception as exc:
            if _never_prepared(exc):
                raise MonitorError("the company's database has no conversations yet: start the company once "
                                   "(./bin/agentco start)", "db.empty") from None
            raise

    def close(self) -> None:
        with self._lock:
            if self._store is not None and self._fixed_org is None:
                self._store.close()
            self._store = None

    def org(self) -> Dict[str, Any]:
        """The company's plan, read again when it changes (looked at every few seconds, not on every request)."""
        if self._fixed_org is not None:
            return self._fixed_org
        now = time.monotonic()
        if self._org is None or now - self._org_checked > 5:
            path = service.ensure_build(self.company_dir)
            mtime = path.stat().st_mtime
            if self._org is None or mtime != self._org_mtime:
                self._org, self._org_mtime = json.loads(path.read_text(encoding="utf-8")), mtime
            self._org_checked = now
        return self._org

    def tz_name(self) -> str:
        return (self.org().get("company") or {}).get("timezone") or "Asia/Tashkent"

    def since(self, rng: str) -> datetime:
        """The start of a range in the company's time: today, the last 7 or 30 days (today included)."""
        zone = company_tz(self.tz_name()) or timezone.utc
        start = datetime.now(zone).replace(hour=0, minute=0, second=0, microsecond=0)
        return start - timedelta(days={"7d": 6, "30d": 29}.get(rng, 0))

    # ---------------------------------------------------------------- names
    def meta(self, depts: Optional[FrozenSet[str]] = None) -> Dict[str, Any]:
        """Names, colours and settings the page needs to label what it shows. `depts`: for an account limited to these
        departments — only theirs and their agents, and none of company.yaml's people."""
        org = self.org()
        agents = {aid: {"name": a["name"], "persona": a.get("persona"), "role": a.get("role", ""), "tier": a.get("tier"),
                        "model": a.get("model"), "department": a.get("department"), "kind": a.get("kind")}
                  for aid, a in org["agents"].items() if depts is None or dept_of(aid) in depts}
        departments = [{"id": d, "name": v.get("name", d), "color": v.get("color")} for d, v in org["departments"].items()
                       if depts is None or d in depts]
        departments.sort(key=lambda d: (d["id"] != "leadership", d["name"].lower()))
        # CATALOG_DEPARTMENTS (services/org.py): a company that keeps a few departments lists only them in the menu
        from agentco.config.settings import company_setting
        only = [x.strip() for x in company_setting("CATALOG_DEPARTMENTS").split(",") if x.strip()]
        fronts = {fid: {"label": f.get("label") or fid, "type": f.get("type", "telegram")}
                  for fid, f in (org.get("fronts") or {}).items()}
        people = {p["name"]: {"role": p.get("role", ""), "owner": bool(p.get("owner")),
                              "approver_for": p.get("approver_for") or []}
                  for p in org.get("people") or []} if depts is None else {}
        systems = {cap: {"connector": c.get("connector"), "name": c.get("name") or c.get("connector") or cap,
                         "mode": c.get("mode")} for cap, c in (org.get("connectors") or {}).items()}
        llm = org.get("llm") or {}
        return {"company": org["company"]["name"], "language": org.get("language", "uz"), "timezone": self.tz_name(),
                "provider": llm.get("provider", "anthropic"), "budget": num(llm.get("daily_budget_usd", 20)),
                "agents": agents, "departments": departments, "menu": only or None, "fronts": fronts, "people": people, "systems": systems,
                "now": iso(datetime.now(timezone.utc))}

    # ---------------------------------------------------------------- the feed
    def feed(self, status: str = "", person: Optional[int] = None, front: str = "", dept: str = "", agent: str = "",
             words: str = "", rng: str = "", before: Optional[int] = None, limit: int = PAGE,
             depts: Optional[FrozenSet[str]] = None) -> Dict[str, Any]:
        """A page of questions, newest first, as cards. `before`: the last id of the previous page. `depts`: only the
        questions asked of these departments' agents."""
        query = tsquery(words) if words else None
        if words and query is None:
            return {"items": [], "next": None, "now": iso(datetime.now(timezone.utc))}
        limit = max(1, min(int(limit or PAGE), 100))
        with self.reads() as q:
            rows = q.feed(QUESTION_CHARS, ANSWER_CHARS, limit + 1, before=before, status=status,
                          flagged_since=self.since(rng if rng in RANGES else "30d") if status == "flagged" else None,
                          person=person, front=front, agent=agent, dept=dept, words=query,
                          depts=sorted(depts) if depts is not None else None)
            more = len(rows) > limit
            rows = rows[:limit]
            items = self._cards(q, rows)
        return {"items": items, "next": rows[-1]["id"] if more and rows else None, "now": iso(datetime.now(timezone.utc))}

    def cards(self, ids: Iterable[int]) -> List[Dict[str, Any]]:
        ids = sorted({int(i) for i in ids}, reverse=True)
        if not ids:
            return []
        with self.reads() as q:
            return self._cards(q, q.cards(ids, QUESTION_CHARS, ANSWER_CHARS))

    @staticmethod
    def _open_runs(q: Any, rows: Sequence[Dict[str, Any]]) -> Dict[int, int]:
        """Questions being answered, and questions that failed, have no run on their row: the run that answers them."""
        waiting = [r["id"] for r in rows if r["status"] in ("received", "failed") and not r["run_id"]]
        return {r["message_id"]: r["run_id"] for r in q.open_runs(waiting)} if waiting else {}

    @staticmethod
    def _trees(q: Any, roots: Sequence[int]) -> Tuple[Dict[int, List[Dict[str, Any]]], Dict[int, List[Dict[str, Any]]]]:
        """For each question run: its runs (it and its delegations, in order) and its audit rows."""
        runs: Dict[int, List[Dict[str, Any]]] = {}
        events: Dict[int, List[Dict[str, Any]]] = {}
        if not roots:
            return runs, events
        root_of = {}
        for r in q.run_trees(list(roots), TASK_CHARS):
            runs.setdefault(r["root"], []).append(r)
            root_of[r["id"]] = r["root"]
        if root_of:
            for e in q.audit_of_runs(list(root_of)):
                events.setdefault(root_of[e["run_id"]], []).append(e)
        return runs, events

    @staticmethod
    def _flags(q: Any, ids: Sequence[int]) -> Dict[int, str]:
        return {r["message_id"]: r["reason"] for r in q.flags(list(ids))} if ids else {}
    def sources(self, events: Sequence[Dict[str, Any]], answers: Sequence[str] = (),
                systems: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """Where an answer's facts came from: the company's systems (real or demo data), its documents, its memory,
        earlier messages, the web."""
        if systems is None:
            systems = (self.meta_cached() or {}).get("systems", {})
        out: Dict[Tuple[str, str], Dict[str, Any]] = {}
        docs: List[str] = []

        def slot(kind: str, key: str = "", **extra: Any) -> Dict[str, Any]:
            if (kind, key) not in out:
                out[(kind, key)] = {"type": kind, "calls": 0, "errors": 0, **extra}
            return out[(kind, key)]

        for e in events:
            d = detail_of(e.get("detail"))
            if e["kind"] == "sources" and str(e.get("agent", "")).startswith("package:"):
                docs += [s for s in d.get("sources") or [] if isinstance(s, str) and s not in docs]
                continue
            if e["kind"] != "tool":
                continue
            name = str(d.get("name") or "")
            if "__" in name:
                cap, tool = name.split("__", 1)
                system = systems.get(cap)
                s = slot("system" if system else "package", cap, cap=cap, label=(system or {}).get("name") or cap,
                         mode=(system or {}).get("mode"), tools=[], demo=False)
                if tool not in s["tools"]:
                    s["tools"].append(tool)
                s["demo"] = s["demo"] or bool(d.get("demo"))
            elif name in ("web_search", "web_fetch"):
                s = slot("web", links=[])
            elif name == "recall":
                s = slot("memory")
            elif name == "search_history":
                s = slot("history")
            else:
                continue                                  # delegate, report, notify …: the work, not a source
            s["calls"] += 1
            s["errors"] += 1 if d.get("error") else 0
        links: List[str] = []
        for text in answers:
            for url in URL.findall(text or ""):
                url = url.rstrip(".,;:")
                if url not in links:
                    links.append(url)
        if links:
            slot("web", links=[])["links"] = links[:12]
        if docs:
            slot("documents", items=[])["items"] = docs[:20]
        order = {"system": 0, "documents": 1, "package": 2, "memory": 3, "history": 4, "web": 5}
        return sorted(out.values(), key=lambda s: order.get(s["type"], 9))

    def meta_cached(self) -> Optional[Dict[str, Any]]:
        try:
            org = self.org()
        except Exception:  # noqa: BLE001 — labels are a nicety; the data still shows
            return None
        return {"systems": {cap: {"name": c.get("name") or c.get("connector") or cap, "mode": c.get("mode")}
                            for cap, c in (org.get("connectors") or {}).items()}}

    def _cards(self, q: Any, rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        open_runs = self._open_runs(q, rows)
        root_of = {r["id"]: (r["run_id"] or open_runs.get(r["id"])) for r in rows}
        runs, events = self._trees(q, [x for x in root_of.values() if x])
        flags = self._flags(q, [r["id"] for r in rows])
        systems = (self.meta_cached() or {}).get("systems", {})
        out = []
        for r in rows:
            root = root_of[r["id"]]
            tree, evs = runs.get(root, []), events.get(root, [])
            chain: List[str] = []
            for x in tree:
                if x["agent"] not in chain:
                    chain.append(x["agent"])
            seconds = (r["answered_at"] - r["created_at"]).total_seconds() if r["answered_at"] else None
            first = next((x for x in tree if x["id"] == root), None)
            status = "answering" if r["status"] == "received" else r["status"]
            media = r["media"] if isinstance(r["media"], dict) else {}
            out.append({
                "id": r["id"], "at": iso(r["created_at"]), "status": status, "error": r["error"],
                "why": first["error"] if first is not None and status == "failed" else None,
                "question": r["question"], "question_more": (r["question_len"] or 0) > QUESTION_CHARS,
                "voice": bool(media.get("voice")),
                "person": {"id": r["participant_id"], "name": r["display_name"], "kind": r["person_kind"],
                           "member": r["member_name"]},
                "front": r["front"], "chat": {"kind": r["chat_kind"], "title": r["chat_title"]}, "agent": r["agent"],
                "answer": r["answer"], "answer_more": (r["answer_len"] or 0) > ANSWER_CHARS,
                "answer_media": bool(r["answer_media"]), "undelivered": r["answer_status"] == "undelivered",
                "answered_at": iso(r["answered_at"]), "seconds": round(seconds, 1) if seconds is not None else None,
                "run": root, "chain": chain, "cost": round(sum(num(x["cost_usd"]) for x in tree), 6),
                "steps": sum(int(x["steps"] or 0) for x in tree),
                "sources": self.sources(evs, [r["answer"] or ""], systems),
                "issues": sorted({e["kind"] for e in evs if e["kind"] in ISSUES}),
                "approvals": sum(1 for e in evs if e["kind"] == "approval_requested"),
                "flag": flags.get(r["id"]),
            })
        return out

    # ---------------------------------------------------------------- one question in full
    def agent_of(self, mid: int) -> Optional[str]:
        """The agent a question was asked of; None when there is no such question."""
        with self.reads() as q:
            rows = q.agent_of(mid)
        return (rows[0]["agent"] or "") if rows else None

    def item(self, mid: int) -> Optional[Dict[str, Any]]:
        with self.reads() as q:
            rows = q.card(mid, 200000, 200000)
            if not rows:
                return None
            row = rows[0]
            card = self._cards(q, rows)[0]
            root = card["run"]
            answers = q.answers_of_run(root) if row["run_id"] else []
            runs, events = self._trees(q, [root] if root else [])
            tree, evs = runs.get(root, []), events.get(root, [])
            usage = q.usage_by_model([x["id"] for x in tree]) if tree else []
            asked = [detail_of(e["detail"]).get("id") for e in evs if e["kind"] == "approval_requested"]
            asked = [int(a) for a in asked if isinstance(a, (int, str)) and str(a).isdigit()]
            approvals = q.approvals(asked) if asked else []
            who = q.identities_of(row["participant_id"])
        card.update({
            "question": row["question"], "question_more": False,
            "answers": [{"id": a["id"], "at": iso(a["created_at"]), "text": a["body"], "status": a["status"],
                         "error": a["error"], "media": a["media"]} for a in answers],
            "conversation": row["conversation_id"],
            "identities": [{"channel": w["channel"], "username": w["username"]} for w in who],
            "runs": [{"id": x["id"], "parent": x["parent_id"], "agent": x["agent"], "kind": x["kind"], "status": x["status"],
                      "task": x["task"] if x["kind"] == "delegation" else None, "started": iso(x["started_at"]),
                      "finished": iso(x["finished_at"]), "steps": x["steps"], "input_tokens": x["input_tokens"],
                      "output_tokens": x["output_tokens"], "cost": num(x["cost_usd"]), "error": x["error"]} for x in tree],
            "events": [self._event(e) for e in evs],
            "models": [{"model": u["model"], "calls": u["calls"], "input": int(u["input"] or 0), "output": int(u["output"] or 0),
                        "cache_read": int(u["cache_read"] or 0), "cache_write": int(u["cache_write"] or 0),
                        "cost": num(u["cost"])} for u in usage],
            "approval_list": [{"id": a["id"], "agent": a["agent"], "approver": a["approver"], "action": a["action"],
                               "reason": a["reason"], "status": a["status"], "decided_by": a["decided_by"],
                               "at": _epoch(a["ts"]), "decided_at": _epoch(a["decided_ts"])} for a in approvals],
            "sources": self.sources(evs, [a["body"] for a in answers]),
        })
        return card

    @staticmethod
    def _event(e: Dict[str, Any]) -> Dict[str, Any]:
        d = detail_of(e["detail"])
        out = {"id": e["id"], "at": _epoch(e["ts"]), "run": e["run_id"], "agent": e["agent"], "kind": e["kind"]}
        if e["kind"] == "tool":
            raw = d.get("input")
            text = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False, default=str) if raw is not None else ""
            out.update({"name": d.get("name") or "", "error": bool(d.get("error")), "demo": bool(d.get("demo")),
                        "input": text[:INPUT_CHARS]})
        else:
            out["detail"] = {k: (v if isinstance(v, (int, float, bool)) or v is None
                                 else [str(x)[:300] for x in v[:20]] if isinstance(v, list) else str(v)[:INPUT_CHARS])
                             for k, v in d.items()}
        return out

    def context(self, mid: int, limit: int = 8) -> Dict[str, Any]:
        """The messages before this question in its conversation (what the agent remembered), oldest first."""
        with self.reads() as q:
            place = q.place_of(mid)
            if not place:
                return {"messages": []}
            rows = q.before(place[0]["conversation_id"], place[0]["created_at"], mid, max(1, min(int(limit), 30)))
        return {"messages": [{"id": r["id"], "at": iso(r["created_at"]), "direction": r["direction"], "status": r["status"],
                              "text": r["body"], "sender": r["sender"]} for r in reversed(rows)]}

    # ---------------------------------------------------------------- work in progress
    def live(self, depts: Optional[FrozenSet[str]] = None) -> List[Dict[str, Any]]:
        """Everything the agents are working on right now: questions being answered, schedules, follow-ups. `depts`:
        only what these departments' agents started."""
        work = self._live()
        return work if depts is None else [w for w in work if dept_of(w["agent"]) in depts]

    def _live(self) -> List[Dict[str, Any]]:
        with self.reads() as q:
            roots = q.running(STALE_MINUTES)
            if not roots:
                return []
            ids = [r["id"] for r in roots]
            kids = q.runs_under(ids)
            last = q.last_tools(ids + [k["id"] for k in kids])
            asked = {r["run_id"]: r["message_id"] for r in q.asked(ids)}
        root_of = {k["id"]: k["root_id"] for k in kids}
        root_of.update({i: i for i in ids})
        latest_tool: Dict[int, Dict[str, Any]] = {}
        for row in last:
            root = root_of.get(row["run_id"])
            if root is not None and (root not in latest_tool or row["ts"] > latest_tool[root]["ts"]):
                latest_tool[root] = row
        out = []
        for r in roots:
            tree = [{"id": r["id"], "agent": r["agent"], "status": "running", "started_at": r["started_at"], "parent_id": None}]
            tree += [k for k in kids if k["root_id"] == r["id"]]
            working = [s for s in tree if s["status"] == "running"]
            current = working[-1] if working else tree[0]        # the run started last and still working: the one busy
            doing: Dict[str, Any] = {"agent": current["agent"], "what": "thinking"}
            tool = latest_tool.get(r["id"])
            if tool is not None and tool["agent"] == current["agent"] and float(tool["ts"]) >= current["started_at"].timestamp():
                name = detail_of(tool["detail"]).get("name") or ""
                if name not in ("delegate", "report"):
                    doing = {"agent": current["agent"], "what": "tool", "tool": name, "at": _epoch(tool["ts"])}
            out.append({"run": r["id"], "message": asked.get(r["id"]), "kind": r["kind"], "agent": r["agent"],
                        "started": iso(r["started_at"]), "doing": doing,
                        "steps": [{"run": s["id"], "agent": s["agent"], "status": s["status"], "started": iso(s["started_at"]),
                                   "parent": s["parent_id"]} for s in tree]})
        return out

    # ---------------------------------------------------------------- numbers
    def stats(self, rng: str = "today", depts: Optional[FrozenSet[str]] = None) -> Dict[str, Any]:
        """The KPIs of the range, the counts under "Needs attention", and each agent's own numbers (`agents`: the
        sidebar's departments and a department's or an agent's page add them up). `depts`: these departments' alone."""
        rng = rng if rng in RANGES else "today"
        since = self.since(rng)
        now = datetime.now(timezone.utc)
        if depts is not None:
            return self._stats_of(rng, since, now, depts)
        with self.reads() as q:
            t = q.totals(since)
            prev = q.totals_between(since - (now - since), since)
            times = q.answer_times(since)
            cost = q.cost_since(since.timestamp())
            today = q.cost_on(company_today(self.tz_name()))
            flags = q.flagged_per_agent(since)
            asked = q.per_agent(since)
            spent = q.cost_per_agent(since.timestamp())
            series = self._series(q, rng, since)
        meta = self.org()
        return {"range": rng, "since": iso(since), "now": iso(now),
                "questions": t["questions"], "answered": t["answered"], "failed": t["failed"], "refused": t["refused"],
                "open": t["open"], "people": t["people"], "prev_questions": prev["questions"], "prev_people": prev["people"],
                "p50": _round(times["p50"]), "p90": _round(times["p90"]), "cost": num(cost), "spent_today": num(today),
                "budget": num((meta.get("llm") or {}).get("daily_budget_usd", 20)),
                "flagged": sum(int(r["n"]) for r in flags), "series": series, "agents": _agents(asked, flags, spent)}

    def _stats_of(self, rng: str, since: datetime, now: datetime, depts: FrozenSet[str]) -> Dict[str, Any]:
        """stats() for an account limited to some departments: their agents' numbers, added up. What only the whole
        company has (people, answer times, the day's spending, the hourly series) is not told."""
        with self.reads() as q:
            flags = [r for r in q.flagged_per_agent(since) if dept_of(r["agent"]) in depts]
            asked = [r for r in q.per_agent(since) if dept_of(r["agent"]) in depts]
            spent = [r for r in q.cost_per_agent(since.timestamp()) if dept_of(r["agent"]) in depts]
        agents = _agents(asked, flags, spent)
        total = {k: sum(a[k] for a in agents) for k in ("questions", "answered", "failed", "refused", "flagged")}
        return {"range": rng, "since": iso(since), "now": iso(now), **total, "open": 0, "people": 0,
                "prev_questions": None, "prev_people": None, "p50": None, "p90": None,
                "cost": round(sum(a["cost"] for a in agents), 6), "spent_today": 0.0,
                "budget": num((self.org().get("llm") or {}).get("daily_budget_usd", 20)), "series": [], "agents": agents}

    def _series(self, q: Any, rng: str, since: datetime) -> List[Dict[str, Any]]:
        """Questions per hour (today) or per day, with the ones that went wrong (failed or refused)."""
        if rng == "today":
            got = {r["b"]: r for r in q.per_hour(self.tz_name(), since)}
            return [{"key": f"{h:02d}:00", "n": (got.get(h) or {}).get("n", 0), "bad": (got.get(h) or {}).get("bad", 0)}
                    for h in range(24)]
        got = {r["b"]: r for r in q.per_day(self.tz_name(), since)}
        days = 7 if rng == "7d" else 30
        keys = [(since + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days)]
        return [{"key": k, "n": (got.get(k) or {}).get("n", 0), "bad": (got.get(k) or {}).get("bad", 0)} for k in keys]

    def people(self, rng: str = "7d") -> Dict[str, Any]:
        """Everyone who uses the company (members, guests in linked groups, apps), with what they did in the range,
        and the members who have not written yet."""
        rng = rng if rng in RANGES else "7d"
        since = self.since(rng)
        depts: Dict[int, Dict[str, int]] = {}
        ids: Dict[int, List[Dict[str, Any]]] = {}
        with self.reads() as q:
            rows = q.people(since)
            for r in q.departments_asked(since):
                depts.setdefault(r["pid"], {})[r["dept"]] = r["n"]
            flags = {r["pid"]: r["n"] for r in q.flagged_per_person(since)}
            cost = {r["pid"]: num(r["usd"]) for r in q.cost_per_person(since)}
            for r in q.identities():
                ids.setdefault(r["pid"], []).append({"channel": r["channel"], "username": r["username"]})
        org_people = {p["name"]: p for p in self.org().get("people") or []}
        seen: Set[str] = set()
        out = []
        for r in rows:
            member = org_people.get(r["member_name"] or "") or {}
            if r["member_name"]:
                seen.add(r["member_name"])
            out.append({"id": r["id"], "name": r["display_name"], "kind": r["kind"], "member": r["member_name"],
                        "role": member.get("role", ""), "owner": bool(member.get("owner")),
                        "questions": r["questions"], "refused": r["refused"], "failed": r["failed"],
                        "flagged": flags.get(r["id"], 0), "cost": round(cost.get(r["id"], 0.0), 6),
                        "last_at": iso(r["last_at"]), "since": iso(r["created_at"]),
                        "departments": depts.get(r["id"], {}), "identities": ids.get(r["id"], [])})
        for name, p in org_people.items():                  # members who never wrote: still part of the picture
            if name not in seen:
                out.append({"id": None, "name": name, "kind": "member", "member": name, "role": p.get("role", ""),
                            "owner": bool(p.get("owner")), "questions": 0, "refused": 0, "failed": 0, "flagged": 0,
                            "cost": 0.0, "last_at": None, "since": None, "departments": {}, "identities": []})
        out.sort(key=lambda p: (-p["questions"], -(_ts(p["last_at"])), p["name"].lower()))
        return {"range": rng, "since": iso(since), "people": out}

    def insights(self, rng: str = "7d") -> Dict[str, Any]:
        """What the company's AI did in the range: per department, agent and channel; the agents' work (delegations
        included), the systems and tools they used, the models and what they cost, and the busiest hours."""
        rng = rng if rng in RANGES else "7d"
        since = self.since(rng)
        with self.reads() as q:
            agents = q.per_agent(since)
            fronts = q.per_front(since)
            work = q.agent_work(since)
            tools = q.tool_use(since.timestamp())
            models = q.model_use(since.timestamp())
            hours = q.busy_hours(self.tz_name(), since)
            series = self._series(q, rng, since)
        systems = (self.meta_cached() or {}).get("systems", {})
        return {
            "range": rng, "since": iso(since), "series": series,
            "agents": [{"agent": r["agent"], "questions": r["questions"], "failed": r["failed"], "refused": r["refused"]}
                       for r in agents],
            "fronts": [{"front": r["front"], "questions": r["questions"], "people": r["people"]} for r in fronts],
            "work": [{"agent": r["agent"], "runs": r["runs"], "delegations": r["delegations"], "scheduled": r["scheduled"],
                      "failed": r["failed"], "seconds": _round(r["seconds"]), "steps": int(r["steps"] or 0),
                      "cost": num(r["cost"])} for r in work],
            "tools": [{"name": r["name"] or "?", "calls": r["calls"], "demo": r["demo"], "errors": r["errors"],
                       "system": (systems.get((r["name"] or "").split("__", 1)[0]) or {}).get("name")
                       if "__" in (r["name"] or "") else None} for r in tools],
            "models": [{"model": r["model"], "calls": r["calls"], "input": int(r["input"] or 0), "output": int(r["output"] or 0),
                        "cache_read": int(r["cache_read"] or 0), "cost": num(r["cost"])} for r in models],
            "hours": [{"d": r["d"], "h": r["h"], "n": r["n"]} for r in hours],
        }

    def costs(self, rng: str = "7d") -> Dict[str, Any]:
        """Where the AI's money went in the range (the usage ledger): the total against the period before, per hour
        or day, by what started the work (questions, schedules, voice…) and how much of it delegations spent, per agent
        and model with the prompt cache, the dearest work and every scheduled task's cost."""
        rng = rng if rng in RANGES else "7d"
        since = self.since(rng)
        now = datetime.now(timezone.utc)
        tz = self.tz_name()
        with self.reads() as q:
            total = q.usage_totals(since.timestamp())
            prev = q.cost_between((since - (now - since)).timestamp(), since.timestamp())
            today = q.cost_on(company_today(tz))
            if rng == "today":
                got = {r["b"]: num(r["usd"]) for r in q.cost_per_hour(tz, since.timestamp())}
                series = [{"key": f"{h:02d}:00", "usd": got.get(h, 0.0)} for h in range(24)]
            else:
                got = {r["b"]: num(r["usd"]) for r in q.cost_per_day(tz, since.timestamp())}
                days = 7 if rng == "7d" else 30
                series = [{"key": k, "usd": got.get(k, 0.0)}
                          for k in ((since + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days))]
            kinds = q.cost_by_kind(since.timestamp())
            started = {r["kind"]: r["n"] for r in q.top_runs_by_kind(since)}
            agents = q.cost_by_agent(since.timestamp())
            models = q.cost_by_model(since.timestamp())
            dearest = q.costly_work(since, TASK_CHARS_SHORT, 10)
            schedules = q.schedule_costs(since, TASK_CHARS_SHORT)

        def tokens(r: Dict[str, Any]) -> Dict[str, int]:
            return {k: int(r[k] or 0) for k in ("input", "output", "cache_read", "cache_write")}
        return {
            "range": rng, "since": iso(since), "now": iso(now), "series": series,
            "total": {"calls": total["calls"], **tokens(total), "cost": num(total["cost"])},
            "prev_cost": num(prev), "spent_today": num(today),
            "budget": num((self.org().get("llm") or {}).get("daily_budget_usd", 20)),
            "kinds": [{"kind": r["kind"], "calls": r["calls"], "cost": num(r["cost"]), "delegated": num(r["delegated"]),
                       "started": started.get(r["kind"], 0)} for r in kinds],
            "agents": [{"agent": r["agent"], "calls": r["calls"], **tokens(r), "cost": num(r["cost"]),
                        "models": sorted(m for m in r["models"] or [] if m)} for r in agents],
            "models": [{"model": r["model"], "calls": r["calls"], **tokens(r), "cost": num(r["cost"])} for r in models],
            "dearest": [{"run": r["root"], "agent": r["agent"], "kind": r["kind"], "at": iso(r["started_at"]),
                         "cost": num(r["cost"]), "runs": r["runs"], "agents": r["agents"], "steps": int(r["steps"] or 0),
                         "message": r["message_id"],
                         "text": r["question"] if r["message_id"] else r["task"]} for r in dearest],
            "schedules": [{"agent": r["agent"], "kind": r["kind"], "task": r["task"], "times": r["times"],
                           "runs": int(r["runs"] or 0), "cost": num(r["cost"])} for r in schedules],
        }

    # ---------------------------------------------------------------- what changed (for the watcher)
    def cursor(self) -> Dict[str, Any]:
        """Where the watcher starts: what is already there counts as seen (the page loaded it itself)."""
        with self.reads() as q:
            top = q.top_id()
            seen = {r["id"] for r in q.ids_after(max(0, top - 50))}
            open_ids = {r["id"] for r in q.open_ids(STALE_MINUTES)}
        return {"top": top, "open": open_ids, "seen": seen, "live": None}

    def changes(self, cur: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """Events since `cur`: new or changed question cards, and the work in progress when it changed. Ids from a
        little before the top are read again: a transaction that took an id earlier can commit later."""
        events: List[Dict[str, Any]] = []
        seen: Set[int] = cur["seen"]
        touched: Set[int] = set()
        answered_runs: Set[int] = set()
        open_ids: Set[int] = set(cur["open"])
        with self.reads() as q:
            rows = q.changed_after(max(0, cur["top"] - 50))
            for r in rows:
                if r["id"] in seen:
                    continue
                seen.add(r["id"])
                if r["direction"] == "in":
                    touched.add(r["id"])
                elif r["run_id"]:
                    answered_runs.add(r["run_id"])
            if answered_runs:
                touched |= {r["id"] for r in q.questions_of_runs(list(answered_runs))}
            if open_ids:                                     # answered, failed or cut off since: their cards change
                still = {r["id"] for r in q.still_open(list(open_ids))}
                touched |= open_ids - still
                open_ids = still
        cards = self.cards(touched) if touched else []
        for card in sorted(cards, key=lambda c: c["id"]):
            events.append({"type": "item", "item": card})
            if card["status"] == "answering":
                open_ids.add(card["id"])
            else:
                open_ids.discard(card["id"])
        live = self.live()
        mark = json.dumps(live, sort_keys=True, default=str)
        if mark != cur["live"]:
            events.append({"type": "live", "live": live, "now": iso(datetime.now(timezone.utc))})
        top = max([cur["top"]] + [r["id"] for r in rows])
        keep = {i for i in seen if i > top - 200}           # only ids that can still be read again
        return events, {"top": top, "open": open_ids, "seen": keep, "live": mark}


def dept_of(agent: Optional[str]) -> str:
    """An agent's department: the part of its id before the dot ("hr.recruiter#2" → "hr"), as the feed's filter reads it."""
    return (agent or "").split(".")[0]


def _never_prepared(exc: BaseException) -> bool:
    """A query on a database the runtime has never prepared: its tables are not there (psycopg's error, or Django's)."""
    from psycopg import errors
    return isinstance(exc, errors.UndefinedTable) or isinstance(exc.__cause__, errors.UndefinedTable)


def _epoch(value: Any) -> Optional[str]:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(float(value), timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _ts(value: Optional[str]) -> float:
    try:
        return datetime.fromisoformat(value).timestamp() if value else 0.0
    except ValueError:
        return 0.0


def _round(value: Any) -> Optional[float]:
    return round(float(value), 1) if value is not None else None


def _agents(asked: Sequence[Dict[str, Any]], flags: Sequence[Dict[str, Any]],
            spent: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Each agent's numbers for a range: the questions asked of it (answered, failed, refused), the ones worth a look,
    and what its own model calls cost (`cost`, delegated and scheduled work included). Only agents with something."""
    out: Dict[str, Dict[str, Any]] = {}

    def row(agent: str) -> Dict[str, Any]:
        return out.setdefault(agent, {"agent": agent, "questions": 0, "answered": 0, "failed": 0, "refused": 0,
                                      "flagged": 0, "cost": 0.0})
    for r in asked:
        if r["agent"]:
            row(r["agent"]).update({k: int(r[k] or 0) for k in ("questions", "answered", "failed", "refused")})
    for r in flags:
        if r["agent"]:
            row(r["agent"])["flagged"] = int(r["n"] or 0)
    for r in spent:
        if r["agent"] and num(r["usd"]):
            row(r["agent"])["cost"] = num(r["usd"])
    return [out[a] for a in sorted(out)]


class Watcher:
    """One thread for every open monitor page: once a second it asks the database what changed and hands the changes
    to each page's stream. It runs only while a page is open."""

    def __init__(self, source: Callable[[], Monitor], interval: float = 1.0):
        self.source, self.interval = source, interval
        self.subscribers: List["queue.Queue[Dict[str, Any]]"] = []
        self.lock = threading.Lock()
        self.thread: Optional[threading.Thread] = None
        self.last_error: Optional[str] = None

    def subscribe(self) -> "queue.Queue[Dict[str, Any]]":
        q: "queue.Queue[Dict[str, Any]]" = queue.Queue(maxsize=500)
        with self.lock:
            self.subscribers.append(q)
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._loop, name="monitor-watcher", daemon=True)
                self.thread.start()
        return q

    def unsubscribe(self, q: "queue.Queue[Dict[str, Any]]") -> None:
        with self.lock:
            if q in self.subscribers:
                self.subscribers.remove(q)

    def _send(self, event: Dict[str, Any]) -> None:
        with self.lock:
            targets = list(self.subscribers)
        for q in targets:
            try:
                q.put_nowait(event)
            except queue.Full:                              # a page that stopped reading: it reloads what it missed
                pass

    def _loop(self) -> None:
        cur: Optional[Dict[str, Any]] = None
        monitor: Optional[Monitor] = None
        while True:
            with self.lock:
                if not self.subscribers:
                    self.thread = None
                    return
            try:
                current = self.source()
                if current is not monitor:                  # another company was set up meanwhile: start over
                    monitor, cur = current, None
                if cur is None:
                    cur = monitor.cursor()
                    cur["live"] = None
                events, cur = monitor.changes(cur)
                for event in events:
                    self._send(event)
                if self.last_error is not None:
                    self.last_error = None
                    self._send({"type": "ok"})
            except Exception as exc:  # noqa: BLE001 — the database away for a moment: say so once, keep trying
                message = (str(exc).splitlines() or [type(exc).__name__])[0][:300]
                if message != self.last_error:
                    self.last_error = message
                    self._send({"type": "problem", "message": message})
                cur = None
            time.sleep(self.interval)
