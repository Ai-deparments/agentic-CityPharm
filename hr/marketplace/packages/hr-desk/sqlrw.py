"""«Как Ritm» (the owner, 30.11): one write door to HR's data next to the read door (sqlro.py) — the agent itself
decides what to change, the code decides whether it may and keeps every change undoable.

    hr_db_write(sql)   one INSERT / UPDATE / DELETE on a table of WRITE_COLUMNS, only its listed columns

Who: the owner and HR's / finance's approvers asking in a private chat (cabinet.everyone, from who asked — never from
the prompt), or an approval a person who may decide pressed. Anybody else is refused before anything is read, so no
approval can even be asked for in their name (provider.py).

How it is kept safe, in code:
- the text is parsed with sqlro's tokenizer: one statement, no comments / $ / E'' strings; it starts with UPDATE <table>,
  DELETE FROM <table> or INSERT INTO <table> (<columns>) VALUES …; the table is on WRITE_COLUMNS; no SELECT, WITH,
  RETURNING, ON CONFLICT, FROM / USING another table, a second command, SET / COPY / DDL words, system names
  (current_catalog, current_user…), names of three parts or a function after a dot; functions only from sqlro.FUNCS;
  the ONLY table it names is the one it changes (an id it needs is looked up first with hr_db_query and written as a
  value) — so nothing from any other table, secret or not, can be copied into a row;
- the changed table is reached through a temporary view of its visible columns (pg_temp, searched first, dropped
  before the end): its personal and secret columns do not exist for the statement — no WHERE on them, no whole-row
  cast that carries them; the columns it may set are the table's WRITE_COLUMNS (never a key, an account / Telegram
  binding, consent, what the bot sends a candidate, who leads whom), checked in the text and again on the rows after;
- the statement is tried first in a savepoint (RETURNING the key) and undone: more than MAX_ROWS rows → refused; the
  approved call runs only on the rows the preview showed (`expect`); then the rows are locked and copied whole (the
  backup) before it runs for real; the journal (hrdesk_db_writes: who, on whose word, the statement, the backup, the
  rows after) is written in the same transaction, so a change never exists without its way back;
- Django's post_save / post_delete are sent for every row touched, so the candidate search index, the folders and the
  1C sync see a raw change exactly as a page save;
- a row that comes from the company's Odoo (hr_external_ref, 02.12: Odoo is the main source) keeps what Odoo owns on
  it: an UPDATE of such a column or a DELETE of such a row is refused at the preview, with «Odoo’da oʻzgartiriladi /
  меняется в Odoo» — never a silent write the next sync would undo (ODOO_OWNS; hand-made rows are changed as before);
- statement_timeout 5 s, constraints checked at once (a foreign key a DELETE would break refuses it); the database's
  error text reaches the model without the values it quotes.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Set, Tuple

MAX_ROWS = 30
TIMEOUT_MS = 5000
JOURNAL = "hrdesk_db_writes"

# What HR's agent may change, column by column: recruiting (candidates, the reserve, cards, comments, tags, vacancies)
# and the staff structure. Never pay, attendance or time off (money and what pay is counted from: the pages' buttons),
# accounts, roles, chats, files; never a key, a Telegram / account binding, consent and retention, what the bot sends
# a candidate (notice, onboarding link, the office's directions), a hire / reject decision, nor who leads whom
# (manager, a department's head: the TEAM scope of the pages), nor the ids the pay sheets match on (legacy_id, key).
WRITE_COLUMNS: Dict[str, Set[str]] = {
    "hr_candidate": {"first_name", "last_name", "email", "phone", "cover_letter", "reject_reason", "job_id", "stage_id",
                     "source_id", "applied_at", "created_at", "updated_at"},
    "hr_candidate_card": {"headline", "skills", "city", "summary", "external_url", "vacancy_id", "match_reason",
                          "onboarding_note", "updated_at"},
    "hr_candidate_comment": {"candidate_id", "body", "at"},
    "hr_candidate_tag": {"candidate_id", "tag_id"},
    "hr_job": {"title", "department", "office", "department_ref_id", "office_ref_id", "employment_type", "quantity",
               "closing_date", "description", "status", "created_at", "updated_at"},
    "hr_employee_profile": {"first_name", "last_name", "work_email", "handle", "job_title_id", "department_id",
                            "office_id", "work_schedule_id", "employment_type", "status", "hired_at", "updated_at"},
    "hr_department": {"name", "description", "created_at", "updated_at"},
    "hr_job_title": {"name", "department_id", "created_at"},
    "hr_office": {"name", "city", "timezone", "is_headquarters", "created_at", "updated_at"},
}
WRITE_TABLES = set(WRITE_COLUMNS)
# A row from Odoo: its Odoo models and the columns behind the API keys hr_external_ref.data.owned names (manba.py).
ODOO_OWNS: Dict[str, Tuple[Tuple[str, ...], Dict[str, str]]] = {
    "hr_employee_profile": (("hr.employee",), {"first_name": "firstName", "last_name": "lastName", "work_email": "email",
                                               "work_phone": "workPhone", "job_title_id": "jobTitle",
                                               "department_id": "department", "office_id": "office",
                                               "manager_id": "managerId"}),
    "hr_department": (("hr.department",), {"name": "name", "parent_id": "parentId", "head_id": "headId"}),
    "hr_job_title": (("hr.job", "hr.employee.job_title"), {"name": "title", "department_id": "departmentId"}),
    "hr_office": (("hr.work.location", "res.company"), {"name": "name"}),
}
ODOO_REFUSED = "Odoo’dan keladi, Odoo’da oʻzgartiriladi / приходит из Odoo, меняется в Odoo"
AUTO_COLUMNS = {"updated_at", "modified_at"}
VALUE_BYTES = 20000                                  # one value written: a vacancy text fits, a blown-up string does not          # set by triggers / the statement itself without being named

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS {JOURNAL} (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at timestamptz NOT NULL DEFAULT now(),
    who text NOT NULL DEFAULT '', telegram_id bigint, agent text NOT NULL DEFAULT '', approval bigint,
    op text NOT NULL, target text NOT NULL, statement text NOT NULL,
    ids jsonb NOT NULL DEFAULT '[]', before jsonb NOT NULL DEFAULT '[]', after jsonb NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS {JOURNAL}_at ON {JOURNAL} (at);
"""


