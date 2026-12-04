"""Seller guide: the company's own rules for its seller agent, kept in files the company writes and changes.

The guide is every document in the company's seller-guide/ folder (config `path`): Markdown, text, Word, PDF, Excel or
CSV, in file-name order. Each file is a section, and so is each heading inside one (#, ## or ###). A new section is a
new file or a new heading; a changed rule is the file saved again. The next question reads the guide as it is then:
no code and no prompt change.

The seller (config `context_agents`) gets the guide with every question (`@app.context`); the others granted its tools
(the copywriter, the targetologist, SMM, the CMO) read the company's facts in it with `search`/`read` when they need
them (2026-11-24: the copywriter wrote empty ads, no document of theirs said what the course was). The whole of
it while it fits in `max_chars`, else its contents, the first file in full (its general rules) and the sections that
match the question best, with `read` and `search` for the rest. A long file with no heading at all (a Word file without
heading styles) is cut into passages of SPLIT_CHARS, so the closest ones are chosen, not the whole file.

`context: rag` (the owner, 2026-11-14: as few tokens as an exact answer needs): every question gets only the files
outside the brand folders (the general rules), the brand's list file(s) (a folder's files named 00…, else its first),
the other sections' titles, and the `rag_top` sections closest to the question within `rag_chars`; the seller reads
any other with `read` before it tells the customer what that section says. A line that is there only to be found —
"**Kalit so'zlar:** …", "Keywords: …", "Manba: …", "Source: …" — is searched but never shown, in either mode.
Words match across alphabets and endings: Uzbek in Cyrillic is also read in Latin ("қуруқ тери" finds "quruq teri"),
and a word is also looked for without its usual ending ("terim" finds "teri", "кожи" finds "кожа").

Brands: a top folder named as one of the company's brands (META_BRANDS' name: "aurora/" for Aurora) holds that brand's
own files. A customer who wrote to that brand (the seller desk tells which: `current_customer`) gets the files outside
the folders and that brand's folder only, and is told so; a customer of no known brand, or of a brand with no folder,
gets every folder. The guide is their only source; a number in their
answer must be one the guide showed (the engine's answer check, decisions/014, counts this context as a source).
"""

from __future__ import annotations

import math
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from agentco.files import DOCUMENT_TYPES, FileError, read_text

MAX_FILE_BYTES = 20 * 2 ** 20          # one file of the guide; a bigger one is skipped and named as a problem
PART_CHARS = 9000                      # one `read` answer at most: a long section comes in parts
PASSAGE_CHARS = 1400
SPLIT_CHARS = 6000                     # a file with no heading is cut into passages of about this many characters
HEADING = re.compile(r"^(#{1,3})[ \t]+(.+?)[ \t]*#*[ \t]*$", re.MULTILINE)
WORD = re.compile(r"\w{3,}", re.UNICODE)
TERM = re.compile(r"[\w']{3,}", re.UNICODE)  # a word of a question, with its apostrophe (o'z, qo'l)
HIDDEN = re.compile(r"^[ \t>]*(\*\*)?(kalit so['ʻʼ’‘`]zlar|keywords|ключевые слова)[ \t]*:.*$|^[ \t>]*(manba|source|источник)[ \t]*:.*$",
                    re.IGNORECASE | re.MULTILINE)   # lines there only to be found: searched, never shown
RAG_TOP, RAG_CHARS = 2, 4500            # context: rag — at most this many closest sections, within this many characters
RAG_MIN = 130                           # …and only one whose words weigh this much (best's score: a word a quarter of
                                        # the sections hold weighs about 135)
APOSTROPHES = str.maketrans({c: "'" for c in "\u02bb\u02bc\u2019\u2018`\u00b4"})
CYRILLIC = {"а": "a", "б": "b", "в": "v", "г": "g", "ғ": "g'", "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z",
            "и": "i", "й": "y", "к": "k", "қ": "q", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
            "с": "s", "т": "t", "у": "u", "ў": "o'", "ф": "f", "х": "x", "ҳ": "h", "ц": "ts", "ч": "ch", "ш": "sh",
            "щ": "sh", "ъ": "'", "ь": "", "э": "e", "ю": "yu", "я": "ya", "ы": "i"}
