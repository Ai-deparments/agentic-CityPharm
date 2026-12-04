"""hh's official API, read-only (https://api.hh.ru/openapi/redoc, read 23.11.2026).

Every call goes through `HhClient._send`, which allows only:
  GET    any API path (reads),
  POST   https://api.hh.ru/token          (exchanging the sign-in code, renewing the access token),
  DELETE https://api.hh.ru/oauth/token    (`hrapp hh logout --revoke`: the token itself, on hh's side).
Nothing that invites, writes to a candidate, changes a response's state, publishes or spends is ever sent; parameters
that would spend (a resume's contacts) or mark a response as read (topic_id) are refused before sending.

Pacing (hh publishes no numbers; it answers 429 when asked too often): at most HH_RATE_PER_SEC requests a second
(default 2) and HH_DAILY_LIMIT a day (default 2000), counted in COMPANY_DIR/hh_usage.json under a file lock, so the web,
the bots and the scheduler share them. A 429 waits Retry-After (≤ 30 s) and tries again, twice at most.

The access token is renewed with the refresh token only once it has expired (hh refuses earlier, and a refresh token
works once), under the token file's lock, so two processes never spend the same refresh token. No token, code, secret
or verifier ever reaches an error, a log line or the screen: `scrub` takes them out of anything hh says back.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
import time
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional

log = logging.getLogger("hrapp.hh")

API = "https://api.hh.ru"
TOKEN_URL = f"{API}/token"
REVOKE_URL = f"{API}/oauth/token"
SITE_HOST = "hh.uz"                # links in answers point to hh.uz
UZBEKISTAN = "97"
APP = "HrApp/1.0"
TOKENS_FILE = "hh_tokens.json"
USAGE_FILE = "hh_usage.json"
# parameters never sent: they spend the company's paid contacts or change what hh shows people
REFUSED_PARAMS = {"with_contact": "it opens a resume's contacts and spends one of the company's paid contacts",
                  "topic_id": "it marks a response as read",
                  "with_creds": "not needed for reading"}
MAX_RETRY_WAIT = 30.0
RETRIES_429 = 2
ENV_KEYS = ("HH_CLIENT_ID", "HH_CLIENT_SECRET", "HH_REDIRECT_URI", "HH_USER_AGENT_CONTACT", "HH_RATE_PER_SEC",
            "HH_DAILY_LIMIT", "HH_AUTH_SITE", "HH_TOKEN_SOURCE", "HH_RAUF_DB", "HH_RAUF_FLAGS")
# what stays in the tokens file when hh refuses a renewal: who was connected, by whom (never a token)
KEEP_ON_REFUSAL = ("employer", "manager_id", "is_employer", "connected_at", "connected_by")
TOKEN_SOURCES = ("own", "rauf")          # own: `hrapp hh login`; rauf: the company's rauf system's sign-in, read-only


class HhError(RuntimeError):
    """kind: not_configured | not_connected | no_access | rate_limited | daily_limit | refused | http | network |
    oauth | bad_answer. The message is already scrubbed of secrets."""

    def __init__(self, kind: str, message: str, status: Optional[int] = None, retry_after: Optional[float] = None):
        super().__init__(message)
        self.kind, self.status, self.retry_after = kind, status, retry_after

    def as_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"error": str(self), "kind": self.kind}
        if self.status is not None:
            out["status"] = self.status
        if self.kind == "no_access":
            out["needs_access"] = True
        if self.retry_after is not None:
            out["retry_after"] = self.retry_after
        return out


# ------------------------------------------------------------------ settings

def _company_env(company_dir: Optional[Path]) -> Dict[str, str]:
    if not company_dir:
        return {}
    try:
        from ..envfile import read_env
        return read_env(Path(company_dir) / ".env")
    except Exception:                                   # an unreadable .env: the process environment still counts
        return {}


@dataclass
class Settings:
    company_dir: Optional[Path]
    client_id: str = ""
    client_secret: str = ""
    redirect_uri: str = ""
    contact: str = ""
    rate_per_sec: float = 2.0
    daily_limit: int = 2000
    auth_site: str = "hh.ru"
    token_source: str = "own"
    rauf_db: str = ""
    rauf_flags: str = ""

    @classmethod
    def load(cls, company_dir: Optional[Path] = None, env: Optional[Dict[str, str]] = None) -> "Settings":
        """The company's .env read now, over the process environment (systemd's EnvironmentFile is that same file, read
        once at start): keys saved on the HR page (Sozlamalar → hh.uz) count at once, without a restart. A key the
        file does not set still comes from the process environment."""
        folder = Path(company_dir) if company_dir else (Path(os.environ["COMPANY_DIR"]) if os.environ.get("COMPANY_DIR")
                                                         else None)
        source = os.environ if env is None else env
        merged = {k: v for k, v in source.items() if k in ENV_KEYS and str(v).strip()}
        merged.update({k: v for k, v in _company_env(folder).items() if k in ENV_KEYS and str(v).strip()})

        def num(key: str, default: float) -> float:
            try:
                return float(merged.get(key) or default)
            except ValueError:
                return default
        return cls(company_dir=folder, client_id=merged.get("HH_CLIENT_ID", "").strip(),
                   client_secret=merged.get("HH_CLIENT_SECRET", "").strip(),
                   redirect_uri=merged.get("HH_REDIRECT_URI", "").strip(),
                   contact=merged.get("HH_USER_AGENT_CONTACT", "").strip(),
                   rate_per_sec=max(0.1, min(num("HH_RATE_PER_SEC", 2.0), 5.0)),
                   daily_limit=max(1, int(num("HH_DAILY_LIMIT", 2000))),
                   auth_site=(merged.get("HH_AUTH_SITE") or "hh.ru").strip(),
                   token_source=_source(merged.get("HH_TOKEN_SOURCE")),
                   rauf_db=(merged.get("HH_RAUF_DB") or "").strip(),
                   rauf_flags=(merged.get("HH_RAUF_FLAGS") or "").strip())

    @property
    def borrowed(self) -> bool:
        """The token is rauf's (read-only): no login, no renewal, no revoke here."""
        return self.token_source == "rauf"

    def user_agent(self) -> str:
        """`HrApp/1.0 (contact)`: hh asks for the app and a developer's contact; none by default."""
        contact = "".join(ch for ch in self.contact if ch.isprintable() and ch not in "()\r\n")[:80].strip()
        return f"{APP} ({contact})" if contact else APP

    def secrets(self) -> List[str]:
        return [s for s in (self.client_secret, self.client_id) if s]

    def missing(self) -> List[str]:
        if self.borrowed:                            # rauf signs in and renews; this HR only reads its token
            return []
        return [k for k, v in (("HH_CLIENT_ID", self.client_id), ("HH_CLIENT_SECRET", self.client_secret),
                               ("HH_REDIRECT_URI", self.redirect_uri)) if not v]


