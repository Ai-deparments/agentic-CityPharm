"""agentco — install AI departments for a company from the marketplace.

First time on a new computer or server:  ./install.sh   (installs, then runs `agentco setup`)

Running a company (use ./bin/agentco; it finds the company you set up last, or pass --company DIR):
    agentco setup                     step-by-step setup; on an installed company, a menu to change keys, departments, Telegram
    agentco start | stop | restart    run it in the background (or under systemd/launchd after `agentco service install`)
    agentco status                    running?, staff, Telegram, today's spend
    agentco logs [-f]                 what it is doing
    agentco ask "question"            talk to it from this machine (--agent yuridik / jamshid / an id: ask someone directly)
    agentco agents                    who is who, and how to ask each of them
    agentco invite "Name"             a one-time Telegram link for another person (or /invite in the bot); `agentco people`
    agentco groups                    Telegram groups the bots are in; `groups approve <chat> --department hr`, `groups block <chat>`
    agentco ui                        live view in the browser: ask any agent and watch who does what
    agentco doctor                    find problems and explain the fix

    python -m agentco new ../clients/client-acme --describe "..."   any company → its own repo + checked company.yaml
    python -m agentco catalog                         what can be installed
    python -m agentco plan client-acme/company.yaml   what this company gets, what's missing, monthly cost
    python -m agentco build client-acme/company.yaml client-acme/build   deployment bundle (fails if the plan has errors)
    python -m agentco export-web web/js/catalog-data.js        catalog for the web installer page

Framework verbs (run inside a client repository, or pass --company):
    agentco packages                  what can be added: packages, departments, connectors (● = installed here)
    agentco add knowledge             install a package / department / dept.agent / connector (edits company.yaml, re-checks)
    agentco remove marketing          switch it off again
    agentco make package loyalty      skeleton of a new package (also: department, agent, connector)
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

from .bundle import build_bundle, render_plan_md
from .catalog import DEFAULT_MARKETPLACE as DEFAULT_MARKETPLACE_PATH
from .catalog import CatalogError, load_catalog
from .resolver import load_company, resolve, resolve_company
from .schema import CompanyConfig, text_of


def cmd_catalog(args) -> int:
    cat = load_catalog(Path(args.marketplace))
    if args.json:
        print(json.dumps(catalog_json(cat), ensure_ascii=False, indent=2))
        return 0
    s = cat.stats()
    print(f"{s['departments']} departments · {s['agents']} agents · {s['connectors']} connectors · {s['packs']} industry packs")
    print("agents by status:", ", ".join(f"{k} {v}" for k, v in sorted(s["agents_by_status"].items())))
    for d in sorted(cat.departments.values(), key=lambda d: d.number):
        print(f"\n{d.number:>2}. {text_of(d.name, args.lang)} [{d.id}] · {d.category} · readiness {d.readiness}")
        for a in d.agents:
            mark = "●" if a.default else "○"
            print(f"     {mark} {a.id:<18} {text_of(a.name, args.lang)[:40]:<40} {a.tier} {a.status}")
    print("\nConnectors:")
    for c in cat.connectors.values():
        print(f"  {c.id:<16} {','.join(c.capabilities):<12} {c.status:<10} modes: {','.join(c.modes) or '—'}")
    print("\nIndustry packs:", ", ".join(cat.packs))
    return 0


def _company_file(args, company: str = None) -> str:
    """An explicit company.yaml, else ./company.yaml, else the company set up last on this checkout."""
    from .service import find_company
    if company:
        return str(Path(company) / "company.yaml") if Path(company).is_dir() else company
    d = find_company(getattr(args, "company", None))
    if d is None or not (d / "company.yaml").exists():
        raise SystemExit("No company.yaml here. Pass one, run inside a company folder, or run ./bin/agentco setup first.")
    return str(d / "company.yaml")


def company_catalog(args, company: str):
    """The marketplace plus the company's own packages (client-<id>/packages next to its company.yaml)."""
    return load_catalog(Path(args.marketplace), company_dir=Path(company).resolve().parent)


