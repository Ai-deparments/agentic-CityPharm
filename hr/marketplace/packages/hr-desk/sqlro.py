"""«По всей бд» (the owner, 20.11): one read-only SQL door for the questions no cabinet tool answers — hr_db_schema lists
what may be read, hr_db_query runs one SELECT over it.

Who: only the owner and HR's / finance's approvers (approver_for hr / finance / moliya / "*"), in a private chat. An HR
web account is refused here even with every HR page: a query cannot keep its TEAM / SELF scope, so it would show more
than the cabinet shows that account (they keep every cabinet tool).

What may be read: the company's HR and business tables (hr_*, the staff list, procurement and warehouse copies) except
the ones that hold secrets, raw private chats, files or personal records (DENY_TABLES); in every table the columns of
people's personal data are hidden — passport, PINFL, birth date, gender, marital status, nationality, health, home
address, card and bank account numbers, photos (hrapp/personal.py's names, salary excepted: pay is the cabinet's
business) — and tokens, hashes and keys. Never auth, sessions, web accounts, company secrets, the inbox's raw updates.

How it is kept read-only and inside that list, in code (never by asking the model):
- the text is parsed first: one statement, SELECT or WITH only, no comments, no dollar- or E-quoted strings, no
  INTO / DML / DDL / SET / COPY / LOCK words; every name followed by "(" must be a known safe function (no
  query_to_xml, dblink, pg_read_file, set_config, lo_*, nextval…); no schema-qualified names, nothing pg_* or
  information_schema; a name of any table outside the list is refused;
- the query runs wrapped: `WITH <table> AS NOT MATERIALIZED (SELECT <allowed columns> FROM <schema>.<table>), …
  SELECT * FROM (<query>) q LIMIT … OFFSET …` — an unqualified table name resolves to that CTE first, so a hidden
  column simply does not exist for the query;
- in a transaction that is `SET TRANSACTION READ ONLY` (PostgreSQL refuses any write itself) with
  `statement_timeout` 5 s, always rolled back;
- at most ROW_CAP rows per call and PAGE_CHARS characters, with the total count and `next_offset`: never a silent cut.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Dict, List, Optional, Set, Tuple

TIMEOUT_MS = 5000
ROW_CAP = 200
PAGE_CHARS = 12000

ALLOW_PREFIXES = ("hr_", "taminot_", "onec_")
ALLOW_TABLES = {"employees", "employee_hours", "ombor_receipts",
                # the platform's conversations, only HR's agents' (ROW_FILTERS): who wrote to HR's bots, what they and
                # the agents said (the owner, 30.11: «читать свободно все чаты с кандидатами и всем кому писал»)
                "conversations", "messages", "chats", "participants", "participant_identities"}
# Every chat HR keeps is readable now (the owner, 30.11): the recruiter's bot chats, HR's inner chats, the outreach,
# the e-mails to candidates, notifications. Still closed: personal records (passport, address, emergency contacts,
# documents and files), tokens and integration state, billing, 1C's switch state.
DENY_TABLES = {
    "hr_personal_info", "hr_employee_address", "hr_emergency_contact", "hr_employee_document", "hr_document_file",
    "hr_candidate_file", "hr_integration_state", "hr_attendance_qr_token", "hr_support_ticket", "hr_subscription",
    "hr_billing_record", "hr_notification_pref", "hr_notification_preference", "hr_faq_like", "onec_state",
}
_HR_CONV = "(agent = 'hr' OR agent LIKE 'hr.%%')"
# Rows a table shows (the CTE that shadows it keeps only these): the platform's conversation tables hold every
# department's chats, HR's agents read only HR's.
ROW_FILTERS = {
    "conversations": _HR_CONV,
    "messages": "conversation_id IN (SELECT id FROM {s}.conversations WHERE " + _HR_CONV + ")",
    "chats": "id IN (SELECT chat_id FROM {s}.conversations WHERE " + _HR_CONV + ")",
    "participants": "id IN (SELECT m.participant_id FROM {s}.messages m JOIN {s}.conversations c ON c.id = "
                    "m.conversation_id WHERE (c.agent = 'hr' OR c.agent LIKE 'hr.%%'))",
    "participant_identities": "participant_id IN (SELECT m.participant_id FROM {s}.messages m JOIN {s}.conversations c "
                              "ON c.id = m.conversation_id WHERE (c.agent = 'hr' OR c.agent LIKE 'hr.%%'))",
}


def row_filter(table: str, schema: str) -> str:
    """' WHERE …' that keeps a shadowed table to the rows HR may read ('' = every row)."""
    cond = ROW_FILTERS.get(table.lower())
    return (" WHERE " + cond.replace("{s}", _q(schema))).replace("%%", "%") if cond else ""


SECRET_COLUMNS = re.compile(r"token|secret|passw|hash|session|api_?key|storage_key|account_number|account_name|iban|"
                            r"swift|bank_branch|account_masked|avatar_url|invite", re.I)

KEYWORDS_BANNED = {
    "insert", "update", "delete", "merge", "truncate", "drop", "alter", "create", "grant", "revoke", "copy", "call", "do",
    "execute", "prepare", "deallocate", "listen", "unlisten", "notify", "lock", "vacuum", "analyze", "cluster", "reindex",
    "refresh", "set", "reset", "show", "begin", "commit", "rollback", "savepoint", "release", "discard",
    "comment", "into", "checkpoint", "returning",
}
# names that may stand before "(" without being a function call
PAREN_WORDS = {
    "select", "from", "where", "and", "or", "not", "in", "exists", "any", "all", "some", "values", "over", "filter",
    "within", "as", "on", "using", "join", "case", "when", "then", "else", "end", "union", "intersect", "except", "by",
    "having", "with", "lateral", "is", "like", "ilike", "between", "distinct", "array", "row", "group", "partition",
    "order", "limit", "offset", "nulls", "recursive", "materialized", "similar", "escape", "asc", "desc", "inner",
    "left", "right", "full", "outer", "cross", "natural", "rows", "range", "preceding", "following", "current",
    "unbounded", "to", "at", "zone", "time", "timestamp", "date", "interval", "numeric", "decimal", "varchar", "char",
    "character", "int", "integer", "bigint", "smallint", "real", "float", "double", "precision", "boolean", "text",
    "timestamptz", "of", "for", "only", "true", "false", "null",
}
FUNCS = {
    "count", "sum", "avg", "min", "max", "coalesce", "nullif", "greatest", "least", "round", "trunc", "floor", "ceil",
    "ceiling", "abs", "mod", "power", "sqrt", "sign", "div", "date_trunc", "date_part", "extract", "to_char", "to_date",
    "to_number", "to_timestamp", "make_date", "age", "now", "current_date", "current_timestamp", "localtimestamp",
    "lower", "upper", "initcap", "length", "char_length", "trim", "btrim", "ltrim", "rtrim", "substring", "substr",
    "left", "right", "replace", "concat", "concat_ws", "position", "strpos", "split_part", "regexp_replace",
    "regexp_match", "string_agg", "array_agg", "array_length", "unnest", "cardinality", "bool_and", "bool_or", "every",
    "stddev", "variance", "percentile_cont", "percentile_disc", "mode", "row_number", "rank", "dense_rank", "ntile",
    "lag", "lead", "first_value", "last_value", "nth_value", "cume_dist", "percent_rank", "cast", "generate_series",
    "jsonb_array_length", "json_array_length", "jsonb_extract_path_text", "json_extract_path_text", "jsonb_typeof",
    "jsonb_object_keys", "jsonb_array_elements", "jsonb_array_elements_text", "jsonb_build_object", "json_build_object",
    "jsonb_agg", "json_agg", "isfinite", "date_bin", "justify_days", "justify_interval", "make_interval",
}
# not here on purpose: repeat / lpad / rpad / format (one call can build gigabytes), reverse / translate (they turn a
# name into text the masking no longer knows)
# words that name the database, its users or settings without a "(": refused like a function outside FUNCS
SYSTEM_WORDS = {"current_catalog", "current_user", "session_user", "current_role", "user", "current_schema",
                "current_database", "current_setting", "set_config", "version", "inet_server_addr", "inet_client_addr",
                "pg_backend_pid", "txid_current", "current_query"}
CELL_CHARS = 4000
# a call of one of these inside another multiplies the text at each level (replace('a','a','aaaaaaaaaa') nested six
# times is 10 MB from a 200-character query): one level only
GROWING = {"replace", "regexp_replace"}


def nested_growth(toks: List[Tuple[str, str]]) -> Optional[str]:
    """The name of a GROWING call made inside another GROWING call, or None."""
    stack: List[str] = []
    for i, (kind, t) in enumerate(toks):
        if kind == "punct" and t == "(":
            prev = toks[i - 1] if i else ("", "")
            stack.append(prev[1].lower() if prev[0] == "ident" else "")
        elif kind == "punct" and t == ")":
            if stack:
                stack.pop()
        elif kind == "ident" and t.lower() in GROWING and i + 1 < len(toks) and toks[i + 1] == ("punct", "(") \
                and any(f in GROWING for f in stack):
            return t
    return None


class Refused(ValueError):
    pass


# ------------------------------------------------------------------ the schema the query may see
def schema_of(cursor) -> Tuple[str, Dict[str, List[Tuple[str, str]]], Set[str], Set[str]]:
    """(the current schema, {allowed table: [(column, type)…] visible}, every relation name in the database, every
    schema name) — read from PostgreSQL's catalog by us, never by the query."""
    cursor.execute("SELECT current_schema()")
    schema = cursor.fetchone()[0]
    cursor.execute("SELECT table_name, column_name, data_type FROM information_schema.columns "
                   "WHERE table_schema = current_schema() ORDER BY table_name, ordinal_position")
    cols: Dict[str, List[Tuple[str, str]]] = {}
    for table, column, kind in cursor.fetchall():
        if allowed_table(table) and allowed_column(column, kind):
            cols.setdefault(table, []).append((column, kind))
    cursor.execute("SELECT DISTINCT c.relname FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n "
                   "ON n.oid = c.relnamespace WHERE n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast') "
                   "AND c.relkind IN ('r', 'v', 'm', 'p', 'f')")
    relations = {r[0].lower() for r in cursor.fetchall()}
    cursor.execute("SELECT nspname FROM pg_catalog.pg_namespace")
    schemas = {r[0].lower() for r in cursor.fetchall()} | {"public", "pg_catalog", "information_schema"}
    return schema, cols, relations, schemas