def _sqlro():
    from pathlib import Path
    import importlib.util
    spec = importlib.util.spec_from_file_location("hrapp_pkg_hr_desk_sqlro_w", Path(__file__).resolve().parent / "sqlro.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


ro = _sqlro()
Refused = ro.Refused

ALLOWED_HERE = {"set", "into", "insert", "update", "delete", "default"}       # placed words, checked by position below
BANNED = (set(ro.KEYWORDS_BANNED) - ALLOWED_HERE) | {"conflict", "with", "recursive", "only", "select", "using",
                                                      "table", "lateral"}


def _columns(cursor, schema: str, table: str) -> Tuple[List[str], List[str]]:
    """(visible columns, hidden columns) of one table."""
    cursor.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = %s "
                   "AND table_name = %s ORDER BY ordinal_position", [schema, table])
    seen, hidden = [], []
    for name, kind in cursor.fetchall():
        (seen if ro.allowed_column(name, kind) else hidden).append(name)
    return seen, hidden


def _primary_key(cursor, schema: str, table: str) -> Optional[str]:
    cursor.execute("""SELECT a.attname FROM pg_catalog.pg_index i
                      JOIN pg_catalog.pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
                      WHERE i.indrelid = (quote_ident(%s) || '.' || quote_ident(%s))::regclass AND i.indisprimary""",
                   [schema, table])
    keys = [r[0] for r in cursor.fetchall()]
    return keys[0] if len(keys) == 1 else None