LATIN_ENDINGS = ("larimizga", "larimizni", "laringiz", "larining", "lardan", "larda", "larga", "larni", "ingiz",
                 "imiz", "ning", "lar", "dan", "chi", "ga", "ka", "qa", "da", "ni", "im", "ing", "si", "mi", "m", "i")
CYRILLIC_ENDINGS = ("ами", "ями", "ого", "его", "ому", "ему", "ыми", "ими", "ой", "ей", "ая", "яя", "ое", "ее", "ые",
                    "ие", "ую", "юю", "ов", "ев", "ах", "ях", "ам", "ям", "ом", "ем", "ы", "и", "а", "я", "у", "ю",
                    "е", "о", "ь")
STOP = {"bor", "bormi", "yo'q", "kerak", "kerakmi", "menga", "sizda", "sizlarda", "qancha", "salom", "assalomu",
        "alaykum", "rahmat", "uchun", "bilan", "qanday", "qanaqa", "nima", "nimaga", "yana", "ham", "men", "siz",
        "shu", "edi", "ekan", "bo'ladimi", "mumkinmi", "iltimos", "qaysi", "yaxshi", "kerakmas", "qilsak", "bo'lsa",
        "есть", "как", "что", "для", "это", "мне", "вас", "здравствуйте", "спасибо", "пожалуйста", "можно", "или",
        "какой", "какая", "какие", "лучше", "хочу", "хорошо", "тоже", "еще", "ещё", "the", "and", "you", "have"}


def guide_files(folder: Path) -> List[Path]:
    """The guide's files inside `folder` (subfolders too), in name order; hidden files, README.md and anything that
    leads outside the folder (a link) are left out."""
    if not folder.is_dir():
        return []
    root = folder.resolve()
    out = []
    for f in sorted(folder.rglob("*"), key=lambda p: p.relative_to(folder).as_posix().lower()):
        rel = f.relative_to(folder)
        if any(part.startswith(".") for part in rel.parts) or f.name.lower() == "readme.md":
            continue
        if not f.is_file() or f.suffix.lower() not in DOCUMENT_TYPES:
            continue
        try:
            f.resolve().relative_to(root)
        except ValueError:
            continue
        out.append(f)
    return out


def file_title(f: Path) -> str:
    """"02-mahsulotlar_va_narxlar.md" → "mahsulotlar va narxlar": the name without its order number."""
    return re.sub(r"^\d+[\s._-]*", "", f.stem).replace("_", " ").replace("-", " ").strip() or f.stem


def split_sections(text: str, title: str) -> List[Tuple[str, str]]:
    """(title, text) of each part of one file: what comes before its first heading carries the file's own title, then
    one part per heading (the heading line stays in its text)."""
    marks = list(HEADING.finditer(text))
    out: List[Tuple[str, str]] = []
    head = text[: marks[0].start()] if marks else text
    if head.strip():
        out.append((title, head.strip()))
    for i, m in enumerate(marks):
        body = text[m.start(): marks[i + 1].start() if i + 1 < len(marks) else len(text)].strip()
        if body:
            out.append((m.group(2).strip(), body))
    return out


def parts(text: str, size: int = PART_CHARS) -> List[str]:
    """A section cut at blank lines into parts of at most `size` characters."""
    blocks = [b for b in re.split(r"\n\s*\n", text) if b.strip()]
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


def brand_folder(rel: str) -> str:
    """The top folder a guide file is in ("aurora/kraska.docx" → "aurora"); "" for a file outside the folders."""
    parts_ = rel.split("/")
    return parts_[0] if len(parts_) > 1 else ""


