"""Run one company's AI org on this machine: start, stop, status, logs, doctor, ask, and auto-start on boot.

A company folder (made by `agentco setup`, usually ~/agentco/client-<id>):
  company.yaml        what is installed (no secrets)
  .env                secrets: API keys, bot token (mode 600, never committed)
  knowledge/          the company's documents        packages/   its own packages
  build/<id>/         generated bundle — rebuilt automatically whenever company.yaml, its packages or the marketplace change
  logs/runtime.log    what it did          run/   pid file and heartbeat while running; service.json with auto-start
The company's data is in its own PostgreSQL database (DATABASE_URL in .env; agentco/database.py), not in this folder.

Without a service manager the runtime runs as a detached background process (survives closing the terminal).
With `agentco service install` it runs under systemd (Linux, as root) or launchd (macOS): restarted on crash and on boot.
"""

from __future__ import annotations

import json
import os
import plistlib
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from . import companydata
from .bundle import build_bundle
from .catalog import DEFAULT_MARKETPLACE, REPO_ROOT, load_catalog
from .envfile import read_env
from .resolver import load_company, resolve, resolve_company

READY = "Agent Company is running"          # the runtime prints this once it is up
STATE_DIR = REPO_ROOT / ".agentco"          # this checkout's pointer to its current company (git-ignored)
BIN = REPO_ROOT / "bin" / "agentco"


class ServiceError(RuntimeError):
    def __init__(self, message: str, code: str = "", log_tail: str = ""):
        super().__init__(message)
        self.code, self.log_tail = code, log_tail


# ------------------------------------------------------------------ which company

def remember(company_dir: Path) -> None:
    STATE_DIR.mkdir(exist_ok=True)
    (STATE_DIR / "current").write_text(str(companydata.home(Path(company_dir)).resolve()) + "\n", encoding="utf-8")


def remembered() -> Optional[Path]:
    f = STATE_DIR / "current"
    if f.exists():
        p = Path(f.read_text(encoding="utf-8").strip())
        if (p / "company.yaml").exists() or companydata.remote(p):     # two servers: only the way to its data here
            return p
    return None


def save_ui_lang(lang: str) -> None:
    STATE_DIR.mkdir(exist_ok=True)
    (STATE_DIR / "lang").write_text(lang, encoding="utf-8")


def ui_lang() -> str:
    env = os.environ.get("AGENTCO_LANG")
    if env in ("en", "uz"):
        return env
    f = STATE_DIR / "lang"
    return f.read_text(encoding="utf-8").strip() if f.exists() else "en"


def find_company(arg: Optional[str] = None) -> Optional[Path]:
    """--company (a folder or its company.yaml) > the current folder > the company this checkout set up last. A
    company whose data is in its database (two servers): the copy in memory (agentco/companydata.py)."""
    if arg:
        p = Path(arg).expanduser()
        return _live((p.parent if p.name == "company.yaml" else p).resolve())
    if Path("company.yaml").exists() or companydata.remote(Path.cwd()):
        return _live(Path.cwd().resolve())
    found = remembered()
    return _live(found) if found else None


def _live(folder: Path) -> Path:
    from .runtime.store import StoreError
    try:
        return companydata.resolve(folder)
    except (companydata.DataError, StoreError) as exc:
        raise ServiceError(str(exc), "data.unreachable") from None


def company_dir_or_fail(arg: Optional[str] = None) -> Path:
    d = find_company(arg)
    if d is None or not (d / "company.yaml").exists():
        raise ServiceError("no company", "no_company")
    return d


# ------------------------------------------------------------------ build and environment

def _newest_input(company_dir: Path, marketplace: Path) -> float:
    newest = (company_dir / "company.yaml").stat().st_mtime
    if (company_dir / "license.json").exists():          # a new license can switch departments on or off
        newest = max(newest, (company_dir / "license.json").stat().st_mtime)
    for root in (company_dir / "packages", marketplace):
        if root.exists():
            for dirpath, _, files in os.walk(root):
                for f in files:
                    newest = max(newest, os.path.getmtime(os.path.join(dirpath, f)))
    return newest


def ensure_build(company_dir: Path, marketplace: Path = DEFAULT_MARKETPLACE, force: bool = False) -> Path:
    """The company's org.json, rebuilt when anything it depends on changed."""
    company_dir = Path(company_dir)
    cfg = load_company(company_dir / "company.yaml")
    org_path = company_dir / "build" / cfg.company.id / "org.json"
    if not force and org_path.exists() and org_path.stat().st_mtime >= _newest_input(company_dir, Path(marketplace)):
        return org_path
    cat = load_catalog(Path(marketplace), company_dir=company_dir)
    plan = resolve_company(cat, cfg, company_dir)        # only what the license covers, when there is one to check
    if not plan.ok:
        raise ServiceError("company.yaml has errors:\n  " + "\n  ".join(plan.errors), "plan")
    build_bundle(plan, cat, company_dir / "build", company_dir)
    return org_path


def license_state(company_dir: Path) -> Dict[str, Any]:
    """The company's license: {} when this platform checks none, else licensing.License.summary() or
    {state: missing|invalid, code, error}."""
    from .licensing import for_company
    return for_company(Path(company_dir), load_company(Path(company_dir) / "company.yaml").company.id)[1]


def lic_why(info: Dict[str, Any], lang: str) -> str:
    """One line on a license that is not fine: ended, missing, or why it cannot be used."""
    from .setup_text import text
    if info.get("state") == "ended":
        return text("lic.st.ended", lang, until=info["valid_until"])
    if info.get("state") == "missing":
        return text("lic.st.missing", lang)
    return text("lic.st.invalid", lang, why=text("lic.e." + str(info.get("code") or "format"), lang))


