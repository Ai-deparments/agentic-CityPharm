"""Nothing of another company in the HR app: no other client's brand, people, bots, servers or test data — in the code,
the pages, the agents' prompts, the tests and the installer. The app is one template for any company: a company's own
name lives only in its install file, deploy/kompaniyalar/<id>.yaml (and in the company.yaml made from it on its server).

The names are kept only as short SHA-256 prefixes, so that this test, which ships with every company's copy (some of
them public), does not itself publish the list of companies it keeps out. A line is cut into words (letters and digits,
lower case, apostrophes dropped); every word, and every two and three words run together («Acme Farm Group»,
«acme-farm»), is hashed and compared. A few count only as one whole word (SINGLE: "def actor" in code is not a name),
and two only with their own capitals (EXACT), so an ordinary English word stays free. To add a name: `python3 -c "import hashlib;print(hashlib.sha256(b'name').hexdigest()[:16])"`
with the name in lower case and without spaces, and put the result in NAMES."""

from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

NAMES = {
    "02cf1cce1b9414df", "07817a1ba5786e6d", "080cbf17c414969c", "0829c9cec67a80b7", "0dc1a133545609db",
    "1d9938a913d30a28", "211dcd2888bc2809", "2588d9da822eb439", "3335aac12914184c", "376d2cbb320aacc0",
    "442db1a67f19d56b", "454966237be3ea6e", "50b9f45777a41b6b", "54af2580a77a83ef", "585f31a650aefcbf",
    "5b62cca35286dcbd", "5bc550be3e2d500c", "62ba89cf06df5a0a", "75fb9a268fcb4506", "80f0aa581e5c384b",
    "814ccdfae0812b1b", "818efe46a6c2ddb9", "84e7c96cb6726426", "89cbdd656557799e", "8a005fa2cd7cfe99",
    "8c5ac82bf3652ff0", "99752424a2ae7cc1", "b0d838d092649dea", "b43f89af9bf53ef9", "bfbe9a0a22294e35",
    "c247e9808f5e81b8", "c6f27fb64a725b27", "c71ef4afaf6053c4", "c7864cbd572c0b73", "d2855a226e2f9013",
    "dd2d593c1c6ee9b8", "dda820158d142a0b", "f0bac42a839d108c",
}
EXACT = {"39b7370f30a36139", "ab864bbd60c5c26b"}      # matched with the word's own capitals
SINGLE = {"dd2d593c1c6ee9b8", "454966237be3ea6e"}                         # matched only as one word, never two run together
COMPANY_FILES = ("deploy", "kompaniyalar")
TEXT_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".mjs", ".json", ".yaml", ".yml", ".md", ".html", ".css", ".txt", ".sh",
                 ".service", ".caddy", ".example", ".toml", ".sql", ".svg", ""}
SKIP_PARTS = {"node_modules", ".venv", ".git", "static", "__pycache__", "dist"}
THIS = Path(__file__).resolve()
WORD = re.compile(r"[A-Za-z0-9]+")
WHOLE = re.compile(r"[A-Za-z0-9_]+")      # for EXACT: AGE_BANDS or MAX_AGE is a name of code, not the word


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _files():
    listed = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True)
    names = listed.stdout.split() if listed.returncode == 0 else [str(p.relative_to(ROOT)) for p in ROOT.rglob("*")]
    for name in names:
        path = ROOT / name
        if path.resolve() == THIS or not path.is_file() or SKIP_PARTS & set(path.parts):
            continue
        if Path(name).parts[:2] == COMPANY_FILES:
            continue
        if path.suffix.lower() in TEXT_SUFFIXES and path.name != "package-lock.json":
            yield path


def _hits(text: str, names: set[str] = NAMES, exact: set[str] = EXACT):
    for n, line in enumerate(text.splitlines(), 1):
        words = WORD.findall(line.replace("'", "").replace("ʼ", "").replace("’", ""))
        for size in (1, 2, 3):
            for i in range(len(words) - size + 1):
                joined = "".join(words[i:i + size])
                key = _hash(joined.lower())
                if size > 1 and key in SINGLE:
                    continue
                if key in names:
                    yield n, " ".join(words[i:i + size]), line.strip()[:160]
        for token in WHOLE.findall(line):
            if _hash(token) in exact:
                yield n, token, line.strip()[:160]


def test_no_other_company_anywhere_in_the_app():
    found = []
    for path in _files():
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for n, word, line in _hits(text):
            found.append(f"{path.relative_to(ROOT)}:{n}: {word!r} in {line}")
    assert not found, "other companies' names in the app:\n" + "\n".join(found[:80]) + (
        f"\n… and {len(found) - 80} more" if len(found) > 80 else "")


def test_the_check_catches_names_in_any_spelling_and_not_ordinary_words():
    names, exact = {_hash("acmefarm"), _hash("zorro")}, {_hash("Zed")}
    assert list(_hits("Acme Farm HR", names, exact)) and list(_hits("@acme_farm_bot", names, exact))
    assert list(_hits("acme-farm and ACMEFARM", names, exact)) and list(_hits("Zorro shop", names, exact))
    assert list(_hits("the Zed team", names, exact)) and not list(_hits("a zed is a letter", names, exact))
    assert not list(_hits("HR mutaxassisi; a person's age is never a filter", names, exact))
    assert not list(_hits("HR mutaxassisi; Mutaxassislik: buxgalter; a person's age is never a filter"))
    assert not list(_hits("def actor(caller): ...")) and not list(_hits("MAX_AGE = 60; AGE_BANDS", exact={_hash("AGE")}))