def target_of(sql: str) -> Tuple[str, str, int, List[Tuple[str, str]]]:
    """(op, the table it changes, its token's place, the tokens) from the tokenizer — or Refused."""
    text = str(sql or "").strip()
    if not text:
        raise Refused("empty statement")
    if len(text) > 8000:
        raise Refused("statement too long (8000 characters at most)")
    if "--" in text or "/*" in text:
        raise Refused("no comments in the statement")
    if "$" in re.sub(r"'(?:[^']|'')*'", "", text):
        raise Refused("no $ (dollar quoting, parameters) in the statement")
    toks = ro.tokens(text.rstrip().rstrip(";").rstrip())
    low = [t.lower() if k == "ident" else t for k, t in toks]
    op = low[0] if low else ""
    if op == "update":
        at = 1
    elif op == "delete" and low[1:2] == ["from"]:
        at = 2
    elif op == "insert" and low[1:2] == ["into"]:
        at = 2
    else:
        raise Refused("only UPDATE <table> SET … WHERE …, DELETE FROM <table> WHERE … or INSERT INTO <table> (columns) "
                      "VALUES (…) (reads go through hr_db_query)")
    if at >= len(toks) or toks[at][0] not in ("ident", "quoted"):
        raise Refused("name the table right after the command, without a schema")
    target = toks[at][1].lower()
    if target not in WRITE_TABLES:
        raise Refused(f"«{toks[at][1]}» may not be changed here: only {', '.join(sorted(WRITE_TABLES))}")
    if at + 1 < len(toks) and toks[at + 1] == ("punct", "."):
        raise Refused("no schema-qualified names, write the table name alone")
    return op, target, at, toks


