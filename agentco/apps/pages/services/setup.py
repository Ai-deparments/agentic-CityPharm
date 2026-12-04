"""The setup page (`agentco setup --web`, and the Setup page of `agentco ui`): installing a company by clicking.

The terminal wizard (setup_wizard.py) asks everything through a Console. Here a WebConsole asks it on the page: each
question becomes a form (a text box, a hidden box for a key, Yes / No, a list of choices, switches for departments),
the wizard waits in its own thread until the page answers, and every line it says is streamed to the page. So the
browser runs the very same steps as the terminal — checking the Claude key, linking the owner in Telegram, creating
the database, the first question, starting, auto-start — with one implementation of each.

Around the wizard the page gets what a person installing needs without a terminal: the company's zip from the office,
the license file, documents, start / stop / restart, the full check (doctor), backups and the log.

Nothing here is reachable from another machine: the server (config/server.py) listens on 127.0.0.1 and wants the one-time
key; from the installer's own computer the page is opened through an SSH tunnel. Secrets typed on the page go into the
company's .env and are never sent back, nor kept in the record of a step.
"""

from __future__ import annotations

import io
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, List, Optional, Tuple

from agentco import service
from agentco.catalog import DEFAULT_MARKETPLACE, load_catalog
from agentco.envfile import read_env
from agentco.files import DOCUMENT_TYPES, TEXT_TYPES
from agentco.setup_text import MESSAGES, TEXT, capability, text
from agentco.setup_wizard import TOTAL, Console, Deps, Wizard, menu_action

IDLE_SECONDS = 30 * 60         # a question nobody answers for this long closes the step: its thread must not wait forever
ACTIONS = {"key": 1, "company": 2, "org": 3, "telegram": 4, "fronts": 4, "webpublic": 4, "connect": 5, "start": 6}
COMPANY_ZIP_MB = 64            # the company's zip from the office (settings, license, documents)
UNPACKED_MB = 512
MAX_FILES = 20000
LICENSE_KB = 256
DOC_MB = 20
DOC_TYPES = DOCUMENT_TYPES                                  # what the knowledge package reads (agentco/files.py)
SKIPPED = {"run", "logs", "build", "backups", ".git", "__MACOSX"}    # state of another machine, never part of a company
JUNK = {".DS_Store", "Thumbs.db", "desktop.ini"}
FOLDER_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}")


LAW_FOLDER = "law"           # knowledge/law/: codes and laws saved from lex.uz, read by the legal tools (lexuz)

class SetupError(Exception):
    """Something the page asked for cannot be done: `message` is a sentence for the person, `status` the HTTP code."""

    def __init__(self, message: str, status: int = 400, detail: str = ""):
        super().__init__(message)
        self.status, self.detail = status, detail


class Stopped(KeyboardInterrupt):
    """The step was stopped on the page, or nobody answered for IDLE_SECONDS: the wizard stops as it does on Ctrl+C
    (it saves progress as it goes, so running the step again continues)."""


def _short(exc: BaseException) -> str:
    return (str(exc).splitlines() or [type(exc).__name__])[0][:300]


def page_text(key: str, lang: str, **kw) -> str:
    """TEXT[key], in the page's own wording where the terminal's names a command or a key to press (key + ".web")."""
    web = key + ".web"
    return text(web if web in TEXT else key, lang, **kw)


# ------------------------------------------------------------------ one step on the page