def allowed_table(name: str) -> bool:
    n = name.lower()
    return n not in DENY_TABLES and (n in ALLOW_TABLES or n.startswith(ALLOW_PREFIXES))


def allowed_column(name: str, kind: str = "") -> bool:
    from hrapp import personal
    if kind == "bytea" or SECRET_COLUMNS.search(name):
        return False
    words = personal.key_words(name)
    joined = "_".join(words)
    if joined in personal.EXACT_DROP or any(w in personal.EXACT_DROP for w in words):
        return False
    for pattern in (personal.BIRTH, personal.IDENTITY, personal.STATUS, personal.HOME, personal.HEALTH, personal.CARD,
                    personal.PICTURE):
        if re.search(pattern, joined, re.I):
            return False
    if joined in ("gender", "sex", "jinsi", "nationality", "address", "home_address"):
        return False
    return True


# ------------------------------------------------------------------ the parse
TOKEN = re.compile(r"\s+|[A-Za-z_][A-Za-z0-9_$]*|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|'(?:[^']|'')*'|\"(?:[^\"]|\"\")+\"|"
                   r"::|<=|>=|<>|!=|\|\||[-+*/%(),.;=<>\[\]:]")


def tokens(sql: str) -> List[Tuple[str, str]]:
    """[(kind, text)] with kind ident | quoted | string | number | punct; anything else is refused."""
    out: List[Tuple[str, str]] = []
    pos = ends = 0
    while pos < len(sql):
        m = TOKEN.match(sql, pos)
        if not m:
            raise Refused(f"not understood at «{sql[pos:pos + 12]}» (no comments, $$ or E'' strings, only plain SELECT)")
        t = m.group(0)
        start, pos = pos, m.end()
        if t.isspace():
            continue
        if t[0] == "'" and out and out[-1][0] == "ident" and ends == start:
            raise Refused(f"no {out[-1][1]}'…' strings (escapes, bit or unicode strings): plain '…' only")
        ends = pos
        if t[0] == "'":
            out.append(("string", t))
        elif t[0] == '"':
            out.append(("quoted", t[1:-1].replace('""', '"')))
        elif t[0].isalpha() or t[0] == "_":
            out.append(("ident", t))
        elif t[0].isdigit():
            out.append(("number", t))
        else:
            out.append(("punct", t))
    return out


