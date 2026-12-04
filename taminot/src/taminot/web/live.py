"""Живая лента дашборда: что пишут в группе и чем агенты заняты сейчас.

Importers: src/taminot/web/server.py (GET /api/live).

Отдельно от state.collect нарочно. Ленту страница спрашивает раз в
три секунды, а collect читает базу и гоняет расчёт — секунды на
каждый вызов. Здесь только хвосты файлов.

Откуда что берётся. Своего журнала лента не заводит:

- реплики группы — журнал `.telegram-state/chat-otdel.jsonl`, его пишет
  `tg.zapisat` на каждом входящем (inbox.py) и каждой отправке
  (`tg.send`). Тот же, что агенты читают через `ask.sh chat`;
- чем занят агент — транскрипт его сессии `claude --bg` в
  `~/.claude/projects/<cwd>/<sessionId>.jsonl`. Читаем только хвост:
  транскрипт главного за день дорастает до мегабайт;
- жив ли — `claude agents --json`, как в state.team(). Вызов медленный,
  поэтому ответ держим AGENTS_TTL секунд.

Ничего не пишет и ничего не отправляет.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

PREFIX = "taminot-"
TAIL_BYTES = 200_000        # хвост транскрипта: последних ходов хватает с запасом
FEED_BYTES = 400_000        # хвост журнала группы; мало строк — читаем больше
FEED_BYTES_MAX = 8_000_000
FEED_LIMIT = 100
TEXT_MAX = 2000
AGENTS_TTL = 8.0

_lock = threading.Lock()
_agents_cache: Dict = {"at": 0.0, "rows": {}, "error": ""}
_tail_cache: Dict[str, Tuple[float, int, Dict]] = {}


def projects_dir() -> str:
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    return os.path.join(base, "projects")


def project_dir(cwd: str, projects: Optional[str] = None) -> str:
    """Папка транскриптов для cwd: Claude Code меняет всё, кроме букв и
    цифр, на дефис — `/Users/x/taminot-agent/agents/boshliq` →
    `-Users-x-taminot-agent-agents-boshliq`."""
    return os.path.join(projects or projects_dir(), re.sub(r"[^A-Za-z0-9]", "-", cwd))


# ── кто жив ──

def alive_agents(ttl: float = AGENTS_TTL) -> Tuple[Dict[str, Dict], str]:
    """Сессии отдела из `claude agents --json`: ключ агента -> строка.
    Второе значение — почему спросить не вышло (пусто — вышло)."""
    with _lock:
        if time.time() - _agents_cache["at"] < ttl:
            return _agents_cache["rows"], _agents_cache["error"]
        rows, err = {}, ""
        try:
            out = subprocess.run(["claude", "agents", "--json"],
                                 capture_output=True, text=True, timeout=20)
            for row in json.loads(out.stdout or "[]"):
                name = str(row.get("name") or "")
                if name.startswith(PREFIX):
                    rows[name[len(PREFIX):]] = row
        except FileNotFoundError:
            err = "claude нет в PATH — кто на смене, отсюда не видно"
        except Exception as exc:
            err = "не удалось спросить claude agents: " + str(exc)[:120]
        _agents_cache.update(at=time.time(), rows=rows, error=err)
        return rows, err


# ── хвост транскрипта ──

def _tail_lines(path: str, limit: int) -> List[str]:
    with open(path, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        size = fh.tell()
        fh.seek(max(0, size - limit))
        blob = fh.read()
    lines = blob.decode("utf-8", errors="replace").split("\n")
    if size > limit:
        lines = lines[1:]           # первая строка обрезана посередине
    return [l for l in lines if l.strip()]


def read_tail(path: str, limit: int = TAIL_BYTES) -> List[Dict]:
    out = []
    for l in _tail_lines(path, limit):
        try:
            out.append(json.loads(l))
        except ValueError:
            continue
    return out


def _ts(iso) -> float:
    if not iso:
        return 0.0
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _cut(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


ASK = re.compile(r"ask\.sh\s+([\w-]+)")


def describe(name: str, inp: Dict) -> Dict:
    """Вызов инструмента — человеческими словами.

    kind переводит страница (ru/uz), text — подробность как есть:
    описание команды, имя файла, кому пишет. Текст реплики в группу
    сюда не тащим: она появится в ленте сама, когда уйдёт.
    """
    inp = inp or {}
    if name == "Bash":
        cmd = str(inp.get("command") or "")
        m = ASK.search(cmd)
        if m and m.group(1) == "inbox":
            return {"kind": "inbox", "text": "", "cmd": "ask.sh inbox"}
        if "say.py" in cmd:
            return {"kind": "say", "text": "", "cmd": "say.py"}
        desc = _cut(str(inp.get("description") or ""), 160)
        short = "ask.sh " + m.group(1) if m else _cut(cmd, 120)
        return {"kind": "bash", "text": desc or short, "cmd": short}
    if name == "SendMessage":
        to = str(inp.get("to") or inp.get("recipient") or "")
        to = to[len(PREFIX):] if to.startswith(PREFIX) else to
        return {"kind": "send", "text": _cut(str(inp.get("summary") or ""), 160), "cmd": to}
    if name in ("Read", "Edit", "Write", "MultiEdit", "NotebookEdit"):
        f = os.path.basename(str(inp.get("file_path") or inp.get("notebook_path") or ""))
        return {"kind": "read" if name == "Read" else "edit", "text": f, "cmd": name}
    if name in ("Grep", "Glob"):
        return {"kind": "search", "text": _cut(str(inp.get("pattern") or ""), 80), "cmd": name}
    if name == "ListAgents":
        return {"kind": "agents", "text": "", "cmd": name}
    # чтение учёта заказчика: MCP billz и bitrix (у копии на OX — ox)
    if any(s in name for s in ("__billz__", "__bitrix__", "__ox__")):
        return {"kind": "ox", "text": name.rsplit("__", 1)[-1], "cmd": name}
    if name in ("Agent", "Task"):
        return {"kind": "tool", "text": _cut(str(inp.get("description") or ""), 160), "cmd": name}
    return {"kind": "tool", "text": "", "cmd": name}


def _bez_prefiksa(name: str) -> str:
    return name[len(PREFIX):] if name.startswith(PREFIX) else name


def parse_tail(rows: List[Dict]) -> Dict:
    """Что агент делает по хвосту транскрипта.

    mode:
      listening — висит на `ask.sh inbox`, слушает группу (для главного
                  это и есть «свободен»);
      tool      — выполняет инструмент: tool_use есть, tool_result ещё нет;
      thinking  — получил результат или сообщение и пишет ответ;
      idle      — закончил ход и ждёт, пока позовут.
    """
    pending: Dict[str, Dict] = {}
    last_tool = None
    last_text = None
    last_in = None
    last_at = 0.0
    last_kind = ""

    for r in rows:
        if r.get("isSidechain"):
            continue
        typ = r.get("type")
        ts = _ts(r.get("timestamp"))
        msg = r.get("message") or {}
        content = msg.get("content")
        if typ == "assistant" and isinstance(content, list):
            for b in content:
                bt = b.get("type")
                if bt == "tool_use":
                    d = describe(str(b.get("name") or ""), b.get("input") or {})
                    d["at"] = ts
                    pending[str(b.get("id") or len(pending))] = d
                    last_tool, last_kind = d, "tool"
                elif bt == "text" and (b.get("text") or "").strip():
                    last_text = {"text": _cut(b["text"], 300), "at": ts}
                    last_kind = "text"
                elif bt in ("thinking", "redacted_thinking"):
                    last_kind = "think"
            last_at = max(last_at, ts)
        elif typ == "user":
            if isinstance(content, list):
                for b in content:
                    if b.get("type") == "tool_result":
                        pending.pop(str(b.get("tool_use_id") or ""), None)
                        last_kind = "result"
                    elif b.get("type") == "text":
                        last_kind = "prompt"
            elif isinstance(content, str):
                last_kind = "prompt"
                # Сообщение коллеги, пришедшее, когда агент был свободен.
                if content.startswith("Another Claude session sent a message"):
                    m = re.search(r'from-name="([^"]*)"', content)
                    body = re.sub(r"<[^>]+>", " ", content.split("\n", 1)[-1])
                    last_in = {"from": _bez_prefiksa(m.group(1) if m else ""),
                               "text": _cut(body, 300), "at": ts}
            last_at = max(last_at, ts)
        elif typ == "attachment":
            # Сообщение коллеги, пришедшее посреди работы: ждёт в очереди.
            a = r.get("attachment") or {}
            if a.get("type") == "queued_command":
                origin = a.get("origin") or {}
                last_in = {"from": _bez_prefiksa(str(origin.get("name") or "")),
                           "text": _cut(str(origin.get("body") or a.get("prompt") or ""), 300),
                           "at": ts}
                last_at = max(last_at, ts)

    cur = list(pending.values())[-1] if pending else None
    if cur and cur["kind"] == "inbox":
        mode, busy = "listening", False
    elif cur:
        mode, busy = "tool", True
    elif last_kind in ("result", "prompt", "think"):
        mode, busy = "thinking", True
    else:
        mode, busy = "idle", False
    return {"mode": mode, "busy": busy, "doing": cur, "last_tool": last_tool,
            "last_text": last_text, "last_in": last_in, "last_at": last_at}


def transcript_for(key: str, row: Optional[Dict], root: str,
                   projects: Optional[str] = None) -> Optional[str]:
    """Транскрипт сессии агента. Живая — точно по sessionId из
    `claude agents`; нет её — самый свежий в папке агента: последнее,
    что он делал, полезно и про погасшего."""
    if row and row.get("sessionId") and row.get("cwd"):
        p = os.path.join(project_dir(row["cwd"], projects), row["sessionId"] + ".jsonl")
        if os.path.isfile(p):
            return p
    d = project_dir(os.path.join(root, "agents", key), projects)
    try:
        files = [os.path.join(d, f) for f in os.listdir(d) if f.endswith(".jsonl")]
    except OSError:
        return None
    return max(files, key=os.path.getmtime) if files else None


def agent_status(path: Optional[str]) -> Dict:
    """parse_tail по файлу, с кэшем по (mtime, размер): файл не менялся —
    ответ тот же, и разбирать 200 КБ JSON каждые три секунды незачем."""
    if not path:
        return parse_tail([])
    try:
        st = os.stat(path)
    except OSError:
        return parse_tail([])
    hit = _tail_cache.get(path)
    if hit and hit[0] == st.st_mtime and hit[1] == st.st_size:
        return hit[2]
    res = parse_tail(read_tail(path))
    _tail_cache[path] = (st.st_mtime, st.st_size, res)
    return res


# ── лента группы ──

def _nashi() -> Dict[str, object]:
    """Ключи наших ботов -> агент. Ушедшие — тоже наши, но без карточки."""
    from ..agents import BOSHLIQ, RETIRED, ROSTER
    out: Dict[str, object] = {a.key: a for a in list(ROSTER) + [BOSHLIQ]}
    for k in RETIRED:
        out.setdefault(k, None)
    return out


def _row_ts(r: Dict) -> float:
    if r.get("ts"):
        try:
            return float(r["ts"])
        except (TypeError, ValueError):
            pass
    try:
        return time.mktime(time.strptime(str(r.get("at") or ""), "%Y-%m-%d %H:%M"))
    except ValueError:
        return 0.0


def read_feed(path: str, chat_id=None, limit: int = FEED_LIMIT) -> List[Dict]:
    """Последние реплики группы, старые сверху, в форме для страницы.

    Строки, записанные до появления полей ленты (без `dir`), тоже
    понимаем: наш бот подписан ключом агента или «otdel», человек —
    именем.
    """
    if not os.path.isfile(path):
        return []
    nashi = _nashi()
    # Реплики агентов бывают по паре тысяч знаков кириллицей: в 400 КБ
    # тогда влезает меньше сотни. Окно растёт, пока строк не хватит.
    size, okno = os.path.getsize(path), FEED_BYTES
    while True:
        rows = []
        for l in _tail_lines(path, okno):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if not isinstance(r, dict):
                continue
            if chat_id and r.get("chat") not in (None, int(chat_id)):
                continue
            rows.append(r)
        if len(rows) >= limit or okno >= size or okno >= FEED_BYTES_MAX:
            break
        okno *= 2
    out = []
    for i, r in enumerate(rows[-limit:]):
        kto = str(r.get("kto") or "")
        d = r.get("dir") or ("out" if kto in nashi or kto == "otdel" else "in")
        ts = _row_ts(r)
        a = nashi.get(kto) if d == "out" else None
        to = r.get("to") or []
        out.append({
            # mid повторяется у разных чатов и пуст у старых строк — добавляем время и номер
            "id": "{}-{}-{}".format(r.get("mid") or "", int(ts * 1000), i),
            "ts": ts,
            "hm": (time.strftime("%H:%M:%S", time.localtime(ts)) if r.get("ts")
                   else str(r.get("at") or "")[11:16]),
            "dir": d,
            "kto": kto,
            "agent": kto if d == "out" else "",
            "emoji": getattr(a, "emoji", "") if a else ("📋" if kto == "otdel" else ""),
            "name_uz": getattr(a, "name_uz", "") if a else "",
            "name_ru": getattr(a, "name_ru", "") if a else "",
            "from_id": r.get("from_id"),
            "allowed": r.get("allowed", True) is not False,
            "to": to if isinstance(to, list) else [to],
            "voice": bool(r.get("voice")),
            "text": (r.get("text") or "")[:TEXT_MAX],
        })
    return out


def last_said(path: str, chat_id=None, keys=()) -> Dict[str, Dict]:
    """Последняя реплика каждого агента в группе: {ключ: {text, at}}.

    «Последний ответ» на карточке агента — то, что видели люди в группе.
    Текст из транскрипта сессии для этого не годится: там служебное
    («Прочитал CLAUDE.md, я на смене…» с разметкой), которое в группу
    не уходило (24.10). Не писал в группу — ключа нет, карточка молчит.
    """
    if not os.path.isfile(path):
        return {}
    want = set(keys)
    size, okno = os.path.getsize(path), FEED_BYTES
    while True:
        out: Dict[str, Dict] = {}
        for l in _tail_lines(path, okno):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if not isinstance(r, dict):
                continue
            if chat_id and r.get("chat") not in (None, int(chat_id)):
                continue
            kto = str(r.get("kto") or "")
            if kto not in want or (r.get("dir") or "out") != "out":
                continue
            text = re.sub(r"\*\*|__|`", "", str(r.get("text") or ""))
            if text.strip():
                out[kto] = {"text": _cut(text, 300), "at": _row_ts(r)}
        if want <= set(out) or okno >= size or okno >= FEED_BYTES_MAX:
            return out
        okno *= 2


# ── всё вместе ──

def collect_live(root: str, client: str = "citypharm",
                 projects: Optional[str] = None) -> Dict:
    from ..agents import BOSHLIQ, ROSTER, tg

    chat_id = None
    try:
        from .state import settings
        chat_id = (settings(client).get("majlis") or {}).get("chat_id") or None
    except Exception:
        pass

    feed_path = os.path.join(root, ".telegram-state", os.path.basename(tg.CHAT_LOG))
    feed = read_feed(feed_path, chat_id)
    otdel = [BOSHLIQ] + list(ROSTER)
    said = last_said(feed_path, chat_id, [a.key for a in otdel])

    alive, err = alive_agents()
    agents = []
    for a in otdel:
        row = alive.get(a.key)
        live = bool(row)
        st = agent_status(transcript_for(a.key, row, root, projects))
        agents.append({
            "key": a.key, "emoji": a.emoji, "name_uz": a.name_uz, "name_ru": a.name_ru,
            "live": live,
            "state": (row or {}).get("state") or (row or {}).get("status") or "",
            "mode": st["mode"] if live else "off",
            "busy": bool(st["busy"]) and live,
            "doing": st["doing"], "doing_at": (st["doing"] or {}).get("at") or 0,
            "last_tool": st["last_tool"],
            "last_text": said.get(a.key), "last_in": st["last_in"],
            "last_at": st["last_at"],
        })
    return {"now": time.time(), "group": bool(chat_id), "feed": feed,
            "agents": agents, "error": err}