def check_license(company_dir: Path) -> None:
    """A company without a usable license does not start (an ended one does: it tells people whom to contact)."""
    info = license_state(company_dir)
    if info.get("state") in ("missing", "invalid"):
        raise ServiceError(info.get("code", ""), "lic." + info["state"])


def runtime_env(company_dir: Path) -> Dict[str, str]:
    """This process's environment + the company's .env (the company's own key wins) + its folders and timezone."""
    env = dict(os.environ)
    env.update(read_env(company_dir / ".env"))
    env.update({"COMPANY_DIR": str(company_dir), "PYTHONUNBUFFERED": "1",
                "DJANGO_SETTINGS_MODULE": "agentco.config.settings"})   # the platform's settings, whoever starts it
    env.setdefault("AGENTCO_MCP_HOST", "127.0.0.1")     # the MCP endpoint can approve spending: local only unless asked
    env.setdefault("COMPANY_TIMEZONE", company_timezone(company_dir))   # "today" is the company's day (clock.py)
    return env


def company_timezone(company_dir: Path) -> str:
    try:
        cfg = yaml.safe_load((Path(company_dir) / "company.yaml").read_text(encoding="utf-8")) or {}
        return str((cfg.get("company") or {}).get("timezone") or "Asia/Tashkent")
    except (OSError, yaml.YAMLError, AttributeError):
        return "Asia/Tashkent"


def runtime_cmd(org_path: Path, port: int = 8100) -> List[str]:
    return [sys.executable, "-m", "agentco.runtime", "--org", str(org_path), "--port", str(port)]


def _org(company_dir: Path) -> Dict[str, Any]:
    return json.loads(ensure_build(company_dir).read_text(encoding="utf-8"))


# ------------------------------------------------------------------ background process

def _pid_file(company_dir: Path) -> Path:
    return company_dir / "run" / "agentco.pid"


def rotate_log(log: Path, max_bytes: int = 20 * 2 ** 20, keep: int = 3) -> None:
    """On start: a log over `max_bytes` becomes runtime.log.1 (… .{keep}, the oldest dropped)."""
    try:
        if not log.exists() or log.stat().st_size <= max_bytes:
            return
        for i in range(keep - 1, 0, -1):
            older = log.with_name(f"{log.name}.{i}")
            if older.exists():
                older.replace(log.with_name(f"{log.name}.{i + 1}"))
        log.replace(log.with_name(f"{log.name}.1"))
    except OSError:
        pass


def _log_file(company_dir: Path) -> Path:
    return company_dir / "logs" / "runtime.log"