class Session:
    """One wizard step run for the page, in its own thread: everything it said (kept, so a reloaded page catches up)
    and the question it is waiting on."""

    def __init__(self, action: str, lang: str, idle: float = IDLE_SECONDS):
        self.id = secrets.token_hex(8)
        self.action, self.lang, self.idle = action, lang, idle
        self.events: List[Dict[str, Any]] = []
        self.cond = threading.Condition()            # an RLock inside: emit() may run while prompt() holds it
        self.state = "running"                       # → done | stopped | failed
        self.cancelled = False
        self.pending: Optional[Dict[str, Any]] = None
        self._answer: Any = None
        self._answered = False

    def emit(self, kind: str, **payload: Any) -> int:
        with self.cond:
            n = len(self.events) + 1
            self.events.append({"n": n, "kind": kind, **payload})
            self.cond.notify_all()
            return n

    def prompt(self, kind: str, **payload: Any) -> Any:
        """Show a question and wait for the page's answer (Stopped when the step is stopped or forgotten)."""
        with self.cond:
            if self.cancelled:
                raise Stopped()
            n = self.emit(kind, **payload)
            self.pending, self._answered = {"n": n, "kind": kind}, False
            deadline = time.monotonic() + self.idle
            while not self._answered and not self.cancelled:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self.cond.wait(min(left, 30))
            self.pending = None
            if not self._answered:
                raise Stopped()
            return self._answer

    def answer(self, n: int, value: Any) -> bool:
        """The page's answer to question `n`; False when that is not the question being asked (answered already, or
        an old page)."""
        with self.cond:
            if self.state != "running" or self.cancelled or not self.pending or self.pending["n"] != n or self._answered:
                return False
            kind = self.pending["kind"]
            value = _clean(kind, value)
            self._answer, self._answered = value, True
            self.pending = None                                  # answered: nobody may see it as open any more
            shown = None if kind == "secret" else value          # a key or token never goes back to the page
            self.emit("answer", to=n, value=shown, secret=kind == "secret", empty=value in ("", None))
            return True

    def cancel(self) -> None:
        with self.cond:
            self.cancelled = True
            self.cond.notify_all()

    def finish(self, state: str, error: str = "") -> None:
        with self.cond:
            self.state, self.pending = state, None
            self.emit("end", state=state, error=error)

    def wait(self, since: int, timeout: float) -> Tuple[List[Dict[str, Any]], bool]:
        """Events after `since` (waiting up to `timeout` for one), and whether the step has ended."""
        with self.cond:
            if len(self.events) <= since and self.state == "running":
                self.cond.wait(timeout)
            return self.events[since:], self.state != "running"

    def info(self) -> Dict[str, Any]:
        with self.cond:
            return {"id": self.id, "action": self.action, "state": self.state, "events": len(self.events),
                    "pending": self.pending["n"] if self.pending else None}


def _clean(kind: str, value: Any) -> Any:
    if kind == "yes":
        return value is True or str(value).strip().lower() in ("true", "yes", "1", "ha")
    if kind == "choose":
        try:
            return int(value)
        except (TypeError, ValueError):
            return -1                                           # asked again by choose()
    return str(value if value is not None else "")[:4000]


class WebConsole(Console):
    """The wizard's Console on the page: the same calls, as events and forms instead of terminal lines."""

    web = True

    def __init__(self, session: Session):
        super().__init__(session.lang, inp=_no_terminal, secret=_no_terminal, out=self._out_line, color=False)
        self.session = session

    def t(self, key: str, **kw) -> str:
        return page_text(key, self.lang, **kw)

    def _emit(self, kind: str, **payload: Any) -> None:
        if self.session.cancelled:                  # stopped on the page: stop at the next thing the wizard says
            raise Stopped()
        self.session.emit(kind, **payload)

    def _out_line(self, s: str) -> None:
        self._emit("line", text=str(s))

    def line(self, s: str = "") -> None:
        if s.strip():
            self._emit("line", text=s)

    def say(self, key: str, **kw) -> None:
        self._emit("line", text=self.t(key, **kw))

    def good(self, s: str) -> None:
        self._emit("good", text=s)

    def warn(self, s: str) -> None:
        self._emit("warn", text=s)

    def bad(self, s: str) -> None:
        self._emit("bad", text=s)

    def hint(self, s: str) -> None:
        self._emit("hint", text=s)

    def title(self) -> None:
        pass

    def step(self, n: Optional[int], key: str) -> None:
        self._emit("step", text=self.t(key), step=n, total=TOTAL if n else None)    # "n" is the event's own number

    def dept_list(self, rows: List[Dict[str, Any]], total: str, edit: bool = True) -> None:
        if edit:                                    # the page's switches answer the `org.edit` that comes next
            self._emit("departments", label=self.t("org.list"), rows=rows, total=total)
            return
        self.say("org.list")                        # the setup only shows them: lines on the page
        for r in rows:
            (self.good if r["on"] else self.hint)(f"{r['name']} · {r['tail']}")
        self.good(total)

    def qr(self, url: str, key: str) -> None:
        from agentco.qr import QRError, rows
        try:
            self._emit("qr", url=url, label=self.t(key), rows=rows(url))     # the page draws it from these
        except QRError:                                  # too long for a code: the link above is enough
            pass

    def ask(self, key: str, default: str = "", required: bool = False, **kw) -> str:
        while True:
            answer = str(self.session.prompt("ask", key=key, label=self.t(key, **kw), default=default,
                                             required=required)).strip()
            if answer:
                return answer
            if default or not required:
                return default
            self.warn(self.t("required"))

    def yes(self, key: str, default: bool = True, **kw) -> bool:
        return bool(self.session.prompt("yes", key=key, label=self.t(key, **kw), default=default))

    def secret(self, key: str, **kw) -> str:
        return str(self.session.prompt("secret", key=key, label=self.t(key, **kw))).strip()

    def choose(self, key: Optional[str], options: List[str], default: int = 1, zero: Optional[str] = None, **kw) -> int:
        lo = 0 if zero else 1
        while True:
            pick = self.session.prompt("choose", key=key or "", label=self.t(key, **kw) if key else "",
                                       options=list(options), default=default, zero=zero)
            if isinstance(pick, int) and lo <= pick <= len(options):
                return pick


