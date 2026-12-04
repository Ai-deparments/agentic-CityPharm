"""Passwords: hashed with Argon2id (RFC 9106), kept as PHC strings, never stored, logged or sent back in clear.

    argon2$argon2id$v=19$m=65536,t=3,p=4$<salt>$<hash>

Django's format (decisions/015): the scheme's name, then the PHC string that argon2-cffi and passlib read, so Django's
own Argon2 hasher (agentco/apps/accounts/hashers.py) and this module read each other's hashes. The scheme and its cost
travel with each hash, so the cost can rise later without a migration: a sign-in with a hash made under older settings
stores a new one (`needs_rehash`). Where the cryptography library has no Argon2id (built on an OpenSSL older than 3.2),
scrypt is used instead (phc_scrypt$scrypt$ln=17,r=8,p=1$…); such hashes move to Argon2id at the next sign-in once it
is available. Hashes from before migration 0010 had no name ("$argon2id$…") and are still read.
"""

from __future__ import annotations

import base64
import hmac
import os
import re
import unicodedata
from typing import Dict, Optional, Tuple

ARGON2 = {"m": 65536, "t": 3, "p": 4}          # RFC 9106 §4, second recommended option: 64 MiB, 3 passes, 4 lanes
SCRYPT = {"ln": 17, "r": 8, "p": 1}             # OWASP: N = 2^17 (128 MiB), r = 8, p = 1
SALT_BYTES, HASH_BYTES = 16, 32
MIN_LENGTH, MAX_LENGTH = 10, 256
RELAXED_MIN = 8                                # a password an admin sets for someone else: only a short length floor
PHC = re.compile(r"(argon2|phc_scrypt)?\$(argon2id|scrypt)\$(?:v=19\$)?([a-z]+=\d+(?:,[a-z]+=\d+)*)\$([A-Za-z0-9+/]{16,})"
                 r"\$([A-Za-z0-9+/]{16,})")
NAME = {"argon2id": "argon2", "scrypt": "phc_scrypt"}      # the scheme's name in Django's format, before the PHC string

# The most common long passwords (lists of breached passwords, and Uzbek/Russian keyboard habits). A short list on
# purpose: length does most of the work; this stops the obvious.
COMMON = frozenset({
    "1234567890", "0987654321", "12345678910", "123456789a", "qwertyuiop", "qwerty1234", "qwerty12345", "1q2w3e4r5t",
    "1qaz2wsx3edc", "zaq12wsxcde", "password12", "password123", "password1234", "passw0rd123", "administrator",
    "iloveyou12", "abcdefghij", "abc1234567", "parol12345", "parol123456", "admin12345", "admin123456",
    "toshkent123", "tashkent123", "uzbekistan", "uzbekistan123", "ytcnjhjdf", "qwertyuiop123", "asdfghjkl1",
})


