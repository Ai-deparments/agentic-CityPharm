"""Licenses: what a company paid for, signed by us and checked wherever it runs (docs/licenses.md).

    ./bin/agentco license keygen                       once, on our machine: the signing key
    ./bin/agentco license issue --until 2026-11-01     a license for exactly what the company has switched on now
    ./bin/agentco license show                         what it covers, until when, and what it leaves out
    ./bin/agentco license install FILE                 on the company's server: put the license we sent in place

Our private key signs (Ed25519). It stays in the vendor folder on our machine (~/.agentco-vendor, mode 600) and never
goes into a repository; only its public half ships with the platform (agentco/license_keys.txt). So every install can
check a license and none can make one.

No public key in the platform (development): nothing is checked and everything runs. With one:
- a company starts only with a valid license made for it;
- the plan runs only what the license covers and says what it left out; the engine refuses an agent the license does
  not cover, so editing the build changes nothing;
- after `valid_until` come `grace_days` with a daily reminder to the owner; then the company stops answering (people
  are told whom to contact) until a renewal is installed, which the engine picks up without a restart.

A deterrent, not DRM: the code runs on the client's server and can be changed there. It makes the deal explicit, and
running what was not paid for a deliberate act.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import time
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

FORMAT = 1
FILE = "license.json"                                         # in the company folder, next to company.yaml
KEYS_FILE = Path(__file__).resolve().parent / "license_keys.txt"
SIGNING_KEY = "signing-key.pem"
DEFAULT_GRACE = 7
SOON_DAYS = 7                                                 # the owner is reminded daily from this many days before the end
STOP_CODES = {"ended": "license_ended", "not_covered": "license_not_covered", "missing": "license_invalid",
              "invalid": "license_invalid"}


class LicenseError(ValueError):
    """A license that cannot be used. code: missing | format | untrusted | tampered | company | no_key | key_exists."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


class LicenseStop(RuntimeError):
    """The engine refuses to run. code: ended | missing | invalid | not_covered; `values` fill the person's message."""

    def __init__(self, code: str, **values: Any):
        super().__init__(f"not allowed by the company's license ({code})")
        self.code, self.values = code, values


def vendor_dir() -> Path:
    """Our own folder on our machine: the signing key and the price list. Never a repository (AGENTCO_VENDOR_DIR moves it)."""
    return Path(os.environ.get("AGENTCO_VENDOR_DIR") or Path.home() / ".agentco-vendor").expanduser()


def keys_file() -> Path:
    return Path(os.environ.get("AGENTCO_LICENSE_KEYS") or KEYS_FILE)


def trusted_keys() -> Dict[str, bytes]:
    """Key id → raw Ed25519 public key: the keys whose licenses this platform accepts."""
    keys: Dict[str, bytes] = {}
    path = keys_file()
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            parts = line.split("#", 1)[0].split()
            if len(parts) >= 2:
                keys[parts[0]] = base64.b64decode(parts[1])
    return keys


def enforced() -> bool:
    """Whether this platform checks licenses at all: only once our public key is in it."""
    return bool(trusted_keys())


def key_id(public: bytes) -> str:
    return "k-" + hashlib.sha256(public).hexdigest()[:12]


