"""`hrapp hh login | status | logout` — signing the company's hh.uz employer manager in, on the server.

    hrapp hh login [--company DIR] [--no-pkce] [--redirect-uri URI]     the link, then the address/code is asked
    hrapp hh login --davom [--company DIR] < address                    finish an earlier link (code on stdin, not argv)
    hrapp hh status [--company DIR] [--json] [--live]
    hrapp hh logout [--company DIR] [--revoke]
    hrapp hh arxiv [--company DIR] [--qidir TEXT …]                     rauf's hh resume cache (read-only, no PDn)

The company folder: --company, else $COMPANY_DIR (the systemd units set it), else the company this checkout set up last.
HH_CLIENT_ID / HH_CLIENT_SECRET / HH_REDIRECT_URI come from the environment or the folder's .env. Nothing printed here
ever holds a token, the secret, the code or the PKCE verifier. Exit codes: 0 done, 1 hh refused, 2 not set up.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence

from . import auth
from .client import HhClient, HhError, Settings


def _company(arg: Optional[str]) -> Optional[Path]:
    if arg:
        return Path(arg).expanduser().resolve()
    if os.environ.get("COMPANY_DIR"):
        return Path(os.environ["COMPANY_DIR"]).expanduser().resolve()
    try:
        from ..service import find_company
        return find_company(None)
    except Exception:
        return None


def _when(ts: Optional[float]) -> str:
    if not ts:
        return "—"
    return datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M")


def _print_status(st: dict) -> None:
    if not st["configured"]:
        print("hh.uz: sozlanmagan — .env da yoʻq / не заданы: " + ", ".join(st["missing"]))
    if st["connected"]:
        emp = st.get("employer") or {}
        print(f"hh.uz: ulangan / подключено — ish beruvchi: {emp.get('name') or '?'} (id {emp.get('id') or '?'})")
        if st.get("is_employer") is False:
            print("  Diqqat: bu akkaunt ish beruvchi menejeri emas / аккаунт не менеджер работодателя")
        if st.get("source") == "rauf":
            print("  manba / источник: rauf (rekruter) — faqat oʻqiymiz, tokenni rauf yangilaydi / только читаем, "
                  "обновляет rauf")
            renew = "muddati oʻtgan — rauf panelida (/hr/hh) bir marta oching / истёк — откройте панель rauf"
        else:
            renew = "muddati oʻtgan, keyingi soʻrovda yangilanadi / истёк, обновится сам"
        state = renew if st.get("expired") else "amalda / действует"
        print(f"  token: {state}; tugash vaqti / до: {_when(st.get('expires_at'))}; "
              f"yangilash mumkin / обновляемый: {'ha' if st.get('renewable') else 'yoʻq'}")
    else:
        print("hh.uz: ulanmagan / не подключено — `hrapp hh login`")
    print(f"  bugun soʻrovlar / запросов сегодня: {st['requests_today']} / {st['daily_limit']}; User-Agent: {st['user_agent']}")


def _ask() -> Optional[str]:
    try:
        return input("Manzil yoki kod / адрес или код: ")
    except (EOFError, KeyboardInterrupt):
        print("\nbekor qilindi / отменено")
        return None


def cmd_login(client: HhClient, args) -> int:
    s = client.settings
    if s.missing():
        print("hh: .env da yetishmaydi / не хватает: " + ", ".join(s.missing()))
        where = f"{s.company_dir}/.env" if s.company_dir else "$COMPANY_DIR/.env"
        print(f"  {where} ga yozing (dev.hh.ru → ilova sozlamalari), keyin qayta ishga tushiring.")
        return 2
    if args.davom:
        # the link was made by an earlier `hrapp hh login`: making a new one here would replace its state and verifier,
        # and hh's code for the old link would be refused. The code comes on stdin, never in argv (ps, shell history).
        print("hh: avvalgi havola boʻyicha davom / продолжение по прежней ссылке. Manzil yoki kodni kiriting:")
        pasted = sys.stdin.readline() if not sys.stdin.isatty() else _ask()
        if pasted is None:
            return 1
    else:
        url = auth.start(s, client.clock(), pkce=not args.no_pkce, redirect_uri=args.redirect_uri)
        print("1) Bu havolani brauzerda oching va ish beruvchi menejeri akkaunti bilan ruxsat bering:")
        print("   Откройте ссылку и разрешите доступ под аккаунтом менеджера работодателя:\n")
        print("   " + url + "\n")
        print("2) hh sizni Redirect URI manziliga qaytaradi (…?code=…&state=…). Manzil satrini toʻliq nusxalab shu yerga")
        print("   qoʻying (yoki faqat code). Kod bir martalik va bir necha daqiqa amal qiladi — tez qoʻying.")
        print("   Скопируйте адрес из строки браузера целиком (или только code) и вставьте сюда — код одноразовый.\n")
        pasted = _ask()
        if pasted is None:
            return 1
    try:
        st = auth.finish(client, pasted)
    except HhError as err:
        print(f"hh: {err}")
        return 1 if err.kind != "not_configured" else 2
    print("Tayyor / готово.")
    _print_status(st)
    return 0


def cmd_status(client: HhClient, args) -> int:
    st = auth.status(client)
    if args.live and st["connected"]:
        try:
            me = client.me() or {}
            st["live"] = {"ok": True, "is_employer": bool(me.get("is_employer")),
                          "employer_id": str((me.get("employer") or {}).get("id") or "")}
        except HhError as err:
            st["live"] = {"ok": False, "error": str(err), "kind": err.kind}
    if args.json:
        print(json.dumps(st, ensure_ascii=False))
    else:
        _print_status(st)
        if "live" in st:
            print("  tekshiruv / проверка /me: " + ("ok" if st["live"]["ok"] else st["live"]["error"]))
    return 0 if st["connected"] else 2


def cmd_logout(client: HhClient, args) -> int:
    out = auth.logout(client, revoke=args.revoke)
    print("hh.uz: " + ("tokenlar oʻchirildi / токены удалены" if out["removed"] else "ulangan emas edi / не было подключено"))
    if args.revoke:
        print("  hh tomonida bekor qilish / отзыв на стороне hh: " + {True: "ok", False: "boʻlmadi / не удалось",
                                                                      None: "—"}[out["revoked"]])
    return 0


def cmd_arxiv(client: HhClient, args) -> int:
    """rauf's cache of hh's resume search: numbers, or a search without names/contacts."""
    from .rauf import DEFAULT_DB, RaufArchive
    arc = RaufArchive(args.db or client.settings.rauf_db or DEFAULT_DB, client.settings.rauf_flags)
    if args.qidir is None:
        print(json.dumps(arc.stats(), ensure_ascii=False))
        return 0
    out = arc.search(args.qidir, age_from=args.yosh_dan, age_to=args.yosh_gacha, experience=args.tajriba or "",
                     salary_has=args.maosh, updated_since=args.yangilangan or "", flag=args.belgi or "",
                     limit=args.soni)
    print(json.dumps(out, ensure_ascii=False))
    return 0


def main(argv: Optional[Sequence[str]] = None, client: Optional[HhClient] = None) -> int:
    """`hrapp hh …`: argv without the leading "hh" (["login"], ["status", "--json"]). `client` is for tests."""
    p = argparse.ArgumentParser(prog="hrapp hh", description="hh.uz: sign the employer manager in (read-only API)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("login", help="the sign-in link; paste back the address hh opened (or the code)")
    s.add_argument("--company")
    s.add_argument("--davom", action="store_true",
                   help="continue the sign-in an earlier `hh login` started (no new link); the address or code on stdin")
    s.add_argument("--no-pkce", action="store_true", help="without PKCE (only if hh's application refuses it)")
    s.add_argument("--redirect-uri", help="another redirect allowed by the application (a sub-path or ?param of HH_REDIRECT_URI)")
    s = sub.add_parser("status", help="connected?, the employer, until when (never a token)")
    s.add_argument("--company"); s.add_argument("--json", action="store_true")
    s.add_argument("--live", action="store_true", help="also ask hh /me (one request)")
    s = sub.add_parser("logout", help="forget the tokens here")
    s.add_argument("--company"); s.add_argument("--revoke", action="store_true", help="also revoke the token at hh")
    s = sub.add_parser("arxiv", help="rauf's hh resume cache, read-only: numbers, or --qidir TEXT (no names/contacts)")
    s.add_argument("--company")
    s.add_argument("--db", help="rauf's SQLite (default: HH_RAUF_DB, else /opt/rauf-hr-platform/dev.db)")
    s.add_argument("--qidir", help="words of the title")
    s.add_argument("--yosh-dan", type=int)
    s.add_argument("--yosh-gacha", type=int)
    s.add_argument("--tajriba", choices=["noExperience", "between1And3", "between3And6", "moreThan6"])
    s.add_argument("--maosh", action="store_true", help="only with a salary")
    s.add_argument("--yangilangan", help="hh date since YYYY-MM-DD")
    s.add_argument("--belgi", help="only rows with this rauf mark (one of HH_RAUF_FLAGS)")
    s.add_argument("--soni", type=int, default=20)
    args = p.parse_args(list(argv) if argv is not None else sys.argv[1:])
    try:
        if client is None:
            folder = _company(args.company)
            if folder is None:
                print("hh: kompaniya papkasi topilmadi / не найдена папка компании: --company DIR yoki COMPANY_DIR")
                return 2
            client = HhClient(Settings.load(folder))
        return {"login": cmd_login, "status": cmd_status, "logout": cmd_logout,
                "arxiv": cmd_arxiv}[args.cmd](client, args)
    except HhError as err:
        print(f"hh: {err}")
        return 2 if err.kind in ("not_configured", "not_connected") else 1


if __name__ == "__main__":                                # pragma: no cover
    sys.exit(main())