class PasswordError(ValueError):
    """A password that may not be used; `code` is a setup_text key (pw.short, pw.common …)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.b64decode(text + "=" * (-len(text) % 4))


def _prepare(password: str) -> bytes:
    """The same password typed on another keyboard or system gives the same bytes (Unicode NFKC)."""
    return unicodedata.normalize("NFKC", password).encode("utf-8")


def _argon2(password: bytes, salt: bytes, m: int, t: int, p: int, length: int) -> bytes:
    from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
    return Argon2id(salt=salt, length=length, iterations=t, lanes=p, memory_cost=m).derive(password)


def _scrypt(password: bytes, salt: bytes, ln: int, r: int, p: int, length: int) -> bytes:
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return Scrypt(salt=salt, length=length, n=2 ** ln, r=r, p=p).derive(password)


_ARGON2_OK: Optional[bool] = None


def argon2_available() -> bool:
    global _ARGON2_OK
    if _ARGON2_OK is None:
        try:
            _argon2(b"probe", b"saltsaltsaltsalt", 32, 1, 1, 16)
            _ARGON2_OK = True
        except Exception:  # noqa: BLE001 — ImportError, UnsupportedAlgorithm: an older cryptography or OpenSSL
            _ARGON2_OK = False
    return _ARGON2_OK


def hash_password(password: str) -> str:
    """A new hash with a new random salt (so two people with the same password get different hashes)."""
    raw, salt = _prepare(password), os.urandom(SALT_BYTES)
    if argon2_available():
        m, t, p = ARGON2["m"], ARGON2["t"], ARGON2["p"]
        return f"argon2$argon2id$v=19$m={m},t={t},p={p}${_b64(salt)}${_b64(_argon2(raw, salt, m, t, p, HASH_BYTES))}"
    ln, r, p = SCRYPT["ln"], SCRYPT["r"], SCRYPT["p"]
    return f"phc_scrypt$scrypt$ln={ln},r={r},p={p}${_b64(salt)}${_b64(_scrypt(raw, salt, ln, r, p, HASH_BYTES))}"


def parse(encoded: Optional[str]) -> Optional[Tuple[str, Dict[str, int], bytes, bytes]]:
    m = PHC.fullmatch(encoded or "")
    if not m or (m.group(1) and m.group(1) != NAME[m.group(2)]):
        return None
    params = {k: int(v) for k, v in (kv.split("=") for kv in m.group(3).split(","))}
    return m.group(2), params, _unb64(m.group(4)), _unb64(m.group(5))


def costs_ok(scheme: str, params: Dict[str, int]) -> bool:
    """Costs a hash may ask for (a damaged row must not make a sign-in take all the memory)."""
    if scheme == "argon2id":
        return 8 <= params.get("m", 0) <= 1 << 20 and 1 <= params.get("t", 0) <= 16 and 1 <= params.get("p", 0) <= 16
    return 10 <= params.get("ln", 0) <= 20 and 1 <= params.get("r", 0) <= 32 and 1 <= params.get("p", 0) <= 16


def verify_password(password: str, encoded: Optional[str]) -> bool:
    """True when `password` makes `encoded`. Compared in constant time; any malformed hash is simply False."""
    parsed = parse(encoded)
    if parsed is None or len(password) > MAX_LENGTH * 4:
        return False
    scheme, params, salt, expected = parsed
    if not costs_ok(scheme, params):
        return False
    raw = _prepare(password)
    try:
        if scheme == "argon2id":
            got = _argon2(raw, salt, params["m"], params["t"], params["p"], len(expected))
        else:
            got = _scrypt(raw, salt, params["ln"], params["r"], params["p"], len(expected))
    except Exception:  # noqa: BLE001 — an algorithm this server cannot run: no match
        return False
    return hmac.compare_digest(got, expected)


def needs_rehash(encoded: Optional[str]) -> bool:
    """True when the hash was made with another scheme or other costs than a new one would be."""
    parsed = parse(encoded)
    if parsed is None:
        return True
    scheme, params, _, _ = parsed
    if argon2_available():
        return scheme != "argon2id" or params != ARGON2
    return scheme != "scrypt" or params != SCRYPT


_DUMMY: Optional[str] = None


def burn(password: str) -> None:
    """Spend the time a real check takes, for a name that has no account: how long a sign-in takes must not tell
    whether the account exists."""
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password(os.urandom(16).hex())
    verify_password(password, _DUMMY)


def problem(password: str, username: str = "", email: Optional[str] = None, relaxed: bool = False) -> Optional[str]:
    """Why a password may not be chosen (a setup_text key), or None. Length matters most (NIST SP 800-63B): at least
    10 characters, no composition rules, but not the most common ones and not the person's own name. `relaxed` is for a
    password an admin types for another account (not their own sign-in): only a floor of RELAXED_MIN, no other rule, so
    simple starter passwords are allowed. The suggestion the dialog pre-fills is always strong."""
    if relaxed:
        if len(password) < RELAXED_MIN:
            return "pw.short8"
        if len(password) > MAX_LENGTH:
            return "pw.long"
        return None
    if len(password) < MIN_LENGTH:
        return "pw.short"
    if len(password) > MAX_LENGTH:
        return "pw.long"
    low = unicodedata.normalize("NFKC", password).lower()
    if len(set(low)) < 4:
        return "pw.simple"
    if low in COMMON or low.rstrip("!.1") in COMMON:
        return "pw.common"
    for part in (username, (email or "").split("@")[0]):
        if part and len(part) >= 3 and part.lower() in low:
            return "pw.personal"
    return None