def plain(text: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def for_brand(state: Dict[str, Any], brand: str) -> Tuple[Dict[str, Any], str]:
    """(the guide for a customer of `brand`, the folder chosen): the files outside the folders and the folder named as
    the brand; the whole guide and "" when the brand is not known or has no folder of its own."""
    want = plain(brand)                                # an empty folder counts: none of the other brands' files then
    folders = {s["brand"] for s in state["sections"] if s["brand"]} | set(state.get("folders") or [])
    mine = next((f for f in sorted(folders) if want and plain(f) == want), "")
    if not mine:
        return state, ""
    sections = [s for s in state["sections"] if s["brand"] in ("", mine)]
    return dict(state, sections=sections, files=[f for f in state["files"] if brand_folder(f) in ("", mine)],
                chars=sum(len(s["text"]) for s in sections)), mine


def customer_brand() -> str:
    """The brand the seller desk's customer wrote to, while it answers them; "" anywhere else."""
    try:
        from agentco.apps.seller.desk import current_customer
    except Exception:  # noqa: BLE001 — a guide without the desk: every brand
        return ""
    return str((current_customer() or {}).get("brand") or "")


def serving_customer() -> bool:
    """The seller desk is answering one of its customers (a chat), not a staff member asking the seller."""
    try:
        from agentco.apps.seller.desk import current_customer
    except Exception:  # noqa: BLE001
        return False
    return current_customer() is not None


UNKNOWN_BRAND = ("\nWhich of the company's brands this customer wrote to is not known. Never list, name or compare the "
                 "company's brands; ask what they need, then answer only about the product they ask for.")


def words(text: str) -> set:
    return {w.lower() for w in WORD.findall(text or "")}


def flat(text: str) -> str:
    """Text as it is searched: lower case, one kind of apostrophe."""
    return str(text or "").lower().translate(APOSTROPHES)


def latin(word: str) -> str:
    """Uzbek written in Cyrillic, read in Latin ("қуруқ" → "quruq"); a word with no Cyrillic stays as it is."""
    return "".join(CYRILLIC.get(ch, ch) for ch in word)


def stem(word: str) -> str:
    """The word without its usual ending, when enough of it stays ("terim" → "teri", "кожи" → "кож")."""
    cyr = bool(re.search(r"[а-яёўқғҳ]", word))
    for end in (CYRILLIC_ENDINGS if cyr else LATIN_ENDINGS):
        if word.endswith(end) and len(word) - len(end) >= (3 if cyr else 4):
            return word[: -len(end)]
    return word


def forms(query: str) -> List[set]:
    """For each word of the question that means something, the forms it may be found as."""
    out = []
    for w in {w.strip("'") for w in TERM.findall(flat(query))}:
        lat = latin(w)
        if len(w) < 3 or w in STOP or lat in STOP:
            continue
        found = {w, stem(w)}
        if lat != w:
            found |= {lat, stem(lat)}
        out.append({f for f in found if len(f) >= 3})
    return out


def shown(text: str) -> str:
    """A section as the seller is given it: without the lines that are there only to be found."""
    return re.sub(r"\n{3,}", "\n\n", HIDDEN.sub("", str(text or ""))).strip()


class Guide:
    """The guide as the files are now: read again whenever a file is added, changed or removed (by name, size and
    modification time), so a rule saved a minute ago is the rule of the next question."""

    def __init__(self, folder):
        self._folder = folder                 # a Path, or a function giving it (the company folder is known late)
        self._lock = threading.Lock()
        self._key: Optional[tuple] = None
        self._state: Dict[str, Any] = {"sections": [], "files": [], "problems": [], "chars": 0, "updated": None}

    @property
    def folder(self) -> Path:
        return Path(self._folder() if callable(self._folder) else self._folder)

    def current(self) -> Dict[str, Any]:
        folder = self.folder
        files = guide_files(folder)
        key = tuple((f.relative_to(folder).as_posix(), f.stat().st_size, f.stat().st_mtime_ns) for f in files) + \
            tuple(sorted(d.name for d in folder.iterdir() if d.is_dir()) if folder.is_dir() else ())   # a brand's folder
        with self._lock:
            if key != self._key:
                self._state = self._read(folder, files)
                self._key = key
            return self._state

    @staticmethod
    def _read(folder: Path, files: List[Path]) -> Dict[str, Any]:
        sections: List[Dict[str, Any]] = []
        problems: List[Dict[str, str]] = []
        names: List[str] = []
        newest = 0.0
        for f in files:
            rel = f.relative_to(folder).as_posix()
            try:
                if f.stat().st_size > MAX_FILE_BYTES:
                    raise FileError("file.big", rel)
                text = read_text(f)
            except (FileError, OSError) as exc:
                problems.append({"file": rel, "problem": getattr(exc, "code", "file.bad")})
                continue
            names.append(rel)
            newest = max(newest, f.stat().st_mtime)
            text = text.replace("\r\n", "\n")
            pieces = split_sections(text, file_title(f))
            if not HEADING.search(text) and len(pieces) == 1 and len(pieces[0][1]) > SPLIT_CHARS:
                title, body = pieces[0]                # a Word file without heading styles: passages to choose from
                chunks = parts(body, SPLIT_CHARS)
                pieces = [(f"{title} ({n}/{len(chunks)})", chunk) for n, chunk in enumerate(chunks, 1)]
            for title, body in pieces:
                sections.append({"id": str(len(sections) + 1), "title": title[:120], "file": rel,
                                 "first_file": len(names) == 1, "brand": brand_folder(rel), "text": body})
        updated = datetime.fromtimestamp(newest, tz=timezone.utc) if newest else None
        folders = sorted(d.name for d in folder.iterdir() if d.is_dir() and not d.name.startswith(".")) \
            if folder.is_dir() else []
        return {"sections": sections, "files": names, "problems": problems, "folders": folders,
                "chars": sum(len(s["text"]) for s in sections), "updated": updated}


def contents(sections: List[Dict[str, Any]]) -> str:
    return "\n".join(f"  {s['id']}. {s['title']}  ({s['file']}, {len(s['text'])} chars)" for s in sections)


def best(sections: List[Dict[str, Any]], query: str, top_k: int) -> List[Tuple[int, Dict[str, Any]]]:
    """Sections ranked by the query's words they hold, in any of the word's forms: a word few sections hold counts
    more than one most of them hold ("nabor" over "teri"), a word in the title more again."""
    asked = forms(query)
    if not asked:
        return []
    texts = [(flat(s["text"]), flat(s["title"])) for s in sections]
    hits = [[next((f for f in sorted(word, key=len, reverse=True) if f in t or f in ti), "") for word in asked]
            for t, ti in texts]
    n = len(sections)
    weight = [math.log((n + 1) / (sum(1 for h in hits if h[i]) + 0.5)) for i in range(len(asked))]
    scored = []
    for s, (text, title), hit in zip(sections, texts, hits):
        if any(hit):
            score = sum(10 * weight[i] + (5 * weight[i] if h in title else 0) for i, h in enumerate(hit) if h)
            score = int(round(score * 10)) + min(sum(text.count(h) for h in hit if h), 10)
            scored.append((score, s))
    scored.sort(key=lambda pair: (-pair[0], int(pair[1]["id"])))
    return scored[:top_k]


def find(sections: List[Dict[str, Any]], key: str) -> Optional[Dict[str, Any]]:
    """A section by its number, or by its title (whole, then in part)."""
    key = str(key or "").strip().rstrip(".")
    by_id = {s["id"]: s for s in sections}
    if key in by_id:
        return by_id[key]
    named = [s for s in sections if key and key.lower() in (s["file"].lower(), s["file"].rsplit("/", 1)[-1].lower(),
                                                          Path(s["file"]).stem.lower())]
    if named:                                    # a file's name ("toplamlar.md", as the products' list names it)
        return named[0]
    low = key.lower()
    for s in sections:
        if s["title"].lower() == low:
            return s
    hit = [s for s in sections if low and (low in s["title"].lower() or s["title"].lower() in low)]
    if hit:
        return hit[0]
    ranked = best(sections, key, 1)
    return ranked[0][1] if ranked else None


def render(state: Dict[str, Any], task: str, max_chars: int, stamp: str, brand: str = "") -> Tuple[str, str]:
    """(text for the agent, "full" | "partial" | "empty") of the guide for one question; `brand`: the customer wrote to
    that brand, and the guide given is its own folder with the common files."""
    sections = state["sections"]
    problems = "".join(f"\nNot readable, so not part of the guide: {p['file']} ({p['problem']})." for p in state["problems"])
    if not sections:
        return ("The company's seller guide is empty: no rules, products or prices have been given yet. Answer only that "
                "the guide has not been given yet." + problems), "empty"
    head = (f"The company's seller guide as it is now (updated {stamp}; {len(sections)} sections in "
            f"{len(state['files'])} file(s)). It is your only source: rules, products, prices, conditions and words. "
            f"What it does not cover, you do not answer." + problems)
    if brand and any(s["brand"] for s in sections):
        head += (f"\nThis customer wrote to {brand}: the guide here is the general rules and {brand}'s own products. "
                 f"Answer as {brand}'s seller and offer only {brand}'s products; the company's other brands are not in "
                 f"it.")
    elif brand:
        head += (f"\nThis customer wrote to {brand}, whose product files are not in the guide yet: answer as {brand}'s "
                 f"seller from the general rules, and hand a question about a product to a manager; never offer the "
                 f"company's other brands instead.")
    if state["chars"] <= max_chars:
        body = "\n\n".join(f"=== Section {s['id']}: {s['title']} ({s['file']})\n{shown(s['text'])}" for s in sections)
        return f"{head}\n\n{body}", "full"
    chosen: List[Dict[str, Any]] = [s for s in sections if s["first_file"]]
    used = sum(len(s["text"]) for s in chosen)
    for _, s in best(sections, task, len(sections)):
        if s not in chosen and used + len(s["text"]) <= max_chars:
            chosen.append(s)
            used += len(s["text"])
    chosen.sort(key=lambda s: int(s["id"]))
    body = "\n\n".join(f"=== Section {s['id']}: {s['title']} ({s['file']})\n{shown(s['text'])[:max_chars]}" for s in chosen)
    rest = [s for s in sections if s not in chosen]
    return (f"{head}\nThe whole guide is longer than fits here. All its sections:\n{contents(sections)}\n"
            f"Below: the general rules and the sections closest to this question. Before answering, read any other "
            f"section that may apply with seller-guide:read (by its number), or find it with seller-guide:search."
            f"\n\n{body}" + (f"\n\n(Not shown here: sections {', '.join(s['id'] for s in rest)}.)" if rest else "")), "partial"


RAG_HOW = ("Below: the general rules and the list of products in full; a product's own section (its card: what it is "
           "for, whom it suits, how to use it, what is in it, its shades, a set's contents) only when it is among the "
           "closest to this question. Before you tell the customer anything a card says that is not below, read that "
           "card with seller-guide:read (its number, or the file name the list gives); never guess it from the list.")


def lists(sections: List[Dict[str, Any]]) -> set:
    """The files every question gets in `context: rag`: those outside the brand folders, and in each folder its list
    file(s) — the files whose name starts with 00 — or else its first file."""
    out = {s["file"] for s in sections if not s["brand"]}
    for folder in sorted({s["brand"] for s in sections if s["brand"]}):
        files = sorted({s["file"] for s in sections if s["brand"] == folder})
        firsts = [f for f in files if f.rsplit("/", 1)[-1].startswith("00")]
        out.update(firsts or files[:1])
    return out


def render_rag(state: Dict[str, Any], task: str, stamp: str, brand: str = "", top: int = RAG_TOP,
               budget: int = RAG_CHARS) -> Tuple[str, str]:
    """`context: rag`: the general rules and the products' list in full, every other section by its title, and the
    `top` sections closest to this question within `budget` characters (the rest by read/search)."""
    sections = state["sections"]
    if not sections:
        return render(state, task, 0, stamp, brand)
    head = render({**state, "chars": 0}, "", 10 ** 9, stamp, brand)[0].split("\n\n=== Section", 1)[0]
    always = lists(sections)
    fixed = [s for s in sections if s["file"] in always]
    cards = [s for s in sections if s["file"] not in always]
    picked: List[Dict[str, Any]] = []
    used = 0
    ranked = best(cards, task, len(cards))
    first = ranked[0][0] if ranked else 0
    floor = min(RAG_MIN, 45 * math.log(len(cards) + 1))    # a word weighs less among few sections
    for score, s in ranked:                                # only a real match: one rare word at least, and close to
        if len(picked) >= top or score < floor or score < first * 0.6:                      # the best one
            break
        size = len(shown(s["text"]))
        if used + size <= budget:
            picked.append(s)
            used += size
    block = lambda s: f"=== Section {s['id']}: {s['title']} ({s['file']})\n{shown(s['text'])}"  # noqa: E731
    body = "\n\n".join(block(s) for s in fixed)
    listed = {s["brand"] for s in fixed if s["brand"]}          # a folder whose list file names its cards already
    unlisted = [s for s in cards if s["brand"] not in listed]
    titles = "\n".join(f"  {s['id']}. {s['title']} ({s['file'].rsplit('/', 1)[-1]})" for s in unlisted)
    out = f"{head}\n{RAG_HOW}\n\n{body}"
    if unlisted:
        out += f"\n\nEvery other section (read one with seller-guide:read):\n{titles}"
    if picked:
        out += "\n\nThe sections closest to this question:\n\n" + "\n\n".join(block(s) for s in picked)
    return out, "rag"


def register(app):
    cfg = app.config

    def folder() -> Path:
        p = Path(str(cfg.get("path") or "seller-guide")).expanduser()
        return p if p.is_absolute() else app.company_dir / p

    guide = Guide(folder)

    def stamp(state: Dict[str, Any]) -> str:
        if not state["updated"]:
            return "never"
        try:
            from agentco.runtime.clock import local
            return local(state["updated"], (app.org.get("company") or {}).get("timezone")).strftime("%Y-%m-%d %H:%M")
        except Exception:  # noqa: BLE001 — a date to read, never a reason to fail the question
            return state["updated"].strftime("%Y-%m-%d %H:%M UTC")

    @app.context
    def seller_guide(agent, task):
        if not any(str(t).startswith(f"{app.id}:") for t in agent.get("tools") or []):
            return None                       # only the agents given this package's tools
        if str(agent.get("id") or "") not in (cfg.get("context_agents") or ["marketing.seller"]):
            return None                       # the copywriter, the targetologist…: facts read when needed, not every time
        brand = customer_brand()
        state, folder_ = for_brand(guide.current(), brand)
        if str(cfg.get("context") or "full").lower() == "rag":
            text, mode = render_rag(state, task, stamp(state), brand if folder_ else "",
                                    int(cfg.get("rag_top") or RAG_TOP), int(cfg.get("rag_chars") or RAG_CHARS))
        else:
            text, mode = render(state, task, int(cfg.get("max_chars") or 30000), stamp(state), brand if folder_ else "")
        if not brand and serving_customer() and any(s["brand"] for s in state["sections"]):
            text += UNKNOWN_BRAND                # a customer of no known brand: the brands are never listed to them
        app.log("guide", {"mode": mode, "sections": len(state["sections"]), "files": len(state["files"]),
                          **({"brand": folder_} if folder_ else {}), "problems": [p["file"] for p in state["problems"]]})
        return text

    def mine() -> Dict[str, Any]:
        """The guide as this question's customer sees it (their brand's folder), for the tools."""
        return for_brand(guide.current(), customer_brand())[0]

    @app.tool("sections")
    def list_sections():
        state = mine()
        rows = [{"id": s["id"], "title": s["title"], "file": s["file"], "chars": len(s["text"])} for s in state["sections"]]
        out: Dict[str, Any] = {"sections": rows, "updated": stamp(state),
                               "how": "read(section) gives one in full; search(query) finds passages in all of them"}
        if state["problems"]:
            out["not_readable"] = state["problems"]
        if not rows:
            out["note"] = "the guide is empty: nothing has been given yet"
        return out

    @app.tool("read")
    def read(section: str, part: int = 1):
        state = mine()
        s = find(state["sections"], section)
        if s is None:
            return {"error": f"no section '{section}'", "sections": [f"{x['id']}. {x['title']}" for x in state["sections"]][:40]}
        chunks = parts(shown(s["text"]))
        n = max(1, min(int(part or 1), len(chunks)))
        app.log("read", {"section": s["id"], "part": n})
        out = {"section": s["id"], "title": s["title"], "file": s["file"], "part": n, "parts": len(chunks),
               "text": chunks[n - 1]}
        if n < len(chunks):
            out["next"] = f"read(section='{s['id']}', part={n + 1})"
        return out

    @app.tool("search")
    def search(query: str, top_k: int = 3):
        state = mine()
        hits = best(state["sections"], query, max(1, min(int(top_k or 3), 8)))
        if hits:
            app.log("search", {"sections": [s["id"] for _, s in hits]})
        found = [{"section": s["id"], "title": s["title"], "file": s["file"], "text": shown(s["text"])[:PASSAGE_CHARS], "score": score}
                 for score, s in hits]
        return {"query": query, "passages": found} if found else {
            "query": query, "passages": [], "note": "nothing in the guide matches: it may not cover this"}
