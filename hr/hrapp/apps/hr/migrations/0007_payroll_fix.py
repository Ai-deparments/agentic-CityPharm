# Payroll fixes after the critic's review (2026-11-18, decision 018 → "What changed on 18.11"):
#   * a period changed after its calculation is "stale" (stale_since, stale_reasons) and is never frozen stale — the
#     CHECK below holds it in the database too;
#   * the closed-month triggers of 0005 read a period's status with a lock (FOR SHARE): a write that races a freeze
#     either goes in before it (the freeze waits for it) or sees the period closed and is refused — never a line written
#     into a month the freeze has just closed. The sales guard locks the periods paying the month the same way.

from django.db import migrations, models

LOCKING_GUARDS = r"""
CREATE OR REPLACE FUNCTION hr_payroll_is_closed(p_period bigint) RETURNS boolean LANGUAGE plpgsql VOLATILE AS $f$
DECLARE
    s text;
BEGIN
    IF p_period IS NULL THEN
        RETURN false;
    END IF;
    -- FOR SHARE waits for a freeze in flight (it holds the row FOR UPDATE) and then reads what it committed
    SELECT status INTO s FROM hr_payroll_period WHERE id = p_period FOR SHARE;
    RETURN coalesce(s IN ('FROZEN', 'PAID'), false);
END
$f$;

-- Whether the sales of a month are fixed: a closed period holds its last day. Every period holding it is locked
-- FOR SHARE (in id order, the services' order) before its status is read.
CREATE OR REPLACE FUNCTION hr_payroll_month_closed(p_month date) RETURNS boolean LANGUAGE plpgsql VOLATILE AS $f$
DECLARE
    last_day date := (date_trunc('month', p_month) + interval '1 month - 1 day')::date;
    closed boolean := false;
    r record;
BEGIN
    FOR r IN SELECT status FROM hr_payroll_period WHERE last_day BETWEEN period_start AND period_end ORDER BY id FOR SHARE LOOP
        IF r.status IN ('FROZEN', 'PAID') THEN
            closed := true;
        END IF;
    END LOOP;
    RETURN closed;
END
$f$;

CREATE OR REPLACE FUNCTION hr_payroll_sales_guard() RETURNS trigger LANGUAGE plpgsql AS $f$
BEGIN
    IF TG_OP IN ('INSERT', 'UPDATE') AND hr_payroll_month_closed(NEW.month) THEN
        RAISE EXCEPTION 'hr payroll: the sales of a closed month are read-only' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF TG_OP IN ('UPDATE', 'DELETE') AND hr_payroll_month_closed(OLD.month) THEN
        RAISE EXCEPTION 'hr payroll: the sales of a closed month are read-only' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END
$f$;
"""

# Back to 0005's definitions, exactly.
PLAIN_GUARDS = r"""
CREATE OR REPLACE FUNCTION hr_payroll_sales_guard() RETURNS trigger LANGUAGE plpgsql AS $f$
BEGIN
    IF TG_OP IN ('INSERT', 'UPDATE') AND EXISTS (
            SELECT 1 FROM hr_payroll_period p WHERE p.status IN ('FROZEN', 'PAID')
               AND (date_trunc('month', NEW.month) + interval '1 month - 1 day')::date BETWEEN p.period_start AND p.period_end) THEN
        RAISE EXCEPTION 'hr payroll: the sales of a closed month are read-only' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF TG_OP IN ('UPDATE', 'DELETE') AND EXISTS (
            SELECT 1 FROM hr_payroll_period p WHERE p.status IN ('FROZEN', 'PAID')
               AND (date_trunc('month', OLD.month) + interval '1 month - 1 day')::date BETWEEN p.period_start AND p.period_end) THEN
        RAISE EXCEPTION 'hr payroll: the sales of a closed month are read-only' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END
$f$;

DROP FUNCTION IF EXISTS hr_payroll_month_closed(date);

CREATE OR REPLACE FUNCTION hr_payroll_is_closed(p_period bigint) RETURNS boolean LANGUAGE sql STABLE AS $f$
    SELECT EXISTS (SELECT 1 FROM hr_payroll_period WHERE id = p_period AND status IN ('FROZEN', 'PAID'))
$f$;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0006_merge_materiallar_payroll_yollash'),
    ]

    operations = [
        migrations.AddField(
            model_name='payrollperiod',
            name='stale_since',
            field=models.DateTimeField(blank=True, help_text='set by a change after the calculation; cleared by it', null=True),
        ),
        migrations.AddField(
            model_name='payrollperiod',
            name='stale_reasons',
            field=models.JSONField(blank=True, default=list, help_text='what changed: adjustment, correction, advance, sales, manual, salary, rules'),
        ),
        migrations.AddConstraint(
            model_name='payrollperiod',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('status__in', ['FROZEN', 'PAID']), _negated=True), ('stale_since__isnull', True), _connector='OR'), name='hr_payroll_period_closed_not_stale'),
        ),
        migrations.RunSQL(LOCKING_GUARDS, reverse_sql=PLAIN_GUARDS),
    ]
