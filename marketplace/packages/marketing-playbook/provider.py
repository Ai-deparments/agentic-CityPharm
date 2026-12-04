"""Marketing playbook: the methods of a working marketing team, read by the Marketing department's agents on demand.

The library is plain Markdown in library/<topic>.md, each file with a short header:

    ---
    title: Content plan
    for: [smm, head, creative]          # the marketing agents it is written for
    about: "When to read it, in one line."
    source: "where the method comes from"
    ---

It ships with the package and is read from disk once (no database, no outside service, nothing added to every
question): `topics` lists it, `read` gives one topic (a long one in parts), `search` finds passages by words.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List

import yaml

LIBRARY = Path(__file__).with_name("library")
PART_CHARS = 9000                 # one `read` answer at most: a long topic comes in parts
PASSAGE_CHARS = 1400
WORD = re.compile(r"[\w']{3,}", re.UNICODE)


def load(folder: Path = LIBRARY) -> Dict[str, Dict[str, Any]]:
    """{topic id: {id, title, for, about, source, body}} of every library file (README.md skipped)."""
    topics: Dict[str, Dict[str, Any]] = {}
    for f in sorted(folder.glob("*.md")):
        if f.name.lower() == "readme.md":
            continue
        text = f.read_text(encoding="utf-8")
        meta: Dict[str, Any] = {}
        body = text
        if text.startswith("---"):
            end = text.find("\n---", 3)
            if end > 0:
                try:
                    meta = yaml.safe_load(text[3:end]) or {}
                except yaml.YAMLError:
                    meta = {}
                body = text[end + 4:].lstrip("\n")
        roles = meta.get("for") or []
        topics[f.stem] = {"id": f.stem, "title": str(meta.get("title") or f.stem), "about": str(meta.get("about") or ""),
                          "for": [str(r) for r in (roles if isinstance(roles, list) else [roles])],
                          "source": str(meta.get("source") or ""), "body": body.strip()}
    return topics


def parts(body: str, size: int = PART_CHARS) -> List[str]:
    """A topic cut at headings or blank lines into parts of at most `size` characters."""
    blocks = [b for b in re.split(r"\n(?=#{1,3} )|\n\s*\n", body) if b.strip()]
    out, buf = [], ""
    for block in blocks:
        while len(block) > size:
            out.append(block[:size])
            block = block[size:]
        if buf and len(buf) + len(block) + 2 > size:
            out.append(buf)
            buf = ""
        buf = f"{buf}\n\n{block}" if buf else block
    if buf:
        out.append(buf)
    return out or [""]


def passages(topics: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every topic's sections (a heading with what follows it) as searchable passages."""
    out = []
    for t in topics.values():
        for section in re.split(r"\n(?=#{1,3} )", t["body"]):
            section = section.strip()
            while section:
                out.append({"topic": t["id"], "title": t["title"], "text": section[:PASSAGE_CHARS]})
                section = section[PASSAGE_CHARS:].strip()
    return out


def find(topics: Dict[str, Dict[str, Any]], pool: List[Dict[str, Any]], query: str, top_k: int = 3) -> List[Dict[str, Any]]:
    """Passages ranked by how many of the query's words they hold (a topic's title counts double)."""
    words = {w.lower() for w in WORD.findall(query or "")}
    if not words:
        return []
    scored = []
    for p in pool:
        text, title = p["text"].lower(), p["title"].lower()
        hits = sum(text.count(w) for w in words)
        found = sum(1 for w in words if w in text or w in title)
        if found:
            score = found * 10 + min(hits, 20) + 5 * sum(1 for w in words if w in title)
            scored.append((score, p))
    scored.sort(key=lambda s: -s[0])
    return [{"topic": p["topic"], "title": p["title"], "text": p["text"], "score": s} for s, p in scored[:top_k]]


def register(app):
    topics = load()
    pool = passages(topics)

    def role() -> str:
        """The asking agent's own id inside its department ("marketing.smm" → "smm"), or ''."""
        agent = app.engine.current_agent() or ""
        return agent.split(".", 1)[1].split("#", 1)[0] if "." in agent else agent

    @app.tool("topics")
    def list_topics(**_ignored):          # it takes nothing: a model that sends an argument still gets the list
        mine = role()
        rows = [{"id": t["id"], "title": t["title"], "about": t["about"], "yours": mine in t["for"]} for t in topics.values()]
        rows.sort(key=lambda r: (not r["yours"], r["id"]))
        return {"topics": rows, "how": "read(topic) gives one in full; search(query) finds passages across all of them"}

    @app.tool("read")
    def read(topic: str, part: int = 1):
        key = str(topic or "").strip().lower().removesuffix(".md")
        t = topics.get(key)
        if t is None:
            near = [i for i in topics if key and (key in i or i in key)] or sorted(topics)[:12]
            return {"error": f"no topic '{topic}'; for example: {', '.join(near)}"}
        chunks = parts(t["body"])
        n = max(1, min(int(part or 1), len(chunks)))
        app.log("read", {"topic": key, "part": n})
        out = {"topic": key, "title": t["title"], "source": t["source"], "part": n, "parts": len(chunks), "text": chunks[n - 1]}
        if n < len(chunks):
            out["next"] = f"read(topic='{key}', part={n + 1})"
        return out

    @app.tool("search")
    def search(query: str, top_k: int = 3):
        hits = find(topics, pool, query, max(1, min(int(top_k or 3), 8)))
        if hits:
            app.log("search", {"topics": sorted({h["topic"] for h in hits})})
        return {"query": query, "passages": hits} if hits else {"query": query, "passages": [],
                                                                  "note": "nothing matched: try other words, or topics"}
