"""Fronts of an installed company: the bots and APIs people use to reach it (`agentco front …` and the setup menu).

    agentco front list
    agentco front add hr --entry hr --reach hr --label "HR bot"          a Telegram bot for HR (asks for its token)
    agentco front add ceo --entry ceo --access owner --label "CEO bot"   only the owner can use it
    agentco front add app --api --entry coo --label "Website" --acts-for "Aziz, Malika"
                                                     an HTTP API for your own app (a key is made); whom it may act for
    agentco front public app --domain api.client.uz  that API on the internet over HTTPS (agentco/public.py)
    agentco front remove hr

company.yaml keeps the settings (`fronts:`), the company's .env keeps the token or key (mode 600). The running
company picks the change up on restart. How a front works inside: runtime/api.py; the HTTP API: runtime/http_api.py.
"""

from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Any, Dict, List, Optional

from .envfile import read_env, write_env
from .switch import locked, read_company, write_company


class FrontAdminError(ValueError):
    def __init__(self, message: str, code: str, **params: Any):
        super().__init__(message)
        self.code, self.params = code, params


def _org(company_dir: Path) -> Dict[str, Any]:
    from .service import ensure_build
    return json.loads(ensure_build(company_dir).read_text(encoding="utf-8"))


def list_fronts(company_dir: Path) -> List[Dict[str, Any]]:
    """Every front with whether its token or key is in .env yet."""
    company_dir = Path(company_dir)
    org, env = _org(company_dir), read_env(company_dir / ".env")
    out = []
    for fid, fr in (org.get("fronts") or {}).items():
        var = fr.get("token_env") or fr.get("key_env")
        out.append(dict(fr, secret_env=var, ready=bool(env.get(var))))
    return out


def who(org: Dict[str, Any], agent_id: str) -> str:
    a = org["agents"].get(agent_id, {})
    return (f"{a['persona']} · " if a.get("persona") else "") + a.get("name", str(agent_id))


def front_lines(company_dir: Path, lang: str) -> List[str]:
    """The fronts as a person reads them (for `agentco front list` and the setup menu)."""
    from .setup_text import text
    t = lambda k, **kw: text(k, lang, **kw)   # noqa: E731
    org = _org(Path(company_dir))
    lines = [t("fr.title", name=org["company"]["name"])]
    for fr in list_fronts(company_dir):
        reach = t("fr.everything") if "*" in fr["reach"] else ", ".join(
            dict.fromkeys(org["agents"][x]["department"] for x in fr["reach"] if x in org["agents"]))
        lines.append("  " + t("fr.row", mark="●" if fr["ready"] else "○", id=fr["id"], kind=fr["type"], label=fr["label"],
                              entry=who(org, fr["entry"]), reach=reach, who=t("fr.owner_only") if fr["access"] == "owner" else ""))
        if fr["type"] == "api":
            acts = fr.get("acts_for") or []
            lines.append("  " + t("fr.api_acts", who=t("fr.everyone_but_owner") if acts == "*" else (", ".join(acts) or t("fr.nobody")),
                                  owner=t("yes_word") if fr.get("as_owner") else t("no_word"),
                                  approvals=t("yes_word") if fr.get("approvals") else t("no_word")))
            lines.append("  " + (t("fr.api_public", url=fr["public_url"]) if fr.get("public_url") else
                                 t("fr.api_local", host=fr.get("host"), port=fr.get("port"), id=fr["id"])))
        if not fr["ready"]:
            lines.append("  " + t("fr.no_secret", env=fr["secret_env"]))
    return lines


def port_free(host: str, port: int) -> bool:
    import socket
    with socket.socket() as s:
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def pick_api_port(data: Dict[str, Any], host: str = "127.0.0.1", start: int = 8300) -> int:
    """The first port from 8300 that no other API front of this company uses and that is free on this server."""
    used = {int(fr.get("port") or 8300) for fr in (data.get("fronts") or {}).values() if isinstance(fr, dict) and fr.get("type") == "api"}
    for port in range(start, start + 500):
        if port not in used and port_free(host, port):
            return port
    raise FrontAdminError("no free port", "fr.bad", errors=f"no free port from {start}")


def _check_plan(company_dir: Path, data: Dict[str, Any]) -> None:
    from .catalog import DEFAULT_MARKETPLACE, load_catalog
    from .resolver import resolve
    from .schema import CompanyConfig
    try:
        plan = resolve(load_catalog(DEFAULT_MARKETPLACE, company_dir=company_dir), CompanyConfig(**data))
    except ValueError as exc:                               # pydantic: a setting of the wrong kind
        raise FrontAdminError(str(exc).splitlines()[0], "fr.bad", errors=str(exc).splitlines()[0]) from None
    if plan.errors:
        raise FrontAdminError("; ".join(plan.errors), "fr.bad", errors="; ".join(plan.errors))