def cmd_plan(args) -> int:
    args.company = _company_file(args, args.company)
    cat = company_catalog(args, args.company)
    plan = resolve_company(cat, load_company(args.company), Path(args.company).resolve().parent)
    if args.json:
        print(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(render_plan_md(plan, cat))
        unguarded = _unguarded_clone(Path(args.company).resolve().parent)
        if unguarded:
            print(unguarded, file=sys.stderr)
    return 0 if plan.ok else 1


def _unguarded_clone(folder: Path) -> str:
    """A client folder cloned without its commit hook (git does not carry it): what to run, else ""."""
    if not (folder / ".git").exists() or not (folder / ".githooks" / "pre-commit").exists():
        return ""
    try:
        hooks = subprocess.run(["git", "-C", str(folder), "config", "core.hooksPath"], capture_output=True,
                               text=True).stdout.strip()
    except OSError:
        return ""
    if hooks == ".githooks":
        return ""
    return (f"Warning: this folder's git does not refuse the company's own data yet. Run once: "
            f"git -C {folder} config core.hooksPath .githooks")


def cmd_build(args) -> int:
    args.company = _company_file(args, args.company)
    cat = company_catalog(args, args.company)
    plan = resolve_company(cat, load_company(args.company), Path(args.company).resolve().parent)
    if not plan.ok:
        print(render_plan_md(plan, cat))
        print("Build stopped: fix the errors above first.", file=sys.stderr)
        return 1
    out = build_bundle(plan, cat, Path(args.out), Path(args.company).resolve().parent)
    print(f"Bundle written to {out} ({len(plan.agents)} agents, ~${plan.monthly_cost_usd:,.0f}/month).")
    print(f"Next: cp {out}/.env.example {out}/.env, fill it in, then `docker compose -f {out}/docker-compose.yml up -d`.")
    return 0


def catalog_json(cat) -> dict:
    return {
        "departments": [d.model_dump() for d in sorted(cat.departments.values(), key=lambda d: d.number)],
        "connectors": [c.model_dump() for c in cat.connectors.values()],
        "packs": [p.model_dump() for p in cat.packs.values()],
        "packages": [{k: v for k, v in p.model_dump().items() if k != "path"} for p in cat.packages.values() if p.origin == "platform"],
    }


def cmd_export_web(args) -> int:
    cat = load_catalog(Path(args.marketplace))
    from .resolver import PRICES, TIER_MODELS, TIER_USAGE
    data = catalog_json(cat)
    data.update(prices=PRICES, tier_models=TIER_MODELS, tier_usage=TIER_USAGE)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("/* Generated by `python -m agentco export-web`. Do not edit by hand. */\nwindow.CATALOG = "
                   + json.dumps(data, ensure_ascii=False) + ";\n", encoding="utf-8")
    print(f"Catalog written to {out}")
    return 0


def cmd_provenance(args) -> int:
    """Markdown: where every department, agent and connector comes from, and how far it is."""
    cat = load_catalog(Path(args.marketplace))
    out = ["# Provenance: which repository each part comes from", "",
           "Generated by `python -m agentco provenance`. Status = how much of the role exists in our code today "
           "(live, deployed, pilot, partial, outside = runs elsewhere, none = no code).", ""]
    for d in sorted(cat.departments.values(), key=lambda d: d.number):
        out += [f"## {d.number}. {text_of(d.name, 'en')} (`{d.id}`) · readiness {d.readiness}", ""]
        if d.sources:
            out.append("Department sources: " + ", ".join(f"`{s}`" for s in d.sources))
            out.append("")
        out += ["| Agent | Status | Built from |", "|---|---|---|"]
        for a in d.agents:
            src = "<br>".join(f"`{s}`" for s in a.sources) or "—"
            out.append(f"| `{d.id}.{a.id}` {text_of(a.name, 'en')}{' — ' + a.persona if a.persona else ''} | {a.status} | {src} |")
        out.append("")
    out += ["## Connectors", "", "| Connector | Provides | Status | Built from |", "|---|---|---|---|"]
    for c in cat.connectors.values():
        out.append(f"| `{c.id}` {c.name} | {', '.join(c.capabilities)} | {c.status} | {'<br>'.join(f'`{s}`' for s in c.sources) or '—'} |")
    print("\n".join(out))
    return 0


def cmd_new(args) -> int:
    from .onboard import anthropic_ask, draft_from_description, finalize, questionnaire, write_client_repo
    cat = load_catalog(Path(args.marketplace))
    target = Path(args.target)
    if args.describe or args.describe_file:
        text = args.describe or Path(args.describe_file).read_text(encoding="utf-8")
        print("Drafting from the description with Claude…")
        draft = draft_from_description(text, cat, anthropic_ask(args.model))
    else:
        draft = questionnaire(cat)
    company_id = target.name[len("client-"):] if target.name.startswith("client-") else None
    cfg, notes, questions = finalize(draft, cat, company_id)
    write_client_repo(target, cfg, notes, questions, git=args.git)
    plan = resolve(cat, CompanyConfig(**cfg))
    print(render_plan_md(plan, cat))
    print(f"Written {target}/company.yaml and {target}/questions-for-client.md ({len(questions)} questions).")
    print(f"Next: review company.yaml, then `agentco build {target}/company.yaml {target}/build`.")
    return 0


def _company_path(args) -> str:
    return _company_file(args, str(Path(args.company) / "company.yaml") if args.company and Path(args.company).is_dir() else args.company)


def _summary(cat, company: str) -> int:
    plan = resolve_company(cat, load_company(company), Path(company).resolve().parent)
    print(f"→ {len(plan.departments)} departments, {len(plan.agents)} agents, {len(plan.packages)} packages, "
          f"~${plan.monthly_cost_usd:,.0f}/month · {len(plan.errors)} errors, {len(plan.warnings)} warnings")
    for e in plan.errors:
        print(f"  ❌ {e}")
    for w in plan.warnings:                            # what a change means for the company's license
        if "license" in w.lower():
            print(f"  ⚠️  {w}")
    return 0 if plan.ok else 1


def _until(args) -> date:
    """--until YYYY-MM-DD, or --months N: the last day of N months from today."""
    import calendar
    from datetime import timedelta
    if args.until:
        return date.fromisoformat(args.until)
    today, months = date.today(), args.months or 1
    year, month = divmod(today.month - 1 + months, 12)
    year, month = today.year + year, month + 1
    return date(year, month, min(today.day, calendar.monthrange(year, month)[1])) - timedelta(days=1)


def cmd_license(args) -> int:
    import shutil
    from . import licensing as L
    from .quote import load_prices
    from .service import is_running, ui_lang
    from .setup_text import text
    lang = ui_lang()
    t = lambda key, **kw: text(key, lang, **kw)   # noqa: E731
    if args.action == "keygen":
        try:
            kid, path = L.keygen(args.label)
        except L.LicenseError:
            print(t("lic.keygen_exists", path=L.vendor_dir() / L.SIGNING_KEY))
            return 1
        print(t("lic.keygen_done", path=path, kid=kid, keys=L.keys_file()))
        return 0
    if not L.enforced():
        print(t("lic.off", keys=L.keys_file()))
        return 1
    company = _company_path(args)
    folder, cfg = Path(company).resolve().parent, load_company(company)
    if args.action == "install":
        if not args.file:
            print("./bin/agentco license install license.json")
            return 1
        try:
            lic = L.read(Path(args.file), cfg.company.id)
        except L.LicenseError as exc:
            print("✗ " + t("lic.invalid", why=t("lic.e." + exc.code)))
            return 1
        target = folder / L.FILE
        if not (target.exists() and Path(args.file).resolve() == target.resolve()):
            shutil.copyfile(args.file, target)
        print(t("lic.installed", id=lic.id, customer=lic.customer, until=lic.valid_until))
        if is_running(folder)[0]:
            print("  " + t("lic.restart"))
        return 0
    cat = company_catalog(args, company)
    wanted = resolve(cat, cfg)                       # everything company.yaml switches on: what is being sold
    if args.action == "issue":
        if not wanted.ok:
            print(t("lic.plan_bad"))
            return 1
        ours, vendor_yaml, _ = load_prices(create=False)
        contact = args.contact if args.contact is not None else ("" if ours.example else ours.vendor.contact)
        if args.contact is None and ours.example:      # an example phone number must never reach a client's people
            print(t("lic.example_contact", path=vendor_yaml))
        try:
            doc = L.issue(wanted, cat, _until(args), grace_days=args.grace, customer=args.customer or "", contact=contact)
        except L.LicenseError as exc:
            if exc.code == "no_key":
                print(t("lic.no_key", path=L.vendor_dir() / L.SIGNING_KEY))
            elif exc.code == "untrusted":
                print(t("lic.untrusted_key", keys=L.keys_file()))
            else:
                print(f"✗ {exc}")
            return 1
        out = Path(args.out) if args.out else folder / L.FILE
        out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        lic = L.License(doc["payload"])
        print(t("lic.issued", id=lic.id, customer=lic.customer, until=lic.valid_until, grace=lic.grace_days, path=out,
                what=t("lic.what", d=len(lic.departments), a=len(wanted.agents))))
        return 0
    try:                                             # show
        lic = L.read(folder / L.FILE, cfg.company.id)
    except L.LicenseError as exc:
        print("✗ " + (t("lic.st.missing") if exc.code == "missing" else t("lic.st.invalid", why=t("lic.e." + exc.code))))
        return 1
    state = {"valid": lambda: t("lic.st.valid", until=lic.valid_until, days=(lic.valid_until - date.today()).days, grace=lic.grace_days),
             "grace": lambda: t("lic.st.grace", until=lic.valid_until, stop=lic.stops_on),
             "ended": lambda: t("lic.st.ended", until=lic.valid_until)}[lic.state()]()
    covers = []
    for dept, agents in sorted(lic.departments.items()):
        names = ["*"] if agents == "*" else [a + (f" ×{lic.copies(dept + '.' + a)}" if lic.copies(dept + "." + a) > 1 else "") for a in agents]
        covers.append(f"{dept}: {', '.join(names)}")
    if lic.payload.get("packages"):
        covers.append("packages: " + ", ".join(lic.payload["packages"]))
    counts: Dict[str, int] = {}
    for full in wanted.agents:
        counts[full.split("#")[0]] = counts.get(full.split("#")[0], 0) + 1
    left = [b for b in counts if not lic.covers(b)] + [f"{b} ×{n} ({lic.copies(b)})" for b, n in counts.items()
                                                       if lic.covers(b) and n > lic.copies(b)]
    left += [f"package {p}" for p in wanted.packages if not lic.covers_package(p)]
    print(t("lic.show_head", id=lic.id, customer=lic.customer))
    for label, value in (("lic.show_state", ("● " if lic.state() == "valid" else "⚠ ") + state),
                         ("lic.show_covers", "; ".join(covers)),
                         ("lic.show_left", (", ".join(left) + " — " + t("lic.show_left_note")) if left else t("lic.show_left_none")),
                         ("lic.show_contact", lic.contact or "—")):
        print(f"  {t(label):<10} {value}")
    return 0


def cmd_quote(args) -> int:
    from pydantic import ValidationError
    from .quote import QuoteError, build, load_prices, next_id, render
    from .service import ui_lang
    from .setup_text import text
    lang = ui_lang()
    company = _company_path(args)
    folder, cfg = Path(company).resolve().parent, load_company(company)
    try:
        prices, path, made = load_prices()
    except (ValidationError, ValueError) as exc:
        print(text("q.prices_bad", lang, path=_vendor_file(), err=str(exc).splitlines()[0]))
        return 1
    if made:
        print(text("q.prices_made", lang, path=path))
    cat = company_catalog(args, company)
    plan = resolve(cat, cfg)                         # everything company.yaml switches on: what is being sold
    if not plan.ok:
        print(text("q.plan_bad", lang))
        return 1
    doc_lang = args.lang or (cfg.company.language if cfg.company.language in ("en", "uz") else "en")
    quotes = Path(args.out).parent if args.out else folder / "quotes"
    try:
        q = build(plan, cat, prices, doc_lang, args.discount, args.months, quote_id=next_id(quotes, cfg.company.id))
    except QuoteError as exc:
        print(text("q.prices_bad", lang, path=path, err=exc))
        return 1
    out = Path(args.out) if args.out else quotes / f"{q.id}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(q), encoding="utf-8")
    from .quote import money
    print(text("q.done", lang, id=q.id, customer=q.customer, monthly=money(q.monthly + q.monthly_tax, q.currency, lang),
               once=money(q.once_total + q.once_tax, q.currency, lang), first=money(q.first_payment, q.currency, lang), path=out))
    if prices.example:
        print(text("q.example_note", lang, path=path))
    return 0


def _vendor_file() -> Path:
    from .quote import vendor_file
    return vendor_file()


def cmd_add_remove(args) -> int:
    from .switch import ManageError, add, company_lock, read_company, remove, write_company
    company = _company_path(args)
    cat = company_catalog(args, company)
    with company_lock(Path(company)):                  # a running bot may be adding a person at the same moment
        header, data = read_company(Path(company))
        try:
            for name in args.names:
                done = add(cat, data, name, args.set or [], args.capability, getattr(args, "mode", None)) if args.cmd == "add" \
                    else remove(cat, data, name, args.force)
                for line in done:
                    print(f"  {'+' if args.cmd == 'add' else '-'} {line}")
        except ManageError as exc:
            print(f"Nothing changed: {exc}", file=sys.stderr)
            return 1
        write_company(Path(company), header, data)
    code = _summary(cat, company)
    from .service import is_running
    if code == 0 and is_running(Path(company).resolve().parent)[0]:
        print("  Restart to apply: ./bin/agentco restart")
    return code


def cmd_packages(args) -> int:
    from .service import find_company
    found = find_company(args.company)
    company = str(found / "company.yaml") if found and (found / "company.yaml").exists() else None
    cat = company_catalog(args, company) if company else load_catalog(Path(args.marketplace))
    plan = resolve(cat, load_company(company)) if company else None
    on = lambda key, pool: "●" if plan is not None and key in pool else "○"   # noqa: E731
    print("Packages (agentco add <id>):")
    for p in cat.packages.values():
        print(f"  {on(p.id, plan.packages if plan else {})} {p.id:<22} {p.version:<8} {p.origin:<8} {text_of(p.name, args.lang)}")
    print("\nDepartments (agentco add <id>, agents: agentco add <dept>.<agent>):")
    for d in sorted(cat.departments.values(), key=lambda d: d.number):
        extra = f" [package {d.package}]" if d.package else ""
        print(f"  {on(d.id, plan.departments if plan else {})} {d.id:<22} {len(d.agents):>2} agents  {text_of(d.name, args.lang)}{extra}")
    print("\nConnectors (agentco add <id>):")
    used = {c.connector for c in plan.connectors.values()} if plan else set()
    for c in cat.connectors.values():
        print(f"  {'●' if c.id in used else '○'} {c.id:<22} {','.join(c.capabilities):<14} {c.status}")
    return 0


def cmd_make(args) -> int:
    from . import scaffold
    root = Path(args.marketplace)
    try:
        if args.kind == "package":
            made = scaffold.make_package(args.id, Path(args.into) if args.into else root / "packages")
        elif args.kind == "department":
            made = scaffold.make_department(args.id, Path(args.into) if args.into else root)
        elif args.kind == "agent":
            cat = load_catalog(root, company_dir=Path(args.client) if args.client else None)
            made = scaffold.make_agent(args.id, cat, args.tier)
        else:
            if not args.capability:
                raise scaffold.ScaffoldError("a connector needs --capability (e.g. pos, stock, pos,stock, crm)")
            made = scaffold.make_connector(args.id, args.capability, Path(args.into) if args.into else root,
                                           base_url=args.base_url or "", auth=args.auth)
    except scaffold.ScaffoldError as exc:
        print(f"Nothing created: {exc}", file=sys.stderr)
        return 1
    print("Created:\n  " + "\n  ".join(made))
    if args.kind == "connector":
        print(f"Next: fill in the _real_* functions from the system's API docs, then `make test` and "
              f"`./bin/agentco check {args.id}` (demo) / `--real` (with a company's key). docs/integrations.md")
    else:
        print("Next: edit the files, then `make test` (the catalog check validates them).")
    return 0


def cmd_signin(args) -> int:
    """A connector that signs in to an account instead of taking keys (higgsfield-mcp): its own signin.py, run with the
    company's folder and .env; what it keeps goes to that .env (docs/integrations.md)."""
    import importlib.util
    import os
    from .envfile import read_env
    from .service import ui_lang
    from .setup_text import text
    lang, d = ui_lang(), _svc_dir(args)
    path = DEFAULT_MARKETPLACE_PATH / "connectors" / args.connector / "signin.py"
    if not path.exists():
        print(text("signin.none", lang, connector=args.connector))
        return 2
    os.environ.update(read_env(d / ".env"))
    os.environ["COMPANY_DIR"] = str(d)
    spec = importlib.util.spec_from_file_location(f"signin_{args.connector.replace('-', '_')}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module.main(d, lambda key, **kw: print(text(key, lang, **kw)), lambda key: input(text(key, lang)),
                       tools=args.tools, forget=args.forget, check=args.check)


def cmd_check(args) -> int:
    """Check a connector the way a company will use it: every question that only reads, once, in demo mode or with
    --real and the company's own key from its .env; each answer is checked against the capability's contract. Nothing
    that changes data is ever called. --json: one JSON object for the web page (apps/pages/services/data.py), with a few rows of each
    answer; --env-stdin: keys to try (a JSON object on standard input, over the company's .env), never on disk;
    --config-stdin: settings to try for a connector that comes with a package (a spreadsheet's columns), not saved. A
    question the system has no data for at all ({"unavailable": true}) is shown as skipped, not as a failure.
    With --real a python connector's own hooks are used: bind() gets the company's database, opened read-only (the
    staff list, Smartup's kept orders, the Marketing page's copy: what the running company would answer from);
    check_sample(tool, args) gives real arguments for a sample that only fits demo data (a real competitor, a visit
    kept), or a reason to skip; probe() checks the keys no question uses (amoCRM's seller fields, a balance), each row
    {"key", "ok", "detail"}. A question that answers with the company's `brands` (several accounts, none named) is
    asked once per brand."""
    import os
    import tempfile
    import time as _time
    from . import contracts
    from .catalog import tools_for
    from .runtime.connectors import ConnectorError, load_tools
    from .switch import read_company
    from .service import find_company, runtime_env, ui_lang
    from .setup_text import text
    lang = ui_lang()
    t = lambda k, **kw: text(k, lang, **kw)   # noqa: E731
    quiet = getattr(args, "json", False)
    say = (lambda line: None) if quiet else print   # noqa: E731
    company = find_company(getattr(args, "company", None))
    company = company if company and (company / "company.yaml").exists() else None
    cat = load_catalog(Path(args.marketplace), company_dir=company)
    conn = cat.connectors.get(args.id)
    report: Dict[str, Any] = {"connector": args.id, "mode": "real" if args.real else "mock", "ok": False, "tools": []}

    def done(code: int, problem: str = "") -> int:
        if quiet:
            report["ok"], report["problem"] = code == 0, problem
            print(json.dumps(report, ensure_ascii=False, default=str))
        return code
    if conn is None or not conn.modes:
        say(f"✗ {t('ck.unknown', id=args.id, ids=', '.join(sorted(c.id for c in cat.connectors.values() if c.modes)))}")
        return done(1, "unknown")
    mode = "real" if args.real else "mock"
    if mode not in conn.modes:
        say(f"✗ {t('ck.no_mode', id=args.id, mode=mode)}")
        return done(1, "no_mode")
    if company:
        os.environ.update(runtime_env(company))            # the company's own keys
    if getattr(args, "env_stdin", False):                  # keys being tried on the web page, before they are saved
        given = json.loads(sys.stdin.read() or "{}")
        os.environ.update({k: str(v) for k, v in given.items() if k in conn.keys() and v})
    settings: Dict[str, Any] = {}                          # a package's connector gets the package's settings
    if conn.package and conn.package in cat.packages:
        settings = dict(cat.packages[conn.package].config)
        if company:
            own = (read_company(company / "company.yaml")[1].get("packages") or {}).get(conn.package)
            settings.update((own.get("config") or {}) if isinstance(own, dict) else {})
        if getattr(args, "config_stdin", False):           # a mapping being tried on the web page, before it is saved
            settings = json.loads(sys.stdin.read() or "{}")
    missing = [v for v in conn.env if not os.environ.get(v)] if mode == "real" else []
    if missing:
        say(f"✗ {', '.join(missing)}")
        report["missing"] = missing
        return done(1, "missing")
    say(t("ck.title", name=conn.name, mode=mode))
    bad = 0
    scratch = tempfile.TemporaryDirectory(prefix="agentco-check-")    # a voice tool's sample audio and answer
    db: Dict[str, Any] = {}                                          # the company's database, read-only, once
    hooks: Dict[str, Any] = {}
    contract_of: Dict[str, Any] = {}
    probed = False

    def bound(module: Any) -> None:
        """A connector that answers from the company's own tables gets them, read-only, as in the running company."""
        if mode != "real" or not company or not callable(getattr(module, "bind", None)):
            return
        if "store" not in db:
            from .service import ServiceError, company_store
            try:
                db["store"] = company_store(company, migrate=False, pool_max=1, read_only=True)
            except ServiceError as exc:
                db["store"], report["database"] = None, str(exc)[:200]
        if db["store"] is not None:
            module.bind(db["store"], company)

    def sampled(name: str, given: Dict[str, Any]) -> Any:
        """The arguments to ask with: the contract's sample, or the connector's real ones (check_sample, --real)."""
        fix = hooks.get("check_sample")
        if mode != "real" or not callable(fix):
            return given
        try:
            better = fix(name, dict(given))
        except Exception as exc:  # noqa: BLE001 — a hook that fails leaves the sample as it was
            report.setdefault("hook_errors", []).append(f"{name}: {type(exc).__name__}")
            return given
        return better if isinstance(better, (dict, str)) else given

    def ask(fn: Any, cap: str, name: str, given: Dict[str, Any], brand: str = "") -> List[Dict[str, Any]]:
        """One question, checked against its contract: its row, or a row per brand when it needs one (the brands at
        once: a connector that names `brands` keeps each brand's account per thread, as instagram and meta-ads do)."""
        row: Dict[str, Any] = {"capability": cap, "tool": name, **({"brand": brand} if brand else {})}
        t0 = _time.time()
        try:
            answer = fn(**given)
        except Exception as exc:  # noqa: BLE001 — shown, not raised: the next tool is still checked
            answer = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
        took = _time.time() - t0
        row["seconds"] = round(took, 2)
        label = f"{cap}:{name}" + (f" · {brand}" if brand else "")
        if isinstance(answer, dict) and answer.get("error") and not brand and "brand" not in given \
                and isinstance(answer.get("brands"), list) and answer["brands"]:
            from concurrent.futures import ThreadPoolExecutor
            brands = [str(b) for b in answer["brands"] if str(b).strip()][:20]

            def each(brand_name: str) -> List[Dict[str, Any]]:     # several accounts: each is asked on its own
                one = sampled(name, {**given, "brand": brand_name})
                if isinstance(one, str):
                    say(f"  · {label} · {brand_name} — {one}")
                    return [{**row, "brand": brand_name, "ok": None, "unavailable": True, "error": one[:300]}]
                return ask(fn, cap, name, one, brand_name)
            with ThreadPoolExecutor(max_workers=min(6, len(brands))) as pool:
                return [r for rows in pool.map(each, brands) for r in rows]
        if isinstance(answer, dict) and answer.get("error") and answer.get("unavailable"):
            say(f"  · {label} — {answer['error']}")                 # the data is not in this system: not a failure
            return [{**row, "ok": None, "unavailable": True, "error": str(answer["error"])[:300]}]
        if isinstance(answer, dict) and answer.get("error"):
            say(f"  ✗ {label} — {answer['error']}")
            return [{**row, "ok": False, "error": str(answer["error"])[:300]}]
        contract = contract_of.get(name)
        issues = contracts.problems(contract.returns, answer) if contract else []
        if issues:
            say(f"  ✗ {label} — " + "; ".join(issues[:3]))
            return [{**row, "ok": False, "error": "; ".join(issues[:3])}]
        rows_n = next((len(v) for v in answer.values() if isinstance(v, list)), None) if isinstance(answer, dict) else None
        say(f"  ✓ {label}  ({took:.1f} s" + (f", {rows_n} " + t("ck.rows") if rows_n is not None else "") + ")")
        note = answer.get("note") if isinstance(answer, dict) and isinstance(answer.get("note"), str) else None
        if note:
            say(f"      {note}")
        return [{**row, "ok": True, "rows": rows_n, "demo": bool(isinstance(answer, dict) and answer.get("demo")),
                 "sample": _sample(answer), **({"note": note[:300]} if note else {})}]
    for cap in [c for c in conn.capabilities if not getattr(args, "capability", None) or c in args.capability]:
        mine = tools_for(cat, conn, cap)
        spec = {"connector": conn.id, "mode": mode, "transport": conn.transport, "entry": conn.entry,
                "tools": [x.model_dump() for x in mine], "package": conn.package}
        try:
            impl = load_tools(spec, Path(args.marketplace), config=settings)
        except ConnectorError as exc:
            say(f"  ✗ {cap}: {exc}")
            report["tools"].append({"capability": cap, "tool": None, "ok": False, "error": str(exc)[:300]})
            bad += 1
            continue
        module = getattr(impl, "module", None)
        bound(module)
        hooks = {k: getattr(module, k, None) for k in ("check_sample", "probe")}
        for tool in mine:
            if tool.write:
                say("  · " + t("ck.skip_write", tool=f"{cap}:{tool.name}"))
                report["tools"].append({"capability": cap, "tool": tool.name, "ok": None, "write": True})
                continue
            contract = contracts.tool(cap, tool.name, str(Path(args.marketplace)))
            contract_of[tool.name] = contract
            given = sampled(tool.name, dict(contract.sample) if contract else _front_sample(cap, tool.name, Path(scratch.name)))
            if isinstance(given, str):                             # the connector says why it cannot be asked here
                say(f"  · {cap}:{tool.name} — {given}")
                report["tools"].append({"capability": cap, "tool": tool.name, "ok": None, "unavailable": True,
                                        "error": given[:300]})
                continue
            got = ask(impl[tool.name], cap, tool.name, given)
            bad += sum(1 for r in got if r.get("ok") is False)
            report["tools"] += got
        if mode == "real" and not probed and callable(hooks.get("probe")):
            probed = True                                          # the keys no question uses, once per connector
            try:
                found = list(hooks["probe"]() or [])
            except Exception as exc:  # noqa: BLE001 — a probe that breaks is a failed row, not a crash
                found = [{"key": conn.id, "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:200]}"}]
            for p in found:
                ok, detail = p.get("ok"), str(p.get("detail") or "")[:300]
                row = {"capability": "keys", "tool": str(p.get("key") or "?"), "ok": ok, "probe": True}
                if ok is False:
                    bad += 1
                    say(f"  ✗ {row['tool']} — {detail}")
                    report["tools"].append({**row, "error": detail})
                else:
                    say(f"  {'✓' if ok else '·'} {row['tool']} — {detail}")
                    report["tools"].append({**row, **({"note": detail} if detail else {})})
    if db.get("store") is not None:
        db["store"].close()
    scratch.cleanup()
    say(t("ck.ok") if not bad else t("ck.bad", n=bad))
    return done(0 if not bad else 1)


def cmd_read(args) -> int:
    """One question that only reads, asked of the system that answers it for this company — its connector and mode
    from the company's plan, its keys from the company's .env, as the runtime would — and the whole answer printed as
    JSON (the web pages run it in a process of its own, so a key never reaches the pages' server: Marketing →
    Connections' readiness). A tool that changes anything is refused."""
    import os
    from .runtime.connectors import ConnectorError, load_tools
    from .service import ensure_build, find_company, runtime_env
    from .switch import read_company

    def fail(message: str, code: str) -> int:
        print(json.dumps({"error": message, "code": code}, ensure_ascii=False))
        return 1
    company = find_company(getattr(args, "company", None))
    if not company or not (company / "company.yaml").exists():
        return fail("no company here (--company)", "no_company")
    cap, _, tool = str(args.what).partition(":")
    org = json.loads(ensure_build(company, Path(args.marketplace)).read_text(encoding="utf-8"))
    spec = (org.get("connectors") or {}).get(cap)
    if not spec:
        return fail(f"no system answers {cap} in this company", "no_capability")
    known = {t.get("name"): t for t in spec.get("tools") or []}
    if tool not in known:
        return fail(f"{cap} has no question {tool} here", "no_tool")
    if known[tool].get("write"):
        return fail(f"{cap}:{tool} changes something: it is never run from here", "write")
    try:
        given = json.loads(args.args or "{}")
    except ValueError:
        return fail("--args must be a JSON object", "bad_args")
    os.environ.update(runtime_env(company))                 # the company's own keys, as its runtime has them
    if getattr(args, "env_stdin", False):                   # a brand typed on the page, tried before it is saved
        try:
            tried = json.loads(sys.stdin.read() or "{}")
        except ValueError:
            return fail("standard input must be a JSON object", "bad_env")
        if not isinstance(tried, dict) or any(not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", str(k)) for k in tried):
            return fail("standard input must map variable names to values", "bad_env")
        os.environ.update({str(k): str(v) for k, v in tried.items() if v not in (None, "")})
    settings: Dict[str, Any] = {}
    if spec.get("package"):
        own = (read_company(company / "company.yaml")[1].get("packages") or {}).get(spec["package"])
        settings = (own.get("config") or {}) if isinstance(own, dict) else {}
    try:
        impl = load_tools(spec, Path(args.marketplace), config=settings)
        answer = impl[tool](**(given if isinstance(given, dict) else {}))
    except (ConnectorError, TypeError) as exc:
        return fail(f"{type(exc).__name__}: {str(exc)[:200]}", "failed")
    print(json.dumps(answer, ensure_ascii=False, default=str))
    return 0 if not (isinstance(answer, dict) and answer.get("error")) else 1


def _front_sample(cap: str, tool: str, folder: Path) -> Dict[str, Any]:
    """Arguments for a tool the fronts use, which has no contract to take a sample from: a second of quiet to hear
    (speech), a word to say (tts). Real mode sends them for real, so a key is proven; it costs a fraction of a cent."""
    import wave
    if (cap, tool) == ("speech", "transcribe"):
        path = folder / "check.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(b"\0\0" * 16000)
        return {"path": str(path)}
    if (cap, tool) == ("tts", "speak"):
        return {"text": "Salom.", "folder": str(folder)}
    return {}


def _sample(answer: Any, rows: int = 3) -> Any:
    """A few rows of an answer, for the person checking a connection to see real data arrive (never stored)."""
    if isinstance(answer, dict):
        out: Dict[str, Any] = {}
        for k, v in list(answer.items())[:12]:
            out[k] = v[:rows] if isinstance(v, list) else v if not isinstance(v, str) else v[:200]
        return out
    return answer[:rows] if isinstance(answer, list) else answer


# ------------------------------------------------------------------ running a company on this machine

def _svc_dir(args):
    from .service import ServiceError, company_dir_or_fail
    from .telegram_api import adopt
    try:
        folder = company_dir_or_fail(getattr(args, "company", None))
        adopt(folder)              # its Bot API server for every Telegram call this command makes (agentco/telegram_api.py)
        return folder
    except ServiceError as exc:
        from .service import ui_lang
        from .setup_text import text
        if exc.code == "data.unreachable":               # two servers: the company's database out of reach
            raise SystemExit(text("data.unreachable", ui_lang(), detail=str(exc)))
        raise SystemExit(text("no_company", ui_lang()))


def _service_error(exc, lang: str) -> None:
    """What a person sees when start/stop/restart/ask cannot do their job: the reason and the fix, never a bare code."""
    from .setup_text import TEXT, text
    if exc.code == "no_key":
        print(text("run.no_key", lang))
    elif exc.code in ("db.missing", "db.connect"):
        key = "dr." + exc.code.replace(".", "_")
        print(f"✗ {text(key, lang, detail=str(exc))}")
        print(f"  {text(key + '.fix', lang)}")
    elif exc.code in ("lic.missing", "lic.invalid"):
        why = text("lic.e." + (str(exc) or "format"), lang)
        print(f"✗ {text(exc.code, lang, why=why)}")
        print(f"  {text('lic.fix', lang)}")
    elif exc.code.startswith("cc."):
        print(f"✗ {text(exc.code, lang, detail='')}")
        if exc.code + ".fix" in TEXT:
            print(f"  {text(exc.code + '.fix', lang)}")
    else:
        print(text("run.start_fail", lang, err=exc))
    if exc.log_tail:
        print(exc.log_tail)


def _offer_subscription_here(d: Path, lang: str, console=None, deps=None) -> bool:
    """No API key: offer the Claude subscription signed in on this computer (testing only), as `agentco setup` does.
    Only in an interactive terminal; a service never switches by itself."""
    if console is None and not sys.stdin.isatty():
        return False
    from .setup_wizard import Console, Deps, _wizard_from_existing
    w, _, _ = _wizard_from_existing(d, console or Console(lang), deps or Deps(), load_catalog(DEFAULT_MARKETPLACE_PATH))
    if not w._offer_subscription():
        return False
    w._persist_provider()
    return True


def cmd_setup(args) -> int:
    if args.web:
        from .service import save_ui_lang
        from .config.server import serve_setup
        if args.lang:
            save_ui_lang(args.lang)
        return serve_setup(args.company, port=args.port, open_browser=not args.no_open)
    from .setup_wizard import run
    return 0 if run(args.company, args.lang, marketplace=Path(args.marketplace)) else 1


def cmd_start(args, _retry: bool = True) -> int:
    from .service import ServiceError, start, ui_lang
    from .setup_text import text
    lang, d = ui_lang(), _svc_dir(args)
    try:
        st = start(d, port=args.port)
    except ServiceError as exc:
        _service_error(exc, lang)
        if exc.code == "no_key" and _retry and _offer_subscription_here(d, lang):
            return cmd_start(args, _retry=False)
        return 1
    if st.get("already"):
        print(text("run.already", lang, pid=st["pid"]))
    else:
        print(text("run.started", lang, pid=st.get("pid") or st.get("via"), log=st.get("log", "")))
    return 0


def cmd_stop(args) -> int:
    from .service import ServiceError, stop, ui_lang
    try:
        print("stopped" if stop(_svc_dir(args)) else "not running")
    except ServiceError as exc:
        _service_error(exc, ui_lang())
        return 1
    return 0


def cmd_restart(args, _retry: bool = True) -> int:
    from .service import ServiceError, restart, ui_lang
    from .setup_text import text
    lang, d = ui_lang(), _svc_dir(args)
    try:
        st = restart(d)
    except ServiceError as exc:
        _service_error(exc, lang)
        if exc.code == "no_key" and _retry and _offer_subscription_here(d, lang):
            return cmd_restart(args, _retry=False)
        return 1
    print(text("run.started", lang, pid=st.get("pid") or st.get("via"), log=st.get("log", "")))
    return 0


def cmd_status(args) -> int:
    from .service import ServiceError, status, ui_lang
    from .setup_text import text
    lang, d = ui_lang(), _svc_dir(args)
    try:
        st = status(d)
    except ServiceError as exc:
        print(exc)
        return 1
    t = lambda k, **kw: text(k, lang, **kw)   # noqa: E731
    how = t("st.via", kind=st["how"]) if st["how"] != "background" else t("st.background")
    state = f"{t('st.running')} ({how}{', pid ' + str(st['pid']) if st['pid'] else ''})" if st["running"] else t("st.stopped")
    beat = t("st.heartbeat", secs=int(st["heartbeat"])) if st["heartbeat"] is not None else t("st.no_heartbeat")
    tg = t("st.tg_line", bot="on" if st["telegram"] else "off", owner=st["owner"] or t("st.not_linked"), groups=st["groups"])
    print(f"{st['name']}")
    claude = t("st.sub") if st["provider"] == "claude-code" else t("st.api")
    for label, value in (("st.state", f"{state} · {beat}"), ("st.claude", claude),
                         ("st.staff", t("st.staff_line", d=st["departments"], a=st["agents"], p=", ".join(st["packages"]) or "—")),
                         ("st.telegram", tg),
                         ("st.fronts", ", ".join(f"{f['id']} {'●' if f['ready'] else '○'}" for f in st.get("fronts", [])) or "—"),
                         ("st.db", f"● {st['db']['url']}" if st["db"]["ok"] else f"✗ {st['db']['detail']}"),
                         ("st.today", t("st.today_sub", approvals=st["approvals"]) if st["provider"] == "claude-code"
                          else t("st.today_line", spent=f"{st['spent']:.2f}", budget=f"{st['budget']:.2f}", approvals=st["approvals"])),
                         ("st.freeze", _freeze_line(st.get("frozen"), lang)),
                         *((("st.license", _license_line(st["license"], lang)),) if st.get("license") else ()),
                         ("st.backup", _backup_line(st.get("backup") or {}, lang)),
                         ("st.folder", st["folder"]), ("st.log", st["log"])):
        print(f"  {t(label):<10} {value}")
    return 0 if st["running"] else 3


def _freeze_line(state: Optional[Dict[str, Any]], lang: str, sentence: bool = False, already: bool = False) -> str:
    """The freeze as `agentco status` and `agentco freeze` say it (docs/permissions.md → Freeze)."""
    from .runtime.clock import local
    from .setup_text import text
    if not state:
        return text("fz.not" if sentence else "fz.st.off", lang)
    since = local(state["since"]).strftime("%d.%m.%Y %H:%M") if state.get("since") else "?"
    key = "fz.already_on" if already else "fz.since" if sentence else "fz.st.on"
    return text(key, lang, since=since, by=state.get("by") or "?")


def cmd_freeze(args) -> int:
    """The owner's switch on the server (docs/permissions.md → Freeze): on = agents keep answering, but nothing is
    changed, asked for in money, run from an approval or spent, until off. Audited with who (this terminal's user); the
    running company sees it within seconds, without a restart."""
    import getpass
    from .service import ServiceError, company_store, ui_lang
    from .setup_text import text
    lang, d = ui_lang(), _svc_dir(args)
    try:
        store = company_store(d, migrate=args.action != "status")      # flipping it may make its table first
    except ServiceError as exc:
        _service_error(exc, lang)
        return 1
    try:
        if args.action == "status":
            print(_freeze_line(store.frozen(), lang, sentence=True))
            return 0
        try:
            who = getpass.getuser()
        except Exception:  # noqa: BLE001 — no user name here: still recorded as this server's terminal
            who = "?"
        out = store.set_frozen(args.action == "on", f"terminal:{who}", via="terminal")
        if out["changed"]:
            print(text("fz.on" if out["frozen"] else "fz.off", lang))
        elif out["frozen"]:
            print(_freeze_line({"since": out["since"], "by": out["by"]}, lang, already=True))
        else:
            print(text("fz.not", lang))
        return 0
    finally:
        store.close()


def _backup_line(info: Dict[str, Any], lang: str) -> str:
    from .backup import ago
    from .setup_text import text
    state = info.get("state", "none")
    if state == "ok":
        return text("bk.st.ok", lang, at=str(info.get("at", "?")).replace("T", " ")[:16], ago=ago(info.get("ago"), lang),
                    n=info.get("n", 0))
    if state == "failed":
        return text("bk.st.failed", lang, at=str(info.get("at") or "?").replace("T", " ")[:16], error=info.get("error") or "?")
    return text("bk.st." + state, lang)


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def cmd_backup(args) -> int:
    from . import backup as B
    from .service import is_running, stop, ui_lang
    from .setup_text import text
    lang = ui_lang()
    t = lambda key, **kw: text(key, lang, **kw)   # noqa: E731
    try:
        if args.action == "restore":
            if not args.file:
                print("./bin/agentco backup restore <file> [--company <folder>]")
                return 1
            folder = Path(args.company).expanduser() if args.company else _svc_dir(args)   # a new server: no company yet
            manifest = B.manifest_of(Path(args.file))
            if not args.yes:
                if not sys.stdin.isatty():
                    print(t("bk.no_terminal"))
                    return 1
                if input(t("bk.restore_ask", company=manifest.get("name") or manifest["company"],
                           created=str(manifest.get("created", "?")).replace("T", " "))).strip().lower() not in ("yes", "ha"):
                    print(t("bk.restore_no"))
                    return 1
            if (folder / "company.yaml").exists() and is_running(folder)[0]:
                print(t("bk.restore_stop"))
                stop(folder)
            done = B.restore(Path(args.file), folder)
            print(t("bk.restore_done", file=Path(args.file).name, created=str(done["created"]).replace("T", " "),
                    rows=sum(done["rows"].values())))
            return 0
        folder = _svc_dir(args)
        if args.action == "list":
            kept = B.list_backups(folder)
            if not kept:
                print(t("bk.none"))
                return 0
            print(t("bk.list_head", n=len(kept), folder=kept[0].parent))
            for f in kept:
                m = B.manifest_of(f)
                print(f"  {f.name:<44} {_size(f.stat().st_size):>9}  {sum((m.get('rows') or {}).values()):>8} rows")
            return 0
        if args.action == "check":
            r = B.check(folder, Path(args.file) if args.file else None)
            name = Path(r["file"]).name
            if not r["restored"]:
                print("! " + t("bk.check_listed", file=name, tables=r["tables"], why=r.get("why", "")))
                return 0
            if r["matches"]:
                print("✓ " + t("bk.check_ok", file=name, tables=len(r["rows"]), rows=sum(r["rows"].values())))
                return 0
            diff = ", ".join(f"{k} {r['manifest']['rows'].get(k)}→{v}" for k, v in r["rows"].items() if r["manifest"]["rows"].get(k) != v)
            print("✗ " + t("bk.check_diff", file=name, diff=diff))
            return 1
        file = B.make(folder)
        kept = B.list_backups(folder)
        print("✓ " + t("bk.done", file=file.name, size=_size(file.stat().st_size), rows=B.last(folder).get("rows", 0),
                       n=len(kept), folder=file.parent))
        return 0
    except B.BackupError as exc:
        print("✗ " + t("bk.e." + exc.code.split(".", 1)[1], detail=str(exc)))
        return 1


def _license_line(info: Dict[str, Any], lang: str) -> str:
    from .service import lic_why
    from .setup_text import text
    if info.get("state") == "valid":
        return f"● {info['id']} · " + text("lic.st.valid", lang, until=info["valid_until"], days=info["days_left"],
                                           grace=(date.fromisoformat(info["stops_on"]) - date.fromisoformat(info["valid_until"])).days - 1)
    if info.get("state") == "grace":
        return "⚠ " + text("lic.st.grace", lang, until=info["valid_until"], stop=info["stops_on"])
    return "✗ " + lic_why(info, lang)


def cmd_logs(args) -> int:
    from .service import logs
    logs(_svc_dir(args), args.lines, args.follow)
    return 0


def cmd_doctor(args) -> int:
    from .service import ui_lang
    from .setup_wizard import Console, print_doctor
    return 1 if print_doctor(_svc_dir(args), Console(ui_lang())) else 0


def cmd_ask(args) -> int:
    from .service import ServiceError, ask_company, ui_lang
    from .setup_text import text
    from .checks import claude_error
    from .runtime.engine import BudgetExceeded
    lang = ui_lang()
    from .progress import Progress
    d = _svc_dir(args)
    try:
        with Progress(lang) as progress:
            answer, cost, agent = ask_company(d, " ".join(args.text), args.agent, progress=progress.event)
    except ServiceError as exc:
        if exc.code == "who":
            print(f"✗ {exc}\n  {text('ag.hint', lang)}")
            return 1
        _service_error(exc, lang)
        if exc.code == "no_key" and getattr(args, "_retry", True) and _offer_subscription_here(d, lang):
            args._retry = False
            return cmd_ask(args)
        return 1
    except BudgetExceeded:
        print(text("dr.budget_hit.fix", lang))
        return 1
    except Exception as exc:  # noqa: BLE001 — a Claude API problem, explained instead of a traceback
        res = claude_error(exc)
        print(f"✗ {text(res.code, lang, detail=res.detail)}")
        from .setup_text import TEXT
        if res.code + ".fix" in TEXT:
            print(f"  {text(res.code + '.fix', lang)}")
        return 1
    print(answer)
    subscription = (load_company(d / "company.yaml").llm.provider == "claude-code")
    summary = text("pr.total_sub" if subscription else "pr.total", lang, secs=progress.elapsed(), steps=progress.steps, cost=f"{cost:.4f}")
    print(f"\n[{progress.who(agent)} · {summary}]", file=sys.stderr)
    return 0


def cmd_agents(args) -> int:
    import json as _json
    from .service import ServiceError, department_head, ensure_build, ui_lang
    from .setup_text import text
    lang, d = ui_lang(), _svc_dir(args)
    try:
        org = _json.loads(ensure_build(d).read_text(encoding="utf-8"))
    except ServiceError as exc:
        print(exc)
        return 1
    print(text("ag.title", lang, name=org["company"]["name"]))
    for dept, info in org["departments"].items():
        head = department_head(org, dept)
        print(f"\n{info['name']}   →  ./bin/agentco ask --agent {dept} \"…\"")
        for aid in info["agents"]:
            a = org["agents"][aid]
            mark = "★" if aid == head else " "
            persona = f"{a['persona']} · " if a.get("persona") else ""
            print(f"  {mark} {aid:<34} {persona}{a['name']}")
    print("\n" + text("ag.hint", lang))
    return 0


def cmd_invite(args) -> int:
    import json as _json
    from .checks import telegram_bot
    from .service import ensure_build, runtime_env, ui_lang
    from .setup_text import text
    lang, d = ui_lang(), _svc_dir(args)
    org = _json.loads(ensure_build(d).read_text(encoding="utf-8"))
    for dept in args.approver or []:
        if dept not in org["departments"]:
            print(text("inv.bad_dept", lang, dept=dept, depts=", ".join(org["departments"])))
            return 1
    front = (org.get("fronts") or {}).get(args.front) or ({"type": "telegram", "token_env": org["channels"]["telegram_bot_env"]}
                                                           if args.front == "main" else None)
    if not front or front["type"] != "telegram":
        print(f"✗ {text('fr.missing', lang, id=args.front)}")
        return 1
    res, me = telegram_bot(runtime_env(d).get(front["token_env"], ""))
    if not res.ok:
        print(text("inv.no_tg", lang) if res.code == "tg.missing" else f"✗ {text(res.code, lang, detail=res.detail)}")
        return 1
    from .who import departments_list, normalize, unknown
    reach = front.get("reach") or ["*"]
    if args.can_ask:
        bad = unknown(org["agents"], args.can_ask)
        if bad:
            print(f"✗ {text('pp.bad_access', lang, items=', '.join(bad), depts=departments_list(org))}")
            return 1
        can_ask = normalize(args.can_ask)
    elif "*" in reach:                                           # registration says whom they may ask
        print(f"✗ {text('inv.need_access', lang, name=args.name)}")
        return 1
    else:                                                         # a narrower bot: what that bot reaches
        can_ask = sorted({org["agents"][a]["department"] for a in reach if a in org["agents"]})
    scope = None if args.front == "main" else [args.front]      # invited to the HR bot = only the HR bot
    from .service import ServiceError, company_store
    try:
        store = company_store(d)
    except ServiceError as exc:
        print(f"✗ {exc}")
        return 1
    code = store.create_invite(args.name, args.role or "", args.approver or [], args.days, fronts=scope, can_ask=can_ask)
    store.close()
    print(text("inv.link", lang, name=args.name, days=int(args.days), link=f"https://t.me/{me['username']}?start={code}"))
    print(text("inv.access", lang, name=args.name, what=_access_text(can_ask, lang)))
    return 0


def _access_text(can_ask, lang: str) -> str:
    from .setup_text import MESSAGES
    from .who import everyone, items
    return MESSAGES["access_all"]["uz" if lang == "uz" else "en"] if everyone(can_ask) else ", ".join(items(can_ask))


def _print_fronts(d: Path, lang: str) -> None:
    from .fronts import front_lines
    from .setup_text import text
    print("\n".join(front_lines(d, lang)))
    print("\n" + text("fr.hint", lang))


def cmd_db(args) -> int:
    """The company's PostgreSQL database: status (default), create, import-sqlite <old .db file>."""
    import json as _json
    import os
    from .database import check, counts, create, create_as_system_admin, create_sql, import_sqlite
    from .envfile import write_env
    from .runtime.store import StoreError, safe_url
    from .service import ensure_build, runtime_env, ui_lang
    from .setup_text import TEXT, text
    lang, d = ui_lang(), _svc_dir(args)
    t = lambda k, **kw: text(k, lang, **kw)   # noqa: E731
    org = _json.loads(ensure_build(d).read_text(encoding="utf-8"))
    url = runtime_env(d).get("DATABASE_URL")
    if args.action == "create":
        if url and check(url)[0] and not args.force:
            print(t("db.exists", url=safe_url(url)))
            return 0
        try:
            new = create(org["company"]["id"], admin_url=args.admin_url, host=args.host, port=args.port)
        except StoreError:                                  # this user may not create databases (Linux): as `postgres`
            made, why = (None, "")
            if sys.platform.startswith("linux") and not args.admin_url:
                print(t("db.as_admin"))
                made, why = create_as_system_admin(org["company"]["id"], host=args.host, port=args.port)
            if made:
                write_env(d / ".env", {"DATABASE_URL": made}, {"DATABASE_URL": "this company's PostgreSQL database"})
                print(t("db.created", url=safe_url(made)))
                return 0
            if why:
                print(f"✗ {t('db.as_admin_failed', detail=why)}")
            sql, new = create_sql(org["company"]["id"], host=args.host, port=args.port)
            (d / "run").mkdir(exist_ok=True)
            f = d / "run" / "create-database.sql"
            f.write_text(sql, encoding="utf-8")
            os.chmod(f, 0o600)
            write_env(d / ".env", {"DATABASE_URL": new}, {"DATABASE_URL": "this company's PostgreSQL database"})
            print(t("db.run_as_admin", file=f))
            return 2
        write_env(d / ".env", {"DATABASE_URL": new}, {"DATABASE_URL": "this company's PostgreSQL database"})
        print(t("db.created", url=safe_url(new)))
        return 0
    if args.action == "import-sqlite":
        if not args.path or not Path(args.path).is_file():
            print(f"✗ {t('db.no_file', path=args.path or '')}")
            return 1
        if not url:
            print(f"✗ {t('dr.db_missing')}\n  {t('dr.db_missing.fix')}")
            return 1
        copied = import_sqlite(Path(args.path), url)
        print(t("db.imported", rows=", ".join(f"{k} {v}" for k, v in copied.items()), path=args.path))
        return 0
    ok, code, detail = check(url)
    if not ok:
        key = "dr." + code.replace(".", "_")
        print(f"✗ {t(key, detail=detail)}")
        if key + ".fix" in TEXT:
            print(f"  {t(key + '.fix')}")
        return 1
    print(f"✓ {detail}")
    for table, n in counts(url).items():
        print(f"  {table:<14} {n}")
    return 0


def cmd_data(args) -> int:
    """Where the company's own data is (docs/two-servers.md): status (default); connect (move a folder's data into
    its database on the company's own server: the address on standard input, never on the command line); save (now);
    reload (a new copy in memory from the database)."""
    import os
    from getpass import getpass

    from . import companydata as D
    from .database import check
    from .runtime.store import StoreError, safe_url
    from .service import ServiceError, find_company, is_running, ui_lang
    from .setup_text import text
    lang = ui_lang()
    t = lambda k, **kw: text(k, lang, **kw)   # noqa: E731
    try:
        if args.action == "connect":
            folder = Path(args.company or ".").expanduser().resolve()
            if D.is_live(folder) or D.remote(folder):
                print(t("data.already", home=D.home(folder)))
                return 0
            if is_running(folder)[0]:
                print(t("data.running"))
                return 1
            url = (getpass(t("data.url_ask") + ": ") if sys.stdin.isatty() else sys.stdin.readline()).strip()
            ok, code, detail = check(url)
            if not ok:
                print(t("data.unreachable", detail=detail or code))
                return 1
            live = D.adopt(folder, url, replace=args.replace)
            print(t("data.adopted", url=safe_url(url), files=D.status(live).get("files", 0), live=live))
            return 0
        folder = find_company(args.company)
        if folder is None:
            print(t("no_company"))
            return 1
        if args.action == "save":
            print(t("data.saved", **(D.sync(folder) or {"saved": 0, "removed": 0, "keys": 0})))
            return 0
        if args.action == "reload":
            print(t("data.reloaded", live=D.reload(folder, force=args.force)))
            return 0
        if args.action == "history":
            from .runtime.clock import local
            from .service import company_timezone
            os.environ.setdefault("COMPANY_TIMEZONE", company_timezone(folder))
            rows = D.history(folder, args.file)
            print(t("data.history_head") if rows else t("data.history_none"))
            for r in rows:
                print(f"  {r['id']:>6}  {local(r['saved_at']):%Y-%m-%d %H:%M}  {r['path']:<22} {r['size']:>8} B")
            return 0
        if args.action == "restore":
            if not args.version or not args.version.isdigit():
                print("./bin/agentco data restore <number from ./bin/agentco data history>")
                return 2
            print(t("data.restored", path=D.restore(folder, int(args.version)), n=args.version))
            return 0
        info = D.status(folder)
        if info["mode"] == "folder":
            print(t("data.st_folder", folder=folder))
            return 0
        print(t("data.st_database", home=info["home"], live=info["live"], files=info.get("files", 0)))
        print("  " + t("data.st_memory_ok" if info["in_memory"] else "data.st_memory_no"))
        print("  " + (t("data.st_unsaved", n=info["unsaved"], error=info.get("error") or "—") if info.get("unsaved")
                      else t("data.st_saved")))
        return 0
    except D.DataError as exc:
        print(t(exc.code, detail=str(exc)))
        return 1
    except (StoreError, ServiceError) as exc:
        print(t("data.unreachable", detail=str(exc)))
        return 1


def cmd_conversations(args) -> int:
    """What people and agents said to each other (docs/conversations.md): stats (default), search WORDS, forget --person."""
    from .runtime.clock import local
    from .runtime.conversations import Conversations
    from .runtime.store import Store, StoreError
    from .service import runtime_env, ui_lang
    from .setup_text import text
    lang, d = ui_lang(), _svc_dir(args)
    t = lambda k, **kw: text(k, lang, **kw)   # noqa: E731
    env = runtime_env(d)
    url = env.get("DATABASE_URL")
    if not url:
        print(f"✗ {t('dr.db_missing')}\n  {t('dr.db_missing.fix')}")
        return 1
    import os
    if env.get("COMPANY_TIMEZONE"):
        os.environ.setdefault("COMPANY_TIMEZONE", env["COMPANY_TIMEZONE"])
    try:
        store = Store(url, pool_max=2)
    except StoreError as exc:
        print(f"✗ {exc}")
        return 1
    conv = Conversations(store)
    try:
        if args.action == "search":
            words = " ".join(args.words or [])
            rows = conv.find(words, days=args.days, limit=args.limit, front=args.front)
            print(t("cv.found", n=len(rows)) if rows else t("cv.not_found"))
            for r in rows:
                who = r["sender"] or r["agent"] if r["direction"] == "in" else r["agent"]
                where = r["chat"] or r["chat_kind"]
                body = " ".join(r["body"].split())
                print(f"  {local(r['created_at']):%Y-%m-%d %H:%M} · {r['front']}/{where} · {who}: {body[:160]}"
                      + ("…" if len(body) > 160 else ""))
            return 0
        if args.action == "forget":
            if not args.person:
                print("--person NAME")
                return 2
            if not args.yes:
                print(t("cv.forget_ask", name=args.person))
                return 2
            done = conv.forget_member(args.person)
            if not done["messages"] and not done["chats"]:
                print(t("cv.unknown", name=args.person))
                return 1
            store.audit("cli", "person_forgotten", {"messages": done["messages"], "chats": done["chats"]})
            print(t("cv.forgot", name=args.person, **done))
            return 0
        stats = conv.stats(days=args.days)
        tot = stats["totals"]
        if not tot["questions"] and not tot["answers"]:
            print(t("cv.none"))
            return 0
        print(t("cv.head", days=args.days, **tot))
        print(t("cv.agents"))
        for a in stats["per_agent"][:20]:
            p50 = f"{a['p50']:.1f}s" if a["p50"] is not None else "—"
            p95 = f"{a['p95']:.1f}s" if a["p95"] is not None else "—"
            print(f"  {a['agent']:<34} {a['questions']:>6} · {a['failed']:>4} · {p50:>7} / {p95:<7} · ${a['cost_usd']:.2f}")
        if stats["people"]:
            print(t("cv.people"))
            for p in stats["people"][:10]:
                print(f"  {p['name']:<34} {p['questions']:>6} · ${p['cost_usd']:.2f}")
        if stats["inbox"]:
            print(t("cv.inbox", states=", ".join(f"{k} {v}" for k, v in sorted(stats["inbox"].items()))))
        return 0
    finally:
        store.close()


def _front_public(d: Path, args, t) -> int:
    """`agentco front public <id> --domain api.client.uz` (or --off): the API on the internet over HTTPS (public.py)."""
    from .public import PublicError, publish, urlhost
    if not args.off and not args.domain:
        print(t("pub.needs"))
        print("./bin/agentco front public " + args.id + " --domain api.yourcompany.uz")
        return 2
    try:
        out = publish(d, args.id, None if args.off else args.domain, say=lambda key, **kw: print("  " + t(key, **kw)))
    except PublicError as exc:
        print("✗ " + t(exc.code, **exc.params))
        return 1
    if args.off:
        print(t("pub.off"))
        return 0
    if out["api"]:
        print("✓ " + t("pub.done", url=out["url"]))
        return 0
    if out["https"]:
        print("! " + t("pub.done_down", url=out["url"]))
        return 0
    print("! " + t("pub.not_yet", url=out["url"], domain=urlhost(out["url"])))
    for line in (out.get("log") or "").splitlines():
        print("    " + line)
    return 1


def cmd_front(args) -> int:
    import getpass
    from .checks import telegram_bot
    from .fronts import FrontAdminError, add_front, remove_front
    from .service import ServiceError, ui_lang
    from .setup_text import TEXT, text
    lang, d = ui_lang(), _svc_dir(args)
    t = lambda k, **kw: text(k, lang, **kw)   # noqa: E731
    try:
        if args.action == "list" or not args.id:
            _print_fronts(d, lang)
            return 0 if args.action == "list" else 2
        if args.action == "remove":
            out = remove_front(d, args.id)
            print(t("fr.removed", id=args.id))
            if out["stranded"]:
                print("  " + t("fr.stranded", names=", ".join(out["stranded"])))
            return 0
        if args.action == "public":
            return _front_public(d, args, t)
        kind, token, me = ("api" if args.api else "telegram"), None, {}
        if kind == "telegram":
            sys.stdout.flush()
            token = getpass.getpass(t("fr.token", label=args.label or args.id) + ": ").strip()
            res, me = telegram_bot(token)
            if not res.ok:
                print(f"✗ {t(res.code, detail=res.detail)}")
                if res.code + ".fix" in TEXT:
                    print(f"  {t(res.code + '.fix')}")
                return 1
        fr = add_front(d, args.id, kind, entry=args.entry, reach=args.reach or "*", access=args.access, label=args.label,
                       secret=token, host=args.host, port=args.port, acts_for=args.acts_for, as_owner=args.as_owner,
                       approvals=args.approvals)
    except FrontAdminError as exc:
        print(f"✗ {t(exc.code, **exc.params)}")
        return 1
    except ServiceError as exc:
        print(exc)
        return 1
    import json as _json
    from .fronts import who
    from .service import ensure_build
    org = _json.loads(ensure_build(d).read_text(encoding="utf-8"))
    if kind == "telegram":
        print(t("fr.added_tg", label=fr["label"], bot=(me or {}).get("username", "?"), entry=who(org, fr["entry"])))
    else:
        print(t("fr.added_api", label=fr["label"], host=fr["host"], port=fr["port"], entry=who(org, fr["entry"]),
                env=fr["key_env"], folder=d))
    return 0


def _read_password(args, user: str, lang: str) -> str:
    """A password typed twice without echo, or one line of standard input (--password-stdin): never an argument,
    which the shell history and the process list would keep."""
    from .setup_text import text
    if args.password_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    import getpass
    first = getpass.getpass(text("users.pw1", lang, user=user))
    if getpass.getpass(text("users.pw2", lang)) != first:
        raise SystemExit(text("users.pw_mismatch", lang))
    return first


def cmd_users(args) -> int:
    """The company's web accounts (docs/web-access.md): who may open the monitor and the settings pages."""
    from .apps.accounts.passwords import PasswordError
    from .apps.accounts.rules import AccountError, temporary_password
    from .apps.accounts.services import Auth
    from .apps.accounts.permissions import PERMISSIONS
    from .service import ServiceError, company_store, ui_lang
    from .setup_text import text
    lang = ui_lang()
    d = _svc_dir(args)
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
            raise SystemExit("name the account: ./bin/agentco users " + args.action + " USERNAME")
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
                raise SystemExit("give the roles: --role owner|admin|viewer|installer (several: --role owner,installer)")
            accounts.set_roles(user["id"], roles)
            print(text("users.roles_done", lang, user=user["username"], roles=", ".join(sorted(set(roles)))))
        elif args.action in ("disable", "enable"):
            status = "disabled" if args.action == "disable" else "active"
            accounts.set_status(user["id"], status)
            print(text("users.status_done", lang, user=user["username"], status=status))
        elif args.action == "signout":
            print(text("users.signed_out", lang, user=user["username"], n=auth.sessions.end_user(user["id"])))
        return 0
    except (AccountError, PasswordError) as exc:
        print(text(exc.code, lang, **(getattr(exc, "detail", None) or {})))
        return 1
    finally:
        auth.close()


def cmd_people(args) -> int:
    import json as _json
    from .people import PeopleError, people, remove_person
    from .service import ensure_build, ui_lang
    from .setup_text import text
    lang, d = ui_lang(), _svc_dir(args)
    if args.action == "remove":
        try:
            removed = remove_person(d, args.who or "")
        except PeopleError as exc:
            print(f"✗ {text(exc.code, lang, detail=str(exc))}")
            return 1
        print(text("pp.removed", lang, name=removed["name"]))
        return 0
    if args.action == "set":
        from .people import set_access
        from .who import departments_list, normalize, unknown
        org = _json.loads(ensure_build(d).read_text(encoding="utf-8"))
        if args.can_ask:
            bad = unknown(org["agents"], args.can_ask)
            if bad:
                print(f"✗ {text('pp.bad_access', lang, items=', '.join(bad), depts=departments_list(org))}")
                return 1
        fronts = "keep" if args.fronts is None else (None if args.fronts.strip().lower() in ("all", "*") else
                                                       [f.strip() for f in args.fronts.split(",") if f.strip()])
        try:
            person = set_access(d, args.who or "", can_ask=normalize(args.can_ask) if args.can_ask else None,
                                approver_for=[x.strip() for x in args.approver.split(",") if x.strip()] if args.approver else None,
                                fronts=fronts)
        except PeopleError as exc:
            print(f"✗ {text(exc.code, lang, detail=str(exc))}")
            return 1
        print(text("pp.set", lang, name=person["name"], what=_access_text(person.get("can_ask"), lang) if person.get("can_ask") is not None
                   else text("pp.open", lang)))
        return 0
    listed = people(d)
    print(text("pp.title", lang, n=len(listed)))
    for p in listed:
        tags = [text("pp.owner_mark", lang)] if p.get("owner") else []
        if not p.get("owner") and (p.get("can_ask") is not None or not p.get("roles")):   # with roles: their roles say
            tags.append(text("pp.can_ask", lang, what=_access_text(p["can_ask"], lang)) if p.get("can_ask") is not None
                        else text("pp.open", lang))
        if p.get("approver_for"):
            tags.append(text("pp.approves", lang, depts=", ".join(p["approver_for"])))
        if p.get("roles"):
            tags.append(text("pp.roles", lang, roles=", ".join(str(r) for r in p["roles"])))
        print(f"  • {p.get('name')}" + (f" — {p['role']}" if p.get("role") else "")
              + f"   (Telegram {p.get('telegram_id') or '—'}{'; ' + '; '.join(tags) if tags else ''})")
    from .service import ServiceError, company_store
    try:
        store = company_store(d, migrate=False)
        try:
            pending = store.open_invites()
        finally:
            store.close()
    except Exception:  # noqa: BLE001 — no database yet, or one never started: no open invites to show
        pending = []
    if pending:
        print(text("pp.pending", lang, n=len(pending)) + ": " + ", ".join(i["name"] for i in pending))
    print("\n" + text("pp.hint", lang))
    return 0


def cmd_groups(args) -> int:
    """The Telegram groups the company's bots are in (docs/fronts.md → Groups): list; approve CHAT --department D
    [--agent A]; block CHAT; unblock CHAT; remove CHAT; feature CHAT --feature F [--off] [--branch B] (a package's
    feature in an approved group). The same rules as the Groups page (its service does the work)."""
    from .apps.pages.services.groups import Groups, GroupsError
    from .service import ui_lang
    from .setup_text import text
    lang, d = ui_lang(), _svc_dir(args)
    page = Groups(d)
    if args.action != "list":
        if not args.chat:
            print(f"✗ {text('gr.need', lang, action=args.action)}")
            return 1
        body = {"chat": args.chat, "front": args.front or "main", "department": args.department, "agent": args.agent}
        if args.action == "feature":
            if not args.feature:
                print(f"✗ {text('gr.need_feature', lang)}")
                return 1
            body.update(feature=args.feature, on=not args.off)
        try:
            done = getattr(page, args.action)(body, lang)
            if args.action == "feature" and args.branch is not None and not args.off:   # the feature's branch setting
                from .groups import feature_on, set_feature
                kept = feature_on(done["group"], args.feature) or {}
                branch = " ".join(args.branch.split())
                done["group"] = set_feature(d, args.chat, args.feature, True, front=args.front or "main",
                                            settings={**{k: v for k, v in kept.items() if k != "branch"},
                                                      **({"branch": branch} if branch else {})})
        except GroupsError as exc:
            print(f"✗ {exc}")
            return 1
        g = done["group"]
        event = {"approve": "approved", "block": "blocked", "unblock": "unblocked", "remove": "removed",
                 "feature": "feature"}[args.action]
        detail = {"chat": g.get("chat"), "front": g.get("front") or "main", "title": g.get("title") or "",
                  "department": g.get("department")}
        if args.action == "feature":
            detail.update(feature=done["feature"], on=done["on"])
        _audit_console(d, f"people.group_{event}", detail)
        print(done["message"])
        return 0
    view = page.overview(lang)
    print(text("gr.title", lang, n=len(view["groups"])))
    if not view["groups"]:
        print("  " + text("gr.none", lang))
    several = len(view["fronts"]) > 1
    for g in view["groups"]:
        state = (text("gr.st.approved", lang, dept=g["department_name"] + (f" · {g['agent_name']}" if g["agent_name"] else ""))
                 if g["status"] == "approved" else text(f"gr.st.{g['status']}", lang))
        tags = [state] + ([text("gr.linked", lang)] if g["source"] == "setup" else []) \
            + ([text("gr.bot", lang, bot=g["front_label"])] if several else []) \
            + [text("gr.feature", lang, feature=f["id"]) for f in view["features"] if g["features"].get(f["id"])]
        if g["added_by"] or g["added_at"]:
            tags.append(text("gr.added", lang, who=g["added_by"] or "—", at=(g["added_at"] or "—")[:16].replace("T", " ")))
        print(f"  • {g['title'] or text('groups.untitled', lang, chat=g['chat'])}  ({g['chat']})   " + " · ".join(tags))
    print("\n" + text("gr.hint", lang))
    return 0


def _audit_console(d: Path, kind: str, detail: Dict[str, Any]) -> None:
    """A change made in this server's terminal, in the company's audit (agent `console`), when its database is there."""
    from .service import company_store
    try:
        store = company_store(d, migrate=False)
    except Exception:  # noqa: BLE001 — no database yet: the change stands, company.yaml has it
        return
    try:
        store.audit("console", kind, detail)
    except Exception:  # noqa: BLE001
        pass
    finally:
        store.close()


def cmd_ui(args) -> int:
    if args.action == "public":
        return _ui_public(args)
    from .config.server import serve
    return serve(_svc_dir(args), port=args.port, open_browser=not args.no_open, strict=args.serve)


def _ui_public(args) -> int:
    """`agentco ui public --domain admin.client.uz`: the web pages on the internet over HTTPS (Caddy in front, the
    setup page and the one-time key kept off it); `--off` takes them off again (decisions/013)."""
    from .public import PublicError, publish_web, urlhost
    from .service import ui_lang
    from .setup_text import text
    lang = ui_lang()
    if not args.domain and not args.off:
        print(text("webpub.usage", lang))
        return 2
    say = lambda key, **kw: print("  " + text(key, lang, **kw), flush=True)   # noqa: E731
    try:
        out = publish_web(_svc_dir(args), None if args.off else args.domain, say=say)
    except PublicError as exc:
        print(text(exc.code, lang, **exc.params))
        return 1
    if args.off:
        print(text("webpub.off", lang))
        return 0
    if out["pages"]:
        print(text("webpub.done", lang, url=out["url"]))
        return 0
    if out["https"]:
        print(text("webpub.down", lang, url=out["url"]))
    else:
        print(text("pub.not_yet", lang, url=out["url"], domain=urlhost(out["url"])))
        for line in (out.get("log") or "").splitlines():
            print("    " + line)
    return 1


def cmd_run(args) -> int:
    from .service import run_foreground, running_pid, ui_lang
    from .setup_text import text
    d = _svc_dir(args)
    pid = running_pid(d)
    if pid:                            # one program per bot token: Telegram cuts off two readers of the same bot
        print(text("run.twice", ui_lang(), pid=pid))
        return 1
    print(text("run.fg", ui_lang()), flush=True)
    run_foreground(d, args.port)
    return 0


def cmd_service(args) -> int:
    from .service import ServiceError, install_service, uninstall_service
    d = _svc_dir(args)
    try:
        if args.action == "uninstall":
            print("auto-start removed" if uninstall_service(d) else "auto-start was not installed")
            return 0
        res = install_service(d, dry_run=args.dry_run)
    except ServiceError as exc:
        print(f"{exc}\n{exc.log_tail}".strip())
        return 1
    if res.get("installed"):
        print(f"auto-start on ({res['kind']}): {res['path']}")
    elif res.get("text"):
        print(f"# {res['path']}\n{res['text']}")
        for cmd in res.get("commands", []):
            print(f"To install it, run: {cmd}")
    else:
        print("auto-start is not supported on this system; use `agentco start` after a restart")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="agentco", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--marketplace", default=str(Path(__file__).resolve().parent.parent / "marketplace"))
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("catalog"); s.add_argument("--json", action="store_true"); s.add_argument("--lang", default="en"); s.set_defaults(fn=cmd_catalog)
    s = sub.add_parser("plan"); s.add_argument("company", nargs="?"); s.add_argument("--json", action="store_true"); s.set_defaults(fn=cmd_plan)
    s = sub.add_parser("build"); s.add_argument("company", nargs="?"); s.add_argument("out", nargs="?", default="build"); s.set_defaults(fn=cmd_build)
    s = sub.add_parser("setup", help="step-by-step setup of a company on this machine (or a menu to change one)")
    s.add_argument("--company", help="the company folder (default: the one set up last)"); s.add_argument("--lang", choices=["uz", "en"])
    s.add_argument("--web", action="store_true", help="the same setup as a page in the browser (on a server: through an SSH tunnel)")
    s.add_argument("--port", type=int, default=8200, help="--web: the page's port on 127.0.0.1")
    s.add_argument("--no-open", action="store_true", help="--web: do not open a browser here")
    s.set_defaults(fn=cmd_setup)
    for name, fn, helptext in (("start", cmd_start, "start the AI company in the background"), ("stop", cmd_stop, "stop it"),
                               ("restart", cmd_restart, "restart it (apply changes)"), ("status", cmd_status, "running?, staff, spend"),
                               ("doctor", cmd_doctor, "find problems and explain the fix"),
                               ("run", cmd_run, "run in the foreground (used by systemd/launchd)")):
        s = sub.add_parser(name, help=helptext); s.add_argument("--company")
        if name in ("start", "run"):
            s.add_argument("--port", type=int, default=8100)
        s.set_defaults(fn=fn)
    s = sub.add_parser("freeze", help="stop every action at once, agents still answer: on | off | status")
    s.add_argument("action", nargs="?", choices=["on", "off", "status"], default="status"); s.add_argument("--company")
    s.set_defaults(fn=cmd_freeze)
    s = sub.add_parser("logs", help="show the runtime log"); s.add_argument("--company")
    s.add_argument("-n", "--lines", type=int, default=50); s.add_argument("-f", "--follow", action="store_true"); s.set_defaults(fn=cmd_logs)
    s = sub.add_parser("ui", help="the monitor in the browser: who asks what, where, and how it was answered — live "
                                  "(and a page to ask a test question)")
    s.add_argument("action", nargs="?", choices=["public"], help="public: the web pages on the internet over HTTPS (--domain, or --off)")
    s.add_argument("--domain", help="public: the web pages' domain, e.g. admin.client.uz (its DNS A record points to this server)")
    s.add_argument("--off", action="store_true", help="public: take the web pages off the internet again")
    s.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)      # the always-on service: its own port, or exit
    s.add_argument("--company"); s.add_argument("--port", type=int); s.add_argument("--no-open", action="store_true")
    s.set_defaults(fn=cmd_ui)
    s = sub.add_parser("ask", help="ask the AI company a question from this machine"); s.add_argument("text", nargs="+")
    s.add_argument("--agent", help="who to ask: a department (yuridik), a name (jamshid) or an agent id; default: the COO")
    s.add_argument("--company"); s.set_defaults(fn=cmd_ask)
    s = sub.add_parser("agents", help="who is who in the company, and how to ask each of them"); s.add_argument("--company")
    s.set_defaults(fn=cmd_agents)
    s = sub.add_parser("invite", help="a one-time Telegram link that lets another person use the bot")
    s.add_argument("name"); s.add_argument("--role"); s.add_argument("--days", type=float, default=7)
    s.add_argument("--approver", action="append", help="a department whose approvals this person may decide (repeatable)")
    s.add_argument("--front", default="main", help="the bot the link is for; people invited to another bot can use only that one")
    s.add_argument("--can-ask", help="whom they may ask: departments, agents or people, comma-separated, or all (needed on the main bot)")
    s.add_argument("--company"); s.set_defaults(fn=cmd_invite)
    s = sub.add_parser("data", help="where the company's own data is: status; connect (into its database on the company's "
                                    "server, the address on stdin); save; reload; history; restore N")
    s.add_argument("action", nargs="?", choices=["status", "connect", "save", "reload", "history", "restore"],
                   default="status")
    s.add_argument("version", nargs="?", help="restore: the number history shows")
    s.add_argument("--file", choices=["company.yaml", "company.private.yaml"], help="history: one file's versions")
    s.add_argument("--replace", action="store_true", help="connect: the database already holds a company: replace it")
    s.add_argument("--force", action="store_true", help="reload: even with changes not saved yet (they are lost)")
    s.add_argument("--company"); s.set_defaults(fn=cmd_data)
    s = sub.add_parser("db", help="the company's PostgreSQL database: status, create, import-sqlite <old .db file>")
    s.add_argument("action", nargs="?", choices=["status", "create", "import-sqlite"], default="status")
    s.add_argument("path", nargs="?", help="import-sqlite: the old database file (client-<id>/data/<id>.db)")
    s.add_argument("--admin-url", help="create: an administrator login to PostgreSQL (default: this user on the local server)")
    s.add_argument("--host", default="127.0.0.1"); s.add_argument("--port", type=int, default=5432)
    s.add_argument("--force", action="store_true", help="create: a new password even when the database works")
    s.add_argument("--company"); s.set_defaults(fn=cmd_db)
    s = sub.add_parser("conversations", help="what people and agents said: stats, search WORDS, forget --person NAME --yes")
    s.add_argument("action", nargs="?", default="stats", choices=("stats", "search", "forget"))
    s.add_argument("words", nargs="*"); s.add_argument("--days", type=int, default=30); s.add_argument("--limit", type=int, default=20)
    s.add_argument("--front"); s.add_argument("--person"); s.add_argument("--yes", action="store_true")
    s.add_argument("--company"); s.set_defaults(fn=cmd_conversations)
    s = sub.add_parser("front", help="the bots and APIs people use to reach the company: list, add, remove, public")
    s.add_argument("action", nargs="?", choices=["list", "add", "remove", "public"], default="list")
    s.add_argument("--acts-for", help="add --api: whom the app may act for: names, comma-separated, or * (default: nobody)")
    s.add_argument("--as-owner", action="store_true", help="add --api: the app may act for the owner too")
    s.add_argument("--approvals", action="store_true", help="add --api: approvals may be decided through the app")
    s.add_argument("--domain", help="public: the domain that points to this server, e.g. api.yourcompany.uz")
    s.add_argument("--off", action="store_true", help="public: take the API off the internet again")
    s.add_argument("id", nargs="?", help="a short name: hr, ceo, app …")
    s.add_argument("--api", action="store_true", help="an HTTP API for your own app instead of a Telegram bot")
    s.add_argument("--entry", help="who answers by default: a department, agent id or persona (default: the COO)")
    s.add_argument("--reach", help="who can be asked there: departments or agents, comma-separated (default: everyone)")
    s.add_argument("--access", choices=["members", "owner"], default="members", help="owner = only the owner can use it")
    s.add_argument("--label", default="", help='how people see it, e.g. "HR bot"')
    s.add_argument("--host"); s.add_argument("--port", type=int)
    s.add_argument("--company"); s.set_defaults(fn=cmd_front)
    s = sub.add_parser("people", help="who can use the bots and whom they may ask; `people set NAME --can-ask …`, `people remove NAME`")
    s.add_argument("action", nargs="?", choices=["list", "set", "remove"], default="list"); s.add_argument("who", nargs="?")
    s.add_argument("--can-ask", help="set: whom they may ask: departments, agents or people, comma-separated, or all")
    s.add_argument("--approver", help="set: departments whose approvals they decide, comma-separated")
    s.add_argument("--fronts", help="set: the bots / APIs they may use, comma-separated, or all")
    s.add_argument("--company"); s.set_defaults(fn=cmd_people)
    s = sub.add_parser("groups", help="Telegram groups the bots are in: list; approve CHAT --department D [--agent A]; "
                                      "block | unblock | remove CHAT; feature CHAT --feature F [--off] [--branch B] "
                                      "(or the Groups page)")
    s.add_argument("action", nargs="?", choices=["list", "approve", "block", "unblock", "remove", "feature"], default="list")
    s.add_argument("chat", nargs="?", help="the group's Telegram chat id, as `groups` lists it (-100…)")
    s.add_argument("--department", help="approve: the one department this group works with")
    s.add_argument("--agent", help="approve: one agent of that department answers instead of its head (dept.agent)")
    s.add_argument("--front", default="main", help="the bot that is in the group (default: the main bot)")
    s.add_argument("--feature", help="feature: a package's group feature to switch on (attendance …)")
    s.add_argument("--off", action="store_true", help="feature: switch it off (its settings are kept)")
    s.add_argument("--branch", help="feature: the branch this group checks in for (attendance; empty = all)")
    s.add_argument("--company"); s.set_defaults(fn=cmd_groups)
    s = sub.add_parser("users", help="web accounts: who may sign in to the monitor and settings pages, with which role "
                                     "(list, seed = the owner's account with a one-time password, add, passwd, role, disable, "
                                     "enable, signout, roles)")
    s.add_argument("action", nargs="?", choices=["list", "seed", "add", "passwd", "role", "disable", "enable", "signout", "roles"],
                   default="list")
    s.add_argument("username", nargs="?", help="the account's user name (or its e-mail); seed: instead of the owner's first name")
    s.add_argument("--name", help="add, seed: the name shown on the pages")
    s.add_argument("--email", help="add: an e-mail they may also sign in with")
    s.add_argument("--role", help="add, role: owner, admin, viewer or installer (our team: switches departments and agents); "
                                  "several: owner,installer (add: the first account is the owner, later ones viewers)")
    s.add_argument("--temporary", action="store_true", help="add, passwd: a one-time password, replaced at the first sign-in")
    s.add_argument("--password-stdin", action="store_true", help="add, passwd: read the password from standard input")
    s.add_argument("--company"); s.set_defaults(fn=cmd_users)
    s = sub.add_parser("service", help="auto-start on boot (systemd on Linux, launchd on macOS)")
    s.add_argument("action", choices=["install", "uninstall"]); s.add_argument("--company"); s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_service)
    s = sub.add_parser("new", help="create a client repository for any company, from a description or a questionnaire")
    s.add_argument("target", help="folder of the new client repository, e.g. ../clients/client-acme")
    s.add_argument("--describe", help="a few sentences about the business and what it wants (uses Claude)")
    s.add_argument("--describe-file", help="the same, from a text file")
    s.add_argument("--model", default="claude-sonnet-5-5")
    s.add_argument("--git", action="store_true", help="also make the folder a git repository (off by default)")
    s.add_argument("--no-git", action="store_true", help=argparse.SUPPRESS)        # the old switch: now the default
    s.set_defaults(fn=cmd_new)
    for verb in ("add", "remove"):
        s = sub.add_parser(verb, help=f"{verb} a package, department, dept.agent or connector in company.yaml")
        s.add_argument("names", nargs="+")
        s.add_argument("--company", help="path to company.yaml (default: ./company.yaml)")
        if verb == "add":
            s.add_argument("--set", action="append", metavar="KEY=VALUE", help="package setting, e.g. top_k=5")
            s.add_argument("--capability", help="for a connector: only this capability")
            s.add_argument("--mode", choices=["mock", "real", "off"], help="for a connector: demo data, the real system, or off")
        else:
            s.add_argument("--force", action="store_true", help="remove a package even if others require it")
        s.set_defaults(fn=cmd_add_remove)
    s = sub.add_parser("license", help="what a company paid for: show, issue, install, keygen (docs/licenses.md)")
    s.add_argument("action", nargs="?", choices=["show", "issue", "install", "keygen"], default="show")
    s.add_argument("file", nargs="?", help="install: the license file we sent")
    s.add_argument("--company", help="the company folder or its company.yaml (default: the one set up last)")
    s.add_argument("--until", help="issue: the last day it is valid, YYYY-MM-DD")
    s.add_argument("--months", type=int, help="issue: or this many months from today (default 1)")
    s.add_argument("--grace", type=int, default=7, help="issue: days it keeps working after that, with reminders")
    s.add_argument("--customer", help="issue: the client's name on the license (default: the company name)")
    s.add_argument("--contact", help="issue: whom people contact when it ends (default: vendor.yaml)")
    s.add_argument("--out", help="issue: where to write it (default: the company folder)")
    s.add_argument("--label", default="", help="keygen: a note next to the public key")
    s.set_defaults(fn=cmd_license)
    s = sub.add_parser("backup", help="back up the company now; list, check or restore backups (docs/backups.md)")
    s.add_argument("action", nargs="?", choices=["make", "list", "check", "restore"], default="make")
    s.add_argument("file", nargs="?", help="check / restore: a backup file (default for check: the newest)")
    s.add_argument("--company", help="the company folder (restore on a new server: the folder to restore into)")
    s.add_argument("--yes", action="store_true", help="restore without asking (it replaces the company's data)")
    s.set_defaults(fn=cmd_backup)
    s = sub.add_parser("quote", help="what the company would pay for what it has switched on, from our price list")
    s.add_argument("--company", help="the company folder or its company.yaml (default: the one set up last)")
    s.add_argument("--lang", choices=["en", "uz"], help="the quote's language (default: the company's, else en)")
    s.add_argument("--discount", type=float, default=0.0, help="percent off the monthly price")
    s.add_argument("--months", type=int, default=1, help="months paid in the first payment")
    s.add_argument("--out", help="where to write it (default: <company>/quotes/<id>.md)")
    s.set_defaults(fn=cmd_quote)
    s = sub.add_parser("packages", help="everything that can be added, with what this company has (●)")
    s.add_argument("--company"); s.add_argument("--lang", default="en"); s.set_defaults(fn=cmd_packages)
    s = sub.add_parser("make", help="generate a skeleton: package, department, agent or connector")
    s.add_argument("kind", choices=["package", "department", "agent", "connector"])
    s.add_argument("id", help="package/department/connector id, or dept.agent for an agent")
    s.add_argument("--into", help="target folder (default: the marketplace; a package dir or client-x/packages for private code)")
    s.add_argument("--client", help="for `make agent` in a client package: the client repository")
    s.add_argument("--capability", help="one or more, comma separated: pos,stock")
    s.add_argument("--base-url", help="connector: the system's API address"); s.add_argument("--auth", default="bearer",
                   choices=["bearer", "header", "query"], help="connector: how the key is sent")
    s.add_argument("--tier", default="T1")
    s.set_defaults(fn=cmd_make)
    s = sub.add_parser("signin", help="sign a connector in to the company's account (higgsfield-mcp): a link to open, its address pasted back")
    s.add_argument("connector", help="e.g. higgsfield-mcp")
    s.add_argument("--tools", action="store_true", help="list the account's tools (after signing in) into a file to send us")
    s.add_argument("--forget", action="store_true", help="sign out: remove the sign-in from the company's .env")
    s.add_argument("--check", action="store_true", help="the account's balance and what an image and a video would cost (nothing is made)")
    s.add_argument("--company"); s.set_defaults(fn=cmd_signin)
    s = sub.add_parser("check", help="check a connector against its capability contract: demo answers, or --real with the company's key")
    s.add_argument("id", help="connector id, e.g. billz or moysklad"); s.add_argument("--real", action="store_true")
    s.add_argument("--json", action="store_true", help="one JSON object, with a few rows of each answer (the web page)")
    stdin = s.add_mutually_exclusive_group()
    stdin.add_argument("--env-stdin", action="store_true", help="keys to try, as a JSON object on standard input (not saved)")
    stdin.add_argument("--config-stdin", action="store_true",
                       help="for a connector that comes with a package: its settings to try, as JSON on standard input (not saved)")
    s.add_argument("--capability", action="append", help="check only this capability (repeat for more)")
    s.add_argument("--company"); s.set_defaults(fn=cmd_check)
    s = sub.add_parser("read", help="ask one question that only reads, as the company's runtime would (JSON), e.g. ads:readiness")
    s.add_argument("what", help="capability:tool, e.g. ads:readiness or social:publish_readiness")
    s.add_argument("--args", help="the question's arguments, a JSON object")
    s.add_argument("--env-stdin", action="store_true",
                   help="settings and keys to try, as a JSON object on standard input (never saved): a brand typed on the page")
    s.add_argument("--company"); s.set_defaults(fn=cmd_read)
    s = sub.add_parser("provenance"); s.set_defaults(fn=cmd_provenance)
    s = sub.add_parser("export-web"); s.add_argument("out", nargs="?", default="web/js/catalog-data.js"); s.set_defaults(fn=cmd_export_web)
    args = p.parse_args(argv)
    from .service import ServiceError
    try:
        return args.fn(args)
    except CatalogError as exc:
        print(f"Catalog error: {exc}", file=sys.stderr)
        return 2
    except ServiceError as exc:
        if exc.code != "data.unreachable":
            raise
        from .service import ui_lang
        from .setup_text import text
        print(text("data.unreachable", ui_lang(), detail=str(exc)), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
