"""`hrapp`: the HR app's commands on the server (and on a developer's computer).

    hrapp migrate                  the database's schema up to date (and the company's org built from company.yaml)
    hrapp web --port 8245          the web pages on 127.0.0.1 (the public address goes through Caddy)
    hrapp bots                     the Telegram bots (HR bot, onboarding bot, candidates) and the recruiter's account
    hrapp scheduler                lessons' minute tick, HBB's morning report, the agents' schedules, the day's upkeep
    hrapp owner --login NAME       the owner's web account, with a one-time password the person types (twice, hidden);
                                   it must be replaced at the first sign-in
    hrapp users …                  web accounts: list, add, passwd, role, disable, enable, signout, roles
    hrapp ask "…" [--agent hr.head]  one question to an agent, from the console
    hrapp check                    what is ready and what is missing (names of the keys only, never their values)
    hrapp seed-demo                made-up demo data (a stand only, never a company's database)
    hrapp hh login|status|logout   the employer's hh.uz account (hrapp/hh/cli.py)
    hrapp timepay status|sync [--date D]|users|link|auto|rematch   TimePay turnstile attendance
                                   (hrapp/apps/hr/management/commands/timepay.py)
    hrapp odoo-import [--apply] [--from-json F] [--verbose]   employees from Odoo (read only): a dry run by default,
                                   --apply after a backup (hrapp/apps/hr/tuzilma/odoo.py)
    hrapp odoo-sync [--json]       the regular sync with Odoo (the hourly timer and the page's button run it)

The company's folder is COMPANY_DIR (or --company): company.yaml, .env (mode 600), knowledge/, build/, run/.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List, Optional


def _company(args) -> Path:
    raw = getattr(args, "company", None) or os.environ.get("COMPANY_DIR")
    if not raw:
        raise SystemExit("COMPANY_DIR is not set (the company's folder with company.yaml), or pass --company DIR")
    folder = Path(raw).expanduser().resolve()
    if not (folder / "company.yaml").is_file():
        raise SystemExit(f"{folder}: no company.yaml here")
    os.environ["COMPANY_DIR"] = str(folder)
    return folder


def _load_env(folder: Path) -> None:
    """The company's .env into this process (what is already set wins), as systemd's EnvironmentFile does."""
    from .envfile import read_env
    for key, value in read_env(folder / ".env").items():
        os.environ.setdefault(key, value)


# ---------------------------------------------------------------- migrate / build

def cmd_migrate(args) -> int:
    from .service import ServiceError, company_store, ensure_build
    d = _company(args)
    _load_env(d)
    org = ensure_build(d, force=True)
    print(f"org: {org}")
    try:
        store = company_store(d, migrate=True)
    except ServiceError as exc:
        print(f"✗ {exc}")
        return 1
    for w in getattr(store, "migration_warnings", None) or []:
        print(f"! {w}")
    store.close()
    print("✓ database up to date")
    return 0


# ---------------------------------------------------------------- web

def cmd_web(args) -> int:
    d = _company(args)
    _load_env(d)
    port = int(args.port or os.environ.get("HRAPP_PORT") or 8245)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hrapp.config.settings")
    from .config.server import serve
    return serve(d, port)


# ---------------------------------------------------------------- bots / scheduler

def _runtime(args, mode: str) -> int:
    from .service import ensure_build
    d = _company(args)
    _load_env(d)
    org = ensure_build(d)
    from .runtime.__main__ import run
    return run(org, mode=mode)


def cmd_bots(args) -> int:
    return _runtime(args, "bots")


def cmd_scheduler(args) -> int:
    return _runtime(args, "scheduler")


def cmd_ask(args) -> int:
    from .service import ensure_build
    d = _company(args)
    _load_env(d)
    org = ensure_build(d)
    from .runtime.__main__ import ask
    print(ask(org, args.question, args.agent))
    return 0


# ---------------------------------------------------------------- web accounts

def _read_password(args, user: str, lang: str) -> str:
    """A password typed twice without echo, or one line of standard input (--password-stdin): never an argument,
    which the shell history and the process list would keep."""
    from .setup_text import text
    if getattr(args, "password_stdin", False):
        return sys.stdin.readline().rstrip("\r\n")
    import getpass
    first = getpass.getpass(text("users.pw1", lang, user=user))
    if getpass.getpass(text("users.pw2", lang)) != first:
        raise SystemExit(text("users.pw_mismatch", lang))
    return first


def cmd_owner(args) -> int:
    """The owner's web account. The person types the password (hidden, twice); it is one-time: the first sign-in asks
    for a new one. Refused when the company has accounts already (then: hrapp users passwd NAME --temporary)."""
    from .apps.accounts.passwords import PasswordError
    from .apps.accounts.rules import AccountError
    from .apps.accounts.services import Auth
    from .service import ServiceError, company_store, ui_lang
    from .setup_text import text
    lang = ui_lang()
    d = _company(args)
    _load_env(d)
    try:
        auth = Auth(company_store(d))
    except ServiceError as exc:
        print(f"✗ {exc}")
        return 1
    try:
        if auth.accounts.count():
            print("The company has web accounts already: change one with `hrapp users passwd NAME --temporary`.")
            return 1
        password = _read_password(args, args.login, lang)
        user = auth.accounts.create(args.login, password, args.name or args.login, None, ["owner"], temporary=True)
        print(f"✓ owner account {user['username']} made; the first sign-in asks for a new password")
        _bind_owner(auth.store, user["username"], args.employee, args.name)
        return 0
    except (AccountError, PasswordError) as exc:
        print(text(exc.code, lang, **(getattr(exc, "detail", None) or {})))
        return 1
    finally:
        auth.close()


def _bind_owner(store, username: str, employee: str | None, name: str | None) -> None:
    """The owner's account is an employee too (EmployeeProfile.web_user) — set only from what the person said: the
    employee named with --employee, or the one employee whose full name is exactly --name. Otherwise how to do it."""
    hint = f"  the account is no employee yet: hrapp users link {username} --employee <id | emp-… | e-mail>"
    try:
        from .apps.hr.access import HrError
        from .apps.hr.employees.account_link import by_name, cli_link
        with store.using() as alias:
            if not employee and name:
                found = by_name(alias, name)
                employee = str(found[0].id) if len(found) == 1 else None
            if not employee:
                print(hint)
                return
            try:
                print("✓ " + cli_link(alias, username, employee))
            except HrError as exc:
                print(f"  {exc}\n{hint}")
    except Exception as exc:  # noqa: BLE001 — no HR tables yet (hrapp migrate): the account stands, bind it later
        print(f"{hint}  ({type(exc).__name__})")


def cmd_users(args) -> int:
    """The company's web accounts (docs/web-access.md): who may open the HR pages, with which role."""
    from .apps.accounts.passwords import PasswordError
    from .apps.accounts.permissions import PERMISSIONS
    from .apps.accounts.rules import AccountError, temporary_password
    from .apps.accounts.services import Auth
    from .service import ServiceError, company_store, ui_lang
    from .setup_text import text
    lang = ui_lang()
    d = _company(args)
    _load_env(d)
    try:
        auth = Auth(company_store(d))
    except ServiceError:
        print(text("users.no_db", lang))
        return 1
    accounts = auth.accounts
    roles = [r.strip() for r in (args.role or "").split(",") if r.strip()]
    try:
        if args.action == "list":
            rows = accounts.list()
            if not rows:
                print(text("users.none", lang))
                return 0
            from .resolver import load_company
            print(text("users.head", lang, company=load_company(d / "company.yaml").company.name))
            for u in rows:
                last = u["last_login_at"].strftime("%Y-%m-%d %H:%M") if u["last_login_at"] else text("users.never", lang)
                print(text("users.row", lang, username=u["username"], name=u["display_name"][:24],
                           roles=",".join(u["roles"]) or "-", status=u["status"], last=last))
            return 0
        if args.action == "roles":
            print(text("users.roles_head", lang))
            for r in accounts.roles():
                grants = ["*" if p == "*" else p for p in r["permissions"]]
                print(f"  {r['key']:<9} {r['name']}: " + ", ".join(grants))
            print()
            for key, about in PERMISSIONS.items():
                print(f"  {key:<16} {about.get(lang, about['en'])}")
            return 0
        if args.action == "seed":                                       # the owner's account, once
            from .apps.accounts.services import seed_owner
            made = seed_owner(d, args.username, args.name, auth=auth)
            if made is None:
                print(text("users.seed_exists", lang, n=accounts.count()))
                return 0
            print(text("users.seeded", lang, user=made[0]["username"], pw=made[1]))
            return 0
        if not args.username:
            raise SystemExit("name the account: hrapp users " + args.action + " USERNAME")
        if args.action == "add":
            roles = roles or (["viewer"] if accounts.count() else ["owner"])     # the first account is the owner
            temporary = args.temporary
            password = temporary_password() if temporary else _read_password(args, args.username, lang)
            user = accounts.create(args.username, password, args.name, args.email, roles, temporary=temporary)
            if temporary:
                print(text("users.added_temp", lang, user=user["username"], roles=",".join(user["roles"]), pw=password))
            else:
                print(text("users.added", lang, user=user["username"], roles=",".join(user["roles"])))
            return 0
        user = accounts.find(args.username)
        if user is None:
            print(text("user.missing", lang))
            return 1
        if args.action == "passwd":
            if args.temporary:
                password = temporary_password()
                accounts.set_password(user["id"], password, temporary=True)
                print(text("users.pw_temp", lang, user=user["username"], pw=password))
            else:
                accounts.set_password(user["id"], _read_password(args, user["username"], lang))
                print(text("users.pw_done", lang, user=user["username"]))
        elif args.action == "role":
            if not roles:
                raise SystemExit("give the roles: --role owner|admin|viewer|hr_admin|hr_manager|hr_specialist|hr_employee")
            accounts.set_roles(user["id"], roles)
            print(text("users.roles_done", lang, user=user["username"], roles=", ".join(sorted(set(roles)))))
        elif args.action in ("disable", "enable"):
            status = "disabled" if args.action == "disable" else "active"
            accounts.set_status(user["id"], status)
            print(text("users.status_done", lang, user=user["username"], status=status))
        elif args.action == "link":                             # the account ↔ its employee (EmployeeProfile.web_user)
            from .apps.hr.access import HrError
            from .apps.hr.employees.account_link import cli_link
            try:
                with auth.store.using() as alias:
                    print("✓ " + cli_link(alias, user["username"], args.employee))
            except HrError as exc:
                print(f"✗ {exc}")
                return 1
        elif args.action == "signout":
            print(text("users.signed_out", lang, user=user["username"], n=auth.sessions.end_user(user["id"])))
        return 0
    except (AccountError, PasswordError) as exc:
        print(text(exc.code, lang, **(getattr(exc, "detail", None) or {})))
        return 1
    finally:
        auth.close()


