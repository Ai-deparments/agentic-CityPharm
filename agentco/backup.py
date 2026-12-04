"""Backups of one company: its database and its folder (settings, license, keys, knowledge). docs/backups.md

    ./bin/agentco backup                 one now
    ./bin/agentco backup list            the backups there are
    ./bin/agentco backup check           restore the newest into a scratch database and count what came back
    ./bin/agentco backup restore FILE    put one back: on this server, or on a new one after a disaster

The running company makes one every day (company.yaml `backup:` — the time, how many to keep, and a command that
copies each one off the server). `status` and `doctor` show the last one, and the owner hears when one fails.

A backup is one file, <id>-<YYYYmmdd-HHMMSS>.tar.gz, readable only by the company's user (it holds its keys):
    backup.json        what it is: the company, when, the platform version, rows per table
    database.dump      pg_dump --format=custom of the company's database, taken in the same snapshot as the counts
    company/…          company.yaml, license.json, .env, knowledge/, packages/, prompts/
"""

from __future__ import annotations

import glob
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import __version__
from .envfile import read_env, write_env

FOLDER_ITEMS = ("company.yaml", "company.private.yaml", "license.json", ".env", "knowledge", "sheets", "packages", "prompts",
                "questions-for-client.md")          # sheets: the Excel and CSV files the agents answer from (decisions/012)
SKIP = {"__pycache__", ".DS_Store", ".git"}
STATE = Path("run") / "backup.json"              # the last result, for status, doctor and the owner's alert


class BackupError(RuntimeError):
    """code: bk.no_tool | bk.no_db | bk.dump | bk.copy | bk.format | bk.restore | bk.none | bk.remote"""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


# ------------------------------------------------------------------ PostgreSQL's own tools

def _version(path: str) -> Tuple[int, ...]:
    try:
        out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ()
    m = re.search(r"(\d+)(?:\.(\d+))?", out)
    return tuple(int(x) for x in m.groups() if x) if m else ()


def find_tool(name: str) -> str:
    """pg_dump / pg_restore / psql: the newest one there is (a newer one reads older servers; an older one refuses newer
    servers), on PATH or where Homebrew and Debian/Ubuntu keep them (Homebrew's postgresql@17 is not on PATH)."""
    found = [p for p in [shutil.which(name)] if p]
    for pattern in ("/opt/homebrew/opt/postgresql*/bin", "/usr/local/opt/postgresql*/bin", "/usr/lib/postgresql/*/bin",
                    "/usr/pgsql-*/bin", "/Applications/Postgres.app/Contents/Versions/*/bin"):
        found += [str(Path(d) / name) for d in glob.glob(pattern) if (Path(d) / name).exists()]
    versions = [(v, p) for p in dict.fromkeys(found) for v in [_version(p)] if v]
    if not versions:
        raise BackupError(f"{name} is not installed (it comes with PostgreSQL)", "bk.no_tool")
    return max(versions)[1]


def _login(url: str) -> Tuple[Dict[str, str], List[str]]:
    """The environment and arguments for pg_dump / pg_restore: the password goes in PGPASSWORD, never on the command
    line (other users of the server can read command lines)."""
    from psycopg.conninfo import conninfo_to_dict
    info = conninfo_to_dict(url)
    env = dict(os.environ)
    if info.get("password"):
        env["PGPASSWORD"] = str(info["password"])
    args = []
    for key, flag in (("host", "--host"), ("port", "--port"), ("user", "--username"), ("dbname", "--dbname")):
        if info.get(key):
            args += [flag, str(info[key])]
    return env, args


def _why(stderr: str) -> str:
    lines = [x for x in (stderr or "").strip().splitlines() if x.strip() and "password" not in x.lower()]
    return (lines[-1] if lines else "failed")[:300]


# ------------------------------------------------------------------ making one

def folder_of(company_dir: Path, cfg=None) -> Path:
    from .resolver import load_company
    cfg = cfg or load_company(Path(company_dir) / "company.yaml")
    folder = Path(cfg.backup.folder).expanduser() if cfg.backup.folder else Path("backups")
    return folder if folder.is_absolute() else Path(company_dir) / folder


