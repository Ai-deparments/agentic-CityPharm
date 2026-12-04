"""Company knowledge (RAG), v0.2: PostgreSQL full-text search over client-<id>/knowledge/ and saved notes, in the
company's own database.

Chunks are re-indexed only when a file changes (mtime), each file in one transaction (a search never sees half of
it). The two tools (search, add) are the stable contract: a later retriever (embeddings with pgvector) replaces the
internals without touching agents or company.yaml.

Who reads what: a file in a department's folder (knowledge/hr/maosh.md) is that department's: only its agents (and
leadership) find it or get it as context, so asking the SMM agent never brings HR's salary table into the answer.
Files anywhere else, and saved notes, are for everyone.
"""

from __future__ import annotations

import csv
import io
import re
import time
from pathlib import Path

from hrapp.files import DOCUMENT_TYPES, FileError, read_tables, read_text
from hrapp.runtime.packages import PackageError
from hrapp.sheets import header_row

TABLES = """
CREATE TABLE IF NOT EXISTS knowledge_chunks (id BIGSERIAL PRIMARY KEY, source TEXT NOT NULL, title TEXT, body TEXT,
  tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple', coalesce(title, '') || ' ' || coalesce(body, ''))) STORED);
CREATE INDEX IF NOT EXISTS knowledge_chunks_tsv ON knowledge_chunks USING GIN (tsv);
CREATE INDEX IF NOT EXISTS knowledge_chunks_source ON knowledge_chunks (source);
CREATE TABLE IF NOT EXISTS knowledge_files (path TEXT PRIMARY KEY, mtime DOUBLE PRECISION, chunks INTEGER);
ALTER TABLE knowledge_files ADD COLUMN IF NOT EXISTS problem TEXT;
ALTER TABLE knowledge_files ADD COLUMN IF NOT EXISTS off BOOLEAN NOT NULL DEFAULT FALSE;
"""