# ---------------------------------------------------------------- check / demo / hh

def cmd_check(args) -> int:
    """What is ready: the database, the built pages, the bots' tokens, Claude Code, hh — by name, never a value."""
    import shutil
    d = _company(args)
    _load_env(d)
    ok = True

    def line(good: bool, what: str, fix: str = "") -> None:
        nonlocal ok
        ok = ok and good
        print(("✓ " if good else "✗ ") + what + ("" if good or not fix else f" — {fix}"))

    line(bool(os.environ.get("DATABASE_URL")), "DATABASE_URL", "the installer writes it into .env")
    try:
        from .service import company_store
        company_store(d, migrate=False).close()
        line(True, "database reachable")
    except Exception as exc:  # noqa: BLE001
        line(False, f"database reachable ({type(exc).__name__})", "hrapp migrate")
    static = Path(__file__).resolve().parent / "apps" / "pages" / "static" / "app"
    line((static / "hr" / "index.html").is_file(), "HR pages built", "cd frontend && npm run build")
    line((static / "hr" / "login.html").is_file(), "sign-in page built", "cd frontend && npm run build")
    line((static / "tma" / "index.html").is_file(), "Mini App built", "cd tma && npm run build")
    line(bool(os.environ.get("DJANGO_SECRET_KEY")), "DJANGO_SECRET_KEY")
    claude = os.environ.get("CLAUDE_CODE_BIN") or shutil.which("claude")
    line(bool(claude), "claude CLI", "install Claude Code and sign in: sudo -u hrapp -H claude")
    for name, what in (("TELEGRAM_BOT_TOKEN", "HR bot"), ("ONBOARDING_BOT_TOKEN", "onboarding bot"),
                       ("HR_CANDIDATE_BOT_TOKEN", "candidates' bot (optional)"),
                       ("HR_TG_API_ID", "recruiter's Telegram account (optional)"),
                       ("HH_CLIENT_ID", "hh.uz application (optional)"),
                       ("TIMEPAY_API_TOKEN", "TimePay turnstile pull (optional)"),
                       ("TIMEPAY_TOKEN", "TimePay turnstile webhook (optional)"),
                       ("HR_FINANCE_MCP_TOKEN", "finance MCP (optional)")):
        print(("✓ " if os.environ.get(name) else "· ") + f"{name} ({what})" + ("" if os.environ.get(name) else ": empty"))
    return 0 if ok else 1


