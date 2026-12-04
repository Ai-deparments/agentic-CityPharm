"""One check for the way back over the three HR lines of 2026-11-17 (decision 018: materials 0005_materiallar, payroll
0005_payroll_v2, recruiting 0005_yollash), run FIRST — the last operation of the newest HR migrations (0006, 0009, 0010),
which a rollback undoes first (18.11, the critic's M1).

Before it, each line refused on its own 0005: by then Django had already undone everything above it (the merges, the
fixes, a sibling line with its data — 0005_materiallar's lessons gone) and the database was left half way. Now the whole
undo plan is read before anything changes: when it would undo a line whose data the older schema cannot hold (payroll v2
money, a reserve candidate, materials and lessons), nothing is undone and the answer says what is there, in Uzbek and
Russian. A way back that does not reach a 0005 (0010 → 0009, 0009 → 0006) is never refused here.

Not a migration (the loader skips modules starting with "_"); it runs inside the migration being undone, in its
transaction."""

from __future__ import annotations

import importlib
import sys
from typing import Callable, List, Optional, Set

LINES = ("0005_payroll_v2", "0005_yollash", "0005_materiallar")
MATERIAL_TABLES = (("hr_agent_material", "materials"), ("hr_lesson", "lessons"), ("hr_lesson_question", "lesson questions"),
                   ("hr_material_chunk", "material chunks"))


def _undo_plan() -> Optional[Set[str]]:
    """The HR migrations this rollback undoes (names), read from Django's executor running it; None when it is not
    found (the migration undone some other way: the lines' own checks on their 0005 still stand)."""
    from django.db.migrations.executor import MigrationExecutor
    frame = sys._getframe(1)
    while frame is not None:
        if frame.f_code.co_name == "_migrate_all_backwards" and isinstance(frame.f_locals.get("self"), MigrationExecutor):
            plan = frame.f_locals.get("plan") or []
            return {m.name for m, backwards in plan if backwards and m.app_label == "hr"}
        frame = frame.f_back
    return None


def _line_check(module: str, name: str) -> Optional[Callable]:
    try:
        return getattr(importlib.import_module(f"hrapp.apps.hr.migrations.{module}"), name, None)
    except ImportError:
        return None


def _materials(apps, schema_editor) -> None:
    found = []
    with schema_editor.connection.cursor() as cursor:
        for table, label in MATERIAL_TABLES:
            cursor.execute("SELECT to_regclass(%s) IS NOT NULL", [table])
            if not cursor.fetchone()[0]:
                continue
            cursor.execute(f'SELECT count(*) FROM "{table}"')
            n = cursor.fetchone()[0]
            if n:
                found.append(f"{n} {label}")
    if found:
        raise RuntimeError(
            "hr 0005_materiallar: materiallar va darslar bor (" + "; ".join(found) + ") — orqaga qaytish ularni oʻchiradi. / "
            "Есть материалы и уроки (" + "; ".join(found) + ") — откат их удалит. "
            "Restore the backup taken before the update (hrapp backup restore), or stay on this version.")


def refuse_going_back(apps, schema_editor) -> None:
    """Refuses the rollback before its first step when it would undo an HR line that holds data (see the module)."""
    from django.db.migrations.exceptions import IrreversibleError
    undo = _undo_plan()
    if not undo:
        return
    checks = {"0005_payroll_v2": _line_check("0005_payroll_v2", "refuse_back_over_v2_data"),
              "0005_yollash": _line_check("0005_yollash", "_nothing_the_old_schema_cannot_hold"),
              "0005_materiallar": _materials}
    refusals: List[str] = []
    for line in LINES:
        check = checks[line]
        if line not in undo or check is None:
            continue
        try:
            check(apps, schema_editor)
        except Exception as exc:  # noqa: BLE001 — each line's own refusal, kept word for word
            refusals.append(f"[{line}] {exc}")
    if refusals:
        raise IrreversibleError(
            "hr: orqaga qaytarish birinchi qadamdan oldin toʻxtatildi, bazada hech narsa oʻzgarmadi. / "
            "hr: откат остановлен до первого шага, в базе ничего не изменено.\n" + "\n".join(refusals))
