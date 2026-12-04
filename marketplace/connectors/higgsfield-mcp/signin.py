"""./bin/agentco signin higgsfield-mcp — the company's Higgsfield account, signed in once on the server: a link to open
on any computer, then the address the browser lands on pasted back here. --tools lists the account's tools into
<company>/higgsfield-tools.json (names, descriptions, arguments: no secrets); --check shows the balance and what an image
and a video would cost (nothing is made); --forget signs out."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any, Callable, Dict


def _tools():
    spec = importlib.util.spec_from_file_location("higgsfield_mcp_tools", Path(__file__).with_name("tools.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def web_start() -> Dict[str, Any]:
    """The Connections page's first step: the link to open, and what only the server keeps until the address comes back."""
    hf = _tools()
    client_id = hf.register_client()
    return {"module": hf, "client_id": client_id, "started": hf.start(client_id)}


def web_finish(company_dir: Path, tried: Dict[str, Any], pasted: str) -> Dict[str, Any]:
    """… and its second: the pasted address → the sign-in kept in the company's .env, and whose account it is (the plan
    and its credits; {} when Higgsfield does not say)."""
    hf = tried["module"]
    tokens = hf.finish(tried["client_id"], pasted, tried["started"])
    hf.save_tokens(company_dir, tried["client_id"], tokens, environ=False)
    hf.MODE = "real"
    account = hf.balance()
    return {} if account.get("error") else account


def web_forget(company_dir: Path) -> None:
    """Sign out from the page: the kept refresh token is revoked when it can be, and removed from the company's .env."""
    from agentco.envfile import read_env
    hf = _tools()
    env = read_env(Path(company_dir) / ".env")
    hf.forget(company_dir, env.get(hf.REFRESH_ENV), env.get(hf.CLIENT_ENV))


def main(company_dir: Path, say: Callable[..., None], ask: Callable[[str], str], tools: bool = False,
         forget: bool = False, check: bool = False) -> int:
    hf = _tools()
    try:
        if check:
            hf.MODE = "real"
            say("signin.check", report=json.dumps(hf.check(), ensure_ascii=False, indent=1)[:4000])
            return 0
        if forget:
            hf.forget(company_dir)
            say("signin.forgot")
            return 0
        if not tools:
            client_id = hf.register_client()
            started = hf.start(client_id)
            say("signin.open", url=started["url"])
            tokens = hf.finish(client_id, ask("signin.paste"), started)
            hf.save_tokens(company_dir, client_id, tokens)
            say("signin.ok")
        listed = hf.list_tools()
        out = Path(company_dir) / "higgsfield-tools.json"
        out.write_text(json.dumps(listed, ensure_ascii=False, indent=1), encoding="utf-8")
        say("signin.tools", n=len(listed), names=", ".join(t["name"] for t in listed), file=str(out))
        return 0
    except hf.SignInError as exc:
        say(exc.code, detail=exc.detail)
        return 1