def _canonical(payload: Dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


# ------------------------------------------------------------------ our side: the key and signing

def keygen(label: str = "") -> Tuple[str, Path]:
    """Make our signing key (once) and trust its public half in this platform checkout. Returns (key id, key file)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    folder = vendor_dir()
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    path = folder / SIGNING_KEY
    if path.exists():
        raise LicenseError(f"{path} already exists: one key signs every license", "key_exists")
    private = Ed25519PrivateKey.generate()
    pem = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)        # readable by us only, from the first byte
    with os.fdopen(fd, "wb") as f:
        f.write(pem)
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    kid = key_id(public)
    with keys_file().open("a", encoding="utf-8") as f:
        f.write(f"{kid} {base64.b64encode(public).decode()}  # {label or 'signing key'}, {date.today().isoformat()}\n")
    return kid, path


def _private_key(path: Optional[Path] = None):
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    path = Path(path) if path else vendor_dir() / SIGNING_KEY
    if not path.exists():
        raise LicenseError(f"no signing key at {path}", "no_key")
    return load_pem_private_key(path.read_bytes(), password=None)


def sign(payload: Dict[str, Any], key_path: Optional[Path] = None) -> Dict[str, Any]:
    from cryptography.hazmat.primitives import serialization
    private = _private_key(key_path)
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    payload = dict(payload, key=key_id(public))
    return {"format": FORMAT, "payload": payload, "signature": base64.b64encode(private.sign(_canonical(payload))).decode()}


def entitlements(plan, catalog) -> Dict[str, Any]:
    """Exactly what a plan has switched on: each department with its agents ("*" for leadership, which every company
    has), how many copies of an agent run (branches, categories), and the packages."""
    departments: Dict[str, Any] = {}
    copies: Dict[str, int] = {}
    for full in plan.agents:
        base = full.split("#")[0]
        dept, local = base.split(".", 1)
        if local not in departments.setdefault(dept, []):
            departments[dept].append(local)
        copies[base] = copies.get(base, 0) + 1
    return {"departments": {d: "*" if catalog.departments[d].always_on else sorted(a) for d, a in sorted(departments.items())},
            "copies": {k: v for k, v in sorted(copies.items()) if v > 1},
            "packages": sorted(plan.packages)}


def issue(plan, catalog, until: date, grace_days: int = DEFAULT_GRACE, customer: str = "", contact: str = "",
          key_path: Optional[Path] = None, today: Optional[date] = None) -> Dict[str, Any]:
    """A signed license for exactly what `plan` has switched on, valid until `until` (inclusive)."""
    today = today or date.today()
    if until < today:
        raise LicenseError(f"{until} is in the past", "format")
    payload = {"id": f"{plan.company['id']}-{today:%Y%m%d}-{secrets.token_hex(3)}", "company": plan.company["id"],
               "customer": customer or plan.company["name"], "issued": today.isoformat(),
               "valid_until": until.isoformat(), "grace_days": int(grace_days), "contact": contact,
               **entitlements(plan, catalog)}
    doc = sign(payload, key_path)
    verify(doc)                       # a key the platform does not trust makes a license that works nowhere: say so now
    return doc


# ------------------------------------------------------------------ everywhere: checking

@dataclass
class License:
    payload: Dict[str, Any]

    @property
    def id(self) -> str:
        return str(self.payload["id"])

    @property
    def company(self) -> str:
        return str(self.payload["company"])

    @property
    def customer(self) -> str:
        return str(self.payload.get("customer") or self.company)

    @property
    def contact(self) -> str:
        return str(self.payload.get("contact") or "")

    @property
    def valid_until(self) -> date:
        return date.fromisoformat(str(self.payload["valid_until"]))

    @property
    def grace_days(self) -> int:
        return int(self.payload.get("grace_days", DEFAULT_GRACE))

    @property
    def stops_on(self) -> date:
        """The first day the company does not run."""
        return self.valid_until + timedelta(days=self.grace_days + 1)

    @property
    def departments(self) -> Dict[str, Any]:
        found = self.payload["departments"]
        if not isinstance(found, dict):
            raise TypeError("departments")
        return found

    def covers(self, agent_id: str) -> bool:
        """'moliya.kassir', or one of its copies 'moliya.kassir#chilonzor'."""
        dept, _, local = agent_id.partition(".")
        allowed = self.departments.get(dept)
        return allowed == "*" or (isinstance(allowed, list) and local.split("#")[0] in allowed)

    def copies(self, base_id: str) -> int:
        return int((self.payload.get("copies") or {}).get(base_id, 1))

    def covers_package(self, package_id: str) -> bool:
        return package_id in (self.payload.get("packages") or [])

    def state(self, today: Optional[date] = None) -> str:
        """valid → grace (after valid_until, with reminders) → ended (the company stops)."""
        today = today or date.today()
        if today <= self.valid_until:
            return "valid"
        return "grace" if today < self.stops_on else "ended"

    def summary(self, today: Optional[date] = None) -> Dict[str, Any]:
        today = today or date.today()
        return {"state": self.state(today), "id": self.id, "customer": self.customer, "contact": self.contact,
                "valid_until": self.valid_until.isoformat(), "stops_on": self.stops_on.isoformat(),
                "days_left": (self.valid_until - today).days}


def verify(doc: Any, keys: Optional[Dict[str, bytes]] = None) -> License:
    """The license in `doc` if one of our trusted keys signed exactly this; else LicenseError."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if not isinstance(doc, dict) or doc.get("format") != FORMAT or not isinstance(doc.get("payload"), dict):
        raise LicenseError("not a license file", "format")
    payload = doc["payload"]
    public = (trusted_keys() if keys is None else keys).get(str(payload.get("key")))
    if public is None:
        raise LicenseError("signed with a key this platform does not trust", "untrusted")
    try:
        Ed25519PublicKey.from_public_bytes(public).verify(base64.b64decode(str(doc.get("signature") or "")), _canonical(payload))
    except (InvalidSignature, ValueError):
        raise LicenseError("the license was changed after it was signed", "tampered") from None
    lic = License(payload)
    try:
        lic.id, lic.company, lic.valid_until, lic.grace_days, lic.departments  # noqa: B018 — every field it needs parses
    except (KeyError, TypeError, ValueError):
        raise LicenseError("the license is missing a field", "format") from None
    return lic


def read(path: Path, company_id: Optional[str] = None, keys: Optional[Dict[str, bytes]] = None) -> License:
    """A license file, verified, and made for `company_id` when given."""
    path = Path(path)
    if not path.is_file():
        raise LicenseError(f"no license at {path}", "missing")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        raise LicenseError(f"{path.name} is not a license file", "format") from None
    lic = verify(doc, keys)
    if company_id is not None and lic.company != company_id:
        raise LicenseError(f"this license is for the company '{lic.company}', not '{company_id}'", "company")
    return lic


def for_company(company_dir: Path, company_id: str) -> Tuple[Optional[License], Dict[str, Any]]:
    """(the license to apply to the plan, a summary for reports). (None, {}) when this platform checks no licenses."""
    if not enforced():
        return None, {}
    try:
        lic = read(Path(company_dir) / FILE, company_id)
    except LicenseError as exc:
        return None, {"state": "missing" if exc.code == "missing" else "invalid", "code": exc.code, "error": str(exc)}
    return lic, lic.summary()


def message(key: str, lang: str, values: Dict[str, Any]) -> str:
    """A license message for people, in the company's language (setup_text.MESSAGES)."""
    from .setup_text import MESSAGES
    lang = lang if lang in ("uz", "ru", "en") else "en"
    values = dict(values)
    if not values.get("contact"):
        values["contact"] = MESSAGES["license_who"][lang]
    return MESSAGES[key][lang].format(**values)


class Gate:
    """What the engine asks before every run: may this agent work today? The license file is re-read when it changes
    (looked at once a minute), so a renewal needs no restart. Open when this platform checks no licenses."""

    RECHECK_SECONDS = 60

    def __init__(self, company_dir: Optional[Path], company_id: str):
        self.keys = trusted_keys()
        self.path = Path(company_dir) / FILE if company_dir else None
        self.company_id = company_id
        self.license: Optional[License] = None
        self.error: Optional[LicenseError] = None
        self.contact = ""                                   # the last license's contact, for when it goes missing
        self._seen: Any = False
        self._looked = 0.0
        if self.on:
            self._load()

    @property
    def on(self) -> bool:
        return bool(self.keys)

    def _load(self) -> None:
        try:
            st = self.path.stat() if self.path else None
        except OSError:
            st = None
        seen = (st.st_mtime_ns, st.st_size) if st else None
        if seen == self._seen:
            return
        self._seen = seen
        try:
            if self.path is None:
                raise LicenseError("no company folder", "missing")
            self.license, self.error = read(self.path, self.company_id, self.keys), None
            self.contact = self.license.contact or self.contact
        except LicenseError as exc:
            self.license, self.error = None, exc

    def refresh(self) -> None:
        if self.on and time.time() - self._looked >= self.RECHECK_SECONDS:
            self._looked = time.time()
            self._load()

    def check(self, agent_id: Optional[str] = None, today: Optional[date] = None) -> None:
        """Raise LicenseStop when `agent_id` (or anything at all, when None) may not run now."""
        if not self.on:
            return
        self.refresh()
        lic = self.license
        if lic is None:
            raise LicenseStop("missing" if self.error and self.error.code == "missing" else "invalid", contact=self.contact)
        if lic.state(today) == "ended":
            raise LicenseStop("ended", date=lic.valid_until.isoformat(), stop=lic.stops_on.isoformat(), contact=lic.contact)
        if agent_id and not lic.covers(agent_id):
            raise LicenseStop("not_covered", agent=agent_id, contact=lic.contact)

    def stopped(self, today: Optional[date] = None) -> bool:
        try:
            self.check(None, today)
        except LicenseStop:
            return True
        return False

    def reminder(self, today: Optional[date] = None) -> Optional[Tuple[str, Dict[str, Any]]]:
        """(message key, values) for the owner's daily note: ending soon, in its grace days, ended or missing."""
        if not self.on:
            return None
        self.refresh()
        lic = self.license
        if lic is None:
            return "license_invalid", {"contact": self.contact}
        today = today or date.today()
        values = {"date": lic.valid_until.isoformat(), "stop": lic.stops_on.isoformat(), "contact": lic.contact}
        state = lic.state(today)
        if state != "valid":
            return ("license_ended" if state == "ended" else "license_grace"), values
        return ("license_soon", values) if (lic.valid_until - today).days < SOON_DAYS else None
