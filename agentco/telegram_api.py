"""Which Bot API server a company's bots talk to (docs/fronts.md → Big files).

Telegram's cloud Bot API gives a bot files of up to 20 MB and takes uploads of up to 50 MB. A company that needs more
(the targetologist's ad videos, a long video for the montage) has Telegram's own server, telegram-bot-api, run on our
machine with --local (scripts/telegram-bot-api.sh) and named in the home folder's .env:

    TELEGRAM_API_URL=http://127.0.0.1:8081

Then every bot of the company, in every process (the runtime, the web pages, an `agentco` command), goes through it:
files up to 2000 MB both ways, and getFile answers with the file's place on this machine, copied from the disk instead
of downloaded. A bot moved there is logged out of the cloud first, once (`logOut`): a bot logged in on both gets its
updates from either, so nothing of the company may call the cloud while the setting is there. Only a server on this
machine: its files are read from this machine's disk.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple
from urllib.parse import urlsplit

from .envfile import read_env

NAME = "TELEGRAM_API_URL"
CLOUD = "https://api.telegram.org"
CLOUD_FILE_LIMIT = 20 * 1024 * 1024       # what the cloud gives a bot (getFile)
CLOUD_UPLOAD_LIMIT = 50 * 1024 * 1024     # what the cloud takes from a bot (sendVideo, sendDocument)
LOCAL_LIMIT = 2000 * 1024 * 1024          # a server of our own with --local: both ways
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
GET_FILE_WAIT = 900                       # seconds: a local server answers getFile once the whole file is on its disk
_company_env: Dict[str, Tuple[int, str]] = {}


class ApiUrlError(ValueError):
    pass


class TooBig(ValueError):
    """A file larger than the bot may take: `size` bytes against `limit`."""

    def __init__(self, size: int, limit: int):
        super().__init__(f"larger than {limit // (1024 * 1024)} MB")
        self.size, self.limit = size, limit


def checked(raw: Any) -> str:
    """The setting as a root address ('' = Telegram's cloud). Only http(s) to this machine itself, with no path, user
    or query: anything else is refused (ApiUrlError), never quietly taken for the cloud."""
    value = str(raw or "").strip().rstrip("/")
    if not value:
        return ""
    try:
        parts = urlsplit(value)
        host, _ = parts.hostname, parts.port
    except ValueError:
        host, parts = None, None
    if (parts is None or parts.scheme not in ("http", "https") or host not in LOCAL_HOSTS or parts.path
            or parts.query or parts.fragment or parts.username or parts.password):
        raise ApiUrlError(f"{NAME} must name a Bot API server on this machine: http://127.0.0.1:<port>")
    return value


def _from_company() -> Optional[str]:
    """The setting in the company's .env (COMPANY_DIR), read again when the file changes: the web pages' process has
    the company's keys only there."""
    folder = os.environ.get("COMPANY_DIR")
    if not folder:
        return None
    path = Path(folder) / ".env"
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return None
    hit = _company_env.get(str(path))
    if hit is None or hit[0] != stamp:
        hit = (stamp, read_env(path).get(NAME, ""))
        _company_env[str(path)] = hit
    return hit[1]


def configured(env: Optional[Mapping[str, str]] = None) -> str:
    """The server named for this company ('' = the cloud): from `env` when it says (the seller pages pass the company's
    .env), else this process's environment (the runtime, a command), else the company's .env."""
    for source in ((env or {}).get(NAME), os.environ.get(NAME)):
        if source is not None:
            return checked(source)
    return checked(_from_company())


def root(env: Optional[Mapping[str, str]] = None) -> str:
    return configured(env) or CLOUD


def local(env: Optional[Mapping[str, str]] = None) -> bool:
    """Do this company's bots go through a server of our own (--local)?"""
    return bool(configured(env))


def file_limit(env: Optional[Mapping[str, str]] = None) -> int:
    """The largest file a bot is given (getFile)."""
    return LOCAL_LIMIT if local(env) else CLOUD_FILE_LIMIT


def upload_limit(env: Optional[Mapping[str, str]] = None) -> int:
    """The largest file a bot may send."""
    return LOCAL_LIMIT if local(env) else CLOUD_UPLOAD_LIMIT


def method_url(token: str, method: str, env: Optional[Mapping[str, str]] = None) -> str:
    return f"{root(env)}/bot{token}/{method}"


def file_url(token: str, path: str, env: Optional[Mapping[str, str]] = None) -> str:
    return f"{root(env)}/file/bot{token}/{path}"


def on_disk(path: Any, env: Optional[Mapping[str, str]] = None) -> bool:
    """Is getFile's file_path the file's place on this machine? (a server of our own answers so)"""
    return local(env) and os.path.isabs(str(path or ""))


def copy_local(path: str, dest: Path, limit: int) -> int:
    """A file the server of our own keeps, put at `dest` without holding it in memory: a second name for the same file
    on the same disk (the server runs as the company's user: a 2 GB video in a moment, its space taken once; the
    server's own name goes after its hours, ours stays), else copied. Its size. TooBig when it is larger than
    `limit`, OSError when it is not a plain file there. Never says where it was: its folder is named after the bot's
    token."""
    src = Path(path)
    if src.is_symlink() or not src.is_file():
        raise FileNotFoundError("the Bot API server's file is not there")
    size = src.stat().st_size
    if size > limit:
        raise TooBig(size, limit)
    try:
        Path(dest).unlink(missing_ok=True)
        os.link(src, dest)
        return size
    except OSError:
        pass                                          # another disk, or not ours to link: a copy
    with open(src, "rb") as given, open(dest, "wb") as out:
        shutil.copyfileobj(given, out, 1024 * 1024)
    return size


def read_local(path: str, limit: int) -> bytes:
    src = Path(path)
    if src.is_symlink() or not src.is_file():
        raise FileNotFoundError("the Bot API server's file is not there")
    if src.stat().st_size > limit:
        raise TooBig(src.stat().st_size, limit)
    return src.read_bytes()


def adopt(company_dir: Path) -> None:
    """For an `agentco` command working on a company: its Bot API server for every Telegram call the command makes
    (a check of the bot, a group left), so no command logs a moved bot back into the cloud."""
    if NAME not in os.environ:
        value = read_env(Path(company_dir) / ".env").get(NAME)
        if value:
            os.environ[NAME] = value
