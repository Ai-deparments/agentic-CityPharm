"""Connecting the agents' model provider from the business page (docs/business-home.md → The heart).

Three ways, all by someone with settings.manage:
  - the Claude subscription: `claude auth login --claudeai` runs here, in a pseudo-terminal, as the company's own
    user; its sign-in link is shown on the page, the person signs in in their own browser and pastes the code it gives
    back. The login lands in this user's ~/.claude, which the runtime's `claude -p` uses from its next question.
  - a setup token (`claude setup-token`, made on any computer signed in to the subscription, valid a year): checked
    by one tiny call, then saved as CLAUDE_CODE_OAUTH_TOKEN; the runtime's `claude -p` gets it (llm.clean_env).
  - an API key: checked for free (Models API), then saved.
Disconnect (business.disconnect) empties the key or the token and ends this server's sign-in, so another account can
be connected.
Either way the choice goes into the company's .env (LLM_PROVIDER, and the key) through envfile.write_env: mode 600,
never in a log, an audit row or an answer. The runtime's LiveLLM picks it up with no restart. One sign-in at a time per
company; one left unfinished is dropped after LOGIN_SECONDS.
"""
from __future__ import annotations

import os
import re
import select
import struct
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

try:
    import fcntl
    import termios
except ImportError:            # Windows (a developer's machine): no pseudo-terminal, so no sign-in from the page there;
    fcntl = termios = None     # the module still loads, or every page would answer 500

LOGIN_SECONDS = 600            # a sign-in not finished in 10 minutes is dropped
LINK_SECONDS = 30              # how long `claude auth login` may take to show its link
CODE_SECONDS = 120             # how long it may take to finish once the code is pasted
_OSC8 = re.compile(rb"\x1b\]8;[^;]*;(https://[^\x07\x1b]+)")              # a terminal hyperlink: the link, unbroken
_PLAIN = re.compile(rb"https://[^\s\x07\x1b]+/oauth/authorize\?[^\s\x07\x1b]+")
_ONE_LINE = re.compile(r"^[\x21-\x7e]{1,400}$")                          # printable, no spaces or line breaks


class ConnectError(ValueError):
    """`code` is a setup_text key (cc.missing, provider.login_none …); `detail` fills its {detail}."""

    def __init__(self, code: str, detail: str = "", status: int = 400):
        super().__init__(code)
        self.code, self.detail, self.status = code, detail, status


@dataclass
class _Login:
    proc: Any                                              # subprocess.Popen: Claude Code's own sign-in
    fd: int                                                # our end of its terminal
    started: float
    out: bytearray = field(default_factory=bytearray)
    done: threading.Event = field(default_factory=threading.Event)


_LOGINS: Dict[str, _Login] = {}
_GUARD = threading.Lock()


def _read(login: _Login) -> None:
    """The child's output, until it has ended and nothing more is left to read."""
    while True:
        ready, _, _ = select.select([login.fd], [], [], 0.2)
        if ready:
            try:
                chunk = os.read(login.fd, 4096)
            except OSError:                                # Linux: EIO once the child's side is closed
                chunk = b""
            if chunk:
                login.out += chunk
                del login.out[:-262144]                    # keep the last 256 KB: the spinner never stops drawing
                continue
        if login.proc.poll() is not None:
            break
    login.done.set()


def _stop(login: _Login) -> None:
    if login.proc.poll() is None:
        login.proc.terminate()
        try:
            login.proc.wait(5)
        except subprocess.TimeoutExpired:
            login.proc.kill()
    login.done.wait(2)
    try:
        os.close(login.fd)
    except OSError:
        pass


def _link(out: bytes) -> str:
    found = _OSC8.search(out) or _PLAIN.search(out)
    url = found.group(1 if found.re is _OSC8 else 0).decode("ascii", "replace") if found else ""
    return url if "/oauth/authorize" in url else ""