def check(sql: str, relations: Set[str], visible: List[str], hidden: List[str]) -> Dict[str, Any]:
    """{op, target, alias, text, columns (the ones it sets)} — or Refused."""
    op, target, at, toks = target_of(sql)
    text = str(sql).strip().rstrip().rstrip(";").rstrip()
    if any(k == "punct" and t == ";" for k, t in toks):
        raise Refused("one statement only")
    low = [t.lower() if k == "ident" else t for k, t in toks]
    alias = None
    nxt = at + 1
    if nxt < len(toks) and low[nxt] == "as":
        nxt += 1
    if (nxt < len(toks) and toks[nxt][0] == "ident" and low[nxt] not in ("set", "where", "values")
            and toks[nxt] != ("punct", "(")):
        alias = low[nxt]
    hidden_low = {h.lower() for h in hidden}
    names = {target} | ({alias} if alias else set())
    columns: List[str] = []
    depth = 0
    set_at = None
    for i, (kind, t) in enumerate(toks):
        if kind == "punct":
            depth += 1 if t == "(" else -1 if t == ")" else 0
            continue
        if kind not in ("ident", "quoted"):
            continue
        w = t.lower()
        prev = toks[i - 1] if i else ("", "")
        nx = toks[i + 1] if i + 1 < len(toks) else ("", "")
        if kind == "ident" and (w in BANNED or w in ro.SYSTEM_WORDS):
            raise Refused(f"«{t}» is not allowed in a change (one plain INSERT … VALUES / UPDATE / DELETE on one table; "
                          "look anything else up first with hr_db_query)")
        if kind == "ident" and w in ("insert", "update", "delete") and i != 0:
            raise Refused(f"«{t}» only as the command itself")
        if kind == "ident" and w == "into" and not (op == "insert" and i == 1):
            raise Refused("«into» only in INSERT INTO <table>")
        if kind == "ident" and w == "set":
            if op != "update" or set_at is not None or depth:
                raise Refused("one SET, in an UPDATE only")
            set_at = i
        if w.startswith("pg_") or w in ("information_schema", "pg_catalog"):
            raise Refused(f"«{t}»: the system catalog is not reachable here")
        if prev == ("punct", ".") and (nx == ("punct", ".") or nx == ("punct", "(")):
            raise Refused("no names of three parts and no function after a dot")
        if w in hidden_low:
            raise Refused(f"«{t}» is a personal or secret column: it can be neither read nor written here")
        if i == at or (alias and i in (at + 1, at + 2) and w == alias):
            continue
        if w in names and prev != ("punct", "."):
            if nx != ("punct", "."):
                raise Refused(f"«{t}» only as {t}.column (no whole-row use of the changed table)")
            after = toks[i + 2] if i + 2 < len(toks) else ("", "")
            if after[0] not in ("ident", "quoted"):
                raise Refused(f"«{t}.{after[1]}»: name a column")
            continue
        if nx == ("punct", ".") and prev != ("punct", "."):
            raise Refused(f"«{t}.…»: only the changed table's own columns, as column or {target}.column")
        if nx == ("punct", "(") and prev != ("punct", ".") and w not in ro.PAREN_WORDS and w not in ro.FUNCS:
            raise Refused(f"function «{t}()» is not allowed here (only counting, dates, text and number functions)")
        if prev == ("punct", "."):
            continue
        if w in relations and w != target and prev != ("punct", "::"):
            raise Refused(f"«{t}»: a change names only the table it changes — look the ids up first with hr_db_query "
                          "and write them as values")
    grows = ro.nested_growth(toks)
    if grows:
        raise Refused(f"«{grows}()» inside another replace: one level only (it multiplies the text)")
    allowed = WRITE_COLUMNS[target] & {v.lower() for v in visible}
    if op == "update":
        if set_at is None:
            raise Refused("UPDATE needs SET")
        if set_at + 1 < len(toks) and toks[set_at + 1] == ("punct", "("):
            raise Refused("write SET a = …, b = … (no (a, b) = (…))")
        depth = 0
        for i in range(set_at + 1, len(toks)):
            kind, t = toks[i]
            if kind == "punct":
                depth += 1 if t == "(" else -1 if t == ")" else 0
                continue
            if depth == 0 and kind == "ident" and low[i] in ("where", "from"):
                break
            if depth == 0 and kind in ("ident", "quoted") and i + 1 < len(toks) and toks[i + 1] == ("punct", "=") \
                    and toks[i - 1] in (("ident", toks[set_at][1]), ("punct", ",")):
                columns.append(t.lower())
        if not columns:
            raise Refused("SET column = value, …")
        if not any(low[i] == "where" for i in range(set_at, len(toks))):
            raise Refused("an UPDATE without WHERE would change every row: say which rows")
    elif op == "insert":
        if at + 1 >= len(toks) or toks[at + 1] != ("punct", "("):
            raise Refused("INSERT INTO <table> (column, …) VALUES (…): name the columns")
        i = at + 2
        while i < len(toks) and toks[i] != ("punct", ")"):
            if toks[i][0] in ("ident", "quoted"):
                columns.append(toks[i][1].lower())
            i += 1
        if not columns:
            raise Refused("name the columns of the INSERT")
        if i + 1 >= len(toks) or low[i + 1] != "values":
            raise Refused("INSERT … VALUES (…) only")
    else:
        if not any(low[i] == "where" for i in range(at, len(toks))):
            raise Refused("a DELETE without WHERE would remove every row: say which rows")
    for c in columns:
        if c not in allowed:
            raise Refused(f"«{c}» of {target} is not changed through the agent: it may set "
                          f"{', '.join(sorted(allowed))}")
    return {"op": op, "target": target, "alias": alias, "text": text, "columns": columns}


def _json(v: Any) -> Any:
    return json.loads(json.dumps(v, default=str)) if v is not None else None


def _rows(cursor, schema: str, target: str, pk: str, ids: List[Any]) -> List[Dict[str, Any]]:
    """The whole rows (every column: the backup) from the table itself, locked."""
    if not ids:
        return []
    cursor.execute(f"SELECT to_jsonb(t) FROM {ro._q(schema)}.{ro._q(target)} t WHERE t.{ro._q(pk)} = ANY(%s) "
                   f"ORDER BY t.{ro._q(pk)} FOR UPDATE", [list(ids)])
    return [r[0] if isinstance(r[0], dict) else json.loads(r[0]) for r in cursor.fetchall()]


def _shown(rows: List[Dict[str, Any]], visible: List[str]) -> List[Dict[str, Any]]:
    """What the model sees of the rows: visible columns only, long text cut."""
    return [{c: ro._value(r.get(c)) for c in visible if c in r} for r in rows]


def _too_big(rows: List[Dict[str, Any]]) -> List[str]:
    """The columns whose new value is over VALUE_BYTES."""
    return sorted({c for r in rows for c, v in r.items()
                   if v is not None and len(json.dumps(v, default=str).encode()) > VALUE_BYTES})