def _source(value: Optional[str]) -> str:
    v = (value or "own").strip().lower()
    if v not in TOKEN_SOURCES:
        raise HhError("not_configured", "HH_TOKEN_SOURCE: " + " | ".join(TOKEN_SOURCES))
    return v


def scrub(text: Any, secrets: List[str]) -> str:
    out = str(text or "")
    for s in sorted({s for s in secrets if s and len(s) >= 4}, key=len, reverse=True):
        out = out.replace(s, "***")
    return out


# ------------------------------------------------------------------ files: tokens and usage (mode 600, locked)

def write_private(path: Path, data: Dict[str, Any]) -> None:
    """Atomically, readable by its owner only (600), never through a world-readable moment."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    os.chmod(path, 0o600)


def read_json(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


@contextlib.contextmanager
def file_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX)
        except ImportError:                              # pragma: no cover - not POSIX
            pass
        yield
    finally:
        os.close(fd)


class TokenStore:
    def __init__(self, company_dir: Optional[Path]):
        if not company_dir:
            raise HhError("not_configured", "COMPANY_DIR is not set: the company's folder is needed to keep hh's tokens")
        self.dir = Path(company_dir)
        self.path = self.dir / TOKENS_FILE

    def load(self) -> Dict[str, Any]:
        return read_json(self.path)

    def save(self, data: Dict[str, Any]) -> None:
        write_private(self.path, data)

    def clear(self) -> bool:
        if self.path.exists():
            self.path.unlink()
            return True
        return False

    def lock(self):
        return file_lock(self.dir / ".hh_tokens.lock")


class Usage:
    """≤ rate a second and ≤ daily a day, for every process of the company (one file, one lock)."""

    def __init__(self, company_dir: Optional[Path], rate: float, daily: int, clock: Callable[[], float],
                 sleep: Callable[[float], None], today: Callable[[], str]):
        self.dir = Path(company_dir) if company_dir else None
        self.rate, self.daily, self.clock, self.sleep, self.today = rate, daily, clock, sleep, today
        self._mem: Dict[str, Any] = {}

    def take(self) -> None:
        lock = file_lock(self.dir / ".hh_usage.lock") if self.dir else contextlib.nullcontext()
        with lock:
            data = read_json(self.dir / USAGE_FILE) if self.dir else self._mem
            day = self.today()
            if data.get("day") != day:
                data = {"day": day, "count": 0, "last": data.get("last", 0.0)}
            if int(data.get("count", 0)) >= self.daily:
                raise HhError("daily_limit", f"hh: today's limit of {self.daily} requests is used up (HH_DAILY_LIMIT); "
                                             "it starts again tomorrow")
            wait = float(data.get("last", 0.0)) + 1.0 / self.rate - self.clock()
            if wait > 0:
                self.sleep(min(wait, 1.0 / self.rate))
            data["last"] = self.clock()
            data["count"] = int(data.get("count", 0)) + 1
            if self.dir:
                write_private(self.dir / USAGE_FILE, data)
            else:
                self._mem = data

    def today_count(self) -> int:
        data = read_json(self.dir / USAGE_FILE) if self.dir else self._mem
        return int(data.get("count", 0)) if data.get("day") == self.today() else 0


# ------------------------------------------------------------------ the client

def _hh_errors(r) -> List[Dict[str, Any]]:
    try:
        data = r.json()
    except ValueError:
        return []
    errs = data.get("errors") if isinstance(data, dict) else None
    out = [e for e in errs if isinstance(e, dict)] if isinstance(errs, list) else []
    if isinstance(data, dict) and data.get("error"):           # /token answers OAuth style
        out.append({"type": "oauth", "value": data.get("error"), "description": data.get("error_description")})
    return out


@dataclass
class HhClient:
    settings: Settings
    http: Any = None                                    # an httpx.Client (tests give one with a MockTransport)
    clock: Callable[[], float] = time.time
    sleep: Callable[[float], None] = time.sleep
    today: Callable[[], str] = field(default=lambda: date.today().isoformat())

    def __post_init__(self) -> None:
        if self.http is None:
            import httpx
            self.http = httpx.Client(timeout=20)
        self.usage = Usage(self.settings.company_dir, self.settings.rate_per_sec, self.settings.daily_limit,
                           self.clock, self.sleep, self.today)
        if self.settings.borrowed and own_connected(self.settings.company_dir):
            # the company connected its own employer sign-in on the HR page (hh.uz ulash): it is used, rauf's is not
            self.settings = replace(self.settings, token_source="own")
        if self.settings.borrowed:
            from .rauf import DEFAULT_DB, RaufTokenStore
            self.tokens: Any = RaufTokenStore(self.settings.rauf_db or DEFAULT_DB)
        else:
            self.tokens = TokenStore(self.settings.company_dir) if self.settings.company_dir else None
        self._secrets_seen: List[str] = []

    # ---------------------------------------------------------------- secrets never leave
    def _secrets(self) -> List[str]:
        tok = self.tokens.load() if self.tokens else {}
        return self.settings.secrets() + [tok.get("access_token", ""), tok.get("refresh_token", "")] + self._secrets_seen

    def _say(self, r) -> str:
        errs = _hh_errors(r)
        said = "; ".join(":".join(str(e.get(k)) for k in ("type", "value") if e.get(k)) for e in errs)
        return scrub(said or f"HTTP {r.status_code}", self._secrets())[:200]

    # ---------------------------------------------------------------- the one door
    def _send(self, method: str, url: str, *, params: Optional[Dict[str, Any]] = None,
              data: Optional[Dict[str, str]] = None, bearer: Optional[str] = None):
        method = method.upper()
        allowed = method == "GET" and url.startswith(API + "/") or (method == "POST" and url == TOKEN_URL) \
            or (method == "DELETE" and url == REVOKE_URL)
        if not allowed:
            raise HhError("refused", f"hh: {method} {url.replace(API, '')} is not allowed here (read-only connector)")
        bad = next((k for k in (params or {}) if k in REFUSED_PARAMS), None)
        if bad:
            raise HhError("refused", f"hh: '{bad}' is not used here: {REFUSED_PARAMS[bad]}")
        headers = {"HH-User-Agent": self.settings.user_agent(), "User-Agent": self.settings.user_agent(),
                   "Accept": "application/json"}
        if bearer:
            headers["Authorization"] = f"Bearer {bearer}"
        import httpx
        attempt = 0
        while True:
            self.usage.take()
            try:
                r = self.http.request(method, url, params=params, data=data, headers=headers)
            except httpx.HTTPError as exc:
                log.warning("hh %s %s: no answer (%s)", method, url.replace(API, ""), type(exc).__name__)
                raise HhError("network", f"hh did not answer ({type(exc).__name__})") from None
            log.info("hh %s %s -> %s", method, url.replace(API, ""), r.status_code)
            if r.status_code != 429:
                return r
            retry = r.headers.get("Retry-After")
            try:
                wait = float(retry) if retry is not None else 2.0 ** attempt
            except ValueError:
                wait = 2.0 ** attempt
            if attempt >= RETRIES_429 or wait > MAX_RETRY_WAIT:
                raise HhError("rate_limited", f"hh asks to slow down (429: {self._say(r)}); try again later",
                              429, wait)
            attempt += 1
            self.sleep(wait)

    # ---------------------------------------------------------------- OAuth
    def exchange_code(self, code: str, redirect_uri: str, verifier: Optional[str] = None) -> Dict[str, Any]:
        s = self.settings
        if s.missing():
            raise HhError("not_configured", "hh: missing in .env: " + ", ".join(s.missing()))
        self._secrets_seen += [code] + ([verifier] if verifier else [])
        form = {"grant_type": "authorization_code", "client_id": s.client_id, "client_secret": s.client_secret,
                "code": code, "redirect_uri": redirect_uri}
        if verifier:
            form["code_verifier"] = verifier
        r = self._send("POST", TOKEN_URL, data=form)
        if r.status_code != 200:
            raise HhError("oauth", f"hh did not give a token ({r.status_code}: {self._say(r)}). The code works once and "
                                   "only for a few minutes: run `hrapp hh login` again", r.status_code)
        return self._keep(r, {})

    def _keep(self, r, old: Dict[str, Any]) -> Dict[str, Any]:
        try:
            got = r.json()
        except ValueError:
            raise HhError("bad_answer", "hh's token answer is not JSON") from None
        if not got.get("access_token"):
            raise HhError("bad_answer", "hh's token answer has no access token")
        now = self.clock()
        data = dict(old, access_token=got["access_token"], refresh_token=got.get("refresh_token") or old.get("refresh_token"),
                    expires_at=now + float(got.get("expires_in") or 0), obtained_at=now)
        self._secrets_seen += [data["access_token"], data.get("refresh_token") or ""]
        if self.tokens:
            self.tokens.save(data)
        return data

    def refresh(self, seen_access: Optional[str] = None) -> Dict[str, Any]:
        """A new pair from the refresh token (once the access token expired). Under the lock: if another process
        already renewed it, its pair is used."""
        if not self.tokens:
            raise HhError("not_configured", "COMPANY_DIR is not set")
        if getattr(self.tokens, "read_only", False):
            raise HhError("not_connected", self.tokens.expired_message())
        with self.tokens.lock():
            cur = self.tokens.load()
            if not cur.get("refresh_token"):
                raise HhError("not_connected", "hh is not connected: run `hrapp hh login`")
            if seen_access and cur.get("access_token") != seen_access:
                return cur                               # another process renewed it meanwhile
            r = self._send("POST", TOKEN_URL, data={"grant_type": "refresh_token",
                                                    "refresh_token": cur["refresh_token"]})
            if r.status_code == 200:
                return self._keep(r, cur)
            said = self._say(r)
            if "not expired" in said or "not_expired" in said:
                return cur                               # clocks differ: the current one still works
            # hh refused the renewal (revoked, the password changed, a refresh token spent elsewhere): the pair is
            # useless now; what is kept says who was connected and why HR must connect again (the HR page shows it)
            kept = {k: cur[k] for k in KEEP_ON_REFUSAL if k in cur}
            self.tokens.save(dict(kept, problem=said[:120], problem_at=self.clock()))
            raise HhError("not_connected", f"hh refused to renew the sign-in ({r.status_code}: {said}): "
                                           "run `hrapp hh login` again", r.status_code)

    def revoke(self) -> bool:
        if getattr(self.tokens, "read_only", False):
            raise HhError("refused", "hh: the sign-in belongs to rauf; revoking it here would break rauf")
        tok = self.tokens.load() if self.tokens else {}
        if not tok.get("access_token"):
            return False
        r = self._send("DELETE", REVOKE_URL, bearer=tok["access_token"])
        return r.status_code in (200, 204)

    # ---------------------------------------------------------------- reads
    def _access(self) -> Optional[str]:
        tok = self.tokens.load() if self.tokens else {}
        if tok.get("access_token"):
            if tok.get("expires_at") and self.clock() >= float(tok["expires_at"]):
                tok = self.refresh(tok["access_token"])
            return tok["access_token"]
        return None                                      # only a signed-in manager's token: no static token

    def connected(self) -> bool:
        return bool((self.tokens.load() if self.tokens else {}).get("access_token"))

    def get(self, path: str, params: Optional[Dict[str, Any]] = None, auth: bool = True) -> Any:
        if not path.startswith("/") or ".." in path or "?" in path:
            raise HhError("refused", "hh: a path of the API only")
        params = dict(params or {}, host=SITE_HOST)
        bearer = self._access() if auth else None
        if auth and not bearer:
            raise HhError("not_connected", "hh.uz is not connected yet: run `hrapp hh login` on the server")
        r = self._send("GET", API + path, params=params, bearer=bearer)
        if r.status_code in (401, 403) and bearer and self.tokens and self.tokens.load().get("refresh_token"):
            values = {str(e.get("value")) for e in _hh_errors(r)}
            if "token_expired" in values:
                bearer = self.refresh(bearer)["access_token"]
                r = self._send("GET", API + path, params=params, bearer=bearer)
        if r.status_code in (401, 403):
            values = {str(e.get("value")) for e in _hh_errors(r)}
            if values & {"token_revoked", "bad_authorization", "token_expired", "user_auth_expected"}:
                if getattr(self.tokens, "read_only", False):
                    raise HhError("not_connected", self.tokens.expired_message(), r.status_code)
                raise HhError("not_connected", f"hh: the sign-in is no longer valid ({self._say(r)}): run "
                                               "`hrapp hh login` again", r.status_code)
            raise HhError("no_access", f"hh refused this read ({r.status_code}: {self._say(r)}): it needs the employer's "
                                       "access (for resumes, hh's paid access to the resume database)", r.status_code)
        if r.status_code == 404:
            raise HhError("http", "hh: not found", 404)
        if r.status_code >= 400:
            raise HhError("http", f"hh answered {r.status_code}: {self._say(r)}", r.status_code)
        try:
            return r.json()
        except ValueError:
            raise HhError("bad_answer", "hh answered with something that is not JSON") from None

    def me(self) -> Dict[str, Any]:
        return self.get("/me")

    def employer_id(self) -> str:
        tok = self.tokens.load() if self.tokens else {}
        emp = (tok.get("employer") or {}).get("id")
        if emp:
            return str(emp)
        emp = ((self.me() or {}).get("employer") or {}).get("id")
        if not emp:
            raise HhError("no_access", "hh: this account is not an employer's manager (no employer in /me)")
        return str(emp)

    def active_vacancies(self, text: Optional[str] = None, per_page: int = 20, page: int = 0,
                         all_accessible: bool = True) -> Dict[str, Any]:
        params: Dict[str, Any] = {"per_page": min(int(per_page or 20), 100), "page": max(int(page or 0), 0)}
        if text:
            params["text"] = text
        if all_accessible:
            params["all_accessible"] = "true"
        return self.get(f"/employers/{self.employer_id()}/vacancies/active", params)

    def negotiation_collections(self, vacancy_id: str) -> Dict[str, Any]:
        return self.get("/negotiations", {"vacancy_id": _id(vacancy_id)})

    def negotiations(self, vacancy_id: str, collection: str = "response", per_page: int = 20, page: int = 0,
                     **filters: Any) -> Dict[str, Any]:
        params = {"vacancy_id": _id(vacancy_id), "per_page": min(int(per_page or 20), 50), "page": max(int(page or 0), 0)}
        params.update({k: v for k, v in filters.items() if v not in (None, "")})
        return self.get(f"/negotiations/{_id(collection)}", params)

    def resume(self, resume_id: str) -> Dict[str, Any]:
        """One resume WITHOUT contacts (hh's `actions` links that open them are never followed). A resume found by
        searching the database counts toward hh's daily view limit; one from a response does not spend a contact."""
        return self.get(f"/resumes/{_id(resume_id)}")

    def search_resumes(self, **params: Any) -> Dict[str, Any]:
        params = {k: v for k, v in params.items() if v not in (None, "")}
        params["per_page"] = min(int(params.get("per_page") or 10), 50)
        return self.get("/resumes", params)

    def search_vacancies(self, **params: Any) -> Dict[str, Any]:
        params = {k: v for k, v in params.items() if v not in (None, "")}
        params["per_page"] = min(int(params.get("per_page") or 10), 100)
        return self.get("/vacancies", params)


def _id(value: Any) -> str:
    v = str(value or "").strip()
    if not v or not all(ch.isalnum() or ch in "-_" for ch in v) or len(v) > 64:
        raise HhError("refused", "hh: an id is letters, digits, '-' or '_'")
    return v


def own_connected(company_dir: Optional[Path]) -> bool:
    """The company's own employer sign-in is kept here (COMPANY_DIR/hh_tokens.json has an access token)."""
    return bool(company_dir) and bool(read_json(Path(company_dir) / TOKENS_FILE).get("access_token"))


def client_for(company_dir: Optional[Path] = None, **kw: Any) -> HhClient:
    return HhClient(Settings.load(company_dir), **kw)