def check(sql: str, cols: Dict[str, List[Tuple[str, str]]], relations: Set[str], schemas: Set[str]) -> Tuple[str, Set[str]]:
    """The query (trailing ';' removed) and the allowed tables it names — or Refused with the reason."""
    text = str(sql or "").strip()
    if not text:
        raise Refused("empty query")
    if len(text) > 8000:
        raise Refused("query too long (8000 characters at most)")
    if "--" in text or "/*" in text:
        raise Refused("no comments in the query")
    if "$" in re.sub(r"'(?:[^']|'')*'", "", text):
        raise Refused("no $ (dollar quoting, parameters) in the query")
    text = text.rstrip().rstrip(";").rstrip()
    toks = tokens(text)
    if any(k == "punct" and t == ";" for k, t in toks):
        raise Refused("one statement only")
    first = next((t.lower() for k, t in toks if not (k == "punct" and t == "(")), "")
    if first not in ("select", "with"):
        raise Refused("only SELECT (or WITH … SELECT) is allowed")
    grows = nested_growth(toks)
    if grows:
        raise Refused(f"«{grows}()» inside another replace: one level only (it multiplies the text)")
    used: Set[str] = set()
    for i, (kind, t) in enumerate(toks):
        if kind not in ("ident", "quoted"):
            continue
        low = t.lower()
        nxt = toks[i + 1] if i + 1 < len(toks) else ("", "")
        prev = toks[i - 1] if i > 0 else ("", "")
        if kind == "ident" and low in KEYWORDS_BANNED:
            raise Refused(f"«{t}» is not allowed: this tool only reads")
        if kind == "ident" and low in SYSTEM_WORDS:
            raise Refused(f"«{t}»: names of the database, its users and settings are not readable here")
        if prev == ("punct", ".") and nxt in (("punct", "."), ("punct", "(")):
            raise Refused("no names of three parts (database.schema.table) and no function after a dot: write the "
                          "table name alone")
        if low.startswith("pg_") or low in ("information_schema", "pg_catalog"):
            raise Refused(f"«{t}»: the system catalog is not readable here — use hr_db_schema")
        if nxt == ("punct", ".") and low in schemas and prev != ("punct", "."):
            raise Refused(f"«{t}.…»: no schema-qualified names, write the table name alone")
        if nxt == ("punct", "(") and prev != ("punct", ".") and low not in PAREN_WORDS and low not in FUNCS:
            raise Refused(f"function «{t}()» is not allowed here (only counting, dates, text and number functions)")
        if prev == ("punct", "."):
            continue                                            # alias.column
        if low in cols:
            used.add(low)
        elif low in relations and prev != ("punct", "::"):
            raise Refused(f"table «{t}» is not readable here (secrets, raw chats, files or personal records) — see "
                          "hr_db_schema for what is")
    return text, used


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def wrap(text: str, used: Set[str], schema: str, cols: Dict[str, List[Tuple[str, str]]], limit: int, offset: int,
         count: bool = False, shape: Optional[List[Tuple[str, bool]]] = None) -> str:
    shadows = ", ".join(f"{_q(t)} AS NOT MATERIALIZED (SELECT {', '.join(_q(c) for c, _ in cols[t])} FROM "
                        f"{_q(schema)}.{_q(t)}{row_filter(t, schema)})" for t in sorted(used))
    head = f"WITH {shadows} " if shadows else ""
    if count:
        return f"{head}SELECT count(*) FROM ({text}) AS q"
    if not shape:
        return f"{head}SELECT * FROM ({text}) AS q LIMIT {int(limit)} OFFSET {int(offset)}"
    # every text-like column cut to CELL_CHARS in the database, before a row is fetched (columns by position: a query
    # may give two columns one name)
    alias = ", ".join(f"_c{i}" for i in range(len(shape)))
    cols = ", ".join((f"left(q._c{i}::text, {CELL_CHARS})" if cut else f"q._c{i}") + f" AS {_q(name)}"
                     for i, (name, cut) in enumerate(shape))
    return f"{head}SELECT {cols} FROM ({text}) AS q({alias}) LIMIT {int(limit)} OFFSET {int(offset)}"


