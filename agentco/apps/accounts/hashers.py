"""Password hashes in Django's format, as the platform has always made them (agentco/apps/accounts/passwords.py):

    argon2$argon2id$v=19$m=65536,t=3,p=4$<salt>$<hash>

Argon2id (RFC 9106) at the platform's costs — 64 MiB, 3 passes, 4 lanes — on the NFKC form of the password, so the
same text typed on any keyboard is the same password. The runtime and Django read each other's hashes: nobody's
password changes when a page moves to Django."""

from __future__ import annotations

import unicodedata
from typing import Any, Dict

from django.contrib.auth.hashers import Argon2PasswordHasher, BasePasswordHasher

from . import passwords


def _nfkc(password: str) -> str:
    return unicodedata.normalize("NFKC", password)


class Argon2idHasher(Argon2PasswordHasher):
    time_cost = passwords.ARGON2["t"]
    memory_cost = passwords.ARGON2["m"]
    parallelism = passwords.ARGON2["p"]

    def encode(self, password: str, salt: str) -> str:
        return super().encode(_nfkc(password), salt)

    def verify(self, password: str, encoded: str) -> bool:
        parsed = passwords.parse(encoded)
        if parsed is None or parsed[0] != "argon2id" or not passwords.costs_ok(parsed[0], parsed[1]):
            return False                       # a damaged row must not make a sign-in take all the memory
        if len(password) > passwords.MAX_LENGTH * 4:
            return False
        return super().verify(_nfkc(password), encoded)


class PHCScryptHasher(BasePasswordHasher):
    """Scrypt hashes from a server whose cryptography had no Argon2id ("phc_scrypt$scrypt$ln=…", migration 0010): read,
    and replaced by an Argon2id hash at the next sign-in (must_update). Never made."""

    algorithm = "phc_scrypt"

    def verify(self, password: str, encoded: str) -> bool:
        return passwords.verify_password(password, encoded)

    def encode(self, password: str, salt: str) -> str:
        raise NotImplementedError("scrypt hashes are only read; new hashes are Argon2id")

    def decode(self, encoded: str) -> Dict[str, Any]:
        return {"algorithm": self.algorithm}

    def safe_summary(self, encoded: str) -> Dict[str, Any]:
        return {"algorithm": self.algorithm}

    def must_update(self, encoded: str) -> bool:
        return True

    def harden_runtime(self, password: str, encoded: str) -> None:
        pass
