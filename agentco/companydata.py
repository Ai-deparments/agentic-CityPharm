"""Where a company's own data lives (docs/decisions/016-two-server-installs.md).

One server: in the company's folder, as always. Two servers (the folder's .env says AGENTCO_DATA=database): in the
company's database, on the company's own server, reached through the tunnel. Our disk then keeps only the home folder:
the code (the client's packages, prompts) and a .env with DATABASE_URL, AGENTCO_DATA and any key of ours. The
company's files (`company_files`: company.yaml, company.private.yaml, the license, knowledge/, sheets/ …) and its keys
(`company_secrets`) are in its database, and everything here works on a copy of them in memory: a folder on a RAM disk
(`/dev/shm/agentco/…`), made from the database the first time a process needs it (after a restart of the server) and
saved back whenever something in it changes (company.yaml and .env at once, the rest within seconds and at the end of
every command). The rest of the platform sees an ordinary company folder; `resolve(folder)` is the one place that knows.

The company's database is theirs, so nothing read from it ever becomes code here: only the DATA names below come from
it (never packages/, prompts/ or anything else that is run or loaded), and only keys whose names cannot change how a
program starts (`safe_name`: no PATH, PYTHON*, LD_*, proxies, AGENTCO_*, DATABASE_* …).
"""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterator, List, Optional, Tuple

try:
    import fcntl
except ImportError:                     # not on Windows (a developer's machine): one process at a time there
    fcntl = None

from .envfile import read_env, write_env

MODE = "AGENTCO_DATA"                     # in the home folder's .env: "database" = the data is on the company's server
BOOTSTRAP = ("DATABASE_URL", MODE)        # always on our disk: how to reach the data
MARK = ".agentco-live"                    # inside a copy in memory: its state (what was saved, from which home)
DATA = ("company.yaml", "company.private.yaml", "license.json", "knowledge", "sheets", "quotes", "data",
        "questions-for-client.md", "higgsfield-tools.json", ".setup-progress.json")    # the company's: in its database
CODE = ("packages", "prompts", "capabilities", "connectors", ".git", ".githooks", ".claude", ".gitignore",
        "README.md")                      # ours: linked from the home folder, never read from the database
DISK = ("videos",)                        # big working files (a video of up to 2 GB sent in a chat): on our disk in
                                          # the home folder, linked into the copy in memory, never kept in the database;
                                          # what a chat sent there goes after SENT_DAYS (runtime/scheduler.py)
SETTINGS = ("company.yaml", "company.private.yaml")  # each saved version kept (`agentco data history | restore`)
EVERY = 2.0                               # seconds between two looks for changes in a long-running process
UNSAFE = re.compile(r"(PATH|HOME|SHELL|USER|LOGNAME|TMPDIR|TEMP|TMP|LANG|LC_.*|TZ|PYTHON.*|LD_.*|DYLD_.*|DJANGO_.*(?<!SECRET_KEY)"
                    r"|COMPANY_DIR|AGENTCO_.*|DATABASE_.*|SSL_.*|.*_CA_BUNDLE|.*_PROXY|NODE_.*|GIT_.*|SSH_.*"
                    r"|CLAUDE.*|ANTHROPIC_BASE_URL)", re.I)     # the program run for the model, where prompts go


class DataError(RuntimeError):
    """code: data.no_url | data.unsafe_path | data.not_empty | data.verify | data.unsaved | data.save | data.no_version
    | data.not_remote"""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


def safe_name(name: str) -> bool:
    """May a key with this name come from the company's database into the programs' environment?"""
    return bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name)) and not UNSAFE.fullmatch(name)


# ------------------------------------------------------------------ where things are

def live_root() -> Path:
    if os.environ.get("AGENTCO_LIVE_ROOT"):
        return Path(os.environ["AGENTCO_LIVE_ROOT"])
    shm = Path("/dev/shm")                           # a RAM disk on every Linux
    return shm / "agentco" if shm.is_dir() else Path(tempfile.gettempdir()) / "agentco-live"


def remote(folder: Path) -> bool:
    """Is this home folder's data in the company's database?"""
    return read_env(Path(folder) / ".env").get(MODE) == "database"