# PostgreSQL type oids kept as they are (numbers, dates, booleans); anything else is cut as text
KEEP_TYPES = {16, 20, 21, 23, 26, 700, 701, 1700, 1082, 1083, 1114, 1184, 1186, 1266}


def shape_of(cursor, text: str, used: Set[str], schema: str, cols: Dict[str, List[Tuple[str, str]]]):
    """[(column name, cut?)] of the query, from its description with no row read."""
    cursor.execute(wrap(text, used, schema, cols, 0, 0))
    return [(d[0], d[1] not in KEEP_TYPES) for d in cursor.description]


def safe_error(exc: Exception, names: Set[str] = frozenset()) -> str:
    """The database's error, first line, without the values it quotes: a cast or a constraint must not carry a value
    out ("invalid input syntax for type integer: \"<a hidden value>\""). Quoted names the agent may see stay."""
    msg = str(exc).strip().splitlines()[0][:300] if str(exc).strip() else type(exc).__name__
    msg = re.sub(r'"([^"]*)"', lambda m: f'"{m.group(1)}"' if m.group(1).lower() in names else '"…"', msg)
    msg = re.sub(r"'(?:[^']|'')*'", "'…'", msg)
    return re.sub(r":\s*\S.*$", "", msg) if re.search(r"invalid input|out of range|malformed|syntax for type", msg) else msg


