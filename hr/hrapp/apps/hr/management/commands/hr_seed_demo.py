"""./manage.py hr_seed_demo [--purge] — the demo company «Namuna Savdo» (fictional people) into the company's database.

Idempotent: every module's seed() upserts by legacy_id (docs/integration/DATA_MAPPING.md §3). Order = dependency order.
--purge removes only rows that carry a legacy_id (the demo rows), module by module in reverse order, then the core.

After loading, every owner web account that is no one yet (no EmployeeProfile.web_user points at it) becomes one of the
demo company's leaders, so the stand's "my" pages (/time-off/my, /attendance/my) have a person to show: the first owner
the CEO (emp-009), the next ones the other leaders. Only here — a real company's owner is bound to their own record.
"""

from __future__ import annotations

import importlib
from typing import Callable, Dict, Optional

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

# the demo leaders an owner account becomes, in this order (CEO, CTO, CFO, CPO: no manager above them)
LEADERS = ["emp-009", "emp-010", "emp-011", "emp-012"]
MODULES = ["core", "employees", "attendance", "time_off", "payroll", "recruitment", "documents", "comms", "workspace"]


def _seed_of(module: str) -> Optional[Callable[[], Dict[str, int]]]:
    try:
        mod = importlib.import_module(f"hrapp.apps.hr.{module}.seed")
    except ModuleNotFoundError:
        return None
    return getattr(mod, "seed", None)


def _purge_of(module: str) -> Optional[Callable[[], Dict[str, int]]]:
    try:
        mod = importlib.import_module(f"hrapp.apps.hr.{module}.seed")
    except ModuleNotFoundError:
        return None
    return getattr(mod, "purge", None)


STAND_MARK = "DEMO-STEND"      # an empty file a developer puts in a stand's company folder; the installer never makes it


def demo_refused() -> str:
    """Why demo data may not be loaded (or purged) here, or "": only in a company folder marked as a stand
    (COMPANY_DIR/DEMO-STEND), and never where real employees exist (rows without a demo legacy id). Some seeds update
    shared settings (payroll components, workspace tables): on a real company's database they would overwrite its own."""
    import os
    from pathlib import Path
    from hrapp.apps.hr.core.models import EmployeeProfile
    folder = os.environ.get("COMPANY_DIR")
    if not folder or not (Path(folder) / STAND_MARK).is_file():
        return (f"demo data is for a stand only: this company folder has no {STAND_MARK} file "
                f"(make it by hand on a stand: touch $COMPANY_DIR/{STAND_MARK})")
    real = EmployeeProfile.objects.exclude(legacy_id__startswith="emp-").count()
    if real:
        return f"{real} real employee(s) in this database: demo data is never loaded next to them"
    return ""


def bind_owners() -> list[tuple[str, str]]:
    """Each owner account not bound to an employee → a free demo leader (then any free demo employee). Returns
    [(username, legacy id)] of the bindings made; an owner already bound, or one left when no person is free, is kept."""
    from hrapp.apps.accounts.models import UserRole, WebUser
    from hrapp.apps.hr.core.models import EmployeeProfile

    owners = list(dict.fromkeys(UserRole.objects.filter(role__key="owner").order_by("user_id").values_list("user_id", flat=True)))
    taken = set(EmployeeProfile.objects.filter(web_user__isnull=False).values_list("web_user_id", flat=True))
    free_owners = [u for u in owners if u not in taken]
    if not free_owners:
        return []
    free = {p.legacy_id: p for p in EmployeeProfile.objects.filter(legacy_id__startswith="emp-", web_user__isnull=True)}
    people = [free.pop(key) for key in LEADERS if key in free] + [free[key] for key in sorted(free)]
    names = dict(WebUser.objects.filter(id__in=free_owners).values_list("id", "username"))
    made = []
    for user_id, profile in zip(free_owners, people):
        profile.web_user_id = user_id
        profile.save(update_fields=["web_user", "updated_at"])
        made.append((names.get(user_id, str(user_id)), profile.legacy_id))
    return made


class Command(BaseCommand):
    help = "Load (or --purge) the HR demo data; idempotent."

    def add_arguments(self, parser):
        parser.add_argument("--purge", action="store_true", help="remove the demo rows (legacy_id set) instead of loading them")

    def handle(self, *args, **options):
        refused = demo_refused()
        if refused:
            raise CommandError(refused)
        try:
            roles = importlib.import_module("hrapp.apps.hr.auth.roles")
            with transaction.atomic():
                roles.ensure_hr_roles()
            self.stdout.write("roles: hr_admin, hr_specialist, hr_manager, hr_employee ensured")
        except (ModuleNotFoundError, AttributeError):
            self.stdout.write("roles: hr.auth.roles.ensure_hr_roles not available yet — skipped")
        order = list(reversed(MODULES)) if options["purge"] else MODULES
        for module in order:
            fn = _purge_of(module) if options["purge"] else _seed_of(module)
            if fn is None:
                self.stdout.write(f"{module}: no seed module — skipped")
                continue
            with transaction.atomic():
                counts = fn() or {}
            summary = ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "ok"
            self.stdout.write(f"{module}: {summary}")
        if not options["purge"]:
            with transaction.atomic():
                made = bind_owners()
            for username, legacy_id in made:
                self.stdout.write(f"owner {username} → demo employee {legacy_id}")