def _no_terminal(prompt: str) -> str:
    raise RuntimeError("the setup page has no terminal")    # every question goes through WebConsole's own methods


def web_deps(c: WebConsole) -> Deps:
    """The real outside world, with the first question's progress shown on the page instead of in the terminal."""
    deps = Deps()
    deps.smoke_test = lambda folder, lang: _smoke(folder, lang, c)
    return deps


def _smoke(folder: Path, lang: str, c: WebConsole) -> Tuple[str, float]:
    names: Dict[str, str] = {}

    def progress(kind: str, **e: Any) -> None:
        if kind == "ready":
            names.update({aid: a.get("persona") or a.get("name") or aid
                          for aid, a in ((e.get("org") or {}).get("agents") or {}).items()})
        elif kind == "turn_start":
            c.hint(c.t("web.test_working", who=names.get(e.get("agent"), e.get("agent"))))
        elif kind == "tool_call" and e.get("name") not in ("delegate", "report"):
            c.hint(c.t("web.test_tool", who=names.get(e.get("agent"), e.get("agent")),
                       tool=str(e.get("name") or "").replace("__", ": ")))

    answer, cost, _ = service.ask_company(folder, MESSAGES["smoke"].get(lang, MESSAGES["smoke"]["en"]),
                                          context="Setup test", progress=progress)
    return answer, cost


# ------------------------------------------------------------------ the page's controller

