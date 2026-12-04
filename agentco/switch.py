"""`agentco add` / `agentco remove`: switch anything on or off in one company.yaml, like `composer require/remove`.

    agentco add knowledge                    a package (and the packages it requires)
    agentco add hr                           a department
    agentco add taminot.category-buyer       one agent
    agentco add billz                        a connector, for every capability it provides
    agentco add knowledge --set top_k=5      with package config
    agentco remove marketing / remove savdo.visual-merch / remove knowledge

The file is edited in place (the comment block at the top is kept) and the plan is checked after every change.
Switching something off keeps its settings (limits, copies, persona, group chat): `add` brings it back exactly as it was.
"""

from __future__ import annotations

import functools
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Tuple

import yaml

try:
    import fcntl
except ImportError:                     # not on Windows: threads are still kept apart
    fcntl = None

from . import companyfile
from .catalog import Catalog


class ManageError(ValueError):
    pass


def read_company(path: Path) -> Tuple[List[str], Dict[str, Any]]:
    """company.yaml's header and the whole company: its private file's people, groups, roles and branches too."""
    return companyfile.read(path)


def write_company(path: Path, header: List[str], data: Dict[str, Any]) -> None:
    """Whole or not at all: a reader (the running company re-reads people) never sees half a file. The people, groups,
    roles and branches go to company.private.yaml, never into company.yaml (agentco/companyfile.py)."""
    companyfile.write(path, header, data)


_THREADS = threading.Lock()
_held = threading.local()


@contextmanager
def company_lock(path: Path) -> Iterator[None]:
    """One writer of company.yaml at a time, across threads and processes (people join through a running bot while
    someone runs `agentco add`): hold it from reading the file to writing it back. Re-entrant within a thread."""
    if getattr(_held, "depth", 0):
        _held.depth += 1
        try:
            yield
        finally:
            _held.depth -= 1
        return
    with _THREADS, open(Path(path).parent / ".company.yaml.lock", "a") as f:
        if fcntl:
            fcntl.flock(f, fcntl.LOCK_EX)
        _held.depth = 1
        try:
            yield
        finally:
            _held.depth = 0
            if fcntl:
                fcntl.flock(f, fcntl.LOCK_UN)


def locked(fn):
    """company_lock around a function whose first argument is the company folder."""
    @functools.wraps(fn)
    def wrapper(company_dir, *args, **kwargs):
        with company_lock(Path(company_dir) / "company.yaml"):
            return fn(company_dir, *args, **kwargs)
    return wrapper


def _value(v: str) -> Any:
    return yaml.safe_load(v)


def _dept(data: Dict[str, Any], dept: str, on_if_unlisted: bool = True) -> Dict[str, Any]:
    deps = data.setdefault("departments", {})
    cur = deps.get(dept)
    if not isinstance(cur, dict):
        cur = {"enabled": on_if_unlisted if cur is None else bool(cur), "agents": {}}
        deps[dept] = cur
    cur.setdefault("agents", {})
    return cur


def _on_by_default(cat: Catalog, data: Dict[str, Any], dept_id: str) -> bool:
    """Whether a department company.yaml does not mention is on: the industry template decides, else the catalog."""
    dept = cat.departments[dept_id]
    pack = cat.packs.get(str((data.get("company") or {}).get("industry_pack") or ""))
    return bool(dept.always_on or (pack.departments.get(dept_id, dept.default_enabled) if pack else dept.default_enabled))


def _switch(entries: Dict[str, Any], key: str, on: bool) -> None:
    """On or off, keeping the entry's settings: a client who pauses a department gets it back as it was."""
    if isinstance(entries.get(key), dict):
        entries[key]["enabled"] = on
    else:
        entries[key] = on


