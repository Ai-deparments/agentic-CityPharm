"""The org chart canvas (one shared drawing per company) and the link of an HR row to its record in another system.

OrgCanvas: where each card stands, the owner's own blocks (a note, a future vacancy, a frame), the arrows drawn by
hand, the colours and the department formulas. The data itself (who reports to whom, departments, salaries) is never
kept here: it is read from the HR tables every time, so the drawing can never show a stale fact.

ExternalRef: an HR row (a department, an office, an employee) and the id it has in the system it was imported from
(`source` "odoo", `model` "hr.employee", `external_id` "42"). A second import finds its rows by it, never by name. A row
with a ref is "from Odoo" (its `data.owned` fields are Odoo's and are not edited here); a row without one was added by
hand (tuzilma/manba.py).

OdooSync: one row — the last synchronisation with Odoo (when, by what, its counts or its error), the field lists Odoo
has (asked once a day, not every hour: the key's daily quota) and the day of the last backup a sync made.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models


class OrgCanvas(models.Model):
    key = models.TextField(unique=True, default="main", help_text="one drawing per company: 'main'")
    layout = models.JSONField(default=dict, blank=True, help_text="{node id: {x, y}} — d:<department> p:<employee> b:<block>")
    blocks = models.JSONField(default=list, blank=True, help_text="[{id, kind: note|vacancy|frame, text, color, x, y, w, h, …}]")
    edges = models.JSONField(default=list, blank=True, help_text="[{id, source, target, label, color}] — arrows drawn by hand")
    colors = models.JSONField(default=dict, blank=True, help_text="{node id: colour name}")
    formulas = models.JSONField(default=list, blank=True, help_text="[{key, label, expr, money}] — shown on every department")
    version = models.PositiveIntegerField(default=0, help_text="a save sends the version it read; an older one is refused")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_org_canvas"


class ExternalRef(models.Model):
    source = models.TextField(help_text="odoo")
    model = models.TextField(help_text="hr.employee | hr.department | hr.job | hr.work.location | res.company | "
                                       "hr.employee.job_title | hr.leave.type | hr.leave")
    external_id = models.TextField()
    object_id = models.BigIntegerField(help_text="the HR row's id (EmployeeProfile, Department, Office)")
    data = models.JSONField(default=dict, blank=True, help_text="what the source said last time (parent, company…)")
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_external_ref"
        constraints = [
            models.UniqueConstraint(fields=["source", "model", "external_id"], name="hr_external_ref_unique"),
            models.UniqueConstraint(fields=["source", "model", "object_id"], name="hr_external_ref_object"),
        ]


class OdooSync(models.Model):
    key = models.TextField(unique=True, default="odoo")
    running_since = models.DateTimeField(null=True, blank=True, help_text="a sync is running (stale after 15 minutes)")
    last_at = models.DateTimeField(null=True, blank=True, help_text="when the last sync finished")
    last_ok = models.BooleanField(null=True, blank=True)
    last_trigger = models.TextField(blank=True, default="", help_text="timer | button | cli")
    last_result = models.JSONField(default=dict, blank=True, help_text="the counts of the last sync that worked")
    last_ok_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default="")
    last_error_code = models.TextField(blank=True, default="")
    history = models.JSONField(default=list, blank=True, help_text="the last 20 runs: [{at, ok, trigger, …}]")
    fields_cache = models.JSONField(default=dict, blank=True, help_text="{model: [field names]} — Odoo's own lists")
    fields_cached_at = models.DateTimeField(null=True, blank=True)
    backup_day = models.DateField(null=True, blank=True, help_text="the company day of the last backup a sync made")
    backup_name = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_odoo_sync"