class Setup:
    """What the setup page can see and do on this machine, for the one company it holds."""

    def __init__(self, company_dir: Optional[Path] = None, deps_factory: Optional[Callable[[WebConsole], Deps]] = None,
                 marketplace: Path = DEFAULT_MARKETPLACE, home: Optional[Path] = None):
        self.company_dir = Path(company_dir).expanduser().resolve() if company_dir else None
        self.deps_factory = deps_factory or web_deps
        self.marketplace = Path(marketplace)
        self.home = Path(home) if home else Path.home() / "agentco"     # where an uploaded company goes
        self.session: Optional[Session] = None
        self.lock = threading.Lock()

    # -------------------------------------------------------------- which company
    def current(self) -> Optional[Path]:
        d = self.company_dir
        if d is None:
            return None
        from agentco import companydata
        try:
            d = companydata.resolve(d)               # two servers: the copy in memory of the company's data
        except Exception:  # noqa: BLE001 — its database out of reach: no company to show yet
            return None
        return d if (d / "company.yaml").exists() else None

    def _need(self, lang: str) -> Path:
        folder = self.current()
        if folder is None:
            raise SetupError(text("web.no_company", lang), 409)
        return folder

    def _idle(self, lang: str) -> None:
        """Changes from the dashboard wait while a wizard step is open (it may be starting or stopping the company)."""
        if self.session is not None and self.session.state == "running":
            raise SetupError(text("web.busy", lang), 409)

    # -------------------------------------------------------------- what the dashboard shows
    def overview(self, lang: str) -> Dict[str, Any]:
        from agentco import licensing
        out: Dict[str, Any] = {"company": None, "session": self.session.info() if self.session else None,
                               "home": str(self.target_hint()), "lang": service.ui_lang(),
                               "server": {"platform": sys.platform, "root": hasattr(os, "geteuid") and os.geteuid() == 0}}
        folder = self.current()
        if folder is None:
            return out
        try:
            st = service.status(folder)
            org = json.loads(service.ensure_build(folder).read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 — a company.yaml with mistakes: the page says so and offers the fix
            out["company"] = {"folder": str(folder), "error": _short(exc)}
            return out
        env = read_env(folder / ".env")
        llm = org["llm"]
        connectors = []
        for cap, conn in sorted((org.get("connectors") or {}).items()):
            connectors.append({"capability": cap, "label": capability(cap, lang), "name": conn.get("name") or conn.get("connector"),
                               "mode": conn.get("mode"), "missing": [v for v in conn.get("env") or [] if not env.get(v)]})
        out["company"] = {
            "name": st["name"], "id": org["company"]["id"], "folder": st["folder"], "running": st["running"], "how": st["how"],
            "described": bool(str(org["company"].get("description") or "").strip()),
            "autostart": service.service_info(folder) is not None, "licensing": licensing.enforced(), "license": st["license"],
            "provider": llm.get("provider", "anthropic"), "key": bool(env.get(llm.get("api_key_env") or "ANTHROPIC_API_KEY")),
            "telegram": st["telegram"], "owner": st["owner"], "groups": st["groups"], "db": st["db"],
            "spent": st["spent"], "budget": st["budget"], "approvals": st["approvals"], "departments": st["departments"],
            "agents": st["agents"], "fronts": st["fronts"], "connectors": connectors, "backup": st["backup"],
            "people": [{"name": p.get("name"), "role": p.get("role") or "", "owner": bool(p.get("owner")),
                        "linked": bool(p.get("telegram_id"))} for p in org.get("people") or []],
            "teams": [{"id": d, "name": v.get("name") or d} for d, v in org["departments"].items()]
                     + [{"id": LAW_FOLDER, "name": text("kn.law", lang)}],
            "documents": self._documents(folder), "web": self._web(folder)}
        return out

    @staticmethod
    def _web(folder: Path) -> Dict[str, Any]:
        """The web pages: whether anyone can sign in yet, whether they run always (the auto-start's web unit), where."""
        web = service.web_settings(folder)
        accounts = False
        try:
            store = service.company_store(folder, migrate=False)
            try:
                from agentco.apps.accounts.models import WebUser
                with store.using():
                    accounts = store.manager(WebUser).exists()
            finally:
                store.close()
        except Exception:  # noqa: BLE001 — no database yet, or before its first start: no accounts
            accounts = False
        info = service.service_info(folder) or {}
        return {"accounts": accounts, "always_on": bool(info.get("web")), "port": web["port"], "public_url": web["public_url"]}

    def doctor(self, lang: str) -> List[Dict[str, Any]]:
        folder = self._need(lang)
        items = []
        for code, ok, fix, params in service.doctor(folder):
            items.append({"ok": ok, "text": page_text(code, lang, **params),
                          "fix": page_text(fix, lang, **params) if fix in TEXT else ""})
        return items

    def logs(self, lines: int, lang: str) -> Dict[str, Any]:
        folder = self._need(lang)
        return {"text": service._tail(service._log_file(folder), max(1, min(lines, 2000)))}

    # -------------------------------------------------------------- start, stop, restart
    def service_action(self, action: str, lang: str) -> Dict[str, Any]:
        folder = self._need(lang)
        self._idle(lang)
        try:
            if action == "start":
                st = service.start(folder)
                return {"message": text("run.already", lang, pid=st["pid"]) if st.get("already") else
                        text("run.started", lang, pid=st.get("pid") or st.get("via"), log=st.get("log", ""))}
            if action == "stop":
                return {"message": text("web.stopped" if service.stop(folder) else "web.not_running", lang)}
            if action == "restart":
                service.restart(folder)
                return {"message": text("web.restarted", lang)}
        except service.ServiceError as exc:
            raise SetupError(service_error(exc, lang), 409, exc.log_tail) from None
        raise SetupError(f"unknown action: {action}", 400)

    # -------------------------------------------------------------- the license
    def install_license(self, data: bytes, lang: str) -> Dict[str, Any]:
        from agentco import licensing as L
        from agentco.resolver import load_company
        folder = self._need(lang)
        self._idle(lang)
        if not L.enforced():
            raise SetupError(text("lic.off", lang, keys=L.keys_file()), 400)
        if len(data) > LICENSE_KB * 1024:
            raise SetupError(text("lic.invalid", lang, why=text("lic.e.format", lang)), 400)
        tmp = folder / ".license-upload.json"
        tmp.write_bytes(data)
        try:
            lic = L.read(tmp, load_company(folder / "company.yaml").company.id)
        except L.LicenseError as exc:
            tmp.unlink(missing_ok=True)
            raise SetupError(text("lic.invalid", lang, why=text("lic.e." + exc.code, lang)), 400) from None
        os.replace(tmp, folder / L.FILE)
        running = service.is_running(folder)[0]
        message = text("lic.installed", lang, id=lic.id, customer=lic.customer, until=lic.valid_until)
        return {"message": message + (" " + text("web.lic_restart", lang) if running else ""), "restart": running}

    # -------------------------------------------------------------- the company's zip from the office
    def target_hint(self) -> Path:
        d = self.company_dir
        return d if d is not None and not (d / "company.yaml").exists() else self.home

    def install_company(self, data: bytes, lang: str) -> Dict[str, Any]:
        """Unpack the company folder prepared in the office (zip of client-<id>/) and make it this page's company."""
        from agentco.resolver import load_company
        with self.lock:
            here = self.current()
            if here is not None:
                raise SetupError(text("web.have_company", lang, name=_name_of(here), path=here), 409)
            self._idle(lang)
            if len(data) > COMPANY_ZIP_MB * 2 ** 20:
                raise SetupError(text("web.too_big", lang, mb=COMPANY_ZIP_MB), 413)
            try:
                zf = zipfile.ZipFile(io.BytesIO(data))
            except zipfile.BadZipFile:
                raise SetupError(text("web.zip_bad", lang), 400) from None
            with zf:
                root, members = _company_members(zf, lang)
                parent = self.company_dir.parent if self.company_dir else self.home    # no company here yet (checked above)
                parent.mkdir(parents=True, exist_ok=True)
                tmp = Path(tempfile.mkdtemp(prefix=".upload-", dir=str(parent)))   # same disk: the move is a rename
                try:
                    _extract(zf, root, members, tmp, lang)
                    try:
                        cfg = load_company(tmp / "company.yaml")
                    except Exception as exc:  # noqa: BLE001 — YAML or schema mistakes, said in one line
                        raise SetupError(text("web.company_bad", lang, err=_short(exc)), 400) from None
                    target = self._target(root, cfg.company.id)
                    if target.exists():
                        if any(target.iterdir()):
                            raise SetupError(text("web.folder_taken", lang, path=target), 409)
                        target.rmdir()
                    os.replace(tmp, target)
                finally:
                    shutil.rmtree(tmp, ignore_errors=True)
        self.company_dir = target
        service.remember(target)
        return {"message": text("web.installed", lang, name=cfg.company.name, path=target), "folder": str(target)}

    def _target(self, root: str, company_id: str) -> Path:
        if self.company_dir is not None and self.current() is None:     # --company named the folder it goes into
            return self.company_dir
        name = PurePosixPath(root).name if root else ""
        return self.home / (name if FOLDER_NAME.fullmatch(name) else f"client-{company_id}")

    # -------------------------------------------------------------- documents
    def _documents(self, folder: Path) -> List[Dict[str, Any]]:
        kdir = folder / "knowledge"
        if not kdir.exists():
            return []
        return [{"path": p.relative_to(kdir).as_posix(), "size": p.stat().st_size} for p in sorted(kdir.rglob("*"))
                if p.is_file() and p.suffix.lower() in DOC_TYPES and p.name.lower() != "readme.md"]

    def add_document(self, name: str, dept: str, data: bytes, lang: str) -> Dict[str, Any]:
        """A document for everyone (dept ""), or for one department only (knowledge/<dept>/: only its agents and
        leadership read it). Saved as UTF-8: an Excel CSV in Windows-1251 would otherwise lose its Cyrillic."""
        folder = self._need(lang)
        name = (name or "").strip()
        if not name or name in (".", "..") or name.startswith(".") or "/" in name or "\\" in name or "\0" in name:
            raise SetupError(text("web.kn_name", lang, name=name), 400)
        if Path(name).suffix.lower() not in DOC_TYPES:
            raise SetupError(text("web.kn_type", lang), 400)
        if len(data) > DOC_MB * 2 ** 20:
            raise SetupError(text("web.too_big", lang, mb=DOC_MB), 413)
        if dept and dept != LAW_FOLDER:                   # knowledge/law/: the law texts the legal tools read (lexuz)
            org = json.loads(service.ensure_build(folder).read_text(encoding="utf-8"))
            if dept not in org["departments"]:
                raise SetupError(text("web.kn_dept", lang, dept=dept), 400)
        target = folder / "knowledge" / dept if dept else folder / "knowledge"
        target.mkdir(parents=True, exist_ok=True)
        tmp = target / f".{name}.upload"
        tmp.write_bytes(_utf8(data) if Path(name).suffix.lower() in TEXT_TYPES else data)   # Office files as they are
        os.replace(tmp, target / name)
        return {"message": text("web.kn_saved", lang, name=(f"{dept}/" if dept else "") + name), "documents": self._documents(folder)}

    def delete_document(self, rel: str, lang: str) -> Dict[str, Any]:
        folder = self._need(lang)
        kdir = (folder / "knowledge").resolve()
        target = (kdir / str(rel or "")).resolve()
        if kdir not in target.parents or not target.is_file() or target.suffix.lower() not in DOC_TYPES:
            raise SetupError(text("web.kn_name", lang, name=rel), 404)
        target.unlink()
        return {"message": text("web.kn_deleted", lang, name=rel), "documents": self._documents(folder)}

    # -------------------------------------------------------------- backups
    def backups(self, lang: str) -> Dict[str, Any]:
        from agentco import backup as B
        from agentco.resolver import load_company
        folder = self._need(lang)
        cfg = load_company(folder / "company.yaml")
        files = [{"name": f.name, "size": f.stat().st_size,
                  "at": time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime))}
                 for f in B.list_backups(folder, cfg)]                 # names and sizes: reading a manifest unpacks it all
        return {"files": files, "summary": B.summary(folder), "copy": bool(cfg.backup.copy_command),
                "folder": str(B.folder_of(folder, cfg)), "last": {k: v for k, v in B.last(folder).items() if k != "file"}}

    def backup_action(self, action: str, lang: str) -> Dict[str, Any]:
        from agentco import backup as B
        folder = self._need(lang)
        self._idle(lang)
        try:
            if action == "make":
                f = B.make(folder)
                return {"message": text("bk.done", lang, file=f.name, size=_size(f.stat().st_size),
                                        rows=B.last(folder).get("rows", 0), n=len(B.list_backups(folder)), folder=f.parent)}
            if action == "check":
                r = B.check(folder)
                name = Path(r["file"]).name
                if not r["restored"]:
                    return {"message": text("bk.check_listed", lang, file=name, tables=r["tables"], why=r.get("why", "")), "ok": True}
                if r["matches"]:
                    return {"message": text("bk.check_ok", lang, file=name, tables=len(r["rows"]), rows=sum(r["rows"].values())), "ok": True}
                diff = ", ".join(f"{k} {r['manifest']['rows'].get(k)}→{v}" for k, v in r["rows"].items()
                                 if r["manifest"]["rows"].get(k) != v)
                return {"message": text("bk.check_diff", lang, file=name, diff=diff), "ok": False}
        except B.BackupError as exc:
            raise SetupError(text("bk.e." + exc.code.split(".", 1)[1], lang, detail=str(exc)), 409) from None
        raise SetupError(f"unknown action: {action}", 400)

    # -------------------------------------------------------------- wizard steps
    def start(self, action: str, lang: str) -> Session:
        """Run one wizard step for the page: a new company ("new"), or one item of the menu of the company here."""
        if action != "new" and action not in ACTIONS:
            raise SetupError(f"unknown step: {action}", 400)
        with self.lock:
            self._idle(lang)
            here = self.current()
            if action == "new" and here is not None:
                raise SetupError(text("web.have_company", lang, name=_name_of(here), path=here), 409)
            if action != "new" and here is None:
                raise SetupError(text("web.no_company", lang), 409)
            session = Session(action, lang)
            self.session = session
        threading.Thread(target=self._work, args=(session, here), name=f"setup-{action}", daemon=True).start()
        return session

    def _work(self, session: Session, folder: Optional[Path]) -> None:
        c = WebConsole(session)
        try:
            deps = self.deps_factory(c)
            cat = load_catalog(self.marketplace)
            if session.action == "new":
                made = Wizard(c, deps, cat, self.company_dir).run_all()
                if made is not None and (Path(made) / "company.yaml").exists():
                    self.company_dir = Path(made).resolve()
            else:
                sub = {"telegram": 1, "fronts": None, "webpublic": 7}.get(session.action)
                menu_action(folder, c, deps, cat, ACTIONS[session.action], sub=sub)
            session.finish("done")
        except KeyboardInterrupt:                              # Stopped: on the page, or nobody answered
            session.finish("stopped")
        except Exception as exc:  # noqa: BLE001 — the page says what broke; the server keeps serving
            session.finish("failed", error=_short(exc))

    def find(self, session_id: str) -> Optional[Session]:
        s = self.session
        return s if s is not None and s.id == str(session_id or "") else None