def web_settings(company_dir: Path) -> Dict[str, Any]:
    """company.yaml `web:` (schema.Web): the port the web pages hold on this computer, and their HTTPS address."""
    try:
        cfg = yaml.safe_load((Path(company_dir) / "company.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        cfg = {}
    web = cfg.get("web") if isinstance(cfg.get("web"), dict) else {}
    return {"port": int(web.get("port") or 8200), "public_url": str(web.get("public_url") or "").strip().rstrip("/")}


def web_up(port: int, timeout: float = 2.0) -> bool:
    """Do the web pages answer on this computer (their sign-in page)?"""
    import urllib.error
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{int(port)}/login", timeout=timeout) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _looks_like_ours(pid: int) -> bool:
    """The process in the pid file is a company runtime, not another program that got the same pid. The whole command
    line counts: Linux `ps` cuts it at 80 columns when piped, which hid "agentco" behind a long install path."""
    cmdline = Path(f"/proc/{pid}/cmdline")
    try:
        if cmdline.exists():
            return "agentco" in cmdline.read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        out = subprocess.run(["ps", "-ww", "-p", str(pid), "-o", "command="], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return True                                   # cannot tell; trust the pid file
    return "agentco" in out


def running_pid(company_dir: Path) -> Optional[int]:
    f = _pid_file(company_dir)
    if not f.exists():
        return None
    try:
        pid = int(f.read_text().strip())
    except ValueError:
        pid = 0
    if pid and _alive(pid) and _looks_like_ours(pid):
        return pid
    f.unlink(missing_ok=True)
    return None


def _tail(path: Path, lines: int = 20, since: int = 0) -> str:
    if not path.exists():
        return ""
    with path.open("rb") as f:
        f.seek(since)
        data = f.read().decode("utf-8", errors="replace")
    return "\n".join(data.splitlines()[-lines:])


def _service_file(company_dir: Path) -> Path:
    """Auto-start's record, in the home folder: a copy in memory is gone after a restart, the units are not."""
    return companydata.home(Path(company_dir)) / "run" / "service.json"


def service_info(company_dir: Path) -> Optional[Dict[str, Any]]:
    f = _service_file(company_dir)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def start(company_dir: Path, announce: bool = False, wait: float = 20.0, cmd: Optional[List[str]] = None,
          port: int = 8100) -> Dict[str, Any]:
    company_dir = Path(company_dir).resolve()
    if cmd is None:
        check_license(company_dir)
    info = service_info(company_dir)
    if info and cmd is None:
        _service_ctl(info, "start")
        return {"running": True, "via": info["kind"]}
    pid = running_pid(company_dir)
    if pid:
        return {"running": True, "pid": pid, "already": True}
    org_path = ensure_build(company_dir)
    env = runtime_env(company_dir)
    org = json.loads(org_path.read_text(encoding="utf-8"))
    if cmd is None:
        _check_model_access(org, env)
        company_store(company_dir).close()            # no database, no start: say so now, not in the log
    if announce:
        env["AGENTCO_ANNOUNCE"] = "1"
    log = _log_file(company_dir)
    log.parent.mkdir(parents=True, exist_ok=True)
    _pid_file(company_dir).parent.mkdir(parents=True, exist_ok=True)
    rotate_log(log)
    offset = log.stat().st_size if log.exists() else 0
    with log.open("ab") as out:
        os.chmod(log, 0o600)                          # the log is the company's: errors name its systems and chats
        proc = subprocess.Popen(cmd or runtime_cmd(org_path, port), cwd=str(company_dir), env=env, stdout=out,
                                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    _pid_file(company_dir).write_text(str(proc.pid), encoding="utf-8")
    deadline = time.time() + wait
    while time.time() < deadline:
        if proc.poll() is not None:
            _pid_file(company_dir).unlink(missing_ok=True)
            raise ServiceError(f"exited with code {proc.returncode}", "exited", _tail(log, 25, offset))
        if READY in _tail(log, 200, offset):
            return {"running": True, "pid": proc.pid, "log": str(log)}
        time.sleep(0.3)
    return {"running": True, "pid": proc.pid, "log": str(log), "slow": True}


def _check_model_access(org: Dict[str, Any], env: Dict[str, str]) -> None:
    if org["llm"].get("provider") == "claude-code":
        from .runtime.llm import find_claude
        if not find_claude(env.get("CLAUDE_CODE_BIN")):
            raise ServiceError("Claude Code not found", "cc.missing")
    elif not env.get(org["llm"]["api_key_env"]):
        raise ServiceError("no API key", "no_key")


def stop(company_dir: Path, timeout: float = 10.0) -> bool:
    company_dir = Path(company_dir).resolve()
    info = service_info(company_dir)
    if info:
        _service_ctl(info, "stop")
        return True
    pid = running_pid(company_dir)
    if not pid:
        return False
    os.kill(pid, signal.SIGTERM)
    deadline = time.time() + timeout
    while time.time() < deadline and _alive(pid):
        time.sleep(0.2)
    if _alive(pid):
        os.kill(pid, signal.SIGKILL)
    _pid_file(company_dir).unlink(missing_ok=True)
    return True


def restart(company_dir: Path) -> Dict[str, Any]:
    info = service_info(Path(company_dir))
    if info:
        _service_ctl(info, "restart")
        return {"running": True, "via": info["kind"]}
    stop(company_dir)
    return start(company_dir)


def run_foreground(company_dir: Path, port: int = 8100) -> None:
    """What systemd / launchd run: the runtime in the foreground, with the company's environment."""
    company_dir = Path(company_dir).resolve()
    org_path = ensure_build(company_dir)
    os.chdir(company_dir)
    cmd = runtime_cmd(org_path, port)
    os.execve(cmd[0], cmd, runtime_env(company_dir))


# ------------------------------------------------------------------ status, logs, ask

def heartbeat_age(company_dir: Path) -> Optional[float]:
    f = Path(company_dir) / "run" / "heartbeat"
    return time.time() - f.stat().st_mtime if f.exists() else None


def conversation_health(url: str) -> List[Tuple[str, bool, str, Dict[str, Any]]]:
    """The last 24 hours as people lived them: questions that failed, answers that never arrived, journal entries that
    failed, approved changes a restart cut off. Read as the database is (no migration runs)."""
    from .runtime.store import Store, StoreError
    try:
        store = Store(url, migrate=False, pool_max=2)
    except StoreError:
        return []
    from .apps.conversations.models import InboxItem, Message
    from .apps.core.db import has_table
    from .apps.operations.models import Approval
    try:
        with store.using() as db:
            if not has_table(db, "messages"):
                return []
            m = store.manager(Message).last_day()
            inbox = store.manager(InboxItem).failed_last_day()
            cut = store.manager(Approval).interrupted()
    finally:
        store.close()
    out: List[Tuple[str, bool, str, Dict[str, Any]]] = []
    bad = m["undelivered"] or inbox or (m["failed"] and m["failed"] > max(1, m["q"] // 20))     # more than 5 % failed
    out.append(("dr.conv_problems" if bad else "dr.conv_ok", not bad, "dr.conv.fix" if bad else "",
                {"q": m["q"], "failed": m["failed"], "undelivered": m["undelivered"], "inbox": inbox}))
    if cut:
        out.append(("dr.approvals_cut", False, "dr.approvals_cut.fix", {"n": cut}))
    return out


def company_store(company_dir: Path, migrate: bool = True, pool_max: int = 2, read_only: bool = False):
    """The company's database (DATABASE_URL in its .env), or ServiceError db.missing / db.connect with the fix.
    migrate=False for commands that only read (status, the monitor): they never change the schema a running runtime
    uses; read_only=True (the monitor): PostgreSQL refuses any write through it. `pool_max`: connections for this
    process (the monitor page serves several requests at once)."""
    from .runtime.store import Store, StoreError
    env = runtime_env(Path(company_dir))
    url = env.get("DATABASE_URL")
    os.environ.setdefault("COMPANY_TIMEZONE", env["COMPANY_TIMEZONE"])    # status and doctor count the company's day
    if not url:
        raise ServiceError("no database yet: DATABASE_URL is not in the company's .env (./bin/agentco db create)", "db.missing")
    try:
        return Store(url, pool_max=pool_max, migrate=migrate, read_only=read_only)
    except StoreError as exc:
        raise ServiceError(f"cannot reach the company's database: {exc}", "db.connect") from None


def is_running(company_dir: Path) -> Tuple[bool, str]:
    """(running?, how): background pid, or a service whose heartbeat is fresh."""
    info = service_info(company_dir)
    if info:
        age = heartbeat_age(company_dir)
        return (age is not None and age < 120), info["kind"]
    return running_pid(company_dir) is not None, "background"


def status(company_dir: Path) -> Dict[str, Any]:
    from .runtime.store import safe_url
    company_dir = Path(company_dir).resolve()
    org = _org(company_dir)
    running, how = is_running(company_dir)
    env = runtime_env(company_dir)
    people = org.get("people", [])
    owner = next((p for p in people if p.get("owner") and p.get("telegram_id")), None)
    linked = {str(d["telegram_chat"]) for d in org["departments"].values() if d.get("telegram_chat")}
    try:                                                   # + the groups approved since (company.yaml `groups:`)
        from .groups import groups as listed_groups
        linked |= {g["chat"] for g in listed_groups(company_dir) if g["status"] == "approved"}
    except Exception:  # noqa: BLE001 — a hand-edited company.yaml the plan already reports
        pass
    groups = len(linked)
    try:
        store, db = company_store(company_dir, migrate=False), {"ok": True, "url": safe_url(env["DATABASE_URL"])}
    except ServiceError as exc:
        store, db = None, {"ok": False, "code": exc.code, "detail": str(exc)}
    spent, approvals, frozen = 0.0, 0, None
    if store:
        try:
            spent, approvals = store.spent_today(), len(store.pending_approvals())
        except Exception:  # noqa: BLE001 — a database the runtime has not set up yet (it does on its first start)
            pass
        frozen = store.frozen()                            # agentco freeze (docs/permissions.md → Freeze)
    if store:
        store.close()
    return {"name": org["company"]["name"], "folder": str(company_dir), "running": running, "how": how,
            "pid": running_pid(company_dir), "heartbeat": heartbeat_age(company_dir),
            "departments": len(org["departments"]), "agents": len(org["agents"]), "packages": list(org.get("packages", {})),
            "telegram": bool(env.get(org["channels"]["telegram_bot_env"])), "owner": owner["name"] if owner else None,
            "groups": groups, "spent": spent, "budget": org["llm"]["daily_budget_usd"], "db": db,
            "provider": org["llm"].get("provider", "anthropic"),
            "fronts": [{"id": fid, "type": fr["type"], "label": fr.get("label", fid),
                        "ready": bool(env.get(fr.get("token_env") or fr.get("key_env") or ""))}
                       for fid, fr in (org.get("fronts") or {}).items()],
            "approvals": approvals, "frozen": frozen, "log": str(_log_file(company_dir)), "license": license_state(company_dir),
            "backup": _backup_summary(company_dir)}


def data_health(company_dir: Path, url: str) -> List[Tuple[str, bool, str, Dict[str, Any]]]:
    """Two servers (docs/two-servers.md): the copy in memory saved, really in memory and never swapped to a disk; the
    round trip to the company's database; the last backup its own server made."""
    from .config.databases import setup
    setup()                                 # before a model is imported: no Store may have done it yet
    from .apps.companydata.models import BackupRun
    from .backup import ago
    from .runtime.store import StoreError
    info = companydata.status(company_dir)
    out: List[Tuple[str, bool, str, Dict[str, Any]]] = []
    if info.get("unsaved"):
        out.append(("dr.data_unsaved", False, "dr.data_unsaved.fix", {"n": info["unsaved"], "error": info.get("error") or "—"}))
    else:
        out.append(("dr.data_saved", True, "", {"files": info.get("files", 0)}))
    if not info.get("in_memory"):
        out.append(("dr.data_disk", False, "dr.data_disk.fix", {"live": info.get("live", "")}))
    if _swap_on():
        out.append(("dr.swap_on", False, "dr.swap_on.fix", {}))
    ms = round_trip_ms(url)
    if ms is not None:
        out.append(("dr.rtt_ok" if ms <= 5 else "dr.rtt_slow", ms <= 20, "" if ms <= 5 else "dr.rtt_slow.fix", {"ms": f"{ms:.1f}"}))
    try:
        store = company_store(company_dir, migrate=False)
        try:
            with store.using():
                last = store.manager(BackupRun).latest_run()
        finally:
            store.close()
    except (ServiceError, StoreError):
        return out
    if last is None:
        out.append(("dr.their_backup_none", False, "dr.their_backup.fix", {}))
    else:
        age = time.time() - last["at"].timestamp()
        if not last["ok"]:
            out.append(("dr.their_backup_failed", False, "dr.their_backup.fix", {"error": last.get("detail") or "?"}))
        elif age > 36 * 3600:
            out.append(("dr.their_backup_old", False, "dr.their_backup.fix", {"ago": ago(age, ui_lang())}))
        else:
            out.append(("dr.their_backup_ok", True, "", {"ago": ago(age, ui_lang())}))
    return out


def round_trip_ms(url: str, n: int = 5) -> Optional[float]:
    """The median time of `SELECT 1` on the company's database, in ms (None: it does not answer)."""
    from .runtime.store import StoreError, _connect
    try:
        conn = _connect(url)
    except StoreError:
        return None
    try:
        times = []
        for _ in range(n):
            t0 = time.perf_counter()
            conn.execute("SELECT 1").fetchone()
            times.append((time.perf_counter() - t0) * 1000)
        return sorted(times)[n // 2]
    finally:
        conn.close()


def _swap_on() -> bool:
    try:
        return len(Path("/proc/swaps").read_text(encoding="utf-8").strip().splitlines()) > 1
    except OSError:
        return False


def _backup_summary(company_dir: Path) -> Dict[str, Any]:
    from .backup import summary
    try:
        return summary(company_dir)
    except Exception as exc:  # noqa: BLE001 — status must show the rest even if this part cannot be read
        return {"state": "failed", "error": str(exc)[:200]}


def logs(company_dir: Path, lines: int = 50, follow: bool = False) -> None:
    log = _log_file(Path(company_dir))
    if not log.exists():
        print("(no log yet)")
        return
    print(_tail(log, lines))
    if follow:
        with log.open("r", encoding="utf-8", errors="replace") as f:
            f.seek(0, 2)
            try:
                while True:
                    line = f.readline()
                    if line:
                        print(line, end="")
                    else:
                        time.sleep(0.5)
            except KeyboardInterrupt:
                pass


def _norm(value: str) -> str:
    return "".join(ch for ch in str(value).lower() if ch.isalnum())


def department_head(org: Dict[str, Any], dept: str) -> Optional[str]:
    """The agent a department's work goes to: the one whose manager is outside the department."""
    heads = [a for a, v in org["agents"].items()
             if v["department"] == dept and not str(v.get("reports_to") or "").startswith(dept + ".")]
    return heads[0] if heads else None


def resolve_agent(org: Dict[str, Any], who: Optional[str]) -> Optional[str]:
    """Who to ask, the way people say it: an agent id (yuridik.contracts), a department (yuridik → its head),
    a persona (Jamshid) or a word from its role name (CLO). None = the entry agent (the COO).
    Raises ServiceError("…", "who") listing the choices when it is unknown or matches several agents."""
    if not who:
        return None
    agents = org["agents"]
    if who in agents:
        return who
    key = _norm(who)
    depts = {d: department_head(org, d) for d in org["departments"]}
    for d, head in depts.items():
        if head and (_norm(d) == key or _norm(org["departments"][d]["name"]) == key):
            return head
    by_persona = [a for a, v in agents.items() if v.get("persona") and _norm(v["persona"]) == key]
    by_id = [a for a in agents if _norm(a) == key or _norm(a.split(".", 1)[-1]) == key]
    found = by_persona or by_id or [a for a, v in agents.items() if key and key in _norm(v["name"])]
    if len(found) == 1:
        return found[0]
    if len(found) > 1:
        raise ServiceError(f"'{who}' matches several agents: " + ", ".join(found[:8]), "who")
    raise ServiceError(f"no agent '{who}'. Departments: " + ", ".join(sorted(depts)), "who")


def ask_company(company_dir: Path, text: str, agent: Optional[str] = None, context: str = "Console",
                progress=None) -> Tuple[str, float, str]:
    """One question to the installed org from this machine (no Telegram needed). Returns (answer, cost $, agent id).
    `progress(kind, **event)` receives the engine's events as the work happens (see agentco.progress)."""
    from .runtime.engine import Engine
    from .runtime.llm import make_llm
    from .runtime.packages import search_path
    from .runtime.store import Store
    company_dir = Path(company_dir).resolve()
    org_path = ensure_build(company_dir)
    org = json.loads(org_path.read_text(encoding="utf-8"))
    env = runtime_env(company_dir)
    _check_model_access(org, env)
    store = company_store(company_dir)
    before = store.spent_today()
    engine = Engine(org, make_llm(org, env), store, packages_path=search_path(org_path), company_dir=company_dir)
    if progress is not None:
        progress("ready", org=org)
        for kind in ("turn_start", "llm_start", "llm_end", "tool_call", "turn_end"):
            engine.hub.subscribe(kind, lambda _k=kind, **e: progress(_k, **e), owner="progress")
    turn = engine.run(resolve_agent(org, agent) or engine.entry_agent(), text, context=context)
    return turn.text, store.spent_today() - before, turn.agent


# ------------------------------------------------------------------ auto-start (systemd / launchd)

def _service_ctl(info: Dict[str, Any], action: str) -> None:
    if info["kind"] == "systemd":
        cmd = ["systemctl", action, info["name"]]
    else:
        plist = info["plist"]
        cmd = {"start": ["launchctl", "load", "-w", plist], "stop": ["launchctl", "unload", plist],
               "restart": ["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{info['label']}"]}[action]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        hint = f"sudo {' '.join(cmd)}" if info["kind"] == "systemd" and os.geteuid() != 0 else ""
        raise ServiceError((r.stderr or r.stdout).strip() or f"{' '.join(cmd)} failed", "service", hint)


def systemd_unit(company_dir: Path, name: str, user: str, python: str = sys.executable, web: bool = False) -> str:
    """The company (`agentco run`), or with `web` its web pages (`agentco ui --serve`: they hold their port, and while
    another program has it they try again every 10 seconds)."""
    q = lambda p: f'"{p}"' if " " in str(p) else str(p)   # noqa: E731
    company_dir = companydata.home(Path(company_dir))     # a copy in memory is gone after a restart; its home is not
    what, title, pause = ("ui --serve", "web pages", 10) if web else ("run", "", 5)
    return (f"[Unit]\nDescription=Agent Company {title + ' ' if title else ''}({name})\nAfter=network-online.target\n"
            f"Wants=network-online.target\n\n"
            f"[Service]\nType=simple\nUser={user}\nWorkingDirectory={q(company_dir)}\n"
            f"ExecStart={q(python)} -m agentco {what} --company {q(company_dir)}\nRestart=always\nRestartSec={pause}\n\n"
            f"[Install]\nWantedBy=multi-user.target\n")


def launchd_plist(company_dir: Path, label: str, python: str = sys.executable, web: bool = False) -> bytes:
    company_dir = companydata.home(Path(company_dir))
    log = str(company_dir / "logs" / "web.log") if web else str(_log_file(company_dir))
    args = ["ui", "--serve"] if web else ["run"]
    return plistlib.dumps({"Label": label, "ProgramArguments": [python, "-m", "agentco", *args, "--company", str(company_dir)],
                           "WorkingDirectory": str(company_dir), "RunAtLoad": True, "KeepAlive": True,
                           "ThrottleInterval": 10, "StandardOutPath": log, "StandardErrorPath": log})


def install_service(company_dir: Path, dry_run: bool = False) -> Dict[str, Any]:
    """Auto-start on boot and restart on crash. Returns {installed, kind, path, commands (to run by hand, if any)}."""
    company_dir = Path(company_dir).resolve()
    cid = json.loads(ensure_build(company_dir).read_text(encoding="utf-8"))["company"]["id"]
    run_dir = _service_file(company_dir).parent
    if sys.platform == "darwin":
        label = f"uz.agentco.{cid}"
        plist = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
        web_label = f"{label}.web"
        web_plist = plist.with_name(f"{web_label}.plist")
        if dry_run:
            return {"installed": False, "kind": "launchd", "path": str(plist), "text": launchd_plist(company_dir, label).decode(),
                    "web_path": str(web_plist), "web_text": launchd_plist(company_dir, web_label, web=True).decode()}
        stop(company_dir)
        plist.parent.mkdir(parents=True, exist_ok=True)
        _log_file(company_dir).parent.mkdir(parents=True, exist_ok=True)
        for label_, path, text in ((label, plist, launchd_plist(company_dir, label)),
                                   (web_label, web_plist, launchd_plist(company_dir, web_label, web=True))):
            subprocess.run(["launchctl", "unload", str(path)], capture_output=True)
            path.write_bytes(text)
            r = subprocess.run(["launchctl", "load", "-w", str(path)], capture_output=True, text=True)
            if r.returncode != 0:
                raise ServiceError(r.stderr.strip() or "launchctl load failed", "service")
        run_dir.mkdir(exist_ok=True)
        _service_file(company_dir).write_text(json.dumps({"kind": "launchd", "label": label, "plist": str(plist),
                                                          "web": {"label": web_label, "plist": str(web_plist)}}), encoding="utf-8")
        return {"installed": True, "kind": "launchd", "path": str(plist), "web_path": str(web_plist)}
    if sys.platform.startswith("linux") and shutil.which("systemctl") and Path("/run/systemd/system").exists():
        name = f"agentco-{cid}"
        unit_path = Path("/etc/systemd/system") / f"{name}.service"
        web_name = f"{name}-web"
        web_path = unit_path.with_name(f"{web_name}.service")
        user = os.environ.get("SUDO_USER") or os.environ.get("USER") or "root"
        text, web_text = systemd_unit(company_dir, name, user), systemd_unit(company_dir, web_name, user, web=True)
        if dry_run or os.geteuid() != 0:
            return {"installed": False, "kind": "systemd", "path": str(unit_path), "text": text,
                    "web_path": str(web_path), "web_text": web_text,
                    "commands": [f"sudo {BIN} service install --company {companydata.home(company_dir)}"]}
        stop(company_dir)
        unit_path.write_text(text, encoding="utf-8")
        web_path.write_text(web_text, encoding="utf-8")
        for cmd in (["systemctl", "daemon-reload"], ["systemctl", "enable", "--now", name], ["systemctl", "enable", "--now", web_name]):
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0:
                raise ServiceError(r.stderr.strip() or " ".join(cmd) + " failed", "service")
        run_dir.mkdir(exist_ok=True)
        _service_file(company_dir).write_text(json.dumps({"kind": "systemd", "name": name, "unit": str(unit_path),
                                                          "web": {"name": web_name, "unit": str(web_path)}}), encoding="utf-8")
        return {"installed": True, "kind": "systemd", "path": str(unit_path), "web_path": str(web_path)}
    return {"installed": False, "kind": "unsupported"}


def install_service_as_admin(company_dir: Path) -> bool:
    """Linux, not root: the systemd unit needs root, so run `sudo agentco service install` in this terminal (sudo asks
    for this user's password; the unit still runs the company as this user). True when it worked."""
    if not shutil.which("sudo"):
        return False
    r = subprocess.run(["sudo", str(BIN), "service", "install", "--company", str(Path(company_dir).resolve())])
    return r.returncode == 0


def uninstall_service(company_dir: Path) -> bool:
    company_dir = Path(company_dir).resolve()
    info = service_info(company_dir)
    if not info:
        return False
    web = info.get("web") or {}
    if info["kind"] == "launchd":
        for plist in [info["plist"]] + ([web["plist"]] if web.get("plist") else []):
            subprocess.run(["launchctl", "unload", plist], capture_output=True)
            Path(plist).unlink(missing_ok=True)
    else:
        for name in [info["name"]] + ([web["name"]] if web.get("name") else []):
            r = subprocess.run(["systemctl", "disable", "--now", name], capture_output=True, text=True)
            if r.returncode != 0:
                raise ServiceError(r.stderr.strip(), "service", f"sudo {BIN} service uninstall --company {company_dir}")
        for unit in [info["unit"]] + ([web["unit"]] if web.get("unit") else []):
            Path(unit).unlink(missing_ok=True)
        subprocess.run(["systemctl", "daemon-reload"], capture_output=True)
    _service_file(company_dir).unlink()
    return True


# ------------------------------------------------------------------ doctor

def web_health(company_dir: Path, check_url) -> List[Tuple[str, bool, str, Dict[str, Any]]]:
    """The web pages: someone can sign in, they run always (with the auto-start), and their HTTPS address answers."""
    out: List[Tuple[str, bool, str, Dict[str, Any]]] = []
    try:
        store = company_store(company_dir, migrate=False)
        try:
            from .apps.accounts.models import WebUser
            with store.using():
                accounts = store.manager(WebUser).exists()
        finally:
            store.close()
    except Exception:  # noqa: BLE001 — the database is checked above; before its first start it has no such table
        accounts = True
    if not accounts:
        out.append(("dr.web_no_accounts", False, "dr.web_no_accounts.fix", {}))
    from .envfile import django_secret_key, read_env
    if (company_dir / ".env").exists() and not read_env(company_dir / ".env").get("DJANGO_SECRET_KEY"):
        django_secret_key(company_dir)                   # set up before the web pages had their own key: made now
        out.append(("dr.web_secret_made", True, "", {}))
    web, info = web_settings(company_dir), service_info(company_dir)
    local = f"http://127.0.0.1:{web['port']}"
    if info is not None and not info.get("web"):
        out.append(("dr.web_not_always", False, "dr.web_not_always.fix", {}))
    elif info is not None:
        up = web_up(web["port"])
        out.append(("dr.web_ok" if up else "dr.web_down", up, "" if up else "dr.web_down.fix", {"url": local}))
    if web["public_url"]:
        params = {"url": web["public_url"], "detail": ""}
        try:
            answered = check_url(f"{web['public_url']}/login")
        except OSError as exc:
            answered, params["detail"] = None, str(exc)[:160]
        if answered == 200:
            out.append(("dr.web_public_ok", True, "", params))
        else:
            out.append(("dr.web_public_bad", False, "dr.web_public_bad.fix", dict(params, detail=params["detail"] or str(answered))))
    return out


def doctor(company_dir: Path, check_claude=None, check_telegram=None, check_claude_code=None,
           check_url=None) -> List[Tuple[str, bool, str, Dict[str, Any]]]:
    """[(code, ok, fix_code, params)] in the order a person should fix them. Live checks are injectable for tests."""
    from .checks import claude_code_login, claude_key, telegram_bot
    from .public import _fetch
    from .resolver import TIER_MODELS
    check_claude = check_claude or claude_key
    check_telegram = check_telegram or (lambda token: telegram_bot(token)[0])
    check_url = check_url or _fetch
    company_dir = Path(company_dir).resolve()
    out: List[Tuple[str, bool, str, Dict[str, Any]]] = []
    v = f"{sys.version_info.major}.{sys.version_info.minor}"
    out.append(("dr.python", True, "", {"v": v}))
    try:
        import anthropic  # noqa: F401
        import httpx  # noqa: F401
        out.append(("dr.packages", True, "", {}))
    except ImportError as exc:
        out.append(("chk.pkg_missing", False, "claude.sdk.fix", {"p": exc.name or "anthropic"}))
    try:
        org = _org(company_dir)
        out.append(("dr.plan_ok", True, "", {"a": len(org["agents"])}))
        if str((org.get("company") or {}).get("description") or "").strip():     # it may come after the setup
            out.append(("dr.described", True, "", {}))
        else:
            out.append(("dr.not_described", False, "dr.not_described.fix", {}))
        lic = license_state(company_dir)
        if lic.get("state") == "valid":
            out.append(("dr.license_ok", True, "", {"id": lic["id"], "until": lic["valid_until"], "days": lic["days_left"]}))
        elif lic.get("state") == "grace":
            out.append(("dr.license_grace", False, "dr.license.fix", {"until": lic["valid_until"], "stop": lic["stops_on"]}))
        elif lic:
            out.append(("dr.license_bad", False, "dr.license.fix", {"why": lic_why(lic, ui_lang())}))
        from .backup import ago
        bk = {"state": "theirs"} if companydata.is_live(company_dir) else _backup_summary(company_dir)
        if bk["state"] == "theirs":                     # two servers: their own server backs it up (data_health)
            pass
        elif bk["state"] == "off":
            out.append(("dr.backup_off", True, "", {}))
        elif bk["state"] == "none":
            out.append(("dr.backup_none", False, "dr.backup.fix", {}))
        elif bk["state"] == "failed":
            out.append(("dr.backup_failed", False, "dr.backup.fix", {"error": bk.get("error") or "?"}))
        elif (bk.get("ago") or 0) > 36 * 3600:
            out.append(("dr.backup_old", False, "dr.backup.fix", {"ago": ago(bk["ago"], ui_lang())}))
        else:
            out.append(("dr.backup_ok", True, "", {"ago": ago(bk.get("ago"), ui_lang()), "n": bk.get("n", 0)}))
    except ServiceError as exc:
        out.append(("dr.plan_bad", False, "dr.plan_bad.fix", {"err": str(exc).replace("company.yaml has errors:", "").strip()[:300]}))
        return out
    env_file = company_dir / ".env"
    if env_file.exists() and env_file.stat().st_mode & 0o077:
        out.append(("dr.env_perm", False, "dr.env_perm.fix", {"path": str(env_file)}))
    env = runtime_env(company_dir)
    from .database import check as check_db
    ok, code, detail = check_db(env.get("DATABASE_URL"))
    out.append(("dr.db_ok" if ok else "dr." + code.replace(".", "_"), ok, "" if ok else "dr." + code.replace(".", "_") + ".fix",
                {"detail": detail}))
    if ok:
        out += conversation_health(env["DATABASE_URL"])
        if companydata.is_live(company_dir):
            out += data_health(company_dir, env["DATABASE_URL"])
        out += web_health(company_dir, check_url)
    if org["llm"].get("provider") == "claude-code":
        from .runtime.llm import TOKEN_ENV
        res = (check_claude_code(env.get("CLAUDE_CODE_BIN")) if check_claude_code      # the setup token, when given one
               else claude_code_login(env.get("CLAUDE_CODE_BIN"), env.get(TOKEN_ENV) or None))
    else:
        models = sorted({a["model"] for a in org["agents"].values() if a.get("model")} or {m for m in TIER_MODELS.values() if m})
        res = check_claude(env.get(org["llm"]["api_key_env"], ""), models)
    out.append((res.code, res.ok, "" if res.ok else res.code + ".fix", {"detail": res.detail}))
    token = env.get(org["channels"]["telegram_bot_env"], "")
    if token:
        tg = check_telegram(token)
        out.append((tg.code, tg.ok, "" if tg.ok else tg.code + ".fix", {"detail": tg.detail}))
        owner = any(p.get("owner") and p.get("telegram_id") for p in org.get("people", []))
        out.append(("dr.owner_ok" if owner else "dr.owner_missing", owner, "" if owner else "dr.owner_missing.fix", {}))
    else:
        out.append(("tg.missing", True, "", {}))
    for fid, fr in (org.get("fronts") or {}).items():         # the other bots and APIs (the main bot is checked above)
        if fid == "main":
            continue
        var, label = fr.get("token_env") or fr.get("key_env"), fr.get("label") or fid
        if not env.get(var):
            out.append(("dr.front_missing", False, "dr.front_missing.fix", {"label": label, "env": var, "id": fid}))
        elif fr["type"] == "telegram":
            res = check_telegram(env[var])
            out.append(("dr.front_ok" if res.ok else "dr.front_bad", res.ok, "" if res.ok else "dr.front_bad.fix",
                        {"label": label, "detail": res.detail, "id": fid}))
        else:
            out.append(("dr.front_ok", True, "", {"label": label, "detail": f"API http://{fr['host']}:{fr['port']}", "id": fid}))
            if fr.get("public_url"):                         # on the internet through Caddy: does HTTPS answer?
                params = {"label": label, "url": fr["public_url"], "id": fid, "detail": ""}
                try:
                    answered = check_url(f"{fr['public_url']}/v1/health")
                except OSError as exc:
                    answered, params["detail"] = None, (str(exc).splitlines() or [type(exc).__name__])[0][:160]
                if answered in (200, 503):
                    out.append(("dr.public_ok", True, "", params))
                elif answered is not None:                   # Caddy answers, the API behind it does not (502)
                    out.append(("dr.public_down", False, "dr.public_down.fix", params))
                else:
                    out.append(("dr.public_bad", False, "dr.public_bad.fix", params))
    for conn in (org.get("connectors") or {}).values():
        missing = [v for v in conn.get("env") or [] if not env.get(v)]
        if conn.get("mode") == "real" and missing:
            out.append(("dr.conn_env", False, "dr.conn_env.fix", {"name": conn.get("name") or conn["connector"],
                                                                  "env": ", ".join(missing), "id": conn["connector"]}))
    voice = org.get("voice") or {}
    if voice.get("agents"):                                  # voice messages: is speech recognition really there?
        names = ", ".join(org["agents"].get(a, {}).get("persona") or a for a in voice["agents"][:4])
        speech = (org.get("connectors") or {}).get("speech")
        if not speech:
            out.append(("dr.voice_off", False, "dr.voice_off.fix", {"who": names}))
        else:
            ok = speech.get("mode") == "real"
            out.append(("dr.voice_ok" if ok else "dr.voice_demo", ok, "" if ok else "dr.voice_demo.fix",
                        {"who": names, "name": speech.get("name") or speech["connector"]}))
        if voice.get("answer") == "voice":                   # voice answers: text-to-speech, and ffmpeg to make the file
            from .audio import ffmpeg
            tts = (org.get("connectors") or {}).get("tts")
            if not tts:
                out.append(("dr.voice_answer_off", False, "dr.voice_answer_off.fix", {}))
            else:
                ok = tts.get("mode") == "real"
                out.append(("dr.voice_answer_ok" if ok else "dr.voice_answer_demo", ok, "" if ok else "dr.voice_answer_demo.fix",
                            {"name": tts.get("name") or tts["connector"]}))
                if ffmpeg() is None:
                    out.append(("dr.ffmpeg_missing", False, "dr.ffmpeg_missing.fix", {}))
    running, how = is_running(company_dir)
    age = heartbeat_age(company_dir)
    if running and age is not None and age > 120:
        out.append(("dr.stale", False, "dr.stale.fix", {"secs": int(age)}))
    elif running:
        out.append(("dr.running", True, "", {"how": how}))
    else:
        out.append(("dr.stopped", False, "dr.stopped.fix", {}))
    st = status(company_dir)
    params = {"spent": f"{st['spent']:.2f}", "budget": f"{st['budget']:.2f}"}
    if st.get("provider") == "claude-code":               # the subscription is not billed per use: no daily limit applies
        out.append(("dr.budget_sub", True, "", {}))
    elif st["spent"] >= st["budget"]:
        out.append(("dr.budget_hit", False, "dr.budget_hit.fix", params))
    else:
        out.append(("dr.budget", True, "", params))
    free_gb = shutil.disk_usage(str(company_dir)).free / 1e9
    out.append(("dr.disk" if free_gb >= 1 else "dr.disk_low", free_gb >= 1, "" if free_gb >= 1 else "dr.disk_low.fix", {"gb": f"{free_gb:.0f}"}))
    return out
