# The recruiting line's second round of fixes (decision 018, 2026-11-18):
# - a message handed to Telegram outlives its candidate (said no, retention, deleted by HR) without person or text, so
#   a "no" never frees a place under the hourly and daily limits (outreach.counts); one that never went is deleted with
#   them as before (yollash_models.forget_message);
# - an interview answer counts the model calls that gave no grade, so bot.regrade tries again a bounded number of times.
# Rolling it back deletes the rows kept without a candidate (the code before it deleted them with the candidate; they
# hold no personal data) before the column is NOT NULL again.

from django.db import migrations, models

import hrapp.apps.hr.recruitment.yollash_models


def drop_kept_rows(apps, schema_editor):
    OutreachMessage = apps.get_model("hr", "OutreachMessage")
    RecruitingEvent = apps.get_model("hr", "RecruitingEvent")
    alias = schema_editor.connection.alias
    gone = OutreachMessage.objects.using(alias).filter(candidate__isnull=True)
    RecruitingEvent.objects.using(alias).filter(message__in=gone).update(message=None)
    gone.delete()
    if schema_editor.connection.vendor == "postgresql":     # the deferred FK checks now: the column is altered next
        schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0009_merge_0007_payroll_fix_0008_yollash_fix'),
    ]

    operations = [
        migrations.AddField(
            model_name='interviewanswer',
            name='grade_tries',
            field=models.PositiveSmallIntegerField(default=0, help_text='model calls that gave no grade (bot.regrade)'),
        ),
        migrations.AlterField(
            model_name='outreachmessage',
            name='candidate',
            field=models.ForeignKey(blank=True, help_text='empty once the person is gone: the row stays for the limits, without text', null=True, on_delete=hrapp.apps.hr.recruitment.yollash_models.forget_message, related_name='outreach', to='hr.candidate'),
        ),
        # backwards it runs first: the kept rows go before the column is NOT NULL again
        migrations.RunPython(migrations.RunPython.noop, drop_kept_rows),
    ]