def chunks(text: str, size: int):
    """Split on blank lines / headings, then pack paragraphs into chunks of about `size` characters."""
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n(?=#)", text) if p.strip()]
    buf = ""
    for p in paras:
        if buf and len(buf) + len(p) > size:
            yield buf
            buf = ""
        while len(p) > size:
            yield p[:size]
            p = p[size:]
        buf = f"{buf}\n\n{p}" if buf else p
    if buf:
        yield buf


def csv_chunks(text: str, size: int, header: int = 0):
    """Price lists, menus, supplier lists: rows packed into chunks that each start with the header row, so every
    passage keeps its column names. `header`: the line holding them; a title above it goes once, in the first passage."""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return
    above, head = lines[:header], lines[header]
    rows, used = [], len(head)
    for row in lines[header + 1:]:
        if rows and used + len(row) + 1 > size:
            yield "\n".join(above + [head] + rows)
            above, rows, used = [], [], len(head)
        rows.append(row)
        used += len(row) + 1
    yield "\n".join(above + [head] + rows)


def read_parts(f: Path, size: int):
    """(title, passages) of one file. Spreadsheets (.csv, .xlsx: each sheet) row by row under their header row;
    documents (.md, .txt, .docx, .pdf) paragraph by paragraph. FileError when it cannot be read."""
    if f.suffix.lower() in (".csv", ".xlsx"):
        tables = read_tables(f.read_bytes(), f.name)
        parts = []
        for table in tables:
            rows = [["" if v is None else v for v in row] for row in table.rows if any(v not in (None, "") for v in row)]
            at, buf = header_row(rows), io.StringIO()
            writer = csv.writer(buf)
            writer.writerows(rows[:at])
            above = sum(1 for line in buf.getvalue().splitlines() if line.strip())      # a cell may hold a line break
            writer.writerows(rows[at:])
            head = f"## {table.name}\n" if len(tables) > 1 else ""
            parts += [head + part for part in csv_chunks(buf.getvalue(), size, above)]
        return f.stem, parts
    text = read_text(f)
    title = next((line.lstrip("# ").strip() for line in text.splitlines() if line.strip()), f.stem)[:120]
    return title, list(chunks(text, size))


def fts_query(text: str) -> str:
    """Any of the question's words (a to_tsquery text: letters and digits only, so nothing can break it)."""
    words = [w for w in re.findall(r"\w+", text.lower()) if len(w) > 2][:12]
    return " | ".join(dict.fromkeys(words))


def register(app):
    cfg = app.config
    app.migrate(TABLES)
    store = app.store

    def folder() -> Path:
        p = Path(cfg.get("path", "knowledge"))
        return p if p.is_absolute() else app.company_dir / p

    def ingest(args=None) -> str:
        root = Path(args[0]) if args else folder()
        if not root.is_dir():
            return f"no folder {root}"
        exts = set(cfg.get("extensions") or DOCUMENT_TYPES)
        seen, added = set(), 0
        known = {r["path"]: r for r in store.query("SELECT path, mtime, off FROM knowledge_files")}
        for f in sorted(root.rglob("*")):
            if not f.is_file() or f.suffix.lower() not in exts or f.name.lower() == "readme.md":
                continue
            rel = str(f.relative_to(root))
            seen.add(rel)
            mtime = f.stat().st_mtime
            if rel in known and (known[rel]["off"] or known[rel]["mtime"] == mtime):
                continue
            problem = None
            try:
                title, parts = read_parts(f, int(cfg.get("chunk_chars", 1200)))
            except (FileError, OSError) as exc:          # kept with its reason: the web page shows why
                title, parts, problem = f.stem, [], getattr(exc, "code", "file.bad")
            with store.transaction() as conn:
                # switched off while it was being read: it stays off, whichever of the two commits first
                row = conn.execute("SELECT off FROM knowledge_files WHERE path=%s FOR UPDATE", (rel,)).fetchone()
                if row and row["off"]:
                    continue
                conn.execute("DELETE FROM knowledge_chunks WHERE source=%s", (rel,))
                with conn.cursor() as cur:
                    cur.executemany("INSERT INTO knowledge_chunks (source, title, body) VALUES (%s,%s,%s)",
                                    [(rel, title, c) for c in parts])
                conn.execute("INSERT INTO knowledge_files (path, mtime, chunks, problem) VALUES (%s,%s,%s,%s) ON CONFLICT (path) "
                             "DO UPDATE SET mtime=excluded.mtime, chunks=excluded.chunks, problem=excluded.problem",
                             (rel, mtime, len(parts), problem))
            added += 1
        for gone in set(known) - seen:
            with store.transaction() as conn:
                conn.execute("DELETE FROM knowledge_chunks WHERE source=%s", (gone,))
                conn.execute("DELETE FROM knowledge_files WHERE path=%s", (gone,))
        return f"indexed {added} changed files, removed {len(set(known) - seen)}, total {len(seen)} files in {root}"

    def switch(args, off: bool) -> str:
        """One document switched off (its passages go at once, no search finds it and no reading brings it back) or on
        again (read now). The file stays where it is. knowledge/law/ has no switch: the legal tools read it themselves."""
        root, rel = folder().resolve(), " ".join(args).strip()
        target = (root / rel).resolve()
        if root not in target.parents or not target.is_file() or target.suffix.lower() not in set(cfg.get("extensions") or DOCUMENT_TYPES):
            raise PackageError(f"no document '{rel}' in {root}")
        rel = str(target.relative_to(root))
        if Path(rel).parts[0] == "law":
            raise PackageError(f"'{rel}': the legal tools read knowledge/law/ themselves, so it cannot be switched off here")
        app.log("document_off" if off else "document_on", {"path": rel})
        if not off:
            store.execute("UPDATE knowledge_files SET off=FALSE, mtime=NULL WHERE path=%s", (rel,))
            return ingest()
        with store.transaction() as conn:
            conn.execute("INSERT INTO knowledge_files (path, mtime, chunks, off) VALUES (%s,%s,0,TRUE) ON CONFLICT (path) "
                         "DO UPDATE SET off=TRUE, mtime=excluded.mtime, chunks=0, problem=NULL", (rel, target.stat().st_mtime))
            conn.execute("DELETE FROM knowledge_chunks WHERE source=%s", (rel,))
        return f"{rel} is off: no agent finds it until it is switched on"

    def readable(agent_id=None):
        """(every department, the departments whose folders this agent may read). Not an argument of the tool: the
        model cannot ask for another department's documents."""
        engine = app.engine
        departments = list((engine.org.get("departments") or {}).keys())
        agent_id = agent_id or engine.current_agent()
        if not agent_id:                                   # a command on the server (search, ingest): everything
            return departments, departments
        dept = (engine.agents.get(agent_id) or {}).get("department")
        return departments, (departments if dept == "leadership" else [dept])

    def find(query: str, top_k=None, agent_id=None):
        q = fts_query(query)
        if not q:
            return []
        every, mine = readable(agent_id)
        rows = store.query("SELECT source, title, body, ts_rank(tsv, q) AS score FROM knowledge_chunks, to_tsquery('simple', %s) AS q "
                           "WHERE tsv @@ q AND (split_part(source, '/', 1) <> ALL(%s::text[]) OR split_part(source, '/', 1) = ANY(%s::text[])) "
                           "ORDER BY score DESC, id LIMIT %s", (q, every, mine, int(top_k or cfg.get("top_k", 3))))
        return [{"source": r["source"], "title": r["title"], "text": r["body"], "score": round(float(r["score"]), 4)} for r in rows]

    @app.tool("search")
    def search(query: str, top_k: int = None):
        hits = find(query, top_k)
        if hits:                                   # which documents the answer drew on: shown in the monitor
            app.log("sources", {"sources": sorted({h["source"] for h in hits})})
        return hits

    @app.tool("add")
    def add(title: str, text: str):
        source = f"note:{time.strftime('%Y-%m-%d')}"
        store.execute("INSERT INTO knowledge_chunks (source, title, body) VALUES (%s,%s,%s)", (source, title, text))
        app.log("note_added", {"title": title})
        return {"status": "saved", "source": source}

    @app.command("ingest")
    def ingest_cmd(args):
        return ingest(args)

    @app.command("off")
    def off_cmd(args):
        return switch(args, True)

    @app.command("on")
    def on_cmd(args):
        return switch(args, False)

    @app.command("search")
    def search_cmd(args):
        return "\n\n".join(f"{h['source']} ({h['score']}): {h['text'][:300]}" for h in search(" ".join(args)))

    @app.on("startup")
    def on_startup(**_):
        app.log("ingest", ingest())

    @app.schedule("hourly")
    def reindex():
        return ingest()

    if cfg.get("auto_context", True):
        @app.context
        def relevant(agent, task):
            floor = float(cfg.get("min_score") or 0)
            hits = [h for h in find(task, agent_id=agent["id"]) if not floor or h["score"] >= floor]
            if hits:
                app.log("sources", {"sources": sorted({h["source"] for h in hits})})
            return "\n\n".join(f"({h['source']}) {h['text']}" for h in hits) or None