# ------------------------------------------------------------------ helpers

def service_error(exc: service.ServiceError, lang: str) -> str:
    """Why start / stop / restart did not work, and the fix, in one or two sentences (as `agentco start` says it)."""
    if exc.code == "no_key":
        return text("run.no_key.web", lang)
    if exc.code in ("db.missing", "db.connect"):
        key = "dr." + exc.code.replace(".", "_")
        return f"{text(key, lang, detail=str(exc))} — {text(key + '.fix', lang)}"
    if exc.code in ("lic.missing", "lic.invalid"):
        return text(exc.code, lang, why=text("lic.e." + (str(exc) or "format"), lang))
    if exc.code.startswith("cc."):
        return text(exc.code, lang, detail="") + (f" — {text(exc.code + '.fix', lang)}" if exc.code + ".fix" in TEXT else "")
    return text("run.start_fail", lang, err=exc)


def _name_of(folder: Path) -> str:
    try:
        from agentco.resolver import load_company
        return load_company(folder / "company.yaml").company.name
    except Exception:  # noqa: BLE001
        return folder.name


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


def _utf8(data: bytes) -> bytes:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):              # Excel's "Unicode text"
        return data.decode("utf-16").encode("utf-8")
    try:
        data.decode("utf-8")
        return data
    except UnicodeDecodeError:
        return data.decode("cp1251", errors="replace").encode("utf-8")


