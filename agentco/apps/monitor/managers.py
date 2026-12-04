"""Every query of the monitor page (agentco/apps/pages/services/monitor.py, decisions/010): it only reads, each query through an index on
time, id, conversation or run, on a connection PostgreSQL keeps from writing (the monitor's store is read-only).
The monitor shapes the rows into cards, trees and numbers; the SQL is here, measured, as the page has always run it.

    QuestionAnswer.objects.db_manager(alias).feed(…)        or, from a Store:  store.manager(QuestionAnswer).feed(…)
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence

from django.db import models

from agentco.apps.core.db import fetch

Rows = List[Dict[str, Any]]

CARD_SQL = """
SELECT q.id, q.created_at, q.status, q.error, q.media, q.run_id, q.conversation_id, q.participant_id,
       left(q.body, {qc}) AS question, length(q.body) AS question_len,
       c.agent, ch.front, ch.kind AS chat_kind, ch.title AS chat_title,
       p.kind AS person_kind, p.display_name, p.member_name,
       a.id AS answer_id, a.created_at AS answered_at, left(a.body, {ac}) AS answer, length(a.body) AS answer_len,
       a.status AS answer_status, a.media AS answer_media
  FROM messages q
  JOIN conversations c ON c.id = q.conversation_id
  JOIN chats ch ON ch.id = c.chat_id
  JOIN participants p ON p.id = q.participant_id
  LEFT JOIN LATERAL (SELECT o.id, o.created_at, o.body, o.status, o.media FROM messages o
                      WHERE o.run_id = q.run_id AND o.direction = 'out' ORDER BY o.id LIMIT 1) a ON q.run_id IS NOT NULL
 WHERE {where}
 ORDER BY q.id DESC
 LIMIT %s
