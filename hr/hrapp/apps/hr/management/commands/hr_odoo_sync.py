"""The regular synchronisation with the company's Odoo (hrapp/apps/hr/tuzilma/odoo.py: sync()). Odoo is only read.

    hrapp odoo-sync            read Odoo, write HR; a backup first once a company day, only when something changes
    hrapp odoo-sync --json     the result as JSON

Run by the hourly timer (deploy/systemd/odoo-sync.*) and by the page's «Sinxronlash» button. Not connected (no ODOO_URL /
ODOO_API_KEY) or another sync running: said, exit 0 (the timer is not "failed" for a company without Odoo). An Odoo or
backup error: kept for the page, nothing in HR changed, exit 1.
"""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Synchronise HR with Odoo (read only on Odoo's side); the result is shown on the employees page"

    def add_arguments(self, parser):
        parser.add_argument("--json", action="store_true")
        parser.add_argument("--trigger", default="cli", choices=("cli", "timer"))

    def handle(self, *args, **o):
        from hrapp.apps.hr.tuzilma import odoo
        try:
            result = odoo.sync(trigger=o["trigger"])
        except odoo.OdooError as exc:
            if exc.code in ("odoo.not_configured", "odoo.busy"):
                self.stdout.write(f"· {exc} — skipped")
                return
            self.stdout.write(f"✗ {exc.code}: {exc}")
            raise SystemExit(1)
        if o["json"]:
            self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
            return
        w = self.stdout.write
        w(f"✓ synced: created {result['created']} · updated {result['updated']} · unchanged {result['unchanged']} · "
          f"archived in Odoo {result['archived']}  ({result['employees']} active employees in Odoo, {result['calls']} calls)"
          + (f"  backup: {result['backup']}" if result.get("backup") else ""))
        for kind, c in result["by_kind"].items():
            w(f"  {kind:12} " + " · ".join(f"{k} {v}" for k, v in c.items()))
        if result.get("skipped"):
            w("  not readable with this key (skipped): " + ", ".join(result["skipped"]))