def cmd_seed_demo(args) -> int:
    """Made-up demo data for a stand: never on a company's real database (refused unless --yes-demo)."""
    if not args.yes_demo:
        raise SystemExit("demo data is for a stand only: add --yes-demo if this database is a stand's")
    d = _company(args)
    _load_env(d)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hrapp.config.settings")
    import django
    django.setup()
    from django.core.management import call_command
    from django.core.management.base import CommandError
    try:
        call_command("hr_seed_demo")
        if args.dorixona:                     # the same people, dressed as a pharmacy chain (a pharmacy's stand)
            from hrapp.companyfile import load as load_company
            brand = load_company(d / "company.yaml").get("brand") or {}
            call_command("hr_demo_dorixona", company=brand.get("name") or "")
    except CommandError as exc:
        print(f"✗ {exc}")
        return 1
    return 0


def cmd_starter(args) -> int:
    """The starter set for a new company (hrapp/apps/hr/starter.py): leave types, the checklist templates, the hiring
    stages, a work schedule, the settings rows. Only what is missing; safe to run again (the installer runs it)."""
    d = _company(args)
    _load_env(d)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hrapp.config.settings")
    import django
    django.setup()
    from hrapp.apps.hr.starter import starter
    made = starter()
    for part, count in made.items():
        print(f"✓ {part}: {'+' + str(count) if count else 'bor / есть'}")
    return 0


