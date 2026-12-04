# Recruiting fixes of 2026-11-18 (decisions/018, recruiter): a "no" is for the person, and a send's outcome may be unknown.
# - OutreachContact.person: the rows of one person (met by id and by @username) share it; existing rows are each their own
#   person (person = key) until seen together.
# - OutreachMessage UNKNOWN: a send that may have gone (a timeout after Telegram took it). It counts as written to (the
#   "one first message per person" rule holds it too); rolled back, it becomes SENDING — never sendable again by itself.
# 0007 is payroll's: this one rests on the 0006 merge, and the merge of both is made when the branches are joined.

from django.db import migrations, models
from django.db.models import F


def _each_row_its_own_person(apps, schema_editor):
    Contact = apps.get_model("hr", "OutreachContact")
    Contact.objects.using(schema_editor.connection.alias).filter(person="").update(person=F("key"))


def _unknown_back_to_sending(apps, schema_editor):
    Message = apps.get_model("hr", "OutreachMessage")
    Message.objects.using(schema_editor.connection.alias).filter(status="UNKNOWN").update(status="SENDING")


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0006_merge_materiallar_payroll_yollash'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='outreachmessage',
            name='hr_outreach_message_status',
        ),
        migrations.RemoveConstraint(
            model_name='outreachmessage',
            name='hr_outreach_message_one_sent',
        ),
        # rolled back: UNKNOWN is gone before the old rules come back
        migrations.RunPython(migrations.RunPython.noop, _unknown_back_to_sending),
        migrations.AddField(
            model_name='outreachcontact',
            name='person',
            field=models.TextField(blank=True, default='', help_text="one row's key, shared by the rows of one person"),
        ),
        migrations.RunPython(_each_row_its_own_person, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='outreachmessage',
            name='sent_at',
            field=models.DateTimeField(blank=True, help_text='when it was handed to Telegram (SENDING, SENT, UNKNOWN, FAILED)', null=True),
        ),
        migrations.AlterField(
            model_name='outreachmessage',
            name='status',
            field=models.TextField(choices=[('DRAFT', 'Draft'), ('APPROVED', 'Approved'), ('SENDING', 'Sending (handed to Telegram; never sent twice)'), ('SENT', 'Sent'), ('UNKNOWN', "Maybe delivered (the send's outcome is unknown; only HR may let it be written again)"), ('FAILED', 'Failed'), ('BLOCKED', 'Blocked by a rule'), ('CANCELLED', 'Cancelled')], default='DRAFT'),
        ),
        migrations.AddIndex(
            model_name='outreachcontact',
            index=models.Index(fields=['person'], name='hr_outreach_contact_person'),
        ),
        migrations.AddConstraint(
            model_name='outreachmessage',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['DRAFT', 'APPROVED', 'SENDING', 'SENT', 'UNKNOWN', 'FAILED', 'BLOCKED', 'CANCELLED'])), name='hr_outreach_message_status'),
        ),
        migrations.AddConstraint(
            model_name='outreachmessage',
            constraint=models.UniqueConstraint(condition=models.Q(('status__in', ['SENDING', 'SENT', 'UNKNOWN'])), fields=('contact',), name='hr_outreach_message_one_sent'),
        ),
    ]