def _forbidden_changes(before: List[Dict[str, Any]], after: List[Dict[str, Any]], pk: str, target: str) -> List[str]:
    """The columns an UPDATE changed that it may not (whatever the parse missed, the rows themselves tell)."""
    ok = WRITE_COLUMNS[target] | AUTO_COLUMNS
    old = {str(r.get(pk)): r for r in before}
    bad: Set[str] = set()
    for row in after:
        was = old.get(str(row.get(pk))) or {}
        for col, value in row.items():
            if col not in ok and was.get(col) != value:
                bad.add(col)
    return sorted(bad)


def _odoo_refusal(cur, schema: str, op: str, target: str, pk: str, before: List[Dict[str, Any]],
                  after: List[Dict[str, Any]]) -> Optional[str]:
    """Why this UPDATE / DELETE may not touch rows that come from Odoo (None: it may)."""
    if target not in ODOO_OWNS or op not in ("update", "delete") or not before:
        return None
    cur.execute("SELECT to_regclass(%s)", [f"{schema}.hr_external_ref"])
    if cur.fetchone()[0] is None:
        return None
    models, columns = ODOO_OWNS[target]
    ids = [int(r[pk]) for r in before if r.get(pk) is not None]
    cur.execute(f"SELECT object_id, data FROM {ro._q(schema)}.hr_external_ref WHERE source = 'odoo' AND model = ANY(%s) "
                f"AND object_id = ANY(%s) ORDER BY id", [list(models), ids])
    data: Dict[int, Dict[str, Any]] = {}
    for oid, d in cur.fetchall():
        data.setdefault(int(oid), d if isinstance(d, dict) else json.loads(d or "{}"))
    if not data:
        return None
    if op == "delete":
        live = sorted(i for i, d in data.items() if not d.get("archived"))
        if live:
            return (f"{ODOO_REFUSED}: {target} {', '.join(map(str, live))} — Odoo’da arxivlang / архивируйте в Odoo "
                    "(qoʻlda qoʻshilganlarini oʻchirish mumkin / добавленные вручную удалять можно)")
        return None
    new = {str(r.get(pk)): r for r in after}
    hit: Set[str] = set()
    rows: List[str] = []
    for old in before:
        d = data.get(int(old[pk]))
        if d is None:
            continue
        owned = set(d.get("owned") or [])
        now = new.get(str(old[pk])) or {}
        cols = {c for c, key in columns.items() if key in owned and c in now and now.get(c) != old.get(c)}
        if cols:
            hit |= cols
            rows.append(str(old[pk]))
    if hit:
        return (f"{ODOO_REFUSED}: {target}.{', '.join(sorted(hit))} ({', '.join(rows)}) — Odoo’da tuzating, keyingi "
                "sinxronlash shu yerga olib keladi / исправьте в Odoo, следующая синхронизация принесёт сюда")
    return None


def _model_of(table: str):
    from django.apps import apps
    return next((m for m in apps.get_models() if m._meta.db_table == table), None)


def _signal(db: str, target: str, op: str, before: List[Dict[str, Any]], ids: List[Any]) -> List[str]:
    """post_save / post_delete for each row touched, as a page save sends them (the search index, folders, 1C)."""
    from django.db.models.signals import post_delete, post_save
    model = _model_of(target)
    if model is None:
        return []
    problems: List[str] = []
    if op == "delete":
        for row in before:
            obj = model(**{f.attname: row.get(f.column) for f in model._meta.concrete_fields if f.column in row})
            obj._state.db = db
            for _, res in post_delete.send_robust(sender=model, instance=obj, using=db, origin=obj):
                if isinstance(res, Exception):
                    problems.append(type(res).__name__)
        return problems
    for obj in model.objects.using(db).filter(pk__in=list(ids)):
        for _, res in post_save.send_robust(sender=model, instance=obj, created=op == "insert", raw=False, using=db,
                                            update_fields=None):
            if isinstance(res, Exception):
                problems.append(type(res).__name__)
    return problems