def _database_url(company_dir: Path) -> str:
    url = read_env(Path(company_dir) / ".env").get("DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not url:
        raise BackupError("the company has no database yet (DATABASE_URL in .env)", "bk.no_db")
    return url


def _dump(url: str, target: Path) -> Dict[str, int]:
    """pg_dump of the whole database and the row count of each core table, both from one snapshot. The snapshot is
    held by a transaction that reads no table, so it locks nothing: while the dump runs, the company works and new
    connections open (counting first, in that transaction, once held a lock that a new connection queued behind,
    and pg_dump behind that: neither ever finished). The counts come afterwards, from the same snapshot."""
    import psycopg
    from .runtime.store import TABLES
    with psycopg.connect(url, autocommit=True) as holder, psycopg.connect(url, autocommit=True) as counter:
        holder.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        snapshot = str(holder.execute("SELECT pg_export_snapshot()").fetchone()[0])
        if not re.fullmatch(r"[0-9A-F-]+", snapshot):
            raise BackupError(f"unexpected snapshot id {snapshot!r}", "bk.dump")
        env, args = _login(url)
        r = subprocess.run([find_tool("pg_dump"), "--format=custom", "--no-owner", "--no-privileges",
                            f"--snapshot={snapshot}", "--file", str(target)] + args,
                           env=env, capture_output=True, text=True, timeout=6 * 3600)
        if r.returncode != 0:
            raise BackupError(_why(r.stderr), "bk.dump")
        counter.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        counter.execute(f"SET TRANSACTION SNAPSHOT '{snapshot}'")
        have = [t for t in TABLES if counter.execute("SELECT to_regclass(%s)", (t,)).fetchone()[0] is not None]
        rows = {t: int(counter.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]) for t in have}
        counter.execute("ROLLBACK")
        holder.execute("ROLLBACK")
    return rows


def _add_tree(tar: tarfile.TarFile, path: Path, arcname: str) -> None:
    if path.name in SKIP or path.suffix == ".pyc" or path.is_symlink():
        return
    if path.is_dir():
        tar.add(path, arcname, recursive=False)
        for child in sorted(path.iterdir()):
            _add_tree(tar, child, f"{arcname}/{child.name}")
    elif path.is_file():
        tar.add(path, arcname, recursive=False)