def _value(v: Any) -> Any:
    if isinstance(v, str) and len(v) > CELL_CHARS:
        return v[:CELL_CHARS] + "…"
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, (datetime, date, time)):
        return v.isoformat()
    if isinstance(v, (bytes, memoryview)):
        return "<bytes>"
    return v


# ------------------------------------------------------------------ the tools' work
def _cursor_ro(db: str):
    from django.db import connections
    return connections[db].cursor()


def schema_answer(db: str, table: str = "", offset: Any = 0) -> Dict[str, Any]:
    """What hr_db_query may read: the tables with their visible columns (and types, for one table) and foreign keys."""
    from django.db import transaction
    with transaction.atomic(using=db):
        try:
            with _cursor_ro(db) as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                _, cols, _, _ = schema_of(cur)
                cur.execute("""SELECT tc.table_name, kcu.column_name, ccu.table_name
                               FROM information_schema.table_constraints tc
                               JOIN information_schema.key_column_usage kcu ON tc.constraint_name = kcu.constraint_name
                                    AND tc.table_schema = kcu.table_schema
                               JOIN information_schema.constraint_column_usage ccu ON tc.constraint_name = ccu.constraint_name
                                    AND tc.table_schema = ccu.table_schema
                               WHERE tc.constraint_type = 'FOREIGN KEY' AND tc.table_schema = current_schema()""")
                fks: Dict[str, List[str]] = {}
                for t, c, ref in cur.fetchall():
                    if t in cols and ref in cols and any(c == x for x, _ in cols[t]):
                        fks.setdefault(t, []).append(f"{c}→{ref}")
        finally:
            transaction.set_rollback(True, using=db)
    want = str(table or "").strip().lower()
    if want:
        hits = [t for t in cols if t == want] or [t for t in cols if want in t]
        if not hits:
            return {"error": f"no readable table like «{want}»", "tables": sorted(cols)}
        return {"tables": [{"table": t, "columns": [f"{c}:{k}" for c, k in cols[t]], "links": fks.get(t, [])} for t in hits[:8]]}
    rows = [{"table": t, "columns": [c for c, _ in cols[t]], "links": fks.get(t, [])} for t in sorted(cols)]
    p = _page(rows, offset)
    return {"how": "Write one SELECT over these tables with hr_db_query (no schema prefix). Money in hr_payroll_* "
                   "tables is in tiyin (1 so'm = 100) except the sheet tables (hr_payroll_sheet_*: so'm). Personal "
                   "columns (passport, PINFL, birth date, address, card/bank numbers…) and secret tables are not here. "
                   "hr_db_schema(table=…) gives one table's column types.",
            "key_tables": {"hr_employee_profile": "employees (status, office_id→hr_office filial, department_id, job_title_id, hired_at)",
                           "hr_candidate": "candidates (job_id NULL = reserve; stage_id; applied_at)",
                           "hr_job": "vacancies", "hr_attendance_record": "a person's day (kind ON_TIME/LATE/ABSENT/ON_LEAVE)",
                           "hr_attendance_session": "check-in/out marks", "hr_payroll_sheet_bonus": "bonuses from the sheet (so'm)",
                           "hr_payroll_sheet_month": "closed months (snapshot)", "hr_lesson": "onboarding lessons and tests"},
            **p, "tables_total": len(rows)}