def is_live(folder: Path) -> bool:
    return (Path(folder) / MARK / "state.json").is_file()


def home(folder: Path) -> Path:
    """The folder on our disk: itself, or for a copy in memory the folder it was made for."""
    folder = Path(folder)
    return Path(_state(folder)["home"]) if is_live(folder) else folder


def live_dir(home_folder: Path) -> Path:
    h = Path(home_folder).resolve()
    return live_root() / f"{h.name}-{hashlib.sha1(str(h).encode()).hexdigest()[:8]}"


def in_memory(path: Path) -> bool:
    """Linux: is the path on a RAM disk (tmpfs), never written to a disk? Elsewhere False."""
    try:
        mounts = Path("/proc/mounts").read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    target, best, kind = str(Path(path).resolve()), "", ""
    for line in mounts:
        parts = line.split()
        if len(parts) >= 3 and (target == parts[1] or target.startswith(parts[1].rstrip("/") + "/")) and len(parts[1]) >= len(best):
            best, kind = parts[1], parts[2]
    return kind in ("tmpfs", "ramfs")


def resolve(folder: Path) -> Path:
    """The folder every program works in: the folder itself, or for a company whose data is in its database the copy
    in memory, made from the database now when there is none yet (DataError / StoreError when it cannot be)."""
    folder = Path(folder)
    if is_live(folder):
        _save_at_exit(folder)
        return folder
    if not remote(folder):
        return folder
    live = live_dir(folder)
    if not is_live(live):
        materialize(folder)
    else:
        _link_disk(live, folder.resolve())             # a copy made before DISK had them
    _save_at_exit(live)
    return live


def _link_disk(live: Path, home_folder: Path) -> None:
    """DISK's folders made in the home folder (private) and linked into the copy in memory; a folder already in the
    copy (files put there before) is left as it is."""
    for name in DISK:
        target, link = home_folder / name, live / name
        if link.is_symlink() or link.exists():
            continue
        try:
            target.mkdir(mode=0o700, exist_ok=True)
            link.symlink_to(target)
        except OSError:
            pass                                       # another program linked it at the same moment


# ------------------------------------------------------------------ the copy in memory

def materialize(home_folder: Path) -> Path:
    """The copy in memory, made whole from the database (or not at all: a reader never sees half of it)."""
    _django()
    from .apps.companydata.models import CompanyFile, CompanySecret
    home_folder = Path(home_folder).resolve()
    env = read_env(home_folder / ".env")
    if not env.get("DATABASE_URL"):
        raise DataError("the home folder's .env has no DATABASE_URL", "data.no_url")
    live = live_dir(home_folder)
    live.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(live.parent, 0o700)
    with _flock(live.parent / f".{live.name}.lock"):
        if is_live(live):
            return live
        store = _store(env["DATABASE_URL"], migrate=True)
        new = live.parent / f".{live.name}.{os.getpid()}.new"
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir(mode=0o700)
        try:
            files: Dict[str, List[Any]] = {}
            with store.using():
                for rel, data, sha in store.manager(CompanyFile).every():
                    target = inside(new, rel)
                    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    _write(target, data)
                    files[rel] = [len(data), target.stat().st_mtime_ns, sha]
                secrets = store.manager(CompanySecret).every()
            theirs = {k: v for k, v in secrets.items() if safe_name(k) and k not in env}
            write_env(new / ".env", {**theirs, **env})              # our keys win over a copy of theirs
            for name in CODE:
                if (home_folder / name).exists():
                    (new / name).symlink_to(home_folder / name)
            _link_disk(new, home_folder)
            _save_state(new, {"home": str(home_folder), "files": files, "secrets": sorted(theirs),
                              "secrets_sha": _sha_of(theirs), "saved_at": time.time(), "error": ""})
            shutil.rmtree(live, ignore_errors=True)
            os.replace(new, live)
        except BaseException:
            shutil.rmtree(new, ignore_errors=True)
            raise
    return live


def inside(root: Path, rel: str) -> Path:
    """A path read from the database, only inside the company's data (never .., absolute, code or our state)."""
    parts = PurePosixPath(rel).parts
    if (not rel or rel.startswith("/") or "\\" in rel or "\0" in rel or not parts or parts[0] not in DATA
            or any(p in ("", ".", "..") for p in parts) or (len(parts) == 1) != (parts[0] in _DATA_FILES)):
        raise DataError(f"a file in the company's database that is not its data: {rel[:120]!r}", "data.unsafe_path")
    return Path(root).joinpath(*parts)