"""


class MonitorQueries(models.Manager):
    def _q(self, sql: str, args: Sequence[Any] = ()) -> Rows:
        return fetch(self.db, sql, args)

    # ---------------------------------------------------------------- question cards
    def feed(self, qc: int, ac: int, limit: int, before: Optional[int] = None, status: str = "",
             flagged_since: Optional[datetime] = None, person: Optional[int] = None, front: str = "", agent: str = "",
             dept: str = "", words: Optional[str] = None, depts: Optional[Sequence[str]] = None) -> Rows:
        """A page of questions as card rows, newest first: `limit` of them (ask one more to know there are more).
        `words`: a prefix tsquery, matched by a question's own words or by its answer's. `depts`: only questions asked
        of these departments' agents (an account limited to them)."""
        where, args = ["q.direction = 'in'"], []         # type: List[str], List[Any]
        if before:
            where.append("q.id < %s")
            args.append(int(before))
        if status == "answering":
            where.append("q.status = 'received'")
        elif status in ("answered", "failed", "refused"):
            where.append("q.status = %s")
            args.append(status)
        elif status == "flagged":
            where.append("q.id IN (SELECT message_id FROM flagged_messages WHERE asked_at >= %s)")
            args.append(flagged_since)
        if person:
            where.append("q.participant_id = %s")
            args.append(int(person))
        if front:
            where.append("ch.front = %s")
            args.append(front)
        if agent:
            where.append("c.agent = %s")
            args.append(agent)
        elif dept:
            where.append("split_part(c.agent, '.', 1) = %s")
            args.append(dept)
        if depts is not None:
            where.append("split_part(c.agent, '.', 1) = ANY(%s)")
            args.append(list(depts))
        if words:
            where.append("q.id IN (SELECT id FROM messages WHERE direction = 'in' AND search @@ to_tsquery('simple', %s) "
                         "UNION SELECT i.id FROM messages o JOIN messages i ON i.run_id = o.run_id AND i.direction = 'in' "
                         "WHERE o.direction = 'out' AND o.search @@ to_tsquery('simple', %s))")
            args += [words, words]
        return self._q(CARD_SQL.format(qc=qc, ac=ac, where=" AND ".join(where)), args + [limit])

    def cards(self, ids: Sequence[int], qc: int, ac: int) -> Rows:
        return self._q(CARD_SQL.format(qc=qc, ac=ac, where="q.direction = 'in' AND q.id = ANY(%s)"), [list(ids), len(ids)])

    def card(self, mid: int, qc: int, ac: int) -> Rows:
        return self._q(CARD_SQL.format(qc=qc, ac=ac, where="q.direction = 'in' AND q.id = %s"), [int(mid), 1])

    def open_runs(self, waiting: Sequence[int]) -> Rows:
        """Questions being answered, and questions that failed, have no run on their row: the question run their
        conversation started after them (and before its next question) that no other message claims."""
        return self._q("SELECT DISTINCT ON (q.id) q.id AS message_id, r.id AS run_id FROM messages q "
                       "JOIN runs r ON r.conversation_id = q.conversation_id AND r.parent_id IS NULL "
                       "AND r.kind = 'question' AND r.started_at >= q.created_at "
                       "WHERE q.id = ANY(%s) AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.run_id = r.id) "
                       "AND NOT EXISTS (SELECT 1 FROM messages n WHERE n.conversation_id = q.conversation_id "
                       "AND n.direction = 'in' AND n.id > q.id AND n.created_at <= r.started_at) "
                       "ORDER BY q.id, r.started_at", (list(waiting),))

    def run_trees(self, roots: Sequence[int], task_chars: int) -> Rows:
        """These question runs and their delegations, in order (`root`: the question run each belongs to)."""
        return self._q("SELECT id, COALESCE(root_id, id) AS root, parent_id, agent, kind, status, started_at, finished_at, "
                       "steps, input_tokens, output_tokens, cost_usd, error, left(task, %s) AS task FROM runs "
                       "WHERE id = ANY(%s) OR root_id = ANY(%s) ORDER BY started_at, id", (task_chars, list(roots), list(roots)))

    def audit_of_runs(self, run_ids: Sequence[int]) -> Rows:
        return self._q("SELECT id, ts, agent, kind, detail, run_id FROM audit WHERE run_id = ANY(%s) ORDER BY id",
                       (list(run_ids),))

    def flags(self, ids: Sequence[int]) -> Rows:
        return self._q("SELECT message_id, reason FROM flagged_messages WHERE message_id = ANY(%s)", (list(ids),))

    # ---------------------------------------------------------------- one question in full
    def answers_of_run(self, run_id: int) -> Rows:
        return self._q("SELECT id, created_at, body, status, media, error FROM messages "
                       "WHERE run_id = %s AND direction = 'out' ORDER BY id", (run_id,))

    def usage_by_model(self, run_ids: Sequence[int]) -> Rows:
        return self._q("SELECT model, count(*) AS calls, sum(input_tokens) AS input, sum(output_tokens) AS output, "
                       "sum(cache_read) AS cache_read, sum(cache_write) AS cache_write, sum(cost_usd) AS cost FROM usage "
                       "WHERE run_id = ANY(%s) GROUP BY model ORDER BY sum(cost_usd) DESC", (list(run_ids),))

    def approvals(self, ids: Sequence[int]) -> Rows:
        return self._q("SELECT id, agent, approver, action, reason, status, decided_by, ts, decided_ts FROM approvals "
                       "WHERE id = ANY(%s) ORDER BY id", (list(ids),))

    def identities_of(self, participant_id: int) -> Rows:
        return self._q("SELECT channel, username FROM participant_identities WHERE participant_id = %s ORDER BY id",
                       (participant_id,))

    def agent_of(self, mid: int) -> Rows:
        """The agent a question was asked of (its conversation's)."""
        return self._q("SELECT c.agent FROM messages q JOIN conversations c ON c.id = q.conversation_id "
                       "WHERE q.id = %s AND q.direction = 'in'", (int(mid),))

    def place_of(self, mid: int) -> Rows:
        return self._q("SELECT conversation_id, created_at FROM messages WHERE id = %s", (int(mid),))

    def before(self, conversation_id: int, created_at: datetime, mid: int, limit: int) -> Rows:
        """The messages before this one in its conversation, newest first."""
        return self._q("SELECT m.id, m.created_at, m.direction, m.status, left(m.body, 4000) AS body, "
                       "p.display_name AS sender FROM messages m LEFT JOIN participants p ON p.id = m.participant_id "
                       "WHERE m.conversation_id = %s AND m.created_at <= %s AND m.id <> %s "
                       "ORDER BY m.created_at DESC, m.id DESC LIMIT %s", (conversation_id, created_at, int(mid), limit))

    # ---------------------------------------------------------------- work in progress
    def running(self, stale_minutes: int) -> Rows:
        """Top-level runs still working (not cut off), the oldest first."""
        return self._q("SELECT id, agent, kind, started_at, conversation_id FROM runs WHERE status = 'running' "
                       "AND parent_id IS NULL AND started_at > now() - make_interval(mins => %s) ORDER BY started_at "
                       "LIMIT 50", (stale_minutes,))

    def runs_under(self, roots: Sequence[int]) -> Rows:
        return self._q("SELECT id, root_id, parent_id, agent, status, started_at, finished_at FROM runs "
                       "WHERE root_id = ANY(%s) ORDER BY started_at, id", (list(roots),))

    def last_tools(self, run_ids: Sequence[int]) -> Rows:
        return self._q("SELECT DISTINCT ON (run_id) run_id, ts, agent, detail FROM audit WHERE run_id = ANY(%s) "
                       "AND kind = 'tool' ORDER BY run_id, id DESC", (list(run_ids),))

    def asked(self, run_ids: Sequence[int]) -> Rows:
        """For each run: the question still waiting that it is answering (the latest before it in its conversation)."""
        return self._q("SELECT DISTINCT ON (r.id) r.id AS run_id, q.id AS message_id FROM runs r JOIN messages q "
                       "ON q.conversation_id = r.conversation_id AND q.direction = 'in' AND q.status = 'received' "
                       "AND q.created_at <= r.started_at WHERE r.id = ANY(%s) ORDER BY r.id, q.created_at DESC",
                       (list(run_ids),))

    # ---------------------------------------------------------------- numbers
    def totals(self, since: datetime) -> Dict[str, Any]:
        return self._q("SELECT count(*) FILTER (WHERE status <> 'refused') AS questions, "
                       "count(*) FILTER (WHERE status = 'answered') AS answered, "
                       "count(*) FILTER (WHERE status = 'failed') AS failed, "
                       "count(*) FILTER (WHERE status = 'refused') AS refused, "
                       "count(*) FILTER (WHERE status = 'received') AS open, "
                       "count(DISTINCT participant_id) AS people FROM messages WHERE direction = 'in' AND created_at >= %s",
                       (since,))[0]

    def totals_between(self, start: datetime, end: datetime) -> Dict[str, Any]:
        return self._q("SELECT count(*) FILTER (WHERE status <> 'refused') AS questions, "
                       "count(DISTINCT participant_id) AS people "
                       "FROM messages WHERE direction = 'in' AND created_at >= %s AND created_at < %s", (start, end))[0]

    def answer_times(self, since: datetime) -> Dict[str, Any]:
        """The median and 90th percentile of the seconds from a question to its answer."""
        return self._q(
            "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY s) AS p50, "
            "percentile_cont(0.9) WITHIN GROUP (ORDER BY s) AS p90 "
            "FROM (SELECT extract(epoch FROM a.created_at - q.created_at) AS s FROM messages q "
            "      JOIN LATERAL (SELECT o.created_at FROM messages o WHERE o.run_id = q.run_id AND o.direction = 'out' "
            "                    ORDER BY o.id LIMIT 1) a ON true "
            "      WHERE q.direction = 'in' AND q.status = 'answered' AND q.created_at >= %s) t", (since,))[0]

    def cost_since(self, ts: float) -> Any:
        return self._q("SELECT COALESCE(sum(cost_usd), 0) AS usd FROM usage WHERE ts >= %s", (ts,))[0]["usd"]

    def cost_on(self, day: str) -> Any:
        return self._q("SELECT COALESCE(sum(cost_usd), 0) AS usd FROM usage WHERE day = %s", (day,))[0]["usd"]

    def flagged_per_agent(self, since: datetime) -> Rows:
        """The questions worth a look, per agent asked (their sum is the KPI's count)."""
        return self._q("SELECT agent, count(*) AS n FROM flagged_messages WHERE asked_at >= %s GROUP BY 1", (since,))

    def cost_per_agent(self, since_ts: float) -> Rows:
        """What each agent's own model calls cost (usage_ts): its delegated and scheduled work and voice included."""
        return self._q("SELECT agent, COALESCE(sum(cost_usd), 0) AS usd FROM usage WHERE ts >= %s GROUP BY 1", (since_ts,))

    def per_hour(self, tz: str, since: datetime) -> Rows:
        """Questions per hour of the company's day (`b`), with the ones that went wrong (failed or refused)."""
        return self._q("SELECT extract(hour FROM created_at AT TIME ZONE %s)::int AS b, "
                       "count(*) FILTER (WHERE status <> 'refused') AS n, "
                       "count(*) FILTER (WHERE status IN ('failed', 'refused')) AS bad "
                       "FROM messages WHERE direction = 'in' AND created_at >= %s GROUP BY 1", (tz, since))

    def per_day(self, tz: str, since: datetime) -> Rows:
        return self._q("SELECT to_char(created_at AT TIME ZONE %s, 'YYYY-MM-DD') AS b, "
                       "count(*) FILTER (WHERE status <> 'refused') AS n, "
                       "count(*) FILTER (WHERE status IN ('failed', 'refused')) AS bad "
                       "FROM messages WHERE direction = 'in' AND created_at >= %s GROUP BY 1", (tz, since))

    # ---------------------------------------------------------------- people
    def people(self, since: datetime) -> Rows:
        """Everyone who uses the company, with what they did since then and when they last wrote."""
        return self._q("SELECT p.id, p.kind, p.display_name, p.member_name, p.created_at, "
                       "count(m.id) FILTER (WHERE m.status <> 'refused') AS questions, "
                       "count(m.id) FILTER (WHERE m.status = 'refused') AS refused, "
                       "count(m.id) FILTER (WHERE m.status = 'failed') AS failed, "
                       "(SELECT max(x.created_at) FROM messages x WHERE x.participant_id = p.id) AS last_at "
                       "FROM participants p LEFT JOIN messages m ON m.participant_id = p.id AND m.direction = 'in' "
                       "AND m.created_at >= %s GROUP BY p.id", (since,))

    def departments_asked(self, since: datetime) -> Rows:
        return self._q("SELECT q.participant_id AS pid, split_part(c.agent, '.', 1) AS dept, count(*) AS n "
                       "FROM messages q JOIN conversations c ON c.id = q.conversation_id WHERE q.direction = 'in' "
                       "AND q.status <> 'refused' AND q.created_at >= %s GROUP BY 1, 2", (since,))

    def flagged_per_person(self, since: datetime) -> Rows:
        return self._q("SELECT m.participant_id AS pid, count(*) AS n FROM flagged_messages f "
                       "JOIN messages m ON m.id = f.message_id WHERE f.asked_at >= %s GROUP BY 1", (since,))

    def cost_per_person(self, since: datetime) -> Rows:
        return self._q("WITH cost AS (SELECT COALESCE(root_id, id) AS root, sum(cost_usd) AS usd FROM runs "
                       "WHERE started_at >= %s GROUP BY 1) "
                       "SELECT m.participant_id AS pid, sum(cost.usd) AS usd FROM messages m JOIN cost ON cost.root = m.run_id "
                       "WHERE m.direction = 'in' AND m.created_at >= %s GROUP BY 1", (since, since))

    def identities(self) -> Rows:
        return self._q("SELECT participant_id AS pid, channel, username FROM participant_identities ORDER BY id")

    # ---------------------------------------------------------------- insights
    def per_agent(self, since: datetime) -> Rows:
        """The questions asked of each agent (the one its conversation is with), by how they ended."""
        return self._q("SELECT c.agent, count(*) FILTER (WHERE q.status <> 'refused') AS questions, "
                       "count(*) FILTER (WHERE q.status = 'answered') AS answered, "
                       "count(*) FILTER (WHERE q.status = 'failed') AS failed, "
                       "count(*) FILTER (WHERE q.status = 'refused') AS refused "
                       "FROM messages q JOIN conversations c ON c.id = q.conversation_id "
                       "WHERE q.direction = 'in' AND q.created_at >= %s GROUP BY 1 ORDER BY 2 DESC", (since,))

    def per_front(self, since: datetime) -> Rows:
        return self._q("SELECT ch.front, count(*) FILTER (WHERE q.status <> 'refused') AS questions, "
                       "count(DISTINCT q.participant_id) AS people FROM messages q "
                       "JOIN conversations c ON c.id = q.conversation_id JOIN chats ch ON ch.id = c.chat_id "
                       "WHERE q.direction = 'in' AND q.created_at >= %s GROUP BY 1 ORDER BY 2 DESC", (since,))

    def agent_work(self, since: datetime) -> Rows:
        """Each agent's runs (delegations and schedules included): how many, failed, how long, steps, cost."""
        return self._q("SELECT agent, count(*) AS runs, count(*) FILTER (WHERE kind = 'delegation') AS delegations, "
                       "count(*) FILTER (WHERE kind IN ('schedule', 'followup')) AS scheduled, "
                       "count(*) FILTER (WHERE status IN ('failed', 'stopped', 'interrupted')) AS failed, "
                       "avg(extract(epoch FROM finished_at - started_at)) FILTER (WHERE finished_at IS NOT NULL) AS seconds, "
                       "sum(steps) AS steps, sum(cost_usd) AS cost FROM runs WHERE started_at >= %s "
                       "GROUP BY agent ORDER BY count(*) DESC LIMIT 40", (since,))

    def tool_use(self, since_ts: float) -> Rows:
        """Tool calls by name, with how many answered from demo data and how many failed (marks written first)."""
        return self._q("SELECT substring(detail from '\"name\": \"([^\"]+)\"') AS name, count(*) AS calls, "
                       "count(*) FILTER (WHERE detail LIKE '%%\"demo\": true%%') AS demo, "
                       "count(*) FILTER (WHERE detail LIKE '%%\"error\": true%%') AS errors "
                       "FROM audit WHERE kind = 'tool' AND ts >= %s GROUP BY 1 ORDER BY 2 DESC LIMIT 40", (since_ts,))

    def model_use(self, since_ts: float) -> Rows:
        return self._q("SELECT model, count(*) AS calls, sum(input_tokens) AS input, sum(output_tokens) AS output, "
                       "sum(cache_read) AS cache_read, sum(cost_usd) AS cost FROM usage WHERE ts >= %s "
                       "GROUP BY 1 ORDER BY sum(cost_usd) DESC", (since_ts,))

    def busy_hours(self, tz: str, since: datetime) -> Rows:
        """Questions by day of the week (`d`, Monday = 1) and hour (`h`) of the company's clock."""
        return self._q("SELECT extract(isodow FROM created_at AT TIME ZONE %s)::int AS d, "
                       "extract(hour FROM created_at AT TIME ZONE %s)::int AS h, count(*) AS n FROM messages "
                       "WHERE direction = 'in' AND status <> 'refused' AND created_at >= %s GROUP BY 1, 2", (tz, tz, since))

    # ---------------------------------------------------------------- costs (the usage ledger: usage_ts, runs_started)
    def usage_totals(self, since_ts: float) -> Dict[str, Any]:
        return self._q("SELECT count(*) AS calls, COALESCE(sum(input_tokens), 0) AS input, "
                       "COALESCE(sum(output_tokens), 0) AS output, COALESCE(sum(cache_read), 0) AS cache_read, "
                       "COALESCE(sum(cache_write), 0) AS cache_write, COALESCE(sum(cost_usd), 0) AS cost "
                       "FROM usage WHERE ts >= %s", (since_ts,))[0]

    def cost_between(self, start_ts: float, end_ts: float) -> Any:
        return self._q("SELECT COALESCE(sum(cost_usd), 0) AS usd FROM usage WHERE ts >= %s AND ts < %s",
                       (start_ts, end_ts))[0]["usd"]

    def cost_per_hour(self, tz: str, since_ts: float) -> Rows:
        return self._q("SELECT extract(hour FROM to_timestamp(ts) AT TIME ZONE %s)::int AS b, sum(cost_usd) AS usd "
                       "FROM usage WHERE ts >= %s GROUP BY 1", (tz, since_ts))

    def cost_per_day(self, tz: str, since_ts: float) -> Rows:
        return self._q("SELECT to_char(to_timestamp(ts) AT TIME ZONE %s, 'YYYY-MM-DD') AS b, sum(cost_usd) AS usd "
                       "FROM usage WHERE ts >= %s GROUP BY 1", (tz, since_ts))

    def cost_by_kind(self, since_ts: float) -> Rows:
        """What started the work each call was part of: its top run's kind (question, schedule, followup, console);
        voice messages heard and spoken apart (`voice`), calls outside any run `other`. `delegated`: the part spent in
        delegations under it."""
        return self._q("SELECT CASE WHEN u.model LIKE 'speech:%%' OR u.model LIKE 'tts:%%' THEN 'voice' "
                       "ELSE COALESCE(top.kind, 'other') END AS kind, count(*) AS calls, sum(u.cost_usd) AS cost, "
                       "COALESCE(sum(u.cost_usd) FILTER (WHERE r.parent_id IS NOT NULL), 0) AS delegated "
                       "FROM usage u LEFT JOIN runs r ON r.id = u.run_id "
                       "LEFT JOIN runs top ON top.id = COALESCE(r.root_id, r.id) "
                       "WHERE u.ts >= %s GROUP BY 1 ORDER BY sum(u.cost_usd) DESC", (since_ts,))

    def top_runs_by_kind(self, since: datetime) -> Rows:
        return self._q("SELECT kind, count(*) AS n FROM runs WHERE parent_id IS NULL AND started_at >= %s GROUP BY 1",
                       (since,))

    def cost_by_agent(self, since_ts: float) -> Rows:
        return self._q("SELECT agent, count(*) AS calls, sum(input_tokens) AS input, sum(output_tokens) AS output, "
                       "sum(cache_read) AS cache_read, sum(cache_write) AS cache_write, sum(cost_usd) AS cost, "
                       "array_agg(DISTINCT model) AS models FROM usage WHERE ts >= %s "
                       "GROUP BY 1 ORDER BY sum(cost_usd) DESC LIMIT 40", (since_ts,))

    def cost_by_model(self, since_ts: float) -> Rows:
        return self._q("SELECT model, count(*) AS calls, sum(input_tokens) AS input, sum(output_tokens) AS output, "
                       "sum(cache_read) AS cache_read, sum(cache_write) AS cache_write, sum(cost_usd) AS cost "
                       "FROM usage WHERE ts >= %s GROUP BY 1 ORDER BY sum(cost_usd) DESC", (since_ts,))

    def costly_work(self, since: datetime, chars: int, limit: int) -> Rows:
        """The work that cost the most (a question, a schedule… with every delegation under it), dearest first; for a
        question, the question it answered (`message_id`, its text)."""
        return self._q("WITH t AS (SELECT COALESCE(root_id, id) AS root, sum(cost_usd) AS cost, count(*) AS runs, "
                       "count(DISTINCT agent) AS agents, sum(steps) AS steps FROM runs WHERE started_at >= %s "
                       "GROUP BY 1 ORDER BY sum(cost_usd) DESC NULLS LAST LIMIT %s) "
                       "SELECT t.root, t.cost, t.runs, t.agents, t.steps, r.agent, r.kind, r.started_at, "
                       "left(r.task, %s) AS task, q.id AS message_id, left(q.body, %s) AS question FROM t "
                       "JOIN runs r ON r.id = t.root "
                       "LEFT JOIN LATERAL (SELECT m.id, m.body FROM messages m WHERE m.run_id = t.root "
                       "AND m.direction = 'in' ORDER BY m.id LIMIT 1) q ON true "
                       "ORDER BY t.cost DESC NULLS LAST", (since, limit, chars, chars))

    def schedule_costs(self, since: datetime, chars: int) -> Rows:
        """Each scheduled task (and follow-up) of the range: how often it ran and what it cost, delegations included."""
        return self._q("WITH cost AS (SELECT COALESCE(root_id, id) AS root, sum(cost_usd) AS usd, count(*) AS runs "
                       "FROM runs WHERE started_at >= %s GROUP BY 1) "
                       "SELECT r.agent, r.kind, left(r.task, %s) AS task, count(*) AS times, "
                       "COALESCE(sum(cost.usd), 0) AS cost, COALESCE(sum(cost.runs), 0) AS runs "
                       "FROM runs r LEFT JOIN cost ON cost.root = r.id "
                       "WHERE r.parent_id IS NULL AND r.kind IN ('schedule', 'followup') AND r.started_at >= %s "
                       "GROUP BY 1, 2, 3 ORDER BY 5 DESC LIMIT 30", (since, chars, since))

    # ---------------------------------------------------------------- what changed (the watcher)
    def top_id(self) -> int:
        return int(self._q("SELECT COALESCE(max(id), 0) AS id FROM messages")[0]["id"])

    def ids_after(self, after: int) -> Rows:
        return self._q("SELECT id FROM messages WHERE id > %s", (after,))

    def open_ids(self, stale_minutes: int) -> Rows:
        return self._q("SELECT id FROM messages WHERE status = 'received' "
                       "AND created_at > now() - make_interval(mins => %s)", (stale_minutes,))

    def changed_after(self, after: int) -> Rows:
        return self._q("SELECT id, direction, status, run_id FROM messages WHERE id > %s ORDER BY id LIMIT 1000", (after,))

    def questions_of_runs(self, run_ids: Sequence[int]) -> Rows:
        return self._q("SELECT id FROM messages WHERE direction = 'in' AND run_id = ANY(%s)", (list(run_ids),))

    def still_open(self, ids: Sequence[int]) -> Rows:
        return self._q("SELECT id FROM messages WHERE id = ANY(%s) AND status = 'received'", (list(ids),))
