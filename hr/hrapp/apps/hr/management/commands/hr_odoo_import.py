"""Employees from the company's Odoo into HR (hrapp/apps/hr/tuzilma/odoo.py). Odoo is only read.

    hrapp odoo-import                     the plan only (dry run, the default): nothing is written anywhere
    hrapp odoo-import --apply             a backup of the HR database first, then the import in one transaction
    hrapp odoo-import --from-json FILE    the same from a file in Odoo's shape (a stand, a test, a hand-made export)
    … --verbose                           the names behind the numbers (on the console only)
    … --json                              the plan as JSON

(`./manage.py hr_odoo_import …` with COMPANY_DIR set is the same.) Exit code 1 when Odoo could not be read.
"""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Employees from Odoo into HR: dry run by default, --apply writes after a backup"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="write (after a backup); without it: the plan only")
        parser.add_argument("--from-json", default="", help="a file {departments: [...], employees: [...]} instead of Odoo")
        parser.add_argument("--no-backup", action="store_true", help="a stand only: --apply without the backup")
        parser.add_argument("--verbose", action="store_true")
        parser.add_argument("--json", action="store_true")

    def handle(self, *args, **o):
        from hrapp.apps.hr.tuzilma import odoo
        try:
            snap = odoo.snapshot_from_file(o["from_json"]) if o["from_json"] else odoo.OdooReader(odoo.OdooConfig.from_env()).snapshot()
        except odoo.OdooError as exc:
            self.stdout.write(f"✗ {exc}")
            raise SystemExit(1)
        if o["apply"]:
            backup = None if o["no_backup"] else odoo.company_backup
            result = odoo.apply(snap, backup=backup)
        else:
            result = odoo.plan(snap)
        if o["json"]:
            self.stdout.write(json.dumps(result.as_dict(o["verbose"]), ensure_ascii=False, indent=2))
            return
        self._print(result, o["verbose"])

    def _print(self, r, verbose: bool) -> None:
        w = self.stdout.write
        w(("✓ WRITTEN" if r.applied else "· DRY RUN — nothing written") + (f" (backup: {r.backup})" if r.backup else ""))
        h, i = r.in_hr_before, r.in_odoo
        w(f"HR before:  {h.get('employees', 0)} employees, {h.get('departments', 0)} departments, "
          f"{h.get('offices', 0)} offices, {h.get('linked', 0)} linked to Odoo")
        w(f"Odoo:       {i['employees']} employees ({i['active_employees']} active, {i['with_manager']} with a manager), "
          f"{i['departments']} departments")
        e, d = r.employees, r.departments
        w(f"employees:  create {e['create']} · update {e['update']} · unchanged {e['same']} · "
          f"linked by name {e['link_by_name']} · archived in Odoo: skipped {e['archived_skipped']}, already in HR {e['archived_in_hr']}")
        w(f"departments: create {d['create']} · rename {d['update']} · unchanged {d['same']}")
        w(f"offices:    create {r.offices['create']} · existing {r.offices['same']}   "
          f"job titles: create {r.job_titles['create']} · existing {r.job_titles['same']}")
        w(f"managers:   set {r.managers['set']} · manager outside the import {r.managers['outside']}")
        w(f"departments: archived in Odoo {d['archived']} · moved under their Odoo parent {d['parent']}   "
          f"employees gone from Odoo (marked) {e['gone']}")
        w(f"job titles: update {r.job_titles['update']} · archived {r.job_titles['archived']}   "
          f"offices: update {r.offices['update']} · archived {r.offices['archived']}")
        lt, lv = r.leave_types, r.leaves
        w(f"leave types: create {lt['create']} · update {lt['update']} · unchanged {lt['same']} · archived {lt['archived']}   "
          f"leaves: create {lv['create']} · update {lv['update']} · unchanged {lv['same']} · skipped {lv['skipped']}")
        extra = {k: v for k, v in i.items() if k not in ("departments", "employees", "active_employees", "with_manager")}
        if extra:
            w("Odoo also:  " + ", ".join(f"{v} {k}" for k, v in extra.items()))
        if r.skipped:
            w("not readable with this key (skipped): " + ", ".join(r.skipped))
        if verbose:
            for c in r.changes:
                w("  " + json.dumps(c, ensure_ascii=False))