def _company_members(zf: zipfile.ZipFile, lang: str) -> Tuple[str, List[Tuple[zipfile.ZipInfo, PurePosixPath]]]:
    """(the folder inside the zip that holds company.yaml — "" for the top —, its files and folders with their paths
    in it). Refuses the whole zip if any path could leave the folder it is unpacked into."""
    entries: List[Tuple[zipfile.ZipInfo, PurePosixPath]] = []
    total = files = 0
    for info in zf.infolist():
        name = info.filename.replace("\\", "/")
        path = PurePosixPath(name.rstrip("/"))
        if name.startswith("/") or ".." in path.parts or (path.parts and ":" in path.parts[0]):
            raise SetupError(text("web.zip_unsafe", lang, name=name), 400)
        if not path.parts or (info.external_attr >> 16) & 0o170000 == 0o120000:   # a symbolic link: never made
            continue
        if path.name in JUNK or "__MACOSX" in path.parts:
            continue
        if not info.is_dir():
            total, files = total + info.file_size, files + 1
        entries.append((info, path))
    if files > MAX_FILES or total > UNPACKED_MB * 2 ** 20:
        raise SetupError(text("web.zip_big", lang, mb=UNPACKED_MB), 413)
    roots = {str(p.parent) if str(p.parent) != "." else "" for i, p in entries
             if not i.is_dir() and p.name == "company.yaml" and len(p.parts) <= 2}
    if not roots:
        raise SetupError(text("web.zip_none", lang), 400)
    if len(roots) > 1:
        raise SetupError(text("web.zip_many", lang), 400)
    root = roots.pop()
    inside = []
    for info, path in entries:
        if root and path.parts[0] != root:
            continue
        rel = PurePosixPath(*path.parts[1:]) if root else path
        if not rel.parts or rel.parts[0] in SKIPPED:
            continue
        inside.append((info, rel))
    return root, inside


def _extract(zf: zipfile.ZipFile, root: str, members: List[Tuple[zipfile.ZipInfo, PurePosixPath]], into: Path, lang: str) -> None:
    base = into.resolve()
    written = 0
    for info, rel in members:
        target = (base / Path(*rel.parts)).resolve()
        if base not in target.parents:
            raise SetupError(text("web.zip_unsafe", lang, name=info.filename), 400)
        if info.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, open(target, "wb") as out:
            while True:
                chunk = src.read(1 << 20)
                if not chunk:
                    break
                written += len(chunk)
                if written > UNPACKED_MB * 2 ** 20:                # a zip that lies about its sizes
                    raise SetupError(text("web.zip_big", lang, mb=UNPACKED_MB), 413)
                out.write(chunk)
        if target.name == ".env":
            os.chmod(target, 0o600)