def cmd_timepay(argv: List[str], command: str = "timepay") -> int:
    """`hrapp timepay …` [--company DIR]: the management command `timepay` on the company's database (and
    `hrapp odoo-import …`: `hr_odoo_import`, the same way)."""
    company = None
    rest: List[str] = []
    it = iter(argv)
    for a in it:
        if a == "--company":
            company = next(it, None)
        elif a.startswith("--company="):
            company = a.split("=", 1)[1]
        else:
            rest.append(a)
    d = _company(argparse.Namespace(company=company))
    _load_env(d)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hrapp.config.settings")
    import django
    django.setup()
    from django.core.management import call_command
    from django.core.management.base import CommandError
    if command == "timepay" and (not rest or rest[0] in ("-h", "--help")):
        rest = ["--help"]
    try:
        call_command(command, *rest)
    except CommandError as exc:
        print(f"✗ {exc}")
        return 1
    except SystemExit as exc:
        return int(exc.code or 0)
    return 0


def cmd_hh(argv: List[str]) -> int:
    from .hh.cli import main as hh_main
    return int(hh_main(argv) or 0)


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["hh"]:                                    # its own commands and flags (hrapp/hh/cli.py)
        return cmd_hh(argv[1:])
    if argv[:1] == ["timepay"]:                               # the management command's own subcommands
        return cmd_timepay(argv[1:])
    if argv[:1] == ["odoo-import"]:                           # employees from Odoo: a dry run unless --apply
        return cmd_timepay(argv[1:], "hr_odoo_import")
    if argv[:1] == ["odoo-sync"]:                             # the regular sync (the hourly timer, the page's button)
        return cmd_timepay(argv[1:], "hr_odoo_sync")
    p = argparse.ArgumentParser(prog="hrapp", description="HR app")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name: str, fn, help_: str):
        s = sub.add_parser(name, help=help_)
        s.add_argument("--company", help="the company's folder (default: COMPANY_DIR)")
        s.set_defaults(fn=fn)
        return s

    add("migrate", cmd_migrate, "bring the database up to date")
    s = add("web", cmd_web, "the web pages on 127.0.0.1")
    s.add_argument("--port", type=int)
    add("bots", cmd_bots, "the Telegram bots")
    add("scheduler", cmd_scheduler, "the schedules")
    s = add("owner", cmd_owner, "the owner's web account (one-time password typed by the person)")
    s.add_argument("--login", required=True)
    s.add_argument("--name")
    s.add_argument("--employee", help="the owner's own employee record: id, emp-… or work e-mail")
    s.add_argument("--password-stdin", action="store_true")
    s = add("users", cmd_users, "web accounts")
    s.add_argument("action", nargs="?", choices=["list", "seed", "add", "passwd", "role", "disable", "enable", "signout",
                                                 "roles", "link"], default="list")
    s.add_argument("username", nargs="?")
    s.add_argument("--name")
    s.add_argument("--email")
    s.add_argument("--role")
    s.add_argument("--temporary", action="store_true")
    s.add_argument("--password-stdin", action="store_true")
    s.add_argument("--employee", default="", help="link: the account's employee (id, emp-… or work e-mail; empty unbinds)")
    s = add("ask", cmd_ask, "one question to an agent")
    s.add_argument("question")
    s.add_argument("--agent")
    add("check", cmd_check, "what is ready")
    add("starter", cmd_starter, "the starter set of a new company (only what is missing)")
    s = add("seed-demo", cmd_seed_demo, "made-up demo data for a stand")
    s.add_argument("--yes-demo", action="store_true")
    s.add_argument("--dorixona", action="store_true", help="dress the demo company as a pharmacy chain")
    sub.add_parser("hh", help="hh.uz: login | status | logout")
    sub.add_parser("timepay", help="TimePay turnstile attendance: status | sync | users | link | auto | rematch")
    sub.add_parser("odoo-import", help="employees from Odoo (read only): dry run, --apply after a backup")
    sub.add_parser("odoo-sync", help="synchronise HR with Odoo now (what the hourly timer runs)")
    args = p.parse_args(argv)
    return int(args.fn(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