_DATA_FILES = {n for n in DATA if "." in n}          # the names that are files; the others are folders


def _scan(root: Path) -> Iterator[Tuple[str, Path]]:
    """(relative path, path) of every file of the company's data in a folder; links and temporary files left out."""
    for name in DATA:
        top = Path(root) / name
        if top.is_symlink() or not top.exists():
            continue
        if name in _DATA_FILES:
            if top.is_file():
                yield name, top
            continue
        for dirpath, dirnames, filenames in os.walk(top, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if not _temporary(d) and not Path(dirpath, d).is_symlink())
            for f in sorted(filenames):
                p = Path(dirpath, f)
                if not _temporary(f) and not p.is_symlink() and p.is_file():
                    yield p.relative_to(root).as_posix(), p


def _temporary(name: str) -> bool:
    return (name.endswith((".tmp", ".lock", ".part")) or name.startswith(("~$", ".~lock", ".env."))
            or name in ("__pycache__", ".DS_Store"))


# ------------------------------------------------------------------ saving back

_lock = threading.Lock()


def their_keys(folder: Path) -> Dict[str, str]:
    """The company's keys in a folder's .env: not ours (the home folder's .env), not the way to the data, safe."""
    folder = Path(folder)
    ours = read_env(home(folder) / ".env") if is_live(folder) else {}
    return {k: v for k, v in read_env(folder / ".env").items() if k not in ours and k not in BOOTSTRAP and safe_name(k)}


def _changes(live: Path, state: Dict[str, Any]) -> Tuple[Dict[str, List[Any]], Dict[str, Tuple[bytes, str]], List[str],
                                                         Dict[str, str], bool]:
    old = state.get("files") or {}
    files: Dict[str, List[Any]] = {}
    changed: Dict[str, Tuple[bytes, str]] = {}
    for rel, path in _scan(live):
        st = path.stat()
        known = old.get(rel)
        if known and known[0] == st.st_size and known[1] == st.st_mtime_ns:
            files[rel] = known
            continue
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        files[rel] = [len(data), st.st_mtime_ns, sha]
        if not known or known[2] != sha:
            changed[rel] = (data, sha)
    gone = [rel for rel in old if rel not in files]
    keys = their_keys(live)
    return files, changed, gone, keys, _sha_of(keys) != state.get("secrets_sha")


def sync(folder: Path) -> Dict[str, int]:
    """Save what changed in a copy in memory to the company's database (nothing to do: no connection at all)."""
    live = Path(folder)
    if not is_live(live):
        return {}
    with _lock, _flock(live / MARK / "lock"):
        state = _state(live)
        files, changed, gone, keys, keys_changed = _changes(live, state)
        if not changed and not gone and not keys_changed:
            if files != state.get("files"):
                _save_state(live, {**state, "files": files})
            return {"saved": 0, "removed": 0, "keys": 0}
        _django()                   # only now: at a command's exit with nothing to save, Django is never started
        from .apps.companydata.models import CompanyFile, CompanyFileVersion, CompanySecret
        try:
            store = _store(_url(live), migrate=False)
            with store.transaction():
                m, versions = store.manager(CompanyFile), store.manager(CompanyFileVersion)
                for rel, (data, sha) in changed.items():
                    m.put(rel, data, sha)
                    if rel in SETTINGS:
                        versions.keep(rel, data, sha)
                m.remove(gone)
                if keys_changed:
                    s = store.manager(CompanySecret)
                    s.put_many(keys)
                    s.remove([n for n in state.get("secrets") or [] if n not in keys])
        except Exception as exc:  # noqa: BLE001 — kept for status and doctor; tried again next time
            _save_state(live, {**state, "error": getattr(exc, "code", "") or type(exc).__name__})
            raise DataError(f"not saved to the company's database: {type(exc).__name__}", "data.save") from None
        _save_state(live, {**state, "files": files, "secrets": sorted(keys), "secrets_sha": _sha_of(keys),
                           "saved_at": time.time(), "error": ""})
        return {"saved": len(changed), "removed": len(gone), "keys": int(keys_changed)}