def _page(rows: List[Any], offset: Any) -> Dict[str, Any]:
    try:
        offset = max(0, int(offset or 0))
    except (TypeError, ValueError):
        offset = 0
    out, size = [], 0
    for r in rows[offset:]:
        n = len(json.dumps(r, ensure_ascii=False, default=str)) + 1
        if out and size + n > PAGE_CHARS:
            break
        out.append(r)
        size += n
    end = offset + len(out)
    state = {"offset": offset, "shown": len(out), "total": len(rows), "complete": offset == 0 and end >= len(rows)}
    if end < len(rows):
        state["next_offset"] = end
    return {"rows": out, "page": state}


def query(db: str, sql: str, offset: Any = 0, row_cap: int = ROW_CAP, whole: bool = False) -> Dict[str, Any]:
    """Run one checked SELECT read-only: its rows (at most ROW_CAP / PAGE_CHARS), the total count, the page state.
    `whole` (a file, not the model's page): up to `row_cap` rows without the characters' cap."""
    from django.db import transaction
    from django.db.utils import DatabaseError
    try:
        offset = max(0, int(offset or 0))
    except (TypeError, ValueError):
        offset = 0
    with transaction.atomic(using=db):
        try:
            with _cursor_ro(db) as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute(f"SET LOCAL statement_timeout = {TIMEOUT_MS}")
                schema, cols, relations, schemas = schema_of(cur)
                try:
                    text, used = check(sql, cols, relations, schemas)
                except Refused as exc:
                    return {"error": str(exc), "refused": "query_not_allowed", "sql": str(sql)[:500]}
                try:
                    with transaction.atomic(using=db):         # a savepoint: a bad query leaves the reads alive
                        cur.execute(wrap(text, used, schema, cols, 0, 0, count=True))
                        total = int(cur.fetchone()[0])
                        shape = shape_of(cur, text, used, schema, cols)
                        cur.execute(wrap(text, used, schema, cols, row_cap, offset, shape=shape))
                        names = [d[0] for d in cur.description]
                        fetched = cur.fetchall()
                except DatabaseError as exc:
                    known = set(relations) | {c.lower() for t in cols for c, _ in cols[t]}
                    msg = safe_error(exc, known)
                    hint = ""
                    if "does not exist" in msg and "column" in msg:
                        hint = " (a hidden personal/secret column, or a typo: hr_db_schema(table=…) lists the columns)"
                    elif "statement timeout" in msg or "canceling statement" in msg:
                        hint = f" (over {TIMEOUT_MS // 1000} s: narrow it — a date range, a filter, fewer joins)"
                    return {"error": f"the database refused the query: {msg}{hint}", "sql": text[:500]}
        finally:
            transaction.set_rollback(True, using=db)
    rows = [{n: _value(v) for n, v in zip(names, r)} for r in fetched]
    p = {"rows": rows, "page": {"shown": len(rows)}} if whole else _page(rows, 0)
    shown = p["page"]["shown"]
    end = offset + shown
    state = {"offset": offset, "shown": shown, "total": total, "complete": offset == 0 and end >= total}
    if end < total:
        state["next_offset"] = end
        state["note"] = (f"INCOMPLETE: rows {offset + 1}–{end} of {total}. Call again with offset={end}, or aggregate "
                         "(COUNT / SUM / GROUP BY) in the query")
    return {"columns": names, "rows": p["rows"], "page": state, "read_only": True}
