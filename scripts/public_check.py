#!/usr/bin/env python3
"""Before every push of this PUBLIC repository: nothing of another client, nothing of ours, no secret.

Reads every file git tracks (or the paths given) and refuses:
  * another company's or our own people's names — kept here only as short SHA-256 prefixes of the lower-case name
    with spaces, dashes and apostrophes taken out, so this file does not publish the very names it keeps out;
    each line is cut into words and every word, and every two and three words run together, is compared;
  * a secret's shape: a Telegram bot token, an Anthropic / OpenAI / Google key, a private key block, a GitHub token,
    `password = "…"`-style assignments with a value;
  * a public IPv4 address (private ranges, loopback and the documentation ranges are fine);
  * a path of someone's own computer (/Users/<name>/, /home/<name>/ other than examples);
  * a database file, a Telegram session or a log.

    python3 scripts/public_check.py            # the whole tree
    python3 scripts/public_check.py a.py b.md  # these files
Exit code 1 and one line per finding when anything is found.
"""
from __future__ import annotations

import hashlib
import ipaddress
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SELF = Path(__file__).resolve()

NAME_HASHES = {
    "07817a1ba5786e6d", "080cbf17c414969c", "0829c9cec67a80b7", "0dc1a133545609db", "211dcd2888bc2809",
    "376d2cbb320aacc0", "50b9f45777a41b6b", "54af2580a77a83ef", "585f31a650aefcbf", "5bc550be3e2d500c",
    "73f34ce1ba3d5be7", "76267fbe25942fcd", "80f0aa581e5c384b", "84e7c96cb6726426", "8a005fa2cd7cfe99",
    "8c5ac82bf3652ff0", "932f15d6ec00ecd7", "99752424a2ae7cc1", "b0d838d092649dea", "b43f89af9bf53ef9",
    "baa2c0d6438d2ae6", "bfbe9a0a22294e35", "cce504763596828b", "d2855a226e2f9013", "dd2d593c1c6ee9b8",
    "ea730d72c22cb331", "f0bac42a839d108c", "f403ea1a75d4fb23",
}
SINGLE = {"dd2d593c1c6ee9b8"}      # a name that counts only as one whole word ("def actor" in code is not it)

SECRETS = [
    ("telegram bot token", re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}\b")),
    ("anthropic key", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    ("openai-style key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{32,}\b")),
    ("google key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("github token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("assigned secret", re.compile(r"""(?i)\b(?:password|passwd|secret|api_key|apikey|token)\s*[:=]\s*["'][^"'\s]{12,}["']""")),
]
# shapes that tests and code also use for made-up values: checked outside tests only, and not for a path or a name
LOOSE = {"assigned secret", "private key"}
TEST_FILE = re.compile(r"(^|/)tests?/|\.test\.(ts|tsx|js)$|(^|/)test_[^/]+\.py$")
FAKE_VALUE = re.compile(r"""["'](?:/|[a-z]+(?:-[a-z]+)+["'])""")
LOCAL_PATH = re.compile(r"(?<![A-Za-z0-9_.@-])/(?:Users|home)/(?!you\b|user\b|me\b|<|\$|ubuntu\b|runner\b|example\b|name\b|agentco\b)[a-z][a-z0-9_.-]+/")
IPV4 = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])")
# well-known public addresses tests and scripts use as examples (DNS resolvers, example.com, made-up ones)
KNOWN_PUBLIC = {"1.1.1.1", "8.8.8.8", "1.2.3.4", "5.6.7.8", "93.184.216.34", "142.250.0.1"}
DOC_NETS = [ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")]
BAD_FILES = re.compile(r"(?i)(\.sqlite3?|\.db|\.session|\.session-journal|\.log|\.dump|\.pem|\.key)$|(^|/)\.env$")
SKIP_SUFFIX = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff", ".woff2", ".ttf", ".otf", ".pdf", ".zip"}
WORD = re.compile(r"[a-z0-9]+")


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def name_hits(line: str) -> list[str]:
    words = WORD.findall(line.lower().replace("ʼ", "").replace("'", "").replace("’", ""))
    found = []
    for n in (1, 2, 3):
        for i in range(len(words) - n + 1):
            joined = "".join(words[i:i + n])
            key = _hash(joined)
            if n > 1 and key in SINGLE:
                continue
            if key in NAME_HASHES:
                found.append(" ".join(words[i:i + n]))
    return found


def public_ip(text: str) -> list[str]:
    out = []
    for m in IPV4.finditer(text):
        try:
            ip = ipaddress.ip_address(m.group(1))
        except ValueError:
            continue
        if ip.is_private or ip.is_loopback or ip.is_unspecified or ip.is_link_local or ip.is_multicast:
            continue
        if any(ip in net for net in DOC_NETS) or m.group(1) in KNOWN_PUBLIC:
            continue
        start = m.start()
        before = text[max(0, start - 12):start].lower()
        if re.search(r"(version|v|==|>=|@)\s*$", before):          # 1.2.3.4 as a version, not an address
            continue
        out.append(m.group(1))
    return out


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [p for p in out.decode().split("\0") if p]


def check(paths: list[str]) -> list[str]:
    problems: list[str] = []
    for rel in paths:
        p = ROOT / rel
        if p.resolve() == SELF:
            continue
        if BAD_FILES.search(rel):
            problems.append(f"{rel}: a file of this kind never goes into the repository")
            continue
        if name_hits(rel.replace("/", " ")):
            problems.append(f"{rel}: another client's or our name in the path")
        if not p.is_file() or p.suffix.lower() in SKIP_SUFFIX:
            continue
        raw = p.read_bytes()
        if b"\0" in raw[:4096]:
            continue
        for n, line in enumerate(raw.decode("utf-8", "replace").splitlines(), 1):
            short = line.strip()[:110]
            for hit in name_hits(line):
                problems.append(f"{rel}:{n}: name «{hit}»: {short}")
            for what, rx in SECRETS:
                m = rx.search(line)
                if not m:
                    continue
                if what in LOOSE and (TEST_FILE.search(rel) or FAKE_VALUE.search(m.group(0))):
                    continue                     # a test's made-up value, an endpoint or a header name
                problems.append(f"{rel}:{n}: {what}")
            if LOCAL_PATH.search(line):
                problems.append(f"{rel}:{n}: a local path: {short}")
            for ip in public_ip(line):
                problems.append(f"{rel}:{n}: public IP {ip}")
    return problems


def main(argv: list[str]) -> int:
    problems = check(argv or tracked())
    for line in problems:
        print(line)
    print(f"public_check: {len(problems)} finding(s)", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