def saved(folder: Path) -> None:
    """After a write that must not wait (company.yaml, .env): to the database now; when it cannot be, the next look
    tries again (the file in memory is already the new one)."""
    if is_live(Path(folder)):
        try:
            sync(Path(folder))
        except DataError as exc:
            print(f"company data: {exc}; trying again", file=sys.stderr, flush=True)


_watching: set = set()


def keep_saving(folder: Path, every: float = EVERY) -> Optional[threading.Thread]:
    """In a long-running process (the runtime, the web pages): look for changes every `every` seconds."""
    folder = Path(folder)
    if not is_live(folder) or str(folder) in _watching:
        return None
    _watching.add(str(folder))

    def loop() -> None:
        failing = ""
        while True:
            time.sleep(every)
            try:
                sync(folder)
                failing = ""
            except Exception as exc:  # noqa: BLE001 — the database out of reach for a while: say it once
                kind = getattr(exc, "code", "") or type(exc).__name__
                if kind != failing:
                    print(f"company data: not saved to its database yet ({kind}); trying again", flush=True)
                failing = kind

    t = threading.Thread(target=loop, daemon=True, name="company-data")
    t.start()
    return t


_at_exit: set = set()


def _save_at_exit(live: Path) -> None:
    if str(live) in _at_exit:
        return
    _at_exit.add(str(live))

    def last() -> None:
        if not is_live(live):
            return
        try:
            sync(live)
        except Exception as exc:  # noqa: BLE001
            print(f"company data: {exc}; the runtime saves it when it can", file=sys.stderr, flush=True)

    atexit.register(last)


# ------------------------------------------------------------------ moving a company's data, looking at it

def adopt(home_folder: Path, url: str, replace: bool = False) -> Path:
    """Move a folder's company data into its database on the company's server (the setup's "on the company's
    server", or `agentco data connect` for a company from before): every file and key copied and checked, the home
    folder's .env left with only the way to it, the copy in memory made and checked, and only then the files removed
    from this disk. A database that already holds a company is used as it is when this folder has none (a new server
    of ours for the same company); both: DataError data.not_empty unless `replace`."""
    _django()
    from .apps.companydata.models import CompanyFile, CompanyFileVersion, CompanySecret
    home_folder = Path(home_folder).resolve()
    store = _store(url, migrate=True)
    with store.using():
        there = store.manager(CompanyFile).listing()
    here = dict(_scan(home_folder))
    if there and here and not replace:
        raise DataError("the company's database already holds a company's files", "data.not_empty")
    env = read_env(home_folder / ".env")
    keys = {k: v for k, v in env.items() if k not in BOOTSTRAP and safe_name(k)}
    sent: Dict[str, str] = {}
    if here:
        with store.transaction():
            m = store.manager(CompanyFile)
            if replace:
                m.remove(list(there))
            for rel, path in here.items():
                data = path.read_bytes()
                sent[rel] = hashlib.sha256(data).hexdigest()
                m.put(rel, data, sent[rel])
                if rel in SETTINGS:
                    store.manager(CompanyFileVersion).keep(rel, data, sent[rel])
            store.manager(CompanySecret).put_many(keys)
        with store.using():
            got = store.manager(CompanyFile).listing()
        if any((got.get(rel) or {}).get("sha256") != sha for rel, sha in sent.items()):
            raise DataError("the files in the company's database are not the ones sent", "data.verify")
    write_env(home_folder / ".env", {**{k: None for k in keys}, "DATABASE_URL": url, MODE: "database"})
    shutil.rmtree(live_dir(home_folder), ignore_errors=True)
    live = materialize(home_folder)
    for rel, sha in sent.items():
        if hashlib.sha256((live / rel).read_bytes()).hexdigest() != sha:
            raise DataError(f"the copy in memory differs from the database: {rel}", "data.verify")
    for name in DATA + ("build",):
        p = home_folder / name
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p)
        elif p.exists() or p.is_symlink():
            p.unlink()
    return live


