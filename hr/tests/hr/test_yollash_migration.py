"""Rolling the recruiting migrations back on a database that uses them (the critic's 22п of 2026-11-18): 0005_yollash
refuses clearly — with the counts and what to do — before anything is changed, instead of a NOT NULL error halfway, and
works once nothing the old schema cannot hold is left; 0008_yollash_fix turns UNKNOWN back into SENDING (never
sendable again). Runs on pytest-django's own throwaway test database."""

from __future__ import annotations

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from test_yollash import _company_clock  # noqa: F401 (the company's clock)

YOLLASH = ("hr", "0005_yollash")
FIX = ("hr", "0008_yollash_fix")


def _unapply(node) -> None:
    """Roll back `node` and every applied migration that rests on it — and nothing else (the other 0005s stay)."""
    ex = MigrationExecutor(connection)
    graph, applied = ex.loader.graph, ex.loader.applied_migrations
    plan = [(graph.nodes[n], True) for n in graph.backwards_plan(node) if n in applied]
    ex.migrate([], plan=plan)


def _apply_all() -> None:
    ex = MigrationExecutor(connection)
    ex.migrate(ex.loader.graph.leaf_nodes())


def _one(sql: str):
    with connection.cursor() as c:
        c.execute(sql)
        return c.fetchone()[0]


@pytest.mark.django_db(transaction=True)
def test_the_recruiting_migrations_roll_back_clearly_on_a_database_that_uses_them():
    from hrapp.apps.hr.recruitment.models import Candidate
    from hrapp.apps.hr.recruitment.yollash import outreach
    from hrapp.apps.hr.recruitment.yollash_models import OutreachMessage, OutreachStatus
    cand = outreach._reserve_card(origin="TELEGRAM", ref="tg:x:1", url="", first_name="R", headline="Kassir",
                                  username="rrr_1")
    msg = outreach.draft(cand, None)
    OutreachMessage.objects.filter(id=msg.id).update(status=OutreachStatus.UNKNOWN)
    try:
        _unapply(FIX)                                                     # UNKNOWN cannot exist before 0008
        assert _one(f"SELECT status FROM hr_outreach_message WHERE id = {msg.id}") == "SENDING"
        _apply_all()

        with pytest.raises(RuntimeError) as refused:                     # a reserve candidate: refused, nothing lost
            _unapply(YOLLASH)
        text = str(refused.value)
        assert "0005_yollash" in text and "1 ta nomzod" in text and "1 кандидатов без вакансии" in text
        assert _one("SELECT count(*) FROM hr_candidate WHERE job_id IS NULL") == 1
        assert _one("SELECT count(*) FROM hr_candidate_card") == 1      # 0005's own tables are still there
        _apply_all()

        Candidate.objects.filter(job__isnull=True).delete()               # what the message asks a person to do
        _unapply(YOLLASH)                                                 # now it rolls back
        assert _one("SELECT is_nullable FROM information_schema.columns WHERE table_name = 'hr_candidate' "
                    "AND column_name = 'job_id'") == "NO"
    finally:
        _apply_all()
    assert outreach._reserve_card(origin="TELEGRAM", ref="tg:x:2", url="", first_name="R", headline="Kassir",
                                  username="rrr_2") is not None           # forward again: the reserve works
    Candidate.objects.all().delete()