def add(cat: Catalog, data: Dict[str, Any], name: str, settings: List[str] = (), capability: str = None,
        mode: str = None) -> List[str]:
    """Returns what was done, one line per change."""
    done: List[str] = []
    if name in cat.packages:
        pkgs = data.setdefault("packages", {})
        todo, order = [name], []
        while todo:                                   # requirements first, like a package manager
            pid = todo.pop()
            if pid in order:
                continue
            order.insert(0, pid)
            todo += cat.packages[pid].requires
        for pid in order:
            cur = pkgs.get(pid)
            if cur is True or (isinstance(cur, dict) and cur.get("enabled", True)):
                if pid != name or not settings:
                    done.append(f"package {pid} already installed")
                    continue
            entry = cur if isinstance(cur, dict) else {}
            entry["enabled"] = True
            if pid == name and settings:
                cfg = entry.setdefault("config", {})
                for kv in settings:
                    k, _, v = kv.partition("=")
                    if k not in cat.packages[pid].config:
                        raise ManageError(f"package {pid} has no setting '{k}'. Settings: {', '.join(cat.packages[pid].config) or 'none'}")
                    cfg[k] = _value(v)
            pkgs[pid] = entry if (entry.get("config") or entry.get("grants")) else True
            done.append(f"package {pid} {cat.packages[pid].version} installed" + (" (required by " + name + ")" if pid != name else ""))
        return done
    if name in cat.departments:
        dept = cat.departments[name]
        if dept.package:
            done += add(cat, data, dept.package)
        deps = data.setdefault("departments", {})
        if isinstance(deps.get(name), dict):
            deps[name]["enabled"] = True
        else:
            deps[name] = True
        return done + [f"department {name} on"]
    if "." in name and name.split(".", 1)[0] in cat.departments:
        dept_id, agent_id = name.split(".", 1)
        agent_id = agent_id.split("#")[0]
        if agent_id not in {a.id for a in cat.departments[dept_id].agents}:
            raise ManageError(f"department {dept_id} has no agent '{agent_id}'. Agents: {', '.join(a.id for a in cat.departments[dept_id].agents)}")
        d = _dept(data, dept_id)
        d["enabled"] = True
        _switch(d["agents"], agent_id, True)
        return done + [f"agent {dept_id}.{agent_id} on (department {dept_id} on)"]
    if name in cat.connectors:
        conn = cat.connectors[name]
        if conn.package:
            done += add(cat, data, conn.package)
        caps = [capability] if capability else conn.capabilities
        if mode and mode != "off" and mode not in conn.modes:
            raise ManageError(f"connector {name} has no '{mode}' mode. Modes: {', '.join(conn.modes) or 'none yet'} (or off)")
        mode = mode or (conn.default_mode if conn.default_mode in conn.modes else
                        "mock" if "mock" in conn.modes else ("real" if "real" in conn.modes else "off"))
        for cap in caps:
            data.setdefault("connectors", {})[cap] = {"use": name, "mode": mode}
            done.append(f"connector {name} for '{cap}' in mode {mode}" + (" (not built yet: install now, connect later)" if mode == "off" else ""))
        return done
    raise ManageError(f"'{name}' is not a package, department, agent (dept.agent) or connector. "
                      f"Packages: {', '.join(sorted(cat.packages)) or 'none'}")


def remove(cat: Catalog, data: Dict[str, Any], name: str, force: bool = False) -> List[str]:
    if name in cat.packages:
        pkgs = data.get("packages") or {}
        users = [p for p in pkgs if p != name and name in cat.packages.get(p, cat.packages[name]).requires and pkgs[p] not in (False, None)]
        if users and not force:
            raise ManageError(f"{', '.join(users)} require(s) {name}. Remove them first, or use --force")
        pkgs = data.setdefault("packages", {})
        pkgs[name] = False           # explicit off: the industry template may bring it otherwise
        done = [f"package {name} removed"]
        for dept_id, dept in cat.departments.items():       # its departments go with it
            if dept.package == name and dept_id in (data.get("departments") or {}):
                data["departments"].pop(dept_id)
                done.append(f"department {dept_id} (from {name}) removed")
        return done
    if name in cat.departments:
        if cat.departments[name].always_on:
            raise ManageError(f"{name} is always installed")
        _switch(data.setdefault("departments", {}), name, False)
        return [f"department {name} off"]
    if "." in name and name.split(".", 1)[0] in cat.departments:
        dept_id, agent_id = name.split(".", 1)
        agent_id = agent_id.split("#")[0]
        if agent_id not in {a.id for a in cat.departments[dept_id].agents}:
            raise ManageError(f"department {dept_id} has no agent '{agent_id}'. Agents: {', '.join(a.id for a in cat.departments[dept_id].agents)}")
        _switch(_dept(data, dept_id, _on_by_default(cat, data, dept_id))["agents"], agent_id, False)
        return [f"agent {dept_id}.{agent_id} off"]
    if name in cat.connectors:
        done = []
        for cap, choice in (data.get("connectors") or {}).items():
            if isinstance(choice, dict) and choice.get("use") == name:
                choice["mode"] = "off"
                done.append(f"connector {name} for '{cap}' off (agents keep running without its tools)")
        return done or [f"connector {name} was not in use"]
    raise ManageError(f"'{name}' is not a package, department, agent or connector")