def reload(home_folder: Path, force: bool = False) -> Path:
    """A new copy in memory from the database (after the company restored a backup at their side). Refused while the
    copy has changes not yet saved, unless `force` (they are lost)."""
    home_folder = home(Path(home_folder))
    live = live_dir(home_folder)
    if is_live(live) and not force:
        info = status(live)
        if info["unsaved"]:
            raise DataError(f"{info['unsaved']} change(s) not saved to the database yet", "data.unsaved")
    shutil.rmtree(live, ignore_errors=True)
    return materialize(home_folder)


def history(folder: Path, path: Optional[str] = None, n: int = 20) -> List[Dict[str, Any]]:
    """The saved versions of the settings, newest first: [{id, path, size, saved_at}]."""
    _django()
    from .apps.companydata.models import CompanyFileVersion
    live = _live_only(folder)
    store = _store(_url(live), migrate=False)
    with store.using():
        return store.manager(CompanyFileVersion).listing(path, n)


def restore(folder: Path, version: int) -> str:
    """A saved version of a settings file back in force: written into the copy in memory and saved (itself a new
    version, so a restore can be undone too). Returns the file's name."""
    _django()
    from .apps.companydata.models import CompanyFileVersion
    live = _live_only(folder)
    store = _store(_url(live), migrate=False)
    with store.using():
        found = store.manager(CompanyFileVersion).one(version)
    if found is None:
        raise DataError(f"no saved version {version}", "data.no_version")
    rel, data = found
    target = inside(live, rel)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    _write(tmp, data)
    os.replace(tmp, target)
    sync(live)
    return rel


def _live_only(folder: Path) -> Path:
    folder = Path(folder)
    if not is_live(folder):
        raise DataError("the company's data is in its folder here: its settings have no saved versions",
                        "data.not_remote")
    return folder


def status(folder: Path) -> Dict[str, Any]:
    """For status and doctor: where the data is, and whether the copy in memory is saved (names and counts only)."""
    folder = Path(folder)
    if not is_live(folder) and not remote(folder):
        return {"mode": "folder"}
    live = folder if is_live(folder) else live_dir(folder)
    out: Dict[str, Any] = {"mode": "database", "home": str(home(folder)), "live": str(live), "in_memory": in_memory(live)}
    if not is_live(live):
        return {**out, "ready": False}
    state = _state(live)
    files, changed, gone, _, keys_changed = _changes(live, state)
    return {**out, "ready": True, "files": len(files), "unsaved": len(changed) + len(gone) + int(keys_changed),
            "saved_at": state.get("saved_at"), "error": state.get("error") or ""}


# ------------------------------------------------------------------ helpers

_stores: Dict[str, Any] = {}
_stores_lock = threading.Lock()


def _django() -> None:
    """Django set up before a model is imported: a command reaches here before any Store has done it."""
    from .config.databases import setup
    setup()


def _store(url: str, migrate: bool):
    with _stores_lock:
        store = _stores.get(url)
        if store is None or not store.alias:
            from .runtime.store import Store
            store = _stores[url] = Store(url, migrate=migrate, pool_max=2)
        return store


def close() -> None:
    """Give back this process's connections to the company's database (tests, a command that is done)."""
    with _stores_lock:
        for store in _stores.values():
            store.close()
        _stores.clear()


def _url(live: Path) -> str:
    url = read_env(live / ".env").get("DATABASE_URL") or read_env(home(live) / ".env").get("DATABASE_URL")
    if not url:
        raise DataError("no DATABASE_URL", "data.no_url")
    return url


def _state(live: Path) -> Dict[str, Any]:
    return json.loads((Path(live) / MARK / "state.json").read_text(encoding="utf-8"))


def _save_state(live: Path, state: Dict[str, Any]) -> None:
    mark = Path(live) / MARK
    mark.mkdir(mode=0o700, exist_ok=True)
    tmp = mark / f"state.{os.getpid()}.{threading.get_ident()}.tmp"
    _write(tmp, json.dumps(state).encode("utf-8"))
    os.replace(tmp, mark / "state.json")


def _write(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def _sha_of(keys: Dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(sorted(keys.items())).encode("utf-8")).hexdigest()


@contextmanager
def _flock(path: Path) -> Iterator[None]:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if fcntl:
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        if fcntl:
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