def start_login(company: str, env: Dict[str, str]) -> str:
    """Start `claude auth login --claudeai` for this company (dropping one already started) and return its sign-in
    link. ConnectError cc.missing when Claude Code is not installed, cc.error when it shows no link."""
    from agentco.runtime.llm import _workdir, clean_env, find_claude
    exe = find_claude(env.get("CLAUDE_CODE_BIN"))
    if not exe:
        raise ConnectError("cc.missing")
    if fcntl is None or not hasattr(os, "openpty"):
        raise ConnectError("cc.error", "no pseudo-terminal on this system")
    cancel_login(company)
    child_env = {**clean_env(), "BROWSER": "true", "TERM": "xterm-256color", "COLUMNS": "400"}
    fd, child = os.openpty()
    try:
        fcntl.ioctl(child, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 400, 0, 0))   # wide: the link is never wrapped
    except OSError:
        pass
    try:                                                   # spawned safely from this threaded server (no Python fork)
        proc = subprocess.Popen([exe, "auth", "login", "--claudeai"], stdin=child, stdout=child, stderr=child,
                                cwd=_workdir(), env=child_env, start_new_session=True, close_fds=True)
    except OSError as exc:
        os.close(fd)
        raise ConnectError("cc.error", str(exc)[:120]) from None
    finally:
        os.close(child)
    login = _Login(proc, fd, time.monotonic())
    threading.Thread(target=_read, args=(login,), daemon=True).start()
    with _GUARD:
        _LOGINS[company] = login
    deadline = time.monotonic() + LINK_SECONDS
    while time.monotonic() < deadline:
        url = _link(bytes(login.out))
        if url:
            return url
        if login.done.wait(0.1):
            break
    url = _link(bytes(login.out))                          # the link and the end may come together
    if url and not login.done.is_set():
        return url
    cancel_login(company)
    raise ConnectError("cc.error", "Claude Code showed no sign-in link")


def finish_login(company: str, code: str) -> None:
    """Give the sign-in its code and wait for it to end. ConnectError when none was started (or it expired) or when
    the code is not one printable line; whether it worked is then the caller's check (`claude auth status`)."""
    code = (code or "").strip()
    if not _ONE_LINE.match(code):
        raise ConnectError("provider.code_bad")
    with _GUARD:
        login = _LOGINS.get(company)
    if login is None or login.done.is_set() or time.monotonic() - login.started > LOGIN_SECONDS:
        cancel_login(company)
        raise ConnectError("provider.login_none")
    os.write(login.fd, code.encode("ascii") + b"\r")
    login.done.wait(CODE_SECONDS)
    cancel_login(company)


def cancel_login(company: str) -> None:
    with _GUARD:
        login = _LOGINS.pop(company, None)
    if login is not None:
        _stop(login)


def check_key(key: str) -> str:
    """The key as typed, when it is one printable line (else ConnectError provider.key_bad)."""
    key = (key or "").strip()
    if not _ONE_LINE.match(key):
        raise ConnectError("provider.key_bad")
    return key


def check_token(token: str) -> str:
    """A setup token as pasted, when it is one printable line (else ConnectError provider.token_bad)."""
    token = (token or "").strip()
    if not _ONE_LINE.match(token):
        raise ConnectError("provider.token_bad")
    return token


def logout(env: Dict[str, str]) -> None:
    """End this server's subscription sign-in (`claude auth logout`, as the company's own user). Nothing to end, or no
    Claude Code: nothing happens."""
    from agentco.runtime.llm import _workdir, clean_env, find_claude
    exe = find_claude(env.get("CLAUDE_CODE_BIN"))
    if not exe:
        return
    try:
        subprocess.run([exe, "auth", "logout"], capture_output=True, timeout=30, env=clean_env(), cwd=_workdir())
    except (OSError, subprocess.SubprocessError):
        pass


def env_path(company_dir: Optional[Path]) -> Optional[Path]:
    return Path(company_dir) / ".env" if company_dir else None


def company_env(company_dir: Optional[Path]) -> Dict[str, str]:
    """The environment the runtime would see: this process's, then the company's .env over it."""
    from agentco.envfile import read_env
    env = dict(os.environ)
    path = env_path(company_dir)
    if path is not None and path.exists():
        env.update(read_env(path))
    return env


def save(company_dir: Optional[Path], values: Dict[str, Optional[str]]) -> None:
    from agentco.envfile import write_env
    path = env_path(company_dir)
    if path is None:
        raise ConnectError("provider.no_folder", status=503)
    write_env(path, values)


def key_name(org: Dict[str, Any]) -> str:
    return str((org.get("llm") or {}).get("api_key_env") or "ANTHROPIC_API_KEY")