def _expected(value: Any) -> Optional[List[str]]:
    if value in (None, "", []):
        return None
    items = value if isinstance(value, list) else str(value).split(",")
    return sorted(str(x).strip() for x in items if str(x).strip())


def _preview(op: str, target: str, text: str, before, after) -> str:
    """What the approver reads: the statement itself and each row before → after (visible columns, trimmed)."""
    lines = [f"{op.upper()} {target}: {max(len(before), len(after))} row(s)", text[:600]]
    for i in range(max(len(before), len(after)))[:10]:
        b = before[i] if i < len(before) else {}
        a = after[i] if i < len(after) else {}
        changed = {k: (b.get(k), a.get(k)) for k in sorted(set(a) | set(b)) if b.get(k) != a.get(k)}
        lines.append("; ".join(f"{k}: {str(o)[:60]!s} → {str(n)[:60]!s}" for k, (o, n) in changed.items())[:400])
    return "\n".join(lines)


def write(db: str, sql: str, dry_run: bool = False, who: Optional[Dict[str, Any]] = None,
          expect: Any = None) -> Dict[str, Any]:
    """Check, try, back up, change and journal one statement — or say why not (nothing changed then).
    `who`: {name, telegram_id, agent, approval} for the journal; `expect`: the keys the approved preview showed."""
    from django.db import connections, transaction
    from django.db.utils import DatabaseError
    who = who or {}
    try:
        op, target, _, _ = target_of(sql)
    except Refused as exc:
        return {"error": str(exc), "refused": "statement_not_allowed", "nothing_changed": True}
    names: Set[str] = set()
    try:
        with transaction.atomic(using=db):
            with connections[db].cursor() as cur:
                cur.execute(f"SET LOCAL statement_timeout = {TIMEOUT_MS}")
                cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
                schema, read_cols, relations, _ = ro.schema_of(cur)
                visible, hidden = _columns(cur, schema, target)
                names = set(relations) | {c.lower() for c in visible} | {c for t in read_cols for c, _ in read_cols[t]}
                try:
                    plan = check(sql, relations, visible, hidden)
                except Refused as exc:
                    return {"error": str(exc), "refused": "statement_not_allowed", "nothing_changed": True}
                pk = _primary_key(cur, schema, target)
                if not pk or pk not in visible:
                    return {"error": f"{target} has no single primary key: not changed here", "nothing_changed": True}
                # the changed table as its visible columns only: pg_temp is searched first, gone at the end
                cur.execute(f"CREATE TEMP VIEW {ro._q(target)} AS SELECT {', '.join(ro._q(c) for c in visible)} "
                            f"FROM {ro._q(schema)}.{ro._q(target)}")
                try:
                    cur.execute("SELECT to_regclass(%s) = to_regclass(%s)", [ro._q(target), f"pg_temp.{ro._q(target)}"])
                    if not cur.fetchone()[0]:                     # pg_temp not searched first: the shadow is not there
                        return {"error": "this database's search_path does not put the temporary schema first: "
                                         "nothing changed", "nothing_changed": True}
                    ref = ro._q(plan["alias"] or target)
                    statement = f"{plan['text']} RETURNING {ref}.{ro._q(pk)}"
                    if op == "delete" and target in ODOO_OWNS:
                        # which rows it names, before a foreign key can answer first: a row from Odoo is Odoo's to say
                        try:
                            with transaction.atomic(using=db):
                                cur.execute("SET CONSTRAINTS ALL DEFERRED")
                                cur.execute(statement)
                                named = [{pk: r[0]} for r in cur.fetchall()]
                                transaction.set_rollback(True, using=db)
                        except DatabaseError:
                            named = []
                        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
                        odoo_says = _odoo_refusal(cur, schema, "delete", target, pk, named, [])
                        if odoo_says:
                            return {"error": odoo_says, "refused": "odoo_owned", "nothing_changed": True}
                    try:
                        with transaction.atomic(using=db):               # the probe: which rows, then undone
                            cur.execute(statement)
                            probe = [r[0] for r in cur.fetchall()]
                            after_probe = _rows(cur, schema, target, pk, probe) if op != "delete" else []
                            transaction.set_rollback(True, using=db)
                    except DatabaseError as exc:
                        return {"error": f"the database refused it: {ro.safe_error(exc, names)}", "nothing_changed": True}
                    big = _too_big(after_probe)
                    if big:
                        return {"error": f"{', '.join(big)}: a value over {VALUE_BYTES // 1000} KB is not written here",
                                "nothing_changed": True}
                    if len(probe) > MAX_ROWS:
                        return {"error": f"it would change {len(probe)} rows; at most {MAX_ROWS} at a time — narrow the "
                                         "WHERE (or do it in parts after the person confirms)",
                                "rows_matched": len(probe), "nothing_changed": True}
                    if not probe:
                        return {"result": "no row matched: nothing changed", "rows": 0, "nothing_changed": True}
                    want = _expected(expect)
                    if want is not None and op != "insert" and want != sorted(map(str, probe)):
                        return {"error": "the rows it would change now are not the ones the approval showed: nothing "
                                         "changed — ask again", "nothing_changed": True}
                    before = _rows(cur, schema, target, pk, probe) if op != "insert" else []
                    odoo_says = _odoo_refusal(cur, schema, op, target, pk, before, after_probe)
                    if odoo_says:
                        return {"error": odoo_says, "refused": "odoo_owned", "nothing_changed": True}
                    if dry_run:
                        shown_b, shown_a = _shown(before, visible), _shown(after_probe, visible)
                        out = {"preview": _preview(op, target, plan["text"], shown_b, shown_a), "rows": len(probe),
                               "before": shown_b, "after": shown_a, "dry_run": True}
                        if op != "insert":
                            out["pinned"] = {"expect": ",".join(map(str, probe))}
                        return out
                    cur.execute(statement)
                    ids = [r[0] for r in cur.fetchall()]
                    if len(ids) > MAX_ROWS or (op != "insert" and sorted(map(str, ids)) != sorted(map(str, probe))):
                        transaction.set_rollback(True, using=db)
                        return {"error": "the rows changed while it ran: nothing changed, try again",
                                "nothing_changed": True}
                    after = _rows(cur, schema, target, pk, ids) if op != "delete" else []
                    bad = _forbidden_changes(before, after, pk, target) if op == "update" else []
                    if bad:
                        transaction.set_rollback(True, using=db)
                        return {"error": f"it would change {', '.join(bad)}, which the agent never changes: nothing "
                                         "changed", "nothing_changed": True}
                    cur.execute("SELECT to_regclass(%s)", [f"{schema}.{JOURNAL}"])
                    if cur.fetchone()[0] is None:                 # app.migrate makes it; a bare test database may not
                        cur.execute(SCHEMA)
                    cur.execute(f"INSERT INTO {ro._q(schema)}.{JOURNAL} (who, telegram_id, agent, approval, op, target, "
                                f"statement, ids, before, after) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, "
                                f"%s::jsonb, %s::jsonb) RETURNING id",
                                [str(who.get("name") or "")[:200], _int(who.get("telegram_id")),
                                 str(who.get("agent") or "")[:100], _int(who.get("approval")), op, target, plan["text"],
                                 json.dumps(_json(ids)), json.dumps(_json(before)), json.dumps(_json(after))])
                    journal_id = cur.fetchone()[0]
                finally:
                    try:
                        with transaction.atomic(using=db):
                            cur.execute(f"DROP VIEW IF EXISTS pg_temp.{ro._q(target)}")
                    except DatabaseError:
                        pass                                      # an aborted transaction takes the view with it
                problems = _signal(db, target, op, before, ids)
    except DatabaseError as exc:
        return {"error": f"the database refused it: {ro.safe_error(exc, names)}", "nothing_changed": True}
    out = {"done": f"{op.upper()} {target}: {len(ids)} row(s)", "rows": len(ids), "journal": journal_id,
           "before": _shown(before, visible), "after": _shown(after, visible),
           "undo": f"the old rows are kept in the journal #{journal_id} ({JOURNAL})"}
    if problems:
        out["warnings"] = problems[:5]
    return out


def _int(v: Any) -> Optional[int]:
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None
