"""lex.uz (Uzbek law) for the legal contract, from official sources only (docs/decisions/014).

LEXUZ_MODE=mock   the contract's demo answers (marked "demo": true).
LEXUZ_MODE=real   law texts: the codes and laws the company saved from lex.uz into knowledge/law/ (the Knowledge page,
                  For: Laws) as Word, PDF or text, named after the law ("Mehnat kodeksi.pdf"). They are read here, split
                  into articles ("161-modda.", "Статья 161.", "Article 161."), searched and quoted with the file they came
                  from, and read again when a file changes. lex.uz has no API, so its pages are never read.
                  Law changes: lex.uz's official RSS feed (LEXUZ_RSS, default https://lex.uz/rss), read when asked.
Nothing is stored. Agents cite only the articles these texts contain, and the engine checks it (runtime/grounding.py).
"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from agentco import contracts

MODE = os.environ.get("LEXUZ_MODE", "mock")
RSS = os.environ.get("LEXUZ_RSS", "https://lex.uz/rss")
FOLDER = Path("knowledge") / "law"
TYPES = (".pdf", ".docx", ".txt", ".md")
SUPERSCRIPT = str.maketrans("¹²³⁴⁵⁶⁷⁸⁹⁰", "1234567890")
HEADER = re.compile(
    r"(?m)^[ \t]*(?:"
    r"(?P<a>\d{1,4}(?:[¹²³⁴⁵⁶⁷⁸⁹⁰]{1,2}|-\d{1,2})?)[ \t]*-[ \t]*(?:modda|модда)\b\.?"
    r"|(?:Статья|Article|Modda|Модда)[ \t]+(?P<b>\d{1,4}(?:[¹²³⁴⁵⁶⁷⁸⁹⁰]{1,2}|[-.]\d{1,2})?)\.?"
    r")[ \t]*(?P<title>[^\n]{0,300})")
CYRILLIC = {"а": "a", "б": "b", "в": "v", "г": "g", "ғ": "g'", "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z", "и": "i",
            "й": "y", "к": "k", "қ": "q", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
            "у": "u", "ў": "o'", "ф": "f", "х": "x", "ҳ": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "'",
            "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya"}
STOP = {"va", "bilan", "uchun", "qanday", "qachon", "kerak", "mumkin", "bo'yicha", "haqida", "the", "and", "for", "what",
        "how", "что", "как", "для", "при", "или", "the", "modda", "moddasi", "qonun", "kodeks", "kodeksi"}
_cache: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}


def _norm(text: str) -> str:
    """Lower case, Uzbek and Russian Cyrillic in Latin letters, one kind of apostrophe: how texts are compared."""
    text = str(text or "").lower().replace("ʻ", "'").replace("’", "'").replace("`", "'").replace("ʼ", "'")
    return "".join(CYRILLIC.get(ch, ch) for ch in text)


def _stems(text: str) -> set:
    """Words as their first five letters: Uzbek endings vary ("bo'shatish", "bo'shatilganda" → "bo'sh")."""
    return {w[:5] for w in re.findall(r"[a-z0-9']{3,}", _norm(text)) if w not in STOP}


def _number(raw: str) -> str:
    raw = str(raw or "").strip().rstrip(".")
    m = re.match(r"(\d+)([¹²³⁴⁵⁶⁷⁸⁹⁰]+)$", raw)
    return f"{m.group(1)}-{m.group(2).translate(SUPERSCRIPT)}" if m else raw.replace(".", "-")


def _articles(path: Path) -> List[Dict[str, Any]]:
    """The articles of one saved law text (cached until the file changes). A file with fewer than 3 is not a law text."""
    mtime = path.stat().st_mtime
    hit = _cache.get(str(path))
    if hit and hit[0] == mtime:
        return hit[1]
    from agentco.files import FileError, read_text
    try:
        text = read_text(path)
    except (FileError, OSError, ValueError):
        text = ""
    code = re.sub(r"[_-]+", " ", path.stem).strip()
    link = re.search(r"https?://(?:www\.)?lex\.uz/(?:\w+/)?docs/-?\d+", text)
    heads = list(HEADER.finditer(text))
    items = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        title = (m.group("title") or "").strip(" .:")
        body = text[m.end():end].strip()
        items.append({"code": code, "number": _number(m.group("a") or m.group("b")), "title": title, "text": body[:6000],
                      "url": link.group(0) if link else f"{FOLDER.as_posix()}/{path.name}",
                      "date": date.fromtimestamp(mtime).isoformat(),
                      "stems": _stems(title), "body": _stems(body[:6000])})
    items = items if len(items) >= 3 else []
    _cache[str(path)] = (mtime, items)
    return items


def _laws() -> List[Dict[str, Any]]:
    folder = Path(os.environ.get("COMPANY_DIR") or ".") / FOLDER
    if not folder.is_dir():
        return []
    out: List[Dict[str, Any]] = []
    for path in sorted(folder.iterdir()):
        if path.is_file() and path.suffix.lower() in TYPES and not path.name.startswith("."):
            out += _articles(path)
    return out


NONE_SAVED = {"error": "No law texts are saved on this server yet: the codes and laws the company needs are saved from "
                       "lex.uz and uploaded on the Knowledge page (For: Laws). Say that you cannot answer from the law "
                       "until they are.", "unavailable": True}


def _real_search_law(query: str) -> Dict[str, Any]:
    laws = _laws()
    if not laws:
        return NONE_SAVED
    wanted = _stems(query)
    scored = []
    for a in laws:
        score = 3 * len(wanted & a["stems"]) + len(wanted & a["body"])
        if score:
            scored.append((score, a))
    scored.sort(key=lambda x: -x[0])
    return {"results": [{"code": a["code"], "title": a["title"] or f"{a['number']}-modda", "article": a["number"],
                         "url": a["url"], "date": a["date"]} for _, a in scored[:8]]}


def _real_get_article(code: str, number: str) -> Dict[str, Any]:
    laws = _laws()
    if not laws:
        return NONE_SAVED
    n = _number(str(number))
    same = [a for a in laws if a["number"] == n]
    named = _stems(code)
    best = [a for a in same if named & _stems(a["code"])] if named else same
    if not best:
        return {"error": f"Article {n} of {code or 'this law'} is not in the law texts saved on this server. Do not cite "
                         f"it: say it was not found, and that its text can be added from lex.uz on the Knowledge page."}
    a = best[0]
    return {"code": a["code"], "number": n, "title": a["title"] or None, "text": a["text"], "url": a["url"],
            "version_date": a["date"]}


def _real_law_updates(days: Optional[int] = None) -> Dict[str, Any]:
    import httpx
    days = max(1, min(int(days or 7), 90))
    try:
        r = httpx.get(RSS, timeout=20, follow_redirects=True,
                      headers={"User-Agent": "AgentCompany (law updates from the official lex.uz RSS feed)"})
    except httpx.HTTPError as exc:
        return {"error": f"lex.uz RSS did not answer ({type(exc).__name__})"}
    if r.status_code != 200:
        return {"error": f"lex.uz RSS answered {r.status_code}"}
    raw = r.content[:4_000_000]
    if b"<!DOCTYPE" in raw[:4096] or b"<!ENTITY" in raw:
        return {"error": "lex.uz RSS: unexpected XML"}
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return {"error": "lex.uz RSS: not readable"}
    since = datetime.now(timezone.utc) - timedelta(days=days)
    updates = []
    for item in root.iter("item"):
        try:
            when: Optional[datetime] = parsedate_to_datetime(item.findtext("pubDate") or "")
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            when = None
        if when is not None and when < since:
            continue
        summary = re.sub(r"<[^>]+>", " ", item.findtext("description") or "")
        summary = re.sub(r"\s+", " ", summary).strip()[:400]
        link = (item.findtext("link") or item.findtext("guid") or "").strip()      # lex.uz may give a relative link
        if link and not link.startswith("http"):
            link = "https://lex.uz" + ("" if link.startswith("/") else "/") + link
        updates.append({"code": None, "title": re.sub(r"\s+", " ", item.findtext("title") or "").strip()[:300],
                        "date": when.date().isoformat() if when else "", "url": link, "summary": summary or None})
    return {"days": days, "updates": updates[:50]}


def _answer(tool: str, real, *args: Any) -> Any:
    if MODE == "mock":
        return contracts.demo("legal", tool)
    return real(*args)


def search_law(query):
    """Find laws and articles about a question (e.g. dismissal for absence, VAT for restaurants)."""
    return _answer("search_law", _real_search_law, query)


def get_article(code, number):
    """The current text of one article, with its link and the date of its version."""
    return _answer("get_article", _real_get_article, code, number)


def law_updates(days=None):
    """Laws and changes published in the last N days (default 7)."""
    return _answer("law_updates", _real_law_updates, days)


TOOLS = {"search_law": search_law, "get_article": get_article, "law_updates": law_updates}