def make(company_dir: Path, now: Optional[datetime] = None) -> Path:
    """One backup now; the oldest beyond `backup.keep` are deleted; then the copy command runs, if there is one.
    Raises BackupError; a failed copy (bk.copy) comes after the backup itself is safely made."""
    from . import companydata
    from .resolver import load_company
    company_dir = Path(company_dir).resolve()
    if companydata.is_live(company_dir) or companydata.remote(company_dir):    # two servers: the backups are theirs
        raise BackupError("the company's data is in its database on its own server: it backs it up there "
                          "(scripts/data-server.sh)", "bk.remote")
    cfg = load_company(company_dir / "company.yaml")
    url = _database_url(company_dir)
    folder = folder_of(company_dir, cfg)
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    if not (folder / ".gitignore").exists():               # backups hold keys: never committed, even in a client repo
        (folder / ".gitignore").write_text("*\n", encoding="utf-8")       # made before backups were ignored there
    for stale in folder.glob(".making-*"):                 # left by a backup that was killed half way
        if time.time() - stale.stat().st_mtime > 6 * 3600:
            shutil.rmtree(stale, ignore_errors=True)
    now = now or datetime.now()
    name = f"{cfg.company.id}-{now:%Y%m%d-%H%M%S}.tar.gz"
    try:
        with tempfile.TemporaryDirectory(dir=folder, prefix=".making-") as tmp:   # same disk: the rename is atomic
            dump = Path(tmp) / "database.dump"
            rows = _dump(url, dump)
            manifest = {"company": cfg.company.id, "name": cfg.company.name, "created": now.isoformat(timespec="seconds"),
                        "platform": __version__, "rows": rows,
                        "files": [i for i in FOLDER_ITEMS if (company_dir / i).exists()]}
            part = Path(tmp) / name
            fd = os.open(str(part), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz") as tar:
                data = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
                info = tarfile.TarInfo("backup.json")
                info.size, info.mtime, info.mode = len(data), time.time(), 0o600
                tar.addfile(info, io.BytesIO(data))
                tar.add(dump, "database.dump")
                for item in manifest["files"]:
                    _add_tree(tar, company_dir / item, f"company/{item}")
            final = folder / name
            os.replace(part, final)
    except BackupError as exc:
        _record(company_dir, ok=False, at=now, error=str(exc), code=exc.code)
        raise
    except (OSError, tarfile.TarError) as exc:
        _record(company_dir, ok=False, at=now, error=str(exc)[:300], code="bk.dump")
        raise BackupError(str(exc)[:300], "bk.dump") from None
    for old in list_backups(company_dir, cfg)[cfg.backup.keep:]:
        old.unlink(missing_ok=True)
    _record(company_dir, ok=True, at=now, file=str(final), size=final.stat().st_size, rows=sum(rows.values()))
    if cfg.backup.copy_command:
        _copy(company_dir, cfg.backup.copy_command, final)
    return final


def _copy(company_dir: Path, command: str, file: Path) -> None:
    """The company's own command for an off-server copy, e.g. `rclone copy {file} remote:backups` or
    `scp {file} backup@other-server:`. No shell: the words are split and {file} is the backup's path."""
    words = [w.replace("{file}", str(file)) for w in shlex.split(command)]
    try:
        r = subprocess.run(words, capture_output=True, text=True, timeout=6 * 3600)
        failed = None if r.returncode == 0 else _why(r.stderr or r.stdout)
    except (OSError, subprocess.SubprocessError) as exc:
        failed = f"{type(exc).__name__}: {exc}"[:300]
    state = last(company_dir)
    state.update({"copied": failed is None, "copy_error": failed})
    _write_state(company_dir, state)
    if failed:
        raise BackupError(f"the backup is made, but copying it failed: {failed}", "bk.copy")


def list_backups(company_dir: Path, cfg=None) -> List[Path]:
    """Newest first."""
    from .resolver import load_company
    cfg = cfg or load_company(Path(company_dir) / "company.yaml")
    folder = folder_of(company_dir, cfg)
    mine = re.compile(re.escape(cfg.company.id) + r"-\d{8}-\d{6}\.tar\.gz")      # not another company named acme-2
    return sorted((f for f in folder.iterdir() if mine.fullmatch(f.name)), reverse=True) if folder.exists() else []


def manifest_of(path: Path) -> Dict[str, Any]:
    try:
        with tarfile.open(path, "r:gz") as tar:
            return json.loads(tar.extractfile("backup.json").read().decode("utf-8"))
    except (OSError, KeyError, ValueError, AttributeError, tarfile.TarError):
        raise BackupError(f"{Path(path).name} is not a backup made here", "bk.format") from None


# ------------------------------------------------------------------ the last result

def _write_state(company_dir: Path, state: Dict[str, Any]) -> None:
    path = Path(company_dir) / STATE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _record(company_dir: Path, ok: bool, at: datetime, **more: Any) -> None:
    state = last(company_dir) if not ok else {}
    state.update({"ok": ok, "at": at.isoformat(timespec="seconds"), **more})
    if ok:
        state["last_ok"] = state["at"]
    _write_state(company_dir, state)


def last(company_dir: Path) -> Dict[str, Any]:
    """{} before the first backup; else {ok, at, last_ok, file, size, rows, error, code, copied, copy_error}."""
    path = Path(company_dir) / STATE
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except ValueError:
        return {}


# ------------------------------------------------------------------ checking and restoring

def _extract_dump(path: Path, into: Path) -> Path:
    with tarfile.open(path, "r:gz") as tar:
        member = tar.getmember("database.dump")
        source = tar.extractfile(member)
        if source is None:
            raise BackupError(f"{Path(path).name} has no database in it", "bk.format")
        target = into / "database.dump"
        with source, target.open("wb") as out:
            shutil.copyfileobj(source, out)
    return target


# Dropped whole before a restore in place. Databases from before migration 0005 kept `messages` in monthly
# partitions, and pg_restore --clean cannot replace a partitioned table (it drops a partition's inherited primary key
# on its own, which PostgreSQL refuses); dropping it first works for both forms.
DROPPED_FIRST = ("messages",)


def _restore_into(dump: Path, url: str, clean: bool) -> None:
    """Restore a dump into the database at `url`, in one transaction (all of it, or nothing). clean=True replaces
    what is there: the dump becomes a script (pg_restore) run by psql in one transaction, after dropping DROPPED_FIRST
    whole."""
    env, args = _login(url)
    if not clean:
        cmd = [find_tool("pg_restore"), "--no-owner", "--no-privileges", "--single-transaction", "--exit-on-error"]
        r = subprocess.run(cmd + args + [str(dump)], env=env, capture_output=True, text=True, timeout=6 * 3600)
        if r.returncode != 0:
            raise BackupError(_why(r.stderr), "bk.restore")
        return
    script = dump.with_suffix(".sql")
    r = subprocess.run([find_tool("pg_restore"), "--no-owner", "--no-privileges", "--clean", "--if-exists",
                        "--file", str(script), str(dump)], capture_output=True, text=True, timeout=6 * 3600)
    if r.returncode != 0:
        raise BackupError(_why(r.stderr), "bk.restore")
    first = "".join(f"DROP TABLE IF EXISTS {t} CASCADE;\n" for t in DROPPED_FIRST)
    wrapped = dump.with_suffix(".restore.sql")
    with wrapped.open("w", encoding="utf-8") as out, script.open(encoding="utf-8") as body:
        out.write(first)
        shutil.copyfileobj(body, out)
    script.unlink()
    r = subprocess.run([find_tool("psql"), "--no-psqlrc", "--quiet", "--single-transaction", "--set", "ON_ERROR_STOP=1",
                        "--file", str(wrapped)] + args, env=env, capture_output=True, text=True, timeout=6 * 3600)
    wrapped.unlink()
    if r.returncode != 0:
        raise BackupError(_why(r.stderr), "bk.restore")


def check(company_dir: Path, path: Optional[Path] = None, admin_url: Optional[str] = None) -> Dict[str, Any]:
    """Prove a backup (the newest by default) restores: into a scratch database, owned by the company's own login,
    whose rows are counted against the backup's own count and which is dropped afterwards. Without PostgreSQL admin
    rights it can only read the archive's table of contents: {"restored": False}."""
    from .database import counts, scratch_database
    from .runtime.store import StoreError
    path = Path(path) if path else next(iter(list_backups(company_dir)), None)
    if path is None:
        raise BackupError("there is no backup yet: ./bin/agentco backup", "bk.none")
    manifest = manifest_of(path)
    with tempfile.TemporaryDirectory() as tmp:
        dump = _extract_dump(path, Path(tmp))
        listing = subprocess.run([find_tool("pg_restore"), "--list", str(dump)], capture_output=True, text=True, timeout=600)
        if listing.returncode != 0:
            raise BackupError(_why(listing.stderr), "bk.format")
        tables = len(re.findall(r" TABLE DATA ", listing.stdout))
        try:
            with scratch_database(_database_url(company_dir), admin_url) as scratch:
                _restore_into(dump, scratch, clean=False)
                rows = counts(scratch)
        except StoreError as exc:
            return {"file": str(path), "manifest": manifest, "tables": tables, "restored": False, "why": str(exc)}
    return {"file": str(path), "manifest": manifest, "tables": tables, "restored": True, "rows": rows,
            "matches": all(rows.get(t) == n for t, n in (manifest.get("rows") or {}).items())}


def _safe_members(tar: tarfile.TarFile) -> List[tarfile.TarInfo]:
    """Only plain files and folders under company/, with no way out of the folder (no "..", absolute paths or links)."""
    out = []
    for m in tar.getmembers():
        parts = Path(m.name).parts
        if not m.name.startswith("company/") or m.name.startswith("/") or ".." in parts or not (m.isfile() or m.isdir()):
            continue
        out.append(m)
    return out


def restore(path: Path, company_dir: Path, admin_url: Optional[str] = None) -> Dict[str, Any]:
    """Put a backup back into `company_dir` (made if missing): its files; its keys, except that this server's
    DATABASE_URL is kept when it has one; then its database (created first on a new server). Stop the company first."""
    from .database import counts
    path, company_dir = Path(path), Path(company_dir).resolve()
    manifest = manifest_of(path)
    company_dir.mkdir(parents=True, exist_ok=True)
    here = read_env(company_dir / ".env")
    with tarfile.open(path, "r:gz") as tar, tempfile.TemporaryDirectory() as tmp:
        for m in _safe_members(tar):
            rel = Path(*Path(m.name).parts[1:])
            if not rel.parts:
                continue
            target = company_dir / rel if rel.name != ".env" or len(rel.parts) > 1 else Path(tmp) / ".env.backup"
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            source = tar.extractfile(m)
            with source, target.open("wb") as out:
                shutil.copyfileobj(source, out)
        saved = read_env(Path(tmp) / ".env.backup")
        if saved:
            if here.get("DATABASE_URL"):
                saved["DATABASE_URL"] = here["DATABASE_URL"]       # this server's own database login
            write_env(company_dir / ".env", saved)
        url = read_env(company_dir / ".env").get("DATABASE_URL")
        if not url or not check_login(url):                   # a new server: the old server's login does not work here
            write_env(company_dir / ".env", {"DATABASE_URL": _new_database(manifest["company"], admin_url)})
        dump = _extract_dump(path, Path(tmp))
        url = _database_url(company_dir)
        _restore_into(dump, url, clean=True)
    return {"company": manifest["company"], "created": manifest["created"], "rows": counts(url)}


def check_login(url: str) -> bool:
    from .database import check as check_database
    return check_database(url)[0]


def _new_database(company_id: str, admin_url: Optional[str]) -> str:
    """A new server: the company's database and login, made as `agentco db create` makes them."""
    from .database import create, create_as_system_admin
    from .runtime.store import StoreError
    try:
        return create(company_id, admin_url=admin_url)
    except StoreError:
        url, why = create_as_system_admin(company_id)
        if url:
            return url
        raise BackupError(f"no database for the restore: {why or 'no administrator login'} "
                          "(./bin/agentco db create first)", "bk.no_db") from None


def summary(company_dir: Path) -> Dict[str, Any]:
    """For status and doctor: {state: ok | failed | none | off, at, ago (seconds), n, error}."""
    from .resolver import load_company
    cfg = load_company(Path(company_dir) / "company.yaml")
    if not cfg.backup.enabled:
        return {"state": "off"}
    state, kept = last(company_dir), list_backups(company_dir, cfg)
    if not state and not kept:
        return {"state": "none"}
    good = state.get("last_ok") or (datetime.fromtimestamp(kept[0].stat().st_mtime).isoformat(timespec="seconds") if kept else None)
    ago = (datetime.now() - datetime.fromisoformat(good)).total_seconds() if good else None
    if state and not state.get("ok", True):
        return {"state": "failed", "at": state.get("at"), "error": state.get("error"), "ago": ago, "n": len(kept)}
    if state.get("copy_error"):
        return {"state": "failed", "at": state.get("at"), "error": state["copy_error"], "ago": ago, "n": len(kept)}
    return {"state": "ok", "at": good, "ago": ago, "n": len(kept)}


def ago(seconds: Optional[float], lang: str = "en") -> str:
    if seconds is None:
        return "?"
    units = (("d", "kun", 86400), ("h", "soat", 3600), ("min", "daqiqa", 60))
    for en, uz, size in units:
        if seconds >= size or size == 60:
            n = max(0, int(seconds // size))
            return f"{n} {uz}" if lang == "uz" else f"{n} {en}"
    return "?"
