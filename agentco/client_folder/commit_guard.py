#!/usr/bin/env python3
"""A client folder's commit hook (.githooks/pre-commit, written by `agentco new`): refuses a commit that would put
the company's own data into git, even a file forced in past .gitignore.

The company's settings (company.yaml), its people, groups, roles and branches (company.private.yaml), its
documents (knowledge/), spreadsheets (sheets/), photos, voices and videos (video/, videos/), quotes and keys
(.env) never leave its server (the platform's docs/clients-and-privacy.md): this repository holds only what the
teams build, the code. Standard library only: it runs with any python3.
"""
import subprocess
import sys

DATA_FOLDERS = ("sheets", "quotes", "backups", "data", "logs", "run", "video", "videos")


def refused(path):
    """Why this file may not be committed, or None."""
    p = path.replace("\\", "/")
    name = p.rsplit("/", 1)[-1]
    if name == ".env" or name.startswith(".env."):
        return "keys: they live only in the server's .env"
    if p in ("company.yaml", "company.yaml.bak"):
        return ("the company's settings: the draft goes to its server in the installer's zip, then they are changed "
                "only there (agentco add/remove, the web pages)")
    if p == "company.private.yaml":
        return "the company's people, groups, roles and branches: they stay on its server"
    top = p.split("/", 1)[0]
    if top == "knowledge" and p != "knowledge/README.md":
        return "a document of the company: it is uploaded on the Knowledge page, on the server"
    if top in DATA_FOLDERS:
        return "the company's own data"
    return None


def _git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def main():
    staged = _git("diff", "--cached", "--name-only", "--no-renames", "--diff-filter=ACMR").split()
    problems = []
    for path in staged:
        why = refused(path)
        if why:
            problems.append("%s: %s" % (path, why))
    if not problems:
        return 0
    print("This commit would put the company's own data into git. Take these out (git restore --staged <file>):",
          file=sys.stderr)
    for p in problems:
        print("  " + p, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