@locked
def add_front(company_dir: Path, fid: str, kind: str = "telegram", entry: Optional[str] = None, reach: Any = "*",
              access: str = "members", label: str = "", secret: Optional[str] = None,
              host: Optional[str] = None, port: Optional[int] = None, acts_for: Any = None, as_owner: bool = False,
              approvals: bool = False) -> Dict[str, Any]:
    """Add a front; returns it as the runtime will see it. A Telegram front needs its bot token (`secret`, checked by
    the caller with getMe); an API front gets a random key when none is given, and acts for the people in `acts_for`
    ("*" = everyone who may use it), the owner only with `as_owner`, approvals only with `approvals`. Nothing is written
    if the plan fails."""
    from .service import ensure_build
    company_dir = Path(company_dir)
    path = company_dir / "company.yaml"
    header, data = read_company(path)
    fronts = data.setdefault("fronts", {}) or {}
    data["fronts"] = fronts
    if fid == "main" or fid in fronts:
        raise FrontAdminError(f"front '{fid}' exists", "fr.exists", id=fid)
    spec: Dict[str, Any] = {"type": kind}
    if label:
        spec["label"] = label
    if entry:
        spec["entry"] = entry
    if reach and reach != "*":
        spec["reach"] = [r.strip() for r in reach.split(",") if r.strip()] if isinstance(reach, str) else list(reach)
    if access != "members":
        spec["access"] = access
    if kind == "api":
        port = port or pick_api_port(data, host or "127.0.0.1")
        spec.update({k: v for k, v in (("host", host), ("port", port)) if v})
        from .who import everyone, people_items
        if acts_for:
            spec["acts_for"] = "*" if everyone(acts_for) else people_items(acts_for)
        if as_owner:
            spec["as_owner"] = True
        if approvals:
            spec["approvals"] = True
    fronts[fid] = spec
    _check_plan(company_dir, data)
    var = f"{fid.upper().replace('-', '_')}_{'BOT_TOKEN' if kind == 'telegram' else 'API_KEY'}"
    env = read_env(company_dir / ".env")
    if kind == "telegram":
        if not secret:
            raise FrontAdminError("a bot token is needed", "fr.no_token")
        org = _org(company_dir)
        for other, fr in (org.get("fronts") or {}).items():
            if fr.get("token_env") and env.get(fr["token_env"]) == secret:
                raise FrontAdminError(f"token already used by '{other}'", "fr.same_token", other=other)
    else:
        secret = secret or secrets.token_urlsafe(32)
    write_company(path, header, data)
    write_env(company_dir / ".env", {var: secret})
    org = json.loads(ensure_build(company_dir, force=True).read_text(encoding="utf-8"))
    return org["fronts"][fid]


@locked
def set_public_url(company_dir: Path, fid: str, url: str) -> None:
    """Record the HTTPS address an API front is reached at ("" = only on this server again); agentco/public.py sets
    Caddy up for it."""
    from .service import ensure_build
    company_dir = Path(company_dir)
    path = company_dir / "company.yaml"
    header, data = read_company(path)
    spec = (data.get("fronts") or {}).get(fid)
    if not isinstance(spec, dict) or spec.get("type") != "api":
        raise FrontAdminError(f"no API front '{fid}'", "fr.missing", id=fid)
    if url:
        spec["public_url"] = url
    else:
        spec.pop("public_url", None)
    _check_plan(company_dir, data)
    write_company(path, header, data)
    ensure_build(company_dir, force=True)


@locked
def remove_front(company_dir: Path, fid: str) -> Dict[str, Any]:
    """Remove a front and its token or key. People who could use only this front are left with no front (never with
    every front); returns {"front": …, "stranded": [names]}."""
    from .service import ensure_build
    company_dir = Path(company_dir)
    if fid == "main":
        raise FrontAdminError("the main bot stays", "fr.main")
    path = company_dir / "company.yaml"
    header, data = read_company(path)
    fronts = data.get("fronts") or {}
    if fid not in fronts:
        raise FrontAdminError(f"no front '{fid}'", "fr.missing", id=fid)
    before = _org(company_dir)["fronts"].get(fid, {})
    del fronts[fid]
    if not fronts:
        data.pop("fronts", None)
    stranded = []
    for p in data.get("people") or []:
        if p.get("fronts") and fid in p["fronts"]:
            p["fronts"] = [f for f in p["fronts"] if f != fid]
            if not p["fronts"]:
                stranded.append(p.get("name", "?"))
    write_company(path, header, data)
    var = before.get("token_env") or before.get("key_env")
    if var:
        write_env(company_dir / ".env", {var: None})
    ensure_build(company_dir, force=True)
    return {"front": before, "stranded": stranded}
